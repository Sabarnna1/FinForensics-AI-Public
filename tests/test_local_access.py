from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
import pytest

from backend import imports, main


def financial_csv():
    return ("company,symbol,universe,sector,fiscal_year,basis,source,revenue\n"
            "Synthetic local fixture,LOCAL,Listed,Unknown,2026,Standalone,Local fixture,100\n")


def test_cross_site_form_cannot_create_case_but_allowed_browser_can(tmp_path):
    with TestClient(main.create_app(tmp_path / "origin.sqlite3")) as client:
        url = "/api/import/csv"
        files = {"file": ("local.csv", financial_csv())}
        for origin in ("https://untrusted.example", "null"):
            rejected = client.post(url, files=files, headers={"Origin": origin})
            assert rejected.status_code == 403
            assert rejected.json()["code"] == "browser_origin_denied"
            assert "access-control-allow-origin" not in rejected.headers
        assert client.post(url, files=files, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.get("/api/cases?synthetic=false").json() == []
        allowed = client.post(url, files=files, headers={"Origin": "http://127.0.0.1:3000"})
        assert allowed.status_code == 201
        assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
        assert client.post(url, files=files, headers={"Origin": "http://testserver"}).status_code == 201


def test_loopback_host_validation_blocks_nonlocal_host_header(tmp_path):
    with TestClient(main.create_app(tmp_path / "host.sqlite3", allowed_hosts=["localhost", "127.0.0.1"]),
                    base_url="http://127.0.0.1:9000") as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health", headers={"Host": "127.0.0.1:65535"}).status_code == 200
        for host in ("127.0.0.1:65536", "127.0.0.1:", "[::1]:9000"):
            assert client.get("/api/health", headers={"Host": host}).status_code == 400
        assert client.get("/api/cases", headers={"Host": "untrusted.example:9000"}).status_code == 400
        assert client.post("/api/import/csv", files={"file": ("local.csv", financial_csv())},
                           headers={"Host": "untrusted.example:9000", "Origin": "http://untrusted.example:9000"}).status_code == 400
        assert client.get("/api/cases?synthetic=false").json() == []


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/cases?synthetic=false"),
    ("GET", "/api/cases/Listed:LOCAL/export/xlsx"),
    ("POST", "/api/import/workbooks/confirm"),
    ("POST", "/api/cases/Listed:LOCAL/integrated/prepare"),
    ("GET", "/api/cases/Listed:LOCAL/documents"),
])
def test_external_peers_cannot_use_any_local_api(tmp_path, method, path):
    app = main.create_app(tmp_path / "external.sqlite3")
    with TestClient(app, base_url="http://127.0.0.1:9000", client=("192.0.2.25", 1234)) as client:
        denied = client.request(method, path)
        assert denied.status_code == 403
        assert denied.json()["code"] in {"api_local_only", "document_local_only"}
        assert denied.headers["cache-control"] == "no-store"
        assert "access-control-allow-origin" not in denied.headers


@pytest.mark.parametrize("header", ["forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto"])
def test_proxy_metadata_cannot_enter_the_local_boundary(tmp_path, header):
    with TestClient(main.create_app(tmp_path / "proxy.sqlite3")) as client:
        denied = client.get("/api/health", headers={header: "synthetic test marker"})
        assert denied.status_code == 403 and denied.json()["code"] == "forwarding_denied"


@pytest.mark.parametrize(("setting", "value"), [
    ("FINFORENSICS_RELEASE_MODE", "protected"),
    ("FINFORENSICS_RELEASE_MODE", "public"),
    ("FINFORENSICS_CORS_ORIGINS", "*"),
    ("FINFORENSICS_CORS_ORIGINS", "https://untrusted.example"),
    ("FINFORENSICS_CORS_ORIGINS", "http://localhost:"),
])
def test_unsupported_release_configuration_fails_before_database_init(tmp_path, monkeypatch, setting, value):
    database = tmp_path / "unavailable.sqlite3"
    monkeypatch.setenv(setting, value)
    with pytest.raises(ValueError):
        main.create_app(database)
    assert not database.exists()


def test_database_cannot_live_in_frontend_static_assets():
    database = main.Path(main.__file__).resolve().parents[1] / "public" / "synthetic-release-test.sqlite3"
    with pytest.raises(ValueError, match="outside web-served directories"):
        main.create_app(database)
    assert not database.exists()


