"""Exercise the CLI, actual Postgres, warehouse, and served HTTP reports."""

import csv
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4
from zipfile import ZipFile

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from src.demo_labour import DemoLabourHandler
from src.operational import OperationalSource, connection
from src.pipeline import Pipeline
from src.product import ProductHandler


@contextmanager
def environment(settings):
    """Temporarily configure real dependency endpoints."""
    previous = {key: os.environ.get(key) for key in settings}
    os.environ.update(settings)
    try:
        yield os.environ
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@contextmanager
def http_server(handler):
    """Run a real HTTP server on an ephemeral localhost port."""
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join(timeout=5)


def request(base, route, payload=None):
    """Call the product API over HTTP and decode its JSON response."""
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    with urlopen(
        Request(base + route, data=data, headers=headers), timeout=5
    ) as response:
        return json.load(response)


class TestFairToy(unittest.TestCase):
    """Run independent batches against the actual supplied data."""

    @classmethod
    def setUpClass(cls):
        """Create and seed a dedicated Postgres database for these tests."""
        with connection() as configured:
            config = conninfo_to_dict(configured.info.dsn)
        original = os.environ.get(
            "APP_DATABASE_URL", "postgresql://fairtoy:fairtoy@localhost:55432/fairtoy"
        )
        # info.dsn omits passwords, so preserve the configured password separately.
        config.update(conninfo_to_dict(original))
        database = "fairtoy_test_" + uuid4().hex
        admin = psycopg.connect(
            make_conninfo("", **{**config, "dbname": "postgres"}), autocommit=True
        )
        cls.addClassCleanup(admin.close)
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        cls.addClassCleanup(
            admin.execute, sql.SQL("DROP DATABASE {}").format(sql.Identifier(database))
        )
        cls.dsn = make_conninfo("", **{**config, "dbname": database})
        with environment({"APP_DATABASE_URL": cls.dsn}):
            OperationalSource().seed(Path("assignment/toy_data.zip"))

    def setUp(self):
        """Give each test an isolated cache, warehouse, and inspection directory."""
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.warehouse = root / "warehouse.sqlite"
        self.drops = root / "drops"
        self.drops.mkdir()
        labour = self.enterContext(http_server(DemoLabourHandler))
        self.api = self.enterContext(http_server(ProductHandler))
        self.env = self.enterContext(
            environment(
                {
                    "APP_DATABASE_URL": self.dsn,
                    "WAREHOUSE_PATH": str(self.warehouse),
                    "LABOUR_API_URL": labour,
                    "INSPECTION_DIR": str(self.drops),
                    "DEMO_LABOUR_RATE_LIMIT": "0",
                    "LABOUR_REFRESH_LIMIT": "250",
                },
            )
        )

    def test_rerun_matches_independent_source_reconciliation(self):
        """Reconcile the direct and full-portfolio scenarios and same-day replay."""
        first = self._run_cli()
        before = self._query("SELECT * FROM supplier_risk ORDER BY supplier_id")
        second = self._run_cli()
        self.assertEqual(first["snapshot_date"], second["snapshot_date"])
        self.assertEqual(
            before, self._query("SELECT * FROM supplier_risk ORDER BY supplier_id")
        )
        self.assertEqual(self._query("SELECT COUNT(*) FROM batch"), [(1,)])
        self.assertEqual(self._query("SELECT COUNT(*) FROM toy_risk"), [(305,)])
        self.assertEqual(self._query("SELECT COUNT(*) FROM supplier_risk"), [(50,)])
        self.assertEqual(first["factory_count"], 232)
        self.assertEqual(first["missing_address_count"], 6)
        self._assert_exposure()

    def _assert_exposure(self):
        supplier = "SUP-001"
        with ZipFile("assignment/toy_data.zip") as archive:
            parts, bom, toys = (
                list(csv.DictReader(io.TextIOWrapper(archive.open(f"{name}.csv"))))
                for name in ("parts", "bill_of_materials", "toys")
            )
        part_ids = {row["part_id"] for row in parts if row["supplier_id"] == supplier}
        self.assertTrue(
            any(
                total > 1 for total in Counter(row["part_id"] for row in parts).values()
            )
        )
        toy_ids = {row["toy_id"] for row in bom if row["part_id"] in part_ids}
        direct = [row for row in toys if row["toy_id"] in toy_ids]
        finishers = {row["finisher_id"] for row in direct}

        def retail_value(rows):
            from decimal import Decimal

            return sum(
                int(Decimal(row["retail_price_usd"]) * 100) * int(row["units_per_year"])
                for row in rows
            )

        self.assertEqual(
            self._query(
                "SELECT exposed_toys, annual_units_exposed, annual_retail_value_cents, "
                "exposed_finishers, finisher_hold_value_cents FROM supplier_risk WHERE supplier_id = ?",
                (supplier,),
            ),
            [
                (
                    len(direct),
                    sum(int(row["units_per_year"]) for row in direct),
                    retail_value(direct),
                    len(finishers),
                    retail_value(
                        row for row in toys if row["finisher_id"] in finishers
                    ),
                )
            ],
        )

    def test_inspection_delivery_and_quarantine(self):
        """Replay a file, accept a clean late row, and quarantine invalid/conflicting rows."""
        recent = self._day(-2)
        original = f"X1,FAC-0001,{recent}, Confirmed \n"
        self._drop("01.csv", original)
        self._drop("renamed.csv", original)
        first = Pipeline().run()
        self.assertEqual(first["inspection_file_count"], 1)
        self._drop(
            "02-late.csv",
            f"X2,FAC-0001,{self._day(-10)},clear\n"
            f"X1,FAC-0001,{recent},clear\nX3,BAD,{recent},clear\n"
            f"X4,FAC-0002,{self._day(1)},confirmed\n",
        )
        second = Pipeline().run()
        self.assertEqual(second["inspection_reject_count"], 3)
        self.assertEqual(self._query("SELECT COUNT(*) FROM inspection"), [(2,)])
        self.assertEqual(
            self._query(
                "SELECT inspection_id, score FROM factory_risk "
                "WHERE factory_id = 'FAC-0001'"
            ),
            [("X1", 100)],
        )

    def test_rate_limit_retains_last_good_evidence(self):
        """Rate-limit a due refresh while leaving eligible cached evidence available."""
        Pipeline().run()
        yesterday = self._day(-31)
        with closing(sqlite3.connect(self.warehouse)) as db, db:
            db.execute("UPDATE labour_cache SET checked_on = ?", (yesterday,))
        usable_before = self._query("SELECT COUNT(labour_score) FROM factory_risk")
        self.env["DEMO_LABOUR_RATE_LIMIT"] = "1"
        result = Pipeline().run()
        self.assertEqual(result["labour_unavailable_count"], 1)
        self.assertEqual(
            self._query("SELECT COUNT(labour_score) FROM factory_risk"), usable_before
        )

    def test_stale_evidence_is_unknown(self):
        """Keep expired evidence visible for lineage while excluding it from scoring."""
        Pipeline().run()
        with closing(sqlite3.connect(self.warehouse)) as db, db:
            address = db.execute(
                "SELECT address FROM labour_cache WHERE status = 'matched' ORDER BY address LIMIT 1"
            ).fetchone()[0]
            db.execute(
                "UPDATE labour_cache SET refreshed_on = ? WHERE address = ?",
                (self._day(-451), address),
            )
        Pipeline().run()
        self.assertTrue(
            self._query(
                "SELECT factory_id FROM factory_risk WHERE labour_refreshed_on = ? AND score IS NULL",
                (self._day(-451),),
            )
        )

    def test_cold_outage_fails_quality_gate(self):
        """Leave the warehouse unpublished if a cold start has zero usable evidence."""
        self.env["DEMO_LABOUR_RATE_LIMIT"] = "1"
        completed = subprocess.run(
            [sys.executable, "-m", "src.main", "pipeline"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("no usable factory evidence", completed.stderr)
        self.assertEqual(self._query("SELECT COUNT(*) FROM batch"), [(0,)])

    def test_failed_output_check_keeps_last_snapshot(self):
        """Preserve the previous publication if a replacement fails after writing marts."""
        first = Pipeline().run()
        with closing(sqlite3.connect(self.warehouse)) as db, db:
            db.execute(
                "UPDATE labour_cache SET refreshed_on = ? WHERE refreshed_on IS NOT NULL",
                (self._day(-500),),
            )
        with self.assertRaisesRegex(ValueError, "no usable factory evidence"):
            Pipeline().run()
        self.assertEqual(request(self.api, "/api/reports")["batch"], first)
        self.assertGreater(self._query("SELECT COUNT(*) FROM toy_risk")[0][0], 0)

    def test_product_flag_round_trip(self):
        """Publish a live flag through Postgres, refresh the report, and remove it."""
        self.assertIsNone(request(self.api, "/api/reports")["batch"])
        Pipeline().run()
        supplier = "SUP-001"
        self.addCleanup(self._clear_flag, supplier)
        request(self.api, "/api/flags", {"supplier_id": supplier, "flagged": True})
        prior = self._supplier(supplier)
        self.assertEqual(prior["flagged"], 0)
        Pipeline().run()
        report = request(self.api, f"/api/reports?supplier={supplier}")
        updated = self._supplier(supplier)
        self.assertEqual((updated["flagged"], updated["score"]), (1, 100))
        self.assertTrue(report["toys"])
        self.assertTrue(all(toy["flagged_suppliers"] == 1 for toy in report["toys"]))
        self.assertTrue(all(toy["elevated_suppliers"] >= 1 for toy in report["toys"]))
        rank = [
            (
                toy["score"],
                toy["flagged_suppliers"],
                toy["elevated_suppliers"] / toy["supplier_count"],
                toy["annual_retail_value_cents"],
            )
            for toy in report["toys"]
        ]
        self.assertEqual(rank, sorted(rank, reverse=True))
        request(self.api, "/api/flags", {"supplier_id": supplier, "flagged": False})
        Pipeline().run()
        self.assertEqual(self._supplier(supplier)["flagged"], 0)

    def test_two_snapshots_preserve_as_observed_history(self):
        """Publish on two dates and keep a late inspection out of the older snapshot."""
        self._drop("01.csv", f"OLDER,FAC-0001,{self._day(-5)},suspected\n")
        # Use the actual batch with a clock two days back. The CLI has no backdate option.
        earlier = datetime.now(UTC) - timedelta(days=2)
        older = Pipeline(clock=lambda: earlier).run()["snapshot_date"]
        self._drop("02.csv", f"LATE,FAC-0001,{self._day(-3)},confirmed\n")
        today = Pipeline().run()["snapshot_date"]
        report = request(self.api, f"/api/reports?date={older}&supplier=SUP-001")
        self.assertEqual(report["dates"], [today, older])
        self.assertEqual(report["batch"]["snapshot_date"], older)
        self.assertEqual(
            [row["snapshot_date"] for row in report["supplier_history"]], [today, older]
        )
        self.assertEqual(
            self._query(
                "SELECT inspection_id FROM factory_risk WHERE factory_id = 'FAC-0001' ORDER BY snapshot_date"
            ),
            [("OLDER",), ("LATE",)],
        )

    def test_invalid_api_requests_surface_errors(self):
        """Return useful status codes for malformed input and absent entities."""
        for route, payload, expected in [
            ("/api/reports?date=invalid", None, 400),
            ("/api/reports?date=2001-01-01", None, 404),
            ("/api/flags", {"supplier_id": "SUP-001", "flagged": "true"}, 400),
            ("/api/flags", {"supplier_id": "UNKNOWN", "flagged": True}, 404),
        ]:
            with (
                self.subTest(route=route, expected=expected),
                self.assertRaises(HTTPError) as response,
            ):
                request(self.api, route, payload)
            self.assertEqual(response.exception.code, expected)
            response.exception.close()

    def _run_cli(self):
        result = subprocess.run(
            [sys.executable, "-m", "src.main", "pipeline"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def _query(self, query, parameters=()):
        with closing(sqlite3.connect(self.warehouse)) as db:
            return db.execute(query, parameters).fetchall()

    def _supplier(self, supplier):
        return next(
            x
            for x in request(self.api, "/api/reports")["suppliers"]
            if x["supplier_id"] == supplier
        )

    def _clear_flag(self, supplier):
        with psycopg.connect(self.dsn) as db:
            db.execute("DELETE FROM supplier_flags WHERE supplier_id = %s", (supplier,))

    def _drop(self, name, rows):
        (self.drops / name).write_text(
            "inspection_id,factory_id,inspected_on,outcome\n" + rows
        )

    @staticmethod
    def _day(offset):
        return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()
