# coding: utf-8
"""弯：判弯与排异——坐标算不算得出、弯了的整批往哪儿落。

# DECISION: 判弯 / 落排异 从 工地\pages.py 的 cut() 里原样搬进册 | when: 2026-11-13 | cause: 木木定「内核只在册里一份」；pages.py 归档，判弯/排异搬到这儿
# DECISION: 玻璃映射 / 读排异 / 数排异 从根上的 弯管.py / reject.py 搬进册 | when: 2026-11-13 | cause: 查看器 / 鸣铃 / 自查 这三个活口还在按老名字叫，活口一律改走 共用.调()，名字只留册里一份

判弯 = 弯管.judge_page（页键造不造得出、过夜段）+ span_minutes + 跨零点 >40 分钟那条分档；
落排异 = pages.cut() 里「弯了」那一段（三份原文 → 一个批号 → 五样登记 / 入库单 / 回执 / 日报）。
理由文案、字段形状、判据一个字都没改；只把 config.* 换成 路径.py 的数量（册里不许 import 根上的 config）。

根上的 弯管.py / reject.py 还在，没删：拆骨是另一刀的事，这一刀只保证 V3 活口一个都不走老名字。
"""
import datetime
import json
import os
import re

from . import 回话
from . import 键 as K
from . import 路径


# 册里不许 import 根上的 config。搬过来的代码里写着 config.ROOT / config.WS / config.MEM / config.LAB，
# 给一个只读的小壳，值全部问 路径.py——「路径只问 册\路径.py」那条规矩没破。
class _配置:
    ROOT = os.fspath(路径.场地())
    WS = os.fspath(路径.根())
    # 2026-11-14 06:31 复审挑出：这儿原来问的是 路径.记忆()（工作区根下那份正本），
    # 搬过来的代码要的是拔脐带以后 V3 自己抄的那份——老 config.MEM 就是它，而且同样认
    # ERXIA_MEM。只有 路径.记忆柜() 是同口径物；换错会把玻璃里的「原文在」指到正本上
    # （_page_dir:863 的兜底、排异目录:1450 都读这个值）。
    MEM = os.fspath(路径.记忆柜())
    LAB = os.fspath(路径.沙箱())


config = _配置

KIND_IN = "入骨"
KIND_OUT = "排异"
KIND_UNK = "判不了"
# 一批里有哪几样产物。木木 2026-11-08 22:10：弯的一批不只是轴——时间轴、我问你答、
# 当时的思考、还有接力，**全都是弯的**，要一起塞进库。少一样就不算整批。
PRODUCTS = ("轴", "问", "答", "思考", "接力")

WHY_BENT = "弯管"          # 跨夜/时间往回走，整批进库，带原文
WHY_AXIS_GAP = "轴缝"       # 本该有会话坐标却算不出来（那 93 段），带原文
WHY_NO_START = "起点算不出"  # 兜底起点或无法兜底，不一定带原文
WHY_COVER = "覆盖冲突"       # 起点落在已占的那一段里
WHY_BOUND = "段界被占"       # 码 10
WHY_NOREC = "无记录"         # 码 11
WHY_KINDS = (WHY_BENT, WHY_AXIS_GAP, WHY_NO_START, WHY_COVER, WHY_BOUND, WHY_NOREC)
NEED_ORIGIN = (WHY_BENT, WHY_AXIS_GAP)

# 时长口径（木木 2026-11-09 06:13 定死，压过 6.6 的「不限时长」）：
# 一小时是报警线不是刀；>120 分钟才算过夜段、才判弯。零长不再判弯。
DUR_ALARM = 60
DUR_NIGHT = 120
# 断开阈值（木木 2026-11-12 00:50 定）：相邻两拍隔超过 60 分钟就算断开。
DUR_GAP = 60
# 跨零点分档（木木 2026-11-11 06:40 定，压过 06:13 那条 60~120 例外）。
CROSS_LIMIT = 40
# 轴摘要的汉字上限（pages.py 里原来叫 DIGEST_LIMIT）。
DIGEST_LIMIT = 360

# ---------------------------------------------------------------- 排异账（reject.py 搬过来）
ITEM_BLOCK = "block"        # 拒绝
ITEM_SKIP = "land-skip"     # 认不到段、当场跳过（欠账）
# 2026-12-05 外审洞二：写轴的「判断不了」按原因分三种 kind，仍要进这张欠账表。
# 只认 ITEM_SKIP 的话这三类会被静默漏掉——不是不记，是记了没人看见。
SKIP_KINDS = (ITEM_SKIP, "无目标", "目标不唯一", "归属天空")
ITEM_BENT = "bent"          # 排异批次账：弯了塞不进去的那些（五样整批入册）

KIND_REFUSE = "拒"
KIND_DEBT = "欠"
KIND_UNNOTED = "欠没记"
KIND_GATE = "闸"
KIND_BLANK = "空白"
KIND_BENT = "排异库"

_NO_TIME = 10 ** 9          # 起点认不出时排最后：不许冒充 00:00

CODE_FOLDER_TAKEN = 10
CODE_NO_RECORDS = 11

类别 = {"拒": KIND_REFUSE, "欠": KIND_DEBT, "欠没记": KIND_UNNOTED,
        "闸": KIND_GATE, "空白": KIND_BLANK, "排异库": KIND_BENT}


# ====================================================================
# 从 弯管.py 搬来的（原文照抄）
# ====================================================================


def _ledger(path=None):
    """账本位置。试车时用 ERXIA_BENT 指到临时文件，免得把考题写成真账。

    路径不在 import 那一刻算（那算「import 时干活」），用的时候现拼。
    """
    return (path or os.environ.get("ERXIA_BENT")
            or os.fspath(路径.排异批次()))


def _receipt(path=None):
    """回执位置。试车同样可以指走（ERXIA_RCPT）。

    给下游的那份回执（木木 2026-11-09 00:41 要的第三样）：一批一句，写在账本旁边。
    下游读到 status=作废 / normal=false 就知道「这批没进正路」，不许当它已经入库。
    """
    return (path or os.environ.get("ERXIA_RCPT")
            or os.fspath(路径.排异回执()))


def _daily_dir(path=None):
    """给人看的日报落在轴旁边，跟排异时间轴.py 那张视图同一家（工作区，不是沙箱记忆）。"""
    return (path or os.environ.get("ERXIA_DAILY")
            or os.fspath(路径.排异日记()))


def _clock_dir(path=None):
    """钟索引目录。试车用 ERXIA_CLOCK 指到临时目录，别读真钟。

    一天一个文件，只服务轴守卫（验段起止），别读原文。
    """
    return (path or os.environ.get("ERXIA_CLOCK")
            or os.fspath(路径.钟目录()))


def _same_sid(a, b):
    """会话号前八位对全号：钟里写 aef2fa70，这边常给 sid8。"""
    a, b = str(a or "").strip().lower(), str(b or "").strip().lower()
    return bool(a and b) and (a == b or a.startswith(b) or b.startswith(a))


