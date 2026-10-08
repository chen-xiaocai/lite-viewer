#!/bin/bash
# 用法：render.sh <文件路径>
# 把文件内容（base64）嵌进 viewer 页面，写到缓存目录，再用浏览器打开。
set -u

RES="$(cd "$(dirname "$0")" && pwd)"
CACHE="$HOME/Library/Caches/LiteViewer"
LIMIT=$((64 * 1024 * 1024))
BROWSER_ID="${LITEVIEWER_BROWSER:-com.google.Chrome}"

src="$1"
mkdir -p "$CACHE"
# 清理一天前的旧页面，防止缓存无限增长
find "$CACHE" -name 'v-*.html' -mtime +1 -delete 2>/dev/null

size=$(stat -f %z "$src")
mtime=$(stat -f %m "$src")
truncated=0
[ "$size" -gt "$LIMIT" ] && truncated=1

case "$(printf '%s' "${src##*.}" | tr '[:upper:]' '[:lower:]')" in
  png|jpg|jpeg|gif|webp|bmp|ico|avif|apng) embed=0 ;;  # 图片直接用 file:// 引用，不用嵌入
  *) embed=1 ;;
esac

out="$CACHE/v-$(date +%s)-$$.html"
{
  cat "$RES/head.html"
  printf '<script type="text/plain" id="lv-doc" data-path="%s" data-size="%s" data-mtime="%s" data-truncated="%s" data-limit="%s">' \
    "$(printf '%s' "$src" | base64 | tr -d '\n')" "$size" "$mtime" "$truncated" "$LIMIT"
  if [ "$embed" = 1 ]; then
    head -c "$LIMIT" "$src" | base64
  fi
  printf '</script>\n'
  cat "$RES/tail.html"
} > "$out"

if [ -n "${LITEVIEWER_DRY_RUN:-}" ]; then
  echo "$out"
else
  open -b "$BROWSER_ID" "$out" 2>/dev/null || open "$out"
fi
