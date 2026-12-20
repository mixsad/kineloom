"""Original, deterministic soundtrack and transition-sound synthesizer.

No samples or copyrighted recordings are used. The engine is intentionally compact:
it produces a stylized pulse/pad bed for offline concept cuts, then FFmpeg masters
the mix to a platform-appropriate loudness target.
"""

from __future__ import annotations

import math
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import butter, sosfilt

from .common import DirectorError


SR = 48000


def _midi(note: float) -> float:
    return 440.0 * 2 ** ((note - 69.0) / 12.0)


def _env_exp(n: int, decay: float, sr: int = SR) -> np.ndarray:
    return np.exp(-np.arange(n, dtype=np.float32) / sr * decay)


def _filter(signal: np.ndarray, kind: str, cutoff: Any, sr: int = SR, order: int = 2) -> np.ndarray:
    sos = butter(order, np.asarray(cutoff) / (sr / 2), btype=kind, output="sos")
    return sosfilt(sos, signal).astype(np.float32)


def _add(buffer: np.ndarray, signal: np.ndarray, start: float, gain: float = 1.0, pan: float = 0.0) -> None:
    i = int(round(start * SR))
    if i >= len(buffer) or i + len(signal) <= 0:
        return
    if i < 0:
        signal = signal[-i:]; i = 0
    n = min(len(signal), len(buffer) - i)
    if n <= 0:
        return
    s = np.asarray(signal[:n], dtype=np.float32) * gain
    if s.ndim == 1:
        left = math.sqrt((1.0 - pan) * 0.5)
        right = math.sqrt((1.0 + pan) * 0.5)
        buffer[i:i + n, 0] += s * left
        buffer[i:i + n, 1] += s * right
    else:
        buffer[i:i + n] += s


def _kick(freq_end: float = 46.0, freq_start: float = 138.0, duration: float = 0.34, punch: float = 1.0) -> np.ndarray:
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Exponential pitch drop is the body; the first few milliseconds are a beater click.
    phase = 2 * np.pi * (freq_end * t + (freq_start - freq_end) * (1 - np.exp(-t * 24.0)) / 24.0)
    body = np.sin(phase) * np.exp(-t * (10.5 / max(0.6, duration / 0.34)))
    click = np.exp(-t * 180.0) * np.sin(2 * np.pi * 1650 * t) * 0.16
    return ((body + click) * punch).astype(np.float32)


def _noise(rng: np.random.Generator, n: int) -> np.ndarray:
    return rng.normal(0.0, 1.0, n).astype(np.float32)


def _hat(rng: np.random.Generator, open_hat: bool = False) -> np.ndarray:
    dur = 0.13 if open_hat else 0.048
    n = int(dur * SR)
    nz = _noise(rng, n)
    hi = _filter(nz, "highpass", 6800, order=3)
    env = np.exp(-np.arange(n, dtype=np.float32) / SR * (23.0 if open_hat else 62.0))
    return (hi * env * 0.46).astype(np.float32)


def _clap(rng: np.random.Generator) -> np.ndarray:
    n = int(0.23 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    nz = _filter(_noise(rng, n), "bandpass", [850, 5200], order=2)
    env = np.zeros(n, np.float32)
    for delay, amp in ((0.0, 0.46), (0.018, 0.68), (0.038, 1.0)):
        j = int(delay * SR)
        env[j:] += amp * np.exp(-(t[:n - j]) * (38.0 if delay == 0.038 else 90.0))
    body = np.sin(2 * np.pi * 185 * t) * np.exp(-t * 34.0) * 0.18
    return ((nz * env * 0.32) + body).astype(np.float32)


def _whoosh(rng: np.random.Generator, duration: float = 0.36, reverse: bool = False) -> np.ndarray:
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float32) / n
    nz = _noise(rng, n)
    band = _filter(nz, "bandpass", [520, 6800], order=2)
    if reverse:
        env = (t ** 2.6) * (1 - t) ** 0.32
    else:
        env = np.sin(np.pi * t) ** 1.8 * (1 - 0.28 * np.sin(2 * np.pi * t))
    sweep = np.sin(2 * np.pi * (130 + 640 * t ** 1.7) * np.arange(n) / SR) * 0.12
    return ((band * 0.30 + sweep) * env * 2.0).astype(np.float32)


