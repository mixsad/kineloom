"""Small dependency-free utilities shared by the director CLI."""

from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence


class DirectorError(RuntimeError):
    """A user-correctable production error with a concise message."""


ENGINE_DIR = Path(__file__).resolve().parent
SKILL_DIR = ENGINE_DIR.parents[1]
ASSETS_DIR = SKILL_DIR / "assets"
RECIPES_PATH = ASSETS_DIR / "creative-recipes.json"


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def load_recipes() -> dict[str, Any]:
    return json.loads(RECIPES_PATH.read_text(encoding="utf-8"))


def read_json(path: str | os.PathLike[str]) -> Any:
    p = Path(path).expanduser()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DirectorError(f"找不到文件：{p}") from exc
    except json.JSONDecodeError as exc:
        raise DirectorError(f"JSON 格式错误：{p}（第 {exc.lineno} 行）") from exc


def write_json(path: str | os.PathLike[str], data: Any) -> Path:
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    # Atomic replace prevents an interrupted render from leaving half a timeline.
    fd, temp_name = tempfile.mkstemp(prefix=f".{p.name}.", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(temp_name, p)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return p


def write_text(path: str | os.PathLike[str], text: str) -> Path:
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def format_cmd(args: Sequence[Any]) -> str:
    return " ".join(shlex_quote(str(a)) for a in args)


def shlex_quote(value: str) -> str:
    # Compact display-only quoting; execution always uses subprocess argv lists.
    import shlex

    return shlex.quote(value)


def run(
    args: Sequence[Any],
    *,
    cwd: str | os.PathLike[str] | None = None,
    capture: bool = True,
    check: bool = True,
    timeout: float | None = None,
    input_bytes: bytes | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[Any]:
    cmd = [str(a) for a in args]
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            input=input_bytes,
            stdin=None if input_bytes is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
            timeout=timeout,
            check=False,
            env=merged_env,
        )
    except FileNotFoundError as exc:
        raise DirectorError(f"缺少可执行程序：{cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise DirectorError(f"命令超时（{timeout:.0f}s）：{cmd[0]}") from exc
    if check and proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", "replace") if isinstance(proc.stderr, bytes) else (proc.stderr or "")
        tail = stderr.strip().splitlines()[-12:]
        raise DirectorError(f"命令失败（退出码 {proc.returncode}）：{cmd[0]}\n" + "\n".join(tail))
    return proc


def decode(proc: subprocess.CompletedProcess[Any]) -> str:
    out = proc.stdout or b""
    if isinstance(out, bytes):
        return out.decode("utf-8", "replace").strip()
    return str(out).strip()


def which(name: str) -> str | None:
    found = shutil.which(name)
    return os.path.realpath(found) if found else None


def ffprobe_json(path: str | os.PathLike[str]) -> dict[str, Any]:
    proc = run(
        [
            which("ffprobe") or "ffprobe",
            "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ],
        timeout=25,
    )
    return json.loads(proc.stdout.decode("utf-8", "replace"))


def safe_float(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    raw = value.strip().lstrip("#")
    if len(raw) != 6:
        raise ValueError(f"Invalid RGB hex: {value}")
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def rgb_to_bgr(rgb: Iterable[int]) -> tuple[int, int, int]:
    r, g, b = rgb
    return int(b), int(g), int(r)


def relative_to_project(path: Path, project: Path) -> str:
    try:
        return str(path.resolve().relative_to(project.resolve()))
    except ValueError:
        return str(path.resolve())


def eprint(*args: Any) -> None:
    print(*args, file=sys.stderr, flush=True)
