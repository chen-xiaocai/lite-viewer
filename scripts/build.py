#!/usr/bin/env python3
"""把 src/viewer.html 及其引用的 CSS / JS 内联成单文件 dist/viewer.html，
并在 <!--LV_DOC--> 处切成 head.html / tail.html，供 render.sh 把文件内容拼进去。"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "viewer.html"
OUT = ROOT / "dist" / "viewer.html"


def inline_script(code: str) -> str:
    # 库代码里的 "</script" 或 "<!--" 会提前结束或干扰 <script> 解析；
    # 它们只出现在字符串和正则里，换成 \x3C 后语义不变
    code = re.sub(r"<(/script|!--)", r"\\x3C\1", code, flags=re.I)
    return f"<script>\n{code}\n</script>"


def expand(match: re.Match) -> str:
    kind, rel = match.group(1), match.group(2)
    text = (ROOT / rel).read_text(encoding="utf-8")
    if kind == "css":
        return f"<style>\n{text}\n</style>"
    return inline_script(text)


def main() -> int:
    html = SRC.read_text(encoding="utf-8")
    html = re.sub(r"<!--@(css|js) ([^\s]+)-->", expand, html)
    if "<!--LV_DOC-->" not in html:
        print("缺少 <!--LV_DOC--> 占位符", file=sys.stderr)
        return 1
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    head, tail = html.split("<!--LV_DOC-->", 1)
    (OUT.parent / "head.html").write_text(head, encoding="utf-8")
    (OUT.parent / "tail.html").write_text(tail, encoding="utf-8")
    print(f"{OUT}  {OUT.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
