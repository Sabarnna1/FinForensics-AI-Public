import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secrets import token_urlsafe
from threading import Event
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend import workbooks
from backend.main import create_app
from backend.staging import StagingError, StagingLimits, WorkbookStaging, retained_size
from backend.store import Repository
from backend.store_schema import sqlite


ROUTE = "/api/import/workbooks"


def files(revenue=1234):
    book = Workbook()
    for index, basis in enumerate(("Standalone", "Consolidated")):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = basis
        sheet.append(["Figures in INR lakhs"])
        sheet.append(["Indicator", "Mar 25", "Mar 26"])
        sheet.append(["Net Sales", revenue + index, 1500 + index])
        sheet.append(["Inventories", 0, 7])
    stream = io.BytesIO()
    book.save(stream)
    return [("files", ("synthetic.xlsx", stream.getvalue()))]


def preview(client, batch=None, **fields):
    response = client.post(ROUTE + "/preview?stage=true", files=batch if batch is not None else files(), data=fields)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def reviewed(blocks):
    return {"company": "Staging Test", "symbol": "STAGE", "universe": "Listed", "blocks": [
        {"id": block["id"], "basis": block["basis"], "currency": block["currency"] or "INR",
         "unit": block["unit"] or "crores", "periods": [period["position"] for period in block["periods"]],
         "mapping": block["mapping"]} for block in blocks if block["mapping"]]}


def confirm(client, staged, **query):
    return client.post(ROUTE + "/confirm", json={"upload_id": staged["upload_id"], "mapping": reviewed(staged["blocks"])},
                       params=query)


def test_expiry_cleanup_and_claims_hold_capacity():
    now = 0
    blocks = [workbooks.Block({"id": "block"}, [("one financial cell",)])]
    stage = WorkbookStaging(StagingLimits(ttl=5, count=1, bytes=retained_size(blocks)), clock=lambda: now)
    token = stage.put(blocks)
    with stage.checkout(token) as checked:
        assert checked is blocks
        now = 6
        stage.cleanup()
        with pytest.raises(StagingError, match="staging is full"):
            stage.put(blocks)
    with pytest.raises(StagingError) as failure:
        with stage.checkout(token):
            pytest.fail("Consumed upload remained accessible")
    assert failure.value.code == "upload_consumed"
    expiring = stage.put(blocks)
    now = 11
    stage.cleanup()
    assert stage._bytes == 0 and not stage._uploads
    with pytest.raises(StagingError, match="expired"):
        with stage.checkout(expiring):
            pytest.fail("Expired upload remained accessible")
    now = 17
    stage.cleanup()
    assert not stage._recent


def test_capacity_limits_and_preview_replacement(tmp_path):
    with TestClient(create_app(tmp_path / "limited.sqlite3", staging_limits=StagingLimits(count=1))) as client:
        first = preview(client)
        blocked = client.post(ROUTE + "/preview?stage=true", files=files())
        assert (blocked.status_code, blocked.json()["code"]) == (503, "staging_full")
        second = preview(client, previous_upload_id=first["upload_id"])
        assert second["upload_id"] != first["upload_id"]
        assert confirm(client, first).status_code == 404
        assert confirm(client, second).status_code == 201
        assert preview(client)["upload_id"]
    with TestClient(create_app(tmp_path / "tiny.sqlite3", staging_limits=StagingLimits(bytes=1))) as client:
        response = client.post(ROUTE + "/preview?stage=true", files=files())
        assert (response.status_code, response.json()["code"]) == (413, "staging_batch_too_large")
    blocks = [workbooks.Block({"id": "a"}, [("cell",)])]
    stage = WorkbookStaging(StagingLimits(count=2, bytes=retained_size(blocks)))
    stage.put(blocks)
    with pytest.raises(StagingError, match="staging is full"):
        stage.put(blocks)


def test_missing_malformed_unknown_and_restarted_upload_ids(tmp_path):
    database = tmp_path / "restart.sqlite3"
    with TestClient(create_app(database)) as client:
        staged = preview(client)
        mapping = reviewed(staged["blocks"])
        for fields, status, code in [({}, 422, "upload_id_missing"), ({"upload_id": "bad"}, 400, "upload_id_invalid"),
                                     ({"upload_id": None}, 400, "upload_id_invalid"),
                                     ({"upload_id": token_urlsafe(32)}, 404, "upload_not_found")]:
            response = client.post(ROUTE + "/confirm", json={**fields, "mapping": mapping})
            assert (response.status_code, response.json()["code"]) == (status, code)
        assert client.post(ROUTE + "/confirm", content=b"{}", headers={"Content-Type": "text/plain"}).status_code == 415
        assert client.post(ROUTE + "/confirm", content=b"x" * 500_001,
                           headers={"Content-Type": "application/json"}).status_code == 413
    with TestClient(create_app(database)) as restarted:
        assert confirm(restarted, staged).status_code == 404


def test_http_expiry_and_background_cleanup(tmp_path, monkeypatch):
    cleaned = Event()
    cleanup = WorkbookStaging.cleanup

    def observe(store):
        cleanup(store)
        if not store._uploads:
            cleaned.set()

    monkeypatch.setattr(WorkbookStaging, "cleanup", observe)
    with TestClient(create_app(tmp_path / "expiring.sqlite3", staging_limits=StagingLimits(ttl=1))) as client:
        staged = preview(client)
        assert staged["expires_in_seconds"] == 1
        assert cleaned.wait(timeout=5)
        response = confirm(client, staged)
        assert (response.status_code, response.json()["code"]) == (410, "upload_expired")


