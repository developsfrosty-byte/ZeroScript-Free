---
id: blender-3d-roblox-builds
name: "Built-in Blender 3D & Mesh Pipeline"
category: "Building"
tagline: "Integrated headless Blender (bpy) + pure-Python fallback MCP server for editable .blend and Roblox-ready .glb/.obj/.fbx assets."
mode: auto
builtin: true
enabled: true
---

# Built-in Blender 3D & Roblox Asset Pipeline

Use ZeroScript's built-in **Blender 3D** MCP server (`blender` -> `blender_mcp.py`) whenever the user wants custom 3D meshes, props, weapons, vehicles, or modular architectural pieces. No npm or Sculta installation is required.

## Built-in MCP Tools
- `blender_status` — detect installed Blender executable path/version, headless vs pure-Python fallback mode, and `exports/blender/`.
- `blender_create_preset` — build Roblox-scaled presets (`crate`, `wall`, `sword`, `pillar`, `turret`) exporting `.blend` + `.glb`/`.obj`/`.fbx` (or watertight `.obj` via built-in fallback if Blender is not installed yet).
- `blender_create_primitive` — create stud-scaled `box`, `cylinder`, `sphere`, `cone`, or `torus` meshes.
- `blender_run_python` — run custom `bpy` Python scripts in headless Blender (`--background --factory-startup`) and export `.glb`/`.obj`/`.fbx`.
- `blender_export_mesh` — export an existing `.blend` file to `.glb`, `.obj`, or `.fbx` (`+Y` up, transforms applied).
- `blender_inspect_blend` — inspect object hierarchy, vertex/triangle counts, dimensions, materials, and UV layers.

## Roblox-Friendly Checklist
1. Author in stud-friendly units (`1 Blender unit ≈ 1 Roblox stud`, `scale_length = 0.28`).
2. Keep props under **2,500–5,000 triangles** and hero weapons/vehicles under **10,000–20,000 triangles**.
3. Apply rotation and scale, confirm outward-facing normals, watertight geometry, and pivot centered at the base (`Y = 0`).
4. Export to `exports/blender/` and import into Roblox Studio via **Asset Manager / 3D Importer** (`Anchored = true`, `CollisionFidelity = Enum.CollisionFidelity.Hull` or `Box` for static props).

