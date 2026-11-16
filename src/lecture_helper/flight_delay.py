from __future__ import annotations

import csv
import json
import math
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DELAY_THRESHOLD_MINUTES = 15
FlightMarket = Literal["US", "KR"]


@dataclass(frozen=True, slots=True)
class Airport:
    code: str
    name: str
    city: str
    latitude: float
    longitude: float
    timezone: str
    market: FlightMarket = "US"
    country: str = "United States"
    prediction_origin: bool = True


@dataclass(frozen=True, slots=True)
class Carrier:
    code: str
    name: str
    markets: tuple[FlightMarket, ...] = ("US",)


_AIRPORT_DATA = (
    (
        "ATL",
        "Hartsfield-Jackson Atlanta International",
        "Atlanta",
        33.6407,
        -84.4277,
        "America/New_York",
    ),
    ("BOS", "Boston Logan International", "Boston", 42.3656, -71.0096, "America/New_York"),
    (
        "BWI",
        "Baltimore/Washington International",
        "Baltimore",
        39.1774,
        -76.6684,
        "America/New_York",
    ),
    ("CLT", "Charlotte Douglas International", "Charlotte", 35.2140, -80.9431, "America/New_York"),
    (
        "DCA",
        "Ronald Reagan Washington National",
        "Washington",
        38.8512,
        -77.0402,
        "America/New_York",
    ),
    ("DEN", "Denver International", "Denver", 39.8561, -104.6737, "America/Denver"),
    ("DFW", "Dallas Fort Worth International", "Dallas", 32.8998, -97.0403, "America/Chicago"),
    ("DTW", "Detroit Metropolitan", "Detroit", 42.2162, -83.3554, "America/Detroit"),
    ("EWR", "Newark Liberty International", "Newark", 40.6895, -74.1745, "America/New_York"),
    (
        "FLL",
        "Fort Lauderdale-Hollywood International",
        "Fort Lauderdale",
        26.0726,
        -80.1527,
        "America/New_York",
    ),
    ("HNL", "Daniel K. Inouye International", "Honolulu", 21.3187, -157.9225, "Pacific/Honolulu"),
    ("IAD", "Washington Dulles International", "Washington", 38.9531, -77.4565, "America/New_York"),
    ("IAH", "George Bush Intercontinental", "Houston", 29.9902, -95.3368, "America/Chicago"),
    ("JFK", "John F. Kennedy International", "New York", 40.6413, -73.7781, "America/New_York"),
    ("LAS", "Harry Reid International", "Las Vegas", 36.0840, -115.1537, "America/Los_Angeles"),
    ("LAX", "Los Angeles International", "Los Angeles", 33.9416, -118.4085, "America/Los_Angeles"),
    ("LGA", "LaGuardia", "New York", 40.7769, -73.8740, "America/New_York"),
    ("MCO", "Orlando International", "Orlando", 28.4312, -81.3081, "America/New_York"),
    ("MDW", "Chicago Midway International", "Chicago", 41.7868, -87.7522, "America/Chicago"),
    ("MIA", "Miami International", "Miami", 25.7959, -80.2870, "America/New_York"),
    (
        "MSP",
        "Minneapolis-Saint Paul International",
        "Minneapolis",
        44.8848,
        -93.2223,
        "America/Chicago",
    ),
    ("ORD", "O'Hare International", "Chicago", 41.9742, -87.9073, "America/Chicago"),
    ("PDX", "Portland International", "Portland", 45.5898, -122.5951, "America/Los_Angeles"),
    ("PHL", "Philadelphia International", "Philadelphia", 39.8744, -75.2424, "America/New_York"),
    ("PHX", "Phoenix Sky Harbor International", "Phoenix", 33.4352, -112.0101, "America/Phoenix"),
    ("SAN", "San Diego International", "San Diego", 32.7338, -117.1933, "America/Los_Angeles"),
    ("SEA", "Seattle-Tacoma International", "Seattle", 47.4502, -122.3088, "America/Los_Angeles"),
    (
        "SFO",
        "San Francisco International",
        "San Francisco",
        37.6213,
        -122.3790,
        "America/Los_Angeles",
    ),
    ("SLC", "Salt Lake City International", "Salt Lake City", 40.7899, -111.9791, "America/Denver"),
    ("TPA", "Tampa International", "Tampa", 27.9755, -82.5332, "America/New_York"),
)
_KOREAN_AIRPORT_DATA = (
    ("ICN", "Incheon International", "Incheon", 37.4602, 126.4407),
    ("GMP", "Gimpo International", "Seoul", 37.5583, 126.7906),
    ("CJU", "Jeju International", "Jeju", 33.5104, 126.4914),
    ("PUS", "Gimhae International", "Busan", 35.1795, 128.9382),
    ("TAE", "Daegu International", "Daegu", 35.8941, 128.6589),
    ("CJJ", "Cheongju International", "Cheongju", 36.7166, 127.4991),
    ("KWJ", "Gwangju Airport", "Gwangju", 35.1264, 126.8089),
    ("RSU", "Yeosu Airport", "Yeosu", 34.8423, 127.6169),
    ("USN", "Ulsan Airport", "Ulsan", 35.5935, 129.3517),
    ("HIN", "Sacheon Airport", "Sacheon", 35.0885, 128.0717),
    ("KUV", "Gunsan Airport", "Gunsan", 35.9038, 126.6159),
    ("WJU", "Wonju Airport", "Wonju", 37.4381, 127.9604),
    ("YNY", "Yangyang International", "Yangyang", 38.0613, 128.6692),
    ("KPO", "Pohang-Gyeongju Airport", "Pohang", 35.9879, 129.4205),
    ("MWX", "Muan International", "Muan", 34.9914, 126.3828),
)
_KOREAN_MODEL_ORIGINS = frozenset({"ICN", "GMP", "CJU", "PUS", "TAE", "CJJ"})
AIRPORTS = (
    *(Airport(*values) for values in _AIRPORT_DATA),
    *(
        Airport(
            code,
            name,
            city,
            latitude,
            longitude,
            "Asia/Seoul",
            "KR",
            "South Korea",
            code in _KOREAN_MODEL_ORIGINS,
        )
        for code, name, city, latitude, longitude in _KOREAN_AIRPORT_DATA
    ),
)
CARRIERS = (
    Carrier("AA", "American Airlines"),
    Carrier("AS", "Alaska Airlines"),
    Carrier("B6", "JetBlue Airways"),
    Carrier("DL", "Delta Air Lines"),
    Carrier("F9", "Frontier Airlines"),
    Carrier("G4", "Allegiant Air"),
    Carrier("HA", "Hawaiian Airlines"),
    Carrier("MQ", "Envoy Air"),
    Carrier("NK", "Spirit Airlines"),
    Carrier("OO", "SkyWest Airlines"),
    Carrier("UA", "United Airlines"),
    Carrier("WN", "Southwest Airlines"),
    Carrier("YV", "Mesa Airlines"),
    Carrier("YX", "Republic Airways"),
    Carrier("KE", "Korean Air", ("KR",)),
    Carrier("OZ", "Asiana Airlines", ("KR",)),
    Carrier("7C", "Jeju Air", ("KR",)),
    Carrier("LJ", "Jin Air", ("KR",)),
    Carrier("TW", "T'way Air", ("KR",)),
    Carrier("ZE", "Eastar Jet", ("KR",)),
    Carrier("BX", "Air Busan", ("KR",)),
    Carrier("RS", "Air Seoul", ("KR",)),
    Carrier("RF", "Aero K", ("KR",)),
    Carrier("YP", "Air Premia", ("KR",)),
    Carrier("4H", "Hi Air", ("KR",)),
    Carrier("4V", "Fly Gangwon", ("KR",)),
)
_AIRPORT_BY_CODE = {airport.code: airport for airport in AIRPORTS}
_CARRIER_BY_CODE = {carrier.code: carrier for carrier in CARRIERS}
_CATEGORY_FEATURE = re.compile(r"^(origin|destination|airline)_([A-Z0-9]+)$")


