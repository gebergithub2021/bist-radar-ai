
MarketDataProvider Contract

Methods
--------
get_symbols() -> list[str]

get_history(
    symbol: str,
    start: date,
    end: date,
) -> pd.DataFrame

Required DataFrame columns:
- Date
- Open
- High
- Low
- Close
- Volume

## Optional local index overview

Run with `BIST_RADAR_DEV_INDICES=true` for private local development only. The
`GET /market/indices` route returns XU100, XU030 and XBANK from the existing
Yahoo Finance client (daily observations before the current Istanbul date),
with explicit dates and unavailable states. It is independent of the scanner
and cached for five minutes. Without the exact opt-in, it returns disabled
and makes no provider requests. Do not enable it for public/commercial
redistribution without verifying market-data rights.
