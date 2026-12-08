"""Phase 2.1A tests with generated PDFs, mocked inference and disposable storage."""

import hashlib
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from backend import document_storage, store
from backend.analysis import analyze
from backend.demo import demo_cases
from backend.document_storage import DocumentLimits
from backend.main import create_app
from backend.providers import Settings
from backend.store import Repository, case_id
from backend.store_schema import DOCUMENT_TABLES, REPORT_SCHEMA, SCHEMA, DatabaseError, backup_database, sqlite


def pdf(pages=1, *, encrypt=False):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    if encrypt:
        writer.encrypt("synthetic-password")
    destination = io.BytesIO()
    writer.write(destination)
    return destination.getvalue()


def assert_response(response, status):
    assert response.status_code == status, response.text
    return response.json()


def link(client, route, name="Synthetic legal issuer", **fields):
    return client.post(route + "/issuer", json={"confirmed": True, **(fields or {"legal_name": name})})


def upload(client, route, data=None, name="synthetic.pdf"):
    return client.post(route + "/stage", files={"file": (name, pdf() if data is None else data, "application/pdf")})


def publication(receipt, day="2024-06-01", **changes):
    return {"channel": "exchange", "receipt": receipt, "source": "Synthetic exchange notice", "publication_date": day,
            "available_on": day, "effective_on": day, "reviewed": True, **changes}


def register(client, route, preview, label="FY2024 annual report (synthetic)", **fields):
    identity = {} if "series_id" in fields else {"filing": {"label": label, "document_type": "annual_report"}}
    return client.post(route + "/register", json={"upload_id": preview["upload_id"], "confirmed": True, **identity, **fields})


def parts(row):
    return row["filing"]["series_id"], row["filing"]["version"]


def client_for(repo, **options):
    return TestClient(create_app(repo.path, llm_settings=Settings(enabled=True, provider="mock"), **options),
                      client=("127.0.0.1", 50000))


@pytest.fixture
def setup(tmp_path):
    repo = Repository(tmp_path / "local.sqlite3")
    companies = demo_cases()[:3]
    repo.store(companies)
    cases = [f"/api/cases/{case_id(case)}/documents" for case in companies]
    storage = Path(str(repo.path) + ".documents")
    return repo, cases, storage


def test_register_download_restart_scope_correct_and_duplicate_preview(setup):
    repo, (route, _, _), storage = setup
    original = pdf(2)
    with client_for(repo) as client:
        assert assert_response(client.get(route), 200)["issuer"] is None
        assert_response(upload(client, route, original), 409)
        issuer = assert_response(link(client, route), 201)
        preview = assert_response(upload(client, route, original, "Audit report 2024.pdf"), 201)
        assert {"status": "staged", "byte_count": len(original), "page_count": 2,
                "sha256": hashlib.sha256(original).hexdigest()}.items() <= preview.items()
        assert preview["existing_registrations"] == []
        record = assert_response(register(client, route, preview, publication=publication("synthetic-1"),
                                          scope={"fiscal_end": "2024-03-31", "reporting_basis": "Consolidated"}), 201)
        series, version = parts(record)
        path = f"{route}/{series}/versions/{version}"
        assert record["issuer"] == issuer and record["filing"]["extraction_status"] == "pending"
        assert record["filing"]["scope"]["fiscal_end"] == "2024-03-31"
        assert list((storage / "staging").iterdir()) == []
        assert (storage / "originals" / f"{preview['sha256']}.pdf").read_bytes() == original
        duplicate = assert_response(upload(client, route, original, "Renamed original.pdf"), 201)
        assert duplicate["existing_registrations"] == [{"series_id": series, "version": version}]
        assert assert_response(register(client, route, duplicate), 409)["code"] == "filing_series_exists"
        assert assert_response(register(client, route, duplicate, series_id=series, supersedes=1, version_kind="revised"), 409)["code"] == "duplicate_filing"
        assert assert_response(client.delete(f"{route}/stage/{duplicate['upload_id']}"), 200) == {"status": "discarded"}
        correction = assert_response(client.post(path + "/scope", json={"confirmed": True, "scope": {
            "fiscal_end": "2024-03-31", "reporting_basis": "Both", "currency": "INR"}}), 200)
        assert [entry["reporting_basis"] for entry in correction["scope_history"]] == ["Consolidated", "Both"]
        assert correction["events"] == record["events"]
        assert correction["filing"]["sha256"] == record["filing"]["sha256"]
    with client_for(repo) as client:
        assert assert_response(client.get(path), 200)["filing"]["scope"]["review"] == 2
        content = client.get(path + "/original")
        assert content.status_code == 200 and content.content == original
        assert content.headers["content-disposition"].startswith("attachment;")
        assert content.headers["x-content-type-options"] == "nosniff" and content.headers["cache-control"] == "no-store"
        listing = assert_response(client.get(route), 200)
        assert parts({"filing": listing["filings"][0]["latest_registered"]}) == (series, 1)


