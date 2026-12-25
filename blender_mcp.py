# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Built-in Blender MCP Server (stdio JSON-RPC 2.0).

Auto-detects an installed Blender executable on Windows/macOS/Linux to run
real headless bpy modeling, inspection, and glTF/OBJ/FBX export for Roblox
Studio. When Blender is not installed yet, preset and primitive builders fall
back cleanly to a built-in pure-Python watertight OBJ + Roblox Luau exporter
so the ZeroScript 3D pipeline works out of the box with zero npm/Sculta deps.
"""
from __future__ import annotations

import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORTS_DIR = os.path.join(HERE, "exports", "blender")
RUNTIME_BLENDER_DIR = os.path.join(HERE, "runtime", "blender")
LIVE_STATE_PATH = os.path.join(EXPORTS_DIR, "live_state.json")
LIVE_MESH_TMP_PATH = os.path.join(EXPORTS_DIR, "live_mesh_tmp.json")
INSTALL_STATE_PATH = os.path.join(EXPORTS_DIR, "blender_install_state.json")
SETTINGS_PATH = os.path.join(HERE, "app_settings.json")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
_MAX_LIVE_TRIS = 6000
_install_lock = threading.Lock()
_install_thread: threading.Thread | None = None
_FALLBACK_BLENDER_URL = "https://download.blender.org/release/Blender4.2/blender-4.2.8-windows-x64.zip"

_PART_COLORS = {
    "Crate_Core": "#475569",
    "Crate_Band_Bottom": "#38bdf8",
    "Crate_Band_Top": "#38bdf8",
    "Wall_Body": "#94a3b8",
    "Sword_Blade": "#cbd5e1",
    "Sword_Crossguard": "#f59e0b",
    "Sword_Grip": "#78350f",
    "Sword_Pommel": "#fbbf24",
    "Pillar_Base": "#d6d3d1",
    "Pillar_Shaft": "#e7e5e4",
    "Pillar_Capital": "#d6d3d1",
    "Turret_Base": "#334155",
    "Turret_Housing": "#475569",
    "Turret_Barrel_1": "#94a3b8",
    "Turret_Barrel_2": "#94a3b8",
}
_FALLBACK_PALETTE = ["#38bdf8", "#a78bfa", "#34d399", "#fbbf24", "#fb7185", "#94a3b8", "#f97316"]


def _part_color(name: str, idx: int = 0) -> str:
    if name in _PART_COLORS:
        return _PART_COLORS[name]
    low = (name or "").lower()
    if "merlon" in low or "stone" in low or "wall" in low:
        return "#94a3b8"
    if "blade" in low or "steel" in low or "barrel" in low:
        return "#cbd5e1"
    if "gold" in low or "guard" in low or "pommel" in low:
        return "#f59e0b"
    if "grip" in low or "wood" in low:
        return "#78350f"
    return _FALLBACK_PALETTE[idx % len(_FALLBACK_PALETTE)]


def _default_live_state() -> dict:
    return {
        "status": "idle",
        "step": "Waiting for AI 3D build...",
        "tool": "",
        "engine": "",
        "preset": "",
        "updatedAt": 0,
        "exportPath": "",
        "blendPath": "",
        "format": "",
        "triangles": 0,
        "vertices": 0,
        "parts": [],
        "log": [],
    }


def _read_live_state() -> dict:
    st = _default_live_state()
    try:
        if os.path.isfile(LIVE_STATE_PATH):
            with open(LIVE_STATE_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                st.update(raw)
    except Exception:
        pass
    return st


def _write_live_state(state: dict) -> None:
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=EXPORTS_DIR, suffix=".live.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, LIVE_STATE_PATH)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _serialize_parts(raw_parts: list[tuple[str, list, list]]) -> tuple[list[dict], int, int]:
    out: list[dict] = []
    total_tris = 0
    total_verts = 0
    remaining = _MAX_LIVE_TRIS
    for idx, (name, verts, faces) in enumerate(raw_parts):
        if remaining <= 0:
            break
        capped_faces = faces[:remaining]
        remaining -= len(capped_faces)
        clean_verts = [[round(float(x), 4), round(float(y), 4), round(float(z), 4)] for x, y, z in verts]
        clean_faces = [[int(a), int(b), int(c)] for a, b, c in capped_faces]
        total_verts += len(clean_verts)
        total_tris += len(clean_faces)
        out.append({
            "name": str(name),
            "color": _part_color(str(name), idx),
            "verts": clean_verts,
            "faces": clean_faces,
        })
    return out, total_verts, total_tris


def _update_live(
    status: str,
    step: str,
    tool: str | None = None,
    engine: str | None = None,
    preset: str | None = None,
    export_path: str | None = None,
    blend_path: str | None = None,
    fmt: str | None = None,
    parts: list[dict] | None = None,
    log_msg: str | None = None,
) -> dict:
    st = _read_live_state()
    st["status"] = status
    st["step"] = step
    if tool is not None:
        st["tool"] = tool
    if engine is not None:
        st["engine"] = engine
    if preset is not None:
        st["preset"] = preset
    if export_path is not None:
        st["exportPath"] = export_path
    if blend_path is not None:
        st["blendPath"] = blend_path
    if fmt is not None:
        st["format"] = fmt
    if parts is not None:
        st["parts"] = parts
        st["vertices"] = sum(len(p.get("verts") or []) for p in parts)
        st["triangles"] = sum(len(p.get("faces") or []) for p in parts)
    st["updatedAt"] = int(time.time() * 1000)
    if log_msg:
        stamp = time.strftime("%H:%M:%S")
        logs = list(st.get("log") or [])
        logs.append(f"[{stamp}] {log_msg}")
        st["log"] = logs[-30:]
    _write_live_state(st)
    return st


def _bpy_live_dump_snippet() -> str:
    tmp_path = LIVE_MESH_TMP_PATH.replace("\\", "/")
    return f"""
try:
    import json as _zs_json, bpy as _zs_bpy
    _zs_deps = _zs_bpy.context.evaluated_depsgraph_get()
    _zs_parts = []
    _zs_rem = {_MAX_LIVE_TRIS}
    for _zs_obj in _zs_bpy.context.scene.objects:
        if _zs_obj.type != 'MESH' or _zs_rem <= 0:
            continue
        _zs_eval = _zs_obj.evaluated_get(_zs_deps)
        _zs_me = _zs_eval.to_mesh()
        _zs_me.calc_loop_triangles()
        _zs_mw = _zs_obj.matrix_world
        # Convert Blender Z-up -> Roblox/canvas Y-up: (x, z, -y)
        _zs_verts = []
        for _v in _zs_me.vertices:
            _wv = _zs_mw @ _v.co
            _zs_verts.append([round(float(_wv.x), 4), round(float(_wv.z), 4), round(float(-_wv.y), 4)])
        _zs_faces = []
        for _tri in _zs_me.loop_triangles:
            if len(_zs_faces) >= _zs_rem:
                break
            _zs_faces.append([int(_tri.vertices[0]), int(_tri.vertices[1]), int(_tri.vertices[2])])
        _zs_rem -= len(_zs_faces)
        _zs_col = "#94a3b8"
        if _zs_obj.data.materials and _zs_obj.data.materials[0] and _zs_obj.data.materials[0].use_nodes:
            _bsdf = _zs_obj.data.materials[0].node_tree.nodes.get("Principled BSDF")
            if _bsdf:
                _rgba = _bsdf.inputs["Base Color"].default_value
                _zs_col = "#%02x%02x%02x" % (min(255, int(_rgba[0]*255)), min(255, int(_rgba[1]*255)), min(255, int(_rgba[2]*255)))
        _zs_parts.append({{"name": _zs_obj.name, "color": _zs_col, "verts": _zs_verts, "faces": _zs_faces}})
        _zs_eval.to_mesh_clear()
    with open({tmp_path!r}, "w", encoding="utf-8") as _zs_f:
        _zs_json.dump(_zs_parts, _zs_f)
