"""Train and compare schedule-only versus two-airport forecast models.

Previous-runs timestamps are nominal model lead times, not observed API publication
timestamps. A 12-hour release buffer is a conservative assumption, not proof that
each forecast was actually available at the simulated prediction cutoff.
"""

from __future__ import annotations

import csv
import json
import math
import warnings
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from lecture_helper.flight_training import (
    FlightExample,
    _evaluate_model,
    _load_tabular_stack,
    _logistic_features,
    build_predeparture_features,
)
from lecture_helper.forecast_acquisition import VARIABLES
from lecture_helper.weather_schedule_data import OUTPUT

FORECASTS = Path("data/raw/weather_experiment/forecasts")
NAMES = ("temperature_c", "precipitation_mm", "snowfall_cm", "wind_speed_kmh")


class ForecastIndex:
    def __init__(self, market: str) -> None:
        self.market = market
        self.cache: dict[tuple[str, int], dict[str, Any] | None] = {}

    def lookup(self, airport: str, when: datetime, lead: int) -> dict[str, float] | None:
        hour = when.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        key = (airport, hour.year)
        if key not in self.cache:
            path = FORECASTS / self.market / airport / f"{hour.year}.json"
            if not path.exists():
                self.cache[key] = None
            else:
                hourly = json.loads(path.read_text(encoding="utf-8"))["hourly"]
                self.cache[key] = {
                    "indices": {value: i for i, value in enumerate(hourly["time"])},
                    "hourly": hourly,
                }
        data = self.cache[key]
        if data is None:
            return None
        position = data["indices"].get(hour.strftime("%Y-%m-%dT%H:%M"))
        if position is None:
            return None
        values: dict[str, float] = {}
        for variable, name in zip(VARIABLES, NAMES, strict=True):
            value = data["hourly"][f"{variable}_previous_day{lead}"][position]
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                return None
            values[name] = float(value)
        return values


def examples(market: str) -> tuple[list[FlightExample], dict[str, int]]:
    from lecture_helper.weather_schedule_data import unique_utc

    files = (
        [OUTPUT / "korea_schedules.csv"]
        if market == "KR"
        else [OUTPUT / f"us_schedules_{year}.csv" for year in (2021, 2022, 2023)]
    )
    index = ForecastIndex(market)
    counts: Counter[str] = Counter()
    result: list[FlightExample] = []
    for path in files:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                counts["schedule_rows"] += 1
                scheduled = datetime.strptime(
                    row["FL_DATE"] + row["CRS_DEP_TIME"].zfill(4), "%Y-%m-%d%H%M"
                )
                if market == "KR":
                    departure = unique_utc(scheduled, "Asia/Seoul")
                    arrival = unique_utc(
                        datetime.fromisoformat(row["SCHEDULED_ARRIVAL_LOCAL"]), "Asia/Seoul"
                    )
                else:
                    departure = datetime.fromisoformat(row["SCHEDULED_DEPARTURE_UTC"])
                    arrival = datetime.fromisoformat(row["SCHEDULED_ARRIVAL_UTC"])
                if departure is None or arrival is None:
                    counts["invalid_time"] += 1
                    continue
                cutoff = departure - timedelta(hours=24)
                departure_hour = departure.replace(minute=0, second=0, microsecond=0)
                arrival_hour = arrival.replace(minute=0, second=0, microsecond=0)
                # This margin is deliberately documented as an assumption.
                if (
                    departure_hour - timedelta(hours=48) + timedelta(hours=12) > cutoff
                    or arrival_hour - timedelta(hours=72) + timedelta(hours=12) > cutoff
                ):
                    counts["lead_margin_too_short"] += 1
                    continue
                origin = index.lookup(row["ORIGIN"], departure, 2)
                destination = index.lookup(row["DEST"], arrival, 3)
                if origin is None or destination is None:
                    counts["missing_weather"] += 1
                    continue
                features = build_predeparture_features(
                    scheduled_at=scheduled,
                    origin=row["ORIGIN"],
                    destination=row["DEST"],
                    airline=row["OP_UNIQUE_CARRIER"],
                )
                features.update({f"origin_{k}": v for k, v in origin.items()})
                features.update({f"destination_{k}": v for k, v in destination.items()})
                ident = "|".join(
                    (
                        row["FL_DATE"],
                        row["CRS_DEP_TIME"],
                        row["ORIGIN"],
                        row["DEST"],
                        row["OP_UNIQUE_CARRIER"],
                        row["OP_CARRIER_FL_NUM"],
                    )
                )
                result.append(
                    FlightExample(ident, scheduled, int(float(row["DEP_DELAY"]) >= 15), features)
                )
                counts["included"] += 1
        print(f"{market} loaded {path.name}: {dict(counts)}", flush=True)
    if len({item.record_id for item in result}) != len(result):
        raise ValueError("Duplicate flights detected; refusing to train")
    return result, dict(counts)


