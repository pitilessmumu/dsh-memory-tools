# 一次性小跑：把本段（3954db17 13:42 起）落进正本轴。跑完即弃。
import io, json, os, sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(根, ".dsh-switchman", "v3", "run"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from 模块.写轴 import 轴本体

起 = sys.argv[1] if len(sys.argv) > 1 else "13:42:23"
会话 = sys.argv[2] if len(sys.argv) > 2 else "3954db17"

r = 轴本体.cmd_land(根, 会话, start_arg=起, why="补轴")
print(json.dumps(r, ensure_ascii=False, indent=1))
