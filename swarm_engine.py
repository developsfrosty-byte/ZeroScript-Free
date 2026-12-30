# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Real In-App Multi-Agent Swarm Orchestrator.

Spawns real background Python worker threads that autonomously call ai_router +
unified Studio/Sculta/Animation/Audit tools and post live progress onto a shared board.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

import ai_router

_LOCK = threading.Lock()
_AGENTS: dict[str, dict[str, Any]] = {}
_BOARD: list[dict[str, Any]] = []
_SEQ = 1

ROLE_PRESETS: dict[str, dict[str, str]] = {
    "architect": {
        "title": "Architect (Opus 5.6)",
        "mode": "plan",
        "brief": "Analyze the goal, map out services/modules/remotes, persist key decisions with memory_write, and post a concise blueprint.",
    },
    "scripter": {
        "title": "Luau Scripter",
        "mode": "act",
        "brief": "Write clean --!strict server-authoritative Luau systems with explicit timeouts and run audit_luau on every script.",
    },
    "sculta_modeler": {
        "title": "Sculta 3D Modeler",
        "mode": "act",
        "brief": "Design crisp low-tri hard-surface 3D assets using Sculta-Pipe (sculta_eval) and verify Roblox 10k-tri budget compliance.",
    },
    "animator": {
        "title": "Animation Choreographer",
        "mode": "act",
        "brief": "Generate expressive R15/R6/Viewmodel animations via anim_generate_procedural and compile zero-ID Motor6D Luau modules.",
    },
    "qa_auditor": {
        "title": "60-Gate QA Auditor",
        "mode": "act",
        "brief": "Inspect scripts, run audit_luau, check memory/project state, and report high/medium risks with concrete fixes.",
    },
}


def _post_board(agent_id: str, agent_name: str, kind: str, text: str) -> None:
    with _LOCK:
        _BOARD.insert(0, {
            "id": f"msg_{int(time.time() * 1000)}_{len(_BOARD)}",
            "ts": time.strftime("%H:%M:%S"),
            "agentId": agent_id,
            "agentName": agent_name,
            "kind": kind,
            "text": str(text or "")[:1200],
        })
        if len(_BOARD) > 120:
            del _BOARD[120:]


def get_status() -> dict[str, Any]:
    with _LOCK:
        agents = [
            {k: v for k, v in a.items() if k != "_stop"}
            for a in _AGENTS.values()
        ]
        agents.sort(key=lambda x: -x.get("startedAt", 0))
        return {
            "ok": True,
            "roles": ROLE_PRESETS,
            "agents": agents,
            "board": list(_BOARD[:50]),
            "runningCount": sum(1 for a in agents if a["status"] == "running"),
        }


