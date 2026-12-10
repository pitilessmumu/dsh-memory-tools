# coding: utf-8
"""对账（门）：拉开抽屉数一遍——柜里几根针，格目录里就该有几个标签。

木木 2026-11-15 13:06 的原话：一格挂几根针，那格目录里就该有几个标签；拉开抽屉数文件，
就是最准的验法。这是日审的第二件（晃抽屉），也是体检那一步。

功能不在这份里：期望标签怎么算、缺／多／坏怎么分，全在 ``run\\模块\\对账``（册\\生成.拼清单
算期望，盘上数文件比一比）。这里只做三件事：收参数、说人话、定退码。

usage（不用给 PYTHONPATH，本文件在工地根）::

    python .dsh-switchman\\v3\\对账.py
    python .dsh-switchman\\v3\\对账.py --天 2026-11-04 --天 2026-11-15
    python .dsh-switchman\\v3\\对账.py --json > state\\对账.json

退 0 = 平（缺、多、坏都是 0）；退 3 = 有缺／多／坏；退 1 = 跑不动（柜读不了）。
"""
import argparse
import json
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from run.模块 import 对账 as _对账  # noqa: E402  —— 门在 v3 根，按包名取真身


def 主(参数):
    p = argparse.ArgumentParser(add_help=True, description="拉开抽屉数一遍：针数 vs 标签数")
    p.add_argument("--天", action="append", default=None, help="只对这几天（可给多次），不给就是全柜")
    p.add_argument("--根", default=None, help="抽屉树根，默认登记表那份")
    p.add_argument("--柜", default=None, help="账本路径，默认 state\\抽屉柜.json")
    p.add_argument("--前", type=int, default=10, help="每类最多列几个（默认 10）")
    p.add_argument("--json", action="store_true", help="只吐 JSON，不说人话")
    参 = p.parse_args(参数)

    try:
        果 = _对账.算(根=参.根, 天们=参.天)
    except Exception as exc:  # noqa: BLE001 —— 柜读不到、天写错，都得说人话而不是抛栈
        print("对账跑不动：%s: %s" % (type(exc).__name__, exc))
        return 1

    if 参.json:
        print(json.dumps(果, ensure_ascii=False, indent=1))
    else:
        for 行 in _对账.话(果, 前几个=参.前):
            print(行)

    坏 = len(果["缺"]) + len(果["多"]) + len(果["坏"])
    return 3 if 坏 else 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
