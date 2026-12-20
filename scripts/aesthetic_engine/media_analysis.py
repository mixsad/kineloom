"""Fast, explainable screening of user footage for automatic shot selection."""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .common import DirectorError, ffprobe_json, now_iso, safe_float, which, write_json
from .subject_locator import interpolate_subject, overlay_debug, subject_for_image, track_video_subject


VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".mxf"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".heic"}


def discover_assets(project_dir: str | Path, brief: dict[str, Any]) -> list[Path]:
    project = Path(project_dir).expanduser().resolve()
    candidates: list[Path] = []
    for item in brief.get("assets", []):
        p = Path(item).expanduser()
        if not p.is_absolute():
            p = (project / p).resolve()
        candidates.append(p)
    asset_dir = project / "assets"
    if asset_dir.exists():
        for root, dirs, files in os.walk(asset_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            candidates.extend(Path(root) / f for f in files)
    found: list[Path] = []
    seen: set[Path] = set()
    for p in candidates:
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in VIDEO_EXT | IMAGE_EXT:
                    rp = child.resolve()
                    if rp not in seen:
                        found.append(rp); seen.add(rp)
        elif p.is_file() and p.suffix.lower() in VIDEO_EXT | IMAGE_EXT:
            rp = p.resolve()
            if rp not in seen:
                found.append(rp); seen.add(rp)
    return sorted(found, key=lambda p: str(p).casefold())


def _photo_metrics(rgb: np.ndarray) -> dict[str, float]:
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR) if rgb.ndim == 3 else rgb
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    small = cv2.resize(bgr, (320, max(1, int(320 * bgr.shape[0] / bgr.shape[1]))), interpolation=cv2.INTER_AREA)
    gsmall = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    sharpness = float(cv2.Laplacian(gsmall, cv2.CV_32F).var())
    brightness = float(gsmall.mean() / 255.0)
    saturation = float(hsv[..., 1].mean() / 255.0)
    contrast = float(gsmall.std() / 64.0)
    warmth = float((small[..., 2].mean() - small[..., 0].mean()) / 255.0)
    # Exposure and sharpness have diminishing returns; reward contrast and colour gently.
    exposure_score = math.exp(-((brightness - 0.48) / 0.30) ** 2)
    sharp_score = min(1.0, math.log1p(sharpness) / 6.5)
    score = 0.46 * sharp_score + 0.30 * exposure_score + 0.14 * min(1.0, contrast) + 0.10 * min(1.0, saturation * 1.4)
    return {"brightness": round(brightness, 4), "saturation": round(saturation, 4), "contrast": round(contrast, 4), "sharpness": round(sharpness, 2), "warmth": round(warmth, 4), "quality_score": round(score, 4)}


def _auto_semantics(metrics: dict[str, Any], subject: dict[str, Any], motion: float = 0.0, face_like: bool = False) -> dict[str, Any]:
    """Return low-level, honest hints. Object/action names come from visual review."""
    brightness = float(metrics.get("brightness", 0.5)); warmth = float(metrics.get("warmth", 0.0)); sat = float(metrics.get("saturation", 0.2)); sharp = float(metrics.get("sharpness", 0.0)); area = max(0.0, float(subject.get("w", 0.5)) * float(subject.get("h", 0.5)))
    lighting = "low_key_night" if brightness < 0.30 else ("high_key" if brightness > 0.68 else "mid_key")
    temperature = "warm" if warmth > 0.035 else ("cool" if warmth < -0.035 else "neutral")
    energy = "dynamic" if motion > 0.0095 else ("gentle_motion" if motion > 0.0025 else "still")
    framing = "tight" if area > 0.26 else ("medium" if area > 0.075 else "wide_or_small_subject")
    quality = float(metrics.get("quality_score", 0.5)); hero = round(min(1.0, quality * 0.72 + (0.12 if sharp > 120 else 0.0) + (0.10 if area > 0.08 else 0.0) + (0.06 if energy == "dynamic" else 0.0)), 4)
    role_tags = [temperature, energy, lighting]
    if framing == "tight": role_tags.append("detail")
    if energy == "dynamic": role_tags.append("action")
    if hero > 0.72: role_tags.append("hero_candidate")
    return {"subjects": [], "scene": [], "action": "", "mood": [temperature, energy], "lighting": lighting, "color_temperature": temperature, "energy": energy, "framing": framing, "shot_size": "", "hero_score": hero, "role_tags": sorted(set(role_tags)), "semantic_source": "automatic_low_level_proposal", "needs_visual_review": True}


