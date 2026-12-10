# -*- coding: utf-8 -*-
"""查重.连续十字的回归（2026-12-03 全审第 3 条）。

原来 _扫一件 先把整行标点抹掉再去比 10 字窗：同一句十字里插个逗号，仍会被当成
「连续十字」报出来。现在六字片段那一半照旧去标点，连续十字那一半按原始字符位置比，
标点也算断开。

抽屉和正本全是 tempfile 临时造的，不碰真记忆目录。
跑法（工作区根下）：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_查重.py
"""
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 查重  # noqa: E402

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
记忆 = 根 / "记忆"
记忆.mkdir()
(记忆 / "抽屉.md").write_text(
    "# 抽屉\n"
    "\n"
    "## 测试格\n"
    "**现行状态（测试）**：甲乙丙丁戊己庚辛壬癸\n",
    encoding="utf-8")
正本 = 记忆 / "流程与做法.md"

try:
    # 同一句十字，正本里插了一个逗号：六字片段仍算重复，但「连续十字」不成立。
    正本.write_text("对照：甲乙丙丁，戊己庚辛壬癸\n", encoding="utf-8")
    果 = 查重.查(根=str(根))
    核("插逗号：仍然按六字片段报（不是漏报）", 果["条"], 1)
    核("插逗号：判据不是连续十字", 果["明细"][0]["判据"], "命中5片")

    # 原样十字（没有标点断开）：连续十字这条判据照旧。
    正本.write_text("对照：甲乙丙丁戊己庚辛壬癸\n", encoding="utf-8")
    果 = 查重.查(根=str(根))
    核("原样十字：仍判连续十字", 果["明细"][0]["判据"], "连续十字")
finally:
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
