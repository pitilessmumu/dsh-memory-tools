# coding: utf-8
# DECISION: piece 整条搬进册，根上 route.py 只留一行导入 | when: 2026-11-13 | cause: 时间定位是纯查询，册要能自己站稳，不许反过来咬工地根上的 route
"""时间片：「这句话问的是哪一段时间」，回时间窗和原文，不回段。

2026-11-13 从工地根上的 route.py 搬进来——原 316-557 行那一整块（piece）+ 它脚底下
13 个 helper（db_span / _clean / _windows / _win_row / _hour / _day_segs / axis / _in_lib /
_names / _name_days / _literal_hits / _axis_lines / _pick_windows，连 _NOISE 那张表和
RE_VAGUE / RE_MEM_ASK / RE_WHEN / RE_STRETCH / STRONG / WEAK / WIN_MAX / _STOP_WORDS 几个常量）。

为什么单独成一册：这一条是「按时间找」的唯一入口，主程序、hybrid 的兜底位、route 三处都要调它；
留在根上，谁想用它就得把整份 route.py 拖进来，而 route.py 又只认工地根上的 config 和 DB——
册就永远站不住。搬进来以后它只问册里的件（时间词 / 定位 / 语义 / 打分 / 轴窗 / 轴标 / 路径），
一个根依赖都没有。

对外只暴露一个名字：

    piece(q, k=5, segs_ok=True) -> dict 或 None

三个出口（2026-11-05 木木定的，不是新加一层，是把原来那个「闭嘴」拆开）：真闲话闭嘴 /
问时间段给轴 / 问得含糊报范围加一个猜。segs_ok=False 是「优先位」用的，走到要吐段的地方
就回 None，把问题交回普通检索。签名、返回字典的键、note 文案全是 11-13 之前的原话，
一个字没改；只动了 import 和「DB 怎么拿」——原来模块级 `DB = str(config.DB)`，现在是
每次问 `路径.库当前()`（册的规矩：import 那一刻不干活）。
"""
import datetime
import re
import sqlite3

from . import 回话, 路径, 存储, 生僻字
from .时间词 import parse_time, parse_hours_ex, 反查窗
from .定位 import cells, RE_ACT
from .轴标 import tag
from .轴窗 import lane_on, window


def _库路():
    """当前该读哪份库：跟 config.DB 同一条口径（DB_INDEX 优先），但每次问 路径。

    原来这是 route.py 里的模块级 `DB = str(config.DB)`——import 那一刻就算路径，册里不许这么干。
    """
    return str(路径.库当前())


def _真段():
    """SQL 片段：只留「不是标准测试 ID」的段（判据见 回话.是标准测试ID）。

    2026-12-01（外审第 9 条）：这里原来一律 `sid NOT LIKE 'ac%'`，会把 sid 恰好以
    ac 开头的真实会话（ac12ab34）一起漏掉。窄判据只在 回话.py 一处，这里只取它的
    否定；本册里所有按 sid 排段的 WHERE 都走这里，别处不再手写这一句。
    """
    return 回话.非标准测试ID的SQL()


# ---------------------------------------------------------------- 时间轴

# 第三级的触发词：问的是「那段时间我们干了什么」。没有这些词的时间句不归它管
# （「今天天气怎么样」也带时间词，但问的是天，不是我们）。
# 泛问：问的是「那段时间干了些什么」，不是「某一件事怎么解决的」。
# 这类问题没有单一段能回答——它要的是汇总，所以不给答案，给记录（2026-11-02 16:1x）。
RE_VAGUE = re.compile(r"聊了什么|聊了啥|做了什么|做了啥|干了什么|干了啥|弄了什么|弄了啥|"
                      r"发生了哪些|发生什么|都干啥了|忙什么")

# 「记不记得 / 还记得 / 我们聊过」这类问法本身就是「我在问记忆」，不是闲话。
# 触发放宽的第二路（木木 2026-11-05）：带时间词是第一路，记忆问法是第二路——
# 哪怕一个字都圈不准，也该由这层接住、报范围、给一个猜，而不是掉回后面的层装没事。
RE_MEM_ASK = re.compile(r"记不记得|还记得|记得不|以前说过|之前说过|我们聊过|提过没|说过没|"
                        r"那天说过|那次说过")

# 问的是「什么时候 / 哪一次」。只有这种问法才该拿时间轴回答；
# 「换壳的水位是多少」虽然也提到名字，可它问的是那一格里的答案——拿轴去挡它，是答非所问。
RE_WHEN = re.compile(r"什么时候|哪一天|哪天|哪次|哪一回|几号|那次|那回|哪年|几月")


# 「那段」是明确要「那一段时间」，不是哪一句——2026-11-07 加。
# 没有它，「昨天下午那段」会被当成闲话（没有动作词就判「问的不是我们干过什么」），
# 而它其实是在要那一段的记录。它跟「干了什么」是同一类问法，只是更省字。
RE_STRETCH = re.compile(r"那段|那一段|这一段|那段时间|这段时间|那个时段|这个时段|"
                        r"那会儿|那阵子?")


# ---------------------------------------------------------------- 第三级：时间兜底（2026-11-05 重做）

# DECISION: 这一层先给「轴 + 窗」，段要翻窗之后才给 | when: 2026-11-05 | cause: 木木当场定的
# 他的原话：「我看时间轴，我看我判断大概可不可能在这段里边，然后我再去翻窗，有时会不会更好。」
# 所以这层的本事是回答「哪段时间」，不是「哪一句」。拿它直接吐段，等于把地图当车开。
# 同一件事还有三档速度：抽屉按名字取最快、时间轴按天/段锁次之、爬原文最慢最贵、目标是用不到。

