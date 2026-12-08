
import pytest
from datetime import date

from bist_radar.data.trading_calendar import BISTTradingCalendar



def test_calendar_regular_trading_day():
    """Check that a regular weekday is a trading day."""
    calendar = BISTTradingCalendar()

    day = date(2026, 11, 18)

    assert calendar.is_trading_day(day) is True
    assert calendar.is_holiday(day) is False
    assert calendar.is_half_day(day) is False

def test_calendar_weekend_is_not_trading_day():
    """Check that weekends are not trading days."""
    calendar = BISTTradingCalendar()

    saturday = date(2026, 11, 21)
    sunday = date(2026, 11, 22)

    assert calendar.is_trading_day(saturday) is False
    assert calendar.is_trading_day(sunday) is False

def test_calendar_public_holiday_is_not_trading_day():
    """Check that public holidays are not trading days."""
    calendar = BISTTradingCalendar()

    day = date(2026, 10, 29)

    assert calendar.is_holiday(day) is True
    assert calendar.is_trading_day(day) is False
    assert calendar.is_half_day(day) is False

def test_calendar_half_day_is_trading_day():
    """Check that half trading days remain trading days."""
    calendar = BISTTradingCalendar()

    day = date(2026, 10, 28)

    assert calendar.is_half_day(day) is True
    assert calendar.is_holiday(day) is False
    assert calendar.is_trading_day(day) is True

def test_calendar_2026_religious_holidays():
    """Check religious holidays in the 2026 calendar."""
    calendar = BISTTradingCalendar()

    holidays = [
        date(2026, 3, 20),
        date(2026, 3, 21),
        date(2026, 3, 22),
        date(2026, 5, 27),
        date(2026, 5, 28),
        date(2026, 5, 29),
        date(2026, 5, 30),
    ]

    for day in holidays:
        assert calendar.is_holiday(day) is True
        assert calendar.is_trading_day(day) is False
        assert calendar.is_half_day(day) is False

def test_calendar_2026_religious_half_days():
    """Check religious holiday eves in the 2026 calendar."""
    calendar = BISTTradingCalendar()

    half_days = [
        date(2026, 3, 19),
        date(2026, 5, 26),
    ]

    for day in half_days:
        assert calendar.is_half_day(day) is True
        assert calendar.is_holiday(day) is False
        assert calendar.is_trading_day(day) is True

def test_calendar_2027_religious_holidays():
    """Check religious holidays in the 2027 calendar."""
    calendar = BISTTradingCalendar()

    holidays = [
        date(2027, 3, 9),
        date(2027, 3, 10),
        date(2027, 3, 11),
        date(2027, 5, 16),
        date(2027, 5, 17),
        date(2027, 5, 18),
        date(2027, 5, 19),
    ]

    for day in holidays:
        assert calendar.is_holiday(day) is True
        assert calendar.is_trading_day(day) is False
        assert calendar.is_half_day(day) is False

def test_calendar_2027_religious_half_days():
    """Check religious holiday eves in the 2027 calendar."""
    calendar = BISTTradingCalendar()

    ramadan_eve = date(2027, 3, 8)
    sacrifice_eve = date(2027, 5, 15)

    assert calendar.is_half_day(ramadan_eve) is True
    assert calendar.is_holiday(ramadan_eve) is False
    assert calendar.is_trading_day(ramadan_eve) is True

    assert calendar.is_half_day(sacrifice_eve) is True
    assert calendar.is_holiday(sacrifice_eve) is False
    assert calendar.is_trading_day(sacrifice_eve) is False


def test_calendar_loads_holiday_data():
    """Check that holiday data is loaded from the JSON file."""
    data = BISTTradingCalendar._load_holiday_data()

    assert data["schema_version"] == 1
    assert data["market"] == "BIST"
    assert data["timezone"] == "Europe/Istanbul"
    assert isinstance(data["years"], dict)
    assert "2026" in data["years"]
    assert "2027" in data["years"]

