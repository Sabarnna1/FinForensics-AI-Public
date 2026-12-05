"""Protect a loopback API from browser writes originating elsewhere."""

from starlette.datastructures import Headers
from starlette.responses import JSONResponse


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
            if untrusted_origin or cross_site_without_origin:
                response = JSONResponse({"detail": "This browser origin may not modify local financial data.",
                                         "code": "browser_origin_denied"}, status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
