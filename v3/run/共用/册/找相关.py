# -*- coding: utf-8 -*-
# DECISION: 索引过期那句话改按「码」说话：自动重建起没起、为什么没起，都要说得出口 | when: 2026-11-16 | cause: 原来只有 not-authorized 一句，人不在就永远不建；现在四种不动各有各的缘由，不许再糊成一句
# DECISION: 关断两个名字都认、空值也算关；last-failed 的话里写明清账命令 | when: 2026-11-16 | cause: 复审挑出 DSH_NO_AUTO_REBUILD= 空值等于没设、两处口径不一；而且人工重建成功后账已经会自动转成「成」，只剩真要清账这一条路要说清楚
# DECISION: 出生的（2026-11-01/02，木木定的）装其他插件时发现同功能插件的附属过多——一个功能要的依赖每个插件各带一套，于是要求把检索收进一条共用脊柱；定义是「人类能正常行动的脊椎」，同一依赖只许在脊柱上出现一次。当时否掉的路：直接装现成检索插件，各带各的 venv/模型，附属重复 | when: 2026-11-01 | cause: 同功能插件的依赖重复
r"""混着来：字面和语义一起宽召回，交给本机 cross-encoder 重排。

2026-11-02 之前是二选一：字面够硬（≥0.55）只走字面，否则语义先上、字面接后。
那套的毛病在「单门槛」——字面分和语义分不是同一把尺，正题 0.550 和安静题
0.568 能挤在同一个区间，怎么调都有一边要漏。

现在默认（RERANK_ON=True）：两路各取候选、按 anchor 去重交错合并取前 20，
用 bge-reranker-v2-m3（int8 ONNX，CPU）逐条打相关分，按重排分排序、按重排分
定门槛（RERANK_FLOOR）。过了门槛还有一道「对账」，2026-11-02 改成**分段生效**：
重排最高那段 ≥0.75（很确信）时直接放行，只要求问题跟那段有 ≥2 字词面重合；
落在 0.30–0.75 这段弱证据区才走严格对账——字面排第一的那段也得被重排认
（≥0.15）、且跟问题有词面重合，不认就当杂问撞库、安静。
字面一条都没落上时另有一道「安静闸」（详见 search 里的注释）。
2026-11-02 再加两样：重排分乘来源权威系数（只改排序，门槛仍看未加权分）；
判安静前用抽屉的「找我的说法」别名行做一轮纯本地兜底（route=兜底）。
2026-11-02 又加一层「哪条还算数」：返回前按推翻登记表（memory\supersede.py）把旧段
滤掉——只动返回值，门槛和分段逻辑不碰（见 search / _drop_superseded）。
老逻辑原样留着，rerank=False 或重排出错时回退。

用法（2026-11-13 起只有主程序这一个口）：
    python run\main\main.py 找相关 "要办的事" [--宽 8] [--关] [--json]
      --关 走回退的那套老逻辑（字面够硬只走字面）

搬进册时改的三处（判定逻辑与文案一字未动）：
  一、只 return 不 print：原来打到 stderr 的那些话改成带回来，见 search() 的「跳过」表。
      「步 + 跳过（错）」就是原来那句原话；不是这个句式的几条（索引新鲜度、册节定位判到、
      计数问没找准格子、推翻登记表…）把整句原话放在「错」里。
  二、不再 import 工地根上的 鸣铃.py：响铃改成调用方传进来的可调用
      （签名同 鸣铃.rings(q, res)），有就调、出错记一条进「跳过」，没传就跳过。
  三、不再动 sys.path、不再按 __file__ 算根：路径一律问 册\路径.py。
"""
import datetime
import copy
import math
import os
import re
import sqlite3

# 册里一律「从身边取」：原来散在函数里的懒加载，2026-11-13 全挪到这儿，写在脸上。
# 挪上来没丢的是兜底——函数里原来的 try/except 都还在，只是从「导入失败也算跳过」
# 变成了纯运行时的兜底（模型没装好 / 库读不了 / 登记表坏了…）。
from . import (切词, 存储, 候选池, 时间片, 时间词, 计数问, 来源, 轴标, 打分,
               扩问, 推翻, 索引新旧, 自述, 语义, 定位, 咀嚼, 查看, 生僻字, 回话, 路径,
               暂存箱)

# 2026-11-02 加题重校：5 道安静题的语义 top1 最高 0.568（PHP 数组），
# 0.59 留 0.022 余量；降到 0.55 会让「PHP 数组」假阳性，所以不再往下压。
VEC_FLOOR = 0.59
# 字面拿到「够硬的证据」就不再问语义。2026-11-02 加题重校：0.45 放行了
# 「重启带对象」这种 0.49 的错段（字面凑出分、但内容不对），所以抬到 0.55。
# 真硬证据（硬链接 0.89、电池 1.01、考卷/回退 0.55）仍直接走字面。
# 2026-11-05 词级复核：14 条真实题的 db bm25 最高分 0.486～1.48，最弱一条 0.486、
# 次弱 0.630——0.55 仍落在这道空档里，不动。注意它只在 rerank 关掉/出错时的回退支路生效。
LEX_STRONG = 0.55

# 2026-11-02 加重排：字面/语义两把尺不同，单门槛分不开正题（0.550）和安静题
# （0.568）。改成「先宽召回、再让 cross-encoder 判」，门槛改用重排分（0~1）。
# 开关默认开；关掉就仍走下面原来那套「字面够硬只走字面、否则语义先上」。
RERANK_ON = True
# 否定／比较类问句：不许走「高分免对账」那条快路。
# 它们跟库里内容共享大量词汇，重排容易给高分，可答案是相反的：把 A 的当成 B 的递上来。
RE_NEGATE = re.compile(
    r"是不是|有没有|为什么[没不]|为啥[没不]|为什么不是|不如|相比|区别|还是|难道|"
    r"是不是该|要不要|该不该|哪个更|凭什么|真的吗|取消了|废了|不选|没选|不装|没装")

# 换说法兜底的门槛：换出来的问法，重排最高分得过这条线才许当答案。
# 没过就闭嘴——「我没有」比「我给你这个」安全。
# 影子块的门槛：真人问法跟事实段的语义相似度到这个数，才把 parent 拉进候选。
SHADOW_SIM = 0.62
EXPAND_FLOOR = 0.45
RERANK_FLOOR = 0.30
# DECISION: 送重排的候选 20 -> 60 | when: 2026-11-03 | cause: 现场逼的
# 实测：问「球跑一阵就不动了、消息不再投递到会话」，正确答案（讲桥写死投 20 条的）
# 在语义里排第 **30**——被 CAND=20 挡在门外，可重排给它 **0.8567**。
# 精排判得准、粗排把它丢了，这是双塔粗排的固有短板；只能让重排多看一眼。
# 代价：每次多比 ~40 对，实测每问多 1-2 秒。杂问会不会因此更容易撞，跑完看。
CAND = 候选池.CAND   # 候选数只有 册\候选池.py 一处（2026-11-11 合并：这里原来还留着一份副本，
# 改一边忘一边就会漂；本层只是把同一个数转发给 候选池.candidates）
# 字面一条都没落上时（问题里没有库里的具体词），不能光靠重排一条 0.63 的段就出声：
# 「今天天气怎么样」能撞上转写测试里那句「今天天氣不錯」，重排分 0.79，但它不是记忆。
# 这时要过安静闸：语义 ≥0.59，或者「问题里有记忆认得的词 + 重排 ≥0.75」才开口。
VEC_LINE = 0.59
CONFIDENT = 0.75
# 2026-11-02 压力测试后加的「对账」判据：字面排第一的那段，cross-encoder 认不认。
# 十来条日常杂问（推荐电影、写请假条、手机怎么截图、我会写代码吗）字面都能撞出一两条，
# 但那条段的重排分全 ≤0.03；真问题里最弱的一条也有 0.22，门槛 0.15 两边都不碰。
# 2026-11-02 晚改成**分段生效**：对账只管 0.30–0.75 这段弱证据区，重排 ≥0.75 直接放行。
# 来由是那回考卷掉到 18/19——「记忆索引库用什么存的」正解重排 0.873，被字面头一条
# （重排 0.106）否掉。对账本是防语义低分胡说的，对满分也生效就等于让最弱信号压最强信号。
# 放行不是无条件：还得跟「重排最高那段」有 ≥2 字词面重合。实测杂问最高 0.68、
# 14 道正题全部重合，两边都不碰。别再把 0.75 这条撤掉——语料要是把杂问原话抄进去，
# 0.85 的自撞会回来（见「踩过的坑」里那条）。
GATE_AGREE = 0.15
# DECISION: 弱证据区里「孤证不放行」（至少要两段过同一条底）| when: 2026-11-11 | cause: 现场逼的
# 来由（股票那条）：问「明天股票会涨吗」，撞上 aef2fa70-2710——那是 11-05 我自己写的施工记录，
# 正文里在复述考题和分数（「明天股票 0.59 安静了」）。重排给 0.725，弱证据区，对账两关全过：
# ① agree 0.72（字面头一条就是它，重排认它）；② 词面重合（问句两个词都在那段里）。
# 可这两关根本不是两路独立信号——都在量同一件事：这段字面上有这两个词。它讲的是「闸怎么调」，
# 不是股票，cross-encoder 分不清「讲到」和「答得上」。
# 而它后面第二名重排只有 0.071，一条 0.725 后面一串 0.0x：这种「一段孤零零高分、其余全崩」
# 的分布就是撞库的形状。真命中不长这样——19 题里 14 条正题，重排第二名最低的一条也有 0.597
# （记忆里哪几份 0.817 / 0.597），没有一条靠孤证过关。
# 所以不加分、不抬底（0.30 不动，抬底会连真命中一起掐），只加一条结构条件：
# 弱证据区里，过 RERANK_FLOOR 的段少于两段就当孤证，判安静。方向是「宁可说没有」——
# 记忆回答一件事常常不止一段（抽屉一条 + 常设一节 + 聊天一段），孤证本来就该被怀疑。
WEAK_MIN_SUPPORT = 2
# 2026-11-05 词级复核：这条线比的是重排分（0～1），尺本身没被切词改动；改后 14 条真实题
# 的重排最高分 0.888～0.991，全落在「强证据」段，只有 <0.75 的弱证据区才走对账；
# 5 条安静题在 切词.query_plan 就被拦下，根本到不了这里。没有新反例，保持。

# —— 来源权威加权（2026-11-02 加）——
# 重排分只回答「这段答不答这个问题」，不回答「这段还算不算数」。抽屉是一件事一条、
# 人工维护并带历次变更，权威度最高；常设/规则/二夏记忆是定过的规矩，次之；
# 聊天原文是当时的话，往往已被后来的结论推翻，压最低。系数只乘在重排分上，
# rerank/vec/db 的打分逻辑一律不动。
# 聊天 0.65 是实测定的：用建议的 0.85 时「为什么现在不自动换壳了」聊天 0.970×0.85=0.825
# 仍压着抽屉 0.672，进不了前二；压到 0.65 才让抽屉排到第二（0.970×0.65=0.631），
# 比 0.68 多留一点余量，以后重建索引分数小幅漂移也不会把抽屉挤下去。
# 以后调这里只影响排序，不影响召回；门槛仍看下面未加权的 rerank 分（见 search 里的注释）。
SRC_WEIGHT = {
    "ac000005": 1.00,   # 抽屉：一件事一条，权威度最高
    "ac000001": 0.95,   # 常设
    "ac000003": 0.95,   # 规则
    "ac000004": 0.95,   # 二夏记忆
    # 2026-11-02 实测：换说法时回执霸榜（WB 那二十句里「答偏」的第一名六次是它）。
    # 它是第三方评论，词多覆盖广，不该跟自家事实同权。
    "ac000006": 0.55,   # 智谱回执
    "ac000008": 0.95,   # 壳内容（每壳定下了什么）
    "ac000011": 0.95,   # 规矩表
    "ac000012": 1.00,   # 人物侧写：问他是什么样的人，这个该最权威
    "ac000013": 1.00,   # 施工进度：问现在到哪一步，这个该最权威
    "ac000014": 0.95,
    "ac000015": 0.90,   # 错题集：问「这个坑以前怎么修的」   # 决策索引：问某个决定为什么这么做
    "ac000009": 0.90,   # 壳目录
    "ac000010": 0.80,   # 片（阅读单位，字面是从段里抄的，别让它抢召回）
}
SRC_WEIGHT_CHAT = 0.65  # 其余 sid：历史聊天原文
# 轴段（2026-11-07）：anchor 形如 2026-11-06-029，sid 是日期，不在上面那张表里，
# 原来一律按聊天 0.65 计权——于是「压缩那格的闸」里正解轴行重排 0.897×0.65=0.583，
# 落后于错题集里讲同一件事的一条（0.839×0.90=0.755）。
# 轴的定位：事后写的**按天摘要**，比当时随口说的话（0.65）可信，比定下的规矩（0.95）弱，
# 所以取 0.80。不取 0.95 是实测的：抬到 0.95 会让轴行挤进别的题的答案位（考卷
# 「改完记忆结构怎么知道没搜漏」被挤出前八）。0.80 下 029 排第 2，考卷那条不受影响。
SRC_WEIGHT_AXIS = 0.80
# 轴行的 anchor 是「日期-序号」，聊天是「会话号-序号」，两者不可能撞。
RE_AXIS_ANCHOR = re.compile(r"^\d{4}-\d{2}-\d{2}-\d+$")

# —— 安静前的本地兜底（2026-11-02 加）——
# 短问常常「有主体词、但 FTS 被几个虚词带偏」：侧键当初为什么要做、说话的模型叫什么，
# 两条都一条没落上。判安静之前再用主体词去抽屉的「找我的说法」别名行里找一遍，
# 命中就用别名行本身过重排闸（同一个 RERANK_FLOOR），全过程本地、不调云端。
# 2026-11-05：跟着 切词.RARE_IDF 走同一条口径（原 2.5 是碎片世界的两字线）。
# 挑主体词的规则没变：至少一个词够稀，光靠「为什么/什么」不算数。
FALLBACK_RARE_IDF = 切词.RARE_IDF


# 候选池已搬到 pool.py（2026-11-04）：宽召回不再住在 hybrid 里。
# 池子只回答「哪些段值得看」，不回答「哪段答得上这个问题」——后者是 rerank 的事。
# 搬走的原因：rerank 的命令行要进口令拿候选，原来只能 import hybrid，两边互相震。

def _记(跳过, 步, 错):
    """把一句「本来要打到 stderr 的话」带回去（册不许自己对外说话）。

    表项长这样：{"步": "带邻段", "错": "TypeError: ..."}——「步 + 跳过（错）」就是原来的原话；
    不是「跳过（…）」句式的那几条（索引新鲜度、册节定位判到…）把整句原话放进「错」。
    跳过=None（有人单独叫这些函数、不收集）就丢掉，绝不因为「没人收」而炸。
    """
    if 跳过 is not None:
        跳过.append({"步": 步, "错": 错})


def _试(记录, 步, fn, *a, **kw):
    """跑一次兜底调用；抛了只记一条、返回 None，别让一件兜底失败把整条检索掀翻。

    2026-11-17 复审：三条兜底出口（安静出口／字面兜底出口／第三条出口）里的
    local_fallback 和 _locate 原来直接调，异常一路穿到 _search 的大 try，
    整条降级到「字面/语义」老路、重排结果全丢。这里给这几处各套一个本地 try。

    第一个参数叫「记录」不叫「跳过」：_locate 自己有个 跳过= 关键字参数，
    经 **kw 透传时同名会撞成「多个值」。
    """
    try:
        return fn(*a, **kw)
    except Exception as e:
        _记(记录, 步, "%s: %s" % (type(e).__name__, e))
        return None


# 进门闸（2026-11-17 木木定：「这个问题就不应该进入记忆插件」）：先判这句是不是在
# 问我的记录，不是就一个候选都不捞。记忆指向词不自己造大：借 时间片 现成的两路
# （RE_MEM_ASK / RE_WHEN），只补他点名的几个说法（你说过/我说/当时/上次/之前/进度/
# 做过/那件事/原话/几点 等）。
RE_记忆指向 = re.compile(
    时间片.RE_MEM_ASK.pattern + "|" + 时间片.RE_WHEN.pattern +
    "|你说过|我说过|你说|我说|当时|上次|之前|进度|做过|那件事|原话|几点|刚才|前面")


