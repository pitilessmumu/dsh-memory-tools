# -*- coding: utf-8 -*-
"""对账-历史重叠（只读量具）：只补「判真行」这半，不补「找重叠」那半。

这是 WB 2026-11-16 01:10 回执定的范围：
  · 补：拿钟索引判同段两行里哪一行是真行（起是不是该会话的拍、止是不是拍），判不了就
    写明缺什么，不猜、不硬判。
  · 不补：找重叠。那一半仍由 V3 `模块\\判卷\\_体检.py` spawn 下架区的 axis-gap.py 在跑；
    本文件只为「判」这一步就近配一次对（同一天、同一会话、真交集超过 90 秒的两行），
    不当找重叠的权威，也不去补 axis-gap 的轴缝/时间头那一摊。

为什么按「真交集」配对：axis-gap.py 的 lap 只拿前一行止减后一行起，后一行止更早时会多算；
这里按 min(两行止) - max(两行起) 算，跟 V2 那支原件的历史数字（232 / 420 / 1200）同一量法。
V2 原件在 `run-已下架-20261114\\对账-历史重叠.py`，判词口径照抄它。

钟索引怎么读：不起 V2 的 clock-index.py，也不自己解析 —— 用 V3 现成的
`模块\\写轴\\内部\\钟索引.py`（它就是 clock-index.py 的接任者）的 read_clock：段头声明的
「拍数 + 首末」对不上就整段不采信，宁可判不了，不喂脏账。钟文件位置由它按 路径.根() 算，
本文件只用 路径.钟目录() 复核一遍两处算的是不是同一个文件。

判据（跟 V2 判词同一口径）：
  · 起/止写到秒的：必须秒级等于该会话的一拍；
  · 只写到分钟的：离最近一拍 < 60 秒算「分精度毛刺」，算对（历史轴有一批只到分钟的行）；
  · 两行都合法 -> 判不了：钟索引一天一个 sid 只有一个段头（2026-11-15 实测 24 段共用 1 个
    段头），分不出压缩段；缺的是按压缩段分开的段头。
  · 两行都不全合法、但「起」对得上拍的那一行 -> 判它是真行（编造行的起不会正好是一拍），
    判词会明说它的止也对不上，不装作干净。这一支是 V2 判词原样搬过来的。
  · 「止 = 该会话的末拍」这一点单独打印：一天只有一个段头，所以只有当天最后一段的止才
    等于段头末拍；拿「必须等于当天末拍」当判据会把同一会话前面所有真段误判成假，不能这么判。
    真段的末拍必然是一拍，所以实际判的是「止必须是该会话真实的一拍」。

只读：不写正本、不写玻璃、不碰柜；读轴只走 共用.册.轴，读钟只走 共用.册.路径 + 钟索引册。
退码：0 = 判完（每一处都有结论，或根本没有重叠）；1 = 跑完了但有判不了的行；2 = 跑不起来。

用法（先 $env:PYTHONPATH=".dsh-switchman\\v3\\run"）：
  python 对账-历史重叠.py                      # 正本全部天
  python 对账-历史重叠.py --天 2026-11-15      # 只这一天
  python 对账-历史重叠.py --天 2026-11-0x      # x / * 当通配，逗号或空格分隔可给多天
  python 对账-历史重叠.py --天 2026-11-15 --自检   # 另拿真拍把判据走一遍（真行/判不了/缺钟）
"""
import argparse
import datetime
import fnmatch
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

try:
    from 共用.册 import 路径, 轴, 钟 as 钟册
    from 模块.写轴.内部 import 钟索引
except ImportError:  # 没设 PYTHONPATH 时，从本文件位置推出 v3\run（不写死 .dsh-switchman）
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v3" / "run"))
    from 共用.册 import 路径, 轴, 钟 as 钟册
    from 模块.写轴.内部 import 钟索引

噪声 = 90      # 与 axis-gap.py 同一个常量：90 秒以内算换算噪声
毛刺 = 60      # 只写到分钟的时间头，离最近一拍多近算「分精度毛刺」
RE_天 = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 止写 ?? 的行：轴册的段行正则不收它（写轴的规矩是止必须定），这里只点个数，不硬判
RE_未定 = re.compile(r"^-\s+(?:[A-Za-z]{1,2}\s+)?(\d{1,2}:\d{2}(?::\d{2})?)-\?\?\s+\[([0-9a-z]{8})\]")


# ---------------------------------------------------------------- 小工具

