"""Acquire reproducible flight schedules and archived forecast snapshots.

All outputs are unmodified upstream responses in ignored data directories.
The previous-runs API exposes nominal lead time, not actual publication time.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from lecture_helper.flight_delay import AIRPORTS
from lecture_helper.korean_flight_data import KOREAN_AIRPORTS, month_windows

ROOT = Path("data/raw/weather_experiment")
USER_AGENT = "flight-delay-term-project/0.2 (academic research)"
FORECAST_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
ARRIVAL_URL = "https://airportal.go.kr/airport/exportDepArr.do"
VARIABLES = ("temperature_2m", "precipitation", "snowfall", "wind_speed_10m")


def acquire(kind: str, max_bytes: int) -> None:
    root = ROOT / kind
    root.mkdir(parents=True, exist_ok=True)
    used = sum(p.stat().st_size for p in ROOT.rglob("*") if p.is_file())
    if used >= max_bytes:
        raise RuntimeError("Combined acquisition byte limit already reached")
    tasks: list[tuple[Path, str, dict[str, str]]] = []
    if kind == "arrivals":
        for korean_airport in KOREAN_AIRPORTS:
            for start, end in month_windows(date(2024, 1, 1), date(2025, 12, 31)):
                path = root / korean_airport.iata / f"{start:%Y-%m}.xlsx"
                params = {
                    "searchContext": "arrival",
                    "ymd1": start.strftime("%Y%m%d"),
                    "ymd2": end.strftime("%Y%m%d"),
                    "loadType": "",
                    "arrAirport": korean_airport.icao,
                }
                tasks.append((path, ARRIVAL_URL, params))
    else:
        for airport in AIRPORTS:
            years = (2024, 2025) if airport.market == "KR" else (2021, 2022, 2023)
            for year in years:
                path = root / airport.market / airport.code / f"{year}.json"
                params = {
                    "latitude": str(airport.latitude),
                    "longitude": str(airport.longitude),
                    "start_date": f"{year}-01-01",
                    "end_date": f"{year}-12-31",
                    "timezone": "UTC",
                    "models": "jma_gsm",
                    "hourly": ",".join(
                        f"{var}_previous_day{lead}" for lead in (2, 3) for var in VARIABLES
                    ),
                }
                tasks.append((path, FORECAST_URL, params))
    print(f"{kind}: {len(tasks)} requests; existing bytes={used}; cap={max_bytes}", flush=True)
    with httpx.Client(
        timeout=90, headers={"User-Agent": USER_AGENT}, follow_redirects=True
    ) as client:
        for index, (path, url, params) in enumerate(tasks, start=1):
            if path.exists():
                continue
            if kind == "arrivals":
                response = client.post(url, json=params, headers={"request-call": "web-rest"})
            else:
                response = client.get(url, params=params)
                if response.status_code == 429:
                    print("Forecast rate limit; waiting 60 seconds before one retry", flush=True)
                    time.sleep(60)
                    response = client.get(url, params=params)
            response.raise_for_status()
            content = response.content
            if used + len(content) > max_bytes:
                raise RuntimeError("Combined acquisition byte limit exceeded; stopped before write")
            if kind == "arrivals" and not content.startswith(b"PK"):
                raise ValueError(f"Unexpected arrival response: {path}")
            if kind == "forecasts":
                value = response.json()
                if not isinstance(value.get("hourly", {}).get("time"), list):
                    raise ValueError(f"Forecast response missing hourly data: {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            used += len(content)
            manifest = root / "manifest.jsonl"
            record = {
                "path": str(path),
                "source": url,
                "parameters": params,
                "retrieved_at": datetime.now(UTC).isoformat(),
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
            with manifest.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            if index % 10 == 0 or index == len(tasks):
                print(f"{kind}: {index}/{len(tasks)}; {used / 1048576:.1f} MiB", flush=True)
            # Long time ranges count as multiple API calls under the provider's policy.
            time.sleep(0.25 if kind == "arrivals" else 4.0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("arrivals", "forecasts"))
    parser.add_argument("--max-bytes", type=int, default=2_000_000_000)
    args = parser.parse_args()
    acquire(args.kind, args.max_bytes)


if __name__ == "__main__":
    main()
