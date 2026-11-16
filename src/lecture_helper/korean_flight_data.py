from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile, is_zipfile

AIRPORTAL_PAGE_URL = "https://airportal.go.kr/airport/aircraftInfo.do"
AIRPORTAL_EXPORT_URL = "https://airportal.go.kr/airport/exportDepArr.do"
AIRPORTAL_STATISTICS_MANUAL_URL = (
    "https://www.airportal.go.kr/file/htmlOpen/upload/stats/"
    "%ED%95%AD%EA%B3%B5%ED%86%B5%EA%B3%84%EB%A7%A4%EB%89%B4%EC%96%BC.pdf"
)
PROJECT_DELAY_THRESHOLD_MINUTES = 15
OFFICIAL_FOIS_THRESHOLD_NOTE = (
    "FOIS official statistics define a departure delay as gate departure more than "
    "15 minutes after schedule."
)
LABEL_CONTRACT = (
    "The Airportal export does not expose gate-departure time. DEP_DELAY is a label "
    "encoding derived from SOURCE_STATUS: delayed=16 and departed=0; cancelled and "
    "diverted rows remain blank. SOURCE_DEPARTURE_OFFSET_MINUTES preserves the displayed "
    "departure-time minus scheduled-time offset and is not the training target."
)

_XLSX_NAMESPACE = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_EXPECTED_HEADERS = (
    "출발/도착",
    "공항명",
    "항공사",
    "편명",
    "도착지",
    "일자",
    "계획시간",
    "예상시간",
    "출발시간",
    "구분",
    "상태",
    "지연원인",
)
_OUTPUT_FIELDS = (
    "FL_DATE",
    "CRS_DEP_TIME",
    "OP_UNIQUE_CARRIER",
    "OP_CARRIER_FL_NUM",
    "ORIGIN",
    "DEST",
    "DEP_DELAY",
    "CANCELLED",
    "DIVERTED",
    "DATA_SOURCE",
    "SOURCE_STATUS",
    "SOURCE_DELAY_REASON",
    "SOURCE_DEPARTURE_OFFSET_MINUTES",
)


@dataclass(frozen=True)
class KoreanAirport:
    iata: str
    icao: str
    name_ko: str
    aliases: tuple[str, ...] = ()


KOREAN_AIRPORTS = (
    KoreanAirport("ICN", "RKSI", "인천", ("인천국제",)),
    KoreanAirport("GMP", "RKSS", "김포", ("서울김포",)),
    KoreanAirport("CJJ", "RKTU", "청주"),
    KoreanAirport("YNY", "RKNY", "양양"),
    KoreanAirport("KUV", "RKJK", "군산"),
    KoreanAirport("WJU", "RKNW", "원주"),
    KoreanAirport("PUS", "RKPK", "김해", ("부산김해", "부산")),
    KoreanAirport("CJU", "RKPC", "제주"),
    KoreanAirport("TAE", "RKTN", "대구"),
    KoreanAirport("KWJ", "RKJJ", "광주"),
    KoreanAirport("RSU", "RKJY", "여수"),
    KoreanAirport("USN", "RKPU", "울산"),
    KoreanAirport("KPO", "RKTH", "포항경주", ("포항",)),
    KoreanAirport("HIN", "RKPS", "사천", ("진주사천", "진주",)),
    KoreanAirport("MWX", "RKJB", "무안"),
)


class AirportalDataError(ValueError):
    """Raised when an Airportal export cannot meet the data contract."""


@dataclass(frozen=True)
class DownloadTask:
    airport: KoreanAirport
    start: date
    end: date
    destination: Path


@dataclass(frozen=True)
class DownloadRecord:
    source_page: str
    export_url: str
    requested_at: str
    origin_iata: str
    origin_icao: str
    start_date: str
    end_date: str
    relative_path: str
    sha256: str
    bytes: int
    status: str
    label_contract: str


@dataclass
class ConversionReport:
    files_read: int = 0
    rows_seen: int = 0
    rows_emitted: int = 0
    completed_rows: int = 0
    project_delayed_rows: int = 0
    cancelled_rows: int = 0
    diverted_rows: int = 0
    excluded_non_departure: int = 0
    excluded_non_passenger: int = 0
    excluded_non_domestic: int = 0
    excluded_missing_required: int = 0
    departure_offset_missing_rows: int = 0
    date_min: str | None = None
    date_max: str | None = None
    destination_names_not_in_domestic_map: Counter[str] = field(
        default_factory=Counter
    )

    def to_json_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["destination_names_not_in_domestic_map"] = dict(
            self.destination_names_not_in_domestic_map.most_common()
        )
        return result


