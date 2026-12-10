# -*- coding: utf-8 -*-
"""建库（门）：把语料和轴正本建成 SQLite 索引库（库只当索引，正文还在 origin\\corpus 里）。

功能不在这份里：收料、收轴行、挂坐标、建表、写 meta、试查、报数都在「模块\\建库」
那一间（``run\\模块\\建库\\__init__.py``）。这里只做三件事：收参数、调 ``取("建库")``、
把退出码原样带出去。打印一句都没挪——顺序、措辞、stdout 还是 stderr，全跟原来一样。

用法（跟搬进模块之前一字不差；老版没有 argparse，认的就是这几个开关在不在）：
    python db-build.py            # 只读，不建库（2026-11-08 收口）
    python db-build.py --重建     # 全量重建（先删后建；由 rebuild-index.py 调用）
    python db-build.py --看家底   # 只报数，不建
"""
import os
import sys

# 入口自举（木木 2026-11-14 01:01 放行的两处之一）：门自己把 run 摆进 sys.path。
# 老版从 `from run.共用.册 import 切词` 起手，那条路会把「共用」装两份（run.共用 和顶层
# 共用），落针在共用里 import 共用 时就撞成 partially initialized——旧门因此起不来。
# 现在先装顶层 共用（跟 main.py 同一条路），同一份 __init__ 只走一遍。
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "run"))

from 共用 import 取  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def 主(argv):
    """收参数（原样，不解析、不改名）→ 交给 建库.跑 → 回它的退出码。"""
    return 取("建库")(list(argv))


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
