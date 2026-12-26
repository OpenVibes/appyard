"""Times, `changes` and alerts (docs/CHANGES.md), and that nothing an older client reads has changed.

data/ holds a made-up store saved by 0.2.1, and what 0.2.1 answered for it.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from fastapi.testclient import TestClient

from appyard.app import create_app
from appyard.config import Settings
from appyard.db import Actor
from appyard.notify import Notifier

from .conftest import FIXTURES
from .helpers import auth, owner
from .test_api import ALPHA, member, upload

BETA = "com.example.beta"
GAMMA = "com.example.gamma"
DATA = Path(__file__).parent / "data"
OLD_CODE = Path(os.environ.get("OLD_CODE", "/no/old/code"))          # a checkout of the release before `changes`, to run its real code too
API = "/api/v1"
DAY = 86400
NEW_FIELDS = {"created_at", "updated_at"}


def pic_bytes(w: int = 80, h: int = 80, colour: str = "#3388cc") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(out, "PNG")
    return out.getvalue()


@pytest.fixture(scope="module")
def was() -> dict[str, Any]:
    return json.loads((DATA / "appyard-0.2.1-answers.json").read_text())


def mcp_rpc(client: TestClient, token: str, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    r = client.post(
        "/mcp",
        headers={**auth(token), "Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
    )
    assert r.status_code == 200, r.text
    line = next((x for x in r.text.splitlines() if x.startswith("data:")), "")
    body = json.loads(line[5:] if line else r.text)
    return body["result"]


def mcp_call(client: TestClient, token: str, tool: str, **args: Any) -> dict[str, Any]:
    return mcp_rpc(client, token, "tools/call", {"name": tool, "arguments": args})


class Old:
    """The 0.2.1 store database, opened by this version."""

    def __init__(self, tmp: Path, **settings: Any):
        self.data = tmp / "data"
        self.data.mkdir(parents=True, exist_ok=True)
        self.file = self.data / "appyard.sqlite"
        shutil.copy(DATA / "appyard-0.2.1.db", self.file)
        if (DATA / "icons").exists():
            shutil.copytree(DATA / "icons", self.data / "icons")
        self.settings = Settings(data=self.data, **settings)
        self.app = create_app(self.settings)
        self.db, self.store = self.app.state.db, self.app.state.store
        self.client = TestClient(self.app)
        self.sam_id = self.db.val("SELECT id FROM users WHERE email='sam@example.com'")
        self.kim_id = self.db.val("SELECT id FROM users WHERE email='kim@example.com'")
        self.ben_id = self.db.val("SELECT id FROM users WHERE email='ben@example.com'")
        self.sam_full = self.app.state.auth.issue(self.sam_id, "key", "Test sam full", "full")[0]
        self.sam_read = self.app.state.auth.issue(self.sam_id, "key", "Test sam read", "read")[0]
        self.kim_read = self.app.state.auth.issue(self.kim_id, "key", "Test kim read", "read")[0]
        self.ben_read = self.app.state.auth.issue(self.ben_id, "key", "Test ben read", "read")[0]

    def get(self, path: str, token: str | None = None, status: int = 200) -> Any:
        r = self.client.get(API + path, headers=auth(token or self.sam_full))
        assert r.status_code == status, (path, r.status_code, r.text)
        return r.json()


@pytest.fixture
def back_then(monkeypatch: pytest.MonkeyPatch, was: dict[str, Any]) -> Any:
    """Hold the clock at the moment 0.2.1's answers were recorded (passes even 45+ days later)."""
    saved = float(was["now"])
    real = time.time
    offset = real() - saved
    monkeypatch.setattr(time, "time", lambda: real() - offset)
    monkeypatch.setenv("TZ", "Asia/Kolkata")                    # the old answers say local times
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def old(tmp_path: Path, back_then: None) -> Old:
    o = Old(tmp_path)
    with o.client:
        yield o


