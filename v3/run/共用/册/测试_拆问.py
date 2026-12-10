# -*- coding: utf-8 -*-
"""拆问自测：英文术语（含空格连写）第一遍不许被拆散。

2026-12-03 写（全审第 37 条）。原来 RE_刀 里的 `\s+` 把空格当无条件刀，
`Python API 是否支持 PDF` 会变成 Python / API / 是否支持 / PDF 四片，第一遍就破坏问意。
现在英文短语内部的空格护住，中英交界仍按词边界断。库、文件一概不碰，只调纯函数。
跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_拆问.py
"""
import os
import sys

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 拆问

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


def 问们(q):
    return [x["问"] for x in 拆问.拆(q)["几问"]]


# ── 第一刀：英文短语内部的空格不是刀 ─────────────────────────────
核("含空格的英文术语整体保留",
  拆问._切段("Python API 是否支持 PDF"),
  ["Python API", "是否支持", "PDF"])
核("英文短语后面接中文时按词边界断",
  拆问._切段("请查 VS Code 的配置"),
  ["请查", "VS Code", "的配置"])
核("中文里的数字连写不被当成英文切",
  拆问._切段("11月4号聊了什么"),
  ["11月4号聊了什么"])

# ── 第一遍整体结果：术语不再被拆成单词 ───────────────────────────
一 = 问们("Python API 是否支持 PDF")
核("第一遍保住 Python API 这个术语", "Python API" in 一, True)
核("第一遍不再产出 Python / API 两片",
  [x for x in 一 if x in ("Python", "API")], [])
核("第一遍仍保住 PDF 这个术语", "PDF" in 一, True)

二 = 问们("我用 Python API 查了 PDF 导出")
核("中英混排的句子里术语 Python API 仍在", "Python API" in 二, True)
核("中英混排的句子里不再有单独的 Python / API",
  [x for x in 二 if x in ("Python", "API")], [])

三 = 问们("请查 VS Code 的配置")
核("两词英文术语 VS Code 不被拆开", "VS Code" in 三, True)

# ── 原有的刀法不许退化 ──────────────────────────────────────────
核("标点仍是刀",
  len(问们("今天做了什么？明天做什么？")) >= 2, True)
核("连接词仍是刀（长的段才补）",
  拆问._一刀("我们改了任务清单还有别的问题要处理"), ["我们改了任务清单", "别的问题要处理"])
核("纯中文短句不被空格之外的东西乱切",
  问们("11月4号聊了什么"), ["11月4号聊了什么"])

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
