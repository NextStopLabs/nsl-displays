"""USB keypad input via evdev (README 9). Number row + numpad, NumLock-independent."""
from __future__ import annotations

import time

# evdev key names -> (kind, value)
DIGITS = {
    "KEY_0": "0", "KEY_1": "1", "KEY_2": "2", "KEY_3": "3", "KEY_4": "4",
    "KEY_5": "5", "KEY_6": "6", "KEY_7": "7", "KEY_8": "8", "KEY_9": "9",
    "KEY_KP0": "0", "KEY_KP1": "1", "KEY_KP2": "2", "KEY_KP3": "3", "KEY_KP4": "4",
    "KEY_KP5": "5", "KEY_KP6": "6", "KEY_KP7": "7", "KEY_KP8": "8", "KEY_KP9": "9",
}

# Faceplate T9 legends (NC1 keypad): 1=ABC 2=DEF 3=GHI 4=JKL 5=MNO
# 6=PQR 7=STU 8=VWX 9=YZ 0=space. Multi-tap cycles the group.
T9_GROUPS = {
    "1": "ABC", "2": "DEF", "3": "GHI", "4": "JKL", "5": "MNO",
    "6": "PQR", "7": "STU", "8": "VWX", "9": "YZ", "0": " ",
}


def t9_letters(digit: str) -> str:
    """Letter group for one digit key (faceplate legends)."""
    return T9_GROUPS.get(str(digit or ""), "")


def encode_t9(text: str) -> str:
    """Map letters to their digit keys (predictive search, e.g. SOT -> 757)."""
    out = []
    for ch in str(text or "").upper():
        if ch == " ":
            out.append("0")
            continue
        for digit, group in T9_GROUPS.items():
            if ch in group:
                out.append(digit)
                break
    return "".join(out)


class T9Tap:
    """Multi-tap letter entry on the digit keys for rail station names.

    Repeated presses of the SAME digit cycle its letter group (7 -> S, T,
    U, 7); pressing a different digit commits the pending letter and starts
    a new one. A pause longer than ``cycle_ms`` also commits.
    """

    def __init__(self, cycle_ms: int = 1000):
        self.text = ""
        self._pending = ""
        self._digit = ""
        self._idx = 0
        self.cycle_ms = cycle_ms
        self._last = time.monotonic()

    def _commit(self) -> None:
        if self._pending:
            self.text += self._pending
            self._pending, self._digit, self._idx = "", "", 0

    def press(self, digit: str, now: float | None = None) -> str:
        """Feed one digit press. Returns the display buffer (committed +
        pending letter)."""
        now = time.monotonic() if now is None else now
        group = t9_letters(digit)
        if not group:
            return self.text + self._pending
        cycle = group + digit  # S,T,U,7… (classic multi-tap ends on the digit)
        if digit == self._digit and (now - self._last) * 1000 <= self.cycle_ms:
            self._idx = (self._idx + 1) % len(cycle)
            self._pending = cycle[self._idx]
        else:
            self._commit()
            self._digit, self._idx = digit, 0
            self._pending = cycle[0]
        self._last = now
        return self.text + self._pending

    def backspace(self) -> str:
        if self._pending:
            self._pending, self._digit, self._idx = "", "", 0
        else:
            self.text = self.text[:-1]
        return self.text + self._pending

    def finish(self) -> str:
        self._commit()
        return self.text

    def clear(self) -> str:
        self.text = ""
        self._pending, self._digit, self._idx = "", "", 0
        return ""
DEFAULT_MAP = {
    # key_name -> role config
    **{k: {"role": "digit", "digit": v} for k, v in DIGITS.items()},
    "KEY_ENTER": {"role": "enter"},
    "KEY_KPENTER": {"role": "enter"},
    "KEY_BACKSPACE": {"role": "clear_one"},
    "KEY_DELETE": {"role": "clear_all"},
    "KEY_ESC": {"role": "clear_all"},
    "KEY_KPPLUS": {"role": "action", "action": "stop_next"},
    "KEY_KPMINUS": {"role": "action", "action": "stop_prev"},
    "KEY_KPASTERISK": {"role": "action", "action": "announce_next"},
    "KEY_KPSLASH": {"role": "action", "action": "override_clear"},
    "KEY_KPDOT": {"role": "action", "action": "net_update_mode"},
}


ENTRY_MODES = ("code", "service_dest")
# Fixed width of one service_dest stage (service index / dest index).
# Typed digits fill from the right; blanks to the left are assumed 0.
STAGE_WIDTH = 4


