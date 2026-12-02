"""Hanover HELEN .Fnt bitmap fonts (repo HANOVERFONTS/ + /var/lib/nsl/fonts).

File layout (reverse-engineered, verified by rendering A-Z):
  line 0: `<magic> <height> <maxwidth> 0 <x>` (magic 0 or 2; height/maxwidth used)
  line 1: 224 Advance widths, one per char code 32..255
  lines 2..225: one line per code 32..255, exactly <maxwidth> column bitmasks.
Columns are vertical bitmasks, LSB = TOP row. Pure ASCII 32..126 renders true;
codes 127+ use Hanover's custom map (rendered as-is by code point).

Fonts are 1:1 pixels - never scaled. Use font ids ``han-<STEM>`` where STEM is
the file name without extension (e.g. ``han-0705C1E1``).
"""
from __future__ import annotations

import os

MAGIC = {"0", "2"}
CODES = range(32, 256)


def fonts_dir() -> str:
    env = os.environ.get("NSL_FONTS_DIR")
    if env and os.path.isdir(env):
        return env
    sys_dir = "/var/lib/nsl/fonts"
    if os.path.isdir(sys_dir):
        return sys_dir
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    repo = os.path.join(here, "HANOVERFONTS")
    if os.path.isdir(repo):
        return repo
    return sys_dir


def parse_font(path: str) -> dict:
    with open(path, "rb") as f:
        toks = f.read().replace(b"\r\n", b"\n").split()
    strs = [t.decode("ascii", "strict") for t in toks]
    if len(strs) < 5 or strs[0] not in MAGIC:
        raise ValueError(f"not a Hanover .Fnt file: {path}")
    height, maxwidth = int(strs[1]), int(strs[2])
    expect = 5 + 224 + 224 * maxwidth
    if len(strs) != expect:
        raise ValueError(f"bad token count in {path}: {len(strs)} != {expect}")
    widths = list(map(int, strs[5:5 + 224]))
    glyphs: dict[int, tuple[int, list[int]]] = {}
    i = 5 + 224
    for code in CODES:
        cols = list(map(int, strs[i:i + maxwidth]))
        i += maxwidth
        glyphs[code] = (widths[code - 32], cols)
    return {"height": height, "maxwidth": maxwidth, "widths": widths, "glyphs": glyphs}


_cache: dict[str, dict] = {}
_warned_missing: set[str] = set()


def _stem_of(path: str) -> str:
    return os.path.splitext(os.path.basename(path))[0]


def list_fonts(directory: str | None = None) -> list[dict]:
    """[{id, name, height, maxwidth, glyphs, coverage}]. id is ``han-<STEM>``."""
    d = directory or fonts_dir()
    out = []
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".Fnt"):
            continue
        try:
            f = parse_font(os.path.join(d, fn))
        except Exception:
            continue
        cov = sum(1 for c in range(32, 127) if any(f["glyphs"][c][1]))
        out.append({"id": "han-" + _stem_of(fn), "name": _stem_of(fn),
                    "height": f["height"], "maxwidth": f["maxwidth"],
                    "glyphs": len(f["glyphs"]), "coverage": cov})
    return out


def get_font(font_id: str, directory: str | None = None) -> dict:
    """font_id ``han-<STEM>`` (case-insensitive stem match). Cached."""
    stem = font_id[4:] if font_id.startswith("han-") else font_id
    key = (directory or fonts_dir()) + "\x00" + stem.lower()
    if key not in _cache:
        d = directory or fonts_dir()
        match = None
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if fn.endswith(".Fnt") and _stem_of(fn).lower() == stem.lower():
                    match = os.path.join(d, fn)
                    break
        if match is None:
            raise KeyError(f"unknown Hanover font {font_id!r} in {d}")
        parsed = parse_font(match)
        parsed["id"] = "han-" + _stem_of(match)
        parsed["name"] = _stem_of(match)
        _cache[key] = parsed
    return _cache[key]


def invalidate(font_id: str, directory: str | None = None):
    """Drop one cached font (after upload/overwrite) so readers see the file."""
    stem = font_id[4:] if font_id.startswith("han-") else font_id
    _cache.pop((directory or fonts_dir()) + "\x00" + stem.lower(), None)


