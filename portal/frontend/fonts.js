/* Fonts tab: preview every Hanover bitmap font + built-ins with your own text.
   Renders with the same blitter the layout editor uses, so WYSIWYG holds. */
"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const BUILTINS = [
    { id: "pixel-small", height: 8 }, { id: "pixel-medium", height: 12 },
    { id: "pixel-large", height: 20 }, { id: "pixel-huge", height: 32 },
    { id: "mono-5x7", height: 7 }, { id: "mono-6x8", height: 8 },
  ];
  const S = { fonts: [], detail: {}, filter: "", sort: "height" };

  window.FontsTab = { init() {
    if ($("ft-init")) { return; }
    $("tab-fonts").innerHTML = `
    <div id="fe-mount"></div>
    <div class="group"><div class="grouptitle">Font previewer</div><span id="ft-init"></span>
      <button id="ft-remap" class="tool" style="float:right" title="Rewrite old font ids (han-1912B3E1, han-LOGO19…) in all saved layouts to their current ids">Link old font ids</button>
      <p class="hint">Every Hanover bitmap font (<span class="kbd">han-…</span> ids for layouts) plus the built-in pixel fonts, drawn with the real glyphs. Click a row to copy its id. Old font ids from before the folders still render, and <b>Link old font ids</b> rewrites saved destinations to the current ids.</p>
      <div class="row">
        <div class="col"><label for="ft-text">Sample text</label><input id="ft-text" value="Burton 100 via Branston"></div>
        <div style="flex:0 0 110px"><label for="ft-scale">Preview zoom</label><select id="ft-scale"><option value="2">×2</option><option value="3" selected>×3</option><option value="4">×4</option></select></div>
        <div style="flex:0 0 130px"><label for="ft-sort">Sort by</label><select id="ft-sort"><option value="height">Pixel height</option><option value="name">Name</option><option value="coverage">Coverage</option></select></div>
      </div>
      <div class="row"><div class="col"><label for="ft-filter">Filter</label><input id="ft-filter" placeholder="e.g. 19, bold, arial"></div>
        <div style="align-self:end"><label style="font-weight:normal"><input type="checkbox" id="ft-full" style="width:auto"> Full ASCII only</label></div></div>
      <div class="hint" id="ft-count"></div>
      <div id="ft-list"></div>
      <div class="err" id="ft-err"></div>
    </div>`;
    for (const id of ["ft-text", "ft-scale", "ft-sort", "ft-filter", "ft-full"])
      $(id).addEventListener("input", () => { S.filter = $("ft-filter").value.toLowerCase(); S.sort = $("ft-sort").value; paint(); });
    $("ft-remap").onclick = async () => {
      const b = $("ft-remap");
      $("ft-err").textContent = "";
      b.disabled = true;
      try {
        const d = await api("/api/fonts/remap-old", { method: "POST" });
        $("ft-count").textContent = d.fonts
          ? `Rewrote ${d.fonts} old font id(s) across ${d.rows} saved layout(s).`
          : "No old font ids in saved layouts - nothing to rewrite.";
      } catch (e) {
        $("ft-err").textContent = "Remap failed: " + String(e.message || e);
      } finally {
        b.disabled = false;
      }
    };
    if (window.FontEdit) FontEdit.mount($("fe-mount"));
    load();
  } };

  async function load() {
    try {
      const r = await api("/api/fonts");
      S.fonts = (r.fonts || []).slice();
      paint();
      // fetch glyph details in the background, few at a time; transient
      // failures retry with backoff instead of sticking on "loading…"
      const fetchOne = async (fid) => {
        for (let t = 0; ; t++) {
          try { S.detail[fid] = await api("/api/fonts/" + String(fid).split("/").map(encodeURIComponent).join("/")); break; }
          catch (e) {
            if (t >= 4) { S.detail[fid] = { error: true }; break; }
            await new Promise((r2) => setTimeout(r2, 1000 * (t + 1)));
          }
        }
        paintOne(fid);
      };
      const q = S.fonts.slice();
      const workers = Array.from({ length: 4 }, async () => {
        while (q.length) {
          const f = q.shift();
          await fetchOne(f.id);
        }
      });
      await Promise.all(workers);
      paint();
    } catch (e) {
      $("ft-err").innerHTML = `Couldn't load fonts (${esc(String(e.message || e))}). <button id="ft-retry">Retry</button>`;
      const rb = $("ft-retry");
      if (rb) rb.onclick = () => { $("ft-err").textContent = ""; load(); };
    }
  }

  function rows() {
    let list = S.fonts.slice();
    if ($("ft-full") && $("ft-full").checked) list = list.filter((f) => (f.coverage || 0) >= 95);
    if (S.filter) {
      const q = S.filter;
      list = list.filter((f) => ((f.id || "") + " " + (f.name || "") + " " + (f.group || "")).toLowerCase().includes(q));
    }
    const byH = (a, b) => (a.height - b.height) || (a.id < b.id ? -1 : 1);
    if (S.sort === "name") list.sort((a, b) => (a.id < b.id ? -1 : 1));
    else if (S.sort === "coverage") list.sort((a, b) => (b.coverage || 0) - (a.coverage || 0) || byH(a, b));
    else list.sort(byH);
    return list;
  }

  function fontRow(f) {
    const legacy = (f.legacy_ids || []).length
      ? ` <span class="hint" title="Old font ids that still resolve to this font">old: ${esc(f.legacy_ids.join(", "))}</span>` : "";
    return `<div class="group" data-font="${esc(f.id)}" style="cursor:pointer;margin:6px 0" title="Click to copy ${esc(f.id)}">
        <b>${esc(f.stem || f.name || f.id)}</b> <span class="hint">${esc(f.id)} · ${f.height}px · ${f.coverage || 0}/95 ASCII · ${f.glyphs || 0} glyphs</span>${legacy}
        <span style="float:right"><button class="tool" data-edit="${esc(f.id)}">Edit</button></span>
        <div><canvas data-cv="${esc(f.id)}" style="background:#000;max-width:100%"></canvas></div>
      </div>`;
  }

  function buildTree(list) {
    const root = { name: "", path: "", children: new Map(), fonts: [] };
    for (const f of list) {
      const parts = String(f.group || "").split("/").filter(Boolean);
      let node = root;
      let prefix = "";
      for (const part of parts) {
        prefix = prefix ? prefix + "/" + part : part;
        if (!node.children.has(part)) node.children.set(part, { name: part, path: prefix, children: new Map(), fonts: [] });
        node = node.children.get(part);
      }
      node.fonts.push(f);
    }
    return root;
  }

  function renderNode(node, depth) {
    let h = "";
    const kids = [...node.children.values()].sort((a, b) => (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1));
    for (const kid of kids) {
      const total = (function count(n) { let c = n.fonts.length; for (const k of n.children.values()) c += count(k); return c; })(kid);
      h += `<details open style="margin:6px 0 6px ${depth * 12}px"><summary style="cursor:pointer"><b>${esc(kid.name)}</b> <span class="hint">${total} font(s) · ${esc(kid.path)}</span></summary>`;
      h += renderNode(kid, depth + 1);
      h += kid.fonts.map(fontRow).join("");
      h += `</details>`;
    }
    return h;
  }

  function paint() {
    const list = rows();
    const built = !S.filter || "pixel mono built-in".includes(S.filter) || BUILTINS.some((b) => b.id.includes(S.filter));
    $("ft-count").textContent = `${list.length} Hanover font(s)` + (Object.keys(S.detail).length < S.fonts.length ? ` · loading glyphs (${Object.keys(S.detail).length}/${S.fonts.length})…` : " · all loaded");
    let h = "";
    if (built) {
      h += `<div class="group"><div class="grouptitle">Built-in pixel fonts</div><div id="ft-built"></div></div>`;
    }
    if (!list.length) {
      h += `<p class="hint">No fonts match.</p>`;
    } else if (S.filter) {
      // Flat results while filtering so matches stay visible.
      h += list.map(fontRow).join("");
    } else {
      const tree = buildTree(list);
      h += `<div class="group"><div class="grouptitle">FONTS</div>`;
      h += tree.fonts.map(fontRow).join("");
      h += renderNode(tree, 0);
      h += `</div>`;
      if (!tree.children.size && !tree.fonts.length) h += `<p class="hint">No fonts match.</p>`;
    }
    $("ft-list").innerHTML = h;
    $("ft-list").querySelectorAll("[data-edit]").forEach((b) => b.onclick = (e) => {
      e.stopPropagation();
      if (window.FontEdit) FontEdit.load(b.dataset.edit);
    });
    $("ft-list").querySelectorAll("[data-font]").forEach((el) => el.onclick = () => {
      const id = el.dataset.font;
      (navigator.clipboard ? navigator.clipboard.writeText(id) : Promise.reject())
        .then(() => { $("ft-count").textContent = `Copied ${id}`; })
        .catch(() => { $("ft-count").textContent = id; });
    });
    if (built) paintBuiltins();
    for (const f of list) paintOne(f.id);
  }

  function paintOne(fid) {
    const sel = 'canvas[data-cv="' + String(fid).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"]';
    const cv = document.querySelector(sel);
    if (!cv) return;
    const f = S.detail[fid];
    const H = (typeof LayoutEditor !== "undefined" && LayoutEditor.hanover) || null;
    const text = ($("ft-text") || {}).value || "";
    const z = parseInt(($("ft-scale") || {}).value || "3", 10);
    const drawMsg = (msg) => {
      cv.width = 300; cv.height = 24;
      const g = cv.getContext("2d"); g.fillStyle = "#000"; g.fillRect(0, 0, cv.width, cv.height);
      g.fillStyle = "#666"; g.font = "12px monospace"; g.fillText(msg, 6, 16);
    };
    if (f && f.error) { drawMsg("failed to load"); return; }
    if (!f || !H) { drawMsg(f ? "" : "loading…"); return; }
    const tw = Math.max(1, H.width(f, text, 0)), th = Math.max(1, f.height);
    cv.width = tw * z + 8; cv.height = th * z + 8;
    const g = cv.getContext("2d");
    g.fillStyle = "#000"; g.fillRect(0, 0, cv.width, cv.height);
    g.save(); g.scale(z, z); g.translate(4 / z, 4 / z);
    g.imageSmoothingEnabled = false;
    H.draw(g, f, text, 0, 0, "#FFB000", 0);
    g.restore();
    grid(g, cv.width, cv.height, z);
  }

  function paintBuiltins() {
    const box = $("ft-built");
    if (!box) return;
    const text = ($("ft-text") || {}).value || "";
    const z = 2;
    box.innerHTML = BUILTINS.map((b) =>
      `<div data-font="${b.id}" style="cursor:pointer;margin:6px 0" title="Click to copy ${b.id}">
        <b>${b.id}</b> <span class="hint">~${b.height}px · built-in (approximation)</span><br>
        <canvas data-bcv="${b.id}" style="background:#000;max-width:100%"></canvas></div>`).join("");
    box.querySelectorAll("[data-font]").forEach((el) => el.onclick = () => {
      const id = el.dataset.font;
      (navigator.clipboard ? navigator.clipboard.writeText(id) : Promise.reject()).then(() => { $("ft-count").textContent = `Copied ${id}`; });
    });
    for (const b of BUILTINS) {
      const cv = box.querySelector(`canvas[data-bcv="${b.id}"]`);
      const g = cv.getContext("2d");
      g.font = `${b.height}px monospace`;
      const tw = Math.max(1, Math.ceil(g.measureText(text).width));
      cv.width = tw * z + 8; cv.height = (b.height + 4) * z;
      g.fillStyle = "#000"; g.fillRect(0, 0, cv.width, cv.height);
      g.font = `${b.height * z}px monospace`; g.fillStyle = "#FFB000"; g.textBaseline = "top";
      g.fillText(text, 4, 2 * z);
      grid(g, cv.width, cv.height, z);
    }
  }

  function grid(g, w, h, z) {
    g.fillStyle = "rgba(0,0,0,.45)";
    for (let x = 0; x < w; x += z) g.fillRect(x, 0, 1, h);
    for (let y = 0; y < h; y += z) g.fillRect(0, y, w, 1);
  }
})();
