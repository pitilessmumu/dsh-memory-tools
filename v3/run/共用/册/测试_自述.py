# coding: utf-8
"""自述模块的桩测：自述句表形状不对时，读取端不许静默当零，要带告警。

跑法（工作区根下）：
  $env:PYTHONPATH="<工作区>\\.dsh-switchman\\v3\\run"
  $env:PYTHONIOENCODING="utf-8"
  python -B .dsh-switchman\\v3\\run\\共用\\册\\测试_自述.py

只造临时 selfdesc.json，不碰真库、真自述表、state。
钉的是 2026-12-03 全审 58 批第 2 条：生成端（派生件._读自述）拒写的坏形状，
读取端（自述._load）以前静默回空表、告警为空；现在必须报出来，坏值也不许当 0 分混过去。
"""
import atexit
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from 共用.册 import 自述
from 共用.册 import 派生件

底们 = []
错 = []
过 = [0]


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 新根(名):
    路 = tempfile.mkdtemp(prefix="自述-测-" + 名 + "-")
    底们.append(路)
    return 路


_原路径 = 自述._自述表路径


def 指(p):
    """把读取端指到临时表；清掉 mtime 缓存，保证每次都真读。"""
    自述._cache = {"mtime": None, "map": {}}
    自述._自述表路径 = lambda: str(p)


def 写(p, 文):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(文)


def 有告警(表, 片段):
    return any(片段 in x for x in (getattr(表, "warn", None) or []))


# ---------------------------------------------------------------- a. 顶层不是对象
# 生成端（派生件._读自述）本来就不许写这种表；读取端以前把它换成 {}，warn 是空的。
根 = 新根("顶层数组")
p = os.path.join(根, "selfdesc.json")
写(p, "[]\n")
指(p)
m = 自述._load()
核("顶层数组-零条", len(m), 0)
核("顶层数组-告警说顶层不是对象", 有告警(m, "顶层不是对象"), True)
s = 自述.scores("问一句", [])
核("顶层数组-scores也带告警", 有告警(s, "顶层不是对象"), True)
核("顶层数组-scores照旧回空分", list(s), [])
旧, 问 = 派生件._读自述(Path(p))
核("顶层数组-生成端仍拒写", 旧 is None, True)
核("顶层数组-生成端说得出理由", any("顶层不是对象" in x for x in 问), True)

# ---------------------------------------------------------------- b. 有值不是字符串
# 生成端拒写；读取端不许把它当 0 分：该剔的剔、该报的报，好值还得留下。
根 = 新根("坏值")
p = os.path.join(根, "selfdesc.json")
写(p, json.dumps({"a-001": 1, "b-002": "这是一句正常的自述"}, ensure_ascii=False) + "\n")
指(p)
m = 自述._load()
核("坏值-只留字符串值", sorted(m), ["b-002"])
核("坏值-告警说不是字符串", 有告警(m, "不是字符串"), True)
核("坏值-count只数好的", 自述.count(), 1)
s = 自述.scores("问一句", ["a-001"])
核("坏值-坏锚不给分", list(s), [0.0])
核("坏值-scores带告警", 有告警(s, "不是字符串"), True)
旧, 问 = 派生件._读自述(Path(p))
核("坏值-生成端仍拒写", 旧 is None, True)
核("坏值-生成端说得出理由", any("不是字符串" in x for x in 问), True)

# ---------------------------------------------------------------- c. 正常表：不许平白多告警
根 = 新根("正常")
p = os.path.join(根, "selfdesc.json")
写(p, json.dumps({"a-001": "这是一句正常的自述"}, ensure_ascii=False) + "\n")
指(p)
m = 自述._load()
核("正常-读出一条", len(m), 1)
核("正常-没有告警", list(getattr(m, "warn", None) or []), [])
核("正常-取值", m.get("a-001"), "这是一句正常的自述")

# ---------------------------------------------------------------- d. 读坏了：照旧要报（别把老告警弄丢）
根 = 新根("坏JSON")
p = os.path.join(根, "selfdesc.json")
写(p, "{\n")
指(p)
m = 自述._load()
核("坏JSON-零条", len(m), 0)
核("坏JSON-告警说读坏了", 有告警(m, "读坏了"), True)


# ---------------------------------------------------------------- 收尾
def _清场():
    自述._自述表路径 = _原路径
    自述._cache = {"mtime": None, "map": {}}
    for p in 底们:
        shutil.rmtree(p, ignore_errors=True)


atexit.register(_清场)

总 = 过[0] + len(错)
print("自述测试 共 %d 项：过 %d、不过 %d，退 %d"
      % (总, 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
print("合计：过 %d 败 %d" % (过[0], len(错)))
sys.exit(1 if 错 else 0)
