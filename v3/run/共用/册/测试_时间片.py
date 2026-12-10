# -*- coding: utf-8 -*-
"""时间片自测：ac 窄判据、暂存箱按日、只有接力片的日期、坏分钟计数。

2026-12-01 写（外审第 9 条）。时间片原来一律 `sid NOT LIKE 'ac%'`，会把 sid 恰好
以 ac 开头的真实会话（ac12ab34）一起排掉。窄判据的单子在 回话.py 一处
（是标准测试ID / 标准测试ID的SQL），时间片 6 处查询经 _真段() 取它的否定。
这里同时核 Python 判据、SQL 判据和 6 个调用点，别让两边漂开。
库全是 tempfile 临时文件，不碰生产库。
跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_时间片.py
"""
import os
import sqlite3
import sys
import tempfile

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 回话, 时间片

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


# 标准测试 ID 两条放在时间两端，db_span 的 MIN/MAX 一错就会露出来。
行们 = [
    ("a1", "ac000001", "标准记忆 商场 独有词甲", "2025-01-01 00:00:00"),
    ("a2", "ac999999", "标准记忆 商场 独有词乙", "2030-01-01 00:00:00"),
    ("a3", "ac12ab34", "商场吃面", "2026-11-02 10:00:00"),
    ("a4", "ac12", "短号真会话", "2026-11-03 11:00:00"),
    ("a5", "ac00001", "长度七的真会话", "2026-11-04 12:00:00"),
    ("a6", "ac0000001", "长度九的真会话", "2026-11-05 13:00:00"),
    ("a7", "3954db17", "普通会话 商场也提了", "2026-11-06 14:00:00"),
    ("a8", "AC000001", "大写 AC 也是真会话", "2026-11-07 15:00:00"),
    ("a9", "ac00000x", "末位字母也是真会话", "2026-11-08 16:00:00"),
]
真段号 = ["a3", "a4", "a5", "a6", "a7", "a8", "a9"]
真日子 = ["2026-11-02", "2026-11-03", "2026-11-04",
          "2026-11-05", "2026-11-06", "2026-11-07", "2026-11-08"]


def 造库(路):
    con = sqlite3.connect(路)
    try:
        con.execute("CREATE TABLE segments (anchor TEXT, sid TEXT, text TEXT, time TEXT)")
        con.executemany("INSERT INTO segments (anchor, sid, text, time) VALUES (?,?,?,?)", 行们)
        con.commit()
    finally:
        con.close()


def 判据不一致(路):
    错 = []
    con = sqlite3.connect(路)
    try:
        for _锚, sid, _文, _时 in 行们:
            sql = bool(con.execute(
                "SELECT %s FROM (SELECT ? AS sid)" % 回话.标准测试ID的SQL(),
                (sid,)).fetchone()[0])
            if sql != 回话.是标准测试ID(sid):
                错.append(sid)
    finally:
        con.close()
    return 错