def _是记忆问(q, 告警=None, 跳过=None):
    """这句是不是在问我的记录（2026-11-17 木木定：不是就别进记忆插件）。

    三条里有一条成立就算「在问」：
      ① 字面：问句切出来的词至少一个在库的词表里（df>0）——库认得这个词；
      ② 记忆指向词：见 RE_记忆指向；
      ③ 语义：前两条都不成立才跑一次语义，只取 1 条、只看分，不当候选；
         分 ≥ VEC_FLOOR 才算。
    任何一路探针自己坏了都当「是」——闸坏了不许把真问题挡在门外。
    """
    q = str(q or "")
    词们 = []
    try:
        _, df = 存储.vocab()
        for w in 切词.terms(q):
            w = str(w or "").strip()
            if len(w) >= 2 and not 切词.is_func_word(w):
                词们.append(w)
                if df.get(w):
                    return True
    except Exception as e:
        _记(跳过, "进门闸-字面", "%s: %s" % (type(e).__name__, e))
        return True
    # 2026-12-03 全审第 3 条：词表只有主库那一份时，箱独有词（主库还没见过的
    # 新词）到不了暂存箱，闸会回「不是记忆问题」。这里也问一句箱：箱里有该词就放行。
    if 词们:
        try:
            df箱 = (暂存箱.读箱() or {}).get("df") or {}
            if any(df箱.get(w) for w in 词们):
                return True
        except Exception as e:
            _记(跳过, "进门闸-箱", "%s: %s" % (type(e).__name__, e))
            return True
    if RE_记忆指向.search(q):
        return True
    try:
        r = 语义.search(q, k=1, floor=0.0) or {}
        if r.get("err"):
            # 2026-11-17 复审：向量池缺失时 语义.search 不抛异常，是回 {"err": …}。
            # 把它当成「语义也对不上」就会把真问题拒在门外——探针说「我干不了」，
            # 按 docstring 那条口径一律当「是」，不许拿坏探针挡真问题。
            _记(跳过, "进门闸-语义", "err: %s" % (r.get("err"),))
            return True
        sc = max([float(s.get("score") or 0) for s in (r.get("segs") or [])] or [0])
        return sc >= VEC_FLOOR
    except Exception as e:
        _记(跳过, "进门闸-语义", "%s: %s" % (type(e).__name__, e))
        return True


def lex_overlap(q, text, 告警=None):
    """问题跟这段有没有词面重合（词级：两边都走 切词.terms()，英文/数字整串当词）。

    2026-11-05 换的口径：原来这里自己按字符切 2-gram，跟检索正门那把刀不是同一把——
    词表最长匹配之后，「错题集」在正门是一个词、在这里是「错题」「题集」两片，
    碎片碰上的「沾边」不算真沾边。现在两边都交 切词.terms()。
    为什么不用单字：字面这套原先能靠「会」「写」这种单字凑出候选，
    但那段跟问题其实毫无关系；词级重合才算真沾边（terms() 本来就不收单字）。
    """
    qt = set(切词.terms(q or "", 告警=告警))
    if not qt:
        return False
    return bool(qt & set(切词.terms(text or "", 告警=告警)))


def src_weight(anchor):
    """按 sid 前缀取来源权重：抽屉 1.0、常设/规则/二夏记忆/轴 0.95、聊天原文 0.65。"""
    a = str(anchor or "")
    sid = a.split("-")[0]
    if sid in SRC_WEIGHT:
        return SRC_WEIGHT[sid]
    if RE_AXIS_ANCHOR.match(a):
        return SRC_WEIGHT_AXIS
    return SRC_WEIGHT_CHAT


_ALIAS_CACHE = None


def _alias_index():
    """抽屉条目的「找我的说法」别名行：[(anchor, 别名行), ...]，进程内只读一次库。"""
    global _ALIAS_CACHE
    if _ALIAS_CACHE is not None:
        return _ALIAS_CACHE
    db = 存储.connect()
    # 2026-11-11 A1：轴上个月就搬去 axis_rows 了，segments 里一格轴都没有，
    # 原来那句 `AND kind≠'轴'` 成了空转的筛子——摘掉，不是忘了写。
    rows = db.execute("SELECT anchor, sid, text FROM segments "
                      "WHERE text LIKE '%找我的说法%'").fetchall()
    db.close()
    pat = re.compile(r"找我的说法[：:]\s*(.+)")
    out = []
    for anchor, sid, text in rows:
        # 只收抽屉正文（sid=ac000005，口径同 定位.py）：别名是抽屉的字段，
        # 常设/回执/聊天里的「找我的说法」只是散文，不能当答案递出去。
        if sid != "ac000005":
            continue
        for line in (text or "").splitlines():
            m = pat.search(line)
            if m:
                out.append((anchor, m.group(1).strip()))
                break
    _ALIAS_CACHE = out
    return out


def local_fallback(q, k=8, 告警=None):
    """判安静之前的一轮纯本地兜底：主体词 -> 别名行 -> 重排闸。

    只在主路要交白卷时调用。做法：从问句里取库认识的 2 字以上词（不做云端分词），
    到抽屉的「找我的说法」别名行里找；至少命中两个词、且其中一个够稀，才算候选。
    候选的别名行本身送 cross-encoder 打分，仍要过 RERANK_FLOOR 才放行——
    不是「命中就无条件返回」，杂问照样得闭嘴。命中标 route=兜底。
    """
    n, df = 存储.vocab()
    qv, qerr = 存储.build_query(q, df, n, 告警=告警)
    if qerr:
        return None
    toks = [t for t in qv if len(t) >= 2 and df.get(t)]
    if len(toks) < 2:
        return None

    picks = []  # (anchor, 别名行, 命中词, 命中词 idf 质量)
    for anchor, alias in _alias_index():
        low = alias.lower()
        hit = [t for t in toks if t in low]
        if len(hit) < 2:
            continue
        if not any(存储.idf_of(df[t], n) >= FALLBACK_RARE_IDF for t in hit):
            continue
        picks.append((anchor, alias, hit))
    if not picks:
        return None

    scores = 打分.rerank(q, [p[1] for p in picks], 告警=告警)
    best, best_score = None, 0.0
    for (anchor, alias, hit), sc in zip(picks, scores):
        if float(sc) > best_score:
            best, best_score = (anchor, alias, hit), float(sc)
    if best is None or best_score < RERANK_FLOOR:
        return None

    anchor, alias, hit = best
    db = 存储.connect()
    row = db.execute("SELECT sid, n, kind, time, fname, line, chars, dl, tokens, text "
                     "FROM segments WHERE anchor = ?", (anchor,)).fetchone()
    db.close()
    if not row:
        return None
    s = {"anchor": anchor, "sid": row[0], "n": row[1], "kind": row[2], "time": row[3],
         "fname": row[4], "line": row[5], "chars": row[6],
         "score0": round(best_score, 4), "rerank": round(best_score, 4),
         "score": round(best_score * src_weight(anchor), 4),
         "text": row[9], "alias_hit": hit, "alias_score": round(best_score, 4)}
    return {"q": q, "route": "兜底", "segs": [s], "fallback": True,
            "fallback_terms": hit}


# DECISION: 语义候选 3 -> 30 | when: 2026-11-03 | cause: 现场逼的
# 实测：问「球跑一阵就不动了、消息不再投递到会话」，正确答案（讲桥写死投 20 条的）
# 在语义里排 **第 30**（0.654），只取前 3 就把它丢了；可重排给它 **0.8567**。
# 精排判得准、粗排把它丢了——双塔粗排的固有短板。取 30 让重排有机会看到它。
# —— 回声判据（2026-11-17 07:46 木木当场批准）——
# DECISION: 回声剔除重写：带时间词的一概不剔不打折，按时间窗取；不带时间词的才启用
#   回声剔除，只剔聊天来源、只降权不整条删、全剔光了先试本地兜底 | when: 2026-11-17
#   | cause: 旧版见 2-gram 覆盖 ≥0.6 就整条剔，既不看来源也不看题面有没有时间词——
#   实测问「水位改过几次」时抽屉 ac000005-002 的「找我的说法」别名行覆盖 1.00 被整条
#   剔掉；问「今晚说的那个」时今晚那段又被两折。
# DECISION: 今日段的回声降权与今日两折会叠加（0.2×0.2＝原分 4%），维持现状 | when: 2026-11-17
#   | cause: 木木 2026-11-17 08:01 拍板，原话「就这个力度」——两道折都保留，不合并、不另调。
# DECISION: 外审回执（ac000006，权重 0.55）整条绕开回声降权与今日两折，维持现状 | when: 2026-11-17
#   | cause: 木木 2026-11-17 08:01 拍板，原话「维持现状，不管它」——不给它加降权。
ECHO_COVER = 0.6          # 旧阈值不动：题面相邻两字有六成也出现在这段里，算回声
ECHO_DEMOTE = 0.2         # 命中先降权：排序分 ×0.2（沿用「今天段两折」的尺度——
                          # 半折压不住改写过的复述，2026-11-17 06:1x 实测；门槛不动）
ECHO_DROP_COVER = 0.95    # 只有「几乎逐字复述」才允许整剔：题面的二元词 95% 以上都在
ECHO_DROP_LEN_LO = 0.5    # 且段长跟题面相当：不短于题面一半
ECHO_DROP_LEN_HI = 2.0    # 也不长于题面两倍——长出来的就不是复述，是答案或整条抽屉


def _是聊天段(anchor):
    """来源判定只认现成的 src_weight：0.65 那条路＝历史聊天原文。

    抽屉 1.00 / 常设 0.95 / 规则 0.95 / 施工进度 1.00 / 轴 0.80 都不是聊天，
    回声剔除一律不碰——抽屉的「找我的说法」别名行天然就是题面的复述，
    拿覆盖率去剔它，等于把最权威的那一条当成回声。
    """
    return src_weight(anchor) == SRC_WEIGHT_CHAT


def _回声覆盖(q, text):
    """题面的相邻两字有多少比例也出现在这段里（0～1）。题面太短返回 0（不做判断）。"""
    a = re.sub(r"\s+", "", q or "")
    b = re.sub(r"\s+", "", text or "")
    if len(a) < 6 or not b:
        return 0.0
    A = {a[i:i + 2] for i in range(len(a) - 1)}
    if not A:
        return 0.0
    B = {b[i:i + 2] for i in range(len(b) - 1)}
    return len(A & B) / len(A)


def _回声段(q, segs, 阈=ECHO_COVER):
    """跟题面两字重合太高的**聊天段**＝回声：它只是把这个问题又写了一遍，不是答案。

    2026-11-17 05:37 实测：问「我们写过桌宠的代码和方案吗」，重排第一名是 11-17 那段
    「记下了，原话是：我记得我们聊过要将悬浮球和桌面宠物融合…」（rerank 0.9907），
    压过真正的答案格。这是木木判的「越新越像答案」——今晚的对话逐字写着这道题，
    它当然最像。

    2026-11-17 07:46 木木改口径（原话见上面的 DECISION）：只看聊天来源。抽屉/常设/
    规则/施工记录/轴一律不算回声，哪怕覆盖 1.00；带时间词的题面整条豁免。
    """
    if _话里有时间(q):
        return set()
    出 = set()
    for s in segs or []:
        if s.get("staged"):
            # 2026-11-29 暂存箱：箱里是刀落那一刻刚进的原文，不是事后复述。
            # 它当天就该被检索到，出口会自报「还没并进库」，别拿回声把它折下去。
            continue
        if not _是聊天段(s.get("anchor")):
            continue
        if _回声覆盖(q, s.get("text")) >= 阈:
            出.add(s.get("anchor"))
    return 出


def _回声处置(q, segs, 跳过=None):
    """回声怎么处理：先降权，只有「题面复述」才整段剔。返回 (剩下的段, 剔掉的 anchor)。

    判据（木木 2026-11-17 07:46）：
      一、带时间词的一概不剔不打折——按时间窗取，今晚的段也可能是答案；
      二、只剔聊天来源（见 _是聊天段）；
      三、命中的默认只降权（rank × ECHO_DEMOTE），不整条删——它可能还带着上下文；
      四、整剔只给「正文几乎就是题面的复述」：覆盖率 ≥ ECHO_DROP_COVER 且段长在
          题面的 0.5～2 倍之间；rerank 闸门一个字没动，降权只动先后。
    """
    if not segs or _话里有时间(q):
        return segs, set()
    _a = re.sub(r"\s+", "", q or "")
    _明 = []
    for s in segs:
        if s.get("staged"):
            # 2026-11-29 暂存箱：箱里是刀落那一刻刚进的原文，不是事后复述；
            # 它当天就该被检索到（出口自报「还没并进库」），不按回声降权/剔除。
            continue
        if not _是聊天段(s.get("anchor")):
            continue
        c = _回声覆盖(q, s.get("text"))
        if c >= ECHO_COVER:
            _明.append((s, c))
    if not _明:
        return segs, set()
    _剔 = set()
    for s, c in _明:
        b = re.sub(r"\s+", "", s.get("text") or "")
        比 = len(b) / float(max(len(_a), 1))
        if c >= ECHO_DROP_COVER and ECHO_DROP_LEN_LO <= 比 <= ECHO_DROP_LEN_HI:
            _剔.add(s.get("anchor"))
    if _剔:
        _记(跳过, "回声", "剔掉题面复述 %d 段（%s）"
            % (len(_剔), "、".join(sorted(_剔)[:4])))
    _降 = 0
    for s, _c in _明:
        if s.get("anchor") in _剔:
            continue
        基 = float(s.get("rank") or s.get("score") or s.get("rerank") or 0)
        s["rank"] = round(基 * ECHO_DEMOTE, 4)
        _降 += 1
    if _降:
        _记(跳过, "回声", "回声段降权 %d 段（两折，只聊天来源）" % _降)
    return [s for s in segs if s.get("anchor") not in _剔], _剔


# 「今晚/昨晚/今早」这种「日 + 时段」的合成词，时间词.parse_time 只认「今天/昨天/
# 前天/大前天」，parse_hours 认「晚上」却不认「今晚」。可它们确实是时间词——木木
# 2026-11-17 07:46 点名的例子就是「今晚说的那个」，不补这一眼，那一类会漏出豁免。
_时间合成词 = 时间词.合成词
# 「刚刚」单列：后面跟「好」是「刚刚好」（正好、刚好），跟「开始/起步/上手」是「刚刚
# 开始做某事」，都不是时间指向；跟「说的/那个」才是时间。2026-11-17 08:00 复审在 341
# 条真人问法里找到 4 条带「刚才」的全被判成「没时间词」——「刚才说的那个」照样走剔除+
# 两折，正是判据要豁免的那一类。所以宽收「刚才/这会儿」，把「刚刚好」「刚刚开始/上手」
# 这类非时间用法挡在外面（08:04 复审指出只挡「好」会漏掉「刚刚开始」）。
_RE_刚刚 = re.compile(r"刚刚(?!好|开始|起步|上手)")


def _像问句(文):
    """他问过的话长什么样：带问号、句末带「吗／呢」，或者一开口就是疑问词。

    判据故意放宽——「问句」这一栏只用来做候选，不拿它当闸门；宁可多收一句，也别把
    真正那句问话漏在堆外（漏了就等于又回去拿我的回答当入口）。
    """
    文 = str(文 or "").strip()
    if not 文:
        return False
    if "？" in 文 or "?" in 文 or 文.endswith(("吗", "呢")):
        return True
    return 文.startswith(("为什么", "怎么", "什么", "哪", "是不是", "能不能", "要不要",
                          "多少", "几个", "有没有", "可不可以", "对不对", "行不行", "咋"))


def _话里有时间(q):
    """题面里有没有时间词（有就说明该走时间那条路，今晚的段也可能是答案）。

    2026-11-17 06:20 修：原来写 `bool(时间词.parse_time(q))`——它认不出时回的是
    `(None, None)` 这个二元组，非空元组恒为真，于是「没有时间词」永远判不出来，
    下面「今天的段两折」那一整段从来没跑过（外审抓出来的死代码；2026-11-30 整段已撤）。

    2026-11-17 07:51 补三样（跑木木那四道之前量的）：
      · 时段/钟点（parse_hours）：「下午三点那事」也是时间词；
      · 未来/模糊说法（反查窗）：「明天」「16号」「以后」；
      · 日+时段的合成词（_时间合成词）：「今晚」parse_time 与 parse_hours 都不认，
        可它就是木木举的那个例子。三类都算「带时间词」，回声豁免算的时候
        一律让路。
    """
    q = q or ""
    if any(w in q for w in _时间合成词) or _RE_刚刚.search(q):
        return True
    try:
        t = 时间词.parse_time(q)
    except Exception:
        return False
    if isinstance(t, (tuple, list)):
        if any(bool(x) for x in t):
            return True
    elif t:
        return True
    try:
        if 时间词.parse_hours(q):
            return True
    except Exception:
        pass
    try:
        if 时间词.反查窗(q)[0]:
            return True
    except Exception:
        pass
    return False


def _字面那一条(q, lex, 分们, 剔=None):
    """字面兜底只放一条：字面首条、重排过交叉确认线、且正文里命中一个事件词。

    木木 2026-11-30 定的两条，一起落在这里：
      一、不整批返回——原来只要首条过线就把整批字面候选摆出来（0.20 和 0.02 一样重），
          现在只认过线的那一条，其余退回候选池：不递出去，也不摆成「线索」；
      二、只对上时间词或语气词的，不算比上（词分三档，见 切词.词档）。
    返回 (那一条 or None, 出口话)；没放行时出口话是空串。
    """
    if not lex:
        return None, ""
    s = lex[0]
    a = s.get("anchor")
    if 剔 and a in 剔:
        return None, ""
    _分 = float(分们.get(a) or 0)
    if _分 < GATE_AGREE:
        return None, ""
    if not 切词.命中事件词(q, s.get("text") or ""):
        return None, ""
    return s, ("只这一条过线（字面首条，重排 %.2f）；其余字面候选没比上，退回候选池"
               % _分)


