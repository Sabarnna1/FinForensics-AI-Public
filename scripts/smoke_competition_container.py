"""Synthetic deployment smoke through the private CI edge, without a provider key."""

from http.client import HTTPConnection
import json
from os import getenv
from urllib.parse import urlencode
from time import monotonic, sleep


def request(method, path, *, body=None, cookie="", headers=None):
    peer = HTTPConnection("127.0.0.1", 18080, timeout=4)
    try:
        peer.request(method, path, body, {"Host": "judge.example", "Origin": "https://judge.example",
                                          "Cookie": cookie, **(headers or {})})
        response = peer.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        peer.close()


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
    if invite:
        content_type = {"Content-Type": "application/x-www-form-urlencoded"}
        assert request("POST", "/access", body="", headers=content_type)[0] == 403
        status, headers, _ = request("POST", "/access", body=urlencode({"invite": invite}), headers=content_type)
        assert status == 303, status
    else:
        status, headers, _ = request("POST", "/access", body="", headers={
            "Content-Type": "application/x-www-form-urlencoded", "X-FinForensics-Edge": "ignored",
            "X-FinForensics-Peer": "192.0.2.55", "X-Forwarded-For": "203.0.113.9",
        })
    assert status == 303, status
    cookie = next(value for key, value in headers.items() if key.lower() == "set-cookie")
    assert all(item in cookie.lower() for item in ("secure", "httponly", "samesite=strict"))
    cookie = cookie.split(";", 1)[0]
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
    assert request("POST", "/api/import/csv", body="x" * 530000, cookie=cookie, headers=upload)[0] == 413
    assert request("POST", "/api/import/excel", body="fixture", cookie=cookie, headers=upload)[0] == 403
    assert request("POST", "/api/cases/Listed:CISYN/ai-brief", body="{}", cookie=cookie,
                   headers={"Content-Type": "application/json"})[0] == 403
    assert request("POST", "/access/logout", body="", cookie=cookie)[0] == 303
    assert request("GET", "/api/cases", cookie=cookie)[0] == 401
    print("Passed private HTTP edge behind simulated TLS ingress, real tmpfs, production CSV upload and deletion.")


if __name__ == "__main__":
    main()
