# coding: utf-8
# DECISION: 匹配度用 idf 占比，不用求和也不用余弦 | when: 2026-11-02 | cause: 现场逼的
"""检索：一个问题 → 先落「事」→ 再落「段」，带锚点，可回钻原文。

2026-11-14 从工地根 ``v3\\recall.py`` 整份搬进这一间：那份只留一扇薄门
（收参数、调 ``main``、把退出码带出去）。打分、阈值、排序键**一字没改**——
idf 占比、HIT_FLOOR、`scored.sort(key=lambda x: -x[0])` 都是木木定的口径（「保留不启用」）。

数据来自 .dsh-switchman\\origin：
  topics.md          三层里的「事」（157 条，每条一个锚点范围）
  corpus\\<sid>.md    三层里的「段」（894 段，段头 ## [锚点] 类型 时间）

打法：匹配在「段」上算（细节都在段里，事标题是概括过的，只拿标题搜会漏），
呈现按「事」归拢（先给粗的候选，再给细的原文位置）——就是木木说的先粗后细、可回退。

打分：词级 BM25 口径的 idf 占比（切词正门是 切词.terms()）。问句先过
切词.query_plan 那套闸，再用 切词.bm25 算占比。idf 在段一级算。

用法（跟搬家之前一字不差）：
  python recall.py "上次那个钩子收不到是怎么回事"
  python recall.py "改钩子" --段 4 --宽 300
  python recall.py --钻 d1744eaa-036-d1744eaa-050 --宽 600   # 回钻整段原文
  python recall.py "桥" --类型 木木                            # 只看木木说的话

对外只有一个名字：``main(argv=None) -> int``（回退出码）。argparse 仍是
``parse_known_args``：认不得的开关并回 query，跟原来一样。
原来那两处 ``sys.exit(字)``（回钻范围不对、没给问题）改成「stderr 打同一句 + 回 1」，
话一个字没换。
"""
import argparse
import json
import re
import sys
from collections import Counter

# 切段 / 切词 / BM25 / 截句 / 别名行 / 那几条常数，都搬到 切词.py 了（2026-11-04）。
# 转发壳已经拆掉（同日）：db、db-build、inject、quiz、vec、rerank 全部直接 import corpus，
# 这一行剩下的名字只是本文件 main() 自己要用——不再对外借扳手，谁要工具直接找 corpus。
from 共用.册.切词 import (terms, parse_segments, parse_topics, aid, bm25, snippet, rule_first,
                     idf_of, query_plan, RANGE_RE, HIT_FLOOR, 按档加权)


def _并暂存箱(segs):
    """把暂存箱独立索引里段表没有的段并进来；读不动就回一条降级说明。

    2026-12-03 全审第24步第2条：兼容入口原来只读 Markdown 段表，箱里当天新切的段
    在这条路上查不到。箱是独立 SQLite，不能只靠段表；但它只是补候选，段表里已有的
    锚点仍以段表正文为准，不许让半成品盖掉原文（同锚优先的规矩跟全量检索一致）。
    回 {"读","有","段","并","错"}：读 表示这次真读到了箱；读不动时 错 写原因，
    调用方把它塞进 JSON 的 "箱" 里——降级也要说清楚，不许冒充读过。
    """
    况 = {"读": False, "有": False, "段": 0, "并": 0, "错": ""}
    try:
        from 共用.册 import 暂存箱
        箱 = 暂存箱.读箱()
    except Exception as e:  # noqa: BLE001 —— 箱坏了是旁路故障，段表照样答
        况["错"] = "%s: %s" % (type(e).__name__, e)
        return 况
    况["读"] = True
    况["有"] = bool(箱.get("有"))
    for s in 箱.get("segs") or []:
        if not isinstance(s, dict):
            continue
        况["段"] += 1
        a = str(s.get("anchor") or "")
        if not a or a in segs:
            continue
        segs[a] = dict(s)
        况["并"] += 1
    return 况


