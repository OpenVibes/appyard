from __future__ import annotations

import io
import shutil

import pytest
from PIL import Image

from appyard import icons
from appyard.apk import BadApk, inspect_apk

from .conftest import FIXTURES

KEYS = dict(line.split() for line in (FIXTURES / "keys.txt").read_text().splitlines())


def test_inspect_reads_manifest_and_signer():
    info = inspect_apk(FIXTURES / "alpha-1.apk")
    assert (info.package, info.code, info.name, info.label) == ("com.example.alpha", 1, "1.0", "Alpha Notes")
    assert (info.min_sdk, info.target_sdk) == (26, 35)
    assert info.signer == KEYS["A"]
    assert info.size == (FIXTURES / "alpha-1.apk").stat().st_size
    assert len(info.sha256) == 64


def test_other_key_has_other_signer():
    assert inspect_apk(FIXTURES / "alpha-3-keyB.apk").signer == KEYS["B"]


def test_zip_renamed_to_apk_is_rejected(tmp_path):
    p = tmp_path / "fake.apk"
    import zipfile
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("hello.txt", "not an app")
    with pytest.raises(BadApk):
        inspect_apk(p)


def test_truncated_apk_is_rejected(tmp_path):
    p = tmp_path / "cut.apk"
    data = (FIXTURES / "alpha-1.apk").read_bytes()
    p.write_bytes(data[: len(data) // 2])
    with pytest.raises(BadApk):
        inspect_apk(p)


def _px(png: bytes, xy):
    im = Image.open(io.BytesIO(png)).convert("RGB")
    assert im.size == (192, 192)
    return im.getpixel(xy)


def _close(a, b, tol=8):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_vector_adaptive_icon_is_rendered():
    png = inspect_apk(FIXTURES / "alpha-1.apk").icon_png
    assert png is not None
    assert _close(_px(png, (96, 96)), (255, 255, 255))
    assert _close(_px(png, (4, 4)), (0xE5, 0x39, 0x8A))


def test_png_mipmap_icon_is_used():
    png = inspect_apk(FIXTURES / "beta-1.apk").icon_png
    assert png is not None
    assert _close(_px(png, (96, 96)), (20, 160, 150))


def test_letter_tile_is_a_png():
    png = icons.letter_tile("Alpha Notes")
    assert Image.open(io.BytesIO(png)).size == (192, 192)


def test_uploaded_svg_with_script_is_refused():
    bad = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><script>alert(1)</script><rect width="10" height="10"/></svg>'
    with pytest.raises(ValueError):
        icons.from_upload(bad, "icon.svg")


def test_uploaded_svg_and_png_become_192px_png():
    good = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#E5398A"/></svg>'
    assert _close(_px(icons.from_upload(good, "icon.svg"), (96, 96)), (0xE5, 0x39, 0x8A))
    buf = io.BytesIO()
    Image.new("RGB", (512, 512), (1, 2, 3)).save(buf, "PNG")
    assert _close(_px(icons.from_upload(buf.getvalue(), "icon.png"), (10, 10)), (1, 2, 3))


def test_gradient_background_and_inline_inset_foreground():
    png = inspect_apk(FIXTURES / "gamma-1.apk").icon_png
    assert png is not None
    assert _close(_px(png, (96, 96)), (250, 200, 20))           # the inset PNG in the middle
    top, bottom = _px(png, (4, 4)), _px(png, (4, 187))
    assert top[2] < 90 and bottom[0] > 170                       # dark at the top, light at the bottom


def test_package_names_that_could_escape_the_store_are_refused(monkeypatch):
    from androguard.core.apk import APK

    monkeypatch.setattr(APK, "get_package", lambda self: "../../etc/passwd")
    with pytest.raises(BadApk):
        inspect_apk(FIXTURES / "alpha-1.apk")
