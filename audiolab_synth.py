# SPDX-License-Identifier: GPL-3.0-or-later
"""ZeroScript Offline Procedural Game SFX Synthesizer (Pure Python + NumPy WAV).

Zero API key required. Generates 44.1 kHz 16-bit mono .wav sound effects straight
into audiolab/ so they work side-by-side with ElevenLabs and Roblox SoundService.
"""
from __future__ import annotations

import json
import os
import re
import time
import wave
from typing import Any

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIOLAB_DIR = os.path.join(HERE, "audiolab")
LIBRARY_PATH = os.path.join(AUDIOLAB_DIR, "library.json")
SAMPLE_RATE = 44100

SYNTH_PRESETS: list[dict[str, Any]] = [
    {"id": "sword_slash", "name": "Sword Slash", "category": "Combat", "duration": 0.34, "desc": "High-speed metallic blade whoosh with crisp transient."},
    {"id": "laser_pew", "name": "Laser Pew", "category": "Sci-Fi", "duration": 0.28, "desc": "Snappy frequency-swept plasma blaster shot."},
    {"id": "coin_pickup", "name": "Coin Pickup", "category": "Economy", "duration": 0.26, "desc": "Bright dual-tone arcade chime for coins/gems."},
    {"id": "explosion_boom", "name": "Explosion Boom", "category": "Combat", "duration": 0.95, "desc": "Deep sub-bass punch with filtered rumble noise tail."},
    {"id": "ui_click", "name": "UI Crisp Click", "category": "UI", "duration": 0.07, "desc": "Clean tactile button click micro-sound."},
    {"id": "ui_confirm", "name": "UI Confirm Chime", "category": "UI", "duration": 0.24, "desc": "Warm rising two-note confirmation ping."},
    {"id": "level_up_fanfare", "name": "Level Up Fanfare", "category": "Economy", "duration": 0.85, "desc": "Four-note heroic major arpeggio chime."},
    {"id": "hit_impact", "name": "Hit Impact Thud", "category": "Combat", "duration": 0.22, "desc": "Punchy low-mid body impact with crisp slap."},
    {"id": "jump_whoosh", "name": "Jump Whoosh", "category": "Movement", "duration": 0.24, "desc": "Upward airy pitch-sweep jump cue."},
    {"id": "magic_chime", "name": "Magic Spell Chime", "category": "Fantasy", "duration": 0.65, "desc": "Shimmering harmonic bell cluster with gentle tail."},
]


def list_presets() -> list[dict[str, Any]]:
    return [dict(p) for p in SYNTH_PRESETS]


