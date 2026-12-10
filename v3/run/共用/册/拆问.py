# coding: utf-8
# DECISION: 一句话拆两遍——我先切成几问，再交分词器切词 | when: 2026-11-17 04:56 | cause: 木木说「我的问题倒到你的脑子里边，你过一遍做一次拆分，然后再由分词器再拆分，一个问题要拆两遍」
"""拆问：他的原话先由我拆一遍，再交分词器（切词）拆第二遍。

木木 2026-11-17 04:56 的原话：「我的问题倒到你的脑子里边，你过一遍啊后将它做一次
拆分，然后再由分子器再进行拆分。所以总共其实我问的一个问题要拆两遍的。」

这一层只干第一遍：
    正字 → 按标点/停顿/连接词切 → 去口癖 → 太长的按对比词补一刀 → 去重
每一问再交给 `切词.terms` 切第二遍，两遍的结果都留在返回里，谁也别替谁干。

只 return、不 print、不调模型、不查库（只读 说法对照表.tsv 那一张）。
"""
import re

from . import 切词

# 口癖：只在片段首尾去，句子中间的「当时」不许动——它是时间词，动了时间轴那条腿就瞎了。
口癖 = ("我记得", "你还记得吗", "你还记得不", "你记不记得", "记不记得", "你还记得",
       "对不哈", "对吧", "你知道吗", "你懂吗", "明白我意思吗", "懂我意思吗",
       "你明白我意思吧", "我跟你讲", "就是说", "话说", "嗯", "哎", "哦", "额", "啊")

# 连接词：他连着说几件事的时候，这些词后面跟着的一般是另一问。
连接 = ("还有", "以及", "然后", "另外", "再就是", "同时", "而且", "顺便问一下", "顺便")

# 对比词：一句里把两样东西摆在一起比，多长都该在这儿断一刀。
对比 = ("跟", "和", "与", "还是")

# 问法尾巴：断了以后把「是一个东西吗」这种尾巴摘掉，留下的是可真搜的名词短语。
尾问 = re.compile(r"(?:是不是同一个东西|是不是同一个|是不是一样|是一个东西|是一个|一样吗|"
                  r"是不是|有没有|写过吗|说过吗|聊过吗|发生过吗|记得吗|吗|呢)\s*$")

# 标点/停顿的刀。「Python API 是否支持 PDF」原来在这里被空格拆成四片，
# 第一遍就破坏了问意（2026-12-03 全审第 37 条）：空格不再无条件当刀，
# 英文术语内部的空格先护住，只在中文与英文的交界按词边界断。
RE_刀 = re.compile(r"[，。！？；、,.!?;~～…]+|\s+")
# 两个 ASCII 词之间的空格 = 英文短语内部，不是分隔；[ \t] 只管空格/制表符，换行照旧断。
RE_英内空 = re.compile(r"(?<=[0-9A-Za-z])[ \t]+(?=[0-9A-Za-z])")
_护空 = "\u0000"
RE_空 = re.compile(r"\s+")

# 太长才补刀：短句里「和」多半是名词的一部分（「悬浮球和桌面宠物融合」就是一件事）。
长 = 26


def _表():
    """读说法对照表：他说的 → 我起的。表坏了就当空表，不抛。"""
    try:
        import os
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "说法对照表.tsv")
        out = []
        with open(p, encoding="utf-8") as f:
            for ln in f:
                if not ln.strip() or ln.startswith("#"):
                    continue
                c = ln.rstrip("\n").split("\t")
                if len(c) >= 3 and c[0] and c[1] and c[0] != "他说的":
                    out.append((c[0], c[1]))
        return out
    except Exception:          # noqa: BLE001 —— 表读不到不许把拆问带崩
        return []


def 正字(s):
    """把「他说的」换成「我起的」：智普→智谱、该法→改法。长的先换，免得短的先吃。"""
    t = str(s or "")
    for 旧, 新 in sorted(_表(), key=lambda kv: -len(kv[0])):
        if 旧 in t:
            t = t.replace(旧, 新)
    return t


def _洗(s):
    """去首尾口癖、去尾巴上的「的/了」、去残留标点。只动首尾，不动中间。"""
    t = str(s or "").strip()
    # 只护英文术语内部的空格：其余空格照旧当标点去掉（2026-12-03 全审第 37 条）。
    t = RE_英内空.sub(_护空, t)
    t = RE_刀.sub("", t)
    t = t.replace(_护空, " ")
    t = RE_空.sub(" ", t).strip()
    改 = True
    while 改 and t:
        改 = False
        for w in 口癖:
            if t.startswith(w):
                t = t[len(w):].strip()
                改 = True
            if t.endswith(w):
                t = t[: -len(w)].strip()
                改 = True
    if len(t) > 3 and t.endswith(("的", "了")):
        t = t[:-1]
    # 「任务清单跟我」这种，对比词和人称被空格留在了尾巴上——摘掉，它们只是接头。
    for 尾 in ("我们", "我", "你"):
        if len(t) > len(尾) + 1 and t.endswith(尾):
            t = t[: -len(尾)].strip()
            break
    if len(t) > 2 and t.endswith(对比):
        t = t[:-1]
    # 开头的「我们/我/你」不进词表：它指的是说话人，不指向记忆里的哪件事。
    for 人 in ("我们", "我", "你"):
        if len(t) > 4 and t.startswith(人):
            t = t[len(人):].strip()
            break
    return t.strip(" 　")


