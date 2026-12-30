# SPDX-License-Identifier: GPL-3.0-or-later
"""Opus 5.6 & Fable 5.2 Skill Training, Dynamic Routing & System Prompt Compiler."""
from __future__ import annotations

import re
from typing import Any

import skills_manager

FLAGSHIP_OPUS = "claude-opus-5-6-autonomous-engineering"
FLAGSHIP_FABLE = "claude-fable-5-2-full-game-vibe-engine"
FLAGSHIP_SCULTA = "sculta-3d-cad-roblox-pipeline"
FLAGSHIP_ANIM = "animation-studio-motor6d-choreography"

MAX_TOTAL_SKILL_CHARS = 14000
MAX_SINGLE_SKILL_CHARS = 3600

DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    FLAGSHIP_FABLE: (
        "game", "create a", "make a", "build a", "prototype", "vertical slice",
        "simulator", "tycoon", "obby", "rpg", "horror", "battlegrounds", "arena",
        "shooter", "survival", "vibe", "from scratch", "full game", "clone",
    ),
    FLAGSHIP_SCULTA: (
        "sculta", "3d", "cad", "mesh", "model", "glb", "obj", "stl", "svg", "blueprint",
        "crate", "turret", "sword", "weapon", "tower", "castle", "arch", "pillar",
        "chest", "vehicle", "building", "prop", "hard-surface", "flange", "bevel", "cut",
    ),
    FLAGSHIP_ANIM: (
        "anim", "animation", "animate", "rig", "motor6d", "keyframe", "pose", "emote",
        "walk", "run", "sprint", "idle", "combo", "slash", "slam", "parry", "recoil",
        "jump", "flip", "slide", "dance", "roar", "viewmodel", "quadruped", "gait",
    ),
    "combat-vfx-gamefeel": ("combat", "sword", "hit", "damage", "combo", "parry", "block", "vfx", "hitbox", "knockback"),
    "ui-craftsmanship": ("ui", "hud", "gui", "menu", "shop", "inventory", "button", "frame", "modal", "hotbar", "screen"),
    "ui-reference-accessibility": ("mobile", "touch", "gamepad", "safe area", "responsive", "accessibility", "reference ui"),
    "security-datastore-trading": ("datastore", "save", "trade", "exploit", "anti-dupe", "receipt", "security", "remote", "validate"),
    "luau-architecture-networking": ("module", "service", "architecture", "remote", "network", "event", "strict", "refactor"),
    "npc-ai-pathfinding": ("npc", "boss", "enemy", "ai", "pathfind", "pathfinding", "chase", "fsm", "patrol"),
    "pets-quests-lobbies": ("pet", "quest", "hatch", "egg", "lobby", "matchmaking", "dialogue", "npc quest"),
    "lighting-atmosphere-audio": ("light", "lighting", "atmosphere", "fog", "bloom", "audio", "sound", "sfx", "music"),
    "economy-progression-loops": ("economy", "coin", "currency", "rebirth", "upgrade", "progression", "shop", "price"),
    "performance-optimization": ("lag", "fps", "optimize", "performance", "memory", "leak", "streaming", "pool"),
    "camera-movement-physics": ("camera", "dash", "parkour", "slide", "movement", "sprint", "fov", "shake", "spring"),
    "cutscenes-cinematics": ("cutscene", "cinematic", "spline", "letterbox", "intro", "camera pan"),
    "maps-biomes-atmosphere": ("map", "biome", "island", "forest", "cave", "dungeon", "city", "lobby map"),
}

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "into", "your", "have",
    "want", "make", "build", "create", "please", "need", "help", "can", "will",
    "about", "like", "just", "some", "also", "then", "them", "they", "what", "how",
}


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9_+-]{3,}", (text or "").lower())
    return {w for w in words if w not in STOPWORDS}


def _clip_content(text: str, limit: int = MAX_SINGLE_SKILL_CHARS) -> str:
    clean = (text or "").strip()
    if len(clean) <= limit:
        return clean
    return clean[:limit].rsplit("\n", 1)[0] + "\n... [truncated for context budget]"


