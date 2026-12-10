# coding: utf-8
"""抽片：把模型刚写进 记忆\接力.md 的一块，抽成「一片」。

# DECISION: 内核从工地根上的 v3\抽片.py 搬进册，模块\抽片 只留一道门 | when: 2026-11-14 | cause: 木木「一个根、一个口」——抽片原来是根上的散脚本，注入那边把顺手抽摘掉以后就没人调它，片数永远是 0

木木 05:58 的原话是「接力像抽纸，一次抽一张」——一次压缩 / 一次换壳只该留一片。
写片的力气（relay.py 的 write_piece）和读片的力气（`latest()` / `read_piece()`）都在，
缺的只是中间这一抽。这一册补的就是这一抽，并且**由主程序在装配注入块之前调**：
`main.py 子_注入` 先 `抽一遍()`，再 `组块()`——读的时候顺手抽，不靠谁收工前记得跑一条命令。

认段两条（第二条是 2026-11-14 02:36 补的，补的就是 02:35 那一块抽不出来的毛病）：
  一、块时刻落在段起止之内——最硬的那一条，先认它；
  二、块时刻等于这一页的**落盘时刻**（页账 `at`，UTC 换算成本机时间，±1 分钟）——
      压缩交接块的标题写的是「压完那一刻」：页 02:34 收尾、块 02:35 落笔，块不在段里，
      但页账记的落盘时刻正好是 02:35，那就是同一件事的两半。
两条都不认就当没抽，白纸黑字记进「没抽」——不拿「最近的那一段」凑，凑上去等于把内容挂到
隔壁那一段名下，读取侧照旧读错。

三条硬规矩（照 relay.py 那三条，一条不改）：
  1. 写完即封：同名片已在就不覆盖，先到先得。
  2. 不靠人记得：见上，读的时候顺手抽。
  3. 旧件不删：接力.md 一个字节都不动，抽的是副本。

册里三条规矩照办：只 return、不 print、不 sys.exit、不起子进程、import 这一刻不干活；
要路径只问 路径.py；册内互调一律 `from . import X`。

对外一个名字：
  抽一遍(接力=None, 账=None, 片根=None, dry=False) -> dict
    {"几片": 2, "写": [(键, 路径)], "会写": [(键, 路径)], "已有": [键],
     "没抽": [(块标题, 为什么)], "dry": False, "接力": "…", "账": "…"}
  接力  默认 路径.记忆()/接力.md（模型写块的地方，是母版那份，不是沙箱）；
  账    默认 路径.状态()/journal.jsonl（页账，item=page 那些行）；
  片根  默认走 RELAY_ROOT（没设就是沙箱记忆柜下的 接力\）；给了就把它临时指过去、跑完复原。
        只给测试改，别在生产里传。2026-11-15 01:30 修：原先只设了 接力册.ROOT，而片路径
        走的是 _根()，等于没改道——那会儿测试传临时目录其实一直在读生产片根。
  dry   True 只看会抽哪几片，不写盘。

出错只抛两种：接力.md 不在 -> FileNotFoundError；片根给了空串/怪类型 -> ValueError。
"""
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import 路径
from . import 接力 as 接力册

# 模型写的块标题：`## 压缩交接 — 2026-11-12 00:38` / `## 换壳交接 — …`
# `## 段界（程序标）· 压缩交接 — …` 不匹配：程序写的不算（跟 triple-core 一条口径）。
RE_BLOCK = re.compile(r"^##\s+(换壳交接|压缩交接)\s*[—–-]*\s*"
                      r"(\d{4})-(\d{2})-(\d{2})\s+(\d{1,2}):(\d{2})")
RE_PAGE_SID = re.compile(r"^(?:session-)?([0-9a-f]{8})")

_落盘窗 = 1   # 第二条认段：块时刻与落盘时刻差几分钟之内算同一件事


