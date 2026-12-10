# -*- coding: utf-8 -*-
"""弯管：一批产物在归账前先过这道闸——坐标算不出来的，整批归排异库。

木木 2026-11-08 22:03 的口径（WB 6.6）：「弯」是**坐标算不出来**，不是内容好坏，
也不是「区间跨天」。跨零点本身允许——页归起点日，键就是起点那一天那一页的键
（key.py 的数轴本来就是连续的：23:53 到 00:13 是四十分钟，不是二十三小时）。
所以这里**不修弯，只认弯**：键造不出、键不占一刻，就是弯；认出来整批挪进库，
正常入账那一步根本不发生。

四条不许：
  一、不许把「认不出」当「没弯」——认不出就是判不了，判不了不许放行；
  二、不许只挪轴那一行——五样同批同坐标，要进一起进（WB 21:18 6.5）；
  三、不许借这道闸改时间、切段、重排、删段——它只做一件事：认 + 挪；
  四、认不出起点不许回落 0:00、不许外推一分钟顶上（WB 6.7）。

2026-11-09 06:23 木木定：三态分码、工作留痕。
  成了退 0、跳过退 2、弯了退 3，1 只留给真出错；弯管只认弯，退出码由入口按
  pages.exit_code(kind) 换算。弯不再写成「退回 0 的另一种结果」——那正是机器分不出
  三种结果的原因。（入口留痕那一行 2026-11-13 22:21 退役，已被 state\\轴-本段.json 取代。）

用法：
    from 弯管 import judge_page, batch_mark
    judge_page(day, sid8, span) -> (页键, 弯的理由)；没弯就是 (页键, "")
    batch_mark(batch_id, items, why) -> 整批五样入册（一个批号串起来）
"""
import datetime
import json
import os
import re
import sys

# 2026-11-13 尺三：撤掉 insert——直接 python 跑时本目录就是 sys.path[0]。

import config  # noqa: E402
import run.共用.册.键 as K  # noqa: E402  # 2026-11-14 拆骨：键真身已进册，改走册

# 控制台默认 GBK，提醒里有中文和 ⚠️，不转就成乱码（只有显示问题，判断不受影响）
try:
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:                     # noqa: BLE001
    pass

BATCH = os.path.join(str(config.ROOT), "state", "排异批次.jsonl")
# 给下游的那份回执（木木 2026-11-09 00:41 要的第三样）：一批一句，写在账本旁边。
# 下游读到 status=作废 / normal=false 就知道「这批没进正路」，不许当它已经入库。
RCPT = os.path.join(str(config.ROOT), "state", "排异回执.jsonl")
# 给人看的日报落在轴旁边，跟排异时间轴.py 那张视图同一家（工作区，不是沙箱记忆）。
DAILY_DIR = os.path.join(str(config.WS), "记忆", "轴", "排异")
KIND_IN = "入骨"
KIND_OUT = "排异"
KIND_UNK = "判不了"
# 一批里有哪几样产物。木木 2026-11-08 22:10：弯的一批不只是轴——时间轴、我问你答、
# 当时的思考、还有接力，**全都是弯的**，要一起塞进库。少一样就不算整批。
PRODUCTS = ("轴", "问", "答", "思考", "接力")

# 排异的原因分类（木木 2026-11-08 22:04 定的）：弯管是弯管，其他排异是其他排异，
# **每一条都必须写清是因为什么进的库**。弯管跟别的最大的区别只有一条：**弯管带着原文**
# （四样同批同坐标，原文就在库里，段指向它就是原文）；覆盖、起点算不出、区间倒这些
# 是「写不进去」，不一定有原文。混成一类，以后就分不清哪条是「时间弯了」哪条是「被挡了」。
WHY_BENT = "弯管"          # 跨夜/时间往回走，整批进库，带原文
WHY_AXIS_GAP = "轴缝"       # 本该有会话坐标却算不出来（那 93 段），带原文
WHY_NO_START = "起点算不出"  # 兜底起点或无法兜底，不一定带原文
WHY_COVER = "覆盖冲突"       # 起点落在已占的那一段里
WHY_BOUND = "段界被占"       # 码 10
WHY_NOREC = "无记录"         # 码 11
WHY_KINDS = (WHY_BENT, WHY_AXIS_GAP, WHY_NO_START, WHY_COVER, WHY_BOUND, WHY_NOREC)
# 哪些类别按规矩必须指得出原文（弯管与轴缝是「写了的骨髓」，不是「写不进去」）
NEED_ORIGIN = (WHY_BENT, WHY_AXIS_GAP)

