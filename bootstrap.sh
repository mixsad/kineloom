#!/bin/sh
set -eu
SKILL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PYTHON=${PYTHON:-python3}

echo "KineLoom · 环境检查"
command -v "$PYTHON" >/dev/null 2>&1 || { echo "缺少 Python 3.9+"; exit 1; }
for bin in ffmpeg ffprobe; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    echo "缺少 $bin。macOS: brew install ffmpeg；Debian/Ubuntu: sudo apt install ffmpeg"
    exit 1
  fi
done

if "$PYTHON" - "$SKILL_DIR" <<'PY'
import importlib.util, sys
missing=[m for m in ('PIL','numpy','cv2','scipy') if not importlib.util.find_spec(m)]
if missing:
    print('缺少 Python 模块：'+', '.join(missing)); sys.exit(1)
PY
then
  "$PYTHON" "$SKILL_DIR/scripts/director.py" doctor
  exit 0
fi

echo "正在技能目录创建隔离环境 .venv 并安装 requirements.txt …"
"$PYTHON" -m venv "$SKILL_DIR/.venv"
"$SKILL_DIR/.venv/bin/python" -m pip install --upgrade pip
"$SKILL_DIR/.venv/bin/python" -m pip install -r "$SKILL_DIR/requirements.txt"
echo "完成。运行导演引擎请使用：$SKILL_DIR/.venv/bin/python $SKILL_DIR/scripts/director.py"
"$SKILL_DIR/.venv/bin/python" "$SKILL_DIR/scripts/director.py" doctor
