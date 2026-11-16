from __future__ import annotations

import csv
import json
from datetime import date, datetime
from pathlib import Path

import pytest

from lecture_helper.flight_training import (
    EXCLUDED_LEAKAGE_COLUMNS,
    FEATURE_SCHEMA_VERSION,
    FlightDataError,
    FlightExample,
    IngestionReport,
    SplitSpec,
    WeatherIndex,
    build_artifact_metadata,
    expected_calibration_error,
    iter_flight_chunks,
    partition_development_validation,
    partition_examples,
    temporal_cross_validation_folds,
    write_json_artifact,
)

FLIGHT_FIELDS = [
    "FL_DATE",
    "CRS_DEP_TIME",
    "OP_UNIQUE_CARRIER",
    "OP_CARRIER_FL_NUM",
    "ORIGIN",
    "DEST",
    "DEP_DELAY",
    "CANCELLED",
    "DIVERTED",
    "DEP_TIME",
    "ARR_TIME",
    "CARRIER_DELAY",
]


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _flight_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "FL_DATE": "2023-01-02",
        "CRS_DEP_TIME": "930",
        "OP_UNIQUE_CARRIER": "DL",
        "OP_CARRIER_FL_NUM": "101",
        "ORIGIN": "JFK",
        "DEST": "LAX",
        "DEP_DELAY": "15",
        "CANCELLED": "0",
        "DIVERTED": "0",
        "DEP_TIME": "1012",
        "ARR_TIME": "1301",
        "CARRIER_DELAY": "40",
    }
    row.update(overrides)
    return row


def test_streaming_ingestion_labels_filters_and_excludes_leakage(tmp_path: Path) -> None:
    source = tmp_path / "flights.csv"
    _write_csv(
        source,
        FLIGHT_FIELDS,
        [
            _flight_row(),
            _flight_row(OP_CARRIER_FL_NUM="102", DEP_DELAY="14.9"),
            _flight_row(OP_CARRIER_FL_NUM="103", CANCELLED="1", DEP_DELAY=""),
            _flight_row(OP_CARRIER_FL_NUM="104", DIVERTED="1"),
            _flight_row(OP_CARRIER_FL_NUM="105", DEP_DELAY="bad"),
        ],
    )
    report = IngestionReport()

    chunks = list(iter_flight_chunks([source], chunk_size=1, report=report))

    assert [len(chunk) for chunk in chunks] == [1, 1]
    examples = [item for chunk in chunks for item in chunk]
    assert [item.label for item in examples] == [1, 0]
    assert examples[0].features["origin_JFK"] == 1
    assert examples[0].features["destination_LAX"] == 1
    assert examples[0].features["airline_DL"] == 1
    assert not set(examples[0].features).intersection(EXCLUDED_LEAKAGE_COLUMNS)
    assert "DEP_DELAY" not in examples[0].features
    assert report.rows_seen == 5
    assert report.rows_emitted == 2
    assert report.excluded_cancelled == 1
    assert report.excluded_diverted == 1
    assert report.excluded_invalid == 1


def test_kaggle_combined_flights_column_names_are_supported(tmp_path: Path) -> None:
    source = tmp_path / "Combined_Flights_2023.csv"
    fields = [
        "FlightDate",
        "CRSDepTime",
        "Operating_Airline",
        "Flight_Number_Operating_Airline",
        "Origin",
        "Dest",
        "DepDelay",
        "Cancelled",
        "Diverted",
    ]
    _write_csv(
        source,
        fields,
        [
            {
                "FlightDate": "2023-08-12",
                "CRSDepTime": "1745",
                "Operating_Airline": "UA",
                "Flight_Number_Operating_Airline": "218",
                "Origin": "SFO",
                "Dest": "DEN",
                "DepDelay": "15",
                "Cancelled": "0",
                "Diverted": "0",
            }
        ],
    )

    examples = [item for chunk in iter_flight_chunks([source]) for item in chunk]

    assert len(examples) == 1
    assert examples[0].label == 1
    assert examples[0].features["airline_UA"] == 1
    assert examples[0].features["origin_SFO"] == 1