def 秒(t):
    """HH:MM[:SS] -> 秒；空或 ?? 给 None。"""
    if not t or t == "??":
        return None
    p = [int(x) for x in str(t).split(":")]
    while len(p) < 3:
        p.append(0)
    return p[0] * 3600 + p[1] * 60 + p[2]


def 带秒(t):
    """这个时间头写出来时带没带秒。"""
    return bool(t) and str(t).count(":") == 2


def 钟点(sec):
    sec = int(sec)
    return "%02d:%02d:%02d" % (sec // 3600 % 24, sec // 60 % 60, sec % 60)


def 次日(天):
    return (datetime.date.fromisoformat(天) + datetime.timedelta(days=1)).isoformat()


def 最近(拍们, sec):
    """最近的一拍 -> (秒, 谁, 显示, 差)；没有拍或 sec 没给给 None。"""
    if not 拍们 or sec is None:
        return None
    b = min(拍们, key=lambda x: abs(x[0] - sec))
    return (b[0], b[1], b[2], abs(b[0] - sec))


def 合规(t, 差):
    """这条时间头算不算对得上拍：差 0 算对；只写到分钟的，同一分钟附近（<60 秒）算对。"""
    if 差 is None:
        return False
    return 差 == 0 or (not 带秒(t) and 差 < 毛刺)


def 说法(t, 核):
    """给人看的一句话：这条时间头跟最近一拍什么关系。"""
    if 核 is None:
        return "没有可比的拍"
    差 = 核[3]
    if 差 == 0:
        return "是拍"
    if not 带秒(t) and 差 < 毛刺:
        return "分精度毛刺（差 %d 秒，容差内，算对）" % 差
    if 差 > 毛刺:
        return "不是拍（离最近一拍差 %d 秒，超过一分钟）" % 差
    return "不是拍（差 %d 秒；写到秒的必须秒级对上）" % 差


def 行名(r):
    return "%s.md:%d" % (r["天"], r["行号"])


def 差语(拍):
    """判词里说「这个时间头离拍多远」的一句话。"""
    if 拍 is None:
        return "没有可比的拍"
    差 = 拍[3]
    if 差 == 0:
        return "正好是拍"
    return "最近一拍 %s，差 %d 秒%s" % (拍[2], 差, "，超过一分钟，不是拍" if 差 > 毛刺 else "，不是拍")


# ---------------------------------------------------------------- 读轴

def 读轴天(天):
    """读一天的正本 -> (行们, 止未定行数, 跳过的 AXIS-MISSING 占位行数)。

    段边界和跨零点的止都由 轴.读轴 定；这里只多取两样它不返回的：正本行号、时间头
    写出来的精度（只到分钟还是到秒）。行号靠「同一份原文 + 同一把段行正则」按顺序对齐，
    对不上就抛 ValueError —— 不拿错的号去点名。
    """
    果 = 轴.读轴(天)
    原文行们 = 果["原文"].split("\n")
    座 = [i for i, 行 in enumerate(原文行们, 1) if 轴.段行_re.match(行)]
    if len(座) != len(果["段"]):
        raise ValueError("轴册读出 %d 段，原文里段行 %d 条，对不上：%s"
                         % (len(果["段"]), len(座), 轴.轴路(天)))
    行们 = []
    跳过 = 0
    for 段, 行号 in zip(果["段"], 座):
        原行 = 原文行们[行号 - 1]
        m = 轴.段行_re.match(原行)
        _号, sh, sm, ss, eh, em, es, _sid = m.groups()
        起字 = "%02d:%02d" % (int(sh), int(sm)) + (":%s" % ss if ss else "")
        止字 = "%02d:%02d" % (int(eh), int(em)) + (":%s" % es if es else "")
        正文 = 原行[m.end():].strip()
        if 正文.startswith("AXIS-MISSING"):
            跳过 += 1
            continue
        零 = 段["起"].replace(hour=0, minute=0, second=0, microsecond=0)
        行们.append({
            "天": 天, "行号": 行号, "号": 段["号"], "段落": 段["段"], "sid": 段["会话"],
            "起字": 起字, "止字": 止字,
            "起秒": int((段["起"] - 零).total_seconds()),
            "止秒": int((段["止"] - 零).total_seconds()),
            "无对话": 段["无对话"], "正文": 正文,
        })
    未定 = sum(1 for 行 in 原文行们 if RE_未定.match(行))
    return 行们, 未定, 跳过


def 列天():
    """正本里的天文件（只认 YYYY-MM-DD.md，改动清单那类不扫）。"""
    目录 = 路径.轴正本()
    if not 目录.is_dir():
        raise ValueError("轴正本目录不在：%s" % 目录)
    return sorted(p.stem for p in 目录.glob("*.md") if RE_天.match(p.stem))


def 选天(参):
    """--天 收成天列表：全给就全扫；给日期就精确；带 x / * 当通配。"""
    全部 = 列天()
    if not 全部:
        raise ValueError("轴正本里一天都没有：%s" % 路径.轴正本())
    参 = (参 or "").strip()
    if not 参:
        return 全部
    选 = []
    for 片 in re.split(r"[,，\s]+", 参):
        if not 片:
            continue
        if RE_天.match(片):
            命中 = [片] if 片 in 全部 else []
        else:
            图 = 片.replace("x", "?").replace("X", "?")
            if not any(c in 图 for c in "?*"):
                图 += "*"
            命中 = [d for d in 全部 if fnmatch.fnmatchcase(d, 图)]
        if not 命中:
            raise ValueError("--天 %s 在正本里没匹配到天（现有 %s 到 %s，共 %d 天）"
                             % (片, 全部[0], 全部[-1], len(全部)))
        选.extend(命中)
    return sorted(set(选))


# ---------------------------------------------------------------- 读钟

def 钟段头(路):
    """钟文件里的段头 {sid: (拍数, 首, 末)}；文件读不了给空表（只用于说清缺什么）。"""
    out = {}
    try:
        with open(路, "r", encoding="utf-8", errors="replace") as f:
            for 行 in f:
                m = 钟索引.HEAD_RE.match(行.strip())
                if m:
                    out.setdefault(m.group(1), (int(m.group(2)), m.group(3), m.group(4)))
    except OSError:
        pass
    return out


def 读钟(天):
    """读一天的钟索引 -> {"天","路","拍":{sid:[(秒,谁,显示)]},"缺","坏段"}。

    拍表经 钟索引.read_clock：段头「拍数 + 首末」对不上就整段不采信。整段被丢掉时，
    段头还在，这里把它记进「坏段」，判不了时能说清是「没这个会话」还是「这段钟是坏的」。
    """
    路 = 路径.钟目录() / ("%s.txt" % 天)
    回 = {"天": 天, "路": 路, "拍": {}, "缺": "", "坏段": {}}
    算的 = 钟索引.clock_path(str(路径.根()), 天)
    if os.path.normcase(os.path.abspath(算的)) != os.path.normcase(os.path.abspath(str(路))):
        raise RuntimeError("钟索引模块算的文件 %s 跟 路径.钟目录() 给的 %s 不是同一个，先修路径再量"
                           % (算的, 路))
    if not 路.is_file():
        回["缺"] = "没有钟索引文件 %s" % 路
        return 回
    try:
        原 = 钟索引.read_clock(str(路径.根()), 天)
    except Exception as e:  # noqa: BLE001 —— 读钟坏了就判不了，不掀整趟
        回["缺"] = "钟索引读不出来（%s）：%s" % (路, e)
        return 回
    回["拍"] = {sid: [(s, 谁, 钟索引.hm(s)) for s, 谁 in 拍] for sid, 拍 in 原.items()}
    回["坏段"] = {sid: 头 for sid, 头 in 钟段头(路).items() if not 回["拍"].get(sid)}
    return 回


def 核行(r, 钟表):
    """核一行的起止是不是该会话的拍 -> {"起","止","缺","缺止","段头"}。"""
    out = {"起": None, "止": None, "缺": "", "缺止": "", "段头": ""}
    天, sid = r["天"], r["sid"]
    d = 钟表.get(天)
    if d is None:
        out["缺"] = "没读钟索引 %s" % 天
        return out
    if d["缺"]:
        out["缺"] = d["缺"]
        return out
    当拍 = d["拍"].get(sid)
    if not 当拍:
        if sid in d["坏段"]:
            n, a, b = d["坏段"][sid]
            out["缺"] = ("钟索引 %s 里 [%s] 这段段头写着 %d 拍 %s-%s，但拍数/首末对不上，"
                         "钟索引模块整段没采信（缺的是能对账的钟）" % (d["路"].name, sid, n, a, b))
        else:
            out["缺"] = "钟索引 %s 里没有会话 %s 的段头" % (d["路"].name, sid)
        return out
    out["段头"] = "%d 拍 %s-%s（当天末拍 %s）" % (len(当拍), 当拍[0][2], 当拍[-1][2], 当拍[-1][2])
    out["起"] = 最近(当拍, r["起秒"])
    if r["止秒"] >= 86400:  # 止跨零点：拿次日的拍，挪到连续数轴上比
        次 = 钟表.get(次日(天))
        if 次 is None or 次["缺"]:
            out["缺止"] = "止跨零点，缺次日的钟索引（%s）" % 次日(天)
            return out
        次拍 = [(s + 86400, 谁, "次日 " + 显) for s, 谁, 显 in (次["拍"].get(sid) or [])]
        if not 次拍:
            out["缺止"] = "止跨零点，次日钟索引里没有会话 %s 的拍" % sid
            return out
        out["止"] = 最近(当拍 + 次拍, r["止秒"])
    else:
        out["止"] = 最近(当拍, r["止秒"])
    return out


# ---------------------------------------------------------------- 判

def 哪头不对(r, 核):
    """这行哪一头不是拍 -> (哪, 写的字, 最近拍) 或 None。"""
    if 核["起"] is None or not 合规(r["起字"], 核["起"][3]):
        return ("起", r["起字"], 核["起"])
    if 核["止"] is None or not 合规(r["止字"], 核["止"][3]):
        return ("止", r["止字"], 核["止"])
    return None


def 判(A, B, 核A, 核B, 止图):
    """按钟索引给这一处判词 -> {"判","真","判不了"}；真 = "A" / "B" / None。"""
    果 = {"判": "", "真": None, "判不了": False}
    for 标, 核 in (("A", 核A), ("B", 核B)):
        if 核.get("缺"):
            果["判"], 果["判不了"] = "判不了——行 %s：%s" % (标, 核["缺"]), True
            return 果
        if 核.get("缺止"):
            果["判"], 果["判不了"] = "判不了——行 %s：%s" % (标, 核["缺止"]), True
            return 果
    if A["起秒"] == B["起秒"] and A["止秒"] == B["止秒"]:
        果["判"] = ("判不了——两行的起止一模一样（同键），钟索引分不出谁真；"
                    "缺的是两份不同的时间头，或者按压缩段分开的段头")
        果["判不了"] = True
        return 果
    A合法 = 合规(A["起字"], 核A["起"][3]) and 合规(A["止字"], 核A["止"][3] if 核A["止"] else None)
    B合法 = 合规(B["起字"], 核B["起"][3]) and 合规(B["止字"], 核B["止"][3] if 核B["止"] else None)
    if A合法 and B合法:
        果["判"] = ("判不了——两行的起、止都落在该会话的拍上，钟索引分不出谁真谁假；"
                    "缺的是按压缩段分开的段头（现在一天一个 sid 只有一个段头）")
        果["判不了"] = True
        return 果
    if A合法 != B合法:
        真标 = "A" if A合法 else "B"
        假标 = "B" if A合法 else "A"
        假行, 假核 = (B, 核B) if A合法 else (A, 核A)
        坏 = 哪头不对(假行, 假核)
        哪, 字, 拍 = 坏
        尾巴 = _抄自话(假行, 止图)
        果["判"] = ("行 %s 是真行（起、止都落在该会话的拍上）；行 %s 不是真行——%s %s "
                    "对不上：%s%s" % (真标, 假标, 哪, 字, 差语(拍), 尾巴))
        果["真"] = 真标
        return 果
    # 两行都不全合法：看谁的「起」对得上拍（编造出来的起不会正好是一拍）—— V2 判词原样
    A起坏 = not 合规(A["起字"], 核A["起"][3])
    B起坏 = not 合规(B["起字"], 核B["起"][3])
    if A起坏 != B起坏:
        真标 = "B" if A起坏 else "A"
        假标 = "A" if A起坏 else "B"
        真行, 真核 = (A, 核A) if A起坏 else (B, 核B)
        假行, 假核 = (B, 核B) if A起坏 else (A, 核A)
        if 真核["止"] is None:
            止话 = "止没拍可比"
        elif 合规(真行["止字"], 真核["止"][3]):
            止话 = "止 %s 也对得上拍" % 真行["止字"]
        else:
            止话 = ("但止 %s 也对不上拍（最近拍 %s，差 %d 秒），这一行本身也不干净"
                    % (真行["止字"], 真核["止"][2], 真核["止"][3]))
        尾巴 = _抄自话(假行, 止图)
        果["判"] = ("行 %s 是编造的：起 %s 离最近一拍 %s 差 %d 秒，不是拍%s；行 %s 是那一段的"
                    "真行——起 %s 对得上拍 %s，%s"
                    % (假标, 假行["起字"], 假核["起"][2], 假核["起"][3], 尾巴,
                       真标, 真行["起字"], 真核["起"][2], 止话))
        果["真"] = 真标
        return 果
    果["判"] = ("判不了——两行的起止都对不上拍；缺的是能分段的钟索引"
                "（现在一天一个 sid 只有一个段头）")
    果["判不了"] = True
    return 果


def _抄自话(r, 止图):
    """这一行的起点是不是抄了同一天轴上另一行的止（V2 的旁证，不参与判定）。"""
    抄自 = [x for x in (止图.get((r["天"], r["sid"], r["起秒"])) or []) if x["行号"] != r["行号"]]
    if not 抄自:
        return ""
    return "；它的起点正好是同一天 %s 的止，是从轴上抄的" % "、".join(行名(x) for x in 抄自)


# ---------------------------------------------------------------- 找配（只为判这一步就近配一次）

def 找重叠(天, 行们):
    """同一天、同一会话、真交集 > 90 秒的两两配对 -> [(A,B,交)]。"""
    per = defaultdict(list)
    for r in 行们:
        per[r["sid"]].append(r)
    处 = []
    for sid in sorted(per):
        rs = sorted(per[sid], key=lambda r: (r["起秒"], r["止秒"]))
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                a, b = rs[i], rs[j]
                交 = min(a["止秒"], b["止秒"]) - max(a["起秒"], b["起秒"])
                if 交 > 噪声:
                    处.append((a, b, 交))
    return 处


# ---------------------------------------------------------------- 自检

def _造行(天, sid, 起秒, 止秒):
    return {"天": 天, "行号": 0, "号": "", "段落": "自检", "sid": sid,
            "起字": 钟点(起秒), "止字": 钟点(止秒), "起秒": 起秒, "止秒": 止秒,
            "无对话": False, "正文": "自检造的行，不落盘"}


def _挪开(秒, 拍集):
    """把一个秒挪到不是拍的位置（差一秒级，够判据用）。"""
    while 秒 in 拍集 and 秒 > 0:
        秒 -= 1
    return 秒


def 自检(钟表):
    """拿真钟里的拍造三对行，验「真行 / 判不了 / 缺钟」三路 -> (ok, 话)。只读，不写盘。"""
    for 天 in sorted(钟表):
        d = 钟表[天]
        if d["缺"]:
            continue
        for sid in sorted(d["拍"]):
            拍 = d["拍"][sid]
            if len(拍) < 3:
                continue
            a, m, b = 拍[0][0], 拍[1][0], 拍[-1][0]
            if b - m <= 噪声:
                continue
            集 = {s for s, _w, _h in 拍}
            B起 = _挪开(b - 150, 集)
            B止 = _挪开(b - 40, 集)
            if B起 <= a or B止 <= B起:
                continue
            A = _造行(天, sid, a, b)
            B = _造行(天, sid, B起, B止)
            C = _造行(天, sid, m, b)
            D = _造行(天, "00000000", a, b)
            判1 = 判(A, B, 核行(A, 钟表), 核行(B, 钟表), {})
            判2 = 判(A, C, 核行(A, 钟表), 核行(C, 钟表), {})
            判3 = 判(D, A, 核行(D, 钟表), 核行(A, 钟表), {})
            坏 = []
            if 判1["真"] != "A" or 判1["判不了"]:
                坏.append("真行那路不对：%s" % 判1["判"])
            if not 判2["判不了"] or "段头" not in 判2["判"]:
                坏.append("两行都合法那路不对：%s" % 判2["判"])
            if not 判3["判不了"] or "没有会话" not in 判3["判"]:
                坏.append("缺钟那路不对：%s" % 判3["判"])
            if 坏:
                return False, "自检没过（%s [%s]）：%s" % (天, sid, "；".join(坏))
            return True, ("自检通过：用 %s [%s] 的真拍造对，真行 / 两行都合法判不了 / 缺钟 "
                          "三路都走到，没写盘" % (天, sid))
    return False, "钟表里找不出一天有三拍以上的会话，自检做不了"


# ---------------------------------------------------------------- 输出

def 打印一处(序, A, B, 交, 核A, 核B, 果, 止图):
    print("【第 %d 处】%s  sid=%s  真交集 %d 秒" % (序, A["天"], A["sid"], 交))
    for 标, r, 核 in (("A", A, 核A), ("B", B, 核B)):
        号 = ("%s段 " % r["号"]) if r["号"] else ""
        print("  行 %s：%s（%s%s）  %s-%s"
              % (标, 行名(r), 号, r["段落"], r["起字"], r["止字"]))
        if 核.get("缺"):
            print("    判不了——%s" % 核["缺"])
            continue
        print("    钟：该会话当天 %s" % 核["段头"])
        print("    起 %s → 最近拍 %s（%s），%s"
              % (r["起字"], 核["起"][2] if 核["起"] else "无", 核["起"][1] if 核["起"] else "-",
                 说法(r["起字"], 核["起"])))
        if 核["止"] is None:
            print("    止 %s → 不核（%s）" % (r["止字"], 核.get("缺止") or "没有可比的拍"))
        else:
            print("    止 %s → 最近拍 %s（%s），%s"
                  % (r["止字"], 核["止"][2], 核["止"][1], 说法(r["止字"], 核["止"])))
        抄 = _抄自话(r, 止图)
        if 抄:
            print("    注：%s" % 抄.lstrip("；"))
    print("  判：%s" % 果["判"])


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="对账-历史重叠：只判真行这一半（只读）")
    ap.add_argument("--天", dest="天", default="", help="YYYY-MM-DD；支持 x/* 通配与逗号分隔；不填扫正本全部天")
    ap.add_argument("--自检", action="store_true", help="另拿真拍把判据走一遍（真行/判不了/缺钟），不写盘")
    a = ap.parse_args(argv)
    try:
        return _跑(a)
    except Exception as e:  # noqa: BLE001 —— 跑不起来统一退 2，带原话
        print("跑不起来：%s: %s" % (type(e).__name__, e))
        return 2


