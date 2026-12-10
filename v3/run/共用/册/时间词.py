# coding: utf-8
"""时间词：一句话里说的是哪一天、哪个时段、哪个钟点。

为什么要单独成册（2026-11-13）：这本来长在 route.py 里，可 切句 也要它——切句一
import route，册就反过来咬工地根上那份路由，主程序那条路上根本 import 不到 route。
而且「认一句话里的时间」本来就是所有屋都要先吃的底料（木木 2026-11-12 那条：
咀嚼层归库层），不是路由一家的私产。现在这里只有一张表、两把尺，谁都能问。

三样东西：parse_time 认日期，parse_hours 认时段/钟点，HOURS 是时段那张表。

2026-11-15 加了未来那一套：parse_time 仍然只认过去的日子（一个字没动），未来词走
反查窗(q)——它不算未来是哪天，算的是「说这句话的那天是哪天」，回来的是一段往回翻
的窗口。数字日期(q) 把「16号」这种数字形原样挑出来，好让检索拿它当内容词再查一遍。
"""
import datetime
import re

TODAY = ("今天", 0)
# 顺序必须按名字长度降序：「前天」是「大前天」的子串，短的先匹配就把长的吃掉
# （2026-11-02 代码审查抓出来的）。
# DECISION: 时间词按名字长度降序匹配 | when: 2026-11-02 | cause: 做歪的
NAMES = [("大前天", 3), ("今天", 0), ("昨天", 1), ("前天", 2)]
# 「日 + 时段」这类合成词：parse_time 只认今天/昨天/前天/大前天，parse_hours 认「晚上」
# 却不认「今晚」。它们确实是时间词（木木 2026-11-17 07:46 点名的例子是「今晚说的那个」），
# 所以单独列这张小表。它不是检索词表，只给切词按档用（2026-11-30 词分三档）。
合成词 = ("今晚", "昨晚", "今早", "今晨", "昨夜", "前晚", "明晚", "昨儿", "今儿", "明儿",
          "刚才", "这会儿")
RE_NDAY = re.compile(r"(\d+)\s*天前")
RE_CN_DATE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]")
# 不带月份的说法：「6号晚上九点那段」「6 号」——2026-11-07 补。
# 线上口语几乎不说月份（今天 11-07，说「6号」就是昨天），原来只认「11月6日」，
# 于是「6号晚上九点那段干了什么」被判成「没说日期」，掉回普通检索。
RE_BARE_DAY = re.compile(r"(?<![\d月\-])(\d{1,2})\s*[日号](?!\d)")
RE_LAST = re.compile(r"最近|上次|上回|前几天|这几天|本周|这个星期|上周|上星期")