class KeypadEntry:
    """Digit entry state machine.

    Mode 'code' (default): 1-8 digit destination code. Auto-selects at 8
    digits (max length), or on Enter for shorter codes.

    Mode 'service_dest': two 4-char stages. Stage 1 takes the 1-based
    SERVICE INDEX (position order, so non-numeric numbers like rail/X1
    work), Enter locks it; stage 2 takes the 1-based destination index
    inside that service, Enter selects. With auto_select each stage commits
    at 4 digits. Timeout or clear-all in stage 2 drops back to stage 1;
    X in stage 1 clears the field.
    """

    def __init__(self, auto_select: bool = True, timeout_ms: int = 5000,
                 entry_mode: str = "code"):
        self.buf = ""
        self.auto_select = auto_select
        self.timeout_ms = timeout_ms
        self.entry_mode = entry_mode if entry_mode in ENTRY_MODES else "code"
        self.stage = "service"  # service_dest only: 'service' | 'dest'
        self.service_index = 0  # locked stage-1 value
        self._last = time.monotonic()

    def reset(self) -> None:
        self.buf = ""
        self.stage = "service"
        self.service_index = 0

    def field(self) -> str:
        """Display string for the current field.

        service_dest stages are fixed-width and right-aligned: blanks are
        assumed 0 ('2' shows as '0002'). Code mode shows raw typed digits.
        """
        if self.entry_mode == "service_dest":
            return (self.buf or "").rjust(STAGE_WIDTH, "0")
        return self.buf

    @staticmethod
    def _stage_int(pad: str) -> int:
        try:
            return int(pad)
        except ValueError:
            return 0

    def _commit_stage(self) -> dict:
        pad = (self.buf or "").rjust(STAGE_WIDTH, "0")
        if self.stage == "service":
            idx = self._stage_int(pad)
            if idx < 1:
                self.reset()
                return {"kind": "invalid", "reason": "service_index", "buf": "",
                        "stage": self.stage}
            self.service_index = idx
            self.stage = "dest"
            self.buf = ""
            return {"kind": "service", "service_index": idx, "buf": "",
                    "stage": self.stage, "field": self.field()}
        idx = self._stage_int(pad)
        if idx < 1:
            self.reset()
            return {"kind": "invalid", "reason": "dest_number", "buf": "",
                    "stage": self.stage}
        sel = {"kind": "select", "service_index": self.service_index,
               "dest_index": idx, "buf": ""}
        self.reset()
        return sel

    def press(self, key_name: str, keymap: dict | None = None) -> dict:
        """Returns event dict: {kind: digit|enter|clear|select|service|invalid|action|noop}."""
        now = time.monotonic()
        if (now - self._last) * 1000 > self.timeout_ms:
            self.reset()
        self._last = now
        cfg = (keymap or DEFAULT_MAP).get(key_name)
        if not cfg:
            return {"kind": "noop", "buf": self.buf}
        role = cfg.get("role")
        if role == "digit":
            if self.entry_mode == "service_dest":
                if len(self.buf) < STAGE_WIDTH:
                    self.buf += cfg.get("digit", "")
                if self.auto_select and len(self.buf) == STAGE_WIDTH:
                    return self._commit_stage()
                return {"kind": "digit", "buf": self.buf, "stage": self.stage,
                        "field": self.field(),
                        "service_index": self.service_index}
            if len(self.buf) < 8:
                self.buf += cfg.get("digit", "")
            if self.auto_select and len(self.buf) == 8:
                code, self.buf = self.buf, ""
                return {"kind": "select", "code": code, "buf": ""}
            return {"kind": "digit", "buf": self.buf}
        if role == "enter":
            if self.entry_mode == "service_dest":
                # Enter confirms the current stage (short numbers allowed).
                if self.buf:
                    return self._commit_stage()
                return {"kind": "enter", "buf": self.buf, "stage": self.stage,
                        "field": self.field(),
                        "service_index": self.service_index}
            # Enter confirms any 1-8 digit code (short codes never auto-select).
            if self.buf and len(self.buf) <= 8:
                code, self.buf = self.buf, ""
                return {"kind": "select", "code": code, "buf": ""}
            return {"kind": "enter", "buf": self.buf}
        if role == "clear_one":
            self.buf = self.buf[:-1]
            out = {"kind": "clear", "buf": self.buf}
            if self.entry_mode == "service_dest":
                out.update({"stage": self.stage, "field": self.field(),
                            "service_index": self.service_index})
            return out
        if role == "clear_all":
            if self.entry_mode == "service_dest" and self.stage == "dest":
                # X steps back to the service stage (keeps nothing).
                self.reset()
                return {"kind": "clear", "buf": "", "stage": self.stage,
                        "field": self.field(), "service_index": 0}
            self.buf = ""
            out = {"kind": "clear", "buf": self.buf}
            if self.entry_mode == "service_dest":
                out.update({"stage": self.stage, "field": self.field(),
                            "service_index": self.service_index})
            return out
        if role == "action":
            return {"kind": "action", "action": cfg.get("action"), "param": cfg.get("action_param"), "buf": self.buf}
        return {"kind": "noop", "buf": self.buf}


def find_keypad(device_match: str = ""):
    """Locate USB keypad via evdev. Returns device path or None (dev machines)."""
    try:
        from evdev import InputDevice, list_devices
    except ImportError:
        return None
    for path in list_devices():
        try:
            dev = InputDevice(path)
            if device_match.lower() in (dev.name or "").lower() or not device_match:
                # heuristic: has KEY_KP0 / KEY_1
                caps = dev.capabilities()
                return path
        except Exception:
            continue
    return None