@pytest.mark.parametrize(("kind", "code"), [
    ("empty", "empty_pdf"), ("text", "invalid_pdf_signature"), ("truncated", "malformed_pdf"),
    ("header_only", "malformed_pdf"), ("encrypted", "encrypted_pdf"), ("unsafe", "unsafe_pdf_filename"),
    ("reserved", "unsafe_pdf_filename"), ("size", "document_too_large"), ("request_size", "document_too_large"),
    ("pages", "pdf_page_limit"), ("wrong_media", "unsupported_upload"),
])
def test_reject_unsafe_incomplete_or_unsupported_uploads(setup, kind, code):
    repo, (route, _, _), base = setup
    payload = {"empty": b"", "text": b"This is not a PDF.", "truncated": pdf()[:-20],
               "header_only": b"%PDF-1.4\n%%EOF\n", "encrypted": pdf(encrypt=True),
               "pages": pdf(4), "size": b"a" * 2049, "request_size": b"a" * 50_000}.get(kind, pdf())
    with client_for(repo, document_limits=DocumentLimits(file_bytes=2048, max_pages=3)) as client:
        assert_response(link(client, route), 201)
        if kind == "wrong_media":
            response = client.post(route + "/stage", content=payload, headers={"Content-Type": "application/pdf"})
        else:
            name = "../escape.pdf" if kind == "unsafe" else "CON.pdf" if kind == "reserved" else "synthetic.pdf"
            response = upload(client, route, payload, name)
        status = 413 if kind in ("size", "request_size") else 415 if kind == "wrong_media" else 422
        assert assert_response(response, status)["code"] == code
    assert not list(base.rglob("*.part")) and not list(base.rglob("*.pdf"))


def test_incomplete_multipart_and_streamed_body_limit(setup):
    repo, (route, _, _), base = setup
    start = b'--test\r\nContent-Disposition: form-data; name="file"; filename="synthetic.pdf"\r\n\r\n'
    with client_for(repo, document_limits=DocumentLimits(file_bytes=2048)) as client:
        assert_response(link(client, route), 201)
        headers = {"Content-Type": "multipart/form-data; boundary=test"}
        assert assert_response(client.post(route + "/stage", headers=headers, content=start + pdf()), 400)["code"] == "invalid_multipart_upload"
        chunks = iter([start, pdf(), b"a" * 18_432, b"\r\n--test--\r\n"])
        assert assert_response(client.post(route + "/stage", headers=headers, content=chunks), 413)["code"] == "document_too_large"
    assert not list(base.rglob("*.part"))


def test_parser_deadline_and_unavailable_guard_fail_closed(setup, monkeypatch):
    import subprocess

    repo, (route, _, _), base = setup
    with client_for(repo) as client:
        assert_response(link(client, route), 201)
        with monkeypatch.context() as patch:
            def timeout(*args, **kwargs):
                assert kwargs["timeout"] == 12 and not kwargs["check"]
                assert "GROQ_API_KEY" not in kwargs["env"]
                raise subprocess.TimeoutExpired("synthetic isolated worker", kwargs["timeout"])
            patch.setattr(document_storage.subprocess, "run", timeout)
            assert assert_response(upload(client, route), 422)["code"] == "pdf_resource_limit"
        with monkeypatch.context() as patch:
            patch.setattr(document_storage.subprocess, "run", lambda *args, **kwargs:
                          subprocess.CompletedProcess([], 0, b'{"code": "pdf_validation_unavailable"}'))
            assert assert_response(upload(client, route), 503)["code"] == "pdf_validation_unavailable"
    assert not list(base.rglob("*.part"))


