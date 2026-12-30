# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Desktop App - zero-console bridge, tray, and Gradient Glass dashboard."""
import asyncio
import json
import mimetypes
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# pythonw.exe starts with sys.stdout / sys.stderr set to None; redirect safely
# before importing bridge so print() / sys.stdout.reconfigure never crash.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8", errors="replace")
if sys.stderr is None:
    try:
        _logs_dir = os.path.join(HERE, "logs")
        os.makedirs(_logs_dir, exist_ok=True)
        sys.stderr = open(os.path.join(_logs_dir, "app_error.log"), "a", encoding="utf-8", errors="replace")
    except Exception:
        sys.stderr = open(os.devnull, "w", encoding="utf-8", errors="replace")

import ai_router  # noqa: E402
import animation_engine  # noqa: E402
import asset_vault  # noqa: E402
import audiolab_synth  # noqa: E402
import bridge  # noqa: E402
import blender_mcp  # noqa: E402
import macos_extras  # noqa: E402
import opus_fable_engine  # noqa: E402
import sculta_engine  # noqa: E402
import skills_manager  # noqa: E402
import swarm_engine  # noqa: E402
import zeroscript_kit  # noqa: E402

APP_VERSION = "3.0.0"
bridge.EMBEDDED_MODE = True

UI_DIR = os.path.join(HERE, "app_ui")
EXT_DIR = os.path.join(HERE, "zeroscript-extension")
ICON_PATH = os.path.join(UI_DIR, "brand.png")
_CHECKPOINTS = []
_CHECKPOINTS_LOCK = threading.Lock()
_LATEST_TODOS = []


def _record_checkpoint(label, target, code):
    with _CHECKPOINTS_LOCK:
        cid = f"cp_{int(time.time() * 1000)}_{len(_CHECKPOINTS)}"
        rec = {
            "id": cid,
            "ts": time.strftime("%H:%M:%S"),
            "label": str(label or "Snapshot")[:80],
            "target": str(target or "")[:160],
            "code": str(code or ""),
            "chars": len(str(code or "")),
        }
        _CHECKPOINTS.insert(0, rec)
        if len(_CHECKPOINTS) > 40:
            del _CHECKPOINTS[40:]
        return rec


def _dispatch_unified_tool(name, args):
    """Unified tool execution dispatcher for Claude Code Chat, Swarm workers & API."""
    global _LATEST_TODOS
    t0 = time.time()
    name = str(name or "").strip()
    args = args if isinstance(args, dict) else {}
    try:
        if name == "todo_write":
            todos = args.get("todos") if isinstance(args.get("todos"), list) else []
            _LATEST_TODOS = [
                {"title": str(t.get("title") or t.get("content") or ""), "status": str(t.get("status") or "pending")}
                for t in todos if isinstance(t, dict)
            ]
            return {"ok": True, "text": json.dumps({"todos": _LATEST_TODOS}), "todos": _LATEST_TODOS}
        if name == "checkpoint_create":
            cp = _record_checkpoint(args.get("label") or "Pre-edit snapshot", args.get("target") or "", args.get("code") or "")
            return {"ok": True, "text": json.dumps({k: v for k, v in cp.items() if k != "code"}), "checkpoint": cp}
        if name == "checkpoint_list":
            with _CHECKPOINTS_LOCK:
                rows = [{k: v for k, v in c.items() if k != "code"} for c in _CHECKPOINTS]
            return {"ok": True, "text": json.dumps(rows)}
        if name == "sculta_list_templates":
            return {"ok": True, "text": json.dumps(sculta_engine.list_templates())[:18000]}
        if name == "sculta_eval":
            res = sculta_engine.evaluate_sculta(
                args.get("code") or "",
                name=args.get("name") or "sculta_model",
                strict=bool(args.get("strict", True)),
                formats=args.get("formats") or ["glb", "obj", "stl", "svg"],
            )
            compact = {k: v for k, v in res.items() if k not in ("preview", "svg")}
            out = {"ok": bool(res.get("ok")), "text": json.dumps(compact)[:18000], "elapsedMs": int((time.time() - t0) * 1000)}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="sculta")
            return out
        if name == "sculta_push_studio":
            ev = sculta_engine.evaluate_sculta(args.get("code") or "", name=args.get("name") or "sculta_model", strict=False, formats=["glb", "obj", "svg"])
            if not ev.get("ok"):
                return {"ok": False, "text": "", "error": ev.get("error") or "Sculta eval failed"}
            luau_code = ev.get("luau") or ""
            res = bridge.mgr.call("execute_luau", {"code": luau_code, "datamodel_type": "Edit"}, 60)
            out = {"ok": True, "text": str((res or {}).get("text") or "Spawned in Studio")[:12000], "exports": ev.get("exports"), "metrics": ev.get("metrics")}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="sculta")
            return out
        if name == "anim_list_presets":
            return {"ok": True, "text": json.dumps({"presets": animation_engine.list_presets(), "rigs": list(animation_engine.RIG_SCHEMAS.keys())})[:18000]}
        if name == "anim_generate_procedural":
            clip = animation_engine.generate_procedural_clip(args.get("preset_id") or "heroic_idle", args)
            out = {"ok": True, "text": json.dumps(clip)[:18000], "clip": clip}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="animation")
            return out
        if name == "anim_compile_luau":
            clip = args.get("clip") or {}
            mode = str(args.get("mode") or "motor6d_module").lower()
            code = animation_engine.compile_keyframe_sequence_luau(clip, spawn_preview=bool(args.get("spawn_preview", False))) if mode == "keyframe_sequence" else animation_engine.compile_procedural_motor6d_luau(clip)
            return {"ok": True, "text": code[:18000], "luau": code}
        if name == "anim_push_to_studio":
            clip = args.get("clip") or {}
            mode = str(args.get("mode") or "keyframe_sequence").lower()
            code = animation_engine.compile_keyframe_sequence_luau(clip, spawn_preview=True) if mode == "keyframe_sequence" else animation_engine.compile_procedural_motor6d_luau(clip)
            res = bridge.mgr.call("execute_luau", {"code": code, "datamodel_type": "Edit"}, 60)
            out = {"ok": True, "text": str((res or {}).get("text") or "Pushed animation to Studio")[:12000]}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="animation")
            return out
        if name == "audiolab_synth_sfx":
            res = audiolab_synth.generate_sfx(args.get("preset") or "sword_slash", duration=args.get("duration"), pitch=args.get("pitch") or 1.0, name=args.get("name"))
            out = {"ok": bool(res.get("ok")), "text": json.dumps(res.get("item") or {})[:4000]}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="audiolab")
            return out
        if name.startswith("blender_"):
            ok, res = blender_mcp._dispatch(name, args)
            out = {"ok": ok, "text": json.dumps(res)[:18000], "elapsedMs": int((time.time() - t0) * 1000)}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="blender")
            return out
        if name.startswith("vault_"):
            ok, res = asset_vault._dispatch(name, args)
            if ok and name == "vault_insert_asset" and isinstance(res, dict) and res.get("luau"):
                if getattr(bridge, "mgr", None):
                    try:
                        bridge.mgr.call("execute_luau", {"code": res["luau"], "datamodel_type": "Edit"}, 60)
                    except Exception:
                        pass
            out = {"ok": bool(ok), "text": json.dumps(res)[:18000], "elapsedMs": int((time.time() - t0) * 1000)}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="vault")
            return out
        if name in ("list_commands", "list_tools"):
            items = [{"name": t.get("name"), "description": t.get("description")} for t in bridge.mgr.list_tools()]
            return {"ok": True, "text": json.dumps(items)[:18000]}
        if name == "list_skills":
            return {"ok": True, "text": json.dumps(skills_manager.list_summary())[:18000]}
        if name == "list_mcp_servers":
            return {"ok": True, "text": json.dumps(bridge.mgr.health())[:18000]}
        if name in ("audit_luau", "analyze_luau"):
            res = zeroscript_kit.audit_code(args.get("code") or "", filename=args.get("filename") or "Script.luau", context=args.get("context") or "unknown")
            out = {"ok": bool(res.get("ok", True)), "text": json.dumps(res)[:18000]}
            bridge.record_activity(name, args, out, time.time() - t0, server_override="toolkit")
            return out
        if name == "route_skills":
            res = opus_fable_engine.route_and_load_skills(args.get("query") or "", limit=int(args.get("limit") or 5))
            return {"ok": True, "text": json.dumps([{k: v for k, v in s.items() if k != "content"} for s in res])[:18000]}
        if name == "get_style_guide":
            res = zeroscript_kit.get_style_guide(args.get("genre"))
            return {"ok": bool(res.get("ok", True)), "text": json.dumps(res)[:18000]}
        if name == "diagnose_bug":
            res = zeroscript_kit.diagnose_bug(args.get("query") or "")
            return {"ok": bool(res.get("ok", True)), "text": json.dumps(res)[:18000]}
        if name == "read_skill":
            sk = skills_manager.get_skill(args.get("skill_id") or args.get("name") or "")
            return {"ok": bool(sk), "text": json.dumps(sk or {})[:18000], "error": None if sk else "Skill not found"}
        if name == "list_luau_modules":
            return {"ok": True, "text": json.dumps(zeroscript_kit.list_modules(include_code=False))[:18000]}
        if name == "get_luau_module":
            mod = zeroscript_kit.get_module(args.get("module_id") or args.get("id") or "")
            return {"ok": bool(mod), "text": json.dumps(mod or {})[:18000], "error": None if mod else "Module not found"}
        if name == "memory_read":
            return {"ok": True, "text": json.dumps(zeroscript_kit.memory_list())[:18000]}
        if name == "memory_write":
            ok, entry = zeroscript_kit.memory_put(key=args.get("key"), value=args.get("value"))
            return {"ok": ok, "text": json.dumps(entry)[:18000]}
        res = bridge.mgr.call(name, args, 120)
        if _discord_rpc is not None:
            _discord_rpc.notify(name)
        text = (res or {}).get("text") or ""
        out = {"ok": True, "text": str(text)[:18000], "change": (res or {}).get("change"), "elapsedMs": int((time.time() - t0) * 1000)}
        bridge.record_activity(name, args, out, time.time() - t0)
        return out
    except Exception as e:
        out = {"ok": False, "text": "", "error": str(e)}
        bridge.record_activity(name, args, out, time.time() - t0)
        return out

