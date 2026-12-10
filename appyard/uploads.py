"""Publishing for agents: one-time upload links, and fetching an APK from a public https address."""

from __future__ import annotations

import hmac
import ipaddress
import secrets
import shlex
import socket
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from .apk import BadApk
from .db import Conflict, Gone, Invalid, NotFound, TooLarge
from .deps import is_admin, require_admin
from .store import CHANNELS, Store

router = APIRouter()
TTL = 15 * 60


class UploadIn(BaseModel):
    filename: str = "app.apk"
    size: int | None = None


class FinishIn(BaseModel):
    notes: str = ""
    channel: str = "stable"
    force_signer: bool = False


def _path(store: Store, upload_id: str) -> Path:
    return store.incoming / f"up-{upload_id}.apk"


def start(store: Store, user: dict[str, Any], filename: str, size: int | None, base: str) -> dict[str, Any]:
    if size and size > store.max_apk:
        raise TooLarge(f"The APK is larger than {store.max_apk // 1024 // 1024} MB.")
    purge(store)
    uid, sig, exp = secrets.token_hex(8), secrets.token_urlsafe(24), time.time() + TTL
    store.db.x("INSERT INTO uploads(id, user_id, filename, size, sig, expires) VALUES(?,?,?,?,?,?)",
               (uid, user["id"], filename[:200], size, sig, exp))
    url = f"{base.rstrip('/')}/up/{uid}/{sig}"
    name = "".join(c for c in filename if c.isprintable()) or "app.apk"
    shown = "~/" + shlex.quote(name[2:]) if name.startswith("~/") and len(name) > 2 else shlex.quote(name)
    return {"id": uid, "url": url, "expires": exp, "curl": f"curl -fT {shown} {shlex.quote(url)}"}


def purge(store: Store) -> None:
    """Drops uploads nobody finished within a day."""
    for row in store.db.q("SELECT id FROM uploads WHERE state!='done' AND expires < ?", (time.time() - 86400,)):
        _path(store, row["id"]).unlink(missing_ok=True)
        store.db.x("DELETE FROM uploads WHERE id=?", (row["id"],))


def finish(store: Store, user: dict[str, Any], upload_id: str, *, via: str, notes: str = "", channel: str = "stable",
           force_signer: bool = False) -> dict[str, Any]:
    row = store.db.one("SELECT * FROM uploads WHERE id=?", (upload_id,))
    if not row or (row["user_id"] != user["id"] and not is_admin(user)):
        raise NotFound("No such upload.")
    if row["state"] == "done":
        v = store.db.one("SELECT * FROM versions WHERE id=?", (row["version_id"],))
        if not v:
            raise Gone("That version has been removed since.")
        return {**store._version_out(v), "existing": True}
    if channel not in CHANNELS:
        raise Invalid("channel must be stable or beta.")
    path = _path(store, upload_id)
    if row["state"] == "publishing":
        raise Conflict("That upload is being published right now. Try again in a moment.")
    if row["state"] != "received" or not path.exists():
        raise Invalid("The file hasn't arrived yet. Send it with the curl command first.")
    if not store.db.x("UPDATE uploads SET state='publishing' WHERE id=? AND state='received'", (upload_id,)).rowcount:
        raise Conflict("That upload is being published right now. Try again in a moment.")
    try:
        v = store.ingest(path, user_id=user["id"], via=via, notes=notes, channel=channel, force_signer=force_signer)
    except Exception:
        store.db.x("DELETE FROM uploads WHERE id=?", (upload_id,))
        raise
    store.db.x("UPDATE uploads SET state='done', version_id=? WHERE id=?", (v["id"], upload_id))
    return v


def recover(store: Store) -> None:
    """After a restart nothing is in progress any more."""
    store.db.x("UPDATE uploads SET state='received' WHERE state='publishing'")
    for row in store.db.q("SELECT id FROM uploads WHERE state='receiving'"):
        _path(store, row["id"]).unlink(missing_ok=True)
        store.db.x("DELETE FROM uploads WHERE id=?", (row["id"],))


# ------------------------------------------------------------------ fetching from the web

_BLOCKED = [ipaddress.ip_network("100.64.0.0/10")]  # carrier-grade NAT, which Tailscale uses


