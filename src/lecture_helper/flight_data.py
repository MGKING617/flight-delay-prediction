from __future__ import annotations

import argparse
import csv
import hashlib
import heapq
import io
import json
import math
import shutil
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, TextIO, cast

BTS_TABLE_URL = (
    "https://www.transtats.bts.gov/TableInfo.asp?QO_fu146_anzr=b0-gvzr&gnoyr_VQ=FGJ"
)
BTS_DOWNLOAD_TEMPLATE = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)
DOT_DATA_POLICY_URL = (
    "https://www.transportation.gov/sites/dot.gov/files/docs/mission/128511/"
    "policy-data-management-s10-160926-001-d5-071317.pdf"
)
DEFAULT_YEARS = (2019, 2020, 2021, 2022, 2023)
DEFAULT_MONTHS = (1, 4, 7, 10)
DEFAULT_ROWS_PER_MONTH = 25_000
SAMPLE_SEED = "changmunhae-us-bts-v1"

OUTPUT_COLUMNS = (
    "FL_DATE",
    "CRS_DEP_TIME",
    "OP_UNIQUE_CARRIER",
    "OP_CARRIER_FL_NUM",
    "ORIGIN",
    "DEST",
    "DEP_DELAY",
    "CANCELLED",
    "DIVERTED",
)

_ALIASES: dict[str, tuple[str, ...]] = {
    "FL_DATE": ("FL_DATE", "FlightDate"),
    "CRS_DEP_TIME": ("CRS_DEP_TIME", "CRSDepTime"),
    "OP_UNIQUE_CARRIER": (
        "OP_UNIQUE_CARRIER",
        "OP_CARRIER",
        "Operating_Airline",
        "Reporting_Airline",
    ),
    "OP_CARRIER_FL_NUM": (
        "OP_CARRIER_FL_NUM",
        "Flight_Number_Operating_Airline",
        "Flight_Number_Reporting_Airline",
    ),
    "ORIGIN": ("ORIGIN", "Origin"),
    "DEST": ("DEST", "Dest"),
    "DEP_DELAY": ("DEP_DELAY", "DepDelay"),
    "CANCELLED": ("CANCELLED", "Cancelled"),
    "DIVERTED": ("DIVERTED", "Diverted"),
}


class FlightDataPreparationError(RuntimeError):
    """Raised when an official archive cannot satisfy the preparation contract."""


@dataclass(frozen=True)
class ArchiveSpec:
    year: int
    month: int
    url: str
    path: Path


@dataclass(frozen=True)
class ArchiveReport:
    year: int
    month: int
    url: str
    raw_path: str
    archive_bytes: int
    archive_sha256: str
    csv_member: str
    csv_uncompressed_bytes: int
    source_rows: int
    eligible_rows: int
    selected_rows: int
    delayed_rows: int
    delayed_rate: float
    date_min: str
    date_max: str


@dataclass(frozen=True)
class PreparedReport:
    year: int
    path: str
    bytes: int
    sha256: str
    rows: int
    delayed_rows: int
    delayed_rate: float
    date_min: str
    date_max: str


def _normalized_header(value: str) -> str:
    return "".join(character for character in value.lower().strip() if character.isalnum())


def resolve_columns(fieldnames: Sequence[str]) -> dict[str, str]:
    by_normalized = {_normalized_header(value): value for value in fieldnames}
    resolved: dict[str, str] = {}
    missing: list[str] = []
    for output_name, aliases in _ALIASES.items():
        source_name = next(
            (
                by_normalized[_normalized_header(alias)]
                for alias in aliases
                if _normalized_header(alias) in by_normalized
            ),
            None,
        )
        if source_name is None:
            missing.append(output_name)
        else:
            resolved[output_name] = source_name
    if missing:
        raise FlightDataPreparationError(f"required BTS columns are missing: {missing}")
    return resolved


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _archive_spec(raw_dir: Path, year: int, month: int) -> ArchiveSpec:
    filename = (
        "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_"
        f"{year}_{month}.zip"
    )
    return ArchiveSpec(
        year=year,
        month=month,
        url=BTS_DOWNLOAD_TEMPLATE.format(year=year, month=month),
        path=raw_dir / str(year) / filename,
    )