# DECISION: 闭嘴拆成三个出口，不新加一层 | when: 2026-11-05 | cause: 木木一句话戳穿的
# 原来一个判断只开两个出口（命中 / 闭嘴），中间态被塞进闭嘴里，看着就像没有中间态。
# 同一个判断其实有三种归宿：真闲话（闭嘴）、问的是那段时间（圈窗列记录）、
# 问得含糊（报圈过的范围 + 给一个猜 + 请他补一句）。

STRONG = 0.30   # 落到段的线。跟一级闸同一条线，不另造数
WEAK = 0.20     # 只给窗、不给段的线（2026-11-02 实测：0.30 会把该答的全拦住）
WIN_MAX = 12    # 一屏最多列几个窗。再多就均匀取样，别列成一张表

# 抽屉格标题里这些尾巴不是名字，别拿它当专名去撞问句
_STOP_WORDS = ("怎么", "为什么", "什么", "哪个", "多少", "是不是", "要不要", "能不能", "在哪", "几次")


def db_span():
    """库的边界：最早、最晚一段，加总段数。说「没有」之前必须先看这个。"""
    con = 存储.开(_库路())
    lo, hi, n = con.execute(
        "SELECT MIN(time), MAX(time), COUNT(*) FROM segments "
        "WHERE %s" % _真段()).fetchone()
    con.close()
    return lo or "", hi or "", n or 0


def _clean(t, n):
    s = re.sub(r"\s+", " ", t or "").strip()
    return (s[:n] + "…") if len(s) > n else s


# DECISION: 按半小时切窗口（不是整小时、不是按天） | when: 2026-11-02 | cause: 现场逼的
def _windows(segs, minutes=30, 告警=None):
    """把一片聊天按半小时分组。窗口是这台机器上最自然的「小单位」：
    一次对话通常连续十几分钟就换话题，半小时窗口里的事往往是一件事。"""
    import datetime
    win = {}
    bad = 0
    for s in segs:
        tm = (s.get("time") or "")[:19].replace("T", " ")
        try:
            dt = datetime.datetime.fromisoformat(tm)
        except (ValueError, TypeError):
            # 格式不认识就跳过并计数，不许静默丢段——静默丢段会表现成「那几段神秘消失」。
            bad += 1
            continue
        key = "%s:%02d%s" % (dt.date().isoformat(), dt.hour, "00" if dt.minute < 30 else "30")
        win.setdefault(key, []).append(s)
    if bad:
        回话.记(告警, "半小时分组跳过 %d 段（时间格式不认识）" % bad)
    for k in win:
        win[k].sort(key=lambda s: s.get("time") or "")
    return win


def _win_row(key, segs):
    """一窗一行：什么时候、几段、开头说了什么。

    这是给人「判断大概是哪一段」用的，不是答案本身（木木 2026-11-05）。
    标题取窗内第一段的开头四十字——不概括、不总结，概括会丢掉他判断要用的细节。
    """
    return {"key": key, "n": len(segs),
            "t0": (segs[0].get("time") or "")[11:16],
            "t1": (segs[-1].get("time") or "")[11:16],
            "title": _clean(segs[0].get("text"), 40)}


def _hour(tm):
    """时间戳取小时；认不出（含 09:99 这种越界分钟）返回 -1，由调用方决定怎么说。

    2026-12-03 全审第 37 条：这里原来只切第 11–13 位，「09:99」照样算 9 点通过筛选，
    到 _windows 才被 fromisoformat 拒掉——统计于是报「1 段、零窗、坏时间 0」。
    现在整条时间戳都校验，越界的分/时一律算坏时间。
    """
    try:
        dt = datetime.datetime.fromisoformat(str(tm or "")[:19].replace("T", " "))
    except (ValueError, TypeError):
        return -1
    return dt.hour


def _绝对窗(dates, hr, 次日=False):
    """日期＋时段 → [(起, 止)]，两头都是完整 datetime。

    2026-12-03 全审 65-p2 ③：12-01 说「24点」＝12-02 00:00–01:00，不能只记一个
    「次日」的显示字段、筛选仍按 12-01。这里把日期和时段合成绝对窗，下游一律用它。
    没给时段就是那一整天；认不出的日期直接跳过（调用方另有库外判断）。
    """
    out = []
    for d in dates or []:
        try:
            base = datetime.datetime.fromisoformat(str(d)[:10])
        except (ValueError, TypeError):
            continue
        if hr:
            s = base + datetime.timedelta(hours=float(hr[0]))
            e = base + datetime.timedelta(hours=float(hr[1]))
        else:
            s, e = base, base + datetime.timedelta(days=1)
        if 次日:
            s += datetime.timedelta(days=1)
            e += datetime.timedelta(days=1)
        out.append((s, e))
    return out


def _day_segs(dates, hr=None, 窗=None):
    """取那几天（可按时段筛）的段。返回 (segs, bad_time)。

    时段筛掉的分两种：真没有，和「时间戳不合形」——后者不许当空档，
    那会把「有记录」清成「没记录」，正是假空档的一种（2026-11-02 代码审查抓出来的）。

    2026-12-03 全审第 37 条：坏时间原来只在给了 hr 时数；不给 hr 就一律 0，
    09:99 被算进正常段、到 _windows 才悄悄漏成零窗。现在不管有没有 hr，
    坏时间都先剔出来单独计数，进正常段的只剩真能解析的时刻。

    2026-12-03 全审 65-p2 ②③：给了 窗（绝对 datetime 对）就只按窗比；没给才退回
    hr 按小时浮点比——两头都按分钟，不再截整点。坏时间仍单独计数。
    """
    con = 存储.开(_库路())
    segs = []
    for d in dates:
        for a, t, tm in con.execute(
                "SELECT anchor, text, time FROM segments "
                "WHERE %s AND time LIKE ? ORDER BY time" % _真段(),
                (d + "%",)):
            segs.append({"anchor": a, "text": t or "", "time": tm})
    con.close()
    keep, bad = [], 0
    for s in segs:
        try:
            dt = datetime.datetime.fromisoformat(
                str(s.get("time") or "")[:19].replace("T", " "))
        except (ValueError, TypeError):
            bad += 1
            continue
        if 窗:
            if not any(a <= dt < b for a, b in 窗):
                continue
        elif hr:
            h = dt.hour + dt.minute / 60.0 + dt.second / 3600.0
            if not (hr[0] <= h < hr[1]):
                continue
        keep.append(s)
    return keep, bad


