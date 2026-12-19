"""Synthetic hosted-boundary tests with no live provider or infrastructure."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
from threading import Event
from secrets import token_urlsafe

import pytest
from starlette.responses import JSONResponse
from starlette.testclient import TestClient
from starlette.concurrency import run_in_threadpool

from backend.demo import demo_cases
from backend.hosted import COOKIE, create_gateway, remove_workspace
from backend.hosted_config import HostedConfig, issue_invite
from backend.main import create_app
from backend.store import Repository
from backend.store_schema import VERSION
from scripts.competition_hosted import initialize
from test_document_registry import assert_response, link, register, upload
from test_document_extraction import source_pdf
from test_integrated import integrated_fixture
from test_staging import confirm as confirm_workbook, files as workbook_files, preview as preview_workbook


ORIGIN = "https://judge.example"
HOST = "judge.example"
HEADERS = {"Origin": ORIGIN}


@pytest.fixture
def config(tmp_path):
    root = tmp_path / "storage"
    initialize(root)
    frontend = tmp_path / "site"
    (frontend / "_next" / "static").mkdir(parents=True)
    (frontend / "index.html").write_text('<meta content="competition-hosted">')
    return HostedConfig(ORIGIN, root, frontend, max_workspaces=2, idle=60, lifetime=120, access_mode="invitation")


def browser(app, **options):
    return TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 12000),
                      headers=HEADERS, follow_redirects=False, **options)


def login(client, config, *, code=None):
    return client.post("/access", data={"invite": code or issue_invite(config.root)})


@pytest.mark.skipif(os.name == "nt", reason="The deployment owner check uses Unix UIDs")
def test_invitation_issuer_must_own_private_directory(config, monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: (config.root / "invites").stat().st_uid + 1)
    with pytest.raises(ValueError, match="owner of the invitation directory"):
        issue_invite(config.root)
    assert not list((config.root / "invites").iterdir())


def test_authentication_expiry_restart_and_hosted_fail_closed(config, monkeypatch):
    now = [0]
    # Production parameters must ignore an enabled provider or private settings.
    monkeypatch.setenv("LLM_ENABLED", "1")
    monkeypatch.setenv("INTEGRATED_HOSTED_ENABLED", "1")
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-value-never-transmitted")
    gateway = create_gateway(config, clock=lambda: now[0])
    with browser(gateway) as client:
        assert client.get("/").headers["location"] == "/access"
        access = client.get("/access")
        assert "Individual invitation code" in access.text and "Closing the tab leaves it active" in access.text
        assert "style-src 'self'" in access.headers["content-security-policy"]
        assert client.get("/access.css").headers["content-type"].startswith("text/css")
        assert client.get("/api/cases").status_code == 401
        assert client.get("/api/cases", headers={"Cookie": COOKIE + "=invalid"}).status_code == 401
        assert client.get("/api/cases", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 403
        assert client.get("/api/cases", headers={"Host": "other.example"}).status_code == 403
        outsider = TestClient(gateway, base_url=ORIGIN, client=("192.0.2.42", 10))
        assert outsider.get("/access").status_code == 403
        code = issue_invite(config.root)
        assert login(client, config, code=token_urlsafe(32)).status_code == 403
        assert client.post("/access", data={"invite": code}, headers={"Origin": "https://other.example"}).status_code == 403
        fixed = token_urlsafe(32)
        response = client.post("/access", data={"invite": code}, headers={"Cookie": COOKIE + "=" + fixed})
        assert response.status_code == 303
        header = response.headers["set-cookie"]
        assert all(option in header.lower() for option in ("secure", "httponly", "samesite=strict", "path=/"))
        assert client.cookies.get(COOKIE) != fixed
        assert client.get("/").status_code == 200
        assert client.get("/api/ai/status").json()["enabled"] is False
        assert client.post("/api/import/csv", content=b"unaccepted").status_code == 403
        assert client.post("/api/cases/Listed:test/ai-brief", json={}).status_code == 403
        assert client.post("/api/cases/Listed:test/documents/integrated/synthesis", json={}).status_code == 403
        old = client.cookies.get(COOKIE)
        replay = browser(gateway)
        assert login(replay, config, code=code).status_code == 403
        assert login(replay, config).status_code == 303
        assert login(browser(gateway), config).status_code == 503
        assert client.post("/access/logout").status_code == 303
        assert client.get("/api/cases", headers={"Cookie": COOKIE + "=" + old}).status_code == 401
        now[0] = 61
        assert replay.get("/api/cases").status_code == 401
    assert not list((config.root / "workspaces").iterdir())
    with browser(create_gateway(config)) as fresh:
        assert fresh.get("/api/cases", headers={"Cookie": COOKIE + "=" + old}).status_code == 401
        assert login(fresh, config, code=code).status_code == 403


def test_anonymous_creation_rate_delete_and_emergency_pause(config):
    config = replace(config, access_mode="anonymous", creations_per_minute=1)
    now = [0]
    gateway = create_gateway(config, clock=lambda: now[0])
    with browser(gateway) as a:
        b = browser(gateway)
        b.portal = a.portal
        assert "Individual invitation code" not in a.get("/access").text
        assert a.post("/access", data={"workspace": "other"}).status_code == 403
        create = {"headers": {"Content-Type": "application/x-www-form-urlencoded"}}
        assert a.post("/access", **create).status_code == 303
        assert b.post("/access", **create).status_code == 429
        opaque = a.cookies.get(COOKIE)
        assert opaque
        root = config.root / "workspaces"
        assert len(list(root.iterdir())) == 1
        pause = config.root / ".hosting-paused"
        pause.touch()
        assert a.get("/api/cases").status_code == 503
        assert a.post("/access/logout").status_code == 303
        assert not list(root.iterdir())
        pause.unlink()
        assert a.get("/api/cases", headers={"Cookie": COOKIE + "=" + opaque}).status_code == 401
        now[0] = 61
        assert b.post("/access", **create).status_code == 303


def test_parallel_and_active_revocation(config):
    entered, release = Event(), Event()
    databases = []

    def factory(database, boundary):
        databases.append(database)
        app = create_app(database, allowed_hosts=[HOST], _workspace_boundary=boundary)
        if len(databases) == 1:
            @app.get("/api/testing/active")
            async def active():
                entered.set()
                await run_in_threadpool(release.wait, 10)
                return JSONResponse({"ok": True})
        return app

    gateway = create_gateway(config, workspace_factory=factory, test_uploads=True)
    with browser(gateway) as a, ThreadPoolExecutor(max_workers=1) as pool:
        b = browser(gateway)
        b.portal = a.portal
        assert login(a, config).status_code == login(b, config).status_code == 303
        wait = pool.submit(a.get, "/api/testing/active")
        try:
            assert entered.wait(8)
            assert b.get("/api/cases").status_code == 200
            (databases[0].parent / "access").unlink()
            assert a.get("/api/cases").status_code == 401
            assert databases[0].exists()
        finally:
            release.set()
        assert wait.result().status_code == 200
    assert not list((config.root / "workspaces").iterdir())


def test_same_symbol_isolated_reports_uploads_and_retrieval(config):
    databases, children = [], []

    def factory(database, boundary):
        databases.append(database)
        app = create_app(database, allowed_hosts=[HOST], _workspace_boundary=boundary)
        children.append(app)
        return app

    with browser(create_gateway(config, test_uploads=True, workspace_factory=factory)) as a:
        b = browser(a.app)
        b.portal = a.portal
        assert login(a, config).status_code == login(b, config).status_code == 303
        case = demo_cases()[0]
        case_key = f"/api/cases/{case.universe}:{case.symbol}"
        for client, name in ((a, "Synthetic workspace A"), (b, "Synthetic workspace B")):
            payload = case.model_dump(mode="json")
            payload["company"] = name
            assert_response(client.post("/api/cases", json=payload), 201)
        for client, name in ((a, "Synthetic workspace A"), (b, "Synthetic workspace B")):
            result = assert_response(client.get(case_key, params={"synthetic": "false"}), 200)
            assert result["case"]["company"] == name
            assert result["analysis"]["periods"]
        workbook = preview_workbook(a)
        assert confirm_workbook(b, workbook).status_code == 404
        assert confirm_workbook(a, workbook).status_code == 201
        assert confirm_workbook(a, preview_workbook(a, workbook_files(revenue=3210)), replace="true").status_code == 201
        assert a.get("/api/cases/Listed:STAGE/revisions").json()["items"]
        assert b.get("/api/cases/Listed:STAGE/revisions").status_code == 404
        assert children[0].state.analysis_cache is not children[1].state.analysis_cache
        assert browser(children[0]).get("/api/health").status_code == 403
        docs = case_key + "/documents"
        assert_response(link(b, docs), 201)
        repo = Repository(databases[0])
        repo.initialize()
        assert repo.schema_version == VERSION == 8
        filing, scope = integrated_fixture(a, repo, docs)
        staged = assert_response(upload(a, docs, source_pdf()), 201)
        assert register(b, docs, staged).status_code == 410
        assert b.delete(docs + "/stage/" + staged["upload_id"]).status_code == 200
        assert (databases[0].with_name("workspace.sqlite3.documents") / "staging" / (staged["upload_id"] + ".part")).is_file()
        assert a.get(filing + "/original").content.startswith(b"%PDF-")
        assert b.get(filing + "/original").status_code == 404
        assert b.get(filing).status_code == 404
        search = docs + "/" + scope["filing"]["series_id"] + "/lexical/search"
        query = {"mode": "filing_inspection", "version": 1, "query": "audit"}
        assert a.post(search, json=query).status_code == 200
        assert b.post(search, json=query).status_code == 404
        route = docs + "/integrated"
        evidence = assert_response(a.post(route + "/prepare", json=scope), 200)
        assert evidence["state"] == "integrated"
        save = {"scope": scope, "fingerprint": evidence["fingerprint"], "confirmed": True}
        report = assert_response(a.post(route + "/reports", json=save), 200)["report"]["id"]
        assert a.get(route + "/reports/" + report).status_code == 200
        assert b.get(route + "/reports/" + report).status_code == 404
        assert a.post(route + "/reports/" + report + "/pdf", json={"confirmed": True}).content.startswith(b"%PDF-")
        assert b.post(route + "/reports/" + report + "/pdf", json={"confirmed": True}).status_code == 404
        assert b.get(case_key + "/export/xlsx", params={"synthetic": "false"}).status_code == 200


def test_partial_failure_retains_no_workspace_and_consumes_invite(config, caplog):
    def broken(database, boundary):
        database.write_text("fixture")
        raise RuntimeError("private-synthetic-marker")

    with browser(create_gateway(config, workspace_factory=broken)) as client:
        invite = issue_invite(config.root)
        assert login(client, config, code=invite).status_code == 503
        assert login(client, config, code=invite).status_code == 403
        assert not list((config.root / "workspaces").iterdir())
        assert "private-synthetic-marker" not in caplog.text


def test_misconfiguration_and_storage_paths(config, monkeypatch, tmp_path):
    from backend.hosted import create_hosted_app

    with pytest.raises(ValueError):
        replace(config, origin="http://judge.example")
    with pytest.raises(ValueError):
        replace(config, max_workspaces=100)
    database = config.root / "primary.sqlite3"
    monkeypatch.setenv("FINFORENSICS_DB", str(database))
    with pytest.raises(ValueError):
        replace(config)
    assert not database.exists()
    monkeypatch.delenv("FINFORENSICS_DB")
    monkeypatch.setenv("FINFORENSICS_RELEASE_MODE", "competition-hosted")
    with pytest.raises(ValueError):
        create_hosted_app()
    root = config.root / "workspaces"
    with pytest.raises(ValueError):
        remove_workspace(root, tmp_path / ("a" * 32))
    link = root / ("b" * 32)
    try:
        link.symlink_to(config.frontend, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks is not permitted by this Windows account.")
    with pytest.raises(ValueError):
        remove_workspace(root, link)
    assert (config.frontend / "index.html").exists()
