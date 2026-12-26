"""Apps, versions, uploads, downloads, updates, activity and storage."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from .db import Invalid, NotFound, TooLarge
from .deps import current_user, request_actor, require_admin, require_write
from .store import Store

router = APIRouter()
API = "/api/v1"


class ListingPatch(BaseModel):
    label: str | None = None
    summary: str | None = None
    description: str | None = None
    repo_url: str | None = None
    site_url: str | None = None
    developer: str | None = None
    category: str | None = None
    featured: bool | None = None


class ReviewIn(BaseModel):
    stars: int
    text: str = ""


class OrderIn(BaseModel):
    shots: list[str]


class AccessIn(BaseModel):
    visibility: str
    users: list[str] = []


class VersionPatch(BaseModel):
    notes: str | None = None
    channel: str | None = None
    yanked: bool | None = None


def _store(request: Request) -> Store:
    return request.app.state.store


def save_upload(store: Store, f: Any) -> Any:
    """Streams an upload into incoming/, stopping at the size limit."""
    dst = store.new_incoming()
    size = 0
    try:
        with open(dst, "wb") as out:
            while chunk := f.read(1 << 20):
                size += len(chunk)
                if size > store.max_apk:
                    raise TooLarge(f"The APK is larger than {store.max_apk // 1024 // 1024} MB.")
                out.write(chunk)
    except BaseException:
        dst.unlink(missing_ok=True)
        raise
    return dst


# ------------------------------------------------------------------ publishing

@router.post(API + "/upload", status_code=201)
def upload(request: Request, file: UploadFile = File(...), notes: str = Form(""), channel: str = Form("stable"),
           force_signer: bool = Form(False), user: dict = Depends(require_admin)) -> dict:
    store = _store(request)
    path = save_upload(store, file.file)
    return store.ingest(path, user_id=user["id"], via=request_actor(request), notes=notes, channel=channel,
                        force_signer=force_signer)


# ------------------------------------------------------------------ apps

@router.get(API + "/apps")
def apps(request: Request, user: dict = Depends(current_user),
         from_: str | None = Query(None, alias="from"), to: str | None = None, by: str | None = None) -> list[dict]:
    return _store(request).apps_for(user, start=from_, end=to, by=by)


@router.get(API + "/apps/{package}")
def app_detail(package: str, request: Request, user: dict = Depends(current_user)) -> dict:
    return _store(request).app_for(user, package)


@router.patch(API + "/apps/{package}")
def edit_app(package: str, body: ListingPatch, request: Request, user: dict = Depends(require_admin)) -> dict:
    s = _store(request)
    s.update_listing(package, user_id=user["id"], actor=request_actor(request), **body.model_dump(exclude_none=True))
    return s.app_for(user, package)


@router.delete(API + "/apps/{package}")
def delete_app(package: str, request: Request, user: dict = Depends(require_admin)) -> dict:
    _store(request).delete_app(package, user_id=user["id"], via=request_actor(request))
    return {"ok": True}


@router.put(API + "/apps/{package}/icon")
def set_icon(package: str, request: Request, file: UploadFile = File(...), user: dict = Depends(require_admin)) -> dict:
    data = file.file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise TooLarge("Keep icons under 5 MB.")
    sha = _store(request).set_icon(package, data, file.filename or "", user_id=user["id"], actor=request_actor(request))
    return {"icon_sha": sha}


@router.put(API + "/apps/{package}/banner")
def set_banner(package: str, request: Request, file: UploadFile = File(...), user: dict = Depends(require_admin)) -> dict:
    data = file.file.read(15 * 1024 * 1024 + 1)
    if len(data) > 15 * 1024 * 1024:
        raise TooLarge("Keep banners under 15 MB.")
    sha = _store(request).set_banner(package, data, file.filename or "", user_id=user["id"], actor=request_actor(request))
    return {"banner_sha": sha}


@router.delete(API + "/apps/{package}/banner")
def clear_banner(package: str, request: Request, user: dict = Depends(require_admin)) -> dict:
    _store(request).clear_banner(package, user_id=user["id"], actor=request_actor(request))
    return {"ok": True}


@router.put(API + "/apps/{package}/shots/order")
def order_shots(package: str, body: OrderIn, request: Request, user: dict = Depends(require_admin)) -> dict:
    _store(request).order_shots(package, body.shots, user_id=user["id"], actor=request_actor(request))
    return {"ok": True}


# ------------------------------------------------------------------ ratings

@router.get(API + "/apps/{package}/reviews")
def reviews(package: str, request: Request, user: dict = Depends(current_user),
            from_: str | None = Query(None, alias="from"), to: str | None = None, by: str | None = None) -> dict:
    return _store(request).reviews(user, package, start=from_, end=to, by=by)


@router.put(API + "/apps/{package}/review")
def review(package: str, body: ReviewIn, request: Request, user: dict = Depends(require_write)) -> dict:
    _store(request).review(user, package, body.stars, body.text, via=request_actor(request))
    return _store(request).reviews(user, package)


@router.delete(API + "/apps/{package}/review")
def unreview(package: str, request: Request, user: dict = Depends(require_write)) -> dict:
    _store(request).unreview(user, package, via=request_actor(request))
    return _store(request).reviews(user, package)


@router.put(API + "/apps/{package}/access")
def set_access(package: str, body: AccessIn, request: Request, user: dict = Depends(require_admin)) -> dict:
    _store(request).set_access(package, body.visibility, body.users, user_id=user["id"], actor=request_actor(request))
    return _store(request).app_for(user, package)


@router.post(API + "/apps/{package}/shots", status_code=201)
def add_shot(package: str, request: Request, file: UploadFile = File(...), user: dict = Depends(require_admin)) -> dict:
    data = file.file.read(15 * 1024 * 1024 + 1)
    if len(data) > 15 * 1024 * 1024:
        raise TooLarge("Keep screenshots under 15 MB.")
    return {"sha": _store(request).add_shot(package, data, user_id=user["id"], actor=request_actor(request))}


@router.delete(API + "/apps/{package}/shots/{sha}")
def remove_shot(package: str, sha: str, request: Request, user: dict = Depends(require_admin)) -> dict:
    _store(request).remove_shot(package, sha, user_id=user["id"], actor=request_actor(request))
    return {"ok": True}


# ------------------------------------------------------------------ versions

@router.get(API + "/apps/{package}/versions")
def versions(package: str, request: Request, user: dict = Depends(current_user),
             from_: str | None = Query(None, alias="from"), to: str | None = None, by: str | None = None) -> list[dict]:
    return _store(request).versions(user, package, start=from_, end=to, by=by)


@router.patch(API + "/apps/{package}/versions/{code}")
def edit_version(package: str, code: int, body: VersionPatch, request: Request,
                 user: dict = Depends(require_admin)) -> dict:
    s = _store(request)
    s.version(user, package, code)
    s.edit_version(package, code, notes=body.notes, channel=body.channel, yanked=body.yanked,
                   user_id=user["id"], actor=request_actor(request))
    return s.version(user, package, code)


@router.delete(API + "/apps/{package}/versions/{code}")
def delete_version(package: str, code: int, request: Request, user: dict = Depends(require_admin)) -> dict:
    return {"activity_id": _store(request).delete_version(package, code, user_id=user["id"], via=request_actor(request))}


@router.get(API + "/apps/{package}/versions/{code}/link")
def version_link(package: str, code: int, request: Request, user: dict = Depends(current_user)) -> dict:
    v = _store(request).version(user, package, code)
    path, exp = request.app.state.links.path(user, package, code)
    return {"url": path, "expires": exp, "size": v["size"], "sha256": v["sha256"]}


@router.get(API + "/apps/{package}/versions/{code}/qr.svg", include_in_schema=False)
def version_qr(package: str, code: int, request: Request, user: dict = Depends(current_user)) -> Response:
    """A QR code of a download link, for a phone that doesn't have the store app yet."""
    import io

    import segno

    from .uploads import base_url

    _store(request).version(user, package, code)
    path, _ = request.app.state.links.path(user, package, code)
    buf = io.BytesIO()
    segno.make(base_url(request) + path, error="m").save(buf, kind="svg", scale=6, border=3, dark="#0E0D10", light="#ffffff")
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.get("/dl/{token}/{name}", include_in_schema=False)
def download(token: str, name: str, request: Request) -> FileResponse:
    user, package, code = request.app.state.links.verify(token, name)
    s = _store(request)
    app, v = s.app_for(user, package), s.version(user, package, code)
    path = s.apk_path(package, code)
    if not path.exists():
        raise NotFound("The file for this version is missing.")
    if request.headers.get("range", "bytes=0-").startswith("bytes=0-"):  # not a resumed or chunked one
        ua = request.headers.get("user-agent") or ""
        via = "phone" if any(k in ua for k in ("Android", "Dalvik", "AppYard")) else "web"
        s.count_download(user["id"], package, code, via=via)
    label = "".join(c for c in app["label"] if c.isalnum() or c in "-_") or package
    return FileResponse(path, media_type="application/vnd.android.package-archive",
                        filename=f"{label}-{v['name']}.apk")


