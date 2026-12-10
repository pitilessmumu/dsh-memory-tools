# -*- coding: utf-8 -*-
# DECISION: 断句按「句末标点硬断 + 呼语软断」，不按词、不用逗号 | when: 2026-11-04 | cause: 中文没有词边界，jieba 在专名上必错
"""小句切分 + 四槽标注 + 时间锚。只产元数据，不动原文一个字。

这一层是 2026-11-04 新开的（corpus.parse_segments 调它给段加标签）。四条判据都在这儿，
改动之前先读 docstring：每条都是取过证的，不是拍的。

四条断句判据（强度不同，别混）：
  一、句末标点（。！？）无歧义，硬断。**逗号不算**——它句内停顿和句界两用，
      统计模型判「逗号是不是句界」F1 只有 70%。
  二、呼语落在边界：对不哈/知道吧/明白吧/对吧/行不行/好吗/啊/哈/呢/嘛/吧，
      实测 93%~100% 落在停顿处。条件：前面有完整小句（本文件用「前面至少 4 个汉字」
      作代理——没做语法分析，代理就是代理），且后面紧跟标点或句尾。
      「是不是」（V 不 V 问句）不算呼语，会被拦腰切断，所以它不在表里。
      另挡了「酒吧」这类以呼语字结尾的名词（见 CALL_BLOCK）。
  三、时间词、地点词在动词前；例外是位移动词（去/来/到/回）和「住」类，地点在后。
      时间还能挪到主语前。这一条只用在一处：判「这一段的时间锚在不在句首」。
      不做全量语序分析——做不到就说做不到，不猜。
  四、疑问词原位：问句里的什么/哪儿/怎么占的就是答案将来要占的槽位，问句与陈述句
      同构。所以「问句和答案共享不共享词」是结构决定的，**判并段时一律不看词重合**。

四槽（解析次序，木木 2026-11-04 22:5x 倒推出来的）：
  先抓意图（封闭词表，认到就从句子里删掉，不再参与后面判断）→ 再抓时间 →
  再抓实体或动作 → 剩下的算语气与连接（含转述：别人的话不是当前动作）。
  词表**不新造**：直接用 inbox\\二夏文档\\二夏-专有词候选-20261104.txt（283 实词 /
  131 碎片那份），这里只给每个词标一个槽位。

语料两半的容错：语音转写的错法是重复字（我我我、是是不是）、手打错在同音别字。
原文一个字节都不动，只在**归一串**（机械去重）上判句界；回原文时永远回原串。
"""
import io
import os
import re
import sys
import datetime

from . import 回话, 路径, 时间词  # 罐子里的路径只问这一册；时间词那张表也只认册里这份

_输出已配 = False


def _配好输出():
    """第一次真正用到这一册时才配 stdout；import 那一刻不干活（册的规矩，2026-11-13）。

    原来这段躺在模块顶，import 一下就有副作用。现在挪进函数、只做一次，
    失败照旧静默——跟搬之前同一个口径，既不删也不放宽。
    """
    global _输出已配
    if _输出已配:
        return
    _输出已配 = True
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ---------------------------------------------------------------- 判据表

# 呼语表。顺序必须按长度降序：「对不哈」里含「哈」，短的先匹配就被切碎。
# 「是不是」故意不在表里（V 不 V 问句，切了就是拦腰一刀）。
CALLS = ("对不哈", "知道吧", "明白吧", "对吧", "行不行", "好吗", "啊", "哈", "呢", "嘛", "吧")

# 以呼语字收尾、但明明是名词的词。单字呼语（啊/哈/呢/嘛/吧）落在这些词的最后就不算呼语。
# 这条不是词表，是「别把词腰切断」的护栏，只有六条，都是踩过的形态。
CALL_BLOCK = ("酒吧", "网吧", "尾巴", "嘴巴", "泥巴", "哑巴", "哈罗", "哈哈")

SENT_END = "。！？!?…"
TRAIL = "”’」』）)】\"'…"

# 疑问词（原位槽位的标记，不是边界标记）。查询表是封闭的，只收真疑问用法。
QWORDS = ("什么", "哪", "怎么", "谁", "多少", "为什么", "如何", "怎样", "几时", "几点", "多久", "多大")

MOTION = ("去", "来", "到", "回", "住")