except Exception as _zs_e:
    print("ZS_LIVE_DUMP_ERR:", _zs_e)
"""


def _consume_live_mesh_tmp() -> list[dict] | None:
    if not os.path.isfile(LIVE_MESH_TMP_PATH):
        return None
    try:
        with open(LIVE_MESH_TMP_PATH, "r", encoding="utf-8") as f:
            parts = json.load(f)
        return parts if isinstance(parts, list) else None
    except Exception:
        return None
    finally:
        try:
            os.remove(LIVE_MESH_TMP_PATH)
        except OSError:
            pass


def get_live_state() -> dict:
    st = _read_live_state()
    exports: list[dict] = []
    if os.path.isdir(EXPORTS_DIR):
        for fn in os.listdir(EXPORTS_DIR):
            if fn in ("live_state.json", "live_mesh_tmp.json") or fn.endswith(".live.tmp"):
                continue
            ext = os.path.splitext(fn)[1].lower().lstrip(".")
            if ext not in ("glb", "obj", "fbx", "blend"):
                continue
            fp = os.path.join(EXPORTS_DIR, fn)
            if not os.path.isfile(fp):
                continue
            try:
                stat = os.stat(fp)
                exports.append({
                    "name": fn,
                    "path": fp,
                    "format": ext,
                    "bytes": stat.st_size,
                    "modifiedAt": int(stat.st_mtime * 1000),
                })
            except OSError:
                continue
    exports.sort(key=lambda x: -x["modifiedAt"])
    return {"ok": True, **st, "exports": exports[:25]}


def clear_live_state() -> dict:
    st = _default_live_state()
    st["updatedAt"] = int(time.time() * 1000)
    _write_live_state(st)
    return {"ok": True, **st}


# ── Blender Executable Discovery ────────────────────────────────────────────

def _read_saved_blender_path() -> str:
    try:
        if os.path.isfile(SETTINGS_PATH):
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if isinstance(cfg, dict):
                return str(cfg.get("blenderPath") or "").strip().strip('"')
    except Exception:
        pass
    return ""


def find_blender_executable(override: str | None = None) -> str | None:
    candidates: list[str] = []
    for raw in (override, os.environ.get("ZS_BLENDER_PATH"), _read_saved_blender_path()):
        p = str(raw or "").strip().strip('"')
        if p:
            candidates.append(p)

    # Check ZeroScript's bundled portable Blender runtime FIRST
    if os.path.isdir(RUNTIME_BLENDER_DIR):
        if sys.platform == "win32":
            candidates.append(os.path.join(RUNTIME_BLENDER_DIR, "blender.exe"))
            candidates.extend(sorted(glob.glob(os.path.join(RUNTIME_BLENDER_DIR, "blender-*", "blender.exe")), reverse=True))
        elif sys.platform == "darwin":
            candidates.append(os.path.join(RUNTIME_BLENDER_DIR, "Blender.app", "Contents", "MacOS", "Blender"))
            candidates.extend(sorted(glob.glob(os.path.join(RUNTIME_BLENDER_DIR, "blender-*", "Blender.app", "Contents", "MacOS", "Blender")), reverse=True))
        else:
            candidates.append(os.path.join(RUNTIME_BLENDER_DIR, "blender"))
            candidates.extend(sorted(glob.glob(os.path.join(RUNTIME_BLENDER_DIR, "blender-*", "blender")), reverse=True))

    which_hit = shutil.which("blender")
    if which_hit:
        candidates.append(which_hit)

    if sys.platform == "win32":
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(var) or ""
            if not base:
                continue
            for pat in (
                os.path.join(base, "Blender Foundation", "Blender*", "blender.exe"),
                os.path.join(base, "Programs", "Blender Foundation", "Blender*", "blender.exe"),
                os.path.join(base, "Steam", "steamapps", "common", "Blender", "blender.exe"),
            ):
                hits = sorted(glob.glob(pat), reverse=True)
                candidates.extend(hits)
    elif sys.platform == "darwin":
        candidates.extend([
            "/Applications/Blender.app/Contents/MacOS/Blender",
            os.path.expanduser("~/Applications/Blender.app/Contents/MacOS/Blender"),
        ])
    else:
        candidates.extend(["/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender"])

    seen: set[str] = set()
    for c in candidates:
        norm = os.path.normcase(os.path.abspath(c))
        if norm in seen:
            continue
        seen.add(norm)
        if os.path.isfile(c):
            return c
    return None


def get_blender_version(exe: str | None) -> str:
    if not exe:
        return ""
    try:
        kwargs = {"capture_output": True, "text": True, "timeout": 10}
        if sys.platform == "win32":
            kwargs["creationflags"] = _NO_WINDOW
        res = subprocess.run([exe, "--version"], **kwargs)
        first = (res.stdout or "").splitlines()
        return first[0].strip() if first else ""
    except Exception:
        return ""


def get_install_state() -> dict:
    default = {
        "ok": True,
        "status": "idle",
        "progress": 0,
        "message": "",
        "version": "",
        "path": "",
    }
    try:
        if os.path.isfile(INSTALL_STATE_PATH):
            with open(INSTALL_STATE_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                default.update(raw)
    except Exception:
        pass
    exe = find_blender_executable()
    if exe and default["status"] not in ("downloading", "extracting"):
        default["status"] = "ready"
        default["progress"] = 100
        default["path"] = exe
        if not default.get("version"):
            default["version"] = get_blender_version(exe) or "Blender 4.2 LTS"
    return default


def _write_install_state(**fields) -> dict:
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    cur = get_install_state()
    cur.update(fields)
    cur["ok"] = cur.get("status") != "error"
    cur["updatedAt"] = int(time.time() * 1000)
    fd, tmp = tempfile.mkstemp(dir=EXPORTS_DIR, suffix=".inst.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False)
        os.replace(tmp, INSTALL_STATE_PATH)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return cur


def _resolve_latest_blender_url() -> tuple[str, str]:
    base = "https://download.blender.org/release/Blender4.2/"
    try:
        req = urllib.request.Request(base, headers={"User-Agent": "ZeroScript/2.3"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        matches = re.findall(r'blender-4\.2\.(\d+)-windows-x64\.zip', html)
        if matches:
            patch = max(set(matches), key=lambda x: int(x))
            fname = f"blender-4.2.{patch}-windows-x64.zip"
            return base + fname, f"4.2.{patch}"
    except Exception:
        pass
    return _FALLBACK_BLENDER_URL, "4.2.8"


def _do_install_portable_blender() -> dict:
    exe = find_blender_executable()
    if exe:
        ver = get_blender_version(exe) or "Blender"
        return _write_install_state(
            status="ready",
            progress=100,
            message=f"Ready ({ver})",
            version=ver,
            path=exe,
        )
    if sys.platform != "win32":
        return _write_install_state(
            status="error",
            progress=0,
            message="Automatic portable download currently supports Windows x64. Install Blender manually or set blenderPath.",
        )

    url, target_ver = _resolve_latest_blender_url()
    os.makedirs(RUNTIME_BLENDER_DIR, exist_ok=True)
    zip_path = os.path.join(RUNTIME_BLENDER_DIR, f"blender-{target_ver}-windows-x64.zip")
    try:
        _write_install_state(
            status="downloading",
            progress=1,
            message=f"Downloading Blender {target_ver} LTS...",
            version=f"Blender {target_ver}",
            path="",
        )
        req = urllib.request.Request(url, headers={"User-Agent": "ZeroScript/2.3"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            last_pct = 0
            with open(zip_path, "wb") as out:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total > 0:
                        pct = min(85, max(1, int((done / total) * 85)))
                        if pct >= last_pct + 2 or pct == 85:
                            last_pct = pct
                            mb_done = done / (1024 * 1024)
                            mb_tot = total / (1024 * 1024)
                            _write_install_state(
                                status="downloading",
                                progress=pct,
                                message=f"Downloading Blender {target_ver} LTS ({mb_done:.0f} / {mb_tot:.0f} MB)...",
                            )

        _write_install_state(
            status="extracting",
            progress=88,
            message=f"Extracting Blender {target_ver} LTS into ZeroScript runtime...",
        )
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = zf.infolist()
            total_m = max(1, len(members))
            for idx, m in enumerate(members, 1):
                # Strip top-level blender-4.2.x-windows-x64/ folder if present
                parts = m.filename.replace("\\", "/").split("/", 1)
                rel = parts[1] if len(parts) == 2 else parts[0]
                if not rel or rel.endswith("/"):
                    continue
                dest = os.path.abspath(os.path.join(RUNTIME_BLENDER_DIR, rel))
                if not dest.startswith(os.path.abspath(RUNTIME_BLENDER_DIR)):
                    continue
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with zf.open(m) as src, open(dest, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                if idx % 250 == 0 or idx == total_m:
                    epct = 88 + int((idx / total_m) * 10)
                    _write_install_state(
                        status="extracting",
                        progress=min(98, epct),
                        message=f"Extracting Blender {target_ver} LTS ({idx}/{total_m} files)...",
                    )

        try:
            os.remove(zip_path)
        except OSError:
            pass

        found = find_blender_executable()
        if not found:
            return _write_install_state(
                status="error",
                progress=0,
                message="Extracted archive but blender.exe was not found.",
            )
        ver = get_blender_version(found) or f"Blender {target_ver}"
        return _write_install_state(
            status="ready",
            progress=100,
            message=f"Installed built-in {ver}",
            version=ver,
            path=found,
        )
    except Exception as exc:
        try:
            if os.path.isfile(zip_path):
                os.remove(zip_path)
        except OSError:
            pass
        return _write_install_state(
            status="error",
            progress=0,
            message=f"Failed to install portable Blender: {exc}",
        )


def install_portable_blender(blocking: bool = False) -> dict:
    global _install_thread
    exe = find_blender_executable()
    if exe:
        ver = get_blender_version(exe) or "Blender"
        st = _write_install_state(
            status="ready",
            progress=100,
            message=f"Ready ({ver})",
            version=ver,
            path=exe,
        )
        return {"ok": True, "alreadyInstalled": True, **st}

    if blocking:
        with _install_lock:
            return _do_install_portable_blender()

    with _install_lock:
        if _install_thread is not None and _install_thread.is_alive():
            return get_install_state()

        def _worker():
            _do_install_portable_blender()

        _write_install_state(
            status="downloading",
            progress=1,
            message="Starting built-in Blender 4.2 LTS download...",
        )
        _install_thread = threading.Thread(target=_worker, daemon=True)
        _install_thread.start()
        return get_install_state()


def get_status(override_path: str | None = None) -> dict:
    exe = find_blender_executable(override_path)
    ver = get_blender_version(exe) if exe else ""
    bundled = bool(exe and os.path.abspath(exe).lower().startswith(os.path.abspath(RUNTIME_BLENDER_DIR).lower()))
    inst = get_install_state()
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    return {
        "ok": True,
        "installed": True,
        "blenderCliInstalled": bool(exe),
        "bundled": bundled,
        "mode": "blender-headless" if exe else "builtin-3d-engine",
        "path": exe or "",
        "runtimeDir": RUNTIME_BLENDER_DIR,
        "version": ver or "ZeroScript Built-in 3D Engine (full Blender 4.2 LTS downloading/available)",
        "exportsDir": EXPORTS_DIR,
        "presets": list(PRESET_META.keys()),
        "installState": inst,
    }


def _safe_slug(name: str, fallback: str = "asset") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(name or "").strip()).strip("_")
    return slug[:64] or fallback


def _safe_export_path(filename: str) -> str:
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    clean = os.path.basename(str(filename or "asset.glb").strip())
    if not clean or clean in (".", ".."):
        clean = "asset.glb"
    return os.path.abspath(os.path.join(EXPORTS_DIR, clean))


def _resolve_blend_path(path: str) -> str:
    raw = str(path or "").strip()
    if not raw:
        raise ValueError("A .blend file path is required.")
    if os.path.isabs(raw):
        return os.path.abspath(raw)
    return os.path.abspath(os.path.join(EXPORTS_DIR, raw))


# ── Headless Blender Preset bpy Scripts ─────────────────────────────────────

PRESET_META = {
    "crate": {"label": "Low-Poly Sci-Fi Supply Crate", "filename": "scifi_crate", "dims": (4.0, 4.0, 4.0)},
    "wall": {"label": "Modular Castle Battlement Wall", "filename": "castle_wall", "dims": (12.0, 10.0, 2.0)},
    "sword": {"label": "Stylized Fantasy Greatsword", "filename": "greatsword", "dims": (2.6, 8.2, 0.55)},
    "pillar": {"label": "Architectural Temple Pillar", "filename": "temple_pillar", "dims": (3.6, 14.0, 3.6)},
    "turret": {"label": "Heavy Mech Defense Turret", "filename": "mech_turret", "dims": (3.4, 3.2, 5.2)},
}


def build_preset_bpy(preset: str, out_base: str, fmt: str = "glb") -> str:
    p = preset if preset in PRESET_META else "crate"
    blend_path = f"{out_base}.blend".replace("\\", "/")
    exp_path = f"{out_base}.{fmt}".replace("\\", "/")

    common_header = """import bpy, bmesh, math, os
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 0.28  # 1 Blender unit ~= 1 Roblox stud