def _read_clock(day, sid, path=None):
    """读一天的钟索引，只留这个会话的拍。

    回 (拍表, 读不到的原因)；读到了原因就是空串。拍表里一条是
    (连续数轴上的分钟, "HH:MM:SS")。没这一天、没有段头、没有这个会话、
    这个会话一拍都没有——都算读不到，照实写原因，不拿猜的顶上。
    """
    p = os.path.join(_clock_dir(path), "%s.txt" % str(day))
    base = K.point(day, "00:00")
    if base is None:
        return [], "%r 不是一天" % (day,)
    out, cur, heads, matched = [], "", 0, False
    try:
        with open(p, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                m = re.match(r"^\[([0-9A-Za-z]{2,16})\]", s)
                if m:
                    cur = m.group(1)
                    heads += 1
                    matched = matched or _same_sid(cur, sid)
                    continue
                m = re.match(r"^(\d{1,2}):(\d{2}):(\d{2})\s+\S+", s)
                if not m or not _same_sid(cur, sid):
                    continue
                out.append((base + int(m.group(1)) * 60 + int(m.group(2))
                            + int(m.group(3)) / 60.0,
                            "%02d:%02d:%02d" % (int(m.group(1)), int(m.group(2)),
                                                int(m.group(3)))))
    except (OSError, UnicodeDecodeError):
        return [], "%s 没有钟索引" % day
    if heads == 0:
        return [], "%s 的钟索引读不出（没有段头）" % day
    if not matched:
        return [], "%s 的钟里没有会话 %s" % (day, sid or "？")
    if not out:
        return [], "%s 的钟里会话 %s 没有拍" % (day, sid)
    return out, ""


def measure_span(day, sid, span, path=None):
    """这一段「有材料」的时长（分钟）：拿钟索引的拍去量，不拿钟面起止差。

    相邻两拍隔超过 DUR_GAP 分钟就算断开，把这一段切成若干连续块，只量最长那一块
    的首拍到末拍。钟读不到（没这天、没这个会话、段内不足两拍、文件坏）就 fail-open：
    回钟面起止差，并在 why 里注明「没有钟可用，按钟面算」。不抛异常。

    回 dict：clock / minutes / face / breaks / blocks / ticks / first / last /
    longest_first / longest_last / why。breaks = 断开的次数。
    """
    face = span_minutes(span)
    parts = str(span or "").split("-", 1)
    m0 = K.minute(parts[0]) if len(parts) == 2 else None
    m1 = K.minute(parts[1]) if len(parts) == 2 else None
    if face is None or m0 is None or m1 is None:
        return {"clock": False, "minutes": 0, "face": 0, "breaks": 0, "blocks": 0,
                "ticks": 0, "first": "", "last": "", "longest_first": "",
                "longest_last": "", "why": "钟面认不出 %r" % (span,)}
    face = int(face)

    def _fallback(why):
        return {"clock": False, "minutes": face, "face": face, "breaks": 0,
                "blocks": 1, "ticks": 0, "first": "", "last": "",
                "longest_first": "", "longest_last": "",
                "why": "%s，没有钟可用，按钟面算" % why}

    base = K.point(day, "00:00")
    if base is None:
        return _fallback("%r 不是一天" % (day,))
    start = base + m0
    cross = m1 < m0                     # 跨零点：止点在数轴上落到第二天
    end = base + m1 + (1440 if cross else 0)

    raw, why = _read_clock(day, sid, path)
    if why:
        return _fallback(why)
    if cross:
        try:
            nxt = (datetime.date.fromisoformat(str(day))
                   + datetime.timedelta(days=1)).isoformat()
        except ValueError:
            return _fallback("%r 不是一天" % (day,))
        raw2, why2 = _read_clock(nxt, sid, path)
        if why2:
            return _fallback("跨零点的后半段：%s" % why2)
        raw = raw + raw2                # 后一天的拍本来就是它自己那天的数轴值

    # 止点那一分钟也算这一段（06:37-17:38 收到 17:38:59），下一分钟起不算。
    clip = [(t, s) for (t, s) in raw if start <= t < end + 1]
    if len(clip) < 2:
        return _fallback("段内只有 %d 拍" % len(clip))

    blocks, cur = [], [clip[0]]
    for prev, now in zip(clip, clip[1:]):
        if now[0] - prev[0] > DUR_GAP:
            blocks.append(cur)
            cur = [now]
        else:
            cur.append(now)
    blocks.append(cur)
    longest = max(blocks, key=lambda b: b[-1][0] - b[0][0])
    return {"clock": True,
            "minutes": int(round(longest[-1][0] - longest[0][0])),
            "face": face, "breaks": len(blocks) - 1, "blocks": len(blocks),
            "ticks": len(clip), "first": clip[0][1], "last": clip[-1][1],
            "longest_first": longest[0][1], "longest_last": longest[-1][1],
            "why": ""}


def span_minutes(span):
    """一段起止占多少分钟（跨零点按连续数轴算）。认不出回 None。"""
    a = str(span or "").split("-", 1)
    if len(a) != 2:
        return None
    m0, m1 = K.minute(a[0]), K.minute(a[1])
    if m0 is None or m1 is None:
        return None
    return (m1 - m0) if m1 >= m0 else (1440 - m0 + m1)


def judge_page(day, sid="", span=""):
    """这一批的坐标算不算得出：回 (页键, 弯的理由)。没弯就是 (页键, "")。

    判据照木木 2026-11-09 06:13 定死的时长口径（这一条压过 6.6 的「跨零点不算弯、
    不限时长」），量法照木木 2026-11-12 00:50 改过的那一条：
      · 段长按钟索引的拍量，不按钟面起止差——中间没有拍的休息不算段长；
        相邻两拍隔超过 DUR_GAP（60 分钟）就断开，只量最长一截（measure_span）；
      · 一小时是**报警线，不是刀**：一小时以内（含）正常纯聊整段放行，只过这道闸；
      · 60 到 120 分钟：整段留着、当场报一句「尾巴超了一小时线」、记一笔，**不判弯**；
      · 超过 120 分钟（含跨夜超过两小时）：这才叫**过夜段**，判弯、整批进排异，
        并且要单独拿出来说事；
      · 零长（起止同一分钟）判不判弯不归这里，归门房（写轴门口那道闸，靠「前面有没有段」判，见 册\门房.py）；
      · 「键造不出」（日期/页号/起止有一半认不出）照样判弯，这条不动。
      · 钟索引读不到就 fail-open 按钟面算，理由里注明，不许因此退 1 或崩。

    认不出就是认不出，不许回落 0:00，也不许外推一分钟顶上去（WB 6.7）。
    """
    pk = K.make(day, sid, span)
    if not pk:
        return "", ("页键造不出：日期 %r、页号 %r、起止 %r——有一样认不出，坐标不成立"
                   % (day, sid, span))
    m = measure_span(day, sid, span)
    mins = int(m.get("minutes") or 0)
    if mins > DUR_NIGHT:
        if m.get("clock"):
            if m.get("breaks"):
                head = ("过夜段：最长一截连着聊了 %d 分钟（%s–%s，中间断了 %d 次），"
                        "超过 %d 分钟"
                        % (mins, m.get("longest_first"), m.get("longest_last"),
                           m.get("breaks"), DUR_NIGHT))
            else:
                head = "过夜段：连续聊了 %d 分钟，超过 %d 分钟" % (mins, DUR_NIGHT)
        else:
            head = ("过夜段：钟面起止 %d 分钟（%s），超过 %d 分钟"
                    % (mins, m.get("why") or "没有钟可用，按钟面算", DUR_NIGHT))
        return pk, (head + "——一天一轴摆不进它，坐标上摆不平；所以单独立个案说一声"
                           "（正文一个字不动、一段不切、一条不删），不是说这段聊天有问题")
    return pk, ""


def _batch_ids(path):
    """账里已经用过的批号。读不出来就当没有——起号不许因为读不到账就卡住。"""
    out = set()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    b = str(json.loads(line).get("batch") or "")
                except ValueError:
                    continue
                if b:
                    out.add(b)
    except OSError:
        pass
    return out


def next_batch_id(sid="", day="", start="", path=None):
    """给整批起个号：<会话>-<哪天>-<钟点>，撞了再加 -2、-3。

    号是程序给的，不靠人记得（木木 22:10：五样得有一个批号串起来）。
    三段都指同一个坐标，所以以后光看号就知道这一批是哪一段、哪一刻。
    """
    seg = [str(sid or "").strip()[:8],
           str(day or "").strip(),
           str(start or "").strip().replace(":", "")]
    base = "-".join(x for x in seg if x)
    if not base:
        base = datetime.datetime.now().strftime("%m%d-%H%M")
    used = _batch_ids(_ledger(path))
    if base not in used:
        return base
    n = 2
    while "%s-%d" % (base, n) in used:
        n += 1
    return "%s-%d" % (base, n)


def batch_mark(batch_id, items, why, batch_path=None, kind=WHY_BENT, info=None, 告警=None):
    """整批入册：轴 / 问 / 答 / 思考 / 接力，一个批次号串起来，一条一样。

    items: [{"role": "问", "anchor": "aef2fa70-1175"}, …]。role 必须在 PRODUCTS 里，
    不在册当场拒——「少塞了一样」和「不知道怎么称呼那样」都会让以后捞不齐。
    缺了哪几样不拦着写（真缺就该补），但在返回值里点名，让调用方看得见。

    info: 这一批的坐标与落点 {day, span, sid, dir}。**要给**——只留一个批号的话，
    日报就答不出木木那句「今天弯了几次、为什么弯」。
    """
    if kind not in WHY_KINDS:
        raise ValueError("排异原因不在册：%r" % (kind,))
    if kind != WHY_BENT:
        # 木木 2026-11-08 22:12：整批入册**只会发生一种情况**——这一批是弯的。
        # 轴没写、起点算不出这些，接力 / 我问你答 / 思考会按轴自动往后排，是机械切割；
        # 唯独弯管最特殊，必须整个存。所以别的类别不许走这条路，只落它自己那一条。
        raise ValueError("整批入册只给弯管用：%s 那类按轴自动排，不整批存" % kind)
    roles = [str(it.get("role") or "") for it in (items or [])]
    bad = [r for r in roles if r not in PRODUCTS]
    if bad:
        raise ValueError("产物名字不在册：%s（只认 %s）" % ("、".join(bad), "、".join(PRODUCTS)))
    miss = [p for p in PRODUCTS if p not in roles]
    p = _ledger(batch_path)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z")
    inf = info or {}
    day = str(inf.get("day") or "")
    span = str(inf.get("span") or "")
    start = span.split("-", 1)[0] if "-" in span else ""
    local = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    time_txt = ("%s %s" % (day, start)) if (day and start) else local
    old = set()
    try:
        with open(p, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        old.add(json.loads(line).get("anchor"))
                    except ValueError:
                        continue
    except OSError:
        pass
    new = []
    warn = 告警 if 告警 is not None else []
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as fh:
            for it in items or []:
                a = str(it.get("anchor") or "")
                if not a or a in old:
                    continue
                new.append(a)
                fh.write(json.dumps({
                    "at": now, "time": time_txt, "item": "bent", "anchor": a,
                    "batch": str(batch_id or ""),
                    "role": str(it.get("role")),
                    "day": day or time_txt[:10],
                    "start": start or time_txt[11:16],
                    "span": span,
                    "sid": str(inf.get("sid") or ""),
                    "dir": str(inf.get("dir") or ""),
                    "why_kind": kind, "origin": True,
                    "why": why, "key": a}, ensure_ascii=False) + "\n")
    except OSError as e:
        warn.append("弯管整批记账没写成：%s" % e)
    out = {"written": new, "missing": miss,
           "say": ("整批 %s 条入册%s" % (len(new),
                                        ("；缺 %s" % "、".join(miss)) if miss else "，五样齐"))
           if not miss else "整批 %s 条入册，但这批缺 %s——别忘了补" % (len(new), "、".join(miss))}
    return 回话.附表(out, warn)


def batch_slip(batch_id, why, items, info=None, out_dir="", when=None, 告警=None):
    """第二样：入库单。这一批自己写一份证明——批次号、什么时候、为什么弯、原文在哪。

    「写了这份才算真进去，空口说已入库不算」（木木 00:41）。所以它不是汇总，是这一批的
    自我证明：五样各自登记在哪、缺了哪样、正路当时有没有落东西。缺就点名，不藏。
    """
    inf = info or {}
    t = when or datetime.datetime.now()
    day = str(inf.get("day") or "")
    span = str(inf.get("span") or "")
    sid = str(inf.get("sid") or "")
    dirp = out_dir or str(inf.get("dir") or "")
    if not dirp:
        return ""
    roles = [str(it.get("role") or "") for it in (items or [])]
    miss = [p for p in PRODUCTS if p not in roles]
    body = [
        "# 入库单",
        "",
        "这一批摆不进一天一轴的坐标（过夜段）；不是坏了，也不是没发生。",
        "",
        "- 批次号：%s" % (batch_id or "（没给批号——这是缺陷）"),
        "- 哪天哪一段：%s %s" % (day or "（日期没给）", span or "（起止没给）"),
        "- 会话：%s" % (sid or "（没给）"),
        "- 入库于：%s（本机）" % t.strftime("%Y-%m-%d %H:%M:%S"),
        "- 为什么弯：%s" % (why or "（账上没写理由——这是缺陷）"),
        "- 原文在哪：%s" % dirp,
        "  三份原文逐字未改（对话 / 思考 / 接力），就在上面这个目录里。",
        "- 五样登记：%s" % "、".join(
            "%s %s#%s" % (r, batch_id or "？", r) for r in PRODUCTS if r in roles),
        "- 缺哪样：%s" % ("、".join(miss) if miss else "无，五样齐"),
        "- 正路：一个字节都没写；轴没写；三闩没入账——正常入账那一步根本没发生",
        "",
        "程序写的，不是人补的。",
        "",
    ]
    # 跨零点长段：轴上只留后半段摘要，锚点指着这一批（木木 2026-11-11 06:40 定）。
    # 摘要单独占一行，方便一眼数汉字；它不是第二份事实，原文仍在排异库里。
    if inf.get("axis_summary"):
        axis_lines = [
            "- 轴摘要（后半段聊了什么，%d 个汉字封顶%s）："
            % (int(inf.get("axis_limit") or 360),
               "，已截断" if inf.get("axis_clipped") else ""),
            "  %s" % str(inf.get("axis_summary") or ""),
            "- 轴摘要锚点：%s" % str(inf.get("axis_anchor") or ""),
            "- 轴摘要文件：%s" % str(inf.get("axis_digest") or ""),
            "- 排异库里的原文照样参与检索，不是废品桶",
        ]
        at = next((i for i, x in enumerate(body) if x.startswith("- 五样登记")), len(body))
        body[at:at] = axis_lines
    try:
        os.makedirs(dirp, exist_ok=True)
        p = os.path.join(dirp, "入库单.md")
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(body) + "\n")
        return p
    except OSError as e:
        回话.记(告警, "入库单没写成：%s" % e)
        return ""


def downstream_receipt(batch_id, why, info=None, receipt_path=None, when=None, 告警=None):
    """第三样：给下游的回执。一批一行，机器直接读。

    要说的只有一句：**上游刚才有一批是损坏货物，我先拉走了**；这批没进正路，
    别当它已经入库。它以为到了就不会再查——「入口三种结果都报成功」的病根正在这儿。
    要不要重切、退回，由下游自己定，回执不替它决定。
    """
    inf = info or {}
    t = when or datetime.datetime.now()
    p = _receipt(receipt_path)
    bid = str(batch_id or "")
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if bid:
            try:
                with open(p, "r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            if str(json.loads(line).get("batch") or "") == bid:
                                return p        # 同一批只回执一次
                        except ValueError:
                            continue
            except OSError:
                pass
        row = {
            "at": t.astimezone(datetime.timezone.utc).isoformat(
                timespec="milliseconds").replace("+00:00", "Z"),
            "item": "bent_receipt",
            "batch": bid,
            "day": str(inf.get("day") or ""),
            "span": str(inf.get("span") or ""),
            "sid": str(inf.get("sid") or ""),
            "dir": str(inf.get("dir") or ""),
            "status": "作废",
            "normal": False,
            "why": str(why or ""),
            # 跨零点长段：回执里也带上轴摘要和锚点，下游不必再翻批目录
            # （木木 2026-11-11 06:40 定）。
            "axis_summary": str(inf.get("axis_summary") or ""),
            "axis_anchor": str(inf.get("axis_anchor") or ""),
            "axis_digest": str(inf.get("axis_digest") or ""),
            "say": "上游刚才有一批摆不进轴（一天一轴装不下它，通常是过夜段或跨零点长段），"
                   "我先拉走了；这批没进正路，别当已经入库。正文一个字不动、一段不切、"
                   "一条不删。跨零点长段的轴上只留后半段摘要（锚点见 axis_anchor），"
                   "原文在排异库里照样参与检索。要不要重切或退回，你自己定。",
        }
        with open(p, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return p
    except OSError as e:
        回话.记(告警, "给下游的回执没写成：%s" % e)
        return ""


def daily(day, path=None):
    """第一样：给人看的单子——今天弯了几次、每次为什么。

    按批号归并：**一个批号＝一次弯**（五样同批）。按条数报会让人以为弯了五次。
    没有弯就直说没有，但别把这句当成「今天干净」——轴上的空槽是另一回事，另看。
    """
    rs, src = [], _ledger(path)
    try:
        with open(src, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if str(o.get("item") or "") != "bent":
                    continue
                if str(o.get("why_kind") or "") != WHY_BENT:
                    continue
                rs.append(o)
    except OSError:
        return ["%s：账本读不到（%s）——今天弯了几次这件事，没有账就答不了" % (day, src)]
    groups, order = {}, []
    for o in rs:
        b = str(o.get("batch") or "").strip()
        k = b or ("（没批号）" + str(o.get("anchor") or ""))
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(o)
    mine = []
    for k in order:
        rows = groups[k]
        o = rows[0]
        t = str(o.get("time") or "")
        d = str(o.get("day") or "") or (t[:10] if len(t) >= 10 else "")
        if d == day:
            mine.append((k, rows, o))
    if not mine:
        return ["%s：今天没有摆不进轴的段（排异库里没有弯管这一类的账）。" % day,
                "  这句不等于「今天干净」：轴上的空槽是另一回事，去 弯管.gaps() 看。"]
    out = ["%s：摆不进轴的有 %d 次（过夜段；一天一轴装不下它，不是聊天有问题）"
           % (day, len(mine))]
    for n, (k, rows, o) in enumerate(mine, 1):
        t = str(o.get("time") or "")
        st = str(o.get("start") or "") or (t[11:16] if len(t) >= 16 else "")
        out.append("  %d. %s · 会话 %s · 批次 %s"
                   % (n, st or "起点没有", o.get("sid") or "？", k))
        out.append("     为什么：%s" % (o.get("why") or "（账上没写理由——这是缺陷）"))
        out.append("     原文：%s" % (o.get("dir") or "（账上没写落点——这是缺陷）"))
        out.append("     这一批入了 %d 条（%s）"
                   % (len(rows), "、".join(
                       r for r in PRODUCTS if r in {str(x.get("role") or "") for x in rows})))
    return out


def daily_sheet(day, out_dir="", path=None, 告警=None):
    """把上面那张单子落成 md。视图，不是第二份事实：随时可以现跑重出。"""
    d = _daily_dir(out_dir)
    lines = daily(day, path)
    body = ["# 弯的日报 — %s" % day, "",
            "生成于 %s（本机）。这是视图：事实在 `state\\排异批次.jsonl`，要现的就现跑——"
            % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "",
            "口径（2026-11-09 06:23 木木定：三态分码、工作留痕）：成了 0 / 跳过 2 / 弯了 3，"
            "1 只留给真出错；弯了不是退 0。",
            "",
            "    .dsh-switchman\\voice\\.venv\\Scripts\\python.exe "
            ".dsh-switchman\\v3\\弯管.py --日报 %s" % day,
            ""]
    body.extend(lines)
    try:
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "日报-%s.md" % day)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(body) + "\n")
        return p
    except OSError as e:
        回话.记(告警, "日报没写成：%s" % e)
        return ""


def _玻璃路径():
    """贴在轴上的那层玻璃：跨轴这件事记在这里，不另立文件（木木 2026-11-11 05:36 定）。

    夹具可以用环境变量 ERXIA_GLASS 改道——探针把 config.MEM 挪到临时目录、config.WS 还是
    真工作区；不改道，夹具就会往真玻璃里写假账。
    """
    p = os.environ.get("ERXIA_GLASS")
    if p:
        return p
    return os.fspath(路径.玻璃())


def 玻璃映射(day=None, span=None, path=None):
    """双面镜的读取侧：按天（可选按段）查出跨轴那笔，两面的天都认。

    口径（木木 2026-11-11 05:39 / 05:40）：跨轴那一段为了轴的完整性画到前半天，可那半天也要能检索。
    这两件事要分开，别混成一句：

    **拿不到原文**——原文只有起点日一份。不复制到被划走那天、不在那边另立一份、不许改。
    「原文」是记忆那三件套（对话层 / 思考层 / 接力层，木木 05:40），三样都看得到，
    但要拿、要改都不行；要看内容就只读地从起点日那一份读。
    **原文内容可以看**——要给人看内容，就按这一笔里的「原文在」去起点日那一份**只读**地读，
    读过不落副本、不写成那边的页。看完就完，手上不留东西。

    所以「玻璃只给指向」说的是不产出原文，不是不让人看内容；反过来说，
    被划走那天永远能顺着笔跳到正文去看，只是那边始终没有正文这份东西。

    返回 [{天, 段, 页键, 归属日, 对面, 原文在, 新行}]。给检索和查看器用——
    「按归属日找不到」和「按起点日看不见被划走」这两件事，靠这一层各看到对面。
    """
    p = path or _玻璃路径()
    出 = []
    try:
        行们, 坏 = _jsonl(p)
    except OSError:
        return []
    for r in 行们:
        if r.get("类型") != "跨轴归入":
            continue
        if day and str(r.get("天")) != str(day):
            continue
        if span and str(r.get("段")) != str(span):
            continue
        出.append(r)
    # 2026-12-03：一条坏行只跳过它自己，不许把整份玻璃读成空；坏了几行要说出来。
    if 坏:
        return 回话.表(出, warn=["玻璃账有 %d 行读不动，已跳过（其余照读，不整份当空）" % 坏])
    return 回话.表(出)


# ====================================================================
# 跨轴写侧：搬段 / 写玻璃 / 空槽 / 兜底（从根上的 弯管.py 搬来）
# ====================================================================
#
# 2026-11-14：读侧（玻璃映射）早在册里，写侧一直只在 弯管.py。跨页那条链是
# 判弯 → 搬段（被划走那天、归属那天各记一笔玻璃）→ 查看器顺着 玻璃映射 回原文；
# 写侧不回册，跨页段就是「判得出来、看不见原文」。
#
# 搬的规矩（册是库，不是脚本）：
#   · 只 return：原来 print / sys.stderr.write 的地方，改成把原因放进返回值的「错」；
#   · 路径不自己拼：玻璃问 路径.玻璃()，归属账问 路径.状态()；夹具靠 ERXIA_GLASS /
#     ERXIA_MOVE / ERXIA_LINE 改道，不写进真账；
#   · 函数名照旧（mirror_write / move_span …），中文名只在 共用\__init__.py 注册。
#
# 原来 _玻璃写 末尾还有一句 _刷改动清单(天)：它按 .dsh-switchman\run\改动清单.py 装模块，
# 那个文件 2026-11-14 已挪进 模块\写轴\内部\，这条路在 弯管.py 里早就是死的（异常被吞）。
# 派生件由 改动清单.py --生成 自己刷，册里不按文件路径装模块，这一句没跟过来。

SLOT_MIN = 30
PAD_MIN = 1


def _move_ledger(path=None):
    """归属账位置。试车用 ERXIA_MOVE 指到临时文件，别把考题写成真账。

    登记表里还没有「归属」这个名字（这一刀只许动册\弯.py 和 __init__.py），
    所以目录问 路径.状态()，只有文件名在这儿写。
    """
    return (path or os.environ.get("ERXIA_MOVE")
            or os.fspath(路径.状态() / "归属.jsonl"))


def move_rows(path=None, day=None):
    """读归属账。读不到、行坏了，一律跳过——账坏了不许把爬轴带崩。

    day 给了就只留「起点日是它或归属日是它」的那些笔——公交车：两边都查得到，
    检索上不设门禁（木木 2026-11-09 06:10 第五条）。
    """
    out = []
    try:
        with open(_move_ledger(path), "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if str(o.get("kind") or "") != "归属":
                    continue
                if o.get("start_point") is None or o.get("end_point") is None:
                    continue
                out.append(o)
    except OSError:
        return []
    if day:
        d = str(day)
        out = [r for r in out
               if str(r.get("from_day")) == d or str(r.get("to_day")) == d]
    return out


def move_span(from_day, start, end):
    """(起点日, 起点, 止点) -> (span, start_point, end_point)。算不出回空。

    end_point 用 key.point 算，跨零点的止点落到次日（跟 key.span_at 同一条数轴）。
    """
    a = K.point(from_day, start)
    m0, m1 = K.minute(start), K.minute(end)
    if a is None or m0 is None or m1 is None:
        return ("", None, None)
    end_day = from_day
    # 2026-12-03：等时（09:15→09:15）是 0 分钟，不是翻日 1440 分钟；只有真的更小才翻日。
    if m1 < m0:
        try:
            end_day = (datetime.date.fromisoformat(from_day)
                       + datetime.timedelta(days=1)).isoformat()
        except ValueError:
            return ("", None, None)
    b = K.point(end_day, end)
    if b is None:
        return ("", None, None)
    return ("%s-%s" % (K.hhmm(start)[:5], K.hhmm(end)), a, b)


def move_note(from_day, to_day, span, minutes_from, minutes_to, sid="", key="",
              pages="", mirror="", path=None, when=None):
    """记一笔归属账：这一段整段划到哪天。重复的同一笔不重记，回 None。

    一行一笔，字段按木木 06:08 点的清单：at / kind="归属" / from_day（被划走的那天）/
    to_day（划到的那个轴）/ span / start_point / end_point / minutes_from / minutes_to /
    sid，另带 key（页键）、pages（原文绝对目录）、mirror（镜像文件）、owner_day。

    册里不打印：写不成回 {"错": 原因}（成功的行里没有「错」这个键）。
    """
    span = str(span or "").strip()
    a, b = (None, None)
    if "-" in span:
        _sp, a, b = move_span(from_day, *span.split("-", 1))
    if not span or a is None or b is None:
        return None
    for old in move_rows(path):
        if (str(old.get("from_day")) == str(from_day)
                and str(old.get("to_day")) == str(to_day)
                and str(old.get("span")) == span
                and str(old.get("sid")) == str(sid or "")):
            return None
    mf, mt = int(minutes_from or 0), int(minutes_to or 0)
    owner = str(to_day or "")
    row = {
        "at": (when or datetime.datetime.now(datetime.timezone.utc)).astimezone(
            datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "kind": "归属", "from_day": str(from_day or ""), "to_day": owner,
        "owner_day": owner, "span": span, "start_point": a, "end_point": b,
        "minutes_from": mf, "minutes_to": mt, "delta": abs(mt - mf),
        "sid": str(sid or ""), "key": str(key or ""), "pages": str(pages or ""),
        "mirror": str(mirror or ""),
        "real": ("这是镜像/存根，不是正本：正本在 记忆\\轴\\%s.md 的「跨轴归入」那一格" % owner)
                if owner else "这是镜像/存根，不是正本",
        "say": ("这一段整段归 %s 的轴（那边 %d 分钟、%s 这边 %d 分钟，多 %d 分钟），"
                "不是漏记" % (owner, mt, str(from_day or ""), mf, abs(mt - mf))),
    }
    p = _move_ledger(path)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as e:
        return {"错": "归属记账没写成：%s" % e, "from_day": str(from_day or ""),
                "span": span}
    return row


def move_in(a, b, rows=None, path=None):
    """落在 [a, b] 里的归属账（缺口比对用连续数轴坐标，跟 key.point 同一套）。"""
    if a is None or b is None:
        return []
    return [r for r in (rows if rows is not None else move_rows(path))
            if int(r["start_point"]) < b and int(r["end_point"]) > a]


def move_piece(entry):
    """这一笔在被划走那天里占的那一块 [起, 止]（连续数轴坐标）；算不出回 None。"""
    d = K.day_ord(entry.get("from_day"))
    if d is None:
        return None
    lo = max(int(entry["start_point"]), d * 1440)
    hi = min(int(entry["end_point"]), (d + 1) * 1440)
    return (lo, hi) if hi > lo else None


def _hm_of(p):
    """数轴坐标 -> HH:MM（同一天内）。"""
    p = int(p)
    return "%02d:%02d" % ((p % 1440) // 60, p % 60)


def _when_text(t):
    """认「2026-11-08 23:20」「2026-11-08 23:20:37」。认不出回 (None, None)。

    ⚠️ 跟册里那个 _when(day, start) 不是一回事：那个给排序用的连续数轴，
    这个给 gaps 从账上的 time 里拆出 (哪天, 第几分钟)。名字分开，别混。
    """
    s = str(t or "").strip()
    day, _, hms = s.partition(" ")
    if not hms:
        return None, None
    try:
        d = datetime.date(*[int(x) for x in day.split("-")])
    except (ValueError, TypeError):
        return None, None
    p = hms.split(":")
    if len(p) < 2:
        return None, None
    try:
        return d, int(p[0]) * 60 + int(p[1])
    except ValueError:
        return None, None


def axis_head_lines(day, path=None):
    """轴顶上那几行「跨轴归属」：这一格是谁划进来的、谁划出去的、原文在哪。

    不是轴行（不匹配 key.RE_LINE），不算一拍，撕了不影响正本。
    """
    out = []
    mine = [r for r in move_rows(path) if str(r.get("to_day")) == str(day)]
    gone = [r for r in move_rows(path) if str(r.get("from_day")) == str(day)]
    if not mine and not gone:
        return out
    out.append("<!-- 跨轴归属（程序写，不是轴行、不算一拍；事实在 .dsh-switchman\\state\\归属.jsonl） -->")
    for r in mine:
        out.append("- 跨轴归入 %s（起点日 %s）：%s；原文在 %s"
                   % (r.get("span"), r.get("from_day"), r.get("say"),
                      r.get("pages") or "（账上没写原文目录）"))
    for r in gone:
        out.append("- 划出 %s：%s；玻璃记着、原文在 %s"
                   % (r.get("span"), r.get("say"), r.get("mirror") or r.get("pages") or ""))
    out.append("")
    return out


def _page_dir(entry):
    """这一段的原文页目录（绝对）。账上没写就按 记忆\\<起点日>\\<起止> 推。"""
    p = str(entry.get("pages") or "").strip()
    if p:
        return p
    folder = str(entry.get("span") or "").replace(":", ".")
    return os.path.join(str(config.MEM), str(entry.get("from_day") or ""), folder)


def _行数(p):
    """玻璃有几行（读不到算 0）。只用来报「这次真写了几笔」，不参与幂等判据。"""
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return len([x for x in fh if x.strip()])
    except OSError:
        return 0


def _玻璃写(条, path=None):
    """往玻璃层追一行；同一段、同一天、同一类型只留一笔（重跑 land 不重复记）。

    幂等判据原样搬：键 = (天, 段, 类型, 页键)，四位全同就是同一笔，第二遍不再写。
    path 不给就问 _玻璃路径()（ERXIA_GLASS 优先，其次 路径.玻璃()）。
    """
    p = path or _玻璃路径()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    try:
        旧, 坏 = _jsonl(p)
    except OSError as e:
        raise ValueError("玻璃账读不动（%s）：不拿空表当去重基数，这次不写" % e)
    # 2026-12-03：读坏一行就把去重基数当成空再追加，等于绕过去重反复写重。
    # 这里宁可当场报错不写，也不拿半份账冒充全份。
    if 坏:
        raise ValueError("玻璃账有 %d 行读不动：不拿空表当去重基数，这次不写" % 坏)
    键 = (条.get("天"), 条.get("段"), 条.get("类型"), 条.get("页键"))
    for r in 旧:
        if (r.get("天"), r.get("段"), r.get("类型"), r.get("页键")) == 键:
            return p
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(条, ensure_ascii=False) + "\n")
    return p


def mirror_write(entry, path=None):
    """跨轴那一段：在被划走那天和归属那天的玻璃层各记一笔，不立文件、不复制正文。

    2026-11-11 05:36 木木改的口径：别落成「指路牌」文件，走轴上玻璃那一层——
    玻璃是贴在轴上的二次图形（`.dsh-switchman\axis\玻璃.jsonl`），撕了轴照样读，
    也不是一份会被人当原文打开的文档。原来的 `<起止>-镜像.md` 从此不写。

    册里不打印：回 {"路径","写了几笔","说","错"}——写了几笔是**这次新增的行数**
    （同一笔重跑就是 0），错里一句一条，没写成才非空。
    """
    if not entry:
        return {"路径": "", "写了几笔": 0, "说": "没给归属那一笔，没东西可写", "错": []}
    p = path or _玻璃路径()
    pages = _page_dir(entry)
    页键 = entry.get("key") or K.make(entry.get("from_day"), entry.get("sid"), entry.get("span"))
    归属日 = str(entry.get("to_day") or "")
    说 = ("整段归 %s 的轴（那边 %s 分钟、%s 这边 %s 分钟，多 %s 分钟）；正文只一份，在 %s"
          % (归属日, entry.get("minutes_to"), entry.get("from_day"),
             entry.get("minutes_from"), entry.get("delta"), pages))
    记于 = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    前 = _行数(p)
    到, 错 = "", []
    for 天 in (entry.get("from_day"), entry.get("to_day")):
        if not 天:
            continue
        条 = {
            "天": str(天), "段": str(entry.get("span") or ""), "批号": "",
            "类型": "跨轴归入", "谁": "程序（弯管 · 跨轴）",
            "原行": "", "新行": 说, "原话": "",
            "页键": 页键, "归属日": 归属日, "原文在": pages, "记于": 记于,
            # 双面镜（木木 2026-11-11 05:41）：这一笔挂在哪一天，对面就是另一天。
            # 从哪边查都顺着它跳到对面，正文一个字节不动。
            "对面": str(entry.get("to_day") if str(天) == str(entry.get("from_day")) else entry.get("from_day")),
            # 记忆的三件套（木木 2026-11-11 05:40）：三样都看得到，拿不走、改不了。
            # 这里只记「有哪三层」，正文一律在「原文在」那一份里，不往这边搬。
            "三层": ["对话", "思考", "接力"],
        }
        try:
            到 = _玻璃写(条, p)
        except (OSError, ValueError) as e:
            错.append("玻璃没记上 %s：%s" % (天, e))
    if not 到:
        return {"路径": p, "写了几笔": 0, "说": "玻璃一笔都没写上", "错": 错}
    天们 = "、".join(str(x) for x in (entry.get("from_day"), entry.get("to_day")) if x)
    return {"路径": 到, "写了几笔": max(0, _行数(p) - 前),
            "说": "玻璃：%s（%s 各一笔）" % (到, 天们), "错": 错}


# ------------------------------------------------------------------ 空槽


def gaps(items, slot_min=SLOT_MIN, bent=None, moved=None):
    """轴行之间的空槽：爬轴时看见「中间少一块」，就该去排异库看一眼。

    木木 2026-11-08 22:00 原话大意：「你要从昨天爬到今天这个轴……你会发现在中间
    有一个很明显的空槽，那么就是说白了骨髓不在。这时候你就一想我要去排异时间库
    看一眼。」所以这里只做两件事：找出槽、说清槽里排异库有没有账。

    2026-11-09 06:04 起加了归属账：算每个槽之前先看归属账（跨轴那一段整段划给哪天）。
    槽里有这一笔就记「程序」，带上 owner_day / key，并说清「那边多 N 分钟、不是漏记、
    顺着键能调回来」。另外被划走那天会缺一块（整段划出去了），这一块单独报一条，
    同样带 owner_day / key——那一条就是存根，爬轴找缺口这条路读得到，不占一拍。

    items: [{"day": "2026-11-08", "line": "- 21:00-22:00 [sid] 做了什么：…"}]，
    按天给，跟轴文件一份一行对上。
    """
    rows_moved = list(moved) if moved is not None else move_rows()
    rs, seen_days = [], set()
    for it in items or []:
        c = K.of_line(it.get("day"), it.get("line"))
        if not c.get("start") or not c.get("end"):
            continue
        a = K.point(c["day"], c["start"])
        b = K.point(c["day"], c["end"])
        if c.get("next_day"):
            b += 1440
        # 划进来的那一行：轴文件里印的钟点归起点日，按原样读会跑到 24 小时之后，
        # 所以坐标一律以归属账记的那一对连续数轴点为准（缺口比对要用）。
        took = None
        for r in rows_moved:
            if (str(r.get("to_day")) == str(c["day"]) and str(r.get("span")) == c["span"]
                    and (not r.get("sid") or not c.get("page")
                         or str(r.get("sid")) == str(c.get("page")))):
                took = r
                break
        if took is not None:
            a, b = int(took["start_point"]), int(took["end_point"])
        seen_days.add(str(c["day"]))
        rs.append((a, b, c, took is not None))
    rs.sort(key=lambda x: x[0])
    if bent is None:
        try:
            # 鸣铃真身已进册（2026-11-14），这里走相对导入；账坏了不许把检查带崩。
            from .鸣铃 import bent_rows
            bent = bent_rows()
        except Exception:             # noqa: BLE001 —— 账坏了不许把检查带崩
            bent = {}

    def _move_say(rows, minutes):
        r = rows[0]
        return ("这一段整段归 %s 的轴（那边 %d 分钟、%s 这边 %d 分钟，多 %d 分钟），"
                "不是漏记——顺着键 %s 能把原文调回来（镜像 %s）"
                % (r.get("to_day"), int(r.get("minutes_to") or 0),
                   r.get("from_day"), int(r.get("minutes_from") or 0),
                   int(r.get("delta") or 0),
                   r.get("key") or "（账上没写页键）",
                   r.get("mirror") or "（账上没写镜像）"))

    out = []
    for (a1, b1, c1, _m1), (a2, _b2, c2, _m2) in zip(rs, rs[1:]):
        d = a2 - b1
        if d <= slot_min:
            continue
        hits = move_in(b1, a2, rows=rows_moved)
        n = 0
        for r in (bent or {}).values():
            dd, mm = _when_text(r.get("time"))
            if dd is None:
                continue
            # 用 key.point 算，别用 _abs：两套基准不一样，混用会把槽判空。
            p = K.point(dd.isoformat(), "%02d:%02d" % (mm // 60, mm % 60))
            if b1 < p < a2:
                n += 1
        if hits:
            out.append({
                "from": "%s %s" % (c1["day"], c1["end"]),
                "to": "%s %s" % (c2["day"], c2["start"]),
                "minutes": d, "in_bent": n, "moved": hits,
                "owner_day": hits[0].get("to_day") or "", "key": hits[0].get("key") or "",
                "blame": "程序",
                "say": ("%s→%s 空了 %d 分钟：主轴上看不到这一段。%s"
                        % (c1["end"], c2["start"], d, _move_say(hits, d))),
            })
            continue
        out.append({
            "from": "%s %s" % (c1["day"], c1["end"]),
            "to": "%s %s" % (c2["day"], c2["start"]),
            "minutes": d,
            "in_bent": n,
            "moved": [],
            "owner_day": "", "key": "",
            "blame": "程序" if n else "我",
            "say": ("%s→%s 空了 %d 分钟：主轴上看不到这一段。%s"
                    % (c1["end"], c2["start"], d,
                       ("排异库里有 %d 条账——那是程序那条（弯管/轴缝拐的），去捞" % n)
                       if n else
                       "排异库一条账都没有——这不是弯，是你自己的疏忽：先看原文页切了没、"
                       "接力写了没、当时是不是复写了、草稿在不在；连账都没记，更欠")),
        })
    # 被划走的那天缺的那一块：整段划到隔壁的轴了，本地这一侧没行可读。
    # 只在真有归属账时才报，老账（moved=[]）一条都不会多。
    for r in rows_moved:
        if str(r.get("from_day")) not in seen_days:
            continue
        piece = move_piece(r)
        if not piece:
            continue
        lo, hi = piece
        covered = any((not mv) and a < hi and b > lo for a, b, _c, mv in rs)
        if covered:
            continue
        out.append({
            "from": "%s %s" % (r.get("from_day"), _hm_of(lo)),
            "to": "%s %s" % (r.get("from_day"), _hm_of(hi)),
            "minutes": hi - lo, "in_bent": 0, "moved": [r],
            "owner_day": r.get("to_day") or "", "key": r.get("key") or "",
            "blame": "程序", "stub": True,
            "say": ("被划走的那一块：%s %s→%s 这 %d 分钟整段归 %s 的轴——%s"
                    % (r.get("from_day"), _hm_of(lo), _hm_of(hi), hi - lo,
                       r.get("to_day"), _move_say([r], hi - lo))),
        })
    return out


# ------------------------------------------------------------------ 兜底起点


def fallback_span(first_at, next_start=None, pad=PAD_MIN):
    """起点算不出时的兜底：这一段从第一条消息起，止点让到下一段起点前面。

    木木 2026-11-08 22:01：「你得给他堆个限……这段我排异的，但是你这段的终止时间，
    我设为今天的起点……但是你后边对话再写东西，就以这个起点为准。但是你要确保
    一件事情，你得给自己留点空余时间，不要出现……时间轴重叠。」

    所以：起点＝这一趟第一条消息；止点＝下一段的起点往前让 pad 分钟（默认 1），
    让出那一分钟就是空余，两段永远不会首尾重合。下一段还没出现时不给止点（""）。

    回 (起点 HH:MM, 止点 HH:MM 或 "", 一句说明)。下一段起点比本段还早时，
    不硬切，回带「冲突」的说明——宁可当场喊，也不写出一段重叠的轴。
    """
    if not isinstance(first_at, datetime.datetime):
        return ("", "", "第一条消息的时间认不出——兜不了，别硬写")
    a = first_at.replace(second=0, microsecond=0)
    if next_start is None:
        return (a.strftime("%H:%M"), "", "起点兜在 %s（第一条消息），下一段还没起，止点先空着"
                % a.strftime("%H:%M"))
    if not isinstance(next_start, datetime.datetime):
        return (a.strftime("%H:%M"), "", "下一段的起点认不出——止点不敢给，怕写出重叠")
    b = next_start.replace(second=0, microsecond=0)
    end = b - datetime.timedelta(minutes=pad)
    if end <= a:
        return (a.strftime("%H:%M"), "", "冲突：下一段的起点 %s 离这一段起点 %s 只差不到 %d 分钟——"
                "不许硬切，先问清楚" % (b.strftime("%H:%M"), a.strftime("%H:%M"), pad))
    return (a.strftime("%H:%M"), end.strftime("%H:%M"),
            "起点兜在 %s，止点让到 %s（留 %d 分钟空余，避开重叠）"
            % (a.strftime("%H:%M"), end.strftime("%H:%M"), pad))


def overlaps(a_start, a_end, b_start, b_end):
    """两段轴有没有压在一起。给四根「HH:MM」，同一天内比；跨零点的先转成分钟数+1440。"""
    def m(s):
        return K.minute(s)
    x1, x2, y1, y2 = m(a_start), m(a_end), m(b_start), m(b_end)
    if None in (x1, x2, y1, y2):
        return False                  # 认不出就不判，别拿「大概」当重叠
    if x2 <= x1:
        x2 += 1440                    # 本段自己跨了零点
    if y2 <= y1:
        y2 += 1440
    # 闭区间比：止点跟下一段起点撞在同一分钟也算重叠——旧形状里止点留秒、起点丢秒，
    # 首尾相接就是一段浮点重合，木木 22:01 说的「最恶心的那种」正是它。
    return x1 <= y2 and y1 <= x2


def over_line_note(day, sid, span, minutes, page_key="", path=None, when=None,
                   detail=None):
    """60~120 分钟的那一笔「尾巴超了一小时线」：整段留着，只记账、不判弯、不进排异。

    木木 2026-11-09 06:13：一小时是报警线不是刀；这条账是给人看的，不动轴、不动排异库。
    minutes 跟判弯用同一种量法（钟索引最长一截，measure_span）；detail 就是它回的那份，
    有断开的在账上补一句「这段中间断了 N 次，最长一截 X 分钟」。

    册里不打印：写不成回 {"错": 原因}；不该记（不在 60~120 这一档）回 None。
    """
    if minutes is None or minutes <= DUR_ALARM or minutes > DUR_NIGHT:
        return None
    p = (path or os.environ.get("ERXIA_LINE")
         or os.fspath(路径.状态() / "超线.jsonl"))
    d = detail or {}
    head = "尾巴超了一小时线：%s 这一段有材料 %d 分钟" % (span, int(minutes))
    if d.get("breaks"):
        head += "（这段中间断了 %d 次，最长一截 %d 分钟）" % (
            int(d["breaks"]), int(d.get("minutes") or minutes))
    row = {
        "at": (when or datetime.datetime.now(datetime.timezone.utc)).astimezone(
            datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "kind": "超线", "day": str(day or ""), "span": str(span or ""),
        "minutes": int(minutes), "sid": str(sid or ""), "key": str(page_key or ""),
        "say": (head + "——整段留着，不切、不判弯、不进排异，"
                        "只在轴行上写清起点和为什么长，报这一句就完事"),
    }
    if d.get("breaks"):
        row["breaks"] = int(d["breaks"])
        row["longest"] = int(d.get("minutes") or minutes)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as e:
        return {"错": "超线记账没写成：%s" % e, "day": str(day or ""),
                "span": str(span or "")}
    return row


# ====================================================================
# 从 reject.py 搬来的（原文照抄）
# ====================================================================


def short(sid):
    """会话号折成轴上那个 8 位短码。认不出就原样给回去，不给空串。"""
    s = str(sid or "").strip()
    if s.startswith("session-"):
        s = s[len("session-"):]
    return s.split("-")[0] or s


def _jsonl(path):
    """读一份 .jsonl；坏行跳过，不把整册带崩。返回 (行, 坏行数)。"""
    out, bad = [], 0
    if not path or not os.path.exists(path):
        return out, bad
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln:
                continue
            try:
                obj = json.loads(ln)
            except ValueError:
                bad += 1
                continue
            if isinstance(obj, dict):
                out.append(obj)
            else:
                bad += 1
    return out, bad


def _day_of(k):
    """键的第一段就是哪天。认不出回空串。"""
    p = str(k or "").split("|")
    return p[0].strip() if p and K.RE_DAY.match(p[0].strip() or "-") else ""


def _start_of(k):
    """键的第三段是起点。空段回空串（那正是「起点没算出来」的样子）。"""
    p = str(k or "").split("|")
    return p[2].strip() if len(p) > 2 else ""


def _sid_of_key(k):
    """键的第二段是页号（可能带 session- 前缀）。"""
    p = str(k or "").split("|")
    return p[1].strip() if len(p) > 1 else ""


def _why_of(row):
    """理由：拒的记录在 why；欠账的埋在 reasons[0].why；闸上那种只在 missing 里。

    三处都认，一处都没有就照实说「账上没写」——那是缺陷，不许当成「空白」混过去。
    """
    why = str(row.get("why") or "").strip()
    if why:
        return why
    for it in (row.get("reasons") or []):
        if isinstance(it, dict) and str(it.get("why") or "").strip():
            return str(it["why"]).strip()
    need = [str(x).strip() for x in (row.get("missing") or []) if str(x).strip()]
    if need:
        return "这一趟缺 " + "、".join(need)
    return "（账上没写理由——这是缺陷，不是空白）"


def _local(at):
    """账上的 at 是 UTC 带 Z；念给人听要换回本机时区。换不回来就原样。"""
    s = str(at or "").strip()
    if not s:
        return ""
    try:
        t = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return t.astimezone().strftime("%m-%d %H:%M")
    except ValueError:
        return s


def _when(day, start):
    """排序用的连续数轴；起点认不出给大数，排最后。"""
    p = K.point(day, start)
    return _NO_TIME if p is None else p


def for_day(rs, day):
    """某一天的排异行（已排好）。"""
    return [r for r in rs if r["day"] == str(day or "").strip()]


def _axis_rows(rs, day):
    """某一天真正跟轴有关的排异：拒 + 欠。「闸」不算——它说的是压缩没放行，不是这一格。"""
    return [r for r in for_day(rs, day) if r["kind"] in (KIND_REFUSE, KIND_DEBT)]


def classify(rs, day, start=None, has_words=True):
    """轴缺了一格，去问这一册：为什么缺。

    回 (类别, 命中的行)：类别 ∈ 拒 / 欠 / 空白。

    ⚠️ 空白只留给「那一格连段都没有」：正文里有段（有话）而轴上没行，就不是空白，
    是欠账——哪怕排异册上连一条记录都没有，那也只是「连账都没记」，更欠。
    这一条是木木 21:03–21:11 连着纠我的：有话没轴＝我没写；空白本身就是证据，
    但空白的前提是那一格真的没话。

    给了起点就按起点匹配（宽容：只比时分，不比秒、不比别的写法——账上的起点本来就
    是「要写的那一格的起点」）；没给起点，就把那天的记录都看一眼，有一行算一行。
    """
    day = str(day or "").strip()
    hits = []
    for r in _axis_rows(rs, day):
        if start is None or str(start).strip() == "":
            hits.append(r)
            continue
        s = K.minute(r["start"])
        want = K.minute(str(start).strip())
        if r["start"] == "" and want is None:
            hits.append(r)
        elif s is not None and want is not None and s == want:
            hits.append(r)
    if not hits:
        return (KIND_DEBT if has_words else KIND_BLANK, [])
    kinds = {r["kind"] for r in hits}
    return (KIND_REFUSE if KIND_REFUSE in kinds else KIND_DEBT, hits)


def rows(journal_path, debt_path=None):
    """把两份机器账读成一张表，按天按钟点排好。

    每一行：day / start / sid / kind（拒|欠|闸）/ code / why / hint / at / key。

    ⚠️ `item=block` 在 journal.jsonl 里被两个写入方共用，长着两种脸：
      · 带 code 的那一种（note_refuse 写的）才是**轴被拒**，进「拒」；
      · 带 missing 不带 code 的那一种（压缩闸写的「本趟缺原文页/轴/接力」）不是轴被拒，
        是那一趟压缩没放行——单独记成「闸」，排在册子末尾，不许算进拒里、
        也不许拿它冒充轴缺的原因。
    只收这三种，别的（axis/page/relay/压缩 的通过记录）一概不进这一册。
    """
    out = []
    js, _bad = _jsonl(journal_path)
    for r in js:
        if str(r.get("item") or "") != ITEM_BLOCK:
            continue
        k = str(r.get("key") or "")
        start = str(r.get("start") or "").strip() or _start_of(k)
        has_code = r.get("code") is not None and str(r.get("code")).strip() != ""
        has_gate = "missing" in r and not has_code
        out.append({
            "kind": KIND_REFUSE if has_code else (KIND_GATE if has_gate else KIND_REFUSE),
            "day": _day_of(k),
            "start": start,
            "sid": short(r.get("session") or r.get("sessionId") or _sid_of_key(k)),
            "code": r.get("code"),
            "why": _why_of(r),
            "hint": str(r.get("hint") or "").strip(),
            "line": str(r.get("line") or ""),
            "at": _local(r.get("at")),
            "key": k,
        })
    ds, _bad2 = _jsonl(debt_path)
    for r in ds:
        if str(r.get("kind") or "") not in SKIP_KINDS:
            continue
        k = str(r.get("key") or "")
        out.append({
            "kind": KIND_DEBT,
            "day": _day_of(k),
            "start": _start_of(k),
            "sid": short(r.get("sessionId") or ""),
            "code": None,
            "why": _why_of(r),
            "hint": "",
            "at": _local(r.get("at")),
            "key": k,
        })
    out.sort(key=lambda r: (r["day"], _when(r["day"], r["start"]), r["start"], r["kind"]))
    return out


def tally(rs, cells):
    """把一批缺了轴的格子分堆：拒 / 欠（账上记过）/ 欠（连账都没记）/ 空白。

    cells 是 [(哪天, 起点), …]，由调用方从库里取（这一册不读库）。这批格子都是
    「正文里有段、轴上没行」，所以它们里不会出现空白——空白要另外去问没段的时间格。

    木木 21:11:55 要的就是这个：先知道哪一格是「程序拒了」、哪一格是「我没写」，
    再谈怎么分隔怎么排。欠里面还要分两小堆：「账上记过」（钩子还知道欠着）、
    「连账都没记」（连欠都没人记，最坏），混成一个数就把最该看的盖住了。
    """
    out = {KIND_REFUSE: [], KIND_DEBT: [], KIND_UNNOTED: [], KIND_BLANK: []}
    for day, start in cells:
        kind, hits = classify(rs, day, start, has_words=True)
        if kind == KIND_DEBT and not hits:
            out[KIND_UNNOTED].append((day, start, hits))
        else:
            out[kind].append((day, start, hits))
    return out

# ---------------------------------------------------------------- 对外两个名字：判弯 / 落排异

def 判弯(天, 会话号, 段):
    """给天＋会话号＋段（"22:30-01:00"），回这一批的坐标算不算得出。

    这是 pages.cut() 里那道「入账前闸」原样搬过来的：先 judge_page 造键/量过夜段，
    再过跨零点那条分档（跨零点、总长 >40 分钟 → 整批进排异）。判据、文案、顺序都不动。

    回 {"键","键见过","弯","分钟","跨零点"}：
      键     —— 能摆进一天一轴就是页键；弯了给空串（老口径：弯了就没有坐标）
      键见过 —— 程序造出来的那个键，弯了也照实留给人看（别跟「有键」混成一句）
      弯     —— 弯的理由；没弯是空串
      分钟   —— 段长（钟索引量，读不到按钟面算）
      跨零点 —— 止点落在第二天
    """
    天 = str(天 or "").strip()
    段 = str(段 or "").strip()
    键见过, 弯 = judge_page(天, 会话号, 段)
    分钟 = span_minutes(段)
    p = 段.split("-", 1)
    跨零点 = False
    if len(p) == 2:
        m0, m1 = K.minute(p[0]), K.minute(p[1])
        跨零点 = bool(m0 is not None and m1 is not None and m1 < m0)
    if not 弯 and 跨零点 and 分钟 is not None and 分钟 > CROSS_LIMIT:
        弯 = ("跨零点长段：%s 这一段跨过零点、总长 %d 分钟，超过 %d 分钟——"
              "一天一轴摆不进它，整批进排异；轴上只留后半段摘要（锚点指向这一批）"
              % (段, 分钟, CROSS_LIMIT))
    return {"键": "" if 弯 else 键见过, "键见过": 键见过, "弯": 弯,
            "分钟": 分钟, "跨零点": 跨零点}


def 写新(路, 文本):
    """返回 'written' 或 'exists'。先写同目录临时文件，再原子占位，绝不覆盖。

    跟 pages.write_new 一个字不差地搬过来：只写不盖是真闸，不是客气话。
    """
    if os.path.exists(路):
        return 'exists'
    os.makedirs(os.path.dirname(os.path.abspath(路)), exist_ok=True)
    tmp = os.path.join(os.path.dirname(os.path.abspath(路)),
                       '.%s.tmp-%s' % (os.path.basename(路), os.getpid()))
    with open(tmp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(文本)
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.link(tmp, 路)
    except FileExistsError:
        os.unlink(tmp)
        return 'exists'
    except OSError:
        if os.path.exists(路):
            os.unlink(tmp)
            return 'exists'
        os.replace(tmp, 路)
        return 'written'
    else:
        os.unlink(tmp)
        return 'written'


_名 = {"dialogue": "对话", "think": "思考", "relay": "接力"}


def 落排异(三份, 批号, 信息):
    """弯了的整批落进排异库：三份原文 → 一个批号 → 五样登记 ＋ 入库单 ＋ 回执 ＋ 日报。

    跟 pages.cut() 里弯了那一段一字不差：正路一个字节都不写，三份原文逐字落进批目录，
    再出三样单据（木木 2026-11-09 00:41：记不住的规矩等于没有）。

    ⚠️ 只有判弯基线工具用，生产链没接（2026-11-13 复审：它挂 warn 但生产无调用方；
    别为它造调用方）。

    三份：{"dialogue": 文本, "think": 文本, "relay": 文本}（键名照 pages 的老叫法）
    批号：next_batch_id() 起的号，页层已经起好
    信息：{"day","span","sid","folder","dir","弯","axis_summary","axis_anchor",
           "axis_digest","axis_limit","axis_clipped","axis_digest_text"}
          dir 不给就按 记忆\轴\排异\<批号> 推；axis_digest_text 给了才写轴摘要.md
    回：{"目录","三份","写了","入库单","回执","日报","记账","五样缺"}
    """
    信息 = dict(信息 or {})
    批号 = str(批号 or "")
    day = str(信息.get("day") or "")
    span = str(信息.get("span") or "")
    弯 = str(信息.get("弯") or 信息.get("why") or "")
    folder = str(信息.get("folder") or span.replace(":", "."))
    目录 = str(信息.get("dir") or "").strip() or os.path.join(
        str(config.MEM), "轴", "排异", 批号)
    信息["dir"] = 目录
    信息.setdefault("axis_limit", DIGEST_LIMIT)
    信息.setdefault("axis_clipped", False)
    信息.setdefault("axis_summary", "")
    信息.setdefault("axis_anchor", "")
    信息.setdefault("axis_digest", "")

    三份 = 三份 or {}
    文件, 写了 = {}, []
    for kind in ("dialogue", "think", "relay"):
        路 = os.path.join(目录, "%s-%s.md" % (folder, _名[kind]))
        文件[kind] = 路
        if 写新(路, str(三份.get(kind) or "")) == "written":
            写了.append(kind)
    if 信息.get("axis_digest_text"):
        摘要路 = os.path.join(目录, "轴摘要.md")
        if 写新(摘要路, str(信息["axis_digest_text"])):
            信息["axis_digest"] = 摘要路 if os.path.isfile(摘要路) else ""

    items = [{"role": r, "anchor": "%s#%s" % (批号, r)} for r in PRODUCTS]
    告警 = []
    say = batch_mark(批号, items, 弯, info=信息, 告警=告警)
    slip = batch_slip(批号, 弯, items, info=信息, 告警=告警)
    receipt = downstream_receipt(批号, 弯, info=信息, 告警=告警)
    sheet = daily_sheet(day, 告警=告警)
    return 回话.附表({"目录": 目录, "三份": 文件, "写了": 写了,
                     "入库单": slip, "回执": receipt, "日报": sheet,
                     "记账": (say or {}).get("say", ""),
                     "五样缺": list((say or {}).get("missing") or [])}, 告警)


# ---------------------------------------------------------------- 活口要的两个读口（reject.py 的 rows / tally）

def 读排异(账, 欠=None):
    """把两份机器账读成一张表（reject.rows 原样搬过来）。"""
    return rows(账, 欠)


def 数排异(行们, 格子):
    """把一批缺了轴的格子分堆（reject.tally 原样搬过来）。"""
    return tally(行们, 格子)
