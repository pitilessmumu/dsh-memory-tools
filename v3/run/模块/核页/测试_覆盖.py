# -*- coding: utf-8 -*-
"""核页「覆盖核对」的自测：页里漏了一条也要看得见。

2026-11-30 写，对的是外审扩展回执第 11 条：`_比对` 只核「页里每条都能在原文里找到」，
所以原文「前因、结果、后续」、页里只抄「结果」也判过。这里钉住新加的那一层。

跑法：
    python .dsh-switchman\\v3\\run\\模块\\核页\\测试_覆盖.py
"""
import importlib
import os
import sys
import tempfile

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
核页 = importlib.import_module("模块.核页")

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


底 = tempfile.mkdtemp(prefix="覆盖-")
段目录 = os.path.join(底, "2026-11-29", "10.00-11.00")
os.makedirs(段目录, exist_ok=True)

页头 = "2026-11-29 木木 10:00:00–11:00:00 · 会话 1a2b3c4d · 第 1 段"


def 一条(谁, 时分秒, 话):
    return "**%s [%s]**\n%s" % (谁, 时分秒, 话)


前因 = "前因：这一段是把暂存箱里的段按天并进主库，并完要清箱"
结果 = "结果：并进库这一步今天跑通了，清箱还是手工"
后续 = "后续：明天要把清箱也接到日审重建后面，别留半截"
md = "\n\n".join([页头, 一条("木木", "10:00:05", 前因), 一条("二夏", "10:01:00", 后续)]) + "\n"
open(os.path.join(段目录, "10.00-11.00-对话.md"), "w", encoding="utf-8", newline="\n").write(md)
for suf in ("-思考.md", "-接力.md"):
    open(os.path.join(段目录, "10.00-11.00" + suf), "w", encoding="utf-8", newline="\n").write("占位\n")

源 = [前因, 结果, 后续]
果 = 核页.覆盖(段目录, 原文=源)
核("覆盖-页条数", 果["页条"], 2)
核("覆盖-漏了中间那条", [x["原文"] for x in 果["漏"]], [结果])
核("覆盖-漏的那条记清了夹在谁和谁之间", 果["漏"][0]["夹在"], [前因, 后续])

果2 = 核页.覆盖(段目录, 原文=[前因, 后续])
核("覆盖-源里本来就没有那条就不算漏", 果2["漏"], [])

果3 = 核页.覆盖(段目录)
核("覆盖-没原文基准就只报注", (果3["漏"], "没有原文基准" in 果3["注"]), ([], True))

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
