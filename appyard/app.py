"""The FastAPI app: REST API under /api/v1, the web app at /app/, the landing page at /."""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from . import __version__
from .auth import Auth
from .config import Settings
from .db import DB, AppYardError
from .guard import Guard
from .links import LinkSigner
from .mcp_tools import create_mcp
from .notify import Notifier
from .routes_auth import router as auth_router
from .routes_store import router as store_router
from .store import Store
from .uploads import recover as recover_uploads
from .uploads import router as uploads_router

WEB = Path(__file__).parent / "web"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.data.mkdir(parents=True, exist_ok=True)
    db = DB(settings.data / "appyard.sqlite")

    @asynccontextmanager
    async def lifespan(a: FastAPI) -> AsyncIterator[None]:
        a.state.store.purge_trash()
        recover_uploads(a.state.store)
        threading.Thread(target=a.state.store.fill_permissions, daemon=True).start()
        a.state.notifier.start()
        try:
            async with a.state.mcp.session_manager.run():
                yield
        finally:
            a.state.notifier.stop()

    app = FastAPI(title="AppYard", version=__version__, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json", lifespan=lifespan)
    notifier = Notifier("appyard", db.path, settings.notify_url, settings.notify_key, tz=settings.tz)
    app.state.settings = settings
    app.state.db = db
    app.state.notifier = notifier
    app.state.auth = Auth(db, settings.registration, settings.session_days)
    app.state.store = Store(db, settings.data, settings.max_apk_mb, tz=settings.tz, notifier=notifier)
    app.state.links = LinkSigner(db)
    app.include_router(auth_router)
    app.include_router(store_router)
    app.include_router(uploads_router)
    app.state.mcp, mcp_asgi = create_mcp(app)
    for path in ("/mcp", "/mcp/"):
        app.router.routes.append(Route(path, endpoint=mcp_asgi, methods=["GET", "POST", "DELETE"], include_in_schema=False))

    @app.exception_handler(AppYardError)
    async def _err(_: Request, e: AppYardError) -> JSONResponse:
        return JSONResponse({"error": {"code": e.code, "message": e.message, **e.extra}}, status_code=e.status)

    app.add_middleware(Guard, fastapi_app=app)

    @app.middleware("http")
    async def _headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        r = await call_next(request)
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith("/api/docs"):
            r.headers.setdefault("Content-Security-Policy",
                                 "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                 "img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'")
        return r

    @app.get("/api/v1/health")
    def health() -> dict:
        return {"status": "ok", "app": "appyard", "version": __version__}

    @app.get("/", include_in_schema=False)
    def landing() -> FileResponse:
        return FileResponse(WEB / "site" / "index.html")

    @app.get("/app", include_in_schema=False)
    def app_slash() -> RedirectResponse:
        return RedirectResponse("/app/")

    app.mount("/app", StaticFiles(directory=WEB, html=True), name="web")
    return app