def make_mat(name, rgba, metallic=0.0, roughness=0.45):
    m = bpy.data.materials.new(name=name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
    return m

def add_bevel(obj, width=0.12, segments=2):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = 'ANGLE'
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)

def finalize_export(blend_file, export_file, fmt):
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    # Place assembly pivot flush at Y=0 / Z=0 base
    bpy.ops.wm.save_as_mainfile(filepath=blend_file)
    if fmt == 'glb':
        bpy.ops.export_scene.gltf(filepath=export_file, export_format='GLB', use_selection=True, export_yup=True)
    elif fmt == 'obj':
        if hasattr(bpy.ops.wm, 'obj_export'):
            bpy.ops.wm.obj_export(filepath=export_file, export_selected_objects=True, forward_axis='NEGATIVE_Z', up_axis='Y')
        else:
            bpy.ops.export_scene.obj(filepath=export_file, use_selection=True, axis_forward='-Z', axis_up='Y')
    elif fmt == 'fbx':
        bpy.ops.export_scene.fbx(filepath=export_file, use_selection=True, axis_forward='-Z', axis_up='Y', apply_scale_options='FBX_SCALE_ALL')
    tris = 0
    for obj in bpy.context.scene.objects:
        if obj.type == 'MESH':
            me = obj.data
            me.calc_loop_triangles()
            tris += len(me.loop_triangles)
    print(f"ZS_BLENDER_RESULT:{{'objects':{len(bpy.context.scene.objects)},'triangles':{tris},'blend':{blend_file!r},'export':{export_file!r}}}")
"""

    bodies = {
        "crate": """
mat_body = make_mat("CrateHull", (0.18, 0.22, 0.29, 1.0), metallic=0.25, roughness=0.45)
mat_trim = make_mat("CrateAccent", (0.22, 0.74, 0.97, 1.0), metallic=0.5, roughness=0.3)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 2.0))
core = bpy.context.active_object
core.name = "Crate_Core"
core.scale = (4.0, 4.0, 4.0)
core.data.materials.append(mat_body)
add_bevel(core, 0.08, 2)
for z in (0.35, 3.65):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, z))
    band = bpy.context.active_object
    band.name = f"Crate_Band_{int(z*10)}"
    band.scale = (4.22, 4.22, 0.45)
    band.data.materials.append(mat_trim)
    add_bevel(band, 0.05, 1)
""",
        "wall": """
