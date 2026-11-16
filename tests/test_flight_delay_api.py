from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from lecture_helper.api import create_app
from lecture_helper.config import Settings
from lecture_helper.flight_delay import (
    FlightDelayPredictor,
    OpenMeteoWeatherClient,
    WeatherRequest,
    WeatherResponse,
)


def _settings(tmp_path: Path, **updates: object) -> Settings:
    base = replace(
        Settings.from_env(),
        flight_model_artifact=None,
        flight_model_artifact_kr=None,
    )
    return replace(base, **updates)


def _client(app: FastAPI) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1")


def _manual_prediction() -> dict[str, object]:
    return {
        "flight_date": "2026-10-03",
        "scheduled_departure": "18:30",
        "origin": "JFK",
        "destination": "LAX",
        "airline": "DL",
        "weather": {
            "source": "manual",
            "temperature_c": 20,
            "precipitation_mm": 3.2,
            "snowfall_cm": 0,
            "wind_speed_kmh": 28,
            "visibility_m": 8000,
        },
    }


def _write_test_artifact(
    path: Path,
    *,
    model_id: str,
    include_weather: bool = True,
) -> Path:
    features = [
        {
            "name": "origin_JFK",
            "coefficient": 0.2,
            "mean": 0,
            "scale": 1,
        }
    ]
    if include_weather:
        features.insert(
            0,
            {
                "name": "precipitation_mm",
                "coefficient": 0.3,
                "mean": 0,
                "scale": 1,
            },
        )
    artifact_path = path
    artifact_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "model_id": model_id,
                "version": "2026-09-30",
                "trained_at": "2026-09-30T01:00:00Z",
                "training_period": {"start": "2019-01-01", "end": "2023-12-31"},
                "split_strategy": "chronological_holdout",
                "delay_threshold_minutes": 15,
                "intercept": -1.0,
                "features": features,
                "metrics": {"roc_auc": 0.71, "f1": 0.42},
                "decision_threshold": 0.5,
                "positive_class": 1,
                "comparison": {"final_train_rows": 800, "final_test_rows": 200},
            }
        ),
        encoding="utf-8",
    )
    return artifact_path


def _trained_predictor(tmp_path: Path) -> FlightDelayPredictor:
    artifact_path = _write_test_artifact(
        tmp_path / "flight-delay-model.json",
        model_id="flight-logistic-fixture",
    )
    return FlightDelayPredictor(artifact_path)


def _schedule_only_predictor(tmp_path: Path) -> FlightDelayPredictor:
    artifact_path = _write_test_artifact(
        tmp_path / "schedule-only-model.json",
        model_id="flight-logistic-schedule-only-fixture",
        include_weather=False,
    )
    return FlightDelayPredictor(artifact_path)


def _market_predictor(tmp_path: Path) -> FlightDelayPredictor:
    us_path = _write_test_artifact(tmp_path / "us.json", model_id="us-logistic-fixture")
    kr_path = _write_test_artifact(tmp_path / "kr.json", model_id="kr-logistic-fixture")
    return FlightDelayPredictor(us_path, korean_artifact_path=kr_path)


class FixtureWeatherProvider:
    def __init__(self) -> None:
        self.requests: list[WeatherRequest] = []

    async def fetch(self, request: WeatherRequest) -> WeatherResponse:
        self.requests.append(request)
        return WeatherResponse(
            forecast_time="2026-10-03T18:00:00-04:00",
            temperature_c=18.5,
            precipitation_mm=1.2,
            snowfall_cm=0,
            wind_speed_kmh=22,
            visibility_m=9000,
        )


