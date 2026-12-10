# coding: utf-8
"""键：给「打标」用的那三样（RE_DAY / parse / of_line），2026-11-13 从根上 key.py 搬进册。

为什么只搬三样、根上 key.py 还留着：key.py 现在有 6 个调用方（axis / db-build / reject /
relay / 弯管 / 自查），过了「调用方 ≤5 才整份搬」那条线，所以走第二条路——只把打标要用的
三样拿进册，根上那份原样不动。等以后调用方收窄，再把 key.py 整份搬进来、删掉这里。

册里不许 import 根上的文件，所以这不是转发壳：parse / of_line 连同它们离不开的
minute / hhmm / make / RE_KEY / RE_LINE 一起抄成一个能独立跑的叶。行为逐字照抄 key.py
（2026-11-12 段头加段号那条也在），这一步不许顺手改行为。
"""
import datetime
import re

from . import 轴 as 轴册

# ---------------------------------------------------------------- 一层：钟点与天

RE_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def minute(hhmm):
    """「23:20」「23:20:05」「9:05」都认；认不出返回 None（不猜成 0）。"""
    p = str(hhmm or "").strip().split(":")
    if len(p) < 2:
        return None
    try:
        h, m = int(p[0]), int(p[1])
    except ValueError:
        return None
    if not (0 <= h < 24 and 0 <= m < 60):
        return None
    return h * 60 + m


# DECISION: day_ord / point 也抄进册 | when: 2026-11-13 | cause: 判弯/读排异搬进册要用「连续数轴上的一个数」，册里不许 import 根上的 key.py；行为逐字照抄 key.py
def day_ord(day):
    """2026-11-07 -> 整数天序号。认不出返回 None。"""
    s = str(day or "").strip()[:10]
    if not RE_DAY.match(s):
        return None
    try:
        y, m, d = (int(x) for x in s.split("-"))
        return datetime.date(y, m, d).toordinal()
    except ValueError:
        return None


def point(day, hhmm):
    """「哪天几点」-> 连续数轴上的一个数。任何一半认不出就返回 None。"""
    d, m = day_ord(day), minute(hhmm)
    if d is None or m is None:
        return None
    return d * 1440 + m


def sec(hhmm):
    """「05:29」「05:29:32」「9:05」-> 一天里的第几秒（2026-11-16 加）。

    为什么要这一把：`minute()` 把秒丢了，于是「05:29-05:29:32」这种同一个分钟里的
    短段，按分钟一比就成了零长，被当成「起止成不了段」丢掉——11-01 那行 32 秒的段
    就是这么掉出去的。判跨天和算跨度都得看到秒。认不出返回 None（不猜成 0）。
    """
    p = str(hhmm or "").strip().split(":")
    if len(p) < 2:
        return None
    try:
        h, m = int(p[0]), int(p[1])
        s = int(p[2]) if len(p) > 2 and p[2] else 0
    except ValueError:
        return None
    if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
        return None
    return h * 3600 + m * 60 + s


def crosses_midnight(a, b):
    """止点是不是落到第二天。按秒比，不按分钟比（2026-11-16 改）。

    原来写的是 `minute(b) <= minute(a)`——「<=」把「起止同一分钟」也算成跨天，
    于是 05:29-05:29:32 这种短段被冤枉成跨零点。现在只有真的更早才算跨天。
    """
    sa, sb = sec(a), sec(b)
    if sa is None or sb is None:
        return False
    return sb < sa


def hhmm(s):
    """把时分写成两位钟点（9:05 -> 09:05），秒有就留着。认不出返回空串。"""
    p = str(s or "").strip().split(":")
    if len(p) < 2:
        return ""
    try:
        h, m = int(p[0]), int(p[1])
    except ValueError:
        return ""
    if not (0 <= h < 24 and 0 <= m < 60):
        return ""
    out = "%02d:%02d" % (h, m)
    if len(p) > 2 and p[2]:
        out += ":" + p[2]
    return out


# ---------------------------------------------------------------- 二层：键

# 唯一的一把键的格式。日期 | 页号（4~16 位字母数字）| 起止（时分，秒可选）
RE_KEY = re.compile(
    r"^(\d{4}-\d{2}-\d{2})\|([0-9A-Za-z]{4,16})\|"
    r"(\d{1,2}:\d{2}(?::\d{2})?)-(\d{1,2}:\d{2}(?::\d{2})?)$")


def make(day, page, span):
    """造键。少一样就返回空串——没页号的格子宁可没键，也不给一把残键。

    2026-12-03（全审第 43 轴第 7 条）：起点也保住秒，「08:00:01」与「08:00:09」
    不再折成同一把键；日期按真日历校验，2 月 30 日这种造不出键。
    """
    day, page = str(day or "").strip(), str(page or "").strip().lower()
    span = str(span or "").strip()
    if day_ord(day) is None or "-" not in span:
        return ""
    a, b = span.split("-", 1)
    a, b = hhmm(a), hhmm(b)
    if not a or not b:
        return ""
    k = "%s|%s|%s-%s" % (day, page, a, b)
    return k if RE_KEY.match(k) else ""


