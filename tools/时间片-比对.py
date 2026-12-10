# -*- coding: utf-8 -*-
"""逐键对时间片搬前搬后两份底稿：有一个键不一样就算失败，并指出是哪一条哪一键。

用法：
    python .dsh-switchman\\tools\\时间片-比对.py 基线.json 搬后.json
"""
import json
import sys


def 走(前, 后, 路, 差):
    """递归比两个值，把不一样的地方记成 (路径, 前, 后)。"""
    if type(前) is not type(后):
        差.append((路, 前, 后))
        return
    if isinstance(前, dict):
        for k in sorted(set(前) | set(后)):
            if k not in 前 or k not in 后:
                差.append((路 + "." + str(k), 前.get(k, "（缺）"), 后.get(k, "（缺）")))
            else:
                走(前[k], 后[k], 路 + "." + str(k), 差)
        return
    if isinstance(前, list):
        if len(前) != len(后):
            差.append((路 + "[长度]", len(前), len(后)))
        for i, (a, b) in enumerate(zip(前, 后)):
            走(a, b, 路 + "[%d]" % i, 差)
        return
    if isinstance(前, float) and isinstance(后, float):
        if abs(前 - 后) > 1e-9:
            差.append((路, 前, 后))
        return
    if 前 != 后:
        差.append((路, 前, 后))


def main():
    if len(sys.argv) < 3:
        print("用法：python 时间片-比对.py <基线.json> <搬后.json>")
        return 2
    with open(sys.argv[1], encoding="utf-8") as f:
        基 = json.load(f)
    with open(sys.argv[2], encoding="utf-8") as f:
        后 = json.load(f)
    差 = []
    if 基["问题"] != 后["问题"]:
        差.append(("问题表", 基["问题"], 后["问题"]))
    前表 = {x["q"]: x for x in 基["条目"]}
    后表 = {x["q"]: x for x in 后["条目"]}
    for q in 基["问题"]:
        if q not in 后表:
            差.append((q + "（整条缺）", "有", "没有"))
            continue
        for 支 in ("piece", "piece_segs_off"):
            走(前表[q][支], 后表[q][支], "%s | %s" % (q, 支), 差)
    键 = sorted({d[0].split(" | ")[-1].split("[")[0] for d in 差})
    print("比了 %d 条问题 × 2 种调法" % len(基["问题"]))
    print("不一样的键 %d 处" % len(差))
    for 路, a, b in 差[:40]:
        print("  · %s：前=%r 后=%r" % (路, a, b))
    if 差:
        print("涉及到的键：%s" % "、".join(键))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
