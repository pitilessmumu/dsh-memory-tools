# -*- coding: utf-8 -*-
"""轴戳：同一秒的两次提交也要分得开；真同秒就明确说「不确定」，不许一律判旧。

全审第 41 步第 6 条：现在戳只到秒，判旧用「严格大于」，同一秒里的新更正会被
判成旧戳（退 18）。这里钉：
  · 现在戳带微秒，同一秒内后一拍比前一拍大，能顶掉旧版；
  · 戳秒完全相同（真同秒）时不写，但原因写「同秒不确定」，不写「更旧/不晚于」；
  · 确实更早的戳照旧退 18。
账本落在 tempfile，不碰真 `state\\轴戳.jsonl`。
跑法（工作区根下）：

    .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\v3\\run\\共用\\册\\测试_轴戳.py
"""
import importlib
import os
import sys
import tempfile

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
轴戳 = importlib.import_module("共用.册.轴戳")

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


核("现在戳到微秒", "." in 轴戳.现在戳(), True)

_天 = "2026-12-03"
_sid = "aef2fa70"
_起, _止 = "10:00", "10:30"

with tempfile.TemporaryDirectory(prefix="轴戳-同秒-") as tmp:
    原账 = 轴戳.账本路径
    轴戳.账本路径 = lambda: os.path.join(tmp, "轴戳.jsonl")
    try:
        轴戳.记一笔(_天, _起, _止, _sid, "第一版",
                    戳="2026-12-03T05:00:00+08:00")

        同 = 轴戳.判(_天, _sid, _起, _止, 戳="2026-12-03T05:00:00+08:00")
        核("真同秒：标成同秒不确定", 同.get("同秒"), True)
        核("真同秒：不写", 同["写"], False)
        核("真同秒：原因说清不确定", "同秒不确定" in 同["原因"], True)
        核("真同秒：不再说「不晚于/更旧」",
           ("不晚于" in 同["原因"] or "更旧" in 同["原因"]), False)

        后 = 轴戳.判(_天, _sid, _起, _止, 戳="2026-12-03T05:00:00.500000+08:00")
        核("同秒后半拍：判更新", (后["写"], 后["退码"]), (True, 0))
        核("同秒后半拍：顶掉旧版", len(后["顶掉"]), 1)

        旧 = 轴戳.判(_天, _sid, _起, _止, 戳="2026-12-03T04:59:59+08:00")
        核("真旧戳：照旧退 18", (旧["写"], 旧["退码"]), (False, 轴戳.退码旧戳))
        核("真旧戳：不冒充同秒", 旧.get("同秒"), None)
    finally:
        轴戳.账本路径 = 原账

# 全审第 43 轴第 2 条：账读坏不许当空账放行，已有版本的重提不能被放过去
with tempfile.TemporaryDirectory(prefix="轴戳-坏账-") as tmp:
    坏路 = os.path.join(tmp, "轴戳.jsonl")
    原账2 = 轴戳.账本路径
    轴戳.账本路径 = lambda: 坏路
    try:
        with open(坏路, "w", encoding="utf-8", newline="\n") as f:
            f.write("{这不是一行账}\n")
        坏判 = 轴戳.判(_天, _sid, _起, _止, 戳="2026-12-03T05:00:01+08:00")
        核("坏账-不写", 坏判["写"], False)
        核("坏账-标出账坏", 坏判.get("账坏"), True)
        核("坏账-退码账坏", 坏判["退码"], 轴戳.退码账坏)
        核("坏账-原因说清读坏", "读坏" in 坏判["原因"], True)
        try:
            轴戳.版本们(_天, _sid, _起, _止)
            抛了 = False
        except 轴戳.账坏了:
            抛了 = True
        核("坏账-版本们抛账坏了", 抛了, True)

        with open(坏路, "w", encoding="utf-8", newline="\n") as f:
            f.write('{"foo": 1}\n')
        坏2 = 轴戳.判(_天, _sid, _起, _止, 戳="2026-12-03T05:00:01+08:00")
        核("坏账-全是认不出的行也标坏", 坏2.get("账坏"), True)

        open(坏路, "w", encoding="utf-8").close()
        空 = 轴戳.判(_天, _sid, _起, _止, 戳="2026-12-03T05:00:01+08:00")
        核("空账-不当坏账", (空.get("账坏"), 空["写"]), (None, True))
    finally:
        轴戳.账本路径 = 原账2

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
