# coding: utf-8
# DECISION: 命中照常返回、只往提醒通道喊一行，按命中次数计，只有「已入骨」才停响 | when: 2026-11-08 | cause: 木木 21:37 原话「它参与检索，但每一次检索你都得给我报一次错」；报错不许抛异常，把结果一声带崩就等于没有
"""响铃：排异轴可以进检索，但每命中一次都要喊一声。

木木 2026-11-08 21:37：「它参与检索，但是……你每一次检索你都得给我报一次错。」
WB 21:18 口径纸第六节把它写成规矩：不是关禁闭，是「进门必响铃」。

四条硬规矩（缺一条就是没接）：
  一、**报错 ≠ 抛异常**：命中照常返回，只往提醒通道喊一行；一声把结果带崩，又成了「没有」。
  二、**按命中次数计**：一条排异轴被三次查询命中就喊三声，不按查询算、不去重。
  三、**三样必须齐**：这条来自排异库、这条还没正经处理、需要切出来塞进骨骼；再带哪天哪段和拒绝码。
  四、**停报只有一种**：那条轴已经塞回骨骼（标了已入骨）才不响；不是「报过一次就停」。

⚠️ 这条是**新接线**：主检索池在 segments / seg_fts 里，排异册根本不在池子里，
所以这里读的是 `state\\journal.jsonl` 那份事实账，按问句的词面命中。
只挂提醒：不重排检索、不补那个没补全的器、不动主池结构、不开 lane_on()。

2026-11-14 从工地根 ``v3\\鸣铃.py`` 整份搬进册：``import config``（取 config.ROOT）改
``from . import 路径``（路径.根()）；``from run.共用 import 调/取``（读排异 / 排异类别）
改 ``from . import 弯``（弯.读排异 / 弯.类别）。命令行 main() 和夹具不跟着搬。
"""
import json
import os
import re
import sys

from . import 弯, 路径

# 已入骨的那几条：键放这里，命中就不再响。**唯一**的停报条件。
DONE = "排异已入骨.json"
NOSIGN = ("的", "了", "是", "在", "和", "与", "我", "你", "他", "她", "它", "吗", "呢", "吧", "啊", "这", "那")


def _state(*p):
    """账目录只认一处：走登记表的 状态()（场地\\state），跟生产写端同一个落点。

    2026-12-03：原来是 路径.根()/state（工作区根下那层，根本没人写），跟生产写端
    （轴本体 note_refuse/note_skip 写场地\\state）分家了，账永远读成空。
    """
    return os.path.join(os.fspath(路径.状态()), *p)


def done_keys(path=None):
    """已经塞进骨骼的那几条的键。文件不在就是一条都没入骨——不是全部沉默。"""
    p = path or _state(DONE)
    try:
        with open(p, "r", encoding="utf-8") as fh:
            k = json.load(fh)
        return set(k) if isinstance(k, list) else set()
    except (IOError, OSError, ValueError):
        return set()


def mark_done(keys, path=None):
    """标「已入骨」。只加不减；写不进去就报丧并回空表，不许回一份没落盘的「成功键」。"""
    p = path or _state(DONE)
    cur = done_keys(p) | set(keys or [])
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(sorted(cur), fh, ensure_ascii=False, indent=1)
        return sorted(cur)
    except (IOError, OSError) as e:
        # 2026-12-03：原来失败也回 sorted(cur)，调用方会以为已经标上；回空表说不成，
        # 这句报丧留在 except 里（尺二：报丧不算多嘴）。
        sys.stderr.write("排异入骨没记上（没有一条算标上）：%s\n" % e)
        return []


def _terms(q):
    """问句拆成词面：够两个字的才拿去比，别拿「的」「了」到处命中。"""
    out = []
    for w in re.split(r"[\s,，。?？!！、;；:：()（）\"'`]+", str(q or "")):
        w = w.strip()
        if len(w) >= 2 and w not in NOSIGN and w not in out:
            out.append(w)
    return out


def hits(q, rows=None, journal=None, debt=None):
    """这一问命中了排异库里的哪几条。没命中回空表——空表就是没命中，不是「静默」。"""
    rs = rows if rows is not None else 弯.读排异(
        journal or _state("journal.jsonl"), debt or _state("闸欠账.jsonl"))
    ts = _terms(q)
    if not ts:
        return []
    out = []
    _类 = 弯.类别
    for r in rs:
        if r.get("day") is None or r["kind"] not in (_类["拒"], _类["欠"]):
            continue
        hay = " ".join([r.get("line") or "", r.get("why") or "", r.get("start") or "", r["day"]])
        if any(t in hay for t in ts):
            out.append(r)
    return out


BATCH = "排异批次.jsonl"


