# coding: utf-8
"""存储：V3 的索引库（SQLite）只有这一册会开。

# DECISION: db.py 搬进册，对外只露两个名字：读段（search）/ 写段（book） | when: 2026-11-13 | cause: 木木定的口径——只注册库里别处真叫得到的，别的一个都不新起
# DECISION: 库路径一律问 路径，模块级算路径收进屋 | when: 2026-11-13 | cause: 册里只许 路径.py 知道东西在哪儿，import 那一刻也不许算路径
# DECISION: 收掉 print / sys.exit / main 自跑块 | when: 2026-11-13 | cause: 册的规矩是只 return，说话交给调用方

原来是工地根上的 db.py：走 SQLite 索引查记忆，库当索引、正文还在 markdown 里，
查到了回原文那几行。三样没变：
  · 快——不重读整册，库直接给排序结果；
  · 记账——events 表有 weight / last_hit_at / hits / pinned / status，
    查一次就能把「谁被用到、什么时候用的」记上（写段 才写，免得跑考卷污染数据）；
  · 口径一样——查询走 切词.terms() 同一把刀，废词表、同义词表、认识率与
    具体词门槛整套都调 切词.query_plan，比出来的分才是同一台秤。

对外两个名字是 读段 / 写段；其余函数（开 / connect / vocab / build_query / idf_of /
coverage / index_note / by_ref / neighbors / with_neighbors / drill / outline / ledger）
是这两条路和别人的零件，没进注册表。
"""
from . import 回话
from . import 路径
from . import 切词

import math
import sqlite3
from pathlib import Path
from collections import Counter
from datetime import datetime


class 库坏(RuntimeError):
    """索引库不能当正常库用（没建完 / 0 字节 / 读不出）。

    类型跟着 v3\\config.py 的 ConfigError 走（它也是 RuntimeError 子类）：册不 import
    config，所以这儿自己留一族；调用方 catch RuntimeError 两边都接得住。
    """


def 库路():
    """当前该读哪份库。原来这是模块级 DB = Path(config.DB)——import 那一刻就算路径，
    册里不许这么干，改成每次问 路径（沙箱/生产的取舍也归那一册）。"""
    return 路径.库当前()


def 开(路=None):
    """开库只有这一扇门。路 不给就问 库路()。

    2026-11-16：这道闸原来只装在 connect 上，而 定位 / 时间片 / 计数问 / 推翻 各自
    sqlite3.connect。sqlite3 对 0 字节文件会静默开一个新空库，读出来「什么都没记过」——
    把「没建完」装成「记忆里没有」，是最坏的一种错：看不见，还像答案。所以闸收到这里，
    册里凡是自己开库的一律改调这门，别再各带一份。

    建库那条路（建库\__init__）不许过这道闸：它本来就是从 0 字节开始写的。
    """
    p = Path(路) if 路 is not None else 库路()
    if not p.is_file():
        # 册里不许 sys.exit：库没建就把这件事抛回调用方，让它自己决定说还是不说。
        raise FileNotFoundError("索引库还没建：%s（先跑 python db-build.py）" % p)
    # 判据跟 V2 config.py 那一行同一句话。
    if p.stat().st_size == 0:
        raise 库坏("索引库是 0 字节的空文件：%s（这是 sqlite 建库失败留下的壳，删掉重跑 db-build.py）" % p)
    return sqlite3.connect(str(p))


def connect():
    """老的入口，留给已经写着 connect() 的地方（现在就是 开() 的别名）。"""
    return 开()


def vocab(df_max=None):
    db = connect()
    n = db.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
    df = {r[0]: r[1] for r in db.execute("SELECT term, doc FROM seg_vocab")}
    db.close()
    return n, df


