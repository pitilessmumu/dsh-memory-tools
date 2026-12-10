# -*- coding: utf-8 -*-
# DECISION: 换说法兜底只用库里自己的说法，不编新句子 | when: 2026-11-02 | cause: 现场逼的
"""扩问 —— 换说法兜底：判安静之前，把问题换成库里自己的说法再搜一次。

来由（2026-11-02 实测）：别人独立出的四十句问法，六成直接闭嘴。查下来缝在重排——
那些句子与库里的词面几乎不重合，重排分不到 0.30。可库里其实存着「将来你可能怎么问」
这一行（抽屉每格的「找我的说法」）。所以闭嘴之前先做一件事：拿问句去这一行里找最像的
说法，用库里自己的说法再搜一遍。

只换词面、不动语义：换出来的句子是**库里原话**，不是我编的。找不到像的就不换。
"""
import io
import os
import re

from . import 回话, 切词, 存储, 路径

# 固定同义词：这几对是口语和库里术语之间最常见的落差
SYN = [
    ("圆的东西", "悬浮球"), ("圆球", "悬浮球"), ("球的", "悬浮球"),
    ("变字", "转写"), ("说的变成字", "转写"), ("语音转文字", "转写"),
    ("总结", "摘要"), ("压缩文章", "摘要"),
    ("新窗口", "换壳"), ("开新窗", "换壳"), ("换个聊天", "换壳"),
    ("声音", "变声"), ("音色", "变声"),
    ("找东西", "检索"), ("翻记忆", "检索"), ("查记忆", "检索"),
]

_cache = None
_说法cache = None


# DECISION: 说话方式不一样的时候，先换回原文里那个说法再搜 | when: 2026-11-17 | cause: 五条空手对照实验——同一问题换成原文里的说法，五条全落同页，证明漏的是词不是排序
def _说法():
    """说法对照表：[(他说的, 我起的, 类), ...]。

    表放在生僻字词典隔壁（共用\册\说法对照表.tsv），只增不删；
    文件不在就返回空，不猜、不编、不拿模型补。

    2026-12-03 全审第 5 条：缓存原来只记「读过没有」，读失败就把空表留在进程里——
    补了表、修好文件，同一进程后面的查询还是空。现在缓存带文件的 (路径, 大小, mtime)：
    文件一变就重读；读失败不缓存，下一次照旧再看一眼。
    """
    global _说法cache
    p = os.path.join(os.path.dirname(路径.词表()), "说法对照表.tsv")
    try:
        st = os.stat(p)
        键 = (os.path.normcase(os.path.abspath(p)), st.st_size, st.st_mtime_ns)
    except OSError:
        键 = (os.path.normcase(os.path.abspath(p)), None, None)
    if _说法cache is not None and _说法cache[0] == 键:
        return _说法cache[1]
    out = []
    try:
        text = io.open(p, encoding="utf-8").read()
    except Exception:
        return out
    for ln in text.splitlines():
        s = ln.rstrip("\n")
        if not s.strip() or s.lstrip().startswith("#"):
            continue
        f = s.split("\t")
        if len(f) < 3 or f[0] == "他说的":
            continue
        他, 我, 类 = f[0].strip(), f[1].strip(), f[2].strip()
        if 他 and 我:
            out.append((他, 我, 类))
    _说法cache = (键, out)
    return out



def _aliases():
    """抽屉每格「找我的说法」那一行，按顿号切开，就是库里自己的问法。"""
    global _cache
    if _cache is not None:
        return _cache
    out = []
    try:
        text = io.open(路径.抽屉(), encoding="utf-8").read()
    except Exception:
        _cache = out
        return out
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("找我的说法"):
            body = s.split("：", 1)[-1]
            for a in re.split(r"[、，,]", body):
                a = a.strip(" 。")
                if 4 <= len(a) <= 24:
                    out.append(a)
    _cache = out
    return out


def _words(s, 告警=None):
    """串 → 词集合（走 切词.terms() 同一把刀，英文/数字整串当一个词）。

    2026-11-05 换的口径：这里原来是字符 2-gram，跟检索正门不是同一把刀
    （词表里的「换说法」「错题集」在正门是一个词，在 2-gram 里被切碎）。
    相似度按词覆盖率算：交集词数 ÷ 问句词数。告警 一路传给切词层。
    """
    return set(切词.terms(s or "", 告警=告警))