def _riser(rng: np.random.Generator, duration: float) -> np.ndarray:
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float32) / n
    nz = _filter(_noise(rng, n), "highpass", 1100, order=2)
    tone_freq = 180 + 980 * t ** 2
    tone = np.sin(2 * np.pi * np.cumsum(tone_freq) / SR)
    env = t ** 2.3
    return ((nz * 0.11 + tone * 0.11) * env).astype(np.float32)


def _impact(rng: np.random.Generator, duration: float = 1.25) -> np.ndarray:
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float32) / SR
    boom = _kick(39.0, 110.0, duration, 1.25) * np.exp(-t * 1.8)
    weight = _filter(_noise(rng, n), "lowpass", 380, order=2) * np.exp(-t * 7.0) * 0.22
    air = _filter(_noise(rng, n), "highpass", 1800, order=2) * np.exp(-t * 9.0) * 0.055
    return (boom * 0.85 + weight + air).astype(np.float32)


def _tone(note: float, duration: float, *, wavekind: str = "soft", attack: float = 0.008, release: float = 0.08) -> np.ndarray:
    n = max(16, int(duration * SR))
    t = np.arange(n, dtype=np.float32) / SR
    f = _midi(note)
    if wavekind == "bass":
        raw = 0.58 * np.sin(2 * np.pi * f * t) + 0.30 * np.tanh(3.0 * np.sin(2 * np.pi * f * t)) + 0.12 * np.sign(np.sin(2 * np.pi * f * t))
        raw = _filter(raw, "lowpass", min(1400, max(240, f * 6.0)), order=2)
        env = np.minimum(1.0, t / 0.012) * np.exp(-t * 2.3)
    elif wavekind == "pluck":
        raw = 0.58 * np.sin(2 * np.pi * f * t) + 0.24 * np.sin(2 * np.pi * f * 2.01 * t) + 0.11 * np.sin(2 * np.pi * f * 3.0 * t)
        env = np.minimum(1.0, t / 0.006) * np.exp(-t * 5.2)
    elif wavekind == "bell":
        raw = 0.64 * np.sin(2 * np.pi * f * t) + 0.22 * np.sin(2 * np.pi * f * 2.4 * t) * np.exp(-t * 3.5) + 0.10 * np.sin(2 * np.pi * f * 4.1 * t) * np.exp(-t * 8)
        env = np.minimum(1.0, t / 0.004) * np.exp(-t * 2.5)
    else:
        raw = 0.58 * np.sin(2 * np.pi * f * t) + 0.22 * np.sin(2 * np.pi * f * 1.003 * t + 0.1) + 0.16 * np.sin(2 * np.pi * f * 0.501 * t)
        env = np.minimum(1.0, t / max(0.008, attack)) * np.minimum(1.0, (duration - t) / max(0.01, release))
    return (raw * env).astype(np.float32)


def _pad_chord(notes: list[float], duration: float, brightness: float = 0.5) -> np.ndarray:
    n = int(duration * SR)
    out = np.zeros((n, 2), np.float32)
    for j, note in enumerate(notes):
        for detune, pan in ((-0.006, -0.55), (0.0, 0.0), (0.007, 0.55)):
            f = _midi(note + detune)
            t = np.arange(n, dtype=np.float32) / SR
            sig = np.sin(2 * np.pi * f * t + 0.18 * np.sin(2 * np.pi * 0.21 * t + j))
            sig += 0.20 * brightness * np.sin(2 * np.pi * 2 * f * t + 0.4)
            sig += 0.07 * brightness * np.sin(2 * np.pi * 3 * f * t)
            out[:, 0] += sig * math.sqrt((1 - pan) * 0.5)
            out[:, 1] += sig * math.sqrt((1 + pan) * 0.5)
    t = np.arange(n, dtype=np.float32) / SR
    env = np.minimum(1.0, t / min(0.9, duration * 0.28)) * np.minimum(1.0, (duration - t) / min(0.8, duration * 0.25))
    return (out * env[:, None] / max(1, len(notes) * 3)).astype(np.float32)


