from contextlib import closing
from io import BytesIO

import pytest
from pypdf import PdfReader

from backend.document_storage import DocumentError
from backend.providers import Settings
from backend.store import Repository
from backend.store_schema import sqlite
from scripts.workspace_recovery import DATABASE, MANIFEST, backup, original_directory, restore, verify
from test_document_registry import assert_response, setup  # noqa: F401
from test_integrated import client_for, integrated_fixture


def table_content(path):
    with closing(sqlite.connect(path)) as con:
        return {
            name: sorted(con.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr)
            for (name,) in con.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            if name != "schema_migrations"
        }


def test_coordinated_recovery_captures_wal_originals_extraction_and_report(setup, tmp_path):
    repo, (case, foreign, _), _ = setup
    with client_for(repo, llm_settings=Settings()) as client:
        filing, scope = integrated_fixture(client, repo, case)
        original = client.get(filing + "/original").content
        root = case + "/integrated"
        evidence = assert_response(client.post(root + "/prepare", json=scope), 200)
        assert evidence["documents"]

    bundle = tmp_path / "v7-bundle"
    with pytest.raises(ValueError, match="Stop the application"):
        backup(repo.path, bundle)
    assert not bundle.exists()
    # Keep a reader connection open to retain committed WAL frames. The writer
    # commits a legitimate workspace update and closes before the backup begins.
    with closing(repo.connect()) as reader:
        reader.execute("SELECT count(*) FROM financial_statements").fetchone()
        with closing(repo.connect()) as writer, writer:
            writer.execute("UPDATE companies SET sector=? WHERE id=?", ("Synthetic WAL marker", foreign.split("/")[-2]))
        wal = repo.path.with_name(repo.path.name + "-wal")
        assert wal.stat().st_size > 32
        backup(repo.path, bundle, writers_stopped=True)
        baseline = table_content(repo.path)

    manifest = verify(bundle)
    assert manifest["workspace"]["schema"] == 7
    assert list(manifest["workspace"]["originals"].values()) == [len(original)]
    restored = tmp_path / "restored-v7"
    assert restore(bundle, restored) == manifest
    restored_repo = Repository(restored / DATABASE)
    assert table_content(restored_repo.path) == baseline
    assert restored_repo.migrate_integrated().is_file()
    assert restored_repo.migrate_integrated() is None
    migrated = table_content(restored_repo.path)
    assert all(migrated[name] == records for name, records in baseline.items())

    with client_for(restored_repo, llm_settings=Settings()) as client:
        assert client.get(filing + "/original").content == original
        denied = client.get(foreign + filing[len(case):] + "/original")
        assert denied.status_code == 409 and denied.headers["content-type"] == "application/json"
        prepared = assert_response(client.post(root + "/prepare", json=scope), 200)
        assert prepared["fingerprint"] == evidence["fingerprint"]
        body = {"scope": scope, "fingerprint": prepared["fingerprint"], "confirmed": True}
        report = assert_response(client.post(root + "/reports", json=body), 200)["report"]

    v8 = tmp_path / "v8-bundle"
    backup(restored_repo.path, v8, writers_stopped=True)
    restored_v8 = tmp_path / "restored-v8"
    restore(v8, restored_v8)
    separate = Repository(restored_v8 / DATABASE)
    assert table_content(separate.path) == table_content(restored_repo.path)
    with client_for(separate, llm_settings=Settings()) as client:
        url = root + "/reports/" + report["id"]
        reopened = assert_response(client.get(url), 200)
        assert reopened["evidence"]["fingerprint"] == prepared["fingerprint"]
        pdf = client.post(url + "/pdf", json={"confirmed": True})
        assert pdf.status_code == 200 and PdfReader(BytesIO(pdf.content)).pages
        assert_response(client.delete(filing), 200)
        assert client.post(url + "/pdf", json={"confirmed": True}).status_code == 409

    revoked = tmp_path / "revoked"
    backup(separate.path, revoked, writers_stopped=True)
    assert not verify(revoked)["workspace"]["originals"]
    with client_for(Repository(revoked / DATABASE), llm_settings=Settings()) as client:
        assert client.get(filing + "/original").status_code == 404
        assert client.post(url + "/pdf", json={"confirmed": True}).status_code == 409


def test_incomplete_modified_and_unknown_schema_fail_closed(setup, tmp_path):
    repo, (case, _, _), _ = setup
    with client_for(repo, llm_settings=Settings()) as client:
        integrated_fixture(client, repo, case)
    bundle = tmp_path / "bundle"
    backup(repo.path, bundle, writers_stopped=True)
    snapshot = bundle / DATABASE
    original, = original_directory(snapshot).glob("*.pdf")
    copy = original.read_bytes()
    original.write_bytes(bytes([copy[0] ^ 1]) + copy[1:])
    dest = tmp_path / "must-stay-absent"
    with pytest.raises(DocumentError):
        restore(bundle, dest)
    assert not dest.exists()
    original.unlink()
    with pytest.raises(ValueError, match="inventory"):
        verify(bundle)
    original.write_bytes(copy)
    (bundle / MANIFEST).unlink()
    with pytest.raises(ValueError, match="completion manifest"):
        verify(bundle)

    with closing(sqlite.connect(repo.path)) as con, con:
        con.execute("PRAGMA user_version = 99")
    unknown = tmp_path / "unknown"
    with pytest.raises(ValueError, match="schema 7 or 8"):
        backup(repo.path, unknown, writers_stopped=True)
    assert not (unknown / MANIFEST).exists()
