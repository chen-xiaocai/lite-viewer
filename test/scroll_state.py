"""Check that scroll positions survive preview/edit switches and live preview refreshes."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def ratios(page):
    return page.evaluate('''() => {
      const ratio = (node) => node
        ? node.scrollTop / Math.max(1, node.scrollHeight - node.clientHeight)
        : null;
      return {
        window: ratio(document.scrollingElement),
        source: ratio(document.querySelector('.editor-textarea')),
        preview: ratio(document.querySelector('.editor-preview-content')),
        toc: document.querySelector('#toc')?.scrollTop ?? 0,
      };
    }''')


def close(actual, expected, tolerance=0.1):
    assert actual is not None, 'missing scroll container'
    assert abs(actual - expected) <= tolerance, (actual, expected)


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            text = folder / 'long.txt'
            text.write_text(''.join(f'line {i} some text here\n' for i in range(800)))
            markdown = folder / 'long.md'
            markdown.write_text(''.join(f'## 章节 {i}\n\n段落内容 {"x" * 40}\n\n' for i in range(200)))

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1400, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))

            # 预览 -> 编辑 -> 预览：纯文本单栏按比例往返。
            page.goto(make_page(folder, server, text))
            page.evaluate('window.scrollTo(0, (document.scrollingElement.scrollHeight - innerHeight) * 0.5)')
            page.wait_for_timeout(100)
            close(ratios(page)['window'], 0.5, 0.03)
            page.locator('#btn-edit').click()
            page.wait_for_selector('.editor-textarea')
            page.wait_for_timeout(200)
            close(ratios(page)['source'], 0.5, 0.1)
            page.locator('#btn-edit').click()
            page.wait_for_timeout(200)
            close(ratios(page)['window'], 0.5, 0.1)
            print('PASS: preview/edit scroll ratio round-trips for a single-pane file')

            # 编辑态两个窗格分别作为锚点。
            page.goto(make_page(folder, server, markdown))
            page.locator('#btn-edit').click()
            page.wait_for_selector('.editor-textarea')
            page.wait_for_timeout(200)
            page.evaluate("""() => {
              const ta = document.querySelector('.editor-textarea');
              ta.scrollTop = (ta.scrollHeight - ta.clientHeight) * 0.1;
            }""")
            page.wait_for_timeout(100)
            page.locator('#btn-edit').click()
            page.wait_for_timeout(200)
            close(ratios(page)['window'], 0.1, 0.1)

            page.locator('#btn-edit').click()
            page.wait_for_selector('.editor-textarea')
            page.wait_for_timeout(200)
            page.evaluate("""() => {
              const p = document.querySelector('.editor-preview-content');
              p.scrollTop = (p.scrollHeight - p.clientHeight) * 0.9;
            }""")
            page.wait_for_timeout(100)
            page.locator('#btn-edit').click()
            page.wait_for_timeout(200)
            close(ratios(page)['window'], 0.9, 0.1)
            print('PASS: leaving edit mode follows the last scrolled pane (source or preview)')

            # 实时预览刷新保持预览窗格与目录的滚动位置。
            page.locator('#btn-edit').click()
            page.wait_for_selector('.editor-textarea')
            page.wait_for_timeout(200)
            page.evaluate("""() => {
              const p = document.querySelector('.editor-preview-content');
              p.scrollTop = (p.scrollHeight - p.clientHeight) * 0.6;
              document.querySelector('#toc').scrollTop = 120;
            }""")
            page.wait_for_timeout(150)
            before = ratios(page)
            assert before['preview'] > 0.3, before
            assert before['toc'] > 0, before
            page.locator('textarea').fill(markdown.read_text() + '\n新段落\n')
            page.wait_for_timeout(900)
            after = ratios(page)
            close(after['preview'], before['preview'], 0.08)
            assert abs(after['toc'] - before['toc']) <= 2, (before, after)
            print('PASS: live preview refresh keeps preview pane and TOC scroll positions')

            # 从滚动后的预览按 ⌘F 进入编辑，不报错。
            page.goto(make_page(folder, server, markdown))
            page.evaluate('window.scrollTo(0, (document.scrollingElement.scrollHeight - innerHeight) * 0.5)')
            page.wait_for_timeout(100)
            page.keyboard.press('Meta+f')
            expect(page.locator('.editor-textarea')).to_be_visible()
            expect(page.locator('#search-panel')).to_be_visible()
            print('PASS: opening search from a scrolled preview enters edit mode')

            # 打开新文件时滚动位置重置。
            page.keyboard.press('Escape')
            page.evaluate('window.scrollTo(0, 0)')
            page.locator('#file-input').set_input_files(str(text))
            page.wait_for_timeout(300)
            assert page.evaluate('window.scrollY') == 0
            print('PASS: opening a new file resets the viewport')

            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
