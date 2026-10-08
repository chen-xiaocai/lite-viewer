(() => {
  'use strict';

  const HIGHLIGHT_LIMIT = 512 * 1024;
  const DROP_LIMIT = 64 * 1024 * 1024;
  const PAGE = 500;
  const TABLE_PAGE = 1000;

  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };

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
    s = s.replace(/\s+/g, '');
    if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s);
    const bin = atob(s);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  function decodeText(bytes, truncated) {
    const b = bytes;
    if (b[0] === 0xef && b[1] === 0xbb && b[2] === 0xbf) {
      return { text: new TextDecoder('utf-8').decode(b.subarray(3), { stream: truncated }), encoding: 'UTF-8 (BOM)' };
    }
    if (b[0] === 0xff && b[1] === 0xfe) return { text: new TextDecoder('utf-16le').decode(b.subarray(2)), encoding: 'UTF-16 LE' };
    if (b[0] === 0xfe && b[1] === 0xff) return { text: new TextDecoder('utf-16be').decode(b.subarray(2)), encoding: 'UTF-16 BE' };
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

  // ---------- 文档 ----------

  function makeDoc({ name, path, size, mtime, bytes, truncated, limit }) {
    const doc = { name, path, size, mtime, truncated, limit, kind: kindOf(name), lang: langOf(name) };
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
      }
    }
    return doc;
  }

  function readEmbedded() {
    const node = $('lv-doc');
    if (!node) return null;
    const path = new TextDecoder().decode(b64bytes(node.dataset.path));
    const body = node.textContent;
    return makeDoc({
      name: basename(path),
      path,
      size: Number(node.dataset.size),
      mtime: Number(node.dataset.mtime) * 1000,
      bytes: body.trim() ? b64bytes(body) : null,
      truncated: node.dataset.truncated === '1',
      limit: Number(node.dataset.limit),
    });
  }

  async function openFile(file) {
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
    state.mode = null;
    render();
    window.scrollTo(0, 0);
  }

  // ---------- 状态与偏好 ----------

  const store = {
    get(k, d) { try { const v = localStorage.getItem('lv.' + k); return v === null ? d : JSON.parse(v); } catch (_) { return d; } },
    set(k, v) { try { localStorage.setItem('lv.' + k, JSON.stringify(v)); } catch (_) { /* 无痕窗口等场景下不可用 */ } },
  };

  const state = { doc: null, mode: null, wrap: store.get('wrap', false), toc: store.get('toc', true) };

  const MODES = {
    markdown: [['preview', '预览'], ['source', '源码']],
    json: [['tree', '树'], ['pretty', '格式化'], ['source', '源码']],
    jsonl: [['tree', '树'], ['source', '源码']],
    csv: [['table', '表格'], ['source', '源码']],
    tsv: [['table', '表格'], ['source', '源码']],
    svg: [['image', '图片'], ['source', '源码']],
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

  function lineCount(text) {
    if (!text) return 0;
    let n = 1;
    for (let i = text.indexOf('\n'); i !== -1; i = text.indexOf('\n', i + 1)) n++;
    return text.endsWith('\n') ? n - 1 : n;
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

  // ---------- 渲染入口 ----------

  function render() {
    const d = state.doc;
    document.title = d.name;
    $('name').textContent = d.name;
    $('name').title = d.path || d.name;
    $('btn-copy-path').hidden = !d.path;

    const modes = MODES[d.kind] || [];
    if (!state.mode || !modes.some(([m]) => m === state.mode)) {
      const saved = store.get('mode.' + d.kind, null);
      state.mode = modes.some(([m]) => m === saved) ? saved : (modes[0] ? modes[0][0] : null);
    }
    const nav = $('modes');
    nav.replaceChildren(...modes.map(([m, label]) => {
      const b = el('button', m === state.mode ? 'on' : '', label);
      b.type = 'button';
      b.onclick = () => { state.mode = m; store.set('mode.' + d.kind, m); render(); };
      return b;
    }));
    nav.hidden = modes.length < 2;

    const msgs = [];
    if (d.truncated) msgs.push(`文件较大（${fmtSize(d.size)}），只载入了前 ${fmtSize(d.limit)}，下面的内容不完整。`);

    const view = $('view');
    const toc = $('toc');
    toc.hidden = true;
    toc.replaceChildren();
    $('btn-toc').hidden = true;
    $('btn-wrap').hidden = true;
    setMeta();

    let content;
    try {
      content = RENDER[d.kind](d, msgs);
    } catch (err) {
      console.error(err);
      msgs.push('渲染失败，已改为显示源码：' + (err && err.stack ? err.stack : String(err)));
      content = d.text !== undefined ? sourceView(d.text, null) : el('div', 'empty', String(err));
    }
    view.replaceChildren(content);
    notice(msgs);
  }

  const RENDER = {
    markdown(d, msgs) {
      if (state.mode === 'source') return sourceView(d.text, 'markdown');
      return markdownView(d, msgs);
    },
    json(d, msgs) {
      if (state.mode === 'source') return sourceView(d.text, 'json');
      let value;
      try {
        value = parseJson(d.text);
      } catch (err) {
        msgs.push('JSON 解析失败：' + err.message);
        return sourceView(d.text, 'json');
      }
      if (state.mode === 'pretty') return sourceView(JSON.stringify(value, null, 2), 'json');
      const root = el('div', 'json');
      root.append(jsonNode(undefined, value, 0));
      return root;
    },
    jsonl(d, msgs) {
      if (state.mode === 'source') return sourceView(d.text, 'json');
      return jsonlView(d, msgs);
    },
    csv(d) { return state.mode === 'source' ? sourceView(d.text, null) : tableView(d.text, null); },
    tsv(d) { return state.mode === 'source' ? sourceView(d.text, null) : tableView(d.text, '\t'); },
    svg(d) { return state.mode === 'source' ? sourceView(d.text, 'xml') : imageView(d); },
    image(d) { return imageView(d); },
    text(d) { return sourceView(d.text, d.lang); },
    binary(d) { return el('div', 'empty', `这是二进制文件（${fmtSize(d.size)}），无法按文本预览。`); },
  };

  // ---------- 源码 ----------

  function sourceView(text, lang) {
    $('btn-wrap').hidden = false;
    $('btn-wrap').classList.toggle('on', state.wrap);
    const box = el('div', 'code-wrap' + (state.wrap ? ' wrap' : ''));
    const n = lineCount(text);
    const nums = new Array(n);
    for (let i = 0; i < n; i++) nums[i] = i + 1;
    const gutter = el('pre', 'gutter', nums.join('\n'));
    const pre = el('pre', 'src');
    const code = el('code', 'hljs');
    if (lang && text.length <= HIGHLIGHT_LIMIT && hljs.getLanguage(lang)) {
      code.innerHTML = hljs.highlight(text, { language: lang, ignoreIllegals: true }).value;
    } else {
      code.textContent = text;
    }
    pre.append(code);
    box.append(gutter, pre);
    return box;
  }

  // ---------- Markdown ----------

  const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function highlightBlock(text, lang) {
    const body = lang ? hljs.highlight(text, { language: lang, ignoreIllegals: true }).value : escapeHtml(text);
    return `<pre><code class="hljs${lang ? ' language-' + escapeHtml(lang) : ''}">${body}</code></pre>\n`;
  }

  const markdown = new marked.Marked({
    gfm: true,
    renderer: {
      code({ text, lang }) { return highlightBlock(text, fenceLang(lang)); },
    },
  });

  const URI_OK = /^(?:(?:(?:f|ht)tps?|file|liteviewer|mailto|tel|callto|sms|cid|xmpp|matrix):|[^a-z]|[a-z+.\-]+(?:[^a-z+.\-:]|$))/i;

  function markdownView(d, msgs) {
    let src = d.text;
    let front = '';
    const fm = /^---\r?\n([\s\S]*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/.exec(src);
    if (fm) {
      front = highlightBlock(fm[1], 'yaml').replace('<pre>', '<pre class="front-matter">');
      src = src.slice(fm[0].length);
    }
    const html = DOMPurify.sanitize(front + markdown.parse(src), { ALLOWED_URI_REGEXP: URI_OK, ADD_ATTR: ['target'] });
    const root = el('article', 'md');
    root.innerHTML = html;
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
    const toc = $('toc');
    toc.replaceChildren(...items.map((h) => {
      const a = el('a', 'l' + (Number(h.tagName[1]) - top + 1), h.textContent);
      a.href = '#' + encodeURIComponent(h.id);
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

  // 一次只渲染 PAGE 个子节点，其余用“显示更多”按需追加
  function pagedAppend(container, total, makeItem, unit) {
    let shown = 0;
    const more = el('button', 'more');
    more.type = 'button';
    const step = () => {
      const end = Math.min(total, shown + PAGE);
      const frag = document.createDocumentFragment();
      for (; shown < end; shown++) frag.append(makeItem(shown));
      more.before(frag);
      if (shown >= total) more.remove();
      else more.textContent = `显示更多（已显示 ${shown.toLocaleString()} / ${total.toLocaleString()} ${unit}）`;
    };
    more.onclick = step;
    container.append(more);
    step();
  }

  function jsonNode(key, value, depth, label) {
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
    const fill = () => {
      if (d.dataset.filled) return;
      d.dataset.filled = '1';
      pagedAppend(d, len, (i) => (arr ? jsonNode(i, value[i], depth + 1) : jsonNode(keys[i], value[keys[i]], depth + 1)), arr ? '项' : '个键');
    };
    d.addEventListener('toggle', () => { if (d.open) fill(); });
    if (depth < 2) { d.open = true; fill(); }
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

  // ---------- 交互 ----------

  $('btn-wrap').onclick = () => {
    state.wrap = !state.wrap;
    store.set('wrap', state.wrap);
    const box = document.querySelector('.code-wrap');
    if (box) box.classList.toggle('wrap', state.wrap);
    $('btn-wrap').classList.toggle('on', state.wrap);
  };

  $('btn-toc').onclick = () => {
    state.toc = !state.toc;
    store.set('toc', state.toc);
    $('toc').hidden = !state.toc;
    $('btn-toc').classList.toggle('on', state.toc);
  };

  $('btn-copy-path').onclick = async () => {
    const b = $('btn-copy-path');
    try {
      await navigator.clipboard.writeText(state.doc.path);
      b.textContent = '已复制';
    } catch (_) {
      window.prompt('复制路径：', state.doc.path);
    }
    setTimeout(() => { b.textContent = '复制路径'; }, 1200);
  };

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
