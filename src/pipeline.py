"""Orchestrate one transactional, rerunnable UTC snapshot."""

import logging
import os
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from src import SQL_DIR
from src.inspections import InspectionSource
from src.labour import LabourSource
from src.operational import OperationalSource
from src.warehouse import Warehouse

LOG = logging.getLogger(__name__)


class Pipeline:
    """Stage mutable data, collect external evidence, and publish validated marts."""

    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        """Configure the observation clock.

        Args:
            clock: Function returning an aware datetime, defaulting to current UTC.
        """
        self._clock = clock or (lambda: datetime.now(UTC))
        self._warehouse = Warehouse()

    def run(self) -> dict:
        """Run a full batch for the current UTC day.

        Returns:
            Published batch metadata, including source quality counts.
        Raises:
            ValueError: A quality gate failed.
            OSError: A requested source file could not be read.
            psycopg.Error: The operational snapshot could not be read.
            sqlite3.Error: The warehouse could not commit.
        """
        with self._warehouse.publish() as db:
            timestamp = self._clock().astimezone(UTC)
            day = timestamp.date().isoformat()
            self._transform(db, day, timestamp.isoformat())
            cursor = db.execute("SELECT * FROM batch WHERE snapshot_date = ?", (day,))
            row = cursor.fetchone()
            return dict(zip((column[0] for column in cursor.description), row))

    def _transform(self, db: sqlite3.Connection, day: str, timestamp: str) -> None:
        LOG.info("Staging operational snapshot for %s", day)
        OperationalSource().stage(db)
        self._check(db, "check_source.sql")
        LOG.info("Loading inspection drops and refreshing labour evidence")
        InspectionSource().load(db, Path(os.getenv("INSPECTION_DIR", "drops")), day)
        labour_configured = LabourSource().load(db, day)
        LOG.info("Building and validating marts")
        db.execute("CREATE TEMP TABLE run_context (day TEXT PRIMARY KEY)")
        db.execute("INSERT INTO run_context VALUES (?)", (day,))
        db.execute("DELETE FROM batch WHERE snapshot_date = ?", (day,))
        db.execute(
            (SQL_DIR / "batch.sql").read_text(),
            {
                "day": day,
                "published_at": timestamp,
                "labour_configured": labour_configured,
            },
        )
        db.executescript((SQL_DIR / "model.sql").read_text())
        self._check(db, "check_output.sql")

    def _check(self, db: sqlite3.Connection, filename: str) -> None:
        problems = db.execute((SQL_DIR / filename).read_text()).fetchall()
        if problems:
            raise ValueError("; ".join(problem for (problem,) in problems))
