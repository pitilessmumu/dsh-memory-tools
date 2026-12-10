#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""探测仪 —— 体检五笔账合成一件工具（2026-11-15 04:12 木木定的做法）。

为什么单独一件：原来体检是个空壳，spawn 下架区四个脚本（check-pages.py、
轴页对账.py、check-refs.py、axis-gap.py），自己不判断、不细报，缺件时还静默退 0。
现在把这四个的判据原样搬进这一份代码：不 import 库、不 spawn 老脚本、拿起来就量。

前三笔账（判据一个字没改，改的只是「跑什么、怎么报、跟谁比」）：
  一、页账    逐字对页：一页三份齐不齐、正文跟原文是不是一字不差（差空白不算改字）。
  二、轴页对账 按「覆盖」配对（容差 5 分钟），报有轴无页 / 有页无轴。
  三、轴缝    同一会话号交叠超 90 秒算重叠；同键两行正文不同要人拆；切了没行的缝只报数点名。
  四、引用    断链（文档/代码里提到的 .py/.md 是不是真存在，点名到 文件:行号）。
  五、视图账  工作区那份只读视图（记忆\\轴\\*.md、记忆\\轴.md）跟正本
              （.dsh-switchman\\axis\\正本\\轴*）逐字对不对得上。判据用现成的
              轴模块.视图差异(cwd)，本文件一个字不重写；只补它看不见的「整个目录/汇总
              不见了会静默变绿」那一层。

用法：
  python .dsh-switchman\\run\\探测仪.py                  # 默认量今天和昨天
  python .dsh-switchman\\run\\探测仪.py --天 2026-11-14
  python .dsh-switchman\\run\\探测仪.py --近 7
  python .dsh-switchman\\run\\探测仪.py --全             # 有轴或切了页的每一天
  python .dsh-switchman\\run\\探测仪.py --跳引用         # 只量页和轴，扫全库太慢时用
  python .dsh-switchman\\run\\探测仪.py --不限条数       # 点名清单不截断

退码：
  0 = 五笔账都零红
  1 = 有红
  2 = 跑不起来 / 缺件（工作区没找着、记忆\ 或 .dsh-switchman\ 不在、视图判据装不上）
  3 = 有红，且至少一条是这一轮新冒出来的（回归）

