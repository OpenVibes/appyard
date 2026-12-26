"""`changes`: what happened in AppYard, read from the activity log in the words of docs/CHANGES.md.

Accounts see only changes for apps they are allowed to see (admins see all; members see apps visible to everyone
or shared with them, and only their own install reports).
"""

from __future__ import annotations

import re
import time
from typing import Any, Iterable

from . import timewords
from .db import DB, Invalid, jload, marks
from .deps import is_admin

APP = "appyard"
KEPT_DAYS = 30
FOR_GOOD_KINDS = (f"{APP}.app.deleted", f"{APP}.version.deleted", f"{APP}.app.purged", f"{APP}.version.purged")
OLD_DELETE_ACTIONS = ("app.delete", "version.delete")
CHUNK = 300
CURSOR = re.compile(r"(\d+(?:\.\d+)?)-(\d+)")
VER_CODE = re.compile(r"\((\d+)\)\s*$")


def _version_obj(target: str, detail: str) -> str:
    m = VER_CODE.search(detail or "")
    if m:
        return f"version:{target}:{m[1]}"
    if (detail or "").strip().isdigit():
        return f"version:{target}:{detail.strip()}"
    return f"app:{target}" if target else ""


def describe(r: dict[str, Any], app_label: str | None = None) -> dict[str, str]:
    """Kind, object, title and summary of an activity row (old 0.2.1 or new 0.2.2+)."""
    if r.get("kind"):
        return {
            "kind": r["kind"],
            "object": r.get("object") or "",
            "title": r.get("title") or app_label or r.get("target") or "",
            "summary": " ".join((r.get("summary") or "").split())[:200],
        }
    action, target, detail = r["action"], r.get("target") or "", r.get("detail") or ""
    undo = jload(r.get("undo"), {}) or {}
    title = app_label or (undo.get("app") or {}).get("label") or (detail.split(",", 1)[0] if action == "app.delete" and detail else "") or target
    if action == "version.publish":
        kind, obj, summary = f"{APP}.version.created", _version_obj(target, detail), f"Published {detail}" if detail else "Published a version"
    elif action == "version.delete":
        kind, obj, summary = f"{APP}.version.deleted", _version_obj(target, detail), f"Removed {detail}" if detail else "Removed a version"
    elif action == "version.yank":
        kind, obj, summary = f"{APP}.version.hidden", _version_obj(target, detail), f"Stopped offering version {detail}" if detail else "Stopped offering a version"
    elif action == "version.unyank":
        kind, obj, summary = f"{APP}.version.restored", _version_obj(target, detail), f"Offered version {detail} again" if detail else "Offered a version again"
    elif action == "listing.edit":
        kind, obj, summary = f"{APP}.app.updated", f"app:{target}" if target else "", "Updated listing"
    elif action == "icon.set":
        kind, obj, summary = f"{APP}.app.updated", f"app:{target}" if target else "", "Changed the icon"
    elif action == "banner.set":
        kind, obj, summary = f"{APP}.app.updated", f"app:{target}" if target else "", "Changed the banner"
    elif action == "banner.clear":
        kind, obj, summary = f"{APP}.app.updated", f"app:{target}" if target else "", "Removed the banner"
    elif action == "access.set":
        kind, obj = f"{APP}.app.updated", f"app:{target}" if target else ""
        summary = f"Changed visibility to {detail}" if detail else "Changed visibility"
    elif action == "signer.reset":
        kind, obj, summary = f"{APP}.app.updated", f"app:{target}" if target else "", "Accepted a new signing key"
    elif action == "app.delete":
        kind, obj = f"{APP}.app.deleted", f"app:{target}" if target else ""
        summary = f"Removed app ({detail})" if detail else "Removed app"
    else:
        kind, obj, summary = f"{APP}.{action}", f"app:{target}" if target else "", detail
    return {"kind": kind, "object": obj, "title": title, "summary": " ".join(summary.split())[:200]}


def actor_out(r: dict[str, Any]) -> dict[str, str]:
    """Structured actor; old 0.2.1 rows say what they can tell and leave key names empty."""
    via = r.get("via") or "web"
    if r.get("actor_type"):
        return {"type": r["actor_type"], "name": r.get("actor_name") or "", "via": via}
    user_name = r.get("_user_name") or ((r.get("_user_email") or "").split("@")[0])
    if via in ("web", "phone"):
        return {"type": "me", "name": user_name, "via": via}
    if via == "system":
        return {"type": "app", "name": "AppYard", "via": "system"}
    return {"type": "agent", "name": "", "via": via}


def fetch(kind: str, obj: str) -> dict[str, Any] | None:
    """AppYard's own MCP tool that shows more about an object; none for what is gone."""
    what, _, rest = obj.partition(":")
    if not rest or kind.endswith((".app.deleted", ".app.purged", ".review.deleted")):
        return None
    if what == "version":
        pkg = rest.rpartition(":")[0] or rest
        return {"tool": "list_versions", "arguments": {"package": pkg}}
    if what == "app":
        return {"tool": "get_app", "arguments": {"package": rest}}
    return None


def wanted(kinds: str | Iterable[str] | None) -> list[str]:
    names = kinds.split(",") if isinstance(kinds, str) else kinds or []
    clean = [k.strip().lower().removeprefix(APP + ".") for k in names if k and k.strip()]
    return [f"{APP}.{k}" for k in clean if k != APP]


