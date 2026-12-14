"""Explicitly migrate an authorized SQLite v7 database to integrated reports."""
import argparse
from pathlib import Path

from backend.store import Repository
from backend.store_schema import DatabaseError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    options = parser.parse_args()
    try:
        backup = Repository(options.database).migrate_integrated()
    except DatabaseError as error:
        parser.exit(1, f"{error}\n")
    print(f"Schema v8 verified. Pre-migration backup: {backup}" if backup else "Existing schema v8 and integrity verified.")


if __name__ == "__main__":
    main()
