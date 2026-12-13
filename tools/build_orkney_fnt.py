"""Render Orkney OTFs to Hanover HELEN .Fnt bitmaps (NSL Orkney cut).

Mapping (user-confirmed direct):
  NSL-bold-H   <- HANOVERFONTS/Orkney-Bold(1).otf
  NSL-reg-H    <- HANOVERFONTS/Orkney-Medium.otf
  NSL-narrow-H <- HANOVERFONTS/Orkney-Light.otf   (Light as-is; name only)

Method: PIL direct 1-bit hinted raster (mode '1', no AA, no threshold hacks).
For each target cell height H, pick the largest freetype px size whose
ascent+descent <= H. Full ink is captured with generous padding (nothing is
ever silently clipped), then fitted into the H-cell:
  - baseline sits 1px below the line-box top (caps/digits get top clearance,
    tails ground near the cell bottom, destination-blind style);
  - descenders are squished up (Hanover-blind style): the descender zone is
    OR-merged from desc rows to new_desc = desc - max(1, desc//3) rows, so
    'g y p q j' tails sit higher with daylight under them, no ink dropped;
  - outlier glyphs whose ink is taller than the cell (brackets, accented
    caps) are OR-merged down to exactly H rows instead of being clipped.
Header magic "2" like the Hanover masters; LSB = TOP row.

Cleanup: lone disconnected pixels (hinting droppings) are removed, except in
tiny glyphs (total ink <= 6px, e.g. '.'), so intentional dots survive.

Symmetry: glyphs that are symmetric by design (A H I M O T U V X Y o u v x
0 8 -- W/w deliberately excluded, asymmetric in Orkney) are mirror-unioned
so left and right sides match pixel for pixel.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

FONTS = {
    "bold": os.path.join(ROOT, "HANOVERFONTS", "Orkney-Bold(1).otf"),
    "reg": os.path.join(ROOT, "HANOVERFONTS", "Orkney-Medium.otf"),
    "narrow": os.path.join(ROOT, "HANOVERFONTS", "Orkney-Light.otf"),
}

TARGETS = [10, 12, 15, 20, 25, 30, 35, 40]
OUT_DIR = os.path.join(ROOT, "HANOVERFONTS", "NSL")

# Glyphs symmetric by design: mirror-union left/right so both sides match.
# W/w deliberately excluded (asymmetric in Orkney).
SYMMETRIC = set("AHIMOTUVXYouvx08")

# 1px shift: line-box top sits at this cell row (top clearance for caps).
TOP_OFF = 1

sys.path.insert(0, ROOT)
from pi.nsl_pi import hanover as han  # noqa: E402
sys.path.insert(0, HERE)
from orkney_touchups import PATCHES as TOUCHUP_PATCHES  # noqa: E402


def best_px_size(path: str, H: int) -> tuple[int, int, int]:
    """Largest freetype size with ascent+descent <= H (fallback: smallest)."""
    from PIL import ImageFont
    best = None
    for px in range(1, H + 6):
        f = ImageFont.truetype(path, size=px)
        a, d = f.getmetrics()
        if a + d <= H:
            best = (px, a, d)
    if best is None:  # tiny H: use px=1 even if it overflows
        from PIL import ImageFont as IF
        f = IF.truetype(path, size=1)
        a, d = f.getmetrics()
        return 1, a, d
    return best


def _desingle(pix: set[tuple[int, int]], keep_small: int = 6) -> tuple[set[tuple[int, int]], int]:
    """Drop lone disconnected pixels (8-connectivity singletons).

    Skipped for tiny glyphs (total ink <= keep_small) so intentional dots
    ('.', ''', ':' etc.) survive. Returns (cleaned set, removed count).
    """
    if len(pix) <= keep_small:
        return pix, 0
    out = set(pix)
    removed = 0
    for (x, y) in pix:
        if not any((x + dx, y + dy) in pix
                   for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                   if dx or dy):
            out.discard((x, y))
            removed += 1
    return out, removed


# Glyphs with no enclosed counters: safe to fill interior stroke dropouts.
# (A/a, e/o, 0/6/8/9, % etc. are excluded -- their counters could pinch to
# a pixel that must NOT be filled.)
FILL_CODES = set("123457ZzSsKkVvWwXxYyNnMmTtFfLlJjIiHh")


def _fill_stroke_holes(pix: set[tuple[int, int]]) -> tuple[set[tuple[int, int]], int]:
    """Fill isolated single dropouts fully surrounded by ink (additive).

    Single phase against the ORIGINAL pixels only (never cascades): fills
    an empty cell iff ink sits on all four orthogonals. Counter channels
    always lack ink on at least one side, so they stay open. Diagonal /
    multi-row dropouts are left for the explicit touch-up patches.
    Returns (filled set, added count).
    """
    s = set(pix)
    if not s:
        return s, 0
    orig = set(s)
    xs = [x for x, _ in orig]
    rs = [r for _, r in orig]
    added = 0
    for dx in range(min(xs), max(xs) + 1):
        for r in range(min(rs), max(rs) + 1):
            if (dx, r) in orig:
                continue
            if ((dx - 1, r) in orig and (dx + 1, r) in orig and
                    (dx, r - 1) in orig and (dx, r + 1) in orig):
                s.add((dx, r))
                added += 1
    return s, added


def rasterize(style: str, H: int) -> dict:
    from PIL import Image, ImageDraw, ImageFont
    path = FONTS[style]
    px, asc, desc = best_px_size(path, H)
    line_h = asc + desc
    assert line_h <= H, (style, H, px, asc, desc)
    font = ImageFont.truetype(path, size=px)

    # Destination squish: descender zone desc rows -> fewer, OR-merged.
    new_desc = max(1, desc - max(1, desc // 3)) if desc > 0 else 0

    XPAD, YPAD = 14, 14  # capture pads: nothing may clip here
    stats = {"cleaned": 0, "tall": [], "shifted": []}

    # Pass 1: advances + full-ink capture (absolute temp coords).
    glyphs_tmp: dict[int, tuple[int, set[tuple[int, int]]]] = {}
    max_adv = 0
    for code in range(32, 256):
        ch = chr(code)
        try:
            adv = int(round(float(font.getlength(ch))))
        except Exception:
            adv = 0
        adv = max(0, adv)
        W_tmp = max(adv + 2 * XPAD, 2 * XPAD + 2)
        H_tmp = line_h + 2 * YPAD
        yb = YPAD + asc  # baseline, absolute
        x0 = XPAD        # origin, absolute
        img = Image.new("1", (W_tmp, H_tmp), 0)
        d = ImageDraw.Draw(img)
        try:
            d.text((x0, yb), ch, font=font, fill=1, anchor="ls")
        except Exception:
            pass
        ink = {(x, y) for y in range(H_tmp) for x in range(W_tmp)
               if img.getpixel((x, y))}
        if ink:
            lo = min(x for x, _ in ink)
            hi = max(x for x, _ in ink)
            if lo < x0:      # negative left bearing: keep the hook, widen
                adv += x0 - lo
            if hi >= x0 + adv:  # right overhang: widen
                adv = hi - x0 + 1
        adv = max(0, adv)
        glyphs_tmp[code] = (adv, ink, x0, yb)
        max_adv = max(max_adv, adv)
    maxwidth = max(1, max_adv)

    # Pass 2: cleanup -> symmetry -> vertical fit -> column bitmasks.
    glyphs: dict[int, tuple[int, list[int]]] = {}
    for code in range(32, 256):
        adv, ink, x0, yb = glyphs_tmp[code]
        left_edge = min(x0, min((x for x, _ in ink), default=x0))
        # work in advance-relative coords: dx = x - left_edge, rel = y - yb
        pix = {(x - left_edge, y - yb) for x, y in ink}
        pix, n = _desingle(pix)
        stats["cleaned"] += n
        ch = chr(code)
        if ch in FILL_CODES:
            before = len(pix)
            pix, nfill = _fill_stroke_holes(pix)
            if nfill:
                stats.setdefault("filled", []).append((code, nfill))
        if ch in SYMMETRIC and adv > 0:
            pix = {(dx, r) for dx, r in pix} | \
                {(adv - 1 - dx, r) for dx, r in pix if 0 <= adv - 1 - dx < adv}
        if pix:
            top = min(r for _, r in pix)
            bot = max(r for _, r in pix)
        else:
            top, bot = 0, -1
        ink_h = bot - top + 1 if pix else 0
        cell = [0] * H  # per-dx rows filled below; build via dict of cols
        rows: dict[int, set[int]] = {dx: set() for dx in range(maxwidth)}
        if pix and ink_h > H:
            # Outlier taller than the cell (brackets, accented caps):
            # OR-merge its full span down to exactly H rows.
            order = sorted(r for _, r in pix)
            for dx, r in pix:
                t = (r - top) * H // ink_h
                rows[dx].add(min(H - 1, t))
            stats["tall"].append(code)
        elif pix:
            # Squish descender zone (rel rows 0..desc-1) to new_desc rows.
            mapped: dict[int, int] = {}
            for s in range(desc):
                mapped[s] = s * new_desc // desc
            for dx, r in pix:
                if r < 0:
                    rr = TOP_OFF + asc + r  # above baseline: fixed offset
                elif r < desc:
                    rr = TOP_OFF + asc + mapped[r]
                else:
                    rr = TOP_OFF + asc + new_desc + (r - desc)
                rows[dx].add(rr)
            # Clamp into the cell (only pathological glyphs reach this).
            lo_r = min(r for s in rows.values() for r in s) if any(rows.values()) else 0
            hi_r = max(r for s in rows.values() for r in s) if any(rows.values()) else -1
            shift = 0
            if lo_r < 0:
                shift = -lo_r
            elif hi_r > H - 1:
                shift = (H - 1) - hi_r
            if shift:
                stats["shifted"].append(code)
                rows = {dx: {r + shift for r in s} for dx, s in rows.items()}
            rows = {dx: {r for r in s if 0 <= r < H} for dx, s in rows.items()}
        cols: list[int] = []
        for dx in range(maxwidth):
            v = 0
            if dx < adv:
                for r in rows.get(dx, ()):
                    v |= (1 << r)
            cols.append(v)
        glyphs[code] = (adv, cols)
    info = {"height": H, "maxwidth": maxwidth,
            "widths": [glyphs[c][0] for c in range(32, 256)],
            "glyphs": glyphs, "px": px, "ascent": asc, "descent": desc,
            "stats": stats}
    apply_touchups(info, style, H)
    return info


def apply_touchups(font, style, H):
    """Override glyphs with hand-reviewed bitmaps from orkney_touchups.

    Skipped when NSL_NO_TOUCHUPS=1 in the environment (used to regenerate
    pristine fonts for the touch-up generator: pristine build ->
    gen_touchups -> bake file -> full build). The generator must never run
    on patched fonts, or its fits drift off the design.

    Patches are full cell bitmaps (generated from finished glyphs, so they
    already include cleanup, symmetry and squish). Advances come from the
    patch; the font is widened first if a patch needs more columns.
    """
    import os as _os
    if _os.environ.get("NSL_NO_TOUCHUPS"):
        return
    mine = [(code, p) for (st, h, code), p in TOUCHUP_PATCHES.items()
            if st == style and h == H]
    if not mine:
        return
    mw = font["maxwidth"]
    need = max(len(p["rows"][0]) for _, p in mine)
    if need > mw:
        for _code, (_adv, _cols) in font["glyphs"].items():
            _cols.extend([0] * (need - mw))
        font["maxwidth"] = need
        mw = need
    for code, p in mine:
        adv, rows = p["adv"], p["rows"]
        assert len(rows) == font["height"], (style, H, code)
        assert len(rows[0]) <= mw, (style, H, code)
        assert adv <= len(rows[0]), (style, H, code)
        cols = [0] * mw
        for dx in range(adv):
            v = 0
            for r in range(font["height"]):
                if rows[r][dx] == "#":
                    v |= (1 << r)
            cols[dx] = v
        font["glyphs"][code] = (adv, cols)
    font["stats"]["touchups"] = len(mine)


def to_fnt(font: dict) -> str:
    out = [f"2 {font['height']} {font['maxwidth']} 0 0"]
    out.append(" ".join(str(font["glyphs"][c][0]) for c in range(32, 256)))
    for c in range(32, 256):
        out.append(" ".join(str(v) for v in font["glyphs"][c][1]))
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    for style in ("bold", "reg", "narrow"):
        for H in TARGETS:
            f = rasterize(style, H)
            stem = f"NSL-{style}-{H}"
            subdir = os.path.join(OUT_DIR, f"{H}px")
            os.makedirs(subdir, exist_ok=True)
            text = to_fnt(f)
            # validate through the real Pi parser before writing
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=".Fnt", delete=False) as t:
                t.write(text)
                tmp = t.name
            try:
                parsed = han.parse_font(tmp)
            finally:
                os.unlink(tmp)
            cov = sum(1 for c in range(32, 127) if any(parsed["glyphs"][c][1]))
            with open(os.path.join(subdir, stem + ".Fnt"), "w") as fh:
                fh.write(text)
            st = f["stats"]
            tall = "".join(chr(c) for c in st["tall"][:12])
            filled = "".join(f"{chr(c)}{n}" for c, n in st.get("filled", [])[:16])
            print(f"wrote {stem}.Fnt h={parsed['height']} mw={parsed['maxwidth']} "
                  f"px={f['px']} asc={f['ascent']} cov={cov}/95 "
                  f"desingle={st['cleaned']} fill={filled} tallfit={tall!r}")
