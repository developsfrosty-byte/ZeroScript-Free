# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript v3.0 Unlimited In-App AI Failover Router, Tool Schema Builder & Session Store.

Supports 20 built-in strictly in-app providers:
  - Auto-Failover Unlimited Router (zero key)
  - Zero-key gateways (Kilo AI Free Gateway, Pollinations Free OpenAI, Puter in-app bridge)
  - Auto-detected local unlimited engines (Ollama, LM Studio, llama.cpp / Jan)
  - Free-tier & direct cloud providers (OpenRouter :free, Google AI Studio Gemini, Groq,
    Cerebras, Mistral Codestral, GitHub Models, NVIDIA NIM, SambaNova, HuggingFace Router,
    Chutes, Anthropic, DeepSeek, OpenAI)
"""
from __future__ import annotations

import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from typing import Any

import opus_fable_engine
import skills_manager

HERE = os.path.dirname(os.path.abspath(__file__))
PROVIDERS_CFG_PATH = os.path.join(HERE, "chat_config.json")
SESSIONS_DIR = os.path.join(HERE, "sessions")
SESSIONS_PATH = os.path.join(SESSIONS_DIR, "sessions.json")
_LOCK = threading.Lock()

BUILTIN_PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "zs-unlimited",
        "name": "Unlimited Auto-Router",
        "tier": "Unlimited ∞",
        "protocol": "auto",
        "requiresKey": False,
        "local": False,
        "baseUrl": "auto://pool",
        "fallbackUrls": [],
        "models": ["auto/best-free", "kilo-auto/free", "nvidia/nemotron-3-ultra-550b-a55b:free", "openai", "qwen-coder"],
        "defaultModel": "auto/best-free",
        "desc": "Pools healthy local engines + Kilo Free + Pollinations + configured free-tier keys with instant automatic failover.",
        "signupUrl": "",
        "badge": "∞",
        "color": "#10b981",
    },
    {
        "id": "kilo-free",
        "name": "Kilo AI Free Gateway",
        "tier": "Zero-Key Free",
        "protocol": "openai",
        "requiresKey": False,
        "local": False,
        "baseUrl": "https://ai-gateway.kilo.ai/api/v1",
        "fallbackUrls": ["https://api.kilo.ai/api/gateway"],
        "defaultKey": "unused",
        "models": [
            "kilo-auto/free",
            "nvidia/nemotron-3.5-lightning:free",
            "nvidia/nemotron-3-ultra-550b-a55b:free",
            "nvidia/nemotron-3.5-super-vl:free",
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
        ],
        "defaultModel": "kilo-auto/free",
        "desc": "Zero-API-key OpenAI-compatible gateway with auto-routing across frontier free models & 1M context Nemotron.",
        "signupUrl": "https://kilo.ai",
        "badge": "KL",
        "color": "#f59e0b",
    },
    {
        "id": "pollinations-free",
        "name": "Pollinations Free OpenAI",
        "tier": "Zero-Key Free",
        "protocol": "openai",
        "requiresKey": False,
        "local": False,
        "baseUrl": "https://text.pollinations.ai/openai",
        "fallbackUrls": ["https://gen.pollinations.ai/v1"],
        "modelsUrl": "https://text.pollinations.ai/models",
        "models": ["openai", "qwen-coder", "deepseek", "mistral", "gemini"],
        "defaultModel": "openai",
        "desc": "Public zero-barrier OpenAI-compatible text endpoint for instant prototyping & automatic fallback.",
        "signupUrl": "https://pollinations.ai",
        "badge": "PL",
        "color": "#a855f7",
    },
    {
        "id": "ollama-local",
        "name": "Ollama Local (Offline)",
        "tier": "Unlimited ∞",
        "protocol": "openai",
        "requiresKey": False,
        "local": True,
        "port": 11434,
        "baseUrl": "http://127.0.0.1:11434/v1",
        "modelsUrl": "http://127.0.0.1:11434/api/tags",
        "models": ["qwen2.5-coder:7b", "deepseek-r1:8b", "llama3.1:8b"],
        "defaultModel": "qwen2.5-coder:7b",
        "desc": "Run truly unlimited local coding models with zero rate limits, zero keys, and 100% privacy.",
        "signupUrl": "https://ollama.com",
        "badge": "OL",
        "color": "#e2e8f0",
    },
    {
        "id": "lmstudio-local",
        "name": "LM Studio Local (Offline)",
        "tier": "Unlimited ∞",
        "protocol": "openai",
        "requiresKey": False,
        "local": True,
        "port": 1234,
        "baseUrl": "http://127.0.0.1:1234/v1",
        "models": ["local-model"],
        "defaultModel": "local-model",
        "desc": "Auto-connects to LM Studio's local OpenAI server on port 1234 for unlimited offline inference.",
        "signupUrl": "https://lmstudio.ai",
        "badge": "LM",
        "color": "#38bdf8",
    },
    {
        "id": "llamacpp-local",
        "name": "llama.cpp / Jan Local",
        "tier": "Unlimited ∞",
        "protocol": "openai",
        "requiresKey": False,
        "local": True,
        "port": 8080,
        "baseUrl": "http://127.0.0.1:8080/v1",
        "models": ["local-model"],
        "defaultModel": "local-model",
        "desc": "Auto-connects to llama-server or Jan OpenAI-compatible server on port 8080.",
        "signupUrl": "https://jan.ai",
        "badge": "LC",
        "color": "#94a3b8",
    },
    {
        "id": "puter-inapp",
        "name": "Puter Serverless AI",
        "tier": "Zero-Key Bridge",
        "protocol": "puter",
        "requiresKey": False,
        "local": False,
        "baseUrl": "https://api.puter.com/puterai/openai/v1",
        "models": ["claude-sonnet-4-5", "gpt-4o", "deepseek-chat", "deepseek-reasoner", "gemini-2.5-flash"],
        "defaultModel": "claude-sonnet-4-5",
        "desc": "In-app Puter auth-token / serverless bridge exposing Claude, GPT, DeepSeek, and Gemini.",
        "signupUrl": "https://puter.com",
        "badge": "PT",
        "color": "#06b6d4",
    },
    {
        "id": "openrouter-free",
        "name": "OpenRouter (:free Pool)",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://openrouter.ai/api/v1",
        "models": ["openrouter/free", "deepseek/deepseek-r1:free", "qwen/qwen3-coder:free", "meta-llama/llama-4-maverick:free"],
        "defaultModel": "openrouter/free",
        "desc": "Single free key unlocks dozens of rotating :free open-weights coding & reasoning models.",
        "signupUrl": "https://openrouter.ai/keys",
        "badge": "OR",
        "color": "#6366f1",
    },
    {
        "id": "gemini-free",
        "name": "Google AI Studio (Gemini)",
        "tier": "Free Tier Key",
        "protocol": "gemini",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://generativelanguage.googleapis.com/v1beta",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
        "defaultModel": "gemini-2.5-flash",
        "desc": "Generous free Gemini API tier with large context window, vision, and native tool calling.",
        "signupUrl": "https://aistudio.google.com/apikey",
        "badge": "GM",
        "color": "#3b82f6",
    },
    {
        "id": "groq-free",
        "name": "Groq LPU Cloud",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://api.groq.com/openai/v1",
        "models": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "llama-3.3-70b-versatile"],
        "defaultModel": "openai/gpt-oss-120b",
        "desc": "Ultra-fast LPU inference with free developer tier (no credit card required).",
        "signupUrl": "https://console.groq.com/keys",
        "badge": "GQ",
        "color": "#f97316",
    },
    {
        "id": "cerebras-free",
        "name": "Cerebras Wafer-Scale",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://api.cerebras.ai/v1",
        "models": ["llama-3.3-70b", "qwen-3-32b", "gpt-oss-120b"],
        "defaultModel": "llama-3.3-70b",
        "desc": "Thousands of tokens/sec wafer-scale inference for rapid autonomous coding loops.",
        "signupUrl": "https://cloud.cerebras.ai",
        "badge": "CB",
        "color": "#ef4444",
    },
    {
        "id": "mistral-free",
        "name": "Mistral Codestral",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://api.mistral.ai/v1",
        "models": ["codestral-latest", "mistral-small-latest", "devstral-small-latest"],
        "defaultModel": "codestral-latest",
        "desc": "Mistral La Plateforme free experiment tier optimized for fast code synthesis.",
        "signupUrl": "https://console.mistral.ai",
        "badge": "MS",
        "color": "#fb923c",
    },
    {
        "id": "github-models",
        "name": "GitHub Models",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://models.inference.ai.azure.com",
        "models": ["gpt-4o-mini", "gpt-4o", "DeepSeek-R1", "Codestral-2501"],
        "defaultModel": "gpt-4o-mini",
        "desc": "Free daily inference with any GitHub Personal Access Token.",
        "signupUrl": "https://github.com/marketplace/models",
        "badge": "GH",
        "color": "#cbd5e1",
    },
    {
        "id": "nvidia-nim",
        "name": "NVIDIA NIM",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://integrate.api.nvidia.com/v1",
        "models": ["nvidia/llama-3.1-nemotron-ultra-253b-v1", "deepseek-ai/deepseek-r1", "qwen/qwen2.5-coder-32b-instruct"],
        "defaultModel": "nvidia/llama-3.1-nemotron-ultra-253b-v1",
        "desc": "Free developer credits on NVIDIA hosted frontier open-weights models.",
        "signupUrl": "https://build.nvidia.com",
        "badge": "NV",
        "color": "#84cc16",
    },
    {
        "id": "sambanova-free",
        "name": "SambaNova Cloud",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://api.sambanova.ai/v1",
        "models": ["DeepSeek-R1", "Meta-Llama-3.3-70B-Instruct", "Qwen2.5-Coder-32B-Instruct"],
        "defaultModel": "Meta-Llama-3.3-70B-Instruct",
        "desc": "High-speed RDU cloud inference with generous free developer tier.",
        "signupUrl": "https://cloud.sambanova.ai",
        "badge": "SN",
        "color": "#ec4899",
    },
    {
        "id": "huggingface-router",
        "name": "HuggingFace Router",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://router.huggingface.co/v1",
        "models": ["Qwen/Qwen2.5-Coder-32B-Instruct", "deepseek-ai/DeepSeek-V3"],
        "defaultModel": "Qwen/Qwen2.5-Coder-32B-Instruct",
        "desc": "Unified OpenAI-compatible router across HuggingFace open-weights providers.",
        "signupUrl": "https://huggingface.co/settings/tokens",
        "badge": "HF",
        "color": "#facc15",
    },
    {
        "id": "chutes-free",
        "name": "Chutes.ai Open Cloud",
        "tier": "Free Tier Key",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://llm.chutes.ai/v1",
        "models": ["deepseek-ai/DeepSeek-R1", "Qwen/Qwen3-Coder-480B-A35B-Instruct"],
        "defaultModel": "deepseek-ai/DeepSeek-R1",
        "desc": "Serverless Bittensor-backed open-weights LLM API.",
        "signupUrl": "https://chutes.ai",
        "badge": "CH",
        "color": "#14b8a6",
    },
    {
        "id": "anthropic-direct",
        "name": "Anthropic Direct",
        "tier": "Flagship API",
        "protocol": "anthropic",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://api.anthropic.com/v1",
        "models": ["claude-opus-4-6", "claude-sonnet-4-5", "claude-haiku-4-5"],
        "defaultModel": "claude-sonnet-4-5",
        "desc": "Direct Anthropic Claude API for flagship agentic coding & spatial reasoning.",
        "signupUrl": "https://console.anthropic.com",
        "badge": "CL",
        "color": "#d97757",
    },
    {
        "id": "deepseek-direct",
        "name": "DeepSeek Direct",
        "tier": "Low-Cost API",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://api.deepseek.com/v1",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "defaultModel": "deepseek-chat",
        "desc": "Direct DeepSeek coding & reasoning API.",
        "signupUrl": "https://platform.deepseek.com",
        "badge": "DS",
        "color": "#4f7cff",
    },
    {
        "id": "openai-direct",
        "name": "OpenAI Direct",
        "tier": "Flagship API",
        "protocol": "openai",
        "requiresKey": True,
        "local": False,
        "baseUrl": "https://api.openai.com/v1",
        "models": ["gpt-4.1", "gpt-4o", "o4-mini"],
        "defaultModel": "gpt-4.1",
        "desc": "Direct OpenAI GPT & reasoning model API.",
        "signupUrl": "https://platform.openai.com",
        "badge": "OA",
        "color": "#10a37f",
    },
]

_BUILTIN_BY_ID = {p["id"]: p for p in BUILTIN_PROVIDERS}


def _atomic_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _read_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _load_config() -> dict[str, Any]:
    cfg = _read_json(PROVIDERS_CFG_PATH, {})
    if not isinstance(cfg, dict):
        cfg = {}
    cfg.setdefault("profiles", [])
    cfg.setdefault("keys", {})
    cfg.setdefault("activeProfileId", "zs-unlimited")
    cfg.setdefault("activeModel", "auto/best-free")
    cfg.setdefault("failoverOrder", [])
    cfg.setdefault("studioEnabled", True)
    return cfg


def _probe_local_port(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex(("127.0.0.1", int(port))) == 0
    except Exception:
        return False


def get_providers_payload() -> dict[str, Any]:
    cfg = _load_config()
    keys = cfg.get("keys") or {}
    custom = cfg.get("profiles") or []
    out = []
    for bp in BUILTIN_PROVIDERS:
        item = dict(bp)
        saved_key = str(keys.get(bp["id"]) or "").strip()
        item["hasKey"] = bool(saved_key) or not bp.get("requiresKey", False)
        item["maskedKey"] = f"{saved_key[:4]}••••{saved_key[-4:]}" if len(saved_key) > 9 else ("••••" if saved_key else "")
        item["custom"] = False
        if bp.get("local") and bp.get("port"):
            item["online"] = _probe_local_port(bp["port"], 0.12)
        else:
            item["online"] = None
        item["ready"] = (item["online"] is True) if bp.get("local") else item["hasKey"]
        out.append(item)
    for cp in custom:
        if not isinstance(cp, dict) or not cp.get("id"):
            continue
        k = str(cp.get("apiKey") or "").strip()
        out.append({
            "id": cp["id"],
            "name": cp.get("name") or cp["id"],
            "tier": "Custom API",
            "protocol": cp.get("kind") or "openai",
            "requiresKey": False,
            "local": "127.0.0.1" in str(cp.get("baseUrl") or "") or "localhost" in str(cp.get("baseUrl") or ""),
            "baseUrl": cp.get("baseUrl") or "",
            "models": cp.get("models") or [],
            "defaultModel": cp.get("defaultModel") or ((cp.get("models") or [""])[0]),
            "desc": f"Custom {cp.get('kind') or 'openai'} endpoint.",
            "badge": "CS",
            "color": "#38bdf8",
            "hasKey": bool(k),
            "maskedKey": f"{k[:4]}••••{k[-4:]}" if len(k) > 9 else ("••••" if k else ""),
            "custom": True,
            "ready": True,
        })
    return {
        "ok": True,
        "providers": out,
        "activeProfileId": cfg.get("activeProfileId") or "zs-unlimited",
        "activeModel": cfg.get("activeModel") or "auto/best-free",
        "studioEnabled": cfg.get("studioEnabled", True) is not False,
        "failoverOrder": cfg.get("failoverOrder") or [],
    }


def handle_providers_action(body: dict[str, Any]) -> dict[str, Any]:
    action = str(body.get("action") or "get").lower()
    with _LOCK:
        cfg = _load_config()
        if action == "save_key":
            pid = str(body.get("providerId") or body.get("id") or "").strip()
            key = str(body.get("apiKey") or "").strip()
            if pid:
                cfg.setdefault("keys", {})[pid] = key
                _atomic_json(PROVIDERS_CFG_PATH, cfg)
        elif action == "save":
            p = body.get("profile") or {}
            name = str(p.get("name") or "Custom Provider").strip()
            base_url = str(p.get("baseUrl") or "").strip()
            if not base_url.startswith(("http://", "https://")):
                raise ValueError("Base URL must start with http:// or https://")
            models = [str(m).strip() for m in (p.get("models") or []) if str(m).strip()]
            if not models:
                models = ["gpt-4o-mini"]
            pid = str(p.get("id") or "").strip() or (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "custom")
            rec = {
                "id": pid,
                "name": name,
                "kind": str(p.get("kind") or "openai").strip(),
                "baseUrl": base_url,
                "apiKey": str(p.get("apiKey") or "").strip(),
                "models": models,
                "defaultModel": str(p.get("defaultModel") or models[0]).strip(),
            }
            profiles = [x for x in (cfg.get("profiles") or []) if x.get("id") != pid]
            profiles.append(rec)
            cfg["profiles"] = profiles
            cfg["activeProfileId"] = pid
            cfg["activeModel"] = rec["defaultModel"]
            _atomic_json(PROVIDERS_CFG_PATH, cfg)
        elif action == "delete":
            pid = str(body.get("id") or body.get("providerId") or "").strip()
            cfg["profiles"] = [x for x in (cfg.get("profiles") or []) if x.get("id") != pid]
            if pid in (cfg.get("keys") or {}):
                cfg["keys"].pop(pid, None)
            if cfg.get("activeProfileId") == pid:
                cfg["activeProfileId"] = "zs-unlimited"
                cfg["activeModel"] = "auto/best-free"
            _atomic_json(PROVIDERS_CFG_PATH, cfg)
        elif action == "select":
            cfg["activeProfileId"] = str(body.get("profileId") or "zs-unlimited")
            cfg["activeModel"] = str(body.get("model") or "auto/best-free")
            _atomic_json(PROVIDERS_CFG_PATH, cfg)
        elif action == "failover":
            order = body.get("order")
            if isinstance(order, list):
                cfg["failoverOrder"] = [str(x) for x in order if x]
                _atomic_json(PROVIDERS_CFG_PATH, cfg)
        elif action == "ping":
            pid = str(body.get("providerId") or body.get("id") or "").strip()
            return ping_provider(pid, cfg)
    return get_providers_payload()


def _http_req(method: str, url: str, headers: dict[str, str], body: dict[str, Any] | None = None, timeout: int = 45) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {
        "User-Agent": "ZeroScript-Code/3.0",
        "Accept": "application/json",
    }
    req_headers.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw)
            except Exception:
                return resp.status, {"_raw": raw}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"_raw": raw}


def ping_provider(pid: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or _load_config()
    bp = _BUILTIN_BY_ID.get(pid)
    if bp and bp.get("local") and bp.get("port"):
        t0 = time.time()
        ok = _probe_local_port(bp["port"], 0.4)
        return {"ok": ok, "providerId": pid, "latencyMs": int((time.time() - t0) * 1000), "detail": f"Port {bp['port']} {'listening' if ok else 'offline'}"}
    if pid == "zs-unlimited":
        return {"ok": True, "providerId": pid, "latencyMs": 1, "detail": "Auto-router pool ready (Kilo + Pollinations + Local + Configured Keys)"}
    if not bp:
        cp = next((x for x in (cfg.get("profiles") or []) if x.get("id") == pid), None)
        if not cp:
            return {"ok": False, "providerId": pid, "error": "Unknown provider"}
        base_url = cp.get("baseUrl") or ""
        key = cp.get("apiKey") or ""
    else:
        base_url = bp["baseUrl"]
        key = (cfg.get("keys") or {}).get(pid) or bp.get("defaultKey") or ""
    t0 = time.time()
    try:
        models_url = (bp.get("modelsUrl") if bp else None) or f"{base_url.rstrip('/')}/models"
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        st, _ = _http_req("GET", models_url, headers, None, timeout=8)
        return {"ok": 200 <= st < 400, "providerId": pid, "status": st, "latencyMs": int((time.time() - t0) * 1000), "detail": f"HTTP {st}"}
    except Exception as exc:
        return {"ok": False, "providerId": pid, "latencyMs": int((time.time() - t0) * 1000), "detail": str(exc)[:180]}


def discover_models(body: dict[str, Any]) -> dict[str, Any]:
    cfg = _load_config()
    pid = str(body.get("providerId") or body.get("profileId") or "").strip()
    bp = _BUILTIN_BY_ID.get(pid)
    if pid == "zs-unlimited":
        return {"ok": True, "models": list(_BUILTIN_BY_ID["zs-unlimited"]["models"])}
    base_url = str(body.get("baseUrl") or (bp["baseUrl"] if bp else "")).strip().rstrip("/")
    api_key = str(body.get("apiKey") or (cfg.get("keys") or {}).get(pid) or (bp.get("defaultKey") if bp else "") or "").strip()
    proto = str(body.get("kind") or (bp["protocol"] if bp else "openai")).lower()
    if bp and bp.get("local") and bp.get("port") and not _probe_local_port(bp["port"], 0.3):
        return {"ok": False, "error": f"{bp['name']} is not running on port {bp['port']}", "models": bp["models"]}
    url = (bp.get("modelsUrl") if bp else None) or f"{base_url}/models"
    headers = {}
    if proto == "anthropic":
        if api_key:
            headers["x-api-key"] = api_key
        headers["anthropic-version"] = "2023-06-01"
    elif proto == "gemini":
        if api_key:
            headers["x-goog-api-key"] = api_key
    elif api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        st, data = _http_req("GET", url, headers, None, timeout=15)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "models": list(bp["models"]) if bp else []}
    if not (200 <= st < 300):
        return {"ok": False, "error": f"HTTP {st}", "models": list(bp["models"]) if bp else []}

    found: list[str] = []
    if isinstance(data, list):
        for item in data:
            mid = item.get("name") or item.get("id") if isinstance(item, dict) else str(item)
            if mid:
                found.append(str(mid))
    elif isinstance(data, dict):
        if isinstance(data.get("data"), list):
            for item in data["data"]:
                if isinstance(item, dict) and item.get("id"):
                    found.append(str(item["id"]))
        elif isinstance(data.get("models"), list):
            for item in data["models"]:
                if isinstance(item, dict):
                    mid = str(item.get("name") or item.get("id") or "").removeprefix("models/")
                    if mid:
                        found.append(mid)
    if pid in ("openrouter-free", "kilo-free"):
        free_only = [m for m in found if ":free" in m or m.endswith("/free")]
        if free_only:
            found = free_only
    found = sorted(set(found))
    return {"ok": bool(found), "models": found or (list(bp["models"]) if bp else [])}


# ── Unified Tool Schema Builder (MCP + Internal Claude Code Tools) ───

INTERNAL_TOOLS: list[dict[str, Any]] = [
    {
        "name": "todo_write",
        "description": "Update the live Claude Code task checklist shown in the right inspector drawer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "status": {"type": "string", "enum": ["pending", "in_progress", "done"]},
                        },
                        "required": ["title", "status"],
                    },
                }
            },
            "required": ["todos"],
        },
    },
    {
        "name": "checkpoint_create",
        "description": "Save a rollback checkpoint snapshot of a script before making edits.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "label": {"type": "string"},
                "target": {"type": "string"},
                "code": {"type": "string"},
            },
            "required": ["label", "code"],
        },
    },
    {
        "name": "route_skills",
        "description": "Search and rank ZeroScript Opus 5.6 / Fable 5.2 skill playbooks for a topic.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "read_skill",
        "description": "Read the full markdown playbook for a specific ZeroScript skill id.",
        "inputSchema": {"type": "object", "properties": {"skill_id": {"type": "string"}}, "required": ["skill_id"]},
    },
    {
        "name": "audit_luau",
        "description": "Run the 60-gate static Luau security, leak, and quality auditor on Luau source code.",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string"}, "filename": {"type": "string"}, "context": {"type": "string"}},
            "required": ["code"],
        },
    },
    {
        "name": "list_luau_modules",
        "description": "List all 19 battle-tested Luau starter modules (TokenBucket, CleanupScope, CriticalSpring, etc.).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_luau_module",
        "description": "Fetch full source code of a starter Luau module by id.",
        "inputSchema": {"type": "object", "properties": {"module_id": {"type": "string"}}, "required": ["module_id"]},
    },
    {
        "name": "get_style_guide",
        "description": "Fetch genre visual/material/HUD anti-slop style tokens for a Roblox game genre.",
        "inputSchema": {"type": "object", "properties": {"genre": {"type": "string"}}},
    },
    {
        "name": "diagnose_bug",
        "description": "Look up Symptom -> Probe -> Repair -> Retest guide for a Roblox runtime error.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "memory_read",
        "description": "Read persisted project memory facts and architectural decisions.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "memory_write",
        "description": "Persist a non-secret architectural decision or project fact to memory.",
        "inputSchema": {
            "type": "object",
            "properties": {"key": {"type": "string"}, "value": {"type": "string"}},
            "required": ["key", "value"],
        },
    },
    {
        "name": "sculta_list_templates",
        "description": "List 12 built-in Sculta-Pipe 3D CAD templates for Roblox.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sculta_eval",
        "description": "Evaluate a declarative Sculta-Pipe 3D CAD script and export .glb/.obj/.stl/.svg blueprint.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "name": {"type": "string"},
                "strict": {"type": "boolean"},
            },
            "required": ["code"],
        },
    },
    {
        "name": "sculta_push_studio",
        "description": "Compile a Sculta-Pipe 3D model and spawn it directly into Workspace.ZeroScriptSculta in Roblox Studio.",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string"}, "name": {"type": "string"}},
            "required": ["code"],
        },
    },
    {
        "name": "anim_list_presets",
        "description": "List 16 Animation Studio procedural presets and supported rig types.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "anim_generate_procedural",
        "description": "Generate an R15/R6/Viewmodel/Quadruped animation clip JSON.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset_id": {"type": "string"},
                "rig_type": {"type": "string"},
                "duration": {"type": "number"},
                "intensity": {"type": "number"},
                "loop": {"type": "boolean"},
            },
            "required": ["preset_id"],
        },
    },
    {
        "name": "anim_compile_luau",
        "description": "Compile an animation clip JSON into Roblox KeyframeSequence or zero-ID Motor6D Luau.",
        "inputSchema": {
            "type": "object",
            "properties": {"clip": {"type": "object"}, "mode": {"type": "string"}},
            "required": ["clip"],
        },
    },
    {
        "name": "anim_push_to_studio",
        "description": "Push an animation clip into ReplicatedStorage.ZeroScriptAnimations in Roblox Studio.",
        "inputSchema": {
            "type": "object",
            "properties": {"clip": {"type": "object"}, "mode": {"type": "string"}},
            "required": ["clip"],
        },
    },
    {
        "name": "audiolab_synth_sfx",
        "description": "Synthesize a free offline procedural WAV game SFX clip (sword_slash, laser_pew, coin_pickup, explosion_boom, ui_click, ui_confirm, level_up_fanfare, hit_impact, jump_whoosh, magic_chime).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {"type": "string"},
                "duration": {"type": "number"},
                "pitch": {"type": "number"},
                "name": {"type": "string"},
            },
            "required": ["preset"],
        },
    },
]


def _sanitize_schema(node: Any) -> dict[str, Any]:
    if not isinstance(node, dict):
        return {"type": "string"}
    ty = node.get("type") or ("object" if "properties" in node else "string")
    out: dict[str, Any] = {"type": ty}
    if isinstance(node.get("description"), str):
        out["description"] = node["description"][:220]
    if isinstance(node.get("enum"), list):
        strs = [x for x in node["enum"] if isinstance(x, str)]
        if strs:
            out["enum"] = strs
    if ty == "object":
        props = node.get("properties") if isinstance(node.get("properties"), dict) else {}
        out["properties"] = {k: _sanitize_schema(v) for k, v in props.items()}
        if isinstance(node.get("required"), list):
            req = [x for x in node["required"] if isinstance(x, str)]
            if req:
                out["required"] = req
    elif ty == "array":
        out["items"] = _sanitize_schema(node.get("items"))
    return out


def build_agent_tools(mcp_tools: list[dict[str, Any]] | None, mode: str = "act", cap: int = 44) -> list[dict[str, Any]]:
    read_only = (mode or "act").lower() == "plan"
    combined: list[dict[str, Any]] = []
    seen: set[str] = set()

    # Priority order: key Roblox tools first, then internal Claude Code/Sculta/Anim tools
    prio_names = ("search_game_tree", "inspect_instance", "script_read", "multi_edit", "execute_luau", "get_console_output", "script_grep", "script_search", "screen_capture", "start_stop_play")
    mcp_sorted = sorted(mcp_tools or [], key=lambda t: (0 if t.get("name") in prio_names else 1, str(t.get("name") or "")))

    for t in mcp_sorted:
        name = str(t.get("name") or "").strip()
        if not name or name in seen:
            continue
        if read_only and name in ("execute_luau", "multi_edit", "insert_asset", "start_stop_play"):
            continue
        seen.add(name)
        desc = str(t.get("description") or "").splitlines()[0][:200] if t.get("description") else "Roblox Studio MCP tool"
        combined.append({"name": name, "description": desc, "parameters": _sanitize_schema(t.get("inputSchema"))})

    for t in INTERNAL_TOOLS:
        name = t["name"]
        if name in seen:
            continue
        if read_only and name in ("sculta_push_studio", "anim_push_to_studio", "audiolab_synth_sfx"):
            continue
        seen.add(name)
        combined.append({"name": name, "description": t["description"][:200], "parameters": _sanitize_schema(t["inputSchema"])})

    return combined[:cap]


# ── Thinking & Fallback Tool Call Extraction ─────────────────────────

def extract_thinking_and_text(raw: str) -> tuple[str, str]:
    text = (raw or "").replace("\r\n", "\n")
    thoughts: list[str] = []
    def _cap(m):
        thoughts.append(m.group(1).strip())
        return ""
    cleaned = re.sub(r"<thinking>([\s\S]*?)</thinking>", _cap, text, flags=re.IGNORECASE)
    cleaned = re.sub(r"<think>([\s\S]*?)</think>", _cap, cleaned, flags=re.IGNORECASE)
    return "\n\n".join(t for t in thoughts if t), cleaned.strip()


def extract_fallback_tool_calls(text: str) -> tuple[str, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    s = (text or "").replace("\r\n", "\n")

    def _add_tc(name: str, args: Any) -> None:
        if name and isinstance(name, str):
            calls.append({
                "id": f"fb_{int(time.time() * 1000)}_{len(calls)}",
                "name": name.strip(),
                "arguments": args if isinstance(args, dict) else {},
                "fromFallback": True,
            })

    # <tool_call>{...}</tool_call>
    for m in re.finditer(r"<tool_call>\s*(\{[\s\S]*?\})\s*</tool_call>", s, re.IGNORECASE):
        try:
            obj = json.loads(m.group(1))
            _add_tc(obj.get("name") or obj.get("command") or "", obj.get("arguments") or obj.get("params") or {})
        except Exception:
            pass
    s = re.sub(r"<tool_call>[\s\S]*?</tool_call>", "", s, flags=re.IGNORECASE).strip()

    # Nemotron <|tool_call|>
    for m in re.finditer(r"<\|tool_call\|>\s*<\|tool_name\|>(.*?)<\|tool_args\|>(.*?)<\|tool_call_end\|>", s, re.S):
        try:
            _add_tc(m.group(1).strip(), json.loads(m.group(2).strip() or "{}"))
        except Exception:
            _add_tc(m.group(1).strip(), {})
    s = re.sub(r"<\|tool_call\|>[\s\S]*?(?:<\|tool_call_end\|>|$)", "", s).strip()

    # Legacy ###LUA###
    if "###LUA###" in s and "###END_LUA###" in s:
        a = s.index("###LUA###")
        b = s.index("###END_LUA###", a + 9)
        code = s[a + 9:b].strip()
        _add_tc("execute_luau", {"code": code, "datamodel_type": "Edit"})
        s = (s[:a].rstrip() + "\n" + s[b + 13:].lstrip()).strip()

    return s.strip(), calls


# ── Candidate Chain & Failover Execution ─────────────────────────────

def _resolve_candidates(profile_id: str, model_override: str, cfg: dict[str, Any], has_images: bool) -> list[dict[str, Any]]:
    keys = cfg.get("keys") or {}
    custom_profiles = {p["id"]: p for p in (cfg.get("profiles") or []) if isinstance(p, dict) and p.get("id")}

    def entry_for(pid: str, model: str = "") -> list[dict[str, Any]]:
        if pid in custom_profiles:
            cp = custom_profiles[pid]
            m = model or cp.get("defaultModel") or ((cp.get("models") or [""])[0])
            return [{
                "providerId": pid, "name": cp.get("name") or pid,
                "protocol": cp.get("kind") or "openai",
                "baseUrl": cp.get("baseUrl") or "",
                "apiKey": cp.get("apiKey") or "",
                "model": m,
            }]
        bp = _BUILTIN_BY_ID.get(pid)
        if not bp or bp["protocol"] in ("auto", "puter"):
            return []
        key = str(keys.get(pid) or bp.get("defaultKey") or "").strip()
        if bp.get("requiresKey") and not key:
            return []
        if bp.get("local") and bp.get("port") and not _probe_local_port(bp["port"], 0.18):
            return []
        m = model if (model and model != "auto/best-free") else bp["defaultModel"]
        if has_images and pid == "kilo-free" and m == "kilo-auto/free":
            m = "nvidia/nemotron-3.5-super-vl:free"
        urls = [bp["baseUrl"]] + list(bp.get("fallbackUrls") or [])
        return [
            {
                "providerId": pid, "name": bp["name"], "protocol": bp["protocol"],
                "baseUrl": u, "apiKey": key, "model": m,
            }
            for u in urls
        ]

    if profile_id and profile_id not in ("zs-unlimited", "auto"):
        cands = entry_for(profile_id, model_override)
        # Append safe zero-key failover tail if primary fails
        for fb in ("kilo-free", "pollinations-free"):
            if fb != profile_id:
                cands.extend(entry_for(fb))
        return cands

    # Auto-router pool: Local unlimited -> Configured keys (fast/free) -> Kilo -> Pollinations
    order: list[str] = list(cfg.get("failoverOrder") or [])
    default_pool = [
        "ollama-local", "lmstudio-local", "llamacpp-local",
        "anthropic-direct", "gemini-free", "openrouter-free",
        "groq-free", "cerebras-free", "mistral-free",
        "github-models", "nvidia-nim", "sambanova-free",
        "deepseek-direct", "openai-direct",
        "kilo-free", "pollinations-free",
    ]
    seen: set[str] = set()
    cands: list[dict[str, Any]] = []
    for pid in order + default_pool:
        if pid in seen:
            continue
        seen.add(pid)
        cands.extend(entry_for(pid))
    return cands


def _call_candidate(
    cand: dict[str, Any],
    system_prompt: str,
    raw_messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    use_tools: bool,
) -> dict[str, Any]:
    proto = str(cand["protocol"]).lower()
    base_url = str(cand["baseUrl"]).rstrip("/")
    key = str(cand["apiKey"]).strip()
    model = str(cand["model"]).strip()

    if proto == "anthropic":
        url = base_url if base_url.endswith("/messages") else f"{base_url}/messages"
        headers = {"Content-Type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"}
        msg_list = []
        for m in raw_messages:
            role = m.get("role") or "user"
            if role == "tool":
                blk = {"type": "tool_result", "tool_use_id": m.get("toolCallId") or "tool_1", "content": str(m.get("content") or "")}
                if msg_list and msg_list[-1]["role"] == "user" and isinstance(msg_list[-1]["content"], list):
                    msg_list[-1]["content"].append(blk)
                else:
                    msg_list.append({"role": "user", "content": [blk]})
            elif role == "assistant":
                blocks = []
                if str(m.get("content") or "").strip():
                    blocks.append({"type": "text", "text": str(m["content"]).strip()})
                for tc in (m.get("toolCalls") or []):
                    blocks.append({"type": "tool_use", "id": tc.get("id") or "tool_1", "name": tc.get("name") or "", "input": tc.get("arguments") or {}})
                if blocks:
                    msg_list.append({"role": "assistant", "content": blocks})
            else:
                msg_list.append({"role": "user", "content": str(m.get("content") or "")})
        payload: dict[str, Any] = {"model": model, "max_tokens": 4096, "system": system_prompt, "messages": msg_list}
        if use_tools and tools:
            payload["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
        st, data = _http_req("POST", url, headers, payload, timeout=65)
        if not (200 <= st < 300):
            raise RuntimeError(f"HTTP {st}: {str(data)[:200]}")
        text_parts, tcs = [], []
        for blk in (data.get("content") or []):
            if blk.get("type") == "text":
                text_parts.append(blk.get("text") or "")
            elif blk.get("type") == "tool_use":
                tcs.append({"id": blk.get("id") or "tool_1", "name": blk.get("name") or "", "arguments": blk.get("input") or {}})
        raw_txt = "\n".join(text_parts)
        return {"raw": raw_txt, "toolCalls": tcs, "model": data.get("model") or model, "usage": data.get("usage") or {}}

    if proto == "gemini":
        m_clean = model.removeprefix("models/")
        url = f"{base_url}/models/{m_clean}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": key}
        contents = []
        for m in raw_messages:
            role = m.get("role") or "user"
            if role == "tool":
                part = {"functionResponse": {"name": m.get("name") or "tool", "response": {"result": str(m.get("content") or "")}}}
                if contents and contents[-1]["role"] == "user" and any("functionResponse" in p for p in contents[-1]["parts"]):
                    contents[-1]["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part]})
            elif role == "assistant":
                parts = []
                if str(m.get("content") or "").strip():
                    parts.append({"text": str(m["content"]).strip()})
                for tc in (m.get("toolCalls") or []):
                    parts.append({"functionCall": {"name": tc.get("name") or "", "args": tc.get("arguments") or {}}})
                if parts:
                    contents.append({"role": "model", "parts": parts})
            else:
                contents.append({"role": "user", "parts": [{"text": str(m.get("content") or "")}]})
        payload = {"systemInstruction": {"parts": [{"text": system_prompt}]}, "contents": contents}
        if use_tools and tools:
            payload["tools"] = [{"functionDeclarations": tools}]
        st, data = _http_req("POST", url, headers, payload, timeout=65)
        if not (200 <= st < 300):
            raise RuntimeError(f"HTTP {st}: {str(data)[:200]}")
        text_parts, tcs = [], []
        cands_out = data.get("candidates") or []
        parts = (((cands_out[0] if cands_out else {}).get("content") or {}).get("parts") or [])
        for p in parts:
            if isinstance(p.get("text"), str):
                text_parts.append(p["text"])
            if isinstance(p.get("functionCall"), dict) and p["functionCall"].get("name"):
                fc = p["functionCall"]
                tcs.append({"id": f"gem_{int(time.time() * 1000)}_{len(tcs)}", "name": fc["name"], "arguments": fc.get("args") or {}})
        return {"raw": "\n".join(text_parts), "toolCalls": tcs, "model": m_clean, "usage": data.get("usageMetadata") or {}}

    # OpenAI-compatible
    is_pollinations = "pollinations.ai" in base_url
    url = base_url if base_url.endswith("/chat/completions") else (base_url if is_pollinations and base_url.endswith("/openai") else f"{base_url}/chat/completions")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    msg_list = [{"role": "system", "content": system_prompt}]
    for m in raw_messages:
        role = m.get("role") or "user"
        txt = str(m.get("content") or "")
        if role == "tool":
            if m.get("fromFallback") or is_pollinations:
                msg_list.append({"role": "user", "content": f"Output of `{m.get('name') or 'tool'}`:\n{txt}"})
            else:
                msg_list.append({"role": "tool", "tool_call_id": str(m.get("toolCallId") or "call_1"), "content": txt})
        elif role == "assistant":
            ntc = [tc for tc in (m.get("toolCalls") or []) if not tc.get("fromFallback")]
            entry: dict[str, Any] = {"role": "assistant", "content": None if (not txt and ntc and not is_pollinations) else (txt or "Done.")}
            if ntc and not is_pollinations:
                entry["tool_calls"] = [
                    {"id": str(tc.get("id") or "call_1"), "type": "function", "function": {"name": str(tc.get("name") or ""), "arguments": json.dumps(tc.get("arguments") or {})}}
                    for tc in ntc
                ]
            msg_list.append(entry)
        else:
            imgs = m.get("images") if isinstance(m.get("images"), list) else []
            if imgs and not is_pollinations:
                parts = [{"type": "text", "text": txt or "Inspect this reference image."}]
                for u in imgs[:4]:
                    if isinstance(u, str) and u.startswith("data:image/"):
                        parts.append({"type": "image_url", "image_url": {"url": u}})
                msg_list.append({"role": "user", "content": parts})
            else:
                msg_list.append({"role": "user", "content": txt})

    payload = {"model": model, "messages": msg_list}
    if use_tools and tools and not is_pollinations:
        payload["tools"] = [{"type": "function", "function": t} for t in tools]
        payload["tool_choice"] = "auto"

    st, data = _http_req("POST", url, headers, payload, timeout=55)
    if st == 413 and "tools" in payload:
        payload.pop("tools", None)
        payload.pop("tool_choice", None)
        st, data = _http_req("POST", url, headers, payload, timeout=55)
    if not (200 <= st < 300):
        raise RuntimeError(f"HTTP {st}: {str(data)[:220]}")
    choice = ((data.get("choices") or [{}])[0]).get("message") or {}
    tcs = []
    for tc in (choice.get("tool_calls") or []):
        fn = tc.get("function") or {}
        if not fn.get("name"):
            continue
        raw_args = fn.get("arguments") or "{}"
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except Exception:
            args = {}
        tcs.append({"id": tc.get("id") or "call_1", "name": fn["name"], "arguments": args if isinstance(args, dict) else {}})
    return {"raw": str(choice.get("content") or ""), "toolCalls": tcs, "model": data.get("model") or model, "usage": data.get("usage") or {}}


def execute_chat_turn(
    body: dict[str, Any],
    mcp_tools: list[dict[str, Any]],
    studio_state: dict[str, Any],
    memory_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute one autonomous Opus 5.6 / Fable 5.2 AI turn with smart failover."""
    t0 = time.time()
    cfg = _load_config()
    settings = skills_manager.load_settings()
    raw_messages = [m for m in (body.get("messages") or []) if isinstance(m, dict)]
    last_user = next((str(m.get("content") or "") for m in reversed(raw_messages) if m.get("role") == "user"), "")
    has_images = any(bool(m.get("images")) for m in raw_messages)

    mode = str(body.get("mode") or "act").strip().lower()
    reasoning = str(body.get("reasoningLevel") or settings.get("reasoningLevel") or "medium").strip().lower()
    use_tools = body.get("useTools", True) is not False and mode != "ask"
    use_sculta = bool(body.get("useSculta"))
    use_anim = bool(body.get("useAnim"))
    use_blender = bool(body.get("useBlender")) or has_images
    active_todos = body.get("todos") if isinstance(body.get("todos"), list) else []

    routed_skills = opus_fable_engine.route_and_load_skills(
        last_user,
        history=raw_messages,
        mode=mode,
        use_sculta=use_sculta,
        use_anim=use_anim,
        use_blender=use_blender,
    )
    tools = build_agent_tools(mcp_tools, mode=mode)
    system_prompt = opus_fable_engine.compile_system_prompt(
        mode=mode,
        reasoning_level=reasoning,
        studio_state=studio_state,
        tools_list=tools if use_tools else [],
        routed_skills=routed_skills,
        memory_records=memory_records or [],
        global_prompt=settings.get("globalPrompt") or "",
        active_todos=active_todos,
        use_sculta=use_sculta,
        use_anim=use_anim,
        use_blender=use_blender,
    )

    profile_id = str(body.get("profileId") or cfg.get("activeProfileId") or "zs-unlimited").strip()
    model_req = str(body.get("model") or "").strip()
    candidates = _resolve_candidates(profile_id, model_req, cfg, has_images)
    if not candidates:
        return {
            "ok": False,
            "error": "No available AI providers. Add a free key in Unlimited AI Hub or start Ollama locally.",
            "routedSkills": [{"id": s["id"], "name": s["name"], "category": s["category"], "reason": s["reason"]} for s in routed_skills],
        }

    failover_chain: list[dict[str, Any]] = []
    last_err = ""
    for cand in candidates:
        ct0 = time.time()
        try:
            res = _call_candidate(cand, system_prompt, raw_messages, tools, use_tools)
            thinking, clean_text = extract_thinking_and_text(res["raw"])
            tool_calls = res["toolCalls"]
            if not tool_calls and use_tools:
                clean_text, fb_calls = extract_fallback_tool_calls(clean_text)
                tool_calls = fb_calls
            return {
                "ok": True,
                "content": clean_text,
                "thinking": thinking,
                "toolCalls": tool_calls,
                "providerUsed": cand["providerId"],
                "providerName": cand["name"],
                "modelUsed": res["model"],
                "usage": res["usage"],
                "latencyMs": int((time.time() - t0) * 1000),
                "failoverChain": failover_chain,
                "routedSkills": [{"id": s["id"], "name": s["name"], "category": s["category"], "reason": s["reason"]} for s in routed_skills],
            }
        except Exception as exc:
            last_err = f"{cand['name']} ({cand['model']}): {exc}"
            failover_chain.append({
                "provider": cand["providerId"],
                "model": cand["model"],
                "ms": int((time.time() - ct0) * 1000),
                "error": str(exc)[:140],
            })

    return {
        "ok": False,
        "error": f"All providers failed. Last error: {last_err}",
        "failoverChain": failover_chain,
        "routedSkills": [{"id": s["id"], "name": s["name"], "category": s["category"], "reason": s["reason"]} for s in routed_skills],
    }


