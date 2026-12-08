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

from src.operational import OperationalSource, connection
from src.pipeline import Pipeline
from src.product import ProductHandler
from tests.labour_fixture import DemoLabourHandler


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
            f"X1,fac-0001,{recent},confirmed\n"
            f"X1,FAC-0001,{recent},clear\nX3,BAD,{recent},clear\n"
            f"X4,FAC-0002,{self._day(1)},confirmed\n",
        )
        (self.drops / "03-invalid.csv").write_text("wrong,headers\nvalue,value\n")
        second = Pipeline().run()
        self.assertEqual(second["inspection_reject_count"], 4)
        self.assertTrue(
            self._query("SELECT reason FROM inspection_reject WHERE source_line = 0")
        )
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

    def test_supplied_catalog_publishes_without_external_evidence(self):
        """Keep scores unknown while publishing catalog exposure without fixtures."""
        self.env["LABOUR_API_URL"] = ""
        result = Pipeline().run()
        self.assertEqual(result["labour_configured"], 0)
        self.assertEqual(result["labour_unavailable_count"], 0)
        self.assertEqual(result["inspection_file_count"], 0)
        self.assertEqual(self._query("SELECT COUNT(*) FROM labour_cache"), [(0,)])
        report = request(self.api, "/api/reports")
        self.assertEqual(report["summary"]["toys"], 305)
        self.assertEqual(report["summary"]["scored_factories"], 0)
        self.assertTrue(
            all(supplier["score"] is None for supplier in report["suppliers"])
        )
        self.assertTrue(request(self.api, "/api/scenario?suppliers=SUP-001")["toys"])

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
        live = request(self.api, f"/api/flags?supplier={supplier}")
        self.assertIs(live["flagged"], True)
        prior = self._supplier(supplier)
        self.assertEqual(prior["flagged"], 0)
        Pipeline().run()
        report = request(self.api, f"/api/reports?supplier={supplier}")
        updated = self._supplier(supplier)
        self.assertEqual((updated["flagged"], updated["score"]), (1, 100))
        self.assertTrue(report["toys"])
        self.assertEqual(report["summary"]["flagged_toys"], updated["exposed_toys"])
        self.assertEqual(report["summary"]["flagged_suppliers"], 1)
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
        self.assertIs(
            request(self.api, f"/api/flags?supplier={supplier}")["flagged"], False
        )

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
        history = request(self.api, "/api/history?finisher=FIN-004&toy=TOY-0092")
        self.assertEqual(
            [row["snapshot_date"] for row in history["portfolio"]], [today, older]
        )
        self.assertEqual(
            [(row["snapshot_date"], row["finisher_id"]) for row in history["toy"]],
            [(today, "FIN-004"), (older, "FIN-004")],
        )
        self.assertEqual(history["portfolio"][0]["toys"], 305)
        self.assertEqual(
            [row["snapshot_date"] for row in report["supplier_history"]], [today, older]
        )
        self.assertEqual(
            self._query(
                "SELECT inspection_id FROM factory_risk WHERE factory_id = 'FAC-0001' ORDER BY snapshot_date"
            ),
            [("OLDER",), ("LATE",)],
        )

    def test_multi_supplier_scenario_counts_distinct_exposure(self):
        """Reconcile a combined scenario to distinct supply links without mutating flags."""
        Pipeline().run()
        day = self._day(0)
        first = request(self.api, "/api/scenario?suppliers=SUP-001")
        single = self._supplier("SUP-001")
        self.assertEqual(
            sum(row["direct_toys"] for row in first["finishers"]),
            single["exposed_toys"],
        )
        self.assertEqual(
            sum(row["order_hold_value_cents"] for row in first["finishers"]),
            single["finisher_hold_value_cents"],
        )
        combined = request(
            self.api, f"/api/scenario?date={day}&suppliers=SUP-002,SUP-001,SUP-001"
        )
        self.assertEqual(combined["supplier_ids"], ["SUP-001", "SUP-002"])
        counts = Counter(
            self._query(
                "SELECT finisher_id, toy_id FROM toy_supplier WHERE supplier_id IN ('SUP-001', 'SUP-002')"
            )
        )
        self.assertEqual(
            sum(row["direct_toys"] for row in combined["finishers"]), len(counts)
        )
        self.assertEqual(
            sum(row["shared_toys"] for row in combined["finishers"]),
            sum(n > 1 for n in counts.values()),
        )
        self.assertLess(len(counts), sum(counts.values()))
        focus = combined["finishers"][0]["finisher_id"]
        drilled = request(
            self.api, f"/api/scenario?suppliers=SUP-001,SUP-002&finisher={focus}"
        )
        self.assertEqual(drilled["finishers"], combined["finishers"])
        self.assertTrue(drilled["toys"])
        self.assertTrue(all(toy["finisher_id"] == focus for toy in drilled["toys"]))
        self.assertTrue(
            all(
                toy["selected_links"] == counts[(focus, toy["toy_id"])]
                for toy in drilled["toys"]
            )
        )
        self.assertIs(
            request(self.api, "/api/flags?supplier=SUP-002")["flagged"], False
        )

    def test_factory_evidence_uses_the_selected_publication(self):
        """Show the inspection chosen at publication and retain past evidence after a late visit."""
        earlier = datetime.now(UTC) - timedelta(days=2)
        old = Pipeline(clock=lambda: earlier).run()["snapshot_date"]
        self._drop("inspection.csv", f"EVIDENCE,FAC-0001,{self._day(-3)},confirmed\n")
        Pipeline().run()
        current = request(self.api, "/api/reports?supplier=SUP-001")
        past = request(self.api, f"/api/reports?date={old}&supplier=SUP-001")
        latest = next(
            row
            for row in current["factory_evidence"]
            if row["factory_id"] == "FAC-0001"
        )
        prior = next(
            row for row in past["factory_evidence"] if row["factory_id"] == "FAC-0001"
        )
        self.assertEqual(
            (latest["score"], latest["inspection_id"], latest["outcome"]),
            (100, "EVIDENCE", "confirmed"),
        )
        self.assertIsNone(prior["inspection_id"])
        self.assertNotEqual(prior["score"], 100)
        self.assertEqual(
            len(current["factory_evidence"]), self._supplier("SUP-001")["factory_count"]
        )

    def test_paginated_toy_search_preserves_composite_identity(self):
        """Find each toy variant once, including toy IDs shared by finishers."""
        self.assertEqual(request(self.api, "/api/history")["portfolio"], [])
        Pipeline().run()
        first = request(self.api, "/api/reports")
        second = request(self.api, "/api/reports?page=2")

        def identity(toy):
            return toy["finisher_id"], toy["toy_id"]

        self.assertEqual(first["toy_total"], 305)
        self.assertTrue(
            {identity(toy) for toy in first["toys"]}.isdisjoint(
                {identity(toy) for toy in second["toys"]}
            )
        )
        results = request(self.api, "/api/reports?q=TOY-0092&page=100")
        self.assertEqual((results["toy_total"], results["toy_page"]), (2, 1))
        self.assertEqual(
            {identity(toy) for toy in results["toys"]},
            {("FIN-001", "TOY-0092"), ("FIN-004", "TOY-0092")},
        )
        supplier = request(self.api, "/api/reports?supplier=SUP-001")
        self.assertEqual(
            supplier["toy_total"], self._supplier("SUP-001")["exposed_toys"]
        )
        empty = request(self.api, "/api/reports?q=DOES-NOT-EXIST")
        self.assertEqual((empty["toy_total"], empty["toys"]), (0, []))

    def test_orphaned_source_reference_blocks_publication(self):
        """Fail on broken catalog joins and keep the committed batch readable."""
        first = Pipeline().run()
        with psycopg.connect(self.dsn) as db:
            db.execute("INSERT INTO bill_of_materials VALUES ('ORPHAN', 'PRT-0176', 1)")
        self.addCleanup(self._delete_orphan)
        with self.assertRaisesRegex(ValueError, "BOM references a missing toy or part"):
            Pipeline().run()
        self.assertEqual(request(self.api, "/api/reports")["batch"], first)

    def test_labour_retries_truncated_http_response(self):
        """Retry an interrupted body and publish evidence after the provider recovers."""
        calls = Counter()

        class InterruptedLabour(DemoLabourHandler):
            def do_GET(handler):
                calls[handler.path] += 1
                if sum(calls.values()) == 1:
                    handler.send_response(200)
                    handler.send_header("Content-Length", "200")
                    handler.end_headers()
                    handler.wfile.write(b"{")
                    return
                super().do_GET()

        self.env["LABOUR_API_URL"] = self.enterContext(http_server(InterruptedLabour))
        batch = Pipeline().run()
        self.assertEqual(next(iter(calls.values())), 2)
        self.assertEqual(batch["labour_unavailable_count"], 0)

    def _delete_orphan(self):
        with psycopg.connect(self.dsn) as db:
            db.execute("DELETE FROM bill_of_materials WHERE toy_id = 'ORPHAN'")

    def test_invalid_api_requests_surface_errors(self):
        """Return useful status codes for malformed input and absent entities."""
        for route, payload, expected in [
            ("/api/reports?date=invalid", None, 400),
            ("/api/reports?page=-1", None, 400),
            ("/api/scenario", None, 400),
            ("/api/scenario?suppliers=1,2,3,4,5,6,7,8,9", None, 400),
            ("/api/scenario?suppliers=SUP-001", None, 404),
            ("/api/history?toy=TOY-0092", None, 400),
            ("/api/history?finisher=FIN-002&toy=TOY-0000", None, 404),
            ("/api/flags?supplier=UNKNOWN", None, 404),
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
