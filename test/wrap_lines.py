"""Check automatic wrapping in preview and editor, including gutter continuation marks."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def gutter_lines(page, selector):
    return page.locator(selector).text_content().split('\n')


def check_continuations(lines, expected):
    start = lines.index(str(expected))
    end = start + 1
    while end < len(lines) and lines[end] == '...':
        end += 1
    assert end > start + 1, (expected, lines[start:start + 6])
    assert lines[end] == str(expected + 1), (expected, lines[start:end + 2])


def metrics(page):
    return page.evaluate('''() => {
      const pre = document.querySelector('pre.src');
      const gutter = document.querySelector('.gutter');
      const textarea = document.querySelector('textarea');
      const editorGutter = document.querySelector('.editor-gutter');
      return {
        preWidth: pre ? [pre.clientWidth, pre.scrollWidth] : null,
        preHeights: pre ? [pre.scrollHeight, gutter.scrollHeight] : null,
        textWidth: textarea ? [textarea.clientWidth, textarea.scrollWidth] : null,
        textHeights: textarea ? [textarea.scrollHeight, editorGutter.scrollHeight] : null,
      };
    }''')


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            source = folder / 'long-line.txt'
            rows = [f'第 {i} 行' for i in range(1, 20)]
            rows[9] = '第 10 行 ' + 'X' * 900
            rows[14] = '第 15 行 ' + '中文内容' * 160
            source.write_text('\n'.join(rows) + '\n')

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 900, 'height': 760})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, source))

            # 预览模式：长行换行，不出现横向滚动；行号仍是逻辑行号，续行标 ...
            expect(page.locator('.gutter')).to_be_visible()
            page.wait_for_function('''() => {
              const gutter = document.querySelector('.gutter');
              return gutter && gutter.textContent.includes('...');
            }''')
            values = metrics(page)
            assert values['preWidth'][1] <= values['preWidth'][0] + 1, values
            lines = gutter_lines(page, '.gutter')
            for expected in (10, 15):
                check_continuations(lines, expected)
            assert abs(values['preHeights'][0] - values['preHeights'][1]) <= 2, values
            print('PASS: preview wraps long lines and the gutter keeps logical numbers with ... continuation rows')

            # 编辑模式：软换行，续行标记与文本框实际折行一致。
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-textarea')).to_be_visible()
            page.wait_for_function('''() => {
              const gutter = document.querySelector('.editor-gutter');
              return gutter && gutter.textContent.includes('...');
            }''')
            values = metrics(page)
            assert values['textWidth'][1] <= values['textWidth'][0] + 1, values
            lines = gutter_lines(page, '.editor-gutter')
            for expected in (10, 15):
                check_continuations(lines, expected)
            assert abs(values['textHeights'][0] - values['textHeights'][1]) <= 2, values

            # 输入后行号与续行标记同步更新，且删除换行后立即回到一行一个行号。
            textarea = page.locator('.editor-textarea')
            textarea.fill('短行\n' + 'Y' * 700 + '\n末行\n')
            page.wait_for_function('''() => document.querySelector('.editor-gutter').textContent.split('\\n')[2] === '...' ''')
            lines = gutter_lines(page, '.editor-gutter')
            assert lines[:2] == ['1', '2'], lines[:6]
            check_continuations(lines, 2)
            textarea.press('Meta+a')
            textarea.fill('一行\n')
            page.wait_for_function('''() => document.querySelector('.editor-gutter').textContent.split('\\n').length === 2''')
            assert gutter_lines(page, '.editor-gutter') == ['1', '2']
            print('PASS: editor wrap markers track typing; textarea and gutter heights stay aligned')

            # 宽 fallback 字形（U+2E3B）不能被 ASCII 预筛跳过，续行标记必须出现。
            fallback = folder / 'fallback.txt'
            fallback.write_text('⸻' * 40)
            page.set_viewport_size({'width': 1100, 'height': 800})
            page.goto(make_page(folder, server, fallback))
            page.wait_for_function('''() => {
              const gutter = document.querySelector('.gutter');
              return gutter && gutter.textContent.includes('...');
            }''')
            print('PASS: wide fallback glyph lines still get continuation markers')

            # Markdown 代码块同样换行而不是横向滚动。
            md = folder / 'wrap.md'
            md.write_text('# 标题\n\n```\n' + 'Z' * 800 + '\n```\n')
            page.goto(make_page(folder, server, md))
            pre = page.locator('.md pre').first
            expect(pre).to_be_visible()
            assert pre.evaluate('(node) => node.scrollWidth <= node.clientWidth + 1')
            print('PASS: Markdown fenced code blocks wrap')

            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
