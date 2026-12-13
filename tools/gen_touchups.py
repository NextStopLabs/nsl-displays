"""One-shot generator: even diagonal edges for 1/4/7 + review output.

For each target glyph the diagonal span in every zone row is rebuilt as a
solid run between Bresenham-evened edges derived from the glyph's own
endpoints (design preserved, execution cleaned). Dx >= stem-left is never
touched, so stems/counters stay bit-identical. Prints AFTER grids for
human review; run again with --write to emit tools/orkney_touchups.py.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from pi.nsl_pi import hanover as han  # noqa: E402

OUT = os.path.join(HERE, "orkney_touchups.py")

TARGETS_1 = [(s, h) for s in ("bold", "reg", "narrow")
             for h in (12, 15, 20, 25, 30, 35, 40)]
TARGETS_4 = [(s, h) for s in ("bold", "reg", "narrow")
             for h in (10, 12, 15, 20, 25, 30, 35, 40)]
TARGETS_7 = ([(s, h) for s in ("bold",) for h in (10, 12, 15)] +
             [(s, h) for s in ("bold", "reg", "narrow") for h in (25, 30, 35)] +
             [("reg", 40), ("bold", 40)] +
             [("reg", 12), ("narrow", 25)])

TARGETS_N = [(s, h) for s in ("bold", "reg", "narrow")
              for h in (10, 12, 15, 20, 25, 30, 35, 40)]

# Verified-by-eye single-pixel curve fills: (style, h, code) -> [(dx, r)]
# (empty: the two candidates examined turned out to be genuine counter
# notches, open to the background - filling them would close real counters,
# so they were reverted. This hook stays for future verified fills.)
EXTRA_FILLS = {}

# Verified-by-eye single-pixel removals (dangling spur tips on 'r'
# shoulders): (style, h, code) -> [(dx, r)]
MANUAL_CUTS = {
    ("bold", 35, 114): [(13, 13)],
    ("bold", 20, 114): [(7, 8)],
    ("reg", 40, 114): [(15, 15)],
    ("narrow", 25, 114): [(4, 7)],
}


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if n == 0:
        return 0
    if n % 2:
        return xs[n // 2]
    return (xs[n // 2 - 1] + xs[n // 2]) / 2


def fit_edge(pts):
    """Theil-Sen robust line fit: median slope, median intercept.

    Outlier rows (holes/lumps) are outvoted by the clean majority, so
    ragged rows can't drag the edge off the design line.
    """
    pts = list(pts)
    if len(pts) < 2:
        x = pts[0][1] if pts else 0
        return 0.0, float(x)
    slopes = []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            (r1, x1), (r2, x2) = pts[i], pts[j]
            if r2 != r1:
                slopes.append((x2 - x1) / (r2 - r1))
    m = median(slopes) if slopes else 0.0
    return m, median([x - m * r for r, x in pts])


def glyph_grid(style, h, code):
    f = han.get_font(f"han-NSL/{h}px/NSL-{style}-{h}")
    adv, cols = f["glyphs"][code]
    H = f["height"]
    grid = [[1 if (cols[dx] >> r) & 1 else 0 for dx in range(adv)]
            for r in range(H)]
    return H, adv, grid


def show(grid):
    return ["".join('#' if c else '.' for c in row) for row in grid]


def left_run(grid, adv, r):
    """(le, re) of the ink run containing the row's leftmost ink."""
    xs = [dx for dx in range(adv) if grid[r][dx]]
    if not xs:
        return None
    le = min(xs)
    xset = set(xs)
    re = le
    while re + 1 in xset:
        re += 1
    return le, re


def stem_left(grid, adv, H):
    rows = [r for r in range(H) if any(grid[r])]
    bot = [dx for dx in range(adv) if grid[rows[-1]][dx]]
    return min(bot)


