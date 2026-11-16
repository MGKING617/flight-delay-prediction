"""Evaluate international outbound flight predictions using archived origin forecasts.

Input exports are kept unchanged.  The archive has no foreign airport scheduled
arrival time, so this model deliberately does not use destination weather. Forecast
publication timing is an assumption, as in the existing domestic experiment.
"""

from __future__ import annotations

import importlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from lecture_helper.flight_probability_experiment import evaluate, export_predictor, score_export
from lecture_helper.flight_training import FlightExample, build_predeparture_features
from lecture_helper.korean_flight_data import (
    _AIRPORT_NAME_TO_IATA,
    _airline_iata,
    _normalize_airport_name,
    _parse_date,
    _parse_hhmm,
    iter_airportal_xlsx_rows,
)
from lecture_helper.weather_experiment import ForecastIndex

# Exact portal names only. Ambiguous or unmapped names are not guessed.
DESTINATIONS: dict[str, tuple[str, str]] = {
    "간사이": ("KIX", "JP"),
    "도쿄/나리타": ("NRT", "JP"),
    "후쿠오카": ("FUK", "JP"),
    "하네다": ("HND", "JP"),
    "삿포로": ("CTS", "JP"),
    "나고야": ("NGO", "JP"),
    "오키나와": ("OKA", "JP"),
    "마쓰야마": ("MYJ", "JP"),
    "구마모토": ("KMJ", "JP"),
    "다카마쓰": ("TAK", "JP"),
    "히로시마": ("HIJ", "JP"),
    "시즈오카": ("FSZ", "JP"),
    "기타규슈": ("KKJ", "JP"),
    "가고시마": ("KOJ", "JP"),
    "센다이": ("SDJ", "JP"),
    "오이타": ("OIT", "JP"),
    "고베": ("UKB", "JP"),
    "푸동": ("PVG", "CN"),
    "청도": ("TAO", "CN"),
    "베이징": ("PEK", "CN"),
    "연길": ("YNJ", "CN"),
    "광저우": ("CAN", "CN"),
    "심양": ("SHE", "CN"),
    "항저우": ("HGH", "CN"),
    "베이징 다싱": ("PKX", "CN"),
    "선전(심천)": ("SZX", "CN"),
    "대련": ("DLC", "CN"),
    "남경": ("NKG", "CN"),
    "상해/홍차우": ("SHA", "CN"),
    "연대": ("YNT", "CN"),
    "천진": ("TSN", "CN"),
    "장가계": ("DYG", "CN"),
    "시안": ("XIY", "CN"),
    "위해": ("WEH", "CN"),
    "지난": ("TNA", "CN"),
    "하얼빈": ("HRB", "CN"),
    "장춘": ("CGQ", "CN"),
    "청두 티안푸": ("TFU", "CN"),
    "샤먼 가오치": ("XMN", "CN"),
    "창사(장사)": ("CSX", "CN"),
    "수난 슈오팡": ("WUX", "CN"),
    "정저우": ("CGO", "CN"),
    "충칭": ("CKG", "CN"),
    "푸저우(복주)": ("FOC", "CN"),
    "하이커우": ("HAK", "CN"),
    "닝보": ("NGB", "CN"),
    "우한": ("WUH", "CN"),
    "산야": ("SYX", "CN"),
    "쿤밍": ("KMG", "CN"),
    "로스앤젤레스": ("LAX", "US"),
    "샌프란시스코": ("SFO", "US"),
    "뉴욕": ("JFK", "US"),
    "시애틀": ("SEA", "US"),
    "호놀룰루": ("HNL", "US"),
    "애틀랜타": ("ATL", "US"),
    "댈러스": ("DFW", "US"),
    "디트로이트": ("DTW", "US"),
    "워싱톤": ("IAD", "US"),
    "미니애폴리스": ("MSP", "US"),
    "시카고": ("ORD", "US"),
    "보스턴": ("BOS", "US"),
    "라스베이거스": ("LAS", "US"),
    "뉴어크 리버티": ("EWR", "US"),
    "파리": ("CDG", "EU"),
    "프랑크푸르트": ("FRA", "EU"),
    "런던히드로": ("LHR", "EU"),
    "로마": ("FCO", "EU"),
    "암스테르담": ("AMS", "EU"),
    "바르셀로나": ("BCN", "EU"),
    "헬싱키": ("HEL", "EU"),
    "뮌헨": ("MUC", "EU"),
    "부다페스트": ("BUD", "EU"),
    "바르샤바": ("WAW", "EU"),
    "프라하": ("PRG", "EU"),
    "밀라노": ("MXP", "EU"),
    "비엔나": ("VIE", "EU"),
    "마드리드": ("MAD", "EU"),
}

