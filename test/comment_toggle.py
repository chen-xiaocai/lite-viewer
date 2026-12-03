"""Markdown comment toggle (⌘/ / Ctrl+/) follows the PyCharm-style per-line rules."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def select(editor, start, end):
    editor.evaluate('''(node, [start, end]) => {
      node.focus();
      node.setSelectionRange(start, end);
    }''', [start, end])


def selection(editor):
    return editor.evaluate('(node) => [node.selectionStart, node.selectionEnd]')


def toggle(editor):
    editor.press('Meta+/')


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            source = folder / 'notes.md'
            text = '# 标题\n\n第一行\n  缩进行\n\n行一\n行二\n\n末尾\n'
            source.write_text(text, encoding='utf-8')

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1200, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, source))
            page.locator('#btn-edit').click()
            editor = page.locator('.editor-textarea')
            expect(editor).to_have_value(text)

            # 光标在非空行：切换该行，然后跳到下一行行首。
            line = text.index('第一行')
            select(editor, line + 1, line + 1)
            toggle(editor)
            wrapped = text.replace('第一行', '<!-- 第一行 -->')
            expect(editor).to_have_value(wrapped)
            assert selection(editor) == [wrapped.index('  缩进行'), wrapped.index('  缩进行')], selection(editor)
            inside = wrapped.index('第一行')
            select(editor, inside, inside)
            toggle(editor)
            expect(editor).to_have_value(text)
            assert selection(editor) == [text.index('  缩进行'), text.index('  缩进行')], selection(editor)
            print('PASS: caret line toggles and advances to the next line')

            # 光标在空行：完全不处理，也不移动光标。
            blank = text.index('\n\n行一') + 1
            select(editor, blank, blank)
            toggle(editor)
            expect(editor).to_have_value(text)
            assert selection(editor) == [blank, blank], selection(editor)
            print('PASS: empty line is left untouched')

            # 行内局部选区：按整行处理；多光标位置不变。
            line = text.index('第一行')
            select(editor, line + 1, line + 3)
            toggle(editor)
            expect(editor).to_have_value(wrapped)
            assert selection(editor) == [line + 6, line + 8], selection(editor)
            select(editor, line, line + len('<!-- 第一行 -->'))
            toggle(editor)
            expect(editor).to_have_value(text)
            print('PASS: partial-line selection wraps the whole line')

            # 缩进行：注释符插在首个非空白字符前。
            indented = text.index('  缩进行')
            select(editor, indented + 2, indented + 2)
            toggle(editor)
            indentedWrapped = text.replace('  缩进行', '  <!-- 缩进行 -->')
            expect(editor).to_have_value(indentedWrapped)
            inside = indentedWrapped.index('缩进行')
            select(editor, inside, inside)
            toggle(editor)
            expect(editor).to_have_value(text)
            print('PASS: indentation stays outside the comment')

            # 多行选区：逐行独立包裹，选区末尾的行首不算选中。
            start = text.index('行一')
            end = text.index('\n\n末尾') + 1
            select(editor, start, end)
            toggle(editor)
            multi = text[:start] + '<!-- 行一 -->\n<!-- 行二 -->' + text[end - 1:]
            expect(editor).to_have_value(multi)
            toggle(editor)
            expect(editor).to_have_value(text)
            assert selection(editor) == [start, end], selection(editor)
            print('PASS: multi-line selection toggles every line independently')

            # 多行选区中的空行不参与注释，保持原样。
            start = text.index('第一行')
            end = text.index('行一')
            select(editor, start, end)
            toggle(editor)
            withBlank = (
                text[:start]
                + '<!-- 第一行 -->\n  <!-- 缩进行 -->\n\n'
                + text[end:]
            )
            expect(editor).to_have_value(withBlank)
            toggle(editor)
            expect(editor).to_have_value(text)
            assert selection(editor) == [start, end], selection(editor)
            print('PASS: blank lines in a selection are left untouched')

            # 只选中空行时同样没有任何效果。
            editor.fill('a\n\n\nb\n')
            select(editor, 2, 4)
            toggle(editor)
            expect(editor).to_have_value('a\n\n\nb\n')
            assert selection(editor) == [2, 4], selection(editor)
            print('PASS: a blank-only selection is left untouched')

            # 混合选区：已注释的行取消，未注释的行加上，各自翻转。
            mixed = '<!-- a -->\nb\n'
            editor.fill(mixed)
            select(editor, 0, len(mixed))
            toggle(editor)
            expect(editor).to_have_value('a\n<!-- b -->\n')
            toggle(editor)
            expect(editor).to_have_value(mixed)
            print('PASS: mixed selection flips each line independently')

            # 完整选中的跨行注释块可以整体取消；只覆盖一部分时跳过。
            block = '<!--\nblock content\n-->\nplain\n'
            editor.fill(block)
            middle = block.index('block content')
            select(editor, middle, middle)
            toggle(editor)
            expect(editor).to_have_value(block)
            select(editor, 0, block.index('plain'))
            toggle(editor)
            expect(editor).to_have_value('\nblock content\n\nplain\n')
            print('PASS: whole multi-line block unwraps; partial overlap is skipped')

            # 一次切换是一次撤销：⌘Z 直接回到切换前。
            editor.fill(text)
            line = text.index('第一行')
            select(editor, line, line + 3)
            toggle(editor)
            expect(editor).to_have_value(wrapped)
            expect(page.locator('#name')).to_contain_text('未保存')
            editor.press('Meta+z')
            expect(editor).to_have_value(text)
            expect(page.locator('#name')).not_to_contain_text('未保存')
            print('PASS: one undo reverts the whole toggle and clears the dirty state')

            assert not errors, errors
            browser.close()

            # 纯文本编辑不响应注释快捷键。
            plain = folder / 'notes.txt'
            plain.write_text('纯文本\n', encoding='utf-8')
            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 900, 'height': 700})
            page.goto(make_page(folder, server, plain))
            page.locator('#btn-edit').click()
            editor = page.locator('.editor-textarea')
            select(editor, 0, 3)
            toggle(editor)
            expect(editor).to_have_value('纯文本\n')
            browser.close()
            print('PASS: plain text ignores the shortcut')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
