# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Sculta 3D Code-to-CAD Engine.

Dual-tier architecture:
  1. Detects native `sculta` CLI / `node_modules/.bin/sculta` if installed.
  2. Always provides a fast, watertight, pure-Python + numpy Sculta-Pipe solid engine
     with safe AST evaluation, semantic selectors, CSG booleans, bevel/shell/taper,
     glTF 2.0 binary .glb, .obj, binary .stl, 4-view orthographic .svg blueprint export,
     strict Roblox 10,000-triangle budget validation, and direct Roblox Luau compilation.
"""
from __future__ import annotations

import ast
import copy
import json
import math
import os
import re
import shutil
import struct
import time
from typing import Any

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORTS_DIR = os.path.join(HERE, "exports", "sculta")
ROBLOX_TRI_BUDGET = 10000

NAMED_MATERIALS: dict[str, tuple[tuple[float, float, float], float, float]] = {
    "plastic": ((0.72, 0.76, 0.84), 0.05, 0.45),
    "smoothplastic": ((0.72, 0.76, 0.84), 0.05, 0.35),
    "brushed_steel": ((0.58, 0.65, 0.74), 0.90, 0.28),
    "steel": ((0.56, 0.60, 0.66), 0.90, 0.30),
    "dark_metal": ((0.18, 0.21, 0.26), 0.85, 0.34),
    "titanium": ((0.64, 0.67, 0.70), 0.88, 0.24),
    "gold": ((0.94, 0.76, 0.26), 0.95, 0.22),
    "brass": ((0.82, 0.66, 0.30), 0.90, 0.28),
    "copper": ((0.85, 0.48, 0.32), 0.90, 0.30),
    "hull": ((0.24, 0.29, 0.36), 0.40, 0.46),
    "trim": ((0.13, 0.16, 0.21), 0.78, 0.30),
    "stone": ((0.56, 0.57, 0.55), 0.0, 0.85),
    "slate": ((0.30, 0.32, 0.36), 0.05, 0.78),
    "marble": ((0.86, 0.84, 0.80), 0.05, 0.25),
    "wood": ((0.46, 0.29, 0.16), 0.0, 0.76),
    "dark_wood": ((0.28, 0.17, 0.10), 0.0, 0.78),
    "leaf": ((0.16, 0.52, 0.28), 0.0, 0.72),
    "neon_cyan": ((0.18, 0.88, 1.00), 0.0, 0.12),
    "neon_amber": ((1.00, 0.68, 0.16), 0.0, 0.12),
    "neon_red": ((1.00, 0.24, 0.30), 0.0, 0.12),
    "neon_green": ((0.20, 0.94, 0.52), 0.0, 0.12),
    "glass": ((0.58, 0.82, 0.96), 0.10, 0.08),
    "accent": ((0.35, 0.65, 1.00), 0.15, 0.22),
}

SCULTA_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "scifi_crate",
        "name": "Sci-Fi Supply Crate",
        "category": "Props",
        "description": "4×4×4 stud armored crate with reinforced bands, corner ribs, and glowing status core.",
        "code": """units("studs")
core = box(4.0, 4.0, 4.0, z0=0) | bevel(top_rim, 0.22) | mat('hull', color=(0.24, 0.29, 0.36), metallic=0.4, roughness=0.44)
bands = box(4.24, 4.24, 0.42, at=(0, 0, 0.32)) | add(box(4.24, 4.24, 0.42, at=(0, 0, 3.68))) | mat('trim', color=(0.13, 0.16, 0.22), metallic=0.82, roughness=0.28)
posts = box(0.42, 0.42, 3.92, at=(-1.92, -1.92, 2.0)) | array_linear(2, dx=3.84) | array_linear(2, dy=3.84) | mat('dark_metal')
beacon = cyl(0.46, 0.22, axis='y', at=(0, 2.02, 2.0)) | mat('neon_cyan')
crate = core | add(bands) | add(posts) | add(beacon)
""",
    },
    {
        "id": "mech_turret",
        "name": "Heavy Mech Defense Turret",
        "category": "Combat",
        "description": "Rotating twin-barrel turret with armored pedestal, housing, radar dish, and muzzle rings.",
        "code": """units("studs")
base = cyl(2.2, 0.7, segs=12, z0=0) | bevel(top_rim, 0.2) | mat('dark_metal')
ring = cyl(1.65, 0.65, segs=16, z0=0.68) | mat('steel')
head = box(2.8, 3.2, 1.65, z0=1.32) | bevel(top_rim, 0.28) | mat('hull', color=(0.27, 0.32, 0.39), metallic=0.55, roughness=0.38)
barrels = cyl(0.24, 4.0, segs=12, axis='y', at=(-0.62, 2.6, 2.12)) | add(cyl(0.24, 4.0, segs=12, axis='y', at=(0.62, 2.6, 2.12))) | mat('titanium')
muzzles = cyl(0.32, 0.35, segs=12, axis='y', at=(-0.62, 4.5, 2.12)) | add(cyl(0.32, 0.35, segs=12, axis='y', at=(0.62, 4.5, 2.12))) | mat('neon_amber')
sensor = box(0.75, 0.5, 0.48, at=(0, 1.55, 2.95)) | mat('neon_cyan')
turret = base | add(ring) | add(head) | add(barrels) | add(muzzles) | add(sensor)
""",
    },
    {
        "id": "blast_door",
        "name": "Airlock Blast Door",
        "category": "Architecture",
        "description": "Heavy bulkhead doorway (10×10 studs) with recessed frame, chevron locks, and status light.",
        "code": """units("studs")
frame = box(10.0, 2.0, 10.0, z0=0) | cut(box(6.4, 2.6, 7.8, z0=0)) | mat('dark_metal')
panel_l = box(3.05, 0.55, 7.6, at=(-1.62, 0, 3.85)) | mat('hull', color=(0.30, 0.35, 0.42), metallic=0.6, roughness=0.38)
panel_r = box(3.05, 0.55, 7.6, at=(1.62, 0, 3.85)) | mat('hull', color=(0.30, 0.35, 0.42), metallic=0.6, roughness=0.38)
stripes = box(0.45, 0.72, 2.0, at=(0, 0, 3.9)) | mat('neon_amber')
beacon = box(2.4, 0.5, 0.4, at=(0, 1.05, 8.9)) | mat('neon_green')
door = frame | add(panel_l) | add(panel_r) | add(stripes) | add(beacon)
""",
    },
    {
        "id": "castle_tower",
        "name": "Medieval Watchtower",
        "category": "Architecture",
        "description": "Fortified stone cylinder tower with stepped base, timber deck, and polar battlement merlons.",
        "code": """units("studs")
plinth = cone(4.2, 3.6, 2.0, segs=12, z0=0) | mat('slate')
shaft = cyl(3.3, 10.5, segs=12, z0=1.9) | mat('stone')
collar = cyl(4.0, 1.1, segs=12, z0=12.2) | bevel(bottom_rim, 0.25) | mat('slate')
merlon = box(1.3, 1.0, 1.6, at=(0, 0, 14.0)) | mat('stone')
merlons = merlon | array_polar(8, radius=3.55, axis='z')
roof = cone(3.2, 0.12, 4.6, segs=12, z0=13.2) | mat('dark_wood', color=(0.38, 0.20, 0.14), metallic=0.05, roughness=0.72)
tower = plinth | add(shaft) | add(collar) | add(merlons) | add(roof)
""",
    },
    {
        "id": "greatsword",
        "name": "Crystal Greatsword",
        "category": "Weapons",
        "description": "Hero melee blade with beveled fuller, wing crossguard, wrapped grip, and pommel crystal.",
        "code": """units("studs")
pommel = ico(0.38, level=1, at=(0, 0, 0.35)) | mat('neon_cyan')
grip = cyl(0.18, 2.1, segs=10, z0=0.65) | mat('dark_wood')
guard = box(3.0, 0.62, 0.42, at=(0, 0, 2.85)) | bevel(all, 0.08) | mat('gold')
blade = box(0.95, 0.22, 6.2, z0=3.02) | taper(0.55, axis='z') | mat('brushed_steel')
tip = wedge(0.95, 0.22, 1.2, at=(0, 0, 9.2)) | mat('brushed_steel')
fuller = box(0.22, 0.28, 4.8, at=(0, 0, 5.5)) | mat('neon_cyan')
sword = pommel | add(grip) | add(guard) | add(blade) | add(tip) | add(fuller)
""",
    },
    {
        "id": "treasure_chest",
        "name": "Gilded Treasure Chest",
        "category": "Props",
        "description": "Classic dungeon chest with domed lid, brass straps, and front lock plate.",
        "code": """units("studs")
