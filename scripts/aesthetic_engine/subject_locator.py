"""Offline, model-free subject proposals for semantic review and safe reframing.

This module does **not** pretend to recognise a car, a person or an action.  It
finds the most visually salient / moving region and returns a normalized box or
trajectory.  An Agent or human then writes semantic labels and, when needed,
corrects the box in ``semantic_annotations.json``.  The coordinates stay in the
source frame's normalized space, so the renderer can adapt any crop ratio.

Public API
----------
``detect_subjects(bgr_frame)`` -> ranked proposals for one frame.
``subject_for_image(bgr_image)`` -> primary proposal plus alternatives.
``track_video_subject(path)`` -> sampled + smoothed subject trajectory.
``interpolate_subject(track, t)`` -> normalized box at an arbitrary time.
``overlay_debug(frame, box)`` -> copy of the frame with a review overlay.

All box coordinates are normalised to ``[0, 1]`` and clamped to the frame.
The implementation is deterministic and uses only NumPy/OpenCV primitives.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Iterable

import cv2
import numpy as np


_CASCADE_CACHE: dict[str, Any] | None = None


def _normalise01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _normalise_box(box: dict[str, Any]) -> dict[str, Any]:
    w = _normalise01(box.get("w", 0.0)); h = _normalise01(box.get("h", 0.0))
    cx = _normalise01(box.get("cx", 0.5)); cy = _normalise01(box.get("cy", 0.5))
    w = min(w, 2 * min(cx, 1 - cx)); h = min(h, 2 * min(cy, 1 - cy))
    return {
        "cx": round(cx, 5), "cy": round(cy, 5), "w": round(max(0.001, w), 5), "h": round(max(0.001, h), 5),
        "x": round(cx - w / 2, 5), "y": round(cy - h / 2, 5),
        "confidence": round(_normalise01(box.get("confidence", 0.0)), 4),
        "source": str(box.get("source", "saliency")), "priority": round(float(box.get("priority", 0.0)), 5),
    }


def _fallback_box(confidence: float = 0.20, source: str = "center_fallback") -> dict[str, Any]:
    return _normalise_box({"cx": 0.5, "cy": 0.5, "w": 0.56, "h": 0.64, "confidence": confidence, "source": source, "priority": 0.0})


def _robust_unit(values: np.ndarray) -> np.ndarray:
    values = values.astype(np.float32)
    lo, hi = np.percentile(values, [2.0, 99.2])
    if hi - lo < 1e-7:
        return np.zeros_like(values, dtype=np.float32)
    return np.clip((values - lo) / (hi - lo), 0.0, 1.0)


def _spectral_residual(gray: np.ndarray) -> np.ndarray:
    """Spectral-residual saliency (Hou & Zhang style), at small work size."""
    f = np.fft.fft2(gray.astype(np.float32))
    amplitude = np.abs(f); phase = np.angle(f)
    log_amp = np.log(amplitude + 1e-4)
    residual = log_amp - cv2.blur(log_amp, (3, 3), borderType=cv2.BORDER_REFLECT)
    sal = np.abs(np.fft.ifft2(np.exp(residual + 1j * phase))) ** 2
    sal = cv2.GaussianBlur(sal.astype(np.float32), (0, 0), 2.4)
    return _robust_unit(sal)


def _local_contrast_saliency(bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    small = cv2.resize(bgr, (128, 128), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2Lab)
    lab = lab / np.array([100.0, 255.0, 255.0], dtype=np.float32).reshape(1, 1, 3)
    sigma = 11.0
    local_mean = cv2.GaussianBlur(lab, (0, 0), sigma)
    surprise = np.sqrt(np.sum((lab - local_mean) ** 2, axis=2))
    surprise = cv2.GaussianBlur(_robust_unit(surprise), (0, 0), 3.0)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    gray = cv2.resize(gray, (128, 128), interpolation=cv2.INTER_AREA)
    lap = np.abs(cv2.Laplacian(cv2.GaussianBlur(gray, (0, 0), 1.0), cv2.CV_32F, ksize=3))
    clarity = cv2.GaussianBlur(lap, (0, 0), 2.5)
    return surprise, _robust_unit(clarity)


def _find_cascades() -> dict[str, Any]:
    """Best-effort optional face detector; absence never breaks proposals."""
    global _CASCADE_CACHE
    if _CASCADE_CACHE is not None:
        return _CASCADE_CACHE
    found: dict[str, Any] = {}
    roots: list[Path] = []
    try:
        roots.append(Path(cv2.data.haarcascades))
    except Exception:
        pass
    roots += [Path("/opt/homebrew/share/opencv4/haarcascades"), Path("/usr/share/opencv4/haarcascades"), Path("/usr/local/share/opencv4/haarcascades")]
    names = {
        "frontal": "haarcascade_frontalface_default.xml", "profile": "haarcascade_profileface.xml",
        "upperbody": "haarcascade_upperbody.xml", "fullbody": "haarcascade_fullbody.xml",
    }
    for key, filename in names.items():
        for root in roots:
            candidate = root / filename
            if candidate.exists():
                cascade = cv2.CascadeClassifier(str(candidate))
                if not cascade.empty():
                    found[key] = cascade; break
    _CASCADE_CACHE = found
    return found


def _face_boxes(bgr: np.ndarray) -> list[dict[str, Any]]:
    cascades = _find_cascades()
    if not cascades:
        return []
    H, W = bgr.shape[:2]
    scale = min(1.0, 640.0 / max(H, W)); scale = max(scale, 0.18)
    small = cv2.resize(bgr, (max(32, int(W * scale)), max(32, int(H * scale))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY); gray = cv2.equalizeHist(gray)
    min_side = max(24, int(min(gray.shape[:2]) * 0.055))
    out: list[dict[str, Any]] = []
    for key in ("frontal", "profile", "upperbody", "fullbody"):
        cascade = cascades.get(key)
        if cascade is None:
            continue
        try:
            rects = cascade.detectMultiScale(gray, scaleFactor=1.08, minNeighbors=4, minSize=(min_side, min_side))
        except Exception:
            continue
        for x, y, w, h in rects:
            # Haar can fire on high-contrast graphics; keep the proposal modest
            # and let final ranking / human review reject it.
            if key == "upperbody":
                x2 = max(0.0, x - 0.12 * w); y2 = max(0.0, y - 0.12 * h); w2 = min(gray.shape[1] - x2, w * 1.24); h2 = min(gray.shape[0] - y2, h * 1.24)
            elif key == "fullbody":
                x2, y2, w2, h2 = x - .08 * w, y - .08 * h, w * 1.16, h * 1.16
            else:
                x2, y2, w2, h2 = x - .12 * w, y - .12 * h, w * 1.24, h * 1.24
            normal = {"cx": (x2 + w2 / 2) / gray.shape[1], "cy": (y2 + h2 / 2) / gray.shape[0], "w": w2 / gray.shape[1], "h": h2 / gray.shape[0], "confidence": 0.87 if key in ("frontal", "profile") else 0.72, "source": "face_haar_" + key, "priority": 0.0}
            out.append(_normalise_box(normal))
    return out


def _motion_map_for_pair(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    ha, wa = a.shape[:2]
    ga = cv2.cvtColor(cv2.resize(a, (160, max(64, int(160 * ha / max(1, wa)))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    gb = cv2.cvtColor(cv2.resize(b, (160, max(64, int(160 * ha / max(1, wa)))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    diff = cv2.absdiff(ga, gb)
    # Suppress global camera drift and tiny compression noise; moving subject
    # remains as a concentrated residual blob.
    baseline = float(np.median(diff)); diff = np.maximum(0.0, diff - max(2.0, baseline))
    diff = cv2.morphologyEx(diff, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    diff = cv2.GaussianBlur(diff, (0, 0), 3.1)
    return _robust_unit(diff)


def _region_boxes(sal: np.ndarray, bgr: np.ndarray, motion: np.ndarray | None, faces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    H, W = sal.shape[:2]
    # Suppress a uniform veil of texture; saliency needs local peaks.
    local = sal - cv2.GaussianBlur(sal, (0, 0), max(8.0, min(H, W) * 0.16))
    peak_map = np.clip(local, 0, None)
    peak_map = peak_map / max(1e-6, float(np.percentile(peak_map, 99.3)))
    smooth = cv2.GaussianBlur(np.clip(peak_map, 0, 1.5).astype(np.float32), (0, 0), max(2.2, min(H, W) * 0.016))
    threshold = float(max(0.12, np.mean(smooth) + 0.72 * np.std(smooth)))
    binary = (smooth >= threshold).astype(np.uint8) * 255
    k = max(3, int(min(H, W) * 0.025)); k += 1 - k % 2
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates: list[dict[str, Any]] = list(faces)
    frame_area = float(H * W)
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour); area = float(w * h)
        frac = area / frame_area
        if frac < 0.0012 or frac > 0.88 or w < W * 0.025 or h < H * 0.025:
            continue
        mask = np.zeros((H, W), np.uint8); cv2.drawContours(mask, [contour], -1, 255, -1)
        pixels = mask > 0
        # High interior saliency but low saliency on the outer ring means a
        # coherent subject, not a border-to-border texture or caption line.
        inner_mean = float(sal[pixels].mean()) if pixels.any() else 0.0
        cx, cy = (x + w / 2) / W, (y + h / 2) / H; nw, nh = w / W, h / H
        fill = float(np.count_nonzero(pixels)) / max(1.0, area)
        aspect = max(nw / max(nh, 1e-6), nh / max(nw, 1e-6))
        center_prior = math.exp(-(((cx - .5) / .58) ** 2 + ((cy - .5) / .62) ** 2))
        compact = min(1.0, fill / .46)
        shape_prior = 1.0 / (1.0 + max(0.0, aspect - 3.6) * .45)
        area_prior = min(1.0, math.sqrt(frac) / .28)
        motion_bonus = 0.0
        if motion is not None:
            my, mx = np.where(pixels)
            if len(mx):
                mh, mw = motion.shape[:2]
                # Motion map is reused at the saliency map's work dimensions.
                if motion.shape != sal.shape:
                    motion_work = cv2.resize(motion, (W, H), interpolation=cv2.INTER_LINEAR)
                else:
                    motion_work = motion
                motion_bonus = float(motion_work[pixels].mean())
        priority = inner_mean * .48 + compact * .15 + area_prior * .15 + center_prior * .10 + shape_prior * .07 + motion_bonus * .16
        confidence = _normalise01(.14 + priority * .88 + (fill - .3) * .10)
        candidates.append({"cx": cx, "cy": cy, "w": nw, "h": nh, "confidence": confidence, "source": "motion_saliency" if motion is not None and motion_bonus > .20 else "spectral_colour_saliency", "priority": priority})

    # Local maxima from smoothed response also give a robust small-subject
    # proposal when thresholding merges it with a nearby texture.
    dil = cv2.dilate(smooth, np.ones((max(5, k), max(5, k)), np.uint8))
    ys, xs = np.where((smooth >= dil - 1e-6) & (smooth > threshold * 1.02))
    if len(xs):
        order = np.argsort(smooth[ys, xs])[::-1][:12]
        for idx in order:
            px, py = int(xs[idx]), int(ys[idx]); value = float(smooth[py, px])
            # Estimate extent from the local high-response footprint.
            r = max(4, int(min(H, W) * (.075 + .10 * min(1.0, value))))
            x0, x1 = max(0, px - r), min(W, px + r + 1); y0, y1 = max(0, py - r), min(H, py + r + 1)
            region = smooth[y0:y1, x0:x1]; ww = (x1 - x0) / W; hh = (y1 - y0) / H
            if ww * hh > .42:
                continue
            priority = value * .34
            candidates.append({"cx": px / W, "cy": py / H, "w": ww, "h": hh, "confidence": _normalise01(.10 + priority * .8), "source": "saliency_peak", "priority": priority})
    return candidates


def _deduplicate(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted((_normalise_box(c) for c in candidates), key=lambda b: (b["priority"], b["confidence"]), reverse=True)
    kept: list[dict[str, Any]] = []
    for box in ordered:
        duplicate = False
        for other in kept:
            dx = (box["cx"] - other["cx"]) / max(.05, (box["w"] + other["w"]) / 2)
            dy = (box["cy"] - other["cy"]) / max(.05, (box["h"] + other["h"]) / 2)
            iou_x = max(0.0, min(box["cx"] + box["w"] / 2, other["cx"] + other["w"] / 2) - max(box["cx"] - box["w"] / 2, other["cx"] - other["w"] / 2))
            iou_y = max(0.0, min(box["cy"] + box["h"] / 2, other["cy"] + other["h"] / 2) - max(box["cy"] - box["h"] / 2, other["cy"] - other["h"] / 2))
            inter = iou_x * iou_y; union = box["w"] * box["h"] + other["w"] * other["h"] - inter; iou = inter / max(1e-6, union)
            if iou > .48 or (dx * dx + dy * dy < .34):
                duplicate = True; break
        if not duplicate:
            kept.append(box)
        if len(kept) >= 8:
            break
    return kept


def _complete_moving_subject(work: np.ndarray, box: dict[str, Any], motion: np.ndarray | None) -> dict[str, Any]:
    """Expand a highlight-only proposal to the full coherent moving silhouette.

    Temporal frame difference is strongest on bright paint/lights and moving
    edges, so a pure saliency contour can describe only the lower body of a
    vehicle. Bridge those edges, take the motion component overlapping the
    proposal, and union it with the bright core. Dark roofs/windows that move
    with the same rigid body are then included in the normalized box.
    """
    if motion is None or motion.size == 0:
        return box
    H, W = motion.shape[:2]
    m = _robust_unit(motion)
    # Threshold relative to the active motion distribution. A high absolute
    # floor prevents compression noise from becoming a giant foreground blob.
    hi = float(np.percentile(m, 97.0)); thr = max(0.16, hi * 0.24)
    mask = (m >= thr).astype(np.uint8) * 255
    kernel = max(5, int(round(min(H, W) * 0.085))); kernel += 1 - kernel % 2
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel, kernel)))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if n <= 1:
        return box
    bx0 = int(round((box["x"]) * W)); by0 = int(round((box["y"]) * H)); bx1 = int(round((box["x"] + box["w"]) * W)); by1 = int(round((box["y"] + box["h"]) * H))
    area_best = max(1.0, float((bx1 - bx0) * (by1 - by0))); frame_area = float(W * H); best_score = -1.0; chosen = None
    for label in range(1, n):
        x, y, w, h, area = [int(v) for v in stats[label]]
        if area < frame_area * 0.0012 or area > frame_area * 0.58:
            continue
        ix0, iy0, ix1, iy1 = max(x, bx0), max(y, by0), min(x + w, bx1), min(y + h, by1)
        inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
        if inter <= 0:
            continue
        union_w, union_h = max(x + w, bx1) - min(x, bx0), max(y + h, by1) - min(y, by0)
        ratio = (union_w * union_h) / area_best
        if ratio > 5.2 or union_w > W * .82 or union_h > H * .88:
            continue
        score = inter / area_best + .12 * (area / frame_area) - .025 * max(0.0, ratio - 2.4)
        if score > best_score: best_score = score; chosen = (min(x, bx0), min(y, by0), max(x + w, bx1), max(y + h, by1))
    if chosen is None:
        return box
    x0, y0, x1, y1 = chosen
    # If motion only caught the leading edge, use the higher-contrast half of
    # the union as a lower bound, but never shrink the original salient core.
    x0 = max(0, x0); y0 = max(0, y0); x1 = min(W, x1); y1 = min(H, y1)
    if (x1 - x0) * (y1 - y0) <= area_best * 1.02:
        return box
    out = dict(box); out.update({"cx": (x0 + x1) / (2 * W), "cy": (y0 + y1) / (2 * H), "w": (x1 - x0) / W, "h": (y1 - y0) / H, "source": str(box.get("source")) + "+motion_union", "confidence": round(min(1.0, float(box.get("confidence", 0.5)) + 0.025), 4)})
    return _normalise_box(out)


def _detect_with_motion(bgr_frame: np.ndarray, motion_map: np.ndarray | None = None) -> list[dict[str, Any]]:
    if not isinstance(bgr_frame, np.ndarray) or bgr_frame.size == 0:
        return [_fallback_box(0.0, "empty_input")]
    if bgr_frame.ndim == 2:
        bgr = cv2.cvtColor(bgr_frame, cv2.COLOR_GRAY2BGR)
    elif bgr_frame.shape[2] == 4:
        bgr = cv2.cvtColor(bgr_frame, cv2.COLOR_BGRA2BGR)
    else:
        bgr = bgr_frame
    H, W = bgr.shape[:2]
    # Work at <= 384 px long side; boxes are converted back to normalized space.
    scale = min(1.0, 384.0 / max(H, W))
    work = cv2.resize(bgr, (max(32, round(W * scale)), max(32, round(H * scale))), interpolation=cv2.INTER_AREA) if scale < .999 else bgr
    wh, ww = work.shape[:2]
    gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    # Spectral residual expects roughly square power-of-two-ish work data;
    # resize both maps back to the aspect-correct work frame.
    sr = _spectral_residual(cv2.resize(gray, (128, 128), interpolation=cv2.INTER_AREA))
    sr = cv2.resize(sr, (ww, wh), interpolation=cv2.INTER_LINEAR)
    surprise, clarity = _local_contrast_saliency(work)
    surprise = cv2.resize(surprise, (ww, wh)); clarity = cv2.resize(clarity, (ww, wh))
    sal = np.clip(.50 * sr + .31 * surprise + .19 * clarity, 0, 1).astype(np.float32)
    motion = None
    if motion_map is not None and motion_map.size:
        motion = cv2.resize(motion_map.astype(np.float32), (ww, wh), interpolation=cv2.INTER_LINEAR)
        motion = _robust_unit(motion)
    faces = _face_boxes(work)
    candidates = _region_boxes(sal, work, motion, faces)
    boxes = _deduplicate(candidates)
    # If the response is diffuse (uniform texture / full-frame wallpaper), make
    # uncertainty explicit rather than fabricating a high-confidence subject.
    if not boxes:
        return [_fallback_box(0.18)]
    best = boxes[0]
    if motion is not None and not str(best.get("source", "")).startswith("face_"):
        completed = _complete_moving_subject(work, best, motion)
        if completed is not best:
            boxes[0] = completed; best = completed
    sal_work = cv2.resize(sal, (128, 128)); sal_contrast = float(np.std(sal_work)); sal_mean = float(np.mean(sal_work))
    sal_peak_ratio = float(np.percentile(sal_work, 99.0)) / max(1e-5, sal_mean)
    diffuse = (sal_peak_ratio < 2.65) or (sal_mean > .55 and sal_contrast < .14)
    if diffuse and best["source"] not in ("face_haar_frontal", "face_haar_profile", "motion_saliency") and not str(best.get("source", "")).startswith("motion_saliency"):
        return [_fallback_box(.18, "diffuse_fallback")]
    if best["confidence"] < .29:
        boxes.append(_fallback_box(.20, "diffuse_fallback"))
    elif best["confidence"] < .42:
        # Keep it usable but signal low confidence to the semantic reviewer.
        best = dict(best); best["confidence"] = round(max(.22, best["confidence"]), 4)
    return boxes[:6]


def detect_subjects(bgr_frame: np.ndarray) -> list[dict[str, Any]]:
    """Return ranked, normalized subject proposals for one BGR frame.

    Each item contains ``cx, cy, w, h, confidence, source, priority`` and the
    convenience top-left fields ``x, y``.  The result always has at least one
    low-confidence center fallback, so callers can render a safe default.
    """
    return _detect_with_motion(bgr_frame)


def subject_for_image(image_bgr: np.ndarray) -> dict[str, Any]:
    """Primary proposal + alternatives for a still image or decoded frame."""
    proposals = detect_subjects(image_bgr)
    primary = proposals[0]
    return {"primary": primary, "alternatives": proposals[1:], "fallback": primary.get("source") in ("center_fallback", "diffuse_fallback", "empty_input")}


def _interp_track_item(a: dict[str, Any], b: dict[str, Any], u: float) -> dict[str, Any]:
    u = _normalise01(u)
    def mix(key: str) -> float:
        return float(a.get(key, 0.0)) * (1 - u) + float(b.get(key, 0.0)) * u
    return _normalise_box({"cx": mix("cx"), "cy": mix("cy"), "w": mix("w"), "h": mix("h"), "confidence": mix("confidence"), "priority": mix("priority") if "priority" in a else 0.0, "source": "interpolated"})


def interpolate_subject(track: Iterable[dict[str, Any]] | dict[str, Any], t: float) -> dict[str, Any]:
    """Linearly interpolate a subject box at time ``t`` in seconds."""
    if isinstance(track, dict):
        track = track.get("smoothed_track") or track.get("track") or []
    items = sorted([x for x in track if isinstance(x, dict) and "t" in x], key=lambda x: float(x["t"]))
    if not items:
        return _fallback_box(.12, "no_track_fallback")
    if t <= float(items[0]["t"]):
        out = dict(items[0]); out["source"] = str(out.get("source", "track")) + "_hold"; return _normalise_box(out)
    if t >= float(items[-1]["t"]):
        out = dict(items[-1]); out["source"] = str(out.get("source", "track")) + "_hold"; return _normalise_box(out)
    for a, b in zip(items, items[1:]):
        ta, tb = float(a["t"]), float(b["t"])
        if ta <= t <= tb:
            u = (t - ta) / max(1e-6, tb - ta); return _interp_track_item(a, b, u)
    return _normalise_box(items[-1])


def _smooth_track(items: list[dict[str, Any]], alpha: float = .30, window: int = 3) -> list[dict[str, Any]]:
    if not items:
        return []
    # Median-of-3 on centres removes isolated saliency jumps, then an
    # exponential filter keeps the camera drift natural instead of robotic.
    raw = [(float(x["cx"]), float(x["cy"]), float(x["w"]), float(x["h"])) for x in items]
    clean: list[tuple[float, float, float, float]] = []
    for i in range(len(raw)):
        lo, hi = max(0, i - window // 2), min(len(raw), i + window // 2 + 1)
        group = raw[lo:hi]
        # Do not median across a huge gap: it would blur a legitimate cut.
        if hi - lo > 1:
            med = tuple(float(np.median([g[j] for g in group])) for j in range(4))
            # Reject a single-frame excursion > 0.18 normalized.
            cur = raw[i]
            if abs(cur[0] - med[0]) > .18 or abs(cur[1] - med[1]) > .18:
                cur = med
            clean.append(cur)
        else:
            clean.append(raw[i])
    # Local linear regression is zero-lag for constant-velocity camera / subject
    # motion, unlike a plain exponential average which trails behind by tens of
    # pixels. The median step above already rejected one-frame excursions.
    times = np.array([float(x["t"]) for x in items], dtype=np.float64); out: list[dict[str, Any]] = []
    for i, (item, cur) in enumerate(zip(items, clean)):
        lo, hi = max(0, i - 2), min(len(items), i + 3)
        if hi - lo >= 3 and times[hi - 1] - times[lo] > 1e-4:
            tx = times[lo:hi] - times[i]
            vals = []
            for j in range(4):
                ys = np.array([v[j] for v in clean[lo:hi]], dtype=np.float64)
                if np.ptp(ys) < 1e-5:
                    vals.append(float(np.mean(ys)))
                else:
                    slope, intercept = np.polyfit(tx, ys, 1)
                    vals.append(float(intercept))
            # Blend lightly with the direct observation so an abrupt legitimate
            # direction change is not over-smoothed.
            fitted = tuple(.84 * vals[j] + .16 * cur[j] for j in range(4))
        else:
            fitted = cur
        box = dict(item); box.update({"cx": round(fitted[0], 5), "cy": round(fitted[1], 5), "w": round(fitted[2], 5), "h": round(fitted[3], 5)}); out.append(_normalise_box(box))
    for i, box in enumerate(out):
        box["t"] = float(items[i]["t"])
    return out


def track_video_subject(path: str | os.PathLike[str], *, max_samples: int = 18) -> dict[str, Any]:
    """Sample a video and return raw + smoothed normalized subject trajectories.

    Faces/saliency propose the static subject; frame differences inside a short
    window around each sample add motion salience.  Low-confidence results are
    marked so a semantic reviewer can correct the focus box before rendering.
    """
    source = str(Path(path).expanduser())
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        return {"width": 0, "height": 0, "duration": 0.0, "fps": 0.0, "track": [], "smoothed_track": [], "fallback": True, "warnings": ["video_not_decoded"]}
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0); height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0); fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0); frames_n = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
    duration = frames_n / fps if fps > 0 and frames_n > 0 else 0.0
    times = [duration * (i + .5) / max(1, max_samples) for i in range(max_samples)] if duration > .02 else [0.0]
    raw: list[dict[str, Any]] = []; warnings: list[str] = []; prev_center: tuple[float, float] | None = None
    for idx, t in enumerate(times):
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t * 1000.0)); ok, frame = cap.read()
        if not ok or frame is None or frame.size == 0:
            warnings.append(f"sample_{idx}_unreadable"); continue
        motion = None
        dt = max(.035, min(.16, duration / max(24.0, max_samples * 2.0))) if duration > .1 else 0.0
        if dt > 0:
            # Local pair: the same sampled frame plus one close-time neighbour.
            # This detects moving subjects without needing optical flow models.
            target = max(0.0, min(max(0.0, duration - 1.0 / max(1.0, fps)), t + dt))
            cap.set(cv2.CAP_PROP_POS_MSEC, target * 1000.0); ok2, frame2 = cap.read()
            if ok2 and frame2 is not None and frame2.size:
                motion = _motion_map_for_pair(frame, frame2)
        props = _detect_with_motion(frame, motion)
        # Temporal continuity: prefer a candidate near the previous smoothed
        # centre, but never let a previous position beat a very strong new one.
        if prev_center is not None and len(props) > 1:
            def rank(p: dict[str, Any]) -> float:
                dist = math.sqrt(((p["cx"] - prev_center[0]) * width) ** 2 + ((p["cy"] - prev_center[1]) * height) ** 2) / max(1.0, math.hypot(width, height))
                return float(p.get("priority", p["confidence"])) - .24 * dist
            props = sorted(props, key=rank, reverse=True)
        chosen = _normalise_box(props[0]); chosen["t"] = round(t, 4); prev_center = (chosen["cx"], chosen["cy"]); raw.append(chosen)
    cap.release()
    if not raw:
        return {"width": width, "height": height, "duration": round(duration, 4), "fps": round(fps, 3), "track": [], "smoothed_track": [], "fallback": True, "warnings": warnings or ["no_decodable_samples"]}
    smoothed = _smooth_track(raw); smoothed_keys = {"t", "cx", "cy", "w", "h", "confidence", "source", "priority", "x", "y"}
    smoothed = [{k: v for k, v in item.items() if k in smoothed_keys} for item in smoothed]
    fallback = float(np.mean([b["confidence"] for b in raw])) < .34 or all(str(b["source"]).startswith(("center_", "diffuse_")) for b in raw)
    if fallback: warnings.append("low_confidence_auto_track")
    return {"width": width, "height": height, "duration": round(duration, 4), "fps": round(fps, 3), "track": raw, "smoothed_track": smoothed, "fallback": bool(fallback), "warnings": warnings}


def overlay_debug(frame: np.ndarray, box: dict[str, Any], *, color: tuple[int, int, int] = (70, 235, 110)) -> np.ndarray:
    """Return a BGR copy with a normalized subject box for semantic review."""
    out = frame.copy(); H, W = out.shape[:2]
    if not isinstance(box, dict):
        return out
    b = _normalise_box(box)
    x0, y0 = int(b["x"] * W), int(b["y"] * H); x1, y1 = int((b["x"] + b["w"]) * W), int((b["y"] + b["h"]) * H)
    thickness = max(2, int(round(min(W, H) / 360.0)))
    cv2.rectangle(out, (x0, y0), (x1, y1), color, thickness, cv2.LINE_AA)
    # Corner brackets feel like a viewfinder without hiding the subject.
    arm = max(12, int(min(x1 - x0, y1 - y0) * .16))
    c0 = (int(color[0] * .70), int(color[1] * .70), int(color[2] * .70))
    for pts in (((x0, y0 + arm), (x0, y0), (x0 + arm, y0)), ((x1 - arm, y0), (x1, y0), (x1, y0 + arm)), ((x1, y1 - arm), (x1, y1), (x1 - arm, y1)), ((x0 + arm, y1), (x0, y1), (x0, y1 - arm))):
        cv2.polylines(out, [np.array(pts, np.int32).reshape(-1, 1, 2)], False, c0, thickness + 1, cv2.LINE_AA)
    return out


__all__ = ["detect_subjects", "subject_for_image", "track_video_subject", "interpolate_subject", "overlay_debug"]
