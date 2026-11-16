"""Acquire a bounded set of archived origin forecasts for international evaluation."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from lecture_helper.flight_delay import AIRPORTS
from lecture_helper.forecast_acquisition import FORECAST_URL, VARIABLES

ROOT = Path("data/raw/weather_experiment/forecasts/KR")
MANIFEST = Path("data/raw/weather_experiment/forecasts/international_2026_manifest.jsonl")
ORIGINS = {"ICN", "GMP", "CJU", "PUS", "TAE", "CJJ"}


def acquire(*, november: bool = False) -> None:
    root = ROOT.parent / "KR-NOV" if november else ROOT
    manifest = MANIFEST.with_name("international_2026_nov_manifest.jsonl") if november else MANIFEST
    start = "2026-10-31" if november else "2026-01-01"
    end = "2026-11-15" if november else "2026-10-31"
    recorded = {}
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            recorded[entry["path"]] = entry["sha256"]
    airports = [airport for airport in AIRPORTS if airport.code in ORIGINS]
    if {airport.code for airport in airports} != ORIGINS:
        raise ValueError("Origin airport reference data incomplete")
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        for airport in airports:
            path = root / airport.code / "2026.json"
            if path.exists():
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if recorded.get(str(path)) != digest:
                    raise FileExistsError(f"Existing forecast is not verified by manifest: {path}")
                print(f"Forecast already verified for {airport.code}", flush=True)
                continue
            params = {
                "latitude": str(airport.latitude),
                "longitude": str(airport.longitude),
                "start_date": start,
                "end_date": end,
                "timezone": "UTC",
                "models": "jma_gsm",
                "hourly": ",".join(f"{variable}_previous_day2" for variable in VARIABLES),
            }
            response = client.get(FORECAST_URL, params=params)
            response.raise_for_status()
            value = response.json()
            if not isinstance(value.get("hourly", {}).get("time"), list):
                raise ValueError(f"Forecast response missing hourly times: {airport.code}")
            if len(response.content) > 10_000_000:
                raise ValueError("Unexpectedly large forecast response")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as handle:
                handle.write(response.content)
            record = {
                "path": str(path),
                "source": FORECAST_URL,
                "parameters": params,
                "retrieved_at": datetime.now(UTC).isoformat(),
                "bytes": len(response.content),
                "sha256": hashlib.sha256(response.content).hexdigest(),
            }
            with manifest.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(f"Forecast saved for {airport.code}", flush=True)
            time.sleep(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--november", action="store_true")
    acquire(november=parser.parse_args().november)
