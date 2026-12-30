# SPDX-License-Identifier: GPL-3.0-or-later
"""Comprehensive end-to-end verification suite for ZeroScript Code v3.0.0."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import app  # noqa: E402
import opus_fable_engine  # noqa: E402
import zeroscript_kit  # noqa: E402

PORT = 17699
BASE = f"http://127.0.0.1:{PORT}"


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path: str):
    with OPENER.open(f"{BASE}{path}", timeout=10) as r:
        return r.status, r.read()


def post(path: str, payload: dict):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"{BASE}{path}", data=data, headers={"Content-Type": "application/json"})
    with OPENER.open(req, timeout=15) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def test_mcp_stdio(script_name: str, tool_name: str, tool_args: dict):
    script = os.path.join(ROOT, script_name)
    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": tool_name, "arguments": tool_args}},
    ]
    inp = "\n".join(json.dumps(r) for r in reqs) + "\n"
    proc = subprocess.run([sys.executable, script], input=inp, text=True, capture_output=True, timeout=15)
    assert proc.returncode == 0, f"{script_name} exited {proc.returncode}: {proc.stderr}"
    lines = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
    assert len(lines) == 3, f"{script_name} expected 3 replies, got {len(lines)}"
    assert "serverInfo" in lines[0]["result"]
    assert len(lines[1]["result"]["tools"]) >= 4
    assert not lines[2]["result"]["isError"], f"{script_name} tool error: {lines[2]}"
    print(f"  [PASS] MCP stdio {script_name} ({len(lines[1]['result']['tools'])} tools)")


def main():
    srv = app.create_http_server("127.0.0.1", PORT)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        # 1. Static UI & views
        for route in ("/", "/styles.css", "/app.js", "/sculta-studio.js", "/animation-studio.js", "/icon.png"):
            code, raw = get(route)
            assert code == 200 and len(raw) > 100, f"Static route failed: {route}"
        html = get("/")[1].decode("utf-8")
        for vid in ("view-chat", "view-animation", "view-sculta", "view-workspace", "view-swarm", "view-skills", "view-toolkit", "view-audiolab", "view-connections"):
            assert f'id="{vid}"' in html, f"Missing view #{vid}"
        print("  [PASS] Static assets & all 9 UI views served cleanly")

        # 2. Status, diagnostics & 165+ skills
        _, st_raw = get("/api/status")
        st = json.loads(st_raw)
        skills_n = len(st["skills"])
        assert skills_n >= 164, f"Expected >=164 skills, got {skills_n}"
        _, dg_raw = get("/api/diagnostics")
        dg = json.loads(dg_raw)
        assert dg["version"] == "3.0.0"
        assert len(dg["checks"]) >= 11
        print(f"  [PASS] Status & Diagnostics OK ({skills_n} skills, {len(dg['checks'])} checks)")

        # 3. Opus 5.6 & Fable 5.2 skill routing
        routed = opus_fable_engine.route_and_load_skills(
            "Build a full katana combat game with a Sculta sci-fi turret arena and custom animations",
            mode="vibe",
            limit=6,
        )
        r_ids = {s["id"] for s in routed}
        assert "claude-opus-5-6-autonomous-engineering" in r_ids
        assert "claude-fable-5-2-full-game-vibe-engine" in r_ids
        assert "sculta-3d-cad-roblox-pipeline" in r_ids
        assert "animation-studio-motor6d-choreography" in r_ids
        prompt = opus_fable_engine.compile_system_prompt(mode="vibe", reasoning_level="max", routed_skills=routed)
        assert "Opus 5.6" in prompt and "Fable 5.2" in prompt and "Sculta-Pipe" in prompt
        print(f"  [PASS] Opus 5.6 + Fable 5.2 dynamic skill routing ({len(routed)} playbooks injected)")

        # 4. Sculta 3D CAD evaluation & GLB/OBJ/SVG exports
        _, tpl_raw = get("/api/sculta/templates")
        tpls = json.loads(tpl_raw)["templates"]
        assert len(tpls) == 12
        for tid in ("scifi_crate", "precision_flange", "blast_door", "greatsword"):
            tpl = next(t for t in tpls if t["id"] == tid)
            code, ev = post("/api/sculta/eval", {"code": tpl["code"], "name": f"test_{tid}", "strict": True, "formats": ["glb", "obj", "stl", "svg"]})
            assert code == 200 and ev["ok"], f"Sculta eval failed for {tid}: {ev}"
            m = ev["metrics"]
            assert m["triangles"] > 0 and m["triangles"] <= 10000
            glb_path = os.path.join(ROOT, *ev["exports"]["glb"].split("/"))
            with open(glb_path, "rb") as gf:
                assert gf.read(4) == b"glTF", f"Invalid GLB magic for {tid}"
            assert "<svg" in ev["svg"]
            assert "ZeroScriptSculta" in ev["luau"]
        print("  [PASS] Sculta 3D CAD templates evaluated, GLB magic & SVG blueprints verified")

        # 5. Animation Studio presets, generation, compilation & 60-gate Luau audit
        _, ap_raw = get("/api/anim/presets")
        presets = json.loads(ap_raw)["presets"]
        assert len(presets) == 16
        _, gen = post("/api/anim/generate", {"preset_id": "sword_combo_3hit", "rig_type": "R15", "intensity": 1.1})
        assert gen["ok"] and len(gen["clip"]["keyframes"]) >= 4
        for mode in ("motor6d_module", "keyframe_sequence"):
            _, cmp = post("/api/anim/compile", {"clip": gen["clip"], "mode": mode})
            assert cmp["ok"] and len(cmp["luau"]) > 200
            audit = zeroscript_kit.audit_code(cmp["luau"], filename=f"Anim_{mode}.luau", context="shared")
            assert audit["ok"] and audit["summary"]["high"] == 0, f"Anim {mode} high audit issues: {audit}"
        print("  [PASS] Animation Studio presets, generator, compilers & 60-gate audit (0 high issues)")

        # 6. Offline procedural WAV SFX synth
        _, sy = post("/api/audiolab/synth", {"preset": "sword_slash", "pitch": 1.1, "name": "verify_slash"})
        assert sy["ok"]
        wav_path = sy["path"]
        with open(wav_path, "rb") as wf:
            hdr = wf.read(12)
            assert hdr[:4] == b"RIFF" and hdr[8:12] == b"WAVE", f"Invalid WAV header: {hdr!r}"
        # Clean up test audio clip
        post("/api/audiolab/delete", {"id": sy["item"]["id"]})
        print("  [PASS] AudioLab offline WAV SFX synth verified & cleaned up")

        # 7. Providers (20 built-in) & Sessions CRUD
        _, pr_raw = get("/api/chat/providers")
        pr = json.loads(pr_raw)
        assert len(pr["providers"]) >= 20, f"Expected >=20 providers, got {len(pr['providers'])}"
        _, s_save = post("/api/chat/sessions", {"action": "save", "session": {"id": "test_verify_sess", "title": "Verify Session", "messages": [{"role": "user", "content": "hi"}]}})
        assert s_save["ok"]
        _, s_get = post("/api/chat/sessions", {"action": "get", "id": "test_verify_sess"})
        assert s_get["ok"] and s_get["session"]["title"] == "Verify Session"
        post("/api/chat/sessions", {"action": "delete", "id": "test_verify_sess"})
        print(f"  [PASS] Unlimited AI Hub ({len(pr['providers'])} providers) & persistent sessions CRUD OK")

        # 8. MCP stdio servers
        test_mcp_stdio("sculta_mcp.py", "sculta_status", {})
        test_mcp_stdio("animation_mcp.py", "anim_list_presets", {})

        print("\nALL VERIFICATION CHECKS PASSED!")
    finally:
        srv.shutdown()


if __name__ == "__main__":
    main()
