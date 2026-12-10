# coding: utf-8
# DECISION: 只登记被两个以上活口用过的件，只被一个用的和一次性的不进账；账上没有就抛，不许猜 | when: 2026-11-12 | cause: 11:04 按工地 182 件扫出来的口径：谁要什么照账取，某件挪册只改这里一行
"""账：名字 → 哪一册。谁要什么，照这张账取，不去翻文件在哪。

这是「引用」的那一半：调用方写「我要归属」，不写「去页那册的 attrib.py」。
以后某件挪册，只改这张表的一行，别处一行不动。

只登记被两个以上活口用过的件（2026-11-12 11:04 按工地 182 件扫出来的）；
只被一个用的、和一次性的，不进账。
"""

件 = {
    "路径": ["路径"],
    "存储": ["db", "corpus", "db-build", "rebuild-index", "freshness", "key", "sources"],
    "检索": ["hybrid", "vec", "rerank", "pool", "qexpand", "route", "countq", "recall"],
    "页": ["pages", "attrib", "cut-origin", "弯管", "build-origin-day",
           "extract-origin", "gold_lib", "quiz"],
    "轴": ["axis-at-compact", "axis", "clock-index", "轴门", "supersede", "空壳册"],
    "抽屉": ["抽屉", "投递", "日审自测", "reject", "mem-to-corpus", "doctor"],
}

待判 = ["build-pages", "check-pages", "inject", "relay", "probe", "clause",
        "gate-check", "自检", "抽片"]


def 查(件名):
    """这件归哪一册；账上没有就抛，不许猜。"""
    for 册, 名字们 in 件.items():
        if 件名 in 名字们:
            return 册
    raise KeyError("账上没有这件：%s（先登记，别硬塞）" % 件名)


def 一册(册名):
    return list(件.get(册名, []))


def 数():
    return {册: len(名字们) for 册, 名字们 in 件.items()}
