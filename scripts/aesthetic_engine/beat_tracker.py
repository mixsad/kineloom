"""Audio beat, tempo, downbeat and energy analysis for editorial timing.

The tracker is intentionally self-contained (NumPy/SciPy + FFmpeg decoding).
It estimates tempo from spectral-flux periodicity, tracks individual beats with
dynamic programming, then derives downbeats and per-beat energy. All timings are
seconds from the start of the decoded audio, so they can be used directly as
editorial cut points.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from scipy.fft import rfft
from scipy.ndimage import gaussian_filter1d

from .common import DirectorError, now_iso, safe_float, which, write_json


ANALYZER = "spectral-flux/tempogram/dp-beat/v1"
SAMPLE_RATE = 22050
N_FFT = 1024
HOP = 256
FRAME_RATE = SAMPLE_RATE / HOP


def _empty_result(audio_path: str | Path, duration: float, hint_bpm: float | None, warning: str, bpm_confidence: float = 0.0) -> dict[str, Any]:
    bpm = float(hint_bpm) if hint_bpm and 40.0 <= float(hint_bpm) <= 220.0 else 120.0
    period = 60.0 / bpm
    beats = _uniform_beats(0.0, max(0.0, duration), period)
    return _pack_result(audio_path, duration, bpm, bpm_confidence, beats, [0.0] * len(beats), list(range(0, len(beats), 4)), [0.0] * len(beats), "fallback", [warning], {"analyzer": ANALYZER})


def _uniform_beats(start: float, duration: float, period: float) -> list[float]:
    if duration <= 0 or period <= 0:
        return []
    values: list[float] = []
    t = float(start)
    while t <= duration + 1e-6:
        values.append(round(max(0.0, min(duration, t)), 4))
        t += period
    return values


def _pack_result(audio_path: str | Path, duration: float, bpm: float, confidence: float, beats: list[float], strengths: list[float], downbeat_indices: list[int], energy: list[float], beat_source: str, warnings: list[str], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    beat_times = [round(float(x), 4) for x in beats]
    db = sorted({int(i) for i in downbeat_indices if 0 <= int(i) < len(beat_times)})
    result: dict[str, Any] = {
        "schema_version": "1.0",
        "analyzed_at": now_iso(),
        "source": "provided",
        "audio_path": str(Path(audio_path).expanduser()),
        "duration": round(float(duration), 4),
        "analyzer": ANALYZER,
        "bpm": round(float(bpm), 3),
        "bpm_confidence": round(float(max(0.0, min(1.0, confidence))), 4),
        "beat_period": round(60.0 / max(1.0, float(bpm)), 5),
        "beat_source": beat_source,
        "beats": beat_times,
        "beat_strengths": [round(float(max(0.0, min(1.0, x))), 4) for x in strengths],
        "downbeats": [beat_times[i] for i in db],
        "downbeat_indices": db,
        "energy_times": beat_times,
        "energy_curve": [round(float(max(0.0, min(1.0, x))), 4) for x in energy],
        "warnings": warnings,
    }
    if extra:
        result.update(extra)
    return result


def _decode(audio_path: Path, duration: float | None) -> tuple[np.ndarray, float]:
    ffmpeg = which("ffmpeg") or "ffmpeg"
    cmd = [ffmpeg, "-v", "error", "-i", str(audio_path), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=180)
    except FileNotFoundError as exc:
        raise DirectorError("缺少 FFmpeg，无法解码音频节拍") from exc
    if proc.returncode != 0 or len(proc.stdout) < 4:
        tail = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise DirectorError("音频无法解码：" + " | ".join(tail))
    y = np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32, copy=True)
    actual = len(y) / SAMPLE_RATE
    if duration is not None and duration > 0:
        target = int(round(duration * SAMPLE_RATE))
        if len(y) > target:
            y = y[:target]
        elif len(y) < target:
            y = np.pad(y, (0, target - len(y)))
        actual = float(duration)
    return y, actual


def _spectral_features(y: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return full flux, low-band flux, high-band flux and frame times."""
    n = len(y)
    if n == 0:
        return np.zeros(0, np.float32), np.zeros(0, np.float32), np.zeros(0, np.float32), np.zeros(0, np.float32)
    pad_left = N_FFT // 2
    # Center each frame at k*HOP samples. At least one full window is required.
    padded = np.pad(y, (pad_left, pad_left + HOP), mode="constant")
    frame_count = max(1, int(math.floor((len(padded) - N_FFT) / HOP)) + 1)
    window = np.hanning(N_FFT).astype(np.float32)
    flux_chunks: list[np.ndarray] = []; low_chunks: list[np.ndarray] = []; high_chunks: list[np.ndarray] = []
    prev: np.ndarray | None = None
    block = 512
    for begin in range(0, frame_count, block):
        count = min(block, frame_count - begin)
        starts = (np.arange(begin, begin + count, dtype=np.int64) * HOP)
        frames = np.stack([padded[int(s):int(s) + N_FFT] for s in starts], axis=0) * window[None, :]
        mag = np.abs(rfft(frames, axis=1)).astype(np.float32)
        logmag = np.log1p(18.0 * mag)
        if prev is None:
            prev = logmag[0].copy()
        diff = np.diff(np.concatenate([prev[None, :], logmag], axis=0), axis=0)
        positive = np.maximum(diff, 0.0)
        # Weighted mean spectral flux. Low band carries kick/bass; high band
        # carries hats and consonant transients.
        flux_chunks.append(np.mean(positive, axis=1))
        low_chunks.append(np.mean(positive[:, :11], axis=1))
        high_chunks.append(np.mean(positive[:, 95:260], axis=1))
        prev = logmag[-1].copy()
    full = np.concatenate(flux_chunks).astype(np.float32)
    low = np.concatenate(low_chunks).astype(np.float32)
    high = np.concatenate(high_chunks).astype(np.float32)
    times = (np.arange(frame_count, dtype=np.float32) * HOP / SAMPLE_RATE)
    return full, low, high, times