@dataclass(frozen=True, slots=True)
class InternationalAirport:
    code: str
    name: str
    city: str
    country: str
    latitude: float
    longitude: float
    timezone: str


@lru_cache(maxsize=1)
def international_airports() -> dict[str, InternationalAirport]:
    """Load airport reference data, not an inventory of currently operated routes."""
    airports: dict[str, InternationalAirport] = {}
    source = Path(__file__).parent / "data" / "openflights-airports.dat"
    with source.open(encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if len(row) < 14:
                continue
            _, name, city, country, code, _, lat, lon, _, _, _, zone, kind, _ = row[:14]
            if (
                kind != "airport"
                or not re.fullmatch(r"[A-Z]{3}", code)
                or country == "South Korea"
                or code in airports
                or code in _AIRPORT_BY_CODE and _AIRPORT_BY_CODE[code].market == "KR"
            ):
                continue
            try:
                latitude, longitude = float(lat), float(lon)
                ZoneInfo(zone)
            except (ValueError, ZoneInfoNotFoundError):
                continue
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                continue
            airports[code] = InternationalAirport(
                code, name, city, country, latitude, longitude, zone
            )
    return airports


def weather_airport(code: str) -> Airport | InternationalAirport | None:
    return _AIRPORT_BY_CODE.get(code) or international_airports().get(code)


def _normalize_code(value: str) -> str:
    return value.strip().upper()


class WeatherRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flight_date: date
    scheduled_departure: time
    origin: str = Field(min_length=3, max_length=3)

    @field_validator("origin")
    @classmethod
    def normalize_origin(cls, value: str) -> str:
        code = _normalize_code(value)
        if weather_airport(code) is None:
            raise ValueError("unsupported origin airport")
        return code

    @field_validator("scheduled_departure")
    @classmethod
    def reject_offset_time(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("scheduled_departure must be local airport time without offset")
        return value


class WeatherObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["manual", "open_meteo_forecast"]
    forecast_time: str | None = None
    temperature_c: float = Field(ge=-100, le=70)
    precipitation_mm: float = Field(ge=0, le=500)
    snowfall_cm: float = Field(ge=0, le=100)
    wind_speed_kmh: float = Field(ge=0, le=500)
    visibility_m: float = Field(ge=0, le=250_000)


class WeatherResponse(WeatherObservation):
    source: Literal["open_meteo_forecast"] = "open_meteo_forecast"
    forecast_time: str


class FlightDelayRequest(WeatherRequest):
    destination: str = Field(min_length=3, max_length=3)
    airline: str = Field(min_length=2, max_length=2)
    weather: WeatherObservation | None = None

    @field_validator("destination")
    @classmethod
    def normalize_destination(cls, value: str) -> str:
        code = _normalize_code(value)
        if code not in _AIRPORT_BY_CODE:
            raise ValueError("unsupported destination airport")
        return code

    @field_validator("airline")
    @classmethod
    def normalize_airline(cls, value: str) -> str:
        code = _normalize_code(value)
        if code not in _CARRIER_BY_CODE:
            raise ValueError("unsupported airline")
        return code

    @model_validator(mode="after")
    def validate_route(self) -> FlightDelayRequest:
        if self.origin == self.destination:
            raise ValueError("origin and destination must differ")
        if self.origin not in _AIRPORT_BY_CODE:
            raise ValueError("origin airport is outside the trained model scope")
        origin_airport = _AIRPORT_BY_CODE[self.origin]
        if not origin_airport.prediction_origin:
            raise ValueError("origin airport is outside the trained model scope")
        origin_market = origin_airport.market
        if _AIRPORT_BY_CODE[self.destination].market != origin_market:
            raise ValueError("origin and destination must be in the same market")
        if origin_market not in _CARRIER_BY_CODE[self.airline].markets:
            raise ValueError("airline is unavailable in the selected market")
        return self


class Factor(BaseModel):
    feature: str
    label: str
    direction: Literal["increase", "decrease"]
    contribution: float


class FlightModelStatus(BaseModel):
    mode: Literal["trained_logistic", "unavailable"]
    production_ready: bool
    model_id: str
    version: str
    delay_threshold_minutes: int = DELAY_THRESHOLD_MINUTES
    trained_at: str | None = None
    training_period: dict[str, str] | None = None
    split_strategy: str | None = None
    metrics: dict[str, float | None] | None = None
    decision_threshold: float = Field(default=0.5, gt=0, lt=1)
    positive_class: int = 1
    training_rows: int | None = Field(default=None, ge=1)
    test_rows: int | None = Field(default=None, ge=1)
    error: str | None = None


class FlightDelayResponse(BaseModel):
    prediction_id: str
    delay_probability: float = Field(ge=0, le=1)
    predicted_class: Literal[0, 1]
    delay_threshold_minutes: int = DELAY_THRESHOLD_MINUTES
    factors: list[Factor]
    model: FlightModelStatus
    weather: WeatherObservation | None
    warnings: list[str]


class WeatherLookupError(RuntimeError):
    pass


class FlightModelUnavailableError(RuntimeError):
    pass


class FlightInputError(ValueError):
    pass


class WeatherProvider(Protocol):
    async def fetch(self, request: WeatherRequest) -> WeatherResponse: ...


class OpenMeteoWeatherClient:
    _HOURLY_FIELDS = (
        "temperature_2m",
        "precipitation",
        "snowfall",
        "wind_speed_10m",
        "visibility",
    )

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 10.0,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = base_url
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    async def fetch(self, request: WeatherRequest) -> WeatherResponse:
        airport = weather_airport(request.origin)
        if airport is None:
            raise WeatherLookupError("unsupported airport")
        local_zone = ZoneInfo(airport.timezone)
        local_time = datetime.combine(request.flight_date, request.scheduled_departure)
        scheduled = local_time.replace(tzinfo=local_zone)
        if scheduled.astimezone(UTC).astimezone(local_zone).replace(tzinfo=None) != local_time:
            raise WeatherLookupError("local time does not exist because of a timezone change")
        alternate = local_time.replace(tzinfo=local_zone, fold=1)
        if scheduled.utcoffset() != alternate.utcoffset():
            raise WeatherLookupError("local time is ambiguous because of a timezone change")
        target_utc = scheduled.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        params: dict[str, str | float] = {
            "latitude": airport.latitude,
            "longitude": airport.longitude,
            "hourly": ",".join(self._HOURLY_FIELDS),
            "timezone": "UTC",
            "timeformat": "unixtime",
            "start_date": target_utc.date().isoformat(),
            "end_date": target_utc.date().isoformat(),
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                response = await client.get(self.base_url, params=params)
                if response.is_error:
                    if response.status_code == 429:
                        raise WeatherLookupError("weather provider rate limited")
                    try:
                        detail = response.json()
                    except ValueError:
                        detail = {}
                    reason = detail.get("reason", "") if isinstance(detail, dict) else ""
                    if isinstance(reason, str):
                        match = re.search(
                            r"out of allowed range from (\d{4}-\d{2}-\d{2}) to "
                            r"(\d{4}-\d{2}-\d{2})",
                            reason,
                        )
                        if match:
                            raise WeatherLookupError(
                                f"weather forecast available from {match[1]} to {match[2]} (UTC)"
                            )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise WeatherLookupError("weather provider request failed") from exc

        hourly = payload.get("hourly")
        if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
            raise WeatherLookupError("weather provider returned no hourly data")
        try:
            index = hourly["time"].index(int(target_utc.timestamp()))
        except (ValueError, IndexError) as exc:
            raise WeatherLookupError("scheduled hour is outside the weather forecast") from exc
        values = {field: self._hourly_number(hourly, field, index) for field in self._HOURLY_FIELDS}
        return WeatherResponse(
            forecast_time=target_utc.astimezone(local_zone).isoformat(),
            temperature_c=values["temperature_2m"],
            precipitation_mm=values["precipitation"],
            snowfall_cm=values["snowfall"],
            wind_speed_kmh=values["wind_speed_10m"],
            visibility_m=values["visibility"],
        )

    @staticmethod
    def _hourly_number(hourly: dict[str, Any], field: str, index: int) -> float:
        series = hourly.get(field)
        if not isinstance(series, list) or index >= len(series):
            raise WeatherLookupError(f"weather provider omitted {field}")
        value = series[index]
        if not isinstance(value, int | float) or not math.isfinite(float(value)):
            raise WeatherLookupError(f"weather provider returned invalid {field}")
        return float(value)


@dataclass(frozen=True, slots=True)
class ArtifactFeature:
    name: str
    coefficient: float
    mean: float
    scale: float


@dataclass(frozen=True, slots=True)
class LogisticArtifact:
    status: FlightModelStatus
    intercept: float
    features: tuple[ArtifactFeature, ...]
    market: FlightMarket | None = None


_NUMERIC_FEATURES = frozenset(
    {
        "hour_sin",
        "hour_cos",
        "month_sin",
        "month_cos",
        "is_weekend",
        "temperature_c",
        "precipitation_mm",
        "snowfall_cm",
        "wind_speed_kmh",
        "visibility_km",
    }
)
WEATHER_FEATURES = frozenset(
    {
        "temperature_c",
        "precipitation_mm",
        "snowfall_cm",
        "wind_speed_kmh",
        "visibility_km",
    }
)


def load_logistic_artifact(path: Path) -> LogisticArtifact:
    if path.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("flight model artifact exceeds 5 MiB")
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("unsupported flight model artifact schema")
    if payload.get("delay_threshold_minutes") != DELAY_THRESHOLD_MINUTES:
        raise ValueError("flight model delay threshold must be 15 minutes")
    intercept = _finite_number(payload.get("intercept"), "intercept")
    raw_features = payload.get("features")
    if not isinstance(raw_features, list) or not raw_features:
        raise ValueError("flight model artifact has no features")

    seen: set[str] = set()
    features: list[ArtifactFeature] = []
    for item in raw_features:
        if not isinstance(item, dict):
            raise ValueError("invalid flight model feature")
        name = item.get("name")
        if not isinstance(name, str) or not _supported_feature(name):
            raise ValueError(f"unsupported flight model feature: {name!r}")
        if name in seen:
            raise ValueError(f"duplicate flight model feature: {name}")
        seen.add(name)
        coefficient = _finite_number(item.get("coefficient"), f"{name}.coefficient")
        mean = _finite_number(item.get("mean", 0), f"{name}.mean")
        scale = _finite_number(item.get("scale", 1), f"{name}.scale")
        if scale <= 0:
            raise ValueError(f"{name}.scale must be positive")
        features.append(ArtifactFeature(name, coefficient, mean, scale))

    training_period = payload.get("training_period")
    if training_period is not None and not (
        isinstance(training_period, dict)
        and isinstance(training_period.get("start"), str)
        and isinstance(training_period.get("end"), str)
    ):
        raise ValueError("invalid flight model training_period")
    metrics = _metrics(payload.get("metrics"))
    raw_comparison = payload.get("comparison")
    comparison = raw_comparison if isinstance(raw_comparison, dict) else {}
    fallback_training_rows = comparison.get("final_train_rows", comparison.get("train_rows"))
    training_rows = _optional_positive_int(
        payload.get("training_rows", fallback_training_rows),
        "training_rows",
    )
    test_rows = _optional_positive_int(
        payload.get("test_rows", comparison.get("final_test_rows", comparison.get("test_rows"))),
        "test_rows",
    )
    default_threshold = metrics.get("decision_threshold", 0.5) if metrics else 0.5
    decision_threshold = _finite_number(
        payload.get("decision_threshold", default_threshold), "decision_threshold"
    )
    if not 0 < decision_threshold < 1:
        raise ValueError("decision_threshold must be between 0 and 1")
    positive_class = payload.get("positive_class", 1)
    if positive_class != 1:
        raise ValueError("positive_class must be 1 for departure delay")
    status = FlightModelStatus(
        mode="trained_logistic",
        production_ready=True,
        model_id=_required_text(payload, "model_id"),
        version=_required_text(payload, "version"),
        trained_at=_optional_text(payload, "trained_at"),
        training_period=training_period,
        split_strategy=_optional_text(payload, "split_strategy"),
        metrics=metrics,
        decision_threshold=decision_threshold,
        positive_class=1,
        training_rows=training_rows,
        test_rows=test_rows,
    )
    raw_market = payload.get("market")
    if raw_market is not None and raw_market not in {"US", "KR"}:
        raise ValueError("invalid flight model market")
    return LogisticArtifact(
        status,
        intercept,
        tuple(features),
        raw_market,
    )


def _finite_number(value: object, field: str) -> float:
    if not isinstance(value, int | float) or not math.isfinite(float(value)):
        raise ValueError(f"{field} must be a finite number")
    return float(value)


def _required_text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _optional_text(payload: dict[str, Any], field: str) -> str | None:
    value = payload.get(field)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _optional_positive_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _metrics(value: object) -> dict[str, float | None] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("invalid flight model metrics")
    result: dict[str, float | None] = {}
    for key, metric in value.items():
        if not isinstance(key, str) or metric is not None and not isinstance(metric, int | float):
            raise ValueError("invalid flight model metric")
        result[key] = None if metric is None else _finite_number(metric, f"metrics.{key}")
    return result


def _supported_feature(name: str) -> bool:
    return name in _NUMERIC_FEATURES or _CATEGORY_FEATURE.fullmatch(name) is not None


class FlightDelayPredictor:
    def __init__(
        self,
        artifact_path: Path | None = None,
        *,
        korean_artifact_path: Path | None = None,
    ):
        self._multi_market = korean_artifact_path is not None
        self._artifacts: dict[FlightMarket, LogisticArtifact] = {}
        self._statuses: dict[FlightMarket, FlightModelStatus] = {
            "US": self._load_market("US", artifact_path),
        }
        if self._multi_market:
            self._statuses["KR"] = self._load_market("KR", korean_artifact_path)

    def _load_market(
        self,
        market: FlightMarket,
        artifact_path: Path | None,
    ) -> FlightModelStatus:
        if artifact_path is None:
            return FlightModelStatus(
                mode="unavailable",
                production_ready=False,
                model_id=(
                    "flight-delay-model"
                    if market == "US" and not self._multi_market
                    else f"flight-delay-model-{market.lower()}"
                ),
                version="unconfigured",
                error="model artifact is not configured",
            )
        try:
            artifact = load_logistic_artifact(artifact_path)
            if artifact.market is not None and artifact.market != market:
                raise ValueError(
                    f"flight model market {artifact.market} does not match configured {market}"
                )
            self._artifacts[market] = artifact
            return artifact.status
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return FlightModelStatus(
                mode="unavailable",
                production_ready=False,
                model_id=artifact_path.name,
                version="unknown",
                error=f"{type(exc).__name__}: {exc}",
            )

    @property
    def status(self) -> FlightModelStatus:
        if not self._multi_market:
            return self._statuses["US"].model_copy(deep=True)
        statuses = self._statuses.values()
        ready = all(status.production_ready for status in statuses)
        versions = "+".join(
            f"{market.lower()}:{status.version}"
            for market, status in self._statuses.items()
        )
        errors = [
            f"{market}: {status.error}"
            for market, status in self._statuses.items()
            if status.error
        ]
        return FlightModelStatus(
            mode="trained_logistic" if ready else "unavailable",
            production_ready=ready,
            model_id="flight-delay-market-router",
            version=versions,
            split_strategy="market-specific temporal holdout" if ready else None,
            error="; ".join(errors) or None,
        )

    def status_for_market(self, market: FlightMarket) -> FlightModelStatus:
        status = self._statuses.get(market)
        if status is None:
            return FlightModelStatus(
                mode="unavailable",
                production_ready=False,
                model_id=f"flight-delay-model-{market.lower()}",
                version="unconfigured",
                error="model artifact is not configured",
            )
        return status.model_copy(deep=True)

    def predict(self, request: FlightDelayRequest) -> FlightDelayResponse:
        market = _AIRPORT_BY_CODE[request.origin].market
        artifact = self._artifacts.get(market)
        if artifact is None:
            status = self.status_for_market(market)
            raise FlightModelUnavailableError(status.error or "flight model unavailable")
        logit, factors = self._logistic(request, artifact)
        warnings: list[str] = []
        if market == "KR":
            warnings.append(
                "국내 모델은 FOIS 기준(주기장 출발 15분 초과) 라벨을 사용합니다."
            )
        if not any(feature.name in WEATHER_FEATURES for feature in artifact.features):
            warnings.append("현재 학습 모델은 기상값을 피처로 사용하지 않습니다.")
        if request.weather is not None and request.weather.source == "manual":
            warnings.append("기상값을 사용자가 직접 입력했습니다.")
        probability = 1 / (1 + math.exp(-max(-35.0, min(35.0, logit))))
        return FlightDelayResponse(
            prediction_id=str(uuid.uuid4()),
            delay_probability=round(probability, 6),
            predicted_class=int(probability >= artifact.status.decision_threshold),
            factors=factors[:6],
            model=artifact.status.model_copy(deep=True),
            weather=request.weather,
            warnings=warnings,
        )

    def _logistic(
        self, request: FlightDelayRequest, artifact: LogisticArtifact
    ) -> tuple[float, list[Factor]]:
        terms: list[tuple[str, str, float]] = []
        logit = artifact.intercept
        for feature in artifact.features:
            raw_value = _feature_value(feature.name, request)
            contribution = feature.coefficient * ((raw_value - feature.mean) / feature.scale)
            logit += contribution
            if abs(contribution) >= 1e-12:
                terms.append((feature.name, _feature_label(feature.name), contribution))
        return logit, _rank_factors(terms)


def _feature_value(name: str, request: FlightDelayRequest) -> float:
    hour = request.scheduled_departure.hour + request.scheduled_departure.minute / 60
    hour_angle = 2 * math.pi * hour / 24
    month_angle = 2 * math.pi * (request.flight_date.month - 1) / 12
    numeric: dict[str, float] = {
        "hour_sin": math.sin(hour_angle),
        "hour_cos": math.cos(hour_angle),
        "month_sin": math.sin(month_angle),
        "month_cos": math.cos(month_angle),
        "is_weekend": float(request.flight_date.weekday() >= 5),
    }
    if request.weather is not None:
        numeric.update(
            {
                "temperature_c": request.weather.temperature_c,
                "precipitation_mm": request.weather.precipitation_mm,
                "snowfall_cm": request.weather.snowfall_cm,
                "wind_speed_kmh": request.weather.wind_speed_kmh,
                "visibility_km": request.weather.visibility_m / 1000,
            }
        )
    if name in numeric:
        return numeric[name]
    if name in WEATHER_FEATURES:
        raise FlightInputError("weather input is required by the configured model")
    match = _CATEGORY_FEATURE.fullmatch(name)
    if match is None:
        raise FlightModelUnavailableError(f"unsupported feature at prediction: {name}")
    group, category = match.groups()
    selected = {
        "origin": request.origin,
        "destination": request.destination,
        "airline": request.airline,
    }[group]
    return float(selected == category)


def _rank_factors(values: list[tuple[str, str, float]]) -> list[Factor]:
    return [
        Factor(
            feature=feature,
            label=label,
            direction="increase" if contribution >= 0 else "decrease",
            contribution=round(contribution, 6),
        )
        for feature, label, contribution in sorted(
            values, key=lambda item: abs(item[2]), reverse=True
        )
    ]


def _feature_label(name: str) -> str:
    labels = {
        "hour_sin": "출발 시각(주기 성분)",
        "hour_cos": "출발 시각(주기 성분)",
        "month_sin": "운항 월(주기 성분)",
        "month_cos": "운항 월(주기 성분)",
        "is_weekend": "주말 여부",
        "temperature_c": "기온",
        "precipitation_mm": "시간당 강수량",
        "snowfall_cm": "시간당 적설량",
        "wind_speed_kmh": "풍속",
        "visibility_km": "가시거리",
    }
    match = _CATEGORY_FEATURE.fullmatch(name)
    if match:
        group, category = match.groups()
        prefix = {"origin": "출발 공항", "destination": "도착 공항", "airline": "항공사"}[group]
        return f"{prefix} {category}"
    return labels.get(name, name)


def flight_catalog() -> dict[str, object]:
    return {
        "delay_threshold_minutes": DELAY_THRESHOLD_MINUTES,
        "airports": [
            {
                "code": airport.code,
                "name": airport.name,
                "city": airport.city,
                "latitude": airport.latitude,
                "longitude": airport.longitude,
                "timezone": airport.timezone,
                "market": airport.market,
                "country": airport.country,
                "prediction_origin": airport.prediction_origin,
            }
            for airport in AIRPORTS
        ],
        "international_airports": [
            {
                "code": airport.code,
                "name": airport.name,
                "city": airport.city,
                "country": airport.country,
                "timezone": airport.timezone,
            }
            for airport in international_airports().values()
        ],
        "carriers": [
            {
                "code": carrier.code,
                "name": carrier.name,
                "markets": list(carrier.markets),
            }
            for carrier in CARRIERS
        ],
    }
