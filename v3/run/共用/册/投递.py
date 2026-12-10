# coding: utf-8
# DECISION: 这一册只收不碰盘的纯逻辑（名字、坐标、日期闸、重名格），碰盘归 模块\投递 | when: 2026-11-14 | cause: 投递拆成三件——门只收参数说人话、模块负责碰盘，册里 import 这一刻不许干活
# DECISION: 投名带到分钟的真实投出时刻，不只带日子 | when: 2026-11-10 | cause: 木木 04:58 定：同一天同一件事可能连着几段都在聊，只带日子会互相撞名
"""投递的纯件：名字、坐标、日期闸、重名格——只看参数、只 return，不碰盘。

2026-11-14 拆件：投递一分为三——门（``v3\\投递.py``）只收参数、说人话、给退码；
实现（``run\\模块\\投递``）负责碰盘；这一册收不碰盘的纯逻辑。册里规矩照旧：
不 print、不 sys.exit、import 时零动作（这几条尺会查）。

册不决定「投不投」、也不决定落哪儿：路径全在 路径.py，「有没有东西压上来」
是模块\\投递 的 踩() 那件事。
"""
import datetime
import os
import re

from . import 抽屉

前缀 = "二夏-"
树名 = "邮箱树"
前台名 = "前台"
目录文件名 = "目录.md"
待入格账名 = "待入格.jsonl"
# 判卷收卷写的段卡：二夏-段卡-<天>-<时.分>-<时.分>.md
段卡式 = re.compile(
    r"^二夏-段卡-(\d{4}-\d{2}-\d{2})-(\d{2})[.．](\d{2})-(\d{2})[.．](\d{2})\.md$")


class 上架错(ValueError):
    """坐标、天、段写错了。抛这个让调用方决定怎么报，不在解析里退进程。"""


def 投名(p, 时刻=None):
    """邮箱里的名字：二夏- ＋ 原名（去扩展名）＋ -YYYYMMDD-HHMM ＋ 扩展名。

    时刻到分，取**真正投出去的那一刻**（木木 2026-11-10 04:58 定）：同一天同一件事
    可能连着几段都在聊，只带日子会互相撞，带时刻才分得清是哪一趟。
    已经带「二夏-」的不叠第二个前缀。
    """
    时刻 = 时刻 or datetime.datetime.now().strftime("%Y%m%d-%H%M")
    n = os.path.basename(p)
    if n.startswith(前缀):
        n = n[len(前缀):]
    主, 尾 = os.path.splitext(n)
    return "%s%s-%s%s" % (前缀, 主, 时刻, 尾)


def 解坐标(坐标):
    """「2.11」→ (2, 11, None)；「1.2@V3」→ (1, 2, 'V3')。

    版本层不靠人写：工具架的版本按天派生（抽屉.版本），写了就必须和天对得上；
    其余四架写版本号直接拒——那等于另立一条规矩。
    """
    s = str(坐标 or "").strip()
    m = re.match(r"^(\d+)[.．](\d+)(?:@([Vv]\d+))?$", s)
    if not m:
        raise 上架错("坐标要写成「架.格」（例：2.11；工具架可写 1.2@V3）：%r" % (坐标,))
    x, y = int(m.group(1)), int(m.group(2))
    版 = m.group(3).upper() if m.group(3) else None
    if x not in 抽屉.架名:
        raise 上架错("没有第 %d 条架，只有 %s" % (x, sorted(抽屉.架名)))
    if 版 and x != 抽屉.工具架:
        raise 上架错("%s 架不带版本号，只有工具架带：%r" % (抽屉.架名[x], 坐标))
    return x, y, 版


def 检真日(天):
    """转问 抽屉.检天：形状（YYYY-MM-DD）和真日子只由那一处判，这边不再各写一份。

    2026-12-03 全审第 57 步：以前这里用 strptime（放过 2026-1-2）、抽屉.检天 用正则
    （放过 2026-02-30），两边口径不同，谁先跑决定结果。现在两处是同一套：
    ``2026-1-2`` 和 ``2026-02-30`` 在投递、在柜都拒。
    """
    try:
        抽屉.检天(天)
    except 抽屉.抽屉错 as e:
        raise 上架错(str(e)) from None
    return 天


def 在下面(p, 根):
    """p 是不是在 根 底下（含根本身）。投递只许删允许根下面的东西。"""
    a = os.path.abspath(p)
    b = os.path.abspath(根)
    return a == b or a.startswith(b + os.sep)


def 缺层(路径, 停):
    """从 停 到 路径 的父目录之间，还没建出来的那几层（浅→深）。

    复制失败要回滚时照着它反序删，只删这一趟自己建的目录，不碰别人已有的。
    """
    停 = os.path.abspath(停)
    p = os.path.dirname(os.path.abspath(路径))
    待 = []
    while p != 停 and len(p) > len(停) and not os.path.exists(p):
        待.append(p)
        p = os.path.dirname(p)
    return list(reversed(待))


def 重名格(柜, x):
    """同一架里格名重复的：返回 [(格名, ["3.1", "3.2"]), …]，没有就空。

    上架落目录只认「架名／格名」，两个格重名就落成同一个目录，两个坐标都能报成功，
    而文件其实只在一处、另一处永远空着。抽屉.py 不改，这道闸摆在这边。
    """
    见 = {}
    for g in 柜.get("格") or []:
        if g.get("x") != x:
            continue
        见.setdefault((g.get("名"), g.get("子类") or ""), []).append("%d.%d" % (g["x"], g["y"]))
    return [(名, 坐们) for (名, _子), 坐们 in 见.items() if len(坐们) > 1]
