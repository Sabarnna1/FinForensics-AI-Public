"""Disposable SQLite and mocked provider checks for Phase 2.0.2."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
from threading import Event

import pytest
from fastapi.testclient import TestClient

from backend import brief_service, main, store
from backend.analysis import analyze
from backend.brief_contracts import BriefRequest, BriefUsage, ProviderQuota
from backend.brief_service import BriefService
from backend.demo import demo_cases
from backend.main import create_app
from backend.models import CompanyCase, SourceCell
from backend.providers import BriefError, MockProvider, ProviderResult, Settings
from backend.report_service import ReportService, report_source
from backend.store import ReportStore, Repository, case_id
from backend.store_schema import DatabaseError, SCHEMA, backup_database, sqlite


class RecordingProvider:
    def __init__(self):
        self.calls = 0
        self.reject = False

    async def generate(self, system, user):
        self.calls += 1
        if self.reject:
            return ProviderResult('{"selected_ids":["synthetic fabricated finding"]}', finish_reason="stop")
        result = await MockProvider().generate(system, user)
        return ProviderResult(result.text, usage=BriefUsage(prompt_tokens=1000, completion_tokens=40, total_tokens=1040),
                              quota=ProviderQuota(limit_tokens=60_000, remaining_tokens=58_960), finish_reason="stop")


@pytest.fixture
def model_settings():
    # Keep these HTTP-free tests independent of installed GPT-OSS tokenizer assets.
    return Settings(enabled=True, api_key="synthetic-test-key", groq_request_tokens=20_000, groq_tokens_per_minute=60_000)


@pytest.fixture
def company():
    demo = demo_cases()[0]
    periods = []
    for row in demo.statements:
        trace = SourceCell(file="synthetic-demo.xlsx", sheet="FY" + str(row.fiscal_year), cell="C8",
                           label="Cash flow from operations", unit="crores", raw=row.amounts["operating_cash_flow"])
        periods.append(row.model_copy(update={"end_month": 3, "provenance": {"operating_cash_flow": trace}}))
    alternate = [row.model_copy(update={"basis": "Standalone", "currency": "USD"}) for row in periods]
    return CompanyCase(company="Synthetic persisted case", symbol="PERSIST", universe="Listed", sector=demo.sector,
                       statements=periods + alternate, samples=demo.samples, sample=demo.sample)


def amend(repo, company, year, amount, series="Consolidated:INR"):
    row = next(row for row in company.statements if row.fiscal_year == year and row.series == series)
    changed = row.model_copy(update={"amounts": {**row.amounts, "operating_cash_flow": amount}, "provenance": {}})
    repo.store([company.model_copy(update={"statements": [changed], "sample": None, "samples": []})], merge=True, replace=True)


def database_facts(repo):
    with closing(repo.connect()) as con:
        return (con.execute("PRAGMA user_version").fetchone()[0], con.execute("PRAGMA integrity_check").fetchone()[0],
                list(con.execute("PRAGMA foreign_key_check")))


def create_v1(path):
    with closing(sqlite.connect(path)) as con, con:
        for statement in SCHEMA:
            con.execute(statement)
        con.execute("INSERT INTO schema_migrations(version, description) VALUES (1, 'Synthetic normalized schema v1')")
        con.execute("PRAGMA user_version=1")
    return Repository(path)


@pytest.fixture
def saved_case(tmp_path, company):
    repo = Repository(tmp_path / "reports.sqlite3")
    repo.store([company])
    path = f"/api/cases/{case_id(company)}"
    scope = dict(synthetic=False, series="Consolidated:INR", start=2026, end=2026)
    return repo, path, scope


def generate(client, path, scope, *, consent=False, regenerate=False, deterministic=False):
    suffix = ("/fallback" + ("?regenerate=true" if regenerate else "") if deterministic
              else "/regenerate" if regenerate else "")
    return client.post(path + "/ai-brief" + suffix, json={**scope, "consent": consent})


def body(response):
    assert response.status_code == 200, response.text
    return response.json()


def reuse(client, path, scope, deterministic=False):
    return body(client.post(path + "/ai-brief/reuse", params={"deterministic": deterministic}, json=scope))["report"]


def open_report(client, path, report):
    return body(client.get(f"{path}/ai-reports/{report['id']}", params={"synthetic": report["synthetic"]}))


def test_v1_requires_explicit_migration_and_preserves_financials_backup_and_restore(tmp_path, company):
    path = tmp_path / "v1.sqlite3"
    repo = create_v1(path)
    key = case_id(company)
    with closing(repo.connect()) as reader:
        reader.execute("PRAGMA wal_autocheckpoint=0")
        repo.store([company])
        amend(repo, company, 2025, 1234)
        assert path.with_name(path.name + "-wal").stat().st_size > 0
        before, revisions = repo.get(key), repo.revisions(key)
        assert len(revisions) == 1 and before.samples and before.sample
        with TestClient(create_app(path, llm_settings=Settings(enabled=True, provider="mock"))) as client:
            scope = dict(synthetic=False, series="Consolidated:INR", start=2026, end=2026)
            case_path = f"/api/cases/{key}"
            assert body(client.get("/api/ai/status"))["report_history"] is False
            assert body(generate(client, case_path, scope))["report"] is None
            assert client.get(case_path + "/ai-reports", params=scope).json()["code"] == "report_migration_required"
        assert database_facts(repo) == (1, "ok", [])
        backup = repo.migrate_reports()
        assert backup is not None and backup.is_file()

    restored_path = tmp_path / "restored.sqlite3"
    backup_database(backup, restored_path)
    restored = Repository(restored_path)
    assert database_facts(repo) == (2, "ok", [])
    assert database_facts(restored) == (1, "ok", [])
    for copy in (repo, restored):
        assert copy.get(key) == before
        assert copy.revisions(key) == revisions
        assert analyze(copy.get(key), series="Consolidated:INR") == analyze(before, series="Consolidated:INR")
    assert repo.migrate_reports() is None
    with closing(repo.connect()) as con:
        assert con.execute("SELECT backup_file FROM schema_migrations WHERE version=2").fetchone()[0] == backup.name


def test_interrupted_migration_rolls_back_and_keeps_verified_backup(tmp_path, company, monkeypatch):
    repo = create_v1(tmp_path / "rolled-back.sqlite3")
    repo.store([company])
    monkeypatch.setattr(store, "REPORT_SCHEMA", (*store.REPORT_SCHEMA, "invalid statement after schema changes"))
    with pytest.raises(DatabaseError, match="migration rolled back"):
        repo.migrate_reports()
    assert database_facts(repo) == (1, "ok", [])
    assert not ReportStore(repo).available
    backup, = tmp_path.glob("*.pre-v2-*.sqlite3")
    assert Repository(backup).get(case_id(company)) == repo.get(case_id(company))


def test_v2_migration_rerun_rejects_foreign_key_violations(saved_case):
    repo, _, _ = saved_case
    with closing(sqlite.connect(repo.path)) as con, con:
        con.execute("UPDATE financial_statements SET case_id='Listed:MISSING'")
    with pytest.raises(DatabaseError, match="integrity or foreign key checks"):
        repo.migrate_reports()
    assert not list(repo.path.parent.glob("*.pre-v2-*.sqlite3"))


def test_persisted_report_reuses_without_consent_provider_or_restart(model_settings, saved_case):
    repo, path, scope = saved_case
    provider = RecordingProvider()
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        assert body(client.get("/api/ai/status"))["report_history"] is True
        assert reuse(client, path, scope) is None
        assert generate(client, path, scope).json()["code"] == "hosted_consent_required"
        assert provider.calls == 0
        created = body(generate(client, path, scope, consent=True))
        report = created["report"]
        assert report["report_mode"] == "hosted" and report["version"] == 1 and report["previous_report_id"] is None
        assert report["review_status"] == "unreviewed" and report["freshness"] == "fresh"
        assert created["delivery"] == "generated" and created["quota"]["remaining_tokens"] == 58_960
        assert reuse(client, path, scope) == report
        reopened = body(generate(client, path, scope))
        assert reopened["delivery"] == "reopened" and reopened["quota"] is None
        assert reopened["report"] == report

    disabled = replace(model_settings, enabled=False, api_key="")
    with TestClient(create_app(repo.path, llm_settings=disabled)) as restarted:
        history = body(restarted.get(path + "/ai-reports", params=scope))
        assert history == {"reports": [report], "next_before_id": None}
        opened = open_report(restarted, path, report)["payload"]
        assert opened["brief"] == created["brief"] and opened["evidence"] == created["evidence"]
        assert opened["usage"]["total_tokens"] == 1040 and opened["quota"] is None
        assert body(generate(restarted, path, scope))["delivery"] == "reopened"
    assert provider.calls == 1
    row = ReportStore(repo).get(report["case_id"], False, report["id"])
    metadata = json.loads(row["metadata"])
    assert metadata["hosted_consent"] and metadata["duration_ms"] == created["duration_ms"]
    for excluded in (model_settings.api_key, "selected_ids", "messages", "remaining_tokens"):
        assert excluded not in row["metadata"] + row["payload"]


def test_scope_isolates_companies_bases_currencies_periods_and_report_modes(saved_case, company, model_settings):
    repo, path, scope = saved_case
    other = company.model_copy(update={"company": "Synthetic second case", "symbol": "PERSIST-2"})
    repo.store([other])
    other_path = f"/api/cases/{case_id(other)}"
    provider = RecordingProvider()
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        hosted = body(generate(client, path, scope, consent=True))["report"]
        for selected_path, selected_scope in ((path, {**scope, "series": "Standalone:USD"}),
                                               (path, {**scope, "start": 2025}),
                                               (other_path, scope)):
            assert reuse(client, selected_path, selected_scope) is None
            assert body(client.get(selected_path + "/ai-reports", params=selected_scope))["reports"] == []
        local = body(generate(client, path, scope, deterministic=True))
        assert local["report_kind"] == "deterministic" and local["report"]["report_mode"] == "deterministic"
        assert local["report"]["id"] != hosted["id"] and local["report"]["version"] == 1
        assert reuse(client, path, scope, deterministic=True) == local["report"]
        assert reuse(client, path, scope) == hosted
        assert client.get(f"{other_path}/ai-reports/{hosted['id']}?synthetic=false").status_code == 404
        assert client.get(f"{path}/ai-reports/{hosted['id']}?synthetic=true").status_code == 404
        assert client.delete(f"{other_path}/ai-reports/{hosted['id']}?synthetic=false").status_code == 404
    with TestClient(create_app(repo.path, llm_settings=Settings(enabled=True, provider="mock"))) as offline:
        assert reuse(offline, path, scope) is None
        assert body(generate(offline, path, scope))["report"]["report_mode"] == "mock"
    assert provider.calls == 1


def test_staleness_follows_selected_periods_and_comparable_predecessor(saved_case, company):
    repo, path, scope = saved_case
    with TestClient(create_app(repo.path, llm_settings=Settings())) as client:
        created = body(generate(client, path, scope, deterministic=True))
        first = created["report"]
        amend(repo, company, 2024, 231)
        amend(repo, company, 2025, 232, "Standalone:USD")
        assert reuse(client, path, scope, deterministic=True) == first
        amend(repo, company, 2025, 233)
        historical = open_report(client, path, first)
        assert historical["report"]["freshness"] == "stale"
        assert historical["payload"]["brief"] == created["brief"]
        assert reuse(client, path, scope, deterministic=True) is None
        second = body(generate(client, path, scope, deterministic=True))["report"]
        assert second["version"] == 2 and second["previous_report_id"] == first["id"]
        amend(repo, company, 2026, 234)
        assert open_report(client, path, second)["report"]["freshness"] == "stale"
        assert reuse(client, path, scope, deterministic=True) is None
        old = open_report(client, path, first)["payload"]
        cfo = next(fact for fact in old["evidence"]["facts"] if fact["id"] == "FY2026.CFO")
        assert cfo["sources"][0]["file"] == "synthetic-demo.xlsx" and cfo["sources"][0]["cell"] == "C8"
        assert cfo["value"] != 234


def test_prompt_and_provider_settings_have_separate_reuse_identity(saved_case, model_settings, monkeypatch):
    repo, path, scope = saved_case
    provider = RecordingProvider()
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        first = body(generate(client, path, scope, consent=True))["report"]
        assert reuse(client, path, scope) == first
    for modified in (replace(model_settings, response_mode="json_object"), replace(model_settings, output_tokens=1499),
                     replace(model_settings, model="synthetic-different-model")):
        with TestClient(create_app(repo.path, llm_settings=modified, brief_provider=provider)) as client:
            assert reuse(client, path, scope) is None
            assert open_report(client, path, first)["payload"] is not None
    monkeypatch.setattr(brief_service, "PROMPT_VERSION", "synthetic-test-prompt-version")
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        assert reuse(client, path, scope) is None
        assert open_report(client, path, first)["report"]["freshness"] == "stale"
    assert provider.calls == 1


def test_regeneration_preserves_previous_versions_and_failed_output_is_absent(saved_case, model_settings):
    repo, path, scope = saved_case
    provider = RecordingProvider()
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        first = body(generate(client, path, scope, consent=True))
        assert generate(client, path, scope, regenerate=True).status_code == 403
        second = body(generate(client, path, scope, consent=True, regenerate=True))
        assert second["delivery"] == "generated" and second["report"]["version"] == 2
        assert second["report"]["previous_report_id"] == first["report"]["id"]
        provider.reject = True
        failure = generate(client, path, scope, consent=True, regenerate=True)
        assert failure.status_code == 502 and failure.json()["diagnostic"]["stage"] == "candidate_selection"
        assert "synthetic fabricated finding" not in failure.text
        assert reuse(client, path, scope) == second["report"]
        assert open_report(client, path, first["report"])["payload"]["brief"] == first["brief"]
        first_page = body(client.get(path + "/ai-reports", params={**scope, "limit": 1}))
        assert first_page == {"reports": [second["report"]], "next_before_id": second["report"]["id"]}
        assert body(client.get(path + "/ai-reports", params={**scope, "before_id": first_page["next_before_id"]}))[
            "reports"] == [first["report"]]
    assert provider.calls == 3
    with closing(repo.connect()) as con:
        assert con.execute("SELECT COUNT(*) FROM ai_reports").fetchone()[0] == 2
        assert con.execute("SELECT COUNT(*) FROM ai_report_leases").fetchone()[0] == 0


def test_deletion_is_local_and_blocks_implicit_reuse_without_erasing_version_history(saved_case, model_settings):
    repo, path, scope = saved_case
    provider = RecordingProvider()
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        first = body(generate(client, path, scope, consent=True))["report"]
        second = body(generate(client, path, scope, consent=True, regenerate=True))["report"]
        target = f"{path}/ai-reports/{second['id']}?synthetic=false"
        assert client.delete(target, headers={"Origin": "https://synthetic-untrusted.example"}).status_code == 403
        assert reuse(client, path, scope) == second
        deleted = body(client.delete(target))
        assert deleted["freshness"] == deleted["validation_status"] == "withheld" and deleted["deleted_at"]
        assert deleted["usage"] is None and deleted["duration_ms"] is None
        assert body(client.delete(target)) == deleted
        assert open_report(client, path, second) == {"report": deleted, "payload": None}
        assert reuse(client, path, scope) is None and generate(client, path, scope).status_code == 403
        assert open_report(client, path, first)["payload"] is not None
        third = body(generate(client, path, scope, consent=True))["report"]
        assert (third["version"], third["previous_report_id"]) == (3, second["id"])
    stored = ReportStore(repo).get(second["case_id"], False, second["id"])
    assert stored["payload"] is None and stored["payload_hash"] is None
    assert "generation_settings" not in json.loads(stored["metadata"])
    assert provider.calls == 3


@pytest.mark.parametrize("damage", ["payload", "metadata", "incompatible"])
def test_unreadable_report_is_withheld_in_history_and_never_reused(saved_case, damage):
    repo, path, scope = saved_case
    with TestClient(create_app(repo.path, llm_settings=Settings())) as client:
        first = body(generate(client, path, scope, deterministic=True))["report"]
        report = body(generate(client, path, scope, regenerate=True, deterministic=True))["report"]
        with closing(repo.connect()) as con, con:
            if damage == "incompatible":
                con.execute("UPDATE ai_reports SET metadata=json_set(metadata, '$.payload_version', -1) WHERE id=?", (report["id"],))
            elif damage == "metadata":
                con.execute("UPDATE ai_reports SET metadata='{}' WHERE id=?", (report["id"],))
            else:
                con.execute("UPDATE ai_reports SET payload='{}' WHERE id=?", (report["id"],))
        history = body(client.get(path + "/ai-reports", params=scope))["reports"]
        assert history[1] == first
        assert history[0]["id"] == report["id"] and history[0]["freshness"] == "withheld"
        opened = open_report(client, path, report)
        assert opened == {"report": history[0], "payload": None}
        assert reuse(client, path, scope, deterministic=True) is None
        removed = body(client.delete(f"{path}/ai-reports/{report['id']}?synthetic=false"))
        assert removed["deleted_at"]


def test_reuse_checks_independent_scope_and_candidate_metadata(saved_case):
    repo, path, scope = saved_case
    with TestClient(create_app(repo.path, llm_settings=Settings())) as client:
        report = body(generate(client, path, scope, deterministic=True))["report"]
        assert reuse(client, path, scope, deterministic=True) == report
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE ai_reports SET start_year=2025 WHERE id=?", (report["id"],))
        assert reuse(client, path, scope, deterministic=True) is None
        with closing(repo.connect()) as con, con:
            con.execute("""UPDATE ai_reports SET start_year=2026, metadata=json_set(metadata, '$.candidate_fingerprint', ?)
                           WHERE id=?""", ("0" * 64, report["id"]))
        assert reuse(client, path, scope, deterministic=True) is None


def test_credential_shaped_evidence_is_rejected_before_provider_invocation(saved_case, company, model_settings):
    repo, path, scope = saved_case
    fake_token = "gsk_" + "A" * 30
    repo.store([company.model_copy(update={"company": f"Synthetic {fake_token}"})], merge=True)
    provider = RecordingProvider()
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        failed = generate(client, path, scope, consent=True)
        assert failed.status_code == 422 and failed.json()["code"] == "credential_in_evidence"
        assert fake_token not in failed.text
        assert body(client.get(path + "/ai-reports", params=scope))["reports"] == []
    assert provider.calls == 0


def test_concurrent_generation_across_app_instances_calls_provider_once(saved_case, model_settings):
    repo, path, scope = saved_case
    entered, resume = Event(), Event()

    class PausedProvider(RecordingProvider):
        async def generate(self, system, user):
            entered.set()
            if not await asyncio.to_thread(resume.wait, 15):
                raise RuntimeError("Synthetic concurrency test timed out")
            return await super().generate(system, user)

    provider = PausedProvider()
    with (TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as first,
          TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as second,
          ThreadPoolExecutor(max_workers=1) as work):
        pending = work.submit(generate, first, path, scope, consent=True)
        try:
            assert entered.wait(timeout=10)
            overlapping = generate(second, path, scope, consent=True)
            assert overlapping.status_code == 409 and overlapping.json()["code"] == "generation_in_progress"
        finally:
            resume.set()
        accepted = body(pending.result(timeout=10))
        assert body(generate(second, path, scope))["report"] == accepted["report"]
    assert provider.calls == 1


def test_failed_report_write_rolls_back_keeps_previous_valid_report_and_releases_lease(saved_case, model_settings):
    repo, path, scope = saved_case
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=RecordingProvider())) as client:
        first = body(generate(client, path, scope, consent=True))["report"]
        with closing(repo.connect()) as con, con:
            con.execute("""CREATE TRIGGER interrupted_write BEFORE INSERT ON ai_reports
                           BEGIN SELECT RAISE(ABORT, 'synthetic storage failure'); END""")
        failed = generate(client, path, scope, consent=True, regenerate=True)
        assert failed.status_code == 503 and failed.json()["code"] == "report_save_failed"
        assert "synthetic storage failure" not in failed.text
        assert reuse(client, path, scope) == first
        with closing(repo.connect()) as con, con:
            assert con.execute("SELECT COUNT(*) FROM ai_reports").fetchone()[0] == 1
            assert con.execute("SELECT COUNT(*) FROM ai_report_leases").fetchone()[0] == 0
            con.execute("DROP TRIGGER interrupted_write")
        assert body(generate(client, path, scope, consent=True, regenerate=True))["report"]["version"] == 2


def test_failed_final_source_read_cannot_hide_a_newly_committed_version(saved_case, model_settings, monkeypatch):
    repo, path, scope = saved_case
    reads = 0

    def fail_second_read(*args):
        nonlocal reads
        reads += 1
        if reads == 2:
            raise BriefError(503, "synthetic_source_unavailable", "Synthetic source became unavailable.")
        return report_source(*args)

    provider = RecordingProvider()
    with TestClient(create_app(repo.path, llm_settings=model_settings, brief_provider=provider)) as client:
        first = body(generate(client, path, scope, consent=True))["report"]
        monkeypatch.setattr(main, "report_source", fail_second_read)
        failed = generate(client, path, scope, consent=True, regenerate=True)
        assert failed.status_code == 503 and failed.json()["code"] == "synthetic_source_unavailable"
        assert body(client.get(path + "/ai-reports", params=scope))["reports"] == [first]
        assert reuse(client, path, scope) == first
    assert provider.calls == 2


def test_cancelled_claim_releases_lease_before_another_generation(saved_case, company, model_settings, monkeypatch):
    repo, _, scope = saved_case
    provider = RecordingProvider()
    service = ReportService(repo, BriefService(model_settings, provider))
    entered, resume = Event(), Event()
    claim = service.store.claim

    def paused_claim(lease, token):
        entered.set()
        if not resume.wait(timeout=10):
            raise RuntimeError("Synthetic claim test timed out")
        return claim(lease, token)

    monkeypatch.setattr(service.store, "claim", paused_claim)
    source = report_source(company, analyze(company, series=scope["series"], start=scope["start"], end=scope["end"]), False)

    async def load():
        return source

    async def cancel_during_claim():
        request = BriefRequest(**scope, consent=True)
        task = asyncio.create_task(service.generate(case_id(company), request, load))
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            task.cancel()
        finally:
            resume.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_during_claim())
    assert provider.calls == 0
    assert service.store.claim("hosted", "replacement")
    service.store.release("hosted", "replacement")


def test_expired_lease_cannot_publish_after_other_worker_takes_over(saved_case):
    repo, _, scope = saved_case
    reports = ReportStore(repo)
    assert reports.claim("hosted", "interrupted")
    with closing(repo.connect()) as con, con:
        con.execute("UPDATE ai_report_leases SET expires_at=0")
    assert reports.claim("hosted", "replacement")
    reports.release("hosted", "interrupted")
    stream = "a" * 64
    arguments = (("Listed:PERSIST", False, scope["series"], 2026, 2026), "hosted", stream, stream, {}, "{}", stream)
    assert reports.save(*arguments, lease="hosted", token="interrupted") is None
    assert reports.save(*arguments, lease="hosted", token="replacement")["version"] == 1
