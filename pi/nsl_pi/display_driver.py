"""Display driver: owns HUB75 matrix, renders layouts with Pillow, holds last frame.

Runs as its own systemd service. Falls back to virtual output (PNG/UDP) for dev.
"""
from __future__ import annotations

import json
import time

try:
    from rgbmatrix import RGBMatrix, RGBMatrixOptions  # type: ignore
    HAS_MATRIX = True
except ImportError:
    HAS_MATRIX = False


AMBER_ON = (255, 176, 0)


def frame_to_mono(frame, threshold: int = 24):
    """Snap a rendered frame to sharp on/off LED pixels.

    Any pixel with a channel above `threshold` becomes full amber,
    everything else pure black. Removes anti-aliased fringe (PIL vector
    fonts, scaled edges) so previews are crisp squares with no grey.
    """
    from PIL import Image as _Image
    rgb = frame.convert("RGB")
    w, h = rgb.size
    src = rgb.load()
    out = _Image.new("RGB", (w, h), (0, 0, 0))
    dst = out.load()
    for yy in range(h):
        for xx in range(w):
            r, g, b = src[xx, yy]
            if r > threshold or g > threshold or b > threshold:
                dst[xx, yy] = AMBER_ON
    return out


def _resolve_output_layout(w, h, layouts, prog_display, display_name, autofit=None):
    cand = layouts.get(prog_display) or layouts.get(display_name)
    if cand:
        import json as _j
        return _j.loads(cand) if isinstance(cand, str) else cand
    for k, v in layouts.items():
        if k.startswith("template:"):
            import json as _j
            lay = _j.loads(v) if isinstance(v, str) else v
            lay = dict(lay)
            lay["width"], lay["height"] = w, h
            return lay
    from .renderer import autofit_layout as _autofit
    return _autofit(w, h, autofit)


def _page_position(pages, idx: int) -> int:
    try:
        ordered = sorted(pages, key=lambda p: int(p.get("position", 0) or 0))
        if not ordered:
            return 0
        return int(ordered[idx % len(ordered)].get("position", 0) or 0)
    except Exception:
        return 0


