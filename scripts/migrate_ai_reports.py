"""Explicitly migrate an approved existing SQLite database to report schema v2."""

import argparse
from pathlib import Path

from backend.store import Repository
from backend.store_schema import DatabaseError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    args = parser.parse_args()
    try:
        backup = Repository(args.database).migrate_reports()
    except DatabaseError as error:
        parser.exit(1, f"{error}\n")
    print(f"Schema v2 verified. Pre-migration backup: {backup}" if backup else "Existing report schema and database integrity verified.")


if __name__ == "__main__":
    main()