def _search(q, k=8, floor=VEC_FLOOR, vec_k=30, lex_strong=LEX_STRONG, rerank=RERANK_ON,
            跳过=None, 嚼过=None, 定向=None, 告警=None, 见过=None, 换过=0):
    # 见过/换过只在递归内部传，外面调用不用给（2026-11-17 外审）：
    # 换说法兜底会拿换出来的句子再进一遍，A→B→A 就会一直套到爆栈。
    # 进来先把原句记上；换过一次就不再换（换过 > 0 的那一层不许再往下换）。
    见过 = set(见过 or ())
    _原句 = re.sub(r"\s+", "", str(q or ""))
    if _原句:
        见过.add(_原句)
    # 2026-11-30 19:50：他嘴里的日常说法、比喻（「一条线装不进任何一格」），跟库里那套名字
    # 对不上，重排认不出来。补齐我起的那个名字再查（映射在 切问.说法，逐条拿实词验过）。
    try:
        from . import 切问 as _切问
        q, _补说 = _切问.补词(q)
        if _补说:
            _记(跳过, "说法", "补词：%s" % "、".join(_补说))
    except Exception as e:                       # noqa: BLE001 —— 补词坏了照原句查，不许挡路
        _记(跳过, "说法", "%s: %s" % (type(e).__name__, e))
    if rerank:
        try:
            segs, events, lex, vtop = 候选池.candidates(q, CAND, 告警=告警)
            for _话 in (getattr(segs, "warn", None) or []):
                _记(跳过, "候选池", _话)
            if not segs:
                fb = local_fallback(q, k, 告警=告警)
                if fb:
                    fb["events"] = events
                    return fb
                return {"q": q, "route": "字面", "segs": [], "events": events}
            # 复制一份再改写分数：字面兜底时要拿回原来的 lex（同一批 dict 不能就地改）。
            segs = [dict(s) for s in segs]
            scores = 打分.rerank(q, [s.get("text") or "" for s in segs], 告警=告警)
            # DECISION: 有自述句的段用两把尺子取高的 | when: 2026-11-03 | cause: 现场逼的
            # 重排对「问题 vs 长段」分不开（实测 0.074），对「问题 vs 一句短自述」能给 0.9952。
            # 所以给配了自述句的段再比一次，取 max——没配自述句的段行为不变。
            # DECISION: 自述句只抬排序分，不动闸门 | when: 2026-11-03 | cause: 做歪的
            # 原来把 max(原文分, 自述句分) 直接写回 scores，等于自述句既能排序又能过闸门。
            # 实测副作用：11 个「沾边但不该出声」的问题里 8 个被抬过 0.30——
            # 「桥牌怎么玩」0.545、「智谱好用吗」0.924。根因是自述句含关键词，
            # 而「故障自述」跟「故障求助」天然同构（用户遇到泄漏，问的就是「输出混进东西」）。
            # 现在：排序用 rank（取高的），闸门仍只看 rerank（原文分）。
            rank_scores = list(scores)
            try:
                _bonus = 自述.scores(q, [s.get("anchor") for s in segs])
                for _话 in (getattr(_bonus, "warn", None) or []):
                    _记(跳过, "自述句", _话)
                rank_scores = [max(a, b) for a, b in zip(scores, _bonus)]
            except Exception:
                pass
            for s, sc in zip(segs, scores):
                s["score0"] = s.get("score")
                s["rerank"] = round(float(sc), 4)   # 未加权的重排分，门槛只认它
                s["score"] = round(s["rerank"] * src_weight(s.get("anchor")), 4)
            # 排序分：有自述句的段用抬过的那个，没有的就是原文分。
            # 只影响先后，不影响谁能过闸门（闸门读的是 rerank）。
            for s, rs in zip(segs, rank_scores):
                s["rank"] = round(float(rs) * src_weight(s.get("anchor")), 4)
            # 回声（2026-11-17 07:46 木木批准，判据见 _回声处置）：带时间词整条豁免；
            # 不带时只碰聊天来源，命中先降权、只有「题面复述」才整段剔。
            # 剔空以后先试本地兜底，还空才回安静。
            segs, _剔 = _回声处置(q, segs, 跳过=跳过)
            if not segs:
                fb = local_fallback(q, k, 告警=告警)
                if fb:
                    fb["events"] = events
                    return fb
                return {"q": q, "route": "安静", "segs": [], "events": events,
                        "echo": len(_剔), "bottom": RERANK_FLOOR}
            # 2026-11-17 06:1x：半折压不住改写过的复述（`aef2fa70-12568` 那段
            # 「④ 那道，我进库问了三句…」只把题里的词改写着重说一遍，两字重合
            # 没到逐字回声的线，半折以后 rank 0.45 还是头名）。当时压到两折：问「以前」
            # 的时候，今天刚落下的段是复述，不是当年那件事；只要还是候选，真没别人
            # 它照样能出来，但抢不到头名。门槛一个字没动，只动排序分。
            # 2026-11-17 07:46：两折也只打聊天来源，正解来源不折（2026-11-30 已撤：没有时间词就不拿时间比）。
            segs.sort(key=lambda s: -float(s.get("rank") or s.get("score") or 0))
            # 门槛仍看未加权的 rerank：RERANK_FLOOR 是对 cross-encoder 校准出来的证据线，
            # 乘上来源系数后它就不再是那个意思了。实测直接拿加权分过门槛，会把 0.30 的
            # stdout 段压到 0.204、0.32 的考卷段压到 0.218，考卷当场掉两题。
            keep = [s for s in segs if float(s.get("rerank") or 0) >= RERANK_FLOOR]
            # 对账：重排最高的那段，字面那头认不认。字面头一条的重排分太低，说明这个「撞上」
            # 只是词面巧合（推荐电影撞上「先打主我给你看一个东西」），cross-encoder 都说
            # 没关系，那就是杂问撞库，不是记忆。
            by = {s.get("anchor"): float(s.get("rerank") or 0) for s in segs}
            top_seg = max(segs, key=lambda s: float(s.get("rerank") or 0))
            top = float(top_seg.get("rerank") or 0) if keep else 0.0
            confident = top >= CONFIDENT
            agree = by.get(lex[0].get("anchor"), 0.0) if lex else 0.0
            specific = None
            negate = bool(RE_NEGATE.search(q or ""))
            if keep and lex and confident and not negate:
                # 分段生效（2026-11-02 改）：重排 ≥0.75 是「很强」的证据，别再拿字面头一条
                # 这种弱信号去否它。原来的严格要求对所有分数生效，「记忆索引库用什么存的」
                # 正解重排 0.873 被字面头一条 0.106 否掉，考卷掉到 18/19。
                # 保留一条便宜的下限：问题跟「重排最高的那段」得有 ≥2 字词面重合。
                # 看的是同一段、另一路信号，不是拿别的段来否决它。
                # DECISION: 词面校验也要算自述句 | when: 2026-11-03 | cause: 现场逼的
                # 自述句把重排推到 0.99 之后，这一关还拿「原文」比词面：问「桥跑一阵就不动了」，
                # 原文里只有「桥」这个单字、凑不出两字词面，于是又被判安静——
                # 自述句救回来的分，被按原文算的词面关否掉了。所以这里把自述句并进去。
                _t = top_seg.get("text") or ""
                try:
                    _d = (自述._load() or {}).get(top_seg.get("anchor"))
                    if _d:
                        _t = _t + " " + _d
                except Exception:
                    pass
                quiet = not lex_overlap(q, _t, 告警=告警)
            elif keep and lex:
                # 0.30–0.75 是弱证据区，这时才要交叉验证：字面既然指了一条段，那条得同时
                # 过两关——① 重排认它（分 ≥0.15）；② 问题跟它有 ≥2 字的词面重合。
                # 这两关是给「词面凑出来的假命中」备的（我会写代码吗、附近哪有好吃的），
                # 它们撞上的段里一个字面二元词都没有，是单字凑出来的。
                # 2026-11-11 加第三关：孤证不放行（详见上面 WEAK_MIN_SUPPORT 那段注释）。
                # 两关都在量同一个字面事实时，再叠一条结构条件，别让「只撞上一段」蒙过对账。
                quiet = ((agree < GATE_AGREE) or len(keep) < WEAK_MIN_SUPPORT
                         or not lex_overlap(q, lex[0].get("text") or "", 告警=告警))
            elif keep:
                # 字面一条都没落上时，先问一句：这问题里有没有记忆里认得的「具体词」？
                # 有（只是 FTS 没落上），重排很确信（≥0.75）就认；
                # 没有（今天/怎么/天气这种），只有语义确实很像（≥0.59）才当它在问记忆——
                # 不然「今天天气怎么样」会撞上转写测试里那句「今天天氣不錯」，重排 0.79。
                n, df = 存储.vocab()
                _, qerr = 存储.build_query(q, df, n, 告警=告警)
                specific = qerr is None
                quiet = (vtop < VEC_LINE and not (specific and confident)) or negate
            else:
                quiet = False
            if quiet:
                # 判安静之前先做一轮纯本地兜底：短问常常有主体词、只是被虚词带偏了。
                # 本地兜底抛了只记一条：不许把整条重排路掀翻（2026-11-17 复审）。
                fb = _试(跳过, "本地兜底", local_fallback, q, k, 告警=告警)
                if fb:
                    fb.update({"events": events, "cand": len(segs), "vtop": vtop,
                               "agree": round(agree, 2)})
                    return fb
                # 最后一道：定位层（先判「问的是哪一格」，命中就整条取回那一格）。
                # 为什么放在这里而不是检索入口：它要调外部模型，最贵；而且入口处它会
                # 抢在所有人前面接管——考卷那些「库里有、但不在格子里」的题会被硬塞，
                # 实测把 19/19 打到 13/19。放在兜底位就互不打扰：三层能答就根本轮不到它。
                # 兜底位三道门：抽屉格 → 时间片 → 常设册节（见 _locate）
                _lo = _试(跳过, "定位兜底", _locate, q, 跳过=跳过, 嚼过=嚼过,
                          定向=定向, 告警=告警)
                if _lo:
                    return _lo
                # 换说法兜底：闭嘴之前，把问句换成库里自己的说法再搜一次
                # （别人独立出的四十句里六成闭嘴，缝就在这儿）。
                try:
                    # 换过 > 0 的层直接给空表：不再从换出来的句子继续换（深度上限 1）。
                    for alt in ((扩问.alts(q, limit=2, 告警=告警) if not 换过 else ())):
                        _看 = re.sub(r"\s+", "", str(alt or ""))
                        if not _看 or _看 in 见过:
                            continue
                        见过.add(_看)
                        r2 = _search(alt, k=k, floor=floor, vec_k=vec_k,
                                     lex_strong=lex_strong, rerank=rerank, 跳过=跳过,
                                     告警=告警, 见过=见过, 换过=换过 + 1)
                        segs2 = (r2 or {}).get("segs") or []
                        top2 = max([float(x.get("rerank") or 0) for x in segs2] or [0])
                        if segs2 and top2 >= EXPAND_FLOOR:
                            return {"q": q, "route": "换说法兜底", "segs": segs2[:k],
                                    "via": alt, "events": events, "cand": len(segs),
                                    "vtop": vtop, "top2": round(top2, 3),
                                    "bottom": RERANK_FLOOR}
                except Exception as e:
                    _记(跳过, "换说法兜底", "%s: %s" % (type(e).__name__, e))
                return {"q": q, "route": "安静", "segs": [], "events": events,
                        "cand": len(segs), "vtop": vtop, "specific": specific,
                        "agree": round(agree, 2), "bottom": RERANK_FLOOR}
            if keep:
                return {"q": q, "route": "重排", "segs": keep[:k], "events": events,
                "negate": negate,
                        "cand": len(segs), "vtop": vtop, "agree": round(agree, 2),
                        "bottom": RERANK_FLOOR}
            if lex:
                # 重排一条都觉得不够格：只有字面排第一的那段本身也被重排认（≥0.15）才算数，
                # 退回去用字面的排序，别把「重排不认」当成「记忆里没有」。
                # 连它都不认，就是杂问撞库，安静。
                #
                # 2026-11-30 木木改口径：只放「过线的那一条」——原来首条过线就整批返回，
                # 0.20 和 0.02 一起摆出来，看着一样重；其余退回候选池、不出门、不摆成线索。
                # 同一条还得命中一个事件词（只对上时间词/语气词的不算比上，见 切词.词档）。
                # 2026-11-17 08:00 复审：lex 是候选池里另一份表，回声剔的是 segs——
                # 继续在 _字面那一条 里认 _剔，刚剔掉的题面复述不许原样发回来。
                _一, _话 = _字面那一条(q, lex, by, _剔)
                if _一:
                    return {"q": q, "route": "字面兜底", "segs": [_一], "events": events,
                            "cand": len(segs), "agree": round(agree, 2),
                            "bottom": RERANK_FLOOR, "note": _话}
                # 本地兜底抛了只记一条：别把整条重排路掀翻（2026-11-17 复审）。
                fb = _试(跳过, "本地兜底", local_fallback, q, k, 告警=告警)
                if fb:
                    fb.update({"events": events, "cand": len(segs), "vtop": vtop,
                               "agree": round(agree, 2)})
                    return fb
                # 最后一道：定位层（先判「问的是哪一格」，命中就整条取回那一格）。
                # 为什么放在这里而不是检索入口：它要调外部模型，最贵；而且入口处它会
                # 抢在所有人前面接管——考卷那些「库里有、但不在格子里」的题会被硬塞，
                # 实测把 19/19 打到 13/19。放在兜底位就互不打扰：三层能答就根本轮不到它。
                # 兜底位三道门：抽屉格 → 时间片 → 常设册节（见 _locate）
                _lo = _试(跳过, "定位兜底", _locate, q, 跳过=跳过, 嚼过=嚼过,
                          定向=定向, 告警=告警)
                if _lo:
                    return _lo
                # 换说法兜底：闭嘴之前，把问句换成库里自己的说法再搜一次
                # （别人独立出的四十句里六成闭嘴，缝就在这儿）。
                try:
                    # 换过 > 0 的层直接给空表：不再从换出来的句子继续换（深度上限 1）。
                    for alt in ((扩问.alts(q, limit=2, 告警=告警) if not 换过 else ())):
                        _看 = re.sub(r"\s+", "", str(alt or ""))
                        if not _看 or _看 in 见过:
                            continue
                        见过.add(_看)
                        r2 = _search(alt, k=k, floor=floor, vec_k=vec_k,
                                     lex_strong=lex_strong, rerank=rerank, 跳过=跳过,
                                     告警=告警, 见过=见过, 换过=换过 + 1)
                        segs2 = (r2 or {}).get("segs") or []
                        top2 = max([float(x.get("rerank") or 0) for x in segs2] or [0])
                        if segs2 and top2 >= EXPAND_FLOOR:
                            return {"q": q, "route": "换说法兜底", "segs": segs2[:k],
                                    "via": alt, "events": events, "cand": len(segs),
                                    "vtop": vtop, "top2": round(top2, 3),
                                    "bottom": RERANK_FLOOR}
                except Exception as e:
                    _记(跳过, "换说法兜底", "%s: %s" % (type(e).__name__, e))
                return {"q": q, "route": "安静", "segs": [], "events": events,
                        "cand": len(segs), "vtop": vtop, "specific": specific,
                        "agree": round(agree, 2), "bottom": RERANK_FLOOR}
            # 第三条出口（2026-11-17 外审）：非安静、keep 空、lex 空——语义分不低但重排
            # 不认、字面零候选。原来这儿只试一次本地兜底就回空，抽屉和册节能答的问句到
            # 这里答不到。补上跟另两条出口同一套「兜底三件套」：本地兜底 → 定位三道门
            # → 换说法，顺序一字不差地照抄。本地兜底这处原来还漏了 告警=告警，一并补上。
            fb = _试(跳过, "本地兜底", local_fallback, q, k, 告警=告警)
            if fb:
                fb.update({"events": events, "cand": len(segs), "vtop": vtop,
                           "agree": round(agree, 2)})
                return fb
            # 兜底位三道门：抽屉格 → 时间片 → 常设册节（见 _locate）
            _lo = _试(跳过, "定位兜底", _locate, q, 跳过=跳过, 嚼过=嚼过,
                      定向=定向, 告警=告警)
            if _lo:
                return _lo
            # 换说法兜底（2026-11-17 第三轮）：只认说法对照表里的整句别名，
            # 扩问自己造的候选在这一路一律不许接管——「量子力学」被塞进八段正是
            # 扩问自造候选沿着这条路进来的。口径与 _search_impl 第一处说法表同一套：
            # 只整句 + 0.90，别的一个字都不动。
            try:
                for alt in 扩问.说法备选(q, 只整句=True)[:2]:
                    _看 = re.sub(r"\s+", "", str(alt or ""))
                    if not _看 or _看 in 见过:
                        continue
                    见过.add(_看)
                    r2 = _search(alt, k=k, floor=floor, vec_k=vec_k,
                                 lex_strong=lex_strong, rerank=rerank, 跳过=跳过,
                                 告警=告警, 见过=见过, 换过=换过 + 1)
                    segs2 = (r2 or {}).get("segs") or []
                    top2 = max([float(x.get("rerank") or 0) for x in segs2] or [0])
                    if segs2 and top2 >= 0.90:
                        return {"q": q, "route": "换说法兜底", "segs": segs2[:k],
                                "via": alt, "events": events, "cand": len(segs),
                                "vtop": vtop, "top2": round(top2, 3),
                                "bottom": RERANK_FLOOR}
            except Exception as e:
                _记(跳过, "换说法兜底", "%s: %s" % (type(e).__name__, e))
            # 三件套全空：route 按实情写「安静」，别再写「重排」——上层拿 route 判空手，
            # 写着「重排」会被当成「有结果但没给」。
            return {"q": q, "route": "安静", "segs": [], "events": events,
                    "cand": len(segs), "vtop": vtop, "specific": specific,
                    "agree": round(agree, 2), "bottom": RERANK_FLOOR}
        except Exception as e:
            # 模型没装好/跑不动就老实回退到老逻辑，别让检索整条瘫掉。
            err = "%s: %s" % (type(e).__name__, e)
    else:
        err = None

    # —— 回退路径：rerank=False 或重排自己出错时，仍走原来的二选一 ——
    # 2026-12-01：这一段也是「先读库、后读向量」，跟候选池那条一样要验同一批——
    # 换名撞上时整段重读一次；第二次还不对由 同批跑 照实说一句，不抛。
    def _回退读():
        # 2026-12-03 全审：这一路原来只取字面的 segs、把它的 err 丢了。字面读库失败、语义
        # 有结果时照样标「语义+字面」，等于把「字面这一路没成」藏起来。现在两路各自的
        # 结果和失败都留下：失败记进「跳过」，route 只写真正交得出东西的那几路，缺一路
        # 在 note 里说明。两路都失败时也照实各记一条。
        res = 存储.search(q, nseg=k, ndoc=3, 告警=告警)
        segs = res.get("segs") or []
        字面错 = res.get("err")
        if 字面错:
            _记(跳过, "回退读字面", 字面错)
        top = max([float(s.get("score") or 0) for s in segs], default=0.0)
        if segs and top >= lex_strong:
            return {"q": q, "route": "字面", "segs": segs, "events": res.get("events") or []}
        r = 语义.search(q, k=vec_k, floor=floor)
        语义错 = r.get("err")
        if 语义错:
            _记(跳过, "回退读语义", 语义错)
        vsegs = r.get("segs") or []
        if vsegs:
            # 语义先捞、字面接在后面当备选；不去丢字面的结果——它可能正好是对的，只是
            # 分数低。注意这个「语义在前」只是并表的初始顺序：08:03 起这条路跟重排分支
            # 同口径，回声降权之后无条件按 rank 重排一次，最终名次看分数不看这个
            # 先后（bm25 归一到 0～2.2、余弦 0～1，量纲不打架）。
            merged = vsegs + [s for s in segs if s["anchor"] not in {v["anchor"] for v in vsegs}]
            out = {"q": q, "route": ("语义+字面" if segs else "语义"), "segs": merged,
                   "events": res.get("events") or []}
            if not segs:
                # 一路没东西也要说出来：是读失败，还是真的零候选，别都糊成「只有语义」。
                out["note"] = ("字面这一路没读成（%s），这次只有语义结果" % 字面错
                               if 字面错 else "字面这一路没有候选，这次只有语义结果")
            if 字面错:
                out["字面_err"] = 字面错
            return out
        if 语义错:
            return {"q": q, "route": "字面", "segs": segs, "events": res.get("events") or [],
                    "vec_err": 语义错}
        return {"q": q, "route": "字面", "segs": segs,
                "events": res.get("events") or []}

    out = 候选池.同批跑(_回退读, 告警)
    # 回声剔除和「今天的段降权」原来只铺在重排分支，回退这条路（rerank=False 或
    # 重排自己出错）整条漏着——「越新越像答案」的病在这儿原样存在，而且只在
    # out["rerank_err"] 留个字段，没人看得见（2026-11-17 外审）。这里补上，
    # 判据跟重排分支同一套（_回声处置，木木 2026-11-17 07:46）：带时间词豁免、
    # 只碰聊天来源、命中只降权（除非是题面复述），剔空先试本地兜底、还空才回安静。
    _segs = out.get("segs") or []
    _segs, _剔 = _回声处置(q, _segs, 跳过=跳过)
    if not _segs:
        fb = local_fallback(q, k, 告警=告警)
        if fb:
            fb["events"] = out.get("events") or []
            if err:
                fb["rerank_err"] = err
            return fb
        out["route"] = "安静"
        out["echo"] = len(_剔)
    if _segs:
        # 2026-11-17 08:00 复审：降权之后必须无条件重排一次。原来只有「两折真折了段」
        # 才 sort，回声降权（0.9→0.18）却不排，等于这条路上「只降权」根本不生效——
        # 复审桩测过：0.18 仍排在头名，全文件没有下游再按 rank 排。这里与重排分支
        # （无条件 sort）同口径。
        _segs.sort(key=lambda s: -float(s.get("rank") or s.get("score") or 0))
    out["segs"] = _segs
    if err:
        out["rerank_err"] = err
    return out


