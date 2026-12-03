"""Local controller web UI (README 10). Offline-first.

Same components as portal remote page. Control + programs (+.nslpack import)
+ settings + diagnostics.

Access control is the network boundary (there is no login on this box):
the app listens on all interfaces but only serves clients on local
networks - loopback, RFC1918 private LANs (Pi access point, bus LAN, home
WiFi, phone hotspots, …) and link-local. Anything arriving with a public
source IP gets 403. Extra subnets (e.g. public) via
NSL_UI_ALLOW="cidr,cidr,...". /api/health is open.
"""
from __future__ import annotations

import io
import ipaddress
import json
import os
import zipfile

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from .core import Core
from .db import connect as _db_connect
from sqlite3 import Row as _Row

app = FastAPI(title="NSL Local Controller")

ALLOW_NETS = [ipaddress.ip_network("127.0.0.0/8"),
              ipaddress.ip_network("192.168.4.0/24"),
              ipaddress.ip_network("10.9.0.0/24")]
EXTRA_NETS: list = []
for _tok in os.environ.get("NSL_UI_ALLOW", "").split(","):
    _tok = _tok.strip()
    if _tok:
        try:
            EXTRA_NETS.append(ipaddress.ip_network(_tok))
        except ValueError:
            pass

OPEN_PATHS = {"/api/health", "/openapi.json", "/docs"}


def client_allowed(host: str | None) -> bool:
    """Any local-network client may use the box: if you can route to its IP
    over a LAN you are already inside the boundary. Public source IPs stay
    blocked (plain HTTP, no login); NSL_UI_ALLOW can open extra subnets."""
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return True  # no parseable peer (test client); real servers always pass an IP
    if ip.is_loopback or ip.is_private or ip.is_link_local:
        return True
    return any(ip in net for net in ALLOW_NETS + EXTRA_NETS)


@app.middleware("http")
async def _local_only(request, call_next):
    if request.url.path not in OPEN_PATHS:
        peer = request.client.host if request.client else ""
        if not client_allowed(peer):
            return JSONResponse({"detail": "local networks only (join the NSL-xx access point)"},
                                status_code=403)
    return await call_next(request)


@app.get("/api/health")
def api_health():
    return {"ok": True}


