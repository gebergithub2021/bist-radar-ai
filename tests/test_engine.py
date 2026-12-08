"""Tests for scanner engine."""

import pandas as pd
import pytest

from bist_radar.data.provider import MarketDataProvider
from bist_radar.scanner.engine import ScannerEngine


def make_market_df(
    close: list[float],
    volume: list[float] | None = None,
) -> pd.DataFrame:
    """Create market data required by scanner tests."""

    if volume is None:
        volume = [1000] * len(close)

    return pd.DataFrame(
        {
            "Close": close,
            "High": [value + 1 for value in close],
            "Low": [value - 1 for value in close],
            "Volume": volume,
        }
    )


class FakeProvider(MarketDataProvider):
    """Fake provider for scanner engine tests."""

    def get_symbols(self) -> list[str]:
        return ["TEST"]

    def get_history(
        self,
        symbol: str,
        start,
        end,
    ) -> pd.DataFrame:
        close = list(range(100, 140))

        volume = (
            [1000] * 39
            + [1500]
        )

        return make_market_df(
            close=close,
            volume=volume,
        )


def test_scan_symbol_returns_true_when_strategy_passes():
    """A symbol should pass when strategy conditions are satisfied."""

    provider = FakeProvider()
    engine = ScannerEngine(provider)

    result = engine.scan_symbol(
        "TEST",
        None,
        None,
    )

    assert result


def test_scan_symbol_returns_false_when_strategy_fails():
    """A symbol should fail when strategy conditions are not satisfied."""

    class FailingProvider(FakeProvider):
        def get_history(
            self,
            symbol: str,
            start,
            end,
        ) -> pd.DataFrame:
            close = list(range(140, 100, -1))

            return make_market_df(
                close=close,
            )

    provider = FailingProvider()
    engine = ScannerEngine(provider)

    result = engine.scan_symbol(
        "TEST",
        None,
        None,
    )

    assert not result


def test_scan_symbols_returns_only_matching_symbols():
    """Only symbols that pass the strategy should be returned."""

    class MixedProvider(FakeProvider):
        def get_history(
            self,
            symbol: str,
            start,
            end,
        ) -> pd.DataFrame:
            if symbol == "PASS":
                close = list(range(100, 140))
            else:
                close = list(range(140, 100, -1))

            return make_market_df(
                close=close,
            )

    provider = MixedProvider()
    engine = ScannerEngine(provider)

    result = engine.scan_symbols(
        ["PASS", "FAIL"],
        None,
        None,
    )

    assert result == ["PASS"]


def test_get_scan_result_returns_detailed_result():
    """Detailed scan result should contain expected values."""

    provider = FakeProvider()
    engine = ScannerEngine(provider)

    result = engine.get_scan_result(
        "TEST",
        None,
        None,
    )

    assert result.symbol == "TEST"

    assert result.above_sma20
    assert result.rsi_above_50
    assert result.macd_bullish

    assert result.score == 3
    assert result.passed

    assert result.volume > 0
    assert result.volume_sma20 > 0
    assert result.volume_ratio > 1
    assert result.volume_confirms_trend

    assert result.momentum5 > 0
    assert result.momentum20 > 0

    assert result.above_ema20
    assert result.ema_above_sma20

    assert result.atr14 > 0


def test_get_scan_results_returns_results_for_all_symbols():
    """Detailed scan results should be returned for all symbols."""

    class MixedProvider(FakeProvider):
        def get_history(
            self,
            symbol: str,
            start,
            end,
        ) -> pd.DataFrame:
            if symbol == "PASS":
                close = list(range(100, 140))
            else:
                close = list(range(140, 100, -1))

            return make_market_df(
                close=close,
            )

    provider = MixedProvider()
    engine = ScannerEngine(provider)

    results = engine.get_scan_results(
        ["PASS", "FAIL"],
        None,
        None,
    )

    assert len(results) == 2

    assert results[0].symbol == "PASS"
    assert results[0].passed

    assert results[1].symbol == "FAIL"
    assert not results[1].passed


def test_get_ranked_scan_results_sorts_by_weighted_score_descending():
    """Results should be sorted from highest to lowest weighted score."""

    class RankedProvider(FakeProvider):
        def get_history(
            self,
            symbol: str,
            start,
            end,
        ) -> pd.DataFrame:
            if symbol == "STRONG":
                close = list(range(100, 140))

            elif symbol == "WEAK":
                close = (
                    list(range(100, 120))
                    + list(range(120, 100, -1))
                )

            else:
                close = list(range(140, 100, -1))

            return make_market_df(
                close=close,
            )

    provider = RankedProvider()
    engine = ScannerEngine(provider)

    results = engine.get_ranked_scan_results(
        ["FAIL", "WEAK", "STRONG"],
        None,
        None,
    )

    scores = [
        result.weighted_score
        for result in results
    ]

    assert scores == sorted(
        scores,
        reverse=True,
    )

