"""Load replayable inspection drops and keep explicit row-level rejects."""

import csv
import hashlib
import io
import json
from datetime import date
from pathlib import Path
from sqlite3 import Connection

COLUMNS = {"inspection_id", "factory_id", "inspected_on", "outcome"}
OUTCOMES = {"clear", "suspected", "confirmed"}


class InspectionSource:
    """Load immutable inspection events from the mounted drop directory."""

    def load(self, db: Connection, directory: Path, day: str) -> None:
        """Register new files and accept valid rows, independent of delivery order.

        Args:
            db: Active warehouse write transaction.
            directory: Directory containing CSV drops.
            day: ISO observation date for this run.
        Raises:
            OSError: A drop or the drop directory could not be read.
            sqlite3.Error: A database write failed.
        """
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix.lower() == ".csv":
                self._load_file(db, path, day)

    def _load_file(self, db: Connection, path: Path, day: str) -> None:
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        receipt = db.execute(
            "INSERT OR IGNORE INTO inspection_file VALUES (?, ?, ?)",
            (digest, path.name, day),
        )
        if receipt.rowcount == 0:
            return

        try:
            reader = csv.DictReader(
                io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True
            )
            if (
                len(reader.fieldnames or []) != len(COLUMNS)
                or set(reader.fieldnames) != COLUMNS
            ):
                raise ValueError(
                    f"expected CSV header containing {', '.join(sorted(COLUMNS))}"
                )
            factories = {
                factory_id
                for (factory_id,) in db.execute("SELECT factory_id FROM factories")
            }
            rows = [(reader.line_num, row) for row in reader]
        except (UnicodeError, csv.Error, ValueError) as error:
            self._reject(db, digest, 0, str(error), {"source_file": path.name})
            return
        for line, row in rows:
            try:
                event = self._normalize(row, factories, day)
                self._insert_event(db, event, day, path.name, line)
            except ValueError as error:
                self._reject(db, digest, line, str(error), row)

    def _normalize(
        self, row: dict, factories: set[str], day: str
    ) -> tuple[str, str, str, str]:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("wrong number of columns")
        event_id, factory_id = (
            row["inspection_id"].strip(),
            row["factory_id"].strip().upper(),
        )
        outcome = row["outcome"].strip().lower()
        inspected_on = date.fromisoformat(row["inspected_on"].strip()).isoformat()
        if not event_id or factory_id not in factories:
            raise ValueError("missing inspection ID or unknown factory")
        if outcome not in OUTCOMES or inspected_on > day:
            raise ValueError("unknown outcome or future inspection date")
        return event_id, factory_id, inspected_on, outcome

    def _insert_event(
        self, db: Connection, event: tuple, day: str, file: str, line: int
    ) -> None:
        existing = db.execute(
            "SELECT inspection_id, factory_id, inspected_on, outcome "
            "FROM inspection WHERE inspection_id = ?",
            (event[0],),
        ).fetchone()
        if existing is None:
            db.execute(
                "INSERT INTO inspection VALUES (?, ?, ?, ?, ?, ?, ?)",
                (*event, day, file, line),
            )
        elif existing != event:
            raise ValueError("inspection ID conflicts with a previously accepted event")

    def _reject(
        self, db: Connection, digest: str, line: int, reason: str, row: dict
    ) -> None:
        db.execute(
            "INSERT INTO inspection_reject VALUES (?, ?, ?, ?)",
            (digest, line, reason, json.dumps(row)),
        )
