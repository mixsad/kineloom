#!/usr/bin/env python3
"""Fast regression tests for the deterministic director engine (no full render)."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from aesthetic_engine.brief import normalize_brief
from aesthetic_engine.common import DirectorError, load_recipes
from aesthetic_engine.motion_generator import ProceduralRenderer
from aesthetic_engine.motion_tokens import EDITORIAL_OUT, spring_out
from aesthetic_engine.planner import make_timeline, validate_timeline
from aesthetic_engine.renderer import grade_filter, prepare_audio
from aesthetic_engine.beat_tracker import track_beats
from aesthetic_engine.media_analysis import analyze_assets, analyze_image


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.r = load_recipes()

    def raw(self, **overrides):
        base = {"project": {"name": "验收"}, "duration": 15, "orientation": "vertical", "style": "velocity_noir", "color": "neon_noir", "audience": "car_enthusiasts", "editing": "beat_fastcut", "copy": {"hook": "A / B", "turn": "TURN", "payoff": "C / D", "cta": "GO"}}
        base.update(overrides)
        return base

    def test_catalog_shape(self):
        self.assertGreaterEqual(len(self.r["styles"]), 12)
        self.assertGreaterEqual(len(self.r["palettes"]), 10)
        self.assertGreaterEqual(len(self.r["audiences"]), 8)
        self.assertGreaterEqual(len(self.r["edits"]), 8)

    def test_authored_motion_and_colour_system_is_complete(self):
        for sid, style in self.r["styles"].items():
            tokens = style.get("motion_tokens", {})
            for key in ("enter", "exit", "spring_damping", "spring_cycles", "spring_amplitude", "camera_gain"):
                self.assertIn(key, tokens, f"{sid} motion token {key}")
        for pid, palette in self.r["palettes"].items():
            for role in ("ground", "atmosphere", "primary", "accent", "highlight"):
                self.assertRegex(palette.get("roles", {}).get(role, ""), r"^#[0-9A-Fa-f]{6}$", f"{pid} role {role}")
            for key in ("bloom", "halation", "softness"):
                self.assertIn(key, palette["grade"].get("finishing", {}), f"{pid} finishing {key}")

    def test_curves_are_bounded_and_spring_can_overshoot(self):
        self.assertAlmostEqual(float(EDITORIAL_OUT(0)), 0.0, places=5); self.assertAlmostEqual(float(EDITORIAL_OUT(1)), 1.0, places=5)
        samples = [spring_out(i / 40, damping=5.9, cycles=1.08, amplitude=1.0) for i in range(41)]
        self.assertEqual(samples[0], 0.0); self.assertEqual(samples[-1], 1.0); self.assertGreater(max(samples), 1.0)

    def test_required_questions_cannot_be_silently_defaulted(self):
        for field in ("duration", "orientation", "style", "color", "audience", "editing"):
            raw = self.raw(); raw.pop(field)
            with self.assertRaises(DirectorError, msg=field):
                normalize_brief(raw)

    def test_brief_is_idempotent_and_alias_friendly(self):
        brief = normalize_brief(self.raw(duration="30秒", orientation="竖屏 9:16"))
        self.assertEqual(brief["duration_sec"], 30.0); self.assertEqual(brief["orientation"], "vertical")
        again = normalize_brief(copy.deepcopy(brief))
        self.assertEqual(brief["choice_labels"], again["choice_labels"]); self.assertEqual(again["copy"], brief["copy"])

    def test_all_styles_plan_valid_timelines(self):
        for sid, style in self.r["styles"].items():
            raw = self.raw(style=sid, color=style["default_color"], editing=style["default_edit"], audience=style["default_audience"])
            tl = make_timeline(normalize_brief(raw), {"assets": []}); errors = validate_timeline(tl)
            self.assertEqual(errors, [], f"{sid}: {errors}")
            self.assertAlmostEqual(sum(s["duration"] for s in tl["shots"]), tl["duration"], places=4)
            self.assertGreaterEqual(tl["shots"][0]["duration"], 2 * 60 / style["bpm"] - 1e-6, sid)

    def test_pacing_has_arc_not_constant_speed(self):
        tl = make_timeline(normalize_brief(self.raw()), {"assets": []})
        d = [s["duration"] for s in tl["shots"]]
        self.assertGreaterEqual(len(d), 12); self.assertGreaterEqual(max(d) / min(d), 2.0)
        self.assertEqual(len([s for s in tl["shots"] if s["role"] == "payoff"]), 1)
        self.assertEqual(len(tl["shots"][-1]["overlays"]), 2)

    def test_hook_has_settled_hold_and_slams_are_scarce(self):
        tl = make_timeline(normalize_brief(self.raw()), {"assets": []})
        self.assertGreaterEqual(tl["shots"][0]["duration"], 1.30)
        self.assertEqual(tl["shots"][0]["role"], "hook")
        accents = [(i, s["transition_out"]["type"]) for i, s in enumerate(tl["shots"]) if s["transition_out"]["type"] in ("flash", "whip", "glitch_cut")]
        self.assertLessEqual(len(accents), 3)
        for (a, _), (b, _) in zip(accents, accents[1:]): self.assertGreaterEqual(b - a, 4)
        self.assertEqual(tl["production_notes"]["whole_frame_accents"], len(accents))
        self.assertEqual(tl["style"]["motion_tokens"]["camera_gain"], 1.0)

    def test_color_roles_are_not_runtime_guesses(self):
        st = self.r["styles"]["velocity_noir"]; pal = self.r["palettes"]["neon_noir"]; shot = {"id": "x", "duration": 1.0, "source": {"kind": "streaks", "seed": 1}, "overlays": [], "motion": "slow_push", "role": "test"}
        rr = ProceduralRenderer(shot, {"width": 180, "height": 320, "fps": 30}, pal, st["type"], {"id": "velocity_noir", "en": st["en"], "mood": st["mood"], "energy": st["energy"], "bpm": 128, "motion_tokens": st["motion_tokens"]})
        from aesthetic_engine.motion_generator import _hex_bgr
        self.assertTrue((rr.energy == _hex_bgr(pal["roles"]["accent"])).all()); self.assertTrue((rr.bright == _hex_bgr(pal["roles"]["highlight"])).all()); self.assertTrue((rr.secondary == _hex_bgr(pal["roles"]["primary"])).all())

    def test_turn_is_not_stacked_on_final_payoff(self):
        tl = make_timeline(normalize_brief(self.raw(duration=6, style="film_diary", color="warm_kodak", audience="gen_z_aesthetic", editing="cinematic_story")), {"assets": []})
        for s in tl["shots"][:-1]: self.assertNotIn("turn", [o["role"] for o in s["overlays"]])
        self.assertNotIn("turn", [o["role"] for o in tl["shots"][-1]["overlays"]])

    def test_procedural_scene_matrix_renders(self):
        canvas = {"width": 180, "height": 320, "fps": 30}
        for sid, style in self.r["styles"].items():
            palette = self.r["palettes"][style["default_color"]]
            for i, kind in enumerate(dict.fromkeys(style["kinds"])):
                shot = {"id": f"{sid}-{kind}", "duration": 0.6, "source": {"kind": kind, "seed": 1701 + i * 37}, "overlays": [], "role": "test"}
                renderer = ProceduralRenderer(shot, canvas, palette, style["type"], {"id": sid, "en": style["en"], "mood": style["mood"]})
                frame = renderer.render_frame(renderer.frames // 2)
                self.assertEqual(frame.shape, (320, 180, 3), f"{sid}/{kind}")
                self.assertGreater(float(frame.max()), 20, f"blank frame {sid}/{kind}")

    def test_ink_red_cjk_overlay_survives(self):
        raw = self.raw(style="ink_poetry", color="ink_red", audience="gen_z_aesthetic", editing="vibes" if False else "cinematic_story", copy={"hook": "把夜色 / 写成诗", "payoff": "慢一点", "cta": "留一帧"})
        tl = make_timeline(normalize_brief(raw), {"assets": []}); shot = tl["shots"][0]
        renderer = ProceduralRenderer(shot, {"width": 360, "height": 640, "fps": 30}, tl["palette"], tl["typography"], tl["style"])
        frame = renderer.render_frame(renderer.frames // 2); self.assertEqual(frame.shape, (640, 360, 3))

    def test_mono_grade_does_not_collapse_contrast(self):
        self.assertIn("contrast=1.0800", grade_filter(self.r["palettes"]["monochrome_silver"]))
        legacy = copy.deepcopy(self.r["palettes"]["monochrome_silver"]); legacy["grade"]["contrast"] = 0
        self.assertIn("contrast=1.0800", grade_filter(legacy))

    def test_music_none_without_voice_returns_no_audio(self):
        with tempfile.TemporaryDirectory() as td:
            tl = {"duration": 1.0, "music": {"mode": "none"}, "brief_snapshot": {}, "shots": []}
            path, info = prepare_audio(tl, td)
            self.assertIsNone(path); self.assertEqual(info["music_source"], "none")

    def test_warm_cinematic_uses_soft_synth(self):
        from aesthetic_engine.audio_synth import synthesize_original
        import wave
        import numpy as np
        def rms(mood):
            tl = {"duration": 2.0, "style": {"bpm": 126 if mood == "high_energy" else 96, "mood": mood}, "music": {}, "shots": []}
            with tempfile.TemporaryDirectory() as td:
                p = synthesize_original(tl, Path(td) / "x.wav")
                with wave.open(str(p), "rb") as w: data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
                return float(np.sqrt(np.mean(data * data)))
        self.assertLess(rms("warm_cinematic"), rms("high_energy") * 0.9)

    def test_beat_tracker_finds_real_tempo_and_phase(self):
        sr = 48000; dur = 8.0; n = int(sr * dur); y = np.zeros(n, np.float32); rng = np.random.default_rng(3); lead = .30; bpm = 128.0
        for i, t in enumerate(np.arange(lead, dur, 60.0 / bpm)):
            j = int(t * sr); m = min(n - j, int(.18 * sr)); tt = np.arange(m) / sr
            f = 145 * np.exp(-tt * 19) + 48; kick = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-tt * 18); y[j:j + m] += kick * (0.72 if i % 4 == 0 else 0.48)
            mc = min(m, int(.018 * sr)); y[j:j + mc] += rng.normal(0, 1, mc) * np.exp(-np.arange(mc) / sr * 110) * .20
            j2 = j + int(.5 * (60.0 / bpm) * sr)
            if j2 < n:
                m2 = min(n - j2, int(.045 * sr)); z = np.diff(rng.normal(0, 1, m2), prepend=0) * np.exp(-np.arange(m2) / sr * 55); y[j2:j2 + m2] += z * .11
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "click.wav"
            with wave.open(str(p), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(np.tanh(y * .8), -1, 1) * 32767).astype("<i2").tobytes())
            result = track_beats(p, duration=dur)
            self.assertEqual(result["beat_source"], "tracked"); self.assertLess(abs(result["bpm"] - bpm), 2.0); self.assertGreater(result["bpm_confidence"], .45)
            truth = [lead + i * 60.0 / bpm for i in range(int((dur - lead) / (60.0 / bpm)) + 1)]; errors = [min(abs(b - t) for t in truth) for b in result["beats"] if lead - .05 <= b <= truth[-1] + .05]
            self.assertGreater(len(errors), 10); self.assertLess(float(np.median(errors)), .04); self.assertEqual(len(result["energy_curve"]), len(result["beats"])); self.assertGreaterEqual(len(result["downbeats"]), 2)

    def test_tracked_beats_drive_cut_boundaries(self):
        beats = [0.16 + i * 0.48 for i in range(35)]
        analysis = {"bpm": 125.0, "bpm_confidence": .91, "beat_source": "tracked", "beats": beats, "downbeats": beats[::4], "beat_strengths": [.8] * len(beats), "energy_curve": [.6] * len(beats)}
        tl = make_timeline(normalize_brief(self.raw(duration=15, editing="beat_fastcut")), {"assets": []}, analysis)
        self.assertEqual(tl["music"]["beat_source"], "tracked"); self.assertAlmostEqual(tl["style"]["bpm"], 125.0)
        for shot in tl["shots"][1:]: self.assertLess(min(abs(shot["start"] - b) for b in beats), 1e-4)

    def test_off_centre_subject_and_semantic_annotation_are_merged(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); assets = root / "assets"; assets.mkdir(); W, H = 640, 480; img = np.zeros((H, W, 3), np.float32); img[..., 0] = 25; img[..., 1] = 24; img[..., 2] = 20; cv2.ellipse(img, (int(W * .76), int(H * .56)), (72, 92), -8, 0, 360, (45, 145, 245), -1, cv2.LINE_AA); cv2.circle(img, (int(W * .76), int(H * .56)), 30, (130, 225, 255), -1, cv2.LINE_AA); cv2.imwrite(str(assets / "hero.jpg"), np.clip(img, 0, 255).astype(np.uint8))
            auto = analyze_image(assets / "hero.jpg"); self.assertGreater(auto["focus"]["cx"], .62); self.assertGreater(auto["focus"]["confidence"], .35)
            (root / "semantic_annotations.json").write_text(json.dumps({"assets": {"hero.jpg": {"subjects": [{"label": "orange sports car", "role": "hero"}], "scene": ["night studio"], "action": "hero pose", "hero_score": .96, "role_tags": ["hero", "establish", "payoff"], "focus": {"cx": .76, "cy": .56, "w": .28, "h": .42}}}}), encoding="utf-8")
            brief = normalize_brief(self.raw(duration=6, style="editorial_chrome", color="cold_steel", editing="cinematic_story")); manifest = analyze_assets(root, brief)
            a = manifest["assets"][0]; self.assertTrue(manifest["annotations_loaded"]); self.assertEqual(a["semantic"]["semantic_source"], "visual_review_annotation"); self.assertEqual(a["semantic"]["subjects"][0]["label"], "orange sports car"); self.assertEqual(a["focus"]["source"], "semantic_annotation"); self.assertAlmostEqual(a["focus"]["cx"], .76); self.assertIn("hero", a["tags"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