def added(before: Any, now: Any, where: str = "") -> set[str]:
    if isinstance(before, dict):
        assert isinstance(now, dict) and set(before) <= set(now), where
        return (set(now) - set(before)).union(*(added(before[k], now[k], f"{where}.{k}") for k in before))
    if isinstance(before, list):
        assert isinstance(now, list) and len(before) == len(now), where
        return set().union(*(added(a, b, f"{where}[{i}]") for i, (a, b) in enumerate(zip(before, now))))
    assert before == now, where
    return set()


# ---------------------------------------------------------------- older clients, older databases

def test_every_old_answer_is_still_there(old: Old, was: dict[str, Any]) -> None:
    for who, tok in (("rest", old.sam_full), ("kim", old.kim_read), ("ben", old.ben_read)):
        for path, before in was[who].items():
            extra = added(before, old.get(path, tok), f"{who}:{path}")
            assert extra <= NEW_FIELDS, (path, extra)
    assert old.get("/activity") == was["rest"]["/activity"]

    for who_key, tok in (("mcp_sam", old.sam_read), ("mcp_kim", old.kim_read)):
        for name, args, before in was[who_key]:
            res = mcp_call(old.client, tok, name, **args)
            assert not res.get("isError"), (name, res)
            assert res["content"][0]["text"] == before, (who_key, name)

    for scope, tok in (("read", old.sam_read), ("full", old.sam_full)):
        before = was["tools"][scope]
        now = {
            t["name"]: set((t.get("inputSchema") or {}).get("properties", {}))
            for t in mcp_rpc(old.client, tok, "tools/list")["tools"]
        }
        assert set(now) - set(before) == {"changes", "list_downloads"}
        for name, args in before.items():
            assert set(args) <= now[name] <= set(args) | {"from", "to", "by"}, (name, now[name])


def test_old_db_migration_and_roundtrip(old: Old, tmp_path: Path) -> None:
    before = sqlite3.connect(f"file:{DATA / 'appyard-0.2.1.db'}?immutable=1", uri=True)
    after = sqlite3.connect(old.file)
    try:
        for _ in range(2):
            for (table,) in before.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall():
                cols = ", ".join(f'"{r[1]}"' for r in before.execute(f"PRAGMA table_info({table})"))
                want = before.execute(f"SELECT {cols} FROM {table}").fetchall()
                if table == "tokens":
                    got = after.execute(
                        f"SELECT {cols} FROM {table} WHERE name NOT IN ('Test sam full','Test sam read','Test kim read','Test ben read')"
                    ).fetchall()
                elif table == "meta":
                    want, got = sorted(want), sorted(after.execute(f"SELECT {cols} FROM {table}").fetchall())
                else:
                    got = after.execute(f"SELECT {cols} FROM {table}").fetchall()
                assert want == got, table
            create_app(old.settings)
        assert after.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert after.execute("SELECT value FROM meta WHERE key='schema'").fetchone() == ("2",)
    finally:
        before.close()
        after.close()

    # Simulate an older 0.2.1 writing to the migrated DB using only 0.2.1 columns, then reopen with new code.
    old.db.close()
    conn = sqlite3.connect(old.file)
    try:
        conn.execute(
            "INSERT INTO activity(id, at, user_id, via, action, target, detail, undo) VALUES(?,?,?,?,?,?,?,?)",
            ("old021act0000001", 1796165000.0, old.sam_id, "web", "listing.edit", ALPHA, "", None),
        )
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

    if OLD_CODE.exists():
        rt = tmp_path / "roundtrip"
        rt.mkdir()
        shutil.copy(old.file, rt / "appyard.sqlite")
        script = (
            "import sys; sys.path.insert(0, %r); "
            "from pathlib import Path; "
            "from appyard.app import create_app; from appyard.config import Settings; "
            "app = create_app(Settings(data=Path(%r))); "
            "u = app.state.db.one(\"SELECT * FROM users WHERE email='sam@example.com'\"); "
            "assert len(app.state.store.apps_for(u)) == 3; "
            "app.state.store.log('listing.edit', 'com.example.alpha', user_id=u['id']); "
            "app.state.db.conn().execute('PRAGMA wal_checkpoint(TRUNCATE)')"
        ) % (str(OLD_CODE), str(rt))
        res = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
        reopened = create_app(Settings(data=rt))
        assert reopened.state.db.val("PRAGMA integrity_check") == "ok"
        sam = reopened.state.db.one("SELECT * FROM users WHERE email='sam@example.com'")
        assert len(reopened.state.store.changes.list(sam, limit=200)["changes"]) == 13

    reopened_main = create_app(old.settings)
    sam = reopened_main.state.db.one("SELECT * FROM users WHERE email='sam@example.com'")
    ch = reopened_main.state.store.changes.list(sam, limit=200)["changes"]
    assert any(c["id"] == "old021act0000001" and c["kind"] == "appyard.app.updated" for c in ch)
    assert reopened_main.state.db.val("PRAGMA integrity_check") == "ok"


