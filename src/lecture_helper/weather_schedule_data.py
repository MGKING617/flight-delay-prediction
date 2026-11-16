"""Prepare schedule-only arrival joins for the weather experiment."""

from __future__ import annotations

import csv
import io
import json
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from lecture_helper.flight_delay import AIRPORTS
from lecture_helper.flight_schedule_matching import FlightSchedule, match_schedules
from lecture_helper.korean_flight_data import (
    _AIRPORT_NAME_TO_IATA,
    _XLSX_NAMESPACE,
    _cell_text,
    _column_index,
    _normalize_airport_name,
    _shared_strings,
)

RAW = Path("data/raw/weather_experiment/arrivals")
OUTPUT = Path("data/processed/flights/weather_experiment")
SOURCE = Path("data/processed/flights/korea_airportal_2023_2025.csv")


def arrival_schedules(path: Path) -> list[FlightSchedule]:
    """Read only scheduled information; realized times and outcomes are ignored."""
    with ZipFile(path) as workbook:
        strings = _shared_strings(workbook)
        document = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
    rows = document.findall(f".//{_XLSX_NAMESPACE}row")
    if not rows:
        return []

    def values(row: ET.Element) -> dict[int, str]:
        return {
            _column_index(c.get("r", "")): _cell_text(c, strings).strip()
            for c in row.findall(f"{_XLSX_NAMESPACE}c")
        }

    headers = values(rows[0])
    required = {"출발/도착", "공항명", "편명", "출발지", "일자", "계획시간", "구분"}
    if not required.issubset(headers.values()):
        raise ValueError(f"Unexpected arrival schema: {path}")
    result = []
    for row in rows[1:]:
        cells = values(row)
        record = {name: cells.get(index, "") for index, name in headers.items()}
        if record["출발/도착"] != "도착" or record["구분"] != "여객":
            continue
        origin = _AIRPORT_NAME_TO_IATA.get(_normalize_airport_name(record["출발지"]))
        destination = _AIRPORT_NAME_TO_IATA.get(_normalize_airport_name(record["공항명"]))
        if not origin or not destination or origin == destination or not record["편명"]:
            continue
        try:
            scheduled_at = datetime.strptime(record["일자"] + record["계획시간"], "%Y%m%d%H:%M")
        except ValueError:
            continue
        result.append(FlightSchedule(record["편명"], origin, destination, scheduled_at))
    return result