def _validate_archive(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            csv_members = [
                item
                for item in archive.infolist()
                if item.filename.lower().endswith(".csv")
            ]
            if len(csv_members) != 1:
                raise FlightDataPreparationError(
                    f"expected one CSV member in {path}, found {len(csv_members)}"
                )
            invalid_member = archive.testzip()
            if invalid_member is not None:
                raise FlightDataPreparationError(
                    f"ZIP CRC validation failed for {path}: {invalid_member}"
                )
    except zipfile.BadZipFile as exc:
        raise FlightDataPreparationError(f"invalid ZIP archive: {path}") from exc


def download_archive(
    spec: ArchiveSpec,
    *,
    timeout_seconds: float,
    force: bool,
    retries: int = 2,
) -> Path:
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if retries < 0:
        raise ValueError("retries must be non-negative")
    spec.path.parent.mkdir(parents=True, exist_ok=True)
    if spec.path.exists() and not force:
        _validate_archive(spec.path)
        return spec.path

    temporary = spec.path.with_suffix(spec.path.suffix + ".part")
    request = urllib.request.Request(
        spec.url,
        headers={"User-Agent": "ChangmunhaeFlightDelayResearch/1.0"},
    )
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
                status = getattr(response, "status", 200)
                if status != 200:
                    raise FlightDataPreparationError(
                        f"BTS download returned HTTP {status}: {spec.url}"
                    )
                with temporary.open("wb") as output:
                    shutil.copyfileobj(response, output, length=1024 * 1024)
            _validate_archive(temporary)
            temporary.replace(spec.path)
            break
        except (OSError, urllib.error.URLError, FlightDataPreparationError):
            temporary.unlink(missing_ok=True)
            if attempt == retries:
                raise
            time.sleep(2**attempt)
    return spec.path


def download_archives(
    specs: Sequence[ArchiveSpec],
    *,
    timeout_seconds: float,
    workers: int,
    force: bool,
    retries: int = 2,
) -> None:
    if workers < 1 or workers > 8:
        raise ValueError("workers must be between 1 and 8")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if retries < 0:
        raise ValueError("retries must be non-negative")
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                download_archive,
                spec,
                timeout_seconds=timeout_seconds,
                force=force,
                retries=retries,
            ): spec
            for spec in specs
        }
        for future in as_completed(futures):
            spec = futures[future]
            future.result()
            print(f"ready {spec.year}-{spec.month:02d}: {spec.path}", flush=True)


def _as_flag(value: str) -> bool:
    try:
        return float(value.strip()) != 0
    except ValueError:
        return True


def _canonical_row(row: Mapping[str, str | None], columns: Mapping[str, str]) -> dict[str, str]:
    return {
        output_name: (row.get(source_name) or "").strip()
        for output_name, source_name in columns.items()
    }


def _is_eligible(row: Mapping[str, str]) -> bool:
    if _as_flag(row["CANCELLED"]) or _as_flag(row["DIVERTED"]):
        return False
    if not all(row[name] for name in OUTPUT_COLUMNS):
        return False
    try:
        delay = float(row["DEP_DELAY"])
        scheduled = int(float(row["CRS_DEP_TIME"]))
        date.fromisoformat(row["FL_DATE"])
    except (OverflowError, ValueError):
        return False
    if scheduled != 2400:
        hour, minute = divmod(scheduled, 100)
        if hour not in range(24) or minute not in range(60):
            return False
    return math.isfinite(delay)


def _sample_priority(row: Mapping[str, str]) -> int:
    identity = "|".join(
        (
            SAMPLE_SEED,
            row["FL_DATE"],
            row["CRS_DEP_TIME"],
            row["OP_UNIQUE_CARRIER"],
            row["OP_CARRIER_FL_NUM"],
            row["ORIGIN"],
            row["DEST"],
        )
    )
    return int.from_bytes(hashlib.sha256(identity.encode()).digest()[:16], "big")


def _sample_tiebreaker(row: Mapping[str, str]) -> int:
    canonical = "|".join(row[name] for name in OUTPUT_COLUMNS)
    return int.from_bytes(hashlib.sha256(canonical.encode()).digest()[:16], "big")


