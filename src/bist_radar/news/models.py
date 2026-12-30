"""Provider-independent news metadata."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class NewsCategory(StrEnum):
    TURKEY = "turkey"
    BIST = "bist"
    WORLD = "world"


@dataclass(frozen=True, slots=True)
class NewsItem:
    """Plain-text headline and original publisher reference, not article content."""

    title: str
    source: str
    timestamp: datetime
    url: str
    category: NewsCategory
    source_id: str
    date_kind: str = "published"

    def __post_init__(self) -> None:
        if not isinstance(self.timestamp, datetime) or self.timestamp.utcoffset() is None:
            raise ValueError("News timestamp must be timezone-aware.")
        if self.date_kind not in {"published", "updated"}:
            raise ValueError("Invalid news timestamp kind.")
