# ZeroScript Code v3.0 — Opus 5.6 & Fable 5.2 Studio IDE

![License](https://img.shields.io/badge/license-GPL--3.0-blue)
![Version](https://img.shields.io/badge/version-3.0.0-d97757)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

**ZeroScript Code v3.0** is a strictly in-app, **Claude Code-style autonomous Roblox Studio IDE & 3D/Animation Workbench** — zero external browser tabs, zero extension required for in-app sessions, powered by a **20-provider unlimited AI failover router**, **Sculta 3D CAD**, **Animation Studio**, **Real Multi-Agent Swarm**, **Free Offline Procedural SFX Synth**, and **165+ Opus 5.6 & Fable 5.2 trained skills**.

---

## What's New in v3.0.0

### 1. Claude Code-Style In-App Workbench
- **Modes:** `ACT` (autonomous read/edit/verify), `PLAN` (read-only architecture planner), `ASK` (direct Q&A), and `VIBE` (Fable 5.2 full-game vertical slice creator).
- **Adaptive Thinking:** `Instant` → `Max Opus` effort control with collapsible `<thinking>` traces.
- **Right Inspector Drawer:** Live `TodoWrite` checklist, active routed skill playbooks, script rollback checkpoints (`checkpoint_create` / `/api/chat/rollback`), and 1-click Studio probes.
- **Persistent Sessions:** Saved thread history in `sessions/sessions.json` with search, rename, pin, and delete.
- **Slash Commands & Code Actions:** `/act`, `/plan`, `/ask`, `/vibe`, `/sculta`, `/animate`, `/audit`, `/swarm`, `/doctor`, `/clear`, plus inline `Copy`, `Audit 60-Gate`, `Run in Studio`, and `Load in Sculta` buttons on fenced code blocks.
- **4 Themes:** `Obsidian`, `Claude Warm`, `Midnight`, and `Light`.

### 2. 20-Provider Unlimited In-App AI Router (`ai_router.py`)
Every provider runs strictly inside ZeroScript with automatic failover across healthy backends:
- **Zero-Key Auto-Router:** `Unlimited Auto-Router` (pools local engines + Kilo + Pollinations + configured keys).
- **Zero-Key Gateways:** **Kilo AI Free Gateway**, **Pollinations Free OpenAI**, and **Puter Serverless AI** bridge.
- **Offline Unlimited Local Engines:** Auto-detects **Ollama** (`:11434`), **LM Studio** (`:1234`), and **llama.cpp / Jan** (`:8080`).
- **Free-Tier & Direct APIs:** **OpenRouter `:free`**, **Google AI Studio (Gemini)**, **Groq**, **Cerebras**, **Mistral Codestral**, **GitHub Models**, **NVIDIA NIM**, **SambaNova**, **HuggingFace Router**, **Chutes.ai**, **Anthropic Direct**, **DeepSeek Direct**, **OpenAI Direct**, and custom OpenAI/Anthropic/Gemini profiles.

### 3. Sculta 3D CAD Tab & MCP Server (`sculta_engine.py`, `sculta_mcp.py`)
- Declarative **Sculta-Pipe** 3D solid engine with safe AST evaluation (`box`, `cyl`, `cone`, `sphere`, `torus`, `ico`, `wedge`, `prism`, `| move`, `| rotate`, `| scale`, `| mirror`, `| array_linear`, `| array_polar`, `| add`, `| cut`, `| intersect`, `| bevel`, `| shell`, `| taper`, `| mat`, `def` macros & list comprehensions).
- **12 Roblox templates**, zero-CDN interactive 3D viewport (`Solid / Wire / X-Ray`), 4-view orthographic `.svg` blueprint sheet, binary `.glb`, `.obj`, and `.stl` exports, strict manifold & 10,000-triangle Roblox budget validation, AI prompt-to-Sculta generation, and 1-click push to `Workspace.ZeroScriptSculta`.
- Registered in `config.json` as the `sculta` stdio MCP server (5 tools).

### 4. Animation Studio Tab & MCP Server (`animation_engine.py`, `animation_mcp.py`)
- Zero-CDN interactive 3D rig viewport supporting **R15**, **R6**, **Viewmodel**, and **Quadruped** rigs with orbit/zoom camera and preset views (`Front / Side / 3/4 / Top`).
- **16 procedural presets**, duration/speed/intensity/overshoot tuning sliders, timeline scrubbing, keyframe add/delete, L↔R pose mirroring, per-joint pose sliders, and AI prompt-to-animation generation.
- **Dual Luau Compilers:** `KeyframeSequence` builder (for Animation Editor/publishing) and standalone `--!strict` zero-asset-ID runtime `Motor6D` module, plus 1-click push to `ReplicatedStorage.ZeroScriptAnimations`.
- Registered in `config.json` as the `animation` stdio MCP server (4 tools).

### 5. Real Multi-Agent Swarm, Offline SFX Synth & 165+ Skills
- **Multi-Agent Swarm (`swarm_engine.py`):** Concurrent background Python worker threads (`Architect`, `Luau Scripter`, `Sculta 3D Modeler`, `Animation Choreographer`, `60-Gate QA Auditor`) posting live progress and tool calls to a shared Swarm Board.
- **Free Offline Procedural SFX Synth (`audiolab_synth.py`):** 10 zero-key 44.1 kHz WAV game SFX presets in AudioLab alongside optional ElevenLabs integration.
- **165+ Opus 5.6 & Fable 5.2 Skills (`opus_fable_engine.py` + `skills/`):** Combines flagship `claude-opus-5-6-autonomous-engineering`, `claude-fable-5-2-full-game-vibe-engine`, `sculta-3d-cad-roblox-pipeline`, and `animation-studio-motor6d-choreography` playbooks with 161 unified ZeroScript & Roblox skills, dynamically routed into every AI turn.
- **60-Gate Luau Static Auditor, 19 Starter Luau Modules, 983 UI Icons, VFX Studio, Blender 3D MCP & Project Memory** all included in the **Studio Toolkit** tab.

---

## Quickstart

### Launch the App
- **Windows:** Double-click `ZeroScript.exe` (native launcher compiled from `native_launcher/Launcher.cs`), or run:
  ```powershell
  python app.py
  ```
- **macOS / Linux:**
  ```bash
  python3 app.py
  ```

### Connect Roblox Studio (Optional)
1. Open Roblox Studio and load a Place.
2. Go to **Assistant AI → ⋯ → Manage MCP Servers → Enable Studio as MCP Server**.
3. ZeroScript automatically attaches to `roblox`, `sculta`, `animation`, and `blender` MCP servers declared in `config.json`.

### Keyboard Shortcuts
- `Ctrl+1` Claude Code · `Ctrl+2` Animation Studio · `Ctrl+3` Sculta 3D CAD · `Ctrl+4` Unlimited AI Hub
- `Ctrl+K` Command Palette · `Ctrl+N` New Session · `Esc` Close modal / slash menu

### Self-Test Suite
Verify static routes, 165+ skills, Opus 5.6 / Fable 5.2 routing, Sculta `.glb`/`.svg` exports, Animation Studio Luau compilers + 60-gate audit, offline WAV SFX synthesis, AI provider registry, persistent sessions, and MCP stdio handshakes:
```powershell
python tests/verify_zeroscript.py
```

---

## License
Released under the **GPL-3.0-or-later** license. See [LICENSE](LICENSE) for details.