def deterministic_sample(
    reader: Iterable[Mapping[str, str | None]],
    columns: Mapping[str, str],
    *,
    limit: int,
) -> tuple[list[dict[str, str]], int, int]:
    """Keep the rows with the smallest stable hashes without loading the full month."""

    if limit < 1:
        raise ValueError("sample limit must be positive")
    heap: list[tuple[int, int, int, dict[str, str]]] = []
    source_rows = 0
    eligible_rows = 0
    for sequence, raw_row in enumerate(reader):
        source_rows += 1
        row = _canonical_row(raw_row, columns)
        if not _is_eligible(row):
            continue
        eligible_rows += 1
        priority = _sample_priority(row)
        tiebreaker = _sample_tiebreaker(row)
        item = (-priority, -tiebreaker, -sequence, row)
        if len(heap) < limit:
            heapq.heappush(heap, item)
        elif (priority, tiebreaker) < (-heap[0][0], -heap[0][1]):
            heapq.heapreplace(heap, item)
    rows = [item[3] for item in heap]
    rows.sort(
        key=lambda row: (
            row["FL_DATE"],
            int(float(row["CRS_DEP_TIME"])),
            row["OP_UNIQUE_CARRIER"],
            row["OP_CARRIER_FL_NUM"],
            row["ORIGIN"],
            row["DEST"],
        )
    )
    return rows, source_rows, eligible_rows


def _text_reader(binary_handle: Any) -> TextIO:
    return io.TextIOWrapper(
        cast(Any, binary_handle),
        encoding="utf-8-sig",
        errors="replace",
        newline="",
    )


def prepare_archive(
    spec: ArchiveSpec,
    *,
    rows_per_month: int,
    workspace_root: Path,
) -> tuple[list[dict[str, str]], ArchiveReport]:
    _validate_archive(spec.path)
    with zipfile.ZipFile(spec.path) as archive:
        member = next(item for item in archive.infolist() if item.filename.lower().endswith(".csv"))
        with archive.open(member) as binary_handle, _text_reader(binary_handle) as text_handle:
            reader = csv.DictReader(text_handle)
            if reader.fieldnames is None:
                raise FlightDataPreparationError(f"CSV has no header: {spec.path}")
            columns = resolve_columns(reader.fieldnames)
            rows, source_rows, eligible_rows = deterministic_sample(
                reader,
                columns,
                limit=rows_per_month,
            )
    if not rows:
        raise FlightDataPreparationError(f"no eligible rows found in {spec.path}")
    delayed_rows = sum(float(row["DEP_DELAY"]) >= 15 for row in rows)
    report = ArchiveReport(
        year=spec.year,
        month=spec.month,
        url=spec.url,
        raw_path=_relative_path(spec.path, workspace_root),
        archive_bytes=spec.path.stat().st_size,
        archive_sha256=_sha256(spec.path),
        csv_member=member.filename,
        csv_uncompressed_bytes=member.file_size,
        source_rows=source_rows,
        eligible_rows=eligible_rows,
        selected_rows=len(rows),
        delayed_rows=delayed_rows,
        delayed_rate=delayed_rows / len(rows),
        date_min=min(row["FL_DATE"] for row in rows),
        date_max=max(row["FL_DATE"] for row in rows),
    )
    return rows, report


def _write_prepared_year(
    path: Path,
    year: int,
    rows: Sequence[Mapping[str, str]],
    *,
    workspace_root: Path,
) -> PreparedReport:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)
    delayed_rows = sum(float(row["DEP_DELAY"]) >= 15 for row in rows)
    return PreparedReport(
        year=year,
        path=_relative_path(path, workspace_root),
        bytes=path.stat().st_size,
        sha256=_sha256(path),
        rows=len(rows),
        delayed_rows=delayed_rows,
        delayed_rate=delayed_rows / len(rows),
        date_min=min(row["FL_DATE"] for row in rows),
        date_max=max(row["FL_DATE"] for row in rows),
    )