# 时长口径（木木 2026-11-09 06:13 定死，压过 6.6 的「不限时长」）：
# 一小时是报警线不是刀；>120 分钟才算过夜段、才判弯。零长不再判弯。
DUR_ALARM = 60
DUR_NIGHT = 120
# 断开阈值（木木 2026-11-12 00:50 定）：「有间断的不算长段」——相邻两拍隔超过
# 60 分钟就算断开，休息/睡觉的时间不许算成段长，只量最长那一截连着聊的。
DUR_GAP = 60
# 钟索引：一天一个文件，只服务轴守卫（验段起止），别读原文。
CLOCK_DIR = os.path.join(str(config.WS), ".dsh-switchman", "state", "clock")


def _ledger(path=None):
    """账本位置。试车时用 ERXIA_BENT 指到临时文件，免得把考题写成真账。"""
    return path or os.environ.get("ERXIA_BENT") or BATCH


def _receipt(path=None):
    """回执位置。试车同样可以指走（ERXIA_RCPT）。"""
    return path or os.environ.get("ERXIA_RCPT") or RCPT


def _daily_dir(path=None):
    return path or os.environ.get("ERXIA_DAILY") or DAILY_DIR


def _when(t):
    """认「2026-11-08 23:20」「2026-11-08 23:20:37」。认不出回 (None, None)。"""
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


def _abs(d, m):
    return (d.toordinal() - datetime.date(2000, 1, 1).toordinal()) * 1440 + m


# ------------------------------------------------------------------ 钟索引量时长
#
# 木木 2026-11-12 00:50 点破的毛病：老判据拿「钟面止点 - 起点」当段长，把「人不在」
# 的时间也算进去了。真例 2026-11-07 的 06:37-17:38 钟面差 661 分钟，其实只在
# 06:37-06:54 说了十七分钟话，06:55 到 17:29 一个拍都没有——按钟面量就误判成过夜段。
#
# 所以量段长要拿钟索引（state\clock\<YYYY-MM-DD>.txt）里的拍去拍：一天一个文件，
# 段头写会话号 + 拍数 + 首末，下面一行一拍（HH:MM:SS 木|夏）。相邻两拍隔超过
# DUR_GAP 分钟就断开，只量最长那一块的首拍到末拍。读不到钟就 fail-open 回钟面，
# 不崩、也不因为没钟就判弯。

def _clock_dir(path=None):
    """钟索引目录。试车用 ERXIA_CLOCK 指到临时目录，别读真钟。"""
    return path or os.environ.get("ERXIA_CLOCK") or CLOCK_DIR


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
      · 零长（起止同一分钟）**不再判弯**；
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


def span_minutes(span):
    """一段起止占多少分钟（跨零点按连续数轴算）。认不出回 None。"""
    a = str(span or "").split("-", 1)
    if len(a) != 2:
        return None
    m0, m1 = K.minute(a[0]), K.minute(a[1])
    if m0 is None or m1 is None:
        return None
    return (m1 - m0) if m1 >= m0 else (1440 - m0 + m1)


def over_line_note(day, sid, span, minutes, page_key="", path=None, when=None,
                   detail=None):
    """60~120 分钟的那一笔「尾巴超了一小时线」：整段留着，只记账、不判弯、不进排异。

    木木 2026-11-09 06:13：一小时是报警线不是刀；这条账是给人看的，不动轴、不动排异库。
    minutes 跟判弯用同一种量法（钟索引最长一截，measure_span）；detail 就是它回的那份，
    有断开的在账上补一句「这段中间断了 N 次，最长一截 X 分钟」。
    """
    if minutes is None or minutes <= DUR_ALARM or minutes > DUR_NIGHT:
        return None
    p = (path or os.environ.get("ERXIA_LINE")
         or os.path.join(str(config.ROOT), "state", "超线.jsonl"))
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
        sys.stderr.write("超线记账没写成：%s\n" % e)
        return None
    return row


