# coding: utf-8
"""找相关三处回归（2026-12-03 全审第 45 轮点名）。

一、回退路：字面读库失败、语义有结果时，route 不许再冒充「语义+字面」，
    失败要进「跳过」——两路各自的结果和失败都留下。
二、新鲜度：同一进程里库／戳／源文件变了，下一次查询要重判，不再复用旧结论；
    什么都没动时仍只判一次（补搜／保真第二路不丢首轮诊断）。
三、抽屉时间窗：跨零点的「23:xx-01:xx」要折到次日；单点扩页取到的那一页
    必须真罩住这个点，落在两页之间的缝里就不取。

只造临时库和内存里的段，不读写真库、不加载模型。跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_找相关.py
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 找相关, 路径, 索引新旧  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


# ── 一、回退路：两路的结果和失败都要留 ─────────────────────────────────
def _段(a, text="商场吃面"):
    return {"anchor": a, "text": text, "sid": a.split("-")[0], "kind": "木木"}


原字面, 原语义 = 找相关.存储.search, 找相关.语义.search
原兜底 = 找相关.local_fallback
try:
    找相关.存储.search = lambda *a, **kw: {"err": "database is locked", "segs": []}
    找相关.语义.search = lambda *a, **kw: {"segs": [_段("a-001")]}
    找相关.local_fallback = lambda *a, **kw: None
    跳过 = []
    果 = 找相关._search("商场那件事", rerank=False, 跳过=跳过)
finally:
    找相关.存储.search, 找相关.语义.search = 原字面, 原语义
    找相关.local_fallback = 原兜底

核("回退路-字面失败、语义有结果时不标「语义+字面」", 果.get("route"), "语义")
核("回退路-字面失败记进跳过",
   [x["错"] for x in 跳过 if x.get("步") == "回退读字面"], ["database is locked"])
核("回退路-出口说明只有语义结果", "只有语义结果" in (果.get("note") or ""), True)
核("回退路-字面的失败留在结果里", 果.get("字面_err"), "database is locked")
核("回退路-语义结果照常交出来", [s["anchor"] for s in 果.get("segs") or []], ["a-001"])

原字面2, 原语义2 = 找相关.存储.search, 找相关.语义.search
try:
    找相关.存储.search = lambda *a, **kw: {"segs": []}
    找相关.语义.search = lambda *a, **kw: {"segs": [_段("a-003")]}
    跳过0 = []
    果0 = 找相关._search("商场那件事", rerank=False, 跳过=跳过0)
finally:
    找相关.存储.search, 找相关.语义.search = 原字面2, 原语义2

核("回退路-字面零候选也要说清（不是读失败）", 果0.get("note"),
   "字面这一路没有候选，这次只有语义结果")
核("回退路-零候选不记成失败", 跳过0, [])

原字面2, 原语义2 = 找相关.存储.search, 找相关.语义.search
try:
    找相关.存储.search = lambda *a, **kw: {"segs": [_段("a-002", "字面接的"), ]}
    找相关.语义.search = lambda *a, **kw: {"err": "语义没起来", "segs": []}
    跳过2 = []
    果2 = 找相关._search("商场那件事", rerank=False, 跳过=跳过2)
finally:
    找相关.存储.search, 找相关.语义.search = 原字面2, 原语义2

核("回退路-语义失败记进跳过", [x["错"] for x in 跳过2 if x.get("步") == "回退读语义"],
   ["语义没起来"])
核("回退路-语义失败时 route 只写字面", 果2.get("route"), "字面")


# ── 二、新鲜度：库变了就重判，没变只判一次 ─────────────────────────────
def _写戳(路, 秒):
    路.parent.mkdir(parents=True, exist_ok=True)
    路.write_text("%.0f\n%s\n\n" % (秒, 索引新旧._now_vocab()), encoding="utf-8")


with tempfile.TemporaryDirectory() as _d:
    _戳 = Path(_d) / ".index-stamp"
    _写戳(_戳, 1000)
    找相关._重置新鲜度上下文()
    with patch.object(路径, "索引戳", return_value=_戳), \
            patch.object(索引新旧, "stale", return_value=(True, 9999.0, 1.0)) as 判1:
        第一路 = []
        找相关._check_index_fresh(跳过=第一路)
        第二路 = []
        找相关._check_index_fresh(跳过=第二路)
    核("新鲜度-同一趟（库没动）只判一次", 判1.call_count, 1)
    核("新鲜度-第二路仍带首轮诊断", len(第二路), len(第一路))

    _写戳(_戳, 2000)          # 模拟这一趟之后索引被重建：戳变了
    with patch.object(路径, "索引戳", return_value=_戳), \
            patch.object(索引新旧, "stale", return_value=(False, 0.0, 9999.0)) as 判2:
        第三路 = []
        找相关._check_index_fresh(跳过=第三路)
    核("新鲜度-库变了同一进程会重判", 判2.call_count, 1)
    核("新鲜度-重判后不再说旧", 第三路, [])
    找相关._重置新鲜度上下文()


# ── 三、抽屉时间窗：跨零点折次日、点扩页要核页内 ───────────────────────
核("抽屉窗-同日窗不动",
  找相关._条目时间窗("抽屉：\n- 2026-11-05 16:34-17:27\n"),
  [("2026-11-05 16:34:00", "2026-11-05 17:27:59")])
核("抽屉窗-跨零点折到次日",
  找相关._条目时间窗("抽屉：\n- 2026-11-05 23:30-01:10\n"),
  [("2026-11-05 23:30:00", "2026-11-06 01:10:59")])


def 造库(行们):
    fd, 路 = tempfile.mkstemp(suffix=".db", prefix="找相关窗-")
    os.close(fd)
    con = sqlite3.connect(路)
    try:
        con.execute("CREATE TABLE segments (anchor TEXT, sid TEXT, text TEXT, "
                    "time TEXT, page_key TEXT, kind TEXT)")
        con.executemany(
            "INSERT INTO segments (anchor, sid, text, time, page_key, kind) "
            "VALUES (?,?,?,?,?,?)", 行们)
        con.commit()
    finally:
        con.close()
    return 路


class 换环境:
    def __init__(self, **kv):
        self.kv, self.旧 = kv, {}

    def __enter__(self):
        for k, v in self.kv.items():
            self.旧[k] = os.environ.get(k)
            os.environ[k] = v
        return self

    def __exit__(self, *a):
        for k, v in self.旧.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False


原vocab, 原build = 找相关.存储.vocab, 找相关.存储.build_query
找相关.存储.vocab = lambda: (100, {"商场": 5})
找相关.存储.build_query = lambda q, df, n, 告警=None: ({"商场": 1.0}, None)
临时 = tempfile.TemporaryDirectory()
try:
    _条 = "抽屉：\n- 2026-11-02 10:10\n"
    _长文 = "商场那件事" + "啊" * 40
    # 点 10:10 落在 P0（10:05-10:15）里：扩页要取到 P0 的段。
    路内 = 造库([
        ("a-001", "3954db17", _长文, "2026-11-02 10:05:00", "P0", "木木"),
        ("a-002", "3954db17", _长文, "2026-11-02 10:15:00", "P0", "木木"),
    ])
    with 换环境(DB_INDEX=路内):
        得内 = 找相关._抽屉原话("商场那事", [{"anchor": "抽屉-1", "text": _条}])
    核("点扩页-点在页内时取到这一页", sorted(c["anchor"] for c in 得内), ["a-001", "a-002"])

    # 点 10:10 落在 P0（10:00-10:05）和 P1（10:20-10:25）之间的缝里：
    # 「点之后第一条」是 P1，但 P1 罩不住这个点，不许拿 P1 冒充。
    路缝 = 造库([
        ("b-000", "3954db17", _长文, "2026-11-02 10:00:00", "P0", "木木"),
        ("b-001", "3954db17", _长文, "2026-11-02 10:05:00", "P0", "木木"),
        ("b-002", "3954db17", _长文, "2026-11-02 10:20:00", "P1", "木木"),
        ("b-003", "3954db17", _长文, "2026-11-02 10:25:00", "P1", "木木"),
    ])
    with 换环境(DB_INDEX=路缝):
        得缝 = 找相关._抽屉原话("商场那事", [{"anchor": "抽屉-1", "text": _条}])
    核("点扩页-点掉进两页的缝里就不取", 得缝, [])
finally:
    临时.cleanup()
    找相关.存储.vocab, 找相关.存储.build_query = 原vocab, 原build

# ── 四、抽屉定位缓存：键带日期范围、返回副本（2026-12-03 全审第 2 条）──
class _单行:
    def __init__(self, 行):
        self.行 = 行

    def fetchone(self):
        return self.行


当前日 = ["2026-11-02"]
路由次数 = []


def _假route(q, **kw):
    日 = 当前日[0]
    路由次数.append((q, 日))
    return {"cells": ["锚-" + 日], "dates": [日], "hits": {日: 1},
            "track": "实体", "time": 日}


class _假con:
    def execute(self, sql, 参=()):
        return _单行(("摘要 %s 原样" % 当前日[0], "s-1", 当前日[0] + " 10:00:00", "P1"))

    def close(self):
        pass


原route, 原connect = 找相关.定位.route, 找相关.存储.connect
原rank, 原parse = 找相关.打分.rerank, 找相关.定位.parse_time
try:
    找相关.定位.route = _假route
    找相关.存储.connect = lambda: _假con()
    找相关.打分.rerank = lambda q, 文们, 告警=None: [1.0 for _ in 文们]
    找相关.定位.parse_time = lambda q: ("那天", tuple(当前日))
    找相关._route_cache.clear()
    得1 = 找相关._route_answer("那事儿")
    得1["segs"][0]["text"] = "下游改坏了"
    得1["note"] = "下游改坏了"
    得2 = 找相关._route_answer("那事儿")
    核("定位缓存-返回的是副本，下游改字段不污染缓存",
       得2["segs"][0]["text"], "摘要 2026-11-02 原样")
    核("定位缓存-note 也没被污染", 得2["note"], "")
    当前日[0] = "2026-11-03"
    得3 = 找相关._route_answer("那事儿")
    核("定位缓存-键带日期，换一天要重新定位", len(路由次数), 2)
    核("定位缓存-换一天拿到的是新一天摘要",
       得3["segs"][0]["text"], "摘要 2026-11-03 原样")
finally:
    找相关._route_cache.clear()
    找相关.定位.route, 找相关.存储.connect = 原route, 原connect
    找相关.打分.rerank, 找相关.定位.parse_time = 原rank, 原parse

# ── 五、进门闸：箱独有词也要放行（2026-12-03 全审第 3 条）─────────────
原vocab3, 原terms3 = 找相关.存储.vocab, 找相关.切词.terms
原func3, 原读箱3 = 找相关.切词.is_func_word, 找相关.暂存箱.读箱
原语义3 = 找相关.语义.search
try:
    找相关.存储.vocab = lambda: (10, {"商场": 1})
    找相关.切词.terms = lambda q, 告警=None: ["新词"]
    找相关.切词.is_func_word = lambda w: False
    找相关.暂存箱.读箱 = lambda: {"有": True, "df": {"新词": 1}}
    找相关.语义.search = lambda *a, **kw: {"segs": []}
    核("进门闸-主库没这个词、箱里有就放行",
       找相关._是记忆问("新词那个"), True)
    找相关.暂存箱.读箱 = lambda: {"有": True, "df": {}}
    核("进门闸-主库和箱都没有才拦",
       找相关._是记忆问("新词那个"), False)
finally:
    找相关.存储.vocab, 找相关.切词.terms = 原vocab3, 原terms3
    找相关.切词.is_func_word, 找相关.暂存箱.读箱 = 原func3, 原读箱3
    找相关.语义.search = 原语义3

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