def _render_board_frame(out, w, h, fields, pages, destination, service, layouts,
                       override, insert, departure, rnow, now,
                       allow_insert: bool = True, allow_depart: bool = True,
                       autofit: dict | None = None):
    """Render one output's frame from board bits (normal or GPIO board).

    When an insert is active its pages are appended after the normal
    screens: normal 1..N, then insert 1..M, then loop. The insert
    renders with its own destination layouts so a via board looks
    designed, not forced into the main layout.

    Departure countdown (F key): when active every board locks on P1
    (no rotation, no insert pages); the front board also replaces its
    via line with the live countdown text.

    A triggered GPIO board shows exactly its own designed content:
    no insert pages appended, no departure replacement (pass both
    flags False for the GPIO branch).
    """
    import json as _j
    from .renderer import (autofit_layout, fields_for_page_index,
                           page_duration, page_seconds_at, pick_slot, render_frame)
    layout = None
    prog_display = out.get("program_display") or ""
    # layouts keyed by display NAME (front/side/rear); fallback to default
    # template, then auto-fit.
    cand = layouts.get(prog_display) or layouts.get(out.get("display_name"))
    if cand:
        layout = _j.loads(cand) if isinstance(cand, str) else cand
    else:
        # any default template
        for k, v in layouts.items():
            if k.startswith("template:"):
                layout = _j.loads(v) if isinstance(v, str) else v
                layout = dict(layout)
                layout["width"], layout["height"] = w, h
                break
    if layout is None:
        layout = autofit_layout(w, h, autofit)
    svc_number = service.get("number", "") if isinstance(service, dict) else ""
    # Live countdown: the snapshot only refreshes ~2 Hz (STATE_REFRESH_S),
    # so a precomputed "Departing in Ns" text would dwell 0.5 or 1.0 s per
    # digit - seconds visibly run fast/slow. Recompute from expires_at
    # against this frame's own clock so every second lasts exactly one
    # second. Falls back to the snapshot text (then secs/mins) when the
    # snapshot carries no usable expiry (e.g. older front Pi).
    dep_text = departure.get("text")
    _exp = departure.get("expires_at")
    _live_handled = False
    if departure.get("active") and _exp:
        _live_handled = True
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
            # expired since the snapshot was taken: drop the countdown now
            # (Core self-clears it on its next read) instead of holding a
            # stale final second on the boards.
            dep_text = ""
    if not dep_text and not _live_handled and (departure.get("secs_remaining") or departure.get("mins_remaining")):
        try:
            if departure.get("secs_remaining") is not None and int(departure.get("secs_remaining") or 0) <= 30:
                _n = int(departure.get("secs_remaining") or 0)
                dep_text = f"Departing in {_n}s"
            else:
                _n = int(departure.get("mins_remaining") or 0)
                dep_text = f"Departing in {_n} min" if _n == 1 else f"Departing in {_n} mins"
        except (TypeError, ValueError):
            dep_text = ""
    dep_active = bool(departure.get("active")) and bool(dep_text) and allow_depart
    if dep_active:
        # F-key departure time: freeze everything on P1, suppress inserts.
        # Final 30 s: dep_text is a live seconds readout, refreshed
        # with every snapshot (display re-renders at 10 Hz).
        is_front = (prog_display == "front") or (out.get("display_name") == "front")
        if pages and destination:
            page_fields = fields_for_page_index(destination, svc_number, pages, 0)
            for k, v in fields.items():
                if k.startswith("__"):
                    page_fields[k] = v
            if is_front:
                page_fields["via"] = dep_text
            bpos = _page_position(pages, 0)
            layout_d = None
            cand_d = layouts.get(prog_display) or layouts.get(out.get("display_name"))
            if cand_d:
                layout_d = _j.loads(cand_d) if isinstance(cand_d, str) else cand_d
            else:
                for k, v in layouts.items():
                    if k.startswith("template:"):
                        layout_d = _j.loads(v) if isinstance(v, str) else dict(v)
                        layout_d["width"], layout_d["height"] = w, h
                        break
            if layout_d is None:
                layout_d = autofit_layout(w, h, autofit)
            dur = page_duration(layout_d, page_fields, override, bpos,
                                  page_seconds_at(pages, 0))
            elapsed = rnow % dur if dur > 0 else 0.0
            return render_frame(layout_d, page_fields, override,
                                now=now, pages=pages, board_position=bpos,
                                page_elapsed=elapsed)
        flds = dict(fields)
        if is_front:
            flds["via"] = dep_text
        layout_d = None
        cand_d = layouts.get(prog_display) or layouts.get(out.get("display_name"))
        if cand_d:
            layout_d = _j.loads(cand_d) if isinstance(cand_d, str) else cand_d
        else:
            for k, v in layouts.items():
                if k.startswith("template:"):
                    layout_d = _j.loads(v) if isinstance(v, str) else dict(v)
                    layout_d["width"], layout_d["height"] = w, h
                    break
        if layout_d is None:
            layout_d = autofit_layout(w, h, autofit)
        return render_frame(layout_d, flds, override)
    if insert and destination and allow_insert:
        ins_pages = insert.get("pages") or []
        n_main = len(pages) if pages else 1
        n_ins = len(ins_pages) if ins_pages else 1
        ins_layout0 = _resolve_output_layout(w, h, insert.get("layouts") or {},
                                             prog_display, out.get("display_name"), autofit)
        ins_svc = insert.get("service") or {}
        ins_svc_number = ins_svc.get("number", "") if isinstance(ins_svc, dict) else ""
        ins_dest = insert.get("destination") or {}
        # Per-page durations: each page holds until its own scroll
        # finishes, so long text is never cut off by page_seconds.
        main_fields_list: list[dict] = []
        main_bpos_list: list[int] = []
        main_durs: list[float] = []
        if pages and destination:
            for i in range(n_main):
                pf = fields_for_page_index(destination, svc_number, pages, i)
                for k, v in fields.items():
                    if k.startswith("__"):
                        pf[k] = v
                bp = _page_position(pages, i)
                main_fields_list.append(pf)
                main_bpos_list.append(bp)
                main_durs.append(page_duration(layout, pf, override, bp,
                                                  page_seconds_at(pages, i)))
        else:
            main_fields_list.append(dict(fields))
            main_bpos_list.append(0)
            main_durs.append(page_duration(layout, fields, override, 0))
        ins_fields_list: list[dict] = []
        ins_bpos_list: list[int] = []
        ins_durs: list[float] = []
        if ins_pages and ins_dest:
            for j in range(n_ins):
                pf = fields_for_page_index(ins_dest, ins_svc_number, ins_pages, j)
                bp = _page_position(ins_pages, j)
                ins_fields_list.append(pf)
                ins_bpos_list.append(bp)
                ins_durs.append(page_duration(ins_layout0, pf, override, bp,
                                                 page_seconds_at(ins_pages, j)))
        else:
            ins_fields_list.append(dict(insert.get("fields", {})))
            ins_bpos_list.append(0)
            ins_durs.append(page_duration(ins_layout0, ins_fields_list[0], override, 0))
        all_durs = main_durs + ins_durs
        pos, elapsed = pick_slot(all_durs, rnow)
        if pos < len(main_durs):
            idx = pos
            if pages and destination:
                return render_frame(layout, main_fields_list[idx], override,
                                    now=now, pages=pages,
                                    board_position=main_bpos_list[idx],
                                    page_elapsed=elapsed)
            return render_frame(layout, fields, override, now=now,
                                page_elapsed=elapsed)
        idx = pos - len(main_durs)
        ins_layout = ins_layout0
        if ins_pages and ins_dest:
            return render_frame(
                ins_layout, ins_fields_list[idx], override, now=now,
                pages=ins_pages, board_position=ins_bpos_list[idx],
                page_elapsed=elapsed)
        return render_frame(ins_layout, insert.get("fields", {}), override,
                            now=now, page_elapsed=elapsed)
    if pages and destination:
        n = len(pages)
        fields_list = []
        bpos_list = []
        durs = []
        for i in range(n):
            pf = fields_for_page_index(destination, svc_number, pages, i)
            for k, v in fields.items():
                if k.startswith("__"):
                    pf[k] = v
            bp = _page_position(pages, i)
            fields_list.append(pf)
            bpos_list.append(bp)
            durs.append(page_duration(layout, pf, override, bp,
                                       page_seconds_at(pages, i)))
        idx, elapsed = pick_slot(durs, rnow)
        return render_frame(layout, fields_list[idx], override,
                            now=now, pages=pages,
                            board_position=bpos_list[idx],
                            page_elapsed=elapsed)
    if not pages or not destination:
        elapsed = rnow % page_duration(layout, fields, override, 0)
        return render_frame(layout, fields, override, now=now,
                            page_elapsed=elapsed)
    return render_frame(layout, fields, override)


