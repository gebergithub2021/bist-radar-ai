"""Read-only news router tests, isolated from the existing market dependencies."""

import os
import unittest
from datetime import UTC, datetime
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bist_radar.api.news import _configured_news_service, get_news_service, router
from bist_radar.news.models import NewsItem
from bist_radar.news.provider import NewsProviderError
from bist_radar.news.service import NewsService
from bist_radar.news.source_registry import get_source


class TestNewsApi(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        self.client = TestClient(self.app)
        self.provider = Mock()
        source = get_source("fed")
        self.provider.get_news.return_value = [NewsItem("Policy update", source.name, datetime(2026, 12, 30, tzinfo=UTC), "https://www.federalreserve.gov/a", source.category, "fed")]
        self.service = NewsService(self.provider, ["fed"])
        self.app.dependency_overrides[get_news_service] = lambda: self.service
        _configured_news_service.cache_clear()
        self.addCleanup(_configured_news_service.cache_clear)
        self.addCleanup(self.client.close)

    def test_metadata_only_and_attribution(self):
        response = self.client.get("/news?category=world&source=fed&limit=5")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["sources"], [{"source_id": "fed", "status": "fresh"}])
        self.assertEqual(set(data["items"][0]), {"title", "source", "source_id", "timestamp", "date_kind", "url", "category", "attribution"})
        self.assertEqual(data["items"][0]["attribution"], "Federal Reserve Board")

    def test_sources_requires_no_network(self):
        response = self.client.get("/news/sources")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([s["source_id"] for s in response.json() if s["enabled"]], ["fed"])
        self.provider.get_news.assert_not_called()

    def test_invalid_filters_are_rejected(self):
        for query in ("source=mynet", "source=https://example.invalid/", "category=unknown", "limit=0", "limit=101"):
            with self.subTest(query=query):
                self.assertEqual(self.client.get("/news?" + query).status_code, 422)
        self.provider.get_news.assert_not_called()

    def test_unconfigured_category_is_not_empty_success(self):
        response = self.client.get("/news?category=bist")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "no_sources")
        self.provider.get_news.assert_not_called()

    def test_disabled_returns_503(self):
        self.service = NewsService(self.provider, [])
        response = self.client.get("/news")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "disabled")
        self.provider.get_news.assert_not_called()

    def test_failed_source_returns_503_without_raw_error(self):
        self.provider.get_news.side_effect = NewsProviderError("private-provider-message")
        response = self.client.get("/news")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "unavailable")
        self.assertNotIn("private-provider-message", response.text)

    def test_default_config_opt_in_and_invalid_configuration(self):
        self.app.dependency_overrides.clear()
        with patch.dict(os.environ, {"BIST_RADAR_NEWS_SOURCES": ""}):
            self.assertEqual(self.client.get("/news").json()["status"], "disabled")
        _configured_news_service.cache_clear()
        with patch.dict(os.environ, {"BIST_RADAR_NEWS_SOURCES": "fed, ecb"}):
            self.assertEqual(get_news_service().source_ids, ("fed", "ecb"))
        _configured_news_service.cache_clear()
        with patch.dict(os.environ, {"BIST_RADAR_NEWS_SOURCES": "private-config-value"}):
            response = self.client.get("/news")
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private-config-value", response.text)

    def test_verified_feed_ids_can_be_configured_without_network(self):
        self.app.dependency_overrides.clear()
        with patch.dict(os.environ, {"BIST_RADAR_NEWS_SOURCES": "fed,ecb,sec,bls_cpi,bls_employment"}):
            with patch("bist_radar.api.news.RssNewsProvider.get_news") as fetch:
                response = self.client.get("/news/sources")
                self.assertEqual(response.status_code, 200)
                self.assertEqual({s["source_id"] for s in response.json() if s["enabled"]},
                                 {"fed", "ecb", "sec", "bls_cpi", "bls_employment"})
                fetch.assert_not_called()
