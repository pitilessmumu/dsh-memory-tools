# -*- coding: utf-8 -*-
# DECISION: 归属判据只有四条、只此一份，要判是谁说的话就 import 它 | when: 2026-11-07 22:05（起点） | cause: cut-origin.py 只认 '[SWITCHMAN:' 一个前缀，到线作业单首行是 '[程序]'、标记在第二行，startswith 全线失效，11-06 有 22 条作业单（约 2.33 万字）被切成「[打] 木木」
# DECISION: 换壳注入块单列一类，按首行【…】标题或「你是二夏，接着…」判，不按含这句话判 | when: 2026-11-09 05:40 | cause: 注入块 kind=user、既不是自家前缀也不是作业单，全库 27 条被当成他的话；11-06 03:13:08 那条 1900 字注入块把整页判成空壳
"""消息归属判据的唯一出处：这一条到底是不是木木说的。

判据四条，缺一不可：
    1) source.kind ∈ HUMAN_KINDS          —— 谁投的
    2) 正文不以 PROGRAM_PREFIX 开头        —— 程序投的什么（自家标记、到线作业单）
    3) 正文不以 SUBAGENT_PREFIX 开头       —— 子代理的转述（2026-11-08 加）
    4) 正文不是换壳注入块                  —— 首行是带结构的【…】标题行（日期时刻或注入小节），
                                              或开口就是「你是二夏，接着…」

只判这四条。谁要判归属就 import，不许再抄一份。

来由一（2026-11-07 22:05）：cut-origin.py 只写了 '[SWITCHMAN:' 一个前缀，
last-wood-line.py 写了两个（多一个 '[程序]'）。到线作业单的首行正好是
    `[程序] 这条不是木木发的，是 switchman 插件在上下文到线那一步自动投下来的作业单。…`
`[SWITCHMAN:RESERVE]` 在第二行，于是 startswith 全线失效 —— 11-06 有 22 条作业单
（约 2.33 万字）被切成「[打] 木木」，散在 18 个原文页里。

来由二（2026-11-09 05:40）：换壳注入块（给新壳送料的那一份）也是 kind=user，
首行是 `【11-06 03:13 · V3 两条交接路的真跑验收】`，或直接开口「你是二夏，接着上一个会话干」。
它既不是自家前缀也不是作业单，一直被判成他的话 —— 全库 27 条（11-01 11 条、
11-02 7 条、11-04 2 条、11-05 1 条、11-06 6 条）。11-06 03:13:08 那条最典型：
1900 字注入块当了他的开场，老空壳判据数出「木木 2 条」，把整页判成空壳。

同一句话两种口径，靠读代码是看不出来的（各写一套，都「看起来对」）。
所以除了合并到这里，还配了 check-attrib.py 专门抓「又有人把判据抄了一遍」：
它扫自己所在目录的 *.py，谁在 attrib.py 之外再写 '[SWITCHMAN:' / '[程序]' /
'Background subagent' 就报红。

分叉记（2026-11-09 06:45 查出来的）：这套判据一度岔成两条支——线上那版只认
「注入块」，工地那版只认「子代理回执」，各缺一条。线上 build-pages.py 还在
`from attrib import is_program, is_subagent`，所以那一支一 import 就 ImportError。
两条判据本来就是两回事，必须同住一份，不许再拆。
"""

import re

# 木木亲口说的两类：键盘打的、语音转的
HUMAN_KINDS = ('user', 'dictation')

# 程序自己投的，哪怕 kind=user 也不算他说的
# '[SWITCHMAN:' —— 换壳、水位线、到线提醒、轴补写等自家标记
# '[程序]'       —— 到线作业单首行（标记在第二行，躲过了前一个前缀）
PROGRAM_PREFIX = ('[SWITCHMAN:', '[程序]')

# 子代理投回来的结束回执（2026-11-08 加）。正文首行是
#   `Background subagent <uuid> finished and will do no further work …`
# 后面跟 `Its closing message:` 和它自己的收尾话。这不是木木说的，也不是程序通知：
# 是子代理看完之后的转述，属证据不属记忆。单独一类，因为要能单独查、
# 又要能单独从常规检索里排掉；混进「程序」就查不清是谁说的话了。
SUBAGENT_PREFIX = ('Background subagent',)

# 换壳注入块的两副面孔：首行是个【…】标题（且带真结构），或者第一句就是「你是二夏，接着…」。
# 不按「含这句话」判：他自己粘过那块料来问我（首行是他自己说的话），那条得算他的话。
INJECT_SENTENCE = '你是二夏，接着'

# 注入块标题行的硬结构：【MM-DD HH:MM · 主题】——日期和时刻是壳进门时程序印的，
# 人随手打一句「【今天的计划】」凑不出这个形状。
_INJECT_TITLE = re.compile(r"^【\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2}\s*·\s*\S.*】$")
# 注入块正文里固定出现的小节标记（inject.py 打的那几个）；同时见到两个才算结构证据。
_INJECT_SECTS = ("【我是谁】", "【跟谁说话】", "【这壳要接着办的事】",
                 "【现在到哪儿了】", "【记哪些规矩】")


def matched_prefix(text):
    """正文以哪个程序前缀开头；不是程序投的返回 ''。"""
    t = (text or '').lstrip()
    for p in PROGRAM_PREFIX:
        if t.startswith(p):
            return p
    return ''


# 换壳注入块「标题行」那一支的长度下限（2026-11-30 加，见 _head_is_title）。
INJECT_TITLE_MIN = 300


def _head_is_title(text):
    """首行整行都是【…】，而且带注入块的真结构——不再只看首行符号加长度。

    2026-11-30 修（外审扩展第 6 条）：原来只要首行是【…】就判成注入块，于是他自己发
    「【今天的计划】\\n我们接着做昨天的事情。」也被从人话里剔出去，于是补了一道长度下限。
    2026-12-03 全审第 5 条：长度不是结构——他自己写三百字以上、又拿【】开头的仍会被误删。
    现在要结构或标记：标题行是 `【MM-DD HH:MM · …】`，或正文里至少两个注入小节标记，
    或标题之后紧接「你是二夏，接着…」。长度下限保留，只当附加门槛（真注入块都上千字）。
    """
    t = (text or '').lstrip()
    if not t or len(t) < INJECT_TITLE_MIN:
        return False
    first = t.splitlines()[0].strip()
    if not (first.startswith('【') and first.endswith('】')):
        return False
    if _INJECT_TITLE.match(first):
        return True
    if sum(1 for s in _INJECT_SECTS if s in t) >= 2:
        return True
    余下 = "\n".join(t.splitlines()[1:]).lstrip()
    return 余下.startswith(INJECT_SENTENCE)


def inject_mark(text):
    """是换壳注入块就返回怎么认出来的（'标题行' / '开口句'），否则返回 ''。"""
    t = (text or '').lstrip()
    if t.startswith(INJECT_SENTENCE):
        return '开口句'
    if _head_is_title(t):
        return '标题行'
    return ''


def is_program(text):
    """这一条是不是程序投的（自家标记、到线作业单、换壳注入块）。"""
    return bool(matched_prefix(text)) or bool(inject_mark(text))


def is_subagent(text):
    """正文是不是子代理投回来的结束回执。"""
    t = (text or '').lstrip()
    return any(t.startswith(p) for p in SUBAGENT_PREFIX)


def is_human(kind, text):
    """kind 是木木的两类、正文既不是程序投的也不是子代理转述 —— 才算他的话。"""
    return kind in HUMAN_KINDS and not is_program(text) and not is_subagent(text)