def test_concurrent_confirmations_only_store_once(tmp_path, monkeypatch):
    entered, finish = Event(), Event()
    store = Repository.store
    calls = []

    def slow(repository, *args, **kwargs):
        calls.append(1)
        entered.set()
        assert finish.wait(timeout=10)
        return store(repository, *args, **kwargs)

    monkeypatch.setattr(Repository, "store", slow)
    with TestClient(create_app(tmp_path / "concurrent.sqlite3")) as client:
        staged = preview(client)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(confirm, client, staged)
            try:
                assert entered.wait(timeout=10)
                competing = confirm(client, staged)
                assert (competing.status_code, competing.json()["code"]) == (409, "upload_in_use")
            finally:
                finish.set()
            assert future.result(timeout=10).status_code == 201
        repeated = confirm(client, staged)
        assert (repeated.status_code, repeated.json()["code"]) == (410, "upload_consumed")
        assert calls == [1]


def test_validation_conflict_database_rollback_and_retry(tmp_path, monkeypatch):
    database = tmp_path / "retry.sqlite3"
    with TestClient(create_app(database)) as client:
        initial = preview(client)
        assert confirm(client, initial).status_code == 201
        stage = preview(client, files(2500))
        mapping = reviewed(stage["blocks"])
        mapping["blocks"][0]["periods"] = [999]
        invalid = client.post(ROUTE + "/confirm", json={"upload_id": stage["upload_id"], "mapping": mapping})
        assert invalid.status_code == 422 and "Invalid source period" in invalid.text
        assert confirm(client, stage).status_code == 409
        prior = client.get("/api/cases/Listed:STAGE?synthetic=false").json()
        original = Repository._save_case

        def fail_after_write(*args, **kwargs):
            original(*args, **kwargs)
            raise sqlite.OperationalError("Simulated database failure before commit")

        with monkeypatch.context() as changed:
            changed.setattr(Repository, "_save_case", staticmethod(fail_after_write))
            failed = confirm(client, stage, replace=True)
            assert (failed.status_code, failed.json()["code"]) == (503, "upload_database_unavailable")
        assert client.get("/api/cases/Listed:STAGE?synthetic=false").json() == prior
        assert confirm(client, stage, replace=True).status_code == 201
        result = client.get("/api/cases/Listed:STAGE?synthetic=false").json()
        assert prior["case"]["statements"][0]["amounts"]["revenue"] == 12.34
        assert result["case"]["statements"][0]["amounts"]["revenue"] == 25.0


@pytest.mark.parametrize("source", ["synthetic", "moneycontrol"])
def test_single_parse_and_full_financial_and_provenance_equivalence(tmp_path, source):
    if source == "moneycontrol":
        paths = [Path("references/sample_imports") / f"tcs-{kind}.xlsx" for kind in ("profit-loss", "balance-sheet", "cash-flow")]
        if not all(path.is_file() for path in paths):
            pytest.skip("Original local Moneycontrol workbooks are required")
        batch = [("files", (path.name, path.read_bytes())) for path in paths]
    else:
        batch = files()
    staged_db = tmp_path / "staged.sqlite3"
    legacy_db = tmp_path / "legacy.sqlite3"
    detail_url = "/api/cases/Listed:STAGE?synthetic=false"
    with TestClient(create_app(staged_db)) as staged_client, TestClient(create_app(legacy_db)) as legacy_client:
        with patch.object(workbooks, "excel_file", wraps=workbooks.excel_file) as opened:
            staged = preview(staged_client, batch)
            assert opened.call_count == len(batch)
            result = confirm(staged_client, staged)
            assert result.status_code == 201, result.text
            assert opened.call_count == len(batch)
        old_preview = legacy_client.post(ROUTE + "/preview", files=batch)
        assert old_preview.json() == staged["blocks"]
        legacy = legacy_client.post(ROUTE, files=batch, data={"mapping": json.dumps(reviewed(old_preview.json()))})
        assert result.json() == legacy.json()
        detail = staged_client.get(detail_url).json()
        assert detail == legacy_client.get(detail_url).json()
        if source == "moneycontrol":
            assert detail["analysis"]["periods"][-1]["beneish"]["score"] is not None
            assert {item["basis"] for item in detail["series"]} == {"Standalone", "Consolidated"}
        staged_case = Repository(staged_db).get("Listed:STAGE")
        assert staged_case == Repository(legacy_db).get("Listed:STAGE")
        if source == "synthetic":
            row = staged_case.statements[0]
            assert row.amounts["inventory"] == 0
            assert row.provenance["revenue"].cell == "B3" and row.provenance["revenue"].raw_value == "1234"
        else:
            assert any(row.observations for row in staged_case.statements)


def test_preview_failures_do_not_fill_staging(tmp_path):
    with TestClient(create_app(tmp_path / "invalid.sqlite3", staging_limits=StagingLimits(count=1))) as client:
        corrupted = client.post(ROUTE + "/preview?stage=true", files=[("files", ("bad.xlsx", b"not a workbook"))])
        assert corrupted.status_code == 422
        large = client.post(ROUTE + "/preview?stage=true", files=[("files", ("oversize.xlsx", b"x" * 5_000_001))])
        assert large.status_code == 413
        assert preview(client)["upload_id"]
