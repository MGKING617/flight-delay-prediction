from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import importlib.metadata
import json
import math
import pickle
import statistics
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, cast

import yaml

DELAY_THRESHOLD_MINUTES = 15.0
FEATURE_SCHEMA_VERSION = "flight-delay-predeparture-v1"
WEATHER_FEATURE_NAMES = (
    "temperature_c",
    "precipitation_mm",
    "snowfall_cm",
    "wind_speed_kmh",
    "visibility_km",
)
EXCLUDED_LEAKAGE_COLUMNS = frozenset(
    {
        "ACTUAL_ELAPSED_TIME",
        "AIR_TIME",
        "ARR_DELAY",
        "ARR_DELAY_GROUP",
        "ARR_DELAY_NEW",
        "ARR_TIME",
        "ARR_TIME_BLK",
        "CARRIER_DELAY",
        "DEP_DELAY_GROUP",
        "DEP_DELAY_NEW",
        "DEP_TIME",
        "DEP_TIME_BLK",
        "FIRST_DEP_TIME",
        "LATE_AIRCRAFT_DELAY",
        "NAS_DELAY",
        "SECURITY_DELAY",
        "TAXI_IN",
        "TAXI_OUT",
        "WHEELS_OFF",
        "WHEELS_ON",
        "WEATHER_DELAY",
    }
)

_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "flight_date": ("FL_DATE", "FlightDate", "flight_date"),
    "scheduled_departure": ("CRS_DEP_TIME", "CRSDepTime", "scheduled_departure"),
    "origin": ("ORIGIN", "Origin", "origin"),
    "destination": ("DEST", "Dest", "destination"),
    "airline": (
        "OP_UNIQUE_CARRIER",
        "OP_CARRIER",
        "IATA_Code_Operating_Airline",
        "Operating_Airline",
        "Reporting_Airline",
        "UniqueCarrier",
        "Airline",
        "airline",
    ),
    "flight_number": (
        "OP_CARRIER_FL_NUM",
        "Flight_Number_Operating_Airline",
        "Flight_Number_Reporting_Airline",
        "FlightNum",
        "flight_number",
    ),
    "departure_delay": ("DEP_DELAY", "DepDelay", "departure_delay"),
    "cancelled": ("CANCELLED", "Cancelled", "cancelled"),
    "diverted": ("DIVERTED", "Diverted", "diverted"),
}

_WEATHER_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "origin": ("origin", "airport", "airport_code", "ORIGIN"),
    "valid_time": ("valid_time", "time", "datetime", "timestamp"),
    "forecast_issued_at": (
        "forecast_issued_at",
        "weather_available_at",
        "issued_at",
        "run_time",
    ),
    "temperature_c": ("temperature_c", "temperature_2m"),
    "precipitation_mm": ("precipitation_mm", "precipitation"),
    "snowfall_cm": ("snowfall_cm", "snowfall"),
    "wind_speed_kmh": ("wind_speed_kmh", "wind_speed_10m"),
    "visibility_km": ("visibility_km",),
}


class FlightDataError(ValueError):
    """Raised when an input schema cannot meet the leakage contract."""


@dataclass(frozen=True)
class WeatherObservation:
    origin: str
    valid_time: datetime
    forecast_issued_at: datetime | None
    values: dict[str, float]


@dataclass(frozen=True)
class FlightExample:
    record_id: str
    scheduled_at: datetime
    label: int
    features: dict[str, float]


@dataclass
class IngestionReport:
    rows_seen: int = 0
    rows_emitted: int = 0
    excluded_cancelled: int = 0
    excluded_diverted: int = 0
    excluded_missing_required: int = 0
    excluded_invalid: int = 0
    weather_matches: int = 0
    weather_missing: int = 0
    weather_unavailable_at_cutoff: int = 0
    files_read: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SplitSpec:
    mode: Literal["temporal", "random"]
    temporal_cutoff: date | None = None
    test_fraction: float = 0.2
    seed: int = 42

    def __post_init__(self) -> None:
        if self.mode == "temporal" and self.temporal_cutoff is None:
            raise ValueError("temporal split requires temporal_cutoff")
        if self.mode == "random" and not 0 < self.test_fraction < 1:
            raise ValueError("random split test_fraction must be between 0 and 1")


def _normalized_header(value: str) -> str:
    return "".join(character for character in value.strip().lower() if character.isalnum())


def _resolve_column(
    fieldnames: Sequence[str], aliases: Sequence[str], *, required: bool = True
) -> str | None:
    by_normalized = {_normalized_header(name): name for name in fieldnames}
    for alias in aliases:
        match = by_normalized.get(_normalized_header(alias))
        if match is not None:
            return match
    if required:
        raise FlightDataError(f"required CSV column is missing; accepted names: {aliases}")
    return None


