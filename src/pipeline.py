"""Orchestrate one transactional, rerunnable UTC snapshot."""

import logging
import os
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from src.inspections import InspectionSource
from src.labour import LabourSource
from src.operational import SQL, OperationalSource

LOG = logging.getLogger(__name__)


def warehouse_path() -> Path:
    """Resolve the configured warehouse path.

    Returns:
        Path of the persistent SQLite file.
    """
    return Path(os.getenv("WAREHOUSE_PATH", ".state/warehouse.sqlite"))


class Pipeline:
    """Stage mutable data, collect external evidence, and publish validated marts."""

    def __init__(self, clock: Callable[[], datetime] | None = None) -> None:
        """Configure the observation clock.

        Args:
            clock: Function returning an aware datetime, defaulting to current UTC.
        """
        self._clock = clock or (lambda: datetime.now(UTC))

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
        path = warehouse_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=15, autocommit=True)) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript((SQL / "warehouse.sql").read_text())
            db.execute("BEGIN IMMEDIATE")
            timestamp = self._clock().astimezone(UTC)
            day = timestamp.date().isoformat()
            self._transform(db, day, timestamp.isoformat())
            db.execute("COMMIT")
            cursor = db.execute("SELECT * FROM batch WHERE snapshot_date = ?", (day,))
            return dict(
                zip((column[0] for column in cursor.description), cursor.fetchone())
            )

    def _transform(self, db: sqlite3.Connection, day: str, timestamp: str) -> None:
        LOG.info("Staging operational snapshot for %s", day)
        OperationalSource().stage(db)
        self._check(db, "check_source.sql")
        LOG.info("Loading inspection drops and refreshing labour evidence")
        InspectionSource().load(db, Path(os.getenv("INSPECTION_DIR", "drops")), day)
        LabourSource().load(db, day)
        LOG.info("Building and validating marts")
        db.execute("CREATE TEMP TABLE run_context (day TEXT PRIMARY KEY)")
        db.execute("INSERT INTO run_context VALUES (?)", (day,))
        db.execute("DELETE FROM batch WHERE snapshot_date = ?", (day,))
        db.execute(
            (SQL / "batch.sql").read_text(), {"day": day, "published_at": timestamp}
        )
        db.executescript((SQL / "model.sql").read_text())
        self._check(db, "check_output.sql")

    def _check(self, db: sqlite3.Connection, filename: str) -> None:
        problems = db.execute((SQL / filename).read_text()).fetchall()
        if problems:
            raise ValueError("; ".join(problem for (problem,) in problems))
