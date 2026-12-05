"""Local SQLite maintenance commands. No command overwrites a backup destination."""

import argparse
from contextlib import closing
from pathlib import Path

from .store import Repository
from .store_schema import DatabaseError, backup_database, sqlite


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Copy a SQLite snapshot into a new file")
    backup.add_argument("database", type=Path)
    backup.add_argument("destination", type=Path)
    migrate = commands.add_parser("migrate", help="Initialize or migrate a database and verify integrity")
    migrate.add_argument("database", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "backup":
            print(f"Verified SQLite backup: {backup_database(args.database, args.destination)}")
            return
        repo = Repository(args.database)
        with closing(repo.connect()) as con:
            result = [row[0] for row in con.execute("PRAGMA integrity_check")]
            if result != ["ok"] or con.execute("PRAGMA foreign_key_check").fetchone():
                raise DatabaseError("SQLite integrity or foreign-key check failed.")
            version = con.execute("PRAGMA user_version").fetchone()[0]
            journal = con.execute("PRAGMA journal_mode").fetchone()[0]
            migration = con.execute("SELECT backup_file FROM schema_migrations WHERE version=?", (version,)).fetchone()
            print(f"SQLite {sqlite.sqlite_version}, schema v{version}, journal {journal}, integrity ok: {repo.path}")
            if migration["backup_file"]:
                print(f"Pre-migration backup: {repo.path.with_name(migration['backup_file'])}")
            for table in ("companies", "financial_statements", "digit_samples", "period_revisions"):
                print(f"{table}: {con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]}")
    except (DatabaseError, OSError, sqlite.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