def _write_wav(path: Path, stereo: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.clip(stereo, -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2); wav.setsampwidth(2); wav.setframerate(SR); wav.writeframes(pcm.tobytes())


def synthesize_original(timeline: dict[str, Any], output: str | Path) -> Path:
    duration = float(timeline["duration"])
    n = int(round(duration * SR))
    mix = np.zeros((n, 2), np.float32)
    rng = np.random.default_rng(20261221)
    bpm = float(timeline.get("style", {}).get("bpm", timeline.get("music", {}).get("bpm", 120)))
    beat = 60.0 / bpm
    mood = timeline.get("style", {}).get("mood", "high_energy")
    soft = mood in ("warm_emotional", "warm_cinematic", "dreamy", "zen")
    sleek = mood == "sleek"
    kinetic = mood == "kinetic"

    if soft:
        progressions = [[48, 55, 60, 64], [45, 52, 57, 60], [41, 48, 53, 57], [43, 50, 55, 59]]
        bar = max(2.9, beat * 4.0)
        bars = int(math.ceil(duration / bar))
        for b in range(bars):
            chord = progressions[b % len(progressions)]
            # Keep the chord bed comfortably below the picture's sound design.
            _add(mix, _pad_chord(chord, min(bar + 0.6, duration - b * bar + 0.4), 0.32), b * bar, 0.24)
        scale = [60, 62, 65, 67, 69, 72, 74, 77]
        for k, tpos in enumerate(np.arange(0.35, duration - 0.25, beat)):
            note = scale[(k * 3 + (k // 4)) % len(scale)] - (0 if mood != "zen" else 4)
            sig = _tone(note, beat * 1.6, wavekind="bell" if mood in ("dreamy", "zen") else "pluck")
            _add(mix, sig, float(tpos), 0.25 if mood != "zen" else 0.20, math.sin(k * 1.7) * 0.45)
        if mood != "zen":
            for k in range(int(duration / (beat * 2))):
                _add(mix, _kick(41, 92, 0.32, 0.7), k * beat * 2 + 0.04, 0.16)
        # Warm air / tape-like hiss, stereo decorrelated.
        air = _filter(_noise(rng, n), "bandpass", [1900, 7200], order=2) * 0.010
        mix[:, 0] += air; mix[:, 1] += np.roll(air, 131)
    else:
        progressions = [[38, 41, 45, 50], [34, 41, 46, 53], [41, 45, 48, 55], [36, 43, 48, 52]]
        bar_beats = 4
        bars = int(math.ceil(duration / (beat * bar_beats)))
        for b in range(bars):
            chord = progressions[b % len(progressions)]
            bright = 0.30 if sleek else 0.54
            _add(mix, _pad_chord(chord, min(beat * bar_beats + 0.28, duration - b * beat * bar_beats + 0.18), bright), b * beat * bar_beats, 0.16 if sleek else 0.20)
        total_beats = int(math.ceil(duration / beat))
        for bi in range(total_beats):
            tbeat = bi * beat
            if tbeat >= duration:
                break
            chord = progressions[(bi // 4) % len(progressions)]
            phase = tbeat / duration
            # A composed arc: full hook, breathing build, dense peak, release into the last answer.
            peak = 0.50 <= phase < 0.86
            payoff = phase >= 0.86
            if sleek:
                if bi % 4 in (0, 2):
                    _add(mix, _kick(43, 105, 0.44, 0.82), tbeat, 0.54)
                if bi % 4 == 2:
                    _add(mix, _clap(rng), tbeat, 0.22, 0.1)
                _add(mix, _tone(chord[0] - 12, beat * 0.92, wavekind="bass"), tbeat, 0.28)
                if bi % 2 == 0:
                    _add(mix, _tone(chord[(bi // 2) % len(chord)] + 12, beat * 1.2, wavekind="bell"), tbeat + beat * 0.5, 0.24, -0.35 if bi % 4 else 0.35)
                if bi % 2 == 1:
                    _add(mix, _hat(rng, False), tbeat + beat * 0.5, 0.17, 0.25)
            elif kinetic:
                if bi % 2 == 0:
                    _add(mix, _kick(48, 150, 0.25, 0.95), tbeat, 0.55)
                _add(mix, _hat(rng, False), tbeat + beat * 0.5, 0.21 if peak else 0.13, 0.18)
                if bi % 4 == 2:
                    _add(mix, _clap(rng), tbeat, 0.26, -0.08)
                _add(mix, _tone(chord[0] - 12 + (0 if bi % 4 < 2 else 7), beat * 0.38, wavekind="pluck"), tbeat, 0.28)
                if peak and bi % 4 == 3:
                    _add(mix, _tone(chord[-1] + 12, beat * 0.32, wavekind="pluck"), tbeat + beat * 0.5, 0.18, -0.25)
            else:
                # High-energy four-on-the-floor with a syncopated bass answer.
                if not payoff or bi % 2 == 0:
                    _add(mix, _kick(47, 146, 0.36, 1.0), tbeat, 0.63 if not payoff else 0.42)
                if bi % 4 in (1, 3) and not payoff:
                    _add(mix, _clap(rng), tbeat, 0.32 if peak else 0.26, 0.05)
                if not payoff:
                    _add(mix, _hat(rng, False), tbeat + beat * 0.5, 0.23 if peak else 0.16, 0.22)
                    if peak:
                        _add(mix, _hat(rng, True), tbeat + beat * 0.75, 0.09, -0.26)
                        if bi % 2 == 0:
                            _add(mix, _hat(rng, False), tbeat + beat * 0.25, 0.10, -0.18)
                bass_note = chord[0] - 12 + (0 if bi % 4 < 2 else (7 if bi % 4 == 2 else 12))
                _add(mix, _tone(bass_note, beat * (0.46 if not peak else 0.32), wavekind="bass"), tbeat, 0.34 if not payoff else 0.22)
                if peak and bi % 2 == 0:
                    arp = chord[1 + (bi // 2) % 3] + 12
                    _add(mix, _tone(arp, beat * 0.42, wavekind="pluck"), tbeat + beat * 0.5, 0.17, (-1) ** (bi // 2) * 0.42)

    # Picture-synchronised sound design. These cues are derived from editorial roles, never speech.
    shots = timeline.get("shots", [])
    if shots:
        _add(mix, _impact(rng), 0.0, 0.76)
        peak_seen = False
        for shot in shots[1:]:
            start = float(shot["start"])
            role = shot.get("role", "")
            trans = shot.get("transition_out", {}).get("type", "hard")
            if role in ("escalate", "climax") and not peak_seen:
                peak_seen = True
                _add(mix, _riser(rng, min(1.3, start)), max(0.0, start - min(1.3, start)), 0.56)
                _add(mix, _impact(rng), start, 0.52)
            if role == "climax" and shot.get("index", 0) % 2 == 0:
                _add(mix, _whoosh(rng, min(0.30, start)), max(0.0, start - 0.16), 0.42, -0.22 if shot.get("index", 0) % 4 == 0 else 0.22)
            elif trans == "whip":
                _add(mix, _whoosh(rng, 0.28), max(0.0, start - 0.17), 0.27, 0.12)
            elif trans == "flash" and role in ("climax", "payoff"):
                _add(mix, _whoosh(rng, 0.22, reverse=True) if False else _whoosh(rng, 0.22), max(0.0, start - 0.09), 0.24, -0.15)
    # Gentle glue + safety limiter for the generated WAV. Final EBU R128 mastering happens in FFmpeg.
    mix = np.tanh(mix * 1.05) / 1.05
    peak = float(np.max(np.abs(mix))) if len(mix) else 1.0
    if peak > 0.94:
        mix *= 0.94 / peak
    fade = min(int(0.08 * SR), n // 4)
    if fade:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        mix[:fade] *= ramp[:, None]; mix[-fade:] *= ramp[::-1, None]
    path = Path(output)
    _write_wav(path, mix)
    return path
