"""Single-process, same-origin competition workspace gateway."""

import asyncio
from collections import deque
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from ipaddress import ip_address
from pathlib import Path
from hmac import compare_digest
from html import escape
import logging
import os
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

from .hosted_config import HostedConfig, PAUSE_MARKER, TOKEN, digest, enabled, private_directory, storage_layout
from .hosted_policy import MIB, available_bytes, rules, storage_bytes
from .local_access import SecurityResponseHeaders

COOKIE = "__Host-finforensics"
ACCESS = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>FinForensics AI – Investigation workspace</title><link rel="stylesheet" href="/access.css"></head>
<body><main><header><p class="brand">FinForensics <strong>AI</strong></p><h1>Start an investigation</h1></header>
<section>{alert}<form method="post" action="/access">{credential}<button>{action}</button></form>
{capabilities}
<p class="notice">Your workspace expires after {idle} minutes of inactivity or {maximum} minutes total.
Closing the tab leaves it active. Use Delete workspace to remove it early, and download reports before it expires.</p>
<p class="notice">Use synthetic or non-confidential data. {processing}</p></section></main></body></html>"""
INVITE_FORM = """<label for="invite">Individual invitation code</label>
<input id="invite" name="invite" type="password" autocomplete="off" required maxlength="43">"""
BODY_DEADLINE = 8
UPLOAD_RESERVATION = 4 * MIB
WRITE_RESERVATION = 2 * MIB
PROVIDER_PAUSE = ".provider-paused"
MAX_RATE_KEYS = 128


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
    reads: deque = field(default_factory=deque)
    writes: deque = field(default_factory=deque)


def admit_rate(events, now, maximum):
    while events and events[0] <= now - 60:
        events.popleft()
    if len(events) >= maximum:
        return False
    events.append(now)
    return True


def remove_workspace(root, path):
    if path.parent != root or not re.fullmatch(r"[a-f0-9]{32}", path.name):
        raise ValueError("Invalid workspace cleanup target.")
    private_directory(path)
    shutil.rmtree(path)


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
        self.clients = {}
        self.ingesting = asyncio.Semaphore(1)
        self.reservations = 0

    def admit_client(self, identity, action, maximum):
        now = self.clock()
        for key, events in list(self.clients.items()):
            while events and events[0] <= now - 60:
                events.popleft()
            if not events:
                del self.clients[key]
        key = (identity, action)
        if key not in self.clients and len(self.clients) >= MAX_RATE_KEYS:
            return False
        return admit_rate(self.clients.setdefault(key, deque()), now, maximum)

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
            if self.config.uploads:
                try:
                    free = available_bytes(self.root)
                except OSError:
                    return None, 503
                if free is not None and free < WRITE_RESERVATION + self.reservations:
                    return None, 507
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
    lengths = request.headers.getlist("content-length")
    transfer = request.headers.getlist("transfer-encoding")
    if (len(lengths) > 1 or (transfer and (lengths or transfer != ["chunked"]))
            or lengths and not re.fullmatch(r"0|[1-9][0-9]{0,8}", lengths[0])):
        raise ValueError("Malformed request framing.")
    if lengths and int(lengths[0]) > maximum:
        raise OverflowError
    body = bytearray()
    async with asyncio.timeout(BODY_DEADLINE):
        async for chunk in request.stream():
            if len(chunk) + len(body) > maximum:
                raise OverflowError
            body.extend(chunk)
    if lengths and len(body) != int(lengths[0]):
        raise ValueError("Request length does not match the body.")
    return bytes(body)


def create_gateway(config, *, test_uploads=False, clock=monotonic, workspace_factory=None,
                   provider_settings=None, provider_budget=None):
    """Production factory calls this without test overrides."""
    hostname = urlsplit(config.origin).hostname
    host = urlsplit(config.origin).netloc
    inference = provider_settings is not None and provider_budget is not None
    if inference and not config.edge_token:
        raise ValueError("Hosted inference requires authenticated competition ingress.")
    if workspace_factory is None:
        from .main import create_app

        def workspace_factory(database, boundary):
            dispatch = (provider_budget, database.parent.name) if inference else None
            return create_app(database, allowed_hosts=[hostname], _workspace_boundary=boundary,
                              _workspace_provider=provider_settings, _workspace_dispatch=dispatch,
                              _workspace_extraction=test_uploads)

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

    def access_page(message="", status=200, retry_after=None):
        credential = INVITE_FORM if config.access_mode == "invitation" else ""
        alert = f'<p class="alert" role="alert">{escape(message)}</p>' if message else ""
        processing = ("Hosted AI sends evidence to Groq only after approval." if inference else
                      "Hosted AI is disabled for this deployment.")
        capabilities = ("<p class=\"notice\">Import a financial CSV or enter figures manually. "
                        "The runnable release supports workbooks, annual reports and documentary investigations.</p>"
                        if config.uploads else "")
        headers = {"Content-Security-Policy":
                   "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"}
        if retry_after is not None:
            headers["Retry-After"] = str(retry_after)
        return HTMLResponse(
            ACCESS.format(credential=credential, alert=alert, idle=config.idle // 60,
                          maximum=config.lifetime // 60, processing=processing, capabilities=capabilities,
                          action="Try again" if status in {429, 503, 507} else "Start investigation"),
            status_code=status, headers=headers,
        )

    async def access_css(_request):
        return FileResponse(Path(__file__).with_name("hosted_access.css"), media_type="text/css")

    async def access(request):
        if request.url.query:
            return denied(400, "Invitation codes belong in the access form.")
        if registry.authenticate(request):
            return RedirectResponse("/", 303)
        if request.method in {"GET", "HEAD"}:
            return access_page()
        if request.headers.get("content-type") != "application/x-www-form-urlencoded":
            return denied(415, "Use the access form.")
        try:
            if registry.ingesting.locked():
                return access_page("Another request is being received. Try again shortly.", 429, 5)
            async with registry.ingesting:
                body = await limited_body(request, 128)
            invite = None
            if config.access_mode == "invitation":
                fields = parse_qs(body.decode("ascii"), strict_parsing=True, max_num_fields=1)
                invite, = fields["invite"]
                if not TOKEN.fullmatch(invite):
                    raise ValueError
            elif body:
                raise ValueError
        except OverflowError:
            return denied(413, "The access form is too large.")
        except (ValueError, KeyError, ClientDisconnect, TimeoutError):
            return access_page("Enter a valid invitation code and try again." if config.access_mode == "invitation"
                               else "The request could not be read. Try again.", 403)
        token, status = await registry.create(invite)
        if not token:
            if status == 429:
                return access_page("Workspace creation is temporarily rate limited. Try again in a minute.", 429, 60)
            if status == 403:
                return access_page("This invitation is invalid, expired or already used. Ask the organizer for a new code.", 403)
            if status == 507:
                return access_page("Temporary storage is full. Try again after another workspace closes.", 507)
            if registry.paused():
                return access_page("Investigations are temporarily paused. Try again later.", 503, 60)
            if len(registry.sessions) >= config.max_workspaces:
                return access_page("All workspaces are in use. Try again after another workspace closes or expires.", 503, 60)
            return access_page("The workspace is temporarily unavailable. Try again shortly.", status, 60)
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

    async def capabilities(request):
        if not registry.authenticate(request):
            return denied(401, "Workspace session expired or missing. Open /access.")
        return JSONResponse({"financial_uploads": config.uploads, "workbooks": False, "pdf_uploads": False,
                             "hosted_analysis": inference and not (config.root / PROVIDER_PAUSE).exists(),
                             "idle_minutes": config.idle // 60, "maximum_minutes": config.lifetime // 60})

    async def readiness(_request):
        return JSONResponse({"status": "ready"})

    async def favicon(_request):
        icon = config.frontend / "favicon.ico"
        return FileResponse(icon) if icon.is_file() else denied(404, "Not found.")

    app = Starlette(routes=[Route("/", landing), Route("/access", access, methods=["GET", "POST"]),
                            Route("/access.css", access_css),
                            Route("/access/logout", logout, methods=["POST"]), Route("/favicon.ico", favicon),
                            Route("/workspace/capabilities", capabilities), Route("/readyz", readiness),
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
        if config.edge_token:
            secrets = headers.getlist("x-finforensics-edge")
            identities = headers.getlist("x-finforensics-peer")
            try:
                trusted = (len(secrets) == len(identities) == 1
                           and compare_digest(secrets[0].encode("latin-1"), config.edge_token.encode("ascii")))
                identity = str(ip_address(identities[0])) if trusted else None
            except ValueError:
                identity = None
            if identity is None:
                return await denied()(scope, receive, send)
            if (config.access_mode == "invitation" and path == "/access" and request.method == "POST"
                    and not registry.authenticate(request) and not registry.admit_client(identity, "creation", 2)):
                return await access_page("Wait a minute before trying another invitation.", 429, 60)(scope, receive, send)
        inner_scope = {**scope, "scheme": "https"}
        is_readiness = path == "/readyz" and request.method in {"GET", "HEAD"} and not request.url.query
        if registry.paused() and not is_readiness and path not in {"/access/logout", "/access.css"}:
            if path in {"/", "/access"}:
                return await access_page("Investigations are temporarily paused. Try again later.", 503, 60)(scope, receive, send)
            return await denied(503, "Competition workspaces are paused.")(scope, receive, send)
        if not path.startswith("/api/"):
            return await app(inner_scope, receive, send)

        workspace = registry.authenticate(request)
        if workspace is None:
            return await denied(401, "Workspace session expired or missing. Open /access.")(scope, receive, send)
        if (not inference and re.search(r"/(?:hosted|synthesis)(?:/|$)", path)
                or re.search(r"/ai-brief(?:/regenerate)?$", path)
                or re.search(r"/cleanup/?$", path)):
            return await denied()(scope, receive, send)
        rule = rules(request.method, path, uploads=config.uploads, inference=inference)
        if not test_uploads and rule is None:
            return await denied(403, "This route is disabled in competition mode.")(scope, receive, send)
        if not test_uploads and rule[1] and (len(headers.getlist("content-type")) != 1
                or headers["content-type"].split(";", 1)[0] != rule[1]
                or headers.get("content-encoding", "identity") != "identity"):
            return await denied(415, "Unsupported competition request content type.")(scope, receive, send)
        if not test_uploads and not rule[0] and (
                headers.getlist("content-length") not in ([], ["0"]) or "transfer-encoding" in headers):
            return await denied(400, "This route does not accept a request body.")(scope, receive, send)

        activity = workspace.writes if request.method == "POST" else workspace.reads
        if not admit_rate(activity, clock(), config.edge_rate):
            response = denied(429, "This workspace has reached its request limit. Try again in a minute.")
            response.headers["Retry-After"] = "60"
            return await response(scope, receive, send)
        if workspace.requests >= 3:
            return await denied(429, "The workspace is busy. Try again.")(scope, receive, send)
        workspace.requests += 1
        lane = slot = False
        reservation = 0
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
            if not test_uploads and rule[0]:
                requested = UPLOAD_RESERVATION if rule[1] == "multipart/form-data" else WRITE_RESERVATION
                if not path.endswith("/pdf"):
                    try:
                        reserved = registry.reservations + requested
                        free = available_bytes(config.root) if config.uploads else None
                        too_full = (storage_bytes(workspace.path) + requested > config.workspace_bytes
                                    or storage_bytes(config.root) + reserved > config.global_bytes
                                    or (free is not None and free < reserved))
                    except OSError:
                        return await denied(503, "Workspace storage unavailable.")(scope, receive, send)
                    if too_full:
                        return await denied(507, "Workspace storage limit reached. Download reports before deletion.")(scope, receive, send)
                    reservation = requested
                    registry.reservations += requested

                try:
                    async with asyncio.timeout(BODY_DEADLINE + 1):
                        async with registry.ingesting:
                            body = await limited_body(request, rule[0])
                except TimeoutError:
                    return await denied(408, "The request body was not received in time.")(scope, receive, send)
                except OverflowError:
                    return await denied(413, "The request is above the competition limit.")(scope, receive, send)
                except (ValueError, ClientDisconnect):
                    return await denied(400, "The request body was malformed or incomplete.")(scope, receive, send)
                original_receive = receive
                delivered = False

                async def receive():
                    nonlocal delivered
                    if not delivered:
                        delivered = True
                        return {"type": "http.request", "body": body, "more_body": False}
                    return await original_receive()

                if registry.paused() or not registry.permitted(workspace):
                    return await denied(403, "Workspace access ended before processing.")(scope, receive, send)
            workspace.touched = clock()
            try:
                await workspace.api({**inner_scope, "finforensics.workspace": workspace.boundary}, receive, send)
            except Exception:
                # FastAPI emits its generic 500 before propagating an unhandled error.
                logging.getLogger(__name__).error("Competition workspace request failed.")
        finally:
            registry.reservations -= reservation
            if slot:
                registry.slots.release()
            if lane:
                workspace.lane.release()
            workspace.requests -= 1

    return SecurityResponseHeaders(gateway, referrer_policy="same-origin")


def create_hosted_app():
    config = HostedConfig.from_env()
    if not enabled("FINFORENSICS_HOSTED_INFERENCE"):
        return create_gateway(config)
    from .hosted_budget import BudgetLimits, ProviderBudget
    from .providers import Settings

    settings = Settings(enabled=True, api_key=os.getenv("FINFORENSICS_HOSTED_GROQ_KEY", ""),
                        input_tokens=5500, output_tokens=1500, retries=0)
    if not settings.status().configured:
        raise ValueError("Configure the dedicated hosted provider secret before activating inference.")
    path = Path(os.getenv("FINFORENSICS_HOSTED_LEDGER", ""))
    if path.is_relative_to(config.root) or path.parent.stat().st_dev == config.root.stat().st_dev:
        raise ValueError("Keep the provider ledger on dedicated persistent storage outside temporary workspaces.")
    limits = BudgetLimits(total_requests=int(os.getenv("FINFORENSICS_HOSTED_AI_REQUESTS", "8")),
                          total_tokens=int(os.getenv("FINFORENSICS_HOSTED_AI_TOKENS", "56000")))
    ledger = ProviderBudget(path, limits, lambda: any((config.root / marker).exists()
                            for marker in (PAUSE_MARKER, PROVIDER_PAUSE)))
    return create_gateway(config, provider_settings=settings, provider_budget=ledger)