mat_stone = make_mat("CastleStone", (0.48, 0.50, 0.54, 1.0), metallic=0.0, roughness=0.8)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 4.2))
wall = bpy.context.active_object
wall.name = "Wall_Body"
wall.scale = (12.0, 2.0, 8.4)
wall.data.materials.append(mat_stone)
add_bevel(wall, 0.04, 1)
for i in range(4):
    x = -4.5 + i * 3.0
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, 0, 9.2))
    merlon = bpy.context.active_object
    merlon.name = f"Merlon_{i+1}"
    merlon.scale = (1.6, 2.15, 1.8)
    merlon.data.materials.append(mat_stone)
    add_bevel(merlon, 0.05, 1)
""",
        "sword": """
mat_blade = make_mat("BladeSteel", (0.78, 0.84, 0.92, 1.0), metallic=0.85, roughness=0.22)
mat_guard = make_mat("GuardGold", (0.92, 0.68, 0.22, 1.0), metallic=0.9, roughness=0.25)
mat_grip = make_mat("GripLeather", (0.20, 0.14, 0.11, 1.0), metallic=0.0, roughness=0.75)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 5.2))
blade = bpy.context.active_object
blade.name = "Sword_Blade"
blade.scale = (0.75, 0.20, 6.2)
blade.data.materials.append(mat_blade)
add_bevel(blade, 0.06, 2)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 2.05))
guard = bpy.context.active_object
guard.name = "Sword_Crossguard"
guard.scale = (2.6, 0.52, 0.44)
guard.data.materials.append(mat_guard)
add_bevel(guard, 0.05, 1)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.18, depth=1.8, location=(0, 0, 1.0))
grip = bpy.context.active_object
grip.name = "Sword_Grip"
grip.data.materials.append(mat_grip)
bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.28, location=(0, 0, 0.25))
pommel = bpy.context.active_object
pommel.name = "Sword_Pommel"
pommel.data.materials.append(mat_guard)
""",
        "pillar": """
mat_marble = make_mat("TempleMarble", (0.86, 0.85, 0.80, 1.0), metallic=0.0, roughness=0.55)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=1.35, depth=11.8, location=(0, 0, 7.0))
shaft = bpy.context.active_object
shaft.name = "Pillar_Shaft"
shaft.data.materials.append(mat_marble)
for name, z in (("Pillar_Base", 0.6), ("Pillar_Capital", 13.4)):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, z))
    cap = bpy.context.active_object
    cap.name = name
    cap.scale = (3.6, 3.6, 1.2)
    cap.data.materials.append(mat_marble)
    add_bevel(cap, 0.06, 2)
""",
        "turret": """
mat_dark = make_mat("ArmorSlate", (0.20, 0.23, 0.28, 1.0), metallic=0.55, roughness=0.4)
mat_gun = make_mat("BarrelMetal", (0.42, 0.46, 0.52, 1.0), metallic=0.8, roughness=0.3)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=2.1, depth=1.3, location=(0, 0, 0.65))
base = bpy.context.active_object
base.name = "Turret_Base"
base.data.materials.append(mat_dark)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 2.0))
head = bpy.context.active_object
head.name = "Turret_Housing"
head.scale = (2.8, 3.2, 1.7)
head.data.materials.append(mat_dark)
add_bevel(head, 0.07, 2)
for i, x in enumerate((-0.6, 0.6)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.26, depth=4.0, location=(x, 2.5, 2.1), rotation=(math.pi / 2, 0, 0))
    bar = bpy.context.active_object
    bar.name = f"Turret_Barrel_{i+1}"
    bar.data.materials.append(mat_gun)