def 段数():
    """库里到底有几段——按 segments 实数，不看 meta 里那句自述。

    来由（2026-11-17 复审）：coverage() 的 n_segments 是建库时写死的自述，跟表可能对不上
    （清段、半截恢复、拷库）。拿它当「库能不能用」的守卫，空库也会被当真库，
    进门闸就照样拒答。只数行、不建 df，比 vocab() 便宜得多。
    """
    db = connect()
    try:
        return int(db.execute("SELECT COUNT(*) FROM segments").fetchone()[0])
    finally:
        db.close()


def idf_of(df, n):
    """df → idf；公式只有 切词.idf_of 一份（hybrid 也要用，签名留着）。"""
    return 切词.idf_of(df, n)


def build_query(query, df, n, 告警=None):
    """把问题切成 token，砍废词、挂同义组、要求有具体词。

    判据本身在 切词.query_plan —— recall.py 那条现算路径和这里走索引的路径共用一份，
    别在这里再抄一遍（两边分数要能对着看）。告警 会一路传进切词层。
    """
    plan = 切词.query_plan(query, df, n, 告警=告警)
    if plan["err"]:
        return None, plan["err"]
    return plan["qv"], None


def match_expr(qv, df, n):
    """只有语料里真有的词才能进 MATCH；按 idf 从高到低取前二十四个，别把全是废词的或串撑爆。"""
    toks = [t for t in qv if df.get(t)]
    toks.sort(key=lambda t: -idf_of(df[t], n))
    toks = toks[:24]
    return " OR ".join('"%s"' % t.replace('"', '""') for t in toks)


def literal_ratio(text, qv, df, n):
    """这句问题里，有多大质量真的落在这一段上。

    FTS5 的 bm25 只数「对上了的词」，对不上的词不扣分——所以「PHP 里数组怎么追加」
    能靠一个「追加」凑出高分。回到 recall.py 那套口径：按整句词的 idf 质量算占比，
    落点太少就判没命中，宁可安静也不硬凑。
    """
    low = text.lower()
    total = sum(w * idf_of(df.get(t, 0), n) for t, w in qv.items())
    if not total:
        return 0.0
    hit = sum(w * idf_of(df[t], n) for t, w in qv.items() if df.get(t) and t in low)
    return hit / total


def coverage():
    """库自己的覆盖边界（2026-11-04 加）。

    来由：目前只入库了约三分之一会话。问更早的事时检索安静地返回空，
    使用者分不清「没记过」和「那批会话根本没进来」。读不到边界一律给 None，
    绝不让检索因为这件事失败。
    """
    out = {"built_at": None, "cover_min": None, "cover_max": None,
           "n_segments": None, "n_sources": None, "n_events": None}
    try:
        conn = connect()
        for k in list(out):
            row = conn.execute("SELECT v FROM meta WHERE k = ?", (k,)).fetchone()
            if row and row[0] not in (None, ""):
                out[k] = row[0]
    except Exception:
        pass
    return out