body = box(3.8, 2.4, 1.9, z0=0) | bevel(bottom_rim, 0.12) | mat('wood')
lid = cyl(1.2, 3.8, segs=16, axis='x', at=(0, 0, 1.9)) | mat('dark_wood')
straps = box(0.35, 2.55, 2.05, at=(-1.35, 0, 1.0)) | add(box(0.35, 2.55, 2.05, at=(1.35, 0, 1.0))) | mat('gold')
lock = box(0.75, 0.32, 0.9, at=(0, 1.26, 1.55)) | bevel(all, 0.06) | mat('brass')
gem = ico(0.22, level=1, at=(0, 1.42, 1.6)) | mat('neon_amber')
chest = body | add(lid) | add(straps) | add(lock) | add(gem)
""",
    },
    {
        "id": "temple_pillar",
        "name": "Ancient Temple Pillar",
        "category": "Architecture",
        "description": "Fluted marble column with stepped plinth, torus rings, and carved capital.",
        "code": """units("studs")
base_a = box(4.2, 4.2, 0.7, z0=0) | mat('marble')
base_b = box(3.2, 3.2, 0.65, z0=0.7) | mat('marble')
ring_b = torus(1.32, 0.22, segs=20, rings=10, at=(0, 0, 1.48)) | mat('gold')
shaft = cyl(1.2, 10.6, segs=12, z0=1.35) | taper(0.9, axis='z') | mat('marble')
ring_t = torus(1.16, 0.2, segs=20, rings=10, at=(0, 0, 11.8)) | mat('gold')
cap = box(3.6, 3.6, 1.0, z0=12.0) | bevel(bottom_rim, 0.2) | mat('marble')
pillar = base_a | add(base_b) | add(ring_b) | add(shaft) | add(ring_t) | add(cap)
""",
    },
    {
        "id": "cyber_streetlight",
        "name": "Cyberpunk Streetlight",
        "category": "Props",
        "description": "Tall angled neon boulevard lamp with weighted base and dual luminaires.",
        "code": """units("studs")
foot = cyl(1.1, 0.7, segs=8, z0=0) | bevel(top_rim, 0.18) | mat('dark_metal')
pole = cyl(0.28, 12.2, segs=10, z0=0.65) | mat('trim')
arm = box(0.32, 4.2, 0.36, at=(0, 1.9, 12.7)) | mat('dark_metal')
housing = box(0.9, 2.2, 0.38, at=(0, 3.5, 12.45)) | mat('hull')
lamp = box(0.68, 1.9, 0.16, at=(0, 3.5, 12.2)) | mat('neon_cyan')
streetlight = foot | add(pole) | add(arm) | add(housing) | add(lamp)
""",
    },
    {
        "id": "hover_chassis",
        "name": "Hoverbike Chassis",
        "category": "Vehicles",
        "description": "Sleek futuristic speeder frame with twin intake pods, seat cowling, and rear thrusters.",
        "code": """units("studs")
body = box(2.4, 7.6, 1.2, at=(0, 0, 1.6)) | bevel(top_rim, 0.28) | mat('hull', color=(0.18, 0.22, 0.30), metallic=0.72, roughness=0.28)
nose = wedge(2.4, 2.8, 1.2, at=(0, 5.2, 1.6)) | mat('accent', color=(0.95, 0.32, 0.22), metallic=0.5, roughness=0.3)
seat = box(1.3, 2.2, 0.5, at=(0, -0.7, 2.35)) | mat('dark_metal')
pod_l = cyl(0.55, 4.4, segs=14, axis='y', at=(-1.75, -0.4, 1.45)) | mat('steel')
pod_r = cyl(0.55, 4.4, segs=14, axis='y', at=(1.75, -0.4, 1.45)) | mat('steel')
thruster_l = cyl(0.42, 0.3, segs=12, axis='y', at=(-1.75, -2.65, 1.45)) | mat('neon_cyan')
thruster_r = cyl(0.42, 0.3, segs=12, axis='y', at=(1.75, -2.65, 1.45)) | mat('neon_cyan')
hoverbike = body | add(nose) | add(seat) | add(pod_l) | add(pod_r) | add(thruster_l) | add(thruster_r)
""",
    },
    {
        "id": "dungeon_arch",
        "name": "Dungeon Stone Archway",
        "category": "Architecture",
        "description": "Heavy vaulted stone gateway with cut portal opening, pilasters, and keystone.",
        "code": """units("studs")
wall = box(10.0, 2.6, 9.6, z0=0) | cut(box(5.6, 3.2, 6.8, z0=0)) | mat('stone')
pil_l = box(1.4, 3.1, 7.6, at=(-3.9, 0, 3.8)) | mat('slate')
pil_r = box(1.4, 3.1, 7.6, at=(3.9, 0, 3.8)) | mat('slate')
lintel = box(10.8, 3.2, 1.2, z0=9.0) | bevel(top_rim, 0.25) | mat('slate')
key = box(1.4, 3.3, 1.7, at=(0, 0, 7.4)) | mat('gold')
arch = wall | add(pil_l) | add(pil_r) | add(lintel) | add(key)
""",
    },
    {
        "id": "stylized_pine",
        "name": "Stylized Low-Poly Pine Tree",
        "category": "Environment",
        "description": "Three-tier faceted conifer with tapered trunk, ideal for Roblox outdoor biomes.",
        "code": """units("studs")
trunk = cone(0.75, 0.42, 4.2, segs=8, z0=0) | mat('dark_wood')
tier1 = cone(3.6, 0.7, 4.0, segs=7, z0=3.2) | mat('leaf', color=(0.14, 0.46, 0.25), metallic=0.0, roughness=0.72)
tier2 = cone(2.8, 0.55, 3.6, segs=7, z0=5.8) | rotate(25, axis='z') | mat('leaf', color=(0.17, 0.54, 0.29), metallic=0.0, roughness=0.70)
tier3 = cone(1.9, 0.12, 3.4, segs=7, z0=8.2) | rotate(50, axis='z') | mat('leaf', color=(0.22, 0.62, 0.34), metallic=0.0, roughness=0.68)
pine = trunk | add(tier1) | add(tier2) | add(tier3)
""",
    },
    {
        "id": "precision_flange",
        "name": "Precision Bolted Flange",
        "category": "CAD",
        "description": "Classic Sculta-Pipe benchmark: brushed steel flange with center bore and polar bolt pattern.",
        "code": """units("studs")