def prepare_korean() -> None:
    files = sorted(RAW.glob("*/*.xlsx"))
    if len(files) != 15 * 24:
        raise RuntimeError(f"Arrival data incomplete: {len(files)}/360 files")
    arrivals: list[FlightSchedule] = []
    for index, file in enumerate(files, 1):
        arrivals.extend(arrival_schedules(file))
        if index % 30 == 0:
            print(f"Read arrival files: {index}/{len(files)}", flush=True)
    rows = []
    departures = []
    with SOURCE.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if not row["FL_DATE"].startswith(("2024-", "2025-")):
                continue
            if row["CANCELLED"] != "0" or row["DIVERTED"] != "0" or not row["DEP_DELAY"]:
                continue
            if not all((row["OP_CARRIER_FL_NUM"], row["ORIGIN"], row["DEST"])):
                continue
            if row["ORIGIN"] == row["DEST"]:
                continue
            try:
                scheduled = datetime.strptime(
                    row["FL_DATE"] + row["CRS_DEP_TIME"].zfill(4), "%Y-%m-%d%H%M"
                )
            except ValueError:
                continue
            departures.append(
                FlightSchedule(row["OP_CARRIER_FL_NUM"], row["ORIGIN"], row["DEST"], scheduled)
            )
            rows.append(row)
    matches, report = match_schedules(departures, arrivals)
    joined = {
        item.departure: item.arrival.scheduled_at.isoformat(timespec="minutes") for item in matches
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fields = [*rows[0].keys(), "SCHEDULED_ARRIVAL_LOCAL"]
    counts: Counter[str] = Counter()
    with (OUTPUT / "korea_schedules.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for departure, row in zip(departures, rows, strict=True):
            if departure in joined:
                writer.writerow({**row, "SCHEDULED_ARRIVAL_LOCAL": joined[departure]})
                counts[row["FL_DATE"][:4]] += 1
    result = {**asdict(report), "matched_by_year": dict(counts)}
    (OUTPUT / "korea_schedule_report.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False), flush=True)


def unique_utc(local: datetime, zone_name: str) -> datetime | None:
    """Exclude ambiguous and nonexistent DST times instead of guessing a fold."""
    zone = ZoneInfo(zone_name)
    candidates = {local.replace(tzinfo=zone, fold=fold).astimezone(UTC) for fold in (0, 1)}
    candidates = {x for x in candidates if x.astimezone(zone).replace(tzinfo=None) == local}
    return next(iter(candidates)) if len(candidates) == 1 else None


def prepare_us() -> None:
    airports = {a.code: a for a in AIRPORTS if a.market == "US"}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for year in (2021, 2022, 2023):
        source = Path(f"data/processed/flights/us_bts_quarterly/us_bts_quarterly_{year}.csv")
        selected: dict[tuple[str, ...], list[dict[str, str]]] = {}
        with source.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["ORIGIN"] not in airports or row["DEST"] not in airports:
                    continue
                if float(row["CANCELLED"]) or float(row["DIVERTED"]) or not row["DEP_DELAY"]:
                    continue
                key: tuple[str, ...] = (
                    row["FL_DATE"],
                    row["CRS_DEP_TIME"].zfill(4),
                    row["OP_UNIQUE_CARRIER"],
                    row["OP_CARRIER_FL_NUM"],
                    row["ORIGIN"],
                    row["DEST"],
                )
                selected.setdefault(key, []).append(row)
        candidates: dict[tuple[str, ...], list[tuple[str, str]]] = {}
        for month in (1, 4, 7, 10):
            path = Path(
                f"data/raw/flights/us_bts/{year}/On_Time_Reporting_Carrier_"
                f"On_Time_Performance_1987_present_{year}_{month}.zip"
            )
            with ZipFile(path) as archive:
                name = next(name for name in archive.namelist() if name.lower().endswith(".csv"))
                with (
                    archive.open(name) as stream,
                    io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as handle,
                ):
                    for row in csv.DictReader(handle):
                        key = (
                            row["FlightDate"],
                            row["CRSDepTime"].zfill(4),
                            row["Reporting_Airline"],
                            row["Flight_Number_Reporting_Airline"],
                            row["Origin"],
                            row["Dest"],
                        )
                        if key in selected:
                            candidates.setdefault(key, []).append(
                                (row["CRSArrTime"], row["CRSElapsedTime"])
                            )
            print(f"Read US {year}-{month:02d}", flush=True)
        counts: Counter[str] = Counter()
        with (OUTPUT / f"us_schedules_{year}.csv").open(
            "w", encoding="utf-8", newline=""
        ) as handle:
            fields = [
                "FL_DATE",
                "CRS_DEP_TIME",
                "OP_UNIQUE_CARRIER",
                "OP_CARRIER_FL_NUM",
                "ORIGIN",
                "DEST",
                "DEP_DELAY",
                "CANCELLED",
                "DIVERTED",
                "SCHEDULED_DEPARTURE_UTC",
                "SCHEDULED_ARRIVAL_UTC",
            ]
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for key, matching_rows in selected.items():
                matches = candidates.get(key, [])
                if len(matches) != 1 or len(matching_rows) != 1:
                    counts["ambiguous_or_unmatched"] += 1
                    continue
                row = matching_rows[0]
                try:
                    departure_local = datetime.strptime(key[0] + key[1], "%Y-%m-%d%H%M")
                    departure_utc = unique_utc(departure_local, airports[key[4]].timezone)
                    elapsed = float(matches[0][1])
                    if departure_utc is None or not 0 < elapsed <= 24 * 60:
                        raise ValueError("invalid schedule")
                    arrival_utc = departure_utc + timedelta(minutes=elapsed)
                    arrival_local = arrival_utc.astimezone(ZoneInfo(airports[key[5]].timezone))
                    raw_arrival = matches[0][0].zfill(4)
                    if raw_arrival == "2400":
                        raw_arrival = "0000"
                    if arrival_local.strftime("%H%M") != raw_arrival:
                        raise ValueError("arrival time disagrees with scheduled elapsed time")
                except ValueError:
                    counts["invalid_schedule"] += 1
                    continue
                writer.writerow(
                    {
                        **row,
                        "SCHEDULED_DEPARTURE_UTC": departure_utc.isoformat(),
                        "SCHEDULED_ARRIVAL_UTC": arrival_utc.isoformat(),
                    }
                )
                counts["matched"] += 1
        print(f"US {year}: {dict(counts)}", flush=True)
        (OUTPUT / f"us_schedule_report_{year}.json").write_text(
            json.dumps(dict(counts), indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["us"]:
        prepare_us()
    elif sys.argv[1:] == ["kr"]:
        prepare_korean()
    else:
        raise SystemExit("usage: python -m lecture_helper.weather_schedule_data us|kr")
