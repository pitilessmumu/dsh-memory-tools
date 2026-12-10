# -*- coding: utf-8 -*-
"""键册：带显式日期的轴行要解析得出、也要进得了轴索引。

全审第 41 步第 1 条：正本里 `- A 2026-11-20 22:02:22-2026-11-21 07:00:02 [sid] …`
这种行原来被 RE_LINE 挡在门外，索引里一行都没有。这里钉两件事：
  一、键.of_line 认得出带日期的起止（组号不动，纯钟点行照旧）；
  二、建库.收轴行 真把这一行收进索引（不是只解析、到了建库又被 `if not span` 跳过）。
跑法（工作区根下）：

    .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\v3\\run\\共用\\册\\测试_键.py
"""
import importlib
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
键 = importlib.import_module("共用.册.键")
建库 = importlib.import_module("模块.建库")

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


带日 = "- A 2026-11-20 22:02:22-2026-11-21 07:00:02 [aef2fa70] 做了什么：跨夜"
c = 键.of_line("2026-11-21", 带日)
核("带日期行解析得出起点", c["start"], "22:02")
核("带日期行解析得出止点", c["end"], "07:00:02")
核("带日期行判得出跨夜", c["next_day"], True)
核("带日期行带页号", c["page"], "aef2fa70")
核("带日期行造得出键", bool(c["page_key"]), True)

纯 = 键.of_line("2026-11-21", "- B 09:00-10:00 [aef2fa70] 做了什么：纯钟点")
核("纯钟点行照旧解析", (纯["start"], 纯["end"], 纯["page"]), ("09:00", "10:00", "aef2fa70"))

待办 = 键.of_line("2026-11-07", "- [ ] 2026-11-07 20:00-20:30 [页]")
核("待办勾选行仍不算轴行", 待办["span"], "")

with tempfile.TemporaryDirectory(prefix="键-轴索引-") as tmp:
    d = Path(tmp)
    (d / "2099-12-31.md").write_text(
        "# 轴 · 2099-12-31\n\n"
        "- A 2099-12-30 22:02:22-2099-12-31 07:00:02 [aef2fa70] 做了什么：跨夜\n",
        encoding="utf-8")
    原轴正本 = 建库.路径.轴正本
    建库.路径.轴正本 = lambda: d
    try:
        行们 = 建库.收轴行()
    finally:
        建库.路径.轴正本 = 原轴正本
    核("带日期行进索引（不再是 0 行）", len(行们), 1)
    核("索引里起点是 22:02", (行们[0]["start"] if 行们 else None), "22:02")
    核("索引里带页号", (行们[0]["page"] if 行们 else None), "aef2fa70")

# 全审第 43 轴第 7 条：键要保住起始秒，日期要按真日历校验
_k1 = 键.make("2026-12-03", "abcd", "08:00:01-09:00:00")
_k2 = 键.make("2026-12-03", "abcd", "08:00:09-09:00:00")
核("键保秒-两键不同", _k1 != _k2, True)
核("键保秒-起秒在键里", "08:00:01" in _k1, True)
_p1, _p2 = 键.parse(_k1), 键.parse(_k2)
核("键保秒-拆回的 span 也保秒", "08:00:01" in (_p1.get("span") or ""), True)
核("键保秒-拆回的 page_key 不同", _p1.get("page_key") != _p2.get("page_key"), True)
核("日期-2月30日造不出键", 键.make("2026-02-30", "abcd", "08:00-09:00"), "")
核("日期-2月30日拆不出", 键.parse("2026-02-30|abcd|08:00-09:00"), {})
核("日期-2月30日 of_line 不解析",
   键.of_line("2026-02-30", "- A 08:00-09:00 [aef2fa70] 做了什么：x")["span"], "")
_c = 键.of_line("2026-11-21", "- A 08:00:01-09:00:09 [aef2fa70] 做了什么：x")
核("键保秒-of_line 起秒进键", "08:00:01" in (_c.get("page_key") or ""), True)
核("键保秒-of_line start 仍是分钟", _c.get("start"), "08:00")

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
