"""Practical render orchestration: normalize assets, draw titles, mix audio, encode."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image, ImageOps

from .audio_synth import SR, synthesize_original
from .common import DirectorError, clamp, decode, run, which
from .motion_generator import ProceduralRenderer, render_procedural_shot
from .subject_locator import interpolate_subject


Progress = Callable[[str, str, float], None]


def _emit(progress: Progress | None, stage: str, message: str, fraction: float) -> None:
    if progress:
        progress(stage, message, clamp(fraction, 0.0, 1.0))


def grade_filter(palette: dict[str, Any]) -> str:
    g = palette.get("grade", {})
    if g.get("mono"):
        mono_contrast = float(g.get("contrast", 1.08))
        if mono_contrast <= 0.05:
            mono_contrast = 1.08
        filters = ["hue=s=0", f"eq=contrast={mono_contrast:.4f}:brightness={float(g.get('brightness', 0.0)):.4f}:gamma={float(g.get('gamma', 1.0)):.4f}"]
    else:
        filters = [f"eq=contrast={float(g.get('contrast', 1.05)):.4f}:brightness={float(g.get('brightness', 0.0)):.4f}:saturation={float(g.get('saturation', 1.0)):.4f}:gamma={float(g.get('gamma', 1.0)):.4f}"]
    balance = g.get("balance") or {}
    if balance:
        parts: list[str] = []
        for region, prefix in (("shadows", "s"), ("mids", "m"), ("highlights", "h")):
            r, gg, b = balance.get(region, [0, 0, 0])
            parts += [f"r{prefix}={clamp(float(r), -1, 1):.4f}", f"g{prefix}={clamp(float(gg), -1, 1):.4f}", f"b{prefix}={clamp(float(b), -1, 1):.4f}"]
        filters.append("colorbalance=" + ":".join(parts))
    vig = float(g.get("vignette", 0.0))
    if vig > 0.01:
        # Stronger recipe vignettes map to a slightly wider-angle darkening.
        angle = clamp(math.pi / 5.2 - vig * 0.30, math.pi / 7.0, math.pi / 4.5)
        filters.append(f"vignette=angle={angle:.4f}:eval=frame")
    grain = int(g.get("grain", 0))
    if grain >= 5:
        filters.append(f"noise=alls={min(10, grain)}:allf=t+u")
    return ",".join(filters)


def _ffmpeg() -> str:
    return which("ffmpeg") or "ffmpeg"


def _normalize_video(src: dict[str, Any], shot: dict[str, Any], canvas: dict[str, Any], palette: dict[str, Any], out: Path, frame_count: int | None = None) -> None:
    W, H, fps, dur = int(canvas["width"]), int(canvas["height"]), int(canvas["fps"]), float(shot["duration"])
    start = max(0.0, float(src.get("in", 0.0)))
    vf = (
        f"fps={fps},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1,"
        f"{grade_filter(palette)},format=yuv420p"
    )
    # Clone a final frame if an analysed in-point runs close to the clip boundary.
    # A long beat-driven shot may outlast a short supplied clip. Loop the
    # normalized input instead of silently ending early and leaving a black
    # gap after concat; every output shot is guaranteed to carry full duration.
    cmd = ["-y", "-hide_banner", "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{start:.4f}", "-i", str(src["path"]), "-t", f"{dur:.4f}", "-an", "-vf", vf, "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    if frame_count is not None:
        cmd[cmd.index("-movflags"):cmd.index("-movflags")] = ["-frames:v", str(max(1, int(frame_count)))]
    run([_ffmpeg(), *cmd], timeout=max(60, dur * 15))


def _motion_params(motion: str, t: float) -> tuple[float, float, float]:
    """Return zoom, normalized horizontal pan and vertical pan for a still."""
    e = t * t * (3 - 2 * t)
    if motion in ("pull_out", "rack_focus_sim"):
        return 1.12 - 0.10 * e, 0.0, 0.0
    if motion == "lateral_track":
        return 1.10, -0.75 + 1.5 * e, 0.04 * math.sin(t * math.pi)
    if motion in ("orbit_sim", "float"):
        return 1.07 + 0.035 * e, 0.30 * math.cos(t * math.pi), 0.22 * math.sin(t * math.pi * (1.0 if motion == "float" else 0.8))
    if motion == "handheld_drift":
        return 1.075 + 0.012 * math.sin(t * math.pi * 2), 0.21 * math.sin(t * 4.1 + 0.6), 0.14 * math.sin(t * 3.3)
    if motion in ("whip_settle", "speed_ramp", "shake_snap"):
        settle = (1 - e) ** 2
        return 1.04 + 0.055 * e + 0.045 * settle, (0.55 * settle if motion != "shake_snap" else 0.12 * math.sin(t * 17) * settle), 0.0
    if motion in ("mask_slide", "scale_snap"):
        return 1.02 + 0.09 * e, 0.0, 0.0
    if motion == "macro_drift":
        return 1.105 + 0.035 * e, -0.18 + 0.36 * e, 0.11 * math.sin(t * math.pi)
    if motion == "ink_reveal":
        return 1.02 + 0.055 * e, 0.10 * e, -0.08 * e
    return 1.035 + 0.075 * e, 0.0, 0.0  # slow_push / push_in


def _render_still(src: dict[str, Any], shot: dict[str, Any], canvas: dict[str, Any], palette: dict[str, Any], typography: dict[str, Any], style: dict[str, Any], out: Path, frame_count: int | None = None) -> None:
    W, H, fps = int(canvas["width"]), int(canvas["height"]), int(canvas["fps"])
    frames = max(1, int(frame_count)) if frame_count is not None else max(1, int(round(float(shot["duration"]) * fps)))
    try:
        with Image.open(src["path"]) as im:
            rgb = np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
    except Exception as exc:
        raise DirectorError(f"无法读取图片 {src['path']}：{exc}") from exc
    h, w = rgb.shape[:2]
    scale = max(W / w, H / h) * 1.18
    nw, nh = max(W, int(math.ceil(w * scale))), max(H, int(math.ceil(h * scale)))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    overscan = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LANCZOS4)
    focus = src.get("focus") if isinstance(src.get("focus"), dict) else {}
    focus_x = clamp(float(focus.get("cx", 0.5)), 0.0, 1.0) * nw
    focus_y = clamp(float(focus.get("cy", 0.5)), 0.0, 1.0) * nh
    vf = grade_filter(palette) + ",format=yuv420p"
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-frames:v", str(frames), str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for i in range(frames):
            t = i / max(1, frames - 1)
            zoom, panx, pany = _motion_params(str(shot.get("motion", "slow_push")), t)
            crop_w, crop_h = nw / zoom, nh / zoom
            # Ken Burns travel is applied around the semantic subject anchor,
            # then clamped inside the source: reframing follows the hero rather
            # than assuming the centre of every photo is meaningful.
            cx = focus_x + panx * max(0.0, (nw - crop_w) / 2) * 0.68
            cy = focus_y + pany * max(0.0, (nh - crop_h) / 2) * 0.68
            cx = clamp(cx, crop_w / 2, nw - crop_w / 2); cy = clamp(cy, crop_h / 2, nh - crop_h / 2)
            sub = cv2.getRectSubPix(overscan, (int(round(crop_w)), int(round(crop_h))), (cx, cy))
            frame = cv2.resize(sub, (W, H), interpolation=cv2.INTER_LINEAR)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        if proc.wait() != 0:
            raise DirectorError(f"图片镜头 {shot['id']} 编码失败：{stderr[-500:]}")
    except Exception:
        proc.kill()
        raise


def _render_video_subject(src: dict[str, Any], shot: dict[str, Any], canvas: dict[str, Any], palette: dict[str, Any], out: Path, frame_count: int | None = None) -> None:
    """Decode/crop/encode a real video clip while following its subject trajectory.

    The crop is computed in the source frame's coordinate space, so the same
    trajectory can be recomposed to 9:16, 16:9, square or cinematic output.
    """
    W, H, fps = int(canvas["width"]), int(canvas["height"]), int(canvas["fps"])
    frames = max(1, int(frame_count)) if frame_count is not None else max(1, int(round(float(shot["duration"]) * fps)))
    start = max(0.0, float(src.get("in", 0.0))); track = src.get("subject_track") or []
    cap = cv2.VideoCapture(str(src["path"])); ok, first = cap.read()
    if not ok or first is None: raise DirectorError(f"主体重构无法解码视频：{src['path']}")
    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000.0); ok, first = cap.read()
    if not ok or first is None:
        cap.set(cv2.CAP_PROP_POS_MSEC, 0.0); ok, first = cap.read()
    if not ok or first is None: cap.release(); raise DirectorError(f"主体重构无法定位入点：{src['path']}")
    sh, sw = first.shape[:2]; cover_scale = max(W / sw, H / sh); last_frame = first
    track_times = [float(p.get("t", 0.0)) for p in track if isinstance(p, dict)]; t0, t1 = (min(track_times), max(track_times)) if track_times else (0.0, float(shot["duration"]))
    vf = grade_filter(palette) + ",format=yuv420p"
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-frames:v", str(frames), str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE); assert proc.stdin is not None
    smooth_x = smooth_y = None
    try:
        for i in range(frames):
            if i == 0: frame = first
            else:
                ok, frame = cap.read()
                if not ok or frame is None:
                    cap.set(cv2.CAP_PROP_POS_MSEC, 0.0); ok, frame = cap.read()
                    if not ok or frame is None: frame = last_frame
                last_frame = frame
            if frame.shape[1] != sw or frame.shape[0] != sh:
                frame = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA)
            t = i / max(1, frames - 1); zoom, panx, pany = _motion_params(str(shot.get("motion", "slow_push")), t)
            source_t = start + i / float(fps)
            if track:
                lookup_t = source_t
                if t1 > t0 and lookup_t > t1: lookup_t = t0 + ((lookup_t - t0) % (t1 - t0 + 1.0 / fps))
                subject = interpolate_subject(track, lookup_t); confidence = float(subject.get("confidence", 0.0)); trust = clamp((confidence - 0.12) / 0.42, 0.0, 1.0)
                target_x = sw * (0.5 * (1.0 - trust) + float(subject.get("cx", 0.5)) * trust); target_y = sh * (0.5 * (1.0 - trust) + float(subject.get("cy", 0.5)) * trust)
            else:
                target_x, target_y = sw * 0.5, sh * 0.5
            # A short low-pass removes annotation/vision jitter without lagging
            # behind a fast vehicle or gesture.
            smooth_x = target_x if smooth_x is None else smooth_x * 0.72 + target_x * 0.28; smooth_y = target_y if smooth_y is None else smooth_y * 0.72 + target_y * 0.28
            crop_w = max(8.0, W / (cover_scale * max(1.001, zoom))); crop_h = max(8.0, H / (cover_scale * max(1.001, zoom)))
            cx = smooth_x + panx * sw * 0.035; cy = smooth_y + pany * sh * 0.028
            cx = clamp(cx, crop_w / 2, sw - crop_w / 2); cy = clamp(cy, crop_h / 2, sh - crop_h / 2)
            sub = cv2.getRectSubPix(frame, (max(1, int(round(crop_w))), max(1, int(round(crop_h)))), (cx, cy))
            proc.stdin.write(cv2.resize(sub, (W, H), interpolation=cv2.INTER_LINEAR).tobytes())
        cap.release(); proc.stdin.close(); stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        if proc.wait() != 0: raise DirectorError(f"主体重构镜头 {shot['id']} 编码失败：{stderr[-500:]}")
    except Exception:
        cap.release(); proc.kill(); raise


def _compose_external_overlays(inp: Path, out: Path, shot: dict[str, Any], canvas: dict[str, Any], palette: dict[str, Any], typography: dict[str, Any], style: dict[str, Any]) -> None:
    renderer = ProceduralRenderer(shot, canvas, palette, typography, style)
    cap = cv2.VideoCapture(str(inp))
    if not cap.isOpened():
        raise DirectorError(f"无法打开待加字镜头：{inp}")
    W, H, fps = int(canvas["width"]), int(canvas["height"]), int(canvas["fps"])
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            for ov in shot.get("overlays", []):
                frame = renderer._draw_overlay(frame, ov, i / fps)
            proc.stdin.write(frame.tobytes()); i += 1
        cap.release(); proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        if proc.wait() != 0:
            raise DirectorError(f"外拍镜头 {shot['id']} 加字失败：{stderr[-500:]}")
    except Exception:
        cap.release(); proc.kill(); raise


def _apply_external_fx(inp: Path, out: Path, shot: dict[str, Any], canvas: dict[str, Any], palette: dict[str, Any], typography: dict[str, Any], style: dict[str, Any]) -> None:
    """Apply the same beat-edge transitions to real footage that procedural shots receive."""
    renderer = ProceduralRenderer(shot, canvas, palette, typography, style)
    cap = cv2.VideoCapture(str(inp))
    if not cap.isOpened():
        raise DirectorError(f"无法打开待做转场镜头：{inp}")
    W, H, fps = int(canvas["width"]), int(canvas["height"]), int(canvas["fps"])
    cmd = [_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE); assert proc.stdin is not None
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok: break
            frame = renderer._transition_frame(frame, i, i / max(1, renderer.frames - 1))
            proc.stdin.write(frame.tobytes()); i += 1
        cap.release(); proc.stdin.close(); stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        if proc.wait() != 0: raise DirectorError(f"镜头 {shot['id']} 转场处理失败：{stderr[-500:]}")
    except Exception:
        cap.release(); proc.kill(); raise


def render_visual_shots(timeline: dict[str, Any], work_dir: str | Path, progress: Progress | None = None) -> list[Path]:
    work = Path(work_dir)
    shots_dir = work / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    canvas, palette, typography, style = timeline["canvas"], timeline["palette"], timeline.get("typography", {}), timeline.get("style", {})
    results: list[Path] = []
    shots = timeline["shots"]
    fps = int(canvas["fps"])
    incoming_transition = ""
    music_grid = timeline.get("music", {}) or {}
    tracked_beats = music_grid.get("beats") if music_grid.get("beat_source") == "tracked" else []
    downbeats = music_grid.get("downbeats") or []
    beat_energies = music_grid.get("energy_curve") or []
    for idx, shot in enumerate(shots):
        base = idx / max(1, len(shots))
        src = shot["source"]
        final = shots_dir / f"{shot['id']}.mp4"
        # Allocate frames from cumulative boundaries instead of rounding every
        # shot independently. This reproduces the exact total frame count
        # (e.g. 450 frames for 15s @ 30fps) with no short tail.
        frame_count = int(round(float(shot["end"]) * fps)) - int(round(float(shot["start"]) * fps))
        render_shot = dict(shot); render_shot["_incoming_transition"] = incoming_transition
        if tracked_beats:
            render_shot["_beat_times"] = tracked_beats
            render_shot["_downbeats"] = downbeats
            render_shot["_beat_energies"] = beat_energies
            render_shot["_downbeat_confidence"] = music_grid.get("downbeat_confidence")
        _emit(progress, "picture", f"{shot['id']} · {shot.get('role', 'shot')} · {src.get('type')}", base)
        if src.get("type") == "procedural":
            def sub_progress(sid: str, done: int, total: int) -> None:
                _emit(progress, "picture", f"{sid} drawing {done}/{total} frames", base + (idx + done / max(1, total)) / len(shots) * 0.01)
            render_procedural_shot(render_shot, canvas, palette, typography, style, final, progress=sub_progress, frame_count=frame_count)
        elif src.get("type") == "image":
            tmp = shots_dir / f"{shot['id']}_base.mp4"
            _render_still(src, render_shot, canvas, palette, typography, style, tmp, frame_count=frame_count)
            if shot.get("overlays"):
                _compose_external_overlays(tmp, final, shot, canvas, palette, typography, style)
            else:
                os.replace(tmp, final)
            fade_like = {"dissolve", "dip_color", "light_leak", "ink_bleed"}
            if incoming_transition in fade_like or shot.get("transition_out", {}).get("type", "hard") not in ("hard", "match_shape"):
                fx = shots_dir / f"{shot['id']}_fx.mp4"; _apply_external_fx(final, fx, render_shot, canvas, palette, typography, style); os.replace(fx, final)
        elif src.get("type") in ("video", "ai_video", "blender"):
            tmp = shots_dir / f"{shot['id']}_base.mp4"
            if src.get("subject_track") and float(src.get("subject_confidence", 0.0)) >= 0.12:
                _render_video_subject(src, render_shot, canvas, palette, tmp, frame_count=frame_count)
            else:
                _normalize_video(src, render_shot, canvas, palette, tmp, frame_count=frame_count)
            if shot.get("overlays"):
                _compose_external_overlays(tmp, final, shot, canvas, palette, typography, style)
            else:
                os.replace(tmp, final)
            fade_like = {"dissolve", "dip_color", "light_leak", "ink_bleed"}
            if incoming_transition in fade_like or shot.get("transition_out", {}).get("type", "hard") not in ("hard", "match_shape"):
                fx = shots_dir / f"{shot['id']}_fx.mp4"; _apply_external_fx(final, fx, render_shot, canvas, palette, typography, style); os.replace(fx, final)
        else:
            raise DirectorError(f"{shot['id']} 的 source.type「{src.get('type')}」不能直接渲染。请先由匹配的适配器产出视频，再填入 path。")
        results.append(final)
        incoming_transition = str(shot.get("transition_out", {}).get("type", "hard"))
        _emit(progress, "picture", f"{shot['id']} ready", (idx + 1) / len(shots))
    return results


def _silent_wav(path: Path, duration: float) -> None:
    n = int(round(duration * SR))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2); wav.setsampwidth(2); wav.setframerate(SR); wav.writeframes(np.zeros((n, 2), dtype="<i2").tobytes())


def _loudnorm_master(input_wav: Path, output_wav: Path, duration: float, target_i: float = -14.0, target_tp: float = -1.0) -> dict[str, Any]:
    ff = _ffmpeg()
    first = run([ff, "-hide_banner", "-nostats", "-i", str(input_wav), "-t", f"{duration:.4f}", "-af", f"loudnorm=I={target_i}:TP={target_tp}:LRA=7:print_format=json", "-f", "null", "-"], check=False, timeout=max(60, duration * 4))
    text = first.stderr.decode("utf-8", "replace")
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", text, re.S)
    measured: dict[str, Any] = {}
    if matches:
        try:
            measured = json.loads(matches[-1])
        except Exception:
            measured = {}
    if measured and all(k in measured for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")):
        af = (f"loudnorm=I={target_i}:TP={target_tp}:LRA=7:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:offset={measured['target_offset']}:linear=true:print_format=json")
    else:
        af = f"loudnorm=I={target_i}:TP={target_tp}:LRA=7"
    fade_start = max(0.0, duration - min(0.45, duration * 0.08))
    af += f",afade=t=out:st={fade_start:.4f}:d={max(0.05, duration - fade_start):.4f}"
    run([ff, "-y", "-hide_banner", "-loglevel", "error", "-i", str(input_wav), "-t", f"{duration:.4f}", "-af", af, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(output_wav)], timeout=max(60, duration * 4))
    return measured


def prepare_audio(timeline: dict[str, Any], work_dir: str | Path, progress: Progress | None = None) -> tuple[Path | None, dict[str, Any]]:
    work = Path(work_dir); work.mkdir(parents=True, exist_ok=True)
    duration = float(timeline["duration"])
    music_cfg = timeline.get("music", {})
    mode = music_cfg.get("mode", "original")
    raw_wav = work / "raw_mix.wav"
    info: dict[str, Any] = {"mode": mode}
    voiceover = str(timeline.get("brief_snapshot", {}).get("voiceover") or "").strip()
    if mode == "none":
        if not voiceover:
            info.update({"music_source": "none", "audio_track": "intentionally omitted"})
            _emit(progress, "sound", "未请求音乐或旁白，输出无音轨母版", 1.0)
            return None, info
        _silent_wav(raw_wav, duration); info["music_source"] = "none"
    elif mode == "provided":
        if not music_cfg.get("path"):
            raise DirectorError("music_mode=provided 但没有提供音乐文件路径。")
        p = Path(music_cfg["path"]).expanduser()
        if not p.exists():
            raise DirectorError(f"找不到音乐文件：{p}")
        _emit(progress, "sound", "解码用户提供的音乐", 0.0)
        run([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-stream_loop", "-1", "-i", str(p), "-t", f"{duration:.4f}", "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(raw_wav)], timeout=max(60, duration * 4))
        info["music_source"] = str(p)
    else:
        _emit(progress, "sound", "合成原创节拍、贝斯、铺底与转场声效", 0.0)
        synthesize_original(timeline, raw_wav); info["music_source"] = "original synthesis (no third-party recordings)"

    if voiceover:
        vp = Path(voiceover).expanduser()
        if not vp.exists():
            raise DirectorError(f"找不到配音文件：{vp}")
        mixed = work / "music_plus_voice.wav"
        # Side-chain duck the bed around speech while preserving intelligibility.
        fc = "[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=1.0[voice];[0:a]volume=0.42[bed];[bed][voice]sidechaincompress=threshold=0.035:ratio=7:attack=12:release=280:makeup=1.0[ducked];[ducked][voice]amix=inputs=2:duration=longest:normalize=0[mix]"
        run([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw_wav), "-i", str(vp), "-filter_complex", fc, "-map", "[mix]", "-t", f"{duration:.4f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(mixed)], timeout=max(60, duration * 8))
        raw_wav = mixed; info["voiceover"] = str(vp)
    _emit(progress, "sound", "响度标准化 · EBU R128", 0.6)
    mastered = work / "mastered.wav"
    info["measured_before_master"] = _loudnorm_master(raw_wav, mastered, duration, -14.0, -1.3)
    _emit(progress, "sound", "声音母带完成", 1.0)
    return mastered, info


def render_final(timeline: dict[str, Any], project_dir: str | Path, output: str | os.PathLike[str] | None = None, progress: Progress | None = None) -> tuple[Path, dict[str, Any]]:
    project = Path(project_dir).expanduser().resolve(); work = project / "work"; renders = project / "renders"; renders.mkdir(exist_ok=True)
    final_out = Path(output).expanduser() if output else renders / "final.mp4"
    final_out.parent.mkdir(parents=True, exist_ok=True)
    shots = render_visual_shots(timeline, work, progress)
    _emit(progress, "assemble", "拼接同规格镜头", 0.0)
    concat_txt = work / "concat.txt"
    with concat_txt.open("w", encoding="utf-8") as fh:
        for p in shots:
            escaped = str(p.resolve()).replace("'", "'\\''")
            fh.write(f"file '{escaped}'\n")
    video_only = work / "picture_lock.mp4"
    run([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-an", "-c:v", "copy", "-movflags", "+faststart", str(video_only)], timeout=180)
    _emit(progress, "assemble", "视频轨已锁定", 0.45)
    audio_path, audio_info = prepare_audio(timeline, work, progress)
    _emit(progress, "encode", "封装 H.264 / AAC 成片", 0.64)
    if audio_path:
        run([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_only), "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", f"{float(timeline['duration']):.4f}", "-movflags", "+faststart", "-metadata", f"title={timeline.get('title','Video')}", "-metadata", "comment=Created with KineLoom; procedural score is original synthesis.", str(final_out)], timeout=max(120, float(timeline["duration"]) * 12))
    else:
        os.replace(video_only, final_out)
    _emit(progress, "encode", "成片封装完成", 1.0)
    manifest = {"video": str(final_out.resolve()), "picture_lock": str(video_only.resolve()), "audio": audio_info, "shots": len(shots), "duration": timeline["duration"]}
    return final_out, manifest