def parse_time(q, 今天=None):
    """返回(label, dates)；今天只供按原消息日期解释相对时间，默认行为不变。

    2026-12-03 全审第 3 条：原来命中第一个名字就 return，一句里说「昨天和 11 月 2 日」
    也只回一天。现在把能认出的日期**全收**进 dates（按出现顺序、去重），label 仍取最先
    认到的那个——老调用方拿 label 去找它在原句里的位置，不能被拼成一长串。
    """
    now = 今天 or datetime.date.today()
    q = q or ""
    找到 = []        # [(起点, label, [日期…])]，最后按起点排
    用过 = []        # 已认掉的字符区间；长词先吃，免得「大前天」又被「前天」吃一遍

    def 空着(a, b):
        return all(b <= x or a >= y for x, y in 用过)

    def 记(a, b, label, dates):
        用过.append((a, b))
        找到.append((a, label, dates))

    # 相对名：按名字长度降序（「大前天」先于「前天」），同一种说法出现几次认几次。
    for name, back in sorted(NAMES, key=lambda _项: -len(_项[0])):
        起 = 0
        while True:
            i = q.find(name, 起)
            if i < 0:
                break
            if 空着(i, i + len(name)):
                记(i, i + len(name), name,
                  [(now - datetime.timedelta(days=back)).isoformat()])
            起 = i + len(name)

    for m in RE_NDAY.finditer(q):
        back = int(m.group(1))
        if 0 <= back <= 400 and 空着(m.start(), m.end()):
            记(m.start(), m.end(), "%d天前" % back,
              [(now - datetime.timedelta(days=back)).isoformat()])

    for m in RE_CN_DATE.finditer(q):
        if not 空着(m.start(), m.end()):
            continue
        mo, dy = int(m.group(1)), int(m.group(2))
        try:
            d = datetime.date(now.year, mo, dy)
            if d > now:  # 说「3月5日」而现在是 11 月，指的是今年三月已经过去了才对
                d = datetime.date(now.year - 1, mo, dy)
        except ValueError:
            continue
        记(m.start(), m.end(), m.group(0), [d.isoformat()])

    for m in RE_BARE_DAY.finditer(q):
        if not 空着(m.start(), m.end()):
            continue
        dy = int(m.group(1))
        if not 1 <= dy <= 31:
            continue
        try:
            d = datetime.date(now.year, now.month, dy)
            if d > now:
                # 说的是这个月里还没到的那天，那就是上个月的同一个日号
                p = now.replace(day=1) - datetime.timedelta(days=1)
                d = datetime.date(p.year, p.month, dy)
        except ValueError:
            continue
        记(m.start(), m.end(), m.group(0), [d.isoformat()])

    # 完整日期先认，后面的「11-02」才不会把 2026-11-02 里面那半截再算一遍。
    for m in re.finditer(r"(\d{4})-(\d{1,2})-(\d{1,2})", q):
        if not 空着(m.start(), m.end()):
            continue
        try:
            # 必须真校一遍："2026-99-99" 原样返回的话，库里查不到，会被伪装成
            # 「那段时间没有记录」——假空档（2026-11-02 代码审查抓出来的）。
            d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        记(m.start(), m.end(), m.group(0), [d.isoformat()])

    for m in re.finditer(r"(?<!\d)(\d{1,2})-(\d{1,2})(?!\d)", q):
        if not 空着(m.start(), m.end()):
            continue
        # 「11-02」这种写法必须认（2026-11-05 补的）。线上和现场全用这个写法，
        # 我原来只认「11月2日」和「2026-11-02」，于是「11-02 我们聊了什么」被判成
        # 「没说日期」——那不是没记录，是我没认出他说的是哪天。
        mo, dy = int(m.group(1)), int(m.group(2))
        try:
            d = datetime.date(now.year, mo, dy)
            if d > now:          # 说的是今年还没到的那天，那就是去年的
                d = datetime.date(now.year - 1, mo, dy)
        except ValueError:
            continue
        记(m.start(), m.end(), m.group(0), [d.isoformat()])

    for m in re.finditer(r"上周|上星期", q):
        if not 空着(m.start(), m.end()):
            continue
        # 上周一到周日
        start = now - datetime.timedelta(days=now.weekday() + 7)
        记(m.start(), m.end(), "上周",
          [(start + datetime.timedelta(days=i)).isoformat() for i in range(7)])

    if not 找到:
        if RE_LAST.search(q):
            return "最近", None  # 说不出具体哪天，只标记「有时间意图」
        return None, None

    找到.sort(key=lambda _项: _项[0])
    label = 找到[0][1]
    dates = []
    for _a, _名, 日们 in 找到:
        for d in 日们:
            if d not in dates:
                dates.append(d)
    return label, dates


# ---------------------------------------------------------------- 未来词（2026-11-15）

# 为什么要有这一套：上面的 NAMES 只认「今天/昨天/前天/大前天」，句子里说「明天/下周/
# 以后」一个都不认。未来题于是只有两条路：被当成「没说日期」掉进全量检索、撞上
# 「以前讨论过这道题」的旧记录（自己撞自己），或者干脆闭嘴。
#
# 未来词不能当日期筛子用：往后的日子轴上根本不会有行，拿它去筛只会筛出空，再把
# 「那天还没来」说成「那天没记录」。它反过来是一把尺子——「这句话是哪天说的」：
# 今天说「明天开会」，这话只可能是今天说的；说「16 号」的，最多是最近一个月说的；
# 说「以后/将来」的，只可能是以前讲过。所以下面这张表给的是**往回翻的窗口**，
# 不是未来那一天的日期（木木 2026-11-15 01:53 用「我 16 号有个会」这个例子定的）。
FUTURE = [("大后天", 4), ("下星期", 7), ("下个月", 30), ("接下来", 7), ("一会儿", 7),
          ("后天", 4), ("明天", 3), ("明日", 3), ("明年", 30), ("下周", 7),
          ("下月", 30), ("往后", 7), ("今后", 7), ("以后", 7), ("将来", 7),
          ("未来", 7), ("待会", 7), ("等会", 7), ("一会", 7)]
