# -*- coding: utf-8 -*-
"""注册（全审第 63 条第 3、4 条）：位置冲突要报、旧名链走到底且认环、单件导入失败不拖死清单。

不碰真注册表：整套存下、清空、用假模块登记，跑完原样放回。
跑法（工作区根下）：
  python .dsh-switchman\\run\\测试-注册-63.py
退 0 = 全过，退 1 = 有不过。
"""
import importlib.util
import os
import sys
import types

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "共用", "注册.py")
spec = importlib.util.spec_from_file_location("注册63", 脚本)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


def 抛(名, 函, 词):
    try:
        函()
    except Exception as e:  # noqa: BLE001
        含(名, "%s: %s" % (type(e).__name__, e), 词)
        return
    错.append("%s：没抛，应带「%s」" % (名, 词))


def 同一个():
    return "真身"


真 = tuple(dict(getattr(R, k)) for k in ("_表", "_签名", "_说明", "_位置", "_旧名", "_坏"))
try:
    for k in ("_表", "_签名", "_说明", "_位置", "_旧名", "_坏"):
        getattr(R, k).clear()

    # ── 三之一：位置不许跟已能调的名字撞 ───────────────────────────────
    R.记("能调名", 同一个, "已经能调")
    抛("能调的名字再记位置：报冲突", lambda: R.记位置("能调名", "某处"), "已经能调")
    R.记位置("没搬名", "甲处", "说明一")
    核("位置记上了", R._位置["没搬名"], "甲处")
    R.记位置("没搬名", "甲处", "说明二")
    核("同位置再记一次：说明更新", R._说明["没搬名"], "说明二")
    抛("同一个名字换位置：报冲突", lambda: R.记位置("没搬名", "乙处"), "冲突")
    核("冲突没把旧位置改掉", R._位置["没搬名"], "甲处")

    # ── 三之二：旧→中→新 走到底；成环认得出来 ──────────────────────────
    R.记("新名", 同一个, "真名")
    R.记旧名("中名", "新名")
    R.记旧名("旧名", "中名")
    核("旧→中→新：取得到真身", R.取("旧名") is 同一个, True)
    核("旧→中→新：有() 也认", R.有("旧名"), True)
    核("旧→中→新：签名跟着真名", R.签名("旧名"), R.签名("新名"))
    R.记旧名("甲", "乙")
    R.记旧名("乙", "甲")
    抛("旧名成环：取() 说清是环", lambda: R.取("甲"), "环")
    抛("旧名成环：有() 也不许硬走", lambda: R.有("甲"), "环")

    # ── 四：一个延迟件导入失败，清单照出，失败项标出来 ─────────────────
    假名 = "全审63假模块"
    假 = types.ModuleType(假名)
    假.f = 同一个
    sys.modules[假名] = 假
    R.记延迟("好名", 假名, "f", "装得上的")
    R.记延迟("坏名", "根本没这间63", "x", "装不上的")
    表 = R.清单()
    核("清单照样出（不是抛出去）", isinstance(表, dict), True)
    核("两个名字都在清单里", all(k in 表["能调"] for k in ("好名", "坏名")), True)
    核("好名正常：有签名、没有坏标记", ("坏" not in 表["能调"]["好名"],
                                    "(" in 表["能调"]["好名"]["要"]), (True, True))
    含("坏名标出来是哪一种错", 表["能调"]["坏名"].get("坏", ""), "ModuleNotFoundError")
    含("坏名还留着原来的说明", 表["能调"]["坏名"].get("说", ""), "装不上的")
finally:
    for k, v in zip(("_表", "_签名", "_说明", "_位置", "_旧名", "_坏"), 真):
        setattr(R, k, v)
    sys.modules.pop("全审63假模块", None)

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
