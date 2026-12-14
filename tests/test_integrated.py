"""Phase 2.4 synthetic scoped controls. The transport uses strictly local fixtures."""
from hashlib import sha256
from io import BytesIO
from datetime import date
from contextlib import closing
import json
import re

import httpx
import pytest
from pypdf import PdfReader

from backend.integrated_synthesis import validate
from backend.providers import GROQ_URL, GroqProvider, Settings
from backend.store import Repository
from backend.store_schema import DatabaseError, backup_database, sqlite
from test_document_extraction import create_filing
from test_document_hosted import client_for, consent, reply
from test_document_investigation import KAM, TEXT
from test_document_registry import assert_response, publication, setup  # noqa: F401
from test_document_structure import activated, synthetic_source


D1 = {"synthetic": True, "series": "Consolidated:INR", "start": 2024, "end": 2026}
SETTINGS = Settings(enabled=True, api_key="test-integrated-injected", retries=4)


def integrated_fixture(client, repo, case):
    key = case.split("/")[-2]
    item = repo.get(key)
    year = item.statements[0].fiscal_year
    interval = {"fiscal_start": date(year-1, 4, 1), "fiscal_end": date(year, 3, 31)}
    item.statements[0] = item.statements[0].model_copy(update=interval)
    with closing(repo.connect()) as con, con:
        # Fixture contents are synthetic and initialized before any source is reviewed.
        row = con.execute("SELECT payload FROM financial_statements WHERE case_id=? AND fiscal_year=?", (key, year)).fetchone()
        payload = json.loads(row[0]) | {k: v.isoformat() for k, v in interval.items()}
        con.execute("UPDATE financial_statements SET payload=? WHERE case_id=? AND fiscal_year=?",
                    (json.dumps(payload), key, year))
    filing_scope = {"reporting_basis": "Consolidated", "currency": "INR"} | {k: v.isoformat() for k, v in interval.items()}
    excerpt = TEXT.replace("Standalone", "Consolidated").replace("2024", str(year))
    filing, series, _ = create_filing(client, case, synthetic_source(excerpt), scope=filing_scope,
                                      publication=publication("synthetic-integrated", day=f"{year}-06-01"))
    extraction = activated(client, filing)
    assert_response(client.post(extraction + "/structure"), 200)
    assert_response(client.post(case + "/" + series + "/lexical/prepare", json={"mode": "filing_inspection", "version": 1}), 200)
    return filing, {**D1, "synthetic": False, "start": year-1, "end": year, "filing": {"series_id": series, "version": 1}}


def test_source_only_versioning_restart_pdf_and_erasure(setup):
    repo, (case, foreign, _), _ = setup
    root = case + "/integrated"
    with client_for(repo, llm_settings=Settings()) as client:
        run = assert_response(client.post(root + "/prepare", json=D1), 200)
        assert run["financial"]["synthetic"] and run["state"] == "financial_only"
        save = {"scope": D1, "fingerprint": run["fingerprint"], "confirmed": True}
        assert client.post(root + "/reports", json=save).status_code == 409
    repo.migrate_integrated()
    with client_for(repo, llm_settings=Settings()) as client:
        version = assert_response(client.post(root + "/reports", json=save), 200)
        first = version["report"]["id"]
        assert version["delivery"] == "created"
        reused = assert_response(client.post(root + "/reports", json=save), 200)
        assert reused["report"]["id"] == first and reused["delivery"] == "reused"
        assert client.get(foreign + "/integrated/reports/" + first).status_code == 404
        assert client.post(root + "/reports/" + first + "/pdf", json={}).status_code == 422
        pdf = client.post(root + "/reports/" + first + "/pdf", json={"confirmed": True})
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
        pages = PdfReader(BytesIO(pdf.content)).pages
        assert len(pages) > 2 and all(float(page.mediabox.height) > 830 for page in pages)
        texts = "\n".join(page.extract_text() for page in pages)
        assert "Vantara Infrastructure" in texts and "FAL Beneish M-Score" in texts and "Responsible use" in texts
        assert "Value and unit" in texts and "crore INR" in texts
        assert re.search(r"\d[\d,.]*%\s+FY\d{4}\.", texts)
        assert re.search(r"\d[\d,.]* pp\s+FY\d{4}\.", texts)
        newer = assert_response(client.post(root + "/reports", json={**save, "regenerate": True}), 200)["report"]
        assert newer["predecessor"] == first and newer["version"] == 2
    with client_for(repo, llm_settings=Settings()) as client:
        assert len(assert_response(client.get(root + "/reports"), 200)) == 2
        assert assert_response(client.get(root + "/reports/" + first), 200)["evidence"]["fingerprint"] == run["fingerprint"]
        erased = assert_response(client.post(root + "/reports/" + first + "/erase", json={"confirmed": True}), 200)
        assert erased["report"]["state"] == "erased" and erased["evidence"] is None
        assert client.post(root + "/reports/" + first + "/pdf", json={"confirmed": True}).status_code == 409


