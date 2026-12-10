"""排异时间轴：程序拒了的那一格，单独记在轴旁边。

木木 2026-11-08 21:11:55 定（原话一字未改见 记忆\轴\2026-11-08.md 第 17 行）：
「如果说程序拒绝了……你单独给他列个小册，就说排异单独列个空，就是排异时间轴，
哪天你真发现轴缺了，你先去排异时间轴看一看。你就知道到底什么原因了，
然后你就可以告诉我们，选择考虑怎么给他分隔、给他排。」

这一册只做一件事：把「轴缺了」分成三种，各有出处，不许含混——
  一、程序拒了（`state\\journal.jsonl` 里 item=block）：有码、有理由、有当时该走的路。
  二、我没写（`state\\闸欠账.jsonl` 里 kind=land-skip）：记下了欠着，欠账要补。
  三、空白：两份账都没有记录。要么本来就没话（合法），要么是缺口——不许拿「空白」
      两个字含糊过去，得回头核那一段正文里到底有没有他的话。

⚠️ 这一册是**视图**，不是第二个落点：事实只有 `state\\journal.jsonl` 与
`state\\闸欠账.jsonl` 这两份机器账（写它们的是 run\\axis-at-compact.py 的
note_refuse / note_skip）。这里一个字都不写盘，只读、只念。要看就现跑，别存副本；
真要一份能双击打开的，用 --写 落一张快照，抬头会写明生成到哪一刻。

⚠️ 不许在这个文件里改判据：拒还是放行由 qualify() 四格判，这一册只负责
「拒了以后别忘了」。也不许在这里新加一把「钟点换分钟」的尺子——一律走 key.minute。

单独跑：`python reject.py`（自带小考题，全过退 0，有一条不过退 1）。
看某天：`python reject.py --看 2026-11-07 --账 <journal.jsonl> [--欠 <闸欠账.jsonl>] [--排异 <排异批次.jsonl>]`
落快照：加 --写 <记住要写到哪个 .md>
（不给 --排异 就只念拒和欠；那条路一直是这样，不因为多了这一册就变。）
"""

import datetime
import json
import os
import sys

import run.共用.册.键 as K  # 2026-11-14 拆骨：键真身已进册，改走册

# journal.jsonl 里两种记录的标记
ITEM_BLOCK = "block"        # 拒绝
ITEM_SKIP = "land-skip"     # 认不到段、当场跳过（欠账）
ITEM_BENT = "bent"          # 排异批次账：弯了塞不进去的那些（五样整批入册）

KIND_REFUSE = "拒"
KIND_DEBT = "欠"
KIND_UNNOTED = "欠没记"
KIND_GATE = "闸"
KIND_BLANK = "空白"
KIND_BENT = "排异库"        # 上面三种之外的第四册：已经归了排异库的那些条

_NO_TIME = 10 ** 9          # 起点认不出时排最后：不许冒充 00:00

# 拒绝码 -> 一句处置。码表在 run\axis-at-compact.py 顶上（REFUSE_COVER 4 …）。
# 10、11 是切这一段自己拒的码（pages.py 用），跟写轴的 4~9 分开编，一眼能看出是谁拒的。
CODE_FOLDER_TAKEN = 10
CODE_NO_RECORDS = 11

VERDICT = {
    4: "起点落在本页已有的那一段里了——同页只画一条线，这是覆盖，没有商量余地；要动只能拆行。",
    5: "夹在两段中间（回老壳）——这一段别人正在写，不许往里插，等它跑到本页尾巴再写。",
    6: "本页认不到段行——先看段行在不在、起点对不对，不是轴的问题。",
    7: "写完回读对不上——先查那一行到底落了没有，对不上就拆行重来。",
    8: "起点没算出来——这一格不是「不许写」，是「当时算不出从哪儿起」；那一行后来得由 land 带 --start 补上，欠着算欠账。",
    9: "正本已经结账、正文跟账里不一样——先拆行，别硬改。",
    10: "这个起点已经有段了——段界由先切的人定，要切只能从那一格的止往后接；这一趟没落盘。",
    11: "这个区间里没有记录——不是程序坏了，是时间/会话号对不上；先核对再切。",
}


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
        if str(r.get("kind") or "") != ITEM_SKIP:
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


def _sid_of_key(k):
    """键的第二段是页号（可能带 session- 前缀）。"""
    p = str(k or "").split("|")
    return p[1].strip() if len(p) > 1 else ""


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