def even_span(grid, adv, zone, lo=0, hi=None):
    """Rebuild each zone row as solid [le_ideal..re_ideal].

    Edges are Theil-Sen fits through the band's own runs, so hole/lump
    rows can't drag them off the design line; the right edge additionally
    never drops below the local run width. Only columns lo..hi are
    touched (stems/counters outside stay bit-identical).
    """
    new = [row[:] for row in grid]
    runs = {}
    for r in zone:
        run = left_run(grid, adv, r)
        if run is not None:
            runs[r] = run
    if len(runs) < 2:
        return new
    if hi is None:
        hi = adv - 1
    mle, ble = fit_edge([(r, v[0]) for r, v in runs.items()])
    mre, bre = fit_edge([(r, v[1]) for r, v in runs.items()])
    for r in zone:
        if r not in runs:
            continue
        elo = round(mle * r + ble)
        wloc = median([runs[rr][1] - runs[rr][0] + 1
                      for rr in (r - 1, r, r + 1) if rr in runs])
        ehi = max(round(mre * r + bre), elo + wloc - 1)
        for dx in range(adv):
            if dx < lo or dx > hi:
                continue
            new[r][dx] = 1 if elo <= dx <= ehi else 0
    return new


def even_1(style, h):
    H, adv, grid = glyph_grid(style, h, 49)
    s0 = stem_left(grid, adv, H)
    rows = [r for r in range(H) if any(grid[r])]
    zone = [r for r in range(rows[0], H)
            if left_run(grid, adv, r) is not None and
            left_run(grid, adv, r)[0] < s0]
    if not zone:
        return H, adv, grid, [row[:] for row in grid]
    return H, adv, grid, even_span(grid, adv, zone, 0, s0 - 1)


