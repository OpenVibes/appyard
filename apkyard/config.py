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

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        return cls(
            data=Path(e("APKYARD_DATA", "/data")),
            port=int(e("APKYARD_PORT", "8860")),
            bind=e("APKYARD_BIND", "0.0.0.0"),
            registration=(e("APKYARD_REGISTRATION") or "closed").lower(),
            max_apk_mb=int(e("APKYARD_MAX_APK_MB", "300")),
            public_url=(e("APKYARD_PUBLIC_URL") or "").rstrip("/") or None,
            session_days=int(e("APKYARD_SESSION_DAYS", "30")),
        )