def note(journal_path, day, start, code, why, hint, session="", mode="cut"):
    """往事实账本里补一行「拒了」。

    写轴那条路有自己的 note_refuse（run\axis-at-compact.py），这一条是给**切页**用的：
    以前切不动只打一行 stdout（`⏸ 这一天已经有起点…`），到线以后没人回头读 stdout，
    这一拒就等于蒸发了。木木 2026-11-08 21:11:55 定的就是「拒绝的都要有个地方放着」。

    记账失败不许把切页带崩：拒还是拒，只是没记上——那就打到 stderr 由人看得见。
    """
    d = os.path.dirname(journal_path)
    try:
        if d:
            os.makedirs(d, exist_ok=True)
        row = {
            "at": datetime.datetime.now(datetime.timezone.utc)
                  .isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "item": "block",
            "key": "%s|session-%s|%s" % (day, session, start),
            "code": code,
            "why": why,
            "hint": hint,
            "session": session,
            "start": start,
            "mode": mode,
        }
        with open(journal_path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row
    except Exception as e:                       # noqa: BLE001
        sys.stderr.write("排异记账没写成：%s\n" % e)
        return None


def intended_line(r):
    """当时要写的那一行，长什么样。

    有起点就照轴上那条的形状写（止点还没算出来就拒了，所以是 ??）；连起点都没有，
    就照实说写不成——不许拿 00:00 顶一个假钟点上去。
    """
    sid = r["sid"] or "????"
    if not r["start"]:
        return "- ??:??-?? [%s] …（连起点都没算出来，这一行根本写不成）" % sid
    return "- %s-?? [%s] …（止还没算出来就拒了）" % (r["start"], sid)


def _stamp(r):
    """念给人听的时刻：有起点用起点；连起点都没有就照实说它记于哪一刻。"""
    if r["start"]:
        return r["start"]
    tail = (r["at"] or "")[-5:]
    return "记于 " + tail if tail else "起点空"


def _group(part, kind):
    """同一天里，同一种拒（同码同理由）合成一笔念——十次「起点空」念十遍等于没念。

    合成不丢东西：每一笔都还在 rows 里，时刻照实列出来。
    """
    seen, out = {}, []
    for r in part:
        if r["kind"] != kind:
            continue
        k = (r["code"], r["why"])
        if k not in seen:
            seen[k] = {"row": r, "rows": []}
            out.append(seen[k])
        seen[k]["rows"].append(r)
    return out


def _when_text(rows):
    """这一组各是几点：有起点报起点；一个起点都没有，就报它记于哪一刻（不冒充钟点）。"""
    starts = [r["start"] for r in rows if r["start"]]
    blank = len(rows) - len(starts)
    if starts:
        s = "、".join(starts)
        if blank:
            s += "（另 %d 次连起点都没算出来）" % blank
        return s
    ats = [(r["at"] or "")[-5:] for r in rows if r["at"]]
    return ("都记于本机：" + "、".join(ats)) if ats else "（连记于哪一刻都没有）"


def render(rs, day=None, bent=None):
    """念给人听的那一册：按天分段，天里按钟点排；闸上那些记在末尾，单列。

    bent：排异批次账读出来的那些条（bent_rows）。给了就在末尾单列一节——
    「已经归了排异库的」跟「当场被拒的」不是一回事，混在一起就看不出类别（木木 22:04）。
    """
    lines = []
    days = [day] if day else sorted({r["day"] for r in rs if r["day"]})
    gates = []
    for d in days:
        part = for_day(rs, d)
        if not part:
            lines.append("==")
            lines.append("%s：这一册里没有记录（拒和欠都没有）——那就是空白，得回头看正文里有没有他的话。" % d)
            continue
        axis_part = [r for r in part if r["kind"] in (KIND_REFUSE, KIND_DEBT)]
        gates.extend(r for r in part if r["kind"] == KIND_GATE)
        lines.append("==")
        if not axis_part:
            lines.append("%s：轴这一格没有排异记录（只有闸上记过 %d 笔，扫一眼末尾）"
                         % (d, len(part)))
            continue
        n_ref = sum(1 for r in axis_part if r["kind"] == KIND_REFUSE)
        n_debt = len(axis_part) - n_ref
        lines.append("%s：拒 %d 次、欠 %d 笔" % (d, n_ref, n_debt))
        for g in _group(axis_part, KIND_REFUSE):
            r = g["row"]
            lines.append("- 程序拒了（码 %s）%d 次：%s｜%s"
                         % (r["code"], len(g["rows"]), _when_text(g["rows"]), r["why"]))
            v = VERDICT.get(r["code"]) if isinstance(r["code"], int) else None
            if v:
                lines.append("  这一拒是什么意思：%s" % v)
            lines.append("  打算写：%s" % intended_line(r))
            _line = r.get("line") or ""
            if _line:
                lines.append("  原文（逐字）：%s" % _line)
                # 木木 21:40：轴弯了，接力也弯，那份时间原文也是弯的——排异库里一条原文
                # 可能跨到第二天，甚至带着那块纯净原件。这里只标出来，绝不按天切它。
                _sp = K.of_line(r["day"], _line)
                if _sp.get("span") and _sp.get("next_day"):
                    lines.append("  ⚠️ 这条原文跨到第二天（归 %s 这一页，别按一天切它）" % r["day"])
            else:
                lines.append("  原文：没留下——这是缺陷，木木 21:37 说排异库存的就是他写的那份")
            if r["hint"]:
                lines.append("  当时该走的路：%s" % r["hint"])
        for g in _group(axis_part, KIND_DEBT):
            r = g["row"]
            lines.append("- 我没写（欠着）%d 笔：%s｜%s"
                         % (len(g["rows"]), _when_text(g["rows"]), r["why"]))
        same = (sum(1 for r in axis_part if r["kind"] == KIND_REFUSE)
                and sum(1 for r in axis_part if r["kind"] == KIND_DEBT))
        if same:
            lines.append("  （上面「拒」和「欠」是同一件事的两头：程序当场拒，钩子同时把这一格记成欠账。）")
    if gates:
        lines.append("==")
        lines.append("闸上记过 %d 笔（不是轴拒，是那一趟压缩缺东西没放行——别拿它当轴缺的原因）" % len(gates))
        for r in gates:
            lines.append("- %s %s [%s] %s" % (r["day"][-5:], _stamp(r),
                                              r["sid"] or "(页号空)", r["why"]))
    if bent:
        lines.append("==")
        lines.append("排异库这一册（%d 条：写了塞不进去、先归这里的那些）" % len(bent))
        lines.extend(bent_report(bent, day))
    return lines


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


def brief(rs, days, limit=2):
    """自查用的一小段：只报哪一格被拒了、为什么。不铺开。"""
    out = []
    for d in days:
        part = _axis_rows(rs, d)
        if not part:
            out.append("%s：排异里没有记录（空白——要么本来没话，要么就是缺口）" % d)
            continue
        seen = part[:limit]
        bits = ["%s %s（码 %s）" % (r["start"] or "起点空", r["kind"], r["code"]) for r in seen]
        more = "" if len(part) <= limit else "，另 %d 笔" % (len(part) - limit)
        out.append("%s：%s%s" % (d, "、".join(bits), more))
    return out


def bent_rows(bent_path):
    """读排异批次账：只认 item=bent，别的（页/轴/接力的通过记录）不进这一册。

    time 是本地时间的「2026-11-02 23:57:36」，从它取哪天、从几点——不另起一把尺子。
    why_kind 是那一笔的类别（弯管 / 轴缝 / 起点算不出 / 覆盖冲突 / 段界被占 / 无记录），
    木木 2026-11-08 22:04 定的：弯管是弯管，其他排异是其他排异，视图里不许糊成一片。
    """
    rs, _bad = _jsonl(bent_path)
    out = []
    for r in rs:
        if str(r.get("item") or "") != ITEM_BENT:
            continue
        t = str(r.get("time") or "").strip()
        k = str(r.get("key") or r.get("anchor") or "")
        out.append({
            "kind": KIND_BENT,
            "day": t[:10] if len(t) >= 10 else _day_of(k),
            "start": t[11:16] if len(t) >= 16 else "",
            "sid": short(r.get("sid") or _sid_of_key(k)),
            "code": None,
            "why_kind": str(r.get("why_kind") or ""),
            "origin": r.get("origin") is True,
            "batch": str(r.get("batch") or ""),
            "anchor": str(r.get("anchor") or ""),
            "why": str(r.get("why") or "").strip() or "（账上没写理由——这是缺陷，不是空白）",
            "hint": "",
            "at": _local(r.get("at")),
            "key": k,
        })
    out.sort(key=lambda r: (r["day"], _when(r["day"], r["start"]), r["start"]))
    return out


def bent_report(bs, day=None):
    """排异库那一节：按类别点数，说清每类带不带原文、有哪几个批次。

    只点两类东西：原文指不指得出来（弯管和轴缝必须指得出），以及弯管有没有批次号
    （五样得一个批号串起来）。轴缝没有批号不是缺陷——它是按轴机械切的，本来就不整批。
    """
    if not bs:
        return ["排异库这一册：一条都没有——那是空白，要回头看是不是连账都没记"]
    part = [r for r in bs if (not day or r["day"] == day)]
    if not part:
        return ["%s：排异库里没有记录" % day]
    out = []
    for kd in sorted({r["why_kind"] for r in part}):
        got = [r for r in part if r["why_kind"] == kd]
        noorigin = sum(1 for r in got if not r["origin"])
        days = sorted({r["day"] for r in got})
        o = "都指得出原文" if not noorigin else "%d 条指不出原文" % noorigin
        out.append("- %s %d 条：%s｜%s"
                   % (kd or "（没写类别）", len(got), "、".join(d[-5:] for d in days), o))
    bend = [r for r in part if r["why_kind"] == "弯管"]
    if bend:
        batches = sorted({r["batch"] for r in bend if r["batch"]})
        if batches:
            head = "、".join(batches[:8])
            more = "…（另 %d 批）" % (len(batches) - 8) if len(batches) > 8 else ""
            out.append("  弯管的批次号：%s%s" % (head, more))
        lone = sum(1 for r in bend if not r["batch"])
        if lone:
            out.append("  ⚠️ 弯管里有 %d 条没有批次号——五样要一个批号串起来，缺了捞不齐" % lone)
    return out


def _write(path, rs, bent=None):
    """落一张快照。抬头写清哪一刻生成的、源是哪两份账、三个名字怎么读——免得被当成第二份事实。"""
    body = ["# 排异时间轴（快照）", "",
            "生成于 %s（本机）" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "源：`state\\journal.jsonl`（拒）+ `state\\闸欠账.jsonl`（欠）"
            "+ `state\\排异批次.jsonl`（已归排异库的，末尾单列一节）。",
            "这一张是视图，事实在那两份机器账里；别手改这一张，要最新的就现跑：",
            "",
            "    .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\v3\\reject.py "
            "--账 .dsh-switchman\\state\\journal.jsonl --欠 .dsh-switchman\\state\\闸欠账.jsonl"
            + (" --排异 .dsh-switchman\\state\\排异批次.jsonl" if bent is not None else "")
            + " --写 %s" % path,
            "",
            "三个名字怎么读（木木 2026-11-08 21:11:55 定）：",
            "  · 程序拒了——它当场不肯写这一行，理由和「这一拒是什么意思」都在下面；",
            "  · 我没写——钩子记下了欠着，这一行得我补；",
            "  · 空白——那一格连段都没有，本来就没话。有话没轴从来不叫空白。",
            ""]
    body.extend(render(rs, bent=bent))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(body) + "\n")
    return path