AI_PROVIDERS = [
    {"id": "claude", "name": "Claude", "url": "https://claude.ai/new", "tag": "New · Coding", "category": "Coding", "vision": True, "badge": "CL", "color": "#d97757", "desc": "Anthropic Claude for ultra-clean Luau architecture and multi-step UI edits."},
    {"id": "deepseek", "name": "DeepSeek", "url": "https://chat.deepseek.com/", "tag": "Recommended", "category": "Coding", "vision": True, "badge": "DS", "color": "#4f7cff", "desc": "Unified reasoning model with live screenshots and rock-solid command output."},
    {"id": "chatgpt", "name": "ChatGPT", "url": "https://chatgpt.com/", "tag": "Popular", "category": "Coding", "vision": False, "badge": "OA", "color": "#10a37f", "desc": "OpenAI GPT-5/o-series with CodeMirror reading, amnesia recovery, and persistence."},
    {"id": "gemini", "name": "Google Gemini", "url": "https://gemini.google.com/app", "tag": "Vision", "category": "Vision", "vision": True, "badge": "GM", "color": "#60a5fa", "desc": "Multimodal Gemini with Studio screenshots and automatic prompt refresh."},
    {"id": "aistudio", "name": "Google AI Studio", "url": "https://aistudio.google.com/prompts/new_chat", "tag": "New · Free Pro", "category": "Coding", "vision": True, "badge": "AS", "color": "#4285f4", "desc": "Free Gemini 2.5 Pro/Flash in Google AI Studio with huge context and Studio vision."},
    {"id": "grok", "name": "Grok", "url": "https://grok.com/", "tag": "New · Fast", "category": "Fast", "vision": True, "badge": "GK", "color": "#e5e7eb", "desc": "xAI Grok with fast streaming responses, vision screenshots, and Studio execution."},
    {"id": "mistral", "name": "Mistral Le Chat", "url": "https://chat.mistral.ai/", "tag": "New · Coding", "category": "Fast", "vision": True, "badge": "MS", "color": "#fb923c", "desc": "Fast Mistral coding & reasoning agent wired directly to Roblox Studio."},
    {"id": "kimi", "name": "Kimi", "url": "https://www.kimi.ai/", "tag": "Agentic", "category": "Coding", "vision": True, "badge": "KM", "color": "#38bdf8", "desc": "Moonshot AI with strong multi-step tool execution and vision support."},
    {"id": "glm", "name": "GLM (Z.ai)", "url": "https://chat.z.ai/", "tag": "Multimodal", "category": "Vision", "vision": True, "badge": "GL", "color": "#a78bfa", "desc": "Zhipu GLM with deep code understanding and vision capabilities."},
    {"id": "qwen", "name": "Qwen", "url": "https://chat.qwen.ai/", "tag": "Fast", "category": "Fast", "vision": True, "badge": "QW", "color": "#818cf8", "desc": "Alibaba Qwen with high-speed structured Luau & JSON tool output."},
    {"id": "arena", "name": "Arena", "url": "https://arena.ai/text/direct", "tag": "Multi-model", "category": "Multi-model", "vision": True, "badge": "AR", "color": "#f472b6", "desc": "Direct-mode access to top frontier models in one place (all Arena domains supported)."},
    {"id": "meta", "name": "Meta AI", "url": "https://www.meta.ai/", "tag": "Vision", "category": "Vision", "vision": True, "badge": "MA", "color": "#3b82f6", "desc": "Llama playground with image & Studio integration."},
    {"id": "hunyuan", "name": "Tencent Hunyuan", "url": "https://aistudio.tencent.ai/", "tag": "New · Hy4 Flash", "category": "Coding", "vision": True, "badge": "HY", "color": "#006eff", "desc": "Tencent Hy4 Flash with High reasoning mode and spacious Studio context."},
    {"id": "duckai", "name": "Duck.ai", "url": "https://duck.ai/", "tag": "Free · No Login", "category": "Multi-model", "vision": True, "badge": "DK", "color": "#de5833", "desc": "Zero-account anonymous access to GPT-6 Luna, Claude Haiku 5.5, Mistral Small 4 & Gemma 4."},
    {"id": "freebuff", "name": "Freebuff", "url": "https://freebuff.com/app", "tag": "Unlimited Coding", "category": "Coding", "vision": False, "badge": "FB", "color": "#14b8a6", "desc": "100% free coding workspace powered by DeepSeek V4.1 Flash with unlimited session usage."},
    {"id": "mimo", "name": "Xiaomi MiMo", "url": "https://aistudio.xiaomimimo.com/", "tag": "New · MiMo V2.6", "category": "Fast", "vision": False, "badge": "MM", "color": "#ff6900", "desc": "Xiaomi MiMo-V2.6-Pro & UltraSpeed chat studio with generous everyday capacity."},
    {"id": "deepai", "name": "DeepAI Chat", "url": "https://deepai.org/chat/deepseek-v4.1-flash", "tag": "DeepSeek", "category": "Fast", "vision": False, "badge": "DA", "color": "#34c791", "desc": "Open DeepSeek V4.1 Flash on DeepAI Chat."},
]

_bridge_loop = None
_bridge_ready = False
_http_server = None
_discord_rpc = None
_shutdown_requested = threading.Event()

_studio_cache = {"place": None, "placeName": None, "app": None, "proc": None, "ts": 0.0}
_studio_lock = threading.Lock()
_probe_done = threading.Condition(_studio_lock)
_probe_running = False

try:
    from PyQt6.QtCore import QTimer  # type: ignore
    from PyQt6.QtGui import QAction, QIcon  # type: ignore
    from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon  # type: ignore
    HAS_PYQT6 = True
except Exception:
    HAS_PYQT6 = False


def _run_studio_probe_sync(claimed=False):
    global _probe_running
    if not claimed:
        with _probe_done:
            if _probe_running:
                # A manual refresh can share a poll already in flight.
                _probe_done.wait_for(lambda: not _probe_running, timeout=25)
                return
            _probe_running = True
    try:
        st = bridge.probe_studio()
        proc = bridge._roblox_studio_app_running()
        with _studio_lock:
            _studio_cache["place"] = st.get("place")
            _studio_cache["app"] = st.get("app")
            _studio_cache["proc"] = proc
            _studio_cache["placeName"] = (st.get("placeName")
                if st.get("place") is True and st.get("app") is True and proc is not False else None)
            _studio_cache["ts"] = time.monotonic()
    except Exception:
        with _studio_lock:
            _studio_cache["placeName"] = None
    finally:
        with _probe_done:
            _probe_running = False
            _probe_done.notify_all()


def _maybe_refresh_studio_async():
    global _probe_running
    with _probe_done:
        ts = _studio_cache["ts"]
        if _probe_running or (ts and time.monotonic() - ts <= 4.0):
            return
        _probe_running = True
    try:
        threading.Thread(target=_run_studio_probe_sync, args=(True,), daemon=True).start()
    except RuntimeError:
        with _probe_done:
            _probe_running = False
            _probe_done.notify_all()


def _run_on_bridge_loop(coro, timeout=10.0):
    if _bridge_loop is None or not _bridge_loop.is_running():
        coro.close()
        return None
    try:
        fut = asyncio.run_coroutine_threadsafe(coro, _bridge_loop)
    except Exception:
        coro.close()
        return None
    try:
        return fut.result(timeout=timeout)
    except TimeoutError:
        fut.cancel()
        return None
    except Exception:
        return None


def _read_manifest_version():
    try:
        mpath = os.path.join(EXT_DIR, "manifest.json")
        if os.path.isfile(mpath):
            with open(mpath, "r", encoding="utf-8") as f:
                return str(json.load(f).get("version") or "")
    except Exception:
        pass
    return ""


