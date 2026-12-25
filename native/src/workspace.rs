use serde_json::{json, Value};
use std::{
    collections::HashMap,
    path::{Path, PathBuf},
    sync::Mutex,
};
use tauri::{
    webview::{PageLoadEvent, WebviewBuilder},
    AppHandle, LogicalPosition, LogicalSize, Manager, Webview, WebviewUrl,
};

const USER_AGENT: &str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36 Edg/134.0.0.0";

pub struct WorkspaceState {
    pub root: PathBuf,
    pub active: Mutex<Option<String>>,
    pub open: Mutex<Vec<String>>,
    pub storage_lock: Mutex<()>,
}

impl WorkspaceState {
    pub fn new(root: PathBuf) -> Self {
        Self {
            root,
            active: Mutex::new(None),
            open: Mutex::new(Vec::new()),
            storage_lock: Mutex::new(()),
        }
    }
}

struct ProviderSpec {
    id: &'static str,
    url: &'static str,
    hosts: &'static [&'static str],
    script: &'static str,
    main_world: Option<&'static str>,
    extra_css: Option<&'static str>,
}

const PROVIDERS: &[ProviderSpec] = &[
    ProviderSpec {
        id: "claude",
        url: "https://claude.ai/new",
        hosts: &["claude.ai"],
        script: "providers/claude.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "deepseek",
        url: "https://chat.deepseek.com/",
        hosts: &["chat.deepseek.com", "deepseek.com"],
        script: "providers/deepseek.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "chatgpt",
        url: "https://chatgpt.com/",
        hosts: &["chatgpt.com", "www.chatgpt.com", "chat.openai.com"],
        script: "providers/chatgpt.js",
        main_world: Some("providers/chatgpt-cm.js"),
        extra_css: None,
    },
    ProviderSpec {
        id: "gemini",
        url: "https://gemini.google.com/app",
        hosts: &["gemini.google.com"],
        script: "providers/gemini.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "aistudio",
        url: "https://aistudio.google.com/prompts/new_chat",
        hosts: &["aistudio.google.com"],
        script: "providers/aistudio.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "grok",
        url: "https://grok.com/",
        hosts: &["grok.com"],
        script: "providers/grok.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "mistral",
        url: "https://chat.mistral.ai/",
        hosts: &["chat.mistral.ai"],
        script: "providers/mistral.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "kimi",
        url: "https://www.kimi.ai/",
        hosts: &["www.kimi.ai", "kimi.ai"],
        script: "providers/kimi.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "glm",
        url: "https://chat.z.ai/",
        hosts: &["chat.z.ai"],
        script: "providers/glm.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "qwen",
        url: "https://chat.qwen.ai/",
        hosts: &["chat.qwen.ai"],
        script: "providers/qwen.js",
        main_world: Some("providers/qwen-net.js"),
        extra_css: None,
    },
    ProviderSpec {
        id: "arena",
        url: "https://arena.ai/text/direct",
        hosts: &["arena.ai", "www.arena.ai", "lmarena.ai", "www.lmarena.ai", "beta.lmarena.ai", "chat.lmsys.org"],
        script: "providers/arena.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "meta",
        url: "https://www.meta.ai/",
        hosts: &["www.meta.ai", "meta.ai"],
        script: "providers/meta.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "hunyuan",
        url: "https://aistudio.tencent.ai/",
        hosts: &["aistudio.tencent.ai", "yuanbao.tencent.com"],
        script: "providers/hunyuan.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "duckai",
        url: "https://duck.ai/",
        hosts: &["duck.ai"],
        script: "providers/duckai.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "freebuff",
        url: "https://freebuff.com/app",
        hosts: &["freebuff.com"],
        script: "providers/freebuff.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "mimo",
        url: "https://aistudio.xiaomimimo.com/",
        hosts: &["aistudio.xiaomimimo.com"],
        script: "providers/mimo.js",
        main_world: None,
        extra_css: None,
    },
    ProviderSpec {
        id: "deepai",
        url: "https://deepai.org/chat/deepseek-v4.1-flash",
        hosts: &["deepai.org", "www.deepai.org"],
        script: "providers/deepai.js",
        main_world: None,
        extra_css: Some("providers/deepai.css"),
    },
];

fn find_spec(id: &str) -> Option<&'static ProviderSpec> {
    PROVIDERS.iter().find(|p| p.id == id)
}

