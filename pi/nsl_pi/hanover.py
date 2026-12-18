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

Old files still render: destinations saved before the tree was reorganised
reference flat names (``han-1912B3E1``, ``han-LOGO19``, ``han-johnston100-15``).
Those are linked to the grouped tree by (1) ``aliases.json`` next to the fonts
(explicit old id -> new id, regenerate with ``tools/link_old_fonts.py``),
(2) a name decode (``1912B3E1`` = 19px tall, 12 wide, Bold ->
``Hanover/19px/19x12-Bold``), and (3) plain stems matching any basename.
"""
from __future__ import annotations

import json
import os
import re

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


def _repo_fonts_dir() -> str:
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(here, "HANOVERFONTS")


_alias_cache: dict[str, dict[str, str]] = {}
_names_cache: dict[str, dict[str, str]] = {}


def _load_alias_file(path: str, out: dict[str, str]) -> None:
    """Merge ``{old id: new id}`` pairs from one aliases.json into ``out``."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return
    except Exception as e:
        print(f"hanover: unreadable font alias file {path}: {e}", flush=True)
        return
    if not isinstance(data, dict):
        print(f"hanover: font alias file {path} is not an object", flush=True)
        return
    for old, new in data.items():
        if not (isinstance(old, str) and isinstance(new, str)):
            continue
        if old.startswith("_"):  # documentation keys like "_comment"
            continue
        o = old.strip()
        n = new.strip()
        if not o or not n:
            continue
        # tolerate ids pasted with the han- prefix or a .Fnt extension
        o = o[4:] if o.lower().startswith("han-") else o
        n = n[4:] if n.lower().startswith("han-") else n
        if o.lower().endswith(".fnt"):
            o = o[:-4]
        if n.lower().endswith(".fnt"):
            n = n[:-4]
        if o and n:
            out.setdefault(o.lower(), (n, o))


def load_aliases(directory: str | None = None) -> dict[str, tuple[str, str]]:
    """Old flat font id -> (current grouped id, old id as written), cached.

    Keys are lowercased old ids; values keep the display case of both
    sides. ``aliases.json`` in the active fonts dir wins; the repo's
    ``HANOVERFONTS/aliases.json`` fills gaps so installs whose fonts live
    elsewhere (``/var/lib/nsl/fonts``) still get the built-in links.
    """
    d = directory or fonts_dir()
    if d not in _alias_cache:
        out: dict[str, str] = {}
        _load_alias_file(os.path.join(_repo_fonts_dir(), "aliases.json"), out)
        _load_alias_file(os.path.join(d, "aliases.json"), out)
        _alias_cache[d] = out
    return _alias_cache[d]


def invalidate_aliases(directory: str | None = None) -> None:
    _alias_cache.pop(directory or fonts_dir(), None)


def _all_stems(directory: str | None = None) -> dict[str, str]:
    """{lowercase stem: stem as on disk} for every font file, cached."""
    d = directory or fonts_dir()
    if d not in _names_cache:
        out: dict[str, str] = {}
        for _full, rel in _iter_font_files(d):
            stem = os.path.splitext(rel)[0]
            out.setdefault(stem.lower(), stem)
        _names_cache[d] = out
    return _names_cache[d]


_STYLE_EXPANSION = {
    "b": "bold", "n": "narrow", "c": "condensed", "nc": "narrowcondensed",
    "cy": "condensed-york", "rc": "rc",
}