def 模型块(接力路径):
    """{标题, 日期, 时:分, 正文} 一张一张列出来，按文章里的先后。"""
    p = Path(接力路径)
    if not p.is_file():
        raise FileNotFoundError("接力不在：%s；给一个装着模型块（## 压缩交接 — 日期 时:分）的文件" % p)
    out, cur = [], None
    for raw in io.open(p, encoding="utf-8", errors="replace").read().splitlines():
        line = raw.rstrip("\r")
        m = RE_BLOCK.match(line)
        if m:
            cur = {"标题": line[3:].strip(),
                   "日期": "%s-%s-%s" % (m.group(2), m.group(3), m.group(4)),
                   "时:分": "%02d:%02d" % (int(m.group(5)), int(m.group(6))),
                   "正文": []}
            out.append(cur)
            continue
        if line.startswith("## "):
            # 普通二级标题不是交接块：只当正文留着，不掐断当前块（后半正文不丢）。
            if cur is not None:
                cur["正文"].append(line)
            continue
        if cur is not None:
            cur["正文"].append(line)
    return out


def _本地(at):
    """页账里的 at 是 UTC（…Z）；换成本机那一刻的 (天, 时:分)。认不出给 ("", "")。"""
    s = str(at or "").strip()
    if not s:
        return "", ""
    t = None
    for 图 in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            t = datetime.strptime(s.replace("Z", ""), 图)
            break
        except ValueError:
            continue
    if t is None:
        return "", ""
    n = t.replace(tzinfo=timezone.utc).astimezone()
    return n.strftime("%Y-%m-%d"), n.strftime("%H:%M")


def _页账键(key):
    """页账键 -> (天, 页号, 起, 止, 原键)；认不出返回 None。

    页账的键现在会写三栏「日期|页号|起止」；老账还是两栏「日期|起止」。
    两栏时不在这里编页号，留给调用方拿 sessionId 补。
    """
    s = str(key or "").strip()
    parts = s.split("|")
    if len(parts) == 2:
        day, span = parts
        page = ""
    elif len(parts) == 3:
        day, page, span = parts
    else:
        return None
    if "-" not in span:
        return None
    a, b = span.split("-", 1)
    day, page, a, b = day.strip(), page.strip().lower(), a.strip(), b.strip()
    if not day or not a or not b:
        return None
    return day, page, a, b, s


def 页账(账路径):
    """页账里的段：[{天, 起, 止, 页, 键, 落盘天, 落盘}]。

    键认两栏（日期|起止，页号取 sessionId 前八位）和三栏（日期|页号|起止）。
    """
    p = Path(账路径)
    if not p.is_file():
        return []
    out = []
    for line in io.open(p, encoding="utf-8", errors="replace").read().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("item") != "page":
            continue
        got = _页账键(r.get("key"))
        if not got:
            continue
        day, page, a, b, key = got
        if not page:
            m = RE_PAGE_SID.match(str(r.get("sessionId") or ""))
            if not m:
                continue
            page = m.group(1).lower()
        落盘天, 落盘 = _本地(r.get("at"))
        out.append({"天": day, "起": a, "止": b, "页": page,
                    "键": key, "落盘天": 落盘天, "落盘": 落盘,
                    # 片键就是页键：日期|页号|起止（relay.py 的 path_of 只认这一种形状）
                    "片键": "%s|%s|%s-%s" % (day, page, a, b)})
    return out


def _分钟内(hm):
    try:
        h, m = str(hm).split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return None


def _次日(day):
    """「2026-11-14」->「2026-11-15」；认不出返回空串（不猜）。"""
    try:
        return (datetime.strptime(str(day), "%Y-%m-%d").date()
                + timedelta(days=1)).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return ""


