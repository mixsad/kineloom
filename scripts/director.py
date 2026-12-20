#!/usr/bin/env python3
"""Command line entry point for KineLoom."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from aesthetic_engine import __version__
from aesthetic_engine.brief import REQUIRED, normalize_brief, save_brief
from aesthetic_engine.common import ASSETS_DIR, DirectorError, eprint, load_recipes, now_iso, read_json, write_json, write_text


def _progress(stage: str, message: str, fraction: float) -> None:
    bar_len = 24
    filled = int(round(bar_len * max(0.0, min(1.0, fraction))))
    bar = "█" * filled + "░" * (bar_len - filled)
    print(f"[{bar}] {stage:<9} {message}", file=sys.stderr, flush=True)


def cmd_catalog(args: argparse.Namespace) -> int:
    r = load_recipes()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2)); return 0
    print("KineLoom · 创意选项目录\n")
    print("画幅：" + " / ".join(f"{k}={v['label']}" for k, v in r["orientations"].items()))
    print("片长：" + " / ".join(f"{k}s={v['label']}" for k, v in r["durations"].items()))
    print("\n风格 STYLE")
    for k, v in r["styles"].items(): print(f"  {k:<18} {v['label']} — {v['thesis']}")
    print("\n色彩 COLOR")
    for k, v in r["palettes"].items(): print(f"  {k:<18} {v['label']} {' '.join(v['swatches'])} — {v['description']}")
    print("\n人群 AUDIENCE")
    for k, v in r["audiences"].items(): print(f"  {k:<22} {v['label']} — {v['need']}")
    print("\n手法 EDITING")
    for k, v in r["edits"].items(): print(f"  {k:<22} {v['label']} — {v['thesis']}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from aesthetic_engine.probe import probe_environment, probe_text, save_probe
    report = probe_environment()
    if args.project:
        save_probe(args.project, report)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(probe_text(report))
    return 0 if report["resources"]["core_ready"] else 2


def cmd_intake(args: argparse.Namespace) -> int:
    from intake_server import serve_intake
    raw = serve_intake(Path(args.out).expanduser().resolve(), port=args.port, open_browser=not args.no_open, timeout=args.timeout, demo=args.demo)
    brief, brief_path, md_path = save_brief(args.out, raw)
    print(f"✓ 创意访谈已保存：{brief_path}")
    print(f"✓ 创作简报：{md_path}")
    return 0


def _load_or_create_brief(project: Path, brief_file: str | None, name: str | None) -> dict[str, Any]:
    if brief_file:
        raw = read_json(brief_file)
        if name: raw.setdefault("project", {}).setdefault("name", name)
        brief, _, _ = save_brief(project, raw)
        return brief
    path = project / "creative_brief.json"
    if not path.exists():
        raise DirectorError(f"尚未完成创意访谈，找不到 {path}。请先运行 intake，或传入 --brief。")
    return normalize_brief(read_json(path))


def cmd_plan(args: argparse.Namespace) -> int:
    from aesthetic_engine.media_analysis import analyze_assets
    from aesthetic_engine.planner import make_timeline, save_timeline, validate_timeline
    project = Path(args.project).expanduser().resolve(); project.mkdir(parents=True, exist_ok=True)
    brief = _load_or_create_brief(project, args.brief, args.name)
    manifest = analyze_assets(project, brief) if not args.no_assets else {"assets": []}
    highlight_path = project / "highlight_manifest.json"
    if highlight_path.exists():
        highlights = read_json(highlight_path)
        covered = {str(Path(a.get("path", "")).expanduser().resolve()) for a in highlights.get("assets", [])}
        originals = [a for a in manifest.get("assets", []) if not (a.get("type") == "video" and str(Path(a.get("path", "")).resolve()) in covered)]
        manifest["longform_assets"] = len(highlights.get("assets", [])); manifest["assets"] = originals + list(highlights.get("assets", []))
        eprint(f"✓ 已合并长视频高光候选：{len(highlights.get('assets', []))} 段")
    if manifest.get("assets") and not manifest.get("longform_assets"):
        from aesthetic_engine.media_analysis import write_semantic_review
        review = write_semantic_review(project, manifest)
        eprint(f"✓ 素材语义审阅包：{review['directory']}（有标注时写入 semantic_annotations.json 后重跑 plan）")
    beat_analysis = None
    if brief.get("music_mode") == "provided":
        from aesthetic_engine.beat_tracker import analyze_to_file
        recipes = load_recipes(); hint = recipes["styles"][brief["style"]]["bpm"]
        music_path = Path(brief.get("music", "")).expanduser()
        if not music_path.is_absolute(): music_path = (project / music_path).resolve()
        if not music_path.exists(): raise DirectorError(f"找不到提供的音乐：{music_path}")
        beat_analysis = analyze_to_file(music_path, project / "beats.json", duration=brief["duration_sec"], hint_bpm=hint, source="provided")
        eprint(f"✓ Beat tracker：{beat_analysis['bpm']:.2f} BPM · 置信度 {beat_analysis['bpm_confidence']:.2f} · {beat_analysis['beat_source']} · {len(beat_analysis['beats'])} beats")
    timeline = make_timeline(brief, manifest, beat_analysis)
    errors = validate_timeline(timeline)
    if errors:
        raise DirectorError("时间线验证失败：\n- " + "\n- ".join(errors))
    save_timeline(project, timeline)
    eprint(f"✓ 已生成 {len(timeline['shots'])} 个镜头 · {timeline['duration']:g}s · {timeline['canvas']['width']}×{timeline['canvas']['height']} · {timeline['style']['bpm']:g} BPM · {timeline['production_notes']['source']}")
    return 0


def cmd_beats(args: argparse.Namespace) -> int:
    from aesthetic_engine.beat_tracker import analyze_to_file, track_beats
    if args.output:
        report = analyze_to_file(args.audio, args.output, duration=args.duration, hint_bpm=args.hint_bpm, source="cli")
    else:
        report = track_beats(args.audio, duration=args.duration, hint_bpm=args.hint_bpm); report["source"] = "cli"
    print(json.dumps({k: v for k, v in report.items() if k not in ("beats", "beat_strengths", "energy_curve")}, ensure_ascii=False, indent=2))
    print(f"beats: {len(report.get('beats', []))} · downbeats: {len(report.get('downbeats', []))}")
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    from aesthetic_engine.longform import save_longform_report, scan_long_video, write_longform_review
    report = scan_long_video(args.video, target_duration=args.target_duration, clip_length=args.clip_length, min_scene=args.min_scene, sample_fps=args.sample_fps, annotations=args.annotations, transcript=args.transcript)
    out = save_longform_report(report, args.output)
    review_files = write_longform_review(report, Path(out).parent / "longform_review")
    print(f"✓ 扫描 {report['duration']:.1f}s → {len(report['scenes'])} 个场景 → {len(report['highlights'])} 个高光候选")
    print(f"✓ 报告：{out}")
    print(f"✓ 镜头清单：{Path(out).parent / 'highlight_manifest.json'}")
    print(f"✓ 语义审阅图：{len(review_files)} 张 → {Path(out).parent / 'longform_review'}")
    for h in report["highlights"][:8]: print(f"  #{h['rank']} {h['scene_id']} {h['start']:.2f}–{h['end']:.2f}s peak {h['action_peak_time']:.2f}s score {h['score']:.3f} {','.join(h['reasons'][:4])}")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    from aesthetic_engine.media_analysis import analyze_assets, write_semantic_review
    project = Path(args.project).expanduser().resolve(); brief = _load_or_create_brief(project, None, None)
    manifest = analyze_assets(project, brief); review = write_semantic_review(project, manifest)
    print(f"✓ 语义审阅图：{len(review['sheets'])} 张 → {review['directory']}")
    print(f"✓ 标注模板：{review['template']}")
    print("查看审阅图后另存 semantic_annotations.json，再运行 plan；未标注时使用低层自动线索与主体框提案。")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    from aesthetic_engine.planner import validate_timeline
    from aesthetic_engine.renderer import render_final
    project = Path(args.project).expanduser().resolve()
    timeline = read_json(project / "timeline.json")
    errors = validate_timeline(timeline)
    if errors:
        raise DirectorError("时间线无效：\n- " + "\n- ".join(errors))
    start = time.time()
    final, manifest = render_final(timeline, project, output=args.output, progress=None if args.quiet else _progress)
    manifest["render_seconds"] = round(time.time() - start, 2)
    write_json(project / "renders" / "render_manifest.json", manifest)
    print(f"✓ 成片：{final}")
    return 0


def cmd_qa(args: argparse.Namespace) -> int:
    from aesthetic_engine.qa import run_qa
    report = run_qa(args.project, video=args.video)
    print(f"{'✓ 技术质检通过' if report['technical_pass'] else '✗ 技术质检发现问题'} · {report['video']}")
    if report["container"].get("audio_codec"):
        print(f"  {report['container']['width']}×{report['container']['height']} · {report['container']['fps']}fps · {report['container']['duration_sec']:.3f}s · {report['loudness'].get('integrated_lufs')} LUFS · TP {report['loudness'].get('true_peak_dbtp')} dBTP")
    else:
        print(f"  {report['container']['width']}×{report['container']['height']} · {report['container']['fps']}fps · {report['container']['duration_sec']:.3f}s · 无音轨（请求静音母版）")
    print(f"  联系表：{report['contact_sheet']['path']}")
    return 0 if report["technical_pass"] else 2


def cmd_package(args: argparse.Namespace) -> int:
    from aesthetic_engine.exporter import package_deliverables
    out = package_deliverables(args.project)
    print(f"✓ 交付包：{out}")
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    from aesthetic_engine.exporter import export_handoff
    out = export_handoff(args.project, args.target, execute=args.execute)
    print(f"✓ {args.target} 交接：{out}")
    return 0


def cmd_smoke(args: argparse.Namespace) -> int:
    # Tiny deterministic fixture useful during installation; it does not touch user projects.
    tmp = Path(args.out).expanduser().resolve(); tmp.mkdir(parents=True, exist_ok=True)
    raw = {"project": {"name": "Smoke · Night Pulse"}, "duration": 4, "orientation": "horizontal", "style": "velocity_noir", "color": "neon_noir", "audience": "car_enthusiasts", "editing": "beat_fastcut", "copy": {"subject": "Night Pulse", "hook": "NIGHT / PULSE", "payoff": "OWN THE NIGHT", "cta": "MADE TO MOVE"}}
    brief, _, _ = save_brief(tmp, raw)
    from aesthetic_engine.planner import make_timeline, save_timeline
    timeline = make_timeline(brief, {"assets": []}); save_timeline(tmp, timeline)
    from aesthetic_engine.renderer import render_final
    final, _ = render_final(timeline, tmp, progress=_progress if args.verbose else None)
    print(final)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="director.py", description="KineLoom · AI 自动剪辑导演引擎", formatter_class=argparse.RawDescriptionHelpFormatter, epilog="典型流程：intake → doctor → plan → render → qa → package")
    p.add_argument("--version", action="version", version=f"kineloom {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("catalog", help="查看/导出风格、色彩、人群与剪辑手法目录"); c.add_argument("--json", action="store_true"); c.set_defaults(func=cmd_catalog)
    d = sub.add_parser("doctor", help="检测 FFmpeg、Blender、DaVinci Resolve、Remotion 等能力"); d.add_argument("--project"); d.add_argument("--json", action="store_true"); d.set_defaults(func=cmd_doctor)
    i = sub.add_parser("intake", help="打开本地图形化创意访谈，收集六项必答"); i.add_argument("--out", required=True); i.add_argument("--port", type=int, default=0); i.add_argument("--no-open", action="store_true"); i.add_argument("--timeout", type=int, default=1800); i.add_argument("--demo", action="store_true", help="自动化验收用：立即返回示例答案"); i.set_defaults(func=cmd_intake)
    pl = sub.add_parser("plan", help="分析素材并将简报拆成节拍时间线"); pl.add_argument("--project", "--out", dest="project", required=True); pl.add_argument("--brief"); pl.add_argument("--name"); pl.add_argument("--no-assets", action="store_true"); pl.set_defaults(func=cmd_plan)
    bt = sub.add_parser("beats", help="从歌曲/视频音轨提取 BPM、拍点、强拍与能量曲线"); bt.add_argument("--audio", required=True); bt.add_argument("--output"); bt.add_argument("--duration", type=float); bt.add_argument("--hint-bpm", type=float); bt.set_defaults(func=cmd_beats)
    rv = sub.add_parser("review", help="为素材生成语义审阅图、主体框提案与标注模板"); rv.add_argument("--project", required=True); rv.set_defaults(func=cmd_review)
    sc = sub.add_parser("scan", help="扫描长视频：场景切分、运动峰值、音频能量与高光候选"); sc.add_argument("--video", required=True); sc.add_argument("--output", required=True); sc.add_argument("--target-duration", type=float, default=30.0); sc.add_argument("--clip-length", type=float, default=3.0); sc.add_argument("--min-scene", type=float, default=1.2); sc.add_argument("--sample-fps", type=float, default=4.0); sc.add_argument("--annotations"); sc.add_argument("--transcript"); sc.set_defaults(func=cmd_scan)
    r = sub.add_parser("render", help="渲染镜头、合成原创建模音轨并封装成片"); r.add_argument("--project", required=True); r.add_argument("--output"); r.add_argument("--quiet", action="store_true"); r.set_defaults(func=cmd_render)
    q = sub.add_parser("qa", help="技术质检、响度测量并导出联系表"); q.add_argument("--project", required=True); q.add_argument("--video"); q.set_defaults(func=cmd_qa)
    pk = sub.add_parser("package", help="整理成片、字幕、封面、源码与报告为交付包"); pk.add_argument("--project", required=True); pk.set_defaults(func=cmd_package)
    h = sub.add_parser("handoff", help="交给 Resolve/剪映/FCP/Premiere 可导入的工程或 Blender"); h.add_argument("--project", required=True); h.add_argument("--target", choices=("resolve", "fcpxml", "edl", "blender"), required=True); h.add_argument("--execute", action="store_true", help="对 Resolve/Blender 真正调用本机程序"); h.set_defaults(func=cmd_handoff)
    sm = sub.add_parser("smoke", help="渲染 4 秒离线冒烟片验证引擎"); sm.add_argument("--out", required=True); sm.add_argument("--verbose", action="store_true"); sm.set_defaults(func=cmd_smoke)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser(); args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except DirectorError as exc:
        eprint(f"✗ {exc}")
        return 2
    except KeyboardInterrupt:
        eprint("已取消。"); return 130


if __name__ == "__main__":
    raise SystemExit(main())
