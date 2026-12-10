# coding: utf-8
"""咀嚼层的自检：同一句话嚼两遍/分析两遍必须一模一样；空壳要留痕；天气句要报「没定出来」。"""
import json
import pathlib
import sys

RUN = pathlib.Path(__file__).resolve().parent.parent / "v3" / "run"
sys.path.insert(0, str(RUN))
import 共用  # noqa: E402

句 = [
    "11月4号早上6点聊了什么",
    "11月5号那天聊了什么",
    "昨天下午干了什么",
    "悬浮球是什么",
    "侧键有什么用",
    "多帧是什么",
    "犯错和任务清单",
    "换壳的水位是多少",
    "加新功能前先干什么",
    "压缩那格的闸",
    "记忆索引库用什么存的",
    "昨天悬浮球出了什么问题",
    "今天天气怎么样",
]

坏 = []
for q in 句:
    a = 共用.调("嚼", q)
    b = 共用.调("嚼", q)
    if json.dumps(a, ensure_ascii=False, sort_keys=True) != json.dumps(b, ensure_ascii=False, sort_keys=True):
        坏.append("嚼两遍不一样：%s" % q)
    if list(a.keys()) != ["原话", "词", "时间", "指代", "坐标暗示", "注"]:
        坏.append("字段不对（%s）：%s" % (q, list(a.keys())))
    if "归谁" in a:
        坏.append("嚼里不许有归谁：%s" % q)
    c = 共用.调("分析", a)
    d = 共用.调("分析", b)
    if json.dumps(c, ensure_ascii=False, sort_keys=True) != json.dumps(d, ensure_ascii=False, sort_keys=True):
        坏.append("分析两遍不一样：%s" % q)

# 空壳：一个字都拆不出来时，注里必须留痕
空 = 共用.调("嚼", "。。。")
if "空壳" not in 空.get("注", ""):
    坏.append("空壳没留痕：%s" % 空.get("注"))

# 天气句：必须归谁为空、依据为空、缺非空
天 = 共用.调("分析", 共用.调("嚼", "今天天气怎么样"))
if 天.get("归谁") != [] or 天.get("依据") != "" or not 天.get("缺"):
    坏.append("天气句没有报「没定出来」：%s" % json.dumps(天, ensure_ascii=False))

# 四类各挑一句，看归谁对不对
该 = {
    "11月4号早上6点聊了什么": "时间片",
    "悬浮球是什么": "认格",
    "换壳的水位是多少": "认节",
    "记忆索引库用什么存的": "找相关",
}
for q, 名 in 该.items():
    归 = 共用.调("分析", 共用.调("嚼", q)).get("归谁") or []
    if 名 not in 归:
        坏.append("%s 该归 %s，实际 %s" % (q, 名, 归))

if 坏:
    print("自检不过，%d 条：" % len(坏))
    for x in 坏:
        print("  · " + x)
    sys.exit(1)
print("自检全过：%d 句嚼两遍一致；空壳留痕；天气句报没定出来；四类定向都对" % len(句))
sys.exit(0)
