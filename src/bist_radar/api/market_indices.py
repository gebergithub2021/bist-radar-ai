"""Optional, development-only BIST index snapshot; no live quote claims."""

import logging
import math
import os
from datetime import date, datetime
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

from fastapi import APIRouter

router = APIRouter()
logger = logging.getLogger(__name__)

INDEX_SYMBOLS = ("XU100", "XU030", "XBANK")
CACHE_TTL = 300
_lock = Lock()
_cached: tuple[float, dict] | None = None


def _history(symbol: str):
    import yfinance as yf

    return yf.Ticker(f"{symbol}.IS").history(
        period="1mo", interval="1d", auto_adjust=False, timeout=5
    )


def _index_quote(symbol: str, today: date) -> dict:
    """Use only dated daily observations strictly before the Istanbul date."""
    try:
        frame = _history(symbol)
        closes = frame["Close"]
        observations = {}
        for timestamp, raw_close in closes.items():
            day = (timestamp.tz_convert("Europe/Istanbul") if timestamp.tzinfo else timestamp).date()
            if day >= today:
                continue
            if day in observations:
                raise ValueError("Duplicate index observation")
            observations[day] = raw_close
        dates = sorted(observations)
        if len(dates) < 2:
            raise ValueError("Insufficient index observations")
        previous, latest = dates[-2:]
        close = float(observations[latest])
        prior_close = float(observations[previous])
        if not all(math.isfinite(value) and value > 0 for value in (close, prior_close)):
            raise ValueError("Invalid closing value")
        change = (close / prior_close - 1) * 100
        if not math.isfinite(change):
            raise ValueError("Invalid index change")
        return {
            "symbol": symbol, "date": latest.isoformat(),
            "close": round(close, 2), "change_percent": round(change, 2),
        }
    except Exception as exc:
        # Provider failures are isolated; never disclose upstream exception messages.
        logger.warning("Index data unavailable: symbol=%s type=%s", symbol, type(exc).__name__)
        return {"symbol": symbol, "date": None, "close": None, "change_percent": None}


@router.get("/market/indices")
def market_indices() -> dict:
    """Return a cached snapshot independent of the long BIST 100 scanner."""
    global _cached
    if os.getenv("BIST_RADAR_DEV_INDICES") != "true":
        return {"status": "disabled", "items": []}

    with _lock:
        if _cached is not None and monotonic() - _cached[0] < CACHE_TTL:
            return _cached[1]

        today = datetime.now(ZoneInfo("Europe/Istanbul")).date()
        items = [_index_quote(symbol, today) for symbol in INDEX_SYMBOLS]
        available = sum(item["date"] is not None for item in items)
        status = "ok" if available == len(items) else "partial" if available else "unavailable"
        result = {"status": status, "items": items}
        _cached = (monotonic(), result)
        return result