def _normalise_novelty(x: np.ndarray, sigma: float = 1.0) -> np.ndarray:
    if len(x) == 0:
        return x.astype(np.float32)
    smooth = gaussian_filter1d(x.astype(np.float32), sigma=max(0.5, sigma), mode="nearest")
    # Remove slowly varying loudness so a chorus is not "one giant onset".
    slow = gaussian_filter1d(smooth, sigma=max(3.0, FRAME_RATE * 0.23), mode="nearest")
    novelty = np.maximum(smooth - 0.72 * slow, 0.0)
    scale = float(np.percentile(novelty, 96.0)) if len(novelty) else 0.0
    if scale > 1e-8:
        novelty /= scale
    return np.clip(novelty, 0.0, 2.0).astype(np.float32)


def _autocorrelation(x: np.ndarray) -> np.ndarray:
    n = len(x)
    if n < 4:
        return np.zeros(max(1, n), np.float32)
    z = x.astype(np.float64) - float(np.mean(x))
    nfft = 1 << int(math.ceil(math.log2(max(2, 2 * n))))
    spec = np.fft.rfft(z, nfft)
    ac = np.fft.irfft(spec * np.conjugate(spec), nfft)[:n]
    if ac[0] <= 1e-12:
        return np.zeros(n, np.float32)
    # Unbiased normalisation keeps long-period peaks comparable.
    ac /= np.maximum(1.0, n - np.arange(n, dtype=np.float64))
    ac /= ac[0]
    return np.clip(ac, -1.0, 2.0).astype(np.float32)


def _interp_ac(ac: np.ndarray, lag: float) -> float:
    if lag <= 0 or lag >= len(ac) - 1:
        return 0.0
    lo = int(math.floor(lag)); frac = lag - lo
    return float(ac[lo] * (1.0 - frac) + ac[lo + 1] * frac)


