/* ZeroScript Code v3.0 — Strictly In-App Claude Code IDE Controller */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const state = {
    view: "chat",
    mode: "act",
    reasoning: "medium",
    useTools: true,
    useSculta: false,
    useAnim: false,
    busy: false,
    abortFlag: false,
    providers: [],
    activeProviderId: "zs-unlimited",
    activeModel: "auto/best-free",
    sessions: [],
    session: {
      id: `sess_${Date.now()}`,
      title: "New Roblox Session",
      pinned: false,
      mode: "act",
      messages: [],
      todos: [],
      checkpoints: [],
    },
    refImages: [],
    routedSkills: [],
    skills: [],
    skillCat: "All",
    editingSkillId: null,
    icons: [],
    iconLimit: 60,
    modules: [],
    swarmTimer: null,
  };

  const SLASH_COMMANDS = [
    { cmd: "/act", desc: "Switch to ACT mode (autonomous read/edit/verify)" },
    { cmd: "/plan", desc: "Switch to PLAN mode (read-only architecture planner)" },
    { cmd: "/ask", desc: "Switch to ASK mode (direct Q&A, no Studio mutations)" },
    { cmd: "/vibe", desc: "Switch to VIBE mode (Fable 5.2 full-game vertical slice)" },
    { cmd: "/sculta", desc: "Open Sculta 3D CAD tab" },
    { cmd: "/animate", desc: "Open Animation Studio tab" },
    { cmd: "/audit", desc: "Open 60-Gate Luau Static Auditor" },
    { cmd: "/swarm", desc: "Open Multi-Agent Swarm Orchestrator" },
    { cmd: "/doctor", desc: "Open MCP & Health Doctor" },
    { cmd: "/clear", desc: "Start a fresh chat thread" },
  ];

  function toast(msg) {
    const host = $("#toast-host");
    if (!host) return;
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = String(msg || "");
    host.appendChild(el);
    setTimeout(() => el.remove(), 2800);
  }
  window.ZSToast = toast;

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function api(path, body = null) {
    if (window.__TAURI_INTERNALS__ && typeof window.__TAURI_INTERNALS__.invoke === "function") {
      return window.__TAURI_INTERNALS__.invoke("request", { action: "api", params: { path, body: body || {} } });
    }
    const opts = body !== null
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { method: "GET" };
    const r = await fetch(path, opts);
    return r.json();
  }

  // ── Safe Markdown Renderer with Code Actions ────────────────────────
  function renderMarkdown(md) {
    const src = String(md || "");
    const blocks = [];
    const placeholder = src.replace(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g, (_, lang, code) => {
      const idx = blocks.length;
      blocks.push({ lang: (lang || "code").toLowerCase(), code: code.replace(/\n$/, "") });
      return `\u0000CODE_${idx}\u0000`;
    });

    let html = esc(placeholder)
      .replace(/^### (.+)$/gm, "<h3>$1</h3>")
      .replace(/^## (.+)$/gm, "<h2>$1</h2>")
      .replace(/^# (.+)$/gm, "<h1>$1</h1>")
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`\n]+)`/g, "<code>$1</code>")
      .replace(/^- (.+)$/gm, "<li>$1</li>")
      .replace(/(<li>[\s\S]*?<\/li>(\n)?)+/g, (m) => `<ul>${m}</ul>`)
      .replace(/\n{2,}/g, "</p><p>")
      .replace(/\n/g, "<br/>");
    html = `<p>${html}</p>`.replace(/<p><\/p>/g, "");

    html = html.replace(/\u0000CODE_(\d+)\u0000/g, (_, i) => {
      const b = blocks[Number(i)];
      if (!b) return "";
      const isSculta = b.lang === "sculta";
      const isLuau = b.lang === "luau" || b.lang === "lua";
      return `<div class="code-block" data-code-idx="${i}">
        <div class="code-head">
          <span>${esc(b.lang)}</span>
          <div class="code-actions">
            <button type="button" data-cact="copy" data-ci="${i}">Copy</button>
            ${isLuau ? `<button type="button" data-cact="audit" data-ci="${i}">Audit 60-Gate</button>` : ""}
            ${isLuau ? `<button type="button" data-cact="run" data-ci="${i}">Run in Studio</button>` : ""}
            ${isSculta ? `<button type="button" data-cact="sculta" data-ci="${i}">Load in Sculta</button>` : ""}
          </div>
        </div>
        <pre>${esc(b.code)}</pre>
      </div>`;
    });
    return { html, blocks };
  }

  // ── Navigation ──────────────────────────────────────────────────────
  function switchView(view) {
    state.view = view;
    $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));

    if (view === "animation" && window.AnimationStudio) window.AnimationStudio.init();
    if (view === "sculta" && window.ScultaStudio) window.ScultaStudio.init();
    if (view === "workspace") loadProviders();
    if (view === "swarm") refreshSwarm();
    if (view === "skills") loadSkills();
    if (view === "toolkit") { loadIcons(); loadModules(); loadMemory(); renderVfx(); syncBlender(); }
    if (view === "audiolab") loadAudioLab();
    if (view === "connections") loadConnections();
  }

  // ── Status Polling ──────────────────────────────────────────────────
  async function refreshStatus() {
    try {
      const d = await api("/api/status");
      const bridgeOk = d && d.bridge && d.bridge.online !== false;
      const studioObj = (d && d.studio) || {};
      const placeReady = !!studioObj.place;
      const dotCls = placeReady ? "on" : bridgeOk ? "warn" : "off";
      $("#header-dot").className = `dot ${dotCls}`;
      $("#header-pill-txt").textContent = placeReady
        ? `Studio Ready${studioObj.placeName ? " · " + studioObj.placeName : ""}`
        : bridgeOk ? "In-App Ready · Open Studio" : "Offline";
      $("#sb-dot").className = `dot ${dotCls}`;
      $("#sb-bridge").textContent = bridgeOk ? `Bridge online (${(d.tools || []).length} tools)` : "Bridge offline";
      $("#sb-studio").textContent = placeReady ? (studioObj.placeName || "Studio Connected") : "Studio waiting";
      const enabledSk = (d.skills || []).filter((s) => s.enabled !== false).length;
      $("#nav-skills-badge").textContent = String(enabledSk);
      $("#nav-activity-badge").textContent = String((d.activityStats && d.activityStats.total) || 0);
      $("#sb-counts").textContent = `${enabledSk} skills · Sculta 3.0 · Animation Studio`;
    } catch {
      $("#header-dot").className = "dot off";
      $("#header-pill-txt").textContent = "Server Offline";
    }
  }

  // ── Persistent Sessions ─────────────────────────────────────────────
  async function loadSessions() {
    const r = await api("/api/chat/sessions").catch(() => ({ sessions: [] }));
    state.sessions = r.sessions || [];
    renderSessionsList();
  }

  function renderSessionsList() {
    const q = ($("#session-search").value || "").trim().toLowerCase();
    const list = state.sessions.filter((s) => !q || (s.title || "").toLowerCase().includes(q));
    const host = $("#sessions-list");
    host.innerHTML = list.map((s) => `
      <div class="sess-item ${s.id === state.session.id ? "active" : ""}" data-sid="${esc(s.id)}">
        <span class="sess-title">${s.pinned ? "📌 " : ""}${esc(s.title)}</span>
        <span class="sess-del" data-sdel="${esc(s.id)}" title="Delete">×</span>
      </div>`).join("") || `<div class="muted-sm" style="padding:4px 6px;">No saved threads</div>`;
    $$(".sess-item", host).forEach((el) => el.addEventListener("click", async (e) => {
      if (e.target.dataset.sdel) {
        e.stopPropagation();
        await api("/api/chat/sessions", { action: "delete", id: e.target.dataset.sdel });
        loadSessions();
        return;
      }
      const r = await api("/api/chat/sessions", { action: "get", id: el.dataset.sid });
      if (r && r.ok && r.session) {
        state.session = r.session;
        $("#chat-session-title").value = state.session.title || "Session";
        setMode(state.session.mode || "act");
        renderChatStream();
        renderInspector();
        renderSessionsList();
      }
    }));
  }

  async function saveCurrentSession() {
    state.session.title = ($("#chat-session-title").value || "New Roblox Session").trim();
    state.session.mode = state.mode;
    state.session.providerId = state.activeProviderId;
    state.session.model = state.activeModel;
    await api("/api/chat/sessions", { action: "save", session: state.session }).catch(() => {});
    loadSessions();
  }

  function newSession() {
    state.session = {
      id: `sess_${Date.now()}`,
      title: "New Roblox Session",
      pinned: false,
      mode: state.mode,
      messages: [],
      todos: [],
      checkpoints: [],
    };
    state.routedSkills = [];
    $("#chat-session-title").value = state.session.title;
    renderChatStream();
    renderInspector();
    renderSessionsList();
  }

  // ── Providers (Strictly In-App 20-Provider Hub) ─────────────────────
  async function loadProviders() {
    const r = await api("/api/chat/providers").catch(() => null);
    if (!r || !r.ok) return;
    state.providers = r.providers || [];
    if (!state.providers.some((p) => p.id === state.activeProviderId)) {
      state.activeProviderId = r.activeProfileId || "zs-unlimited";
    }
    syncProviderDropdowns();
    renderProviderHub();
  }

  function syncProviderDropdowns() {
    const opts = state.providers.map((p) =>
      `<option value="${esc(p.id)}" ${p.id === state.activeProviderId ? "selected" : ""}>${esc(p.name)} (${esc(p.tier)})</option>`
    ).join("");
    $("#chat-provider-select").innerHTML = opts;
    if ($("#sw-provider")) $("#sw-provider").innerHTML = opts;
    syncModelDropdown();
  }

  function syncModelDropdown() {
    const p = state.providers.find((x) => x.id === state.activeProviderId) || state.providers[0];
    if (!p) return;
    const models = p.models && p.models.length ? p.models : [p.defaultModel || "auto/best-free"];
    $("#chat-model-select").innerHTML = models.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
    if (models.includes(state.activeModel)) $("#chat-model-select").value = state.activeModel;
    else state.activeModel = models[0];
    $("#chat-active-provider-meta").textContent = `${p.badge} ${p.name} · ${state.activeModel}`;
  }

  function renderProviderHub() {
    const grid = $("#provider-grid");
    if (!grid) return;
    grid.innerHTML = state.providers.map((p) => {
      const sel = p.id === state.activeProviderId;
      const statusTxt = p.local
        ? (p.online ? `<span class="ok-txt">LOCAL ONLINE</span>` : `<span class="warn-txt">LOCAL OFFLINE</span>`)
        : (p.hasKey ? `<span class="ok-txt">READY</span>` : `<span class="warn-txt">KEY NEEDED</span>`);
      return `<div class="prov-card ${sel ? "selected" : ""}">
        <div class="prov-top">
          <span class="prov-badge" style="background:${esc(p.color || "#38bdf8")}">${esc(p.badge || "AI")}</span>
          <div style="flex:1;min-width:0;">
            <div style="font-weight:700;">${esc(p.name)}</div>
            <div class="prov-tier">${esc(p.tier)}</div>
          </div>
          ${statusTxt}
        </div>
        <div class="prov-desc">${esc(p.desc || "")}</div>
        ${p.requiresKey ? `<div class="row-gap">
          <input class="input-sm" type="password" data-key-in="${esc(p.id)}" placeholder="${p.maskedKey || "Paste API key…"}" style="flex:1;" />
          <button class="btn small" data-save-key="${esc(p.id)}" type="button">Save</button>
        </div>` : ""}
        <div class="row-gap">
          <button class="btn small ${sel ? "primary" : ""}" data-use-prov="${esc(p.id)}" type="button">${sel ? "Active" : "Use In-App"}</button>
          <button class="btn small" data-ping-prov="${esc(p.id)}" type="button">Ping</button>
          <button class="btn small" data-fetch-prov="${esc(p.id)}" type="button">Models</button>
          ${p.custom ? `<button class="btn small danger" data-del-prov="${esc(p.id)}" type="button">Del</button>` : ""}
        </div>
      </div>`;
    }).join("");

    $$("[data-use-prov]", grid).forEach((b) => b.addEventListener("click", async () => {
      state.activeProviderId = b.dataset.useProv;
      const p = state.providers.find((x) => x.id === state.activeProviderId);
      state.activeModel = (p && p.defaultModel) || "auto/best-free";
      await api("/api/chat/providers", { action: "select", profileId: state.activeProviderId, model: state.activeModel });
      syncProviderDropdowns();
      renderProviderHub();
      toast(`Active AI: ${p ? p.name : state.activeProviderId} (100% in-app)`);
    }));
    $$("[data-save-key]", grid).forEach((b) => b.addEventListener("click", async () => {
      const pid = b.dataset.saveKey;
      const inp = $(`[data-key-in="${pid}"]`);
      await api("/api/chat/providers", { action: "save_key", providerId: pid, apiKey: inp ? inp.value.trim() : "" });
      toast("API key saved locally");
      loadProviders();
    }));
    $$("[data-ping-prov]", grid).forEach((b) => b.addEventListener("click", async () => {
      const r = await api("/api/chat/providers", { action: "ping", providerId: b.dataset.pingProv });
      toast(`${b.dataset.pingProv}: ${r.ok ? "OK" : "FAIL"} (${r.latencyMs || 0}ms · ${r.detail || ""})`);
    }));
    $$("[data-fetch-prov]", grid).forEach((b) => b.addEventListener("click", async () => {
      const r = await api("/api/chat/models", { providerId: b.dataset.fetchProv });
      toast(r.ok ? `Discovered ${(r.models || []).length} live models!` : (r.error || "Could not fetch models"));
    }));
    $$("[data-del-prov]", grid).forEach((b) => b.addEventListener("click", async () => {
      await api("/api/chat/providers", { action: "delete", id: b.dataset.delProv });
      loadProviders();
    }));
  }

  // ── Claude Code Chat Stream & Turn Loop ─────────────────────────────
  function setMode(mode) {
    state.mode = mode;
    $$("[data-mode]", $("#chat-mode-group")).forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  }

  function renderInspector() {
    const todos = state.session.todos || [];
    $("#todo-count").textContent = String(todos.length);
    $("#inspector-todos").innerHTML = todos.length
      ? todos.map((t) => {
          const ic = t.status === "done" ? "✓" : t.status === "in_progress" ? "◐" : "○";
          return `<div class="todo-row ${t.status === "done" ? "done" : ""}"><span>${ic}</span><span>${esc(t.title)}</span></div>`;
        }).join("")
      : `<div class="muted-sm">No active tasks yet.</div>`;

    const sk = state.routedSkills || [];
    $("#routed-skills-count").textContent = String(sk.length);
    $("#inspector-skills").innerHTML = sk.length
      ? sk.map((s) => `<div class="todo-row"><span class="skill-tag">${esc(s.category)}</span><span>${esc(s.name)}</span></div>`).join("")
      : `<div class="muted-sm">Opus 5.6 + Fable 5.2 playbooks auto-route on every turn.</div>`;

    const cps = state.session.checkpoints || [];
    $("#inspector-checkpoints").innerHTML = cps.length
      ? cps.map((c) => `<div class="cp-row"><span>${esc(c.label)}</span><button class="btn small" data-rb="${esc(c.id)}" type="button">Restore</button></div>`).join("")
      : `<div class="muted-sm">No checkpoints saved yet.</div>`;
    $$("[data-rb]", $("#inspector-checkpoints")).forEach((b) => b.addEventListener("click", async () => {
      const r = await api("/api/chat/rollback", { id: b.dataset.rb });
      if (r && r.ok && r.checkpoint) {
        navigator.clipboard.writeText(r.checkpoint.code || "");
        toast(`Restored snapshot "${r.checkpoint.label}" to clipboard!`);
      }
    }));
  }

  function renderChatStream() {
    const stream = $("#chat-stream");
    const msgs = state.session.messages || [];
    if (!msgs.length) {
      stream.innerHTML = `<div style="max-width:680px;margin:48px auto;text-align:center;display:flex;flex-direction:column;gap:12px;">
        <div class="eyebrow">STRICTLY IN-APP · OPUS 5.6 &amp; FABLE 5.2 TRAINED</div>
        <h1 style="font-size:26px;">ZeroScript Code</h1>
        <p class="sub">Claude Code-style autonomous Roblox Studio IDE with unlimited failover AI, live Sculta 3D CAD, Animation Studio, offline SFX Synth &amp; 60-Gate Luau Auditor.</p>
        <div class="row-gap" style="justify-content:center;margin-top:8px;">
          <button class="btn small" data-starter="Build a complete 3-hit sword combat system with hitstop, server validation, and run audit_luau.">⚔️ Sword Combat Slice</button>
          <button class="btn small" data-starter="Use Sculta-Pipe to design a sci-fi laser turret under 4000 tris and export GLB/SVG.">◩ Sculta Turret</button>
          <button class="btn small" data-starter="Generate a katana quickdraw R15 animation and compile a zero-ID Motor6D Luau module.">◈ Katana Animation</button>
        </div>
      </div>`;
      $$("[data-starter]", stream).forEach((b) => b.addEventListener("click", () => {
        $("#chat-input").value = b.dataset.starter;
        sendTurn();
      }));
      return;
    }

    const codeCache = [];
    stream.innerHTML = msgs.map((m) => {
      if (m.role === "user") {
        return `<div class="msg user"><div class="msg-bubble">${esc(m.content)}</div></div>`;
      }
      const { html, blocks } = renderMarkdown(m.content || (m.pending ? "Thinking…" : ""));
      const baseIdx = codeCache.length;
      blocks.forEach((b) => codeCache.push(b));
      const fixedHtml = html.replace(/data-ci="(\d+)"/g, (_, i) => `data-ci="${baseIdx + Number(i)}"`);

      const thinkHtml = m.thinking
        ? `<details class="think-box"><summary>✦ Opus 5.6 Adaptive Thinking</summary><pre>${esc(m.thinking)}</pre></details>`
        : "";
      const toolsHtml = (m.tools || []).map((t) =>
        `<details class="tool-card"><summary><span class="${t.ok ? "tool-ok" : "tool-err"}">${t.ok ? "✓" : "✕"}</span><strong>${esc(t.name)}</strong><span class="muted-sm">${t.ms ? t.ms + "ms" : ""}</span></summary><pre>${esc(t.preview || "")}</pre></details>`
      ).join("");
      const skillChips = (m.routedSkills || []).slice(0, 4).map((s) => `<span class="skill-tag">${esc(s.name)}</span>`).join("");
      const meta = m.providerName ? `${esc(m.providerName)} · ${esc(m.modelUsed || "")} · ${m.latencyMs || 0}ms` : "";
      return `<div class="msg assistant">
        <div class="msg-head"><span class="ai-dot">Z</span><span>${meta}</span>${skillChips}</div>
        ${thinkHtml}
        ${toolsHtml}
        <div class="msg-body">${fixedHtml}</div>
      </div>`;
    }).join("");

    $$("[data-cact]", stream).forEach((btn) => btn.addEventListener("click", async () => {
      const blk = codeCache[Number(btn.dataset.ci)];
      if (!blk) return;
      const act = btn.dataset.cact;
      if (act === "copy") { navigator.clipboard.writeText(blk.code); toast("Copied code"); }
      if (act === "sculta") { switchView("sculta"); window.ScultaStudio.loadCode(blk.code, "ai_sculta_model"); }
      if (act === "audit") {
        switchView("toolkit");
        $('[data-tktab="auditor"]').click();
        $("#audit-code").value = blk.code;
        $("#btn-run-audit").click();
      }
      if (act === "run") {
        const r = await api("/api/chat/tool", { name: "execute_luau", arguments: { code: blk.code, datamodel_type: "Edit" } });
        toast(r.ok ? "Executed in Roblox Studio!" : (r.error || "Studio offline"));
      }
    }));
    stream.scrollTop = stream.scrollHeight;
  }

  async function sendTurn() {
    if (state.busy) return;
    const ta = $("#chat-input");
    const text = (ta.value || "").trim();
    if (!text && !state.refImages.length) return;

    // Handle slash commands directly
    if (text === "/act") { setMode("act"); ta.value = ""; toast("Mode: ACT"); return; }
    if (text === "/plan") { setMode("plan"); ta.value = ""; toast("Mode: PLAN"); return; }
    if (text === "/ask") { setMode("ask"); ta.value = ""; toast("Mode: ASK"); return; }
    if (text === "/vibe") { setMode("vibe"); ta.value = ""; toast("Mode: VIBE (Fable 5.2)"); return; }
    if (text === "/sculta") { ta.value = ""; switchView("sculta"); return; }
    if (text === "/animate") { ta.value = ""; switchView("animation"); return; }
    if (text === "/audit") { ta.value = ""; switchView("toolkit"); $('[data-tktab="auditor"]').click(); return; }
    if (text === "/swarm") { ta.value = ""; switchView("swarm"); return; }
    if (text === "/doctor") { ta.value = ""; switchView("connections"); return; }
    if (text === "/clear") { ta.value = ""; newSession(); return; }

    ta.value = "";
    $("#slash-menu").classList.add("hidden");
    const imgs = [...state.refImages];
    state.refImages = [];
    renderRefStrip();

    if (state.session.messages.length === 0 && text) {
      state.session.title = text.slice(0, 42);
      $("#chat-session-title").value = state.session.title;
    }

    state.session.messages.push({ role: "user", content: text || "Inspect attached image.", images: imgs });
    const aiMsg = { role: "assistant", content: "", thinking: "", tools: [], pending: true };
    state.session.messages.push(aiMsg);
    renderChatStream();

    state.busy = true;
    state.abortFlag = false;
    $("#btn-chat-stop").classList.remove("hidden");

    const history = state.session.messages.filter((m) => !m.pending).map((m) => {
      const o = { role: m.role, content: m.content };
      if (m.images && m.images.length) o.images = m.images;
      return o;
    });

    try {
      for (let step = 0; step < 8; step++) {
        if (state.abortFlag) { aiMsg.content += "\n\n*[Stopped by user]*"; break; }
        const r = await api("/api/chat/turn", {
          profileId: state.activeProviderId,
          model: state.activeModel,
          mode: state.mode,
          reasoningLevel: state.reasoning,
          useTools: state.useTools && state.mode !== "ask",
          useSculta: state.useSculta,
          useAnim: state.useAnim,
          todos: state.session.todos,
          messages: history,
        });
        if (!r || !r.ok) {
          aiMsg.content = (r && r.error) || "All AI providers failed. Check Unlimited AI Hub.";
          if (r && r.routedSkills) { state.routedSkills = r.routedSkills; aiMsg.routedSkills = r.routedSkills; }
          break;
        }
        aiMsg.providerName = r.providerName;
        aiMsg.modelUsed = r.modelUsed;
        aiMsg.latencyMs = r.latencyMs;
        aiMsg.routedSkills = r.routedSkills || [];
        state.routedSkills = aiMsg.routedSkills;
        if (r.thinking) aiMsg.thinking = (aiMsg.thinking ? aiMsg.thinking + "\n---\n" : "") + r.thinking;
        if (r.content) aiMsg.content = r.content;
        renderInspector();

        const calls = Array.isArray(r.toolCalls) ? r.toolCalls : [];
        if (!calls.length || !state.useTools || state.mode === "ask") break;

        history.push({ role: "assistant", content: r.content || "", toolCalls: calls });
        for (const tc of calls) {
          const t0 = performance.now();
          const tr = await api("/api/chat/tool", { name: tc.name, arguments: tc.arguments || {} });
          const ms = Math.round(performance.now() - t0);
          aiMsg.tools.push({ name: tc.name, ok: !!tr.ok, ms, preview: (tr.text || tr.error || "").slice(0, 800) });
          if (tc.name === "todo_write" && Array.isArray(tr.todos)) state.session.todos = tr.todos;
          if (tc.name === "checkpoint_create" && tr.checkpoint) state.session.checkpoints.unshift(tr.checkpoint);
          renderChatStream();
          renderInspector();
          history.push({
            role: "tool",
            toolCallId: tc.id || `call_${step}`,
            name: tc.name,
            fromFallback: !!tc.fromFallback,
            content: `${tr.ok ? "OK" : "ERROR"}: ${tr.text || tr.error || ""}`,
          });
        }
      }
    } catch (err) {
      aiMsg.content = `Error: ${err}`;
    } finally {
      aiMsg.pending = false;
      state.busy = false;
      $("#btn-chat-stop").classList.add("hidden");
      renderChatStream();
      renderInspector();
      saveCurrentSession();
    }
  }

  function renderRefStrip() {
    const strip = $("#chat-ref-strip");
    if (!state.refImages.length) { strip.classList.add("hidden"); strip.innerHTML = ""; return; }
    strip.classList.remove("hidden");
    strip.innerHTML = state.refImages.map((u, i) =>
      `<div class="ref-thumb"><img src="${u}" alt="" /><button type="button" data-rm="${i}">×</button></div>`
    ).join("");
    $$("[data-rm]", strip).forEach((b) => b.addEventListener("click", () => {
      state.refImages.splice(Number(b.dataset.rm), 1); renderRefStrip();
    }));
  }

  // ── Swarm ───────────────────────────────────────────────────────────
  async function refreshSwarm() {
    const r = await api("/api/swarm/status").catch(() => null);
    if (!r || !r.ok) return;
    $("#nav-swarm-badge").textContent = String(r.runningCount || 0);
    $("#sw-running-cnt").textContent = `${r.runningCount || 0} running`;
    const agents = r.agents || [];
    $("#swarm-agents-list").innerHTML = agents.length
      ? agents.map((a) => `<div class="list-row">
          <div style="flex:1;min-width:0;">
            <strong>${esc(a.name)}</strong> <span class="badge-mini">${esc(a.role)}</span>
            <div class="muted-sm">${esc(a.lastOutput || "")}</div>
          </div>
          <span class="${a.status === "running" ? "warn-txt" : a.status === "done" ? "ok-txt" : "err-txt-sm"}">${esc(a.status.toUpperCase())}</span>
          ${a.status === "running" ? `<button class="btn small danger" data-swstop="${esc(a.id)}" type="button">Stop</button>` : ""}
        </div>`).join("")
      : `<div class="muted-sm">No swarm workers yet. Spawn one or launch the 4-Agent Team!</div>`;
    $$("[data-swstop]").forEach((b) => b.addEventListener("click", async () => {
      await api("/api/swarm/stop", { id: b.dataset.swstop }); refreshSwarm();
    }));
    const board = r.board || [];
    $("#swarm-board-list").innerHTML = board.length
      ? board.map((m) => `<div class="list-row"><div><strong>[${esc(m.ts)}] ${esc(m.agentName)}</strong> — ${esc(m.text)}</div><span class="badge-mini">${esc(m.kind)}</span></div>`).join("")
      : `<div class="muted-sm">Shared Swarm Board events will stream here live.</div>`;
  }

  // ── Skills ──────────────────────────────────────────────────────────
  async function loadSkills() {
    const r = await api("/api/skills").catch(() => ({ skills: [] }));
    state.skills = r.skills || [];
    const cats = ["All", ...Array.from(new Set(state.skills.map((s) => s.category || "Custom"))).sort()];
    $("#skill-cats").innerHTML = cats.slice(0, 10).map((c) =>
      `<button class="chip-toggle ${state.skillCat === c ? "active" : ""}" data-sc="${esc(c)}" type="button">${esc(c)}</button>`
    ).join("");
    $$("[data-sc]", $("#skill-cats")).forEach((b) => b.addEventListener("click", () => { state.skillCat = b.dataset.sc; loadSkills(); }));
    renderSkills();
  }

  function renderSkills() {
    const q = ($("#skill-search").value || "").trim().toLowerCase();
    const list = state.skills.filter((s) => (state.skillCat === "All" || s.category === state.skillCat) && (!q || `${s.name} ${s.id} ${s.category} ${s.tagline}`.toLowerCase().includes(q)));
    $("#skills-grid").innerHTML = list.map((s) => `<div class="skill-card">
      <div class="skill-top">
        <div><div style="font-weight:700;">${esc(s.name)}</div><span class="skill-cat">${esc(s.category)}</span></div>
        <input type="checkbox" data-sktog="${esc(s.id)}" ${s.enabled !== false ? "checked" : ""} />
      </div>
      <div class="muted-sm" style="flex:1;">${esc((s.tagline || "").slice(0, 110))}</div>
      <div class="row-end"><button class="btn small" data-skedit="${esc(s.id)}" type="button">Edit</button></div>
    </div>`).join("");
    $$("[data-sktog]").forEach((cb) => cb.addEventListener("change", () => api("/api/skills/toggle", { id: cb.dataset.sktog, enabled: cb.checked }).then(refreshStatus)));
    $$("[data-skedit]").forEach((b) => b.addEventListener("click", () => {
      const sk = state.skills.find((x) => x.id === b.dataset.skedit);
      if (sk) openSkillModal(sk);
    }));
  }

  function openSkillModal(sk) {
    state.editingSkillId = sk ? sk.id : null;
    $("#sk-modal-title").textContent = sk ? `Edit: ${sk.name}` : "New Custom Skill";
    $("#sk-name").value = sk ? sk.name : "";
    $("#sk-cat").value = sk ? sk.category : "Custom";
    $("#sk-content").value = sk ? sk.content : "# New Playbook\n\n- Rules here\n";
    $("#btn-sk-del").classList.toggle("hidden", !sk || sk.builtin);
    $("#skill-modal").classList.remove("hidden");
  }

  // ── Toolkit (Auditor, Icons, Modules, VFX, Blender, Memory) ─────────
  async function loadIcons() {
    if (!state.icons.length) {
      const r = await api("/api/icons").catch(() => ({ icons: [] }));
      state.icons = r.icons || [];
    }
    const q = ($("#icon-search").value || "").trim().toLowerCase();
    const list = state.icons.filter((ic) => !q || `${ic.name} ${ic.category} ${ic.packLabel}`.toLowerCase().includes(q));
    const slice = list.slice(0, state.iconLimit);
    $("#icons-grid").innerHTML = slice.map((ic) => `<div class="icon-tile" title="${esc(ic.name)}"><img src="/ui_icons/${esc(ic.file)}" loading="lazy" alt="" /><span>${esc(ic.name)}</span></div>`).join("");
    $("#icons-count-lbl").textContent = `Showing ${slice.length} of ${list.length} icons`;
  }

  async function loadModules() {
    if (!state.modules.length) {
      const r = await api("/api/toolkit/modules").catch(() => ({ modules: [] }));
      state.modules = r.modules || [];
    }
    $("#modules-list").innerHTML = state.modules.map((m) => `<button class="preset-btn" data-mod="${esc(m.name)}" type="button">${esc(m.name)}<small>${esc(m.category || "")}</small></button>`).join("");
    $$("[data-mod]").forEach((b) => b.addEventListener("click", () => {
      const m = state.modules.find((x) => x.name === b.dataset.mod);
      if (m) { $("#mod-title").textContent = m.name; $("#mod-code").textContent = m.code || ""; }
    }));
  }

  function renderVfx() {
    const p = $("#vfx-preset").value;
    const hex = $("#vfx-color").value.replace("#", "");
    const r = parseInt(hex.slice(0, 2), 16) || 56, g = parseInt(hex.slice(2, 4), 16) || 189, b = parseInt(hex.slice(4, 6), 16) || 248;
    const sc = Number($("#vfx-scale").value || 1.5), lf = Number($("#vfx-life").value || 1.8);
    $("#vfx-code").textContent = `-- ZeroScript VFX: ${p}\nlocal Debris = game:GetService("Debris")\nlocal part = Instance.new("Part")\npart.Name = "VFX_${p}"\npart.Anchored = true\npart.CanCollide = false\npart.Transparency = 1\npart.Position = Vector3.new(0, 5, 0)\npart.Parent = workspace\nlocal em = Instance.new("ParticleEmitter")\nem.Color = ColorSequence.new(Color3.fromRGB(${r},${g},${b}), Color3.new(1,1,1))\nem.LightEmission = 1\nem.Size = NumberSequence.new(${sc}, 0)\nem.Lifetime = NumberRange.new(${(lf * 0.4).toFixed(2)}, ${lf.toFixed(2)})\nem.Speed = NumberRange.new(8, 18)\nem.Rate = 0\nem.Parent = part\nem:Emit(40)\nDebris:AddItem(part, ${(lf + 0.5).toFixed(2)})`;
  }

  async function syncBlender() {
    const r = await api("/api/blender/status").catch(() => null);
    if (!r) return;
    $("#blender-badge").textContent = r.installed ? "BLENDER READY" : "OBJ FALLBACK";
    $("#blender-detail").textContent = r.installed ? `${r.version} · ${r.path}` : "Blender not installed — pure-Python watertight .obj fallback active.";
  }

  async function loadMemory() {
    const r = await api("/api/toolkit/memory").catch(() => ({ records: [] }));
    const rows = r.records || [];
    $("#mem-list").innerHTML = rows.map((m) => `<div class="list-row"><div><strong>${esc(m.key)}</strong><div class="muted-sm">${esc(m.value)}</div></div><button class="btn small danger" data-mdel="${esc(m.id || m.key)}" type="button">Del</button></div>`).join("") || `<div class="muted-sm">No memory facts saved yet.</div>`;
    $$("[data-mdel]").forEach((b) => b.addEventListener("click", async () => { await api("/api/toolkit/memory/delete", { id: b.dataset.mdel }); loadMemory(); }));
  }

  // ── AudioLab + Offline Synth ────────────────────────────────────────
  async function loadAudioLab() {
    const [pr, cfg] = await Promise.all([api("/api/audiolab/synth/presets").catch(() => ({ presets: [] })), api("/api/audiolab/config", {}).catch(() => ({}))]);
    $("#synth-preset").innerHTML = (pr.presets || []).map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${esc(p.category)})</option>`).join("");
    $("#el-status").textContent = cfg.hasKey ? `ElevenLabs key saved (${cfg.maskedKey})` : "Optional — offline Synth works free with no key!";
    const hist = cfg.history || [];
    $("#audio-list").innerHTML = hist.map((it) => `<div class="list-row">
      <div><strong>${esc(it.title || it.id)}</strong><div class="muted-sm">${esc(it.prompt || "")}</div></div>
      <div class="row-gap">
        <button class="btn small" data-aimp="${esc(it.id)}" type="button">Studio</button>
        <button class="btn small danger" data-adel="${esc(it.id)}" type="button">Del</button>
      </div>
    </div>`).join("") || `<div class="muted-sm">No audio clips yet. Try the free offline SFX Synthesizer!</div>`;
    $$("[data-aimp]").forEach((b) => b.addEventListener("click", async () => { const r = await api("/api/audiolab/import_studio", { id: b.dataset.aimp }); toast(r.ok ? "Imported to SoundService!" : r.error); }));
    $$("[data-adel]").forEach((b) => b.addEventListener("click", async () => { await api("/api/audiolab/delete", { id: b.dataset.adel }); loadAudioLab(); }));
  }

  // ── Connections & Doctor ────────────────────────────────────────────
  async function loadConnections() {
    const [st, dg, act, lg] = await Promise.all([api("/api/status").catch(() => ({})), api("/api/diagnostics").catch(() => ({})), api("/api/activity").catch(() => ({})), api("/api/logs").catch(() => ({}))]);
    $("#doctor-list").innerHTML = (dg.checks || []).map((c) => `<div class="list-row"><div><strong>${esc(c.title)}</strong><div class="muted-sm">${esc(c.detail)}</div></div><span class="${c.status === "ok" ? "ok-txt" : c.status === "fail" ? "err-txt-sm" : "warn-txt"}">${esc((c.status || "ok").toUpperCase())}</span></div>`).join("");
    $("#server-list").innerHTML = (st.servers || []).map((s) => `<div class="list-row"><div><strong>${esc(s.id)}</strong> (${s.tools || 0} tools)<div class="muted-sm">${esc(s.command || "")}</div></div><span class="${s.alive ? "ok-txt" : "err-txt-sm"}">${s.alive ? "ONLINE" : "DOWN"}</span></div>`).join("");
    $("#activity-list").innerHTML = (act.items || []).slice(0, 20).map((a) => `<div class="list-row"><div><strong>${esc(a.tool)}</strong> <span class="badge-mini">${esc(a.server)}</span></div><span class="${a.ok ? "ok-txt" : "err-txt-sm"}">${a.ok ? "OK" : "ERR"} ${a.ms || 0}ms</span></div>`).join("") || `<div class="muted-sm">No tool calls recorded yet.</div>`;
    $("#logs-out").textContent = (lg.logs || []).map((l) => typeof l === "string" ? l : `[${l.ts || ""}] ${l.msg || ""}`).join("\n") || "No logs yet.";
  }

  // ── Command Palette ─────────────────────────────────────────────────
  function openPalette() {
    $("#palette-modal").classList.remove("hidden");
    $("#palette-input").value = "";
    renderPalette("");
    $("#palette-input").focus();
  }
  function renderPalette(q) {
    const low = q.trim().toLowerCase();
    const actions = [
      { t: "Claude Code Workbench", s: "View · Ctrl+1", run: () => switchView("chat") },
      { t: "Animation Studio", s: "3D Rig & Timeline · Ctrl+2", run: () => switchView("animation") },
      { t: "Sculta 3D CAD", s: "Pipe 3.0 Modeler · Ctrl+3", run: () => switchView("sculta") },
      { t: "Unlimited AI Hub", s: "20 In-App Providers · Ctrl+4", run: () => switchView("workspace") },
      { t: "Agent Swarm", s: "Multi-Agent Workers", run: () => switchView("swarm") },
      { t: "Opus 5.6 / Fable 5.2 Skills", s: "165+ Playbooks & Router", run: () => switchView("skills") },
      { t: "60-Gate Luau Auditor", s: "Studio Toolkit", run: () => { switchView("toolkit"); $('[data-tktab="auditor"]').click(); } },
      { t: "AudioLab + Free SFX Synth", s: "Offline WAV Generator", run: () => switchView("audiolab") },
      { t: "MCP & Health Doctor", s: "Diagnostics", run: () => switchView("connections") },
      { t: "Restart Roblox MCP", s: "Action", run: async () => { await api("/api/restart_mcp", {}); toast("Restarted MCP"); refreshStatus(); } },
    ].filter((a) => !low || `${a.t} ${a.s}`.toLowerCase().includes(low));
    $("#palette-results").innerHTML = actions.map((a, i) => `<button class="pal-item" data-pi="${i}" type="button"><span>${esc(a.t)}</span><span class="muted-sm">${esc(a.s)}</span></button>`).join("");
    $$("[data-pi]").forEach((b) => b.addEventListener("click", () => { $("#palette-modal").classList.add("hidden"); actions[Number(b.dataset.pi)].run(); }));
  }

  // ── Wire Events ─────────────────────────────────────────────────────
  function bindEvents() {
    $$(".nav-btn").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.view)));
    $("#theme-select").addEventListener("change", (e) => {
      document.documentElement.dataset.theme = e.target.value;
      localStorage.setItem("zs_theme", e.target.value);
    });
    $("#header-pill").addEventListener("click", () => { refreshStatus(); toast("Refreshed status"); });
    $("#btn-shutdown").addEventListener("click", async () => { await api("/api/quit", {}).catch(() => {}); toast("Shutting down ZeroScript…"); });
    $("#btn-open-palette").addEventListener("click", openPalette);
    $("#palette-input").addEventListener("input", (e) => renderPalette(e.target.value));
    $("#palette-modal").addEventListener("click", (e) => { if (e.target === $("#palette-modal")) $("#palette-modal").classList.add("hidden"); });

    // Sessions & chat toolbar
    $("#btn-new-session").addEventListener("click", newSession);
    $("#session-search").addEventListener("input", renderSessionsList);
    $("#chat-session-title").addEventListener("blur", saveCurrentSession);
    $$("[data-mode]", $("#chat-mode-group")).forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
    $("#chat-provider-select").addEventListener("change", (e) => {
      state.activeProviderId = e.target.value;
      const p = state.providers.find((x) => x.id === state.activeProviderId);
      state.activeModel = (p && p.defaultModel) || "auto/best-free";
      syncModelDropdown();
    });
    $("#chat-model-select").addEventListener("change", (e) => { state.activeModel = e.target.value; syncModelDropdown(); });
    $("#chat-reasoning-select").addEventListener("change", (e) => { state.reasoning = e.target.value; });
    $("#btn-toggle-inspector").addEventListener("click", () => $("#chat-inspector").classList.toggle("hidden"));
    $("#btn-flag-sculta").addEventListener("click", () => { state.useSculta = !state.useSculta; $("#btn-flag-sculta").classList.toggle("active", state.useSculta); });
    $("#btn-flag-anim").addEventListener("click", () => { state.useAnim = !state.useAnim; $("#btn-flag-anim").classList.toggle("active", state.useAnim); });
    $("#btn-flag-tools").addEventListener("click", () => { state.useTools = !state.useTools; $("#btn-flag-tools").classList.toggle("active", state.useTools); });
    $("#btn-chat-send").addEventListener("click", sendTurn);
    $("#btn-chat-stop").addEventListener("click", () => { state.abortFlag = true; });
    $("#chat-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendTurn(); }
    });
    $("#chat-input").addEventListener("input", (e) => {
      const val = e.target.value;
      const menu = $("#slash-menu");
      if (val.startsWith("/") && !val.includes(" ")) {
        const matches = SLASH_COMMANDS.filter((c) => c.cmd.startsWith(val.toLowerCase()));
        menu.innerHTML = matches.map((m) => `<div class="slash-item" data-scmd="${m.cmd}"><strong>${m.cmd}</strong><span class="muted-sm">${m.desc}</span></div>`).join("");
        menu.classList.toggle("hidden", !matches.length);
        $$("[data-scmd]", menu).forEach((el) => el.addEventListener("click", () => { $("#chat-input").value = el.dataset.scmd; menu.classList.add("hidden"); sendTurn(); }));
      } else {
        menu.classList.add("hidden");
      }
    });
    $("#btn-chat-attach").addEventListener("click", () => $("#chat-file-input").click());
    $("#chat-file-input").addEventListener("change", (e) => {
      Array.from(e.target.files || []).forEach((f) => {
        const rd = new FileReader();
        rd.onload = () => { state.refImages.push(String(rd.result)); renderRefStrip(); };
        rd.readAsDataURL(f);
      });
    });

    // Inspector probes
    $("#btn-probe-tree").addEventListener("click", async () => { const r = await api("/api/chat/tool", { name: "search_game_tree", arguments: {} }); toast(r.ok ? "Game tree probed!" : r.error); });
    $("#btn-probe-console").addEventListener("click", async () => { const r = await api("/api/chat/tool", { name: "get_console_output", arguments: {} }); toast(r.ok ? "Console output captured!" : r.error); });
    $("#btn-probe-restart").addEventListener("click", async () => { await api("/api/restart_mcp", {}); toast("Restarted MCP"); refreshStatus(); });

    // Custom Provider Modal Card
    $("#btn-refresh-providers").addEventListener("click", loadProviders);
    $("#btn-add-custom-provider").addEventListener("click", () => $("#custom-provider-card").classList.remove("hidden"));
    $("#btn-close-custom-prov").addEventListener("click", () => $("#custom-provider-card").classList.add("hidden"));
    $("#btn-save-custom-prov").addEventListener("click", async () => {
      const models = $("#cp-models").value.split(",").map((s) => s.trim()).filter(Boolean);
      const r = await api("/api/chat/providers", {
        action: "save",
        profile: { name: $("#cp-name").value.trim(), kind: $("#cp-kind").value, baseUrl: $("#cp-url").value.trim(), apiKey: $("#cp-key").value.trim(), models },
      });
      if (r.ok) { $("#custom-provider-card").classList.add("hidden"); toast("Saved custom provider"); loadProviders(); }
      else toast(r.error || "Save failed");
    });

    // Swarm
    $("#btn-swarm-spawn").addEventListener("click", async () => {
      await api("/api/swarm/spawn", { name: $("#sw-name").value.trim(), role: $("#sw-role").value, providerId: $("#sw-provider").value, task: $("#sw-task").value.trim(), maxSteps: Number($("#sw-steps").value || 4) });
      toast("Spawned real background Swarm worker!"); refreshSwarm();
    });
    $("#btn-swarm-team").addEventListener("click", async () => {
      await api("/api/swarm/spawn_team", { goal: $("#sw-task").value.trim() || "Build a polished Roblox vertical slice.", providerId: $("#sw-provider").value });
      toast("Spawned 4-Agent Opus/Fable Team!"); refreshSwarm();
    });
    $("#btn-swarm-clear").addEventListener("click", async () => { await api("/api/swarm/clear", {}); refreshSwarm(); });

    // Skills
    $("#skill-search").addEventListener("input", renderSkills);
    $("#btn-open-skills-dir").addEventListener("click", () => api("/api/open_folder", { folder: "skills" }));
    $("#btn-new-skill").addEventListener("click", () => openSkillModal(null));
    $("#btn-sk-close").addEventListener("click", () => $("#skill-modal").classList.add("hidden"));
    $("#btn-sk-save").addEventListener("click", async () => {
      await api("/api/skills/save", { id: state.editingSkillId || $("#sk-name").value.toLowerCase().replace(/[^a-z0-9]+/g, "-"), name: $("#sk-name").value, category: $("#sk-cat").value, content: $("#sk-content").value });
      $("#skill-modal").classList.add("hidden"); toast("Skill saved"); loadSkills(); refreshStatus();
    });
    $("#btn-sk-del").addEventListener("click", async () => { await api("/api/skills/delete", { id: state.editingSkillId }); $("#skill-modal").classList.add("hidden"); loadSkills(); });
    $("#btn-test-route").addEventListener("click", async () => {
      const r = await api("/api/chat/tool", { name: "route_skills", arguments: { query: $("#route-test-input").value, limit: 6 } });
      const items = JSON.parse((r && r.text) || "[]");
      $("#route-test-results").innerHTML = items.map((s) => `<span class="skill-tag">${esc(s.name)} (${esc(s.reason)})</span>`).join("");
    });

    // Toolkit tabs
    $$("[data-tktab]", $("#toolkit-tabs")).forEach((b) => b.addEventListener("click", () => {
      $$("[data-tktab]", $("#toolkit-tabs")).forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      $$(".tk-panel").forEach((p) => p.classList.toggle("active", p.id === `tk-${b.dataset.tktab}`));
    }));
    $("#btn-run-audit").addEventListener("click", async () => {
      const r = await api("/api/toolkit/audit", { code: $("#audit-code").value, filename: "Script.luau" });
      $("#audit-out").textContent = JSON.stringify(r, null, 2);
    });
    $("#icon-search").addEventListener("input", () => { state.iconLimit = 60; loadIcons(); });
    $("#btn-icons-more").addEventListener("click", () => { state.iconLimit += 60; loadIcons(); });
    $("#btn-open-icons-dir").addEventListener("click", () => api("/api/open_folder", { folder: "icons" }));
    $("#btn-copy-mod").addEventListener("click", () => { navigator.clipboard.writeText($("#mod-code").textContent || ""); toast("Copied module"); });
    ["#vfx-preset", "#vfx-color", "#vfx-scale", "#vfx-life"].forEach((s) => $(s).addEventListener("input", renderVfx));
    $("#btn-vfx-copy").addEventListener("click", () => { navigator.clipboard.writeText($("#vfx-code").textContent || ""); toast("Copied VFX"); });
    $("#btn-vfx-run").addEventListener("click", async () => { const r = await api("/api/chat/tool", { name: "execute_luau", arguments: { code: $("#vfx-code").textContent } }); toast(r.ok ? "Ran VFX in Studio!" : r.error); });
    $("#btn-blender-gen").addEventListener("click", async () => { const r = await api("/api/blender/generate", { preset: $("#blender-preset").value, format: $("#blender-format").value }); $("#blender-out").textContent = r.ok ? `Generated ${r.exportPath} (${r.engine})` : (r.error || "Failed"); });
    $("#btn-blender-dir").addEventListener("click", () => api("/api/open_folder", { folder: "blender" }));
    $("#btn-mem-save").addEventListener("click", async () => { await api("/api/toolkit/memory/save", { key: $("#mem-key").value.trim(), value: $("#mem-val").value.trim() }); $("#mem-key").value = ""; $("#mem-val").value = ""; loadMemory(); });

    // AudioLab
    $("#btn-audio-dir").addEventListener("click", () => api("/api/audiolab/open_folder", {}));
    $("#btn-synth-gen").addEventListener("click", async () => {
      const durVal = $("#synth-dur").value ? Number($("#synth-dur").value) : null;
      const r = await api("/api/audiolab/synth", { preset: $("#synth-preset").value, pitch: Number($("#synth-pitch").value || 1), duration: durVal, name: $("#synth-name").value.trim() || null });
      toast(r.ok ? `Synthesized ${r.item.title}!` : (r.error || "Failed")); loadAudioLab();
    });
    $("#btn-el-save").addEventListener("click", async () => { await api("/api/audiolab/config", { action: "save", apiKey: $("#el-key").value.trim() }); $("#el-key").value = ""; loadAudioLab(); toast("Saved ElevenLabs key"); });

    // Connections
    $("#btn-run-doctor").addEventListener("click", loadConnections);
    $("#btn-restart-mcp").addEventListener("click", async () => { await api("/api/restart_mcp", {}); toast("Restarted MCP"); loadConnections(); refreshStatus(); });
    $("#btn-clear-act").addEventListener("click", async () => { await api("/api/activity/clear", {}); loadConnections(); });
    $("#btn-refresh-logs").addEventListener("click", loadConnections);

    // Keyboard shortcuts
    window.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") { e.preventDefault(); newSession(); }
      if (e.ctrlKey && e.key === "1") { e.preventDefault(); switchView("chat"); }
      if (e.ctrlKey && e.key === "2") { e.preventDefault(); switchView("animation"); }
      if (e.ctrlKey && e.key === "3") { e.preventDefault(); switchView("sculta"); }
      if (e.ctrlKey && e.key === "4") { e.preventDefault(); switchView("workspace"); }
      if (e.key === "Escape") { $("#palette-modal").classList.add("hidden"); $("#skill-modal").classList.add("hidden"); $("#slash-menu").classList.add("hidden"); }
    });
  }

  // Boot
  const savedTheme = localStorage.getItem("zs_theme") || "obsidian";
  document.documentElement.dataset.theme = savedTheme;
  $("#theme-select").value = savedTheme;
  bindEvents();
  renderChatStream();
  renderInspector();
  loadProviders();
  loadSessions();
  refreshStatus();
  setInterval(refreshStatus, 5000);
  setInterval(() => { if (state.view === "swarm") refreshSwarm(); }, 3000);
})();