def test_changes_reads_old_log_and_visibility(old: Old) -> None:
    sam_rows = old.get("/changes?limit=200", old.sam_read)["changes"]
    kim_rows = old.get("/changes?limit=200", old.kim_read)["changes"]
    ben_rows = old.get("/changes?limit=200", old.ben_read)["changes"]

    assert len(sam_rows) == 11
    assert [r["at"] for r in sam_rows] == sorted((r["at"] for r in sam_rows), reverse=True)

    # Beta is "admins" only: MUST NOT appear in Kim's or Ben's changes!
    assert any(BETA in r["object"] for r in sam_rows)
    assert all(BETA not in r["object"] and r["title"] != "Beta Radio" for r in kim_rows)
    assert all(BETA not in r["object"] and r["title"] != "Beta Radio" for r in ben_rows)

    # Gamma is "chosen" for Kim only: appears for Sam and Kim, NEVER for Ben!
    assert any(GAMMA in r["object"] for r in kim_rows)
    assert all(GAMMA not in r["object"] and r["title"] != "Gamma Calc" for r in ben_rows)

    # Ben sees only Alpha's 6 rows
    assert len(ben_rows) == 6 and all(ALPHA in r["object"] for r in ben_rows)
    assert len(kim_rows) == 8

    # Check old actor honesty & old event mapping
    by_kind = {(r["kind"], r["object"]): r for r in sam_rows}
    assert by_kind[("appyard.version.created", f"version:{ALPHA}:1")]["actor"] == {"type": "me", "name": "Sam", "via": "web"}
    assert by_kind[("appyard.version.created", f"version:{ALPHA}:2")]["actor"] == {"type": "agent", "name": "", "via": "mcp"}
    assert by_kind[("appyard.version.created", f"version:{GAMMA}:1")]["actor"] == {"type": "agent", "name": "", "via": "api"}
    assert by_kind[("appyard.version.hidden", f"version:{ALPHA}:1")]["summary"] == "Stopped offering version 1"
    assert by_kind[("appyard.version.deleted", f"version:{ALPHA}:3")]["can_undo"] is True

    # Switching Alpha to admins-only immediately hides ALL Alpha history from Kim and Ben
    r = old.client.put(f"{API}/apps/{ALPHA}/access", json={"visibility": "admins", "users": []}, headers=auth(old.sam_full))
    assert r.status_code == 200
    assert old.get("/changes?limit=200", old.ben_read)["changes"] == []
    assert all(ALPHA not in c["object"] for c in old.get("/changes?limit=200", old.kim_read)["changes"])

    # Auth checks
    assert old.client.get(API + "/changes").status_code == 401
    assert old.client.get(API + "/changes", headers=auth("ayk_nope")).status_code == 401
    assert old.client.patch(f"{API}/apps/{ALPHA}", json={"summary": "No"}, headers=auth(old.sam_read)).status_code == 403


# ---------------------------------------------------------------- ranges, filters, paging, timezone

