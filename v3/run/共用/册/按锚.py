# coding: utf-8
"""按锚认号：这一段到底有没有号，不靠字母号去找，靠「会话＋起」这一对锚。

为什么单开这一册（2026-12-10 02:14 木木定的新版流程）：号是标签，会变；锚不会变。
页被踢回去重领、段表改了、草稿重写了，只要会话号和起秒还在，就还能把这一段认出来。
今晚（12-09 21:56:23）就是反面教材：草稿上明明有 D，领号那边只肯看页头和段表，
看不见正本或草稿上的旧号，于是又想发个新的。

这一册只管「读」：给我天、会话、起秒，回这一段现有的号（正本行 / 草稿 / 页头任一处），
连同它是在哪找到的。写号、刷号是调用方的事。
"""
import os
import re
import glob

# 正本行的头：`- D 2026-12-09 21:56:23-2026-12-10 00:15:13 [3954db17]`，
# 号、日期前缀、跨天的止都可能没有或有，所以宽着认。
_行头 = re.compile(
    r"^-\s+(?:([A-Z]{1,2})\s+)?(?:(\d{4}-\d{2}-\d{2})\s+)?"
    r"(\d{2}:\d{2}:\d{2})\s*[-–~]\s*(.*?)\s*\[([0-9a-fA-F]{8})\]")
_钟 = re.compile(r"(\d{2}):(\d{2}):(\d{2})\s*$")


def _秒(时, 分, 秒):
    return int(时) * 3600 + int(分) * 60 + int(秒)


def 读正本(根, 天):
    """读一天的正本，回 [{号, 起秒, 止字, 会话, 行}]；读不到回 []。"""
    p = os.path.join(str(根), ".dsh-switchman", "axis", "正本", "轴", "%s.md" % 天)
    try:
        with open(p, encoding="utf-8-sig") as f:
            行们 = f.read().splitlines()
    except OSError:
        return []
    出 = []
    for 行 in 行们:
        m = _行头.match(行.strip())
        if not m:
            continue
        出.append({"号": (m.group(1) or "").upper(),
                   "起秒": _秒(*m.group(3).split(":")),
                   "止字": m.group(4),
                   "会话": m.group(5).lower(),
                   "行": 行})
    return 出


def 读草稿(根, 天):
    """读这一天的轴草稿，回同样的形状（草稿那行可能没有止，也可能带着 ??）。"""
    p = os.path.join(str(根), ".dsh-switchman", "axis-work", "segments", "%s.md" % 天)
    try:
        with open(p, encoding="utf-8-sig") as f:
            行们 = f.read().splitlines()
    except OSError:
        return []
    出 = []
    for 行 in 行们:
        m = _行头.match(行.strip())
        if not m:
            continue
        出.append({"号": (m.group(1) or "").upper(),
                   "起秒": _秒(*m.group(3).split(":")),
                   "止字": m.group(4),
                   "会话": m.group(5).lower(),
                   "行": 行})
    return 出


def 沿用号(根, 天, 会话, 起秒, 容差=1):
    """拿锚（会话＋起秒）去找这一段现有的号。

    找的顺序：正本行 → 草稿行。两边都只认「会话相同、起秒差不超过容差」。
    回 {"号","源","行"}；找不到回 None（找不到就是没有，绝不按序编一个）。
    """
    会 = str(会话 or "")[:8].lower()
    起 = int(起秒)
    for 源, 们 in (("正本", 读正本(根, 天)), ("草稿", 读草稿(根, 天))):
        for 条 in 们:
            if 条["会话"] != 会 or not 条["号"]:
                continue
            if abs(int(条["起秒"]) - 起) <= int(容差):
                return {"号": 条["号"], "源": 源, "行": 条["行"]}
    return None
