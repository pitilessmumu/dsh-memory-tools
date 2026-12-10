# coding: utf-8
"""只读预演：I / E 两行按页头抄起止会变成什么样（一个字都不写盘）。

走 模块\写轴 里「抄页起止」用的同一批函数（_找页 / _认抄行 / _换起止 / 验金字塔），
先看认到哪一行、会换出什么、位置守卫许不许。
段号是这两行现在唯一的硬键（起已经被估歪了，精确起认不到）。
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "v3", "run")))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import 共用
from 模块 import 写轴

天 = "2026-11-21"
会话 = "aef2fa70"
TZ = datetime.timezone(datetime.timedelta(hours=8))

根 = 写轴._轴根(None)
路, 存在, 轴行, _债 = 写轴._读天轴(天, 根)
print("轴：%s（存在=%s，%d 行）" % (路, 存在, len(轴行)))

for 标签, hm, 号 in (("E", "08:21:14", "E"), ("I", "12:14:55", "I")):
    起刻 = datetime.datetime.strptime("%s %s" % (天, hm), "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
    起秒 = int(起刻.timestamp())
    页, 页话 = 写轴._找页(天, 起秒, 会话, 根=None, 重键=set())
    print("\n[%s] 页=%s 话=%s" % (标签, 页 and 页.get("起") + "-" + 页.get("止"), 页话))
    i, 旧, 认法 = 写轴._认抄行(轴行, 起秒, 会话, 号)
    print("  认行：i=%d 认法=%s" % (i, 认法))
    if i < 0 or not 页:
        continue
    print("  旧行：%s" % 旧[:80])
    新 = 写轴._换起止(旧, 页["起刻"], 页["止刻"], 天)
    print("  新行：%s" % (新[:80] if 新 else "（换不出来）"))
    print("  起止：%s-%s → %s-%s" % (写轴._行起(旧), 写轴._行止(旧), 写轴._行起(新), 写轴._行止(新)))
    print("  号不变：%s 正文不变：%s" % (写轴._读号(旧) == 写轴._读号(新), 写轴._正文(旧) == 写轴._正文(新)))
    试 = list(轴行)
    试[i] = 新
    try:
        许, 门后, 门因 = 共用.调("验金字塔", 试, None, 天)
    except Exception as e:  # noqa: BLE001
        许, 门后, 门因 = False, 试, ["验金字塔没跑通 %s: %s" % (type(e).__name__, e)]
    print("  位置守卫：许=%s 门后是否原样=%s 因=%s" % (许, list(门后) == 试, 门因))
