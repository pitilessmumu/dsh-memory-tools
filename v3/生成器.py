# -*- coding: utf-8 -*-
"""生成器（门）：把账本上某一天的每一根针，落成抽屉树「天」文件夹里的一个 .lnk。

功能不在这份里：洗名、取锚、拼清单、打电话建快捷方式都在共用的「生成快捷方式」那一本
（``册\\生成.py``）。这里只收参数、说人话、定退出码。

用法：
    python 生成器.py [--天 2026-11-04] [--根 <抽屉树根>] [--柜 <账本>] [--干跑]
生成物一律在沙箱里：快捷方式进 ``抽屉\\``，清单进 ``针\\``。
"""
import argparse
import os
import sys

from run.共用 import 取

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def 主(参数):
    p = argparse.ArgumentParser(add_help=True, description="把一天的针落成抽屉里的快捷方式")
    p.add_argument("--天", default="2026-11-04")
    p.add_argument("--根", default=None, help="抽屉树根，默认沙箱里那份")
    p.add_argument("--柜", default=None, help="账本路径，默认 state\\抽屉柜.json")
    p.add_argument("--清单", default=None)
    p.add_argument("--查看器", default=None)
    p.add_argument("--pythonw", default=None)
    p.add_argument("--干跑", action="store_true", help="只算不建")
    p.add_argument("--刷", action="store_true",
                   help="按柜刷这一天的标签：多的备份后删、缺的建（参数里的段跟柜对不上也算缺）")
    p.add_argument("--跳过", default="",
                   help="不刷的段起点，逗号分隔（如 22:57,06:53）；命中的从「缺」里剔掉，也不删")
    参 = p.parse_args(参数)

    if 参.刷:
        return 刷一天(参)

    try:
        果 = 取("生成快捷方式")(
            参.天, 根=参.根, 柜=参.柜, 清单=参.清单,
            查看器=参.查看器, pythonw=参.pythonw, 干跑=参.干跑)
    except Exception as exc:  # noqa: BLE001 —— 柜读不到、天写错，都得说人话而不是抛栈
        print("生成器跑不动：%s" % exc)
        return 1

    print("天 %s：针 %d 根，格眼 %d 个" % (果["天"], 果["针数"], 果["格眼"]))
    print("锚：%d 根带锚（轮号或原话），%d 根退回段起点那一轮"
          % (果["带锚"], 果["针数"] - 果["带锚"]))
    print("抽屉树根：%s" % 果["根"])

    if 果["干跑"]:
        print("干跑，不建。前五个：")
        for 名 in 果["前五"]:
            print("  " + 名)
        return 0

    if not 果["成"]:
        print(果["说"])
        return 1

    print("清单：%s" % 果["清单路径"])
    print("结果：%s（%s）" % (果["说"], os.path.join(果["根"], "…", 果["天"])))
    print("前五个：")
    for 名 in 果["前五"]:
        print("  " + 名)
    return 0


def 刷一天(参):
    """--刷：按柜把这一天的标签刷成该有的样子（参数层比对，缺＝盘上没有或段对不上）。

    --干跑 只列清单，一个都不建、不删。
    """
    from run.共用.册 import 生成 as 生成册   # 门在 v3 根，按包名取真身（同 投递标签.py）
    跳 = [x.strip() for x in (参.跳过 or "").split(",") if x.strip()]
    try:
        果 = 生成册.刷(参.天, 柜=参.柜, 根=参.根, 干跑=参.干跑, 跳过=跳)
    except Exception as exc:  # noqa: BLE001 —— 柜读不到、天写错，说人话
        print("刷标签跑不动：%s" % exc)
        return 1

    print("天 %s：盘上 %d 个 .lnk，该有 %d 个" % (果["天"], 果["在盘"], 果["该有"]))
    print("多（盘上有、柜里没有）：%d" % len(果["多"]))
    for p in 果["多"]:
        print("  多  " + os.path.relpath(p, 果["根"]))
    if 跳:
        print("跳过 %d 条（--跳过 %s）" % (len(果["跳过"]), 参.跳过))
    print("缺（盘上没有、或参数里的段跟柜里不一样）：%d" % len(果["缺"]))
    for e in 果["缺明细"]:
        旧 = e["盘上段"]
        print("  缺  %s  %s%s" % (e["段"], os.path.basename(e["path"]),
                                 "" if 旧 is None else ("（盘上是 %s）" % 旧)))
    if 果["干跑"]:
        print("干跑：一个都没建、没删。")
        return 0

    print("删了 %d 个；备份：%s" % (len(果["删了"]), 果["备份"] or "—"))
    print("建了 %d 个：%s" % (len(果["建了"]), 果["说"]))
    return 0 if 果["成"] else 1


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))