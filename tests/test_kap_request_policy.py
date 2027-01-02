import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import requests

from bist_radar.kap.request_policy import KapRequestPolicy, MIN_INTERVAL, COOLDOWN


def response(status=200, retry_after=None):
    result = requests.Response()
    result.status_code = status
    result._content = b"test"
    if retry_after is not None:
        result.headers["Retry-After"] = retry_after
    return result


class KapPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.policy = KapRequestPolicy(clock=lambda: self.now, sleeper=self.advance)

    def advance(self, seconds):
        self.now += seconds

    def test_cache_avoids_repeated_requests_and_expires(self):
        send = Mock(return_value=response())
        self.policy.request("a", 60, send)
        self.policy.request("a", 60, send)
        send.assert_called_once()
        self.advance(61)
        self.policy.request("a", 60, send)
        self.assertEqual(send.call_count, 2)

    def test_distinct_requests_are_spaced(self):
        self.policy.request("a", 60, lambda: response())
        self.policy.request("b", 60, lambda: response())
        self.assertEqual(self.now, 100 + MIN_INTERVAL)

    def test_rate_limit_blocks_both_request_types_and_honors_retry_after(self):
        cached = Mock(return_value=response())
        self.policy.request(("GET", "cached"), 1800, cached)
        limited = Mock(return_value=response(429, "1200"))
        with self.assertRaises(RuntimeError):
            self.policy.request(("POST", "limited"), 60, limited)
        self.policy.request(("GET", "cached"), 1800, cached)
        cached.assert_called_once()
        send = Mock(return_value=response())
        self.advance(COOLDOWN)
        with self.assertRaises(RuntimeError):
            self.policy.request(("GET", "new"), 60, send)
        send.assert_not_called()
        self.advance(601)
        self.policy.request(("GET", "new"), 60, send)
        send.assert_called_once()

    def test_transport_failure_is_not_retried(self):
        send = Mock(side_effect=requests.Timeout("secret"))
        with self.assertRaises(RuntimeError):
            self.policy.request("a", 60, send)
        with self.assertRaises(RuntimeError):
            self.policy.request("b", 60, send)
        send.assert_called_once()

    def test_concurrent_identical_requests_share_one_fetch(self):
        send = Mock(return_value=response())
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.policy.request("same", 60, send), range(8)))
        send.assert_called_once()
        self.assertTrue(all(item.status_code == 200 for item in results))

    def test_non_success_not_cached(self):
        send = Mock(side_effect=[response(404), response()])
        with self.assertRaises(RuntimeError):
            self.policy.request("a", 60, send)
        self.policy.request("a", 60, send)
        self.assertEqual(send.call_count, 2)


class KapDiskCacheTests(unittest.TestCase):
    def test_recent_chunk_expires_on_disk_and_in_memory(self):
        import os
        import tempfile
        from datetime import datetime
        from time import time
        from zoneinfo import ZoneInfo
        from bist_radar.kap.public_provider import PublicKapProvider, DISCLOSURE_TTL

        now = datetime.now(ZoneInfo("Europe/Istanbul")).replace(tzinfo=None)
        with tempfile.TemporaryDirectory() as directory:
            provider = PublicKapProvider(cache_dir=directory)
            provider._fetch_raw_disclosures_for_range = Mock(side_effect=[[{"a": 1}], [{"a": 2}]])
            self.assertEqual(provider._get_chunk(now, now), [{"a": 1}])
            self.assertEqual(provider._get_chunk(now, now), [{"a": 1}])
            provider._fetch_raw_disclosures_for_range.assert_called_once()
            key = (now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d"))
            past = time() - DISCLOSURE_TTL - 1
            provider._cache_expires[key] = past
            os.utime(provider._build_cache_path(now, now), (past, past))
            self.assertEqual(provider._get_chunk(now, now), [{"a": 2}])
            self.assertEqual(provider._fetch_raw_disclosures_for_range.call_count, 2)

    def test_public_disclosures_and_financial_get_share_backoff(self):
        from datetime import datetime
        import tempfile
        from unittest.mock import patch
        from bist_radar.kap.public_provider import PublicKapProvider
        from bist_radar.kap.request_policy import KapCachedSession

        policy = KapRequestPolicy()
        with tempfile.TemporaryDirectory() as directory, \
                patch("bist_radar.kap.public_provider.kap_request_policy", policy), \
                patch("bist_radar.kap.request_policy.kap_request_policy", policy), \
                patch("bist_radar.kap.public_provider.requests.post", return_value=response(429)) as post, \
                patch.object(requests.Session, "get", return_value=response()) as get:
            provider = PublicKapProvider(cache_dir=directory)
            with self.assertRaises(RuntimeError):
                provider._fetch_raw_disclosures_for_range(datetime(2026, 1, 1), datetime(2026, 1, 1))
            with self.assertRaises(RuntimeError):
                KapCachedSession().get("https://www.kap.org.tr/tr/bist-sirketler")
            post.assert_called_once()
            get.assert_not_called()


class FundamentalSnapshotCacheTests(unittest.TestCase):
    def test_fresh_snapshot_reused_across_providers_and_lazily_initialized(self):
        from bist_radar.fundamentals.lazy_provider import FundamentalSnapshotCache, LazyFundamentalProvider, SNAPSHOT_TTL
        now = [100.0]
        cache = FundamentalSnapshotCache(clock=lambda: now[0])
        provider = Mock()
        provider.get_snapshot.return_value = {"revenue": 100}
        factory = Mock(return_value=provider)
        first = LazyFundamentalProvider(factory, cache=cache)
        second = LazyFundamentalProvider(factory, cache=cache)
        factory.assert_not_called()
        initial = first.get_snapshot("AKSEN")
        initial["revenue"] = 999
        self.assertEqual(second.get_snapshot("aksen"), {"revenue": 100})
        factory.assert_called_once()
        provider.get_snapshot.assert_called_once_with(symbol="AKSEN")
        now[0] += SNAPSHOT_TTL + 1
        second.get_snapshot("AKSEN")
        self.assertEqual(provider.get_snapshot.call_count, 2)

    def test_failure_does_not_create_snapshot(self):
        from bist_radar.fundamentals.lazy_provider import FundamentalSnapshotCache
        cache = FundamentalSnapshotCache()
        with self.assertRaises(RuntimeError):
            cache.get("AKSEN", Mock(side_effect=RuntimeError("unavailable")))
        self.assertEqual(cache.get("AKSEN", lambda: {"revenue": 100}), {"revenue": 100})