def prepare_dataset(
    *,
    workspace_root: Path,
    raw_dir: Path,
    processed_dir: Path,
    manifest_path: Path,
    years: Sequence[int],
    months: Sequence[int],
    rows_per_month: int,
    timeout_seconds: float,
    workers: int,
    force_download: bool,
    retries: int = 2,
) -> dict[str, Any]:
    specs = [_archive_spec(raw_dir, year, month) for year in years for month in months]
    download_archives(
        specs,
        timeout_seconds=timeout_seconds,
        workers=workers,
        force=force_download,
        retries=retries,
    )

    archive_reports: list[ArchiveReport] = []
    prepared_reports: list[PreparedReport] = []
    for year in years:
        year_rows: list[dict[str, str]] = []
        for spec in (item for item in specs if item.year == year):
            rows, report = prepare_archive(
                spec,
                rows_per_month=rows_per_month,
                workspace_root=workspace_root,
            )
            year_rows.extend(rows)
            archive_reports.append(report)
            print(
                f"prepared {year}-{spec.month:02d}: {len(rows):,} / "
                f"{report.eligible_rows:,} eligible rows",
                flush=True,
            )
        year_rows.sort(
            key=lambda row: (
                row["FL_DATE"],
                int(float(row["CRS_DEP_TIME"])),
                row["OP_UNIQUE_CARRIER"],
                row["OP_CARRIER_FL_NUM"],
            )
        )
        prepared_reports.append(
            _write_prepared_year(
                processed_dir / f"us_bts_quarterly_{year}.csv",
                year,
                year_rows,
                workspace_root=workspace_root,
            )
        )

    total_rows = sum(item.rows for item in prepared_reports)
    total_delayed = sum(item.delayed_rows for item in prepared_reports)
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "source": {
            "publisher": "U.S. Department of Transportation, Bureau of Transportation Statistics",
            "dataset": "Reporting Carrier On-Time Performance (1987-present)",
            "table_url": BTS_TABLE_URL,
            "download_url_template": BTS_DOWNLOAD_TEMPLATE,
            "license": "Public Domain U.S. Government work",
            "license_basis_url": DOT_DATA_POLICY_URL,
        },
        "selection": {
            "coverage": "quarterly representative months",
            "years": list(years),
            "months": list(months),
            "rows_per_month": rows_per_month,
            "strategy": "smallest SHA-256 priorities per month over eligible completed flights",
            "seed": SAMPLE_SEED,
            "eligibility": (
                "Cancelled=0, Diverted=0, non-empty required fields, numeric DepDelay and "
                "CRSDepTime"
            ),
            "target": "DEP_DELAY >= 15 minutes",
        },
        "prepared_schema": list(OUTPUT_COLUMNS),
        "raw_archives": [asdict(report) for report in archive_reports],
        "prepared_files": [asdict(report) for report in prepared_reports],
        "totals": {
            "raw_archive_bytes": sum(item.archive_bytes for item in archive_reports),
            "raw_source_rows": sum(item.source_rows for item in archive_reports),
            "raw_eligible_rows": sum(item.eligible_rows for item in archive_reports),
            "prepared_rows": total_rows,
            "prepared_delayed_rows": total_delayed,
            "prepared_delayed_rate": total_delayed / total_rows,
        },
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(manifest_path)
    print(f"manifest: {manifest_path}", flush=True)
    return manifest


def _parse_int_values(values: Sequence[str], *, minimum: int, maximum: int) -> tuple[int, ...]:
    parsed = tuple(sorted({int(value) for value in values}))
    if not parsed or any(value < minimum or value > maximum for value in parsed):
        raise argparse.ArgumentTypeError(
            f"values must be unique integers between {minimum} and {maximum}"
        )
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download and prepare a reproducible U.S. BTS flight-delay sample"
    )
    parser.add_argument("--workspace-root", type=Path, default=Path.cwd())
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw/flights/us_bts"))
    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=Path("data/processed/flights/us_bts_quarterly"),
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/manifests/us_bts_quarterly_2019_2023.json"),
    )
    parser.add_argument("--years", nargs="+", default=[str(value) for value in DEFAULT_YEARS])
    parser.add_argument("--months", nargs="+", default=[str(value) for value in DEFAULT_MONTHS])
    parser.add_argument("--rows-per-month", type=int, default=DEFAULT_ROWS_PER_MONTH)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout-seconds", type=float, default=300)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--force-download", action="store_true")
    args = parser.parse_args(argv)

    root = args.workspace_root.expanduser().resolve()

    def rooted(path: Path) -> Path:
        expanded = path.expanduser()
        return expanded if expanded.is_absolute() else root / expanded

    years = _parse_int_values(args.years, minimum=1987, maximum=2100)
    months = _parse_int_values(args.months, minimum=1, maximum=12)
    if args.rows_per_month < 1:
        parser.error("--rows-per-month must be positive")
    prepare_dataset(
        workspace_root=root,
        raw_dir=rooted(args.raw_dir),
        processed_dir=rooted(args.processed_dir),
        manifest_path=rooted(args.manifest),
        years=years,
        months=months,
        rows_per_month=args.rows_per_month,
        timeout_seconds=args.timeout_seconds,
        workers=args.workers,
        force_download=args.force_download,
        retries=args.retries,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
