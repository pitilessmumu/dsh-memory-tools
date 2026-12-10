# coding: utf-8
"""待入箱账自测：入箱失败要落账，下一趟先补账，补成销账。

2026-11-30 写，对的是外审全审回执第 3 条：原来失败那一段下一趟两边名单都不含它，
永远补不回来（隔离复核：首次尝试 1 次失败，第二轮尝试 0 次、错误列表还是空的）。
跑法：

    python .dsh-switchman\\run\\测试_待入箱账.py

只碰临时账本和替身，不写生产 state、不碰真箱。
"""
import importlib
import os
import sys
import tempfile

这里 = os.path.abspath(__file__)
根 = os.path.dirname(os.path.dirname(这里))
for p in (os.path.join(根, "v3"), os.path.join(根, "v3", "run")):
    if p not in sys.path:
        sys.path.insert(0, p)

补语料 = importlib.import_module("补语料") if "补语料" in sys.modules else None
if 补语料 is None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("补语料", os.path.join(根, "tools", "补语料.py"))
    补语料 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(补语料)

import 共用.册  # noqa: E402

临时 = tempfile.mkdtemp(prefix="待入箱-")
账路 = os.path.join(临时, "待入箱.jsonl")
补语料._账路 = lambda: 账路

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


锚 = "aaaa1111-0007"
后 = {锚: {"anchor": 锚, "sid": "aaaa1111", "time": "2026-11-30 07:00:00",
          "kind": "事实", "fname": "aaaa1111.md", "line": 3}}


class 坏箱:
    """第一次一定失败；开关一拨就成功。"""
    打算失败 = True
    试过 = 0

    @classmethod
    def 入箱(cls, 天, 段, 号, 算向量=True):
        cls.试过 += 1
        if cls.打算失败:
            raise OSError("隔离模拟入箱失败")
        return {"好了": True}

    @staticmethod
    def 读箱():
        return {"有": False, "n": 0, "segs": [], "df": {}, "账": {}, "dl": 0}

    @staticmethod
    def 取段(*a, **k):
        raise OSError("没有箱")

    @staticmethod
    def 正文哈希(t):
        return str(t)


真箱 = getattr(共用.册, "暂存箱", None)
共用.册.暂存箱 = 坏箱
try:
    # ── 一、第一趟：失败要落账 ──────────────────────────────────────
    入箱, 超, 错, 重进, 补成 = 补语料.入箱新增({}, 后, 上限=50)
    核("第一趟没入箱", 入箱, 0)
    核("第一趟报了错", len(错), 1)
    核("第一趟没有欠账可补", 补成, 0)
    账 = 补语料.读待办()
    核("账上挂着这一段", list(账), [锚])
    核("账上记了试过一次", 账[锚]["试过"], 1)
    核("账上记了失败原因", "OSError" in 账[锚]["失败"], True)

    # ── 二、第二趟：先在开头补上一趟的账 ────────────────────────────
    坏箱.打算失败 = False
    坏箱.试过 = 0
    入箱, 超, 错, 重进, 补成 = 补语料.入箱新增(后, 后, 上限=50)
    核("第二趟没有新增可入", 入箱, 0)
    核("第二趟真去补了那一段", 坏箱.试过, 1)
    核("补成一段", 补成, 1)
    核("补成就销账", 补语料.读待办(), {})

    # ── 三、语料里没了的那条不挂着 ──────────────────────────────────
    补语料.写待办({锚: {"锚": 锚, "天": "2026-11-30", "sid": "aaaa1111", "试过": 3}})
    坏箱.试过 = 0
    待 = 补语料.读待办()
    补成 = 补语料.补待办(待, {}, 入箱=坏箱.入箱)
    核("语料里没了就不试", 坏箱.试过, 0)
    核("语料里没了就从账上销掉", 待, {})
finally:
    if 真箱 is not None:
        共用.册.暂存箱 = 真箱

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
