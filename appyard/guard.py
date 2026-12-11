"""Turns requests away before their bodies are read.

FastAPI parses a multipart body before it checks who sent it, so without this anyone who can reach the
port could fill the disk with uploads. It also stops other sites (and other apps on the same machine,
which browsers count as the same site) from writing with the owner's session cookie.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .deps import COOKIE, client_ip

SMALL = 1 << 20
PICTURES = 20 << 20
OPEN = ("/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/invites/use")
WRITES = ("POST", "PUT", "PATCH", "DELETE")


class Guard:
    def __init__(self, app: ASGIApp, fastapi_app) -> None:  # type: ignore[no-untyped-def]
        self.app, self.fastapi_app = app, fastapi_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in WRITES and scope["path"].startswith("/api/v1/"):
            no = self.refuse(Request(scope))
            if no:
                await no(scope, receive, send)
                return
        await self.app(scope, receive, send)

    def refuse(self, r: Request) -> JSONResponse | None:
        def say(status: int, code: str, message: str) -> JSONResponse:
            # the body was never read, so the connection can't be used again
            return JSONResponse({"error": {"code": code, "message": message}}, status_code=status,
                                headers={"Connection": "close"})

        path, state = r.url.path, self.fastapi_app.state
        h = r.headers.get("authorization", "")
        bearer = h[7:].strip() if h.lower().startswith("bearer ") else None
        if bearer is None:
            origin, site = r.headers.get("origin"), r.headers.get("sec-fetch-site", "same-origin")
            if (urlsplit(origin).netloc != r.headers.get("host")) if origin else site not in ("same-origin", "none"):
                return say(403, "forbidden", "That request came from another site.")
        if path not in OPEN and not state.auth.check(bearer or r.cookies.get(COOKIE), client_ip(r)):
            return say(401, "unauthorized", "Sign in first.")
        cap = state.store.max_apk + SMALL if path == "/api/v1/upload" else \
            PICTURES if path.endswith(("/icon", "/banner", "/shots")) else SMALL
        length = r.headers.get("content-length")
        if length is None and r.headers.get("transfer-encoding"):
            return say(411, "length_required", "Send a Content-Length.")
        if length is not None and (not length.isdigit() or int(length) > cap):
            return say(413, "too_large", f"That's larger than {cap // SMALL} MB.")
        return None