# ------------------------------------------------------------------ pictures (content-addressed, so cacheable forever)

@router.get(API + "/icons/{sha}.png", include_in_schema=False)
def icon(sha: str, request: Request) -> FileResponse:
    p = _store(request).icons_dir / f"{sha}.png"
    if not sha.isalnum() or not p.exists():
        raise NotFound("No such icon.")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.get(API + "/banners/{sha}.jpg", include_in_schema=False)
def banner(sha: str, request: Request) -> FileResponse:
    p = _store(request).banners_dir / f"{sha}.jpg"
    if not sha.isalnum() or not p.exists():
        raise NotFound("No such banner.")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.get(API + "/shots/{package}/{sha}.jpg", include_in_schema=False)
def shot(package: str, sha: str, request: Request) -> FileResponse:
    base = _store(request).shots_dir
    p = base / package / f"{sha}.jpg"
    if not sha.isalnum() or base not in p.resolve().parents or not p.exists():
        raise NotFound("No such screenshot.")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})


# ------------------------------------------------------------------ updates, activity, storage

@router.get(API + "/updates")
def updates(request: Request, installed: str = Query("", description="package:versionCode, comma separated"),
            beta: bool = False, user: dict = Depends(current_user)) -> list[dict]:
    have: dict[str, int] = {}
    for part in filter(None, installed.split(",")):
        pkg, _, code = part.strip().rpartition(":")
        if not pkg or not code.lstrip("-").isdigit():
            raise Invalid(f"installed should be package:versionCode pairs; {part!r} isn't.")
        have[pkg] = int(code)
    return _store(request).updates(user, have, beta)


