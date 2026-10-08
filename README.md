# Lite Viewer

轻量的本地文件预览器：一个单文件 HTML 页面 + 一个几十 KB 的 AppleScript 壳。
从访达 / 程序坞点开文件 → 壳把文件内容嵌进页面 → 在 Chrome 中打开。不常驻、不需要 Xcode。

支持：Markdown（含相对路径图片、目录、代码高亮、front matter）、JSON（可折叠树 / 格式化，大整数不丢精度）、
JSONL、CSV / TSV 表格、纯文本与代码（UTF-8 / UTF-16 / GB18030 自动识别）、图片、SVG。

第三方库（内联进 dist/viewer.html，离线可用）：marked (MIT)、DOMPurify (Apache-2.0 / MPL-2.0)、highlight.js (BSD-3-Clause)，许可证见 vendor/。

## 使用

```bash
scripts/install.sh               # 构建、安装到 ~/Applications/Lite Viewer.app，并设为默认打开方式
scripts/install.sh --no-default  # 只构建安装（改了代码后用这个更新）
scripts/backup.sh                # 记录当前默认打开方式到 backup/
scripts/restore.sh [备份文件]     # 恢复为备份时的默认打开方式（默认取最新一份）
```

`dist/viewer.html` 也可以单独使用：直接用浏览器打开，再把文件拖进去（拖入的文件拿不到所在目录，相对路径图片无法显示）。

## 结构

- `src/` 页面源码（viewer.html / viewer.css / viewer.js）
- `vendor/` 第三方库
- `scripts/build.py` 内联成 `dist/viewer.html`，并按 `<!--LV_DOC-->` 切出 head/tail
- `app/LiteViewer.applescript` 壳：处理文件打开和 `liteviewer://open?path=` 链接
- `app/render.sh` 把文件 base64 嵌入页面，写到 `~/Library/Caches/LiteViewer/`（自动清理一天前的页面）后用浏览器打开；
  环境变量 `LITEVIEWER_BROWSER` 可换浏览器的 bundle id，`LITEVIEWER_DRY_RUN=1` 只输出页面路径
