# 2026-12-11 02:20 箱子 L 格躺的是旧那行（1528 字垃圾），land 的箱子闸因此拒。
# 做法：先把旧格备份到 E:\1home\backups\，再用工作稿里的新行覆盖这一格，然后原样重跑 land。
import io
import json
import os
import shutil
import sys
import time

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(根, ".dsh-switchman", "v3", "run"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

轴稿 = os.path.join(根, ".dsh-switchman", "axis-work", "segments", "2026-12-11.md")
行们 = [l for l in io.open(轴稿, encoding="utf-8").read().splitlines() if l.startswith("- L 00:48:17")]
if len(行们) != 1:
    raise SystemExit("工作稿里对不上（找到 %d 行），停手" % len(行们))
新行 = 行们[0].strip()

格 = os.path.join(根, ".dsh-switchman", "箱", "2026-12-11-L", "轴.md")
旧 = io.open(格, encoding="utf-8").read()

备 = os.path.join(r"E:\1home\backups", "箱2026-12-11-L-轴-%s.md" % time.strftime("%Y%m%d-%H%M%S"))
try:
    os.makedirs(os.path.dirname(备), exist_ok=True)
    shutil.copy2(格, 备)
    print("旧格已备份：", 备)
except Exception as e:  # noqa: BLE001
    raise SystemExit("备份没成（%s），不覆盖，停手" % e)

io.open(格, "w", encoding="utf-8", newline="\n").write(新行 + "\n")
print("箱子 L 格已换成新行：%s → %s 字" % (len(旧), len(新行)))

from 模块.写轴 import 轴本体  # noqa: E402

r = 轴本体.cmd_land(根, "3954db17", start_arg="00:48:17", why="补轴（木木 02:13 当场指示重写本段）")
print(json.dumps(r, ensure_ascii=False, indent=1)[:600] if not isinstance(r, int) else r)
