# coding: utf-8
# 老判卷链的残留（2026-11-23 木木 04:03 定稿）：出卷—看卷—收卷退场后这里已无入口，
# 只因 ``work\\`` 里的旧脚本（查-可审.py 等）还 import 才留着，别再往这儿加新调用。
# DECISION: 判卷的 看／收 只通过这一件读写卷子；卷面三行定形状，改一个字等于换了一种卷子 | when: 2026-11-14 | cause: 从老 判卷.py 和 一-归属.py 拆出的读写件，判据（段头、现在挂：、→、长名优先）一个字没动，只把路径换成问 路径
"""卷子：待判卷怎么读、真表怎么扫、判出来的那一段怎么写一张段卡。

从老 ``判卷.py`` 和 ``一-归属.py`` 里拆出来的读写件，判据（段头、「现在挂：」、「→」、
认格按名字最长优先）一个字没动，只把路径换成问 ``共用.册.路径``。
"""
import os
import pathlib
import re

from 共用.册 import 路径

# 卷面格式（三行定形状，改一个字就等于换了一种卷子）
段头 = re.compile(r"^##\s+\d+\.\s+(\d{4}-\d{2}-\d{2})\s+(\S+)\s*$")
挂了 = re.compile(r"^现在挂：(.+)$")
答线 = re.compile(r"^→\s*(.*)$")


def 卷目录():
    return 路径.重审卷()


def 已判目录():
    return 路径.重审已判()


def 待上架():
    return 路径.待上架()


def 待判卷():
    """待判目录下顶层那几张 .md（已判是子目录，不算）。"""
    d = str(卷目录())
    if not os.path.isdir(d):
        return []
    return [os.path.join(d, n) for n in sorted(os.listdir(d))
            if n.endswith(".md") and os.path.isfile(os.path.join(d, n))]


def 读卷(路):
    """回 [(天, 段, [现在挂的格], 答案原文)]，答案空串就是还没判。"""
    with open(路, encoding="utf-8", errors="replace") as f:
        行们 = f.read().splitlines()
    出 = []
    现 = None
    for 行 in 行们:
        m = 段头.match(行.strip())
        if m:
            现 = [m.group(1), m.group(2), [], ""]
            出.append(现)
            continue
        if 现 is None:
            continue
        m = 挂了.match(行.strip())
        if m:
            现[2] = [x.strip() for x in m.group(1).split("、") if x.strip()]
            continue
        m = 答线.match(行.strip())
        if m:
            现[3] = m.group(1).strip()
    return [tuple(x) for x in 出]


def 认格(答案, 名单):
    """从判词里认出格名：按名字长度从长到短找，长的优先（免得短名把长名吃掉）。

    2026-12-01 全审第 6 步第 2 条：原来只按长度排序、命中后不消耗已匹配的那截文本，
    「工具/侧键」和「工具」会被同时收进来。现在长的认走之后把那截剪掉，短的再找。
    """
    出 = []
    余 = str(答案 or "")
    for 格 in sorted(名单, key=len, reverse=True):
        if 格 in 余 and 格 not in 出:
            出.append(格)
            余 = 余.replace(格, "　")
    return 出


def 真表():
    """{架: [格, …]}：抽屉树里那两层目录就是真表（沙箱\\抽屉，跟生成器落快捷方式同一棵树）。"""
    表 = {}
    根 = str(路径.快捷方式树())
    if not os.path.isdir(根):
        return 表
    for 架 in sorted(os.listdir(根)):
        架路 = os.path.join(根, 架)
        if not os.path.isdir(架路) or 架.startswith("."):
            continue
        格们 = []
        for 格 in sorted(os.listdir(架路)):
            if os.path.isdir(os.path.join(架路, 格)) and not 格.startswith("."):
                格们.append("%s/%s" % (架, 格))
        表[架] = 格们
    return 表


def 真表格():
    """摊平成一张「架/格」清单，收卷认格用它。"""
    出 = []
    for 格们 in 真表().values():
        出.extend(格们)
    return 出


段目录名 = re.compile(r"^(\d\d)\.(\d\d)-(\d\d)\.(\d\d)$")


def _分钟(时分):
    a, b = 时分.split(":")[:2]
    return int(a) * 60 + int(b)


