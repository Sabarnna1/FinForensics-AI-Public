"""Checks of the production route policy and mocked dispatch accounting."""

import asyncio
from contextlib import closing
from dataclasses import replace
from secrets import token_urlsafe

import httpx
import pytest

from backend.hosted import create_gateway
from backend.hosted_budget import BudgetLimits, ProviderBudget, initialize_ledger
from backend.hosted_policy import CSV_BYTES, rules
from backend.providers import BriefError, GroqProvider, Settings
from backend.store_schema import sqlite
from test_document_hosted import reply
from test_hosted_workspaces import browser, config  # noqa: F401


CSV = b"company,symbol,universe,sector,fiscal_year,basis,source,currency,revenue\nSynthetic CSV,SYNCSV,Listed,Industrial,2026,Consolidated,Synthetic fixture,INR,12\n"


def gated(config, monkeypatch, *, uploads=True, **values):
    # This validates the production policy with an isolated test filesystem.
    # The container job separately exercises the real Linux mount gate.
    monkeypatch.setattr("backend.hosted_config.verify_hard_storage", lambda *_: None)
    return replace(config, access_mode="anonymous", uploads=uploads, edge_token=token_urlsafe(32),
                   edge_rate=100, **values)


def edge(config, address="192.0.2.5"):
    return {"X-FinForensics-Edge": config.edge_token, "X-FinForensics-Peer": address}


def open_workspace(client, config, address="192.0.2.5"):
    return client.post("/access", headers={**edge(config, address),
                                           "Content-Type": "application/x-www-form-urlencoded"})


def test_production_csv_isolation_and_route_limits(config, monkeypatch, caplog):
    config = gated(config, monkeypatch)
    gateway = create_gateway(config)
    with browser(gateway) as a:
        b = browser(gateway)
        b.portal = a.portal
        assert a.get("/readyz").status_code == 403
        assert a.get("/readyz", headers=edge(config)).status_code == 200
        assert open_workspace(a, config).status_code == open_workspace(b, config).status_code == 303
        endpoint = "/api/import/csv"
        assert a.get("/workspace/capabilities", headers=edge(config)).json()["financial_uploads"]
        imported = a.post(endpoint, files={"file": ("case.csv", CSV)}, headers=edge(config))
        assert imported.status_code == 201, imported.text
        cases = "/api/cases?synthetic=false"
        assert a.get(cases, headers=edge(config)).json()[0]["symbol"] == "SYNCSV"
        assert b.get(cases, headers=edge(config)).json() == []
        assert a.get("/api/cases/Listed:SYNCSV/export/csv?synthetic=false", headers=edge(config)).status_code == 200
        assert b.get("/api/cases/Listed:SYNCSV/export/csv?synthetic=false", headers=edge(config)).status_code == 404
        assert a.post(endpoint, files={"file": ("case.csv", b"x" * CSV_BYTES)}, headers=edge(config)).status_code == 413
        assert a.post(endpoint, content=b"broken", headers={**edge(config),
                      "Content-Type": "multipart/form-data"}).status_code in {400, 422}
        assert a.post(endpoint, files={"file": ("case.csv", CSV)}, headers={**edge(config), "Origin": "https://wrong.example"}).status_code == 403
        assert a.get(cases, headers={**edge(config), "X-Forwarded-For": "203.0.113.5"}).status_code == 403
        for denied in ("/api/import/workbooks/preview", "/api/cases/Listed:SYNCSV/documents/stage",
                       "/api/cases/Listed:SYNCSV/ai-brief", "/api/cases/Listed:SYNCSV/documents/cleanup"):
            assert a.post(denied, files={"file": ("artifact", b"sample")}, headers=edge(config)).status_code == 403
        assert a.get("/api/cases/Listed:SYNCSV/documents/knowledge", headers=edge(config)).status_code == 403
        assert config.edge_token not in caplog.text
    assert not list((config.root / "workspaces").iterdir())


def test_chunked_limit_and_reservation_are_enforced_before_import(config, monkeypatch):
    config = gated(config, monkeypatch, workspace_bytes=8 * 1024**2)
    with browser(create_gateway(config)) as client:
        assert open_workspace(client, config).status_code == 303
        def chunks():
            for _ in range(10):
                yield b"x" * 64000
        headers = {**edge(config), "Content-Type": "multipart/form-data; boundary=testing"}
        assert client.post("/api/import/csv", content=chunks(), headers=headers).status_code == 413
        content = next((config.root / "workspaces").iterdir()) / "synthetic-reservation-fixture"
        content.write_bytes(b"x" * (5 * 1024**2))
        assert client.post("/api/import/csv", files={"file": ("case.csv", CSV)}, headers=edge(config)).status_code == 507
        assert client.get("/api/cases?synthetic=false", headers=edge(config)).json() == []


def test_shared_mount_free_space_is_checked_for_creation_and_upload(config, monkeypatch):
    config = gated(config, monkeypatch)
    free = [1024**2]
    monkeypatch.setattr("backend.hosted.available_bytes", lambda _path: free[0])
    with browser(create_gateway(config)) as client:
        assert open_workspace(client, config).status_code == 507
        assert not list((config.root / "workspaces").iterdir())
        free[0] = 3 * 1024**2
        assert open_workspace(client, config).status_code == 303
        assert client.post("/api/import/csv", files={"file": ("case.csv", CSV)},
                           headers=edge(config)).status_code == 507
        assert client.get("/api/cases?synthetic=false", headers=edge(config)).json() == []
        free[0] = 10 * 1024**2
        assert client.post("/api/import/csv", files={"file": ("case.csv", CSV)},
                           headers=edge(config)).status_code == 201


