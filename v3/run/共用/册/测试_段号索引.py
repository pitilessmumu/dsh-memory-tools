# -*- coding: utf-8 -*-
"""段号索引的回归（2026-12-03 全审第 7 条）。

原来 `cur = name if name in BOOKS else None`：节描述里出现一个不认识的册，整册的
条目全被静默吞掉，计数里当然也是零。现在把它记进 `.warn`（定位.sects 本来就会读
这个属性），册名和「几节没读」都报出来，正表仍然只认 BOOKS 四册。

跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_段号索引.py
"""
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 段号索引  # noqa: E402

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
(根 / "节描述.md").write_text(
    "## 身体与设备\n"
    "- 球 → 问球的那一节\n"
    "## 没人认识的册\n"
    "- 某节 → 问某事\n"
    "- 另一节 → 问另一事\n"
    "## 工具与命令\n"
    "- 命令 → 问命令的那一节\n", encoding="utf-8")


class _假路径:
    @staticmethod
    def 记忆():
        return 根


原路径 = 段号索引.路径
段号索引.路径 = _假路径
try:
    表 = 段号索引.load()
    核("认得的册照旧读进来",
       (len(表["身体与设备"]), len(表["工具与命令"])), (1, 1))
    核("不认识的册不混进正表", "没人认识的册" in 表, False)
    话 = "".join(表.warn)
    核("不认识的册名报出来了", "没人认识的册" in 话, True)
    核("丢了几节也报出来了", "2 节没读" in 话, True)
    核("还是 dict（老调用方不受影响）", isinstance(表, dict), True)
    核("counts 只数认得的四册",
       {k: v for k, v in 段号索引.counts().items() if v},
       {"身体与设备": 1, "工具与命令": 1})
finally:
    段号索引.路径 = 原路径
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
