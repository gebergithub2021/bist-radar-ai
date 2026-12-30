"""Aggregate approved news without depending on market or KAP services."""

import logging
import math
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum
from threading import Lock
from time import monotonic

from bist_radar.news.cache import CacheEntry, SourceSnapshot, SourceStatus
from bist_radar.news.models import NewsCategory, NewsItem
from bist_radar.news.provider import NewsProvider, NewsProviderError
from bist_radar.news.source_registry import get_source
from bist_radar.news.validator import is_article_in_scope, validate_article_url, validate_title

logger = logging.getLogger(__name__)
MAX_SOURCE_ITEMS = 100
MAX_RESULT_ITEMS = 100


class NewsStatus(StrEnum):
    OK = "ok"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    NO_SOURCES = "no_sources"
    DISABLED = "disabled"


@dataclass(frozen=True, slots=True)
class NewsReport:
    status: NewsStatus
    items: tuple[NewsItem, ...]
    sources: tuple[SourceSnapshot, ...]


class NewsService:
    """Coalesce refreshes, keep failures isolated, and expose stale status."""

    def __init__(
        self,
        provider: NewsProvider,
        source_ids: Iterable[str],
        *,
        ttl: float = 600,
        max_age: float = 3600,
        retry_delay: float = 60,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if not all(math.isfinite(v) and v > 0 for v in (ttl, max_age, retry_delay)) or max_age < ttl:
            raise ValueError("Invalid news cache policy.")
        self.source_ids = tuple(dict.fromkeys(source_ids))
        for source_id in self.source_ids:
            get_source(source_id)
        self._provider = provider
        self._ttl = ttl
        self._max_age = max_age
        self._retry_delay = retry_delay
        self._clock = clock
        self._cache = {source_id: CacheEntry() for source_id in self.source_ids}
        # One lock per service avoids duplicate refreshes and bounds worker pools.
        # It is never shared with scan or fundamental services.
        self._lock = Lock()

    def _fetch(self, source_id: str) -> tuple[NewsItem, ...]:
        source = get_source(source_id)
        items = self._provider.get_news(source_id)
        # Recheck the provider contract before caching (future adapters included).
        validated = []
        for item in items[:MAX_SOURCE_ITEMS]:
            if not isinstance(item, NewsItem) or item.source_id != source_id or item.source != source.name or item.category != source.category:
                raise NewsProviderError("Unexpected news source metadata.")
            try:
                if validate_title(item.title) != item.title or validate_article_url(item.url, source.article_hosts) != item.url:
                    raise ValueError("Noncanonical news metadata.")
                if not is_article_in_scope(item.url, source.article_path_pattern):
                    raise ValueError("News article outside source policy.")
            except ValueError as exc:
                raise NewsProviderError("Invalid news metadata.") from exc
            validated.append(item)
        return tuple(validated)

    def _refresh(self, selected: tuple[str, ...]) -> None:
        now = self._clock()
        for source_id in selected:
            entry = self._cache[source_id]
            if entry.success_at is not None and now - entry.success_at >= self._max_age:
                entry.items = ()
                entry.success_at = None
        due = [source_id for source_id in selected if self._cache[source_id].needs_refresh(now, ttl=self._ttl, retry_delay=self._retry_delay)]
        if not due:
            return
        # At most one pool active; one task per due approved source.
        with ThreadPoolExecutor(max_workers=min(5, len(due))) as executor:
            futures = {source_id: executor.submit(self._fetch, source_id) for source_id in due}
            for source_id, future in futures.items():
                entry = self._cache[source_id]
                try:
                    items = future.result()
                except NewsProviderError:
                    entry.failure_at = self._clock()
                    logger.warning("News source refresh failed: source=%s", source_id)
                else:
                    entry.items = items
                    entry.success_at = self._clock()
                    entry.failure_at = None

    def get_news(self, *, category: NewsCategory | None = None, source_id: str | None = None, limit: int = 50) -> NewsReport:
        if type(limit) is not int or not 1 <= limit <= MAX_RESULT_ITEMS:
            raise ValueError("Invalid news result limit.")
        if source_id is not None:
            get_source(source_id)
        if category is not None and not isinstance(category, NewsCategory):
            raise ValueError("Invalid news category.")
        if not self.source_ids:
            return NewsReport(NewsStatus.DISABLED, (), ())
        selected = tuple(s for s in self.source_ids if (source_id is None or s == source_id) and (category is None or get_source(s).category == category))
        if not selected:
            return NewsReport(NewsStatus.NO_SOURCES, (), ())
        with self._lock:
            self._refresh(selected)
            now = self._clock()
            snapshots = tuple(self._cache[s].snapshot(s, now, ttl=self._ttl, max_age=self._max_age) for s in selected)
        if all(s.status == SourceStatus.UNAVAILABLE for s in snapshots):
            status = NewsStatus.UNAVAILABLE
        elif any(s.status != SourceStatus.FRESH for s in snapshots):
            status = NewsStatus.PARTIAL
        else:
            status = NewsStatus.OK
        # Prefer fresh records; otherwise keep the latest copy for a duplicate URL.
        candidates = sorted(((s.status == SourceStatus.FRESH, item) for s in snapshots for item in s.items), key=lambda pair: (pair[0], pair[1].timestamp), reverse=True)
        unique = {}
        for _, item in candidates:
            unique.setdefault(item.url, item)
        items = tuple(sorted(unique.values(), key=lambda item: item.timestamp, reverse=True)[:limit])
        return NewsReport(status, items, snapshots)