def test_invitation_ingress_limits_failed_attempts_per_transport_peer(config, monkeypatch):
    config = replace(gated(config, monkeypatch, uploads=False), access_mode="invitation")
    gateway = create_gateway(config)
    with browser(gateway) as a:
        b = browser(gateway)
        b.portal = a.portal
        assert open_workspace(a, config).status_code == 403
        assert open_workspace(a, config).status_code == 403
        assert open_workspace(a, config).status_code == 429
        assert open_workspace(b, config, "192.0.2.6").status_code == 403
        assert a.get("/readyz", headers={**edge(config), "X-FinForensics-Edge": "foreign"}).status_code == 403


def test_anonymous_capacity_and_session_request_budgets(config, monkeypatch):
    config = replace(gated(config, monkeypatch), edge_rate=3, idle=90)
    now = [0]
    gateway = create_gateway(config, clock=lambda: now[0])
    with browser(gateway) as a:
        b, c = browser(gateway), browser(gateway)
        b.portal = c.portal = a.portal
        # The same Railway socket peer can serve both visitors.
        assert open_workspace(a, config).status_code == 303
        assert open_workspace(b, config).status_code == 303
        for peer in ("192.0.2.5", "192.0.2.6", "192.0.2.7"):
            response = open_workspace(c, config, peer)
            assert response.status_code == 503
            assert response.headers["retry-after"] == "60"
            assert "All workspaces are in use" in response.text
            assert "Try again" in response.text
            assert "set-cookie" not in response.headers
        assert a.get("/access", headers=edge(config)).status_code == 303
        reuse = open_workspace(a, config)
        assert reuse.status_code == 303 and "set-cookie" not in reuse.headers
        for _ in range(3):
            assert a.get("/api/cases", headers=edge(config)).status_code == 200
        assert a.get("/api/cases", headers=edge(config, "192.0.2.7")).status_code == 429
        assert b.get("/api/cases", headers=edge(config)).status_code == 200
        assert a.get("/readyz", headers=edge(config)).status_code == 200

        # Refreshing within the inactivity window never moves the absolute expiry.
        for t in (65, 118):
            now[0] = t
            assert a.get("/api/cases", headers=edge(config)).status_code == 200
        now[0] = 120
        assert a.get("/api/cases", headers=edge(config)).status_code == 401
        assert open_workspace(c, config).status_code == 303
        assert len(list((config.root / "workspaces").iterdir())) == 1

        (config.root / ".hosting-paused").touch()
        assert c.get("/api/cases", headers=edge(config)).status_code == 503
        assert open_workspace(a, config).status_code == 503
        assert c.get("/readyz", headers=edge(config)).status_code == 200
        assert c.post("/access/logout", headers=edge(config)).status_code == 303
        assert not list((config.root / "workspaces").iterdir())


def test_production_ledger_requires_existing_private_state_and_retains_ambiguity(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    with pytest.raises(OSError):
        ProviderBudget(path, BudgetLimits(), lambda: False)
    initialize_ledger(path)
    now = [100]
    ledger = ProviderBudget(path, BudgetLimits(), lambda: False, clock=lambda: now[0])
    settings = Settings(enabled=True, api_key="synthetic-offline-key", retries=0)
    dispatched = []

    async def fake(request):
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        dispatched.append(request.url.host)
        if len(dispatched) == 2:
            raise httpx.ReadTimeout("fixture", request=request)
        return reply(request, "{}", usage={"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60})

    def provider(workspace):
        return GroqProvider(settings, transport=httpx.MockTransport(fake), dispatch_context=(ledger, workspace))

    asyncio.run(provider("a").generate("synthetic", "{}"))
    with pytest.raises(BriefError, match="timed out"):
        asyncio.run(provider("a").generate("synthetic", "{}"))
    with closing(sqlite.connect(path)) as con:
        assert con.execute("SELECT tokens,active FROM dispatch ORDER BY id").fetchall() == [(60, 0), (7000, 0)]
    with pytest.raises(BriefError) as blocked:
        asyncio.run(provider("b").generate("synthetic", "{}"))
    assert blocked.value.status == 429 and len(dispatched) == 2
    now[0] += 61
    with pytest.raises(BriefError):
        asyncio.run(provider("a").generate("synthetic", "{}"))
    unfinished = ledger.reserve("b", 7000)
    reopened = ProviderBudget(path, BudgetLimits(), lambda: False, clock=lambda: now[0])
    with pytest.raises(BriefError):
        reopened.reserve("new-session", 7000)
    ledger.finish(unfinished, None)
    paused = ProviderBudget(path, BudgetLimits(), lambda: True, clock=lambda: now[0])
    with pytest.raises(BriefError) as disabled:
        paused.reserve("b", 7000)
    assert disabled.value.status == 503


def test_phase_b_financial_consent_gate_and_no_xlsx_or_pdf_upload():
    case = "/api/cases/Listed:SYNCSV/documents"
    assert rules("POST", case + "/integrated/synthesis", inference=True)
    assert rules("POST", case + "/" + "a" * 32 + "/investigations/" + "b" * 32 + "/hosted", inference=True)
    assert rules("POST", case + "/integrated/synthesis") is None
    assert rules("POST", "/api/cases/Listed:SYNCSV/ai-brief", inference=True) is None
    assert rules("POST", "/api/import/excel", uploads=True) is None
    assert rules("POST", case + "/stage", uploads=True) is None
