"""Offline v7/v8 workspace backup, verification and independent restore."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import re
import stat

from backend.document_storage import DocumentError, DocumentStorage, hashes, verified_stat
from backend.store_schema import DatabaseError, backup_database, sqlite


DATABASE = "workspace.sqlite3"
MANIFEST = "manifest.json"
FORMAT = "finforensics-workspace-v1"


def require_directory(path):
    if not stat.S_ISDIR(verified_stat(path).st_mode):
        raise ValueError("Expected a regular workspace directory.")


def inspect_snapshot(database):
    # Completed bundles are standalone SQLite files. Reject sidecars rather than
    # accepting a manifest over only one component of a live database.
    for suffix in ("-wal", "-shm", "-journal"):
        if database.with_name(database.name + suffix).exists():
            raise ValueError("The workspace snapshot must have no SQLite sidecars.")
    with DocumentStorage.open_regular(database) as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    with closing(sqlite.connect(database.absolute().as_uri() + "?mode=ro&immutable=1", uri=True)) as con:
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version not in (7, 8):
            raise ValueError("Workspace backup supports SQLite schema 7 or 8.")
        if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or con.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("The workspace snapshot failed SQLite integrity or foreign key checks.")
        originals = {}
        for sha, size, purged in con.execute("""
            SELECT DISTINCT b.sha256, b.byte_count, b.purged_at
            FROM document_blobs b JOIN filing_versions v USING (workspace, issuer_id, sha256)
            WHERE v.deleted_at IS NULL ORDER BY b.sha256
        """):
            if purged is not None or not re.fullmatch(r"[a-f0-9]{64}", sha) or size <= 0:
                raise ValueError("A registered original has invalid custody metadata.")
            if originals.setdefault(sha, size) != size:
                raise ValueError("A registered original has conflicting sizes.")
    return {"schema": version, "database_sha256": digest, "originals": originals}


def original_directory(database):
    return database.with_name(database.name + ".documents") / "originals"


def handle_originals(database, originals, destination=None, *, strict=False):
    directory = original_directory(database)
    if not originals and not directory.exists():
        return
    require_directory(directory.parent)
    require_directory(directory)
    expected = {sha + ".pdf" for sha in originals}
    if strict and {item.name for item in directory.iterdir()} != expected:
        raise ValueError("The bundle original-file inventory does not match the registry.")
    output = DocumentStorage(destination, None).directory("originals") if destination and originals else None
    storage = DocumentStorage(database, None)
    for sha, size in originals.items():
        filename = sha + ".pdf"
        with storage.open_verified(directory / filename, sha, size) as source:
            if output is not None:
                with (output / filename).open("xb") as target:
                    if hashes(source, target, size) != (sha, size):
                        raise ValueError("An original changed while being copied.")


def complete(bundle, manifest):
    pending = bundle / "manifest.pending"
    with pending.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    pending.replace(bundle / MANIFEST)


def verify(bundle):
    require_directory(bundle)
    try:
        with DocumentStorage.open_regular(bundle / MANIFEST) as stream:
            manifest = json.load(stream)
    except FileNotFoundError as error:
        raise ValueError("The backup has no completion manifest.") from error
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ValueError("Unsupported workspace backup format.")
    database = bundle / DATABASE
    if manifest.get("workspace") != inspect_snapshot(database):
        raise ValueError("The database or original inventory does not match the manifest.")
    handle_originals(database, manifest["workspace"]["originals"], strict=True)
    return manifest


def backup(database, bundle, *, writers_stopped=False):
    if not writers_stopped:
        raise ValueError("Stop the application, extraction workers and all workspace writers first.")
    with DocumentStorage.open_regular(database):
        pass
    bundle.mkdir(mode=0o700)
    snapshot = backup_database(database, bundle / DATABASE)
    with closing(sqlite.connect(snapshot)) as con:
        if con.execute("PRAGMA journal_mode = DELETE").fetchone() != ("delete",):
            raise ValueError("Could not finalize a standalone SQLite snapshot.")
    workspace = inspect_snapshot(snapshot)
    handle_originals(database, workspace["originals"], snapshot)
    handle_originals(snapshot, workspace["originals"], strict=True)
    manifest = {"format": FORMAT, "created_utc": datetime.now(timezone.utc).isoformat(),
                "sqlite_version": sqlite.sqlite_version, "workspace": workspace}
    complete(bundle, manifest)
    return manifest


def restore(bundle, destination):
    manifest = verify(bundle)
    destination.mkdir(mode=0o700)
    target = destination / DATABASE
    with DocumentStorage.open_regular(bundle / DATABASE) as source, target.open("xb") as output:
        size = (bundle / DATABASE).stat().st_size
        digest, _ = hashes(source, output, size)
        if digest != manifest["workspace"]["database_sha256"]:
            raise ValueError("The backup database changed during restoration.")
    handle_originals(bundle / DATABASE, manifest["workspace"]["originals"], target, strict=True)
    if inspect_snapshot(target) != manifest["workspace"]:
        raise ValueError("The restored snapshot failed manifest verification.")
    handle_originals(target, manifest["workspace"]["originals"], strict=True)
    complete(destination, manifest)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("backup")
    create.add_argument("--database", type=Path, required=True)
    create.add_argument("--writers-stopped", action="store_true")
    check = commands.add_parser("verify")
    recovery = commands.add_parser("restore")
    recovery.add_argument("--destination", type=Path, required=True)
    for command in (create, check, recovery):
        command.add_argument("--bundle", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            manifest = backup(args.database, args.bundle, writers_stopped=args.writers_stopped)
        elif args.command == "restore":
            manifest = restore(args.bundle, args.destination)
        else:
            manifest = verify(args.bundle)
    except (OSError, sqlite.Error, ValueError, DatabaseError, DocumentError) as exc:
        parser.exit(1, f"Workspace {args.command} failed. Inspect private storage and the completion manifest. ({type(exc).__name__})\n")
    workspace = manifest["workspace"]
    print(f"Workspace {args.command} verified. SQLite v{workspace['schema']}, {len(workspace['originals'])} registered originals.")


if __name__ == "__main__":
    main()
