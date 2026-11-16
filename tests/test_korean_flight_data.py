from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from lecture_helper.korean_flight_data import (
    LABEL_CONTRACT,
    AirportalDataError,
    build_download_tasks,
    convert_airportal_exports,
    departure_delay_minutes,
    download_airportal_exports,
    iter_airportal_xlsx_rows,
    month_windows,
)

HEADERS = (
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


def _column_name(index: int) -> str:
    value = index + 1
    result = ""
    while value:
        value, remainder = divmod(value - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result


def _xlsx_bytes(rows: list[list[str]]) -> bytes:
    row_xml: list[str] = []
    for row_index, values in enumerate(rows, start=1):
        cells = "".join(
            (
                f'<c r="{_column_name(column_index)}{row_index}" t="inlineStr">'
                f"<is><t>{escape(value)}</t></is></c>"
            )
            for column_index, value in enumerate(values)
        )
        row_xml.append(f'<row r="{row_index}">{cells}</row>')
    worksheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(row_xml)}</sheetData></worksheet>"
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as workbook:
        workbook.writestr("xl/worksheets/sheet1.xml", worksheet)
    return output.getvalue()


def _source_row(**changes: str) -> list[str]:
    values = {
        "출발/도착": "출발",
        "공항명": "김포",
        "항공사": "대한항공",
        "편명": "KE1001",
        "도착지": "제주",
        "일자": "20250102",
        "계획시간": "23:55",
        "예상시간": "00:10",
        "출발시간": "00:10",
        "구분": "여객",
        "상태": "지연",
        "지연원인": "항공기 연결",
    }
    values.update(changes)
    return [values[name] for name in HEADERS]


def _write_xlsx(path: Path, rows: list[list[str]]) -> None:
    path.write_bytes(_xlsx_bytes([list(HEADERS), *rows]))


def test_month_windows_and_origin_filter(tmp_path: Path) -> None:
    assert list(month_windows(date(2025, 1, 15), date(2025, 3, 5))) == [
        (date(2025, 1, 15), date(2025, 1, 31)),
        (date(2025, 2, 1), date(2025, 2, 28)),
        (date(2025, 3, 1), date(2025, 3, 5)),
    ]

    tasks = build_download_tasks(
        start=date(2025, 1, 1),
        end=date(2025, 1, 31),
        raw_dir=tmp_path,
        origins=["gmp"],
    )

    assert len(tasks) == 1
    assert tasks[0].airport.iata == "GMP"
    assert tasks[0].airport.icao == "RKSS"
    assert tasks[0].destination.name == "GMP_departures_20250101_20250131.xlsx"


def test_unknown_origin_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown Korean airport"):
        build_download_tasks(
            start=date(2025, 1, 1),
            end=date(2025, 1, 1),
            raw_dir=tmp_path,
            origins=["XXX"],
        )


def test_existing_downloads_are_verified_and_manifest_scope_is_exact(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "raw"
    source = raw_dir / "2025" / "01" / "GMP_departures_20250101_20250101.xlsx"
    source.parent.mkdir(parents=True)
    _write_xlsx(source, [_source_row()])

    records = download_airportal_exports(
        start=date(2025, 1, 1),
        end=date(2025, 1, 1),
        raw_dir=raw_dir,
        origins=["GMP"],
        workers=1,
    )

    manifest = json.loads((raw_dir / "source_manifest.json").read_text(encoding="utf-8"))
    assert len(records) == 1
    assert records[0].status == "existing"
    assert manifest["requested_origins"] == ["GMP"]
    assert manifest["label_contract"] == LABEL_CONTRACT
    assert len(manifest["files"]) == 1


def test_clock_rollover_and_early_departure() -> None:
    assert departure_delay_minutes("23:55", "00:10") == 15
    assert departure_delay_minutes("00:10", "23:50") == -20
    assert departure_delay_minutes("09:00", "08:55") == -5


def test_convert_airportal_export_filters_and_labels_rows(tmp_path: Path) -> None:
    source = tmp_path / "source.xlsx"
    _write_xlsx(
        source,
        [
            _source_row(),
            _source_row(
                **{
                    "편명": "OZ1002",
                    "도착지": "김해",
                    "계획시간": "09:00",
                    "출발시간": "09:14",
                    "상태": "출발",
                    "지연원인": "",
                }
            ),
            _source_row(
                **{
                    "편명": "7C1003",
                    "상태": "취소",
                    "출발시간": ":",
                }
            ),
            _source_row(**{"구분": "화물"}),
            _source_row(**{"도착지": "하네다"}),
            _source_row(**{"출발/도착": "도착"}),
            _source_row(**{"출발시간": ""}),
            _source_row(**{"상태": "예정", "출발시간": ""}),
        ],
    )
    output = tmp_path / "prepared.csv"

    report = convert_airportal_exports([source, source], output)

    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 4
    assert rows[0]["ORIGIN"] == "GMP"
    assert rows[0]["DEST"] == "CJU"
    assert rows[0]["DEP_DELAY"] == "16"
    assert rows[0]["SOURCE_DEPARTURE_OFFSET_MINUTES"] == "15"
    assert rows[0]["OP_UNIQUE_CARRIER"] == "KE"
    assert rows[1]["DEP_DELAY"] == "0"
    assert rows[1]["SOURCE_DEPARTURE_OFFSET_MINUTES"] == "14"
    assert rows[2]["CANCELLED"] == "1"
    assert rows[2]["DEP_DELAY"] == ""
    assert rows[3]["DEP_DELAY"] == "16"
    assert rows[3]["SOURCE_DEPARTURE_OFFSET_MINUTES"] == ""
    assert report.files_read == 1
    assert report.rows_seen == 8
    assert report.rows_emitted == 4
    assert report.completed_rows == 3
    assert report.project_delayed_rows == 2
    assert report.cancelled_rows == 1
    assert report.excluded_non_departure == 1
    assert report.excluded_non_passenger == 1
    assert report.excluded_non_domestic == 1
    assert report.excluded_missing_required == 1
    assert report.departure_offset_missing_rows == 1
    assert report.date_min == "2025-01-02"
    assert report.date_max == "2025-01-02"


def test_schema_error_does_not_replace_existing_output(tmp_path: Path) -> None:
    source = tmp_path / "invalid.xlsx"
    source.write_bytes(_xlsx_bytes([["wrong", "headers"]]))
    output = tmp_path / "prepared.csv"
    output.write_text("keep-existing-output\n", encoding="utf-8")

    with pytest.raises(AirportalDataError, match="missing headers"):
        convert_airportal_exports([source], output)

    assert output.read_text(encoding="utf-8") == "keep-existing-output\n"
    assert not output.with_suffix(".csv.tmp").exists()


def test_parser_reads_inline_string_xlsx(tmp_path: Path) -> None:
    source = tmp_path / "source.xlsx"
    _write_xlsx(source, [_source_row()])

    assert list(iter_airportal_xlsx_rows(source))[0]["편명"] == "KE1001"
