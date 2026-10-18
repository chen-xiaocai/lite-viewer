"""Check document-only font zoom and Markdown TOC -> source jumping in edit mode."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def font_sizes(page):
    return page.evaluate('''() => {
      const size = (selector) => parseFloat(getComputedStyle(document.querySelector(selector)).fontSize);
      return {
        content: size('.md'),
        bar: size('#bar'),
        toc: size('#toc'),
        textarea: document.querySelector('.editor-textarea') ? size('.editor-textarea') : null,
      };
    }''')


def close(a, b):
    return abs(a - b) < 0.05


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            source = folder / '字号与目录.md'
            rows = []
            for i in range(150):
                body = f'中文段落 **内容 {i}**'
                if i == 0:
                    body += ' ' + 'X' * 900
                rows.append(f'## 章节 {i}\n\n{body}')
            source.write_text('\n'.join(rows) + '\n')

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, source))

            # 字号按钮只缩放文档正文，顶栏和目录保持 UI 尺寸。
            expect(page.locator('.md')).to_be_visible()
            base = font_sizes(page)
            expect(page.locator('#btn-font-inc')).to_be_visible()
            page.locator('#btn-font-inc').click()
            zoomed = font_sizes(page)
            assert close(zoomed['content'], base['content'] * 1.1), (base, zoomed)
            assert close(zoomed['bar'], base['bar']) and close(zoomed['toc'], base['toc']), (base, zoomed)
            page.locator('#btn-font-dec').click()
            page.locator('#btn-font-dec').click()
            shrunk = font_sizes(page)
            assert close(shrunk['content'], base['content'] * 0.9), (base, shrunk)
            assert close(shrunk['bar'], base['bar']) and close(shrunk['toc'], base['toc']), (base, shrunk)
            page.locator('#btn-font-inc').click()  # 回到 100%，方便下面比较缩放比例
            print('PASS: font buttons scale document text only, leaving toolbar and TOC sizes fixed')

            # 编辑模式缩放不重建编辑器，并重新测量折行续行标记。
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-textarea')).to_be_visible()
            page.locator('.editor-textarea').evaluate('(node) => { window.testEditor = node; }')
            page.wait_for_function('''() => document.querySelector('.editor-gutter').textContent.includes('...')''')
            editor_base = font_sizes(page)
            page.locator('#btn-font-inc').click()
            page.locator('#btn-font-inc').click()
            assert page.locator('.editor-textarea').evaluate('(node) => node === window.testEditor')
            editor_zoom = font_sizes(page)
            assert close(editor_zoom['textarea'], editor_base['textarea'] * 1.2), (editor_base, editor_zoom)
            page.wait_for_function('''() => {
              const textarea = document.querySelector('.editor-textarea');
              const gutter = document.querySelector('.editor-gutter');
              return gutter.textContent.includes('...') && Math.abs(textarea.scrollHeight - gutter.scrollHeight) <= 2;
            }''')
            print('PASS: editing font zoom keeps the same textarea and re-measures wrapped gutter rows')

            # 编辑模式点击目录：预览与源码一起跳到对应标题。
            preview_box = page.locator('.editor-preview-content')
            page.locator('.editor-textarea').evaluate('(node) => { node.scrollTop = 0; node.setSelectionRange(0, 0); }')
            expect(page.locator('#toc a')).to_have_count(150)
            page.locator('#toc a').nth(80).click()
            page.wait_for_function('''() => document.querySelector('.editor-textarea').scrollTop > 0 &&
              document.querySelector('.editor-preview-content').scrollTop > 0''')
            positions = page.evaluate('''() => ({
              source: document.querySelector('.editor-textarea').scrollTop,
              preview: document.querySelector('.editor-preview-content').scrollTop,
              window: window.scrollY,
              caret: document.querySelector('.editor-textarea').selectionStart,
            })''')
            assert positions['source'] > 2000, positions
            assert positions['preview'] > 0, positions
            assert positions['window'] == 0, positions
            assert positions['caret'] == 0, positions
            assert preview_box.evaluate('(node) => node.scrollTop > 0')
            print('PASS: directory clicks scroll both preview and source without moving the caret or the page')

            # 缩放设置跨重新载入保留。
            page.reload()
            expect(page.locator('.md')).to_be_visible()
            persisted = font_sizes(page)
            assert close(persisted['content'], base['content'] * 1.2), (base, persisted)
            print('PASS: document font scale persists across reloads')

            # front matter 和引用 / 列表中的标题也要映射到正确源码位置。
            nested = folder / '嵌套标题.md'
            nested.write_text('---\ntitle: t\n---\n\n# 一\n\n正文\n\n> ## 引用标题\n\n- ### 列表标题\n')
            page.goto(make_page(folder, server, nested))
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-preview-content h2')).to_have_text('引用标题')
            mapped = page.evaluate('''() => {
              const text = document.querySelector('.editor-textarea').value;
              return [...document.querySelectorAll('.editor-preview-content h1, .editor-preview-content h2, .editor-preview-content h3')]
                .map((node) => {
                  const offset = Number(node.dataset.source);
                  return text.slice(offset, offset + 3);
                });
            }''')
            assert mapped == ['# 一', '## ', '###'], mapped
            print('PASS: front matter and nested headings map to their exact source offsets')

            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
