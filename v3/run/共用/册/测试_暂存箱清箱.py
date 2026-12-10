# -*- coding: utf-8 -*-
"""暂存箱「并完清箱」的自测：只认锚点的旧版会把「主库旧正文、箱里新正文」一起删掉。

2026-11-30 写，针对外审全审回执第 4 条。判据只有一条：同锚点且正文哈希一致才算
这一个版本真进了库；异文的不删，只报出来。跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_暂存箱清箱.py

2026-12-03 再加全审第 6、7 条：删前按哈希复核正文（读箱后被重写的不删）；
向量算失败要摘掉同锚旧块，不许旧向量配新正文。

只造临时主库／临时箱和替身，不碰真箱、真库。
"""
import importlib
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
箱册 = importlib.import_module("共用.册.暂存箱")
from 共用.册 import 语义  # noqa: E402

临时 = tempfile.mkdtemp(prefix="并完清箱-")
主库 = os.path.join(临时, "v3.db")
con = sqlite3.connect(主库)
con.execute("CREATE TABLE segments (anchor TEXT, text TEXT)")
con.executemany("INSERT INTO segments VALUES (?, ?)", [
    ("a", "同一份正文"),
    ("b", "主库这边还是旧的"),
])
con.commit()
con.close()

删过 = []
哈希过 = {}


class _假路径:
    @staticmethod
    def 库当前():
        return __import__("pathlib").Path(主库)


def _假删(锚, 要哈希=None):
    删过.append(sorted(锚))
    哈希过.update(要哈希 or {})
    return len(锚)


箱册.路径 = _假路径
箱册.读箱 = lambda: {"有": True, "n": 3, "dl": 0, "df": {}, "账": {}, "segs": [
    {"anchor": "a", "text": "同一份正文", "time": "2026-11-29 10:00:00"},
    {"anchor": "b", "text": "箱里已经换成新的了", "time": "2026-11-29 11:00:00"},
    {"anchor": "c", "text": "主库里压根没有", "time": "2026-11-29 12:00:00"},
]}
真删段们 = 箱册._删段们      # 真件留一份，下面第六条要直接试它
箱册._删段们 = _假删

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


果 = 箱册.并完清箱(天="2026-11-29")
核("同锚同文才清", 果["清"], 1)
核("清的就是 a", 删过 and 删过[-1], ["a"])
核("同锚异文报出来", 果["异文"], ["b"])
核("主库没有的留着", 果["留的"], ["c"])
核("异文一条都没删", "b" in (删过[-1] if 删过 else []), False)
核("删段时递下去的就是哈希算出的那几条", sorted(哈希过), ["a"])
核("递下去的哈希与箱里正文一致",
   哈希过.get("a"), 箱册.正文哈希("同一份正文"))

删过.clear()
果 = 箱册.并完清箱(天="2026-11-28")
核("别的天整个跳过", (果["清"], 果["留"], 果["异文"]), (0, 0, []))
核("跳过时一次都没删", 删过, [])


# ── 六、删前按哈希复核正文（2026-12-03 全审第 6 条）──────────────────
_临时箱 = tempfile.TemporaryDirectory()
_箱路 = Path(_临时箱.name) / "staging.db"
_con = sqlite3.connect(str(_箱路))
_con.execute("CREATE TABLE segments (anchor TEXT, text TEXT)")
_con.execute("CREATE TABLE seg_fts (anchor TEXT)")
_con.execute("CREATE TABLE staging (anchor TEXT)")
_con.executemany("INSERT INTO segments VALUES (?, ?)", [
    ("a", "箱里读完之后又换成新的了"),
    ("b", "对得上的正文"),
])
_con.executemany("INSERT INTO seg_fts VALUES (?)", [("a",), ("b",)])
_con.executemany("INSERT INTO staging VALUES (?)", [("a",), ("b",)])
_con.commit()
_con.close()