def test_calendar_validates_holiday_data():
    """Check that valid holiday data passes validation."""
    data = BISTTradingCalendar._load_holiday_data()

    BISTTradingCalendar._validate_holiday_data(data)


def test_calendar_rejects_invalid_schema_version():
    """Check that unsupported schema versions are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    data["schema_version"] = 999

    with pytest.raises(
        ValueError,
        match="Unsupported holiday calendar schema version",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

def test_calendar_rejects_invalid_market():
    """Check that unsupported market values are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    data["market"] = "NASDAQ"

    with pytest.raises(
        ValueError,
        match="Invalid holiday calendar market",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

def test_calendar_rejects_invalid_timezone():
    """Check that unsupported timezone values are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    data["timezone"] = "America/New_York"

    with pytest.raises(
        ValueError,
        match="Invalid holiday calendar timezone",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

def test_calendar_rejects_invalid_years_structure():
    """Check that invalid years structures are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    data["years"] = []

    with pytest.raises(
        ValueError,
        match="Invalid holiday calendar years",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

@pytest.mark.parametrize("invalid_year", ["202X", "0000", "28"])
def test_calendar_rejects_invalid_year_keys(invalid_year):
    """Check that invalid year keys are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    data["years"][invalid_year] = {
        "full_days": [],
        "half_days": [],
    }

    with pytest.raises(
        ValueError,
        match="Invalid holiday calendar year",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

def test_calendar_rejects_invalid_year_data():
    """Check that invalid year data structures are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    data["years"]["2026"] = []

    with pytest.raises(
        ValueError,
        match="Invalid holiday data for year: 2026",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

@pytest.mark.parametrize(
    "field, invalid_value",
    [
        ("full_days", "2026-03-20"),
        ("half_days", None),
    ],
)
def test_calendar_rejects_invalid_holiday_lists(
    field, invalid_value
):
    """Check that invalid holiday list structures are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    data["years"]["2026"][field] = invalid_value

    with pytest.raises(
        ValueError,
        match=f"Invalid {field} for year: 2026",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

@pytest.mark.parametrize(
    "value, expected",
    [
        ("2026-03-20", date(2026, 3, 20)),
        ("2027-03-09", date(2027, 3, 9)),
        ("2028-02-29", date(2028, 2, 29)),
    ],
)
def test_calendar_accepts_valid_date_strings(value, expected):
    """Check that valid ISO date strings are parsed correctly."""
    result = BISTTradingCalendar._validate_date_string(value)

    assert result == expected
    assert isinstance(result, date)

@pytest.mark.parametrize(
    "value, expected_error",
    [
        ("2027-02-30", "Invalid holiday date"),
        ("2027-13-01", "Invalid holiday date"),
        ("20270309", "Invalid holiday date format"),
        ("2027-02-29", "Invalid holiday date"),
        (None, "Holiday date must be a string"),
    ],
)
def test_calendar_rejects_invalid_date_strings(
    value, expected_error
):
    """Check that invalid holiday date values are rejected."""
    with pytest.raises(ValueError, match=expected_error):
        BISTTradingCalendar._validate_date_string(value)

def test_calendar_rejects_holiday_date_year_mismatch():
    """Check that holiday dates must match their calendar year."""
    data = BISTTradingCalendar._load_holiday_data()

    data["years"]["2026"]["full_days"].append("2027-03-09")

    with pytest.raises(
        ValueError,
        match="Holiday date 2027-03-09 does not match year: 2026",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

@pytest.mark.parametrize("field", ["full_days", "half_days"])
def test_calendar_rejects_duplicate_holiday_dates(field):
    """Check that duplicate holiday dates are rejected."""
    data = BISTTradingCalendar._load_holiday_data()

    holiday_date = data["years"]["2026"][field][0]

    data["years"]["2026"][field].append(holiday_date)

    with pytest.raises(
        ValueError,
        match=f"Duplicate holiday date {holiday_date} in {field}",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

def test_calendar_rejects_overlapping_holiday_dates():
    """Check that full and half holiday dates cannot overlap."""
    data = BISTTradingCalendar._load_holiday_data()

    holiday_date = data["years"]["2026"]["full_days"][0]

    data["years"]["2026"]["half_days"].append(holiday_date)

    with pytest.raises(
        ValueError,
        match="Overlapping full and half holiday dates for year: 2026",
    ):
        BISTTradingCalendar._validate_holiday_data(data)

def test_calendar_uses_dynamic_full_day_holidays():
    """Check that dynamically added full-day holidays are recognized."""
    calendar = BISTTradingCalendar()

    calendar._holiday_data["years"]["2028"] = {
        "full_days": ["2028-02-15"],
        "half_days": [],
    }

    holiday = date(2028, 2, 15)

    assert calendar.is_holiday(holiday) is True
    assert calendar.is_half_day(holiday) is False
    assert calendar.is_trading_day(holiday) is False

def test_calendar_uses_dynamic_half_day_holidays():
    """Check that dynamically added half-day holidays are recognized."""
    calendar = BISTTradingCalendar()

    calendar._holiday_data["years"]["2028"] = {
        "full_days": [],
        "half_days": ["2028-02-15"],
    }

    holiday = date(2028, 2, 15)

    assert calendar.is_half_day(holiday) is True
    assert calendar.is_holiday(holiday) is False
    assert calendar.is_trading_day(holiday) is True

def test_calendar_warns_for_unsupported_year():
    """Check that unsupported calendar years generate a warning."""
    calendar = BISTTradingCalendar()

    calendar._holiday_data["years"].pop("2028", None)

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2028",
    ):
        calendar.is_holiday(date(2028, 2, 15))

    assert 2028 in calendar._warned_years

def test_calendar_warns_only_once_per_unsupported_year():
    """Check that each unsupported year generates only one warning."""
    calendar = BISTTradingCalendar()

    calendar._holiday_data["years"].pop("2028", None)

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2028",
    ) as recorded:
        calendar.is_holiday(date(2028, 2, 15))
        calendar.is_half_day(date(2028, 2, 16))
        calendar.is_trading_day(date(2028, 2, 17))

    assert len(recorded) == 1
    assert calendar._warned_years == {2028}

def test_calendar_warns_for_each_unsupported_year():
    """Check that different unsupported years generate separate warnings."""
    calendar = BISTTradingCalendar()

    calendar._holiday_data["years"].pop("2028", None)
    calendar._holiday_data["years"].pop("2029", None)

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2028",
    ):
        calendar.is_holiday(date(2028, 2, 15))

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2029",
    ):
        calendar.is_holiday(date(2029, 2, 15))

    assert calendar._warned_years == {2028, 2029}

def test_calendar_does_not_warn_for_supported_years(recwarn):
    """Check that supported calendar years generate no warnings."""
    calendar = BISTTradingCalendar()

    calendar.is_holiday(date(2026, 3, 20))
    calendar.is_half_day(date(2026, 3, 19))
    calendar.is_holiday(date(2027, 3, 9))
    calendar.is_half_day(date(2027, 3, 8))

    assert len(recwarn) == 0
    assert calendar._warned_years == set()

def test_calendar_uses_fallback_when_json_is_missing(monkeypatch):
    """Check that missing JSON files trigger the fallback calendar."""

    def mock_load_holiday_data():
        raise FileNotFoundError("Holiday JSON file not found")

    monkeypatch.setattr(
        BISTTradingCalendar,
        "_load_holiday_data",
        staticmethod(mock_load_holiday_data),
    )

    with pytest.warns(
        RuntimeWarning,
        match="Using fallback calendar with fixed holidays only",
    ):
        calendar = BISTTradingCalendar()

    assert calendar._holiday_data == {
        "schema_version": 1,
        "market": "BIST",
        "timezone": "Europe/Istanbul",
        "years": {},
    }

def test_calendar_uses_fallback_when_json_is_corrupted(monkeypatch):
    """Check that corrupted JSON files trigger the fallback calendar."""
    import json

    def mock_load_holiday_data():
        raise json.JSONDecodeError("Invalid JSON", "{", 1)

    monkeypatch.setattr(
        BISTTradingCalendar,
        "_load_holiday_data",
        staticmethod(mock_load_holiday_data),
    )

    with pytest.warns(
        RuntimeWarning,
        match="Using fallback calendar with fixed holidays only",
    ):
        calendar = BISTTradingCalendar()

    assert calendar._holiday_data == {
        "schema_version": 1,
        "market": "BIST",
        "timezone": "Europe/Istanbul",
        "years": {},
    }

def test_calendar_uses_fallback_when_json_is_invalid(monkeypatch):
    """Check that invalid holiday data triggers the fallback calendar."""

    def mock_load_holiday_data():
        return {
            "schema_version": 999,
            "market": "BIST",
            "timezone": "Europe/Istanbul",
            "years": {},
        }

    monkeypatch.setattr(
        BISTTradingCalendar,
        "_load_holiday_data",
        staticmethod(mock_load_holiday_data),
    )

    with pytest.warns(
        RuntimeWarning,
        match="Using fallback calendar with fixed holidays only",
    ):
        calendar = BISTTradingCalendar()

    assert calendar._holiday_data == {
        "schema_version": 1,
        "market": "BIST",
        "timezone": "Europe/Istanbul",
        "years": {},
    }

def test_calendar_fallback_preserves_fixed_holidays(monkeypatch):
    """Check that fallback calendar preserves fixed public holidays."""

    def mock_load_holiday_data():
        raise FileNotFoundError("Holiday JSON file not found")

    monkeypatch.setattr(
        BISTTradingCalendar,
        "_load_holiday_data",
        staticmethod(mock_load_holiday_data),
    )

    with pytest.warns(
        RuntimeWarning,
        match="Using fallback calendar with fixed holidays only",
    ):
        calendar = BISTTradingCalendar()

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2026",
    ):
        assert calendar.is_holiday(date(2026, 1, 1)) is True

    assert calendar.is_holiday(date(2026, 4, 23)) is True
    assert calendar.is_holiday(date(2026, 5, 1)) is True
    assert calendar.is_holiday(date(2026, 5, 19)) is True
    assert calendar.is_holiday(date(2026, 7, 15)) is True
    assert calendar.is_holiday(date(2026, 8, 30)) is True
    assert calendar.is_holiday(date(2026, 10, 29)) is True
    assert calendar.is_holiday(date(2026, 11, 18)) is False

def test_calendar_fallback_preserves_fixed_half_days(monkeypatch):
    """Check that fallback calendar preserves fixed half trading days."""

    def mock_load_holiday_data():
        raise FileNotFoundError("Holiday JSON file not found")

    monkeypatch.setattr(
        BISTTradingCalendar,
        "_load_holiday_data",
        staticmethod(mock_load_holiday_data),
    )

    with pytest.warns(
        RuntimeWarning,
        match="Using fallback calendar with fixed holidays only",
    ):
        calendar = BISTTradingCalendar()

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2026",
    ):
        assert calendar.is_half_day(date(2026, 10, 28)) is True

    assert calendar.is_holiday(date(2026, 10, 28)) is False
    assert calendar.is_trading_day(date(2026, 10, 28)) is True
    assert calendar.is_half_day(date(2026, 10, 29)) is False
    assert calendar.is_half_day(date(2026, 11, 18)) is False

def test_calendar_fallback_preserves_trading_days(monkeypatch):
    """Check trading days and weekends in the fallback calendar."""

    def mock_load_holiday_data():
        raise FileNotFoundError("Holiday JSON file not found")

    monkeypatch.setattr(
        BISTTradingCalendar,
        "_load_holiday_data",
        staticmethod(mock_load_holiday_data),
    )

    with pytest.warns(
        RuntimeWarning,
        match="Using fallback calendar with fixed holidays only",
    ):
        calendar = BISTTradingCalendar()

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2026",
    ):
        assert calendar.is_trading_day(date(2026, 11, 18)) is True

    assert calendar.is_trading_day(date(2026, 11, 21)) is False
    assert calendar.is_trading_day(date(2026, 11, 22)) is False
    assert calendar.is_trading_day(date(2026, 10, 29)) is False
    assert calendar.is_trading_day(date(2026, 10, 28)) is True

def test_calendar_get_trading_days_excludes_weekends():
    """Check that trading day ranges exclude weekends."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 11, 18),
        end=date(2026, 11, 24),
    )

    assert trading_days == [
        date(2026, 11, 18),
        date(2026, 11, 19),
        date(2026, 11, 20),
        date(2026, 11, 23),
    ]

def test_calendar_get_trading_days_excludes_fixed_holidays():
    """Check that trading day ranges exclude fixed public holidays."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 10, 26),
        end=date(2026, 11, 2),
    )

    assert trading_days == [
        date(2026, 10, 26),
        date(2026, 10, 27),
        date(2026, 10, 28),
        date(2026, 10, 30),
    ]

def test_calendar_get_trading_days_excludes_religious_holidays():
    """Check that trading day ranges exclude religious holidays."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 5, 25),
        end=date(2026, 6, 2),
    )

    assert trading_days == [
        date(2026, 5, 25),
        date(2026, 5, 26),
        date(2026, 6, 1),
    ]

def test_calendar_get_trading_days_across_years():
    """Check that trading day ranges work across calendar years."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 12, 30),
        end=date(2027, 1, 6),
    )

    assert trading_days == [
        date(2026, 12, 30),
        date(2026, 12, 31),
        date(2027, 1, 4),
        date(2027, 1, 5),
    ]

def test_calendar_get_trading_days_returns_empty_for_same_dates():
    """Check that identical start and end dates return an empty list."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 11, 18),
        end=date(2026, 11, 18),
    )

    assert trading_days == []

