#!/bin/bash
# 记录 install.sh 将接管的扩展名目前由哪个应用打开，写入 backup/defaults-<时间>.tsv（扩展名、UTI、bundle id）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
read -r -a EXTS <<< "$(sed -n '/^EXTS=(/,/^)/p' "$ROOT/scripts/install.sh" | sed '1d;$d' | tr '\n' ' ')"
mkdir -p "$ROOT/backup"
OUT="$ROOT/backup/defaults-$(date +%Y%m%d-%H%M%S).tsv"
PROBE="$(mktemp -d)"
osascript -l JavaScript - "$PROBE" "${EXTS[@]}" > "$OUT" <<'JS'
ObjC.import('AppKit');
ObjC.bindFunction('UTTypeCreatePreferredIdentifierForTag', ['id', ['id', 'id', 'id']]);
function run(argv) {
  const dir = argv[0];
  const fm = $.NSFileManager.defaultManager;
  const out = [];
  for (const ext of argv.slice(1)) {
    const uti = ObjC.unwrap($.UTTypeCreatePreferredIdentifierForTag($('public.filename-extension'), $(ext), $()));
    const p = dir + '/probe.' + ext;
    fm.createFileAtPathContentsAttributes(p, $.NSData.data, $());
    const app = $.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL($.NSURL.fileURLWithPath(p));
    let id = 'none';
    if (!app.isNil()) { const b = $.NSBundle.bundleWithURL(app); if (!b.isNil() && !b.bundleIdentifier.isNil()) id = b.bundleIdentifier.js; }
    out.push(`${ext}\t${uti}\t${id}`);
  }
  return out.join('\n');
}
JS
rm -rf "$PROBE"
echo "$OUT"
