#!/usr/bin/env python3
"""Local-only web intake studio used when a native structured-question tool is unavailable."""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from aesthetic_engine.brief import save_brief
from aesthetic_engine.common import ASSETS_DIR, DirectorError, now_iso


STUDIO_DIR = ASSETS_DIR / "intake-studio"


class IntakeHandler(BaseHTTPRequestHandler):
    server: "IntakeServer"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code); self.send_header("Content-Type", content_type); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/favicon.ico":
            self._send(204, b"", "image/x-icon"); return
        if path == "/api/catalog":
            self._send(200, json.dumps(self.server.catalog, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"); return
        name = "index.html" if path in ("/", "") else path.lstrip("/")
        if "/" in name or name.startswith("."):
            self._send(404, b"not found", "text/plain"); return
        file = STUDIO_DIR / name
        if not file.is_file():
            self._send(404, b"not found", "text/plain"); return
        ctype = mimetypes.guess_type(str(file))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, file.read_bytes(), ctype)

    def do_POST(self) -> None:
        if self.path != "/api/submit":
            self._send(404, b'{"error":"not found"}', "application/json"); return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                raise DirectorError("提交内容为空或过大")
            raw = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(raw, dict):
                raise DirectorError("提交内容必须是 JSON object")
            # This schema is the contract boundary with browser input.
            cleaned = {
                "schema_version": "1.0", "source": "kineloom intake-studio", "submitted_at": raw.get("submitted_at") or now_iso(),
                "duration": raw.get("duration"), "orientation": raw.get("orientation"), "style": raw.get("style"), "color": raw.get("color"), "audience": raw.get("audience"), "editing": raw.get("editing"),
                "copy": raw.get("copy") if isinstance(raw.get("copy"), dict) else {}, "notes": str(raw.get("notes") or ""), "project": raw.get("project") if isinstance(raw.get("project"), dict) else {},
                "captions": "burned_zh", "music_mode": "original", "tool_policy": "auto", "allow_generative": False, "allow_paid": False,
            }
            brief, brief_path, _ = save_brief(self.server.output_dir, cleaned)
            self.server.result = cleaned
            response = {"ok": True, "brief": brief, "path": str(brief_path)}
            self._send(200, json.dumps(response, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            # Let the response flush before closing the single-purpose local server.
            threading.Timer(0.75, self.server.shutdown).start()
        except Exception as exc:
            payload = {"ok": False, "error": str(exc)}
            self._send(400, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")


class IntakeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], output_dir: Path, catalog: dict[str, Any]):
        super().__init__(address, IntakeHandler); self.output_dir = output_dir; self.catalog = catalog; self.result = None


DEMO_SUBMISSION = {
    "schema_version": "1.0", "source": "intake-demo", "submitted_at": "2026-12-21T00:00:00+08:00", "duration": 15, "orientation": "vertical", "style": "velocity_noir", "color": "neon_noir", "audience": "car_enthusiasts", "editing": "beat_fastcut",
    "project": {"name": "夜行脉冲 · Neon Velocity"}, "copy": {"subject": "电动轿跑的城市夜行", "hook": "NIGHT / IN / MOTION", "turn": "LIGHT / BECOMES / SPEED", "payoff": "OWN / THE / NIGHT", "cta": "FEEL EVERY FRAME"}, "notes": "离线原创概念片；验证六问 → 风格匹配 → 渲染 → 质检全链路。", "captions": "burned_zh", "music_mode": "original", "tool_policy": "auto",
}


def serve_intake(output_dir: Path, *, port: int = 0, open_browser: bool = True, timeout: int = 1800, demo: bool = False) -> dict[str, Any]:
    if demo:
        return DEMO_SUBMISSION
    from aesthetic_engine.common import load_recipes
    output_dir.mkdir(parents=True, exist_ok=True)
    server = IntakeServer(("127.0.0.1", port), output_dir, load_recipes())
    actual_port = int(server.server_address[1]); url = f"http://127.0.0.1:{actual_port}/"
    expired = {"expired": True}
    timer = threading.Timer(float(timeout), lambda: (setattr(server, "result", expired), server.shutdown())); timer.daemon = True; timer.start()
    print(f"INTAKE_URL={url}", flush=True)
    print("请在浏览器完成六个问题；完成后本命令会自动保存 creative_brief.json 并退出。", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever(poll_interval=0.15)
    finally:
        timer.cancel(); server.server_close()
    if server.result == expired:
        raise DirectorError("访谈超时，未保存。可以重新运行 intake。")
    if not server.result:
        raise DirectorError("访谈被中断，未收到答案。")
    return server.result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="KineLoom · 本地图形化访谈室"); ap.add_argument("--out", required=True); ap.add_argument("--port", type=int, default=0); ap.add_argument("--no-open", action="store_true"); ap.add_argument("--timeout", type=int, default=1800); ap.add_argument("--demo", action="store_true"); ns = ap.parse_args()
    raw = serve_intake(Path(ns.out).expanduser().resolve(), port=ns.port, open_browser=not ns.no_open, timeout=ns.timeout, demo=ns.demo); brief, p, _ = save_brief(ns.out, raw); print(p)
