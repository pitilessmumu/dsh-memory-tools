# -*- coding: utf-8 -*-
"""定位判册／判节的回归（2026-12-03 全审第 6 条）。

原来 None / 空列表把「模型答了『以上都不是』」和「模型根本没回话／没问」糊成
同一种空，route_sect 的冲突记录就写成「模型却判哪一册都不是」。现在判册、判节
都把状态单独带回，冲突话按状态分开说。

只打桩 sects 和外呼，不读库、不调模型。

跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_定位.py
"""
import os
import sys

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 定位  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


表 = {"册甲": [("节一", "问节一的事"), ("节二", "问节二的事")],
      "册乙": [("节三", "问节三的事")]}
表空 = {}

原sects, 原chat = 定位.sects, 定位.外呼.chat
try:
    定位.sects = lambda: 表

    # 一、模型没回话：判册回 None（老签名不变），状态是「没问到」
    定位.外呼.chat = lambda *a, **kw: None
    书, 册态 = 定位._judge_book_带状态("问一句")
    核("没回话-判册照旧回 None", 书, None)
    核("没回话-状态是没问到", 册态, "没问到")

    出 = 定位.route_sect("问一句", 定向={"归谁": ["认节"]})
    核("没回话-不写成「模型却判」", "模型却判" in 出["note"], False)
    核("没回话-note 写明没问到", "没问到" in 出["note"], True)

    # 二、模型照格式选「以上都不是」：这才是真判了「无册」
    定位.外呼.chat = lambda *a, **kw: "1. 3"
    书2, 册态2 = 定位._judge_book_带状态("问一句")
    核("都不是-判册回 None", 书2, None)
    核("都不是-状态是无册", 册态2, "无册")
    出2 = 定位.route_sect("问一句", 定向={"归谁": ["认节"]})
    核("都不是-冲突话照旧写「哪一册都不是」", "哪一册都不是" in 出2["note"], True)

    # 三、有回话、认得出册：老口仍回册名
    定位.外呼.chat = lambda *a, **kw: "1. 1"
    核("老口-认得出册仍回册名", 定位.judge_book("问一句"), "册甲")

    # 四、判节没回话 vs 判了「哪一节都不是」
    定位.外呼.chat = lambda *a, **kw: None
    节, 节态 = 定位._judge_sect_带状态("问一句", "册甲")
    核("判节没回话-照旧回空表", 节, [])
    核("判节没回话-状态是没问到", 节态, "没问到")

    序 = iter(["1. 1", None])
    定位.外呼.chat = lambda *a, **kw: next(序)
    出3 = 定位.route_sect("问一句", 定向={"归谁": ["认节"]})
    核("判节没回话-不写成「模型却判」", "模型却判" in 出3["note"], False)
    核("判节没回话-note 写明没问到", "没问到" in 出3["note"], True)

    序2 = iter(["1. 1", "1. 3"])
    定位.外呼.chat = lambda *a, **kw: next(序2)
    出4 = 定位.route_sect("问一句", 定向={"归谁": ["认节"]})
    核("判节都不是-冲突话照旧写「哪一节都不是」", "哪一节都不是" in 出4["note"], True)

    # 五、压根没册可问：单独说「没问」
    定位.sects = lambda: 表空
    出5 = 定位.route_sect("问一句", 定向={"归谁": ["认节"]})
    核("没册可问-note 写没问", "没问" in 出5["note"], True)
finally:
    定位.sects, 定位.外呼.chat = 原sects, 原chat

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
