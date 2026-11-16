"""Anonymous local flight-delay API; the published site has its own Worker."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import RequestResponseEndpoint

from lecture_helper.config import Settings, validate_public_origin
from lecture_helper.flight_delay import (
    FlightDelayPredictor,
    FlightDelayRequest,
    FlightDelayResponse,
    FlightInputError,
    FlightModelStatus,
    FlightModelUnavailableError,
    OpenMeteoWeatherClient,
    WeatherLookupError,
    WeatherProvider,
    WeatherRequest,
    WeatherResponse,
    flight_catalog,
)

_STATIC_DIR = Path(__file__).with_name("static")


class RequestLimiter:
    """Bounded, process-local rate limit; not a distributed production limiter."""

    def __init__(self, window_seconds: float, max_keys: int = 10_000) -> None:
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._attempts: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def claim(self, limits: Mapping[str, int]) -> bool:
        now = time.monotonic()
        async with self._lock:
            recent = {
                key: [t for t in self._attempts.get(key, []) if now - t < self.window_seconds]
                for key in limits
            }
            if any(len(recent[key]) >= limit for key, limit in limits.items()):
                return False
            for key, timestamps in recent.items():
                timestamps.append(now)
                self._attempts[key] = timestamps
                self._attempts.move_to_end(key)
            while len(self._attempts) > self.max_keys:
                self._attempts.popitem(last=False)
            return True


def _request_host_allowed(host: str | None, public_origin: str | None = None) -> bool:
    if not host:
        return False
    try:
        target = urlsplit(f"//{host}")
        hostname, port = target.hostname, target.port
    except ValueError:
        return False
    if (
        hostname is None
        or target.username is not None
        or target.password is not None
        or target.path
        or target.query
        or target.fragment
    ):
        return False
    if hostname.lower() in {"localhost", "127.0.0.1", "::1"}:
        return True
    configured_origin = validate_public_origin(public_origin)
    if configured_origin is None:
        return False
    configured = urlsplit(configured_origin)
    default_port = 443 if configured.scheme == "https" else 80
    return hostname.lower() == (configured.hostname or "").lower() and (port or default_port) == (
        configured.port or default_port
    )


def _same_origin_allowed(request: Request, public_origin: str | None = None) -> bool:
    host = request.headers.get("host")
    if not _request_host_allowed(host, public_origin):
        return False
    assert host is not None
    target_hostname = urlsplit(f"//{host}").hostname
    is_loopback = bool(
        target_hostname and target_hostname.lower() in {"localhost", "127.0.0.1", "::1"}
    )
    origin = request.headers.get("origin")
    if origin is None:
        return is_loopback
    try:
        parsed = urlsplit(origin)
        parsed_port = parsed.port
    except ValueError:
        return False
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
    ):
        return False
    authority = parsed.hostname.lower()
    if ":" in authority:
        authority = f"[{authority}]"
    default_port = 443 if parsed.scheme == "https" else 80
    if parsed_port is not None and parsed_port != default_port:
        authority = f"{authority}:{parsed_port}"
    normalized_host = host.lower()
    if normalized_host.endswith(":80") and parsed.scheme == "http":
        normalized_host = normalized_host[:-3]
    elif normalized_host.endswith(":443") and parsed.scheme == "https":
        normalized_host = normalized_host[:-4]
    if authority != normalized_host:
        return False
    configured = validate_public_origin(public_origin)
    return not configured or is_loopback or origin.rstrip("/") == configured


def create_app(
    settings: Settings | None = None,
    *,
    flight_delay_predictor: FlightDelayPredictor | None = None,
    flight_weather_provider: WeatherProvider | None = None,
) -> FastAPI:
    resolved = settings or Settings.from_env()
    predictor = flight_delay_predictor or FlightDelayPredictor(
        resolved.flight_model_artifact, korean_artifact_path=resolved.flight_model_artifact_kr
    )
    weather_provider = flight_weather_provider or OpenMeteoWeatherClient(
        resolved.open_meteo_base_url, resolved.weather_timeout_seconds
    )
    limiter = RequestLimiter(60)
    app = FastAPI(title="항공편 지연 예측 API", version="0.3.0")
    app.mount(
        "/assets", StaticFiles(directory=_STATIC_DIR / "assets", check_dir=False), name="assets"
    )
    app.state.flight_delay_predictor = predictor
    app.state.flight_weather_provider = weather_provider

    @app.middleware("http")
    async def security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not _request_host_allowed(request.headers.get("host"), resolved.public_origin):
            response: Response = JSONResponse({"detail": "host not allowed"}, status_code=400)
        else:
            response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "microphone=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "img-src 'self' data:; font-src 'self'; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        if request.url.path.startswith("/api/v1/"):
            response.headers.setdefault("Cache-Control", "no-store")
        elif request.url.path == "/":
            response.headers["Cache-Control"] = "no-cache"
        elif request.url.path.startswith("/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    async def allow_flight_request(request: Request) -> None:
        if not _same_origin_allowed(request, resolved.public_origin):
            raise HTTPException(status_code=403, detail="요청 출처 확인 실패")
        client_host = request.client.host if request.client else "unknown"
        if not await limiter.claim({f"flight:{client_host}": 60, "flight:all": 600}):
            raise HTTPException(
                status_code=429, detail="요청이 너무 많습니다. 잠시 후 다시 시도하세요."
            )

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(_STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/flight-delay/catalog")
    async def flight_delay_catalog() -> dict[str, object]:
        return flight_catalog()

    @app.get("/api/v1/flight-delay/model", response_model=FlightModelStatus)
    async def flight_delay_model() -> FlightModelStatus:
        return predictor.status

    @app.post("/api/v1/flight-delay/weather", response_model=WeatherResponse)
    async def flight_delay_weather(
        payload: WeatherRequest, _: None = Depends(allow_flight_request)
    ) -> WeatherResponse:
        try:
            return await weather_provider.fetch(payload)
        except WeatherLookupError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/v1/flight-delay/predict", response_model=FlightDelayResponse)
    async def predict_flight_delay(
        payload: FlightDelayRequest, _: None = Depends(allow_flight_request)
    ) -> FlightDelayResponse:
        try:
            return predictor.predict(payload)
        except FlightInputError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except FlightModelUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    return app


app = create_app()