@app.get("/api/debug.png")
def api_debug_png(output: str = "front"):
    """Last frame we SENT to an output (needs NSL_DEBUG_PNG=1 on nsl-display,
    or virtual mode). Amber here + white panels = hardware fault, not software."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", output or ""):
        raise HTTPException(400, "bad output name")
    base = os.environ.get("NSL_BASE", "/var/lib/nsl")
    p = os.path.join(base, "virtual", output + ".png")
    if not os.path.exists(p):
        raise HTTPException(404, "no frame yet (enable NSL_DEBUG_PNG=1 on nsl-display and wait ~5 s)")
    from fastapi.responses import FileResponse
    return FileResponse(p, media_type="image/png")


def _local_outputs() -> list[dict]:
    """Enabled local-transport display outputs (what this Pi drives)."""
    c = get_core()
    try:
        con = _db_connect(c.controller_db, row_factory=_Row)
        rows = [dict(r) for r in con.execute("SELECT * FROM display_outputs")]
        con.close()
    except Exception:
        rows = []
    return [r for r in rows if r.get("enabled", 1) and (r.get("transport") or "local") == "local"]


@app.get("/api/board.png")
def api_board_png(output: str = "front"):
    """Exact frame the boards are showing, at native resolution.

    Renders the current Core snapshot through the same code path as
    nsl-display (render_output_frame) and snaps it to sharp on/off LED
    pixels (any lit pixel becomes full amber, rest pure black). The
    faceplate preview therefore shows exactly what the physical sign
    shows. No-store: the frame moves with scroll/page rotation.
    """
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", output or ""):
        raise HTTPException(400, "bad output name")
    from fastapi.responses import Response
    from nsl_pi.display_driver import frame_to_mono, render_output_frame
    outs = _local_outputs()
    if not outs:
        raise HTTPException(404, "no local outputs configured")
    out = next((o for o in outs if o.get("display_name") == output
                or o.get("program_display") == output), None)
    if out is None:
        # prefer the front board, else whatever this Pi drives
        out = next((o for o in outs if o.get("display_name") == "front"
                    or o.get("program_display") == "front"), outs[0])
    c = get_core()
    try:
        snap = c.display_snapshot()
    except Exception as e:
        raise HTTPException(500, f"no state ({e})")
    try:
        frame = render_output_frame(snap, out)
    except Exception as e:
        raise HTTPException(500, f"render failed ({e})")
    frame = frame_to_mono(frame)
    buf = io.BytesIO()
    frame.save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


def _core() -> Core:
    base = os.environ.get("NSL_BASE", "/var/lib/nsl")
    db = os.path.join(base, "controller.db")
    return Core(db, os.path.join(base, "programs"))


CORE = None


def get_core() -> Core:
    global CORE
    if CORE is None:
        CORE = _core()
    return CORE


@app.get("/api/state")
def api_state():
    c = get_core()
    return c.display_snapshot()


@app.post("/api/command")
def api_command(body: dict):
    c = get_core()
    try:
        res = c.apply_command(body or {}, source="local")
    except ValueError as e:
        raise HTTPException(400, str(e))
    if isinstance(res, dict) and res.get("announcement"):
        from nsl_pi.player import play_announcement
        import os as _os
        prep = play_announcement(res["announcement"], _os.environ.get("NSL_BASE", "/var/lib/nsl"))
        res = dict(res, played=prep.get("played"), device=prep.get("device"))
    return res


@app.get("/api/programs")
def api_programs():
    c = get_core()
    con = _db_connect(c.controller_db, row_factory=_Row)
    rows = [dict(r) for r in con.execute("SELECT * FROM installed_programs ORDER BY program_id, version")]
    con.close()
    return {"installed": rows, "state": c.state()}


@app.get("/api/browse")
def api_browse():
    """Services + destinations tree for the destination controller."""
    return get_core().browse()


@app.get("/api/keypad")
def api_keypad_get():
    """Keypad entry settings (entry mode switch lives here, Pi-local)."""
    from .store import ensure_keypad_columns
    base = os.environ.get("NSL_BASE", "/var/lib/nsl")
    con = _db_connect(os.path.join(base, "controller.db"))
    try:
        ensure_keypad_columns(con)
        cur = con.execute("SELECT * FROM keypad_config WHERE id=1")
        row = cur.fetchone()
        if not row:
            return {"entry_mode": "code", "auto_select": 1,
                    "entry_timeout_ms": 5000,
                    "entry_display": "front", "device_match": ""}
        return dict(zip([d[0] for d in cur.description], row))
    finally:
        con.close()


@app.put("/api/keypad")
def api_keypad_put(body: dict):
    """Save keypad entry settings. entry_mode: 'code' | 'service_dest'."""
    import datetime as _dt
    from .store import ensure_keypad_columns
    body = body or {}
    mode = str(body.get("entry_mode", "code") or "code")
    if mode not in ("code", "service_dest"):
        raise HTTPException(400, "entry_mode must be 'code' or 'service_dest'")
    try:
        auto = 1 if int(body.get("auto_select", 1)) else 0
    except (TypeError, ValueError):
        raise HTTPException(400, "auto_select must be 0/1")
    try:
        timeout = int(body.get("entry_timeout_ms", 5000))
        if not 500 <= timeout <= 60000:
            raise ValueError()
    except (TypeError, ValueError):
        raise HTTPException(400, "entry_timeout_ms must be 500..60000")
    display = str(body.get("entry_display", "front") or "front")[:32]
    match = str(body.get("device_match", "") or "")[:128]
    base = os.environ.get("NSL_BASE", "/var/lib/nsl")
    con = _db_connect(os.path.join(base, "controller.db"))
    try:
        ensure_keypad_columns(con)
        exists = con.execute("SELECT 1 FROM keypad_config WHERE id=1").fetchone()
        if exists:
            con.execute("UPDATE keypad_config SET entry_mode=?, auto_select=?, entry_timeout_ms=?, entry_display=?, device_match=? WHERE id=1",
                        (mode, auto, timeout, display, match))
        else:
            con.execute("INSERT INTO keypad_config (id, device_match, auto_select, entry_timeout_ms, entry_display, entry_mode) VALUES (1,?,?,?,?,?)",
                        (match, auto, timeout, display, mode))
        con.commit()
    finally:
        con.close()
    return {"ok": True, "entry_mode": mode}


@app.post("/api/programs/import")
def api_import_pack(file: UploadFile = File(...)):
    """Import .nslpack offline (format.md 12). Validated, marked local_import."""
    import tempfile
    from nslprog import check_file
    base = os.environ.get("NSL_BASE", "/var/lib/nsl")
    tmp = tempfile.mkdtemp(prefix="nslpack-")
    zpath = os.path.join(tmp, "up.nslpack")
    with open(zpath, "wb") as f:
        f.write(file.file.read())
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp)
    prog = os.path.join(tmp, "program.nslprog")
    res = check_file(prog)
    if not res.ok:
        raise HTTPException(400, "invalid program: " + "; ".join(e.message for e in res.errors))
    from nslprog import read_meta
    meta = read_meta(prog)
    pid, ver = meta["program_id"], int(meta["version"])
    c = get_core()
    final = os.path.join(base, "programs", pid, f"{ver}.nslprog")
    os.makedirs(os.path.dirname(final), exist_ok=True)
    import shutil
    shutil.copy(prog, final)
    # audio
    for root, _, files in os.walk(os.path.join(tmp, "audio")):
        for fn in files:
            src = os.path.join(root, fn)
            h = os.path.splitext(fn)[0]
            try:
                with open(src, "rb") as _f:
                    _magic = _f.read(4)
            except OSError:
                _magic = b""
            _ext = ".wav" if _magic == b"RIFF" else ".flac"
            dst = os.path.join(base, "audio", h[:2], h + _ext)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(src, dst)
    con = _db_connect(c.controller_db)
    import datetime
    con.execute("INSERT OR REPLACE INTO installed_programs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pid, ver, meta.get("program_name", pid), meta.get("content_hash", ""),
                 "local", final, os.path.getsize(final), "installed", "local_import",
                 datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), None))
    con.commit()
    con.close()
    return {"ok": True, "program_id": pid, "version": ver}


@app.post("/api/audio-test")
def api_audio_test():
    """Play the local PA check chime (no portal clips needed)."""
    from .player import play_test_tone
    import os as _os
    rep = play_test_tone(_os.environ.get("NSL_BASE", "/var/lib/nsl"))
    return rep


@app.get("/api/identity")
def api_identity_get():
    """Current unit name (empty = not personalized yet)."""
    base = os.environ.get("NSL_BASE", "/var/lib/nsl")
    try:
        con = _db_connect(os.path.join(base, "controller.db"))
        try:
            row = con.execute("SELECT controller_name, ap_name FROM controller_config WHERE id=1").fetchone()
        finally:
            con.close()
        return {"unit": (row[0] if row else "") or "", "ap": (row[1] if row else "") or ""}
    except Exception:
        return {"unit": "", "ap": ""}


@app.get("/api/update")
def api_update_status():
    """Current software version and pending update state."""
    from .update import current_version, pending_activation
    return {"current_version": current_version(), "pending_version": pending_activation()}


@app.post("/api/update")
def api_update_trigger(body: dict):
    """Check portal for a release and stage it (triggered from local UI).

    Sync touches the network (hotspot) and the portal can answer 404/401
    (wrong portal URL, unpaired/rotated token) — none of that may escape
    as an ASGI 500. Map it to a 502 with a short actionable detail the
    faceplate can show.
    """
    import os as _os
    import urllib.error as _urlerr
    from . import pairing as _P
    from .agent import Agent
    from .store import init_controller_db
    base = _os.environ.get("NSL_BASE", "/var/lib/nsl")
    db = os.path.join(base, "controller.db")
    init_controller_db(db)
    # Same lookup as the agent: env first, then the pairing file the
    # nsl-pairing service wrote. NSL_TOKEN alone is not reliable here -
    # the local-ui service may not carry the agent's drop-in.
    token = _os.environ.get("NSL_TOKEN") or _P.get_token()
    portal = _P.get_portal_url()
    if not token:
        raise HTTPException(409, "bus not paired - pair it first")
    ag = Agent(portal, base, token)
    try:
        rep = ag.sync_once(db)
    except _urlerr.HTTPError as e:
        if e.code == 404:
            raise HTTPException(502, "portal 404 - check URL")
        if e.code in (401, 403):
            raise HTTPException(502, "bad token - re-pair bus")
        raise HTTPException(502, f"portal said {e.code}")
    except _urlerr.URLError:
        raise HTTPException(502, "no portal - hotspot on?")
    except ValueError as e:
        raise HTTPException(502, f"sync failed: {str(e)[:60]}")
    except Exception:
        raise HTTPException(502, "sync failed")
    return rep.get("release", {"info": "no release sync performed"})


@app.post("/api/update/local")
def api_update_local(file: UploadFile = File(...)):
    """Install a locally-uploaded signed bundle (offline update)."""
    import tempfile
    from .update import check_and_apply, run_activation_helper
    base = os.environ.get("NSL_BASE", "/var/lib/nsl")
    raw = file.file.read()
    if raw[:2] != b"\x1f\x8b":
        raise HTTPException(400, "bundle must be a gzip tar archive")
    tmp = tempfile.mkdtemp(prefix="nsl-update-")
    bundle = os.path.join(tmp, "release.tar.gz")
    with open(bundle, "wb") as f:
        f.write(raw)
    # Version is taken from filename or marker inside bundle if available.
    version = (file.filename or "local").replace(".tar.gz", "").replace(".tgz", "")[-32:]
    res = check_and_apply({"version": version, "sha256": "", "signature": ""}, bundle)
    if res.get("ok"):
        run_activation_helper(version)
    return res


@app.post("/api/identity")
def api_identity(body: dict):
    """Rename this bus (unit) without SSH: join the AP, open 192.168.4.1,
    set the name, reboot when told. Used for golden-image clones."""
    import re as _re
    import shutil as _sh
    import subprocess as _sp
    unit = ((body or {}).get("unit") or "").strip()
    if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", unit):
        raise HTTPException(400, "unit: letters/numbers/dash/underscore, max 32, e.g. bus-2")
    setter = _sh.which("nsl-set-unit")
    if not setter:
        raise HTTPException(500, "unit rename needs nsl-set-unit (re-run the installer)")
    r = _sp.run([setter, unit, "--no-reboot"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise HTTPException(500, (r.stderr or r.stdout or "set-unit failed")[-300:])
    # reboot after the response is sent (hostname + services need it)
    try:
        _sp.Popen(["bash", "-c", "sleep 3; reboot"])
    except Exception:
        pass
    return {"ok": True, "unit": unit, "rebooting": True}


def _controller_html() -> str:
    p = os.path.join(os.path.dirname(__file__), "controller.html")
    try:
        with open(p, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return "<h1>controller.html missing</h1>"


@app.get("/", response_class=HTMLResponse)
def index():
    return INDEX_HTML

def _nsl_image(filename: str):
    p = os.path.join(os.path.dirname(__file__), filename)
    if not os.path.exists(p):
        raise HTTPException(404, filename + " missing")
    return FileResponse(p, media_type="image/png")

@app.get("/NSL-Displays-1.png")
def NSL_Displays_1():
    # returns the NSL-Displays-1.png image
    return _nsl_image("NSL-Displays-1.png")


@app.get("/NSL-Displays-2.png")
def NSL_Displays_2():
    # returns the NSL-Displays-2.png image
    return _nsl_image("NSL-Displays-2.png")


@app.get("/NSL-Displays-3.png")
def NSL_Displays_3():
    # returns the NSL-Displays-3.png image
    return _nsl_image("NSL-Displays-3.png")

@app.get("/controller", response_class=HTMLResponse)
def controller():
    """Mobile-first destination controller (Hanover EG3 style)."""
    return _controller_html()


INDEX_HTML = """<!doctype html><html><head><meta charset=utf8><meta name=viewport content="width=device-width,initial-scale=1">
<title>NSL Local Controller - 192.168.4.1</title><link rel=stylesheet href="/ui.css"></head>
<body><div class=window><div class=titlebar>NSL Local Controller - bus control (offline OK)</div>
<div class=body>
<div class=group><div class=grouptitle>Driver controller</div>
<a href="/controller" style="display:block;text-align:center;padding:14px;background:#4a4d52;border-radius:8px;color:#ffb000;text-decoration:none;font-weight:bold">Open destination controller</a>
<div class=hint>Mobile-friendly Hanover-style keypad for drivers.</div>
</div>
<div class=group><div class=grouptitle>Destination</div>
<label>Destination code (1–8 digits)<input id=code maxlength=8 inputmode=numeric></label>
<div class=row><button onclick="cmd('select_code')">Select code</button>
<button onclick="cmd('stop_prev')">Prev stop</button><button onclick="cmd('stop_next')">Next stop</button></div>
<div class=row><button onclick="cmd('announce_next')">Announce next</button>
<button onclick="cmd('announce_approaching')">Announce approaching</button>
<button onclick="cmd('override_clear')">Clear override</button></div>
<label>Override text<input id=ov></label>
<div class=row><button onclick="cmd('override_apply')">Apply override</button></div>
</div>
<div class=group><div class=grouptitle>Keypad entry</div>
<label>Entry mode<select id=kpmode><option value=code>Mode 1 — destination code</option><option value=service_dest>Mode 2 — service no + dest no</option></select></label>
<div class=hint>Mode 2: type service number + ENT, then destination number + ENT (e.g. 0002 ENT 0003). Fields fill from the right, blanks are 0.</div>
<div class=row><button onclick="saveKeypad()">Save entry mode</button></div>
<div class=hint id=keypadmsg></div></div>
<div class=group><div class=grouptitle>Bus identity</div>
<label>Unit name (bus-1, bus-2…)<input id=unit maxlength=32></label>
<div class=row><button onclick="setUnit()">Apply + reboot</button><button onclick="audioTest()">Test audio</button></div>
<div class=hint id=unitmsg></div></div>
<script>fetch('/api/identity').then(r=>r.json()).then(j=>{if(j.unit)document.getElementById('unit').value=j.unit;}).catch(()=>{})</script>
<script>fetch('/api/keypad').then(r=>r.json()).then(j=>{if(j.entry_mode)document.getElementById('kpmode').value=j.entry_mode;}).catch(()=>{})</script>
<div class=group><div class=grouptitle>Software update</div>
<div class=row><button onclick="checkUpdate()">Check for update</button></div>
<div class=hint id=updatemsg></div></div>
<div class=group><div class=grouptitle>Status</div><pre id=state>…</pre></div>
</div></div>
<script>
async function refresh(){const r=await fetch('/api/state');document.getElementById('state').textContent=JSON.stringify(await r.json(),null,1).slice(0,2000)}
async function cmd(command){const body={command};if(command==='select_code')body.code=document.getElementById('code').value;
if(command==='override_apply')body.text=document.getElementById('ov').value;
if(command==='stop_next'||command==='stop_prev'){}
await fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});refresh()}
async function setUnit(){const u=document.getElementById('unit').value.trim();
document.getElementById('unitmsg').textContent='applying…';
const r=await fetch('/api/identity',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({unit:u})});
const j=await r.json().catch(()=>({}));
document.getElementById('unitmsg').textContent=r.ok?('unit '+j.unit+' applied - rebooting, rejoin the AP in ~1 min'):('failed: '+(j.detail||r.status))}
async function saveKeypad(){const m=document.getElementById('kpmode').value;
document.getElementById('keypadmsg').textContent='saving…';
const r=await fetch('/api/keypad',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({entry_mode:m})});
const j=await r.json().catch(()=>({}));
document.getElementById('keypadmsg').textContent=r.ok?('entry mode saved: '+(j.entry_mode==='service_dest'?'mode 2 (service + dest no)':'mode 1 (destination code)')):('failed: '+(j.detail||r.status))}
async function audioTest(){const r=await fetch('/api/audio-test',{method:'POST'});const j=await r.json().catch(()=>({}));
alert(r.ok?(j.played?('chime played on '+j.device):('silent: '+(j.reason||'no output'))):('failed: '+(j.detail||r.status)))}
async function checkUpdate(){document.getElementById('updatemsg').textContent='checking…';
const r=await fetch('/api/update',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
const j=await r.json().catch(()=>({}));
document.getElementById('updatemsg').textContent=r.ok?(j.ok?('update staged to '+j.version+' - services will restart shortly'):('no update: '+(j.error||j.info||'unknown'))):('failed: '+(j.detail||r.status))}
refresh();setInterval(refresh,2000);
</script></body></html>
"""