def _parse_datetime(value: str) -> datetime:
    normalized = value.strip()
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise FlightDataError(f"invalid ISO date-time: {value!r}") from exc
    if parsed.tzinfo is not None:
        raise FlightDataError(
            "prepared weather timestamps must be timezone-free origin-local time"
        )
    return parsed


def _parse_flight_date(value: str) -> date:
    candidate = value.strip()
    for format_string in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(candidate, format_string).date()
        except ValueError:
            pass
    raise FlightDataError(f"invalid flight date: {value!r}")


def _scheduled_datetime(flight_date: date, raw_hhmm: str) -> datetime:
    candidate = raw_hhmm.strip()
    if not candidate:
        raise FlightDataError("scheduled departure is empty")
    try:
        hhmm = int(float(candidate))
    except ValueError as exc:
        raise FlightDataError(f"invalid scheduled departure: {raw_hhmm!r}") from exc
    if hhmm == 2400:
        return datetime.combine(flight_date + timedelta(days=1), datetime.min.time())
    hour, minute = divmod(hhmm, 100)
    if hour not in range(24) or minute not in range(60):
        raise FlightDataError(f"invalid scheduled departure: {raw_hhmm!r}")
    return datetime(flight_date.year, flight_date.month, flight_date.day, hour, minute)


def _required_text(row: Mapping[str, str | None], column: str) -> str:
    value = row.get(column)
    if value is None or not value.strip():
        raise FlightDataError(f"required value is empty: {column}")
    return value.strip()


def _numeric_flag(row: Mapping[str, str | None], column: str) -> bool:
    value = _required_text(row, column)
    try:
        return float(value) != 0
    except ValueError as exc:
        raise FlightDataError(f"invalid binary flag in {column}: {value!r}") from exc


def _safe_category(value: str) -> str:
    normalized = "".join(character for character in value.upper().strip() if character.isalnum())
    if not normalized:
        raise FlightDataError(f"invalid empty category after normalization: {value!r}")
    return normalized


