"""Serve published reports and the demo application's supplier flag action."""

import json
import logging
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

import psycopg

from src.operational import connection
from src.reports import PublishedReports

LOG = logging.getLogger(__name__)


class ProductHandler(BaseHTTPRequestHandler):
    """Expose the report read path and demo flag writes over HTTP."""

    def do_GET(self) -> None:
        """Serve the health check, published reports, or a live flag."""
        route = urlsplit(self.path)
        query = parse_qs(route.query)
        params = {name: values[0] for name, values in query.items()}
        try:
            if route.path == "/health":
                result = {"status": "ready"}
            elif route.path == "/api/reports":
                result = PublishedReports().snapshot(params)
            elif route.path == "/api/scenario":
                result = PublishedReports().scenario(params)
            elif route.path == "/api/history":
                result = PublishedReports().history(
                    params.get("finisher"), params.get("toy")
                )
            elif route.path == "/api/flags" and params.get("supplier"):
                supplier = params["supplier"]
                result = {"supplier_id": supplier, "flagged": self._flag(supplier)}
            else:
                self._send(
                    HTTPStatus.NOT_FOUND, {"error": "Unknown route or missing supplier"}
                )
                return
            self._send(HTTPStatus.OK, result)
        except ValueError as error:
            self._send(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except LookupError as error:
            self._send(HTTPStatus.NOT_FOUND, {"error": str(error)})
        except (sqlite3.Error, psycopg.Error):
            LOG.exception("Product read failed")
            self._send(
                HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Data source unavailable"}
            )

    def _flag(self, supplier: str) -> bool:
        with connection() as db:
            flag = db.execute(
                """SELECT EXISTS (
                    SELECT 1 FROM supplier_flags AS flag WHERE flag.supplier_id = supplier.supplier_id
                ) FROM suppliers AS supplier WHERE supplier.supplier_id = %s""",
                (supplier,),
            ).fetchone()
        if flag is None:
            raise LookupError("Unknown supplier")
        return flag[0]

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

    def _send(self, status: HTTPStatus, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
