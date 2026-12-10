# 2026-12-11 02:18 批掉刚落下的轴写入申请单，再原样重跑 land。
# 批文原话（木木 02:13，逐字）：见 原话 变量。
import io
import json
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(根, ".dsh-switchman", "v3", "run"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from 模块.写轴 import 轴本体  # noqa: E402

原话 = "对不话，你现在重新去把轴写一下吧。嗯，你可以去稍微看看那个对话页，好吧，去看看对话页，然后把轴重新写一下吧，好吧。"

话, 码 = 轴本体.申请("批", "A20261211-021452-834a", 原话, cwd=根)
print("[批]", 话, "码=", 码)

r = 轴本体.cmd_land(根, "3954db17", start_arg="00:48:17", why="补轴（木木 02:13 当场指示重写本段）")
print(json.dumps(r, ensure_ascii=False, indent=1)[:800])
