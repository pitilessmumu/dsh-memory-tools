# -*- coding: utf-8 -*-
"""轴窗按「真区间求交」取行的自测：跨天那一行，查次日凌晨也得取得到。

2026-11-30 写，针对外审扩展回执第 10 条：原来第一步就按「行 belonged 哪天 == 查询日」过滤，
28 日 22:00 起、29 日 00:47 止的行，查 29 日 0-1 点会当场被滤成空。
跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_轴窗.py
"""
import importlib
import os
import sqlite3
import sys
import tempfile

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
轴窗 = importlib.import_module("共用.册.轴窗")

行们 = [
    {"day": "2026-11-28", "start": "22:00", "end": "00:47", "page": "p1"},
    {"day": "2026-11-28", "start": "10:00", "end": "11:00", "page": "p2"},
]
原rows = 轴窗.rows
轴窗.lane_on = lambda: True
轴窗.rows = lambda force=False: list(行们)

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


核("查次日凌晨能取到跨天那行", 页(轴窗.window(["2026-11-29"], (0, 1))), ["p1"])
核("次日 1-2 点已经出了那一行", 页(轴窗.window(["2026-11-29"], (1, 2))), [])
核("次日不指定时段也能取到", 页(轴窗.window(["2026-11-29"])), ["p1"])
核("查当天两行都在（按起点排）", 页(轴窗.window(["2026-11-28"])), ["p2", "p1"])
核("查前一天没有", 页(轴窗.window(["2026-11-27"])), [])
核("三天一起查：28 日那段仍只算一次", sorted(页(轴窗.window(["2026-11-27", "2026-11-28", "2026-11-29"]))),
   ["p1", "p2"])
核("当天 10-11 点只要第二行", 页(轴窗.window(["2026-11-28"], (10, 11))), ["p2"])
核("跨天行在 28 日 22-23 点也取得到", 页(轴窗.window(["2026-11-28"], (22, 23))), ["p1"])
轴窗.lane_on = lambda: False
核("总闸关着就给空", 页(轴窗.window(["2026-11-29"], (0, 1))), [])
轴窗.lane_on = lambda: True

# 缓存键要带库路径：同一进程换了库，必须读新库，不许拿旧轴（全审第 41 步第 2 条）。
轴窗.rows = 原rows


def _造轴库(路, day, text):
    con = sqlite3.connect(路)
    try:
        con.execute("CREATE TABLE axis_rows(anchor TEXT, sid TEXT, n INT, "
                    "day TEXT, start TEXT, end TEXT, text TEXT)")
        con.execute("INSERT INTO axis_rows VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ("%s-001" % day, day, 1, day, "10:00", "11:00", text))
        con.commit()
    finally:
        con.close()


with tempfile.TemporaryDirectory(prefix="轴窗-换库-") as tmp:
    p1 = os.path.join(tmp, "一.db")
    p2 = os.path.join(tmp, "二.db")
    _造轴库(p1, "2001-01-01", "- 10:00-11:00 [aaaaaaaa] 一")
    _造轴库(p2, "2002-02-02", "- 10:00-11:00 [bbbbbbbb] 二")
    原connect = 轴窗.存储.connect
    原库路 = 轴窗.存储.库路
    轴窗._ROWS = None
    轴窗._ROWS_路 = None
    try:
        轴窗.存储.库路 = lambda: p1
        轴窗.存储.connect = lambda: sqlite3.connect(p1)
        核("第一份库读得到", [r["day"] for r in 轴窗.rows()], ["2001-01-01"])
        轴窗.存储.库路 = lambda: p2
        轴窗.存储.connect = lambda: sqlite3.connect(p2)
        核("换库后重读新库（不拿旧缓存）", [r["day"] for r in 轴窗.rows()], ["2002-02-02"])
    finally:
        轴窗.存储.connect = 原connect
        轴窗.存储.库路 = 原库路
        轴窗._ROWS = None
        轴窗._ROWS_路 = None

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