fn label_for(tab_id: &str) -> String {
    let clean: String = tab_id
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
        .take(40)
        .collect();
    format!("ai-{}", if clean.is_empty() { "default".to_string() } else { clean })
}

fn read_ext_file(root: &Path, rel: &str) -> String {
    std::fs::read_to_string(root.join("zeroscript-extension").join(rel)).unwrap_or_default()
}

fn read_ext_data_url(root: &Path, rel: &str, mime: &str) -> String {
    let Ok(bytes) = std::fs::read(root.join("zeroscript-extension").join(rel)) else {
        return String::new();
    };
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity((bytes.len() + 2) / 3 * 4 + mime.len() + 16);
    out.push_str("data:");
    out.push_str(mime);
    out.push_str(";base64,");
    let mut i = 0;
    while i < bytes.len() {
        let b0 = bytes[i] as u32;
        let b1 = if i + 1 < bytes.len() { bytes[i + 1] as u32 } else { 0 };
        let b2 = if i + 2 < bytes.len() { bytes[i + 2] as u32 } else { 0 };
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((n >> 18) & 63) as usize] as char);
        out.push(TABLE[((n >> 12) & 63) as usize] as char);
        out.push(if i + 1 < bytes.len() { TABLE[((n >> 6) & 63) as usize] as char } else { '=' });
        out.push(if i + 2 < bytes.len() { TABLE[(n & 63) as usize] as char } else { '=' });
        i += 3;
    }
    out
}

