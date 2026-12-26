"""Request dependencies: who is calling, and what they may do."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from .db import Actor, Forbidden, Unauthorized

COOKIE = "ays"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def bearer(request: Request) -> str | None:
    h = request.headers.get("authorization") or ""
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return request.cookies.get(COOKIE)


def current(request: Request) -> tuple[dict[str, Any], dict[str, Any]]:
    """(user, token) for the caller, or 401."""
    got = request.app.state.auth.check(bearer(request), client_ip(request))
    if not got:
        raise Unauthorized("Sign in first.")
    request.state.user, request.state.token = got
    return got


def current_user(request: Request) -> dict[str, Any]:
    return current(request)[0]


def require_write(request: Request) -> dict[str, Any]:
    user, token = current(request)
    if token["scope"] != "full":
        raise Forbidden("This API key can only read.")
    return user


def require_admin(request: Request) -> dict[str, Any]:
    user = require_write(request)
    if user["role"] not in ("owner", "admin"):
        raise Forbidden("Only an admin can do that.")
    return user


def is_admin(user: dict[str, Any]) -> bool:
    return user["role"] in ("owner", "admin")


def request_actor(request: Request) -> Actor:
    """Actor for the authenticated REST caller."""
    user, token = request.state.user, request.state.token
    if token["kind"] == "key":
        return Actor("agent", token.get("name") or "API key", "api")
    return Actor("me", user.get("name") or user["email"].split("@")[0], "web")
