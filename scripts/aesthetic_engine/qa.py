"""Objective post-render checks, loudness measurement, and visual contact sheets."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .common import DirectorError, clamp, decode, ffprobe_json, now_iso, read_json, run, safe_float, which, write_json, write_text
from .motion_generator import get_font


def _raster(rate: str) -> float:
    try:
        a, b = rate.split("/"); return float(a) / float(b or 1)
    except Exception:
        return safe_float(rate)


def _measure_loudness(path: Path, duration: float) -> dict[str, float | None]:
    proc = run([which("ffmpeg") or "ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-t", f"{duration:.3f}", "-vn", "-af", "loudnorm=I=-14:TP=-1:LRA=7:print_format=json", "-f", "null", "-"], check=False, timeout=max(60, duration * 5))
    text = proc.stderr.decode("utf-8", "replace")
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", text, re.S)
    if not matches:
        return {"integrated_lufs": None, "true_peak_dbtp": None, "lra_lu": None}
    try:
        d = json.loads(matches[-1])
        return {"integrated_lufs": float(d.get("input_i")), "true_peak_dbtp": float(d.get("input_tp")), "lra_lu": float(d.get("input_lra"))}
    except Exception:
        return {"integrated_lufs": None, "true_peak_dbtp": None, "lra_lu": None}


def _frame_at(cap: cv2.VideoCapture, t: float) -> np.ndarray | None:
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000)
    ok, frame = cap.read()
    if not ok or frame is None:
        return None
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


def build_contact_sheet(video: Path, timeline: dict[str, Any], output: Path, *, max_shots: int = 30) -> dict[str, Any]:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise DirectorError(f"QA 无法打开成片：{video}")
    shots = timeline["shots"]
    if len(shots) > max_shots:
        indices = sorted(set(int(round(i)) for i in np.linspace(0, len(shots) - 1, max_shots)))
        chosen = [shots[i] for i in indices]
    else:
        chosen = shots
    ratio = float(timeline["canvas"]["width"]) / float(timeline["canvas"]["height"])
    if ratio < 0.8:
        tw, th, cols = 180, 320, 5
    elif ratio < 1.25:
        tw, th, cols = 220, 220, 5
    else:
        tw, th, cols = 336, 189, 4
    rows = math.ceil(len(chosen) / cols)
    gap, label_h, pad = 12, 34, 22
    sheet_w = pad * 2 + cols * tw + (cols - 1) * gap
    sheet_h = pad * 2 + 56 + rows * (th + label_h) + (rows - 1) * gap
    sheet = Image.new("RGB", (sheet_w, sheet_h), (10, 11, 15))
    draw = ImageDraw.Draw(sheet)
    title_text = f"{timeline.get('title', 'Video')}  /  SHOT CONTACT SHEET"
    f_title = get_font(27, "neo_grotesk", any(ord(c) > 0x2E7F for c in title_text), 700)
    f_meta = get_font(19, "neo_grotesk", False, 500)
    accent = tuple(int(timeline["palette"]["swatches"][-1].lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
    draw.text((pad, pad - 2), title_text, font=f_title, fill=(240, 240, 235))
    draw.rectangle((pad, pad + 34, pad + 88, pad + 38), fill=accent)
    mean_lumas: list[float] = []
    for i, shot in enumerate(chosen):
        row, col = divmod(i, cols)
        x = pad + col * (tw + gap)
        y = pad + 56 + row * (th + label_h + gap)
        frame = _frame_at(cap, float(shot["start"]) + float(shot["duration"]) * 0.56)
        if frame is None:
            tile = np.zeros((th, tw, 3), np.uint8)
        else:
            mean_lumas.append(float(np.mean(frame)))
            tile = cv2.resize(frame, (tw, th), interpolation=cv2.INTER_AREA)
        sheet.paste(Image.fromarray(tile), (x, y))
        draw.rectangle((x, y, x + tw - 1, y + th - 1), outline=(48, 50, 60), width=1)
        label = f"{shot['id']}  {shot['start']:.2f}s  {shot.get('role','')}"
        draw.text((x, y + th + 7), label, font=f_meta, fill=(206, 208, 214))
    cap.release()
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=91, optimize=True)
    return {"path": str(output), "frames": len(chosen), "mean_sample_luma": round(float(np.mean(mean_lumas)), 2) if mean_lumas else 0.0}


def export_hero_frames(video: Path, timeline: dict[str, Any], qa_dir: Path) -> list[str]:
    cap = cv2.VideoCapture(str(video)); frames_dir = qa_dir / "frames"; frames_dir.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for i, p in enumerate((0.025, 0.16, 0.34, 0.54, 0.72, 0.88, 0.975)):
        t = clamp(p * float(timeline["duration"]), 0.0, max(0.0, float(timeline["duration"]) - 0.04))
        rgb = _frame_at(cap, t)
        if rgb is not None:
            path = frames_dir / f"{i + 1:02d}_{t:05.2f}s.jpg"
            Image.fromarray(rgb).save(path, quality=92, subsampling=1)
            paths.append(str(path))
    cap.release()
    return paths


def _creative_signals(timeline: dict[str, Any]) -> dict[str, Any]:
    shots = timeline["shots"]; duration = float(timeline["duration"]); n = len(shots)
    densities = {}
    for lo, hi, name in ((0.0, 0.125, "hook"), (0.125, 0.50, "build"), (0.50, 0.86, "peak"), (0.86, 1.0, "payoff")):
        count = sum(1 for s in shots if lo <= float(s["start"]) / duration < hi)
        span = max(1e-6, (hi - lo) * duration)
        densities[name] = round(count / span, 3)
    first = shots[0] if shots else {}
    overlays = [ov for s in shots for ov in s.get("overlays", [])]
    hook_text = next((ov for ov in overlays if ov.get("role") == "hook"), None)
    energy = float(load_mood_energy(timeline))
    scores = {
        "hook_speed": round(10 * (1.0 if float(first.get("duration", 9)) <= (1.1 if energy > 0.7 else 2.4) else 0.55), 1),
        "rhythm_arc": round(10 * (1.0 if densities["peak"] >= densities["build"] * 0.95 else 0.6), 1),
        "copy_present": 10.0 if len(overlays) >= 2 else (7.0 if overlays else 0.0),
        "payoff_clarity": 10.0 if any(ov.get("role") in ("payoff", "cta") for ov in overlays) else 5.0,
        "title_safety": 10.0 if all(ov.get("position") in ("center", "upper_center", "lower_center") for ov in overlays) else 6.0,
    }
    music = timeline.get("music", {}) or {}; bpm = safe_float(music.get("bpm"), safe_float((timeline.get("style") or {}).get("bpm"), 120.0)); period = 60.0 / max(1.0, bpm)
    if music.get("beat_source") == "tracked" and music.get("beats"):
        grid = sorted(float(x) for x in music["beats"])
    else:
        grid = [i * period for i in range(int(math.ceil(duration / period)) + 3)]
    errors_ms: list[float] = []
    for cut in (float(s["start"]) for s in shots[1:]):
        if grid: errors_ms.append(min(abs(cut - b) for b in grid) * 1000.0)
    sync_warnings: list[str] = []
    if music.get("beat_source") == "tracked":
        if music.get("phase_confidence") is not None and float(music.get("phase_confidence")) < 0.16: sync_warnings.append("beat_phase_ambiguous: BPM is reliable but low-frequency phase separation is weak")
        if music.get("downbeat_confidence") is not None and float(music.get("downbeat_confidence")) < 0.12: sync_warnings.append("downbeat_ambiguous: do not treat every fourth beat as a confident bar start")
    sync = {"bpm": round(bpm, 3), "beat_source": music.get("beat_source", "synthesized_grid"), "tempo_confidence": music.get("beat_confidence"), "phase_confidence": music.get("phase_confidence"), "downbeat_confidence": music.get("downbeat_confidence"), "cuts_evaluated": len(errors_ms), "mean_cut_error_ms": round(float(np.mean(errors_ms)), 2) if errors_ms else None, "max_cut_error_ms": round(float(np.max(errors_ms)), 2) if errors_ms else None, "cuts_within_50ms": sum(e <= 50.0 for e in errors_ms), "warnings": sync_warnings}
    return {"density_shots_per_second": densities, "hook_title_present": bool(hook_text), "hook_title_start": hook_text.get("start") if hook_text else None, "overlay_count": len(overlays), "music_sync": sync, "template_signal_scores_0_10": scores}


def _measure_aesthetic(video: Path, timeline: dict[str, Any], sample_count: int = 12) -> dict[str, Any]:
    """Measure distribution, colour-role balance and negative space on real pixels."""
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return {"available": False}
    duration = float(timeline["duration"])
    roles = (timeline.get("palette") or {}).get("roles") or {}
    role_order = ["ground", "atmosphere", "primary", "accent", "highlight"]
    palette = []
    if all(k in roles for k in role_order):
        for k in role_order:
            raw = str(roles[k]).lstrip("#"); palette.append([int(raw[i:i + 2], 16) for i in (4, 2, 0)])  # BGR
    palette_np = np.array(palette, dtype=np.float32) if palette else None
    per_frame: list[dict[str, Any]] = []
    for i in range(sample_count):
        t = duration * (i + 0.5) / sample_count
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        w = 180; h = max(2, int(round(frame.shape[0] * w / max(1, frame.shape[1]))))
        small = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32)
        gray = cv2.cvtColor(small.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3); gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        edge = np.sqrt(gx * gx + gy * gy)
        p1, p50, p95, p99 = [float(x) for x in np.percentile(gray, [1, 50, 95, 99])]
        item: dict[str, Any] = {
            "t": round(t, 3), "luma_mean": round(float(gray.mean()), 2), "luma_std": round(float(gray.std()), 2), "luma_p01": round(p1, 2), "luma_p50": round(p50, 2), "luma_p99": round(p99, 2),
            "highlight_clip_fraction": round(float(np.mean(np.max(small, axis=2) >= 251.0)), 4), "shadow_crush_fraction": round(float(np.mean(gray <= 4.0)), 4), "focal_contrast": round(p99 - p50, 2),
            "negative_space_fraction": round(float(np.mean(edge < 28.0)), 4), "edge_density": round(float(np.mean(edge) / 255.0), 5),
        }
        if palette_np is not None:
            pixels = small.reshape(-1, 1, 3); d = np.sum((pixels - palette_np.reshape(1, -1, 3)) ** 2, axis=2); nearest = np.argmin(d, axis=1)
            item["color_roles"] = {name: round(float(np.mean(nearest == idx)), 4) for idx, name in enumerate(role_order)}
        per_frame.append(item)
    cap.release()
    if not per_frame:
        return {"available": False}
    def avg(key: str) -> float:
        return round(float(np.mean([f[key] for f in per_frame])), 4)
    roles_avg = {name: round(float(np.mean([f["color_roles"][name] for f in per_frame if "color_roles" in f])), 4) for name in role_order} if palette_np is not None else {}
    metrics = {
        "available": True, "sample_frames": len(per_frame), "luma_mean": avg("luma_mean"), "luma_std": avg("luma_std"), "luma_p01": avg("luma_p01"), "luma_p99": avg("luma_p99"), "focal_contrast": avg("focal_contrast"),
        "highlight_clip_fraction": avg("highlight_clip_fraction"), "shadow_crush_fraction": avg("shadow_crush_fraction"), "negative_space_fraction": avg("negative_space_fraction"), "edge_density": avg("edge_density"), "color_role_coverage": roles_avg,
        "per_frame": per_frame,
    }
    warnings: list[str] = []
    if metrics["highlight_clip_fraction"] > 0.16: warnings.append("高光溢出面积偏大：减少同时发亮的元素或降低 bloom/halation。")
    if metrics["shadow_crush_fraction"] > 0.42: warnings.append("大面积暗部压到近黑：抬高环境层或降低黑位对比，保住材质层次。")
    if metrics["luma_std"] < 17: warnings.append("整片明暗层次偏平：检查是否有足够暗场、主体和峰值高光。")
    if roles_avg:
        if roles_avg.get("accent", 0) > 0.20: warnings.append("强调色覆盖过大：把重音留给真正的主角或峰值。")
        if roles_avg.get("ground", 0) + roles_avg.get("atmosphere", 0) < 0.18: warnings.append("环境色占比过低：画面可能缺少安静负空间或色彩层级。")
    if metrics["negative_space_fraction"] < 0.22: warnings.append("低边缘密度区域很少：画面可能过满，给标题与眼睛留出呼吸。")
    accents = int((timeline.get("production_notes") or {}).get("whole_frame_accents", 0) or 0)
    if accents > 3: warnings.append(f"全画面冲击 {accents} 次，超过风格预算 3 次。")
    metrics["warnings"] = warnings
    return metrics


def load_mood_energy(timeline: dict[str, Any]) -> float:
    try:
        return float(read_json(Path(__file__).resolve().parents[2] / "assets" / "creative-recipes.json")["styles"][timeline["style"]["id"]]["energy"])
    except Exception:
        return 0.6


def run_qa(project_dir: str | Path, video: str | Path | None = None) -> dict[str, Any]:
    project = Path(project_dir).expanduser().resolve(); qa_dir = project / "qa"; qa_dir.mkdir(exist_ok=True)
    timeline = read_json(project / "timeline.json")
    video_path = Path(video).expanduser().resolve() if video else project / "renders" / "final.mp4"
    if not video_path.exists():
        raise DirectorError(f"找不到待质检成片：{video_path}")
    probe = ffprobe_json(video_path)
    streams = probe.get("streams", [])
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    aus = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not vs:
        raise DirectorError("成片没有视频流")
    fmt = probe.get("format", {})
    actual_duration = safe_float(fmt.get("duration"), 0.0)
    expected_duration = float(timeline["duration"])
    canvas = timeline["canvas"]
    W, H, fps = int(vs.get("width", 0)), int(vs.get("height", 0)), _raster(str(vs.get("avg_frame_rate", "0/1")))
    target_frames = int(round(expected_duration * float(canvas["fps"])))
    video_frames = int(safe_float(vs.get("nb_frames"), 0.0))
    if video_frames <= 0:
        video_frames = int(round(safe_float(vs.get("duration"), 0.0) * fps))
    video_stream_duration = video_frames / fps if fps else 0.0
    luma = _measure_loudness(video_path, actual_duration) if aus else {"integrated_lufs": None, "true_peak_dbtp": None, "lra_lu": None}
    checks: list[dict[str, Any]] = []
    def check(name: str, passed: bool, expected: str, actual: str, severity: str = "fail") -> None:
        checks.append({"name": name, "passed": bool(passed), "severity": severity, "expected": expected, "actual": actual})
    check("duration", abs(actual_duration - expected_duration) <= 0.16, f"{expected_duration:.3f}s ±0.16", f"{actual_duration:.3f}s")
    check("frame_count", video_frames > 0 and abs(video_frames - target_frames) <= 1, f"{target_frames} frames (±1)", f"{video_frames} frames")
    check("video_stream_duration", abs(video_stream_duration - expected_duration) <= (1.5 / float(canvas["fps"])), f"{expected_duration:.3f}s ±1.5 frames", f"{video_stream_duration:.3f}s")
    check("resolution", W == int(canvas["width"]) and H == int(canvas["height"]), f"{canvas['width']}×{canvas['height']}", f"{W}×{H}")
    check("frame_rate", abs(fps - float(canvas["fps"])) <= 0.05, f"{canvas['fps']}fps", f"{fps:.3f}fps")
    check("video_codec", str(vs.get("codec_name", "")).lower() in ("h264", "hevc", "vp9", "av1"), "H.264/HEVC/VP9/AV1", str(vs.get("codec_name", "?")))
    check("pixel_format", str(vs.get("pix_fmt", "")) in ("yuv420p", "yuvj420p", "yuv420p10le"), "yuv420p family for broad playback", str(vs.get("pix_fmt", "?")))
    no_audio_requested = str(timeline.get("music", {}).get("mode", "original")) == "none" and not str(timeline.get("brief_snapshot", {}).get("voiceover") or "").strip()
    if no_audio_requested:
        check("audio_stream", aus is None, "intentionally no audio (music_mode=none)", "present" if aus else "absent")
    else:
        check("audio_stream", aus is not None, "AAC stereo", f"{aus.get('codec_name')} {aus.get('channels')}ch {aus.get('sample_rate')}Hz" if aus else "missing")
    if aus:
        check("audio_codec", str(aus.get("codec_name", "")).lower() in ("aac", "opus", "mp3"), "AAC/Opus/MP3", str(aus.get("codec_name", "?")))
        li = luma.get("integrated_lufs"); tp = luma.get("true_peak_dbtp")
        check("integrated_loudness", li is not None and -16.0 <= li <= -12.2, "−14 LUFS target; accept −16…−12.2 LUFS for short-form", f"{li} LUFS" if li is not None else "unmeasured")
        check("true_peak", tp is not None and tp <= -0.1, "≤ −1 dBTP target; ≤ −0.1 dBTP maximum", f"{tp} dBTP" if tp is not None else "unmeasured")
    sheet_info = build_contact_sheet(video_path, timeline, qa_dir / "contact_sheet.jpg")
    hero_frames = export_hero_frames(video_path, timeline, qa_dir)
    technical_pass = all(c["passed"] for c in checks if c["severity"] == "fail")
    report = {
        "schema_version": "1.0", "checked_at": now_iso(), "video": str(video_path), "technical_pass": technical_pass,
        "container": {"format": fmt.get("format_name"), "duration_sec": actual_duration, "size_bytes": int(safe_float(fmt.get("size"), 0)), "bit_rate": int(safe_float(fmt.get("bit_rate"), 0)), "video_codec": vs.get("codec_name"), "width": W, "height": H, "fps": round(fps, 3), "video_frames": video_frames, "target_frames": target_frames, "pix_fmt": vs.get("pix_fmt"), "audio_codec": aus.get("codec_name") if aus else None, "audio_sample_rate": int(aus.get("sample_rate", 0)) if aus else None, "audio_channels": aus.get("channels") if aus else None},
        "loudness": luma, "checks": checks, "contact_sheet": sheet_info, "hero_frames": hero_frames, "creative_signals": _creative_signals(timeline), "aesthetic_signals": _measure_aesthetic(video_path, timeline),
        "manual_review_required": True,
        "manual_rubric": {"first_frame_stop": None, "subject_readability": None, "rhythm_and_breathing": None, "color_and_light_consistency": None, "typography_legibility": None, "sound_image_sync": None, "payoff_and_memorability": None, "platform_fit": None},
    }
    write_json(qa_dir / "report.json", report)
    lines = [f"# QA 报告 · {timeline.get('title','Video')}", "", f"**技术检查：{'通过' if technical_pass else '未通过'}**", "", "| 检查 | 结果 | 预期 | 实际 |", "|---|---|---|---|"]
    for c in checks:
        lines.append(f"| {c['name']} | {'✓' if c['passed'] else '✗'} | {c['expected']} | {c['actual']} |")
    sig = report["creative_signals"]
    sync = sig.get("music_sync", {})
    sync_warn_text = ("；相位/强拍警告：" + "；".join(sync.get("warnings", []))) if sync.get("warnings") else ""
    lines += ["", "## 节奏信号", "", f"- 分段镜头密度（镜/秒）：{sig['density_shots_per_second']}", f"- 标题 overlay：{sig['overlay_count']} 个；首镜钩子标题：{'有' if sig['hook_title_present'] else '无'}", f"- 音乐：{sync.get('bpm')} BPM · {sync.get('beat_source')} · 速度置信度 {sync.get('tempo_confidence')} · 相位置信度 {sync.get('phase_confidence')} · 强拍置信度 {sync.get('downbeat_confidence')}；切点平均偏差 {sync.get('mean_cut_error_ms')} ms，最大 {sync.get('max_cut_error_ms')} ms，≤50 ms 的切点 {sync.get('cuts_within_50ms')}/{sync.get('cuts_evaluated')}{sync_warn_text}。", "", "以上是结构化信号，不代替导演看图/听片。请打开 `contact_sheet.jpg` 与 `frames/`，按 8 项人工量表逐项给出证据和修改动作。", ""]
    aesthetics = report.get("aesthetic_signals") or {}
    if aesthetics.get("available"):
        lines += ["## 审美像素信号", "", f"- 明暗：均值 {aesthetics['luma_mean']} / 标准差 {aesthetics['luma_std']}；局部明暗跨度 {aesthetics['focal_contrast']}。", f"- 高光溢出面积 {aesthetics['highlight_clip_fraction']:.2%}；近黑压暗面积 {aesthetics['shadow_crush_fraction']:.2%}；负空间估计 {aesthetics['negative_space_fraction']:.2%}。"]
        if aesthetics.get("color_role_coverage"):
            lines.append("- 色彩角色覆盖：" + " / ".join(f"{k} {v:.1%}" for k, v in aesthetics["color_role_coverage"].items()) + "。")
        if aesthetics.get("warnings"):
            lines += ["", "**审美预警：**"] + [f"- {w}" for w in aesthetics["warnings"]]
        else:
            lines += ["", "审美像素护栏未触发；仍需人审确认构图、叙事与声音。"]
        lines.append("")
    write_text(qa_dir / "report.md", "\n".join(lines))
    return report