def test_forecast_join_uses_only_snapshot_available_at_prediction_cutoff(
    tmp_path: Path,
) -> None:
    weather_path = tmp_path / "weather.csv"
    weather_fields = [
        "origin",
        "valid_time",
        "forecast_issued_at",
        "temperature_c",
        "precipitation_mm",
        "snowfall_cm",
        "wind_speed_kmh",
        "visibility_km",
    ]
    _write_csv(
        weather_path,
        weather_fields,
        [
            {
                "origin": "JFK",
                "valid_time": "2023-01-02T09:00:00",
                "forecast_issued_at": "2023-01-01T08:00:00",
                "temperature_c": 1,
                "precipitation_mm": 2,
                "snowfall_cm": 3,
                "wind_speed_kmh": 4,
                "visibility_km": 5,
            },
            {
                "origin": "JFK",
                "valid_time": "2023-01-02T09:00:00",
                "forecast_issued_at": "2023-01-02T08:00:00",
                "temperature_c": 99,
                "precipitation_mm": 99,
                "snowfall_cm": 99,
                "wind_speed_kmh": 99,
                "visibility_km": 99,
            },
        ],
    )
    flight_path = tmp_path / "flights.csv"
    _write_csv(flight_path, FLIGHT_FIELDS, [_flight_row()])
    weather = WeatherIndex.from_csv(weather_path, require_forecast_issue_time=True)
    report = IngestionReport()

    examples = [
        item
        for chunk in iter_flight_chunks(
            [flight_path],
            weather_index=weather,
            weather_mode="forecast",
            prediction_horizon_hours=24,
            require_weather=True,
            report=report,
        )
        for item in chunk
    ]

    assert len(examples) == 1
    assert examples[0].features["temperature_c"] == 1
    assert report.weather_matches == 1
    assert report.weather_unavailable_at_cutoff == 0


def test_forecast_join_rejects_future_only_snapshot(tmp_path: Path) -> None:
    weather_path = tmp_path / "weather.csv"
    fields = [
        "origin",
        "valid_time",
        "forecast_issued_at",
        "temperature_c",
        "precipitation_mm",
        "snowfall_cm",
        "wind_speed_kmh",
        "visibility_km",
    ]
    _write_csv(
        weather_path,
        fields,
        [
            {
                "origin": "JFK",
                "valid_time": "2023-01-02T09:00:00",
                "forecast_issued_at": "2023-01-02T08:00:00",
                "temperature_c": 1,
                "precipitation_mm": 0,
                "snowfall_cm": 0,
                "wind_speed_kmh": 4,
                "visibility_km": 5,
            }
        ],
    )
    flight_path = tmp_path / "flights.csv"
    _write_csv(flight_path, FLIGHT_FIELDS, [_flight_row()])
    weather = WeatherIndex.from_csv(weather_path, require_forecast_issue_time=True)
    report = IngestionReport()

    rows = list(
        iter_flight_chunks(
            [flight_path],
            weather_index=weather,
            weather_mode="forecast",
            prediction_horizon_hours=24,
            require_weather=True,
            report=report,
        )
    )

    assert rows == []
    assert report.weather_missing == 1
    assert report.weather_unavailable_at_cutoff == 1


def test_weather_forecast_schema_requires_issue_time_and_local_timestamps(
    tmp_path: Path,
) -> None:
    path = tmp_path / "weather.csv"
    fields = [
        "origin",
        "valid_time",
        "temperature_c",
        "precipitation_mm",
        "snowfall_cm",
        "wind_speed_kmh",
        "visibility_km",
    ]
    _write_csv(path, fields, [])
    with pytest.raises(FlightDataError, match="required CSV column"):
        WeatherIndex.from_csv(path, require_forecast_issue_time=True)

    fields.insert(2, "forecast_issued_at")
    _write_csv(
        path,
        fields,
        [
            {
                "origin": "JFK",
                "valid_time": "2023-01-02T09:00:00+00:00",
                "forecast_issued_at": "2023-01-01T08:00:00+00:00",
                "temperature_c": 1,
                "precipitation_mm": 0,
                "snowfall_cm": 0,
                "wind_speed_kmh": 4,
                "visibility_km": 5,
            }
        ],
    )
    with pytest.raises(FlightDataError, match="origin-local"):
        WeatherIndex.from_csv(path, require_forecast_issue_time=True)


def _example(record_id: str, day: int) -> FlightExample:
    return FlightExample(
        record_id=record_id,
        scheduled_at=datetime(2023, 1, day, 9),
        label=day % 2,
        features={"hour_sin": 0.5},
    )


