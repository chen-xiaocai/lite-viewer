"""Dragging selected text inside the editor moves it, like VS Code."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def offset_at(page, x, y):
    return page.evaluate('''([x, y]) => {
      const textarea = document.querySelector('.editor-textarea');
      const position = document.caretPositionFromPoint?.(x, y);
      return position && position.offsetNode === textarea ? position.offset : null;
    }''', [x, y])


def drag(page, start, end, target_line, target_x=12):
    editor = page.locator('.editor-textarea')
    editor.evaluate('(node, [start, end]) => { node.focus(); node.setSelectionRange(start, end); }', [start, end])
    box = editor.bounding_box()
    line_height = editor.evaluate('(node) => parseFloat(getComputedStyle(node).lineHeight)')
    x1 = box['x'] + 16 + 8
    y1 = box['y'] + 12 + line_height * 2.5
    x2 = box['x'] + 16 + target_x
    y2 = box['y'] + 12 + line_height * target_line
    inside = offset_at(page, x1, y1)
    assert inside is not None and start <= inside < end, (inside, start, end)
    drop = offset_at(page, x2, y2)
    page.mouse.move(x1, y1)
    page.mouse.down()
    page.mouse.move(x2, y2, steps=15)
    page.mouse.up()
    return drop


def expected_move(text, start, end, at):
    selected = text[start:end]
    if at <= end:
        return text[:at] + selected + text[at:start] + text[end:], at
    return text[:start] + text[end:at] + selected + text[at:], at - len(selected)


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            source = folder / 'notes.md'
            text = 'aaa\n\nbbb\nccc\n\n\nddd\n'
            source.write_text(text, encoding='utf-8')

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1200, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, source))
            page.locator('#btn-edit').click()
            editor = page.locator('.editor-textarea')
            expect(editor).to_have_value(text)

            # 向下拖动：bbb 移到 ddd 之后。
            start, end = text.index('bbb'), text.index('bbb') + 3
            drop = drag(page, start, end, 6.5, target_x=30)
            moved, moved_at = expected_move(text, start, end, drop)
            expect(editor).to_have_value(moved)
            assert editor.evaluate('(n) => [n.selectionStart, n.selectionEnd]') == [moved_at, moved_at + 3]
            editor.press('Meta+z')
            expect(editor).to_have_value(text)
            print('PASS: drag selected text down and undo in one step')

            # 拖动过程中在落点显示插入光标，松手后消失。
            editor.fill(text)
            start, end = text.index('bbb'), text.index('bbb') + 3
            editor.evaluate('(node, [start, end]) => { node.focus(); node.setSelectionRange(start, end); }', [start, end])
            box = editor.bounding_box()
            line_height = editor.evaluate('(node) => parseFloat(getComputedStyle(node).lineHeight)')
            x1 = box['x'] + 16 + 8
            y1 = box['y'] + 12 + line_height * 2.5
            x2 = box['x'] + 16 + 30
            y2 = box['y'] + 12 + line_height * 6.5
            page.mouse.move(x1, y1)
            page.mouse.down()
            page.mouse.move(x2, y2, steps=15)
            caret = page.locator('.drag-caret')
            expect(caret).to_be_visible()
            caret_box = caret.bounding_box()
            assert abs(caret_box['height'] - line_height) < 1, (caret_box, line_height)
            assert abs(caret_box['y'] - (box['y'] + 12 + line_height * 6)) < line_height * 0.7, (caret_box, line_height)
            assert abs(caret_box['x'] - x2) < 20, (caret_box, x2)
            page.mouse.up()
            expect(page.locator('.drag-caret')).to_have_count(0)
            print('PASS: the insertion caret follows the drop position while dragging')

            # 向上拖动：ddd 移到 aaa 之后。
            editor.fill(text)
            start, end = text.index('ddd'), text.index('ddd') + 3
            editor.evaluate('(node, [start, end]) => { node.focus(); node.setSelectionRange(start, end); }', [start, end])
            box = editor.bounding_box()
            line_height = editor.evaluate('(node) => parseFloat(getComputedStyle(node).lineHeight)')
            x1 = box['x'] + 16 + 12
            y1 = box['y'] + 12 + line_height * 6.5
            x2 = box['x'] + 16 + 2
            y2 = box['y'] + 12 + line_height * 0.5
            inside = offset_at(page, x1, y1)
            assert inside is not None and start <= inside < end, (inside, start, end)
            drop = offset_at(page, x2, y2)
            page.mouse.move(x1, y1)
            page.mouse.down()
            page.mouse.move(x2, y2, steps=15)
            page.mouse.up()
            moved, moved_at = expected_move(text, start, end, drop)
            expect(editor).to_have_value(moved)
            assert editor.evaluate('(n) => [n.selectionStart, n.selectionEnd]') == [moved_at, moved_at + 3]
            print('PASS: drag selected text upward')

            # 在选区内松开不移动；普通点击折叠光标。
            editor.fill(text)
            editor.evaluate('(node) => { node.focus(); node.setSelectionRange(0, 8); }')
            box = editor.bounding_box()
            page.mouse.move(box['x'] + 16 + 4, box['y'] + 12 + line_height * 0.5)
            page.mouse.down()
            page.mouse.move(box['x'] + 16 + 30, box['y'] + 12 + line_height * 1.5, steps=8)
            page.mouse.up()
            expect(editor).to_have_value(text)
            assert editor.evaluate('(n) => [n.selectionStart, n.selectionEnd]') == [0, 8]

            page.mouse.move(box['x'] + 16 + 2, box['y'] + 12 + line_height * 0.5)
            page.mouse.down()
            page.mouse.up()
            selection = editor.evaluate('(n) => [n.selectionStart, n.selectionEnd]')
            assert selection[0] == selection[1], selection
            print('PASS: dropping inside the selection cancels and a click still collapses the caret')

            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
