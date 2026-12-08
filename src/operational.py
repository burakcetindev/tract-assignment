"""Read a consistent Postgres snapshot and seed the standalone sample app."""

import csv
import os
from collections.abc import Iterator
from decimal import Decimal
from io import TextIOWrapper
from pathlib import Path
from sqlite3 import Connection
from zipfile import ZipFile

import psycopg

SQL = Path(__file__).with_name("sql")
TABLES = {
    "finishers": "finisher_id finisher_name hq_country",
    "suppliers": "supplier_id supplier_name hq_country",
    "factories": "factory_id supplier_id factory_name address_line city country",
    "toys": "toy_id toy_name finisher_id retail_price_cents units_per_year",
    "parts": "part_id part_name supplier_id factory_id unit_cost_cents",
    "bill_of_materials": "toy_id part_id quantity",
    "supplier_flags": "supplier_id",
}


def connection() -> psycopg.Connection:
    """Open the configured Postgres database.

    Returns:
        A connection with a bounded connect timeout.
    Raises:
        psycopg.Error: The database is unavailable.
    """
    default = "postgresql://fairtoy:fairtoy@localhost:55432/fairtoy"
    return psycopg.connect(os.getenv("APP_DATABASE_URL", default), connect_timeout=5)


def _seed_rows(source: ZipFile, table: str, columns: list[str]) -> Iterator[tuple]:
    with TextIOWrapper(
        source.open(f"{table}.csv"), encoding="utf-8-sig", newline=""
    ) as stream:
        for record in csv.DictReader(stream, strict=True):
            values = []
            for column in columns:
                if column.endswith("_cents"):
                    cents = (
                        Decimal(record[column.removesuffix("_cents") + "_usd"]) * 100
                    )
                    if cents != cents.to_integral_value():
                        raise ValueError(f"{table}.{column} would lose precision")
                    values.append(int(cents))
                else:
                    values.append(record[column].strip() or None)
            yield tuple(values)


class OperationalSource:
    """Import the six sample tables and expose an isolated snapshot adapter."""

    def seed(self, archive: Path) -> None:
        """Create and populate the demo source once.

        Args:
            archive: Path to the supplied CSV ZIP file.
        Raises:
            OSError: The archive cannot be read.
            ValueError: A monetary amount cannot be stored exactly.
            psycopg.Error: Source schema creation or import failed.
        """
        with connection() as db, ZipFile(archive) as source:
            db.execute("SELECT pg_advisory_xact_lock(4201)")
            if db.execute("SELECT to_regclass('public.finishers')").fetchone()[0]:
                return
            db.execute((SQL / "operational.sql").read_text())
            for table, names in TABLES.items():
                if table == "supplier_flags":
                    continue
                columns = names.split()
                with db.cursor().copy(
                    f"COPY {table} ({', '.join(columns)}) FROM STDIN"
                ) as copy:
                    for row in _seed_rows(source, table, columns):
                        copy.write_row(row)

    def stage(self, warehouse: Connection) -> None:
        """Stage a consistent snapshot in connection-local SQLite tables.

        Args:
            warehouse: SQLite connection used for this batch.
        Raises:
            psycopg.Error: A source table or read transaction failed.
            sqlite3.Error: The staging write failed.
        """
        with connection() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            for table, names in TABLES.items():
                columns = ", ".join(names.split())
                with db.cursor(name=f"stage_{table}") as cursor:
                    cursor.execute(f"SELECT {columns} FROM {table}")
                    placeholders = ", ".join("?" for _ in names.split())
                    # CREATE TABLE AS sets no affinity, preserving integers from Postgres.
                    aliases = ", ".join(f"NULL AS {name}" for name in names.split())
                    warehouse.execute(
                        f"CREATE TEMP TABLE {table} AS SELECT {aliases} WHERE 0"
                    )
                    warehouse.executemany(
                        f"INSERT INTO {table} VALUES ({placeholders})", cursor
                    )
