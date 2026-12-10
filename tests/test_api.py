from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient

from apkyard.app import create_app
from apkyard.config import Settings

from .conftest import FIXTURES
from .helpers import OWNER, auth, owner

ALPHA = "com.example.alpha"


def upload(client, token, name, **fields):
    with open(FIXTURES / name, "rb") as f:
        return client.post("/api/v1/upload", files={"file": (name, f, "application/vnd.android.package-archive")},
                           data=fields, headers=auth(token))


def member(client, owner_token):
    inv = client.post("/api/v1/invites", json={"email": "m@example.com"}, headers=auth(owner_token)).json()["token"]
    return client.post("/api/v1/invites/use", json={"token": inv, "password": "member password"}).json()["token"]


def test_upload_publishes(client):
    tok = owner(client)
    r = upload(client, tok, "alpha-1.apk", notes="First build")
    assert r.status_code == 201, r.text
    assert (r.json()["package"], r.json()["code"], r.json()["notes"]) == (ALPHA, 1, "First build")
    apps = client.get("/api/v1/apps", headers=auth(tok)).json()
    assert [a["package"] for a in apps] == [ALPHA]
    icon = client.get(f"/api/v1/icons/{apps[0]['icon_sha']}.png")
    assert icon.status_code == 200 and icon.headers["content-type"] == "image/png"


def test_member_cannot_upload(client):
    tok = owner(client)
    assert upload(client, member(client, tok), "alpha-1.apk").status_code == 403


def test_unauthenticated_cannot_list_or_upload(client):
    owner(client)
    client.cookies.clear()
    assert client.get("/api/v1/apps").status_code == 401
    assert upload(client, "nope", "alpha-1.apk").status_code == 401


def test_conflict_names_the_problem(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    r = upload(client, tok, "alpha-3-keyB.apk")
    assert r.status_code == 409
    assert "signed" in r.json()["error"]["message"]


def test_oversized_upload_lists_nothing(tmp_path):
    with TestClient(create_app(Settings(data=tmp_path / "d", max_apk_mb=0))) as client:
        tok = owner(client)
        r = upload(client, tok, "alpha-1.apk")
        assert r.status_code == 413
        assert client.get("/api/v1/apps", headers=auth(tok)).json() == []


def test_signed_link_downloads_the_exact_file_until_the_password_changes(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    link = client.get(f"/api/v1/apps/{ALPHA}/versions/1/link", headers=auth(tok)).json()
    client.cookies.clear()
    r = client.get(link["url"])
    assert r.status_code == 200
    assert hashlib.sha256(r.content).hexdigest() == hashlib.sha256((FIXTURES / "alpha-1.apk").read_bytes()).hexdigest()
    assert r.headers["content-type"] == "application/vnd.android.package-archive"
    assert int(r.headers["content-length"]) == len(r.content)
    client.post("/api/v1/me/password", json={"current": OWNER[1], "new": "a brand new password"}, headers=auth(tok))
    assert client.get(link["url"]).status_code in (401, 404, 410)


def test_member_cannot_reach_a_hidden_app(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    upload(client, tok, "alpha-2.apk")
    m = member(client, tok)
    r = client.put(f"/api/v1/apps/{ALPHA}/access", json={"visibility": "admins", "users": []}, headers=auth(tok))
    assert r.status_code == 200
    for path in (f"/api/v1/apps/{ALPHA}", f"/api/v1/apps/{ALPHA}/versions", f"/api/v1/apps/{ALPHA}/versions/2/link"):
        assert client.get(path, headers=auth(m)).status_code == 404, path
    assert client.get(f"/api/v1/updates?installed={ALPHA}:1", headers=auth(m)).json() == []


def test_updates_lists_newer_versions(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    upload(client, tok, "alpha-2.apk")
    ups = client.get(f"/api/v1/updates?installed={ALPHA}:1,com.other:5", headers=auth(tok)).json()
    assert [(u["package"], u["version"]["code"]) for u in ups] == [(ALPHA, 2)]
    assert client.get(f"/api/v1/updates?installed={ALPHA}:2", headers=auth(tok)).json() == []


def test_edit_notes_yank_delete_and_undo(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    upload(client, tok, "alpha-2.apk")
    r = client.patch(f"/api/v1/apps/{ALPHA}/versions/2", json={"notes": "Fixes", "yanked": True}, headers=auth(tok))
    assert r.status_code == 200 and r.json()["state"] == "yanked" and r.json()["notes"] == "Fixes"
    client.delete(f"/api/v1/apps/{ALPHA}/versions/2", headers=auth(tok))
    acts = client.get("/api/v1/activity", headers=auth(tok)).json()
    entry = next(a for a in acts if a["action"] == "version.delete")
    assert entry["can_undo"]
    assert client.post(f"/api/v1/activity/{entry['id']}/undo", headers=auth(tok)).status_code == 200
    codes = [v["code"] for v in client.get(f"/api/v1/apps/{ALPHA}/versions", headers=auth(tok)).json()]
    assert codes == [2, 1]


def test_listing_icon_and_storage(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    r = client.patch(f"/api/v1/apps/{ALPHA}", json={"summary": "Notes"}, headers=auth(tok))
    assert r.json()["summary"] == "Notes"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#123456"/></svg>'
    r = client.put(f"/api/v1/apps/{ALPHA}/icon", files={"file": ("i.svg", svg, "image/svg+xml")}, headers=auth(tok))
    assert r.status_code == 200
    assert client.get("/api/v1/storage", headers=auth(tok)).json()["apks"] > 0


def test_api_key_can_publish(client):
    tok = owner(client)
    key = client.post("/api/v1/keys", json={"name": "agent"}, headers=auth(tok)).json()["token"]
    client.cookies.clear()
    r = upload(client, key, "alpha-1.apk")
    assert r.status_code == 201