def test_ranges_on_apps_versions_downloads_reviews_activity_and_changes(old: Old) -> None:
    # Apps with from/to/by
    def pkgs(q: str = "") -> list[str]:
        return [a["package"] for a in old.get("/apps" + ("?" + q if q else ""), old.sam_read)]

    assert pkgs("from=2026-11-28&to=2026-11-28") == [ALPHA]
    assert pkgs("from=2026-11-29&to=2026-11-29") == [BETA]
    assert pkgs("from=2026-11-30&to=2026-11-30") == [GAMMA]
    # Exact second at `to` included, next second excluded
    assert pkgs("from=2026-11-28T10:00:00Z&to=2026-11-28T10:00:00Z") == [ALPHA]
    assert pkgs("from=2026-11-28T10:00:01Z&to=2026-11-28T10:05:00Z") == []
    # by=updated
    assert pkgs("by=updated&from=2026-12-01&to=2026-12-01") == [ALPHA]
    assert pkgs("by=updated&from=2026-11-30&to=2026-11-30") == [BETA, GAMMA]

    # Versions with from/to/by
    def codes(q: str = "") -> list[int]:
        return [v["code"] for v in old.get(f"/apps/{ALPHA}/versions" + ("?" + q if q else ""), old.sam_read)]

    assert codes("from=2026-11-28&to=2026-11-28") == [1]
    assert codes("from=2026-11-29&to=2026-11-29") == [2]

    # Downloads with from/to + visibility
    assert len(old.get("/downloads?from=2026-11-30&to=2026-11-30", old.sam_read)["downloads"]) == 1
    assert old.get("/downloads?from=2026-12-01", old.sam_read)["downloads"] == []
    assert len(old.get("/downloads", old.kim_read)["downloads"]) == 1
    assert old.get("/downloads", old.ben_read)["downloads"] == []

    # Reviews & Activity with from/to
    assert len(old.get(f"/apps/{ALPHA}/reviews?from=2026-11-30&to=2026-11-30", old.sam_read)["reviews"]) == 1
    assert old.get(f"/apps/{ALPHA}/reviews?to=2026-11-29", old.sam_read)["reviews"] == []
    assert len(old.get("/activity?from=2026-12-01&to=2026-12-01", old.sam_full)) == 3

    # Bad time / bad by / bad cursor
    for path in ("/apps", f"/apps/{ALPHA}/versions", f"/apps/{ALPHA}/reviews", "/downloads", "/activity", "/changes"):
        r = old.get(f"{path}?from=someday", old.sam_full, status=400)
        assert "last 7 days" in r["error"]["message"], path
    assert old.get("/apps?by=stars", old.sam_read, status=400)["error"]["code"] == "invalid"
    assert old.get(f"/apps/{ALPHA}/versions?by=size", old.sam_read, status=400)["error"]["code"] == "invalid"
    assert old.get("/changes?cursor=badcursor", old.sam_read, status=400)["error"]["code"] == "invalid"


def test_filters_paging_and_timezone(old: Old, tmp_path: Path, back_then: None) -> None:
    def ch_ids(q: str) -> list[str]:
        return [c["id"] for c in old.get("/changes?" + q, old.sam_read)["changes"]]

    assert len(ch_ids("kinds=version.created")) == 5
    assert ch_ids("kinds=version.hidden") == ch_ids("kinds=appyard.version.hidden")
    assert len(ch_ids("kinds=version.hidden")) == 1
    assert ch_ids("kinds=ver") == []
    assert len(ch_ids("actor=agent")) == 2
    assert len(ch_ids("actor=me")) == 9
    assert ch_ids("actor=sam") == ch_ids("actor=me")
    assert ch_ids("from=yesterday") == ch_ids("from=2026-12-01&to=2026-12-01")

    seen: list[str] = []
    cursor = ""
    while True:
        page = old.get(f"/changes?limit=4&cursor={cursor}", old.sam_read)
        seen.extend(c["id"] for c in page["changes"])
        cursor = page["next_cursor"] or ""
        if not cursor:
            break
    assert seen == ch_ids("limit=200") and len(seen) == 11

    ist = Old(tmp_path / "ist", tz="Asia/Kolkata")
    with ist.client:
        ist.db.x("UPDATE activity SET at=1796151600 WHERE id=?", (seen[0],))  # Dec 1 19:00 UTC -> Dec 2 00:30 IST
        dec2 = ist.get("/changes?from=2026-12-02&to=2026-12-02", ist.sam_read)["changes"]
        assert [c["id"] for c in dec2] == [seen[0]]
        assert dec2[0]["at"] == "2026-12-02T00:30:00+05:30"
        assert ist.get("/apps", ist.sam_read)[0]["created_at"].endswith("+05:30")


