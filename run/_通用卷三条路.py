# -*- coding: utf-8 -*-
"""通用卷四道，三条路各走一遍，看哪条能把它叫回来（只记落点，不判分）。"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.getcwd(), ".dsh-switchman", "v3", "run"))
sys.path.insert(0, os.path.join(os.getcwd(), ".dsh-switchman", "v3", "run", "模块"))
from 模块.量具 import _锚表, _限时  # noqa: E402
from 共用.册 import 找相关, 定位, 时间片, 咀嚼  # noqa: E402

题们 = [
    ("①任务清单蓝色", "任务清单跟我 deepseek 上面那个蓝色能点开的任务清单是一个东西吗", "2f86d109-031"),
    ("②智普输出慢", "智普的输出怎么这么慢 这个情况是不是以前发生过 我们说过该法", "aef2fa70-1344"),
    ("③中文结构", "我记得我们聊过中文结构的 当时我记得我们还聊过不知一次的来者 你还记得吗", "aef2fa70-2642"),
    ("④桌宠融合", "我记得我们聊过要将悬浮球和桌面宠物融合 做一个我们自己的桌宠 我们写过这方面的代码和方案吗", "2f86d109-046"),
]

锚表 = _锚表()
目标页 = {a: 锚表.get(a) for _, _, a in 题们}

for 名, q, 锚 in 题们:
    页 = 目标页[锚]
    print("=" * 60)
    print("%s\n  目标：%s  %s" % (名, 锚, 页), flush=True)
    嚼 = _限时(lambda: 咀嚼.嚼(q), 20) or {}
    t = time.time()
    try:
        r1 = _限时(lambda: 定位.route(q, 嚼过=嚼), 60) or {}
        # cells 是锚字符串的列表（不是字典），2026-11-17 03:31 查出来：原来这儿按字典取，
        # ④ 那条会崩 AttributeError，把「抽屉其实认到了第 6 格」显示成「崩」。
        cs = [c if isinstance(c, str) else (c or {}).get("anchor") for c in (r1.get("cells") or [])]
        中 = any(锚表.get(c) == 页 for c in cs)
        print("  抽屉 route=%s 格=%s 页对上=%s %.0fs" % (r1.get("route"), cs[:3], 中, time.time() - t), flush=True)
    except Exception as e:
        print("  抽屉 崩 %s" % type(e).__name__, flush=True)
    t = time.time()
    try:
        r2 = _限时(lambda: 时间片.piece(q, 嚼过=嚼), 40) or {}
        天们 = list(r2.get("dates") or [])
        段们 = [s.get("anchor") for s in (r2.get("segs") or [])]
        中 = (页 or "")[:10] in 天们 or any(锚表.get(a) == 页 for a in 段们)
        print("  时间轴 dates=%s 段=%d 对上=%s %.0fs" % (天们[:2], len(段们), 中, time.time() - t), flush=True)
    except Exception as e:
        print("  时间轴 崩 %s" % type(e).__name__, flush=True)
    t = time.time()
    try:
        r3 = _限时(lambda: 找相关.search(q, k=8), 150) or {}
        段们 = [s.get("anchor") for s in (r3.get("segs") or [])]
        中 = 锚 in 段们 or any(锚表.get(a) == 页 for a in 段们)
        print("  全量 route=%s 段=%d 对上=%s %.0fs" % (r3.get("route"), len(段们), 中, time.time() - t), flush=True)
    except Exception as e:
        print("  全量 崩 %s" % type(e).__name__, flush=True)