""",
    }
    return common_header + bodies[p] + f"\nfinalize_export({blend_path!r}, {exp_path!r}, {fmt!r})\n"


# ── Pure-Python Fallback Watertight OBJ Generator ───────────────────────────

def _box_mesh(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float):
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    verts = [
        (cx - hx, cy - hy, cz - hz), (cx + hx, cy - hy, cz - hz),
        (cx + hx, cy + hy, cz - hz), (cx - hx, cy + hy, cz - hz),
        (cx - hx, cy - hy, cz + hz), (cx + hx, cy - hy, cz + hz),
        (cx + hx, cy + hy, cz + hz), (cx - hx, cy + hy, cz + hz),
    ]
    faces = [
        (0, 3, 2), (0, 2, 1),
        (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4),
        (2, 3, 7), (2, 7, 6),
        (0, 4, 7), (0, 7, 3),
        (1, 2, 6), (1, 6, 5),
    ]
    return verts, faces


def _cyl_mesh(cx: float, cy: float, cz: float, r: float, h: float, segs: int = 12, axis: str = "y"):
    verts = []
    faces = []
    hh = h / 2.0
    for ring in (-hh, hh):
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            ca, sa = math.cos(ang) * r, math.sin(ang) * r
            if axis == "z":
                verts.append((cx + ca, cy + sa, cz + ring))
            elif axis == "x":
                verts.append((cx + ring, cy + ca, cz + sa))
            else:
                verts.append((cx + ca, cy + ring, cz + sa))
    bot_c = len(verts)
    verts.append((cx, cy - hh, cz) if axis == "y" else ((cx, cy, cz - hh) if axis == "z" else (cx - hh, cy, cz)))
    top_c = len(verts)
    verts.append((cx, cy + hh, cz) if axis == "y" else ((cx, cy, cz + hh) if axis == "z" else (cx + hh, cy, cz)))
    for i in range(segs):
        j = (i + 1) % segs
        b0, b1, t0, t1 = i, j, segs + i, segs + j
        faces.append((b0, b1, t1))
        faces.append((b0, t1, t0))
        faces.append((bot_c, b1, b0))
        faces.append((top_c, t0, t1))
    return verts, faces


def _sphere_mesh(cx: float, cy: float, cz: float, r: float, segs: int = 12, rings: int = 8):
    verts = []
    faces = []
    for ri in range(rings + 1):
        phi = math.pi * ri / rings
        y = math.cos(phi) * r
        sr = math.sin(phi) * r
        for si in range(segs):
            th = 2.0 * math.pi * si / segs
            verts.append((cx + math.cos(th) * sr, cy + y, cz + math.sin(th) * sr))
    for ri in range(rings):
        for si in range(segs):
            sj = (si + 1) % segs
            a = ri * segs + si
            b = ri * segs + sj
            c = (ri + 1) * segs + sj
            d = (ri + 1) * segs + si
            if ri > 0:
                faces.append((a, b, c))
            if ri < rings - 1:
                faces.append((a, c, d))
    return verts, faces


def _write_obj(path: str, parts: list[tuple[str, list, list]]) -> int:
    tris = 0
    v_off = 1
    lines = ["# Exported by ZeroScript Built-in Blender Fallback Pipeline (Y-up, stud scale)"]
    for name, verts, faces in parts:
        lines.append(f"o {name}")
        for x, y, z in verts:
            lines.append(f"v {x:.4f} {y:.4f} {z:.4f}")
        for a, b, c in faces:
            lines.append(f"f {a + v_off} {b + v_off} {c + v_off}")
            tris += 1
        v_off += len(verts)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return tris


def _fallback_preset_parts(preset: str) -> list[tuple[str, list, list]]:
    if preset == "wall":
        parts = [("Wall_Body", *_box_mesh(0, 4.2, 0, 12.0, 8.4, 2.0))]
        for i in range(4):
            parts.append((f"Merlon_{i+1}", *_box_mesh(-4.5 + i * 3.0, 9.2, 0, 1.6, 1.8, 2.15)))
        return parts
    if preset == "sword":
        return [
            ("Sword_Blade", *_box_mesh(0, 5.2, 0, 0.75, 6.2, 0.20)),
            ("Sword_Crossguard", *_box_mesh(0, 2.05, 0, 2.6, 0.44, 0.52)),
            ("Sword_Grip", *_cyl_mesh(0, 1.0, 0, 0.18, 1.8, 12, "y")),
            ("Sword_Pommel", *_sphere_mesh(0, 0.25, 0, 0.28, 10, 6)),
        ]
    if preset == "pillar":
        return [
            ("Pillar_Base", *_box_mesh(0, 0.6, 0, 3.6, 1.2, 3.6)),
            ("Pillar_Shaft", *_cyl_mesh(0, 7.0, 0, 1.35, 11.8, 12, "y")),
            ("Pillar_Capital", *_box_mesh(0, 13.4, 0, 3.6, 1.2, 3.6)),
        ]
    if preset == "turret":
        return [
            ("Turret_Base", *_cyl_mesh(0, 0.65, 0, 2.1, 1.3, 12, "y")),
            ("Turret_Housing", *_box_mesh(0, 2.0, 0, 2.8, 1.7, 3.2)),
            ("Turret_Barrel_1", *_cyl_mesh(-0.6, 2.1, 2.5, 0.26, 4.0, 10, "z")),
            ("Turret_Barrel_2", *_cyl_mesh(0.6, 2.1, 2.5, 0.26, 4.0, 10, "z")),
        ]
    return [
        ("Crate_Core", *_box_mesh(0, 2.0, 0, 4.0, 4.0, 4.0)),
        ("Crate_Band_Bottom", *_box_mesh(0, 0.35, 0, 4.22, 0.45, 4.22)),
        ("Crate_Band_Top", *_box_mesh(0, 3.65, 0, 4.22, 0.45, 4.22)),
    ]


# ── Headless Runner ─────────────────────────────────────────────────────────

def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    h = str(hex_str or "#94a3b8").strip().lstrip("#")
    if len(h) == 6:
        try:
            return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        except Exception:
            pass
    return (148, 163, 184)


def _luau_str(s: str) -> str:
    return json.dumps(str(s or ""))


def generate_roblox_push_luau(model_name: str, live_parts: list[dict] | None, export_path: str = "") -> str:
    parts = [p for p in (live_parts or []) if isinstance(p, dict) and p.get("verts")]
    if not parts:
        return ""
    safe_name = _safe_slug(model_name, "ZeroScriptModel")
    # Compute global min Y & X/Z center so the model sits grounded & centered
    g_min_x = g_min_y = g_min_z = 1e9
    g_max_x = g_max_y = g_max_z = -1e9
    bboxes = []
    for p in parts:
        vs = p.get("verts") or []
        xs = [float(v[0]) for v in vs]
        ys = [float(v[1]) for v in vs]
        zs = [float(v[2]) for v in vs]
        mnx, mxx = min(xs), max(xs)
        mny, mxy = min(ys), max(ys)
        mnz, mxz = min(zs), max(zs)
        g_min_x = min(g_min_x, mnx); g_max_x = max(g_max_x, mxx)
        g_min_y = min(g_min_y, mny); g_max_y = max(g_max_y, mxy)
        g_min_z = min(g_min_z, mnz); g_max_z = max(g_max_z, mxz)
        bboxes.append((p, mnx, mxx, mny, mxy, mnz, mxz))
    cx0 = (g_min_x + g_max_x) / 2.0
    cz0 = (g_min_z + g_max_z) / 2.0

    lines = [
        f"-- Auto-generated by ZeroScript Built-in Blender 4.2 LTS",
        f"local Selection = game:GetService('Selection')",
        f"local old = workspace:FindFirstChild({_luau_str(safe_name)})",
        f"if old then old:Destroy() end",
        f"local model = Instance.new('Model')",
        f"model.Name = {_luau_str(safe_name)}",
        f"model:SetAttribute('ZeroScriptBlendExport', {_luau_str(export_path)})",
        f"model:SetAttribute('ZeroScriptBuiltBy', 'Blender 4.2 LTS')",
        f"local cam = workspace.CurrentCamera",
        f"local basePos = Vector3.new(0, 0, -14)",
        f"if cam then",
        f"    local look = cam.CFrame.LookVector",
        f"    local flat = Vector3.new(look.X, 0, look.Z)",
        f"    if flat.Magnitude > 0.05 then flat = flat.Unit else flat = Vector3.new(0, 0, -1) end",
        f"    local p = cam.CFrame.Position + flat * 18",
        f"    basePos = Vector3.new(p.X, math.max(0, p.Y - 4), p.Z)",
        f"end",
        f"local parts = {{}}",
    ]
    for idx, (p, mnx, mxx, mny, mxy, mnz, mxz) in enumerate(bboxes[:120]):
        pname = str(p.get("name") or f"Part_{idx + 1}")
        low = pname.lower()
        sx = max(0.1, round(mxx - mnx, 3))
        sy = max(0.1, round(mxy - mny, 3))
        sz = max(0.1, round(mxz - mnz, 3))
        px = round(((mnx + mxx) / 2.0) - cx0, 3)
        py = round(((mny + mxy) / 2.0) - g_min_y, 3)
        pz = round(((mnz + mxz) / 2.0) - cz0, 3)
        r, g, b = _hex_to_rgb(p.get("color") or "#94a3b8")
        if any(k in low for k in ("glow", "neon", "emissive", "light", "strip", "energy", "holo")):
            mat = "Neon"
        elif any(k in low for k in ("gold", "bronze", "silver", "steel", "iron", "metal", "blade", "trim", "crown", "cap", "frame", "collar")):
            mat = "Metal"
        elif any(k in low for k in ("screen", "display", "glass")):
            mat = "Glass"
        else:
            mat = "SmoothPlastic"
        shape = "Block"
        if any(k in low for k in ("sphere", "orb", "pommel", "dome", "gem", "jewel")):
            shape = "Ball"
        lines.append(f"do")
        lines.append(f"    local part = Instance.new('Part')")
        lines.append(f"    part.Name = {_luau_str(pname)}")
        lines.append(f"    part.Shape = Enum.PartType.{shape}")
        lines.append(f"    part.Size = Vector3.new({sx}, {sy}, {sz})")
        lines.append(f"    part.CFrame = CFrame.new(basePos + Vector3.new({px}, {py}, {pz}))")
        lines.append(f"    part.Anchored = true")
        lines.append(f"    part.CanCollide = true")
        lines.append(f"    part.TopSurface = Enum.SurfaceType.Smooth")
        lines.append(f"    part.BottomSurface = Enum.SurfaceType.Smooth")
        lines.append(f"    part.Material = Enum.Material.{mat}")
        lines.append(f"    part.Color = Color3.fromRGB({r}, {g}, {b})")
        lines.append(f"    part.Parent = model")
        if any(k in low for k in ("screen", "display")) and max(sx, sz) > 2.0 and sy > 2.0:
            lines.append(f"    local sg = Instance.new('SurfaceGui')")
            lines.append(f"    sg.Face = Enum.NormalId.Front")
            lines.append(f"    sg.SizingMode = Enum.SurfaceGuiSizingMode.PixelsPerStud")
            lines.append(f"    sg.PixelsPerStud = 40")
            lines.append(f"    local bg = Instance.new('Frame', sg)")
            lines.append(f"    bg.Size = UDim2.fromScale(1, 1)")
            lines.append(f"    bg.BackgroundColor3 = Color3.fromRGB(15, 23, 42)")
            lines.append(f"    bg.BorderSizePixel = 0")
            lines.append(f"    local hdr = Instance.new('TextLabel', bg)")
            lines.append(f"    hdr.Size = UDim2.new(1, 0, 0.18, 0)")
            lines.append(f"    hdr.BackgroundColor3 = Color3.fromRGB(30, 41, 59)")
            lines.append(f"    hdr.Text = 'TOP PLAYERS'")
            lines.append(f"    hdr.TextColor3 = Color3.fromRGB(251, 191, 36)")
            lines.append(f"    hdr.TextScaled = true")
            lines.append(f"    hdr.Font = Enum.Font.GothamBold")
            lines.append(f"    local rows = {{'#1 Champion · 12,450', '#2 ProBuilder · 9,820', '#3 StarDev · 7,310', '#4 Ace · 5,900', '#5 Rookie · 4,210'}}")
            lines.append(f"    for i, txt in ipairs(rows) do")
            lines.append(f"        local lbl = Instance.new('TextLabel', bg)")
            lines.append(f"        lbl.Size = UDim2.new(0.9, 0, 0.13, 0)")
            lines.append(f"        lbl.Position = UDim2.new(0.05, 0, 0.2 + (i - 1) * 0.15, 0)")
            lines.append(f"        lbl.BackgroundColor3 = Color3.fromRGB(22, 31, 50)")
            lines.append(f"        lbl.Text = txt")
            lines.append(f"        lbl.TextColor3 = (i == 1 and Color3.fromRGB(251,191,36)) or (i == 2 and Color3.fromRGB(203,213,225)) or (i == 3 and Color3.fromRGB(217,119,6)) or Color3.fromRGB(226,232,240)")
            lines.append(f"        lbl.TextScaled = true")
            lines.append(f"        lbl.Font = Enum.Font.GothamSemibold")
            lines.append(f"    end")
            lines.append(f"    sg.Parent = part")
        lines.append(f"    table.insert(parts, part)")
        lines.append(f"end")
    lines.extend([
        f"if parts[1] then model.PrimaryPart = parts[1] end",
        f"model.Parent = workspace",
        f"pcall(function() Selection:Set({{model}}) end)",
        f"return 'Pushed ' .. model.Name .. ' (' .. #parts .. ' parts) into Workspace!'",
    ])
    return "\n".join(lines)


def get_live_push_luau(model_name: str | None = None) -> dict:
    st = _read_live_state()
    parts = st.get("parts") or []
    if not parts:
        return {"ok": False, "error": "No Live 3D Build model available to push yet."}
    exp = str(st.get("exportPath") or "")
    name = model_name or (os.path.splitext(os.path.basename(exp))[0] if exp else (st.get("preset") or "ZeroScriptModel"))
    code = generate_roblox_push_luau(name, parts, exp)
    return {
        "ok": True,
        "modelName": _safe_slug(name, "ZeroScriptModel"),
        "partCount": len(parts),
        "triangles": int(st.get("triangles") or 0),
        "exportPath": exp,
        "luau": code,
    }


def _run_bpy_script(exe: str, code: str, timeout: int = 90) -> tuple[int, str, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(code)
        script_path = tf.name
    try:
        kwargs = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": timeout}
        if sys.platform == "win32":
            kwargs["creationflags"] = _NO_WINDOW
        res = subprocess.run([exe, "--background", "--factory-startup", "--python-exit-code", "1", "--python", script_path], **kwargs)
        return res.returncode, res.stdout or "", res.stderr or ""
    finally:
        try:
            os.remove(script_path)
        except OSError:
            pass


# ── Tool Implementations ────────────────────────────────────────────────────

def create_preset(preset: str, filename: str | None = None, fmt: str = "glb", override_path: str | None = None) -> dict:
    p = str(preset or "crate").strip().lower()
    if p not in PRESET_META:
        return {"ok": False, "error": f"Unknown preset '{preset}'. Valid: {', '.join(PRESET_META)}"}
    ext = str(fmt or "glb").strip().lower().lstrip(".")
    if ext not in ("glb", "obj", "fbx"):
        ext = "glb"
    meta = PRESET_META[p]
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    slug = _safe_slug(filename or meta["filename"], meta["filename"])
    out_base = os.path.join(EXPORTS_DIR, slug)

    exe = find_blender_executable(override_path)
    if exe:
        _update_live("building", f"Running Blender headless preset '{p}'...", tool="blender_create_preset", engine="blender-headless", preset=p, fmt=ext, parts=[], log_msg=f"Starting headless Blender preset '{p}' -> {slug}.{ext}")
        code = build_preset_bpy(p, out_base, ext) + _bpy_live_dump_snippet()
        rc, out, err = _run_bpy_script(exe, code, timeout=120)
        exp_file = f"{out_base}.{ext}"
        blend_file = f"{out_base}.blend"
        if rc == 0 and os.path.isfile(exp_file):
            live_parts = _consume_live_mesh_tmp()
            tris = sum(len(x.get("faces") or []) for x in (live_parts or []))
            push_luau = generate_roblox_push_luau(slug, live_parts, exp_file)
            _update_live("ready", f"Exported {os.path.basename(exp_file)}", tool="blender_create_preset", engine="blender-headless", preset=p, export_path=exp_file, blend_path=blend_file if os.path.isfile(blend_file) else "", fmt=ext, parts=live_parts, log_msg=f"Exported {os.path.basename(exp_file)} ({os.path.getsize(exp_file)} bytes)")
            return {
                "ok": True,
                "engine": "blender-headless",
                "preset": p,
                "label": meta["label"],
                "exportPath": exp_file,
                "blendPath": blend_file if os.path.isfile(blend_file) else "",
                "format": ext,
                "bytes": os.path.getsize(exp_file),
                "partCount": len(live_parts or []),
                "triangles": tris,
                "robloxPushLuau": push_luau,
                "stdout": out[-1200:],
            }
        err_msg = f"Blender failed (exit {rc}): {(err or out)[-600:]}"
        _update_live("error", err_msg[:220], tool="blender_create_preset", engine="blender-headless", preset=p, log_msg=err_msg[:220])
        return {"ok": False, "error": err_msg}

    # Built-in pure-Python fallback -> watertight OBJ ready for Studio Importer
    obj_path = f"{out_base}.obj"
    raw_parts = _fallback_preset_parts(p)
    live_parts, _, _ = _serialize_parts(raw_parts)
    _update_live("building", f"Constructing {len(raw_parts)} parts for '{p}'...", tool="blender_create_preset", engine="builtin-python-fallback", preset=p, fmt="obj", parts=live_parts, log_msg=f"Building '{p}' ({len(raw_parts)} parts) via built-in OBJ fallback")
    tris = _write_obj(obj_path, raw_parts)
    _update_live("ready", f"Exported {os.path.basename(obj_path)}", tool="blender_create_preset", engine="builtin-python-fallback", preset=p, export_path=obj_path, blend_path="", fmt="obj", parts=live_parts, log_msg=f"Exported {os.path.basename(obj_path)} ({tris} tris, {os.path.getsize(obj_path)} bytes)")
    return {
        "ok": True,
        "engine": "builtin-python-fallback",
        "preset": p,
        "label": meta["label"],
        "exportPath": obj_path,
        "blendPath": "",
        "format": "obj",
        "triangles": tris,
        "bytes": os.path.getsize(obj_path),
        "note": "Blender executable not installed yet — generated watertight .obj via built-in fallback. Install Blender for .blend/.glb/.fbx export and custom bpy scripts.",
    }


def create_primitive(
    shape: str,
    name: str = "Primitive",
    size: list | None = None,
    location: list | None = None,
    fmt: str = "glb",
    override_path: str | None = None,
) -> dict:
    sh = str(shape or "box").strip().lower()
    if sh not in ("box", "cube", "cylinder", "sphere", "cone", "torus"):
        return {"ok": False, "error": f"Unsupported shape '{shape}'."}
    ext = str(fmt or "glb").strip().lower().lstrip(".")
    if ext not in ("glb", "obj", "fbx"):
        ext = "glb"
    sx, sy, sz = (float(size[0]), float(size[1]), float(size[2])) if isinstance(size, list) and len(size) >= 3 else (4.0, 4.0, 4.0)
    lx, ly, lz = (float(location[0]), float(location[1]), float(location[2])) if isinstance(location, list) and len(location) >= 3 else (0.0, sy / 2.0, 0.0)
    slug = _safe_slug(name, sh)
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    out_base = os.path.join(EXPORTS_DIR, slug)

    exe = find_blender_executable(override_path)
    if exe:
        blend_file = f"{out_base}.blend".replace("\\", "/")
        exp_file = f"{out_base}.{ext}".replace("\\", "/")
        op_map = {
            "box": "bpy.ops.mesh.primitive_cube_add(size=1.0)",
            "cube": "bpy.ops.mesh.primitive_cube_add(size=1.0)",
            "cylinder": "bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.5, depth=1.0)",
            "sphere": "bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=0.5)",
            "cone": "bpy.ops.mesh.primitive_cone_add(vertices=16, radius1=0.5, depth=1.0)",
            "torus": "bpy.ops.mesh.primitive_torus_add(major_radius=0.5, minor_radius=0.16)",
        }
        bpy_code = f"""import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.unit_settings.scale_length = 0.28
{op_map[sh]}
obj = bpy.context.active_object
obj.name = {slug!r}
obj.scale = ({sx}, {sz}, {sy})
obj.location = ({lx}, {lz}, {ly})
bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
bpy.ops.wm.save_as_mainfile(filepath={blend_file!r})
if {ext!r} == 'glb':
    bpy.ops.export_scene.gltf(filepath={exp_file!r}, export_format='GLB', use_selection=True, export_yup=True)