# 时段词在 时间词.HOURS 里；相对日期在 时间词.NAMES 里；这两个都复用 时间词 的表。
# 时间词 不认「之前/先/当时」这类相对时间的口语词，这里补十一个，
# 补的是同一条时间轴，不是新造一张表。来源：tmp\\annot\\ 那版标注器已经用过同一组。
TIME_EXTRA = ("之前", "以前", "以后", "后来", "当时", "当初", "最后", "现在", "马上", "先",
              "本来", "明天", "后天", "大后天", "周末", "昨晚", "今早", "今晚")

# ---------------------------------------------------------------- 词表（不新造，读现成那份）

def _词表路径():
    """词表在哪儿：问登记表（工作区根\inbox\二夏文档 那条），import 那一刻不干活（2026-11-13）。"""
    return 路径.候选词表()

RE_VOCAB = re.compile(r"^\s*(\d+)\.\s+(\S+)\s+(\d+)\s*次")

# 意图：征询、疑问、祈使。封闭词形，认到就从事件候选里删掉。
RE_INTENT = re.compile(
    r"^(要不要|能不能|会不会|是不是|有没有|可不可以|行不行|对不对|该不该|想不想|"
    r"当初为什么|当时为什么|为什么|怎么做|怎么办|怎么|什么时候|什么|哪儿|哪里|"
    r"做到哪|有什么|如何|怎样|是否|谁|多少)")

# 转述：别人的话，不是当前动作。归语气与连接（框架），不进实体或动作。
RE_FRAME = re.compile(r"说|问|告诉|提到|讲|让|觉得|意思")


def _load_vocab():
    """读现成的 283 词表，给每个词标一个槽位（意图 > 时间 > 转述 > 实体或动作）。

    表里意图、时间、转述混在一起，这里做的是「标槽位」，不是重写表。
    读不到就返回空表——标注退化成空，但绝不因此让检索起不来（不许连锁死亡）。
    """
    VOCAB_FILE = _词表路径()
    if not VOCAB_FILE.is_file():
        return 回话.字典({}, warn=["（词表没找到，四槽标注留空：%s）" % VOCAB_FILE])
    out = {}
    try:
        txt = io.open(str(VOCAB_FILE), encoding="utf-8", errors="replace").read()
    except Exception as e:
        return 回话.字典({}, warn=["（词表读不了：%r，四槽标注留空）" % (e,)])
    for line in txt.splitlines():
        m = RE_VOCAB.match(line)
        if not m:
            continue
        w = m.group(2)
        if len(w) < 2:
            continue
        if w in CALLS:
            out[w] = "语气与连接"      # 呼语本身就是语气，不是事件（对不哈 / 知道吧 …）
        elif RE_INTENT.match(w):
            out[w] = "意图"
        elif _is_time_word(w):
            out[w] = "时间"
        elif RE_FRAME.search(w):
            out[w] = "语气与连接"
        else:
            out[w] = "实体或动作"
    return 回话.字典(out)


def _is_time_word(w):
    """这个词算不算时间词：先问 时间词 册（相对日期/时段），再问 TIME_EXTRA。"""
    try:
        label, _dates = 时间词.parse_time(w)
        if label:
            return True
        if 时间词.parse_hours(w):
            return True
    except Exception:
        pass
    return any(t in w for t in TIME_EXTRA)


_VOCAB = None
_PRE2 = None
_最长词 = 1      # 这一份词表里最长的词有几个字（scan 按它决定最长匹配试到多长）


def vocab():
    """懒加载一次；返回 word -> 槽位。"""
    global _VOCAB, _PRE2, _最长词
    _配好输出()
    if _VOCAB is None:
        _VOCAB = _load_vocab()
        _PRE2 = {w[:2] for w in _VOCAB}
        # 2026-12-01 全审第34步：词表加载时不限长度，但 scan 原来死写只试到 6 个字——
        # 七字以上的词永远命中不了。这里记住这一份词表的最长词，交给 scan 当上限。
        _最长词 = max((len(w) for w in _VOCAB), default=1)
    return _VOCAB


