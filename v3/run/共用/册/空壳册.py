# coding: utf-8
# DECISION: 只认检测器写下的排除账这一份判据，读不到就一律放行 | when: 2026-11-14（搬进册） | cause: 判据只有一份，写轴落字前和建库进库前各问一句、不许各自再写；账没建也不能变成「全体不进轴」
"""空壳册：规则20/22 的唯一判据（子袋／测试壳不进主轴、不算一拍、不进常规检索）。

谁写：空壳检测判完一轮写 <沙箱>\state\空壳排除.json（只收「进主轴=否」的页）。
谁读：模块\写轴的 cmd_land（往正本落字前问一句）、模块\建库的 收轴行／收语料（进库前各问一句）。
两处都只调这里，不许各自再写一份判据——判据只有一份，就是检测器写下的那份账。

比法：排除键 = 日期 + 起点分钟 + **段身份**（页名／起止里那对 `HH:MM-HH:MM`）。
同一天同一分钟可能有好几段（`19.17-19.40`、`19.17-20.30`），只按「日期+起点」
会把后一条盖掉前一条，也可能把没被排除的正常段挡在主轴外（2026-12-03 全审第 57 步）。
问的人带了段止（页名／段／起止）就按整段认；只带起点（轴行／段头）时，同分钟只
对应一段才认它，对应多段就分不清——放行，宁漏挡，不误挡正常段。

读不到排除账（还没跑过检测）→ 返回空、一律放行，绝不让「账没建」变成「全体不进轴」。
账在、但读不动或形状不对（不是 JSON、顶层不是对象、「页」不是数组）→ 同样按空表放行，
但**必须报**：走 `warnings.warn`（类别 账坏）说清哪份、坏在哪，不许一个抛 AttributeError、
一个静默吞（2026-12-03 全审第 57 步）。册里只 return：import 这一刻不读盘、不 print、不退码。
"""
import json
import re
import warnings

from . import 路径

RE_START = re.compile(r"(\d{1,2})[.:](\d{2})")
# 钟点：`19:17` / `19.17` / `19:17:33` / `2026-01-05 22:00:41` 里的那两段都认。
RE_钟点 = re.compile(r"(?<!\d)(\d{1,2})[.:](\d{2})(?::\d{2})?(?!\d)")

_CACHE = {}          # {(路径, mtime_ns, size): {键: 条目}}
_已报 = set()        # {(路径, mtime_ns, size, 原因)}：同一份坏账只喊一次，别一页一喊


class 账坏(UserWarning):
    """排除账在、但读不动／形状不对：按空表放行，但必须让调用方看见（不是静默吞）。"""


def _报坏(p, key, 原因):
    """同一份坏账只报一次（按 mtime+size 认版本）；坏账重写后是新版本，会再报。"""
    if key in _已报:
        return
    _已报.add(key)
    warnings.warn("空壳排除账按空表放行（不挡任何页）：%s（%s）" % (p, 原因), 账坏, stacklevel=3)


def 账():
    """排除账在哪：沙箱\\state\\空壳排除.json（位置只问 路径.py 的登记表，不在这儿拼）。"""
    return 路径.空壳排除()


def norm_start(s):
    """`19.17-20.30` / `19:17` / `19:17:33` → `19:17`；认不出给空串。"""
    m = RE_START.search(str(s or ""))
    if not m:
        return ""
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return ""
    return "%02d:%02d" % (h, mi)


def 段身份(s):
    """`19.17-20.30` / `19:17:33-20:30:11` / 跨天起止 → `19:17-20:30`；只有起点 → 空串。

    段身份只取「起止那对钟点」：日期已在键的另一段里，秒不参与（页名只到分钟）。
    认不出、或只有一个钟点，都给空串——那种问法分不清同一分钟里的不同段。
    """
    们 = []
    for h, mi in RE_钟点.findall(str(s or "")):
        h, mi = int(h), int(mi)
        if h > 24 or mi > 59:
            continue
        们.append((h, mi))
        if len(们) == 2:
            break
    if len(们) < 2:
        return ""
    return "%02d:%02d-%02d:%02d" % (们[0][0], 们[0][1], 们[1][0], 们[1][1])


def _键(day, start, 段=""):
    return "%s|%s|%s" % (str(day), start, 段)


def load(path=None):
    """读排除账 → {"日期|起点|段身份": 条目}。

    文件不在（还没建账）→ 空表，不报；文件在、但读不动或形状不对 → 同样空表放行，
    但发一条 账坏 警告。两种坏法（JSON 解不开 / 顶层是列表）走同一条路，不再
    「一种抛 AttributeError、一种静默吞」。
    """
    p = 路径.空壳排除() if path is None else path
    try:
        st = p.stat()
    except OSError:
        return {}
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key in _CACHE:
        return _CACHE[key]
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        _报坏(p, key, "读不动或不是 JSON：%s" % e)
        return {}
    if not isinstance(data, dict):
        _报坏(p, key, "顶层不是 JSON 对象（是 %s）" % type(data).__name__)
        return {}
    页 = data.get("页")
    if 页 is None:
        页 = []
    if not isinstance(页, list):
        _报坏(p, key, "「页」不是 JSON 数组（是 %s）" % type(页).__name__)
        return {}
    out = {}
    for one in 页:
        if not isinstance(one, dict):
            continue
        day = str(one.get("日期") or "")
        start = norm_start(one.get("起点") or one.get("页名") or "")
        if not day or not start:
            continue
        # 段身份优先取页名（`19.17-20.30`），老账没页名再取起止；
        # 两个都认不出就留空——那是老口径的「整分钟」条目，下面按起点兜底认。
        段 = 段身份(one.get("页名")) or 段身份(one.get("起止"))
        out[_键(day, start, 段)] = one
    _CACHE[key] = out
    return out


def blocked(day, page_or_start, path=None):
    """这一页是不是被判成「进主轴=否」。是 → 返回那一条（含分类/原因），不是 → None。

    `page_or_start` 带段止（页名 `19.17-20.30`、段 `19:17-20:30`、起止）就按整段认，
    同分钟另一段被排除不会连坐它；只给起点（`19:17`）时，同分钟只对应一段才认，
    对应多段就分不清，放行（宁漏挡，不误挡正常段）。
    """
    day = str(day or "")
    start = norm_start(page_or_start)
    if not day or not start:
        return None
    账 = load(path)
    段 = 段身份(page_or_start)
    if 段:
        hit = 账.get(_键(day, start, 段))
        if hit is not None:
            return hit
        # 老账只有起点、没有段止：它代表「这一分钟整段」的旧口径，照旧认。
        return 账.get(_键(day, start))
    候 = [v for k, v in 账.items() if k.startswith(_键(day, start))]
    # 同分钟只有一段（含老账的整分钟条目）才敢挡；多段并存说明缺身份，放行。
    return 候[0] if len(候) == 1 else None


def axis_ok(day, page_or_start, path=None):
    """给写轴/入库用的二值门：(能不能进, 被挡时的那一条)。"""
    one = blocked(day, page_or_start, path)
    return (one is None, one)


def clear_cache():
    """只给自测用：换了目录之后把缓存清掉，别读到上一轮的账（坏账警告的记号一起清）。"""
    _CACHE.clear()
    _已报.clear()
