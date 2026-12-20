#!/usr/bin/env python3
"""Blender background adapter: build an art-directed chrome/emission hero loop.

Run inside Blender (3.6+):
  blender --background --python blender_motion.py -- --timeline timeline.json --output frames/

The adapter deliberately creates an original abstract sculpture instead of pretending
to model a specific production car. For vehicle work, point the timeline at a licensed
model and edit MATERIALS / build_sculpture below. No external add-on is required.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path


def _srgb_channel(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _hex_rgba(value: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    raw = value.lstrip("#")
    return _srgb_channel(int(raw[0:2], 16)), _srgb_channel(int(raw[2:4], 16)), _srgb_channel(int(raw[4:6], 16)), alpha


def _set_input(node, names: list[str], value) -> None:
    for name in names:
        if name in node.inputs:
            node.inputs[name].default_value = value
            return


def _material(name: str, color: tuple[float, float, float, float], metallic: float, roughness: float, emission: float = 0.0):
    import bpy
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    _set_input(bsdf, ["Base Color"], color); _set_input(bsdf, ["Metallic"], metallic); _set_input(bsdf, ["Roughness"], roughness)
    _set_input(bsdf, ["Coat Weight", "Clearcoat"], 0.32 if metallic > 0.5 else 0.08)
    _set_input(bsdf, ["Coat Roughness", "Clearcoat Roughness"], 0.08)
    if emission > 0:
        _set_input(bsdf, ["Emission Color", "Emission"], color)
        _set_input(bsdf, ["Emission Strength"], emission)
    return mat


def _smooth(obj) -> None:
    for poly in obj.data.polygons:
        poly.use_smooth = True


def _look_at(obj, target) -> None:
    from mathutils import Vector
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def build_scene(timeline: dict, output: Path, engine: str, samples: int):
    import bpy
    from mathutils import Vector
    canvas = timeline["canvas"]; width, height, fps = int(canvas["width"]), int(canvas["height"]), int(canvas["fps"])
    duration = float(timeline["duration"]); frames = max(2, int(round(duration * fps)))
    sw = timeline["palette"]["swatches"]; dark, mid = _hex_rgba(sw[0]), _hex_rgba(sw[1]); bright, energy = _hex_rgba(sw[3]), _hex_rgba(sw[4])
    if timeline["palette"].get("en") == "Ink & Cinnabar":
        bright, energy = _hex_rgba(sw[1]), _hex_rgba(sw[4])
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    for datablocks in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.cameras, bpy.data.lights):
        # Keep materials referenced by orphaned data until purge at the end; starting clean matters for previews.
        for block in list(datablocks):
            if block.users == 0: datablocks.remove(block)
    scene = bpy.context.scene; scene.render.resolution_x = width; scene.render.resolution_y = height; scene.render.resolution_percentage = 100; scene.render.fps = fps
    scene.frame_start = 1; scene.frame_end = frames
    scene.render.image_settings.file_format = "PNG"; scene.render.image_settings.color_mode = "RGB"; scene.render.image_settings.compression = 30
    scene.render.filepath = str(output / "frame_"); scene.render.film_transparent = False; scene.render.use_file_extension = True
    try: scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try: scene.view_settings.look = "Medium High Contrast"
        except Exception: pass
    try: bpy.context.scene.render.engine = engine
    except Exception:
        engine = "BLENDER_EEVEE_NEXT"
        try: bpy.context.scene.render.engine = engine
        except Exception: engine = "BLENDER_EEVEE"; bpy.context.scene.render.engine = engine
    if engine == "CYCLES":
        scene.cycles.samples = samples; scene.cycles.use_denoising = True
    else:
        try: scene.eevee.taa_render_samples = samples
        except Exception: pass
    scene.render.use_motion_blur = True
    try: scene.render.motion_blur_shutter = 0.38
    except Exception: pass

    # World: a near-black studio with just enough ambient to keep chrome contours alive.
    world = bpy.data.worlds.new("Aesthetic Studio World"); world.use_nodes = True; scene.world = world
    bg = world.node_tree.nodes.get("Background"); bg.inputs["Color"].default_value = dark; bg.inputs["Strength"].default_value = 0.18

    chrome = _material("01 · Liquid chrome", tuple(bright[:3]) + (1,), 0.96, 0.105)
    gunmetal = _material("02 · Gunmetal", tuple((dark[i] * 0.5 + mid[i] * 0.7 for i in range(3))) + (1,), 0.82, 0.22)
    ember = _material("03 · Accent emission", energy, 0.25, 0.16, 7.5)
    glass = _material("04 · Obsidian glass", tuple(dark[:3]) + (1,), 0.55, 0.05)

    bpy.ops.mesh.primitive_torus_add(major_segments=128, minor_segments=32, location=(0, 0, 0.05), rotation=(math.radians(66), math.radians(-11), math.radians(18)), major_radius=1.25, minor_radius=0.33)
    hero = bpy.context.object; hero.name = "Hero · liquid ribbon"; hero.data.materials.append(chrome); _smooth(hero)
    bpy.ops.mesh.primitive_torus_add(major_segments=128, minor_segments=20, location=(0, 0, 0.04), rotation=(math.radians(55), math.radians(22), math.radians(-28)), major_radius=1.55, minor_radius=0.045)
    orbit = bpy.context.object; orbit.name = "Orbit · energy filament"; orbit.data.materials.append(ember); _smooth(orbit)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=0.48, location=(0, 0, 0.03)); core = bpy.context.object; core.name = "Core · obsidian"; core.data.materials.append(glass); _smooth(core)
    bpy.ops.mesh.primitive_torus_add(major_segments=96, minor_segments=20, location=(0, 0, -0.12), rotation=(math.radians(82), 0, math.radians(62)), major_radius=1.02, minor_radius=0.075)
    inner = bpy.context.object; inner.name = "Inner · gunmetal"; inner.data.materials.append(gunmetal); _smooth(inner)

    # Motion stays slow enough to read as sculpture; the energy ring supplies the visual accent.
    for frame in (1, frames):
        u = (frame - 1) / max(1, frames - 1); scene.frame_set(frame)
        hero.rotation_euler.z = math.radians(18) + u * math.radians(72); hero.location.z = 0.05 + 0.10 * math.sin(u * math.pi)
        orbit.rotation_euler.z = math.radians(-28) - u * math.radians(118); orbit.rotation_euler.x = math.radians(55) + 0.22 * math.sin(u * math.pi)
        inner.rotation_euler.z = math.radians(62) + u * math.radians(46)
        core.scale = (1 + 0.045 * math.sin(u * math.pi),) * 3
        for obj in (hero, orbit, inner, core):
            obj.keyframe_insert(data_path="rotation_euler", frame=frame); obj.keyframe_insert(data_path="location", frame=frame); obj.keyframe_insert(data_path="scale", frame=frame)
    try:
        for obj in (hero, orbit, inner, core):
            for fc in obj.animation_data.action.fcurves:
                for kp in fc.keyframe_points: kp.interpolation = "LINEAR"
    except Exception:
        pass

    def area(name: str, loc, target, color, power: float, size: float):
        data = bpy.data.lights.new(name, "AREA"); data.energy = power; data.color = color; data.shape = "DISK"; data.size = size
        obj = bpy.data.objects.new(name, data); bpy.context.collection.objects.link(obj); obj.location = loc; _look_at(obj, target); return obj
    area("Key · huge softbox", (-3.6, -4.5, 4.8), (0, 0, 0), bright[:3], 920, 5.0)
    area("Rim · energy strip", (4.0, 1.5, 3.2), (0, 0, 0), energy[:3], 760, 3.2)
    area("Fill · cool card", (2.5, -4.0, -1.2), (0, 0, 0), (mid[0] * 1.8, mid[1] * 1.8, mid[2] * 1.8), 380, 4.5)
    area("Kicker · top contour", (-1.0, 2.5, 4.5), (0, 0, 0), bright[:3], 520, 2.4)

    camera_data = bpy.data.cameras.new("Camera · orbit"); camera = bpy.data.objects.new("Camera · orbit", camera_data); bpy.context.collection.objects.link(camera); scene.camera = camera; camera_data.lens = 58 if height >= width else 68
    for frame in (1, frames):
        u = (frame - 1) / max(1, frames - 1); angle = -0.22 + 0.44 * u; distance = 8.2 if height >= width else 7.4; camera.location = (distance * math.sin(angle), -distance * math.cos(angle), 2.15 + 0.28 * math.sin(u * math.pi)); _look_at(camera, (0, 0, 0.05)); camera.keyframe_insert(data_path="location", frame=frame); camera.keyframe_insert(data_path="rotation_euler", frame=frame)
    try:
        for fc in camera.animation_data.action.fcurves:
            for kp in fc.keyframe_points: kp.interpolation = "LINEAR"
    except Exception:
        pass

    output.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output.parent / "aesthetic_hero.blend"))
    bpy.ops.render.render(animation=True)
    manifest = {"ok": True, "engine": engine, "samples": samples, "width": width, "height": height, "fps": fps, "frames": frames, "pattern": str(output / "frame_%04d.png"), "note": "Original procedural sculpture. Replace geometry/materials with licensed product documentation for a specific vehicle."}
    (output.parent / "blender_render_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("BLENDER_RENDER_MANIFEST=" + str(output.parent / "blender_render_manifest.json"))


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(); ap.add_argument("--timeline", required=True); ap.add_argument("--output", required=True); ap.add_argument("--engine", default="BLENDER_EEVEE_NEXT"); ap.add_argument("--samples", type=int, default=48); args = ap.parse_args(argv)
    timeline = json.loads(Path(args.timeline).read_text(encoding="utf-8")); build_scene(timeline, Path(args.output), args.engine, args.samples); return 0


if __name__ == "__main__":
    raise SystemExit(main())