# 2026-12-01 外审：索引状态是「这一次查询」的共同上下文，不是「这个进程只查一次」。
# 第一次真查出来的那些话（含「索引过期」）存这儿；补搜／保真那一路接管时原样带上，
# 免得第二路的结果里没有首轮那句诊断。口径是「同一份库、同样一批源文件之内」：
# 只要库／戳／词表／源文件的最新时间没变，就不改口；变了（重建完成、又写了记忆页）
# 就按当前库重判——2026-12-03 全审第 2 条，原来这里按进程判一次，后面的查询一直用旧结论。
# None = 还没查过；[] = 查过了、没话；[{"步":…, "错":…}] = 要带出去的话。
_FRESH_CONTEXT = None
# 「这个结论是按哪一份库、哪一刻的源文件判出来的」——2026-12-03 全审第 2 条：原来
# _FRESH_CONTEXT 只按进程判一次，同一进程后面的查询一直复用旧结论，库重建好了、
# 源文件又改了也还说「索引过期」。缓存带上这个指纹，任何一样变了就重判；同一趟里
# 都没动，结论照旧复用（补搜／保真第二路不会丢掉首轮那句诊断）。
_FRESH_KEY = None


def _重置新鲜度上下文():
    """把「这一次查询」的索引状态清掉（测试用；生产一趟一个进程，不会走到第二趟）。"""
    global _FRESH_CONTEXT, _FRESH_KEY
    _FRESH_CONTEXT = None
    _FRESH_KEY = None


def _新鲜度指纹():
    """当前该读的库 + 索引戳 + 词表 + 进索引的源文件最新 mtime，合成一个指纹。

    四项里任何一项变了，「新不新」的结论就可能变（重建换了库／戳、改了词表口径、
    又写了记忆页）。拿它当缓存键，同一进程里后面的查询就不会一直用旧结论。
    """
    印 = [os.environ.get("DB_INDEX") or ""]
    for p in (路径.库当前(), 路径.索引戳(), 路径.词表()):
        try:
            st = os.stat(str(p))
            印.extend([os.path.normcase(os.path.abspath(str(p))),
                       st.st_size, st.st_mtime_ns])
        except OSError:
            印.append(None)
    try:
        印.append(索引新旧._newest())
    except Exception:
        印.append(None)
    return tuple(印)



# DECISION: 新鲜度那句话要带理由，不能只说「文件比戳新」 | when: 2026-11-05 | cause: 换刀过期说不出来
# DECISION: 诊断从「进程只查一次」改成「这一次查询的共同上下文」 | when: 2026-12-01 | cause: 补搜/保真接管时换了跳过表，第二路结果里丢掉首轮的「索引过期」；但状态只许记查询开始那一刻，不许随后续重建改口
def _check_index_fresh(跳过=None):
    """这一次查询只真判一次：索引过期就在回答里说一句，这次仍用旧索引。

    2026-12-01 改：判出来的话存进 _FRESH_CONTEXT，之后每一条接管的路（补搜、保真）
    都拿同一份诊断往自己的「跳过」里记一遍，第二路的结果里不会丢「索引过期」。
    缓存带 _FRESH_KEY（库／戳／词表／源文件最新 mtime）：这些都没变就沿用同一份诊断，
    变了就按当前库重判——同一进程里后面的查询不会一直拿旧结论（2026-12-03 全审第 2 条）。

    2026-11-29 改：不再自己起后台重建（原来那条是重建的第二条腿），重建统一由日审做一次
    （`run\\日审-重建.py`）；人工要立刻建带 DSH_ALLOW_REBUILD=1 才真起。检查失败的代价是跳过，
    绝不因为新鲜度把检索搞挂。
    """
    global _FRESH_CONTEXT, _FRESH_KEY
    _键 = _新鲜度指纹()
    if _FRESH_CONTEXT is None or _键 != _FRESH_KEY:
        _FRESH_CONTEXT = _判索引新鲜度()
        _FRESH_KEY = _键
    本趟 = _FRESH_CONTEXT
    if 跳过 is not None:
        for 条 in 本趟:
            # 同一条话在同一份结果里只出现一次；给的是拷贝，别让调用方改到缓存
            if not any(x.get("步") == 条["步"] and x.get("错") == 条["错"] for x in 跳过):
                跳过.append(dict(条))


def _判索引新鲜度():
    """真去比一次新鲜度，把要报的话收成一张表回来（不再直接写进某一路的跳过）。"""
    跳过 = []
    # 跑考卷/杂问闸时不许在背后重建：一边写库一边读，评出来的分数不可信。
    # 2026-11-16 复审：两个名字都认、且按「在不在环境里」判——空值也算设了（跟 自动重建() 同一口径）。
    if "DSH_NO_AUTOREBUILD" in os.environ or "DSH_NO_AUTO_REBUILD" in os.environ:
        return 跳过
    try:
        is_old, newest, ts = 索引新旧.stale()
        if not is_old:
            # 索引是新的，但旁检查（自检/代码注记）欠着——不隐身，也不挡检索（2026-11-05）。
            if getattr(索引新旧, "LAST_DEBT", ""):
                _记(跳过, "索引新鲜度",
                    "旁检查有欠账（%s）；索引本身是新的，明细见 run\\.code-hashes.log。"
                    % 索引新旧.LAST_DEBT)
            return 跳过
        _重建话 = []
        # 2026-11-29 23:20 外审点出：按「在不在环境里」判，`=0`／`=false` 也会放行，
        # 跟 索引新旧.py 那边「按值非空」的口径又不一致。两层统一成「精确等于 1」。
        放行 = os.environ.get("DSH_ALLOW_REBUILD", "").strip() == "1"
        if not 放行:
            # 2026-11-29 收掉第二条腿：重建只在日审做一次（run\日审-重建.py），
            # 检索入口从此只报「旧了」，不再自己起子进程。
            # 两条腿同时建同一个库，谁先换名谁说了算，出问题还查不出来——这正是
            # 外审问的「源头改了、派生件没跟着改」。人工要立刻建就带 DSH_ALLOW_REBUILD=1。
            why = getattr(索引新旧, "LAST_WHY", "") or "戳比文件旧"
            _记(跳过, "索引新鲜度",
                "索引过期了（%s）；重建现在只在日审做一次，这里只报不建。"
                "要立刻建就跑 `python .dsh-switchman\\run\\日审-重建.py --手跑`，"
                "或带 DSH_ALLOW_REBUILD=1 再查一次。这次先用旧索引回答。" % why)
            return 跳过
        state = 索引新旧.rebuild_in_background(告警=_重建话)
        for _话 in _重建话:
            _记(跳过, "索引新鲜度", _话)
        why = getattr(索引新旧, "LAST_WHY", "") or "戳比文件旧"
        if state == "not-authorized":
            _记(跳过, "索引新鲜度",
                "索引过期了（%s）；后台重建默认不开，要重建请显式带 "
                "DSH_ALLOW_REBUILD=1 人工跑。这次先用旧索引回答。" % why)
            return 跳过
        if state == "started":
            说 = "后台已开始自动重建（6 小时内只起一次），这次先用旧索引回答"
        elif state == "already-running":
            说 = "有一个重建正在跑，这次先用旧索引回答"
        elif state == "too-soon":
            说 = "距上次自动重建不到 6 小时，先不动，这次仍用旧索引回答"
        elif state == "disabled":
            说 = "DSH_NO_AUTO_REBUILD 设着，不自动重建，这次先用旧索引回答"
        elif state == "last-failed":
            说 = ("上次自动重建失败收场，不再自动重试（账在 sandbox-v3\\state\\自动重建.json）；"
                  "人工重建成功会自动把账记成「成」，要手动清这账就跑 "
                  "`python run\\main\\main.py 自动重建 --清`；这次先用旧索引回答")
        else:
            说 = "重建起不来，这次先用旧索引回答"
        _记(跳过, "索引新鲜度", "索引过期了（%s），%s。" % (why, 说))
    except Exception as e:
        _记(跳过, "新鲜度检查", "%s: %s" % (type(e).__name__, e))
    return 跳过


def _fresh_note(seg):
    """从格子的「现行状态（日期）」里读出它最后一次更新是几天前。"""
    import datetime
    import re as _re
    m = _re.search(r"现行状态[（(]\s*(\d{4}-\d{2}-\d{2})", seg.get("text") or "")
    if not m:
        return None
    try:
        d = datetime.date.fromisoformat(m.group(1))
    except ValueError:
        return None
    days = (datetime.date.today() - d).days
    if days <= 0:
        return None
    if days >= 7:
        return "注意：这一格最后一次更新是 %d 天前（%s），结论可能已经过时" % (days, m.group(1))
    return "这一格更新于 %s（%d 天前）" % (m.group(1), days)


# DECISION: 常设定位接在兜底位第三道门（抽屉→时间片→常设节） | when: 2026-11-02 | cause: 现场逼的
_route_cache = {}


RE_抽屉窗 = re.compile(
    r"^\s*[-·]\s*(\d{4}-\d{2}-\d{2})\s+(\d{1,2}:\d{2})\s*[-–~至]\s*(\d{1,2}:\d{2})\s*(?:→.*)?$")
RE_抽屉点 = re.compile(
    r"^\s*[-·]\s*(\d{4}-\d{2}-\d{2})\s+(\d{1,2}:\d{2})\s*(?:→.*)?$")


