"""Synthetic deployment smoke through the private CI edge, without a provider key."""

from http.client import HTTPConnection
import json
from os import getenv
from urllib.parse import urlencode
from time import monotonic, sleep


def request(method, path, *, body=None, cookie="", headers=None):
    sleep(0.14)
    peer = HTTPConnection("127.0.0.1", 18080, timeout=4)
    try:
        peer.request(method, path, body, {"Host": "judge.example", "Origin": "https://judge.example",
                                          "Cookie": cookie, **(headers or {})})
        response = peer.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        peer.close()


def session(response):
    status, headers, _ = response
    assert status == 303, status
    cookie = next(value for key, value in headers.items() if key.lower() == "set-cookie")
    assert all(item in cookie.lower() for item in ("secure", "httponly", "samesite=strict"))
    return cookie.split(";", 1)[0]


def main():
    end = monotonic() + 45
    started = monotonic()
    while monotonic() < end:
        try:
            if request("GET", "/readyz")[0] == 200:
                break
        except OSError:
            pass
        sleep(1)
    else:
        raise SystemExit("The container edge did not become ready.")
    print(f"Container readiness seconds: {monotonic() - started:.2f}")
    assert request("GET", "/api/cases")[0] == 401
    assert request("GET", "/readyz", headers={"Host": "foreign.example"})[0] == 421
    probe = {"Host": "healthcheck.railway.app"}
    assert request("GET", "/readyz", headers=probe)[0] == 200
    assert request("HEAD", "/readyz", headers=probe)[0] == 200
    assert request("GET", "/readyz", headers=probe)[2] == b'{"status":"ready"}'
    for method, path in (
        ("POST", "/readyz"), ("GET", "/readyz?detail=1"), ("GET", "/readyz/"),
        ("GET", "/"), ("POST", "/access"), ("GET", "/api/cases"),
        ("GET", "/workspace/capabilities"), ("GET", "/_next/static/probe.js"),
    ):
        assert request(method, path, headers=probe)[0] == 421, (method, path)
    print("Railway alternate Host passes only exact GET and HEAD readiness through the private gateway.")
    status, headers, page = request("GET", "/access")
    assert status == 200 and b"/access.css" in page and b"Closing the tab leaves it active" in page
    assert "style-src 'self'" in next(value for key, value in headers.items()
                                     if key.lower() == "content-security-policy")
    assert request("GET", "/access.css")[0] == 200
    invite = getenv("FINFORENSICS_SMOKE_INVITE")
    content_type = {"Content-Type": "application/x-www-form-urlencoded"}
    if getenv("FINFORENSICS_SMOKE_STORAGE_FULL") == "1":
        status, _, body = request("POST", "/access", body="", headers=content_type)
        assert status == 507 and b"Temporary storage is full" in body
        print("Shared tmpfs low headroom denied new workspace admission with 507.")
        return
    if invite:
        assert request("POST", "/access", body="", headers=content_type)[0] == 403
        cookie = session(request("POST", "/access", body=urlencode({"invite": invite}), headers=content_type))
    else:
        assert b"Individual invitation code" not in page
        cookie = session(request("POST", "/access", body="", headers={
            **content_type, "X-FinForensics-Edge": "ignored",
            "X-FinForensics-Peer": "192.0.2.55", "X-Forwarded-For": "203.0.113.9",
        }))
    second = None
    if getenv("FINFORENSICS_SMOKE_SHARED") == "1":
        second = session(request("POST", "/access", body="", headers=content_type))
        assert second != cookie
        response = request("POST", "/access", body="", headers={**content_type, "X-Forwarded-For": "198.51.100.25"})
        assert response[0] == 503 and b"All workspaces are in use" in response[2] and b"Try again" in response[2]
        assert request("GET", "/access", cookie=cookie)[0] == 303
        status, headers, _ = request("POST", "/access", body="", cookie=cookie, headers=content_type)
        assert status == 303 and not any(k.lower() == "set-cookie" for k in headers)
        assert request("POST", "/access", body="", headers={**content_type, "Origin": "https://foreign.example"})[0] == 403
        assert request("GET", "/readyz")[0] == 200
    status, _, body = request("GET", "/workspace/capabilities", cookie=cookie)
    available = json.loads(body)
    uploads = not invite or getenv("FINFORENSICS_SMOKE_UPLOADS") == "1"
    assert status == 200 and available["financial_uploads"] == uploads and not available["hosted_analysis"]
    if not uploads:
        assert request("POST", "/api/import/csv", body="", cookie=cookie, headers=content_type)[0] == 403
        assert request("POST", "/access/logout", body="", cookie=cookie)[0] == 303
        assert request("GET", "/api/cases", cookie=cookie)[0] == 401
        print("Invitation-only runtime denied public creation and uploads, and revoked the session.")
        return
    boundary = "SyntheticBoundary"
    data = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"case.csv\"\r\n"
            "Content-Type: text/csv\r\n\r\n"
            "company,symbol,universe,sector,fiscal_year,basis,source,currency,revenue\r\n"
            "Synthetic CI,CISYN,Listed,Industrial,2026,Consolidated,Synthetic fixture,INR,12\r\n"
            f"--{boundary}--\r\n")
    upload = {"Content-Type": "multipart/form-data; boundary=" + boundary}
    status, _, body = request("POST", "/api/import/csv", body=data, cookie=cookie, headers=upload)
    assert status == 201, (status, body[:200])
    assert json.loads(body)[0]["symbol"] == "CISYN"
    if second:
        assert json.loads(request("GET", "/api/cases?synthetic=false", cookie=second)[2]) == []
        imported = request("POST", "/api/import/csv", body=data.replace("Synthetic CI", "Synthetic independent"),
                           cookie=second, headers=upload)
        assert imported[0] == 201
        assert json.loads(imported[2])[0]["company"] == "Synthetic independent"
        assert json.loads(request("GET", "/api/cases?synthetic=false", cookie=cookie)[2])[0]["company"] == "Synthetic CI"
        assert request("POST", "/access/logout", body="", cookie=second)[0] == 303
        assert request("GET", "/api/cases", cookie=second)[0] == 401
        print("Two anonymous sessions stayed isolated; capacity, same-session reuse, and cross-origin denial passed.")
    assert request("POST", "/api/import/csv", body="x" * 530000, cookie=cookie, headers=upload)[0] == 413
    assert request("POST", "/api/import/excel", body="fixture", cookie=cookie, headers=upload)[0] == 403
    assert request("POST", "/api/cases/Listed:CISYN/ai-brief", body="{}", cookie=cookie,
                   headers={"Content-Type": "application/json"})[0] == 403
    assert request("POST", "/access/logout", body="", cookie=cookie)[0] == 303
    assert request("GET", "/api/cases", cookie=cookie)[0] == 401
    print("Passed private HTTP edge behind simulated TLS ingress, real tmpfs, production CSV upload and deletion.")


if __name__ == "__main__":
    main()