def main(argv=None):
    """跑一次检索，回退出码（0 正常、1 参数不对）。打印照旧，全在 stdout/stderr。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("query", nargs="*")
    ap.add_argument("--事", dest="nd", type=int, default=5)
    ap.add_argument("--段", dest="ns", type=int, default=8)
    ap.add_argument("--宽", dest="width", type=int, default=320)
    ap.add_argument("--钻", dest="drill", default="")
    ap.add_argument("--类型", dest="kind", default="")
    ap.add_argument("--最低", dest="floor", type=float, default=HIT_FLOOR)
    ap.add_argument("--json", dest="json", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if unknown:
        args.query += unknown

    segs = parse_segments()
    docs = parse_topics()
    箱况 = _并暂存箱(segs)
    if 箱况["错"]:
        print("（暂存箱没读成：%s；这次只按段表答）" % 箱况["错"], file=sys.stderr)
    elif 箱况["并"]:
        print("（暂存箱并进 %d 段段表里没有的）" % 箱况["并"], file=sys.stderr)

    if args.drill:
        r = RANGE_RE.search(args.drill)
        if not r:
            print("回钻要一个范围，像 d1744eaa-036-d1744eaa-050", file=sys.stderr)
            return 1
        sid, a, b = r.group(1), int(r.group(2)), int(r.group(4))
        # 2026-12-01 全审第 24 步第 4 条：范围右端也写着一个会话号，原来直接丢掉、整段按
        # 左边那个会话取——两头是不同会话时，印出来的「第 n 事」根本不是右端那一场。
        if r.group(3) and r.group(3) != sid:
            print("回钻范围两头是两个会话（%s → %s）：一次只钻一段，分开钻"
                  % (sid, r.group(3)), file=sys.stderr)
            return 1
        hit = [d for d in docs if d["sid"] == sid and d["a"] == a and d["b"] == b]
        print("# %s %s %s" % (sid, "第%s事" % hit[0]["seq"] if hit else "", hit[0]["title"] if hit else "(未登记)"))
        for n in range(a, b + 1):
            s = segs.get(aid(sid, n))
            if not s or (args.kind and s["kind"] != args.kind):
                continue
            print("\n[%s] %s %s" % (aid(sid, n), s["kind"], s["time"]))
            _全 = re.sub(r"\n{3,}", "\n\n", s["text"])
            _裁 = _全[:args.width]
            print(_裁)
            if len(_全) > len(_裁):
                # 截断必须留痕（2026-11-27 攻击卷②）：原来裁完就印，读的人以为看全了。
                # 放在 stdout：重定向进文件时这行也得在，不然「没印全」就成了静默的事。
                print("（这一段还有 %d 字没印；加 --宽 %d 一次看全）"
                      % (len(_全) - len(_裁), len(_全)))
        return 0

    query = " ".join(args.query).strip()
    if not query:
        print('给个问题。像：python recall.py "钩子收不到那块怎么查的"', file=sys.stderr)
        return 1

    # 段一级：tf + 长度
    total = 0
    for a, s in segs.items():
        toks = terms(s["text"])
        s["tf"] = Counter(toks)
        s["dl"] = len(toks)
        total += s["dl"]
    avgdl = total / max(1, len(segs))

    df = Counter()
    for s in segs.values():
        for t in s["tf"]:
            df[t] += 1
    n = max(1, len(segs))
    idf = {t: idf_of(c, n) for t, c in df.items()}

    # 切词、砍废词、同义展开、认识率闸、具体词闸——整套判据在 切词.query_plan，
    # db.py 走的也是它（两边的分数得是同一台秤）。
    plan = query_plan(query, df, n)
    if plan["err"]:
        # 2026-12-01 全审第 24 步第 5 条：--json 的调用方拿到一句中文话会当场解析崩掉；
        # 这里原来还是退 0，机器那头看不出「这次根本没查成」。两条早退都照请求的格式出声。
        if args.json:
            print(json.dumps({"err": plan["err"], "q": query, "segs": [], "floor": args.floor,
                              "箱": 箱况}, ensure_ascii=False))
        else:
            print(plan["err"])
        return 1
    qv = plan["qv"]
    # 2026-12-01：跟生产全量（存储.search）同一台秤——事件词 > 时间词 > 语气词。
    # 只乘在问句词上，召回、门槛、截句、规矩保底一概不动。
    qv = 按档加权(qv)
    qlong = plan["qlong"]
    rare = plan["rare"]
    unseen_idf = plan["unseen"]

    scored = []
    for a, s in segs.items():
        if args.kind and s["kind"] != args.kind:
            continue
        if not any(t in s["tf"] for t in rare):
            continue
        sc = bm25(qv, s["tf"], s["dl"], idf, avgdl, unseen_idf)
        if sc > 0:
            scored.append((sc, a, s))
    scored.sort(key=lambda x: -x[0])

    # 被推翻的旧段在这里滤掉（登记表见 memory\supersede.py）：只滤「命中候选」这一层，
    # --钻 回钻历史原文不滤——那是在翻旧账，旧的得看得见。登记表坏了就当没推翻。
    #
    # 2026-11-27 复审挑出两处，都是「看着滤了、其实空转」：
    #   一、只传 {"anchor": a} 不传正文，filter_segs 对带 old_head 指纹的条目一律核不上、
    #       按「疑似位移误伤」放行（推翻.py:243-248）——带指纹的登记从来就没生效过；
    #   二、rule_first 是从完整 segs 挑的，滤完 scored 它还能把被推翻的规矩段捞回来。
    # 现在：候选 + 全部「规矩」段一起、带着正文问一次表，得到的 _死 两处共用。只问一次
    # 也是必须的——filter_segs 的红警状态是进程级的，它只报第一回「全滤」，问两回就把
    # 第二回真正的警吞掉了。
    _死 = set()
    try:
        from 共用.册 import 推翻 as _supersede
        _看 = {a for _sc, a, _s in scored} | {a for a, s in segs.items()
                                              if s.get("kind") == "规矩"}
        _rep = {}
        _kept = _supersede.filter_segs(
            [{"anchor": a, "text": (segs.get(a) or {}).get("text") or ""} for a in _看], _rep)
        _死 = _看 - {x["anchor"] for x in _kept}
        if _死:
            scored = [x for x in scored if x[1] not in _死]
            print("（滤掉 %d 段被推翻的旧结论）" % len(_死), file=sys.stderr)
    except Exception as _e:
        print("（推翻登记表用不上：%s: %s）" % (type(_e).__name__, _e), file=sys.stderr)

    if not scored or scored[0][0] < args.floor:
        best = scored[0][0] if scored else 0.0
        # 2026-12-03 全审第24步第3条：有候选但全在门槛下，原来还退 0——机器那头会当成
        # 「查完了、就是这些」。现在只要一个都没过门槛就退非 0，JSON 里明说「全在门槛下」；
        # 零候选是另一回事（本来就没捞到），note 分开写。
        全在门槛下 = bool(scored)
        说明 = ("全在门槛下（最高 %.3f < 门槛 %.3f）" % (best, args.floor)
                if 全在门槛下 else "没有候选（一段都没捞到）")
        if args.json:
            print(json.dumps({"err": "", "q": query, "segs": [], "floor": args.floor,
                              "best": round(best, 3), "below_floor": 全在门槛下,
                              "note": 说明, "箱": 箱况}, ensure_ascii=False))
        else:
            print("%s。换个说法；或者去 origin\\topics.md 翻标题。" % 说明)
        return 1

    # 规矩保底（2026-11-04）：一条规矩比一段几千字的流水更该先被捞出来。
    # 判据和挑选都在 切词.rule_first 里，这里只负责把它挪到最前。
    # 实测：重启那句正解 0.335、排十几名、第 8 名 0.489，靠分数永远进不去。
    _picked = rule_first(segs, qv) if not args.kind or args.kind == "规矩" else []
    if _picked and _死:
        # 规矩段是从**完整 segs** 里挑的，上面那道过滤只删了 scored。这里用同一份 _死 删它，
        # 不再问第二遍表（问两遍会烧掉 filter_segs 的进程级红警状态，见上）。
        _picked = [a for a in _picked if a not in _死]
    if _picked:
        _by = {a: (sc, a, s) for sc, a, s in scored}
        _rows = []
        for a in _picked:
            row = _by.get(a)
            if row is None:
                s = segs.get(a)
                if not s:
                    continue
                row = (bm25(qv, s["tf"], s["dl"], idf, avgdl, unseen_idf), a, s)
            _rows.append(row)
        _aset = {r[1] for r in _rows}
        scored = _rows + [row for row in scored if row[1] not in _aset]
    else:
        _aset = set()

    # 段 → 事：每件事取它名下最强的两段，标题再单独加一点
    titles = [terms(d["title"]) for d in docs]
    tavg = sum(len(t) for t in titles) / max(1, len(titles))
    for d, tt in zip(docs, titles):
        inrange = [(sc, a, s) for sc, a, s in scored[:400]
                   if s["sid"] == d["sid"] and d["a"] <= int(a[-3:]) <= d["b"]]
        d["segs"] = inrange
        top = [x[0] for x in inrange[:2]]
        tsc = bm25(qv, Counter(tt), len(tt), idf, max(tavg, 1.0), unseen_idf)
        d["score"] = (top[0] if top else 0.0) + 0.3 * (top[1] if len(top) > 1 else 0.0) + 0.5 * tsc
        d["hits"] = len(inrange)

    docs.sort(key=lambda d: -d["score"])
    cand = [d for d in docs if d["score"] >= args.floor][:args.nd]

    if args.json:
        out = {"query": query,
               "docs": [{"sid": d["sid"], "seq": d["seq"], "title": d["title"],
                         "a": d["a"], "b": d["b"], "score": round(d["score"], 4),
                         "hits": d["hits"]} for d in cand],
               "segs": [{"anchor": a, "score": round(sc, 4), "kind": s["kind"],
                         "time": s["time"], "boost": a in _aset,
                         "staged": bool(s.get("staged"))} for sc, a, s in scored[:args.ns]],
               "箱": 箱况}
        print(json.dumps(out, ensure_ascii=False))
        return 0

    print("候选事（问题：%s）" % query)
    for i, d in enumerate(cand, 1):
        print("%d. %.3f %d段  %s 第%s事 %s  [%s-%03d-%s-%03d]"
              % (i, d["score"], d["hits"], d["sid"], d["seq"], d["title"],
                 d["sid"], d["a"], d["sid"], d["b"]))
    if not cand:
        print("（段有分，但没归到登记过的事上）")

    seen, shown = set(), 0
    print("\n命中段")
    for sc, a, s in scored:
        if shown >= args.ns:
            break
        if a in seen:
            continue
        seen.add(a)
        shown += 1
        owner = next((d for d in docs if d["sid"] == s["sid"] and d["a"] <= int(a[-3:]) <= d["b"]), None)
        tag = "第%s事 %s" % (owner["seq"], owner["title"]) if owner else "未归事"
        print("\n[%s] %.3f %s %s  %s%s" % (a, sc, s["kind"], s["time"], tag,
                                           "  ·保底" if a in _aset else ""))
        print(snippet(s["text"], qlong, args.width))
    return 0
