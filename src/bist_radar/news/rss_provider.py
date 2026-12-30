"""Read bounded RSS/Atom metadata from fixed, approved HTTPS endpoints."""

import logging
import ssl
from collections.abc import Callable
from http.client import HTTPException
from time import monotonic
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
from xml.etree import ElementTree as ET

from bist_radar.news.models import NewsItem
from bist_radar.news.provider import NewsProviderError
from bist_radar.news.source_registry import get_source
from bist_radar.news.validator import is_article_in_scope, parse_publication_time, validate_article_url, validate_title

logger = logging.getLogger(__name__)
MAX_FEED_BYTES = 1024 * 1024
MAX_ITEMS = 100
TIMEOUT_SECONDS = 8
ATOM = "{http://www.w3.org/2005/Atom}"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _download(url: str) -> bytes:
    # Caller supplies a fixed registry URL, never a user or article URL.
    # Reject redirects and avoid implicit environment-proxy credentials.
    opener = build_opener(ProxyHandler({}), _NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    request = Request(url, headers={
        "User-Agent": "BistRadarAI/0.1 (financial news links)",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*;q=0.1",
        "Accept-Encoding": "identity",
    })
    deadline = monotonic() + TIMEOUT_SECONDS
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        if response.status != 200 or response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise NewsProviderError("Unexpected news feed response.")
        chunks = bytearray()
        while True:
            if monotonic() > deadline:
                raise NewsProviderError("News feed deadline exceeded.")
            chunk = response.read1(min(65536, MAX_FEED_BYTES + 1 - len(chunks)))
            if monotonic() > deadline:
                raise NewsProviderError("News feed deadline exceeded.")
            if not chunk:
                break
            chunks.extend(chunk)
            if len(chunks) > MAX_FEED_BYTES:
                raise NewsProviderError("News feed is too large.")
        return bytes(chunks)


def _parse_xml(payload: bytes) -> ET.Element:
    if not isinstance(payload, bytes) or len(payload) > MAX_FEED_BYTES:
        raise NewsProviderError("Invalid news feed size.")
    try:
        # Parsing decoded UTF-8 prevents alternate encodings from concealing DTDs.
        text = payload.decode("utf-8-sig")
        if "\x00" in text or "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
            raise NewsProviderError("DTD and entity declarations are forbidden.")
        return ET.fromstring(text)
    except (UnicodeError, ET.ParseError) as exc:
        raise NewsProviderError("Invalid news feed XML.") from exc


def _text(node: ET.Element, path: str) -> str:
    child = node.find(path)
    if child is None or len(child):
        return ""
    return child.text or ""


def _atom_url(node: ET.Element) -> str:
    for link in node.findall(ATOM + "link"):
        if link.get("rel", "alternate") == "alternate":
            return link.get("href", "")
    return ""


class RssNewsProvider:
    """Fetch RSS/Atom, keeping only validated titles, dates and original URLs."""

    def __init__(self, downloader: Callable[[str], bytes] | None = None) -> None:
        self._download = _download if downloader is None else downloader

    def get_news(self, source_id: str) -> list[NewsItem]:
        source = get_source(source_id)
        try:
            root = _parse_xml(self._download(source.feed_url))
            if root.tag == "rss" and root.find("channel") is not None:
                records = root.findall("channel/item")
                atom = False
            elif root.tag == ATOM + "feed":
                records = root.findall(ATOM + "entry")
                atom = True
            else:
                raise NewsProviderError("Unsupported news feed format.")
        except (OSError, URLError, HTTPException, NewsProviderError) as exc:
            reason = exc.reason if isinstance(exc, URLError) else exc
            if isinstance(reason, ssl.SSLCertVerificationError):
                logger.warning("News feed failed: source=%s type=SSLCertVerificationError", source.source_id)
            else:
                logger.warning("News feed failed: source=%s type=%s", source.source_id, type(exc).__name__)
            raise NewsProviderError("News source temporarily unavailable.") from exc

        items = []
        seen = set()
        rejected = 0
        excluded = 0
        for record in records[:MAX_ITEMS]:
            try:
                date_kind = "published"
                if atom:
                    title = _text(record, ATOM + "title")
                    url = _atom_url(record)
                    date = _text(record, ATOM + "published")
                    if not date:
                        date = _text(record, ATOM + "updated")
                        date_kind = "updated"
                else:
                    title = _text(record, "title")
                    url = _text(record, "link")
                    date = _text(record, "pubDate") or _text(record, "{http://purl.org/dc/elements/1.1/}date")
                url = validate_article_url(url, source.article_hosts)
                if not is_article_in_scope(url, source.article_path_pattern):
                    excluded += 1
                    continue
                item = NewsItem(
                    title=validate_title(title),
                    source=source.name,
                    timestamp=parse_publication_time(date),
                    date_kind=date_kind,
                    url=url,
                    category=source.category,
                    source_id=source.source_id,
                )
            except (ValueError, TypeError, OverflowError):
                rejected += 1
                continue
            if item.url not in seen:
                items.append(item)
                seen.add(item.url)
        if rejected:
            logger.warning("Invalid news entries skipped: source=%s count=%d", source.source_id, rejected)
        if excluded:
            logger.info("Out-of-scope news entries skipped: source=%s count=%d", source.source_id, excluded)
        if rejected and not items:
            raise NewsProviderError("News feed contained no valid entries.")
        return sorted(items, key=lambda item: item.timestamp, reverse=True)
