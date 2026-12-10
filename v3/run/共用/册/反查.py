# -*- coding: utf-8 -*-
# DECISION: 按字面关键词反查段这一路从 v3\find.py 整份搬进册，功能只 return、语料位置问 路径.py | when: 2026-11-14 | cause: 原 find.py 是模块级代码，没有函数也没有门，print、收参和退码只能留在门里
"""按字面关键词在语料里反查段：回锚点、类型、时间、命中词、命中片段。

2026-11-14 从 `v3\\find.py` 的整份逻辑搬进来（那份原先是模块级代码，没有函数、没有门）。
搬法：功能只 return，不 print；语料位置不再问 config，改问 路径.语料()。
门留在 `v3\\find.py`（收参、说人话、定退出码）。

口径：SEG_RE 跟 recall 同一套——段头带完整日期，旧的无日期段头也认。
"""
import re

from . import 回话, 路径

# 与 recall.SEG_RE 同一口径：`## [锚] 类型 时间`，日期的有无都认。
SEG_RE = re.compile(r"^##\s*\[([^\]]+)\]\s*(\S+)\s*((?:\d{4}-\d{2}-\d{2} )?\d{2}:\d{2}:\d{2})\s*$")


def _切段(文本):
    """把一份语料的正文切成 [(锚, 类型, 时间, 正文), …]。没锚的行不算段。"""
    anchor, kind, tm, buf = None, "", "", []
    segs = []
    for line in 文本.splitlines():
        m = SEG_RE.match(line)
        if m:
            if anchor:
                segs.append((anchor, kind, tm, "\n".join(buf)))
            anchor, kind, tm, buf = m.group(1), m.group(2), m.group(3), []
        elif anchor is not None:
            buf.append(line)
    if anchor:
        segs.append((anchor, kind, tm, "\n".join(buf)))
    return segs


def 反查(关键词, 宽=80):
    """在语料里找含关键词的段（任一关键词命中就算——原来的口径，没改）。

    关键词：字符串或字符串列表。
    宽：命中片段取多少个字。
    回 [{"锚", "类型", "时间", "命中", "片段"}, …]；没有就回空表，不抛。

    2026-12-03 全审第 7 条：语料目录不在（来源不可用）和目录在、扫过但没命中
    （已扫描无命中）原来都回空表，分不开。来源不可用时回带 ``.warn`` 的空表
    （``回话.表``），正常扫过就是普通空表——看 ``.warn`` 就知道该报「没读到」
    还是「真没有」。
    """
    if isinstance(关键词, str):
        关键词 = [关键词]
    kws = [k for k in (关键词 or []) if k]
    if not kws:
        return []

    try:
        语料 = 路径.语料()
        是目录 = 语料.is_dir()
    except Exception as e:  # noqa: BLE001 —— 路径都问不出来，就是来源不可用
        return 回话.表(warn=["语料目录不可用（%s: %s）" % (type(e).__name__, e)])
    if not 是目录:
        return 回话.表(warn=["语料目录不可用：%s" % 语料])

    out = []
    for f in sorted(语料.glob("*.md")):
        for anchor, kind, tm, text in _切段(f.read_text(encoding="utf-8", errors="replace")):
            low = text.lower()
            hit = [k for k in kws if k.lower() in low]
            if not hit:
                continue
            first = low.find(hit[0].lower())
            s = max(0, first - 宽 // 2)
            out.append({
                "锚": anchor,
                "类型": kind,
                "时间": tm,
                "命中": hit,
                "片段": re.sub(r"\s+", " ", text[s:s + 宽]),
            })
    return out
