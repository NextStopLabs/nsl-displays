import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.seed import demo_builder  # noqa: E402
from nslprog import check_file, content_hash_of_file, validate_file  # noqa: E402


def test_roundtrip_identical_hash(tmp_path):
    b1 = demo_builder()
    p1 = str(tmp_path / "a.nslprog")
    i1 = b1.build(p1, 1)
    b2 = demo_builder()
    p2 = str(tmp_path / "b.nslprog")
    i2 = b2.build(p2, 1)
    assert i1["content_hash"] == i2["content_hash"]
    assert content_hash_of_file(p1) == content_hash_of_file(p2)


def test_app_id_and_version(tmp_path):
    import sqlite3
    p = str(tmp_path / "v.nslprog")
    demo_builder().build(p, 3)
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    assert con.execute("PRAGMA application_id").fetchone()[0] == 0x4E534C50
    assert con.execute("PRAGMA user_version").fetchone()[0] == 1
    con.close()


def test_unsupported_version_refused(tmp_path):
    import sqlite3
    p = str(tmp_path / "v.nslprog")
    demo_builder().build(p, 1)
    con = sqlite3.connect(p)
    con.execute("PRAGMA user_version = 99")
    con.commit()
    con.close()
    res = check_file(p)
    assert not res.ok and any("format version" in e.message for e in res.errors)


def test_unknown_optional_json_ignored(tmp_path):
    import json
    import sqlite3
    p = str(tmp_path / "v.nslprog")
    demo_builder().build(p, 1)
    con = sqlite3.connect(p)
    row = con.execute("SELECT id, layout FROM layouts LIMIT 1").fetchone()
    lj = json.loads(row[1])
    lj["future_thing"] = {"nested": [1, 2, 3]}
    lj["elements"][0]["future_flag"] = True
    con.execute("UPDATE layouts SET layout=? WHERE id=?", (json.dumps(lj), row[0]))
    con.commit()
    con.close()
    res = validate_file(p, check_hash=False)
    assert res.ok, [e.message for e in res.errors]


def test_dup_code_blocked(tmp_path):
    from nslprog import ProgramBuilder
    b = ProgramBuilder(program_name="t")
    f = b.add_display("front", 240, 40, 0)
    s = b.add_service("1", position=0)
    d1 = b.add_destination(s, "10000001", "A", dest="A", position=0)
    b.add_stop(d1, 1, "Only", is_terminus=True)
    d2 = b.add_destination(s, "10000001", "B", dest="B", position=1)
    b.add_stop(d2, 1, "Only", is_terminus=True)
    try:
        b.build(str(tmp_path / "x.nslprog"), 1)
    except ValueError as e:
        assert "10000001" in str(e) or "duplicate" in str(e).lower() or "UNIQUE" in str(e)
    else:
        raise AssertionError("dup code should block publish")


def test_short_codes_build_and_validate(tmp_path):
    from nslprog import ProgramBuilder
    from nslprog import validate_file
    b = ProgramBuilder(program_name="t")
    b.add_display("front", 240, 40, 0)
    s = b.add_service("1", position=0)
    for i, code in enumerate(["40101", "12105", "8070001", "4"]):
        d = b.add_destination(s, code, f"D{i}", dest=f"D{i}", position=i)
        b.add_stop(d, 1, "Only", is_terminus=True)
    p = str(tmp_path / "short.nslprog")
    b.build(p, 1)
    assert validate_file(p).ok
    # 9 digits and non-digits still blocked
    for bad in ["123456789", "12A45", ""]:
        b2 = ProgramBuilder(program_name="t")
        b2.add_display("front", 240, 40, 0)
        s2 = b2.add_service("1", position=0)
        d = b2.add_destination(s2, bad, "Bad", dest="BAD", position=0)
        b2.add_stop(d, 1, "Only", is_terminus=True)
        try:
            b2.build(str(tmp_path / "bad.nslprog"), 1)
        except ValueError:
            pass
        else:
            raise AssertionError(f"bad code {bad!r} should block publish")


def test_stop_gap_and_terminus_rules(tmp_path):
    import sqlite3
    p = str(tmp_path / "v.nslprog")
    demo_builder().build(p, 1)
    con = sqlite3.connect(p)
    dest = con.execute("SELECT id FROM destinations LIMIT 1").fetchone()[0]
    con.execute("DELETE FROM stops WHERE destination_id=? AND position=2", (dest,))
    con.commit()
    con.close()
    res = validate_file(p, check_hash=False)
    assert any(e.code == "stop_gap" for e in res.errors)


def test_missing_audio_error_and_warnings(tmp_path):
    import sqlite3
    p = str(tmp_path / "v.nslprog")
    demo_builder().build(p, 1)
    con = sqlite3.connect(p)
    con.execute("DELETE FROM audio WHERE hash=(SELECT audio FROM stops LIMIT 1)")
    con.commit()
    con.close()
    res = validate_file(p, check_hash=False)
    assert any(e.code == "missing_audio" for e in res.errors)