# DECISION: 库要自述切词口径，过期时说实话 | when: 2026-11-05 | cause: meta 写了没人读，新刀查旧库把「索引过期」答成「词记忆里没有」
def index_note():
    """库里的索引是按哪代切词建的？跟现在这代对不上就直说对不上。

    2026-11-05 加。来由（复审高严重度那条）：db-build.py 早就在 meta 里写了
    tokenizer / vocab_hash / vocab_n，可全代码没有一处读它们。于是用新刀查旧库时，
    新刀切出来的词在旧库的 df 里整批缺席，底噪闸把那句答成「这句里大半的词记忆里
    没有」——把自己的索引过期说成了用户问错方向。**写进去没人读，等于没写**；
    这条现在有人读了。

    账分三栏：vocab_hash 管词表内容，keep_single 管单字开不开，tokenizer_rev 管实现版本。三栏都对得上才叫一致；
    缺 keep_single 的老库按「不知道」处理，但「不知道」不等于「同代」——代际（tokenizer_rev）
    先对，对不上就直接报不一致；只有代际也对得上、当前又不收单字时，才按默认（不收）算它一致。
    2026-12-03 全审第 3 条：原来 keep_single 缺就提前判过，tokenizer_rev 记 2（现在是 3）也照样
    放行，默认不收单字的现行实现被绕过。

    match=None 表示读不出库的 meta（库坏了/还没建），调用方按「不知道」处理，不冒充过期。
    """
    out = {"tokenizer": "", "vocab_hash": "", "vocab_n": "", "keep_single": "",
           "tokenizer_rev": "", "now_rev": 0,
           "now_hash": "", "now_single": 0, "match": None, "why": ""}
    try:
        conn = connect()
        for k in ("tokenizer", "vocab_hash", "vocab_n", "keep_single", "tokenizer_rev"):
            row = conn.execute("SELECT v FROM meta WHERE k = ?", (k,)).fetchone()
            out[k] = row[0] if row else ""
        conn.close()
    except Exception as e:
        out["why"] = "库的 meta 读不到：%s" % e
        return out
    out["now_hash"] = 切词.vocab_version()
    out["now_single"] = 切词.keep_single()
    out["now_rev"] = 切词.TOKENIZER_REV
    if not out["vocab_hash"]:
        out["match"] = False
        out["why"] = "这个库没记切词版本（换刀前建的）"
        return out
    if out["vocab_hash"] != out["now_hash"]:
        out["match"] = False
        out["why"] = "库按词表 %s 建的，现在是 %s" % (out["vocab_hash"], out["now_hash"])
        return out
    # 代际先对：tokenizer_rev 对不上就不许判「同代」，哪怕 keep_single 缺省时
    # 当前开关也正好是不收单字——那只是「看起来一样」，实现代次并不是同一代。
    if out["tokenizer_rev"] == "":
        out["match"] = False
        out["why"] = "库没记切词实现版本（tokenizer_rev 之前建的），按「不知道」处理"
        return out
    if out["tokenizer_rev"] != str(out["now_rev"]):
        out["match"] = False
        out["why"] = "切词实现版本对不上：库是 %s，现在是 %d" % (out["tokenizer_rev"], out["now_rev"])
        return out
    if out["keep_single"] == "":
        if out["now_single"]:
            out["match"] = False
            out["why"] = "库没记单字开关（按不收单字建的），现在开着"
        else:
            out["match"] = True
            out["why"] = "词表一致；单字开关老库没记，按默认（不收）算"
        return out
    if out["keep_single"] != str(out["now_single"]):
        out["match"] = False
        out["why"] = "单字开关对不上：库是 %s，现在是 %d" % (out["keep_single"], out["now_single"])
        return out
    out["match"] = True
    return out


_STALE_ASK = ("这个索引跟你现在用的切词对不上（%s）。要问记忆，得先重建索引——"
              "现在给出的结果都是错位的，别当答案看。")


def _search_subagent(query, nseg=8, ndoc=5):
    """显式查子代理：只开独立小库，主池一层都不碰。它没有词表，按字面命中、时间倒序。"""
    # 原来这里自己拼 dirname(config.DB) + "subagent.db"；现在两个名字都问 路径。
    path = 路径.库子代理()
    if not path.is_file():
        return {"err": "子代理小库还没建：%s" % path}
    words = (query or "").split()
    conn = sqlite3.connect("file:%s?mode=ro" % str(path).replace("\\", "/"), uri=True)
    sql = "SELECT anchor, sid, n, time, text FROM seg"
    args = []
    if words:
        sql += " WHERE " + " AND ".join(["text LIKE ?"] * len(words))
        args = ["%" + w + "%" for w in words]
    sql += " ORDER BY time DESC LIMIT ?"
    args.append(max(int(nseg), 1))
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    segs = [{"anchor": a, "sid": s, "n": n, "kind": "子代理", "time": t, "text": x}
            for a, s, n, t, x in rows]
    return {"q": query, "segs": segs, "events": [],
            "note": "只查了子代理小库：证据，不是记忆，不进常规检索"}


