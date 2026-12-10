# coding: utf-8
"""轴：读轴正本——给一天，把轴拆成段（段名 / 起止 / 会话号），轴归轴册。

# DECISION: 读轴从 册\页.py 原样搬进这一册 | when: 2026-11-13 | cause: 木木定「页只管页，轴归轴册」；页里不再自己解析轴文件

册里三条规矩照办：只 return、不 print、不 sys.exit、import 这一刻不干活；要路径只问 路径.py。
段边界只认轴正本（场地\\axis\\正本\\轴\\<天>.md），不读 记忆\\轴 那份镜像。

对外两个名字：

  读轴(天, 轴=None) -> {"段": [...], "原文": "...", "声明": [...]}
  轴路(天, 轴=None) -> 轴文件路径（页回「轴」那一格、报错时要用它，别再自己拼）

  「段」一个段一条，字段跟搬过来之前一字不差：
     {"号": "A", "起": datetime(+08:00), "止": datetime(+08:00), "会话": "aef2fa70",
      "段": "19.35-20.29", "无对话": False}
  止早于起的那种行是跨零点的：止的日期推到次日（`23:50-00:31` 的止是次日 00:31），
  段名照原样，一个字符都不改（2026-11-13 修：以前止留在当天，seq 窗口算不出区间）。
  但两头都写了日期时方向反了（起 `2026-12-02`、止 `2026-11-30`）不是跨零点，是轴写错了：
  当场抛 ValueError，不许把止推到次日糊成一个仍然倒置的窗口（2026-12-03 全审第 1 条）。
  「原文」轴文件全文；「声明」轴开头几行里声明的段数（形如「N 段」），没有就空列表。

出错只抛 ValueError / FileNotFoundError，消息是中文人话：
  · 天 不是 "YYYY-MM-DD"                -> ValueError
  · 轴文件不在（也没显式给 轴）          -> FileNotFoundError
  · 轴文件读不出来                       -> ValueError
"""
import datetime
import io
import os
import re

from . import 路径

TZ = datetime.timezone(datetime.timedelta(hours=8))  # 这台机器就是 Asia/Shanghai，跟页册一个口径

# 段号形状：全树只在这一处定义（2026-12-03 全审第 2 条）。1–3 个 ASCII 字母：
# 段表._号 到 702 段还是两位，703 起出 AAA；四个字母现实里到不了，不收。
# 读轴、认段、查看器、段行本都要问这里，不许各自再写一份 {1,2}／{1,3}。
段号式 = r"[A-Za-z]{1,3}"
RE_段号 = re.compile(r"^%s$" % 段号式)


def 是段号(字):
    """这段字是不是一个合法段号（合法范围只认 段号式 这一份）。"""
    return bool(RE_段号.match(str(字 or "").strip()))


段行_re = re.compile(
    r"^- (?:(%s)[ \t]+)?(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}):(\d{2})(?::(\d{2}))?-"
    r"(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}):(\d{2})(?::(\d{2}))?\s*\[([0-9a-fA-F]{8})\]"
    % 段号式
)
# 2026-11-21 14:48：跨天行两头带四位日期前缀（`- A 2026-11-20 22:02:22-2026-11-21 07:00:02 [sid]`）。
# 段行_re 那两个前缀写成不捕获组，好让已有的 group(1..8) 一个都不挪；要拿日期再配一次这一条。
段行日_re = re.compile(
    r"^- (?:%s[ \t]+)?(?:(?P<d1>\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}):(\d{2})(?::(\d{2}))?-"
    r"(?:(?P<d2>\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}):(\d{2})(?::(\d{2}))?\s*\[([0-9a-fA-F]{8})\]"
    % 段号式
)


# ---------------------------------------------------------------- 参数与路径

def _字(值, 名):
    """把参数收成干净字符串；类型不对就报人话。"""
    if isinstance(值, os.PathLike):
        return os.fspath(值)
    if not isinstance(值, str):
        raise ValueError("%s 得是字符串，你给的是 %r" % (名, 值))
    return 值


def _路径(值, 名):
    """参数里的路径：空串、类型不对都当场报，不猜。"""
    字 = _字(值, 名).strip()
    if not 字:
        raise ValueError("%s 是空的；要么不给（按默认位置），要么给一份真路径" % 名)
    return os.path.abspath(os.path.expanduser(字))


