# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Animation Studio stdio MCP Server (JSON-RPC 2.0)."""
from __future__ import annotations

import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import animation_engine  # noqa: E402

TOOLS: list[dict[str, Any]] = [
    {
        "name": "anim_list_presets",
        "description": "List all 16 built-in procedural animation presets and supported rigs (R15, R6, Viewmodel, Quadruped).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "anim_generate_procedural",
        "description": "Generate a tuned R15/R6/Viewmodel/Quadruped animation clip JSON from a preset ID and parameters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset_id": {"type": "string", "description": "e.g. sword_combo_3hit, apex_sprint, parkour_slide, heroic_idle"},
                "rig_type": {"type": "string", "enum": ["R15", "R6", "Viewmodel", "Quadruped"]},
                "duration": {"type": "number"},
                "speed": {"type": "number"},
                "intensity": {"type": "number"},
                "overshoot": {"type": "number"},
                "loop": {"type": "boolean"},
                "priority": {"type": "string", "enum": ["Core", "Idle", "Movement", "Action", "Action2", "Action3", "Action4"]},
            },
            "required": ["preset_id"],
        },
    },
    {
        "name": "anim_compile_luau",
        "description": "Compile a clip JSON into Roblox Luau (either keyframe_sequence builder or zero-ID motor6d_module).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "clip": {"type": "object"},
                "mode": {"type": "string", "enum": ["keyframe_sequence", "motor6d_module"]},
                "spawn_preview": {"type": "boolean"},
            },
            "required": ["clip"],
        },
    },
    {
        "name": "anim_save_clip",
        "description": "Save a normalized animation clip to the local Animation Studio library and export a .luau file.",
        "inputSchema": {
            "type": "object",
            "properties": {"clip": {"type": "object"}},
            "required": ["clip"],
        },
    },
]


def _dispatch(name: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    if name == "anim_list_presets":
        return True, {"ok": True, "presets": animation_engine.list_presets(), "rigs": list(animation_engine.RIG_SCHEMAS.keys())}
    if name == "anim_generate_procedural":
        clip = animation_engine.generate_procedural_clip(args.get("preset_id", "heroic_idle"), args)
        return True, {"ok": True, "clip": clip}
    if name == "anim_compile_luau":
        clip = args.get("clip") or {}
        mode = str(args.get("mode") or "motor6d_module").lower()
        code = (
            animation_engine.compile_keyframe_sequence_luau(clip, spawn_preview=bool(args.get("spawn_preview", False)))
            if mode == "keyframe_sequence"
            else animation_engine.compile_procedural_motor6d_luau(clip)
        )
        return True, {"ok": True, "mode": mode, "luau": code}
    if name == "anim_save_clip":
        rec = animation_engine.save_clip(args.get("clip") or {})
        return True, {"ok": True, "clip": rec}
    return False, {"ok": False, "error": f"Unknown Animation tool: {name}"}


def _send(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    os.makedirs(animation_engine.EXPORTS_DIR, exist_ok=True)
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except Exception:
            continue
        mid = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            _send({
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "zeroscript-animation-studio", "version": "3.0.0"},
                },
            })
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            tname = str(params.get("name") or "")
            targs = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            try:
                ok, payload = _dispatch(tname, targs)
            except Exception as exc:
                ok, payload = False, {"ok": False, "error": str(exc)}
            _send({
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "isError": not ok,
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                },
            })
        elif method == "ping" and mid is not None:
            _send({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif mid is not None:
            _send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

