import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pi.nsl_pi.input_keypad import KeypadEntry  # noqa: E402
from pi.nsl_pi.gpio import GpioDispatcher  # noqa: E402


def test_autoselect_8th():
    k = KeypadEntry(auto_select=True)
    ev = None
    for d in "1000000":
        ev = k.press(f"KEY_{d}")
        assert ev["kind"] == "digit"
    ev = k.press("KEY_1")
    assert ev["kind"] == "select" and ev["code"] == "10000001"


def test_enter_required_mode():
    k = KeypadEntry(auto_select=False)
    for d in "10000001":
        k.press(f"KEY_{d}")
    ev = k.press("KEY_ENTER")
    assert ev["kind"] == "select"


def test_backspace_clear_timeout():
    k = KeypadEntry(auto_select=False, timeout_ms=1)
    k.press("KEY_1")
    import time
    time.sleep(0.01)
    ev = k.press("KEY_2")
    assert ev["buf"] == "2"  # timed out, restarted
    k.press("KEY_3")
    ev = k.press("KEY_BACKSPACE")
    assert ev["buf"] == "2"
    ev = k.press("KEY_ESC")
    assert ev["buf"] == ""


def test_numpad_action_keys():
    k = KeypadEntry()
    assert k.press("KEY_KPPLUS")["action"] == "stop_next"
    assert k.press("KEY_KPMINUS")["action"] == "stop_prev"
    assert k.press("KEY_KPASTERISK")["action"] == "announce_next"
    assert k.press("KEY_KPSLASH")["action"] == "override_clear"
    assert k.press("KEY_KPDOT")["action"] == "net_update_mode"


def test_enter_selects_short_code():
    k = KeypadEntry(auto_select=True)
    for d in "40101":
        ev = k.press(f"KEY_{d}")
    assert ev["kind"] == "digit"  # short codes never auto-select
    ev = k.press("KEY_ENTER")
    assert ev["kind"] == "select" and ev["code"] == "40101"
    ev = k.press("KEY_ENTER")
    assert ev["kind"] == "enter"  # empty buffer: nothing to submit


def test_service_dest_two_stage_enter():
    k = KeypadEntry(auto_select=False, entry_mode="service_dest")
    assert k.field() == "0000"  # blanks assumed 0, fill from right
    ev = k.press("KEY_2")
    assert ev["kind"] == "digit" and ev["field"] == "0002" and ev["stage"] == "service"
    ev = k.press("KEY_ENTER")
    assert ev["kind"] == "service" and ev["service_index"] == 2
    assert ev["stage"] == "dest" and k.field() == "0000"
    assert k.service_index == 2
    ev = k.press("KEY_3")
    assert ev["kind"] == "digit" and ev["field"] == "0003"
    ev = k.press("KEY_ENTER")
    assert ev["kind"] == "select"
    assert ev["service_index"] == 2 and ev["dest_index"] == 3


def test_service_dest_auto_commit_at_four():
    k = KeypadEntry(auto_select=True, entry_mode="service_dest")
    for d in "000":
        ev = k.press(f"KEY_{d}")
        assert ev["kind"] == "digit"
    ev = k.press("KEY_2")
    assert ev["kind"] == "service" and ev["service_index"] == 2
    for d in "000":
        ev = k.press(f"KEY_{d}")
        assert ev["kind"] == "digit"
    ev = k.press("KEY_3")
    assert ev["kind"] == "select" and ev["dest_index"] == 3
    assert ev["service_index"] == 2


def test_service_dest_back_and_timeout():
    k = KeypadEntry(auto_select=False, entry_mode="service_dest", timeout_ms=1)
    k.press("KEY_2")
    k.press("KEY_ENTER")  # lock service
    assert k.stage == "dest"
    ev = k.press("KEY_ESC")  # X steps back to service stage
    assert ev["kind"] == "clear" and ev["stage"] == "service"
    assert k.service_index == 0 and k.field() == "0000"
    k.press("KEY_1")
    k.press("KEY_ENTER")
    assert k.stage == "dest"
    import time
    time.sleep(0.01)
    ev = k.press("KEY_5")  # timeout: full reset to service stage
    assert k.stage == "service" and k.service_index == 0
    assert ev["stage"] == "service" and ev["field"] == "0005"


def test_service_dest_zero_index_invalid():
    k = KeypadEntry(auto_select=False, entry_mode="service_dest")
    k.press("KEY_2")
    k.press("KEY_ENTER")
    for d in "0000":
        k.press(f"KEY_{d}")
    ev = k.press("KEY_ENTER")
    assert ev["kind"] == "invalid"
    assert k.stage == "service"  # reset, ready for a fresh entry


def test_code_mode_ignores_service_dest_keys():
    # code mode is unchanged: raw buffer, 8-digit auto-select
    k = KeypadEntry(auto_select=True, entry_mode="code")
    assert k.field() == ""
    for d in "1000000":
        k.press(f"KEY_{d}")
    ev = k.press("KEY_1")
    assert ev["kind"] == "select" and ev["code"] == "10000001"


def test_gpio_press_long_double():
    ds = GpioDispatcher(
        [{"id": "b1", "pin": 17, "active_low": 1}],
        [{"id": "a1", "binding_id": "b1", "press_type": "press", "step_order": 0, "action": "stop_next", "action_param": None},
         {"id": "a2", "binding_id": "b1", "press_type": "long", "step_order": 0, "action": "net_update_mode", "action_param": None}])
    assert ds.edge(17, 0, now=100.0) == []
    acts = ds.edge(17, 1, now=100.2)
    assert acts and acts[0]["action"] == "stop_next"
    ds.edge(17, 0, now=200.0)
    acts = ds.edge(17, 1, now=201.0)
    assert acts and acts[0]["action"] == "net_update_mode"
