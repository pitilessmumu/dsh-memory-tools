# coding: utf-8
"""引用悬空的回归：`run\\` 前缀要先剥掉再查根（2026-12-03 全审第 4 条）。

原来查根时原样拿 `run\\…` 去拼，带前缀的引用在只有「现役 run」这一根时永远判悬空；
剥掉前缀后按同一批根再试一遍才算在。反例也要守住：剥完仍找不到的仍是悬空，
不能因为剥前缀把不存在的件豁免掉。

只造临时目录，不读真记忆正本、不落盘。跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_引用悬空.py
"""
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 引用悬空  # noqa: E402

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
try:
    根 = Path(临时.name)
    (根 / "run" / "共用" / "册").mkdir(parents=True)
    (根 / "run" / "共用" / "册" / "存储.py").write_text("x\n", encoding="utf-8")
    下架 = 根 / "下架区"

    核("带 run\\ 前缀的现役件判「在」",
       引用悬空._判(r"run\共用\册\存储.py", [根], 下架, ".dsh-switchman"), ("在", ""))
    核("剥完前缀仍不存在的仍是悬空",
       引用悬空._判(r"run\共用\册\没有这个.py", [根], 下架, ".dsh-switchman"), ("悬空", ""))
    核("不带前缀的现役件照旧判「在」",
       引用悬空._判(r"共用\册\存储.py", [根 / "run"], 下架, ".dsh-switchman"), ("在", ""))
finally:
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