def parse(k):
    """拆键 -> 坐标。拆不出返回空表，不猜。

    回的是这一套字段（跟 of_line 一样，两个入口一个出口）：
    day / page / start / end（时分）/ span / next_day / at（给人看的一行）/
    page_key（规范化后的键）。
    2026-12-03（全审第 43 轴第 7 条）：span / page_key 按原键保住起止的秒；
    start / end 仍是给人看的分钟。日期按真日历校验，2 月 30 日这种拆不出。
    """
    m = RE_KEY.match(str(k or "").strip())
    if not m:
        return {}
    day, page, a, b = m.groups()
    if day_ord(day) is None:
        return {}
    a, b = hhmm(a), hhmm(b)
    if not a or not b:
        return {}
    span = "%s-%s" % (a, b)
    return {"day": day, "page": page, "start": a[:5], "end": b[:5],
            "span": span, "next_day": crosses_midnight(a, b),
            "at": "%s｜%s｜%s" % (day, page or "？", span),
            "page_key": "%s|%s|%s" % (day, page, span)}


def span_at(k):
    """键在连续数轴上的 (起点, 止点, 键)。零长的、拆不出的返回 None。

    2026-11-14 从根上 key.py 搬进册（拆骨）：原来只有打标三样，这里补上建库要用的这把。
    行为逐字照抄，不顺手改。
    """
    c = parse(k)
    d = day_ord(c.get("day")) if c else None
    if d is None:
        return None
    a_s, b_s = sec(c["span"].split("-", 1)[0]), sec(c["span"].split("-", 1)[1])
    if a_s is None or b_s is None:
        return None
    a, b = a_s // 60, b_s // 60
    if b == a:
        # 2026-11-16：同一个分钟里的短段（05:29-05:29:32）不再当零长丢掉——它占的是
        # 这一分钟，给它一分钟宽，段才挂得上。真的起止同一秒（00:10-00:10 这种空壳）
        # 仍然返回 None：零长没有宽度，不编一个。
        if b_s > a_s:
            b = a + 1
        else:
            return None
    elif b < a:               # 跨零点：这一格从今天 23:5x 到明天 0:xx
        b += 1440
    return (d * 1440 + a, d * 1440 + b, c["page_key"])


# ---------------------------------------------------------------- 三层：正本一行

# 轴正本里的一行：- 23:20-00:15 [aef2fa70] 做了什么：…
# 2026-11-12 起段头多了「段号」（`- E 06:10:17-06:53:24 …`，行首 1~2 个字母），
# 号是可选的、且用非捕获组——后面按组号取值的地方一位都不许错。
# 2026-12-03（全审第 41 步第 1 条）：起止两端都可带显式日期
# （`- A 2026-11-20 22:02:22-2026-11-21 07:00:02 [aef2fa70] …`）。日期用非捕获组吃掉，
# 组号一位不动；哪一天仍由调用方给（文件名就是日期），跟原来「行里只写钟点」的口径一致。
# 只认行首那条（调用方先 strip），不认正文里顺带提到的时段——那样会把
# 「- [ ] 2026-11-07 20:00-20:30 [页]」这种待办行也算成轴行。
RE_LINE = re.compile(
    r"-\s*(?:%s[ \t]+)?(?:\d{4}-\d{2}-\d{2}[ \t]+)?"
    r"(\d{1,2})[:：](\d{2})(?:[:：](\d{2}))?\s*[-–—~至]\s*"
    r"(?:\d{4}-\d{2}-\d{2}[ \t]+)?"
    r"(\d{1,2})[:：](\d{2})(?:[:：](\d{2}))?\s*(?:\[([0-9a-fA-F]{6,12})\])?"
    % 轴册.段号式)


def of_line(day, line):
    """轴正本一行 -> 同一套坐标（与 parse 出口一致）。认不出返回空字段，不猜。

    day 由调用方给（文件名就是日期），行里写钟点和页号；带日期的行（跨天补行）
    也只认它两端的钟点，哪一天仍按文件名——2026-12-03 起这一条不再让带日期的行掉出去。
    行里没写页号时时间照样回，只是键为空——没页号就没有格子，宁缺不凑。
    """
    day = str(day or "").strip()[:10]
    if day_ord(day) is None:
        return {"day": day, "page": "", "start": "", "end": "", "span": "",
                "next_day": False,
                "at": "%s｜？（日期认不出，不解析）" % day, "page_key": ""}
    m = RE_LINE.match(str(line or "").strip())
    if not m:
        return {"day": day, "page": "", "start": "", "end": "", "span": "",
                "next_day": False,
                "at": "%s｜？（段头没解析出来）" % day, "page_key": ""}
    sh, sm, ss, eh, em, es, page = m.groups()
    a = "%02d:%s" % (int(sh), sm)                      # 起点分钟（给人看，旧形状）
    b = "%02d:%s" % (int(eh), em) + (":" + es if es else "")   # 止点留秒（旧形状）
    # 2026-12-03（全审第 43 轴第 7 条）：造键时起点也保住秒，08:00:01 与 08:00:09 不同键。
    a_full = a + (":" + ss if ss else "")
    span = "%s-%s" % (a, b)
    page = (page or "").lower()
    return {"day": day, "page": page, "start": a, "end": b, "span": span,
            "next_day": crosses_midnight(a, b),
            "at": "%s｜%s｜%s" % (day, page or "？", span),
            "page_key": make(day, page, "%s-%s" % (a_full, b))}
