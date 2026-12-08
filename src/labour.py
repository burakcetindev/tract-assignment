"""Look up area-level labour evidence with a bounded refresh budget."""

import json
import logging
import os
import time
from datetime import date
from http.client import HTTPException
from sqlite3 import Connection
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

LOG = logging.getLogger(__name__)


class LabourSource:
    """Populate and reuse an address-keyed lookup cache."""

    def load(self, db: Connection, day: str) -> bool:
        """Refresh eligible addresses and retain prior evidence on transient errors.

        Args:
            db: Active warehouse write transaction containing factory staging rows.
            day: ISO observation date for this run.
        Returns:
            Whether a regional provider was configured for this run.
        Raises:
            ValueError: The configured refresh budget is invalid.
            sqlite3.Error: A cache write failed.
        """
        db.execute(
            "CREATE TEMP TABLE factory_address AS "
            "SELECT factory_id, lower(trim(address_line) || ', ' || trim(city) || ', ' || "
            "trim(country)) AS address FROM factories "
            "WHERE trim(address_line) != '' AND trim(city) != '' AND trim(country) != ''"
        )
        base_url = os.getenv("LABOUR_API_URL", "").strip()
        if not base_url:
            LOG.info("No regional labour provider configured")
            return False
        limit = int(os.getenv("LABOUR_REFRESH_LIMIT", "250"))
        if limit < 1:
            raise ValueError("LABOUR_REFRESH_LIMIT must be positive")
        failed = 0
        for (address,) in self._due(db, day, limit):
            status, data = self._request(base_url, address, day)
            self._store(db, address, day, status, data)
            failed = failed + 1 if status in {"unavailable", "rate_limited"} else 0
            if status == "rate_limited" or failed >= 3:
                LOG.warning(
                    "Labour refresh paused after rate limiting or repeated failures"
                )
                break
        return True

    def _due(self, db: Connection, day: str, limit: int) -> list[tuple]:
        return db.execute(
            """
            SELECT a.address
            FROM (SELECT DISTINCT address FROM factory_address) AS a
            LEFT JOIN labour_cache AS l ON l.address = a.address
            WHERE l.checked_on IS NULL OR l.checked_on <= date(?, CASE l.status
                WHEN 'matched' THEN '-30 days' WHEN 'unmatched' THEN '-7 days' ELSE '-1 day' END)
            ORDER BY l.checked_on NULLS FIRST, a.address
            LIMIT ?
            """,
            (day, limit),
        ).fetchall()

    def _request(
        self, base_url: str, address: str, day: str
    ) -> tuple[str, dict | None]:
        request = f"{base_url.rstrip('/')}/lookup?{urlencode({'address': address})}"
        for attempt in range(2):
            delay = 0.2
            try:
                with urlopen(request, timeout=2) as response:
                    return "matched", self._validate(json.load(response), day)
            except HTTPError as error:
                with error:
                    if error.code == 404:
                        return "unmatched", None
                    if error.code == 429:
                        retry_after = error.headers.get("Retry-After", "")
                        if (
                            attempt
                            or not retry_after.isascii()
                            or not retry_after.isdecimal()
                        ):
                            return "rate_limited", None
                        if len(retry_after) > 3 or int(retry_after) > 2:
                            return "rate_limited", None
                        delay = max(delay, int(retry_after))
                    elif error.code not in {500, 502, 503, 504}:
                        return "unavailable", None
            except (
                URLError,
                HTTPException,
                TimeoutError,
                ValueError,
                TypeError,
                KeyError,
            ) as error:
                LOG.debug("Labour response failed validation or transport: %s", error)
            if not attempt:
                time.sleep(delay)
        return "unavailable", None

    def _validate(self, data: dict, day: str) -> dict:
        prevalence = data["children_per_1000"]
        if type(prevalence) not in (int, float) or not 0 <= prevalence <= 1000:
            raise ValueError("prevalence must be a number in [0, 1000]")
        refreshed = date.fromisoformat(data["refreshed_on"]).isoformat()
        if refreshed > day or data["geometry"]["type"] not in {
            "Polygon",
            "MultiPolygon",
        }:
            raise ValueError("future refresh date or unsupported geometry")
        return {**data, "refreshed_on": refreshed}

    def _store(
        self, db: Connection, address: str, day: str, status: str, data: dict | None
    ) -> None:
        if status == "unmatched":
            db.execute(
                """INSERT INTO labour_cache (address, checked_on, status) VALUES (?, ?, 'unmatched')
                ON CONFLICT(address) DO UPDATE SET checked_on=excluded.checked_on, status='unmatched',
                    refreshed_on=NULL, prevalence=NULL, payload=NULL
                """,
                (address, day),
            )
            return
        if status != "matched":
            db.execute(
                """INSERT INTO labour_cache (address, checked_on, status) VALUES (?, ?, ?)
                ON CONFLICT(address) DO UPDATE SET checked_on=excluded.checked_on, status=excluded.status
                """,
                (address, day, "unavailable" if status == "rate_limited" else status),
            )
            return
        db.execute(
            """INSERT INTO labour_cache VALUES (?, ?, 'matched', ?, ?, ?)
            ON CONFLICT(address) DO UPDATE SET checked_on=excluded.checked_on, status=excluded.status,
                refreshed_on=excluded.refreshed_on, prevalence=excluded.prevalence, payload=excluded.payload
            WHERE labour_cache.refreshed_on IS NULL OR excluded.refreshed_on >= labour_cache.refreshed_on
            """,
            (
                address,
                day,
                data["refreshed_on"],
                data["children_per_1000"],
                json.dumps(data),
            ),
        )
        # An older provider version is ignored, but the request still counts against its cadence.
        db.execute(
            "UPDATE labour_cache SET checked_on = ? WHERE address = ?", (day, address)
        )