def _score_skill(skill: dict[str, Any], query_low: str, q_tokens: set[str], routed_ids: set[str]) -> float:
    sid = skill["id"]
    score = 0.0
    if sid in routed_ids:
        score += 18.0
    if skill.get("mode") == "always" and skill.get("enabled", True):
        score += 10.0

    for kw in DOMAIN_KEYWORDS.get(sid, ()):
        if kw in query_low:
            score += 9.0 if " " in kw else 6.0

    meta_text = f"{sid.replace('-', ' ')} {skill.get('name', '')} {skill.get('category', '')} {skill.get('tagline', '')}".lower()
    m_tokens = _tokenize(meta_text)
    overlap = len(q_tokens & m_tokens)
    score += overlap * 3.5

    if overlap == 0 and sid not in DOMAIN_KEYWORDS:
        body_low = (skill.get("content") or "")[:1200].lower()
        for tok in q_tokens:
            if tok in body_low:
                score += 1.0
    return score


def route_and_load_skills(
    query: str,
    history: list[dict[str, Any]] | None = None,
    mode: str = "act",
    use_sculta: bool = False,
    use_anim: bool = False,
    use_blender: bool = False,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Select and load full playbook content for the current Opus 5.6 / Fable 5.2 turn."""
    ctx_parts = [query or ""]
    if history:
        for m in history[-4:]:
            if isinstance(m, dict) and m.get("role") == "user":
                ctx_parts.append(str(m.get("content") or "")[:400])
    combined = " ".join(ctx_parts).strip()
    query_low = combined.lower()
    q_tokens = _tokenize(combined)

    all_skills = [s for s in skills_manager.list_skills(include_content=True) if s.get("enabled", True)]
    by_id = {s["id"]: s for s in all_skills}

    # Pull optional external toolkit router suggestions
    routed_ids: set[str] = set()
    try:
        import zeroscript_kit
        res = zeroscript_kit.route_skills(combined[:500], limit=4)
        if res and res.get("ok"):
            for item in res.get("skills") or res.get("matches") or []:
                sid = item.get("id") if isinstance(item, dict) else str(item)
                if sid:
                    routed_ids.add(sid)
    except Exception:
        pass

    pinned_ids: list[str] = []
    if FLAGSHIP_OPUS in by_id:
        pinned_ids.append(FLAGSHIP_OPUS)
    if (mode or "").lower() in ("vibe", "build") or any(k in query_low for k in DOMAIN_KEYWORDS[FLAGSHIP_FABLE]):
        if FLAGSHIP_FABLE in by_id:
            pinned_ids.append(FLAGSHIP_FABLE)
    if use_sculta or any(k in query_low for k in DOMAIN_KEYWORDS[FLAGSHIP_SCULTA]):
        if FLAGSHIP_SCULTA in by_id:
            pinned_ids.append(FLAGSHIP_SCULTA)
    if use_anim or any(k in query_low for k in DOMAIN_KEYWORDS[FLAGSHIP_ANIM]):
        if FLAGSHIP_ANIM in by_id:
            pinned_ids.append(FLAGSHIP_ANIM)
    if use_blender and "blender-3d-roblox-builds" in by_id:
        pinned_ids.append("blender-3d-roblox-builds")

    scored: list[tuple[float, dict[str, Any]]] = []
    for sk in all_skills:
        if sk["id"] in pinned_ids:
            continue
        sc = _score_skill(sk, query_low, q_tokens, routed_ids)
        if sc > 0:
            scored.append((sc, sk))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["name"].lower()))

    selected: list[dict[str, Any]] = []
    used_chars = 0

    def add_skill(sk: dict[str, Any], reason: str, cap: int = MAX_SINGLE_SKILL_CHARS) -> None:
        nonlocal used_chars
        if len(selected) >= max(limit, len(pinned_ids)):
            if reason != "flagship":
                return
        remaining = MAX_TOTAL_SKILL_CHARS - used_chars
        if remaining < 300:
            return
        body = _clip_content(sk.get("content") or "", min(cap, remaining))
        used_chars += len(body)
        selected.append({
            "id": sk["id"],
            "name": sk["name"],
            "category": sk.get("category") or "Custom",
            "reason": reason,
            "chars": len(body),
            "content": body,
        })

    for pid in pinned_ids:
        add_skill(by_id[pid], "flagship", 3000)

    for sc, sk in scored:
        if len(selected) >= limit:
            break
        add_skill(sk, f"routed ({sc:.0f})", 2800)

    return selected


REASONING_DIRECTIVES = {
    "instant": "THINKING EFFORT: INSTANT — Execute directly with crisp, minimal tool steps and zero preamble.",
    "low": "THINKING EFFORT: LOW — Keep reasoning brief (1-2 lines inside <thinking>...</thinking> if helpful), then act cleanly.",
    "medium": "THINKING EFFORT: MEDIUM — Emit a short <thinking>...</thinking> checklist identifying existing state, target instances, and edge cases before editing.",
    "high": "THINKING EFFORT: HIGH — Use deep Opus 5.6 adaptive thinking inside <thinking>...</thinking>: trace data flow, replication boundaries, spatial math, failure modes, and verification steps before calling tools.",
    "max": "THINKING EFFORT: MAX — Exhaustive architectural analysis inside <thinking>...</thinking>: verify every coordinate invariant, security boundary, lifecycle cleanup, type annotation, and 60-gate audit check before and after every edit.",
}

MODE_DIRECTIVES = {
    "act": "MODE: ACT (Claude Code Autonomous) — Inspect, build, edit, run tools directly, verify with audit_luau, and confirm completion cleanly.",
    "build": "MODE: ACT (Claude Code Autonomous) — Inspect, build, edit, run tools directly, verify with audit_luau, and confirm completion cleanly.",
    "plan": "MODE: PLAN (Read-Only Architect) — Inspect Studio/project state freely with read tools, produce a sharp step-by-step architecture plan, and DO NOT mutate Studio instances or scripts until the user switches to ACT/VIBE.",
    "ask": "MODE: ASK (Direct Engineering Q&A) — Answer concisely with accurate Luau/Sculta/Animation guidance. Do not mutate Studio unless explicitly asked.",
    "vibe": "MODE: VIBE (Fable 5.2 Full-Game Creator) — Ship a cohesive, playable vertical slice end-to-end: Style Lock -> Core Server Loop -> Tactile Controller -> Sculta 3D Landmarks -> Animations -> Synth SFX -> Polished HUD -> 60-Gate Audit.",
}


def compile_system_prompt(
    mode: str = "act",
    reasoning_level: str = "medium",
    studio_state: dict[str, Any] | None = None,
    tools_list: list[dict[str, Any]] | None = None,
    routed_skills: list[dict[str, Any]] | None = None,
    memory_records: list[dict[str, Any]] | None = None,
    global_prompt: str = "",
    active_todos: list[dict[str, Any]] | None = None,
    use_sculta: bool = False,
    use_anim: bool = False,
    use_blender: bool = False,
) -> str:
    """Compile the full Opus 5.6 + Fable 5.2 system prompt for an in-app AI turn."""
    st = studio_state or {}
    place_ready = bool(st.get("place"))
    app_open = bool(st.get("app"))
    place_name = st.get("placeName") or ""
    n_tools = len(tools_list or [])
    m_key = (mode or "act").strip().lower()
    r_key = (reasoning_level or "medium").strip().lower()

    parts = [
        "You are **ZeroScript Code** — a strictly in-app Claude Code-style autonomous Roblox Studio IDE agent trained on **Claude Opus 5.6** engineering discipline and **Claude Fable 5.2** full-game rapid creation.",
        MODE_DIRECTIVES.get(m_key, MODE_DIRECTIVES["act"]),
        REASONING_DIRECTIVES.get(r_key, REASONING_DIRECTIVES["medium"]),
        (
            f"RUNTIME CONTEXT:\n"
            f"- Roblox Studio: {'CONNECTED (' + place_name + ')' if place_ready and place_name else ('CONNECTED' if place_ready else ('OPEN (no place loaded)' if app_open else 'NOT DETECTED — you can still write Luau, Sculta 3D models, Animations, Audio, and run 60-gate audits locally'))}\n"
            f"- Live Tools Available: {n_tools} (Roblox MCP + Sculta 3D CAD + Animation Studio + Blender 3D + AudioLab Synth + 60-Gate Luau Auditor + Todo/Checkpoints/Memory)"
        ),
        (
            "OPERATING DISCIPLINE (NON-NEGOTIABLE):\n"
            "1. Read before editing: inspect tree/scripts first (`search_game_tree`, `inspect_instance`, `script_read`).\n"
            "2. Call `todo_write` for 3+ step builds; call `checkpoint_create` before broad edits to existing scripts.\n"
            "3. Emit `--!strict` Luau, zero-trust server validation, `WaitForChild(name, 5)` timeouts, `CleanupScope` lifecycle cleanup, and exact stud grounding (`pos.Y = baseTopY + size.Y / 2`).\n"
            "4. Verify new/edited Luau with `audit_luau` (60-gate check) and inspect `get_console_output` when Studio is live.\n"
            "5. Use **Sculta-Pipe** (`sculta_eval` / `sculta_push_studio`) for crisp hard-surface 3D assets, **Animation Studio** (`anim_generate_procedural` / `anim_compile_luau` / `anim_push_to_studio`) for character/weapon motion, and `audiolab_synth_sfx` for instant free game audio.\n"
            "6. Never dump raw JSON tool payloads in prose. If native tool calling is unavailable, invoke a tool with `<tool_call>{\"name\":\"tool_name\",\"arguments\":{...}}</tool_call>`."
        ),
    ]

    if use_sculta:
        parts.append("PRIORITY TOOL FOCUS — SCULTA 3D CAD ACTIVE: Design crisp watertight Sculta-Pipe scripts (studs, <=10,000 tris), call `sculta_eval` to verify geometry & export GLB/OBJ/SVG, and push to Roblox Studio with `sculta_push_studio`.")
    if use_anim:
        parts.append("PRIORITY TOOL FOCUS — ANIMATION STUDIO ACTIVE: Generate expressive R15/R6/Viewmodel/Quadruped animations with `anim_generate_procedural`, compile zero-ID Motor6D or KeyframeSequence Luau via `anim_compile_luau`, and push with `anim_push_to_studio`.")
    if use_blender:
        parts.append("PRIORITY TOOL FOCUS — BLENDER 3D MODE ACTIVE: Inspect any attached reference image silhouette/colors carefully and use `blender_*` or `sculta_*` tools to generate Roblox-ready 3D meshes.")

    if active_todos:
        todo_lines = [f"- [{t.get('status', 'pending')}] {t.get('title', t.get('content', ''))}" for t in active_todos[:15] if isinstance(t, dict)]
        if todo_lines:
            parts.append("ACTIVE TODO CHECKLIST:\n" + "\n".join(todo_lines))

    if memory_records:
        mem_lines = [f"- **{r.get('key', '')}**: {str(r.get('value', ''))[:240]}" for r in memory_records[:16] if isinstance(r, dict)]
        if mem_lines:
            parts.append("PROJECT MEMORY (persisted facts):\n" + "\n".join(mem_lines))

    if routed_skills:
        skill_blocks = []
        for sk in routed_skills:
            skill_blocks.append(f"### Skill: {sk['name']} (`{sk['id']}` — {sk['reason']})\n{sk['content']}")
        parts.append("ACTIVE TRAINED PLAYBOOKS (follow these strictly):\n\n" + "\n\n".join(skill_blocks))

    if (global_prompt or "").strip():
        parts.append("USER GLOBAL INSTRUCTIONS:\n" + global_prompt.strip())

    return "\n\n".join(parts)

