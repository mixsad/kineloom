"""Translate a validated creative brief into a beat-aware, editable timeline."""

from __future__ import annotations

import copy
import bisect
import math
import statistics
import re
from pathlib import Path
from typing import Any

from .common import DirectorError, clamp, load_recipes, now_iso, write_json


def _pattern_value(pattern: list[int], index: int, bias: float, phase: str) -> int:
    value = int(pattern[index % len(pattern)])
    # Audience density changes the middle section; hooks and payoffs keep their dramatic shape.
    if phase == "build":
        if bias > 0.07 and value == 2 and index % 2 == 1:
            return 1
        if bias < -0.08 and value <= 2:
            return value + 2
    return value


def build_pacing(duration: float, bpm: float, editing: dict[str, Any], bias: float = 0.0, beat_times: list[float] | None = None) -> list[float]:
    # Pattern values are expressed in musical beats. One beat is the smallest
    # default shot unit: half-beat flashes read as flicker on phone screens and
    # leave display titles unreadable. Faster energy comes from BPM and bias.
    unit = 60.0 / bpm
    phases = ("hook", "build", "peak", "payoff")
    indices = {p: 0 for p in phases}
    hook_target = min(1.30, max(0.95, duration * 0.30))

    # When real beats are available, cut boundaries follow their measured
    # timestamps instead of an idealised uniform grid. The opening still earns
    # its readable hold before the first boundary is chosen.
    if beat_times and len(beat_times) >= 4:
        measured = sorted(float(x) for x in beat_times if math.isfinite(float(x)))
        if len(measured) >= 4:
            gaps = [b - a for a, b in zip(measured, measured[1:]) if 0.12 <= b - a <= 2.0]
            period = float(statistics.median(gaps)) if gaps else unit
            ext = measured[:]
            while ext[-1] < duration + 2.0 * period:
                ext.append(ext[-1] + period)
            first_idx = bisect.bisect_left(ext, hook_target)
            if first_idx < len(ext) and ext[first_idx] < duration * 0.65:
                durations: list[float] = []
                pos = min(duration, max(0.0, ext[first_idx]))
                durations.append(pos); boundary_idx = first_idx
                guard = 0
                while pos < duration - 1e-5 and guard < 500:
                    guard += 1
                    progress = pos / duration
                    phase = "hook" if progress < 0.125 else ("build" if progress < 0.50 else ("peak" if progress < 0.86 else "payoff"))
                    value = _pattern_value(editing[phase], indices[phase], bias, phase); indices[phase] += 1
                    next_idx = boundary_idx + max(1, int(value))
                    if next_idx >= len(ext) or ext[next_idx] >= duration - 0.035:
                        end = duration
                    else:
                        end = ext[next_idx]
                    dur = end - pos
                    if dur <= 1e-5:
                        break
                    durations.append(dur); pos = end; boundary_idx = next_idx
                if durations and pos >= duration - 1e-4:
                    durations[-1] += duration - pos if pos < duration else 0.0
                    # Floating point residual is absorbed into the closing shot.
                    total = sum(durations)
                    if abs(total - duration) > 1e-5 and durations:
                        durations[-1] += duration - total
                    if len(durations) > 2 and durations[-1] < 0.12:
                        durations[-2] += durations[-1]; durations.pop()
                    return durations

    durations: list[float] = []
    pos = 0.0
    while pos < duration - 1e-6:
        progress = pos / duration
        if progress < 0.125:
            phase = "hook"
        elif progress < 0.50:
            phase = "build"
        elif progress < 0.86:
            phase = "peak"
        else:
            phase = "payoff"
        value = _pattern_value(editing[phase], indices[phase], bias, phase)
        indices[phase] += 1
        if not durations:
            # The opening lockup earns enough time for entrance + a real settled
            # hold. Following shots may accelerate; the hook never behaves like
            # a subliminal flash.
            value = max(value, 2, int(math.ceil(hook_target / unit - 1e-9)))
        step = value * unit
        remaining = duration - pos
        if remaining <= step * 1.25:
            step = remaining
        elif step > remaining:
            step = remaining
        durations.append(step)
        pos += step
    # Fold an inaudibly short final fragment into the previous shot.
    if len(durations) > 2 and durations[-1] < max(0.22, unit * 0.75):
        durations[-2] += durations[-1]
        durations.pop()
    return durations


