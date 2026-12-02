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

    For ``scale == 2`` use :func:`smooth_scale2x` (additive-only: flush
    recessed runs to foot flares + midway step interpolation, never
    rounds); other scales use crisp NEAREST.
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


def _bridge_additions(on, w, h):
    """Source pixels to switch on so a recessed straight outer run goes
    flush with a flared lip (e.g. a stem run pinched 1px above its foot).

    Scans the left/right silhouette for a straight run of 4+ rows offset
    exactly 1px inward from a protruding lip row on one end (the lip must
    be foot-like: no wider than the run's narrowest row + 1, so bars never
    count as lips). The missing column is filled for the run, skipping the
    junction row against the far end and any bar-wide rows. Diagonals and
    short curves only ever manage 1-3 row runs, so they are untouched.
    """
    left = [None] * h
    right = [None] * h
    width = [0] * h
    for yy in range(h):
        xs = [xx for xx in range(w) if on[yy][xx]]
        if xs:
            left[yy], right[yy], width[yy] = xs[0], xs[-1], len(xs)
    add = set()

    def runs(edge):
        yy = 0
        while yy < h:
            if edge[yy] is None:
                yy += 1
                continue
            y0 = yy
            while yy + 1 < h and edge[yy + 1] == edge[y0]:
                yy += 1
            yield y0, yy
            yy += 1

    def bridge(edge, y0, y1, side, lip_row, fill_rows):
        c = edge[y0]
        tgt = c - 1 if side < 0 else c + 1
        if tgt < 0 or tgt >= w:
            return
        if edge[lip_row] != (c - 1 if side < 0 else c + 1):
            return
        min_w = min(width[y] for y in range(y0, y1 + 1))
        if width[lip_row] > min_w + 1:  # bar-wide lip, not a foot flare
            return
        for y in fill_rows:
            if width[y] <= min_w + 1 and not on[y][tgt]:
                add.add((tgt, y))

    for y0, y1 in runs(left):
        if y1 - y0 + 1 < 4:
            continue
        c = left[y0]
        if y1 + 1 < h and left[y1 + 1] is not None:  # flared lip below
            bridge(left, y0, y1, -1, y1 + 1, range(y0 + 1, y1 + 1))
        if y0 - 1 >= 0 and left[y0 - 1] is not None:  # flared lip above
            bridge(left, y0, y1, -1, y0 - 1, range(y0, y1))
    for y0, y1 in runs(right):
        if y1 - y0 + 1 < 4:
            continue
        c = right[y0]
        if y1 + 1 < h and right[y1 + 1] is not None:
            bridge(right, y0, y1, +1, y1 + 1, range(y0 + 1, y1 + 1))
        if y0 - 1 >= 0 and right[y0 - 1] is not None:
            bridge(right, y0, y1, +1, y0 - 1, range(y0, y1))
    return add


def smooth_scale2x(img):
    """2x upscale with additive-only smoothing (never rounds).

    Two additive-only passes, both binary (no grey):

    1. Bridge: a straight outer run of 4+ rows recessed exactly 1px from
       a flared foot-like lip is brought flush with the lip (bar rows
       skipped), so a pinched stem section matches its foot instead of
       stepping in and out.
    2. Step interpolation: a source-off pixel gains a single midway
       subpixel only where two perpendicular neighbours form a genuine
       1px step (the notch of a staircase on a diagonal or curve),
       turning a chunky 2-LED jump into an even staircase. Fills are
       suppressed wherever the same row continues past the notch (bar
       meets stem, counters, straight edges), so those stay sharp.

    Nothing is ever removed: square corners, bar ends, dots and counters
    stay exactly as the font designer drew them. Out-of-bounds neighbours
    read as off.
    """
    from PIL import Image
    w, h = img.size
    on, ink = _strip_mask_and_ink(img)
    for (ax, ay) in _bridge_additions(on, w, h):
        on[ay][ax] = True
        if ink[ay][ax] is None:
            src = ink[ay][ax + 1] or ink[ay][ax - 1] or (255, 176, 0)
            ink[ay][ax] = src[:3] if isinstance(src, tuple) else (255, 176, 0)
    has_alpha = "A" in (img.getbands() or ())
    mode = "RGBA" if has_alpha else "RGB"
    out = Image.new(mode, (w * 2, h * 2), (0, 0, 0, 0) if has_alpha else (0, 0, 0))
    opx = out.load()

    def _on(x, y):
        if 0 <= x < w and 0 <= y < h:
            return on[y][x]
        return False

    def _val(x, y):
        """Output pixel value of the source pixel at (x, y)."""
        if 0 <= x < w and 0 <= y < h and on[y][x]:
            c = ink[y][x] or (255, 176, 0)
            return (c[0], c[1], c[2], 255) if has_alpha else (c[0], c[1], c[2])
        return (0, 0, 0, 0) if has_alpha else (0, 0, 0)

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
            # Source-off: add one midway pixel per genuine step, never cut.
            # Each case is suppressed when the same row runs past the notch
            # (bar, counter, straight edge) - only true steps interpolate.
            b = _on(xx, yy - 1)
            d = _on(xx - 1, yy)
            f = _on(xx + 1, yy)
            hh = _on(xx, yy + 1)
            # top-left bridges D+B, top-right B+F, bottom-left D+H, bottom-right H+F
            if d and b and not hh and not f and not _on(xx + 1, yy - 1):
                opx[xx * 2, yy * 2] = _val(xx - 1, yy)
            if b and f and not d and not hh and not _on(xx - 1, yy - 1):
                opx[xx * 2 + 1, yy * 2] = _val(xx + 1, yy)
            if d and hh and not b and not f and not _on(xx + 1, yy + 1):
                opx[xx * 2, yy * 2 + 1] = _val(xx - 1, yy)
            if hh and f and not d and not b and not _on(xx - 1, yy + 1):
                opx[xx * 2 + 1, yy * 2 + 1] = _val(xx + 1, yy)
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