def _normalize_airport_name(value: str) -> str:
    normalized = re.sub(r"[\s()\-_·]", "", value.strip())
    normalized = normalized.replace("국제공항", "").replace("공항", "")
    return normalized


def _airport_name_map() -> dict[str, str]:
    result: dict[str, str] = {}
    for airport in KOREAN_AIRPORTS:
        for name in (airport.name_ko, *airport.aliases, f"{airport.name_ko}공항"):
            result[_normalize_airport_name(name)] = airport.iata
    return result


_AIRPORT_NAME_TO_IATA = _airport_name_map()
_AIRPORT_BY_IATA = {airport.iata: airport for airport in KOREAN_AIRPORTS}


def month_windows(start: date, end: date) -> Iterator[tuple[date, date]]:
    if end < start:
        raise ValueError("end date must be on or after start date")
    cursor = start
    while cursor <= end:
        next_month = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        window_end = min(end, next_month - timedelta(days=1))
        yield cursor, window_end
        cursor = window_end + timedelta(days=1)


def build_download_tasks(
    *,
    start: date,
    end: date,
    raw_dir: str | Path,
    origins: Sequence[str] | None = None,
) -> list[DownloadTask]:
    requested = {value.strip().upper() for value in origins or () if value.strip()}
    unknown = requested.difference(_AIRPORT_BY_IATA)
    if unknown:
        raise ValueError(f"unknown Korean airport IATA codes: {sorted(unknown)}")
    airports = [
        airport
        for airport in KOREAN_AIRPORTS
        if not requested or airport.iata in requested
    ]
    root = Path(raw_dir)
    return [
        DownloadTask(
            airport=airport,
            start=window_start,
            end=window_end,
            destination=(
                root
                / str(window_start.year)
                / f"{window_start.month:02d}"
                / (
                    f"{airport.iata}_departures_"
                    f"{window_start:%Y%m%d}_{window_end:%Y%m%d}.xlsx"
                )
            ),
        )
        for window_start, window_end in month_windows(start, end)
        for airport in airports
    ]


def _column_index(cell_reference: str) -> int:
    letters = "".join(character for character in cell_reference if character.isalpha())
    if not letters:
        raise AirportalDataError(f"invalid spreadsheet cell reference: {cell_reference!r}")
    number = 0
    for character in letters.upper():
        number = number * 26 + ord(character) - ord("A") + 1
    return number - 1


def _shared_strings(workbook: ZipFile) -> list[str]:
    try:
        document = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return [
        "".join(node.text or "" for node in item.iter(f"{_XLSX_NAMESPACE}t"))
        for item in document.findall(f"{_XLSX_NAMESPACE}si")
    ]


def _cell_text(cell: ET.Element, shared_strings: Sequence[str]) -> str:
    if cell.get("t") == "inlineStr":
        return "".join(
            node.text or "" for node in cell.iter(f"{_XLSX_NAMESPACE}t")
        )
    value = cell.find(f"{_XLSX_NAMESPACE}v")
    if value is None or value.text is None:
        return ""
    text = value.text
    if cell.get("t") == "s":
        try:
            return shared_strings[int(text)]
        except (IndexError, ValueError) as exc:
            raise AirportalDataError("invalid XLSX shared string index") from exc
    return text


def iter_airportal_xlsx_rows(source: str | Path | BinaryIO) -> Iterator[dict[str, str]]:
    try:
        with ZipFile(source) as workbook:
            shared_strings = _shared_strings(workbook)
            document = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
    except (BadZipFile, KeyError, ET.ParseError) as exc:
        raise AirportalDataError("invalid Airportal XLSX export") from exc

    headers: list[str] | None = None
    for row in document.findall(f".//{_XLSX_NAMESPACE}row"):
        values: dict[int, str] = {}
        for cell in row.findall(f"{_XLSX_NAMESPACE}c"):
            reference = cell.get("r", "")
            values[_column_index(reference)] = _cell_text(cell, shared_strings).strip()
        if not values:
            continue
        width = max(values) + 1
        expanded = [values.get(index, "") for index in range(width)]
        if headers is None:
            headers = expanded
            missing = set(_EXPECTED_HEADERS).difference(headers)
            if missing:
                raise AirportalDataError(
                    f"unexpected Airportal XLSX schema; missing headers: {sorted(missing)}"
                )
            continue
        if not any(expanded):
            continue
        padded = expanded + [""] * max(0, len(headers) - len(expanded))
        yield dict(zip(headers, padded, strict=False))