# ---------------------------------------------------------------- new changes, quiet install lines, tombstones

def test_new_changes_quiet_install_visibility_and_undo(client: TestClient) -> None:
    tok = owner(client)
    h = auth(tok)
    inv_k = client.post(f"{API}/invites", json={"email": "kim@example.com"}, headers=h).json()["token"]
    kim = client.post(f"{API}/invites/use", json={"token": inv_k, "password": "kim secret password", "name": "Kim"}).json()["token"]
    inv_b = client.post(f"{API}/invites", json={"email": "ben@example.com"}, headers=h).json()["token"]
    ben = client.post(f"{API}/invites/use", json={"token": inv_b, "password": "ben secret password", "name": "Ben"}).json()["token"]
    client.cookies.clear()

    v1 = upload(client, tok, "alpha-1.apk", notes="Secret release notes body").json()
    assert v1["created_at"] and v1["updated_at"]
    upload(client, tok, "beta-1.apk")
    client.put(f"{API}/apps/{BETA}/access", json={"visibility": "admins", "users": []}, headers=h)

    # Rename & update listing
    client.patch(f"{API}/apps/{ALPHA}", json={"label": "Alpha Pad", "summary": "New summary", "description": "Long private text"}, headers=h)
    # Edit version notes (quiet!) -> updates version.updated
    client.patch(f"{API}/apps/{ALPHA}/versions/1", json={"notes": "Updated notes", "channel": "beta"}, headers=h)
    # Yank & unyank
    client.patch(f"{API}/apps/{ALPHA}/versions/1", json={"yanked": True}, headers=h)
    client.patch(f"{API}/apps/{ALPHA}/versions/1", json={"yanked": False}, headers=h)

    # Kim installs from an Android phone -> quiet line!
    dl_url = client.get(f"{API}/apps/{ALPHA}/versions/1/link", headers=auth(kim)).json()["url"]
    assert client.get(dl_url, headers={"User-Agent": "Dalvik/2.1.0 (Linux; U; Android 14)"}).status_code == 200

    # Delete admins-only Beta (tombstone MUST stay hidden from Kim & Ben!)
    client.delete(f"{API}/apps/{BETA}", headers=h)
    # Delete everyone Alpha, then undo
    client.delete(f"{API}/apps/{ALPHA}", headers=h)
    del_act = next(a for a in client.get(f"{API}/activity", headers=h).json() if a["action"] == "app.delete" and a["target"] == ALPHA)
    client.post(f"{API}/activity/{del_act['id']}/undo", headers=h)

    # Old /activity MUST NOT include quiet lines (version.install, version.edit, app.restore)
    old_actions = [a["action"] for a in client.get(f"{API}/activity", headers=h).json()]
    assert "version.install" not in old_actions
    assert "version.edit" not in old_actions
    assert "app.restore" not in old_actions

    # Admin changes has everything, including quiet phone install line and Beta delete
    admin_ch = client.get(f"{API}/changes?limit=50", headers=h).json()["changes"]
    install_row = next(c for c in admin_ch if c["kind"] == "appyard.install.recorded")
    assert install_row["quiet"] is True
    assert install_row["actor"] == {"type": "me", "name": "Kim", "via": "phone"}
    assert any(c["kind"] == "appyard.app.deleted" and c["object"] == f"app:{BETA}" for c in admin_ch)
    assert any(c["kind"] == "appyard.app.restored" and c["object"] == f"app:{ALPHA}" for c in admin_ch)
    assert any(c["kind"] == "appyard.version.hidden" for c in admin_ch)
    assert any("Renamed, was Alpha Notes" in c["summary"] for c in admin_ch)

    # Kim sees Alpha (including her own install), NEVER deleted admins-only Beta!
    kim_ch = client.get(f"{API}/changes?limit=50", headers=auth(kim)).json()["changes"]
    assert all(BETA not in c["object"] for c in kim_ch)
    assert any(c["kind"] == "appyard.install.recorded" for c in kim_ch)

    # Ben sees Alpha, NEVER Beta AND NEVER Kim's install report!
    ben_ch = client.get(f"{API}/changes?limit=50", headers=auth(ben)).json()["changes"]
    assert all(BETA not in c["object"] for c in ben_ch)
    assert all(c["kind"] != "appyard.install.recorded" for c in ben_ch)

    # No file paths or long body text in changes
    dumped = json.dumps(admin_ch)
    for secret in ("apks/", "incoming/", "trash/", "Long private text", "Secret release notes"):
        assert secret not in dumped, secret


