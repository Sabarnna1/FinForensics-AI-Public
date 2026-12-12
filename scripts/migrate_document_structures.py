"""Explicitly migrate an approved SQLite v4 database to the document structure schema."""

import argparse
from pathlib import Path

from backend.store import Repository
from backend.store_schema import DatabaseError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    args = parser.parse_args()
    try:
        backup = Repository(args.database).migrate_structures()
    except DatabaseError as error:
        parser.exit(1, f"{error}\n")
    print(f"Schema v5 verified. Pre-migration backup: {backup}" if backup else "Existing schema v5 and database integrity verified.")


if __name__ == "__main__":
    main()
