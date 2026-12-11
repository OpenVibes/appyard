"""Listings: banners, screenshots, categories, ratings, download counts and upgrading an older database."""

from __future__ import annotations

import io
import sqlite3

from PIL import Image

from appyard.db import DB

from .helpers import auth, owner
from .test_api import ALPHA, member, upload


def picture(w: int, h: int, colour: str = "#E5398A", fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(out, fmt)
    return out.getvalue()


def test_banner_is_cropped_served_and_removed(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    url = f"/api/v1/apps/{ALPHA}/banner"
    r = client.put(url, files={"file": ("b.png", picture(1000, 1000), "image/png")}, headers=auth(tok))
    assert r.status_code == 200, r.text
    sha = client.get(f"/api/v1/apps/{ALPHA}", headers=auth(tok)).json()["banner_sha"]
    assert sha == r.json()["banner_sha"]
    got = client.get(f"/api/v1/banners/{sha}.jpg")
    assert got.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(got.content)).size == (1536, 750)
    assert client.put(url, files={"file": ("b.png", b"nope", "image/png")}, headers=auth(tok)).status_code == 400
    assert client.delete(url, headers=auth(tok)).status_code == 200
    assert client.get(f"/api/v1/apps/{ALPHA}", headers=auth(tok)).json()["banner_sha"] is None


def test_banner_svg_cant_load_files(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 1"><image href="file:///etc/passwd"/></svg>'
    r = client.put(f"/api/v1/apps/{ALPHA}/banner", files={"file": ("b.svg", svg, "image/svg+xml")}, headers=auth(tok))
    assert r.status_code == 400


def test_members_cant_change_a_listing_but_can_rate(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    m = member(client, tok)
    client.cookies.clear()
    assert client.put(f"/api/v1/apps/{ALPHA}/banner", files={"file": ("b.png", picture(8, 4))}, headers=auth(m)).status_code == 403
    assert client.patch(f"/api/v1/apps/{ALPHA}", json={"featured": True}, headers=auth(m)).status_code == 403
    r = client.put(f"/api/v1/apps/{ALPHA}/review", json={"stars": 4, "text": " Handy "}, headers=auth(m))
    assert r.status_code == 200 and r.json()["mine"]["text"] == "Handy"
    client.put(f"/api/v1/apps/{ALPHA}/review", json={"stars": 5}, headers=auth(tok))
    client.put(f"/api/v1/apps/{ALPHA}/review", json={"stars": 1}, headers=auth(tok))  # a second one replaces the first
    body = client.get(f"/api/v1/apps/{ALPHA}/reviews", headers=auth(m)).json()
    assert (body["avg"], body["count"], body["bars"]["4"], body["bars"]["1"]) == (2.5, 2, 1, 1)
    assert "email" not in body["reviews"][0] and "user_id" not in body["reviews"][0]
    assert client.put(f"/api/v1/apps/{ALPHA}/review", json={"stars": 9}, headers=auth(m)).status_code == 400
    assert client.delete(f"/api/v1/apps/{ALPHA}/review", headers=auth(m)).json()["count"] == 1


def test_reviews_of_a_hidden_app_are_hidden(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    m = member(client, tok)
    client.put(f"/api/v1/apps/{ALPHA}/access", json={"visibility": "admins"}, headers=auth(tok))
    client.cookies.clear()
    assert client.get(f"/api/v1/apps/{ALPHA}/reviews", headers=auth(m)).status_code == 404
    assert client.put(f"/api/v1/apps/{ALPHA}/review", json={"stars": 5}, headers=auth(m)).status_code == 404


def test_listing_fields_and_permissions(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    r = client.patch(f"/api/v1/apps/{ALPHA}", json={"developer": "OpenVibes", "category": "Tools", "featured": True}, headers=auth(tok))
    a = r.json()
    assert (a["developer"], a["category"], a["featured"]) == ("OpenVibes", "Tools", True)
    assert a["accent"].startswith("#") and isinstance(a["latest"]["permissions"], list)
    assert client.patch(f"/api/v1/apps/{ALPHA}", json={"featured": False}, headers=auth(tok)).json()["featured"] is False


def test_downloads_count_once_and_make_an_app_trend(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    upload(client, tok, "beta-1.apk")
    url = client.get(f"/api/v1/apps/{ALPHA}/versions/1/link", headers=auth(tok)).json()["url"]
    for headers in ({}, {}, {"Range": "bytes=100-"}):  # a retry and a resume aren't new downloads
        assert client.get(url, headers=headers).status_code in (200, 206)
    apps = {a["package"]: a for a in client.get("/api/v1/apps", headers=auth(tok)).json()}
    assert apps[ALPHA]["downloads"] == 1 and apps["com.example.beta"]["downloads"] == 0
    assert apps[ALPHA]["trend"] > apps["com.example.beta"]["trend"] > 0


def test_screenshots_keep_their_order(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    url = f"/api/v1/apps/{ALPHA}/shots"
    a, b = (client.post(url, files={"file": ("s.png", picture(40, 80, c))}, headers=auth(tok)).json()["sha"] for c in ("#111111", "#eeeeee"))
    again = client.post(url, files={"file": ("s.png", picture(40, 80, "#111111"))}, headers=auth(tok)).json()["sha"]
    assert again == a  # the same picture twice is one screenshot
    assert client.put(url + "/order", json={"shots": [b, a]}, headers=auth(tok)).status_code == 200
    assert client.get(f"/api/v1/apps/{ALPHA}", headers=auth(tok)).json()["shots"] == [b, a]
    assert client.put(url + "/order", json={"shots": [b]}, headers=auth(tok)).status_code == 400


def test_undoing_an_app_delete_brings_its_listing_back(client):
    tok = owner(client)
    upload(client, tok, "alpha-1.apk")
    client.patch(f"/api/v1/apps/{ALPHA}", json={"category": "Tools"}, headers=auth(tok))
    client.put(f"/api/v1/apps/{ALPHA}/banner", files={"file": ("b.png", picture(80, 40))}, headers=auth(tok))
    client.put(f"/api/v1/apps/{ALPHA}/review", json={"stars": 5}, headers=auth(tok))
    before = client.get(f"/api/v1/apps/{ALPHA}", headers=auth(tok)).json()
    client.delete(f"/api/v1/apps/{ALPHA}", headers=auth(tok))
    entry = next(a for a in client.get("/api/v1/activity", headers=auth(tok)).json() if a["action"] == "app.delete")
    client.post(f"/api/v1/activity/{entry['id']}/undo", headers=auth(tok))
    after = client.get(f"/api/v1/apps/{ALPHA}", headers=auth(tok)).json()
    assert {k: after[k] for k in ("category", "banner_sha", "rating")} == {k: before[k] for k in ("category", "banner_sha", "rating")}


def test_a_database_from_before_listings_is_upgraded(tmp_path):
    f = tmp_path / "old.sqlite"
    c = sqlite3.connect(f)
    c.executescript("CREATE TABLE apps(package TEXT PRIMARY KEY, label TEXT NOT NULL, signer TEXT NOT NULL);"
                    "CREATE TABLE versions(id TEXT PRIMARY KEY, package TEXT, code INTEGER);"
                    "INSERT INTO apps VALUES('a.b','Old','x'); INSERT INTO versions VALUES('v','a.b',1);")
    c.commit()
    c.close()
    for _ in range(2):  # opening it again changes nothing
        db = DB(f)
    row = db.one("SELECT * FROM apps")
    assert (row["label"], row["developer"], row["banner_sha"], row["featured"]) == ("Old", "", None, 0)
    assert db.one("SELECT permissions FROM versions")["permissions"] is None