elif {ext!r} == 'obj':
    if hasattr(bpy.ops.wm, 'obj_export'):
        bpy.ops.wm.obj_export(filepath={exp_file!r}, export_selected_objects=True, forward_axis='NEGATIVE_Z', up_axis='Y')
    else:
        bpy.ops.export_scene.obj(filepath={exp_file!r}, use_selection=True, axis_forward='-Z', axis_up='Y')
else:
    bpy.ops.export_scene.fbx(filepath={exp_file!r}, use_selection=True, axis_forward='-Z', axis_up='Y')
print("EXPORTED", {exp_file!r})
"""
        rc, out, err = _run_bpy_script(exe, bpy_code + _bpy_live_dump_snippet(), timeout=90)
        if rc == 0 and os.path.isfile(f"{out_base}.{ext}"):
            live_parts = _consume_live_mesh_tmp()
            exp_file = f"{out_base}.{ext}"
            blend_file = f"{out_base}.blend"
            _update_live("ready", f"Exported {os.path.basename(exp_file)}", tool="blender_create_primitive", engine="blender-headless", preset=sh, export_path=exp_file, blend_path=blend_file if os.path.isfile(blend_file) else "", fmt=ext, parts=live_parts, log_msg=f"Created primitive '{slug}' -> {os.path.basename(exp_file)}")
            return {"ok": True, "engine": "blender-headless", "exportPath": exp_file, "blendPath": blend_file, "format": ext}
        err_msg = f"Blender error (exit {rc}): {(err or out)[-600:]}"
        _update_live("error", err_msg[:220], tool="blender_create_primitive", engine="blender-headless", preset=sh, log_msg=err_msg[:220])
        return {"ok": False, "error": err_msg}

    obj_path = f"{out_base}.obj"
    if sh in ("box", "cube"):
        part = (slug, *_box_mesh(lx, ly, lz, sx, sy, sz))
    elif sh == "cylinder":
        part = (slug, *_cyl_mesh(lx, ly, lz, min(sx, sz) / 2.0, sy, 16, "y"))
    else:
        part = (slug, *_sphere_mesh(lx, ly, lz, max(sx, sy, sz) / 2.0, 14, 10))
    live_parts, _, _ = _serialize_parts([part])
    _update_live("building", f"Constructing primitive '{slug}'...", tool="blender_create_primitive", engine="builtin-python-fallback", preset=sh, fmt="obj", parts=live_parts, log_msg=f"Building primitive '{slug}' ({sh})")
    tris = _write_obj(obj_path, [part])
    _update_live("ready", f"Exported {os.path.basename(obj_path)}", tool="blender_create_primitive", engine="builtin-python-fallback", preset=sh, export_path=obj_path, blend_path="", fmt="obj", parts=live_parts, log_msg=f"Exported {os.path.basename(obj_path)} ({tris} tris)")
    return {"ok": True, "engine": "builtin-python-fallback", "exportPath": obj_path, "format": "obj", "triangles": tris}


def run_blender_python(code: str, export_filename: str | None = None, override_path: str | None = None) -> dict:
    exe = find_blender_executable(override_path)
    if not exe:
        err_msg = "Blender executable not found. Install Blender or set its path in Studio Tools > Blender 3D, or use blender_create_preset / blender_create_primitive."
        _update_live("error", "Blender not installed for custom bpy", tool="blender_run_python", engine="none", log_msg=err_msg)
        return {"ok": False, "error": err_msg}
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    _update_live("building", "Executing custom Blender Python (bpy)...", tool="blender_run_python", engine="blender-headless", preset="custom", log_msg=f"Running custom bpy script ({len(str(code or ''))} chars)")
    header = f"import os, bpy\nEXPORTS_DIR = {EXPORTS_DIR!r}\nos.makedirs(EXPORTS_DIR, exist_ok=True)\n"
    footer = ""
    if export_filename:
        exp_path = _safe_export_path(export_filename).replace("\\", "/")
        ext = os.path.splitext(exp_path)[1].lower().lstrip(".")
        if ext == "glb":
            footer = f"\nbpy.ops.export_scene.gltf(filepath={exp_path!r}, export_format='GLB', export_yup=True)\nprint('ZS_EXPORT:', {exp_path!r})\n"
        elif ext == "obj":
            footer = f"\nif hasattr(bpy.ops.wm, 'obj_export'): bpy.ops.wm.obj_export(filepath={exp_path!r}, forward_axis='NEGATIVE_Z', up_axis='Y')\nelse: bpy.ops.export_scene.obj(filepath={exp_path!r})\nprint('ZS_EXPORT:', {exp_path!r})\n"
        elif ext == "fbx":
            footer = f"\nbpy.ops.export_scene.fbx(filepath={exp_path!r}, axis_forward='-Z', axis_up='Y')\nprint('ZS_EXPORT:', {exp_path!r})\n"
    rc, out, err = _run_bpy_script(exe, header + str(code or "") + footer + _bpy_live_dump_snippet(), timeout=120)
    combined_log = (err or "") + "\n" + (out or "")
    has_tb = "Traceback (most recent call last):" in combined_log
    live_parts = _consume_live_mesh_tmp() or []
    exp_ok = (not export_filename) or os.path.isfile(_safe_export_path(export_filename))
    final_exp = _safe_export_path(export_filename) if export_filename and os.path.isfile(_safe_export_path(export_filename)) else ""
    tris = sum(len(x.get("faces") or []) for x in live_parts)
    if rc == 0 and not has_tb and exp_ok and len(live_parts) > 0 and tris > 0:
        model_slug = os.path.splitext(os.path.basename(final_exp))[0] if final_exp else "ZeroScriptCustomModel"
        push_luau = generate_roblox_push_luau(model_slug, live_parts, final_exp)
        _update_live("ready", f"bpy finished ({len(live_parts)} parts, {tris} tris){f' -> {os.path.basename(final_exp)}' if final_exp else ''}", tool="blender_run_python", engine="blender-headless", preset="custom", export_path=final_exp, fmt=os.path.splitext(final_exp)[1].lstrip(".") if final_exp else "", parts=live_parts, log_msg=f"Custom bpy completed: {len(live_parts)} parts, {tris} tris{f' -> {os.path.basename(final_exp)}' if final_exp else ''}")
        return {
            "ok": True,
            "exitCode": rc,
            "partCount": len(live_parts),
            "triangles": tris,
            "robloxPushLuau": push_luau,
            "stdout": out[-4000:],
            "stderr": err[-2000:],
            "exportPath": final_exp,
        }
    if has_tb:
        tb_idx = combined_log.find("Traceback (most recent call last):")
        err_msg = combined_log[tb_idx:][-1800:]
    elif len(live_parts) == 0 or tris == 0:
        err_msg = "Blender script ran but produced 0 mesh parts/triangles! Ensure you create real mesh objects before exiting."
    elif not exp_ok:
        err_msg = f"Blender script exited without writing export file '{export_filename}'."
    else:
        err_msg = (err or out)[-1800:] or f"Blender exit {rc}"
    _update_live("error", err_msg[:220], tool="blender_run_python", engine="blender-headless", log_msg=f"bpy failed: {err_msg[:220]}")
    return {
        "ok": False,
        "exitCode": rc if rc != 0 else 1,
        "error": err_msg,
        "partCount": len(live_parts),
        "triangles": tris,
        "stdout": out[-2000:],
        "stderr": err[-2000:],
        "exportPath": final_exp,
    }


def export_blend(blend_path: str, output_filename: str | None = None, fmt: str = "glb") -> dict:
    exe = find_blender_executable()
    if not exe:
        return {"ok": False, "error": "Blender executable not found."}
    src = _resolve_blend_path(blend_path)
    if not os.path.isfile(src):
        return {"ok": False, "error": f".blend file not found: {src}"}
    ext = str(fmt or "glb").strip().lower().lstrip(".")
    if ext not in ("glb", "obj", "fbx"):
        ext = "glb"
    base = os.path.splitext(os.path.basename(output_filename or src))[0]
    exp_path = _safe_export_path(f"{base}.{ext}").replace("\\", "/")
    _update_live("building", f"Exporting {os.path.basename(src)} -> .{ext}...", tool="blender_export_mesh", engine="blender-headless", fmt=ext, log_msg=f"Exporting {os.path.basename(src)} -> {os.path.basename(exp_path)}")
    script = f"""import bpy