def 说法备选(q, 只整句=False):
    """只走说法对照表能换出来的问法（没有就空）。

    错字/口音只差一个词，就地换掉、前后文都留着；别叫法是整句两个名字，
    就把原文那一句整个当备用问法（逐字核过，实测能把原来叫不回来的那段叫回来）。

    只整句=True 时只回「别叫法」那一类（整句两个名字那种）——两头两字的口音纠错
    拿去抢在最前面会把本来能答的题带偏，那种留在兜底里用。
    """
    out = []
    if not q:
        return out
    for 他, 我, 类 in _说法():
        if 类 in ("错字", "口音"):
            if 只整句:
                continue
            # 只留「错字/口音 → 正确写法」一个方向：表里左栏是听错/打错的那个，
            # 右栏才是正确写法。题面已经是正确写法时跳过，不反向造一个错字候选
            # （2026-11-17 实测：「咀嚼原话怎么调整」先回「咀嚼原画」「咀决」，
            #  两个名额被错字占满，正确的那一路反而挤不进来）。
            if 他 in q:
                # 2026-12-03 全审第 6 条：原来 q.replace(他, 我) 是整句全文替换，
                # 连别的词里夹着的同样几个字（「质谱仪」里的「质谱」）也一起改。
                # 现在只换整词区间，题面的日期、次数这些条件原样留在句子里。
                c = _替换(q, 他, 我)
                if c:
                    out.append(c)
        else:
            # 别叫法：同样原地换那个名字，把题面这一整句（含日期、计数条件）当备用
            # 问法；原来直接回裸名，条件全被洗掉。词边界上换不动（名字只是别的词的
            # 一部分）才退回表里那个说法。
            if 我 in q:
                out.append(_替换(q, 我, 他) or 他)
            if 他 in q:
                out.append(_替换(q, 他, 我) or 我)
    return [x for x in out if x and x != q]


def _词位置(q, 告警=None):
    """q → [(词, 起, 止)]，词一律小写，位置对原文；走 切词 同一把刀。

    切词会丢单字（「圆的东西」只剩「东西」），所以位置按 token 在原文里
    顺序找回来，中间缺的字留成空隙，不替它补。
    """
    ql = q.lower()
    if len(ql) != len(q):
        ql = q
    out, cur = [], 0
    for t in 切词.terms(q, 告警=告警):
        i = ql.find(t, cur)
        if i < 0:
            continue
        out.append((t, i, i + len(t)))
        cur = i + len(t)
    return out


def _在库里(名, 告警=None):
    """这个名字在记忆库里查不查得到（走 存储 的 FTS 字面层，不调模型、不外呼）。

    查得动回 True/False；库没开、查询报错回 None——调用方拿 None 当「查不动」，
    退回「只在叫法语境内收」。
    """
    if not 名:
        return False
    try:
        r = 存储.search(名, nseg=1, ndoc=0, 告警=告警)
    except Exception as e:
        if 告警 is not None:
            告警.append("别叫法查库失败（%s: %s）" % (type(e).__name__, e))
        return None
    if r.get("err"):
        return None
    return bool(r.get("segs"))


def _别叫法(q):
    """别叫法那一类换出来的候选：[(待搜的名字, 题面里出现的那个裸名), ...]，按表序。"""
    out = []
    for 他, 我, 类 in _说法():
        if 类 in ("错字", "口音"):
            continue
        if 我 in q:
            out.append((他, 我))
        if 他 in q:
            out.append((我, 他))
    return [(a, b) for a, b in out if a and a != q]


# 叫法语境：这两类问法本来就是在问「这东西叫什么」，换名字就是本意，不受库里有没有的限制
叫法语 = ("怎么叫", "叫什么", "说的是", "讲的是", "叫法", "你管")


def _别叫法收(待搜, 题面名, q, 告警=None):
    """别叫法候选的准入：这个词该不该换。

    规则（2026-11-17 木木定）：只有当「换出来的目标名在库里查得到、题面里那个
    裸名在库里查不到」时才收——意思是「你用的这个词库里没有，换成库里有的那个
    才叫翻译」。两个都查得到就不许换（「重启」库里查得到，所以「怎么重启电脑」
    里的「重启」不许被换成「重启两个字一定带对象」）。
    叫法语境内不受这条限制；库查不动（None）也只看叫法语。
    """
    if any(w in q for w in 叫法语):
        return True
    库目标 = _在库里(待搜, 告警=告警)
    库题面 = _在库里(题面名, 告警=告警)
    if 库目标 is None or 库题面 is None:
        return False
    return bool(库目标) and not 库题面


