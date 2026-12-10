# coding: utf-8
"""门二入口的夹具：正本轴行怎么拆栏（第一栏紧跟在方括号后面、没有「｜」那种也要认）。

跑法：python .dsh-switchman\v3\run\共用\册\测试_门二.py
"""
import importlib.util
import os
import shutil
import sys
import tempfile

此处 = os.path.dirname(os.path.abspath(__file__))
入口 = os.path.abspath(os.path.join(此处, "..", "..", "门二.py"))
spec = importlib.util.spec_from_file_location("门二", 入口)
门二 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(门二)  # 它自己会把 stdout 包成 utf-8，这里不再包第二层

过 = 0
不过 = 0
错们 = []


def 核(名, 得, 应):
    global 过, 不过
    if 得 == 应:
        过 += 1
    else:
        不过 += 1
        错们.append("%s：得到 %r，应为 %r" % (名, 得, 应))


行甲 = ("- C 18:28:58-21:55:27 [3954db17] 做了什么：段表取壳缩口落地，292/7/19；轴写缺轴先问诞生落地｜"
        "聊了什么：把段表口径聊清｜停在哪：四刀全落地、无代码在改｜原话（木木 2026-12-09 21:54:38，一字未改）：没有，空壳那个")
行乙 = ("- D 21:56:23-22:40:11 [3954db17] ｜做了什么：门结构重排落成纸｜聊了什么：提前压缩怎么读｜"
        "停在哪：宿主挂载还欠着｜原话（木木 2026-12-10 00:13:56，一字未改）：这个东西其实倒无所谓")
行丙 = "- B 13:42:23-?? [3954db17]"

根 = tempfile.mkdtemp(prefix="门二轴-")
try:
    目 = os.path.join(根, ".dsh-switchman", "axis", "正本", "轴")
    os.makedirs(目)
    with open(os.path.join(目, "2026-12-09.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(行丙 + "\n" + 行甲 + "\n" + 行乙 + "\n")

    甲 = 门二.读轴栏(根, "2026-12-09", 1796812138000, "3954db17")
    核("第一栏没有竖线也认（做了什么在）", isinstance(甲, dict) and "做了什么" in 甲, True)
    核("甲-三栏齐", sorted(甲 or {}), sorted(["做了什么", "聊了什么", "停在哪", "原话"]))
    核("甲-做了什么正文", (甲 or {}).get("做了什么", "")[:6], "段表取壳缩口"[:6])
    核("甲-停在哪正文", (甲 or {}).get("停在哪", ""), "四刀全落地、无代码在改")
    核("甲-原话归一到一个键", "原话" in (甲 or {}), True)
    核("甲-原话不带栏名", (甲 or {}).get("原话", ""), "没有，空壳那个")

    乙 = 门二.读轴栏(根, "2026-12-09", 1796812140000, "3954db17")  # 21:56:23 折出来是 21:56:20，故意错
    核("钟点对不上就回 None", 乙, None)
    import datetime
    钟乙 = int(datetime.datetime(2026, 12, 9, 21, 56, 23).timestamp() * 1000)
    乙 = 门二.读轴栏(根, "2026-12-09", 钟乙, "3954db17")
    核("带竖线的行也认", (乙 or {}).get("做了什么"), "门结构重排落成纸")
    核("会话对不上就回 None", 门二.读轴栏(根, "2026-12-09", 钟乙, "deadbeef"), None)
    核("空行不炸", 门二.读轴栏(根, "2026-12-09", 钟乙, "3954db17") is not None, True)
    核("没有这一天回 None", 门二.读轴栏(根, "2020-01-01", 钟乙, "3954db17"), None)
finally:
    shutil.rmtree(根, ignore_errors=True)

print("门二入口测试 共 %d 项：过 %d、不过 %d" % (过 + 不过, 过, 不过))
if 不过:
    for x in 错们[:10]:
        print("  - " + x)
    sys.exit(1)
sys.exit(0)
