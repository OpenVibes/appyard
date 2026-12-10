"""What the final review found, pinned."""
from __future__ import annotations

import io
import re
import subprocess
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest

from apkyard import uploads
from apkyard.apk import BadApk, inspect_apk
from apkyard.db import Conflict, Invalid

from .conftest import FIXTURES
from .helpers import auth, owner
from .test_store import ALPHA, KEYS, people, put, store  # noqa: F401  (fixtures)


# ---------------------------------------------------------------- 1. undo restores exactly what was there

def test_undo_after_deleting_the_whole_app(store, people):
    owner_, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    store.update_listing(ALPHA, summary="Mine")
    store.delete_app(ALPHA)
    assert store.apps_for(owner_) == []
    entry = next(a for a in store.activity() if a["can_undo"])
    store.undo(entry["id"])
    app = store.app_for(owner_, ALPHA)
    assert app["summary"] == "Mine" and app["latest"]["code"] == 2
    assert [v["code"] for v in store.versions(owner_, ALPHA)] == [2, 1]
    for code in (1, 2):
        assert store.apk_path(ALPHA, code).exists()


def test_undo_refuses_when_that_version_code_was_published_again(store, people):
    owner_, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    first = store.delete_version(ALPHA, 2)
    put(store, "alpha-2-other.apk")
    with pytest.raises(Conflict):
        store.undo(first)
    second = store.delete_version(ALPHA, 2)
    store.undo(first)
    v = next(v for v in store.versions(owner_, ALPHA) if v["code"] == 2)
    assert inspect_apk(store.apk_path(ALPHA, 2)).sha256 == v["sha256"]
    with pytest.raises(Conflict):
        store.undo(second)


def test_undo_keeps_a_pulled_version_pulled(store, people):
    owner_, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    store.yank(ALPHA, 2, True)
    store.undo(store.delete_version(ALPHA, 2))
    assert store.app_for(owner_, ALPHA)["latest"]["code"] == 1
    assert store.versions(owner_, ALPHA)[0]["state"] == "yanked"


# ---------------------------------------------------------------- 2. overlapping publishes

def test_four_identical_publishes_at_once_all_succeed(store, people):
    paths = []
    for i in range(4):
        p = store.incoming / f"c{i}.apk"
        p.write_bytes((FIXTURES / "alpha-1.apk").read_bytes())
        paths.append(p)
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(lambda p: store.ingest(p, user_id=None, via="test"), paths))
    assert [v["code"] for v in got] == [1] * 4
    assert sum(not v["existing"] for v in got) == 1


def _received(store):
    up = uploads.start(store, {"id": "u1"}, "a.apk", None, "http://x")
    uploads._path(store, up["id"]).write_bytes((FIXTURES / "alpha-1.apk").read_bytes())
    store.db.x("UPDATE uploads SET state='received' WHERE id=?", (up["id"],))
    return up["id"]


def test_a_retry_during_a_publish_does_not_spoil_it(store, people):
    uid, me = _received(store), {"id": "u1", "role": "owner"}
    started, go = threading.Event(), threading.Event()
    real = store.ingest

    def slow(*a, **kw):
        started.set()
        go.wait(5)
        return real(*a, **kw)

    store.ingest = slow
    with ThreadPoolExecutor(1) as ex:
        first = ex.submit(uploads.finish, store, me, uid, via="mcp")
        started.wait(5)
        with pytest.raises(Conflict):
            uploads.finish(store, me, uid, via="mcp")
        with pytest.raises((Conflict, Invalid)):
            uploads.finish(store, me, uid, via="mcp", channel="nonsense")
        go.set()
        assert first.result()["existing"] is False
    store.ingest = real
    assert uploads.finish(store, me, uid, via="mcp")["existing"] is True


def test_a_bad_channel_does_not_cost_the_upload(store, people):
    uid, me = _received(store), {"id": "u1", "role": "owner"}
    with pytest.raises(Invalid):
        uploads.finish(store, me, uid, via="mcp", channel="nonsense")
    assert uploads.finish(store, me, uid, via="mcp")["code"] == 1


# ---------------------------------------------------------------- 6. a mistaken force-signer publish can be taken back

def test_deleting_a_wrongly_signed_version_restores_the_right_key(store, people):
    owner_, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-3-keyB.apk", force_signer=True)
    store.delete_version(ALPHA, 3)
    assert store.app_for(owner_, ALPHA)["signer"] == KEYS["A"]
    assert put(store, "alpha-2.apk")["code"] == 2