def _estimate_tempo(onset: np.ndarray, low: np.ndarray, hint_bpm: float | None) -> tuple[float, float, dict[str, Any]]:
    ac = _autocorrelation(onset)
    low_ac = _autocorrelation(low)
    candidates = np.arange(55.0, 190.0001, 0.25)
    scores = np.zeros(len(candidates), dtype=np.float64)
    for i, bpm in enumerate(candidates):
        lag = FRAME_RATE * 60.0 / bpm
        # Beat, half-bar and bar periodicities; low-frequency autocorrelation
        # disambiguates eighth-note hi-hat patterns from the real kick pulse.
        full_score = _interp_ac(ac, lag) + 0.50 * _interp_ac(ac, 2 * lag) + 0.22 * _interp_ac(ac, 4 * lag)
        low_score = _interp_ac(low_ac, lag) + 0.42 * _interp_ac(low_ac, 2 * lag)
        prior = math.exp(-0.5 * (math.log2(bpm / 120.0) / 0.44) ** 2)
        # Octave resolution: autocorrelation necessarily peaks at every multiple
        # of the beat period. A perceptual tempo prior keeps a clear 120 BPM
        # kick/snare pulse from being reported as 60 BPM just because two-beat
        # autocorrelation is slightly higher; genuinely sparse 60 BPM material
        # still wins because it has no half-tempo evidence.
        value = (full_score + 0.24 * low_score) * (0.48 + 0.52 * prior)
        if hint_bpm and 40 <= hint_bpm <= 220:
            value += 0.045 * math.exp(-0.5 * (math.log2(bpm / float(hint_bpm)) / 0.24) ** 2)
        scores[i] = value
    best_i = int(np.argmax(scores)); best_bpm = float(candidates[best_i]); best_score = float(scores[best_i])
    # Parabolic sub-grid refinement when the peak is internal.
    if 0 < best_i < len(scores) - 1:
        y0, y1, y2 = scores[best_i - 1], scores[best_i], scores[best_i + 1]
        denom = y0 - 2 * y1 + y2
        if abs(denom) > 1e-10:
            delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
            best_bpm = float(candidates[best_i] + delta * 0.25)
    median = float(np.median(scores)); spread = float(np.percentile(scores, 90) - np.percentile(scores, 10))
    contrast = (best_score - median) / max(1e-5, best_score - np.percentile(scores, 20) + 1e-5)
    periodicity = max(0.0, min(1.0, (_interp_ac(ac, FRAME_RATE * 60.0 / best_bpm) - 0.03) / 0.55))
    confidence = float(np.clip(0.55 * contrast + 0.45 * periodicity, 0.0, 1.0))
    detail = {"ac_peak": round(_interp_ac(ac, FRAME_RATE * 60.0 / best_bpm), 4), "score_contrast": round(float(contrast), 4), "tempo_top3": [{"bpm": round(float(candidates[j]), 2), "score": round(float(scores[j]), 4)} for j in np.argsort(scores)[-3:][::-1]]}
    return best_bpm, confidence, detail


def _track_beats_dp(onset: np.ndarray, bpm: float, times: np.ndarray) -> np.ndarray:
    n = len(onset)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    period = FRAME_RATE * 60.0 / max(40.0, bpm)
    lo = max(1, int(round(period * 0.68))); hi = max(lo + 1, int(round(period * 1.34)))
    tightness = 34.0
    dp = onset.astype(np.float64).copy(); back = np.full(n, -1, dtype=np.int32)
    for t in range(n):
        a = max(0, t - hi); b = t - lo
        if b < a:
            continue
        prev = np.arange(a, b + 1, dtype=np.int32)
        lags = (t - prev).astype(np.float64)
        penalty = tightness * np.log(lags / period) ** 2
        candidates = dp[prev] - penalty
        j = int(np.argmax(candidates)); back[t] = int(prev[j]); dp[t] += float(candidates[j])
    # End in the strongest periodic zone near the end, not on an arbitrary last frame.
    tail = max(1, int(round(period * 0.55)))
    end = int(n - tail + np.argmax(dp[n - tail:])) if n > tail else int(np.argmax(dp))
    frames: list[int] = []
    cur = end
    while cur >= 0:
        frames.append(cur); cur = int(back[cur])
    frames.reverse()
    if not frames:
        return frames_to_array([], times)
    return np.array(frames, dtype=np.int64)


def frames_to_array(frames: list[int], times: np.ndarray) -> np.ndarray:
    return np.array([times[i] for i in frames if 0 <= i < len(times)], dtype=np.float64)


def _refine_time(frame: int, onset: np.ndarray, times: np.ndarray) -> float:
    if frame <= 0 or frame >= len(onset) - 1:
        return float(times[min(max(0, frame), len(times) - 1)])
    a, b, c = float(onset[frame - 1]), float(onset[frame]), float(onset[frame + 1])
    denom = a - 2 * b + c
    delta = 0.5 * (a - c) / denom if abs(denom) > 1e-9 else 0.0
    delta = max(-0.5, min(0.5, delta))
    return float((frame + delta) / FRAME_RATE)


def _per_beat(values: np.ndarray, frames: np.ndarray, radius: int = 2) -> list[float]:
    out: list[float] = []
    n = len(values)
    for frame in frames:
        a = max(0, int(frame) - radius); b = min(n, int(frame) + radius + 1)
        out.append(float(np.max(values[a:b])) if b > a else 0.0)
    return out


