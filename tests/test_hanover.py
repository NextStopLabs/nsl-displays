import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi"))

from nsl_pi import hanover  # noqa: E402

FONTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "HANOVERFONTS")


def _files():
    return sorted(rel for _full, rel in hanover._iter_font_files(FONTS_DIR))


def test_all_hanover_fonts_parse():
    files = _files()
    assert len(files) >= 115, f"expected the shipped set, got {len(files)}"
    # everything lives in family/height groups now - nothing loose at top
    assert not [f for f in files if "/" not in f], "all fonts must be grouped in subfolders"
    for rel in files:
        f = hanover.parse_font(os.path.join(FONTS_DIR, rel))
        assert f["height"] > 0 and f["maxwidth"] > 0
        assert len(f["glyphs"]) == 224
        assert len(f["widths"]) == 224


def test_hanover_list_and_lookup():
    fonts = hanover.list_fonts(FONTS_DIR)
    assert len(fonts) >= 115
    ids = {f["id"] for f in fonts}
    assert "han-Hanover/07px/07x05-Condensed" in ids
    f = hanover.get_font("han-Hanover/07px/07x05-Condensed", FONTS_DIR)
    assert f["height"] == 7 and f["maxwidth"] == 5
    # plain stems still resolve to the grouped file (layouts saved pre-reorg)
    assert hanover.get_font("han-07x05-Condensed", FONTS_DIR)["id"] == f["id"]
    # 'A' renders as A: spot-check advance + a known lit row pattern
    adv, cols = f["glyphs"][ord("A")]
    assert adv == 3 and len(cols) == 5
    assert hanover.text_width(f, "BURTON") == sum(f["glyphs"][ord(c)][0] for c in "BURTON")


def test_hanover_render_deterministic(tmp_path):
    from PIL import Image
    f = hanover.get_font("han-Hanover/08px/08x06-Condensed", FONTS_DIR)
    a = Image.new("RGB", (240, 40), (0, 0, 0))
    hanover.draw_text(a, f, "100 BURTON", 0, 0)
    b = Image.new("RGB", (240, 40), (0, 0, 0))
    hanover.draw_text(b, f, "100 BURTON", 0, 0)
    assert list(a.getdata()) == list(b.getdata())
    assert sum(1 for px in a.getdata() if px[:3] != (0, 0, 0)) > 100
    # unknown code points fall back to '?' rather than crashing
    hanover.draw_text(b, f, "é☃", 0, 0)


def test_logo_and_movia_fonts_render():
    """Grouped families (LOGO, Movia) parse and render."""
    from PIL import Image
    for fid in ("han-LOGO/14px/14x-logo", "han-Movia/18px/18x-movia"):
        f = hanover.get_font(fid, FONTS_DIR)
        img = Image.new("RGB", (240, 40), (0, 0, 0))
        hanover.draw_text(img, f, "AB", 0, 0)
        assert f["height"] > 0 and f["maxwidth"] > 0
        assert sum(1 for px in img.getdata() if px[:3] != (0, 0, 0)) > 10


def test_hanover_layout_end_to_end():
    from nsl_pi.renderer import render_frame, autofit_layout
    lay = dict(autofit_layout(240, 40))
    for el in lay["elements"]:
        el["font"] = "han-Hanover/07px/07x05-Condensed"
    img = render_frame(lay, {"num": "100", "via": "Branston", "dest": "BURTON"}, now=0.0)
    assert img.size == (240, 40)
    assert sum(1 for px in img.getdata() if px[:3] != (0, 0, 0)) > 50


def test_scaled_render_doubles_size():
    from PIL import Image
    from nsl_pi import hanover
    from nsl_pi.renderer import render_frame, autofit_layout
    f = hanover.get_font("han-Hanover/19px/19x20-Arial-Bold")
    lay = dict(autofit_layout(240, 40))
    for el in lay["elements"]:
        el["font"] = "han-Hanover/19px/19x20-Arial-Bold"
        el["scale"] = 1  # normalize: current defaults carry scale 2 on num
        el["spacing"] = 0
    plain = render_frame(lay, {"num": "1", "via": "", "dest": "A"}, now=0.0)
    for el in lay["elements"]:
        el["scale"] = 2
    big = render_frame(lay, {"num": "1", "via": "", "dest": "A"}, now=0.0)
    assert big.size == (240, 40)
    n_plain = sum(1 for px in plain.getdata() if px[:3] != (0, 0, 0))
    n_big = sum(1 for px in big.getdata() if px[:3] != (0, 0, 0))
    assert n_big > n_plain * 2  # 2x scale ≈ 4x ink


