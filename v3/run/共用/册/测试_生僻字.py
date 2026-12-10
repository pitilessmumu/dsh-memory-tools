# -*- coding: utf-8 -*-
"""生僻字词典自测：坏编码降级、追加前补换行。

2026-12-03 写（全审第 37 条）。原来 载() 只捕 OSError，坏编码的 UnicodeDecodeError
直接抛到上层；补() 直接 "a" 写，旧件末尾没换行时新词会粘在最后一行上读不出来。
这里只用 tempfile 临时件，词典正本一个字节都不碰。
跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_生僻字.py
"""
import os
import sys
import tempfile

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 生僻字

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


临时 = tempfile.TemporaryDirectory()
try:
    根 = 临时.name

    # ── 坏编码：降级读、不抛、报出来 ────────────────────────────
    坏路 = os.path.join(根, "坏编码.tsv")
    原始 = (b"# \xe8\xaf\x8d\t\xe6\x9d\xa5\xe6\xba\x90\t\xe8\xae\xb0\xe4\xb8\x8a\n"
            + "回老壳\t手补\t2026-12-01\n".encode("utf-8")
            + b"bad\xffword\t\xe6\x89\x8b\xe8\xa1\xa5\t\n"
            + "门房\t手补\t2026-12-02\n".encode("utf-8"))
    with open(坏路, "wb") as f:
        f.write(原始)

    告 = []
    表 = 生僻字.载(坏路, 告警=告)
    词 = [x["词"] for x in 表]
    核("坏编码不再抛到上层", isinstance(表, list), True)
    核("坏编码两侧的好行照旧读进来", {"回老壳", "门房"} <= set(词), True)
    核("坏编码只影响含坏字节的那一行", len(词), 3)
    核("坏编码降级有报出来",
       any("UTF-8" in x and "降级" in x for x in 告), True)
    核("没人收告警时也不炸", isinstance(生僻字.载(坏路), list), True)
    核("有() 读坏编码词典不炸",
       set(生僻字.有("昨天回老壳，门房怎么判", 坏路)) >= {"回老壳", "门房"}, True)

    # ── 追加：旧件末尾没换行，先补一个 ──────────────────────────
    旧路 = os.path.join(根, "旧件.tsv")
    with open(旧路, "wb") as f:
        f.write("旧词\t手补\t2026-12-01".encode("utf-8"))   # 故意不带结尾换行
    新写, 跳过, _ = 生僻字.补(["新词"], 来源="手补", 日子="2026-12-02", 路们=旧路)
    核("旧件末尾缺换行也能追加", (新写, 跳过), (1, 0))
    词2 = [x["词"] for x in 生僻字.载(旧路)]
    核("旧词新词都读得出来", 词2, ["旧词", "新词"])
    with open(旧路, "rb") as f:
        原2 = f.read().decode("utf-8")
    行们 = 原2.splitlines()
    核("旧件追加后仍是两行", len(行们), 2)
    核("旧词那一行没被新词粘住", 行们[0], "旧词\t手补\t2026-12-01")
    核("新词自己占一行", 行们[1], "新词\t手补\t2026-12-02")

    # ── 追加：已经有的不重写；新件带表头 ────────────────────────
    核("已有的词跳过", 生僻字.补(["旧词"], 路们=旧路)[:2], (0, 1))
    新路 = os.path.join(根, "新件.tsv")
    生僻字.补(["第一个", "第二个"], 路们=新路)
    with open(新路, "rb") as f:
        原3 = f.read()
    核("新件第一行是表头", 原3.startswith(b"# \xe8\xaf\x8d\t"), True)
    核("新件两个词都写进去了",
       [x["词"] for x in 生僻字.载(新路)], ["第一个", "第二个"])
finally:
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
