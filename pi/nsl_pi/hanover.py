"""Hanover HELEN .Fnt bitmap fonts (repo HANOVERFONTS/ + /var/lib/nsl/fonts).

Subfolders are groups: ``HANOVERFONTS/Hanover/16px/16x10-Narrow.Fnt`` has id
``han-Hanover/16px/16x10-Narrow``. Plain stems (``han-16x10-Narrow``) still
resolve to the first file with that basename, so layouts saved before
folders keep rendering.

File layout (reverse-engineered, verified by rendering A-Z):
  line 0: `<magic> <height> <maxwidth> 0 <x>` (magic 0 or 2; height/maxwidth used)
  line 1: 224 Advance widths, one per char code 32..255
  lines 2..225: one line per code 32..255, exactly <maxwidth> column bitmasks.
Columns are vertical bitmasks, LSB = TOP row. Pure ASCII 32..126 renders true;
codes 127+ use Hanover's custom map (rendered as-is by code point).

Fonts are 1:1 pixels - never scaled. Use font ids ``han-<PATH>`` where PATH is
the file path without extension, using ``/`` for subfolders
(e.g. ``han-Hanover/07px/07x05-Condensed``, ``han-Hanover/16px/16x10-Narrow``).
"""
from __future__ import annotations

import os

MAGIC = {"0", "2"}
CODES = range(32, 256)


def fonts_dir() -> str:
    env = os.environ.get("NSL_FONTS_DIR")
    if env:
        # Honour an explicit override even before the directory exists so
        # uploads land in the configured location (the caller creates it).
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


def _rel_id(rel: str) -> str:
    """``fonts/Hanover/16px/16x10-N.Fnt`` -> ``han-Hanover/16px/16x10-N``."""
    no_ext = os.path.splitext(rel.replace(os.sep, "/"))[0]
    return "han-" + no_ext.strip("/")


def _split_id(font_id: str) -> str:
    """Strip the ``han-`` prefix and normalise separators."""
    stem = font_id[4:] if font_id.startswith("han-") else font_id
    return stem.replace("\\", "/").strip("/")


def _iter_font_files(d: str):
    """Yield ``(full_path, rel_path)`` for every ``.Fnt`` file under ``d``."""
    for root, _dirs, files in os.walk(d):
        for fn in sorted(files):
            if not fn.endswith(".Fnt"):
                continue
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, d).replace(os.sep, "/")
            yield full, rel


def list_fonts(directory: str | None = None) -> list[dict]:
    """[{id, name, stem, group, path, height, maxwidth, glyphs, coverage}].

    ``id`` is ``han-<relative path without extension>`` using ``/`` as the
    separator, so subfolders become groups (e.g.
    ``han-Hanover/16px/16x10-N``). ``group`` is the folder path (``""`` for
    files in the root), ``stem``/``name`` is the file name without
    extension, and ``path`` is the relative file path.
    """
    d = directory or fonts_dir()
    out = []
    if not os.path.isdir(d):
        return out
    for full, rel in _iter_font_files(d):
        try:
            f = parse_font(full)
        except Exception:
            continue
        fid = _rel_id(rel)
        stem = os.path.splitext(os.path.basename(rel))[0]
        group = os.path.dirname(rel).replace(os.sep, "/")
        cov = sum(1 for c in range(32, 127) if any(f["glyphs"][c][1]))
        out.append({"id": fid, "name": stem, "stem": stem,
                    "group": group, "path": rel,
                    "height": f["height"], "maxwidth": f["maxwidth"],
                    "glyphs": len(f["glyphs"]), "coverage": cov})
    out.sort(key=lambda e: e["id"].lower())
    return out


def get_font(font_id: str, directory: str | None = None) -> dict:
    """Look up a font by id (case-insensitive). Cached.

    Accepts grouped ids (``han-Hanover/16px/16x10-N``) and, for backwards
    compatibility with layouts saved before folders existed, plain stems
    (``han-16x10-N``) which match the first file with that basename.
    """
    stem = _split_id(font_id)
    key = (directory or fonts_dir()) + "\x00" + stem.lower()
    if key not in _cache:
        d = directory or fonts_dir()
        match = None
        fallback = None
        want_base = os.path.basename(stem).lower()
        if os.path.isdir(d):
            for full, rel in _iter_font_files(d):
                rel_stem = os.path.splitext(rel)[0]
                if rel_stem.lower() == stem.lower():
                    match = full
                    break
                if os.path.basename(rel_stem).lower() == want_base and fallback is None:
                    fallback = full
            if match is None:
                match = fallback
        if match is None:
            raise KeyError(f"unknown Hanover font {font_id!r} in {d}")
        parsed = parse_font(match)
        rel = os.path.relpath(match, d).replace(os.sep, "/")
        parsed["id"] = _rel_id(rel)
        parsed["name"] = os.path.splitext(os.path.basename(rel))[0]
        parsed["stem"] = parsed["name"]
        parsed["group"] = os.path.dirname(rel).replace(os.sep, "/")
        parsed["path"] = rel
        _cache[key] = parsed
        # Alias the resolved file under its canonical id too, so a later
        # lookup by the full grouped id hits the same parsed font.
        canon = d + "\x00" + os.path.splitext(rel)[0].lower()
        _cache.setdefault(canon, parsed)
    return _cache[key]


def invalidate(font_id: str, directory: str | None = None):
    """Drop cached copies (after upload/overwrite) so readers see the file.

    Clears the exact id plus any basename aliases that could resolve to it,
    so overwriting ``Hanover/16px/16x10-N.Fnt`` also refreshes lookups by
    the old flat ``han-16x10-N`` id.
    """
    stem = _split_id(font_id)
    prefix = (directory or fonts_dir()) + "\x00"
    exact = prefix + stem.lower()
    _cache.pop(exact, None)
    want_base = os.path.basename(stem).lower()
    for k in [k for k in _cache if k.startswith(prefix)]:
        ks = k[len(prefix):]
        if ks == stem.lower() or os.path.basename(ks) == want_base:
            _cache.pop(k, None)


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

    Strips are always crisp 1:1 bitmaps; all scaling is plain NEAREST so
    glyphs render exactly as the font designer drew them.

    The alpha mask is drawn in white first, then tinted to ``colour``: the
    glyph shape (not the colour brightness) decides opacity. Deriving
    alpha from the coloured pixels made pure-black text fully transparent,
    so black text over a solid image (e.g. "30" knocked out of a circle)
    showed in the portal preview but vanished on the bus.
    """
    from PIL import Image
    w, h = max(1, text_width(font, text, spacing)), max(1, int(font["height"]))
    mask_img = Image.new("RGB", (w, h), (0, 0, 0))
    draw_text(mask_img, font, text, 0, 0, "#FFFFFF", spacing)
    alpha = mask_img.convert("L").point(lambda v: 255 if v > 0 else 0)
    rgb = _colour_tuple(colour)
    out = Image.new("RGBA", (w, h), (*rgb, 255))
    out.putalpha(alpha)
    return out


def scale_strip(img, scale: int):
    """Scale a 1:1 text strip with crisp NEAREST (direct scale-up, no
    smoothing) so glyphs render exactly as designed."""
    from PIL import Image
    try:
        scale = int(scale or 1)
    except (TypeError, ValueError):
        scale = 1
    if scale <= 1:
        return img
    return img.resize((img.width * scale, img.height * scale), Image.NEAREST)