def role_for(progress: float) -> str:
    if progress < 0.10:
        return "hook"
    if progress < 0.30:
        return "establish"
    if progress < 0.53:
        return "detail"
    if progress < 0.70:
        return "escalate"
    if progress < 0.88:
        return "climax"
    if progress < 0.955:
        return "payoff"
    return "cta"


def _default_copy(brief: dict[str, Any], style: dict[str, Any]) -> dict[str, str]:
    supplied = brief.get("copy", {})
    subject = supplied.get("subject", "").strip()
    hook = supplied.get("hook", "").strip()
    turn = supplied.get("turn", "").strip()
    payoff = supplied.get("payoff", "").strip()
    cta = supplied.get("cta", "").strip()
    return {"hook": hook or subject or style["en"].upper(), "turn": turn, "payoff": payoff or subject or style["en"].upper(), "cta": cta}


def _asset_source_for_shot(asset: dict[str, Any], shot_duration: float, use_index: int, motion: str, role: str) -> dict[str, Any]:
    shared = {"focus": asset.get("focus"), "subject_track": asset.get("subject_track") or [], "subject_confidence": asset.get("subject_confidence", 0.0), "semantic_source": (asset.get("semantic") or {}).get("semantic_source", "automatic")}
    if asset["type"] == "video":
        if asset.get("preselected"):
            start = max(0.0, float(asset.get("in", asset.get("best_start", 0.0))))
            return {"type": "video", "path": asset["path"], "in": round(start, 3), "asset_quality": asset.get("quality_score", 0.0), "highlight": asset.get("highlight"), **shared}
        samples = sorted(asset.get("samples", []), key=lambda s: s.get("quality", 0), reverse=True)
        # Prefer distinct quality-ranked in-points when a long clip is reused.
        candidate = samples[use_index % len(samples)] if samples else {"t": asset.get("best_start", 0.0) + 0.35}
        start = max(0.0, float(candidate.get("t", 0.0)) - shot_duration * 0.42)
        start = min(start, max(0.0, float(asset.get("duration", 0.0)) - shot_duration - 0.05))
        return {"type": "video", "path": asset["path"], "in": round(start, 3), "asset_quality": asset.get("quality_score", 0.0), **shared}
    return {"type": "image", "path": asset["path"], "in": 0.0, "asset_quality": asset.get("quality_score", 0.0), **shared}


def _asset_match_score(asset: dict[str, Any], role: str, use_count: int) -> float:
    semantic = asset.get("semantic") or {}; tags = set(str(x).lower() for x in (semantic.get("role_tags") or []) + (asset.get("tags") or []))
    desired = {"hook": {"hook", "hero", "hero_candidate", "action", "dynamic", "create"}, "establish": {"establish", "hero_candidate", "scene", "wide_or_small_subject", "wide"}, "detail": {"detail", "macro", "close", "tight", "texture", "interior", "product", "still", "gentle_motion"}, "escalate": {"escalate", "action", "dynamic", "energy", "sport"}, "climax": {"climax", "hero", "hero_candidate", "action", "dynamic"}, "payoff": {"payoff", "hero_candidate", "calm", "still", "gentle_motion", "wide_or_small_subject"}, "cta": {"cta", "product", "hero", "detail", "still"}}.get(role, set())
    overlap = len(tags & desired)
    quality = float(asset.get("quality_score", 0.0)); hero = float(semantic.get("hero_score", quality)); motion = float(asset.get("motion_mean", asset.get("motion", 0.0)) or 0.0)
    score = quality * 0.30 + hero * 0.34 + min(0.36, overlap * 0.075)
    if role in ("hook", "escalate", "climax"): score += min(0.08, motion * 0.55)
    if role in ("detail", "payoff", "cta"): score -= min(0.06, motion * 0.35)
    if asset.get("subject_confidence", 0.0) > 0.45: score += 0.025
    return score - use_count * 0.17


