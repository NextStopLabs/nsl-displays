"""NSL Clear / ClearBold - Hanover-derived LED cut for bus fronts.

Built FROM the proven Hanover HELEN masters in HANOVERFONTS/Hanover/
(integer ops only - no redraws, no smoothing):

  target  reg base (Narrow)            bold base (Bold)
  10      10x05-Narrow (h10, exact)     10x07-Bold (h10, exact)
  15      15x10-Narrow (h15, exact)     15x13-Bold (h15, exact)
  20      19x10-Narrow (h19 +1 row)     19x12-Bold (h19 +1 row)
  25      24x22-Narrow (h24 +1 row)     24x23-Bold (h24 +1 row)
  30      15px x2 (exact 30)            15px-Bold x2
  35      17px x2 (=34, +1 row)         17px-Bold x2 (+1 row)
  40      NSL-20 x2 (exact 40)          NSL-Bold-20 x2

NSL changes vs the Hanover masters (deliberately minimal - the IRL
shaping stays Hanover):
 - slashed 0 in every size (Hanover 0/O are near-identical plain ovals;
   the slash is the one genuine distance-legibility fix)
 - the 7-height ladder itself (20/25/35/40 have no Hanover native)

Row ops preserve counters: +1 duplicates the middle row (bodies grow 1px,
descenders shift, nothing seals); x2 doubles every pixel (same as the
portal font editor x2 + the existing *-x2 files in this repo).
"""
from __future__ import annotations
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HANOVER = os.path.join(ROOT, "HANOVERFONTS", "Hanover")
OUT_DIR = os.path.join(ROOT, "HANOVERFONTS", "NSL")

import sys
sys.path.insert(0, ROOT)
from pi.nsl_pi import hanover as han

BASES = {
    10: ("10px/10x05-Narrow.Fnt", "10px/10x07-Bold.Fnt"),
    15: ("15px/15x10-Narrow.Fnt", "15px/15x13-Bold.Fnt"),
    19: ("19px/19x10-Narrow.Fnt", "19px/19x12-Bold.Fnt"),
    24: ("24px/24x22-Narrow.Fnt", "24px/24x23-Bold.Fnt"),
    17: ("17px/17x10-Narrow.Fnt", "17px/17x13-Bold.Fnt"),
}

TARGETS = [10, 15, 20, 25, 30, 35, 40]


def load(rel: str) -> dict:
    return han.parse_font(os.path.join(HANOVER, rel))


def glyph_rows(adv_cols, H):
    adv, cols = adv_cols
    return adv, cols, H


def add_row(font: dict) -> dict:
    """H -> H+1 by duplicating the middle row (counter-safe)."""
    H = font["height"]
    k = H // 2
    out = dict(font)
    glyphs = {}
    for code, (adv, cols) in font["glyphs"].items():
        ncol = []
        for c in cols:
            lo = c & ((1 << (k + 1)) - 1)          # rows 0..k
            bit_k = (c >> k) & 1                   # duplicated row
            hi = (c >> (k + 1)) << (k + 2)         # old k+1.. shifted +1
            ncol.append(lo | (bit_k << (k + 1)) | hi)
        glyphs[code] = (adv, ncol)
    out["glyphs"] = glyphs
    out["height"] = H + 1
    return out


def double(font: dict) -> dict:
    """Pixel-double every glyph (portal x2 semantics)."""
    H = font["height"]
    out = dict(font)
    glyphs = {}
    for code, (adv, cols) in font["glyphs"].items():
        ncol = []
        for c in cols:
            v = 0
            for r in range(H):
                if (c >> r) & 1:
                    v |= (0b11 << (2 * r))
            ncol.extend([v, v])
        glyphs[code] = (adv * 2, ncol)
    out["glyphs"] = glyphs
    out["height"] = H * 2
    out["maxwidth"] = font["maxwidth"] * 2
    return out


def slash_zero(font: dict) -> dict:
    """Draw the NSL slashed 0 (O untouched). Width scales with size."""
    H = font["height"]
    w = 1 if H <= 15 else 2
    out = dict(font)
    glyphs = dict(font["glyphs"])
    adv, cols = glyphs[ord("0")]
    ncols = list(cols)
    # diagonal from lower-left to upper-right across the middle band
    r0, r1 = int(H * 0.28), int(H * 0.72)
    for x in range(adv):
        t = x / max(1, adv - 1)          # 0 left .. 1 right
        yc = r1 - t * (r1 - r0)          # y centre of slash at column x
        for dy in range(-(w // 2), w - w // 2):
            y = int(round(yc)) + dy
            if 0 <= y < H:
                ncols[x] |= (1 << y)
    # keep pixels outside the advance clean (defensive; cols beyond adv
    # must stay 0 so neighbours never overlap)
    for x in range(len(ncols)):
        if x >= adv:
            ncols[x] = 0
    glyphs[ord("0")] = (adv, ncols)
    out["glyphs"] = glyphs
    return out


def build_target(h: int, bold: bool, cache: dict) -> dict:
    def base(height: int, b: bool) -> dict:
        key = (height, b)
        if key not in cache:
            rel = BASES[height][1 if b else 0]
            cache[key] = load(rel)
        return cache[key]

    if h in (10, 15):
        f = base(h, bold)
    elif h == 20:
        f = add_row(base(19, bold))
    elif h == 25:
        f = add_row(base(24, bold))
    elif h == 30:
        f = double(base(15, bold))
    elif h == 35:
        f = add_row(double(base(17, bold)))
    elif h == 40:
        if (20, bold) not in cache:
            cache[(20, bold)] = build_target(20, bold, cache)
        f = double(cache[(20, bold)])
    else:
        raise ValueError(h)
    assert f["height"] == h, (h, f["height"])
    return slash_zero(f)


def to_fnt(font: dict) -> str:
    out = [f"2 {font['height']} {font['maxwidth']} 0 0"]
    out.append(" ".join(str(font["glyphs"][c][0]) for c in range(32, 256)))
    for c in range(32, 256):
        out.append(" ".join(str(v) for v in font["glyphs"][c][1]))
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    os.makedirs(OUT_DIR, exist_ok=True)
    cache: dict = {}
    for h in TARGETS:
        for bold in (False, True):
            stem = f"NSL-{'ClearBold' if bold else 'Clear'}-{h}"
            f = build_target(h, bold, cache)
            han.parse_font  # noqa - keep import used
            # validate through the real Pi parser before writing
            import tempfile
            with tempfile.NamedTemporaryFile("w", suffix=".Fnt", delete=False) as t:
                t.write(to_fnt(f))
                tmp = t.name
            try:
                parsed = han.parse_font(tmp)
            finally:
                os.unlink(tmp)
            cov = sum(1 for c in range(32, 127) if any(parsed["glyphs"][c][1]))
            with open(os.path.join(OUT_DIR, stem + ".Fnt"), "w") as fh:
                fh.write(to_fnt(f))
            print(f"wrote {stem} h={parsed['height']} mw={parsed['maxwidth']} cov={cov}/95")