def test_scale_validation():
    import uuid
    import pytest
    from nslprog import ProgramBuilder
    lay = dict(__import__("nsl_pi.renderer", fromlist=["autofit_layout"]).autofit_layout(240, 40))
    for el in lay["elements"]:
        el["font"] = "han-Hanover/07px/07x05-Condensed"
        el["scale"] = 99
    b = ProgramBuilder(program_id=str(uuid.uuid4()), program_name="S", px_width=240,
                       created_by="t", generator="t")
    f = b.add_display("front", 240, 40, 0)
    s = b.add_service("1", "", 0, None, None, None, "both")
    d = b.add_destination(s, "00000001", "A", "", "A", "1", 0, {})
    b.add_layout(d, f, lay)
    with pytest.raises(ValueError):
        b.build("/tmp/han-badscale.nslprog", 1, default_display_id=f)
    for el in lay["elements"]:
        el["scale"] = 2
    b2 = ProgramBuilder(program_id=str(uuid.uuid4()), program_name="S", px_width=240,
                        created_by="t", generator="t")
    f2 = b2.add_display("front", 240, 40, 0)
    s2 = b2.add_service("1", "", 0, None, None, None, "both")
    d2 = b2.add_destination(s2, "00000001", "A", "", "A", "1", 0, {})
    b2.add_layout(d2, f2, lay)
    b2.build("/tmp/han-scale2.nslprog", 1, default_display_id=f2)


def test_letter_spacing_widens_render():
    from nsl_pi.renderer import render_frame, autofit_layout
    lay = dict(autofit_layout(240, 40))
    for el in lay["elements"]:
        el["font"] = "han-Hanover/07px/07x05-Condensed"
    a = render_frame(lay, {"num": "100", "via": "", "dest": "AB"}, now=0.0)
    for el in lay["elements"]:
        el["spacing"] = 3
    b = render_frame(lay, {"num": "100", "via": "", "dest": "AB"}, now=0.0)
    na = sum(1 for px in a.getdata() if px[:3] != (0, 0, 0))
    nb = sum(1 for px in b.getdata() if px[:3] != (0, 0, 0))
    assert nb >= na  # wider tracking never loses ink
    from nsl_pi import hanover
    f = hanover.get_font("han-Hanover/07px/07x05-Condensed")
    assert hanover.text_width(f, "AB", 3) == hanover.text_width(f, "AB") + 6


def test_spacing_validation():
    import uuid
    import pytest
    from nslprog import ProgramBuilder
    lay = dict(__import__("nsl_pi.renderer", fromlist=["autofit_layout"]).autofit_layout(240, 40))
    for el in lay["elements"]:
        el["font"] = "han-Hanover/07px/07x05-Condensed"
        el["spacing"] = 99
    b = ProgramBuilder(program_id=str(uuid.uuid4()), program_name="S", px_width=240,
                       created_by="t", generator="t")
    f = b.add_display("front", 240, 40, 0)
    s = b.add_service("1", "", 0, None, None, None, "both")
    d = b.add_destination(s, "00000001", "A", "", "A", "1", 0, {})
    b.add_layout(d, f, lay)
    with pytest.raises(ValueError):
        b.build("/tmp/han-badspacing.nslprog", 1, default_display_id=f)


def test_autofit_hanover_defaults_render():
    """Fleet defaults must render with the real shipped .Fnt files (no fallback)."""
    import os
    os.environ["NSL_FONTS_DIR"] = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "HANOVERFONTS")
    from nsl_pi import hanover as _han
    from nsl_pi.renderer import autofit_layout, render_frame
    for fid in ("han-Hanover/19px/19x12-Bold", "han-Hanover/24px/24x23-Bold", "han-Hanover/16px/16x10-Narrow"):
        f = _han.get_font(fid)  # raises if the file is missing/broken
        assert f["height"] > 0
    for w, h in ((240, 40), (160, 40), (80, 40)):
        img = render_frame(autofit_layout(w, h),
                           {"num": "100", "via": "Branston", "dest": "BURTON"}, now=0.0)
        assert img.size == (w, h)
        assert sum(1 for px in img.getdata() if px[:3] != (0, 0, 0)) > 50