def _build_diagnostics_payload():
    checks = []
    # 1. Local Bridge & WebSocket
    checks.append({
        "id": "bridge",
        "title": "Local WebSocket Bridge",
        "status": "ok" if _bridge_ready else "warn",
        "detail": f"Listening on ws://{bridge.HOST}:{bridge.PORT} ({len(bridge.clients)} connected browser tab(s))"
        if _bridge_ready else "Bridge thread starting up...",
    })

    # 2. Extension Version Match
    ext_ver = _read_manifest_version()
    ver_match = bool(ext_ver) and ext_ver == bridge.BRIDGE_VERSION
    checks.append({
        "id": "extension",
        "title": "Chrome Extension Folder",
        "status": "ok" if ver_match else "warn",
        "detail": f"zeroscript-extension v{ext_ver or '?'} matches bridge v{bridge.BRIDGE_VERSION}. Remember to click Reload (↻) in edge://extensions or chrome://extensions."
        if ver_match else f"Extension version ({ext_ver or 'missing'}) differs from bridge ({bridge.BRIDGE_VERSION}).",
    })

    # 3. StudioMCP.exe binary
    mcp_exe = bridge._current_studio_exe()
    checks.append({
        "id": "studiomcp",
        "title": "Roblox StudioMCP Binary",
        "status": "ok" if mcp_exe else "warn",
        "detail": str(mcp_exe) if mcp_exe else "StudioMCP.exe not found in default Roblox Versions directory.",
    })

    # 4. Port 13469 owner & Studio process
    proc_up = bridge._roblox_studio_app_running()
    owner = bridge._port_owner(bridge.STUDIO_MCP_PORT)
    if owner:
        pid, name, path = owner
        low_n = (name or "").lower()
        low_p = (path or "").lower()
        if "studiomcp" in low_n or "roblox" in low_n or "roblox" in low_p:
            checks.append({
                "id": "port13469",
                "title": f"Studio MCP Port ({bridge.STUDIO_MCP_PORT})",
                "status": "ok",
                "detail": f"Owned by {name} (PID {pid}). No port conflict detected.",
            })
        else:
            checks.append({
                "id": "port13469",
                "title": f"Studio MCP Port ({bridge.STUDIO_MCP_PORT})",
                "status": "fail",
                "detail": f"Conflict: port {bridge.STUDIO_MCP_PORT} is held by '{name}' (PID {pid}). Close that app or disable other Quick Connect clients.",
            })
    else:
        checks.append({
            "id": "port13469",
            "title": f"Studio MCP Port ({bridge.STUDIO_MCP_PORT})",
            "status": "warn",
            "detail": f"Port {bridge.STUDIO_MCP_PORT} is free (waiting for Studio / StudioMCP registration).",
        })

    # 5. Live Studio & Place status
    with _studio_lock:
        place = _studio_cache["place"]
        app_ok = _studio_cache["app"]
    tools_n = len(bridge.mgr.list_tools())
    if place is True and tools_n > 0:
        st_status = "ok"
        st_detail = f"Roblox Studio place attached and ready ({tools_n} live commands)."
    elif app_ok is True:
        st_status = "warn"
        st_detail = "Roblox Studio is connected, but no place is open."
    elif proc_up is True:
        st_status = "warn"
        st_detail = "Roblox Studio is running — open Assistant Settings > MCP Servers and toggle 'Enable Studio as MCP server'."
    else:
        st_status = "warn"
        st_detail = "Roblox Studio is not running yet."
    checks.append({
        "id": "studio",
        "title": "Roblox Studio Place Link",
        "status": st_status,
        "detail": st_detail,
    })

    # 6. Skills & Providers summary
    enabled_skills = sum(1 for sk in skills_manager.list_summary() if sk.get("enabled"))
    checks.append({
        "id": "skills",
        "title": "Agent Playbooks & Providers",
        "status": "ok" if enabled_skills > 0 else "warn",
        "detail": f"{enabled_skills} active skill playbook(s) synced across {len(AI_PROVIDERS)} AI providers.",
    })

    # 7. ZeroScript Toolkit summary
    mods_count = len(zeroscript_kit.list_modules())
    checks.append({
        "id": "toolkit",
        "title": "Luau 60-Gate Engine & Starter Modules",
        "status": "ok" if mods_count > 0 else "warn",
        "detail": f"{len(zeroscript_kit.GATES)} static gates, {mods_count} Luau modules, 12 genre style guides & {len(zeroscript_kit.memory_list())} memory record(s) ready.",
    })

    # 8. Built-in Blender 3D MCP
    bl = blender_mcp.get_status()
    checks.append({
        "id": "blender",
        "title": "Built-in Blender 3D MCP",
        "status": "ok" if bl.get("installed") else "warn",
        "detail": (
            f"{bl.get('version')} detected at {bl.get('path')} (headless .blend/.glb/.obj/.fbx export ready)."
            if bl.get("installed")
            else "Blender executable not detected yet — built-in pure-Python watertight .obj fallback generator is active."
        ),
    })

    # 9. Sculta 3D CAD Engine
    sc = sculta_engine.get_sculta_status()
    checks.append({
        "id": "sculta",
        "title": "Sculta 3D CAD Engine & MCP",
        "status": "ok",
        "detail": f"{sc.get('engine')} ready · {sc.get('templatesCount')} templates · exports GLB/OBJ/STL/SVG (budget {sc.get('robloxTriBudget')} tris).",
    })

    # 10. Animation Studio Engine
    checks.append({
        "id": "animation",
        "title": "Animation Studio Engine & MCP",
        "status": "ok",
        "detail": f"{len(animation_engine.ANIMATION_PRESETS)} procedural presets across R15/R6/Viewmodel/Quadruped · KeyframeSequence & zero-ID Motor6D compilers ready.",
    })

    # 11. Unlimited In-App AI Hub
    p_info = ai_router.get_providers_payload()
    ready_p = sum(1 for p in (p_info.get("providers") or []) if p.get("ready"))
    checks.append({
        "id": "ai_hub",
        "title": "Unlimited In-App AI Router",
        "status": "ok" if ready_p > 0 else "warn",
        "detail": f"{ready_p}/{len(p_info.get('providers') or [])} in-app AI providers ready (zero external browser required).",
    })

    return {
        "ok": True,
        "version": APP_VERSION,
        "ts": time.strftime("%H:%M:%S"),
        "checks": checks,
    }


def _build_status_payload(force_probe=False):
    if force_probe:
        _run_studio_probe_sync()
    else:
        _maybe_refresh_studio_async()

    with _studio_lock:
        st_snap = {
            "place": _studio_cache["place"],
            "app": _studio_cache["app"],
            "proc": _studio_cache["proc"],
            "placeName": (_studio_cache["placeName"] if _bridge_ready and
                          time.monotonic() - _studio_cache["ts"] < 12 else None),
        }

    servers = []
    for sid, client in bridge.mgr.clients.copy().items():
        servers.append({
            "id": sid,
            "alive": client.is_alive(),
            "tools": len(client.tools_cache or []),
            "command": client.command or "",
            "args": list(client.args or []),
            "startError": client.start_error,
            "lastExit": client.last_exit,
        })

    tools = []
    for t in bridge.mgr.list_tools():
        tools.append({
            "name": t.get("name", ""),
            "server": t.get("server", "roblox"),
            "description": (t.get("description") or "").split("\n")[0].strip(),
        })

    settings_obj = skills_manager.load_settings()
    d_cid = (settings_obj.get("discordClientId") or "").strip() or macos_extras.DEFAULT_DISCORD_CLIENT_ID
    return {
        "ok": True,
        "bridge": {
            "online": _bridge_ready,
            "host": bridge.HOST,
            "port": bridge.PORT,
            "clients": len(bridge.clients),
            "version": bridge.BRIDGE_VERSION,
            "extensionVersion": _read_manifest_version(),
            "uptime": max(0, int(time.time() - bridge.START_TIME)),
        },
        "studio": st_snap,
        "discord": {
            "enabled": settings_obj.get("discordRpc", True) is not False,
            "configured": bool(d_cid and d_cid.isdigit()),
            "connected": bool(_discord_rpc and _discord_rpc.connected),
        },
        "servers": servers,
        "tools": tools,
        "skills": skills_manager.list_summary(),
        "presets": skills_manager.list_presets(),
        "starterPrompts": skills_manager.BUILTIN_STARTER_PROMPTS,
        "activityStats": bridge.get_activity().get("stats", {}),
        "toolkit": {
            "gates": len(zeroscript_kit.GATES),
            "modules": len(zeroscript_kit.list_modules()),
            "genres": 12,
            "recovery": 12,
            "memoryCount": len(zeroscript_kit.memory_list()),
        },
        "providers": AI_PROVIDERS,
        "settings": settings_obj,
        "paths": {
            "root": HERE,
            "extension": EXT_DIR,
            "skills": skills_manager.SKILLS_DIR,
            "modules": os.path.join(HERE, "luau_modules"),
            "logs": bridge.LOGS_DIR,
        },
        "trayAvailable": HAS_PYQT6,
    }


