"""MCP server at /mcp: lets agents publish APKs and look after the store."""

from __future__ import annotations

import base64
import contextvars
import datetime as dt
import json
from typing import Annotated, Any

import anyio
from fastapi import FastAPI
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import uploads
from .db import Actor, AppYardError
from .deps import is_admin
from .mcp_from import RANGE_SENTENCE, By, From, Server, To
from .store import Store
from .timewords import BadTime

INSTRUCTIONS = (
    """AppYard is the user's own app store for their Android apps, running on their server.

To publish a build:
1. `start_upload(filename, size)` returns an upload_id and a curl command. Run that command on the computer that
   has the APK (a release build, signed with the app's release key).
2. `finish_upload(upload_id, release_notes)` checks and publishes it. Write release notes the user would want to
   read: what changed, in a line or a few bullets.
If the APK is already on the web (for example a GitHub release asset), `publish_from_url` does it in one step.

Publishing the same file twice is fine. A different file with a versionCode that's already there is refused: raise
versionCode and build again. An APK signed with another key is refused too; don't pass force_signer unless the user
asked for it, because phones would have to uninstall the app to install it.

"""
    + RANGE_SENTENCE
    + "\n"
)

_caller: contextvars.ContextVar[tuple[dict, dict, str] | None] = contextvars.ContextVar("appyard_mcp", default=None)


class McpAuth:
    """Checks the bearer token before the MCP app sees the request."""

    def __init__(self, fastapi_app: FastAPI, mcp_app: ASGIApp):
        self.fastapi_app, self.mcp_app = fastapi_app, mcp_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        h = headers.get("authorization", "")
        got = self.fastapi_app.state.auth.check(h[7:].strip()) if h.lower().startswith("bearer ") else None
        if not got:
            resp = JSONResponse({"error": {"code": "unauthorized", "message": "Send an ayk_ API key as a bearer token."}},
                                status_code=401)
            await resp(scope, receive, send)
            return
        base = self.fastapi_app.state.settings.public_url or f"{scope.get('scheme', 'http')}://{headers.get('host', 'localhost')}"
        reset = _caller.set((got[0], got[1], base))
        try:
            await self.mcp_app(dict(scope, path="/", raw_path=b"/", root_path=""), receive, send)
        finally:
            _caller.reset(reset)


def _decode(b64: str) -> bytes:
    try:
        return base64.b64decode(b64, validate=True)
    except ValueError as e:
        raise ToolError("image_base64 isn't valid base64.") from e


def _when(t: float | None) -> str:
    return dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M") if t else "?"


def _mb(n: int) -> str:
    return f"{n / 1_000_000:.1f} MB"


def _ver(v: dict[str, Any], show_time: str = "") -> str:
    extra = [x for x in (v["channel"] if v["channel"] != "stable" else "", v["state"] if v["state"] != "live" else "") if x]
    ts = (v.get("updated_at") if show_time == "updated" else v.get("created_at")) if show_time else _when(v["created"])
    return (f"{v['name']} (versionCode {v['code']}{', ' + ', '.join(extra) if extra else ''}), {_mb(v['size'])}, "
            f"published {ts}")


