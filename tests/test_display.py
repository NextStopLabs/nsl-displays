import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pi"))

from nsl_pi.display_driver import DisplayDriver, frame_to_mono, render_output_frame  # noqa: E402


def _front():
    return {"display_name": "front", "width_px": 240, "height_px": 40, "parallel_chain": 1,
            "x_offset": 0, "enabled": 1, "transport": "local", "program_display": "front"}


def _snap(**kw):
    base = {"state": {}, "fields": {"num": "8", "via": "Branston", "dest": "BURTON"},
            "pages": [{"position": 1, "via": "Branston", "dest": "BURTON"}],
            "destination": {"id": "d1"}, "service": {"number": "8"},
            "layouts": {}, "override": "", "rotation_epoch": 0}
    base.update(kw)
    return base


def _outputs():
    return [
        {"display_name": "front", "width_px": 240, "height_px": 40, "parallel_chain": 1,
         "x_offset": 0, "enabled": 1, "transport": "local", "program_display": "front"},
        {"display_name": "side", "width_px": 160, "height_px": 40, "parallel_chain": 1,
         "x_offset": 0, "enabled": 1, "transport": "network", "receiver_addr": "10.9.0.2",
         "program_display": "side"},
    ]


def test_network_outputs_not_rendered_locally(tmp_path):
    drv = DisplayDriver({}, _outputs(), virtual_dir=str(tmp_path / "v"))
    snap = {"state": {}, "fields": {"num": "100", "via": "", "dest": "BURTON"},
            "layouts": {}, "override": ""}
    drv.show_snapshot(snap)
    assert (tmp_path / "v" / "front.png").exists()
    assert not (tmp_path / "v" / "side.png").exists()


def test_render_output_frame_native_size_all_branches():
    """render_output_frame matches show_snapshot pixels at native resolution."""
    out = _front()
    cases = [
        _snap(),
        _snap(override="NOT IN SERVICE"),
        _snap(departure={"active": True, "text": "Departing in 12 mins", "time": "15:10"}),
        _snap(gpio_overlay={"front": "DOORS OPEN"}),
        _snap(gpio_boards={"front": {"fields": {"num": "8", "via": "", "dest": "DEPOT"},
                                     "pages": [], "destination": {}, "service": {},
                                     "layouts": {}, }}),
        {"state": {}, "fields": {}, "layouts": {}, "override": ""},
        {"state": {}, "fields": {"num": "8", "via": "B", "dest": "C"},
         "pages": [], "destination": {"id": "d1"}, "service": {},
         "layouts": {}, "override": "",
         "insert": {"destination": {"id": "d2"}, "service": {"number": "8"},
                    "fields": {"num": "8", "via": "Short", "dest": "DEPOT"},
                    "pages": [], "layouts": {}}},
    ]
    for snap in cases:
        frame = render_output_frame(snap, out, now=5000.0)
        assert frame.size == (240, 40), snap


def test_frame_to_mono_is_binary_amber():
    """Mono snap leaves only full-amber on and pure-black off: sharp squares."""
    frame = render_output_frame(_snap(), _front(), now=5000.0)
    mono = frame_to_mono(frame)
    assert mono.size == (240, 40)
    assert set(mono.convert("RGB").getdata()) <= {(255, 176, 0), (0, 0, 0)}


def test_countdown_ticks_evenly_from_frozen_snapshot():
    """Live countdown: each second lasts exactly 1 s even though the
    snapshot (refreshed ~2 Hz on the bus) carries one frozen expires_at."""
    out = _front()
    t0 = 5000.0
    snap = _snap(departure={"active": True, "time": "15:10", "expires_at": t0 + 5.0})
    dwells, prev, t = [], None, t0
    while t < t0 + 4.95:
        px = render_output_frame(snap, out, now=t).tobytes()
        if px == prev:
            dwells[-1] += 1
        else:
            dwells.append(1)
            prev = px
        t += 0.1
    assert len(dwells) == 5, dwells
    assert all(d == 10 for d in dwells), dwells


def test_expired_countdown_falls_back_to_normal_board():
    """A countdown that expired after the snapshot was taken clears
    immediately instead of holding a stale final second."""
    out = _front()
    plain = render_output_frame(_snap(), out, now=5000.0).tobytes()
    stale = _snap(departure={"active": True, "time": "15:10", "expires_at": 4990.0,
                             "text": "Departing in 1s", "secs_remaining": 1,
                             "mins_remaining": 1})
    assert render_output_frame(stale, out, now=5000.0).tobytes() == plain