RAW = Path("data/raw/flights/korea_airportal_2024_2025_gate")
OUTPUT = Path("var/flight_delay/international_origin_weather_2026_recent_15min_v1")
MODEL_VERSION = "outbound-through-2026-05-v1"
REGIONS: tuple[str, ...] = ("JP", "CN", "US", "EU")


def observed_delay(scheduled: str, actual: str) -> int:
    """Use a midnight rollover only near midnight; reject ambiguous outliers."""
    start, _ = _parse_hhmm(scheduled)
    end, _ = _parse_hhmm(actual)
    delta = end - start
    if start >= 18 * 60 and end < 6 * 60:
        delta += 24 * 60
    elif start < 6 * 60 and end >= 18 * 60:
        delta -= 24 * 60
    if not -180 <= delta <= 12 * 60:
        raise ValueError("ambiguous departure day or implausible departure offset")
    return delta


def read_examples() -> tuple[list[FlightExample], dict[str, Any]]:
    weather = ForecastIndex("KR")
    november_weather = ForecastIndex("KR-NOV")
    counts: Counter[str] = Counter()
    regions: Counter[str] = Counter()
    route_counts: Counter[tuple[str, str, str, str]] = Counter()
    by_key: dict[str, FlightExample | None] = {}
    carrier_names: dict[str, Counter[str]] = {}
    paths = sorted(
        [path for year in (2024, 2025) for path in (RAW / str(year)).glob("*/*.xlsx")]
        + list(Path("data/raw/flights/korea_airportal_2026_international/2026").glob("*/*.xlsx"))
        + list(Path("data/raw/flights/korea_airportal_2026_november/2026").glob("*/*.xlsx"))
    )
    if not paths:
        raise ValueError("No archived international departure files found")
    for file_index, path in enumerate(paths, 1):
        for row in iter_airportal_xlsx_rows(path):
            counts["raw_rows"] += 1
            destination = DESTINATIONS.get(row.get("도착지", "").strip())
            if not destination or row.get("출발/도착") != "출발" or row.get("구분") != "여객":
                continue
            counts["mapped_passenger_rows"] += 1
            if row.get("상태") not in {"출발", "지연"}:
                counts["cancelled_diverted_or_unfinished"] += 1
                continue
            try:
                origin = _AIRPORT_NAME_TO_IATA[_normalize_airport_name(row["공항명"])]
                airline = _airline_iata(row["편명"])
                date = _parse_date(row["일자"])
                _, hhmm = _parse_hhmm(row["계획시간"])
                delay = observed_delay(row["계획시간"], row["출발시간"])
                scheduled = datetime.strptime(date + hhmm, "%Y-%m-%d%H%M")
            except (KeyError, ValueError):
                counts["invalid_or_ambiguous_time"] += 1
                continue
            # Source time is a scheduled departure in the Korea time zone.
            from zoneinfo import ZoneInfo

            when = scheduled.replace(tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)
            forecast_index = november_weather if scheduled >= datetime(2026, 11, 1) else weather
            forecast = forecast_index.lookup(origin, when, 2)
            if forecast is None:
                counts["missing_origin_forecast"] += 1
                continue
            code, region = destination
            flight = "".join(row["편명"].upper().split())
            ident = "|".join((date, hhmm, origin, code, flight))
            features = build_predeparture_features(
                scheduled_at=scheduled,
                origin=origin,
                destination=code,
                airline=airline,
            )
            features.update({f"origin_{key}": value for key, value in forecast.items()})
            if ident in by_key:
                by_key[ident] = None
                counts["duplicate_keys_excluded"] += 1
                continue
            # The portal identifies 출발시간 as actual gate departure. The
            # numeric target is calculated from the displayed gate time, while
            # portal status is independently counted as a quality audit.
            by_key[ident] = FlightExample(ident, scheduled, int(delay >= 15), features)
            regions[f"{date[:4]}:{region}"] += 1
            route_counts[(date[:4], origin, code, airline)] += 1
            carrier_names.setdefault(airline, Counter())[row.get("항공사", "").strip()] += 1
            counts["status_time_disagree"] += int((row["상태"] == "지연") != (delay > 15))
        if file_index % 24 == 0:
            print(f"Read {file_index}/{len(paths)} files", flush=True)
    examples = sorted(
        (row for row in by_key.values() if row is not None), key=lambda x: x.scheduled_at
    )
    counts["included_after_duplicates"] = len(examples)
    if counts["status_time_disagree"] > len(examples) * 0.01:
        raise ValueError("More than 1% of status labels disagree with gate departure times")
    return examples, {
        "counts": dict(counts),
        "regions_before_deduplication": dict(regions),
        "route_counts_before_deduplication": {
            "|".join(key): count for key, count in route_counts.items()
        },
        "carrier_names": {
            key: counter.most_common(1)[0][0] for key, counter in carrier_names.items()
        },
    }