def _find_app_browser():
    if sys.platform == "darwin":
        mac_apps = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            os.path.expanduser("~/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            os.path.expanduser("~/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ]
        for path in mac_apps:
            if os.path.isfile(path):
                return path
        return None
    candidates = [
        shutil.which("msedge"),
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        shutil.which("chrome"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("LocalAppData", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def open_app_window(url):
    browser = _find_app_browser()
    if browser:
        base_dir = (
            os.path.expanduser("~/Library/Application Support/ZeroScript")
            if sys.platform == "darwin"
            else (os.environ.get("LOCALAPPDATA") or HERE)
        )
        profile_dir = os.path.join(base_dir, "ZeroScriptAppProfile")
        os.makedirs(profile_dir, exist_ok=True)
        cmd = [
            browser,
            f"--app={url}",
            "--window-size=1360,860",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        try:
            subprocess.Popen(cmd, cwd=HERE)
            return True
        except Exception:
            pass
    try:
        webbrowser.open(url)
        return True
    except Exception:
        return False


def _open_folder(which):
    mapping = {
        "skills": skills_manager.SKILLS_DIR,
        "modules": os.path.join(HERE, "luau_modules"),
        "icons": os.path.join(HERE, "ui_icons"),
        "logs": bridge.LOGS_DIR,
        "extension": EXT_DIR,
        "audiolab": os.path.join(HERE, "audiolab"),
        "blender": blender_mcp.EXPORTS_DIR,
        "vault": asset_vault.GAME_ASSETS_DIR,
        "game_assets": asset_vault.GAME_ASSETS_DIR,
        "sculta": sculta_engine.EXPORTS_DIR,
        "animations": animation_engine.EXPORTS_DIR,
        "sessions": ai_router.SESSIONS_DIR,
        "root": HERE,
    }
    target = mapping.get(which)
    if not target:
        return False, f"unknown folder '{which}'"
    os.makedirs(target, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
        return True, None
    except Exception as e:
        return False, str(e)


def request_shutdown():
    _shutdown_requested.set()
    if _discord_rpc is not None:
        try:
            _discord_rpc.stop()
        except Exception:
            pass
    for c in list(bridge.mgr.clients.values()):
        try:
            c.stop()
        except Exception:
            pass
    if _http_server is not None:
        threading.Thread(target=_http_server.shutdown, daemon=True).start()


class AppHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return  # Keep logs clean

    def _send_bytes(self, code, data, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(code, body, "application/json; charset=utf-8")

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > 16 * 1024 * 1024:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8", errors="replace"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _serve_file(self, path):
        if not os.path.isfile(path):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        ctype, _ = mimetypes.guess_type(path)
        if path.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif path.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif path.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        elif path.endswith(".webp"):
            ctype = "image/webp"
        elif not ctype:
            ctype = "application/octet-stream"
        with open(path, "rb") as f:
            self._send_bytes(200, f.read(), ctype)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            return self._serve_file(os.path.join(UI_DIR, "index.html"))
        if path == "/styles.css":
            return self._serve_file(os.path.join(UI_DIR, "styles.css"))
        ui_assets = {"/logos.js": "logos.js",
                     "/sculta-studio.js": "sculta-studio.js",
                     "/animation-studio.js": "animation-studio.js",
                     "/brand.png": "brand.png", "/brand.svg": "brand.svg",
                     "/ui-font.woff2": "ui-font.woff2",
                     "/doomsday-background.webp": "doomsday-background.webp"}
        if path in ui_assets:
            return self._serve_file(os.path.join(UI_DIR, ui_assets[path]))
        if path.startswith("/exports/sculta/") or path.startswith("/exports/animations/"):
            rel = path.lstrip("/")
            if ".." in rel:
                return self._send_json(400, {"ok": False, "error": "invalid path"})
            return self._serve_file(os.path.join(HERE, *rel.split("/")))
        if path == "/app.js":
            return self._serve_file(os.path.join(UI_DIR, "app.js"))
        if path == "/vfx.js":
            return self._serve_file(os.path.join(UI_DIR, "vfx.js"))
        if path == "/icon.png":
            return self._serve_file(ICON_PATH)

        if path == "/api/status":
            return self._send_json(200, _build_status_payload(force_probe=False))

        if path == "/api/logs":
            with bridge.LOG_LOCK:
                logs_copy = list(bridge.LOG_BUFFER)
            return self._send_json(200, {"ok": True, "logs": logs_copy})

        if path == "/api/skills":
            return self._send_json(200, {"ok": True, "skills": skills_manager.list_skills(include_content=True)})

        if path == "/api/blender/status":
            return self._send_json(200, blender_mcp.get_status())

        if path == "/api/blender/install/status":
            fn = getattr(blender_mcp, "get_install_state", None)
            return self._send_json(200, fn() if callable(fn) else blender_mcp.get_status())

        if path == "/api/vault/status":
            return self._send_json(200, asset_vault.list_packs())

        if path == "/api/sculta/status":
            return self._send_json(200, sculta_engine.get_sculta_status())

        if path == "/api/sculta/templates":
            return self._send_json(200, {"ok": True, "templates": sculta_engine.list_templates()})

        if path == "/api/anim/presets":
            return self._send_json(200, {"ok": True, "presets": animation_engine.list_presets(), "rigs": animation_engine.list_rig_schemas()})

        if path == "/api/anim/clips":
            return self._send_json(200, {"ok": True, "clips": animation_engine.list_clips()})

        if path == "/api/chat/providers":
            return self._send_json(200, ai_router.get_providers_payload())

        if path == "/api/chat/sessions":
            return self._send_json(200, ai_router.handle_sessions_action({"action": "list"}))

        if path == "/api/chat/checkpoints":
            with _CHECKPOINTS_LOCK:
                rows = [{k: v for k, v in c.items() if k != "code"} for c in _CHECKPOINTS]
            return self._send_json(200, {"ok": True, "checkpoints": rows, "todos": _LATEST_TODOS})

        if path == "/api/audiolab/synth/presets":
            return self._send_json(200, {"ok": True, "presets": audiolab_synth.list_presets()})

        if path == "/api/swarm/status":
            return self._send_json(200, swarm_engine.get_status())

        if path == "/api/settings":
            return self._send_json(200, {"ok": True, "settings": skills_manager.load_settings()})

        if path == "/api/activity":
            return self._send_json(200, {"ok": True, **bridge.get_activity()})

        if path == "/api/diagnostics":
            return self._send_json(200, _build_diagnostics_payload())

        if path == "/api/auth/status":
            ap = os.path.join(HERE, "auth_profile.json")
            try:
                prof = json.load(open(ap, "r", encoding="utf-8"))
            except Exception:
                prof = {"signedIn": False, "provider": "", "name": "", "email": "", "picture": "", "clientId": ""}
            return self._send_json(200, {"ok": True, "profile": prof})

        if path == "/api/icons":
            cat_path = os.path.join(HERE, "ui_icons", "catalog.json")
            try:
                with open(cat_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                icons = data.get("icons") or []
                return self._send_json(200, {"ok": True, "total": len(icons), "icons": icons})
            except Exception:
                return self._send_json(200, {"ok": True, "total": 0, "icons": []})

        if path.startswith("/ui_icons/"):
            rel = path[len("/ui_icons/"):]
            if ".." in rel or rel.startswith("/"):
                return self._send_json(400, {"ok": False, "error": "invalid path"})
            return self._serve_file(os.path.join(HERE, "ui_icons", *rel.split("/")))

        if path == "/api/updater/check":
            # Self-contained v3.0 build: never auto-overwrite local modifications.
            return self._send_json(200, {
                "ok": True,
                "currentVersion": APP_VERSION,
                "latestVersion": APP_VERSION,
                "updateAvailable": False,
                "releaseName": f"ZeroScript Code v{APP_VERSION} (Opus 5.6 & Fable 5.2 Edition)",
                "htmlUrl": "",
            })

        if path == "/api/toolkit/summary":
            sg = zeroscript_kit.get_style_guide()
            bug = zeroscript_kit.diagnose_bug("")
            return self._send_json(200, {
                "ok": True,
                "gates": zeroscript_kit.list_gates(),
                "demoLuau": zeroscript_kit.DEMO_BUGGY_LUAU,
                "modules": zeroscript_kit.list_modules(include_code=True),
                "styles": sg.get("vocabulary") or {},
                "genres": sg.get("genres") or [],
                "antiSlop": sg.get("antiSlop") or "",
                "recovery": bug.get("recovery") or [],
                "apiNotes": bug.get("apiNotes") or [],
                "memory": zeroscript_kit.memory_list(include_superseded=False),
            })

        if path == "/api/toolkit/modules":
            qs = urlparse(self.path).query
            mid = ""
            for part in qs.split("&"):
                if part.startswith("id="):
                    mid = part[3:]
                    break
            if mid:
                m = zeroscript_kit.get_module(mid)
                if not m:
                    return self._send_json(404, {"ok": False, "error": f"module '{mid}' not found"})
                return self._send_json(200, {"ok": True, "module": m})
            return self._send_json(200, {"ok": True, "modules": zeroscript_kit.list_modules(include_code=True)})

        if path == "/api/toolkit/memory":
            return self._send_json(200, {"ok": True, "records": zeroscript_kit.memory_list(include_superseded=False)})

        return self._send_json(404, {"ok": False, "error": f"unknown route: {path}"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        body = self._read_json()

        if path == "/api/refresh":
            try:
                bridge.mgr.list_tools(True)
            except Exception as e:
                bridge.log(f"manual refresh error: {e}", "yl")
            _run_on_bridge_loop(bridge.broadcast_status(), timeout=8.0)
            return self._send_json(200, _build_status_payload(force_probe=True))

        if path == "/api/restart_mcp":
            sid = body.get("server")
            if sid is not None:
                if not isinstance(sid, str) or not sid.strip():
                    return self._send_json(400, {"ok": False, "error": "invalid server id"})
                sid = sid.strip()
            try:
                bridge.mgr.restart(sid)
                _run_on_bridge_loop(bridge.broadcast_status(), timeout=8.0)
                return self._send_json(200, {"ok": True, **_build_status_payload(force_probe=True)})
            except ValueError as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
            except Exception as e:
                return self._send_json(500, {"ok": False, "error": str(e)})

        if path == "/api/servers/add":
            sid = body.get("server_id") or body.get("id")
            command = body.get("command")
            raw_args = body.get("args")
            if isinstance(raw_args, str):
                try:
                    args = shlex.split(raw_args, posix=(sys.platform != "win32"))
                except Exception:
                    args = raw_args.split()
            elif isinstance(raw_args, list):
                args = [str(a) for a in raw_args]
            else:
                args = []
            env = body.get("env") if isinstance(body.get("env"), dict) else None
            ok, err = bridge.config_add_server(sid, command, args, env)
            if not ok:
                return self._send_json(400, {"ok": False, "error": err})
            bridge.reload_servers()
            _run_on_bridge_loop(bridge.broadcast_status(), timeout=8.0)
            return self._send_json(200, {"ok": True, **_build_status_payload(force_probe=False)})

        if path == "/api/servers/remove":
            sid = body.get("server_id") or body.get("id")
            ok, err = bridge.config_remove_server(sid)
            if not ok:
                return self._send_json(400, {"ok": False, "error": err})
            bridge.reload_servers()
            _run_on_bridge_loop(bridge.broadcast_status(), timeout=8.0)
            return self._send_json(200, {"ok": True, **_build_status_payload(force_probe=False)})

        if path == "/api/skills/save":
            ok, res = skills_manager.save_skill(body)
            if not ok:
                return self._send_json(400, {"ok": False, "error": res})
            bridge.log(f"skill saved: {res['id']} ({res['mode']}, enabled={res['enabled']})", "cy")
            _run_on_bridge_loop(bridge.broadcast_status(), timeout=6.0)
            return self._send_json(200, {"ok": True, "skill": res, "skills": skills_manager.list_skills(include_content=True)})

        if path == "/api/skills/toggle":
            sid = body.get("id") or body.get("skill_id")
            ok, res = skills_manager.toggle_skill(sid, enabled=body.get("enabled"), mode=body.get("mode"))
            if not ok:
                return self._send_json(404, {"ok": False, "error": res})
            bridge.log(f"skill updated: {res['id']} (enabled={res['enabled']}, mode={res['mode']})", "cy")
            _run_on_bridge_loop(bridge.broadcast_status(), timeout=6.0)
            return self._send_json(200, {"ok": True, "skill": res, "skills": skills_manager.list_skills(include_content=True)})

        if path == "/api/skills/delete":
            sid = body.get("id") or body.get("skill_id")
            ok, err = skills_manager.delete_skill(sid)
            if not ok:
                return self._send_json(400, {"ok": False, "error": err})
            bridge.log(f"skill deleted: {sid}", "yl")
            _run_on_bridge_loop(bridge.broadcast_status(), timeout=6.0)
            return self._send_json(200, {"ok": True, "skills": skills_manager.list_skills(include_content=True)})

        if path == "/api/skills/preset":
            pid = body.get("preset") or body.get("id")
            ok, res = skills_manager.apply_preset(pid)
            if not ok:
                return self._send_json(400, {"ok": False, "error": res})
            bridge.log(f"skill preset applied: {res['id']}", "cy")
            _run_on_bridge_loop(bridge.broadcast_status(), timeout=6.0)
            return self._send_json(200, {"ok": True, "preset": res, "skills": skills_manager.list_skills(include_content=True)})

        if path == "/api/activity/clear":
            return self._send_json(200, {"ok": True, **bridge.clear_activity()})

        if path == "/api/toolkit/audit":
            directory = (body.get("directory") or "").strip()
            if directory:
                res = zeroscript_kit.audit_directory(directory)
            else:
                res = zeroscript_kit.audit_code(
                    body.get("code") or "",
                    filename=body.get("filename") or "Script.luau",
                    context=body.get("context") or "unknown",
                )
            code_num = 200 if res.get("ok") else 400
            return self._send_json(code_num, res)

        if path == "/api/toolkit/route":
            res = zeroscript_kit.route_skills(body.get("query") or "", limit=body.get("limit") or 4)
            return self._send_json(200 if res.get("ok") else 400, res)

        if path == "/api/toolkit/module":
            m = zeroscript_kit.get_module(body.get("id") or body.get("module_id") or "")
            if not m:
                return self._send_json(404, {"ok": False, "error": "module not found"})
            return self._send_json(200, {"ok": True, "module": m})

        if path == "/api/toolkit/memory/save":
            ok, entry_or_err = zeroscript_kit.memory_put(
                key=body.get("key"),
                value=body.get("value"),
                kind=body.get("kind") or "decision",
                project=body.get("project") or "default",
                state=body.get("state") or "observed",
            )
            if not ok:
                return self._send_json(400, {"ok": False, "error": str(entry_or_err)})
            return self._send_json(200, {"ok": True, "record": entry_or_err, "records": zeroscript_kit.memory_list()})

        if path == "/api/toolkit/memory/delete":
            if body.get("clear"):
                zeroscript_kit.memory_clear()
                return self._send_json(200, {"ok": True, "records": []})
            ok, err = zeroscript_kit.memory_delete(body.get("id") or body.get("key"))
            if not ok:
                return self._send_json(404, {"ok": False, "error": err})
            return self._send_json(200, {"ok": True, "records": zeroscript_kit.memory_list()})

        if path == "/api/prompts/save":
            ok, res = skills_manager.save_custom_prompt(body)
            if not ok:
                return self._send_json(400, {"ok": False, "error": res})
            return self._send_json(200, {"ok": True, "customPrompts": res, "settings": skills_manager.load_settings()})

        if path == "/api/prompts/delete":
            pid = body.get("id")
            ok, res = skills_manager.delete_custom_prompt(pid)
            if not ok:
                return self._send_json(404, {"ok": False, "error": res})
            return self._send_json(200, {"ok": True, "customPrompts": res, "settings": skills_manager.load_settings()})

        if path == "/api/blender/status":
            return self._send_json(200, blender_mcp.get_status(body.get("path")))

        if path == "/api/blender/install/status":
            fn = getattr(blender_mcp, "get_install_state", None)
            return self._send_json(200, fn() if callable(fn) else blender_mcp.get_status())

        if path == "/api/vault/status":
            return self._send_json(200, asset_vault.list_packs())

        if path == "/api/vault/search":
            return self._send_json(200, asset_vault.search_assets(body.get("query", ""), body.get("pack"), body.get("limit", 48)))

        if path == "/api/vault/reindex":
            try:
                return self._send_json(200, asset_vault.rebuild_catalog())
            except Exception as e:
                return self._send_json(500, {"ok": False, "error": str(e)})

        if path == "/api/vault/insert":
            return self._send_json(200, _dispatch_unified_tool("vault_insert_asset", body))

        if path == "/api/blender/set_path":
            raw_path = str(body.get("path") or "").strip().strip('"')
            if raw_path and not os.path.isfile(raw_path):
                return self._send_json(400, {"ok": False, "error": f"Blender executable not found at: {raw_path}"})
            skills_manager.save_settings({"blenderPath": raw_path})
            return self._send_json(200, blender_mcp.get_status(raw_path or None))

        if path == "/api/blender/generate":
            res = blender_mcp.create_preset(
                str(body.get("preset") or "crate"),
                filename=body.get("filename") or None,
                fmt=str(body.get("format") or "glb"),
            )
            return self._send_json(200 if res.get("ok") else 400, res)

        if path == "/api/icons/data":
            import base64
            rel = str(body.get("path") or body.get("file") or "").lstrip("/\\")
            if not rel or ".." in rel or "/" in rel.replace("\\", "/") and not rel.replace("\\", "/").startswith("ui_icons/"):
                if ".." in rel or os.path.isabs(rel):
                    return self._send_json(400, {"ok": False, "error": "invalid icon path"})
            if rel.startswith("ui_icons/"):
                rel = rel[len("ui_icons/"):]
            fpath = os.path.abspath(os.path.join(HERE, "ui_icons", *rel.replace("\\", "/").split("/")))
            icons_root = os.path.abspath(os.path.join(HERE, "ui_icons"))
            if not fpath.startswith(icons_root + os.sep) or not os.path.isfile(fpath):
                return self._send_json(404, {"ok": False, "error": "icon not found"})
            ctype, _ = mimetypes.guess_type(fpath)
            with open(fpath, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            return self._send_json(200, {"ok": True, "dataUrl": f"data:{ctype or 'image/png'};base64,{b64}"})

        if path == "/api/auth/local":
            ap = os.path.join(HERE, "auth_profile.json")
            existing = {}
            try:
                existing = json.load(open(ap, "r", encoding="utf-8"))
            except Exception:
                pass
            prof = {
                "signedIn": True,
                "provider": "local",
                "name": str(body.get("name") or "Builder").strip() or "Builder",
                "email": str(body.get("email") or "").strip(),
                "picture": "",
                "clientId": existing.get("clientId", ""),
            }
            with open(ap, "w", encoding="utf-8") as f:
                json.dump(prof, f, indent=2)
            return self._send_json(200, {"ok": True, "profile": prof})

        if path == "/api/auth/logout":
            ap = os.path.join(HERE, "auth_profile.json")
            existing = {}
            try:
                existing = json.load(open(ap, "r", encoding="utf-8"))
            except Exception:
                pass
            prof = {"signedIn": False, "provider": "", "name": "", "email": "", "picture": "", "clientId": existing.get("clientId", "")}
            with open(ap, "w", encoding="utf-8") as f:
                json.dump(prof, f, indent=2)
            return self._send_json(200, {"ok": True, "profile": prof})

        if path == "/api/auth/google":
            webbrowser.open("https://accounts.google.com/ServiceLogin")
            return self._send_json(200, {"ok": True, "opened": True})

        if path == "/api/settings":
            old_gp = skills_manager.load_settings().get("globalPrompt", "")
            cfg = skills_manager.save_settings(body)
            if _discord_rpc is not None:
                _discord_rpc.notify()
            if cfg.get("globalPrompt", "") != old_gp:
                bridge.log("global prompt updated and synced to extensions", "cy")
                _run_on_bridge_loop(bridge.broadcast_status(), timeout=6.0)
            return self._send_json(200, {"ok": True, "settings": cfg})

        if path == "/api/chat/profiles":
            try:
                return self._send_json(200, ai_router.handle_providers_action(body))
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/chat/providers":
            try:
                return self._send_json(200, ai_router.handle_providers_action(body))
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/chat/sessions":
            try:
                return self._send_json(200, ai_router.handle_sessions_action(body))
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/chat/models":
            try:
                return self._send_json(200, ai_router.discover_models(body))
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/chat/turn":
            try:
                with _studio_lock:
                    st = {"place": _studio_cache["place"], "app": _studio_cache["app"], "placeName": _studio_cache.get("placeName")}
                tools_list = bridge.mgr.list_tools() if getattr(bridge, "mgr", None) else []
                mem = zeroscript_kit.memory_list(include_superseded=False)
                if not body.get("todos"):
                    body["todos"] = _LATEST_TODOS
                res = ai_router.execute_chat_turn(body, tools_list, st, memory_records=mem)
                return self._send_json(200 if res.get("ok") else 400, res)
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/chat/tool":
            name = str(body.get("name") or body.get("tool") or "").strip()
            args = body.get("arguments") if isinstance(body.get("arguments"), dict) else {}
            return self._send_json(200, _dispatch_unified_tool(name, args))

        if path == "/api/chat/rollback":
            cp_id = str(body.get("id") or "")
            with _CHECKPOINTS_LOCK:
                found = next((c for c in _CHECKPOINTS if c.get("id") == cp_id), None)
            if not found:
                return self._send_json(404, {"ok": False, "error": "Checkpoint not found"})
            return self._send_json(200, {"ok": True, "checkpoint": found})

        if path == "/api/sculta/eval":
            res = sculta_engine.evaluate_sculta(
                body.get("code") or "",
                name=body.get("name") or "sculta_model",
                strict=bool(body.get("strict", True)),
                formats=body.get("formats") or ["glb", "obj", "stl", "svg"],
            )
            return self._send_json(200 if res.get("ok") else 400, res)

        if path == "/api/sculta/push_studio":
            return self._send_json(200, _dispatch_unified_tool("sculta_push_studio", body))

        if path == "/api/ai/generate_sculta":
            prompt = str(body.get("prompt") or "").strip()
            name = str(body.get("name") or "ai_sculta_model").strip()
            if not prompt:
                return self._send_json(400, {"ok": False, "error": "Enter a 3D model description"})
            sys_res = ai_router.execute_chat_turn(
                {
                    "profileId": body.get("profileId") or "zs-unlimited",
                    "model": body.get("model") or "",
                    "mode": "ask",
                    "useTools": False,
                    "useSculta": True,
                    "reasoningLevel": "high",
                    "messages": [{
                        "role": "user",
                        "content": (
                            f"Write ONLY a valid Sculta-Pipe 3D script (inside one ```sculta code block) for: {prompt}\n"
                            "Use ONLY: units('studs'), box, cyl, cone, sphere, torus, ico, wedge, prism, | move, | rotate, | scale, "
                            "| mirror, | array_linear, | array_polar, | add, | cut, | intersect, | bevel(top_rim, r), | shell, | taper, | mat('name'). "
                            "Keep under 10,000 triangles and ground on z0=0."
                        ),
                    }],
                },
                [],
                {},
            )
            raw = str(sys_res.get("content") or "")
            import re as _re
            m = _re.search(r"```(?:sculta|python|pipe)?\s*([\s\S]*?)```", raw)
            code = (m.group(1) if m else raw).strip()
            if not sys_res.get("ok") or not code:
                return self._send_json(400, {"ok": False, "error": sys_res.get("error") or "AI returned no Sculta code"})
            ev = sculta_engine.evaluate_sculta(code, name=name, strict=True, formats=["glb", "obj", "stl", "svg"])
            return self._send_json(200, {"ok": bool(ev.get("ok")), "code": code, "eval": ev, "providerUsed": sys_res.get("providerName"), "error": ev.get("error")})

        if path == "/api/anim/generate":
            preset = str(body.get("presetId") or body.get("preset_id") or "heroic_idle")
            clip = animation_engine.generate_procedural_clip(preset, body)
            return self._send_json(200, {"ok": True, "clip": clip})

        if path == "/api/anim/save":
            try:
                rec = animation_engine.save_clip(body.get("clip") or body)
                return self._send_json(200, {"ok": True, "clip": rec, "clips": animation_engine.list_clips()})
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/anim/delete":
            ok = animation_engine.delete_clip(str(body.get("id") or ""))
            return self._send_json(200, {"ok": ok, "clips": animation_engine.list_clips()})

        if path == "/api/anim/compile":
            clip = body.get("clip") or {}
            mode = str(body.get("mode") or "motor6d_module").lower()
            code = animation_engine.compile_keyframe_sequence_luau(clip, spawn_preview=bool(body.get("spawnPreview", False))) if mode == "keyframe_sequence" else animation_engine.compile_procedural_motor6d_luau(clip)
            return self._send_json(200, {"ok": True, "mode": mode, "luau": code})

        if path == "/api/anim/push_studio":
            return self._send_json(200, _dispatch_unified_tool("anim_push_to_studio", body))

        if path == "/api/ai/generate_animation":
            prompt = str(body.get("prompt") or "").strip()
            rig = str(body.get("rig") or "R15")
            if not prompt:
                return self._send_json(400, {"ok": False, "error": "Enter an animation description"})
            sys_res = ai_router.execute_chat_turn(
                {
                    "profileId": body.get("profileId") or "zs-unlimited",
                    "model": body.get("model") or "",
                    "mode": "ask",
                    "useTools": False,
                    "useAnim": True,
                    "reasoningLevel": "high",
                    "messages": [{
                        "role": "user",
                        "content": (
                            f"Output ONLY a valid JSON object (inside one ```json block) for a Roblox {rig} animation clip: {prompt}\n"
                            "Schema: {\"name\":\"...\",\"rig\":\"" + rig + "\",\"duration\":1.0,\"fps\":30,\"loop\":false,\"priority\":\"Action\","
                            "\"keyframes\":[{\"time\":0.0,\"easing\":\"Cubic\",\"direction\":\"Out\",\"poses\":{\"Waist\":{\"pos\":[0,0,0],\"rot\":[0,0,0]},\"RightShoulder\":{\"pos\":[0,0,0],\"rot\":[45,0,0]}}}]}"
                        ),
                    }],
                },
                [],
                {},
            )
            import re as _re
            raw = str(sys_res.get("content") or "")
            m = _re.search(r"```json\s*([\s\S]*?)```", raw)
            txt = (m.group(1) if m else raw).strip()
            try:
                clip = json.loads(txt)
                if not isinstance(clip, dict) or not clip.get("keyframes"):
                    raise ValueError("Missing keyframes array")
                return self._send_json(200, {"ok": True, "clip": clip, "providerUsed": sys_res.get("providerName")})
            except Exception as exc:
                return self._send_json(400, {"ok": False, "error": f"Could not parse AI animation JSON: {exc}"})

        if path == "/api/audiolab/synth":
            try:
                res = audiolab_synth.generate_sfx(
                    preset=str(body.get("preset") or "sword_slash"),
                    duration=body.get("duration"),
                    pitch=float(body.get("pitch") or 1.0),
                    name=body.get("name"),
                )
                return self._send_json(200, res)
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/swarm/spawn":
            agent = swarm_engine.spawn_agent(
                name=body.get("name") or "",
                task=body.get("task") or "",
                role=body.get("role") or "scripter",
                provider_id=body.get("providerId") or "zs-unlimited",
                model=body.get("model") or "auto/best-free",
                reasoning=body.get("reasoning") or "high",
                max_steps=int(body.get("maxSteps") or 5),
                tool_executor=_dispatch_unified_tool,
                mcp_tools_fn=lambda: bridge.mgr.list_tools() if getattr(bridge, "mgr", None) else [],
                studio_state_fn=lambda: dict(_studio_cache),
            )
            return self._send_json(200, {"ok": True, "agent": agent, **swarm_engine.get_status()})

        if path == "/api/swarm/spawn_team":
            goal = str(body.get("goal") or "Build a polished playable Roblox vertical slice.").strip()
            pid = body.get("providerId") or "zs-unlimited"
            spawned = []
            for role, label in [("architect", "Architect (Opus 5.6)"), ("scripter", "Luau Scripter"), ("sculta_modeler", "Sculta 3D Modeler"), ("animator", "Animation Choreographer")]:
                spawned.append(swarm_engine.spawn_agent(
                    name=label, task=f"Goal: {goal}", role=role, provider_id=pid,
                    reasoning="high", max_steps=4, tool_executor=_dispatch_unified_tool,
                    mcp_tools_fn=lambda: bridge.mgr.list_tools() if getattr(bridge, "mgr", None) else [],
                    studio_state_fn=lambda: dict(_studio_cache),
                ))
            return self._send_json(200, {"ok": True, "spawned": spawned, **swarm_engine.get_status()})

        if path == "/api/swarm/stop":
            ok = swarm_engine.stop_agent(str(body.get("id") or ""))
            return self._send_json(200, {"ok": ok, **swarm_engine.get_status()})

        if path == "/api/swarm/clear":
            removed = swarm_engine.clear_finished()
            return self._send_json(200, {"ok": True, "removed": removed, **swarm_engine.get_status()})

        if path == "/api/window/open":
            settings_obj = skills_manager.load_settings()
            port = int(os.environ.get("ZS_APP_PORT") or settings_obj.get("appPort") or 17614)
            open_app_window(f"http://127.0.0.1:{port}")
            return self._send_json(200, {"ok": True})

        if path == "/api/toolkit/analyze":
            res = zeroscript_kit.audit_code(
                body.get("code") or "",
                filename=body.get("filename") or "Script.luau",
                context=body.get("context") or "unknown",
            )
            return self._send_json(200, res)

        if path == "/api/window":
            return self._send_json(200, {"ok": True, "maximized": False})

        if path == "/api/audiolab/config":
            settings_obj = skills_manager.load_settings()
            if body.get("action") == "save" or ("apiKey" in body and body.get("apiKey") is not None):
                settings_obj = skills_manager.save_settings({"elevenLabsApiKey": str(body.get("apiKey") or "").strip()})
            resolved = macos_extras.resolve_elevenlabs_key(HERE, settings_obj)
            return self._send_json(200, {
                "ok": True,
                "hasKey": bool(resolved),
                "maskedKey": macos_extras.mask_elevenlabs_key(resolved),
                "history": macos_extras._el_read_library(HERE),
                "outputDir": macos_extras._el_library_dir(HERE),
            })

        if path == "/api/audiolab/voices":
            try:
                settings_obj = skills_manager.load_settings()
                key = macos_extras.resolve_elevenlabs_key(HERE, settings_obj, body.get("apiKey"))
                return self._send_json(200, macos_extras.audiolab_voices_and_sub(key))
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/audiolab/generate":
            try:
                settings_obj = skills_manager.load_settings()
                key = macos_extras.resolve_elevenlabs_key(HERE, settings_obj, body.get("apiKey"))
                res = macos_extras.audiolab_generate(HERE, key, body)
                if _discord_rpc is not None:
                    _discord_rpc.notify(f"AudioLab {body.get('mode') or 'sfx'}")
                return self._send_json(200, res)
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/audiolab/read":
            import base64
            tid = body.get("id") or ""
            lib = macos_extras._el_read_library(HERE)
            item = next((x for x in lib if x.get("id") == tid), None)
            if not item:
                return self._send_json(404, {"ok": False, "error": "Audio item not found"})
            fname = item.get("fileName") or ""
            if "/" in fname or "\\" in fname or ".." in fname:
                return self._send_json(400, {"ok": False, "error": "Invalid filename"})
            fpath = os.path.join(macos_extras._el_library_dir(HERE), fname)
            if not os.path.isfile(fpath):
                return self._send_json(404, {"ok": False, "error": "Audio file missing on disk"})
            with open(fpath, "rb") as f:
                raw = f.read()
            return self._send_json(200, {"ok": True, "item": item, "audioBase64": base64.b64encode(raw).decode("ascii"), "mimeType": "audio/mpeg"})

        if path == "/api/audiolab/delete":
            tid = body.get("id") or ""
            lib = macos_extras._el_read_library(HERE)
            kept = []
            for x in lib:
                if x.get("id") == tid:
                    fname = x.get("fileName") or ""
                    if fname and "/" not in fname and "\\" not in fname and ".." not in fname:
                        try:
                            os.remove(os.path.join(macos_extras._el_library_dir(HERE), fname))
                        except Exception:
                            pass
                else:
                    kept.append(x)
            macos_extras._el_write_library(HERE, kept)
            return self._send_json(200, {"ok": True, "history": kept})

        if path == "/api/audiolab/open_folder":
            ok, err = _open_folder("audiolab")
            return self._send_json(200 if ok else 400, {"ok": ok, "error": err})

        if path == "/api/audiolab/import_studio":
            try:
                res = macos_extras.audiolab_import_studio(
                    HERE,
                    str(body.get("id") or ""),
                    bridge.mgr.call,
                    looped=bool(body.get("loop")),
                )
                return self._send_json(200, res)
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})

        if path == "/api/open_url":
            url = str(body.get("url") or "").strip()
            if not url.startswith("https://"):
                return self._send_json(400, {"ok": False, "error": "only https:// URLs are allowed"})
            try:
                webbrowser.open(url)
                return self._send_json(200, {"ok": True})
            except Exception as e:
                return self._send_json(500, {"ok": False, "error": str(e)})

        if path == "/api/open_folder":
            which = str(body.get("folder") or body.get("which") or "").strip().lower()
            ok, err = _open_folder(which)
            if not ok:
                return self._send_json(400, {"ok": False, "error": err})
            return self._send_json(200, {"ok": True})

        if path == "/api/quit":
            self._send_json(200, {"ok": True})
            request_shutdown()
            return

        return self._send_json(404, {"ok": False, "error": f"unknown route: {path}"})


class _SingleHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False


def create_http_server(host="127.0.0.1", port=17614):
    return _SingleHTTPServer((host, port), AppHandler)


_bridge_thread = None
_bridge_start_lock = threading.Lock()


def _start_bridge_thread():
    """Own one recoverable embedded bridge worker for either app launcher."""
    global _bridge_thread
    with _bridge_start_lock:
        if _bridge_thread is not None and _bridge_thread.is_alive():
            return

        def _worker():
            global _bridge_loop, _bridge_ready
            import socket
            while not _shutdown_requested.is_set():
                # Do not terminate or steal a standalone bridge's active session.
                with socket.socket() as probe:
                    probe.settimeout(0.5)
                    occupied = probe.connect_ex((bridge.HOST, bridge.PORT)) == 0
                if occupied:
                    _shutdown_requested.wait(2)
                    continue
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                _bridge_loop = loop
                def listening():
                    global _bridge_ready
                    _bridge_ready = True
                bridge.ON_LISTENING = listening
                try:
                    loop.run_until_complete(bridge.main())
                except Exception as exc:
                    bridge.log(f"embedded bridge retry: {exc}", "rd")
                finally:
                    _bridge_ready = False
                    for task in asyncio.all_tasks(loop):
                        task.cancel()
                    loop.run_until_complete(asyncio.gather(*asyncio.all_tasks(loop), return_exceptions=True))
                    loop.run_until_complete(loop.shutdown_asyncgens())
                    loop.close()
                    _bridge_loop = None
                _shutdown_requested.wait(2)

        _bridge_thread = threading.Thread(target=_worker, name="ZeroScript embedded bridge", daemon=True)
        _bridge_thread.start()


def _existing_instance_alive(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return bool(data and data.get("ok") and "bridge" in data)
    except Exception:
        return False


def _run_tray(app_url):
    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    icon = QIcon(ICON_PATH) if os.path.isfile(ICON_PATH) else QIcon()
    tray = QSystemTrayIcon(icon, qapp)
    tray.setToolTip(f"ZeroScript v{bridge.BRIDGE_VERSION} - Running")

    menu = QMenu()
    act_open = QAction("Open ZeroScript", menu)
    act_open.triggered.connect(lambda: open_app_window(app_url))
    menu.addAction(act_open)

    act_status = QAction("Status: Starting bridge...", menu)
    act_status.setEnabled(False)
    menu.addAction(act_status)

    menu.addSeparator()

    act_refresh = QAction("Refresh Connections", menu)
    act_refresh.triggered.connect(lambda: threading.Thread(
        target=lambda: (bridge.mgr.list_tools(True), _run_studio_probe_sync(), _run_on_bridge_loop(bridge.broadcast_status(), 6.0)),
        daemon=True,
    ).start())
    menu.addAction(act_refresh)

    act_restart = QAction("Restart Roblox MCP", menu)
    act_restart.triggered.connect(lambda: threading.Thread(
        target=lambda: (bridge.mgr.restart("roblox"), _run_studio_probe_sync(), _run_on_bridge_loop(bridge.broadcast_status(), 6.0)),
        daemon=True,
    ).start())
    menu.addAction(act_restart)

    act_ext = QAction("Open Extension Folder", menu)
    act_ext.triggered.connect(lambda: _open_folder("extension"))
    menu.addAction(act_ext)

    menu.addSeparator()

    act_quit = QAction("Quit ZeroScript", menu)
    act_quit.triggered.connect(lambda: (request_shutdown(), qapp.quit()))
    menu.addAction(act_quit)

    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: open_app_window(app_url)
                           if reason in (QSystemTrayIcon.ActivationReason.DoubleClick, QSystemTrayIcon.ActivationReason.Trigger)
                           else None)
    tray.show()

    def _sync_tray():
        if _shutdown_requested.is_set():
            qapp.quit()
            return
        with _studio_lock:
            place = _studio_cache["place"]
            app = _studio_cache["app"]
        total_tools = len(bridge.mgr.list_tools())
        if place is True:
            label = f"Studio ready ({total_tools} tools)"
        elif app is True:
            label = "Studio open (no place)"
        elif _bridge_ready:
            label = f"Bridge online ({total_tools} tools)"
        else:
            label = "Starting bridge..."
        act_status.setText(f"Status: {label}")
        tray.setToolTip(f"ZeroScript v{bridge.BRIDGE_VERSION} - {label}")

    timer = QTimer()
    timer.timeout.connect(_sync_tray)
    timer.start(1500)
    qapp.exec()


_INSTANCE_MUTEX = None


def _acquire_single_instance_mutex():
    global _INSTANCE_MUTEX
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.CreateMutexW(None, False, "Local\\ZeroScriptDesktopAppMutex")
        if handle and k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False
        _INSTANCE_MUTEX = handle
    except Exception:
        pass
    return True


def native_api_dispatch(path: str, body: dict | None = None) -> dict:
    """Stateless dispatch helper for Tauri ZeroScript.exe calling v3.0 Python routes."""
    body = body if isinstance(body, dict) else {}
    try:
        if path == "/api/sculta/status":
            return sculta_engine.get_sculta_status()
        if path == "/api/sculta/templates":
            return {"ok": True, "templates": sculta_engine.list_templates()}
        if path == "/api/sculta/eval":
            return sculta_engine.evaluate_sculta(
                body.get("code") or "",
                name=body.get("name") or "sculta_model",
                strict=bool(body.get("strict", True)),
                formats=body.get("formats") or ["glb", "obj", "stl", "svg"],
            )
        if path == "/api/anim/presets":
            return {"ok": True, "presets": animation_engine.list_presets(), "rigs": animation_engine.list_rig_schemas()}
        if path == "/api/anim/clips":
            return {"ok": True, "clips": animation_engine.list_clips()}
        if path == "/api/anim/generate":
            preset = str(body.get("presetId") or body.get("preset_id") or "heroic_idle")
            return {"ok": True, "clip": animation_engine.generate_procedural_clip(preset, body)}
        if path == "/api/anim/save":
            rec = animation_engine.save_clip(body.get("clip") or body)
            return {"ok": True, "clip": rec, "clips": animation_engine.list_clips()}
        if path == "/api/anim/delete":
            return {"ok": animation_engine.delete_clip(str(body.get("id") or "")), "clips": animation_engine.list_clips()}
        if path == "/api/anim/compile":
            clip = body.get("clip") or {}
            mode = str(body.get("mode") or "motor6d_module").lower()
            code = animation_engine.compile_keyframe_sequence_luau(clip, spawn_preview=bool(body.get("spawnPreview", False))) if mode == "keyframe_sequence" else animation_engine.compile_procedural_motor6d_luau(clip)
            return {"ok": True, "mode": mode, "luau": code}
        if path in ("/api/chat/providers", "/api/chat/profiles"):
            return ai_router.handle_providers_action(body) if body else ai_router.get_providers_payload()
        if path == "/api/chat/sessions":
            return ai_router.handle_sessions_action(body or {"action": "list"})
        if path == "/api/chat/models":
            return ai_router.discover_models(body)
        if path == "/api/chat/checkpoints":
            with _CHECKPOINTS_LOCK:
                rows = [{k: v for k, v in c.items() if k != "code"} for c in _CHECKPOINTS]
            return {"ok": True, "checkpoints": rows, "todos": _LATEST_TODOS}
        if path == "/api/chat/rollback":
            cp_id = str(body.get("id") or "")
            with _CHECKPOINTS_LOCK:
                found = next((c for c in _CHECKPOINTS if c.get("id") == cp_id), None)
            return {"ok": True, "checkpoint": found} if found else {"ok": False, "error": "Checkpoint not found"}
        if path == "/api/chat/turn":
            mem = zeroscript_kit.memory_list(include_superseded=False)
            return ai_router.execute_chat_turn(body, [], {}, memory_records=mem)
        if path == "/api/audiolab/synth/presets":
            return {"ok": True, "presets": audiolab_synth.list_presets()}
        if path == "/api/audiolab/synth":
            return audiolab_synth.generate_sfx(
                preset=str(body.get("preset") or "sword_slash"),
                duration=body.get("duration"),
                pitch=float(body.get("pitch") or 1.0),
                name=body.get("name"),
            )
        if path == "/api/swarm/status":
            return swarm_engine.get_status()
        if path == "/api/swarm/spawn":
            ag = swarm_engine.spawn_agent(
                name=body.get("name") or "", task=body.get("task") or "", role=body.get("role") or "scripter",
                provider_id=body.get("providerId") or "zs-unlimited", model=body.get("model") or "auto/best-free",
                reasoning=body.get("reasoning") or "high", max_steps=int(body.get("maxSteps") or 5),
                tool_executor=_dispatch_unified_tool, mcp_tools_fn=lambda: [], studio_state_fn=lambda: {},
            )
            return {"ok": True, "agent": ag, **swarm_engine.get_status()}
        if path == "/api/swarm/spawn_team":
            goal = str(body.get("goal") or "Build a polished playable Roblox vertical slice.").strip()
            pid = body.get("providerId") or "zs-unlimited"
            spawned = []
            for role, label in [("architect", "Architect (Opus 5.6)"), ("scripter", "Luau Scripter"), ("sculta_modeler", "Sculta 3D Modeler"), ("animator", "Animation Choreographer")]:
                spawned.append(swarm_engine.spawn_agent(
                    name=label, task=f"Goal: {goal}", role=role, provider_id=pid,
                    reasoning="high", max_steps=4, tool_executor=_dispatch_unified_tool,
                    mcp_tools_fn=lambda: [], studio_state_fn=lambda: {},
                ))
            return {"ok": True, "spawned": spawned, **swarm_engine.get_status()}
        if path == "/api/swarm/stop":
            return {"ok": swarm_engine.stop_agent(str(body.get("id") or "")), **swarm_engine.get_status()}
        if path == "/api/swarm/clear":
            return {"ok": True, "removed": swarm_engine.clear_finished(), **swarm_engine.get_status()}
        if path == "/api/ai/generate_sculta":
            prompt = str(body.get("prompt") or "").strip()
            name = str(body.get("name") or "ai_sculta_model").strip()
            if not prompt:
                return {"ok": False, "error": "Enter a 3D model description"}
            sys_res = ai_router.execute_chat_turn(
                {"profileId": body.get("profileId") or "zs-unlimited", "model": body.get("model") or "", "mode": "ask", "useTools": False, "useSculta": True, "reasoningLevel": "high",
                 "messages": [{"role": "user", "content": f"Write ONLY a valid Sculta-Pipe 3D script (inside one ```sculta code block) for: {prompt}\nUse ONLY: units('studs'), box, cyl, cone, sphere, torus, ico, wedge, prism, | move, | rotate, | scale, | mirror, | array_linear, | array_polar, | add, | cut, | intersect, | bevel(top_rim, r), | shell, | taper, | mat('name'). Keep under 10,000 triangles and ground on z0=0."}]},
                [], {},
            )
            import re as _re
            raw = str(sys_res.get("content") or "")
            m = _re.search(r"```(?:sculta|python|pipe)?\s*([\s\S]*?)```", raw)
            code = (m.group(1) if m else raw).strip()
            if not sys_res.get("ok") or not code:
                return {"ok": False, "error": sys_res.get("error") or "AI returned no Sculta code"}
            ev = sculta_engine.evaluate_sculta(code, name=name, strict=True, formats=["glb", "obj", "stl", "svg"])
            return {"ok": bool(ev.get("ok")), "code": code, "eval": ev, "providerUsed": sys_res.get("providerName"), "error": ev.get("error")}
        if path == "/api/ai/generate_animation":
            prompt = str(body.get("prompt") or "").strip()
            rig = str(body.get("rig") or "R15")
            if not prompt:
                return {"ok": False, "error": "Enter an animation description"}
            sys_res = ai_router.execute_chat_turn(
                {"profileId": body.get("profileId") or "zs-unlimited", "model": body.get("model") or "", "mode": "ask", "useTools": False, "useAnim": True, "reasoningLevel": "high",
                 "messages": [{"role": "user", "content": f"Output ONLY a valid JSON object (inside one ```json block) for a Roblox {rig} animation clip: {prompt}"}]},
                [], {},
            )
            import re as _re
            raw = str(sys_res.get("content") or "")
            m = _re.search(r"```json\s*([\s\S]*?)```", raw)
            clip = json.loads((m.group(1) if m else raw).strip())
            if not isinstance(clip, dict) or not clip.get("keyframes"):
                return {"ok": False, "error": "Missing keyframes array"}
            return {"ok": True, "clip": clip, "providerUsed": sys_res.get("providerName")}
        if path == "/api/vault/status":
            return asset_vault.list_packs()
        if path == "/api/vault/search":
            return asset_vault.search_assets(body.get("query", ""), body.get("pack"), body.get("limit", 48))
        if path == "/api/vault/reindex":
            return asset_vault.rebuild_catalog()
        if path == "/api/vault/insert":
            return _dispatch_unified_tool("vault_insert_asset", body)
        return {"ok": False, "error": f"Unknown API route: {path}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def main():
    global _http_server
    settings = skills_manager.load_settings()
    port = int(os.environ.get("ZS_APP_PORT") or settings.get("appPort") or 17614)
    app_url = f"http://127.0.0.1:{port}"

    if _existing_instance_alive(port) or not _acquire_single_instance_mutex():
        if "--no-window" not in sys.argv:
            open_app_window(app_url)
        return

    try:
        _http_server = create_http_server("127.0.0.1", port)
    except OSError:
        if _existing_instance_alive(port):
            if "--no-window" not in sys.argv:
                open_app_window(app_url)
            return
        raise

    _start_bridge_thread()
    threading.Thread(target=_http_server.serve_forever, daemon=True).start()
    global _discord_rpc
    _discord_rpc = macos_extras.DiscordRpcWorker(HERE, lambda: _build_status_payload(force_probe=False))
    threading.Thread(target=_discord_rpc.run_forever, name="ZeroScript Discord RPC", daemon=True).start()

    if settings.get("autoOpenWindow", True) and "--no-window" not in sys.argv:
        threading.Timer(0.35, lambda: open_app_window(app_url)).start()

    if HAS_PYQT6 and "--no-tray" not in sys.argv:
        _run_tray(app_url)
    else:
        try:
            while not _shutdown_requested.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            request_shutdown()


if __name__ == "__main__":
    main()