def test_catalog_and_model_expose_scope_and_missing_model_status(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))

    with _client(app) as client:
        catalog = client.get("/api/v1/flight-delay/catalog")
        model = client.get("/api/v1/flight-delay/model")
        prediction = client.post("/api/v1/flight-delay/predict", json=_manual_prediction())

    assert catalog.status_code == 200
    assert catalog.json()["delay_threshold_minutes"] == 15
    assert {item["code"] for item in catalog.json()["airports"]} >= {"JFK", "LAX"}
    airport_scope = {item["code"]: item["prediction_origin"] for item in catalog.json()["airports"]}
    assert airport_scope["GMP"] is True
    assert airport_scope["KWJ"] is False
    assert {item["code"] for item in catalog.json()["carriers"]} >= {"AA", "DL"}
    assert model.status_code == 200
    assert model.json() == {
        "mode": "unavailable",
        "production_ready": False,
        "model_id": "flight-delay-model",
        "version": "unconfigured",
        "delay_threshold_minutes": 15,
        "trained_at": None,
        "training_period": None,
        "split_strategy": None,
        "metrics": None,
        "decision_threshold": 0.5,
        "positive_class": 1,
        "training_rows": None,
        "test_rows": None,
        "error": "model artifact is not configured",
    }
    assert prediction.status_code == 503


def test_manual_prediction_is_transparent_and_uses_only_predeparture_fields(
    tmp_path: Path,
) -> None:
    app = create_app(
        _settings(tmp_path),
        flight_delay_predictor=_trained_predictor(tmp_path),
    )

    with _client(app) as client:
        response = client.post("/api/v1/flight-delay/predict", json=_manual_prediction())
        leaked = client.post(
            "/api/v1/flight-delay/predict",
            json={**_manual_prediction(), "actual_departure_delay": 42},
        )

    assert response.status_code == 200
    payload = response.json()
    assert 0 <= payload["delay_probability"] <= 1
    assert payload["delay_threshold_minutes"] == 15
    assert payload["model"]["mode"] == "trained_logistic"
    assert payload["model"]["production_ready"] is True
    assert payload["model"]["decision_threshold"] == 0.5
    assert payload["model"]["positive_class"] == 1
    assert payload["predicted_class"] == int(payload["delay_probability"] >= 0.5)
    assert payload["model"]["training_rows"] == 800
    assert payload["model"]["test_rows"] == 200
    assert payload["weather"]["source"] == "manual"
    assert payload["factors"]
    assert all(factor["direction"] in {"increase", "decrease"} for factor in payload["factors"])
    assert payload["warnings"] == ["기상값을 사용자가 직접 입력했습니다."]
    assert leaked.status_code == 422


def test_schedule_only_prediction_works_without_weather(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        flight_delay_predictor=_schedule_only_predictor(tmp_path),
    )
    request_without_weather = {
        key: value for key, value in _manual_prediction().items() if key != "weather"
    }

    with _client(app) as client:
        without_weather = client.post(
            "/api/v1/flight-delay/predict",
            json=request_without_weather,
        )
        with_reference_weather = client.post(
            "/api/v1/flight-delay/predict",
            json=_manual_prediction(),
        )

    assert without_weather.status_code == 200
    payload = without_weather.json()
    assert payload["model"]["model_id"] == "flight-logistic-schedule-only-fixture"
    assert payload["weather"] is None
    assert payload["warnings"] == ["현재 학습 모델은 기상값을 피처로 사용하지 않습니다."]
    assert with_reference_weather.status_code == 200
    assert with_reference_weather.json()["delay_probability"] == payload["delay_probability"]


