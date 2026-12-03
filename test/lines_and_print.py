"""Line-number visibility for every format, plus print gutter alignment."""
from pathlib import Path
import tempfile
import threading

from playwright.sync_api import sync_playwright, expect

from browser_smoke import bridge, make_page


def metrics(page):
    return page.evaluate('''() => {
      const pre = document.querySelector('pre.src');
      const gutter = document.querySelector('.gutter');
      const cs = getComputedStyle(pre);
      const lineHeight = parseFloat(cs.lineHeight);
      return {
        rows: Math.round((pre.scrollHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom)) / lineHeight),
        gutterRows: gutter.textContent.split('\\n').length,
        preTop: pre.getBoundingClientRect().top,
        gutterTop: gutter.getBoundingClientRect().top,
        width: pre.clientWidth,
      };
    }''')


def wait_aligned(page):
    """等行号列按当前宽度重测完毕（切换行号或退出打印后有一帧延迟）。"""
    page.wait_for_function('''() => {
      const pre = document.querySelector('pre.src');
      const gutter = document.querySelector('.gutter');
      const cs = getComputedStyle(pre);
      const lineHeight = parseFloat(cs.lineHeight);
      const rows = Math.round((pre.scrollHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom)) / lineHeight);
      return gutter.textContent.split('\\n').length === rows;
    }''')


def print_snapshot(page, path, landscape=False, paper='A4'):
    """按真实纸张尺寸生成 PDF，在打印布局下逐行比较行号与正文的 y 坐标。"""
    page.evaluate('''() => {
      window.__printSnapshots = [];
      const pre = document.querySelector('pre.src');
      if (pre.__lvPrintProbe) return;
      const original = pre._lvRemeasure;
      pre.__lvPrintProbe = () => {
        original();
        const gutter = document.querySelector('.gutter');
        const code = pre.querySelector('code');
        const text = code.textContent;
        const lineStarts = [0];
        for (let i = 0; i < text.length; i++) if (text[i] === '\\n') lineStarts.push(i + 1);
        if (lineStarts.length > 1 && text.endsWith('\\n')) lineStarts.pop();
        const grows = gutter.textContent.split('\\n');
        const rowOffsets = [];
        let offset = 0;
        for (const row of grows) { rowOffsets.push(offset); offset += row.length + 1; }
        const gutterNode = gutter.firstChild;
        const codeRange = document.createRange();
        const gutterRange = document.createRange();
        const starts = new Set(lineStarts);
        const tops = new Map();
        let node, seen = 0;
        const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
        while ((node = walker.nextNode())) {
          for (let i = 0; i < node.length; i++) {
            const pos = seen + i;
            if (!starts.has(pos)) continue;
            codeRange.setStart(node, i);
            codeRange.setEnd(node, i);
            tops.set(pos, codeRange.getBoundingClientRect().top);
          }
          seen += node.length;
        }
        let aligned = 0;
        for (let i = 0; i < lineStarts.length; i++) {
          const row = grows.indexOf(String(i + 1));
          if (row < 0) continue;
          gutterRange.setStart(gutterNode, rowOffsets[row]);
          gutterRange.setEnd(gutterNode, rowOffsets[row]);
          if (Math.abs(gutterRange.getBoundingClientRect().top - tops.get(lineStarts[i])) <= 1) aligned++;
        }
        window.__printSnapshots.push({
          print: matchMedia('print').matches,
          width: pre.clientWidth,
          lines: lineStarts.length,
          aligned,
          gutterRows: grows.length,
          dots: gutter.textContent.includes('...'),
        });
      };
      pre._lvRemeasure = pre.__lvPrintProbe;
    }''')
    page.pdf(path=str(path), format=paper, landscape=landscape, print_background=True)
    snapshots = page.evaluate('() => window.__printSnapshots')
    printed = [snap for snap in snapshots if snap['print']]
    assert printed, snapshots
    return printed[-1]


