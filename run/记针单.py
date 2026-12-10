# -*- coding: utf-8 -*-
"""记一根针单：把「压缩交接过一次、这几段该落哪一格」写一行进沙箱 state\\针单.jsonl。

为什么要这个工具：针单一直是「模型每次压缩交接现写一个一次性脚本」追加的
（`run\\收轴-20261129.py`、`run\\收这段-20261129-1634.py` …）。一次性脚本越攒越多，
散件就是这么长到 462 个的。从 2026-11-29 起，写针单一律走这一条命令，不再现写脚本。

读它的是 `模块\\落针.落单`（`_读行们` 逐行 json.loads），字段沿用老行的形状：
天 / 段 / 格们 / 名 / 说法 / 轮 / 写于，可选 会话 / 号 / 架们 / 注。

用法：
    python .dsh-switchman\\run\\记针单.py --天 2026-11-29 --段 00:47 --格 2.21
    python .dsh-switchman\\run\\记针单.py --天 2026-11-29 --段 00:47 --格 2.21,2.9 \\
        --名 领身份证 --说法 "把证交页" --轮 3 --会话 3954db17 --干跑
"""
import argparse
import datetime
import io
import json
import os
import re
import sys

_这里 = os.path.abspath(__file__)
_SW = os.path.dirname(os.path.dirname(_这里))
针单 = os.path.join(_SW, "sandbox-v3", "state", "针单.jsonl")

天_RE = re.compile(r"^20\d{2}-\d{2}-\d{2}$")
段_RE = re.compile(r"^\d{2}:\d{2}(:\d{2})?$")
# 格是「架.格」：架只有六架（1 工具 … 6 推翻的东西），格从 1 起。
# 2026-11-30 改：外审拿 `9.999` 试过，旧正则 `^\d+\.\d+$` 形状对就放，架 9 根本不存在。
格_RE = re.compile(r"^([1-6])\.(\d+)$")


def 读行们():
    出 = []
    if not os.path.isfile(针单):
        return 出
    with io.open(针单, encoding="utf-8") as f:
        for i, 行 in enumerate(f, 1):
            s = 行.strip()
            if not s:
                continue
            try:
                出.append((i, json.loads(s)))
            except ValueError:
                出.append((i, {"_坏行": s[:80]}))
    return 出


def _同一根(老行, 新行):
    """老行和新行是不是「同一根针」。

    2026-11-30 改：原来只比 天＋段前缀＋格们，会话和轮一概不看，于是
    bbbbbbbb 会话的第 3 轮会被 aaaaaaaa 会话那一行挡住、还退 0（外审隔离复核逮到的）。
    现在：天、段前缀、格们必须对上；老行里真写了的 会话／号／轮，新行不许不一样。
    老行没写的字段当「当年没记」，不算冲突——散件脚本时代写的行缺字段是常态。
    轮不一样说明这是「补轮」，不是重复，该让它写进去。
    """
    if 老行.get("天") != 新行.get("天"):
        return False
    if not str(老行.get("段", "")).startswith(str(新行.get("段", ""))):
        return False
    if sorted(老行.get("格们") or []) != sorted(新行.get("格们") or []):
        return False
    for 键 in ("会话", "号", "轮"):
        旧 = 老行.get(键)
        新 = 新行.get(键)
        if 旧 not in (None, "", 0) and 新 not in (None, "") and str(旧) != str(新):
            return False
    return True


def 主():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--天", required=True, help="YYYY-MM-DD")
    ap.add_argument("--段", required=True, help="段起点 HH:MM 或 HH:MM:SS")
    ap.add_argument("--格", default="", help="一格或多格，逗号分隔，如 2.21,2.9")
    ap.add_argument("--名", default="")
    ap.add_argument("--说法", default="")
    ap.add_argument("--轮", default="", help="第几轮；不知道就留空，别编")
    ap.add_argument("--会话", default="")
    ap.add_argument("--号", default="")
    ap.add_argument("--架们", default="", help="逗号分隔，可空")
    ap.add_argument("--注", default="")
    ap.add_argument("--干跑", action="store_true")
    参 = ap.parse_args()

    if not 天_RE.match(参.天):
        raise SystemExit("--天 要 YYYY-MM-DD，收到 %r" % 参.天)
    try:
        datetime.date.fromisoformat(参.天)
    except ValueError:
        raise SystemExit("--天 得是真日历上的日子，%r 不存在（形状对不代表有这一天）" % 参.天)
    if not 段_RE.match(参.段):
        raise SystemExit("--段 要 HH:MM 或 HH:MM:SS（段起点），收到 %r" % 参.段)
    _时分秒 = [int(x) for x in 参.段.split(":")]
    if len(_时分秒) == 2:
        _时分秒.append(0)
    时, 分, 秒 = _时分秒
    if not (0 <= 时 <= 23 and 0 <= 分 <= 59 and 0 <= 秒 <= 59):
        raise SystemExit("--段 时/分/秒 越界（时 0-23、分秒 0-59），收到 %r" % 参.段)
    格们 = [x.strip() for x in 参.格.split(",") if x.strip()]
    for g in 格们:
        m = 格_RE.match(g)
        if not m or int(m.group(2)) < 1:
            raise SystemExit("--格 要 架.格（架 1-6、格从 1 起，如 2.21），收到 %r" % g)
    轮 = None
    if 参.轮.strip():
        if not 参.轮.strip().isdigit() or int(参.轮.strip()) < 1:
            raise SystemExit("--轮 要正整数（这一段第几轮）；不知道就留空，别编，收到 %r" % 参.轮)
        轮 = int(参.轮.strip())
    架们 = [x.strip() for x in 参.架们.split(",") if x.strip()]

    行 = {"天": 参.天, "段": 参.段, "格们": 格们, "名": 参.名, "说法": 参.说法,
         "轮": 轮,
         "写于": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    for 键, 值 in (("会话", 参.会话), ("号", 参.号), ("注", 参.注)):
         if 值:
            行[键] = 值
    if 架们:
        行["架们"] = 架们

    老 = 读行们()
    撞 = [i for i, o in 老 if _同一根(o, 行)]
    if 撞:
        print("已经有一模一样的针单（第 %s 行），不加：%s"
              % ("、".join(str(x) for x in 撞), json.dumps(行, ensure_ascii=False)))
        return 0

    文 = json.dumps(行, ensure_ascii=False)
    if 参.干跑:
        print("干跑，不写。将要追加的行（%d 字节，现有 %d 行）：" % (len(文.encode("utf-8")), len(老)))
        print(文)
        return 0
    os.makedirs(os.path.dirname(针单), exist_ok=True)
    with io.open(针单, "a", encoding="utf-8", newline="\n") as f:
        f.write(文 + "\n")
    print("追加了一行（现有 %d 行）：%s" % (len(老) + 1, 文))
    return 0


if __name__ == "__main__":
    sys.exit(主())
