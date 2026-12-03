# Lite Viewer

轻量的本地文件查看与编辑器：一个单文件 HTML 页面 + AppleScript 壳 + 仅监听本机的 Python 保存桥接。
从访达 / 程序坞点开文件 → 壳把文件内容嵌进页面 → 在 Chrome 中打开。不需要 Xcode；保存桥接在后台运行，只监听 `127.0.0.1`。

支持：Markdown（含相对路径图片、目录、代码高亮、front matter）、JSON（可折叠树 / 格式化，大整数不丢精度）、
JSONL、CSV / TSV 表格、纯文本与代码（UTF-8 / UTF-16 / GB18030 自动识别）、图片、SVG。

第三方库（内联进 dist/viewer.html，离线可用）：marked (MIT)、DOMPurify (Apache-2.0 / MPL-2.0)、highlight.js (BSD-3-Clause)，许可证见 vendor/。

## 使用

需要 `uv` 和 Python 3.12。安装脚本用 `uv venv --python 3.12` 创建构建与运行虚拟环境，保存服务只依赖 Python 标准库。

```bash
scripts/install.sh               # 构建、安装到 ~/Applications/Lite Viewer.app，并设为默认打开方式
scripts/install.sh --no-default  # 只构建安装（改了代码后用这个更新）
scripts/backup.sh                # 记录当前默认打开方式到 backup/
scripts/restore.sh [备份文件]     # 恢复为备份时的默认打开方式（默认取最新一份）
```

## 编辑与保存

- 顶部工具栏按用途分组：目录、左右翻转、文档字号使用图标或 `A−` / `A+`；查找、编辑和保存保留在主栏。**更多（···）** 中提供打开文件、另存为、复制路径和放弃修改，支持点击外部或 `Esc` 关闭。
- `A−` / `A+` 只缩放文档正文（Markdown、源码、代码预览、JSON 树、表格和编辑器），顶栏、目录等 UI 保持原尺寸；范围 80%–200%，设置保存在本机并在重新打开时沿用。缩放不会重写编辑器和撤销记录，只重新测量行号续行。缩放仅改变屏幕显示，打印时正文固定按 100% 字号输出。
- 点击 **编辑**：左侧源码、右侧实时预览。Markdown 渲染正文，JSON / JSONL 显示树，CSV / TSV 显示表格，SVG 显示图片，代码及配置文件显示带行号的高亮预览；纯文本（.txt / .log 等）无预览，直接单栏编辑。JSON 可通过模式栏切换树或格式化预览；**查看** 切回单栏。为保证大文件响应速度，超过 128 KB 的代码块和源码预览不再着色；JSON 树初始最多自动展开约 1500 个节点，其余可手动展开。
- 预览和编辑中的超长行自动换行，不再出现横向滚动条；行号只对应逻辑行，折行产生的续行在行号列标记为 `...`，下一行继续按原行号编号。工具栏的 **行号** 按钮可显示 / 隐藏所有格式的源码行号、编辑器行号和 CSV / TSV 行序号，偏好保存在本机。
- 编辑时选中一段文字后可以直接拖动到新位置（跨行、跨屏滚动均可），拖动过程中在松手后的插入位置显示竖直光标，整次移动可一次撤销。打印源码时按纸张的实际可打印宽度重新测量折行，A4 横版 / 竖版及 A5 等纸型下行号列都与正文保持逐行对齐。在编辑模式下打印只输出与查看模式一致的内容：分栏格式只印预览栏，纯文本印源码和行号列，编辑器标签、分栏边框和目录都不会上纸，页数与查看模式相同。
- 在 Markdown 渲染预览中跨段复制时，纯文本按源码中的换行与空行还原（保留手动换行，不含 Markdown 标记），同时写入格式化 HTML；单个段落内复制仍沿用浏览器原生行为。
- 编辑 Markdown 时按 `⌘/`（Windows / Linux 为 `Ctrl+/`）逐行切换 `<!-- -->` 注释：选区里的每一行独立翻转，未注释的行整行包裹（缩进保留、注释符内侧带空格）；空行不参与注释，无论光标停在空行还是空行位于选区内都不做任何处理。光标在非空行时切换后跳到下一行行首。完整选中的跨行注释块会整体取消，只覆盖一部分的块会跳过相关行以免破坏边界；一次切换可用 `⌘Z` / `Ctrl+Z` 整体撤销。
- **左右翻转** 交换两栏并记住位置，不影响当前修改、光标及撤销记录；窄窗口按上下排列。
- 编辑模式下目录、源码和预览各自独立滚动，滚到边界也不会带动其他区域。点击左侧目录时，预览和源码会一起跳到对应标题（源码按软换行后的真实位置定位），不改变光标或页面位置。预览与编辑互相切换时按滚动比例保持阅读位置；实时预览刷新不会把预览或目录滚回顶部。
- JSON / JSONL 编辑器将字符串中的 Unicode 转义中文和表情显示为可读字符，保留必要转义、原格式、重复键及大整数。未修改保存仍保留原始字节；修改后保存可读中文。JSON 格式错误不妨碍编辑和保存。
- **保存** 或 `⌘S`（Windows / Linux 使用 `Ctrl+S`）：已有路径的文件覆盖原文件。**另存为** 或 `⌘⇧S` 始终可以选择新位置。
- 通过浏览器 **打开…** 或拖放打开的文件没有绝对路径，先另存为。另存成功后会绑定新文件，之后可直接保存。运行已安装的应用时，另存为使用 macOS 原生保存对话框。
- 保留 UTF-8（含 BOM）、UTF-16 LE / BE、GB18030 编码及 LF / CRLF / CR 换行。混合换行文件修改后按主要换行格式保存；未修改就另存时保留原始字节。
- 保存检测文件大小、纳秒修改时间、inode 和内容哈希。文件已被其他程序修改时，可选择重新加载、覆盖或取消。写入采用同目录临时文件与原子替换，保留原权限，不自动生成备份。
- 切换文件时提供保存／放弃／取消；关闭或刷新标签页时受浏览器限制，只能显示浏览器原生的离开确认，请先保存再关闭。
- 图片、二进制、无法安全解码的文本，以及只载入部分内容的超大文件保持只读。当前完整载入上限为 64 MB。