def run() -> None:
    DictVectorizer = importlib.import_module("sklearn.feature_extraction").DictVectorizer
    LogisticRegression = importlib.import_module("sklearn.linear_model").LogisticRegression
    XGBClassifier = importlib.import_module("xgboost").XGBClassifier

    rows, ingestion = read_examples()
    boundaries = (datetime(2026, 4, 1), datetime(2026, 6, 1), datetime(2026, 8, 1))
    train = [row for row in rows if row.scheduled_at < boundaries[0]]
    select = [row for row in rows if boundaries[0] <= row.scheduled_at < boundaries[1]]
    calibration = [row for row in rows if boundaries[1] <= row.scheduled_at < boundaries[2]]
    test_all = [row for row in rows if boundaries[2] <= row.scheduled_at < datetime(2026, 11, 1)]
    final_all = [row for row in rows if row.scheduled_at >= datetime(2026, 11, 1)]
    fit_counts: Counter[tuple[str, str, str]] = Counter()
    for row in train + select:
        _, _, origin, destination, flight = row.record_id.split("|")
        fit_counts[(origin, destination, flight[:2])] += 1
    supported = {key for key, count in fit_counts.items() if count >= 40}
    test = []
    for row in test_all:
        _, _, origin, destination, flight = row.record_id.split("|")
        if (origin, destination, flight[:2]) in supported:
            test.append(row)
    final = []
    for row in final_all:
        _, _, origin, destination, flight = row.record_id.split("|")
        if (origin, destination, flight[:2]) in supported:
            final.append(row)
    if min(map(len, (train, select, calibration, test, final))) < 100:
        raise ValueError("insufficient chronological data")
    print(f"Splits: {list(map(len, (train, select, calibration, test, final)))}", flush=True)
    vectorizer = DictVectorizer(sparse=False, dtype=np.float32)
    x_train = vectorizer.fit_transform([row.features for row in train])
    y_train = np.array([row.label for row in train])
    x_select = vectorizer.transform([row.features for row in select])
    y_select = np.array([row.label for row in select])
    factories: dict[str, Any] = {
        "logistic": lambda: LogisticRegression(max_iter=1200, C=0.2, random_state=42),
        "xgboost": lambda: XGBClassifier(
            n_estimators=60,
            max_depth=4,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            min_child_weight=25,
            n_jobs=2,
            random_state=42,
            objective="binary:logistic",
            eval_metric="logloss",
        ),
    }
    selection: dict[str, Any] = {}
    for name, factory in factories.items():
        model = factory()
        model.fit(x_train, y_train)
        selection[name] = evaluate(y_select, model.predict_proba(x_select)[:, 1])
        print(f"{name} validation Brier: {selection[name]['brier_score']:.6f}", flush=True)
    chosen = min(selection, key=lambda name: selection[name]["brier_score"])
    # Refit on training and selection only; calibration is held out separately.
    fit_rows = train + select
    vectorizer = DictVectorizer(sparse=False, dtype=np.float32)
    x_fit = vectorizer.fit_transform([row.features for row in fit_rows])
    model = factories[chosen]()
    model.fit(x_fit, np.array([row.label for row in fit_rows]))
    x_cal = vectorizer.transform([row.features for row in calibration])
    y_cal = np.array([row.label for row in calibration])
    x_test = vectorizer.transform([row.features for row in test])
    y_test = np.array([row.label for row in test])
    x_final = vectorizer.transform([row.features for row in final])
    y_final = np.array([row.label for row in final])
    destination_region = {code: region for code, region in DESTINATIONS.values()}
    # First third fits, second chooses calibration, last chooses threshold.
    raw_cal = np.clip(model.predict_proba(x_cal)[:, 1], 1e-7, 1 - 1e-7)
    first, second = len(calibration) // 3, 2 * len(calibration) // 3
    logits = np.log(raw_cal / (1 - raw_cal)).reshape(-1, 1)
    calibrator = LogisticRegression(C=1e6, max_iter=500).fit(logits[:first], y_cal[:first])
    calibrated_validation = calibrator.predict_proba(logits[first:second])[:, 1]
    use_cal = (
        evaluate(y_cal[first:second], calibrated_validation)["brier_score"]
        < evaluate(y_cal[first:second], raw_cal[first:second])["brier_score"]
    )
    global_validation = calibrated_validation if use_cal else raw_cal[first:second]
    global_on_threshold = (
        calibrator.predict_proba(logits[second:])[:, 1] if use_cal else raw_cal[second:]
    )
    threshold_probabilities = global_on_threshold.copy()
    cal_regions = np.asarray(
        [destination_region[row.record_id.split("|")[3]] for row in calibration]
    )
    regional_models: dict[str, Any] = {}
    regional_export: dict[str, Any] = {}
    for region in REGIONS:
        fit_mask = cal_regions[:first] == region
        select_mask = cal_regions[first:second] == region
        threshold_mask = cal_regions[second:] == region
        if (
            fit_mask.sum() < 100
            or select_mask.sum() < 100
            or len(np.unique(y_cal[:first][fit_mask])) < 2
        ):
            continue
        regional = LogisticRegression(C=1e6, max_iter=500).fit(
            logits[:first][fit_mask], y_cal[:first][fit_mask]
        )
        regional_validation = regional.predict_proba(logits[first:second][select_mask])[:, 1]
        reg_metrics = evaluate(y_cal[first:second][select_mask], regional_validation)
        global_metrics = evaluate(y_cal[first:second][select_mask], global_validation[select_mask])
        if (
            reg_metrics["brier_score"] >= global_metrics["brier_score"]
            or reg_metrics["log_loss"] >= global_metrics["log_loss"]
        ):
            continue
        regional.fit(
            logits[:second][cal_regions[:second] == region],
            y_cal[:second][cal_regions[:second] == region],
        )
        threshold_probabilities[threshold_mask] = regional.predict_proba(
            logits[second:][threshold_mask]
        )[:, 1]
        regional.fit(logits[cal_regions == region], y_cal[cal_regions == region])
        regional_models[region] = regional
        regional_export[region] = {
            "method": "sigmoid",
            "coefficient": float(regional.coef_[0][0]),
            "intercept": float(regional.intercept_[0]),
        }
    metrics_module = importlib.import_module("sklearn.metrics")
    threshold = max(
        (step / 100 for step in range(5, 81)),
        key=lambda value: metrics_module.f1_score(
            y_cal[second:], threshold_probabilities >= value, zero_division=0
        ),
    )
    calibration_export: dict[str, Any] = {"method": "none"}
    if use_cal:
        calibrator.fit(logits, y_cal)
        calibration_export = {
            "method": "sigmoid",
            "coefficient": float(calibrator.coef_[0][0]),
            "intercept": float(calibrator.intercept_[0]),
        }

    def probabilities_for(matrix: Any, selected_rows: list[FlightExample]) -> np.ndarray:
        raw = np.clip(model.predict_proba(matrix)[:, 1], 1e-7, 1 - 1e-7)
        z = np.log(raw / (1 - raw)).reshape(-1, 1)
        values = calibrator.predict_proba(z)[:, 1] if use_cal else raw.copy()
        area = np.asarray(
            [destination_region[row.record_id.split("|")[3]] for row in selected_rows]
        )
        for region, regional in regional_models.items():
            mask = area == region
            if mask.any():
                values[mask] = regional.predict_proba(z[mask])[:, 1]
        return np.asarray(values)

    probabilities = probabilities_for(x_test, test)
    final_probabilities = probabilities_for(x_final, final)
    metrics = evaluate(y_test, probabilities, threshold)
    final_metrics = evaluate(y_final, final_probabilities, threshold)
    baseline = evaluate(y_test, np.full(len(y_test), np.mean([row.label for row in fit_rows])))
    region_metrics: dict[str, dict[str, Any]] = {}
    for region in REGIONS:
        mask = np.asarray(
            [destination_region[row.record_id.split("|")[3]] == region for row in test]
        )
        if mask.sum() >= 100 and len(np.unique(y_test[mask])) == 2:
            region_metrics[region] = {
                "rows": int(mask.sum()),
                "predicted_mean": float(probabilities[mask].mean()),
                "observed_rate": float(y_test[mask].mean()),
                "metrics": evaluate(y_test[mask], probabilities[mask], threshold),
            }
    final_regions: dict[str, dict[str, Any]] = {}
    for region in REGIONS:
        mask = np.asarray(
            [destination_region[row.record_id.split("|")[3]] == region for row in final]
        )
        if mask.sum() >= 100 and len(np.unique(y_final[mask])) == 2:
            final_regions[region] = {
                "rows": int(mask.sum()),
                "predicted_mean": float(final_probabilities[mask].mean()),
                "observed_rate": float(y_final[mask].mean()),
                "metrics": evaluate(y_final[mask], final_probabilities[mask], threshold),
            }
    predictor = export_predictor(chosen, vectorizer, model)
    for i in range(0, len(test), max(1, len(test) // 128)):
        if (
            abs(
                score_export(
                    predictor,
                    regional_export.get(
                        destination_region[test[i].record_id.split("|")[3]], calibration_export
                    ),
                    test[i].features,
                )
                - float(probabilities[i])
            )
            > 2e-5
        ):
            raise ValueError("model export parity failed")
    result = {
        "schema_version": 2 if chosen == "xgboost" else 1,
        "market": "INTL",
        "model_id": f"international-{chosen}-origin-weather",
        "version": MODEL_VERSION,
        "trained_at": datetime.now(UTC).isoformat(),
        "training_period": {"start": "2024-01-01", "end": "2026-05-31"},
        "split_strategy": "chronological_holdout",
        "delay_threshold_minutes": 15,
        "label_definition": "gate_departure_at_least_15_minutes",
        "positive_class": 1,
        "decision_threshold": threshold,
        "weather_data_kind": "forecast_fixed_lead_assumed_availability",
        "weather_sides": ["origin"],
        "predictor": predictor,
        "calibration": calibration_export,
        "regional_calibration": regional_export,
        "destination_region": destination_region,
        "metrics": metrics,
        "comparison": {
            "final_train_rows": len(fit_rows),
            "calibration_rows": len(calibration),
            "final_test_rows": len(test),
            "november_holdout_rows": len(final),
            "november_holdout": final_metrics,
            "november_region_holdout": final_regions,
            "test_rows_before_route_support_filter": len(test_all),
            "baseline_test": baseline,
            "validation": selection,
            "region_test": region_metrics,
        },
        "supported_routes": [
            {"origin": origin, "destination": destination, "airline": airline, "train_rows": count}
            for (origin, destination, airline), count in sorted(fit_counts.items())
            if count >= 40
        ],
        "limitations": [
            "outbound Korean airports only",
            "destination weather is not used",
            "the portal identifies departure time as actual gate departure",
            "forecast publication time requires independent verification",
            "code-share flights may share physical aircraft",
            "2026 January to October aggregate results were reviewed before "
            "this regional-calibration run",
            "November holdout aggregate results were reviewed before this newer training run",
        ],
        "ingestion": ingestion,
    }
    if chosen == "logistic":
        result.update({"intercept": predictor["intercept"], "features": predictor["features"]})
    OUTPUT.mkdir(parents=True, exist_ok=True)
    output = OUTPUT / "experiment.json"
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "selected": chosen,
                "test_rows": len(test),
                "metrics": metrics,
                "baseline": baseline,
                "november_holdout": final_metrics,
                "november_region_holdout": {
                    key: {
                        "rows": value["rows"],
                        "predicted_mean": value["predicted_mean"],
                        "observed_rate": value["observed_rate"],
                    }
                    for key, value in final_regions.items()
                },
                "region_test": {
                    key: {
                        "rows": value["rows"],
                        "predicted_mean": value["predicted_mean"],
                        "observed_rate": value["observed_rate"],
                        "brier_score": value["metrics"]["brier_score"],
                    }
                    for key, value in region_metrics.items()
                },
                "output": str(output),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    run()
