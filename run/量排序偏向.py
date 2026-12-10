import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from 共用.册 import 找相关

问们 = ["记忆插件是怎么检索的", "插件注入的记忆块是从哪儿来的", "那个耳机怎么回事",
       "任务清单现在剩几条", "为什么总说测试绿不算证据"]
总 = {"木木": 0, "二夏": 0}
for q in 问们:
    r = 找相关._search_impl(q)
    segs = (r.get("segs") or [])[:10]
    计 = {"木木": 0, "二夏": 0, "其他": 0}
    for s in segs:
        k = s.get("kind") or ""
        if k in 计:
            计[k] += 1
        else:
            计["其他"] += 1
    总["木木"] += 计["木木"]
    总["二夏"] += 计["二夏"]
    print("%-18s 前%d：木木 %d／二夏 %d／其他 %d ｜ 头一条 %s(%s)" % (
        q, len(segs), 计["木木"], 计["二夏"], 计["其他"],
        (segs[0].get("anchor") if segs else "-"), (segs[0].get("kind") if segs else "-")))
print("合计前 50 段：木木 %d／二夏 %d" % (总["木木"], 总["二夏"]))
