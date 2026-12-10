# coding: utf-8
"""展开原文：把某几天的原文段取出来。要单独报价、单独要许可（木木 2026-11-05 定）。

2026-11-14 从工地根 ``v3\\route.py`` 搬进册（拆骨最后一刀）：
route.py 的认格 / 认节 / 时间词 / 时间片都进册了，只剩「展开原文」这一步留在根上。
这里只改 import（``from run.共用.册.时间片 import _day_segs`` 换成 ``from . import 时间片``，
调用点改 ``时间片._day_segs``），行为逐字照抄，不顺手改。
"""
from . import 时间片

# 单价没配就只报字数，钱不编（真事不许编）
RAW_RATE = None


# DECISION: 展开原文要单独报价、单独要许可 | when: 2026-11-05 | cause: 木木定的
# 「爬原文」是最难堪那一步，目标是用不到；许可不是免报——他要先知道这一趟烧多少、换来什么。
def raw_quote(dates, hr=None):
    """展开原文要花多少：只算不取。字数是数出来的，钱在没有单价时不编。"""
    segs, _bad = 时间片._day_segs(dates, hr)
    chars = sum(len(s.get("text") or "") for s in segs)
    note = ("展开 %s 的原文：%d 段、%d 字（约 %d token），比看时间轴贵三个数量级"
            % ("、".join(dates), len(segs), chars, chars))
    out = {"dates": dates, "n": len(segs), "chars": chars, "est_tokens": chars, "note": note}
    if RAW_RATE:
        out["cny"] = round(chars / 1000.0 * RAW_RATE, 2)
        out["note"] = note + "，粗估 %.2f 元" % out["cny"]
    else:
        out["note"] = note + "；单价没配，钱我不编"
    return out


def raw_open(dates, hr=None, allowed=False, width=None, limit=60):
    """真去取原文。没有明确许可一律不取，并回报价——许可照收，价照报。

    limit 是一道硬闸：一天五百段照原样交出去，等于把一次「翻个窗」变成一次通读。
    超过就只给前 limit 段，并说清「还有多少段没给」——截断要说出来，不许看着像全给了。
    """
    quote = raw_quote(dates, hr)
    if not allowed:
        return {"q": "、".join(dates), "route": "待许可", "segs": [], "quote": quote,
                "note": quote["note"] + "。要我展开，就说一句「展开 %s」" % "、".join(dates)}
    segs, _bad = 时间片._day_segs(dates, hr)
    n_all = len(segs)
    全字 = sum(len(s.get("text") or "") for s in segs)
    segs = segs[:limit]
    # 2026-12-03 全审第 7 条：段数原来按「实际给了几段」写，字数却拿 quote 里的全量字数，
    # 一交出去就成了「5 段、3000 字」（实际只给 1000 字），看着像全给了。width 截短也
    # 一个字都不说；坏时间戳（_day_segs 的第二个返回值）直接丢。这里都按实际交付算，
    # 截短和坏时间戳各记一笔。
    截段 = 截字 = 0
    for s in segs:
        t = s.get("text") or ""
        if width and len(t) > width:
            截段 += 1
            截字 += len(t) - width
            s["text"] = t[:width]
    交付字 = sum(len(s.get("text") or "") for s in segs)
    note = ("按许可展开 %s：本次给 %d 段、%d 字（这天共 %d 段、%d 字）"
            % ("、".join(dates), len(segs), 交付字, n_all, 全字))
    if n_all > len(segs):
        note += "（这天上限 %d 段，还有 %d 段没给——要全给得再说一句）" % (limit, n_all - len(segs))
    if 截段:
        note += "；其中 %d 段按 width=%d 截短，共少给 %d 字" % (截段, width, 截字)
    if _bad:
        note += "；另有 %d 段时间戳坏了、取不出来（不是没有记录）" % _bad
    return {"q": "、".join(dates), "route": "原文", "segs": segs, "cand": n_all,
            "chars": 交付字, "bad_time": _bad, "cut_segs": 截段, "cut_chars": 截字,
            "quote": quote, "note": note}