def spawn_agent(
    name: str,
    task: str,
    role: str = "scripter",
    provider_id: str = "zs-unlimited",
    model: str = "auto/best-free",
    reasoning: str = "high",
    max_steps: int = 5,
    tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    mcp_tools_fn: Callable[[], list[dict[str, Any]]] | None = None,
    studio_state_fn: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    global _SEQ
    with _LOCK:
        aid = f"worker_{_SEQ}"
        _SEQ += 1
        preset = ROLE_PRESETS.get(role, ROLE_PRESETS["scripter"])
        stop_ev = threading.Event()
        rec: dict[str, Any] = {
            "id": aid,
            "name": (name or preset["title"]).strip()[:48],
            "role": role,
            "mode": preset["mode"],
            "task": (task or preset["brief"]).strip()[:800],
            "providerId": provider_id or "zs-unlimited",
            "model": model or "auto/best-free",
            "reasoning": reasoning or "high",
            "status": "running",
            "step": 0,
            "maxSteps": max(1, min(8, int(max_steps or 5))),
            "lastOutput": "Initializing Opus 5.6 worker…",
            "toolsUsed": [],
            "startedAt": int(time.time()),
            "finishedAt": 0,
            "_stop": stop_ev,
        }
        _AGENTS[aid] = rec

    _post_board(aid, rec["name"], "start", f"Started task: {rec['task']}")

    def _run() -> None:
        msgs: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": f"[SWARM AGENT: {rec['name']}]\nRole directive: {preset['brief']}\n\nTask:\n{rec['task']}",
            }
        ]
        try:
            for step in range(1, rec["maxSteps"] + 1):
                if stop_ev.is_set():
                    with _LOCK:
                        rec["status"] = "stopped"
                        rec["lastOutput"] = "Stopped by user."
                    _post_board(aid, rec["name"], "stopped", "Worker stopped by user.")
                    return
                with _LOCK:
                    rec["step"] = step
                    rec["lastOutput"] = f"Thinking (step {step}/{rec['maxSteps']})…"

                mcp_tools = mcp_tools_fn() if mcp_tools_fn else []
                st_state = studio_state_fn() if studio_state_fn else {}
                res = ai_router.execute_chat_turn(
                    {
                        "profileId": rec["providerId"],
                        "model": rec["model"],
                        "mode": rec["mode"],
                        "reasoningLevel": rec["reasoning"],
                        "useTools": True,
                        "useSculta": role == "sculta_modeler",
                        "useAnim": role == "animator",
                        "messages": msgs,
                    },
                    mcp_tools,
                    st_state,
                )
                if not res.get("ok"):
                    with _LOCK:
                        rec["status"] = "error"
                        rec["lastOutput"] = str(res.get("error") or "Worker turn failed.")
                        rec["finishedAt"] = int(time.time())
                    _post_board(aid, rec["name"], "error", rec["lastOutput"])
                    return

                content = str(res.get("content") or "").strip()
                tcs = res.get("toolCalls") or []
                if content:
                    with _LOCK:
                        rec["lastOutput"] = content[:400]
                if not tcs:
                    with _LOCK:
                        rec["status"] = "done"
                        rec["lastOutput"] = content or "Completed task."
                        rec["finishedAt"] = int(time.time())
                    _post_board(aid, rec["name"], "done", rec["lastOutput"])
                    return

                msgs.append({"role": "assistant", "content": content, "toolCalls": tcs})
                for tc in tcs:
                    if stop_ev.is_set():
                        break
                    tname = str(tc.get("name") or "")
                    targs = tc.get("arguments") if isinstance(tc.get("arguments"), dict) else {}
                    tr = tool_executor(tname, targs) if tool_executor else {"ok": False, "error": "No tool executor"}
                    ok = bool(tr.get("ok"))
                    with _LOCK:
                        rec["toolsUsed"].append({"name": tname, "ok": ok})
                    _post_board(aid, rec["name"], "tool", f"{'✓' if ok else '✕'} {tname}")
                    msgs.append({
                        "role": "tool",
                        "toolCallId": tc.get("id") or f"call_{step}",
                        "name": tname,
                        "fromFallback": bool(tc.get("fromFallback")),
                        "content": f"{'OK' if ok else 'ERROR'}: {str(tr.get('text') or tr.get('error') or '')[:4000]}",
                    })
            with _LOCK:
                rec["status"] = "done"
                rec["finishedAt"] = int(time.time())
            _post_board(aid, rec["name"], "done", rec["lastOutput"])
        except Exception as exc:
            with _LOCK:
                rec["status"] = "error"
                rec["lastOutput"] = str(exc)[:300]
                rec["finishedAt"] = int(time.time())
            _post_board(aid, rec["name"], "error", rec["lastOutput"])

    th = threading.Thread(target=_run, name=f"Swarm-{aid}", daemon=True)
    th.start()
    return {k: v for k, v in rec.items() if k != "_stop"}


def stop_agent(agent_id: str) -> bool:
    with _LOCK:
        rec = _AGENTS.get(agent_id)
        if not rec:
            return False
        rec["_stop"].set()
        if rec["status"] == "running":
            rec["status"] = "stopped"
        return True


def clear_finished() -> int:
    with _LOCK:
        removed = 0
        for aid in list(_AGENTS.keys()):
            if _AGENTS[aid]["status"] != "running":
                del _AGENTS[aid]
                removed += 1
        if not _AGENTS:
            _BOARD.clear()
        return removed

