"""Offline news metadata and RSS security regression tests."""

import logging
import unittest
from datetime import UTC, datetime
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError

from bist_radar.news.models import NewsCategory, NewsItem
from bist_radar.news.provider import NewsProviderError
from bist_radar.news.rss_provider import MAX_FEED_BYTES, RssNewsProvider, _download
from bist_radar.news.source_registry import SOURCES, get_source
from bist_radar.news.validator import validate_article_url


def rss_item(title="Policy update", url="https://www.federalreserve.gov/a", date="Wed, 30 Dec 2026 10:00:00 GMT"):
    return f"<item><title>{title}</title><link>{url}</link><pubDate>{date}</pubDate><description>Not retained</description><enclosure url='https://example.invalid/photo.jpg'/></item>"


def rss(*entries):
    return ("<rss version='2.0'><channel>" + "".join(entries) + "</channel></rss>").encode()


class TestNewsRss(unittest.TestCase):
    def test_registry_is_immutable_and_unapproved_sources_are_rejected(self):
        self.assertEqual(set(SOURCES), {"fed", "ecb", "eurostat", "sec", "bls"})
        with self.assertRaises(TypeError):
            SOURCES["other"] = SOURCES["fed"]
        download = Mock()
        provider = RssNewsProvider(download)
        for source in ("yahoo", "kap", "tcmb", "https://example.invalid/feed", ""):
            with self.subTest(source=source), self.assertRaises(ValueError):
                provider.get_news(source)
        download.assert_not_called()

    def test_metadata_only_and_fixed_url(self):
        download = Mock(return_value=rss(rss_item("  Policy   &amp;   economy  ")))
        result = RssNewsProvider(download).get_news("fed")[0]
        self.assertEqual(result.title, "Policy & economy")
        self.assertEqual(result.source, "Federal Reserve")
        self.assertEqual(result.timestamp, datetime(2026, 12, 30, 10, tzinfo=UTC))
        self.assertEqual(result.date_kind, "published")
        self.assertEqual(result.category, NewsCategory.WORLD)
        self.assertFalse(hasattr(result, "description"))
        self.assertFalse(hasattr(result, "image_url"))
        download.assert_called_once_with(get_source("fed").feed_url)

    def test_atom_publication_and_update_are_distinguished(self):
        payload = b'''<feed xmlns="http://www.w3.org/2005/Atom">
        <entry><title>Update</title><link rel="self" href="https://example.invalid/"/><link href="https://www.ecb.europa.eu/a"/><updated>2026-12-30T13:00:00+03:00</updated></entry>
        <entry><title>Release</title><link href="https://www.ecb.europa.eu/b"/><published>2026-12-30T11:00:00Z</published><updated>2026-12-30T12:00:00Z</updated></entry></feed>'''
        results = RssNewsProvider(lambda _: payload).get_news("ecb")
        self.assertEqual([item.date_kind for item in results], ["published", "updated"])
        self.assertEqual(results[1].timestamp.hour, 10)

    def test_invalid_entry_skipped_and_not_logged(self):
        provider = RssNewsProvider(lambda _: rss(rss_item(), rss_item("secret-value", "https://evil.invalid/a")))
        with self.assertLogs("bist_radar.news.rss_provider", logging.WARNING) as captured:
            results = provider.get_news("fed")
        self.assertEqual(len(results), 1)
        self.assertIn("count=1", captured.output[0])
        self.assertNotIn("secret-value", str(captured.output))
        self.assertNotIn("evil.invalid", str(captured.output))

    def test_url_rejects_unsafe_or_foreign_destinations(self):
        hosts = get_source("fed").article_hosts
        for url in ("javascript:alert(1)", "http://www.federalreserve.gov/a", "https://www.federalreserve.gov.evil.invalid/a", "https://www.federalreserve.gov@evil.invalid/a", "https://user@www.federalreserve.gov/a", "https://www.federalreserve.gov:444/a", "https://www.federalreserve.gov\\@evil.invalid/a", "https://www.federalreserve.gov/a\n", "//www.federalreserve.gov/a", "https://127.0.0.1/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_article_url(url, hosts)
        self.assertEqual(validate_article_url("https://www.federalreserve.gov/a#x", hosts), "https://www.federalreserve.gov/a")

    def test_dtd_entities_invalid_xml_and_oversized_feeds_fail_closed(self):
        payloads = (b'<!DOCTYPE rss [<!ENTITY ext SYSTEM "file:///example">]><rss><channel/></rss>', b'<rss>', b'<html/>', b'\xff', b'x' * (MAX_FEED_BYTES + 1), '<!DOCTYPE rss><rss><channel/></rss>'.encode('utf-16'))
        for payload in payloads:
            with self.subTest(size=len(payload)), self.assertRaises(NewsProviderError):
                RssNewsProvider(lambda _: payload).get_news("fed")

    def test_missing_or_unzoned_dates_are_not_invented(self):
        for date in ("", "invalid", "2026-12-30", "Wed, 30 Dec 2026 10:00:00 -0000"):
            with self.subTest(date=date), self.assertRaises(NewsProviderError):
                RssNewsProvider(lambda _: rss(rss_item(date=date))).get_news("fed")

    def test_duplicates_and_order(self):
        entries = (rss_item(url="https://www.federalreserve.gov/a#old"), rss_item(url="https://www.federalreserve.gov/a"), rss_item(url="https://www.federalreserve.gov/b", date="Wed, 30 Dec 2026 11:00:00 GMT"))
        results = RssNewsProvider(lambda _: rss(*entries)).get_news("fed")
        self.assertEqual([item.url.rsplit('/', 1)[1] for item in results], ["b", "a"])

    def test_empty_feed_is_not_a_failure(self):
        self.assertEqual(RssNewsProvider(lambda _: rss()).get_news("fed"), [])

    def test_expected_network_error_does_not_leak_raw_message(self):
        with self.assertLogs("bist_radar.news.rss_provider", logging.WARNING) as logs:
            with self.assertRaises(NewsProviderError) as exc:
                RssNewsProvider(Mock(side_effect=TimeoutError("unlabelled-secret"))).get_news("fed")
        self.assertNotIn("unlabelled-secret", str(exc.exception))
        self.assertNotIn("unlabelled-secret", str(logs.output))

    def test_programming_errors_are_not_silently_swallowed(self):
        with self.assertRaises(ValueError):
            RssNewsProvider(Mock(side_effect=ValueError("bug"))).get_news("fed")

    def test_transport_disallows_redirects(self):
        opener = Mock()
        opener.open.side_effect = HTTPError("https://www.federalreserve.gov/feed", 302, "redirect", {}, None)
        with patch("bist_radar.news.rss_provider.build_opener", return_value=opener) as build:
            with self.assertRaises(HTTPError):
                _download(get_source("fed").feed_url)
        redirect_handler = build.call_args.args[1]
        self.assertIsNone(redirect_handler.redirect_request(None, None, 302, "", {}, "https://evil.invalid"))
        self.assertEqual(opener.open.call_count, 1)

    def test_transport_caps_response_even_without_content_length(self):
        response = Mock(status=200, headers={})
        response.read1.side_effect = [b'x' * 65536] * 16 + [b'x']
        opener = Mock()
        opener.open.return_value = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        with patch("bist_radar.news.rss_provider.build_opener", return_value=opener):
            with self.assertRaises(NewsProviderError):
                _download(get_source("fed").feed_url)

    def test_model_rejects_naive_time(self):
        with self.assertRaises(ValueError):
            NewsItem("Headline", "FED", datetime(2026, 12, 30), "https://www.federalreserve.gov/a", NewsCategory.WORLD, "fed")
