# 挂靠：不进运行链，不被谁 import。只读——不加 --铺 时一个字节都不写。
# coding: utf-8
"""拿真柜重生成三张报表，跟 reports 下盘上的比；--铺 才落盘（先备份旧的）。

报表是投影（真相在轴、原文页、柜的针与借阅账），这条验的是「投影跟柜还是同一份事实」。
注意日审那一行和格的「热度」是随时间变的，所以默认只报差异、不硬判死；
要判死就看「除时间敏感字段外是否一致」——那才是柜与报表真的漂了。

2026-11-16：三张报表的生成与落盘统一在 共用\册\抽屉.py（柜写盘就自动重铺）。
这件只读那边现成的 生成报表()／报表路径()／重铺报表()，自己不生成、不拼 reports 路径，
免得和自动重铺两份生成代码各写各的、慢慢漂开。
"""
import io
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
# 工具柜→共用→run→v3→.dsh-switchman→工作区根：五层。
WS = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", ".."))
# 路径由 壳.py 给（2026-11-16）：这件自己不插 sys.path；跑法 `python 壳.py 报表对柜.py`。
from run.共用.册 import 抽屉                    # noqa: E402

柜 = 抽屉.读()
审 = 抽屉.算日审()
铺 = "--铺" in sys.argv
件 = 抽屉.生成报表(柜, 审=审)
路 = dict(抽屉.报表路径())

# 随钟变的字段：判「漂没漂」时要先剔掉，不然每小时都在报不一致。
# 「铺于 时刻」只抹时刻本身、不剔整行：头行其余的字（标题、柜立）照样要跟盘上对得上。
RE_铺于 = re.compile(r"铺于 \d{4}-\d{2}-\d{2} \d{2}:\d{2}")
# 2026-12-03 全审第 62 步：只剔「随钟变的那几个字段」，不许按关键词整行吞。
# 原来一行里只要出现「日审：／热度 ／上次审于」就整行扔掉——格的说法里正好带着这些词时，
# 正文改了也会被当成「只差日审与热度」。现在日审状态行只认行首固定形态，热度只削分数本身，
# 同一行的其余正文（名、说法、针数…）照样参与比较。
RE_日审头 = re.compile(r"^> (?:⚠️ )?日审：")
RE_审话 = re.compile(r"^- (?:从没审过，该审了|已 [0-9]+ 小时未审，该审了"
                     r"|上次审于 [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}，还差 [0-9.]+ 小时)$")
RE_热度 = re.compile(r"热度 [0-9]+(?:\.[0-9]+)? · (?=(?:[0-9]+ 针|空针))")


def 去钟(行们):
    """剔掉随钟变的那部分：日审状态行整行去掉，热度只削分数、保留同一行的正文。"""
    留 = []
    for x in 行们:
        if RE_日审头.match(x) or RE_审话.match(x):
            continue
        留.append(RE_热度.sub("热度 <分> · ", x))
    while 留 and not 留[-1].strip():
        留.pop()
    return 留


错 = 0
for 名, 新 in 件:
    p = 路[名]
    if not os.path.isfile(p):
        print("缺：%s" % 名)
        错 += 1
        continue
    旧 = io.open(p, encoding="utf-8").read().replace("\r\n", "\n")
    旧 = RE_铺于.sub("铺于 <时刻>", 旧)
    新 = RE_铺于.sub("铺于 <时刻>", 新)
    旧行 = 旧.splitlines()
    新行 = 新.splitlines()
    if 旧.rstrip("\n") == 新.rstrip("\n"):
        print("一致：%s" % 名)
        continue
    实质 = 去钟(旧行) == 去钟(新行)
    if 实质:
        print("实质一致（只差日审与热度）：%s —— 旧 %d 行 / 新 %d 行" % (名, len(旧行), len(新行)))
    else:
        错 += 1
        旧实 = 去钟(旧行)
        新实 = 去钟(新行)
        print("漂了：%s（剔掉钟敏感字段后并不一致：旧 %d 段 / 新 %d 段）" % (名, len(旧实), len(新实)))
        n = 0
        for i in range(max(len(旧实), len(新实))):
            a = 旧实[i] if i < len(旧实) else "<无>"
            b = 新实[i] if i < len(新实) else "<无>"
            if a != b:
                print("  旧：%s" % a[:110])
                print("  新：%s" % b[:110])
                n += 1
                if n >= 4:
                    break

if 错:
    print("总结：有 %d 张真漂了" % 错)
else:
    print("总结：三张报表都跟柜对得上（差的那点只有日审与热度）")

if not 铺:
    # 2026-11-16：原来「有错就 exit 1」写在铺前面，--铺 永远走不到写盘那一段，
    # 于是次次报漂、次次没铺。现在先判铺，只有不铺才拿漂了当退码。
    if 错:
        print("（没铺：要按柜重铺加 --铺）")
        sys.exit(1)
    print("（没铺：要按柜重铺加 --铺）")
    sys.exit(0)

if 错:
    print("（按 --铺 重写这 %d 张）" % 错)

import datetime                                 # noqa: E402
戳 = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
袋 = os.path.join(WS, ".dsh-switchman", "backups", "报表-重铺-前-%s" % 戳)
os.makedirs(袋, exist_ok=True)
import shutil                                   # noqa: E402
for 名, 新 in 件:
    p = 路[名]
    if os.path.isfile(p):
        shutil.copy2(p, os.path.join(袋, 名))
# 生成与原子落盘都交给册里那一处（跟柜写盘后的自动重铺同一份代码）；件 已经算好，不再生成一遍。
抽屉.重铺报表(柜, 审=审, 件=件)
print("已重铺三张（旧的在 %s）" % 袋)
sys.exit(0)