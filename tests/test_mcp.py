from __future__ import annotations

import re

import anyio
import httpx
import pytest
from httpx import ASGITransport
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from apkyard.app import create_app
from apkyard.db import Invalid
from apkyard.uploads import check_public_https

from .conftest import FIXTURES
from .helpers import auth, owner

ALPHA = "com.example.alpha"


def _key(client, tok, scope="full"):
    return client.post("/api/v1/keys", json={"name": "agent", "scope": scope}, headers=auth(tok)).json()["token"]


def _put(client, url, name):
    path = re.sub(r"^https?://[^/]+", "", url)
    return client.put(path, content=(FIXTURES / name).read_bytes())


# ---------------------------------------------------------------- one-time upload links

def test_upload_link_flow(client):
    tok = owner(client)
    up = client.post("/api/v1/uploads", json={"filename": "alpha.apk", "size": 12774}, headers=auth(tok)).json()
    assert "/up/" in up["url"] and up["curl"].startswith("curl -fT ")
    client.cookies.clear()
    assert _put(client, up["url"], "alpha-1.apk").status_code == 200
    r = client.post(f"/api/v1/uploads/{up['id']}/finish", json={"notes": "Hi"}, headers=auth(tok))
    assert r.status_code == 201, r.text
    assert (r.json()["package"], r.json()["notes"], r.json()["existing"]) == (ALPHA, "Hi", False)
    again = client.post(f"/api/v1/uploads/{up['id']}/finish", json={}, headers=auth(tok))
    assert again.status_code in (200, 201) and again.json()["existing"] is True and again.json()["code"] == 1


def test_upload_link_works_once_and_expires(client):
    tok = owner(client)
    up = client.post("/api/v1/uploads", json={"filename": "a.apk"}, headers=auth(tok)).json()
    assert _put(client, up["url"], "alpha-1.apk").status_code == 200
    assert _put(client, up["url"], "alpha-2.apk").status_code == 410
    late = client.post("/api/v1/uploads", json={"filename": "b.apk"}, headers=auth(tok)).json()
    client.app.state.db.x("UPDATE uploads SET expires=1 WHERE id=?", (late["id"],))
    assert _put(client, late["url"], "alpha-1.apk").status_code == 410
    forged = re.sub(r"/up/([^/]+)/.*", r"/up/\1/wrong", late["url"])
    assert _put(client, forged, "alpha-1.apk").status_code in (404, 410)


def test_finishing_before_the_file_arrives_says_so(client):
    tok = owner(client)
    up = client.post("/api/v1/uploads", json={"filename": "a.apk"}, headers=auth(tok)).json()
    r = client.post(f"/api/v1/uploads/{up['id']}/finish", json={}, headers=auth(tok))
    assert r.status_code == 400 and "arrive" in r.json()["error"]["message"]


# ---------------------------------------------------------------- publish from a URL

@pytest.mark.parametrize("url", ["http://example.com/a.apk", "ftp://example.com/a", "https://127.0.0.1/a.apk",
                                 "https://10.0.0.5/a.apk", "https://100.64.0.1/a.apk", "https://localhost/a.apk"])
def test_only_public_https_addresses_are_fetched(url):
    with pytest.raises(Invalid):
        check_public_https(url)


# ---------------------------------------------------------------- MCP

def _mcp(settings, seed, fn):
    """Runs fn(session, http) against a live in-process app; seed(app) returns a token."""
    async def go():
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
                token = await seed(http)
                async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                             headers={"Authorization": f"Bearer {token}"}) as authed:
                    async with streamable_http_client("http://testserver/mcp", http_client=authed) as (r, w, _):
                        async with ClientSession(r, w) as s:
                            await fn(s, http)
    anyio.run(go)


async def _owner_key(http, scope="full"):
    r = await http.post("/api/v1/auth/register", json={"email": "owner@example.com", "password": "correct horse battery"})
    tok = r.json()["token"]
    k = await http.post("/api/v1/keys", json={"name": "agent", "scope": scope}, headers=auth(tok))
    return k.json()["token"]


def _text(res):
    return "\n".join(getattr(c, "text", "") for c in res.content)


def test_mcp_needs_a_key(client):
    owner(client)
    client.cookies.clear()
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).status_code == 401


def test_mcp_publish_round_trip(settings):
    async def run(s, http):
        init = await s.initialize()
        assert init.serverInfo.name == "Apkyard"
        assert "start_upload" in (init.instructions or "")
        tools = {t.name for t in (await s.list_tools()).tools}
        assert {"list_apps", "get_app", "list_versions", "start_upload", "finish_upload", "publish_from_url",
                "update_listing", "set_icon", "set_release_notes", "yank_version", "delete_version",
                "recent_activity"} <= tools
        st = await s.call_tool("start_upload", {"filename": "alpha.apk", "size": 12774})
        assert not st.isError, _text(st)
        url = re.search(r"https?://\S+/up/\S+?(?=['\s]|$)", _text(st)).group(0)
        uid = re.search(r"upload_id: `?([0-9a-f]+)", _text(st)).group(1)
        r = await http.put(re.sub(r"^https?://[^/]+", "", url), content=(FIXTURES / "alpha-1.apk").read_bytes())
        assert r.status_code == 200
        done = await s.call_tool("finish_upload", {"upload_id": uid, "release_notes": "From an agent"})
        assert not done.isError and "com.example.alpha" in _text(done), _text(done)
        again = await s.call_tool("finish_upload", {"upload_id": uid})
        assert not again.isError and "already" in _text(again)
        assert "Alpha Notes" in _text(await s.call_tool("list_apps", {}))
        await s.call_tool("update_listing", {"package": ALPHA, "summary": "My notes"})
        assert "My notes" in _text(await s.call_tool("get_app", {"package": ALPHA}))
        y = await s.call_tool("yank_version", {"package": ALPHA, "code": 1})
        assert not y.isError
        assert "yanked" in _text(await s.call_tool("list_versions", {"package": ALPHA}))
        assert "publish" in _text(await s.call_tool("recent_activity", {}))
        missing = await s.call_tool("get_app", {"package": "com.nope.app"})
        assert missing.isError

    _mcp(settings, _owner_key, run)


def test_mcp_read_only_key_cannot_publish(settings):
    async def run(s, http):
        await s.initialize()
        assert not (await s.call_tool("list_apps", {})).isError
        r = await s.call_tool("start_upload", {"filename": "a.apk", "size": 1})
        assert r.isError and "read" in _text(r)

    _mcp(settings, lambda http: _owner_key(http, "read"), run)
