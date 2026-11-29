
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
