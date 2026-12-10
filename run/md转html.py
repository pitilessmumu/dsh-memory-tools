# -*- coding: utf-8 -*-
"""把一份 .md 转成能双击打开的单页 HTML（无外链、无依赖）。

用法：python md转html.py <源.md> <目标.html>  [标题]
"""
import html
import re
import sys
from pathlib import Path

CSS = """
:root { color-scheme: light; }
body {
  margin: 0; padding: 48px 24px 96px;
  background: #f6f4ef; color: #24211d;
  font-family: "Source Han Serif SC", "Songti SC", "SimSun", "Noto Serif CJK SC", serif;
  font-size: 17px; line-height: 1.95;
}
main { max-width: 880px; margin: 0 auto; background: #fffdf8;
  padding: 56px 64px 72px; border-radius: 4px;
  box-shadow: 0 1px 3px rgba(0,0,0,.07), 0 12px 40px rgba(0,0,0,.05); }
h1 { font-size: 30px; line-height: 1.4; margin: 0 0 28px; font-weight: 700;
  padding-bottom: 18px; border-bottom: 2px solid #d9d0bd; letter-spacing: .02em; }
h2 { font-size: 21px; margin: 46px 0 14px; padding-left: 12px;
  border-left: 4px solid #b8894a; font-weight: 700; }
h3 { font-size: 18px; margin: 30px 0 10px; font-weight: 700; }
p { margin: 12px 0; }
strong { font-weight: 700; color: #161310; }
em { font-style: normal; color: #6b6156; }
hr { border: 0; border-top: 1px solid #e0d8c8; margin: 34px 0; }
code { font-family: "Cascadia Mono", Consolas, "Courier New", monospace;
  font-size: .9em; background: #efe9dc; padding: 2px 6px; border-radius: 3px; }
pre { background: #2b2823; color: #ece6d9; padding: 20px 22px; border-radius: 4px;
  overflow-x: auto; line-height: 1.75; font-size: 14.5px; margin: 18px 0; }
pre code { background: none; padding: 0; color: inherit; font-size: inherit; }
ul, ol { margin: 12px 0 12px 0; padding-left: 26px; }
li { margin: 7px 0; }
li > ul, li > ol { margin: 6px 0; }
blockquote { margin: 16px 0; padding: 4px 18px; border-left: 3px solid #cbbfa6; color: #5d554a; }
table { border-collapse: collapse; margin: 16px 0; font-size: 15.5px; }
th, td { border: 1px solid #ddd3c0; padding: 8px 12px; text-align: left; }
th { background: #f0e9da; }
a { color: #8a5a1e; }
@media print { body { background: #fff; padding: 0; } main { box-shadow: none; padding: 0; } }
"""


def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", s)
    return s


ITEM = re.compile(r"^(\s*)([-*]|(\d+)[.)])\s+(.*)$")


def render_list(nodes, tag):
    parts = ["<%s>" % tag]
    for n in nodes:
        parts.append("<li>" + inline(n["text"]))
        if n["children"]:
            child_tag = "ol" if n["children"][0]["ol"] else "ul"
            parts.append(render_list(n["children"], child_tag))
        parts.append("</li>")
    parts.append("</%s>" % tag)
    return "".join(parts)


def build_list(rows):
    """rows: [(indent, is_ol, text)] → 顶层节点表"""
    roots = []
    stack = []          # [(indent, node)]
    for indent, is_ol, text in rows:
        node = {"text": text, "children": [], "ol": is_ol}
        while stack and indent <= stack[-1][0]:
            stack.pop()
        if stack:
            stack[-1][1]["children"].append(node)
        else:
            roots.append(node)
        stack.append((indent, node))
    return roots


def convert(md):
    lines = md.splitlines()
    out = []
    i = 0
    para = []

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(inline(x) for x in para) + "</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 代码块
        if stripped.startswith("```"):
            flush_para()
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>" + html.escape("\n".join(buf), quote=False) + "</code></pre>")
            continue

        # 空行
        if not stripped:
            flush_para()
            i += 1
            continue

        # 分隔线
        if re.fullmatch(r"-{3,}|\*{3,}|_{3,}", stripped):
            flush_para()
            out.append("<hr>")
            i += 1
            continue

        # 标题
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            flush_para()
            lv = len(m.group(1))
            out.append("<h%d>%s</h%d>" % (lv, inline(m.group(2)), lv))
            i += 1
            continue

        # 引用
        if stripped.startswith(">"):
            flush_para()
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote>" + "<br>".join(inline(x) for x in buf) + "</blockquote>")
            continue

        # 列表（一次收完，再按缩进建树）
        m = ITEM.match(line)
        if m:
            flush_para()
            rows = []
            while i < len(lines):
                mm = ITEM.match(lines[i])
                if not mm:
                    break
                rows.append((len(mm.group(1)), bool(mm.group(3)), mm.group(4)))
                i += 1
            roots = build_list(rows)
            out.append(render_list(roots, "ol" if roots[0]["ol"] else "ul"))
            continue

        # 段落
        para.append(stripped)
        i += 1

    flush_para()
    return "\n".join(out)


def main():
    if len(sys.argv) < 3:
        sys.exit("用法：md转html.py <源.md> <目标.html> [标题]")
    源 = Path(sys.argv[1])
    目标 = Path(sys.argv[2])
    标题 = sys.argv[3] if len(sys.argv) > 3 else 源.stem
    body = convert(源.read_text(encoding="utf-8"))
    目标.parent.mkdir(parents=True, exist_ok=True)
    目标.write_text(
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>%s</title>\n<style>%s</style>\n</head>\n<body>\n<main>\n%s\n</main>\n</body>\n</html>\n"
        % (html.escape(标题), CSS, body),
        encoding="utf-8",
    )
    print("写出：%s（%d 字节）" % (目标, 目标.stat().st_size))


if __name__ == "__main__":
    main()