def test_tombstones_stay_30_days_then_vanish(client: TestClient) -> None:
    tok = owner(client)
    h = auth(tok)
    upload(client, tok, "alpha-1.apk")
    upload(client, tok, "alpha-2.apk")
    upload(client, tok, "beta-1.apk")
    client.delete(f"{API}/apps/{ALPHA}/versions/2", headers=h)
    client.delete(f"{API}/apps/{BETA}", headers=h)

    rows0 = client.get(f"{API}/changes?limit=50", headers=h).json()["changes"]
    assert any(c["kind"] == "appyard.version.deleted" for c in rows0)
    assert any(c["kind"] == "appyard.app.deleted" for c in rows0)

    # Day 29: still present
    client.app.state.db.x("UPDATE activity SET at=at-?", (29 * DAY,))
    rows29 = client.get(f"{API}/changes?limit=50", headers=h).json()["changes"]
    assert any(c["kind"] == "appyard.version.deleted" for c in rows29)
    assert any(c["kind"] == "appyard.app.deleted" for c in rows29)

    # Day 31: tombstones disappear from `changes` while publish rows stay
    client.app.state.db.x("UPDATE activity SET at=at-?", (2 * DAY,))
    rows31 = client.get(f"{API}/changes?limit=50", headers=h).json()["changes"]
    kinds31 = {c["kind"] for c in rows31}
    assert "appyard.version.deleted" not in kinds31
    assert "appyard.app.deleted" not in kinds31
    assert "appyard.version.created" in kinds31

    # purge_trash removes trash APKs, clears undo, records quiet purged lines, and prunes expired purged rows
    assert client.app.state.store.purge_trash() == 2
    assert list(client.app.state.store.trash_dir.iterdir()) == []
    assert any(c["kind"] == "appyard.app.purged" and c["actor"]["type"] == "app"
               for c in client.get(f"{API}/changes?limit=50", headers=h).json()["changes"])
    client.app.state.db.x("UPDATE activity SET at=at-? WHERE kind LIKE '%.purged'", (31 * DAY,))
    client.app.state.store.purge_trash()
    assert client.app.state.db.val("SELECT COUNT(*) FROM activity WHERE kind LIKE '%.purged'") == 0


# ---------------------------------------------------------------- MCP

