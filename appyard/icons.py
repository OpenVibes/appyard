"""App icons: drawn from the APK (PNG launcher icons and Android vector drawables, adaptive icons
included), a letter tile when nothing can be drawn, and icons uploaded by hand or by an agent."""

from __future__ import annotations

import hashlib
import io
import re
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .db import Invalid

SIZE = 192
MAX_SVG = 200_000
NS = "{http://schemas.android.com/apk/res/android}"
# things an uploaded SVG must not contain: scripts, embedded HTML, and anything that loads another file
SVG_BLOCKED = re.compile(
    r"<\s*(script|foreignObject|image|feImage|use\b[^>]*href\s*=\s*[\"'](?!#))|@import|javascript:"
    r"|(?:xlink:)?href\s*=\s*[\"'](?!#)|url\(\s*[\"']?(?!#)", re.I)
TILE_COLOURS = ["#E5398A", "#3B82F6", "#10B981", "#F59E0B", "#8B5CF6", "#EF4444", "#14B8A6", "#F97316"]


class IconError(Invalid, ValueError):
    code = "bad_icon"


class Unsupported(Exception):
    """A drawable this renderer doesn't handle; the caller falls back."""


# ---------------------------------------------------------------- helpers

def _png(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def _square(im: Image.Image, size: int = SIZE) -> Image.Image:
    im = ImageOps.exif_transpose(im).convert("RGBA")
    return ImageOps.fit(im, (size, size), method=Image.Resampling.LANCZOS)


def _svg_png(svg: str, w: int, h: int | None = None) -> Image.Image:
    import resvg_py

    data = resvg_py.svg_to_bytes(svg_string=svg, width=w, height=h or w, skip_system_fonts=True)
    return Image.open(io.BytesIO(bytes(data))).convert("RGBA")


def _colour(v: str | None) -> tuple[str, float] | None:
    """Android colour (#RGB, #ARGB, #RRGGBB, #AARRGGBB) → (#rrggbb, alpha)."""
    if not v or not v.startswith("#"):
        return None
    h = v[1:]
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h)
    if len(h) == 6:
        return "#" + h.lower(), 1.0
    if len(h) == 8:
        return "#" + h[2:].lower(), int(h[:2], 16) / 255
    return None


def _num(v: Any, default: float = 0.0) -> float:
    if v is None:
        return default
    m = re.match(r"^\s*(-?[\d.]+(?:e-?\d+)?)", str(v))
    return float(m.group(1)) if m else default


# ---------------------------------------------------------------- APK resources

class _Res:
    def __init__(self, apk: Any):
        self.apk = apk
        self.arsc = apk.get_android_resources()

    def resolve(self, value: str | None, depth: int = 0) -> str | None:
        """'@7F010000' → its value ('#FFE5398A' or 'res/x.xml'); anything else is returned as is."""
        if not value or not value.startswith("@") or depth > 5:
            return value
        if value.startswith("@android:") or not re.fullmatch(r"@[0-9A-Fa-f]{8}", value):
            raise Unsupported(value)
        rid = int(value[1:], 16)
        configs = self.arsc.get_resolved_res_configs(rid) if self.arsc else []
        if not configs:
            raise Unsupported(value)
        best = configs[0][1]  # the default configuration comes first
        return self.resolve(str(best), depth + 1)

    def xml(self, path: str):
        from androguard.core.axml import AXMLPrinter

        return AXMLPrinter(self.apk.get_file(path)).get_xml_obj()

    def raw(self, path: str) -> bytes:
        return self.apk.get_file(path)


# ---------------------------------------------------------------- vector drawables → SVG

_CAPS = {"0": "butt", "1": "round", "2": "square", "butt": "butt", "round": "round", "square": "square"}
_JOINS = {"0": "miter", "1": "round", "2": "bevel", "miter": "miter", "round": "round", "bevel": "bevel"}


def _attr(el: Any, name: str) -> str | None:
    return el.attrib.get(NS + name)


def _gradient(res: _Res, g: Any, defs: list[str]) -> str:
    """An Android <gradient> colour → an SVG gradient in defs; returns the url() to paint with."""
    gid = f"g{len(defs)}"
    kind = str(_attr(g, "type") or "0")
    stops: list[tuple[float, str, float]] = []
    items = [e for e in g if isinstance(e.tag, str) and e.tag.endswith("item")]
    if items:
        for it in items:
            c = _colour(res.resolve(_attr(it, "color")))
            if c:
                stops.append((_num(_attr(it, "offset")), c[0], c[1]))
    else:
        for off, key in ((0.0, "startColor"), (0.5, "centerColor"), (1.0, "endColor")):
            c = _colour(res.resolve(_attr(g, key)))
            if c:
                stops.append((off, c[0], c[1]))
    if not stops:
        raise Unsupported("empty gradient")
    s = "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a:.4f}"/>' for o, c, a in stops)
    if kind in ("0", "linear"):
        defs.append(f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" '
                    f'x1="{_num(_attr(g, "startX"))}" y1="{_num(_attr(g, "startY"))}" '
                    f'x2="{_num(_attr(g, "endX"))}" y2="{_num(_attr(g, "endY"))}">{s}</linearGradient>')
    elif kind in ("1", "radial"):
        defs.append(f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{_num(_attr(g, "centerX"))}" '
                    f'cy="{_num(_attr(g, "centerY"))}" r="{_num(_attr(g, "gradientRadius"), 1)}">{s}</radialGradient>')
    else:  # sweep: no SVG equivalent; the first colour is close enough for an icon
        return stops[0][1]
    return f"url(#{gid})"