# 跟 NAMES 同一条规矩：按名字长度降序。「大后天」里有「后天」、「一会儿」里有「一会」，
# 短的先匹配就把长的吃掉（2026-11-02 那次代码审查抓的就是这个毛病）。
# 表里已经按长的写在前面；遍历时再排一遍是双保险——排序放在函数里做，不在模块级做，
# 因为册 import 的那一刻不许干活（尺二量这个，2026-11-15 跑尺五就被抓了一次）。

# 「下周三」这种不是一张表能装下的：它是一个能算出具体哪天的说法，先单独认。
RE_下周几 = re.compile(r"下(?:个)?(?:周|星期|礼拜)\s*([一二三四五六日天])")
_周几 = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7}

# 说不出具体日的那些：往后的事，只可能以前跟我讲过。
_模糊未来 = ("以后", "将来", "未来", "接下来", "往后", "今后", "待会", "等会", "一会", "一会儿")


def _往回(今天, 天数):
    """往回 天数 天（含今天），今天排最前面：最近说过的话最可能就是这一句。"""
    return [(今天 - datetime.timedelta(days=i)).isoformat() for i in range(天数)]


def _数字日(q, 今天=None):
    """问句里那些「数字形」的日期，以及它指的是哪一天：「16号」「16日」「12月5日」。

    为什么要把它们单独挑出来（木木 2026-11-15 01:53）：他说「我 16 号那个会」，
    原文里他写的大概就是「16 号」这三个字——只拿「开会」去查，那一段就漏了。
    认出来的日子按「最近的那个」算：说「16 号」而今天是 15 号，那就是明天；
    说「1 号」而今天是 15 号，就是这个月 1 号（已经过去了）。跨月、跨年的猜测
    在这里不硬猜——猜错一天，窗口就整个偏了。
    """
    今天 = 今天 or datetime.date.today()
    out = []
    for m in RE_CN_DATE.finditer(q or ""):
        try:
            d = datetime.date(今天.year, int(m.group(1)), int(m.group(2)))
        except ValueError:          # 「2月30日」这种根本不存在的日子，不算数
            continue
        out.append((m.group(0), d))
    for m in RE_BARE_DAY.finditer(q or ""):
        dy = int(m.group(1))
        if not 1 <= dy <= 31:
            continue
        try:
            d = datetime.date(今天.year, 今天.month, dy)
        except ValueError:
            continue
        out.append((m.group(0), d))
    return out


def 数字日期(q):
    """问句里那些**指往后**的数字形日期，原样返回（「16号」「12月5日」）。

    「原句 + 数字形一起交给检索」用的就是它：原句里有「16 号」这三个字，
    但检索按词切的时候它容易被当成噪声剥掉，所以要单独再递一份。
    """
    今天 = datetime.date.today()
    return [原样 for 原样, d in _数字日(q, 今天) if d > 今天]


