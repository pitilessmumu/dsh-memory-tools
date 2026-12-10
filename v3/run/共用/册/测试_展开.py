# coding: utf-8
"""展开回归（2026-12-03 全审第 45 轮点名）：交付多少就报多少。

旧版 note 把「实际给了几段」跟 quote 里的「全量字数」拼在一起（给 2 段、报全天的
300 字），width 截短一个字不说，_day_segs 返回的坏时间戳也直接丢。这里用替身
_day_segs（不碰库）钉住：字数按实际交付算、截短计数、坏时间戳要报。

跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_展开.py
"""
import os
import sys
from unittest.mock import patch

这里 = __file__
run根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(这里))))
sys.path.insert(0, run根)

from 共用.册 import 展开  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


def _假天(dates, hr=None):
    return ([{"anchor": "a-001", "text": "甲" * 100, "time": "2026-11-02 10:00:00"},
             {"anchor": "a-002", "text": "乙" * 100, "time": "2026-11-02 10:30:00"},
             {"anchor": "a-003", "text": "丙" * 100, "time": "2026-11-02 11:00:00"}], 2)


原 = 展开.时间片._day_segs
展开.时间片._day_segs = _假天
try:
    果 = 展开.raw_open(["2026-11-02"], allowed=True, width=10, limit=2)
finally:
    展开.时间片._day_segs = 原

note = 果.get("note") or ""
核("展开-字数按实际交付算（不是全量）", 果.get("chars"), 20)
核("展开-段数按实际交付算", len(果.get("segs") or []), 2)
核("展开-出口写着「本次给…（这天共…）」", "本次给 2 段、20 字（这天共 3 段、300 字）" in note, True)
核("展开-截断要计数", (果.get("cut_segs"), 果.get("cut_chars")), (2, 180))
核("展开-出口说清截短少给多少字", "2 段按 width=10 截短，共少给 180 字" in note, True)
核("展开-坏时间戳要报", 果.get("bad_time"), 2)
核("展开-出口说清坏时间戳不是没记录", "2 段时间戳坏了" in note, True)
核("展开-没给全的段数照旧说清", "还有 1 段没给" in note, True)
核("展开-报价仍是全量口径", (果["quote"]["n"], 果["quote"]["chars"]), (3, 300))

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