def _箱新料(锚们, 主库有锚):
    """箱候选里只留主库没有的新料（同锚点正文一律取主库那版）。

    木木 2026-11-30 定：箱是拿主库原文加工出来的半成品，同一锚点两边都有时，
    箱里那条不参与正文比拼；只有「箱里有、主库没有」才算新料。
    """
    return [a for a in 锚们 if a not in 主库有锚]


def search(query, nseg=8, ndoc=5, kind="", 告警=None):
    warn = 告警 if 告警 is not None else []
    if kind == "子代理":
        return _search_subagent(query, nseg, ndoc)
    note = index_note()
    n, df = vocab()
    # 2026-11-29 暂存箱（木木 2026-11-27 21:23 定）：刀落只垒箱，不重建索引库；
    # 但箱里的段当天就得能被检索到。这里只把箱当补候选：df/n/avgdl 用「主库 + 箱」
    # 的合并口径，主库一个字节都不改。箱读不动只记一条，绝不许把主库这条检索带崩。
    try:
        from . import 暂存箱 as _箱册
        _箱 = _箱册.读箱()
    except Exception as _e:  # noqa: BLE001 —— 箱子坏了是旁路故障，不是主库故障
        _箱 = {"有": False, "n": 0, "dl": 0, "segs": [], "df": {}}
        回话.记(warn, "暂存箱没读到（%s: %s）" % (type(_e).__name__, _e))
    _n主 = n
    if _箱["n"]:
        for _t, _c in _箱["df"].items():
            df[_t] = df.get(_t, 0) + _c
        n += _箱["n"]
    _箱行 = {s["anchor"]: s for s in _箱["segs"]}
    plan = 切词.query_plan(query, df, n, 告警=warn)
    if plan["err"]:
        # 「索引过期」只在问句本身像真问题、却被旧口径卡住时才说（unseen / ident）。
        # 「这句没有检索词」「不够具体」是问句自己的事，跟库无关，照原话说——不然安静题
        # 会被伪装成索引问题（2026-11-05 实测：「今天天气怎么样」差点被这么改坏）。
        if note["match"] is False and plan.get("err_kind") in ("unseen", "ident"):
            return {"err": _STALE_ASK % note["why"], "index": note, "detail": plan["err"]}
        return {"err": plan["err"], "index": note}
    qv = plan["qv"]
    # 2026-11-30 词分三档（木木定）：事件词 > 时间词 > 语气词。只在这一层（全量检索）
    # 打分前乘一次档权；时间轴、抽屉、原文页三层不读它。召回与门槛一个都不动。
    qv = 切词.按档加权(qv)
    expr = match_expr(qv, df, n)
    db = connect()
    avgdl = float(db.execute("SELECT v FROM meta WHERE k = 'avgdl'").fetchone()[0])
    if _箱["n"]:
        # 主库只存了 avgdl，没存总词数；按它自述的 avgdl 还原出总词数再并箱。
        # 箱里通常只有几段，影响很小，但口径要对——不然箱段的长度惩罚算歪。
        avgdl = (avgdl * _n主 + _箱["dl"]) / max(1, n)
    # 库只干它擅长的：按 FTS5 的排序快速捞出候选（不重读 894 段正文）。
    # 打分仍走 recall.bm25 同一把秤，比出来的分才说明问题——不然两套分不可比。
    # 2026-11-08 05:33 再订正：子代理在第一层分类就挡在主语料外了，主库连表都没有。
    # 显式查子代理在 search() 开头就分岔去独立小库，走不到这里。
    hits = db.execute("SELECT anchor FROM seg_fts WHERE seg_fts MATCH ? "
                      "ORDER BY bm25(seg_fts) LIMIT 400", (expr,)).fetchall()
    need = {t: df.get(t) for t in qv if df.get(t)}
    # 2026-12-03 全审第24步第1条：idf 一律按合并后的 df/n 现算，主库 terms 里的旧 idf
    # 不再继承。箱进来以后 n/df 都变了，旧词还吃旧 idf 的话，同一句里的词就不在同一把秤上；
    # 只有箱里的新词用合并值算，正是这个偏心的来源。不能把词掉进 unseen——unseen 是
    # 「语料里根本没有」的高值，会把箱段虚抬成噪声（反过来也一样糟）。
    idf_map = {_t: math.log(1.0 + (n - _d + 0.5) / (_d + 0.5))
               for _t, _d in need.items()}
    unseen = math.log(1.0 + (n + 0.5) / 0.5)
    segs = []
    _已 = set()
    for (anchor,) in hits:
        _已.add(anchor)
        row = db.execute("SELECT sid, n, kind, time, fname, line, chars, dl, tokens, text, page_key "
                         "FROM segments WHERE anchor = ?", (anchor,)).fetchone()
        if not row or (kind and row[2] != kind):
            continue
        # 轴行不进普通检索（2026-11-07 21:10）：轴是事后写的按天摘要，不是当时说的话。
        # 实测「考卷」8 个候选里有 1 条轴行、「换壳」也是 1 条，重排之后还能排到第一——
        # 问一句就把「轴的守卫…」这条摘要递上去，而真正的原文在下面几段。
        # 想要轴只有一条路：axis.window() 自己查 kind='轴'，不经过这里，所以这刀不误伤 V3。
        if not kind and (row[2] or "") == "轴":
            continue
        tf = Counter(row[8].split())
        score = 切词.bm25(qv, tf, row[7], idf_map, avgdl, unseen)
        if score < 切词.HIT_FLOOR:  # 跟 recall.py 同一条线：同一个常数，不许两处各写一个数
            continue
        segs.append({"anchor": anchor, "score": score, "sid": row[0], "n": row[1],
                     "kind": row[2], "time": row[3], "fname": row[4],
                     "line": row[5], "chars": row[6], "text": row[9],
                     "page_key": row[10] or ""})
    # 2026-11-29 暂存箱：主库没有、箱里有的段，按同一个 expr 再捞一遍。
    # 箱段打 staged 标记——出口（找相关.py）看到它就自报「这段还没并进库」，
    # 绝不冒充库里的正经记忆。主库已有的锚点以主库那份为准（并库后箱里若还留着，不重复）。
    if _箱["n"]:
        # 同锚先问主库（木木 2026-11-30 定）：主库有这个锚点，箱里那条就不是新料，
        # 正文一律取主库那版。只按批查 anchor、不读正文——这里判的是「有没有」。
        _待查 = [a for a in _箱行 if a not in _已]
        _主库有 = set()
        for _i in range(0, len(_待查), 200):
            _批 = _待查[_i:_i + 200]
            _主库有 |= {r[0] for r in db.execute(
                "SELECT anchor FROM segments WHERE anchor IN (%s)"
                % ",".join("?" * len(_批)), tuple(_批))}
        for anchor in _箱新料(_箱册.查箱(expr), _主库有):
            if anchor in _已 or anchor not in _箱行:
                continue
            _行 = _箱行[anchor]
            if kind and (_行.get("kind") or "") != kind:
                continue
            if not kind and (_行.get("kind") or "") == "轴":
                continue
            tf = Counter((_行.get("tokens") or "").split())
            score = 切词.bm25(qv, tf, _行.get("dl") or 0, idf_map, avgdl, unseen)
            if score < 切词.HIT_FLOOR:
                continue
            segs.append({"anchor": anchor, "score": score, "sid": _行.get("sid"),
                         "n": _行.get("n"), "kind": _行.get("kind"), "time": _行.get("time"),
                         "fname": _行.get("fname"), "line": _行.get("line"),
                         "chars": _行.get("chars"), "text": _行.get("text") or "",
                         "page_key": _行.get("page_key") or "", "staged": True})
    segs.sort(key=lambda x: -x["score"])
    # 坐标露出来（2026-11-07）：轴段的「哪天｜哪个会话（页号）｜几点到几点」，
    # 从段头解析挂上去，不改表结构。将来跳原文页按《日期+页号+起止》翻。
    try:
        from . import 轴标 as axmod
        axmod.tag(segs)
    except Exception as e:
        # 册里不许 print：原来往 stderr 打一句「轴坐标解析跳过」，改成带回给调用方（有才带，没变形状）。
        回话.记(warn, "轴坐标解析跳过（%s: %s）" % (type(e).__name__, e))
    events = []
    for sid, seq, title, a, b in db.execute(
            "SELECT sid, seq, title, a, b FROM events WHERE status = 'active'"):
        mine = [x for x in segs if x["sid"] == sid and a <= x["n"] <= b]
        if not mine:
            continue
        top = [x["score"] for x in mine[:2]]
        tscore = sum(1 for t in qv if t in 切词.terms(title, 告警=warn) and df.get(t)) * 0.15
        events.append({"sid": sid, "seq": seq, "title": title, "a": a, "b": b,
                       "score": top[0] + 0.3 * (top[1] if len(top) > 1 else 0.0) + tscore,
                       "hits": len(mine), "segs": mine})
    events.sort(key=lambda e: -e["score"])
    db.close()
    if not segs:
        if note["match"] is False:
            out = {"err": _STALE_ASK % note["why"], "index": note}
        else:
            out = {"err": "库里没落上合适的段。换个说法；或者去 origin\\topics.md 翻标题。",
                   "index": note}
        if warn:
            out["warn"] = warn
        return out
    out = {"segs": segs[:nseg], "events": events[:ndoc], "index": note}
    if warn:
        out["warn"] = warn
    return out