fn build_init_script(root: &Path, spec: &ProviderSpec) -> String {
    let brand_png = read_ext_data_url(root, "ui/brand.png", "image/png");
    let brand_json = serde_json::to_string(&brand_png).unwrap_or_else(|_| "\"\"".into());
    let doom_webp = read_ext_data_url(root, "ui/doomsday-mini.webp", "image/webp");
    let doom_json = serde_json::to_string(&doom_webp).unwrap_or_else(|_| "\"\"".into());
    let main_world_code = spec
        .main_world
        .map(|rel| read_ext_file(root, rel))
        .unwrap_or_default();

    format!(
        r#"(function() {{
  if (window.__ZS_INAPP_SHIM__) return;
  window.__ZS_INAPP_SHIM__ = true;

  const BRAND_DATA = {brand_json};
  const DOOM_DATA = {doom_json};
  const listeners = new Set();
  const WS_PORTS = [17613, 17614, 17615, 17616, 17617, 17618];
  let wsConn = null;
  let wsReady = false;
  let wsPortIdx = 0;
  let wsSeq = 1;
  let wsConnectPromise = null;
  const wsPending = new Map();
  let wsStatusCache = null;

  window.__zsBridgeInfo = {{ lastError: '', mode: 'init' }};
  window.__zsLatestStatus = window.__zsLatestStatus || null;
  window.__zsLatestStatusAt = window.__zsLatestStatusAt || 0;
  window.__zsLatestTools = window.__zsLatestTools || [];

  function cacheStatus(msg) {{
    if (msg && msg.type === 'zs-status' && msg.connected === true) {{
      window.__zsLatestStatus = msg;
      window.__zsLatestStatusAt = Date.now();
      if (Array.isArray(msg.toolList) && msg.toolList.length) {{
        window.__zsLatestTools = msg.toolList;
      }}
    }}
  }}

  function hasFreshStatus() {{
    return !!(window.__zsLatestStatus && Date.now() - window.__zsLatestStatusAt < 15000);
  }}

  function tauriInvoke(cmd, args) {{
    const t = window.__TAURI_INTERNALS__ || (window.__TAURI__ && window.__TAURI__.core);
    if (t && typeof t.invoke === 'function') {{
      return t.invoke(cmd, args || {{}}).then(res => {{
        window.__zsBridgeInfo.mode = 'tauri-ipc';
        window.__zsBridgeInfo.lastError = '';
        return res;
      }});
    }}
    return Promise.reject(new Error('TAURI_INTERNALS unavailable on remote webview'));
  }}

  function wsStatusFromFrame(frame) {{
    const toolsArr = Array.isArray(frame.tools) ? frame.tools : [];
    const toolsCount = toolsArr.length || (frame.tools || 0);
    if (toolsArr.length) window.__zsLatestTools = toolsArr;
    const ev = {{
      ok: true,
      type: 'zs-status',
      connected: true,
      mcpAlive: !!frame.mcp_alive,
      studio: frame.studio,
      studioApp: frame.studio_app,
      studioProc: frame.studio_proc,
      placeName: typeof frame.placeName === 'string' ? frame.placeName : '',
      tools: toolsCount,
      toolList: toolsArr.length ? toolsArr : window.__zsLatestTools,
      servers: Array.isArray(frame.servers) ? frame.servers : [],
      skills: Array.isArray(frame.skills) ? frame.skills : [],
      globalPrompt: typeof frame.globalPrompt === 'string' ? frame.globalPrompt : ''
    }};
    wsStatusCache = ev;
    cacheStatus(ev);
    return ev;
  }}

  function wsEnsureConnected() {{
    if (wsReady && wsConn && wsConn.readyState === 1) return Promise.resolve(true);
    if (wsConnectPromise) return wsConnectPromise;
    wsConnectPromise = new Promise(resolve => {{
      let tried = 0;
      const tryNext = () => {{
        if (tried >= WS_PORTS.length) {{
          wsConnectPromise = null;
          resolve(false);
          return;
        }}
        const port = WS_PORTS[(wsPortIdx + tried) % WS_PORTS.length];
        tried++;
        let sock;
        let settled = false;
        let timer = setTimeout(() => {{
          if (!settled) {{
            settled = true;
            try {{ sock && sock.close(); }} catch (e) {{}}
            tryNext();
          }}
        }}, 1200);
        try {{
          sock = new WebSocket('ws://127.0.0.1:' + port);
        }} catch (e) {{
          clearTimeout(timer);
          tryNext();
          return;
        }}
        sock.onmessage = ev => {{
          let data;
          try {{ data = JSON.parse(ev.data); }} catch (e) {{ return; }}
          if (data && data.type === 'connected') {{
            wsConn = sock;
            wsReady = true;
            wsPortIdx = WS_PORTS.indexOf(port);
            window.__zsBridgeInfo.mode = 'ws-loopback';
            wsStatusFromFrame(data);
            if (!settled) {{
              settled = true;
              clearTimeout(timer);
              wsConnectPromise = null;
              resolve(true);
            }}
            return;
          }}
          if (data && data.id != null && wsPending.has(data.id)) {{
            const entry = wsPending.get(data.id);
            wsPending.delete(data.id);
            clearTimeout(entry.timer);
            entry.resolve(data);
          }}
        }};
        sock.onerror = () => {{
          if (!settled) {{
            settled = true;
            clearTimeout(timer);
            try {{ sock.close(); }} catch (e) {{}}
            tryNext();
          }}
        }};
        sock.onclose = () => {{
          if (wsConn === sock) {{
            wsConn = null;
            wsReady = false;
            for (const [, entry] of wsPending) {{
              clearTimeout(entry.timer);
              entry.resolve({{ ok: false, error: 'bridge closed' }});
            }}
            wsPending.clear();
          }}
        }};
      }};
      tryNext();
    }});
    return wsConnectPromise;
  }}

  function wsSend(msg) {{
    return wsEnsureConnected().then(ok => {{
      if (!ok || !wsConn || wsConn.readyState !== 1) return {{ ok: false, error: 'ws unavailable' }};
      if (msg.type === 'status') {{
        return wsStatusCache || (hasFreshStatus() ? window.__zsLatestStatus : {{ ok: false, error: 'no status' }});
      }}
      if (msg.type === 'reconnect') return {{ ok: true }};
      return new Promise(resolve => {{
        const id = wsSeq++;
        const timeoutMs = (msg.timeout || 120000) + 10000;
        const timer = setTimeout(() => {{
          if (wsPending.has(id)) {{
            wsPending.delete(id);
            resolve({{ ok: false, error: 'bridge timeout' }});
          }}
        }}, timeoutMs);
        wsPending.set(id, {{ resolve, timer }});
        try {{
          wsConn.send(JSON.stringify(Object.assign({{}}, msg, {{ id }})));
        }} catch (e) {{
          clearTimeout(timer);
          wsPending.delete(id);
          resolve({{ ok: false, error: String(e) }});
        }}
      }});
    }});
  }}

  window.__zsDispatchBg = function(msg) {{
    cacheStatus(msg);
    for (const fn of Array.from(listeners)) {{
      try {{ fn(msg, {{}}, function() {{}}); }} catch (e) {{}}
    }}
  }};

  const storageLocal = {{
    get(keys, cb) {{
      const p = tauriInvoke('provider_storage', {{ op: 'get', keys: keys == null ? null : keys }}).catch(() => ({{}}));
      if (typeof cb === 'function') p.then(res => {{ try {{ cb(res || {{}}); }} catch (e) {{}} }});
      return p;
    }},
    set(items, cb) {{
      const p = tauriInvoke('provider_storage', {{ op: 'set', items: items || {{}} }}).catch(() => ({{}}));
      if (typeof cb === 'function') p.then(() => {{ try {{ cb(); }} catch (e) {{}} }});
      return p;
    }},
    remove(keys, cb) {{
      const p = tauriInvoke('provider_storage', {{ op: 'remove', keys: keys }}).catch(() => ({{}}));
      if (typeof cb === 'function') p.then(() => {{ try {{ cb(); }} catch (e) {{}} }});
      return p;
    }}
  }};

  const storageOnChanged = {{
    addListener() {{}},
    removeListener() {{}},
    hasListener() {{ return false; }}
  }};

  const runtime = {{
    id: 'zeroscript-inapp',
    lastError: null,
    getManifest() {{ return {{ version: '1.9.5', name: 'ZeroScript In-App' }}; }},
    getURL(path) {{
      if (path && path.indexOf('brand.png') !== -1) return BRAND_DATA;
      if (path && path.indexOf('doomsday-mini.webp') !== -1) return DOOM_DATA;
      return '';
    }},
    sendMessage(msg, cb) {{
      const payload = msg || {{}};
      const p = tauriInvoke('provider_bridge', {{ payload }})
        .catch(err => {{
          window.__zsBridgeInfo.lastError = String(err);
          return wsSend(payload);
        }})
        .then(res => {{
          if (payload.type === 'status') {{
            if (res && res.connected === true) {{
              cacheStatus(res);
              return res;
            }}
            if (hasFreshStatus()) return window.__zsLatestStatus;
          }}
          if (payload.type === 'list_tools') {{
            if (res && Array.isArray(res.tools) && res.tools.length) {{
              window.__zsLatestTools = res.tools;
              return res;
            }}
            if (Array.isArray(window.__zsLatestTools) && window.__zsLatestTools.length) {{
              return {{ ok: true, tools: window.__zsLatestTools }};
            }}
          }}
          if (res && res.ok !== false) return res;
          if (payload.type !== 'status') return res || {{ ok: false, error: 'In-app bridge unavailable' }};
          return hasFreshStatus() ? window.__zsLatestStatus : {{ ok: false, error: window.__zsBridgeInfo.lastError || 'In-app bridge unavailable' }};
        }});
      if (typeof cb === 'function') p.then(res => {{ try {{ cb(res); }} catch (e) {{}} }});
      return p;
    }},
    onMessage: {{
      addListener(fn) {{ if (typeof fn === 'function') listeners.add(fn); }},
      removeListener(fn) {{ listeners.delete(fn); }},
      hasListener(fn) {{ return listeners.has(fn); }}
    }}
  }};

  try {{
    window.chrome = Object.assign(window.chrome || {{}}, {{
      runtime: Object.assign((window.chrome && window.chrome.runtime) || {{}}, runtime),
      storage: Object.assign((window.chrome && window.chrome.storage) || {{}}, {{ local: storageLocal, onChanged: storageOnChanged }})
    }});
  }} catch (e) {{}}
}})();
{main_world_code}
"#
    )
}

