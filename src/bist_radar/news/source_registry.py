"""Reviewed source allowlist. Only first-party announcements are in scope."""

from dataclasses import dataclass
from types import MappingProxyType

from bist_radar.news.models import NewsCategory


@dataclass(frozen=True, slots=True)
class NewsSource:
    source_id: str
    name: str
    feed_url: str
    article_hosts: frozenset[str]
    category: NewsCategory
    terms_url: str
    attribution: str
    article_path_pattern: str | None = None


# Reviewed 2026-12-30. Direct publisher feed URLs documented by the institutions;
# live transport compatibility must be checked before enabling a public endpoint.
_SOURCES = (
    NewsSource(
        "fed", "Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml",
        frozenset({"www.federalreserve.gov", "federalreserve.gov"}), NewsCategory.WORLD,
        "https://www.federalreserve.gov/disclaimer.htm", "Federal Reserve Board",
    ),
    NewsSource(
        "ecb", "European Central Bank", "https://www.ecb.europa.eu/rss/press.html",
        frozenset({"www.ecb.europa.eu", "ecb.europa.eu"}), NewsCategory.WORLD,
        "https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html",
        "European Central Bank (information available free at source)",
        r"/{1,2}press/pr/date/[0-9]{4}/html/ecb\.pr[A-Za-z0-9_~.-]+\.en\.html",
    ),
    NewsSource(
        "eurostat", "Eurostat",
        "https://ec.europa.eu/eurostat/en/search?_estatsearchportlet_WAR_estatsearchportlet_collection=CAT_PREREL&_estatsearchportlet_WAR_estatsearchportlet_theme=PER_ECOFIN&p_p_id=estatsearchportlet_WAR_estatsearchportlet&p_p_lifecycle=2&p_p_mode=view&p_p_resource_id=atom&p_p_state=maximized",
        frozenset({"ec.europa.eu"}), NewsCategory.WORLD,
        "https://ec.europa.eu/eurostat/help/copyright-notice", "Eurostat, European Union (CC BY 4.0)",
    ),
    NewsSource(
        "sec", "SEC", "https://www.sec.gov/news/pressreleases.rss",
        frozenset({"www.sec.gov", "sec.gov"}), NewsCategory.WORLD,
        "https://www.sec.gov/privacy.htm", "U.S. Securities and Exchange Commission",
    ),
    NewsSource(
        "bls_cpi", "BLS", "https://www.bls.gov/feed/cpi.rss",
        frozenset({"www.bls.gov", "bls.gov"}), NewsCategory.WORLD,
        "https://www.bls.gov/opub/copyright-information.htm", "U.S. Bureau of Labor Statistics",
        r"/news\.release/archives/cpi_[0-9]{8}\.htm",
    ),
    NewsSource(
        "bls_employment", "BLS", "https://www.bls.gov/feed/empsit.rss",
        frozenset({"www.bls.gov", "bls.gov"}), NewsCategory.WORLD,
        "https://www.bls.gov/opub/copyright-information.htm", "U.S. Bureau of Labor Statistics",
        r"/news\.release/archives/empsit_[0-9]{8}\.htm",
    ),
)
SOURCES = MappingProxyType({source.source_id: source for source in _SOURCES})


def get_source(source_id: str) -> NewsSource:
    """Reject unknown and unapproved sources before any network request."""
    if not isinstance(source_id, str) or source_id not in SOURCES:
        raise ValueError("News source is not approved.")
    return SOURCES[source_id]