def test_request_validation_rejects_invalid_route_and_weather(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    same_airport = _manual_prediction()
    same_airport["destination"] = "JFK"
    invalid_weather = _manual_prediction()
    invalid_weather["weather"] = {
        **invalid_weather["weather"],  # type: ignore[dict-item]
        "wind_speed_kmh": -1,
    }
    unsupported_korean_origin = {
        **_manual_prediction(),
        "origin": "KWJ",
        "destination": "CJU",
        "airline": "KE",
    }

    with _client(app) as client:
        same_response = client.post("/api/v1/flight-delay/predict", json=same_airport)
        weather_response = client.post("/api/v1/flight-delay/predict", json=invalid_weather)
        scope_response = client.post("/api/v1/flight-delay/predict", json=unsupported_korean_origin)

    assert same_response.status_code == 422
    assert weather_response.status_code == 422
    assert scope_response.status_code == 422


def test_weather_endpoint_uses_injected_provider_without_network(tmp_path: Path) -> None:
    provider = FixtureWeatherProvider()
    app = create_app(_settings(tmp_path), flight_weather_provider=provider)

    with _client(app) as client:
        response = client.post(
            "/api/v1/flight-delay/weather",
            json={
                "flight_date": "2026-10-03",
                "scheduled_departure": "18:30",
                "origin": "jfk",
            },
        )

    assert response.status_code == 200
    assert response.json() == {
        "source": "open_meteo_forecast",
        "forecast_time": "2026-10-03T18:00:00-04:00",
        "temperature_c": 18.5,
        "precipitation_mm": 1.2,
        "snowfall_cm": 0.0,
        "wind_speed_kmh": 22.0,
        "visibility_m": 9000.0,
    }
    assert len(provider.requests) == 1
    assert provider.requests[0].origin == "JFK"


def test_international_airports_weather_uses_local_time_without_enabling_predictions(
    tmp_path: Path,
) -> None:
    seen: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "hourly": {
                    "time": [int(datetime(2026, 11, 4, 23, tzinfo=UTC).timestamp())],
                    "temperature_2m": [15.0],
                    "precipitation": [0.1],
                    "snowfall": [0],
                    "wind_speed_10m": [14.0],
                    "visibility": [10000],
                }
            },
        )

    provider = OpenMeteoWeatherClient(
        "https://example.test/forecast", transport=httpx.MockTransport(respond)
    )
    app = create_app(
        _settings(tmp_path),
        flight_delay_predictor=_market_predictor(tmp_path),
        flight_weather_provider=provider,
    )
    with _client(app) as client:
        catalog = client.get("/api/v1/flight-delay/catalog").json()
        weather = client.post(
            "/api/v1/flight-delay/weather",
            json={
                "flight_date": "2026-11-05",
                "scheduled_departure": "08:15",
                "origin": "NRT",
            },
        )
        prediction = client.post(
            "/api/v1/flight-delay/predict",
            json={
                **_manual_prediction(),
                "origin": "ICN",
                "destination": "NRT",
                "airline": "KE",
            },
        )

    assert {item["code"] for item in catalog["international_airports"]} >= {"NRT", "LAX", "CDG"}
    assert weather.status_code == 200
    assert weather.json()["forecast_time"] == "2026-11-05T08:00:00+09:00"
    assert seen[0].url.params["start_date"] == "2026-11-04"
    assert seen[0].url.params["timezone"] == "UTC"
    assert prediction.status_code == 422


def test_weather_handles_fractional_timezone_and_ambiguous_local_time(tmp_path: Path) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "hourly": {
                    "time": [int(datetime(2026, 11, 5, 3, tzinfo=UTC).timestamp())],
                    "temperature_2m": [15],
                    "precipitation": [0],
                    "snowfall": [0],
                    "wind_speed_10m": [0],
                    "visibility": [10000],
                }
            },
        )

    provider = OpenMeteoWeatherClient(
        "https://example.test", transport=httpx.MockTransport(respond)
    )
    with _client(create_app(_settings(tmp_path), flight_weather_provider=provider)) as client:
        kathmandu = client.post(
            "/api/v1/flight-delay/weather",
            json={
                "flight_date": "2026-11-05",
                "scheduled_departure": "09:00",
                "origin": "KTM",
            },
        )
        ambiguous = client.post(
            "/api/v1/flight-delay/weather",
            json={
                "flight_date": "2026-11-01",
                "scheduled_departure": "01:30",
                "origin": "JFK",
            },
        )

    assert kathmandu.status_code == 200
    assert kathmandu.json()["forecast_time"] == "2026-11-05T08:45:00+05:45"
    assert ambiguous.status_code == 502


def test_weather_reports_actual_forecast_date_range(tmp_path: Path) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": True,
                "reason": "Parameter 'start_date' is out of allowed range from "
                "2026-08-03 to 2026-11-19",
            },
        )

    provider = OpenMeteoWeatherClient(
        "https://example.test", transport=httpx.MockTransport(respond)
    )
    with _client(create_app(_settings(tmp_path), flight_weather_provider=provider)) as client:
        response = client.post(
            "/api/v1/flight-delay/weather",
            json={
                "flight_date": "2026-11-21",
                "scheduled_departure": "20:28",
                "origin": "CDG",
            },
        )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "weather forecast available from 2026-08-03 to 2026-11-19 (UTC)"
    )


