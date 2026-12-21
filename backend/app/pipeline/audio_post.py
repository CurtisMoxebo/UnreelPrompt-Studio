"""General procedural ambient soundscape, SFX cue, and room-glue post-production engine.

Synthesizes clean, zero-dependency, copyright-free 24 kHz stereo WAV beds (resampled to 48 kHz
during FFmpeg final mix) so every generated video sits naturally inside its physical environment
with zero digital vacuum silence between clips.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

SYNTH_SR = 24000  # Nyquist 12 kHz — crisp for all ambience/chimes & 2x faster than 48 kHz

SUPPORTED_AMBIENT_PRESETS = (
    "airplane_cabin",
    "room_tone",
    "office",
    "cafe",
    "city_street",
    "rain",
    "none",
)

SUPPORTED_SFX_KINDS = (
    "airplane_chime",
    "cabin_commotion",
    "notification_ping",
    "door_thud",
    "tension_swell",
)


@dataclass
class ResolvedSfxCue:
    start_seconds: float
    kind: str
    volume_db: float = -18.0
    duration_seconds: float | None = None


def resolve_room_reverb_mode(room_reverb: str, ambient_sound: str | None) -> str:
    """Resolve 'auto' room reverb into a physical acoustic profile matching the scene."""
    mode = (room_reverb or "auto").strip().lower()
    if mode != "auto":
        return mode if mode in ("cabin", "room", "outdoor", "none") else "none"
    amb = (ambient_sound or "none").strip().lower()
    if amb == "airplane_cabin":
        return "cabin"
    if amb in ("room_tone", "office", "cafe", "rain"):
        return "room"
    if amb == "city_street":
        return "outdoor"
    return "none"


def build_room_glue_filter(reverb_mode: str) -> str | None:
    """Return an FFmpeg early-reflection filter string seating dry TTS voices in the scene."""
    if reverb_mode == "cabin":
        return "highpass=f=220,lowpass=f=3200,aecho=0.8:0.8:17|31:0.28|0.14,volume=0.055"
    if reverb_mode == "room":
        return "highpass=f=200,lowpass=f=3800,aecho=0.8:0.8:21|39:0.24|0.12,volume=0.05"
    if reverb_mode == "outdoor":
        return "highpass=f=300,lowpass=f=2800,aecho=0.8:0.8:35:0.12,volume=0.025"
    return None


def _one_pole_lp(samples: list[float], cutoff_hz: float, sr: int = SYNTH_SR) -> list[float]:
    rc = 1.0 / (2.0 * math.pi * cutoff_hz)
    dt = 1.0 / sr
    alpha = dt / (rc + dt)
    out = [0.0] * len(samples)
    y = 0.0
    for i, x in enumerate(samples):
        y += alpha * (x - y)
        out[i] = y
    return out


def _one_pole_hp(samples: list[float], cutoff_hz: float, sr: int = SYNTH_SR) -> list[float]:
    rc = 1.0 / (2.0 * math.pi * cutoff_hz)
    dt = 1.0 / sr
    alpha = rc / (rc + dt)
    out = [0.0] * len(samples)
    y = 0.0
    prev_x = 0.0
    for i, x in enumerate(samples):
        y = alpha * (y + x - prev_x)
        prev_x = x
        out[i] = y
    return out


def _make_preset_channel(preset: str, n: int, seed: int, sr: int = SYNTH_SR) -> list[float]:
    rng = random.Random(seed)
    two_pi = 2.0 * math.pi

    if preset == "airplane_cabin":
        w1 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        rumble = _one_pole_hp(_one_pole_lp(_one_pole_lp(w1, 190.0, sr), 210.0, sr), 48.0, sr)
        w2 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        air = _one_pole_hp(_one_pole_lp(_one_pole_lp(w2, 1350.0, sr), 1800.0, sr), 320.0, sr)
        out = [0.0] * n
        for i in range(n):
            t = i / sr
            swell = 1.0 + 0.07 * math.sin(two_pi * 0.14 * t + seed) + 0.04 * math.sin(two_pi * 0.23 * t + seed * 1.7)
            hum = 0.0045 * math.sin(two_pi * 112.0 * t + seed * 0.4) + 0.0018 * math.sin(two_pi * 224.0 * t + seed * 0.9)
            out[i] = swell * (rumble[i] * 0.22 + air[i] * 0.028 + hum)
        return out

    if preset == "office":
        w1 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        hvac = _one_pole_hp(_one_pole_lp(_one_pole_lp(w1, 420.0, sr), 650.0, sr), 65.0, sr)
        out = [0.0] * n
        for i in range(n):
            t = i / sr
            hum = 0.002 * math.sin(two_pi * 120.0 * t + seed * 0.3)
            out[i] = hvac[i] * 0.18 + hum
        return out

    if preset == "cafe":
        w1 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        room = _one_pole_hp(_one_pole_lp(w1, 600.0, sr), 80.0, sr)
        w2 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        murmur = _one_pole_hp(_one_pole_lp(_one_pole_lp(w2, 850.0, sr), 950.0, sr), 260.0, sr)
        out = [0.0] * n
        for i in range(n):
            t = i / sr
            mod = 0.65 + 0.25 * math.sin(two_pi * 0.47 * t + seed) + 0.15 * math.sin(two_pi * 1.13 * t + seed * 1.9)
            out[i] = room[i] * 0.10 + murmur[i] * 0.075 * mod
        return out

    if preset == "city_street":
        w1 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        traffic = _one_pole_hp(_one_pole_lp(_one_pole_lp(w1, 250.0, sr), 300.0, sr), 50.0, sr)
        w2 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        breeze = _one_pole_hp(_one_pole_lp(w2, 1600.0, sr), 350.0, sr)
        out = [0.0] * n
        for i in range(n):
            t = i / sr
            passby = 0.85 + 0.25 * math.sin(two_pi * 0.19 * t + seed)
            out[i] = passby * traffic[i] * 0.20 + breeze[i] * 0.025
        return out

    if preset == "rain":
        w1 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        patter = _one_pole_hp(_one_pole_lp(_one_pole_lp(w1, 2800.0, sr), 3200.0, sr), 380.0, sr)
        w2 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
        body = _one_pole_hp(_one_pole_lp(w2, 380.0, sr), 90.0, sr)
        return [patter[i] * 0.06 + body[i] * 0.14 for i in range(n)]

    # Default: "room_tone" — ultra-subtle natural indoor air
    w1 = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    return _one_pole_hp(_one_pole_lp(_one_pole_lp(w1, 750.0, sr), 900.0, sr), 75.0, sr)


def _add_sfx_cue(
    buf_l: list[float],
    buf_r: list[float],
    cue: ResolvedSfxCue,
    sr: int = SYNTH_SR,
) -> None:
    n = len(buf_l)
    two_pi = 2.0 * math.pi
    kind = cue.kind.strip().lower()
    peak_gain = 10.0 ** (cue.volume_db / 20.0)

    if kind == "airplane_chime":
        # Authentic Boeing/Airbus overhead PA major-third hi-lo chime (880 Hz -> 698.46 Hz)
        dur = cue.duration_seconds or 1.35
        i_base = max(0, int(cue.start_seconds * sr))
        seg_len = min(n - i_base, int(dur * sr))
        if seg_len <= 0:
            return
        chime = [0.0] * seg_len
        notes = [
            (0.0, 880.00, 0.27, 0.36, 1.00),
            (0.27, 698.46, 0.48, 0.95, 0.90),
        ]
        for rel_start, freq, tau, max_d, rel_amp in notes:
            j0 = int(rel_start * sr)
            j1 = min(seg_len, int((rel_start + max_d) * sr))
            atk = 0.005
            for j in range(j0, j1):
                dt = (j - j0) / sr
                env_atk = 0.5 * (1.0 - math.cos(math.pi * dt / atk)) if dt < atk else 1.0
                env = env_atk * math.exp(-dt / tau)
                sig = (
                    1.00 * math.sin(two_pi * freq * dt)
                    + 0.14 * math.exp(-dt / (tau * 0.45)) * math.sin(two_pi * (2.0 * freq) * dt)
                    + 0.05 * math.exp(-dt / 0.045) * math.sin(two_pi * (3.01 * freq) * dt)
                )
                chime[j] += rel_amp * env * sig
        chime = _one_pole_hp(_one_pole_lp(chime, 3600.0, sr), 420.0, sr)
        taps_l = [(int(0.013 * sr), 0.18), (int(0.026 * sr), 0.10), (int(0.043 * sr), 0.05)]
        taps_r = [(int(0.016 * sr), 0.18), (int(0.029 * sr), 0.10), (int(0.047 * sr), 0.05)]
        for j in range(seg_len):
            vl = chime[j]
            vr = chime[j]
            for d, g in taps_l:
                if j >= d:
                    vl += g * chime[j - d]
            for d, g in taps_r:
                if j >= d:
                    vr += g * chime[j - d]
            buf_l[i_base + j] += peak_gain * vl
            buf_r[i_base + j] += peak_gain * vr
        return

    if kind == "cabin_commotion":
        # Soft, muffled startled passenger murmur & subtle rustle bed (non-verbal, realistic)
        dur = cue.duration_seconds or 4.5
        i_base = max(0, int(cue.start_seconds * sr))
        seg_len = min(n - i_base, int(dur * sr))
        if seg_len <= 0:
            return
        rng_l = random.Random(701 + i_base)
        rng_r = random.Random(809 + i_base)
        wl = [rng_l.uniform(-1.0, 1.0) for _ in range(seg_len)]
        wr = [rng_r.uniform(-1.0, 1.0) for _ in range(seg_len)]
        ml = _one_pole_hp(_one_pole_lp(_one_pole_lp(wl, 920.0, sr), 1100.0, sr), 260.0, sr)
        mr = _one_pole_hp(_one_pole_lp(_one_pole_lp(wr, 920.0, sr), 1100.0, sr), 260.0, sr)
        rms = math.sqrt(sum(a * a + b * b for a, b in zip(ml, mr)) / (2.0 * seg_len) + 1e-12)
        scale = peak_gain / rms
        fi = max(1, int(0.35 * sr))
        fo = max(1, int(0.55 * sr))
        for j in range(seg_len):
            t = j / sr
            env = 1.0
            if j < fi:
                env = j / fi
            elif j > seg_len - fo:
                env = (seg_len - j) / fo
            # Gentle organic murmur bursts (like hushed worried passengers)
            mod_l = 0.65 + 0.35 * math.sin(two_pi * 1.35 * t) * math.sin(two_pi * 0.43 * t + 0.8)
            mod_r = 0.65 + 0.35 * math.sin(two_pi * 1.12 * t + 1.2) * math.sin(two_pi * 0.51 * t)
            buf_l[i_base + j] += scale * env * mod_l * ml[j]
            buf_r[i_base + j] += scale * env * mod_r * mr[j]
        return

    if kind == "notification_ping":
        i_base = max(0, int(cue.start_seconds * sr))
        seg_len = min(n - i_base, int(0.55 * sr))
        for j in range(seg_len):
            dt = j / sr
            if dt < 0.11:
                env = math.exp(-dt / 0.08)
                sig = math.sin(two_pi * 1318.5 * dt)
            else:
                dt2 = dt - 0.11
                env = math.exp(-dt2 / 0.14)
                sig = math.sin(two_pi * 1760.0 * dt2)
            val = peak_gain * env * sig
            buf_l[i_base + j] += val
            buf_r[i_base + j] += val
        return

    if kind == "door_thud":
        i_base = max(0, int(cue.start_seconds * sr))
        seg_len = min(n - i_base, int(0.35 * sr))
        rng = random.Random(919 + i_base)
        noise = _one_pole_lp([rng.uniform(-1.0, 1.0) for _ in range(seg_len)], 260.0, sr)
        for j in range(seg_len):
            dt = j / sr
            env = math.exp(-dt / 0.055)
            thump = math.sin(two_pi * (95.0 - 35.0 * min(1.0, dt * 8.0)) * dt)
            val = peak_gain * env * (0.7 * thump + 0.8 * noise[j])
            buf_l[i_base + j] += val
            buf_r[i_base + j] += val
        return

    if kind == "tension_swell":
        dur = cue.duration_seconds or 2.5
        i_base = max(0, int(cue.start_seconds * sr))
        seg_len = min(n - i_base, int(dur * sr))
        for j in range(seg_len):
            frac = j / max(1, seg_len - 1)
            dt = j / sr
            env = math.sin(math.pi * frac) ** 1.4
            sig = 0.75 * math.sin(two_pi * 65.4 * dt) + 0.25 * math.sin(two_pi * 98.0 * dt)
            val = peak_gain * env * sig
            buf_l[i_base + j] += val
            buf_r[i_base + j] += val


def render_soundscape_wav(
    output_wav: Path,
    *,
    total_duration_seconds: float,
    ambient_sound: str | None = "room_tone",
    ambient_volume_db: float = -40.5,
    sfx_cues: Sequence[ResolvedSfxCue] = (),
    seed: int = 101,
) -> Path | None:
    """Synthesize a stereo WAV combining the ambient bed and timestamped SFX cues.

    Returns None when neither an ambient bed nor any SFX cues are requested.
    """
    preset = (ambient_sound or "none").strip().lower()
    has_ambient = preset != "none"
    if not has_ambient and not sfx_cues:
        return None

    sr = SYNTH_SR
    n = max(1, int(round(total_duration_seconds * sr)))
    if has_ambient:
        if preset not in SUPPORTED_AMBIENT_PRESETS:
            preset = "room_tone"
        left = _make_preset_channel(preset, n, seed=seed, sr=sr)
        right = _make_preset_channel(preset, n, seed=seed + 101, sr=sr)
        amb_l = [0.0] * n
        amb_r = [0.0] * n
        for i in range(n):
            mid = 0.65 * 0.5 * (left[i] + right[i])
            amb_l[i] = mid + 0.35 * left[i]
            amb_r[i] = mid + 0.35 * right[i]

        rms = math.sqrt(sum(x * x + y * y for x, y in zip(amb_l, amb_r)) / (2.0 * n) + 1e-12)
        target_rms = 10.0 ** (ambient_volume_db / 20.0)
        gain = target_rms / rms
        for i in range(n):
            amb_l[i] *= gain
            amb_r[i] *= gain
    else:
        amb_l = [0.0] * n
        amb_r = [0.0] * n

    # Smooth ambient edge fades (60ms in, 150ms out) before adding SFX so chimes at t=0.05s stay crisp
    fi = min(n // 4, int(0.06 * sr))
    fo = min(n // 4, int(0.15 * sr))
    if has_ambient:
        for i in range(fi):
            f = i / max(1, fi)
            amb_l[i] *= f
            amb_r[i] *= f
        for i in range(n - fo, n):
            f = (n - i) / max(1, fo)
            amb_l[i] *= f
            amb_r[i] *= f

    for cue in sfx_cues:
        _add_sfx_cue(amb_l, amb_r, cue, sr=sr)

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    buf = bytearray(n * 4)
    pack_into = struct.pack_into
    for i in range(n):
        sl = max(-0.98, min(0.98, amb_l[i]))
        sr_v = max(-0.98, min(0.98, amb_r[i]))
        pack_into("<hh", buf, i * 4, int(sl * 32767.0), int(sr_v * 32767.0))

    with wave.open(str(output_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(buf)

    return output_wav
