"""Accounts, passwords, sessions, API keys, invites and the sign-in log.

Adapted from Surflex. The first account becomes the owner; after that, people join with an invite link
made by an admin (or freely, if APKYARD_REGISTRATION=open). Sessions (`ays_…`) are what the web app and
the phone get when you sign in; they expire after 30 days without use. API keys (`ayk_…`) are for agents
and scripts and last until deleted; a "read" key can only read. Passwords are hashed with scrypt;
tokens are stored as SHA-256 hashes, never in the clear.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from typing import Any

from .db import DB, Conflict, Forbidden, Invalid, NotFound, TooMany, Unauthorized, now

SESSION_PREFIX = "ays_"
KEY_PREFIX = "ayk_"
INVITE_PREFIX = "ayi_"
ROLES = ("owner", "admin", "member")
INVITE_DAYS = 7
RESET_HOURS = 48


def _h(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt$32768$8$1${salt.hex()}${dk.hex()}"


def verify_password(stored: str | None, password: str) -> bool:
    try:
        algo, n, r, p, salt, dk = (stored or "").split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=64 * 1024 * 1024, dklen=len(bytes.fromhex(dk)))
        return hmac.compare_digest(got, bytes.fromhex(dk))
    except (ValueError, TypeError):
        return False


def normalize_email(email: str) -> str:
    email = (email or "").strip().lower()
    if "@" not in email or "." not in email.split("@")[-1] or " " in email or len(email) > 320:
        raise Invalid("Enter a valid email address.")
    return email


def check_password_rules(password: str, email: str = "") -> None:
    if len(password or "") < 8:
        raise Invalid("Use at least 8 characters for the password.")
    if len(password) > 256:
        raise Invalid("That password is too long.")
    if email and password.lower() == email.lower():
        raise Invalid("Don't use your email address as the password.")
    if password.lower() in {"password", "12345678", "123456789", "qwertyui", "apkyard1", "iloveyou", "11111111"}:
        raise Invalid("That password is too easy to guess.")


class Throttle:
    """At most ``limit`` failures per key in ``window`` seconds."""

    def __init__(self, limit: int = 8, window: float = 900) -> None:
        self.limit, self.window = limit, window
        self.fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        with self._lock:
            t = time.time()
            self.fails[key] = [x for x in self.fails.get(key, []) if t - x < self.window]
            if len(self.fails[key]) >= self.limit:
                raise TooMany("Too many wrong attempts. Wait 15 minutes and try again.")

    def fail(self, key: str) -> None:
        with self._lock:
            self.fails.setdefault(key, []).append(time.time())

    def reset(self, key: str) -> None:
        with self._lock:
            self.fails.pop(key, None)


class Auth:
    def __init__(self, db: DB, registration: str = "closed", session_days: int = 30):
        self.db = db
        self.registration = registration
        self.session_days = session_days
        self.throttle = Throttle(limit=8)
        self.ip_throttle = Throttle(limit=40)
        self._touch: dict[str, float] = {}

    # ------------------------------------------------------------------ users

    @staticmethod
    def user_out(u: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": u["id"], "email": u["email"], "name": u.get("name") or u["email"].split("@")[0],
            "role": u["role"], "admin": u["role"] in ("owner", "admin"), "disabled": bool(u.get("disabled")),
            "created": u.get("created"), "last_login": u.get("last_login"),
        }

    def has_users(self) -> bool:
        return bool(self.db.val("SELECT COUNT(*) FROM users", default=0))

    def registration_open(self) -> bool:
        return not self.has_users() or self.registration == "open"

    def get_user(self, user_id: str) -> dict[str, Any]:
        u = self.db.one("SELECT * FROM users WHERE id=?", (user_id,))
        if not u:
            raise NotFound("No such account.")
        return u

    def find_user(self, email: str) -> dict[str, Any] | None:
        return self.db.one("SELECT * FROM users WHERE email=?", ((email or "").strip().lower(),))

    def users(self) -> list[dict[str, Any]]:
        return self.db.q("SELECT * FROM users ORDER BY created")

    def _insert_user(self, email: str, name: str, role: str, password: str | None) -> dict[str, Any]:
        email = normalize_email(email)
        if role not in ROLES:
            raise Invalid("Unknown role.")
        if password is not None:
            check_password_rules(password, email)
        with self.db.tx():
            if self.find_user(email):
                raise Conflict("An account with this email already exists.")
            uid = secrets.token_hex(6)
            self.db.x("INSERT INTO users(id, email, name, password, role, created) VALUES(?,?,?,?,?,?)",
                      (uid, email, (name or "").strip()[:80], hash_password(password) if password else None, role, now()))
        return self.get_user(uid)

    def register(self, email: str, password: str, name: str = "") -> dict[str, Any]:
        first = not self.has_users()
        if not first and self.registration != "open":
            raise Forbidden("Sign-up is closed on this server. Ask an admin for an invite link.")
        return self._insert_user(email, name, "owner" if first else "member", password)

    def login(self, email: str, password: str, ip: str = "") -> dict[str, Any]:
        email = (email or "").strip().lower()
        self.throttle.check(email)
        if ip:
            self.ip_throttle.check(ip)
        u = self.find_user(email)
        if u is None or not verify_password(u.get("password"), password or ""):
            self.throttle.fail(email)
            if ip:
                self.ip_throttle.fail(ip)
            self.log(u["id"] if u else None, "sign-in failed", email, ip)
            raise Unauthorized("Wrong email or password.")
        if u["disabled"]:
            raise Forbidden("This account is turned off. Ask an admin.")
        self.throttle.reset(email)
        self.db.x("UPDATE users SET last_login=? WHERE id=?", (now(), u["id"]))
        return u

    def update_user(self, user_id: str, *, name: str | None = None, email: str | None = None,
                    role: str | None = None, disabled: bool | None = None,
                    acting: dict | None = None) -> dict[str, Any]:
        u = self.get_user(user_id)
        sets: dict[str, Any] = {}
        if name is not None:
            sets["name"] = name.strip()[:80]
        if email is not None and email.strip().lower() != u["email"]:
            e = normalize_email(email)
            if self.find_user(e):
                raise Conflict("Another account already uses that email.")
            sets["email"] = e
        if role is not None and role != u["role"]:
            if role not in ROLES:
                raise Invalid("Unknown role.")
            if acting and role == "owner" and acting["role"] != "owner":
                raise Forbidden("Only an owner can make someone an owner.")
            if u["role"] == "owner" and acting and acting["role"] != "owner":
                raise Forbidden("Only an owner can change an owner.")
            if u["role"] == "owner" and self._owners() <= 1:
                raise Invalid("There must always be at least one owner.")
            sets["role"] = role
        if disabled is not None and bool(disabled) != bool(u["disabled"]):
            if u["role"] == "owner" and disabled:
                raise Invalid("An owner can't be turned off. Make them an admin first.")
            sets["disabled"] = 1 if disabled else 0
        if sets:
            cols = ", ".join(f"{k}=?" for k in sets)
            self.db.x(f"UPDATE users SET {cols} WHERE id=?", (*sets.values(), user_id))
            if sets.get("disabled"):
                self.sign_out_everywhere(user_id)
        return self.get_user(user_id)

    def _owners(self) -> int:
        return self.db.val("SELECT COUNT(*) FROM users WHERE role='owner' AND disabled=0", default=0)

    def delete_user(self, user_id: str, acting: dict) -> None:
        u = self.get_user(user_id)
        if u["id"] == acting["id"]:
            raise Invalid("You can't delete your own account here.")
        if u["role"] == "owner":
            raise Forbidden("An owner can't be deleted. Change their role first.")
        self.db.x("DELETE FROM users WHERE id=?", (user_id,))

    # ------------------------------------------------------------------ passwords

    def set_password(self, user_id: str, new_password: str, keep_token: str | None = None) -> None:
        u = self.get_user(user_id)
        check_password_rules(new_password, u["email"])
        with self.db.tx():
            self.db.x("UPDATE users SET password=?, link_epoch=link_epoch+1 WHERE id=?",
                      (hash_password(new_password), user_id))
            self.db.x("DELETE FROM tokens WHERE user_id=? AND kind='session' AND id IS NOT ?", (user_id, keep_token))

    def change_password(self, user_id: str, current: str, new_password: str, keep_token: str | None) -> None:
        u = self.get_user(user_id)
        self.throttle.check("pw:" + user_id)
        if not verify_password(u.get("password"), current or ""):
            self.throttle.fail("pw:" + user_id)
            raise Unauthorized("Your current password isn't right.")
        if current == new_password:
            raise Invalid("Pick a password you haven't used here.")
        self.set_password(user_id, new_password, keep_token)

    # ------------------------------------------------------------------ tokens

    def issue(self, user_id: str, kind: str, name: str = "", scope: str = "full",
              ip: str = "") -> tuple[str, dict[str, Any]]:
        if kind not in ("session", "key"):
            raise Invalid("kind must be session or key")
        if scope not in ("full", "read"):
            raise Invalid("scope must be full or read")
        raw = (SESSION_PREFIX if kind == "session" else KEY_PREFIX) + secrets.token_urlsafe(32)
        row = {
            "id": secrets.token_hex(5), "user_id": user_id, "kind": kind,
            "name": (name or ("Browser" if kind == "session" else "API key")).strip()[:80],
            "prefix": raw[:10], "hash": _h(raw), "scope": scope, "created": now(), "last_used": now(),
            "expires": now() + self.session_days * 86400 if kind == "session" else None,
            "ip": ip[:64],
        }
        self.db.x("INSERT INTO tokens(id, user_id, kind, name, prefix, hash, scope, created, last_used, expires, ip) "
                  "VALUES(:id,:user_id,:kind,:name,:prefix,:hash,:scope,:created,:last_used,:expires,:ip)", row)
        return raw, row

    def check(self, raw: str | None, ip: str = "") -> tuple[dict[str, Any], dict[str, Any]] | None:
        if not raw or not raw.startswith((SESSION_PREFIX, KEY_PREFIX)):
            return None
        t = self.db.one("SELECT * FROM tokens WHERE hash=?", (_h(raw),))
        if not t:
            return None
        if t["expires"] and time.time() > t["expires"]:
            self.db.x("DELETE FROM tokens WHERE id=?", (t["id"],))
            return None
        u = self.db.one("SELECT * FROM users WHERE id=?", (t["user_id"],))
        if not u or u["disabled"]:
            return None
        n = time.time()
        if n - self._touch.get(t["id"], 0) > 120:
            self._touch[t["id"]] = n
            # sliding expiry for sessions that are in use
            exp = n + self.session_days * 86400 if t["kind"] == "session" else None
            self.db.x("UPDATE tokens SET last_used=?, ip=COALESCE(NULLIF(?, ''), ip), expires=COALESCE(?, expires) WHERE id=?",
                      (n, ip[:64], exp, t["id"]))
        return u, t

    def revoke(self, user_id: str, token_id: str) -> bool:
        return self.db.x("DELETE FROM tokens WHERE id=? AND user_id=?", (token_id, user_id)).rowcount > 0

    def sign_out_everywhere(self, user_id: str, keep_token: str | None = None) -> int:
        n = self.db.x("DELETE FROM tokens WHERE user_id=? AND kind='session' AND id IS NOT ?", (user_id, keep_token)).rowcount
        self.db.x("UPDATE users SET link_epoch=link_epoch+1 WHERE id=?", (user_id,))
        return n

    def tokens(self, user_id: str, kind: str | None = None) -> list[dict[str, Any]]:
        rows = self.db.q("SELECT id, kind, name, prefix, scope, created, last_used, expires, ip FROM tokens "
                         "WHERE user_id=? AND (? IS NULL OR kind=?) ORDER BY last_used DESC", (user_id, kind, kind))
        return [r for r in rows if not (r["expires"] and r["expires"] < time.time())]

    # ------------------------------------------------------------------ invites and reset links

    def create_link(self, kind: str, created_by: str, *, email: str | None = None, role: str = "member",
                    user_id: str | None = None) -> tuple[str, dict[str, Any]]:
        if kind == "invite":
            email = normalize_email(email) if email else None
            if email and self.find_user(email):
                raise Conflict("Someone already has an account with that email.")
            if role not in ("admin", "member"):
                raise Invalid("Invites can be for an admin or a member.")
            ttl = INVITE_DAYS * 86400
        elif kind == "reset":
            u = self.get_user(user_id or "")
            email, role = u["email"], u["role"]
            ttl = RESET_HOURS * 3600
            self.db.x("DELETE FROM invites WHERE kind='reset' AND user_id=? AND used IS NULL", (u["id"],))
        else:
            raise Invalid("Unknown link kind.")
        raw = INVITE_PREFIX + secrets.token_urlsafe(24)
        row = {"id": secrets.token_hex(5), "hash": _h(raw), "kind": kind, "email": email, "role": role,
               "user_id": user_id, "created_by": created_by, "created": now(), "expires": now() + ttl}
        self.db.x("INSERT INTO invites(id, hash, kind, email, role, user_id, created_by, created, expires) "
                  "VALUES(:id,:hash,:kind,:email,:role,:user_id,:created_by,:created,:expires)", row)
        return raw, row

    def get_link(self, raw: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM invites WHERE hash=?", (_h(raw or ""),))
        if not row or row["used"] or row["expires"] < now():
            raise NotFound("This link has expired or was already used. Ask an admin for a new one.")
        return row

    def use_link(self, raw: str, password: str, name: str = "", email: str | None = None) -> dict[str, Any]:
        row = self.get_link(raw)
        with self.db.tx():
            if row["kind"] == "invite":
                user = self._insert_user(row["email"] or email or "", name, row["role"], password)
            else:
                self.set_password(row["user_id"], password)
                self.sign_out_everywhere(row["user_id"])
                user = self.get_user(row["user_id"])
            self.db.x("UPDATE invites SET used=? WHERE id=?", (now(), row["id"]))
        return user

    def links(self) -> list[dict[str, Any]]:
        return self.db.q("SELECT id, kind, email, role, user_id, created_by, created, expires FROM invites "
                         "WHERE used IS NULL AND expires > ? ORDER BY created DESC", (now(),))

    def delete_link(self, link_id: str) -> None:
        self.db.x("DELETE FROM invites WHERE id=?", (link_id,))

    # ------------------------------------------------------------------ activity log

    def log(self, user_id: str | None, action: str, detail: str = "", ip: str = "") -> None:
        self.db.x("INSERT INTO audit(at, user_id, action, detail, ip) VALUES(?,?,?,?,?)",
                  (now(), user_id, action, (detail or "")[:300], (ip or "")[:64]))
        if self.db.val("SELECT COUNT(*) FROM audit", default=0) > 20000:
            self.db.x("DELETE FROM audit WHERE id IN (SELECT id FROM audit ORDER BY id LIMIT 5000)")

    def activity(self, limit: int = 200, user_id: str | None = None) -> list[dict[str, Any]]:
        return self.db.q("SELECT a.*, u.email, u.name FROM audit a LEFT JOIN users u ON u.id=a.user_id "
                         "WHERE (? IS NULL OR a.user_id=?) ORDER BY a.id DESC LIMIT ?", (user_id, user_id, limit))