def _天(天):
    """天 -> "YYYY-MM-DD"。"""
    if isinstance(天, datetime.datetime):
        天 = 天.date()
    if isinstance(天, datetime.date):
        return 天.strftime("%Y-%m-%d")
    字 = _字(天, "天").strip()
    try:
        return datetime.datetime.strptime(字, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError('天 要写成 "YYYY-MM-DD"，你给的是 %r；例如 天="2026-11-12"' % (天,)) from None


def 轴路(天, 轴=None):
    """轴文件：显式给了就用它，否则读正本（场地\\axis\\正本\\轴\\<天>.md）。

    正本是段边界的真身，记忆\\轴 只是它的镜像副本——副本改了看不出来，所以这里只问正本。
    """
    天字 = _天(天)
    if 轴 is not None:
        return _路径(轴, "轴")
    return os.path.join(str(路径.轴正本()), "%s.md" % 天字)


# ---------------------------------------------------------------- 读轴

def 读轴(天, 轴=None):
    """给一天，把轴正本拆成段：段边界、轴里声明的段数、轴原文（主轴要照抄）。"""
    天字 = _天(天)
    路 = 轴路(天字, 轴)
    if not os.path.isfile(路):
        raise FileNotFoundError("轴文件不在：%s。一天的段边界只认轴正本（场地\\axis\\正本\\轴\\<天>.md）；"
                                "先确认这天有轴，或者用 轴=\"…\" 指一份" % 路)
    try:
        原文 = io.open(路, encoding="utf-8").read()
    except Exception as e:
        raise ValueError("读轴文件失败：%s（%s）" % (路, e)) from None
    d = datetime.datetime.strptime(天字, "%Y-%m-%d")
    声明 = []
    for 行 in 原文.split("\n")[:6]:
        m = re.search(r"(\d+)\s*段", 行)
        if m:
            声明.append(int(m.group(1)))
            break
    段们 = []
    for 行 in 原文.split("\n"):
        m = 段行_re.match(行)
        if not m:
            continue
        号, sh, sm, ss, eh, em, es, sid = m.groups()
        # 2026-11-21 14:48：跨天行两头可带四位日期前缀；带了就用那个日期，没带照旧按标题这一天。
        # 纯钟点行一个字不变（先按标题日拼，再按「止 < 起」折次日，跟原来同一口径）。
        md = 段行日_re.match(行)
        起日 = md.group("d1") if md and md.group("d1") else 天字
        止日 = md.group("d2") if md and md.group("d2") else 起日
        起d = datetime.datetime.strptime(起日, "%Y-%m-%d")
        止d = datetime.datetime.strptime(止日, "%Y-%m-%d")
        起 = datetime.datetime(起d.year, 起d.month, 起d.day, int(sh), int(sm), int(ss or 0), tzinfo=TZ)
        止 = datetime.datetime(止d.year, 止d.month, 止d.day, int(eh), int(em), int(es or 0), tzinfo=TZ)
        # 跨零点（2026-11-13 修的真口子）：轴行 `J 23:50:37-00:31:05` 的止是次日那一刻。
        # 止早于起就把止的日期推到次日；段名照原样（23.50-00.31），页的抬头也照原样。
        # 这条只管「止自己跨没跨日」，与「止点取同会话下一段起点（不含）」无关。
        if 止 < 起:
            # 2026-12-03 全审第 1 条：两头都写了日期就按写下来的日期算，方向反了是轴写错，
            # 不是跨零点。原来无脑 +1 天：起 12-02、止 11-30 只推到 12-01，仍是倒置窗口，
            # 就这么被当成合法段往下走。现在当场拒，别让错轴悄悄流进段表/页。
            if md is not None and md.group("d2"):
                raise ValueError(
                    "轴这一行起止方向反了：起 %s、止 %s；两头都写了日期就得前早后晚，"
                    "请先改轴（%s）"
                    % (起.strftime("%Y-%m-%d %H:%M:%S"), 止.strftime("%Y-%m-%d %H:%M:%S"),
                       行.strip()))
            止 = 止 + datetime.timedelta(days=1)
        段们.append({"号": 号 or "", "起": 起, "止": 止, "会话": sid.lower(),
                    "段": "%s.%s-%s.%s" % (sh, sm, eh, em),
                    "无对话": "这段时间没有对话" in 行})
    return {"段": 段们, "原文": 原文, "声明": 声明}


# ---------------------------------------------------------------- 段数声明（唯一的重算口）
# 那句「N 段」是派生件：底下有几根段行，它就该是几。2026-11-05 写 9 段而实际 10 段、
# 11-07 写 17 段而实际 18 段，都是后补了一行跨零点的段、声明没跟着改（2026-11-13 修）。
# 从此重算只走 写声明 这一个口：写轴那几条路写完都调它，读路用 核声明 复核，
# 五个地方各写一遍的旧做法不再增加了。
# 2026-11-15 起写正本只走这一个入口（共用.调("写正本")）：写声明 只算、不再自己写盘；
# 真要改那一行，就把校正过的那份行们连门房/四格钩子一起交给 写正本。钩子给不出 -> 拒，
# 数量守卫不是一扇能绕过门房与四格的小门。

_声明_re = re.compile(r"(\d+)\s*段")


def 数段(原文):
    """数轴原文里到底有几根段行（跟 读轴 一把尺：一根不少，欠账行/记号不算）。"""
    return sum(1 for 行 in (原文 or "").split("\n") if 段行_re.match(行))


def _声明位(原文):
    """开头六行里第一个「N 段」的 (行号, match)；跟 读轴 认声明是同一个窗口。"""
    for i, 行 in enumerate((原文 or "").split("\n")[:6]):
        m = _声明_re.search(行)
        if m:
            return i, m
    return None, None


def 写声明(天, 轴=None, 门房=None, 四格=None):
    """从实际段行数重算轴开头那句「N 段」，只改那个数字，别的一个字节都不动。

    2026-11-15 起写正本只走这一个入口：这函数不再自己写盘。
    声明本来就对、或者根本没有声明 -> 只回结论（改=False），一个字节不动；
    真要改那一行 -> 把校正过的那份行们交给 写正本（门房 → 四格 → 位置 → 数量），
    门房/四格 由调用方给，给不出就拒（抛 ValueError），不许静默放行。
    （落盘走 写正本 会把换行统一成 LF，跟 写一段 / land 这几条写路同一个口径。）

    → {"天","轴","改":bool,"旧":int|None,"新":int,"为什么":str}
    没有声明就不替它编一句（改=False，为什么说清）；真改了立刻读回核一遍，对不上抛 ValueError。
    """
    天字 = _天(天)
    路 = 轴路(天字, 轴)
    if not os.path.isfile(路):
        raise FileNotFoundError("轴文件不在：%s。段数只认轴正本（场地\\axis\\正本\\轴\\<天>.md）" % 路)
    try:
        原文 = io.open(路, encoding="utf-8", newline="").read()
    except Exception as e:
        raise ValueError("读轴文件失败：%s（%s）" % (路, e)) from None
    实际 = 数段(原文)
    行号, m = _声明位(原文)
    if m is None:
        return {"天": 天字, "轴": 路, "改": False, "旧": None, "新": 实际,
                "为什么": "轴开头没有「N 段」那句声明，不替它编"}
    旧 = int(m.group(1))
    if 旧 == 实际:
        return {"天": 天字, "轴": 路, "改": False, "旧": 旧, "新": 实际,
                "为什么": "声明跟实际段数已经一致"}
    行们 = 原文.split("\n")
    行 = 行们[行号]
    行们[行号] = 行[:m.start(1)] + str(实际) + 行[m.end(1):]
    if 门房 is None or 四格 is None:
        raise ValueError("写声明 不再自己写盘：%s 开头写 %d 段、实际 %d 段，要改这一行必须走"
                         "「写正本」（门房 + 四格）；调用方给不出钩子就拒" % (路, 旧, 实际))
    根 = os.path.dirname(os.path.dirname(路))
    该写 = os.path.join(根, "轴", 天字 + ".md")
    if os.path.abspath(该写) != os.path.abspath(路):
        raise ValueError("写声明 只认 <轴根>\\轴\\<天>.md 这一份正本；你给的 轴=%s 不是它（该写 %s）"
                         % (路, 该写))
    # 函数内 import：轴写 反过来 import 本册，顶层 import 会绕成环；调用这一刻两边都装好了。
    from .. import 注册
    try:
        码, 话 = 注册.调("写正本", 天字, 行们, 缘由="写声明校正", 轴根=根,
                         门房=门房, 四格=四格)
    except KeyError:
        raise ValueError("写正本 没在注册表里，段数声明不许自己写盘：%s" % 路) from None
    if 码:
        raise ValueError("写声明 校正没落盘（码 %d）：%s" % (码, 话))
    回 = 读轴(天字, 路)
    if (回["声明"] and 回["声明"][0] != 实际) or len(回["段"]) != 实际:
        raise ValueError("写完回读对不上：%s 声明 %r、解析出 %d 段，应为 %d 段"
                         % (路, 回["声明"], len(回["段"]), 实际))
    return {"天": 天字, "轴": 路, "改": True, "旧": 旧, "新": 实际, "为什么": ""}


def 核声明(天, 轴=None):
    """写路的闸：声明跟实际段行数一致就 return 实际段数，不一致抛 ValueError。

    没写声明的老轴不算不一致（那是「没声明」，不是「声明错了」）——不替它编，也不拦。
    """
    果 = 读轴(天, 轴)
    实际 = len(果["段"])
    if 果["声明"] and 果["声明"][0] != 实际:
        raise ValueError("%s 段数对不上：轴里写 %d 段，实际 %d 段（%s）"
                         % (_天(天), 果["声明"][0], 实际, 轴路(天, 轴)))
    return 实际
