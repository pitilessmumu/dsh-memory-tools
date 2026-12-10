# -*- coding: utf-8 -*-
"""归并版四把／注册 第 62 步：延迟名按真实实现聚合，占位不许冒充。

不碰真注册表：先整套存下、清空、用假模块登记，跑完原样放回；
归并那把尺走壳子子进程跑，只核对「清单重名」与别名结论，不碰任何数据。
跑法（工作区根下）：
  python .dsh-switchman\\run\\测试-归并与注册-62.py
退 0 = 全过，退 1 = 有不过。
"""
import os
import subprocess
import sys
import types

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
壳 = os.path.join(根, ".dsh-switchman", "v3", "run", "共用", "工具柜", "壳.py")

from 共用 import 注册 as R  # noqa: E402

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


真 = (dict(R._表), dict(R._签名), dict(R._说明), dict(R._位置), dict(R._旧名))
try:
    R._表.clear()
    R._签名.clear()
    R._说明.clear()
    R._位置.clear()
    R._旧名.clear()

    假名 = "全审62假实现"
    假 = types.ModuleType(假名)

    def 同一个实现():
        return "真身"

    def 另一个实现():
        return "另一个真身"

    假.f = 同一个实现
    假.g = 同一个实现          # 同实现的另一个属性名
    假.h = 另一个实现
    sys.modules[假名] = 假

    R.记延迟("甲名", 假名, "f", "假实现")
    R.记延迟("乙名", 假名, "g", "假实现")
    R.记延迟("丙名", 假名, "h", "另一个假实现")

    核("登记后三个名字都还是占位", [type(R._表[k]).__name__ for k in ("甲名", "乙名", "丙名")],
       ["待装", "待装", "待装"])
    核("两个同实现的占位是不同的实例（旧聚合就漏在这）",
       id(R._表["甲名"]) != id(R._表["乙名"]), True)
    核("实现() 把占位解析成真身",
       (R.实现("甲名") is 同一个实现, R.实现("乙名") is 同一个实现,
        R.实现("丙名") is 另一个实现), (True, True, True))
    核("别名组() 按真实实现聚合，不按占位实例",
       [tuple(g) for g in R.别名组()], [("乙名", "甲名")])
    核("聚合之后再问清单也不变", [tuple(g) for g in R.别名组()], [("乙名", "甲名")])

    # 一个真的、一个延迟的，指向同一实现，也要聚在一起。
    R.记("丁名", 同一个实现, "真登记")
    核("真登记 + 延迟登记同一实现也聚合",
       [tuple(g) for g in R.别名组()], [("丁名", "乙名", "甲名")])
finally:
    R._表, R._签名, R._说明, R._位置, R._旧名 = 真
    sys.modules.pop("全审62假实现", None)

# ── 尺一真跑：清单重名 0，且没有「一个东西顶着两个名字」的结论 ─────────────
环境 = dict(os.environ)
环境["PYTHONPATH"] = ";".join([os.path.join(根, ".dsh-switchman", "v3", "run", "模块"),
                              os.path.join(根, ".dsh-switchman", "v3", "run"),
                              os.path.join(根, ".dsh-switchman", "v3")])
环境["PYTHONIOENCODING"] = "utf-8"
r = subprocess.run([sys.executable, 壳, "归并版四把.py"], cwd=根,
                   capture_output=True, text=True, encoding="utf-8",
                   errors="replace", env=环境, timeout=300)
出 = (r.stdout or "") + (r.stderr or "")
含("尺一实跑：清单重名 0", 出, "清单重名：0")
核("尺一实跑：没有别名结论", "一个东西顶着两个名字" in 出, False)

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