def render_output_frame(snapshot: dict, out: dict, now: float | None = None):
    """Render the exact frame the display driver would push for one output.

    Same code path as DisplayDriver.show_snapshot (GPIO destination board
    wins, then GPIO text overlay, then the normal board): the faceplate
    preview and the bus output stay pixel-identical. Returns a PIL Image
    at the output's native resolution (e.g. 240x40 for the front board).
    """
    import json as _j
    import time as _t
    from .renderer import autofit_layout as _autofit, render_frame as _render_frame
    now = _t.time() if now is None else now
    try:
        _epoch = float(snapshot.get("rotation_epoch") or 0)
    except (TypeError, ValueError):
        _epoch = 0.0
    # Rotation runs from the last program/destination/insert selection,
    # so a new selection always restarts at page 1 (flash timing in
    # render_frame keeps using wall-clock `now`).
    rnow = max(0.0, now - _epoch) if _epoch > 0 else now
    layouts = snapshot.get("layouts", {})
    gpio_overlay = snapshot.get("gpio_overlay") or {}
    gpio_boards = snapshot.get("gpio_boards") or {}
    fields = snapshot.get("fields", {})
    pages = snapshot.get("pages") or []
    destination = snapshot.get("destination") or {}
    service = snapshot.get("service") or {}
    override = snapshot.get("override") or ""
    insert = snapshot.get("insert") or None
    autofit = snapshot.get("autofit") or {}
    # A stale insert (destination deleted after it was set) never blanks
    # the boards: treat as no insert until the driver/user picks again.
    if insert and not insert.get("destination"):
        insert = None
    departure = snapshot.get("departure") or {}
    prog_display = out.get("program_display") or ""
    w, h = int(out["width_px"]), int(out["height_px"])
    # GPIO destination board wins on the boards it targets: the full
    # designed board (its own layouts, pages cycle), auto-restores when
    # the input service clears it.
    gb = (gpio_boards.get(prog_display)
          or gpio_boards.get(out.get("display_name"))
          or gpio_boards.get("all"))
    if gb:
        return _render_board_frame(out, w, h, gb.get("fields", {}), gb.get("pages") or [],
                                   gb.get("destination") or {}, gb.get("service") or {},
                                   gb.get("layouts") or {}, "",
                                   None, {}, rnow, now,
                                   allow_insert=False, allow_depart=False,
                                   autofit=autofit)
    # GPIO text overlay: full-board message, auto-restores when cleared.
    layout = None
    cand = layouts.get(prog_display) or layouts.get(out.get("display_name"))
    if cand:
        layout = _j.loads(cand) if isinstance(cand, str) else cand
    else:
        # any default template
        for k, v in layouts.items():
            if k.startswith("template:"):
                layout = _j.loads(v) if isinstance(v, str) else v
                layout = dict(layout)
                layout["width"], layout["height"] = w, h
                break
    if layout is None:
        layout = _autofit(w, h, autofit)
    ov_text = (gpio_overlay.get(prog_display)
               or gpio_overlay.get(out.get("display_name"))
               or gpio_overlay.get("all"))
    if ov_text:
        ov_layout = dict(layout)
        ov_layout["override"] = {"mode": "full", "replaces": "dest", "hide": []}
        return _render_frame(ov_layout, {}, ov_text)
    return _render_board_frame(out, w, h, fields, pages, destination,
                               service, layouts, override,
                               insert, departure, rnow, now)


