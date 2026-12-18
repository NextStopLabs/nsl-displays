#!/usr/bin/env python3
"""Link legacy flat .Fnt files to the current grouped font tree.

Old destination files reference fonts by their old flat names
(``han-1912B3E1``, ``han-LOGO19``, ``han-johnston100-15``), but the
shipped tree is grouped (``Hanover/19px/19x12-Bold``). This tool reads
the old files (wherever they still live - typically loose in the root of
``HANOVERFONTS/`` on an existing install), matches each one against the
grouped fonts glyph-for-glyph, and writes the links into
``aliases.json`` so ``pi/nsl_pi/hanover.get_font`` resolves the old ids
for every renderer.

    python3 tools/link_old_fonts.py                    # scan, report, write
    python3 tools/link_old_fonts.py --old-dir /old     # old files elsewhere
    python3 tools/link_old_fonts.py --dry-run          # report only
    python3 tools/link_old_fonts.py --fuzzy 0.9        # also link near matches

Matching is exact glyph equality (advance widths + bitmaps, codes 32-126)
wherever possible: a perfect match means "same font, renamed". Old files
that match nothing (test remnants, fonts never reorganised) are left
alone and keep resolving by basename as before.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi"))

from nsl_pi import hanover  # noqa: E402


def _glyph_sig(font: dict) -> list:
    """Comparable per-glyph tuples for the printable ASCII range."""
    return [(font["glyphs"][c][0], tuple(font["glyphs"][c][1])) for c in range(32, 127)]


def _similarity(a: list, b: list) -> float:
    same = sum(1 for x, y in zip(a, b) if x == y)
    return same / len(a)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fonts-dir", help="grouped font tree (default: the active fonts dir)")
    ap.add_argument("--old-dir", help="directory holding the legacy flat files "
                                      "(default: the fonts dir root itself)")
    ap.add_argument("--out", help="aliases.json to write (default: <fonts dir>/aliases.json)")
    ap.add_argument("--fuzzy", type=float, default=None, metavar="0..1",
                    help="also link best matches at or above this similarity "
                         "(exact matches are always linked)")
    ap.add_argument("--dry-run", action="store_true", help="report without writing")
    args = ap.parse_args()

    fonts_dir = args.fonts_dir or hanover.fonts_dir()
    old_dir = args.old_dir or fonts_dir
    if not os.path.isdir(fonts_dir):
        print(f"fonts dir not found: {fonts_dir}", file=sys.stderr)
        return 1
    if not os.path.isdir(old_dir):
        print(f"old-font dir not found: {old_dir}", file=sys.stderr)
        return 1

    # grouped candidates = every .Fnt under the fonts dir, keyed by glyphs.
    # Old files loose in the same tree's root are excluded from candidates.
    candidates: list[tuple[str, dict, list]] = []
    for full, rel in hanover._iter_font_files(fonts_dir):
        if old_dir == fonts_dir and "/" not in rel.replace(os.sep, "/"):
            continue  # the legacy flat files themselves
        try:
            f = hanover.parse_font(full)
        except Exception:
            continue
        fid = "han-" + os.path.splitext(rel.replace(os.sep, "/"))[0]
        candidates.append((fid, f, _glyph_sig(f)))

    # legacy files to link (when --old-dir is the fonts dir itself, the
    # loose .Fnt files in its root are the legacy collection)
    olds: list[tuple[str, dict, list]] = []
    for fn in sorted(os.listdir(old_dir)):
        if not fn.endswith(".Fnt") or not os.path.isfile(os.path.join(old_dir, fn)):
            continue
        full = os.path.join(old_dir, fn)
        try:
            f = hanover.parse_font(full)
        except Exception:
            continue
        olds.append(("han-" + os.path.splitext(fn)[0], f, _glyph_sig(f)))

    if not olds:
        print("no legacy .Fnt files found to link")
        if old_dir == fonts_dir:
            print("(loose .Fnt files in the root of the fonts dir are treated "
                  "as legacy - or pass --old-dir)")
        return 0
    if not candidates:
        print("no grouped fonts found to match against", file=sys.stderr)
        return 1

    out_path = args.out or os.path.join(fonts_dir, "aliases.json")
    merged: dict[str, str] = {}
    try:
        with open(out_path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            merged = {k: v for k, v in data.items() if not str(k).startswith("_")}
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"could not read {out_path}: {e}", file=sys.stderr)

    exact = fuzzy = unmatched = 0
    print(f"{'legacy id':<28}{'linked to':<44}match")
    for old_id, _f, sig in olds:
        best_id, best_score = None, -1.0
        for fid, _cf, csig in candidates:
            if abs(_f["height"] - _cf["height"]) > 1:
                continue  # quick reject: different font size
            s = _similarity(sig, csig)
            if s > best_score:
                best_id, best_score = fid, s
        if best_score >= 1.0:
            merged[old_id] = best_id
            exact += 1
            print(f"{old_id:<28}{best_id:<44}exact")
        elif args.fuzzy is not None and best_score >= args.fuzzy and best_id:
            merged[old_id] = best_id
            fuzzy += 1
            print(f"{old_id:<28}{best_id:<44}{best_score * 100:.1f}% (fuzzy)")
        else:
            unmatched += 1
            note = f"{best_score * 100:.1f}% best" if best_id else "none"
            print(f"{old_id:<28}{'-':<44}{note}")

    print(f"\n{exact} exact, {fuzzy} fuzzy, {unmatched} unmatched "
          f"(of {len(olds)} legacy files, {len(candidates)} grouped candidates)")
    if unmatched:
        print("unmatched files stay where they are and keep resolving by "
              "basename; nothing is moved or deleted.")
    if args.dry_run:
        print("(dry run - nothing written)")
        return 0

    merged["_about"] = ("Links legacy flat font ids to the grouped tree. "
                        "Generated by tools/link_old_fonts.py; regenerate there "
                        "after reorganising fonts.")
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, out_path)
    hanover.invalidate_aliases(fonts_dir)
    hanover._names_cache.pop(fonts_dir, None)
    print(f"wrote {out_path} ({len(merged) - 1} links)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