def create_mcp(fastapi_app: FastAPI) -> tuple[Server, ASGIApp]:
    mcp = Server(name="AppYard", instructions=INSTRUCTIONS, stateless_http=True, streamable_http_path="/",
                 transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

    def store() -> Store:
        return fastapi_app.state.store

    def reader() -> dict:
        c = _caller.get()
        if c is None:
            raise ToolError("Not signed in.")
        return c[0]

    def writer() -> dict:
        c = _caller.get()
        if c is None:
            raise ToolError("Not signed in.")
        if c[1]["scope"] != "full":
            raise ToolError("This API key is read-only; publishing needs a full key.")
        if not is_admin(c[0]):
            raise ToolError("Only an admin account can change the store.")
        return c[0]

    def actor() -> Actor:
        c = _caller.get()
        tok = c[1] if c else {}
        return Actor("agent", tok.get("name") or "API key", "mcp")

    async def run(fn, *a, **kw):  # type: ignore[no-untyped-def]
        """Store work is blocking (files, SQLite), so it runs in a thread. Errors reach the agent as messages."""
        try:
            return await anyio.to_thread.run_sync(lambda: fn(*a, **kw))
        except (AppYardError, BadTime) as e:
            raise ToolError(getattr(e, "message", str(e))) from e

    def published(v: dict[str, Any]) -> str:
        head = "That version was already published." if v["existing"] else "Published."
        return f"{head}\n- app: `{v['package']}`\n- version: {_ver(v)}\n- sha256: `{v['sha256']}`"

    @mcp.tool(description="List every app in the store with its latest version. Optionally filter by a time range.")
    async def list_apps(from_: From = "", to: To = "", by: By = "") -> str:
        apps = await run(store().apps_for, reader(), start=from_ or None, end=to or None, by=by or None)
        if not apps:
            return "The store is empty."
        show_time = (by or "created") if (from_ or to or by) else ""
        lines = []
        for a in apps:
            t_note = f" [{a['updated_at'] if show_time == 'updated' else a['created_at']}]" if show_time else ""
            lines.append(
                f"- **{a['label']}** `{a['package']}`: "
                + (_ver(a["latest"]) if a["latest"] else "no live version")
                + (f" ({a['summary']})" if a["summary"] else "")
                + t_note
            )
        return "\n".join(lines)

    @mcp.tool(description="Everything about one app: listing, visibility, latest versions and signing key.")
    async def get_app(package: Annotated[str, Field(description="Package name, e.g. com.example.app")]) -> str:
        a = await run(store().app_for, reader(), package)
        return "\n".join([f"# {a['label']}", f"- package: `{a['package']}`", f"- summary: {a['summary'] or '(none)'}",
                          f"- developer: {a['developer'] or '(none)'}", f"- category: {a['category'] or '(none)'}",
                          f"- banner: {'yes' if a['banner_sha'] else 'none yet'}, {len(a['shots'])} screenshots",
                          f"- downloads: {a['downloads']}, rating: {a['rating']['avg'] or 'none yet'}",
                          f"- visibility: {a['visibility']}", f"- signing key (SHA-256): `{a['signer']}`",
                          f"- latest: {_ver(a['latest']) if a['latest'] else 'none'}",
                          f"- beta: {_ver(a['latest_beta']) if a['latest_beta'] else 'none'}", "", a["description"]])

    @mcp.tool(description="Every version of an app, newest first, with release notes. Optionally filter by a time range.")
    async def list_versions(package: str, from_: From = "", to: To = "", by: By = "") -> str:
        vs = await run(store().versions, reader(), package, start=from_ or None, end=to or None, by=by or None)
        show_time = (by or "created") if (from_ or to or by) else ""
        return "\n\n".join(f"## {_ver(v, show_time)}\n{v['notes'] or '(no release notes)'}" for v in vs) or "No versions."

    @mcp.tool(description="List recorded app installs/downloads, newest first. Admins see all; members see their own.")
    async def list_downloads(package: str = "", from_: From = "", to: To = "", limit: int = 50) -> str:
        rows = await run(store().downloads, reader(), package=package, start=from_ or None, end=to or None, limit=limit)
        return json.dumps({"downloads": rows}, ensure_ascii=False)

    @mcp.tool(description="Start publishing an APK that's on your computer. Returns an upload_id and the curl command "
                          "to send the file (valid 15 minutes). Then call finish_upload.")
    async def start_upload(filename: Annotated[str, Field(description="Path of the APK as you'd pass it to curl")],
                           size: Annotated[int | None, Field(description="File size in bytes, if known")] = None) -> str:
        user = writer()
        base = _caller.get()[2]  # type: ignore[index]
        up = await run(uploads.start, store(), user, filename, size, base)
        return f"upload_id: `{up['id']}`\n\nSend the file with:\n\n{up['curl']}\n\nThen call finish_upload."

    @mcp.tool(description="Publish the APK sent with start_upload's curl command. Safe to call again if unsure.")
    async def finish_upload(upload_id: str,
                            release_notes: Annotated[str, Field(description="What's new, as Markdown")] = "",
                            channel: Annotated[str, Field(description="'stable' or 'beta'")] = "stable",
                            force_signer: Annotated[bool, Field(description="Accept a different signing key. Only if the user asked.")] = False) -> str:
        return published(await run(uploads.finish, store(), writer(), upload_id, via=actor(), notes=release_notes,
                                   channel=channel, force_signer=force_signer))

    @mcp.tool(description="Publish an APK from a public https link, such as a GitHub release asset.")
    async def publish_from_url(url: str, release_notes: str = "", channel: str = "stable") -> str:
        user, act = writer(), actor()

        def work() -> dict:
            path = uploads.fetch(store(), url)
            return store().ingest(path, user_id=user["id"], via=act, notes=release_notes, channel=channel)

        return published(await run(work))

    @mcp.tool(description="Change an app's name, one-line summary, description (Markdown), developer, category (such as "
                          "Productivity, Tools, Entertainment or Developer tools), links, whether it leads the banners on "
                          "the home page (featured), or who can see it (visibility: everyone or admins).")
    async def update_listing(package: str, label: str | None = None, summary: str | None = None,
                             description: str | None = None, repo_url: str | None = None, site_url: str | None = None,
                             visibility: str | None = None, developer: str | None = None, category: str | None = None,
                             featured: bool | None = None) -> str:
        user, act = writer(), actor()
        if visibility and visibility not in ("everyone", "admins"):
            raise ToolError("visibility must be everyone or admins here; choose people in the web app.")
        await run(store().update_listing, package, user_id=user["id"], actor=act, visibility=visibility, user_ids=[],
                  label=label, summary=summary, description=description, repo_url=repo_url, site_url=site_url,
                  developer=developer, category=category, featured=featured)
        return f"Updated the listing of `{package}`."

    @mcp.tool(description="Set an app's icon from an SVG (text) or a base64-encoded PNG, JPEG or WebP.")
    async def set_icon(package: str, svg: str | None = None, image_base64: str | None = None) -> str:
        user, act = writer(), actor()
        if svg:
            data, name = svg.encode(), "icon.svg"
        elif image_base64:
            data, name = _decode(image_base64), "icon.png"
        else:
            raise ToolError("Give svg or image_base64.")
        await run(store().set_icon, package, data, name, user_id=user["id"], actor=act)
        return f"New icon set for `{package}`."

    @mcp.tool(description="Set an app's banner: the wide picture at the top of its page and on the home page. A base64-encoded "
                          "PNG, JPEG or WebP, 1536x750 or the same shape; or an SVG with that viewBox (shapes only, as text "
                          "isn't drawn). For big files use curl instead: PUT /api/v1/apps/<package>/banner with the API key as "
                          "a bearer token and the picture in the form field 'file'.")
    async def set_banner(package: str, image_base64: str | None = None, svg: str | None = None) -> str:
        user, act = writer(), actor()
        if svg:
            data, name = svg.encode(), "banner.svg"
        elif image_base64:
            data, name = _decode(image_base64), "banner.png"
        else:
            raise ToolError("Give image_base64 or svg.")
        await run(store().set_banner, package, data, name, user_id=user["id"], actor=act)
        return f"New banner set for `{package}`."

    @mcp.tool(description="Add a screenshot to an app (up to 8), as a base64-encoded PNG, JPEG or WebP. For big files use curl "
                          "instead: POST /api/v1/apps/<package>/shots with the API key as a bearer token and the picture in "
                          "the form field 'file'.")
    async def add_screenshot(package: str, image_base64: str) -> str:
        user, act = writer(), actor()
        sha = await run(store().add_shot, package, _decode(image_base64), user_id=user["id"], actor=act)
        return f"Added screenshot `{sha}` to `{package}`."

    @mcp.tool(description="Remove a screenshot from an app, or all of them when no sha is given.")
    async def remove_screenshot(package: str, sha: str | None = None) -> str:
        user, act = writer(), actor()

        def work() -> int:
            s = store()
            shas = [sha] if sha else s.app_for(user, package)["shots"]
            return s.remove_shots(package, shas, user_id=user["id"], actor=act)

        n = await run(work)
        return f"Removed {n} screenshot{'' if n == 1 else 's'} from `{package}`."

    @mcp.tool(description="Replace a version's release notes.")
    async def set_release_notes(package: str, code: Annotated[int, Field(description="versionCode")], notes: str) -> str:
        user, act = writer(), actor()
        await run(store().set_notes, package, code, notes, user_id=user["id"], actor=act)
        return "Release notes saved."

    @mcp.tool(description="Stop offering a version (yanked=true) or offer it again (yanked=false). It stays downloadable.")
    async def yank_version(package: str, code: int, yanked: bool = True) -> str:
        user, act = writer(), actor()
        await run(store().yank, package, code, yanked, user_id=user["id"], via=act)
        return f"Version {code} is {'no longer offered' if yanked else 'offered again'}."

    @mcp.tool(description="Delete a version. The user can undo it from Activity for 30 days.")
    async def delete_version(package: str, code: int) -> str:
        user, act = writer(), actor()
        await run(store().delete_version, package, code, user_id=user["id"], via=act)
        return f"Deleted version {code} of `{package}` (undo in Activity for 30 days)."

    @mcp.tool(description="What changed in the store recently (admin view). Older view; use `changes` for a time range, filters and paging.")
    async def recent_activity(limit: int = 20) -> str:
        if not is_admin(reader()):
            raise ToolError("Only an admin account can see activity.")
        rows = await run(store().activity, max(1, min(limit, 200)))
        return "\n".join(f"- {_when(r['at'])} {r['action']} {r['target']} {r['detail']} "
                         f"({r['user_name'] or r['email'] or 'unknown'} via {r['via']})" for r in rows) or "Nothing yet."

    @mcp.tool(description="Everything published, updated, hidden, removed or installed in a time range, newest first, for apps you may see.")
    async def changes(from_: From = "", to: To = "",
                      kinds: Annotated[list[str] | None, Field(description='Filter by whole parts, e.g. ["version"], ["app.deleted"], ["install"]')] = None,
                      actor: Annotated[str, Field(description="Filter by actor type (me, agent, app) or name.")] = "",
                      limit: Annotated[int, Field(description="At most 200 (default 50).")] = 50,
                      cursor: Annotated[str, Field(description="next_cursor from the previous page.")] = "") -> str:
        res = await run(store().changes.list, reader(), from_ or None, to or None, kinds, actor or None, limit, cursor or None)
        return json.dumps(res, ensure_ascii=False)

    return mcp, McpAuth(fastapi_app, mcp.streamable_http_app())
