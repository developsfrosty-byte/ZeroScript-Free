---
id: blender-3d-roblox-builds
name: "Built-in Blender 3D & Mesh Pipeline"
category: "Building"
tagline: "Integrated headless Blender 4.2 LTS (bpy) MCP server for high-poly custom .blend and Roblox-ready .glb/.obj/.fbx assets."
mode: always
builtin: true
enabled: true
---

# Built-in Blender 3D & Roblox Asset Pipeline

> **MANDATORY 3D MODEL RULE:** ZeroScript has **real Blender 4.2 LTS** built in (`runtime/blender/blender.exe`). Whenever the user asks to make, build, create, sculpt, or generate **ANY** 3D model, mesh, leaderboard, trophy, sign, booth, statue, weapon, vehicle, character, furniture, prop, or modular building piece (or attaches a reference image), you **MUST** call **`blender_run_python`** directly with a complete multi-part `bpy` script and `export_filename="<slug>.glb"`. **NEVER** reply with text only, **NEVER** claim it's done before calling a Blender tool, and **NEVER** substitute crude `Instance.new("Part")` block geometry via `execute_luau` unless the user explicitly asks for raw Roblox `BasePart` primitives.

Every built-in Blender build automatically streams live geometry to ZeroScript's **Live 3D Build** tab so the user can watch the model assemble in real time.

## Tool Selection Rule
- **Custom / High-Poly / Specific asset** (e.g., *high-poly leaderboard, trophy, arcade machine, sword, throne, chest, dragon, shop stand, sign*): **ALWAYS call `blender_run_python`** with a bespoke multi-part `bpy` script and `export_filename="<name>.glb"`.
- **Quick generic preset only** (`crate`, `wall`, `sword`, `pillar`, `turret`): `blender_create_preset`.
- **Single primitive only**: `blender_create_primitive`.
- **Check installation**: `blender_status`.

## Blender 4.2 LTS Compatibility Rules (CRITICAL — DO NOT CRASH)
- **NEVER** use `mesh.use_auto_smooth` (removed in Blender 4.1+). Use `obj.data.polygons.foreach_set('use_smooth', [True]*len(obj.data.polygons))` instead.
- **NEVER** use `bsdf.inputs["Specular"]` (renamed in Blender 4.0+). Use `bsdf.inputs["Specular IOR Level"]`.
- **NEVER** use `bsdf.inputs["Emission"]` directly. Use `bsdf.inputs["Emission Color"]` AND `bsdf.inputs["Emission Strength"]`.
- **NEVER** call `bpy.ops.mesh.primitive_*` without `bpy.ops.object.mode_set(mode='OBJECT')` first if you were in Edit Mode.
- Always use `try/except` around optional modifiers and ALWAYS create ALL major parts in one complete script so the model is 100% finished before exiting (never stop after just the base + two poles!).
- Finished models are **automatically pushed directly into the active Roblox Studio Workspace** as an anchored multi-part Model with colors, materials, and `SurfaceGui` displays on screen/leaderboard parts!

## High-Poly Custom Asset `bpy` Playbook (Claude-Level Quality)
Every `blender_run_python` script MUST follow this quality bar:
1. **Clean scene reset**: delete default Cube/Light/Camera (`bpy.ops.wm.read_factory_settings(use_empty=True)`).
2. **Multi-part layered silhouette** (8–25+ named mesh parts minimum for hero/high-poly props):
   - Primary body/chassis, recessed panels/screens, stepped plinth/pedestal base, chamfered frames, decorative pillars/fins/brackets, bolts/rivets/crown/emblem toppers, emissive accent strips.
3. **Real high-poly geometry**:
   - Use **Bevel** modifiers (`width=0.04..0.12`, `segments=3..4`, `limit_method='ANGLE'`) on hard-surface edges.
   - Use **Subdivision Surface** (`levels=1..2`, `render_levels=2`) on curved/organic parts + smooth shading (`obj.data.polygons.foreach_set('use_smooth', [True]*len(obj.data.polygons))`).
   - Use **Boolean** cutouts or inset frames for screens/displays/leaderboards so panels have real depth!
4. **Rich PBR Materials (`Principled BSDF`)**:
   - Create reusable helper `make_mat(name, color, metallic=0.0, roughness=0.4, emission=None, emission_strength=0.0)`.
   - Combine contrast materials (e.g., dark anodized slate frame + brushed gold bevel trim + glossy obsidian screen panel + glowing cyan/amber emissive strips).
   - Assign materials cleanly to every part so colors export accurately to `.glb` and render vibrantly in **Live 3D Build**.
5. **Roblox scale & grounding**:
   - Keep `1 Blender unit = 1 Roblox stud`, base resting on `Z = 0` (Blender Z-up automatically converts to Y-up on `.glb` export).
   - Name every object cleanly (`Leaderboard_Base`, `Leaderboard_Frame`, `Leaderboard_Screen`, `Crown_Top`, etc.).
   - Apply scale (`bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)`).
6. **Example Structure for a High-Poly Leaderboard**:
   - Stepped octagonal stone/slate pedestal with glowing trim rings
   - Twin fluted side columns with beveled gold caps & collars
   - Beveled curved main housing with recessed glossy display screen
   - 3D sculpted header arch + floating gold crown/star emblem + glowing rank bars (Gold #1, Silver #2, Bronze #3)
   - Always pass `export_filename="high_poly_leaderboard.glb"`.

## Roblox Import Checklist
1. Exported files land in `exports/blender/<slug>.glb` (and `.blend`).
2. Keep props under **5,000–15,000 triangles** for high-poly hero assets (within Roblox's 20,000-tri per-mesh limit).
3. After building in Blender, give the user a crisp summary of the parts, triangle count, PBR materials, and exact exported file path.

