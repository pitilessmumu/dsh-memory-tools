# coding: utf-8
"""路径册回归：自动重建三样的默认路径只在一处算（2026-12-03 全审第 4 条）。

原来 自动重建账() 走 实验室()（ERXIA_LAB 优先），_底下()／从() 却走裸 沙箱()：
一设 ERXIA_LAB，同一个「自动重建账」就分成两处。现在三样（锁／账／日志）的默认基准
只认 _底下() 那一处，自动重建三件和 从(None, …) 必须落在同一条路径上。

只算路径，不建目录、不写任何账。
跑法（工作区根下）：
  $env:PYTHONPATH="<工作区>\\.dsh-switchman\\v3\\run;.dsh-switchman\\v3"
  $env:PYTHONIOENCODING="utf-8"
  python .dsh-switchman\\v3\\run\\共用\\册\\测试_路径.py
"""
import os
import sys
import tempfile
from pathlib import Path

from 共用.册 import 路径

错 = []
过 = [0]


def 核(名, 得, 该):
    if 得 == 该:
        过[0] += 1
    else:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))


三样 = ("自动重建锁", "自动重建账", "自动重建日志")
原环境 = os.environ.get("ERXIA_LAB")
临时 = tempfile.mkdtemp(prefix="路径-全审60-")
try:
    # ── 一、没设 ERXIA_LAB：默认就是沙箱 state
    os.environ.pop("ERXIA_LAB", None)
    for 名 in 三样:
        应 = 路径.沙箱() / 路径.登记[名]
        核("默认-%s 走沙箱" % 名, getattr(路径, 名)(), 应)
        核("默认-%s 与 从(None) 同路" % 名, 路径.从(None, 名), 应)

    # ── 二、设了 ERXIA_LAB：三件和 从(None) 全跟实验室走，不许再落回沙箱
    os.environ["ERXIA_LAB"] = 临时
    for 名 in 三样:
        应 = Path(临时) / 路径.登记[名]
        核("LAB-%s 走实验室" % 名, getattr(路径, 名)(), 应)
        核("LAB-%s 与 从(None) 同路" % 名, 路径.从(None, 名), 应)

    # ── 三、显式给根：照旧按那棵临时根换道（验件要用）
    for 名 in 三样:
        应 = Path(临时) / 路径.登记["场地"] / 路径.登记["沙箱"] / 路径.登记[名]
        核("根-%s 按显式根算" % 名, 路径.从(临时, 名), 应)
finally:
    if 原环境 is None:
        os.environ.pop("ERXIA_LAB", None)
    else:
        os.environ["ERXIA_LAB"] = 原环境

总 = 过[0] + len(错)
print("路径测试 共 %d 项：过 %d、不过 %d，退 %d" % (总, 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
print("合计：过 %d 败 %d" % (过[0], len(错)))
sys.exit(1 if 错 else 0)
