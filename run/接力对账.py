# -*- coding: utf-8 -*-
r"""接力 ↔ 轴 对账：一块交接该落在某一段轴上，一段轴也该有它自己的交接块。

为什么还要看页里的接力：`记忆\接力.md` 会裁档（旧块挪进备份、只留最近的），
历史段的交接块活在 `记忆\<日期>\<段>\*-接力.md` 里。只查 `接力.md` 会把「已裁档」
误报成「缺块」，那就成了制造问题。

三样各报各的（只报事实，不改文件）：
  1. 块无轴：接力.md 里有这一块，轴上却找不到盖住它的段；
  2. 真缺块：这段轴上没有块，它自己的页里也没有交接内容（抄一句「这一段没有模型交接块」
     不算交接内容）；
  3. 段界不查——段界是程序在压缩那一刻盖的章，自带交接文档与三样记录，不是「指认下一块」。

用法：python .dsh-switchman\run\接力对账.py [--day 2026-11-06]

2026-11-16 00:55 改接线：原件躺在 `run-已下架-20261114\`，读轴靠同目录那个 V2 的
`轴模块.py`（`run` 一搬就没这个东西）。这里换成 `共用.册` 的正门：读轴走
`册\轴.读轴(天)`，根和页走 `册\路径`，判据一条没动。
运行要 PYTHONPATH 指到 `.dsh-switchman\v3\run`。
"""
import argparse
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

try:
    from 共用.册 import 路径 as 路径册
    from 共用.册 import 轴 as 轴册
except ImportError as e:                     # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("接力对账：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

ROOT = 路径册.根()
RELAY = 路径册.记忆() / "接力.md"
PAGES = 路径册.记忆()

RE_HEAD = re.compile(r"^##\s+(?P<kind>段界（程序标）·\s*)?(?P<what>压缩交接|换壳交接)\s*—\s*"
                     r"(?P<day>\d{4}-\d{2}-\d{2})\s+(?P<t>\d{1,2}:\d{2}(?::\d{2})?)"
                     r"（session\s+(?P<sid>[0-9a-zA-Z-]+)）")
# 2026-11-12 05:50 加：段号。行首允许一个可选字母号（`- A 04:16-05:11 …`），
# 写成不捕获组，组号不变；没有号的老行照旧。
RE_ROW = re.compile(
    r"^-\s+(?:[A-Za-z]{1,2}\s+)?(?:(?P<day>\d{4}-\d{2}-\d{2})\s+)?(?P<start>\d{1,2}:\d{2}(?::\d{2})?)-"
    r"(?:(?:\d{4}-\d{2}-\d{2})\s+)?(?P<end>\d{1,2}:\d{2}(?::\d{2})?|\?\?)"
    r"\s*\[(?P<sid>[0-9a-zA-Z-]+)\]")
SEG = re.compile(r"^\s*(\d{1,2})[.:](\d{2})\s*[-–—]\s*(\d{1,2})[.:](\d{2})(?:-[0-9a-f]{8})?\s*$")
TOL = 5 * 60
MIN_RELAY_BYTES = 300  # 页里的接力文件小于这个数，基本就是那句「没有交接块」的如实记


def secs(t):
    p = [int(x) for x in t.split(":")]
    return p[0] * 3600 + p[1] * 60 + (p[2] if len(p) > 2 else 0)


def hm(s):
    return "%02d:%02d" % (s // 3600, (s % 3600) // 60)


def relay_blocks():
    blocks = []
    for ln in RELAY.read_text(encoding="utf-8").split("\n"):
        m = RE_HEAD.match(ln.strip())
        if not m or m.group("kind"):
            continue
        blocks.append({"day": m.group("day"), "t": secs(m.group("t")), "sid": m.group("sid"),
                       "what": m.group("what")})
    return blocks


def axis_rows(day):
    """这一天轴上的段（只问正本；镜像副本改了看不出来）。轴不在就当没有段。"""
    try:
        得 = 轴册.读轴(day)
    except FileNotFoundError:
        return []
    out = []
    for 段 in 得["段"]:
        起, 止 = 段["起"], 段["止"]
        out.append({"s": 起.hour * 3600 + 起.minute * 60 + 起.second,
                    "e": 止.hour * 3600 + 止.minute * 60 + 止.second,
                    "sid": 段["会话"], "start": "%02d:%02d" % (起.hour, 起.minute),
                    "end": "%02d:%02d" % (止.hour, 止.minute)})
    return out


def inside(t, r, tol=TOL):
    s, e = r["s"], r["e"]
    if e <= s:  # 跨午夜
        e += 24 * 3600
        if t < s:
            t += 24 * 3600
    return s - tol <= t <= e + tol


def page_has_relay(day, r):
    """这一段的页里有没有真交接内容（只有那句「没有交接块」不算）。"""
    base = PAGES / day
    if not base.is_dir():
        return False
    for d in base.iterdir():
        if not d.is_dir():
            continue
        m = SEG.match(d.name)
        if not m:
            continue
        h1, m1, h2, m2 = (int(x) for x in m.groups())
        ps, pe = h1 * 3600 + m1 * 60, h2 * 3600 + m2 * 60
        if pe <= ps:
            pe += 24 * 3600
        if not (ps <= r["s"] + TOL and pe >= r["e"] - TOL):
            continue
        for f in d.glob("*-接力.md"):
            try:
                if f.stat().st_size >= MIN_RELAY_BYTES and "没有模型交接块" not in f.read_text(encoding="utf-8")[:200]:
                    return True
            except OSError:
                pass
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day")
    a = ap.parse_args()
    blocks = relay_blocks()
    days = sorted({b["day"] for b in blocks})
    if a.day:
        days = [a.day]
    bad = 0
    shelved = 0
    for day in days:
        rows = axis_rows(day)
        bl = [b for b in blocks if b["day"] == day]
        no_axis = [b for b in bl if not any(inside(b["t"], r) for r in rows)]
        gaps = []
        for r in rows:
            if any(inside(b["t"], r) for b in bl):
                continue
            if page_has_relay(day, r):
                shelved += 1
                continue
            gaps.append(r)
        if no_axis or gaps:
            print("== %s：接力.md 块 %d / 轴 %d" % (day, len(bl), len(rows)))
            for b in no_axis:
                print("   块无轴：%s %s [%s]" % (day, hm(b["t"]), b["sid"]))
                bad += 1
            for r in gaps:
                print("   真缺块：%s-%s [%s]（页里也只剩一句「没有交接块」）" % (r["start"], r["end"], r["sid"]))
                bad += 1
    print("合计：对不上 %d 处；块在页里、接力.md 已裁档的 %d 段" % (bad, shelved))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
