"""Serve published reports and the demo application's supplier flag action."""

import json
import logging
import sqlite3
from contextlib import closing
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

import psycopg

from src.operational import connection
from src.pipeline import warehouse_path

LOG = logging.getLogger(__name__)
SUPPLIER_REPORT = """
    SELECT supplier_id, supplier_name, score, flagged, factory_count, scored_factories,
           exposed_toys, annual_units_exposed, annual_retail_value_cents,
           exposed_finishers, finisher_hold_value_cents
    FROM supplier_risk WHERE snapshot_date = ?
    ORDER BY score DESC NULLS LAST, annual_retail_value_cents DESC, supplier_id
"""
SUPPLIER_HISTORY = """
    SELECT snapshot_date, score, flagged, factory_count, scored_factories,
           annual_retail_value_cents, finisher_hold_value_cents
    FROM supplier_risk WHERE supplier_id = ?
    ORDER BY snapshot_date DESC LIMIT 30
"""
TOY_REPORT = """
    SELECT t.finisher_id, t.toy_id, t.toy_name, t.score, t.supplier_count, t.unknown_suppliers,
           t.flagged_suppliers, t.elevated_suppliers, t.annual_units, t.annual_retail_value_cents
    FROM toy_risk AS t
    WHERE t.snapshot_date = ?
      AND (? IS NULL OR EXISTS (
        SELECT 1 FROM toy_supplier AS s
        WHERE s.snapshot_date = t.snapshot_date AND s.finisher_id = t.finisher_id
          AND s.toy_id = t.toy_id AND s.supplier_id = ?
      ))
    ORDER BY t.score DESC NULLS LAST, t.flagged_suppliers DESC,
             1.0 * t.elevated_suppliers / NULLIF(t.supplier_count, 0) DESC,
             t.annual_retail_value_cents DESC, t.finisher_id, t.toy_id
    LIMIT 25
"""


class ProductHandler(BaseHTTPRequestHandler):
    """Expose the report read path and demo flag writes over HTTP."""

    def do_GET(self) -> None:
        """Serve the health check or a selected published snapshot."""
        route = urlsplit(self.path)
        if route.path == "/health":
            self._send(HTTPStatus.OK, {"status": "ready"})
            return
        if route.path != "/api/reports":
            self._send(HTTPStatus.NOT_FOUND, {"error": "Unknown route"})
            return
        query = parse_qs(route.query)
        day = query.get("date", [None])[0]
        supplier = query.get("supplier", [None])[0]
        try:
            day = date.fromisoformat(day).isoformat() if day else None
            self._send(HTTPStatus.OK, self._reports(day, supplier))
        except ValueError:
            self._send(HTTPStatus.BAD_REQUEST, {"error": "Invalid snapshot date"})
        except LookupError:
            self._send(
                HTTPStatus.NOT_FOUND, {"error": "Snapshot has not been published"}
            )
        except sqlite3.Error:
            LOG.exception("Warehouse report read failed")
            self._send(
                HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Warehouse unavailable"}
            )

    def do_POST(self) -> None:
        """Set or clear a global demo supplier flag from a small JSON body."""
        if self.path != "/api/flags":
            self._send(HTTPStatus.NOT_FOUND, {"error": "Unknown route"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2048:
                raise ValueError("Invalid body length")
            body = json.loads(self.rfile.read(size))
            supplier, flagged = body["supplier_id"], body["flagged"]
            if not isinstance(supplier, str) or type(flagged) is not bool:
                raise ValueError("Invalid flag")
            self._set_flag(supplier, flagged)
        except (ValueError, KeyError, TypeError):
            self._send(
                HTTPStatus.BAD_REQUEST,
                {"error": "Expected a supplier ID and a boolean flag"},
            )
        except LookupError:
            self._send(HTTPStatus.NOT_FOUND, {"error": "Unknown supplier"})
        except psycopg.Error:
            LOG.exception("Operational flag write failed")
            self._send(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": "Operational database unavailable"},
            )
        else:
            self._send(HTTPStatus.OK, {"supplier_id": supplier, "flagged": flagged})

    def _set_flag(self, supplier: str, flagged: bool) -> None:
        with connection() as db:
            if not db.execute(
                "SELECT 1 FROM suppliers WHERE supplier_id = %s", (supplier,)
            ).fetchone():
                raise LookupError(supplier)
            if flagged:
                db.execute(
                    "INSERT INTO supplier_flags (supplier_id) VALUES (%s) ON CONFLICT DO NOTHING",
                    (supplier,),
                )
            else:
                db.execute(
                    "DELETE FROM supplier_flags WHERE supplier_id = %s", (supplier,)
                )

    def _reports(self, day: str | None, supplier: str | None) -> dict:
        if not warehouse_path().exists():
            if day:
                raise LookupError(day)
            return self._empty_reports()
        uri = warehouse_path().absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            dates = [
                row[0]
                for row in db.execute("SELECT snapshot_date FROM batch ORDER BY 1 DESC")
            ]
            if day and day not in dates:
                raise LookupError(day)
            if not dates:
                return self._empty_reports()
            selected = day or dates[0]
            batch = db.execute(
                """SELECT snapshot_date, published_at, factory_count, missing_address_count,
                    labour_unavailable_count, labour_unmatched_count, inspection_file_count,
                    inspection_reject_count, latest_inspection_date
                FROM batch WHERE snapshot_date = ?""",
                (selected,),
            ).fetchone()
            return {
                "dates": dates,
                "batch": dict(batch),
                "suppliers": [
                    dict(row) for row in db.execute(SUPPLIER_REPORT, (selected,))
                ],
                "toys": [
                    dict(row)
                    for row in db.execute(TOY_REPORT, (selected, supplier, supplier))
                ],
                "supplier_history": [
                    dict(row) for row in db.execute(SUPPLIER_HISTORY, (supplier,))
                ],
            }

    def _empty_reports(self) -> dict:
        return {
            "dates": [],
            "batch": None,
            "suppliers": [],
            "toys": [],
            "supplier_history": [],
        }

    def _send(self, status: HTTPStatus, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