## 查找与替换

- 点击放大镜或按 `⌘F` / `Ctrl+F` 打开查找；`⌘⌥F` / `Ctrl+H` 展开替换，`Esc` 关闭。选中的单行文字会自动填入首次打开的查找框。
- 查找针对文件源码，显示匹配总数并直接高亮每一处匹配，当前项另行描边；10,000 处上限之外的匹配不再保留。打开查找或替换会进入编辑模式；关闭查找后停留在编辑模式。`Enter` / `Shift+Enter` 或上下箭头循环跳转，`⌘G` / `Ctrl+G` 也可跳到下一处。匹配超过 10,000 处时只保留前 10,000 个用于导航并标注 `+`；**全部替换** 仍作用于全文。
- **Aa** 切换区分大小写，**.\*** 切换 JavaScript 正则表达式，支持 Unicode、跨行匹配（例如 `\s`）和逐行的 `^` / `$`。直接输入表达式，无需 `/…/` 分隔符。
- **替换** 修改当前匹配，**全部替换** 修改所有匹配。正则替换支持 `$1`、`$<name>`、`$&` 等原生替换语法；普通查找时按字面替换。替换框中 `Enter` 执行单次替换，`⌘Enter` / `Ctrl+Enter` 执行全部替换；修改可用 `⌘Z` / `Ctrl+Z` 撤销，保存操作沿用原有流程。
- 无效正则会显示错误，耗时过长的表达式会终止。只读文本可查找，无法替换；图片和二进制文件不提供文本查找。

`dist/viewer.html` 也可以单独使用：直接用浏览器打开，再把文件拖进去。这种方式没有本机桥接，另存为使用浏览器文件选择器；成功取得文件句柄后可继续覆盖保存，但浏览器不会透露绝对路径。不支持文件选择器的浏览器只能下载副本，下载后无法绑定原文件。GB18030 修改后的保存需要已安装的应用。拖入文件无法定位相对路径图片；通过应用打开或在应用中另存成功后可定位。

若 Chrome 首次询问是否允许访问本机网络，需要允许才能连接保存桥接。桥接地址使用随机端口，请求需携带随机令牌，缓存页面与令牌文件仅当前用户可读；外部请求不会获得文件写入权限。

## 结构

- `src/` 页面源码（viewer.html / viewer.css / viewer.js）
- `vendor/` 第三方库
- `scripts/build.py` 内联成 `dist/viewer.html`，并按 `<!--LV_DOC-->` 切出 head/tail
- `app/LiteViewer.applescript` 壳：处理文件打开和 `liteviewer://open?path=` 链接
- `app/render.sh` 调用虚拟环境中的 `app/save_server.py`，启动或复用保存桥接，把文件 base64 嵌入页面，写到 `~/Library/Caches/LiteViewer/`（自动清理一天前的页面）后用浏览器打开；
  环境变量 `LITEVIEWER_BROWSER` 可换浏览器的 bundle id，`LITEVIEWER_DRY_RUN=1` 只输出页面路径
- `app/save_server.py` 提供 `/health`、`/read`、`/save`、`/save-as`，负责冲突检查、编码转换和原子保存。运行环境位于 `~/Library/Application Support/LiteViewer/venv`。

## 已知问题

当前状态机严重混乱，需要修复。当前提交用于记录新增功能，状态管理仍待梳理和修复。

## 开发验证

```bash
uv venv --python 3.12 .venv
.venv/bin/python scripts/build.py
node --check src/viewer.js
.venv/bin/python -m unittest discover -s test -v
```

浏览器集成测试使用本机 Chrome，并以临时目录中的文件测试实际页面与本机 HTTP 保存接口；原生另存对话框替换为测试路径，避免影响桌面。安装测试依赖后执行：

```bash
uv pip install --python .venv/bin/python playwright
.venv/bin/python test/browser_smoke.py
.venv/bin/python test/editor_preview.py
.venv/bin/python test/editor_scroll.py
.venv/bin/python test/search_replace.py
.venv/bin/python test/wrap_lines.py
.venv/bin/python test/scroll_state.py
.venv/bin/python test/font_scale_toc.py
.venv/bin/python test/comment_toggle.py
.venv/bin/python test/drag_move.py
.venv/bin/python test/lines_and_print.py
.venv/bin/python test/print_modes.py
.venv/bin/python test/copy_preview.py
```
