# News module – initial source registry (2026-12-30)

The module is independent from KAP, market data and scanner code. It collects
headlines, original publisher links and timestamps only; it does not collect or
store article bodies, descriptions, images or authors. A news timestamp is UTC
and carries `date_kind`: `published` or `updated` (Atom fallback). Never label an
update as an original publication. Missing/ambiguous timestamps are rejected.

The registry is a development allowlist, not a guarantee of every item's reuse
rights. Only the institutions' own announcements are in scope. Check individual
notices/third-party material and attribution before enabling a public feed.
Keep original titles unmodified except whitespace normalization, present them as
plain text (never HTML), show source/required attribution, and open the original
HTTPS link externally (no framing, no article fetching or logo reuse).

| Source | Official feed directory | Terms |
| --- | --- | --- |
| Fed | https://www.federalreserve.gov/feeds/feeds.htm | https://www.federalreserve.gov/disclaimer.htm |
| ECB | https://www.ecb.europa.eu/home/html/rss.en.html | https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html |
| Eurostat | https://ec.europa.eu/eurostat/en/web/rss/ | https://ec.europa.eu/eurostat/help/copyright-notice |
| SEC | https://www.sec.gov/about/rss-feeds | https://www.sec.gov/privacy.htm |
| BLS | https://www.bls.gov/help/hlp_rss.htm | https://www.bls.gov/opub/copyright-information.htm |

Eurostat: CC BY 4.0 for EU-owned editorial content; include attribution and note
changes if made. ECB: cite source, retain accuracy, keep external browser links,
and comply with its notice regarding free availability in paid publications.
Fed, SEC, BLS: own public information only; no implication of endorsement.

BEA and GOV.UK remain future adapters; the BEA feed endpoint was not verified,
and GOV.UK requires a different API adapter. KAP's existing integration is not
changed; public commercial redistribution rights still require confirmation.
TCMB, TÜİK, SPK and commercial news sources are not enabled. Do not enable any
unapproved source via URL parameters; licensing review must precede changes.

Transport: fixed HTTPS endpoints, no redirects or proxies, bounded response
size, request timeout, no DTD/entity declarations, UTF-8 RSS/Atom only. URLs
must use an exact approved publisher hostname. Article URLs are never fetched.
A bad source raises a typed NewsProviderError; invalid entries are skipped and
logged with only trusted source identifiers and counts. If every entry is
invalid, the source fails rather than returning a misleading empty list.

## API and caching (second development package)

The read-only routes are registered on the existing FastAPI application. They do
not fetch at startup and are **disabled by default**. Only after live feed checks
and publication-rights review, opt in to reviewed sources using the environment
variable `BIST_RADAR_NEWS_SOURCES` (comma-separated IDs from the registry).
Unknown IDs fail closed. Restart the API process after editing configuration.
For a local test only, in PowerShell:

    $env:BIST_RADAR_NEWS_SOURCES = "fed,ecb,sec,bls_cpi,bls_employment"
    python -m uvicorn bist_radar.api.app:app --host 127.0.0.1 --port 8000

Endpoints:

- `GET /news/sources`: all registry source
  metadata, including attribution and terms; no network call.
- `GET /news`: all enabled sources, newest timestamp first, URL deduplication.
- `GET /news?source=fed&category=world&limit=20`: filter before fetching; limit
  from 1 to 100. `turkey` and `bist` are reserved categories with no enabled
  provider as yet. No symbol filter is implemented at this stage.

The API returns `status`, `items`, and per-source `sources` statuses. Successful
empty feeds differ from an outage. `ok` is all fresh; `partial` means at least
one stale or unavailable source and at least one usable snapshot; `no_sources`
means no enabled source matches the filter. `disabled` and `unavailable` return
HTTP 503. Unknown source/category and out-of-range limit return HTTP 422.
Frontend must show stale/unavailable states and attribution; never treat
`updated` as publication time. The response is not browser-cacheable.

In-process metadata cache: 10-minute successful refresh TTL, up to 60 minutes
since last success for stale fallback, 1-minute failed-source retry cooldown.
The cache is not on disk and is per API worker. At most five source requests are
made in parallel during a single refresh; concurrent news requests coalesce
through a news-only lock. There is no scheduled background poll. A slow first
request may wait for network timeouts. The API still shares server resources
with other routes, so production load and rate-limit testing remains necessary.

Before production: perform live smoke tests for each enabled feed (some may
require approved redirect updates, identification or feed-specific parsing),
verify individual third-party exclusions, attribution, and production load.
KAP integration is unchanged. No new Python dependency is required.

Offline tests (run from repository root with project installed):

    python -m pytest tests/test_news_rss.py tests/test_news_service.py tests/test_news_api.py -v

Or using the standard library:

    python -m unittest discover -s tests -p 'test_news_*.py' -v

## Live smoke-test follow-up (third development package)

Local live checks on 2026-12-30 returned 20 Fed, 15 mixed ECB, 25 SEC
and 12 entries each for the BLS CPI and Employment Situation feeds. These are
pre-filter observations, not guarantees of the final result count.

- ECB retains only direct English-language press-release paths; interviews,
  speeches and other paths are excluded. A feed with only excluded entries
  is a successful empty result. This is a conservative path-based filter,
  not a substitute for item-level rights review.
- The general BLS feed ID `bls` is replaced by `bls_cpi` and
  `bls_employment` during development. Each has its own cache and failure
  status, keeps the BLS publisher name and accepts only matching individual
  archived releases. A changed URL format requires review rather than
  silently broadening the filter.
- Eurostat failed with SSLCertVerificationError. Leave it out of the enabled
  sources until the certificate chain/trust store is diagnosed and a verified
  HTTPS request succeeds. The registry entry is retained for later testing.
  No certificate verification bypass, HTTP fallback or insecure retry.
- TLS uses an explicit default validating context. Certificate failures
  log the source ID and fixed failure type only, not certificate details.
- The API remains disabled by default. No KAP or market-data changes.
