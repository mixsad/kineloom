"""Delivery packaging and editable handoff to installed NLEs / Blender."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from .common import DirectorError, load_recipes, read_json, relative_to_project, run, which, write_json, write_text
from .probe import probe_environment


def _srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000)); h, ms = divmod(ms, 3_600_000); m, ms = divmod(ms, 60_000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_titles_srt(timeline: dict[str, Any], output: Path) -> int:
    cues: list[tuple[float, float, str]] = []
    for shot in timeline.get("shots", []):
        for ov in shot.get("overlays", []):
            text = str(ov.get("text", "")).replace(" / ", "\n").replace("| ", "\n").strip()
            if text:
                cues.append((float(shot["start"]) + float(ov.get("start", 0.0)), float(shot["start"]) + float(ov.get("end", shot["duration"])), text))
    lines = []
    for i, (a, b, text) in enumerate(cues, 1):
        lines += [str(i), f"{_srt_time(a)} --> {_srt_time(b)}", text, ""]
    output.write_text("\n".join(lines), encoding="utf-8")
    return len(cues)


def _cover_frame(video: Path, timeline: dict[str, Any], output: Path, at: float = 0.72) -> None:
    import cv2
    from PIL import Image
    cap = cv2.VideoCapture(str(video)); cap.set(cv2.CAP_PROP_POS_MSEC, float(timeline["duration"]) * at * 1000)
    ok, frame = cap.read(); cap.release()
    if not ok:
        raise DirectorError("无法从成片提取封面帧")
    Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).save(output, quality=94, subsampling=0)


def package_deliverables(project_dir: str | Path) -> Path:
    project = Path(project_dir).expanduser().resolve(); timeline = read_json(project / "timeline.json")
    final = project / "renders" / "final.mp4"
    if not final.exists():
        raise DirectorError("请先 render 生成 renders/final.mp4，再 package。")
    delivery = project / "delivery"; delivery.mkdir(exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(timeline.get("title", "video")))
    safe = re.sub(r"_+", "_", safe).strip("_")[:36].strip("_") or "video"
    ext = f"{timeline['canvas']['width']}x{timeline['canvas']['height']}"
    master = delivery / f"{safe}_{ext}_{timeline['style']['id']}.mp4"
    shutil.copy2(final, master)
    _cover_frame(final, timeline, delivery / "cover.jpg")
    cues = write_titles_srt(timeline, delivery / "titles.srt")
    for src, name in ((project / "creative_brief.json", "creative_brief.json"), (project / "CREATIVE_BRIEF.md", "CREATIVE_BRIEF.md"), (project / "timeline.json", "timeline.json"), (project / "qa" / "report.md", "QA_REPORT.md"), (project / "qa" / "DIRECTOR_REVIEW.md", "DIRECTOR_REVIEW.md")):
        if src.exists(): shutil.copy2(src, delivery / name)
    if (project / "qa" / "contact_sheet.jpg").exists(): shutil.copy2(project / "qa" / "contact_sheet.jpg", delivery / "shot_contact_sheet.jpg")
    mode = timeline.get("music", {}).get("mode", "original")
    credits = f"""# 素材与许可说明 · {timeline.get('title','Video')}