def test_integrated_scope_selection_and_injected_transport(setup):
    repo, (case, foreign, _), _ = setup
    repo.migrate_integrated()
    root = case + "/integrated"
    sent = []
    invalid_response = False

    def dispatch(request):
        assert str(request.url) == GROQ_URL
        sent.append(request.content)
        wire = json.loads(request.content)
        assert wire["reasoning_effort"] == "low" and wire["max_completion_tokens"] == SETTINGS.completion_limit
        packet = json.loads(wire["messages"][1]["content"])
        assert any(KAM in item["excerpt"] for item in packet["documentary"])
        assert all("file" not in item for item in packet["financial"])
        if invalid_response:
            return reply(request, '{"claims":[{"kind":"relationship","relation":"context","text":"Could this explain the cited movement?","evidence_ids":["D4-OUTCOME"]}]}')
        return reply(request, json.dumps({"claims": [{
            "kind": "relationship", "relation": "context",
            "text": "Could the cited auditor context inform a review of the cited financial measure?",
            "evidence_ids": [packet["financial"][0]["id"], packet["documentary"][0]["id"]],
        }]}))

    provider = GroqProvider(SETTINGS, transport=httpx.MockTransport(dispatch))
    with client_for(repo, llm_settings=SETTINGS, integrated_hosted=True, integrated_provider=provider) as client:
        filing, scope = integrated_fixture(client, repo, case)
        prepare = assert_response(client.post(root + "/prepare", json=scope), 200)
        assert prepare["state"] == "integrated" and prepare["relationship_status"] == "not_evaluated"
        assert prepare["documents"][0]["scope"]["reporting_basis"] == "Consolidated"
        foreign_result = client.post(foreign + "/integrated/prepare", json=scope)
        assert foreign_result.status_code in (404, 409) and "documents" not in foreign_result.json()
        assert client.post(root + "/prepare", json={**scope, "synthetic": True}).status_code == 422
        assert client.post(root + "/prepare", json={**scope, "start": 2024, "end": 2025}).status_code == 409
        historical = {**scope, "filing": {"series_id": scope["filing"]["series_id"], "as_of": "2026-07-01"}}
        assert client.post(root + "/prepare", json=historical).json()["code"] == "integrated_financial_asof_unverified"
        wire = assert_response(client.post(root + "/synthesis/preview", json=scope), 200)
        approval = {**consent(wire), "fingerprint": wire["fingerprint"], "store_draft": True}
        assert sha256(wire["outbound_json"].encode()).hexdigest() == wire["body_sha256"]
        assert client.post(root + "/synthesis", json={**approval, "body_sha256": "f" * 64}).status_code == 409
        result = assert_response(client.post(root + "/synthesis", json=approval), 200)["saved"]
        assert result["mode"] == "injected_review_required" and len(sent) == 1
        assert sent[0] == wire["outbound_json"].encode()
        assert client.post(root + "/synthesis", json=approval).status_code == 409
        fresh = assert_response(client.post(root + "/synthesis/preview", json=scope), 200)
        reused = assert_response(client.post(root + "/synthesis", json={**consent(fresh), "fingerprint": fresh["fingerprint"]}), 200)["saved"]
        assert reused["delivery"] == "reused" and len(sent) == 1
        invalid_response = True
        fresh = assert_response(client.post(root + "/synthesis/preview", json=scope), 200)
        failed = assert_response(client.post(root + "/synthesis", json={**consent(fresh), "fingerprint": fresh["fingerprint"],
                                   "store_draft": True, "regenerate": True}), 200)["synthesis"]
        assert failed["mode"] == "source_only_fallback" and not failed["claims"]
        assert len(assert_response(client.get(root + "/reports"), 200)) == 1 and len(sent) == 2
        report = root + "/reports/" + result["report"]["id"]
        ids = result["claims"][0]["evidence_ids"]
        review = {"claim_index": 0, "confirmed": True, "decision": "source_checked",
                  "reviewer": "Synthetic operator", "rationale": "Inspected the cited synthetic sources.", "supporting_ids": ids}
        assert assert_response(client.post(report + "/reviews", json=review), 200)["reviews"][0]["decision"] == "source_checked"
        assert assert_response(client.post(report + "/reviews", json={**review, "decision": "rejected"}), 200)["claims"] == [None]
        assert client.post(report + "/reviews", json=review).status_code == 409
        assert assert_response(client.delete(filing), 200)
        stale = assert_response(client.get(report), 200)
        assert stale["report"]["state"] == "stale_or_withheld" and stale["claims"] == [] and stale["reviews"] == []
        assert stale["evidence"] is None and len(sent) == 2