临时 = tempfile.TemporaryDirectory()
try:
    路 = os.path.join(临时.name, "v3.db")
    造库(路)
    原库路 = 时间片._库路
    时间片._库路 = lambda: 路
    try:
        核("标准测试 ID 认得出（ac＋六位数字）",
           [回话.是标准测试ID(x) for x in ("ac000001", "ac999999")], [True, True])
        核("ac 开头但后六位有字母，不算标准测试 ID",
           回话.是标准测试ID("ac12ab34"), False)
        核("长度不是 8 的 ac 开头，不算标准测试 ID",
           [回话.是标准测试ID(x) for x in ("ac12", "ac00001", "ac0000001")],
           [False, False, False])
        核("大写 AC 不算标准测试 ID（跟 SQL 的 substr 同一条线）",
           回话.是标准测试ID("AC000001"), False)
        核("末位不是数字，不算标准测试 ID", 回话.是标准测试ID("ac00000x"), False)
        核("普通会话号不算标准测试 ID", 回话.是标准测试ID("3954db17"), False)
        核("SQL 判据跟 Python 判据逐例一致", 判据不一致(路), [])

        lo, hi, n = 时间片.db_span()
        核("db_span 的边界不把标准测试 ID（2025/2030）算进来",
           (lo, hi), ("2026-11-02 10:00:00", "2026-11-08 16:00:00"))
        核("db_span 的段数不含标准测试 ID", n, len(真段号))
        核("标准测试 ID 独占的那天，按天取段取不到",
           时间片._day_segs(["2025-01-01"])[0], [])
        核("ac 开头且后六位有字母的真实会话按天取得到",
           [s["anchor"] for s in 时间片._day_segs(["2026-11-02"])[0]], ["a3"])
        核("长度不是 8 的 ac 开头也按天取得到",
           [s["anchor"] for s in 时间片._day_segs(["2026-11-03"])[0]], ["a4"])
        核("大写 AC 开头（LIKE 会误伤的那种）也按天取得到",
           [s["anchor"] for s in 时间片._day_segs(["2026-11-07"])[0]], ["a8"])

        核("axis 默认日子不含标准测试 ID 那两天",
           [d["date"] for d in 时间片.axis(None)["days"]], 真日子)
        核("axis 指定标准测试 ID 独占日，段数为 0",
           时间片.axis(["2025-01-01"])["days"][0]["n"], 0)
        某日 = 时间片.axis(["2026-11-02"])["days"][0]
        核("axis 指定真实 ac 日，段数和窗标题都对",
           (某日["n"], [w["title"] for w in 某日["windows"]]), (1, ["商场吃面"]))

        核("_name_days 只数真实段，不数标准测试 ID",
           时间片._name_days("商场"),
           [("2026-11-06", 1), ("2026-11-02", 1)])
        核("只出现在标准测试 ID 里的字面算没撞上",
           时间片._literal_hits("独有词甲"), ([], ["独有词甲"]))
        核("真实 ac 会话里的字面算撞上",
           时间片._literal_hits("吃面"), (["吃面"], []))
    finally:
        时间片._库路 = 原库路
finally:
    临时.cleanup()

# ── 暂存箱按日：日期只在箱账里（2026-12-03 全审第 2 条）──────────────
from 共用.册 import 暂存箱  # noqa: E402

原读箱 = 暂存箱.读箱
try:
    暂存箱.读箱 = lambda: {"有": True, "n": 2, "dl": 0, "df": {}, "segs": [
        {"anchor": "x1", "time": "06:09:00"},
        {"anchor": "x2", "time": "2026-12-04 07:00:00"}],
        "账": {"x1": {"天": "2026-12-02 00:00:00"},
               "x2": {"天": "2026-12-04 00:00:00"}}}
    核("箱账里带日期的老段头算在场", 时间片._in_box("2026-12-02"), True)
    核("段头自己带日期的照旧算在场", 时间片._in_box("2026-12-04"), True)
    核("箱里没有的那天仍算不在场", 时间片._in_box("2026-12-05"), False)
finally:
    暂存箱.读箱 = 原读箱

# ── 只有接力片的日期：查过接力之后再判库外（2026-12-03 全审第 37 条）──────
from 共用.册 import 接力  # noqa: E402

