"""Validate untrusted feed values before exposing them as metadata."""

import re
import unicodedata
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit


def validate_article_url(value: str, hosts: frozenset[str]) -> str:
    if not value or len(value) > 2048 or not value.isascii():
        raise ValueError("Invalid news URL.")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value) or "\\" in value:
        raise ValueError("Invalid news URL.")
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or parts.hostname not in hosts
        or parts.username is not None
        or parts.password is not None
        or parts.port not in (None, 443)
    ):
        raise ValueError("News URL is outside the approved publisher.")
    return parts._replace(fragment="").geturl()


def is_article_in_scope(url: str, path_pattern: str | None) -> bool:
    """Match only the registered article path; URL must already be validated."""
    if path_pattern is None:
        return True
    parts = urlsplit(url)
    # Restricted sources have specific direct links, not redirect/query endpoints.
    return not parts.query and re.fullmatch(path_pattern, parts.path) is not None


def validate_title(value: str) -> str:
    if any(unicodedata.category(c) in {"Cc", "Cf"} and c not in "\t\r\n" for c in value):
        raise ValueError("Invalid news headline.")
    title = " ".join(value.split())
    if not title or len(title) > 500 or "<" in title or ">" in title:
        raise ValueError("Invalid news headline.")
    return title


def parse_publication_time(value: str) -> datetime:
    try:
        publication = datetime.fromisoformat(value.strip())
    except ValueError:
        publication = parsedate_to_datetime(value.strip())
    if publication is None or publication.utcoffset() is None:
        raise ValueError("News publication time must include a timezone.")
    return publication.astimezone(UTC)