def test_layout_overflow_override_flag(tmp_path):
    import json
    import sqlite3
    p = str(tmp_path / "v.nslprog")
    demo_builder().build(p, 1)
    con = sqlite3.connect(p)
    row = con.execute("SELECT id, layout FROM layouts LIMIT 1").fetchone()
    lj = json.loads(row[1])
    # push the first element partly off the right edge
    lj["elements"][0]["x"] = 230
    lj["elements"][0]["w"] = 240
    con.execute("UPDATE layouts SET layout=? WHERE id=?", (json.dumps(lj), row[0]))
    con.commit()
    con.close()
    # overflow is a warning, never a build failure (renderers clip it)
    res = validate_file(p, check_hash=False)
    assert res.ok, [e.message for e in res.errors]
    assert any(e.code == "layout_overflow" for e in res.warnings)
    # the explicit flag keeps working and changes nothing
    con = sqlite3.connect(p)
    lj["allow_overflow"] = True
    con.execute("UPDATE layouts SET layout=? WHERE id=?", (json.dumps(lj), row[0]))
    con.commit()
    con.close()
    res = validate_file(p, check_hash=False)
    assert res.ok, [e.message for e in res.errors]
    assert any(e.code == "layout_overflow" for e in res.warnings)


def test_rescale_layout_moves_elements_inside():
    import json
    from nslprog.layouts import layout_overflows, rescale_layout
    lj = {"schema": 1, "width": 160, "height": 40, "background": "#000000", "page_seconds": 3,
          "elements": [{"type": "field", "field": "num", "x": 0, "y": 0, "w": 40, "h": 40}],
          "page_elements": {"2": [{"type": "field", "field": "dest", "x": 40, "y": 0, "w": 120, "h": 40}]}}
    assert layout_overflows(lj, 120, 32) == ["default, element #1", "page 2, element #1"]
    rescale_layout(lj, 120, 32)
    assert (lj["width"], lj["height"]) == (120, 32)
    assert layout_overflows(lj, 120, 32) == []
    # already-fitting layouts are untouched
    before = json.dumps(lj, sort_keys=True)
    rescale_layout(lj, 120, 32)
    assert json.dumps(lj, sort_keys=True) == before


def test_page_seconds_build_and_validate(tmp_path):
    """Per-page seconds ride along in the bundle; out-of-range values fail validation."""
    from nslprog import ProgramBuilder
    from nslprog import validate_file
    b = ProgramBuilder(program_name="t")
    b.add_display("front", 240, 40, 0)
    s = b.add_service("1", position=0)
    d = b.add_destination(s, "00000001", "A", dest="A", position=0)
    b.add_stop(d, 1, "Only", is_terminus=True)
    b.add_destination_page(d, 1, via="", dest="A")
    b.add_destination_page(d, 2, via="", dest="B", seconds=1)
    p = str(tmp_path / "secs.nslprog")
    b.build(p, 1)
    assert validate_file(p).ok
    import sqlite3
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    got = [r[0] for r in con.execute("SELECT seconds FROM destination_pages ORDER BY position")]
    con.close()
    assert got == [None, 1.0], got
    b2 = ProgramBuilder(program_name="t")
    b2.add_display("front", 240, 40, 0)
    s2 = b2.add_service("1", position=0)
    d2 = b2.add_destination(s2, "00000001", "A", dest="A", position=0)
    b2.add_stop(d2, 1, "Only", is_terminus=True)
    b2.add_destination_page(d2, 1, via="", dest="A", seconds=0.1)
    try:
        b2.build(str(tmp_path / "badsecs.nslprog"), 1)
    except ValueError as e:
        assert "seconds" in str(e).lower()
    else:
        raise AssertionError("out-of-range page seconds should block publish")
    # validate_file flags it too on a hand-edited bundle
    import shutil
    import sqlite3
    p3 = str(tmp_path / "edited.nslprog")
    shutil.copy(p, p3)
    con = sqlite3.connect(p3)
    con.execute("UPDATE destination_pages SET seconds=999 WHERE position=2")
    con.commit()
    con.close()
    res = validate_file(p3)
    assert not res.ok and any("page_seconds" in e.code for e in res.errors), [e.code for e in res.errors]


def test_settings_table_roundtrip_and_hash(tmp_path):
    import json
    import sqlite3

    from nslprog import ProgramBuilder

    def _mk(af):
        b = ProgramBuilder(program_name="t")
        b.add_display("front", 240, 40, 0)
        s = b.add_service("1", position=0)
        b.add_destination(s, "00000001", "A", dest="A", position=0)
        if af:
            b.add_setting("autofit_defaults", json.dumps(af))
        return b

    p = str(tmp_path / "s.nslprog")
    _mk({"spacing": 2, "num_font": "han-Hanover/19px/19x12-Bold-x2"}).build(p, 1)
    assert check_file(p).ok
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    rows = dict(con.execute("SELECT key, value FROM settings").fetchall())
    con.close()
    assert rows == {"autofit_defaults": '{"spacing": 2, "num_font": "han-Hanover/19px/19x12-Bold-x2"}'}
    # settings are hashed content: changing them must change the content hash,
    # so republishing after a defaults edit produces a real new version
    h1 = content_hash_of_file(p)
    p2 = str(tmp_path / "s2.nslprog")
    _mk({"spacing": 3, "num_font": "han-Hanover/19px/19x12-Bold-x2"}).build(p2, 1)
    h2 = content_hash_of_file(p2)
    assert h1 != h2
    # no settings = no rows, hash unaffected vs a bundle with an empty table
    p3 = str(tmp_path / "s3.nslprog")
    _mk(None).build(p3, 1)
    assert check_file(p3).ok
    con = sqlite3.connect(f"file:{p3}?mode=ro", uri=True)
    assert con.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0
    con.close()
