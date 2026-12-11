"""Pictures for the store's shelves: banners, screenshots, and the colour that goes with an icon."""

from __future__ import annotations

import colorsys
import io

from PIL import Image, ImageOps

from . import icons
from .db import Invalid

BANNER = (1536, 750)  # the same shape as a 1024×500 feature graphic
SHOT_MAX = 1600
DEFAULT_ACCENT = "#5F6368"


def _open(data: bytes) -> Image.Image:
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > 40_000_000:
            raise Invalid("That picture is too large.")
        im.load()
    except Invalid:
        raise
    except Exception as e:
        raise Invalid("That file isn't a picture (use PNG, JPEG or WebP).") from e
    return ImageOps.exif_transpose(im)


def _jpeg(im: Image.Image, quality: int) -> bytes:
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        flat = Image.new("RGB", im.size, "#ffffff")
        flat.paste(im, mask=im.getchannel("A"))
        im = flat
    out = io.BytesIO()
    im.convert("RGB").save(out, "JPEG", quality=quality, optimize=True, progressive=True)
    return out.getvalue()


def banner(data: bytes, filename: str = "") -> bytes:
    """An uploaded picture (or SVG) → a banner JPEG, cropped to the banner's shape around its middle."""
    if filename.lower().endswith(".svg") or data[:2000].lstrip().lower().startswith((b"<svg", b"<?xml")):
        im = icons.safe_svg(data, *BANNER)
    else:
        im = _open(data)
    return _jpeg(ImageOps.fit(im, BANNER, method=Image.Resampling.LANCZOS), 88)


def screenshot(data: bytes) -> bytes:
    im = _open(data)
    im.thumbnail((SHOT_MAX, SHOT_MAX))
    return _jpeg(im, 85)


def accent(png: bytes) -> str:
    """The most telling colour of an icon: the strongest saturated one, or a neutral grey."""
    try:
        im = Image.open(io.BytesIO(png)).convert("RGBA").resize((48, 48))
    except Exception:
        return DEFAULT_ACCENT
    bins: dict[tuple[int, int, int], list[float]] = {}
    for r, g, b, a in im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata():
        if a < 128:
            continue
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s < 0.35 or v < 0.3:
            continue
        key = (int(h * 12), int(s * 3), int(v * 3))
        t = bins.setdefault(key, [0, 0, 0, 0])
        for i, c in enumerate((s * v, r * s * v, g * s * v, b * s * v)):
            t[i] += c
    if not bins:
        return DEFAULT_ACCENT
    w, r, g, b = max(bins.values())
    if w < 8:
        return DEFAULT_ACCENT
    return "#%02X%02X%02X" % (round(r / w), round(g / w), round(b / w))