def axis(dates=None, cap=WIN_MAX, hr=None):
    """时间轴：一天一块，块里一行一个窗。不给日期就给库里最近有记录的几天。

    这是第三层最先摆出来的东西（木木 2026-11-05）：先看轴，判断事大概在哪一段，
    再决定翻哪个窗；不许跳过轴直接吐段，更不许拿它当爬原文的入口。

    hr 是「上午/下午」那种时段（左闭右开）。泛问里带了时段时必须照它筛——
    不筛的话「11-02 早上聊了什么」会把整天的窗都摆出来，等于没听见他说早上。
    """
    lo, hi, n = db_span()
    if not dates:
        con = 存储.开(_库路())
        dates = [r[0] for r in con.execute(
            "SELECT DISTINCT substr(time,1,10) d FROM segments "
            "WHERE %s "
            "ORDER BY d DESC LIMIT 7" % _真段())]
        con.close()
        dates.reverse()
    days = []
    for d in dates:
        # 2026-12-03 全审第 37 条：按天取段改走 _day_segs，坏时间（09:99 这种）
        # 才不会混进 n、又让 _windows 悄悄漏成零窗；bad_time 直接落到这一天的块上。
        segs, bad = _day_segs([d], hr)
        rows = [_win_row(k, v) for k, v in sorted(_windows(segs).items())]
        if len(rows) > cap:                    # 太多就均匀取样，别列成一整张表
            step = max(1, len(rows) // cap)
            rows = rows[::step][:cap]
        days.append({"date": d, "n": len(segs), "windows": rows, "bad_time": bad,
                     "t0": (segs[0]["time"] or "")[11:16] if segs else "",
                     "t1": (segs[-1]["time"] or "")[11:16] if segs else ""})
    return {"days": days, "lib": {"lo": lo, "hi": hi, "n": n}}


def _in_lib(date):
    """那一天在不在库的范围里。范围外和范围内的「没有」是两件事，说法不许混。"""
    lo, hi, _n = db_span()
    return bool(lo) and lo[:10] <= date <= hi[:10]


def _in_axis(date):
    """那一天轴上行没有行（axis_rows 是独立表，正本是 记忆\\轴\\<日期>.md）。

    2026-11-16 WB 外审挑出来的 P1：库外闸原来只认对话段边界（db_span 那口径本身对，
    但位置错），拿它挡所有日期问题（含轴车道）。于是「轴行有、对话段没进库」的那种天
    ——语料断档期（11-08 提料被搬走，到 11-16 接回）真实存在过——被误判成库外，
    轴车道明明能给行，也被这道闸挡在门外。口径补一条：轴上有行就不算库外。
    """
    try:
        con = 存储.connect()
        try:
            row = con.execute("SELECT 1 FROM axis_rows WHERE day=? LIMIT 1",
                              (str(date)[:10],)).fetchone()
        finally:
            con.close()
        return bool(row)
    except Exception:
        return False


def _in_box(date):
    """那一天在不在暂存箱的范围里（2026-11-29 加）。

    为什么要有：刀落只垒箱、不重建主库，所以问「今天」时主库覆盖
    （cover_max 还停在旧日子）会把今天判成「库外」，箱里当天的段连候选都进不来。
    箱里就是当天那几段——它在箱里，就等于那天的料已经在场上，不能拿旧库的边界
    把它挡在门外。读箱失败一律回 False，别因为箱子坏了改变旧行为。

    2026-12-03 全审第 2 条：老段头可能只写时分、不写日期（日期在箱账 staging.天 里），
    只看 segments.time 会把「账上明明是这一天」的箱段判成不在场。两处都认。
    """
    d = str(date or "")[:10]
    if not d:
        return False
    try:
        from . import 暂存箱 as _箱册
        箱 = _箱册.读箱()
        账 = 箱.get("账") or {}
        for s in 箱.get("segs") or []:
            if (s.get("time") or "")[:10] == d:
                return True
            if str((账.get(s.get("anchor")) or {}).get("天") or "")[:10] == d:
                return True
        return False
    except Exception:  # noqa: BLE001 —— 旁路故障，不改变「库外」的判断
        return False


def _有桥(date):
    """那一天有没有接力片（2026-12-03 全审第 37 条）。

    为什么要有：接力片是按页存的压缩交接，跟轴行一样是书签——它记下的日子，
    就说明那一段时期的料已经在场上。库外闸原来只认对话段边界、轴行、暂存箱，
    只有接力片的日期在查接力之前就被判成「库外」，`_桥片` 一次都轮不到。
    这里只判「那天有没有片」，时段对不对交给 `_桥片` 去筛：有片就先别判库外，
    哪怕这一小时对不上，也该落到「这一时段没有」而不是「这段时期没进库」。

    读片目录失败一律回 False，别因为旁路故障改变旧的「库外」判断。
    """
    d = str(date or "")[:10]
    if not d:
        return False
    try:
        from . import 接力 as _接力
        for k, _p in _接力.全部片():
            m = _接力.RE_KEY.match(k)
            if m and m.group(1) == d:
                return True
    except Exception:  # noqa: BLE001 —— 旁路故障，不改变「库外」的判断
        return False
    return False


def _names(q):
    """问句撞上了抽屉里哪件东西的名字。格标题去掉括号那截，加上别名行里像名字的短句。

    这是「触发放宽」（木木 2026-11-05）：带时间词是一路，问到抽屉里某件东西是另一路——
    「制府那事后来怎么弄的」没时间词，可它确实在问记忆里的东西，不该被当成闲话。
    """
    hits = []
    for c in cells():
        for word in re.split(r"[和与跟、／/,]", c["head"].split("（")[0]):
            word = word.strip()
            if len(word) >= 2 and word in q:
                hits.append(word)
        for part in (c["alias"] or "").replace("。", "、").split("、"):
            part = part.strip()
            if 4 <= len(part) <= 12 and part in q and not any(w in part for w in _STOP_WORDS):
                hits.append(part)
    out = []
    for w in hits:
        if w not in out:
            out.append(w)
    return sorted(out, key=len, reverse=True)      # 长的更具体，先留


def _name_days(name, cap=7):
    """库里提过这个名字的有哪几天、各多少段。名字只当门牌，不是答案。"""
    con = 存储.开(_库路())
    rows = list(con.execute(
        "SELECT substr(time,1,10) d, COUNT(*) FROM segments "
        "WHERE %s AND text LIKE ? "
        "GROUP BY d ORDER BY d DESC LIMIT ?" % _真段(),
        ("%" + name + "%", cap)))
    con.close()
    return rows


# 问句里这些不是名字，剥掉剩下的才当「像名字的字面」去看库里有没有
_NOISE = ("记不记得", "还记得", "记得不", "以前说过", "之前说过", "我们聊过", "提过没", "说过没",
          "那个", "这个", "东西", "事情", "事儿", "怎么回事", "怎么样", "后来", "到底", "是不是",
          "有没有", "我们", "什么", "为什么", "大概", "这段", "那段", "一下", "帮我", "找找")


def _literal_hits(q, cap=4):
    """问句里那几个像名字的字面，在库里撞上了几个。返回 (撞上的, 一个都没撞上的)。

    为什么要有这一下：错字（「制御」↔「智谱」）在字面上查不到，可用户分不清
    「库里确实没有」和「你没认出来」——两种在他那儿长得一模一样。音表还没接，
    所以至少要把「字面一个都没撞上」说出来。这是举证，不是猜。
    """
    runs = re.findall(r"[\u4e00-\u9fff]{2,}", q or "")
    cands = []
    for run in runs:
        t = run
        for w in _NOISE:
            t = t.replace(w, " ")
        for piece in t.split():
            if 2 <= len(piece) <= 6 and piece not in cands:
                cands.append(piece)
    cands = cands[:cap]
    if not cands:
        return [], []
    hits, miss = [], []
    con = 存储.开(_库路())
    for w in cands:
        row = con.execute("SELECT 1 FROM segments "
                          "WHERE %s AND text LIKE ? "
                          "LIMIT 1" % _真段(),
                          ("%" + w + "%",)).fetchone()
        (hits if row else miss).append(w)
    con.close()
    return hits, miss


def _axis_lines(ax, limit=WIN_MAX):
    """把轴压成给人读的几行：一天一行标题，下面挂窗。"""
    out = []
    for day in ax["days"]:
        out.append("%s（%s 段%s）" % (
            day["date"], day["n"],
            "，%s–%s" % (day["t0"], day["t1"]) if day["t0"] else ""))
        for w in day["windows"][:limit]:
            out.append("  %s–%s %d段 · %s" % (w["t0"], w["t1"], w["n"], w["title"]))
    return out


def _pick_windows(q, win, n=3):
    """按语义挑几个窗。挑不动就抛异常让上层闭嘴——不拿「最早三个窗」顶上。"""
    import numpy as np
    from . import 语义 as vecmod
    keys = sorted(win)
    reps = [" ".join(x["text"][:120] for x in win[k][:2]) for k in keys]
    qv = vecmod.encode([q], is_query=True)[0]
    rv = vecmod.encode(reps)
    order = list(np.argsort(-(rv @ qv)))[:n]
    return [keys[i] for i in order]


def _时间三样(嚼过, q):
    """时间这三样优先用嚼好的那份；老调用方式没给嚼过，就自己问时间词（行为一字不走样）。

    嚼过 = 咀嚼.嚼() 的返回。它里面的「时间」就是 时间词 算出来的原样，
    这里只取用、不重算——一句话只嚼一次，时间不解析第二遍。

    回 (哪天, 日期, 哪段, 绝对窗)。2026-12-03 全审 65-p2 ③：日期和时段在这里
    归一成 [(起, 止)] 完整 datetime；「次日」不许只留在显示字段里——12-01 的
    「24点」在这里就把日期拨到 12-02，下游消费者共用这个窗。
    """
    if isinstance(嚼过, dict) and "时间" in 嚼过:
        t = 嚼过.get("时间") or {}
        段 = t.get("哪段")
        label, dates = t.get("哪天"), t.get("日期")
        hr = tuple(段) if 段 else None
        次日 = bool(t.get("次日"))
    else:
        label, dates = parse_time(q)
        got = parse_hours_ex(q)
        hr = (got[0], got[1]) if got else None
        次日 = bool(got[2]) if got else False
    if 次日 and dates:
        拨 = []
        for d in dates:
            try:
                拨.append((datetime.date.fromisoformat(str(d)[:10])
                           + datetime.timedelta(days=1)).isoformat())
            except (ValueError, TypeError):
                拨.append(d)
        dates = 拨
    return label, dates, hr, _绝对窗(dates, hr)


def piece(q, k=5, segs_ok=True, 嚼过=None, 告警=None):
    """对外入口：跑 _piece，把「这轮跳过了什么」挂到返回 dict 的 warn 上。

    册不自己喊；话进返回值，印不印由调用方定。告警 给了就同时往那份表里追加。

    未来词在这里翻成「往回找的窗口」（2026-11-15 木木 01:53）：时间词册只负责算窗口，
    这里把它交给 _piece 的日子筛选，再把「这是未来题」这个标签挂到返回的 dict 上——
    上层要靠它把那句话改成「下面这些是你以前讲过的，不是对那天的回答」。
    """
    _告警 = 告警 if 告警 is not None else []
    _未来 = 反查窗(q)
    r = _piece(q, k=k, segs_ok=segs_ok, 嚼过=嚼过, 告警=_告警, 未来=_未来)
    if isinstance(r, dict) and _未来[0]:
        r.setdefault("future", _未来[0])
        r.setdefault("future_why", _未来[2])
    return 回话.附表(r, _告警) if isinstance(r, dict) else r


def _自家词(q, 告警=None):
    """这句里有几个生僻字词典里的自家词（回老壳 / 门房 / 补轴 / 报表对柜 …）。

    2026-11-16 20:22 木木放行接线。为什么要它：判闲话这一道门原来看的只有
    `定位.RE_ACT` 那张三十来字的动词表，自家词一个都不在里面——「昨天压缩为什么退 5
    回老壳」于是被判成「问的不是我们干过什么」，整层闭嘴，C 第 3、4 步也轮不到。
    有自家词就不许判闲话：这些字连在一起就是我们自己造的词，它一定在问我们的事。

    出错按「没有自家词」走：判据坏了顶多回到原来的样子，不许因此整层闭嘴。
    """
    try:
        return 生僻字.有(q, 告警=告警)
    except Exception as e:
        回话.记(告警, "生僻字词典读不了（%s: %s），这一句按没有自家词判" % (type(e).__name__, e))
        return []


def _piece(q, k=5, segs_ok=True, 嚼过=None, 告警=None, 未来=None):
    """第三级（时间兜底）：先判「这句归不归我管」，再分三个出口。

    出口（木木 2026-11-05 定，不是新加一层，是把原来那个「闭嘴」拆开）：
      真闲话   —— 带时间词，但问的不是我们干过什么 → 闭嘴，后面几层也不用跑
      问时间段 —— 圈得到范围、问的是那段时间 → 先给时间轴（一天一块、一窗一行），不给段
      问得含糊 —— 圈不到或圈到了对不上 → 报圈过哪儿、给一个猜、请他补一句
    锁得住（时间与主题都对上、重排 ≥ STRONG）才吐段；WEAK~STRONG 只给窗让他认。

    segs_ok=False 是「优先位」用的（2026-11-05）：只要那几个「不该给段」的出口，
    走到要吐段的地方就返回 None，把问题交回普通检索——两边不重复算，也不互相抢。

    说不出具体日期（「最近」「上次」）就不硬找：没有范围地搜一千多段，等于把老问题再犯一遍。
    """
    q = q or ""
    label, dates, hr, 窗们 = _时间三样(嚼过, q)
    # 未来词：把「明天/16号/以后」翻译成「这话是哪天说的」往回窗口（2026-11-15 木木 01:53）。
    # 为什么不拿它当日期筛子：往后的日子轴上根本不会有行，筛出来一定是空，然后把
    # 「那天还没来」说成「那天没记录」。所以要覆盖掉 parse_time 那份——parse_time 认的是
    # 过去的日子，一个未来词都不认，留着它反而会干扰。
    未来词, 未来窗, 未来说明 = 未来 or (None, None, "")
    if 未来词:
        label, dates = 未来词, 未来窗
    names = _names(q)
    mem_ask = bool(RE_MEM_ASK.search(q))
    # DECISION: 句子里点名「时间片」就不当闲话 | when: 2026-11-13 | cause: 「11月4号早上6点的时间片是什么」没有动作词，被判成闲话，答一句「问的不是我们干过什么」——人点名要这一层，这一层不该闭嘴
    显式要片 = "时间片" in q
    if not (label or dates or names or mem_ask or 显式要片):
        return None                       # 没时间、没名字、也不是在问记忆：交回上面几层

    # 一、真闲话：带时间词，但没有「聊/做/改」这类动作词，也没问到抽屉里的东西。
    # 「今天天气怎么样」命中「今天」，可它问的是天，不是我们——这一层出声就是错的。
    # 未来题不许吃这条闸（2026-11-15）：木木 01:49 的原话是「就算我问你明天几点开会，
    # 你该先想的是——我今天跟你说过几点开会吗」。他要的是往回翻，不是判它「问的不是我们」。
    # 自家词也不许吃这条闸（2026-11-16 20:22 木木放行）：见上面 _自家词 的说明。
    自家 = _自家词(q, 告警)
    if not 未来词 and not names and not mem_ask and not 显式要片 and not 自家 \
            and not RE_ACT.search(q) and not RE_STRETCH.search(q):
        return {"q": q, "route": "闲话", "segs": [], "cand": 0, "time": label, "dates": dates,
                "note": "%s问的不是我们干过什么，这层不出声" % (label or "这句")}

    # 二、说的那天在不在库里。范围外不许说「那天没聊」——那是「那段时期没进库」。
    # 未来题不走这条（2026-11-15）：往回窗口落在库外，只说明库还没建到那几天，不能拿它
    # 判死。判死的后果正好是木木举的那个例子——13 号说过「我 16 号有个会」，而 16 号
    # 在轴上当然没有行，这一层回一句「没记录」，答案就被关在门外了。
    # 2026-11-16 WB 外审 P1：这句原来是 `not any(_in_lib(d) ...)`——只认对话段边界。
    # 「轴行有、对话段没进库」的天（语料断档期真实存在过）会被误判成库外，轴车道明明
    # 能给行也被挡在门外。口径补一条：轴上有行就不算库外（_in_axis 见上）。
    # 2026-11-29 暂存箱：箱里有那天的段也不算库外——刀落垒箱、主库还没重建，
    # 拿旧库边界挡它，箱里当天的段就永远进不了检索（那一问会回「库外」）。
    # 2026-12-03 全审第 37 条：接力片也要先认——只在接力片里的日期（库里没段、轴上
    # 没行、箱里也没有）原来在这里就被判库外，下面 509 行那条接力车道一次都走不到。
    # 先问「那天有没有接力片」，有就不判库外，让下面照常筛时段。
    if dates and not any(_in_lib(d) or _in_axis(d) or _in_box(d) or _有桥(d)
                         for d in dates):
        lo, hi, n = db_span()
        if 未来词:
            回话.记(告警, "「%s」往回翻的 %s 不在库里（库里只有 %s 到 %s），这段还没进库——"
                          "照旧往下找，不拿它当「没记录」"
                    % (未来词, "、".join(dates), lo[:10], hi[:10]))
        else:
            return {"q": q, "route": "库外", "segs": [], "cand": 0, "time": label, "dates": dates,
                    "note": "%s不在库里：库里只有 %s 到 %s 这 %d 段。这不算「那天没聊」，"
                            "是那段时期没进库——说得出是哪一段，才许说这句话"
                            % ("、".join(dates), lo[:10], hi[:10], n)}

    # 三、只有名字没有日期：他在问「什么时候 / 哪一次」或「记不记得」时才给轴。
    # 「换壳的水位是多少」也提到名字，可它问的是那一格里的答案——拿轴挡它等于答非所问，
    # 那一问该交给抽屉和普通检索（2026-11-05 冒烟抓出来的，第一版把这两类混成了一种）。
    if names and not dates:
        if not (mem_ask or RE_WHEN.search(q)):
            return None
        rows = _name_days(names[0])
        if not rows:
            lo, hi, _n = db_span()
            return {"q": q, "route": "库里没有", "segs": [], "cand": 0, "time": label,
                    "dates": [], "names": names,
                    "note": "库里没出现过「%s」这三个字（库只有 %s 到 %s）。"
                            "音表还没接，错字我认不回来——换个写法，或者说大概是哪段时间"
                            % (names[0], lo[:10], hi[:10])}
        ax = axis([d for d, _c in rows])
        return {"q": q, "route": "时间轴", "segs": [], "cand": sum(c for _d, c in rows),
                "time": label, "dates": [d for d, _c in rows], "names": names, "axis": ax,
                "lines": _axis_lines(ax),
                "note": "库里提到「%s」的有 %d 天、共 %d 段：先给轴。说哪一天（或哪个时段），"
                        "我再翻那一窗" % (names[0], len(rows), sum(c for _d, c in rows))}

    # 四、圈时间。时段筛出来的三种情形分开说，不许混成一句「没有」。
    if dates:
        segs, bad = _day_segs(dates, hr, 窗们)
        # 坏时间不许静默：有正常段时也要说清楚剔掉了几段（全坏的情况下面单独走降级）。
        if bad and segs:
            回话.记(告警, "%s有 %d 段时间戳不合形，没算进正常段"
                    % (label or "、".join(dates), bad))
        # C 第 2 步（2026-11-16 接上）：这个时段在聊天段里是空的，先顺天壳爬当天的接力片，
        # 再顺带看一眼轴。接力片是书签（只持有位置），挑它不违反「不许整篇翻原文」。
        if not segs:
            片们 = _桥片(dates, hr)
            if 片们:
                return {"q": q, "route": "时间轴", "segs": 片们, "cand": len(片们),
                        "time": label, "dates": dates, "hours": hr, "接力片": True,
                        "note": "%s %s聊天里没有整段落进来的，但当天有 %d 片接力"
                                "（按页存的压缩交接，起止对得上这一段）"
                                % (label or "、".join(dates),
                                   ("%d–%d 点" % (hr[0], hr[1])) if hr else "", len(片们))}
        if not segs:
            # 【留档·闸关】2026-11-07 的轴车道：聊天段里这个时段是空的，先看轴——轴行的
            # 起止可能盖住这个时段（11-06 那条 06:51-18:15 的轴行就盖住整个下午）。
            # AXIS_LANE 关着时（2026-11-16 20:22 起默认开，要关给 AXIS_LANE=0） window() 返空表，下面这个 if 走不进去；关的理由是
            # 轴行属于事后摘要，不能顶替原文（见 axis.py「总闸」三条）。闸开回来就活，
            # 所以代码不删，只把「现在不走」写在脸上。
            axis_rows = []
            try:
                axis_rows = window(dates, hr)
                tag(axis_rows)
            except Exception as e:
                回话.记(告警, "轴段车道跳过（%s: %s）" % (type(e).__name__, e))
            if axis_rows:
                for _r in axis_rows:
                    _r.setdefault("score", 1.0)
                    _r["score_why"] = "轴行按起止定位，不是重排分"
                return {"q": q, "route": "时间轴", "segs": axis_rows, "axis_segs": axis_rows,
                        "axis_lane": True, "cand": len(axis_rows), "time": label,
                        "dates": dates, "hours": hr,
                        "note": "%s %s聊天里没有整段落在这一段的，但轴上有 %d 行"
                                "（每行带「日期｜会话号｜起止」，要原文按这把键翻页）"
                                % (label or "、".join(dates),
                                   ("%d–%d 点" % (hr[0], hr[1])) if hr else "整天",
                                   len(axis_rows))}
            if bad:
                return {"q": q, "route": "降级", "segs": [], "cand": bad, "time": label,
                        "dates": dates, "degraded": True,
                        "note": "%s有 %d 段记录，但时间戳全不合形，我没法按时段筛——"
                                "不敢说「没有记录」" % (label, bad)}
            # 2026-11-15 定：轴是过往的账本，只会往后长——「轴上没有」对过去是弱证据
            # （可能漏记，可以继续往下找），对将来才是终局。所以这两个「空档」出口不该再
            # 接管、再让检索闭嘴：把「原文里没有记录」写进告警，然后把问题交给全量检索。
            # 上面「时间轴/待补/含糊/闲话/库外」几个出口的接管行为一个字没动。
            回话.记(告警, "%s%s原文里没有记录（那几天一条聊天都没有）——轴对过去只是弱证据，"
                          "交给全量检索接着找"
                    % (label or "、".join(dates),
                       ("%d–%d 点" % (hr[0], hr[1])) if hr else "整天"))
            return None
    else:
        # 没落到具体哪天，两条路：一是给了时间意图（「最近/上次」）但锁不到哪一天，
        # 二是「记不记得…」这类只表明「我在问记忆」、一个把手都没给的。两条都不硬搜——
        # 没有范围地搜一千多段，等于把上午那个老问题再犯一遍。
        ax = axis(None)
        if mem_ask and not label:
            # 「问得含糊」出口长这样（木木 2026-11-05 定格）：报圈过的范围、给一个猜、
            # 再请他补一句。不是一句「没找到」了事，也不是沉默。
            lo, hi, n = db_span()
            hits, miss = _literal_hits(q)
            wins = []
            if hits or not miss:      # 字面撞上了才敢给猜；一个字都没撞上，猜出来的都是噪声
                try:
                    allsegs, _b = _day_segs([d["date"] for d in ax["days"]])
                    win = _windows(allsegs, 告警=告警)
                    wins = [_win_row(kk, win[kk]) for kk in _pick_windows(q, win)]
                except Exception as e:
                    回话.记(告警, "含糊出口的猜算不出来（%s）" % type(e).__name__)
            if miss and not hits:
                note = ("这句是在问记忆，可「%s」这几个字库里一个都没撞上（只有 %s 到 %s、"
                        "共 %d 段）。音表还没接，错字我认不回来——换个写法，或者说大概是哪段时间"
                        % ("、".join(miss), lo[:10], hi[:10], n))
            else:
                note = ("这句是在问记忆，但没给口子：库里只有 %s 到 %s、共 %d 段（%d 天）。"
                        "最像的几窗：%s。补一句大概是哪天、关于什么，我按那句再筛一遍"
                        % (lo[:10], hi[:10], n, len(ax["days"]),
                           "；".join(w["title"] for w in wins) or "（挑不出像的）"))
            return {"q": q, "route": "含糊", "segs": [], "cand": n, "time": label, "dates": [],
                    "axis": ax, "windows": wins, "guess": [w["title"] for w in wins],
                    "lines": _axis_lines(ax), "lit_hits": hits, "lit_miss": miss, "note": note}
        return {"q": q, "route": "待补", "segs": [], "cand": 0, "time": label, "dates": [],
                "axis": ax, "lines": _axis_lines(ax),
                "note": "「%s」锁不到具体哪天。库里最近有记录的是这 %d 天：%s。"
                        "说一句哪天（或关于什么），我按那句再筛一遍"
                        % (label, len(ax["days"]),
                           "、".join("%s %d段" % (d["date"], d["n"]) for d in ax["days"]))}

    # 四·五、点名要「时间片」的：把这一窗端出来，不按语义挑、不装成答案。
    # 「11月4号早上6点的时间片是什么」问的是这一层本身，不是哪段话答得上——那就照窗端。
    if 显式要片 and dates and segs:
        return {"q": q, "route": "时间片", "segs": list(segs[:k]), "cand": len(segs),
                "time": label, "dates": dates, "hours": hr,
                "note": "%s %s 这一窗里有 %d 段，照窗端出来（点名要时间片，不按语义挑）"
                        % (label or "、".join(dates),
                           ("%02d:00–%02d:59" % (hr[0], hr[1] - 1)) if hr else "整天", len(segs))}

    # 五、泛问（「那段时间聊了什么」）走列记录：不做检索、不打分，一窗一行交上去。
    # 单段检索对这种问题天然无效——硬给一段当整段时间的答案，等于编。
    # 【留档·闸关】2026-11-07 加的那条轴车道：这段时间轴上写了行就先交那几行。
    # AXIS_LANE 关着时（2026-11-16 20:22 起默认开，要关给 AXIS_LANE=0） axis_rows 恒空，note 里也不会再出现「轴上有 N 行」。
    if RE_VAGUE.search(q) or RE_STRETCH.search(q):
        ax = axis(dates, hr=hr)
        bad = sum(d.get("bad_time") or 0 for d in ax["days"])
        axis_rows = []
        lane = False
        try:
            lane = lane_on()
            axis_rows = window(dates, hr)
            tag(axis_rows)
        except Exception as e:
            回话.记(告警, "轴段车道跳过（%s: %s）" % (type(e).__name__, e))
        note = ("%s共 %d 段、%d 个窗口：先给轴。说哪一窗，我再展开那一窗的原文"
                % (label, sum(d["n"] for d in ax["days"]),
                   sum(len(d["windows"]) for d in ax["days"])))
        if axis_rows:
            note = ("%s（%s）轴上有 %d 行，就是这段的摘要；每行带「日期｜会话号｜起止」，"
                    "要原文按这把键翻页。%s"
                    % (label or "、".join(dates or []),
                       "%d–%d 点" % (hr[0], hr[1]) if hr else "整天",
                       len(axis_rows), note))
        else:
            if lane:
                note += "（这段时间轴上没写行，只给窗）"
        if bad:
            note += "（另有 %d 段时间戳不合形，没算进去）" % bad
        for _r in axis_rows:
            _r.setdefault("score", 1.0)
            _r["score_why"] = "轴行按起止定位，不是重排分"
        return {"q": q, "route": "时间轴", "segs": axis_rows, "axis_segs": axis_rows,
                "axis_lane": bool(axis_rows),
                "cand": sum(d["n"] for d in ax["days"]), "time": label, "dates": dates,
                "hours": hr, "axis": ax, "lines": _axis_lines(ax), "note": note}

    # 六、锁得住才给段。先按语义挑窗，再在窗里重排；窗挑不动就闭嘴，不拿最早三个顶上。
    if not segs_ok:
        # 优先位只收「不该给段」的那几个出口，走到这儿说明这句确实该给段——
        # 那就交回普通检索（它比这层更会挑句），别在这儿再算一遍。
        return None
    win = _windows(segs, 告警=告警)
    try:
        picked = _pick_windows(q, win)
    except Exception as e:
        回话.记(告警, "窗口语义不可用（%s），本问不做时间定位" % type(e).__name__)
        return {"q": q, "route": "降级", "segs": [], "cand": len(segs), "time": label,
                "dates": dates, "degraded": True,
                "note": "%s圈到 %d 段，但选窗用的语义模型不可用——不敢瞎挑，先闭嘴"
                        % (label, len(segs))}

    pool = [s for kk in picked for s in win[kk]]
    try:
        import numpy as np
        from . import 语义 as vecmod
        qv = vecmod.encode([q], is_query=True)[0]
        tv = vecmod.encode([s["text"][:400] for s in pool])
        sims = tv @ qv
        for i, s in enumerate(pool):
            s["score"] = round(float(sims[i]), 4)
        pool.sort(key=lambda s: -s["score"])
    except Exception as e:
        回话.记(告警, "片内语义跳过（%s）" % type(e).__name__)

    # 闸门：语义挑出来的段，还得被重排认过才许当答案。不设这道，
    # 「今天天气怎么样」会因为「今天」两个字被圈进来当场出声。
    try:
        from . import 打分 as rk
        top = pool[:max(k, 6)]
        scores = rk.rerank(q, [s["text"] for s in top], 告警=告警)
        for s, sc in zip(top, scores):
            s["rerank"] = round(float(sc), 4)
        keep = [s for s in top if s.get("rerank", 0) >= STRONG]
        maybe = [s for s in top if WEAK <= s.get("rerank", 0) < STRONG]
        keep.sort(key=lambda s: -s["rerank"])
        maybe.sort(key=lambda s: -s["rerank"])
    except Exception as e:
        # 重排器不可用 ≠ 没有答案。这两件事报同一句话，等于把「工具坏了」伪装成「闸门正常闭嘴」。
        回话.记(告警, "时间定位重排不可用（%s）" % type(e).__name__)
        return {"q": q, "route": "降级", "segs": [], "cand": len(segs), "time": label,
                "dates": dates, "windows": picked, "degraded": True,
                "note": "%s圈到 %d 段，但重排器不可用，我没有能力判断哪段答得上——先闭嘴"
                        % (label, len(segs))}

    wins = [_win_row(kk, win[kk]) for kk in picked]
    if keep:
        return {"q": q, "route": "时间定位", "segs": keep[:k], "cand": len(segs), "time": label,
                "dates": dates, "windows": wins,
                "note": "圈到 %s 的 %d 段，落到 %d 个窗；下面这几段重排都过 %.2f"
                        % (label, len(segs), len(picked), STRONG)}

    # 七、锁不住的两档：0.20~0.30 有窗候选让他认；更低的连窗都不可信，请他补一句。
    # 两档都给窗标题当「猜」——概括不写，原样递他判断。
    if maybe:
        return {"q": q, "route": "待确认", "segs": [], "cand": len(segs), "time": label,
                "dates": dates, "windows": wins, "guess": [w["title"] for w in wins],
                "note": "%s圈到 %d 段：最像的是这几窗（%s）。是这几件里的事吗？"
                        "说一声我展开那一窗" % (label, len(segs),
                                             "；".join("%s–%s %s" % (w["t0"], w["t1"], w["title"])
                                                      for w in wins[:3]))}
    return {"q": q, "route": "含糊", "segs": [], "cand": len(segs), "time": label,
            "dates": dates, "windows": wins, "guess": [w["title"] for w in wins],
            "note": "%s圈到 %d 段、%d 个窗，没有一段对得上。大概不是这几件：%s。"
                    "再补一句——大概是几点、关于什么，我按那句再筛一遍"
                    % (label, len(segs), len(win),
                       "；".join(w["title"] for w in wins[:2]) or "（窗里没挑出像的）")}


def _桥片(dates, hr=None):
    """C 第 2 步的头一环（2026-11-16 接上）：顺天壳往下爬时，先看当天的接力片。

    接力片是按页存的压缩交接（键 = 日期|页号|起止），跟轴行一样是书签：只持有位置、
    不持有原文，所以挑它不违反「不许整篇翻原文」。§3 第 2 步的原话就是
    「当天的接力片 + 顺带看一眼轴」，这里补的是前半截——原来只有「看轴」那一半在干活，
    `接力.读片()` 写好了没有调用方。

    给了时段就只要跟这个时段相交的片；一片都没有就返回空表，不往前后乱翻
    （乱翻等于把「顺天壳」做成「全库翻」）。
    """
    from . import 接力 as _接力

    out = []
    窗们 = []
    for d in dates or []:
        try:
            零点 = datetime.datetime.fromisoformat(str(d)[:10])
        except ValueError:
            continue
        左, 右 = hr or (0, 24)
        窗们.append((零点 + datetime.timedelta(hours=左), 零点 + datetime.timedelta(hours=右)))
    for k, _p in _接力.全部片():
        m = _接力.RE_KEY.match(k)
        if not m:
            continue
        day, page, st, en = m.groups()
        try:
            起 = datetime.datetime.fromisoformat(day + "T" + st.zfill(5 if len(st) <= 5 else 8))
            止 = datetime.datetime.fromisoformat(day + "T" + en.zfill(5 if len(en) <= 5 else 8))
        except ValueError:
            continue
        if 止 < 起:
            止 += datetime.timedelta(days=1)
        if not any(起 < 右 and 止 > 左 for 左, 右 in 窗们):
            continue
        body = _接力.读片(k) or ""
        if not body.strip():
            continue
        out.append({
            "sid": "",
            "anchor": "接力 %s %s-%s" % (day, st, en),
            "day": day,
            "t0": st,
            "title": "第 %s 页的接力片" % page,
            "text": body[:1200],
            "来源": "接力片",
            "score": 1.0,
            "score_why": "接力片按起止对时段，不是重排分",
        })
    return out