# ------------------------------------------------------------------ 归属账（跨轴）
#
# 木木 2026-11-09 06:04 / 06:10 / 06:12 定的三条，都落在这本账上：
#   一、一天一轴照旧 0-24，两头各放宽一小时（前一天 23 点、次日 1 点）。跨在两轴之间的
#       一段，看哪边占的分钟多就整段归哪边；一样多归先开口那天（起点日）；不许为凑时间
#       把一段对话劈开。归属日怎么算只在 pages.axis_owner() 一处。
#   二、被划走那天的轴上缺一块，缺的那块要写明「整段划给哪天的轴、那边多多少分钟」，
#       不许当成漏记。
#   三、归属只有一个、写在明面上：被划走那天在**玻璃层**记一笔（页键、起止、原文绝对目录），
#       顺着能调回原文；原文只留一份，玻璃只做指向。玻璃不进正本骨骼、不算一拍。
#       （2026-11-11 05:36 木木定：别落成 <起止>-镜像.md 那种指路牌文件，走玻璃。）
#
# 这本账（state\归属.jsonl）是归属的唯一事实：轴行只是它的落点，镜像只是它的指针。
# 试车用 ERXIA_MOVE 指到临时文件，别把考题写成真账。

MOVE = os.path.join(str(config.ROOT), "state", "归属.jsonl")


def _move_ledger(path=None):
    """归属账位置。试车用 ERXIA_MOVE 指走。"""
    return path or os.environ.get("ERXIA_MOVE") or MOVE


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
    if m1 <= m0:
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
        sys.stderr.write("归属记账没写成：%s\n" % e)
        return None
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


def _excerpt(page_dir, n=3, width=70):
    """镜像里那两三行段头缩略：够一眼认出是哪一段，不抄正文。"""
    folder = os.path.basename(page_dir.rstrip("\\/"))
    p = os.path.join(page_dir, "%s-对话.md" % folder)
    try:
        with open(p, "r", encoding="utf-8") as fh:
            lines = [x.rstrip("\n") for x in fh]
    except OSError:
        return ["（原文页没找到：%s）" % p]
    out = []
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#") or s.startswith("[打]") or s.startswith("---"):
            continue
        if s.startswith("附："):
            break
        out.append(s[:width] + ("…" if len(s) > width else ""))
        if len(out) >= n:
            break
    return out or ["（原文页里没有可认的段头）"]


def _玻璃路径():
    """贴在轴上的那层玻璃：跨轴这件事记在这里，不另立文件（木木 2026-11-11 05:36 定）。

    夹具可以用环境变量 ERXIA_GLASS 改道——探针把 config.MEM 挪到临时目录、config.WS 还是
    真工作区；不改道，夹具就会往真玻璃里写假账。
    """
    p = os.environ.get("ERXIA_GLASS")
    if p:
        return p
    return os.path.join(str(config.WS), ".dsh-switchman", "axis", "玻璃.jsonl")


_改动模块 = {"m": None}


def _刷改动清单(天):
    """写完一笔顺手刷那一天的「轴改动清单」（木木 2026-11-11 06:01：按天、永久保留）。

    那一份是派生件，源头是这层玻璃；刷失败绝不影响玻璃本身。
    夹具把玻璃改道（ERXIA_GLASS）时由 改动清单.生成 自己拒写，免假账进真正本。
    """
    try:
        import importlib.util
        if _改动模块["m"] is None:
            p = os.path.join(str(config.WS), ".dsh-switchman", "run", "改动清单.py")
            spec = importlib.util.spec_from_file_location("_改动清单", p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _改动模块["m"] = m
        _改动模块["m"].生成(天)
    except Exception:
        pass


def _玻璃写(条):
    """往玻璃层追一行；同一段、同一天、同一类型只留一笔（重跑 land 不重复记）。"""
    p = _玻璃路径()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    try:
        with open(p, "r", encoding="utf-8") as fh:
            旧 = [json.loads(x) for x in fh if x.strip()]
    except (OSError, ValueError):
        旧 = []
    键 = (条.get("天"), 条.get("段"), 条.get("类型"), 条.get("页键"))
    for r in 旧:
        if (r.get("天"), r.get("段"), r.get("类型"), r.get("页键")) == 键:
            return p
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(条, ensure_ascii=False) + "\n")
    _刷改动清单(条.get("天"))
    return p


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
        with open(p, "r", encoding="utf-8") as fh:
            for x in fh:
                if not x.strip():
                    continue
                r = json.loads(x)
                if r.get("类型") != "跨轴归入":
                    continue
                if day and str(r.get("天")) != str(day):
                    continue
                if span and str(r.get("段")) != str(span):
                    continue
                出.append(r)
    except (OSError, ValueError):
        return []
    return 出


