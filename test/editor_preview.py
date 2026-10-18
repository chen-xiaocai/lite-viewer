"""Real-browser regression checks for readable JSON and live split previews."""
import json
from pathlib import Path
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

from browser_smoke import ROOT, bridge, make_page, click_tool


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            browser = playwright.chromium.launch(channel='chrome', headless=True)
            context = browser.new_context(viewport={'width': 1600, 'height': 1000})
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))

            source = folder / 'unicode.json'
            raw = r'''{
  "\u4e2d\u6587": "\u4f60\u597d",
  "emoji": "\uD83D\uDE00",
  "literal": "\\u4e2d",
  "necessary": "\u0022\u005c\u000a\u0000\u007f\uD800",
  "duplicate": 1, "duplicate": 2,
  "number": 123456789012345678901234567890
}
'''
            readable = raw.replace(r'\u4e2d\u6587', '中文').replace(r'\u4f60\u597d', '你好').replace(r'\uD83D\uDE00', '😀')
            original = b'\xef\xbb\xbf' + raw.replace('\n', '\r\n').encode()
            source.write_bytes(original)
            page.goto(make_page(folder, server, source))
            expect(page.locator('#btn-swap')).to_be_hidden()
            page.locator('#btn-edit').click()
            editor = page.locator('textarea')
            expect(editor).to_have_value(readable)
            expect(page.locator('.editor-preview .json')).to_contain_text('你好')
            expect(page.locator('.editor-preview .json')).to_contain_text('123456789012345678901234567890')
            expect(page.locator('#name')).not_to_contain_text('未保存')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            assert source.read_bytes() == original
            copy = folder / 'copy.json'
            with patch.object(bridge, 'choose_save_path', return_value=str(copy)):
                click_tool(page, '#btn-save-as')
                expect(page.locator('#name')).to_have_text('copy.json')
            assert copy.read_bytes() == original
            editor.fill(readable + ' ')
            expect(page.locator('#name')).to_contain_text('未保存')
            editor.fill(readable)
            expect(page.locator('#name')).not_to_contain_text('未保存')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            assert copy.read_bytes() == original
            edited = readable.replace('你好', '您好')
            editor.fill(edited)
            expect(page.locator('.editor-preview .json')).to_contain_text('您好')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            assert copy.read_bytes() == b'\xef\xbb\xbf' + edited.replace('\n', '\r\n').encode()
            assert '"duplicate": 1, "duplicate": 2' in copy.read_text(encoding='utf-8-sig')
            assert json.loads(copy.read_text(encoding='utf-8-sig'))['number'] == json.loads(raw)['number']
            assert json.loads(copy.read_text(encoding='utf-8-sig'))['necessary'] == json.loads(raw)['necessary']
            assert json.loads(copy.read_text(encoding='utf-8-sig'))['literal'] == r'\u4e2d'
            print('PASS: readable Chinese/emoji; necessary and literal escapes, duplicate keys, numbers, BOM/CRLF and unchanged bytes preserved')

            editor.evaluate('(node) => { node.focus(); node.setSelectionRange(2, 2); window.testEditor = node; }')
            page.keyboard.type(' ')
            selection = editor.evaluate('(node) => [node.selectionStart, node.selectionEnd]')
            value = editor.input_value()
            assert editor.bounding_box()['x'] < page.locator('.editor-preview').bounding_box()['x']
            page.locator('#btn-swap').click()
            assert editor.bounding_box()['x'] > page.locator('.editor-preview').bounding_box()['x']
            assert editor.evaluate('(node) => node === window.testEditor')
            assert editor.evaluate('(node) => [node.selectionStart, node.selectionEnd]') == selection
            assert editor.input_value() == value
            page.get_by_role('button', name='格式化', exact=True).click()
            assert editor.evaluate('(node) => node === window.testEditor')
            expect(page.locator('.editor-preview code')).to_contain_text('123456789012345678901234567890')
            editor.focus()
            page.keyboard.press('Meta+z')
            expect(editor).to_have_value(edited)
            expect(page.locator('#name')).not_to_contain_text('未保存')
            print('PASS: flip and preview mode switch preserve editor, cursor, undo and dirty state')

            markdown = folder / 'preview.md'
            markdown.write_text('# 中文标题\n\n正文\n')
            page.locator('#file-input').set_input_files(str(markdown))
            page.locator('#btn-edit').click()
            expect(page.locator('#btn-swap')).to_have_attribute('aria-pressed', 'true')
            page.locator('#btn-swap').click()
            editor = page.locator('textarea')
            assert editor.bounding_box()['x'] < page.locator('.editor-preview').bounding_box()['x']
            editor.fill('# 修改标题\n\n**实时中文**\n')
            expect(page.locator('.editor-preview strong')).to_have_text('实时中文')
            page.set_viewport_size({'width': 800, 'height': 900})
            assert page.locator('.editor-pane').bounding_box()['y'] < page.locator('.editor-preview').bounding_box()['y']
            page.locator('#btn-swap').click()
            assert page.locator('.editor-pane').bounding_box()['y'] > page.locator('.editor-preview').bounding_box()['y']
            expect(editor).to_have_value('# 修改标题\n\n**实时中文**\n')
            page.screenshot(path=str(ROOT / 'dist/editor-preview-narrow.png'), full_page=True)
            page.set_viewport_size({'width': 1600, 'height': 1000})
            page.locator('#btn-swap').click()
            page.screenshot(path=str(ROOT / 'dist/editor-preview.png'), full_page=True)
            # This test deliberately discards its temporary Markdown draft.
            click_tool(page, '#btn-revert')
            page.locator('#dialog-save').click()
            print('PASS: Markdown default and persisted ordering, live rendering, narrow layout flip')

            for name, initial, edited, selector, text in [
                ('live.json', '{"value":"中文"}', '{"value":"新中文"}', '.json', '新中文'),
                ('live.jsonl', '{"value":"\\u4e2d\\u6587"}\n', '{"value":"新中文"}\nnot json\n', '.json', '新中文'),
                ('live.csv', '名称,数值\n中文,1\n', '名称,数值\n新中文,2\n', 'tbody', '新中文'),
                ('live.tsv', '名称\t数值\n中文\t1\n', '名称\t数值\n新中文\t2\n', 'tbody', '新中文'),
                ('live.py', 'print("中文")\n', 'print("新中文")\n', 'code', '新中文'),
                ('live.yaml', '名称: 中文\n', '名称: 新中文\n', 'code', '新中文'),
            ]:
                source = folder / name
                source.write_text(initial)
                page.goto(make_page(folder, server, source))
                page.locator('#btn-edit').click()
                if name.endswith('.json'):
                    page.get_by_role('button', name='树', exact=True).click()
                expect(page.locator('textarea')).to_have_value(initial.replace(r'\u4e2d\u6587', '中文') if name.endswith('jsonl') else initial)
                page.locator('textarea').fill(edited)
                expect(page.locator('.editor-preview ' + selector)).to_contain_text(text)
                if name.endswith('jsonl'):
                    expect(page.locator('#notice')).to_contain_text('不是合法 JSON')
                page.locator('#btn-save').click()
                expect(page.locator('#toast')).to_contain_text('已保存')
                expect(page.locator('.editor-preview ' + selector)).to_contain_text(text)
                assert source.read_text() == edited

            # 纯文本没有渲染需求：编辑模式为单栏，无预览栏、无左右翻转。
            note = folder / 'note.txt'
            note.write_text('第一行\n')
            page.goto(make_page(folder, server, note))
            page.locator('#btn-edit').click()
            expect(page.locator('textarea')).to_be_visible()
            expect(page.locator('.editor-preview')).to_have_count(0)
            expect(page.locator('#btn-swap')).to_be_hidden()
            page.locator('textarea').fill('第二行\n')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            assert note.read_text() == '第二行\n'

            source = folder / 'invalid.json'
            source.write_text('{"中文":1}')
            page.goto(make_page(folder, server, source))
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-preview .json')).to_contain_text('中文')
            page.locator('textarea').fill('{ invalid 中文')
            expect(page.locator('#notice')).to_contain_text('JSON 解析失败')
            page.locator('#btn-save').click()
            expect(page.locator('#notice')).to_contain_text('JSON 解析失败')
            expect(page.locator('#toast')).to_contain_text('已保存')
            assert source.read_text() == '{ invalid 中文'
            page.locator('textarea').fill('{"中文":2}')
            expect(page.locator('#notice')).to_be_hidden()
            expect(page.locator('.editor-preview .json')).to_contain_text('中文')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')

            svg = folder / 'live.svg'
            svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="20"><text>中文</text></svg>')
            page.goto(make_page(folder, server, svg))
            page.locator('#btn-edit').click()
            page.wait_for_function('document.querySelector(".editor-preview img").naturalWidth === 10')
            page.locator('textarea').fill(svg.read_text().replace('width="10"', 'width="30"'))
            page.wait_for_function('document.querySelector(".editor-preview img").naturalWidth === 30')
            page.locator('#btn-save').click()
            expect(page.locator('#toast')).to_contain_text('已保存')
            page.wait_for_function('document.querySelector(".editor-preview img").naturalWidth === 30')

            # 大 JSON 的初始自动展开受全局节点预算限制；手动“显示更多”不受限。
            large = folder / 'large.json'
            large.write_text(json.dumps([{**{f'k{j}': j for j in range(50)}, 'id': i} for i in range(600)]))
            page.goto(make_page(folder, server, large))
            page.wait_for_function("document.querySelector('.json details')")
            initial = page.locator('.json .row, .json details').count()
            assert 1000 < initial < 4000, initial
            page.locator('.json .more', has_text='600').click()
            page.wait_for_timeout(150)
            assert page.locator('.json .row, .json details').count() > initial + 50
            print('PASS: large JSON initial expansion is bounded by the node budget; manual expansion still works')

            assert not errors, errors
            print('PASS: JSON/JSONL/CSV/TSV/code/config/text/SVG live previews, parse error recovery and preview after saving; no page errors')
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
