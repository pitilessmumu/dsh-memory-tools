# -*- coding: utf-8 -*-
# DECISION: 只数轴行根数，多了认、少了报，绝不自己改 | when: 2026-11-12 07:50-07:56 | cause: 自动改写等于不吭声就把正本动了；少了只说「原来 N 段现在 M 段」，不猜是哪一段
# DECISION: 少了不更新账，账停在老数上 | when: 2026-11-12 | cause: 更新了只报一次，之后再也不报了
"""段数守卫：只数一根一根的轴行有几根，只报不改。

木木 2026-11-12 07:50-07:56 定的口径（原话大意）：
  - 它不读文件里写了什么，只数有几段轴；
  - 变多了：有人新切了段进来，认，记下新数，不说话；
  - 变少了：立刻报警，只说「原来 N 段，现在 M 段，少了几段」，不猜是哪一段；
  - 它只报数，不动手——自动改写等于不吭声就把正本动了。

账在 `场地\state\段数守卫.json`：一天一条，记上一次数到几。少了不更新账，
不然报一次就再也不报了。

2026-11-14 搬进共用册（v3\run\共用\册\段数守卫.py）：路径改问 路径.轴正本()／路径.状态()，
不再是命令行脚本（去掉 argparse / print / sys.exit），对外只留一个名字 `体检(只看=False)`
返回 dict，话由主程序说。判据（只数根数、多了认少了报）一字没动。
"""

import datetime
import json
import os
import re

from . import 路径
from . import 轴 as 轴册

账文件名 = "段数守卫.json"

# 一行轴：`- ` 后面可以带一个 1~2 个字母的段号，然后是起点时间。
# 只认这一个形状，正文一个字都不看。
轴行 = re.compile(r"^- (?:%s\s+)?\d{1,2}[:.]\d{2}" % 轴册.段号式)
# 文件头上那句「6 段。一段 = 上一次压缩到这一次压缩之间。」
头句 = re.compile(r"^(\D*?)(\d+)(\s*段。一段)")


def 账文件():
    """账本位置：场地 state 下，跟轴结账、轴运行账并排。"""
    return 路径.状态() / 账文件名


def 数一份(路):
    """返回 (实际根数, 头上声明的数或 None)。"""
    n = 0
    声明 = None
    with open(路, "r", encoding="utf-8", errors="replace") as f:
        for 行 in f:
            行 = 行.rstrip("\n").rstrip("\r")
            if 轴行.match(行):
                n += 1
            if 声明 is None:
                m = 头句.match(行)
                if m:
                    声明 = int(m.group(2))
    return n, 声明


def 读账():
    try:
        with open(账文件(), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001 —— 账读不开就当第一次，不拦
        return {}


def 写账(d):
    os.makedirs(os.path.dirname(账文件()), exist_ok=True)
    临时 = str(账文件()) + ".tmp"
    with open(临时, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(临时, 账文件())


def 体检(只看=False):
    """扫全部轴文件：数段、对比账，报少了/多了。返回 dict。

    只看=True → 只数不记账（干跑）。少了不更新账（停在老数，不然报一次就再也不报）。

    返回：
      {"数了": 天数, "合计": 段数, "少了": [...], "多了": [...],
       "头不对": [...], "头回见": [...], "缺档": [...]}
      「少了」非空 = 有轴文件段数被拿掉了（东西少了），该报警。
      「缺档」非空 = 账上记着这一天，盘上那份轴文件却不见了（2026-12-03 全审第 5 条）。
      轴正本目录读不到 → {"数不了": 原因}。
    """
    轴目录 = 路径.轴正本()
    if not os.path.isdir(轴目录):
        return {"数不了": "轴正本目录不在（%s）" % 轴目录}

    账 = 读账()
    新账 = dict(账)
    少了 = []
    多了 = []
    缺档 = []
    头不对 = []
    情形们 = []
    盘上 = set()
    今天 = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for 名 in sorted(os.listdir(轴目录)):
        if not 名.endswith(".md"):
            continue
        天 = 名[:-3]
        盘上.add(天)
        实际, 声明 = 数一份(os.path.join(轴目录, 名))
        上次 = 账.get(天)
        上次数 = 上次.get("根数") if isinstance(上次, dict) else None

        if 声明 is not None and 声明 != 实际:
            头不对.append("%s 头上写 %d 段，底下实际 %d 段" % (天, 声明, 实际))

        if not isinstance(上次数, int):
            情形们.append("%s 头一回见，记 %d 段" % (天, 实际))
            新账[天] = {"根数": 实际, "记于": 今天}
            continue

        if 实际 > 上次数:
            多了.append("%s %d → %d" % (天, 上次数, 实际))
            新账[天] = {"根数": 实际, "记于": 今天}
        elif 实际 < 上次数:
            少了.append("%s 原来 %d 段，现在 %d 段，少了 %d 段" % (天, 上次数, 实际, 上次数 - 实际))
        # 相等：什么也不说

    # 2026-12-03 全审第 5 条：只遍历盘上现存的轴文件，账里有、盘上没有的那天就静默略过了。
    # 账还记着它、文件却没了，是东西少了，必须报出来；账不动，等下一次文件回来再正常比。
    for 天 in sorted(账):
        if 天 in 盘上:
            continue
        上次 = 账.get(天)
        上次数 = 上次.get("根数") if isinstance(上次, dict) else None
        if isinstance(上次数, int):
            缺档.append("%s 账上记着 %d 段，盘上没有这份轴文件" % (天, 上次数))
        else:
            缺档.append("%s 账上有这一条，盘上没有这份轴文件" % 天)

    合计 = sum(v.get("根数", 0) for v in 新账.values() if isinstance(v, dict))

    if 少了:
        # 少了不更新账：这一天的账停在老数上，不然报一次就再也不报了
        for 行 in 少了:
            天 = 行.split(" ")[0]
            if 天 in 账:
                新账[天] = 账[天]

    if not 只看:
        写账(新账)

    return {"数了": len(新账), "合计": 合计, "少了": 少了, "多了": 多了,
            "头不对": 头不对, "头回见": 情形们, "缺档": 缺档}
