# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Animation Studio Engine.

Provides:
  - R15, R6, Viewmodel, and Quadruped joint hierarchy schemas.
  - 16 mathematical procedural & combat keyframe animation presets.
  - Parametric clip generation (duration, speed, intensity, overshoot, loop, priority).
  - Left<->Right pose mirroring.
  - Dual Luau compilers:
      1) Roblox KeyframeSequence builder (for Animation Editor / publishing)
      2) Standalone --!strict zero-asset-ID runtime Motor6D procedural module
  - Persistent clip library in exports/animations/.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORTS_DIR = os.path.join(HERE, "exports", "animations")
LIBRARY_PATH = os.path.join(EXPORTS_DIR, "library.json")

RIG_SCHEMAS: dict[str, dict[str, Any]] = {
    "R15": {
        "name": "R15 Humanoid",
        "root": "Root",
        "joints": [
            {"id": "Root", "part": "LowerTorso", "parent": None},
            {"id": "Waist", "part": "UpperTorso", "parent": "Root"},
            {"id": "Neck", "part": "Head", "parent": "Waist"},
            {"id": "LeftShoulder", "part": "LeftUpperArm", "parent": "Waist"},
            {"id": "LeftElbow", "part": "LeftLowerArm", "parent": "LeftShoulder"},
            {"id": "LeftWrist", "part": "LeftHand", "parent": "LeftElbow"},
            {"id": "RightShoulder", "part": "RightUpperArm", "parent": "Waist"},
            {"id": "RightElbow", "part": "RightLowerArm", "parent": "RightShoulder"},
            {"id": "RightWrist", "part": "RightHand", "parent": "RightElbow"},
            {"id": "LeftHip", "part": "LeftUpperLeg", "parent": "Root"},
            {"id": "LeftKnee", "part": "LeftLowerLeg", "parent": "LeftHip"},
            {"id": "LeftAnkle", "part": "LeftFoot", "parent": "LeftKnee"},
            {"id": "RightHip", "part": "RightUpperLeg", "parent": "Root"},
            {"id": "RightKnee", "part": "RightLowerLeg", "parent": "RightHip"},
            {"id": "RightAnkle", "part": "RightFoot", "parent": "RightKnee"},
        ],
    },
    "R6": {
        "name": "R6 Classic",
        "root": "Root",
        "joints": [
            {"id": "Root", "part": "Torso", "parent": None},
            {"id": "Neck", "part": "Head", "parent": "Root"},
            {"id": "LeftShoulder", "part": "Left Arm", "parent": "Root"},
            {"id": "RightShoulder", "part": "Right Arm", "parent": "Root"},
            {"id": "LeftHip", "part": "Left Leg", "parent": "Root"},
            {"id": "RightHip", "part": "Right Leg", "parent": "Root"},
        ],
    },
    "Viewmodel": {
        "name": "FPS Viewmodel",
        "root": "CameraRoot",
        "joints": [
            {"id": "CameraRoot", "part": "RootPart", "parent": None},
            {"id": "LeftArm", "part": "LeftArm", "parent": "CameraRoot"},
            {"id": "RightArm", "part": "RightArm", "parent": "CameraRoot"},
            {"id": "WeaponGrip", "part": "Weapon", "parent": "RightArm"},
        ],
    },
    "Quadruped": {
        "name": "Quadruped Creature",
        "root": "Root",
        "joints": [
            {"id": "Root", "part": "Pelvis", "parent": None},
            {"id": "Spine", "part": "Torso", "parent": "Root"},
            {"id": "Neck", "part": "Head", "parent": "Spine"},
            {"id": "Tail", "part": "Tail", "parent": "Root"},
            {"id": "FrontLeftLeg", "part": "FrontLeftLeg", "parent": "Spine"},
            {"id": "FrontRightLeg", "part": "FrontRightLeg", "parent": "Spine"},
            {"id": "BackLeftLeg", "part": "BackLeftLeg", "parent": "Root"},
            {"id": "BackRightLeg", "part": "BackRightLeg", "parent": "Root"},
        ],
    },
}

VALID_PRIORITIES = ("Core", "Idle", "Movement", "Action", "Action2", "Action3", "Action4")
VALID_EASINGS = ("Linear", "Constant", "Elastic", "Cubic", "Bounce", "CubicV2")

ANIMATION_PRESETS: list[dict[str, Any]] = [
    {"id": "heroic_idle", "name": "Heroic Breathing Idle", "category": "Locomotion", "rig": "R15", "duration": 2.4, "loop": True, "priority": "Idle", "description": "Subtle chest breathing, relaxed shoulder drop, and grounded combat stance."},
    {"id": "tactical_walk", "name": "Tactical Walk Cycle", "category": "Locomotion", "rig": "R15", "duration": 1.0, "loop": True, "priority": "Movement", "description": "Crisp opposing hip/torso walk cycle with knee bend and arm swing."},
    {"id": "apex_sprint", "name": "Apex Lean Sprint", "category": "Locomotion", "rig": "R15", "duration": 0.62, "loop": True, "priority": "Movement", "description": "Aggressive forward-leaning sprint with high knee drive and pumped elbows."},
    {"id": "parkour_slide", "name": "Parkour Power Slide", "category": "Movement", "rig": "R15", "duration": 0.75, "loop": False, "priority": "Action", "description": "Low lateral drop slide with extended lead leg and stabilizing arm."},
    {"id": "double_jump_flip", "name": "Double Jump Front Flip", "category": "Movement", "rig": "R15", "duration": 0.65, "loop": False, "priority": "Action", "description": "Tucked 360-degree somersault with crisp exit flare."},
    {"id": "sword_combo_3hit", "name": "3-Hit Sword Combo", "category": "Combat", "rig": "R15", "duration": 1.15, "loop": False, "priority": "Action", "description": "Anticipated diagonal slash, reverse cross-cut, and overhead finisher."},
    {"id": "heavy_greatsword_slam", "name": "Heavy Greatsword Slam", "category": "Combat", "rig": "R15", "duration": 1.25, "loop": False, "priority": "Action2", "description": "High overhead windup, explosive downward cleave, and grounded follow-through."},
    {"id": "katana_quickdraw", "name": "Katana Iai Quickdraw", "category": "Combat", "rig": "R15", "duration": 0.85, "loop": False, "priority": "Action", "description": "Crouched sheath coil exploding into a horizontal flash draw."},
    {"id": "parry_riposte", "name": "Parry & Riposte Guard", "category": "Combat", "rig": "R15", "duration": 0.7, "loop": False, "priority": "Action", "description": "Raised angled block deflecting cleanly into a counter thrust."},
    {"id": "dual_pistol_recoil", "name": "Dual Pistol Recoil", "category": "Combat", "rig": "Viewmodel", "duration": 0.45, "loop": False, "priority": "Action", "description": "Snappy alternating muzzle kickback and damped wrist recovery."},
    {"id": "hit_stagger", "name": "Heavy Hit Stagger", "category": "Reactions", "rig": "R15", "duration": 0.55, "loop": False, "priority": "Action3", "description": "High-impact chest recoil with whipping neck and recovery brace."},
    {"id": "victory_emote", "name": "Champion Victory Emote", "category": "Emotes", "rig": "R15", "duration": 1.8, "loop": True, "priority": "Action4", "description": "Celebratory arm pump, confident hip sway, and proud chin lift."},
    {"id": "boss_roar", "name": "Boss Enrage Roar", "category": "Creature", "rig": "R15", "duration": 1.6, "loop": False, "priority": "Action4", "description": "Deep coiled crouch erupting upward with flared arms and shaking head."},
    {"id": "chest_celebration", "name": "Loot Chest Celebration", "category": "Emotes", "rig": "R15", "duration": 1.4, "loop": False, "priority": "Action", "description": "Excited hop with outstretched arms and delighted lean."},
    {"id": "floating_meditate", "name": "Floating Levitation", "category": "Emotes", "rig": "R15", "duration": 2.6, "loop": True, "priority": "Idle", "description": "Cross-legged hover bobbing smoothly with serene outstretched palms."},
    {"id": "quadruped_gallop", "name": "Quadruped Wolf Gallop", "category": "Creature", "rig": "Quadruped", "duration": 0.58, "loop": True, "priority": "Movement", "description": "Bounding spine flex with opposing front/rear leg stride and tail whip."},
]