def _asset_key(asset: dict[str, Any]) -> str:
    if asset.get("preselected"):
        return f"{asset.get('path')}@{asset.get('in', 0.0)}:{asset.get('highlight', {}).get('scene_id', '')}"
    return str(asset.get("path", ""))


def _make_overlays(copy_text: dict[str, str], shots: list[dict[str, Any]], orientation: str, style: dict[str, Any]) -> None:
    if not shots:
        return
    first = shots[0]
    if copy_text["hook"]:
        first["overlays"].append({"type": "title", "role": "hook", "text": copy_text["hook"], "style": "hero", "position": "center", "align": "center", "start": 0.0, "end": first["duration"], "animation": "mask_up", "accent_last": True})
    # Place the turn on the first full shot after the narrative midpoint.
    if copy_text["turn"]:
        # A turn is a separate beat. Never stack it on the closing payoff/CTA;
        # with only two shots there is simply no room for a fourth card.
        candidates = [s for s in shots[:-1] if s["progress"] >= 0.50 and s["role"] in ("detail", "escalate", "climax")]
        target = next((s for s in candidates if s["duration"] >= 0.65), candidates[0] if candidates else None)
        if target is not None:
            target["overlays"].append({"type": "title", "role": "turn", "text": copy_text["turn"], "style": "statement", "position": "center", "align": "center", "start": target["duration"] * 0.06, "end": target["duration"] * 0.94, "animation": "mask_up", "accent_last": True})
    # Payoff and CTA live on the closing shot so the last visual state is memorable.
    last = shots[-1]
    if copy_text["payoff"]:
        last["overlays"].append({"type": "title", "role": "payoff", "text": copy_text["payoff"], "style": "hero", "position": "center" if not copy_text["cta"] else "upper_center", "align": "center", "start": 0.0, "end": last["duration"], "animation": "scale_in", "accent_last": True})
    if copy_text["cta"]:
        last["overlays"].append({"type": "title", "role": "cta", "text": copy_text["cta"], "style": "eyebrow", "position": "lower_center", "align": "center", "start": min(0.22, last["duration"] * 0.15), "end": last["duration"], "animation": "fade", "accent_last": False})