def build_predeparture_features(
    *,
    scheduled_at: datetime,
    origin: str,
    destination: str,
    airline: str,
    weather: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Create only schedule, route, carrier and cutoff-safe weather features."""

    hour_fraction = scheduled_at.hour + scheduled_at.minute / 60
    hour_angle = 2 * math.pi * hour_fraction / 24
    month_angle = 2 * math.pi * (scheduled_at.month - 1) / 12
    values: dict[str, float] = {
        "hour_sin": math.sin(hour_angle),
        "hour_cos": math.cos(hour_angle),
        "month_sin": math.sin(month_angle),
        "month_cos": math.cos(month_angle),
        "is_weekend": float(scheduled_at.weekday() >= 5),
        f"origin_{_safe_category(origin)}": 1.0,
        f"destination_{_safe_category(destination)}": 1.0,
        f"airline_{_safe_category(airline)}": 1.0,
    }
    if weather is not None:
        for name in WEATHER_FEATURE_NAMES:
            if name in weather:
                number = float(weather[name])
                if math.isfinite(number):
                    values[name] = number
    return values


class WeatherIndex:
    """Index prepared hourly weather without confusing observations with forecasts."""

    def __init__(self, rows: Iterable[WeatherObservation]) -> None:
        self._rows: dict[tuple[str, datetime], list[WeatherObservation]] = {}
        for row in rows:
            hour = row.valid_time.replace(minute=0, second=0, microsecond=0)
            self._rows.setdefault((_safe_category(row.origin), hour), []).append(row)
        for observations in self._rows.values():
            observations.sort(
                key=lambda item: item.forecast_issued_at or datetime.min,
                reverse=True,
            )

    @classmethod
    def from_csv(
        cls,
        path: str | Path,
        *,
        require_forecast_issue_time: bool,
    ) -> WeatherIndex:
        source = Path(path)
        rows: list[WeatherObservation] = []
        with source.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise FlightDataError(f"weather CSV has no header: {source}")
            fields = list(reader.fieldnames)
            origin_column = cast(
                str, _resolve_column(fields, _WEATHER_COLUMN_ALIASES["origin"])
            )
            valid_time_column = cast(
                str, _resolve_column(fields, _WEATHER_COLUMN_ALIASES["valid_time"])
            )
            issued_column = _resolve_column(
                fields,
                _WEATHER_COLUMN_ALIASES["forecast_issued_at"],
                required=require_forecast_issue_time,
            )
            value_columns = {
                name: cast(str, _resolve_column(fields, _WEATHER_COLUMN_ALIASES[name]))
                for name in WEATHER_FEATURE_NAMES
            }
            for line_number, row in enumerate(reader, start=2):
                try:
                    origin = _required_text(row, origin_column)
                    valid_time = _parse_datetime(_required_text(row, valid_time_column))
                    issued_at = (
                        _parse_datetime(_required_text(row, issued_column))
                        if issued_column is not None
                        else None
                    )
                    values = {
                        name: float(_required_text(row, column))
                        for name, column in value_columns.items()
                    }
                except (FlightDataError, ValueError) as exc:
                    raise FlightDataError(
                        f"invalid weather row {source}:{line_number}: {exc}"
                    ) from exc
                if not all(math.isfinite(value) for value in values.values()):
                    raise FlightDataError(
                        f"invalid weather row {source}:{line_number}: non-finite value"
                    )
                rows.append(
                    WeatherObservation(
                        origin=origin,
                        valid_time=valid_time,
                        forecast_issued_at=issued_at,
                        values=values,
                    )
                )
        return cls(rows)

    def lookup(
        self,
        *,
        origin: str,
        scheduled_at: datetime,
        prediction_cutoff: datetime,
        require_available_at_cutoff: bool,
    ) -> tuple[WeatherObservation | None, bool]:
        key = (
            _safe_category(origin),
            scheduled_at.replace(minute=0, second=0, microsecond=0),
        )
        candidates = self._rows.get(key, [])
        if not require_available_at_cutoff:
            return (candidates[0] if candidates else None), False
        for candidate in candidates:
            if (
                candidate.forecast_issued_at is not None
                and candidate.forecast_issued_at <= prediction_cutoff
            ):
                return candidate, False
        return None, bool(candidates)


def _column_map(fieldnames: Sequence[str]) -> dict[str, str | None]:
    optional = {"flight_number"}
    return {
        name: _resolve_column(fieldnames, aliases, required=name not in optional)
        for name, aliases in _COLUMN_ALIASES.items()
    }


def _parse_row(
    row: Mapping[str, str | None],
    columns: Mapping[str, str | None],
    *,
    weather_index: WeatherIndex | None,
    weather_mode: Literal["none", "forecast", "observed_sensitivity"],
    prediction_horizon_hours: int,
    require_weather: bool,
    fallback_id: str,
    report: IngestionReport,
) -> FlightExample | None:
    cancelled_column = cast(str, columns["cancelled"])
    diverted_column = cast(str, columns["diverted"])
    if _numeric_flag(row, cancelled_column):
        report.excluded_cancelled += 1
        return None
    if _numeric_flag(row, diverted_column):
        report.excluded_diverted += 1
        return None

    flight_date = _parse_flight_date(_required_text(row, cast(str, columns["flight_date"])))
    scheduled_at = _scheduled_datetime(
        flight_date,
        _required_text(row, cast(str, columns["scheduled_departure"])),
    )
    origin = _required_text(row, cast(str, columns["origin"]))
    destination = _required_text(row, cast(str, columns["destination"]))
    airline = _required_text(row, cast(str, columns["airline"]))
    delay_value = float(_required_text(row, cast(str, columns["departure_delay"])))
    if not math.isfinite(delay_value):
        raise FlightDataError("departure delay is non-finite")

    weather: Mapping[str, float] | None = None
    if weather_mode != "none":
        if weather_index is None:
            raise FlightDataError(f"weather_mode={weather_mode} requires a weather CSV")
        prediction_cutoff = scheduled_at - timedelta(hours=prediction_horizon_hours)
        observation, unavailable = weather_index.lookup(
            origin=origin,
            scheduled_at=scheduled_at,
            prediction_cutoff=prediction_cutoff,
            require_available_at_cutoff=weather_mode == "forecast",
        )
        if observation is None:
            report.weather_missing += 1
            if unavailable:
                report.weather_unavailable_at_cutoff += 1
            if require_weather:
                return None
        else:
            report.weather_matches += 1
            weather = observation.values

    flight_number_column = columns.get("flight_number")
    flight_number = (
        _required_text(row, flight_number_column)
        if flight_number_column is not None and row.get(flight_number_column)
        else fallback_id
    )
    record_id = "|".join(
        (
            scheduled_at.isoformat(timespec="minutes"),
            _safe_category(airline),
            _safe_category(flight_number),
            _safe_category(origin),
            _safe_category(destination),
        )
    )
    return FlightExample(
        record_id=record_id,
        scheduled_at=scheduled_at,
        label=int(delay_value >= DELAY_THRESHOLD_MINUTES),
        features=build_predeparture_features(
            scheduled_at=scheduled_at,
            origin=origin,
            destination=destination,
            airline=airline,
            weather=weather,
        ),
    )


def iter_flight_chunks(
    paths: Sequence[str | Path],
    *,
    chunk_size: int = 50_000,
    weather_index: WeatherIndex | None = None,
    weather_mode: Literal["none", "forecast", "observed_sensitivity"] = "none",
    prediction_horizon_hours: int = 24,
    require_weather: bool = False,
    report: IngestionReport | None = None,
) -> Iterator[list[FlightExample]]:
    """Stream BTS-style CSV files and yield bounded, feature-ready chunks."""

    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    if prediction_horizon_hours < 0:
        raise ValueError("prediction_horizon_hours must be non-negative")
    if weather_mode == "none" and weather_index is not None:
        raise ValueError("weather_index must be omitted when weather_mode=none")
    active_report = report if report is not None else IngestionReport()
    chunk: list[FlightExample] = []
    for raw_path in paths:
        path = Path(raw_path)
        active_report.files_read.append(path.name)
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise FlightDataError(f"flight CSV has no header: {path}")
            columns = _column_map(list(reader.fieldnames))
            for row_number, row in enumerate(reader, start=2):
                active_report.rows_seen += 1
                try:
                    example = _parse_row(
                        row,
                        columns,
                        weather_index=weather_index,
                        weather_mode=weather_mode,
                        prediction_horizon_hours=prediction_horizon_hours,
                        require_weather=require_weather,
                        fallback_id=f"{path.name}:{row_number}",
                        report=active_report,
                    )
                except FlightDataError:
                    active_report.excluded_missing_required += 1
                    continue
                except (TypeError, ValueError):
                    active_report.excluded_invalid += 1
                    continue
                if example is None:
                    continue
                chunk.append(example)
                active_report.rows_emitted += 1
                if len(chunk) == chunk_size:
                    yield chunk
                    chunk = []
    if chunk:
        yield chunk


def partition_examples(
    examples: Iterable[FlightExample], spec: SplitSpec
) -> tuple[list[FlightExample], list[FlightExample]]:
    """Create a temporal holdout or a deterministic row-key random comparison split."""

    train: list[FlightExample] = []
    test: list[FlightExample] = []
    for example in examples:
        if spec.mode == "temporal":
            assert spec.temporal_cutoff is not None
            destination = train if example.scheduled_at.date() <= spec.temporal_cutoff else test
        else:
            digest = hashlib.sha256(f"{spec.seed}:{example.record_id}".encode()).digest()
            fraction = int.from_bytes(digest[:8], "big") / 2**64
            destination = test if fraction < spec.test_fraction else train
        destination.append(example)
    return train, test


def partition_development_validation(
    examples: Sequence[FlightExample],
    *,
    mode: Literal["temporal", "stratified_hash"],
    validation_fraction: float = 0.2,
    seed: int = 42,
) -> tuple[list[FlightExample], list[FlightExample]]:
    """Split the training period again without touching the final test set.

    Temporal experiments keep the most recent dates for validation. Random
    experiments use a deterministic, label-stratified hash split so both
    classes retain approximately the same share.
    """

    if not 0 < validation_fraction < 1:
        raise ValueError("validation_fraction must be between 0 and 1")
    if len(examples) < 4:
        raise ValueError("at least four training examples are required for validation")

    development: list[FlightExample]
    validation: list[FlightExample]
    if mode == "temporal":
        dates = sorted({example.scheduled_at.date() for example in examples})
        if len(dates) < 2:
            raise ValueError("temporal validation requires at least two distinct dates")
        boundary_index = max(1, min(len(dates) - 1, int(len(dates) * (1 - validation_fraction))))
        development_end = dates[boundary_index - 1]
        development = [
            example for example in examples if example.scheduled_at.date() <= development_end
        ]
        validation = [
            example for example in examples if example.scheduled_at.date() > development_end
        ]
    else:
        development = []
        validation = []
        by_label: dict[int, list[FlightExample]] = {0: [], 1: []}
        for example in examples:
            by_label.setdefault(example.label, []).append(example)
        for label, rows in by_label.items():
            if len(rows) < 2:
                raise ValueError(
                    f"stratified validation requires at least two class-{label} examples"
                )
            ordered = sorted(
                rows,
                key=lambda item: hashlib.sha256(
                    f"{seed}:validation:{item.record_id}".encode()
                ).digest(),
            )
            requested_rows = round(len(ordered) * validation_fraction)
            validation_rows = max(1, min(len(ordered) - 1, requested_rows))
            validation.extend(ordered[:validation_rows])
            development.extend(ordered[validation_rows:])

    for name, rows in (("development", development), ("validation", validation)):
        if not rows:
            raise ValueError(f"{name} split is empty")
        if len({example.label for example in rows}) < 2:
            raise ValueError(f"{name} split must contain both delay classes")
    return development, validation


def temporal_cross_validation_folds(
    examples: Sequence[FlightExample], *, n_splits: int = 3
) -> list[tuple[list[FlightExample], list[FlightExample]]]:
    """Build expanding-window folds using whole dates and no shuffling."""

    if n_splits < 2:
        raise ValueError("temporal cross-validation requires at least two folds")
    dates = sorted({example.scheduled_at.date() for example in examples})
    block_count = n_splits + 1
    if len(dates) < block_count:
        raise ValueError(
            "temporal cross-validation needs at least one distinct date per block"
        )
    base_size, remainder = divmod(len(dates), block_count)
    blocks: list[list[date]] = []
    cursor = 0
    for index in range(block_count):
        size = base_size + (1 if index < remainder else 0)
        blocks.append(dates[cursor : cursor + size])
        cursor += size

    folds: list[tuple[list[FlightExample], list[FlightExample]]] = []
    for validation_index in range(1, block_count):
        train_end = blocks[validation_index - 1][-1]
        validation_start = blocks[validation_index][0]
        validation_end = blocks[validation_index][-1]
        development = [
            example for example in examples if example.scheduled_at.date() <= train_end
        ]
        validation = [
            example
            for example in examples
            if validation_start <= example.scheduled_at.date() <= validation_end
        ]
        for name, rows in (("development", development), ("validation", validation)):
            if len({example.label for example in rows}) < 2:
                raise ValueError(
                    f"temporal fold {validation_index} {name} split lacks a delay class"
                )
        folds.append((development, validation))
    return folds


def _load_tabular_stack() -> dict[str, Any]:
    try:
        feature_extraction = importlib.import_module("sklearn.feature_extraction")
        linear_model = importlib.import_module("sklearn.linear_model")
        ensemble = importlib.import_module("sklearn.ensemble")
        pipeline = importlib.import_module("sklearn.pipeline")
        metrics = importlib.import_module("sklearn.metrics")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "scikit-learn is required only for flight-delay training; "
            "run through uv with the documented --with dependency"
        ) from exc
    return {
        "DictVectorizer": feature_extraction.DictVectorizer,
        "LogisticRegression": linear_model.LogisticRegression,
        "RandomForestClassifier": ensemble.RandomForestClassifier,
        "Pipeline": pipeline.Pipeline,
        "accuracy_score": metrics.accuracy_score,
        "precision_score": metrics.precision_score,
        "recall_score": metrics.recall_score,
        "f1_score": metrics.f1_score,
        "roc_auc_score": metrics.roc_auc_score,
        "brier_score_loss": metrics.brier_score_loss,
        "confusion_matrix": metrics.confusion_matrix,
    }


def expected_calibration_error(
    labels: Sequence[int], probabilities: Sequence[float], *, bins: int = 10
) -> float:
    """Return weighted absolute calibration error over fixed probability bins."""

    if len(labels) != len(probabilities) or not labels:
        raise ValueError("labels and probabilities must have the same non-zero length")
    if bins < 2:
        raise ValueError("bins must be at least 2")
    grouped: list[list[tuple[int, float]]] = [[] for _ in range(bins)]
    for label, probability in zip(labels, probabilities, strict=True):
        numeric_probability = float(probability)
        if label not in {0, 1} or not 0 <= numeric_probability <= 1:
            raise ValueError("calibration inputs must be binary labels and probabilities")
        index = min(int(numeric_probability * bins), bins - 1)
        grouped[index].append((label, numeric_probability))
    error = 0.0
    for group in grouped:
        if not group:
            continue
        observed = sum(label for label, _ in group) / len(group)
        predicted = sum(probability for _, probability in group) / len(group)
        error += len(group) / len(labels) * abs(observed - predicted)
    return error


def _evaluate_model(
    stack: Mapping[str, Any],
    model: Any,
    x_test: list[dict[str, float]],
    y_test: list[int],
    *,
    decision_threshold: float = 0.5,
) -> dict[str, float | int | None]:
    if not 0 < decision_threshold < 1:
        raise ValueError("decision_threshold must be between 0 and 1")
    probabilities = model.predict_proba(x_test)[:, 1]
    predictions = [int(float(probability) >= decision_threshold) for probability in probabilities]
    tn, fp, fn, tp = stack["confusion_matrix"](
        y_test, predictions, labels=[0, 1]
    ).ravel()
    values: dict[str, float | int | None] = {
        "decision_threshold": decision_threshold,
        "true_negative": int(tn),
        "false_positive": int(fp),
        "false_negative": int(fn),
        "true_positive": int(tp),
        "accuracy": float(stack["accuracy_score"](y_test, predictions)),
        "precision": float(stack["precision_score"](y_test, predictions, zero_division=0)),
        "recall": float(stack["recall_score"](y_test, predictions, zero_division=0)),
        "f1": float(stack["f1_score"](y_test, predictions, zero_division=0)),
        "brier_score": float(stack["brier_score_loss"](y_test, probabilities)),
        "calibration_error_10_bin": expected_calibration_error(y_test, probabilities),
    }
    values["roc_auc"] = (
        float(stack["roc_auc_score"](y_test, probabilities))
        if len(set(y_test)) == 2
        else None
    )
    return values


def compare_models(
    train: Sequence[FlightExample],
    test: Sequence[FlightExample],
    *,
    seed: int,
    candidates: Sequence[str],
    require_all_models: bool,
    logistic_class_weight: str | None = None,
    decision_threshold: float = 0.5,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Fit requested tabular models, returning models, metrics and skip reasons."""

    if not train or not test:
        raise ValueError("training and test splits must both be non-empty")
    if len({example.label for example in train}) < 2:
        raise ValueError("training split must contain both delay classes")
    stack = _load_tabular_stack()
    x_train = [example.features for example in train]
    y_train = [example.label for example in train]
    x_test = [example.features for example in test]
    y_test = [example.label for example in test]

    estimators: dict[str, Any] = {
        "logistic_regression": stack["LogisticRegression"](
            max_iter=1_000,
            class_weight=logistic_class_weight,
            random_state=seed,
        ),
        "random_forest": stack["RandomForestClassifier"](
            n_estimators=300,
            class_weight="balanced_subsample",
            random_state=seed,
            n_jobs=-1,
        ),
    }
    skipped: dict[str, str] = {}
    if "xgboost" in candidates:
        try:
            xgboost = importlib.import_module("xgboost")
            estimators["xgboost"] = xgboost.XGBClassifier(
                n_estimators=300,
                max_depth=6,
                learning_rate=0.05,
                subsample=0.8,
                colsample_bytree=0.8,
                eval_metric="logloss",
                random_state=seed,
                n_jobs=-1,
            )
        except ModuleNotFoundError as exc:
            skipped["xgboost"] = f"{type(exc).__name__}: {exc}"
    unknown = sorted(set(candidates) - {"logistic_regression", "random_forest", "xgboost"})
    if unknown:
        raise ValueError(f"unknown model candidates: {unknown}")
    if require_all_models and skipped:
        raise RuntimeError(f"required model packages are unavailable: {skipped}")

    models: dict[str, Any] = {}
    metrics: dict[str, Any] = {}
    for name in candidates:
        estimator = estimators.get(name)
        if estimator is None:
            continue
        model = stack["Pipeline"](
            [
                ("vectorizer", stack["DictVectorizer"](sparse=True)),
                ("classifier", estimator),
            ]
        )
        model.fit(x_train, y_train)
        models[name] = model
        metrics[name] = _evaluate_model(
            stack,
            model,
            x_test,
            y_test,
            decision_threshold=decision_threshold,
        )
    return models, metrics, skipped


def cross_validate_models(
    folds: Sequence[tuple[Sequence[FlightExample], Sequence[FlightExample]]],
    *,
    seed: int,
    candidates: Sequence[str],
    require_all_models: bool,
    logistic_class_weight: str | None = None,
    decision_threshold: float = 0.5,
) -> dict[str, Any]:
    """Evaluate candidates on pre-declared folds without opening the final test set."""

    if not folds:
        raise ValueError("cross-validation requires at least one fold")
    fold_reports: list[dict[str, Any]] = []
    skipped: dict[str, str] = {}
    metric_values: dict[str, dict[str, list[float]]] = {}
    rate_metrics = {
        "accuracy",
        "precision",
        "recall",
        "f1",
        "roc_auc",
        "brier_score",
        "calibration_error_10_bin",
    }
    for fold_number, (development, validation) in enumerate(folds, start=1):
        _, metrics, fold_skipped = compare_models(
            development,
            validation,
            seed=seed,
            candidates=candidates,
            require_all_models=require_all_models,
            logistic_class_weight=logistic_class_weight,
            decision_threshold=decision_threshold,
        )
        skipped.update(fold_skipped)
        fold_reports.append(
            {
                "fold": fold_number,
                "train_period": _example_period(development),
                "validation_period": _example_period(validation),
                "train_rows": len(development),
                "validation_rows": len(validation),
                "train_class_counts": _class_counts(development),
                "validation_class_counts": _class_counts(validation),
                "metrics": metrics,
            }
        )
        for model_name, model_metrics in metrics.items():
            model_values = metric_values.setdefault(model_name, {})
            for metric_name, value in model_metrics.items():
                if metric_name in rate_metrics and isinstance(value, int | float):
                    model_values.setdefault(metric_name, []).append(float(value))

    summary = {
        model_name: {
            metric_name: {
                "mean": statistics.fmean(values),
                "standard_deviation": statistics.pstdev(values),
            }
            for metric_name, values in metrics.items()
        }
        for model_name, metrics in metric_values.items()
    }
    return {
        "folds": fold_reports,
        "summary": summary,
        "skipped": skipped,
    }


def _example_period(examples: Sequence[FlightExample]) -> dict[str, str]:
    dates = [example.scheduled_at.date() for example in examples]
    return {"start": min(dates).isoformat(), "end": max(dates).isoformat()}


def _class_counts(examples: Sequence[FlightExample]) -> dict[str, int]:
    return {
        "normal_0": sum(example.label == 0 for example in examples),
        "delay_1": sum(example.label == 1 for example in examples),
    }


def _logistic_features(model: Any) -> tuple[float, list[dict[str, float | str]]]:
    vectorizer = model.named_steps["vectorizer"]
    classifier = model.named_steps["classifier"]
    names = [str(name) for name in vectorizer.get_feature_names_out()]
    coefficients = classifier.coef_[0]
    features: list[dict[str, float | str]] = [
        {
            "name": name,
            "coefficient": float(coefficient),
            "mean": 0.0,
            "scale": 1.0,
        }
        for name, coefficient in zip(names, coefficients, strict=True)
    ]
    return float(classifier.intercept_[0]), features


def build_artifact_metadata(
    *,
    model_id: str,
    version: str,
    training_period: tuple[date, date],
    split_spec: SplitSpec,
    prediction_horizon_hours: int,
    weather_mode: str,
    metrics: Mapping[str, Any],
    comparison: Mapping[str, Any],
    intercept: float,
    features: Sequence[Mapping[str, float | str]],
    ingestion_report: IngestionReport,
) -> dict[str, Any]:
    split_config: dict[str, Any] = {
        "mode": split_spec.mode,
        "seed": split_spec.seed,
    }
    if split_spec.mode == "temporal":
        assert split_spec.temporal_cutoff is not None
        split_config["temporal_cutoff"] = split_spec.temporal_cutoff.isoformat()
    else:
        split_config["test_fraction"] = split_spec.test_fraction
    return {
        "schema_version": 1,
        "model_id": model_id,
        "version": version,
        "trained_at": datetime.now(UTC).isoformat(),
        "training_period": {
            "start": training_period[0].isoformat(),
            "end": training_period[1].isoformat(),
        },
        "split_strategy": split_spec.mode,
        "split": split_config,
        "prediction_horizon_hours": prediction_horizon_hours,
        "weather_data_kind": weather_mode,
        "delay_threshold_minutes": int(DELAY_THRESHOLD_MINUTES),
        "decision_threshold": 0.5,
        "positive_class": 1,
        "problem_type": "binary_classification",
        "intercept": intercept,
        "features": [dict(item) for item in features],
        "feature_schema": {
            "version": FEATURE_SCHEMA_VERSION,
            "numeric": [
                "hour_sin",
                "hour_cos",
                "month_sin",
                "month_cos",
                "is_weekend",
                *WEATHER_FEATURE_NAMES,
            ],
            "categorical_prefixes": ["origin_", "destination_", "airline_"],
            "excluded_leakage_columns": sorted(EXCLUDED_LEAKAGE_COLUMNS),
        },
        "metrics": dict(metrics),
        "comparison": dict(comparison),
        "ingestion": asdict(ingestion_report),
    }


def write_json_artifact(path: str | Path, payload: Mapping[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)
    return target


def _load_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        value = yaml.safe_load(handle)
    if not isinstance(value, dict):
        raise ValueError("flight-delay config root must be an object")
    return cast(dict[str, Any], value)


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def run_flight_training(config_path: str | Path) -> Path:
    """Run the explicitly configured, local-only flight-delay experiment."""

    config = _load_config(config_path)
    data_config = cast(dict[str, Any], config["data"])
    split_config = cast(dict[str, Any], config["split"])
    model_config = cast(dict[str, Any], config["models"])
    artifact_config = cast(dict[str, Any], config["artifact"])

    flight_paths = [Path(value).expanduser() for value in data_config["flight_csvs"]]
    weather_mode = str(data_config.get("weather_mode", "none"))
    if weather_mode not in {"none", "forecast", "observed_sensitivity"}:
        raise ValueError("data.weather_mode must be none, forecast, or observed_sensitivity")
    typed_weather_mode = cast(
        Literal["none", "forecast", "observed_sensitivity"], weather_mode
    )
    weather_path = data_config.get("weather_csv")
    if weather_mode != "none" and not weather_path:
        raise ValueError("data.weather_csv is required when weather_mode is enabled")
    weather_index = (
        WeatherIndex.from_csv(
            Path(str(weather_path)).expanduser(),
            require_forecast_issue_time=weather_mode == "forecast",
        )
        if weather_path
        else None
    )
    horizon = int(data_config.get("prediction_horizon_hours", 24))
    report = IngestionReport()
    examples = [
        example
        for chunk in iter_flight_chunks(
            flight_paths,
            chunk_size=int(data_config.get("chunk_size", 50_000)),
            weather_index=weather_index,
            weather_mode=typed_weather_mode,
            prediction_horizon_hours=horizon,
            require_weather=bool(data_config.get("require_weather", False)),
            report=report,
        )
        for example in chunk
    ]
    if not examples:
        raise ValueError("no eligible flight rows were emitted")

    mode = str(split_config["mode"])
    if mode not in {"temporal", "random"}:
        raise ValueError("split.mode must be temporal or random")
    split_spec = SplitSpec(
        mode=cast(Literal["temporal", "random"], mode),
        temporal_cutoff=(
            date.fromisoformat(str(split_config["temporal_cutoff"]))
            if mode == "temporal"
            else None
        ),
        test_fraction=float(split_config.get("test_fraction", 0.2)),
        seed=int(split_config.get("seed", 42)),
    )
    train, test = partition_examples(examples, split_spec)
    candidates = [str(value) for value in model_config["candidates"]]
    configured_class_weight = model_config.get("logistic_class_weight")
    if configured_class_weight not in {None, "balanced"}:
        raise ValueError("models.logistic_class_weight must be null or balanced")
    logistic_class_weight = cast(str | None, configured_class_weight)
    if split_spec.mode == "temporal":
        cv_folds = temporal_cross_validation_folds(
            train,
            n_splits=int(split_config.get("validation_folds", 3)),
        )
        validation_mode = "expanding_temporal_cv"
    else:
        development, validation = partition_development_validation(
            train,
            mode="stratified_hash",
            validation_fraction=float(split_config.get("validation_fraction", 0.2)),
            seed=split_spec.seed,
        )
        cv_folds = [(development, validation)]
        validation_mode = "stratified_hash_holdout"
    cross_validation = cross_validate_models(
        cv_folds,
        seed=split_spec.seed,
        candidates=candidates,
        require_all_models=bool(model_config.get("require_all", False)),
        logistic_class_weight=logistic_class_weight,
    )
    # The final test set is opened only after the deployable model has been fixed.
    # JSON inference currently supports Logistic Regression, so that choice is
    # declared before final evaluation instead of being selected on test scores.
    final_models, final_metrics, _ = compare_models(
        train,
        test,
        seed=split_spec.seed,
        candidates=["logistic_regression"],
        require_all_models=True,
        logistic_class_weight=logistic_class_weight,
    )
    logistic_model = final_models.get("logistic_regression")
    if logistic_model is None:
        raise ValueError("logistic_regression must be included for the deployable JSON artifact")
    intercept, feature_coefficients = _logistic_features(logistic_model)

    output_dir = Path(str(artifact_config["output_dir"])).expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "logistic_regression.pkl").open("wb") as handle:
        pickle.dump(logistic_model, handle)
    comparison: dict[str, Any] = {
        "protocol": "inner_validation_refit_locked_final_test",
        "validation_mode": validation_mode,
        "cross_validation": cross_validation,
        "final_train_rows": len(train),
        "final_test_rows": len(test),
        "final_train_period": _example_period(train),
        "final_test_period": _example_period(test),
        "final_train_class_counts": _class_counts(train),
        "final_test_class_counts": _class_counts(test),
        "deployment_model": "logistic_regression",
        "deployment_selection": "declared_before_final_test",
        "package_versions": {
            "scikit-learn": _package_version("scikit-learn"),
            "xgboost": _package_version("xgboost"),
        },
        "logistic_class_weight": logistic_class_weight,
    }
    training_dates = [example.scheduled_at.date() for example in train]
    artifact = build_artifact_metadata(
        model_id=str(artifact_config.get("model_id", "logistic_regression")),
        version=str(artifact_config["version"]),
        training_period=(min(training_dates), max(training_dates)),
        split_spec=split_spec,
        prediction_horizon_hours=horizon,
        weather_mode=weather_mode,
        metrics=final_metrics["logistic_regression"],
        comparison=comparison,
        intercept=intercept,
        features=feature_coefficients,
        ingestion_report=report,
    )
    artifact["market"] = str(artifact_config.get("market", "US"))
    artifact["label_definition"] = str(
        data_config.get("label_definition", "departure_delay_minutes_greater_than_or_equal_to_15")
    )
    artifact_name = str(artifact_config.get("filename", "flight_delay_model.json"))
    return write_json_artifact(output_dir / artifact_name, artifact)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train the offline flight-delay classifiers")
    parser.add_argument("--config", required=True, help="YAML experiment config")
    args = parser.parse_args(argv)
    artifact_path = run_flight_training(args.config)
    print(artifact_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
