# 2026-12-11 02:24 箱 L 格里那行是程序自己加的尾巴在比（1419 vs 1443），我写的行永远对不上。
# 做法：先清空这一格（内容在工作稿里还在，不会丢），再让 land 自己把这格写出来。
import io
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(根, ".dsh-switchman", "v3", "run"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from 模块.写轴.内部 import 箱 as 箱模  # noqa: E402
from 模块.写轴 import 轴本体  # noqa: E402

print("清箱前：", 箱模.查(根, "2026-12-11", "L"))
try:
    print("清箱：", 箱模.清箱(根, "2026-12-11", "L"))
except Exception as e:  # noqa: BLE001
    print("清箱没成：", e)

r = 轴本体.cmd_land(根, "3954db17", start_arg="00:48:17", why="补轴（木木 02:13 当场指示重写本段）")
print("land 码 =", r if isinstance(r, int) else r)
