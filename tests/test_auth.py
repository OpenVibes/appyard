from appyard.cli import main as cli_main

from .helpers import OWNER, auth, owner, register


def test_first_account_is_owner_then_registration_closes(client):
    body = register(client)
    assert body["user"]["role"] == "owner"
    assert body["token"].startswith("ays_")
    r = client.post("/api/v1/auth/register", json={"email": "two@example.com", "password": "another long one"})
    assert r.status_code == 403
    assert "closed" in r.json()["error"]["message"].lower()


def test_login_returns_token_and_sets_cookie(client):
    register(client)
    r = client.post("/api/v1/auth/login", json={"email": OWNER[0], "password": OWNER[1]})
    assert r.status_code == 200
    assert r.json()["token"].startswith("ays_")
    assert "ays" in r.cookies
    me = client.get("/api/v1/me", headers=auth(r.json()["token"]))
    assert me.json()["email"] == OWNER[0]


def test_unauthenticated_requests_get_401(client):
    assert client.get("/api/v1/me").status_code == 401


def test_invite_lets_a_member_join(client):
    tok = owner(client)
    inv = client.post("/api/v1/invites", json={"email": "friend@example.com", "role": "member"}, headers=auth(tok))
    assert inv.status_code == 201
    link = inv.json()["token"]
    r = client.post("/api/v1/invites/use", json={"token": link, "password": "friend password 1", "name": "Friend"})
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "member"
    # An invite works once.
    again = client.post("/api/v1/invites/use", json={"token": link, "password": "friend password 1"})
    assert again.status_code in (400, 404, 410)


def test_repeated_wrong_passwords_are_throttled(client):
    register(client)
    codes = [client.post("/api/v1/auth/login", json={"email": OWNER[0], "password": "wrong"}).status_code
             for _ in range(9)]
    assert codes[:8] == [401] * 8
    assert codes[8] == 429


def test_read_only_key_cannot_write(client):
    tok = owner(client)
    k = client.post("/api/v1/keys", json={"name": "reader", "scope": "read"}, headers=auth(tok))
    assert k.status_code == 201
    key = k.json()["token"]
    assert key.startswith("ayk_")
    assert client.get("/api/v1/me", headers=auth(key)).status_code == 200
    assert client.post("/api/v1/keys", json={"name": "x"}, headers=auth(key)).status_code == 403


def test_key_list_never_shows_the_raw_key(client):
    tok = owner(client)
    raw = client.post("/api/v1/keys", json={"name": "mac"}, headers=auth(tok)).json()["token"]
    listed = client.get("/api/v1/keys", headers=auth(tok)).json()
    assert [k["name"] for k in listed] == ["mac"]
    assert raw not in str(listed)


def test_password_change_voids_other_sessions_and_links(client):
    tok = owner(client)
    other = client.post("/api/v1/auth/login", json={"email": OWNER[0], "password": OWNER[1]}).json()["token"]
    db = client.app.state.db
    epoch = db.val("SELECT link_epoch FROM users")
    r = client.post("/api/v1/me/password", json={"current": OWNER[1], "new": "a brand new password"}, headers=auth(tok))
    assert r.status_code == 200
    assert client.get("/api/v1/me", headers=auth(other)).status_code == 401
    assert client.get("/api/v1/me", headers=auth(tok)).status_code == 200
    assert db.val("SELECT link_epoch FROM users") == epoch + 1


def test_create_key_cli(client, settings, capsys, monkeypatch):
    register(client)
    monkeypatch.setenv("APPYARD_DATA", str(settings.data))
    assert cli_main(["create-key", "--email", OWNER[0], "--name", "mac"]) == 0
    key = capsys.readouterr().out.strip().splitlines()[-1]
    assert key.startswith("ayk_")
    assert client.get("/api/v1/me", headers=auth(key)).status_code == 200
