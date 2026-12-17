import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.seed import demo_builder  # noqa: E402
from pi.nsl_pi.core import Core  # noqa: E402
from pi.nsl_pi.store import init_controller_db  # noqa: E402


def _core(tmp_path):
    base = str(tmp_path / "nsl")
    os.makedirs(base, exist_ok=True)
    db = os.path.join(base, "controller.db")
    init_controller_db(db)
    prog = os.path.join(base, "programs")
    p = str(tmp_path / "seed.nslprog")
    demo_builder().build(p, 1)
    import shutil
    pid = __import__("nslprog").read_meta(p)["program_id"]
    dest = os.path.join(prog, pid, "1.nslprog")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copy(p, dest)
    import sqlite3
    con = sqlite3.connect(db)
    import datetime
    con.execute("INSERT OR REPLACE INTO installed_programs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pid, 1, "Burton routes", "x", "y", dest, 10, "active", "portal",
                 datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), None))
    con.commit()
    con.close()
    return Core(db, prog), pid


def test_browse_has_no_duplicate_services(tmp_path):
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    svcs = c.browse()["services"]
    assert svcs, "seed program should have services"
    assert len(svcs) == len({s["id"] for s in svcs}), [s["id"] for s in svcs]


def test_announcement_composition_normal_and_terminus(tmp_path):
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    c.select_code("10000001", source="test")
    clips = c.announcement_clips("next")
    assert len(clips) == 2  # next + stop (stop1 not terminus)
    c.stop_step(2, source="test")  # to terminus stop 3
    clips = c.announcement_clips("next")
    assert len(clips) == 3  # + last_stop suffix (mode both)
    clips_a = c.announcement_clips("approaching")
    assert len(clips_a) == 3


def test_override_lifetime(tmp_path):
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    c.select_code("10000001", source="test")
    c.apply_override("DO NOT BOARD", source="test")
    # survives replay/announcement query (no clearing side effect)
    c.announcement_clips("next")
    assert c.state()["override_text"] == "DO NOT BOARD"
    # survives activation of new version on SAME stop
    st = c.state()
    c.activate_version(pid, 1, source="test")
    assert c.state()["override_text"] == "DO NOT BOARD"
    # clears on stop change (stop 1 has no saved override)
    c.stop_step(1, source="test")
    assert c.state()["override_text"] is None
    # stop with saved override activates it
    c.stop_step(1, source="test")  # -> terminus with TERMINATING BUS
    assert c.state()["override_text"] == "TERMINATING BUS"
    # clears on new destination
    c.select_code("10000002", source="test")
    assert c.state()["override_text"] is None
    # manual clear
    c.apply_override("X", source="test")
    c.clear_override(source="test")
    assert c.state()["override_text"] is None


def test_state_carryover_missing_destination(tmp_path):
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    c.select_code("10000002", source="test")
    # simulate upgrade where destination gone: activate different program id falls back to first stop
    c.activate_version(pid, 1, source="test")
    assert c.state()["destination_id"] is not None


def test_invalid_code_changes_nothing(tmp_path):
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    c.select_code("10000001", source="test")
    before = c.state()["destination_id"]
    try:
        c.select_code("99999999", source="test")
    except ValueError:
        pass
    assert c.state()["destination_id"] == before


