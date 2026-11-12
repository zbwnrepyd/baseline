import argparse
import os

from baseline.store.sqlite import SQLiteRepository


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="baseline")
    parser.add_subparsers(dest="command", required=True).add_parser("init")
    args = parser.parse_args(argv)
    if args.command == "init":
        path = os.environ.get("BASELINE_DB_PATH", "data/baseline.sqlite3")
        SQLiteRepository(path)
        print(f"Database initialized: {path}")
        return 0
    return 2
