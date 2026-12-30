"""Contract for news providers, including future licensed APIs."""

from typing import Protocol

from bist_radar.news.models import NewsItem


class NewsProviderError(RuntimeError):
    """Expected transport or invalid feed failure."""


class NewsProvider(Protocol):
    def get_news(self, source_id: str) -> list[NewsItem]:
        """Retrieve metadata from an approved source."""
        ...
