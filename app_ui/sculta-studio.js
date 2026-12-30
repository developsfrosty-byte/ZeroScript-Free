/* ZeroScript Code v3.0 — Sculta 3D CAD Studio & Zero-CDN 3D Mesh Viewport */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const state = {
    templates: [],
    mesh: null,
    mode: "solid", // solid | wire | xray
    yaw: 0.72,
    pitch: 0.44,
    dist: 14,
    dragging: false,
    lastX: 0,
    lastY: 0,
    initialized: false,
    luau: "",
    exports: {},
  };

  async function api(path, body = null) {
    if (window.__TAURI_INTERNALS__ && typeof window.__TAURI_INTERNALS__.invoke === "function") {
      return window.__TAURI_INTERNALS__.invoke("request", { action: "api", params: { path, body: body || {} } });
    }
    const opts = body
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { method: "GET" };
    const r = await fetch(path, opts);
    return r.json();
  }

  function toast(msg) {
    if (window.ZSToast) return window.ZSToast(msg);
    console.log("[Sculta]", msg);
  }

  function projectPoint(p, yaw, pitch, dist, cx, cy, scale) {
    const cyaw = Math.cos(yaw), syaw = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);
    const x1 = p[0] * cyaw - p[2] * syaw;
    const z1 = p[0] * syaw + p[2] * cyaw;
    const y2 = p[1] * cp - z1 * sp;
    const z2 = p[1] * sp + z1 * cp + dist;
    const inv = scale / Math.max(0.5, z2);
    return [cx + x1 * inv, cy - y2 * inv, z2];
  }

  function render3D() {
    const canvas = $("#sculta-canvas");
    if (!canvas) return;
    const wrap = canvas.parentElement;
    const w = Math.max(320, wrap.clientWidth || 720);
    const h = Math.max(260, wrap.clientHeight || 480);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, w, h);

    const cx = w * 0.5;
    const cy = h * 0.54;
    const scale = Math.min(w, h) * 0.92;

    // Draw Roblox stud floor grid at Y=0
    const gridMax = 10;
    const centerY = state.mesh ? state.mesh.centerY : 2;
    ctx.lineWidth = 1;
    for (let i = -gridMax; i <= gridMax; i += 2) {
      ctx.strokeStyle = i === 0 ? "rgba(56,189,248,0.28)" : "rgba(148,163,184,0.12)";
      const a = projectPoint([i, -centerY, -gridMax], state.yaw, state.pitch, state.dist, cx, cy, scale);
      const b = projectPoint([i, -centerY, gridMax], state.yaw, state.pitch, state.dist, cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();

      const c = projectPoint([-gridMax, -centerY, i], state.yaw, state.pitch, state.dist, cx, cy, scale);
      const d = projectPoint([gridMax, -centerY, i], state.yaw, state.pitch, state.dist, cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(d[0], d[1]); ctx.stroke();
    }

    if (!state.mesh || !state.mesh.faces.length) return;
    const { vertices, faces, colors, center } = state.mesh;
    const light = [0.46, 0.72, 0.52];
    const lLen = Math.hypot(...light);
    const lx = light[0] / lLen, ly = light[1] / lLen, lz = light[2] / lLen;

    const proj = vertices.map((v) =>
      projectPoint([v[0] - center[0], v[1] - center[1], v[2] - center[2]], state.yaw, state.pitch, state.dist, cx, cy, scale)
    );

    const drawList = [];
    for (let i = 0; i < faces.length; i++) {
      const f = faces[i];
      const va = vertices[f[0]], vb = vertices[f[1]], vc = vertices[f[2]];
      const pa = proj[f[0]], pb = proj[f[1]], pc = proj[f[2]];
      if (!va || !vb || !vc || !pa || !pb || !pc) continue;
      const ux = vb[0] - va[0], uy = vb[1] - va[1], uz = vb[2] - va[2];
      const vx = vc[0] - va[0], vy = vc[1] - va[1], vz = vc[2] - va[2];
      let nx = uy * vz - uz * vy;
      let ny = uz * vx - ux * vz;
      let nz = ux * vy - uy * vx;
      const nl = Math.hypot(nx, ny, nz);
      if (nl < 1e-6) continue;
      nx /= nl; ny /= nl; nz /= nl;
      const ndl = Math.abs(nx * lx + ny * ly + nz * lz);
      const shade = 0.30 + 0.70 * ndl;
      const depth = (pa[2] + pb[2] + pc[2]) / 3;
      const col = colors[i] || [160, 185, 220];
      drawList.push({ pa, pb, pc, depth, col, shade });
    }
    drawList.sort((a, b) => b.depth - a.depth);

    for (const tri of drawList) {
      ctx.beginPath();
      ctx.moveTo(tri.pa[0], tri.pa[1]);
      ctx.lineTo(tri.pb[0], tri.pb[1]);
      ctx.lineTo(tri.pc[0], tri.pc[1]);
      ctx.closePath();
      if (state.mode === "wire") {
        ctx.strokeStyle = "rgba(56,189,248,0.85)";
        ctx.lineWidth = 0.9;
        ctx.stroke();
      } else {
        const r = Math.min(255, Math.round(tri.col[0] * tri.shade));
        const g = Math.min(255, Math.round(tri.col[1] * tri.shade));
        const b = Math.min(255, Math.round(tri.col[2] * tri.shade));
        ctx.fillStyle = state.mode === "xray" ? `rgba(${r},${g},${b},0.34)` : `rgb(${r},${g},${b})`;
        ctx.fill();
        ctx.strokeStyle = state.mode === "xray" ? "rgba(56,189,248,0.4)" : "rgba(9,12,18,0.28)";
        ctx.lineWidth = 0.6;
        ctx.stroke();
      }
    }
  }

  function applyEvalResult(res) {
    if (!res || !res.ok) {
      $("#sculta-error").textContent = (res && res.error) || "Evaluation failed";
      return;
    }
    $("#sculta-error").textContent = "";
    const m = res.metrics || {};
    $("#sc-tris").textContent = `${m.triangles || 0} / ${m.budgetMax || 10000}`;
    $("#sc-tris").style.color = m.budgetOk ? "var(--green)" : "var(--red)";
    $("#sc-verts").textContent = String(m.vertices || 0);
    const dims = m.dimensions || [0, 0, 0];
    $("#sc-dims").textContent = `${dims[0]} × ${dims[1]} × ${dims[2]} studs`;
    $("#sc-manifold").textContent = m.watertight ? "Watertight ✓" : `${m.nonManifoldEdges || 0} open`;
    $("#sc-manifold").style.color = m.watertight ? "var(--green)" : "var(--amber)";

    state.luau = res.luau || "";
    $("#sculta-luau-out").textContent = state.luau;
    $("#sculta-vp-svg").innerHTML = res.svg || "<div class='muted-sm' style='padding:16px'>No SVG generated.</div>";

    state.exports = res.exports || {};
    if (state.exports.glb) $("#lnk-sculta-glb").href = "/" + state.exports.glb;
    if (state.exports.obj) $("#lnk-sculta-obj").href = "/" + state.exports.obj;

    const p = res.preview || { vertices: [], faces: [], colors: [] };
    if (p.vertices && p.vertices.length) {
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
      for (const v of p.vertices) {
        if (v[0] < minX) minX = v[0]; if (v[0] > maxX) maxX = v[0];
        if (v[1] < minY) minY = v[1]; if (v[1] > maxY) maxY = v[1];
        if (v[2] < minZ) minZ = v[2]; if (v[2] > maxZ) maxZ = v[2];
      }
      const span = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 1);
      state.mesh = {
        vertices: p.vertices,
        faces: p.faces,
        colors: p.colors,
        center: [(minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2],
        centerY: (maxY - minY) / 2,
      };
      state.dist = Math.max(6, span * 2.15);
    }
    render3D();
  }

  async function evaluateCurrent() {
    const code = $("#sculta-code").value;
    const name = ($("#sculta-name").value || "sculta_model").trim();
    const strict = $("#sculta-strict").checked;
    const res = await api("/api/sculta/eval", { code, name, strict, formats: ["glb", "obj", "stl", "svg"] });
    applyEvalResult(res);
    if (res && res.ok) toast(`Sculta evaluated: ${res.metrics.triangles} tris (${res.elapsedMs}ms)`);
  }

  async function init() {
    if (state.initialized) {
      render3D();
      return;
    }
    state.initialized = true;
    const st = await api("/api/sculta/status").catch(() => null);
    if (st && st.engine) $("#sculta-engine-badge").textContent = st.nativeCli ? "Native CLI" : "Pipe 3.0";

    const tplRes = await api("/api/sculta/templates").catch(() => ({ templates: [] }));
    state.templates = tplRes.templates || [];
    const sel = $("#sculta-template-select");
    sel.innerHTML = state.templates.map((t) => `<option value="${t.id}">${t.name}</option>`).join("");
    sel.addEventListener("change", () => {
      const tpl = state.templates.find((x) => x.id === sel.value);
      if (tpl) {
        $("#sculta-name").value = tpl.id;
        $("#sculta-code").value = tpl.code;
        evaluateCurrent();
      }
    });

    if (state.templates.length) {
      $("#sculta-name").value = state.templates[0].id;
      $("#sculta-code").value = state.templates[0].code;
    }

    $$(".op-chip", $("#sculta-op-chips")).forEach((b) =>
      b.addEventListener("click", () => {
        const ta = $("#sculta-code");
        const ins = b.dataset.ins || "";
        const s = ta.selectionStart || ta.value.length;
        ta.value = ta.value.slice(0, s) + ins + ta.value.slice(s);
        ta.focus();
      })
    );

    $("#btn-sculta-eval").addEventListener("click", evaluateCurrent);
    $("#sculta-code").addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        evaluateCurrent();
      }
    });

    $$("[data-sv]", $("#sculta-view-tabs")).forEach((b) =>
      b.addEventListener("click", () => {
        $$("[data-sv]", $("#sculta-view-tabs")).forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        const v = b.dataset.sv;
        $("#sculta-vp-3d").classList.toggle("hidden", v !== "3d");
        $("#sculta-vp-svg").classList.toggle("hidden", v !== "svg");
        $("#sculta-vp-luau").classList.toggle("hidden", v !== "luau");
        if (v === "3d") render3D();
      })
    );

    for (const [id, m] of [["#btn-sculta-solid", "solid"], ["#btn-sculta-wire", "wire"], ["#btn-sculta-xray", "xray"]]) {
      $(id).addEventListener("click", () => {
        state.mode = m;
        ["#btn-sculta-solid", "#btn-sculta-wire", "#btn-sculta-xray"].forEach((x) => $(x).classList.toggle("active", x === id));
        render3D();
      });
    }

    $("#btn-sculta-open-dir").addEventListener("click", () => api("/api/open_folder", { folder: "sculta" }));
    $("#btn-sculta-push").addEventListener("click", async () => {
      const r = await api("/api/sculta/push_studio", { code: $("#sculta-code").value, name: $("#sculta-name").value });
      toast(r && r.ok ? "Spawned Sculta model in Roblox Studio!" : (r && r.error) || "Roblox Studio not connected");
    });

    $("#btn-sculta-ai-gen").addEventListener("click", async () => {
      const prompt = ($("#sculta-ai-prompt").value || "").trim();
      if (!prompt) return toast("Describe a 3D model first");
      toast("Generating Sculta-Pipe CAD script in-app…");
      const r = await api("/api/ai/generate_sculta", { prompt, name: $("#sculta-name").value || "ai_model" });
      if (r && r.code) {
        $("#sculta-code").value = r.code;
        if (r.eval) applyEvalResult(r.eval);
        toast(`Generated via ${r.providerUsed || "AI Router"}!`);
      } else {
        toast((r && r.error) || "Could not generate Sculta model");
      }
    });

    // Orbit camera controls
    const canvas = $("#sculta-canvas");
    canvas.addEventListener("mousedown", (e) => {
      state.dragging = true; state.lastX = e.clientX; state.lastY = e.clientY;
    });
    window.addEventListener("mouseup", () => { state.dragging = false; });
    window.addEventListener("mousemove", (e) => {
      if (!state.dragging) return;
      state.yaw += (e.clientX - state.lastX) * 0.01;
      state.pitch = Math.max(-1.3, Math.min(1.4, state.pitch + (e.clientY - state.lastY) * 0.01));
      state.lastX = e.clientX; state.lastY = e.clientY;
      render3D();
    });
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      state.dist = Math.max(3, Math.min(45, state.dist + e.deltaY * 0.012));
      render3D();
    }, { passive: false });

    new ResizeObserver(() => render3D()).observe($("#sculta-vp-3d"));
    await evaluateCurrent();
  }

  window.ScultaStudio = {
    init,
    loadCode(code, name = "ai_sculta_model") {
      init().then(() => {
        $("#sculta-name").value = name;
        $("#sculta-code").value = code;
        evaluateCurrent();
      });
    },
  };
})();