def test_private_inputs_and_database_failures_are_redacted(tmp_path, monkeypatch, caplog):
    marker = "synthetic-private-request-marker"
    with TestClient(main.create_app(tmp_path / "redact.sqlite3")) as client:
        invalid = client.get("/api/cases", params={"synthetic": marker})
        assert invalid.status_code == 422
        assert "synthetic" in invalid.json()["detail"][0]["loc"]
        assert marker not in invalid.text and "input" not in invalid.json()["detail"][0]
        for reply in (invalid, client.get("/api/health")):
            assert reply.headers["cache-control"] == "no-store"
            assert reply.headers["x-content-type-options"] == "nosniff"
            assert reply.headers["x-frame-options"] == "DENY"
            assert reply.headers["referrer-policy"] == "no-referrer"
            assert "default-src 'none'" in reply.headers["content-security-policy"]

        def failed_list(_self):
            raise main.sqlite.OperationalError(marker)

        monkeypatch.setattr(main.Repository, "list_latest", failed_list)
        unavailable = client.get("/api/cases?synthetic=false")
        assert unavailable.status_code == 503
        assert marker not in unavailable.text and marker not in caplog.text


def test_transport_rejects_oversized_body_and_stream_without_content_length(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "REQUEST_LIMIT", 1024)
    with TestClient(main.create_app(tmp_path / "body.sqlite3")) as client:
        assert client.post("/api/import/csv", files={"file": ("oversize.csv", b"a" * 1024)}).status_code == 413
        chunks = (b"a" * 768 for _ in range(2))
        stream = client.post("/api/import/workbooks/confirm", content=chunks, headers={"Content-Type": "application/json"})
        assert stream.status_code == 413
        assert client.post("/api/import/csv", files={"file": ("local.csv", financial_csv())}).status_code == 201


def test_incomplete_ooxml_is_a_client_error_and_preview_remains_available(tmp_path):
    bad = BytesIO()
    with ZipFile(bad, "w") as archive:
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
    book = Workbook()
    sheet = book.active
    sheet.title = "Standalone"
    sheet.append(["Indicator", "Mar 25", "Mar 26"])
    sheet.append(["Net Sales", 100, 120])
    good = BytesIO()
    book.save(good)
    with TestClient(main.create_app(tmp_path / "malformed.sqlite3")) as client:
        url = "/api/import/workbooks/preview?stage=true"
        failed = client.post(url, files={"files": ("incomplete.xlsx", bad.getvalue())})
        assert failed.status_code == 422
        assert failed.json()["detail"] == "The file could not be read as a supported workbook"
        response = client.post(url, files={"files": ("fake/source.xlsx", good.getvalue())})
        assert response.status_code == 200, response.text
        assert {item["file"] for item in response.json()["blocks"]} == {"source.xlsx"}


def test_financial_xlsx_exports_control_characters_and_literal_error_markers(tmp_path):
    with TestClient(main.create_app(tmp_path / "sheet-text.sqlite3")) as client:
        source = "Source\x01page"
        case = {"company": "Synthetic local fixture", "symbol": "LOCAL", "universe": "Listed",
                "statements": [{"fiscal_year": 2026, "basis": "Standalone", "source": source, "amounts": {"revenue": 0},
                                "provenance": {"revenue": {"file": "=literal.xlsx", "sheet": "Sheet1", "cell": "A1",
                                               "label": "#N/A", "unit": "crores", "raw": 0}}}]}
        assert client.post("/api/cases", json=case).status_code == 201
        route = "/api/cases/Listed:LOCAL"
        result = client.get(route + "/export/xlsx?synthetic=false")
        assert result.status_code == 200
        book = load_workbook(BytesIO(result.content), read_only=True)
        try:
            entries = [cell for row in book.active.iter_rows() for cell in row if cell.value is not None]
            assert any(cell.value == "Source\\u0001page" for cell in entries)
            assert any(cell.value == "#N/A" and cell.data_type == "s" for cell in entries)
            assert any(cell.value == "'=literal.xlsx" and cell.data_type == "s" for cell in entries)
        finally:
            book.close()
        assert client.get(route + "?synthetic=false").json()["case"]["statements"][0]["source"] == source


def test_declared_xlsx_archive_limits_run_before_workbook_reader(tmp_path, monkeypatch):
    content = BytesIO()
    book = Workbook()
    book.save(content)
    for bound in ("MAX_XLSX_ENTRIES", "MAX_XLSX_EXPANDED"):
        with monkeypatch.context() as limits:
            limits.setattr(imports, bound, 1)
            # The reader should never see an archive rejected by the container limits.
            def unexpected_reader(*args, **kwargs):
                raise AssertionError("Workbook reader should not run")

            limits.setattr(imports.pd, "ExcelFile", unexpected_reader)
            with TestClient(main.create_app(tmp_path / "archive-limit.sqlite3")) as client:
                response = client.post("/api/import/workbooks/preview?stage=true",
                                       files={"files": ("bounded.xlsx", content.getvalue())})
                assert response.status_code == 422
                assert "Expanded workbook exceeds" in response.json()["detail"]