bpy.ops.wm.open_mainfile(filepath={src.replace(chr(92), '/')!r})
bpy.ops.object.select_all(action='SELECT')
if {ext!r} == 'glb':
    bpy.ops.export_scene.gltf(filepath={exp_path!r}, export_format='GLB', use_selection=True, export_yup=True)
elif {ext!r} == 'obj':
    if hasattr(bpy.ops.wm, 'obj_export'):
        bpy.ops.wm.obj_export(filepath={exp_path!r}, export_selected_objects=True, forward_axis='NEGATIVE_Z', up_axis='Y')
    else:
        bpy.ops.export_scene.obj(filepath={exp_path!r}, use_selection=True, axis_forward='-Z', axis_up='Y')
else:
    bpy.ops.export_scene.fbx(filepath={exp_path!r}, use_selection=True, axis_forward='-Z', axis_up='Y')
print('ZS_EXPORT:', {exp_path!r})
"""
    rc, out, err = _run_bpy_script(exe, script + _bpy_live_dump_snippet(), timeout=120)
    if rc == 0 and os.path.isfile(exp_path):
        live_parts = _consume_live_mesh_tmp()
        _update_live("ready", f"Exported {os.path.basename(exp_path)}", tool="blender_export_mesh", engine="blender-headless", export_path=exp_path, blend_path=src, fmt=ext, parts=live_parts, log_msg=f"Exported {os.path.basename(exp_path)}")
        return {"ok": True, "exportPath": exp_path, "format": ext, "bytes": os.path.getsize(exp_path)}
    err_msg = (err or out)[-800:] or f"Blender exit {rc}"
    _update_live("error", err_msg[:220], tool="blender_export_mesh", engine="blender-headless", log_msg=err_msg[:220])
    return {"ok": False, "error": err_msg}


def inspect_blend(blend_path: str) -> dict:
    exe = find_blender_executable()
    if not exe:
        return {"ok": False, "error": "Blender executable not found."}
    src = _resolve_blend_path(blend_path)
    if not os.path.isfile(src):
        return {"ok": False, "error": f".blend file not found: {src}"}
    script = f"""import bpy, json
