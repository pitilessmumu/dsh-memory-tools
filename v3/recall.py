# -*- coding: utf-8 -*-
"""记忆检索（门）：一个问题 → 先落「事」→ 再落「段」，带锚点，可回钻原文。

功能不在这份里：切词打分、idf、门槛、排序、回钻、json 全在 ``run\\模块\\检索\\__init__.py``
（2026-11-14 从这份整份搬进「模块」；idf 打分、阈值、排序键一字没改）。这里只做三件事：
收参数、调 ``main``、把退出码原样带出去。打印一句都没挪——顺序、措辞、stdout 还是 stderr，
全跟原来一样。

用法（跟搬进模块之前一字不差）：
  python recall.py "上次那个钩子收不到是怎么回事"
  python recall.py "改钩子" --段 4 --宽 300
  python recall.py --钻 d1744eaa-036-d1744eaa-050 --宽 600   # 回钻整段原文
  python recall.py "桥" --类型 木木                            # 只看木木说的话

老调用方（比如 quiz 的 run_one）还是 ``import recall`` 之后 ``recall.main()``：这条也留着，
参数照旧从 ``sys.argv`` 取（argparse 仍是 parse_known_args）。
"""
import sys

from 模块 import 检索

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main(argv=None):
    """把参数原样交给 检索.main，回它的退出码。"""
    return 检索.main(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