def main():
    server = bridge.BridgeServer(('127.0.0.1', 0), 'browser-test-token')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            folder = Path(directory)
            text = folder / 'long.txt'
            rows = [f'第 {i} 行 ' + 'X' * (60 + i * 7) for i in range(1, 30)]
            text.write_text('\n'.join(rows) + '\n', encoding='utf-8')

            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page(viewport={'width': 1500, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(make_page(folder, server, text))
            page.wait_for_function('() => document.querySelector(".gutter").textContent.includes("...")')

            # 行号开关：显示 / 隐藏，并跨刷新保留。
            expect(page.locator('.gutter')).to_be_visible()
            page.locator('#btn-lines').click()
            expect(page.locator('.gutter')).to_be_hidden()
            expect(page.locator('#btn-lines')).to_have_attribute('aria-pressed', 'false')
            page.reload()
            page.wait_for_function('() => document.querySelector(".gutter") !== null')
            expect(page.locator('.gutter')).to_be_hidden()
            expect(page.locator('#btn-lines')).to_have_attribute('aria-pressed', 'false')
            page.locator('#btn-lines').click()
            expect(page.locator('.gutter')).to_be_visible()
            expect(page.locator('#btn-lines')).to_have_attribute('aria-pressed', 'true')
            wait_aligned(page)
            print('PASS: line numbers toggle for text and the preference survives reloads')

            # 打印：进入打印预览时按纸张真实宽度重测折行，竖版和横版各自对齐。
            screen = metrics(page)
            assert screen['rows'] == screen['gutterRows'], screen
            small = print_snapshot(page, folder / 'a5.pdf', paper='A5')
            portrait = print_snapshot(page, folder / 'portrait.pdf', landscape=False)
            sideways = print_snapshot(page, folder / 'landscape.pdf', landscape=True)
            for snap in (small, portrait, sideways):
                assert snap['aligned'] == snap['lines'], snap
                assert snap['dots'], snap
            assert sideways['width'] > portrait['width'] + 200, (portrait, sideways)
            assert portrait['width'] > small['width'] + 100, (small, portrait)
            page.wait_for_function('() => !matchMedia("print").matches')
            wait_aligned(page)
            screen_again = metrics(page)
            assert screen_again['rows'] == screen_again['gutterRows'], screen_again
            print('PASS: print remeasures at the real paper width for A5, A4 portrait and landscape, then restores screen rows')

            # 代码文件同样使用行号列，并在编辑器中生效。
            code = folder / 'sample.py'
            code.write_text('\n'.join(f'value_{i} = "' + 'y' * (80 + i * 5) + '"' for i in range(1, 20)) + '\n', encoding='utf-8')
            page.goto(make_page(folder, server, code))
            page.wait_for_function('() => document.querySelector(".gutter").textContent.includes("...")')
            expect(page.locator('.gutter')).to_be_visible()
            code_print = print_snapshot(page, folder / 'code.pdf', landscape=True)
            assert code_print['aligned'] == code_print['lines'], code_print
            page.locator('#btn-lines').click()
            expect(page.locator('.gutter')).to_be_hidden()
            page.locator('#btn-lines').click()
            expect(page.locator('.gutter')).to_be_visible()
            page.locator('#btn-edit').click()
            expect(page.locator('.editor-gutter')).to_be_visible()
            page.locator('#btn-lines').click()
            expect(page.locator('.editor-gutter')).to_be_hidden()
            page.locator('#btn-lines').click()
            expect(page.locator('.editor-gutter')).to_be_visible()
            print('PASS: code formats and the editor share the same line-number toggle')

            # 表格的行号列同样受开关控制。
            csv = folder / 'data.csv'
            csv.write_text('name,value\na,1\nb,2\n', encoding='utf-8')
            page.goto(make_page(folder, server, csv))
            expect(page.locator('table.grid th.idx')).to_be_visible()
            page.locator('#btn-lines').click()
            expect(page.locator('table.grid th.idx')).to_be_hidden()
            page.locator('#btn-lines').click()
            expect(page.locator('table.grid th.idx')).to_be_visible()
            print('PASS: table row numbers follow the same toggle')

            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    main()
