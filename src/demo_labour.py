"""Deterministic HTTP fixture standing in for the unavailable starter service."""

import hashlib
import json
import os
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit


class DemoLabourHandler(BaseHTTPRequestHandler):
    """Serve matched, unmatched, and optionally rate-limited lookup responses."""

    def do_GET(self) -> None:
        """Look up a normalized address and return synthetic annual evidence."""
        route = urlsplit(self.path)
        if route.path == "/health":
            self._send(200, {"status": "ready"})
            return
        address = parse_qs(route.query).get("address", [""])[0]
        if route.path != "/lookup" or not address:
            self._send(404, {"error": "Unknown route or missing address"})
            return
        if os.getenv("DEMO_LABOUR_RATE_LIMIT") == "1":
            self._send(429, {"error": "Rate limit reached"}, retry_after="60")
            return
        seed = int(hashlib.sha256(address.encode()).hexdigest()[:8], 16)
        if seed % 13 == 0:
            self._send(404, {"error": "Address not matched"})
            return
        today = datetime.now(UTC).date()
        refreshed = date(today.year, 1, 1) + timedelta(days=seed % 365)
        if refreshed > today:
            refreshed = date(today.year - 1, 1, 1) + timedelta(days=seed % 365)
        self._send(
            200,
            {
                "children_per_1000": (seed % 81) * 10,
                "refreshed_on": refreshed.isoformat(),
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]],
                },
            },
        )

    def log_message(self, format: str, *args: object) -> None:
        """Suppress per-lookup output from the synthetic service.

        Args:
            format: Standard HTTP handler log format.
            *args: Values for the format string.
        """

    def _send(self, status: int, body: dict, retry_after: str | None = None) -> None:
        encoded = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        if retry_after:
            self.send_header("Retry-After", retry_after)
        self.end_headers()
        self.wfile.write(encoded)