def check_public_https(url: str) -> None:
    """Refuses anything but https to a public address, so the server can't be used to reach private ones."""
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        raise Invalid("Only https:// links can be fetched.")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM)
    except OSError as e:
        raise Invalid(f"Couldn't find {u.hostname}.") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or any(ip in n for n in _BLOCKED if ip.version == n.version):
            raise Invalid("That address is on a private network.")


def fetch(store: Store, url: str) -> Path:
    dst = store.new_incoming()
    try:
        with httpx.Client(timeout=httpx.Timeout(30, read=120), follow_redirects=False) as c:
            for _ in range(6):
                check_public_https(url)
                with c.stream("GET", url, headers={"Accept": "application/octet-stream"}) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers["location"])
                        continue
                    if r.status_code != 200:
                        raise Invalid(f"The download answered {r.status_code}.")
                    started, size = time.time(), 0
                    with open(dst, "wb") as out:
                        for chunk in r.iter_bytes(1 << 20):
                            size += len(chunk)
                            if size > store.max_apk:
                                raise TooLarge(f"The APK is larger than {store.max_apk // 1024 // 1024} MB.")
                            if time.time() - started > 600:
                                raise Invalid("The download took longer than 10 minutes.")
                            out.write(chunk)
                    return dst
            raise Invalid("Too many redirects.")
    except httpx.HTTPError as e:
        dst.unlink(missing_ok=True)
        raise Invalid(f"The download failed: {e}") from e
    except BaseException:
        dst.unlink(missing_ok=True)
        raise


# ------------------------------------------------------------------ routes

def base_url(request: Request) -> str:
    return request.app.state.settings.public_url or f"{request.url.scheme}://{request.headers.get('host', 'localhost')}"


@router.post("/api/v1/uploads", status_code=201)
def new_upload(body: UploadIn, request: Request, user: dict = Depends(require_admin)) -> dict:
    return start(request.app.state.store, user, body.filename, body.size, base_url(request))


@router.put("/up/{upload_id}/{sig}", include_in_schema=False)
async def receive(upload_id: str, sig: str, request: Request) -> dict:
    store: Store = request.app.state.store
    row = store.db.one("SELECT * FROM uploads WHERE id=?", (upload_id,))
    if not row or not hmac.compare_digest(row["sig"], sig):
        raise NotFound("No such upload link.")
    claimed = store.db.x("UPDATE uploads SET state='receiving' WHERE id=? AND state='open' AND expires > ?",
                         (upload_id, time.time())).rowcount
    if not claimed:
        raise Gone("This upload link has expired or was already used. Ask for a new one.")
    path, size = _path(store, upload_id), 0
    try:
        with open(path, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > store.max_apk:
                    raise TooLarge(f"The APK is larger than {store.max_apk // 1024 // 1024} MB.")
                out.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        store.db.x("DELETE FROM uploads WHERE id=?", (upload_id,))
        raise
    store.db.x("UPDATE uploads SET state='received' WHERE id=?", (upload_id,))
    return {"ok": True, "bytes": size}


@router.get("/api/v1/uploads/{upload_id}/inspect")
def inspect_upload(upload_id: str, request: Request, user: dict = Depends(require_admin)) -> dict:
    """What's in a received APK and what publishing it would do, without publishing it."""
    store: Store = request.app.state.store
    row = store.db.one("SELECT * FROM uploads WHERE id=?", (upload_id,))
    if not row or (row["user_id"] != user["id"] and not is_admin(user)):
        raise NotFound("No such upload.")
    path = _path(store, upload_id)
    if row["state"] != "received" or not path.exists():
        raise Invalid("The file hasn't arrived yet.")
    try:
        return store.preview(path)
    except BadApk:
        path.unlink(missing_ok=True)
        store.db.x("DELETE FROM uploads WHERE id=?", (upload_id,))
        raise


@router.post("/api/v1/uploads/{upload_id}/finish", status_code=201)
def finish_upload(upload_id: str, body: FinishIn, request: Request, user: dict = Depends(require_admin)) -> dict:
    via = "api" if request.state.token["kind"] == "key" else "web"
    return finish(request.app.state.store, user, upload_id, via=via, notes=body.notes, channel=body.channel,
                  force_signer=body.force_signer)


