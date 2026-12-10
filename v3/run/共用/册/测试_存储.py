# coding: utf-8
"""存储.search 的 idf 口径回归：主库 terms 里的旧词也必须按合并后的 df/n 重算。

跑法：
    python .dsh-switchman\\v3\\run\\共用\\册\\测试_存储.py

不读真库、不碰真暂存箱：vocab / connect / index_note / 暂存箱 全部打桩。
造出来的库是内存里的假对象，主库 terms 故意给一个 999.0 的旧 idf——旧代码会把它
照单全收，新代码必须当没看见，自己按「主库 df + 箱 df」和「主库 n + 箱 n」现算。
"""
import math
import os
import sys

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 存储, 切词, 暂存箱  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


class 结果:
    def __init__(self, 行们):
        self.行们 = 行们

    def fetchone(self):
        return self.行们[0] if self.行们 else None

    def fetchall(self):
        return self.行们

    def __iter__(self):
        return iter(self.行们)


class 假库:
    """只答 search 真要问的几句；遇到没准备的 SQL 当场炸，避免测试偷偷依赖别的表。"""

    def __init__(self):
        self.问过 = []

    def execute(self, sql, *参数):
        self.问过.append(" ".join(sql.split()))
        句 = " ".join(sql.split())
        if 句.startswith("SELECT v FROM meta"):
            return 结果([("100.0",)])
        if 句.startswith("SELECT anchor FROM seg_fts"):
            return 结果([("s-001",)])
        if 句.startswith("SELECT term, idf FROM terms"):
            # 旧代码会读这张表；给一个一眼假的旧值，读了就红。
            return 结果([(t, 999.0) for t in (参数[0] if 参数 else ())])
        if 句.startswith("SELECT sid, n, kind"):
            return 结果([("s-001", 1, "木木", "2026-12-03 04:00:00", "s.md", 1,
                         9, 2, "钩子 旧词", "钩子 旧词", "")])
        if 句.startswith("SELECT anchor FROM segments WHERE anchor IN"):
            return 结果([])
        if 句.startswith("SELECT sid, seq, title"):
            return 结果([])
        raise AssertionError("没打桩的 SQL：%s" % 句)

    def close(self):
        pass


原 = (存储.vocab, 存储.connect, 存储.index_note,
      暂存箱.读箱, 暂存箱.查箱, 切词.query_plan, 切词.bm25)
假 = 假库()
见 = {}

try:
    存储.vocab = lambda df_max=None: (100, {"钩子": 2, "旧词": 1})
    存储.connect = lambda: 假
    存储.index_note = lambda: {"match": True, "why": ""}
    暂存箱.读箱 = lambda: {
        "有": True, "n": 1, "dl": 10, "账": {},
        "df": {"钩子": 1, "旧词": 1},
        "segs": [{"anchor": "s-999", "sid": "s", "n": 9, "kind": "木木",
                  "time": "2026-12-03 04:01:00", "fname": "s.md", "line": 9,
                  "chars": 9, "dl": 2, "tokens": "钩子 旧词",
                  "text": "钩子 旧词", "page_key": "", "staged": True}],
    }
    暂存箱.查箱 = lambda expr, limit=400: []
    切词.query_plan = lambda q, df, n, 告警=None: {
        "err": None, "qv": {"钩子": 1.0, "旧词": 1.0}}

    def 假bm25(qv, tf, dl, idf, avgdl, miss=0.0):
        见["idf"] = dict(idf)
        见["avgdl"] = avgdl
        return 0.0

    切词.bm25 = 假bm25
    存储.search("钩子 旧词")

    # 合并口径：主库 100 段 + 箱 1 段；df 钩子 2+1=3，旧词 1+1=2。
    n = 101
    核("回归-真走到打分（不是空跑）", bool(见), True)
    核("回归-钩子按合并 df/n 算",
       round(见["idf"].get("钩子", -1), 6),
       round(math.log(1.0 + (n - 3 + 0.5) / (3 + 0.5)), 6))
    核("回归-旧词也按合并 df/n 算",
       round(见["idf"].get("旧词", -1), 6),
       round(math.log(1.0 + (n - 2 + 0.5) / (2 + 0.5)), 6))
    核("回归-旧词没吃主库 terms 的旧 idf",
       round(见["idf"].get("旧词", -1), 6) == 999.0, False)
    核("回归-avgdl 也按合并 n 算",
       round(见["avgdl"], 6), round((100.0 * 100 + 10) / n, 6))
    核("回归-不再读主库 terms 表",
       any("FROM terms" in x for x in 假.问过), False)
