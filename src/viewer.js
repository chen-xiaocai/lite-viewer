(() => {
  'use strict';

  const HIGHLIGHT_LIMIT = 128 * 1024;
  const DROP_LIMIT = 64 * 1024 * 1024;
  const PAGE = 500;
  const TABLE_PAGE = 1000;
  const JSON_NODE_BUDGET = 1500;
  const WRAP_FAST_PATH = true;
  const PREVIEW_DELAYS = [[256 * 1024, 250], [1024 * 1024, 600], [4 * 1024 * 1024, 1200]];
  const previewDelay = (n) => {
    for (const [size, delay] of PREVIEW_DELAYS) if (n <= size) return delay;
    return 1500;
  };

  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };

  const ICONS = {
    toc: '<path d="M8 5h12M8 12h12M8 19h12M3 5h.01M3 12h.01M3 19h.01"/>',
    swap: '<path d="M4 7h16m-4-4 4 4-4 4M20 17H4m4-4-4 4 4 4"/>',
    lines: '<rect x="3" y="4" width="3.5" height="16" rx="1"/><path d="M10 7h11M10 12h11M10 17h11"/>',
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    edit: '<path d="m16 3 5 5M4 20l5-1L21 7a2 2 0 0 0-5-5L4 14z"/>',
    save: '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h12l4 4v12a2 2 0 0 1-2 2ZM7 3v6h10V3M7 21v-8h10v8"/>',
    more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    open: '<path d="M3 9V5a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v1M3 9h18l-3 11H6z"/>',
    copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
    revert: '<path d="M3 10h11a6 6 0 0 1 0 12M8 5l-5 5 5 5"/>',
    chevron: '<path d="m9 5 7 7-7 7"/>',
    up: '<path d="m6 14 6-6 6 6"/>',
    down: '<path d="m6 10 6 6 6-6"/>',
    close: '<path d="m6 6 12 12M6 18 18 6"/>',
  };
  document.querySelectorAll('[data-icon]').forEach((button) => {
    button.insertAdjacentHTML('afterbegin', '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">' + ICONS[button.dataset.icon] + '</svg>');
  });
  const buttonLabel = (id, text) => { $(id).querySelector('.button-label').textContent = text; };
  new ResizeObserver(() => {
    document.documentElement.style.setProperty('--bar-height', $('bar').getBoundingClientRect().height + 'px');
  }).observe($('bar'));

  // ---------- 文件类型 ----------

  const KIND_BY_EXT = {};
  const addKind = (kind, exts) => exts.split(' ').forEach((e) => { KIND_BY_EXT[e] = kind; });
  addKind('markdown', 'md markdown mdown mkd mkdn mdtext mdtxt mdwn mdoc');
  addKind('json', 'json jsonc json5 geojson webmanifest ipynb har');
  addKind('jsonl', 'jsonl ndjson');
  addKind('csv', 'csv');
  addKind('tsv', 'tsv tab');
  addKind('image', 'png jpg jpeg gif webp bmp ico avif apng');
  addKind('svg', 'svg');

  // 扩展名 → highlight.js 语言；null 表示按纯文本显示
  const LANG_BY_EXT = {
    txt: null, text: null, log: null, out: null,
    toml: 'ini', cfg: 'ini', conf: 'ini', properties: 'ini', editorconfig: 'ini', gitconfig: 'ini',
    env: 'bash', zshrc: 'bash', zshenv: 'bash', zprofile: 'bash', bashrc: 'bash', bash_profile: 'bash', profile: 'bash',
    dockerfile: 'bash', containerfile: 'bash',
    h: 'c', hh: 'cpp', hxx: 'cpp', m: 'objectivec', mm: 'objectivec',
    plist: 'xml', svg: 'xml', vue: 'xml', xaml: 'xml', csproj: 'xml',
    jsonc: 'json', json5: 'json', geojson: 'json', webmanifest: 'json', ipynb: 'json', har: 'json', jsonl: 'json', ndjson: 'json',
    mk: 'makefile', yml: 'yaml',
  };
  const LANG_BY_NAME = { makefile: 'makefile', gnumakefile: 'makefile', dockerfile: 'bash', containerfile: 'bash' };

  const extOf = (name) => {
    const i = name.lastIndexOf('.');
    return i >= 0 ? name.slice(i + 1).toLowerCase() : '';
  };
  const basename = (p) => p.slice(p.lastIndexOf('/') + 1);
  const kindOf = (name) => KIND_BY_EXT[extOf(name)] || 'text';

  function langOf(name) {
    const lower = name.toLowerCase();
    if (LANG_BY_NAME[lower]) return LANG_BY_NAME[lower];
    const ext = extOf(name);
    if (ext in LANG_BY_EXT) return LANG_BY_EXT[ext];
    return ext && hljs.getLanguage(ext) ? ext : null;
  }

  function fenceLang(info) {
    const l = (info || '').trim().split(/\s+/)[0].toLowerCase();
    if (!l) return null;
    if (hljs.getLanguage(l)) return l;
    const mapped = LANG_BY_EXT[l];
    return mapped && hljs.getLanguage(mapped) ? mapped : null;
  }

  // 能交给 Lite Viewer 打开的链接目标（Markdown 里指向其他文档的相对链接）
  function viewable(path) {
    const kind = kindOf(path);
    if (kind !== 'text' && kind !== 'image') return true;
    const ext = extOf(path);
    return ext in LANG_BY_EXT || !!(ext && hljs.getLanguage(ext));
  }

  // ---------- 字节与编码 ----------

  function b64bytes(s) {
    if (/\s/.test(s)) s = s.replace(/\s+/g, '');
    if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s);
    const bin = atob(s);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  function decodeText(bytes, truncated) {
    const b = bytes;
    const decodeBom = (codec, offset, encoding) => {
      try {
        return { text: new TextDecoder(codec, { fatal: true }).decode(b.subarray(offset), { stream: truncated }), encoding };
      } catch (_) {
        return { text: new TextDecoder(codec).decode(b.subarray(offset)), encoding: encoding + '（含无效字节）' };
      }
    };
    if (b[0] === 0xef && b[1] === 0xbb && b[2] === 0xbf) {
      return decodeBom('utf-8', 3, 'UTF-8 (BOM)');
    }
    if (b[0] === 0xff && b[1] === 0xfe) return decodeBom('utf-16le', 2, 'UTF-16 LE');
    if (b[0] === 0xfe && b[1] === 0xff) return decodeBom('utf-16be', 2, 'UTF-16 BE');
    try {
      return { text: new TextDecoder('utf-8', { fatal: true }).decode(b, { stream: truncated }), encoding: 'UTF-8' };
    } catch (_) { /* 不是合法 UTF-8，继续尝试中文编码 */ }
    try {
      return { text: new TextDecoder('gb18030', { fatal: true }).decode(b, { stream: truncated }), encoding: 'GB18030' };
    } catch (_) { /* 也不是 GB18030 */ }
    return { text: new TextDecoder('utf-8').decode(b), encoding: 'UTF-8（含无效字节）' };
  }

  function looksBinary(b) {
    if ((b[0] === 0xff && b[1] === 0xfe) || (b[0] === 0xfe && b[1] === 0xff)) return false;
    const n = Math.min(b.length, 8000);
    for (let i = 0; i < n; i++) if (b[i] === 0) return true;
    return false;
  }

  const fileUrl = (p) => 'file://' + p.split('/').map(encodeURIComponent).join('/');
  const normalizeText = (text) => text.indexOf('\r') < 0 ? text : text.replace(/\r\n|\r/g, '\n');

  function newlineInfo(text) {
    if (text.indexOf('\r') < 0) return { newline: 'LF', mixedNewlines: false };
    const counts = { LF: 0, CRLF: 0, CR: 0 };
    for (const match of text.matchAll(/\r\n|\r|\n/g)) {
      counts[match[0] === '\r\n' ? 'CRLF' : match[0] === '\r' ? 'CR' : 'LF']++;
    }
    const kinds = Object.keys(counts).filter((k) => counts[k]);
    return { newline: kinds.sort((a, b) => counts[b] - counts[a])[0] || 'LF', mixedNewlines: kinds.length > 1 };
  }

  function utf8Base64(text) {
    return bytesBase64(new TextEncoder().encode(text));
  }

  function bytesBase64(bytes) {
    const chunks = [];
    for (let i = 0; i < bytes.length; i += 8192) chunks.push(String.fromCharCode(...bytes.subarray(i, i + 8192)));
    return btoa(chunks.join(''));
  }

  // 只展开 JSON 字符串内可安全直写的 Unicode；保留结构、数字和必要转义。
  function readableJson(text) {
    const parts = [];
    let inString = false, start = 0;
    for (let i = 0; i < text.length; i++) {
      if (text[i] === '"') { inString = !inString; continue; }
      if (!inString || text[i] !== '\\') continue;
      const escape = /^\\u([0-9a-fA-F]{4})/.exec(text.slice(i, i + 6));
      if (!escape) { i++; continue; }
      const code = parseInt(escape[1], 16);
      let decoded, length = 6;
      if (code >= 0xd800 && code <= 0xdbff) {
        const low = /^\\u([dD][c-fC-F][0-9a-fA-F]{2})/.exec(text.slice(i + 6, i + 12));
        if (low) {
          decoded = String.fromCharCode(code, parseInt(low[1], 16));
          length = 12;
        }
      } else if (code >= 32 && !(code >= 127 && code <= 159) && code !== 34 && code !== 92 && !(code >= 0xdc00 && code <= 0xdfff)) {
        decoded = String.fromCharCode(code);
      }
      if (decoded !== undefined) {
        parts.push(text.slice(start, i), decoded);
        start = i + length;
      }
      i += length - 1;
    }
    if (!parts.length) return text;
    parts.push(text.slice(start));
    return parts.join('');
  }

  const editorText = (d, text = d.text) => ['json', 'jsonl'].includes(d.kind) ? readableJson(text) : text;

  // ---------- 文档 ----------

  function makeDoc({ name, path, size, mtime, bytes, truncated, limit, expected = null }) {
    const doc = { name, path, size, mtime, truncated, limit, expected, kind: kindOf(name), lang: langOf(name) };
    if (path) {
      doc.fileUrl = fileUrl(path);
      doc.dirUrl = fileUrl(path.slice(0, path.lastIndexOf('/') + 1));
    }
    if (doc.kind === 'image' || doc.kind === 'svg') {
      doc.imageUrl = doc.fileUrl || (bytes && URL.createObjectURL(new Blob([bytes], { type: doc.kind === 'svg' ? 'image/svg+xml' : '' })));
    }
    if (doc.kind !== 'image' && bytes) {
      if (looksBinary(bytes)) {
        doc.kind = 'binary';
      } else {
        Object.assign(doc, decodeText(bytes, truncated));
        Object.assign(doc, newlineInfo(doc.text));
        doc.text = normalizeText(doc.text);
        doc.savedText = doc.text;
        doc.savedBytes = bytes;
      }
    }
    return doc;
  }

  function readEmbedded() {
    const node = $('lv-doc');
    if (!node) return null;
    const path = new TextDecoder().decode(b64bytes(node.dataset.path));
    const body = node.textContent;
    const doc = makeDoc({
      name: basename(path),
      path,
      size: Number(node.dataset.size),
      mtime: Number(node.dataset.mtime) * 1000,
      bytes: b64bytes(body),
      truncated: node.dataset.truncated === '1',
      limit: Number(node.dataset.limit),
      expected: node.dataset.mtimeNs ? {
        size: node.dataset.size, mtime_ns: node.dataset.mtimeNs,
        dev: node.dataset.dev, ino: node.dataset.ino,
        ...(node.dataset.sha256 ? { sha256: node.dataset.sha256 } : {}),
      } : null,
    });
    // 嵌入的 base64 文本在解码后不再需要；清空并移除，释放整份副本。
    node.textContent = '';
    node.remove();
    return doc;
  }

  async function openFile(file) {
    if (state.saving || !$('unsaved-dialog').hidden || !(await confirmUnsaved())) return;
    if (search.open) closeSearch(false);
    const slice = file.size > DROP_LIMIT ? file.slice(0, DROP_LIMIT) : file;
    const bytes = new Uint8Array(await slice.arrayBuffer());
    state.doc = makeDoc({
      name: file.name,
      path: null,
      size: file.size,
      mtime: file.lastModified,
      bytes,
      truncated: file.size > DROP_LIMIT,
      limit: DROP_LIMIT,
    });
    resetLineCountCache();
    state.mode = null;
    state.editing = false;
    render(false);
    window.scrollTo(0, 0);
  }

  // ---------- 状态与偏好 ----------

  const store = {
    get(k, d) { try { const v = localStorage.getItem('lv.' + k); return v === null ? d : JSON.parse(v); } catch (_) { return d; } },
    set(k, v) { try { localStorage.setItem('lv.' + k, JSON.stringify(v)); } catch (_) { /* 无痕窗口等场景下不可用 */ } },
  };

  const state = { doc: null, mode: null, editing: false, saving: false, toc: store.get('toc', true), previewFirst: store.get('previewFirst', false) };

  // ---------- 文档字号 ----------

  // 只影响文档正文（源码、编辑器和各类预览），顶栏与目录等 UI 保持原尺寸。
  const SCALE_MIN = 0.8;
  const SCALE_MAX = 2;
  const SCALE_STEP = 0.1;
  let docScale = store.get('fontScale', 1);
  if (!(docScale >= SCALE_MIN && docScale <= SCALE_MAX)) docScale = 1;
  function applyFontScale() {
    docScale = Math.round(Math.min(SCALE_MAX, Math.max(SCALE_MIN, docScale)) * 10) / 10;
    const percent = Math.round(docScale * 100) + '%';
    store.set('fontScale', docScale);
    document.documentElement.style.setProperty('--doc-scale', String(docScale));
    $('btn-font-dec').disabled = docScale <= SCALE_MIN;
    $('btn-font-inc').disabled = docScale >= SCALE_MAX;
    $('btn-font-dec').title = '缩小字号（当前 ' + percent + '）';
    $('btn-font-inc').title = '放大字号（当前 ' + percent + '）';
    // 视图自己决定是否需要重新测量折行；不重建 DOM，避免大文件卡顿。
    window.dispatchEvent(new Event('lv-font-scale'));
  }
  $('btn-font-dec').onclick = () => { docScale -= SCALE_STEP; applyFontScale(); };
  $('btn-font-inc').onclick = () => { docScale += SCALE_STEP; applyFontScale(); };
  // 视图把重新测量逻辑挂在自身节点上；节点销毁时回调一起释放，不会留住旧文档。
  window.addEventListener('lv-font-scale', () => {
    document.querySelectorAll('.editor-textarea, pre.src').forEach((node) => node._lvFontChange?.());
  });
  // 打印页宽由纸张尺寸和方向决定：Chrome 进入打印预览时，matchMedia('print')
  // 的 change 事件里排版已经切换到真实页宽，此时同步重测行号续行；
  // 退出打印后同一监听器再按屏幕宽度恢复，横版 / 竖版及各种纸张都能对齐。
  // 编辑模式的打印布局完全由 @media print 里的 body.editing 规则描述，这里不改布局，
  // 只刷新预览内容和行号测量，避免打印预览按编辑界面的固定视口高度只排出一页。
  const remeasureSourceGutters = () => {
    document.querySelectorAll('pre.src, .editor-textarea').forEach((node) => node._lvRemeasure?.());
  };
  // 打印前把防抖中的实时预览 / 纯文本纸面副本刷新到最新文本；刷新失败不影响按纸张分页。
  const prepareForPrint = () => {
    if (state.editing && state.doc) {
      const preview = document.querySelector('.editor-preview-content');
      if (preview) {
        try { refreshEditorPreview(state.doc, preview); }
        catch (error) { console.error(error); }
      }
    }
    remeasureSourceGutters();
  };
  const printQuery = window.matchMedia('print');
  const onPrintMediaChange = (event) => {
    if (event.matches) prepareForPrint();
    else remeasureSourceGutters();
  };
  if (printQuery.addEventListener) printQuery.addEventListener('change', onPrintMediaChange);
  else printQuery.addListener(onPrintMediaChange);
  window.addEventListener('beforeprint', prepareForPrint);
  window.addEventListener('afterprint', remeasureSourceGutters);
  applyFontScale();

  // 行号显示开关对所有源码 / 编辑器视图生效，偏好保存在本机。
  let lineNumbers = store.get('lineNumbers', true);
  function applyLineNumbers() {
    document.body.classList.toggle('no-lines', !lineNumbers);
    const button = $('btn-lines');
    button.classList.toggle('on', lineNumbers);
    button.setAttribute('aria-pressed', String(lineNumbers));
    button.title = lineNumbers ? '隐藏行号' : '显示行号';
  }
  $('btn-lines').onclick = () => {
    lineNumbers = !lineNumbers;
    store.set('lineNumbers', lineNumbers);
    applyLineNumbers();
  };
  applyLineNumbers();
  const embedded = $('lv-doc');
  const bridgeMetadata = $('lv-bridge');
  const bridge = {
    url: bridgeMetadata?.dataset.url || embedded?.dataset.bridgeUrl || '',
    token: bridgeMetadata?.dataset.token || embedded?.dataset.bridgeToken || '',
  };
  const dirty = () => state.doc && state.doc.text !== state.doc.savedText;
  const editable = (d) => d && d.text !== undefined && !d.truncated && !d.encoding.includes('无效字节');
  const singlePane = (d) => d.kind === 'text' && !d.lang;

  const MODES = {
    markdown: [['preview', '预览']],
    json: [['tree', '树'], ['pretty', '格式化']],
    jsonl: [['tree', '树']],
    csv: [['table', '表格']],
    tsv: [['table', '表格']],
    svg: [['image', '图片']],
  };

  // ---------- 顶栏 ----------

  function fmtSize(n) {
    if (n < 1024) return n + ' B';
    const u = ['KB', 'MB', 'GB'];
    let i = -1;
    do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
    return n.toFixed(n < 10 ? 1 : 0) + ' ' + u[i];
  }

  function fmtTime(ms) {
    const d = new Date(ms);
    const p = (x) => String(x).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  let lineCountText = null;
  let lineCountValue = 0;
  function resetLineCountCache() {
    lineCountText = null;
    lineCountValue = 0;
  }
  function lineCount(text) {
    if (!text) return 0;
    if (text === lineCountText) return lineCountValue;
    let n = 1;
    for (let i = text.indexOf('\n'); i !== -1; i = text.indexOf('\n', i + 1)) n++;
    lineCountText = text;
    lineCountValue = text.endsWith('\n') ? n - 1 : n;
    return lineCountValue;
  }

  function setMeta(extra) {
    const d = state.doc;
    const parts = [];
    if (d.path) parts.push(d.path.slice(0, d.path.lastIndexOf('/')).replace(/^\/Users\/[^/]+/, '~') || '/');
    parts.push(fmtSize(d.size));
    if (d.mtime) parts.push(fmtTime(d.mtime));
    if (d.encoding) parts.push(d.encoding);
    if (d.text !== undefined) parts.push(lineCount(d.text).toLocaleString() + ' 行');
    if (extra) parts.push(extra);
    $('meta').textContent = parts.join(' · ');
    $('meta').title = d.path || '';
  }

  function notice(msgs) {
    const n = $('notice');
    n.hidden = !msgs.length;
    n.textContent = msgs.join('　');
  }

  let toastTimer = null;
  function toast(message) {
    const box = $('toast');
    $('toast-text').textContent = message;
    box.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { box.hidden = true; }, 3200);
  }
  $('toast-close').onclick = () => {
    clearTimeout(toastTimer);
    $('toast').hidden = true;
  };

  function documentNotices() {
    const d = state.doc;
    const msgs = [];
    if (d.truncated) msgs.push(`文件较大（${fmtSize(d.size)}），只载入了前 ${fmtSize(d.limit)}，内容不完整，无法编辑。`);
    if (d.encoding?.includes('无效字节')) msgs.push('文本中含有无法解码的字节，无法安全编辑。');
    if (d.mixedNewlines) msgs.push(`文件混用了多种换行；修改后保存将统一为 ${d.newline}。`);
    if (editable(d) && !d.path && !d.handle) msgs.push('当前文件没有原路径，请先另存为；另存成功后可直接保存。');
    return msgs;
  }

  function updateTools(withMeta = true) {
    const d = state.doc;
    const canEdit = editable(d);
    const changed = dirty();
    document.title = (changed ? '● ' : '') + d.name;
    $('name').textContent = d.name + (changed ? ' · 未保存' : '');
    $('name').title = d.path || d.name;
    $('btn-copy-path').hidden = !d.path;
    $('btn-edit').hidden = !canEdit;
    buttonLabel('btn-edit', state.editing ? '查看' : '编辑');
    $('btn-edit').setAttribute('aria-label', state.editing ? '查看' : '编辑');
    $('btn-edit').classList.toggle('on', state.editing);
    $('btn-edit').setAttribute('aria-pressed', String(state.editing));
    $('btn-edit').title = state.editing ? '返回查看模式' : '编辑文件';
    $('btn-save').hidden = !canEdit;
    $('btn-save').disabled = state.saving || (!d.handle && !(d.path && bridge.url));
    $('btn-save').classList.toggle('dirty', changed);
    buttonLabel('btn-save', state.saving ? '保存中' : '保存');
    $('btn-save').setAttribute('aria-label', state.saving ? '保存中' : '保存');
    $('btn-save-as').hidden = !canEdit;
    $('btn-save-as').disabled = state.saving;
    $('btn-revert').hidden = !canEdit || !changed;
    $('btn-revert').disabled = state.saving;
    $('btn-edit').disabled = state.saving;
    $('btn-swap').hidden = !canEdit || !state.editing || singlePane(d);
    $('btn-swap').setAttribute('aria-pressed', String(state.previewFirst));
    $('btn-open').disabled = state.saving;
    $('btn-find').hidden = d.text === undefined;
    $('btn-find').disabled = state.saving;
    $('btn-font-dec').hidden = d.text === undefined;
    $('btn-font-inc').hidden = d.text === undefined;
    $('btn-lines').hidden = d.text === undefined;
    $('btn-toc').setAttribute('aria-pressed', String(state.toc));
    const textarea = document.querySelector('.editor-textarea');
    if (textarea) textarea.readOnly = state.saving;
    updateSearchTools();
    if (withMeta) setMeta();
  }

  let metaTimer = 0;
  function scheduleMeta(delay = 150) {
    clearTimeout(metaTimer);
    metaTimer = setTimeout(() => { if (state.doc) setMeta(); }, delay);
  }

  // 保存桥接使用 base64 UTF-8 传输，实际磁盘编码由服务转换。
  async function bridgeRequest(endpoint, data) {
    let response;
    try {
      response = await fetch(bridge.url + endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-LiteViewer-Token': bridge.token },
        body: JSON.stringify(data),
      });
    } catch (cause) {
      throw new Error('本机保存服务无法连接，请重新从 Lite Viewer 打开文件。', { cause });
    }
    const result = await response.json();
    if (!response.ok || !result.ok) {
      const error = new Error(result.error || '保存失败');
      error.code = result.code;
      throw error;
    }
    return result;
  }

  // /read 优先走二进制响应，避免全文 base64 与 JSON 副本；旧桥接自动回退 JSON。
  async function bridgeRead(path) {
    let response;
    try {
      response = await fetch(bridge.url + '/read', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-LiteViewer-Token': bridge.token },
        body: JSON.stringify({ path, binary: true }),
      });
    } catch (cause) {
      throw new Error('本机保存服务无法连接，请重新从 Lite Viewer 打开文件。', { cause });
    }
    const type = response.headers.get('Content-Type') || '';
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      const error = new Error(result.error || '读取失败');
      error.code = result.code;
      throw error;
    }
    if (type.includes('application/json')) {
      const result = await response.json();
      return { bytes: b64bytes(result.content), state: result.state };
    }
    const encoded = response.headers.get('X-LiteViewer-State');
    if (!encoded) throw new Error('保存服务返回了无效的读取响应');
    const state = JSON.parse(new TextDecoder().decode(b64bytes(encoded)));
    return { bytes: new Uint8Array(await response.arrayBuffer()), state };
  }

  function askChoice(title, text, choices) {
    const dialog = $('unsaved-dialog');
    $('unsaved-title').textContent = title;
    dialog.querySelector('.dialog-text').textContent = text;
    const ids = ['dialog-save', 'dialog-discard', 'dialog-cancel'];
    dialog.hidden = false;
    return new Promise((resolve) => {
      ids.forEach((id, i) => {
        const button = $(id);
        button.textContent = choices[i];
        button.onclick = () => {
          dialog.hidden = true;
          ids.forEach((key) => { $(key).onclick = null; });
          resolve(i);
        };
      });
      $('dialog-cancel').focus();
    });
  }

  async function confirmUnsaved() {
    if (!dirty()) return true;
    const choice = await askChoice('有未保存的修改', '保存当前修改后再继续吗？', ['保存', '放弃', '取消']);
    if (choice === 0) return saveDocument(!state.doc.path && !state.doc.handle);
    return choice === 1;
  }

  async function reloadDocument() {
    const d = state.doc;
    let bytes, mtime, expected;
    if (bridge.url && d.path) {
      const result = await bridgeRead(d.path);
      bytes = result.bytes;
      expected = result.state;
      mtime = Number(expected.mtime_ns) / 1e6;
    } else if (d.handle) {
      const file = await d.handle.getFile();
      bytes = new Uint8Array(await file.arrayBuffer());
      mtime = file.lastModified;
    } else throw new Error('无法重新读取此文件');
    const fresh = makeDoc({ name: d.name, path: d.path, size: bytes.length, mtime, bytes, expected, limit: DROP_LIMIT });
    fresh.handle = d.handle;
    state.doc = fresh;
    resetLineCountCache();
    if (!editable(fresh)) state.editing = false;
    toast('已重新加载磁盘上的文件。');
    // 重新加载沿用当前阅读位置，而不是回到顶部。
    renderedDoc = fresh;
    render();
  }

  function browserBytes(d) {
    if (d.text === d.savedText && d.savedBytes) return d.savedBytes;
    const text = d.text.replace(/\n/g, { LF: '\n', CRLF: '\r\n', CR: '\r' }[d.newline]);
    if (d.encoding === 'GB18030') throw new Error('保留 GB18030 编码需要本机保存服务，请从已安装的 Lite Viewer 打开。');
    if (d.encoding.startsWith('UTF-16')) {
      const bytes = new Uint8Array(2 + text.length * 2);
      const le = d.encoding === 'UTF-16 LE';
      bytes.set(le ? [255, 254] : [254, 255]);
      const view = new DataView(bytes.buffer);
      for (let i = 0; i < text.length; i++) view.setUint16(2 + i * 2, text.charCodeAt(i), le);
      return bytes;
    }
    const bytes = new TextEncoder().encode(text);
    if (d.encoding === 'UTF-8 (BOM)') {
      const output = new Uint8Array(3 + bytes.length);
      output.set([239, 187, 191]); output.set(bytes, 3);
      return output;
    }
    return bytes;
  }

  async function saveDocument(saveAs = false, force = false) {
    const d = state.doc;
    if (!editable(d) || state.saving) return false;
    if (!saveAs && !d.path && !d.handle) saveAs = true;
    const text = d.text;
    state.saving = true;
    updateTools();
    try {
      if (bridge.url) {
        const result = await bridgeRequest(saveAs ? '/save-as' : '/save', {
          path: d.path, name: d.name, content: text === d.savedText && d.savedBytes ? '' : utf8Base64(text), encoding: d.encoding,
          newline: d.newline, expected: d.expected, force,
          original: text === d.savedText && d.savedBytes ? bytesBase64(d.savedBytes) : undefined,
          echo: d.encoding === 'GB18030',
        });
        d.path = result.path;
        d.name = basename(d.path);
        d.fileUrl = fileUrl(d.path);
        d.dirUrl = fileUrl(d.path.slice(0, d.path.lastIndexOf('/') + 1));
        d.expected = result.state;
        d.size = Number(result.state.size);
        d.mtime = Number(result.state.mtime_ns) / 1e6;
        d.savedBytes = result.content !== undefined ? b64bytes(result.content) : browserBytes(d);
      } else {
        const bytes = browserBytes(d);
        if (saveAs && window.showSaveFilePicker) {
          const handle = await window.showSaveFilePicker({ suggestedName: d.name });
          const stream = await handle.createWritable();
          await stream.write(bytes); await stream.close();
          d.handle = handle;
          d.name = handle.name;
        } else if (!saveAs && d.handle) {
          const current = await d.handle.getFile();
          if (!force && (current.lastModified !== d.mtime || current.size !== d.size)) {
            const error = new Error('文件已在其他程序中修改'); error.code = 'conflict'; throw error;
          }
          const stream = await d.handle.createWritable();
          await stream.write(bytes); await stream.close();
        } else {
          const url = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' }));
          const a = el('a'); a.href = url; a.download = d.name; a.click();
          setTimeout(() => URL.revokeObjectURL(url), 60000);
          toast('已下载副本；浏览器未提供文件句柄，后续保存仍需另存为。');
          return false;
        }
        const file = await d.handle.getFile();
        d.size = file.size; d.mtime = file.lastModified; d.savedBytes = bytes;
      }
      if (text !== d.savedText) d.mixedNewlines = false;
      d.savedText = text;
      const previousKind = d.kind;
      d.kind = kindOf(d.name);
      if (d.kind === 'image') d.kind = 'text';
      d.lang = langOf(d.name);
      toast('已保存：' + (d.path || d.name));
      updateTools();
      if (!state.editing || d.kind !== previousKind) render();
      return true;
    } catch (error) {
      if (error.code === 'conflict') {
        state.saving = false;
        updateTools();
        const choice = await askChoice('文件已在其他程序中修改', '重新加载会放弃当前修改；覆盖会替换磁盘内容。', ['重新加载', '覆盖', '取消']);
        if (choice === 0) {
          try { await reloadDocument(); }
          catch (reloadError) { toast('重新加载失败：' + reloadError.message); }
        }
        if (choice === 1) return await saveDocument(false, true);
      } else if (error.code !== 'cancelled' && error.name !== 'AbortError') {
        console.error(error);
        toast('保存失败：' + error.message);
      }
      return false;
    } finally {
      state.saving = false;
      updateTools();
      if (state.editing) refreshEditorPreview();
      else notice(documentNotices());
    }
  }

  function refreshEditorPreview(d = state.doc, preview = document.querySelector('.editor-preview-content')) {
    if (state.doc !== d) return;
    const msgs = documentNotices();
    const previewScroll = preview ? snapshotNode(preview) : null;
    const toc = $('toc');
    const tocScroll = snapshotNode(toc);
    if (preview) {
      const mode = state.mode;
      try { preview.replaceChildren(RENDER[d.kind](d, msgs, mode)); }
      catch (error) {
        console.error(error);
        preview.replaceChildren(el('div', 'empty', '预览失败：' + error.message));
      }
      if (previewScroll) setNodeScroll(preview, previewScroll.ratio);
    }
    setNodeScroll(toc, tocScroll.ratio);
    notice(msgs);
  }

  // ---------- Markdown 注释切换 ----------

  // VS Code 内置的 Markdown 只声明了块注释，⌘/ 会回退到 <!-- -->：
  // 从首个非空白字符包到行尾，缩进留在注释外，注释符内侧各带一个空格；
  // 再次触发时连同空格一起移除。这里按同样的规则处理单个选区。
  const MD_COMMENT_START = '<!--';
  const MD_COMMENT_END = '-->';

  function toggleMarkdownComment(textarea) {
    const value = textarea.value;
    const selStart = textarea.selectionStart;
    const selEnd = textarea.selectionEnd;
    const collapsed = selStart === selEnd;
    const backward = !collapsed && textarea.selectionDirection === 'backward';
    const lineStartAt = (pos) => pos > 0 ? value.lastIndexOf('\n', pos - 1) + 1 : 0;
    const lineEndAt = (start) => {
      const end = value.indexOf('\n', start);
      return end < 0 ? value.length : end;
    };
    const firstNonWs = (text) => {
      const index = text.search(/\S/);
      return index < 0 ? text.length : index;
    };

    const firstLine = lineStartAt(selStart);
    let lastLine = lineStartAt(selEnd);
    // 选区停在下一行行首时，那一行不算选中。
    if (!collapsed && firstLine !== lastLine && selEnd === lastLine) lastLine = lineStartAt(selEnd - 1);
    const lastLineEnd = lineEndAt(lastLine);

    // 光标在空行上时不做任何处理，也不移动光标。
    if (collapsed && value.slice(firstLine, lastLineEnd).trim() === '') return;

    // 跨行 <!-- … --> 块：整块选中才取消注释，只覆盖一部分时跳过，避免破坏边界。
    const handledRanges = [];
    const protectedRanges = [];
    const edits = [];
    for (let open = value.indexOf(MD_COMMENT_START); open !== -1; ) {
      const close = value.indexOf(MD_COMMENT_END, open + MD_COMMENT_START.length);
      if (close < 0) break;
      const openLine = lineStartAt(open);
      const closeLine = lineStartAt(close);
      if (openLine !== closeLine && open <= lastLineEnd && close + MD_COMMENT_END.length >= firstLine) {
        if (collapsed) return;
        const openText = value.slice(openLine, lineEndAt(openLine));
        const closeText = value.slice(closeLine, lineEndAt(closeLine));
        const cleanOpen = firstNonWs(openText) === open - openLine;
        const cleanClose = closeText.replace(/\s+$/, '').length === close - closeLine + MD_COMMENT_END.length;
        if (open >= firstLine && close + MD_COMMENT_END.length <= lastLineEnd && cleanOpen && cleanClose) {
          let openLen = MD_COMMENT_START.length;
          if (value.charCodeAt(open + openLen) === 32) openLen += 1;
          let closeFrom = close;
          if (closeFrom > 0 && value.charCodeAt(closeFrom - 1) === 32) closeFrom -= 1;
          edits.push({ from: open, to: open + openLen, text: '' });
          edits.push({ from: closeFrom, to: close + MD_COMMENT_END.length, text: '' });
          handledRanges.push([openLine, lineEndAt(closeLine)]);
        } else {
          protectedRanges.push([openLine, lineEndAt(closeLine)]);
        }
      }
      open = value.indexOf(MD_COMMENT_START, close + MD_COMMENT_END.length);
    }

    // 逐行解析 `<!-- … -->`：缩进留在注释外，注释符内侧的空格随符号一起增删。
    const parseComment = (text) => {
      const indent = firstNonWs(text);
      const core = text.slice(indent);
      const trimmed = core.replace(/\s+$/, '');
      if (trimmed.length < 7 || !trimmed.startsWith(MD_COMMENT_START) || !trimmed.endsWith(MD_COMMENT_END)) return null;
      let inner = trimmed.slice(MD_COMMENT_START.length, -MD_COMMENT_END.length);
      let startLen = MD_COMMENT_START.length;
      let endLen = MD_COMMENT_END.length;
      if (inner.startsWith(' ')) { inner = inner.slice(1); startLen++; }
      if (inner.endsWith(' ')) { inner = inner.slice(0, -1); endLen++; }
      return { indent, inner, trailing: core.slice(trimmed.length), startLen, endLen, length: trimmed.length };
    };

    const lines = [];
    for (let start = firstLine; ; ) {
      const end = lineEndAt(start);
      lines.push({ start, end, text: value.slice(start, end) });
      if (start >= lastLine) break;
      start = end + 1;
    }

    const inRanges = (ranges, start) => ranges.some(([from, to]) => start >= from && start <= to);
    let skipped = 0;
    for (const line of lines) {
      if (inRanges(handledRanges, line.start)) continue;
      if (inRanges(protectedRanges, line.start)) { skipped++; continue; }
      // 空行（光标所在行或选区中的行）不参与注释，保持原样。
      if (line.text.trim() === '') continue;
      const parsed = parseComment(line.text);
      if (parsed) {
        const from = line.start + parsed.indent;
        const end = from + parsed.length;
        edits.push({ from, to: from + parsed.startLen, text: '' });
        edits.push({ from: end - parsed.endLen, to: end, text: '' });
        continue;
      }
      // 无法安全判定的跨行标记（半截 <!-- / -->）保持原样，避免破坏注释边界。
      if (line.text.includes(MD_COMMENT_START) || line.text.includes(MD_COMMENT_END)) { skipped++; continue; }
      const indent = firstNonWs(line.text);
      edits.push({ from: line.start + indent, to: line.start + indent, text: MD_COMMENT_START + ' ' });
      edits.push({ from: line.end, to: line.end, text: ' ' + MD_COMMENT_END });
    }

    if (skipped) toast('选区内有无法安全切换的跨行注释，相关行已跳过');
    if (!edits.length) return;

    // 所有插入 / 删除合成一次替换，保留原生撤销栈。
    edits.sort((a, b) => a.from - b.from || a.to - b.to);
    let replacement = value.slice(firstLine, lastLineEnd);
    for (let i = edits.length - 1; i >= 0; i--) {
      const edit = edits[i];
      replacement = replacement.slice(0, edit.from - firstLine) + edit.text + replacement.slice(edit.to - firstLine);
    }
    if (replacement === value.slice(firstLine, lastLineEnd)) return;

    const map = (pos, isEnd) => {
      let delta = 0;
      for (const edit of edits) {
        if (edit.from === edit.to) {
          if (edit.from < pos || (edit.from === pos && !isEnd)) delta += edit.text.length;
        } else if (pos >= edit.to) {
          delta -= edit.to - edit.from;
        } else if (pos > edit.from) {
          delta -= pos - edit.from;
        }
      }
      return pos + delta;
    };

    let newStart, newEnd;
    if (collapsed) {
      // 逐行注释的习惯：操作完直接跳到下一行行首，方便连续注释。
      let delta = 0;
      for (const edit of edits) delta += edit.text.length - (edit.to - edit.from);
      const lineLength = lastLineEnd - firstLine + delta;
      newStart = newEnd = lastLineEnd < value.length ? firstLine + lineLength + 1 : firstLine + lineLength;
    } else {
      newStart = map(selStart, false);
      newEnd = map(selEnd, true);
    }

    const total = value.length - (lastLineEnd - firstLine) + replacement.length;
    const clamp = (pos) => Math.max(0, Math.min(total, pos));
    textarea.setSelectionRange(firstLine, lastLineEnd);
    if (!document.execCommand('insertText', false, replacement)) {
      textarea.setRangeText(replacement, firstLine, lastLineEnd, 'end');
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
    }
    textarea.setSelectionRange(clamp(newStart), clamp(newEnd), collapsed ? 'none' : backward ? 'backward' : 'forward');
  }

  // textarea 不支持拖动已选中的文字，这里按坐标取插入点并整体移动。
  function enableTextDrag(textarea) {
    let drag = null;
    let caret = null;
    let mirror = null;
    const hideCaret = () => {
      caret?.remove();
      caret = null;
    };
    const clearDragVisuals = () => {
      hideCaret();
      mirror?.remove();
      mirror = null;
    };
    // 用与 textarea 相同排版的镜像 div 把字符偏移换算成屏幕坐标；
    // 镜像只在一次拖动里创建一次，之后用 Range 定位插入点。
    const placeCaret = (offset) => {
      if (!mirror) {
        const area = textarea.getBoundingClientRect();
        const cs = getComputedStyle(textarea);
        mirror = el('div', 'drag-mirror');
        mirror.style.left = area.left + 'px';
        mirror.style.top = area.top + 'px';
        mirror.style.width = textarea.clientWidth + 'px';
        mirror.style.height = textarea.clientHeight + 'px';
        mirror.style.padding = cs.padding;
        mirror.style.fontFamily = cs.fontFamily;
        mirror.style.fontSize = cs.fontSize;
        mirror.style.fontWeight = cs.fontWeight;
        mirror.style.fontStyle = cs.fontStyle;
        mirror.style.lineHeight = cs.lineHeight;
        mirror.style.letterSpacing = cs.letterSpacing;
        mirror.style.tabSize = cs.tabSize;
        mirror.textContent = textarea.value;
        document.body.append(mirror);
      }
      mirror.scrollTop = textarea.scrollTop;
      mirror.scrollLeft = textarea.scrollLeft;
      const node = mirror.firstChild;
      if (!node) { hideCaret(); return; }
      const at = Math.min(offset, node.length);
      const range = document.createRange();
      range.setStart(node, at);
      range.setEnd(node, at);
      const rect = range.getBoundingClientRect();
      const area = textarea.getBoundingClientRect();
      if (!rect.height || rect.bottom < area.top || rect.top > area.bottom) { hideCaret(); return; }
      if (!caret) {
        caret = el('div', 'drag-caret');
        document.body.append(caret);
      }
      caret.style.left = rect.left + 'px';
      caret.style.top = rect.top + 'px';
      caret.style.height = (parseFloat(getComputedStyle(textarea).lineHeight) || rect.height) + 'px';
    };
    const offsetAt = (x, y) => {
      const rect = textarea.getBoundingClientRect();
      if (x < rect.left || x > rect.right || y < rect.top || y > rect.bottom) return null;
      const position = document.caretPositionFromPoint?.(x, y);
      if (!position || position.offsetNode !== textarea) return null;
      return Math.max(0, Math.min(textarea.value.length, position.offset));
    };
    const restore = (state) => textarea.setSelectionRange(state.start, state.end);
    const finish = () => {
      drag = null;
      textarea.classList.remove('dragging');
      clearDragVisuals();
      window.removeEventListener('mousemove', onMove, true);
      window.removeEventListener('mouseup', onUp, true);
      window.removeEventListener('blur', onCancel, true);
    };
    const onCancel = () => {
      if (!drag) return;
      restore(drag);
      finish();
    };
    const onMove = (event) => {
      if (!drag) return;
      const rect = textarea.getBoundingClientRect();
      if (event.clientY < rect.top + 24) textarea.scrollTop -= 14;
      else if (event.clientY > rect.bottom - 24) textarea.scrollTop += 14;
      const at = offsetAt(event.clientX, event.clientY);
      if (at !== null) drag.drop = at;
      if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 4) drag.moved = true;
      if (!drag.moved) return;
      // 落点在选区内部时松手不会移动，不显示插入光标。
      if (drag.drop === null || (drag.drop >= drag.start && drag.drop <= drag.end)) { hideCaret(); return; }
      placeCaret(drag.drop);
    };
    const onUp = (event) => {
      if (!drag) return;
      const state = drag;
      const at = offsetAt(event.clientX, event.clientY);
      finish();
      if (!textarea.isConnected) return;
      if (!state.moved) {
        // 选区内的普通点击：按原生行为折叠到点击位置。
        textarea.setSelectionRange(state.from, state.from);
        return;
      }
      if (at === null || (at >= state.start && at <= state.end)) {
        restore(state);
        return;
      }
      const text = textarea.value;
      const selected = text.slice(state.start, state.end);
      let from, to, replacement, selectedAt;
      if (at < state.start) {
        from = at;
        to = state.end;
        replacement = selected + text.slice(at, state.start);
        selectedAt = at;
      } else {
        from = state.start;
        to = at;
        replacement = text.slice(state.end, at) + selected;
        selectedAt = at - selected.length;
      }
      if (replacement === text.slice(from, to)) return;
      textarea.setSelectionRange(from, to);
      // 一次替换保住原生撤销栈：⌘Z 可整体撤销这次拖动。
      if (!document.execCommand('insertText', false, replacement)) {
        textarea.setRangeText(replacement, from, to, 'end');
        textarea.dispatchEvent(new Event('input', { bubbles: true }));
      }
      textarea.setSelectionRange(selectedAt, selectedAt + selected.length, 'forward');
    };
    textarea.addEventListener('mousedown', (event) => {
      if (event.button !== 0 || event.shiftKey || textarea.readOnly) return;
      const start = textarea.selectionStart;
      const end = textarea.selectionEnd;
      if (start === end) return;
      const at = offsetAt(event.clientX, event.clientY);
      if (at === null || at < start || at >= end) return;
      event.preventDefault();
      textarea.focus({ preventScroll: true });
      drag = { start, end, from: at, x: event.clientX, y: event.clientY, drop: at, moved: false };
      textarea.classList.add('dragging');
      window.addEventListener('mousemove', onMove, true);
      window.addEventListener('mouseup', onUp, true);
      window.addEventListener('blur', onCancel, true);
    });
  }

  function editorView(d) {
    const single = singlePane(d);
    const box = el('div', 'editor-wrap' + (single ? ' single' : ' split' + (state.previewFirst ? ' preview-first' : '')));
    const pane = el('div', 'editor-pane');
    pane.append(el('div', 'editor-label', '源码 · ' + d.encoding + ' · ' + d.newline));
    const textarea = el('textarea', 'editor-textarea');
    textarea.setAttribute('aria-label', '编辑 ' + d.name);
    textarea.spellcheck = false;
    textarea.wrap = 'soft';
    let savedSource = d.savedText;
    let savedDisplay = editorText(d, savedSource);
    textarea.value = d.text === savedSource ? savedDisplay : editorText(d);
    const editorContent = el('div', 'editor-content');
    const gutter = el('pre', 'editor-gutter');
    gutter.setAttribute('aria-hidden', 'true');
    const scroll = el('div', 'editor-scroll');
    const highlights = el('pre', 'editor-highlights');
    highlights.setAttribute('aria-hidden', 'true');
    scroll.append(highlights, textarea);
    // 纯文本单栏没有预览栏；打印时用这个同步的 pre 代替 textarea，
    // 避免表单控件在打印分页里被截断或重复计算高度。
    const printSrc = single ? el('pre', 'editor-print-src') : null;
    if (printSrc) {
      printSrc.setAttribute('aria-hidden', 'true');
      printSrc.textContent = textarea.value;
      scroll.append(printSrc);
    }
    editorContent.append(gutter, scroll);
    let gutterLines = '';
    let gutterFrame = 0;
    let gutterTimer = 0;
    let gutterTextValue = null;
    let gutterBoxWidth = -1;
    let gutterLineCount = -1;
    // 屏幕上预先记下纸面副本的文本，避免每次输入都回读整段 textContent。
    let printSrcText = printSrc ? textarea.value : null;
    const updateGutter = () => {
      if (!textarea.isConnected) return;
      const value = textarea.value;
      // 打印时 textarea 被隐藏，宽度和字体改取纸面正文 pre 的（两者的字体不同，
      // 必须用实际显示的那个节点来测量折行）。
      const source = textarea.clientWidth ? textarea : (printSrc || textarea);
      const boxWidth = source.clientWidth;
      if (printSrc && printSrcText !== value) {
        printSrcText = value;
        printSrc.textContent = value;
      }
      if (value === gutterTextValue && boxWidth === gutterBoxWidth) return;
      gutterTextValue = value;
      gutterBoxWidth = boxWidth;
      const cs = getComputedStyle(source);
      const width = boxWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
      // print 元素不会为末尾换行保留空行，纸面行号按逻辑行计算；屏幕上的 textarea 会。
      const lines = source === printSrc ? logicalLines(value) : value.split('\n');
      const text = gutterText(wrapRowCounts(lines, width, wrapStyle(source, cs)));
      if (text !== gutterLines) {
        gutterLines = text;
        gutter.textContent = text;
      }
      if (lines.length !== gutterLineCount) {
        gutterLineCount = lines.length;
        fitGutter(gutter, lines.length);
      }
    };
    const runGutter = () => {
      cancelAnimationFrame(gutterFrame);
      gutterFrame = requestAnimationFrame(updateGutter);
    };
    const scheduleGutter = () => { clearTimeout(gutterTimer); runGutter(); };
    const scheduleGutterSoon = () => {
      clearTimeout(gutterTimer);
      gutterTimer = setTimeout(runGutter, 120);
    };
    // 字号变化只重新测量行号列，不重建编辑器，保住光标、选区和撤销记录。
    textarea._lvFontChange = () => {
      gutterTextValue = null;
      gutterBoxWidth = -1;
      syncEditorHighlights();
      runGutter();
    };
    // 打印时按纸张宽度同步重测行号列（纯文本单栏直接打印编辑器的正文和行号）。
    textarea._lvRemeasure = () => {
      gutterTextValue = null;
      gutterBoxWidth = -1;
      updateGutter();
    };
    pane.append(editorContent); box.append(pane);
    textarea.addEventListener('scroll', () => { syncEditorHighlights(); onPaneScroll('source', textarea); }, { passive: true });
    new ResizeObserver(() => { syncEditorHighlights(); scheduleGutter(); }).observe(textarea);
    let timer;
    let preview = null;
    if (!single) {
      const previewPane = el('div', 'editor-preview');
      previewPane.append(el('div', 'editor-label', d.kind === 'text' ? '预览 · 代码' : '预览'));
      preview = el('div', 'editor-preview-content');
      preview.addEventListener('scroll', () => onPaneScroll('preview', preview), { passive: true });
      previewPane.append(preview);
      box.append(previewPane);
    }
    let previewedText = null;
    const refreshPreview = (initial = false) => {
      if (state.doc !== d || (!initial && (!state.editing || !box.isConnected))) return;
      if (!initial && d.text === previewedText) return;
      previewedText = d.text;
      refreshEditorPreview(d, preview);
    };
    textarea.addEventListener('input', () => {
      const text = normalizeText(textarea.value);
      // 进入编辑、撤销到初始显示、无修改保存均保留原始字节。
      if (savedSource !== d.savedText) {
        savedSource = d.savedText;
        savedDisplay = editorText(d, savedSource);
      }
      d.text = text === savedDisplay ? savedSource : text;
      scheduleGutterSoon();
      updateTools(false);
      scheduleMeta();
      if (search.open && !search.applying) scheduleSearch(textarea.selectionStart, false);
      clearTimeout(timer);
      timer = setTimeout(() => refreshPreview(), previewDelay(d.text.length));
    });
    textarea.addEventListener('keydown', (event) => {
      if (event.key === 'Tab') {
        event.preventDefault();
        document.execCommand('insertText', false, '\t');
        return;
      }
      // Markdown 的注释切换与 VS Code 一致：⌘/ 或 Ctrl+/。
      if (d.kind === 'markdown' && !event.altKey && !event.shiftKey && !event.isComposing &&
          (event.metaKey || event.ctrlKey) && (event.key === '/' || event.code === 'Slash')) {
        event.preventDefault();
        toggleMarkdownComment(textarea);
      }
    });
    enableTextDrag(textarea);
    scheduleGutter();
    refreshPreview(true);
    return box;
  }

  // ---------- 滚动一致性 ----------

  // 预览态滚的是 window，编辑态滚的是 textarea / 分栏预览；切换时按比例交接。
  const scrollMemory = {
    lastPane: 'preview',
    window: { top: 0, ratio: 0 },
    source: { top: 0, ratio: 0 },
    preview: { top: 0, ratio: 0 },
    toc: { top: 0, ratio: 0 },
  };
  let renderedDoc = null;
  let scrollEpoch = 0;
  const scrollExpected = new WeakMap();

  const scrollRange = (node) => Math.max(0, node.scrollHeight - node.clientHeight);

  function snapshotNode(node) {
    if (!node || !node.isConnected) return { top: 0, ratio: 0 };
    const range = scrollRange(node);
    return { top: node.scrollTop, ratio: range > 0 ? node.scrollTop / range : 0 };
  }

  function snapshotWindow() {
    const root = document.scrollingElement;
    if (!root) return { top: 0, ratio: 0 };
    const range = Math.max(0, root.scrollHeight - window.innerHeight);
    return { top: root.scrollTop, ratio: range > 0 ? root.scrollTop / range : 0 };
  }

  function setNodeScroll(node, ratio) {
    if (!node || !node.isConnected) return;
    const range = scrollRange(node);
    node.scrollTop = Math.max(0, Math.min(range, (ratio || 0) * range));
    scrollExpected.set(node, node.scrollTop);
  }

  function setWindowScroll(ratio) {
    const root = document.scrollingElement;
    if (!root) return;
    const range = Math.max(0, root.scrollHeight - window.innerHeight);
    window.scrollTo(0, Math.max(0, Math.min(range, (ratio || 0) * range)));
    scrollExpected.set(root, root.scrollTop);
  }

  function resetScrollMemory() {
    scrollMemory.lastPane = 'preview';
    for (const key of ['window', 'source', 'preview', 'toc']) scrollMemory[key] = { top: 0, ratio: 0 };
    scrollEpoch++;
  }

  function captureScroll(wasEditing) {
    if (wasEditing) {
      scrollMemory.source = snapshotNode(document.querySelector('.editor-textarea'));
      scrollMemory.preview = snapshotNode(document.querySelector('.editor-preview-content'));
    } else {
      scrollMemory.window = snapshotWindow();
    }
    scrollMemory.toc = snapshotNode($('toc'));
    return {
      lastPane: scrollMemory.lastPane,
      hasPreview: !!document.querySelector('.editor-preview-content'),
      window: scrollMemory.window,
      source: scrollMemory.source,
      preview: scrollMemory.preview,
      toc: scrollMemory.toc,
    };
  }

  function applyHandoff(wasEditing, handoff) {
    if (!handoff) return;
    if (state.editing) {
      const source = document.querySelector('.editor-textarea');
      const preview = document.querySelector('.editor-preview-content');
      if (!wasEditing) {
        setNodeScroll(source, handoff.window.ratio);
        setNodeScroll(preview, handoff.window.ratio);
        scrollMemory.lastPane = preview ? 'preview' : 'source';
      } else {
        setNodeScroll(source, handoff.source.ratio);
        setNodeScroll(preview, handoff.preview.ratio);
      }
      syncEditorHighlights();
      setNodeScroll($('toc'), handoff.toc.ratio);
    } else {
      const pane = wasEditing
        ? (handoff.lastPane === 'preview' && handoff.hasPreview ? handoff.preview : handoff.source)
        : handoff.window;
      setWindowScroll(pane.ratio);
      setNodeScroll($('toc'), handoff.toc.ratio);
    }
  }

  function onPaneScroll(key, node) {
    const expected = scrollExpected.get(node);
    scrollExpected.delete(node);
    if (expected !== undefined && Math.abs(node.scrollTop - expected) <= 1) return;
    const range = scrollRange(node);
    scrollMemory[key] = { top: node.scrollTop, ratio: range > 0 ? node.scrollTop / range : 0 };
    scrollMemory.lastPane = key;
    scrollEpoch++;
  }

  window.addEventListener('scroll', () => {
    if (document.body.classList.contains('editing')) return;
    const root = document.scrollingElement;
    if (!root) return;
    const expected = scrollExpected.get(root);
    scrollExpected.delete(root);
    if (expected !== undefined && Math.abs(root.scrollTop - expected) <= 1) return;
    const range = Math.max(0, root.scrollHeight - window.innerHeight);
    scrollMemory.window = { top: root.scrollTop, ratio: range > 0 ? root.scrollTop / range : 0 };
    scrollEpoch++;
  }, { passive: true });

  // ---------- 渲染入口 ----------

  function render(preserveScroll = true) {
    const d = state.doc;
    const wasEditing = document.body.classList.contains('editing');
    const sameDoc = state.doc === renderedDoc;
    const handoff = preserveScroll && sameDoc ? captureScroll(wasEditing) : null;
    if (!sameDoc || !preserveScroll) resetScrollMemory();
    document.body.classList.toggle('editing', state.editing);
    updateTools();

    const modes = MODES[d.kind] || [];
    if (!state.mode || !modes.some(([m]) => m === state.mode)) {
      const saved = store.get('mode.' + d.kind, null);
      state.mode = modes.some(([m]) => m === saved) ? saved : (modes[0] ? modes[0][0] : null);
    }
    const nav = $('modes');
    nav.replaceChildren(...modes.map(([m, label]) => {
      const b = el('button', m === state.mode ? 'on' : '', label);
      b.type = 'button';
      b.onclick = () => {
        if (state.saving) return;
        if (search.open && !state.editing) closeSearch(false);
        state.mode = m;
        store.set('mode.' + d.kind, m);
        if (state.editing) {
          nav.querySelectorAll('button').forEach((button) => button.classList.toggle('on', button === b));
          refreshEditorPreview();
        } else {
          render();
        }
      };
      return b;
    }));
    nav.hidden = modes.length < 2;

    const msgs = documentNotices();

    const view = $('view');
    const toc = $('toc');
    toc.hidden = true;
    toc.replaceChildren();
    $('btn-toc').hidden = true;

    let content;
    try {
      content = state.editing ? editorView(d) : (search.open && d.text !== undefined ? sourceView(d.text, d.lang) : RENDER[d.kind](d, msgs));
    } catch (err) {
      console.error(err);
      msgs.push('渲染失败，已改为显示源码：' + (err && err.stack ? err.stack : String(err)));
      content = d.text !== undefined ? sourceView(d.text, null) : el('div', 'empty', String(err));
    }
    view.replaceChildren(content);
    if (!state.editing) notice(msgs);
    applyHandoff(wasEditing, handoff);
    renderedDoc = state.doc;
    if (handoff) {
      const epoch = scrollEpoch;
      const doc = state.doc;
      const editing = state.editing;
      requestAnimationFrame(() => {
        if (scrollEpoch !== epoch || state.doc !== doc || state.editing !== editing) return;
        applyHandoff(wasEditing, handoff);
      });
    }
    if (search.open) {
      if (d.text === undefined) closeSearch(false);
      else if (!search.applying) runSearch();
    }
  }

  const RENDER = {
    markdown(d, msgs) { return markdownView(d, msgs); },
    json(d, msgs, mode = state.mode) {
      let value;
      try {
        value = parseJson(d.text);
      } catch (err) {
        msgs.push('JSON 解析失败：' + err.message);
        return sourceView(d.text, 'json');
      }
      if (mode === 'pretty') return sourceView(JSON.stringify(value, null, 2), 'json');
      const root = el('div', 'json');
      root.append(jsonNode(undefined, value, 0, undefined, { left: JSON_NODE_BUDGET }));
      return root;
    },
    jsonl(d, msgs) { return jsonlView(d, msgs); },
    csv(d) { return tableView(d.text, null); },
    tsv(d) { return tableView(d.text, '\t'); },
    svg(d) {
      if (d.previewUrl) URL.revokeObjectURL(d.previewUrl);
      d.previewUrl = URL.createObjectURL(new Blob([d.text], { type: 'image/svg+xml' }));
      return imageView({ ...d, imageUrl: d.previewUrl });
    },
    image(d) { return imageView(d); },
    text(d) { return sourceView(d.text, d.lang); },
    binary(d) { return el('div', 'empty', `这是二进制文件（${fmtSize(d.size)}），无法按文本预览。`); },
  };

  // ---------- 源码 ----------

  // 自动换行后，一个逻辑行可能占多行显示；行号只标首行，续行标 WRAP_MARK。
  const WRAP_MARK = '...';

  function logicalLines(text) {
    if (!text) return [];
    const lines = text.split('\n');
    if (lines.length > 1 && text.endsWith('\n')) lines.pop();
    return lines;
  }

  const expandTabs = (text, size) => text.replace(/\t/g, (_, offset) => ' '.repeat(size - (offset % size)));

  const measureCanvas = document.createElement('canvas');
  const measureCtx = measureCanvas.getContext('2d');

  function wrapStyle(node, cs = getComputedStyle(node)) {
    const fontSize = parseFloat(cs.fontSize) || 13;
    return {
      font: cs.font,
      canvasFont: [cs.fontStyle, cs.fontWeight, cs.fontSize, cs.fontFamily].filter(Boolean).join(' '),
      lineHeight: parseFloat(cs.lineHeight) || fontSize * 1.55,
      tabSize: cs.tabSize,
    };
  }

  // 与文本框 / pre 同款字体、宽度和换行规则，因此折行位置与显示一致。
  let wrapBox = null;
  function wrapMirror() {
    if (!wrapBox) {
      wrapBox = el('div');
      wrapBox.setAttribute('aria-hidden', 'true');
      wrapBox.style.cssText = 'position:fixed;top:0;left:0;z-index:-1;visibility:hidden;pointer-events:none;box-sizing:border-box;padding:0;border:0;margin:0;overflow:hidden;';
      document.body.append(wrapBox);
    }
    return wrapBox;
  }

  function wrapRowCounts(texts, width, style) {
    const counts = new Array(texts.length).fill(1);
    if (!texts.length || !(width > 0)) return counts;
    let fontReady = false;
    try { measureCtx.font = style.canvasFont; fontReady = true; } catch (_) { /* 字体简写无法解析时逐个测量 */ }
    const tabSize = parseFloat(style.tabSize) || 4;
    // 预筛只对纯 ASCII 行生效：等宽字体下单个码点的 advance 不会超过采样字符，
    // 且确实存在比 '漢'/'😀' 更宽的 fallback 字形（如 U+2E3B、U+FDFD），
    // 非 ASCII 行一律精确测量，避免漏掉续行标记。
    let maxChar = Infinity;
    if (WRAP_FAST_PATH && fontReady) {
      try {
        maxChar = Math.max(...['M', 'W', '@', '%', '&', '😀'].map((c) => measureCtx.measureText(c).width));
        if (!(maxChar > 0) || maxChar === Infinity) maxChar = Infinity;
      } catch (_) { maxChar = Infinity; }
    }
    const sureFits = maxChar === Infinity ? 0 : Math.floor(width * 0.90 / maxChar);
    const candidates = [];
    for (let i = 0; i < texts.length; i++) {
      const line = texts[i];
      const tab = line.indexOf('\t') >= 0;
      if (!tab && sureFits && line.length <= sureFits && !/[^\x00-\x7F]/.test(line)) continue;
      let w;
      try { w = measureCtx.measureText(tab ? expandTabs(line, tabSize) : line).width; }
      catch (_) { w = Infinity; }
      // 画布与布局的度量可能略有差异，接近容器宽度时改用真实布局测量。
      if (w > width * 0.95) candidates.push(i);
    }
    if (!candidates.length) return counts;
    const box = wrapMirror();
    box.style.width = width + 'px';
    box.style.font = style.font;
    box.style.lineHeight = style.lineHeight + 'px';
    box.style.tabSize = style.tabSize;
    const divs = candidates.map((i) => {
      const div = el('div');
      div.style.cssText = 'display:block;width:100%;min-height:' + style.lineHeight + 'px;white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;';
      div.textContent = texts[i];
      box.append(div);
      return div;
    });
    for (let k = 0; k < divs.length; k++) {
      counts[candidates[k]] = Math.max(1, Math.round(divs[k].offsetHeight / style.lineHeight));
    }
    box.replaceChildren();
    return counts;
  }

  function gutterText(counts) {
    const out = [];
    for (let i = 0; i < counts.length; i++) {
      out.push(String(i + 1));
      for (let k = 1; k < counts[i]; k++) out.push(WRAP_MARK);
    }
    return out.join('\n');
  }

  // 续行标记固定占三列，避免行号列在换行标记出现时变宽、反过来改变折行位置。
  function fitGutter(gutter, lineTotal) {
    const digits = Math.max(3, String(Math.max(1, lineTotal)).length);
    gutter.style.minWidth = 'calc(' + digits + 'ch + 26px)';
  }

  function sourceView(text, lang) {
    const box = el('div', 'code-wrap');
    const lines = logicalLines(text);
    const gutter = el('pre', 'gutter');
    gutter.setAttribute('aria-hidden', 'true');
    fitGutter(gutter, lines.length);
    gutter.textContent = gutterText(new Array(lines.length).fill(1));
    const pre = el('pre', 'src');
    const code = el('code', 'hljs');
    if (lang && text.length <= HIGHLIGHT_LIMIT && hljs.getLanguage(lang)) {
      code.innerHTML = hljs.highlight(text, { language: lang, ignoreIllegals: true }).value;
    } else {
      code.textContent = text;
    }
    pre.append(code);
    box.append(gutter, pre);

    // 页宽和缩放后的内容宽度带小数，clientWidth 取整会让临界行少算一行；
    // 用计算样式里的精确宽度测量，打印时行号才与正文逐行一致。
    let lastWidth = -1;
    const contentWidth = () => {
      const cs = getComputedStyle(pre);
      return parseFloat(cs.width) - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    };
    const updateGutter = () => {
      const width = contentWidth();
      gutter.textContent = gutterText(wrapRowCounts(lines, width, wrapStyle(pre)));
      lastWidth = width;
    };
    let frame = 0;
    let observer;
    const schedule = () => {
      // 打印布局下 rAF 不保证在输出前执行：页宽变化时直接同步重测。
      if (printQuery.matches) {
        if (contentWidth() !== lastWidth) updateGutter();
        return;
      }
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!pre.isConnected) { observer.disconnect(); return; }
        if (contentWidth() === lastWidth) return;
        updateGutter();
      });
    };
    observer = new ResizeObserver(schedule);
    observer.observe(pre);
    pre._lvFontChange = () => {
      lastWidth = -1;
      schedule();
    };
    // 打印前同步按打印页宽重新测量折行，保证行号列与正文逐行对齐。
    pre._lvRemeasure = () => {
      lastWidth = -1;
      updateGutter();
    };
    schedule();
    return box;
  }

  // ---------- Markdown ----------

  const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function highlightBlock(text, lang) {
    const body = lang && text.length <= HIGHLIGHT_LIMIT ? hljs.highlight(text, { language: lang, ignoreIllegals: true }).value : escapeHtml(text);
    return `<pre><code class="hljs${lang ? ' language-' + escapeHtml(lang) : ''}">${body}</code></pre>\n`;
  }

  // 按源码顺序记录每个标题 token 的字符偏移；嵌套在引用 / 列表里的标题也算。
  function headingSourceOffsets(tokens, source) {
    const offsets = [];
    const walk = (list, from, to) => {
      let cursor = from;
      for (const token of list) {
        let start = source.indexOf(token.raw, cursor);
        if (start < 0 || start >= to) start = cursor;
        if (token.type === 'heading') offsets.push(start);
        else if (token.type === 'blockquote') walk(token.tokens, start, start + token.raw.length);
        else if (token.type === 'list') for (const item of token.items) walk(item.tokens, start, start + token.raw.length);
        cursor = start + token.raw.length;
      }
    };
    walk(tokens, 0, source.length);
    return offsets;
  }

  // 给顶层渲染块记录源码区间，复制预览时据此恢复源码中的空行。
  function annotateMarkdownBlocks(root, tokens, source, base) {
    const blocks = [];
    let cursor = 0;
    for (const token of tokens) {
      const raw = token.raw || '';
      let start = source.indexOf(raw, cursor);
      if (start < 0) start = cursor;
      cursor = start + raw.length;
      if (['heading', 'paragraph', 'code', 'table', 'blockquote', 'list', 'hr'].includes(token.type)) {
        blocks.push({ start: start + base, end: cursor + base, type: token.type });
      }
    }
    const elements = [...root.children].filter((node) => !node.classList.contains('front-matter'));
    let index = 0;
    const matches = (element, type) => {
      if (type === 'heading') return /^H[1-6]$/.test(element.tagName);
      if (type === 'list') return element.tagName === 'UL' || element.tagName === 'OL';
      return { paragraph: 'P', code: 'PRE', table: 'TABLE', blockquote: 'BLOCKQUOTE', hr: 'HR' }[type] === element.tagName;
    };
    for (const block of blocks) {
      while (index < elements.length) {
        const element = elements[index++];
        if (!matches(element, block.type)) continue;
        element.dataset.sourceEnd = String(block.end);
        if (element.dataset.source === undefined) element.dataset.source = String(block.start);
        break;
      }
    }
  }

  function rangeInnerText(range) {
    const holder = el('div');
    holder.style.cssText = 'position:fixed;left:-10000px;top:0;white-space:pre-wrap;';
    holder.append(range.cloneContents());
    document.body.append(holder);
    const text = holder.innerText;
    holder.remove();
    return text;
  }

  // 预览里跨多个块复制时，用块间源码换行数替换浏览器折叠后的段落间隔，保留空行。
  function copyMarkdownSelection(event, root, source) {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !selection.rangeCount) return;
    const range = selection.getRangeAt(0);
    if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return;
    const blocks = [];
    for (const node of root.children) {
      if (!(node instanceof Element) || !range.intersectsNode(node)) continue;
      if (node.dataset.source === undefined) return;
      blocks.push(node);
    }
    if (blocks.length < 2) return;
    let text = '';
    for (let i = 0; i < blocks.length; i++) {
      const block = blocks[i];
      const blockRange = document.createRange();
      blockRange.selectNode(block);
      const sub = range.cloneRange();
      if (sub.compareBoundaryPoints(Range.START_TO_START, blockRange) < 0) sub.setStart(blockRange.startContainer, blockRange.startOffset);
      if (sub.compareBoundaryPoints(Range.END_TO_END, blockRange) > 0) sub.setEnd(blockRange.endContainer, blockRange.endOffset);
      const part = (sub.toString() === block.textContent ? block.innerText : rangeInnerText(sub)).replace(/^\n+|\n+$/g, '');
      if (i) {
        const previous = blocks[i - 1];
        const gap = source.slice(Number(previous.dataset.sourceEnd), Number(block.dataset.source));
        text += '\n'.repeat(Math.max(1, (gap.match(/\n/g) || []).length));
      }
      text += part;
    }
    if (!text) return;
    event.clipboardData.setData('text/plain', text);
    const holder = el('div');
    holder.append(range.cloneContents());
    event.clipboardData.setData('text/html', holder.innerHTML);
    event.preventDefault();
  }

  let headingOffsets = [];
  let headingSeq = 0;

  const markdown = new marked.Marked({
    gfm: true,
    renderer: {
      code({ text, lang }) { return highlightBlock(text, fenceLang(lang)); },
      // 目录条目靠 data-source 找到源码位置，编辑模式下两边一起跳转。
      heading({ tokens, depth }) {
        const offset = headingOffsets[headingSeq++];
        const attr = offset === undefined ? '' : ` data-source="${offset}"`;
        return `<h${depth}${attr}>${this.parser.parseInline(tokens)}</h${depth}>\n`;
      },
    },
  });

  const URI_OK = /^(?:(?:(?:f|ht)tps?|file|liteviewer|mailto|tel|callto|sms|cid|xmpp|matrix):|[^a-z]|[a-z+.\-]+(?:[^a-z+.\-:]|$))/i;

  function markdownView(d, msgs) {
    let src = d.text;
    let front = '';
    let frontLength = 0;
    const fm = /^---\r?\n([\s\S]*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/.exec(src);
    if (fm) {
      front = highlightBlock(fm[1], 'yaml').replace('<pre>', '<pre class="front-matter">');
      frontLength = fm[0].length;
      src = src.slice(frontLength);
    }
    const tokens = markdown.lexer(src);
    headingOffsets = headingSourceOffsets(tokens, src).map((offset) => offset + frontLength);
    headingSeq = 0;
    const html = DOMPurify.sanitize(front + markdown.parser(tokens), { ALLOWED_URI_REGEXP: URI_OK, ADD_ATTR: ['target'] });
    const root = el('article', 'md');
    root.innerHTML = html;
    annotateMarkdownBlocks(root, tokens, src, frontLength);
    root.addEventListener('copy', (event) => copyMarkdownSelection(event, root, d.text));
    fixLinks(root, d, msgs);
    buildToc(root);
    return root;
  }

  const hasScheme = (ref) => /^[a-z][a-z0-9+.\-]*:/i.test(ref);

  function resolveRef(ref, d) {
    if (hasScheme(ref)) return ref;
    if (ref.startsWith('#') || !d.dirUrl) return null;
    try { return new URL(ref, d.dirUrl).href; } catch (_) { return null; }
  }

  function fixLinks(root, d, msgs) {
    let unresolved = 0;
    for (const img of root.querySelectorAll('img[src]')) {
      const raw = img.getAttribute('src');
      const abs = resolveRef(raw, d);
      if (abs) img.src = abs;
      else if (!hasScheme(raw)) unresolved++;
      img.addEventListener('error', () => {
        const box = el('span', 'img-broken', '图片无法加载：' + (abs ? decodeURI(abs) : raw));
        box.title = raw;
        img.replaceWith(box);
      }, { once: true });
    }
    if (unresolved) msgs.push(`有 ${unresolved} 张相对路径图片无法定位：拖放或“打开…”的文件拿不到所在目录，从访达 / 程序坞打开即可正常显示。`);

    for (const a of root.querySelectorAll('a[href]')) {
      const href = a.getAttribute('href');
      if (href.startsWith('#')) continue;
      if (/^(https?|mailto):/i.test(href)) {
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        continue;
      }
      const abs = resolveRef(href, d);
      if (!abs || !abs.startsWith('file:')) continue;
      const target = decodeURIComponent(new URL(abs).pathname);
      a.title = target;
      if (d.path && viewable(target)) {
        a.href = 'liteviewer://open?path=' + encodeURIComponent(target);
      } else {
        a.href = abs;
        a.target = '_blank';
      }
    }
  }

  function slugify(s) {
    return s.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-');
  }

  function buildToc(root) {
    const toc = $('toc');
    toc.replaceChildren();
    toc.hidden = true;
    $('btn-toc').hidden = true;
    const used = new Map();
    const heads = [...root.querySelectorAll('h1, h2, h3, h4, h5, h6')];
    for (const h of heads) {
      if (h.id) continue;
      const base = slugify(h.textContent) || 'section';
      const n = used.get(base) || 0;
      used.set(base, n + 1);
      h.id = n ? `${base}-${n}` : base;
    }
    const items = heads.filter((h) => h.tagName <= 'H4');
    if (items.length < 3) return;
    const top = Math.min(...items.map((h) => Number(h.tagName[1])));
    toc.replaceChildren(...items.map((h) => {
      const a = el('a', 'l' + (Number(h.tagName[1]) - top + 1), h.textContent);
      a.href = '#' + encodeURIComponent(h.id);
      if (state.editing) {
        // 编辑模式同时滚动预览和源码；不改变光标或选区。
        a.addEventListener('click', (event) => {
          event.preventDefault();
          const preview = document.querySelector('.editor-preview-content');
          if (preview) {
            const y = h.getBoundingClientRect().top - preview.getBoundingClientRect().top + preview.scrollTop - 8;
            preview.scrollTop = Math.max(0, y);
          }
          const textarea = document.querySelector('.editor-textarea');
          if (textarea && h.dataset.source !== undefined) scrollTextareaToOffset(textarea, Number(h.dataset.source));
        });
      }
      return a;
    }));
    toc.hidden = !state.toc;
    $('btn-toc').hidden = false;
    $('btn-toc').classList.toggle('on', state.toc);
  }

  // ---------- JSON ----------

  // 保留超出 JS 精度的数字原文（例如 19 位 ID），避免树和格式化视图里数值失真
  function parseJson(text) {
    if (typeof JSON.rawJSON !== 'function') return JSON.parse(text);
    return JSON.parse(text, (k, v, ctx) => (
      typeof v === 'number' && ctx && ctx.source !== undefined && ctx.source !== String(v) ? JSON.rawJSON(ctx.source) : v
    ));
  }

  const isRaw = (v) => typeof JSON.isRawJSON === 'function' && JSON.isRawJSON(v);

  function primSpan(v) {
    if (isRaw(v)) return el('span', 'n', v.rawJSON);
    if (v === null) return el('span', 'z', 'null');
    switch (typeof v) {
      case 'string': return el('span', 's', JSON.stringify(v));
      case 'number': return el('span', 'n', String(v));
      case 'boolean': return el('span', 'b', String(v));
      default: return el('span', 'c', String(v));
    }
  }

  function previewOf(v, budget) {
    if (isRaw(v)) return v.rawJSON;
    if (v === null || typeof v !== 'object') {
      const s = typeof v === 'string' ? JSON.stringify(v) : String(v);
      return s.length > budget ? s.slice(0, budget) + '…' : s;
    }
    const arr = Array.isArray(v);
    const keys = arr ? null : Object.keys(v);
    const len = arr ? v.length : keys.length;
    if (!len) return arr ? '[]' : '{}';
    if (budget < 8) return arr ? '[…]' : '{…}';
    let out = arr ? '[' : '{';
    for (let i = 0; i < len; i++) {
      const part = (arr ? '' : keys[i] + ': ') + previewOf(arr ? v[i] : v[keys[i]], Math.max(8, budget - out.length));
      if (out.length + part.length > budget) return out + (i ? ', …' : '…') + (arr ? ']' : '}');
      out += (i ? ', ' : '') + part;
    }
    return out + (arr ? ']' : '}');
  }

  function keyLabel(key) {
    return typeof key === 'number' ? el('span', 'c', key + ': ') : el('span', 'k', key + ': ');
  }

  // 一次只渲染 PAGE 个子节点，其余用“显示更多”按需追加。
  // budget 只限制初始自动展开，用户手动展开不受限制。
  function pagedAppend(container, total, makeItem, unit, budget = null) {
    let shown = 0;
    const more = el('button', 'more');
    more.type = 'button';
    const step = (limited = true) => {
      let end = Math.min(total, shown + PAGE);
      if (limited && budget) end = Math.min(end, shown + Math.max(0, budget.left));
      if (end > shown) {
        const frag = document.createDocumentFragment();
        for (; shown < end; shown++) frag.append(makeItem(shown));
        more.before(frag);
      }
      if (shown >= total) more.remove();
      else more.textContent = `显示更多（已显示 ${shown.toLocaleString()} / ${total.toLocaleString()} ${unit}）`;
    };
    more.onclick = () => step(false);
    container.append(more);
    step();
  }

  function jsonNode(key, value, depth, label, budget = null) {
    if (budget) budget.left--;
    if (value === null || typeof value !== 'object' || isRaw(value)) {
      const row = el('div', 'row');
      if (label) row.append(label);
      if (key !== undefined) row.append(keyLabel(key));
      row.append(primSpan(value));
      return row;
    }
    const arr = Array.isArray(value);
    const keys = arr ? null : Object.keys(value);
    const len = arr ? value.length : keys.length;
    if (!len) {
      const row = el('div', 'row');
      if (label) row.append(label);
      if (key !== undefined) row.append(keyLabel(key));
      row.append(el('span', 'c', arr ? '[]' : '{}'));
      return row;
    }
    const d = el('details');
    const s = el('summary');
    if (label) s.append(label);
    if (key !== undefined) s.append(keyLabel(key));
    s.append(el('span', 'c', arr ? `[${len} 项]` : `{${len} 个键}`));
    s.append(el('span', 'pv', ' ' + previewOf(value, 120)));
    d.append(s);
    const fill = (limited = true) => {
      if (d.dataset.filled) return;
      d.dataset.filled = '1';
      pagedAppend(
        d, len,
        (i) => (arr ? jsonNode(i, value[i], depth + 1, undefined, budget) : jsonNode(keys[i], value[keys[i]], depth + 1, undefined, budget)),
        arr ? '项' : '个键',
        limited ? budget : null,
      );
    };
    d.addEventListener('toggle', () => { if (d.open) fill(false); });
    if (depth < 2 && (!budget || budget.left > 0)) { d.open = true; fill(true); }
    return d;
  }

  function jsonlView(d, msgs) {
    const lines = d.text.split(/\r?\n/);
    const records = [];
    let bad = 0;
    lines.forEach((line, i) => { if (line.trim()) records.push(i); });
    const root = el('div', 'json');
    pagedAppend(root, records.length, (r) => {
      const i = records[r];
      const item = el('div', 'jsonl-item');
      const label = el('span', 'ln', String(i + 1));
      let value;
      try {
        value = parseJson(lines[i]);
      } catch (err) {
        bad++;
        const row = el('div', 'row');
        row.append(label, el('span', 'bad', lines[i] + '    ← ' + err.message));
        item.append(row);
        return item;
      }
      const node = jsonNode(undefined, value, 2, label);
      item.append(node);
      return item;
    }, '条');
    if (bad) msgs.push(`前 ${Math.min(records.length, PAGE)} 条中有 ${bad} 行不是合法 JSON，已标红。`);
    setMeta(records.length.toLocaleString() + ' 条记录');
    return root;
  }

  // ---------- CSV / TSV ----------

  function sniffDelimiter(text) {
    const first = text.slice(0, text.indexOf('\n') === -1 ? text.length : text.indexOf('\n'));
    let best = ',';
    let max = 0;
    for (const c of [',', ';', '\t', '|']) {
      const n = first.split(c).length - 1;
      if (n > max) { max = n; best = c; }
    }
    return best;
  }

  function parseDelimited(text, delim) {
    const quoted = delim !== '\t';
    const rows = [];
    let row = [];
    let i = 0;
    const n = text.length;
    const fieldEnd = (k) => {
      while (k < n && text[k] !== delim && text[k] !== '\n' && text[k] !== '\r') k++;
      return k;
    };
    while (i < n) {
      let field;
      if (quoted && text[i] === '"') {
        let j = i + 1;
        field = '';
        for (;;) {
          const q = text.indexOf('"', j);
          if (q === -1) { field += text.slice(j); j = n; break; }
          field += text.slice(j, q);
          if (text[q + 1] === '"') { field += '"'; j = q + 2; } else { j = q + 1; break; }
        }
        const k = fieldEnd(j);
        field += text.slice(j, k);
        i = k;
      } else {
        const k = fieldEnd(i);
        field = text.slice(i, k);
        i = k;
      }
      row.push(field);
      if (i >= n) break;
      if (text[i] === delim) {
        i++;
        if (i >= n) row.push('');
        continue;
      }
      if (text[i] === '\r' && text[i + 1] === '\n') i++;
      i++;
      rows.push(row);
      row = [];
    }
    if (row.length) rows.push(row);
    return rows;
  }

  function tableView(text, delim) {
    const rows = parseDelimited(text.replace(/^\uFEFF/, ''), delim || sniffDelimiter(text));
    if (!rows.length) return el('div', 'empty', '空表格');
    const cols = rows.reduce((m, r) => Math.max(m, r.length), 0);
    setMeta(`${(rows.length - 1).toLocaleString()} 行 × ${cols} 列`);
    const wrap = el('div', 'table-wrap');
    const table = el('table', 'grid');
    const thead = el('thead');
    const htr = el('tr');
    htr.append(el('th', 'idx', '#'));
    for (let c = 0; c < cols; c++) htr.append(el('th', '', rows[0][c] !== undefined ? rows[0][c] : ''));
    thead.append(htr);
    const tbody = el('tbody');
    table.append(thead, tbody);
    wrap.append(table);
    let shown = 1;
    const more = el('button', 'more');
    more.type = 'button';
    const step = () => {
      const end = Math.min(rows.length, shown + TABLE_PAGE);
      const frag = document.createDocumentFragment();
      for (; shown < end; shown++) {
        const tr = el('tr');
        tr.append(el('td', 'idx', String(shown)));
        const r = rows[shown];
        for (let c = 0; c < cols; c++) {
          const td = el('td', '', r[c] !== undefined ? r[c] : '');
          if (r[c] && r[c].length > 60) td.title = r[c];
          tr.append(td);
        }
        frag.append(tr);
      }
      tbody.append(frag);
      if (shown >= rows.length) more.remove();
      else more.textContent = `显示更多（已显示 ${(shown - 1).toLocaleString()} / ${(rows.length - 1).toLocaleString()} 行）`;
    };
    more.onclick = step;
    wrap.append(more);
    step();
    return wrap;
  }

  // ---------- 图片 ----------

  function imageView(d) {
    const box = el('div', 'image');
    if (!d.imageUrl) return el('div', 'empty', '无法载入图片');
    const img = el('img');
    img.alt = d.name;
    img.src = d.imageUrl;
    img.onload = () => setMeta(`${img.naturalWidth} × ${img.naturalHeight}`);
    img.onerror = () => box.replaceChildren(el('div', 'img-broken', '图片无法加载：' + (d.path || d.name)));
    img.onclick = () => box.classList.toggle('actual');
    box.append(img);
    return box;
  }

  // ---------- 查找与替换 ----------

  const search = {
    open: false, replacing: false, regex: false, matchCase: false,
    matches: [], index: -1, text: '', pending: false, applying: false,
    truncated: false, worker: null, timer: null, timeout: null, feedback: '',
  };

  // 在 Worker 中执行用户正则；超时可终止，避免复杂表达式阻塞页面。
  function searchWorker() {
    self.onmessage = ({ data }) => {
      try {
        const { text, pattern, flags, action, replacement, start } = data;
        if (action === 'replace') {
          const regex = new RegExp(pattern, flags.replace('g', '') + 'y');
          regex.lastIndex = start;
          self.postMessage({ text: text.replace(regex, replacement) });
        } else if (action === 'replaceAll') {
          self.postMessage({ text: text.replace(new RegExp(pattern, flags), replacement) });
        } else {
          const LIMIT = 10000;
          const matches = [];
          let truncated = false;
          for (const match of text.matchAll(new RegExp(pattern, flags))) {
            if (matches.length >= LIMIT) { truncated = true; break; }
            matches.push([match.index, match.index + match[0].length]);
          }
          self.postMessage({ matches, truncated });
        }
      } catch (error) { self.postMessage({ error: error.message }); }
    };
  }
  const searchWorkerUrl = URL.createObjectURL(new Blob(['(' + searchWorker.toString() + ')()'], { type: 'text/javascript' }));

  function stopSearch() {
    clearTimeout(search.timer);
    clearTimeout(search.timeout);
    search.worker?.terminate();
    search.worker = null;
    search.pending = false;
  }

  function searchStatus(text = '', error = false) {
    $('search-status').textContent = text;
    $('search-status').classList.toggle('error', error);
    $('find-input').setAttribute('aria-invalid', String(error));
  }

  function updateSearchTools() {
    const available = search.matches.length > 0 && !search.pending;
    $('btn-find-prev').disabled = !available;
    $('btn-find-next').disabled = !available;
    $('btn-replace').disabled = !available || !editable(state.doc) || state.saving;
    $('btn-replace-all').disabled = $('btn-replace').disabled;
    $('replace-input').disabled = !editable(state.doc) || state.saving;
    $('search-count').textContent = search.pending ? '查找中' : (search.matches.length
      ? `${search.index + 1} / ${search.matches.length}${search.truncated ? '+' : ''}`
      : ($('find-input').value ? '无匹配' : ''));
    $('btn-find').setAttribute('aria-expanded', String(search.open));
    $('btn-find').classList.toggle('on', search.open);
  }

  function searchRequest(action, onResult) {
    stopSearch();
    search.pending = true;
    updateSearchTools();
    const worker = new Worker(searchWorkerUrl);
    search.worker = worker;
    const finish = () => {
      clearTimeout(search.timeout);
      worker.terminate();
      search.worker = null;
      search.pending = false;
    };
    const fail = (message) => {
      if (search.worker !== worker) return;
      finish();
      searchStatus(message, true);
      updateSearchTools();
    };
    worker.onmessage = ({ data }) => {
      if (search.worker !== worker) return;
      finish();
      if (data.error) searchStatus('正则表达式错误：' + data.error, true);
      else onResult(data);
      updateSearchTools();
    };
    worker.onerror = (event) => { event.preventDefault(); fail('查找失败：' + event.message); };
    search.timeout = setTimeout(() => fail('查找耗时过长，请简化正则表达式或缩小匹配范围。'), 2000);
    const query = $('find-input').value;
    worker.postMessage({
      text: search.text,
      pattern: search.regex ? query : query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'),
      flags: 'gmu' + (search.matchCase ? '' : 'i'), action,
      replacement: search.regex ? $('replace-input').value : $('replace-input').value.replace(/\$/g, '$$$$'),
      start: search.matches[search.index]?.[0],
    });
  }

  // 匹配结果不变时只移动“当前项”，避免每次导航都重建上万个高亮节点。
  const editorHighlightCache = { overlay: null, text: null, matches: null, marks: null, index: -1 };
  const viewHighlightCache = { code: null, matches: null, rangeAt: null, ranges: null };

  function clearSearchHighlights() {
    document.querySelector('.editor-highlights')?.replaceChildren();
    if (window.CSS?.highlights) {
      CSS.highlights.delete('lv-search');
      CSS.highlights.delete('lv-search-current');
    }
    Object.assign(editorHighlightCache, { overlay: null, text: null, matches: null, marks: null, index: -1 });
    Object.assign(viewHighlightCache, { code: null, matches: null, rangeAt: null, ranges: null });
  }

  function syncEditorHighlights() {
    const textarea = document.querySelector('.editor-textarea');
    const overlay = document.querySelector('.editor-highlights');
    if (!textarea || !overlay) return;
    overlay.style.width = textarea.clientWidth + 'px';
    overlay.scrollTop = textarea.scrollTop;
    overlay.scrollLeft = textarea.scrollLeft;
    const gutter = document.querySelector('.editor-gutter');
    if (gutter) gutter.scrollTop = textarea.scrollTop;
  }

  function highlightEditorSearch() {
    const overlay = document.querySelector('.editor-highlights');
    if (!overlay) return;
    const cache = editorHighlightCache;
    if (cache.overlay === overlay && cache.text === search.text && cache.matches === search.matches && cache.marks) {
      if (cache.index !== search.index) {
        cache.marks[cache.index]?.classList.remove('current');
        cache.marks[search.index]?.classList.add('current');
        cache.index = search.index;
      }
      syncEditorHighlights();
      return;
    }
    const fragment = document.createDocumentFragment();
    const marks = [];
    let offset = 0;
    // 高亮全部匹配（匹配本身已限制在 10,000 处以内）；当前项另行描边。
    search.matches.forEach(([start, end], i) => {
      fragment.append(document.createTextNode(search.text.slice(offset, start)));
      const mark = el('mark', (i === search.index ? 'current' : '') + (start === end ? ' zero' : ''), search.text.slice(start, end));
      marks.push(mark);
      fragment.append(mark);
      offset = end;
    });
    fragment.append(document.createTextNode(search.text.slice(offset) + '\n'));
    overlay.replaceChildren(fragment);
    Object.assign(cache, { overlay, text: search.text, matches: search.matches, marks, index: search.index });
    syncEditorHighlights();
  }

  function highlightSearch() {
    if (state.editing || !search.matches.length) { clearSearchHighlights(); return; }
    const code = document.querySelector('#view pre.src code');
    if (!code) { clearSearchHighlights(); return; }
    const cache = viewHighlightCache;
    if (cache.code !== code || cache.matches !== search.matches) {
      clearSearchHighlights();
      const nodes = [];
      const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
      let node, offset = 0;
      while ((node = walker.nextNode())) {
        nodes.push({ node, start: offset, end: offset + node.length });
        offset += node.length;
      }
      if (!nodes.length) return;
      const rangeAt = ([start, end]) => {
        // 二分查找，避免每个匹配都遍历所有高亮节点。
        const locate = (position) => {
          let lo = 0, hi = nodes.length - 1;
          while (lo < hi) {
            const mid = (lo + hi) >> 1;
            if (nodes[mid].end < position) lo = mid + 1;
            else hi = mid;
          }
          return nodes[lo];
        };
        const a = locate(start), b = locate(end);
        const range = document.createRange();
        range.setStart(a.node, start - a.start);
        range.setEnd(b.node, end - b.start);
        return range;
      };
      cache.code = code;
      cache.matches = search.matches;
      cache.rangeAt = rangeAt;
      if (window.CSS?.highlights && window.Highlight) {
        // 一次绘制全部匹配；当前项使用独立高亮以便区分。
        cache.ranges = search.matches.map(rangeAt);
        CSS.highlights.set('lv-search', new Highlight(...cache.ranges));
      }
    }
    const current = cache.rangeAt(search.matches[search.index]);
    if (window.CSS?.highlights && window.Highlight) {
      CSS.highlights.set('lv-search-current', new Highlight(current));
    } else {
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(current);
    }
    const rect = current.getBoundingClientRect();
    const top = $('bar').getBoundingClientRect().bottom + 24;
    if (rect.top < top || rect.bottom > innerHeight - 24) window.scrollBy(0, rect.top - top - (innerHeight - top) / 3);
    const pre = code.parentElement;
    if (rect.left < pre.getBoundingClientRect().left || rect.right > innerWidth) pre.scrollLeft += rect.left - pre.getBoundingClientRect().left - 32;
  }

  // 用与文本框相同的字体、宽度和换行规则测量字符位置；软换行下只有真实布局才准确。
  function scrollTextareaToOffset(textarea, offset) {
    const style = getComputedStyle(textarea);
    const mirror = el('div');
    Object.assign(mirror.style, {
      position: 'fixed', visibility: 'hidden', pointerEvents: 'none', top: '0', left: '0',
      width: textarea.clientWidth + 'px', font: style.font, lineHeight: style.lineHeight,
      padding: style.padding, tabSize: style.tabSize, boxSizing: 'border-box',
      whiteSpace: 'pre-wrap', overflowWrap: style.overflowWrap, wordBreak: style.wordBreak,
    });
    mirror.textContent = textarea.value.slice(0, offset);
    const marker = el('span', '', '​');
    mirror.append(marker);
    document.body.append(mirror);
    const y = marker.offsetTop, x = marker.offsetLeft;
    mirror.remove();
    const lineHeight = parseFloat(style.lineHeight);
    if (y < textarea.scrollTop || y + lineHeight > textarea.scrollTop + textarea.clientHeight) textarea.scrollTop = Math.max(0, y - textarea.clientHeight / 3);
    if (x < textarea.scrollLeft || x > textarea.scrollLeft + textarea.clientWidth - 32) textarea.scrollLeft = Math.max(0, x - textarea.clientWidth / 3);
    syncEditorHighlights();
  }

  function revealSearchMatch(focus = false) {
    const match = search.matches[search.index];
    if (!match) return;
    const textarea = document.querySelector('.editor-textarea');
    if (textarea) {
      const active = document.activeElement;
      textarea.focus({ preventScroll: true });
      textarea.setSelectionRange(...match);
      // Chrome 的原生查找会滚动到选区；用相同字体的镜像测量软换行位置。
      scrollTextareaToOffset(textarea, match[0]);
      highlightEditorSearch();
      if (!focus && active?.isConnected) active.focus({ preventScroll: true });
    } else highlightSearch();
    updateSearchTools();
  }

  function runSearch(anchor = null, reveal = true) {
    stopSearch();
    clearSearchHighlights();
    search.matches = [];
    search.index = -1;
    search.truncated = false;
    search.text = document.querySelector('.editor-textarea')?.value ?? state.doc?.text ?? '';
    searchStatus();
    if (!search.open || !$('find-input').value) { updateSearchTools(); return; }
    searchRequest('find', ({ matches, truncated }) => {
      search.matches = matches;
      search.truncated = !!truncated;
      if (matches.length) {
        const found = anchor === null ? 0 : matches.findIndex(([start]) => start >= anchor);
        search.index = found < 0 ? 0 : found;
        if (reveal) revealSearchMatch();
        else highlightEditorSearch();
      }
      if (search.feedback) { searchStatus(search.feedback); search.feedback = ''; }
      else if (search.replacing) searchStatus(editable(state.doc) ? (search.regex ? '正则替换支持 $1、$<name> 捕获组，$& 表示完整匹配。' : '替换后可用 ⌘Z / Ctrl+Z 撤销。') : '当前文件只读，可查找，无法替换。');
    });
  }

  function scheduleSearch(anchor = null, reveal = true) {
    stopSearch();
    search.matches = [];
    search.index = -1;
    search.truncated = false;
    clearSearchHighlights();
    search.pending = true;
    updateSearchTools();
    search.timer = setTimeout(() => runSearch(anchor, reveal), 120);
  }

  function openSearch(replacing = false) {
    if (state.doc?.text === undefined || state.saving || !$('unsaved-dialog').hidden) return;
    const textarea = document.querySelector('.editor-textarea');
    const selected = textarea ? textarea.value.slice(textarea.selectionStart, textarea.selectionEnd) : window.getSelection()?.toString();
    if (!search.open && selected && !selected.includes('\n')) $('find-input').value = selected;
    const redraw = !state.editing;
    search.open = true;
    search.replacing = replacing;
    $('search-panel').hidden = false;
    $('replace-row').hidden = !search.replacing;
    $('btn-toggle-replace').setAttribute('aria-expanded', String(search.replacing));
    $('btn-toggle-replace').setAttribute('aria-label', search.replacing ? '收起替换' : '展开替换');
    if (editable(state.doc)) state.editing = true;
    if (redraw) render();
    else runSearch();
    $('find-input').focus();
    $('find-input').select();
  }

  function closeSearch(redraw = true) {
    stopSearch();
    clearSearchHighlights();
    search.open = false;
    search.replacing = false;
    search.matches = [];
    search.index = -1;
    $('search-panel').hidden = true;
    updateSearchTools();
    if (redraw && !state.editing) render();
    if (redraw) (document.querySelector('.editor-textarea') || $('btn-find')).focus({ preventScroll: true });
  }

  function navigateSearch(delta) {
    if (search.pending || !search.matches.length) return;
    search.index = (search.index + delta + search.matches.length) % search.matches.length;
    revealSearchMatch();
  }

  function replaceSearch(all = false) {
    if (search.pending || !search.matches.length || !editable(state.doc) || state.saving) return;
    const textarea = document.querySelector('.editor-textarea');
    if (!textarea || textarea.value !== search.text) { runSearch(); return; }
    const [start, end] = search.matches[search.index];
    const count = all ? search.matches.length : 1;
    const original = search.text;
    const doc = state.doc;
    searchRequest(all ? 'replaceAll' : 'replace', ({ text }) => {
      if (state.doc !== doc || textarea.value !== original || state.saving) { runSearch(); return; }
      if (text === original) { searchStatus('替换内容与原文相同，未修改文件。'); return; }
      search.applying = true;
      textarea.focus({ preventScroll: true });
      textarea.setSelectionRange(all ? 0 : start, all ? original.length : end);
      const inserted = all ? text : text.slice(start, text.length - (original.length - end));
      // insertText 与原生撤销栈集成；备用路径仍触发同一 input 流程。
      if (!document.execCommand('insertText', false, inserted)) {
        textarea.setRangeText(inserted, textarea.selectionStart, textarea.selectionEnd, 'end');
      }
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      search.applying = false;
      const caret = textarea.selectionEnd;
      search.feedback = search.truncated && all
        ? '已替换全部匹配（超过 10,000 处），可用 ⌘Z / Ctrl+Z 撤销。'
        : `已替换 ${count} 处，可用 ⌘Z / Ctrl+Z 撤销。`;
      runSearch(all ? 0 : caret + (start === end && !inserted.length ? 1 : 0));
      $('replace-input').focus({ preventScroll: true });
    });
  }

  $('btn-find').onclick = () => search.open ? closeSearch() : openSearch();
  $('btn-find-close').onclick = () => closeSearch();
  $('btn-find-prev').onclick = () => navigateSearch(-1);
  $('btn-find-next').onclick = () => navigateSearch(1);
  $('find-input').addEventListener('input', () => scheduleSearch());
  $('btn-toggle-replace').onclick = () => {
    if (!search.replacing) openSearch(true);
    else {
      search.replacing = false;
      $('replace-row').hidden = true;
      $('btn-toggle-replace').setAttribute('aria-expanded', 'false');
      $('btn-toggle-replace').setAttribute('aria-label', '展开替换');
      searchStatus();
    }
  };
  for (const [id, key] of [['btn-regex', 'regex'], ['btn-match-case', 'matchCase']]) {
    $(id).onclick = () => {
      search[key] = !search[key];
      $(id).setAttribute('aria-pressed', String(search[key]));
      runSearch();
      $('find-input').focus();
    };
  }
  $('search-panel').addEventListener('keydown', (event) => {
    if (event.isComposing) return;
    if (event.key === 'Enter' && event.target.tagName === 'INPUT') {
      event.preventDefault();
      if (event.target.id === 'replace-input') replaceSearch(event.metaKey || event.ctrlKey);
      else navigateSearch(event.shiftKey ? -1 : 1);
    }
  });
  $('btn-replace').onclick = () => replaceSearch();
  $('btn-replace-all').onclick = () => replaceSearch(true);

  // ---------- 交互 ----------

  $('btn-swap').onclick = () => {
    state.previewFirst = !state.previewFirst;
    store.set('previewFirst', state.previewFirst);
    document.querySelector('.editor-wrap')?.classList.toggle('preview-first', state.previewFirst);
    $('btn-swap').setAttribute('aria-pressed', String(state.previewFirst));
  };

  $('btn-toc').onclick = () => {
    state.toc = !state.toc;
    store.set('toc', state.toc);
    $('toc').hidden = !state.toc;
    $('btn-toc').classList.toggle('on', state.toc);
    $('btn-toc').setAttribute('aria-pressed', String(state.toc));
  };

  $('btn-copy-path').onclick = async () => {
    try {
      await navigator.clipboard.writeText(state.doc.path);
      buttonLabel('btn-copy-path', '已复制');
    } catch (_) {
      window.prompt('复制路径：', state.doc.path);
    }
    setTimeout(() => { buttonLabel('btn-copy-path', '复制路径'); }, 1200);
  };

  $('btn-edit').onclick = () => {
    if (state.editing && search.replacing) $('btn-toggle-replace').click();
    state.editing = !state.editing;
    render();
  };
  $('btn-save').onclick = () => saveDocument();
  $('btn-save-as').onclick = () => saveDocument(true);
  $('btn-revert').onclick = async () => {
    if (state.saving) return;
    const choice = await askChoice('放弃当前修改？', '恢复到上次保存时的内容。', ['放弃修改', '继续编辑', '取消']);
    if (choice === 0) { state.doc.text = state.doc.savedText; render(); }
  };
  document.addEventListener('keydown', (event) => {
    const command = event.metaKey || event.ctrlKey;
    const key = event.key.toLowerCase();
    if (command && ((key === 'f' && !event.shiftKey) || (key === 'h' && event.ctrlKey && !event.metaKey)) && state.doc?.text !== undefined) {
      event.preventDefault();
      openSearch(key === 'h' || event.altKey);
    }
    if (search.open && command && key === 'g' && $('unsaved-dialog').hidden) {
      event.preventDefault();
      navigateSearch(event.shiftKey ? -1 : 1);
    }
    if (event.key === 'Escape' && $('unsaved-dialog').hidden) {
      if ($('tools-more').open) {
        $('tools-more').open = false;
        $('tools-more').querySelector('summary').focus();
      } else if (search.open) { event.preventDefault(); closeSearch(); }
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's' && editable(state.doc)) {
      event.preventDefault();
      if ($('unsaved-dialog').hidden) saveDocument(event.shiftKey);
    }
  });
  document.addEventListener('click', (event) => {
    const menu = $('tools-more');
    if (!menu.contains(event.target) || event.target.closest('.menu-items button')) menu.open = false;
  });
  document.addEventListener('focusin', (event) => {
    if (!$('tools-more').contains(event.target)) $('tools-more').open = false;
  });
  window.addEventListener('beforeunload', (event) => {
    if (dirty() || state.saving) { event.preventDefault(); event.returnValue = ''; }
  });
  $('btn-open').onclick = () => $('file-input').click();
  $('file-input').onchange = (e) => { if (e.target.files[0]) openFile(e.target.files[0]); e.target.value = ''; };

  let dragDepth = 0;
  const hasFiles = (e) => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
  window.addEventListener('dragenter', (e) => { if (hasFiles(e)) { dragDepth++; $('drop-mask').hidden = false; } });
  window.addEventListener('dragleave', () => { if (--dragDepth <= 0) { dragDepth = 0; $('drop-mask').hidden = true; } });
  window.addEventListener('dragover', (e) => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    dragDepth = 0;
    $('drop-mask').hidden = true;
    const f = e.dataTransfer.files[0];
    if (f) openFile(f);
  });

  // ---------- 启动 ----------

  try {
    const doc = readEmbedded();
    if (doc) { state.doc = doc; render(); }
  } catch (err) {
    console.error(err);
    notice(['载入失败：' + (err && err.stack ? err.stack : String(err))]);
  }
})();
