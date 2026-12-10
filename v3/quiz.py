# -*- coding: utf-8 -*-
# DECISION: 考卷默认走混检：字面不够硬才让语义上 | when: 2026-11-02 | cause: 现场逼的
"""记忆回归考卷（门）：固定题库 + 死判据 + 可重复跑分。

功能不在这份里：题库、三种引擎（py / db / 混）、反向题的 route 判法、跑分与逐条打印，
全在 ``run\\模块\\量具\\__init__.py`` 的 ``考卷(argv)``（2026-11-14 从这份整份搬进「模块」；
打印一句都没挪，顺序、措辞、退出码照旧）。这里只做两件事：收参数、把退出码带出去。

判据不考「答得像不像」，只考「该想起来的那段，在不在取回来的前 N 条里」。
每条题给一组关键词，取回来的段原文里必须命中至少一个；命不中就判漏。
另有一条反向题：跟记忆无关的问题必须安静（不许硬凑）。

用法（跟搬进模块之前一字不差；老版就是手认 argv，没有 argparse）：
      python quiz.py            # 跑全部
      python quiz.py -v         # 带出每条的命中位置
      python quiz.py --限 8     # 只看前 8 段
"""
import sys

from 模块 import 量具

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main(argv=None):
    """收参数（原样，不解析、不改名）→ 交给 量具.考卷 → 回它的退出码。"""
    return 量具.考卷(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
