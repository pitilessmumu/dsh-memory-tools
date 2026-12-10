# -*- coding: utf-8 -*-
# DECISION: 生僻字词典单独立一份正本（自家造的称呼、行话），切词和判闲话都读它 | when: 2026-11-16 | cause: 木木 20:02「先把生僻字词典给它造出来，越往后越容易出这种问题」——判闲话用的是定位.py 那三十来字硬写的动词表，切词用的又是词表.txt，两份各说各的，压缩/回老壳/门房这些词两边都漏
"""生僻字词典：我们自己造的那些词（称呼、行话、牌子、代号）。

为什么要单独一份：词表.txt 是「切词用的专名表」，定位.py 的 RE_ACT 是「判闲话用的动词表」。
两份都是别人不知道的词，但各写各的，新造一个词要改两个地方，谁也没改——2026-11-16 就漏成
「昨天压缩为什么退 5」被判成闲话、直接闭嘴。

现在这一份是那两处的共同底账：一行一个词，三栏（词 / 来源 / 记上的日子）。
来源只认三种说法：手补（我按木木的话补的）、正本（从抽屉/轴/报表里捞出来的）、造新词（当天新造的）。
只做机械匹配，不猜、不补同义、不拿模型扩写——这不是同义词库，是「这些字连在一起是一个词」的名单。

读法两条：
  一、载() 每次都现读盘，不缓存——词典是活的，改一行就该立刻生效；
  二、有(句) 只回命中到的词，按长短从长到短挑（长的先认，「回老壳」先于「老壳」）。
"""
import os

from . import 路径, 回话

词 = "词"
来 = "来源"
日 = "记上"
三栏 = (词, 来, 日)


def 路():
    """词典落在词表旁边（同一层、同一份仓）：问 路径.词表() 要目录，名字只在这一处写。"""
    return os.path.join(os.path.dirname(路径.词表()), "生僻字词典.tsv")


def 载(路们=None, 告警=None):
    """读成一张表：[{词/来源/记上}]。

    读不到、行坏了，一律当没有那一行，不抛——词典是加速件，不该把检索链带崩。

    2026-12-03 全审第 37 条：文件坏编码原来会把 UnicodeDecodeError 直接抛到上层，
    整条检索链跟着断。现在先按 UTF-8 严格解；解不开就按替换字符降级读，
    并往 告警 里报一句（没人收就丢掉，跟册里其它诊断同一个口径）。
    """
    p = 路们 or 路()
    try:
        with open(p, "rb") as f:
            原始 = f.read()
    except OSError:
        return []
    try:
        文 = 原始.decode("utf-8")
    except UnicodeDecodeError as e:
        文 = 原始.decode("utf-8", "replace")
        回话.记(告警, "生僻字词典不是干净的 UTF-8（第 %d 字节附近解不开），"
                      "坏字节已按替换字符降级读取" % e.start)
    行们 = 文.splitlines()
    出 = []
    for 行 in 行们:
        s = 行.strip()
        if not s or s.startswith("#"):
            continue
        栏 = [x.strip() for x in s.split("\t")]
        if len(栏) < 2 or not 栏[0]:
            continue
        出.append({词: 栏[0], 来: 栏[1], 日: (栏[2] if len(栏) > 2 else "")})
    return 出


def 词们(路们=None, 告警=None):
    """只要词，去重，长的排前面（最长匹配先认长的）。"""
    见 = []
    for x in 载(路们, 告警=告警):
        if x[词] not in 见:
            见.append(x[词])
    return sorted(见, key=lambda w: (-len(w), w))


def 有(句, 路们=None, 告警=None):
    """这句话里出现了词典里的哪些词（去重，长的在前）。

    单字的词一概不认：一个字说不了是我们自造的词，认了就是满地噪音。
    """
    q = 句 or ""
    中 = []
    for w in 词们(路们, 告警=告警):
        if len(w) < 2 or w in 中:
            continue
        if w in q:
            中.append(w)
    return 中


def _末尾缺换行(p):
    """旧件最后一个字节不是换行就返回 True；空件或读不到不算缺。

    2026-12-03 全审第 37 条：直接 "a" 追加时，旧件末尾没换行会把新词粘在最后一行上，
    读的时候这一行既不是旧词也不是新词，等于新词白写。
    """
    try:
        with open(p, "rb") as f:
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                return False
            f.seek(-1, os.SEEK_END)
            return f.read(1) not in (b"\n", b"\r")
    except OSError:
        return False


def 补(新们, 来源="手补", 日子="", 路们=None, 告警=None):
    """往词典追加：已经有的词不再写第二遍，回 (新写几个, 跳过几个, 词典路)。"""
    p = 路们 or 路()
    已有 = {x[词] for x in 载(p, 告警=告警)}
    收, 跳 = [], 0
    for w in (新们 or []):
        s = (w or "").strip()
        if not s:
            continue
        if s in 已有 or s in 收:
            跳 += 1
            continue
        收.append(s)
    if 收:
        加首行 = not os.path.isfile(p)
        with open(p, "a", encoding="utf-8") as f:
            if not 加首行 and _末尾缺换行(p):
                f.write("\n")
            if 加首行:
                f.write("# %s\t%s\t%s\n" % 三栏)
            for w in 收:
                f.write("%s\t%s\t%s\n" % (w, 来源, 日子))
    return (len(收), 跳, p)
