# coding: utf-8
"""抽屉的考卷：说人话、定退码。等价于搬家前的 ``python v3\\抽屉.py --自检``。

为什么不在册里直接 ``--自检``：册只 return（不 print、不 sys.exit）是尺二钉死的规矩，
所以「打印 + 退码」这一层留在这儿；抽屉柜的真身和自检本身都在
``run\\共用\\册\\抽屉.py`` 里（``抽屉.自检()`` 回一份结论）。

跑法（不用给 PYTHONPATH，本文件在工地根，按文件路径取册）::

    $env:PYTHONIOENCODING='utf-8'
    python .dsh-switchman\\v3\\抽屉自检.py

退 0 = 全过；退 1 = 有哪条没响（逐条列在上面）。
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import run.共用.册.抽屉 as 抽屉  # noqa: E402  —— 2026-11-14 拆骨：直接走册，消取册 importlib 债

结 = 抽屉.自检()
for 行 in 结["错"]:
    print(行)
print("抽屉自检 共 %d 项：过 %d、不过 %d，退 %d"
      % (结["总"], 结["过"], 结["不过"], 结["退"]))
sys.exit(结["退"])
