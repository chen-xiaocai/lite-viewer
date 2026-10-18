"""Check real wheel scrolling in the directory, source and preview panes."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def positions(page):
    return page.evaluate('''() => ({
      source: document.querySelector('textarea').scrollTop,
      preview: document.querySelector('.editor-preview-content').scrollTop,
      toc: document.querySelector('#toc').scrollTop,
      window: window.scrollY,
    })''')


def wheel_pane(page, key, selector):
    page.evaluate('''() => {
      for (const selector of ['textarea', '.editor-preview-content', '#toc']) {
        document.querySelector(selector).scrollTop = 0;
      }
    }''')
    pane = page.locator(selector)
    assert pane.evaluate('(node) => node.scrollHeight > node.clientHeight'), selector
    pane.hover()
    page.mouse.wheel(0, 350)
    page.wait_for_function('(selector) => document.querySelector(selector).scrollTop > 0', arg=selector)
    result = positions(page)
    assert result[key] > 0, result
    assert all(value == 0 for name, value in result.items() if name != key), result
    # Wheels at both boundaries must stay within the selected pane.
    for end, delta in [(True, 600), (False, -600)]:
        pane.evaluate('(node, end) => { node.scrollTop = end ? node.scrollHeight : 0; }', end)
        page.wait_for_timeout(100)  # 让上一次滚轮的惯性/平滑滚动先结束
        before = positions(page)
        page.mouse.wheel(0, delta)
        page.wait_for_timeout(200)
        after = positions(page)
        assert all(after[name] == value for name, value in before.items() if name != key), (selector, before, after)
        # Chrome 的滚轮惯性/边界回弹可能在所选窗格留下几个像素的位移。
        assert abs(after[key] - before[key]) <= 8, (selector, before, after)


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            source = folder / 'long.md'
            source.write_text(''.join(f'## 章节 {i}\n\n中文段落 **内容 {i}**\n\n' for i in range(150)))
            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1600, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, source))
            page.locator('#btn-edit').click()
            expect(page.locator('#toc')).to_be_visible()
            expect(page.locator('#toc a')).to_have_count(150)
            for flipped in [False, True]:
                if flipped:
                    page.locator('#btn-swap').click()
                for key, selector in [('source', 'textarea'), ('preview', '.editor-preview-content'), ('toc', '#toc')]:
                    wheel_pane(page, key, selector)
                # Directory links move both preview and source to the same heading.
                page.locator('textarea').evaluate('(node) => { node.scrollTop = 123; }')
                page.locator('#toc a').nth(80).click()
                after = positions(page)
                assert after['source'] != 123 and after['source'] > 0, after
                assert after['preview'] > 0, after
                assert after['window'] == 0, after
            print('PASS: directory, source and rendered Markdown scroll independently in both left/right layouts; boundary wheels stay contained; directory links scroll both panes')

            page.set_viewport_size({'width': 800, 'height': 900})
            expect(page.locator('#toc')).to_be_hidden()
            for flipped in [False, True]:
                if flipped:
                    page.locator('#btn-swap').click()
                for key, selector in [('source', 'textarea'), ('preview', '.editor-preview-content')]:
                    wheel_pane(page, key, selector)
            assert page.locator('.editor-wrap').bounding_box()['height'] < 900
            print('PASS: narrow layouts have independent scrolling in both top/bottom orders')

            # Toolbar and notices can change height without pushing panes off screen.
            page.locator('textarea').fill(source.read_text() + '\n追加段落\n')
            page.get_by_label('更多操作', exact=True).click()
            expect(page.locator('#btn-revert')).to_be_visible()
            page.keyboard.press('Escape')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            for key, selector in [('source', 'textarea'), ('preview', '.editor-preview-content')]:
                wheel_pane(page, key, selector)
            page.set_viewport_size({'width': 1600, 'height': 1000})
            page.locator('textarea').fill('# 单个标题\n正文')
            expect(page.locator('#toc')).to_be_hidden()
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            page.locator('textarea').fill(''.join(f'正文 {i}\n\n' for i in range(300)))
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            page.locator('#btn-edit').click()
            expect(page.locator('body')).not_to_have_class('editing')
            page.mouse.move(1200, 500)
            page.mouse.wheel(0, 600)
            page.wait_for_function('window.scrollY > 0')
            print('PASS: header/notice resize, live directory updates and normal page scrolling after leaving edit mode')
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