def test_temporal_split_is_primary_and_random_split_is_deterministic() -> None:
    examples = [_example(f"f{day}", day) for day in range(1, 11)]
    train, test = partition_examples(
        examples,
        SplitSpec(mode="temporal", temporal_cutoff=date(2023, 1, 7)),
    )
    assert [item.record_id for item in train] == [f"f{day}" for day in range(1, 8)]
    assert [item.record_id for item in test] == ["f8", "f9", "f10"]

    random_spec = SplitSpec(mode="random", test_fraction=0.4, seed=91)
    first = partition_examples(examples, random_spec)
    second = partition_examples(reversed(examples), random_spec)
    assert {item.record_id for item in first[0]} == {item.record_id for item in second[0]}
    assert {item.record_id for item in first[1]} == {item.record_id for item in second[1]}


def test_training_period_is_split_again_before_final_test() -> None:
    examples = [_example(f"f{day}", day) for day in range(1, 11)]

    development, validation = partition_development_validation(
        examples,
        mode="temporal",
        validation_fraction=0.3,
    )

    assert [item.record_id for item in development] == [f"f{day}" for day in range(1, 8)]
    assert [item.record_id for item in validation] == ["f8", "f9", "f10"]
    assert max(item.scheduled_at for item in development) < min(
        item.scheduled_at for item in validation
    )


def test_random_validation_is_deterministic_and_class_stratified() -> None:
    examples = [_example(f"f{day}", day) for day in range(1, 11)]
    first = partition_development_validation(
        examples,
        mode="stratified_hash",
        validation_fraction=0.4,
        seed=91,
    )
    second = partition_development_validation(
        list(reversed(examples)),
        mode="stratified_hash",
        validation_fraction=0.4,
        seed=91,
    )

    assert {item.record_id for item in first[0]} == {item.record_id for item in second[0]}
    assert {item.record_id for item in first[1]} == {item.record_id for item in second[1]}
    assert {item.label for item in first[0]} == {0, 1}
    assert {item.label for item in first[1]} == {0, 1}


def test_temporal_cross_validation_uses_expanding_past_only_windows() -> None:
    examples = [_example(f"f{day}", day) for day in range(1, 13)]

    folds = temporal_cross_validation_folds(examples, n_splits=3)

    assert len(folds) == 3
    assert [[item.record_id for item in validation] for _, validation in folds] == [
        ["f4", "f5", "f6"],
        ["f7", "f8", "f9"],
        ["f10", "f11", "f12"],
    ]
    assert [len(development) for development, _ in folds] == [3, 6, 9]
    for development, validation in folds:
        assert max(item.scheduled_at for item in development) < min(
            item.scheduled_at for item in validation
        )


def test_artifact_metadata_records_schema_split_metrics_and_threshold(tmp_path: Path) -> None:
    report = IngestionReport(rows_seen=10, rows_emitted=8)
    payload = build_artifact_metadata(
        model_id="logistic_regression",
        version="fixture-v1",
        training_period=(date(2019, 1, 1), date(2022, 12, 31)),
        split_spec=SplitSpec(mode="temporal", temporal_cutoff=date(2022, 12, 31)),
        prediction_horizon_hours=24,
        weather_mode="none",
        metrics={"f1": 0.7, "brier_score": 0.18},
        comparison={"metrics": {"logistic_regression": {"f1": 0.7}}},
        intercept=-0.5,
        features=[
            {"name": "hour_sin", "coefficient": 0.2, "mean": 0.0, "scale": 1.0}
        ],
        ingestion_report=report,
    )
    output = write_json_artifact(tmp_path / "model.json", payload)
    stored = json.loads(output.read_text(encoding="utf-8"))

    assert stored["delay_threshold_minutes"] == 15
    assert stored["feature_schema"]["version"] == FEATURE_SCHEMA_VERSION
    assert stored["split_strategy"] == "temporal"
    assert stored["training_period"] == {"start": "2019-01-01", "end": "2022-12-31"}
    assert stored["prediction_horizon_hours"] == 24
    assert stored["weather_data_kind"] == "none"
    assert stored["problem_type"] == "binary_classification"
    assert stored["positive_class"] == 1
    assert stored["decision_threshold"] == pytest.approx(0.5)
    assert stored["metrics"]["brier_score"] == pytest.approx(0.18)


def test_expected_calibration_error_is_zero_for_matching_bins() -> None:
    assert expected_calibration_error([0, 0, 1, 1], [0.0, 0.0, 1.0, 1.0]) == 0
    assert expected_calibration_error([0, 1], [0.5, 0.5]) == 0
    with pytest.raises(ValueError, match="binary labels"):
        expected_calibration_error([2], [0.5])
