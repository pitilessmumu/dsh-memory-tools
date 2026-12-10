# -*- coding: utf-8 -*-
# DECISION: 常设四册的认路标记单独成册，给定位层先判册、再判节 | when: 不明（补记于 2026-11-16） | cause: route.py 原来只有抽屉十一格那张地图，四册九十五节（闭嘴那十四句大多在这儿）进不了定位层；原文件未记成册日期
"""段号索引（原 sectindex.py）—— 常设四册的「认路标记」读成结构，给定位层分层用。

为什么单独一个文件：`route.py` 现在只有「抽屉十一格」这一张地图，常设四册九十五节
还没进定位层（闭嘴那十四句大多在这儿）。分层要的是「先判册、再判节」，
前提是先把 `记忆\\节描述.md` 里那堆「短名 → 问什么话来这节」读成能塞进 prompt 的东西。

不碰检索、不写库、不改记忆文件：只读。
"""
import io
import os
import re
import sys

_输出已配 = False


def _配好输出():
    """第一次真正用到这一册时才配 stdout；import 那一刻不干活（册的规矩，2026-11-13）。

    原来这段躺在模块顶，import 一下就有副作用。现在挪进函数、只做一次，
    失败照旧静默——跟搬之前同一个口径，既不删也不放宽。
    """
    global _输出已配
    if _输出已配:
        return
    _输出已配 = True
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from . import 路径  # 罐子里的路径只问这一册
BOOKS = ["身体与设备", "工具与命令", "流程与做法", "记忆插件"]

RE_ITEM = re.compile(r"^-\s+(.+?)\s+→\s+(.+?)\s*$")
RE_BOOK = re.compile(r"^##\s+(.+?)\s*$")


class _册表(dict):
    """load() 的返回：仍然是 dict，额外挂一个 .warn。

    定位.sects() 本来就 `getattr(_d, "warn", None)`——这里把「节描述里有不认识的册」
    挂上去，让它随判册那条路一起报，不再静默丢（2026-12-03 全审第 7 条）。
    """

    warn = None


def load():
    """返回 {册名: [(短名, 认路句), ...]}，册名顺序按 BOOKS；不认识的册挂在 .warn。"""
    _配好输出()
    DESC = str(路径.记忆() / "节描述.md")   # 第一次真正读时才问路径，import 那一刻不干活
    out = _册表((b, []) for b in BOOKS)
    out.warn = []
    未知 = []          # [[册名, 没读的节数], ...]，只用来报，不混进正表
    cur = None
    with io.open(DESC, encoding="utf-8") as f:
        for line in f:
            m = RE_BOOK.match(line)
            if m:
                name = m.group(1).strip()
                if name in BOOKS:
                    cur = name
                else:
                    # 不在 BOOKS 里的册整册不认，但不能悄悄丢：记下名字和节数，最后报出来。
                    cur = None
                    if not any(名 == name for 名, _n in 未知):
                        未知.append([name, 0])
                continue
            if cur is None:
                if 未知 and RE_ITEM.match(line.rstrip("\n")):
                    未知[-1][1] += 1
                continue
            m = RE_ITEM.match(line.rstrip("\n"))
            if m:
                out[cur].append((m.group(1).strip(), m.group(2).strip()))
    if 未知:
        out.warn.append("节描述里有不认识的册：%s；只认 %s" % (
            "、".join("%s（%d 节没读）" % (名, n) for 名, n in 未知),
            "、".join(BOOKS)))
    return out


def counts():
    d = load()
    return {b: len(v) for b, v in d.items()}
