"""Single-process, same-origin competition workspace gateway."""

import asyncio
from collections import deque
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from ipaddress import ip_address
from pathlib import Path
import logging
import re
from secrets import token_hex, token_urlsafe
import shutil
from time import monotonic, time
from urllib.parse import parse_qs, urlsplit

from starlette.applications import Starlette
from starlette.requests import ClientDisconnect, Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .hosted_config import HostedConfig, PAUSE_MARKER, TOKEN, digest, private_directory, storage_layout
from .local_access import SecurityResponseHeaders

COOKIE = "__Host-finforensics"
ACCESS = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FinForensics AI workspace access</title>
<main><h1>FinForensics AI</h1><h2>Temporary competition workspace</h2>
<p>Storage is temporary. Closing this page does not delete your workspace.
To remove it, choose Delete workspace. Download any reports you need first.</p>
<p>Do not enter confidential information. File uploads and hosted AI are disabled in this preview.</p>
<form method="post" action="/access">{credential}
<button>Start investigation</button></form></main></html>"""
INVITE_FORM = """<label for="invite">Individual invitation code</label>
<input id="invite" name="invite" type="password" autocomplete="off" required maxlength="43">"""
# Phase A sends only these bounded JSON operations through the external write
# boundary. All multipart imports, extraction jobs, and hosted actions are denied.
PREVIEW_WRITE = re.compile(
    r"/api/cases/[^/]+/documents/(?:"
    r"(?:[^/]+/)?integrated/(?:prepare|reconcile|reports(?:/[a-f0-9]+/pdf)?)"
    r"|[^/]+/lexical/(?:status|search|citation))"
)


def denied(status=403, message="Workspace access denied."):
    return JSONResponse({"detail": message}, status_code=status)


@dataclass
class Workspace:
    path: Path
    api: object
    lifespan: object
    boundary: object
    expiry: float
    touched: float
    requests: int = 0
    revoked: bool = False
    lane: asyncio.Lock = field(default_factory=asyncio.Lock)


def remove_workspace(root, path):
    if path.parent != root or not re.fullmatch(r"[a-f0-9]{32}", path.name):
        raise ValueError("Invalid workspace cleanup target.")
    private_directory(path)
    shutil.rmtree(path)


def workspace_disk_bytes(path):
    total = 0
    for entry in path.rglob("*"):
        if not entry.is_symlink() and entry.is_file():
            total += entry.stat().st_size
    return total


class Workspaces:
    def __init__(self, config, factory, clock=monotonic):
        self.config = config
        self.invites, self.root = storage_layout(config.root)
        self.factory = factory
        self.clock = clock
        self.sessions = {}
        self.guard = asyncio.Lock()
        self.slots = asyncio.Semaphore(config.concurrent_requests)
        self.creations = deque()

    def paused(self):
        marker = self.config.root / PAUSE_MARKER
        return marker.exists() or marker.is_symlink()

    def permitted(self, workspace):
        now = self.clock()
        return (not workspace.revoked and now < workspace.expiry
                and now - workspace.touched < self.config.idle
                and (workspace.path / "access").is_file())

    def authenticate(self, request):
        supplied = request.cookies.get(COOKIE, "")
        if not TOKEN.fullmatch(supplied):
            return None
        workspace = self.sessions.get(digest(supplied))
        return workspace if workspace and self.permitted(workspace) else None

    async def reap(self, *, all_workspaces=False):
        # An in-flight response owns its workspace until the ASGI call returns.
        async with self.guard:
            for key, workspace in list(self.sessions.items()):
                if not workspace.requests and (all_workspaces or not self.permitted(workspace)):
                    del self.sessions[key]
                    await workspace.lifespan.__aexit__(None, None, None)
                    remove_workspace(self.root, workspace.path)

    async def create(self, invite):
        await self.reap()
        async with self.guard:
            if self.paused() or len(self.sessions) >= self.config.max_workspaces:
                return None, 503
            now = self.clock()
            while self.creations and self.creations[0] <= now - 60:
                self.creations.popleft()
            if len(self.creations) >= self.config.creations_per_minute:
                return None, 429
            if self.config.access_mode == "invitation":
                flag = self.invites / digest(invite)
                try:
                    expiry = int(flag.read_bytes()) if not flag.is_symlink() and flag.stat().st_size <= 12 else 0
                except (ValueError, OSError):
                    expiry = 0
                if not time() < expiry <= time() + 172800:
                    return None, 403
                # Consume before initialization. A failed invitation requires reissue.
                flag.unlink()
            self.creations.append(now)
            path = self.root / token_hex(16)
            path.mkdir(mode=0o700)
            boundary = object()
            try:
                api = self.factory(path / "workspace.sqlite3", boundary)
                lifespan = api.router.lifespan_context(api)
                await lifespan.__aenter__()
                try:
                    (path / "access").touch(mode=0o600, exist_ok=False)
                except BaseException:
                    await lifespan.__aexit__(None, None, None)
                    raise
            except BaseException as error:
                remove_workspace(self.root, path)
                if not isinstance(error, Exception):
                    raise
                logging.getLogger(__name__).error("Competition workspace initialization failed.")
                return None, 503
            token = token_urlsafe(32)
            now = self.clock()
            if self.paused():
                await lifespan.__aexit__(None, None, None)
                remove_workspace(self.root, path)
                return None, 503
            self.sessions[digest(token)] = Workspace(path, api, lifespan, boundary, now + self.config.lifetime, now)
            return token, 201


async def limited_body(request, maximum):
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(body) > maximum:
            raise ValueError("Request body exceeds the limit.")
        body.extend(chunk)
    return bytes(body)


def create_gateway(config, *, test_uploads=False, clock=monotonic, workspace_factory=None):
    """Production factory calls this without test overrides."""
    hostname = urlsplit(config.origin).hostname
    host = urlsplit(config.origin).netloc
    if workspace_factory is None:
        from .main import create_app

        def workspace_factory(database, boundary):
            return create_app(database, allowed_hosts=[hostname], _workspace_boundary=boundary)

    registry = Workspaces(config, workspace_factory, clock)

    @asynccontextmanager
    async def lifespan(_application):
        lock = config.root / ".gateway-lock"
        lock.mkdir(mode=0o700)
        if any(registry.root.iterdir()):
            lock.rmdir()
            raise RuntimeError("Stop and recover leftover competition workspace storage offline.")

        async def cleanup():
            while True:
                await asyncio.sleep(15)
                try:
                    await registry.reap()
                except Exception:
                    logging.getLogger(__name__).error("Competition workspace cleanup requires operator attention.")
        task = asyncio.create_task(cleanup())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await registry.reap(all_workspaces=True)
            lock.rmdir()

    async def access(request):
        if request.url.query:
            return denied(400, "Invitation codes belong in the access form.")
        if request.method == "GET":
            credential = INVITE_FORM if config.access_mode == "invitation" else ""
            return HTMLResponse(ACCESS.format(credential=credential), headers={"Content-Security-Policy":
                "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})
        if registry.authenticate(request):
            return RedirectResponse("/", 303)
        if request.headers.get("content-type") != "application/x-www-form-urlencoded":
            return denied(415, "Use the invitation form.")
        try:
            body = await limited_body(request, 128)
            invite = None
            if config.access_mode == "invitation":
                fields = parse_qs(body.decode("ascii"), strict_parsing=True, max_num_fields=1)
                invite, = fields["invite"]
                if not TOKEN.fullmatch(invite):
                    raise ValueError
            elif body:
                raise ValueError
        except (ValueError, KeyError, ClientDisconnect):
            return denied()
        token, status = await registry.create(invite)
        if not token:
            if status == 429:
                response = denied(429, "Workspace creation is temporarily rate limited.")
                response.headers["Retry-After"] = "60"
                return response
            return denied(status, "Workspace unavailable." if status == 503 else "Invitation is invalid or expired.")
        response = RedirectResponse("/", 303)
        response.set_cookie(COOKIE, token, max_age=config.lifetime, path="/", secure=True, httponly=True, samesite="strict")
        return response

    async def logout(request):
        workspace = registry.authenticate(request)
        if workspace:
            workspace.revoked = True
            await registry.reap()
        response = RedirectResponse("/access", 303)
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return response

    async def landing(request):
        if not registry.authenticate(request):
            return RedirectResponse("/access", 303)
        return FileResponse(config.frontend / "index.html")

    async def favicon(_request):
        icon = config.frontend / "favicon.ico"
        return FileResponse(icon) if icon.is_file() else denied(404, "Not found.")

    app = Starlette(routes=[Route("/", landing), Route("/access", access, methods=["GET", "POST"]),
                            Route("/access/logout", logout, methods=["POST"]), Route("/favicon.ico", favicon),
                            Mount("/_next/static", app=StaticFiles(directory=config.frontend / "_next" / "static",
                                                                   check_dir=False))],
                    lifespan=lifespan)

    async def gateway(scope, receive, send):
        if scope["type"] == "lifespan":
            return await app(scope, receive, send)
        if scope["type"] != "http":
            return await send({"type": "websocket.close", "code": 1008})

        request = Request(scope, receive)
        headers = request.headers
        try:
            loopback = ip_address((scope.get("client") or ("", 0))[0]).is_loopback
        except ValueError:
            loopback = False
        if not loopback or headers.getlist("host") != [host] or any(
            key == "forwarded" or key.startswith("x-forwarded-") for key in headers
        ):
            return await denied()(scope, receive, send)
        if request.method not in {"GET", "HEAD"} and headers.getlist("origin") != [config.origin]:
            return await denied()(scope, receive, send)
        path = scope["path"]
        if registry.paused() and path != "/access/logout":
            return await denied(503, "Competition workspaces are paused.")(scope, receive, send)
        inner_scope = {**scope, "scheme": "https"}
        if not path.startswith("/api/"):
            return await app(inner_scope, receive, send)

        workspace = registry.authenticate(request)
        if workspace is None:
            return await denied(401, "Workspace session expired or missing. Open /access.")(scope, receive, send)
        if (re.search(r"/(?:hosted|synthesis)(?:/|$)", path)
                or re.search(r"/ai-brief(?:/regenerate)?$", path)
                or re.search(r"/cleanup/?$", path)):
            return await denied()(scope, receive, send)
        if request.method not in {"GET", "HEAD"} and not test_uploads:
            if (request.method != "POST" or not PREVIEW_WRITE.fullmatch(path)
                    or headers.get("content-type", "").split(";")[0] != "application/json"):
                return await denied(403, "Uploads and administrative actions are disabled.")(scope, receive, send)
            try:
                body = await limited_body(request, 128_000)
            except (ValueError, ClientDisconnect):
                return await denied(413, "The request is too large or incomplete.")(scope, receive, send)

            original_receive = receive
            delivered = False

            async def receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await original_receive()

        if not registry.permitted(workspace):
            return await denied(401, "Workspace session expired. Open /access.")(scope, receive, send)
        if workspace.requests >= 3:
            return await denied(429, "The workspace is busy. Try again.")(scope, receive, send)
        workspace.requests += 1
        lane = slot = False
        try:
            try:
                async with asyncio.timeout(6):
                    await workspace.lane.acquire()
                    lane = True
                    await registry.slots.acquire()
                    slot = True
            except TimeoutError:
                return await denied(429, "The service is busy. Try again.")(scope, receive, send)
            if not registry.permitted(workspace):
                return await denied(401, "Workspace session expired. Open /access.")(scope, receive, send)
            if registry.paused():
                return await denied(503, "Competition workspaces are paused.")(scope, receive, send)
            if request.method == "POST" and not test_uploads and not path.endswith("/pdf"):
                try:
                    usage = workspace_disk_bytes(workspace.path)
                except OSError:
                    return await denied(503, "Workspace storage unavailable.")(scope, receive, send)
                if usage >= config.workspace_bytes:
                    return await denied(507, "Workspace storage limit reached. Download reports before deletion.")(scope, receive, send)
            workspace.touched = clock()
            try:
                await workspace.api({**inner_scope, "finforensics.workspace": workspace.boundary}, receive, send)
            except Exception:
                # FastAPI emits its generic 500 before propagating an unhandled error.
                logging.getLogger(__name__).error("Competition workspace request failed.")
        finally:
            if slot:
                registry.slots.release()
            if lane:
                workspace.lane.release()
            workspace.requests -= 1

    return SecurityResponseHeaders(gateway, referrer_policy="same-origin")


def create_hosted_app():
    return create_gateway(HostedConfig.from_env())
