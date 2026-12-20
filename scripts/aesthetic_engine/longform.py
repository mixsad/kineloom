"""Long-form footage scanner: scene cuts, motion peaks, loudness and highlight candidates.

This is a deterministic editorial pre-pass, not a claim of story understanding.
It narrows an hour of footage to reviewable scenes and objective peaks; an Agent
or human then supplies story/dialogue semantics through the generated template.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .common import DirectorError, ffprobe_json, now_iso, safe_float, which, write_json


def _robust_unit(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=np.float32)
    if not len(values): return values
    lo, hi = np.percentile(values, [8.0, 92.0])
    return np.clip((values - lo) / max(1e-6, float(hi - lo)), 0.0, 1.0)


def _decode_video_features(path: Path, sample_fps: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, int, int, float]:
    info = ffprobe_json(path); streams = info.get("streams", []); v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v: raise DirectorError(f"没有视频流：{path}")
    duration = safe_float(info.get("format", {}).get("duration"), safe_float(v.get("duration"), 0.0)); sw, sh = int(v.get("width", 0)), int(v.get("height", 0))
    pw = 160; ph = max(2, int(round(sh / max(1, sw) * pw / 2.0)) * 2); frame_bytes = pw * ph * 3
    ff = which("ffmpeg") or "ffmpeg"; cmd = [ff, "-v", "error", "-i", str(path), "-an", "-vf", f"fps={sample_fps},scale={pw}:{ph}:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdout is not None
    motion: list[float] = []; diff_score: list[float] = []; sharp: list[float] = []; bright: list[float] = []; satur: list[float] = []; warm: list[float] = []
    prev_gray = None; prev_hist = None
    while True:
        raw = proc.stdout.read(frame_bytes)
        if len(raw) < frame_bytes: break
        rgb = np.frombuffer(raw, np.uint8).reshape(ph, pw, 3); gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32); hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [24, 8], [0, 180, 0, 256]); hist = hist.astype(np.float32).ravel(); hist /= max(1e-6, float(hist.sum()))
        if prev_gray is None:
            motion.append(0.0); diff_score.append(1.0)
        else:
            md = float(np.mean(np.abs(gray - prev_gray)) / 255.0); hd = float(np.sum(np.abs(hist - prev_hist)) * 0.5); pd = float(np.mean(np.abs(rgb.astype(np.int16) - prev_rgb.astype(np.int16))) / 255.0)
            motion.append(md); diff_score.append(0.58 * hd + 0.27 * pd + 0.15 * min(1.0, md * 5.0))
        sharp.append(float(cv2.Laplacian(gray, cv2.CV_32F).var())); bright.append(float(gray.mean() / 255.0)); satur.append(float(hsv[..., 1].mean() / 255.0)); warm.append(float((rgb[..., 0].mean() - rgb[..., 2].mean()) / 255.0))
        prev_gray, prev_hist, prev_rgb = gray, hist, rgb.copy()
    proc.stdout.close(); code = proc.wait()
    if code != 0 or not motion: raise DirectorError(f"FFmpeg 无法解码长视频特征：{path}")
    return np.asarray(motion, np.float32), np.asarray(diff_score, np.float32), np.asarray(sharp, np.float32), np.asarray(bright, np.float32), np.asarray(satur, np.float32), sw, sh, duration


def _audio_rms(path: Path, n_frames: int, sample_fps: float) -> np.ndarray:
    ff = which("ffmpeg") or "ffmpeg"; rate = 4000
    try:
        proc = subprocess.run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=240, check=False)
    except Exception: return np.zeros(n_frames, np.float32)
    if proc.returncode != 0 or len(proc.stdout) < 8: return np.zeros(n_frames, np.float32)
    y = np.frombuffer(proc.stdout, dtype="<f4"); block = max(1, int(round(rate / sample_fps))); out = np.zeros(n_frames, np.float32)
    for i in range(min(n_frames, int(math.ceil(len(y) / block)))):
        seg = y[i * block:(i + 1) * block]; out[i] = float(np.sqrt(np.mean(np.square(seg, dtype=np.float64)))) if len(seg) else 0.0
    return out


def _parse_srt(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8-sig"); cues: list[dict[str, Any]] = []
    pattern = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [x.strip() for x in block.splitlines() if x.strip()]; m = next((pattern.search(x) for x in lines if pattern.search(x)), None)
        if not m: continue
        g = list(map(int, m.groups())); a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0; b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        body = " ".join(x for x in lines if not pattern.search(x) and not x.isdigit())
        if body: cues.append({"start": round(a, 3), "end": round(b, 3), "text": body})
    return cues


def scan_long_video(video_path: str | Path, *, target_duration: float = 30.0, clip_length: float = 3.0, min_scene: float = 1.2, sample_fps: float = 4.0, annotations: str | Path | None = None, transcript: str | Path | None = None) -> dict[str, Any]:
    path = Path(video_path).expanduser().resolve(); motion, cut, sharp, bright, satur, width, height, duration = _decode_video_features(path, sample_fps)
    # warm metric is intentionally recomputed cheaply from brightness balance through second pass? Not needed for scoring.
    n = len(motion); step = 1.0 / sample_fps; motion_rms = _audio_rms(path, n, sample_fps); audio_norm = _robust_unit(np.sqrt(motion_rms))
    # Adaptive hard-cut threshold: absolute floor plus robust distance from normal motion.
    base = float(np.median(cut[1:])) if n > 1 else 0.0; mad = float(np.median(np.abs(cut[1:] - base))) if n > 1 else 0.0; threshold = max(0.16, base + 6.0 * max(mad, 0.008))
    cuts: list[int] = []
    for i in range(1, n):
        if cut[i] >= threshold and cut[i] >= cut[i - 1] and (not cuts or (i - cuts[-1]) / sample_fps >= min_scene): cuts.append(i)
    bounds = [0.0] + [i / sample_fps for i in cuts] + [duration if duration > 0 else n / sample_fps]
    bounds = sorted(set(round(x, 4) for x in bounds)); scenes: list[dict[str, Any]] = []
    for idx, (a, b) in enumerate(zip(bounds, bounds[1:]), 1):
        ia, ib = max(0, int(round(a * sample_fps))), min(n, max(int(round(b * sample_fps)), int(round(a * sample_fps)) + 1))
        if ib <= ia: continue
        mo = motion[ia:ib]; sm = np.convolve(mo, np.ones(5, np.float32) / 5.0, mode="same") if len(mo) >= 5 else mo; peak_local = int(np.argmax(sm)); peak_i = ia + peak_local
        scenes.append({"scene_id": f"SC{len(scenes) + 1:04d}", "start": a, "end": b, "duration": round(b - a, 4), "keyframe_time": round(min(b - .04, a + peak_local * step), 3), "action_peak_time": round(min(b - .04, a + peak_local * step), 3), "motion_mean": round(float(mo.mean()), 5), "motion_peak": round(float(mo.max()), 5), "motion_p95": round(float(np.percentile(mo, 95)), 5), "sharpness": round(float(sharp[ia:ib].mean()), 3), "brightness": round(float(bright[ia:ib].mean()), 4), "saturation": round(float(satur[ia:ib].mean()), 4), "loudness": round(float(audio_norm[ia:ib].mean()), 4)})
    if not scenes: raise DirectorError("长视频扫描没有得到任何场景")
    for key in ("motion_p95", "sharpness", "brightness", "saturation", "loudness"):
        vals = _robust_unit(np.asarray([s[key] for s in scenes], np.float32))
        for s, v in zip(scenes, vals): s["norm_" + key] = round(float(v), 4)
    ann: dict[str, Any] = {}; ann_path = Path(annotations).expanduser() if annotations else None
    if ann_path and ann_path.exists():
        raw = json.loads(ann_path.read_text(encoding="utf-8")); ann = raw.get("scenes", raw)
    cues = _parse_srt(Path(transcript).expanduser()) if transcript and Path(transcript).expanduser().exists() else []
    for s in scenes:
        note = ann.get(s["scene_id"], {}) if isinstance(ann, dict) else {}; s["semantic"] = note if isinstance(note, dict) else {}
        s["transcript"] = " ".join(c["text"] for c in cues if min(float(c["end"]), s["end"]) - max(float(c["start"]), s["start"]) > 0.08)
        hero = max(0.0, min(1.0, safe_float(note.get("hero_score"), 0.5))) if isinstance(note, dict) else .5
        black_penalty = max(0.0, .08 - s["brightness"]) * 3.0; blur_penalty = max(0.0, .035 - s["norm_sharpness"]) * .6
        s["highlight_score"] = round(max(0.0, .28 * s["norm_motion_p95"] + .17 * s["norm_sharpness"] + .14 * s["norm_loudness"] + .11 * s["norm_saturation"] + .24 * hero + .06 * s["norm_brightness"] - black_penalty - blur_penalty), 4)
    ranked = sorted(scenes, key=lambda s: s["highlight_score"], reverse=True); count = max(1, int(math.ceil(target_duration / max(.5, clip_length)))); chosen: list[dict[str, Any]] = []
    for s in ranked:
        if len(chosen) >= count: break
        if s["highlight_score"] <= .02 and len(chosen) >= 1: continue
        length = min(max(.5, clip_length), s["duration"]); peak = float(s.get("action_peak_time", s["start"] + s["duration"] / 2)); start = peak - length * .38; start = max(s["start"], min(start, s["end"] - length)); end = min(s["end"], start + length); note = s.get("semantic", {})
        reasons = [name for name, val in (("motion", s["norm_motion_p95"]), ("sharpness", s["norm_sharpness"]), ("loudness", s["norm_loudness"]), ("colour", s["norm_saturation"])) if val >= .62]
        chosen.append({"rank": len(chosen) + 1, "scene_id": s["scene_id"], "start": round(start, 3), "end": round(end, 3), "duration": round(end - start, 3), "action_peak_time": s["action_peak_time"], "score": s["highlight_score"], "reasons": reasons + list(note.get("role_tags", [])) if isinstance(note, dict) else reasons, "semantic": note, "transcript": s.get("transcript", "")})
    report = {"schema_version": "1.0", "analyzed_at": now_iso(), "video": str(path), "width": width, "height": height, "duration": round(duration, 3), "analysis": {"sample_fps": sample_fps, "probe_frames": n, "cut_threshold": round(threshold, 4), "method": "downscaled adaptive histogram/pixel cuts + motion peaks + audio RMS", "dialogue_understood": bool(cues), "semantic_review_loaded": bool(ann), "limits": "Objective scene/action candidates only; story, identity and dialogue meaning require transcript or Agent/human annotations."}, "scenes": scenes, "highlights": chosen, "review_template": {s["scene_id"]: {"hero_score": None, "role_tags": [], "subjects": [], "action": "", "dialogue_summary": "", "why_highlight": ""} for s in ranked[:min(len(ranked), max(count * 2, 12))]}}
    return report


def highlight_manifest(report: dict[str, Any]) -> dict[str, Any]:
    assets: list[dict[str, Any]] = []
    for h in report.get("highlights", []):
        note = h.get("semantic") or {}; scores = [0.0]
        assets.append({"type": "video", "path": report["video"], "preselected": True, "in": h["start"], "duration": h["duration"], "best_start": h["action_peak_time"], "width": report.get("width", 0), "height": report.get("height", 0), "quality_score": h["score"], "motion_mean": next((s.get("motion_mean", 0.0) for s in report.get("scenes", []) if s["scene_id"] == h["scene_id"]), 0.0), "subject_track": [], "subject_confidence": 0.0, "semantic": {"subjects": note.get("subjects", []), "scene": note.get("scene", []), "action": note.get("action", ""), "dialogue_summary": note.get("dialogue_summary", h.get("transcript", "")), "hero_score": float(note.get("hero_score") or min(1.0, .35 + h["score"] * .55)), "role_tags": [str(x).lower() for x in note.get("role_tags", [])] or h.get("reasons", []), "semantic_source": "longform_semantic_annotation" if note else "longform_objective_candidate", "needs_visual_review": not bool(note)}, "highlight": h})
    return {"schema_version": "1.0", "generated_at": now_iso(), "source_report": report.get("video"), "assets": assets}


def write_longform_review(report: dict[str, Any], output_dir: str | Path, max_scenes: int = 12) -> list[str]:
    """Render start/action-peak/end strips so an Agent or user can judge story meaning."""
    out = Path(output_dir).expanduser().resolve(); out.mkdir(parents=True, exist_ok=True); cap = cv2.VideoCapture(report["video"]); files: list[str] = []
    if not cap.isOpened(): return files
    tile_w, tile_h, title_h = 420, 280, 54
    for h in report.get("highlights", [])[:max_scenes]:
        times = [h["start"] + h["duration"] * .08, float(h["action_peak_time"]), h["end"] - h["duration"] * .08]; sheet = np.full((tile_h + title_h, tile_w * 3, 3), (12, 13, 18), np.uint8)
        for j, t in enumerate(times):
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0); ok, frame = cap.read()
            if ok and frame is not None:
                ph, pw = frame.shape[:2]; scale = min((tile_w - 12) / pw, (tile_h - 12) / ph); nw, nh = max(1, int(pw * scale)), max(1, int(ph * scale)); thumb = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA); ox = j * tile_w + (tile_w - nw) // 2; oy = title_h + (tile_h - nh) // 2; sheet[oy:oy + nh, ox:ox + nw] = thumb
            cv2.putText(sheet, f"#{h['rank']} {h['scene_id']}  {t:.2f}s  score {h['score']:.3f}", (j * tile_w + 12, 21), cv2.FONT_HERSHEY_SIMPLEX, .50, (238, 238, 230), 1, cv2.LINE_AA); cv2.putText(sheet, ("START" if j == 0 else "ACTION PEAK" if j == 1 else "END"), (j * tile_w + 12, 43), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 155, 90), 1, cv2.LINE_AA); cv2.line(sheet, (j * tile_w, title_h), (j * tile_w, title_h + tile_h), (50, 52, 62), 1)
        path = out / f"{h['rank']:02d}_{h['scene_id']}.jpg"; cv2.imwrite(str(path), sheet, [cv2.IMWRITE_JPEG_QUALITY, 92]); files.append(str(path))
    cap.release(); write_json(out / "scene_review_template.json", report.get("review_template", {})); return files


def save_longform_report(report: dict[str, Any], output: str | Path) -> Path:
    out = Path(output).expanduser().resolve(); write_json(out, report); write_json(out.parent / "highlight_manifest.json", highlight_manifest(report)); return out
