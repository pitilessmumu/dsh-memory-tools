# coding: utf-8
"""扩问两处回归（2026-12-03 全审第 45 轮点名）。

一、说法表缓存要随文件变化失效：表一开始不在、读失败，也不能把空表留在进程里；
    补了表、改了表，同一进程下一次就要读到，而且改了内容要重读。
二、错字只换那个词：q.replace 的整句全文替换会把别的词里夹着的同样几个字也改掉；
    别叫法也不许直接回裸名——题面的日期、次数要留在备用问法里。

只造临时文件，不读写真库、不加载模型。跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_扩问.py
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

这里 = __file__
run根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(这里))))
sys.path.insert(0, run根)

from 共用.册 import 扩问  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


# ── 一、缓存随文件变化失效 ─────────────────────────────────────────────
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    表 = d / "说法对照表.tsv"
    原cache = 扩问._说法cache
    try:
        with patch.object(扩问.路径, "词表", return_value=d / "词表.txt"):
            扩问._说法cache = None
            核("说法表-文件不在先回空", 扩问._说法(), [])
            表.write_text("mysl\tMySQL\t错字\n", encoding="utf-8")
            核("说法表-补上表后同一进程能读到",
               扩问._说法(), [("mysl", "MySQL", "错字")])
            表.write_text("质谱\t智谱\t口音\n", encoding="utf-8")
            核("说法表-表改了内容要重读",
               扩问._说法(), [("质谱", "智谱", "口音")])
            表.unlink()
            核("说法表-表被删掉回空（不拿旧表凑数）", 扩问._说法(), [])
    finally:
        扩问._说法cache = 原cache

# ── 二、换说法只换那个词，题面条件留着 ─────────────────────────────────
_假表 = [("质谱", "智谱", "口音"),
         ("桥", "单次启动上限 20 条", "别叫法"),
         ("mysl", "MySQL", "错字")]
原说法 = 扩问._说法
try:
    扩问._说法 = lambda: list(_假表)
    核("换说法-错字只换那个词、日期次数都在",
      扩问.说法备选("2026-11-30 那天 mysl 崩了几次"),
      ["2026-11-30 那天 MySQL 崩了几次"])
    核("换说法-错字夹在别的词里不动它",
      扩问.说法备选("质谱仪怎么用"), [])
    核("换说法-别叫法把名字换进原句、条件不丢",
      扩问.说法备选("11-30 那天，桥，压不住了，问了几次"),
      ["11-30 那天，单次启动上限 20 条，压不住了，问了几次"])
    核("换说法-别叫法反方向也保留后半句",
      扩问.说法备选("单次启动上限 20 条 昨天 几次"),
      ["桥 昨天 几次"])
finally:
    扩问._说法 = 原说法

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