def _synth_waveform(preset: str, duration: float, pitch: float, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = max(512, int(SAMPLE_RATE * duration))
    t = np.linspace(0.0, duration, n, endpoint=False)
    p = max(0.35, min(3.0, float(pitch)))

    if preset == "coin_pickup":
        sig = np.zeros(n)
        half = n // 2
        sig[:half] = np.sin(2 * np.pi * 987.77 * p * t[:half]) * np.exp(-t[:half] * 8.0)
        sig[half:] = np.sin(2 * np.pi * 1318.51 * p * t[half:]) * np.exp(-(t[half:] - t[half]) * 7.0)
    elif preset == "laser_pew":
        freq = (1350.0 * p) * np.exp(-t * 11.5) + 120.0 * p
        phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
        sig = np.tanh(np.sin(phase) * 2.2) * np.exp(-t * 8.0)
    elif preset == "sword_slash":
        noise = rng.normal(0.0, 1.0, n)
        # Moving bandpass-ish sweep via smoothing
        k = np.hanning(11); k /= k.sum()
        filt = np.convolve(noise, k, mode="same")
        env = np.sin(np.pi * np.clip(t / duration, 0, 1)) ** 1.4
        ring = np.sin(2 * np.pi * (420.0 + 980.0 * np.exp(-t * 10.0)) * p * t) * 0.25
        sig = (filt * 1.4 + ring) * env
    elif preset == "explosion_boom":
        noise = rng.normal(0.0, 1.0, n)
        k = np.hanning(41); k /= k.sum()
        rumble = np.convolve(noise, k, mode="same")
        sub = np.sin(2 * np.pi * (95.0 * p * np.exp(-t * 4.2) + 28.0) * t)
        env = np.exp(-t * 3.1)
        sig = np.tanh((rumble * 2.6 + sub * 1.1) * env * 1.3)
    elif preset == "ui_click":
        sig = np.sin(2 * np.pi * 1100.0 * p * t) * np.exp(-t * 75.0)
    elif preset == "ui_confirm":
        sig = (
            np.sin(2 * np.pi * 660.0 * p * t) * np.exp(-t * 14.0) * (t < duration * 0.5)
            + np.sin(2 * np.pi * 990.0 * p * t) * np.exp(-np.maximum(0, t - duration * 0.35) * 10.0) * (t >= duration * 0.35)
        )
    elif preset == "level_up_fanfare":
        notes = [523.25, 659.25, 783.99, 1046.50]
        sig = np.zeros(n)
        step = duration / len(notes)
        for i, f in enumerate(notes):
            start = i * step
            mask = t >= start
            lt = t[mask] - start
            sig[mask] += (np.sin(2 * np.pi * f * p * lt) + 0.3 * np.sin(4 * np.pi * f * p * lt)) * np.exp(-lt * 4.5)
    elif preset == "hit_impact":
        body = np.sin(2 * np.pi * (165.0 * p * np.exp(-t * 18.0) + 45.0) * t)
        slap = rng.normal(0.0, 0.5, n) * np.exp(-t * 45.0)
        sig = np.tanh((body * 1.5 + slap) * np.exp(-t * 12.0))
    elif preset == "jump_whoosh":
        freq = (240.0 * p) + (520.0 * p) * (t / duration) ** 1.3
        phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
        env = np.sin(np.pi * np.clip(t / duration, 0, 1))
        sig = np.sin(phase) * env * 0.7 + rng.normal(0.0, 0.12, n) * env
    elif preset == "magic_chime":
        freqs = [784.0, 1174.7, 1568.0, 2093.0]
        sig = np.zeros(n)
        for i, f in enumerate(freqs):
            sig += (0.55 / (i + 1)) * np.sin(2 * np.pi * f * p * t + i * 0.4) * np.exp(-t * (3.2 + i * 1.1))
    else:
        sig = np.sin(2 * np.pi * 440.0 * p * t) * np.exp(-t * 6.0)

    peak = float(np.max(np.abs(sig))) if len(sig) else 1.0
    if peak > 1e-6:
        sig = sig / peak * 0.88
    return np.clip(sig, -1.0, 1.0)


def _read_lib() -> list[dict[str, Any]]:
    if not os.path.isfile(LIBRARY_PATH):
        return []
    try:
        with open(LIBRARY_PATH, "r", encoding="utf-8") as f:
            v = json.load(f)
            return v if isinstance(v, list) else []
    except Exception:
        return []


def _write_lib(items: list[dict[str, Any]]) -> None:
    os.makedirs(AUDIOLAB_DIR, exist_ok=True)
    tmp = f"{LIBRARY_PATH}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)
    os.replace(tmp, LIBRARY_PATH)


def generate_sfx(
    preset: str = "sword_slash",
    duration: float | None = None,
    pitch: float = 1.0,
    name: str | None = None,
) -> dict[str, Any]:
    meta = next((p for p in SYNTH_PRESETS if p["id"] == preset), SYNTH_PRESETS[0])
    dur = max(0.05, min(5.0, float(duration if duration is not None else meta["duration"])))
    wav_data = _synth_waveform(meta["id"], dur, float(pitch or 1.0), seed=int(time.time() * 1000) % 99999)
    pcm = (wav_data * 32767.0).astype("<i2")

    os.makedirs(AUDIOLAB_DIR, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", (name or meta["id"]).lower()).strip("-")[:32] or meta["id"]
    item_id = f"synth_{int(time.time())}_{int(time.time() * 1000) % 10000}"
    fname = f"{item_id}_{slug}.wav"
    fpath = os.path.join(AUDIOLAB_DIR, fname)

    with wave.open(fpath, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())

    item = {
        "id": item_id,
        "mode": "synth",
        "title": name or meta["name"],
        "prompt": f"Procedural {meta['name']} (dur={dur:.2f}s, pitch={float(pitch or 1.0):.2f}x)",
        "fileName": fname,
        "mimeType": "audio/wav",
        "durationSeconds": round(dur, 2),
        "createdAt": int(time.time()),
        "bytes": os.path.getsize(fpath),
    }
    lib = _read_lib()
    lib.insert(0, item)
    _write_lib(lib[:100])
    return {"ok": True, "item": item, "path": fpath, "history": lib[:100]}

