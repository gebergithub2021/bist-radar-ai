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

Before production: live smoke tests for every feed (some may require direct
network access, approved redirect updates, identification or feed-specific
parsing), verify third-party exclusions and attribution, implement aggregation,
refresh/cache policy, and FastAPI response model. No API route or scheduled
fetch is enabled by this initial commit. No new Python dependency is required.

Offline tests (run from repository root with project installed):

    python -m pytest tests/test_news_rss.py -v

Or using the standard library:

    python -m unittest discover -s tests -p test_news_rss.py -v
