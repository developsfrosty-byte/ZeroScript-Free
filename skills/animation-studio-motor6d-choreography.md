---
name: Animation Studio & Motor6D Choreography
category: Animations
tagline: R15, R6, Viewmodel & Quadruped animation curves, Motor6D procedural modules, KeyframeSequence builders & combat timing.
mode: auto
enabled: true
---

# Animation Studio & Motor6D Choreography Playbook

Craft expressive, weighty, game-ready Roblox animations that work **both** as uploadable `KeyframeSequence` assets and as zero-asset-ID runtime procedural `Motor6D` modules.

## Joint Hierarchies
- **R15 (15 joints):** `Root` → `Waist` → `Neck`, `LeftShoulder` → `LeftElbow` → `LeftWrist`, `RightShoulder` → `RightElbow` → `RightWrist`, `LeftHip` → `LeftKnee` → `LeftAnkle`, `RightHip` → `RightKnee` → `RightAnkle`.
- **R6 (6 joints):** `Root` → `Neck`, `LeftShoulder`, `RightShoulder`, `LeftHip`, `RightHip`.
- **Viewmodel (4 joints):** `CameraRoot` → `LeftArm`, `RightArm` → `WeaponGrip`.
- **Quadruped (8 joints):** `Root` → `Spine` → `Neck`, `Tail`, `FrontLeftLeg`, `FrontRightLeg`, `BackLeftLeg`, `BackRightLeg`.

## Animation Craft Rules
1. **4-Beat Action Timing:**
   - **Anticipation** (15–25% duration): coil hips/torso opposite the strike direction.
   - **Active / Impact** (10–20% duration): snap arm/weapon across the line of action with crisp `Cubic`/`Quart` Out easing.
   - **Overshoot / Follow-through** (15–25% duration): push slightly past target angle (10–20% overshoot).
   - **Recovery / Settle** (30–45% duration): ease smoothly back to combat idle with breathing sway.
2. **Counter-Rotation & Weight:**
   - Rotate `Waist` opposite hips on walk/sprint cycles; add subtle vertical bounce (`pos.Y`) at passing and contact poses.
3. **Priority Layering:**
   - `Idle` (breathing/hover), `Movement` (walk/sprint/gallop), `Action` (attack/reload/parry/dash), `Action4` (ultimate/hit stagger/emote).

## Tool Workflow
- Discover presets: `anim_list_presets`
- Generate tuned clip JSON: `anim_generate_procedural(preset_id, rig_type, duration, speed, intensity, overshoot, loop, priority)`
- Compile Luau (`keyframe_sequence` or zero-ID `motor6d_module`): `anim_compile_luau`
- Push directly into `ReplicatedStorage.ZeroScriptAnimations` in Studio: `anim_push_to_studio`
- Always pair combat animations with hitstop/camera recoil and a synced `audiolab_synth_sfx` sound cue.

