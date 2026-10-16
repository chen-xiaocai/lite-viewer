#!/bin/bash
# 编译 Lite Viewer.app 到 ~/Applications，并（可选）把文本类文件的默认打开方式设为它。
# 只用系统自带工具：osacompile / PlistBuddy / codesign / lsregister / osascript(JXA)，不需要 Xcode。
#
# 用法：
#   scripts/install.sh                 编译安装 + 设置默认打开方式
#   scripts/install.sh --no-default    只编译安装
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$HOME/Applications/Lite Viewer.app"
BUNDLE_ID="local.liteviewer"
PB=/usr/libexec/PlistBuddy
LSREGISTER=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister

# 交给 Lite Viewer 的扩展名（文本、数据、配置、常见代码、图片之外的 svg）
EXTS=(
  md markdown mdown mkd mkdn mdtext mdtxt mdwn mdoc
  json jsonc json5 jsonl ndjson geojson
  txt text log out
  csv tsv
  yaml yml toml ini cfg conf properties env
  xml plist svg
  sh bash zsh
  py js mjs cjs ts tsx jsx css scss less
  c h cpp hpp cc m mm swift go rs java kt rb php lua sql r
  diff patch
  gitignore gitattributes gitconfig editorconfig
  bashrc zshrc zshenv zprofile bash_profile profile
)

UV_BIN="${LITEVIEWER_UV:-$(command -v uv || true)}"
if [ -z "$UV_BIN" ]; then
  echo "需要 uv 创建 Python 3.12 虚拟环境。" >&2
  exit 1
fi
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  "$UV_BIN" venv --python 3.12 "$ROOT/.venv"
fi
"$ROOT/.venv/bin/python" "$ROOT/scripts/build.py"
RUNTIME_DIR="$HOME/Library/Application Support/LiteViewer/venv"
if [ ! -x "$RUNTIME_DIR/bin/python" ]; then
  "$UV_BIN" venv --python 3.12 "$RUNTIME_DIR"
fi

mkdir -p "$HOME/Applications"
rm -rf "$APP"
osacompile -o "$APP" "$ROOT/app/LiteViewer.applescript"

RES="$APP/Contents/Resources"
cp "$ROOT/dist/viewer.html" "$ROOT/dist/head.html" "$ROOT/dist/tail.html" "$RES/"
cp "$ROOT/app/render.sh" "$RES/render.sh"
cp "$ROOT/app/save_server.py" "$RES/save_server.py"
printf '%s\n' "$RUNTIME_DIR/bin/python" > "$RES/python-path"
chmod +x "$RES/render.sh"

PLIST="$APP/Contents/Info.plist"
$PB -c "Set :CFBundleIdentifier $BUNDLE_ID" "$PLIST" 2>/dev/null || $PB -c "Add :CFBundleIdentifier string $BUNDLE_ID" "$PLIST"
$PB -c "Set :CFBundleName Lite Viewer" "$PLIST" 2>/dev/null || $PB -c "Add :CFBundleName string Lite Viewer" "$PLIST"
$PB -c "Add :LSUIElement bool true" "$PLIST"  # 不在程序坞里显示自己的图标

$PB -c "Delete :CFBundleDocumentTypes" "$PLIST" 2>/dev/null || true
$PB -c "Add :CFBundleDocumentTypes array" "$PLIST"
$PB -c "Add :CFBundleDocumentTypes:0 dict" "$PLIST"
$PB -c "Add :CFBundleDocumentTypes:0:CFBundleTypeName string Text Document" "$PLIST"
$PB -c "Add :CFBundleDocumentTypes:0:CFBundleTypeRole string Editor" "$PLIST"
$PB -c "Add :CFBundleDocumentTypes:0:LSHandlerRank string Alternate" "$PLIST"
$PB -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions array" "$PLIST"
for i in "${!EXTS[@]}"; do
  $PB -c "Add :CFBundleDocumentTypes:0:CFBundleTypeExtensions:$i string ${EXTS[$i]}" "$PLIST"
done
$PB -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes array" "$PLIST"
$PB -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes:0 string public.text" "$PLIST"
$PB -c "Add :CFBundleDocumentTypes:0:LSItemContentTypes:1 string public.data" "$PLIST"

$PB -c "Delete :CFBundleURLTypes" "$PLIST" 2>/dev/null || true
$PB -c "Add :CFBundleURLTypes array" "$PLIST"
$PB -c "Add :CFBundleURLTypes:0 dict" "$PLIST"
$PB -c "Add :CFBundleURLTypes:0:CFBundleURLName string Lite Viewer Link" "$PLIST"
$PB -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes array" "$PLIST"
$PB -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes:0 string liteviewer" "$PLIST"

codesign --force --deep --sign - "$APP"
$LSREGISTER -f "$APP"
echo "已安装：$APP"

if [ "${1:-}" = "--no-default" ]; then
  exit 0
fi

# 用 JXA 调用 LaunchServices 设置默认打开方式（等价于 duti，但不用另装）
osascript -l JavaScript - "$BUNDLE_ID" "${EXTS[@]}" <<'EOF'
ObjC.import('Foundation');
ObjC.bindFunction('UTTypeCreatePreferredIdentifierForTag', ['id', ['id', 'id', 'id']]);
ObjC.bindFunction('LSSetDefaultRoleHandlerForContentType', ['int', ['id', 'unsigned int', 'id']]);
ObjC.bindFunction('LSSetDefaultHandlerForURLScheme', ['int', ['id', 'id']]);
function run(argv) {
  const id = argv[0];
  const seen = {};
  const lines = [];
  for (const ext of argv.slice(1)) {
    const uti = ObjC.unwrap($.UTTypeCreatePreferredIdentifierForTag($('public.filename-extension'), $(ext), $()));
    if (seen[uti]) { lines.push(`${ext}\t${uti}\t(同上)`); continue; }
    seen[uti] = true;
    const err = $.LSSetDefaultRoleHandlerForContentType($(uti), 0xFFFFFFFF, $(id));
    lines.push(`${ext}\t${uti}\t${err === 0 ? 'ok' : 'error ' + err}`);
  }
  const e = $.LSSetDefaultHandlerForURLScheme($('liteviewer'), $(id));
  lines.push(`liteviewer://\t${e === 0 ? 'ok' : 'error ' + e}`);
  return lines.join('\n');
}
EOF
