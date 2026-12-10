from __future__ import annotations

import re

import pytest

from .conftest import FIXTURES
from .helpers import auth, owner

ALPHA = "com.example.alpha"


def send(client, tok, name):
    up = client.post("/api/v1/uploads", json={"filename": name}, headers=auth(tok)).json()
    assert client.put(re.sub(r"^https?://[^/]+", "", up["url"]), content=(FIXTURES / name).read_bytes()).status_code == 200
    return up["id"]


def look(client, tok, name):
    r = client.get(f"/api/v1/uploads/{send(client, tok, name)}/inspect", headers=auth(tok))
    assert r.status_code == 200, r.text
    return r.json()


def publish(client, tok, name):
    return client.post(f"/api/v1/uploads/{send(client, tok, name)}/finish", json={}, headers=auth(tok))


def test_inspect_says_what_publishing_would_do(client):
    tok = owner(client)
    new = look(client, tok, "alpha-1.apk")
    assert (new["status"], new["package"], new["label"], new["code"], new["name"]) == ("new", ALPHA, "Alpha Notes", 1, "1.0")
    assert new["icon"].startswith("data:image/png;base64,")
    publish(client, tok, "alpha-2.apk")
    assert look(client, tok, "alpha-3.apk")["status"] == "update"
    assert look(client, tok, "alpha-1.apk")["status"] == "older"
    assert look(client, tok, "alpha-2.apk")["status"] == "same"
    assert look(client, tok, "alpha-2-other.apk")["status"] == "conflict"
    other = look(client, tok, "alpha-3-keyB.apk")
    assert other["status"] == "other-signer" and "signed" in other["message"]


def test_inspecting_does_not_publish(client):
    tok = owner(client)
    look(client, tok, "alpha-1.apk")
    assert client.get("/api/v1/apps", headers=auth(tok)).json() == []


def test_inspecting_something_that_is_not_an_apk(client):
    tok = owner(client)
    up = client.post("/api/v1/uploads", json={"filename": "x.apk"}, headers=auth(tok)).json()
    client.put(re.sub(r"^https?://[^/]+", "", up["url"]), content=b"hello")
    r = client.get(f"/api/v1/uploads/{up['id']}/inspect", headers=auth(tok))
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_apk"


def test_qr_code_is_an_svg(client):
    tok = owner(client)
    publish(client, tok, "alpha-1.apk")
    r = client.get(f"/api/v1/apps/{ALPHA}/versions/1/qr.svg", headers=auth(tok))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml") and "<svg" in r.text


@pytest.mark.parametrize("path", ["/app/", "/app/app.js", "/app/style.css", "/app/icon.svg"])
def test_web_app_is_served(client, path):
    assert client.get(path).status_code == 200


def test_app_without_slash_redirects(client):
    r = client.get("/app", follow_redirects=False)
    assert r.status_code in (301, 302, 307, 308) and r.headers["location"].endswith("/app/")


def test_security_headers(client):
    r = client.get("/app/")
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
