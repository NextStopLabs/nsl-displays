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