def analyze_image(path: Path) -> dict[str, Any]:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise DirectorError(f"无法读取图片：{path}")
    h, w = image.shape[:2]
    m = _photo_metrics(image)
    orientation = "landscape" if w / max(h, 1) > 1.15 else ("portrait" if h / max(w, 1) > 1.15 else "square")
    proposal = subject_for_image(image); primary = proposal["primary"]
    track = [{"t": 0.0, **primary}]
    semantics = _auto_semantics(m, primary, motion=0.0)
    return {"type": "image", "path": str(path), "width": w, "height": h, "orientation": orientation, "duration": 0.0, **m, "best_start": 0.0, "samples": [], "subject_track": track, "focus": primary, "subject_confidence": primary.get("confidence", 0.0), "subject_proposals": proposal.get("alternatives", []), "auto_semantics": semantics}


def analyze_video(path: Path) -> dict[str, Any]:
    info = ffprobe_json(path)
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v:
        raise DirectorError(f"文件没有视频流：{path}")
    duration = safe_float(info.get("format", {}).get("duration"), safe_float(v.get("duration"), 0.0))
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    fps_text = str(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1")
    try:
        num, den = fps_text.split("/")
        fps = float(num) / float(den or 1)
    except Exception:
        fps = safe_float(fps_text)
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise DirectorError(f"OpenCV 无法打开视频：{path}")
    sample_times = [duration * (i + 0.5) / 9 for i in range(9)] if duration > 0 else []
    frames: list[tuple[float, np.ndarray]] = []
    for t in sample_times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if ok and frame is not None and frame.size:
            frames.append((t, frame))
    cap.release()
    if not frames:
        raise DirectorError(f"视频无法解码任何画面：{path}")
    metrics = [_photo_metrics(f) for _, f in frames]
    prev_gray: np.ndarray | None = None
    motions: list[float] = []
    for _, frame in frames:
        gray = cv2.cvtColor(cv2.resize(frame, (192, 108), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        if prev_gray is not None:
            motions.append(float(np.mean(np.abs(gray - prev_gray)) / 255.0))
        prev_gray = gray
    # Match motion across roughly equal time spacing even when a seek returned an adjacent frame.
    samples: list[dict[str, float]] = []
    for i, ((t, _), m) in enumerate(zip(frames, metrics)):
        motion = motions[min(i, len(motions) - 1)] if motions else 0.0
        moderate_motion = math.exp(-((motion - 0.085) / 0.09) ** 2)
        score = 0.65 * m["quality_score"] + 0.35 * moderate_motion
        samples.append({"t": round(t, 3), "quality": round(score, 4), "motion": round(motion, 4)})
    best = max(samples, key=lambda s: s["quality"]) if samples else {"t": duration / 2}
    summary_keys = ("brightness", "saturation", "contrast", "sharpness", "warmth", "quality_score")
    summary = {k: round(float(np.mean([m[k] for m in metrics])), 4) for k in summary_keys}
    orientation = "landscape" if w / max(h, 1) > 1.15 else ("portrait" if h / max(w, 1) > 1.15 else "square")
    tracked = track_video_subject(path)
    subject_track = tracked.get("smoothed_track") or tracked.get("track") or []
    primary = interpolate_subject(subject_track, float(best["t"])) if subject_track else {"cx": 0.5, "cy": 0.5, "w": 0.5, "h": 0.6, "confidence": 0.15, "source": "center_fallback"}
    motion_mean = float(np.mean(motions)) if motions else 0.0
    semantics = _auto_semantics(summary, primary, motion=motion_mean)
    confidence = float(np.mean([float(p.get("confidence", 0.0)) for p in subject_track])) if subject_track else 0.0
    return {"type": "video", "path": str(path), "width": w, "height": h, "fps": round(fps, 3), "orientation": orientation, "duration": round(duration, 3), "has_audio": any(s.get("codec_type") == "audio" for s in streams), **summary, "motion_mean": round(motion_mean, 5), "best_start": round(max(0.0, best["t"] - 0.35), 3), "samples": samples, "subject_track": subject_track, "focus": primary, "subject_confidence": round(confidence, 4), "subject_tracking": {"fallback": bool(tracked.get("fallback", False)), "warnings": tracked.get("warnings", [])}, "auto_semantics": semantics}


def _clamp_box(raw: dict[str, Any], t: float = 0.0, source: str = "semantic_annotation") -> dict[str, Any]:
    def val(key: str, default: float) -> float:
        try: return max(0.0, min(1.0, float(raw.get(key, default))))
        except (TypeError, ValueError): return default
    w, h = val("w", 0.4), val("h", 0.5); cx, cy = val("cx", raw.get("x", 0.3) + w / 2 if "x" in raw else 0.5), val("cy", raw.get("y", 0.25) + h / 2 if "y" in raw else 0.5)
    w = min(w, 2 * min(cx, 1 - cx)); h = min(h, 2 * min(cy, 1 - cy))
    return {"t": round(float(t), 4), "cx": round(cx, 5), "cy": round(cy, 5), "w": round(max(0.001, w), 5), "h": round(max(0.001, h), 5), "confidence": round(val("confidence", 0.98), 4), "source": str(raw.get("source") or source)}


def _annotation_for(project: Path, asset: dict[str, Any], annotations: dict[str, Any]) -> dict[str, Any] | None:
    entries = annotations.get("assets", annotations) if isinstance(annotations, dict) else {}
    path = Path(asset["path"])
    keys = [path.name, path.stem]
    try: keys.append(str(path.resolve().relative_to(project)))
    except ValueError: keys.append(str(path))
    if isinstance(entries, list):
        for item in entries:
            if isinstance(item, dict) and (item.get("filename") in keys or item.get("path") in keys): return item
        return None
    if isinstance(entries, dict):
        for key in keys:
            if key in entries and isinstance(entries[key], dict): return entries[key]
    return None


def analyze_assets(project_dir: str | Path, brief: dict[str, Any], *, save: bool = True) -> dict[str, Any]:
    project = Path(project_dir).expanduser().resolve()
    assets: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    ann_path = project / "semantic_annotations.json"
    annotations: dict[str, Any] = {}
    if ann_path.exists():
        import json
        try: annotations = json.loads(ann_path.read_text(encoding="utf-8"))
        except Exception as exc: errors.append({"path": str(ann_path), "error": f"annotation_parse: {exc}"})
    for path in discover_assets(project, brief):
        try:
            data = analyze_image(path) if path.suffix.lower() in IMAGE_EXT else analyze_video(path)
            data["filename"] = path.name
            file_tags = [token for token in Path(path).stem.replace("-", "_").split("_") if token][:12]
            auto = data.get("auto_semantics") or {}
            annotation = _annotation_for(project, data, annotations)
            semantic = dict(auto); semantic["role_tags"] = [str(x).lower() for x in auto.get("role_tags", [])]
            if annotation:
                for key, value in annotation.items():
                    if key not in ("filename", "path", "track", "focus", "keyframes"): semantic[key] = value
                if isinstance(semantic.get("role_tags"), str): semantic["role_tags"] = [x.strip().lower() for x in semantic["role_tags"].split(",") if x.strip()]
                semantic["role_tags"] = [str(x).lower() for x in semantic.get("role_tags", [])]
                semantic["semantic_source"] = str(annotation.get("semantic_source") or "visual_review_annotation"); semantic["needs_visual_review"] = False
                focus_override = annotation.get("focus")
                track_override = annotation.get("track") or annotation.get("keyframes")
                if isinstance(track_override, list) and track_override:
                    data["subject_track"] = [_clamp_box(item, float(item.get("t", 0.0))) for item in track_override if isinstance(item, dict)]
                    data["focus"] = data["subject_track"][len(data["subject_track"]) // 2]
                    data["subject_confidence"] = 0.98
                elif isinstance(focus_override, dict):
                    nt = float(data.get("duration") or 0.0)
                    if nt > 0:
                        base = _clamp_box(focus_override, 0.0); end = _clamp_box(focus_override, nt)
                        data["subject_track"] = [base, end]
                    else: data["subject_track"] = [_clamp_box(focus_override, 0.0)]
                    data["focus"] = data["subject_track"][0]; data["subject_confidence"] = 0.98
            data["semantic"] = semantic
            data["tags"] = list(dict.fromkeys(file_tags + [str(x) for x in semantic.get("role_tags", [])]))[:20]
            assets.append(data)
        except Exception as exc:
            errors.append({"path": str(path), "error": str(exc)})
    manifest = {"schema_version": "1.0", "analyzed_at": now_iso(), "assets": assets, "errors": errors, "annotations_loaded": bool(annotations)}
    if save: write_json(project / "assets_manifest.json", manifest)
    return manifest


def write_semantic_review(project_dir: str | Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """Create visual review sheets + an annotation template for real object/action meaning."""
    project = Path(project_dir).expanduser().resolve(); review_dir = project / "semantic_review"; review_dir.mkdir(exist_ok=True)
    template: dict[str, Any] = {"schema_version": "1.0", "instructions": "查看每张审核图，为每个素材填写 subjects(建议带 label/role)、scene、action、mood、shot_size、hero_score(0..1)、role_tags(hook/establish/detail/escalate/climax/payoff/cta)；如自动主体框不准，用归一化 focus{cx,cy,w,h} 或 keyframes[{t,cx,cy,w,h}] 修正，然后另存为 semantic_annotations.json。", "assets": {}}
    files: list[str] = []
    for idx, asset in enumerate(manifest.get("assets", []), 1):
        path = Path(asset["path"]); track = asset.get("subject_track") or [asset.get("focus") or {"t": 0.0, "cx": 0.5, "cy": 0.5, "w": 0.5, "h": 0.6, "confidence": 0.15}]
        panels: list[tuple[np.ndarray, str]] = []
        if asset["type"] == "image":
            img = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if img is not None:
                box = interpolate_subject(track, 0.0); panels.append((overlay_debug(img, box), f"still · box {box['confidence']:.2f} {box['source']}"))
        else:
            cap = cv2.VideoCapture(str(path)); dur = float(asset.get("duration", 0.0)); offset = float(asset.get("in", 0.0) or 0.0)
            for frac in (0.12, 0.5, 0.88):
                t = offset + dur * frac; cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, frame = cap.read()
                if ok and frame is not None:
                    box = interpolate_subject(track, t); panels.append((overlay_debug(frame, box), f"t={t:.2f}s · box {box['confidence']:.2f} {box['source']}"))
            cap.release()
        if not panels:
            continue
        tile_w, tile_h, title_h = 420, 360, 58
        sheet = np.full((tile_h + title_h, tile_w * len(panels), 3), (12, 13, 18), dtype=np.uint8)
        for j, (panel, sub) in enumerate(panels):
            ph, pw = panel.shape[:2]; scale = min((tile_w - 16) / pw, (tile_h - 12) / ph); nw, nh = max(1, int(pw * scale)), max(1, int(ph * scale)); thumb = cv2.resize(panel, (nw, nh), interpolation=cv2.INTER_AREA); ox = j * tile_w + (tile_w - nw) // 2; oy = title_h + (tile_h - nh) // 2; sheet[oy:oy + nh, ox:ox + nw] = thumb
            cv2.putText(sheet, f"{idx:02d}  {path.name[:30]}", (j * tile_w + 14, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (238, 238, 230), 1, cv2.LINE_AA)
            cv2.putText(sheet, sub, (j * tile_w + 14, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 155, 90), 1, cv2.LINE_AA)
            cv2.line(sheet, (j * tile_w, title_h), (j * tile_w, title_h + tile_h), (50, 52, 62), 1)
        name = f"asset_{idx:02d}_{path.stem[:28]}.jpg"; cv2.imwrite(str(review_dir / name), sheet, [cv2.IMWRITE_JPEG_QUALITY, 92]); files.append(str(review_dir / name))
        template["assets"][path.name] = {"path": str(path), "type": asset["type"], "duration": asset.get("duration"), "auto_semantics": asset.get("semantic", asset.get("auto_semantics")), "auto_subject_confidence": asset.get("subject_confidence"), "fill": {"subjects": [], "scene": [], "action": "", "mood": [], "shot_size": "", "hero_score": None, "role_tags": []}, "optional_focus_override": {"cx": asset.get("focus", {}).get("cx", 0.5), "cy": asset.get("focus", {}).get("cy", 0.5), "w": asset.get("focus", {}).get("w", 0.4), "h": asset.get("focus", {}).get("h", 0.5)}}
    write_json(review_dir / "semantic_annotations.template.json", template)
    return {"directory": str(review_dir), "sheets": files, "template": str(review_dir / "semantic_annotations.template.json")}