def scan(text):
    """按词表扫一遍，返回按出现顺序的命中词（最长优先、不重叠）。"""
    vb = vocab()
    if not vb or not text:
        return []
    pre2 = _PRE2
    out = []
    i, n = 0, len(text)
    while i < n:
        best = ""
        if text[i:i + 2] in pre2:
            # 2026-12-01 全审第34步：原来是 min(6, ...)，九字词扫到第六个字就停、永远命中
            # 不了；词表只增不减，这个上限迟早跟它对不上。现在按这份词表的最长词扫，
            # 命中仍是最长优先、不重叠；短词的结果一个不变（只是长词开始能被认出来）。
            for L in range(min(_最长词, n - i), 1, -1):
                w = text[i:i + L]
                if w in vb:
                    best = w
                    break
        if best:
            out.append(best)
            i += len(best)
        else:
            i += 1
    return out


# ---------------------------------------------------------------- 归一串（只去重复字，不换词）

def fold(text):
    """归一串：同字连写折叠（我我我→我、是是不是→是不是），并给出「归一串下标→原文下标」。

    **只去重复字，不换词、不改说法、不修错别字**。切分与判呼语跑在归一串上，
    回原文时用 orig 这份映射切回原串——原文一个字节都不动。
    （ABAB 型重复「这个这个」留给音码那一轮，这轮不影响句界。）
    """
    norm, orig = [], []
    i, n = 0, len(text or "")
    while i < n:
        ch = text[i]
        norm.append(ch)
        orig.append(i)
        j = i + 1
        while j < n and text[j] == ch:
            j += 1
        i = j
    orig.append(n)
    return "".join(norm), orig


# ---------------------------------------------------------------- 判据一、二：切小句

PUNCT_AFTER_CALL = "，、；：,;:… \t\n\r"


def _han_count(s):
    return sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")


def cut_ranges(s):
    """按判据一、二在**归一串**上求出切点，返回 [(a,b)] 下标区间。

    判据一：句末标点硬断（连着的标点与后引号一起归左侧）。
    判据二：呼语（CALLS）后面紧跟标点或句尾、且前面有完整小句 → 在呼语后断。
    逗号**不单独断**。
    """
    if not s:
        return []
    n = len(s)
    breaks = set()

    # 判据一
    i = 0
    while i < n:
        if s[i] in SENT_END:
            j = i + 1
            while j < n and s[j] in SENT_END + TRAIL:
                j += 1
            breaks.add(j)
            i = j
            continue
        i += 1

    # 判据二：只在呼语后紧跟标点/句尾时断，且前面得有完整小句（≥4 汉字代理）
    for call in CALLS:
        start = 0
        while True:
            p = s.find(call, start)
            if p < 0:
                break
            start = p + 1
            end = p + len(call)
            after = s[end] if end < n else ""
            if after and after not in PUNCT_AFTER_CALL:
                continue                      # 后面还接着字，不是停顿处
            if any(s[max(0, end - len(b)):end] == b for b in CALL_BLOCK):
                continue                      # 酒吧 / 尾巴 这类名词，不许切
            left = s[max(0, max([k for k in breaks if k <= p] or [0])):p]
            if _han_count(left) < 4:
                continue                      # 前面还没说完一句
            j = end
            while j < n and s[j] in "，、；：,;:…":
                j += 1
            breaks.add(j)

    out = []
    last = 0
    for k in sorted(breaks):
        if k <= last or k > n:
            continue
        out.append((last, k))
        last = k
    if last < n:
        out.append((last, n))
    return out


def cut(text):
    """原文 → 小句列表（原文切片，一个字节不改）。句界在归一串上求，再映射回原串。"""
    _配好输出()
    norm, orig = fold(text or "")
    out = []
    for a, b in cut_ranges(norm):
        piece = (text or "")[orig[a]:orig[b]].strip()
        if piece:
            out.append(piece)
    return 回话.表(out, warn=getattr(_VOCAB, "warn", None) or [])


# ---------------------------------------------------------------- 判据四：问句只看结构

RE_NEGQ = re.compile(r"[没不][^，。！？；]{0,3}?$")


def is_question(clause):
    """问句：句末是问号，或句中有真疑问词（原位槽位）。**不看词重合**。"""
    c = (clause or "").strip()
    if not c:
        return False
    if c.rstrip(TRAIL).endswith(("？", "?")):
        return True
    for w in QWORDS:
        p = c.find(w)
        while p >= 0:
            # 「我没说什么」「不管去哪儿」不是问句：疑问词前面三字内有否定就算陈述
            if not RE_NEGQ.search(c[max(0, p - 4):p]):
                return True
            p = c.find(w, p + 1)
    return False