def mirror_write(entry, path=None):
    """跨轴那一段：在被划走那天和归属那天的玻璃层各记一笔，不立文件、不复制正文。

    2026-11-11 05:36 木木改的口径：别落成「指路牌」文件，走轴上玻璃那一层——
    玻璃是贴在轴上的二次图形（`.dsh-switchman\axis\玻璃.jsonl`），撕了轴照样读，
    也不是一份会被人当原文打开的文档。原来的 `<起止>-镜像.md` 从此不写。
    """
    if not entry:
        return ""
    pages = _page_dir(entry)
    页键 = entry.get("key") or K.make(entry.get("from_day"), entry.get("sid"), entry.get("span"))
    归属日 = str(entry.get("to_day") or "")
    说 = ("整段归 %s 的轴（那边 %s 分钟、%s 这边 %s 分钟，多 %s 分钟）；正文只一份，在 %s"
          % (归属日, entry.get("minutes_to"), entry.get("from_day"),
             entry.get("minutes_from"), entry.get("delta"), pages))
    记于 = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    到 = ""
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
            到 = _玻璃写(条)
        except OSError as e:
            sys.stderr.write("玻璃没记上 %s：%s\n" % (天, e))
    if not 到:
        return ""
    return "玻璃：%s（%s 各一笔）" % (
        到, "、".join(str(x) for x in (entry.get("from_day"), entry.get("to_day")) if x))


# ------------------------------------------------------------------ 空槽

SLOT_MIN = 30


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
            # 2026-11-14 拆骨：鸣铃真身已进册，这里改走册，删根上鸣铃壳
            from run.共用.册.鸣铃 import bent_rows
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
            dd, mm = _when(r.get("time"))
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

PAD_MIN = 1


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


def batch_mark(batch_id, items, why, batch_path=None, kind=WHY_BENT, info=None):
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
        sys.stderr.write("弯管整批记账没写成：%s\n" % e)
    return {"written": new, "missing": miss,
            "say": ("整批 %s 条入册%s" % (len(new),
                                         ("；缺 %s" % "、".join(miss)) if miss else "，五样齐"))
            if not miss else "整批 %s 条入册，但这批缺 %s——别忘了补" % (len(new), "、".join(miss))}


def batch_slip(batch_id, why, items, info=None, out_dir="", when=None):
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
        sys.stderr.write("入库单没写成：%s\n" % e)
        return ""


def downstream_receipt(batch_id, why, info=None, receipt_path=None, when=None):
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
        sys.stderr.write("给下游的回执没写成：%s\n" % e)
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


def daily_sheet(day, out_dir="", path=None):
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
        sys.stderr.write("日报没写成：%s\n" % e)
        return ""


def mark(anchors, why, batch_path=None, kind=WHY_BENT, origin=True):
    """把这一批置成随轴弯并写账。只加不减；写不进去就喊，不许把流程带崩。

    kind 必给：进库的每一条都得写清是哪种排异（木木 22:04）。
    origin：这一条指不指得出原文。弯管/轴缝必须给 True——它们本来就是「写了塞不进去」，
    库里那一段就是原文；写成 False 等于把骨髓弄丢，return 里会带一句提醒。
    """
    if kind not in WHY_KINDS:
        raise ValueError("排异原因不在册：%r（只认 %s）" % (kind, "、".join(WHY_KINDS)))
    note = ""
    if kind in NEED_ORIGIN and not origin:
        note = "⚠️ %s 这一类必须指得出原文，这条写成没有原文了" % kind
        sys.stderr.write(note + "\n")
    p = _ledger(batch_path)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z")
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
    new = [a for a in (anchors or []) if a and a not in old]
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as fh:
            for a in new:
                fh.write(json.dumps({"at": now, "item": "bent", "anchor": a,
                                     "why_kind": kind, "origin": bool(origin),
                                     "why": why, "key": a}, ensure_ascii=False) + "\n")
    except OSError as e:
        sys.stderr.write("弯管记账没写成：%s\n" % e)
    return (new, note) if note else new


# ------------------------------------------------------------------ 夹具