原删, 原箱路, 原向量路 = 箱册._删段们, 箱册.箱子路, 箱册.向量路
原词表, 原meta = 箱册._重算词表, 箱册._重算meta
try:
    箱册.箱子路 = lambda: _箱路
    箱册.向量路 = lambda: Path(_临时箱.name) / "没有向量.npz"
    箱册._重算词表 = lambda db: None
    箱册._重算meta = lambda db: None
    删数 = 真删段们(
        ["a", "b"],
        {"a": 箱册.正文哈希("读箱时看到的旧正文"), "b": 箱册.正文哈希("对得上的正文")})
    _con = sqlite3.connect(str(_箱路))
    留段 = sorted(r[0] for r in _con.execute("SELECT anchor FROM segments"))
    留词 = sorted(r[0] for r in _con.execute("SELECT anchor FROM seg_fts"))
    留账 = sorted(r[0] for r in _con.execute("SELECT anchor FROM staging"))
    _con.close()
finally:
    箱册._删段们, 箱册.箱子路, 箱册.向量路 = 原删, 原箱路, 原向量路
    箱册._重算词表, 箱册._重算meta = 原词表, 原meta
    _临时箱.cleanup()
核("删前复核-对不上哈希的 a 不删", 留段, ["a"])
核("删前复核-对得上的 b 真删", 删数, 1)
核("删前复核-fts 与 staging 也只跟着删 b", (留词, 留账), (["a"], ["a"]))


# ── 七、向量算失败要摘旧块（2026-12-03 全审第 7 条）──────────────────
import numpy as np  # noqa: E402

_临时向量 = tempfile.TemporaryDirectory()
_向量路 = Path(_临时向量.name) / "staging-emb.npz"
原向量路, 原chunks, 原encode = 箱册.向量路, 语义.chunks_of, 语义.encode
try:
    箱册.向量路 = lambda: _向量路
    语义.chunks_of = lambda text: [text]
    语义.encode = lambda chunks: np.array([[1.0, 2.0]], dtype=np.float32)
    核("向量先成功写进一块", 箱册._算向量("锚1", "旧正文")["好了"], True)

    语义.encode = lambda chunks: (_ for _ in ()).throw(RuntimeError("模型没装"))
    果 = 箱册._算向量("锚1", "新正文")
    核("向量失败-照旧报好了 False", 果["好了"], False)
    核("向量失败-交代旧向量已摘", 果.get("旧向量"), "已摘旧向量")
    with np.load(str(_向量路), allow_pickle=True) as _z:
        锚们 = [str(x) for x in _z["anchors"]]
    核("向量失败-同锚旧块不再留着冒充新正文", 锚们, [])
finally:
    箱册.向量路 = 原向量路
    语义.chunks_of, 语义.encode = 原chunks, 原encode
    _临时向量.cleanup()

# ── 八、同锚异文不许继承主库旧 uid／页键（2026-12-03 全审第 1 条）────────
from 共用.册 import 存储, 段表, 页  # noqa: E402

原身份, 原by, 原页归属 = 存储.段身份_of, 存储.by_ref, 页.页归属
_旧页键 = 段表.页键("2026-12-02", "10.00-11.00", "sid1")
_别会话页键 = 段表.页键("2026-12-02", "10.00-11.00", "sid2")
_s = {"anchor": "sid1-1", "sid": "sid1", "text": "重切之后的新正文",
      "time": "2026-12-02 10:30:00", "天": "2026-12-02"}