def _vis_allows(user_id: str, vis: str | None, undo_raw: str | None) -> bool:
    """Whether a non-admin member could see a deleted app, based on its recorded visibility."""
    if vis:
        if vis == "everyone":
            return True
        if vis.startswith("chosen:"):
            return user_id in vis[7:].split(",")
        return False
    undo = jload(undo_raw, None)
    if isinstance(undo, dict) and isinstance(undo.get("app"), dict):
        v = undo["app"].get("visibility")
        if v == "everyone":
            return True
        if v == "chosen":
            return user_id in (undo.get("access") or [])
    return False


class Changes:
    def __init__(self, db: DB, tz: str = "UTC") -> None:
        self.db = db
        self.tz = timewords.zone(tz)

    def list(self, user: dict[str, Any], start: str | None = None, end: str | None = None,
             kinds: str | Iterable[str] | None = None, who: str | None = None,
             limit: int = 50, cursor: str | None = None) -> dict[str, Any]:
        try:
            where, args = timewords.within(start, end, tz=self.tz, created="a.at")
        except timewords.BadTime as e:
            raise Invalid(str(e)) from None
        at_cur, row_cur = float("inf"), 1 << 62
        if cursor:
            m = CURSOR.fullmatch(str(cursor))
            if not m:
                raise Invalid("That cursor isn't one of ours. Start from the first page.")
            at_cur, row_cur = float(m[1]), int(m[2])
        cutoff = time.time() - KEPT_DAYS * 86400
        where.append(
            f"NOT (a.undone IS NULL AND a.at<? AND ("
            f"COALESCE(a.kind, '') IN ({marks(len(FOR_GOOD_KINDS))}) "
            f"OR (a.kind IS NULL AND a.action IN ({marks(len(OLD_DELETE_ACTIONS))}))))"
        )
        args.extend([cutoff, *FOR_GOOD_KINDS, *OLD_DELETE_ACTIONS])

        admin = is_admin(user)
        uid = user["id"]
        apps_rows = self.db.q("SELECT package, label, visibility FROM apps")
        app_labels = {a["package"]: a["label"] for a in apps_rows}
        apps_vis = {a["package"]: a["visibility"] for a in apps_rows}
        my_chosen = set() if admin else {
            r["package"] for r in self.db.q("SELECT package FROM app_access WHERE user_id=?", (uid,))
        }
        deleted_vis: dict[str, tuple[str | None, str | None]] = {}
        if not admin:
            # For deleted apps (not in `apps`), use the app's latest recorded visibility so an earlier
            # `everyone` row can never resurface after the app was restricted to admins and deleted.
            for r in self.db.q(
                "SELECT target, vis, undo FROM activity WHERE target != '' AND (vis IS NOT NULL OR undo IS NOT NULL) "
                "ORDER BY at DESC, rowid DESC"
            ):
                pkg = r["target"]
                if pkg not in apps_vis and pkg not in deleted_vis:
                    deleted_vis[pkg] = (r["vis"], r["undo"])

        limit, names, who = max(1, min(200, limit)), wanted(kinds), (who or "").strip().lower()
        found: list[tuple[str, dict[str, Any]]] = []
        while len(found) <= limit:
            rows = self.db.q(
                "SELECT a.rowid AS _rid, a.*, u.name AS _user_name, u.email AS _user_email "
                "FROM activity a LEFT JOIN users u ON u.id=a.user_id "
                f"WHERE {' AND '.join(where)} AND (a.at<? OR (a.at=? AND a.rowid<?)) "
                "ORDER BY a.at DESC, a.rowid DESC LIMIT ?",
                (*args, at_cur, at_cur, row_cur, CHUNK),
            )
            for r in rows:
                if not admin and not self._visible(uid, r, apps_vis, my_chosen, deleted_vis):
                    continue
                c = self._row(r, app_labels.get(r.get("target") or ""))
                if names and not any(c["kind"] == k or c["kind"].startswith(k + ".") for k in names):
                    continue
                if who and who not in (c["actor"]["type"], c["actor"]["name"].lower()):
                    continue
                found.append((f"{r['at']!r}-{r['_rid']}", c))
            if len(rows) < CHUNK:
                break
            at_cur, row_cur = rows[-1]["at"], rows[-1]["_rid"]
        page = found[:limit]
        return {"changes": [c for _, c in page], "next_cursor": page[-1][0] if len(found) > limit else None}

    @staticmethod
    def _visible(uid: str, r: dict[str, Any], apps_vis: dict[str, str], my_chosen: set[str],
                 deleted_vis: dict[str, tuple[str | None, str | None]]) -> bool:
        pkg = r.get("target") or ""
        kind = r.get("kind") or ""
        # Members see only their own install reports
        if r["action"] == "version.install" or kind == f"{APP}.install.recorded":
            if r.get("user_id") != uid:
                return False
        if not pkg:
            return False
        if pkg in apps_vis:
            vis = apps_vis[pkg]
            return vis == "everyone" or (vis == "chosen" and pkg in my_chosen)
        vis, undo_raw = deleted_vis.get(pkg, (r.get("vis"), r.get("undo")))
        return _vis_allows(uid, vis, undo_raw)

    @staticmethod
    def _row_tz(r: dict[str, Any], app_label: str | None, tz: Any) -> dict[str, Any]:
        said = describe(r, app_label)
        return {
            "id": r["id"],
            "at": timewords.iso(r["at"], tz),
            **said,
            "actor": actor_out(r),
            "can_undo": bool(r.get("undo")) and not r.get("undone"),
            "undone": bool(r.get("undone")),
            **({"quiet": True} if r.get("quiet") else {}),
        }

    def _row(self, r: dict[str, Any], app_label: str | None) -> dict[str, Any]:
        return self._row_tz(r, app_label, self.tz)