def _parse_date(value: str) -> str:
    try:
        return datetime.strptime(value.strip(), "%Y%m%d").date().isoformat()
    except ValueError as exc:
        raise AirportalDataError(f"invalid Airportal date: {value!r}") from exc


def _parse_hhmm(value: str) -> tuple[int, str]:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if match is None:
        raise AirportalDataError(f"invalid Airportal time: {value!r}")
    hour = int(match.group(1))
    minute = int(match.group(2))
    if hour not in range(24) or minute not in range(60):
        raise AirportalDataError(f"invalid Airportal time: {value!r}")
    return hour * 60 + minute, f"{hour:02d}{minute:02d}"


def departure_delay_minutes(scheduled: str, actual: str) -> int:
    scheduled_minutes, _ = _parse_hhmm(scheduled)
    actual_minutes, _ = _parse_hhmm(actual)
    difference = actual_minutes - scheduled_minutes
    if difference <= -12 * 60:
        difference += 24 * 60
    elif difference >= 20 * 60:
        difference -= 24 * 60
    return difference


def _airline_iata(flight_number: str) -> str:
    normalized = re.sub(r"\s+", "", flight_number.upper())
    match = re.match(r"([A-Z0-9]{2})(?=\d)", normalized)
    if match is None:
        raise AirportalDataError(
            f"cannot derive two-character airline designator from {flight_number!r}"
        )
    return match.group(1)


def _convert_row(row: dict[str, str], report: ConversionReport) -> dict[str, str] | None:
    report.rows_seen += 1
    if row.get("출발/도착", "").strip() != "출발":
        report.excluded_non_departure += 1
        return None
    if row.get("구분", "").strip() != "여객":
        report.excluded_non_passenger += 1
        return None

    origin_name = row.get("공항명", "")
    destination_name = row.get("도착지", "")
    origin = _AIRPORT_NAME_TO_IATA.get(_normalize_airport_name(origin_name))
    destination = _AIRPORT_NAME_TO_IATA.get(_normalize_airport_name(destination_name))
    if destination is None:
        report.excluded_non_domestic += 1
        if destination_name:
            report.destination_names_not_in_domestic_map[destination_name] += 1
        return None

    status = row.get("상태", "").strip()
    cancelled = status == "취소"
    diverted = status == "회항"
    if cancelled:
        report.cancelled_rows += 1
    if diverted:
        report.diverted_rows += 1

    try:
        if origin is None:
            raise AirportalDataError(f"unknown Korean origin airport: {origin_name!r}")
        flight_date = _parse_date(row.get("일자", ""))
        _, scheduled_hhmm = _parse_hhmm(row.get("계획시간", ""))
        airline = _airline_iata(row.get("편명", ""))
        delay = ""
        departure_offset = ""
        if not cancelled and not diverted:
            if status == "지연":
                delay = "16"
            elif status == "출발":
                delay = "0"
            else:
                raise AirportalDataError(
                    f"flight has no final departure status: {status!r}"
                )
            try:
                departure_offset = str(
                    departure_delay_minutes(
                        row.get("계획시간", ""), row.get("출발시간", "")
                    )
                )
            except AirportalDataError:
                report.departure_offset_missing_rows += 1
    except AirportalDataError:
        report.excluded_missing_required += 1
        return None

    report.rows_emitted += 1
    report.date_min = min(report.date_min, flight_date) if report.date_min else flight_date
    report.date_max = max(report.date_max, flight_date) if report.date_max else flight_date
    if not cancelled and not diverted:
        report.completed_rows += 1
        report.project_delayed_rows += int(int(delay) >= PROJECT_DELAY_THRESHOLD_MINUTES)
    return {
        "FL_DATE": flight_date,
        "CRS_DEP_TIME": scheduled_hhmm,
        "OP_UNIQUE_CARRIER": airline,
        "OP_CARRIER_FL_NUM": re.sub(r"\s+", "", row.get("편명", "").upper()),
        "ORIGIN": origin,
        "DEST": destination,
        "DEP_DELAY": delay,
        "CANCELLED": "1" if cancelled else "0",
        "DIVERTED": "1" if diverted else "0",
        "DATA_SOURCE": "MOLIT_AIRPORTAL",
        "SOURCE_STATUS": status,
        "SOURCE_DELAY_REASON": row.get("지연원인", "").strip(),
        "SOURCE_DEPARTURE_OFFSET_MINUTES": departure_offset,
    }