def test_multipart_disconnect_does_not_register_or_leave_partial_file(setup):
    import asyncio

    repo, (route, _, _), base = setup
    with client_for(repo) as client:
        assert_response(link(client, route), 201)
        app = client.app
        messages = []
        arrivals = iter([{"type": "http.request", "more_body": True, "body":
                          b'--test\r\nContent-Disposition: form-data; name="file"; filename="synthetic.pdf"\r\n\r\n' + b"a" * 1_100_000},
                         {"type": "http.disconnect"}])

        async def receive():
            return next(arrivals)

        async def send(message):
            messages.append(message)

        asyncio.run(app({"type": "http", "method": "POST", "path": route + "/stage", "query_string": b"",
                         "scheme": "http", "client": ("127.0.0.1", 50000), "server": ("localhost", 80),
                         "headers": [(b"host", b"localhost"), (b"content-type", b"multipart/form-data; boundary=test")]},
                        receive, send))
        assert messages[0]["status"] == 400
        assert b"invalid_multipart_upload" in messages[1]["body"]
    assert not list(base.rglob("*.part"))


def test_scope_access_and_composite_keys(setup):
    repo, (first, second, third), _ = setup
    with client_for(repo) as client:
        a = assert_response(link(client, first), 201)
        b = assert_response(link(client, second, "Different synthetic issuer"), 201)
        assert a["issuer_id"] != b["issuer_id"]
        reviewed = assert_response(link(client, third, related_case=first.split("/")[3]), 201)
        assert reviewed == a
        preview = assert_response(upload(client, first), 201)
        assert assert_response(register(client, third, preview), 410)["code"] == "document_stage_expired"
        record = assert_response(register(client, first, preview), 201)
        series, version = parts(record)
        assert client.get(f"{second}/{series}/versions/{version}").status_code == 404
        assert client.delete(f"{second}/{series}/versions/{version}").status_code == 404
        assert client.get(f"{third}/{series}/versions/{version}").json() == record
        assert assert_response(upload(client, second), 409)["code"] == "document_issuer_conflict"
        assert client.post(first + "/cleanup", headers={"Origin": "https://untrusted.example"}).status_code == 403
        assert client.get(first, headers={"Host": "untrusted.example"}).status_code == 400
        assert client.get(first, params={"limit": 51}).status_code == 422
    with TestClient(create_app(repo.path), client=("192.0.2.1", 9000)) as nonlocal_api:
        assert assert_response(nonlocal_api.get(first), 403)["code"] == "document_local_only"
    with closing(repo.connect()) as con, con:
        with pytest.raises(sqlite.IntegrityError):
            con.execute("INSERT INTO document_workspaces VALUES ('foreign')")
        with pytest.raises(sqlite.IntegrityError):
            con.execute("UPDATE filing_versions SET issuer_id=? WHERE series_id=?", (b["issuer_id"], series))
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []


def test_temporal_ledger_uses_dates_and_never_falls_back(setup):
    repo, (route, _, _), _ = setup
    with client_for(repo) as client:
        assert_response(link(client, route), 201)
        first = assert_response(register(client, route, assert_response(upload(client, route), 201),
                                         publication=publication("orig", effective_on="2024-05-25")), 201)
        series, _ = parts(first)
        def operative(day):
            return assert_response(client.get(f"{route}/{series}/operative", params={"as_of": day}), 200)
        assert operative("2024-05-28")["state"] == "not_available"
        assert operative("2024-06-01")["filing"]["version"] == 1
        stage = assert_response(upload(client, route, pdf(2)), 201)
        second = assert_response(register(client, route, stage, series_id=series, supersedes=1, version_kind="restated"), 201)
        assert second["filing"]["supersedes"] == 1
        assert operative("2024-06-01")["state"] == "publication_unknown"
        url = f"{route}/{series}/versions/2/events"
        def event(action, payload, **extra):
            return client.post(url, json={"action": action, "publication": payload, "confirmed": True, **extra})
        corrected = assert_response(event("publish", publication("restatement", "2024-07-01"),
                                          corrects_event=second["events"][0]["event_id"]), 200)
        assert operative("2024-06-15")["filing"]["version"] == 1
        newest = operative("2024-07-01")
        assert newest["state"] == "operative" and newest["filing"]["version"] == 2
        assert newest["filing"]["extraction_status"] == "pending"
        assert assert_response(event("publish", publication("restatement", "2024-07-01")), 409)["code"] == "duplicate_publication_receipt"
        assert assert_response(event("publish", publication("stale correction"),
                                     corrects_event=corrected["events"][0]["event_id"]), 409)["code"] == "invalid_event_correction"
        withdrawn = assert_response(event("withdraw", publication("withdrawal", "2024-08-01")), 200)
        assert operative("2024-08-15")["state"] == "withdrawn"
        assert operative("2024-08-15")["filing"]["version"] == 2
        assert_response(event("reinstate", publication("bad reinstatement", "2024-09-01"), withdrawal_event=first["events"][0]["event_id"]), 409)
        assert_response(event("reinstate", publication("reinstatement", "2024-09-01"), withdrawal_event=withdrawn["events"][-1]["event_id"]), 200)
        reinstated = operative("2024-09-01")
        assert reinstated["state"] == "operative" and reinstated["filing"]["sha256"] == second["filing"]["sha256"]
        assert assert_response(client.delete(f"{route}/{series}/versions/2"), 200)["status"] == "deleted"
        assert operative("2024-09-02")["state"] == "revoked"
        assert operative("2024-06-15")["filing"]["version"] == 1


def test_conflicting_publication_and_financial_scope(setup):
    repo, (route, _, _), _ = setup
    with client_for(repo) as client:
        assert_response(link(client, route), 201)
        first = assert_response(register(client, route, assert_response(upload(client, route), 201),
                                         scope={"fiscal_end": "2024-03-31"}, publication=publication("first")), 201)
        series, _ = parts(first)
        staged = assert_response(upload(client, route, pdf(2)), 201)
        kwargs = dict(series_id=series, supersedes=1, version_kind="corrigendum")
        assert assert_response(register(client, route, staged, **kwargs, scope={"fiscal_end": "2025-03-31"}), 409)["code"] == "incompatible_filing_period"
        assert_response(register(client, route, staged, **kwargs, publication=publication("same day")), 201)
        assert assert_response(client.get(f"{route}/{series}/operative?as_of=2024-06-01"), 200)["state"] == "ambiguous_chronology"
        stage = assert_response(upload(client, route, pdf(3)), 201)
        assert assert_response(register(client, route, stage, **kwargs), 409)["code"] == "conflicting_filing_version"
        assert client.get(f"{route}/{series}/operative?as_of=1717200000").status_code == 422


def test_review_required_and_prospectus_without_annual_scope(setup):
    repo, (route, _, _), _ = setup
    with client_for(repo) as client:
        for confirmation in ({}, {"confirmed": False}, {"confirmed": 1}):
            assert client.post(route + "/issuer", json={"legal_name": "Synthetic", **confirmation}).status_code == 422
        assert_response(link(client, route), 201)
        staged = assert_response(upload(client, route), 201)
        candidate = {"confirmed": True, "upload_id": staged["upload_id"], "filing": {"document_type": "fake-report", "label": "Synthetic"}}
        assert client.post(route + "/register", json=candidate).status_code == 422
        candidate["filing"]["document_type"] = "rhp"
        assert client.post(route + "/register", json={**candidate, "publication": {"reviewed": True}}).status_code == 422
        record = assert_response(client.post(route + "/register", json=candidate), 201)
        assert record["filing"]["scope"]["fiscal_end"] is None and record["filing"]["scope"]["reporting_basis"] is None
        assert record["events"][0]["publication_date"] is None
        assert record["events"][0]["available_on"] is None


def test_modified_or_missing_original_never_downloads_as_verified(setup):
    repo, (route, _, _), base = setup
    with client_for(repo) as client:
        assert_response(link(client, route), 201)
        record = assert_response(register(client, route, assert_response(upload(client, route), 201)), 201)
        series, version = parts(record)
        path = base / "originals" / (record["filing"]["sha256"] + ".pdf")
        download = f"{route}/{series}/versions/{version}/original"
        data = path.read_bytes()
        path.write_bytes(b"x" + data[1:])
        assert assert_response(client.get(download), 503)["code"] == "document_storage_unavailable"
        path.unlink()
        assert assert_response(client.get(download), 503)["code"] == "document_storage_unavailable"