def test_mcp_from_downloads_changes_and_visibility(client: TestClient) -> None:
    tok = owner(client)
    h = auth(tok)
    k_full = client.post(f"{API}/keys", json={"name": "CI bot", "scope": "full"}, headers=h).json()["token"]
    k_read = client.post(f"{API}/keys", json={"name": "Read bot", "scope": "read"}, headers=h).json()["token"]
    m_tok = member(client, tok)
    m_key = client.post(f"{API}/keys", json={"name": "Member key", "scope": "read"}, headers=auth(m_tok)).json()["token"]
    client.cookies.clear()

    init = mcp_rpc(client, k_read, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"},
    })
    assert "call `changes` with a time range such as `yesterday` or `last 7 days`." in init["instructions"]

    tools = {t["name"]: t for t in mcp_rpc(client, k_read, "tools/list")["tools"]}
    assert not any("from_" in (t["inputSchema"].get("properties") or {}) for t in tools.values())
    for name in ("list_apps", "list_versions", "list_downloads", "changes"):
        assert {"from", "to"} <= set(tools[name]["inputSchema"]["properties"])
    assert "`changes`" in tools["recent_activity"]["description"]

    # Publish via MCP -> records CI bot name
    st = mcp_call(client, k_full, "start_upload", filename="alpha-1.apk", size=(FIXTURES / "alpha-1.apk").stat().st_size)["content"][0]["text"]
    up_url = re.search(r"https?://\S+/up/\S+?(?=['\s]|$)", st).group(0)
    up_id = re.search(r"upload_id: `?([0-9a-f]+)", st).group(1)
    assert client.put(re.sub(r"^https?://[^/]+", "", up_url), content=(FIXTURES / "alpha-1.apk").read_bytes()).status_code == 200
    assert not mcp_call(client, k_full, "finish_upload", upload_id=up_id, release_notes="v1")["isError"]

    # Publish admins-only Beta
    upload(client, tok, "beta-1.apk")
    client.put(f"{API}/apps/{BETA}/access", json={"visibility": "admins", "users": []}, headers=h)

    assert ALPHA in mcp_call(client, k_read, "list_apps", **{"from": "today"})["content"][0]["text"]
    assert mcp_call(client, k_read, "list_apps", **{"from": "yesterday"})["content"][0]["text"] == "The store is empty."
    assert "1.0" in mcp_call(client, k_read, "list_versions", package=ALPHA, **{"from": "today"})["content"][0]["text"]
    assert mcp_call(client, k_read, "list_versions", package=ALPHA, **{"from": "yesterday"})["content"][0]["text"] == "No versions."

    # Member calling MCP changes sees Alpha, NEVER admins-only Beta
    m_ch = json.loads(mcp_call(client, m_key, "changes", **{"from": "today"})["content"][0]["text"])
    assert len(m_ch["changes"]) == 1 and m_ch["changes"][0]["actor"] == {"type": "agent", "name": "CI bot", "via": "mcp"}
    assert all(BETA not in c["object"] for c in m_ch["changes"])

    bad = mcp_call(client, k_read, "changes", **{"from": "whenever"})
    assert bad["isError"] and "last 7 days" in bad["content"][0]["text"]


# ---------------------------------------------------------------- alerts & transactions

class FakePingdesk:
    def __init__(self) -> None:
        self.got: list[dict[str, Any]] = []
        got = self.got

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def do_POST(self) -> None:
                alerts = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["alerts"]
                got.extend(alerts)
                body = json.dumps({
                    "accepted": [{"key": a["key"], "id": 1, "folded": False} for a in alerts],
                    "rejected": [],
                }).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def test_alerts_all_info_and_one_per_action(client: TestClient) -> None:
    desk = FakePingdesk()
    try:
        tok = owner(client)
        h = auth(tok)
        m_tok = member(client, tok)
        client.cookies.clear()

        notifier = Notifier("appyard", client.app.state.db.path, desk.url, "pdk_test")
        client.app.state.notifier = notifier
        client.app.state.store.notifier = notifier

        # 1. Publish alpha-1 -> info alert
        upload(client, tok, "alpha-1.apk", notes="Build 1")
        # 2. Publish with force_signer=True (logs signer.reset + version.publish) -> ONE alert
        upload(client, tok, "alpha-3-keyB.apk", force_signer="true")
        # 3. Edit version notes + yank in one PATCH -> ONE alert
        client.patch(f"{API}/apps/{ALPHA}/versions/3", json={"notes": "Pulled", "yanked": True}, headers=h)
        # 4. Update listing + visibility together via MCP -> ONE alert
        k_full = client.post(f"{API}/keys", json={"name": "Bot", "scope": "full"}, headers=h).json()["token"]
        mcp_call(client, k_full, "update_listing", package=ALPHA, summary="Updated", visibility="everyone")
        # 5. Phone install & member review -> quiet, ZERO alerts
        dl = client.get(f"{API}/apps/{ALPHA}/versions/1/link", headers=auth(m_tok)).json()["url"]
        assert client.get(dl, headers={"User-Agent": "Dalvik/2.1.0 (Linux; Android 14)"}).status_code == 200
        client.put(f"{API}/apps/{ALPHA}/review", json={"stars": 5, "text": "Nice"}, headers=auth(m_tok))
        # 6. Delete app -> ONE alert with fetch=None
        client.delete(f"{API}/apps/{ALPHA}", headers=h)

        assert notifier.flush_once()["sent"] == 5
    finally:
        desk.server.shutdown()

    assert [(a["kind"], a["needs"]) for a in desk.got] == [
        ("appyard.version.created", "info"),
        ("appyard.version.created", "info"),
        ("appyard.version.hidden", "info"),
        ("appyard.app.updated", "info"),
        ("appyard.app.deleted", "info"),
    ]
    assert desk.got[0]["fetch"] == {"tool": "list_versions", "arguments": {"package": ALPHA}}
    assert desk.got[3]["fetch"] == {"tool": "get_app", "arguments": {"package": ALPHA}}
    assert desk.got[4]["fetch"] is None