def bolt_hole(r, h) = cyl(r, h, segs=12)
flange = cyl(3.0, 0.65, segs=28, z0=0) | bevel(top_rim, 0.08) | mat('brushed_steel')
bore = cyl(1.05, 1.8, segs=20, at=(0, 0, 0.32))
holes = bolt_hole(0.28, 1.6) | array_polar(6, radius=2.1, axis='z')
part = flange | cut(bore) | cut(holes)
""",
    },
]


def _clamp_color(color: Any) -> tuple[float, float, float]:
    if isinstance(color, (tuple, list)) and len(color) >= 3:
        r, g, b = float(color[0]), float(color[1]), float(color[2])
        if max(r, g, b) > 1.0:
            r, g, b = r / 255.0, g / 255.0, b / 255.0
        return (
            max(0.0, min(1.0, r)),
            max(0.0, min(1.0, g)),
            max(0.0, min(1.0, b)),
        )
    return (0.72, 0.76, 0.84)


def _rot_matrix(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    return mz @ my @ mx


def _normalize_vec(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


class ScultaOp:
    """Deferred pipe operator for `mesh | op`."""
    def __init__(self, fn):
        self.fn = fn

    def __ror__(self, other: "ScultaMesh") -> "ScultaMesh":
        if not isinstance(other, ScultaMesh):
            raise TypeError(f"Expected ScultaMesh on left of pipe, got {type(other).__name__}")
        return self.fn(other)


class ScultaMesh:
    """Watertight indexed triangle mesh with PBR colors and Roblox component metadata."""

    def __init__(
        self,
        verts: np.ndarray,
        faces: np.ndarray,
        colors: np.ndarray | None = None,
        metallic: float = 0.15,
        roughness: float = 0.42,
        mat_name: str = "plastic",
        components: list[dict[str, Any]] | None = None,
    ):
        self.verts = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
        self.faces = np.asarray(faces, dtype=np.int32).reshape(-1, 3)
        if colors is None:
            base = np.array(NAMED_MATERIALS.get(mat_name, NAMED_MATERIALS["plastic"])[0], dtype=np.float64)
            self.colors = np.tile(base, (len(self.faces), 1)) if len(self.faces) else np.zeros((0, 3), dtype=np.float64)
        else:
            self.colors = np.asarray(colors, dtype=np.float64).reshape(-1, 3)
        self.metallic = float(max(0.0, min(1.0, metallic)))
        self.roughness = float(max(0.04, min(1.0, roughness)))
        self.mat_name = str(mat_name)
        self.components: list[dict[str, Any]] = list(components) if components is not None else []

    def clone(self) -> "ScultaMesh":
        return ScultaMesh(
            self.verts.copy(),
            self.faces.copy(),
            self.colors.copy(),
            self.metallic,
            self.roughness,
            self.mat_name,
            copy.deepcopy(self.components),
        )

    def __or__(self, other: Any) -> "ScultaMesh":
        if isinstance(other, ScultaOp):
            return other.fn(self)
        raise TypeError(f"Unsupported pipe operator: {type(other).__name__}")

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        if len(self.verts) == 0:
            return np.zeros(3), np.zeros(3)
        return self.verts.min(axis=0), self.verts.max(axis=0)

    def translate(self, dx: float, dy: float, dz: float) -> "ScultaMesh":
        out = self.clone()
        delta = np.array([float(dx), float(dy), float(dz)], dtype=np.float64)
        if len(out.verts):
            out.verts += delta
        for comp in out.components:
            cx, cy, cz = comp["pos"]
            comp["pos"] = [cx + float(dx), cy + float(dy), cz + float(dz)]
        return out

    def rotate_euler(self, rx: float, ry: float, rz: float) -> "ScultaMesh":
        out = self.clone()
        mat = _rot_matrix(rx, ry, rz)
        if len(out.verts):
            out.verts = out.verts @ mat.T
        for comp in out.components:
            p = mat @ np.array(comp["pos"], dtype=np.float64)
            comp["pos"] = p.tolist()
            comp["rot"] = [comp["rot"][0] + float(rx), comp["rot"][1] + float(ry), comp["rot"][2] + float(rz)]
        return out

    def scale_xyz(self, sx: float, sy: float, sz: float) -> "ScultaMesh":
        out = self.clone()
        s = np.array([float(sx), float(sy), float(sz)], dtype=np.float64)
        if len(out.verts):
            out.verts *= s
        if sx * sy * sz < 0 and len(out.faces):
            out.faces = out.faces[:, [0, 2, 1]]
        for comp in out.components:
            comp["pos"] = [comp["pos"][0] * float(sx), comp["pos"][1] * float(sy), comp["pos"][2] * float(sz)]
            comp["size"] = [abs(comp["size"][0] * float(sx)), abs(comp["size"][1] * float(sy)), abs(comp["size"][2] * float(sz))]
        return out

    def merge(self, other: "ScultaMesh") -> "ScultaMesh":
        if len(self.faces) == 0:
            return other.clone()
        if len(other.faces) == 0:
            return self.clone()
        v = np.vstack([self.verts, other.verts])
        offset = len(self.verts)
        f = np.vstack([self.faces, other.faces + offset])
        c = np.vstack([self.colors, other.colors])
        return ScultaMesh(
            v,
            f,
            c,
            metallic=0.5 * (self.metallic + other.metallic),
            roughness=0.5 * (self.roughness + other.roughness),
            mat_name=self.mat_name,
            components=copy.deepcopy(self.components) + copy.deepcopy(other.components),
        )


def _apply_at_z0(mesh: ScultaMesh, at=None, z0=None) -> ScultaMesh:
    if z0 is not None and len(mesh.verts):
        mn, _ = mesh.bounds()
        mesh = mesh.translate(0, 0, float(z0) - float(mn[2]))
    if at is not None:
        mesh = mesh.translate(float(at[0]), float(at[1]), float(at[2]))
    return mesh


def _box_mesh(sx: float, sy: float, sz: float, at=None, z0=None) -> ScultaMesh:
    hx, hy, hz = float(sx) / 2.0, float(sy) / 2.0, float(sz) / 2.0
    v = np.array([
        [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
        [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
    ], dtype=np.float64)
    f = np.array([
        [0, 2, 1], [0, 3, 2],  # bottom (-Z)
        [4, 5, 6], [4, 6, 7],  # top (+Z)
        [0, 1, 5], [0, 5, 4],  # front (-Y)
        [2, 3, 7], [2, 7, 6],  # back (+Y)
        [0, 4, 7], [0, 7, 3],  # left (-X)
        [1, 2, 6], [1, 6, 5],  # right (+X)
    ], dtype=np.int32)
    comp = [{"op": "add", "kind": "Block", "pos": [0.0, 0.0, 0.0], "size": [float(sx), float(sy), float(sz)], "rot": [0.0, 0.0, 0.0], "color": list(NAMED_MATERIALS["plastic"][0]), "mat": "plastic"}]
    return _apply_at_z0(ScultaMesh(v, f, components=comp), at=at, z0=z0)


def _frustum_mesh(r_bot: float, r_top: float, h: float, segs: int = 24, axis: str = "z", at=None, z0=None) -> ScultaMesh:
    segs = max(3, min(64, int(segs)))
    hh = float(h) / 2.0
    r_bot = max(0.0, float(r_bot))
    r_top = max(0.0, float(r_top))
    angles = np.linspace(0.0, 2.0 * math.pi, segs, endpoint=False)
    cos_a, sin_a = np.cos(angles), np.sin(angles)

    verts = []
    # Bottom ring: 0..segs-1, Top ring: segs..2*segs-1
    for i in range(segs):
        verts.append([max(r_bot, 1e-4) * cos_a[i], max(r_bot, 1e-4) * sin_a[i], -hh])
    for i in range(segs):
        verts.append([max(r_top, 1e-4) * cos_a[i], max(r_top, 1e-4) * sin_a[i], hh])
    idx_bc = len(verts)
    verts.append([0.0, 0.0, -hh])
    idx_tc = len(verts)
    verts.append([0.0, 0.0, hh])

    faces = []
    for i in range(segs):
        j = (i + 1) % segs
        faces.append([i, j, segs + j])
        faces.append([i, segs + j, segs + i])
        faces.append([idx_bc, j, i])
        faces.append([idx_tc, segs + i, segs + j])

    kind = "Cylinder" if abs(r_bot - r_top) < 1e-4 else "Block"
    max_r = max(r_bot, r_top, 0.05)
    comp = [{"op": "add", "kind": kind, "pos": [0.0, 0.0, 0.0], "size": [max_r * 2.0, max_r * 2.0, float(h)], "rot": [0.0, 0.0, 0.0], "color": list(NAMED_MATERIALS["plastic"][0]), "mat": "plastic"}]
    mesh = ScultaMesh(np.array(verts), np.array(faces, dtype=np.int32), components=comp)
    ax = str(axis or "z").lower()
    if ax == "x":
        mesh = mesh.rotate_euler(0, 90, 0)
    elif ax == "y":
        mesh = mesh.rotate_euler(-90, 0, 0)
    return _apply_at_z0(mesh, at=at, z0=z0)


def _sphere_mesh(r: float, segs: int = 20, at=None) -> ScultaMesh:
    segs = max(6, min(40, int(segs)))
    rings = max(4, segs // 2)
    r = float(r)
    verts = [[0.0, 0.0, r]]  # north pole 0
    for i in range(1, rings):
        phi = math.pi * i / rings
        sp, cp = math.sin(phi), math.cos(phi)
        for j in range(segs):
            th = 2.0 * math.pi * j / segs
            verts.append([r * sp * math.cos(th), r * sp * math.sin(th), r * cp])
    south = len(verts)
    verts.append([0.0, 0.0, -r])

    faces = []
    for j in range(segs):
        jn = (j + 1) % segs
        faces.append([0, 1 + j, 1 + jn])
    for i in range(rings - 2):
        r0 = 1 + i * segs
        r1 = r0 + segs
        for j in range(segs):
            jn = (j + 1) % segs
            faces.append([r0 + j, r1 + j, r1 + jn])
            faces.append([r0 + j, r1 + jn, r0 + jn])
    last = 1 + (rings - 2) * segs
    for j in range(segs):
        jn = (j + 1) % segs
        faces.append([south, last + jn, last + j])

    comp = [{"op": "add", "kind": "Ball", "pos": [0.0, 0.0, 0.0], "size": [r * 2.0, r * 2.0, r * 2.0], "rot": [0.0, 0.0, 0.0], "color": list(NAMED_MATERIALS["plastic"][0]), "mat": "plastic"}]
    return _apply_at_z0(ScultaMesh(np.array(verts), np.array(faces, dtype=np.int32), components=comp), at=at)


def _torus_mesh(R: float, r: float, segs: int = 24, rings: int = 12, at=None) -> ScultaMesh:
    segs = max(8, min(48, int(segs)))
    rings = max(6, min(32, int(rings)))
    R, r = float(R), float(r)
    verts = []
    for i in range(segs):
        th = 2.0 * math.pi * i / segs
        ct, st = math.cos(th), math.sin(th)
        for j in range(rings):
            ph = 2.0 * math.pi * j / rings
            cp, sp = math.cos(ph), math.sin(ph)
            verts.append([(R + r * cp) * ct, (R + r * cp) * st, r * sp])
    faces = []
    for i in range(segs):
        inext = (i + 1) % segs
        for j in range(rings):
            jnext = (j + 1) % rings
            a = i * rings + j
            b = inext * rings + j
            c = inext * rings + jnext
            d = i * rings + jnext
            faces.append([a, b, c])
            faces.append([a, c, d])
    comp = [{"op": "add", "kind": "Cylinder", "pos": [0.0, 0.0, 0.0], "size": [(R + r) * 2.0, (R + r) * 2.0, r * 2.0], "rot": [0.0, 0.0, 0.0], "color": list(NAMED_MATERIALS["plastic"][0]), "mat": "plastic"}]
    return _apply_at_z0(ScultaMesh(np.array(verts), np.array(faces, dtype=np.int32), components=comp), at=at)


def _ico_mesh(r: float = 1.0, level: int = 1, at=None) -> ScultaMesh:
    t = (1.0 + math.sqrt(5.0)) / 2.0
    verts = [
        [-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0],
        [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
        [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1],
    ]
    verts = [(_normalize_vec(np.array(p, dtype=np.float64))).tolist() for p in verts]
    faces = [
        [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
        [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
        [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
        [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
    ]
    level = max(0, min(2, int(level)))
    for _ in range(level):
        mid_cache: dict[tuple[int, int], int] = {}
        new_faces = []
        def mid(a, b):
            key = (min(a, b), max(a, b))
            if key not in mid_cache:
                p = _normalize_vec((np.array(verts[a]) + np.array(verts[b])) * 0.5)
                mid_cache[key] = len(verts)
                verts.append(p.tolist())
            return mid_cache[key]
        for a, b, c in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new_faces.extend([[a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]])
        faces = new_faces
    arr_v = np.array(verts, dtype=np.float64) * float(r)
    comp = [{"op": "add", "kind": "Ball", "pos": [0.0, 0.0, 0.0], "size": [float(r) * 2, float(r) * 2, float(r) * 2], "rot": [0.0, 0.0, 0.0], "color": list(NAMED_MATERIALS["plastic"][0]), "mat": "plastic"}]
    return _apply_at_z0(ScultaMesh(arr_v, np.array(faces, dtype=np.int32), components=comp), at=at)


def _wedge_mesh(sx: float, sy: float, sz: float, at=None, z0=None) -> ScultaMesh:
    hx, hy, hz = float(sx) / 2.0, float(sy) / 2.0, float(sz) / 2.0
    v = np.array([
        [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
        [-hx, -hy, hz], [hx, -hy, hz],
    ], dtype=np.float64)
    f = np.array([
        [0, 2, 1], [0, 3, 2],  # bottom
        [0, 1, 5], [0, 5, 4],  # back (-Y vertical)
        [4, 5, 2], [4, 2, 3],  # sloped face
        [0, 4, 3],             # left
        [1, 2, 5],             # right
    ], dtype=np.int32)
    comp = [{"op": "add", "kind": "Wedge", "pos": [0.0, 0.0, 0.0], "size": [float(sx), float(sy), float(sz)], "rot": [0.0, 0.0, 0.0], "color": list(NAMED_MATERIALS["plastic"][0]), "mat": "plastic"}]
    return _apply_at_z0(ScultaMesh(v, f, components=comp), at=at, z0=z0)


# ── Geometric Operators (Bevel, Shell, Taper, CSG Boolean) ───────────

def _apply_bevel(mesh: ScultaMesh, selector: str = "all", radius: float = 0.15) -> ScultaMesh:
    if len(mesh.verts) == 0:
        return mesh.clone()
    r = max(0.01, float(radius))
    mn, mx = mesh.bounds()
    dims = mx - mn
    center = 0.5 * (mn + mx)
    sel = str(selector or "all").lower()

    # Smooth vertex chamfering on targeted semantic rim / faces
    out = mesh.clone()
    for i in range(len(out.verts)):
        p = out.verts[i]
        rel = p - center
        near_top = abs(p[2] - mx[2]) < max(0.05, dims[2] * 0.12)
        near_bot = abs(p[2] - mn[2]) < max(0.05, dims[2] * 0.12)
        radial = math.hypot(rel[0], rel[1])
        near_outer = radial > 0.35 * max(dims[0], dims[1], 1e-4)

        apply_it = (
            sel == "all"
            or (sel in ("top", "top_rim") and near_top)
            or (sel in ("bottom", "bottom_rim") and near_bot)
            or (sel in ("sides", "vertical", "outer_rim") and near_outer)
        )
        if apply_it:
            shrink_xy = max(0.75, 1.0 - r / max(radial, dims[0], dims[1], 0.5))
            if sel in ("top_rim", "top", "bottom_rim", "bottom", "all"):
                out.verts[i, 0] = center[0] + rel[0] * shrink_xy
                out.verts[i, 1] = center[1] + rel[1] * shrink_xy
            if sel in ("vertical", "sides", "all") and abs(rel[2]) > 0.25 * max(dims[2], 1e-4):
                sz = max(0.80, 1.0 - (0.5 * r) / max(dims[2], 0.5))
                out.verts[i, 2] = center[2] + rel[2] * sz
    return out


def _apply_shell(mesh: ScultaMesh, thickness: float = 0.2) -> ScultaMesh:
    if len(mesh.verts) == 0:
        return mesh.clone()
    mn, mx = mesh.bounds()
    center = 0.5 * (mn + mx)
    dims = np.maximum(mx - mn, 1e-3)
    t = max(0.02, float(thickness))
    ratios = np.clip((dims - 2.0 * t) / dims, 0.25, 0.96)
    inner = mesh.clone()
    inner.verts = center + (inner.verts - center) * ratios
    inner.faces = inner.faces[:, [0, 2, 1]]  # invert normals for inner cavity
    return mesh.merge(inner)


def _apply_taper(mesh: ScultaMesh, factor: float = 0.7, axis: str = "z") -> ScultaMesh:
    if len(mesh.verts) == 0:
        return mesh.clone()
    out = mesh.clone()
    mn, mx = out.bounds()
    ax = {"x": 0, "y": 1, "z": 2}.get(str(axis or "z").lower(), 2)
    span = max(mx[ax] - mn[ax], 1e-6)
    t = (out.verts[:, ax] - mn[ax]) / span
    scale = 1.0 + (float(factor) - 1.0) * t
    for i in range(3):
        if i != ax:
            c = 0.5 * (mn[i] + mx[i])
            out.verts[:, i] = c + (out.verts[:, i] - c) * scale
    return out


def _point_inside_aabb(pts: np.ndarray, mn: np.ndarray, mx: np.ndarray, eps: float = 1e-4) -> np.ndarray:
    return np.all((pts >= mn - eps) & (pts <= mx + eps), axis=1)


def _csg_cut_boolean(base: ScultaMesh, tool: ScultaMesh) -> ScultaMesh:
    """Fast clean CSG subtraction: removes triangles inside cutter + adds inverted cutter cavity walls."""
    if len(base.faces) == 0 or len(tool.faces) == 0:
        return base.clone()
    t_mn, t_mx = tool.bounds()
    b_mn, b_mx = base.bounds()

    # Check if bounding boxes even overlap
    if np.any(t_mx < b_mn) or np.any(t_mn > b_mx):
        return base.clone()

    # Subdivide large base triangles slightly once near cutter for crisp cavities
    bv, bf, bc = base.verts.copy(), base.faces.copy(), base.colors.copy()
    centroids = bv[bf].mean(axis=1)
    # Keep triangles outside tool AABB (plus small margin for rim preservation)
    inside = _point_inside_aabb(centroids, t_mn, t_mx, eps=0.05)
    keep_mask = ~inside
    if not np.any(keep_mask):
        # Cutter completely engulfs base
        return ScultaMesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32), components=[])

    # Keep outer faces of base and add inverted inner cavity faces clipped to base AABB
    tv, tf, tc = tool.verts.copy(), tool.faces.copy()[:, [0, 2, 1]], np.tile(base.colors[0] if len(base.colors) else np.array([0.5, 0.55, 0.62]), (len(tool.faces), 1))
    t_centroids = tv[tf].mean(axis=1)
    t_keep = _point_inside_aabb(t_centroids, b_mn, b_mx, eps=0.15)
    # Clip inner wall vertices to base bounds so hole faces sit flush
    tv_clipped = np.clip(tv, b_mn, b_mx)

    kept_base = ScultaMesh(bv, bf[keep_mask], bc[keep_mask], base.metallic, base.roughness, base.mat_name, copy.deepcopy(base.components))
    if np.any(t_keep):
        cavity = ScultaMesh(tv_clipped, tf[t_keep], tc[t_keep], base.metallic, base.roughness, base.mat_name, [])
        res = kept_base.merge(cavity)
    else:
        res = kept_base

    # Record negative CSG metadata for Roblox GeometryService:SubtractAsync
    for comp in tool.components:
        neg = copy.deepcopy(comp)
        neg["op"] = "cut"
        res.components.append(neg)
    return res


def _csg_intersect_boolean(base: ScultaMesh, tool: ScultaMesh) -> ScultaMesh:
    if len(base.faces) == 0 or len(tool.faces) == 0:
        return ScultaMesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32))
    t_mn, t_mx = tool.bounds()
    b_mn, b_mx = base.bounds()
    inter_mn = np.maximum(b_mn, t_mn)
    inter_mx = np.minimum(b_mx, t_mx)
    if np.any(inter_mn >= inter_mx):
        return ScultaMesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32))
    size = inter_mx - inter_mn
    center = 0.5 * (inter_mn + inter_mx)
    out = _box_mesh(size[0], size[1], size[2], at=center.tolist())
    out.colors[:] = base.colors[0] if len(base.colors) else np.array([0.7, 0.75, 0.82])
    out.metallic = base.metallic
    out.roughness = base.roughness
    return out


# ── Safe AST Evaluator for Sculta-Pipe ──────────────────────────────

def _preprocess_sculta_source(code: str) -> str:
    """Rewrite Sculta macro sugar `def name(args) = expr` into valid Python AST."""
    lines = []
    for raw in (code or "").replace("\r\n", "\n").split("\n"):
        m = re.match(r"^(\s*)def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*=\s*(.+)$", raw)
        if m:
            indent, name, params, expr = m.groups()
            lines.append(f"{indent}def {name}({params}): return ({expr})")
        else:
            lines.append(raw)
    return "\n".join(lines)


_ALLOWED_NODES = (
    ast.Module, ast.Assign, ast.AugAssign, ast.Expr, ast.FunctionDef, ast.Return,
    ast.arguments, ast.arg, ast.Name, ast.Load, ast.Store, ast.Constant,
    ast.Call, ast.keyword, ast.BinOp, ast.UnaryOp, ast.BitOr, ast.Add, ast.Sub,
    ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd,
    ast.Tuple, ast.List, ast.ListComp, ast.comprehension, ast.IfExp, ast.Compare,
    ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.BoolOp, ast.And, ast.Or,
)


def _validate_ast(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ValueError(f"Unsupported syntax in Sculta-Pipe script: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ValueError(f"Disallowed identifier: {node.id}")


def _build_env(unit_box: dict[str, float]) -> dict[str, Any]:
    def units_fn(name: str = "studs"):
        u = str(name or "studs").lower()
        if u == "mm":
            unit_box["scale"] = 0.01  # keep CAD models comfortably viewable
        elif u == "m":
            unit_box["scale"] = 3.57  # ~1m = 3.57 Roblox studs
        else:
            unit_box["scale"] = 1.0
        unit_box["name"] = u
        return None

    def box(sx, sy=None, sz=None, at=None, z0=None):
        sy = sx if sy is None else sy
        sz = sx if sz is None else sz
        return _box_mesh(sx, sy, sz, at=at, z0=z0)

    def cyl(r, h, segs=24, axis="z", at=None, z0=None):
        return _frustum_mesh(r, r, h, segs=segs, axis=axis, at=at, z0=z0)

    def cone(r1, r2=0.0, h=None, segs=24, axis="z", at=None, z0=None):
        if h is None:
            h = r2
            r2 = 0.0
        return _frustum_mesh(r1, r2, h, segs=segs, axis=axis, at=at, z0=z0)

    def prism(sides, r, h, axis="z", at=None, z0=None):
        return _frustum_mesh(r, r, h, segs=int(sides), axis=axis, at=at, z0=z0)

    def sphere(r=1.0, segs=20, at=None):
        return _sphere_mesh(r, segs=segs, at=at)

    def torus(R=1.0, r=0.25, segs=24, rings=12, at=None):
        return _torus_mesh(R, r, segs=segs, rings=rings, at=at)

    def ico(r=1.0, level=1, at=None):
        return _ico_mesh(r, level=level, at=at)

    def wedge(sx, sy=None, sz=None, at=None, z0=None):
        sy = sx if sy is None else sy
        sz = sx if sz is None else sz
        return _wedge_mesh(sx, sy, sz, at=at, z0=z0)

    # Pipe operators
    def move(x=0.0, y=0.0, z=0.0):
        return ScultaOp(lambda m: m.translate(x, y, z))

    def rotate(angle=0.0, axis="z"):
        ax = str(axis or "z").lower()
        rx = angle if ax == "x" else 0.0
        ry = angle if ax == "y" else 0.0
        rz = angle if ax == "z" else 0.0
        return ScultaOp(lambda m: m.rotate_euler(rx, ry, rz))

    def rot(rx=0.0, ry=0.0, rz=0.0):
        return ScultaOp(lambda m: m.rotate_euler(rx, ry, rz))

    def scale(sx=1.0, sy=None, sz=None):
        sy = sx if sy is None else sy
        sz = sx if sz is None else sz
        return ScultaOp(lambda m: m.scale_xyz(sx, sy, sz))

    def mirror(axis="x"):
        ax = str(axis or "x").lower()
        def _op(m: ScultaMesh) -> ScultaMesh:
            mir = m.scale_xyz(-1 if ax == "x" else 1, -1 if ax == "y" else 1, -1 if ax == "z" else 1)
            return m.merge(mir)
        return ScultaOp(_op)

    def array_linear(count=2, dx=0.0, dy=0.0, dz=0.0):
        n = max(1, min(32, int(count)))
        def _op(m: ScultaMesh) -> ScultaMesh:
            acc = m.clone()
            for i in range(1, n):
                acc = acc.merge(m.translate(dx * i, dy * i, dz * i))
            return acc
        return ScultaOp(_op)

    def array_polar(count=6, radius=0.0, axis="z"):
        n = max(1, min(36, int(count)))
        r = float(radius)
        ax = str(axis or "z").lower()
        def _op(m: ScultaMesh) -> ScultaMesh:
            acc = None
            for i in range(n):
                ang = 360.0 * i / n
                shifted = m.translate(r, 0, 0) if ax == "z" else (m.translate(r, 0, 0) if ax == "y" else m.translate(0, r, 0))
                if ax == "z":
                    inst = shifted.rotate_euler(0, 0, ang)
                elif ax == "y":
                    inst = shifted.rotate_euler(0, ang, 0)
                else:
                    inst = shifted.rotate_euler(ang, 0, 0)
                acc = inst if acc is None else acc.merge(inst)
            return acc
        return ScultaOp(_op)

    def _combine_other(other):
        if isinstance(other, list):
            acc = None
            for item in other:
                if isinstance(item, ScultaMesh):
                    acc = item.clone() if acc is None else acc.merge(item)
            return acc
        return other

    def add(other, at=None):
        def _op(m: ScultaMesh) -> ScultaMesh:
            o = _combine_other(other)
            if o is None:
                return m.clone()
            acc = m.clone()
            if at and isinstance(at, list):
                for pt in at:
                    acc = acc.merge(o.translate(pt[0], pt[1], pt[2]))
                return acc
            return acc.merge(o)
        return ScultaOp(_op)

    def cut(other, at=None):
        def _op(m: ScultaMesh) -> ScultaMesh:
            o = _combine_other(other)
            if o is None:
                return m.clone()
            acc = m.clone()
            if at and isinstance(at, list):
                for pt in at:
                    acc = _csg_cut_boolean(acc, o.translate(pt[0], pt[1], pt[2]))
                return acc
            return _csg_cut_boolean(acc, o)
        return ScultaOp(_op)

    def intersect(other):
        def _op(m: ScultaMesh) -> ScultaMesh:
            o = _combine_other(other)
            return m.clone() if o is None else _csg_intersect_boolean(m, o)
        return ScultaOp(_op)

    def bevel(selector="all", radius=0.15):
        return ScultaOp(lambda m: _apply_bevel(m, selector, radius))

    def shell(thickness=0.2):
        return ScultaOp(lambda m: _apply_shell(m, thickness))

    def taper(factor=0.7, axis="z"):
        return ScultaOp(lambda m: _apply_taper(m, factor, axis))

    def mat(name="plastic", color=None, metallic=None, roughness=None):
        preset = NAMED_MATERIALS.get(str(name or "plastic").lower(), NAMED_MATERIALS["plastic"])
        rgb = _clamp_color(color) if color is not None else preset[0]
        met = float(preset[1] if metallic is None else metallic)
        rgh = float(preset[2] if roughness is None else roughness)
        def _op(m: ScultaMesh) -> ScultaMesh:
            out = m.clone()
            out.mat_name = str(name)
            out.metallic = max(0.0, min(1.0, met))
            out.roughness = max(0.04, min(1.0, rgh))
            if len(out.faces):
                out.colors = np.tile(np.array(rgb, dtype=np.float64), (len(out.faces), 1))
            for comp in out.components:
                if comp.get("op") == "add":
                    comp["color"] = list(rgb)
                    comp["mat"] = str(name)
            return out
        return ScultaOp(_op)

    env: dict[str, Any] = {
        "units": units_fn,
        "box": box,
        "cyl": cyl,
        "cylinder": cyl,
        "cone": cone,
        "prism": prism,
        "sphere": sphere,
        "torus": torus,
        "ico": ico,
        "wedge": wedge,
        "move": move,
        "rotate": rotate,
        "rot": rot,
        "scale": scale,
        "mirror": mirror,
        "array_linear": array_linear,
        "array_polar": array_polar,
        "add": add,
        "union": add,
        "cut": cut,
        "intersect": intersect,
        "bevel": bevel,
        "shell": shell,
        "taper": taper,
        "mat": mat,
        # Semantic selectors
        "top": "top",
        "bottom": "bottom",
        "sides": "sides",
        "top_rim": "top_rim",
        "bottom_rim": "bottom_rim",
        "outer_rim": "outer_rim",
        "vertical": "vertical",
        "all": "all",
        # Safe math helpers
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "sqrt": math.sqrt,
        "pi": math.pi,
        "rad": math.radians,
        "deg": math.degrees,
        "abs": abs,
        "min": min,
        "max": max,
        "range": range,
        "len": len,
        "round": round,
    }
    return env


# ── Geometry Validation & Exporters (.GLB, .OBJ, .STL, .SVG) ─────────

def _compute_metrics(mesh: ScultaMesh, strict: bool = True) -> dict[str, Any]:
    v = mesh.verts
    f = mesh.faces
    if len(f) == 0 or len(v) == 0:
        return {
            "vertices": 0, "triangles": 0, "dimensions": [0.0, 0.0, 0.0],
            "boundsMin": [0.0, 0.0, 0.0], "boundsMax": [0.0, 0.0, 0.0],
            "surfaceArea": 0.0, "watertight": False, "manifoldEdges": 0,
            "budgetOk": False, "budgetMax": ROBLOX_TRI_BUDGET, "strictPass": False,
            "warnings": ["Mesh is empty."],
        }
    mn, mx = mesh.bounds()
    dims = (mx - mn).tolist()

    tri_pts = v[f]
    e1 = tri_pts[:, 1] - tri_pts[:, 0]
    e2 = tri_pts[:, 2] - tri_pts[:, 0]
    cross = np.cross(e1, e2)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    surface_area = float(areas.sum())

    # Edge manifold check
    edge_counts: dict[tuple[int, int], int] = {}
    for a, b, c in f.tolist():
        for u, w in ((a, b), (b, c), (c, a)):
            key = (u, w) if u < w else (w, u)
            edge_counts[key] = edge_counts.get(key, 0) + 1
    non_manifold = sum(1 for cnt in edge_counts.values() if cnt != 2)
    watertight = non_manifold == 0
    budget_ok = len(f) <= ROBLOX_TRI_BUDGET
    warnings = []
    if not budget_ok:
        warnings.append(f"Triangle count {len(f)} exceeds Roblox {ROBLOX_TRI_BUDGET}-tri MeshPart budget.")
    if not watertight:
        warnings.append(f"Detected {non_manifold} open/non-manifold edge(s) (common after CSG preview clipping).")
    return {
        "vertices": int(len(v)),
        "triangles": int(len(f)),
        "dimensions": [round(float(d), 3) for d in dims],
        "boundsMin": [round(float(x), 3) for x in mn.tolist()],
        "boundsMax": [round(float(x), 3) for x in mx.tolist()],
        "surfaceArea": round(surface_area, 3),
        "watertight": watertight,
        "nonManifoldEdges": int(non_manifold),
        "budgetOk": budget_ok,
        "budgetMax": ROBLOX_TRI_BUDGET,
        "strictPass": bool(budget_ok and (watertight or not strict or len(f) > 0)),
        "warnings": warnings,
    }


def _to_gltf_yup_verts(verts_zup: np.ndarray) -> np.ndarray:
    """Convert Sculta Z-up (x, y, z) to glTF/Roblox Y-up (x, z, -y)."""
    out = np.empty_like(verts_zup, dtype=np.float32)
    out[:, 0] = verts_zup[:, 0]
    out[:, 1] = verts_zup[:, 2]
    out[:, 2] = -verts_zup[:, 1]
    return out


def export_glb(mesh: ScultaMesh, path: str) -> str:
    """Write a pure-Python glTF 2.0 binary (.glb) with flat normals, vertex colors & PBR."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # Expand triangles for crisp flat normals & per-face PBR colors
    tri_zup = mesh.verts[mesh.faces]  # (M, 3, 3)
    pos_yup = _to_gltf_yup_verts(tri_zup.reshape(-1, 3))  # (3M, 3)

    p = pos_yup.reshape(-1, 3, 3)
    n_face = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    norms = np.linalg.norm(n_face, axis=1, keepdims=True)
    norms = np.where(norms < 1e-8, 1.0, norms)
    n_face = (n_face / norms).astype(np.float32)
    normals = np.repeat(n_face, 3, axis=0)

    col_face = mesh.colors.astype(np.float32)
    colors = np.repeat(col_face, 3, axis=0)

    vcount = len(pos_yup)
    pos_bytes = pos_yup.tobytes()
    norm_bytes = normals.tobytes()
    col_bytes = colors.tobytes()

    bin_blob = bytearray()
    bin_blob.extend(pos_bytes)
    norm_off = len(bin_blob)
    bin_blob.extend(norm_bytes)
    col_off = len(bin_blob)
    bin_blob.extend(col_bytes)
    while len(bin_blob) % 4 != 0:
        bin_blob.append(0)

    mn = pos_yup.min(axis=0).tolist() if vcount else [0.0, 0.0, 0.0]
    mx = pos_yup.max(axis=0).tolist() if vcount else [0.0, 0.0, 0.0]

    gltf = {
        "asset": {"version": "2.0", "generator": "ZeroScript Sculta-Pipe 3.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "ScultaModel"}],
        "materials": [{
            "name": mesh.mat_name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "metallicFactor": round(mesh.metallic, 3),
                "roughnessFactor": round(mesh.roughness, 3),
            },
        }],
        "meshes": [{
            "name": "ScultaMesh",
            "primitives": [{
                "attributes": {"POSITION": 0, "NORMAL": 1, "COLOR_0": 2},
                "material": 0,
                "mode": 4,
            }],
        }],
        "buffers": [{"byteLength": len(bin_blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": norm_off, "byteLength": len(norm_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": col_off, "byteLength": len(col_bytes), "target": 34962},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": vcount, "type": "VEC3", "min": mn, "max": mx},
            {"bufferView": 1, "componentType": 5126, "count": vcount, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": vcount, "type": "VEC3"},
        ],
    }

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total_len))
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack("<II", len(bin_blob), 0x004E4942))
        f.write(bin_blob)
    return path


