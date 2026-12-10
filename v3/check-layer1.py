# -*- coding: utf-8 -*-
# DECISION: 一层封板用考卷锁，不靠人记 | when: 2026-11-07 | cause: 换刀那天四处私造 2-gram，谁也没发现
"""第一层（咀嚼层）封板考卷（门）：只验切词/切段/元数据，不连生产库、不写文件、不需要模型。

功能不在这份里：四条版本锁、切词正门、四处收口、小句四槽、建库端静态对账、已知边界，
全在 ``run\\模块\\量具\\__init__.py`` 的 ``封板(argv)``（2026-11-14 从这份整份搬进「模块」；
打印一句都没挪，顺序、措辞、退出码照旧）。这里只做两件事：收参数、把退出码带出去。

用法（跟搬进模块之前一字不差）：
    python check-layer1.py                    # 全对 → 0；任何一条不对 → 1
    python check-layer1.py -v                # 逐条打
    python check-layer1.py --with-db 库路径   # 顺带对一下库里 meta 的切词口径（只读）

封板数改了怎么办：不许偷改实现里的 FROZEN 让它变绿。
先读 封板-第一层.md 的「怎么重开」，重跑全部考卷并重定基线，再改那里。
"""
import sys

from 模块 import 量具

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass


def main(argv=None):
    """收参数（原样，不解析、不改名）→ 交给 量具.封板 → 回它的退出码。"""
    return 量具.封板(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
