"""Read consistent, paginated projections from published warehouse snapshots."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date

from src.operational import SQL
from src.pipeline import warehouse_path

PAGE_SIZE = 25
MAX_SCENARIO_SUPPLIERS = 8
SCENARIO = (SQL / "scenario.sql").read_text()
SCENARIO_TOYS = (SQL / "scenario_toys.sql").read_text()
FACTORY_EVIDENCE = """
    SELECT f.factory_id, f.score, f.labour_score, f.labour_refreshed_on, f.inspection_id,
           i.inspected_on, i.outcome
    FROM factory_risk AS f
    LEFT JOIN inspection AS i ON i.inspection_id = f.inspection_id
    WHERE f.snapshot_date = ? AND f.supplier_id = ?
    ORDER BY f.score DESC NULLS LAST, f.factory_id
"""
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
TOY_FILTER = """
    FROM toy_risk AS t
    WHERE t.snapshot_date = :day
      AND (:search = '' OR instr(lower(t.toy_name), :search) > 0
           OR instr(lower(t.toy_id), :search) > 0 OR instr(lower(t.finisher_id), :search) > 0)
      AND (:supplier IS NULL OR EXISTS (
        SELECT 1 FROM toy_supplier AS s
        WHERE s.snapshot_date = t.snapshot_date AND s.finisher_id = t.finisher_id
          AND s.toy_id = t.toy_id AND s.supplier_id = :supplier
      ))
"""
TOY_REPORT = (
    """
    SELECT t.finisher_id, t.toy_id, t.toy_name, t.score, t.supplier_count, t.unknown_suppliers,
           t.flagged_suppliers, t.elevated_suppliers, t.annual_units, t.annual_retail_value_cents
"""
    + TOY_FILTER
    + """
    ORDER BY t.score DESC NULLS LAST, t.flagged_suppliers DESC,
             1.0 * t.elevated_suppliers / NULLIF(t.supplier_count, 0) DESC,
             t.annual_retail_value_cents DESC, t.finisher_id, t.toy_id
    LIMIT :limit OFFSET :offset
"""
)
TOY_HISTORY = """
    SELECT snapshot_date, toy_id, finisher_id, toy_name, score, supplier_count,
           unknown_suppliers, flagged_suppliers, annual_retail_value_cents
    FROM toy_risk WHERE finisher_id = ? AND toy_id = ?
    ORDER BY snapshot_date DESC LIMIT 30
"""
PORTFOLIO = """
    WITH supplier_totals AS (
        SELECT COUNT(*) AS suppliers, COUNT(CASE WHEN score >= 70 THEN 1 END) AS elevated_suppliers,
               SUM(flagged) AS flagged_suppliers, SUM(scored_factories) AS scored_factories
        FROM supplier_risk WHERE snapshot_date = :day
    ), toy_totals AS (
        SELECT COUNT(*) AS toys, COUNT(CASE WHEN score >= 70 THEN 1 END) AS elevated_toys,
               COUNT(CASE WHEN flagged_suppliers > 0 THEN 1 END) AS flagged_toys
        FROM toy_risk WHERE snapshot_date = :day
    )
    SELECT s.suppliers, s.elevated_suppliers, s.flagged_suppliers, s.scored_factories,
           t.toys, t.elevated_toys, t.flagged_toys,
           (SELECT COUNT(labour_score) FROM factory_risk WHERE snapshot_date = :day) AS regional_factories
    FROM supplier_totals AS s CROSS JOIN toy_totals AS t
"""
BATCH_FIELDS = """
    snapshot_date, published_at, factory_count, missing_address_count, labour_unavailable_count,
    labour_unmatched_count, inspection_file_count, inspection_reject_count, latest_inspection_date
