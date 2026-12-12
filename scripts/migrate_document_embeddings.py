"""Explicitly migrate an authorized SQLite v6 database to the local embedding schema."""

import argparse
from pathlib import Path

from backend.store import Repository
from backend.store_schema import DatabaseError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    args = parser.parse_args()
    try:
        backup = Repository(args.database).migrate_embeddings()
    except DatabaseError as error:
        parser.exit(1, f"{error}\n")
    print(f"Schema v7 verified. Pre-migration backup: {backup}" if backup else "Existing schema v7 and database integrity verified.")


if __name__ == "__main__":
    main()