def _empty_pose(rig_type: str) -> dict[str, dict[str, list[float]]]:
    schema = RIG_SCHEMAS.get(rig_type, RIG_SCHEMAS["R15"])
    return {j["id"]: {"pos": [0.0, 0.0, 0.0], "rot": [0.0, 0.0, 0.0]} for j in schema["joints"]}


def _make_pose(rig_type: str, overrides: dict[str, dict[str, list[float]]]) -> dict[str, dict[str, list[float]]]:
    pose = _empty_pose(rig_type)
    for jid, data in overrides.items():
        if jid in pose:
            if "pos" in data:
                pose[jid]["pos"] = [round(float(x), 3) for x in data["pos"][:3]]
            if "rot" in data:
                pose[jid]["rot"] = [round(float(x), 2) for x in data["rot"][:3]]
        elif rig_type == "R6":
            # Map common R15 overrides gracefully onto R6
            mapping = {"Waist": "Root", "LeftElbow": "LeftShoulder", "RightElbow": "RightShoulder", "LeftKnee": "LeftHip", "RightKnee": "RightHip"}
            target = mapping.get(jid)
            if target and target in pose and "rot" in data:
                cur = pose[target]["rot"]
                pose[target]["rot"] = [round(cur[i] + float(data["rot"][i]) * 0.6, 2) for i in range(3)]
    return pose


def _scale_pose(poses: dict[str, dict[str, list[float]]], intensity: float) -> dict[str, dict[str, list[float]]]:
    out = {}
    for jid, d in poses.items():
        out[jid] = {
            "pos": [round(v * intensity, 3) for v in d["pos"]],
            "rot": [round(v * intensity, 2) for v in d["rot"]],
        }
    return out


def mirror_pose(poses: dict[str, dict[str, list[float]]]) -> dict[str, dict[str, list[float]]]:
    """Mirror a pose dictionary left<->right cleanly."""
    swaps = {
        "LeftShoulder": "RightShoulder", "RightShoulder": "LeftShoulder",
        "LeftElbow": "RightElbow", "RightElbow": "LeftElbow",
        "LeftWrist": "RightWrist", "RightWrist": "LeftWrist",
        "LeftHip": "RightHip", "RightHip": "LeftHip",
        "LeftKnee": "RightKnee", "RightKnee": "LeftKnee",
        "LeftAnkle": "RightAnkle", "RightAnkle": "LeftAnkle",
        "LeftArm": "RightArm", "RightArm": "LeftArm",
        "FrontLeftLeg": "FrontRightLeg", "FrontRightLeg": "FrontLeftLeg",
        "BackLeftLeg": "BackRightLeg", "BackRightLeg": "BackLeftLeg",
    }
    out: dict[str, dict[str, list[float]]] = {}
    for jid, val in poses.items():
        target = swaps.get(jid, jid)
        px, py, pz = val.get("pos", [0.0, 0.0, 0.0])
        rx, ry, rz = val.get("rot", [0.0, 0.0, 0.0])
        out[target] = {
            "pos": [round(-float(px), 3), round(float(py), 3), round(float(pz), 3)],
            "rot": [round(float(rx), 2), round(-float(ry), 2), round(-float(rz), 2)],
        }
    return out


def list_presets() -> list[dict[str, Any]]:
    return copy.deepcopy(ANIMATION_PRESETS)


def list_rig_schemas() -> dict[str, Any]:
    return copy.deepcopy(RIG_SCHEMAS)