class DisplayDriver:
    def __init__(self, matrix_options: dict, outputs: list[dict], virtual_dir: str | None = None):
        self.opts = matrix_options
        self.outputs = outputs
        self.virtual_dir = virtual_dir
        self.matrix = None
        self.last_frames: dict[str, object] = {}
        self._push_failures: dict[str, int] = {}
        self._push_logged: dict[str, float] = {}
        self._buf = None  # offscreen FrameCanvas, created on first hardware draw
        # Hardware wins whenever the module is importable; virtual PNGs are the
        # fallback for dev machines. (An always-set virtual_dir must never
        # silently disable the panels on a real bus.)
        if HAS_MATRIX:
            o = RGBMatrixOptions()
            # our config keys -> upstream RGBMatrixOptions properties
            # (verified against bindings/python/rgbmatrix/core.pyx)
            wanted = {
                "rows": int(matrix_options.get("led-rows", 40)),
                "cols": int(matrix_options.get("led-cols", 80)),
                "chain_length": int(matrix_options.get("led-chain", 3)),
                "parallel": int(matrix_options.get("led-parallel", 1)),
                "brightness": int(matrix_options.get("led-brightness", 70)),
                "hardware_mapping": str(matrix_options.get("led-gpio-mapping", "regular")),
                "gpio_slowdown": int(matrix_options.get("led-slowdown-gpio", 4)),
                "pwm_bits": int(matrix_options.get("led-pwm-bits", 11)),
                "disable_hardware_pulsing": bool(matrix_options.get("no-hardware-pulse", True)),
            }
            for attr, val in wanted.items():
                if hasattr(o, attr):
                    setattr(o, attr, val)
                else:
                    # never crash-loop the bus over a renamed option; shout instead
                    print(f"display driver: RGBMatrixOptions has no {attr!r} "
                          f"(library version?) - skipped", flush=True)
            print(f"display driver: options rows={wanted['rows']} cols={wanted['cols']} "
                  f"chain={wanted['chain_length']} parallel={wanted['parallel']} "
                  f"brightness={wanted['brightness']} mapping={wanted['hardware_mapping']} "
                  f"slowdown={wanted['gpio_slowdown']} pwm_bits={wanted['pwm_bits']} "
                  f"no_hw_pulse={wanted['disable_hardware_pulsing']}", flush=True)
            # The library drops root -> daemon on matrix creation by default.
            # We must stay root: state DB, virtual PNGs and lazy imports all
            # live under root-owned paths (a daemon-uid process gets EACCES,
            # surfacing as bogus "No module named" errors). Same as upstream
            # sample flag --led-no-drop-privs.
            if hasattr(o, "drop_privileges"):
                o.drop_privileges = False
            else:
                print("display driver: RGBMatrixOptions has no 'drop_privileges' "
                      "(library version?) - file access may break after init", flush=True)
            self.matrix = RGBMatrix(options=o)
        print(f"display driver: {'HUB75 hardware' if self.matrix is not None else 'virtual PNG output ' + str(virtual_dir)} "
              f"(rgbmatrix module {'present' if HAS_MATRIX else 'MISSING'})", flush=True)

    def show_snapshot(self, snapshot: dict):
        """snapshot from Core.display_snapshot(). Renders each LOCAL output.

        Outputs with transport 'network' belong to other Pis (their own
        nsl-display renders them) - drawing them here would composite several
        frames at the same origin, i.e. garbled flickering text.
        """
        from .renderer import (autofit_layout, board_position_for_slot, combined_slot,
                               fields_for_page_index, fields_for_slot, page_duration, page_seconds_at,
                               pick_slot, render_frame, slot_for_layout)
        import json as _j
        import time as _t
        import time as _t
        now = _t.time()
        for out in self.outputs:
            if not out.get("enabled", 1):
                continue
            if (out.get("transport") or "local") != "local":
                continue  # another Pi drives this sign over the bus LAN
            try:
                frame = render_output_frame(snapshot, out, now=now)
            except Exception:
                continue  # hold last frame on crash (spec)
            self.last_frames[out["display_name"]] = frame
            self._draw(out, frame)
        self.present()

    def _draw(self, out: dict, frame):
        """Draw one frame into the offscreen buffer (hardware) or a PNG (virtual)."""
        name = out.get("display_name", "?")
        if self.matrix is not None:
            if self._buf is None:
                try:
                    self._buf = self.matrix.CreateFrameCanvas()
                except Exception as e:
                    self._push_failed(name, e)
                    return
            try:
                self._buf.SetImage(frame, int(out.get("x_offset", 0) or 0), 0)
            except Exception as e:
                self._push_failed(name, e)
            return
        if self.virtual_dir:
            import os
            os.makedirs(self.virtual_dir, exist_ok=True)
            try:
                frame.save(os.path.join(self.virtual_dir, f"{name}.png"))
            except Exception:
                pass

    def present(self):
        """Swap the offscreen buffer live (vsync): one swap per frame, no tearing."""
        if self.matrix is None or self._buf is None:
            return
        try:
            self._buf = self.matrix.SwapOnVSync(self._buf)
            if self._push_failures.pop("swap", 0):
                print("display driver: SwapOnVSync recovered", flush=True)
        except Exception as e:
            self._push_failed("swap", e)

    def _push_failed(self, name: str, e: Exception):
        n = self._push_failures.get(name, 0) + 1
        self._push_failures[name] = n
        detail = "SwapOnVSync FAILED" if name == "swap" else f"{name} SetImage FAILED"
        import time as _t
        last = self._push_logged.get(name, 0)
        if n == 1 or _t.time() - last > 60:
            print(f"display driver: {detail} x{n} ({e}) - "
                  f"panels dark but software alive; check power/HAT/ribbon", flush=True)
            self._push_logged[name] = _t.time()

    def _push(self, out: dict, frame):
        """Legacy single-frame push (draw + present). Prefer show_snapshot()."""
        self._draw(out, frame)
        self.present()
        # debug screenshots: NSL_DEBUG_PNG=1 writes what we SEND (proves content
        # vs hardware). Throttled; view at local-ui /api/debug.png?output=<name>.
        import os as _os
        if self.virtual_dir and _os.environ.get("NSL_DEBUG_PNG") and self.matrix is not None:
            import time as _t
            name = out.get("display_name", "?")
            last_png = self._push_logged.get("png:" + name, 0)
            if _t.time() - last_png < 2.0:
                return
            self._push_logged["png:" + name] = _t.time()
            try:
                _os.makedirs(self.virtual_dir, exist_ok=True)
                frame.save(_os.path.join(self.virtual_dir, f"{name}.png"))
            except Exception:
                pass

    def test_pattern(self, kind: str = "white"):
        from PIL import Image
        for out in self.outputs:
            w, h = int(out["width_px"]), int(out["height_px"])
            colour = {"white": (255, 255, 255), "red": (255, 0, 0), "amber": (255, 176, 0)}.get(kind, (255, 255, 255))
            self._push(out, Image.new("RGB", (w, h), colour))
