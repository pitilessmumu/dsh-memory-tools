# -*- coding: utf-8 -*-
"""重铺 --只补：把柜里有、格文档里还没有的针行，补进 `记忆\\抽屉.md`。

木木 2026-11-17 06:23–06:28 定的三条底线，这条程序就守这三条：
  · **只加不删不改**——文档里已经有的行一个字节都不动，补的行一律是新行；
  · 补之前先备份 `记忆\\抽屉.md`（`.dsh-switchman\\backups\\`，E 盘那个备份目录沙箱写不进）；
  · 补完对一遍：原来的行必须都还在，行数只许多，不许少。
「哪几根缺」不在这里重算——直接问 `针数守卫.对格()`，口径只有那一处。

针行照文档里已有的素行写法：`- 2026-11-03 16:29-18:13`（天 + 段），
不带摘要——摘要本来就不是能生成的，等真读过那一段的人补，不编。

用法：
  python .dsh-switchman\\run\\重铺.py --只补            真补
  python .dsh-switchman\\run\\重铺.py --只补 --干跑     只报要补几行，不动文件
退出码：0 补完（或本来就不缺）；3 干跑时报着还缺、没写；1 读不到东西。
"""
import argparse
import datetime
import os
import re
import shutil
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_工 = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_工, "v3", "run"))
sys.path.insert(0, _HERE)

import 针数守卫 as 守卫  # noqa: E402

from 共用.册 import 抽屉  # noqa: E402

架名 = 守卫.架名
文档 = 守卫.文档
备份夹 = os.path.join(_工, "backups")


def _节区(块):
    """块里「抽屉：」节的区间 (起, 止)；没有这一节回 None。

    止取到 "\n---" 之前（块尾那条分隔线不属于这一节），没有分隔线就到块尾。
    """
    i = 块.find("抽屉：")
    if i < 0:
        return None
    起 = i + len("抽屉：")
    止 = 块.find("\n---", 起)
    return 起, (止 if 止 >= 0 else len(块))


def _插(块, 新行们):
    """把新针行插进这一块的「抽屉：」节首（现有的行顺序、内容都不动）。

    回补好之后的块；这一块连「抽屉：」节都没有就建一个，放在正文后面、
    块尾分隔线前面。
    """
    行文 = "\n".join("- %s %s" % (天, 段) for 天, 段 in 新行们) + "\n"
    区 = _节区(块)
    if 区 is None:
        正文 = 块.rstrip()
        尾 = ""
        if 正文.endswith("---"):
            正文 = 正文[:-3].rstrip()
            尾 = "\n\n---\n\n"
        return 正文 + "\n\n抽屉：\n\n" + 行文 + 尾
    起, 止 = 区
    节 = 块[起:止]
    行们 = 节.split("\n")
    位 = None
    for i, ln in enumerate(行们):
        if ln.strip().startswith("- "):
            位 = i
            break
    if 位 is None:                       # 节里还没有针行：接在「抽屉：」下一行空行之后
        while len(行们) > 1 and 行们[1].strip() == "":
            行们.pop(1)
        return 块[:起] + "\n\n" + 行文 + "\n".join(行们[1:]) + 块[止:]
    return 块[:起] + "\n".join(行们[:位]) + "\n" + 行文.rstrip("\n") + "\n" + "\n".join(行们[位:]) + 块[止:]


def _新块(名, 新行们):
    行文 = "\n".join("- %s %s" % (天, 段) for 天, 段 in 新行们)
    return "\n\n## %s\n\n抽屉：\n\n%s\n" % (名, 行文)


