# -*- coding: utf-8 -*-
# DECISION: 群聊的话默认一律拒收，不给「配一下就收」的捷径 | when: 2026-11-04 | cause: 群聊是别人的话，会污染库、侵犯群友、淹没检索；要收必须显式开三道（单独的库、单独命名、不与私人记忆混查）
# DECISION: 没登记的会话一律当私聊，新接别人的数据必须先登记 | when: 2026-11-04 | cause: 现有语料全是本人会话，这个默认对；但不登记就等于是默认它私聊，那是漏
"""别人的话进不进库：来源登记 + 群聊默认拒收。

边界（2026-11-04 木木定，写在最前面免得后来人以为是漏做）：
群聊里的话是**别人的**，不是本人的记忆。它会三头都出问题——
污染库（别人的事当成本人的事）、侵犯群友（他们没同意被记）、淹没检索
（一群人的闲聊量远大于两个人）。所以默认一律拒收，不给「配一下就收」的捷径。

要收，必须显式开三道：单独一个库、单独命名、不与私人记忆混查。
我们只给这个默认值和开关，不替使用者判断该不该收——那不是我们能决定的，
也不是我们的义务。仓库里附了一份给使用者的告知（见 NOTICE-群聊.md），
让接手的那个「大肥鱼」自己去问它的用户要不要做。

来源登记存在 memory-lab\\来源.json，按会话 id（语料的文件名主干）记：
    {"aef2fa70": {"platform": "bili", "chat": "group", "session": "家人群"}}
没登记的会话一律当私聊——本库现有的语料全是本人的会话，这个默认是对的；
但**新接入别人的数据时必须先登记**，不登记就等于是默认它私聊，那是漏。
"""
import json
import os
from pathlib import Path

from . import 回话, 路径  # 罐子里的路径只问这一册


def _登记表():
    """登记表在哪儿：第一次真正用到时才问路径，import 那一刻不干活（2026-11-13）。

    试车可以用 SRC_MAP 指到别处，别把测试记录写进真登记表。
    """
    return Path(os.environ.get("SRC_MAP", str(路径.沙箱() / "来源.json")))

GROUP = "group"
PRIVATE = "private"

_cache = {"mtime": None, "map": {}}


