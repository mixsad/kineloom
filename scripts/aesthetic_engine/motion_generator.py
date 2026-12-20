"""Original procedural motion-graphics renderer used for concept cuts and title cards.

The generated imagery is intentionally abstract. It gives the engine a zero-license,
offline visual language for rhythm previews; photoreal subjects come from the user's
footage, Blender, or an approved generator. All drawing is deterministic per shot.
"""

from __future__ import annotations

import functools
import bisect
import math
import os
import subprocess
from pathlib import Path
from typing import Any, Iterable

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .common import ASSETS_DIR, DirectorError, clamp, hex_to_rgb, rgb_to_bgr, run, which
from .motion_tokens import CAMERA_GLIDE, EDITORIAL_OUT, EMPHASIZED_ACCELERATE, EMPHASIZED_DECELERATE, EMPHASIZED_STANDARD, clamp01, overshoot_out, remap_window, spring_out, staggered


def _luma(bgr: Iterable[int]) -> float:
    b, g, r = [float(v) / 255.0 for v in bgr]
    return 0.0722 * b + 0.7152 * g + 0.2126 * r


def _sat(bgr: Iterable[int]) -> float:
    b, g, r = [float(v) / 255.0 for v in bgr]
    return (max(b, g, r) - min(b, g, r)) / max(max(b, g, r), 1e-6)


def _ease_out(x: float) -> float:
    x = clamp(x, 0.0, 1.0)
    return 1.0 - (1.0 - x) ** 3