- 画面：{timeline.get('production_notes',{}).get('source','见 timeline')}。用户提供的素材由用户保证其拍摄、肖像、商标与音乐授权。
- 程序化图形：由本技能内置的原创运动图形系统实时绘制，无第三方图片、视频或 AI 模型权重。
- 配乐：{'由内置音频合成器实时生成的原创脉冲/铺底/转场声效，不含采样或第三方录音。' if mode == 'original' else ('用户提供：' + str(timeline.get('music',{}).get('path','')) if mode == 'provided' else '未使用配乐。')}
- 字体：优先使用随包分发的 SIL Open Font License 字体；缺失时回退到操作系统字体，系统字体只在本机渲染、不随包再分发。
- 第三方生成模型/云服务若在项目中启用，其输出授权、商用资格与 AIGC 标识义务按对应服务条款和发布地区规则执行。
- 标题字幕另有 `titles.srt`；该文件包含画面标题文字，不等同于逐字口播 ASR 字幕。
"""
    write_text(delivery / "CREDITS_AND_LICENSES.md", credits)
    # Archive from a clean staging directory outside delivery/. Archiving in
    # place would include the ZIP currently being written and grow unbounded.
    with tempfile.TemporaryDirectory(prefix="kineloom-package-") as staging_name:
        staging = Path(staging_name)
        for member in delivery.iterdir():
            if member.is_file() and member.name != "manifest.json" and member.suffix.lower() != ".zip":
                shutil.copy2(member, staging / member.name)
        build_base = delivery.parent / f".{safe}_delivery_build"
        archive_tmp = shutil.make_archive(str(build_base), "zip", root_dir=str(staging))
        archive = delivery / f"{safe}_delivery.zip"
        os.replace(archive_tmp, archive)
    files = [{"name": p.name, "bytes": p.stat().st_size} for p in sorted(delivery.iterdir()) if p.is_file() and p.name not in ("manifest.json", archive.name)]
    write_json(delivery / "manifest.json", {"title": timeline.get("title"), "master": master.name, "titles_cues": cues, "files": files, "zip": archive.name})
    return archive


def _ensure_shots(project: Path, timeline: dict[str, Any]) -> list[Path]:
    paths: list[Path] = []
    for shot in timeline["shots"]:
        p = project / "work" / "shots" / f"{shot['id']}.mp4"
        if not p.exists():
            raise DirectorError(f"缺少交接镜头 {p}；请先运行 render。")
        paths.append(p)
    return paths


def _frames(duration: float, fps: int) -> int:
    return max(1, int(round(duration * fps)))


def _shot_frames(shot: dict[str, Any], fps: int) -> int:
    """Same cumulative frame allocation used by the renderer."""
    return max(1, int(round(float(shot["end"]) * fps)) - int(round(float(shot["start"]) * fps)))


def export_fcpxml(project: Path, timeline: dict[str, Any]) -> Path:
    shots = _ensure_shots(project, timeline); fps = int(timeline["canvas"]["fps"]); W, H = int(timeline["canvas"]["width"]), int(timeline["canvas"]["height"])
    root = ET.Element("fcpxml", version="1.10"); resources = ET.SubElement(root, "resources"); ET.SubElement(resources, "format", id="r1", name=f"FFVideoFormat{W}x{H}p{fps}", frameDuration=f"1/{fps}s", width=str(W), height=str(H), colorSpace="Rec. 709")
    asset_ids: list[str] = []
    for i, (shot, path) in enumerate(zip(timeline["shots"], shots), 2):
        rid = f"r{i}"; asset_ids.append(rid); frames = _shot_frames(shot, fps)
        asset = ET.SubElement(resources, "asset", id=rid, name=shot["id"], start="0s", duration=f"{frames}/{fps}s", hasVideo="1", format="r1", videoSources="1"); ET.SubElement(asset, "media-rep", kind="original-media", src=path.as_uri())
    lib = ET.SubElement(root, "library"); event = ET.SubElement(lib, "event", name=timeline["title"]); proj = ET.SubElement(event, "project", name=timeline["title"]); seq = ET.SubElement(proj, "sequence", format="r1", duration=f"{_frames(float(timeline['duration']), fps)}/{fps}s", tcStart="0s", tcFormat="NDF", audioLayout="stereo", audioRate="48k"); spine = ET.SubElement(seq, "spine")
    offset = 0
    for shot, rid in zip(timeline["shots"], asset_ids):
        frames = _shot_frames(shot, fps)
        ET.SubElement(spine, "asset-clip", ref=rid, offset=f"{offset}/{fps}s", name=shot["id"], duration=f"{frames}/{fps}s", start="0s", tcFormat="NDF")
        offset += frames
    ET.indent(root, space="  "); xml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE fcpxml>\n" + ET.tostring(root, encoding="unicode")
    out = project / "handoff"; out.mkdir(exist_ok=True); path = out / "timeline.fcpxml"; path.write_text(xml, encoding="utf-8"); return path


def export_edl(project: Path, timeline: dict[str, Any]) -> Path:
    _ensure_shots(project, timeline); fps = int(timeline["canvas"]["fps"]); lines = [f"TITLE: {timeline['title']}", "FCM: NON-DROP FRAME", ""]; rec = 0
    def tc(frame: int) -> str:
        s, f = divmod(frame, fps); m, s = divmod(s, 60); h, m = divmod(m, 60); return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"
    for i, shot in enumerate(timeline["shots"], 1):
        frames = _shot_frames(shot, fps)
        lines += [f"{i:03d}  AX       V     C        {tc(0)} {tc(frames)} {tc(rec)} {tc(rec + frames)}", f"* FROM CLIP NAME: {shot['id']}", ""]
        rec += frames
    out = project / "handoff"; out.mkdir(exist_ok=True); path = out / "timeline.edl"; path.write_text("\n".join(lines), encoding="utf-8"); return path


RESOLVE_SCRIPT = r'''#!/usr/bin/env python3
import json, os, sys, time
try:
    import DaVinciResolveScript as dvr
except Exception as exc:
    print(json.dumps({"ok": False, "error": "cannot import Resolve API: " + str(exc)})); sys.exit(3)
resolve = dvr.scriptapp("Resolve")
if not resolve:
    print(json.dumps({"ok": False, "error": "Resolve is not running or external scripting is disabled"})); sys.exit(4)
config = json.load(open(sys.argv[1], encoding="utf-8"))
pm = resolve.GetProjectManager(); project = pm.CreateProject(config["project_name"])
if not project:
    print(json.dumps({"ok": False, "error": "CreateProject failed"})); sys.exit(5)
project.SetSettings({"timelineResolutionWidth": str(config["width"]), "timelineResolutionHeight": str(config["height"]), "timelineFrameRate": str(config["fps"]), "timelinePlaybackFrameRate": str(config["fps"]), "timelineSampleRate": "48000"})
pool = project.GetMediaPool(); paths = [c["path"] if isinstance(c, dict) else c for c in config["clips"]]
items = None
# A freshly created project can take a few seconds to expose its media pool in
# background mode. Retry only the idempotent import check, never the whole job.
for attempt in range(8):
    time.sleep(1.5)
    items = pool.ImportMedia([{"FilePath": p} for p in paths])
    if items is not None and len(items) == len(paths): break
if not items:
    # Resolve 21 background builds on some workstations expose the newer
    # MediaStorage path even when MediaPool.ImportMedia returns None.
    try:
        items = resolve.GetMediaStorage().AddItemListToMediaPool([{"media": p} for p in paths])
    except Exception as exc:
        print("MediaStorage fallback: " + str(exc), file=sys.stderr)
if not items or len(items) != len(paths):
    # Final fallback: let Resolve import the standards-based FCPXML directly.
    try:
        imported = pool.ImportTimelineFromFile(config["fcpxml"], {"timelineName": config["project_name"], "importSourceClips": True})
        if imported:
            project.SetCurrentTimeline(imported)
            print(json.dumps({"ok": True, "project": project.GetName(), "timeline": imported.GetName(), "mode": "FCPXML picture-lock timeline imported by Resolve"})); sys.exit(0)
    except Exception as exc:
        print("FCPXML fallback: " + str(exc), file=sys.stderr)
    print(json.dumps({"ok": False, "error": "ImportMedia returned no items after retries", "project": project.GetName(), "first_path": paths[0] if paths else ""})); sys.exit(6)
if len(items) != len(paths):
    print(json.dumps({"ok": False, "error": "ImportMedia count mismatch", "expected": len(paths), "actual": len(items)})); sys.exit(6)
time.sleep(1.0)
timeline = pool.CreateEmptyTimeline(config["project_name"])
if not timeline:
    print(json.dumps({"ok": False, "error": "CreateEmptyTimeline failed"})); sys.exit(7)
project.SetCurrentTimeline(timeline)
record = 0
for item, clip in zip(items, config["clips"]):
    # Resolve treats endFrame as the exclusive boundary for AppendClipInfo;
    # frames-1 shortened every clip by one in the first live smoke test.
    info = {"mediaPoolItem": item, "startFrame": 0, "endFrame": max(1, clip["frames"]), "mediaType": 1, "trackIndex": 1, "recordFrame": record}
    added = pool.AppendToTimeline([info])
    if not added:
        print(json.dumps({"ok": False, "error": "AppendToTimeline failed", "at": clip})); sys.exit(8)
    record += clip["frames"]
print(json.dumps({"ok": True, "project": project.GetName(), "timeline": timeline.GetName(), "clips": len(items), "mode": "picture-lock timeline created; master audio stem is work/mastered.wav"}))
'''


def prepare_resolve(project: Path, timeline: dict[str, Any]) -> tuple[Path, Path]:
    shots = _ensure_shots(project, timeline); out = project / "handoff"; out.mkdir(exist_ok=True); fps = int(timeline["canvas"]["fps"])
    fcpxml = export_fcpxml(project, timeline)
    config = {"project_name": (str(timeline["title"]) + " · Aesthetic Cut")[:80], "width": timeline["canvas"]["width"], "height": timeline["canvas"]["height"], "fps": fps, "fcpxml": str(fcpxml), "clips": [{"path": str(p), "frames": _shot_frames(s, fps)} for s, p in zip(timeline["shots"], shots)]}
    cfg_path = write_json(out / "resolve_job.json", config); script = write_text(out / "resolve_handoff.py", RESOLVE_SCRIPT); return script, cfg_path


def export_handoff(project_dir: str | Path, target: str, *, execute: bool = False) -> Path:
    project = Path(project_dir).expanduser().resolve(); timeline = read_json(project / "timeline.json")
    if target == "fcpxml": return export_fcpxml(project, timeline)
    if target == "edl": return export_edl(project, timeline)
    if target == "blender":
        script = Path(__file__).resolve().parents[1] / "blender_motion.py"
        out = project / "handoff" / "blender"; out.mkdir(parents=True, exist_ok=True)
        wrapper = write_text(out / "RUN_BLENDER.sh", "#!/bin/sh\nset -eu\nBLENDER=\"${BLENDER:-blender}\"\n\"$BLENDER\" --background --python " + shlex.quote(str(script)) + " -- --timeline " + shlex.quote(str(project / "timeline.json")) + " --output " + shlex.quote(str(out / "frames")) + "\n")
        wrapper.chmod(0o755)
        if execute:
            probe = probe_environment(); blender = probe["tools"].get("blender", {}).get("path")
            if not blender: raise DirectorError("未检测到 Blender。安装后重试，或保留 handoff/blender/RUN_BLENDER.sh 手动执行。")
            run([blender, "--background", "--python", str(script), "--", "--timeline", str(project / "timeline.json"), "--output", str(out / "frames")], timeout=3600)
        return out
    if target == "resolve":
        script, cfg = prepare_resolve(project, timeline)
        if not execute: return script
        probe = probe_environment(); rp = probe["tools"].get("davinci_resolve", {})
        if not rp.get("available"): raise DirectorError("未检测到 DaVinci Resolve。")
        interpreter = rp.get("embedded_python") or which("python3"); env = os.environ.copy(); env["RESOLVE_SCRIPT_API"] = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"; env["PYTHONPATH"] = env["RESOLVE_SCRIPT_API"] + "/Modules" + os.pathsep + env.get("PYTHONPATH", ""); env["RESOLVE_SCRIPT_LIB"] = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
        proc = subprocess.run([str(interpreter), str(script), str(cfg)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, timeout=120)
        log = project / "handoff" / "resolve_execute.log"; log.write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
        if proc.returncode != 0: raise DirectorError(f"Resolve 调用未完成（退出码 {proc.returncode}）。详见 {log}；可运行应用并允许 external scripting 后重试，或手动导入 {project / 'handoff' / 'timeline.fcpxml'}。")
        return log
    raise DirectorError(f"未知交接目标：{target}")