def test_calendar_get_trading_days_returns_empty_for_reversed_dates():
    """Check that reversed date ranges return an empty list."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 11, 25),
        end=date(2026, 11, 18),
    )

    assert trading_days == []

def test_calendar_get_trading_days_returns_empty_for_weekend():
    """Check that weekend-only date ranges return an empty list."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 11, 21),
        end=date(2026, 11, 23),
    )

    assert trading_days == []

def test_calendar_get_trading_days_returns_empty_for_holiday():
    """Check that holiday-only date ranges return an empty list."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 10, 29),
        end=date(2026, 10, 30),
    )

    assert trading_days == []

def test_calendar_get_trading_days_includes_single_half_day():
    """Check that a half-day-only range includes the trading day."""
    calendar = BISTTradingCalendar()

    trading_days = calendar.get_trading_days(
        start=date(2026, 10, 28),
        end=date(2026, 10, 29),
    )

    assert trading_days == [
        date(2026, 10, 28),
    ]

def test_calendar_get_trading_days_warns_for_unsupported_year():
    """Check that unsupported years warn but still return trading days."""
    calendar = BISTTradingCalendar()

    calendar._holiday_data["years"].pop("2028", None)

    with pytest.warns(
        RuntimeWarning,
        match="BIST holiday calendar data is unavailable for 2028",
    ) as recorded:
        trading_days = calendar.get_trading_days(
            start=date(2028, 10, 26),
            end=date(2028, 11, 1),
        )

    assert trading_days == [
        date(2028, 10, 26),
        date(2028, 10, 27),
        date(2028, 10, 30),
        date(2028, 10, 31),
    ]

    assert len(recorded) == 1
    assert calendar._warned_years == {2028}