def run(market: str) -> None:
    dataset, ingestion = examples(market)
    val_start = datetime(2022, 1, 1) if market == "US" else datetime(2024, 10, 1)
    test_start = datetime(2023, 1, 1) if market == "US" else datetime(2025, 1, 1)
    train = [x for x in dataset if x.scheduled_at < val_start]
    val = [x for x in dataset if val_start <= x.scheduled_at < test_start]
    test = [x for x in dataset if x.scheduled_at >= test_start]
    if min(map(len, (train, val, test))) < 100 or any(
        len({x.label for x in split}) < 2 for split in (train, val, test)
    ):
        raise ValueError("Insufficient rows or classes for temporal evaluation")
    stack = _load_tabular_stack()
    weather_keys = {f"{side}_{name}" for side in ("origin", "destination") for name in NAMES}

    def fit_evaluate(
        training: list[FlightExample], testing: list[FlightExample], use_weather: bool
    ) -> tuple[Any, dict[str, Any]]:
        def project(item: FlightExample) -> dict[str, float]:
            return (
                item.features
                if use_weather
                else {k: v for k, v in item.features.items() if k not in weather_keys}
            )

        model = stack["Pipeline"](
            [
                ("vectorizer", stack["DictVectorizer"](sparse=True)),
                (
                    "classifier",
                    stack["LogisticRegression"](max_iter=2000, solver="lbfgs", random_state=42),
                ),
            ]
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            model.fit([project(x) for x in training], [x.label for x in training])
        metrics = _evaluate_model(
            stack,
            model,
            [project(x) for x in testing],
            [x.label for x in testing],
            decision_threshold=0.5,
        )
        return model, metrics

    print(f"{market} rows: train={len(train)}, validation={len(val)}, test={len(test)}", flush=True)
    _, val_base = fit_evaluate(train, val, False)
    _, val_weather = fit_evaluate(train, val, True)
    _, test_base = fit_evaluate(train + val, test, False)
    model, test_weather = fit_evaluate(train + val, test, True)
    intercept, features = _logistic_features(model)
    artifact = {
        "schema_version": 1,
        "model_id": f"{market.lower()}-jma-two-airport-logistic",
        "version": "fixed-lead-forecast-experiment-v1",
        "market": market,
        "trained_at": datetime.now(UTC).isoformat(),
        "split_strategy": "temporal",
        "training_period": {
            "start": min(x.scheduled_at for x in train).date().isoformat(),
            "end": max(x.scheduled_at for x in train + val).date().isoformat(),
        },
        "prediction_horizon_hours": 24,
        "weather_data_kind": "forecast_fixed_lead_assumed_availability",
        "weather_provenance": {
            "provider": "Open-Meteo Previous Runs",
            "model": "JMA GSM",
            "origin_lead_hours": 48,
            "destination_lead_hours": 72,
            "assumed_release_buffer_hours": 12,
            "actual_publication_times_verified": False,
        },
        "delay_threshold_minutes": 15,
        "decision_threshold": 0.5,
        "positive_class": 1,
        "intercept": intercept,
        "features": features,
        "metrics": test_weather,
        "comparison": {
            "final_train_rows": len(train) + len(val),
            "final_test_rows": len(test),
            "validation_rows": len(val),
            "validation_schedule_only": val_base,
            "validation_weather": val_weather,
            "test_schedule_only": test_base,
            "test_weather": test_weather,
        },
        "ingestion": ingestion,
    }
    out = Path(f"var/flight_delay/{market.lower()}_forecast_experiment_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "flight_delay_model.json").write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"market": market, "ingestion": ingestion, "comparison": artifact["comparison"]},
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2 or sys.argv[1] not in {"US", "KR"}:
        raise SystemExit("usage: python -m lecture_helper.weather_experiment US|KR")
    run(sys.argv[1])