def 找段(块, 账, 歧义=None):
    """块该落在哪一段：先认「落在段里」，再认「块时刻＝这一页的落盘时刻（±1 分钟）」。

    段里认两种：不跨零点的按同一天比；跨零点的（23:40-00:15）按归属日比——
    23:40 那头算起头那天，00:15 那头算第二天凌晨，凌晨的块也能落回这一段。
    两条都不认就交白卷，让人看见——不拿「最近的上一段」凑，凑上去就是挂错名下。

    2026-11-30 修（外审扩展第 5 条）：同一分钟可能有几个会话的段都对得上，原来取遍历到的
    第一条，等于拿列表顺序冒充归属证据；而片一旦落了就不再覆盖，第一次接错会被固定下来。
    给了 歧义（一个 list）就把候选全塞进去、回 None，让调用方报「认不出，要人指认」；
    不给（老调用方、自测）仍回第一条，行为不变。
    """
    t = _分钟内(块["时:分"])
    if t is None:
        return None
    命中 = []
    for r in 账:
        na, nb = _分钟内(r["起"]), _分钟内(r["止"])
        if na is None or nb is None:
            continue
        if nb < na:
            # 跨零点：这一页从前一天晚上写到第二天凌晨，凌晨那截归属前一天。
            中 = ((r["天"] == 块["日期"] and t >= na)
                  or (_次日(r["天"]) == 块["日期"] and t <= nb))
        else:
            中 = r["天"] == 块["日期"] and na <= t <= nb
        if 中:
            命中.append(r)
    if not 命中:
        for r in 账:
            if r["落盘天"] != 块["日期"]:
                continue
            nt = _分钟内(r["落盘"])
            if nt is not None and abs(nt - t) <= _落盘窗:
                命中.append(r)
    if not 命中:
        return None
    if len(命中) > 1 and 歧义 is not None:
        歧义.extend(命中)
        return None
    return 命中[0]


def 抽一遍(接力=None, 账=None, 片根=None, dry=False):
    """抽一遍，见文件头。只落片，不动接力.md。"""
    接力 = Path(接力) if 接力 else (Path(路径.记忆()) / "接力.md")
    账 = Path(账) if 账 else (Path(路径.状态()) / "journal.jsonl")
    if 片根 is not None and (not str(片根).strip()):
        raise ValueError("片根 给了空串；要么不给（走 relay 自己的 ROOT），要么给一个目录")
    R = 接力册
    old, 写, 会写, 已有, 没抽 = R.ROOT, [], [], [], []
    老根 = os.environ.get("RELAY_ROOT")
    if 片根 is not None:
        # 2026-11-15 01:30 修：接力册 11-14 改成「根用到再问」之后，片路径走 _根()，
        # 不再读 ROOT 这个属性——只设 R.ROOT 等于没改道（原先就有这个洞，测试指临时目录
        # 其实一直在读生产片根）。真正的开关是 RELAY_ROOT。
        os.environ["RELAY_ROOT"] = str(片根)
    try:
        账行 = 页账(账)
        for blk in 模型块(接力):
            正文 = "\n".join(blk["正文"]).strip()
            if not 正文:
                没抽.append((blk["标题"], "块是空的（标题后面没有一行正文）"))
                continue
            歧 = []
            seg = 找段(blk, 账行, 歧义=歧)
            if seg is None:
                if 歧:
                    没抽.append((blk["标题"],
                                "同一分钟有 %d 个会话的段都对得上（%s），认不出该挂谁——要人指认"
                                % (len(歧), "、".join(sorted({str(x.get("页") or "") for x in 歧})))))
                else:
                    没抽.append((blk["标题"], "页账里没有对得上的段（同一天/跨零点段里，或落盘那一刻），认不出页号"))
                continue
            key = seg["片键"]
            p = R.片路径(key)
            if p is None:
                没抽.append((blk["标题"], "片键不合接力路径的格式（%s）" % key))
                continue
            if R.有片(key):
                已有.append(key)
                continue
            if dry:
                会写.append((key, str(p)))
                continue
            路, ok = R.写片(key, blk["标题"], 正文)
            if ok:
                写.append((key, str(路)))
            else:
                已有.append(key)
    finally:
        R.ROOT = old
        if 老根 is None:
            os.environ.pop("RELAY_ROOT", None)
        else:
            os.environ["RELAY_ROOT"] = 老根
    return {"几片": len(会写) if dry else len(写), "写": 写, "会写": 会写, "已有": 已有,
            "没抽": 没抽, "dry": bool(dry), "接力": str(接力), "账": str(账)}
