# -*- coding: utf-8 -*-
"""柜 ⇄ 邮箱树 对账（只读）：柜里每根针都说自己挂在哪几格，树上那格该有目录、该有卡。

为什么查这个（2026-11-29）：清单里那条「抽屉存柜直写没攻——绕过投递直接写柜，账会不会对不上」。
`投递.上架()` 自己写着「落针不在这层：踩() 上架成功后才顺手落，落不成不回滚」——那就是说
「树上有卡、柜里没针」是可能出现的；反过来，`落针` 也能不经投递直接往柜里挂针。两头都能单独发生，
所以要对账，不能靠读代码猜。

只管一个方向：柜 → 树。报四种：目录在不在、目录里有没有 md、这个段的卡有没有（按文件名或正文里
出现段起点判）、以及整批计数。一行都不写盘，不改柜、不改树。

用法：python .dsh-switchman\\run\\验-柜树对账-20261129.py [--样例 8]
"""
import argparse
import io
import os
import re
import sys

_这里 = os.path.abspath(__file__)
_SW = os.path.dirname(os.path.dirname(_这里))
sys.path.insert(0, os.path.join(_SW, "v3", "run"))

from 共用.册 import 抽屉, 路径  # noqa: E402


def 读卡(路):
    try:
        with io.open(路, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--样例", type=int, default=6)
    参 = ap.parse_args()

    柜 = 抽屉.读(抽屉.柜路径())
    if not 柜:
        print("柜读不到：%s" % 抽屉.柜路径())
        return 2
    # 2026-11-30（任务清单第 7 条查出来的）：原来拿 `抽屉.文件夹根()` 当树，那是
    # `sandbox-v3\记忆\抽屉`——按设计只建目录、不写 .md，针的卡在邮箱树里。拿错树会
    # 固定报出几百处假红（目录缺/目录空），把真问题埋掉。卡在哪棵树，就查哪一棵。
    根 = 路径.邮箱树()
    针们 = 柜.get("针") or []
    计 = {"针": len(针们), "格引用": 0, "目录缺": 0, "目录空": 0, "没这个段的卡": 0}
    样 = {"目录缺": [], "目录空": [], "没这个段的卡": []}

    for k in 针们:
        天, 段 = k.get("天"), k.get("段") or ""
        起 = (段.split("-")[0] if "-" in 段 else 段).strip()[:5]   # 00:47
        for x, y in (k.get("格") or []):
            计["格引用"] += 1
            try:
                层 = 抽屉.路径(柜, x, y, 天)
            except Exception as e:  # noqa: BLE001 —— 一格算不出路径本身就是账不对
                计["目录缺"] += 1
                样["目录缺"].append("%s %s(%d.%d) 算不出路径：%s" % (天, 段, x, y, e))
                continue
            目录 = os.path.join(str(根), *层)
            if not os.path.isdir(目录):
                计["目录缺"] += 1
                样["目录缺"].append("%s %s → %d.%d 目录不在（%s）"
                                  % (天, 段, x, y, "/".join(层)))
                continue
            文件们 = [p for p in os.listdir(目录) if p.endswith(".md")]
            if not 文件们:
                计["目录空"] += 1
                样["目录空"].append("%s %s → %d.%d 目录在、没有 md（%s）"
                                  % (天, 段, x, y, "/".join(层)))
                continue
            命中 = False
            for p in 文件们:
                全 = os.path.join(目录, p)
                文 = 读卡(全)
                if 起 and (起 in p or 起 in 文):
                    命中 = True
                    break
            if not 命中:
                计["没这个段的卡"] += 1
                样["没这个段的卡"].append("%s %s → %d.%d 目录里 %d 份 md，没有提「%s」的"
                                      % (天, 段, x, y, len(文件们), 起))

    print("柜：%s" % 抽屉.柜路径())
    print("树根：%s" % 根)
    print("针 %d 根，格引用 %d 次；目录缺 %d、目录空 %d、没这个段的卡 %d"
          % (计["针"], 计["格引用"], 计["目录缺"], 计["目录空"], 计["没这个段的卡"]))
    for 类 in ("目录缺", "目录空", "没这个段的卡"):
        if 样[类]:
            print("\n%s（前 %d 条）：" % (类, 参.样例))
            for s in 样[类][:参.样例]:
                print("  · " + s)
    坏 = 计["目录缺"] + 计["目录空"] + 计["没这个段的卡"]
    print("\n结论：%s" % ("柜和树这两头对不上 %d 处" % 坏 if 坏 else "柜里每根针在树上都找得到落点"))
    return 0 if 坏 == 0 else 3


if __name__ == "__main__":
    sys.exit(主())
