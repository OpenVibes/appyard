"""The FastAPI app: REST API under /api/v1, the web app at /app/, the landing page at /."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from . import __version__
from .auth import Auth
from .config import Settings
from .db import DB, ApkyardError
from .links import LinkSigner
from .routes_auth import router as auth_router
from .routes_store import router as store_router
from .store import Store

WEB = Path(__file__).parent / "web"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.data.mkdir(parents=True, exist_ok=True)
    db = DB(settings.data / "apkyard.sqlite")

    app = FastAPI(title="Apkyard", version=__version__, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.state.settings = settings
    app.state.db = db
    app.state.auth = Auth(db, settings.registration, settings.session_days)
    app.state.store = Store(db, settings.data, settings.max_apk_mb)
    app.state.links = LinkSigner(db)
    app.include_router(auth_router)
    app.include_router(store_router)

    @app.exception_handler(ApkyardError)
    async def _err(_: Request, e: ApkyardError) -> JSONResponse:
        return JSONResponse({"error": {"code": e.code, "message": e.message, **e.extra}}, status_code=e.status)

    @app.get("/api/v1/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/", include_in_schema=False)
    def landing() -> FileResponse:
        return FileResponse(WEB / "site" / "index.html")

    return app