def test_no_alert_without_settings_and_atomic_transaction(client: TestClient) -> None:
    tok = owner(client)
    h = auth(tok)
    db, store = client.app.state.db, client.app.state.store

    # Alerts off -> nothing written
    upload(client, tok, "alpha-1.apk")
    upload(client, tok, "alpha-2.apk")
    assert db.val("SELECT COUNT(*) FROM notify_outbox") == 0

    notifier = Notifier("appyard", db.path, "http://127.0.0.1:9", "pdk_test")
    woken: list[int] = []
    notifier.wake = lambda: woken.append(1)  # type: ignore[method-assign]
    client.app.state.notifier = notifier
    store.notifier = notifier

    uid = db.val("SELECT id FROM users")
    me = Actor("me", "Owner", "web")
    act_before = db.val("SELECT COUNT(*) FROM activity")
    apk2 = store.apk_path(ALPHA, 2)

    db.x("CREATE TRIGGER broken_outbox BEFORE INSERT ON notify_outbox BEGIN SELECT RAISE(ABORT, 'disk full'); END")

    # Failed publish rolls back DB AND doesn't leave APK behind
    src = store.incoming / "beta-1.apk"
    shutil.copy(FIXTURES / "beta-1.apk", src)
    with pytest.raises(sqlite3.Error):
        store.ingest(src, user_id=uid, via=me)
    assert db.one("SELECT 1 FROM apps WHERE package=?", (BETA,)) is None

    with pytest.raises(sqlite3.Error):
        store.update_listing(ALPHA, user_id=uid, actor=me, summary="Lost")
    with pytest.raises(sqlite3.Error):
        store.set_access(ALPHA, "admins", [], user_id=uid, actor=me)
    with pytest.raises(sqlite3.Error):
        store.yank(ALPHA, 2, True, user_id=uid, via=me)
    with pytest.raises(sqlite3.Error):
        store.delete_version(ALPHA, 2, user_id=uid, via=me)
    with pytest.raises(sqlite3.Error):
        store.delete_app(ALPHA, user_id=uid, via=me)

    assert db.val("SELECT summary FROM apps WHERE package=?", (ALPHA,)) == ""
    assert db.val("SELECT visibility FROM apps WHERE package=?", (ALPHA,)) == "everyone"
    assert db.val("SELECT state FROM versions WHERE package=? AND code=2", (ALPHA,)) == "live"
    assert db.val("SELECT COUNT(*) FROM activity") == act_before
    assert apk2.exists()
    assert list(store.trash_dir.iterdir()) == []
    assert woken == []

    # Drop trigger, abort outer tx after delete_version -> DB.after must delay BOTH unlink and wake
    db.x("DROP TRIGGER broken_outbox")
    with pytest.raises(RuntimeError):
        with db.tx():
            store.delete_version(ALPHA, 2, user_id=uid, via=me)
            raise RuntimeError("abort after delete")
    assert apk2.exists()
    assert db.one("SELECT 1 FROM versions WHERE package=? AND code=2", (ALPHA,)) is not None
    assert woken == []