# ── Persistent Claude Code Sessions & Script Checkpoints ─────────────

def _load_sessions_store() -> list[dict[str, Any]]:
    os.makedirs(SESSIONS_DIR, exist_ok=True)
    data = _read_json(SESSIONS_PATH, [])
    return data if isinstance(data, list) else []


def _save_sessions_store(items: list[dict[str, Any]]) -> None:
    _atomic_json(SESSIONS_PATH, items[:80])


def handle_sessions_action(body: dict[str, Any]) -> dict[str, Any]:
    action = str(body.get("action") or "list").lower()
    with _LOCK:
        items = _load_sessions_store()
        if action == "list":
            summary = [
                {
                    "id": s["id"],
                    "title": s.get("title") or "Untitled Session",
                    "pinned": bool(s.get("pinned", False)),
                    "mode": s.get("mode") or "act",
                    "messageCount": len(s.get("messages") or []),
                    "checkpointCount": len(s.get("checkpoints") or []),
                    "updatedAt": s.get("updatedAt") or 0,
                }
                for s in items
            ]
            summary.sort(key=lambda x: (0 if x["pinned"] else 1, -x["updatedAt"]))
            return {"ok": True, "sessions": summary}
        if action == "get":
            sid = str(body.get("id") or "")
            found = next((s for s in items if s.get("id") == sid), None)
            if not found:
                return {"ok": False, "error": "Session not found"}
            return {"ok": True, "session": found}
        if action == "save":
            sess = body.get("session") or {}
            sid = str(sess.get("id") or f"sess_{int(time.time() * 1000)}")
            rec = {
                "id": sid,
                "title": str(sess.get("title") or "New Session").strip()[:80],
                "pinned": bool(sess.get("pinned", False)),
                "mode": str(sess.get("mode") or "act"),
                "providerId": str(sess.get("providerId") or "zs-unlimited"),
                "model": str(sess.get("model") or "auto/best-free"),
                "todos": sess.get("todos") if isinstance(sess.get("todos"), list) else [],
                "checkpoints": sess.get("checkpoints") if isinstance(sess.get("checkpoints"), list) else [],
                "messages": sess.get("messages") if isinstance(sess.get("messages"), list) else [],
                "createdAt": int(sess.get("createdAt") or time.time()),
                "updatedAt": int(time.time()),
            }
            items = [s for s in items if s.get("id") != sid]
            items.insert(0, rec)
            _save_sessions_store(items)
            return {"ok": True, "session": rec}
        if action == "pin":
            sid = str(body.get("id") or "")
            for s in items:
                if s.get("id") == sid:
                    s["pinned"] = bool(body.get("pinned", not s.get("pinned", False)))
                    s["updatedAt"] = int(time.time())
                    _save_sessions_store(items)
                    return {"ok": True, "session": s}
            return {"ok": False, "error": "Session not found"}
        if action == "rename":
            sid = str(body.get("id") or "")
            title = str(body.get("title") or "").strip()[:80]
            for s in items:
                if s.get("id") == sid and title:
                    s["title"] = title
                    s["updatedAt"] = int(time.time())
                    _save_sessions_store(items)
                    return {"ok": True, "session": s}
            return {"ok": False, "error": "Session not found"}
        if action == "delete":
            sid = str(body.get("id") or "")
            kept = [s for s in items if s.get("id") != sid]
            _save_sessions_store(kept)
            return {"ok": True, "deleted": len(kept) != len(items)}
        return {"ok": False, "error": f"Unknown sessions action: {action}"}