def load():
    """读登记表。文件不在、格式不对，一律当空表——绝不让检索因为它瘫。

    2026-12-03 全审第 4 条：**读坏**（文件在、内容读不出/不是表）跟「文件不在」不是一回事。
    读坏时 warn 写明「来源读坏」，并让 chat_of() 回这句、filter_segs() 一条都不放行；
    绝不把读坏悄悄折成「全私聊」（那等于把群聊的话当成本人的放出去）。
    """
    p = _登记表()
    try:
        mt = p.stat().st_mtime
    except OSError:
        return {}
    if _cache["mtime"] == mt:
        # 缓存里存的就是带 warn 的字典（以前存 plain dict，第二次起就把读坏那句话吃了）
        老 = _cache["map"]
        return 回话.字典(老, warn=getattr(老, "warn", None) or [])
    warn = []
    out = {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(v, dict):
                    out[str(k)] = v
    except Exception as e:
        warn.append("来源读坏（%s: %s），这一趟不按私聊放行" % (type(e).__name__, e))
        out = {}
    _cache["mtime"], _cache["map"] = mt, 回话.字典(out, warn=warn)
    return _cache["map"]


def _读坏了(表):
    """这份登记表是不是「读坏了」（不是文件不在，而是内容读不出/不是表）。"""
    return any("来源读坏" in str(x) for x in (getattr(表, "warn", None) or []))


def _sid_of(seg):
    """段上的会话 id：优先 sid，退到文件名主干。"""
    s = str(seg.get("sid") or "")
    if s:
        return s
    f = str(seg.get("fname") or seg.get("file") or "")
    return Path(f).stem if f else ""


def _chat_of_rec(rec):
    """一条登记 → 群聊还是私聊（不碰磁盘；过滤循环只读一次表，靠它判）。"""
    c = str((rec or {}).get("chat") or "").lower()
    return GROUP if c == GROUP else PRIVATE


def chat_of(sid_or_seg):
    """这条是群聊还是私聊。没登记 = 私聊（见文件头的界限说明）。

    2026-12-03 全审第 4 条：登记表读坏时回「来源读坏」，不冒充私聊。
    """
    if isinstance(sid_or_seg, dict):
        sid = _sid_of(sid_or_seg)
    else:
        sid = str(sid_or_seg or "")
    表 = load()
    if _读坏了(表):
        return "来源读坏"
    return _chat_of_rec(表.get(sid))


def is_group(sid_or_seg):
    return chat_of(sid_or_seg) == GROUP


def allow_group():
    """开还是不开：环境变量 ALLOW_GROUP=1 才算开。
    注意——开了也建议只对单独的库开，别跟私人记忆混在一起查。"""
    return os.environ.get("ALLOW_GROUP", "0") == "1"


def filter_segs(segs, allow=None):
    """按来源过滤。返回 (留下的, 拿掉的)。默认拿掉群聊。

    过滤是纯机械的、只看登记表，不调模型、不看语义——因为这里判错代价太大：
    把别人的话当成本人的记忆递出去，比漏一条严重得多。
    """
    if allow is None:
        allow = allow_group()
    if allow or not segs:
        return segs, []
    登记 = load()                       # 只读一次：warn 只在这次读得到，循环里再问就是缓存副本
    if _读坏了(登记):
        # 2026-12-03 全审第 4 条：读坏了就不知道谁是群聊，跟「群聊默认排除」一条心——
        # 宁可这一趟一条都不放，也不许把整库默认成私聊放出去。
        话 = list(getattr(登记, "warn", None) or [])
        话.append("来源读坏：登记表读不了，这一趟一条都没放行")
        return 回话.表([], warn=话), list(segs)
    kept, dropped = [], []
    for s in segs:
        rec = 登记.get(_sid_of(s)) or {}
        (dropped if _chat_of_rec(rec) == GROUP else kept).append(s)
    return 回话.表(kept, warn=getattr(登记, "warn", None) or []), dropped


def gate(platform="", chat="", session="", sid=""):
    """入库前的闸：给接入方一句话，收还是不收，以及为什么。

    返回 (ok, reason, message)。ok=False 时调用方应当**不落库**，
    并把 message 原样交给使用者（它说的是人话，可以直接转）。
    """
    chat = str(chat or "").lower()
    if chat not in (GROUP, PRIVATE):
        chat = PRIVATE if not chat else chat
    if chat == GROUP and not allow_group():
        msg = ("这个会话是群聊（%s%s），里面不只是你一个人的话。默认不收："
               "别人的话混进来，检索的时候会当成你的记忆讲出去。"
               "真要收，得单开一个库、单独起名，别和私人记忆混着查。"
               % (session or sid or "未命名", ("·" + platform) if platform else ""))
        return (False, "group_refused", msg)
    return (True, "ok", "")


def sweep(segs, 告警=None):
    """给建库脚本用：把要收的留下，顺带把「丢了多少、都是谁」随返回值带回去。

    filter_segs 返回的表上还挂着登记表读坏那句 .warn；这里并进 告警，
    否则建库脚本只看告警表，那句话就断在这一层了。
    """
    kept, dropped = filter_segs(segs)
    for _话 in (getattr(kept, "warn", None) or ()):
        if 告警 is not None and _话 not in 告警:
            告警.append(_话)
    if dropped:
        sids = sorted(set(_sid_of(s) for s in dropped))
        回话.记(告警, "群聊拒收：拿掉 %d 段（会话 %s）。要收请见 来源.py 文件头。"
                     % (len(dropped), "、".join(sids[:6]) + ("…" if len(sids) > 6 else "")))
    return kept
