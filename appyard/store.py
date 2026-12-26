"""The shelves: apps, their versions, icons, visibility, downloads' files and the activity log."""

from __future__ import annotations

import base64
import hashlib
import math
import secrets
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from . import icons, pictures, timewords
from .apk import ApkInfo, BadApk, inspect_apk, read_permissions
from .changes import APP, FOR_GOOD_KINDS, KEPT_DAYS, Changes, fetch
from .db import DB, SYSTEM, Actor, Conflict, Invalid, NotFound, TooLarge, jdump, jload, marks, now
from .deps import is_admin
from .notify import Notifier

TRASH_DAYS = 30
VISIBILITY = ("everyone", "admins", "chosen")
CHANNELS = ("stable", "beta")
LISTING_FIELDS = ("label", "summary", "description", "repo_url", "site_url", "developer", "category")
DAY = 86400


def _short(fp: str) -> str:
    return fp[:16] + "…"


class Store:
    def __init__(self, db: DB, data: Path, max_apk_mb: int = 300, tz: str = "UTC",
                 notifier: Notifier | None = None):
        self.db = db
        self.data = Path(data)
        self.max_apk = max_apk_mb * 1024 * 1024
        self.tz = timewords.zone(tz)
        self.notifier = notifier
        self.changes = Changes(db, tz)
        self.apks_dir = self.data / "apks"
        self.icons_dir = self.data / "icons"
        self.shots_dir = self.data / "shots"
        self.banners_dir = self.data / "banners"
        self.incoming = self.data / "incoming"
        self.trash_dir = self.data / "trash"
        self._publishing = threading.RLock()  # one publish, delete or undo at a time
        self._accents: dict[str, str] = {}
        for d in (self.apks_dir, self.icons_dir, self.shots_dir, self.banners_dir, self.incoming, self.trash_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ actors & alerts

    def _user_name(self, user_id: str | None) -> str:
        if not user_id:
            return ""
        u = self.db.one("SELECT name, email FROM users WHERE id=?", (user_id,))
        return (u["name"] or u["email"].split("@")[0]) if u else ""

    def _actor(self, user_id: str | None, via: Actor | str) -> Actor:
        if isinstance(via, Actor):
            return via
        if via == "system":
            return SYSTEM
        if via in ("api", "mcp"):
            return Actor("agent", "", via)
        return Actor("me", self._user_name(user_id), via or "web")

    def _vis_snapshot(self, package: str) -> str:
        app = self.db.one("SELECT visibility FROM apps WHERE package=?", (package,))
        if not app:
            return "admins"
        if app["visibility"] == "chosen":
            uids = [r["user_id"] for r in self.db.q("SELECT user_id FROM app_access WHERE package=?", (package,))]
            return "chosen:" + ",".join(uids)
        return app["visibility"]

    def _enqueue(self, actor: Actor, *, kind: str, obj: str, title: str, summary: str, at: float) -> None:
        if not (self.notifier and self.notifier.enabled):
            return
        text = f"{title}: {summary}" if title and summary else (title or summary)
        self.notifier.enqueue(
            self.db.conn(),
            kind=kind,
            object=obj,
            summary=text,
            actor={"type": actor.type, "name": actor.name, "via": actor.via},
            needs="info",
            fetch=fetch(kind, obj),
            at=timewords.iso(at, self.tz),
        )
        self.db.after(self.notifier.wake)

    def _record(self, action: str, target: str, detail: str, *, user_id: str | None = None,
                actor: Actor | str = "web", kind: str, obj: str, title: str, summary: str,
                undo: dict | None = None, quiet: bool = False, alert: bool = True,
                vis: str | None = None, at: float | None = None) -> str:
        act = self._actor(user_id, actor)
        t = now() if at is None else at
        aid = secrets.token_hex(8)
        clean_summary = " ".join((summary or "").split())[:200]
        self.db.x(
            "INSERT INTO activity(id, at, user_id, via, action, target, detail, undo, "
            "actor_type, actor_name, kind, object, title, summary, quiet, vis) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, t, user_id, act.via, action, target, detail[:500], jdump(undo) if undo else None,
             act.type, act.name[:80], kind, obj, (title or "")[:120], clean_summary,
             1 if quiet else None, vis),
        )
        if alert:
            self._enqueue(act, kind=kind, obj=obj, title=title, summary=clean_summary, at=t)
        return aid

    # ------------------------------------------------------------------ activity

    def log(self, action: str, target: str = "", detail: str = "", *, user_id: str | None = None,
            via: str = "web", undo: dict | None = None) -> str:
        aid = secrets.token_hex(8)
        self.db.x("INSERT INTO activity(id, at, user_id, via, action, target, detail, undo) VALUES(?,?,?,?,?,?,?,?)",
                  (aid, now(), user_id, via, action, target, detail[:500], jdump(undo) if undo else None))
        return aid

    def activity(self, limit: int = 100, *, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        where = ["COALESCE(a.quiet, 0)=0"]
        args: list[Any] = []
        if start or end:
            try:
                tw, ta = timewords.within(start, end, tz=self.tz, created="a.at")
            except timewords.BadTime as e:
                raise Invalid(str(e)) from None
            where.extend(tw)
            args.extend(ta)
        rows = self.db.q(
            "SELECT a.id, a.at, a.user_id, a.via, a.action, a.target, a.detail, a.undo, a.undone, "
            f"u.email, u.name AS user_name FROM activity a LEFT JOIN users u ON u.id=a.user_id "
            f"WHERE {' AND '.join(where)} ORDER BY a.at DESC, a.rowid DESC LIMIT ?",
            (*args, limit),
        )
        for r in rows:
            undo = jload(r.pop("undo"), None)
            r["can_undo"] = bool(undo) and not r["undone"]
        return rows

    def undo(self, activity_id: str, *, user_id: str | None = None, via: Actor | str = "web") -> None:
        """Puts back what a delete removed: the files and the rows, exactly as they were."""
        with self._publishing:
            row = self.db.one("SELECT * FROM activity WHERE id=?", (activity_id,))
            if not row or not row["undo"] or row["undone"]:
                raise Invalid("There's nothing to undo for that entry.")
            u = jload(row["undo"], {})
            for v in u["versions"]:
                if self.db.one("SELECT 1 FROM versions WHERE package=? AND code=?", (v["row"]["package"], v["row"]["code"])):
                    raise Conflict(f"Version code {v['row']['code']} has been published again since.")
                if not (self.trash_dir / v["file"]).exists():
                    raise NotFound("The file is no longer in the trash.")
            moved: list[tuple[Path, Path]] = []
            try:
                with self.db.tx():
                    t = now()
                    pkg = u["app"]["package"]
                    label = u["app"].get("label") or pkg
                    app_missing = not self.db.one("SELECT 1 FROM apps WHERE package=?", (pkg,))
                    if app_missing:
                        self._insert("apps", u["app"])
                        for uid in u["access"]:
                            if self.db.one("SELECT 1 FROM users WHERE id=?", (uid,)):
                                self._insert("app_access", {"package": pkg, "user_id": uid})
                        for s in u["shots"]:
                            self._insert("shots", s)
                        for r in u.get("reviews", []):
                            if self.db.one("SELECT 1 FROM users WHERE id=?", (r["user_id"],)):
                                self._insert("reviews", r)
                    for v in u["versions"]:
                        self._insert("versions", v["row"])
                    self._refresh_signer(pkg)
                    self.db.x("UPDATE activity SET undone=? WHERE id=?", (t, activity_id))
                    if row["action"] == "app.delete" or app_missing:
                        self._record(
                            "app.restore", pkg, label, user_id=user_id, actor=via,
                            kind=f"{APP}.app.restored", obj=f"app:{pkg}", title=label,
                            summary="Restored app from the trash", quiet=True, alert=True,
                            vis=self._vis_snapshot(pkg), at=t,
                        )
                    else:
                        vr = u["versions"][0]["row"]
                        self._record(
                            "version.restore", pkg, f"{vr['name']} ({vr['code']})", user_id=user_id, actor=via,
                            kind=f"{APP}.version.restored", obj=f"version:{pkg}:{vr['code']}", title=label,
                            summary=f"Restored {vr['name']} ({vr['code']}) from the trash", quiet=True, alert=True,
                            vis=self._vis_snapshot(pkg), at=t,
                        )
                    for v in u["versions"]:
                        r = v["row"]
                        src, dst = self.trash_dir / v["file"], self.apk_file(r["package"], r["code"], r["sha256"])
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(src, dst)
                        moved.append((src, dst))
            except BaseException:
                for src, dst in moved:
                    shutil.move(dst, src)
                raise

    def _insert(self, table: str, row: dict[str, Any]) -> None:
        self.db.x(f"INSERT INTO {table}({', '.join(row)}) VALUES({', '.join('?' * len(row))})", tuple(row.values()))

    def _refresh_signer(self, package: str) -> None:
        """The app's key is its newest version's, so taking back a wrongly signed version takes back its key."""
        s = self.db.val("SELECT signer FROM versions WHERE package=? ORDER BY code DESC LIMIT 1", (package,))
        if s:
            self.db.x("UPDATE apps SET signer=? WHERE package=?", (s, package))

    def purge_trash(self) -> int:
        n = 0
        t = time.time()
        cutoff = t - TRASH_DAYS * 86400
        self.db.x(f"DELETE FROM activity WHERE quiet=1 AND kind IN ({marks(len(FOR_GOOD_KINDS))}) AND at<?",
                  (*FOR_GOOD_KINDS, cutoff))
        rows = self.db.q("SELECT id, action, target, detail, title, vis, undo FROM activity "
                         "WHERE undo IS NOT NULL AND undone IS NULL AND at < ?", (cutoff,))
        for row in rows:
            undo = jload(row["undo"], {}) or {}
            files = [self.trash_dir / v["file"] for v in undo.get("versions", [])]
            with self.db.tx():
                self.db.x("UPDATE activity SET undo=NULL WHERE id=?", (row["id"],))
                pkg = row["target"] or ""
                label = row.get("title") or (undo.get("app") or {}).get("label") or pkg
                is_app = row["action"] == "app.delete"
                kind = f"{APP}.app.purged" if is_app else f"{APP}.version.purged"
                obj = f"app:{pkg}" if is_app else (f"version:{pkg}:{undo['versions'][0]['row']['code']}" if undo.get("versions") else f"app:{pkg}")
                vis = row.get("vis") or self._vis_from_undo(undo)
                self._record(
                    "app.purge" if is_app else "version.purge", pkg, row["detail"],
                    user_id=None, actor=SYSTEM, kind=kind, obj=obj, title=label,
                    summary="Expired from the trash", quiet=True, alert=False, vis=vis, at=t,
                )
                def _clean(paths: list[Path] = files) -> None:
                    for f in paths:
                        f.unlink(missing_ok=True)
                self.db.after(_clean)
            n += sum(1 for f in files if not f.exists())
        return n

    @staticmethod
    def _vis_from_undo(undo: dict[str, Any]) -> str:
        v = (undo.get("app") or {}).get("visibility")
        if v == "everyone":
            return "everyone"
        if v == "chosen":
            return "chosen:" + ",".join(undo.get("access") or [])
        return "admins"

    # ------------------------------------------------------------------ files

    def apk_file(self, package: str, code: int, sha256: str) -> Path:
        return self.apks_dir / package / f"{code}-{sha256[:12]}.apk"

    def apk_path(self, package: str, code: int) -> Path:
        sha = self.db.val("SELECT sha256 FROM versions WHERE package=? AND code=?", (package, code))
        if not sha:
            raise NotFound("No such version.")
        return self.apk_file(package, code, sha)

    def new_incoming(self) -> Path:
        return self.incoming / f"{secrets.token_hex(8)}.apk"

    # ------------------------------------------------------------------ publishing

    def render_icon(self, info: ApkInfo) -> bytes | None:
        return info.icon_png

    def _save_icon(self, png: bytes) -> str:
        sha = hashlib.sha256(png).hexdigest()[:24]
        (self.icons_dir / f"{sha}.png").write_bytes(png)
        return sha

    def ingest(self, path: Path, *, user_id: str | None, via: Actor | str, notes: str = "", channel: str = "stable",
               force_signer: bool = False) -> dict[str, Any]:
        """Checks and publishes an APK waiting in incoming/. The file is moved or deleted either way."""
        path = Path(path)
        try:
            return self._ingest(path, user_id=user_id, via=via, notes=notes, channel=channel, force_signer=force_signer)
        finally:
            path.unlink(missing_ok=True)

    def _ingest(self, path: Path, *, user_id: str | None, via: Actor | str, notes: str, channel: str,
                force_signer: bool) -> dict[str, Any]:
        if channel not in CHANNELS:
            raise Invalid("channel must be stable or beta.")
        if not path.exists():
            raise BadApk("The upload didn't arrive.")
        if path.stat().st_size > self.max_apk:
            raise TooLarge(f"The APK is larger than {self.max_apk // 1024 // 1024} MB.")
        info = inspect_apk(path)
        with self._publishing:
            return self._publish(path, info, user_id=user_id, via=via, notes=notes, channel=channel,
                                 force_signer=force_signer)

    def _publish(self, path: Path, info: ApkInfo, *, user_id: str | None, via: Actor | str, notes: str, channel: str,
                 force_signer: bool) -> dict[str, Any]:
        existing = self.db.one("SELECT * FROM versions WHERE package=? AND code=?", (info.package, info.code))
        if existing and existing["sha256"] == info.sha256:
            return {**self._version_out(existing), "existing": True}
        app = self.db.one("SELECT * FROM apps WHERE package=?", (info.package,))
        reset = False
        if app and app["signer"] != info.signer:
            if not force_signer:
                raise Conflict(f"{info.package} is signed with {_short(app['signer'])} in the store, but this APK is "
                               f"signed with {_short(info.signer)}. Android won't update one over the other; check "
                               "that the build used the app's release key.", signer=info.signer, expected=app["signer"])
            reset = True
        if existing:
            raise Conflict(f"{info.package} {info.code} ({info.name}) is already in the store as a different file. "
                           "Raise versionCode and build again.")
        dst = self.apk_file(info.package, info.code, info.sha256)
        dst.parent.mkdir(parents=True, exist_ok=True)
        vid = secrets.token_hex(8)
        actor = self._actor(user_id, via)
        copied = False
        try:
            with self.db.tx():
                t = now()
                if not app:
                    icon = self._save_icon(info.icon_png or icons.letter_tile(info.label))
                    self.db.x("INSERT INTO apps(package, label, signer, icon_sha, created, updated) VALUES(?,?,?,?,?,?)",
                              (info.package, info.label, info.signer, icon, t, t))
                    label = info.label
                else:
                    top = self.db.val("SELECT MAX(code) FROM versions WHERE package=?", (info.package,), -1)
                    png = self.render_icon(info) if info.code > top else None  # an older version doesn't change the icon
                    icon = self._save_icon(png) if png else app["icon_sha"]
                    self.db.x("UPDATE apps SET icon_sha=?, updated=? WHERE package=?", (icon, t, info.package))
                    if reset:
                        self.db.x("UPDATE apps SET signer=? WHERE package=?", (info.signer, info.package))
                    label = app["label"]
                self.db.x(
                    "INSERT INTO versions(id, package, code, name, min_sdk, target_sdk, size, sha256, signer, notes, "
                    "channel, by_user, via, created, updated, permissions) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (vid, info.package, info.code, info.name, info.min_sdk, info.target_sdk, info.size, info.sha256,
                     info.signer, notes, channel, user_id, actor.via, t, t, jdump(info.permissions)),
                )
                vis = self._vis_snapshot(info.package)
                if reset:
                    self._record(
                        "signer.reset", info.package, f"{_short(app['signer'])} → {_short(info.signer)}",
                        user_id=user_id, actor=actor, kind=f"{APP}.app.updated", obj=f"app:{info.package}",
                        title=label, summary="Accepted a new signing key", alert=False, vis=vis, at=t,
                    )
                extra = " (beta)" if channel == "beta" else ""
                self._record(
                    "version.publish", info.package, f"{info.name} ({info.code})",
                    user_id=user_id, actor=actor, kind=f"{APP}.version.created",
                    obj=f"version:{info.package}:{info.code}", title=label,
                    summary=f"Published {info.name} ({info.code}){extra}", alert=True, vis=vis, at=t,
                )
                shutil.copy(path, dst)
                copied = True
        except BaseException:
            if copied:
                dst.unlink(missing_ok=True)
            raise
        return {**self._version_out(self.db.one("SELECT * FROM versions WHERE id=?", (vid,))), "existing": False}

    def preview(self, path: Path) -> dict[str, Any]:
        """What an APK is and what publishing it would do: new, update, older, same, conflict or other-signer."""
        i = inspect_apk(path)
        out: dict[str, Any] = {"package": i.package, "code": i.code, "name": i.name, "label": i.label,
                               "min_sdk": i.min_sdk, "target_sdk": i.target_sdk, "size": i.size, "sha256": i.sha256,
                               "signer": i.signer, "message": ""}
        png = i.icon_png or icons.letter_tile(i.label)
        out["icon"] = "data:image/png;base64," + base64.b64encode(png).decode()
        app = self.db.one("SELECT * FROM apps WHERE package=?", (i.package,))
        same = self.db.one("SELECT * FROM versions WHERE package=? AND code=?", (i.package, i.code))
        top = self.db.val("SELECT MAX(code) FROM versions WHERE package=? AND state='live'", (i.package,))
        if same and same["sha256"] == i.sha256:
            out["status"] = "same"
            out["message"] = "This exact file is already in the store."
        elif app and app["signer"] != i.signer and not same:
            out["status"] = "other-signer"
            out["message"] = (f"This APK is signed with another key ({_short(i.signer)}) than the store's copy "
                              f"({_short(app['signer'])}). Phones would have to uninstall the app to install it.")
        elif same:
            out["status"] = "conflict"
            out["message"] = f"Version code {i.code} is already in the store as a different file. Raise versionCode and build again."
            if app and app["signer"] != i.signer:
                out["message"] += " It's also signed with another key."
        elif not app:
            out["status"] = "new"
        elif top is not None and i.code < top:
            out["status"] = "older"
            out["message"] = f"Older than the newest version in the store (version code {top})."
        else:
            out["status"] = "update"
        return out

    # ------------------------------------------------------------------ reading

    def _version_out(self, v: dict[str, Any]) -> dict[str, Any]:
        out = {k: v[k] for k in ("id", "package", "code", "name", "min_sdk", "target_sdk", "size", "sha256", "signer",
                                 "notes", "channel", "state", "via", "created")}
        out["permissions"] = jload(v["permissions"], [])
        upd = v.get("updated") if v.get("updated") is not None else v["created"]
        out["created_at"] = timewords.iso(v["created"], self.tz)
        out["updated_at"] = timewords.iso(upd, self.tz)
        return out

    def _visible(self, user: dict[str, Any], app: dict[str, Any]) -> bool:
        if is_admin(user) or app["visibility"] == "everyone":
            return True
        if app["visibility"] == "chosen":
            return bool(self.db.one("SELECT 1 FROM app_access WHERE package=? AND user_id=?", (app["package"], user["id"])))
        return False

    def _latest(self, package: str, include_beta: bool = False) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM versions WHERE package=? AND state='live' AND (channel='stable' OR ?) "
                          "ORDER BY code DESC LIMIT 1", (package, 1 if include_beta else 0))
        return self._version_out(row) if row else None

    def _app_out(self, app: dict[str, Any]) -> dict[str, Any]:
        out = {k: app[k] for k in ("package", "label", "summary", "description", "icon_sha", "signer", "visibility",
                                   "repo_url", "site_url", "created", "updated", "developer", "category", "banner_sha")}
        out["created_at"] = timewords.iso(app["created"], self.tz)
        out["updated_at"] = timewords.iso(app["updated"] if app["updated"] is not None else app["created"], self.tz)
        out["featured"] = bool(app["featured"])
        out["accent"] = self._accent(app["icon_sha"])
        out["rating"] = self._rating(app["package"])
        out["downloads"] = self.db.val("SELECT COUNT(*) FROM downloads WHERE package=?", (app["package"],), 0)
        out["latest"] = self._latest(app["package"])
        beta = self._latest(app["package"], include_beta=True)
        out["latest_beta"] = beta if beta and beta["channel"] == "beta" else None
        out["shots"] = [r["sha"] for r in self.db.q("SELECT sha FROM shots WHERE package=? ORDER BY n", (app["package"],))]
        out["trend"] = self._trend(app["package"], out["latest"] or out["latest_beta"])
        return out

    def _accent(self, icon_sha: str | None) -> str:
        if not icon_sha:
            return pictures.DEFAULT_ACCENT
        if icon_sha not in self._accents:
            f = self.icons_dir / f"{icon_sha}.png"
            self._accents[icon_sha] = pictures.accent(f.read_bytes()) if f.exists() else pictures.DEFAULT_ACCENT
        return self._accents[icon_sha]

    def _rating(self, package: str) -> dict[str, Any]:
        r = self.db.one("SELECT AVG(stars) AS avg, COUNT(*) AS n FROM reviews WHERE package=?", (package,))
        return {"avg": round(r["avg"], 1) if r and r["avg"] else None, "count": r["n"] if r else 0}

    def _trend(self, package: str, latest: dict[str, Any] | None) -> float:
        """How lively an app is: its downloads in the last two weeks, newer ones counting more, plus a
        nudge for a fresh release so that new work shows up before anyone has downloaded it."""
        t = now()
        got = sum(math.exp(-(t - r["at"]) / (5 * DAY)) for r in
                  self.db.q("SELECT at FROM downloads WHERE package=? AND at > ?", (package, t - 14 * DAY)))
        fresh = 1.5 * math.exp(-max(0.0, t - latest["created"]) / (7 * DAY)) if latest else 0.0
        return round(got + fresh, 3)

    def count_download(self, user_id: str, package: str, code: int, *, via: str = "phone") -> None:
        """One per person, version and ten minutes: a download that's resumed or retried isn't two."""
        with self.db.tx():
            t = now()
            if self.db.one("SELECT 1 FROM downloads WHERE package=? AND code=? AND user_id=? AND at > ?",
                           (package, code, user_id, t - 600)):
                return
            self.db.x("INSERT INTO downloads(package, code, user_id, at) VALUES(?,?,?,?)", (package, code, user_id, t))
            app = self.db.one("SELECT label FROM apps WHERE package=?", (package,))
            v = self.db.one("SELECT name FROM versions WHERE package=? AND code=?", (package, code))
            label = app["label"] if app else package
            vname = v["name"] if v else str(code)
            self._record(
                "version.install", package, f"{vname} ({code})",
                user_id=user_id, actor=Actor("me", self._user_name(user_id), via),
                kind=f"{APP}.install.recorded", obj=f"version:{package}:{code}",
                title=label, summary=f"Installed {vname} ({code})",
                quiet=True, alert=False, vis=self._vis_snapshot(package), at=t,
            )

    def downloads(self, user: dict[str, Any], *, package: str = "", start: str | None = None,
                  end: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        where = ["1=1"]
        args: list[Any] = []
        if start or end:
            try:
                tw, ta = timewords.within(start, end, tz=self.tz, created="d.at")
            except timewords.BadTime as e:
                raise Invalid(str(e)) from None
            where.extend(tw)
            args.extend(ta)
        if package:
            self.app_for(user, package)
            where.append("d.package=?")
            args.append(package)
        admin = is_admin(user)
        if not admin:
            where.append("d.user_id=?")
            args.append(user["id"])
        apps_map = {a["package"]: a for a in self.db.q("SELECT * FROM apps")}
        rows = self.db.q(
            "SELECT d.package, d.code, d.user_id, d.at, u.name AS user_name, u.email AS user_email "
            f"FROM downloads d LEFT JOIN users u ON u.id=d.user_id WHERE {' AND '.join(where)} "
            "ORDER BY d.at DESC, d.rowid DESC LIMIT ?",
            (*args, max(1, min(limit, 500))),
        )
        out = []
        for r in rows:
            app = apps_map.get(r["package"])
            if not admin and (not app or not self._visible(user, app)):
                continue
            item: dict[str, Any] = {
                "package": r["package"],
                "label": app["label"] if app else r["package"],
                "code": r["code"],
                "at": r["at"],
                "created_at": timewords.iso(r["at"], self.tz),
            }
            if admin:
                item["user"] = r["user_name"] or (r["user_email"] or "").split("@")[0]
            out.append(item)
        return out

    def fill_permissions(self) -> int:
        """Reads the permissions of versions published before the store kept them."""
        n = 0
        for v in self.db.q("SELECT id, package, code, sha256 FROM versions WHERE permissions IS NULL"):
            try:
                perms = read_permissions(self.apk_file(v["package"], v["code"], v["sha256"]))
            except Exception:
                perms = []
            self.db.x("UPDATE versions SET permissions=? WHERE id=?", (jdump(perms), v["id"]))
            n += 1
        return n

    # ------------------------------------------------------------------ ratings

    def reviews(self, user: dict[str, Any], package: str, *, start: str | None = None,
                end: str | None = None, by: str | None = None) -> dict[str, Any]:
        self.app_for(user, package)
        where = ["r.package=?"]
        args: list[Any] = [package]
        if start or end or by:
            try:
                tw, ta = timewords.within(start, end, by, tz=self.tz, created="r.updated", updated="r.updated")
            except timewords.BadTime as e:
                raise Invalid(str(e)) from None
            where.extend(tw)
            args.extend(ta)
        rows = self.db.q(
            f"SELECT r.*, u.name FROM reviews r JOIN users u ON u.id=r.user_id WHERE {' AND '.join(where)} "
            "ORDER BY r.updated DESC",
            args,
        )
        bars = {str(s): sum(r["stars"] == s for r in rows) for s in range(5, 0, -1)}
        out = [{"name": r["name"] or "Someone", "stars": r["stars"], "text": r["text"], "updated": r["updated"],
                "updated_at": timewords.iso(r["updated"], self.tz), "mine": r["user_id"] == user["id"]} for r in rows]
        return {**self._rating(package), "bars": bars, "reviews": out, "mine": next((r for r in out if r["mine"]), None)}

    def review(self, user: dict[str, Any], package: str, stars: int, text: str = "", *,
               via: Actor | str = "web") -> None:
        app = self.app_for(user, package)
        if not 1 <= stars <= 5:
            raise Invalid("Give it 1 to 5 stars.")
        with self.db.tx():
            t = now()
            self.db.x("INSERT INTO reviews(package, user_id, stars, text, updated) VALUES(?,?,?,?,?) "
                      "ON CONFLICT(package, user_id) DO UPDATE SET stars=excluded.stars, text=excluded.text, updated=excluded.updated",
                      (package, user["id"], stars, text.strip()[:2000], t))
            self._record(
                "review.set", package, f"{stars} stars", user_id=user["id"], actor=via,
                kind=f"{APP}.review.updated", obj=f"app:{package}", title=app["label"],
                summary=f"Rated {stars} star{'' if stars == 1 else 's'}", quiet=True, alert=False,
                vis=self._vis_snapshot(package), at=t,
            )

    def unreview(self, user: dict[str, Any], package: str, *, via: Actor | str = "web") -> None:
        app = self.app_for(user, package)
        with self.db.tx():
            deleted = self.db.x("DELETE FROM reviews WHERE package=? AND user_id=?", (package, user["id"])).rowcount
            if deleted:
                self._record(
                    "review.delete", package, "", user_id=user["id"], actor=via,
                    kind=f"{APP}.review.deleted", obj=f"app:{package}", title=app["label"],
                    summary="Removed review", quiet=True, alert=False, vis=self._vis_snapshot(package),
                )

    def apps_for(self, user: dict[str, Any], *, start: str | None = None, end: str | None = None,
                 by: str | None = None) -> list[dict[str, Any]]:
        where = ["1=1"]
        args: list[Any] = []
        if start or end or by:
            try:
                tw, ta = timewords.within(start, end, by, tz=self.tz, created="created", updated="COALESCE(updated, created)")
            except timewords.BadTime as e:
                raise Invalid(str(e)) from None
            where.extend(tw)
            args.extend(ta)
        return [self._app_out(a) for a in self.db.q(f"SELECT * FROM apps WHERE {' AND '.join(where)} ORDER BY label COLLATE NOCASE", args)
                if self._visible(user, a)]

    def _app(self, package: str) -> dict[str, Any]:
        a = self.db.one("SELECT * FROM apps WHERE package=?", (package,))
        if not a:
            raise NotFound("No such app.")
        return a

    def app_for(self, user: dict[str, Any], package: str) -> dict[str, Any]:
        a = self.db.one("SELECT * FROM apps WHERE package=?", (package,))
        if not a or not self._visible(user, a):
            raise NotFound("No such app.")
        out = self._app_out(a)
        if is_admin(user):
            out["access"] = [r["user_id"] for r in self.db.q("SELECT user_id FROM app_access WHERE package=?", (package,))]
        return out

    def versions(self, user: dict[str, Any], package: str, *, start: str | None = None,
                 end: str | None = None, by: str | None = None) -> list[dict[str, Any]]:
        self.app_for(user, package)
        where = ["package=?"]
        args: list[Any] = [package]
        if start or end or by:
            try:
                tw, ta = timewords.within(start, end, by, tz=self.tz, created="created", updated="COALESCE(updated, created)")
            except timewords.BadTime as e:
                raise Invalid(str(e)) from None
            where.extend(tw)
            args.extend(ta)
        return [self._version_out(v) for v in
                self.db.q(f"SELECT * FROM versions WHERE {' AND '.join(where)} ORDER BY code DESC", args)]

    def version(self, user: dict[str, Any], package: str, code: int) -> dict[str, Any]:
        self.app_for(user, package)
        v = self.db.one("SELECT * FROM versions WHERE package=? AND code=?", (package, code))
        if not v:
            raise NotFound("No such version.")
        return self._version_out(v)

    def updates(self, user: dict[str, Any], installed: dict[str, int], include_beta: bool) -> list[dict[str, Any]]:
        out = []
        for a in self.db.q("SELECT * FROM apps ORDER BY label COLLATE NOCASE"):
            if a["package"] not in installed or not self._visible(user, a):
                continue
            v = self._latest(a["package"], include_beta)
            if v and v["code"] > installed[a["package"]]:
                out.append({"package": a["package"], "label": a["label"], "icon_sha": a["icon_sha"],
                            "signer": a["signer"], "version": v})
        return out

    # ------------------------------------------------------------------ editing

    def update_listing(self, package: str, *, user_id: str | None = None, actor: Actor | None = None,
                       visibility: str | None = None, user_ids: list[str] | None = None, **fields: Any) -> None:
        old = self._app(package)
        sets: dict[str, Any] = {k: str(v).strip() for k, v in fields.items() if k in LISTING_FIELDS and v is not None}
        if fields.get("featured") is not None:
            sets["featured"] = 1 if fields["featured"] else 0
        if "label" in sets and not sets["label"]:
            raise Invalid("The app needs a name.")
        if visibility is not None and visibility not in VISIBILITY:
            raise Invalid("visibility must be everyone, admins or chosen.")
        if not sets and visibility is None:
            return
        with self.db.tx():
            t = now()
            changed = [k for k, v in sets.items() if old.get(k) != v]
            if sets:
                cols = ", ".join(f"{k}=?" for k in sets)
                self.db.x(f"UPDATE apps SET {cols}, updated=? WHERE package=?", (*sets.values(), t, package))
            vis_changed = False
            if visibility is not None:
                vis_changed = (visibility != old["visibility"]) or (visibility == "chosen")
                self.db.x("UPDATE apps SET visibility=?, updated=? WHERE package=?", (visibility, t, package))
                self.db.x("DELETE FROM app_access WHERE package=?", (package,))
                for uid in user_ids or []:
                    if self.db.one("SELECT 1 FROM users WHERE id=?", (uid,)):
                        self.db.x("INSERT INTO app_access(package, user_id) VALUES(?,?)", (package, uid))
                self.db.x("UPDATE activity SET vis=? WHERE target=?", (self._vis_snapshot(package), package))
            if actor is not None and (changed or vis_changed):
                label = str(sets.get("label", old["label"]))
                bits = []
                if "label" in changed:
                    bits.append(f"Renamed, was {old['label']}")
                others = [f.replace("_", " ") for f in changed if f != "label"]
                if others:
                    bits.append("changed " + ", ".join(others))
                if vis_changed and visibility is not None:
                    bits.append(f"visibility set to {visibility}")
                summary = "; ".join(bits)
                summary = (summary[:1].upper() + summary[1:]) if summary else "Updated listing"
                self._record(
                    "listing.edit", package, "", user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=label,
                    summary=summary, alert=True, vis=self._vis_snapshot(package), at=t,
                )

    def set_icon(self, package: str, data: bytes, filename: str = "", *,
                 user_id: str | None = None, actor: Actor | None = None) -> str:
        app = self._app(package)
        sha = self._save_icon(icons.from_upload(data, filename))
        with self.db.tx():
            t = now()
            self.db.x("UPDATE apps SET icon_sha=?, updated=? WHERE package=?", (sha, t, package))
            if actor is not None:
                self._record(
                    "icon.set", package, "", user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=app["label"],
                    summary="Changed the icon", alert=True, vis=self._vis_snapshot(package), at=t,
                )
        return sha

    def set_banner(self, package: str, data: bytes, filename: str = "", *,
                   user_id: str | None = None, actor: Actor | None = None) -> str:
        app = self._app(package)
        jpg = pictures.banner(data, filename)
        sha = hashlib.sha256(jpg).hexdigest()[:24]
        (self.banners_dir / f"{sha}.jpg").write_bytes(jpg)
        with self.db.tx():
            t = now()
            self.db.x("UPDATE apps SET banner_sha=?, updated=? WHERE package=?", (sha, t, package))
            if actor is not None:
                self._record(
                    "banner.set", package, "", user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=app["label"],
                    summary="Changed the banner", alert=True, vis=self._vis_snapshot(package), at=t,
                )
        return sha

    def clear_banner(self, package: str, *, user_id: str | None = None, actor: Actor | None = None) -> None:
        app = self._app(package)
        with self.db.tx():
            t = now()
            self.db.x("UPDATE apps SET banner_sha=NULL, updated=? WHERE package=?", (t, package))
            if actor is not None:
                self._record(
                    "banner.clear", package, "", user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=app["label"],
                    summary="Removed the banner", alert=True, vis=self._vis_snapshot(package), at=t,
                )

    def set_access(self, package: str, visibility: str, user_ids: list[str], *,
                   user_id: str | None = None, actor: Actor | None = None) -> None:
        app = self._app(package)
        if visibility not in VISIBILITY:
            raise Invalid("visibility must be everyone, admins or chosen.")
        with self.db.tx():
            t = now()
            self.db.x("UPDATE apps SET visibility=?, updated=? WHERE package=?", (visibility, t, package))
            self.db.x("DELETE FROM app_access WHERE package=?", (package,))
            for uid in user_ids:
                if self.db.one("SELECT 1 FROM users WHERE id=?", (uid,)):
                    self.db.x("INSERT INTO app_access(package, user_id) VALUES(?,?)", (package, uid))
            snap = self._vis_snapshot(package)
            self.db.x("UPDATE activity SET vis=? WHERE target=?", (snap, package))
            if actor is not None:
                self._record(
                    "access.set", package, visibility, user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=app["label"],
                    summary=f"Changed visibility to {visibility}", alert=True,
                    vis=snap, at=t,
                )

    def set_notes(self, package: str, code: int, notes: str | None = None, channel: str | None = None, *,
                  user_id: str | None = None, actor: Actor | None = None, alert: bool = True) -> None:
        v = self.db.one("SELECT * FROM versions WHERE package=? AND code=?", (package, code))
        if not v:
            raise NotFound("No such version.")
        if channel is not None and channel not in CHANNELS:
            raise Invalid("channel must be stable or beta.")
        app = self._app(package)
        with self.db.tx():
            t = now()
            bits = []
            if notes is not None and notes != v["notes"]:
                self.db.x("UPDATE versions SET notes=?, updated=? WHERE package=? AND code=?", (notes, t, package, code))
                bits.append("updated release notes")
            elif notes is not None:
                self.db.x("UPDATE versions SET notes=? WHERE package=? AND code=?", (notes, package, code))
            if channel is not None and channel != v["channel"]:
                self.db.x("UPDATE versions SET channel=?, updated=? WHERE package=? AND code=?", (channel, t, package, code))
                bits.append(f"moved to {channel}")
            if actor is not None and bits:
                summary = "; ".join(bits)
                summary = f"{summary[:1].upper() + summary[1:]} for {v['name']} ({code})"
                self._record(
                    "version.edit", package, f"{v['name']} ({code})", user_id=user_id, actor=actor,
                    kind=f"{APP}.version.updated", obj=f"version:{package}:{code}", title=app["label"],
                    summary=summary, quiet=True, alert=alert, vis=self._vis_snapshot(package), at=t,
                )

    def yank(self, package: str, code: int, yanked: bool, *, user_id: str | None = None,
             via: Actor | str = "web", alert: bool = True) -> None:
        v = self.db.one("SELECT * FROM versions WHERE package=? AND code=?", (package, code))
        if not v:
            raise NotFound("No such version.")
        app = self._app(package)
        state = "yanked" if yanked else "live"
        with self.db.tx():
            t = now()
            self.db.x("UPDATE versions SET state=?, updated=? WHERE package=? AND code=?", (state, t, package, code))
            self._record(
                "version.yank" if yanked else "version.unyank", package, str(code),
                user_id=user_id, actor=via,
                kind=f"{APP}.version.hidden" if yanked else f"{APP}.version.restored",
                obj=f"version:{package}:{code}", title=app["label"],
                summary=f"{'Stopped offering' if yanked else 'Offered again'} {v['name']} ({code})",
                alert=alert, vis=self._vis_snapshot(package), at=t,
            )

    def edit_version(self, package: str, code: int, *, notes: str | None = None, channel: str | None = None,
                     yanked: bool | None = None, user_id: str | None = None, actor: Actor | None = None) -> None:
        """Apply notes/channel/yank edits to a version in one transaction and at most one alert."""
        with self.db.tx():
            if notes is not None or channel is not None:
                self.set_notes(package, code, notes, channel, user_id=user_id, actor=actor, alert=yanked is None)
            if yanked is not None:
                self.yank(package, code, yanked, user_id=user_id, via=actor or "web", alert=True)

    def _remove(self, package: str, codes: list[int]) -> dict[str, Any]:
        """Moves versions to the trash; returns what undo needs to put them back. Call inside tx()."""
        undo: dict[str, Any] = {
            "app": self._app(package), "versions": [],
            "access": [r["user_id"] for r in self.db.q("SELECT user_id FROM app_access WHERE package=?", (package,))],
            "shots": self.db.q("SELECT * FROM shots WHERE package=?", (package,)),
            "reviews": self.db.q("SELECT * FROM reviews WHERE package=?", (package,)),
        }
        for code in codes:
            row = self.db.one("SELECT * FROM versions WHERE package=? AND code=?", (package, code))
            if not row:
                raise NotFound("No such version.")
            name = f"{secrets.token_hex(6)}-{package}-{code}.apk"
            src = self.apk_file(package, code, row["sha256"])
            if src.exists():
                shutil.copy2(src, self.trash_dir / name)
            undo["versions"].append({"row": row, "file": name})
            self.db.x("DELETE FROM versions WHERE id=?", (row["id"],))
        return undo

    def _unlink(self, undo: dict[str, Any]) -> None:
        for v in undo["versions"]:
            r = v["row"]
            self.apk_file(r["package"], r["code"], r["sha256"]).unlink(missing_ok=True)

    def _cleanup_trash_copies(self, undo: dict[str, Any] | None) -> None:
        if not undo:
            return
        for v in undo.get("versions", []):
            (self.trash_dir / v["file"]).unlink(missing_ok=True)

    def delete_version(self, package: str, code: int, *, user_id: str | None = None, via: Actor | str = "web") -> str:
        with self._publishing:
            undo: dict[str, Any] | None = None
            try:
                with self.db.tx():
                    app = self._app(package)
                    vis = self._vis_snapshot(package)
                    undo = self._remove(package, [code])
                    self._refresh_signer(package)
                    name = undo["versions"][0]["row"]["name"]
                    aid = self._record(
                        "version.delete", package, f"{name} ({code})", user_id=user_id, actor=via,
                        kind=f"{APP}.version.deleted", obj=f"version:{package}:{code}",
                        title=app["label"], summary=f"Removed {name} ({code})",
                        undo=undo, alert=True, vis=vis,
                    )
                    self.db.after(lambda u=undo: self._unlink(u))
                    return aid
            except BaseException:
                self._cleanup_trash_copies(undo)
                raise

    def delete_app(self, package: str, *, user_id: str | None = None, via: Actor | str = "web") -> str:
        with self._publishing:
            app = self._app(package)
            vis = self._vis_snapshot(package)
            codes = [v["code"] for v in self.db.q("SELECT code FROM versions WHERE package=?", (package,))]
            undo: dict[str, Any] | None = None
            try:
                with self.db.tx():
                    undo = self._remove(package, codes)
                    self.db.x("DELETE FROM apps WHERE package=?", (package,))
                    self.db.x("UPDATE activity SET vis=? WHERE target=?", (vis, package))
                    n = len(codes)
                    aid = self._record(
                        "app.delete", package, f"{app['label']}, {n} version{'' if n == 1 else 's'}",
                        user_id=user_id, actor=via, kind=f"{APP}.app.deleted", obj=f"app:{package}",
                        title=app["label"], summary=f"Removed app ({n} version{'' if n == 1 else 's'})",
                        undo=undo, alert=True, vis=vis,
                    )
                    self.db.after(lambda u=undo: self._unlink(u))
                    return aid
            except BaseException:
                self._cleanup_trash_copies(undo)
                raise

    # ------------------------------------------------------------------ screenshots

    def add_shot(self, package: str, data: bytes, *, user_id: str | None = None, actor: Actor | None = None) -> str:
        app = self._app(package)
        count = self.db.val("SELECT COUNT(*) FROM shots WHERE package=?", (package,), 0)
        if count >= 8:
            raise Invalid("An app can have up to 8 screenshots.")
        jpg = pictures.screenshot(data)
        sha = hashlib.sha256(jpg).hexdigest()[:24]
        if self.db.one("SELECT 1 FROM shots WHERE package=? AND sha=?", (package, sha)):
            return sha
        d = self.shots_dir / package
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{sha}.jpg").write_bytes(jpg)
        with self.db.tx():
            t = now()
            n = self.db.val("SELECT MAX(n) FROM shots WHERE package=?", (package,), -1) + 1
            self.db.x("INSERT INTO shots(package, n, sha) VALUES(?,?,?)", (package, n, sha))
            self.db.x("UPDATE apps SET updated=? WHERE package=?", (t, package))
            if actor is not None:
                self._record(
                    "shot.add", package, "", user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=app["label"],
                    summary="Added a screenshot", quiet=True, alert=True, vis=self._vis_snapshot(package), at=t,
                )
        return sha

    def remove_shot(self, package: str, sha: str, *, user_id: str | None = None, actor: Actor | None = None) -> None:
        self.remove_shots(package, [sha], user_id=user_id, actor=actor)

    def remove_shots(self, package: str, shas: list[str], *, user_id: str | None = None,
                     actor: Actor | None = None) -> int:
        if not shas:
            return 0
        app = self._app(package)
        with self.db.tx():
            t = now()
            for sha in shas:
                if not self.db.x("DELETE FROM shots WHERE package=? AND sha=?", (package, sha)).rowcount:
                    raise NotFound("No such screenshot.")
            self.db.x("UPDATE apps SET updated=? WHERE package=?", (t, package))
            if actor is not None:
                n = len(shas)
                self._record(
                    "shot.remove", package, "", user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=app["label"],
                    summary=f"Removed {n} screenshot{'' if n == 1 else 's'}", quiet=True, alert=True,
                    vis=self._vis_snapshot(package), at=t,
                )
            paths = [self.shots_dir / package / f"{sha}.jpg" for sha in shas]
            self.db.after(lambda ps=paths: [p.unlink(missing_ok=True) for p in ps])
        return len(shas)

    def order_shots(self, package: str, shas: list[str], *, user_id: str | None = None,
                    actor: Actor | None = None) -> None:
        app = self._app(package)
        with self.db.tx():
            have = [r["sha"] for r in self.db.q("SELECT sha FROM shots WHERE package=? ORDER BY n", (package,))]
            if sorted(have) != sorted(shas):
                raise Invalid("List every screenshot of the app once.")
            t = now()
            self.db.x("DELETE FROM shots WHERE package=?", (package,))
            for n, sha in enumerate(shas):
                self.db.x("INSERT INTO shots(package, n, sha) VALUES(?,?,?)", (package, n, sha))
            self.db.x("UPDATE apps SET updated=? WHERE package=?", (t, package))
            if actor is not None and have != shas:
                self._record(
                    "shot.order", package, "", user_id=user_id, actor=actor,
                    kind=f"{APP}.app.updated", obj=f"app:{package}", title=app["label"],
                    summary="Reordered screenshots", quiet=True, alert=True, vis=self._vis_snapshot(package), at=t,
                )

    # ------------------------------------------------------------------ storage

    def storage(self) -> dict[str, Any]:
        def size(p: Path) -> int:
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

        apps = [{"package": a["package"], "label": a["label"],
                 "versions": self.db.val("SELECT COUNT(*) FROM versions WHERE package=?", (a["package"],), 0),
                 "bytes": size(self.apks_dir / a["package"])}
                for a in self.db.q("SELECT package, label FROM apps ORDER BY label COLLATE NOCASE")]
        usage = shutil.disk_usage(self.data)
        return {"apks": size(self.apks_dir), "icons": size(self.icons_dir), "shots": size(self.shots_dir), "banners": size(self.banners_dir),
                "trash": size(self.trash_dir), "database": (self.data / "appyard.sqlite").stat().st_size
                if (self.data / "appyard.sqlite").exists() else 0,
                "apps": apps, "disk": {"total": usage.total, "free": usage.free}}
