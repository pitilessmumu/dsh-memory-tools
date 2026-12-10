# -*- coding: utf-8 -*-
"""段数守卫的回归（2026-12-03 全审第 5 条）。

原来只遍历盘上现存的轴文件：账里记着某一天、可那天的轴文件被拿走了，就静默跳过，
一句都不报。现在把「账上有、盘上没有」的天单列一栏「缺档」报出来，账不动。

跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_段数守卫.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 段数守卫  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


临时 = tempfile.TemporaryDirectory()
根 = Path(临时.name)
轴 = 根 / "轴"
状态 = 根 / "state"
轴.mkdir()
状态.mkdir()
(轴 / "2026-12-01.md").write_text(
    "2 段。一段 = 上一次压缩到这一次压缩之间。\n"
    "- A 10:00 这一段的开头\n"
    "- 11:00 那一段的开头\n", encoding="utf-8")
(状态 / "段数守卫.json").write_text(json.dumps({
    "2026-12-01": {"根数": 2, "记于": "2026-12-01 12:00:00"},
    "2026-12-02": {"根数": 5, "记于": "2026-12-02 12:00:00"},
}, ensure_ascii=False), encoding="utf-8")


class _假路径:
    @staticmethod
    def 轴正本():
        return 轴

    @staticmethod
    def 状态():
        return 状态


原路径 = 段数守卫.路径
段数守卫.路径 = _假路径
try:
    果 = 段数守卫.体检(只看=True)
    核("盘上那天照旧数到 2 段", 果["数了"] >= 1 and 果["合计"], 7)
    核("账里有盘上没有的那天报进缺档", [("2026-12-02" in x, "5" in x) for x in 果["缺档"]],
       [(True, True)])
    核("缺档不算成段数变少", 果["少了"], [])
    核("只看看时账没被动", json.loads((状态 / "段数守卫.json").read_text(encoding="utf-8"))[
        "2026-12-02"]["根数"], 5)

    果2 = 段数守卫.体检(只看=False)
    核("真跑也没把缺档那天的账抹掉",
       json.loads((状态 / "段数守卫.json").read_text(encoding="utf-8"))["2026-12-02"]["根数"], 5)
    核("真跑的缺档栏跟只看看一致", 果2["缺档"], 果["缺档"])
finally:
    段数守卫.路径 = 原路径
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
