# -*- coding: utf-8 -*-
"""把 2026-11-29 下午做完、但清单上还没记的四笔记成 completed。"""
import io
import json
import os
import shutil
import time

_SW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
路 = os.path.join(_SW, "state", "任务清单.json")
现在 = "2026-11-29 17:30"

新条 = [
    {"内容": "索引重建两条腿收成一条：`共用\\册\\找相关.py` 的 `_check_index_fresh` 默认只报「旧了、"
             "重建只在日审做一次」，不再自己起后台子进程；人工要立刻建带 `DSH_ALLOW_REBUILD=1` 才真起。"
             "桩测两条路都验过（默认起 0 次、放行起 1 次）。备份 `backups\\找相关-收双路-20261129-1655.bak`。",
     "状态": "completed", "路径": "衔尾蛇 常驻 索引", "更新于": 现在},
    {"内容": "注入预算从「软记账」改成硬闸：`_块.加()` 越预算就截（末尾拼「…（截断）」）、余量不够整段丢，"
             "`截过`／`丢过` 两个计数进料，块尾如实报「截断几段、丢几段」，都是 0 就不添这句。"
             "测试 68 项全过；三条旧断言（超预算为真／块里有「超预算了」／记账字越界）换成更硬的三条，"
             "DECISION 写在 `模块\\注入\\测试.py` 里。备份 `backups\\注入-预算硬闸前-20261129.bak`。",
     "状态": "completed", "路径": "记忆检索 注入 预算", "更新于": 现在},
    {"内容": "注册口索引（宽口收的地基）：`run\\注册口索引.py`，扫注册的四副面孔（`记`／`记延迟`／`记位置`／"
             "循环登记）与三种消费证据（`调`／同名直调／只在测试里叫）。真树结果：注册名 110 个，"
             "有 `调` 消费 40、只有同名直调 41、一条证据都没有 29、悬空 0。"
             "自测 `run\\测试_注册口索引.py` 全过（造源码验判据 + 真树钉「工作件行们必须有消费」）。"
             "产物 `notes\\注册口索引-20261129.md` 与 `state\\注册口索引.json`。",
     "状态": "completed", "路径": "衔尾蛇 六环之外 归拢 宽口收", "更新于": 现在},
    {"内容": "写针单立了一道正门：`run\\记针单.py`。以前写一根针要现写一个一次性脚本（`run\\收轴-*.py`、"
             "`run\\收这段-*.py` 一堆），散件就是这么攒出来的。新门校验 天／段／格 形状、重了不加、`--干跑` 先看。",
     "状态": "completed", "路径": "衔尾蛇 常驻 针单", "更新于": 现在},
]

with io.open(路, encoding="utf-8") as f:
    账 = json.load(f)

戳 = time.strftime("%Y%m%d-%H%M%S")
备 = os.path.join(_SW, "backups", "任务清单-记完成前-%s.json" % 戳)
shutil.copy2(路, 备)

有 = {条.get("内容", "")[:20] for 条 in 账["条们"]}
加了 = 0
for 条 in 新条:
    if 条["内容"][:20] in 有:
        print("跳过（已有）：", 条["路径"])
        continue
    账["条们"].append(条)
    加了 += 1

账["更新于"] = 现在
计 = {}
for 条 in 账["条们"]:
    计[条["状态"]] = 计.get(条["状态"], 0) + 1
print("备份：", 备)
print("新增 %d 条；合计 %d 条：完成 %d / 在做 %d / 待办 %d"
      % (加了, len(账["条们"]), 计.get("completed", 0), 计.get("in_progress", 0), 计.get("pending", 0)))
if 加了:
    with io.open(路, "w", encoding="utf-8", newline="\n") as f:
        json.dump(账, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("已写回")