def book(events, segs):
    """记账：谁被查到就用一条 UPDATE 记住，不重写文件。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db = connect()
    for e in events:
        db.execute("UPDATE events SET hits = hits + 1, last_hit_at = ? WHERE sid = ? AND seq = ?",
                   (now, e["sid"], e["seq"]))
    db.commit()
    db.close()


def drill(spec):
    """按范围取一段原文。原来只给 db.py 的命令行用；册里不许 print / sys.exit，
    话拼成字符串交回去，范围不对也只回一句，不掐进程。"""
    m = 切词.RANGE_RE.search(spec)
    if not m:
        # 原来是 sys.exit(...)；册里不许掐进程，改成把这句话当结果回给调用方。
        return "回钻要一个范围，像 d1744eaa-036-d1744eaa-050"
    sid, a, b = m.group(1), int(m.group(2)), int(m.group(4))
    db = connect()
    try:
        ev = db.execute("SELECT seq, title FROM events WHERE sid = ? AND a = ? AND b = ?",
                        (sid, a, b)).fetchone()
        out = ["# %s %s %s" % (sid, "第%s事" % ev[0] if ev else "", ev[1] if ev else "(未登记)")]
        for anchor, fname, line, text in db.execute(
                "SELECT anchor, fname, line, text FROM segments WHERE sid = ? AND n BETWEEN ? AND ? "
                "ORDER BY n", (sid, a, b)):
            out.append("\n[%s] %s 第 %d 行" % (anchor, fname, line))
            out.append(text)
        return "\n".join(out)
    finally:
        db.close()


def outline(sid=""):
    """「我今天干了什么」那个视角：先按会话列出干过的每一件事，再点进去看细节。

    人回忆就是这么走的——先想起今天做了哪几件事，再定是哪一件，最后才是当时的细节。
    所以这张清单排在检索前面：不知道要问什么的时候，先翻它。

    原来只给 db.py 的命令行用。册里不许 print：整张清单拼成字符串交回去。
    """
    db = connect()
    try:
        where = "WHERE status = 'active'" + (" AND sid = ?" if sid else "")
        args = (sid,) if sid else ()
        rows = db.execute("SELECT sid, seq, title, a, b, hits FROM events %s "
                          "ORDER BY sid, seq" % where, args).fetchall()
        if not rows:
            return "没有登记过的事。"
        out, cur = [], ""
        for s, seq, title, a, b, hits in rows:
            if s != cur:
                rng = db.execute("SELECT MIN(time), MAX(time), COUNT(*) FROM segments WHERE sid = ?",
                                 (s,)).fetchone()
                out.append("\n会话 %s（%s–%s，%d 段）" % (s, rng[0] or "-", rng[1] or "-", rng[2]))
                cur = s
            out.append("%s%2d. %s  [%s-%03d-%s-%03d]" % ("★" if hits else " ", seq, title, s, a, s, b))
        out.append("\n★ 是被查到过的。点进某件事看原文：drill(\"<会话>-001-<会话>-0NN\")")
        return "\n".join(out)
    finally:
        db.close()


def ledger():
    """谁被查得最多。原来只给 db.py 的命令行用；册里不许 print，改成回字符串。"""
    db = connect()
    try:
        rows = db.execute("SELECT sid, seq, title, hits, last_hit_at, weight FROM events "
                          "WHERE hits > 0 ORDER BY hits DESC, last_hit_at DESC LIMIT 25").fetchall()
        if not rows:
            return "账本还是空的：还没有查过并记过账。"
        out = ["用得最多的条目（hits / 最后用到 / 权重）"]
        for sid, seq, title, hits, last, w in rows:
            out.append("%3d 次  %-19s  %.1f  %s 第%s事 %s"
                       % (hits, last or "-", w, sid, seq, title))
        return "\n".join(out)
    finally:
        db.close()


# DECISION: 引用可以写 anchor 也可以写 uid，两个都认 | when: 2026-11-02 | cause: 现场逼的
# DECISION: 引用按 uid 与 anchor 双认 | when: 2026-11-02 | cause: 现场逼的
# DECISION: 老 uid 也认（@uid_v1 那一列） | when: 2026-12-01 | cause: 木木改段身份为「页键+段起点」，库里已有的 uid 全是旧式子算的，不认第三列旧引用就断
def _列们(db, 表):
    """这张表有哪些列（老库缺列时靠它降级，不拿一句 SQL 把整条读路炸掉）。"""
    try:
        return {r[1] for r in db.execute("PRAGMA table_info(%s)" % 表)}
    except sqlite3.Error:
        return set()


def by_ref(ref):
    """按引用取一段：anchor 号、新 uid、旧 uid（uid_v1）三个都认。

    为什么要三个都认（2026-11-02 起，2026-12-01 加第三列）：anchor 是「全册第几段」，
    位置依赖本身就是脆的——标题改名、重切、跨文件合并，位置都会跟着变，旧引用就静默指错。
    uid 不随这些变；2026-12-01 起 uid 改成「页键 + 段起点」，**旧 uid 全部搬进 uid_v1**，
    所以老引用要查第三列才不断。库里没有 uid_v1（还没重建的老库）就退回两个都认。
    """
    db = connect()
    try:
        列 = _列们(db, "segments")
        if "uid_v1" in 列:
            return db.execute("SELECT anchor, sid, uid, text FROM segments "
                              "WHERE anchor = ? OR uid = ? OR uid_v1 = ? LIMIT 1",
                              (ref, ref, ref)).fetchone()
        return db.execute("SELECT anchor, sid, uid, text FROM segments "
                          "WHERE anchor = ? OR uid = ? LIMIT 1", (ref, ref)).fetchone()
    finally:
        db.close()


def 段身份_of(anchor):
    """按锚点取这一段的名字：{"uid", "uid_v1", "page_key"}；没有这一段回 None。

    暂存箱入箱前问这一处（2026-12-01 木木定）：箱里的 uid 必须跟主库同一把尺，
    主库算过 page_key，箱里直接抄，不再拿页头另算一遍。老库没有 uid_v1 也照读，
    缺的格给空串。
    """
    db = connect()
    try:
        列 = _列们(db, "segments")
        选 = ["uid", "page_key", "uid_v1" if "uid_v1" in 列 else "''"]
        r = db.execute("SELECT %s FROM segments WHERE anchor = ?" % ", ".join(选),
                       (anchor,)).fetchone()
    finally:
        db.close()
    if not r:
        return None
    return {"uid": r[0] or "", "page_key": r[1] or "", "uid_v1": r[2] or ""}


# DECISION: 一问一答在「取」这一步带上，不在「存」的时候并段 | when: 2026-11-05 | cause: 现场逼的
# 并段（存的时候把问句和答句焊成一段）已经量坏并撤掉：段数 1655→1522、换说法命中 8→7、
# 答偏 5→7，最狠的是拿原话问时 42 条命中里 36 条是自匹配（问句就躺在被命中的那一段里）。
# 还有一个调参修不了的代价：并完只剩「木木」一个说话人、只剩问句那一刻的时间
# （实物见 记忆\现场.md 11-05 01:2x 那条）。所以改成：存的时候各存各的，取的时候带上邻段。
def neighbors(anchor, span=2):
    """同一壳里紧挨着 anchor 的前后段（默认各两段），标上 neighbor。"""
    con = connect()
    try:
        row = con.execute("SELECT sid, n FROM segments WHERE anchor=?", (anchor,)).fetchone()
        if not row:
            return []
        sid, n = row[0], int(row[1])
        out = []
        for d in range(-span, span + 1):
            if d == 0:
                continue
            for a, t, k, tm in con.execute(
                    "SELECT anchor, text, kind, time FROM segments WHERE sid=? AND n=?",
                    (sid, n + d)):
                out.append({"anchor": a, "text": t or "", "kind": k or "", "time": tm or "",
                            "sid": sid, "neighbor": True})
        return out
    finally:
        con.close()


def with_neighbors(segs, span=2, top=3):
    """给排前面的几条各带上左右邻段，标 neighbor，别让它们冒充命中。

    2026-11-30（任务清单第 15 条）：span 从 1 改成 2——命中的常常是个小事件（一句「好」
    或者一次点名），上下各一段还是看不出它为什么被捞出来；原话要的是「上两轮下两轮、
    中间一轮」摊开。这里数的是**段**不是轮（一段里可能有好几轮），所以是近似，不是等号。
    只给前 top 条带：一次取回几十段的话，预算全被邻居吃掉，真正命中的那条反而挤不进去。
    """
    if not segs:
        return segs

    def 信息量(s):
        return sum(1 for v in s.values() if v not in (None, "", False, 0, 0.0, [], {}))

    def 更全(新, 旧):
        # 真命中永远压过邻段；两条同为真命中时，留带的东西更多的那条。
        if bool(新.get("neighbor")) != bool(旧.get("neighbor")):
            return not 新.get("neighbor")
        return 信息量(新) > 信息量(旧)

    # 2026-12-03 全审第 1 条：原来只用一个 seen 集合去重，邻段先占住锚点以后，
    # 后排的真命中就整条被跳过（0.75 分、staged、page_key 全丢）。现在锚点映射到
    # 输出位置：邻段只补空位，真命中到了就原地换掉邻段版本；同一个锚留信息更全的。
    out, 位置 = [], {}
    for i, s in enumerate(segs):
        a = str(s.get("anchor") or "")
        if a:
            j = 位置.get(a)
            if j is None:
                位置[a] = len(out)
                out.append(s)
            elif 更全(s, out[j]):
                out[j] = s
        if i < top and a:
            for nb in neighbors(a, span):
                b = str(nb.get("anchor") or "")
                if not b or b in 位置:
                    continue
                nb["score"] = round(float(s.get("score") or 0) * 0.9, 4)
                位置[b] = len(out)
                out.append(nb)
    return out
