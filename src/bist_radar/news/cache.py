"""Bounded in-memory metadata cache for approved news sources."""

from dataclasses import dataclass
from enum import StrEnum

from bist_radar.news.models import NewsItem


class SourceStatus(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class SourceSnapshot:
    source_id: str
    status: SourceStatus
    items: tuple[NewsItem, ...] = ()


@dataclass(slots=True)
class CacheEntry:
    """Only one bounded snapshot per configured source; monotonic times."""

    items: tuple[NewsItem, ...] = ()
    success_at: float | None = None
    failure_at: float | None = None

    def snapshot(self, source_id: str, now: float, *, ttl: float, max_age: float) -> SourceSnapshot:
        if self.success_at is not None:
            age = now - self.success_at
            if self.failure_at is None and age < ttl:
                return SourceSnapshot(source_id, SourceStatus.FRESH, self.items)
            if age < max_age:
                return SourceSnapshot(source_id, SourceStatus.STALE, self.items)
        return SourceSnapshot(source_id, SourceStatus.UNAVAILABLE)

    def needs_refresh(self, now: float, *, ttl: float, retry_delay: float) -> bool:
        if self.failure_at is not None:
            return now - self.failure_at >= retry_delay
        return self.success_at is None or now - self.success_at >= ttl