def 反查窗(q):
    """未来词 → 「这句话是哪天说的」往回窗口。返回 (label, dates, 说明)。

    没有未来词就返回 (None, None, "")：过去的事照样走 parse_time，两边不打架。
    dates 一律是今天以前的日历天（含今天，从近到远），交给 时间片 现成那套日子筛。
    窗口都不大：往后的事，只有他以前讲过我才知道，翻太远等于全库搜一遍。
    """
    q = q or ""
    今天 = datetime.date.today()

    # 「下周三」能算出具体哪一天，先认它——不然会被下面的「下周」当成「最近 7 天」。
    m = RE_下周几.search(q)
    if m:
        周 = _周几.get(m.group(1))
        下周一 = 今天 + datetime.timedelta(days=(7 - 今天.weekday()) or 7)
        那天 = 下周一 + datetime.timedelta(days=周 - 1)
        窗 = _往回(今天, 30)
        return (m.group(0), 窗,
                "「%s」指的是 %s，往后的轴不会有行；这话只可能是最近 30 天（%s 到 %s）里说的，"
                "所以往回翻这一个月。要答它，只能看你当时是怎么讲的。"
                % (m.group(0), 那天.isoformat(), 窗[-1], 窗[0]))

    for 词, 天数 in sorted(FUTURE, key=lambda _项: -len(_项[0])):
        if 词 not in q:
            continue
        窗 = _往回(今天, 天数)
        if 词 in _模糊未来:
            说明 = ("「%s」说不出具体哪一天：往后的事，只有你以前跟我讲过，我这里才有。"
                    "这话只可能是以前说的，所以先往回翻最近 %d 天（%s 到 %s）。"
                    % (词, 天数, 窗[-1], 窗[0]))
        elif 词 in ("下个月", "下月", "明年"):
            说明 = ("「%s」不是一个具体日，往后的轴不会有行；这话只可能是最近 %d 天"
                    "（%s 到 %s）里说的（再往前就不翻了，翻太长等于全库搜一遍）。"
                    "要答它，只能看你当时是怎么讲的。" % (词, 天数, 窗[-1], 窗[0]))
        else:
            说明 = ("「%s」是往后的日子，往后的轴不会有行；这话只可能是最近 %d 天"
                    "（%s 到 %s）里说的，所以往回翻这几天。要答它，只能看你当时是怎么讲的。"
                    % (词, 天数, 窗[-1], 窗[0]))
        return 词, 窗, 说明

    # 数字形的未来日：「16号」「12月5日」。它比「明天」远，窗口按一个月算。
    for 原样, d in _数字日(q, 今天):
        if d <= 今天:
            continue
        窗 = _往回(今天, 30)
        return (原样, 窗,
                "「%s」是往后的日子（%s），往后的轴不会有行；这话只可能是最近 30 天"
                "（%s 到 %s）里说的，所以往回翻这一个月。要答它，只能看你当时是怎么讲的。"
                % (原样, d.isoformat(), 窗[-1], 窗[0]))
    return None, None, ""


HOURS = [("凌晨", 0, 6), ("早上", 5, 10), ("早晨", 5, 10), ("上午", 6, 12),
         ("中午", 11, 14), ("下午", 12, 18), ("傍晚", 17, 20), ("晚上", 18, 24),
         ("夜里", 20, 24), ("深夜", 22, 24)]

# 具体钟点：「九点」「9点」「晚上九点」「下午三点半」——2026-11-07 补。
# 原来只有「上午/下午/晚上」这种大段，`晚上九点` 会被当成 18–24 点整段，
# 问「九点那段干了什么」就等于没听见「九点」。钟点比时段精确，要先认它。
RE_CLOCK = re.compile(
    r"(上午|早上|早晨|中午|下午|傍晚|晚上|夜里|深夜|凌晨)?\s*"
    r"(\d{1,2}|十[一二]?|[一二三四五六七八九])\s*[点時时](半)?")
CN_HOUR = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
           "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12}


def parse_hours_ex(q):
    """parse_hours 的完整版：(起, 止, 次日)。

    2026-12-03 全审第 44 条：24 点（含 24 点半）折成 0 点起的时候，「折过」这件事原来就丢了——
    说的明明是次日，读出来只剩一个 0 点。折过的这里记 True，让上层能标出「次日」。
    「三点半」这种半小时也照原样留浮点，不截断；不折的时候 次日 恒 False。
    """
    m = RE_CLOCK.search(q or "")
    if m:
        word, hh, half = m.group(1) or "", m.group(2), m.group(3)
        h = CN_HOUR.get(hh)
        if h is None and str(hh).isdigit():
            h = int(hh)
        if h is not None and 0 <= h <= 24:
            if word in ("下午", "傍晚", "晚上", "夜里", "深夜") and h < 12:
                h += 12
            elif word == "中午" and h < 11:
                h += 12
            elif word == "凌晨" and h == 12:
                h = 0
            if half:                 # 「三点半」＝ 03:30 起一小时的窗（第 4 条）
                h += 0.5
            次日 = False
            if h >= 24:              # 24 点（含 24 点半）折成次日 0 点，不许压成 23 点
                h -= 24
                次日 = True
            h = max(0, min(23.5, h))
            return h, min(24, h + 1), 次日
    for name, a, b in HOURS:
        if name in (q or ""):
            return a, b, False
    return None


def parse_hours(q):
    """问题里说了时段（上午/下午/晚上）或钟点（九点）就返回小时范围，左闭右开。"""
    got = parse_hours_ex(q)
    return (got[0], got[1]) if got else None
