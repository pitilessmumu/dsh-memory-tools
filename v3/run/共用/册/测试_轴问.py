# -*- coding: utf-8 -*-
"""轴问：跨零点的那一行，次日凌晨也要查得到（按天取、按分钟反查页都一样）。

全审第 41 步第 3 条：rows_of 只按行内 day 相等过滤，28 日 22:00-29 日 00:47 的行
查 29 日凌晨给空，page_of 也跟着反查不到。这里钉：
  · rows_of(次日) 带上前一天跨零点那行，不跨夜的昨天行不混进来；
  · page_of(次日, 凌晨) 能回到那一页，出了止点就回空；
  · 同分钟短段（05:29-05:29:32）不算跨夜，别被顺延到第二天。
跑法（工作区根下）：

    .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\v3\\run\\共用\\册\\测试_轴问.py
"""
import importlib
import os
import sys

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
轴问 = importlib.import_module("共用.册.轴问")

行们 = [
    {"day": "2026-11-27", "start": "10:00", "end": "11:00", "page": "p0"},
    {"day": "2026-11-28", "start": "05:29", "end": "05:29:32", "page": "p秒"},
    {"day": "2026-11-28", "start": "10:00", "end": "11:00", "page": "p2"},
    {"day": "2026-11-28", "start": "22:00", "end": "00:47", "page": "p1"},
]
轴问.rows = lambda force=False: list(行们)

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


def 页(rs):
    return [r["page"] for r in rs]


核("次日只带前一天跨夜那行", 页(轴问.rows_of("2026-11-29")), ["p1"])
核("不跨夜的昨天行不混进次日", "p0" in 页(轴问.rows_of("2026-11-28")), False)
核("前一天自己的行照旧都在", 页(轴问.rows_of("2026-11-28")), ["p秒", "p2", "p1"])
核("同分钟短段不算跨夜、不跑到次日", 页(轴问.rows_of("2026-11-29")), ["p1"])
核("次日凌晨反查到跨夜那页", 轴问.page_of("2026-11-29", "00:30"), "p1")
核("止点 00:47 是半开边界、不回页", 轴问.page_of("2026-11-29", "00:47"), "")
核("次日白天不拿昨天那页顶", 轴问.page_of("2026-11-29", "10:30"), "")
核("当天夜里反查到跨夜那页", 轴问.page_of("2026-11-28", "22:30"), "p1")
核("当天自己的段照旧反查得到", 轴问.page_of("2026-11-28", "10:30"), "p2")

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