fn build_inject_bundle(root: &Path, spec: &ProviderSpec) -> String {
    let mut css = read_ext_file(root, "overlay.css");
    css.push('\n');
    css.push_str(&read_ext_file(root, "ui/composer-refined.css"));
    if let Some(extra) = spec.extra_css {
        css.push('\n');
        css.push_str(&read_ext_file(root, extra));
    }
    let css_json = serde_json::to_string(&css).unwrap_or_else(|_| "\"\"".into());

    let config_js = read_ext_file(root, "core/config.js");
    let parser_js = read_ext_file(root, "core/parser.js");
    let provider_js = read_ext_file(root, spec.script);
    let composer_js = read_ext_file(root, "ui/composer.js");
    let main_js = read_ext_file(root, "core/main.js");
    let missing_assets = config_js.is_empty()
        || parser_js.is_empty()
        || provider_js.is_empty()
        || composer_js.is_empty()
        || main_js.is_empty();

    format!(
        r#"(function() {{
  if (window.__ZS_BOOTED__) return;
  if ({missing_assets}) {{
    console.error('[ZS] Missing embedded provider scripts in zeroscript-extension/');
    return;
  }}
  window.__ZS_BOOTED__ = true;

  try {{
    if (!document.getElementById('zs-inapp-style')) {{
      const st = document.createElement('style');
      st.id = 'zs-inapp-style';
      st.textContent = {css_json};
      (document.head || document.documentElement).appendChild(st);
    }}
  }} catch (e) {{}}

  // Keep config, parser, provider, composer, and main in ONE shared lexical
  // scope (matching a Chrome content-script isolated world). Separate try{{}}
  // blocks would block-scope `const ZS`, `const ZSParse`, and `const ZSProvider`
  // and cause ReferenceError when main.js boots.
  try {{
{config_js};
{parser_js};
{provider_js};
globalThis.ZS = ZS;
globalThis.ZSParse = ZSParse;
globalThis.ZSProvider = ZSProvider;
{composer_js};
{main_js};
  }} catch (e) {{
    window.__ZS_BOOTED__ = false;
    console.error('[ZS] in-app bootstrap failed', e);
  }}
}})();"#
    )
}

