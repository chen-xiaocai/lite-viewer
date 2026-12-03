"""Copying across blocks in the Markdown preview keeps the source blank lines."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def copy_preview(page, selector):
    page.evaluate('''(selector) => {
      const root = document.querySelector(selector);
      const range = document.createRange();
      range.selectNodeContents(root);
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }''', selector)
    page.keyboard.press('Meta+c')
    return page.evaluate('() => navigator.clipboard.readText()')


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            source = folder / 'notes.md'
            text = '# 标题\n\naaa\n\n\nbbb\nccc\n\n\nddd\n\nmanual  \nbreak\n'
            source.write_text(text, encoding='utf-8')
            expected = '标题\n\naaa\n\n\nbbb ccc\n\n\nddd\n\nmanual\nbreak'

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            context = browser.new_context(viewport={'width': 1400, 'height': 900}, permissions=['clipboard-read', 'clipboard-write'])
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, source))

            # 查看模式的渲染预览。
            assert copy_preview(page, '.md') == expected

            # 编辑模式的实时预览使用同一套复制逻辑。
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-preview-content .md')).to_be_visible()
            assert copy_preview(page, '.editor-preview-content .md') == expected
            print('PASS: preview copy keeps source blank lines and hard breaks')

            # 单个块不干预浏览器原生复制。
            page.evaluate('''() => {
              const root = document.querySelector('.editor-preview-content .md');
              const target = [...root.querySelectorAll('p')].find((p) => p.textContent.includes('bbb'));
              const range = document.createRange();
              range.selectNodeContents(target);
              const selection = getSelection();
              selection.removeAllRanges();
              selection.addRange(range);
            }''')
            page.keyboard.press('Meta+c')
            assert page.evaluate('() => navigator.clipboard.readText()') == 'bbb ccc'
            print('PASS: single-block copy is unchanged')

            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
