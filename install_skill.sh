#!/bin/sh
set -eu
SKILL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
CODEX_ROOT=${CODEX_HOME:-"$HOME/.codex"}
TARGET="$CODEX_ROOT/skills/kineloom"
mkdir -p "$CODEX_ROOT/skills"
if [ -L "$TARGET" ]; then
  CURRENT=$(readlink "$TARGET")
  if [ "$CURRENT" = "$SKILL_DIR" ]; then echo "已安装：$TARGET → $SKILL_DIR"; exit 0; fi
  echo "发现指向其他位置的同名路径：$CURRENT。未覆盖。"; exit 1
fi
if [ -e "$TARGET" ]; then echo "已存在非链接路径 $TARGET；未覆盖。"; exit 1; fi
ln -s "$SKILL_DIR" "$TARGET"
echo "已安装：$TARGET → $SKILL_DIR"
echo '重开会话后可用 $kineloom 或中文描述触发；显示名：KineLoom'