def test_wrong_key_is_named_even_when_the_version_code_is_taken(store, people):
    put(store, "alpha-3.apk")
    with pytest.raises(Conflict) as e:
        put(store, "alpha-3-keyB.apk")
    assert "signed" in str(e.value)


# ---------------------------------------------------------------- 7. and 8. nothing is read from strangers, or for other sites

def _multipart(client, headers, size=3_000_000, path="/api/v1/upload"):
    return client.post(path, files={"file": ("a.apk", io.BytesIO(b"x" * size))}, headers=headers)


def test_uploads_from_strangers_are_refused_before_the_body_is_read(client):
    owner(client)
    client.cookies.clear()
    read = []
    import starlette.formparsers as fp
    orig = fp.MultiPartParser.parse

    async def spy(self):
        read.append(1)
        return await orig(self)

    fp.MultiPartParser.parse = spy
    try:
        assert _multipart(client, {}).status_code == 401
        assert _multipart(client, auth("ayk_nope")).status_code == 401
        assert _multipart(client, {}, path=f"/api/v1/apps/{ALPHA}/shots").status_code == 401
    finally:
        fp.MultiPartParser.parse = orig
    assert read == []


def test_big_json_is_refused(client):
    tok = owner(client)
    r = client.post("/api/v1/keys", content=b'{"name":"' + b"x" * 2_000_000 + b'"}', headers={**auth(tok), "Content-Type": "application/json"})
    assert r.status_code == 413


def test_another_site_cannot_write_with_the_cookie(client):
    owner(client)  # leaves the session cookie in the client
    evil = {"Origin": "http://testserver:9999"}
    with open(FIXTURES / "alpha-1.apk", "rb") as f:
        r = client.post("/api/v1/upload", files={"file": ("a.apk", f)}, headers=evil)
    assert r.status_code == 403
    assert client.get("/api/v1/apps").json() == []
    with open(FIXTURES / "alpha-1.apk", "rb") as f:
        assert client.post("/api/v1/upload", files={"file": ("a.apk", f)}, headers={"Origin": "http://testserver"}).status_code == 201


def test_an_api_key_works_from_anywhere(client):
    tok = owner(client)
    key = client.post("/api/v1/keys", json={"name": "k"}, headers=auth(tok)).json()["token"]
    client.cookies.clear()
    assert client.post("/api/v1/keys", json={"name": "k2"}, headers={**auth(key), "Origin": "http://elsewhere"}).status_code == 201


# ---------------------------------------------------------------- 10. damaged and crafted files

def test_a_corrupted_apk_is_reported_as_damaged(tmp_path):
    data = bytearray((FIXTURES / "alpha-1.apk").read_bytes())
    with zipfile.ZipFile(FIXTURES / "alpha-1.apk") as z:
        info = next(i for i in z.infolist() if i.compress_type == zipfile.ZIP_DEFLATED)
        start = info.header_offset + 30 + len(info.filename) + len(info.extra) + 8
    data[start:start + 24] = b"\xff" * 24
    p = tmp_path / "hurt.apk"
    p.write_bytes(data)
    with pytest.raises(BadApk):
        inspect_apk(p)


def test_a_zip_bomb_manifest_is_refused(tmp_path):
    p = tmp_path / "bomb.apk"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("AndroidManifest.xml", b"\0" * 60_000_000)
    with pytest.raises(BadApk):
        inspect_apk(p)


def test_a_bad_apk_sent_to_the_upload_page_is_not_left_behind(client):
    tok = owner(client)
    up = client.post("/api/v1/uploads", json={"filename": "x.apk"}, headers=auth(tok)).json()
    client.put(re.sub(r"^https?://[^/]+", "", up["url"]), content=b"not an apk")
    assert client.get(f"/api/v1/uploads/{up['id']}/inspect", headers=auth(tok)).status_code == 400
    assert list(client.app.state.store.incoming.iterdir()) == []


# ---------------------------------------------------------------- 13. the curl command points at the right file

@pytest.mark.parametrize("name", ["~/b/My App (1)-1.0+3.apk", "/tmp/it's here.apk", "plain.apk"])
def test_curl_command_survives_the_shell(store, name):
    cmd = uploads.start(store, {"id": "u"}, name, None, "http://x")["curl"]
    shown = subprocess.run(["bash", "-c", cmd.replace("curl -fT", "HOME=/home/me; printf '%s\\n'", 1)],
                           capture_output=True, text=True).stdout.splitlines()
    assert shown[0] == name.replace("~", "/home/me", 1)
