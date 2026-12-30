"""Deterministic news aggregation and cache tests (no live network)."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from unittest.mock import Mock

from bist_radar.news.cache import SourceStatus
from bist_radar.news.models import NewsCategory, NewsItem
from bist_radar.news.provider import NewsProviderError
from bist_radar.news.service import NewsService, NewsStatus
from bist_radar.news.source_registry import get_source


def item(source_id="fed", path="a", hour=10):
    source = get_source(source_id)
    host = sorted(source.article_hosts)[0]
    if source_id == "ecb":
        path = f"press/pr/date/2026/html/ecb.pr_{path}.en.html"
    return NewsItem("Policy update", source.name, datetime(2026, 12, 30, hour, tzinfo=UTC), f"https://{host}/{path}", source.category, source_id)


class TestNewsService(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.provider = Mock()
        self.provider.get_news.side_effect = lambda source: [item(source)]

    def service(self, sources=("fed", "ecb")):
        return NewsService(self.provider, sources, ttl=10, max_age=30, retry_delay=3, clock=lambda: self.now)

    def test_sources_are_combined_sorted_deduplicated_and_limited(self):
        self.provider.get_news.side_effect = lambda s: [item(s, "a", 10), item(s, "b", 11), item(s, "b", 11)]
        report = self.service().get_news(limit=3)
        self.assertEqual(report.status, NewsStatus.OK)
        self.assertEqual(len(report.items), 3)
        self.assertEqual(len({i.url for i in report.items}), 3)
        self.assertEqual([i.timestamp.hour for i in report.items], [11, 11, 10])

    def test_refresh_only_selected_source_and_category(self):
        service = self.service()
        self.assertEqual(service.get_news(category=NewsCategory.BIST).status, NewsStatus.NO_SOURCES)
        self.provider.get_news.assert_not_called()
        self.assertEqual(service.get_news(source_id="fed", category=NewsCategory.WORLD).status, NewsStatus.OK)
        self.provider.get_news.assert_called_once_with("fed")

    def test_disabled_and_unconfigured_source_are_explicit(self):
        self.assertEqual(self.service(()).get_news().status, NewsStatus.DISABLED)
        self.assertEqual(self.service(("fed",)).get_news(source_id="ecb").status, NewsStatus.NO_SOURCES)
        self.provider.get_news.assert_not_called()

    def test_invalid_parameters_rejected_before_fetch(self):
        service = self.service()
        for kwargs in ({"source_id": "mynet"}, {"limit": 0}, {"limit": 101}, {"limit": True}, {"category": "world"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                service.get_news(**kwargs)
        self.provider.get_news.assert_not_called()

    def test_fresh_cache_then_refresh_on_expiry(self):
        service = self.service(("fed",))
        service.get_news()
        self.now = 9
        service.get_news()
        self.assertEqual(self.provider.get_news.call_count, 1)
        self.now = 10
        service.get_news()
        self.assertEqual(self.provider.get_news.call_count, 2)

    def test_partial_outage_preserves_other_source_and_cools_down(self):
        def fetch(source):
            if source == "fed":
                raise NewsProviderError("secret-value")
            return [item(source)]
        self.provider.get_news.side_effect = fetch
        service = self.service()
        with self.assertLogs("bist_radar.news.service", level="WARNING") as logs:
            result = service.get_news()
        self.assertNotIn("secret-value", str(logs.output))
        self.assertEqual(result.status, NewsStatus.PARTIAL)
        self.assertEqual([s.status for s in result.sources], [SourceStatus.UNAVAILABLE, SourceStatus.FRESH])
        self.assertEqual([i.source_id for i in result.items], ["ecb"])
        self.now = 2
        service.get_news()
        self.assertEqual(self.provider.get_news.call_count, 2)
        self.now = 3
        service.get_news()
        self.assertEqual(self.provider.get_news.call_count, 3)

    def test_stale_is_labeled_and_expires_and_recovery_replaces_it(self):
        service = self.service(("fed",))
        service.get_news()
        self.provider.get_news.side_effect = NewsProviderError("failure")
        self.now = 10
        stale = service.get_news()
        self.assertEqual(stale.status, NewsStatus.PARTIAL)
        self.assertEqual(stale.sources[0].status, SourceStatus.STALE)
        self.assertEqual(len(stale.items), 1)
        self.now = 30
        expired = service.get_news()
        self.assertEqual(expired.status, NewsStatus.UNAVAILABLE)
        self.assertEqual(expired.items, ())
        self.provider.get_news.side_effect = lambda s: [item(s, "new")]
        self.now = 33
        recovered = service.get_news()
        self.assertEqual(recovered.status, NewsStatus.OK)
        self.assertTrue(recovered.items[0].url.endswith("/new"))

    def test_empty_success_is_not_outage(self):
        self.provider.get_news.side_effect = None
        self.provider.get_news.return_value = []
        result = self.service(("fed",)).get_news()
        self.assertEqual(result.status, NewsStatus.OK)
        self.assertEqual(result.items, ())

    def test_untrusted_provider_metadata_fails_source(self):
        self.provider.get_news.side_effect = lambda _: [item("ecb")]
        self.assertEqual(self.service(("fed",)).get_news().status, NewsStatus.UNAVAILABLE)

    def test_unexpected_errors_propagate(self):
        self.provider.get_news.side_effect = ValueError("programming bug")
        with self.assertRaises(ValueError):
            self.service(("fed",)).get_news()

    def test_sources_fetch_in_parallel(self):
        barrier = Barrier(2)
        def fetch(source):
            barrier.wait(timeout=3)
            return [item(source)]
        self.provider.get_news.side_effect = fetch
        self.assertEqual(self.service().get_news().status, NewsStatus.OK)

    def test_concurrent_requests_coalesce_refresh(self):
        service = self.service(("fed",))
        with ThreadPoolExecutor(max_workers=4) as pool:
            reports = list(pool.map(lambda _: service.get_news(), range(4)))
        self.assertTrue(all(r.status == NewsStatus.OK for r in reports))
        self.provider.get_news.assert_called_once_with("fed")

    def test_invalid_cache_policy_or_unapproved_registry_fails(self):
        for kwargs in ({"ttl": 0}, {"max_age": 1}, {"retry_delay": float("nan")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                NewsService(self.provider, ["fed"], **kwargs)
        with self.assertRaises(ValueError):
            NewsService(self.provider, ["mynet"])

    def test_alternative_provider_cannot_bypass_ecb_article_policy(self):
        source = get_source("ecb")
        self.provider.get_news.side_effect = lambda _: [
            NewsItem("Interview", source.name, datetime(2026, 12, 30, tzinfo=UTC),
                     "https://www.ecb.europa.eu/press/inter/date/2026/html/ecb.in1.en.html",
                     source.category, "ecb")
        ]
        report = self.service(("ecb",)).get_news()
        self.assertEqual(report.status, NewsStatus.UNAVAILABLE)
        self.assertEqual(report.items, ())

    def test_bls_employment_failure_does_not_hide_cpi(self):
        source = get_source("bls_cpi")
        cpi = NewsItem("CPI update", source.name, datetime(2026, 12, 30, tzinfo=UTC),
                       "https://www.bls.gov/news.release/archives/cpi_12102026.htm",
                       source.category, "bls_cpi")
        def fetch(source_id):
            if source_id == "bls_employment":
                raise NewsProviderError("unavailable")
            return [cpi]
        self.provider.get_news.side_effect = fetch
        report = self.service(("bls_cpi", "bls_employment")).get_news()
        self.assertEqual(report.status, NewsStatus.PARTIAL)
        self.assertEqual(report.items, (cpi,))
        self.assertEqual([snapshot.status for snapshot in report.sources],
                         [SourceStatus.FRESH, SourceStatus.UNAVAILABLE])
