"""Print output: fixed font size, view-mode layout while editing, and full pagination."""
from pathlib import Path
import re
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def font_size(page, selector):
    return page.evaluate(
        '(selector) => parseFloat(getComputedStyle(document.querySelector(selector)).fontSize)',
        selector,
    )


def display(page, selector):
    return page.evaluate(
        '(selector) => getComputedStyle(document.querySelector(selector)).display',
        selector,
    )


def pdf_pages(path):
    return len(re.findall(rb'/Type\s*/Page[^s]', Path(path).read_bytes()))


def enter_print(page):
    page.emulate_media(media='print')
    page.wait_for_function('() => matchMedia("print").matches')


def leave_print(page):
    page.emulate_media(media='screen')
    page.wait_for_function('() => !matchMedia("print").matches')


def long_markdown(folder):
    path = folder / 'print.md'
    rows = []
    for i in range(1, 31):
        rows.append(f'## 章节 {i}\n\n' + '段落内容 ' * 120)
    path.write_text('\n\n'.join(rows) + '\n', encoding='utf-8')
    return path


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            markdown = long_markdown(folder)

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1400, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, markdown))
            expect(page.locator('.md')).to_be_visible()

            # 屏幕缩放只改变显示；打印时正文回到 100% 字号。
            base = font_size(page, '.md')
            page.locator('#btn-font-inc').click()
            page.locator('#btn-font-inc').click()
            assert abs(font_size(page, '.md') - base * 1.2) < 0.05
            enter_print(page)
            assert abs(font_size(page, '.md') - base) < 0.05
            leave_print(page)
            assert abs(font_size(page, '.md') - base * 1.2) < 0.05
            print('PASS: screen font zoom is ignored when printing')

            # 编辑 Markdown：屏幕上两栏，打印时只保留预览栏，且整篇内容按纸张完整分页。
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-pane')).to_be_visible()
            expect(page.locator('.editor-preview-content .md')).to_be_visible()
            enter_print(page)
            expect(page.locator('.editor-pane')).to_be_hidden()
            expect(page.locator('.editor-preview')).to_be_visible()
            expect(page.locator('.editor-preview-content .md h2').first).to_be_visible()
            assert display(page, '#layout') == 'block'
            assert display(page, '.editor-preview-content') != 'none'
            assert page.locator('.editor-preview-content').evaluate(
                '(node) => getComputedStyle(node).overflowY') == 'visible'
            full_height = page.locator('.editor-preview-content .md').evaluate(
                '(node) => node.getBoundingClientRect().height')
            assert full_height > 3 * 900, full_height
            assert abs(font_size(page, '.editor-preview-content .md') - base) < 0.05
            leave_print(page)
            expect(page.locator('.editor-pane')).to_be_visible()
            expect(page.locator('.editor-preview-content')).to_have_count(1)
            print('PASS: printing while editing Markdown outputs the view-mode article only, unclipped')

            # 打印前会刷新防抖中的实时预览，纸面内容取当前编辑文本。
            page.locator('.editor-textarea').fill('# 新标题\n\n新正文\n')
            enter_print(page)
            expect(page.locator('.editor-preview-content .md h1')).to_have_text('新标题')
            leave_print(page)
            print('PASS: printing refreshes the live preview to the current editor text')

            # 源码类文件：打印副本是带行号的查看模式源码，不包含编辑器行号列。
            # 先放大屏幕字号，确认打印按 100% 字号重排后行号列仍逐行对齐。
            code = folder / 'sample.py'
            code.write_text('\n'.join(f'value_{i} = "' + 'x' * (240 + i * 12) + '"' for i in range(1, 20)) + '\n', encoding='utf-8')
            page.goto(make_page(folder, server, code))
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-textarea')).to_be_visible()
            page.locator('#btn-font-inc').click()
            page.locator('#btn-font-inc').click()
            enter_print(page)
            expect(page.locator('.editor-pane')).to_be_hidden()
            expect(page.locator('.editor-preview-content pre.src')).to_be_visible()
            expect(page.locator('.editor-preview-content .gutter')).to_contain_text('...')
            source_size = font_size(page, '.editor-preview-content pre.src')
            assert abs(source_size - 13) < 0.05, source_size
            alignment = page.evaluate('''() => {
              const pre = document.querySelector('.editor-preview-content pre.src');
              const gutter = document.querySelector('.editor-preview-content .gutter');
              const cs = getComputedStyle(pre);
              const lineHeight = parseFloat(cs.lineHeight);
              const rows = Math.round((pre.scrollHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom)) / lineHeight);
              return { rows, gutterRows: gutter.textContent.split('\\n').length };
            }''')
            assert alignment['rows'] == alignment['gutterRows'], alignment
            leave_print(page)
            print('PASS: printing code from the editor uses the view-mode source with aligned line numbers')

            # 纯文本编辑器只有一栏：打印时改印同步维护的 pre，并保留按纸张宽度重测的行号列。
            text = folder / 'plain.txt'
            text.write_text('\n'.join(f'第 {i} 行 ' + 'z' * 300 for i in range(1, 60)) + '\n', encoding='utf-8')
            page.goto(make_page(folder, server, text))
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-textarea')).to_be_visible()
            enter_print(page)
            expect(page.locator('.editor-textarea')).to_be_hidden()
            expect(page.locator('.editor-print-src')).to_be_visible()
            expect(page.locator('.editor-print-src')).to_contain_text('第 1 行')
            expect(page.locator('.editor-gutter')).to_be_visible()
            expect(page.locator('.editor-highlights')).to_be_hidden()
            expanded = page.evaluate('''() => {
              const pre = document.querySelector('.editor-print-src');
              const gutter = document.querySelector('.editor-gutter');
              const cs = getComputedStyle(pre);
              const lineHeight = parseFloat(cs.lineHeight);
              const rows = Math.round((pre.scrollHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom)) / lineHeight);
              return {
                height: pre.getBoundingClientRect().height,
                scrollHeight: pre.scrollHeight,
                rows,
                gutterRows: gutter.textContent.split('\\n').length,
              };
            }''')
            assert expanded['height'] > 2000 and expanded['height'] >= expanded['scrollHeight'] - 2, expanded
            assert expanded['rows'] == expanded['gutterRows'], expanded
            leave_print(page)
            # 编辑后的文本会同步到纸面副本。
            page.locator('.editor-textarea').fill('新内容一\n新内容二\n')
            enter_print(page)
            expect(page.locator('.editor-print-src')).to_contain_text('新内容二')
            leave_print(page)
            print('PASS: printing a plain-text editor uses the mirrored source and keeps the gutter aligned')

            # CSV / JSON 编辑分栏：只打印对应的查看模式预览，而不是源码 + 预览两栏。
            csv = folder / 'data.csv'
            csv.write_text('name,value\na,1\nb,2\n', encoding='utf-8')
            page.goto(make_page(folder, server, csv))
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-textarea')).to_be_visible()
            enter_print(page)
            expect(page.locator('.editor-pane')).to_be_hidden()
            expect(page.locator('.editor-preview-content table.grid')).to_be_visible()
            leave_print(page)

            json_file = folder / 'data.json'
            json_file.write_text('{"a": 1, "b": [true, null]}', encoding='utf-8')
            page.goto(make_page(folder, server, json_file))
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-textarea')).to_be_visible()
            enter_print(page)
            expect(page.locator('.editor-pane')).to_be_hidden()
            expect(page.locator('.editor-preview-content .json')).to_be_visible()
            leave_print(page)
            print('PASS: printing CSV and JSON editors outputs the view-mode preview only')

            # 真实生成 PDF：编辑模式与查看模式的页数一致，且打印状态没有固定高度或分栏残留。
            # 用新页面，避免前面的 emulate_media('screen') 覆盖 printToPDF 的打印媒体。
            pdf_view = folder / 'long-view.pdf'
            page.close()
            page = browser.new_page(viewport={'width': 1400, 'height': 900})
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, markdown))
            page.pdf(path=str(pdf_view), format='A4', print_background=True)
            page.locator('#btn-font-inc').click()
            page.locator('#btn-font-inc').click()
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-textarea')).to_be_visible()
            page.evaluate('''() => {
              window.__printStates = [];
              const record = () => {
                const md = document.querySelector('.editor-preview-content .md');
                window.__printStates.push({
                  print: matchMedia('print').matches,
                  bodyDisplay: getComputedStyle(document.body).display,
                  layoutDisplay: getComputedStyle(document.getElementById('layout')).display,
                  paneDisplay: getComputedStyle(document.querySelector('.editor-pane')).display,
                  previewOverflow: getComputedStyle(document.querySelector('.editor-preview-content')).overflowY,
                  mdFont: md ? parseFloat(getComputedStyle(md).fontSize) : null,
                });
              };
              matchMedia('print').addEventListener('change', record);
              window.addEventListener('beforeprint', record);
            }''')
            pdf_edit = folder / 'long-edit.pdf'
            page.pdf(path=str(pdf_edit), format='A4', print_background=True)
            states = [snap for snap in page.evaluate('() => window.__printStates') if snap['print']]
            assert states, 'print media never became active'
            recorded = states[-1]
            assert recorded['bodyDisplay'] == 'block', recorded
            assert recorded['layoutDisplay'] == 'block', recorded
            assert recorded['paneDisplay'] == 'none', recorded
            assert recorded['previewOverflow'] == 'visible', recorded
            assert abs(recorded['mdFont'] - base) < 0.05, recorded
            view_pages = pdf_pages(pdf_view)
            edit_pages = pdf_pages(pdf_edit)
            assert view_pages > 1, view_pages
            assert edit_pages == view_pages, (view_pages, edit_pages)
            assert pdf_edit.stat().st_size > 1000
            print(f'PASS: real PDF output prints all {edit_pages} pages like view mode at 100% font size')

            # 纯文本（textarea）和 CSV（表格字体）曾因继承编辑器样式而多印页，页数也必须一致。
            for label, filename, content in [
                ('plain text', 'plain-long.txt', '\n'.join(f'第 {i} 行 ' + 'z' * 250 for i in range(120)) + '\n'),
                ('CSV', 'table.csv', 'name,value,note\n' + '\n'.join(f'row{i},{i},' + 'z' * 120 for i in range(250)) + '\n'),
            ]:
                path = folder / filename
                path.write_text(content, encoding='utf-8')
                view_page = browser.new_page(viewport={'width': 1400, 'height': 900})
                view_page.goto(make_page(folder, server, path))
                view_pdf = folder / (filename + '-view.pdf')
                view_page.pdf(path=str(view_pdf), format='A4', print_background=True)
                view_page.close()
                edit_page = browser.new_page(viewport={'width': 1400, 'height': 900})
                edit_page.goto(make_page(folder, server, path))
                edit_page.locator('#btn-edit').click()
                expect(edit_page.locator('.editor-textarea')).to_be_visible()
                edit_page.wait_for_timeout(700)
                edit_pdf = folder / (filename + '-edit.pdf')
                edit_page.pdf(path=str(edit_pdf), format='A4', print_background=True)
                edit_page.close()
                assert pdf_pages(edit_pdf) == pdf_pages(view_pdf), (
                    label, pdf_pages(view_pdf), pdf_pages(edit_pdf))
                print(f'PASS: {label} edit-mode print paginates like view mode')

            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
