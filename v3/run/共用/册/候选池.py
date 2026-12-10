# -*- coding: utf-8 -*-
# DECISION: 候选池单独一层，重排的命令行也来这儿取候选 | when: 2026-11-04 | cause: 结构理出来的
"""候选池：字面（SQLite/FTS5）和语义（bge-small）各拿一批，按 anchor 去重交错合并。

这一层只回答「哪些段落值得看」，不回答「哪一段答得上这个问题」——后者是 rerank 的事，
最后的取舍、出口闸、空结果解释在 hybrid。

为什么要独立一层（2026-11-04 改的）：它的实现原来住在 hybrid.py 里，而 rerank 的命令行
又要 import hybrid 去拿候选，两边就互相依赖了——改任何一边的签名，另一边都跟着震。
搬出来以后依赖是单向的：hybrid -> 候选池、rerank -> 候选池，池子自己不认任何人。
"""
import os
from pathlib import Path

from . import 回话, 存储, 语义, 影子, 切词

# DECISION: 两路读验同一批，不一致整对重读一次 | when: 2026-12-01 | cause: 重建索引._换名 先换库、后换向量，中间一瞬查询会读到「新库＋旧向量」；只重读一次，第二次还对不上就照实说一句

# 影子块的门槛：真人问法跟事实段的语义相似度到这个数，才把 parent 拉进候选。
SHADOW_SIM = 0.62

# DECISION: 送重排的候选 20 -> 60 | when: 2026-11-03 | cause: 现场逼的
# 实测：问「球跑一阵就不动了、消息不再投递到会话」，正确答案（讲桥写死投 20 条的）
# 在语义里排第 **30**——被 CAND=20 挡在门外，可重排给它 **0.8567**。
# 精排判得准、粗排把它丢了，这是双塔粗排的固有短板；只能让重排多看一眼。
# 代价：每次多比 ~40 对，实测每问多 1-2 秒。杂问会不会因此更容易撞，跑完看。
# 后注：60 试下来太宽，最终定在 35——这条 DECISION 标题停在「20 -> 60」，落地值以本行为准。
CAND = 35          # 合并后送重排的候选数


def _查CAND():
    """第一次真正用到时才查 CAND；import 那一刻不干活（册的规矩，2026-11-13）。

    原来这行在模块顶，import 就会炸。搬到函数里炸点不变：类型和消息一字不改，
    只是从「import 时」挪到「第一次真要用候选时」。
    """
    if CAND < 1:
        raise ValueError("CAND = %r：送重排的候选不能是 0 或负数，那等于让检索一直闭嘴" % CAND)


def _文件印(路):
    """一件文件「这一批」的印记：(规整后的路径, 字节数, mtime_ns)；不在/读不到给 None。

    路径也进印记：万一两次拍之间环境变量把库指到了另一份，光比大小和 mtime
    可能碰巧一样，件却已经不是同一件了。
    """
    try:
        st = Path(路).stat()
    except OSError:
        return None
    return (os.path.normcase(os.path.abspath(str(路))), st.st_size, st.st_mtime_ns)


def 同批凭据():
    """字面库＋向量池是不是同一批：(库印, 向量印)。

    两份文件任何一份不在就回 None——那时候本来就没有可配的一对（比如向量池还没建），
    读端不重读，让两路各自返回的 err 照常说话。单次只是两下 stat，开销可以忽略。
    """
    库印 = _文件印(存储.库路())
    向量印 = _文件印(语义.索引路径())
    if 库印 is None or 向量印 is None:
        return None
    return (库印, 向量印)


def 同批跑(读, 告警=None):
    """按「同一批」跑一趟读：读前、读后各拍一次两件文件的凭据，不一致就整趟重读一次。

    _换名 是两个 os.replace：先换库、后换向量，中间有一瞬是「新库＋旧向量」。
    一次读正好跨过那一瞬，读到的两路就会各拿一批。读前、读后凭据一致才算同一批；
    不一致就重读一次；第二次还不一致就照实记一句、交回第二次读到的——只重读一次，
    不无限重试，也不抛。读一次要毫秒级，两次 os.replace 之间只隔几微秒，所以跨过
    换名的读一定能在前后凭据里看出来。读 是一个无参可调用，自己决定读哪几路
    （候选池那条走 读两路；找相关的回退路字面够强时根本不读向量）。
    """
    果 = None
    for _ in (0, 1):
        基线 = len(告警) if isinstance(告警, list) else 0
        前 = 同批凭据()
        果 = 读()
        if 同批凭据() == 前:
            return 果
        if isinstance(告警, list):
            del 告警[基线:]      # 这一遍整对作废，它带回来的诊断也一并作废，免得同一句说两遍
    回话.记(告警, "这一批没对齐：字面库和向量池在一次读里换过名，重读一次仍对不上，"
                   "结果可能混着新旧两批")
    return 果


