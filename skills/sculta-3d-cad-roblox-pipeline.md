---
name: Sculta 3D CAD & Roblox Pipeline
category: 3D & Sculta
tagline: Pure declarative Sculta-Pipe 3D solid modeling, semantic bevels, CSG booleans, 10k-tri budgets & Studio export.
mode: auto
enabled: true
---

# Sculta 3D CAD & Roblox Pipeline Playbook

Use **Sculta-Pipe** whenever the user wants crisp hard-surface 3D assets, weapons, sci-fi crates, turrets, vehicles, architectural arches, towers, furniture, or mechanical props.

## Language Syntax (Sculta-Pipe)
Declare units optionally (`units("studs")`), define reusable macros (`def name(x) = ...`), and pipe primitives through operators with `|`:

### Primitives (centered unless `z0=` specified)
- `box(sx, sy, sz, at=(0,0,0), z0=None)`
- `cyl(r, h, segs=24, axis='z', at=(0,0,0), z0=None)`
- `sphere(r, segs=20, at=(0,0,0))`
- `cone(r1, r2, h=None, segs=24, at=(0,0,0), z0=None)`
- `torus(R, r, segs=24, rings=12, at=(0,0,0))`
- `ico(r=1.0, level=2, at=(0,0,0))`
- `wedge(sx, sy, sz, at=(0,0,0), z0=None)`
- `prism(sides, r, h, at=(0,0,0), z0=None)`

### Pipe Modifiers
- Transforms: `| move(x, y, z)`, `| rotate(deg, axis='z')`, `| rot(rx, ry, rz)`, `| scale(sx, sy=None, sz=None)`, `| mirror('x')`
- Arrays: `| array_linear(count, dx, dy, dz)`, `| array_polar(count, radius, axis='z')`
- Booleans: `| add(other)` / `| union(other)`, `| cut(other, at=[(x,y,z), ...])`, `| intersect(other)`
- Edge & Wall ops (semantic selectors: `top`, `bottom`, `sides`, `top_rim`, `bottom_rim`, `outer_rim`, `vertical`, `all`):
  - `| bevel(top_rim, 0.2)`
  - `| shell(0.25)`
  - `| taper(0.75, axis='z')`
- Materials (linear RGB 0..1):
  - `| mat('brushed_steel', color=(0.55, 0.62, 0.72), metallic=0.85, roughness=0.28)`

### Example: Sci-Fi Crate
```sculta
units("studs")
core = box(4, 4, 4, z0=0) | mat('hull', color=(0.24, 0.29, 0.36), metallic=0.35, roughness=0.45)
bands = box(4.25, 4.25, 0.45, at=(0, 0, 0.35)) | add(box(4.25, 4.25, 0.45, at=(0, 0, 3.65))) | mat('trim', color=(0.14, 0.17, 0.22), metallic=0.8, roughness=0.28)
glow = cyl(0.45, 0.25, axis='y', at=(0, 2.02, 2.0)) | mat('accent', color=(0.2, 0.85, 1.0), metallic=0.0, roughness=0.15)
crate = core | add(bands) | add(glow)
```

## Roblox Budget & Export Rules
- Target **≤ 10,000 triangles** per `MeshPart` (strict check runs automatically).
- Export `.glb`, `.obj`, `.stl`, and 4-view `.svg` blueprints using `sculta_eval`.
- Push directly into `Workspace.ZeroScriptSculta` with `sculta_push_studio` (uses positioned `BasePart`s & `GeometryService` CSG fallback so the model appears instantly in Studio with zero manual upload!).
- Always validate dimensions in studs: player height ≈ `5` studs, doorway ≈ `7 × 10` studs, crate ≈ `4 × 4 × 4` studs.

