"""Signed, expiring download links.

The phone's installer and a browser can't send an Authorization header for a download, so links
carry ``/dl/<user>.<expires>.<signature>/<package>-<code>.apk``. The signature covers the account's
link_epoch, so changing the password or signing out everywhere voids old links at once.
"""

from __future__ import annotations

import base64
import hmac
import secrets
import time
from typing import Any

from .db import DB, NotFound

TTL = 12 * 3600


class LinkSigner:
    def __init__(self, db: DB):
        self.db = db
        raw = db.get_meta("link_secret")
        if not raw:
            raw = secrets.token_hex(32)
            db.set_meta("link_secret", raw)
        self.secret = bytes.fromhex(raw)

    def _sig(self, uid: str, epoch: int, exp: int, name: str) -> str:
        mac = hmac.new(self.secret, f"{uid}.{epoch}.{exp}.{name}".encode(), "sha256").digest()
        return base64.urlsafe_b64encode(mac[:18]).decode().rstrip("=")

    def path(self, user: dict[str, Any], package: str, code: int, ttl: int = TTL) -> tuple[str, int]:
        exp = int(time.time()) + ttl
        name = f"{package}-{code}.apk"
        return f"/dl/{user['id']}.{exp}.{self._sig(user['id'], user['link_epoch'], exp, name)}/{name}", exp

    def verify(self, token: str, name: str) -> tuple[dict[str, Any], str, int]:
        """(user, package, code) for a valid link, or NotFound."""
        try:
            uid, exp_s, sig = token.split(".")
            exp = int(exp_s)
            base, _, code_s = name.removesuffix(".apk").rpartition("-")
            code = int(code_s)
        except ValueError:
            raise NotFound("This download link isn't valid.") from None
        u = self.db.one("SELECT * FROM users WHERE id=?", (uid,))
        if not u or u["disabled"] or exp < time.time() or \
                not hmac.compare_digest(sig, self._sig(uid, u["link_epoch"], exp, name)):
            raise NotFound("This download link has expired. Open the app's page and try again.")
        return u, base, code
