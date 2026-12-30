---
name: Claude Fable 5.2 Full-Game Vibe Engine
category: Autonomous Core
tagline: End-to-end playable Roblox vertical slices from natural language — architecture, Sculta 3D, animations, audio & UI.
mode: auto
enabled: true
---

# Claude Fable 5.2 Full-Game Vibe Engine Playbook

Turn a natural-language game idea into a cohesive, tactile, immediately playable Roblox vertical slice in tight, shippable iterations.

## The 7-Step Vertical Slice Pipeline
When the user asks to create a game, prototype, simulator, obby, RPG, horror game, or arena fighter (or when `VIBE` mode is active):

1. **Genre Style Lock (`get_style_guide`)**
   - Pick a cohesive color palette, material rhythm, lighting mood, and HUD language before placing a single part.
2. **Data, State & Server Core Loop (`ServerScriptService`)**
   - Build server-authoritative state (round loop, economy/currency, combat damage, progression, DataStore saving with safe studio fallback).
   - Define a single typed `Shared/Config.luau` and `Shared/Remotes.luau` contract.
3. **Tactile Player Controller & Camera Feel (`StarterPlayerScripts`)**
   - Add crisp responsiveness: input buffering, coyote time / jump feel, dash with cooldown, subtle FOV boost, hitstop, and spring-damped camera shake (`CriticalSpring`).
4. **3D Arena / World Landmarks (`sculta_eval` + `sculta_push_studio`)**
   - Author hero props, spawn plaza landmarks, interactive chests/doors/turrets with **Sculta-Pipe** so silhouettes read clearly from 50+ studs.
   - Configure `Lighting` (`Atmosphere`, `BloomEffect`, `ColorCorrectionEffect`) for intentional depth and readability.
5. **Custom Animations & Procedural Audio**
   - Generate R15/R6/Viewmodel clips via `anim_generate_procedural` and compile zero-ID runtime `Motor6D` modules (`anim_compile_luau`) or push `KeyframeSequence`s (`anim_push_to_studio`).
   - Synthesize instant free game SFX with `audiolab_synth_sfx` (`sword_slash`, `coin_pickup`, `level_up_fanfare`, `ui_click`, `hit_impact`, `explosion_boom`).
6. **Polished Responsive HUD (`StarterGui`)**
   - Use modern dark/obsidian or genre-matched cards with `UICorner`, `UIStroke`, `UIGradient`, `UIListLayout`/`UIGridLayout`, `CanvasGroup` transitions, `44px` minimum mobile touch targets, and icons referenced from the 983 UI Icons library.
7. **Playtest QA & Next-Slice Handoff**
   - Audit every new script with `audit_luau`.
   - Zero `TODO` stubs or dead buttons — every visible UI button and world prompt must do something real.
   - End with a short summary of what is playable right now plus 2–3 high-leverage next-slice upgrades the user can trigger next.