def _generate_kf_frames(preset_id: str, rig: str, dur: float, intensity: float, overshoot: float) -> list[dict[str, Any]]:
    ov = 1.0 + max(0.0, min(0.6, overshoot))

    def kf(frac: float, ov_map: dict[str, Any], easing: str = "Cubic", direction: str = "Out") -> dict[str, Any]:
        return {
            "time": round(dur * frac, 4),
            "easing": easing,
            "direction": direction,
            "poses": _scale_pose(_make_pose(rig, ov_map), intensity),
        }

    if preset_id == "tactical_walk":
        return [
            kf(0.0, {"Root": {"pos": [0, -0.05, 0]}, "Waist": {"rot": [-4, -8, 0]}, "Neck": {"rot": [4, 6, 0]}, "LeftHip": {"rot": [26, 0, 0]}, "LeftKnee": {"rot": [-12, 0, 0]}, "RightHip": {"rot": [-24, 0, 0]}, "RightKnee": {"rot": [-22, 0, 0]}, "LeftShoulder": {"rot": [-22, 0, -4]}, "RightShoulder": {"rot": [24, 0, 4]}, "LeftElbow": {"rot": [18, 0, 0]}, "RightElbow": {"rot": [28, 0, 0]}}, "Cubic", "InOut"),
            kf(0.25, {"Root": {"pos": [0, 0.08, 0]}, "Waist": {"rot": [-5, 0, 0]}, "LeftHip": {"rot": [0, 0, 0]}, "LeftKnee": {"rot": [-6, 0, 0]}, "RightHip": {"rot": [8, 0, 0]}, "RightKnee": {"rot": [-42, 0, 0]}, "LeftShoulder": {"rot": [0, 0, -5]}, "RightShoulder": {"rot": [0, 0, 5]}}, "Linear", "InOut"),
            kf(0.5, {"Root": {"pos": [0, -0.05, 0]}, "Waist": {"rot": [-4, 8, 0]}, "Neck": {"rot": [4, -6, 0]}, "LeftHip": {"rot": [-24, 0, 0]}, "LeftKnee": {"rot": [-22, 0, 0]}, "RightHip": {"rot": [26, 0, 0]}, "RightKnee": {"rot": [-12, 0, 0]}, "LeftShoulder": {"rot": [24, 0, -4]}, "RightShoulder": {"rot": [-22, 0, 4]}, "LeftElbow": {"rot": [28, 0, 0]}, "RightElbow": {"rot": [18, 0, 0]}}, "Cubic", "InOut"),
            kf(0.75, {"Root": {"pos": [0, 0.08, 0]}, "Waist": {"rot": [-5, 0, 0]}, "LeftHip": {"rot": [8, 0, 0]}, "LeftKnee": {"rot": [-42, 0, 0]}, "RightHip": {"rot": [0, 0, 0]}, "RightKnee": {"rot": [-6, 0, 0]}, "LeftShoulder": {"rot": [0, 0, -5]}, "RightShoulder": {"rot": [0, 0, 5]}}, "Linear", "InOut"),
            kf(1.0, {"Root": {"pos": [0, -0.05, 0]}, "Waist": {"rot": [-4, -8, 0]}, "Neck": {"rot": [4, 6, 0]}, "LeftHip": {"rot": [26, 0, 0]}, "LeftKnee": {"rot": [-12, 0, 0]}, "RightHip": {"rot": [-24, 0, 0]}, "RightKnee": {"rot": [-22, 0, 0]}, "LeftShoulder": {"rot": [-22, 0, -4]}, "RightShoulder": {"rot": [24, 0, 4]}, "LeftElbow": {"rot": [18, 0, 0]}, "RightElbow": {"rot": [28, 0, 0]}}, "Cubic", "InOut"),
        ]

    if preset_id == "apex_sprint":
        return [
            kf(0.0, {"Root": {"pos": [0, -0.14, 0], "rot": [-18, 0, 0]}, "Waist": {"rot": [-8, -14, 0]}, "Neck": {"rot": [18, 12, 0]}, "LeftHip": {"rot": [54, 0, 0]}, "LeftKnee": {"rot": [-68, 0, 0]}, "RightHip": {"rot": [-48, 0, 0]}, "RightKnee": {"rot": [-32, 0, 0]}, "LeftShoulder": {"rot": [-48, 0, -10]}, "LeftElbow": {"rot": [72, 0, 0]}, "RightShoulder": {"rot": [58, 0, 10]}, "RightElbow": {"rot": [86, 0, 0]}}, "Cubic", "InOut"),
            kf(0.25, {"Root": {"pos": [0, 0.24, 0], "rot": [-20, 0, 0]}, "Waist": {"rot": [-6, 0, 0]}, "LeftHip": {"rot": [12, 0, 0]}, "LeftKnee": {"rot": [-95, 0, 0]}, "RightHip": {"rot": [18, 0, 0]}, "RightKnee": {"rot": [-20, 0, 0]}}, "Linear", "InOut"),
            kf(0.5, {"Root": {"pos": [0, -0.14, 0], "rot": [-18, 0, 0]}, "Waist": {"rot": [-8, 14, 0]}, "Neck": {"rot": [18, -12, 0]}, "LeftHip": {"rot": [-48, 0, 0]}, "LeftKnee": {"rot": [-32, 0, 0]}, "RightHip": {"rot": [54, 0, 0]}, "RightKnee": {"rot": [-68, 0, 0]}, "LeftShoulder": {"rot": [58, 0, -10]}, "LeftElbow": {"rot": [86, 0, 0]}, "RightShoulder": {"rot": [-48, 0, 10]}, "RightElbow": {"rot": [72, 0, 0]}}, "Cubic", "InOut"),
            kf(1.0, {"Root": {"pos": [0, -0.14, 0], "rot": [-18, 0, 0]}, "Waist": {"rot": [-8, -14, 0]}, "Neck": {"rot": [18, 12, 0]}, "LeftHip": {"rot": [54, 0, 0]}, "LeftKnee": {"rot": [-68, 0, 0]}, "RightHip": {"rot": [-48, 0, 0]}, "RightKnee": {"rot": [-32, 0, 0]}, "LeftShoulder": {"rot": [-48, 0, -10]}, "LeftElbow": {"rot": [72, 0, 0]}, "RightShoulder": {"rot": [58, 0, 10]}, "RightElbow": {"rot": [86, 0, 0]}}, "Cubic", "InOut"),
        ]

    if preset_id == "parkour_slide":
        return [
            kf(0.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [-8, 0, 0]}}, "Cubic", "In"),
            kf(0.22, {"Root": {"pos": [0, -1.15, 0], "rot": [58, -14, 8]}, "Waist": {"rot": [-12, 18, 0]}, "Neck": {"rot": [-38, -8, 0]}, "RightHip": {"rot": [26, 0, 0]}, "RightKnee": {"rot": [-6, 0, 0]}, "LeftHip": {"rot": [48, 0, -12]}, "LeftKnee": {"rot": [-108, 0, 0]}, "LeftShoulder": {"rot": [-35, 0, -32]}, "RightShoulder": {"rot": [18, 0, 42]}}, "Cubic", "Out"),
            kf(0.75, {"Root": {"pos": [0, -1.08, 0], "rot": [54, -12, 6]}, "Waist": {"rot": [-10, 16, 0]}, "Neck": {"rot": [-36, -6, 0]}, "RightHip": {"rot": [24, 0, 0]}, "LeftHip": {"rot": [44, 0, -10]}, "LeftKnee": {"rot": [-102, 0, 0]}, "LeftShoulder": {"rot": [-30, 0, -28]}, "RightShoulder": {"rot": [16, 0, 38]}}, "Linear", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0], "rot": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "double_jump_flip":
        return [
            kf(0.0, {"Root": {"pos": [0, -0.35, 0], "rot": [0, 0, 0]}, "LeftHip": {"rot": [35, 0, 0]}, "LeftKnee": {"rot": [-55, 0, 0]}, "RightHip": {"rot": [35, 0, 0]}, "RightKnee": {"rot": [-55, 0, 0]}}, "Cubic", "In"),
            kf(0.28, {"Root": {"pos": [0, 0.45, 0], "rot": [-120, 0, 0]}, "Waist": {"rot": [-25, 0, 0]}, "LeftHip": {"rot": [90, 0, 0]}, "LeftKnee": {"rot": [-115, 0, 0]}, "RightHip": {"rot": [90, 0, 0]}, "RightKnee": {"rot": [-115, 0, 0]}, "LeftShoulder": {"rot": [65, 0, -15]}, "RightShoulder": {"rot": [65, 0, 15]}}, "Linear", "In"),
            kf(0.62, {"Root": {"pos": [0, 0.5, 0], "rot": [-260, 0, 0]}, "Waist": {"rot": [-22, 0, 0]}, "LeftHip": {"rot": [85, 0, 0]}, "LeftKnee": {"rot": [-108, 0, 0]}, "RightHip": {"rot": [85, 0, 0]}, "RightKnee": {"rot": [-108, 0, 0]}}, "Linear", "Out"),
            kf(0.84, {"Root": {"pos": [0, 0.15, 0], "rot": [-350, 0, 0]}, "LeftHip": {"rot": [22, 0, 0]}, "RightHip": {"rot": [-16, 0, 0]}, "LeftShoulder": {"rot": [-18, 0, -45]}, "RightShoulder": {"rot": [-18, 0, 45]}}, "Cubic", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0], "rot": [-360, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "sword_combo_3hit":
        return [
            kf(0.0, {"Waist": {"rot": [0, -32, 0]}, "RightShoulder": {"rot": [72, 24, 42]}, "RightElbow": {"rot": [48, 0, 0]}, "LeftShoulder": {"rot": [18, 0, -24]}}, "Cubic", "Out"),
            kf(0.18, {"Root": {"pos": [0, -0.1, -0.35]}, "Waist": {"rot": [-10, 42 * ov, 0]}, "RightShoulder": {"rot": [18, -58 * ov, -28]}, "RightElbow": {"rot": [10, 0, 0]}, "RightWrist": {"rot": [-28, 0, 0]}, "LeftHip": {"rot": [22, 0, 0]}, "RightHip": {"rot": [-18, 0, 0]}}, "Cubic", "Out"),
            kf(0.36, {"Waist": {"rot": [-6, 48, 0]}, "RightShoulder": {"rot": [26, -66, -34]}, "RightElbow": {"rot": [22, 0, 0]}}, "Cubic", "InOut"),
            kf(0.56, {"Root": {"pos": [0, -0.14, -0.5]}, "Waist": {"rot": [-12, -46 * ov, 0]}, "RightShoulder": {"rot": [85, 42 * ov, 36]}, "RightElbow": {"rot": [8, 0, 0]}, "LeftShoulder": {"rot": [-28, 0, -38]}}, "Cubic", "Out"),
            kf(0.76, {"Waist": {"rot": [18, 0, 0]}, "RightShoulder": {"rot": [152, 0, 12]}, "RightElbow": {"rot": [28, 0, 0]}, "LeftShoulder": {"rot": [132, 0, -12]}}, "Cubic", "In"),
            kf(0.90, {"Root": {"pos": [0, -0.26, -0.6]}, "Waist": {"rot": [-26 * ov, 8, 0]}, "RightShoulder": {"rot": [12, -12, -8]}, "RightElbow": {"rot": [12, 0, 0]}, "LeftShoulder": {"rot": [8, 0, -18]}, "LeftHip": {"rot": [34, 0, 0]}, "LeftKnee": {"rot": [-42, 0, 0]}}, "Cubic", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "heavy_greatsword_slam":
        return [
            kf(0.0, {"Waist": {"rot": [0, 0, 0]}, "RightShoulder": {"rot": [32, 0, 12]}}, "Cubic", "In"),
            kf(0.32, {"Root": {"pos": [0, 0.28, 0.15]}, "Waist": {"rot": [28, -10, 0]}, "Neck": {"rot": [-18, 0, 0]}, "RightShoulder": {"rot": [165, 8, 10]}, "LeftShoulder": {"rot": [158, -12, -14]}, "RightElbow": {"rot": [20, 0, 0]}, "LeftElbow": {"rot": [28, 0, 0]}}, "Cubic", "Out"),
            kf(0.55, {"Root": {"pos": [0, -0.45, -0.65]}, "Waist": {"rot": [-38 * ov, 12, 0]}, "Neck": {"rot": [24, 0, 0]}, "RightShoulder": {"rot": [28, -10, 0]}, "LeftShoulder": {"rot": [30, 14, -8]}, "LeftHip": {"rot": [48, 0, 0]}, "LeftKnee": {"rot": [-62, 0, 0]}, "RightHip": {"rot": [-28, 0, 0]}}, "Cubic", "Out"),
            kf(0.78, {"Root": {"pos": [0, -0.42, -0.6]}, "Waist": {"rot": [-32, 8, 0]}, "RightShoulder": {"rot": [26, -8, 0]}, "LeftShoulder": {"rot": [28, 10, -8]}}, "Linear", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "katana_quickdraw":
        return [
            kf(0.0, {"Root": {"pos": [0, -0.32, 0]}, "Waist": {"rot": [-14, -36, 0]}, "RightShoulder": {"rot": [38, 42, -26]}, "RightElbow": {"rot": [82, 0, 0]}, "LeftShoulder": {"rot": [32, -22, 16]}, "LeftHip": {"rot": [36, 0, 0]}, "LeftKnee": {"rot": [-44, 0, 0]}, "RightHip": {"rot": [-18, 0, 0]}}, "Cubic", "In"),
            kf(0.28, {"Root": {"pos": [0, -0.38, 0]}, "Waist": {"rot": [-18, -44, 0]}, "RightShoulder": {"rot": [42, 48, -32]}, "RightElbow": {"rot": [88, 0, 0]}}, "Cubic", "In"),
            kf(0.42, {"Root": {"pos": [0, -0.18, -0.55]}, "Waist": {"rot": [-10, 56 * ov, 0]}, "Neck": {"rot": [4, -46, 0]}, "RightShoulder": {"rot": [88, -72 * ov, -28]}, "RightElbow": {"rot": [4, 0, 0]}, "LeftShoulder": {"rot": [-28, 0, -45]}}, "Cubic", "Out"),
            kf(0.80, {"Root": {"pos": [0, -0.15, -0.5]}, "Waist": {"rot": [-8, 48, 0]}, "RightShoulder": {"rot": [82, -62, -22]}, "LeftShoulder": {"rot": [-22, 0, -35]}}, "Linear", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "parry_riposte":
        return [
            kf(0.0, {"Waist": {"rot": [-4, -18, 0]}, "RightShoulder": {"rot": [98, -24, 38]}, "RightElbow": {"rot": [64, 0, 0]}, "LeftShoulder": {"rot": [62, 12, -24]}}, "Cubic", "Out"),
            kf(0.26, {"Waist": {"rot": [6, -34 * ov, 0]}, "RightShoulder": {"rot": [126, 22, 54]}, "RightElbow": {"rot": [42, 0, 0]}, "LeftHip": {"rot": [18, 0, 0]}, "RightHip": {"rot": [-16, 0, 0]}}, "Cubic", "Out"),
            kf(0.55, {"Root": {"pos": [0, -0.12, -0.4]}, "Waist": {"rot": [-12, 34 * ov, 0]}, "RightShoulder": {"rot": [92, -8, -4]}, "RightElbow": {"rot": [2, 0, 0]}, "RightWrist": {"rot": [-16, 0, 0]}}, "Cubic", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "dual_pistol_recoil":
        if rig == "Viewmodel":
            return [
                kf(0.0, {"CameraRoot": {"pos": [0, 0, 0]}, "RightArm": {"pos": [0, 0, 0], "rot": [0, 0, 0]}, "LeftArm": {"pos": [0, 0, 0], "rot": [0, 0, 0]}, "WeaponGrip": {"rot": [0, 0, 0]}}, "Linear", "Out"),
                kf(0.16, {"RightArm": {"pos": [0, 0.08, 0.35], "rot": [22 * ov, 0, 0]}, "WeaponGrip": {"rot": [16 * ov, 0, 0]}, "LeftArm": {"pos": [0, -0.02, 0.04], "rot": [2, 0, 0]}}, "Cubic", "Out"),
                kf(0.42, {"RightArm": {"pos": [0, 0.02, 0.1], "rot": [4, 0, 0]}, "LeftArm": {"pos": [0, 0.08, 0.35], "rot": [22 * ov, 0, 0]}}, "Cubic", "Out"),
                kf(1.0, {"RightArm": {"pos": [0, 0, 0], "rot": [0, 0, 0]}, "LeftArm": {"pos": [0, 0, 0], "rot": [0, 0, 0]}, "WeaponGrip": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
            ]
        return [
            kf(0.0, {"RightShoulder": {"rot": [88, 0, 0]}, "LeftShoulder": {"rot": [88, 0, 0]}}, "Linear", "Out"),
            kf(0.18, {"Waist": {"rot": [6, -6, 0]}, "RightShoulder": {"rot": [108 * ov, 0, 4]}, "LeftShoulder": {"rot": [88, 0, 0]}}, "Cubic", "Out"),
            kf(0.48, {"Waist": {"rot": [6, 6, 0]}, "RightShoulder": {"rot": [88, 0, 0]}, "LeftShoulder": {"rot": [108 * ov, 0, -4]}}, "Cubic", "Out"),
            kf(1.0, {"RightShoulder": {"rot": [88, 0, 0]}, "LeftShoulder": {"rot": [88, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "hit_stagger":
        return [
            kf(0.0, {"Waist": {"rot": [0, 0, 0]}}, "Linear", "Out"),
            kf(0.18, {"Root": {"pos": [0, -0.18, 0.35]}, "Waist": {"rot": [32 * ov, -16, 10]}, "Neck": {"rot": [28 * ov, 12, -12]}, "LeftShoulder": {"rot": [44, 0, -52]}, "RightShoulder": {"rot": [28, 0, 48]}, "LeftHip": {"rot": [-18, 0, 0]}, "RightHip": {"rot": [14, 0, 0]}}, "Cubic", "Out"),
            kf(0.55, {"Root": {"pos": [0, -0.12, 0.2]}, "Waist": {"rot": [16, -8, 4]}, "Neck": {"rot": [10, 6, 0]}}, "Cubic", "InOut"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "victory_emote":
        return [
            kf(0.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [4, -10, -4]}, "RightShoulder": {"rot": [145, 0, 26]}, "RightElbow": {"rot": [32, 0, 0]}, "LeftShoulder": {"rot": [24, 0, -34]}, "LeftElbow": {"rot": [68, 0, 0]}, "Neck": {"rot": [10, 6, 0]}}, "Cubic", "InOut"),
            kf(0.25, {"Root": {"pos": [0, 0.22, 0]}, "Waist": {"rot": [10, 8, 5]}, "RightShoulder": {"rot": [168, 0, 14]}, "RightElbow": {"rot": [10, 0, 0]}, "LeftShoulder": {"rot": [148, 0, -24]}, "LeftElbow": {"rot": [28, 0, 0]}}, "Cubic", "Out"),
            kf(0.5, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [4, 10, 4]}, "LeftShoulder": {"rot": [145, 0, -26]}, "RightShoulder": {"rot": [24, 0, 34]}, "RightElbow": {"rot": [68, 0, 0]}}, "Cubic", "InOut"),
            kf(0.75, {"Root": {"pos": [0, 0.22, 0]}, "Waist": {"rot": [10, -8, -5]}, "LeftShoulder": {"rot": [168, 0, -14]}, "RightShoulder": {"rot": [148, 0, 24]}}, "Cubic", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [4, -10, -4]}, "RightShoulder": {"rot": [145, 0, 26]}, "RightElbow": {"rot": [32, 0, 0]}, "LeftShoulder": {"rot": [24, 0, -34]}, "LeftElbow": {"rot": [68, 0, 0]}, "Neck": {"rot": [10, 6, 0]}}, "Cubic", "InOut"),
        ]

    if preset_id == "boss_roar":
        return [
            kf(0.0, {"Root": {"pos": [0, -0.45, 0]}, "Waist": {"rot": [-28, 0, 0]}, "Neck": {"rot": [-16, 0, 0]}, "LeftShoulder": {"rot": [22, 0, 14]}, "RightShoulder": {"rot": [22, 0, -14]}, "LeftHip": {"rot": [38, 0, 0]}, "LeftKnee": {"rot": [-48, 0, 0]}, "RightHip": {"rot": [38, 0, 0]}, "RightKnee": {"rot": [-48, 0, 0]}}, "Cubic", "In"),
            kf(0.26, {"Root": {"pos": [0, 0.16, 0]}, "Waist": {"rot": [28 * ov, 0, 0]}, "Neck": {"rot": [36 * ov, 0, 0]}, "LeftShoulder": {"rot": [108, -22, -62]}, "RightShoulder": {"rot": [108, 22, 62]}, "LeftElbow": {"rot": [42, 0, 0]}, "RightElbow": {"rot": [42, 0, 0]}}, "Cubic", "Out"),
            kf(0.42, {"Waist": {"rot": [26, -8, 4]}, "Neck": {"rot": [34, 12, -8]}, "LeftShoulder": {"rot": [112, -26, -68]}, "RightShoulder": {"rot": [112, 26, 68]}}, "Linear", "Out"),
            kf(0.58, {"Waist": {"rot": [26, 8, -4]}, "Neck": {"rot": [34, -12, 8]}, "LeftShoulder": {"rot": [112, -26, -68]}, "RightShoulder": {"rot": [112, 26, 68]}}, "Linear", "Out"),
            kf(0.76, {"Waist": {"rot": [22, 0, 0]}, "Neck": {"rot": [28, 0, 0]}, "LeftShoulder": {"rot": [96, -18, -54]}, "RightShoulder": {"rot": [96, 18, 54]}}, "Cubic", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "chest_celebration":
        return [
            kf(0.0, {"Root": {"pos": [0, -0.25, 0]}, "Waist": {"rot": [-14, 0, 0]}, "LeftShoulder": {"rot": [42, 0, -18]}, "RightShoulder": {"rot": [42, 0, 18]}}, "Cubic", "In"),
            kf(0.32, {"Root": {"pos": [0, 0.55, 0]}, "Waist": {"rot": [12, 0, 0]}, "Neck": {"rot": [16, 0, 0]}, "LeftShoulder": {"rot": [148, 0, -34]}, "RightShoulder": {"rot": [148, 0, 34]}, "LeftHip": {"rot": [-18, 0, 0]}, "RightHip": {"rot": [-18, 0, 0]}, "LeftKnee": {"rot": [-38, 0, 0]}, "RightKnee": {"rot": [-38, 0, 0]}}, "Cubic", "Out"),
            kf(0.70, {"Root": {"pos": [0, 0.08, 0]}, "Waist": {"rot": [6, 0, 0]}, "LeftShoulder": {"rot": [118, 0, -28]}, "RightShoulder": {"rot": [118, 0, 28]}}, "Bounce", "Out"),
            kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [0, 0, 0]}}, "Cubic", "Out"),
        ]

    if preset_id == "floating_meditate":
        return [
            kf(0.0, {"Root": {"pos": [0, 0.85, 0]}, "Waist": {"rot": [-4, 0, 0]}, "LeftShoulder": {"rot": [26, 0, -48]}, "LeftElbow": {"rot": [52, 0, 0]}, "RightShoulder": {"rot": [26, 0, 48]}, "RightElbow": {"rot": [52, 0, 0]}, "LeftHip": {"rot": [68, -28, -32]}, "LeftKnee": {"rot": [-112, 0, 0]}, "RightHip": {"rot": [68, 28, 32]}, "RightKnee": {"rot": [-112, 0, 0]}}, "Cubic", "InOut"),
            kf(0.5, {"Root": {"pos": [0, 1.32, 0]}, "Waist": {"rot": [4, 0, 0]}, "Neck": {"rot": [6, 0, 0]}, "LeftShoulder": {"rot": [34, 0, -56]}, "LeftElbow": {"rot": [46, 0, 0]}, "RightShoulder": {"rot": [34, 0, 56]}, "RightElbow": {"rot": [46, 0, 0]}, "LeftHip": {"rot": [72, -28, -32]}, "LeftKnee": {"rot": [-114, 0, 0]}, "RightHip": {"rot": [72, 28, 32]}, "RightKnee": {"rot": [-114, 0, 0]}}, "Cubic", "InOut"),
            kf(1.0, {"Root": {"pos": [0, 0.85, 0]}, "Waist": {"rot": [-4, 0, 0]}, "LeftShoulder": {"rot": [26, 0, -48]}, "LeftElbow": {"rot": [52, 0, 0]}, "RightShoulder": {"rot": [26, 0, 48]}, "RightElbow": {"rot": [52, 0, 0]}, "LeftHip": {"rot": [68, -28, -32]}, "LeftKnee": {"rot": [-112, 0, 0]}, "RightHip": {"rot": [68, 28, 32]}, "RightKnee": {"rot": [-112, 0, 0]}}, "Cubic", "InOut"),
        ]

    if preset_id == "quadruped_gallop":
        if rig != "Quadruped":
            rig = "Quadruped"
        return [
            kf(0.0, {"Root": {"pos": [0, 0.12, 0], "rot": [16, 0, 0]}, "Spine": {"rot": [-22, 0, 0]}, "Neck": {"rot": [18, 0, 0]}, "Tail": {"rot": [-18, 0, 0]}, "FrontLeftLeg": {"rot": [48, 0, 0]}, "FrontRightLeg": {"rot": [36, 0, 0]}, "BackLeftLeg": {"rot": [-52, 0, 0]}, "BackRightLeg": {"rot": [-42, 0, 0]}}, "Cubic", "InOut"),
            kf(0.5, {"Root": {"pos": [0, -0.1, 0], "rot": [-18, 0, 0]}, "Spine": {"rot": [24, 0, 0]}, "Neck": {"rot": [-10, 0, 0]}, "Tail": {"rot": [24, 0, 0]}, "FrontLeftLeg": {"rot": [-46, 0, 0]}, "FrontRightLeg": {"rot": [-38, 0, 0]}, "BackLeftLeg": {"rot": [52, 0, 0]}, "BackRightLeg": {"rot": [44, 0, 0]}}, "Cubic", "InOut"),
            kf(1.0, {"Root": {"pos": [0, 0.12, 0], "rot": [16, 0, 0]}, "Spine": {"rot": [-22, 0, 0]}, "Neck": {"rot": [18, 0, 0]}, "Tail": {"rot": [-18, 0, 0]}, "FrontLeftLeg": {"rot": [48, 0, 0]}, "FrontRightLeg": {"rot": [36, 0, 0]}, "BackLeftLeg": {"rot": [-52, 0, 0]}, "BackRightLeg": {"rot": [-42, 0, 0]}}, "Cubic", "InOut"),
        ]

    # Default: heroic_idle
    return [
        kf(0.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [-2, -6, 0]}, "Neck": {"rot": [2, 6, 0]}, "LeftShoulder": {"rot": [6, 0, -10]}, "LeftElbow": {"rot": [14, 0, 0]}, "RightShoulder": {"rot": [12, 0, 12]}, "RightElbow": {"rot": [20, 0, 0]}}, "Cubic", "InOut"),
        kf(0.5, {"Root": {"pos": [0, 0.06, 0]}, "Waist": {"rot": [3.5, -5, 0]}, "Neck": {"rot": [-2, 6, 0]}, "LeftShoulder": {"rot": [9, 0, -13]}, "LeftElbow": {"rot": [18, 0, 0]}, "RightShoulder": {"rot": [16, 0, 15]}, "RightElbow": {"rot": [24, 0, 0]}}, "Cubic", "InOut"),
        kf(1.0, {"Root": {"pos": [0, 0, 0]}, "Waist": {"rot": [-2, -6, 0]}, "Neck": {"rot": [2, 6, 0]}, "LeftShoulder": {"rot": [6, 0, -10]}, "LeftElbow": {"rot": [14, 0, 0]}, "RightShoulder": {"rot": [12, 0, 12]}, "RightElbow": {"rot": [20, 0, 0]}}, "Cubic", "InOut"),
    ]


def generate_procedural_clip(
    preset_id: str = "heroic_idle",
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a normalized keyframe clip JSON from a preset & tuning parameters."""
    p = params or {}
    preset = next((x for x in ANIMATION_PRESETS if x["id"] == preset_id), ANIMATION_PRESETS[0])
    rig = str(p.get("rig_type") or p.get("rig") or preset["rig"])
    if rig not in RIG_SCHEMAS:
        rig = "R15"
    if preset["id"] == "quadruped_gallop":
        rig = "Quadruped"
    speed = max(0.25, min(4.0, float(p.get("speed") or 1.0)))
    base_dur = float(p.get("duration") or preset["duration"])
    duration = max(0.15, min(12.0, round(base_dur / speed, 3)))
    intensity = max(0.1, min(2.5, float(p.get("intensity") or 1.0)))
    overshoot = max(0.0, min(0.6, float(p.get("overshoot") if p.get("overshoot") is not None else 0.15)))
    loop = bool(preset["loop"] if p.get("loop") is None else p.get("loop"))
    priority = str(p.get("priority") or preset["priority"])
    if priority not in VALID_PRIORITIES:
        priority = "Action"

    keyframes = _generate_kf_frames(preset["id"], rig, duration, intensity, overshoot)
    return {
        "id": f"{preset['id']}_{rig.lower()}",
        "name": str(p.get("name") or preset["name"]),
        "presetId": preset["id"],
        "rig": rig,
        "duration": duration,
        "fps": 30,
        "loop": loop,
        "priority": priority,
        "keyframes": keyframes,
        "updatedAt": int(time.time()),
    }


def _lua_str(val: str) -> str:
    return json.dumps(str(val or ""))


def compile_keyframe_sequence_luau(clip: dict[str, Any], spawn_preview: bool = False) -> str:
    """Compile normalized clip JSON into a Roblox KeyframeSequence builder script."""
    name = re.sub(r"[^A-Za-z0-9_]", "_", str(clip.get("name") or clip.get("id") or "ZeroScriptAnim"))
    rig = str(clip.get("rig") or "R15")
    schema = RIG_SCHEMAS.get(rig, RIG_SCHEMAS["R15"])
    priority = str(clip.get("priority") or "Action")
    if priority not in VALID_PRIORITIES:
        priority = "Action"
    loop = "true" if clip.get("loop") else "false"
    kfs = clip.get("keyframes") or []

    # Build parent -> children map for hierarchical Pose nesting
    part_by_joint = {j["id"]: j["part"] for j in schema["joints"]}
    children_map: dict[str, list[str]] = {}
    for j in schema["joints"]:
        par = j["parent"]
        if par is not None:
            children_map.setdefault(par, []).append(j["id"])

    lines = [
        "--!strict",
        f"-- ZeroScript Animation Studio v3.0 — KeyframeSequence Builder: {name} ({rig})",
        "local ReplicatedStorage = game:GetService('ReplicatedStorage')",
        "local folder = ReplicatedStorage:FindFirstChild('ZeroScriptAnimations')",
        "if not folder then",
        "    folder = Instance.new('Folder')",
        "    folder.Name = 'ZeroScriptAnimations'",
        "    folder.Parent = ReplicatedStorage",
        "end",
        f"local old = folder:FindFirstChild({_lua_str(name)})",
        "if old then old:Destroy() end",
        "",
        "local sequence = Instance.new('KeyframeSequence')",
        f"sequence.Name = {_lua_str(name)}",
        f"sequence.Loop = {loop}",
        f"sequence.Priority = Enum.AnimationPriority.{priority}",
        "sequence.Parent = folder",
        "",
        "local function makePose(parent: Instance, partName: string, cf: CFrame, style: Enum.PoseEasingStyle, dir: Enum.PoseEasingDirection): Pose",
        "    local pose = Instance.new('Pose')",
        "    pose.Name = partName",
        "    pose.CFrame = cf",
        "    pose.EasingStyle = style",
        "    pose.EasingDirection = dir",
        "    pose.Weight = 1",
        "    pose.Parent = parent",
        "    return pose",
        "end",
        "",
    ]

    def emit_joint(kf_var: str, parent_var: str, jid: str, poses_dict: dict[str, Any], style: str, direction: str, depth: int) -> None:
        pinfo = poses_dict.get(jid) or {"pos": [0, 0, 0], "rot": [0, 0, 0]}
        px, py, pz = pinfo.get("pos", [0, 0, 0])
        rx, ry, rz = pinfo.get("rot", [0, 0, 0])
        part_name = part_by_joint.get(jid, jid)
        var = f"p_{jid}"
        indent = "    " * depth
        lines.append(
            f"{indent}local {var} = makePose({parent_var}, {_lua_str(part_name)}, "
            f"CFrame.new({px:.3f}, {py:.3f}, {pz:.3f}) * CFrame.Angles(math.rad({rx:.2f}), math.rad({ry:.2f}), math.rad({rz:.2f})), "
            f"Enum.PoseEasingStyle.{style}, Enum.PoseEasingDirection.{direction})"
        )
        for child_id in children_map.get(jid, []):
            emit_joint(kf_var, var, child_id, poses_dict, style, direction, depth)

    for idx, kf in enumerate(kfs):
        t = float(kf.get("time") or 0.0)
        style = str(kf.get("easing") or "Cubic")
        if style not in VALID_EASINGS:
            style = "Cubic"
        direction = str(kf.get("direction") or "Out")
        if direction not in ("In", "Out", "InOut"):
            direction = "Out"
        poses_dict = kf.get("poses") or {}
        lines.append("do")
        lines.append(f"    local kf = Instance.new('Keyframe')")
        lines.append(f"    kf.Name = 'KF_{idx + 1}'")
        lines.append(f"    kf.Time = {t:.4f}")
        lines.append("    kf.Parent = sequence")
        root_id = schema["root"]
        emit_joint("kf", "kf", root_id, poses_dict, style, direction, 1)
        lines.append("end")

    if spawn_preview:
        lines.extend([
            "",
            "-- Register temporary Studio preview ID when running in Studio",
            "local ok, previewId = pcall(function()",
            "    local ksp = game:GetService('KeyframeSequenceProvider')",
            "    return ksp:RegisterKeyframeSequenceAsync(sequence)",
            "end)",
            "if ok and previewId then",
            "    sequence:SetAttribute('PreviewAssetId', previewId)",
            "end",
        ])

    lines.append("")
    lines.append(f"return 'Built KeyframeSequence ' .. sequence:GetFullName() .. ' ({len(kfs)} keyframes)'")
    return "\n".join(lines)


def compile_procedural_motor6d_luau(clip: dict[str, Any]) -> str:
    """Compile normalized clip JSON into a standalone zero-asset-ID Motor6D ModuleScript."""
    name = re.sub(r"[^A-Za-z0-9_]", "_", str(clip.get("name") or clip.get("id") or "ZeroScriptAnim"))
    rig = str(clip.get("rig") or "R15")
    schema = RIG_SCHEMAS.get(rig, RIG_SCHEMAS["R15"])
    duration = max(0.05, float(clip.get("duration") or 1.0))
    loop = "true" if clip.get("loop") else "false"
    kfs = clip.get("keyframes") or []

    lines = [
        "--!strict",
        f"-- ZeroScript Animation Studio v3.0 — Zero-ID Procedural Motor6D Module: {name} ({rig})",
        "-- Works in LIVE PUBLISHED Roblox experiences with zero rbxassetid:// upload needed.",
        "local RunService = game:GetService('RunService')",
        "",
        "type JointPose = { pos: Vector3, rot: Vector3 }",
        "type KeyframeData = { time: number, poses: { [string]: JointPose } }",
        "",
        f"local DURATION: number = {duration:.4f}",
        f"local LOOP: boolean = {loop}",
        "",
        "local JOINT_PARTS: { [string]: string } = {",
    ]
    for j in schema["joints"]:
        lines.append(f"    [{_lua_str(j['id'])}] = {_lua_str(j['part'])},")
    lines.append("}")
    lines.append("")
    lines.append("local KEYFRAMES: { KeyframeData } = {")
    for kf in kfs:
        t = float(kf.get("time") or 0.0)
        lines.append("    {")
        lines.append(f"        time = {t:.4f},")
        lines.append("        poses = {")
        for jid, pinfo in (kf.get("poses") or {}).items():
            px, py, pz = pinfo.get("pos", [0, 0, 0])
            rx, ry, rz = pinfo.get("rot", [0, 0, 0])
            if abs(px) + abs(py) + abs(pz) + abs(rx) + abs(ry) + abs(rz) < 1e-4:
                continue
            lines.append(
                f"            [{_lua_str(jid)}] = {{ pos = Vector3.new({px:.3f}, {py:.3f}, {pz:.3f}), "
                f"rot = Vector3.new({rx:.2f}, {ry:.2f}, {rz:.2f}) }},"
            )
        lines.append("        },")
        lines.append("    },")
    lines.append("}")
    lines.extend([
        "",
        f"local {name} = {{}}",
        "",
        "local function sampleCFrame(jointId: string, elapsed: number): CFrame",
        "    if #KEYFRAMES == 0 then return CFrame.identity end",
        "    local prevKf = KEYFRAMES[1]",
        "    local nextKf = KEYFRAMES[#KEYFRAMES]",
        "    for i = 1, #KEYFRAMES - 1 do",
        "        if elapsed >= KEYFRAMES[i].time and elapsed <= KEYFRAMES[i + 1].time then",
        "            prevKf = KEYFRAMES[i]",
        "            nextKf = KEYFRAMES[i + 1]",
        "            break",
        "        end",
        "    end",
        "    local span = math.max(nextKf.time - prevKf.time, 0.0001)",
        "    local alpha = math.clamp((elapsed - prevKf.time) / span, 0, 1)",
        "    -- Smoothstep cubic ease",
        "    local s = alpha * alpha * (3 - 2 * alpha)",
        "    local a = prevKf.poses[jointId]",
        "    local b = nextKf.poses[jointId]",
        "    local pA = if a then a.pos else Vector3.zero",
        "    local pB = if b then b.pos else Vector3.zero",
        "    local rA = if a then a.rot else Vector3.zero",
        "    local rB = if b then b.rot else Vector3.zero",
        "    local pos = pA:Lerp(pB, s)",
        "    local rot = rA:Lerp(rB, s)",
        "    return CFrame.new(pos) * CFrame.Angles(math.rad(rot.X), math.rad(rot.Y), math.rad(rot.Z))",
        "end",
        "",
        "function " + name + ".play(character: Model, speed: number?): () -> ()",
        "    local motors: { [string]: Motor6D } = {}",
        "    for _, desc in character:GetDescendants() do",
        "        if desc:IsA('Motor6D') and desc.Part1 then",
        "            for jid, partName in JOINT_PARTS do",
        "                if desc.Part1.Name == partName then",
        "                    motors[jid] = desc",
        "                end",
        "            end",
        "        end",
        "    end",
        "    local elapsed = 0",
        "    local rate = speed or 1",
        "    local conn: RBXScriptConnection?",
        "    local function stop()",
        "        if conn then",
        "            conn:Disconnect()",
        "            conn = nil",
        "        end",
        "        for _, m in motors do",
        "            m.Transform = CFrame.identity",
        "        end",
        "    end",
        "    conn = RunService.PreSimulation:Connect(function(dt: number)",
        "        elapsed += dt * rate",
        "        if elapsed >= DURATION then",
        "            if LOOP then",
        "                elapsed = elapsed % DURATION",
        "            else",
        "                stop()",
        "                return",
        "            end",
        "        end",
        "        for jid, motor in motors do",
        "            motor.Transform = sampleCFrame(jid, elapsed)",
        "        end",
        "    end)",
        "    return stop",
        "end",
        "",
        f"return {name}",
    ])
    return "\n".join(lines)


def _read_library() -> list[dict[str, Any]]:
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    if not os.path.isfile(LIBRARY_PATH):
        return []
    try:
        with open(LIBRARY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_library(items: list[dict[str, Any]]) -> None:
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    tmp = f"{LIBRARY_PATH}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)
    os.replace(tmp, LIBRARY_PATH)


def list_clips() -> list[dict[str, Any]]:
    return _read_library()


def save_clip(clip: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(clip, dict):
        raise ValueError("Clip must be an object")
    name = str(clip.get("name") or "Custom Animation").strip()
    cid = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(clip.get("id") or name.lower())).strip("_") or f"anim_{int(time.time())}"
    rig = str(clip.get("rig") or "R15")
    if rig not in RIG_SCHEMAS:
        rig = "R15"
    rec = {
        "id": cid,
        "name": name,
        "presetId": str(clip.get("presetId") or "custom"),
        "rig": rig,
        "duration": max(0.05, float(clip.get("duration") or 1.0)),
        "fps": int(clip.get("fps") or 30),
        "loop": bool(clip.get("loop", False)),
        "priority": str(clip.get("priority") or "Action") if str(clip.get("priority") or "Action") in VALID_PRIORITIES else "Action",
        "keyframes": clip.get("keyframes") if isinstance(clip.get("keyframes"), list) else [],
        "updatedAt": int(time.time()),
    }
    items = _read_library()
    items = [x for x in items if x.get("id") != cid]
    items.insert(0, rec)
    _write_library(items[:100])

    # Also save Luau module copy on disk
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    with open(os.path.join(EXPORTS_DIR, f"{cid}.luau"), "w", encoding="utf-8") as f:
        f.write(compile_procedural_motor6d_luau(rec))
    return rec


def delete_clip(clip_id: str) -> bool:
    items = _read_library()
    kept = [x for x in items if x.get("id") != clip_id]
    if len(kept) == len(items):
        return False
    _write_library(kept)
    luau_path = os.path.join(EXPORTS_DIR, f"{clip_id}.luau")
    if os.path.isfile(luau_path):
        try:
            os.remove(luau_path)
        except OSError:
            pass
    return True

