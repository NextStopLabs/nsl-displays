/* Visual board layout editor (plan.md 5.3c). No JSON typing required.
   Canvas at the display's real pixel size + live LED preview + properties panel.
   Uses globals api(), err(), esc() from app.js. */
"use strict";

const LayoutEditor = (() => {
  const FONT_H = { "pixel-small": 8, "pixel-medium": 12, "pixel-large": 20, "pixel-huge": 32, "mono-5x7": 7, "mono-6x8": 8 };
  const FONTS = Object.keys(FONT_H);
  const AMBER = "#FFB000";

  // ---------- Hanover bitmap fonts (server .Fnt files, 1:1 pixels, LSB = top) ----------
  // Standalone (no editor state): app.js Preview uses LayoutEditor.hanover too.
  const hanCache = {};
  const hanPending = {};
  const imgCache = {};
  function loadImage(src) {
    if (!src) return null;
    if (imgCache[src]) return imgCache[src];
    const im = new Image();
    im.src = src;
    imgCache[src] = im;
    return im;
  }
  function drawImageEl(g2, el, bx, by, bw, bh) {
    const im = loadImage(el.src);
    if (!im || !im.complete || !im.naturalWidth) return false;
    const keep = el.keep_aspect !== false;
    const iw = im.naturalWidth, ih = im.naturalHeight;
    let dw = bw, dh = bh, dx = bx, dy = by;
    if (keep) {
      const sc = Math.min(bw / iw, bh / ih);
      dw = iw * sc; dh = ih * sc;
      dx = bx + (bw - dw) / 2; dy = by + (bh - dh) / 2;
    }
    if (el.tint !== false) {
      // Tint on an isolated canvas: "source-in" keeps the fill wherever the
      // canvas is already opaque, so doing it on the shared canvas (which
      // has an opaque background) fills the whole element box. Isolated, it
      // only sees the image pixels - the tint overlays the image itself.
      const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(dw)); c.height = Math.max(1, Math.round(dh));
      const t = c.getContext("2d");
      t.drawImage(im, 0, 0, c.width, c.height);
      t.globalCompositeOperation = "source-in";
      t.fillStyle = el.colour || AMBER;
      t.fillRect(0, 0, c.width, c.height);
      g2.drawImage(c, dx, dy, dw, dh);
    } else {
      g2.drawImage(im, dx, dy, dw, dh);
    }
    return true;
  }
  const encFontId = (id) => String(id || "").split("/").map(encodeURIComponent).join("/");
  async function hanFetch(id) {
    const hit = hanCache[id];
    if (hit && !hit.failedAt) return hit;
    if (hanPending[id]) return hanPending[id];
    hanPending[id] = api(`/api/fonts/${encFontId(id)}`).then((r) => {
      hanCache[id] = r;
      delete hanPending[id];
      return r;
    }).catch((e) => {
      delete hanPending[id];
      // Transient failure only: previews keep rendering with the fallback
      // and retry on next access after the cooldown below. Never poison
      // the cache, or one blip means defaults until reload.
      hanCache[id] = { failedAt: Date.now() };
      throw e;
    });
    return hanPending[id];
  }
  function hanGet(id) {
    const hit = hanCache[id];
    if (hit && !hit.failedAt) return hit;
    // Cooldown so every animation frame doesn't refire a failing fetch.
    if (hit && hit.failedAt && Date.now() - hit.failedAt < 10000) return null;
    hanFetch(id).catch(() => {});
    return null;
  }
  function hanWidth(f, text, spacing) {
    let w = 0;
    const sp = spacing || 0;
    for (const ch of (text || "")) {
      const g = f.glyphs[String(ch.codePointAt(0))] || f.glyphs["63"];
      if (g) w += g[0] + sp;
    }
    return w;
  }
  const hanScale = (el) => Math.max(1, Math.min(8, parseInt((el && el.scale) || 1, 10) || 1));
  const hanSpacing = (el) => { const v = parseInt((el && el.spacing) || 0, 10); return isNaN(v) ? 0 : Math.max(-8, Math.min(16, v)); };
  // Scroll styles mirror pi/nsl_pi/renderer.py: "through" scrolls fully off
  // with a gap seam, "snap" stops with the last char visible, holds for the
  // end pause, then snaps back. Preview loops the hold/scroll/pause cycle.
  function scrollStyle(el) {
    const mode = el && el.scroll_mode === "snap" ? "snap" : "through";
    let gap = parseInt(el && el.scroll_gap != null ? el.scroll_gap : 8, 10);
    if (isNaN(gap)) gap = 8;
    gap = Math.max(0, Math.min(64, gap));
    let pause = parseFloat(el && el.scroll_pause != null ? el.scroll_pause : (mode === "snap" ? 1.5 : 0.5));
    if (isNaN(pause)) pause = mode === "snap" ? 1.5 : 0.5;
    pause = Math.max(0, Math.min(10, pause));
    return { mode, gap, pause };
  }
  function scrollOff(tw, bw, el, t) {
    const { mode, gap, pause } = scrollStyle(el);
    const travel = mode === "snap" ? Math.max(0, tw - bw) : Math.max(0, tw + gap);
    if (travel <= 0) return 0;
    const HOLD = 1.0, PXS = 20;
    const cycle = HOLD + travel / PXS + pause;
    const e = ((t % cycle) + cycle) % cycle;
    if (e < HOLD) return 0;
    return Math.min(travel, Math.floor((e - HOLD) * PXS));
  }
  function hanStrip(han, sc, text, colour, spacing) {
    const w1 = Math.max(1, hanWidth(han, text, spacing || 0)), h1 = han.height;
    const c1 = document.createElement("canvas");
    c1.width = w1; c1.height = h1;
    hanDraw(c1.getContext("2d"), han, text, 0, 0, colour, spacing);
    if (sc <= 1) return c1;
    // Direct scale-up with crisp NEAREST (no smoothing): glyphs render
    // exactly as the font designer drew them.
    const c2 = document.createElement("canvas");
    c2.width = w1 * sc; c2.height = h1 * sc;
    const s2 = c2.getContext("2d");
    s2.imageSmoothingEnabled = false;
    s2.drawImage(c1, 0, 0, w1, h1, 0, 0, w1 * sc, h1 * sc);
    return c2;
  }
  function hanDraw(g, f, text, x, y, colour, spacing) {
    g.fillStyle = colour || AMBER;
    let cx = Math.round(x);
    const y0 = Math.round(y), sp = spacing || 0;
    for (const ch of (text || "")) {
      const gl = f.glyphs[String(ch.codePointAt(0))] || f.glyphs["63"];
      if (!gl) continue;
      const cols = gl.slice(1);
      for (let dx = 0; dx < cols.length; dx++) {
        // BigInt: server column bitmasks can exceed 32 bits (fonts taller
        // than 31px). Plain >>=/& would wrap to 32-bit arithmetic shift and
        // stick at -1 forever, hanging the page in while (b).
        let b = BigInt(cols[dx] ?? 0), yy = y0;
        while (b) { if (b & 1n) g.fillRect(cx + dx, yy, 1, 1); yy++; b >>= 1n; }
      }
      cx += gl[0] + sp;
    }
  }
  const hanover = {
    list: async () => {
      if (hanover._list && hanover._list.length) return hanover._list;
      if (hanover._pending) return hanover._pending;
      hanover._pending = api("/api/fonts").then((r) => {
        hanover._list = r.fonts || [];
        hanover._pending = null;
        return hanover._list;
      }).catch(() => { hanover._pending = null; return hanover._list || []; });
      return hanover._pending;
    },
    get: hanGet, width: hanWidth, draw: hanDraw,
    isHan: (id) => typeof id === "string" && id.indexOf("han-") === 0,
  };
  let raf = 0;
  let ed = null; // editor state
  let openSeq = 0; // generation token: stale async opens abort instead of clobbering the live session

  function stop() { if (raf) cancelAnimationFrame(raf); raf = 0; ed = null; }

  function blank(w, h) {
    return { schema: 1, width: w, height: h, background: "#000000", page_seconds: 3,
             override: { mode: "replace", replaces: "dest", hide: [] }, elements: [] };
  }
  function autofit(w, h, af) {
    af = af || {};
    const nw = Math.max(16, Math.round(w * 70 / 240)), dh = Math.max(8, Math.round(h * 25 / 40));
    return { schema: 1, width: w, height: h, background: "#000000",
      page_seconds: af.page_seconds || 3,
      override: { mode: "replace", replaces: "dest", hide: [] },
      elements: [
        { type: "field", field: "num", x: 0, y: 0, w: nw, h: h, font: af.num_font || "han-Hanover/19px/19x12-Bold-x2", colour: AMBER,
          align: "centre", valign: "middle", scroll: "none", flash_ms: 0, page: 1, show_if: "always", scale: af.num_scale || 1, spacing: af.spacing != null ? af.spacing : 1, invert: false },
        { type: "field", field: "dest", x: nw, y: 0, w: w - nw, h: dh, font: af.dest_font || "han-Hanover/24px/24x23-Bold", colour: AMBER,
          align: "centre", valign: "middle", scroll: "if_too_long", flash_ms: 0, page: 1, show_if: "always", scale: 1, spacing: af.spacing != null ? af.spacing : 1, invert: false },
        { type: "field", field: "via", x: nw, y: dh, w: w - nw, h: h - dh, font: af.via_font || "han-Hanover/16px/16x10-Narrow", colour: AMBER,
          align: "centre", valign: "middle", scroll: "if_too_long", flash_ms: 0, page: 1, show_if: "has_text", scale: 1, spacing: af.spacing != null ? af.spacing : 1, invert: false } ] };
  }

  // One pages system: the destination's board pages rotate every
  // page_seconds. Each board page can have its own full layout stored in
  // `layout.page_elements[position]`; missing key falls back to `elements`.
  function slotFor(lay, t) {
    return Math.floor(t / (parseFloat(lay.page_seconds) || 3));
  }
  function orderedBoardPages() {
    return [...(ed.pages || [])].sort((a, b) => (a.position || 0) - (b.position || 0));
  }
  function tabPage() {
    if (!ed || !ed.pages) return null;
    return ed.pages.find((p) => p.position === ed.tab) || null;
  }
  function tabSecsLabel(pg) {
    const v = parseFloat(pg && pg.seconds);
    return v > 0 ? ` · ${v}s` : "";
  }
  function boardPosForSlot(slot) {
    const ordered = orderedBoardPages();
    if (!ordered.length) return 0;
    const pg = ordered[slot % ordered.length];
    return (pg && pg.position) || ((slot % ordered.length) + 1);
  }
  function activePageElements(lay, pos) {
    const pe = lay.page_elements || {};
    return pe[pos] || pe[String(pos)] || lay.elements || [];
  }
  function switchBoardTab(newPos) {
    if (!ed || !ed.lay) return;
    const pe = ed.lay.page_elements || (ed.lay.page_elements = {});
    // stash current tab's elements back into its page slot
    pe[ed.tab] = ed.lay.elements;
    ed.tab = newPos;
    // load the new tab, seeding from the previous tab if it has no layout yet
    if (!pe[newPos]) pe[newPos] = JSON.parse(JSON.stringify(ed.lay.elements || []));
    ed.lay.elements = pe[newPos];
    ed.sel = (ed.lay.elements || []).length ? 0 : -1;
    updateStatus(); drawEditor(); renderProps(); renderOverride(); syncPageTab();
  }
  function ensurePageLayouts() {
    // Seed each board page with its own copy of the default layout.
    // If an old layout used per-element `pages` arrays, migrate those
    // into separate page layouts now.
    if (!ed.lay) return;
    const ordered = orderedBoardPages();
    if (ordered.length <= 1) return;
    const pe = ed.lay.page_elements || (ed.lay.page_elements = {});
    const legacy = (ed.lay.elements || []).some((e) => e.pages && e.pages.length);
    for (const pg of ordered) {
      const pos = pg.position;
      if (pe[pos]) continue;
      if (legacy) {
        pe[pos] = (ed.lay.elements || []).filter((e) =>
          !e.pages || !e.pages.length || e.pages.indexOf(pos) >= 0
        ).map((e) => { const c = JSON.parse(JSON.stringify(e)); delete c.pages; return c; });
      } else {
        pe[pos] = JSON.parse(JSON.stringify(ed.lay.elements || []));
      }
    }
    ed.lay.elements = pe[ed.tab] || pe[ordered[0].position] || ed.lay.elements;
  }
  function renderBoardTabs() {
    const box = document.getElementById("lay-boardtabs");
    if (!box || !ed) return;
    const ordered = orderedBoardPages();
    const mv = document.getElementById("lay-tabmove");
    if (mv) mv.style.display = ordered.length > 1 ? "" : "none";
    if (ordered.length <= 1) { box.innerHTML = `<span class=hint>Single board page.</span>`; return; }
    box.innerHTML = ordered.map((pg) =>
      `<button class="${ed.tab === pg.position ? "on" : ""}" data-btab="${pg.position}" title="Arrange board page ${pg.position}${tabSecsLabel(pg) || " (default time)"}">P${pg.position}${tabSecsLabel(pg)}</button>`).join("");
    box.querySelectorAll("[data-btab]").forEach((b) => b.onclick = () => {
      switchBoardTab(parseInt(b.dataset.btab, 10));
    });
  }
  function syncPageSeconds() {
    const box = document.getElementById("lay-seconds");
    if (box && ed && ed.lay) ed.lay.page_seconds = Math.max(1, parseInt(box.value || "3", 10));
  }
  function syncPageTab() {
    const box = document.getElementById("lay-pageseconds");
    if (!box || !ed) return;
    const pg = tabPage();
    if (!pg || !pg.id) {
      box.value = "";
      box.disabled = true;
      box.title = pg ? "Save this board page first (Destinations tab), then set its time" : "";
      return;
    }
    box.disabled = false;
    box.title = "";
    const v = parseFloat(pg.seconds);
    box.value = v > 0 ? String(v) : "";
  }
  async function savePageTabSeconds() {
    const box = document.getElementById("lay-pageseconds");
    if (!box || !ed) return;
    const pg = tabPage();
    errFn("");
    if (!pg || !pg.id) { errFn("Save this board page first (Destinations tab), then set its time."); syncPageTab(); return; }
    const raw = (box.value || "").trim();
    let seconds = null;
    if (raw !== "") {
      seconds = parseFloat(raw);
      if (!(seconds >= 0.5 && seconds <= 600)) { errFn("Page seconds must be 0.5-600 or blank."); syncPageTab(); return; }
    }
    // Optimistic local update so preview labels refresh instantly; the
    // authoritative save below overwrites on mismatch via reload.
    pg.seconds = seconds;
    updateStatus();
    try {
      await ed.apiFn(`/api/destination-pages/${pg.id}`, { method: "PUT", body: { seconds } });
    } catch (e) { errFn(String(e.message || e)); }
  }
  function syncOverflow() {
    const box = document.getElementById("lay-overflow");
    if (box && ed && ed.lay) {
      if (box.checked) ed.lay.allow_overflow = true;
      else delete ed.lay.allow_overflow;
    }
  }
  function syncLayoutSettings() {
    const s = document.getElementById("lay-seconds"), o = document.getElementById("lay-overflow");
    if (ed && ed.lay) {
      if (s) s.value = ed.lay.page_seconds || 3;
      if (o) o.checked = !!ed.lay.allow_overflow;
    }
  }
  function clampElToDisplay(el, W, H) {
    // Move/resize an element box inside a WxH display (mirrors
    // nslprog.layouts rescaling on the backend).
    if (!el || typeof el !== "object") return;
    el.x = Math.max(0, Math.min(Number.isFinite(+el.x) ? Math.round(+el.x) : 0, W - 1));
    el.y = Math.max(0, Math.min(Number.isFinite(+el.y) ? Math.round(+el.y) : 0, H - 1));
    el.w = Math.max(1, Number.isFinite(+el.w) ? Math.round(+el.w) : 1);
    el.h = Math.max(1, Number.isFinite(+el.h) ? Math.round(+el.h) : 1);
    if (el.x + el.w > W) el.w = Math.max(1, W - el.x);
    if (el.y + el.h > H) el.h = Math.max(1, H - el.y);
  }
  function elOutside(el, W, H) {
    return !el || typeof el !== "object" || !(Number.isFinite(+el.x) && Number.isFinite(+el.y) &&
      Number.isFinite(+el.w) && Number.isFinite(+el.h)) ||
      el.x < 0 || el.y < 0 || el.w <= 0 || el.h <= 0 || el.x + el.w > W || el.y + el.h > H;
  }
  function visible(el, fields, ovActive) {
    const sh = el.show_if || "always";
    if (sh === "always") return true;
    if (sh === "has_text") return el.type === "field" ? !!fields[el.field] : !!el.text;
    if (sh === "override_active") return ovActive;
    if (sh === "override_inactive") return !ovActive;
    return true;
  }
  function elText(el, fields, ovText, lay) {
    const ov = lay.override || {};
    if (ovText && el.type === "field" && (ov.replaces || "dest") === el.field &&
        ["replace", "hide_others", "full"].includes(ov.mode || "replace")) return ovText;
    if (el.type === "text") return el.text || "";
    return fields[el.field] || "";
  }
  function hideSet(lay, ovActive) {
    const ov = lay.override || {};
    if (!ovActive) return new Set();
    if (ov.mode === "hide_others") {
      const keep = ov.replaces || "dest";
      const s = new Set();
      for (const e of (lay.elements || [])) if (e.field !== keep) s.add(e.field);
      return s;
    }
    return new Set(ov.hide || []);
  }

  function fontPx(el) {
    const fh = FONT_H[el.font] || 12;
    const hh = parseInt(el.h || 12, 10);
    return hh > 4 ? Math.min(hh - 2, fh + 4) : fh;
  }
  function cssAlign(a) { return a === "centre" || a === "center" ? "center" : (a === "right" ? "right" : "left"); }

  // ---------- Photoshop-style alignment guides ----------
  // While dragging/resizing, the moved edges/centre are compared with other
  // elements' edges/centre and the display's edges/centre. Within SNAP px the
  // element snaps and a magenta guide line is drawn at the shared line.
  const SNAP = 3;
  let guides = { v: [], h: [] };
  function clearGuides() { guides = { v: [], h: [] }; }
  function guideTargets(skipEl) {
    const lay = ed.lay;
    const vs = [0, lay.width / 2, lay.width];
    const hs = [0, lay.height / 2, lay.height];
    for (const e of (lay.elements || [])) {
      if (e === skipEl) continue;
      vs.push(e.x, e.x + e.w / 2, e.x + e.w);
      hs.push(e.y, e.y + e.h / 2, e.y + e.h);
    }
    return { vs, hs };
  }
  function snapAxis(edges, targets) {
    let best = null;
    for (const p of edges) {
      for (const t of targets) {
        const d = t - p;
        if (Math.abs(d) <= SNAP && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, t };
      }
    }
    return best;
  }
  function matchedLines(edges, targets, out) {
    for (const p of edges) {
      for (const t of targets) {
        if (Math.abs(t - p) < 0.5 && out.indexOf(t) < 0) out.push(t);
      }
    }
  }
  function applySnap(el, mode) {
    clearGuides();
    const { vs, hs } = guideTargets(el);
    if (mode === "move") {
      const bx = snapAxis([el.x, el.x + el.w / 2, el.x + el.w], vs);
      const by = snapAxis([el.y, el.y + el.h / 2, el.y + el.h], hs);
      if (bx) el.x += bx.d;
      if (by) el.y += by.d;
    } else { // resize: the moving bottom-right corner snaps
      const bx = snapAxis([el.x + el.w], vs);
      const by = snapAxis([el.y + el.h], hs);
      if (bx) el.w = Math.max(1, el.w + bx.d);
      if (by) el.h = Math.max(1, el.h + by.d);
    }
    matchedLines([el.x, el.x + el.w / 2, el.x + el.w], vs, guides.v);
    matchedLines([el.y, el.y + el.h / 2, el.y + el.h], hs, guides.h);
  }

  // ---------- editor canvas (clean boxes) ----------
  function drawEditor() {
    if (!ed) return;
    const { lay, scale } = ed;
    const cv = document.getElementById("lay-canvas");
    cv.width = lay.width * scale; cv.height = lay.height * scale;
    const g = cv.getContext("2d");
    g.fillStyle = "#141414"; g.fillRect(0, 0, cv.width, cv.height);
    g.strokeStyle = "#2c2c2c"; g.lineWidth = 1;
    for (let x = 0; x <= lay.width; x += 8) { g.beginPath(); g.moveTo(x * scale + .5, 0); g.lineTo(x * scale + .5, cv.height); g.stroke(); }
    for (let y = 0; y <= lay.height; y += 8) { g.beginPath(); g.moveTo(0, y * scale + .5); g.lineTo(cv.width, y * scale + .5); g.stroke(); }
    (lay.elements || []).forEach((el, i) => {
      const sel = i === ed.sel;
      const inv = el.invert;
      g.fillStyle = inv ? (el.colour || AMBER) : (sel ? "rgba(255,176,0,.28)" : "rgba(255,176,0,.12)");
      g.fillRect(el.x * scale, el.y * scale, el.w * scale, el.h * scale);
      g.strokeStyle = sel ? "#ff4444" : AMBER; g.lineWidth = sel ? 2 : 1;
      g.strokeRect(el.x * scale, el.y * scale, el.w * scale, el.h * scale);
      if (el.type === "image") {
        if (drawImageEl(g, el, el.x * scale, el.y * scale, el.w * scale, el.h * scale)) {
          if (sel) {
            g.strokeStyle = "#ff4444"; g.lineWidth = 2;
            g.strokeRect(el.x * scale, el.y * scale, el.w * scale, el.h * scale);
          }
          return;
        }
      }
      g.fillStyle = inv ? "#000" : (sel ? "#fff" : AMBER);
      g.font = `${Math.max(9, 3 * scale)}px monospace`;
      g.textBaseline = "top"; g.textAlign = "left";
      const label = (el.type === "field" ? el.field : el.type === "image" ? "image" : (el.text || "text").slice(0, 10)) + (inv ? " inv" : "");
      g.fillText(label, el.x * scale + 2, el.y * scale + 2);
      if (sel) {
        g.fillStyle = "#ff4444";
        g.fillRect((el.x + el.w) * scale - 5, (el.y + el.h) * scale - 5, 10, 10);
      }
    });
    // Smart guides on top, Photoshop magenta, half-pixel offset for a crisp line
    if (guides.v.length || guides.h.length) {
      g.strokeStyle = "#ff00ff"; g.lineWidth = 1;
      for (const x of guides.v) { g.beginPath(); g.moveTo(Math.round(x * scale) + .5, 0); g.lineTo(Math.round(x * scale) + .5, cv.height); g.stroke(); }
      for (const y of guides.h) { g.beginPath(); g.moveTo(0, Math.round(y * scale) + .5); g.lineTo(cv.width, Math.round(y * scale) + .5); g.stroke(); }
    }
  }

  // ---------- LED preview ----------
  function drawPreview(t) {
    if (!ed) return;
    const { lay, ovText, pscale } = ed;
    const off = document.createElement("canvas");
    off.width = lay.width; off.height = lay.height;
    const g = off.getContext("2d");
    g.fillStyle = lay.background || "#000000";
    g.fillRect(0, 0, off.width, off.height);
    const ovActive = !!ovText;
    const ov = lay.override || {};
    // One pages system: the destination's board pages rotate every
    // page_seconds, but inside the layout editor the preview stays locked
    // to the selected board tab so the user edits exactly what they see.
    // The main Preview tab (app.js) does the real rotation.
    const slot = slotFor(lay, t);
    let fields = ed.fields;
    let boardPos = 0;
    let boardLabel = "";
    if (ed.pages && ed.pages.length) {
      const ordered = orderedBoardPages();
      boardPos = ed.tab || ordered[0].position;
      const pg = ordered.find((p) => p.position === boardPos) || ordered[0];
      fields = Object.assign({}, ed.fields, { via: pg.via || "", dest: pg.dest || "" });
      boardLabel = ordered.length > 1
        ? `Board P${pg.position} of ${ordered.length}` : "";
    } else {
      boardPos = boardPosForSlot(slot);
    }
    const previewEls = activePageElements(lay, boardPos) || [];
    if (ov.mode === "full" && ovActive) {
      const ovEl = previewEls.find((e) => e.field === (ov.replaces || "dest"));
      const ovHan = ovEl && hanover.isHan(ovEl.font) ? hanGet(ovEl.font) : null;
      if (ovHan) {
        hanDraw(g, ovHan, ovText, 2, Math.floor(lay.height / 2 - ovHan.height / 2), AMBER);
      } else {
        g.fillStyle = AMBER; g.font = `${Math.floor(lay.height / 2)}px monospace`;
        g.textBaseline = "middle"; g.textAlign = "left";
        g.fillText(ovText, 2, lay.height / 2);
      }
    } else {
      const hide = hideSet(lay, ovActive);
      for (const el of previewEls) {
        if (el.field && hide.has(el.field)) continue;
        if (!visible(el, fields, ovActive)) continue;
        if (el.type === "image") {
          drawImageEl(g, el, el.x, el.y, el.w, el.h);
          continue;
        }
        if (el.flash_ms && (Math.floor(t * 1000) % (el.flash_ms * 2)) >= el.flash_ms) continue;
        const text = elText(el, fields, ovText, lay);
        if (!text) continue;
        const han = hanover.isHan(el.font) ? hanGet(el.font) : null;
        const px = fontPx(el);
        const sc = hanScale(el); // honoured by han bitmaps and built-in fonts alike
        g.font = `${px * sc}px monospace`;
        const ink = el.colour || AMBER;
        const paper = lay.background || "#000000";
        g.textBaseline = el.valign === "middle" ? "middle" : (el.valign === "bottom" ? "bottom" : "top");
        g.textAlign = cssAlign(el.align || "left");
        const bx = el.x, by = el.y, bw = el.w, bh = el.h;
        const ty = el.valign === "middle" ? by + bh / 2 : (el.valign === "bottom" ? by + bh : by);
        const hsp = han ? hanSpacing(el) : 0;
        const tw = han ? hanWidth(han, text, hsp) * sc : g.measureText(text).width;
        const needScroll = el.scroll === "always" || (el.scroll === "if_too_long" && tw > bw);
        // Inverted boxes fill with the element colour and draw text in black.
        if (el.invert && !needScroll) {
          g.fillStyle = ink; g.fillRect(bx, by, bw, bh);
        }
        // No clipping for static text: ink may legally overflow its box (wide
        // glyphs, tall fonts) and the bus shows it. Only scrolling crops.
        if (!needScroll) {
          if (han) {
            const sh = han.height * sc;
            const y0 = el.valign === "middle" ? by + Math.floor((bh - sh) / 2)
              : (el.valign === "bottom" ? by + bh - sh : by);
            let tx = bx + 1;
            if (el.align === "centre" || el.align === "center") tx = bx + Math.floor((bw - tw) / 2);
            if (el.align === "right") tx = bx + bw - tw;
            g.drawImage(hanStrip(han, sc, text, el.invert ? paper : ink, hsp), tx, y0);
          } else {
            g.fillStyle = el.invert ? paper : ink;
            let tx = bx + 1;
            if (g.textAlign === "center") tx = bx + bw / 2;
            if (g.textAlign === "right") tx = bx + bw - 1;
            g.fillText(text, tx, ty);
          }
          continue;
        }
        g.save();
        g.beginPath(); g.rect(bx, by, bw, bh); g.clip();
        if (el.invert) { g.fillStyle = ink; g.fillRect(bx, by, bw, bh); }
        if (han) {
          const sh = han.height * sc;
          const y0 = el.valign === "middle" ? by + Math.floor((bh - sh) / 2)
            : (el.valign === "bottom" ? by + bh - sh : by);
          const offx = scrollOff(tw, bw, el, t);
          const strip = hanStrip(han, sc, text, el.invert ? paper : ink, hsp);
          const s2 = document.createElement("canvas");
          s2.width = Math.ceil(tw + bw); s2.height = bh;
          s2.getContext("2d").drawImage(strip, 0, Math.max(0, y0 - by));
          g.drawImage(s2, offx, 0, bw, bh, bx, by, bw, bh);
        } else {
          g.fillStyle = el.invert ? paper : ink;
          const offx = scrollOff(tw, bw, el, t);
          let tx = bx + bw - offx;
          if (g.textAlign === "center") tx = bx + bw / 2 - offx + (tw + bw) / 2 - tw / 2;
          if (g.textAlign === "right") tx = bx + bw - offx;
          if (g.textAlign === "left") tx = bx - offx;
          g.fillText(text, tx, ty);
        }
        g.restore();
      }
    }
    const cv = document.getElementById("lay-preview");
    if (!cv) return;
    cv.width = lay.width * pscale; cv.height = lay.height * pscale;
    const p = cv.getContext("2d");
    p.imageSmoothingEnabled = false;
    p.drawImage(off, 0, 0, cv.width, cv.height);
    p.fillStyle = "rgba(0,0,0,.45)";
    for (let x = 0; x < cv.width; x += pscale) p.fillRect(x, 0, 1, cv.height);
    for (let y = 0; y < cv.height; y += pscale) p.fillRect(0, y, cv.width, 1);
    const pg = document.getElementById("lay-page");
    if (pg) pg.textContent = boardLabel;
  }

  function loop(t) {
    if (!ed) return;
    drawPreview(t / 1000);
    raf = requestAnimationFrame(loop);
  }

  // ---------- properties panel ----------
  function fontBase(font) {
    // Basename without any folder prefix: han-Hanover/16px/16x10-N -> 16x10-N.
    const full = String(font || "").replace(/^han-/, "");
    const base = full.split("/").pop() || full;
    return base;
  }
  function fontSizeKey(font) {
    if (FONTS.includes(font)) return font;
    // Standard Hanover names begin with the pixel height as two digits
    // (matched on the basename so grouped ids behave like flat ones).
    // Non-numeric basenames (e.g. RC) keep their full id.
    const m = fontBase(font).match(/^(\d{2})/);
    return m ? "han-" + m[1] : (font || "");
  }
  function fontSizeOptions(selectedFont) {
    const han = (ed.hanIds || []).filter((f) => typeof f === "string" && f.startsWith("han-"));
    const groups = new Map();
    for (const f of han) {
      const key = fontSizeKey(f);
      if (!groups.has(key)) {
        const digits = key.match(/^han-(\d+)$/);
        groups.set(key, digits ? `Hanover ${digits[1]} px` : key.replace("han-", "Hanover "));
      }
    }
    const sizes = [
      { key: "pixel-small", label: "Built-in 8 px" },
      { key: "pixel-medium", label: "Built-in 12 px" },
      { key: "pixel-large", label: "Built-in 20 px" },
      { key: "pixel-huge", label: "Built-in 32 px" },
      { key: "mono-5x7", label: "Built-in 5×7" },
      { key: "mono-6x8", label: "Built-in 6×8" },
      ...[...groups.keys()].sort().map((k) => ({ key: k, label: groups.get(k) }))
    ];
    const sel = fontSizeKey(selectedFont);
    let opts = sizes.map((s) => `<option value="${esc(s.key)}"${s.key === sel ? " selected" : ""}>${esc(s.label)}</option>`);
    // A font id from the file that no size group covers (e.g. a legacy flat
    // id) must still show as selected - not silently fall through to the
    // first option.
    if (selectedFont && !sizes.some((s) => s.key === sel))
      opts.unshift(`<option value="${esc(selectedFont)}" selected>${esc(legacyLabel(selectedFont))}</option>`);
    return opts.join("");
  }
  function fontStyleOptions(selectedFont) {
    const size = fontSizeKey(selectedFont);
    if (FONTS.includes(size)) {
      return `<option value="${esc(size)}" selected>${esc(size)}</option>`;
    }
    // For numeric sizes, list every font whose basename starts with that
    // size prefix (across folders). For non-numeric full-id groups, list
    // fonts with the same group key.
    const numeric = /^han-\d+$/.test(size);
    const digits = numeric ? size.replace(/^han-/, "") : "";
    const han = (ed.hanIds || []).filter((f) => typeof f === "string" &&
      (numeric ? fontBase(f).startsWith(digits) : fontSizeKey(f) === size));
    let opts = han.map((f) => {
      const label = styleLabel(f);
      return `<option value="${esc(f)}"${f === selectedFont ? " selected" : ""}>${esc(label)}</option>`;
    });
    // The font in the file may be a legacy flat id that is not in the
    // server list (rendering resolves it); keep it selected instead of
    // defaulting to the first style in the group.
    if (selectedFont && !han.includes(selectedFont))
      opts.unshift(`<option value="${esc(selectedFont)}" selected>${esc(legacyLabel(selectedFont))}</option>`);
    return opts.join("");
  }
  function legacyLabel(font) {
    // Dropdown label for an id that is not in the server font list.
    const known = (ed.hanIds || []).includes(font);
    if (known) return styleLabel(font);
    const stem = String(font || "").replace(/^han-/, "");
    return hanover.isHan(font) ? `${stem} (legacy)` : stem;
  }
  function styleSuffix(font) {
    // For numeric ids return the part after the leading two digits;
    // for non-numeric ids return the whole stem (basename).
    const base = fontBase(font);
    const m = base.match(/^(\d{2})(.*)$/);
    if (m) return m[2] || font;
    return base || font;
  }
  function styleLabel(font) {
    // Show the folder so same basenames in different groups stay distinct:
    // Hanover/16px/16x10-N -> "16px/16x10-N" style part.
    const full = String(font || "").replace(/^han-/, "");
    const slash = full.lastIndexOf("/");
    const folder = slash >= 0 ? full.slice(0, slash) : "";
    const suffix = styleSuffix(font);
    const shortFolder = folder ? folder.split("/").slice(-2).join("/") : "";
    if (!suffix || suffix === font) return shortFolder ? `${shortFolder}/${fontBase(font)}` : fontBase(font);
    return shortFolder ? `${shortFolder}/…${suffix}` : suffix;
  }
  function stylesForSize(size) {
    if (FONTS.includes(size)) return [size];
    const numeric = /^han-\d+$/.test(size);
    const digits = numeric ? size.replace(/^han-/, "") : "";
    return (ed.hanIds || []).filter((f) => typeof f === "string" &&
      (numeric ? fontBase(f).startsWith(digits) : fontSizeKey(f) === size));
  }
  function renderProps() {
    const box = document.getElementById("lay-props");
    const list = document.getElementById("lay-ellist");
    if (!box) return;
    const els = ed.lay.elements || [];
    list.innerHTML = els.map((e, i) => {
      const name = e.type === "field" ? e.field : e.type === "image" ? "image" : "text";
      return `<option value="${i}"${i === ed.sel ? " selected" : ""}>#${i + 1} ${name}</option>`;
    }).join("");
    const el = els[ed.sel];
    if (!el) { box.innerHTML = "<p class=hint>Select an element on the canvas or list, or add one.</p>"; return; }
    const num = (k, label, opts = "") => `<div><label>${label}</label><input data-p=${k} type=number ${opts} value="${el[k] ?? 0}"></div>`;
    const isImage = el.type === "image";
    const fieldSelect = el.type === "field"
      ? `<select data-p=field>${["num", "via", "dest", ...ed.extraKeys].map((f) => `<option${f === el.field ? " selected" : ""}>${f}</option>`).join("")}</select>`
      : `<input data-p=text value="${esc(el.text || "")}">`;
    const imageSection = isImage ? `
      <div class="props-section"><div class="props-title">Image</div>
        <div class=row style="align-items:center">
          <div style="width:64px;height:64px;background:#141414;border:1px solid #444;display:flex;align-items:center;justify-content:center">
            ${el.src ? `<img src="${esc(el.src)}" style="max-width:60px;max-height:60px;image-rendering:pixelated">` : ""}
          </div>
          <div class=col>
            <input id=lay-replaceimg type=file accept="image/png,image/bmp,image/x-windows-bmp" style="display:none">
            <button id=lay-replaceimg-btn type=button>Replace image</button>
            <div class=row style="margin-top:6px">
              <label style="display:flex;align-items:center;gap:6px;cursor:pointer"><input type=checkbox data-p=keep_aspect${el.keep_aspect !== false ? " checked" : ""}> Keep aspect ratio</label>
              <label style="display:flex;align-items:center;gap:6px;cursor:pointer"><input type=checkbox data-p=tint${el.tint !== false ? " checked" : ""}> Tint to colour</label>
            </div>
            <div class=row style="margin-top:6px"><label style="display:flex;align-items:center;gap:6px">Tint colour <input data-p=colour type=color value="${/^#[0-9a-fA-F]{6}$/.test(el.colour || "") ? el.colour : "#FFB000"}"></label></div>
          </div>
        </div>
      </div>` : "";
    const textAppearance = !isImage ? `
      <div class="props-section"><div class="props-title">Appearance</div>
        <div class=row>
          <div style="flex:0 0 130px"><label>Font size</label><select data-p=font-size>${fontSizeOptions(el.font)}</select></div>
          <div class=col><label>Font style</label><select data-p=font-style>${fontStyleOptions(el.font)}</select></div>
          <div style="flex:0 0 80px"><label>Colour</label><input data-p=colour type=color value="${/^#[0-9a-fA-F]{6}$/.test(el.colour || "") ? el.colour : "#FFB000"}"></div>
        </div>
        <div class=row>
          <div style="flex:0 0 110px"><label>Align</label><select data-p=align>${["left", "centre", "right"].map((a) => `<option${a === el.align ? " selected" : ""}>${a}</option>`).join("")}</select></div>
          <div style="flex:0 0 110px"><label>Valign</label><select data-p=valign>${["top", "middle", "bottom"].map((a) => `<option${a === el.valign ? " selected" : ""}>${a}</option>`).join("")}</select></div>
          <div style="flex:0 0 90px"><label>Scale</label><input data-p=scale type=number min=1 max=8 value="${el.scale || 1}"></div>
          <div style="flex:0 0 90px"><label>Spacing</label><input data-p=spacing type=number min=-8 max=16 value="${el.spacing || 0}"></div>
        </div>
        ${ed.hanIds === null ? `<div class=hint>Loading Hanover fonts…</div>` : ""}
      </div>` : "";
    const textBehaviour = !isImage ? `
      <div class=row>
        <div style="flex:0 0 130px"><label>Scroll</label><select data-p=scroll>${["none", "always", "if_too_long"].map((a) => `<option${a === el.scroll ? " selected" : ""}>${a}</option>`).join("")}</select></div>
        <div style="flex:0 0 130px"><label>Scroll style</label><select data-p=scroll_mode>${[["through", "Scrolls off"], ["snap", "Stops at end"]].map(([v, l]) => `<option value="${v}"${(el.scroll_mode || "through") === v ? " selected" : ""}>${l}</option>`).join("")}</select></div>
        <div style="flex:0 0 100px"><label>Flash ms</label><input data-p=flash_ms type=number min=0 step=100 value="${el.flash_ms || 0}"></div>
        <div style="flex:0 0 70px;display:flex;align-items:flex-end"><label style="display:flex;align-items:center;gap:6px;cursor:pointer"><input type=checkbox data-p=invert${el.invert ? " checked" : ""}> Invert</label></div>
      </div>
      <div class=row>
        <div style="flex:0 0 130px"><label>Seam gap (px)</label><input data-p=scroll_gap type=number min=0 max=64 step=1 value="${el.scroll_gap ?? 8}"></div>
        <div style="flex:0 0 130px"><label>End pause (s)</label><input data-p=scroll_pause type=number min=0 max=10 step=0.5 value="${el.scroll_pause ?? ((el.scroll_mode === "snap") ? 1.5 : 0.5)}"></div>
      </div>
      <div class=hint>Through = current: scrolls fully off with a gap seam. Snap = scrolls until the last char is just visible, holds for the end pause, then snaps back to the start.</div>` : "";
    box.innerHTML = `
      <div class="props-section"><div class="props-title">Position &amp; size</div>
        <div class=row>${num("x", "X")}${num("y", "Y")}${num("w", "Width")}${num("h", "Height")}</div>
      </div>
      <div class="props-section"><div class="props-title">Content</div>
        <div class=row>
          <div style="flex:0 0 110px"><label>Type</label><select data-p=type><option value="field"${el.type === "field" ? " selected" : ""}>field</option><option value="text"${el.type === "text" ? " selected" : ""}>fixed text</option><option value="image"${isImage ? " selected" : ""}>image</option></select></div>
          <div class=col><label>${el.type === "field" ? "Field" : el.type === "image" ? "Image" : "Fixed text"}</label>${isImage ? `<span class=hint>${esc(el.src ? (el.src.split(",").pop() || "").slice(0, 40) : "no image")}</span>` : fieldSelect}</div>
        </div>
      </div>
      ${imageSection}
      ${textAppearance}
      <div class="props-section"><div class="props-title">Behaviour</div>
        <div class=row>
          <div class=col><label>Show if</label><select data-p=show_if>${["always", "has_text", "override_active", "override_inactive"].map((a) => `<option${(el.show_if || "always") === a ? " selected" : ""}>${a}</option>`).join("")}</select></div>
          ${textBehaviour}
        </div>
      </div>
      <div class="row actions" style="margin-top:14px"><button id=lay-del class=danger>Delete element</button></div>`;
    box.querySelectorAll("[data-p]").forEach((inp) => inp.addEventListener("change", () => {
      const k = inp.dataset.p;
      let v = inp.type === "checkbox" ? inp.checked : inp.value;
      if (["x", "y", "w", "h", "flash_ms", "scale", "spacing", "scroll_gap"].includes(k))
        v = k === "scale" ? Math.min(8, Math.max(1, parseInt(v || "1", 10) || 1))
          : k === "spacing" ? Math.min(16, Math.max(-8, parseInt(v || "0", 10) || 0))
          : k === "scroll_gap" ? Math.min(64, Math.max(0, parseInt(v || "0", 10) || 0))
          : Math.max(k === "w" || k === "h" ? 1 : 0, parseInt(v || "0", 10));
      if (k === "scroll_pause")
        v = Math.min(10, Math.max(0, parseFloat(v || "0") || 0));
      if (k === "font-size") {
        const styles = stylesForSize(v);
        // Keep the element's own family when the size group spans folders
        // (BigBus, Johnston100… also share sizes); Hanover beats the rest.
        const prevFolder = String(el.font || "").replace(/^han-/, "").split("/").slice(0, -1).join("/");
        const rank = (f) => {
          const folder = String(f).replace(/^han-/, "").split("/").slice(0, -1).join("/");
          if (prevFolder && folder === prevFolder) return 0;
          return folder === "Hanover" ? 1 : 2;
        };
        styles.sort((a, b) => rank(a) - rank(b) || (a < b ? -1 : 1));
        const newFont = styles[0] || v;
        if (el.font === newFont) return;
        el.font = newFont;
      } else if (k === "font-style") {
        if (el.font === v) return;
        el.font = v;
      } else if (["w", "h"].includes(k) && el.type === "image" && el.keep_aspect !== false && el.aspect) {
        // preserve aspect ratio when resizing an image
        el[k] = v;
        if (k === "w") el.h = Math.max(1, Math.round(el.w / el.aspect));
        else el.w = Math.max(1, Math.round(el.h * el.aspect));
      } else {
        el[k] = v;
      }
      updateStatus(); drawEditor(); renderProps();
    }));
    const replaceBtn = document.getElementById("lay-replaceimg-btn");
    const replaceInput = document.getElementById("lay-replaceimg");
    if (replaceBtn && replaceInput) {
      replaceBtn.onclick = () => replaceInput.click();
      replaceInput.onchange = (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = () => {
          const dataUrl = reader.result;
          const im = new Image();
          im.onload = () => {
            el.src = dataUrl;
            el.aspect = im.naturalWidth / im.naturalHeight;
            if (el.keep_aspect !== false) {
              el.w = Math.max(1, Math.min(el.w, im.naturalWidth));
              el.h = Math.max(1, Math.round(el.w / el.aspect));
            }
            updateStatus(); drawEditor(); renderProps();
          };
          im.src = dataUrl;
        };
        reader.readAsDataURL(file);
        e.target.value = "";
      };
    }
    const del = document.getElementById("lay-del");
    if (del) del.onclick = () => { els.splice(ed.sel, 1); ed.sel = Math.max(0, els.length - 1); updateStatus(); drawEditor(); renderProps(); };
  }

  function updateStatus() {
    const s = document.getElementById("lay-status");
    if (s) {
      const n = orderedBoardPages().length;
      const tab = n > 1 ? ` · arranging board P${ed.tab} of ${n}` : "";
      s.textContent = `${(ed.lay.elements || []).length} element(s) · ${ed.lay.width}×${ed.lay.height}${tab} · source: ${ed.src}`;
    }
    renderBoardTabs();
    renderCopyControls();
  }

  function renderCopyControls() {
    const row = document.getElementById("lay-copy-row");
    const sel = document.getElementById("lay-copypage");
    if (!row || !sel) return;
    const ordered = orderedBoardPages();
    if (ordered.length <= 1) { row.style.display = "none"; return; }
    row.style.display = "";
    sel.innerHTML = ordered.map((pg) =>
      `<option value="${pg.position}"${pg.position === ed.tab ? " selected" : ""}>P${pg.position}</option>`).join("");
  }

  function renderOverride() {
    const box = document.getElementById("lay-ov");
    if (!box) return;
    const ov = ed.lay.override || (ed.lay.override = { mode: "replace", replaces: "dest", hide: [] });
    const fields = ["num", "via", "dest", ...ed.extraKeys];
    box.innerHTML = `<div class=row>
      <div><label>While override active</label><select id=lay-ovmode>${["replace", "hide_others", "full"].map((m) => `<option${ov.mode === m ? " selected" : ""}>${m}</option>`).join("")}</select></div>
      <div><label>Override replaces</label><select id=lay-ovrep>${fields.map((f) => `<option${ov.replaces === f ? " selected" : ""}>${f}</option>`).join("")}</select></div>
    </div>
    <div class=row>
      <div><label>Hide while override active</label><div>${fields.map((f) => `<label><input type=checkbox data-hide="${f}"${(ov.hide || []).includes(f) ? " checked" : ""}> ${f}</label>`).join(" ")}</div></div>
    </div>`;
    document.getElementById("lay-ovmode").onchange = (e) => { ov.mode = e.target.value; };
    document.getElementById("lay-ovrep").onchange = (e) => { ov.replaces = e.target.value; };
    box.querySelectorAll("[data-hide]").forEach((c) => c.onchange = () => {
      ov.hide = [...box.querySelectorAll("[data-hide]:checked")].map((x) => x.dataset.hide);
    });
  }

  // ---------- mouse interaction ----------
  function canvasPos(e) {
    const cv = document.getElementById("lay-canvas");
    const r = cv.getBoundingClientRect();
    return { x: Math.floor((e.clientX - r.left) / ed.scale), y: Math.floor((e.clientY - r.top) / ed.scale) };
  }
  function hitTest(p) {
    const els = ed.lay.elements || [];
    for (let i = els.length - 1; i >= 0; i--) {
      const e = els[i];
      if (p.x >= e.x && p.x < e.x + e.w && p.y >= e.y && p.y < e.y + e.h) return i;
    }
    return -1;
  }
  function onHandle(mx, my) {
    const el = (ed.lay.elements || [])[ed.sel];
    if (!el) return false;
    const hx = (el.x + el.w) * ed.scale, hy = (el.y + el.h) * ed.scale;
    return Math.abs(mx - hx) <= 7 && Math.abs(my - hy) <= 7;
  }
  function bindMouse() {
    const cv = document.getElementById("lay-canvas");
    let drag = null;
    cv.onmousedown = (e) => {
      const cvr = cv.getBoundingClientRect();
      const mx = e.clientX - cvr.left, my = e.clientY - cvr.top;
      const p = canvasPos(e);
      if (ed.sel >= 0 && onHandle(mx, my)) {
        drag = { mode: "resize" };
      } else {
        const i = hitTest(p);
        ed.sel = i;
        renderProps(); drawEditor();
        if (i < 0) return;
        const el = ed.lay.elements[i];
        drag = { mode: "move", dx: p.x - el.x, dy: p.y - el.y };
      }
      e.preventDefault();
    };
    cv.onmousemove = (e) => {
      if (!drag || ed.sel < 0) return;
      const p = canvasPos(e);
      const el = ed.lay.elements[ed.sel];
      if (drag.mode === "move") { el.x = p.x - drag.dx; el.y = p.y - drag.dy; }
      else { el.w = Math.max(1, p.x - el.x + 1); el.h = Math.max(1, p.y - el.y + 1); }
      // Photoshop-style: snap to other elements / display centre & edges,
      // and keep the magenta guide lines on screen while the drag lasts
      if (el) applySnap(el, drag.mode);
      drawEditor();
    };
    cv.onmouseup = () => {
      if (drag && ed.sel >= 0) {
        const el = ed.lay.elements[ed.sel];
        el.x = Math.round(el.x); el.y = Math.round(el.y);
        el.w = Math.round(el.w); el.h = Math.round(el.h);
        clearGuides();
        renderProps(); drawEditor();
      }
      drag = null;
    };
  }

  function addElement(type) {
    const lay = ed.lay;
    const base = { type, x: 0, y: 0, w: Math.floor(lay.width / 2), h: lay.height,
      font: "pixel-medium", colour: AMBER, align: "left", valign: "middle",
      scroll: "if_too_long", flash_ms: 0, page: 1, show_if: "always", invert: false };
    if (type === "field") base.field = "dest";
    else base.text = "MESSAGE";
    lay.elements.push(base);
    ed.sel = lay.elements.length - 1;
    updateStatus(); drawEditor(); renderProps();
  }
  function addImageElement(dataUrl, iw, ih) {
    const lay = ed.lay;
    const aspect = iw / ih;
    // Fit within the display while preserving aspect ratio.
    let w = iw, h = ih;
    if (w > lay.width) { w = lay.width; h = w / aspect; }
    if (h > lay.height) { h = lay.height; w = h * aspect; }
    const el = {
      type: "image", x: 0, y: 0, w: Math.floor(w), h: Math.floor(h),
      src: dataUrl, aspect, keep_aspect: true, tint: true, colour: AMBER,
      show_if: "always"
    };
    lay.elements.push(el);
    ed.sel = lay.elements.length - 1;
    updateStatus(); drawEditor(); renderProps();
  }

  // ---------- open ----------
  async function open(mount, ctx) {
    stop();
    const { did, dest, serviceNumber, displays, apiFn, errFn } = ctx;
    let extraKeys = [];
    const preDisp = ctx.displayId || null, preTab = parseInt(ctx.tab, 10) || 1;
    try { extraKeys = Object.keys(JSON.parse(dest.extra_fields || "{}")); } catch (e) { /* ignore */ }
    ed = { did, lay: null, src: "", sel: -1, scale: 3, pscale: 2, tab: 1, hanIds: null,
           onClose: (ctx && ctx.onClose) || null,
           fields: { num: dest.num || serviceNumber || "", via: dest.via || "", dest: dest.dest || "" },
           pages: (ctx.pages && ctx.pages.length ? ctx.pages :
             [{ via: dest.via || "", dest: dest.dest || "" }]),
           ovText: "", extraKeys, displays, apiFn, errFn,
           gen: ++openSeq };
    const mySeq = ed.gen;
    const alive = () => ed && ed.gen === mySeq;
    const loadHanIds = (tries) => {
      apiFn("/api/fonts").then((r) => {
        if (!ed) return;
        ed.hanIds = (r.fonts || []).map((f) => f.id);
        renderProps();
      }).catch(() => {
        if (!ed || ed.hanIds) return; // closed, or a later load already won
        // Transient failure: retry with capped backoff while the editor
        // stays open, so the dropdown fills in instead of sticking on
        // built-ins until reload.
        setTimeout(() => { if (ed && !ed.hanIds) loadHanIds(tries + 1); },
          Math.min(30000, 1000 * Math.pow(2, tries || 0)));
      });
    };
    loadHanIds(0);
    for (const k of extraKeys) { try { ed.fields[k] = JSON.parse(dest.extra_fields)[k]; } catch (e) { /* ignore */ } }
    mount.innerHTML = `
      <div class=prog-header>
        <div class=col><h2 style="margin:0">Display layout</h2><div class=meta>${esc(dest.name)} · code <span class=kbd>${esc(dest.code)}</span> · service ${esc(serviceNumber || "")}</div></div>
        <div style="align-self:end" class=row>
          <div style="flex:0 0 180px"><label for=lay-disp>Display</label><select id=lay-disp>${displays.map((d) => `<option value="${esc(d.id)}"${d.id === preDisp ? " selected" : ""}>${esc(d.name)} ${esc(d.width_px)}×${esc(d.height_px)}</option>`).join("")}</select></div>
          <div style="align-self:end" class=row><button id=lay-load>Load</button><button id=lay-autofit>Auto-fit</button><button id=lay-save class=primary>Save layout</button><button id=lay-close>Close</button></div>
        </div>
      </div>
      <div class=hint id=lay-status></div>

      <div class=lay-shell>
        <!-- LEFT: tools -->
        <div class=lay-tools>
          <div class=group style="margin-top:0"><div class=grouptitle>Tools</div>
            <div class=row><button id=lay-addfield class=primary style="flex:1">Add field</button></div>
            <div class=row><button id=lay-addtext style="flex:1">Add fixed text</button></div>
            <div class=row><button id=lay-addimage style="flex:1">Add image</button></div>
            <input id=lay-imagefile type=file accept="image/png,image/bmp,image/x-windows-bmp" style="display:none">
          </div>
          <div class=group><div class=grouptitle>Elements</div>
            <select id=lay-ellist size=8 style="min-height:120px"></select>
            <div class=row style="margin-top:6px"><button id=lay-elup title="Move up (paints earlier, behind)">↑</button><button id=lay-eldown title="Move down (paints later, on top)">↓</button></div>
            <div class=hint>Click an element to select it. Order sets paint order - later elements draw on top.</div>
          </div>
          <div class=group><div class=grouptitle>Board rotation</div>
            <div class=hint>The destination's board pages (via/dest per page, set in the Destinations tab) rotate on the boards, each holding for its own page time. Pick a board tab to arrange that page's layout - each page can look different. New elements land on the selected tab. Use ◀ ▶ to reorder the pages.</div>
            <div id=lay-boardtabs class=page-list></div>
            <div class=row id=lay-tabmove style="margin-top:6px">
              <button id=lay-tableft title="Move this board page earlier">◀</button>
              <button id=lay-tabright title="Move this board page later">▶</button>
              <span class=hint>Reorder pages</span>
            </div>
            <div class=row style="margin-top:6px">
              <div style="flex:0 0 110px"><label>Page seconds</label><input id=lay-pageseconds type=number min=0.5 max=600 step=0.5 placeholder="auto"></div>
            </div>
            <div class=hint>How long this board page holds (empty = default below). Saved straight to the destination page.</div>
            <div class=row>
              <div style="flex:0 0 110px"><label>Default seconds</label><input id=lay-seconds class=page-seconds type=number min=1 step=1 value=3></div>
            </div>
            <div class=hint>Used when a board page has no per-page time (also editable in Destinations → Pages → Seconds).</div>
            <div class="row" id=lay-copy-row style="display:none;margin-top:8px">
              <div class=col>
                <label>Copy page layout</label>
                <div class=row>
                  <select id=lay-copypage></select>
                  <button id=lay-copyto>Copy current to</button>
                  <button id=lay-copyfrom>Copy from into current</button>
                </div>
              </div>
            </div>
          </div>
          <div class=group><div class=grouptitle>Preview inputs</div>
            <div class=hint id=lay-pages-hint></div>
            <div style="flex:1"><label for=lay-fnum>num</label><input id=lay-fnum></div>
            <div style="flex:1" id=lay-fvia-wrap><label for=lay-fvia>via</label><input id=lay-fvia></div>
            <div style="flex:1" id=lay-fdest-wrap><label for=lay-fdest>dest</label><input id=lay-fdest></div>
            <div><label for=lay-fov>Override text (empty = inactive)</label><input id=lay-fov></div>
          </div>
        </div>

        <!-- CENTER: canvas + preview -->
        <div class=lay-canvas>
          <div class=group style="margin-top:0"><div class=grouptitle>Edit canvas <span class=hint>click selects, drag moves, corner resizes · magenta lines snap edges/centre to other elements &amp; display centre</span></div>
            <canvas id=lay-canvas style="cursor:crosshair"></canvas>
          </div>
          <div class=group><div class=grouptitle>Live LED preview <span id=lay-page class=hint></span></div>
            <div class=lay-preview><canvas id=lay-preview></canvas></div>
          </div>
        </div>

        <!-- RIGHT: properties -->
        <div class=lay-props>
          <div class=group style="margin-top:0"><div class=grouptitle>Selected element</div><div id=lay-props></div></div>
          <div class=group><div class=grouptitle>Override behaviour</div><div id=lay-ov></div></div>
          <div class=group><div class=grouptitle>Advanced</div>
            <div><label style="display:flex;align-items:center;gap:6px;cursor:pointer"><input type=checkbox id=lay-overflow> Allow elements outside display</label></div>
            <div class=hint>Out-of-bounds elements (e.g. wide scrolling fields) save anyway; the override flag is set automatically so publish treats them as warnings. "Fit to display" pulls every element on every board page inside.</div>
            <div class=row><button id=lay-fitbtn>Fit to display</button><button id=lay-jsonbtn>Edit JSON</button></div>
            <div id=lay-jsonbox style="display:none;margin-top:8px"><label for=lay-json>Layout JSON</label><textarea id=lay-json rows=8></textarea>
            <div class=row><button id=lay-jsonapply>Apply JSON</button></div></div>
          </div>
        </div>
      </div>
      <div class=err id=lay-err></div>`;
    mount.scrollIntoView();
    const disp = () => displays.find((d) => d.id === document.getElementById("lay-disp").value) || displays[0];
    const fitScales = () => {
      const d = disp();
      ed.scale = Math.max(2, Math.round(640 / d.width_px));
      ed.pscale = Math.max(2, Math.round(480 / d.width_px));
    };
    const loadFields = () => {
      document.getElementById("lay-fnum").value = ed.fields.num || "";
      document.getElementById("lay-fvia").value = ed.fields.via || "";
      document.getElementById("lay-fdest").value = ed.fields.dest || "";
      const multi = ed.pages && ed.pages.length > 1;
      const hint = document.getElementById("lay-pages-hint");
      if (hint) hint.textContent = multi
        ? `This destination has ${ed.pages.length} board pages - the preview rotates through each page's via/dest, exactly like the bus. Edit pages in the Destinations tab.`
        : "";
      // via/dest preview inputs only apply with a single board page
      const vw = document.getElementById("lay-fvia-wrap"), dw = document.getElementById("lay-fdest-wrap");
      if (vw) vw.style.display = multi ? "none" : "";
      if (dw) dw.style.display = multi ? "none" : "";
    };
    const readFields = () => {
      ed.fields.num = document.getElementById("lay-fnum").value;
      ed.fields.via = document.getElementById("lay-fvia").value;
      ed.fields.dest = document.getElementById("lay-fdest").value;
      ed.ovText = document.getElementById("lay-fov").value;
    };
    ["lay-fnum", "lay-fvia", "lay-fdest", "lay-fov"].forEach((id) =>
      document.getElementById(id).addEventListener("input", readFields));
    const doLoad = async () => {
      errFn("");
      try {
        const d = disp();
        const r = await apiFn(`/api/destinations/${did}/layouts/${encodeURIComponent(d.name)}`);
        if (!alive()) return; // superseded (navigated away) while fetching — don't clobber the live session
        fitScales();
        ed.af = r.autofit || {}; // per-company auto-fit defaults (for the starter button)
        if (r.layout) { ed.lay = r.layout; ed.src = r.source; }
        else { ed.lay = blank(d.width_px, d.height_px); ed.src = "none yet (blank canvas)"; }
        ed.tab = 1;
        ensurePageLayouts();
        ed.sel = (ed.lay.elements || []).length ? 0 : -1;
        document.getElementById("lay-seconds").value = ed.lay.page_seconds || 3;
        loadFields(); readFields();
        const ovBox = document.getElementById("lay-overflow");
        if (ovBox) { ovBox.checked = !!ed.lay.allow_overflow; }
        updateStatus(); drawEditor(); renderProps(); renderOverride(); syncPageTab();
      } catch (e) {
        if (!alive()) return; // stale session — its DOM is gone, nothing to report into
        const box = document.getElementById("lay-err");
        if (box) box.textContent = String(e.message || e);
      }
    };
    const moveBoardTab = async (dir) => {
      if (!ed) return;
      const box = document.getElementById("lay-err");
      try {
        const ordered = orderedBoardPages();
        if (ordered.length < 2 || !ordered.every((p) => p.id)) throw new Error("Board pages need saving first.");
        const idx = ordered.findIndex((p) => p.position === ed.tab);
        const j = idx + dir;
        if (idx < 0 || j < 0 || j >= ordered.length) return;
        const ids = ordered.map((p) => p.id);
        const t = ids[idx]; ids[idx] = ids[j]; ids[j] = t;
        await apiFn(`/api/destinations/${did}/pages/order`, { method: "PUT", body: { order: ids } });
        // Whole pages move: swap the position values and carry each page's
        // design with it (page_elements is keyed by position, like the server
        // just did). Set the tab directly - switchBoardTab would stash the
        // live array back under the old key and undo the swap.
        const a = ordered[idx], b = ordered[j];
        const ka = String(a.position), kb = String(b.position);
        const tp = a.position; a.position = b.position; b.position = tp;
        const pe = ed.lay.page_elements;
        if (pe) {
          const ha = Object.prototype.hasOwnProperty.call(pe, ka);
          const hb = Object.prototype.hasOwnProperty.call(pe, kb);
          const va = pe[ka], vb = pe[kb];
          if (ha && hb) { pe[ka] = vb; pe[kb] = va; }
          else if (ha) { pe[kb] = va; delete pe[ka]; }
          else if (hb) { pe[ka] = vb; delete pe[kb]; }
          const nk = String(a.position);
          if (Object.prototype.hasOwnProperty.call(pe, nk)) ed.lay.elements = pe[nk];
        }
        ed.tab = a.position;
        ed.sel = (ed.lay.elements || []).length ? 0 : -1;
        if (box) box.textContent = "";
        updateStatus(); drawEditor(); renderProps(); renderOverride(); syncPageTab();
      } catch (e) { if (box) box.textContent = String(e.message || e); }
    };
    document.getElementById("lay-load").onclick = doLoad;
    document.getElementById("lay-disp").onchange = doLoad;
    document.getElementById("lay-tableft").onclick = () => moveBoardTab(-1);
    document.getElementById("lay-tabright").onclick = () => moveBoardTab(1);
    document.getElementById("lay-close").onclick = () => { const cb = ed && ed.onClose; stop(); mount.innerHTML = ""; if (cb) { try { cb(); } catch (e) {} } };
    document.getElementById("lay-autofit").onclick = () => {
      const d = disp(); fitScales();
      ed.lay = autofit(d.width_px, d.height_px, ed.af); ed.src = "auto-fit starter (unsaved)";
      ed.tab = 1;
      ensurePageLayouts();
      ed.sel = (ed.lay.elements || []).length ? 0 : -1;
      syncLayoutSettings();
      updateStatus(); drawEditor(); renderProps(); renderOverride(); syncPageTab();
    };
    document.getElementById("lay-addfield").onclick = () => addElement("field");
    document.getElementById("lay-addtext").onclick = () => addElement("text");
    document.getElementById("lay-addimage").onclick = () => document.getElementById("lay-imagefile").click();
    document.getElementById("lay-imagefile").addEventListener("change", (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const dataUrl = reader.result;
        const im = new Image();
        im.onload = () => addImageElement(dataUrl, im.naturalWidth, im.naturalHeight);
        im.src = dataUrl;
      };
      reader.readAsDataURL(file);
      e.target.value = "";
    });
    document.getElementById("lay-copyto").onclick = () => {
      const target = parseInt(document.getElementById("lay-copypage").value, 10);
      const pe = ed.lay.page_elements || (ed.lay.page_elements = {});
      pe[target] = JSON.parse(JSON.stringify(ed.lay.elements || []));
      if (target === ed.tab) ed.lay.elements = pe[target];
      updateStatus(); drawEditor(); renderProps();
    };
    document.getElementById("lay-copyfrom").onclick = () => {
      const source = parseInt(document.getElementById("lay-copypage").value, 10);
      const pe = ed.lay.page_elements || (ed.lay.page_elements = {});
      if (!pe[source]) return;
      ed.lay.elements = JSON.parse(JSON.stringify(pe[source]));
      pe[ed.tab] = ed.lay.elements;
      ed.sel = (ed.lay.elements || []).length ? 0 : -1;
      updateStatus(); drawEditor(); renderProps();
    };
    document.getElementById("lay-ellist").onchange = (e) => {
      ed.sel = parseInt(e.target.value, 10);
      drawEditor(); renderProps();
    };
    const moveEl = (dir) => {
      if (!ed || !ed.lay) return;
      const els = ed.lay.elements || [];
      const i = ed.sel, j = i + dir;
      if (i < 0 || j < 0 || j >= els.length) return;
      const [el] = els.splice(i, 1);
      els.splice(j, 0, el);
      ed.sel = j;
      updateStatus(); drawEditor(); renderProps();
    };
    document.getElementById("lay-elup").onclick = () => moveEl(-1);
    document.getElementById("lay-eldown").onclick = () => moveEl(1);
    document.getElementById("lay-seconds").addEventListener("input", syncPageSeconds);
    document.getElementById("lay-pageseconds").addEventListener("change", savePageTabSeconds);
    document.getElementById("lay-overflow").addEventListener("change", syncOverflow);
    document.getElementById("lay-fitbtn").onclick = () => {
      if (!ed.lay) return;
      const d = disp();
      const pe = ed.lay.page_elements || (ed.lay.page_elements = {});
      pe[ed.tab] = ed.lay.elements;
      const groups = [ed.lay.elements || []];
      for (const k of Object.keys(pe)) if (Array.isArray(pe[k]) && pe[k] !== ed.lay.elements) groups.push(pe[k]);
      let n = 0;
      for (const els of groups) {
        for (const e of els) {
          if (elOutside(e, d.width_px, d.height_px)) { clampElToDisplay(e, d.width_px, d.height_px); n++; }
        }
      }
      // a resize changes the canvas the tab was arranged for - stamp it
      ed.lay.width = d.width_px; ed.lay.height = d.height_px;
      document.getElementById("lay-err").textContent = n ? `Moved/resized ${n} element(s) to fit.` : "All elements already fit.";
      updateStatus(); drawEditor(); renderProps();
    };
    document.getElementById("lay-jsonbtn").onclick = () => {
      const box = document.getElementById("lay-jsonbox");
      box.style.display = box.style.display === "none" ? "" : "none";
      if (ed.lay) document.getElementById("lay-json").value = JSON.stringify(ed.lay, null, 2);
    };
    document.getElementById("lay-jsonapply").onclick = () => {
      try {
        const lj = JSON.parse(document.getElementById("lay-json").value);
        ed.lay = lj; ed.src = "from JSON (unsaved)";
        ed.tab = 1;
        ensurePageLayouts();
        ed.sel = (ed.lay.elements || []).length ? 0 : -1;
        document.getElementById("lay-err").textContent = "";
        syncLayoutSettings();
        updateStatus(); drawEditor(); renderProps(); renderOverride(); syncPageTab();
      } catch (e) { document.getElementById("lay-err").textContent = "Invalid JSON: " + e.message; }
    };
    document.getElementById("lay-save").onclick = async () => {
      const box = document.getElementById("lay-err");
      try {
        const d = disp();
        if (!ed.lay) throw new Error("Load a display first.");
        if (ed.lay.width !== d.width_px || ed.lay.height !== d.height_px)
          throw new Error(`Layout is ${ed.lay.width}×${ed.lay.height} but display ${d.name} is ${d.width_px}×${d.height_px}.`);
        // freeze current tab into its page slot before saving
        const pe = ed.lay.page_elements || (ed.lay.page_elements = {});
        const currentTabEls = ed.lay.elements;
        pe[ed.tab] = currentTabEls;
        // use the first board page as the fallback/default elements list
        const ordered = orderedBoardPages();
        if (ordered.length > 1) {
          ed.lay.elements = JSON.parse(JSON.stringify(pe[ordered[0].position] || currentTabEls));
        }
        // keep the editor on the active tab's layout
        ed.lay.elements = currentTabEls;
        const allLayouts = ordered.length > 1
          ? ordered.map((pg) => ({ name: `page ${pg.position}`, els: pe[pg.position] || [] }))
          : [{ name: "default", els: ed.lay.elements || [] }];
        const outside = [];
        for (const { name, els } of allLayouts) {
          for (const [i, e] of els.entries()) {
            if (elOutside(e, d.width_px, d.height_px))
              outside.push(`${name}, element #${i + 1}`);
          }
        }
        // Out-of-bounds elements are deliberate (e.g. wide scrolling dest
        // fields) - save anyway, flagging the layout so publish treats the
        // overflow as warnings instead of failing the build.
        if (outside.length && !ed.lay.allow_overflow) {
          ed.lay.allow_overflow = true;
          const ovBox = document.getElementById("lay-overflow");
          if (ovBox) ovBox.checked = true;
        }
        await apiFn(`/api/destinations/${did}/layouts/${encodeURIComponent(d.name)}`, { method: "PUT", body: { layout: ed.lay } });
        box.textContent = outside.length
          ? `Saved with ${outside.length} element(s) outside the display (${outside.slice(0, 3).join("; ")}${outside.length > 3 ? "; …" : ""}) - flagged to publish as warnings.`
          : "";
        ed.src = "destination (saved)";
        updateStatus();
        alert(outside.length ? "Layout saved (some elements sit outside the display)." : "Layout saved.");
      } catch (e) { box.textContent = String(e.message || e); }
    };
    bindMouse();
    await doLoad();
    if (!alive()) return; // superseded while loading — leave the live session alone
    if (preTab && preTab !== 1 && orderedBoardPages().some((pg) => pg.position === preTab)) switchBoardTab(preTab);
    readFields();
    raf = requestAnimationFrame(loop);
  }

  function isOpen() { return !!ed; }
  function snapshot() {
    if (!ed) return null;
    const sel = document.getElementById("lay-disp");
    return { did: ed.did, dispId: sel ? sel.value : null, tab: ed.tab || 1 };
  }
  function loadLayout(layout, source, displayId) {
    if (!ed) return false;
    const dispSel = document.getElementById("lay-disp");
    if (displayId && dispSel) {
      const match = (ed.displays || []).find((d) => d.id === displayId);
      if (match && dispSel.value !== displayId) {
        dispSel.value = displayId;
        dispSel.dispatchEvent(new Event("change"));
      }
    }
    const d = (ed.displays || []).find((x) => x.id === document.getElementById("lay-disp").value) || ed.displays[0];
    if (!d) return false;
    if (layout.width !== d.width_px || layout.height !== d.height_px) {
      document.getElementById("lay-err").textContent =
        `Warning: preset is ${layout.width}×${layout.height} but ${d.name} is ${d.width_px}×${d.height_px}. Resize the display first if needed.`;
    }
    ed.lay = JSON.parse(JSON.stringify(layout));
    ed.src = source || "template";
    ed.tab = 1;
    ensurePageLayouts();
    ed.sel = (ed.lay.elements || []).length ? 0 : -1;
    document.getElementById("lay-seconds").value = ed.lay.page_seconds || 3;
    const ovBox2 = document.getElementById("lay-overflow");
    if (ovBox2) { ovBox2.checked = !!ed.lay.allow_overflow; }
    updateStatus(); drawEditor(); renderProps(); renderOverride(); syncPageTab();
    return true;
  }

  return { open, stop, hanover, isOpen, snapshot, loadLayout };
})();
