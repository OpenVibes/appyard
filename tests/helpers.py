from __future__ import annotations

from fastapi.testclient import TestClient

OWNER = ("owner@example.com", "correct horse battery")


def register(client: TestClient, email: str = OWNER[0], password: str = OWNER[1], **extra) -> dict:
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def owner(client: TestClient) -> str:
    """Registers the owner and returns a session token."""
    return register(client)["token"]