def convert_airportal_exports(
    sources: Iterable[str | Path],
    destination: str | Path,
) -> ConversionReport:
    source_paths = sorted({Path(path) for path in sources})
    if not source_paths:
        raise AirportalDataError("no Airportal XLSX exports were provided")
    output = Path(destination)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    report = ConversionReport()
    try:
        with temporary.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=_OUTPUT_FIELDS)
            writer.writeheader()
            for source in source_paths:
                report.files_read += 1
                for row in iter_airportal_xlsx_rows(source):
                    converted = _convert_row(row, report)
                    if converted is not None:
                        writer.writerow(converted)
        temporary.replace(output)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return report


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_export(path: Path) -> None:
    if not path.is_file() or path.stat().st_size == 0 or not is_zipfile(path):
        raise AirportalDataError(f"download is not a valid XLSX file: {path}")
    try:
        with ZipFile(path) as workbook:
            invalid_member = workbook.testzip()
    except BadZipFile as exc:
        raise AirportalDataError(f"download is not a valid XLSX file: {path}") from exc
    if invalid_member is not None:
        raise AirportalDataError(
            f"XLSX CRC validation failed for {path}: {invalid_member}"
        )
    iterator = iter_airportal_xlsx_rows(path)
    next(iterator, None)


def _write_json_atomic(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _download_task(
    task: DownloadTask,
    *,
    raw_root: Path,
    overwrite: bool,
    timeout_seconds: float,
    retries: int,
) -> DownloadRecord:
    if task.destination.exists() and not overwrite:
        _validate_export(task.destination)
        status = "existing"
    else:
        payload = json.dumps(
            {
                "searchContext": "departure",
                "ymd1": task.start.strftime("%Y%m%d"),
                "ymd2": task.end.strftime("%Y%m%d"),
                "loadType": "",
                "depAirport": task.airport.icao,
            },
            ensure_ascii=False,
        ).encode()
        request = urllib.request.Request(
            AIRPORTAL_EXPORT_URL,
            data=payload,
            headers={
                "Content-Type": "application/json;charset=UTF-8",
                "request-call": "web-rest",
                "User-Agent": "flight-delay-term-project/0.2",
            },
            method="POST",
        )
        last_error: Exception | None = None
        temporary = task.destination.with_suffix(".xlsx.part")
        for attempt in range(retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                    content = response.read()
                task.destination.parent.mkdir(parents=True, exist_ok=True)
                temporary.write_bytes(content)
                _validate_export(temporary)
                temporary.replace(task.destination)
                status = "downloaded"
                break
            except (OSError, urllib.error.URLError, AirportalDataError) as exc:
                temporary.unlink(missing_ok=True)
                last_error = exc
                if attempt == retries:
                    raise AirportalDataError(
                        f"failed to download {task.airport.iata} "
                        f"{task.start}..{task.end}: {exc}"
                    ) from exc
                time.sleep(2**attempt)
        else:  # pragma: no cover - loop always returns or raises
            raise AirportalDataError(str(last_error))

    return DownloadRecord(
        source_page=AIRPORTAL_PAGE_URL,
        export_url=AIRPORTAL_EXPORT_URL,
        requested_at=datetime.now(UTC).isoformat(),
        origin_iata=task.airport.iata,
        origin_icao=task.airport.icao,
        start_date=task.start.isoformat(),
        end_date=task.end.isoformat(),
        relative_path=str(task.destination.relative_to(raw_root)),
        sha256=_sha256(task.destination),
        bytes=task.destination.stat().st_size,
        status=status,
        label_contract=LABEL_CONTRACT,
    )


def download_airportal_exports(
    *,
    start: date,
    end: date,
    raw_dir: str | Path,
    origins: Sequence[str] | None = None,
    workers: int = 4,
    overwrite: bool = False,
    timeout_seconds: float = 180,
    retries: int = 2,
    manifest_path: str | Path | None = None,
) -> list[DownloadRecord]:
    if workers < 1 or workers > 8:
        raise ValueError("workers must be between 1 and 8")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if retries < 0:
        raise ValueError("retries must be non-negative")
    raw_root = Path(raw_dir)
    tasks = build_download_tasks(
        start=start,
        end=end,
        raw_dir=raw_root,
        origins=origins,
    )
    records: list[DownloadRecord] = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                _download_task,
                task,
                raw_root=raw_root,
                overwrite=overwrite,
                timeout_seconds=timeout_seconds,
                retries=retries,
            ): task
            for task in tasks
        }
        for completed in as_completed(futures):
            records.append(completed.result())

    records.sort(key=lambda item: (item.start_date, item.origin_iata))
    raw_root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "dataset": "MOLIT Airportal aircraft departure exports",
        "source_page": AIRPORTAL_PAGE_URL,
        "statistics_manual": AIRPORTAL_STATISTICS_MANUAL_URL,
        "created_at": datetime.now(UTC).isoformat(),
        "requested_period": {"start": start.isoformat(), "end": end.isoformat()},
        "scope": (
            "departures from selected Korean airports; raw exports include domestic "
            "and international flights"
        ),
        "requested_origins": sorted({record.origin_iata for record in records}),
        "processed_scope": "scheduled passenger flights between listed Korean airports",
        "project_delay_threshold_minutes": PROJECT_DELAY_THRESHOLD_MINUTES,
        "official_threshold_note": OFFICIAL_FOIS_THRESHOLD_NOTE,
        "label_contract": LABEL_CONTRACT,
        "supported_airports": [asdict(airport) for airport in KOREAN_AIRPORTS],
        "files": [asdict(record) for record in records],
    }
    _write_json_atomic(
        Path(manifest_path) if manifest_path is not None else raw_root / "source_manifest.json",
        manifest,
    )
    return records


