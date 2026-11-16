import pytest

from lecture_helper.international_experiment import DESTINATIONS, observed_delay


@pytest.mark.parametrize(
    ("scheduled", "actual", "expected"),
    [("09:00", "09:15", 15), ("09:00", "09:16", 16), ("23:50", "00:20", 30),
     ("00:10", "23:55", -15)],
)
def test_departure_offset_handles_midnight(scheduled: str, actual: str, expected: int) -> None:
    assert observed_delay(scheduled, actual) == expected


def test_unrealistic_and_missing_departure_times_are_rejected() -> None:
    with pytest.raises(ValueError):
        observed_delay("09:00", "22:00")
    with pytest.raises(ValueError):
        observed_delay("09:00", ":")


def test_explicit_airport_mappings_are_distinct() -> None:
    assert DESTINATIONS["하네다"] == ("HND", "JP")
    assert DESTINATIONS["도쿄/나리타"] == ("NRT", "JP")
    assert DESTINATIONS["베이징 다싱"] == ("PKX", "CN")
    assert DESTINATIONS["뉴어크 리버티"] == ("EWR", "US")
