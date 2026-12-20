"""Creative intake normalisation and human-readable brief rendering."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .common import DirectorError, load_recipes, now_iso, write_json, write_text


REQUIRED = ("duration", "orientation", "style", "color", "audience", "editing")


def _key_for(raw: str | int | float, table: dict[str, Any]) -> str:
    text = str(raw).strip()
    if text in table:
        return text
    lowered = text.casefold()
    for key, item in table.items():
        labels = [key, item.get("label", ""), item.get("en", "")]
        if any(lowered == str(label).casefold() for label in labels if label):
            return key
    raise DirectorError(f"未知选项「{text}」。可用值：{', '.join(table)}")


def _duration_seconds(value: Any) -> float:
    if isinstance(value, (int, float)):
        seconds = float(value)
    else:
        match = re.search(r"\d+(?:\.\d+)?", str(value))
        if not match:
            raise DirectorError("视频时长必须包含秒数，例如 15 或 30秒。")
        seconds = float(match.group())
        if "分钟" in str(value) or re.search(r"\bmin\b", str(value), re.I):
            seconds *= 60
    if not 3 <= seconds <= 600:
        raise DirectorError("成片时长需在 3–600 秒之间；更长项目请先拆成系列。")
    return seconds


def normalize_brief(raw: dict[str, Any], *, fill_optional: bool = True) -> dict[str, Any]:
    """Validate the six director questions and return a stable JSON brief.

    Missing answers stay missing unless a caller explicitly allows optional defaults.
    This prevents an agent from silently deciding the user's creative direction.
    """
    recipes = load_recipes()
    missing: list[str] = []
    brief: dict[str, Any] = {
        "schema_version": "1.0",
        "project": {
            "name": str((raw.get("project") or {}).get("name") or raw.get("name") or raw.get("title") or "未命名视频"),
            "created_at": str((raw.get("project") or {}).get("created_at") or raw.get("created_at") or now_iso()),
            "language": str((raw.get("project") or {}).get("language") or raw.get("language") or "zh-CN"),
        },
    }

    for field in REQUIRED:
        value = raw.get(field)
        if field == "duration" and value in (None, ""):
            value = raw.get("duration_sec")
        if value in (None, ""):
            missing.append(field)
    if missing:
        raise DirectorError("创意访谈尚未完成，缺少：" + "、".join(missing))

    brief["duration_sec"] = _duration_seconds(raw.get("duration", raw.get("duration_sec")))
    brief["orientation"] = _key_for(raw["orientation"], recipes["orientations"])
    brief["style"] = _key_for(raw["style"], recipes["styles"])
    brief["color"] = _key_for(raw.get("color", raw.get("palette")), recipes["palettes"])
    brief["audience"] = _key_for(raw["audience"], recipes["audiences"])
    brief["editing"] = _key_for(raw["editing"], recipes["edits"])

    choices = raw.get("choices") if isinstance(raw.get("choices"), dict) else {}
    brief["choice_labels"] = {
        "duration": f"{brief['duration_sec']:g} 秒",
        "orientation": recipes["orientations"][brief["orientation"]]["label"],
        "style": recipes["styles"][brief["style"]]["label"],
        "color": recipes["palettes"][brief["color"]]["label"],
        "audience": recipes["audiences"][brief["audience"]]["label"],
        "editing": recipes["edits"][brief["editing"]]["label"],
    }

    copy_raw = raw.get("copy") if isinstance(raw.get("copy"), dict) else {}
    copy = {
        "subject": str(copy_raw.get("subject") or raw.get("subject") or ""),
        "hook": str(copy_raw.get("hook") or raw.get("hook_text") or ""),
        "turn": str(copy_raw.get("turn") or raw.get("turn_text") or ""),
        "payoff": str(copy_raw.get("payoff") or raw.get("payoff_text") or ""),
        "cta": str(copy_raw.get("cta") or raw.get("cta_text") or ""),
    }
    brief["copy"] = copy

    assets_raw = raw.get("assets") or []
    if isinstance(assets_raw, str):
        assets_raw = [assets_raw]
    brief["assets"] = [str(Path(a).expanduser()) for a in assets_raw if str(a).strip()]
    brief["reference"] = str(raw.get("reference") or "")
    brief["platform"] = str(raw.get("platform") or "")
    brief["captions"] = str(raw.get("captions") or "burned_zh")  # burned_zh | srt_only | none
    brief["music_mode"] = str(raw.get("music_mode") or ("provided" if raw.get("music") else "original"))
    brief["music"] = str(raw.get("music") or "")
    brief["voiceover"] = str(raw.get("voiceover") or "")
    brief["tool_policy"] = str(raw.get("tool_policy") or "auto")
    brief["allow_generative"] = bool(raw.get("allow_generative", False))
    brief["allow_paid"] = bool(raw.get("allow_paid", False))
    brief["upload_user_media"] = bool(raw.get("upload_user_media", False))
    brief["aspect_override"] = raw.get("aspect_override") or ""
    brief["notes"] = str(raw.get("notes") or "")

    if fill_optional:
        brief.setdefault("approved", bool(raw.get("approved", False)))
    return brief


def brief_markdown(brief: dict[str, Any]) -> str:
    recipes = load_recipes()
    style = recipes["styles"][brief["style"]]
    palette = recipes["palettes"][brief["color"]]
    audience = recipes["audiences"][brief["audience"]]
    editing = recipes["edits"][brief["editing"]]
    orient = recipes["orientations"][brief["orientation"]]
    lines = [
        f"# 创作简报 · {brief['project']['name']}",
        "",
        f"- **片长**：{brief['duration_sec']:g} 秒",
        f"- **画幅**：{orient['label']} · {orient['width']}×{orient['height']} · {orient['fps']}fps",
        f"- **风格**：{style['label']}（{style['en']}）",
        f"- **色彩**：{palette['label']} — {palette['description']}",
        f"- **人群**：{audience['label']} — {audience['need']}",
        f"- **手法**：{editing['label']} — {editing['thesis']}",
        "",
        "## 导演定调",
        "",
        style["thesis"],
        "",
        f"面向{audience['label']}，语气{audience['tone']}。{audience['copy']}",
        "",
        "## 视觉 token",
        "",
        "| 角色 | 色值 |",
        "|---|---|",
    ]
    names = ["暗场", "中间调", "主光/主色", "能量/强调", "纸白/高光"]
    for name, swatch in zip(names, palette["swatches"]):
        lines.append(f"| {name} | `{swatch}` |")
    lines += [
        "",
        f"字体策略：{style['type']['display']} / tracking {style['type']['tracking']} / {style['type']['case']}。",
        "",
        "## 必须保留 / 避免",
        "",
    ]
    lines += [f"- 保留：{h}" for h in style["hook"]]
    lines += [f"- 避免：{p}" for p in style["pitfalls"]]
    if brief["copy"]["subject"]:
        lines += ["", f"主题：{brief['copy']['subject']}"]
    return "\n".join(lines) + "\n"


def save_brief(project_dir: str | Path, raw: dict[str, Any]) -> tuple[dict[str, Any], Path, Path]:
    brief = normalize_brief(raw)
    project = Path(project_dir).expanduser().resolve()
    project.mkdir(parents=True, exist_ok=True)
    for sub in ("assets", "work", "renders", "qa", "delivery"):
        (project / sub).mkdir(exist_ok=True)
    brief_path = write_json(project / "creative_brief.json", brief)
    md_path = write_text(project / "CREATIVE_BRIEF.md", brief_markdown(brief))
    return brief, brief_path, md_path