def _覆盖页(天, 段):
    """这一段盖住哪几页：[(目录名, 对话页绝对路径), ...]，按起点排。

    页的切法跟柜里记的段不总是一刀齐——老段是「00:22-02:12」，页却切成
    「00.22-00.36」「01.38-02.11」两页。所以按**时间范围**兜，不按全名对：
    只要页的 [起, 止) 跟段的 [起, 止) 有重叠，就算这一段的页。零长度的假页
    （「05.29-05.29」这种）不算。
    """
    try:
        起, 止 = str(段).split("-")
        起分, 止分 = _分钟(起), _分钟(止)
    except Exception:
        return []
    d = str(路径.记忆() / str(天))
    if not os.path.isdir(d):
        return []
    出 = []
    for 名 in sorted(os.listdir(d)):
        m = 段目录名.match(名)
        if not m:
            continue
        a = int(m.group(1)) * 60 + int(m.group(2))
        b = int(m.group(3)) * 60 + int(m.group(4))
        if b <= a or b <= 起分 or a >= 止分:
            continue
        页 = os.path.join(d, 名, "%s-对话.md" % 名)
        if os.path.isfile(页):
            出.append((名, 页))
    return 出


def 页路径(天, 段):
    """这一段原文页在哪：记忆\\<天>\\<时.分-时.分>\\<同名>-对话.md。

    名字一刀齐的（当日刚切的段）直接命中；命中不了就退回这一段的头一页，
    让「原文页」那一行至少指得着真文件。
    """
    目录名 = str(段).replace(":", ".")
    p = 路径.记忆() / str(天) / 目录名 / ("%s-对话.md" % 目录名)
    if os.path.isfile(str(p)):
        return p
    页们 = _覆盖页(天, 段)
    if 页们:
        return pathlib.Path(页们[0][1])
    return p


def 原文页(天, 段):
    """写进段卡的那一行「原文页」：相对工作区根的写法（记忆/…），跟老版一字不差。"""
    p = 页路径(天, 段)
    try:
        return p.relative_to(路径.根()).as_posix()
    except ValueError:
        return p.as_posix()


def 读节选(天, 段, 长=3000):
    """读这一段原文页的开头（出卷要抄的节选）；回 (正文, 毛病)。

    毛病跟老 ``一-归属.读段`` 两种写法一字不差：页不在 = 「对话页不在」，
    页在但读不动 = 「读不动：<原因>」。空串一律只写「对话页不在」会把读不动
    误报成页不在（复审第 6 条），所以原因必须带回来。

    一段可能盖着好几页（页切得比段细，见 ``_覆盖页``）：按起点顺序拼起来再截。
    零长度假页跳掉，拼完一个字没有也算「对话页不在」。
    """
    页们 = _覆盖页(天, 段)
    if not 页们:
        精确 = 页路径(天, 段)
        # 名字不齐但尺寸零的假页也会走这儿：先看它到底在不在
        if os.path.isfile(str(精确)):
            页们 = [(精确.parent.name, str(精确))]
        else:
            return "", "对话页不在"
    头, 尾 = [], []
    for _, p in 页们:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                头.append(f.read(长))
        except Exception as e:
            尾.append("读不动：%s" % e)
        if sum(len(x) for x in 头) >= 长:
            break
    正文 = "\n\n".join(头)[:长]
    if not 正文.strip():
        return "", (尾[0] if 尾 else "对话页不在")
    return 正文, ""


def 写卡(天, 段, 判格, 挂格, 坐, 长=400, 轮=None):
    """判出来的那一段，写成一件东西交给投递。内容只抄原文页开头，不重新编。

    轮：这一段里的第几轮（一轮＝他问＋我答）。针上有轮号就抄进卡里，踩落针时
    拿它当锚；没有就不写这一行（踩读到 None，落针不记轮）。
    """
    页 = 原文页(天, 段)
    节 = ""
    路页 = 页路径(天, 段)
    if os.path.isfile(str(路页)):
        try:
            with open(str(路页), encoding="utf-8", errors="replace") as f:
                节 = f.read()[:长].strip()
        except Exception:
            节 = ""
    台 = str(待上架())
    os.makedirs(台, exist_ok=True)
    路 = os.path.join(台, "二夏-段卡-%s-%s.md" % (天, str(段).replace(":", ".")))
    行们 = ["# %s %s" % (天, 段), "",
            "- 坐标：%s" % 坐,
            "- 我判：%s" % 判格,
            "- 账上原挂：%s" % ("、".join(挂格) or "（没挂）"),
            "- 原文页：%s" % 页, "",
            "## 节选", "", 节 or "（原文页读不到）", ""]
    if 轮 is not None:
        行们.insert(6, "- 轮：%d" % int(轮))
    with open(路, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(行们))
    return 路