def _core_two_services(tmp_path):
    """Program with non-numeric service numbers: rail (#1) + X1 (#2)."""
    import sqlite3
    from nslprog import ProgramBuilder
    base = str(tmp_path / "nsl2")
    os.makedirs(base, exist_ok=True)
    db = os.path.join(base, "controller.db")
    init_controller_db(db)
    prog = os.path.join(base, "programs")
    b = ProgramBuilder(program_id="prog-rail", program_name="Rail + X1")
    b.add_display("front", 240, 40, 0)
    s1 = b.add_service("rail", "Rail replacement", 0)
    s2 = b.add_service("X1", "Express", 1)
    d1 = b.add_destination(s1, "90000001", "Station A", "Via", "STATION A", None, 0)
    b.add_stop(d1, 1, "Stop A1")
    d2 = b.add_destination(s2, "90000002", "Town", "", "TOWN", None, 0)
    d3 = b.add_destination(s2, "90000003", "City", "", "CITY", None, 1)
    b.add_stop(d2, 1, "Stop X1")
    b.add_stop(d3, 1, "Stop X2")
    p = str(tmp_path / "two.nslprog")
    b.build(p, 1)
    dest = os.path.join(prog, "prog-rail", "1.nslprog")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    import shutil
    shutil.copy(p, dest)
    con = sqlite3.connect(db)
    import datetime
    con.execute("INSERT OR REPLACE INTO installed_programs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("prog-rail", 1, "Rail + X1", "x", "y", dest, 10, "active", "portal",
                 datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), None))
    con.commit()
    con.close()
    return Core(db, prog)


def test_service_destination_select(tmp_path):
    # seed: service "100" (#1) -> [Burton (idx 1), Lichfield (idx 2)]
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    st = c.select_service_destination(1, 2, source="test")
    assert st["service_id"] is not None
    dest = c.display_snapshot()["destination"]
    assert dest["name"] == "Lichfield"
    assert st["stop_id"] is not None  # reset to stop 1
    # override cleared like select_code
    c.apply_override("HELD", source="test")
    c.select_service_destination("0001", "0001", source="test")  # zero-filled strings
    assert c.state()["override_text"] is None
    assert c.display_snapshot()["destination"]["name"] == "Burton"


def test_service_destination_non_numeric_services(tmp_path):
    # services rail (#1) and X1 (#2) can't be typed by number: index works
    c = _core_two_services(tmp_path)
    c.select_program("prog-rail", source="test")
    assert c.count_services() == 2
    c.select_service_destination(2, 2, source="test")
    snap = c.display_snapshot()
    assert snap["service"]["number"] == "X1"
    assert snap["destination"]["name"] == "City"
    c.select_service_destination(1, 1, source="test")
    snap = c.display_snapshot()
    assert snap["service"]["number"] == "rail"
    assert snap["destination"]["name"] == "Station A"
    # legacy number fallback still resolves
    c.select_service_destination("X1", 1, source="test")
    assert c.display_snapshot()["destination"]["name"] == "Town"


def test_service_destination_invalid(tmp_path):
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    c.select_service_destination(1, 1, source="test")
    before = c.state()["destination_id"]
    for bad in ((99, 1), (1, 0), (1, 99), (1, "0000"),
                (1, "xx"), (0, 1), ("", 1), ("nosuch", 1)):
        try:
            c.select_service_destination(*bad, source="test")
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for {bad}")
    assert c.state()["destination_id"] == before


def test_apply_command_service_destination(tmp_path):
    c, pid = _core(tmp_path)
    c.apply_command({"command": "select_program", "program_id": pid}, source="test")
    c.apply_command({"command": "service_destination", "service_index": 1,
                     "dest_index": "0002"}, source="test")
    assert c.display_snapshot()["destination"]["name"] == "Lichfield"
    try:
        c.apply_command({"command": "service_destination", "service_index": 1,
                         "dest_index": 9}, source="test")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for bad index")


def test_apply_command_dispatch(tmp_path):
    c, pid = _core(tmp_path)
    c.apply_command({"command": "select_program", "program_id": pid}, source="test")
    c.apply_command({"command": "select_code", "code": "10000001"}, source="test")
    assert c.state()["destination_id"] is not None
    c.apply_command({"command": "stop_next"}, source="test")
    c.apply_command({"command": "override_apply", "text": "HELD"}, source="test")
    assert c.state()["override_text"] == "HELD"
    c.apply_command({"command": "override_clear"}, source="test")
    assert not c.state()["override_text"]
    for bad in ({"command": "select_code", "code": "00000000"},
                {"command": "bogus"}, {}):
        try:
            c.apply_command(bad, source="test")
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected ValueError for {bad}")