def _区间(q, k, 告警=None):
    """key 以整词区间出现在 q 里的所有 (起, 止)，外加 q 的词位置表。

    整词不是「单个 token 相等」，是「首尾都落在词边界上」：key 内部可以是
    多个 token，也可以夹着被切词丢掉的字——
      · 圆的东西：起于句首、止于「东西」收尾 → 算；
      · 球的（球的图片）：起于句首 → 算；
      · 球的（地球的）：起于「地球」中间 → 不算。
    """
    位置 = _词位置(q, 告警=告警)
    起界 = set(p[1] for p in 位置)
    止界 = set(p[2] for p in 位置)
    ql = q.lower()
    if len(ql) != len(q):
        ql = q
    kk = k.lower()
    out, i = [], ql.find(kk)
    while i >= 0:
        e = i + len(kk)
        左 = i == 0 or not 切词.is_word(q[i - 1]) or i in 起界
        右 = e == len(q) or not 切词.is_word(q[e]) or e in 止界 or e in 起界
        if 左 and 右:
            out.append((i, e))
        i = ql.find(kk, i + 1)
    return 位置, out


def _替换(q, k, v, 告警=None):
    """把 q 里整词命中的 key 换成 v；一处都不命中就返回 None。

    只换命中的区间，不做 q.replace(k, v) 全文替换；按原位置拼接，偏移不会错。
    """
    _, 区间 = _区间(q, k, 告警=告警)
    if not 区间:
        return None
    片, last = [], 0
    for s, e in 区间:
        片.append(q[last:s])
        片.append(v)
        last = e
    片.append(q[last:])
    return "".join(片)


def alts(q, limit=2, floor=0.34, 告警=None):
    """返回最多 limit 个「库里自己的说法」，按相似度降序。找不到就空列表。

    排序（2026-11-17 二改）：
      · 一组「别叫法」换出来的裸名字：先过准入（目标名库里查得到、题面裸名查不到，
        或叫法语境内），过了才收；收进来跟二组一起按覆盖率排，同分时排前面。
        不再无条件前置——普通问句里出现「重启」这种库里有的词，不许被换成说法名；
      · 二组「换出来的句子」（说法备选的错字/口音句子、SYN 换出来的句子）按同一把尺
        降序：词覆盖率 = 题面词与候选词的交集 ÷ 题面词数（跟别名过 floor 同式）；
      · 三组库里的别名按同一把尺降序（floor 仍只卡这一组）。
      · 最后整体截 limit。
    二组不跟别名混排：换出来的句子是题面的改写，被换掉的那个 key 本来就在题面里，
    拿「候选文本的覆盖率」罚它，会让「圆的东西」换出的「悬浮球怎么找」输给
    覆盖率 1.0 的杂别名（实测就是这样被 limit 挤掉的）。

    返回的 list 带 .warn（切词层的诊断）；告警 给了也同时记进那份表。
    """
    _告警 = 告警 if 告警 is not None else []
    if not q:
        return 回话.表([], warn=_告警)
    qb = _words(q, 告警=_告警)
    if not qb:
        return 回话.表([], warn=_告警)

    def _覆盖率(s):
        sb = _words(s, 告警=_告警)
        if not sb:
            return 0.0
        return len(qb & sb) / float(len(qb))

    seen, out = set(), []

    def _收(c):
        c = c.strip()
        if not c or c == q or c in seen:
            return
        seen.add(c)
        out.append(c)

    # 一组：别叫法——准入过了才收；收进来与二组一起按覆盖率排，同分时排前面
    别叫法 = _别叫法(q)
    别叫法名 = set(c for c, _t in 别叫法)
    scored = []
    for 待搜, 题面名 in 别叫法:
        if _别叫法收(待搜, 题面名, q, 告警=_告警):
            scored.append((_覆盖率(待搜), 待搜))
    # 二组：换出来的句子（说法备选的错字/口音 + SYN），按同一把尺降序
    for c in 说法备选(q):
        if c in 别叫法名:
            continue
        scored.append((_覆盖率(c), c))
    # 固定同义词：只换整词区间命中的，裸子串（「地球的」里的「球的」）跳过
    for k, v in SYN:
        c = _替换(q, k, v, 告警=_告警)
        if c:
            scored.append((_覆盖率(c), c))
    scored.sort(key=lambda x: x[0], reverse=True)
    for _, c in scored:
        _收(c)
        if len(out) >= limit:
            return 回话.表(out[:limit], warn=_告警)
    # 三组：库里的别名，按覆盖率降序，floor 只卡这一组
    别名 = []
    for a in _aliases():
        ab = _words(a, 告警=_告警)
        if not ab:
            continue
        score = len(qb & ab) / float(len(qb))
        if score >= floor:
            别名.append((score, a))
    别名.sort(key=lambda x: x[0], reverse=True)
    for _, a in 别名:
        _收(a)
        if len(out) >= limit:
            break
    return 回话.表(out[:limit], warn=_告警)
