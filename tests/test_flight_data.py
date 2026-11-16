from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import pytest

from lecture_helper.flight_data import (
    ArchiveSpec,
    FlightDataPreparationError,
    deterministic_sample,
    prepare_archive,
    resolve_columns,
)


def _row(number: int, *, delay: str = "0", cancelled: str = "0") -> dict[str, str]:
    return {
        "FlightDate": "2023-01-02",
        "CRSDepTime": str(900 + number),
        "Reporting_Airline": "DL",
        "Flight_Number_Reporting_Airline": str(number),
        "Origin": "JFK",
        "Dest": "LAX",
        "DepDelay": delay,
        "Cancelled": cancelled,
        "Diverted": "0",
    }


def test_column_resolution_and_deterministic_sample_are_order_independent() -> None:
    rows = [_row(number, delay=str(number)) for number in range(20)]
    rows.append(_row(30, cancelled="1"))
    columns = resolve_columns(list(rows[0]))

    first, source_rows, eligible_rows = deterministic_sample(rows, columns, limit=7)
    second, _, _ = deterministic_sample(reversed(rows), columns, limit=7)

    first_ids = {row["OP_CARRIER_FL_NUM"] for row in first}
    second_ids = {row["OP_CARRIER_FL_NUM"] for row in second}
    assert source_rows == 21
    assert eligible_rows == 20
    assert first_ids == second_ids
    assert len(first_ids) == 7
    assert "30" not in first_ids


def test_deterministic_sample_breaks_duplicate_identity_ties_stably() -> None:
    first_version = _row(1, delay="15")
    corrected_version = _row(1, delay="75")
    columns = resolve_columns(list(first_version))

    first, _, _ = deterministic_sample(
        [first_version, corrected_version], columns, limit=1
    )
    second, _, _ = deterministic_sample(
        [corrected_version, first_version], columns, limit=1
    )

    assert first == second


def test_prepare_archive_validates_schema_and_reports_hashes(tmp_path: Path) -> None:
    archive_path = tmp_path / "source.zip"
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=list(_row(1)))
    writer.writeheader()
    writer.writerows([_row(1, delay="14"), _row(2, delay="15"), _row(3, cancelled="1")])
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("source.csv", text.getvalue())
    spec = ArchiveSpec(year=2023, month=1, url="https://example.test/source.zip", path=archive_path)

    rows, report = prepare_archive(
        spec,
        rows_per_month=10,
        workspace_root=tmp_path,
    )

    assert len(rows) == 2
    assert report.source_rows == 3
    assert report.eligible_rows == 2
    assert report.delayed_rows == 1
    assert report.delayed_rate == pytest.approx(0.5)
    assert report.raw_path == "source.zip"
    assert len(report.archive_sha256) == 64


def test_missing_required_column_is_rejected() -> None:
    with pytest.raises(FlightDataPreparationError, match="required BTS columns"):
        resolve_columns(["FlightDate", "CRSDepTime"])


@pytest.mark.parametrize(
    ("flight_date", "scheduled_time"),
    [
        ("not-a-date", "0900"),
        ("2023-01-02", "1260"),
        ("2023-01-02", "2500"),
        ("2023-01-02", "nan"),
    ],
)
def test_invalid_dates_and_scheduled_times_are_not_eligible(
    flight_date: str, scheduled_time: str
) -> None:
    row = _row(1)
    row["FlightDate"] = flight_date
    row["CRSDepTime"] = scheduled_time
    columns = resolve_columns(list(row))

    rows, source_rows, eligible_rows = deterministic_sample([row], columns, limit=1)

    assert rows == []
    assert source_rows == 1
    assert eligible_rows == 0
