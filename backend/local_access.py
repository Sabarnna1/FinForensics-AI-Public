"""Access and response boundaries for the single local operator."""

from ipaddress import ip_address
import re
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse


def loopback_origins(raw):
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    for origin in origins:
        try:
            parsed = urlsplit(origin)
            port = f":{parsed.port}" if parsed.port is not None else ""
            valid = (parsed.scheme in {"http", "https"} and parsed.hostname in {"localhost", "127.0.0.1"}
                     and parsed.port != 0 and origin == f"{parsed.scheme}://{parsed.hostname}{port}")
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("FINFORENSICS_CORS_ORIGINS must contain explicit loopback origins.")
    return origins


def is_document_path(path):
    segments = path.split("/")
    return len(segments) >= 5 and segments[1:3] == ["api", "cases"] and segments[4] == "documents"


class LocalOperatorAccess:
    def __init__(self, app, *, test_transport=False):
        self.app = app
        self.test_transport = test_transport

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        host = re.fullmatch(r"[a-z0-9.-]+(?::([1-9][0-9]{0,4}))?", hosts[0], re.ASCII | re.I) if len(hosts) == 1 else None
        if host is None or (host[1] is not None and int(host[1]) > 65535):
            response = JSONResponse({"code": "invalid_host", "detail": "A valid local Host is required."}, status_code=400)
        elif any(key == "forwarded" or key.startswith("x-forwarded-") for key in headers.keys()):
            response = JSONResponse({"code": "forwarding_denied", "detail": "Use a direct loopback connection."}, status_code=403)
        else:
            peer = (scope.get("client") or ("", 0))[0]
            try:
                local = ip_address(peer).is_loopback
            except ValueError:
                local = self.test_transport and peer == "testclient"
            if local:
                await self.app(scope, receive, send)
                return
            code = "document_local_only" if is_document_path(scope["path"]) else "api_local_only"
            response = JSONResponse({"code": code, "detail": "This API requires a loopback connection."}, status_code=403)
        await response(scope, receive, send)


class WorkspaceGatewayOnly:
    """Require a process-local capability that is never derived from HTTP input."""

    def __init__(self, app, boundary):
        self.app = app
        self.boundary = boundary

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("finforensics.workspace") is not self.boundary:
            await JSONResponse({"detail": "Workspace gateway required."}, status_code=403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


class SecurityResponseHeaders:
    def __init__(self, app, *, referrer_policy="no-referrer"):
        self.app = app
        self.referrer_policy = referrer_policy

    async def __call__(self, scope, receive, send):
        async def secured(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = self.referrer_policy
                if scope["path"].startswith("/api/"):
                    headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
            await send(message)

        await self.app(scope, receive, secured)


class BrowserWriteOrigin:
    def __init__(self, app, origins):
        self.app = app
        self.origins = frozenset(origins)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            own_origin = f"{scope['scheme']}://{headers.get('host', '')}"
            untrusted_origin = origin is not None and origin != own_origin and origin not in self.origins
            cross_site_without_origin = origin is None and headers.get("sec-fetch-site") == "cross-site"
            if len(headers.getlist("origin")) > 1 or untrusted_origin or cross_site_without_origin:
                response = JSONResponse({"detail": "This browser origin may not modify local financial data.",
                                         "code": "browser_origin_denied"}, status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