def _smooth(x: float) -> float:
    x = clamp(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _hex_bgr(text: str) -> np.ndarray:
    return np.array(rgb_to_bgr(hex_to_rgb(text)), dtype=np.float32)


def _font_candidates(display: str, cjk: bool) -> list[Path]:
    fonts = ASSETS_DIR / "fonts"
    if cjk:
        names = {
            "editorial_serif": ["NotoSerifSC-VF.ttf", "NotoSerifSC[wght].ttf"],
        }.get(display, ["NotoSansSC-VF.ttf", "NotoSansSC[wght].ttf"])
    else:
        names = {
            "condensed_bold": ["BebasNeue-Regular.ttf", "SpaceGrotesk-VF.ttf"],
            "neo_grotesk": ["SpaceGrotesk-VF.ttf", "BebasNeue-Regular.ttf"],
            "editorial_serif": ["CormorantGaramond-VF.ttf", "Georgia.ttf"],
        }.get(display, ["SpaceGrotesk-VF.ttf"])
    result = [fonts / name for name in names]
    if cjk:
        result += [Path("/System/Library/Fonts/Hiragino Sans GB.ttc"), Path("/System/Library/Fonts/STHeiti Medium.ttc"), Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), Path("C:/Windows/Fonts/msyh.ttc")]
    elif display == "condensed_bold":
        result += [Path("/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"), Path("/System/Library/Fonts/Supplemental/Arial Narrow Bold.ttf")]
    elif display == "editorial_serif":
        result += [Path("/System/Library/Fonts/Supplemental/Georgia.ttf"), Path("/System/Library/Fonts/Supplemental/Songti.ttc")]
    else:
        result += [Path("/System/Library/Fonts/Avenir Next.ttc"), Path("/System/Library/Fonts/Helvetica.ttc"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("C:/Windows/Fonts/arial.ttf")]
    return result


@functools.lru_cache(maxsize=128)
def _load_font(path_text: str, size: int, weight: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(path_text, max(8, int(size)))
    if weight and any(tag in Path(path_text).name for tag in ("VF", "[wght]")):
        try:
            font.set_variation_by_axes([weight])
        except Exception:
            pass
    return font


def get_font(size: int, display: str, cjk: bool = False, weight: int = 700) -> ImageFont.FreeTypeFont:
    for path in _font_candidates(display, cjk):
        if path.exists():
            try:
                return _load_font(str(path), int(size), int(weight))
            except Exception:
                continue
    return ImageFont.load_default()


class ProceduralRenderer:
    def __init__(self, shot: dict[str, Any], canvas: dict[str, Any], palette: dict[str, Any], typography: dict[str, Any], style: dict[str, Any]):
        self.shot = shot
        self.canvas = canvas
        self.palette = palette
        self.typography = typography
        self.style = style
        self.width = int(canvas["width"])
        self.height = int(canvas["height"])
        self.fps = int(canvas["fps"])
        self.frames = max(1, int(round(float(shot["duration"]) * self.fps)))
        self.kind = str(shot["source"].get("kind", "chrome"))
        self.seed = int(shot["source"].get("seed", 17))
        self.incoming_transition = str(shot.get("_incoming_transition") or "")
        self.bpm = max(40.0, float(style.get("bpm", 120.0) or 120.0))
        self.motion_tokens = style.get("motion_tokens") or {}
        self.camera_gain = float(self.motion_tokens.get("camera_gain", 0.72))
        self.beat_times = [float(x) for x in (shot.get("_beat_times") or [])]
        self.downbeats = [float(x) for x in (shot.get("_downbeats") or [])]
        self.beat_energies = [float(x) for x in (shot.get("_beat_energies") or [])]
        self.downbeat_confidence = float(shot.get("_downbeat_confidence") if shot.get("_downbeat_confidence") is not None else 1.0)
        self.beat_pulse = 0.0
        self.beat_index = 0
        self.rng = np.random.default_rng(self.seed)
        roles = palette.get("roles") or {}
        if all(k in roles for k in ("ground", "atmosphere", "primary", "accent", "highlight")):
            # Authored colour roles: scenes ask for a job (ground, primary,
            # accent, highlight) instead of guessing by saturation at runtime.
            self.bg0, self.bg1 = _hex_bgr(roles["ground"]), _hex_bgr(roles["atmosphere"])
            self.secondary, self.energy, self.bright = _hex_bgr(roles["primary"]), _hex_bgr(roles["accent"]), _hex_bgr(roles["highlight"])
            self.support = _hex_bgr(roles.get("support", roles["primary"]))
        else:
            sw = [_hex_bgr(h) for h in palette["swatches"]]
            self.bg0, self.bg1 = sw[0], sw[1]
            rest = sw[2:]
            self.bright = max(rest, key=_luma)
            self.energy = max(rest, key=lambda c: _sat(c) * (0.4 + 0.6 * _luma(c)))
            remaining = [c for c in rest if not (np.allclose(c, self.bright) or np.allclose(c, self.energy))]
            self.secondary = max(remaining, key=_luma) if remaining else self.bright
            self.support = self.secondary
        self.light_mode = palette.get("en") == "Ink & Cinnabar" and self.kind in ("paper_ink", "type_burst", "swiss_grid")
        finish = palette.get("finishing") or {}
        warm_film = palette.get("en") in ("Warm Kodak", "Sunset Amber", "Pastel Dream")
        cool_luxury = palette.get("en") in ("Cold Steel", "Black Gold", "Silver Monochrome")
        self.finish_bloom = float(finish.get("bloom", 0.12 if warm_film else (0.07 if cool_luxury else 0.23)))
        self.finish_halation = float(finish.get("halation", 0.24 if warm_film else (0.04 if cool_luxury else 0.16)))
        self.finish_softness = float(finish.get("softness", 0.08 if warm_film else 0.0))
        self.small_w, self.small_h = max(96, self.width // 5), max(96, self.height // 5)
        yy, xx = np.mgrid[0:self.height, 0:self.width].astype(np.float32)
        self.nx = (xx - self.width / 2) / (self.width / 2)
        self.ny = (yy - self.height / 2) / (self.height / 2)
        self.r2 = (self.nx ** 2 + self.ny ** 2) / 2.0
        self.vignette = 1.0 - float(palette["grade"].get("vignette", 0.15)) * np.clip(self.r2, 0, 1.5) ** 0.85

    def _dark_base(self, lift: float = 0.0) -> np.ndarray:
        y = np.linspace(0.0, 1.0, self.height, dtype=np.float32)[:, None, None]
        arr = self.bg0[None, None, :] * (1.0 - y * 0.68) + self.bg1[None, None, :] * (y * 0.68)
        arr = np.broadcast_to(arr, (self.height, self.width, 3)).astype(np.uint8).copy()
        if lift > 0:
            add = np.clip(self.bg1 * lift, 0, 255).astype(np.uint8)
            arr = cv2.add(arr, add.reshape(1, 1, 3))
        return arr

    def _glow(self, base: np.ndarray, cx: float, cy: float, rx: float, ry: float, color: np.ndarray, strength: float = 1.0) -> np.ndarray:
        lw, lh = self.small_w, self.small_h
        yy, xx = np.mgrid[0:lh, 0:lw].astype(np.float32)
        cx_l, cy_l = cx * lw, cy * lh
        mask = np.exp(-(((xx - cx_l) / max(1.0, rx * lw)) ** 2 + ((yy - cy_l) / max(1.0, ry * lh)) ** 2))
        mask = cv2.resize(mask, (self.width, self.height), interpolation=cv2.INTER_CUBIC)
        mask = np.clip(mask * strength, 0, 1)[..., None]
        add = (mask * color.reshape(1, 1, 3)).astype(np.uint8)
        return cv2.add(base, add)

    def _finalize(self, frame: np.ndarray) -> np.ndarray:
        vig = np.clip(self.vignette, 0.45, 1.0)[..., None]
        out = np.clip(frame.astype(np.float32) * vig, 0, 255)
        if not self.light_mode and (self.finish_bloom > 0 or self.finish_halation > 0):
            # Photographic finishing works on a small optical buffer: bright
            # practicals bloom in their own colour while halation adds a warm
            # silver-halide spill. Doing this before grain keeps the glow
            # smooth and the grain crisp.
            lw, lh = max(96, self.width // 4), max(96, self.height // 4)
            small = cv2.resize(out, (lw, lh), interpolation=cv2.INTER_AREA)
            peak = np.max(small, axis=2, keepdims=True)
            lights = np.clip((small - 146.0) / 109.0, 0.0, 1.0) * small
            sigma = max(1.5, min(lw, lh) / 105.0)
            bloom = cv2.GaussianBlur(lights, (0, 0), sigma)
            bloom2 = cv2.GaussianBlur(lights, (0, 0), sigma * 3.2)
            optical = cv2.resize(bloom * 0.72 + bloom2 * 0.28, (self.width, self.height), interpolation=cv2.INTER_CUBIC)
            if self.finish_bloom > 0:
                out += optical * self.finish_bloom
            if self.finish_halation > 0:
                grey = np.mean(cv2.resize(bloom2, (self.width, self.height), interpolation=cv2.INTER_CUBIC), axis=2, keepdims=True)
                warm = np.clip(self.energy * 0.55 + self.bright * 0.45, 0, 255).reshape(1, 1, 3) / 255.0
                out += grey * warm * self.finish_halation
            # Very light optical diffusion rounds digital edges without making
            # the frame soft; reserved for warm and pastel colour scripts.
            if self.finish_softness > 0:
                soft = cv2.GaussianBlur(out, (0, 0), max(0.6, min(self.width, self.height) * 0.0011))
                out = out * (1.0 - self.finish_softness) + soft * self.finish_softness
        grain = int(self.palette.get("grade", {}).get("grain", 3))
        if grain > 0:
            # Quarter-resolution monochrome grain looks photographic and costs a fraction of full-res noise.
            nh, nw = max(2, self.height // 3), max(2, self.width // 3)
            noise = self.rng.normal(0.0, grain * 0.55, (nh, nw, 1)).astype(np.float32)
            noise = cv2.resize(noise, (self.width, self.height), interpolation=cv2.INTER_LINEAR)[..., None]
            out += noise
        return np.clip(out, 0, 255).astype(np.uint8)

    def render_frame(self, idx: int) -> np.ndarray:
        out_t = idx / max(1, self.frames - 1)
        t = self._content_time(out_t)
        if self.beat_times:
            # Supplied-music path: pulses come from the tracked global beat map,
            # including its real intro offset and downbeat phase.
            global_t = float(self.shot.get("start", 0.0)) + out_t * float(self.shot["duration"])
            bi = bisect.bisect_right(self.beat_times, global_t) - 1
            if bi >= 0:
                last_beat = self.beat_times[bi]; next_beat = self.beat_times[bi + 1] if bi + 1 < len(self.beat_times) else last_beat + 60.0 / self.bpm
                energy = self.beat_energies[bi] if bi < len(self.beat_energies) else 0.65
                is_down = self.downbeat_confidence >= 0.35 and any(abs(last_beat - d) <= max(0.025, (next_beat - last_beat) * 0.12) for d in self.downbeats)
                age = max(0.0, global_t - last_beat)
            else:
                period = 60.0 / self.bpm; last_beat = self.beat_times[0] - period; next_beat = self.beat_times[0]; energy = 0.5; is_down = False; age = max(0.0, global_t - last_beat)
            self.beat_index = max(0, bi)
            period = max(0.12, next_beat - last_beat)
            self.beat_pulse = math.exp(-age / max(0.055, period * 0.19)) * (0.58 + 0.42 * clamp(energy, 0.0, 1.0)) * (1.0 if is_down else 0.52)
        else:
            beats = max(0.01, float(self.shot["duration"]) * self.bpm / 60.0)
            beat_pos = out_t * beats
            self.beat_index = int(math.floor(beat_pos))
            phase = beat_pos - self.beat_index
            # Downbeats receive a stronger accent, off-beats a quieter one.
            self.beat_pulse = math.exp(-phase * 5.2) * (1.0 if self.beat_index % 4 == 0 else 0.48)
        fn = getattr(self, f"_scene_{self.kind}", self._scene_chrome)
        frame = fn(t)
        frame = self._camera_frame(frame, out_t)
        for overlay in self.shot.get("overlays", []):
            frame = self._draw_overlay(frame, overlay, idx / self.fps)
        frame = self._finalize(frame)
        return self._transition_frame(frame, idx, out_t)

    def _camera_frame(self, frame: np.ndarray, t: float) -> np.ndarray:
        """Apply a restrained virtual camera shared by procedural scene types.

        Motion is applied before typography so titles stay optically stable.
        Small forced overscan avoids exposed edges during rotation or lateral
        travel; reflection borders cover the rare sub-pixel boundary.
        """
        motion = str(self.shot.get("motion", "") or "")
        t = clamp01(t)
        glide = float(CAMERA_GLIDE(t))
        zoom, dx, dy, angle = 1.0, 0.0, 0.0, 0.0
        if motion in ("slow_push", "push_in"):
            zoom = 1.012 + 0.045 * glide
        elif motion == "pull_out":
            zoom = 1.060 - 0.045 * glide
        elif motion == "lateral_track":
            zoom, dx = 1.045, (-0.018 + 0.036 * glide)
        elif motion == "orbit_sim":
            zoom = 1.050 + 0.012 * math.sin(math.pi * t)
            dx = -0.014 * math.cos(math.pi * t)
            angle = -0.85 + 1.70 * glide
        elif motion == "handheld_drift":
            zoom = 1.038
            dx, dy = 0.0045 * math.sin(t * 4.2 + 0.4), 0.0035 * math.sin(t * 3.1 + 0.8)
            angle = 0.22 * math.sin(t * 2.4)
        elif motion == "whip_settle":
            settle = (1.0 - float(EDITORIAL_OUT(t))) ** 3
            zoom, dx, angle = 1.070 - 0.025 * glide, 0.070 * settle * (-1 if self.seed % 2 else 1), 0.55 * settle
        elif motion == "scale_snap":
            zoom = 1.085 - 0.050 * float(overshoot_out(t, 0.025)) + 0.008 * math.sin(math.pi * t)
        elif motion == "mask_slide":
            zoom = 1.045
            dx = (-0.024 if self.seed % 2 else 0.024) * (1.0 - float(EDITORIAL_OUT(min(1.0, t * 1.8))))
        elif motion == "shake_snap":
            decay = (1.0 - t) ** 4
            zoom = 1.042 + 0.025 * decay
            dx, dy, angle = 0.008 * math.sin(t * 31) * decay, 0.005 * math.sin(t * 27) * decay, 0.30 * math.sin(t * 21) * decay
        elif motion == "macro_drift":
            zoom = 1.055 + 0.020 * glide
            dx, dy = -0.012 + 0.024 * glide, 0.006 * math.sin(t * math.pi)
        elif motion == "rack_focus_sim":
            zoom = 1.052 - 0.032 * glide
        elif motion == "ink_reveal":
            zoom = 1.025 + 0.025 * glide
            dx = 0.010 * glide
        elif motion == "float":
            zoom = 1.040 + 0.012 * math.sin(t * math.pi)
            dx, dy = 0.008 * math.sin(t * math.pi), 0.010 * math.cos(t * math.pi * 0.5)
        elif motion in ("speed_ramp",):
            zoom = 1.035 + 0.025 * math.sin(t * math.pi)
        if zoom <= 1.0 and dx == 0.0 and dy == 0.0 and angle == 0.0:
            return frame
        gain = self.camera_gain
        zoom = 1.0 + (zoom - 1.0) * gain
        dx *= gain; dy *= gain; angle *= gain
        W, H = self.width, self.height
        matrix = cv2.getRotationMatrix2D((W * 0.5, H * 0.5), angle, max(1.001, zoom))
        matrix[0, 2] += dx * W
        matrix[1, 2] += dy * H
        return cv2.warpAffine(frame, matrix, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)

    def _content_time(self, out_t: float) -> float:
        """Map editorial time to scene time using the planned speed curve.

        The curve is normalized to consume exactly the rendered shot. This makes
        procedural speed ramps real motion changes instead of decorative JSON.
        """
        curve = self.shot.get("speed_curve")
        if not isinstance(curve, list) or len(curve) < 2:
            return out_t
        try:
            knots = sorted((float(p[0]), max(0.05, float(p[1]))) for p in curve)
            grid = np.linspace(0.0, 1.0, 161, dtype=np.float32)
            speeds = np.interp(grid, [k[0] for k in knots], [k[1] for k in knots]).astype(np.float32)
            cum = np.concatenate([[0.0], np.cumsum((speeds[1:] + speeds[:-1]) * 0.5 * np.diff(grid))])
            cum /= max(float(cum[-1]), 1e-6)
            # cum(u) is the fraction of visual distance consumed by editorial
            # time u: slow early speed therefore advances scene time less.
            return float(np.interp(clamp(out_t, 0.0, 1.0), grid, cum))
        except Exception:
            return out_t

    def _transition_color(self, kind: str, incoming: bool = False) -> np.ndarray:
        if kind == "light_leak":
            return np.clip(self.energy * 0.55 + self.bright * 0.45, 0, 255)
        if kind == "ink_bleed":
            return self.bright.copy()
        if kind == "dip_color":
            return np.clip(self.bg1 * 0.62 + self.secondary * 0.32, 0, 255)
        if kind == "dissolve":
            return self.bg0.copy()
        if kind == "fade_out":
            return self.bg0 * 0.10
        return self.bright.copy()

    def _transition_frame(self, frame: np.ndarray, idx: int, out_t: float) -> np.ndarray:
        fade_like = {"dissolve", "dip_color", "light_leak", "ink_bleed"}
        # Incoming half of dip/fade-like transition: start on the shared colour
        # and resolve into the next shot. This preserves total duration because
        # both halves live inside their own shot's existing frame budget.
        if self.incoming_transition in fade_like and idx < max(2, self.frames // 8):
            k = idx / max(1, max(2, self.frames // 8) - 1)
            strength = (1.0 - _ease_out(k)) ** 1.35 * 0.94
            colour = self._transition_color(self.incoming_transition, True)
            frame = np.clip(frame.astype(np.float32) * (1 - strength) + colour.reshape(1, 1, 3) * strength, 0, 255).astype(np.uint8)
        transition = self.shot.get("transition_out", {}) or {}
        kind = str(transition.get("type", "hard"))
        remaining = (self.frames - 1 - idx) / max(1, self.fps)
        if kind in fade_like or kind == "fade_out":
            tail_sec = max(0.10, float(transition.get("duration", 0.28) or 0.28))
            if remaining <= tail_sec:
                k = 1.0 - remaining / tail_sec
                strength = _smooth(k) * (0.94 if kind != "fade_out" else 0.985)
                colour = self._transition_color(kind)
                frame = np.clip(frame.astype(np.float32) * (1 - strength) + colour.reshape(1, 1, 3) * strength, 0, 255).astype(np.uint8)
        elif kind == "flash" and remaining <= 0.062:
            k = 1.0 - remaining / 0.062
            strength = _smooth(k) * 0.78
            colour = np.clip(self.bright * 0.72 + self.energy * 0.28, 0, 255)
            frame = np.clip(frame.astype(np.float32) * (1 - strength) + colour.reshape(1, 1, 3) * strength, 0, 255).astype(np.uint8)
        elif kind == "whip" and remaining <= 0.086:
            k = 1.0 - remaining / 0.086
            kernel = int(3 + _smooth(k) * max(12, min(self.width, self.height) * 0.042))
            if kernel % 2 == 0: kernel += 1
            frame = cv2.blur(frame, (kernel, max(1, kernel // 6)))
        elif kind == "glitch_cut" and remaining <= 0.060:
            k = 1.0 - remaining / 0.060
            shift = int(max(2, self.width * 0.018 * k))
            out = frame.copy(); out[..., 0] = np.roll(out[..., 0], shift, axis=1); out[..., 2] = np.roll(out[..., 2], -shift // 2, axis=1)
            # Keep glitch confined to a few horizontal slices rather than the whole frame.
            band = out.shape[0] // 9; start = out.shape[0] // 2
            frame = frame.copy(); frame[start:start + band] = out[start:start + band]
        return frame

    # ---- individual visual systems -------------------------------------------------
    def _scene_streaks(self, t: float) -> np.ndarray:
        W, H = self.width, self.height
        base = self._dark_base()
        pulse = self.beat_pulse
        base = self._glow(base, 0.15 + 0.10 * math.sin(t * 2.1), 0.30, 0.50, 0.25, self.energy * (0.09 + 0.022 * pulse), 0.78)
        base = self._glow(base, 0.75, 0.58 - 0.06 * t, 0.60, 0.31, self.secondary * 0.205, 0.95)
        base = self._glow(base, 0.49, 0.53, 0.60, 0.07, self.bright * 0.085, 0.75)
        rng = np.random.default_rng(self.seed)
        direction = 1 if self.seed % 2 else -1
        core = np.zeros_like(base)
        # Three optical depths: fine distant reflections, medium painted light
        # and a few large foreground sweeps. Thickness, blur and velocity all
        # agree with depth, which reads as a photographed light field instead
        # of unrelated animated lines.
        layers = (("far", 22, 0.045, 0.15, 0.78, 1.55, 0.009), ("mid", 14, 0.10, 0.25, 0.62, 1.20, 0.017), ("near", 6, 0.20, 0.38, 0.46, 0.88, 0.030))
        optical = np.zeros_like(base, dtype=np.float32)
        for depth, (name, count, lmin, lmax, smin, smax, blur_factor) in enumerate(layers):
            layer_core = np.zeros_like(base); layer_glow = np.zeros_like(base)
            for k in range(count):
                phase = float(rng.random()); speed = smin + float(rng.random()) * (smax - smin)
                progress = (phase + t * speed) % 1.16 - 0.08
                length = W * (lmin + float(rng.random()) * (lmax - lmin)) * (1.0 + (0.13 * pulse if k % 4 == 0 else 0.04 * pulse))
                x0 = (-length + progress * (W + 2 * length)) if direction > 0 else (W + length - progress * (W + 2 * length))
                lane = 0.07 + 0.86 * ((k + float(rng.random()) * 0.7 + depth * 0.17) / count)
                y = H * lane + math.sin(t * 2.0 + k + depth) * H * 0.008
                slope = H * (float(rng.random()) - 0.48) * (0.045 + depth * 0.018) * direction
                thick = max(1, int((1 + rng.random() ** 2 * max(2, min(W, H) * (0.008 + depth * 0.006))))) if name != "near" else max(3, int(min(W, H) * (0.004 + rng.random() * 0.008)))
                if k == 0: color = self.support
                elif k % 6 == 0: color = self.energy
                elif k % 3 == 0: color = self.secondary
                else: color = self.bright
                strength = (0.42 + 0.18 * depth) + rng.random() * 0.22 + (0.11 * pulse if k % 4 == 0 else 0.035 * pulse)
                col = tuple(int(v) for v in color * strength)
                curve = direction * (rng.random() - 0.5) * H * (0.008 + depth * 0.008)
                pts = []
                for j in range(11):
                    s = j / 10.0
                    pts.append([int(x0 + length * s), int(y + slope * (s - 0.5) + curve * ((s - 0.5) ** 2 - 0.25))])
                arr = np.array(pts, np.int32).reshape((-1, 1, 2))
                cv2.polylines(layer_core, [arr], False, col, thick, cv2.LINE_AA)
                cv2.polylines(layer_glow, [arr], False, tuple(int(v) for v in color * (0.72 + 0.08 * depth)), max(thick + 2, thick * (4 + depth * 2)), cv2.LINE_AA)
            sigma = max(2.2, min(W, H) * blur_factor)
            layer_glow = cv2.GaussianBlur(layer_glow, (0, 0), sigma)
            optical += layer_glow.astype(np.float32) * (0.64 + depth * 0.08)
            core = cv2.add(core, layer_core)
        # One thin anamorphic flaw across the vanishing plane ties separate
        # light trails into a single optical event.
        hy = int(H * (0.505 + 0.035 * math.sin(t * math.pi)))
        flare = np.zeros_like(base)
        cv2.line(flare, (0, hy), (W, hy + int(H * 0.018)), tuple(int(v) for v in self.energy * 0.75), max(8, H // 140), cv2.LINE_AA)
        flare = cv2.GaussianBlur(flare, (0, 0), max(7.0, min(W, H) * 0.010))
        optical += flare.astype(np.float32) * 0.78
        cv2.line(core, (int(W * 0.04), hy), (int(W * 0.96), hy + int(H * 0.018)), tuple(int(v) for v in self.bright * 0.65), max(1, H // 720), cv2.LINE_AA)
        out = np.clip(base.astype(np.float32) + optical, 0, 255).astype(np.uint8)
        return cv2.addWeighted(out, 1.0, core, 0.86, 0)

    def _scene_horizon(self, t: float) -> np.ndarray:
        W, H = self.width, self.height
        hz = H * (0.55 - 0.025 * math.sin(math.pi * t))
        y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        sky_mix = np.clip(y[:, 0, :] / max(hz / H, 1e-3), 0, 1)
        top = self.bg0
        lower = self.bg1 * 0.55 + self.energy * 0.16
        arr = top.reshape(1, 1, 3) * (1 - sky_mix[:, :, None]) + lower.reshape(1, 1, 3) * sky_mix[:, :, None]
        arr = np.broadcast_to(arr, (H, W, 3)).astype(np.uint8).copy()
        road = np.clip(lower.reshape(1, 1, 3) * 0.38, 0, 255).astype(np.uint8)
        arr[int(hz):, :, :] = (road + self.bg0.reshape(1, 1, 3) * 0.55).astype(np.uint8)
        sun_x = 0.5 + 0.06 * math.sin(t * math.pi + self.seed % 5)
        sun_y = hz / H - 0.045
        arr = self._glow(arr, sun_x, sun_y, 0.42, 0.27 * W / H, self.energy * 0.55, 1.0)
        cx, cy, radius = int(W * sun_x), int(sun_y * H), int(min(W, H) * 0.19)
        disc = np.zeros_like(arr)
        cv2.circle(disc, (cx, cy), radius, tuple(int(v) for v in self.bright), -1, cv2.LINE_AA)
        # Vertical warm-to-accent gradient inside the sun.
        yy = np.arange(H, dtype=np.float32)[:, None]
        band = np.clip((yy - (cy - radius)) / max(1, 2 * radius), 0, 1)
        tint = self.bright.reshape(1, 1, 3) * (1 - band[..., None]) + self.energy.reshape(1, 1, 3) * band[..., None]
        mask = (cv2.circle(np.zeros((H, W), np.uint8), (cx, cy), radius, 255, -1) > 0)
        arr[mask] = cv2.addWeighted(arr, 0.28, np.broadcast_to(tint.astype(np.uint8), (H, W, 3)).copy(), 0.72, 0)[mask]
        # Classic horizontal cut bands in the lower half of the sun.
        for j in range(5):
            by = int(cy + radius * (0.10 + j * 0.17))
            cv2.rectangle(arr, (cx - radius - 4, by), (cx + radius + 4, by + max(3, int(radius * 0.055))), tuple(int(v) for v in (self.bg0 * 0.55 + self.energy * 0.14)), -1)
        overlay = np.zeros_like(arr)
        # Road trapezoid and perspective lane markings racing toward camera.
        pts = np.array([[int(W * 0.455), int(hz)], [int(W * 0.545), int(hz)], [int(W * 1.06), H], [int(-W * 0.06), H]], np.int32)
        road_col = tuple(int(v) for v in np.clip(self.bg0 * 0.78 + self.bg1 * 0.12, 0, 255))
        cv2.fillPoly(arr, [pts], road_col, cv2.LINE_AA)
        for side in (0.455, 0.545):
            end_x = -W * 0.05 if side < 0.5 else W * 1.05
            cv2.line(overlay, (int(W * side), int(hz)), (int(end_x), H), tuple(int(v) for v in self.energy * 0.95), max(2, W // 360), cv2.LINE_AA)
        for j in range(12):
            q = ((j / 12.0) + t * 0.72) % 1.0
            p1 = q ** 2.05
            p0 = max(0.0, q - 0.042) ** 2.05
            for lane in (-0.075, 0.0, 0.075):
                x_far, y_far = W * (0.5 + lane * 0.08), hz + (H - hz) * p0
                x_near, y_near = W * (0.5 + lane * 2.4), hz + (H - hz) * p1
                cv2.line(overlay, (int(x_far), int(y_far)), (int(x_near), int(y_near)), tuple(int(v) for v in self.secondary * (0.66 + 0.34 * q)), max(1, int(1 + q * W * 0.012)), cv2.LINE_AA)
        glow = cv2.GaussianBlur(overlay, (0, 0), max(4.0, min(W, H) * 0.012))
        return cv2.addWeighted(cv2.addWeighted(arr, 1.0, glow, 0.72, 0), 1.0, overlay, 0.82, 0)

    def _scene_road_grid(self, t: float) -> np.ndarray:
        W, H = self.width, self.height
        hz = H * 0.47
        base = self._dark_base()
        base = self._glow(base, 0.5, 0.47, 0.52, 0.18 * W / H, self.energy * 0.34, 1.0)
        lines = np.zeros_like(base)
        glow = np.zeros_like(base)
        vp = (int(W * 0.5 + math.sin(t * math.pi) * W * 0.035), int(hz))
        for i in range(-12, 13):
            end = (int(W * 0.5 + i * W / 9.0), H)
            cv2.line(lines, vp, end, tuple(int(v) for v in self.secondary * 0.84), max(1, W // 720), cv2.LINE_AA)
            cv2.line(glow, vp, end, tuple(int(v) for v in self.secondary * 0.7), max(3, W // 300), cv2.LINE_AA)
        for k in range(18):
            q = ((k / 18.0) + t * (0.65 + 0.10 * self.beat_pulse)) % 1.0
            yy = int(hz + (H - hz) * q ** 2.15)
            thick = max(1, int(1 + q * W * 0.011))
            col = self.energy if k % 3 == 0 else self.secondary
            cv2.line(lines, (0, yy), (W, yy), tuple(int(v) for v in col * (0.34 + 0.66 * q)), thick, cv2.LINE_AA)
            cv2.line(glow, (0, yy), (W, yy), tuple(int(v) for v in col * 0.6), thick * 4, cv2.LINE_AA)
        cv2.line(lines, (0, int(hz)), (W, int(hz)), tuple(int(v) for v in self.bright * 0.92), max(2, H // 500), cv2.LINE_AA)
        blurred = cv2.GaussianBlur(glow, (0, 0), max(5.0, W * 0.012))
        out = cv2.addWeighted(base, 1, blurred, 0.72, 0)
        return cv2.addWeighted(out, 1, lines, 0.86, 0)

    def _scene_gauge(self, t: float) -> np.ndarray:
        W, H = self.width, self.height
        base = self._dark_base()
        base = self._glow(base, 0.5 + 0.03 * math.sin(t * 5), 0.48, 0.42, 0.42 * W / H, self.energy * 0.20, 1.0)
        cx, cy = W // 2, int(H * 0.48)
        R = int(min(W, H) * 0.315)
        arc = np.zeros_like(base)
        glow = np.zeros_like(base)
        start, sweep = 145.0, 250.0
        cv2.ellipse(arc, (cx, cy), (R, R), 0, start, start + sweep, tuple(int(v) for v in self.bg1 * 1.4 + self.secondary * 0.14), max(8, R // 12), cv2.LINE_AA)
        value_progress = 0.14 + 0.80 * (0.5 - 0.5 * math.cos(math.pi * (0.12 + 0.88 * t)))
        col = tuple(int(v) for v in self.energy)
        cv2.ellipse(glow, (cx, cy), (R, R), 0, start, start + sweep * value_progress, col, max(12, R // 7) + int(R * 0.025 * self.beat_pulse), cv2.LINE_AA)
        cv2.ellipse(arc, (cx, cy), (R, R), 0, start, start + sweep * value_progress, col, max(5, R // 20), cv2.LINE_AA)
        cv2.ellipse(arc, (cx, cy), (int(R * 1.22), int(R * 1.22)), 0, start + 6, start + sweep - 6, tuple(int(v) for v in self.secondary * 0.34), max(1, R // 130), cv2.LINE_AA)
        for i in range(29):
            a = math.radians(start + sweep * i / 28.0)
            major = i % 4 == 0
            r1, r2 = R * 1.065, R * (1.145 if major else 1.115)
            p1, p2 = (int(cx + math.cos(a) * r1), int(cy + math.sin(a) * r1)), (int(cx + math.cos(a) * r2), int(cy + math.sin(a) * r2))
            tick_col = self.energy if i >= 25 else self.bright
            cv2.line(arc, p1, p2, tuple(int(v) for v in tick_col * (0.85 if major else 0.42)), max(2, R // 65 if major else R // 100), cv2.LINE_AA)
        angle = math.radians(start + sweep * value_progress)
        # The indicator reads as a precise outer instrument segment rather than
        # a clock hand crossing the hero number.
        inner = (int(cx + math.cos(angle) * R * 0.57), int(cy + math.sin(angle) * R * 0.57))
        tip = (int(cx + math.cos(angle) * R * 0.91), int(cy + math.sin(angle) * R * 0.91))
        cv2.line(glow, inner, tip, tuple(int(v) for v in self.bright * 0.95), max(6, R // 24), cv2.LINE_AA)
        cv2.line(arc, inner, tip, tuple(int(v) for v in self.bright), max(3, R // 58), cv2.LINE_AA)
        cv2.circle(arc, tip, max(5, R // 44), tuple(int(v) for v in self.energy), -1, cv2.LINE_AA)
        cv2.circle(arc, (cx, cy), max(8, R // 22), tuple(int(v) for v in self.energy * 0.9), max(2, R // 80), cv2.LINE_AA)
        cv2.circle(arc, (cx, cy), max(2, R // 65), tuple(int(v) for v in self.bright), -1, cv2.LINE_AA)
        blurred = cv2.GaussianBlur(glow, (0, 0), max(6, R * 0.045))
        out = cv2.addWeighted(base, 1, blurred, 0.9, 0)
        out = cv2.addWeighted(out, 1, arc, 0.94, 0)
        # Crisp instrument typography.
        pil = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB)).convert("RGB")
        draw = ImageDraw.Draw(pil)
        display = self.typography.get("display", "neo_grotesk")
        number = int(20 + 320 * value_progress)
        f_big = get_font(int(R * 0.72), display, False, 650)
        label_font = get_font(max(18, int(R * 0.10)), "neo_grotesk", False, 500)
        def centered(text: str, y: int, font: ImageFont.FreeTypeFont, fill: tuple[int, int, int], spacing: float = 0.0) -> None:
            box = draw.textbbox((0, 0), text, font=font)
            tw = box[2] - box[0]
            draw.text(((W - tw) / 2, y), text, font=font, fill=fill)
        centered(str(number), int(cy - R * 0.33), f_big, tuple(int(v) for v in self.bright[::-1]))
        centered("V E L O C I T Y   I N D E X", int(cy + R * 0.52), label_font, tuple(int(v) for v in self.secondary[::-1]))
        centered(f"{self.seed % 7 + 1:02d}  /  LIVE", int(cy - R * 1.16), label_font, tuple(int(v) for v in self.energy[::-1]))
        return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)

    def _chrome_field(self, t: float, quiet: bool = False) -> np.ndarray:
        # Half-resolution continuous field, bicubically enlarged: enough detail
        # for restrained specular ribbons while remaining fast on CPU.
        lw, lh = max(220, self.width // 2), max(260, self.height // 2)
        yy, xx = np.mgrid[0:lh, 0:lw].astype(np.float32)
        x = (xx / (lw - 1) - 0.5) * 2.0
        y = (yy / (lh - 1) - 0.5) * 2.0 * lh / lw
        phase = 2 * math.pi * (0.47 * t) + (self.seed % 17) * 0.23
        # A wide, slowly turning ribbon. The quartic profile gives a broad
        # reflective face with soft rolled edges, unlike a glowing Gaussian.
        center = 0.16 * np.sin(2.05 * x + phase) + 0.065 * np.sin(3.95 * x - 0.62 * phase) + 0.035 * np.cos(1.55 * y + 0.8 * phase)
        width = 0.34 + 0.040 * np.sin(1.7 * x - phase * 0.7 + 0.8)
        u = (y - center) / width
        ribbon = 0.5 * (1.0 - np.tanh((np.abs(u) - 1.05) / 0.070))
        # Reflected studio cards are computed on the ribbon's normal coordinate:
        # a dark negative fill, one broad softbox and several razor strip lights.
        # Hard bright/dark transitions are what make polished metal read as metal.
        v = x * 1.23 + u * 0.62 + 0.13 * np.sin(x * 2.3 + phase * 0.8)
        beams = np.zeros((lh, lw), np.float32)
        for centre_v, width_v, strength_v, drift in ((-1.55, 0.20, 0.46, 0.10), (-0.54, 0.072, 0.95, -0.15), (0.36, 0.24, 0.42, 0.12), (1.24, 0.085, 1.0, 0.18), (2.22, 0.15, 0.62, -0.10)):
            beams += strength_v * np.exp(-(((v - centre_v - drift * math.sin(phase + centre_v)) / width_v) ** 2))
        beams = np.clip(beams, 0.0, 1.35)
        body = ribbon * np.clip(1.0 - 0.16 * u * u, 0.64, 1.0)
        base = self.bg0.reshape(1, 1, 3) * np.ones((lh, lw, 1), np.float32)
        shade = self.bg1.reshape(1, 1, 3) * body[..., None] * (0.64 if quiet else 0.92)
        cool = self.secondary.reshape(1, 1, 3) * (body * (0.12 + 0.27 * beams))[..., None] * (0.36 if quiet else 0.62)
        spec = self.bright.reshape(1, 1, 3) * (ribbon * np.clip(beams, 0, 1) ** 1.45)[..., None] * (0.45 if quiet else 0.96 + 0.12 * self.beat_pulse)
        rim = self.energy.reshape(1, 1, 3) * (ribbon * np.exp(-((np.abs(u) - 0.93) / 0.060) ** 2) * 0.32)[..., None] * (0.30 if quiet else 0.72)
        # A second, dimmer ribbon behind the hero adds spatial depth without
        # turning into more clutter.
        u2 = (y + 0.58 - 0.14 * np.sin(1.6 * x - phase * 0.55 + 0.9)) / 0.19
        back = np.exp(-1.5 * np.abs(u2) ** 4) * (0.12 + 0.20 * (0.5 + 0.5 * np.cos(x * 4.0 + u2 * 2.4 - phase)) ** 5)
        rear = self.bg1.reshape(1, 1, 3) * back[..., None] * 0.65 + self.secondary.reshape(1, 1, 3) * back[..., None] * 0.11
        arr = np.clip(base + rear + shade + cool + spec + rim, 0, 255).astype(np.uint8)
        return cv2.resize(arr, (self.width, self.height), interpolation=cv2.INTER_CUBIC)

    def _scene_chrome(self, t: float) -> np.ndarray:
        frame = self._chrome_field(t, quiet=False)
        frame = self._glow(frame, 0.2 + 0.1 * t, 0.15, 0.34, 0.26, self.energy * 0.15, 1.0)
        return frame

    def _scene_black_velvet(self, t: float) -> np.ndarray:
        frame = self._chrome_field(t, quiet=True)
        # Velvet is the chrome field subdued almost into shadow.
        return cv2.convertScaleAbs(frame, alpha=0.56, beta=-1)

    def _dream_layers(self, t: float, mode: str) -> np.ndarray:
        lw, lh = max(96, self.width // 6), max(120, self.height // 6)
        yy, xx = np.mgrid[0:lh, 0:lw].astype(np.float32)
        x, y = xx / max(1, lw - 1), yy / max(1, lh - 1)
        top = self.bg0 * 0.72 + self.secondary * 0.12 + self.bright * 0.06
        bottom = self.bg1 * 0.62 + self.energy * 0.13 + self.bright * 0.15
        arr = top.reshape(1, 1, 3) * (1 - y[..., None]) + bottom.reshape(1, 1, 3) * y[..., None]
        arr = np.broadcast_to(arr, (lh, lw, 3)).copy()
        rng = np.random.default_rng(self.seed)
        colors = [self.energy, self.secondary, self.bright, self.support]
        count = 11 if mode != "bokeh" else 20
        for k in range(count):
            cx = 0.5 + 0.48 * math.sin(t * (1.2 + rng.random()) + rng.random() * 6.28)
            cy = 0.5 + 0.46 * math.cos(t * (0.7 + rng.random() * 0.5) + rng.random() * 6.28)
            radius = 0.10 + rng.random() * (0.26 if mode != "bokeh" else 0.10)
            color = colors[k % len(colors)]
            dist = ((x - cx) / radius) ** 2 + ((y - cy) / (radius * 1.25)) ** 2
            blob = np.exp(-dist * 1.8)
            if mode == "bokeh":
                rr = np.sqrt(dist)
                disc = np.clip((1.0 - rr) * 6.0, 0, 1)
                rim = np.exp(-((rr - 0.86) / 0.10) ** 2)
                blob = disc * (0.38 + 0.34 * np.clip(1.0 - rr, 0, 1) + 0.30 * rim)
            arr += blob[..., None] * color.reshape(1, 1, 3) * (0.205 if mode != "bokeh" else 0.18)
        if mode == "leak":
            angle = 0.55 + 0.15 * math.sin(t * math.pi)
            band_pos = x * math.cos(angle) + y * math.sin(angle)
            diff = band_pos - (0.16 + 0.8 * t)
            leak = np.exp(-(diff / 0.16) ** 2) * 0.68 + np.exp(-(diff / 0.036) ** 2) * 0.36
            arr += leak[..., None] * (self.energy * 0.72 + self.bright * 0.30).reshape(1, 1, 3)
            shaft = np.exp(-((diff + 0.04) / 0.018) ** 2) * np.clip((y - 0.08) / 0.92, 0, 1)
            arr += shaft[..., None] * self.support.reshape(1, 1, 3) * 0.14
        arr = np.clip(arr, 0, 255).astype(np.uint8)
        full = cv2.resize(arr, (self.width, self.height), interpolation=cv2.INTER_CUBIC)
        # Optical diffusion is what separates a soft film frame from a plain gradient.
        blur = cv2.GaussianBlur(full, (0, 0), max(10.0, min(self.width, self.height) * 0.018))
        return cv2.addWeighted(full, 0.72, blur, 0.28, 0)

    def _scene_film_bloom(self, t: float) -> np.ndarray:
        return self._dream_layers(t, "bloom")

    def _scene_bokeh(self, t: float) -> np.ndarray:
        return self._dream_layers(t, "bokeh")

    def _scene_light_leak(self, t: float) -> np.ndarray:
        return self._dream_layers(t, "leak")

    def _scene_rain_glass(self, t: float) -> np.ndarray:
        """Night rain on glass: defocused practicals behind refractive droplets."""
        W, H = self.width, self.height
        base = self._dark_base()
        rng = np.random.default_rng(self.seed + 51)
        # Cool/warm city practicals sit far behind the glass and never resolve.
        for k in range(9):
            px = .12 + .76 * float(rng.random()); py = .16 + .62 * float(rng.random())
            color = self.energy if k % 3 == 0 else (self.secondary if k % 2 else self.support)
            base = self._glow(base, px + .018 * math.sin(t * 1.3 + k), py, .11 + .12 * float(rng.random()), .075 + .08 * float(rng.random()), color * (.22 + .08 * (k % 2)), .9)
        # Colour-full soft background, then glass darkens the gaps between drops.
        far = cv2.GaussianBlur(base, (0, 0), max(3.0, min(W, H) * .006))
        base = cv2.addWeighted(base, .62, far, .38, 0)
        wet = np.zeros_like(base); glint = np.zeros_like(base)
        for k in range(52):
            x = .04 + .92 * float(rng.random()); phase = float(rng.random()); speed = .18 + .34 * float(rng.random()); q = (phase + t * speed) % 1.16 - .08
            y = H * q; trail = H * (.025 + .12 * float(rng.random())); wobble = math.sin(y / max(1.0, H) * 14 + k) * W * .006
            thick = max(1, int(min(W, H) * (.0012 + float(rng.random()) * .0032))); col = self.secondary if k % 4 else self.bright
            pts = []
            for j in range(8):
                s = j / 7.0; pts.append([int(x * W + wobble * s + math.sin(s * 7 + k) * W * .003), int(y - trail * (1 - s))])
            arr = np.array(pts, np.int32).reshape((-1, 1, 2)); cv2.polylines(wet, [arr], False, tuple(int(v) for v in col * .42), thick, cv2.LINE_AA); cv2.circle(glint, (int(pts[-1][0]), int(pts[-1][1])), max(1, thick + 1), tuple(int(v) for v in self.bright * .78), -1, cv2.LINE_AA)
        wet_blur = cv2.GaussianBlur(wet, (0, 0), max(1.0, min(W, H) * .0018)); glint_blur = cv2.GaussianBlur(glint, (0, 0), max(1.5, min(W, H) * .004))
        out = cv2.addWeighted(base, .82, wet_blur, .60, 0); out = cv2.addWeighted(out, 1.0, glint, .85, 0); return cv2.addWeighted(out, 1.0, glint_blur, .35, 0)

    def _scene_silk_aurora(self, t: float) -> np.ndarray:
        """Long translucent ribbons that behave like backlit silk in slow wind."""
        W, H = self.width, self.height; lw, lh = max(180, W // 4), max(240, H // 4); yy, xx = np.mgrid[0:lh, 0:lw].astype(np.float32)
        x = xx / max(1, lw - 1); y = yy / max(1, lh - 1); phase = 2 * math.pi * t * .42 + self.seed * .17
        arr = self.bg0.reshape(1, 1, 3) * (1 - y[..., None] * .54) + self.bg1.reshape(1, 1, 3) * (y[..., None] * .54)
        colors = [self.support, self.energy, self.bright, self.secondary, self.primary if hasattr(self, 'primary') else self.secondary]
        for k in range(6):
            base_y = .14 + k * .145; freq = 2.1 + k * .31; center = base_y + (.075 + .018 * k) * np.sin(freq * x * math.pi * 2 + phase * (1 + .11 * k) + k * .9) + .035 * np.sin((3.4 + k * .2) * x * 2 * math.pi - phase * .7); width = .022 + .018 * (1 + math.sin(phase + k) ** 2); d = (y - center) / width; band = np.exp(-d * d); crest = np.exp(-((d + .23) / .22) ** 2); weave = .68 + .32 * np.sin(x * 24 * math.pi + phase * 1.6 + k); col = colors[k % len(colors)]; arr += band[..., None] * col.reshape(1, 1, 3) * (.25 * weave[..., None]) + crest[..., None] * self.bright.reshape(1, 1, 3) * (.12 * weave[..., None]); arr += np.exp(-d * d * .18)[..., None] * self.secondary.reshape(1, 1, 3) * .06
        out = cv2.resize(np.clip(arr, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_CUBIC); soft = cv2.GaussianBlur(out, (0, 0), max(2.0, min(W, H) * .005)); return cv2.addWeighted(out, .84, soft, .16, 0)

    def _scene_glass_prism(self, t: float) -> np.ndarray:
        """Dispersive caustics moving through three abstract glass bodies."""
        W, H = self.width, self.height; lw, lh = max(180, W // 3), max(240, H // 3); yy, xx = np.mgrid[0:lh, 0:lw].astype(np.float32); x = xx / max(1, lw - 1); y = yy / max(1, lh - 1); phase = 2 * math.pi * t * .46 + self.seed * .13; arr = np.broadcast_to(self.bg0.reshape(1, 1, 3), (lh, lw, 3)).astype(np.float32).copy()
        palette = [self.secondary, self.energy, self.bright]
        for k in range(4):
            cx = .50 + .30 * math.sin(phase * (.7 + .09 * k) + k * 1.8 + .7); cy = .50 + .24 * math.cos(phase * (.55 + .06 * k) + k * 1.2); ang = -.65 + k * .43 + .16 * math.sin(phase * .6 + k); ca, sa = math.cos(ang), math.sin(ang); u = (x - cx) * ca + (y - cy) * sa; v = -(x - cx) * sa + (y - cy) * ca; spot = np.exp(-((u / (.17 + .025 * k)) ** 2 + (v / (.06 + .012 * k)) ** 2) * 1.6); base_col = palette[k % len(palette)].reshape(3)
            for ch, shift in enumerate((-.24, -.07, .19)):
                wave = np.sin(u * (36 + 5 * k) + v * 13 + phase * (1.3 + .12 * k) + shift * 6 + k); band = np.clip((wave - .05) / .95, 0, 1) ** 3.2; other = palette[(k + ch + 1) % len(palette)].reshape(3); arr[..., ch] += spot * band * (base_col[ch] * .75 + other[ch] * .32)
            rim = np.exp(-((np.sqrt((u / .18) ** 2 + (v / .07) ** 2) - .88) / .09) ** 2); arr += rim[..., None] * base_col.reshape(1, 1, 3) * .15
        out = cv2.resize(np.clip(arr, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_CUBIC); return cv2.GaussianBlur(out, (0, 0), max(.7, min(W, H) * .0012))

    def _scene_topographic(self, t: float) -> np.ndarray:
        """A living contour map: precise isolines over a slowly warping field."""
        W, H = self.width, self.height; lw, lh = max(180, W // 3), max(240, H // 3); yy, xx = np.mgrid[0:lh, 0:lw].astype(np.float32); x = xx / max(1, lw - 1) * 2 - 1; y = yy / max(1, lh - 1) * 2 - 1; phase = 2 * math.pi * t * .38 + self.seed * .11
        field = np.sin(3.0 * x + phase * .7) * np.cos(3.7 * y - phase * .5) + .52 * np.sin(4.8 * (x * .62 + y * .42) - phase * .85) + .30 * np.cos((x * x + y * y) * 4.4 - phase * .5)
        base = self.bg0.reshape(1, 1, 3) * (1 - .42 * (y[..., None] * .5 + .5)) + self.bg1.reshape(1, 1, 3) * (.42 * (y[..., None] * .5 + .5)); line = np.exp(-((np.sin(field * 8.2 + phase * .35)) / .115) ** 2); ridge = line ** 2.4; height = np.clip((field + 1.8) / 3.6, 0, 1); primary = self.secondary.reshape(1, 1, 3) * (line * (.22 + .35 * height))[..., None]; accent = self.energy.reshape(1, 1, 3) * (ridge * height ** 1.8)[..., None] * (.58 + .18 * self.beat_pulse); hot = self.bright.reshape(1, 1, 3) * ((ridge ** 4) * np.clip((height - .62) * 3.0, 0, 1))[..., None] * .65; arr = np.clip(base + primary + accent + hot, 0, 255).astype(np.uint8); out = cv2.resize(arr, (W, H), interpolation=cv2.INTER_CUBIC); glow = cv2.GaussianBlur(out, (0, 0), max(3.0, min(W, H) * .009)); return cv2.addWeighted(out, .90, glow, .16, 0)

    def _scene_luxe_arc(self, t: float) -> np.ndarray:
        """Quiet architectural light: a cropped satin disc and concentric rim arcs."""
        W, H = self.width, self.height; base = self._dark_base(); phase = math.pi * t; base = self._glow(base, .72 + .05 * math.sin(phase), .47, .50, .36 * W / H, self.energy * .13, .9); disc = np.zeros_like(base); glow = np.zeros_like(base); cx = int(W * (.68 - .06 * t)); cy = int(H * .53); R = int(min(W, H) * .31)
        cv2.circle(disc, (cx, cy), R, tuple(int(v) for v in (self.bg1 * 1.35 + self.secondary * .10)), -1, cv2.LINE_AA)
        # Satin face gradient is masked to the disc, with no fuzzy blob outline.
        yy = np.arange(H, dtype=np.float32)[:, None]; band = np.clip((yy - (cy - R)) / max(1, 2 * R), 0, 1); tint = self.bg1.reshape(1, 1, 3) * (1 - band[..., None]) + (self.secondary * .34 + self.energy * .08).reshape(1, 1, 3) * band[..., None]; mask = cv2.circle(np.zeros((H, W), np.uint8), (cx, cy), R, 255, -1) > 0; disc[mask] = np.clip(np.broadcast_to(tint, (H, W, 3))[mask] * .80, 0, 255).astype(np.uint8)
        for k in range(6):
            rr = int(R * (1.08 + k * .13)); a0 = -156 + k * 3 + 8 * math.sin(phase + k * .4); a1 = 38 + k * 4 + 14 * math.sin(phase * .8 + k); col = self.bright if k == 0 else (self.energy if k < 3 else self.secondary); thick = max(1, int(min(W, H) * (.006 if k == 0 else .0022))); cv2.ellipse(disc, (cx, cy), (rr, rr), 0, a0, a1, tuple(int(v) for v in col * (.86 if k == 0 else .42 - .04 * k)), thick, cv2.LINE_AA); cv2.ellipse(glow, (cx, cy), (rr, rr), 0, a0, a1, tuple(int(v) for v in (self.energy if k == 0 else self.secondary) * .56), thick * (4 if k == 0 else 2), cv2.LINE_AA)
        blurred = cv2.GaussianBlur(glow, (0, 0), max(8.0, min(W, H) * .018)); out = cv2.addWeighted(base, 1, blurred, .78, 0); return cv2.addWeighted(out, 1, disc, .94, 0)

    def _scene_paper_ink(self, t: float) -> np.ndarray:
        lw, lh = max(160, self.width // 4), max(220, self.height // 4)
        yy, xx = np.mgrid[0:lh, 0:lw].astype(np.float32)
        x, y = xx / max(1, lw - 1), yy / max(1, lh - 1)
        rng = np.random.default_rng(self.seed + 701)
        raw_noise = rng.normal(0.0, 1.0, (lh, lw)).astype(np.float32)
        coarse = cv2.GaussianBlur(raw_noise, (0, 0), max(3.0, lw * 0.035)); coarse /= max(1e-4, float(coarse.std()))
        fine = cv2.GaussianBlur(raw_noise, (0, 0), max(0.8, lw * 0.006)); fine /= max(1e-4, float(fine.std()))
        paper = self.bright.copy()
        # Warm, fibrous illumination rather than flat #fff.
        arr = np.broadcast_to(paper.reshape(1, 1, 3) * (0.91 + 0.07 * (1 - y[..., None])) + self.secondary * (0.03 * (1 - y[..., None])), (lh, lw, 3)).copy()
        arr += (coarse * 1.7 + fine * 0.85)[..., None]
        wash = np.zeros((lh, lw), np.float32)
        for k in range(6):
            cx = 0.15 + 0.72 * ((k * 0.618 + t * (0.08 + k * 0.008)) % 1.0)
            cy = 0.16 + 0.70 * ((k * 0.37 + 0.11 + t * 0.035) % 1.0)
            rx = 0.16 + 0.12 * math.sin(k * 2.1 + t * 1.2) ** 2
            ry = rx * (0.6 + 0.55 * abs(math.sin(k + self.seed)))
            g = np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2) * 1.45)
            wash = np.maximum(wash, g * (0.36 + 0.1 * (k % 3)))
        # Pigment blooms irregularly through a noisy paper boundary. Soft inner
        # density plus darker granulating edges create a watercolour/ink wash
        # rather than a stack of blurred circles.
        field = wash + coarse * 0.078 + fine * 0.030
        granules = np.clip(0.72 + fine * 0.20 + coarse * 0.16, 0.42, 1.0)
        # A loaded brush sweep with separate bristles carries the movement.
        sweep_y = 0.32 + 0.36 * t
        curve = sweep_y + 0.074 * np.sin(x * 6.2 + t * 1.8 + self.seed) + 0.018 * coarse
        dy = y - curve
        brush = np.exp(-(dy / (0.028 + 0.010 * (1 - t))) ** 2)
        bristle = 0.64 + 0.36 * np.sin(dy * lh * 0.78 + fine * 0.42)
        brush *= bristle * (0.34 + 0.66 * np.clip(np.sin(np.clip(x, 0, 1) * math.pi), 0, 1) ** 0.55)
        pigment = np.clip(np.clip(wash + coarse * 0.078 + fine * 0.030 - 0.205, 0, 1) / 0.33, 0, 1) ** 1.42
        ink = np.clip(np.maximum(pigment * granules * 0.89, brush * 0.72), 0, 0.92)
        arr = arr * (1 - ink[..., None] * 0.955) + self.bg0.reshape(1, 1, 3) * (ink[..., None] * 0.955)
        # One cinnabar seal; small, confident, never decorative clutter.
        seal_x, seal_y = int(lw * 0.79), int(lh * 0.20)
        cv2.circle(arr, (seal_x, seal_y), max(6, int(lw * 0.030)), tuple(float(v) for v in self.energy), -1, cv2.LINE_AA)
        full = cv2.resize(np.clip(arr, 0, 255).astype(np.uint8), (self.width, self.height), interpolation=cv2.INTER_CUBIC)
        blur = cv2.GaussianBlur(full, (0, 0), max(2.0, min(self.width, self.height) * 0.004))
        return cv2.addWeighted(full, 0.86, blur, 0.14, 0)

    def _flat_base(self) -> np.ndarray:
        if self.light_mode:
            col = tuple(int(v) for v in self.bright)
            base = np.full((self.height, self.width, 3), col, dtype=np.uint8)
            # Warm edge falloff keeps paper from looking digital.
            tint = (self.secondary * 0.12).astype(np.int16)
            base = cv2.subtract(base, cv2.merge([tint[0] * self.r2, tint[1] * self.r2, tint[2] * self.r2]).astype(np.uint8))
            return base
        return self._dark_base()

    def _scene_type_burst(self, t: float) -> np.ndarray:
        W, H = self.width, self.height
        base = self._flat_base()
        vocab = {
            "automotive": ["SPEED", "LIGHT", "NIGHT", "DRIVE", "PULSE", "NOISE"],
            "emotional": ["STILL", "SOFT", "BREATHE", "ALMOST", "HOME", "DREAM"],
            "flex": ["MOVE", "FORM", "TYPE", "SHIFT", "PULSE", "NOW"],
            "brand": ["LESS", "PURE", "CRAFT", "TRUE", "MADE", "NEW"],
        }
        family = self.style.get("mood", "kinetic")
        # Mood names differ from family buckets; infer from style's visual grammar via palette/typography instead.
        family_key = "flex" if self.typography.get("display") == "neo_grotesk" else ("emotional" if self.typography.get("display") == "editorial_serif" else "automotive")
        if self.style.get("mood") in ("sleek",):
            family_key = "brand"
        words = vocab[family_key]
        word = words[self.seed % len(words)]
        pil = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB)).convert("RGBA")
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        display = self.typography.get("display", "neo_grotesk")
        ink = self.bg0 if self.light_mode else self.bright
        accent = self.energy if self.light_mode else self.energy
        color = tuple(int(v) for v in ink[::-1])
        accent_color = tuple(int(v) for v in accent[::-1])
        # Oversized ghost word gives depth; active word snaps across its baseline.
        f_ghost = get_font(int(min(W, H) * 0.34), display, False, 800)
        ghost_text = words[(self.seed + 3) % len(words)]
        box = draw.textbbox((0, 0), ghost_text, font=f_ghost)
        ghost_dir = 1 if self.seed % 2 else -1
        gx = int(W * 0.5 - (box[2] - box[0]) / 2 + ghost_dir * (t - 0.5) * W * 0.055)
        gy = int(H * 0.34 - (box[3] - box[1]) / 2 - (t - 0.5) * H * 0.012)
        draw.text((gx, gy), ghost_text, font=f_ghost, fill=color + (24 if not self.light_mode else 20,), stroke_width=max(2, int(min(W, H) * 0.002)), stroke_fill=color + (60,))
        active_size = int(min(W, H) * (0.205 if self.shot.get("overlays") else 0.285))
        f = get_font(active_size, display, False, 800)
        box = draw.textbbox((0, 0), word, font=f)
        tw, th = box[2] - box[0], box[3] - box[1]
        # Serif display faces can be much wider than condensed automotive type.
        # Fit the active word inside the trim; only the ghost word may bleed.
        if tw > W * 0.88:
            active_size = max(20, int(active_size * W * 0.88 / max(1, tw)))
            f = get_font(active_size, display, False, 800)
            box = draw.textbbox((0, 0), word, font=f)
            tw, th = box[2] - box[0], box[3] - box[1]
        ease = float(EDITORIAL_OUT(min(1.0, t / 0.50)))
        direction = -1 if self.seed % 2 else 1
        rest_tracking = (-active_size * (0.018 if display == "condensed_bold" else (0.025 if display == "editorial_serif" else 0.0)))
        tracking = rest_tracking + (1.0 - ease) * active_size * 0.085
        char_widths = [draw.textlength(ch, font=f) for ch in word]
        total_word = sum(char_widths) + tracking * max(0, len(word) - 1)
        # The line travels in from the trim while its letters contract into a
        # tight editorial lockup. A slow parallax drift keeps the held word live.
        x = int(W / 2 - total_word / 2 + direction * (1 - ease) * W * 0.78 + direction * math.sin(t * math.pi) * W * 0.012)
        y = int(H * 0.49 - th / 2)
        def draw_tracked(px: int, py: int, fill: tuple[int, int, int, int]) -> None:
            cx = float(px)
            for ch, cw in zip(word, char_widths):
                draw.text((cx, py), ch, font=f, fill=fill); cx += cw + tracking
        draw_tracked(x + max(4, W // 240), y + max(5, H // 360), (int(self.bg0[2]), int(self.bg0[1]), int(self.bg0[0]), 150))
        draw_tracked(x, y, color + (245,))
        # Underline or dot is driven by the same timeline, a tiny kinetic punctuation mark.
        bar_w = int(total_word * (0.16 + 0.70 * ease))
        bar_h = max(5, int(H * (0.008 + 0.006 * self.beat_pulse)))
        bx = int(W / 2 - bar_w / 2)
        by = int(H * 0.645)
        draw.rectangle((bx, by, bx + bar_w, by + bar_h), fill=accent_color + (240,))
        small = get_font(max(20, int(min(W, H) * 0.027)), "neo_grotesk", False, 600)
        meta = f"{self.seed % 9 + 1:02d}   /   {self.style.get('en', 'MOTION').upper()}"
        meta_alpha = int(205 * float(EMPHASIZED_STANDARD(clamp01(t / 0.28))))
        draw.text((int(W * 0.085), int(H * 0.12)), meta, font=small, fill=color + (meta_alpha,))
        pil = Image.alpha_composite(pil, layer).convert("RGB")
        return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)

    def _scene_swiss_grid(self, t: float) -> np.ndarray:
        W, H = self.width, self.height
        base = self._flat_base()
        ink = self.bg0 if self.light_mode else self.bright
        accent = self.energy if self.light_mode else self.secondary
        ink_tuple = tuple(int(v) for v in ink)
        accent_tuple = tuple(int(v) for v in accent)
        lines = base.copy()
        # The grid is visible but subordinate; geometry supplies the movement.
        grid_col = tuple(int(v) for v in (ink * 0.55 + base[0, 0] * 0.45))
        for i in range(1, 6):
            x = int(W * i / 6)
            cv2.line(lines, (x, int(H * 0.075)), (x, int(H * 0.925)), grid_col, max(1, W // 900), cv2.LINE_AA)
        for j in range(1, 10):
            y = int(H * j / 10)
            cv2.line(lines, (int(W * 0.075), y), (int(W * 0.925), y), grid_col, max(1, W // 900), cv2.LINE_AA)
        # The grid stays still as a grammar. Three large forms enter with
        # different curves and delays, so the composition feels choreographed
        # rather than uniformly interpolated.
        enter_circle = float(EDITORIAL_OUT(clamp01((t - 0.02) / 0.40)))
        circle_spring = spring_out(clamp01((t - 0.02) / 0.46), damping=7.4, cycles=1.02, amplitude=0.65)
        cx = int(W * (0.72 - 0.31 * enter_circle))
        cy = int(H * (0.32 + 0.26 * enter_circle))
        r = int(min(W, H) * 0.20 * (0.80 + 0.20 * circle_spring))
        cv2.circle(lines, (cx, cy), r, accent_tuple, -1, cv2.LINE_AA)
        enter_block = float(EDITORIAL_OUT(clamp01((t - 0.08) / 0.36)))
        x0, y0 = int(W * (0.065 + 0.065 * enter_block)), int(H * (0.79 - 0.22 * enter_block))
        cv2.rectangle(lines, (x0, y0), (x0 + int(W * 0.32), y0 + int(H * 0.17)), ink_tuple, -1)
        enter_bar = overshoot_out(clamp01((t - 0.15) / 0.30), amount=0.035, attack=0.72)
        bar_w = max(2, int(W * 0.28 * (0.10 + 0.90 * min(1.03, enter_bar))))
        bar_x, bar_y = int(W * 0.58), int(H * 0.68)
        cv2.rectangle(lines, (bar_x, bar_y), (bar_x + bar_w, bar_y + int(H * 0.055)), accent_tuple, -1)
        pil = Image.fromarray(cv2.cvtColor(lines, cv2.COLOR_BGR2RGB)).convert("RGB")
        draw = ImageDraw.Draw(pil)
        display = self.typography.get("display", "neo_grotesk")
        big = get_font(int(min(W, H) * 0.18), display, False, 750)
        small = get_font(max(20, int(min(W, H) * 0.027)), "neo_grotesk", False, 650)
        ink_rgb = tuple(int(v) for v in ink[::-1])
        draw.text((int(W * 0.095), int(H * 0.105)), f"{self.seed % 12 + 1:02d}", font=big, fill=ink_rgb)
        draw.text((int(W * 0.10), int(H * 0.89)), "FORM  /  SYSTEM  /  RHYTHM", font=small, fill=ink_rgb)
        # Right-aligned issue label.
        meta = "KINETIC STUDY"
        box = draw.textbbox((0, 0), meta, font=small)
        draw.text((int(W * 0.905 - (box[2] - box[0])), int(H * 0.105)), meta, font=small, fill=ink_rgb)
        return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)

    def _scene_black_gold_lines(self, t: float) -> np.ndarray:
        W, H = self.width, self.height
        base = self._dark_base()
        base = self._glow(base, 0.52 + 0.08 * math.sin(t * math.pi), 0.72, 0.58, 0.24 * W / H, self.energy * 0.23, 1.0)
        lines = np.zeros_like(base)
        glow = np.zeros_like(base)
        for k in range(6):
            pts = []
            for j in range(90):
                s = j / 89.0
                x = W * (0.05 + 0.90 * s)
                if k == 0:
                    y = H * (0.50 + 0.18 * math.sin(s * math.pi * 1.55 - 0.3 + t * math.pi * 0.74) * math.sin(s * math.pi))
                else:
                    y = H * (0.28 + k * 0.080 + (0.065 + 0.018 * (k % 3)) * math.sin(s * math.pi * (1.0 + k * 0.21) + t * math.pi * 0.62 + k * 0.8) * math.sin(s * math.pi))
                pts.append([int(x), int(y)])
            arr = np.array(pts, np.int32).reshape((-1, 1, 2))
            if k == 0:
                col, strength, thickness = self.energy, 0.88 + 0.10 * self.beat_pulse, max(2, W // 420)
                cv2.polylines(glow, [arr], False, tuple(int(v) for v in self.energy * 0.72), max(5, W // 230), cv2.LINE_AA)
            else:
                col, strength, thickness = self.secondary, 0.20 + 0.065 * k, max(1, W // 860)
                cv2.polylines(glow, [arr], False, tuple(int(v) for v in self.energy * 0.24), max(2, W // 480), cv2.LINE_AA)
            cv2.polylines(lines, [arr], False, tuple(int(v) for v in col * strength), thickness, cv2.LINE_AA)
        rng = np.random.default_rng(self.seed)
        for _ in range(18):
            px, py = int(rng.random() * W), int(rng.random() * H)
            tw = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(t * 9 + rng.random() * 6.28))
            cv2.circle(lines, (px, py), max(1, int(W / 680)), tuple(int(v * tw * 0.72) for v in self.support), -1, cv2.LINE_AA)
        blurred = cv2.GaussianBlur(glow, (0, 0), max(7.0, W * 0.012))
        out = cv2.addWeighted(base, 1.0, blurred, 0.72, 0)
        return cv2.addWeighted(out, 1.0, lines, 0.90, 0)

    # ---- typography overlay ---------------------------------------------------------
    def _split_lines(self, draw: ImageDraw.ImageDraw, text: str, font_kind: str, size: int, max_w: int) -> list[str]:
        raw = text.replace("|", "\n").replace(" / ", "\n").replace("／", "\n")
        if "\n" in raw:
            return [line.strip() for line in raw.splitlines() if line.strip()]
        font = get_font(size, font_kind, bool(any(ord(c) > 0x2E7F for c in text)), 750)
        if draw.textlength(text, font=font) <= max_w:
            return [text]
        if any(ord(c) > 0x2E7F for c in text) and len(text) > 6:
            mid = math.ceil(len(text) / 2)
            return [text[:mid], text[mid:]]
        words = text.split()
        if len(words) > 1:
            lines: list[str] = []
            current: list[str] = []
            for word in words:
                trial = " ".join(current + [word])
                if current and draw.textlength(trial, font=font) > max_w:
                    lines.append(" ".join(current)); current = [word]
                else:
                    current.append(word)
            if current:
                lines.append(" ".join(current))
            return lines
        return [text]

    def _draw_overlay(self, frame: np.ndarray, overlay: dict[str, Any], local_t: float) -> np.ndarray:
        start, end = float(overlay.get("start", 0.0)), float(overlay.get("end", self.shot["duration"]))
        if local_t < start or local_t > end:
            return frame
        dur = max(1e-3, end - start)
        age = max(0.0, local_t - start)
        p = age / dur
        anim = overlay.get("animation", "fade")
        style = overlay.get("style", "hero")
        W, H = self.width, self.height
        display = self.typography.get("display", "neo_grotesk")
        cjk = any(ord(c) > 0x2E7F for c in str(overlay.get("text", "")))
        base_size = {"hero": 0.160, "statement": 0.112, "eyebrow": 0.054}.get(style, 0.12)
        base_px = max(28, int(min(W, H) * base_size))
        size = base_px
        max_w = int(W * (0.86 if style != "statement" else 0.78))
        probe_draw = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        lines = self._split_lines(probe_draw, str(overlay.get("text", "")), display, size, max_w)
        font = get_font(size, display, cjk, 780 if style == "hero" else 650)
        widest = max((probe_draw.textlength(line, font=font) for line in lines), default=0)
        if widest > max_w and widest > 0:
            size = max(18, int(size * max_w / widest)); font = get_font(size, display, cjk, 780 if style == "hero" else 650)
            widest = max((probe_draw.textlength(line, font=font) for line in lines), default=0)
        line_gap = int(size * (0.105 if display == "condensed_bold" and style == "hero" else (0.16 if display == "condensed_bold" else 0.20)))
        boxes = [probe_draw.textbbox((0, 0), line, font=font) for line in lines]
        heights = [max(1, b[3] - b[1]) for b in boxes]
        total_h = sum(heights) + line_gap * max(0, len(lines) - 1)
        if self.light_mode:
            ink = tuple(int(v) for v in self.bg0[::-1])
            accent = tuple(int(v) for v in self.energy[::-1])
        else:
            ink = tuple(int(v) for v in self.bright[::-1])
            accent = tuple(int(v) for v in (self.energy if self.energy is not self.bright else self.secondary)[::-1])
        pos = overlay.get("position", "center")
        if pos == "upper_center": cy = H * 0.292
        elif pos == "lower_center": cy = H * (0.695 if self.height >= self.width else 0.735)
        else: cy = H * 0.505

        # Exit belongs only to the last part of a hold. Each line has its own
        # arrival curve: editorial mask wipes for hooks, a damped spring for
        # finales, and contractive tracking for small calls to action.
        exit_sec = min(0.22, dur * 0.16) if anim == "mask_up" else (min(0.20, dur * 0.13) if style == "eyebrow" else 0.0)
        exit_alpha = 1.0 - float(EMPHASIZED_ACCELERATE(clamp01((age - (dur - exit_sec)) / max(1e-3, exit_sec)))) if exit_sec > 0 else 1.0
        energy = float(self.style.get("energy", 0.65) or 0.65)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        line_alphas: list[float] = []
        y = int(cy - total_h / 2)
        n_lines = len(lines)
        for i, (line, box, h) in enumerate(zip(lines, boxes, heights)):
            fill = accent if style == "eyebrow" or (overlay.get("accent_last") and i == n_lines - 1 and n_lines > 1) else ink
            tw = box[2] - box[0]
            x = int((W - tw) / 2 - box[0])
            line_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ld = ImageDraw.Draw(line_layer)
            if anim == "mask_up":
                # Three lines start roughly 55–70 ms apart, so the phrase reads
                # as one gesture without all glyphs moving like a single card.
                delay = (min(0.19, 0.060 * i)) if n_lines > 1 else 0.0
                lp = clamp01((age - delay) / 0.24)
                eased = float(EDITORIAL_OUT(lp))
                line_alpha = float(EMPHASIZED_STANDARD(clamp01(lp / 0.48))) * exit_alpha
                line_alphas.append(line_alpha)
                y_text = y + int((1.0 - eased) * size * 0.34)
                if style == "eyebrow":
                    # Tracking contracts into place instead of simply fading.
                    target_tracking = size * 0.105
                    tracking = target_tracking * (1.48 - 0.48 * eased)
                    widths = [probe_draw.textlength(ch, font=font) for ch in line]
                    total_w = sum(widths) + tracking * max(0, len(widths) - 1)
                    cx = (W - total_w) / 2.0
                    for ch, cw in zip(line, widths):
                        ld.text((cx, y_text - box[1]), ch, font=font, fill=fill + (int(255 * line_alpha),))
                        cx += cw + tracking
                else:
                    ld.text((x, y_text - box[1]), line, font=font, fill=fill + (int(255 * line_alpha),))
                    # Actual bottom-up alpha wipe. The moving glyph slides into
                    # the window, giving text a physical edge rather than a fade.
                    if lp < 0.999:
                        mask = Image.new("L", (W, H), 0); md = ImageDraw.Draw(mask)
                        pad = max(4, int(size * 0.08)); visible_h = int((h + pad * 2) * eased)
                        bottom = y + h + pad
                        md.rectangle((0, bottom - visible_h, W, bottom), fill=255)
                        r, g, b, a = line_layer.split(); a = ImageChops.multiply(a, mask); line_layer = Image.merge("RGBA", (r, g, b, a))
            elif anim == "scale_in":
                delay = (0.055 * i) if n_lines > 1 else 0.0
                enter_sec = 0.42 - 0.12 * clamp01(energy)
                lp = clamp01((age - delay) / enter_sec)
                spring = spring_out(lp, damping=float(self.motion_tokens.get("spring_damping", 6.4)), cycles=float(self.motion_tokens.get("spring_cycles", 1.02)), amplitude=float(self.motion_tokens.get("spring_amplitude", 0.8)))
                scale = 0.915 + 0.085 * spring
                line_alpha = float(EMPHASIZED_STANDARD(clamp01(lp / 0.46))) * exit_alpha
                line_alphas.append(line_alpha)
                f_line = get_font(max(18, int(size * scale)), display, cjk, 780)
                lbox = probe_draw.textbbox((0, 0), line, font=f_line); ltw = lbox[2] - lbox[0]
                y_text = y + int((1.0 - float(EDITORIAL_OUT(lp))) * size * 0.14)
                ld.text(((W - ltw) / 2 - lbox[0], y_text - lbox[1]), line, font=f_line, fill=fill + (int(255 * line_alpha),))
            elif anim == "fade" or style == "eyebrow":
                lp = clamp01(age / 0.28)
                eased = float(EMPHASIZED_DECELERATE(lp))
                line_alpha = float(EMPHASIZED_STANDARD(clamp01(lp / 0.50))) * exit_alpha
                line_alphas.append(line_alpha)
                y_text = y + int((1.0 - eased) * size * 0.14)
                target_tracking = size * 0.105 if style == "eyebrow" else 0.0
                tracking = target_tracking * (1.58 - 0.58 * eased) if target_tracking else 0.0
                widths = [probe_draw.textlength(ch, font=font) for ch in line]
                total_w = sum(widths) + tracking * max(0, len(widths) - 1)
                cx = (W - total_w) / 2.0
                for ch, cw in zip(line, widths):
                    ld.text((cx, y_text - box[1]), ch, font=font, fill=fill + (int(255 * line_alpha),))
                    cx += cw + tracking
            else:
                line_alpha = _smooth(clamp01(p / 0.22)) * exit_alpha
                line_alphas.append(line_alpha)
                ld.text((x, y - box[1]), line, font=font, fill=fill + (int(255 * line_alpha),))
            layer = Image.alpha_composite(layer, line_layer)
            y += h + line_gap

        if style == "hero" and n_lines > 1:
            # Draw-on rule follows the final line, using the same editorial
            # deceleration and the exit envelope.
            rule_start = 0.12 + 0.055 * max(0, n_lines - 1)
            rule_p = float(EDITORIAL_OUT(clamp01((age - rule_start) / 0.25)))
            rule_target = min(W * 0.12, widest * 0.22)
            rule_w = max(0, int(rule_target * rule_p))
            rx = int(W / 2 - rule_w / 2); ry = int(cy + total_h / 2 + size * 0.225)
            if rule_w > 0 and exit_alpha > 0:
                ImageDraw.Draw(layer).rectangle((rx, ry, rx + rule_w, ry + max(3, H // 420)), fill=accent + (int(255 * exit_alpha),))
        alpha = max(line_alphas, default=0.0)
        alpha_i = int(clamp(alpha, 0, 1) * 255)
        yoff = 0
        # A soft optical shadow sits behind display type. On bright practical
        # highlights it behaves like a local ND gradient, keeping cyan titles
        # legible over a cyan sun without drawing a visible caption box.
        if not self.light_mode and alpha_i > 0:
            backdrop = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            bd = ImageDraw.Draw(backdrop)
            pad_x, pad_y = int(max(widest * (0.18 if style == "eyebrow" else 0.16), size * (1.05 if style == "eyebrow" else 0.8))), int(size * (0.72 if style == "eyebrow" else 0.55))
            box = (int(W / 2 - widest / 2 - pad_x), int(cy - total_h / 2 + yoff - pad_y), int(W / 2 + widest / 2 + pad_x), int(cy + total_h / 2 + yoff + pad_y))
            shade_alpha = min(190 if style == "eyebrow" else 150, int(alpha * (172 if style == "eyebrow" else 132)))
            shade = tuple(int(v) for v in self.bg0[::-1]) + (shade_alpha,)
            bd.rounded_rectangle(box, radius=max(18, int(size * 0.45)), fill=shade)
            backdrop = backdrop.filter(ImageFilter.GaussianBlur(max(18, size * (0.55 if style == "eyebrow" else 0.42))))
            layer = Image.alpha_composite(backdrop, layer)
        pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).convert("RGBA")
        pil = Image.alpha_composite(pil, layer).convert("RGB")
        return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)


def render_procedural_shot(
    shot: dict[str, Any],
    canvas: dict[str, Any],
    palette: dict[str, Any],
    typography: dict[str, Any],
    style: dict[str, Any],
    output: str | os.PathLike[str],
    *,
    progress: Any = None,
    frame_count: int | None = None,
) -> Path:
    """Render one procedural shot to a silent H.264 intermediate."""
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    renderer = ProceduralRenderer(shot, canvas, palette, typography, style)
    if frame_count is not None:
        renderer.frames = max(1, int(frame_count))
    ffmpeg = which("ffmpeg") or "ffmpeg"
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{renderer.width}x{renderer.height}", "-r", str(renderer.fps), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for i in range(renderer.frames):
            frame = renderer.render_frame(i)
            proc.stdin.write(frame.tobytes())
            if progress and (i == renderer.frames - 1 or i % max(1, renderer.frames // 4) == 0):
                progress(shot["id"], i + 1, renderer.frames)
        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        code = proc.wait()
        if code != 0:
            raise DirectorError(f"程序化镜头 {shot['id']} 编码失败：{stderr.strip()[-600:]}")
    except Exception:
        proc.kill()
        raise
    return out
