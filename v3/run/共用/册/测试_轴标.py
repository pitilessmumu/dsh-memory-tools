# -*- coding: utf-8 -*-
"""轴标：日期和起止要么整组换、要么都不动，不许旧起点配新日期。

全审第 41 步第 7 条：tag 原来逐格 setdefault，段里已有旧起点时只补新 day，
同一段顶着两套坐标。这里钉：
  · 有 page_key、缺 day（含空串）时，日期/页/起止/跨度/键整组从键换过来；
  · 没有 page_key 的正文段一个坐标都不加，旧值原样；
  · 轴段走段头解析时也是整组换，不跟旧起点拼。
跑法（工作区根下）：

    .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\v3\\run\\共用\\册\\测试_轴标.py
"""
import importlib
import os
import sys

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
轴标 = importlib.import_module("共用.册.轴标")

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


_键 = "2026-12-01|aef2fa70|23:50-00:30"

s = {"kind": "正文", "page_key": _键,
     "day": "2026-11-30", "start": "22:00", "end": "23:00"}
轴标.tag([s])
核("有旧日期旧起点：日期整组换成键的", s.get("day"), "2026-12-01")
核("有旧日期旧起点：起点换成键的", (s.get("start"), s.get("end")), ("23:50", "00:30"))
核("有旧日期旧起点：跨度跟着换", s.get("span"), "23:50-00:30")
核("有旧日期旧起点：跨夜跟着换", s.get("next_day"), True)
核("有旧日期旧起点：旧起点没留在任何一格",
   ("22:00" in (s.get("start"), s.get("span"))), False)

s2 = {"kind": "正文", "page_key": _键, "day": "", "start": "22:00"}
轴标.tag([s2])
核("空日：日期补上", s2.get("day"), "2026-12-01")
核("空日：起点一起换", s2.get("start"), "23:50")

s3 = {"kind": "正文", "day": "2026-11-30", "start": "22:00"}
轴标.tag([s3])
核("没 page_key：旧日期原样", s3.get("day"), "2026-11-30")
核("没 page_key：旧起点原样", s3.get("start"), "22:00")
核("没 page_key：不多补键", "page_key" in s3, False)

s4 = {"kind": "轴", "anchor": "aef2fa70", "time": "2026-12-01",
      "text": "- 10:00-11:00 [aef2fa70] 做了什么：x", "start": "22:00"}
轴标.tag([s4])
核("轴段：起点整组换成段头的", s4.get("start"), "10:00")
核("轴段：日期从 time 来", s4.get("day"), "2026-12-01")
核("轴段：标了轴车道", s4.get("axis_lane"), True)

s5 = {"kind": "轴", "day": "2026-12-01", "time": "2026-12-01",
      "text": "- 10:00-11:00 [aef2fa70] 做了什么：x", "start": "22:00"}
轴标.tag([s5])
核("轴段已有日期：都别动（旧起点原样）", s5.get("start"), "22:00")

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
