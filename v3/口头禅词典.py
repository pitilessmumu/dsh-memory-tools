# -*- coding: utf-8 -*-
"""口头禅／别名词典：先只留口子，词典本身不建（木木 2026-11-11 01:16 定的）。

他说得直：口头禅词典先撤，但接口留着——以后他嘴里怎么叫「那个球」「那个侧键」，
能翻成柜里的格。所以这里只定好「怎么翻」「怎么记」两个动作，词典文件不存在时
一律返回 None：不猜、不造、不拿模型补。真要建的时候只填这一个文件，柜和判卷一行都不动。

用法（以后要接的时候）：
    词典.翻("那个球")          → (1, 1) 或 None
    词典.有("那个球")          → True / False
    词典.记("那个球", 1, 1)    → 写进 .dsh-switchman\\data\\口头禅词典.json

「说法」字段照旧留在柜里每一格上（他查的时候会怎么说），这一层没拆。
"""
import json
import os

这里 = os.path.dirname(os.path.abspath(__file__))
工作区 = os.path.dirname(os.path.dirname(这里))
路径 = os.path.join(工作区, ".dsh-switchman", "data", "口头禅词典.json")


def 读():
    """整本词典：「他的说法」→ {x, y}。没建就是空的一本。"""
    try:
        with open(路径, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(d, dict):
        return {}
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
    return 翻(说法) is not None


def 记(说法, x, y):
    """往词典里记一条。现在没人调它，留着当接口。"""
    说 = str(说法 or "").strip()
    if not 说:
        raise ValueError("说法不能空")
    全部 = 读()
    全部[说] = {"x": int(x), "y": int(y)}
    os.makedirs(os.path.dirname(路径), exist_ok=True)
    with open(路径, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"说法": 全部}, f, ensure_ascii=False, indent=1, sort_keys=True)
    return 全部[说]