def test_override_visible_without_program(tmp_path):
    c, _ = _core(tmp_path)
    assert c.state()["program_id"] is None
    c.apply_override("TEST", source="test")
    snap = c.display_snapshot()
    assert snap["override"] == "TEST"
    from pi.nsl_pi.renderer import autofit_layout, render_frame
    img = render_frame(autofit_layout(240, 40), snap["fields"], snap["override"] or "")
    assert any(px[:3] != (0, 0, 0) for px in img.getdata())


def test_apply_command_aliases_and_string_payload(tmp_path):
    c, pid = _core(tmp_path)
    c.apply_command('{"command": "program_select", "program_id": "%s"}' % pid, source="test")
    c.apply_command({"command": "destination_code", "code": "10000001"}, source="test")
    assert c.state()["destination_id"] is not None


def test_snapshot_missing_bundle_keeps_override(tmp_path):
    c, pid = _core(tmp_path)
    c.apply_command({"command": "select_program", "program_id": pid}, source="test")
    c.apply_override("HELD", source="test")
    import os as _os
    _os.remove(_os.path.join(str(tmp_path / "nsl"), "programs", pid, "1.nslprog"))
    snap = c.display_snapshot()
    assert snap["override"] == "HELD"
    assert snap["fields"] == {}


def test_snapshot_layouts_keyed_by_display_name(tmp_path):
    c, pid = _core(tmp_path)
    c.apply_command({"command": "select_program", "program_id": pid}, source="test")
    c.apply_command({"command": "select_code", "code": "10000001"}, source="test")
    snap = c.display_snapshot()
    assert set(snap["layouts"]) >= {"front", "side", "rear"}


def test_autofit_default_matches_spec(tmp_path):
    from pi.nsl_pi.renderer import autofit_layout
    lay = autofit_layout(240, 40)
    els = {e["field"]: e for e in lay["elements"]}
    assert set(els) == {"num", "dest", "via"}
    assert (els["num"]["x"], els["num"]["y"], els["num"]["w"], els["num"]["h"]) == (0, 0, 70, 40)
    assert (els["dest"]["x"], els["dest"]["y"], els["dest"]["w"], els["dest"]["h"]) == (70, 0, 170, 25)
    assert (els["via"]["x"], els["via"]["y"], els["via"]["w"], els["via"]["h"]) == (70, 25, 170, 15)
    assert els["num"]["font"] == "han-Hanover/19px/19x12-Bold-x2" and els["dest"]["font"] == "han-Hanover/24px/24x23-Bold" and els["via"]["font"] == "han-Hanover/16px/16x10-Narrow"
    assert all(e["spacing"] == 1 for e in els.values())
    assert els["num"]["scale"] == 1 and els["dest"]["scale"] == 1 and els["via"]["scale"] == 1
    assert all(e["align"] == "centre" and e["valign"] == "middle" for e in els.values())
    # geometry scales proportionally to other board sizes
    lay160 = autofit_layout(160, 40)
    els160 = {e["field"]: e for e in lay160["elements"]}
    assert els160["num"]["w"] == round(160 * 70 / 240)
    assert els160["num"]["font"] == "han-Hanover/19px/19x12-Bold-x2"


def test_rotation_restarts_at_page_one_on_select(tmp_path):
    """Selecting a program/destination anchors the rotation epoch: the
    boards restart at page 1 instead of landing mid-loop on wall-clock."""
    import time
    from pi.nsl_pi.renderer import pick_slot
    c, pid = _core(tmp_path)
    before = time.time()
    c.select_program(pid, source="test")
    st = c.state()
    assert st["rotation_started_at"] is not None and st["rotation_started_at"] >= before
    snap = c.display_snapshot()
    assert snap["rotation_epoch"] == st["rotation_started_at"]
    # rotation time just after selection sits at the start of page 1
    idx, elapsed = pick_slot([3.0, 3.0], time.time() - snap["rotation_epoch"])
    assert idx == 0 and elapsed < 5.0
    # a destination change re-anchors too
    first = st["rotation_started_at"]
    time.sleep(0.02)
    c.select_code("10000002", source="test")
    assert c.state()["rotation_started_at"] > first
    assert c.display_snapshot()["rotation_epoch"] == c.state()["rotation_started_at"]