bpy.ops.wm.open_mainfile(filepath={src.replace(chr(92), '/')!r})
objs = []
for o in bpy.context.scene.objects:
    info = {{"name": o.name, "type": o.type, "dimensions": [round(x, 3) for x in o.dimensions]}}
    if o.type == 'MESH':
        me = o.data
        me.calc_loop_triangles()
        info["verts"] = len(me.vertices)
        info["tris"] = len(me.loop_triangles)
        info["materials"] = [m.name for m in me.materials if m]
        info["uvLayers"] = [uv.name for uv in me.uv_layers]
    objs.append(info)
print("ZS_INSPECT:" + json.dumps({{"objects": objs}}))
"""
    rc, out, err = _run_bpy_script(exe, script, timeout=60)
    if rc != 0:
        return {"ok": False, "error": (err or out)[-800:]}
    for line in reversed(out.splitlines()):
        if line.startswith("ZS_INSPECT:"):
            try:
                return {"ok": True, **json.loads(line[len("ZS_INSPECT:"):])}
            except Exception:
                break
    return {"ok": True, "raw": out[-1500:]}


# ── MCP Tool Definitions & JSON-RPC Loop ────────────────────────────────────

TOOLS = [
    {
        "name": "blender_status",
        "description": "Check built-in Blender detection (installed path, version, headless vs fallback mode, exports folder, and preset list).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "blender_create_preset",
        "description": "Generate a Roblox-scaled 3D asset preset (crate, wall, sword, pillar, turret) via headless Blender (.blend+.glb/.obj/.fbx) or built-in watertight .obj fallback.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {"type": "string", "enum": ["crate", "wall", "sword", "pillar", "turret"], "description": "Asset preset to build"},
                "filename": {"type": "string", "description": "Base output filename without extension"},
                "format": {"type": "string", "enum": ["glb", "obj", "fbx"], "description": "Export format (default glb)"},
            },
            "required": ["preset"],
        },
    },
    {
        "name": "blender_create_primitive",
        "description": "Create a Roblox-scaled primitive mesh (box, cylinder, sphere, cone, torus) and export it cleanly to exports/blender/.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "shape": {"type": "string", "enum": ["box", "cylinder", "sphere", "cone", "torus"]},
                "name": {"type": "string"},
                "size": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] dimensions in studs"},
                "location": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] position in studs"},
                "format": {"type": "string", "enum": ["glb", "obj", "fbx"]},
            },
            "required": ["shape"],
        },
    },
    {
        "name": "blender_run_python",
        "description": "Execute a headless Blender bpy Python script (requires Blender installed). Optionally exports the scene to exports/blender/<export_filename>.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python bpy code to run in Blender --background"},
                "export_filename": {"type": "string", "description": "Optional filename (.glb/.obj/.fbx) inside exports/blender/"},
            },
            "required": ["code"],
        },
    },
    {
        "name": "blender_export_mesh",
        "description": "Export an existing .blend file to Roblox-ready .glb, .obj, or .fbx inside exports/blender/.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "blend_path": {"type": "string"},
                "output_filename": {"type": "string"},
                "format": {"type": "string", "enum": ["glb", "obj", "fbx"]},
            },
            "required": ["blend_path"],
        },
    },
    {
        "name": "blender_inspect_blend",
        "description": "Inspect objects, vertices, triangles, materials, dimensions, and UV layers inside a .blend file.",
        "inputSchema": {
            "type": "object",
            "properties": {"blend_path": {"type": "string"}},
            "required": ["blend_path"],
        },
    },
]


def _dispatch(name: str, args: dict) -> tuple[bool, dict]:
    if name == "blender_status":
        res = get_status()
        return True, res
    if name == "blender_create_preset":
        res = create_preset(args.get("preset", "crate"), args.get("filename"), args.get("format", "glb"))
        return bool(res.get("ok")), res
    if name == "blender_create_primitive":
        res = create_primitive(args.get("shape", "box"), args.get("name", "Primitive"), args.get("size"), args.get("location"), args.get("format", "glb"))
        return bool(res.get("ok")), res
    if name == "blender_run_python":
        res = run_blender_python(args.get("code", ""), args.get("export_filename"))
        return bool(res.get("ok")), res
    if name == "blender_export_mesh":
        res = export_blend(args.get("blend_path", ""), args.get("output_filename"), args.get("format", "glb"))
        return bool(res.get("ok")), res
    if name == "blender_inspect_blend":
        res = inspect_blend(args.get("blend_path", ""))
        return bool(res.get("ok")), res
    return False, {"ok": False, "error": f"Unknown Blender tool: {name}"}


def _send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    os.makedirs(EXPORTS_DIR, exist_ok=True)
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
                    "serverInfo": {"name": "zeroscript-blender-builtin", "version": "1.0.0"},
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