# ---------------------------------------------------------------- 判据三：时间锚只看句首

def _time_pos(text, label):
    """时间词在句里的位置；认不出来返回 None。"""
    if not label:
        return None
    p = text.find(label)
    if p >= 0:
        return p
    return None


def lead_time(text, head=6):
    """句首时间锚。时间词.parse_time / parse_hours 认得出、且落在句首（前 head 字）才算。

    返回 {"label":..., "dates": [...]/None, "hours": [a,b]/None, "pos": int}；
    认不出返回 {"label": "", ...}——**不许猜**。
    判据三的意义就在这一处：时间词在动词前、能挪到主语前，所以「在句首」是它的正常位置；
    落在句子中段的时间词属于那一小句，不是这一段的锚。
    """
    blank = {"label": "", "dates": None, "hours": None, "pos": None}
    if not text:
        return blank
    label, dates = 时间词.parse_time(text)
    pos = _time_pos(text, label) if label else None
    if label and pos is not None and pos <= head:
        hrs = 时间词.parse_hours(text)
        return {"label": label, "dates": dates, "hours": list(hrs) if hrs else None,
                "pos": pos}
    if label is None:
        hrs = 时间词.parse_hours(text)
        if hrs:
            for name, _a, _b in 时间词.HOURS:
                p = text.find(name)
                if p >= 0 and p <= head:
                    return {"label": name, "dates": None,
                            "hours": list(hrs), "pos": p}
    # 时间词 认不出「明天/周末/现在」这类口语时间词，TIME_EXTRA 兜一层，同样只看句首。
    # 「先」不算锚：它常当连词用（先看钩子），当时间标记的是「之前」，不是它。
    best = None
    for t in TIME_EXTRA:
        if t == "先":
            continue
        p = text.find(t)
        if p < 0 or p > head:
            continue
        if best is None or p < best[1]:
            best = (t, p)
    if best:
        return {"label": best[0], "dates": None, "hours": None, "pos": best[1]}
    return blank


def resolve_time(anchor, stamp):
    """把相对时间锚落到**这一段的日期**上，而不是落到「今天」。

    为什么不用 时间词.parse_time 直接给的那份日期：那个基准是 datetime.date.today()。
    历史段说「今天」，指的是它被记下来的那天，不是跑脚本的今天。拿今天去算，
    等于给整库的时间轴搬了家——那是猜，不是认。这里只用 时间词 认出来的 label，
    再拿段头时间当基准换算；写不出具体日期的（最近/上周之外的模糊词）就留空。
    """
    out = dict(anchor or {})
    label = out.get("label") or ""
    if not label:
        return out
    base = None
    if stamp:
        try:
            base = datetime.date(int(stamp[0:4]), int(stamp[5:7]), int(stamp[8:10]))
        except Exception:
            base = None
    if base is None:
        return out
    rel = {"今天": 0, "昨天": 1, "前天": 2, "大前天": 3}
    fut = {"明天": 1, "后天": 2, "大后天": 3}
    if label in rel:
        out["dates"] = [(base - datetime.timedelta(days=rel[label])).isoformat()]
    elif label in fut:
        out["dates"] = [(base + datetime.timedelta(days=fut[label])).isoformat()]
    elif label.endswith("天前"):
        try:
            out["dates"] = [(base - datetime.timedelta(days=int(label[:-2]))).isoformat()]
        except ValueError:
            pass
    elif label == "上周":
        start = base - datetime.timedelta(days=base.weekday() + 7)
        out["dates"] = [(start + datetime.timedelta(days=i)).isoformat() for i in range(7)]
    # 「最近」说不出具体哪天（时间词 那边 dates 就是 None），保持 None，不编。
    return out


# ---------------------------------------------------------------- 四槽

