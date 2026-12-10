"""Accounts, sessions, API keys and invites."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from .auth import Auth
from .deps import COOKIE, client_ip, current, current_user, require_admin, require_write
from .db import NotFound

router = APIRouter(prefix="/api/v1")


class Register(BaseModel):
    email: str
    password: str
    name: str = ""


class Login(BaseModel):
    email: str
    password: str
    device: str = ""


class KeyIn(BaseModel):
    name: str = ""
    scope: str = "full"


class InviteIn(BaseModel):
    email: str | None = None
    role: str = "member"


class UseInvite(BaseModel):
    token: str
    password: str
    name: str = ""
    email: str | None = None


class PasswordIn(BaseModel):
    current: str
    new: str


class UserPatch(BaseModel):
    name: str | None = None
    role: str | None = None
    disabled: bool | None = None


def _auth(request: Request) -> Auth:
    return request.app.state.auth


def _session(request: Request, response: Response, user: dict, name: str = "") -> dict[str, Any]:
    a = _auth(request)
    raw, _ = a.issue(user["id"], "session", name or request.headers.get("user-agent", "")[:60] or "Browser",
                     ip=client_ip(request))
    response.set_cookie(COOKIE, raw, max_age=a.session_days * 86400, httponly=True, samesite="lax")
    return {"token": raw, "user": Auth.user_out(user)}


@router.get("/auth/status")
def status(request: Request) -> dict:
    a = _auth(request)
    return {"has_users": a.has_users(), "registration_open": a.registration_open()}


@router.post("/auth/register", status_code=201)
def register(body: Register, request: Request, response: Response) -> dict:
    a = _auth(request)
    user = a.register(body.email, body.password, body.name)
    a.log(user["id"], "account created", user["role"], client_ip(request))
    return _session(request, response, user)


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response) -> dict:
    a = _auth(request)
    user = a.login(body.email, body.password, client_ip(request))
    a.log(user["id"], "signed in", body.device, client_ip(request))
    return _session(request, response, user, body.device)


@router.post("/auth/logout")
def logout(request: Request, response: Response) -> dict:
    user, token = current(request)
    _auth(request).revoke(user["id"], token["id"])
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)) -> dict:
    return Auth.user_out(user)


@router.post("/me/password")
def change_password(body: PasswordIn, request: Request, user: dict = Depends(require_write)) -> dict:
    token = request.state.token
    _auth(request).change_password(user["id"], body.current, body.new, token["id"])
    _auth(request).log(user["id"], "password changed", "", client_ip(request))
    return {"ok": True}


@router.post("/me/signout-all")
def signout_all(request: Request, user: dict = Depends(require_write)) -> dict:
    n = _auth(request).sign_out_everywhere(user["id"], request.state.token["id"])
    return {"signed_out": n}


@router.get("/keys")
def keys(request: Request, user: dict = Depends(current_user)) -> list[dict]:
    return _auth(request).tokens(user["id"], "key")


@router.get("/sessions")
def sessions(request: Request, user: dict = Depends(current_user)) -> list[dict]:
    current_id = request.state.token["id"]
    return [{**s, "current": s["id"] == current_id} for s in _auth(request).tokens(user["id"], "session")]


@router.post("/keys", status_code=201)
def new_key(body: KeyIn, request: Request, user: dict = Depends(require_write)) -> dict:
    raw, row = _auth(request).issue(user["id"], "key", body.name, body.scope)
    _auth(request).log(user["id"], "API key created", row["name"], client_ip(request))
    return {"token": raw, "id": row["id"], "name": row["name"], "scope": row["scope"]}


@router.delete("/keys/{token_id}")
def delete_key(token_id: str, request: Request, user: dict = Depends(require_write)) -> dict:
    if not _auth(request).revoke(user["id"], token_id):
        raise NotFound("No such key or session.")
    return {"ok": True}


@router.get("/invites")
def invites(request: Request, _: dict = Depends(require_admin)) -> list[dict]:
    return _auth(request).links()


@router.post("/invites", status_code=201)
def new_invite(body: InviteIn, request: Request, user: dict = Depends(require_admin)) -> dict:
    raw, row = _auth(request).create_link("invite", user["id"], email=body.email, role=body.role)
    return {"token": raw, "id": row["id"], "expires": row["expires"], "role": row["role"], "email": row["email"]}


@router.delete("/invites/{link_id}")
def delete_invite(link_id: str, request: Request, _: dict = Depends(require_admin)) -> dict:
    _auth(request).delete_link(link_id)
    return {"ok": True}


@router.post("/invites/use", status_code=201)
def use_invite(body: UseInvite, request: Request, response: Response) -> dict:
    user = _auth(request).use_link(body.token, body.password, body.name, body.email)
    return _session(request, response, user)


@router.get("/users")
def users(request: Request, _: dict = Depends(require_admin)) -> list[dict]:
    return [Auth.user_out(u) for u in _auth(request).users()]


@router.patch("/users/{user_id}")
def patch_user(user_id: str, body: UserPatch, request: Request, acting: dict = Depends(require_admin)) -> dict:
    u = _auth(request).update_user(user_id, name=body.name, role=body.role, disabled=body.disabled, acting=acting)
    return Auth.user_out(u)


@router.delete("/users/{user_id}")
def delete_user(user_id: str, request: Request, acting: dict = Depends(require_admin)) -> dict:
    _auth(request).delete_user(user_id, acting)
    return {"ok": True}
