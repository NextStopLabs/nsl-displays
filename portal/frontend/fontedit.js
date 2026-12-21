/* Hanover font editor: edit glyphs 1:1, import/export .Fnt and .BDF,
   with an optional local-font trace background under the grid.
   Mounted inside the Fonts tab by fonts.js (window.FontEdit.mount). */
"use strict";
(function () {
  const ED = { model: null, code: 65, undo: [], clip: null, isNew: false, brush: "pen", bg: null, bgFace: null, bgCache: null };
  let mountEl = null;
  const $ = (id) => document.getElementById(id);

  window.FontEdit = {
  pure: { blank, fromFntText, toFntText, fromBDF, toBDF, doubleModel, resizeModel,
    lineCells, rectCells, ellipseCells, floodCells, bgBitmapCells },
  mount(el) {
    mountEl = el;
    el.innerHTML = `
    <div class="group"><div class="grouptitle">Font editor (.Fnt / .BDF)</div>
      <p class="hint">Pick an existing font, start a new one, or import a file. Click squares to draw (drag paints). Advance width is the red line. <b>Pen</b> toggles, <b>right-click</b> erases, <b>Shift+drag</b> draws a straight line. Shape tools preview until you release. <b>×2 upscale</b> doubles the loaded font into a new font you can fix up pixel by pixel. Use it then Download or Upload to the portal. <b>Trace background</b> loads a local font file (or an installed system font family) behind the grid so you can trace its glyphs; nudge X/Y to line it up.</p>
      <div class="row">
        <div class="col"><label for="fe-src">Existing font</label><select id="fe-src"><option value="">(loading…)</option></select></div>
        <div style="align-self:end" class="row"><button id="fe-load">Load</button><button id="fe-new">New</button><button id="fe-x2" title="Double the loaded font into a new font for manual touch-up">×2 upscale</button>
        <button id="fe-imp-fnt">Import .Fnt</button><button id="fe-imp-bdf">Import .BDF</button></div>
      </div>
      <input id="fe-file" type="file" accept=".Fnt,.fnt,.bdf,.BDF" style="display:none">
      <input id="fe-bg-file" type="file" accept=".Fnt,.fnt,.bdf,.BDF,.ttf,.TTF,.otf,.OTF,.woff,.WOFF,.woff2,.WOFF2" style="display:none">
      <div class="row">
        <div class="col"><label for="fe-stem">Font name (stem → id han-…)</label><input id="fe-stem"></div>
        <div class="col"><label for="fe-group">Folder (group, e.g. Hanover/16px)</label><input id="fe-group" placeholder="Hanover/16px"></div>
        <div style="flex:0 0 100px"><label for="fe-h">Height</label><input id="fe-h" type="number" min="1" max="64" value="19"></div>
        <div style="flex:0 0 110px"><label for="fe-w">Max width</label><input id="fe-w" type="number" min="1" max="64" value="19"></div>
      </div>
      <div class="row"><div class="col"><label>Glyphs (codes 32–255)</label>
        <div class="row" style="margin-top:0"><button id="fe-f-all" class="tool">All</button><button id="fe-f-ascii" class="tool">ASCII</button><button id="fe-f-ink" class="tool">With ink</button></div>
        <div id="fe-strip" style="max-height:150px;overflow:auto;border:1px solid #888;background:#111;padding:4px"></div></div></div>
      <div class="row">
        <div><label>Glyph <span id="fe-glabel" class="kbd">A 65</span></label>
          <canvas id="fe-grid" style="background:#000;cursor:crosshair;image-rendering:pixelated"></canvas>
          <div class="row"><div class="col"><label for="fe-adv">Advance width <span id="fe-advv"></span></label><input id="fe-adv" type="range" min="0" max="19" value="0"></div></div>
          <div class="row"><div class="col"><label>Trace background <span id="fe-bg-name" class="hint">none</span></label>
            <div class="row" style="margin-top:0">
              <button id="fe-bg-load" class="tool" title="Load a local font behind the grid to trace over (.Fnt, .BDF, .ttf, .otf, .woff)">Load…</button>
              <button id="fe-bg-clear" class="tool">Clear</button>
              <label style="font-weight:normal"><input type="checkbox" id="fe-bg-show" checked style="width:auto"> Show</label>
            </div>
            <div class="row" style="margin-top:0">
              <div style="flex:0 0 130px"><label for="fe-bg-op">Opacity <span id="fe-bg-opv">35%</span></label><input id="fe-bg-op" type="range" min="5" max="100" value="35"></div>
              <div style="flex:0 0 84px"><label for="fe-bg-x">Offset X</label><input id="fe-bg-x" type="number" value="0"></div>
              <div style="flex:0 0 84px"><label for="fe-bg-y">Offset Y</label><input id="fe-bg-y" type="number" value="0"></div>
            </div>
            <div class="row" style="margin-top:0">
              <div class="col"><label for="fe-bg-sys">System font</label><input id="fe-bg-sys" list="fe-bg-sys-list" placeholder="family name, e.g. Helvetica"><datalist id="fe-bg-sys-list"></datalist></div>
              <div style="align-self:end"><button id="fe-bg-use" class="tool" title="Trace the glyphs of an installed font family">Use</button><button id="fe-bg-pick" class="tool" title="List the fonts installed on this computer (Chrome/Edge)">List installed…</button></div>
            </div>
          </div></div>
        </div>
        <div class="col"><label>Tools</label>
          <div class="row" style="margin-top:0">
            <button id="fe-gprev" class="tool" title="Previous glyph">‹</button><button id="fe-gnext" class="tool" title="Next glyph">›</button>
            <button id="fe-b-pen" class="tool" title="Pen (toggle paint, shortcut 1)">Pen</button><button id="fe-b-erase" class="tool" title="Eraser (shortcut 2)">Erase</button>
            <button id="fe-b-line" class="tool" title="Line: drag corner to corner (shortcut 3)">Line</button><button id="fe-b-rect" class="tool" title="Box outline (shortcut 4)">Box</button>
            <button id="fe-b-frect" class="tool" title="Filled box (shortcut 5)">FillBox</button><button id="fe-b-oval" class="tool" title="Oval outline (shortcut 6)">Oval</button>
            <button id="fe-b-fill" class="tool" title="Bucket: flood-fill connected area (shortcut 7)">Bucket</button>
          </div>
          <div class="row">
            <button id="fe-clear" class="tool">Clear</button><button id="fe-fill" class="tool">Fill</button>
            <button id="fe-inv" class="tool">Invert</button><button id="fe-flip" class="tool">Flip ↔</button><button id="fe-flipv" class="tool" title="Flip top↔bottom">Flip ↕</button>
            <button id="fe-bold" class="tool" title="Thicken 1px right">Bold</button><button id="fe-slant" class="tool" title="Italic slant">Slant</button><button id="fe-center" class="tool" title="Center ink in advance width">Center</button>
          </div>
          <div class="row">
            <button id="fe-l" class="tool">←</button><button id="fe-r" class="tool">→</button>
            <button id="fe-u" class="tool">↑</button><button id="fe-d" class="tool">↓</button>
            <button id="fe-copy" class="tool">Copy</button><button id="fe-paste" class="tool">Paste</button>
            <button id="fe-undo" class="tool">Undo</button>
          </div>
          <div><label for="fe-prev">Preview text (this font)</label><input id="fe-prev" value="Burton 100"></div>
          <div><canvas id="fe-pcv" style="background:#000;max-width:100%;margin-top:6px"></canvas></div>
        </div>
      </div>
      <div class="row">
        <button id="fe-dl-fnt" class="primary">Download .Fnt</button><button id="fe-dl-bdf">Download .BDF</button>
        <button id="fe-up" class="primary">Upload .Fnt to portal</button>
      </div>
      <div class="hint" id="fe-msg"></div><div class="err" id="fe-err"></div>
    </div>`;
    bind();
    refreshSrc();
  },
  async load(id) {
    if (!mountEl || !$(`fe-src`)) return false;
    err(""); msg("");
    try {
      const d = await api("/api/fonts/" + String(id).split("/").map(encodeURIComponent).join("/"));
      ED.model = fromServer(d, d.stem || d.name || String(id).replace(/^han-/, "").split("/").pop()); ED.isNew = false;
      if ($("fe-group")) $("fe-group").value = d.group || "";
      ED.code = 65; ED.undo = [];
      afterLoad(`Loaded ${id} (${d.height}px, max width ${d.maxwidth}).`);
      mountEl.scrollIntoView();
      return true;
    } catch (e) { err(String(e.message || e)); return false; }
  } };

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const msg = (t) => { $("fe-msg").textContent = t || ""; };
  const err = (t) => { $("fe-err").textContent = t || ""; };
  const M = () => ED.model;

  /* ---------- model (column bitmasks are BigInt: fonts can be taller
     than 32px, where JS 32-bit bitwise ops would wrap and corrupt) ---------- */
  function blank(stem, h, w) {
    const adv = {}, cols = {};
    for (let c = 32; c < 256; c++) { adv[c] = 0; cols[c] = new Array(w).fill(0n); }
    return { stem, magic: "2", tail: ["0", "0"], height: h, maxwidth: w, adv, cols };
  }
  function fromServer(detail, stem) {
    const m = blank(stem, detail.height, detail.maxwidth);
    for (const [k, v] of Object.entries(detail.glyphs || {})) {
      const c = parseInt(k, 10);
      if (!(c >= 32 && c < 256) || !Array.isArray(v)) continue;
      m.adv[c] = v[0] | 0;
      const cc = new Array(m.maxwidth).fill(0n);
      for (let i = 0; i < Math.min(m.maxwidth, v.length - 1); i++) cc[i] = BigInt(v[i + 1]);
      m.cols[c] = cc;
    }
    return m;
  }
  function fromFntText(text, filename) {
    const toks = text.replace(/\r\n/g, "\n").trim().split(/\s+/);
    if (toks.length < 5 || (toks[0] !== "0" && toks[0] !== "2")) throw new Error("not a Hanover .Fnt file (bad magic)");
    const h = parseInt(toks[1], 10), w = parseInt(toks[2], 10);
    if (!(h >= 1 && h <= 128 && w >= 1 && w <= 128)) throw new Error("bad height/width");
    if (toks.length !== 5 + 224 + 224 * w) throw new Error(`bad token count: ${toks.length} != ${5 + 224 + 224 * w}`);
    const widths = toks.slice(5, 5 + 224).map(Number);
    const m = blank(filename.replace(/\.fnt$/i, ""), h, w);
    m.magic = toks[0]; m.tail = [toks[3], toks[4]];
    let i = 5 + 224;
    for (let c = 32; c < 256; c++) {
      m.adv[c] = widths[c - 32] | 0;
      m.cols[c] = toks.slice(i, i + w).map((t) => BigInt(t));
      i += w;
    }
    return m;
  }
  function toFntText(m) {
    m = m || M();
    const out = [];
    out.push(`${m.magic} ${m.height} ${m.maxwidth} ${m.tail[0]} ${m.tail[1]}`);
    const widths = [];
    for (let c = 32; c < 256; c++) widths.push(m.adv[c] | 0);
    out.push(widths.join(" "));
    for (let c = 32; c < 256; c++) out.push(m.cols[c].map((v) => v.toString()).join(" "));
    return out.join("\n") + "\n";
  }

  /* ---------- live resize: changing height / max width reshapes the
     model in place (clip or pad with blank pixels) so the grid updates
     live. Exported as pure for testing. */
  function resizeModel(m, newH, newW) {
    newH = Math.max(1, Math.min(64, newH | 0));
    newW = Math.max(1, Math.min(64, newW | 0));
    if (newH !== m.height) {
      const mask = (1n << BigInt(newH)) - 1n;
      for (let c = 32; c < 256; c++) {
        const cc = m.cols[c];
        for (let x = 0; x < cc.length; x++) cc[x] = (typeof cc[x] === "bigint" ? cc[x] : BigInt(cc[x] | 0)) & mask;
      }
      m.height = newH;
    }
    if (newW !== m.maxwidth) {
      for (let c = 32; c < 256; c++) {
        let cc = m.cols[c];
        if (cc.length < newW) {
          cc = cc.slice();
          while (cc.length < newW) cc.push(0n);
          m.cols[c] = cc;
        } else if (cc.length > newW) {
          m.cols[c] = cc.slice(0, newW);
        }
        if ((m.adv[c] | 0) > newW) m.adv[c] = newW;
      }
      m.maxwidth = newW;
    }
    return m;
  }

  /* ---------- shape helpers (pure: return lists of [x,y] cells) ---------- */
  function lineCells(x0, y0, x1, y1) {
    const out = [];
    let dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0);
    const sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
    let err = dx + dy, x = x0, y = y0;
    for (;;) {
      out.push([x, y]);
      if (x === x1 && y === y1) break;
      const e2 = 2 * err;
      if (e2 >= dy) { err += dy; x += sx; }
      if (e2 <= dx) { err += dx; y += sy; }
    }
    return out;
  }
  function rectCells(x0, y0, x1, y1, fill) {
    const xa = Math.min(x0, x1), xb = Math.max(x0, x1);
    const ya = Math.min(y0, y1), yb = Math.max(y0, y1);
    const out = [];
    for (let y = ya; y <= yb; y++) for (let x = xa; x <= xb; x++) {
      if (fill || x === xa || x === xb || y === ya || y === yb) out.push([x, y]);
    }
    return out;
  }
  function ellipseCells(x0, y0, x1, y1, fill) {
    const xa = Math.min(x0, x1), xb = Math.max(x0, x1);
    const ya = Math.min(y0, y1), yb = Math.max(y0, y1);
    const w = xb - xa, h = yb - ya;
    if (w <= 0 && h <= 0) return [[xa, ya]];
    if (w <= 0) { const o = []; for (let y = ya; y <= yb; y++) o.push([xa, y]); return o; }
    if (h <= 0) { const o = []; for (let x = xa; x <= xb; x++) o.push([x, ya]); return o; }
    const cx = (xa + xb) / 2, cy = (ya + yb) / 2;
    const rx = w / 2, ry = h / 2;
    const norm = (x, y, dx, dy) => {
      const nx = (x - cx) / (rx + 0.5 + dx), ny = (y - cy) / (ry + 0.5 + dy);
      return nx * nx + ny * ny;
    };
    const out = [];
    for (let y = ya; y <= yb; y++) for (let x = xa; x <= xb; x++) {
      if (norm(x, y, 0, 0) > 1) continue;
      if (fill || norm(x, y, -0.9, -0.9) > 1) out.push([x, y]);
    }
    return out;
  }
  // Cells of the 4-connected region containing (sx,sy) that all share its
  // value, plus that value (0 or 1). Caller paints them with the opposite.
  function floodCells(cols, W, H, sx, sy) {
    const get = (x, y) => ((cols[x] >> BigInt(y)) & 1n) ? 1 : 0;
    const target = get(sx, sy);
    const seen = new Set([sy * W + sx]);
    const stack = [[sx, sy]], out = [];
    while (stack.length) {
      const [x, y] = stack.pop();
      out.push([x, y]);
      for (const [nx, ny] of [[x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]]) {
        if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
        const k = ny * W + nx;
        if (seen.has(k)) continue;
        if (get(nx, ny) !== target) continue;
        seen.add(k);
        stack.push([nx, ny]);
      }
    }
    return { cells: out, target };
  }

  /* ---------- x2 upscale: double the loaded font into a new model for
     manual touch-up (each pixel becomes a 2x2 block, advances double).
     Refuses above 64x64 so the grid stays editable and files stay small. */
  function doubleModel(m) {
    const h2 = m.height * 2, w2 = m.maxwidth * 2;
    if (!(h2 >= 1 && w2 >= 1)) throw new Error("nothing to upscale");
    if (h2 > 64 || w2 > 64) throw new Error(`x2 would be ${w2}x${h2}px - max 64x64`);
    const stem = ((m.stem || "font").replace(/x2$/, "") + "x2").replace(/[^A-Za-z0-9_.-]/g, "_").slice(0, 64) || "fontx2";
    const out = blank(stem, h2, w2);
    out.magic = m.magic; out.tail = m.tail.slice();
    for (let c = 32; c < 256; c++) {
      out.adv[c] = Math.max(0, Math.min(w2, (m.adv[c] | 0) * 2));
      const cc = new Array(w2).fill(0n);
      for (let x = 0; x < w2; x++) {
        const sv = m.cols[c][x >> 1];
        const svb = typeof sv === "bigint" ? sv : BigInt(sv | 0);
        if (!svb) continue;
        let v = 0n;
        for (let r = 0; r < m.height; r++) if (svb & (1n << BigInt(r))) v |= (0b11n << BigInt(r * 2));
        cc[x] = v;
      }
      out.cols[c] = cc;
    }
    return out;
  }

  /* ---------- BDF ---------- */
  function hexRowToBits(row, w) {
    row = row.trim();
    const bits = [];
    for (let x = 0; x < w; x++) {
      const hx = row[Math.floor(x / 4)] || "0";
      bits.push((parseInt(hx, 16) >> (3 - (x % 4))) & 1);
    }
    return bits;
  }
  function bitsToHexRow(bits) {
    let s = "";
    for (let x = 0; x < bits.length; x += 4) {
      let v = 0;
      for (let b = 0; b < 4; b++) v = (v << 1) | (bits[x + b] ? 1 : 0);
      s += v.toString(16).toUpperCase();
    }
    return s;
  }
  function fromBDF(text, filename) {
    const lines = text.replace(/\r\n/g, "\n").split("\n");
    let gW = 0, gH = 0, name = filename.replace(/\.bdf$/i, "");
    const m1 = text.match(/FONTBOUNDINGBOX\s+(-?\d+)\s+(-?\d+)/);
    if (m1) { gW = +m1[1]; gH = +m1[2]; }
    const fm = text.match(/^FONT\s+(\S+)/m);
    if (fm) name = fm[1];
    const glyphs = [];
    let cur = null, inBmp = false, bmp = [];
    for (const ln of lines) {
      const t = ln.trim().split(/\s+/);
      if (t[0] === "STARTCHAR") { cur = { enc: -1, w: 0, h: 0, xoff: 0, yoff: 0, dw: null, bmp: [] }; inBmp = false; }
      else if (cur && t[0] === "ENCODING") cur.enc = parseInt(t[1], 10);
      else if (cur && t[0] === "BBX") { cur.w = +t[1]; cur.h = +t[2]; cur.xoff = +(t[3] || 0); cur.yoff = +(t[4] || 0); }
      else if (cur && t[0] === "DWIDTH") cur.dw = +t[1];
      else if (cur && t[0] === "BITMAP") inBmp = true;
      else if (cur && t[0] === "ENDCHAR") { cur.bmp = bmp; bmp = []; inBmp = false; glyphs.push(cur); cur = null; }
      else if (cur && inBmp && /^[0-9A-Fa-f]+$/.test(t[0])) bmp.push(t[0]);
    }
    if (!gH) gH = Math.max(...glyphs.map((g) => g.h), 8);
    if (!gW) gW = Math.max(...glyphs.map((g) => g.w), 4);
    const warns = [];
    const m = blank(name.replace(/[^A-Za-z0-9_.-]/g, "_").slice(0, 40) || "import", Math.min(64, gH), Math.min(64, gW));
    for (const g of glyphs) {
      if (!(g.enc >= 32 && g.enc < 256)) continue;
      if (g.xoff || g.yoff) warns.push(`U+${g.enc.toString(16).toUpperCase()}: offset ${g.xoff},${g.yoff} applied by shift`);
      const adv = Math.max(0, Math.min(m.maxwidth, g.dw != null ? g.dw : g.w));
      m.adv[g.enc] = adv;
      const cc = new Array(m.maxwidth).fill(0n);
      for (let r = 0; r < Math.min(g.h, g.bmp.length, m.height); r++) {
        const bits = hexRowToBits(g.bmp[r], g.w);
        for (let x = 0; x < Math.min(g.w, m.maxwidth); x++) {
          if (bits[x]) cc[x] |= (1n << BigInt(r));
        }
      }
      // yoff shifts the drawing down, xoff shifts right (clip)
      if (g.yoff > 0 || g.xoff > 0) {
        const sh = new Array(m.maxwidth).fill(0n);
        for (let x = 0; x < m.maxwidth; x++) {
          let v = 0n;
          for (let r = 0; r < m.height; r++) {
            const sx = x - g.xoff, sr = r - g.yoff;
            if (sx >= 0 && sr >= 0 && (cc[sx] & (1n << BigInt(sr)))) v |= (1n << BigInt(r));
          }
          sh[x] = v;
        }
        m.cols[g.enc] = sh;
      } else m.cols[g.enc] = cc;
      if (g.h > m.height || g.w > m.maxwidth) warns.push(`U+${g.enc.toString(16).toUpperCase()}: clipped to ${m.maxwidth}×${m.height}`);
    }
    return { model: m, warns };
  }
  function toBDF(m) {
    m = m || M();
    const L = [];
    L.push("STARTFONT 2.1", `FONT ${m.stem}`, `SIZE ${m.height} 75 75`,
      `FONTBOUNDINGBOX ${m.maxwidth} ${m.height} 0 0`, "STARTPROPERTIES 2",
      `FONT_ASCENT ${m.height}`, "FONT_DESCENT 0", "ENDPROPERTIES");
    const used = [];
    for (let c = 32; c < 256; c++) if (m.cols[c].some((v) => v)) used.push(c);
    L.push(`CHARS ${used.length}`);
    for (const c of used) {
      const adv = Math.max(0, m.adv[c] | 0);
      L.push(`STARTCHAR U+${c.toString(16).toUpperCase().padStart(4, "0")}`, `ENCODING ${c}`,
        `SWIDTH ${(adv * 1000 / m.maxwidth) | 0} 0`, `DWIDTH ${adv} 0`, `BBX ${adv} ${m.height} 0 0`, "BITMAP");
      for (let r = 0; r < m.height; r++) {
        const bits = [];
        for (let x = 0; x < adv; x++) bits.push((m.cols[c][x] & (1n << BigInt(r))) ? 1 : 0);
        L.push(bits.length ? bitsToHexRow(bits) : "00");
      }
      L.push("ENDCHAR");
    }
    L.push("ENDFONT");
    return L.join("\n") + "\n";
  }

  /* ---------- UI ---------- */
  function bind() {
    $("fe-load").onclick = async () => {
      err(""); msg("");
      const id = $("fe-src").value;
      if (!id) return;
      try {
        const d = await api("/api/fonts/" + String(id).split("/").map(encodeURIComponent).join("/"));
        ED.model = fromServer(d, d.stem || d.name || String(id).replace(/^han-/, "").split("/").pop()); ED.isNew = false;
        if ($("fe-group")) $("fe-group").value = d.group || "";
        afterLoad(`Loaded ${id} (${d.height}px, max width ${d.maxwidth}).`);
      } catch (e) { err(String(e.message || e)); }
    };
    $("fe-new").onclick = () => {
      const h = Math.max(4, Math.min(64, parseInt($("fe-h").value || "19", 10)));
      const w = Math.max(1, Math.min(64, parseInt($("fe-w").value || "19", 10)));
      const stem = ($("fe-stem").value.trim() || "myfont").replace(/[^A-Za-z0-9_.-]/g, "_");
      ED.model = blank(stem, h, w); ED.isNew = true; ED.code = 65; ED.undo = [];
      afterLoad(`New font ${stem}: ${h}px tall, max width ${w}.`);
    };
    $("fe-x2").onclick = () => {
      err(""); msg("");
      if (!M()) { err("Load a font first, then upscale it."); return; }
      try {
        ED.model = doubleModel(M());
        ED.isNew = true; ED.code = 65; ED.undo = [];
        afterLoad(`Upscaled ×2 → ${ED.model.stem} (${ED.model.height}px, max width ${ED.model.maxwidth}). Fix pixels, then Upload to save it as a new font on the server.`);
      } catch (e) { err(String(e.message || e)); }
    };
    let importKind = "fnt";
    $("fe-imp-fnt").onclick = () => { importKind = "fnt"; $("fe-file").click(); };
    $("fe-imp-bdf").onclick = () => { importKind = "bdf"; $("fe-file").click(); };
    $("fe-file").addEventListener("change", async (e) => {
      const f = e.target.files && e.target.files[0];
      e.target.value = "";
      if (!f) return;
      err(""); msg("");
      try {
        const text = await f.text();
        if (importKind === "fnt") {
          ED.model = fromFntText(text, f.name); ED.isNew = false;
          afterLoad(`Imported ${f.name}.`);
        } else {
          const { model, warns } = fromBDF(text, f.name);
          ED.model = model; ED.isNew = true;
          afterLoad(`Imported ${f.name}: ${model.maxwidth}×${model.height}` + (warns.length ? ". " + warns.slice(0, 3).join("; ") + (warns.length > 3 ? ` (+${warns.length - 3} more)` : "") : ""));
        }
        ED.code = 65; ED.undo = [];
      } catch (ex) { err("Import failed: " + String(ex.message || ex)); }
    });
    $("fe-bg-load").onclick = () => $("fe-bg-file").click();
    $("fe-bg-clear").onclick = () => {
      ED.bg = null; ED.bgCache = null;
      if (ED.bgFace) { document.fonts.delete(ED.bgFace); ED.bgFace = null; }
      $("fe-bg-name").textContent = "none";
      drawGrid();
    };
    for (const id of ["fe-bg-show", "fe-bg-op", "fe-bg-x", "fe-bg-y"])
      $(id).addEventListener("input", () => {
        if (id === "fe-bg-op") $("fe-bg-opv").textContent = $("fe-bg-op").value + "%";
        ED.bgCache = null;
        drawGrid();
      });
    // A trace background has nothing to show under until a glyph grid
    // exists, so start one (sized to the background when we know it).
    const ensureTraceGrid = (h, w) => {
      if (M()) return "";
      const H = Math.max(4, Math.min(64, h || parseInt($("fe-h").value || "19", 10)));
      const W = Math.max(1, Math.min(64, w || parseInt($("fe-w").value || "19", 10)));
      ED.model = blank("traced", H, W); ED.isNew = true; ED.code = 65; ED.undo = [];
      afterLoad("");
      return ` Started a new ${W}×${H} font to trace into.`;
    };
    $("fe-bg-file").addEventListener("change", async (e) => {
      const f = e.target.files && e.target.files[0];
      e.target.value = "";
      if (!f) return;
      err(""); msg("");
      try {
        if (/\.(ttf|otf|woff2?)$/i.test(f.name)) {
          // Vector font: hand it to the browser as a private FontFace and
          // rasterise the current glyph into the grid when drawing.
          const family = "fe-bg-" + Date.now().toString(36);
          const face = new FontFace(family, await f.arrayBuffer());
          await face.load();
          document.fonts.add(face);
          if (ED.bgFace) document.fonts.delete(ED.bgFace);
          ED.bgFace = face;
          ED.bg = { kind: "vector", family, label: f.name };
        } else {
          // Bitmap font: reuse the .Fnt / .BDF importers.
          const text = await f.text();
          const model = /\.bdf$/i.test(f.name) ? fromBDF(text, f.name).model : fromFntText(text, f.name);
          ED.bg = { kind: "bitmap", model, label: f.name };
        }
        ED.bgCache = null;
        $("fe-bg-name").textContent = ED.bg.label;
        const note = ED.bg.kind === "bitmap"
          ? ensureTraceGrid(ED.bg.model.height, ED.bg.model.maxwidth)
          : ensureTraceGrid();
        drawGrid();
        msg(`Trace background: ${f.name}.${note} Use Offset X/Y to line it up.`);
      } catch (ex) { err("Background failed: " + String(ex.message || ex)); }
    });
    // System fonts: type any installed family name, or list them first on
    // Chromium browsers (Local Font Access API, asks for permission).
    const useSystemFont = (name) => {
      name = String(name || "").replace(/"/g, "").trim();
      if (!name) return;
      if (ED.bgFace) { document.fonts.delete(ED.bgFace); ED.bgFace = null; }
      ED.bg = { kind: "vector", family: name, label: name + " (system)" };
      ED.bgCache = null;
      $("fe-bg-sys").value = name;
      $("fe-bg-name").textContent = ED.bg.label;
      const note = ensureTraceGrid();
      drawGrid();
      msg(`Tracing ${name}.${note} If the glyph looks wrong the family may not be installed - try another name.`);
    };
    $("fe-bg-use").onclick = () => useSystemFont($("fe-bg-sys").value);
    $("fe-bg-sys").addEventListener("keydown", (e) => { if (e.key === "Enter") useSystemFont($("fe-bg-sys").value); });
    $("fe-bg-pick").onclick = async () => {
      err(""); msg("");
      if (!window.queryLocalFonts) { err("This browser can't list installed fonts - type the family name and press Use instead."); return; }
      try {
        const fonts = await window.queryLocalFonts();
        const fams = [...new Set(fonts.map((f) => f.family))].sort((a, b) => a.localeCompare(b));
        $("fe-bg-sys-list").innerHTML = fams.map((f) => `<option value="${esc(f)}"></option>`).join("");
        msg(`${fams.length} installed font families - start typing in the box, then Use.`);
      } catch (ex) { err("Listing fonts failed: " + String(ex.message || ex)); }
    };
    $("fe-strip").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-c]"); if (!b) return;
      ED.code = +b.dataset.c; drawGrid(); markStrip(); drawPreview();
    });
    for (const [id, fn] of [["fe-f-all", 0], ["fe-f-ascii", 1], ["fe-f-ink", 2]])
      $(id).onclick = () => buildStrip(fn);
    $("fe-adv").addEventListener("input", () => {
      if (!M()) return;
      pushUndo();
      M().adv[ED.code] = Math.max(0, Math.min(M().maxwidth, parseInt($("fe-adv").value || "0", 10)));
      drawGrid(); drawPreview(); markStrip();
    });
    const tool = (id, fn) => $(id).onclick = () => { if (!M()) return; pushUndo(); fn(); drawGrid(); drawPreview(); markStrip(); };
    tool("fe-clear", () => M().cols[ED.code].fill(0n));
    tool("fe-fill", () => M().cols[ED.code].fill((1n << BigInt(M().height)) - 1n));
    tool("fe-inv", () => { const m = M().cols[ED.code], mk = (1n << BigInt(M().height)) - 1n; for (let i = 0; i < m.length; i++) m[i] = (~m[i]) & mk; });
    tool("fe-flip", () => M().cols[ED.code].reverse());
    tool("fe-flipv", () => { const H = M().height, cc = M().cols[ED.code]; for (let x = 0; x < cc.length; x++) { let v = 0n; const c = cc[x]; for (let r = 0; r < H; r++) if ((c >> BigInt(r)) & 1n) v |= (1n << BigInt(H - 1 - r)); cc[x] = v; } });
    tool("fe-bold", () => { const m = M(), cc = m.cols[ED.code]; let prev = 0n; for (let x = 0; x < cc.length; x++) { const cur = cc[x]; cc[x] = cur | prev; prev = cur; } let hi = -1; for (let x = 0; x < cc.length; x++) if (cc[x]) hi = x; if (hi >= 0 && hi >= (m.adv[ED.code] | 0)) m.adv[ED.code] = Math.min(m.maxwidth, hi + 1); });
    tool("fe-slant", () => { const m = M(), cc = m.cols[ED.code], H = m.height, out = new Array(m.maxwidth).fill(0n); for (let x = 0; x < m.maxwidth; x++) for (let r = 0; r < H; r++) if ((cc[x] >> BigInt(r)) & 1n) { const sh = Math.floor((H - 1 - r) / 4); const nx = Math.min(m.maxwidth - 1, x + sh); out[nx] |= (1n << BigInt(r)); } m.cols[ED.code] = out; });
    tool("fe-center", () => { const m = M(), cc = m.cols[ED.code], adv = m.adv[ED.code] | 0; if (!adv) return; let lo = adv, hi = -1; for (let x = 0; x < adv; x++) if (cc[x]) { lo = Math.min(lo, x); hi = Math.max(hi, x); } if (hi < 0) return; const w = hi - lo + 1, off = Math.round((adv - w) / 2) - lo; if (off) shift(off, 0); });
    tool("fe-l", () => shift(-1, 0)); tool("fe-r", () => shift(1, 0));
    tool("fe-u", () => shift(0, -1)); tool("fe-d", () => shift(0, 1));
    const stepGlyph = (d) => { ED.code = Math.max(32, Math.min(255, ED.code + d)); drawGrid(); markStrip(); drawPreview(); };
    $("fe-gprev").onclick = () => { if (M()) stepGlyph(-1); };
    $("fe-gnext").onclick = () => { if (M()) stepGlyph(1); };
    const brushes = [["fe-b-pen", "pen"], ["fe-b-erase", "erase"], ["fe-b-line", "line"], ["fe-b-rect", "rect"], ["fe-b-frect", "frect"], ["fe-b-oval", "oval"], ["fe-b-fill", "fill"]];
    const markBrush = () => { for (const [id, b] of brushes) $(id).classList.toggle("primary", ED.brush === b); };
    for (const [id, b] of brushes) $(id).onclick = () => { ED.brush = b; markBrush(); };
    markBrush();
    if (!bind._keys) {
      bind._keys = true;
    document.addEventListener("keydown", (e) => {
      if (!mountEl || !mountEl.isConnected || !M()) return;
      if (/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement && document.activeElement.tagName)) return;
      const k = e.key;
      const map = { 1: "pen", 2: "erase", 3: "line", 4: "rect", 5: "frect", 6: "oval", 7: "fill" };
      if (map[k]) { ED.brush = map[k]; markBrush(); }
      else if (k === "[") stepGlyph(-1);
      else if (k === "]") stepGlyph(1);
      else return;
      e.preventDefault();
    });
    }
    $("fe-copy").onclick = () => { if (M()) ED.clip = { adv: M().adv[ED.code], cols: M().cols[ED.code].slice() }; };
    $("fe-paste").onclick = () => { if (M() && ED.clip) { pushUndo(); M().adv[ED.code] = ED.clip.adv; M().cols[ED.code] = ED.clip.cols.slice(0, M().maxwidth).map((v) => typeof v === "bigint" ? v : BigInt(v | 0)); while (M().cols[ED.code].length < M().maxwidth) M().cols[ED.code].push(0n); drawGrid(); drawPreview(); markStrip(); } };
    $("fe-undo").onclick = undo;
    $("fe-prev").addEventListener("input", drawPreview);
    const onDims = () => {
      if (!M()) return;
      const h = parseInt($("fe-h").value, 10), w = parseInt($("fe-w").value, 10);
      if (!(h >= 1 && h <= 64 && w >= 1 && w <= 64)) return;
      if (h === M().height && w === M().maxwidth) return;
      resizeModel(M(), h, w);
      ED.undo = [];
      drawGrid(); drawPreview();
    };
    $("fe-h").addEventListener("input", onDims);
    $("fe-w").addEventListener("input", onDims);
    $("fe-h").addEventListener("change", onDims);
    $("fe-w").addEventListener("change", onDims);
    $("fe-stem").addEventListener("input", () => {
      if (!M()) return;
      const s = $("fe-stem").value.trim().replace(/[^A-Za-z0-9_.-]/g, "_").slice(0, 64);
      if (s) M().stem = s;
    });
    $("fe-dl-fnt").onclick = () => download(toFntText(), M().stem + ".Fnt", "text/plain");
    $("fe-dl-bdf").onclick = () => download(toBDF(), M().stem + ".bdf", "text/plain");
    $("fe-up").onclick = async () => {
      err(""); msg("");
      if (!M()) { err("Load or create a font first."); return; }
      try {
        const grp = (($("fe-group") || {}).value || "").replace(/\\/g, "/").trim().replace(/^\/+|\/+$/g, "");
        const blob = new Blob([toFntText()], { type: "text/plain" });
        const fd = new FormData(); fd.append("file", blob, M().stem + ".Fnt");
        fd.append("group", grp);
        const token = localStorage.getItem("nsl_token") || "";
        const r = await fetch((location.pathname.startsWith("/portal") || location.pathname.startsWith("/cloud") ? "/portal" : "") + "/api/fonts",
          { method: "POST", headers: { "Authorization": "Bearer " + token }, body: fd });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.detail || ("HTTP " + r.status));
        msg(`Saved as ${d.id}${d.overwritten ? " (overwrote existing)" : ""}. Usable in layouts now.`);
        refreshSrc();
      } catch (e) { err("Upload failed: " + String(e.message || e)); }
    };
    bindGrid();
  }
  function shift(dx, dy) {
    const m = M(), cc = m.cols[ED.code], n = new Array(m.maxwidth).fill(0n);
    for (let x = 0; x < m.maxwidth; x++) {
      const sx = x - dx;
      if (sx < 0 || sx >= m.maxwidth) continue;
      const col = typeof cc[sx] === "bigint" ? cc[sx] : BigInt(cc[sx] | 0);
      let v = 0n;
      for (let r = 0; r < m.height; r++) {
        const sr = r - dy;
        if (sr >= 0 && (col & (1n << BigInt(sr)))) v |= (1n << BigInt(r));
      }
      n[x] = v;
    }
    m.cols[ED.code] = n;
  }
  function pushUndo() {
    ED.undo.push({ code: ED.code, adv: M().adv[ED.code], cols: M().cols[ED.code].slice() });
    if (ED.undo.length > 50) ED.undo.shift();
  }
  function undo() {
    const u = ED.undo.pop();
    if (!u || !M()) return;
    ED.code = u.code;
    M().adv[u.code] = u.adv; M().cols[u.code] = u.cols;
    drawGrid(); markStrip(); drawPreview();
  }
  function afterLoad(t) {
    $("fe-stem").value = M().stem;
    $("fe-h").value = M().height; $("fe-w").value = M().maxwidth;
    buildStrip(0); drawGrid(); drawPreview(); msg(t);
  }
  async function refreshSrc() {
    try {
      const r = await api("/api/fonts");
      const fonts = (r.fonts || []).slice().sort((a, b) => (a.id < b.id ? -1 : 1));
      const groups = new Map();
      for (const f of fonts) {
        const g = f.group || "";
        if (!groups.has(g)) groups.set(g, []);
        groups.get(g).push(f);
      }
      const ordered = [...groups.keys()].sort((a, b) => (a.toLowerCase() < b.toLowerCase() ? -1 : 1));
      $("fe-src").innerHTML = ordered.map((g) => {
        const label = g || "(root)";
        const opts = groups.get(g).map((f) => `<option value="${esc(f.id)}">${esc(f.id)} · ${f.height}px</option>`).join("");
        return `<optgroup label="${esc(label)}">${opts}</optgroup>`;
      }).join("");
    } catch (e) { $("fe-src").innerHTML = `<option value="">(failed to load)</option>`; }
  }

  /* ---------- strip ---------- */
  let stripMode = 0;
  function buildStrip(mode) {
    stripMode = mode;
    if (!M()) { $("fe-strip").innerHTML = `<span class="hint">Load a font to see its glyphs.</span>`; return; }
    let h = "";
    for (let c = 32; c < 256; c++) {
      if (mode === 1 && c > 126) continue;
      const ink = M().cols[c].some((v) => v);
      if (mode === 2 && !ink) continue;
      const label = c >= 32 && c <= 126 ? String.fromCharCode(c) : c.toString(16).toUpperCase();
      h += `<button class="tool" data-c="${c}" data-ink="${ink ? 1 : 0}" title="code ${c}" style="${ink ? "border-color:#FFB000;color:#FFB000" : ""}">${esc(label)}</button>`;
    }
    $("fe-strip").innerHTML = h || `<span class="hint">No glyphs in this view.</span>`;
    markStrip();
  }
  function markStrip() {
    $("fe-strip").querySelectorAll("button[data-c]").forEach((b) => {
      const c = +b.dataset.c;
      const on = M() && c === ED.code;
      b.classList.toggle("primary", on);
      if (M()) {
        const ink = M().cols[c].some((v) => v) ? 1 : 0;
        if (b.dataset.ink !== String(ink)) { b.dataset.ink = ink; b.style.borderColor = ink ? "#FFB000" : ""; b.style.color = ink ? "#FFB000" : ""; }
      }
    });
  }

  /* ---------- trace background: a local font drawn dimmed under the
     grid so you can trace its glyphs into the font you are editing. ---------- */
  function bgBitmapCells(src, code, W, H, ox, oy) {
    const out = [];
    const cc = (src && src.cols && src.cols[code]) || [];
    for (let x = 0; x < cc.length; x++) {
      const v = typeof cc[x] === "bigint" ? cc[x] : BigInt(cc[x] | 0);
      if (!v) continue;
      for (let r = 0; r < src.height; r++) {
        if (!(v & (1n << BigInt(r)))) continue;
        const gx = x + ox, gy = r + oy;
        if (gx >= 0 && gy >= 0 && gx < W && gy < H) out.push([gx, gy]);
      }
    }
    return out;
  }
  // Vector backgrounds are drawn exactly (smooth curves, full canvas
  // resolution) rather than snapped to cells, so tracing keeps the real shape.
  function drawVectorBg(g, family, ch, W, H, CELL, ox, oy) {
    g.save();
    const setFont = (size) => { g.font = `${Math.max(1, size)}px "${family}", monospace`; };
    // Scale so ascent+descent fills the grid height, then put the baseline
    // at the scaled ascent so the glyph sits in the grid like the new font.
    setFont(H * CELL);
    let mt = g.measureText(ch);
    const asc = mt.fontBoundingBoxAscent || mt.actualBoundingBoxAscent || H * CELL * 0.8;
    const desc = mt.fontBoundingBoxDescent || mt.actualBoundingBoxDescent || H * CELL * 0.2;
    if (asc + desc > 0) setFont((H * CELL) * (H * CELL) / (asc + desc));
    mt = g.measureText(ch);
    const asc2 = mt.fontBoundingBoxAscent || mt.actualBoundingBoxAscent || H * CELL * 0.8;
    g.textBaseline = "alphabetic";
    g.fillText(ch, ox * CELL, Math.round(asc2) + oy * CELL);
    g.restore();
  }
  function traceCells() {
    const b = ED.bg;
    if (!b || b.kind !== "bitmap" || !M() || !$("fe-bg-show") || !$("fe-bg-show").checked) return null;
    const W = M().maxwidth, H = M().height;
    const ox = parseInt($("fe-bg-x").value || "0", 10) | 0;
    const oy = parseInt($("fe-bg-y").value || "0", 10) | 0;
    const key = `${ED.code}|${W}|${H}|${ox}|${oy}|${b.label}`;
    if (ED.bgCache && ED.bgCache.key === key) return ED.bgCache.cells;
    const cells = bgBitmapCells(b.model, ED.code, W, H, ox, oy);
    ED.bgCache = { key, cells };
    return cells;
  }

  /* ---------- grid (smaller cells for tall fonts so the grid fits) ---------- */
  const cellSize = () => (M() && M().height > 32 ? 14 : 22);
  function drawGrid() {
    const cv = $("fe-grid");
    if (!M()) { cv.width = 200; cv.height = 60; return; }
    const m = M(), CELL = cellSize();
    cv.width = m.maxwidth * CELL; cv.height = m.height * CELL;
    const g = cv.getContext("2d");
    g.fillStyle = "#000"; g.fillRect(0, 0, cv.width, cv.height);
    const cc = m.cols[ED.code];
    // empty cells first, then the trace background, then the drawn pixels
    g.fillStyle = "#1a1a1a";
    for (let x = 0; x < m.maxwidth; x++) for (let r = 0; r < m.height; r++)
      if (!(cc[x] & (1n << BigInt(r)))) g.fillRect(x * CELL + 1, r * CELL + 1, CELL - 2, CELL - 2);
    const bg = traceCells();
    const op = parseInt(($("fe-bg-op") || {}).value || "35", 10) / 100;
    if (bg) {
      g.fillStyle = `rgba(77,163,255,${op})`;
      for (const [x, r] of bg) g.fillRect(x * CELL + 1, r * CELL + 1, CELL - 2, CELL - 2);
    } else if (ED.bg && ED.bg.kind === "vector" && $("fe-bg-show") && $("fe-bg-show").checked) {
      g.fillStyle = `rgba(77,163,255,${op})`;
      drawVectorBg(g, ED.bg.family, String.fromCharCode(ED.code), m.maxwidth, m.height, CELL,
        parseInt($("fe-bg-x").value || "0", 10) | 0, parseInt($("fe-bg-y").value || "0", 10) | 0);
    }
    g.fillStyle = "#FFB000";
    for (let x = 0; x < m.maxwidth; x++) for (let r = 0; r < m.height; r++)
      if (cc[x] & (1n << BigInt(r))) g.fillRect(x * CELL + 1, r * CELL + 1, CELL - 2, CELL - 2);
    // advance line
    const ax = (m.adv[ED.code] | 0) * CELL;
    g.fillStyle = "#ff4444"; g.fillRect(Math.min(ax, cv.width - 2), 0, 2, cv.height);
    g.fillStyle = "#666";
    for (let x = 0; x <= m.maxwidth; x++) g.fillRect(x * CELL - 0.5, 0, 1, cv.height);
    for (let r = 0; r <= m.height; r++) g.fillRect(0, r * CELL - 0.5, cv.width, 1);
    const ch = ED.code >= 32 && ED.code <= 126 ? `“${String.fromCharCode(ED.code)}” ` : "";
    $("fe-glabel").textContent = `${ch}${ED.code}`;
    $("fe-adv").max = m.maxwidth;
    $("fe-adv").value = m.adv[ED.code] | 0;
    $("fe-advv").textContent = `= ${m.adv[ED.code] | 0}px`;
  }
  function bindGrid() {
    const cv = () => $("fe-grid");
    let dragging = false, dragStart = null, dragBase = null, painting = null;
    let dragErase = false, dragIsShape = false, dragMoved = false;
    const cell = (e) => {
      const CELL = cellSize();
      const r = cv().getBoundingClientRect();
      return { x: Math.floor((e.clientX - r.left) / (r.width / M().maxwidth)),
               y: Math.floor((e.clientY - r.top) / (r.height / M().height)) };
    };
    const shapeCellsFor = (brush, x0, y0, x1, y1) => {
      if (brush === "line") return lineCells(x0, y0, x1, y1);
      if (brush === "rect") return rectCells(x0, y0, x1, y1, false);
      if (brush === "frect") return rectCells(x0, y0, x1, y1, true);
      if (brush === "oval") return ellipseCells(x0, y0, x1, y1, false);
      return [];
    };
    const overlayCells = (cells, v) => {
      const c = cv(), g = c.getContext("2d"), CELL = cellSize();
      g.fillStyle = v ? "rgba(77,163,255,.9)" : "rgba(255,255,255,.55)";
      for (const [x, y] of cells) {
        if (x < 0 || y < 0 || x >= M().maxwidth || y >= M().height) continue;
        g.fillRect(x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2);
      }
    };
    cv().addEventListener("contextmenu", (e) => e.preventDefault());
    cv().addEventListener("pointerdown", (e) => {
      if (!M()) return;
      e.preventDefault();
      try { cv().setPointerCapture(e.pointerId); } catch (_) {}
      const { x, y } = cell(e);
      if (x < 0 || x >= M().maxwidth || y < 0 || y >= M().height) return;
      const right = e.button === 2;
      // Bucket: flood-fill the connected region on click.
      if (ED.brush === "fill" && !e.shiftKey) {
        pushUndo();
        const W = M().maxwidth, H = M().height;
        const { cells, target } = floodCells(M().cols[ED.code], W, H, x, y);
        setCells(ED.code, cells, right ? 0 : (target ? 0 : 1));
        drawGrid(); drawPreview(); markStrip();
        return;
      }
      pushUndo();
      dragBase = M().cols[ED.code].slice();
      dragStart = { x, y };
      dragErase = right || ED.brush === "erase";
      dragIsShape = ["line", "rect", "frect", "oval"].includes(ED.brush) || e.shiftKey;
      dragging = true; dragMoved = false;
      if (!dragIsShape) {
        painting = dragErase ? 0 : (ED.brush === "pen" && !e.shiftKey)
          ? ((M().cols[ED.code][x] & (1n << BigInt(y))) ? 0 : 1) : 1;
        dot(x, y, painting);
        dragMoved = true;
      } else {
        painting = dragErase ? 0 : 1;
      }
    });
    cv().addEventListener("pointermove", (e) => {
      if (!dragging || !M()) return;
      const { x, y } = cell(e);
      if (x < 0 || x >= M().maxwidth || y < 0 || y >= M().height) {
        if (!dragIsShape) return;
      }
      if (!dragIsShape) {
        dot(x, y, painting);
        return;
      }
      // Shape / shift-line preview: restore base, apply shape, overlay.
      const cx = Math.max(0, Math.min(M().maxwidth - 1, x));
      const cy = Math.max(0, Math.min(M().height - 1, y));
      const brush = e.shiftKey && !["rect", "frect", "oval"].includes(ED.brush) ? "line" : ED.brush;
      const cells = shapeCellsFor(brush, dragStart.x, dragStart.y, cx, cy);
      M().cols[ED.code] = dragBase.slice();
      setCells(ED.code, cells, painting);
      drawGrid();
      overlayCells(cells, painting);
      dragMoved = true;
    });
    const end = (e) => {
      if (!dragging) { painting = null; return; }
      // Click without drag in a shape tool = single dot.
      if (dragIsShape && !dragMoved && M()) {
        M().cols[ED.code] = dragBase.slice();
        setCells(ED.code, [[dragStart.x, dragStart.y]], painting);
        drawGrid(); drawPreview();
      } else if (dragging) drawPreview();
      dragging = false; dragStart = null; dragBase = null; painting = null;
      markStrip();
    };
    cv().addEventListener("pointerup", end);
    cv().addEventListener("pointercancel", end);
  }
  function setCells(code, cells, v) {
    const cc = M().cols[code], W = M().maxwidth, H = M().height;
    for (const [x, y] of cells) {
      if (x < 0 || y < 0 || x >= W || y >= H) continue;
      if (v) cc[x] |= (1n << BigInt(y)); else cc[x] &= ~(1n << BigInt(y));
    }
  }
  function dot(x, y, v) {
    const cc = M().cols[ED.code];
    if (v) cc[x] |= (1n << BigInt(y)); else cc[x] &= ~(1n << BigInt(y));
    drawGrid(); drawPreview();
  }

  /* ---------- preview ---------- */
  function drawPreview() {
    const cv = $("fe-pcv");
    if (!M()) return;
    const text = $("fe-prev").value || "", z = 3;
    let w = 0;
    for (const ch of text) w += (M().adv[ch.codePointAt(0)] ?? M().adv[63] ?? 0);
    cv.width = Math.max(1, w * z + 8); cv.height = M().height * z + 8;
    const g = cv.getContext("2d");
    g.fillStyle = "#000"; g.fillRect(0, 0, cv.width, cv.height);
    let cx = 0;
    for (const ch of text) {
      const code = ch.codePointAt(0);
      const cc = (code >= 32 && code < 256 && M().cols[code]) ? M().cols[code] : M().cols[63];
      const adv = (code >= 32 && code < 256 && M().adv[code] != null) ? M().adv[code] : (M().adv[63] || 0);
      for (let x = 0; x < Math.min(adv, M().maxwidth); x++)
        for (let r = 0; r < M().height; r++)
          if (cc[x] & (1n << BigInt(r))) { g.fillStyle = "#FFB000"; g.fillRect((cx + x) * z + 4, r * z + 4, z, z); }
      cx += adv;
    }
    g.fillStyle = "rgba(0,0,0,.45)";
    for (let x = 0; x < cv.width; x += z) g.fillRect(x, 0, 1, cv.height);
    for (let y = 0; y < cv.height; y += z) g.fillRect(0, y, cv.width, 1);
  }

  function download(text, name) {    if (!M()) { err("Load or create a font first."); return; }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    a.download = name; document.body.appendChild(a); a.click(); a.remove();
    msg(`Downloaded ${name}.`);
  }
})();