def make_timeline(brief: dict[str, Any], manifest: dict[str, Any] | None = None, beat_analysis: dict[str, Any] | None = None) -> dict[str, Any]:
    recipes = load_recipes()
    canvas_config = copy.deepcopy(recipes["orientations"][brief["orientation"]])
    style = recipes["styles"][brief["style"]]
    palette = recipes["palettes"][brief["color"]]
    audience = recipes["audiences"][brief["audience"]]
    editing = recipes["edits"][brief["editing"]]
    duration = float(brief["duration_sec"])
    bpm = float(style["bpm"])
    beat_source = "synthesized_grid"
    beat_confidence = 1.0
    tracked_beats: list[float] = []
    downbeats: list[float] = []
    beat_strengths: list[float] = []
    beat_energies: list[float] = []
    phase_confidence = None
    downbeat_confidence = None
    beat_warnings: list[str] = []
    if beat_analysis:
        detected_bpm = float(beat_analysis.get("bpm") or bpm)
        if 40.0 <= detected_bpm <= 240.0:
            bpm = detected_bpm
        beat_source = str(beat_analysis.get("beat_source") or "tracked")
        beat_confidence = clamp(float(beat_analysis.get("bpm_confidence") or 0.0), 0.0, 1.0)
        phase_confidence = beat_analysis.get("phase_confidence")
        downbeat_confidence = beat_analysis.get("downbeat_confidence")
        beat_warnings = [str(x) for x in (beat_analysis.get("warnings") or [])]
        measured = [float(x) for x in (beat_analysis.get("beats") or []) if math.isfinite(float(x))]
        if beat_source == "tracked" and len(measured) >= 4:
            tracked_beats = measured
            downbeats = [float(x) for x in (beat_analysis.get("downbeats") or [])]
            beat_strengths = [float(x) for x in (beat_analysis.get("beat_strengths") or [])]
            beat_energies = [float(x) for x in (beat_analysis.get("energy_curve") or [])]
        else:
            beat_source = "fallback_grid"
    durations = build_pacing(duration, bpm, editing, float(audience["density_bias"]), tracked_beats or None)

    assets = list((manifest or {}).get("assets", []))
    style_kinds = list(style["kinds"])
    motions = list(style["motion"]["pool"])
    transitions = list(editing["transitions"])
    copy_text = _default_copy(brief, style)
    shots: list[dict[str, Any]] = []
    pos = 0.0
    previous_kind = ""
    slam_count = 0
    last_slam_index = -99
    whole_frame_fx = {"flash", "whip", "glitch_cut"}
    slam_budget = 3 if duration >= 10.0 else 1
    asset_use: dict[str, int] = {}
    for i, shot_duration in enumerate(durations):
        progress = (pos + shot_duration / 2) / duration
        role = "hook" if i == 0 else role_for(progress)
        motion = motions[i % len(motions)]
        if assets:
            ranked = sorted(assets, key=lambda a: _asset_match_score(a, role, asset_use.get(_asset_key(a), 0)), reverse=True)
            asset = ranked[0]
            key = _asset_key(asset); used = asset_use.get(key, 0)
            asset_use[key] = used + 1
            source = _asset_source_for_shot(asset, shot_duration, used, motion, role)
            source["selection_reason"] = {"role": role, "semantic_score": round(_asset_match_score(asset, role, used), 4), "used_before": used}
        else:
            kind = style_kinds[i % len(style_kinds)]
            if kind == previous_kind and len(style_kinds) > 1:
                kind = style_kinds[(i + 1) % len(style_kinds)]
            previous_kind = kind
            source = {"type": "procedural", "kind": kind, "seed": 1701 + i * 37}
        transition = transitions[i % len(transitions)] if i < len(durations) - 1 else "fade_out"
        # Whole-frame effects are a scarce accent, never wallpaper. Reserve the
        # budget for escalation/climax, separate hits by at least four shots,
        # and keep every other boundary as a clean hard cut.
        if transition in whole_frame_fx:
            allowed = role in ("escalate", "climax") and slam_count < slam_budget and (i - last_slam_index) >= 4
            if allowed:
                slam_count += 1; last_slam_index = i
            else:
                transition = "hard"
        shot = {
            "id": f"S{i + 1:02d}",
            "index": i,
            "role": role,
            "progress": round(progress, 4),
            "start": round(pos, 6),
            "duration": round(shot_duration, 6),
            "end": round(pos + shot_duration, 6),
            "source": source,
            "motion": motion,
            "speed": 1.0,
            "transition_out": {"type": transition, "duration": 0.0 if transition in ("hard", "flash", "whip", "match_shape", "glitch_cut") else min(0.32, shot_duration * 0.35)},
            "overlays": [],
        }
        if motion == "speed_ramp":
            shot["speed_curve"] = [[0.0, 0.65], [0.35, 0.55], [0.62, 1.35], [1.0, 1.0]]
            shot["speed"] = 1.0
        shots.append(shot)
        pos += shot_duration
    # Absorb floating-point drift into the last shot.
    if shots:
        shots[-1]["duration"] = round(duration - shots[-1]["start"], 6)
        shots[-1]["end"] = duration
    _make_overlays(copy_text, shots, brief["orientation"], style)

    edited_palette = copy.deepcopy(palette)
    for key in ("contrast", "saturation", "brightness", "gamma"):
        edited_palette["grade"][key] = round(float(edited_palette["grade"][key]) * (0.55 + 0.45 * float(style["grade"].get(key, 1.0 if key != "brightness" else 0.0)) / (1.0 if key in ("gamma",) else 1.1)), 4)
    # Keep the contrast multiplier above neutral when both recipe layers agree on a crisp look.
    if not edited_palette["grade"].get("mono"):
        edited_palette["grade"]["contrast"] = round(clamp(edited_palette["grade"]["contrast"] + (float(style["grade"]["contrast"]) - 1.0) * 0.55, 0.9, 1.25), 4)

    timeline = {
        "schema_version": "1.0",
        "created_at": now_iso(),
        "title": brief["project"]["name"],
        "brief_snapshot": {k: brief[k] for k in ("duration_sec", "orientation", "style", "color", "audience", "editing", "music_mode", "music", "voiceover", "captions", "tool_policy")},
        "canvas": {**canvas_config, "sar": "1:1"},
        "duration": duration,
        "fps": int(canvas_config["fps"]),
        "style": {"id": brief["style"], "label": style["label"], "en": style["en"], "mood": style["mood"], "family": style["family"], "energy": style["energy"], "bpm": bpm, "thesis": style["thesis"], "motion_tokens": style.get("motion_tokens", {})},
        "palette": edited_palette,
        "typography": style["type"],
        "music": {"mode": brief.get("music_mode", "original"), "path": brief.get("music", ""), "bpm": bpm, "mood": style["mood"], "offset": 0.0, "beat_source": beat_source, "beat_confidence": round(beat_confidence, 4), "phase_confidence": phase_confidence, "downbeat_confidence": downbeat_confidence, "beat_warnings": beat_warnings, "beats": tracked_beats, "downbeats": downbeats, "beat_strengths": beat_strengths, "energy_curve": beat_energies},
        "captions": [],
        "shots": shots,
        "production_notes": {
            "editing_mode": editing["label"],
            "pacing": f"{len(shots)} shots / {duration:g}s / {len(shots) / duration:.2f} shots per second",
            "whole_frame_accents": slam_count,
            "source": "user assets" if assets else "procedural concept fallback; replace with licensed footage, Blender renders or approved AI shots for photoreal delivery",
        },
    }
    return timeline