def _一刀(段):
    """连接词、对比词各补一刀；短的段不再补（免得把一件事切成两半）。"""
    out = [段]
    for w in 连接:
        nxt = []
        for p in out:
            nxt.extend(x for x in p.split(w))
        out = nxt
    for p in list(out):
        if len(p) <= 长:
            continue
        for w in 对比:
            if w in p:
                a, _, b = p.partition(w)
                if len(a) >= 2 and len(b) >= 2:
                    out.remove(p)
                    out.extend([a, b])
                    break
    return out


def _摘尾问(s):
    """「…是一个东西吗」→ 「…」；摘掉的尾巴记在 见 里，供上层说清这是比较题。"""
    见 = []
    t = s
    while True:
        m = 尾问.search(t)
        if not m or m.start() == 0:
            break
        见.append(m.group(0).strip())
        t = t[: m.start()].strip()
        if len(t) < 2:
            break
    return t, 见


def _切段(q):
    """第一刀：按标点/停顿切，但英文术语里的空格不是刀。

    「Python API 是否支持 PDF」不再拆成 Python / API / 是否支持 / PDF 四片：
    Python 与 API 之间是一个英文短语内部的空格，护住；中英交界处照旧按词边界断，
    得到 Python API / 是否支持 / PDF 三片。换行、制表符以外的中文间隔照常切。
    """
    t = RE_英内空.sub(_护空, str(q or ""))
    出 = []
    for p in RE_刀.split(t):
        p = RE_空.sub(" ", p.replace(_护空, " ")).strip()
        if p:
            出.append(p)
    return 出


def 拆(原话):
    """他的原话 → 几问（第一遍，我拆）；每一问带上分词器切的词（第二遍）。"""
    q = str(原话 or "").strip()
    原 = q
    q = 正字(q)
    粗 = []
    for 段 in _切段(q):
        for p in _一刀(RE_空.sub(" ", 段).strip()):
            粗.append(p)
    问们, 见 = [], set()
    尾 = []
    for p in 粗:
        p = _洗(p)
        p, t = _摘尾问(p)
        尾.extend(t)
        p = _洗(p)
        if len(p) < 2 or p in 见:
            continue
        词 = 切词.terms(p)
        内容 = [w for w in 词 if len(w) >= 2 and not 切词.is_func_word(w)]
        # 切词把「改法」这类短词切成单字时词表会是空的——只要这一问本身不是纯语气词，
        # 就留着（第二遍切不出来是分词器的事，不该把这一问整条丢在门口）。
        if not 内容 and 切词.is_func_word(p):
            continue
        if not 内容:
            内容 = [p]
        见.add(p)
        问们.append({"问": p, "词": 词, "内容词": 内容[:6]})
    if not 问们 and 原:
        词 = 切词.terms(原)
        问们 = [{"问": 原, "词": 词, "内容词": [w for w in 词 if len(w) >= 2][:6]}]
        注 = "拆不出更细的，整句当成一问（这一步本来就该继续拆，别拿它当终点）。"
    else:
        注 = "第一遍：我把它拆成 %d 问；每问后面那串词是分词器切的第二遍。" % len(问们)
        if 尾:
            注 += " 尾巴上的「%s」是比较题的问法，不当关键词。" % "」「".join(dict.fromkeys(尾))
        # 比较题（「是不是一个东西」）：光把尾巴摘掉，问句就没了「比什么」。
        # 说法表里「一个东西 → 同一个文件」这一行是拿来干这个的——把它接在最具体的那一问
        # 后面，排在头一个搜（具体的先走，泛的在后，先到先停才不会停在「任务清单」这种大词上）。
        for t in dict.fromkeys(尾):
            换 = 正字(t)
            if 换 != t and len(换) >= 2 and 问们:
                合 = "%s %s" % (问们[0]["问"], 换)
                词 = 切词.terms(合)
                问们.insert(0, {"问": 合, "词": 词,
                                "内容词": [w for w in 词 if len(w) >= 2 and not 切词.is_func_word(w)][:6]})
                注 += " 比较题补了一问「%s」（尾巴按说法表换成我起的叫法）。" % 合
                break
    # 具体的先走、泛的在后：先到先停的时候，才不会停在「任务清单」这种大词上。
    问们.sort(key=lambda e: -len(e["问"]))
    return {"原话": 原, "几问": 问们, "注": 注}


def 嚼多(原话, 告警=None):
    """第一遍拆完，每一问交 咀嚼.嚼 一次；返回 [嚼过的 dict, …]。"""
    from . import 咀嚼
    return [咀嚼.嚼(x["问"], 告警=告警) for x in 拆(原话)["几问"]]
