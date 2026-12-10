"""Synthetic PDFs and isolated registry databases for native extraction validation."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import subprocess
import shutil
import sys
from threading import Event, Thread
import time

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend import document_extraction, store
from backend.document_extraction import DocumentExtraction, ExtractionStopped
from backend.document_storage import DocumentLimits
from backend.document_store import DocumentStore
from backend.extraction_contracts import WorkerPage
from backend.store_schema import DatabaseError, backup_database
from test_document_registry import assert_response, client_for, link, parts, protected_rows, publication, register, schema_v2, setup, upload


ANCHOR = "Net cash flow from operating activities (22,245.60)"


def source_pdf():
    writer = PdfWriter()
    first = writer.add_blank_page(width=500, height=150)
    first[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): DictionaryObject({
            NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })})
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 90 Td (" + ANCHOR.replace("(", "\\(").replace(")", "\\)").encode() + b") Tj ET")
    first[NameObject("/Contents")] = writer._add_object(stream)
    writer.add_blank_page(width=500, height=150)
    image_page = writer.add_blank_page(width=500, height=150)
    # An image resource without a text stream exercises the conservative scan hint.
    image_page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject({
        NameObject("/Im0"): DictionaryObject({NameObject("/Subtype"): NameObject("/Image")}),
    })})
    writer.set_page_label(0, 2, style="/D", prefix="F-", start=7)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def create_filing(client, route, data=None, **metadata):
    assert_response(link(client, route), 201)
    preview = assert_response(upload(client, route, data or source_pdf()), 201)
    filing = assert_response(register(client, route, preview, **metadata), 201)
    series, version = parts(filing)
    return f"{route}/{series}/versions/{version}", series, version


def finished(client, url, generation):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        row = next(row for row in assert_response(client.get(url), 200) if row["id"] == generation)
        if row["state"] not in {"running", "queued"}:
            return row
        time.sleep(0.05)
    pytest.fail("Extraction worker did not finish")


def test_native_generation_provenance_review_retry_and_revocation(setup):
    repo, (case, other, _), storage = setup
    with client_for(repo) as client:
        filing, series, number = create_filing(client, case, publication=publication("original"))
        assert_response(link(client, other, "Other synthetic issuer"), 201)
        url = filing + "/extractions"
        assert assert_response(client.get(url), 200) == []
        job = assert_response(client.post(url), 202)
        assert assert_response(client.post(url), 202)["id"] == job["id"]
        result = finished(client, url, job["id"])
        assert result["state"] == "completed" and result["manifest_sha256"] and not result["active"]
        assert (result["processed"], result["text_pages"], result["empty_pages"], result["scan_pages"]) == (3, 1, 1, 1)
        assert result["coverage"] == pytest.approx(1/3)
        assert result["config"]["normalization"] == "line-endings-v1"
        assert assert_response(client.get(url + f"/{job['id']}"), 200) == result
        listing = url + f"/{job['id']}/pages"
        first_page = assert_response(client.get(listing + "?limit=2"), 200)
        assert first_page["next_after"] == 2 and [p["status"] for p in first_page["pages"]] == ["native", "empty"]
        assert assert_response(client.get(listing + "?after=2"), 200)["pages"][0]["status"] == "suspected_scan"
        assert client.get(listing + "?limit=101").status_code == 422
        assert result["sha256"] == sha256(source_pdf()).hexdigest()
        page_url = url + f"/{job['id']}/pages/1"
        page = assert_response(client.get(page_url), 200)
        assert (page["page_index"], page["page_number"], page["pdf_label"]) == (0, 1, "F-7")
        assert ANCHOR in page["text"] and page["normalized_text"] == page["text"]
        assert page["content_sha256"] == sha256(page["text"].encode()).hexdigest()
        assert page["sha256"] == result["sha256"] and page["generation_id"] == job["id"]
        assert client.get(f"{other}/{series}/versions/{number}/extractions/{job['id']}/pages/1").status_code == 404
        activate = url + f"/{job['id']}/activate"
        assert client.post(activate + "?reviewed=false").status_code == 422
        assert assert_response(client.post(activate + "?reviewed=true"), 200)["active"]
        assert assert_response(client.get(filing), 200)["filing"]["extraction_status"] == "active"
        successor = assert_response(register(client, case, assert_response(upload(client, case), 201),
            series_id=series, supersedes=1, version_kind="revised", publication=publication("revision", "2024-07-01")), 201)
        assert successor["filing"]["version"] == 2
        operative = f"{case}/{series}/operative"
        earlier = assert_response(client.get(operative + "?as_of=2024-06-01"), 200)["filing"]
        newer = assert_response(client.get(operative + "?as_of=2024-07-01"), 200)["filing"]
        assert (earlier["version"], earlier["extraction_status"]) == (1, "active")
        assert (newer["version"], newer["extraction_status"]) == (2, "pending")
        assert client.get(f"{case}/{series}/versions/2/extractions/{job['id']}/pages/1").status_code == 404
        assert assert_response(client.post(url), 202)["id"] == job["id"]
        path = storage / "originals" / (job["sha256"] + ".pdf")
        data = path.read_bytes()
        path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        second = assert_response(client.post(url + "?reextract=true"), 202)
        assert second["id"] != job["id"]
        failed = finished(client, url, second["id"])
        assert failed["state"] == "failed" and failed["error_code"] == "original_mismatch"
        assert failed["unprocessed_pages"] == 3
        assert assert_response(client.get(page_url), 409)["code"] == "extraction_original_mismatch"
        assert assert_response(client.get(filing), 200)["filing"]["extraction_status"] == "active"
        assert client.post(url + f"/{second['id']}/activate?reviewed=true").status_code == 409
        path.unlink()
        assert assert_response(client.get(page_url), 409)["code"] == "extraction_original_mismatch"
        path.write_bytes(data)
        assert assert_response(client.get(page_url), 200) == page
        assert_response(client.delete(filing), 200)
        assert client.get(page_url).status_code == 404
        with closing(repo.connect()) as con:
            assert con.execute("SELECT COUNT(*) FROM document_extraction_pages").fetchone()[0] == 0


def test_durable_queue_cancel_and_lease_recovery(setup):
    repo, (route, _, _), _ = setup
    with client_for(repo) as client:
        _, series, filing_version = create_filing(client, route)
    owner = route.split("/")[3]
    worker = DocumentExtraction(DocumentStore(repo, DocumentLimits()))
    args = (owner, series, filing_version)
    contender = DocumentExtraction(DocumentStore(store.Repository(repo.path), DocumentLimits()))
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(instance.enqueue, *args) for instance in (worker, contender)]
        first, duplicate = [request.result() for request in requests]
    assert first["id"] == duplicate["id"]
    assert worker.enqueue(*args)["id"] == first["id"]
    assert worker.cancel(*args, first["id"])["state"] == "cancelled"
    second = worker.enqueue(*args, reextract=True)
    assert worker._claim()["id"] == second["id"]
    refreshed = DocumentExtraction(DocumentStore(store.Repository(repo.path), DocumentLimits()))
    assert refreshed._claim() is None
    with closing(repo.connect()) as con, con:
        con.execute("UPDATE document_extractions SET lease_until=? WHERE id=?", (int(time.time())-1, second["id"]))
    assert refreshed._claim() is None
    assert next(row for row in refreshed.list(*args) if row["id"] == second["id"])["error_code"] == "interrupted"
    assert refreshed.enqueue(*args, reextract=True)["id"] != second["id"]


def test_reextract_preserves_active_generation_and_rejects_corrupt_manifest(setup):
    repo, (case, _, _), _ = setup
    with client_for(repo) as client:
        filing, _, _ = create_filing(client, case)
        url = filing + "/extractions"
        first = assert_response(client.post(url), 202)["id"]
        finished(client, url, first)
        assert_response(client.post(f"{url}/{first}/activate?reviewed=true"), 200)
        second = assert_response(client.post(url + "?reextract=true"), 202)["id"]
        finished(client, url, second)
        assert assert_response(client.get(f"{url}/{first}"), 200)["active"]
        assert not assert_response(client.get(f"{url}/{second}"), 200)["active"]
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_extraction_pages SET text='changed' WHERE generation_id=? AND page_index=0", (second,))
        activate = f"{url}/{second}/activate?reviewed=true"
        assert assert_response(client.post(activate), 409)["code"] == "extraction_page_mismatch"
        with closing(repo.connect()) as con, con:
            con.execute("""UPDATE document_extraction_pages SET text=(SELECT text FROM document_extraction_pages
                WHERE generation_id=? AND page_index=0) WHERE generation_id=? AND page_index=0""", (first, second))
            con.execute("UPDATE document_extraction_pages SET page_index=3 WHERE generation_id=? AND page_index=2", (second,))
        assert assert_response(client.post(activate), 409)["code"] == "extraction_manifest_mismatch"
        assert assert_response(client.get(f"{url}/{first}"), 200)["active"]
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_extraction_pages SET page_index=2 WHERE generation_id=? AND page_index=3", (second,))
        assert assert_response(client.post(activate), 200)["active"]
        assert not assert_response(client.get(f"{url}/{first}"), 200)["active"]


def test_running_cancel_terminates_child_without_provider_environment(setup, monkeypatch):
    repo, (route, _, _), _ = setup
    with client_for(repo) as client:
        _, series, filing_version = create_filing(client, route)
    args = (route.split("/")[3], series, filing_version)
    worker = DocumentExtraction(DocumentStore(repo, DocumentLimits()))
    queued = worker.enqueue(*args)
    job = worker._claim()
    ready = Event()
    children = []
    launch = subprocess.Popen

    def delayed_child(command, **options):
        assert "GROQ_API_KEY" not in options["env"]
        child = launch([sys.executable, "-I", "-c", "import time; time.sleep(60)"], **options)
        children.append(child)
        ready.set()
        return child

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-secret-for-env-check")
    monkeypatch.setattr(document_extraction.subprocess, "Popen", delayed_child)
    thread = Thread(target=worker._run, args=(job,))
    thread.start()
    try:
        assert ready.wait(10)
        assert worker.cancel(*args, queued["id"])["error_code"] == "cancel_requested"
    finally:
        worker.stop.set()
        thread.join(15)
    assert not thread.is_alive() and children[0].poll() is not None
    assert worker.list(*args)[0]["state"] == "cancelled"
    retry = worker.enqueue(*args, reextract=True)
    assert worker._claim()["id"] == retry["id"]
    worker.store.delete(*args)
    late = WorkerPage(page_index=0, pdf_label=None, status="native", text=ANCHOR, warnings=[],
                      processed_at="2026-01-01T00:00:00Z", elapsed_ms=1)
    with pytest.raises(ExtractionStopped):
        worker._save_pages(retry["id"], [late])
    with closing(repo.connect()) as con:
        assert con.execute("SELECT count(*) FROM document_extraction_pages").fetchone()[0] == 0


def test_explicit_v4_wal_restore_rollback_and_v3_registry(tmp_path, setup, monkeypatch):
    original, _, _ = setup
    old = schema_v2(tmp_path / "legacy.sqlite3")
    old.store(original.list())
    old.migrate_documents()
    company = old.list()[0]
    case_route = f"/api/cases/{store.case_id(company)}"
    case = f"{case_route}/documents"
    scope = {"synthetic": False, "series": company.statements[0].series, "start": 2025, "end": 2026}
    with closing(old.connect()) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM companies").fetchone()
        with client_for(old) as client:
            report_id = assert_response(client.post(case_route + "/ai-brief", json={**scope, "consent": False}), 200)["report"]["id"]
            report_url = f"{case_route}/ai-reports/{report_id}"
            report = assert_response(client.get(report_url, params={"synthetic": False}), 200)
            filing, _, _ = create_filing(client, case, publication=publication("synthetic-v3"))
            status = assert_response(client.get(filing + "/extractions"), 409)
            assert status["code"] == "extraction_migration_required"
            registered = assert_response(client.get(filing), 200)
        original_financial = protected_rows(old)
        with monkeypatch.context() as patch:
            patch.setattr(store, "EXTRACTION_SCHEMA", (*store.EXTRACTION_SCHEMA, "invalid final DDL"))
            with pytest.raises(DatabaseError, match="rolled back"):
                old.migrate_extractions()
        with closing(old.connect()) as con:
            assert con.execute("PRAGMA user_version").fetchone()[0] == 3
            assert not con.execute("SELECT name FROM sqlite_schema WHERE name='document_extractions'").fetchone()
        backup = old.migrate_extractions()
        assert old.migrate_extractions() is None
    restored = store.Repository(backup_database(backup, tmp_path / "restored.sqlite3"))
    shutil.copytree(str(old.path) + ".documents/originals", str(restored.path) + ".documents/originals")
    assert protected_rows(old) == protected_rows(restored) == original_financial
    for repo, schema in [(old, 4), (restored, 3)]:
        with closing(repo.connect()) as con:
            assert con.execute("PRAGMA user_version").fetchone()[0] == schema
            assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not con.execute("PRAGMA foreign_key_check").fetchall()
        with client_for(repo) as client:
            assert assert_response(client.get(filing), 200) == registered
            assert client.get(filing + "/original").content == source_pdf()
            assert assert_response(client.get(report_url, params={"synthetic": False}), 200) == report
