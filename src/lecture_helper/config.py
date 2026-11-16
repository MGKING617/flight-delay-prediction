"""Configuration for the local flight-delay service."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


def validate_public_origin(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    candidate = value.strip().rstrip("/")
    try:
        parsed = urlsplit(candidate)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("PUBLIC_ORIGIN must be a valid origin") from exc
    if (
        hostname is None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("PUBLIC_ORIGIN must contain only scheme, host, and optional port")
    loopback = hostname.lower() in {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme != "https" and not (parsed.scheme == "http" and loopback):
        raise ValueError("PUBLIC_ORIGIN must use HTTPS outside localhost")
    normalized_host = hostname.lower()
    if ":" in normalized_host:
        normalized_host = f"[{normalized_host}]"
    default_port = 443 if parsed.scheme == "https" else 80
    if port is not None and port != default_port:
        normalized_host = f"{normalized_host}:{port}"
    return f"{parsed.scheme}://{normalized_host}"


def validate_open_meteo_base_url(value: str) -> str:
    candidate = value.strip()
    try:
        parsed = urlsplit(candidate)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("OPEN_METEO_BASE_URL must be a valid URL") from exc
    if (
        not candidate
        or candidate != value
        or hostname is None
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("OPEN_METEO_BASE_URL must be a valid URL without credentials")
    loopback = hostname.lower() in {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme != "https" and not (parsed.scheme == "http" and loopback):
        raise ValueError("OPEN_METEO_BASE_URL must use HTTPS outside localhost")
    return candidate.rstrip("/")


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8877
    flight_model_artifact: Path | None = None
    flight_model_artifact_kr: Path | None = None
    open_meteo_base_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_timeout_seconds: float = 10.0
    public_origin: str | None = None

    @classmethod
    def from_env(cls) -> Settings:
        us_artifact = os.getenv("FLIGHT_MODEL_ARTIFACT")
        kr_artifact = os.getenv("FLIGHT_MODEL_ARTIFACT_KR")
        timeout = float(os.getenv("WEATHER_TIMEOUT_SECONDS", "10"))
        if not 0 < timeout <= 120:
            raise ValueError("WEATHER_TIMEOUT_SECONDS must be between 0 and 120")
        return cls(
            host=os.getenv("FLIGHT_HOST", "127.0.0.1"),
            port=int(os.getenv("FLIGHT_PORT", "8877")),
            flight_model_artifact=Path(us_artifact) if us_artifact else None,
            flight_model_artifact_kr=Path(kr_artifact) if kr_artifact else None,
            open_meteo_base_url=validate_open_meteo_base_url(
                os.getenv("OPEN_METEO_BASE_URL", "https://api.open-meteo.com/v1/forecast")
            ),
            weather_timeout_seconds=timeout,
            public_origin=validate_public_origin(os.getenv("PUBLIC_ORIGIN")),
        )
