# -*- coding: utf-8 -*-
"""轮号表：从柜里生成，不手改。

木木 2026-11-10 22:37 点出来的毛病：同一份事实几处副本，改一处忘一处就漂——那晚轮号表
跟柜子就漂了一格（02:12-03:38 针上改成 5、表里还写着 6）。所以这张表收成派生件：
轮号只认柜里的针，人话那两栏（这段聊什么／为什么选）放边上那个 `轮号理由.json`。

用法：
    python 轮号表.py --生成                     把 2026-11-04 的表按柜重写一遍
    python 轮号表.py --生成 --天 2026-11-05
    python 轮号表.py --对账                     只比不写：磁盘上的表跟柜子对不对得上
    python 轮号表.py --搬理由 <旧表.md>          把旧表里人话那两栏搬进 json（一次性）

退码：对账一致 0；不一致 1（并列出哪几段不同）；生成成功 0。

2026-11-16 00:54 改接线：原件躺在 `run-已下架-20261114\`，靠 V2 的 `取册` 装抽屉（那一层
11-14 拆骨时撤了，直接跑报 `No module named '取册'`）。这里换成 `共用.册` 的正门：
抽屉走 `册\抽屉`、落点走 `册\路径.重审根()`，判据和表样一个字没动。
运行要 PYTHONPATH 指到 `.dsh-switchman\v3\run`（跟 轮次表.py 一样的走法）。
"""
import argparse
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 —— 老 python 或已换流，都不该连累这张表
    pass

try:
    from 共用.册 import 抽屉
    from 共用.册 import 路径 as 路径册
except ImportError as e:                     # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("轮号表：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

重审 = 路径册.重审根()
理由库 = 重审 / "轮号理由.json"

头几行 = (
    "锚＝这一段里第几轮。判据：落在「他说出正题需求」那一轮，不落在寒暄、命令输出、跑腿汇报上。",
    "（2026-11-10 22:34 补：一轮＝他问＋我答，他连着问两句算同一轮——跟查看器一个口径。"
    "02:12-03:38 因此从 6 改成 5。）",
    "这张表是派生件，不许手改：轮号从柜里来（`run\\轮号表.py --生成`），"
    "人话那两栏在 `轮号理由.json`。表跟柜漂了就跑 `--对账`，它退 1 并指出来。",
)


def 表路(天):
    return 重审 / ("轮号表-%s.md" % 天)


def 读理由():
    if not 理由库.is_file():
        return {}
    with 理由库.open(encoding="utf-8") as f:
        return json.load(f)


def 写理由(库):
    重审.mkdir(parents=True, exist_ok=True)
    with 理由库.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(库, f, ensure_ascii=False, indent=1, sort_keys=True)


def 行们(柜, 天, 库):
    """按柜里这个天的针排一行一段；缺轮号的写「—」并留一句为什么。"""
    针们 = sorted([k for k in 柜["针"] if k["天"] == 天], key=lambda k: k["段"])
    出 = []
    for k in 针们:
        段 = k["段"]
        键 = "%s %s" % (天, 段)
        记 = 库.get(键) or {}
        轮 = k.get("轮")
        谈 = (记.get("聊什么") or "（没写）").strip()
        为 = (记.get("为什么") or "（没写）").strip()
        出.append("| %s | %s | %s | %s | %s |" % (天, 段, 轮 if 轮 else "—", 谈, 为))
    return 针们, 出


def 拼(柜, 天, 库):
    针们, 行 = 行们(柜, 天, 库)
    没轮 = [k["段"] for k in 针们 if not k.get("轮")]
    文 = ["# 轮号表 · %s（%d 段）" % (天, len(针们)), ""]
    文 += list(头几行) + [""]
    文.append("| 天 | 段 | 轮号 | 这一段聊的是什么（一句） | 为什么选这一轮（≤20字） |")
    文.append("|---|---|---|---|---|")
    文 += 行
    文.append("")
    if 没轮:
        说明 = 库.get("%s 备注" % 天) or {}
        话 = 说明.get("没轮号") if isinstance(说明, dict) else ""
        文.append("备注：%s 这 %d 段没有轮号（%s）。%s" % (
            天, len(没轮), "、".join(没轮), (话 or "").strip()))
    return "\n".join(文).rstrip("\n") + "\n"


def 生成(args):
    天 = 抽屉.检天(args.天)
    柜 = 抽屉.读(None)
    库 = 读理由()
    文 = 拼(柜, 天, 库)
    路 = 表路(天)
    重审.mkdir(parents=True, exist_ok=True)
    with 路.open("w", encoding="utf-8", newline="\n") as f:
        f.write(文)
    print("生成：%s" % 路)
    print("  %d 段，其中 %d 段没轮号" % (文.count("| " + 天 + " |"), 文.count("| — |")))
    return 0


def 对账(args):
    天 = 抽屉.检天(args.天)
    柜 = 抽屉.读(None)
    库 = 读理由()
    想 = 拼(柜, 天, 库)
    路 = 表路(天)
    if not 路.is_file():
        print("表不在：%s（先跑 --生成）" % 路)
        return 1
    with 路.open(encoding="utf-8") as f:
        现在 = f.read()
    if 现在 == 想:
        print("一致：%s 跟柜子对得上（%d 段）" % (路.name, 想.count("| " + 天 + " |")))
        return 0
    差 = []
    旧行 = [x for x in 现在.splitlines() if x.startswith("| " + 天)]
    新行 = [x for x in 想.splitlines() if x.startswith("| " + 天)]
    旧 = {x.split("|")[2].strip(): x for x in 旧行}
    新 = {x.split("|")[2].strip(): x for x in 新行}
    for 段 in sorted(set(旧) | set(新)):
        if 旧.get(段) != 新.get(段):
            差.append((段, 旧.get(段), 新.get(段)))
    if 差:
        print("不一致 %d 段（表 vs 柜）：" % len(差))
        for 段, 旧行文, 新行文 in 差:
            print("  %s" % 段)
            print("    表：%s" % (旧行文 or "（表里没有这一段）"))
            print("    柜：%s" % (新行文 or "（柜里没有这一段）"))
    else:
        print("行都一样，差在表头或备注——跑 --生成 覆盖掉。")
    return 1


def 搬理由(args):
    旧 = Path(args.旧表)
    if not 旧.is_file():
        print("旧表不在：%s" % 旧)
        return 1
    with 旧.open(encoding="utf-8") as f:
        行们 = f.read().splitlines()
    库 = 读理由()
    搬 = 0
    for x in 行们:
        if not x.startswith("| "):
            continue
        列 = [c.strip() for c in x.strip("|").split("|")]
        if len(列) < 5 or not 列[1][:2].isdigit():
            continue
        库["%s %s" % (列[0], 列[1])] = {"聊什么": 列[3], "为什么": 列[4]}
        搬 += 1
    备注 = [x for x in 行们 if x.startswith("备注：")]
    if 备注:
        库.setdefault("2026-11-04 备注", {})["没轮号"] = 备注[0][3:].strip()
    写理由(库)
    print("搬了 %d 段的人话到 %s" % (搬, 理由库))
    return 0


def 主(argv):
    p = argparse.ArgumentParser(description="轮号表：从柜里生成，不手改")
    组 = p.add_mutually_exclusive_group(required=True)
    组.add_argument("--生成", action="store_true")
    组.add_argument("--对账", action="store_true")
    组.add_argument("--搬理由", dest="旧表")
    p.add_argument("--天", default="2026-11-04")
    args = p.parse_args(argv)
    if args.生成:
        return 生成(args)
    if args.对账:
        return 对账(args)
    return 搬理由(args)


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