def test_get_scan_results_skips_symbol_when_provider_fails():
    """One provider failure should not stop the whole scan."""

    class PartiallyFailingProvider(FakeProvider):
        def get_history(
            self,
            symbol: str,
            start,
            end,
        ) -> pd.DataFrame:
            if symbol == "BROKEN":
                raise RuntimeError(
                    "Market data unavailable"
                )

            close = list(range(100, 140))

            return make_market_df(
                close=close,
            )

    provider = PartiallyFailingProvider()
    engine = ScannerEngine(provider)

    results = engine.get_scan_results(
        [
            "THYAO",
            "BROKEN",
            "ASELS",
        ],
        None,
        None,
    )

    assert [
        result.symbol
        for result in results
    ] == [
        "THYAO",
        "ASELS",
    ]



def test_scanner_calculates_indicators_from_cached_prices(
    tmp_path,
    monkeypatch,
):

    """Scanner should calculate indicators from cached OHLCV data."""

    from datetime import date, timedelta

    from bist_radar.data.yahoo_provider import YahooFinanceProvider

    provider = YahooFinanceProvider(
        cache_dir=str(tmp_path),
    )

    start = date(2026, 1, 5)
    dates = pd.bdate_range(
        start=start,
        periods=60,
    )

    close = [100.0 + i for i in range(len(dates))]

    prices = pd.DataFrame(
        {
            "Date": dates,
            "Open": close,
            "High": [value + 1 for value in close],
            "Low": [value - 1 for value in close],
            "Close": close,
            "Volume": [1000] * len(dates),
        }
    )

    provider.price_cache.save("TEST", prices)


    def forbid_download(*args, **kwargs):
        raise AssertionError(
            "Yahoo download should not be called"
        )

    monkeypatch.setattr(
        "bist_radar.data.yahoo_provider.yf.download",
        forbid_download,
    )


    engine = ScannerEngine(provider)

    result = engine.get_scan_result(
        symbol="TEST",
        start=start,
        end=(dates[-1] + timedelta(days=1)).date(),
    )

    assert result.symbol == "TEST"
    assert result.sma20 > 0
    assert 0 <= result.rsi14 <= 100
    assert pd.notna(result.macd)


class InvalidIndicatorProvider(FakeProvider):
    """Return insufficient history for one symbol."""

    def get_history(self, symbol, start, end):
        if symbol == "BROKEN":
            return make_market_df(close=[100.0, 101.0])
        return super().get_history(symbol, start, end)


def test_ranked_scan_isolates_invalid_indicators():
    engine = ScannerEngine(InvalidIndicatorProvider())

    results = engine.get_ranked_scan_results(
        ["THYAO", "BROKEN", "ASELS"], None, None
    )

    assert {result.symbol for result in results} == {"THYAO", "ASELS"}
    assert len(results) == 2


def test_invalid_indicator_failure_is_logged(caplog):
    engine = ScannerEngine(InvalidIndicatorProvider())

    with caplog.at_level("WARNING", logger="bist_radar.scanner.engine"):
        results = engine.get_scan_results(["BROKEN"], None, None)

    assert results == []
    assert any(
        record.name == "bist_radar.scanner.engine"
        and record.levelno >= 30
        and "BROKEN" in record.getMessage()
        for record in caplog.records
    )


def test_provider_failure_is_logged(caplog):
    class UnavailableProvider(FakeProvider):
        def get_history(self, symbol, start, end):
            raise RuntimeError("Market data unavailable")

    engine = ScannerEngine(UnavailableProvider())

    with caplog.at_level("WARNING", logger="bist_radar.scanner.engine"):
        results = engine.get_scan_results(["BROKEN"], None, None)

    assert results == []
    assert any(
        record.name == "bist_radar.scanner.engine"
        and record.levelno >= 30
        and "BROKEN" in record.getMessage()
        for record in caplog.records
    )


def test_unexpected_value_error_is_not_silently_swallowed():
    class UnexpectedFailureProvider(FakeProvider):
        def get_history(self, symbol, start, end):
            raise ValueError("Unexpected programming error")

    engine = ScannerEngine(UnexpectedFailureProvider())

    with pytest.raises(ValueError, match="Unexpected programming error"):
        engine.get_scan_results(["TEST"], None, None)


def test_provider_error_does_not_log_sensitive_message(caplog):
    class SensitiveFailureProvider(FakeProvider):
        def get_history(self, symbol, start, end):
            raise RuntimeError("api_key=synthetic-secret-for-test")

    engine = ScannerEngine(SensitiveFailureProvider())

    with caplog.at_level("WARNING", logger="bist_radar.scanner.engine"):
        assert engine.get_scan_results(["TEST"], None, None) == []

    assert "TEST" in caplog.text
    assert "synthetic-secret-for-test" not in caplog.text


def test_provider_failure_log_escapes_symbol_line_breaks(caplog):
    class UnavailableProvider(FakeProvider):
        def get_history(self, symbol, start, end):
            raise RuntimeError("Market data unavailable")

    engine = ScannerEngine(UnavailableProvider())
    symbol = "TEST\r\nFORGED LOG"

    with caplog.at_level("WARNING", logger="bist_radar.scanner.engine"):
        assert engine.get_scan_results([symbol], None, None) == []

    records = [
        record for record in caplog.records
        if record.name == "bist_radar.scanner.engine"
    ]
    assert len(records) == 1
    message = records[0].getMessage()
    assert "TEST" in message
    assert "\r" not in message
    assert "\n" not in message