def _条目时间窗(正文):
    """把抽屉条目「抽屉：」那一栏的时间抠出来，回 [(起, 止)]，都是 'YYYY-MM-DD HH:MM:SS'。

    这一栏有两种写法，都得认（2026-11-18 12:44 撞出来的）：
      窗：`- 2026-11-05 16:34-17:27`
      点：`- 2026-11-01 21:00 → 木木定三条铁律并给了理由`
    点的那种起止给同一个值，调用方自己把它扩成那一刻所在的页。

    为什么盯这一栏（12:33 追 16 那道追出来的）：条目的正文是「现行状态摘要」，
    原话不在里面；但条目自己记着「这段当时是聊在哪几个时间窗」，原话就躺在这些窗里。
    交付时把这一栏丢掉了，等于连「有原话」这件事一起丢了——上层只能拿条目自己的段落时间
    去开原文窗，而那是这条条目最后一次更新的日子，永远开不到聊这件事的那天
    （16 那道：条目段落时间 11-13，原话在 11-05 16:57）。
    """
    out = []
    在栏 = False
    for ln in str(正文 or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith("抽屉"):
            在栏 = True
            continue
        if not 在栏:
            continue
        if not s.startswith(("-", "·")):
            if out:      # 这一栏结束
                break
            continue
        m = RE_抽屉窗.match(s)
        if m:
            d, a, b = m.group(1), m.group(2), m.group(3)
            起 = "%s %s:00" % (d, a.zfill(5))
            止 = "%s %s:59" % (d, b.zfill(5))
            # 2026-12-03 全审第 3 条：原来两截都拼同一个 d，跨零点的窗（23:xx-01:xx）
            # 会被拼成「结束早于开始」的空窗。结束时刻早于开始时刻时，把止折到次日。
            if b.zfill(5) < a.zfill(5):
                _次 = datetime.date.fromisoformat(d) + datetime.timedelta(days=1)
                止 = "%s %s:59" % (_次.isoformat(), b.zfill(5))
            out.append((起, 止))
            continue
        m = RE_抽屉点.match(s)
        if m:
            d, a = m.group(1), m.group(2)
            t = "%s %s:00" % (d, a.zfill(5))
            out.append((t, t))
    return out


def _抽屉原话(q, segs, 告警=None, 上限=400, 每窗=80, 取=2):
    """顺着条目的时间窗把原话段取回来，跟摘要一起交。

    木木 2026-11-18 12:41 定「两样都给」：原话常常是中间一段、前后没头没尾，摘要能给它一个框；
    但只要摘要不给原话，问「你还记得吗」就永远拿不到那段话（16 那道判对了格、
    抽屉也走了，交出来一句摘要，档只有 1）。

    为什么用词面分、不用 rerank（2026-11-18 12:43 撞出来的）：窗里 69 段过重排，
    分数全在 0.000~0.098，原话那段是 0.001——重排在「问题 vs 会话整段」这个尺度上
    是废的，跟 2026-11-02 那条笔记记的一模一样（0.001~0.015）。拿它当门槛等于一条都不交。
    改用 q 的实词（去掉虚词）× idf 的命中分：不花钱、尺度稳、说得出为什么。
    一段都没命中就一条都不交——往里塞不相干的段比不塞更坏，格定位这一跳会把下一层关掉。
    """
    if not segs:
        return []
    窗 = []
    for s in segs:
        for w in _条目时间窗(s.get("text")):
            if w not in 窗:
                窗.append(w)
    if not 窗:
        return []
    # 词用项目自己的那份：存储.build_query 是查询侧的切词＋已知词过滤（local_fallback 同一条），
    # idf 也用库里的词表，别自己另造一把秤。库不认识的词直接不算——「来者」这种噪音
    # 要是按「没见过的词最稀」算，反而会把它抬到最高。
    try:
        n, df = 存储.vocab()
        qv, qerr = 存储.build_query(q, df, n, 告警=告警)
    except Exception:
        return []
    if qerr:
        return []
    词 = [t for t in dict.fromkeys(qv or []) if len(t) >= 2 and df.get(t)]
    if not 词:
        return []
    con = 存储.connect()
    见过 = set(s.get("anchor") for s in segs)
    候选 = []
    try:
        for 起, 止 in 窗:
            if 起 == 止:
                # 点写法：那一刻落在哪一页，就把那一页整段当窗（页≈四十分钟，见 轴标 的口径）。
                row = con.execute(
                    "SELECT page_key FROM segments WHERE time >= ? AND %s "
                    "ORDER BY time LIMIT 1" % 回话.非标准测试ID的SQL(),
                    (起,)).fetchone()
                if not row or not row[0]:
                    continue
                界 = con.execute(
                    "SELECT MIN(time), MAX(time) FROM segments WHERE page_key=?",
                    (row[0],)).fetchone()
                if not 界 or not 界[0]:
                    continue
                # 2026-12-03 全审第 3 条：原来「点之后第一条」落在哪页就直接拿那页，
                # 不核这个点到底在不在页的区间里。点掉进两页之间的缝时，会拿下一页
                # 冒充「点所在页」。这里核一下：页必须真罩住这个点，罩不住就不取。
                if not (界[0] <= 起 <= 界[1]):
                    continue
                起, 止 = 界[0], 界[1]
            rows = con.execute(
                "SELECT anchor, text, sid, time, page_key, kind FROM segments "
                "WHERE time >= ? AND time <= ? AND %s ORDER BY time"
                % 回话.非标准测试ID的SQL(),
                (起, 止)).fetchall()
            本窗 = 0
            for a, t, sid, tm, pk, kd in rows:
                # 只要对话本身。压缩摘要、报错、回执、决策那些是我事后生成的东西，
                # 词面上一堆「我们/当时/记得」，会把真正那句原话挤下去
                # （2026-11-18 12:46：第一次挑出来的是那篇 7079 字的压缩摘要）。
                if kd not in ("木木", "二夏"):
                    continue
                if a in 见过 or not t or len(t) < 40:
                    continue
                见过.add(a)
                候选.append({"anchor": a, "text": t, "sid": sid, "time": tm,
                            "page_key": pk, "kind": kd})
                本窗 += 1
                # 按窗分别限流：老版本是全局 60 段，第一个窗就吃满，后面的窗一个都进不来——
                # 16 那道原话在第 4 个窗（11-05 16:57），根本没进候选，于是永远挑不中。
                if 本窗 >= 每窗 or len(候选) >= 上限:
                    break
            if len(候选) >= 上限:
                break
    finally:
        con.close()
    if not 候选:
        return []
    # 打分：命中词的 idf × 出现次数（log 压一下）。同一页里挑一段，词够稀才拎得出来；
    # 一遍全是虚词（我们、当时）的那些段自然沉下去。
    for c in 候选:
        文 = c.get("text") or ""
        分 = 0.0
        中 = []
        for w in 词:
            k = 文.count(w)
            if not k:
                continue
            中.append(w)
            分 += float(存储.idf_of(df[w], n)) * (1.0 + math.log(k))
        c["命中词"] = 中
        # 他自己的话优先一点：问「你还记得吗」，要的证据是他的原话，不是我的复述。
        if c.get("kind") == "木木":
            分 *= 1.3
        c["词面分"] = round(分, 3)
    取回 = []
    for c in sorted(候选, key=lambda x: -x["词面分"])[:取]:
        if c["词面分"] <= 0:
            continue
        c["rerank"] = 1.0
        c["score"] = 1.0
        c["抽屉原话"] = True
        取回.append(c)
    return 取回


def _路由日期(q, 嚼过=None):
    """这一问的日期范围——跟 定位.route 取日期用的是同一把尺（嚼过优先，否则 parse_time）。

    2026-12-03 全审第 2 条：缓存键必须带上它。同一句话「今天做了啥」换一天再问，
    日期不同、答案也不同；只按问句文本做键会把旧摘要端回来。
    """
    try:
        t = 嚼过.get("时间") if isinstance(嚼过, dict) else None
        if isinstance(t, dict):
            return tuple(t.get("日期") or ())
        return tuple(定位.parse_time(q)[1] or ())
    except Exception:
        return ()


def _route_answer(q, 嚼过=None, 定向=None, 跳过=None, 告警=None):
    """定位命中抽屉格 → 整条取回那一格（含现行状态与变更行）；不命中返回 None。

    空档显式化（木木 2026-11-02 定）：问题里带了日期、但那天一条记录都没有时，
    不许装作查到了，也不许沉默——要在 note 里明说「那段时间没有记录」，
    因为「真的没聊」和「聊了但我没找到」是两回事，得给不同答案。
    嚼过 = 咀嚼.嚼() 的返回：给了就把里面那份时间交给 定位.route，不再重解析。
    定向 = 咀嚼.分析() 的返回：原样递给 定位.route，它自己决定要不要调模型判格
    （2026-11-15 接的线，判据在 定位.py，这里只负责递料）。
    """
    # 2026-12-03 全审第 2 条：键带上日期范围（换一天问同一句话不能端旧摘要）；
    # 缓存里那份是底稿，出入都深拷贝——下游改字段不许污染缓存。
    键 = (str(q), _路由日期(q, 嚼过))
    if 键 in _route_cache:
        return copy.deepcopy(_route_cache[键])
    _话 = []
    rq = 定位.route(q, 嚼过=嚼过, 定向=定向, 告警=_话)
    for _句 in _话:
        _记(跳过, "抽屉定位", _句)
    if not rq.get("cells"):
        return None

    con = 存储.connect()
    segs = []
    # 为什么把 sid / time / page_key 一起取出来（木木 2026-11-15 01:52）：命中了不能只递
    # 一段文本，得能回原文看它前后是怎么说的——断章取义最要命。库里每一段都算好了
    # page_key（哪天｜哪个会话｜几点到几点），取出它就够 轴标 拆出原文窗。
    for a in rq["cells"]:
        row = con.execute(
            "SELECT text, sid, time, page_key FROM segments WHERE anchor=?", (a,)).fetchone()
        if row and row[0]:
            segs.append({"anchor": a, "text": row[0], "sid": row[1], "time": row[2],
                         "page_key": row[3], "rerank": 1.0, "score": 1.0,
                         # 2026-11-30（任务清单第 17 条）：这一路取回来的是**抽屉条目的正文**，
                         # 也就是「现行状态摘要」，不是当天那句原话。打一个键，出口才说得准
                         # 「这是摘要、没回原文核」；`_抽屉原话` 捞回来的原话带 抽屉原话=True，
                         # 不会被误标。
                         "来源": "摘要"})
    # DECISION: 抽屉格闸门只记分不拦 | when: 2026-11-02 | cause: 现场逼的
    # 白天的结论是「整格直给，但出口加一道轻量校验」，WB 建议拿 rerank 0.20 拦。
    # 实测两条路都不通：rerank 对「问题 vs 240 字整段」给 0.001~0.015（三级里同样的
    # rerank 能给 0.97，尺度完全不同），bge-small 余弦又把相关与不相关全挤在 0.44~0.53。
    # 本地两个模型都判不了「答非所问」，硬拦会把对的也拦掉——所以只留分，不拦。
    # 摘要 + 原话一起交（木木 2026-11-18 12:41 定「两样都给」）——**默认关着**。
    # 为什么关：试了两版都挑不中。重排在这批「问题 vs 半分钟对话段」上是废的（全在 0.000~0.098），
    # 换词面（idf×次数）又挑到「回声」——问句是「你还记得吗」这种元话语，语料里真答那句
    # 反而不重复这些词，挑出来的是另一段同样在说「我们当时…」的话。16 那道第一版挑到
    # 一篇 7079 字的压缩摘要，第二版挑到 11-04 的另一段，真原话（11-05 16:57）排不进去。
    # 拿错的段冒充原话，比只给摘要更坏——所以先留着机器、开关默认关，等有真信号再开。
    _原话 = []
    if segs and os.environ.get("抽屉原话", "0") == "1":
        _原话 = _抽屉原话(q, segs, 告警=告警)
    if _原话:
        segs = _原话 + segs      # 原话在前——他要的就是那段话，摘要放后面当框
    if segs:
        try:
            _sc = 打分.rerank(q, [(s.get("text") or "")[:240] for s in segs], 告警=告警)
            # gate_score 已删（2026-11-03）：记了没有任何代码路径读它。
            # 「为了以后分析」不是用途是借口——真要分析时加一行就是零成本。
            _ = _sc   # 保留这次调用：它至少能证明重排跑通了
        except Exception:
            pass
    if not segs:
        return None

    notes = []
    if _原话:
        notes.append("顺条目的「抽屉」栏时间窗取回原话 %d 段" % len(_原话))
    else:
        _窗 = []
        for s in segs:
            for w in _条目时间窗(s.get("text")):
                if w not in _窗:
                    _窗.append(w)
        if _窗:
            # 挑不出哪一句是原话（见上面那段注释），但「什么时候聊过」是条目里现成的、
            # 靠得住的证据：把时间交出去，比拿一段别的冒充原话诚实。
            notes.append("这一格记着聊过 %d 处：%s%s"
                         % (len(_窗), "、".join(w[0][5:16] for w in _窗[:4]),
                            "…" if len(_窗) > 4 else ""))
    # 格子的新鲜度（WB 2026-11-02 挑出来的：定位 38/38 测的是「选对格」，
    # 不是「格里装的东西对不对」。格子里的现行状态要是旧的、被推翻了没登记，
    # 定位照样全对、闸门照样放行，答案是错的，而回归集一点都抓不到。
    # 这里不拦，只把它多旧写在明面上——让上层知道这是「多久以前的结论」。
    _fn = next((_fresh_note(x) for x in segs if _fresh_note(x)), None)
    if _fn:
        notes.append(_fn)
    if rq.get("dates"):
        # 先工具类、找不到再杂谈（木木 2026-11-02 定的分诊顺序）：
        # 问题带了具体日期，但格子里一条那天的记录都没有，就说明这一格答不了，
        # 让给第三级去聊天流水里翻，别拿格子的现行状态糊弄过去。
        blob = "".join(s.get("text") or "" for s in segs)
        if not any((d in blob) or (d[5:] in blob) for d in rq["dates"]):
            return None
        empty = [d for d, n in (rq.get("hits") or {}).items() if n == 0]
        if empty:
            notes.append("那几天里没有记录：%s" % "、".join(sorted(empty)))
    out = {"q": q, "route": "格定位", "segs": segs, "cand": len(segs), "events": [],
           "track": rq.get("track"), "time": rq.get("time"), "note": "；".join(notes)}
    _route_cache[键] = out
    return copy.deepcopy(out)


def _sect_answer(q, 跳过=None, 嚼过=None, 定向=None, 告警=None):
    """第四级：常设四册（先判册、再判节），命中就整条取回那几节。

    DECISION: 接在兜底位、排在抽屉和时间片之后 | when: 2026-11-02 | cause: 现场逼的
    来由：闭嘴那十四句大多是「规矩类」问题（问该怎么做、问当初怎么定），
    抽屉十一格装不下它们，常设四册才是。放在兜底位是因为它最贵（两次模型调用）。

    DECISION: 判中只是提议，取回的段要过重排才算命中 | when: 2026-11-02 | cause: 现场逼的
    原来这里「小模型判中就整条取回、score 硬填 1.0」，零校验。20:3x 回归时杂问
    「我会写代码吗」被拽到「命令行里不许塞代码」上出过一次声（26 次复跑没再出，是偶发——
    偶发更要堵，因为它平时安静，出事那次会被当成真答案）。判册判节都是本地小模型给的，
    它错的时候跟对的时候一样自信。
    实测分布：真问题（换壳名字 / 重启先问什么 / 加新功能前先干什么）0.952~0.992；
    同批杂问（下雨、量子力学、煮鸡蛋、写诗、一年几个月、我会写代码吗）0.000~0.012。
    门槛复用 RERANK_FLOOR（0.30），不另造一个数——同一件事一条线。
    """
    _话 = []
    s = 定位.route_sect(q, 嚼过=嚼过, 定向=定向, 告警=_话)
    for _句 in _话:
        _记(跳过, "册节定位", _句)
    anchors = s.get("anchors") or []
    if not anchors:
        return None
    con = 存储.connect()
    segs = []
    for a in anchors:
        row = con.execute("SELECT text FROM segments WHERE anchor=?", (a,)).fetchone()
        if row and row[0]:
            segs.append({"anchor": a, "text": row[0]})
    if not segs:
        return None
    scores = 打分.rerank(q, [s2["text"] for s2 in segs], 告警=告警)
    keep = []
    for s2, sc in zip(segs, scores):
        if sc >= RERANK_FLOOR:
            s2["rerank"] = float(sc)
            s2["score"] = float(sc)
            keep.append(s2)
    if not keep:
        _记(跳过, "册节定位",
            "判到「%s / %s」但重排最高只有 %.2f，当没命中、让给下一层"
            % (s["book"], "、".join(s["sects"]), max(scores or [0.0])))
        return None
    return {"q": q, "route": "册节定位", "segs": keep, "cand": len(keep),
            "book": s["book"], "sects": s["sects"],
            "note": "按「%s / %s」取回" % (s["book"], "、".join(s["sects"]))}


def _locate(q, 跳过=None, 嚼过=None, 定向=None, 告警=None):
    """兜底位上的三道门，按便宜到贵排：抽屉格 → 时间片 → 常设册节。

    原来这两段胶水在 _search 里抄了两遍（两个出口各一份），改一处忘一处是迟早的；
    合成一个函数，出口只有一个答案：「命中就返回结果，都不中返回 None」。
    """
    if os.environ.get("ROUTE_ON", "1") == "0":
        return None
    try:
        r = _route_answer(q, 嚼过=嚼过, 定向=定向, 跳过=跳过, 告警=告警)
        if r:
            return r
    except Exception as e:
        _记(跳过, "抽屉定位", "%s: %s" % (type(e).__name__, e))
    try:
        p = 时间片.piece(q, 嚼过=嚼过)
        for _话 in ((p.get("warn") if isinstance(p, dict) else None) or []):
            _记(跳过, "时间片定位", _话)
        if isinstance(p, dict):
            # 同一句话已经以「跳过」条目报出去了，别让它在同一份输出里再出现一次
            # （--json 会同时带上结果里的 warn 和跳过表，复审实测重复）。
            p.pop("warn", None)
            # 和优先位（_search_impl 的 _pre 那条）同一个口径（2026-11-17 复审）：
            # 时间片从这里回来时也要带来源标记，否则 _search_impl 的挑段闸认不出它，
            # 换条路照旧去原页挑段，把时间片的拒答顶掉。
            p["来源"] = "时间片"
        if p:
            return p
    except Exception as e:
        _记(跳过, "时间片定位", "%s: %s" % (type(e).__name__, e))
    if os.environ.get("SECT_ON", "1") != "0":
        try:
            r = _sect_answer(q, 跳过=跳过, 嚼过=嚼过, 定向=定向, 告警=告警)
            if r:
                return r
        except Exception as e:
            _记(跳过, "册节定位", "%s: %s" % (type(e).__name__, e))
    return None


def _search_impl(q, k=8, floor=VEC_FLOOR, vec_k=30, lex_strong=LEX_STRONG, rerank=RERANK_ON,
                 跳过=None, 嚼过=None, 告警=None, 原问=None):
    """检索主体：跑 _search，再把登记表里被推翻的旧段从返回结果里滤掉。

    来由：库里同时躺着「稳定层七十七段」和「七十八段」，旧的那段照样会被检索捡起来、
    当答案递出去。过滤只动返回的 segs（外加一条 superseded 记账），门槛、排序、分段
    逻辑一概不碰；登记表坏了就当没推翻，绝不让检索因为一张表瘫掉（幂等，滤两次一样）。
    """
    _check_index_fresh(跳过=跳过)
    # 进门闸（2026-11-17 木木定）：不是问「我的记录」的，进都不进来——一个候选都不捞、
    # 一次外呼都不发。route 用「不是记忆问题」而不是「安静」：安静是「查了没有」，
    # 这是「这句根本没在问我」，两件事上层要能分开。
    # 但索引不可用（空/坏）时不判：首次建库、索引损坏、换库那一次，所有问题都会被答成
    # 「不是记忆问题」，而重建触发点永远到不了（2026-11-17 复审）。所以先让
    # _check_index_fresh 跑、确认库里真有段，才允许判。
    try:
        # 以 segments 实数为准（2026-11-17 复审）：coverage 的 n_segments 是建库时写死的
        # 自述，清了段、半截恢复、拷库之后会跟表对不上，拿它当守卫等于把空库当真库。
        _有库 = 存储.段数() > 0
    except Exception:
        _有库 = False        # 库读不出来就当不可用，先不判（fail-open）
    if _有库 and not _是记忆问(原问 if 原问 is not None else q, 告警=告警, 跳过=跳过):
        return {"q": q, "route": "不是记忆问题", "segs": [], "cand": 0, "events": [],
                "note": "这句不像在问我的记录：库里认不出里面的词，语义也对不上，"
                        "又没有「你说过/当时/上次/记得」这类指向，所以没检索。"
                        "真是在问我的话，补一句大概是哪件事、哪段时间。"}
    # 定位层（2026-11-02）：先判「问的是哪一格」，命中就整条取回那一格的内容。
    # 为什么放在最前面：把一千六百段缩到一格，比从全库捞段准得多——实测定位 38/38、
    # 杂问 20/20 全拒。命中才接管；不命中（或关了 ROUTE_ON）就走原来那条三层。
    # 计数类问题（「几次 / 哪几次 / 最近一次」）不许片段化：整条取回那一格，
    # 并把变更行条数报出来，回答只能用这个数（智谱 评审3:17，木木 2026-11-02 让照做）。
    try:
        if 计数问.is_count(q):
            r = 计数问.answer(q, 告警=告警)
            if r.get("segs") or r.get("alarm"):
                return r
            _记(跳过, "计数问", "计数问句没找准格子，退回普通检索（数要另核）")
    except Exception as e:
        _记(跳过, "计数分诊", "%s: %s" % (type(e).__name__, e))
    # 咀嚼接进门槛（木木 2026-11-15 03:0x 定）：进门先嚼一次、再分析，把「归谁」递给
    # 定位层当**先验提示**。嚼和分析都是纯规则、不查库、不调模型；判据一个字都不在这儿，
    # 这里只负责递料。
    #
    # 2026-11-18 11:20 改口径：原来的写法是「定位.route 拿到非空且不含「认格」的定向就不调
    # 模型判格，省掉那通外呼」——那条省法已撤（木木 11:05 判「这是定位的问题」，WB 11:15
    # 复审第一条）。现在「归谁」不再有权关掉抽屉这一门，外呼改成由 认格上限（11-19 改 60 秒）兜底，
    # 超时记「没问到」。省外呼的正路换成了「本地先筛候选格」，那一层还没做。
    # 实测外呼抖动照旧是 2.0s / 4.1s / 43.4s / 107.0s / 127.0s，抖得没法当常数。
    # 保护：嚼/分析抛异常、或回来的形状不对，就当没有（传 None）走老路——这一层坏了
    # 不许把整趟检索带塌，异常照旧记进「跳过」。
    _嚼话 = []
    定向 = None
    if not isinstance(嚼过, dict):
        嚼过 = None
        try:
            # 两步拆解（木木 2026-11-17 06:05–06:09 讲透的口径）：
            #   第一遍是「我」在会话里嚼——哪件事、我想到什么、缺哪一块、往哪儿核，
            #   交进来的就是嚼过以后那一步的问法；第二遍才轮到插件这一层（规则＋分词器）。
            # 所以这根线上**不拿规则机去切他的原话**：拆问 那一版按标点把口语切碎，
            # 正是他否掉的用法（等于替他把话先加工一遍），2026-11-17 06:12 从链上摘掉；
            # 文件留着，链上不再有人调。
            _嚼 = 咀嚼.嚼(q, 告警=_嚼话)
            if isinstance(_嚼, dict):
                嚼过 = _嚼
            else:
                _嚼话.append("嚼出来的不是一份表（%s），这一趟按没有嚼过走"
                             % type(_嚼).__name__)
        except Exception as e:
            _嚼话.append("嚼失败（%s: %s），这一趟按没有嚼过走" % (type(e).__name__, e))
    if 嚼过 is not None:
        try:
            _定 = 咀嚼.分析(嚼过)
            if isinstance(_定, dict) and isinstance(_定.get("归谁"), list):
                定向 = _定
            else:
                _嚼话.append("分析的返回不是「归谁」那张表（%s），这一趟按没有定向走"
                             % type(_定).__name__)
        except Exception as e:
            _嚼话.append("分析失败（%s: %s），这一趟按没有定向走" % (type(e).__name__, e))
    for _话 in _嚼话:
        _记(跳过, "咀嚼", _话)
    # 三层串联（2026-11-15 木木定）：抽屉 → 轴/时间 → 全量。
    # 原来是并列跑的：时间片排在抽屉前面，句子里带个时间词就能越过抽屉直接接管。
    # 现在时间词不再是越过抽屉的直通路——抽屉先说话，抽屉不命中才轮到时间片，
    # 两个都不中才去全量检索。
    #
    # 未来题在这里只挂标签（木木 2026-11-15 01:53）：「明天/16号」翻成往回窗口那件事
    # 归 时间片（它照现成的日子筛跑），这儿负责把标签和一句人话挂到结果上——
    # 否则「往后的事」会被读成「库里没落上记录」。
    _未来词, _未来窗, _未来说明 = 时间词.反查窗(q)
    res = None
    # 说法对照表（2026-11-17，木木定的两栏表）：问句里那个叫法跟他当时说的不是一套词时，
    # 这一步就能把它叫回来。只放「别叫法」那一类（整句两个名字），且必须重排 ≥0.90——
    # 表里每行都逐字核过，实测换出来的那一句是 0.95–0.998，普通重排的区间在 0.30–0.70。
    # 为什么抢在抽屉前头：抽屉那一层要外呼模型认格，实测抖动 2s / 43s / 107s / 196s，
    # 五条空手里有一条光等它就超过了考卷给这一层的 60 秒，整条被判「没进门」。
    _说法试过 = set()      # 两处说法表共用：同一句不许在第二处再搜一遍（2026-11-17 外审）
    if os.environ.get("ROUTE_ON", "1") != "0":
        for _alt in 扩问.说法备选(q, 只整句=True)[:2]:
            _说法试过.add(_alt)
            try:
                _r2 = _search(_alt, k=k, floor=floor, vec_k=vec_k, lex_strong=lex_strong,
                              rerank=rerank, 跳过=跳过, 告警=告警)
                _segs2 = (_r2 or {}).get("segs") or []
                _top2 = max([float(x.get("rerank") or 0) for x in _segs2] or [0])
                if _segs2 and _top2 >= 0.90:
                    res = {"q": q, "route": "换说法兜底", "segs": _segs2[:k], "via": _alt,
                           "cand": len(_segs2), "top2": round(_top2, 3),
                           "bottom": RERANK_FLOOR}
                    _记(跳过, "说法对照表", "换成「%s」先搜（重排 %.2f）" % (_alt, _top2))
                    break
            except Exception as e:
                _记(跳过, "说法对照表", "%s: %s" % (type(e).__name__, e))
    # ROUTE_ON=0 是「这一套全关」的闸，原来只挡在 _locate 门口；抽屉被提到最前面以后
    # 这道闸得在这儿也挡一次，不然关掉它的人还是会先被抽屉接走（尺四那条「一个口进」的
    # 意思是开关也只许有一个意思）。
    if not res and os.environ.get("ROUTE_ON", "1") != "0":
        try:
            res = _route_answer(q, 嚼过=嚼过, 定向=定向, 跳过=跳过, 告警=告警)
        except Exception as e:
            _记(跳过, "抽屉定位", "%s: %s" % (type(e).__name__, e))
    if not res:
        # 第三层优先位（2026-11-05，木木定的「先给时间轴」）：泛问「那段时间聊了什么」、
        # 说的那天不在库里、只有名字没日期——这些都不该由普通检索先拿四段顶上。
        # 四段是拿一段冒充那段时间的答案，用户看到的却是「找到了」，比闭嘴更坏。
        # 只收「不该给段」的出口（segs_ok=False），要吐段的照样交回普通检索，两边不抢。
        _pre = None
        try:
            _pre话 = []
            _pre = 时间片.piece(q, segs_ok=False, 嚼过=嚼过, 告警=_pre话)
            for _话 in _pre话:
                _记(跳过, "时间片定位", _话)
            if isinstance(_pre, dict):
                _pre.pop("warn", None)      # 同一句已在「跳过」里，别让 --json 输出重复一遍
        except Exception as e:
            _记(跳过, "第三层优先位", "%s: %s" % (type(e).__name__, e))
        # AXIS_LANE 闸关时 _pre["axis_segs"] 恒为空表（axis.window 开头就返 []），
        # 所以这条 or 的后半句现在不起作用，只剩「不该给段」那一半在管。
        # 留着不删：闸开回来时，轴车道的结果要靠它才能接管。
        if _pre and (not _pre.get("segs") or _pre.get("axis_segs")):
            # 来源标记（2026-11-17 外审）：这一份是时间片在说话，而且是在说「不该给段」——
            # 它不是检索空手。挑段兜底只该兜「真没命中」，看到这个标记就不许从原页抄段回来
            # （否则时间片的拒答被顶掉，route 改「挑段」、note 还谎称「三层都没命中」）。
            _pre["来源"] = "时间片"
            res = _pre
    # ROUTE_ON=0 是「这一套全关」的闸：说法对照表共两处，第一处（整句别名）已经挂了，
    # 第二处原来漏着——关了闸的人照样会对备选句各跑一次带重排的全量检索（2026-11-17 外审）。
    # 同一个闸、同一个意思，别新造开关。
    if not res and os.environ.get("ROUTE_ON", "1") != "0":
        # 说法对照表（2026-11-17）：抽屉和时间片都没认下这一问时，先看一眼问句里那个叫法
        # 跟他当时说的**是不是一套词**。表里每一行都是逐字核过的「他说的／我起的」，
        # 换出来的那一句实测重排 0.95–0.998（同一个问题不换说法时常常连段都捞不回来）。
        # 为什么放在全量检索前头：这五条空手实测走的是「重排凑几段不相干的」那条路，
        # 根本到不了兜底；排在兜底就等于没接。门槛 0.90 是表这一路自己的线——
        # 普通重排的分数区间在 0.30–0.70，撞到 0.90 的只有这种整句说法。
        for alt in 扩问.说法备选(q)[:2]:
            if alt in _说法试过:
                # 整句备选是这一处的子集，第一处已经拿同一句搜过；不重复搜、也不往后补位
                continue
            try:
                r2 = _search(alt, k=k, floor=floor, vec_k=vec_k, lex_strong=lex_strong,
                             rerank=rerank, 跳过=跳过, 告警=告警)
                segs2 = (r2 or {}).get("segs") or []
                top2 = max([float(x.get("rerank") or 0) for x in segs2] or [0])
                if segs2 and top2 >= 0.90:
                    res = {"q": q, "route": "换说法兜底", "segs": segs2[:k], "via": alt,
                           "cand": len(segs2), "top2": round(top2, 3),
                           "bottom": RERANK_FLOOR}
                    _记(跳过, "说法对照表", "换成「%s」再搜（重排 %.2f）" % (alt, top2))
                    break
            except Exception as e:
                _记(跳过, "说法对照表", "%s: %s" % (type(e).__name__, e))
    _带了数字 = False
    if not res:
        # 未来题把「原句 + 数字形」一起递进去（木木 2026-11-15 01:53）：他说「我 16 号
        # 那个会」，原文里写的大概就是「16 号」这三个字——只拿「开会」去查，那一段就漏了。
        _查句 = q
        if _未来词:
            _数字 = 时间词.数字日期(q)
            if _数字:
                _查句 = q + " " + " ".join(_数字)
                _带了数字 = True
        res = _search(_查句, k=k, floor=floor, vec_k=vec_k, lex_strong=lex_strong, rerank=rerank,
                      跳过=跳过, 嚼过=嚼过, 定向=定向, 告警=告警)
    # 推翻登记表那道过滤挪到「带邻段」之后（2026-11-17 外审，见下面）：先滤再拼邻居，
    # 改口之前的老说法会以邻居身份原样回来，等于没滤。
    # 未来题的标签和那句话（2026-11-15 木木 01:53）：不许把「往后的事」糊成「库里没落上
    # 记录」，也不许把以前讲过的段当成对那一天的答案——段照给，话要说清它是什么。
    if isinstance(res, dict) and _未来词:
        res.setdefault("future", _未来词)
        res.setdefault("future_why", _未来说明)
        _数字话 = "，数字形也一起拿去查了" if _带了数字 else ""
        _未来话 = ("这句问的是往后的日子（「%s」）——这话只可能是这几天说的，所以我按 %s 到 %s"
                   "往回翻%s。下面这些（要是有）是你当时怎么讲的，"
                   "不是对那天的回答。" % (_未来词, _未来窗[-1], _未来窗[0], _数字话))
        res["note"] = ((res.get("note") or "") + "；" + _未来话) if res.get("note") else _未来话
    # 2026-11-30 17:03 木木纠正：这里原来加过一栏「问句堆」单独排序，撤了——检索不许替我
    # 判「问句比答句重要」，那是我的判断。它只负责把捞到的东西全摊出来、每条标明谁说的
    # （kind 一直在），我自己决定追哪条。判断权不许外包给打分。
    # 取回层带邻段（2026-11-05）：并段撤掉之后，「一问一答」靠这里补——命中第 N 段就把
    # 上下各两段（N±2，2026-11-30 从 ±1 改成 ±2：小事件夹在一堆短段里，±1 看不出它为什么
    # 被捞出来）一起带上。索引里只装内容、查询本身不进库，所以不会再出现「问句答案自匹配」。
    if isinstance(res, dict) and res.get("segs") and not res.get("axis_lane") \
            and os.environ.get("NEIGH", "1") != "0":
        try:
            res["segs"] = 存储.with_neighbors(res["segs"])
        except Exception as e:
            _记(跳过, "带邻段", "%s: %s" % (type(e).__name__, e))
    # 推翻登记（2026-11-17 外审）：位置与群聊闸并列——并进结果的段（含刚补回来的邻居）
    # 都要过这一道。原来它排在「带邻段」前面，邻居不过登记表，改口之后旧说法几乎总以
    # 邻居身份回来，和新说法一起被当成现在的记忆讲出去。
    # 顺序：先带邻段 → 再推翻 → 再群聊（两道闸都作用于最终结果集，邻居也要被滤）。
    if isinstance(res, dict):
        res = _drop_superseded(res, 跳过=跳过)
    # 群聊默认拒收（2026-11-04）。入库端已经有闸（来源.gate），这里出口再拦一道：
    # 别人接进来的库、历史库可能没走过那道闸，而出库这一下判错更贵——
    # 把别人的话当成本人的记忆讲出去，比少一条严重得多。
    if isinstance(res, dict) and res.get("segs"):
        try:
            if not 来源.allow_group():
                kept, dropped = 来源.filter_segs(res["segs"])
                for _话 in (getattr(kept, "warn", None) or []):
                    _记(跳过, "来源过滤", _话)
                if dropped:
                    res["segs"] = kept
                    res["group_dropped"] = [str(s.get("sid") or "") for s in dropped][:10]
        except Exception as e:
            _记(跳过, "来源过滤", "%s: %s" % (type(e).__name__, e))
    # 坐标露出来（2026-11-07）：命中轴段时把「哪天｜哪个会话（页号）｜几点到几点」
    # 挂到结果上。不改表结构，从轴行段头解析；将来跳原文页就用这把键。
    if isinstance(res, dict) and res.get("segs"):
        try:
            轴标.tag(res["segs"])
        except Exception as e:
            _记(跳过, "轴坐标解析", "%s: %s" % (type(e).__name__, e))
    # C 第 3、4 步接线（2026-11-16）：三层都空手以后，回原页里按关键词机械挑一小段。
    # 位置在这儿是有意的——挑段挂的是**原页原文**，不是库里的段，所以上面那些按段做的
    # 事（带邻段、群聊闸、推翻登记、轴坐标）一概不套它，免得拿库里的规矩去卡一份页。
    # 前面任何一层命中，这里一个字都不动。
    #
    # 2026-11-17 外审：上面那几条按段做的闸把段滤空以后，这里会按关键词把同一批旧原文／
    # 群聊原文从原页抄回来，等于绕过了闸；note 还写「三层都没命中」，事实是命中了被拦空。
    # 所以命中了但被拦空的，不挑；note 按真实原因写。
    if isinstance(res, dict) and not res.get("segs") and not res.get("future") \
            and res.get("route") != "未来":
        _拦 = None
        _sup = res.get("superseded")
        if isinstance(_sup, dict) and _sup.get("alarm"):
            _拦 = "命中了但被推翻登记挡住（%s），没去原页挑段" % _sup["alarm"]
        elif res.get("group_dropped"):
            # 顺序按「真正把结果滤空的是谁」排（2026-11-17 复审）：群聊闸排在推翻之后，
            # 轴段被群聊滤空时来源可能还挂着时间片的标记——这时真原因是群聊，别让时间片抢。
            _拦 = "命中了但被群聊闸挡下，没去原页挑段"
        elif res.get("来源") == "时间片":
            # 时间片的拒答也是「在说话」，不是空手：note 按真实原因写，别写成
            # 「抽屉、轴、全量三层都没命中」——那三层里时间片明明答了，只是答的是「不该给」。
            _拦 = ("时间片已经说了这一问不该给段（%s），不是三层都没命中，没去原页挑段"
                   % (res.get("route") or "时间片"))
        if _拦:
            res["note"] = ((res.get("note") or "") + "；" + _拦) if res.get("note") else _拦
        else:
            _挑 = None
            try:
                _挑 = _挑段兜底(q, 跳过=跳过)
            except Exception as e:
                _记(跳过, "挑段兜底", "%s: %s" % (type(e).__name__, e))
            if _挑:
                # 挑段出口的两道闸（来源/推翻指纹）也可能把挑到的段全滤光（2026-11-17）。
                # 滤光时不能挂空 segs 还写 route=挑段：上层拿 route 判空手，那就成了
                # 「挑到了段」的假信号。按空手走，note 照写，并带上被拦的原因。
                if _挑["segs"]:
                    res["segs"] = _挑["segs"]
                    # 2026-11-17 外审：原来用 `or "挑段"`，route 已经写着「字面/安静」就不改，
                    # 上层拿 route 判空手，于是「挑到了段」被当成「空手」。真挑到就置「挑段」，
                    # 原来那个 route 挪进 route_before 留着，别丢信息。
                    res["route_before"] = res.get("route")
                    res["route"] = "挑段"
                    res["挑段"] = {"天": _挑["天"], "共": _挑["共"], "看过": _挑["看过"],
                                   "词": _挑["词"]}
                else:
                    # 挑到了、但全被出口闸拦下：按空手走，但把「哪一天、看过几页」留下，
                    # 否则重审只会回「得先知道是哪一天」，跟 note 自相矛盾（2026-11-17 复审）。
                    res["dates"] = res.get("dates") or [_挑["天"]]
                    res["看过"] = _挑["看过"]
                    if _挑.get("丢旧"):
                        # 都是被推翻的旧说法：让 _explain_empty 说成 filtered_superseded，
                        # 别再写「库里没有落上的段」——那是另一回事。
                        res["superseded"] = {"n_dropped": _挑["丢旧"], "n": _挑["丢旧"],
                                             "drop": [], "new": [], "from": "挑段指纹"}
                    elif _挑.get("丢群"):
                        res["group_dropped"] = _挑.get("丢群sid") or []
                res["note"] = ((res.get("note") or "") + "；" + _挑["note"]) if res.get("note") \
                    else _挑["note"]
    # 空结果带原因码（2026-11-04）：静默返回空，等于让「没入库」冒充「没记过」。
    # 未来题不套这句（2026-11-15）：它问的那天本来就不可能落在轴上，再补一句
    # 「库里没有落上的段」就是自相矛盾——那句人话上面已经说清了。
    if isinstance(res, dict) and not res.get("segs") \
            and not res.get("future") and res.get("route") != "未来":
        res["empty"] = _explain_empty(q, res)
        # C 第 5 条（2026-11-16 接上）：空手不许只回一句「没有」——先要线索、要翻再先报钱。
        res["重审"] = 重审(q, res)
    return res


def 检查阈值(表=None):
    """阈值越界当场抛，不许悄悄跑（V2 hybrid._check_thresholds 的那道闸，2026-11-16 搬进册）。

    量程不一刀切：LEX_STRONG 量的是 db 的 bm25 分，V2 给的是 0～2.2（真题实测 0.486～1.48，
    分会超 1）；其余几把尺量的是相似度／重排分，0～1。负值等于把闸拆了，超过上界等于永远
    闭嘴——两头都不是「更宽/更严」，是这道门坏了。表 不给就查本模块现在这组；给了就查给的那组
    （造错自检用它）。
    """
    量程 = {"LEX_STRONG": (0.0, 2.2)}
    值 = {
        "VEC_FLOOR": VEC_FLOOR,
        "LEX_STRONG": LEX_STRONG,
        "RERANK_FLOOR": RERANK_FLOOR,
        "EXPAND_FLOOR": EXPAND_FLOOR,
        "VEC_LINE": VEC_LINE,
        "CONFIDENT": CONFIDENT,
        "GATE_AGREE": GATE_AGREE,
    }
    if 表:
        值.update({str(k): v for k, v in dict(表).items()})
    for 名, v in 值.items():
        下, 上 = 量程.get(名, (0.0, 1.0))
        if not isinstance(v, (int, float)) or not (下 <= float(v) <= 上):
            raise ValueError("%s = %r：阈值必须在 %s～%s，越界等于没闸" % (名, v, 下, 上))


_前文指代 = ("之前那回", "那次", "那回", "上次", "那天")


def _前文查询(q, 前文):
    """仅给有指代且没有本轮明确时间的问题附前文日期；不替用户认定是哪件事。"""
    if not isinstance(前文, dict) or not any(w in (q or "") for w in _前文指代):
        return q, None
    # 上次在parse_time里只有“最近”的标签，没有具体日期；剥去指代再判本轮时间。
    余 = q or ""
    for w in _前文指代:
        余 = 余.replace(w, "")
    if _话里有时间(余):
        return q, None
    try:
        日 = datetime.date.fromisoformat(str(前文.get("日") or "")).isoformat()
    except (TypeError, ValueError):
        return q, None
    查询 = 日 + " " + q
    return 查询, {"日": 日, "原话": str(前文.get("原话") or ""),
                  "拍": str(前文.get("拍") or ""), "壳": str(前文.get("壳") or ""),
                  "查询": 查询, "说明": "继承本会话前文日期作为候选线索，尚未确认是同一次事件"}


# ── 暂存箱分流闸（木木 2026-11-30 定）─────────────────────────────────────
# 只干一件事：不让「时间轴」那条路和暂存箱里的半成品语料打件。
#   · 走时间轴那一问（含时间片/时间定位/轴窗）：出口只给轴窗口，箱里的段一概拦下；
#   · 走全量那一问：箱里可以并进候选，但每条标来源「暂存箱·未并库」，证据级最多线索；
#   · 同锚点在主库和箱里都有：正文取主库那版，箱里那条不参与比拼（同锚去重在
#     存储.search 并箱那一处做，这里只兜一道结果级保险）。
# 范围只有检索出口这一处；抽屉坐标、原文页两层一个字不碰。
_时间路线 = frozenset(("时间轴", "时间片", "时间定位", "待确认", "含糊", "待补"))


def _是时间路(res):
    """这一份结果是不是「时间轴那条路」给的。"""
    if not isinstance(res, dict):
        return False
    if res.get("axis_lane") or res.get("axis_segs") or res.get("来源") == "时间片":
        return True
    return str(res.get("route") or "") in _时间路线


def _加话(res, 话):
    res["note"] = ((res.get("note") or "") + "；" + 话) if res.get("note") else 话


def _分流闸(res, 跳过=None):
    """检索出口唯一一道「暂存箱能不能出这一趟」的闸。

    它只判三样：这一问走的是不是时间轴那条路、箱里的段标什么来源、同锚时谁说话。
    分数、门槛、排序、召回一个都不动。
    """
    if not isinstance(res, dict):
        return res
    segs = list(res.get("segs") or [])
    if not segs:
        return res
    _旧 = len(segs)
    # 结果级同锚保险：同一锚点主库那版也在这一份里，正文一律取主库，箱里那条让开。
    _主锚 = {s.get("anchor") for s in segs if not s.get("staged")}
    _同锚 = [s for s in segs if s.get("staged") and s.get("anchor") in _主锚]
    if _同锚:
        segs = [s for s in segs if not (s.get("staged") and s.get("anchor") in _主锚)]
        res["暂存箱同锚让主库"] = len(_同锚)
        _记(跳过, "暂存箱", "同锚 %d 段取主库那版，箱里那条没参与正文比拼" % len(_同锚))
    _箱 = [s for s in segs if s.get("staged")]
    if _箱 and _是时间路(res):
        segs = [s for s in segs if not s.get("staged")]
        res["暂存箱拦下"] = len(_箱)
        _加话(res, "暂存箱里 %d 段还没并库；这一问走时间轴，只给轴窗口，"
                   "半成品不拿来顶原文" % len(_箱))
        _记(跳过, "暂存箱", "时间轴这一问拦下箱里 %d 段（还没并库）" % len(_箱))
    elif _箱:
        for s in _箱:
            s["来源"] = "暂存箱·未并库"
        _名单 = "、".join("%s（%s）" % (s.get("anchor") or "?", s.get("time") or "时间未记")
                          for s in _箱[:3])
        res["暂存箱"] = len(_箱)
        _加话(res, "%d 段来自暂存箱、还没并库，只算线索、不当原文：%s%s"
                   % (len(_箱), _名单, "等" if len(_箱) > 3 else ""))
    if _同锚 and not _箱:
        _加话(res, "同锚 %d 段已按主库那版算，箱里那条没参与" % len(_同锚))
    if len(segs) != _旧:
        res["segs"] = segs
    return res


def search(q, k=8, floor=VEC_FLOOR, vec_k=30, lex_strong=LEX_STRONG, rerank=RERANK_ON,
           响铃=None, 嚼过=None, 告警=None, 前文=None):
    """对外入口（2026-11-08 加响铃，2026-11-13 搬进册）：先照旧跑 _search_impl，再喊排异库。

    为什么要响铃：排异库里那些「写进去又被拒」的轴可以参与检索，但每命中一次
    都得喊一声——木木 2026-11-08 21:37：「它参与检索，但是……你每一次检索
    你都得给我报一次错。」不喊就等于让被拒的轴悄悄冒充主池里的正经记忆。

    四条硬规矩全落在这层壳里，_search_impl 里一个字不动：
      一、报错不等于抛异常——壳里出了什么事都只喊一行，res 原样返回；
      二、按命中次数计——一条轴被三次查询命中就喊三声，壳不做去重；
      三、每声三样齐（来自排异库 / 还没正经处理 / 要塞进骨骼），带哪天哪段和拒绝码；
      四、停报只有一种——那条轴标了已入骨才不响，不是「报过一次就停」。

    2026-11-13 搬进册：册里不许 import 工地根上的 鸣铃.py，响铃改成调用方传进来的可调用
    （签名同 鸣铃.rings(q, res)）：有就调，出错记一条进「跳过」，没传就跳过（生产那条注入
    不走这一层，只有 quiz 和 check-layer1 两个量具调它）。原来打到 stderr 的话全部改成
    带回来：`res["跳过"]` 是 [{"步": …, "错": …}, …]，文案一字未改。
    """
    跳过 = []
    告警 = 告警 if 告警 is not None else []
    检查阈值()   # 2026-11-16：阈值被配成没闸就别往下跑，当场抛（V2 那道闸搬回来）
    # 嚼好的那份上带着切词层的诊断；同一趟里同一句只留一次，最后并进「跳过」。
    # 2026-11-13 复审：嚼过 多半是 附表 回出来的 plain dict（warn 在键里，不在属性上），
    # 只认 getattr 会永远读空——两种形状都认，别让「词表读不到」在这一层静默丢掉。
    if isinstance(嚼过, dict):
        _嚼告警 = 嚼过.get("warn") or ()
    else:
        _嚼告警 = getattr(嚼过, "warn", None) or ()
    for _话 in _嚼告警:
        if _话 not in 告警:
            告警.append(_话)
    查询, 锚 = _前文查询(q, 前文) if 前文 is not None else (q, None)
    if 锚 is None:
        # 老路参数、查询、返回形状保持原样。
        res = _search_impl(q, k=k, floor=floor, vec_k=vec_k, lex_strong=lex_strong, rerank=rerank,
                           跳过=跳过, 嚼过=嚼过, 告警=告警)
    else:
        # 明确日期仍走原有时间窗；进门闸看原问，旧嚼过不能盖掉刚附上的日期。
        res = _search_impl(查询, k=k, floor=floor, vec_k=vec_k, lex_strong=lex_strong, rerank=rerank,
                           跳过=跳过, 嚼过=None, 告警=告警, 原问=q)
        if isinstance(res, dict):
            res["q"] = q
            res["继承锚"] = 锚
            话 = "前文%s提到%s，本次只按该日期找候选，未确认是哪次" % (锚["拍"] or "未记时刻", 锚["日"])
            res["note"] = (str(res.get("note") or "") + "；" + 话).strip("；")
    if 响铃 is not None:
        try:
            响铃(q, res)
        except Exception as e:          # noqa: BLE001 —— 响铃坏了不许把检索带崩
            _记(跳过, "响铃", "%s: %s" % (type(e).__name__, e))
    if isinstance(res, dict):
        for _话 in 告警:
            # 已经以别的步骤名报过的同一条就不再重复报（同一份输出里只出现一次）
            if not any(str(x.get("错")) == str(_话) for x in 跳过):
                _记(跳过, "切词", _话)
        # 2026-11-30 分流闸：时间轴这一问不带箱里的半成品，全量这一问带但只算线索。
        # 原来在这儿现判「有几段 staged、拼一句 note」，现在收进 _分流闸 一处。
        res = _分流闸(res, 跳过=跳过)
        res["跳过"] = 跳过
    if isinstance(res, dict):
        res["证据"] = 回话.证据(res)
    return res


def _human_date(s):
    """2026-10-30 → 2026年10月30日。认不出就原样返回，不抛。"""
    p = str(s or "?").split("-")
    if len(p) == 3 and all(x.isdigit() for x in p):
        return "%s年%s月%s日" % (p[0], int(p[1]), int(p[2]))
    return str(s or "?")


# DECISION: 空结果的话术不再拿「上周/上次/当时」裸子串判覆盖外：先用时间词解出日期，
#   确认整段早于 cover_min 才说 out_of_coverage | when: 2026-11-17 | cause: 木木
#   2026-11-17 07:46 当场点头。旧版把「上周我们聊了啥」答成「那些更早的会话没写进
#   记忆库」——上周明明在覆盖里，那句话是断言、不是事实。
def _早于覆盖(q, cov):
    """题面说的是不是**整段都在**覆盖起点之前——只有这时才敢说「那之前的没写进来」。

    2026-11-17 07:46 木木点头改的（原来那版是 _BACK_WORDS 裸子串）：
    「上周」「上次」「当时」一出现就判 out_of_coverage，于是跟人讲「那些更早的会话
    没写进记忆库」——可「上周」明明在覆盖里，那是断言、不是事实。
    现在交给时间词：
      · 解不出具体日期（「当时」「上次」这种只说意图、说不出哪天）→ 不当覆盖外；
      · 解得出、但**有任何一天**落在覆盖内 → 也不当覆盖外（那一段可能半截在库里，
        断言「没写进来」就是瞎说）；
      · 只有解出来的日子全部早于 cover_min，才算真超出。
    """
    lo = str((cov or {}).get("cover_min") or "")[:10]
    if not lo:
        return False
    try:
        _标, _日们 = 时间词.parse_time(q or "")
    except Exception:
        return False
    if not _日们:
        return False
    try:
        return max(str(d)[:10] for d in _日们) < lo
    except Exception:
        return False


def _挑段兜底(q, 跳过=None):
    """C 第 3、4 步（2026-11-16 接上）：三层都空手时，回原页里按关键词机械挑一小段。

    四步链的第 3 步是「不许整篇翻原文，先用关键词＋当天时间窗挑出一小段」，第 4 步是
    「只爬挑出来的那一段」。这两步原来只有料（查看.挑段），没有接线：三层都没命中时，
    全量检索空手回来，只能说「库里没有」——而那件事可能就在原文页里躺着。
    这里补上兜底，规矩三条：
      一、只在抽屉、时间片、全量都空手时才出声——它兜底，不抢前面任何一层的活；
      二、词只从问句里机械取（切词切出来的 + 生僻字词典认得的），不扩写、不猜同义；
      三、天从问句里的时间词认（「昨天」「11月16号」），认不出就看今天；那一天没有页
         就老实回 None，不往前后乱翻（乱翻等于全库翻原文，正是第 3 步要禁的那件事）。
    只产出「挑到的原文小段」，不改任何判据、不碰任何阈值。
    """
    q = q or ""
    if not q:
        return None
    词们 = []
    try:
        for w in 切词.terms(q):
            w = str(w or "").strip()
            if len(w) >= 2 and w not in 词们 and not 切词.is_func_word(w):
                词们.append(w)
    except Exception as e:
        _记(跳过, "挑段的词", "%s: %s" % (type(e).__name__, e))
    try:
        for w in 生僻字.有(q):
            if w not in 词们:
                词们.append(w)
    except Exception as e:
        _记(跳过, "挑段的生僻字", "%s: %s" % (type(e).__name__, e))
    if not 词们:
        return None
    天 = ""
    try:
        _标, _日们 = 时间词.parse_time(q)
        if _日们:
            天 = str(_日们[-1])
    except Exception as e:
        _记(跳过, "挑段的时间", "%s: %s" % (type(e).__name__, e))
    if not 天:
        天 = datetime.date.today().isoformat()
    try:
        r = 查看.挑段(词们, 天, 最多=2, 字数=1200, 上下=2)
    except Exception as e:
        _记(跳过, "挑段", "%s: %s" % (type(e).__name__, e))
        return None
    if not isinstance(r, dict) or not r.get("成") or not r.get("挑们"):
        return None
    segs = []
    for x in r["挑们"]:
        segs.append({
            # 2026-11-17：sid 是页首本来就有的会话号（查看.挑段 已经算过，别在半路丢掉）。
            # 挑段段没有库锚，来源闸只认 sid，所以这个字段就是它的身份。
            "sid": x.get("sid") or "",
            "anchor": "%s %s" % (天, x.get("时刻") or ""),
            "day": 天,
            "t0": x.get("时刻") or "",
            "title": "%s 第 %s 轮" % (x.get("段") or "", x.get("轮") or ""),
            "text": x.get("文本") or "",
            "来源": "挑段",
            "挑": {"段": x.get("段"), "轮": x.get("轮"), "中": x.get("中"), "界": x.get("界")},
        })
    # 2026-11-17 木木点的：上面那两道闸（群聊 1307-1317、推翻 1302）都跑在挑段**之前**，
    # 而且一个只认库锚、一个只认 sid；挑段的段两样原来都对不上，等于两道闸对整条路不生效。
    # 所以挂完必须在这儿补跑——光补字段不算数。
    # 一、来源闸：群聊默认拒收。allow_group 时 来源.filter_segs 原样返回，零副作用；
    #    今天 sandbox-v3\来源.json 不存在，全按私聊处理，这一步行为一字不变。
    丢群, 丢群sid = 0, []
    if segs:
        try:
            kept, dropped = 来源.filter_segs(segs)
            for _话 in (getattr(kept, "warn", None) or []):
                _记(跳过, "挑段的来源闸", _话)
            if dropped:
                segs = list(kept)
                丢群 = len(dropped)
                丢群sid = [str(s.get("sid") or "") for s in dropped][:10]
        except Exception as e:
            _记(跳过, "挑段的来源闸", "%s: %s" % (type(e).__name__, e))
    # 二、推翻指纹：这条路没有库锚，推翻.filter_segs 认 anchor 对它不生效，按 old_sid/old_head
    #    自己核一遍（只读 推翻.load()，不动登记表本身）。
    丢旧 = 0
    if segs:
        try:
            segs, 丢旧 = _挑段旧话(segs, 天, 跳过=跳过)
        except Exception as e:
            _记(跳过, "挑段的推翻指纹", "%s: %s" % (type(e).__name__, e))
    note = ("抽屉、轴、全量三层都没命中，这是回到 %s 的原页里按关键词「%s」挑出来的一小段，"
            "不是从索引里取的，也没整篇翻原文。" % (天, "、".join(词们[:6])))
    if 丢旧 or 丢群:
        _话们 = []
        if 丢旧:
            _话们.append("%d 段是推翻登记里已被推翻的旧说法（按 old_sid/old_head 指纹认出，"
                         "只跟同一天的登记比），没递出去" % 丢旧)
        if 丢群:
            _话们.append("%d 段来自群聊，按默认规矩没递出去（别人的话不进本人的记忆）" % 丢群)
        note += "挑的时候还拦下：" + "；".join(_话们) + "。"
    return {"segs": segs, "天": 天, "词": 词们, "共": r.get("共"), "看过": r.get("看过"),
            "note": note, "丢旧": 丢旧, "丢群": 丢群, "丢群sid": 丢群sid}


def _挑段旧话(segs, 天, 跳过=None):
    """挑段的段没有库锚，推翻.filter_segs 只认 anchor，对它整条不生效；这里按登记表现成的
    old_sid / old_head 指纹自己核一遍（只读 推翻.load()，不改登记表、不碰正常检索那条路）。

    收窄三条（宁可漏滤，不可错滤——跟 推翻.py 文件头同一条口径）：
      一、只跟**同一天**的登记条目比（登记的 date 就是这一天）。跨天比等于拿别天的旧话去
          卡这一天的原文，12 个字的头在长语料里撞车的概率不低；代价是别天登记的旧话这一天
          漏滤（漏滤看得见，错滤看不见）。
      二、只认「块首」：旧话必须是一整条消息的开头。只是被引用（「你之前说…」）、旧词出现
          在句子中间，都不算——那种轮里往往跟着更正，整轮丢掉等于把正确答案一起丢了。
      三、只认答块（二夏）：木木把旧话当问题问（「索引重建完了…是吗」）时，答的正是更正，
          按旧话滤会把更正一起滤掉。
    另：登记写了 old_sid、这一页也解得出会话号时，两边要一致才比（多一道防撞车）。
    代价：旧话前面带了「对，」这类前缀、或旧话本来就是木木说的，会漏滤。
    口径提醒：推翻.append 登记的是**库段正文**前 12 字，不是页里某个消息块的首行。库段
    漂移时连库段都对不上：现库 6 条登记里有 5 条 old_head 在同锚段已经找不到（覆盖状态
    drift），所以挑段这条路的上限就是漂移后剩下的那几条；别把「登记了就一定筛得掉」当
    保证。
    「同一轮里跟着更正」的保护（2026-11-17 复审）：块首是旧话时，只要这一轮（整段）里
    出现过新锚正文头，或旧话之后同一块里紧跟「改成／改为／不再／不对」这类更正词，就不
    整轮丢——宁可漏滤，不可把更正一起丢掉。跳过（登记表读坏、新锚正文查不到）都记进
    「跳过」，不静默。
    """
    def 归(t):
        return "".join((t or "").split()).lower()

    entries = 推翻.load()
    if not entries:
        # 推翻.load() 读坏表时静默回空表；这条路会跟着静默漏滤，补一笔跳过记录
        # （登记表本来不存在是正常状态，不报）。
        try:
            推翻._read_doc()
        except Exception as e:
            _记(跳过, "挑段的推翻指纹", "推翻登记表读不了，这一轮按没推翻处理：%s" % e)
        return segs, 0
    同天 = [e for e in entries
            if e.get("old_head") and str(e.get("date") or "") == 天]
    if not 同天:
        return segs, 0
    # 新锚正文头（new_head）：块首是旧话、这一轮（整段）里已经出现新说法时，不许整轮丢。
    # 二夏长消息正文自带空行，只在块首那一块里找会漏掉下一条消息里的更正，所以判整段。
    新头们 = []
    缺锚 = set()
    try:
        db = 推翻._db()
        try:
            for e in 同天:
                a = str(e.get("new") or "")
                if not a:
                    continue
                row = db.execute("SELECT text FROM segments WHERE anchor = ?", (a,)).fetchone()
                if not row:
                    if a not in 缺锚:
                        缺锚.add(a)
                        _记(跳过, "挑段的推翻指纹",
                            "新锚正文没查到（%s），这一轮的更正保护少一条" % a)
                    continue
                nh = 归(row[0])[:推翻.HEAD_CHARS]
                if nh and nh not in 新头们:
                    新头们.append(nh)
        finally:
            db.close()
    except Exception as e:
        _记(跳过, "挑段的推翻指纹", "新锚正文没读到（%s: %s），更正保护这轮不生效"
            % (type(e).__name__, e))
    # 块里紧跟更正的机械信号：只在旧话块首之后那一截（尾）里判，别扩到整段——
    # 「现在／已经」这种普通词会把旧说法本身的措辞当成更正（341 的第二段就带「已经」）。
    # 11-02 那 6 条旧块尾一个都不含这些词，所以它们照旧被拦。
    更正词 = ("改成", "改为", "不再", "新口径", "更正", "修正", "不对", "说错", "错话", "旧说法")
    头们 = [(归(e["old_head"]), str(e.get("old_sid") or "")) for e in 同天]
    kept, 丢 = [], 0
    for s in segs:
        sid = str((s or {}).get("sid") or "")
        全文 = 归((s or {}).get("text") or "")
        中 = False
        for 块 in str((s or {}).get("text") or "").split("\n\n"):
            行 = 块.split("\n", 1)
            if len(行) < 2 or "木木" in 行[0] or "二夏" not in 行[0]:
                continue
            正 = 归(行[1])
            for h, esid in 头们:
                if esid and sid and esid != sid:
                    continue
                if not 正.startswith(h):
                    continue
                尾 = 正[len(h):]
                if any(nh in 全文 for nh in 新头们) or any(w in 尾 for w in 更正词):
                    continue
                中 = True
                break
            if 中:
                break
        if 中:
            丢 += 1
        else:
            kept.append(s)
    return kept, 丢


def _explain_empty(q, res):
    """空结果必须说清是哪一种（2026-11-04 木木要求）。

    以前检索没东西就安静返回，使用者分不清三种情况：那段时间没入库、
    真的没记过、有相关但都被推翻登记滤掉了。这三种在界面上长得一模一样，
    于是人会把「没进来」当成「没发生」，或者当成插件坏了。
    """
    try:
        cov = 存储.coverage()
    except Exception:
        cov = {}
    sup = res.get("superseded") if isinstance(res, dict) else None
    if sup and sup.get("n_dropped"):
        return {"reason": "filtered_superseded",
                "message": "有几段相关，但都被推翻登记滤掉了（旧的已被新的取代）",
                "coverage": cov}
    grp = res.get("group_dropped") if isinstance(res, dict) else None
    if grp:
        # 群聊内容被拦下时，别让使用者以为「没记过」——是有一批，但它不该在这儿。
        return {"reason": "filtered_group",
                "message": "相关的几段来自群聊，按默认规矩没有收进来（别人的话不进本人的记忆）。"
                           "真要收，得单开一个库、单独起名，别和私人记忆混着查。",
                "coverage": cov, "group_dropped": grp}
    if isinstance(res, dict) and res.get("来源") == "时间片":
        # 口径收口（2026-11-17 复审）：empty 里的话得跟 note 说同一件事，不能再写
        # 「库里没有落上的段」——时间片明明答了，只是答的是「这一问不该给」。
        return {"reason": "time_slice_refused",
                "message": res.get("note") or "时间片已经说了这一问不该给段",
                "coverage": cov}
    lo = str(cov.get("cover_min") or "?")[:10]
    hi = str(cov.get("cover_max") or "?")[:10]
    # 给人看的日期换成「2026年10月30日」这种，别甩 ISO 格式
    lo_h = _human_date(lo)
    hi_h = _human_date(hi)
    back = _早于覆盖(q, cov)
    if back:
        # 只声明边界，不断言这一问的答案在不在边界外——后者我们不知道。
        # 文案要像人说话，并把球抛回给用户：是删了还是没加，只有他知道。
        # 称呼不写死（不同用户喜欢的称呼不一样），只说事实和自己的困惑。
        # 机器可读的边界仍在 coverage 字段里，不靠这句话承载。
        return {"reason": "out_of_coverage",
                "message": "%s之前的会话没写进我的记忆库。是删掉了，还是根本没加进来呀？"
                           "我只知道自己从那天起才有记忆，再早的就想不起来了——"
                           "你帮我想想？" % lo_h,
                "coverage": cov}
    return {"reason": "not_found",
            "message": "库里没有落上的段（覆盖 %s 至 %s，共 %s 段）。" % (lo_h, hi_h, cov.get("n_segments") or "?"),
            "coverage": cov}


def _drop_superseded(res, 跳过=None):
    """把 res["segs"] 里被推翻的旧段拿掉。登记表出任何事都原样返回，不抛。"""
    segs = res.get("segs") if isinstance(res, dict) else None
    if not segs:
        return res
    try:
        rep = {}
        kept = 推翻.filter_segs(segs, rep)
    except Exception as e:
        _记(跳过, "推翻登记表", "推翻登记表用不上（%s: %s），这轮按没推翻处理"
            % (type(e).__name__, e))
        return res
    for _话 in (rep.get("warn") or []):
        _记(跳过, "推翻登记表", _话)
    if rep.get("n_dropped") or rep.get("alarm"):
        res["segs"] = kept
        res["superseded"] = {"n": rep.get("n_dropped"),
                             # 2026-11-17 复审：_explain_empty 认的是 n_dropped，只写 "n" 时
                             # 正常路径的 filtered_superseded 永远够不着；两个键都写。
                             "n_dropped": rep.get("n_dropped"),
                             "in": rep.get("n_in"), "out": rep.get("n_out"),
                             "drop": [d.get("anchor") for d in (rep.get("dropped") or [])],
                             "new": [d.get("new") for d in (rep.get("dropped") or [])]}
        # 全滤要跟着结果走一程：stderr 是给人看的，这个字段是给自检和上层看的。
        # 少了它，「结果被滤空」和「本来没答案」在返回值里完全同形（2026-11-02 木木点的）。
        if rep.get("alarm"):
            res["superseded"]["alarm"] = rep["alarm"]
            _记(跳过, "推翻登记表",
                "红：检索结果被推翻登记滤空了（%s），这一问等于没答案" % rep["alarm"])
    return res


def 重审(问题, res=None, 补充=None, 页数=None, *, 检索参数=None):
    """C 第 5 条（2026-11-16 落成程序里的固定顺序）：没答上来时，先要线索，再报花钱。

    §4 那条重审是**外层会话流程**，不是 _search 里再加一道门：这里只产出两样东西——
    「该跟人要什么线索」和「翻原文大概花多少」；谁开口问、什么时候问，是会话里的事。
    三条边界照方向单守：
      一、不跟现有的内层兜底叠成两套守卫（那三道门、那个换说法兜底一个字都不碰）；
      二、要问得具体，能拿回一条可重跑的线索，不许只说「没找到」；
      三、钱是先报后花，而且标明是估算——没有实测的 stdout 就不许写成实测。
    res 里已经有「挑段」的，说明已经翻过一小段了，那就把价位报在上头；
    没翻过就只报要哪几种线索，一个 token 数都不编。
    """
    q = str(问题 or "").strip()
    res = res or {}
    # —— 第二、三轮（木木 2026-11-16 21:02）：拿了补充线索就合起来重搜，
    # 重搜还空手才出翻原文的报价单。第一条路不经过这里：第一轮就是正常四步检索。
    补充 = [str(x).strip() for x in (补充 or []) if str(x).strip()]
    if 补充:
        合 = " ".join([q] + 补充)
        try:
            r2 = search(合, **(检索参数 or {}))
        except Exception as e:                      # noqa: BLE001
            r2 = {"segs": [], "route": "炸了",
                  "note": "重搜炸了：%s: %s" % (type(e).__name__, e)}
        中 = r2.get("segs") or []
        # 闲话出口也会带段（那是它自己挑的闲话），不算命中——第二回合要的是「真找着了」。
        if 中 and r2.get("route") not in ("闲话", "安静"):
            return {"轮": 2, "问": q, "合": 合, "补充": 补充, "结果": r2,
                    "话": "第二回合把「%s」跟原问合起来重搜，命中 %d 段（route=%s）。"
                          % ("、".join(补充), len(中), r2.get("route"))}
        天 = (r2.get("dates") or res.get("dates") or [""])[0]
        账 = _页账(天)
        if 天 and not 账:
            单 = {"话": "「%s」那天在记忆里没有页（页还没切，或者那天本来没聊）——"
                        "没页就没有原文可翻，所以这条不报钱，也别去翻。" % str(天)[:10]}
        else:
            单 = _翻单(账, 页数)
        return {"轮": 3, "问": q, "合": 合, "补充": 补充, "结果": r2, "翻": 单,
                "话": "第二回合把线索合起来重搜，还是空手。%s" % 单["话"]}
    线索 = []
    if not res.get("dates"):
        线索.append("大概是哪一天、哪个时段（说到半天以内就够）")
    if not res.get("names"):
        线索.append("当时跟谁在说，或者提到过哪个人名、哪个工具的称呼")
    线索.append("还记得的任意一个字眼——最好是你原话里出现过的词")
    页数 = int(页数 or res.get("看过") or 0)
    钱 = None
    if 页数 > 0:
        钱 = {"页数": 页数, "字数估算": 页数 * 7000, "token估算": 页数 * 5000}
    话 = "这一问没答上。先把「真没聊过」和「聊了没找着」分开：%s" % "；".join(线索)
    if 钱:
        话 += ("。要翻原文的话，那 %d 页大约 %d 万字、%d 万 token（估算，不是实测），"
               "点头我才翻，而且只翻挑出来的那一小段。" % (
                   钱["页数"], round(钱["字数估算"] / 10000.0), round(钱["token估算"] / 10000.0)))
    else:
        话 += "。翻原文要用多少，得先知道是哪一天，现在报给你的数字就是编的。"
    return {"问": q, "线索": 线索, "花": 钱, "话": 话}


def _页账(天):
    """那一天的页账：几页、对话多少字、思考多少字。

    字数按字节/3 估（中文 UTF-8 一个汉字三字节），只 stat 不读正文——报价阶段
    还没得到点头，读正文就是先花了钱再报账。
    """
    天 = str(天 or "")[:10]
    if not 天:
        return None
    try:
        from . import 路径
        d = 路径.记忆() / 天
        if not d.is_dir():
            return None
        页 = 对 = 思 = 0
        for p in d.glob("*/*-对话.md"):
            页 += 1
            对 += p.stat().st_size // 3
        for p in d.glob("*/*-思考.md"):
            思 += p.stat().st_size // 3
        return {"页": 页, "对话字": 对, "思考字": 思}
    except Exception:                                # noqa: BLE001
        return None


def _翻单(账, 页数=None):
    """翻原文的报价单：两种口径分开报（木木 2026-11-16 21:03／21:04 定）。

    平常翻原文只翻对话页；专门问「你当时怎么想的、为什么那么判」的时候才带上思考页，
    因为那种答案只在思考页里。两种都要先报后花，带思考那次按两份一起报。
    """
    if 页数:
        return {"页数": int(页数), "话": "要翻 %d 页：对话页先看，带上思考页另算。"
                                     "具体多少字得知道是哪一天——现在报的数就是编的。" % int(页数)}
    if not 账 or not 账.get("页"):
        return {"话": "翻原文要用多少，得先知道是哪一天——现在报给你的数字就是编的，所以不报。"}
    对 = int(账.get("对话字") or 0)
    思 = int(账.get("思考字") or 0)
    # 2026-11-17 外审：token 不是字数。中文按 5/7 估，跟重审第二处「每页 7000 字 ≈ 5000 token」
    # 同一套系数；原来 1 字 = 1 token，同一天两条报价路差 40%。%g 让 0.5 万不被舍成 0。
    对万, 思万 = 对 / 10000.0, 思 / 10000.0
    对tok, 思tok = 对 * 5.0 / 7.0 / 10000.0, 思 * 5.0 / 7.0 / 10000.0
    return {"页数": 账["页"], "对话字": 对, "思考字": 思,
            "话": ("那天 %d 页。只翻对话页：约 %g 万字、%g 万 token（估算）；"
                   "带上思考页一起看：再加约 %g 万字、%g 万 token（估算，样本里思考页是对话页的 2–8 倍）。"
                   "这是整天全翻的价；真翻的时候只翻挑出来的那一小段（一般一两万字，翻前我先说清是哪一段），不整库扫。")
                  % (账["页"], round(对万, 1), round(对tok, 1),
                     round(思万, 1), round(思tok, 1))}
