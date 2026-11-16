"""Match departure and arrival schedules without using realized flight times.

This module only matches already parsed records. Network acquisition, training and
publication are separate operations and are not performed on import.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import chain


@dataclass(frozen=True)
class FlightSchedule:
    flight_number: str
    origin: str
    destination: str
    scheduled_at: datetime

    @property
    def route_key(self) -> tuple[str, str, str]:
        return (
            "".join(self.flight_number.upper().split()),
            self.origin.strip().upper(),
            self.destination.strip().upper(),
        )


@dataclass(frozen=True)
class ScheduleMatch:
    departure: FlightSchedule
    arrival: FlightSchedule


@dataclass(frozen=True)
class ScheduleMatchReport:
    departure_count: int
    arrival_count: int
    matched: int
    unmatched_departures: int
    ambiguous_departures: int


def match_schedules(
    departures: Iterable[FlightSchedule],
    arrivals: Iterable[FlightSchedule],
    *,
    max_flight_duration: timedelta = timedelta(hours=12),
) -> tuple[list[ScheduleMatch], ScheduleMatchReport]:
    """Match only one-to-one candidates using scheduled data available preflight.

    Multiple plausible arrival schedules, duplicate rows, or multiple departures
    claiming one arrival are excluded rather than resolved using actual times.
    Timestamps must be naive and in the same local time zone (Korean domestic
    routes); this function must not be used for cross-time-zone routes.
    """
    if max_flight_duration <= timedelta(0):
        raise ValueError("max_flight_duration must be positive")

    departure_list, arrival_list = list(departures), list(arrivals)
    if any(item.scheduled_at.tzinfo is not None for item in chain(departure_list, arrival_list)):
        raise ValueError("schedule matching expects naive same-zone timestamps")
    if any(
        not all(item.route_key) or item.route_key[1] == item.route_key[2]
        for item in chain(departure_list, arrival_list)
    ):
        raise ValueError("flight number and distinct route airports are required")
    by_route: dict[tuple[tuple[str, str, str], date], list[int]] = defaultdict(list)
    for index, arrival in enumerate(arrival_list):
        by_route[(arrival.route_key, arrival.scheduled_at.date())].append(index)

    candidates: list[list[int]] = []
    for departure in departure_list:
        first_date = departure.scheduled_at.date()
        last_date = (departure.scheduled_at + max_flight_duration).date()
        day_count = (last_date - first_date).days
        candidates.append(
            [
                index
                for day in range(day_count + 1)
                for index in by_route.get(
                    (departure.route_key, first_date + timedelta(days=day)), []
                )
                if timedelta(0)
                < arrival_list[index].scheduled_at - departure.scheduled_at
                <= max_flight_duration
            ]
        )
    claims = Counter(index for choices in candidates for index in choices)
    matches: list[ScheduleMatch] = []
    unmatched = ambiguous = 0
    for departure, choices in zip(departure_list, candidates, strict=True):
        if not choices:
            unmatched += 1
        elif len(choices) != 1 or claims[choices[0]] != 1:
            ambiguous += 1
        else:
            matches.append(ScheduleMatch(departure, arrival_list[choices[0]]))
    return matches, ScheduleMatchReport(
        departure_count=len(departure_list),
        arrival_count=len(arrival_list),
        matched=len(matches),
        unmatched_departures=unmatched,
        ambiguous_departures=ambiguous,
    )