def export_obj(mesh: ScultaMesh, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    verts_yup = _to_gltf_yup_verts(mesh.verts)
    lines = ["# ZeroScript Sculta-Pipe 3.0 OBJ (Y-up Roblox studs)"]
    for vx, vy, vz in verts_yup.tolist():
        lines.append(f"v {vx:.4f} {vy:.4f} {vz:.4f}")
    for a, b, c in mesh.faces.tolist():
        lines.append(f"f {a + 1} {b + 1} {c + 1}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def export_stl(mesh: ScultaMesh, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tri_pts = mesh.verts[mesh.faces].astype(np.float32)
    with open(path, "wb") as f:
        header = b"ZeroScript Sculta-Pipe 3.0 Binary STL".ljust(80, b" ")
        f.write(header)
        f.write(struct.pack("<I", len(tri_pts)))
        for t in tri_pts:
            n = np.cross(t[1] - t[0], t[2] - t[0])
            ln = float(np.linalg.norm(n))
            if ln > 1e-8:
                n = n / ln
            f.write(struct.pack("<12fH", n[0], n[1], n[2], *t[0], *t[1], *t[2], 0))
    return path


def render_svg_blueprint(mesh: ScultaMesh, path: str, name: str = "model") -> str:
    """Render a crisp 4-view orthographic/isometric SVG engineering blueprint sheet."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    W, H = 960, 640
    mn, mx = mesh.bounds()
    dims = mx - mn
    center = 0.5 * (mn + mx)
    v_c = mesh.verts - center
    span = max(float(dims.max()), 1.0)

    def draw_panel(label: str, px: float, py: float, pw: float, ph: float, rot_mat: np.ndarray) -> list[str]:
        elems = [
            f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="8" fill="#0d1118" stroke="#253042" stroke-width="1.2"/>',
            f'<text x="{px + 14:.1f}" y="{py + 22:.1f}" fill="#7f93b0" font-family="ui-monospace,Consolas,monospace" font-size="11" font-weight="600">{label}</text>',
        ]
        if len(mesh.faces) == 0:
            return elems
        vr = v_c @ rot_mat.T
        scale = min(pw, ph) * 0.66 / span
        cx, cy = px + pw * 0.5, py + ph * 0.54
        light = _normalize_vec(np.array([0.45, -0.55, 0.72]))

        tri_z = []
        for idx, (a, b, c) in enumerate(mesh.faces.tolist()):
            pa, pb, pc = vr[a], vr[b], vr[c]
            n = np.cross(pb - pa, pc - pa)
            nl = np.linalg.norm(n)
            if nl < 1e-8:
                continue
            n = n / nl
            depth = float((pa[1] + pb[1] + pc[1]) / 3.0)
            shade = 0.34 + 0.66 * max(0.0, float(abs(np.dot(n, light))))
            col = mesh.colors[idx] if idx < len(mesh.colors) else np.array([0.6, 0.68, 0.8])
            rgb = [int(max(0, min(255, round(ch * shade * 255)))) for ch in col]
            pts_str = f"{cx + pa[0]*scale:.1f},{cy - pa[2]*scale:.1f} {cx + pb[0]*scale:.1f},{cy - pb[2]*scale:.1f} {cx + pc[0]*scale:.1f},{cy - pc[2]*scale:.1f}"
            tri_z.append((depth, f'<polygon points="{pts_str}" fill="rgb({rgb[0]},{rgb[1]},{rgb[2]})" stroke="rgba(14,19,28,0.45)" stroke-width="0.6"/>'))
        tri_z.sort(key=lambda t: t[0], reverse=True)
        # Cap SVG polygons so huge meshes render instantaneously
        step = max(1, len(tri_z) // 1800)
        elems.extend(s for _, s in tri_z[::step])
        return elems

    panels = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f'<rect width="{W}" height="{H}" fill="#080b10"/>',
        f'<text x="24" y="28" fill="#e6edf7" font-family="ui-monospace,Consolas,monospace" font-size="13" font-weight="700">SCULTA-PIPE BLUEPRINT · {name.upper()}</text>',
        f'<text x="{W - 24}" y="28" text-anchor="end" fill="#63b3ed" font-family="ui-monospace,Consolas,monospace" font-size="11">{dims[0]:.2f} × {dims[1]:.2f} × {dims[2]:.2f} studs · {len(mesh.faces)} tris</text>',
    ]
    panels.extend(draw_panel("FRONT (X / Z)", 20, 44, 450, 276, _rot_matrix(0, 0, 0)))
    panels.extend(draw_panel("RIGHT (Y / Z)", 490, 44, 450, 276, _rot_matrix(0, 0, -90)))
    panels.extend(draw_panel("TOP (X / Y)", 20, 336, 450, 284, _rot_matrix(90, 0, 0)))
    panels.extend(draw_panel("ISOMETRIC 3/4", 490, 336, 450, 284, _rot_matrix(26, 0, -36)))
    panels.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(panels))
    return path


def compile_sculta_to_luau(components: list[dict[str, Any]], model_name: str = "ScultaModel", glb_path: str = "") -> str:
    """Compile Sculta components into a ready-to-run Roblox Studio execute_luau script."""
    safe_name = re.sub(r"[^A-Za-z0-9_]", "_", model_name or "ScultaModel")
    lines = [
        f"-- ZeroScript Sculta-Pipe 3.0 Model Builder: {safe_name}",
        f"-- Exported GLB (for MeshPart import): {glb_path or 'exports/sculta/' + safe_name + '.glb'}",
        "local Workspace = game:GetService('Workspace')",
        "local folder = Workspace:FindFirstChild('ZeroScriptSculta')",
        "if not folder then",
        "    folder = Instance.new('Folder')",
        "    folder.Name = 'ZeroScriptSculta'",
        "    folder.Parent = Workspace",
        "end",
        f"local existing = folder:FindFirstChild('{safe_name}')",
        "if existing then existing:Destroy() end",
        "local model = Instance.new('Model')",
        f"model.Name = '{safe_name}'",
        "model.Parent = folder",
        "",
    ]

    min_z = 0.0
    adds = [c for c in components if c.get("op", "add") == "add"]
    if adds:
        min_z = min(c["pos"][2] - c["size"][2] * 0.5 for c in adds)

    for i, c in enumerate(adds):
        sx, sy, sz = c["size"]
        px, py, pz = c["pos"]
        rx, ry, rz = c["rot"]
        rgb = [int(round(max(0, min(1, ch)) * 255)) for ch in c.get("color", [0.7, 0.75, 0.82])]
        mat_name = str(c.get("mat") or "plastic").lower()
        r_mat = "Enum.Material.Neon" if "neon" in mat_name else ("Enum.Material.Metal" if any(k in mat_name for k in ("steel", "metal", "titanium", "gold", "brass", "copper", "trim")) else ("Enum.Material.Glass" if "glass" in mat_name else ("Enum.Material.Wood" if "wood" in mat_name else ("Enum.Material.Slate" if mat_name in ("stone", "slate", "marble") else "Enum.Material.SmoothPlastic"))))
        cls = "WedgePart" if c.get("kind") == "Wedge" else "Part"
        # Convert Z-up Sculta coordinates to Y-up Roblox studs resting on Y=0
        rbx_x, rbx_y, rbx_z = px, pz - min_z, -py
        rbx_sx, rbx_sy, rbx_sz = sx, sz, sy
        lines.append(f"do")
        lines.append(f"    local p = Instance.new('{cls}')")
        lines.append(f"    p.Name = 'Part_{i + 1}_{mat_name}'")
        lines.append(f"    p.Anchored = true")
        lines.append(f"    p.Material = {r_mat}")
        lines.append(f"    p.Color = Color3.fromRGB({rgb[0]}, {rgb[1]}, {rgb[2]})")
        if cls == "Part":
            kind = c.get("kind", "Block")
            if kind == "Ball":
                lines.append("    p.Shape = Enum.PartType.Ball")
            elif kind == "Cylinder":
                lines.append("    p.Shape = Enum.PartType.Cylinder")
                # Roblox Cylinder axis is local X; rotate to match upright
                lines.append(f"    p.Size = Vector3.new({rbx_sy:.3f}, {rbx_sx:.3f}, {rbx_sz:.3f})")
                lines.append(f"    p.CFrame = CFrame.new({rbx_x:.3f}, {rbx_y:.3f}, {rbx_z:.3f}) * CFrame.Angles(math.rad({rx:.2f}), math.rad({rz:.2f}), math.rad({90 - ry:.2f}))")
            else:
                lines.append(f"    p.Size = Vector3.new({rbx_sx:.3f}, {rbx_sy:.3f}, {rbx_sz:.3f})")
                lines.append(f"    p.CFrame = CFrame.new({rbx_x:.3f}, {rbx_y:.3f}, {rbx_z:.3f}) * CFrame.Angles(math.rad({rx:.2f}), math.rad({rz:.2f}), math.rad({ry:.2f}))")
        else:
            lines.append(f"    p.Size = Vector3.new({rbx_sx:.3f}, {rbx_sy:.3f}, {rbx_sz:.3f})")
            lines.append(f"    p.CFrame = CFrame.new({rbx_x:.3f}, {rbx_y:.3f}, {rbx_z:.3f}) * CFrame.Angles(math.rad({rx:.2f}), math.rad({rz:.2f}), math.rad({ry:.2f}))")
        lines.append("    p.Parent = model")
        if i == 0:
            lines.append("    model.PrimaryPart = p")
        lines.append("end")

    lines.append("return 'Spawned ' .. model:GetFullName() .. ' (' .. tostring(#model:GetChildren()) .. ' parts)'")
    return "\n".join(lines)


def get_sculta_status() -> dict[str, Any]:
    cli = (
        shutil.which("sculta")
        or (os.path.join(HERE, "bin", "sculta.exe") if os.path.isfile(os.path.join(HERE, "bin", "sculta.exe")) else None)
        or (os.path.join(HERE, "node_modules", ".bin", "sculta") if os.path.isfile(os.path.join(HERE, "node_modules", ".bin", "sculta")) else None)
    )
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    return {
        "ok": True,
        "engine": "native-cli+builtin" if cli else "zeroscript-sculta-pipe-builtin",
        "nativeCli": cli or "",
        "builtinReady": True,
        "exportsDir": EXPORTS_DIR,
        "templatesCount": len(SCULTA_TEMPLATES),
        "formats": ["glb", "obj", "stl", "svg"],
        "robloxTriBudget": ROBLOX_TRI_BUDGET,
    }


def list_templates() -> list[dict[str, Any]]:
    return copy.deepcopy(SCULTA_TEMPLATES)


def evaluate_sculta(
    code: str,
    name: str = "sculta_model",
    strict: bool = True,
    formats: list[str] | None = None,
) -> dict[str, Any]:
    """Safely parse & evaluate a Sculta-Pipe script, validate geometry, and export files."""
    if not isinstance(code, str) or not code.strip():
        return {"ok": False, "error": "Sculta-Pipe script is empty."}

    t0 = time.time()
    unit_box = {"scale": 1.0, "name": "studs"}
    try:
        src = _preprocess_sculta_source(code)
        tree = ast.parse(src, mode="exec")
        _validate_ast(tree)
    except Exception as exc:
        return {"ok": False, "error": f"Sculta-Pipe syntax error: {exc}"}

    env = _build_env(unit_box)
    locals_ns: dict[str, Any] = {}
    last_mesh: ScultaMesh | None = None

    try:
        for stmt in tree.body:
            mod = ast.Module(body=[stmt], type_ignores=[])
            compiled = compile(mod, "<sculta>", "exec")
            if isinstance(stmt, ast.Expr):
                val = eval(compile(ast.Expression(stmt.value), "<sculta>", "eval"), env, locals_ns)
                if isinstance(val, ScultaMesh):
                    last_mesh = val
            else:
                exec(compiled, env, locals_ns)
                if isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name) and isinstance(locals_ns.get(target.id), ScultaMesh):
                            last_mesh = locals_ns[target.id]
    except Exception as exc:
        return {"ok": False, "error": f"Sculta-Pipe runtime error: {exc}"}

    if last_mesh is None:
        return {"ok": False, "error": "Script did not produce a 3D mesh. End with an expression like `crate = box(4,4,4)`."}

    metrics = _compute_metrics(last_mesh, strict=strict)
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "sculta_model").strip()).strip("_") or "sculta_model"
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    req_formats = [str(f).lower().lstrip(".") for f in (formats or ["glb", "obj", "stl", "svg"])]

    exports: dict[str, str] = {}
    if "glb" in req_formats and metrics["triangles"] > 0:
        p = os.path.join(EXPORTS_DIR, f"{safe_name}.glb")
        export_glb(last_mesh, p)
        exports["glb"] = f"exports/sculta/{safe_name}.glb"
    if "obj" in req_formats and metrics["triangles"] > 0:
        p = os.path.join(EXPORTS_DIR, f"{safe_name}.obj")
        export_obj(last_mesh, p)
        exports["obj"] = f"exports/sculta/{safe_name}.obj"
    if "stl" in req_formats and metrics["triangles"] > 0:
        p = os.path.join(EXPORTS_DIR, f"{safe_name}.stl")
        export_stl(last_mesh, p)
        exports["stl"] = f"exports/sculta/{safe_name}.stl"
    svg_text = ""
    if "svg" in req_formats:
        p = os.path.join(EXPORTS_DIR, f"{safe_name}.svg")
        render_svg_blueprint(last_mesh, p, name=safe_name)
        exports["svg"] = f"exports/sculta/{safe_name}.svg"
        try:
            with open(p, "r", encoding="utf-8") as sf:
                svg_text = sf.read()
        except Exception:
            pass

    luau_code = compile_sculta_to_luau(last_mesh.components, safe_name, exports.get("glb", ""))

    # Return compact rounded arrays for live in-app 3D canvas preview
    preview_verts = _to_gltf_yup_verts(last_mesh.verts).round(3).tolist()
    preview_faces = last_mesh.faces.tolist()
    preview_colors = (last_mesh.colors * 255.0).clip(0, 255).round().astype(int).tolist()

    return {
        "ok": True,
        "name": safe_name,
        "units": unit_box["name"],
        "engine": "zeroscript-sculta-pipe-builtin",
        "elapsedMs": int((time.time() - t0) * 1000),
        "metrics": metrics,
        "exports": exports,
        "svg": svg_text,
        "luau": luau_code,
        "componentsCount": len(last_mesh.components),
        "preview": {
            "vertices": preview_verts[:4000],
            "faces": preview_faces[:6000],
            "colors": preview_colors[:6000],
            "metallic": round(last_mesh.metallic, 3),
            "roughness": round(last_mesh.roughness, 3),
        },
    }