它不做什么：不写页账（放行闸读的 .dsh-switchman\\state\\页账.json 还归 check-pages.py），
不判「该不该切页」，不替人决定合并还是补。只报事实。
"""
import argparse
import collections
import datetime
import glob
import importlib.util
import io
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ---------- 路径与基础 ----------

SEGNAME = re.compile(r"^\s*(\d{1,2})[.:](\d{2})\s*[-–—]\s*(\d{1,2})[.:](\d{2})(?:-[0-9a-f]{8})?\s*$")
HEAD = re.compile(r"^\*\*.*?\[\d{2}:\d{2}:\d{2}\]\*\*$")
SIDRE = re.compile(r"会话\s+([0-9a-f]{8})")
# 轴行：行首允许一个可选字母段号（`- A 04:16-05:11 …`）
RE_AXROW = re.compile(
    r"^-\s+(?:[A-Za-z]{1,2}\s+)?(?:(?P<day>\d{4}-\d{2}-\d{2})\s+)?"
    r"(?P<start>\d{1,2}:\d{2}(?::\d{2})?)-"
    r"(?:(?:\d{4}-\d{2}-\d{2})\s+)?"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?|\?\?)"
    r"\s*\[(?P<sid>[0-9a-zA-Z-]+)\]"
    r"(?P<body>.*)$"
)
# 引用：只认带路径前缀的，纯文件名假阳性太多（2026-11-02 实测 92 处几乎全假）
RE_REF = re.compile(
    r"(?:run|memory|helper_service|记忆|troubleshoot|\.dsh-switchman)[\\/]"
    r"[\w\-\.\u4e00-\u9fff]+\.(?:py|md)"
)
TOL_MIN = 5.0      # 轴页配对容差（轴页对账.py 的口径）
NOISE = 90         # 同页重叠噪声（秒）
MAXLIST = 40       # 每笔账点名上限，超过就写「还有 N 处」

空段记号 = {"（这段没有对话）", "(这段没有对话)", "（这段时间没有对话）"}


def 找根(起点):
    """从脚本位置往上找「同时有 记忆\\ 和 .dsh-switchman\\ 的那一层」，最多八层。

    取**最高**的那一层：.dsh-switchman\\ 自己底下也有 记忆\\ 和 .dsh-switchman\\
    （2026-11-15 第一次试跑就认到那里去了，量出一本空账），所以不能取「第一个碰上的」。
    """
    p = os.path.abspath(起点)
    命中 = None
    for _ in range(8):
        if os.path.isdir(os.path.join(p, "记忆")) and os.path.isdir(os.path.join(p, ".dsh-switchman")):
            命中 = p
        up = os.path.dirname(p)
        if up == p:
            break
        p = up
    return 命中


def 段名(name):
    """页目录名 -> (起分钟, 止分钟)；不是页目录名给 None。"""
    m = SEGNAME.match(str(name or ""))
    if not m:
        return None
    return (int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4)))


def 归一(name):
    p = 段名(name)
    if p is None:
        return str(name or "").strip()
    return "%02d.%02d-%02d.%02d" % (p[0] // 60, p[0] % 60, p[1] // 60, p[1] % 60)


def 秒(t):
    p = [int(x) for x in t.split(":")]
    return p[0] * 3600 + p[1] * 60 + (p[2] if len(p) > 2 else 0)


def 时分(s):
    return "%02d:%02d" % (s // 3600, (s % 3600) // 60)


class 报告(object):
    """收读数 + 收红点；红的每一条都带一个稳定的键（跟上一轮比用）。"""

    def __init__(self):
        self.红 = []          # [(键, 一句话)]
        self.行 = []          # 正文行
        self.计数 = collections.OrderedDict()

    def 写(self, s=""):
        self.行.append(s)

    def 记账(self, 名, 扫=0, 过=0, 红=0, 其他=""):
        self.计数[名] = {"扫": 扫, "过": 过, "红": 红, "其他": 其他}

    def 红点(self, 键, 话):
        self.红.append((键, 话))


# ---------- 一、页账：逐字对页 ----------

def 页正文(path):
    """切成一条一条正文；页头、--- 后面的附表都不算。"""
    md = io.open(path, encoding="utf-8", errors="replace").read()
    body = md.split("\n---\n")[0]
    parts, cur = [], None
    for ln in body.split("\n"):
        if HEAD.match(ln.strip()):
            if cur is not None:
                parts.append("\n".join(cur).strip())
            cur = []
        elif cur is not None:
            cur.append(ln)
    if cur is not None:
        parts.append("\n".join(cur).strip())
    return [p for p in parts if p]


class 原文档(object):
    """会话原文：先读宿主会话日志（zstd），读不出来退 events 归档。同一次运行里按 sid 缓存。"""

    def __init__(self, ws):
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or ""
        self.日志根 = os.path.join(home, ".dsh", "sessions")
        self.归档 = os.path.join(ws, ".dsh-switchman", "archive", "events", "session-%s*.jsonl")
        self.缓存 = {}
        self.源 = {}

    def 取(self, sid):
        if sid in self.缓存:
            return self.缓存[sid], self.源.get(sid, "")
        行 = self._会话日志(sid)
        源 = "会话日志"
        if 行 is None:
            行 = self._归档(sid)
            源 = "events 归档（退路）"
        self.缓存[sid] = 行
        self.源[sid] = 源 if 行 is not None else ""
        return 行, self.源[sid]

    def _会话日志(self, sid):
        try:
            import zstandard as zstd
        except Exception:
            return None
        命中 = glob.glob(os.path.join(self.日志根, "*", "session-%s*" % sid, "session.v4.jsonl.zstd"))
        if not 命中:
            命中 = glob.glob(os.path.join(self.日志根, "*", "*%s*" % sid, "session.v4.jsonl.zstd"))
        if not 命中:
            return None
        出 = []
        try:
            with open(命中[0], "rb") as fh:
                rd = zstd.ZstdDecompressor().stream_reader(fh)
                for 行 in io.TextIOWrapper(rd, encoding="utf-8", errors="replace"):
                    行 = 行.strip()
                    if not 行:
                        continue
                    o = json.loads(行)
                    t = o.get("type")
                    if t == "user/message":
                        for c in (o.get("data") or {}).get("content") or []:
                            if c.get("type") == "text" and c.get("text"):
                                出.append(c["text"].strip())
                    elif t == "assistant/message":
                        for c in ((o.get("data") or {}).get("message") or {}).get("content") or []:
                            if c.get("type") == "text" and c.get("text"):
                                出.append(c["text"].strip())
        except Exception as e:
            print("[源] 会话日志读不出来（%s）——退 events 归档" % e)
            return None
        return 出

    def _归档(self, sid):
        f = glob.glob(self.归档 % sid)
        if not f:
            return None
        出 = []
        for 行 in io.open(f[0], encoding="utf-8", errors="replace"):
            行 = 行.strip()
            if not 行:
                continue
            o = json.loads(行)
            if o.get("type") == "user/message":
                for c in (o.get("data") or {}).get("content") or []:
                    if c.get("type") == "text" and c.get("text"):
                        出.append(c["text"].strip())
            elif o.get("type") == "assistant/message":
                for c in ((o.get("data") or {}).get("message") or {}).get("content") or []:
                    if c.get("type") == "text" and c.get("text"):
                        出.append(c["text"].strip())
        return 出


def 量一页(日, 目录, 页名, 原文, 报, 上长):
    """核一页：返回这页的红条数（0 = 过）。逐条报，报出哪条哪句。"""
    红 = 0
    键前缀 = "页|%s|%s" % (日, 页名)
    对话 = glob.glob(os.path.join(目录, "*-对话.md"))
    if not 对话:
        报.写("    ✗ %s  缺 -对话.md（这一段没有页）" % 页名)
        报.红点(键前缀 + "|没对话页", "缺 -对话.md")
        return 1
    主干 = 对话[0][:-len("-对话.md")]
    for 后缀 in ("-思考.md", "-接力.md"):
        if not glob.glob(主干 + 后缀):
            报.写("    ✗ %s  缺 %s" % (页名, 后缀))
            报.红点(键前缀 + "|缺" + 后缀, "缺 " + 后缀)
            红 += 1
    if os.path.getsize(对话[0]) == 0:
        报.写("    ✗ %s  对话页是空文件" % 页名)
        报.红点(键前缀 + "|空文件", "对话页是空文件")
        return 红 + 1
    md = io.open(对话[0], encoding="utf-8", errors="replace").read()
    底下 = [l.strip() for l in md.split("\n---\n")[0].split("\n")[1:] if l.strip()]
    是空段 = bool(底下) and all(l in 空段记号 for l in 底下)
    首行 = md.split("\n", 1)[0]
    m = SIDRE.search(首行)
    txt = 页正文(对话[0])
    if 是空段:
        if not m:
            报.写("    ✗ %s  空段记号在，但页头没会话号" % 页名)
            报.红点(键前缀 + "|空段没会话号", "页头没会话号")
            return 红 + 1
        报.写("    · %s  合法空段（这段没有对话），不算不过" % 页名)
        return 红
    if not txt:
        报.写("    ✗ %s  对话页空（一个正文块都没切出来）" % 页名)
        报.红点(键前缀 + "|对话页空", "对话页空")
        return 红 + 1
    if not m:
        报.写("    ✗ %s  页头里没会话号" % 页名)
        报.红点(键前缀 + "|没会话号", "页头没会话号")
        return 红 + 1
    sid = m.group(1)
    ev, 源 = 原文.取(sid)
    if ev is None:
        报.写("    ✗ %s  原文找不到（会话日志和 events 归档都没有会话 %s）" % (页名, sid))
        报.红点(键前缀 + "|找不到原文", "找不到原文会话 %s" % sid)
        return 红 + 1
    # 原文一次回答常被拆成多个 text 块，切页会接回一条；三种拼法都试
    bigs = ["\n".join(ev), "".join(ev), "\n\n".join(ev)]
    规范 = lambda s: re.sub(r"\s+", "", s)
    bigs_n = [规范(b) for b in bigs]
    坏 = []
    for i, t in enumerate(txt, 1):
        if t in ev or any(t in b for b in bigs) or any(规范(t) in b for b in bigs_n):
            continue
        坏.append((i, t))
    过 = len(txt) - len(坏)
    if 坏:
        报.写("    ✗ %s  第 %d/%d 条对不上（基准：%s，原文 %d 条正文）"
              % (页名, 坏[0][0], len(txt), 源, len(ev)))
        for i, t in 坏[:10]:
            报.写("        第 %d 条 %d 字：%s" % (i, len(t), t[:80].replace("\n", " ")))
        if len(坏) > 10:
            报.写("        …… 还有 %d 条对不上（--不限条数 才全列）" % (len(坏) - 10))
        报.红点(键前缀 + "|对不上", "%d 条里 %d 条对不上" % (len(txt), len(坏)))
        return 红 + 1
    # 条数不作判据（判据是逐字）；页本来就是整个会话里的一段，跟原文条数不必相等
    报.写("    ✓ %s  %d 条全部逐字对上，%d 字（基准：%s）"
          % (页名, len(txt), sum(len(t) for t in txt), 源))
    for t in txt:
        上长.append(len(t))
    return 红


def 有页的天(ws):
    """记忆\\ 下所有「里面有页目录」的天。"""
    出 = []
    根 = os.path.join(ws, "记忆")
    if not os.path.isdir(根):
        return 出
    for d in sorted(os.listdir(根)):
        p = os.path.join(根, d)
        if not (os.path.isdir(p) and re.match(r"^\d{4}-\d{2}-\d{2}$", d)):
            continue
        页 = [x for x in os.listdir(p) if 段名(x) and os.path.isdir(os.path.join(p, x))]
        if 页:
            出.append(d)
    return 出


def 列页(ws, 日):
    """这一天的页目录 [(名字, 路径, 起秒, 止秒)]。"""
    根 = os.path.join(ws, "记忆", 日)
    出 = []
    if not os.path.isdir(根):
        return 出
    for name in sorted(os.listdir(根)):
        p = os.path.join(根, name)
        if not os.path.isdir(p):
            continue
        m = 段名(name)
        if not m:
            continue
        出.append((name, p, m[0] * 60, m[1] * 60))
    return 出


# ---------- 二、三、轴 ----------

def 轴天数目录(ws):
    return os.path.join(ws, ".dsh-switchman", "axis", "正本", "轴")


def 读轴(ws, 日):
    """读一天轴正本；读不到给空串。去 BOM。"""
    p = os.path.join(轴天数目录(ws), "%s.md" % 日)
    if not os.path.isfile(p):
        return ""
    try:
        return io.open(p, encoding="utf-8-sig", errors="replace").read()
    except Exception:
        return ""


def 轴行(文本):
    出 = []
    if not 文本:
        return 出
    for ln in 文本.splitlines():
        m = RE_AXROW.match(ln.strip())
        if not m:
            continue
        # 只有「整行正文就是这个占位记号」才算没写；正文里提到这个词的老行照旧算数
        # （2026-11-15：老 axis-gap 按「这行里有没有这个词」一刀切，把 5 段真行连它一起
        #  跳掉了，那些段的缝就少报了——这里只判正文本身）
        裸 = re.sub(r"[\s。，,\.、：:;；!！?？()（）\[\]【】]", "", m.group("body") or "")
        if 裸 == "AXIS-MISSING":
            continue
        起 = m.group("start")
        止 = m.group("end")
        出.append({
            "原文": ln.strip(), "起t": 起, "止t": 止,
            "起": 秒(起), "止": None if 止 in ("", "??") else 秒(止),
            "sid": m.group("sid"), "body": m.group("body").strip(),
        })
    return 出


def 覆盖(页起, 页止, 行起, 行止, 容差):
    """一段轴行算「有页」：页起点 ≤ 轴起点+容差 且 页止点 ≥ 轴止点-容差。
    跨天段（止 ≤ 起）把止往后挪一天再比。"""
    e, pe = 行止, 页止
    if e <= 行起:
        e += 24 * 3600
    if pe <= 页起:
        pe += 24 * 3600
    return 页起 <= 行起 + 容差 and pe >= e - 容差


def 量轴对账(日, 页, 行, 报):
    """有轴无页 / 有页无轴，各报各的。返回红条数。"""
    红 = 0
    tol = int(TOL_MIN * 60)
    能配 = [r for r in 行 if r["止"] is not None]
    轴孤 = []
    for r in 能配:
        抱 = [p for p in 页 if 覆盖(p[2], p[3], r["起"], r["止"], tol)]
        if not 抱:
            轴孤.append(r)
    页孤 = []
    for p in 页:
        if not any(覆盖(p[2], p[3], r["起"], r["止"], tol) for r in 能配):
            页孤.append(p)
    报.写("    %s：页 %d / 轴 %d（能配 %d）/ 轴有页 %d / 页有轴 %d"
          % (日, len(页), len(行), len(能配),
             len(能配) - len(轴孤), len(页) - len(页孤)))
    for r in 轴孤:
        报.写("      ✗ 有轴无页  %s [%s] %s-%s  ← 轴上有这一段，没切页"
              % (日, r["sid"], r["起t"], r["止t"]))
        报.红点("轴|%s|轴无页|%s|%s-%s" % (日, r["sid"], r["起t"], r["止t"]),
                "有轴无页 %s-%s" % (r["起t"], r["止t"]))
        红 += 1
    for p in 页孤:
        内 = [r for r in 能配 if r["起"] >= p[2] - tol and r["止"] <= p[3] + tol]
        话 = ("里面只有 " + "、".join("%s-%s" % (r["起t"], r["止t"]) for r in 内) + "，止点比页短") if 内 else "里面一段轴都没有"
        报.写("      ✗ 有页无轴  %s（%s-%s）  ← %s" % (p[0], 时分(p[2]), 时分(p[3]), 话))
        报.红点("轴|%s|页无轴|%s" % (日, p[0]), "有页无轴 %s" % p[0])
        红 += 1
    return 红


def 量轴缝(日, 行, 报):
    """同页重叠 > 90 秒 / 同键两行正文不同 / 切了没行。返回 (红条数, 读数)。"""
    重叠 = 孪生 = 缝 = 未定 = 0
    分组 = collections.defaultdict(list)
    for r in 行:
        if r["止"] is None:
            未定 += 1
            continue
        分组[r["sid"]].append(r)
    for sid in sorted(分组):
        rs = sorted(分组[sid], key=lambda r: (r["起"], r["止"] or 0))
        for i in range(1, len(rs)):
            p, q = rs[i - 1], rs[i]
            lap = p["止"] - q["起"]
            if p["起"] == q["起"] and p["止"] == q["止"] and p["body"] != q["body"]:
                孪生 += 1
                报.写("      ✗ 同键两行 %s [%s] %s-%s：正文不同（%d 字 / %d 字），要人来拆"
                      % (日, sid, q["起t"], q["止t"], len(p["body"]), len(q["body"])))
                报.红点("缝|%s|孪生|%s|%s-%s" % (日, sid, q["起t"], q["止t"]), "同键两行 %s" % sid)
            elif lap > NOISE:
                重叠 += 1
                报.写("      ✗ 重叠 %s [%s] %s-%s 与 %s-%s（%d 秒）"
                      % (日, sid, p["起t"], p["止t"], q["起t"], q["止t"], lap))
                报.红点("缝|%s|重叠|%s|%s-%s" % (日, sid, q["起t"], q["止t"]), "重叠 %d 秒" % lap)
            elif q["起"] > p["止"]:
                缝 += 1
                报.写("      · 没行 %s [%s] %s-%s（缝合法，只报数）" % (日, sid, p["止t"], q["起t"]))
    红 = 重叠 + 孪生
    return 红, {"重叠": 重叠, "孪生": 孪生, "缝": 缝, "未定": 未定}


# ---------- 四、引用断链 ----------

跳过目录 = ("node_modules", "pylibs", "uv-python", "uv-cache", "indextts2-studio",
            "rvc", "backups", ".git", "voice", "tmp", "archive", "cache")


def 量引用(ws, 报):
    """文档和代码里提到的 .py/.md 是不是真存在。返回 (红条数, 扫了几份)。"""
    记忆 = os.path.join(ws, "记忆")
    代码目录 = [os.path.join(ws, ".dsh-switchman", "memory"),
                os.path.join(ws, ".dsh-switchman", "run"),
                os.path.join(ws, "helper_service")]
    已知 = set()
    for 根 in (记忆, os.path.join(ws, ".dsh-switchman")) + tuple(代码目录):
        if not os.path.isdir(根):
            continue
        for dirpath, dirnames, filenames in os.walk(根):
            dirnames[:] = [d for d in dirnames if d not in 跳过目录]
            for fn in filenames:
                if fn.endswith((".py", ".md")):
                    已知.add(fn)
    if os.path.isdir(记忆):
        for fn in os.listdir(记忆):
            if fn.endswith((".py", ".md")):
                已知.add(fn)
    for fn in os.listdir(ws):
        if fn.endswith((".py", ".md")):
            已知.add(fn)

    清单 = []
    if os.path.isdir(记忆):
        for fn in os.listdir(记忆):
            if fn.endswith(".md") and fn != "现场.md":   # 现场是流水，记的是当时叫什么
                清单.append((os.path.join(记忆, fn), "记忆/" + fn))
    for d in 代码目录:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".py"):
                清单.append((os.path.join(d, fn), os.path.relpath(os.path.join(d, fn), ws).replace("\\", "/")))

    断 = []
    读不了 = 0
    for path, label in 清单:
        try:
            txt = io.open(path, encoding="utf-8", errors="replace").read()
        except Exception:
            读不了 += 1
            continue
        见过 = set()
        for m in RE_REF.finditer(txt):
            name = os.path.basename(m.group(0).replace("\\", "/"))
            if any(k in name for k in ("xxx", "名字", "你的", "某")):
                continue     # 占位符和示例不算引用
            if name in 见过:
                continue
            见过.add(name)
            if name in 已知:
                continue
            行号 = txt.count("\n", 0, m.start()) + 1
            断.append((label, 行号, name, m.group(0).replace("\\", "/")))
    for label, 行号, name, 原文 in 断:
        报.写("    ✗ %s:%d  提到 %s（找不到这个文件）" % (label, 行号, name))
        报.红点("引用|%s|%s" % (label, name), "%s:%d 提到 %s" % (label, 行号, name))
    if not 断:
        报.写("    ✓ 扫了 %d 份文档/脚本，没有指着不存在文件的引用" % len(清单))
    return len(断), len(清单), 读不了


# ---------- 五、视图账 ----------

视图模块相对 = os.path.join(".dsh-switchman", "v3", "run", "模块", "写轴", "内部", "轴模块.py")


def _装轴模块(ws, 备用根=None):
    """按文件路径把 内部\\轴模块.py 装进来，返回 (模块, 装不上的原因)。

    不 import 整个 v3 包：只装这一份文件，它自己只依赖标准库。
    --根 指到临时造的工作区时那边没有 v3，就退回来用本工具自己所在工作区的那一份——
    判据函数只看传进去的 cwd，装哪一份都不影响「量的是谁」。
    """
    候选 = []
    for 根 in (ws, 备用根):
        if not 根:
            continue
        p = os.path.join(根, 视图模块相对)
        if p not in 候选:
            候选.append(p)
    for p in 候选:
        if not os.path.isfile(p):
            continue
        try:
            目录 = os.path.dirname(p)
            if 目录 not in sys.path:
                sys.path.insert(0, 目录)
            spec = importlib.util.spec_from_file_location("_探测仪_轴模块", p)
            模 = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(模)
            return 模, ""
        except Exception as e:
            return None, "%s 装不上（%s: %s）" % (p, type(e).__name__, e)
    return None, "找不到判据文件 %s" % "、".join(候选)


def _目录下天文件(目录):
    """目录下的 .md（不递归）；目录不在给空列表。"""
    if not os.path.isdir(目录):
        return []
    return [x for x in sorted(os.listdir(目录))
            if x.lower().endswith(".md") and os.path.isfile(os.path.join(目录, x))]


def 量视图(ws, 报, 备用根=None):
    """核只读视图（记忆\\轴\\*.md、记忆\\轴.md）跟正本（.dsh-switchman\\axis\\正本\\轴*）。

    判据全在 轴模块.视图差异(cwd) 里，这里一个字不重写、不改它。
    这里只补它看不见的一层：整个目录或汇总不见了，它按「没东西」算，会静默变绿——
    2026-11-14 09:04 那次断链就是这个形状，冻了一整天没人发现。
    返回 (红条数, 核了几件, 跑不起来的坏处)。
    """
    正本天 = os.path.join(ws, ".dsh-switchman", "axis", "正本", "轴")
    视图天 = os.path.join(ws, "记忆", "轴")
    正本总 = os.path.join(ws, ".dsh-switchman", "axis", "正本", "轴.md")
    视图总 = os.path.join(ws, "记忆", "轴.md")
    红 = 0
    for 名, p in ((".dsh-switchman\\axis\\正本\\轴\\", 正本天), ("记忆\\轴\\", 视图天)):
        if not os.path.isdir(p):
            报.写("    ✗ 缺 %s（整个目录不在：%s）" % (名, p))
            报.红点("视图|缺目录|" + 名, "缺 " + 名)
            红 += 1
    if 红:
        报.写("    · 目录缺了一边，逐文件比对做不了，先把上面对齐")
        return 红, 0, ""

    模, 坏 = _装轴模块(ws, 备用根)
    if 模 is None:
        报.写("    ✗ 这一笔量不了：%s" % 坏)
        return 0, 0, 坏

    # 汇总那边的盲点：视图有、正本没有，视图差异() 一个字都不说（反过来它会点名）
    if os.path.isfile(视图总) and not os.path.isfile(正本总):
        报.写("    ✗ 记忆\\轴.md 在，正本 轴.md 不在（视图多出一份正本没有的汇总）")
        报.红点("视图|记忆\\轴.md|正本没有", "视图多出 轴.md")
        红 += 1

    try:
        差 = 模.视图差异(ws)
    except Exception as e:
        return 红, 0, "视图差异() 崩了（%s: %s）" % (type(e).__name__, e)
    for 话 in 差:
        m = re.match(r"^「([^」]+)」", 话)
        # 键只认文件名：差多少字节会变，键跟着字节数变就会每轮都报「新冒出来的」
        报.红点("视图|" + (m.group(1) if m else 话), 话)
        报.写("    ✗ " + 话)
        红 += 1

    正本名 = _目录下天文件(正本天)
    视图名 = _目录下天文件(视图天)
    多出 = len([x for x in 视图名 if x not in 正本名])
    汇总件 = 1 if (os.path.isfile(正本总) or os.path.isfile(视图总)) else 0
    件 = len(正本名) + 多出 + 汇总件
    if not 红:
        报.写("    ✓ 天文件 %d 个 + 汇总 %d 份，跟正本逐字对上（判据：轴模块.视图差异）"
              % (len(正本名), 汇总件))
    报.写("   —— 视图账：核 %d 件（正本天文件 %d + 视图多出 %d + 汇总 %d）/ 红 %d"
          % (件, len(正本名), 多出, 汇总件, 红))
    报.记账("视图", 件, max(0, 件 - 红), 红, "记忆\\轴* 对 正本\\轴*")
    return 红, 件, ""


# ---------- 跟上一轮比 ----------

def 账本路径(ws):
    return os.path.join(ws, ".dsh-switchman", "state", "探测仪-读数.json")


def 读上轮(ws):
    p = 账本路径(ws)
    try:
        o = json.loads(io.open(p, encoding="utf-8").read())
        if isinstance(o, dict) and isinstance(o.get("红"), list):
            return o
    except Exception:
        pass
    return None


def 落账本(ws, 红键, 读数):
    p = 账本路径(ws)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    o = {"version": 1,
         "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
         "红": sorted(红键), "读数": 读数}
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(o, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, p)


# ---------- 主流程 ----------

def 定天数(ws, a):
    if a.天:
        return [x.strip() for x in re.split(r"[,，\s]+", a.天) if x.strip()]
    if a.全:
        days = set(有页的天(ws))
        d = 轴天数目录(ws)
        if os.path.isdir(d):
            for fn in os.listdir(d):
                m = re.match(r"^(\d{4}-\d{2}-\d{2})\.md$", fn)
                if m:
                    days.add(m.group(1))
        return sorted(days)
    今 = datetime.date.today()
    出 = []
    for i in range(max(1, a.近)):
        出.append((今 - datetime.timedelta(days=i)).isoformat())
    return sorted(出)


def main(argv):
    ap = argparse.ArgumentParser(description="探测仪：体检五笔账一件工具")
    ap.add_argument("--天", help="量哪一天，可逗号分隔多天")
    ap.add_argument("--近", type=int, default=2, help="最近几天（默认 2：今天和昨天）")
    ap.add_argument("--全", action="store_true", help="有轴或切了页的每一天")
    ap.add_argument("--跳引用", action="store_true", help="不扫引用断链（全库扫描慢）")
    ap.add_argument("--不限条数", action="store_true", help="点名清单不截断")
    ap.add_argument("--根", help="工作区根（默认从脚本位置往上找）")
    ap.add_argument("--不比", action="store_true", help="不跟上一轮比，也不落读数账")
    a = ap.parse_args(argv)

    ws = os.path.abspath(a.根) if a.根 else 找根(os.path.dirname(os.path.abspath(__file__)))
    报 = 报告()
    起 = datetime.datetime.now().astimezone()
    if ws is None:
        报.写("跑不起来：从脚本位置往上六层没找到同时有 记忆\\ 和 .dsh-switchman\\ 的工作区。")
        报.写("用 --根 指一下工作区。")
        print("\n".join(报.行))
        return 2
    缺件 = []
    if not os.path.isdir(os.path.join(ws, "记忆")):
        缺件.append("记忆\\")
    if not os.path.isdir(os.path.join(ws, ".dsh-switchman")):
        缺件.append(".dsh-switchman\\")

    天 = 定天数(ws, a)
    报.写("探测仪 %s  ·  工作区 %s" % (起.strftime("%Y-%m-%d %H:%M:%S"), ws))
    报.写("范围：%s（%d 天）%s" % ("、".join(天) if 天 else "没有可量的天", len(天),
                                  "；引用全库" if not a.跳引用 else "；跳过引用"))
    if 缺件:
        报.写("缺件：%s（这几样没有，量出来的都是残缺账）" % "、".join(缺件))
        报.红点("环境|缺件", "缺 " + "、".join(缺件))
    报.写("")

    # —— 一、页账
    页红 = 页数 = 空段 = 0
    原文 = 原文档(ws)
    上长 = []
    报.写("一、页账（逐字对页，三份齐不齐 + 正文一字不差）")
    for 日 in 天:
        页 = 列页(ws, 日)
        if not 页:
            报.写("    ✗ %s  记忆\\%s 下没有任何页目录（这一天没切页）" % (日, 日))
            报.红点("页|%s|整天没切" % 日, "%s 一页都没切" % 日)
            页红 += 1
            continue
        报.写("   %s：%d 页" % (日, len(页)))
        for name, p, s, e in 页:
            前 = len(报.红)
            量一页(日, p, name, 原文, 报, 上长)
            页数 += 1
            if len(报.红) > 前:
                页红 += len(报.红) - 前
    报.写("   —— 页账：%d 天 / 页 %d / 红 %d" % (len(天), 页数, 页红))

    # —— 二、轴页对账 + 三、轴缝
    轴红 = 缝红 = 0
    读数 = {"页": {"天": len(天), "页": 页数, "红": 页红}, "轴": {}, "缝": {}}
    报.写("")
    报.写("二、轴页对账（容差 %g 分钟，按覆盖配，不按最近起点）" % TOL_MIN)
    for 日 in 天:
        页 = 列页(ws, 日)
        行 = 轴行(读轴(ws, 日))
        if not 行 and not os.path.isfile(os.path.join(轴天数目录(ws), "%s.md" % 日)):
            if 页:
                报.写("    ✗ %s  有 %d 页，但轴正本里没有这一天（应是一个文件都没写）" % (日, len(页)))
                报.红点("轴|%s|整天没轴" % 日, "%s 有页无轴" % 日)
                轴红 += 1
            else:
                报.写("    · %s  没页也没轴，跳过" % 日)
            continue
        轴红 += 量轴对账(日, 页, 行, 报)
        读数["轴"][日] = {"页": len(页), "行": len(行)}
    报.写("")
    报.写("三、轴缝（同页重叠 > %d 秒 / 同键两行 / 切了没行）" % NOISE)
    for 日 in 天:
        行 = 轴行(读轴(ws, 日))
        if not 行:
            continue
        前 = len(报.红)
        r, 数 = 量轴缝(日, 行, 报)
        缝红 += r
        读数["缝"][日] = 数
    if not 读数["缝"]:
        报.写("    · 这段范围里没有轴行，没得量")

    # —— 四、引用
    引红 = 引份 = 0
    报.写("")
    报.写("四、引用断链（文档/代码里提到的 .py/.md 到底在不在）")
    if a.跳引用:
        报.写("    · 跳过了（--跳引用）")
    else:
        引红, 引份, 读不了 = 量引用(ws, 报)
        读数["引用"] = {"份": 引份, "红": 引红}

    # —— 五、视图账
    视红 = 视件 = 0
    坏件 = []
    报.写("")
    报.写("五、视图账（记忆\\轴\\*.md、记忆\\轴.md 跟 .dsh-switchman\\axis\\正本\\轴* 对不对得上）")
    自根 = 找根(os.path.dirname(os.path.abspath(__file__)))
    视红, 视件, 视坏 = 量视图(ws, 报, 自根)
    读数["视图"] = {"件": 视件, "红": 视红}
    if 视坏:
        坏件.append(视坏)

    # —— 小结
    总红 = len({k for k, _ in 报.红})
    报.写("")
    报.写("──────────────────────────")
    报.写("合计：页 %d（红 %d）／轴对账红 %d／轴缝红 %d／引用 %d 份（红 %d）"
          "／视图 %d 件（红 %d）→ 红 %d 条"
          % (页数, 页红, 轴红, 缝红, 引份, 引红, 视件, 视红, 总红))
    红键 = {k for k, _ in 报.红}
    上 = None if a.不比 else 读上轮(ws)
    新 = []
    if 上 is not None:
        新 = sorted(红键 - set(上["红"]))
        销 = sorted(set(上["红"]) - 红键)
        报.写("跟上一轮（%s）比：新增 %d 条 / 销掉 %d 条" % (上.get("at", "?"), len(新), len(销)))
        for k in 新[:MAXLIST]:
            报.写("    ＋ 新增 %s" % k)
        if len(新) > MAXLIST:
            报.写("    ＋ …… 还有 %d 条新增" % (len(新) - MAXLIST))
        for k in 销[:MAXLIST]:
            报.写("    － 销掉 %s" % k)
        if len(销) > MAXLIST:
            报.写("    － …… 还有 %d 条销掉" % (len(销) - MAXLIST))
    elif not a.不比:
        报.写("跟上一轮比：没有上一轮的账（第一次量？），这一轮就是基线")
    if not a.不比:
        if 坏件:
            # 判据没装上时这一轮的红集合是残缺的，落下去会把上一轮的基线冲掉
            报.写("读数账没落：这一轮跑不起来，别拿残缺的红集合盖掉上一轮基线")
        else:
            try:
                落账本(ws, 红键, 读数)
            except Exception as e:
                报.写("读数账没写成（下一轮比不了）：%s" % e)

    print("\n".join(报.行))
    if 缺件 or 坏件:
        return 2
    if 总红 == 0:
        return 0
    return 3 if 新 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