原全部片 = 接力.全部片
原读片 = 接力.读片
原_names = 时间片._names
原_自家词 = 时间片._自家词
原_in_lib = 时间片._in_lib
原_in_axis = 时间片._in_axis
原_in_box = 时间片._in_box
原_day_segs = 时间片._day_segs
try:
    接力.全部片 = lambda: [("2026-12-02|ac12ab34|14:00-15:00", None)]
    接力.读片 = lambda k: "那天的压缩交接正文"
    时间片._names = lambda q: []
    时间片._自家词 = lambda q, 告警=None: []
    时间片._in_lib = lambda d: False
    时间片._in_axis = lambda d: False
    时间片._in_box = lambda d: False
    时间片._day_segs = lambda dates, hr=None, 窗=None: ([], 0)
    核("只有接力片的日期算在场", 时间片._有桥("2026-12-02"), True)
    核("没有接力片的日期仍算不在场", 时间片._有桥("2026-12-03"), False)
    嚼 = {"时间": {"哪天": "2026-12-02", "日期": ["2026-12-02"], "哪段": None}}
    r = 时间片._piece("2026-12-02 时间片", 嚼过=嚼) or {}
    核("只有接力片的日期不再判库外", r.get("route"), "时间轴")
    核("接力替身真的被调到了",
       [s["anchor"] for s in (r.get("segs") or [])],
       ["接力 2026-12-02 14:00-15:00"])
finally:
    接力.全部片 = 原全部片
    接力.读片 = 原读片
    时间片._names = 原_names
    时间片._自家词 = 原_自家词
    时间片._in_lib = 原_in_lib
    时间片._in_axis = 原_in_axis
    时间片._in_box = 原_in_box
    时间片._day_segs = 原_day_segs

# ── 坏分钟：单独计数、不进正常段（2026-12-03 全审第 37 条）──────────────
临时2 = tempfile.TemporaryDirectory()
try:
    路2 = os.path.join(临时2.name, "v3.db")
    con = sqlite3.connect(路2)
    try:
        con.execute("CREATE TABLE segments (anchor TEXT, sid TEXT, text TEXT, time TEXT)")
        con.executemany(
            "INSERT INTO segments (anchor, sid, text, time) VALUES (?,?,?,?)",
            [("b1", "sid0001", "坏分钟的段", "2026-12-02 09:99:00"),
             ("b2", "sid0001", "正常段", "2026-12-02 10:00:00")])
        con.commit()
    finally:
        con.close()
    原库路2 = 时间片._库路
    时间片._库路 = lambda: 路2
    原_names2 = 时间片._names
    原_自家词2 = 时间片._自家词
    try:
        时间片._names = lambda q: []
        时间片._自家词 = lambda q, 告警=None: []
        核("_hour 不认越界分钟 09:99",
           时间片._hour("2026-12-02 09:99:00"), -1)
        坏段们, 坏数 = 时间片._day_segs(["2026-12-02"])
        核("坏分钟不进正常段", [s["anchor"] for s in 坏段们], ["b2"])
        核("坏分钟单独计数", 坏数, 1)
        某日 = 时间片.axis(["2026-12-02"])["days"][0]
        核("axis 不把坏分钟算成正常段", 某日["n"], 1)
        核("axis 把坏时间报到 bad_time", 某日["bad_time"], 1)
        核("axis 的窗只由正常段生成",
           [(w["t0"], w["t1"]) for w in 某日["windows"]], [("10:00", "10:00")])
        告 = []
        嚼 = {"时间": {"哪天": "2026-12-02", "日期": ["2026-12-02"], "哪段": None}}
        时间片._piece("2026-12-02 时间片", 嚼过=嚼, 告警=告)
        核("圈到正常段时也把坏时间报出来",
           any("1 段" in x and "不合形" in x for x in 告), True)
    finally:
        时间片._库路 = 原库路2
        时间片._names = 原_names2
        时间片._自家词 = 原_自家词2
finally:
    临时2.cleanup()

