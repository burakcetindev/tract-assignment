"""Own the SQLite file and its read and write transaction boundaries."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from src import SQL_DIR


class Warehouse:
    """Open consistent SQLite snapshots and publish through one atomic writer."""

    def __init__(self) -> None:
        """Resolve the configured warehouse file for this instance."""
        self._path = Path(os.getenv("WAREHOUSE_PATH", ".state/warehouse.sqlite"))

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection | None]:
        """Yield a read-only transaction, or None before the warehouse exists.

        Returns:
            Context manager with a stable read snapshot.
        Raises:
            sqlite3.Error: The existing warehouse cannot be opened.
        """
        if not self._path.exists():
            yield None
            return
        uri = self._path.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db

    @contextmanager
    def publish(self) -> Iterator[sqlite3.Connection]:
        """Yield a writer and commit only if its batch finishes successfully.

        Returns:
            Context manager with a serialized warehouse write transaction.
        Raises:
            OSError: The warehouse path or schema cannot be read or created.
            sqlite3.Error: A database operation failed.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._path, timeout=15, autocommit=True)) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript((SQL_DIR / "warehouse.sql").read_text())
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            finally:
                if db.in_transaction:
                    db.execute("ROLLBACK")
