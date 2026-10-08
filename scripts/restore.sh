#!/bin/bash
# 恢复安装 Lite Viewer 之前的默认打开方式（读取 backup/defaults-*.tsv：扩展名、UTI、原 bundle id）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FILE="${1:-$(ls -t "$ROOT"/backup/defaults-*.tsv | head -1)}"
echo "从 $FILE 恢复"
osascript -l JavaScript - "$FILE" <<'JS'
ObjC.import('Foundation');
ObjC.bindFunction('LSSetDefaultRoleHandlerForContentType', ['int', ['id', 'unsigned int', 'id']]);
function run(argv) {
  const txt = $.NSString.stringWithContentsOfFileEncodingError(argv[0], $.NSUTF8StringEncoding, null).js;
  const out = [];
  for (const line of txt.split('\n')) {
    const [ext, uti, id] = line.split('\t');
    if (!uti || !id || id === 'none') continue;
    const err = $.LSSetDefaultRoleHandlerForContentType($(uti), 0xFFFFFFFF, $(id));
    out.push(`${ext}\t${uti}\t${id}\t${err === 0 ? 'ok' : 'error ' + err}`);
  }
  return out.join('\n');
}
JS
