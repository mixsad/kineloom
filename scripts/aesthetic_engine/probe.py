"""Inspect the local post-production workstation without revealing secrets."""

from __future__ import annotations

import importlib.util
import os
import platform
import re
import sys
from pathlib import Path
from typing import Any

from .common import SKILL_DIR, decode, now_iso, run, which, write_json


def _first_existing(paths: list[str]) -> str | None:
    for raw in paths:
        p = Path(os.path.expandvars(os.path.expanduser(raw)))
        if p.exists():
            return str(p)
    return None


def _version(command: list[str], pattern: str) -> str | None:
    try:
        proc = run(command, capture=True, check=False, timeout=8)
        text = (decode(proc) or "") + " " + (proc.stderr or b"").decode("utf-8", "replace")
        found = re.search(pattern, text, re.I)
        return found.group(1) if found else None
    except Exception:
        return None


def probe_environment() -> dict[str, Any]:
    ffmpeg_path = which("ffmpeg")
    ffprobe_path = which("ffprobe")
    tool: dict[str, Any] = {
        "schema_version": "1.0",
        "checked_at": now_iso(),
        "system": {"platform": platform.system(), "machine": platform.machine(), "python": platform.python_version()},
        "tools": {},
        "resources": {},
    }
    filters: set[str] = set()
    encoders: set[str] = set()
    if ffmpeg_path:
        version = _version([ffmpeg_path, "-version"], r"ffmpeg version\s+(\S+)")
        listing = run([ffmpeg_path, "-hide_banner", "-filters"], check=False, timeout=15).stdout.decode("utf-8", "replace")
        for line in listing.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] != "Filters:":
                filters.add(parts[1])
        enc = run([ffmpeg_path, "-hide_banner", "-encoders"], check=False, timeout=15).stdout.decode("utf-8", "replace")
        for line in enc.splitlines():
            parts = line.split()
            if len(parts) >= 2 and len(parts[0]) == 6:
                encoders.add(parts[1])
        tool["tools"]["ffmpeg"] = {"available": True, "path": ffmpeg_path, "version": version}
    else:
        tool["tools"]["ffmpeg"] = {"available": False}

    tool["tools"]["ffprobe"] = {"available": bool(ffprobe_path), "path": ffprobe_path}
    modules = {name: bool(importlib.util.find_spec(name)) for name in ("PIL", "numpy", "cv2", "scipy", "yaml", "torch", "librosa", "moviepy")}
    tool["resources"]["python_modules"] = modules
    tool["resources"]["ffmpeg_filters"] = {name: name in filters for name in ("eq", "colorbalance", "vignette", "noise", "xfade", "zoompan", "loudnorm", "ebur128", "drawtext", "subtitles", "rubberband", "minterpolate")}
    tool["resources"]["ffmpeg_encoders"] = {name: name in encoders for name in ("libx264", "libx265", "libvpx-vp9", "prores_ks", "h264_videotoolbox", "aac")}

    blender_path = which("blender") or _first_existing([
        "/Applications/Blender.app/Contents/MacOS/Blender",
        "~/Applications/Blender.app/Contents/MacOS/Blender",
        "C:/Program Files/Blender Foundation/Blender/Blender.exe",
        "/usr/bin/blender",
        "/snap/bin/blender",
    ])
    tool["tools"]["blender"] = {"available": bool(blender_path), "path": blender_path, "version": _version([blender_path, "--version"], r"Blender\s+([\d.]+)") if blender_path else None}

    resolve_path = _first_existing([
        "/Applications/DaVinci Resolve/DaVinci Resolve.app",
        "~/Applications/DaVinci Resolve/DaVinci Resolve.app",
        "C:/Program Files/Blackmagic Design/DaVinci Resolve/Resolve.exe",
        "/opt/resolve/bin/resolve",
    ])
    resolve_python = _first_existing([
        "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Applications/ResolvePython",
        "~/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Applications/ResolvePython",
    ])
    resolve_api = _first_existing([
        "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules/DaVinciResolveScript.py",
        "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Resources/ResolvePython/lib/modules/DaVinciResolveScript.py",
    ])
    tool["tools"]["davinci_resolve"] = {"available": bool(resolve_path), "path": resolve_path, "embedded_python": resolve_python, "script_api": bool(resolve_api or resolve_python), "note": "外部脚本还需在 Resolve 偏好设置中允许本地脚本；适配器也会导出可手动导入的 FCPXML。"}

    remotion_cli = _first_existing([
        str(SKILL_DIR.parents[2] / "node_modules/.bin/remotion") if len(SKILL_DIR.parents) > 2 else "/nonexistent",
        "/opt/homebrew/bin/remotion",
    ]) or which("remotion")
    tool["tools"]["remotion"] = {"available": bool(remotion_cli), "cli": remotion_cli, "note": "已有工程/CLI 时使用该项目自己的 composition；本引擎不自动安装 Node 依赖，也不改用户项目。"}

    env_candidates = ["REPLICATE_API_TOKEN", "FAL_KEY", "RUNWAY_API_SECRET", "KLING_ACCESS_KEY", "KLING_SECRET_KEY", "ARK_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "FICPE_API_KEY"]
    tool["resources"]["generation_api_configured"] = {name: bool(os.environ.get(name)) for name in env_candidates}
    comfy = os.environ.get("COMFYUI_URL", "")
    tool["resources"]["comfyui_url"] = comfy if re.match(r"^https?://(localhost|127\.0\.0\.1)", comfy) else ("configured_remote" if comfy else "")
    tool["resources"]["local_models"] = []

    # Fonts are discovered at runtime; the skill ships no proprietary system font.
    font_roots = [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts", Path("/usr/share/fonts"), Path("C:/Windows/Fonts")]
    fonts: list[str] = []
    for root in font_roots:
        if root.exists():
            for ext in ("*.ttf", "*.ttc", "*.otf"):
                fonts.extend(str(p) for p in root.rglob(ext))
    asset_fonts = list((SKILL_DIR / "assets" / "fonts").glob("*")) if (SKILL_DIR / "assets" / "fonts").exists() else []
    tool["resources"]["fonts"] = [str(p) for p in asset_fonts] + sorted(fonts)[:250]

    core = bool(ffmpeg_path and ffprobe_path and modules["PIL"] and modules["numpy"] and modules["cv2"] and modules["scipy"])
    tool["resources"]["core_ready"] = core
    tool["resources"]["recommended_renderer"] = "resolve" if (resolve_path and os.environ.get("AESTHETIC_FORCE_RESOLVE") == "1") else "ffmpeg"
    return tool


def save_probe(project_dir: str | Path, report: dict[str, Any] | None = None) -> tuple[dict[str, Any], Path]:
    data = report or probe_environment()
    path = write_json(Path(project_dir).expanduser().resolve() / "capabilities.json", data)
    return data, path


def probe_text(report: dict[str, Any]) -> str:
    rows = [f"KineLoom workstation · {report['checked_at']}", ""]
    for name, info in report["tools"].items():
        flag = "✓" if info.get("available") else "–"
        detail = info.get("version") or info.get("path") or info.get("cli") or ""
        rows.append(f"{flag} {name:<16} {detail}")
    mods = report["resources"]["python_modules"]
    rows.append("✓ Python modules    " + ", ".join(k for k, v in mods.items() if v))
    rows.append(f"Core renderer ready: {report['resources']['core_ready']}")
    return "\n".join(rows) + "\n"
