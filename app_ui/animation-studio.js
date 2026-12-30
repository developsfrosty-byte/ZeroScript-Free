/* ZeroScript Code v3.0 — Animation Studio 3D Rig Viewport, Timeline & Luau Compiler */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const state = {
    presets: [],
    rigs: {},
    savedClips: [],
    clip: null,
    selectedPresetId: "heroic_idle",
    selectedJoint: "RightShoulder",
    playing: true,
    t: 0,
    lastTs: 0,
    raf: null,
    yaw: 0.45,
    pitch: 0.22,
    dist: 11.5,
    dragging: false,
    lastX: 0,
    lastY: 0,
    compileMode: "motor6d_module",
    initialized: false,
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
    console.log("[AnimStudio]", msg);
  }

  function rotVec(v, rxDeg, ryDeg, rzDeg) {
    const rx = (rxDeg * Math.PI) / 180;
    const ry = (ryDeg * Math.PI) / 180;
    const rz = (rzDeg * Math.PI) / 180;
    let [x, y, z] = v;
    // X
    let y1 = y * Math.cos(rx) - z * Math.sin(rx);
    let z1 = y * Math.sin(rx) + z * Math.cos(rx);
    // Y
    let x2 = x * Math.cos(ry) + z1 * Math.sin(ry);
    let z2 = -x * Math.sin(ry) + z1 * Math.cos(ry);
    // Z
    let x3 = x2 * Math.cos(rz) - y1 * Math.sin(rz);
    let y3 = x2 * Math.sin(rz) + y1 * Math.cos(rz);
    return [x3, y3, z2];
  }

  function samplePoseAt(timeSec) {
    const clip = state.clip;
    if (!clip || !clip.keyframes || !clip.keyframes.length) return {};
    const kfs = [...clip.keyframes].sort((a, b) => a.time - b.time);
    let a = kfs[0], b = kfs[kfs.length - 1];
    for (let i = 0; i < kfs.length - 1; i++) {
      if (timeSec >= kfs[i].time && timeSec <= kfs[i + 1].time) {
        a = kfs[i]; b = kfs[i + 1];
        break;
      }
    }
    const span = Math.max(0.0001, b.time - a.time);
    const raw = Math.max(0, Math.min(1, (timeSec - a.time) / span));
    const s = a.easing === "Linear" ? raw : raw * raw * (3 - 2 * raw);
    const out = {};
    const keys = new Set([...Object.keys(a.poses || {}), ...Object.keys(b.poses || {})]);
    for (const k of keys) {
      const pa = (a.poses && a.poses[k]) || { pos: [0, 0, 0], rot: [0, 0, 0] };
      const pb = (b.poses && b.poses[k]) || { pos: [0, 0, 0], rot: [0, 0, 0] };
      out[k] = {
        pos: [0, 1, 2].map((i) => (pa.pos[i] || 0) + ((pb.pos[i] || 0) - (pa.pos[i] || 0)) * s),
        rot: [0, 1, 2].map((i) => (pa.rot[i] || 0) + ((pb.rot[i] || 0) - (pa.rot[i] || 0)) * s),
      };
    }
    return out;
  }

  function project(p, cx, cy, scale) {
    const cyaw = Math.cos(state.yaw), syaw = Math.sin(state.yaw);
    const cp = Math.cos(state.pitch), sp = Math.sin(state.pitch);
    const x1 = p[0] * cyaw - p[2] * syaw;
    const z1 = p[0] * syaw + p[2] * cyaw;
    const y2 = (p[1] - 2.6) * cp - z1 * sp;
    const z2 = (p[1] - 2.6) * sp + z1 * cp + state.dist;
    const inv = scale / Math.max(0.8, z2);
    return [cx + x1 * inv, cy - y2 * inv, z2];
  }

  function buildSkeletonPoints(rigType, poses) {
    const g = (j) => poses[j] || { pos: [0, 0, 0], rot: [0, 0, 0] };
    const rootP = g("Root").pos || [0, 0, 0];
    const rootR = g("Root").rot || [0, 0, 0];
    const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
    const chain = (origin, rAcc, offset, localRot) => {
      const nr = [rAcc[0] + localRot[0], rAcc[1] + localRot[1], rAcc[2] + localRot[2]];
      return { pt: add(origin, rotVec(offset, nr[0], nr[1], nr[2])), rot: nr };
    };

    if (rigType === "Quadruped") {
      const pel = add([0, 2.0, -1.0], rootP);
      const sp = chain(pel, rootR, [0, 0.1, 2.2], g("Spine").rot);
      const hd = chain(sp.pt, sp.rot, [0, 0.85, 1.0], g("Neck").rot);
      const tl = chain(pel, rootR, [0, 0.35, -1.5], g("Tail").rot);
      const fl = chain(sp.pt, sp.rot, [-0.65, -1.8, 0.1], g("FrontLeftLeg").rot);
      const fr = chain(sp.pt, sp.rot, [0.65, -1.8, 0.1], g("FrontRightLeg").rot);
      const bl = chain(pel, rootR, [-0.65, -1.8, 0], g("BackLeftLeg").rot);
      const br = chain(pel, rootR, [0.65, -1.8, 0], g("BackRightLeg").rot);
      return [
        { a: pel, b: sp.pt, w: 18, c: "#3b82f6" },
        { a: sp.pt, b: hd.pt, w: 16, c: "#38bdf8" },
        { a: pel, b: tl.pt, w: 8, c: "#94a3b8" },
        { a: sp.pt, b: fl.pt, w: 10, c: "#10b981" },
        { a: sp.pt, b: fr.pt, w: 10, c: "#10b981" },
        { a: pel, b: bl.pt, w: 10, c: "#f59e0b" },
        { a: pel, b: br.pt, w: 10, c: "#f59e0b" },
      ];
    }

    if (rigType === "Viewmodel") {
      const cam = add([0, 2.5, 0], g("CameraRoot").pos);
      const cr = g("CameraRoot").rot;
      const la = chain(cam, cr, [-1.0, -0.7, -1.8], g("LeftArm").rot);
      const ra = chain(cam, cr, [1.0, -0.7, -1.8], g("RightArm").rot);
      const wp = chain(ra.pt, ra.rot, [0, 0.15, -1.3], g("WeaponGrip").rot);
      return [
        { a: add(cam, [-1.2, -1.1, 0.2]), b: la.pt, w: 16, c: "#38bdf8" },
        { a: add(cam, [1.2, -1.1, 0.2]), b: ra.pt, w: 16, c: "#d97757" },
        { a: ra.pt, b: wp.pt, w: 10, c: "#f59e0b" },
      ];
    }

    // R15 / R6 Humanoid
    const pelvis = add([0, 2.4, 0], rootP);
    const waist = chain(pelvis, rootR, [0, 1.35, 0], g("Waist").rot);
    const neck = chain(waist.pt, waist.rot, [0, 0.9, 0], g("Neck").rot);
    const lsS = add(waist.pt, rotVec([-1.15, -0.05, 0], waist.rot[0], waist.rot[1], waist.rot[2]));
    const rsS = add(waist.pt, rotVec([1.15, -0.05, 0], waist.rot[0], waist.rot[1], waist.rot[2]));
    const lElb = chain(lsS, waist.rot, [0, -0.95, 0], g("LeftShoulder").rot);
    const lWri = chain(lElb.pt, lElb.rot, [0, -0.95, 0], g("LeftElbow").rot);
    const rElb = chain(rsS, waist.rot, [0, -0.95, 0], g("RightShoulder").rot);
    const rWri = chain(rElb.pt, rElb.rot, [0, -0.95, 0], g("RightElbow").rot);

    const lhS = add(pelvis, rotVec([-0.55, -0.1, 0], rootR[0], rootR[1], rootR[2]));
    const rhS = add(pelvis, rotVec([0.55, -0.1, 0], rootR[0], rootR[1], rootR[2]));
    const lKnee = chain(lhS, rootR, [0, -1.15, 0], g("LeftHip").rot);
    const lFoot = chain(lKnee.pt, lKnee.rot, [0, -1.1, 0], g("LeftKnee").rot);
    const rKnee = chain(rhS, rootR, [0, -1.15, 0], g("RightHip").rot);
    const rFoot = chain(rKnee.pt, rKnee.rot, [0, -1.1, 0], g("RightKnee").rot);

    return [
      { a: pelvis, b: waist.pt, w: 22, c: "#3b82f6", jid: "Waist" },
      { a: waist.pt, b: neck.pt, w: 18, c: "#e2e8f0", head: true, jid: "Neck" },
      { a: lsS, b: lElb.pt, w: 11, c: "#38bdf8", jid: "LeftShoulder" },
      { a: lElb.pt, b: lWri.pt, w: 9, c: "#7dd3fc", jid: "LeftElbow" },
      { a: rsS, b: rElb.pt, w: 11, c: "#d97757", jid: "RightShoulder" },
      { a: rElb.pt, b: rWri.pt, w: 9, c: "#f59e0b", jid: "RightElbow" },
      { a: lhS, b: lKnee.pt, w: 12, c: "#10b981", jid: "LeftHip" },
      { a: lKnee.pt, b: lFoot.pt, w: 10, c: "#34d399", jid: "LeftKnee" },
      { a: rhS, b: rKnee.pt, w: 12, c: "#10b981", jid: "RightHip" },
      { a: rKnee.pt, b: rFoot.pt, w: 10, c: "#34d399", jid: "RightKnee" },
    ];
  }

  function renderFrame() {
    const canvas = $("#anim-canvas");
    if (!canvas) return;
    const wrap = canvas.parentElement;
    const w = Math.max(320, wrap.clientWidth || 680);
    const h = Math.max(260, wrap.clientHeight || 460);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, w, h);

    const cx = w * 0.5, cy = h * 0.56;
    const scale = Math.min(w, h) * 0.95;

    // Floor stud grid
    ctx.lineWidth = 1;
    for (let i = -8; i <= 8; i += 2) {
      ctx.strokeStyle = i === 0 ? "rgba(217,119,87,0.32)" : "rgba(148,163,184,0.12)";
      const a = project([i, 0, -8], cx, cy, scale);
      const b = project([i, 0, 8], cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
      const c = project([-8, 0, i], cx, cy, scale);
      const d = project([8, 0, i], cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(d[0], d[1]); ctx.stroke();
    }

    if (!state.clip) return;
    const poses = samplePoseAt(state.t);
    const bones = buildSkeletonPoints(state.clip.rig || "R15", poses);
    const drawBones = bones.map((bn) => {
      const pa = project(bn.a, cx, cy, scale);
      const pb = project(bn.b, cx, cy, scale);
      return { ...bn, pa, pb, depth: (pa[2] + pb[2]) / 2 };
    }).sort((a, b) => b.depth - a.depth);

    for (const bn of drawBones) {
      ctx.lineCap = "round";
      ctx.strokeStyle = bn.jid === state.selectedJoint ? "#ffffff" : bn.c;
      ctx.lineWidth = Math.max(4, bn.w * (scale / (bn.depth * 32)));
      ctx.beginPath();
      ctx.moveTo(bn.pa[0], bn.pa[1]);
      ctx.lineTo(bn.pb[0], bn.pb[1]);
      ctx.stroke();

      ctx.fillStyle = "#0b0e14";
      ctx.beginPath(); ctx.arc(bn.pa[0], bn.pa[1], 3.2, 0, Math.PI * 2); ctx.fill();
      if (bn.head) {
        const hr = Math.max(10, 18 * (scale / (bn.pb[2] * 32)));
        ctx.fillStyle = "#f1f5f9";
        ctx.beginPath(); ctx.arc(bn.pb[0], bn.pb[1], hr, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = "#d97757"; ctx.lineWidth = 2; ctx.stroke();
      }
    }

    const dur = Math.max(0.05, state.clip.duration || 1);
    $("#anim-time-lbl").textContent = `${state.t.toFixed(2)}s / ${dur.toFixed(2)}s`;
    $("#anim-scrub").value = String(state.t / dur);
  }

  function tick(ts) {
    if (!state.lastTs) state.lastTs = ts;
    const dt = Math.min(0.1, (ts - state.lastTs) / 1000);
    state.lastTs = ts;
    if (state.playing && state.clip) {
      const dur = Math.max(0.05, state.clip.duration || 1);
      state.t += dt;
      if (state.t >= dur) state.t = state.clip.loop ? state.t % dur : 0;
    }
    if ($("#view-animation").classList.contains("active")) renderFrame();
    state.raf = requestAnimationFrame(tick);
  }

  function renderMarkers() {
    const host = $("#anim-kf-markers");
    if (!host || !state.clip) return;
    const dur = Math.max(0.05, state.clip.duration || 1);
    host.innerHTML = (state.clip.keyframes || []).map((kf, idx) =>
      `<span class="kf-mark" data-kfi="${idx}" style="left:${Math.min(100, (kf.time / dur) * 100)}%" title="KF ${idx + 1} @ ${kf.time.toFixed(2)}s"></span>`
    ).join("");
    $$(".kf-mark", host).forEach((el) =>
      el.addEventListener("click", () => {
        const kf = state.clip.keyframes[Number(el.dataset.kfi)];
        if (kf) { state.t = kf.time; state.playing = false; $("#btn-anim-play").textContent = "▶ Play"; syncJointSliders(); renderFrame(); }
      })
    );
  }

  function nearestKf() {
    if (!state.clip || !state.clip.keyframes.length) return null;
    let best = state.clip.keyframes[0], bestD = Infinity;
    for (const kf of state.clip.keyframes) {
      const d = Math.abs(kf.time - state.t);
      if (d < bestD) { bestD = d; best = kf; }
    }
    return best;
  }

  function syncJointSliders() {
    const kf = nearestKf();
    if (!kf) return;
    const j = (kf.poses && kf.poses[state.selectedJoint]) || { pos: [0, 0, 0], rot: [0, 0, 0] };
    $("#aj-rx").value = j.rot[0] || 0; $("#aj-rx-val").textContent = `${Math.round(j.rot[0] || 0)}°`;
    $("#aj-ry").value = j.rot[1] || 0; $("#aj-ry-val").textContent = `${Math.round(j.rot[1] || 0)}°`;
    $("#aj-rz").value = j.rot[2] || 0; $("#aj-rz-val").textContent = `${Math.round(j.rot[2] || 0)}°`;
    $("#aj-py").value = j.pos[1] || 0; $("#aj-py-val").textContent = Number(j.pos[1] || 0).toFixed(2);
    $("#aj-easing").value = kf.easing || "Cubic";
  }

  function syncJointDropdown() {
    if (!state.clip) return;
    const schema = state.rigs[state.clip.rig] || state.rigs.R15;
    const joints = (schema && schema.joints) || [];
    const sel = $("#anim-joint-select");
    sel.innerHTML = joints.map((j) => `<option value="${j.id}">${j.id} (${j.part})</option>`).join("");
    if (joints.some((j) => j.id === state.selectedJoint)) sel.value = state.selectedJoint;
    else if (joints[0]) { state.selectedJoint = joints[0].id; sel.value = state.selectedJoint; }
  }

  async function recompileLuau() {
    if (!state.clip) return;
    const r = await api("/api/anim/compile", { clip: state.clip, mode: state.compileMode });
    if (r && r.ok) $("#anim-luau-out").textContent = r.luau || "";
  }

  async function loadClip(clip) {
    state.clip = clip;
    state.t = 0;
    $("#anim-clip-title").textContent = `${clip.name} (${clip.rig})`;
    $("#anim-dur").value = clip.duration; $("#anim-dur-val").textContent = `${clip.duration}s`;
    $("#anim-loop").checked = !!clip.loop;
    $("#anim-priority").value = clip.priority || "Action";
    $("#anim-rig-select").value = clip.rig || "R15";
    syncJointDropdown();
    syncJointSliders();
    renderMarkers();
    await recompileLuau();
    renderFrame();
  }

  async function generateFromPreset(presetId) {
    state.selectedPresetId = presetId;
    $$(".preset-btn", $("#anim-preset-list")).forEach((b) => b.classList.toggle("active", b.dataset.pid === presetId));
    const res = await api("/api/anim/generate", {
      preset_id: presetId,
      rig_type: $("#anim-rig-select").value,
      duration: Number($("#anim-dur").value || 1.0),
      speed: Number($("#anim-spd").value || 1.0),
      intensity: Number($("#anim-int").value || 1.0),
      overshoot: Number($("#anim-ov").value || 0.15),
      loop: $("#anim-loop").checked,
      priority: $("#anim-priority").value,
    });
    if (res && res.ok) await loadClip(res.clip);
  }

  async function refreshSavedClips() {
    const r = await api("/api/anim/clips").catch(() => ({ clips: [] }));
    state.savedClips = r.clips || [];
    const box = $("#anim-saved-list");
    box.innerHTML = state.savedClips.map((c) =>
      `<button class="preset-btn" data-cid="${c.id}" type="button">${c.name}<small>${c.rig} · ${c.duration}s</small></button>`
    ).join("") || `<div class="muted-sm">No saved clips yet.</div>`;
    $$("[data-cid]", box).forEach((b) => b.addEventListener("click", () => {
      const c = state.savedClips.find((x) => x.id === b.dataset.cid);
      if (c) loadClip(JSON.parse(JSON.stringify(c)));
    }));
  }

  async function init() {
    if (state.initialized) { renderFrame(); return; }
    state.initialized = true;

    const pRes = await api("/api/anim/presets").catch(() => ({ presets: [], rigs: {} }));
    state.presets = pRes.presets || [];
    state.rigs = pRes.rigs || {};

    const pBox = $("#anim-preset-list");
    pBox.innerHTML = state.presets.map((p) =>
      `<button class="preset-btn" data-pid="${p.id}" type="button">${p.name}<small>${p.category} · ${p.rig} · ${p.duration}s</small></button>`
    ).join("");
    $$("[data-pid]", pBox).forEach((b) => b.addEventListener("click", () => generateFromPreset(b.dataset.pid)));

    for (const [id, lbl, sfx] of [["#anim-dur", "#anim-dur-val", "s"], ["#anim-spd", "#anim-spd-val", "x"], ["#anim-int", "#anim-int-val", "x"], ["#anim-ov", "#anim-ov-val", ""]]) {
      $(id).addEventListener("input", () => { $(lbl).textContent = `${$(id).value}${sfx}`; });
    }
    $("#btn-anim-rebuild").addEventListener("click", () => generateFromPreset(state.selectedPresetId));
    $("#anim-rig-select").addEventListener("change", () => generateFromPreset(state.selectedPresetId));

    $("#btn-anim-play").addEventListener("click", () => {
      state.playing = !state.playing;
      $("#btn-anim-play").textContent = state.playing ? "⏸ Pause" : "▶ Play";
    });
    $("#anim-scrub").addEventListener("input", () => {
      if (!state.clip) return;
      state.t = Number($("#anim-scrub").value) * (state.clip.duration || 1);
      syncJointSliders();
      renderFrame();
    });
    $("#anim-joint-select").addEventListener("change", (e) => { state.selectedJoint = e.target.value; syncJointSliders(); renderFrame(); });

    const onPoseSlide = () => {
      const kf = nearestKf();
      if (!kf) return;
      kf.poses = kf.poses || {};
      kf.poses[state.selectedJoint] = {
        pos: [0, Number($("#aj-py").value), 0],
        rot: [Number($("#aj-rx").value), Number($("#aj-ry").value), Number($("#aj-rz").value)],
      };
      kf.easing = $("#aj-easing").value;
      $("#aj-rx-val").textContent = `${$("#aj-rx").value}°`;
      $("#aj-ry-val").textContent = `${$("#aj-ry").value}°`;
      $("#aj-rz-val").textContent = `${$("#aj-rz").value}°`;
      $("#aj-py-val").textContent = Number($("#aj-py").value).toFixed(2);
      renderFrame();
      recompileLuau();
    };
    ["#aj-rx", "#aj-ry", "#aj-rz", "#aj-py", "#aj-easing"].forEach((s) => $(s).addEventListener("input", onPoseSlide));

    $("#btn-anim-add-kf").addEventListener("click", () => {
      if (!state.clip) return;
      const poses = samplePoseAt(state.t);
      state.clip.keyframes.push({ time: Number(state.t.toFixed(3)), easing: $("#aj-easing").value, direction: "Out", poses });
      state.clip.keyframes.sort((a, b) => a.time - b.time);
      renderMarkers(); recompileLuau(); toast("Added keyframe");
    });
    $("#btn-anim-del-kf").addEventListener("click", () => {
      if (!state.clip || state.clip.keyframes.length <= 2) return toast("Need at least 2 keyframes");
      const kf = nearestKf();
      state.clip.keyframes = state.clip.keyframes.filter((x) => x !== kf);
      renderMarkers(); recompileLuau(); toast("Deleted keyframe");
    });
    $("#btn-anim-mirror").addEventListener("click", () => {
      const kf = nearestKf();
      if (!kf) return;
      const swap = (n) => n.startsWith("Left") ? n.replace("Left", "Right") : n.startsWith("Right") ? n.replace("Right", "Left") : n;
      const next = {};
      for (const [k, v] of Object.entries(kf.poses || {})) {
        next[swap(k)] = { pos: [-(v.pos[0] || 0), v.pos[1] || 0, v.pos[2] || 0], rot: [v.rot[0] || 0, -(v.rot[1] || 0), -(v.rot[2] || 0)] };
      }
      kf.poses = next;
      syncJointSliders(); renderFrame(); recompileLuau(); toast("Mirrored pose L↔R");
    });

    $$("[data-anim-cam]").forEach((b) => b.addEventListener("click", () => {
      const c = b.dataset.animCam;
      if (c === "front") { state.yaw = 0; state.pitch = 0.08; }
      if (c === "side") { state.yaw = Math.PI / 2; state.pitch = 0.08; }
      if (c === "iso") { state.yaw = 0.52; state.pitch = 0.25; }
      if (c === "top") { state.yaw = 0; state.pitch = 1.35; }
      renderFrame();
    }));

    $$("[data-cmode]", $("#anim-compile-mode")).forEach((b) => b.addEventListener("click", () => {
      $$("[data-cmode]", $("#anim-compile-mode")).forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.compileMode = b.dataset.cmode;
      recompileLuau();
    }));

    $("#btn-anim-copy-luau").addEventListener("click", () => {
      navigator.clipboard.writeText($("#anim-luau-out").textContent || "");
      toast("Copied animation Luau!");
    });
    $("#btn-anim-save").addEventListener("click", async () => {
      if (!state.clip) return;
      const r = await api("/api/anim/save", { clip: state.clip });
      if (r && r.ok) { toast("Saved clip to Animation library"); refreshSavedClips(); }
    });
    $("#btn-anim-push").addEventListener("click", async () => {
      if (!state.clip) return;
      const r = await api("/api/anim/push_studio", { clip: state.clip, mode: state.compileMode });
      toast(r && r.ok ? "Pushed animation to Roblox Studio!" : (r && r.error) || "Roblox Studio not connected");
    });
    $("#btn-anim-ai-gen").addEventListener("click", async () => {
      const prompt = ($("#anim-ai-prompt").value || "").trim();
      if (!prompt) return toast("Describe an animation first");
      toast("Generating animation clip in-app…");
      const r = await api("/api/ai/generate_animation", { prompt, rig: $("#anim-rig-select").value });
      if (r && r.ok && r.clip) { await loadClip(r.clip); toast(`Generated via ${r.providerUsed || "AI Router"}!`); }
      else toast((r && r.error) || "AI animation generation failed");
    });

    const canvas = $("#anim-canvas");
    canvas.addEventListener("mousedown", (e) => { state.dragging = true; state.lastX = e.clientX; state.lastY = e.clientY; });
    window.addEventListener("mouseup", () => { state.dragging = false; });
    window.addEventListener("mousemove", (e) => {
      if (!state.dragging) return;
      state.yaw += (e.clientX - state.lastX) * 0.01;
      state.pitch = Math.max(-1.2, Math.min(1.4, state.pitch + (e.clientY - state.lastY) * 0.01));
      state.lastX = e.clientX; state.lastY = e.clientY;
      renderFrame();
    });
    canvas.addEventListener("wheel", (e) => { e.preventDefault(); state.dist = Math.max(5, Math.min(28, state.dist + e.deltaY * 0.01)); renderFrame(); }, { passive: false });

    await refreshSavedClips();
    await generateFromPreset("heroic_idle");
    if (!state.raf) state.raf = requestAnimationFrame(tick);
  }

  window.AnimationStudio = { init, loadClip };
})();

