# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Sculta 3D CAD stdio MCP Server (JSON-RPC 2.0)."""
from __future__ import annotations

import json
import os
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import sculta_engine  # noqa: E402

TOOLS: list[dict[str, Any]] = [
    {
        "name": "sculta_status",
        "description": "Report Sculta 3D CAD engine status, available export formats, and Roblox triangle budget.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sculta_list_templates",
        "description": "List all 12 built-in Sculta-Pipe 3D Roblox model templates.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sculta_eval",
        "description": "Evaluate a declarative Sculta-Pipe 3D CAD script, validate geometry & Roblox 10k-tri budget, and export .glb/.obj/.stl/.svg blueprint.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Sculta-Pipe script source"},
                "name": {"type": "string", "description": "Output asset name"},
                "strict": {"type": "boolean", "description": "Enable strict manifold & budget checks"},
                "formats": {"type": "array", "items": {"type": "string"}, "description": "Formats: glb, obj, stl, svg"},
            },
            "required": ["code"],
        },
    },
    {
        "name": "sculta_inspect",
        "description": "Inspect metrics (vertices, triangles, dimensions, watertightness, budget) of a Sculta-Pipe script.",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
        },
    },
    {
        "name": "sculta_to_luau",
        "description": "Compile a Sculta-Pipe 3D script into a ready-to-run Roblox Studio execute_luau Model builder script.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string"},
                "name": {"type": "string"},
            },
            "required": ["code"],
        },
    },
]


def _dispatch(name: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    if name == "sculta_status":
        return True, sculta_engine.get_sculta_status()
    if name == "sculta_list_templates":
        return True, {"ok": True, "templates": sculta_engine.list_templates()}
    if name == "sculta_eval":
        res = sculta_engine.evaluate_sculta(
            args.get("code", ""),
            name=args.get("name", "sculta_model"),
            strict=bool(args.get("strict", True)),
            formats=args.get("formats") or ["glb", "obj", "stl", "svg"],
        )
        # Keep MCP text compact (omit huge preview vertex arrays)
        compact = {k: v for k, v in res.items() if k not in ("preview", "svg")}
        return bool(res.get("ok")), compact
    if name == "sculta_inspect":
        res = sculta_engine.evaluate_sculta(args.get("code", ""), name="inspect", strict=True, formats=[])
        return bool(res.get("ok")), {"ok": res.get("ok"), "metrics": res.get("metrics"), "error": res.get("error")}
    if name == "sculta_to_luau":
        res = sculta_engine.evaluate_sculta(args.get("code", ""), name=args.get("name", "sculta_model"), strict=False, formats=["glb"])
        return bool(res.get("ok")), {"ok": res.get("ok"), "luau": res.get("luau"), "exports": res.get("exports"), "metrics": res.get("metrics"), "error": res.get("error")}
    return False, {"ok": False, "error": f"Unknown Sculta tool: {name}"}


def _send(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    os.makedirs(sculta_engine.EXPORTS_DIR, exist_ok=True)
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
                    "serverInfo": {"name": "zeroscript-sculta-3d", "version": "3.0.0"},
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

