"""Command-line entry point for the FairToy demo and pipeline."""

import argparse
import json
import logging
import sqlite3
from http.server import ThreadingHTTPServer
from pathlib import Path
from zipfile import BadZipFile

import psycopg

from src.demo_labour import DemoLabourHandler
from src.operational import OperationalSource
from src.pipeline import Pipeline
from src.product import ProductHandler


def main() -> int:
    """Dispatch one explicitly requested CLI operation.

    Returns:
        Zero on success, one on an operational error.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["seed", "pipeline", "api", "labour"])
    parser.add_argument("--archive", type=Path, default=Path("assignment/toy_data.zip"))
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.command == "seed":
            OperationalSource().seed(args.archive)
        elif args.command == "pipeline":
            print(json.dumps(Pipeline().run(), indent=2))
        else:
            handler, default = (
                (ProductHandler, 8000)
                if args.command == "api"
                else (DemoLabourHandler, 8081)
            )
            with ThreadingHTTPServer(
                ("0.0.0.0", args.port or default), handler
            ) as server:
                server.serve_forever()
    except (OSError, ValueError, BadZipFile, psycopg.Error, sqlite3.Error) as error:
        logging.error("%s failed: %s", args.command, error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