# ── 三点半：时段按分钟筛，不截整小时（2026-12-03 全审 65-p2 ②）─────────
临时3 = tempfile.TemporaryDirectory()
try:
    路3 = os.path.join(临时3.name, "v3.db")
    con = sqlite3.connect(路3)
    try:
        con.execute("CREATE TABLE segments (anchor TEXT, sid TEXT, text TEXT, time TEXT)")
        con.executemany(
            "INSERT INTO segments (anchor, sid, text, time) VALUES (?,?,?,?)",
            [("h1", "sid0001", "三点半", "2026-12-02 03:30:00"),
             ("h2", "sid0001", "三点三刻", "2026-12-02 03:45:00"),
             ("h3", "sid0001", "四点半", "2026-12-02 04:30:00"),
             ("h4", "sid0001", "四点三刻", "2026-12-02 04:45:00")])
        con.commit()
    finally:
        con.close()
    原库路3 = 时间片._库路
    时间片._库路 = lambda: 路3
    try:
        段们, 坏数 = 时间片._day_segs(["2026-12-02"], (3.5, 4.5))
        核("三点半窗 [3.5,4.5)：03:30、03:45 都收，04:30、04:45 都不收",
           [s["anchor"] for s in 段们], ["h1", "h2"])
        核("三点半窗：一个都不该是坏时间", 坏数, 0)
    finally:
        时间片._库路 = 原库路3
finally:
    临时3.cleanup()

# ── 次日：12-01 的「24点」绝对窗落在 12-02 00:00–01:00（65-p2 ③）──────
嚼24 = {"时间": {"哪天": "12-01", "日期": ["2026-12-01"],
                 "哪段": [0, 1], "次日": True}}
_名24, _日24, _段24, _窗24 = 时间片._时间三样(嚼24, "12-01 24点")
核("24点：日期拨到 12-02", _日24, ["2026-12-02"])
核("24点：绝对窗落在 12-02 00:00–01:00",
   [(a.isoformat(), b.isoformat()) for a, b in _窗24],
   [("2026-12-02T00:00:00", "2026-12-02T01:00:00")])

# 回退分支（没给嚼过）也得认「次日」：parse_time/parse_hours_ex 打桩，日期不靠今天。
_原parse_time, _原parse_hours_ex = 时间片.parse_time, 时间片.parse_hours_ex
try:
    时间片.parse_time = lambda q: ("12-01", ["2026-12-01"])
    时间片.parse_hours_ex = lambda q: (0, 1, True)
    _名25, _日25, _段25, _窗25 = 时间片._时间三样(None, "12-01 24点")
    核("24点回退分支：日期也拨到 12-02", _日25, ["2026-12-02"])
    核("24点回退分支：绝对窗也是 12-02 00:00–01:00",
       [(a.isoformat(), b.isoformat()) for a, b in _窗25],
       [("2026-12-02T00:00:00", "2026-12-02T01:00:00")])
finally:
    时间片.parse_time, 时间片.parse_hours_ex = _原parse_time, _原parse_hours_ex

# ── 次日台面：_piece 真按绝对窗取段，不落到当天凌晨（65-p2 ③）──────────
临时4 = tempfile.TemporaryDirectory()
try:
    路4 = os.path.join(临时4.name, "v3.db")
    con = sqlite3.connect(路4)
    try:
        con.execute("CREATE TABLE segments (anchor TEXT, sid TEXT, text TEXT, time TEXT)")
        con.executemany(
            "INSERT INTO segments (anchor, sid, text, time) VALUES (?,?,?,?)",
            [("n1", "sid0001", "12-01 当天零点段", "2026-12-01 00:30:00"),
             ("n2", "sid0001", "12-02 零点段", "2026-12-02 00:30:00")])
        con.commit()
    finally:
        con.close()
    原库路4 = 时间片._库路
    原names4 = 时间片._names
    原自家词4 = 时间片._自家词
    时间片._库路 = lambda: 路4
    时间片._names = lambda q: []
    时间片._自家词 = lambda q, 告警=None: []
    try:
        r24 = 时间片._piece("12-01 24点 时间片", 嚼过=嚼24) or {}
        核("24点台面：route 是时间片", r24.get("route"), "时间片")
        核("24点台面：只取 12-02 零点段",
           [s["anchor"] for s in (r24.get("segs") or [])], ["n2"])
    finally:
        时间片._库路 = 原库路4
        时间片._names = 原names4
        时间片._自家词 = 原自家词4
finally:
    临时4.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
