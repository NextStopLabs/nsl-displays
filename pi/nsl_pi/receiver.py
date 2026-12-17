"""Receiver sync: front Pi publishes state; side/rear poll over bus LAN.

Protocol v1: GET http://10.9.0.1:8090/state -> {fields, layouts, override, version}.
Receivers render with the same Pillow renderer, hold last frame on drop.
"""
from __future__ import annotations

import json
import time
import urllib.request

POLL_HZ = 10


def fetch_state(host: str = "10.9.0.1", port: int = 8090, timeout: float = 2.0) -> dict | None:
    url = f"http://{host}:{port}/state"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None  # hold last frame


class Receiver:
    def __init__(self, display_name: str, width: int, height: int, front_host: str = "10.9.0.1",
                 virtual_dir: str | None = None):
        self.display_name = display_name
        self.width = width
        self.height = height
        self.front_host = front_host
        self.virtual_dir = virtual_dir
        self.last: dict | None = None

    def poll_once(self) -> bool:
        st = fetch_state(self.front_host)
        if st is None:
            return False  # link down: hold last frame
        self.last = st
        self.render(st)
        return True

    def render(self, snapshot: dict):
        from .renderer import (autofit_layout, board_position_for_slot, combined_slot,
                               fields_for_page_index, fields_for_slot, page_duration, page_seconds_at,
                               pick_slot, render_frame, slot_for_layout)
        import time as _t
        now = _t.time()
        try:
            _epoch = float(snapshot.get("rotation_epoch") or 0)
        except (TypeError, ValueError):
            _epoch = 0.0
        rnow = max(0.0, now - _epoch) if _epoch > 0 else now
        base = snapshot.get("fields", {})
        pages = snapshot.get("pages") or []
        destination = snapshot.get("destination") or {}
        service = snapshot.get("service") or {}
        svc_number = service.get("number", "") if isinstance(service, dict) else ""
        override = snapshot.get("override") or ""
        layouts = snapshot.get("layouts", {})
        autofit = snapshot.get("autofit") or {}
        insert = snapshot.get("insert") or None
        if insert and not insert.get("destination"):
            insert = None
        departure = snapshot.get("departure") or {}
        dep_text = departure.get("text")
        if not dep_text and (departure.get("secs_remaining") or departure.get("mins_remaining")):
            try:
                if departure.get("secs_remaining") is not None and int(departure.get("secs_remaining") or 0) <= 30:
                    _n = int(departure.get("secs_remaining") or 0)
                    dep_text = f"Departing in {_n}s"
                else:
                    _n = int(departure.get("mins_remaining") or 0)
                    dep_text = f"Departing in {_n} min" if _n == 1 else f"Departing in {_n} mins"
            except (TypeError, ValueError):
                dep_text = ""
        # Live countdown (same as the front driver): recompute from
        # expires_at against this frame's clock so every second lasts
        # exactly one second even though snapshots arrive slower than that.
        _exp = departure.get("expires_at")
        if departure.get("active") and _exp:
            try:
                _exp_f = float(_exp)
            except (TypeError, ValueError):
                _exp_f = 0.0
            if _exp_f > now:
                try:
                    from .core import Core as _Core
                    _live = _Core.departure_text(_exp_f - now)
                except Exception:
                    _live = None
                if _live:
                    dep_text = _live
            else:
                dep_text = ""
        dep_active = bool(departure.get("active")) and bool(dep_text)
        if dep_active:
            # F-key departure time: every board locks on P1, inserts suppressed.
            # Only the front replaces via; side/rear just freeze.
            insert = None
        layout = None
        if self.display_name in layouts:
            layout = layouts[self.display_name]
            if isinstance(layout, str):
                layout = json.loads(layout)
        if layout is None:
            layout = autofit_layout(self.width, self.height, autofit)
        def _bpos(_pages, i: int) -> int:
            try:
                ordered = sorted(_pages, key=lambda p: int(p.get("position", 0) or 0))
                if not ordered:
                    return 0
                return int(ordered[i % len(ordered)].get("position", 0) or 0)
            except Exception:
                return 0

        if insert and destination:
            from .renderer import autofit_layout as _af
            ins_pages = insert.get("pages") or []
            ins_layouts = insert.get("layouts") or {}
            ins_layout0 = ins_layouts.get(self.display_name)
            if isinstance(ins_layout0, str):
                ins_layout0 = json.loads(ins_layout0)
            if ins_layout0 is None:
                for k, v in ins_layouts.items():
                    if k.startswith("template:"):
                        ins_layout0 = json.loads(v) if isinstance(v, str) else dict(v)
                        ins_layout0["width"], ins_layout0["height"] = self.width, self.height
                        break
            if ins_layout0 is None:
                ins_layout0 = _af(self.width, self.height, autofit)
            ins_svc = insert.get("service") or {}
            ins_num = ins_svc.get("number", "") if isinstance(ins_svc, dict) else ""
            ins_dest = insert.get("destination") or {}
            n_main = len(pages) if pages else 1
            n_ins = len(ins_pages) if ins_pages else 1
            main_f, main_b, main_d = [], [], []
            if pages and destination:
                for i in range(n_main):
                    f = fields_for_page_index(destination, svc_number, pages, i)
                    for k, v in base.items():
                        if k.startswith("__"):
                            f[k] = v
                    b = _bpos(pages, i)
                    main_f.append(f)
                    main_b.append(b)
                    main_d.append(page_duration(layout, f, override, b,
                                                  page_seconds_at(pages, i)))
            else:
                main_f.append(dict(base))
                main_b.append(0)
                main_d.append(page_duration(layout, base, override, 0))
            ins_f, ins_b, ins_d = [], [], []
            if ins_pages and ins_dest:
                for j in range(n_ins):
                    f = fields_for_page_index(ins_dest, ins_num, ins_pages, j)
                    b = _bpos(ins_pages, j)
                    ins_f.append(f)
                    ins_b.append(b)
                    ins_d.append(page_duration(ins_layout0, f, override, b,
                                                 page_seconds_at(ins_pages, j)))
            else:
                ins_f.append(dict(insert.get("fields", {})))
                ins_b.append(0)
                ins_d.append(page_duration(ins_layout0, ins_f[0], override, 0))
            pos, elapsed = pick_slot(main_d + ins_d, rnow)
            if pos < len(main_d):
                if pages and destination:
                    frame = render_frame(layout, main_f[pos], override, now=now, pages=pages,
                                         board_position=main_b[pos], page_elapsed=elapsed)
                else:
                    frame = render_frame(layout, base, override, now=now, page_elapsed=elapsed)
            elif ins_pages and ins_dest:
                frame = render_frame(ins_layout0, ins_f[pos - len(main_d)], override, now=now,
                                     pages=ins_pages, board_position=ins_b[pos - len(main_d)],
                                     page_elapsed=elapsed)
            else:
                frame = render_frame(ins_layout0, insert.get("fields", {}), override,
                                     now=now, page_elapsed=elapsed)
            if self.virtual_dir:
                import os
                os.makedirs(self.virtual_dir, exist_ok=True)
                frame.save(os.path.join(self.virtual_dir, f"{self.display_name}.png"))
            return frame
        if pages and destination:
            if dep_active:
                fields = fields_for_page_index(destination, svc_number, pages, 0)
                for k, v in base.items():
                    if k.startswith("__"):
                        fields[k] = v
                if self.display_name == "front":
                    fields["via"] = dep_text
                ordered0 = sorted(pages, key=lambda p: int(p.get("position", 0) or 0))
                bpos0 = int(ordered0[0].get("position", 0) or 0) if ordered0 else 0
                dur0 = page_duration(layout, fields, override, bpos0,
                                       page_seconds_at(pages, 0))
                frame = render_frame(layout, fields, override, now=now, pages=pages,
                                     board_position=bpos0,
                                     page_elapsed=(rnow % dur0) if dur0 > 0 else 0.0)
            else:
                n = len(pages)
                fl, bl, dl = [], [], []
                for i in range(n):
                    f = fields_for_page_index(destination, svc_number, pages, i)
                    for k, v in base.items():
                        if k.startswith("__"):
                            f[k] = v
                    b = _bpos(pages, i)
                    fl.append(f)
                    bl.append(b)
                    dl.append(page_duration(layout, f, override, b,
                                            page_seconds_at(pages, i)))
                idx, elapsed = pick_slot(dl, rnow)
                frame = render_frame(layout, fl[idx], override, now=now, pages=pages,
                                     board_position=bl[idx], page_elapsed=elapsed)
        else:
            flds = dict(base)
            if dep_active and self.display_name == "front":
                flds["via"] = dep_text
            frame = render_frame(layout, flds, override, now=now,
                                 page_elapsed=rnow % page_duration(layout, flds, override, 0))
        if self.virtual_dir:
            import os
            os.makedirs(self.virtual_dir, exist_ok=True)
            frame.save(os.path.join(self.virtual_dir, f"{self.display_name}.png"))
        return frame

    def run_forever(self):
        while True:
            self.poll_once()
            time.sleep(1.0 / POLL_HZ)
