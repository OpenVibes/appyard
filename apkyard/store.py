"""The shelves: apps, their versions, icons, visibility, downloads' files and the activity log."""

from __future__ import annotations

import base64
import hashlib
import secrets
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from . import icons
from .apk import ApkInfo, BadApk, inspect_apk
from .db import DB, Conflict, Invalid, NotFound, TooLarge, jdump, jload, now
from .deps import is_admin

TRASH_DAYS = 30
VISIBILITY = ("everyone", "admins", "chosen")
CHANNELS = ("stable", "beta")
LISTING_FIELDS = ("label", "summary", "description", "repo_url", "site_url")


def _short(fp: str) -> str:
    return fp[:16] + "…"


class Store:
    def __init__(self, db: DB, data: Path, max_apk_mb: int = 300):
        self.db = db
        self.data = Path(data)
        self.max_apk = max_apk_mb * 1024 * 1024
        self.apks_dir = self.data / "apks"
        self.icons_dir = self.data / "icons"
        self.shots_dir = self.data / "shots"
        self.incoming = self.data / "incoming"
        self.trash_dir = self.data / "trash"
        self._publishing = threading.RLock()  # one publish, delete or undo at a time
        for d in (self.apks_dir, self.icons_dir, self.shots_dir, self.incoming, self.trash_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ activity

    def log(self, action: str, target: str = "", detail: str = "", *, user_id: str | None = None,
            via: str = "web", undo: dict | None = None) -> str:
        aid = secrets.token_hex(8)
        self.db.x("INSERT INTO activity(id, at, user_id, via, action, target, detail, undo) VALUES(?,?,?,?,?,?,?,?)",
                  (aid, now(), user_id, via, action, target, detail[:500], jdump(undo) if undo else None))
        return aid

    def activity(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self.db.q("SELECT a.*, u.email, u.name AS user_name FROM activity a LEFT JOIN users u ON u.id=a.user_id "
                         "ORDER BY a.at DESC, a.rowid DESC LIMIT ?", (limit,))
        for r in rows:
            undo = jload(r.pop("undo"), None)
            r["can_undo"] = bool(undo) and not r["undone"]
        return rows

    def undo(self, activity_id: str) -> None:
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
                    if not self.db.one("SELECT 1 FROM apps WHERE package=?", (u["app"]["package"],)):
                        self._insert("apps", u["app"])
                        for uid in u["access"]:
                            if self.db.one("SELECT 1 FROM users WHERE id=?", (uid,)):
                                self._insert("app_access", {"package": u["app"]["package"], "user_id": uid})
                        for s in u["shots"]:
                            self._insert("shots", s)
                    for v in u["versions"]:
                        r = v["row"]
                        self._insert("versions", r)
                        src, dst = self.trash_dir / v["file"], self.apk_file(r["package"], r["code"], r["sha256"])
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(src, dst)
                        moved.append((src, dst))
                    self._refresh_signer(u["app"]["package"])
                    self.db.x("UPDATE activity SET undone=? WHERE id=?", (now(), activity_id))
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
        rows = self.db.q("SELECT id, undo FROM activity WHERE undo IS NOT NULL AND undone IS NULL AND at < ?",
                         (time.time() - TRASH_DAYS * 86400,))
        for row in rows:
            for v in jload(row["undo"], {}).get("versions", []):
                f = self.trash_dir / v["file"]
                if f.exists():
                    f.unlink()
                    n += 1
            self.db.x("UPDATE activity SET undo=NULL WHERE id=?", (row["id"],))
        return n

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

    def ingest(self, path: Path, *, user_id: str | None, via: str, notes: str = "", channel: str = "stable",
               force_signer: bool = False) -> dict[str, Any]:
        """Checks and publishes an APK waiting in incoming/. The file is moved or deleted either way."""
        path = Path(path)
        try:
            return self._ingest(path, user_id=user_id, via=via, notes=notes, channel=channel, force_signer=force_signer)
        finally:
            path.unlink(missing_ok=True)

    def _ingest(self, path: Path, *, user_id: str | None, via: str, notes: str, channel: str,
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

    def _publish(self, path: Path, info: ApkInfo, *, user_id: str | None, via: str, notes: str, channel: str,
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
        with self.db.tx():
            if not app:
                icon = self._save_icon(info.icon_png or icons.letter_tile(info.label))
                self.db.x("INSERT INTO apps(package, label, signer, icon_sha, created, updated) VALUES(?,?,?,?,?,?)",
                          (info.package, info.label, info.signer, icon, now(), now()))
            else:
                top = self.db.val("SELECT MAX(code) FROM versions WHERE package=?", (info.package,), -1)
                png = self.render_icon(info) if info.code > top else None  # an older version doesn't change the icon
                icon = self._save_icon(png) if png else app["icon_sha"]
                self.db.x("UPDATE apps SET icon_sha=?, updated=? WHERE package=?", (icon, now(), info.package))
                if reset:
                    self.db.x("UPDATE apps SET signer=? WHERE package=?", (info.signer, info.package))
            self.db.x("INSERT INTO versions(id, package, code, name, min_sdk, target_sdk, size, sha256, signer, notes, "
                      "channel, by_user, via, created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (vid, info.package, info.code, info.name, info.min_sdk, info.target_sdk, info.size, info.sha256,
                       info.signer, notes, channel, user_id, via, now()))
            shutil.copy(path, dst)
        if reset:
            self.log("signer.reset", info.package, f"{_short(app['signer'])} → {_short(info.signer)}",
                     user_id=user_id, via=via)
        self.log("version.publish", info.package, f"{info.name} ({info.code})", user_id=user_id, via=via)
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

    @staticmethod
    def _version_out(v: dict[str, Any]) -> dict[str, Any]:
        return {k: v[k] for k in ("id", "package", "code", "name", "min_sdk", "target_sdk", "size", "sha256", "signer",
                                  "notes", "channel", "state", "via", "created")}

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
                                   "repo_url", "site_url", "created", "updated")}
        out["latest"] = self._latest(app["package"])
        beta = self._latest(app["package"], include_beta=True)
        out["latest_beta"] = beta if beta and beta["channel"] == "beta" else None
        out["shots"] = [r["sha"] for r in self.db.q("SELECT sha FROM shots WHERE package=? ORDER BY n", (app["package"],))]
        return out

    def apps_for(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        return [self._app_out(a) for a in self.db.q("SELECT * FROM apps ORDER BY label COLLATE NOCASE")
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

    def versions(self, user: dict[str, Any], package: str) -> list[dict[str, Any]]:
        self.app_for(user, package)
        return [self._version_out(v) for v in
                self.db.q("SELECT * FROM versions WHERE package=? ORDER BY code DESC", (package,))]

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

    def update_listing(self, package: str, **fields: Any) -> None:
        self._app(package)
        sets = {k: str(v).strip() for k, v in fields.items() if k in LISTING_FIELDS and v is not None}
        if not sets:
            return
        if "label" in sets and not sets["label"]:
            raise Invalid("The app needs a name.")
        cols = ", ".join(f"{k}=?" for k in sets)
        self.db.x(f"UPDATE apps SET {cols}, updated=? WHERE package=?", (*sets.values(), now(), package))

    def set_icon(self, package: str, data: bytes, filename: str = "") -> str:
        self._app(package)
        sha = self._save_icon(icons.from_upload(data, filename))
        self.db.x("UPDATE apps SET icon_sha=?, updated=? WHERE package=?", (sha, now(), package))
        return sha

    def set_access(self, package: str, visibility: str, user_ids: list[str]) -> None:
        self._app(package)
        if visibility not in VISIBILITY:
            raise Invalid("visibility must be everyone, admins or chosen.")
        with self.db.tx():
            self.db.x("UPDATE apps SET visibility=?, updated=? WHERE package=?", (visibility, now(), package))
            self.db.x("DELETE FROM app_access WHERE package=?", (package,))
            for uid in user_ids:
                if self.db.one("SELECT 1 FROM users WHERE id=?", (uid,)):
                    self.db.x("INSERT INTO app_access(package, user_id) VALUES(?,?)", (package, uid))

    def set_notes(self, package: str, code: int, notes: str | None = None, channel: str | None = None) -> None:
        if not self.db.one("SELECT 1 FROM versions WHERE package=? AND code=?", (package, code)):
            raise NotFound("No such version.")
        if notes is not None:
            self.db.x("UPDATE versions SET notes=? WHERE package=? AND code=?", (notes, package, code))
        if channel is not None:
            if channel not in CHANNELS:
                raise Invalid("channel must be stable or beta.")
            self.db.x("UPDATE versions SET channel=? WHERE package=? AND code=?", (channel, package, code))

    def yank(self, package: str, code: int, yanked: bool, *, user_id: str | None = None, via: str = "web") -> None:
        state = "yanked" if yanked else "live"
        n = self.db.x("UPDATE versions SET state=? WHERE package=? AND code=?",
                      (state, package, code)).rowcount
        if not n:
            raise NotFound("No such version.")
        self.log("version.yank" if yanked else "version.unyank", package, str(code), user_id=user_id, via=via)

    def _remove(self, package: str, codes: list[int]) -> dict[str, Any]:
        """Moves versions to the trash; returns what undo needs to put them back. Call inside tx()."""
        undo: dict[str, Any] = {
            "app": self._app(package), "versions": [],
            "access": [r["user_id"] for r in self.db.q("SELECT user_id FROM app_access WHERE package=?", (package,))],
            "shots": self.db.q("SELECT * FROM shots WHERE package=?", (package,)),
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

    def delete_version(self, package: str, code: int, *, user_id: str | None = None, via: str = "web") -> str:
        with self._publishing:
            with self.db.tx():
                undo = self._remove(package, [code])
                self._refresh_signer(package)
                name = undo["versions"][0]["row"]["name"]
                aid = self.log("version.delete", package, f"{name} ({code})", user_id=user_id, via=via, undo=undo)
            self._unlink(undo)
            return aid

    def delete_app(self, package: str, *, user_id: str | None = None, via: str = "web") -> str:
        with self._publishing:
            app = self._app(package)
            codes = [v["code"] for v in self.db.q("SELECT code FROM versions WHERE package=?", (package,))]
            with self.db.tx():
                undo = self._remove(package, codes)
                self.db.x("DELETE FROM apps WHERE package=?", (package,))
                n = len(codes)
                aid = self.log("app.delete", package, f"{app['label']}, {n} version{'' if n == 1 else 's'}",
                               user_id=user_id, via=via, undo=undo)
            self._unlink(undo)
            return aid

    # ------------------------------------------------------------------ screenshots

    def add_shot(self, package: str, data: bytes) -> str:
        from PIL import Image
        import io

        self._app(package)
        count = self.db.val("SELECT COUNT(*) FROM shots WHERE package=?", (package,), 0)
        if count >= 8:
            raise Invalid("An app can have up to 8 screenshots.")
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception as e:
            raise Invalid("That file isn't a picture (use PNG, JPEG or WebP).") from e
        im.thumbnail((1600, 1600))
        out = io.BytesIO()
        im.convert("RGB").save(out, "JPEG", quality=85)
        sha = hashlib.sha256(out.getvalue()).hexdigest()[:24]
        d = self.shots_dir / package
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{sha}.jpg").write_bytes(out.getvalue())
        n = self.db.val("SELECT MAX(n) FROM shots WHERE package=?", (package,), -1) + 1
        self.db.x("INSERT INTO shots(package, n, sha) VALUES(?,?,?)", (package, n, sha))
        return sha

    def remove_shot(self, package: str, sha: str) -> None:
        if not self.db.x("DELETE FROM shots WHERE package=? AND sha=?", (package, sha)).rowcount:
            raise NotFound("No such screenshot.")
        (self.shots_dir / package / f"{sha}.jpg").unlink(missing_ok=True)

    # ------------------------------------------------------------------ storage

    def storage(self) -> dict[str, Any]:
        def size(p: Path) -> int:
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

        apps = [{"package": a["package"], "label": a["label"],
                 "versions": self.db.val("SELECT COUNT(*) FROM versions WHERE package=?", (a["package"],), 0),
                 "bytes": size(self.apks_dir / a["package"])}
                for a in self.db.q("SELECT package, label FROM apps ORDER BY label COLLATE NOCASE")]
        usage = shutil.disk_usage(self.data)
        return {"apks": size(self.apks_dir), "icons": size(self.icons_dir), "shots": size(self.shots_dir),
                "trash": size(self.trash_dir), "database": (self.data / "apkyard.sqlite").stat().st_size
                if (self.data / "apkyard.sqlite").exists() else 0,
                "apps": apps, "disk": {"total": usage.total, "free": usage.free}}
