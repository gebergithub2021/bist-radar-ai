"""Public KAP website provider.

This provider uses KAP's public website endpoints.

It is intended for development and low-volume usage only.
"""

import json
import os
import tempfile
from time import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from bist_radar.kap.models import KapDisclosure
from bist_radar.kap.provider import KapProvider
from bist_radar.kap.request_policy import DISCLOSURE_TTL, kap_request_policy


KAP_PUBLIC_LIMIT = 2000
CACHE_CHUNK_DAYS = 7


class PublicKapProvider(KapProvider):
    """Read disclosures from KAP's public website."""

    def __init__(
        self,
        base_url: str = "https://www.kap.org.tr",
        timeout: float = 10.0,
        cache_dir: str = ".cache/kap",
    ) -> None:
        if not base_url.strip():
            raise ValueError(
                "base_url cannot be empty."
            )

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        self.cache_dir = Path(cache_dir)

        self.cache_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._cache: dict[
            tuple[str, str],
            list[dict],
        ] = {}
        self._cache_expires: dict[tuple[str, str], float] = {}

    def _fetch_raw_disclosures_for_range(
        self,
        start: datetime,
        end: datetime,
    ) -> list[dict]:
        """Fetch raw disclosures for one date range."""

        url = (
            f"{self.base_url}"
            "/tr/api/disclosure/members/byCriteria"
        )

        payload = {
            "fromDate": start.strftime(
                "%Y-%m-%d"
            ),
            "toDate": end.strftime(
                "%Y-%m-%d"
            ),
            "mkkMemberOidList": [],
            "subjectList": [],
        }

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Referer": (
                f"{self.base_url}"
                "/tr/bildirim-sorgu"
            ),
            "User-Agent": "BistRadarAI/0.1",
        }

        response = kap_request_policy.request(
            ("POST", url, payload["fromDate"], payload["toDate"]),
            DISCLOSURE_TTL,
            lambda: requests.post(
                url, json=payload, headers=headers,
                timeout=self.timeout, allow_redirects=False,
            ),
        )

        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError("Invalid KAP response.") from exc

        if not isinstance(data, list):
            raise RuntimeError(
                "Unexpected KAP response format."
            )

        return data

    def _fetch_with_adaptive_split(
        self,
        start: datetime,
        end: datetime,
    ) -> list[dict]:
        """Fetch range and split if KAP reaches its limit."""

        data = (
            self._fetch_raw_disclosures_for_range(
                start=start,
                end=end,
            )
        )

        if len(data) < KAP_PUBLIC_LIMIT:
            return data

        # A single day cannot be split further
        # using the public date-based endpoint.
        if start.date() >= end.date():
            return data

        total_days = (
            end.date() - start.date()
        ).days

        midpoint_date = (
            start.date()
            + timedelta(
                days=total_days // 2
            )
        )

        left_start = datetime.combine(
            start.date(),
            datetime.min.time(),
        )

        left_end = datetime.combine(
            midpoint_date,
            datetime.max.time(),
        )

        right_start = datetime.combine(
            midpoint_date
            + timedelta(days=1),
            datetime.min.time(),
        )

        right_end = datetime.combine(
            end.date(),
            datetime.max.time(),
        )

        left_data = (
            self._fetch_with_adaptive_split(
                start=left_start,
                end=left_end,
            )
        )

        right_data = (
            self._fetch_with_adaptive_split(
                start=right_start,
                end=right_end,
            )
        )

        return left_data + right_data

    def _build_cache_path(
        self,
        start: datetime,
        end: datetime,
    ) -> Path:
        """Build cache path for one chunk."""

        start_text = start.strftime(
            "%Y-%m-%d"
        )

        end_text = end.strftime(
            "%Y-%m-%d"
        )

        filename = (
            f"disclosures_"
            f"{start_text}_"
            f"{end_text}.json"
        )

        return self.cache_dir / filename

    @staticmethod
    def _chunk_ttl(end: datetime) -> float:
        # Recent chunks can receive new or corrected announcements.
        if end.date() >= datetime.now(ZoneInfo("Europe/Istanbul")).date() - timedelta(days=1):
            return DISCLOSURE_TTL
        return 86400.0

    def _load_disk_cache(
        self,
        start: datetime,
        end: datetime,
    ) -> list[dict] | None:
        """Load one chunk from disk cache."""

        cache_path = (
            self._build_cache_path(
                start=start,
                end=end,
            )
        )

        if not cache_path.exists():
            return None

        try:
            age = time() - cache_path.stat().st_mtime
            if not 0 <= age < self._chunk_ttl(end):
                return None
            content = (
                cache_path.read_text(
                    encoding="utf-8",
                )
            )

            data = json.loads(
                content
            )

        except (
            OSError,
            json.JSONDecodeError,
        ):
            return None

        if not isinstance(data, list):
            return None

        return data

    def _save_disk_cache(
        self,
        start: datetime,
        end: datetime,
        data: list[dict],
    ) -> None:
        """Save one chunk to disk cache."""

        cache_path = (
            self._build_cache_path(
                start=start,
                end=end,
            )
        )

        content = json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
        )

        # Atomic replacement avoids partially written JSON under concurrent scans.
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.cache_dir, delete=False,
            ) as file:
                temp_path = Path(file.name)
                file.write(content)
            os.replace(temp_path, cache_path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def _get_chunk(
        self,
        start: datetime,
        end: datetime,
    ) -> list[dict]:
        """Return one chunk using memory and disk cache."""

        cache_key = (
            start.strftime("%Y-%m-%d"),
            end.strftime("%Y-%m-%d"),
        )

        if (
            cache_key in self._cache
            and time() < self._cache_expires[cache_key]
        ):
            return self._cache[
                cache_key
            ]

        disk_data = (
            self._load_disk_cache(
                start=start,
                end=end,
            )
        )

        if disk_data is not None:
            self._cache[
                cache_key
            ] = disk_data

            try:
                self._cache_expires[cache_key] = (
                    self._build_cache_path(start, end).stat().st_mtime
                    + self._chunk_ttl(end)
                )
            except OSError:
                self._cache_expires[cache_key] = time()
            return disk_data

        data = (
            self._fetch_with_adaptive_split(
                start=start,
                end=end,
            )
        )

        self._cache[
            cache_key
        ] = data

        self._cache_expires[cache_key] = time() + self._chunk_ttl(end)

        self._save_disk_cache(
            start=start,
            end=end,
            data=data,
        )

        return data

    def _fetch_raw_disclosures(
        self,
        start: datetime,
        end: datetime,
    ) -> list[dict]:
        """Fetch disclosures using 7-day cached chunks."""

        all_disclosures: list[dict] = []

        current_date = start.date()
        final_date = end.date()

        while current_date <= final_date:
            chunk_end_date = min(
                current_date
                + timedelta(
                    days=CACHE_CHUNK_DAYS - 1
                ),
                final_date,
            )

            chunk_start = datetime.combine(
                current_date,
                datetime.min.time(),
            )

            chunk_end = datetime.combine(
                chunk_end_date,
                datetime.max.time(),
            )

            chunk = self._get_chunk(
                start=chunk_start,
                end=chunk_end,
            )

            all_disclosures.extend(
                chunk
            )

            current_date = (
                chunk_end_date
                + timedelta(days=1)
            )

        return all_disclosures

    def get_disclosures(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
    ) -> list[KapDisclosure]:
        """Return disclosures for the requested stock."""

        raw_disclosures = (
            self._fetch_raw_disclosures(
                start=start,
                end=end,
            )
        )

        symbol = symbol.upper()

        results: list[
            KapDisclosure
        ] = []

        for item in raw_disclosures:
            stock_codes = item.get(
                "stockCodes"
            )

            if not stock_codes:
                continue

            codes = {
                code.strip().upper()
                for code
                in stock_codes.split(",")
                if code.strip()
            }

            if symbol not in codes:
                continue

            publish_date = item.get(
                "publishDate"
            )

            disclosure_index = (
                item.get(
                    "disclosureIndex"
                )
            )

            if (
                not publish_date
                or disclosure_index is None
            ):
                continue

            try:
                published_at = (
                    datetime.strptime(
                        publish_date,
                        "%d.%m.%Y %H:%M:%S",
                    )
                )

            except ValueError:
                continue

            disclosure_id = str(
                disclosure_index
            )

            url = (
                f"{self.base_url}"
                f"/tr/Bildirim/"
                f"{disclosure_id}"
            )

            disclosure = (
                KapDisclosure(
                    disclosure_id=disclosure_id,
                    symbol=symbol,
                    published_at=published_at,
                    title=self._repair_text(
                        item.get("subject")
                        or ""
                    ),
                    summary=self._repair_text(
                        item.get("summary")
                        or ""
                    ),
                    url=(
                        f"{self.base_url}/tr/Bildirim/"
                        f"{item['disclosureIndex']}"
                    ),
                )
            )

            results.append(
                disclosure
            )

        return results

    def _repair_text(self, value: str) -> str:
        """Repair common UTF-8 mojibake in public KAP text."""

        if not value:
            return value

        try:
            return value.encode("latin1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value