def _paint(res: _Res, el: Any, key: str, alpha_key: str, defs: list[str]) -> tuple[str, float] | None:
    v = res.resolve(_attr(el, key))
    if v is None:
        return None
    if v.endswith(".xml"):
        g = res.xml(v)
        if g.tag.split("}")[-1] != "gradient":
            raise Unsupported(f"{key}={v}")
        return _gradient(res, g, defs), _num(_attr(el, alpha_key), 1.0)
    c = _colour(v)
    if c is None:
        raise Unsupported(f"{key}={v}")
    return c[0], c[1] * _num(_attr(el, alpha_key), 1.0)


def _vector_body(res: _Res, el: Any, defs: list[str]) -> str:
    out: list[str] = []
    for child in el:
        tag = child.tag.split("}")[-1] if isinstance(child.tag, str) else ""
        if tag == "group":
            px, py = _num(_attr(child, "pivotX")), _num(_attr(child, "pivotY"))
            tx, ty = _num(_attr(child, "translateX")), _num(_attr(child, "translateY"))
            sx, sy = _num(_attr(child, "scaleX"), 1), _num(_attr(child, "scaleY"), 1)
            rot = _num(_attr(child, "rotation"))
            t = f"translate({px + tx} {py + ty}) rotate({rot}) scale({sx} {sy}) translate({-px} {-py})"
            out.append(f'<g transform="{t}">{_vector_body(res, child, defs)}</g>')
        elif tag == "path":
            d = res.resolve(_attr(child, "pathData")) or ""
            if any(c.tag.split("}")[-1] == "attr" for c in child if isinstance(c.tag, str)):
                raise Unsupported("gradient")
            fill = _paint(res, child, "fillColor", "fillAlpha", defs)
            stroke = _paint(res, child, "strokeColor", "strokeAlpha", defs)
            a = [f'd="{d}"']
            a.append(f'fill="{fill[0]}" fill-opacity="{fill[1]:.4f}"' if fill else 'fill="none"')
            if (_attr(child, "fillType") or "") in ("1", "evenOdd"):
                a.append('fill-rule="evenodd"')
            if stroke:
                a.append(f'stroke="{stroke[0]}" stroke-opacity="{stroke[1]:.4f}" '
                         f'stroke-width="{_num(_attr(child, "strokeWidth"), 0)}" '
                         f'stroke-linecap="{_CAPS.get(str(_attr(child, "strokeLineCap") or "0"), "butt")}" '
                         f'stroke-linejoin="{_JOINS.get(str(_attr(child, "strokeLineJoin") or "0"), "miter")}" '
                         f'stroke-miterlimit="{_num(_attr(child, "strokeMiterLimit"), 4)}"')
            out.append(f"<path {' '.join(a)}/>")
        elif tag == "clip-path":
            raise Unsupported("clip-path")
    return "".join(out)


def vector_svg(res: _Res, root: Any) -> str:
    vw, vh = _num(_attr(root, "viewportWidth"), 24), _num(_attr(root, "viewportHeight"), 24)
    defs: list[str] = []
    body = _vector_body(res, root, defs)
    d = f"<defs>{''.join(defs)}</defs>" if defs else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw} {vh}">{d}{body}</svg>'


# ---------------------------------------------------------------- layers

def _layer(res: _Res, ref: str | None, px: int) -> Image.Image | None:
    """One drawable, given by reference or value, as a px×px RGBA image."""
    v = res.resolve(ref)
    if v is None:
        return None
    c = _colour(v)
    if c:
        a = round(c[1] * 255)
        return Image.new("RGBA", (px, px), tuple(int(c[0][i:i + 2], 16) for i in (1, 3, 5)) + (a,))
    if v.endswith((".png", ".webp", ".jpg")):
        return _square(Image.open(io.BytesIO(res.raw(v))), px)
    if v.endswith(".xml"):
        return _element(res, res.xml(v), px)
    raise Unsupported(v)