def 读两路(q, k, 告警=None):
    """读字面候选和语义候选，经 同批跑 保证两路来自同一批（候选池的正路）。"""
    def 读():
        return (存储.search(q, nseg=k, ndoc=3, 告警=告警),
                语义.search(q, k=k, floor=0.0))
    return 同批跑(读, 告警)


def candidates(q, k=CAND, 告警=None):
    """宽召回：字面（SQLite/FTS5）和语义（bge-small）各拿一批，按 anchor 去重交错合并。

    交错而不是「字面全要、语义补位」：字面 top20 很可能全被同一个词的变体占满，
    语义那条正题就挤不进候选了。交错合并保证两路各自的头部都进得来。
    返回 (合并候选, events, 字面候选, 语义最高分)。
    跳过的话随候选表带回去（候选表是 回话.表，多一份 .warn）——册不自己喊。
    告警 给了就同时记进那份表；也一路传给 存储.search（切词层的诊断从这儿上来）。
    """
    _查CAND()
    告警 = 告警 if 告警 is not None else []
    segs, events = [], []
    r, v = 读两路(q, k, 告警)
    if not r.get("err"):
        segs = list(r.get("segs") or [])
        events = r.get("events") or []
    if v.get("err"):
        回话.记(告警, "语义召回跳过：%s" % v["err"])
    vsegs = [] if v.get("err") else (v.get("segs") or [])
    # 影子块（真人问法）：命中只把 parent 那段拉进候选，影子块自己不作为答案。
    # 三条硬约束见 册\影子.py 头注释（不进字面索引、不当答案、不到线不进）。
    # DSH_NO_SHADOW=1 关掉这一路（2026-11-13 加）：影子要不要留，得拿同一套题库
    # 跑两遍才知道——一遍带、一遍不带，差多少算多少。没有这个开关，就只能改代码做对照，
    # 那对照本身就把被测对象改了。
    try:
        if os.environ.get("DSH_NO_SHADOW"):
            have = None          # 关掉这一路：h-a-v-e 为空就整段跳过，不碰库也不吵
        else:
            have = {s.get("anchor") for s in vsegs}
        sp_hits = 影子.search(q, k=3, floor=SHADOW_SIM) if have is not None else []
        告警.extend(getattr(sp_hits, "warn", None) or [])
        for sp in sp_hits:
            if sp["parent"] not in have:
                vsegs.append({"anchor": sp["parent"], "score": sp["sim"], "via": "shadow"})
                have.add(sp["parent"])
    except Exception as e:
        回话.记(告警, "影子块跳过（%s: %s）" % (type(e).__name__, e))
    vtop = max([float(s.get("score") or 0) for s in vsegs], default=0.0)
    out, seen, 待补 = [], set(), set()
    for i in range(max(len(segs), len(vsegs))):
        for src in (segs, vsegs):
            if i >= len(src):
                continue
            s = src[i]
            a = s.get("anchor")
            if not a or a in seen:
                continue
            seen.add(a)
            row = dict(s)
            out.append(row)
            if src is vsegs and len(row.get("text") or "") <= 160:
                待补.add(a)
    out = out[:k]
    # 语义那路只带 160 字截断，重排要看全段：缺的从正文补回来。
    补正文 = [s for s in out if s["anchor"] in 待补]
    if 补正文:
        # 2026-12-01 全审第34步：原来这里调 切词.parse_segments() 重读语料文件——那是另一份
        # 快照，跟候选这两件（库/向量）不是同一批；换名、重切的那一瞬补进来的正文能和候选
        # 对不上。现在按锚向索引库取正文（存储.by_ref 读的就是刚才搜的那份库），且把这段补读
        # 也押进 同批跑 的凭据里：库/向量在这期间换过名，就整对重读一次，不拿混批的正文。
        锚们 = [s.get("anchor") for s in 补正文]
        def 读正文():
            return {a: (存储.by_ref(a) or (None, None, None, ""))[3] for a in 锚们}
        正文 = 同批跑(读正文, 告警) or {}
        for s in 补正文:
            body = 正文.get(s.get("anchor"))
            if body:
                s["text"] = body
    return 回话.表(out, warn=告警), events, segs, vtop
