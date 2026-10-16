"""Integration tests using installed Chrome, isolated files, and the real HTTP bridge.

Run after scripts/build.py with a virtual environment containing playwright.
The macOS save picker is replaced with a test path; HTTP requests and writes
are real. No browser permissions or web security settings are disabled.
"""
import base64
import importlib.util
from pathlib import Path
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('save_server', ROOT / 'app/save_server.py')
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)


def click_tool(page, selector):
    page.locator('#tools-more').evaluate('(menu) => { menu.open = true; }')
    page.locator(selector).click()


def make_page(folder, server, source=None, attrs=None):
    metadata = f'<script type="text/plain" id="lv-bridge" data-url="http://127.0.0.1:{server.server_port}" data-token="browser-test-token"></script>'
    embedded = ''
    if source:
        record = bridge.read_document(str(source))
        values = {
            'path': base64.b64encode(str(source).encode()).decode(),
            'size': record['state']['size'], 'mtime': source.stat().st_mtime,
            'mtime-ns': record['state']['mtime_ns'], 'ino': record['state']['ino'],
            'dev': record['state']['dev'], 'sha256': record['state']['sha256'],
            'truncated': 0, 'limit': 64 * 1024 * 1024, **(attrs or {}),
        }
        attributes = ' '.join(f'data-{key}="{value}"' for key, value in values.items())
        embedded = f'<script type="text/plain" id="lv-doc" {attributes}>{record["content"]}</script>'
    html = (ROOT / 'dist/head.html').read_text() + metadata + embedded + (ROOT / 'dist/tail.html').read_text()
    path = folder / ('page-' + (source.name if source else 'empty') + '.html')
    path.write_text(html)
    return path.as_uri()


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            browser = playwright.chromium.launch(channel='chrome', headless=True)
            context = browser.new_context(viewport={'width': 1440, 'height': 1000})
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))

            markdown = folder / '中文 原稿.md'
            markdown.write_bytes(b'\xef\xbb\xbf' + '# 原稿\r\n\r\n正文\r\n'.encode())
            page.goto(make_page(folder, server, markdown))
            expect(page.locator('#btn-save-as')).to_be_hidden()
            expect(page.locator('#btn-save-as')).not_to_have_attribute('hidden', '')
            expect(page.locator('#btn-save')).to_be_enabled()
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-preview h1')).to_have_text('原稿')
            page.locator('textarea').fill('# 修改后\n\n正文 **加粗**\n')
            expect(page.locator('.editor-preview strong')).to_have_text('加粗')
            expect(page.locator('#name')).to_contain_text('未保存')
            page.keyboard.press('Meta+s')
            expect(page.locator('#notice')).to_contain_text('已保存')
            assert markdown.read_bytes() == b'\xef\xbb\xbf' + '# 修改后\r\n\r\n正文 **加粗**\r\n'.encode()
            expect(page.locator('#name')).not_to_contain_text('未保存')
            print('PASS: Markdown split preview, Command+S, BOM and CRLF preserved')
            page.screenshot(path=str(ROOT / 'dist/editor-preview.png'), full_page=True)

            page.locator('textarea').fill('# 本地改动\n')
            markdown.write_text('# 外部改动\n')
            page.locator('#btn-save').click()
            expect(page.locator('#unsaved-title')).to_have_text('文件已在其他程序中修改')
            page.locator('#dialog-cancel').click()
            expect(page.locator('textarea')).to_have_value('# 本地改动\n')
            assert markdown.read_text() == '# 外部改动\n'
            page.locator('#btn-save').click()
            page.locator('#dialog-discard').click()
            expect(page.locator('#notice')).to_contain_text('已保存')
            assert markdown.read_text(encoding='utf-8-sig') == '# 本地改动\n'
            page.locator('textarea').fill('# 待丢弃\n')
            markdown.write_text('# 重新加载\n')
            page.locator('#btn-save').click()
            page.locator('#dialog-save').click()
            expect(page.locator('textarea')).to_have_value('# 重新加载\n')
            expect(page.locator('#name')).not_to_contain_text('未保存')
            print('PASS: external modification cancel, overwrite, and reload')

            saved_copy = folder / '另存稿.md'
            with patch.object(bridge, 'choose_save_path', return_value=str(saved_copy)):
                click_tool(page, '#btn-save-as')
                expect(page.locator('#name')).to_have_text('另存稿.md')
            page.locator('textarea').fill('# 新位置保存\n')
            page.locator('#btn-save').click()
            expect(page.locator('#notice')).to_contain_text('已保存')
            assert saved_copy.read_text() == '# 新位置保存\n'
            assert markdown.read_text() == '# 重新加载\n'
            print('PASS: Save As for existing path, subsequent Save uses new path')

            page.goto(make_page(folder, server))
            page.locator('#file-input').set_input_files(str(markdown))
            expect(page.locator('#btn-save')).to_be_disabled()
            page.locator('#btn-edit').click()
            page.locator('textarea').fill('# 无路径内容\n')
            pathless_copy = folder / '无路径另存.md'
            with patch.object(bridge, 'choose_save_path', return_value=str(pathless_copy)):
                click_tool(page, '#btn-save-as')
                expect(page.locator('#name')).to_have_text('无路径另存.md')
            expect(page.locator('#btn-save')).to_be_enabled()
            page.locator('textarea').fill('# 第二次保存\n')
            page.locator('#btn-save').click()
            expect(page.locator('#notice')).to_contain_text('已保存')
            assert pathless_copy.read_text() == '# 第二次保存\n'
            print('PASS: pathless browser-open, Save As binds path, subsequent direct Save')

            next_file = folder / 'next.json'
            next_file.write_text('{"id":12345678901234567890}')
            page.locator('textarea').fill('# 未保存内容\n')
            page.locator('#file-input').set_input_files(str(next_file))
            expect(page.locator('#unsaved-dialog')).to_be_visible()
            page.locator('#dialog-cancel').click()
            expect(page.locator('textarea')).to_have_value('# 未保存内容\n')
            page.locator('#file-input').set_input_files(str(next_file))
            page.locator('#dialog-save').click()
            expect(page.locator('#name')).to_have_text('next.json')
            assert pathless_copy.read_text() == '# 未保存内容\n'
            print('PASS: switch-file cancel and save before opening next document')

            page.locator('#btn-edit').click()
            page.locator('textarea').fill('{ invalid JSON')
            page.locator('#btn-edit').click()
            expect(page.locator('#notice')).to_contain_text('JSON 解析失败')
            invalid_copy = folder / 'invalid.json'
            with patch.object(bridge, 'choose_save_path', return_value=str(invalid_copy)):
                click_tool(page, '#btn-save-as')
                expect(page.locator('#notice')).to_contain_text('已保存')
            assert invalid_copy.read_text() == '{ invalid JSON'
            print('PASS: invalid JSON can be edited and saved as original text')

            for name, content, codec, bom, newline in [
                ('data.jsonl', '{"a":1}\nnot json\n', 'utf-8', b'', 'LF'),
                ('table.csv', 'name,n\na,1\n', 'utf-8', b'', 'LF'),
                ('table.tsv', 'name\tn\na\t1\n', 'utf-8', b'', 'LF'),
                ('code.py', 'print("中文")\n', 'utf-8', b'', 'LF'),
                ('le.txt', '中文\r\n第二行\r\n', 'utf-16-le', b'\xff\xfe', 'CRLF'),
                ('be.txt', '中文\r第二行\r', 'utf-16-be', b'\xfe\xff', 'CR'),
                ('gb.txt', '中文\n第二行\n', 'gb18030', b'', 'LF'),
                ('drawing.svg', '<svg xmlns="http://www.w3.org/2000/svg"><text>中文</text></svg>', 'utf-8', b'', 'LF'),
                ('empty.txt', '', 'utf-8', b'', 'LF'),
            ]:
                source = folder / name
                source.write_bytes(bom + content.encode(codec))
                page.goto(make_page(folder, server, source))
                page.locator('#btn-edit').click()
                page.locator('textarea').fill('编辑内容\n下一行\n')
                page.locator('#btn-save').click()
                expect(page.locator('#notice')).to_contain_text('已保存')
                sep = {'LF': '\n', 'CRLF': '\r\n', 'CR': '\r'}[newline]
                assert source.read_bytes() == bom + f'编辑内容{sep}下一行{sep}'.encode(codec), name
            print('PASS: JSONL/CSV/TSV/code/SVG/empty files, UTF-16 and GB18030')

            source = folder / 'truncated.txt'
            source.write_text('partial')
            page.goto(make_page(folder, server, source, {'truncated': 1}))
            expect(page.locator('#btn-edit')).to_be_hidden()
            expect(page.locator('#btn-save-as')).to_be_hidden()
            expect(page.locator('#notice')).to_contain_text('无法编辑')
            binary = folder / 'binary.bin'
            binary.write_bytes(b'abc\x00def')
            page.goto(make_page(folder, server, binary))
            expect(page.locator('#btn-edit')).to_be_hidden()
            print('PASS: truncated and binary files stay read-only')

            page.goto(make_page(folder, server))
            page.locator('#file-input').set_input_files(str(markdown))
            page.locator('#btn-edit').click()
            page.locator('textarea').fill('dirty')
            dialogs = []
            page.on('dialog', lambda dialog: (dialogs.append(dialog.type), dialog.dismiss()))
            page.close(run_before_unload=True)
            expect(page.locator('textarea')).to_have_value('dirty')
            assert 'beforeunload' in dialogs
            assert not errors, errors
            print('PASS: closing/reloading dirty page uses native browser warning; no uncaught page errors')

            standalone = context.new_page()
            standalone.add_init_script('''
              window.testSavedBytes = [];
              window.testSavedTime = 1;
              window.showSaveFilePicker = async ({suggestedName}) => ({
                name: suggestedName,
                getFile: async () => new File([new Uint8Array(window.testSavedBytes)], suggestedName, {lastModified: window.testSavedTime}),
                createWritable: async () => ({
                  write: async (bytes) => { window.testSavedBytes = Array.from(bytes); },
                  close: async () => { window.testSavedTime++; },
                }),
              });
            ''')
            standalone.goto((ROOT / 'dist/viewer.html').as_uri())
            standalone.locator('#file-input').set_input_files(str(markdown))
            standalone.locator('#btn-edit').click()
            standalone.locator('textarea').fill('standalone first\n')
            click_tool(standalone, '#btn-save-as')
            expect(standalone.locator('#btn-save')).to_be_enabled()
            standalone.locator('textarea').fill('standalone second\n')
            standalone.locator('#btn-save').click()
            expect(standalone.locator('#notice')).to_contain_text('已保存')
            assert bytes(standalone.evaluate('window.testSavedBytes')) == b'standalone second\n'
            print('PASS: standalone browser picker handle is reused for subsequent Save')

            download_page = context.new_page()
            download_page.add_init_script('window.showSaveFilePicker = undefined;')
            download_page.goto((ROOT / 'dist/viewer.html').as_uri())
            download_page.locator('#file-input').set_input_files(str(markdown))
            download_page.locator('#btn-edit').click()
            download_page.locator('textarea').fill('download fallback\n')
            with download_page.expect_download() as download_info:
                click_tool(download_page, '#btn-save-as')
            downloaded = folder / 'download.txt'
            download_info.value.save_as(downloaded)
            assert downloaded.read_bytes() == b'download fallback\n'
            expect(download_page.locator('#btn-save')).to_be_disabled()
            expect(download_page.locator('#name')).to_contain_text('未保存')
            print('PASS: unsupported browser downloads a copy without claiming a bound path')
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
