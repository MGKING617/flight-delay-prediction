from datetime import UTC, datetime, timedelta

import pytest

from lecture_helper.flight_schedule_matching import FlightSchedule, match_schedules


def schedule(number: str, origin: str, destination: str, when: str) -> FlightSchedule:
    return FlightSchedule(number, origin, destination, datetime.fromisoformat(when))


def test_matches_scheduled_times_including_midnight() -> None:
    departures = [schedule("KE 123", "gmp", "cju", "2024-04-01T23:30")]
    arrivals = [schedule("KE123", "GMP", "CJU", "2024-04-02T00:40")]
    matches, report = match_schedules(departures, arrivals)
    assert len(matches) == 1
    assert matches[0].arrival.scheduled_at == datetime(2024, 4, 2, 0, 40)
    assert report.matched == 1
    assert report.unmatched_departures == report.ambiguous_departures == 0


def test_rejects_ambiguous_candidates_and_shared_arrivals() -> None:
    departure = schedule("KE123", "GMP", "CJU", "2024-04-01T09:00")
    arrival = schedule("KE123", "GMP", "CJU", "2024-04-01T10:10")
    matches, report = match_schedules([departure], [arrival, arrival])
    assert not matches
    assert report.ambiguous_departures == 1
    matches, report = match_schedules([departure, departure], [arrival])
    assert not matches
    assert report.ambiguous_departures == 2


def test_rejects_wrong_route_or_implausible_duration() -> None:
    departure = schedule("KE123", "GMP", "CJU", "2024-04-01T09:00")
    arrivals = [
        schedule("KE123", "PUS", "CJU", "2024-04-01T10:00"),
        schedule("KE123", "GMP", "CJU", "2024-04-02T10:00"),
    ]
    matches, report = match_schedules([departure], arrivals)
    assert not matches
    assert report.unmatched_departures == 1


def test_rejects_invalid_duration_and_time_zones() -> None:
    departure = FlightSchedule("KE123", "GMP", "CJU", datetime.now(UTC))
    with pytest.raises(ValueError, match="positive"):
        match_schedules([], [], max_flight_duration=timedelta(0))
    with pytest.raises(ValueError, match="same-zone"):
        match_schedules([departure], [])
    invalid = schedule("", "GMP", "CJU", "2024-04-01T09:00")
    with pytest.raises(ValueError, match="flight number"):
        match_schedules([invalid], [])