def test_integrated_source_revocation_during_transport(setup):
    repo, (case, _, _), _ = setup
    repo.migrate_integrated()
    root = case + "/integrated"

    def dispatch(request):
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE filing_versions SET deleted_at='2026-12-01T00:00:00Z',display_filename=NULL")
        return reply(request, '{"claims":[]}')

    provider = GroqProvider(SETTINGS, transport=httpx.MockTransport(dispatch))
    with client_for(repo, llm_settings=SETTINGS, integrated_hosted=True, integrated_provider=provider) as client:
        _, scope = integrated_fixture(client, repo, case)
        wire = assert_response(client.post(root + "/synthesis/preview", json=scope), 200)
        approval = {**consent(wire), "fingerprint": wire["fingerprint"], "store_draft": True}
        assert client.post(root + "/synthesis", json=approval).status_code in (404, 409)
        assert client.post(root + "/synthesis", json=approval).status_code == 409
        assert assert_response(client.get(root + "/reports"), 200) == []


PACKET = {"financial": [{"id": "FY2025.REC"}, {"id": "FY2026.REC"}, {"id": "FY2026.PAT"}],
          "documentary": [{"id": "DOC-A"}, {"id": "DOC-B"}],
          "trends": [{"earlier": "FY2025.REC", "later": "FY2026.REC", "direction": "up"}]}
LEAD = {"kind": "relationship", "text": "Could the timing of the events explain the divergence?",
        "evidence_ids": ["FY2026.REC", "DOC-A"], "relation": "potential_mitigation"}


@pytest.mark.parametrize("updates", [
    {"evidence_ids": ["D4-OUTCOME", "FY2026.REC"]},
    {"evidence_ids": ["DOC-A", "DOC-A"]},
    {"evidence_ids": ["DOC-A", "DOC-B"]},
    {"text": "Could receivables have risen by 15 percent?"},
    {"text": "The management forecast establishes that the project failed."},
    {"text": "The auditor gave a separate opinion."},
    {"text": "Could the cited audit matter prove fraud?"},
    {"text": "Could this establish illegal conduct?"},
    {"kind": "trend", "relation": "down", "evidence_ids": ["FY2025.REC", "FY2026.REC"]},
    {"kind": "trend", "relation": "up", "evidence_ids": ["FY2026.REC", "FY2026.PAT"]},
    {"kind": "trend", "relation": "up", "evidence_ids": ["FY2026.REC", "FY2025.REC"]},
    {"kind": "trend", "relation": "up", "evidence_ids": ["FY2024.REC", "FY2026.REC"]},
    {"extra": "unsupported"},
])
def test_invalid_synthesis_claim_fails_closed(updates):
    with pytest.raises(ValueError):
        validate(json.dumps({"claims": [LEAD | updates]}), PACKET)


def test_bounded_synthesis_keeps_hypotheses_and_allows_abstention():
    verified = validate(json.dumps({"claims": [LEAD, {"kind": "trend", "text": "What explains the cited trend?",
        "evidence_ids": ["FY2025.REC", "FY2026.REC"], "relation": "up"}]}), PACKET)
    assert verified[0].relation == "potential_mitigation"
    assert verified[1].relation == "up"
    assert validate('{"claims":[]}', PACKET) == []


def test_explicit_migration_backup_rollback_and_independent_restore(setup, tmp_path, monkeypatch):
    repo, _, _ = setup

    def snapshot(path):
        with closing(sqlite.connect(path)) as con:
            names = [r[0] for r in con.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")
                     if r[0] != "schema_migrations"]
            return {name: sorted(con.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr) for name in names}

    before = snapshot(repo.path)
    apply = Repository._add_integrated_schema

    def fail(con, backup):
        apply(con, backup)
        raise sqlite.OperationalError("Synthetic interrupted write")

    with monkeypatch.context() as change:
        change.setattr(Repository, "_add_integrated_schema", staticmethod(fail))
        with pytest.raises(DatabaseError, match="rolled back"):
            repo.migrate_integrated()
    assert snapshot(repo.path) == before
    backup = repo.migrate_integrated()
    assert backup.is_file() and repo.migrate_integrated() is None
    restored = tmp_path / "independent.sqlite"
    backup_database(backup, restored)
    assert snapshot(restored) == before
    with closing(sqlite.connect(repo.path)) as con:
        assert con.execute("PRAGMA user_version").fetchone() == (8,)
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
