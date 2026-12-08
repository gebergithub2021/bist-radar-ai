import json
import warnings
from datetime import date
from pathlib import Path

import pandas as pd


TRADING_HOLIDAYS_PATH = Path(__file__).with_name("trading_holidays.json")



class BISTTradingCalendar:
    """Basic trading-day calendar for Borsa Istanbul."""

    
    def __init__(self) -> None:
        """Initialize the trading calendar with validated holiday data."""
        self._warned_years: set[int] = set()

        try:
            self._holiday_data = self._load_holiday_data()
            self._validate_holiday_data(self._holiday_data)

        except (OSError, ValueError) as exc:
            warnings.warn(
                f"Failed to load BIST holiday calendar: {exc}. "
                "Using fallback calendar with fixed holidays only.",
                RuntimeWarning,
                stacklevel=2,
            )

            self._holiday_data = self._get_fallback_holiday_data()


    @staticmethod
    def _get_fallback_holiday_data() -> dict:
        """Return minimal fallback holiday calendar data."""
        return {
            "schema_version": 1,
            "market": "BIST",
            "timezone": "Europe/Istanbul",
            "years": {},
        }

    @staticmethod
    def _load_holiday_data() -> dict:
        """Load holiday calendar data from the local JSON file."""
        with TRADING_HOLIDAYS_PATH.open(
            mode="r",
            encoding="utf-8",
        ) as file:
            return json.load(file)


    @staticmethod
    def _validate_holiday_data(data: dict) -> None:
        """Validate the basic holiday calendar structure."""
        if not isinstance(data, dict):
            raise ValueError("Holiday calendar must be a dictionary.")

        if data.get("schema_version") != 1:
            raise ValueError("Unsupported holiday calendar schema version.")

        if data.get("market") != "BIST":
            raise ValueError("Invalid holiday calendar market.")

        if data.get("timezone") != "Europe/Istanbul":
            raise ValueError("Invalid holiday calendar timezone.")

        if not isinstance(data.get("years"), dict):
            raise ValueError("Invalid holiday calendar years.")
    
        
        for year in data["years"]:
            if (
                not isinstance(year, str)
                or len(year) != 4
                or not year.isascii()
                or not year.isdigit()
                or int(year) < 1
            ):
                raise ValueError(
                    f"Invalid holiday calendar year: {year}"
                )

            if not isinstance(data["years"][year], dict):
                raise ValueError(
                    f"Invalid holiday data for year: {year}"
                )

            
            
            
            for field in ("full_days", "half_days"):
                if not isinstance(data["years"][year].get(field), list):
                    raise ValueError(
                        f"Invalid {field} for year: {year}"
                    )

                seen_dates: set[date] = set()

                for value in data["years"][year][field]:
                    parsed_date = BISTTradingCalendar._validate_date_string(value)

                    if parsed_date.year != int(year):
                        raise ValueError(
                            f"Holiday date {value} does not match year: {year}"
                        )

                    if parsed_date in seen_dates:
                        raise ValueError(
                            f"Duplicate holiday date {value} in {field} for year: {year}"
                        )

                    seen_dates.add(parsed_date)

            full_days = set(data["years"][year]["full_days"])
            half_days = set(data["years"][year]["half_days"])

            overlapping_dates = full_days & half_days

            if overlapping_dates:
                raise ValueError(
                    f"Overlapping full and half holiday dates for year: {year}: "
                    f"{', '.join(sorted(overlapping_dates))}"
                )

    
    @staticmethod
    def _validate_date_string(value: str) -> date:
        """Validate and parse an ISO holiday date."""
        if not isinstance(value, str):
            raise ValueError("Holiday date must be a string.")
          
        try:
            parsed_date = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(
                f"Invalid holiday date: {value}"
            ) from exc

        if parsed_date.isoformat() != value:
            raise ValueError(
                f"Invalid holiday date format: {value}"
            )

        return parsed_date

    
    def _warn_if_unsupported_year(self, year: int) -> None:
        """Warn once per unsupported calendar year."""
        if str(year) in self._holiday_data["years"]:
            return

        if year in self._warned_years:
            return

        warnings.warn(
            f"BIST holiday calendar data is unavailable for {year}. "
            "Only fixed holidays are considered.",
            RuntimeWarning,
            stacklevel=2,
        )

        self._warned_years.add(year)

    def is_half_day(self, day: date) -> bool:
        """Check known BIST half trading days."""
        self._warn_if_unsupported_year(day.year)
        fixed_half_days = {
            (10, 28),  # Cumhuriyet Bayrami arifesi
        }

        year_data = self._holiday_data["years"].get(
            str(day.year), {}
        )

        variable_half_days = year_data.get("half_days", [])

        return (
            (day.month, day.day) in fixed_half_days
            or day.isoformat() in variable_half_days
        )

    
    def is_holiday(self, day: date) -> bool:
        """Check known full-day BIST holidays."""
        self._warn_if_unsupported_year(day.year)
        fixed_holidays = {
            (1, 1),    # Yilbasi
            (4, 23),   # Ulusal Egemenlik ve Cocuk Bayrami
            (5, 1),    # Emek ve Dayanisma Gunu
            (5, 19),   # Ataturk'u Anma, Genclik ve Spor Bayrami
            (7, 15),   # Demokrasi ve Milli Birlik Gunu
            (8, 30),   # Zafer Bayrami
            (10, 29),  # Cumhuriyet Bayrami
        }

        year_data = self._holiday_data["years"].get(
            str(day.year), {}
        )

        variable_holidays = year_data.get("full_days", [])

        if day.isoformat() in variable_holidays:
            return True
        return (day.month, day.day) in fixed_holidays
    
    def is_trading_day(self, day: date) -> bool:
        """Check whether a date is a potential BIST trading day."""
        is_weekday = day.weekday() < 5
        is_not_holiday = not self.is_holiday(day)

        return is_weekday and is_not_holiday


    
    def get_trading_days(
        self,
        start: date,
        end: date,
    ) -> list[date]:
        """Return potential BIST trading days; end is exclusive."""
        if start >= end:
            return []

        days = pd.bdate_range(
            start=start,
            end=end - pd.Timedelta(days=1),
        )

        return [
            day.date()
            for day in days
            if self.is_trading_day(day.date())
        ]