finally:
    (存储.vocab, 存储.connect, 存储.index_note,
     暂存箱.读箱, 暂存箱.查箱, 切词.query_plan, 切词.bm25) = 原

# ── 回归（2026-12-03 全审第 1 条）：邻段只做补充，不许顶掉同一个锚的真命中 ──
真A = {"anchor": "a", "text": "A 真命中", "score": 1.0, "sid": "s", "kind": "木木"}
真B = {"anchor": "b", "text": "B 真命中", "score": 0.75, "staged": True,
       "page_key": "P1", "sid": "s", "kind": "木木"}
原邻 = 存储.neighbors
try:
    存储.neighbors = lambda a, span=2: (
        [{"anchor": "b", "text": "B 邻段版", "neighbor": True, "sid": "s"}]
        if a == "a" else [])
    得 = 存储.with_neighbors([真A, 真B])
finally:
    存储.neighbors = 原邻
b = [x for x in 得 if x.get("anchor") == "b"]
核("邻段回归-同锚只剩一条", len(b), 1)
核("邻段回归-B 留真命中正文", b[0].get("text") if b else None, "B 真命中")
核("邻段回归-B 分数没被邻段 0.9 折掉", b[0].get("score") if b else None, 0.75)
核("邻段回归-B 暂存标志与页坐标都在",
   (b[0].get("staged"), b[0].get("page_key")) if b else None, (True, "P1"))
核("邻段回归-B 不再冒充邻段", bool(b[0].get("neighbor")) if b else None, False)

真B2 = dict(真B, anchor="b2", text="B2 真命中")
真A2 = dict(真A, anchor="a2", text="A2 真命中", page_key="P2")
try:
    存储.neighbors = lambda a, span=2: (
        [{"anchor": "a2", "text": "A2 邻段版", "neighbor": True}]
        if a == "b2" else [])
    得2 = 存储.with_neighbors([真B2, 真A2])
finally:
    存储.neighbors = 原邻
a2 = [x for x in 得2 if x.get("anchor") == "a2"]
核("邻段回归-真命中先到、邻段不再重复加", len(a2), 1)
核("邻段回归-真命中先到时邻段不覆盖", a2[0].get("text") if a2 else None, "A2 真命中")

# ── 回归（2026-12-03 全审第 3 条）：旧索引缺 keep_single、tokenizer_rev 记 2 时，
#    代际检查不许判「同代」——默认不收单字的现行实现不能被绕过 ──
class _假meta:
    def __init__(self, meta):
        self.meta = meta

    def execute(self, sql, 参=()):
        assert "FROM meta" in sql, sql
        k = 参[0]
        v = self.meta.get(k)
        return 结果([(v,)] if v is not None else [])

    def close(self):
        pass


原场 = (存储.connect, 切词.vocab_version, 切词.keep_single, 切词.TOKENIZER_REV)
try:
    切词.vocab_version = lambda: "hash-现在"
    切词.keep_single = lambda: 0
    切词.TOKENIZER_REV = 3
    存储.connect = lambda: _假meta({"vocab_hash": "hash-现在", "tokenizer_rev": "2"})
    得 = 存储.index_note()
    核("代际-旧库缺 keep_single、rev 记 2 不判同代", 得["match"], False)
    核("代际-原因说清是实现版本对不上", "实现版本对不上" in 得["why"], True)

    存储.connect = lambda: _假meta({"vocab_hash": "hash-现在", "tokenizer_rev": "3"})
    得2 = 存储.index_note()
    核("代际-同代且缺 keep_single（当前不收单字）仍算一致", 得2["match"], True)
finally:
    (存储.connect, 切词.vocab_version, 切词.keep_single, 切词.TOKENIZER_REV) = 原场

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
