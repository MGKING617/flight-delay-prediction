"""Small fixtures test joins and forecast extraction, not predictive quality."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from lecture_helper import weather_experiment
from lecture_helper.forecast_acquisition import VARIABLES
from lecture_helper.weather_schedule_data import unique_utc


def test_unique_utc_rejects_ambiguous_and_missing_dst() -> None:
    assert unique_utc(datetime(2023, 11, 5, 1, 30), "America/New_York") is None
    assert unique_utc(datetime(2023, 3, 12, 2, 30), "America/New_York") is None
    assert unique_utc(datetime(2023, 3, 12, 3, 30), "America/New_York") == datetime(
        2023, 3, 12, 7, 30, tzinfo=UTC
    )


def test_forecast_lookup_uses_requested_airport_time_and_lead(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(weather_experiment, "FORECASTS", tmp_path)
    folder = tmp_path / "KR" / "GMP"
    folder.mkdir(parents=True)
    hourly = {"time": ["2024-01-01T00:00"]}
    for lead in (2, 3):
        for variable in VARIABLES:
            hourly[f"{variable}_previous_day{lead}"] = [lead]
    (folder / "2024.json").write_text(json.dumps({"hourly": hourly}), encoding="utf-8")
    index = weather_experiment.ForecastIndex("KR")
    when = datetime(2024, 1, 1, 0, 30, tzinfo=UTC)
    assert set(index.lookup("GMP", when, 2).values()) == {2.0}
    assert set(index.lookup("GMP", when, 3).values()) == {3.0}
    assert index.lookup("CJU", when, 2) is None
    assert index.lookup("GMP", datetime(2024, 1, 1, 1, tzinfo=UTC), 2) is None