def test_flight_endpoints_are_anonymous_and_legacy_routes_removed(tmp_path: Path) -> None:
    provider = FixtureWeatherProvider()
    app = create_app(
        _settings(tmp_path),
        flight_weather_provider=provider,
        flight_delay_predictor=_trained_predictor(tmp_path),
    )

    with _client(app) as client:
        catalog = client.get("/api/v1/flight-delay/catalog")
        model = client.get("/api/v1/flight-delay/model")
        accepted = client.post(
            "/api/v1/flight-delay/predict",
            json=_manual_prediction(),
            headers={"origin": "http://127.0.0.1"},
        )
        weather = client.post(
            "/api/v1/flight-delay/weather",
            json={"flight_date": "2026-10-03", "scheduled_departure": "18:30", "origin": "JFK"},
        )
        rejected = client.post(
            "/api/v1/flight-delay/predict",
            json=_manual_prediction(),
            headers={"origin": "https://untrusted.example"},
        )
        private_history = client.get("/api/v1/lectures")

    assert catalog.status_code == 200
    assert model.status_code == 200
    assert rejected.status_code == 403
    assert accepted.status_code == 200
    assert weather.status_code == 200
    assert private_history.status_code == 404


def test_anonymous_flight_request_rate_is_limited(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path), flight_delay_predictor=_trained_predictor(tmp_path))
    with _client(app) as client:
        statuses = [
            client.post("/api/v1/flight-delay/predict", json=_manual_prediction()).status_code
            for _ in range(61)
        ]
        catalog = client.get("/api/v1/flight-delay/catalog")
    assert statuses[:60] == [200] * 60
    assert statuses[60] == 429
    assert catalog.status_code == 200


def test_json_logistic_artifact_is_loaded_without_sklearn(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        flight_delay_predictor=_trained_predictor(tmp_path),
    )

    with _client(app) as client:
        model = client.get("/api/v1/flight-delay/model")
        prediction = client.post("/api/v1/flight-delay/predict", json=_manual_prediction())

    assert model.status_code == 200
    assert model.json()["mode"] == "trained_logistic"
    assert model.json()["production_ready"] is True
    assert prediction.status_code == 200
    assert prediction.json()["model"]["model_id"] == "flight-logistic-fixture"
    assert prediction.json()["warnings"] == ["기상값을 사용자가 직접 입력했습니다."]


def test_invalid_configured_artifact_surfaces_error_instead_of_claiming_trained(
    tmp_path: Path,
) -> None:
    artifact_path = tmp_path / "broken.json"
    artifact_path.write_text("{}", encoding="utf-8")
    predictor = FlightDelayPredictor(artifact_path)

    assert predictor.status.mode == "unavailable"
    assert predictor.status.production_ready is False
    assert predictor.status.error is not None
    assert "schema" in predictor.status.error

    app = create_app(
        _settings(tmp_path),
        flight_delay_predictor=predictor,
    )
    with _client(app) as client:
        response = client.post("/api/v1/flight-delay/predict", json=_manual_prediction())
    assert response.status_code == 503


def test_korean_market_catalog_routing_and_cross_market_validation(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        flight_delay_predictor=_market_predictor(tmp_path),
    )
    korean = {
        **_manual_prediction(),
        "origin": "GMP",
        "destination": "CJU",
        "airline": "7C",
    }
    cross_market = {**korean, "destination": "LAX"}

    with _client(app) as client:
        catalog = client.get("/api/v1/flight-delay/catalog")
        model = client.get("/api/v1/flight-delay/model")
        prediction = client.post("/api/v1/flight-delay/predict", json=korean)
        rejected = client.post("/api/v1/flight-delay/predict", json=cross_market)

    airports = {item["code"]: item for item in catalog.json()["airports"]}
    carriers = {item["code"]: item for item in catalog.json()["carriers"]}
    assert airports["GMP"]["market"] == "KR"
    assert airports["JFK"]["market"] == "US"
    assert carriers["7C"]["markets"] == ["KR"]
    assert model.json()["model_id"] == "flight-delay-market-router"
    assert model.json()["production_ready"] is True
    assert prediction.status_code == 200
    assert prediction.json()["model"]["model_id"] == "kr-logistic-fixture"
    assert rejected.status_code == 422