fn host_matches(spec: &ProviderSpec, host: &str) -> bool {
    let h = host.to_ascii_lowercase();
    spec.hosts
        .iter()
        .any(|allowed| h == *allowed || h.ends_with(&format!(".{allowed}")))
}

fn inject_into_webview(webview: &Webview, root: &Path, spec: &'static ProviderSpec) {
    let Ok(url) = webview.url() else {
        return;
    };
    let Some(host) = url.host_str() else {
        return;
    };
    if !host_matches(spec, host) {
        return;
    }
    let bundle = build_inject_bundle(root, spec);
    let _ = webview.eval(&bundle);
}

fn hide_all_providers(app: &AppHandle, state: &WorkspaceState) {
    let open = state.open.lock().expect("open lock poisoned").clone();
    for tab in open {
        if let Some(wv) = app.get_webview(&label_for(&tab)) {
            let _ = wv.hide();
        }
    }
    for p in PROVIDERS {
        if let Some(wv) = app.get_webview(&label_for(p.id)) {
            let _ = wv.hide();
        }
    }
}

pub fn broadcast_status_to_providers(app: &AppHandle, status: &Value) {
    let Ok(json_str) = serde_json::to_string(status) else {
        return;
    };
    let script = format!("window.__zsDispatchBg && window.__zsDispatchBg({json_str});");
    for (label, wv) in app.webviews() {
        if label.starts_with("ai-") {
            let _ = wv.eval(&script);
        }
    }
}

