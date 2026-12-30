"""Read-only news routes; opted-in sources only, no fetch at import or startup."""

import logging
import os
from datetime import datetime
from functools import lru_cache
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from bist_radar.news.cache import SourceStatus
from bist_radar.news.models import NewsCategory
from bist_radar.news.rss_provider import RssNewsProvider
from bist_radar.news.service import NewsService, NewsStatus
from bist_radar.news.source_registry import SOURCES, get_source

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/news", tags=["news"])
_service_lock = Lock()


class NewsItemResponse(BaseModel):
    title: str
    source: str
    source_id: str
    timestamp: datetime
    date_kind: str
    url: str
    category: NewsCategory
    attribution: str


class SourceStatusResponse(BaseModel):
    source_id: str
    status: SourceStatus


class NewsResponse(BaseModel):
    status: NewsStatus
    items: list[NewsItemResponse]
    sources: list[SourceStatusResponse]


class NewsSourceResponse(BaseModel):
    source_id: str
    name: str
    category: NewsCategory
    terms_url: str
    attribution: str
    enabled: bool


@lru_cache(maxsize=1)
def _configured_news_service() -> NewsService:
    """Create a process-local service with an explicit source allowlist."""
    configured = tuple(s.strip() for s in os.getenv("BIST_RADAR_NEWS_SOURCES", "").split(",") if s.strip())
    try:
        return NewsService(RssNewsProvider(), configured)
    except ValueError as exc:
        logger.error("Invalid news source configuration.")
        raise HTTPException(status_code=503, detail="News configuration unavailable.") from exc


def get_news_service() -> NewsService:
    # lru_cache alone can execute twice on simultaneous first requests.
    with _service_lock:
        return _configured_news_service()


@router.get("/sources", response_model=list[NewsSourceResponse])
def news_sources(service: NewsService = Depends(get_news_service)):
    return [NewsSourceResponse(source_id=s.source_id, name=s.name, category=s.category, terms_url=s.terms_url, attribution=s.attribution, enabled=s.source_id in service.source_ids) for s in SOURCES.values()]


@router.get("", response_model=NewsResponse, responses={503: {"model": NewsResponse, "description": "News disabled or all selected sources unavailable"}})
def news(
    response: Response,
    category: NewsCategory | None = None,
    source: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=100),
    service: NewsService = Depends(get_news_service),
):
    if source is not None and source not in SOURCES:
        raise HTTPException(status_code=422, detail="Unknown news source.")
    report = service.get_news(category=category, source_id=source, limit=limit)
    response.headers["Cache-Control"] = "no-store"
    if report.status in {NewsStatus.DISABLED, NewsStatus.UNAVAILABLE}:
        response.status_code = 503
    return NewsResponse(
        status=report.status,
        items=[NewsItemResponse(title=item.title, source=item.source, source_id=item.source_id, timestamp=item.timestamp, date_kind=item.date_kind, url=item.url, category=item.category, attribution=get_source(item.source_id).attribution) for item in report.items],
        sources=[SourceStatusResponse(source_id=s.source_id, status=s.status) for s in report.sources],
    )
