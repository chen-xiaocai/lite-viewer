"""Exercise the toolbar and source search/replace in the real browser."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright

from browser_smoke import bridge, make_page


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            source = folder / '查找与替换.md'
            original = '# 查找与替换\n\nApple apple APPLE\na.b aXb\n编号: 12\n编号: 34\n中文 😀\n'
            source.write_text(original)
            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1280, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, source))
            expect(page.locator('#btn-save-as')).to_be_hidden()
            page.get_by_label('更多操作', exact=True).click()
            expect(page.locator('#btn-save-as')).to_be_visible()
            page.keyboard.press('Escape')
            expect(page.locator('#btn-save-as')).to_be_hidden()
            page.keyboard.press('Meta+f')
            find = page.locator('#find-input')
            find.fill('apple')
            expect(page.locator('#search-count')).to_have_text('1 / 3')
            expect(page.locator('.editor-highlights mark')).to_have_count(3)
            page.keyboard.press('Enter')
            expect(page.locator('#search-count')).to_have_text('2 / 3')
            page.keyboard.press('Shift+Enter')
            expect(page.locator('#search-count')).to_have_text('1 / 3')
            page.locator('#btn-find-prev').click()
            expect(page.locator('#search-count')).to_have_text('3 / 3')
            page.locator('#btn-match-case').click()
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.keyboard.press('Escape')
            expect(page.locator('#search-panel')).to_be_hidden()
            expect(page.locator('textarea')).to_have_value(original)
            page.keyboard.press('Meta+f')
            find.fill('a.b')
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.locator('#btn-regex').click()
            expect(page.locator('#search-count')).to_have_text('1 / 2')
            find.fill('[')
            expect(page.locator('#search-status')).to_contain_text('正则表达式错误')
            expect(page.locator('#btn-replace-all')).to_be_disabled()
            find.fill('编号: (\\d+)')
            expect(page.locator('#search-count')).to_have_text('1 / 2')
            page.locator('#btn-toggle-replace').click()
            editor = page.locator('textarea')
            expect(editor).to_be_visible()
            expect(find).to_have_value('编号: (\\d+)')
            expect(page.locator('#search-count')).to_have_text('1 / 2')
            expect(page.locator('.editor-highlights mark')).to_have_count(2)
            page.locator('#replace-input').fill('ID=$1')
            page.locator('#btn-replace').click()
            after_one = original.replace('编号: 12', 'ID=12')
            expect(editor).to_have_value(after_one)
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.locator('#btn-replace-all').click()
            expect(editor).to_have_value(after_one.replace('编号: 34', 'ID=34'))
            expect(page.locator('#search-count')).to_have_text('无匹配')
            editor.focus()
            page.keyboard.press('Meta+z')
            expect(editor).to_have_value(after_one)
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            assert source.read_text() == after_one
            print('PASS: toolbar menu, source highlighting, literal/case/regex search, navigation, invalid regex, capture replacement, undo and disk save')

            # Opening, closing and expanding search must preserve editor identity and undo.
            editor.evaluate('(node) => { window.testEditor = node; }')
            page.keyboard.press('Escape')
            page.keyboard.press('Meta+f')
            assert editor.evaluate('(node) => node === window.testEditor')
            page.locator('#btn-regex').click()
            find.fill('a.b')
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.locator('#btn-toggle-replace').click()
            page.locator('#replace-input').fill('$1 $& $$')
            page.locator('#btn-replace-all').click()
            expect(editor).to_have_value(after_one.replace('a.b', '$1 $& $$'))
            editor.focus()
            page.keyboard.press('Meta+z')
            expect(editor).to_have_value(after_one)

            # Unicode zero-width matches must advance; lookbehind and named groups retain context.
            page.locator('#btn-regex').click()
            find.fill('(?=😀)|$')
            expect(page.locator('#search-count')).to_have_text('1 / 9')
            find.fill('(?<=编号: )(?<n>\\d+)')
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.locator('#replace-input').fill('[$<n>]')
            page.locator('#btn-replace').click()
            expect(editor).to_have_value(after_one.replace('编号: 34', '编号: [34]'))
            editor.focus()
            page.keyboard.press('Meta+z')
            expect(editor).to_have_value(after_one)
            find.fill('^编号:')
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.locator('#replace-input').fill('序号:')
            page.screenshot(path=str(ROOT / 'dist/search-replace.png'), full_page=True)
            page.emulate_media(color_scheme='dark')
            page.screenshot(path=str(ROOT / 'dist/search-replace-dark.png'), full_page=True)
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=str(ROOT / 'dist/search-replace-narrow.png'), full_page=True)
            print('PASS: literal dollar replacement, editor preservation, named captures/lookbehind, Unicode zero-width matches and responsive light/dark UI')

            # Read-only documents can search but never replace.
            page.goto(make_page(folder, server, source, {'truncated': 1}))
            page.keyboard.press('Control+h')
            find.fill('apple')
            expect(page.locator('#search-count')).to_have_text('1 / 3')
            # 只读视图同样高亮全部匹配，而不是只画当前项。
            assert page.evaluate("() => CSS.highlights.get('lv-search').size") == 3
            expect(page.locator('#btn-replace-all')).to_be_disabled()
            expect(page.locator('#search-status')).to_contain_text('只读')
            page.keyboard.press('Escape')
            page.locator('#file-input').set_input_files(str(source))
            expect(page.locator('#search-panel')).to_be_hidden()
            page.keyboard.press('Control+h')
            editor = page.locator('textarea')
            expect(editor).to_have_value(after_one)

            # Searching must leave the caret alone while the user edits the document.
            find.fill('apple')
            expect(page.locator('#search-count')).to_have_text('1 / 3')
            editor.focus()
            editor.evaluate('(node) => node.setSelectionRange(0, 0)')
            page.keyboard.type('Z')
            expect(page.locator('#search-count')).to_have_text('1 / 3')
            assert editor.evaluate('(node) => [node.selectionStart, node.selectionEnd]') == [1, 1]
            expect(page.locator('.editor-highlights mark')).to_have_count(3)
            page.keyboard.press('Meta+z')
            expect(editor).to_have_value(after_one)

            # Empty replacements delete content and remain undoable.
            find.fill('apple')
            expect(page.locator('#search-count')).to_have_text('1 / 3')
            page.locator('#replace-input').fill('')
            page.locator('#btn-replace-all').click()
            expect(editor).to_have_value(after_one.replace('Apple', '').replace('apple', '').replace('APPLE', ''))
            editor.focus()
            page.keyboard.press('Meta+z')
            expect(editor).to_have_value(after_one)

            # A catastrophic expression must time out while the UI stays responsive.
            editor.fill('a' * 10000 + '!')
            page.locator('#btn-regex').click()
            find.fill('(a+)+$')
            expect(page.locator('#search-status')).to_contain_text('耗时过长', timeout=7000)
            find.fill('a+')
            expect(page.locator('#search-count')).to_have_text('1 / 1')
            page.locator('#replace-input').fill('safe')
            page.locator('#btn-replace-all').click()
            expect(editor).to_have_value('safe!')
            expect(page.locator('#search-status')).to_contain_text('已替换 1 处')

            # 匹配数量上限：超过 10,000 处时截断并标注 +。
            editor.fill('a' * 10050 + '!')
            find.fill('a')
            expect(page.locator('#search-count')).to_have_text('1 / 10000+')
            # 所有保留的匹配（而不只是当前项附近）都必须直接高亮。
            expect(page.locator('.editor-highlights mark')).to_have_count(10000)
            print('PASS: match count is capped at 10,000 and every match is highlighted')
            assert not errors, errors
            print('PASS: read-only search, file switching, caret preservation, empty replacement undo, regex timeout and recovery; no uncaught page errors')
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


ROOT = Path(__file__).resolve().parents[1]

if __name__ == '__main__':
    main()