def test_departure_expiry_restarts_rotation_at_page_one(tmp_path):
    """Boards freeze on page 1 for the whole countdown while the rotation
    clock keeps running: on expiry the rotation restarts at page 1 instead
    of resuming mid-cycle with a fraction-second page."""
    import time
    c, pid = _core(tmp_path)
    c.select_program(pid, source="test")
    c.select_code("10000001", source="test")
    c.set_departure_time("23:59", source="test")
    assert c.display_snapshot()["departure"]["active"]
    anchored = c.state()["rotation_started_at"]
    # force the expiry path with a far-future read clock
    snap = c.display_snapshot()
    exp = snap["departure"]["expires_at"]
    status = c.departure_status(now=exp + 5.0)
    assert not status["active"]
    assert c.state()["rotation_started_at"] >= exp + 5.0 - 1
    assert c.state()["rotation_started_at"] != anchored


def test_snapshot_carries_bundled_autofit_defaults(tmp_path):
    """Per-company auto-fit defaults bundled in the .nslprog reach the boards."""
    import json
    import shutil
    import sqlite3

    base = str(tmp_path / "nsl")
    os.makedirs(base, exist_ok=True)
    db = os.path.join(base, "controller.db")
    init_controller_db(db)
    prog = os.path.join(base, "programs")
    p = str(tmp_path / "seed.nslprog")
    # no layouts/templates in the seed: boards fall back to auto-fit
    from nslprog import ProgramBuilder
    b = ProgramBuilder(program_name="t")
    b.add_display("front", 240, 40, 0)
    s = b.add_service("1", position=0)
    d = b.add_destination(s, "00000001", "A", dest="A", position=0)
    b.add_stop(d, 1, "Only", is_terminus=True)
    b.add_setting("autofit_defaults", json.dumps(
        {"num_font": "han-Hanover/24px/24x23-Bold", "spacing": 2, "page_seconds": 5}))
    b.build(p, 1)
    pid = __import__("nslprog").read_meta(p)["program_id"]
    dest = os.path.join(prog, pid, "1.nslprog")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copy(p, dest)
    con = sqlite3.connect(db)
    import datetime
    con.execute("INSERT OR REPLACE INTO installed_programs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pid, 1, "t", "x", "y", dest, 10, "active", "portal",
                 datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), None))
    con.commit()
    con.close()
    c = Core(db, prog)
    c.select_program(pid, source="test")
    c.select_code("00000001", source="test")
    snap = c.display_snapshot()
    assert snap["autofit"] == {"num_font": "han-Hanover/24px/24x23-Bold", "spacing": 2, "page_seconds": 5}
    # the driver's auto-fit fallback now uses the org fonts/spacing/seconds
    from pi.nsl_pi.display_driver import render_output_frame
    out = {"display_name": "front", "program_display": "front", "width_px": 240, "height_px": 40}
    from unittest import mock
    import pi.nsl_pi.renderer as rend
    real_af = rend.autofit_layout
    seen = []
    def spy(w, h, opts=None):
        lay = real_af(w, h, opts)
        seen.append(lay)
        return lay
    with mock.patch.object(rend, "autofit_layout", spy):
        render_output_frame(snap, out)
    assert seen, "auto-fit fallback should have been used (no layouts/templates)"
    lay = seen[0]
    els = {e["field"]: e for e in lay["elements"]}
    assert els["num"]["font"] == "han-Hanover/24px/24x23-Bold"
    assert els["num"]["spacing"] == 2 and els["dest"]["spacing"] == 2
    assert lay["page_seconds"] == 5
    # programs without the settings table (old bundles) keep the fleet standard
    snap["autofit"] = {}
    with mock.patch.object(rend, "autofit_layout", spy):
        render_output_frame(snap, out)
    els = {e["field"]: e for e in seen[-1]["elements"]}
    assert els["num"]["font"] != "han-Hanover/24px/24x23-Bold"
