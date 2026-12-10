# -*- coding: utf-8 -*-
"""反查的回归（2026-12-03 全审第 7 条）。

缺语料目录和「目录在但扫过没命中」原来都回空表，调用方分不开「来源不可用」
和「已扫描无命中」。现在前者回带 .warn 的空表，后者是普通空表。

只造临时目录，不读真语料。

跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_反查.py
"""
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 反查  # noqa: E402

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
空目录 = 根 / "语料-空"
空目录.mkdir()
有料 = 根 / "语料-有"
有料.mkdir()
(有料 / "a.md").write_text(
    "## [a-001] 木木 2026-12-01 10:00:00\n\n那天在商场吃面\n", encoding="utf-8")
不在 = 根 / "语料-不在"

原语料 = 反查.路径.语料
try:
    反查.路径.语料 = lambda: 不在
    得 = 反查.反查("商场")
    核("目录不在-回空表", list(得), [])
    核("目录不在-带话说是来源不可用",
       any("语料目录不可用" in x for x in (getattr(得, "warn", []) or [])), True)

    反查.路径.语料 = lambda: 空目录
    得2 = 反查.反查("商场")
    核("空目录-回空表", list(得2), [])
    核("空目录-不报来源不可用", (getattr(得2, "warn", []) or []), [])

    反查.路径.语料 = lambda: 有料
    得3 = 反查.反查("没出现的词")
    核("扫过没命中-回空表", list(得3), [])
    核("扫过没命中-不报来源不可用", (getattr(得3, "warn", []) or []), [])

    得4 = 反查.反查("商场")
    核("有命中照旧回段", [x["锚"] for x in 得4], ["a-001"])
finally:
    反查.路径.语料 = 原语料
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