try:
    页.页归属 = lambda *a, **k: None          # 临时箱不许去翻真页目录
    存储.段身份_of = lambda a: {"uid": "旧UID", "uid_v1": "", "page_key": _旧页键}
    存储.by_ref = lambda a: ("sid1-1", "sid1", "旧UID", "主库里的旧正文")
    果 = 箱册._段身份(_s)
    核("同锚异文-不抄旧 UID", 果["uid"] != "旧UID", True)
    核("同锚异文-不抄旧页键", 果["page_key"] != _旧页键, True)
    核("同锚异文-报警里标了待核", "待核" in 果["报警"], True)
    核("同锚异文-按自己的正文退回兜底身份",
       果["uid"], 段表.兜底身份("sid1", _s["text"]))

    存储.by_ref = lambda a: ("sid1-1", "sid1", "旧UID", _s["text"])
    果 = 箱册._段身份(_s)
    核("同锚同文-页键照旧继承", (果["uid"], 果["page_key"]), ("旧UID", _旧页键))

    存储.段身份_of = lambda a: {"uid": "旧UID", "uid_v1": "", "page_key": _别会话页键}
    果 = 箱册._段身份(_s)
    核("页键属于另一个会话也不继承", (果["uid"] != "旧UID", 果["page_key"] != _别会话页键),
       (True, True))
    核("另一个会话的页键要报出来", "另一个会话" in 果["报警"], True)
finally:
    存储.段身份_of, 存储.by_ref, 页.页归属 = 原身份, 原by, 原页归属

# ── 九、按日清箱要认箱账里的日期（2026-12-03 全审第 2 条）────────────
_临时日箱 = tempfile.TemporaryDirectory()
_旧箱路, _旧向量路 = 箱册.箱子路, 箱册.向量路
try:
    箱册.箱子路 = lambda: Path(_临时日箱.name) / "staging.db"
    箱册.向量路 = lambda: Path(_临时日箱.name) / "没有向量.npz"
    _db = 箱册._开写()
    _db.executemany(
        "INSERT INTO segments(anchor, sid, n, kind, time, fname, line, chars, dl, tokens, "
        "text, uid, page_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [("a", "sid1", 1, "", "06:09:00", "sid1.md", 1, 4, 1, "早", "老段头只有时分", "", ""),
         ("b", "sid1", 2, "", "2026-12-03 07:00:00", "sid1.md", 2, 4, 1, "晚", "段头自己带日期", "", "")])
    _db.execute("INSERT INTO seg_fts(anchor, tokens) VALUES ('a', '早'), ('b', '晚')")
    _db.executemany(
        "INSERT INTO staging(anchor, 天, 进箱时间) VALUES (?, ?, '2026-12-03 08:00:00')",
        [("a", "2026-12-02 00:00:00"), ("b", "2026-12-03 00:00:00")])
    _db.commit()
    _db.close()

    原_删段们 = 箱册._删段们
    箱册._删段们 = 真删段们           # 前面为了让「并完清箱」好数，把删段换成了假的
    try:
        果 = 箱册.清箱("2026-12-02")
    finally:
        箱册._删段们 = 原_删段们
    核("按日清箱-日期只在箱账里的段也清得到", 果["清"], 1)
    _db = sqlite3.connect(str(箱册.箱子路()))
    剩 = sorted(r[0] for r in _db.execute("SELECT anchor FROM segments"))
    _db.close()
    核("按日清箱-别的天不动", 剩, ["b"])
finally:
    箱册.箱子路, 箱册.向量路 = _旧箱路, _旧向量路
    _临时日箱.cleanup()

# ── 十、并完清箱也认箱账日期（2026-12-03 全审第 2 条）────────────────
原读箱2, 原删2 = 箱册.读箱, 箱册._删段们
删过.clear()
try:
    箱册.读箱 = lambda: {"有": True, "n": 1, "dl": 0, "df": {}, "segs": [
        {"anchor": "a", "text": "同一份正文", "time": "06:09:00"}],
        "账": {"a": {"天": "2026-11-29 00:00:00", "进箱时间": "", "并入日期": ""}}}
    箱册._删段们 = _假删
    果 = 箱册.并完清箱(天="2026-11-29")
    核("并完清箱-日期只在箱账里的段也算这一天", 果["清"], 1)
    核("并完清箱-清的就是 a", 删过[-1] if 删过 else None, ["a"])
finally:
    箱册.读箱, 箱册._删段们 = 原读箱2, 原删2

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