def main(argv=None):
    p = argparse.ArgumentParser(description="往格文档里只补针行")
    p.add_argument("--只补", action="store_true", help="只加柜里有、文档里没有的针行")
    p.add_argument("--干跑", action="store_true", help="只报要补几行，不动文件")
    a = p.parse_args(argv)
    if not a.只补:
        print("重铺：现在只会 --只补（别的动作还没写，别乱来）")
        return 1
    if not os.path.exists(文档):
        print("重铺：读不到格文档 %s" % 文档)
        return 1

    柜 = 抽屉.读()
    文 = open(文档, encoding="utf-8", newline="").read()
    表 = 守卫.对格(柜, 文)
    要补 = [t for t in 表 if t["缺"]]
    总数 = sum(len(t["缺"]) for t in 要补)
    if not 总数:
        print("重铺：不缺。格文档里 %d 个有针的格，一根一根都对得上。" % len(表))
        return 0

    print("重铺：要补 %d 行，动 %d 个格（%d 个格文档里整块没有，会单独立块）。"
          % (总数, len(要补), sum(1 for t in 要补 if t["态"] == "无格")))
    if a.干跑:
        for t in sorted(要补, key=lambda t: -len(t["缺"]))[:10]:
            print("  · %s架 %d.%d「%s」补 %d 行%s"
                  % (架名.get(t["x"], t["x"]), t["x"], t["y"], t["名"], len(t["缺"]),
                     "（整块新建）" if t["态"] == "无格" else ""))
        return 3

    os.makedirs(备份夹, exist_ok=True)
    戳 = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    备份 = os.path.join(备份夹, "抽屉.md.%s.bak" % 戳)
    shutil.copy2(文档, 备份)
    print("重铺：先备份到 %s（%d 字节）" % (备份, os.path.getsize(备份)))

    块列表 = 守卫.块表(文)

    # 先按块算好新块内容，再一次写完：块界是从原文学来的，别边改边找。
    改 = []
    新块们 = []
    for t in 要补:
        命 = 守卫.认块(块列表, t["x"], t["y"], t["名"])
        if 命 is None:
            新块们.append(_新块(t["名"], sorted(t["缺"])))
            continue
        改.append((命["起"], 命["止"], _插(命["文"], sorted(t["缺"]))))

    占 = {}
    for s, e, _新 in 改:
        if (s, e) in 占:
            print("重铺：两格认到了同一个块（%s）——先修认块，这一次不写，别把两格的针行塞进一处。"
                  % 文[s:s + 40].splitlines()[0])
            return 1
        占[(s, e)] = 1

    for s, e, 新 in sorted(改, key=lambda t: -t[0]):   # 从后往前改，前面的偏移才不飘
        文 = 文[:s] + 新 + 文[e:]
    for 块 in 新块们:
        文 = 文.rstrip("\n") + 块

    open(文档, "w", encoding="utf-8", newline="").write(文)

    # 对一遍：原来的每一行都还在，行数只许多。
    旧行 = open(备份, encoding="utf-8", newline="").read().splitlines()
    新行 = 文.splitlines()
    旧集 = {}
    for ln in 旧行:
        旧集[ln] = 旧集.get(ln, 0) + 1
    新集 = {}
    for ln in 新行:
        新集[ln] = 新集.get(ln, 0) + 1
    丢了 = [ln for ln, n in 旧集.items() if 新集.get(ln, 0) < n]
    多了 = len(新行) - len(旧行)
    if 丢了:
        print("重铺：补完发现原来的行少了 %d 行——**先别用**，备份在 %s" % (len(丢了), 备份))
        for ln in 丢了[:3]:
            print("  少了：%s" % ln)
        return 1
    print("重铺：补完。行数 %d → %d（+%d），原来的行一行没少。"
          % (len(旧行), len(新行), 多了))

    # 补完立刻用同一条守卫再核一遍：不该再有「文档缺针行」这一项红。
    再核 = 守卫.对格(抽屉.读())
    还剩 = sum(len(t["缺"]) for t in 再核)
    print("重铺：回核——文档里还缺 %d 行（0 才对）。" % 还剩)
    print("下一步：重建索引（.dsh-switchman\\run\\重建索引.py），不然检索还是看不见这些针。")
    return 0 if 还剩 == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