def _energy_per_beat(y: np.ndarray, beats: list[float], duration: float) -> list[float]:
    if not beats:
        return []
    raw: list[float] = []
    for i, t in enumerate(beats):
        prev_t = beats[i - 1] if i > 0 else max(0.0, t - (beats[1] - t if len(beats) > 1 else 0.5))
        next_t = beats[i + 1] if i + 1 < len(beats) else min(duration, t + (t - beats[i - 1] if i > 0 else 0.5))
        a = max(0.0, 0.5 * (prev_t + t)); b = min(duration, 0.5 * (t + next_t))
        ia, ib = int(a * SAMPLE_RATE), max(int(a * SAMPLE_RATE) + 1, int(b * SAMPLE_RATE))
        seg = y[ia:min(len(y), ib)]
        raw.append(float(np.sqrt(np.mean(np.square(seg, dtype=np.float64)))) if len(seg) else 0.0)
    arr = np.asarray(raw, dtype=np.float64)
    if len(arr) == 0:
        return []
    floor = float(np.percentile(arr, 8)); ceil = float(np.percentile(arr, 96))
    if ceil - floor < 1e-6:
        return [0.5] * len(arr)
    return [float(np.clip((x - floor) / (ceil - floor), 0.0, 1.0)) for x in arr]


def track_beats(audio_path: str | Path, duration: float | None = None, hint_bpm: float | None = None) -> dict[str, Any]:
    """Analyze an audio file or video soundtrack and return a JSON-ready beat map."""
    path = Path(audio_path).expanduser()
    warnings: list[str] = []
    hint = float(hint_bpm) if hint_bpm is not None and safe_float(hint_bpm, 0.0) > 0 else None
    try:
        y, dur = _decode(path, duration)
    except Exception as exc:
        return _empty_result(path, float(duration or 0.0), hint, f"decode_failed: {exc}")
    if dur <= 0 or len(y) < max(256, int(SAMPLE_RATE * 0.18)):
        return _empty_result(path, dur, hint, "audio_too_short_for_reliable_tracking")
    # Remove DC and check whether anything audible exists.
    y = y - np.mean(y, dtype=np.float64).astype(np.float32)
    rms = float(np.sqrt(np.mean(np.square(y, dtype=np.float64))))
    if rms < 2e-5:
        return _empty_result(path, dur, hint, "audio_is_silent_or_below_noise_floor")
    full_flux, low_flux, high_flux, times = _spectral_features(y)
    if len(times) < 4:
        return _empty_result(path, dur, hint, "not_enough_spectral_frames")
    raw_p50, raw_p99 = [float(x) for x in np.percentile(full_flux, [50, 99])]
    raw_peakness = raw_p99 / max(1e-8, raw_p50 + 0.05 * raw_p99)
    raw_active = float(np.mean(full_flux > max(0.012, 0.25 * raw_p99)))
    # Stationary noise has spectral flux everywhere (active nearly 1), while a
    # steady tone only has one boundary frame (active nearly 0). Neither has
    # the sparse, repeating transients required for a meaningful beat map.
    if raw_peakness < 4.0 or raw_active < 0.015 or raw_active > 0.70:
        result = _empty_result(path, dur, hint, "no_periodic_transients_detected", 0.0)
        result.update({"raw_flux_peakness": round(raw_peakness, 3), "raw_active_fraction": round(raw_active, 4)})
        return result
    onset = _normalise_novelty(full_flux, 1.0)
    low = _normalise_novelty(low_flux, 1.0)
    high = _normalise_novelty(high_flux, 1.0)
    # Combined onset is richer than full flux alone but retains broad-band transients.
    comb = np.clip(0.70 * onset + 0.22 * low + 0.08 * high, 0.0, 2.0).astype(np.float32)
    peak = float(np.percentile(comb, 98)) if len(comb) else 0.0
    if peak < 0.08:
        return _empty_result(path, dur, hint, "no_reliable_onsets_detected", 0.0)
    bpm, confidence, tempo_detail = _estimate_tempo(comb, low, hint)
    frames = _track_beats_dp(comb, bpm, times)
    if len(frames) < 2:
        result = _empty_result(path, dur, hint or bpm, "dynamic_programming_found_fewer_than_two_beats", confidence)
        result["tempo_detail"] = tempo_detail
        return result
    beat_times = [_refine_time(int(f), comb, times) for f in frames]
    # Keep strictly increasing beats inside [0, duration].
    cleaned: list[tuple[int, float]] = []
    for f, t in zip(frames, beat_times):
        t = max(0.0, min(dur, t))
        if not cleaned or t > cleaned[-1][1] + 0.06:
            cleaned.append((int(f), float(t)))
    frames = np.array([x[0] for x in cleaned], dtype=np.int64); beat_times = [x[1] for x in cleaned]
    if len(beat_times) < 2:
        return _empty_result(path, dur, hint or bpm, "cleaned_beat_sequence_too_short", confidence)
    # Fill any large trailing hole with the tracked median period; never invent beats before the first detected onset.
    intervals = np.diff(np.asarray(beat_times, dtype=np.float64))
    good_intervals = intervals[(intervals > 0.18) & (intervals < 2.0)]
    period = float(np.median(good_intervals)) if len(good_intervals) else 60.0 / bpm
    while beat_times[-1] + period <= dur + 0.03:
        beat_times.append(min(dur, beat_times[-1] + period))
    if dur - beat_times[-1] > period * 1.45:
        warnings.append("last_beat_far_from_track_end")
    strengths_raw = _per_beat(comb, frames, radius=2)
    strong_scale = float(np.percentile(strengths_raw, 95)) if strengths_raw else 0.0
    strengths = [float(np.clip(x / max(0.08, strong_scale), 0.0, 1.0)) for x in strengths_raw] + [0.35] * (len(beat_times) - len(strengths_raw))
    low_at_beats = _per_beat(low, frames, radius=2)
    low_scale = float(np.percentile(low_at_beats, 92)) if low_at_beats else 0.0
    low_at_beats = [float(np.clip(x / max(0.08, low_scale), 0.0, 1.0)) for x in low_at_beats] + [0.25] * (len(beat_times) - len(low_at_beats))
    # A transient exactly on sample zero has no previous spectral frame, so its
    # causal flux is zero. Restore that first accent from the steady distribution
    # before choosing the bar phase; otherwise the first bar is unfairly penalised.
    if low_at_beats[0] < 0.12 and strengths[0] < 0.12 and beat_times[0] < max(0.08, period * 0.30):
        low_pos = [x for x in low_at_beats[1:] if x > 0.25]
        full_pos = [x for x in strengths[:-1] if x > 0.25]
        if low_pos:
            low_at_beats[0] = float(np.percentile(low_pos, 80.0))
        if full_pos:
            strengths[0] = float(np.percentile(full_pos, 80.0))
    # 4/4 downbeat phase: low-frequency accents dominate, with a small bonus when
    # the next two beats alternate stronger/weaker like kick-snare-kick-snare.
    phases = []
    for phase in range(4):
        idx = list(range(phase, len(beat_times), 4)); score = float(np.mean([0.72 * low_at_beats[i] + 0.28 * strengths[i] for i in idx])) if idx else 0.0
        phases.append(score)
    best_phase = int(np.argmax(phases))
    db_phase = best_phase
    # With a simple kick/snare pattern, phases 1 and 3 can be musically
    # indistinguishable when the engine starts exactly on a strong beat. Within
    # a small tolerance, prefer the bar that starts at the first tracked beat.
    if beat_times[0] < max(0.08, period * 0.30) and phases[0] >= max(phases) - 0.12:
        db_phase = 0
    downbeat_indices = list(range(db_phase, len(beat_times), 4))
    energy = _energy_per_beat(y, beat_times, dur)
    conf = float(np.clip(confidence * (0.72 + 0.28 * min(1.0, len(beat_times) / max(4.0, dur * bpm / 60.0 * 0.75))), 0.0, 1.0))
    if conf < 0.055:
        warnings.append("weak_tempo_confidence_fallback_grid_used")
        fallback_bpm = hint if hint else bpm
        fb_period = 60.0 / fallback_bpm
        fb_beats = _uniform_beats(0.0, dur, fb_period)
        result = _pack_result(path, dur, fallback_bpm, conf, fb_beats, [0.0] * len(fb_beats), list(range(0, len(fb_beats), 4)), [0.0] * len(fb_beats), "fallback", warnings, {"tempo_detail": tempo_detail, "rms": round(rms, 6), "raw_tracked_beats": [round(x, 4) for x in beat_times]})
        return result
    result = _pack_result(path, dur, bpm, conf, beat_times, strengths, downbeat_indices, energy, "tracked", warnings, {"tempo_detail": tempo_detail, "rms": round(rms, 6), "downbeat_phase": db_phase, "downbeat_phase_scores": [round(x, 4) for x in phases], "median_beat_interval": round(period, 5)})
    return result


def analyze_to_file(audio_path: str | Path, output_json: str | Path, duration: float | None = None, hint_bpm: float | None = None, source: str = "provided") -> dict[str, Any]:
    """Run the tracker and atomically write the complete analysis JSON."""
    result = track_beats(audio_path, duration=duration, hint_bpm=hint_bpm)
    result["source"] = source
    write_json(Path(output_json), result)
    return result


__all__ = ["track_beats", "analyze_to_file", "ANALYZER"]