# ------------------------------------------------------------------ 小考题

def _self_test():
    """这一册自己的考题：只拿临时文件喂它，不读真账、不写盘。

    照木木 21:01 那条「单模块去出题」来：一个模块一套题，自己跑一遍，
    对不上退 1。整块搬走也不怕——除了标准库只显式 import key。
    """
    import tempfile
    ok, fail = 0, 0

    def chk(name, cond, got=""):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("❌ %s%s" % (name, ("（实际：%s）" % got) if got != "" else ""))

    tmp = tempfile.mkdtemp(prefix="reject-")
    jp = os.path.join(tmp, "journal.jsonl")
    dp = os.path.join(tmp, "闸欠账.jsonl")
    with open(jp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"at": "2026-11-07T12:16:52.929Z", "item": "block",
                             "key": "2026-11-07|session-aef2fa70-cd51|20:05", "code": 8,
                             "why": "起点是空的", "hint": "先看账本最后一行",
                             "session": "aef2fa70-cd51-42b6", "start": "20:05"}, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"at": "2026-11-07T10:51:09.728Z", "item": "block",
                             "key": "2026-11-07|session-aef2fa70-cd51|06:37", "code": 4,
                             "why": "这是覆盖，不是新段", "hint": "给正确键",
                             "session": "aef2fa70-cd51-42b6"}, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"at": "2026-11-07T09:00:00.000Z", "item": "block",
                             "key": "2026-11-05|session-aef2fa70-cd51|23:50", "code": 4,
                             "why": "覆盖", "hint": "拆行",
                             "session": "aef2fa70", "start": "23:50",
                             "line": "- 23:50-00:31 [aef2fa70] 做什么：跨夜那条，原件也在里边"},
                            ensure_ascii=False) + "\n")
        fh.write(json.dumps({"at": "2026-11-07T09:00:00.000Z", "item": "block",
                             "key": "2026-11-07|session-aef2fa70-cd51|09:00",
                             "sessionId": "session-aef2fa70-cd51", "n": 1,
                             "missing": ["轴"], "why": None}, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"item": "axis", "key": "x"}, ensure_ascii=False) + "\n")
        fh.write("这不是 json\n")
    with open(dp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"kind": "land-skip", "sessionId": "aef2fa70",
                             "key": "2026-11-08|aef2fa70|",
                             "reasons": [{"item": "轴", "why": "起点是空的：sanitize 没算出来"}]},
                            ensure_ascii=False) + "\n")

    rs = rows(jp, dp)
    chk("坏行不炸、非 block 不进册", len(rs) == 5, len(rs))
    d7 = for_day(rs, "2026-11-07")
    chk("同一天按钟点排（06:37 在 20:05 前）",
        [r["start"] for r in d7 if r["kind"] == KIND_REFUSE] == ["06:37", "20:05"],
        [r["start"] for r in d7])
    chk("起点从键里取（start 字段缺时）", [r for r in d7 if r["start"] == "20:05"][0]["start"] == "20:05")
    chk("会话号折成 8 位短码", d7[0]["sid"] == "aef2fa70", d7[0]["sid"])
    chk("压缩闸那种 block 认成「闸」，不混进拒",
        [r["kind"] for r in d7].count(KIND_GATE) == 1, [r["kind"] for r in d7])
    d8 = for_day(rs, "2026-11-08")
    chk("欠账认成「欠」", len(d8) == 1 and d8[0]["kind"] == KIND_DEBT, [r["kind"] for r in d8])
    chk("欠账的起点是空的，不冒充 00:00", d8[0]["start"] == "")
    chk("欠账排在同一天的拒之后", rows(jp, dp)[-1]["kind"] == KIND_DEBT)
    chk("理由从 reasons[0].why 里捞出来", "sanitize" in d8[0]["why"], d8[0]["why"])

    k, hit = classify(rs, "2026-11-07", "20:05")
    chk("问一格：拒了", k == KIND_REFUSE and hit and hit[0]["code"] == 8, k)
    chk("问一格：按分钟比，秒写法不同也认得出", classify(rs, "2026-11-07", "20:05:00")[0] == KIND_REFUSE)
    chk("问一格：只有闸记过的钟点不算被拒（那一格没段就是空白）",
        classify(rs, "2026-11-07", "09:00", has_words=False)[0] == KIND_BLANK)
    chk("问一整天（不给起点）：有记录就报", classify(rs, "2026-11-08")[0] == KIND_DEBT)

    line = intended_line([r for r in d7 if r["start"] == "20:05"][0])
    chk("打算写的那行带钟点和短码", "20:05" in line and "aef2fa70" in line, line)
    chk("起点空的就照实说写不成", "写不成" in intended_line(d8[0]), intended_line(d8[0]))

    txt = render(rs)
    chk("念出来的每笔都以 - 打头", sum(1 for ln in txt if ln.startswith("- ")) == 5,
        sum(1 for ln in txt if ln.startswith("- ")))
    chk("跨天的那条原文标着「跨到第二天」，不当一天切",
        any("跨到第二天" in ln for ln in render(rs, "2026-11-05")))
    chk("没记录的那天写着空白", any("空白" in ln for ln in render(rs, "2026-11-09")))
    chk("闸上记过单列在末尾，配一句「别当轴缺的原因」",
        any("闸上记过" in ln for ln in txt) and any("别拿它当轴缺的原因" in ln for ln in txt))
    chk("码 8 有处置那句话", any("算不出从哪儿起" in ln for ln in txt))

    jp2 = os.path.join(tmp, "journal2.jsonl")
    note(jp2, "2026-11-08", "20:50", CODE_FOLDER_TAKEN, "段界被占", "从那一格的止往后接",
         session="aef2fa70")
    rs2 = rows(jp2)
    chk("补一条拒：落盘、能读回来", len(rs2) == 1 and rs2[0]["code"] == CODE_FOLDER_TAKEN, rs2)
    chk("补的那条键里带哪天哪段",
        bool(rs2) and rs2[0]["day"] == "2026-11-08" and rs2[0]["start"] == "20:50",
        rs2[0]["key"] if rs2 else None)
    chk("补的这条也念得出处置", any("段界由先切的人定" in ln for ln in render(rs2)))

    t = tally(rs, [("2026-11-07", "20:05"), ("2026-11-08", ""),
                   ("2026-11-07", "09:00"), ("2026-11-09", "12:00")])
    chk("分堆：拒 / 欠 / 欠没记 各归各位",
        len(t[KIND_REFUSE]) == 1 and len(t[KIND_DEBT]) == 1 and len(t[KIND_UNNOTED]) == 2,
        {k: len(v) for k, v in t.items()})
    chk("有话没轴、账上也没记——算欠账，不算空白",
        classify(rs, "2026-11-07", "09:00", has_words=True)[0] == KIND_DEBT)
    chk("那一格连段都没有，才算空白",
        classify(rs, "2026-11-07", "09:00", has_words=False)[0] == KIND_BLANK)

    # 排异批次账（木木 22:04：弯管是弯管，轴缝是轴缝，视图里要分得清）
    bpath = os.path.join(tmp, "排异批次.jsonl")
    with open(bpath, "w", encoding="utf-8", newline="\n") as fh:
        for r in (
            {"item": "bent", "anchor": "s-1", "time": "2026-11-02 23:57:36",
             "why_kind": "轴缝", "origin": True, "batch": "", "why": "轴缝，带原文"},
            {"item": "bent", "anchor": "s-2", "time": "2026-11-08 22:05:00",
             "why_kind": "弯管", "origin": True, "batch": "B-1108-01", "why": "弯了"},
            {"item": "bent", "anchor": "s-3", "time": "2026-11-08 22:31:00",
             "why_kind": "弯管", "origin": False, "batch": "", "why": "弯了"},
            {"item": "page", "anchor": "s-4", "time": "2026-11-08 23:00:00"},
        ):
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    bs = bent_rows(bpath)
    chk("批次账只收 bent 行，拆得出哪天几点",
        len(bs) == 3 and bs[0]["day"] == "2026-11-02" and bs[0]["start"] == "23:57", bs[:1])
    rep = bent_report(bs)
    chk("视图里弯管和轴缝分开点",
        any("弯管 2 条" in x for x in rep) and any("轴缝 1 条" in x for x in rep), rep)
    chk("指不出原文的那条被点名", any("1 条指不出原文" in x for x in rep), rep)
    chk("弯管缺批次号的被点名", any("没有批次号" in x for x in rep), rep)
    chk("批号念得出来", any("B-1108-01" in x for x in rep), rep)
    chk("排异库单独一节，不跟拒和欠混", any("排异库这一册" in x for x in render(rs, bent=bs)))
    chk("那天没记录时照实说没有", any("没有记录" in x for x in bent_report(bs, "2026-11-01")))

    empty = rows(os.path.join(tmp, "没有这个文件"), None)
    chk("两份账都不在时回空、不炸", empty == [], empty)

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print("%s 排异时间轴 小考题：%d 过 / %d 不过" % ("✅" if fail == 0 else "❌", ok, fail))
    return 0 if fail == 0 else 1


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("--试", "--self-test"):
        return _self_test()
    journal, debt, day, out, bent_path = "", "", "", "", ""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--账", "--journal") and i + 1 < len(args):
            journal = args[i + 1]; i += 2
        elif a in ("--欠", "--debt") and i + 1 < len(args):
            debt = args[i + 1]; i += 2
        elif a in ("--看", "--day") and i + 1 < len(args):
            day = args[i + 1]; i += 2
        elif a in ("--写", "--out") and i + 1 < len(args):
            out = args[i + 1]; i += 2
        elif a in ("--排异", "--bent") and i + 1 < len(args):
            bent_path = args[i + 1]; i += 2
        else:
            i += 1
    if not journal:
        print("要给账本在哪儿：--账 <state\\journal.jsonl>（这一册不猜路径，搬走也不怕）")
        return 2
    rs = rows(journal, debt or None)
    bent = bent_rows(bent_path) if bent_path else None
    if out:
        print("写到 %s（拒欠 %d 笔；排异库 %s）"
              % (_write(out, rs, bent), len(rs),
                 ("%d 条" % len(bent)) if bent is not None else "没读"))
        return 0
    for ln in render(rs, day or None, bent):
        print(ln)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