def _跑(a):
    天们 = 选天(a.天)
    行表, 未定总, 跳过总 = {}, 0, 0
    for 天 in 天们:
        行们, 未定, 跳过 = 读轴天(天)
        行表[天] = 行们
        未定总 += 未定
        跳过总 += 跳过

    钟表 = {}
    for 天 in sorted(set(天们) | {次日(d) for d in 天们}):  # 次日只为判跨零点的止
        钟表[天] = 读钟(天)

    止图 = defaultdict(list)
    处们 = []
    for 天 in 天们:
        for r in 行表[天]:
            止图[(r["天"], r["sid"], r["止秒"])].append(r)
        处们.extend(找重叠(天, 行表[天]))

    print("对账-历史重叠（只读）· 只补「判真行」这半 · 范围按 WB 2026-11-16 01:10 回执")
    print("跑于：%s" % 钟册.现在("iso"))
    print("轴正本：%s" % 路径.轴正本())
    print("钟索引：%s" % 路径.钟目录())
    if a.自检:
        ok, 话 = 自检(钟表)
        if not ok:
            print("%s" % 话)
            return 2
        print(话)
    print("")

    for 天 in 天们:
        行们 = 行表[天]
        本天处 = [x for x in 处们 if x[0]["天"] == 天]
        会话 = len({r["sid"] for r in 行们})
        print("%s  %3d 行 / %d 会话 / %d 处重叠" % (天, len(行们), 会话, len(本天处)))

    真行集, 判不了集 = set(), set()
    if 处们:
        print("")
        for i, (A, B, 交) in enumerate(处们, 1):
            核A, 核B = 核行(A, 钟表), 核行(B, 钟表)
            果 = 判(A, B, 核A, 核B, 止图)
            打印一处(i, A, B, 交, 核A, 核B, 果, 止图)
            print("")
            if 果["判不了"]:
                判不了集.add((A["天"], A["行号"], A["sid"]))
                判不了集.add((B["天"], B["行号"], B["sid"]))
            else:
                真行 = A if 果["真"] == "A" else B
                真行集.add((真行["天"], 真行["行号"], 真行["sid"]))

    缺天 = [d for d in 天们 if 钟表[d]["缺"]]
    尾巴 = "（跳过 AXIS-MISSING 占位 %d 行；止未定 %d 行不进找重叠；钟索引缺 %d 天%s）" % (
        跳过总, 未定总, len(缺天),
        ("：" + "、".join(缺天[:3]) + ("…" if len(缺天) > 3 else "")) if 缺天 else "")
    print("")
    print("结论：正本 %d 天、%d 行；同会话重叠 %d 处，判出真行 %d 行，判不了 %d 行。"
          % (len(天们), sum(len(v) for v in 行表.values()), len(处们), len(真行集), len(判不了集)))
    print(尾巴)
    print("（只读：没写轴、没写玻璃、没碰柜。）")
    return 1 if 判不了集 else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