def _decode_legacy(stem: str, directory: str | None = None) -> str | None:
    """Best-effort: guess the grouped-tree id for an old flat font name.

    Old collections name Hanover files ``<HH><WW><style><ver>`` with
    trailing digits (``1912B3E1`` = 19px tall, 12 wide, Bold) and families
    by bare size (``LOGO19``, ``han24b``, ``johnston100-15``, ``movia18``).
    Returns the linked font id without the ``han-`` prefix, or None when
    nothing plausible matches. Only returns ids that exist on disk.
    """
    s = stem.strip()
    want_x2 = s.lower().endswith("x2") and len(s) > 2
    if want_x2:
        s = s[:-2]
    low = s.lower()

    stems = _all_stems(directory)
    if not stems:
        return None
    # grouped stems ("hanover/19px/19x12-bold") - match on the basename,
    # return the full stem so the id stays grouped
    bases = {os.path.basename(k): v for k, v in stems.items()}
    if not bases:
        return None

    def style_of(c: str) -> str:
        base = re.sub(r"-x2$", "", c, flags=re.I)
        m = re.match(r"^\d+x\d+-(.+)$", base, re.I)
        return m.group(1).lower() if m else ""

    def is_plain(c: str) -> bool:
        return not re.search(r"-(alt|v2)$|-x2$", c.lower())

    def choose(cands: list[str], want_w: int | None, style: str) -> str | None:
        best = None
        for c in cands:
            m = re.match(r"^(\d{2})x(\d{2})-", c, re.I)
            if not m or (want_x2 and not c.lower().endswith("-x2")):
                continue
            st = style_of(c)
            score = 0
            if want_w is not None and int(m.group(2)) == want_w:
                score += 4
            if style:
                if st == style:
                    score += 3
                elif st.startswith(style):
                    score += 2
                else:
                    continue
            if is_plain(c):
                score += 1
            if want_x2 == c.lower().endswith("-x2"):
                score += 2
            rank = (-score, len(st), c)
            if best is None or rank < best[0]:
                best = (rank, c)
        return best[1] if best else None

    # families with a fixed id shape
    sz = r"(\d{1,2})"
    fixed = [
        (rf"^logo{sz}$", lambda m: f"LOGO/{m[1]}px/{m[1]}x-logo"),
        (rf"^johnston100[-_]?{sz}$", lambda m: f"Johnston100/{m[1]}x-johnston"),
        (rf"^movia{sz}c$", lambda m: f"Movia/{m[1]}px/{m[1]}x-movia-condensed"),
        (rf"^movia{sz}$", lambda m: f"Movia/{m[1]}px/{m[1]}x-movia"),
        (rf"^bigbus{sz}$", lambda m: f"BigBus/{int(m[1]):02d}px/{int(m[1]):02d}x-bigbus"),
        (rf"^stiblg{sz}$", lambda m: f"STIB/{m[1]}px/{m[1]}x32-STIB"),
        (rf"^(\d{{2}})arialb$", lambda m: f"Hanover/{m[1]}px/{m[1]}x20-Arial-Bold"),
        (rf"^(\d{{2}})arialn$", lambda m: f"Hanover/{m[1]}px/{m[1]}x20-Arial-Narrow"),
    ]
    for rx, fn in fixed:
        m = re.match(rx, low)
        if m:
            want = fn(m) + ("-x2" if want_x2 else "")
            return stems.get(want.lower())

    # size-coded Hanover names: 1912B3E1 / 0705NC1E1 / 1410CYORK / f0805n
    for low_try in (low, low[1:] if low.startswith("f") else ""):
        if not low_try:
            continue
        m = re.match(r"^(\d{2})(\d{2})([a-z]+?)(\d*e?\d*)$", low_try)
        if not m:
            continue
        hh, ww, letters = m.group(1), int(m.group(2)), m.group(3)
        style = _STYLE_EXPANSION.get(letters[:2], "") or _STYLE_EXPANSION.get(letters, "")
        cands = [k for k in bases if k.startswith(f"{hh}x")]
        pick = choose(cands, ww, style) or choose(cands, None, style)
        if pick:
            return bases[pick]

    # han<HH><letters>: han24b / han24rc
    m = re.match(r"^han(\d{2})([a-z]{1,2})$", low)
    if m:
        style = _STYLE_EXPANSION.get(m.group(2), "")
        cands = [k for k in bases if k.startswith(f"{m.group(1)}x")]
        pick = choose(cands, None, style)
        if pick:
            return bases[pick]
    return None


def resolve_legacy(font_id: str, directory: str | None = None) -> str | None:
    """Current ``han-`` id for a legacy id (aliases.json, then decode), or None.

    Used by ``get_font`` and by the portal's remap-old-fonts action; returns
    the id only (the caller decides whether to trust it as a font).
    """
    d = directory or fonts_dir()
    stem = _split_id(font_id)
    if stem.lower().endswith(".fnt"):
        stem = stem[:-4]
    if not stem:
        return None
    target_pair = load_aliases(d).get(stem.lower())
    if target_pair:
        target = target_pair[0]
        if target.lower() != stem.lower():
            return target if target.startswith("han-") else "han-" + target
    guess = _decode_legacy(stem, d)
    if guess:
        return "han-" + guess
    return None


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
    # surface the old ids that link here (aliases.json) so editors can show
    # "also known as han-1912B3E1"
    legacy: dict[str, list[str]] = {}
    for _new, old in load_aliases(d).values():
        base = _new[4:] if _new.lower().startswith("han-") else _new
        legacy.setdefault(base, []).append("han-" + old)
    for e in out:
        old_ids = legacy.get(e["id"][4:], [])
        if old_ids:
            e["legacy_ids"] = sorted(old_ids)
    out.sort(key=lambda e: e["id"].lower())
    return out


def get_font(font_id: str, directory: str | None = None, _depth: int = 0) -> dict:
    """Look up a font by id (case-insensitive). Cached.

    Accepts grouped ids (``han-Hanover/16px/16x10-N``) and, for backwards
    compatibility with layouts saved before folders existed, plain stems
    (``han-16x10-N``) which match the first file with that basename.
    Anything else (old flat collection names like ``han-1912B3E1`` or
    ``han-LOGO19``, ids pasted with ``.Fnt`` or backslashes) is linked to
    the current tree via ``aliases.json`` and the name decode, so old
    destination files keep rendering the font they were designed with.
    """
    stem = _split_id(font_id)
    if stem.lower().endswith(".fnt"):
        stem = stem[:-4]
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
        if match is None and _depth < 3:
            linked = resolve_legacy(stem, d)
            if linked and linked.lower() != ("han-" + stem).lower():
                try:
                    linked_font = get_font(linked, directory, _depth + 1)
                except KeyError:
                    linked_font = None
                if linked_font is not None:
                    _cache[key] = linked_font
                    return linked_font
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
    # a new/changed file can change how legacy ids decode, drop those too
    d = directory or fonts_dir()
    _names_cache.pop(d, None)
    invalidate_aliases(d)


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