def _fraction(v: str | None) -> float:
    """An inset: '25%' or a fraction; dimensions in dp are relative to the 108 dp canvas."""
    if not v:
        return 0.0
    if v.endswith("%"):
        return _num(v) / 100
    if "dip" in v or "dp" in v:
        return _num(v) / 108
    return _num(v)


def _element(res: _Res, el: Any, px: int) -> Image.Image | None:
    """A drawable element (vector, shape, inset, bitmap) as a px×px RGBA image."""
    tag = el.tag.split("}")[-1]
    if tag == "vector":
        return _svg_png(vector_svg(res, el), px)
    if tag == "shape":
        solid = next((e for e in el if isinstance(e.tag, str) and e.tag.endswith("solid")), None)
        if solid is not None:
            return _layer(res, _attr(solid, "color"), px)
        raise Unsupported("shape without solid")
    if tag == "bitmap":
        return _layer(res, _attr(el, "src"), px)
    if tag == "inset":
        inner = _attr(el, "drawable")
        child = next((e for e in el if isinstance(e.tag, str)), None)
        f = _fraction(_attr(el, "inset"))
        side = max(1, round(px * (1 - 2 * f)))
        im = _layer(res, inner, side) if inner else (_element(res, child, side) if child is not None else None)
        if im is None:
            return None
        canvas = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        off = (px - side) // 2
        canvas.alpha_composite(im, (off, off))
        return canvas
    raise Unsupported(tag)


def render_icon(apk: Any, size: int = SIZE) -> bytes | None:
    """The app's launcher icon as a size×size PNG, or None when it can't be drawn."""
    path = apk.get_app_icon(max_dpi=65536)
    if not path:
        return None
    res = _Res(apk)
    try:
        if path.endswith((".png", ".webp", ".jpg")):
            return _png(_square(Image.open(io.BytesIO(apk.get_file(path))), size))
        root = res.xml(path)
        tag = root.tag.split("}")[-1]
        if tag == "adaptive-icon":
            # Layers are 108 units; launchers show the middle 72.
            full = round(size * 108 / 72)
            canvas = Image.new("RGBA", (full, full), (0, 0, 0, 0))
            for name in ("background", "foreground"):
                el = next((e for e in root if isinstance(e.tag, str) and e.tag.endswith(name)), None)
                if el is None:
                    continue
                ref = _attr(el, "drawable")
                child = next((e for e in el if isinstance(e.tag, str)), None)
                layer = _layer(res, ref, full) if ref else (_element(res, child, full) if child is not None else None)
                if layer is not None:
                    canvas.alpha_composite(layer)
            off = (full - size) // 2
            return _png(canvas.crop((off, off, off + size, off + size)))
        if tag == "vector":
            return _png(_svg_png(vector_svg(res, root), size))
        im = _layer(res, path, size)
        return _png(im) if im else None
    except Exception:
        return None


# ---------------------------------------------------------------- fallbacks and uploads

def letter_tile(label: str, size: int = SIZE) -> bytes:
    letter = (label.strip()[:1] or "?").upper()
    colour = TILE_COLOURS[int(hashlib.sha1(label.encode()).hexdigest(), 16) % len(TILE_COLOURS)]
    im = Image.new("RGBA", (size, size), colour)
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=round(size * 0.55))
    except TypeError:  # pragma: no cover - old Pillow
        font = ImageFont.load_default()
    d.text((size / 2, size / 2), letter, fill="white", font=font, anchor="mm")
    return _png(im)


def safe_svg(data: bytes, w: int, h: int) -> Image.Image:
    """Draws an uploaded SVG, refusing anything that could run code or load another file."""
    svg = data.decode("utf-8", "replace").strip()
    if len(data) > MAX_SVG:
        raise IconError(f"Keep the SVG under {MAX_SVG // 1000} KB.")
    bad = SVG_BLOCKED.search(svg)
    if bad:
        raise IconError("Pictures are drawn with shapes and paths only: no scripts, <image>, <foreignObject> or "
                        f"links to other files (found {bad.group(0)[:30]!r}).")
    try:
        return _svg_png(svg, w, h)
    except Exception as e:
        raise IconError(f"That SVG couldn't be drawn: {str(e)[:200]}") from e


def from_upload(data: bytes, filename: str = "") -> bytes:
    """An uploaded PNG, JPEG, WebP or SVG → a SIZE×SIZE PNG."""
    head = data[:2000].lstrip().lower()
    if filename.lower().endswith(".svg") or head.startswith((b"<svg", b"<?xml")):
        return _png(_square(safe_svg(data, SIZE, SIZE)))
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:
        raise IconError("That file isn't a picture (use PNG, JPEG, WebP or SVG).") from e
    if im.width * im.height > 40_000_000:
        raise IconError("That picture is too large.")
    return _png(_square(im))