def test_concurrent_stage_and_registration_do_not_create_duplicate_blob(setup):
    repo, (route, _, _), base = setup
    original = pdf()
    with client_for(repo) as client, ThreadPoolExecutor(2) as workers:
        assert_response(link(client, route), 201)
        previews = [assert_response(result, 201) for result in workers.map(lambda _: upload(client, route, original), range(2))]
        assert previews[0]["upload_id"] != previews[1]["upload_id"]
        responses = list(workers.map(lambda preview: register(client, route, preview), previews))
        assert sorted(response.status_code for response in responses) == [201, 409]
        assert len(list((base / "originals").glob("*.pdf"))) == 1
        assert len(assert_response(client.get(route), 200)["filings"]) == 1


def test_storage_failure_and_interrupted_registration_are_recoverable(setup, monkeypatch):
    repo, (route, _, _), base = setup
    with client_for(repo) as client:
        assert_response(link(client, route), 201)
        with monkeypatch.context() as patch:
            def write_error(*args):
                raise OSError("synthetic private path should never be sent")
            patch.setattr(document_storage, "inspect_pdf", write_error)
            failure = upload(client, route)
            assert assert_response(failure, 503)["code"] == "document_storage_unavailable"
            assert "synthetic private path" not in failure.text
        assert not list(base.rglob("*.part"))
        staged = assert_response(upload(client, route), 201)
        with closing(repo.connect()) as con, con:
            con.execute("""CREATE TRIGGER abort_registration BEFORE DELETE ON document_uploads
                BEGIN SELECT RAISE(ABORT, 'Synthetic interruption'); END""")
        assert assert_response(register(client, route, staged), 503)["code"] == "document_storage_unavailable"
        assert assert_response(client.get(route), 200)["filings"] == []
        assert len(list(base.rglob("*.part"))) == 1
        assert len(list(base.rglob("*.pdf"))) == 1
        with closing(repo.connect()) as con, con:
            con.execute("DROP TRIGGER abort_registration")
        recovered = assert_response(client.post(route + "/cleanup"), 200)
        assert recovered["originals_removed"] == 1 and not list(base.rglob("*.pdf"))
        assert_response(register(client, route, staged), 201)
        assert len(list(base.rglob("*.pdf"))) == 1 and not list(base.rglob("*.part"))


def test_expiration_and_orphan_stage_cleanup(setup):
    repo, (route, _, _), base = setup
    with client_for(repo, document_limits=DocumentLimits(stage_seconds=60)) as client:
        assert_response(link(client, route), 201)
        staged = assert_response(upload(client, route), 201)
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_uploads SET expires_at=0 WHERE upload_id=?", (staged["upload_id"],))
        orphan = base / "staging" / ("0" * 32 + ".part")
        orphan.write_bytes(b"Interrupted synthetic staging")
        os.utime(orphan, (time.time() - 180, time.time() - 180))
        assert assert_response(register(client, route, staged), 410)["code"] == "document_stage_expired"
        assert assert_response(client.post(route + "/cleanup"), 200) == {
            "expired_uploads": 1, "originals_removed": 0, "temporary_files_removed": 1,
        }
        assert not list(base.rglob("*.part"))


def test_delete_shared_content_revoke_and_retry_physical_cleanup(setup, monkeypatch):
    repo, (route, _, _), base = setup
    with client_for(repo) as client:
        assert_response(link(client, route), 201)
        def registered(title, receipt):
            return assert_response(register(client, route, assert_response(upload(client, route), 201), title,
                                             publication=publication(receipt)), 201)
        one, two = registered("Synthetic filing one", "one"), registered("Synthetic filing two", "two")
        first, second = [f"{route}/{series}/versions/{version}" for series, version in (parts(one), parts(two))]
        assert assert_response(client.delete(first), 200)["original"] == "retained_for_other_filing"
        assert client.get(first + "/original").status_code == 404
        assert client.get(second + "/original").content == pdf()
        active_remove = document_storage.DocumentStorage.remove
        with monkeypatch.context() as patch:
            patch.setattr(document_storage.DocumentStorage, "remove", staticmethod(lambda path: False if path.suffix == ".pdf" else active_remove(path)))
            assert assert_response(client.delete(second), 200)["original"] == "cleanup_pending"
        assert client.get(second + "/original").status_code == 404 and list(base.rglob("*.pdf"))
        metadata = assert_response(client.get(second), 200)
        assert metadata["filing"]["status"] == "deleted" and metadata["filing"]["display_filename"] is None
        assert metadata["events"][0]["source"] is None and metadata["events"][0]["receipt"] is None
        assert assert_response(client.post(route + "/cleanup"), 200)["originals_removed"] == 1
        assert not list(base.rglob("*.pdf"))


