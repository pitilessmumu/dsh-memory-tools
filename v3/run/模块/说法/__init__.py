# coding: utf-8
"""说法：把木木嘴上的叫法翻成柜里的坐标。

# DECISION: 口头禅词典收进「说法」一间，接口一个字没拆 | when: 2026-11-14 | cause: 木木要一件一屋——18 个散件躺在 v3 根上，每个家什后面都朝街开一扇门
# DECISION: 词典先只留口子，不建、不猜、不拿模型补 | when: 2026-11-11 01:16 | cause: 木木撤了这件事，但说接口留着

他说得直：口头禅词典先撤，但接口留着——以后他嘴里怎么叫「那个球」「那个侧键」，
能翻成柜里的格。所以这里只定好「怎么翻」「怎么记」两个动作，词典文件不存在时
一律返回 None：不猜、不造、不拿模型补。真要建的时候只填这一份文件，柜和判卷一行都不动。

用法：
    说法.翻("那个球")          → (1, 1) 或 None
    说法.有("那个球")          → True / False
    说法.记("那个球", 1, 1)    → 写进 <场地>\\data\\口头禅词典.json
    说法.读()                  → 整本 {说法: {"x", "y"}}，没建就是空的

「说法」字段照旧留在柜里每一格上（他查的时候会怎么说），这一层没拆。

2026-11-14 从 `v3\\口头禅词典.py` 整份搬进来：四个函数名、形状、返回值一个字没改，
只把词典路径从「数层数」改成问库（共用.调("场地")），换一层目录也不会指错地方。
"""
import json
import os
import re

import 共用

# 词典在哪：<场地>\data\口头禅词典.json。路径不许自己数层数，问库（册\路径 认场地）。
# 留成模块级的变量是一个口子：测试把它指到临时目录，就不碰真数据。
路径 = os.path.join(str(共用.调("场地")), "data", "口头禅词典.json")


def 读():
    """整本词典：「他的说法」→ {x, y}。没建就是空的一本。

    2026-12-01 全审第 30 步：文件不在 = 还没建，才是空本；文件在却读不动／不是合法 JSON，
    那是坏了，绝不能当空本——当成空本，下一次 记() 就会拿这一本空的把原件整份盖掉。
    坏了就抛，让调用方看见「读不动」，原件留着还能救。
    """
    try:
        with open(路径, encoding="utf-8") as f:
            原文 = f.read()
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise ValueError("口头禅词典读不动（%s）：%s。原件没动，先看这份文件。" % (路径, e)) from None
    if not 原文.strip():
        return {}
    try:
        d = json.loads(原文)
    except ValueError as e:
        raise ValueError("口头禅词典不是合法 JSON（%s）：%s。原件没动，先看这份文件。"
                         % (路径, e)) from None
    if not isinstance(d, dict):
        raise ValueError("口头禅词典的顶上一句不是对象（%s）：见文件。原件没动。" % 路径)
    说法们 = d.get("说法")
    return 说法们 if isinstance(说法们, dict) else {}


def 翻(说法):
    """把嘴上的说法翻成坐标 (x, y)；词典里没有就 None，不去猜。"""
    记 = 读().get(str(说法 or "").strip())
    if not isinstance(记, dict):
        return None
    try:
        return (int(记["x"]), int(记["y"]))
    except (KeyError, TypeError, ValueError):
        return None


def 有(说法):
    """词典里有没有这一条（等价于 翻() 不返回 None）。"""
    return 翻(说法) is not None


def _整数坐标(v, 名):
    """坐标必须是整数：int，或纯数字串。float 一律不认——1.999 不许被 int() 截成 1。"""
    if isinstance(v, bool):
        raise ValueError("%s 得是整数，给的是布尔 %r" % (名, v))
    if isinstance(v, int):
        return v
    if isinstance(v, str) and re.fullmatch(r"[0-9]+", v.strip()):
        return int(v.strip())
    raise ValueError("%s 得是整数（1.999 这种小数、1.0 这种浮点都不收）：%r" % (名, v))


def 记(说法, x, y, 柜=None):
    """往词典里记一条。现在没人调它，留着当接口。

    2026-12-01 全审第 30 步两条一起修：
      · 坐标先校验：架得是 1–6、格号从 1 起、得是整数——原来只做 int()，架 99 也照写。
        给了 柜 就连「这一格在不在柜里」一起核；不传柜时的核法见下面 2026-12-03 那条。
      · 落盘改「先写临时件再换名」：中途断电/被杀只剩半份 JSON 的那条路没有了；读不动的词典
        在 读() 那一步就抛，到不了这里，原件不会被一本空书盖掉。

    2026-12-03 全审第 30 步补：坐标格式和真实存在性都要核。
      · 格式：只认 int／纯数字串；1.999、1.0 这类浮点当场拒，绝不截断（原来 int(1.999)=1）。
      · 存在性：不传 柜 时也要核——只读问真柜（抽屉.读()），真柜读不到或没有这一格就拒，
        认不出就不写，不许盲写一个根本不存在的格。
    """
    说 = str(说法 or "").strip()
    if not 说:
        raise ValueError("说法不能空")
    try:
        x = _整数坐标(x, "x")
        y = _整数坐标(y, "y")
    except ValueError as e:
        raise ValueError("说法「%s」的坐标没写进去：%s" % (说, e)) from None
    from 共用.册 import 抽屉
    if x not in 抽屉.架名:
        raise ValueError("没有第 %d 架（只有 %s）" % (
            x, "、".join("%d %s" % (k, v) for k, v in sorted(抽屉.架名.items()))))
    if y < 1:
        raise ValueError("格号从 1 起，给的是 %d" % y)
    if 柜 is None:
        try:
            柜 = 抽屉.读()
        except (OSError, ValueError) as e:
            raise ValueError("没传柜，就得读真柜核 %d.%d 在不在；真柜读不到（%s）：%s。"
                             "认不出就不写。" % (x, y, 抽屉.柜路径(), e)) from None
    if not any(g.get("x") == x and g.get("y") == y for g in (柜.get("格") or [])):
        raise ValueError("柜里没有 %d.%d 这一格：先开格，再往上挂说法" % (x, y))
    全部 = 读()
    全部[说] = {"x": x, "y": y}
    os.makedirs(os.path.dirname(路径), exist_ok=True)
    临时 = 路径 + ".tmp"
    with open(临时, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"说法": 全部}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(临时, 路径)
    return 全部[说]