@router.get(API + "/downloads")
def downloads(request: Request, package: str = "", limit: int = Query(100, ge=1, le=500),
              from_: str | None = Query(None, alias="from"), to: str | None = None,
              user: dict = Depends(current_user)) -> dict:
    return {"downloads": _store(request).downloads(user, package=package, start=from_, end=to, limit=limit)}


@router.get(API + "/activity")
def activity(request: Request, limit: int = Query(100, ge=1, le=500),
             from_: str | None = Query(None, alias="from"), to: str | None = None,
             _: dict = Depends(require_admin)) -> list[dict]:
    return _store(request).activity(limit, start=from_, end=to)


@router.post(API + "/activity/{activity_id}/undo")
def undo(activity_id: str, request: Request, user: dict = Depends(require_admin)) -> dict:
    _store(request).undo(activity_id, user_id=user["id"], via=request_actor(request))
    return {"ok": True}


@router.get(API + "/changes")
def changes(request: Request, user: dict = Depends(current_user),
            from_: str | None = Query(None, alias="from"), to: str | None = None,
            kinds: str | None = None, actor: str | None = None, limit: int = 50,
            cursor: str | None = None) -> dict:
    return _store(request).changes.list(user, from_, to, kinds, actor, limit, cursor)


@router.get(API + "/storage")
def storage(request: Request, _: dict = Depends(require_admin)) -> dict:
    return _store(request).storage()