"""


class PublishedReports:
    """Expose consistent, read-only report views."""

    def snapshot(self, params: dict[str, str]) -> dict:
        """Read one snapshot with a ranked, filtered toy page.

        Args:
            params: Optional date, supplier, search query, and one-based page.
        Returns:
            Snapshot metadata, summary, catalog rankings, and supplier history.
        Raises:
            ValueError: Invalid date or page.
            LookupError: Requested snapshot is unavailable.
            sqlite3.Error: Warehouse query failed.
        """
        day, page = self._selection(params)
        with self._reader() as db:
            dates = self._dates(db)
            if day and day not in dates:
                raise LookupError("Snapshot has not been published")
            if not dates:
                return {
                    "dates": [],
                    "batch": None,
                    "summary": None,
                    "suppliers": [],
                    "toys": [],
                    "toy_total": 0,
                    "toy_page": 1,
                    "toy_page_size": PAGE_SIZE,
                    "supplier_history": [],
                    "factory_evidence": [],
                }
            return self._snapshot_payload(db, day or dates[0], dates, page, params)

    def history(self, finisher: str | None, toy: str | None) -> dict:
        """Read up to 30 portfolio snapshots and optionally an exact toy history.

        Args:
            finisher: Finisher ID, paired with a toy ID.
            toy: Toy ID, paired with a finisher ID.
        Returns:
            Daily portfolio observations and, when requested, toy observations.
        Raises:
            ValueError: Only one key of the toy identity was supplied.
            LookupError: The requested toy has no published history.
            sqlite3.Error: Warehouse query failed.
        """
        if bool(finisher) != bool(toy):
            raise ValueError("Provide both a finisher ID and a toy ID")
        with self._reader() as db:
            dates = self._dates(db, limit=30)
            rows = self._rows(db, TOY_HISTORY, (finisher, toy)) if toy and db else []
            if toy and not rows:
                raise LookupError("Toy history has not been published")
            portfolio = []
            for day in dates:
                factories = db.execute(
                    "SELECT factory_count FROM batch WHERE snapshot_date = ?", (day,)
                ).fetchone()
                totals = dict(db.execute(PORTFOLIO, {"day": day}).fetchone())
                portfolio.append(
                    {"snapshot_date": day, "factory_count": factories[0], **totals}
                )
            return {"portfolio": portfolio, "toy": rows}

    def scenario(self, params: dict[str, str]) -> dict:
        """Compare direct and order-hold exposure for up to eight published suppliers.

        Args:
            params: Comma-separated supplier IDs, optional date and preview finisher.
        Returns:
            Per-finisher exposure with distinct counts and an exposed-toy preview.
        Raises:
            ValueError: Invalid date or selection size.
            LookupError: The snapshot or a selected supplier is absent.
            sqlite3.Error: Warehouse query failed.
        """
        day = self._day(params)
        selected = sorted(
            {value.strip() for value in params.get("suppliers", "").split(",")} - {""}
        )
        if not 1 <= len(selected) <= MAX_SCENARIO_SUPPLIERS:
            raise ValueError(f"Select between 1 and {MAX_SCENARIO_SUPPLIERS} suppliers")
        with self._reader() as db:
            dates = self._dates(db)
            day = day or (dates[0] if dates else None)
            if day not in dates:
                raise LookupError("Snapshot has not been published")
            query = {
                "day": day,
                "suppliers": json.dumps(selected),
                "finisher": params.get("finisher"),
            }
            found = db.execute(
                """SELECT COUNT(*) FROM supplier_risk
                   WHERE snapshot_date = :day
                   AND supplier_id IN (SELECT value FROM json_each(:suppliers))""",
                query,
            ).fetchone()[0]
            if found != len(selected):
                raise LookupError("One or more suppliers are absent from this snapshot")
            return {
                "snapshot_date": day,
                "supplier_ids": selected,
                "finishers": self._rows(db, SCENARIO, query),
                "toys": self._rows(db, SCENARIO_TOYS, query),
            }

    def _snapshot_payload(
        self,
        db: sqlite3.Connection,
        day: str,
        dates: list[str],
        page: int,
        params: dict,
    ) -> dict:
        query = {
            "day": day,
            "supplier": params.get("supplier"),
            "search": params.get("q", "").strip().lower(),
            "limit": PAGE_SIZE,
        }
        total = db.execute("SELECT COUNT(*) " + TOY_FILTER, query).fetchone()[0]
        page = min(page, max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE))
        query["offset"] = (page - 1) * PAGE_SIZE
        batch = db.execute(
            f"SELECT {BATCH_FIELDS} FROM batch WHERE snapshot_date = ?", (day,)
        ).fetchone()
        return {
            "dates": dates,
            "batch": dict(batch),
            "summary": dict(db.execute(PORTFOLIO, {"day": day}).fetchone()),
            "suppliers": self._rows(db, SUPPLIER_REPORT, (day,)),
            "toys": self._rows(db, TOY_REPORT, query),
            "toy_total": total,
            "toy_page": page,
            "toy_page_size": PAGE_SIZE,
            "supplier_history": self._rows(db, SUPPLIER_HISTORY, (query["supplier"],)),
            "factory_evidence": self._rows(
                db, FACTORY_EVIDENCE, (day, query["supplier"])
            ),
        }

    def _selection(self, params: dict) -> tuple[str | None, int]:
        day = self._day(params)
        try:
            page = int(params.get("page", "1"))
            if page < 1:
                raise ValueError
        except ValueError as error:
            raise ValueError("Page must be a positive integer") from error
        return day, page

    def _day(self, params: dict[str, str]) -> str | None:
        try:
            return (
                date.fromisoformat(params["date"]).isoformat()
                if "date" in params
                else None
            )
        except ValueError as error:
            raise ValueError("Invalid snapshot date") from error

    @contextmanager
    def _reader(self) -> Iterator[sqlite3.Connection | None]:
        path = warehouse_path()
        if not path.exists():
            yield None
            return
        with closing(
            sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db

    def _dates(self, db: sqlite3.Connection | None, limit: int = -1) -> list[str]:
        if db is None:
            return []
        return [
            row[0]
            for row in db.execute(
                "SELECT snapshot_date FROM batch ORDER BY 1 DESC LIMIT ?", (limit,)
            )
        ]

    def _rows(
        self, db: sqlite3.Connection, query: str, params: tuple | dict
    ) -> list[dict]:
        return [dict(row) for row in db.execute(query, params)]