def schema_v2(path):
    with closing(sqlite.connect(path)) as con, con:
        for statement in SCHEMA + REPORT_SCHEMA:
            con.execute(statement)
        for version in (1, 2):
            con.execute("INSERT INTO schema_migrations (version, description) VALUES (?, 'Synthetic migration fixture')", (version,))
        con.execute("PRAGMA user_version=2")
    return Repository(path)


def protected_rows(repo):
    tables = ("companies", "financial_statements", "period_revisions", "digit_samples", "ai_reports", "ai_report_leases")
    with closing(repo.connect()) as con:
        return {table: sorted(tuple(row) for row in con.execute(f"SELECT * FROM {table}")) for table in tables}


def test_explicit_v3_migration_backup_wal_rollback_and_saved_report_parity(tmp_path, monkeypatch):
    repo = schema_v2(tmp_path / "financials.sqlite3")
    company = demo_cases()[0]
    key = case_id(company)
    route = f"/api/cases/{key}"
    params = {"synthetic": False, "series": company.statements[0].series, "start": 2025, "end": 2026}
    with closing(repo.connect()) as reader:
        reader.execute("BEGIN")
        assert reader.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 0
        repo.store([company])
        current = repo.get(key)
        statement = current.statements[0]
        changed = statement.model_copy(update={"amounts": {**statement.amounts, "revenue": statement.amounts["revenue"] + 1}})
        repo.store([current.model_copy(update={"statements": [changed], "samples": [], "sample": None})], merge=True, replace=True)
        expected_analysis = analyze(repo.get(key))
        with client_for(repo) as client:
            assert assert_response(client.get(route + "/documents"), 409)["code"] == "document_migration_required"
            created = assert_response(client.post(route + "/ai-brief", json={**params, "consent": False}), 200)
            report_route = f"{route}/ai-reports/{created['report']['id']}?synthetic=false"
            report = assert_response(client.get(report_route), 200)
        assert Path(str(repo.path) + "-wal").stat().st_size > 0
        expected_rows = protected_rows(repo)
        assert expected_rows["ai_reports"] and expected_rows["period_revisions"]
        with monkeypatch.context() as patch:
            patch.setattr(store, "DOCUMENT_SCHEMA", (*store.DOCUMENT_SCHEMA, "invalid final statement"))
            with pytest.raises(DatabaseError, match="migration rolled back"):
                repo.migrate_documents()
        assert protected_rows(repo) == expected_rows
        with closing(repo.connect()) as con:
            assert con.execute("PRAGMA user_version").fetchone()[0] == 2
            assert not DOCUMENT_TABLES & {row[0] for row in con.execute("SELECT name FROM sqlite_schema")}
        pre_failure, = tmp_path.glob("*.pre-v3-*.sqlite3")
        assert protected_rows(Repository(pre_failure)) == expected_rows
        backup = repo.migrate_documents()
        assert backup != pre_failure and protected_rows(Repository(backup)) == expected_rows
        assert repo.migrate_documents() is None
    restored = Repository(backup_database(backup, tmp_path / "restored.sqlite3"))
    assert protected_rows(restored) == expected_rows == protected_rows(repo)
    for copy, version in [(restored, 2), (repo, 3)]:
        with closing(copy.connect()) as con:
            assert con.execute("PRAGMA user_version").fetchone()[0] == version
            assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not con.execute("PRAGMA foreign_key_check").fetchall()
        assert analyze(copy.get(key)) == expected_analysis
        with client_for(copy) as client:
            assert assert_response(client.get(report_route), 200) == report
    with client_for(repo) as client:
        assert assert_response(client.get(route + "/documents"), 200)["filings"] == []