def save_timeline(project_dir: str | Path, timeline: dict[str, Any]) -> Path:
    return write_json(Path(project_dir).expanduser().resolve() / "timeline.json", timeline)


def validate_timeline(timeline: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if timeline.get("schema_version") != "1.0":
        errors.append("schema_version 必须为 1.0")
    duration = float(timeline.get("duration", 0))
    shots = timeline.get("shots", [])
    if not shots:
        errors.append("timeline 没有 shots")
    cursor = 0.0
    ids: set[str] = set()
    for i, shot in enumerate(shots):
        sid = str(shot.get("id", f"#{i}"))
        if sid in ids:
            errors.append(f"重复 shot id: {sid}")
        ids.add(sid)
        start, dur = float(shot.get("start", -1)), float(shot.get("duration", 0))
        if abs(start - cursor) > 1e-3:
            errors.append(f"{sid} 起点不连续：{start:.4f} != {cursor:.4f}")
        if dur <= 0:
            errors.append(f"{sid} duration <= 0")
        src = shot.get("source", {})
        if src.get("type") in ("video", "image", "audio") and not Path(str(src.get("path", ""))).expanduser().exists():
            errors.append(f"{sid} 找不到素材：{src.get('path')}")
        if src.get("type") == "procedural" and not src.get("kind"):
            errors.append(f"{sid} procedural 缺少 kind")
        for ov in shot.get("overlays", []):
            if float(ov.get("start", 0)) < 0 or float(ov.get("end", 0)) > dur + 1e-3:
                errors.append(f"{sid} overlay 超出镜头范围")
        cursor += dur
    if shots and abs(cursor - duration) > 0.025:
        errors.append(f"镜头总时长 {cursor:.3f}s 与 timeline {duration:.3f}s 不一致")
    return errors