def bent_rows(path=None):
    """已标「随轴弯」的那一批，按 anchor 索引（2026-11-08 21:54 立的账）。"""
    p = path or _state(BATCH)
    out = {}
    try:
        with open(p, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("anchor"):
                    out[r["anchor"]] = r
    except (IOError, OSError):
        pass
    return out


def _when(r):
    """批次账里的 time 是「2026-11-02 23:57:36」，拆成哪天、从几点。"""
    t = str(r.get("time") or "")
    day, _, hms = t.partition(" ")
    return day, (hms[:5] if hms else "")


def bent_ring(r, q, anchor):
    """带刺那一段的一声：三样齐，再带哪天哪段、因为什么进的库。"""
    day, start = _when(r)
    kd = r.get("why_kind") or "没写类别"
    origin = "（带原文）" if r.get("origin") else "（没有原文）"
    desc = str(r.get("why") or "")
    if kd not in desc:                # 账里的理由有的自己带着类别，别念成「轴缝：轴缝：…」
        desc = ("%s：%s" % (kd, desc)) if desc else kd
    return ("[排异] 这条来自排异时间轴库、不是主池：%s %s（%s%s，段 %s）｜"
            "它还没正经处理过，需要切出来塞进骨骼｜检索命中：「%s」"
            % (day or "(哪天不知道)", start or "(起点空)", desc, origin,
               anchor, str(q or "").strip()[:40]))


def bent_hits(res, bent=None):
    """这次检索结果里撞上了几段带刺的。按段计，不算问句。"""
    b = bent if bent is not None else bent_rows()
    segs = res.get("segs") if isinstance(res, dict) else None
    out = []
    for s in (segs or []):
        a = ""
        if isinstance(s, dict):
            a = str(s.get("anchor") or s.get("uid") or "")
        if a and a in b:
            out.append((a, b[a]))
    return out


def ring(r, q):
    """一声提醒：三样齐，再带哪天哪段、拒绝码。"""
    code = r.get("code")
    code = "无码" if code in (None, "") else str(code)
    return ("[排异] 这条来自排异时间轴库、不是主池：%s %s（%s，码 %s）｜"
            "它还没正经处理过，需要切出来塞进骨骼｜问句命中：「%s」"
            % (r["day"], r["start"] or "(起点空)", r["why"] or "(没写理由)", code,
               str(q or "").strip()[:40]))


def _锚(r, a=None):
    """一条提醒的锚：带刺段用它自己的段锚（sid-n），老账用它自己的页键。

    两套 id 不是一个体系（段锚 sid-n、页键 天|会话|起点），只在同一个锚串上合并；
    不拿「同会话同分钟」硬凑——同一分钟里可能真有两段（aef2fa70-1174/1175 就是），
    硬凑会把两条命中的其中一条吞掉，破了「一条不落」。
    """
    k = str(a or r.get("anchor") or r.get("key") or "")
    if k:
        return ("锚", k)
    return ("缺锚", str(r.get("sid") or ""),
            str(r.get("start") or r.get("time") or ""))


def rings(q, res=None, rows=None, journal=None, debt=None, done=None, batch=None):
    """检索跑完之后喊：命中几条喊几声，一条不落。

    两路都算命中：一是问句词面撞上拒/欠账（老路），二是**这次检索结果里**捞到了
    已标「随轴弯」的段。后者按段计——结果里带刺的段有几个就喊几声，一条都不许悄悄过去。

    返回喊了几声（夹具要数这个），同时把每一声挂到 res["bells"] 上——这就是登记，
    喊的事归外面那层（2026-11-14 06:44 木木定：报一次警就够了，册里不再自己往 stderr
    重复说第二遍）。主流程不停、结果不动，结果条目本身不许删。
    """
    ds = done if done is not None else done_keys()
    hs = [r for r in hits(q, rows=rows, journal=journal, debt=debt) if r.get("key") not in ds]
    bn = [(a, r) for a, r in bent_hits(res, batch) if a not in ds]
    # 2026-12-03：两路原来直接相加，同一个锚会被报两遍。按锚去重再合并，
    # 一声只留一条；两路之外、同一个锚重复出现的也只喊一次。
    已报 = set()
    out = []
    for r in hs:
        锚 = _锚(r)
        if 锚 in 已报:
            continue
        已报.add(锚)
        out.append(ring(r, q))
    for a, r in bn:
        锚 = _锚(r, a)
        if 锚 in 已报:
            continue
        已报.add(锚)
        out.append(bent_ring(r, q, a))
    # 2026-11-14 06:44 木木定：报一次警就够了。这里原来把每一声再写一遍 stderr，
    # 可它已经把话放进 res["bells"]、也 return 了几声——那等于报第二次警，删掉。
    # 册只 return，喊归外面那层。
    if res is not None and out:
        try:
            res.setdefault("bells", []).extend(out)
        except (AttributeError, TypeError):
            pass                      # 结果不是 dict 就不挂，喊过就够了
    return len(out)
