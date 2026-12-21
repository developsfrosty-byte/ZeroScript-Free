---
id: sculta-3d-roblox-builds
name: "Sculta 3D Builds & Mesh Pipeline"
category: "Building"
tagline: "Headless Rust CAD/3D mesh generation via Sculta MCP (sculta-3d) for clean, watertight Roblox Studio .glb/.obj assets."
mode: auto
builtin: true
enabled: true
---

# Sculta 3D Builds & Roblox Asset Pipeline

Use **Sculta 3D** (`sculta` MCP server via `npx -y -p sculta-3d sculta-mcp`) whenever the user wants custom 3D meshes, props, weapons, vehicles, or modular architectural pieces without needing Blender.

## Core Sculta-Pipe Workflow
1. **Prefer Declarative Sculta-Pipe Recipes:** Compose solid, watertight geometry using chained operations (`box`, `cylinder`, `cone`, `sphere`, `bevel`, `shell`, `extrude`, `cut`, `union`, `mirror`, `array`).
2. **Use Semantic Selectors:** Target faces/edges with semantic selectors (`top`, `bottom`, `sides`, `top_rim`, `outer_rim`, `inner_rim`) rather than fragile raw vertex/face indices.
3. **Roblox-Friendly Proportions & Poly Budget:**
   - Keep props under **2,500–5,000 triangles** and hero weapons/vehicles under **10,000 triangles** for crisp mobile + desktop FPS.
   - Author cleanly in stud-friendly units (1 Roblox stud ≈ 0.28m; doorways `7w × 10h` studs; character height ~`5.5` studs).
   - Ensure every exported mesh is **manifold / watertight** with outward-facing normals and pivot centered at the base (`Y = 0`).
4. **Export & Roblox Studio Handoff:**
   - Export `.glb` or `.obj` to a clear local folder (e.g. `exports/sculta/`).
   - Provide clean import/placement instructions or Luau placement code (`MeshPart` anchoring, `CollisionFidelity = Enum.CollisionFidelity.Hull` or `Box` for non-walkable props, `Anchored = true`).

