#!/bin/bash
# render.sh [文件路径]：生成带本机保存桥接的页面，并在浏览器打开。
set -euo pipefail

RES="$(cd "$(dirname "$0")" && pwd)"
BROWSER_ID="${LITEVIEWER_BROWSER:-com.google.Chrome}"
RUNTIME="${LITEVIEWER_PYTHON:-}"
if [ -z "$RUNTIME" ] && [ -f "$RES/python-path" ]; then
  RUNTIME=$(cat "$RES/python-path")
fi
if [ -z "$RUNTIME" ] || [ ! -x "$RUNTIME" ]; then
  echo "缺少 Lite Viewer 的 Python 3.12 虚拟环境，请重新运行 scripts/install.sh。" >&2
  exit 1
fi

args=(--render --resources "$RES")
if [ -n "${1:-}" ]; then args+=(--source "$1"); fi
out=$("$RUNTIME" "$RES/save_server.py" "${args[@]}")
if [ -n "${LITEVIEWER_DRY_RUN:-}" ]; then
  echo "$out"
else
  open -b "$BROWSER_ID" "$out" 2>/dev/null || open "$out"
fi
