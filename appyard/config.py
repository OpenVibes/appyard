"""Settings, all from environment variables (see server/.env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data: Path = Path("/data")          # database, APKs, icons, secret key
    port: int = 8860
    bind: str = "0.0.0.0"
    registration: str = "closed"        # "open" lets anyone with the address make an account
    max_apk_mb: int = 300               # largest APK accepted
    public_url: str | None = None       # base URL put in upload links (default: the request's)
    session_days: int = 30
    tz: str = "UTC"                     # time zone for `today`, `yesterday` and `changes` offsets
    notify_url: str = ""                # Pingdesk address; empty turns alerts off
    notify_key: str = ""                # Pingdesk API key (scope `post`)

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        return cls(
            data=Path(e("APPYARD_DATA", "/data")),
            port=int(e("APPYARD_PORT", "8860")),
            bind=e("APPYARD_BIND", "0.0.0.0"),
            registration=(e("APPYARD_REGISTRATION") or "closed").lower(),
            max_apk_mb=int(e("APPYARD_MAX_APK_MB", "300")),
            public_url=(e("APPYARD_PUBLIC_URL") or "").rstrip("/") or None,
            session_days=int(e("APPYARD_SESSION_DAYS", "30")),
            tz=(e("APPYARD_TZ") or "UTC").strip() or "UTC",
            notify_url=(e("NOTIFY_URL") or "").strip(),
            notify_key=(e("NOTIFY_KEY") or "").strip(),
        )