def slots_of(clause):
    """一句话的四槽：意图 → 时间 → 实体或动作 → 语气与连接。

    次序是硬要求：意图先认，认到的词立刻从工作串里删掉，不再参与后面三步。
    「能不能」「要不要」这种词出现在二十几个句子都能中，留着就会被当成事件。
    """
    res = {"意图": [], "时间": [], "实体或动作": [], "语气与连接": []}
    text = clause or ""
    hits = scan(text)
    if not hits:
        # 词表一个都没中，时间仍要认（时间词未必在词表里）
        try:
            label, _d = 时间词.parse_time(text)
            if label:
                res["时间"].append(label)
            hrs = 时间词.parse_hours(text)
            if hrs:
                for name, _a, _b in 时间词.HOURS:
                    if name in text:
                        res["时间"].append(name)
                        break
        except Exception:
            pass
        return res

    vb = vocab()
    # 一、意图：认到就删
    work = text
    for w in hits:
        if vb.get(w) == "意图":
            res["意图"].append(w)
    for w in res["意图"]:
        work = work.replace(w, "\u3000")

    # 二、时间：时间词 的表 + TIME_EXTRA
    try:
        label, _d = 时间词.parse_time(work)
        if label:
            res["时间"].append(label)
        hrs = 时间词.parse_hours(work)
        if hrs:
            for name, _a, _b in 时间词.HOURS:
                if name in work:
                    res["时间"].append(name)
                    work = work.replace(name, "\u3000")
                    break
        if label:
            work = work.replace(label, "\u3000")
    except Exception:
        pass
    for w in list(hits):
        if vb.get(w) == "时间" and w not in res["时间"]:
            res["时间"].append(w)
            work = work.replace(w, "\u3000")

    # 时间词 的表之外，口语时间词（明天/周末/现在…）补一层；「先」不单独算时间
    for t in TIME_EXTRA:
        if t == "先":
            continue
        if t in work and t not in res["时间"]:
            res["时间"].append(t)
            work = work.replace(t, "\u3000")

    # 三、实体或动作：工作串里还剩的词
    for w in scan(work):
        if vb.get(w) == "实体或动作" and w not in res["实体或动作"]:
            res["实体或动作"].append(w)

    # 四、剩下算语气与连接（转述也归这格：别人的话不是当前动作）
    for w in hits:
        if vb.get(w) == "语气与连接" and w not in res["语气与连接"]:
            res["语气与连接"].append(w)
    return res


# ---------------------------------------------------------------- 语料两半：手打 / 语音

RE_DUP_MARK = re.compile(r"(我我|是是|这这|那那|就就|你你|他他|对对|不不|的的)")


def source_mode(text):
    """猜这段是手打的还是语音转的——**只在有强证据时写，认不出就留空**。

    依据是木木当场划的两半：手打错在同音别字，语音错在重复字（我我我、是是不是）。
    所以只认重复字：同一段里出现两种以上不同字的重叠，判 dictation；否则留空。
    这是机械判据，不是理解；判不出来比判错强，所以门槛故意设高（≥2 种）。
    """
    if not text:
        return ""
    kinds = {m.group(1) for m in RE_DUP_MARK.finditer(text)}
    return "dictation" if len(kinds) >= 2 else ""


# ---------------------------------------------------------------- 对外：一段话 → 元数据

def annotate(text, stamp=None):
    """一段原文 → 元数据（小句、时间锚、来源、拼音占位）。原文不改一个字。"""
    s = text or ""
    _cut = cut(s)
    clauses = []
    for c in _cut:
        clauses.append({"text": c, "question": is_question(c), "slots": slots_of(c)})
    anchor = resolve_time(lead_time(clauses[0]["text"] if clauses else s), stamp)
    if anchor.get("label"):
        anchor["from"] = "text"          # 文字里认出来的，基准是段头那天
    else:
        # 段里没有时间词，不等于没有时间锚：段头那个时间戳就是这段被记下来的时刻，
        # 那是已经发生的事实，不是猜的。标 from=header 跟「文字里认出来的」分开，
        # 谁要用的话一眼能分出哪个是文本证据、哪个是记录时刻。
        anchor = {"label": "", "dates": None, "hours": None, "pos": None, "from": "header"}
        if stamp:
            try:
                anchor["dates"] = [datetime.date(int(stamp[0:4]), int(stamp[5:7]),
                                                 int(stamp[8:10])).isoformat()]
            except Exception:
                anchor["dates"] = None
    return 回话.字典({"clauses": clauses, "time_anchor": anchor, "mode": source_mode(s),
                      "phon": ""},                             # 拼音串这一轮只留字段，音码下一轮做
                     warn=getattr(_cut, "warn", None) or [])   # cut 的 warn（词表没找到）别吞


def clause_line(c):
    """小句的紧凑文本形式（落盘/调试用，不参与检索）。"""
    return c["text"]
