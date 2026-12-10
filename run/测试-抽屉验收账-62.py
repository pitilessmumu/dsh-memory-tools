# -*- coding: utf-8 -*-
"""抽屉验收／抽屉账 第 62 步：验收/夹具路径不许创建真日审账，缺账就按缺账报。

全程用 tempfile 路径，不碰生产 state：
  · 日审结账 默认只读：缺账不建、有账才读；
  · 只有真要写（记日审 / 建账=True）才立空账；
  · 默认验收整趟跑下来，日审账仍然不在（并且把「不在」印出来）。
跑法（工作区根下）：
  python .dsh-switchman\\run\\测试-抽屉验收账-62.py
退 0 = 全过，退 1 = 有不过。
"""
import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from 共用.册 import 抽屉  # noqa: E402

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


夹 = tempfile.mkdtemp(prefix="抽屉验收账-62-")
try:
    # ── 1. 默认结账：缺账只报，不建 ─────────────────────────────────────
    缺 = os.path.join(夹, "日审-缺.json")
    结 = 抽屉.日审结账(path=缺, 现在=datetime(2026, 12, 3, 8, 0, 0))
    核("默认结账：缺账不落盘", os.path.isfile(缺), False)
    核("默认结账：说清没账", 结["有账"], False)
    核("默认结账：没账算该审了、退 3", (结["该审了"], 结["退出码"]), (True, 3))
    含("默认结账：话里是「从没审过」", 结["话"], "从没审过")

    # ── 2. 真要写才建：建账=True 与 记日审 两条写路口 ───────────────────
    建 = os.path.join(夹, "日审-建.json")
    结建 = 抽屉.日审结账(path=建, 现在=datetime(2026, 12, 3, 8, 0, 0), 建账=True)
    核("建账=True：立了空账", os.path.isfile(建), True)
    核("建账=True：空账不写死日期", 抽屉.读日审(建)["上次审"], None)
    核("建账=True：有账", 结建["有账"], True)

    记 = os.path.join(夹, "日审-记.json")
    抽屉.记日审([], "绿", 何时=datetime(2026, 12, 3, 8, 0, 0), path=记,
              账本=os.path.join(夹, "没有这本账本.md"))
    核("记日审：真写路口仍然会建账", os.path.isfile(记), True)
    核("记日审：账里记了上次审", 抽屉.读日审(记)["上次审"] is not None, True)

    # ── 3. 默认验收整趟：日审账缺着，跑完仍然不在，并且报出来 ───────────
    验收脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "共用", "工具柜", "抽屉验收.py")
    spec = importlib.util.spec_from_file_location("抽屉验收62", 验收脚本)
    验收 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(验收)

    验收缺 = os.path.join(夹, "验收-日审.json")
    真路径 = 验收.抽屉.日审路径
    验收.抽屉.日审路径 = lambda: 验收缺
    try:
        缓 = io.StringIO()
        with contextlib.redirect_stdout(缓):
            try:
                码 = 验收.main([])
            except SystemExit as e:
                码 = e.code
        文 = 缓.getvalue()
    finally:
        验收.抽屉.日审路径 = 真路径
    核("默认验收：跑完没建日审账", os.path.isfile(验收缺), False)
    核("默认验收：没账退 3", 码, 3)
    含("默认验收：说明日审账不在（没建）", 文, "日审账：不在（没建")
finally:
    shutil.rmtree(夹, ignore_errors=True)

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
