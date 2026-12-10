# -*- coding: utf-8 -*-
# DECISION: 事标题与自述句的生成点收进一册，挂日审，不挂压缩刀 | when: 2026-11-29 | cause: 木木 2026-11-27 00:12 定的「派生件必须先答三问、重活挂日审」；两样都只有读没有写，检索里那两路等于瞎的
"""派生件：事标题（topics.md）与自述句（selfdesc.json）的唯一生成点。

两样都跟着语料走，自己不产事实，所以只有一条路：从语料推、只认缺的和变了的，不凭模型编。

三问的答案（木木 2026-11-27 00:12 定，缺一条就不许开这一件）：
  一、源头是哪份真数据：
      事标题 ← ``sandbox-v3\\origin\\corpus\\<sid>.md`` 的会话头和段头（会话号、标题、段号）。
      自述句 ← 同一份语料里每个长段的正文（首句截取，不调模型、不编）。
  二、挂在哪件事上、谁在那一刻更新它：
      日审那一趟（``run\\日审-重建.py``，重建/清箱之后）。压缩刀只垒暂存箱，不碰这里。
  三、过没过期拿什么判：
      语料比它新（段数/会话数对不上）就补；自述还拿当前首句跟表里那条比，变了就重算。

幂等与不覆盖手改：
  · 事标题只追加语料里有、事表里没有的会话；已有会话只接未覆盖的尾巴。
    已有条目的 seq 断号 —— 拿「最大 b + 1」接会把断号盖过去，所以那一本整本不接；
    区间认不出、跨会话号 —— 整趟不写、报出来。
  · 自述句缺的补；锚已经在表里的，拿源文当前的首句跟它比，变了就重算（源文重切之后
    旧自述不能留着冒充）；比不出来或没变的照旧不动。
    JSON 读坏、值不是字符串 —— 同样整趟不写、报出来。
  · 语料有一份读不动：记进 漏、报出来，照能读的写，但这一趟的 成 是 False——
    漏了源就不许报「全成」（2026-12-03 全审第 1 条）。

跑法（一般由日审代跑；也可单跑看数，PYTHONPATH 指向 v3）：
  python -m 共用.册.派生件 --看
  python -m 共用.册.派生件 --写
退出码：0 成了（或没有可补的）；1 判不清、没写，或有源读不动、没全成；2 参数不对。
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path

from . import 路径, 切词

# 自述句只给长段配：短段本来就不吃亏，铺满会把每问的重排翻一倍（见 自述.py 的说明）。
最长段 = 72
最短段 = 240
最短句 = 18

_SEG = 切词.SEG_RE
_会话头 = re.compile(r"^#\s+([0-9a-f]{6,})\s*\|\s*(.*?)\s*\|\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s*$")


def _今天(现在=None):
    现在 = 现在 or datetime.datetime.now()
    return 现在.strftime("%Y-%m-%d")


def _短题(文, 上限=30):
    """一句给人看的短题：取首句，压到一行，超了截断。"""
    s = _首句(文, 上限=上限)
    s = re.sub(r"\s+", " ", s).strip()
    return s or "（无题）"


def _首句(文, 上限=最长段):
    """从正文里取一句人话：去代码块/链接/符号，按句号断，够长就停。

    这是「首句截取」，不是模型改写——生成物里不掺推断。第一条目的就是让短句
    尺度上的重排有东西可比（原文长段对问题分不开，短句能分开）。
    """
    t = str(文 or "")
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"^[ \t]*#+[ \t]*", "", t, flags=re.M)
    t = re.sub(r"^[ \t]*[-*>·•]+[ \t]*", "", t, flags=re.M)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return ""
    句们 = re.split(r"(?<=[。！？!?；;])", t)
    出 = ""
    for 句 in 句们:
        出 += 句
        if len(出) >= 最短句:
            break
    出 = 出.strip()
    if len(出) > 上限:
        出 = 出[:上限 - 1].rstrip("，,、；;：: ") + "…"
    return 出


# ---------------------------------------------------------------- 扫语料

def 扫语料(语料目录=None):
    """读语料 → {"会话": [...], "锚": {anchor: 段}, "漏": [读不动的源]}。

    只认「# <会话号> | 标题 | 日期」这种会话件；日期件（段头以 ## 开头）、规矩件
    （ac 开头但同样是普通语料，按会话件认也不影响——它头一行就是那种格式）照常读。
    段以 SEG_RE 为界，正文原样。

    读不动的源不静默丢：记进 漏（件名 + 异常类型），由调用方报出来。以前这里
    悄悄 continue，干跑照样回「全成」——漏了几份源没人知道（2026-12-03 全审第 1 条）。
    """
    目录 = Path(语料目录) if 语料目录 is not None else 路径.语料()
    会话们 = []
    锚 = {}
    漏 = []
    for f in sorted(目录.glob("*.md")):
        try:
            行们 = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as e:
            漏.append({"件": f.name, "因": type(e).__name__})
            continue
        if not 行们:
            continue
        m = _会话头.match(行们[0].strip())
        if not m:
            continue
        sid, 标题, 起日 = m.group(1), m.group(2).strip(), m.group(3)
        段们 = []
        锚号, 类, 时, 文 = None, "", "", []
        for 行 in 行们[1:]:
            mm = _SEG.match(行)
            if mm:
                if 锚号:
                    段们.append({"锚": 锚号, "类": 类, "时": 时, "文": "\n".join(文).strip()})
                锚号, 类, 时, 文 = mm.group(1), mm.group(2), mm.group(3), []
            elif 锚号 is not None:
                文.append(行)
        if 锚号:
            段们.append({"锚": 锚号, "类": 类, "时": 时, "文": "\n".join(文).strip()})
        if not 段们:
            continue
        for d in 段们:
            d["sid"] = sid
            锚[d["锚"]] = d
        会话们.append({"sid": sid, "标题": 标题 or "（无题）", "起日": 起日,
                       "段们": 段们})
    会话们.sort(key=lambda s: (s["起日"], s["sid"]))
    return {"会话": 会话们, "锚": 锚, "漏": 漏}


def _漏话(漏, 前=4):
    """漏源那句人话：几份、哪几份、为什么。漏了就不许说「全成」。"""
    if not 漏:
        return ""
    例 = "；".join("%s（%s）" % (x.get("件"), x.get("因")) for x in 漏[:前])
    多 = (" 等 %d 份" % len(漏)) if len(漏) > 前 else ""
    return "；语料有 %d 份读不动%s：%s——这一趟不算全成" % (len(漏), 多, 例)


# ---------------------------------------------------------------- 写盘与备份

def _备份(源, 备份目录=None, 标签=""):
    """改前留底：拷到工作区备份树（跟程序改前留底同一个默认落点），回路径或空串。"""
    if not 源.is_file():
        return ""
    根 = Path(备份目录) if 备份目录 is not None else 路径.工作区备份()
    根.mkdir(parents=True, exist_ok=True)
    目 = 根 / ("派生件-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), 标签 or "留底"))
    目.mkdir(parents=True, exist_ok=True)
    dst = 目 / 源.name
    dst.write_bytes(源.read_bytes())
    return str(dst)


def _原子写(p, 文本):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    临 = p.with_name(p.name + ".tmp-%d" % os.getpid())
    with open(临, "w", encoding="utf-8", newline="\n") as f:
        f.write(文本)
    os.replace(临, p)


# ---------------------------------------------------------------- 事标题

def _读事表(p):
    """读现有事表 → {"件": [...], "问": [...], "疑": [...]}。

    会话号一律从条目右边的区间里取（``sid-001-sid-016``），不信「会话 xxx」那行——
    盘上这份有几种历史写法：`会话 xxx`、`# 会话 xxx`、还有整行漏掉的。区间里的号
    跟 ``切词.parse_topics`` 用的是同一处，所以这边只把它当分组键，不去补格式。

    「问」是读不动/认不出，整趟不写；「疑」是这一本自己的账对不上（断号、起点大过止点），
    只跳过这一本的尾巴，不影响别的会话和新会话。
    """
    件 = {}
    序 = []
    问 = []
    疑 = []
    断 = set()
    if not p.is_file():
        return {"件": [], "问": 问, "疑": 疑, "断": 断}
    try:
        行们 = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as e:
        return {"件": [], "问": ["事表读不动（%s）" % type(e).__name__], "疑": 疑, "断": 断}
    for 行 in 行们:
        m = 切词.ITEM_RE.match(行)
        if not m:
            continue
        r = 切词.RANGE_RE.search(m.group(3))
        if not r:
            问.append("第 %s 条认不出区间：%s" % (m.group(1), 行.strip()[:60]))
            continue
        sid = r.group(1)
        a, b = int(r.group(2)), int(r.group(4))
        if a > b:
            疑.append("%s 的第 %s 条起点大于止点，这一本尾巴不动" % (sid, m.group(1)))
        if r.group(3) != sid:
            疑.append("%s 的第 %s 条跨了会话号，这一本尾巴不动" % (sid, m.group(1)))
        if sid not in 件:
            件[sid] = {"sid": sid, "事": []}
            序.append(sid)
        件[sid]["事"].append({"seq": int(m.group(1)), "题": m.group(2).strip(),
                              "a": a, "b": b})
    for sid in 序:
        事 = 件[sid]["事"]
        # 只要求「并起来从第 1 段起连续」：盘上有过同一会话先细后粗两条的写法
        # （细的 1-29 分六段、末尾又追一条 1-29 总条），它们并起来是连续的，不算判不清。
        # 重叠/顺序不拦——生成只接「最大 b 之后的尾巴」，多一条冗余不影响落点。
        上 = 0
        for x in sorted(事, key=lambda y: (y["a"], y["b"])):
            if x["a"] > 上 + 1:
                疑.append("%s 的事断号（%d-%d），这一本尾巴不动"
                          % (sid, 上 + 1, x["a"] - 1))
                # 断号不等于「上+1 就能接」：中间缺的那几段没有对应的事条，
                # 照旧从最大 b 往后接等于把断号盖过去。这一本整本不接，等手补。
                断.add(sid)
            上 = max(上, x["b"])
    return {"件": [件[s] for s in 序], "问": 问, "疑": 疑, "断": 断}


def 生成事表(语料目录=None, 事表=None, 备份目录=None, 干跑=False):
    """给事表补「语料里有、事表里没有」的会话和尾巴；只追加，不覆盖。

    断号的那一本整本不接（不拿「最大 b + 1」把断号盖过去）；语料有读不动的源时
    照能读的写，但 成 是 False，话里点名漏了哪几份。
    回 {"成", "新增", "延伸", "覆盖到", "话", "问", "疑", "漏"}。
    """
    扫 = 扫语料(语料目录)
    漏 = list(扫.get("漏") or [])
    漏话 = _漏话(漏)
    成 = not 漏
    目标 = Path(事表) if 事表 is not None else 路径.话题()
    旧 = _读事表(目标)
    if 旧["问"]:
        return {"成": False, "新增": 0, "延伸": 0, "覆盖到": "",
                "话": "事表判不清，整趟不写：" + "；".join(旧["问"][:4]) + 漏话,
                "问": 旧["问"], "漏": 漏}

    已有 = {x["sid"]: x for x in 旧["件"]}
    疑 = list(旧.get("疑") or [])
    断 = set(旧.get("断") or [])
    语料数 = {s["sid"]: s for s in 扫["会话"]}
    块 = []
    新增 = 延伸 = 0
    覆盖到 = ""
    for sid, 会 in 语料数.items():
        n = len(会["段们"])
        if sid in 断:
            # 这一本的事条断号，中间缺的段认不出来；停手等手补，不照旧往后接。
            continue
        件 = 已有.get(sid)
        if 件 is None:
            a, b, 题, seq = 1, n, 会["标题"], 1
            新增 += 1
        else:
            上 = max((x["b"] for x in 件["事"]), default=0)
            if 上 > n:
                疑.append("%s 的事覆盖到 %d、语料只有 %d 段——这一本尾巴不动" % (sid, 上, n))
                continue
            if 上 >= n:
                continue
            a, b = 上 + 1, n
            题 = _短题(会["段们"][a - 1]["文"])
            seq = max((x["seq"] for x in 件["事"]), default=0) + 1
            延伸 += 1
        覆盖到 = max(覆盖到, 会["段们"][b - 1]["时"][:10])
        块.append("\n会话 %s\n%d. %s ｜ %s-%03d-%s-%03d\n"
                  % (sid, seq, 题, sid, a, sid, b))
    尾巴 = ("；另有 %d 本没动：%s" % (len(疑), "；".join(疑[:3]))) if 疑 else ""

    if not 块:
        return {"成": 成, "新增": 0, "延伸": 0, "覆盖到": "",
                "话": "事标题 更新 0 条（没有可补的）" + 尾巴 + 漏话,
                "问": [], "疑": 疑, "漏": 漏}
    if 干跑:
        return {"成": 成, "新增": 新增, "延伸": 延伸, "覆盖到": 覆盖到,
                "话": "事标题 会更新 %d 条（干跑，没写）%s%s"
                       % (新增 + 延伸, 尾巴, 漏话),
                "问": [], "疑": 疑, "漏": 漏}

    备份 = _备份(目标, 备份目录, "事表")
    旧文 = 目标.read_text(encoding="utf-8") if 目标.is_file() else ""
    if 旧文 and not 旧文.endswith("\n"):
        旧文 += "\n"
    _原子写(目标, 旧文 + "".join(块))
    return {"成": 成, "新增": 新增, "延伸": 延伸, "覆盖到": 覆盖到,
            "话": "事标题 更新 %d 条（新增 %d、接尾巴 %d），覆盖到 %s%s%s"
                   % (新增 + 延伸, 新增, 延伸, 覆盖到 or "（无）", 尾巴, 漏话),
            "问": [], "疑": 疑, "漏": 漏, "备份": 备份}


# ---------------------------------------------------------------- 自述句

def _读自述(p):
    if not p.is_file():
        return {}, []
    try:
        文 = p.read_text(encoding="utf-8")
        m = json.loads(文)
    except Exception as e:  # noqa: BLE001 —— 读坏就停手，不拿空表覆盖
        return None, ["自述句表读坏了（%s）" % type(e).__name__]
    if not isinstance(m, dict):
        return None, ["自述句表顶层不是对象"]
    坏 = [k for k, v in m.items() if not isinstance(v, str)]
    if 坏:
        return None, ["自述句表有 %d 个值不是字符串（例：%s）" % (len(坏), 坏[0])]
    return m, []


def 生成自述(语料目录=None, 自述表=None, 备份目录=None, 干跑=False, 最短=最短段):
    """给长段配一句首句自述：缺的补，锚在但源文首句变了的重算。

    回 {"成","新增","重算","覆盖到","话","问","漏","备份"}。备份那一栏不再回空串：
    真备了给路径，文件本来就不在（第一次写）给一句明说，不拿空串糊弄。
    """
    扫 = 扫语料(语料目录)
    漏 = list(扫.get("漏") or [])
    漏话 = _漏话(漏)
    成 = not 漏
    目标 = Path(自述表) if 自述表 is not None else (路径.库v3().parent / "selfdesc.json")
    旧, 问 = _读自述(目标)
    if 旧 is None:
        return {"成": False, "新增": 0, "重算": 0, "覆盖到": "",
                "话": "自述句表判不清，整趟不写：" + "；".join(问[:3]) + 漏话,
                "问": 问, "漏": 漏}

    新 = {}
    重算 = 0
    覆盖到 = ""
    for 锚, 段 in 扫["锚"].items():
        if str(段.get("类") or "") == "轴":
            continue
        # 2026-11-30 18:48（木木当场定的口径）：自述句只给**长段**配，短段不用。
        # 道理是它本来就是给长段用的第二把尺子（问句跟几百字的长段比，重排分不开，
        # 实测 0.074；跟它的第一句比能到 0.99）。短段本身就短，再给它配「自己的第一句」，
        # 等于同一段量两遍：多跑一次重排、分不涨、检索还慢。所以不论谁说的，一律看字数。
        门槛 = int(最短)
        if len(段.get("文") or "") < 门槛:
            continue
        句 = _首句(段["文"])
        if len(句) < 最短句:
            continue
        if 锚 in 旧:
            # 2026-12-03 全审第 3 条：锚在就跳过，源文重切之后旧自述会一直留着冒充。
            # 拿当前源文的首句跟表里那条比：一样就真跳过，变了就重算。
            if 旧[锚] == 句:
                continue
            重算 += 1
        新[锚] = 句
        覆盖到 = max(覆盖到, str(段.get("时") or "")[:10])

    if not 新:
        return {"成": 成, "新增": 0, "重算": 0, "覆盖到": "",
                "话": "自述句 更新 0 条（没有可补的）" + 漏话,
                "问": [], "漏": 漏}
    if 干跑:
        return {"成": 成, "新增": len(新), "重算": 重算, "覆盖到": 覆盖到,
                "话": "自述句 会更新 %d 条（其中重算 %d 条）（干跑，没写）%s"
                       % (len(新), 重算, 漏话),
                "问": [], "漏": 漏}

    备份 = _备份(目标, 备份目录, "自述句")
    if not 备份:
        备份 = "（新文件，没有旧件可备）"
    合 = dict(旧)
    合.update(新)
    文 = json.dumps(合, ensure_ascii=False, indent=1)
    _原子写(目标, 文 + "\n")
    return {"成": 成, "新增": len(新), "重算": 重算, "覆盖到": 覆盖到,
            "话": "自述句 更新 %d 条（其中重算 %d 条），覆盖到 %s%s"
                   % (len(新), 重算, 覆盖到 or "（无）", 漏话),
            "问": [], "漏": 漏, "备份": 备份}


# ---------------------------------------------------------------- 命令行

def main(argv=None):
    p = argparse.ArgumentParser(description="派生件：事标题 / 自述句（只按语料补缺/重算，不凭模型编）")
    组 = p.add_mutually_exclusive_group()
    组.add_argument("--看", action="store_true", help="干跑：只报会写几条")
    组.add_argument("--写", action="store_true", help="真写（默认也是写）")
    p.add_argument("--最短", type=int, default=最短段, help="自述句只给这么长的段配（默认 %d）" % 最短段)
    参 = p.parse_args(argv)
    干 = bool(参.看)
    坏 = 0
    for 名, fn in (("事标题", 生成事表), ("自述句", 生成自述)):
        try:
            果 = fn(干跑=干, **({"最短": 参.最短} if 名 == "自述句" else {}))
        except Exception as e:  # noqa: BLE001 —— 命令行入口，失败说清就退
            print("%s 没成：%s: %s" % (名, type(e).__name__, e))
            坏 += 1
            continue
        print(果.get("话") or 名)
        if not 果.get("成"):
            坏 += 1
    return 1 if 坏 else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