def even_4(style, h):
    H, adv, grid = glyph_grid(style, h, 52)
    s0 = stem_left(grid, adv, H)
    cross_first = min((r for r in range(H)
                       if sum(grid[r]) >= 0.8 * adv and r > H // 3),
                      default=H)
    rows = [r for r in range(H) if any(grid[r])]
    zone = [r for r in range(rows[0], cross_first)
            if left_run(grid, adv, r) is not None and
            left_run(grid, adv, r)[0] < s0]
    if len(zone) < 2:
        return H, adv, grid, [row[:] for row in grid]
    return H, adv, grid, even_span(grid, adv, zone, 0, s0 - 1)


def even_7(style, h):
    H, adv, grid = glyph_grid(style, h, 55)
    rows = [r for r in range(H) if any(grid[r])]
    r = rows[0]
    while r < H and sum(grid[r]) >= 0.7 * adv:
        r += 1
    zone = [rr for rr in range(r, H) if any(grid[rr])]
    if len(zone) < 2:
        return H, adv, grid, [row[:] for row in grid]
    return H, adv, grid, even_span(grid, adv, zone)


def even_N(style, h):
    """Diagonal of 'N': solid span between evened band edges.

    Zone = rows where the diagonal runs free between the two stems
    (three separate ink runs). Only columns strictly between the stems
    are touched.
    """
    H, adv, grid = glyph_grid(style, h, 78)
    rows = [r for r in range(H) if any(grid[r])]
    top = [dx for dx in range(adv) if grid[rows[0]][dx]]
    bot = [dx for dx in range(adv) if grid[rows[-1]][dx]]
    runs = {}
    zone = []
    for r in rows:
        xs = [dx for dx in range(adv) if grid[r][dx]]
        xset = set(xs)
        parts = []
        d = min(xs)
        while d <= max(xs):
            if d in xset:
                e = d
                while e + 1 in xset:
                    e += 1
                parts.append((d, e))
                d = e + 1
            else:
                d += 1
        if len(parts) >= 3:
            zone.append(r)
            runs[r] = parts[1]
    if len(zone) < 2:
        return H, adv, grid, [row[:] for row in grid]
    # stem bounds from merged rows outside the zone: the left stem is the
    # first run of the last ink row, the right stem the last run of the
    # first ink row (the diagonal joins both, so these rows have 2 runs).
    def _runs(r):
        xs = [dx for dx in range(adv) if grid[r][dx]]
        xset = set(xs)
        parts = []
        d = min(xs)
        while d <= max(xs):
            if d in xset:
                e = d
                while e + 1 in xset:
                    e += 1
                parts.append((d, e))
                d = e + 1
            else:
                d += 1
        return parts
    loB = _runs(rows[-1])[0][1] + 1
    hiB = _runs(rows[0])[-1][0] - 1
    new = [row[:] for row in grid]
    pts_le = [(r, runs[r][0]) for r in zone]
    pts_re = [(r, runs[r][1]) for r in zone]
    mle, ble = fit_edge(pts_le)
    mre, bre = fit_edge(pts_re)
    widths = {r: runs[r][1] - runs[r][0] + 1 for r in zone}
    for r in zone:
        elo = round(mle * r + ble)
        wloc = median([widths[rr] for rr in (r - 1, r, r + 1)
                       if rr in widths])
        ehi = max(round(mre * r + bre), elo + wloc - 1)
        for dx in range(adv):
            if dx < loB or dx > hiB:
                continue
            new[r][dx] = 1 if elo <= dx <= ehi else 0
    return H, adv, grid, new


def main(write=False):
    patches = {}
    jobs = ([("1", 49, even_1, TARGETS_1),
             ("4", 52, even_4, TARGETS_4),
             ("7", 55, even_7, TARGETS_7),
             ("N", 78, even_N, TARGETS_N)])
    for name, code, fn, targets in jobs:
        for style, h in targets:
            H, adv, old, new = fn(style, h)
            for dx, r in EXTRA_FILLS.get((style, h, code), []):
                if 0 <= dx < adv and 0 <= r < H:
                    new[r][dx] = 1
            for dx, r in MANUAL_CUTS.get((style, h, code), []):
                if 0 <= dx < adv and 0 <= r < H:
                    new[r][dx] = 0
            diff = sum(1 for r in range(H) for dx in range(adv)
                       if old[r][dx] != new[r][dx])
            print(f"## {name} {style}-{h} adv={adv} changed={diff}")
            for row in show(new):
                print(row)
            if diff:
                patches[(style, h, code)] = (adv, show(new))
    # manual pixels for codes not covered by even_* sets
    for (style, h, code), fills in EXTRA_FILLS.items():
        if (style, h, code) in patches:
            continue
        H, adv, grid = glyph_grid(style, h, code)
        new = [row[:] for row in grid]
        for dx, r in fills:
            new[r][dx] = 1
        patches[(style, h, code)] = (adv, show(new))
        print(f"## manual-fill {style}-{h} {chr(code)} adv={adv}")
        for row in show(new):
            print(row)
    for (style, h, code), cuts in MANUAL_CUTS.items():
        if (style, h, code) in patches:
            continue
        H, adv, grid = glyph_grid(style, h, code)
        new = [row[:] for row in grid]
        for dx, r in cuts:
            new[r][dx] = 0
        patches[(style, h, code)] = (adv, show(new))
        print(f"## manual-cut {style}-{h} {chr(code)} adv={adv}")
        for row in show(new):
            print(row)
    if write:
        with open(OUT, "w") as fh:
            fh.write('"""Hand-reviewed bitmap touch-ups for the Orkney .Fnt cut.\n'
                     '\n'
                     'Generated by tools/gen_touchups.py (evened diagonals for\n'
                     '1/4/7 plus verified single-pixel curve fixes), reviewed\n'
                     'glyph by glyph. Applied by the build AFTER raster, cleanup,\n'
                     'symmetry and squish, so manual work survives rebuilds.\n'
                     'Edit cells directly here: "#" = ink, "." = empty.\n'
                     '\n'
                     'PATCHES[(style, height, code)] = {"adv": int, "rows": [...]}\n'
                     'rows run top-to-bottom and must be exactly H strings;\n'
                     'width must be <= the font maxwidth (the build widens the\n'
                     'font if a patch needs it).\n'
                     '"""\n'
                     'PATCHES = {\n')
            for (style, h, code), (adv, rows) in sorted(patches.items()):
                fh.write(f"    ({style!r}, {h}, {code}): "
                         f"{{'adv': {adv}, 'rows': [\n")
                for row in rows:
                    fh.write(f"        {row!r},\n")
                fh.write("    ]},\n")
            fh.write("}\n")
        print(f"wrote {OUT} ({len(patches)} patches)")


if __name__ == "__main__":
    main(write="--write" in sys.argv)