def _parse_iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ISO date: {value!r}") from exc


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare official Korean flight data")
    subparsers = parser.add_subparsers(dest="command", required=True)

    download = subparsers.add_parser("download", help="download raw Airportal XLSX exports")
    download.add_argument("--start", type=_parse_iso_date, required=True)
    download.add_argument("--end", type=_parse_iso_date, required=True)
    download.add_argument(
        "--raw-dir",
        type=Path,
        default=Path("data/raw/flights/korea_airportal"),
    )
    download.add_argument("--origins", default="")
    download.add_argument("--workers", type=int, default=4)
    download.add_argument("--timeout-seconds", type=float, default=180)
    download.add_argument("--retries", type=int, default=2)
    download.add_argument("--overwrite", action="store_true")
    download.add_argument("--manifest", type=Path)

    convert = subparsers.add_parser(
        "convert", help="convert raw Airportal XLSX exports to training CSV"
    )
    convert.add_argument(
        "--raw-dir",
        type=Path,
        default=Path("data/raw/flights/korea_airportal"),
    )
    convert.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/flights/korea_airportal.csv"),
    )
    convert.add_argument(
        "--report",
        type=Path,
        default=Path("data/processed/flights/korea_airportal_report.json"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "download":
        origins = [item for item in args.origins.split(",") if item]
        records = download_airportal_exports(
            start=args.start,
            end=args.end,
            raw_dir=args.raw_dir,
            origins=origins,
            workers=args.workers,
            overwrite=args.overwrite,
            timeout_seconds=args.timeout_seconds,
            retries=args.retries,
            manifest_path=args.manifest,
        )
        downloaded = sum(record.status == "downloaded" for record in records)
        print(
            json.dumps(
                {
                    "files": len(records),
                    "downloaded": downloaded,
                    "existing": len(records) - downloaded,
                    "raw_dir": str(args.raw_dir),
                },
                ensure_ascii=False,
            )
        )
        return 0

    sources = sorted(args.raw_dir.rglob("*.xlsx"))
    if not sources:
        raise AirportalDataError(f"no XLSX exports found under {args.raw_dir}")
    report = convert_airportal_exports(sources, args.output)
    report_document = {
        "source": "MOLIT Airportal aircraft departure exports",
        "source_page": AIRPORTAL_PAGE_URL,
        "created_at": datetime.now(UTC).isoformat(),
        "output": str(args.output),
        "output_bytes": args.output.stat().st_size,
        "output_sha256": _sha256(args.output),
        "project_delay_threshold_minutes": PROJECT_DELAY_THRESHOLD_MINUTES,
        "official_threshold_note": OFFICIAL_FOIS_THRESHOLD_NOTE,
        "label_contract": LABEL_CONTRACT,
        **report.to_json_dict(),
    }
    _write_json_atomic(args.report, report_document)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "report": str(args.report),
                **report_document,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
