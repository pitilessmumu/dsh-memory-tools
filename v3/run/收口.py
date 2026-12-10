# -*- coding: utf-8 -*-
"""收口（门）：只收参数、说人话、给退码；实现全在 ``run\\模块\\收口``。

口径照 ``.dsh-switchman\\work\\收口判据-20261113.md``：闸 = 归并版四把 ＋ 三条门口
（查索引／备用金／点头页自检）。这一间一条判据都不跑，只 spawn 那四件、搬她们自己的结论。

    python 收口.py                # 整趟闸（真跑，一件一件起子进程）
    python 收口.py --只 四把       # 只跑一件（四把 / 查索引 / 备用金 / 点头页自检）
    python 收口.py --help         # 这份说明

退出码：0 全绿；3 有红；1 有件跑崩；2 用法错。
"""
import sys

try:
    from 模块 import 收口 as 件
except ImportError as e:                      # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("收口：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 —— 老 python 或已换流，都不该连累这一趟
    pass


def 主(argv):
    """一句话派活：认识的给退码，不认识的说清用法。"""
    参 = [str(x) for x in argv]
    if 参 and 参[0] in ("--help", "-h", "help"):
        print(件.用法)
        return 0
    结 = 件.收口(参)
    for 行 in 结.get("话") or []:
        print(行)
    return int(结.get("码") or 0)


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
