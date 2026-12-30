"""Offline news metadata and RSS security regression tests."""

import logging
import ssl
import unittest
from datetime import UTC, datetime
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError, URLError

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
        self.assertEqual(set(SOURCES), {"fed", "ecb", "eurostat", "sec", "bls_cpi", "bls_employment"})
        with self.assertRaises(TypeError):
            SOURCES["other"] = SOURCES["fed"]
        download = Mock()
        provider = RssNewsProvider(download)
        for source in ("yahoo", "kap", "tcmb", "bls", "https://example.invalid/feed", ""):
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
        <entry><title>Update</title><link rel="self" href="https://example.invalid/"/><link href="https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.pr_a.en.html"/><updated>2026-12-30T13:00:00+03:00</updated></entry>
        <entry><title>Release</title><link href="https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.pr_b.en.html"/><published>2026-12-30T11:00:00Z</published><updated>2026-12-30T12:00:00Z</updated></entry></feed>'''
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
        context = build.call_args.args[2]._context
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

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

    def test_ecb_mixed_feed_keeps_only_press_releases(self):
        valid = "https://www.ecb.europa.eu//press/pr/date/2026/html/ecb.pr261221_1~3342f1c4a1.en.html"
        paths = (
            "/press/inter/date/2026/html/ecb.in261224~abc.en.html",
            "/press/key/date/2026/html/ecb.sp261224.en.html",
            "/press/pr/date/2026/html/../ecb.pr1.en.html",
            "/press/pr/date/2026/html/ecb.pr1.en.html?next=external",
            "/press/pr/date/2026/html/ecb.pr1%2fother.en.html",
        )
        entries = [rss_item("Official release", valid)]
        entries += [rss_item("excluded-secret", "https://www.ecb.europa.eu" + path) for path in paths]
        with self.assertLogs("bist_radar.news.rss_provider", level="INFO") as logs:
            result = RssNewsProvider(lambda _: rss(*entries)).get_news("ecb")
        self.assertEqual([item.url for item in result], [valid])
        self.assertIn("count=5", str(logs.output))
        self.assertNotIn("excluded-secret", str(logs.output))

    def test_ecb_only_out_of_scope_entries_is_empty_success(self):
        interview = rss_item(url="https://www.ecb.europa.eu/press/inter/date/2026/html/ecb.in1.en.html")
        self.assertEqual(RssNewsProvider(lambda _: rss(interview)).get_news("ecb"), [])

    def test_bls_feeds_keep_only_individual_matching_releases(self):
        for source_id, prefix, other in (
            ("bls_cpi", "cpi", "empsit"),
            ("bls_employment", "empsit", "cpi"),
        ):
            with self.subTest(source_id=source_id):
                base = "https://www.bls.gov/news.release/archives/"
                correct = base + prefix + "_12102026.htm"
                download = Mock(return_value=rss(
                    rss_item(url=correct),
                    rss_item(url=base + other + "_12102026.htm"),
                    rss_item(url="https://www.bls.gov/bls/"),
                ))
                result = RssNewsProvider(download).get_news(source_id)
                self.assertEqual([item.url for item in result], [correct])
                self.assertEqual(result[0].source, "BLS")
                download.assert_called_once_with("https://www.bls.gov/feed/" + prefix + ".rss")

    def test_certificate_failure_is_logged_without_raw_details(self):
        error = URLError(ssl.SSLCertVerificationError(1, "unlabelled-secret"))
        download = Mock(side_effect=error)
        with self.assertLogs("bist_radar.news.rss_provider", level="WARNING") as logs:
            with self.assertRaises(NewsProviderError):
                RssNewsProvider(download).get_news("eurostat")
        self.assertIn("source=eurostat type=SSLCertVerificationError", str(logs.output))
        self.assertNotIn("unlabelled-secret", str(logs.output))
        download.assert_called_once()