def warn_once_unknown(font_id: str):
    """One log line per unknown id (services run for weeks; never spam)."""
    if font_id not in _warned_missing:
        _warned_missing.add(font_id)
        print(f"display: unknown han font {font_id!r} in {fonts_dir()} - falling back to default font",
              flush=True)


def glyph_of(font: dict, ch: str) -> tuple[int, list[int]] | None:
    code = ord(ch)
    g = font["glyphs"].get(code)
    if g is None and code != 63:
        g = font["glyphs"].get(63)  # '?'
    return g


def text_width(font: dict, text: str, spacing: int = 0) -> int:
    w = 0
    for ch in text:
        g = glyph_of(font, ch)
        if g:
            w += g[0] + spacing
    return w


def _colour_tuple(colour) -> tuple[int, int, int]:
    if isinstance(colour, tuple):
        return colour[:3]
    c = str(colour).lstrip("#")
    if len(c) == 3:
        c = "".join(x * 2 for x in c)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def draw_text(img, font: dict, text: str, x: int, y: int, colour="#FFB000", spacing: int = 0):
    """Blit 1:1 bitmap text onto a PIL image, clipped to its bounds."""
    rgb = _colour_tuple(colour)
    W, H = img.size
    px = img.load()
    cx = int(x)
    for ch in text:
        g = glyph_of(font, ch)
        if not g:
            continue
        adv, cols = g
        for dx, col in enumerate(cols):
            xx = cx + dx
            if not col or xx < 0 or xx >= W:
                continue
            yy, b = int(y), col
            while b:
                if b & 1 and 0 <= yy < H:
                    px[xx, yy] = rgb
                yy += 1
                b >>= 1
        cx += adv + spacing


def render_text(font: dict, text: str, colour="#FFB000", spacing: int = 0):
    """Render to a transparent RGBA strip at 1:1 (caller scales to ``scale``).

    For ``scale == 2`` use :func:`smooth_scale2x` (fills the staircase
    notches on diagonals); other scales use crisp NEAREST.
    """
    from PIL import Image
    w, h = max(1, text_width(font, text, spacing)), max(1, int(font["height"]))
    rgb = Image.new("RGB", (w, h), (0, 0, 0))
    draw_text(rgb, font, text, 0, 0, colour, spacing)
    alpha = rgb.convert("L").point(lambda v: 255 if v > 0 else 0)
    rgb.putalpha(alpha)
    return rgb


def _strip_mask_and_ink(img):
    """Binary on/off grid + ink colour per pixel for a 1:1 text strip."""
    w, h = img.size
    px = img.load()
    has_alpha = "A" in (img.getbands() or ())
    on = [[False] * w for _ in range(h)]
    ink = [[None] * w for _ in range(h)]
    for yy in range(h):
        for xx in range(w):
            p = px[xx, yy]
            if has_alpha:
                a = p[3] if len(p) > 3 else 255
                lit = a > 0
                if not lit and len(p) >= 3:
                    lit = (p[0] or p[1] or p[2]) > 0
            else:
                lit = (p[0] or p[1] or p[2]) > 0 if isinstance(p, tuple) else p > 0
            on[yy][xx] = bool(lit)
            if lit:
                ink[yy][xx] = p[:3] if isinstance(p, tuple) else (255, 176, 0)
    return on, ink


