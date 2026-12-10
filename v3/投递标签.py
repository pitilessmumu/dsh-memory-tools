# coding: utf-8
"""投递标签（门）：把一批 .lnk 按名字里的地址送进抽屉树，送不进的垒起来、够量就开格。

木木 2026-11-15 13:04 定的链子最后一段：判卷 → 落坐标 → 坐标转标签 → **快递员送** →
送不进的进暂存垒着 → 图书管理员够量自动开格。这一份门只做三件事：收参数、串这两间、
说人话定退码。

功能不在这里：名字怎么拆、送不进去为什么、开格判据，全在 ``run\\模块\\快递员`` 与
``run\\模块\\图书管理员``。门只把「送不进」那一栏原样交给管理员。

usage（不用给 PYTHONPATH，本文件在工地根）::

    python .dsh-switchman\\v3\\投递标签.py --从 某目录
    python .dsh-switchman\\v3\\投递标签.py --从 某目录 --从 另一个目录
    python .dsh-switchman\\v3\\投递标签.py --文件 某个.lnk --文件 另一个.lnk
    python .dsh-switchman\\v3\\投递标签.py --从 某目录 --干跑
    python .dsh-switchman\\v3\\投递标签.py --从 某目录 --json

退 0 = 全送到（重复跳过的也算送到，不覆盖）；退 3 = 有送不进／没名（有的垒上了、
有的还垒着，看明细）；退 1 = 跑不动（目录不在、柜读不了）。
"""
import argparse
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from run.共用.册 import 抽屉 as _抽屉  # noqa: E402  —— 门在 v3 根，按包名取真身
from run.模块 import 快递员 as _快递员  # noqa: E402
from run.模块 import 图书管理员 as _管理员  # noqa: E402


def _找(从们, 文件们):
    """把 --从 的每个目录（递归）和 --文件 一个个点名的收成一张 .lnk 清单，去重保序。"""
    清单 = []
    见 = set()

    def 加(路):
        路 = os.path.abspath(路)
        键 = os.path.normcase(路)
        if 键 in 见:
            return
        if not os.path.isfile(路):
            raise OSError("不是文件：%s" % 路)
        见.add(键)
        清单.append(路)

    for 目录 in 从们:
        目录 = os.path.abspath(目录)
        if not os.path.isdir(目录):
            raise OSError("目录不在：%s" % 目录)
        for 处, _子, 名们 in os.walk(目录):
            for 名 in sorted(名们):
                if 名.lower().endswith(".lnk"):
                    加(os.path.join(处, 名))
    for 路 in 文件们:
        加(路)
    return 清单


def 主(参数):
    p = argparse.ArgumentParser(add_help=True,
                                description="把 .lnk 按名字里的地址送进抽屉；送不进的垒 + 开格")
    p.add_argument("--从", action="append", default=[], help="在哪个目录里找 .lnk（可给多次，递归）")
    p.add_argument("--文件", action="append", default=[], help="直接点某个 .lnk（可给多次）")
    p.add_argument("--树", default=None, help="抽屉树根，默认登记表那份")
    p.add_argument("--柜", default=None, help="账本路径，默认 state\\抽屉柜.json")
    p.add_argument("--暂存", default=None, help="暂存账路径，默认 state\\暂存.json")
    p.add_argument("--干跑", action="store_true", help="只算不动盘子")
    p.add_argument("--前", type=int, default=5, help="每类最多列几个（默认 5）")
    p.add_argument("--json", action="store_true", help="只吐 JSON，不说人话")
    参 = p.parse_args(参数)

    if not 参.从 and not 参.文件:
        print("要么给 --从 <目录>，要么给 --文件 <某个.lnk>：得知道去哪儿收件")
        return 1

    try:
        文件们 = _找(参.从, 参.文件)
    except OSError as exc:
        print("投递跑不动：%s" % exc)
        return 1
    if not 文件们:
        print("这些地方一个 .lnk 都没有，检查路径：%s"
              % ("、".join(参.从) if 参.从 else "（只给了 --文件）"))
        return 1

    try:
        柜 = _抽屉.读(参.柜)
        送果 = _快递员.送(文件们, 树=参.树, 柜=柜, 干跑=参.干跑)
        条们 = [条 for 条 in 送果["送不进"] if 条.get("坐标")]
        if 条们:
            收果 = _管理员.收(条们, 柜=柜, 堆=_抽屉.读暂存(参.暂存), 树=参.树,
                              干跑=参.干跑, 存柜到=参.柜, 存堆到=参.暂存)
        else:
            收果 = {"垒了": [], "垒不上": [], "开了": [], "落进现成": [],
                    "还垒着": [], "干跑": bool(参.干跑)}
    except Exception as exc:  # noqa: BLE001 —— 柜读不了、树写不进，都说人话不抛栈
        print("投递跑不动：%s: %s" % (type(exc).__name__, exc))
        return 1

    if 参.json:
        print(json.dumps({"送": 送果, "收": 收果}, ensure_ascii=False, indent=1))
    else:
        前 = 参.前
        print("收件 %d 个：送到 %d，重复跳过 %d，没名 %d，送不进 %d%s"
              % (len(文件们), len(送果["送到"]), len(送果["重复"]),
                 len(送果["没名"]), len(送果["送不进"]) - len(送果["没名"]),
                 "（干跑，没动盘子）" if 参.干跑 else ""))
        for 路 in 送果["送到"][:前]:
            print("  送到：%s" % 路)
        for 路 in 送果["重复"][:前]:
            print("  重复跳过（不覆盖）：%s" % 路)
        for 路 in 送果["没名"][:前]:
            print("  没名（名字里没地址，留着不动）：%s" % 路)
        for 条 in 送果["送不进"][:前]:
            if 条.get("坐标"):
                print("  送不进：%s（%s）" % (os.path.basename(str(条.get("path"))), 条.get("因")))
        for 开 in 收果["开了"]:
            print("  开格：%s → %s，搬进 %d 个标签"
                  % (开.get("坐标"), 开.get("格名"), len(开.get("搬进") or [])))
        for 落 in 收果["落进现成"]:
            print("  落进现成：%s，搬进 %d 个标签"
                  % (落.get("坐标"), len(落.get("搬进") or [])))
        for g in 收果["还垒着"]:
            print("  还垒着：%s 架「%s」%d 条（%s）"
                  % (g.get("x"), g.get("草名"), int(g.get("条") or 0), g.get("理由") or ""))
        for b in 收果["垒不上"]:
            print("  垒不上：%s（%s）" % (os.path.basename(str(b.get("path"))), b.get("因")))

    return 3 if 送果["送不进"] else 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