#[tauri::command]
pub async fn workspace_open(
    app: AppHandle,
    state: tauri::State<'_, WorkspaceState>,
    service: tauri::State<'_, std::sync::Arc<crate::service::Service>>,
    id: String,
    tab_id: Option<String>,
    url: Option<String>,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
) -> Result<Value, String> {
    let Some(spec) = find_spec(&id) else {
        return Err(format!("Unknown provider: {id}"));
    };
    let Some(main_win) = app.get_window("main") else {
        return Err("Main window unavailable".into());
    };
    let slot = tab_id.unwrap_or_else(|| spec.id.to_string());
    let label = label_for(&slot);
    let pos = LogicalPosition::new(x.max(0.0), y.max(0.0));
    let size = LogicalSize::new(width.max(320.0), height.max(240.0));

    hide_all_providers(&app, &state);

    if let Some(existing) = app.get_webview(&label) {
        let _ = existing.set_position(pos);
        let _ = existing.set_size(size);
        let _ = existing.show();
        let _ = existing.set_focus();
    } else {
        let target_url_str = url.as_deref().unwrap_or(spec.url);
        let parsed = url::Url::parse(target_url_str).map_err(|e| e.to_string())?;
        let root = state.root.clone();
        let profile_dir = root.join("webview_profile");
        let _ = std::fs::create_dir_all(&profile_dir);
        let init_js = build_init_script(&root, spec);
        let load_root = root.clone();
        let load_app = app.clone();
        let load_svc = service.inner().clone();
        let load_label = label.clone();

        let builder = WebviewBuilder::new(&label, WebviewUrl::External(parsed))
            .data_directory(profile_dir)
            .user_agent(USER_AGENT)
            .initialization_script(&init_js)
            .on_page_load(move |wv, payload| {
                if matches!(payload.event(), PageLoadEvent::Finished) {
                    inject_into_webview(&wv, &load_root, spec);
                    let status_app = load_app.clone();
                    let status_svc = load_svc.clone();
                    let status_label = load_label.clone();
                    let retry_root = load_root.clone();
                    tauri::async_runtime::spawn(async move {
                        let ev = status_svc.provider_status_event().await;
                        if let Ok(json_str) = serde_json::to_string(&ev) {
                            let script = format!("window.__zsDispatchBg && window.__zsDispatchBg({json_str});");
                            if let Some(target_wv) = status_app.get_webview(&status_label) {
                                let _ = target_wv.eval(&script);
                            }
                        }
                        for delay_ms in [1800u64, 4500u64] {
                            tokio::time::sleep(std::time::Duration::from_millis(delay_ms)).await;
                            let Some(target_wv) = status_app.get_webview(&status_label) else {
                                break;
                            };
                            inject_into_webview(&target_wv, &retry_root, spec);
                            let ev2 = status_svc.provider_status_event().await;
                            if let Ok(json_str) = serde_json::to_string(&ev2) {
                                let script = format!("window.__zsDispatchBg && window.__zsDispatchBg({json_str});");
                                let _ = target_wv.eval(&script);
                            }
                        }
                    });
                }
            });

        let wv = main_win
            .add_child(builder, pos, size)
            .map_err(|e| e.to_string())?;
        let _ = wv.set_focus();

        let mut open = state.open.lock().expect("open lock poisoned");
        if !open.iter().any(|item| item == &slot) {
            open.push(slot.clone());
        }
    }

    *state.active.lock().expect("active lock poisoned") = Some(slot.clone());
    let ev = service.provider_status_event().await;
    broadcast_status_to_providers(&app, &ev);
    let open_list = state.open.lock().expect("open lock poisoned").clone();
    Ok(json!({ "ok": true, "active": slot, "open": open_list }))
}

#[tauri::command]
pub async fn workspace_bounds(
    app: AppHandle,
    state: tauri::State<'_, WorkspaceState>,
    x: f64,
    y: f64,
    width: f64,
    height: f64,
) -> Result<Value, String> {
    let active = state.active.lock().expect("active lock poisoned").clone();
    if let Some(slot) = active {
        if let Some(wv) = app.get_webview(&label_for(&slot)) {
            let _ = wv.set_position(LogicalPosition::new(x.max(0.0), y.max(0.0)));
            let _ = wv.set_size(LogicalSize::new(width.max(320.0), height.max(240.0)));
        }
    }
    Ok(json!({ "ok": true }))
}

#[tauri::command]
pub async fn workspace_hide_all(
    app: AppHandle,
    state: tauri::State<'_, WorkspaceState>,
) -> Result<Value, String> {
    hide_all_providers(&app, &state);
    *state.active.lock().expect("active lock poisoned") = None;
    Ok(json!({ "ok": true }))
}

#[tauri::command]
pub async fn workspace_reload(
    app: AppHandle,
    state: tauri::State<'_, WorkspaceState>,
    id: String,
) -> Result<Value, String> {
    if let Some(wv) = app.get_webview(&label_for(&id)) {
        let _ = wv.eval("window.__ZS_BOOTED__ = false; location.reload();");
        let _ = state.root.clone();
    }
    Ok(json!({ "ok": true }))
}

#[tauri::command]
pub async fn workspace_navigate(
    app: AppHandle,
    id: String,
    url: String,
) -> Result<Value, String> {
    if let Some(wv) = app.get_webview(&label_for(&id)) {
        let parsed = url::Url::parse(&url).map_err(|e| e.to_string())?;
        wv.navigate(parsed).map_err(|e| e.to_string())?;
    }
    Ok(json!({ "ok": true }))
}

