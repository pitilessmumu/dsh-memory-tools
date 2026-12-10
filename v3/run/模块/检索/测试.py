# coding: utf-8
"""检索（兼容入口）的单模块测试：暂存箱并得进来、全在门槛下退非 0。

跑法：
    python .dsh-switchman\\v3\\run\\模块\\检索\\测试.py

不读真 origin、不碰真库/真箱：parse_segments / parse_topics / query_plan /
bm25 / 暂存箱.读箱 全部打桩；段和箱段都是内存里的 dict。
"""
import contextlib
import io
import json
import os
import sys

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 暂存箱  # noqa: E402
from 模块 import 检索  # noqa: E402

错 = []
过 = [0]


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 真(名, 条件):
    if not 条件:
        错.append("%s：断言不成立" % 名)


def 跑(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        码 = 检索.main(argv)
    return 码, buf.getvalue()


假段 = {"s-001": {"anchor": "s-001", "sid": "s", "n": 1, "kind": "木木",
                  "time": "2026-12-03 04:00:00", "text": "钩子 旧词"}}


def 假段表():
    return {k: dict(v) for k, v in 假段.items()}


def 假计划(q, df, n):
    return {"err": None, "qv": {"钩子": 1.0}, "qlong": ["钩子"],
            "rare": {"钩子"}, "unseen": 5.0}


def 箱段(anchor="s-999", text="箱里的新料 钩子"):
    return {"anchor": anchor, "sid": "s", "n": 9, "kind": "木木",
            "time": "2026-12-03 04:01:00", "fname": "s.md", "line": 9,
            "chars": len(text), "dl": 2, "tokens": text, "text": text,
            "page_key": "", "staged": True}


原 = (检索.parse_segments, 检索.parse_topics, 检索.query_plan, 检索.bm25,
      暂存箱.读箱)
try:
    检索.parse_segments = 假段表
    检索.parse_topics = lambda: []
    检索.query_plan = 假计划
    检索.bm25 = lambda *a, **k: 0.9
    暂存箱.读箱 = lambda: {"有": True, "n": 1, "dl": 10, "账": {},
                           "df": {"钩子": 1, "箱里的新料": 1},
                           "segs": [箱段()]}

    # 一、兼容入口也要把暂存箱算进去；箱段自报 staged
    码, 出 = 跑(["--json", "钩子"])
    资 = json.loads(出)
    锚们 = [x["anchor"] for x in 资["segs"]]
    核("箱-退出码 0", 码, 0)
    核("箱-读到了", 资["箱"]["读"], True)
    核("箱-并进段表里没有的那条", 资["箱"]["并"], 1)
    核("箱-命中段里有它", "s-999" in 锚们, True)
    核("箱-段表那条也还在", "s-001" in 锚们, True)
    核("箱-箱段自报 staged",
       next(x["staged"] for x in 资["segs"] if x["anchor"] == "s-999"), True)

    # 同锚：段表已有就以段表为准，不许让箱段重复顶上来
    暂存箱.读箱 = lambda: {"有": True, "n": 1, "dl": 10, "账": {},
                           "df": {}, "segs": [箱段("s-001", "箱里想盖掉正文 钩子")]}
    码, 出 = 跑(["--json", "钩子"])
    资 = json.loads(出)
    核("箱-同锚不重复", [x["anchor"] for x in 资["segs"]].count("s-001"), 1)
    核("箱-同锚不并", 资["箱"]["并"], 0)

    # 二、箱读不动：段表照样答，但 JSON 里必须写明「没读箱」
    def 坏箱():
        raise RuntimeError("箱子读不动")

    暂存箱.读箱 = 坏箱
    码, 出 = 跑(["--json", "钩子"])
    资 = json.loads(出)
    核("箱坏-退出码 0", 码, 0)
    核("箱坏-没冒充读过", 资["箱"]["读"], False)
    真("箱坏-写明没读成", "读不动" in 资["箱"]["错"])
    核("箱坏-段表照样答", [x["anchor"] for x in 资["segs"]], ["s-001"])

    # 三、候选全在门槛下：退非 0，JSON 明说「全在门槛下」
    暂存箱.读箱 = lambda: {"有": False, "n": 0, "dl": 0, "账": {}, "df": {}, "segs": []}
    检索.bm25 = lambda *a, **k: 0.1
    码, 出 = 跑(["--json", "钩子"])
    资 = json.loads(出)
    核("门槛-全在门槛下退非 0", 码, 1)
    核("门槛-below_floor 标真", 资.get("below_floor"), True)
    真("门槛-说明写全在门槛下", "全在门槛下" in (资.get("note") or ""))
    核("门槛-没段", 资["segs"], [])
finally:
    (检索.parse_segments, 检索.parse_topics, 检索.query_plan, 检索.bm25,
     暂存箱.读箱) = 原

print("检索测试 共 %d 项：过 %d、不过 %d，退 %d"
      % (过[0] + len(错), 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
sys.exit(1 if 错 else 0)
