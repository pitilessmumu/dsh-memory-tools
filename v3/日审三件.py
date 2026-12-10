# coding: utf-8
"""日审三件（门）：审今天落的针＋今天新开的格、晃抽屉、清垒——三件齐了才算审完。

木木 2026-11-15 13:08 的原话：日审是我们抽屉的最终兜底——既要看里边东西对不对，
顺带晃晃抽屉看里边东西到底有没有，其三就是解决垒这个问题。

2026-11-23 19:18 木木改口径：日审只审当天。清单由 ``抽屉.日审清单()`` 给出——今天落
的针＋今天新开的格；程序**不挑针、不判绿红**，只把清单摆出来、记账时原样写进新结构。

功能不在这份里：晃（针数 vs 标签数）在 run\\模块\\对账，清垒读暂存堆，清单／拼人话／
记账全在 run\\模块\\日审三件。这里只做三件事：收参数、说人话、定退码。

用法::

    python .dsh-switchman\\v3\\日审三件.py
        备料：把今天落的针、今天新开的格、晃、垒摆出来，一个字节都不落盘。

    python .dsh-switchman\\v3\\日审三件.py --记 绿
    python .dsh-switchman\\v3\\日审三件.py --记 红 --红在哪 "2.6 的针指着 22:09-23:08，原文对不上"
        记账：现算一遍清单、晃与垒，清单原样写进新结构；判红必须说清红在哪。
        清单空的也照实记「今天没落针、没新开格」，不拿空审抹掉该审了。

退 0 = 备料摆出来了／记账记上了；退 3 = 判红没说红在哪；退 1 = 跑不动。
"""
import argparse
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from run.模块 import 日审三件 as _三件  # noqa: E402  —— 门在 v3 根，按包名取真身


def 上次重建(日志=None):
    """从日审日志里挑最近一条「日审重建」的结论，给审账做交叉引用（2026-11-30 09:40）。

    两本账仍各写各的：重建那笔写在日志里，审这笔写在 日审.json。这里只是把重建那句
    抄进审账，让人翻开审账就知道「这次审之前，库是几点重建的、成没成」。
    日志读不动就回空串——不许因为一句交叉引用把审记不下去。
    """
    try:
        from run.模块 import 日审 as _日审
        行们 = _日审._读日志(日志 or _日审._日志路径())
    except Exception:  # noqa: BLE001
        return ""
    for 行 in reversed(行们 or []):
        if " | 日审重建 | " in 行:
            return 行.strip()
    return ""


def 主(参数):
    p = argparse.ArgumentParser(add_help=True, description="日审三件：审今天落的针、今天新开的格、晃抽屉、清垒")
    p.add_argument("--记", choices=["绿", "红"], default=None, help="记账：这一次判绿还是红")
    p.add_argument("--抽", action="append", default=[],
                   help="旧写法（已不用）：清单现在自动问 抽屉.日审清单()，不再手挑三根")
    p.add_argument("--红在哪", default="", help="红的时候说清红在哪一根、错在哪")
    p.add_argument("--柜", default=None, help="账本路径，默认 state\\抽屉柜.json")
    p.add_argument("--树", default=None, help="抽屉树根，默认登记表那份")
    p.add_argument("--今天", default=None, help="按哪一天算清单，默认本机今天")
    p.add_argument("--几", type=int, default=None, help="旧写法（已不用）")
    参 = p.parse_args(参数)

    柜 = _三件.读柜(参.柜) if 参.柜 else None
    try:
        if 参.记 is None:
            果 = _三件.算(柜=柜, 根=参.树, 今天=参.今天)
            for 行 in _三件.话(果):
                print(行)
            print("（只备料，没记账。判完拿 --记 把清单原样记上）")
            return 0

        if 参.记 == "红" and not str(参.红在哪).strip():
            print("记不上：判了红，可得说清红在哪一根、错在哪（--红在哪）")
            return 3

        回 = _三件.记(结果=参.记, 红在哪=参.红在哪,
                      柜=柜, 根=参.树, 今天=参.今天, 重建=上次重建())
    except Exception as exc:  # noqa: BLE001 —— 柜读不到、账写不进，都得说人话而不是抛栈
        print("日审三件跑不动：%s: %s" % (type(exc).__name__, exc))
        return 1

    if 回["空"]:
        print("记账了：今天没落针、也没新开格——清单是空的，如实记了一笔（不是假账）")
    else:
        print("记账了：" + (回["账"].get("行") or ""))
    return 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