#[tauri::command]
pub async fn workspace_reinject(
    app: AppHandle,
    state: tauri::State<'_, WorkspaceState>,
    service: tauri::State<'_, std::sync::Arc<crate::service::Service>>,
    id: String,
    provider: Option<String>,
) -> Result<Value, String> {
    let prov_id = provider.as_deref().unwrap_or(&id);
    let Some(spec) = find_spec(prov_id) else {
        return Err(format!("Unknown provider: {prov_id}"));
    };
    if let Some(wv) = app.get_webview(&label_for(&id)) {
        let _ = wv.eval("window.__ZS_BOOTED__ = false;");
        inject_into_webview(&wv, &state.root, spec);
        let ev = service.provider_status_event().await;
        broadcast_status_to_providers(&app, &ev);
    }
    Ok(json!({ "ok": true }))
}

#[tauri::command]
pub async fn workspace_close(
    app: AppHandle,
    state: tauri::State<'_, WorkspaceState>,
    id: String,
) -> Result<Value, String> {
    if let Some(wv) = app.get_webview(&label_for(&id)) {
        let _ = wv.close();
    }
    {
        let mut open = state.open.lock().expect("open lock poisoned");
        open.retain(|item| item != &id);
    }
    {
        let mut active = state.active.lock().expect("active lock poisoned");
        if active.as_deref() == Some(id.as_str()) {
            *active = None;
        }
    }
    let open_list = state.open.lock().expect("open lock poisoned").clone();
    Ok(json!({ "ok": true, "open": open_list }))
}

#[tauri::command]
pub async fn workspace_list(
    state: tauri::State<'_, WorkspaceState>,
) -> Result<Value, String> {
    let open = state.open.lock().expect("open lock poisoned").clone();
    let active = state.active.lock().expect("active lock poisoned").clone();
    Ok(json!({ "ok": true, "open": open, "active": active }))
}

#[tauri::command]
pub async fn provider_storage(
    state: tauri::State<'_, WorkspaceState>,
    op: String,
    keys: Option<Value>,
    items: Option<Value>,
) -> Result<Value, String> {
    let _guard = state.storage_lock.lock().expect("storage lock poisoned");
    let path = state.root.join("provider_storage.json");
    let mut map: HashMap<String, Value> = std::fs::read_to_string(&path)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default();

    match op.as_str() {
        "get" => {
            let mut out = serde_json::Map::new();
            match keys {
                None | Some(Value::Null) => {
                    for (k, v) in map {
                        out.insert(k, v);
                    }
                }
                Some(Value::String(k)) => {
                    if let Some(v) = map.get(&k) {
                        out.insert(k, v.clone());
                    }
                }
                Some(Value::Array(arr)) => {
                    for item in arr {
                        if let Some(k) = item.as_str() {
                            if let Some(v) = map.get(k) {
                                out.insert(k.to_string(), v.clone());
                            }
                        }
                    }
                }
                Some(Value::Object(defaults)) => {
                    for (k, def) in defaults {
                        let val = map.get(&k).cloned().unwrap_or(def);
                        out.insert(k, val);
                    }
                }
                _ => {}
            }
            Ok(Value::Object(out))
        }
        "set" => {
            if let Some(Value::Object(obj)) = items {
                for (k, v) in obj {
                    map.insert(k, v);
                }
                let raw = serde_json::to_string_pretty(&map).map_err(|e| e.to_string())?;
                let tmp = path.with_extension("json.tmp");
                std::fs::write(&tmp, raw).map_err(|e| e.to_string())?;
                let _ = std::fs::rename(&tmp, &path);
            }
            Ok(json!({ "ok": true }))
        }
        "remove" => {
            match keys {
                Some(Value::String(k)) => {
                    map.remove(&k);
                }
                Some(Value::Array(arr)) => {
                    for item in arr {
                        if let Some(k) = item.as_str() {
                            map.remove(k);
                        }
                    }
                }
                _ => {}
            }
            let raw = serde_json::to_string_pretty(&map).map_err(|e| e.to_string())?;
            let tmp = path.with_extension("json.tmp");
            std::fs::write(&tmp, raw).map_err(|e| e.to_string())?;
            let _ = std::fs::rename(&tmp, &path);
            Ok(json!({ "ok": true }))
        }
        _ => Ok(json!({})),
    }
}

