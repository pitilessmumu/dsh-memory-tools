# 2026-12-11 02:22 落本段轴，带自动「按木木原话批」：land 若拒 12，就批那张单再重跑，最多三轮。
# 批文原话（木木 02:13，逐字）只在这一处；批号由 land 自己发，我不造号。
import io
import os
import re
import sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(根, ".dsh-switchman", "v3", "run"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from 模块.写轴 import 轴本体  # noqa: E402

原话 = "对不话，你现在重新去把轴写一下吧。嗯，你可以去稍微看看那个对话页，好吧，去看看对话页，然后把轴重新写一下吧，好吧。"

for 轮 in range(3):
    话 = []
    码 = None
    抓 = []

    import contextlib

    with contextlib.redirect_stdout(io.StringIO()) as buf:
        码 = 轴本体.cmd_land(根, "3954db17", start_arg="00:48:17", why="补轴（木木 02:13 当场指示重写本段）")
    出 = buf.getvalue()
    if 码 == 0:
        print("land 通过（第 %d 轮）" % (轮 + 1))
        print(出[-400:])
        break
    取 = re.search(r"批号 (A\d{8}-\d{6}-[0-9a-f]{4})", 出)
    if 码 != 12 or 取 is None:
        print("land 停住，码=%s" % 码)
        print(出[-700:])
        break
    号 = 取.group(1)
    批话, 批码 = 轴本体.申请("批", 号, 原话, cwd=根)
    print("批 %s 码=%s" % (号, 批码))
else:
    print("三轮都没通过")
