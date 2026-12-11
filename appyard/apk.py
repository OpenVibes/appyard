"""Read what an APK is: package, version, SDK levels, label, signing certificate and icon."""

from __future__ import annotations

import hashlib
import logging
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .db import Invalid


# Android's rule for package names; also what keeps file paths inside the store
PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")


class BadApk(Invalid):
    code = "bad_apk"


@dataclass
class ApkInfo:
    package: str
    code: int
    name: str
    min_sdk: int
    target_sdk: int
    label: str
    signer: str          # lowercase hex SHA-256 of the signing certificate (DER)
    size: int
    sha256: str
    icon_png: bytes | None
    permissions: list[str] = field(default_factory=list)


def _quiet() -> None:
    try:
        from loguru import logger

        logger.remove()
    except Exception:  # pragma: no cover
        pass
    logging.getLogger("androguard").setLevel(logging.ERROR)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _int(v: object, default: int = 0) -> int:
    try:
        return int(str(v))
    except (TypeError, ValueError):
        return default


def _permissions(a: object) -> list[str]:
    # an app's own "…DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION" is plumbing, not something it asks for
    return sorted({p for p in a.get_permissions() if not p.endswith("DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION")})  # type: ignore[attr-defined]


def read_permissions(path: Path) -> list[str]:
    """What a published APK asks for, for versions that were published before the store noted it."""
    _quiet()
    from androguard.core.apk import APK

    return _permissions(APK(str(path)))


def inspect_apk(path: Path) -> ApkInfo:
    path = Path(path)
    if not zipfile.is_zipfile(path):
        raise BadApk("This file isn't an APK (it isn't even a zip file). Was the upload cut short?")
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "AndroidManifest.xml" not in names:
                raise BadApk("This zip file has no AndroidManifest.xml, so it isn't an APK.")
            for part, cap in (("AndroidManifest.xml", 5_000_000), ("resources.arsc", 80_000_000)):
                if part in names and z.getinfo(part).file_size > cap:
                    raise BadApk(f"The APK's {part} is unreasonably large.")
            bad = z.testzip()
            if bad:
                raise BadApk(f"The APK is damaged ({bad} doesn't check out). Upload it again.")
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError, OSError) as e:
        raise BadApk("The APK is damaged. Was the upload cut short?") from e

    _quiet()
    from androguard.core.apk import APK

    try:
        a = APK(str(path))
    except Exception as e:
        raise BadApk(f"The APK couldn't be read: {str(e)[:200]}") from e
    package = a.get_package() or ""
    code = _int(a.get_androidversion_code(), -1)
    if not PACKAGE_RE.match(package) or code < 0:
        raise BadApk("The APK's manifest has no valid package name or version code.")

    certs: list[bytes] = []
    try:
        certs = list(a.get_certificates_der_v3() or []) or list(a.get_certificates_der_v2() or [])
        if not certs:
            certs = [c.dump() for c in a.get_certificates()]
    except Exception:
        certs = []
    if not certs:
        raise BadApk("The APK isn't signed. Sign release builds with the app's release key.")

    from . import icons

    try:
        icon = icons.render_icon(a)
    except Exception:
        icon = None
    return ApkInfo(
        package=package, code=code, name=str(a.get_androidversion_name() or ""),
        min_sdk=_int(a.get_min_sdk_version()), target_sdk=_int(a.get_target_sdk_version()),
        label=str(a.get_app_name() or package), signer=hashlib.sha256(certs[0]).hexdigest(),
        size=path.stat().st_size, sha256=file_sha256(path), icon_png=icon,
        permissions=_permissions(a),
    )
