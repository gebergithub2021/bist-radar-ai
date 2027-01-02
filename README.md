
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


## KAP request protection (single backend process)

Public disclosure and financial report requests share a serialized request
policy: at least two seconds between upstream requests, no automatic retry,
and a minimum ten-minute cooldown after HTTP 403/429/5xx or a transport
failure (respecting longer Retry-After values). Fresh cached data remains
usable during cooldown; expired data is not presented as fresh. Member lists
are cached for 24 hours, recent disclosure chunks and report responses for
15 minutes, older disclosure chunks for 24 hours, and successfully parsed
financial snapshots for one hour. Caches are bounded in memory; the existing
disclosure disk cache has expiry and atomic writes. Member lookup is lazy,
so fundamental-source errors can be isolated from the radar's technical
results. This policy coordinates one process, not multiple workers or server
restarts; production needs a shared limiter and authorized data access.