def _self_test():
    ok, fail = 0, 0

    def chk(name, cond, got=""):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("❌ %s%s" % (name, ("（实际：%s）" % (got,)) if got != "" else ""))

    # 判弯只看坐标（WB 6.6）。跨零点不算弯——页归起点日，键就是那一页的键。
    pk, why = judge_page("2026-11-08", "aef2fa70", "21:12-21:40")
    chk("四样都在一天、坐标算得出：放行",
        pk == "2026-11-08|aef2fa70|21:12-21:40" and why == "", (pk, why))

    pk, why = judge_page("2026-11-08", "aef2fa70", "23:20-00:15")
    chk("跨零点不算弯，键归起点日",
        pk == "2026-11-08|aef2fa70|23:20-00:15" and why == "", (pk, why))

    pk, why = judge_page("2026-11-08", "aef2fa70", "23:20-23:20")
    chk("零长不再判弯（木木 2026-11-09 06:13：弯只剩过夜段这一条）",
        pk == "2026-11-08|aef2fa70|23:20-23:20" and why == "", (pk, why))

    # 时长口径（木木 2026-11-09 06:13/06:14）：一小时是报警线不是刀，>120 才算过夜段。
    pk, why = judge_page("2026-11-08", "aef2fa70", "22:10-23:30")     # 80 分钟
    chk("一个小时到两小时：不判弯（整段留着）", pk != "" and why == "", (pk, why))
    lp = os.path.join(__import__("tempfile").mkdtemp(prefix="line-"), "超线.jsonl")
    row = over_line_note("2026-11-08", "aef2fa70", "22:10-23:30", 80, path=lp)
    chk("一个小时到两小时：只报一句尾巴超线、记一笔",
        bool(row) and os.path.isfile(lp) and "尾巴超了一小时线" in row["say"]
        and "不判弯" in row["say"], row)
    chk("不到一小时：不记超线", over_line_note("2026-11-08", "aef2fa70", "22:10-22:40", 30,
                                          path=lp) is None, "")
    pk, why = judge_page("2026-11-07", "aef2fa70", "22:30-01:00")     # 150 分钟，跨夜
    chk("超过两小时：判弯、叫过夜段", "过夜段" in why, why)
    chk("判弯文案说的是「摆不进轴」，不说聊天有问题/坏了",
        "摆不进" in why and "有问题" in why and "坏" not in why.split("——")[0], why)

    pk, why = judge_page("2026-11-08", "", "21:12-21:40")
    chk("页号没有：键造不出，判弯", pk == "" and why != "", (pk, why))

    pk, why = judge_page("2026-11-08", "aef2fa70", "不知道-21:40")
    chk("钟点认不出：键造不出，判弯", pk == "" and why != "", (pk, why))

    # 空槽：爬轴时看见中间少一块
    two = [{"day": "2026-11-08", "line": "- 21:00-22:00 [aef2fa70] 做了什么：前一格"},
           {"day": "2026-11-08", "line": "- 23:30-23:50 [aef2fa70] 做了什么：后一格"}]
    g = gaps(two, bent={})
    chk("中间空 90 分钟：报出来", len(g) == 1 and g[0]["minutes"] == 90, g)
    chk("槽里排异库没账：说清「连账都没记」", "连账都没记" in (g[0]["say"] if g else ""), g)

    touch = [{"day": "2026-11-08", "line": "- 21:00-22:00 [aef2fa70] 做了甲"},
             {"day": "2026-11-08", "line": "- 22:00-23:00 [aef2fa70] 做了乙"}]
    chk("首尾相接：不算空槽", gaps(touch, bent={}) == [], gaps(touch, bent={}))

    night2 = [{"day": "2026-11-08", "line": "- 23:00-00:30 [aef2fa70] 跨零点那格"},
              {"day": "2026-11-09", "line": "- 01:00-02:00 [aef2fa70] 凌晨下一格"}]
    g2 = gaps(night2, bent={})
    chk("跨零点那行的止点算对了（00:30→01:00 才 30 分钟，不够槽）",
        g2 == [] or g2[0]["minutes"] == 30, g2)

    withbent = {"x": {"time": "2026-11-08 22:40", "why": "轴缝"}}
    g3 = gaps(two, bent=withbent)
    chk("槽里排异库有账：报得出条数", g3 and g3[0]["in_bent"] == 1, g3)

    # 兜底起点：第一条消息起，止点让到下一段前面，留一分钟空余
    t1 = datetime.datetime(2026, 11, 8, 22, 5)
    s, e, _w = fallback_span(t1, datetime.datetime(2026, 11, 8, 22, 40))
    chk("兜底：起点是第一条消息，止点让到下一段前一分钟", (s, e) == ("22:05", "22:39"), (s, e))
    s2, e2, w2 = fallback_span(t1, datetime.datetime(2026, 11, 8, 22, 6))
    chk("下一段起点太近：不硬切，喊冲突", e2 == "" and "冲突" in w2, (s2, e2, w2))
    s3, e3, _w3 = fallback_span(t1, None)
    chk("下一段还没起：止点先空着", (s3, e3) == ("22:05", ""), (s3, e3))

    chk("兜出来的两段不重叠", not overlaps("22:05", "22:39", "22:40", "23:10"))
    chk("首尾相接算重叠（他最恶心的那种）", overlaps("22:05", "22:40", "22:40", "23:10"))
    chk("真压在一起也判得出", overlaps("22:05", "22:50", "22:40", "23:10"))
    chk("认不出就不判重叠，不拿大概当重叠", not overlaps("", "", "22:40", "23:10"))

    import tempfile
    tmp = tempfile.mkdtemp(prefix="bend-")
    bp = os.path.join(tmp, "排异批次.jsonl")
    got = mark(["a-1", "a-2"], "测试：整批归排异", bp)
    chk("落账：两条都写进去", got == ["a-1", "a-2"], got)
    again = mark(["a-1", "a-3"], "测试：整批归排异", bp)
    chk("再落一次不重复写", again == ["a-3"], again)
    with open(bp, "r", encoding="utf-8") as fh:
        n = len([x for x in fh.read().splitlines() if x.strip()])
    chk("账里共三条", n == 3, n)

    # 原因分类（木木 22:04：弯管是弯管，其他排异是其他排异，每条都要写清为什么）
    try:
        mark(["z-1"], "瞎写", bp, kind="看不出是啥")
        bad = False
    except ValueError:
        bad = True
    chk("原因不在册：当场拒，不许混着写", bad)
    r = mark(["a-4"], "测试", bp, kind=WHY_NO_START)
    chk("别的排异也能进库，只是类别不同", r == ["a-4"], r)
    r2 = mark(["a-5"], "测试", bp, kind=WHY_BENT, origin=False)
    chk("弯管写成没有原文：带一句提醒出来",
        isinstance(r2, tuple) and "必须指得出原文" in r2[1], r2)
    kinds = []
    with open(bp, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                kinds.append(json.loads(line).get("why_kind"))
    chk("账里每条都带着原因类别", kinds[:1] == [WHY_BENT] and WHY_NO_START in kinds, kinds)

    # 整批：轴 + 问 + 答 + 思考 + 接力，一个批次号串起来（木木 22:10）
    items = [{"role": r, "anchor": "b-%s" % r} for r in PRODUCTS]
    out = batch_mark("B1", items, "整批弯", bp)
    chk("五样齐：五条都入册、不点名缺谁", len(out["written"]) == 5 and not out["missing"], out)
    out2 = batch_mark("B2", [{"role": r, "anchor": "c-%s" % r} for r in PRODUCTS[:2]],
                      "整批弯", bp)
    chk("只塞了两样：入册但点名缺三样", out2["written"] and len(out2["missing"]) == 3, out2)
    try:
        batch_mark("B3", [{"role": "瞎写", "anchor": "x-9"}], "x", bp)
        badrole = False
    except ValueError:
        badrole = True
    chk("产物名字不在册：当场拒", badrole)
    # 整批只给弯管用：别的类别按轴自动排，不整批存（木木 22:12）
    try:
        batch_mark("B4", items, "x", bp, kind=WHY_NO_START)
        badbatch = False
    except ValueError:
        badbatch = True
    chk("整批入册不许给别的排异用（只有弯管才整批）", badbatch)

    # 批号：程序给，不靠人记得（木木 22:10）
    bid = next_batch_id("aef2fa70", "2026-11-08", "22:05", bp)
    chk("批号带会话、日期、钟点", bid == "aef2fa70-2026-11-08-2205", bid)
    with open(bp, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"item": "bent", "anchor": "b-x", "batch": bid},
                            ensure_ascii=False) + "\n")
    again = next_batch_id("aef2fa70", "2026-11-08", "22:05", bp)
    chk("同一坐标再起号不撞：加 -2", again == bid + "-2", again)
    chk("三段都空时也起得出号", bool(next_batch_id(path=bp)), "")

    # 三样产物（木木 2026-11-09 00:41 定）：入库单 / 下行回执 / 日报
    tdir = os.path.join(tmp, "排异", "B5")
    inf = {"day": "2026-11-08", "span": "22:29-22:29", "sid": "aef2fa70", "dir": tdir}
    five = [{"role": r, "anchor": "B5#%s" % r} for r in PRODUCTS]
    batch_mark("B5", five, "零长", bp, info=inf)
    last = {}
    with open(bp, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                o = json.loads(line)
                if o.get("anchor") == "B5#轴":
                    last = o
    chk("账上带了哪天、几点、原文在哪",
        last.get("day") == "2026-11-08" and last.get("start") == "22:29"
        and last.get("time") == "2026-11-08 22:29" and last.get("dir") == tdir, last)

    slip = batch_slip("B5", "零长", five, info=inf)
    chk("入库单落在这批自己的目录里", bool(slip) and os.path.isfile(slip), slip)
    txt = open(slip, "r", encoding="utf-8").read()
    chk("入库单写清批次号、为什么、原文在哪、五样齐",
        "B5" in txt and "零长" in txt and tdir in txt and "无，五样齐" in txt, txt[:80])
    slip2 = batch_slip("B6", "零长", five[:2],
                       info=dict(inf, dir=os.path.join(tmp, "排异", "B6")))
    txt2 = open(slip2, "r", encoding="utf-8").read()
    chk("缺样时入库单自己点名，不藏", "缺哪样：答、思考、接力" in txt2, txt2[-120:])

    rp = os.path.join(tmp, "回执.jsonl")
    rc = downstream_receipt("B5", "零长", info=inf, receipt_path=rp)
    rows = [json.loads(x) for x in open(rc, "r", encoding="utf-8").read().splitlines() if x.strip()]
    chk("回执说清这批没进正路",
        bool(rows) and rows[-1]["normal"] is False and rows[-1]["status"] == "作废",
        rows[-1] if rows else None)
    chk("回执明说别当已经入库", "别当已经入库" in rows[-1]["say"], rows[-1].get("say"))
    downstream_receipt("B5", "零长", info=inf, receipt_path=rp)
    n2 = len([x for x in open(rc, "r", encoding="utf-8").read().splitlines() if x.strip()])
    chk("同一批只回执一次", n2 == 1, n2)

    dl = daily("2026-11-08", bp)
    chk("日报按批算次数：五条算一次", bool(dl) and "摆不进轴的有 1 次" in dl[0], dl[:1])
    chk("日报措辞说的是摆不进轴，不是聊天有问题",
        any("不是聊天有问题" in x for x in dl), dl)
    chk("日报说清每次为什么", any("零长" in x for x in dl), dl)
    chk("没有摆不进轴的那天直说", any("没有摆不进轴的段" in x for x in daily("2026-11-01", bp)), "")
    sheet = daily_sheet("2026-11-08", os.path.join(tmp, "日报"), bp)
    chk("日报落成一张纸", bool(sheet) and os.path.isfile(sheet), sheet)

    # 归属账 / 镜像 / 缺口（木木 2026-11-09 06:04 / 06:10 / 06:12 定）
    mp = os.path.join(tmp, "归属.jsonl")
    page_dir = os.path.join(tmp, "记忆", "2026-11-08", "23.50-00.40")
    os.makedirs(page_dir, exist_ok=True)
    with open(os.path.join(page_dir, "23.50-00.40-对话.md"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("# 2026-11-08 23:50–2026-11-09 00:40 · 会话 aef2fa70\n\n"
                 "[打] = 键盘打的。\n\n**木木 [23:50]**\n\n聊到第二天了\n")
    e = move_note("2026-11-08", "2026-11-09", "23:50-00:40", 10, 40, sid="aef2fa70",
                  key="2026-11-08|aef2fa70|23:50-00:40", pages=page_dir, path=mp)
    chk("归属账：一笔落盘，起点/止点连成一条数轴",
        bool(e) and e["start_point"] == K.point("2026-11-08", "23:50")
        and e["end_point"] == K.point("2026-11-09", "00:40"), e)
    chk("归属账：同一笔不重记",
        move_note("2026-11-08", "2026-11-09", "23:50-00:40", 10, 40,
                  sid="aef2fa70", path=mp) is None, "")
    chk("公交车：从起点日和归属日两边都查得到这笔",
        len(move_rows(path=mp, day="2026-11-08")) == 1
        and len(move_rows(path=mp, day="2026-11-09")) == 1, move_rows(path=mp))
    old_mem = config.MEM
    config.MEM = os.path.join(tmp, "记忆")
    try:
        _old_glass = os.environ.get("ERXIA_GLASS")
        os.environ["ERXIA_GLASS"] = os.path.join(tmp, "玻璃.jsonl")
        try:
            mpath = mirror_write(e)
            with open(os.environ["ERXIA_GLASS"], "r", encoding="utf-8") as fh:
                玻璃 = [json.loads(x) for x in fh if x.strip()]
            镜 = [r for r in 玻璃 if r.get("类型") == "跨轴归入" and r.get("段") == "23:50-00:40"]
            chk("跨轴镜像不再立文件：两天各一笔玻璃",
                sorted(r.get("天") for r in 镜) == ["2026-11-08", "2026-11-09"], 镜[:2])
            chk("跨轴镜像：真目录里没有 -镜像.md",
                not os.path.exists(os.path.join(config.MEM, "2026-11-08", "23.50-00.40-镜像.md"))
                and not os.path.exists(os.path.join(config.MEM, "2026-11-09", "23.50-00.40-镜像.md")),
                mpath)
            chk("玻璃那笔：页键/归属日/原文绝对目录/多几分钟/正文只一份 都齐",
                all(r.get("页键") == "2026-11-08|aef2fa70|23:50-00:40"
                    and r.get("归属日") == "2026-11-09"
                    and page_dir in str(r.get("原文在"))
                    and "多 30 分钟" in r.get("新行", "")
                    and "正文只一份" in r.get("新行", "") for r in 镜), 镜[:1])
            for _d, _对面 in (("2026-11-08", "2026-11-09"), ("2026-11-09", "2026-11-08")):
                一 = 玻璃映射(day=_d, span="23:50-00:40", path=os.environ["ERXIA_GLASS"])
                chk("双面镜：%s 这边能看到对面 %s" % (_d, _对面),
                    len(一) == 1 and 一[0].get("对面") == _对面
                    and "正文只一份" in 一[0].get("新行", "")
                    and os.path.isdir(str(一[0].get("原文在"))), 一[:1])
            mirror_write(e)
            chk("玻璃只给指向、不给正文：没有段头缩略、没有对话原文",
                all("段头缩略" not in json.dumps(r, ensure_ascii=False)
                    and "做了什么：" not in str(r.get("新行", ""))
                    and os.path.isdir(str(r.get("原文在"))) for r in 镜), 镜[:1])
            chk("同一段重跑不重复记玻璃",
                len([x for x in open(os.environ["ERXIA_GLASS"], encoding="utf-8") if x.strip()]) == 2, mpath)
        finally:
            if _old_glass is None:
                os.environ.pop("ERXIA_GLASS", None)
            else:
                os.environ["ERXIA_GLASS"] = _old_glass
    finally:
        config.MEM = old_mem
    head = axis_head_lines("2026-11-09", path=mp)
    chk("轴顶：归属那天的头上写着跨轴归入、原文在哪",
        any("跨轴归入 23:50-00:40" in x and page_dir in x for x in head), head)
    chk("轴顶：被划走那天的头上写着划出、镜像在哪",
        any("划出 23:50-00:40" in x for x in axis_head_lines("2026-11-08", path=mp)), "")
    items = [{"day": "2026-11-08", "line": "- 21:00-22:00 [aef2fa70] 做了什么：前"},
             {"day": "2026-11-09", "line": "- 23:50-00:40 [aef2fa70] 做了什么：跨轴归入"},
             {"day": "2026-11-09", "line": "- 01:00-02:00 [aef2fa70] 做了什么：后"}]
    gm = gaps(items, bent={}, moved=move_rows(path=mp))
    chk("归属：划进来的那行按账上的坐标摆回原点，不多算 24 小时",
        all(g["minutes"] < 200 for g in gm),
        [(g["from"], g["to"], g["minutes"]) for g in gm])
    chk("归属：槽里这一笔记「程序」，带 owner_day 和 key",
        any(g["owner_day"] == "2026-11-09"
            and g["key"] == "2026-11-08|aef2fa70|23:50-00:40" for g in gm), gm)
    chk("归属：say 说清整段归哪根轴、那边多几分钟、不是漏记、顺着键能调回来",
        any("整段归 2026-11-09 的轴" in g["say"] and "多 30 分钟" in g["say"]
            and "不是漏记" in g["say"] and "2026-11-08|aef2fa70|23:50-00:40" in g["say"]
            for g in gm), [g["say"] for g in gm])
    chk("归属：被划走那天缺的那一块单独报一条存根（10 分钟）",
        any(g.get("stub") and g["minutes"] == 10 and g["owner_day"] == "2026-11-09"
            for g in gm), gm)
    chk("归属：没有归属账时一条归属账都不多报",
        not any(g.get("stub") or g["owner_day"] for g in gaps(items, bent={}, moved=[])), "")

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    print("%s 弯管 夹具：%d 过 / %d 不过" % ("✅" if fail == 0 else "❌", ok, fail))
    return 0 if fail == 0 else 1


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("--试", "--self-test"):
        return _self_test()
    if args[0] == "--日报":
        if len(args) < 2:
            print("要 --日报 <哪天>，例如 --日报 2026-11-08")
            return 2
        print("\n".join(daily(args[1])))
        return 0
    print("只认 --试 和 --日报 <哪天>。")
    return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                 # noqa: BLE001
        pass
    raise SystemExit(main())