def smooth_scale2x(img):
    """2x upscale that fills the staircase notches on diagonals (Scale2x).

    Additive only: every source-on pixel still becomes a full 2x2 block,
    and source-off pixels only gain ink where two perpendicular neighbours
    join diagonally. Straight edges stay crisp; diagonals gain one bridging
    pixel per notch so x2 text looks smooth on the LED boards. Binary
    output (no grey) so ``frame_to_mono`` and the panels are unaffected.

    T-junctions (a long horizontal bar meeting a long vertical stem, as in
    E/F/H) are left sharp: filling those 90-degree inner corners adds a
    lone pixel that reads as dirt on blocky bitmap fonts. A fill is
    skipped when *both* edges run straight through the joint (3-in-a-row
    horizontally through the top/bottom neighbour *and* 3-in-a-row
    vertically through the left/right neighbour). True diagonal steps
    only ever extend one side, so they still smooth.
    """
    from PIL import Image
    w, h = img.size
    on, ink = _strip_mask_and_ink(img)
    has_alpha = "A" in (img.getbands() or ())
    mode = "RGBA" if has_alpha else "RGB"
    out = Image.new(mode, (w * 2, h * 2), (0, 0, 0, 0) if has_alpha else (0, 0, 0))
    opx = out.load()

    def _on(x, y):
        if 0 <= x < w and 0 <= y < h:
            return on[y][x]
        return False

    def _ink(x, y, fallback):
        if 0 <= x < w and 0 <= y < h and ink[y][x] is not None:
            c = ink[y][x]
            return (c[0], c[1], c[2], 255) if has_alpha else (c[0], c[1], c[2])
        return fallback

    for yy in range(h):
        for xx in range(w):
            if on[yy][xx]:
                c = ink[yy][xx]
                fill = (c[0], c[1], c[2], 255) if has_alpha else (c[0], c[1], c[2])
                opx[xx * 2, yy * 2] = fill
                opx[xx * 2 + 1, yy * 2] = fill
                opx[xx * 2, yy * 2 + 1] = fill
                opx[xx * 2 + 1, yy * 2 + 1] = fill
                continue
            # source-off: fill quadrants that bridge a diagonal joint,
            # unless both edges run straight (T-junction inner corner).
            b = _on(xx, yy - 1)
            d = _on(xx - 1, yy)
            f = _on(xx + 1, yy)
            hh = _on(xx, yy + 1)
            e = ink[yy][xx] or (255, 176, 0)
            e = (e[0], e[1], e[2], 255) if has_alpha else (e[0], e[1], e[2])
            # top-left bridges D+B, top-right B+F, bottom-left D+H, bottom-right H+F.
            # h_run/v_run detect a 3-long straight edge through the joint;
            # when both run straight it is a bar-meets-stem corner: keep sharp.
            if d and b and not hh and not f:
                h_run = _on(xx - 1, yy - 1) and _on(xx + 1, yy - 1)
                v_run = _on(xx - 1, yy - 1) and _on(xx - 1, yy + 1)
                if not (h_run and v_run):
                    opx[xx * 2, yy * 2] = _ink(xx - 1 if d else xx, yy if d else yy - 1, e)
            if b and f and not d and not hh:
                h_run = _on(xx - 1, yy - 1) and _on(xx + 1, yy - 1)
                v_run = _on(xx + 1, yy - 1) and _on(xx + 1, yy + 1)
                if not (h_run and v_run):
                    opx[xx * 2 + 1, yy * 2] = _ink(xx + 1 if f else xx, yy if f else yy - 1, e)
            if d and hh and not b and not f:
                h_run = _on(xx - 1, yy + 1) and _on(xx + 1, yy + 1)
                v_run = _on(xx - 1, yy - 1) and _on(xx - 1, yy + 1)
                if not (h_run and v_run):
                    opx[xx * 2, yy * 2 + 1] = _ink(xx - 1 if d else xx, yy if d else yy + 1, e)
            if hh and f and not d and not b:
                h_run = _on(xx - 1, yy + 1) and _on(xx + 1, yy + 1)
                v_run = _on(xx + 1, yy - 1) and _on(xx + 1, yy + 1)
                if not (h_run and v_run):
                    opx[xx * 2 + 1, yy * 2 + 1] = _ink(xx + 1 if f else xx, yy if f else yy + 1, e)
    return out


def scale_strip(img, scale: int):
    """Scale a 1:1 text strip: Scale2x smoothing at 2x, NEAREST otherwise."""
    from PIL import Image
    try:
        scale = int(scale or 1)
    except (TypeError, ValueError):
        scale = 1
    if scale <= 1:
        return img
    if scale == 2:
        return smooth_scale2x(img)
    return img.resize((img.width * scale, img.height * scale), Image.NEAREST)
