# coding: utf-8
"""看重合度：读 `.dsh-switchman\\state\\重合度账.jsonl`，把「哪一段偏低、偏低多少」摆出来。

为什么要有这个读口（2026-12-07 复审点出来的）：核段头只写不读，那本账就是一张没人看的空账——
看起来像「没有偏低段」，其实是没人翻。判据是「放行 + 监测」，监测那一半得有人能看见。

用法：
    看重合度.py [--条 20] [--只 黄|红]
退码：0 有账可看；3 账还空着（还没人落过盘）；1 账本读坏了。
"""
import argparse
import io
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

账路 = os.path.join(".dsh-switchman", "state", "重合度账.jsonl")


def main(argv):
    ap = argparse.ArgumentParser(description="读重合度账：哪一段偏低、偏低多少")
    ap.add_argument("--条", type=int, default=20, help="末尾看几条（默认 20）")
    ap.add_argument("--只", default="", choices=["", "黄", "红"], help="只看某一档")
    a = ap.parse_args(argv)

    if not os.path.exists(账路):
        print("重合度账还是空的：%s 不存在（还没有哪一段落盘时算过重合度）" % 账路)
        return 3

    行们 = []
    坏 = 0
    with io.open(账路, encoding="utf-8") as f:
        for 行 in f:
            行 = 行.strip()
            if not 行:
                continue
            try:
                行们.append(json.loads(行))
            except ValueError:
                坏 += 1  # 坏行跳过，不当成「没有这一段」
    if not 行们:
        print("重合度账里没有一条能读的行（坏 %d 行）——账本读坏了，先看看它是不是被截断" % 坏)
        return 1

    黄 = [r for r in 行们 if r.get("判") == "黄"]
    红 = [r for r in 行们 if r.get("判") == "红"]
    兜底 = [r for r in 黄 if r.get("缘由") == "兜底"]
    print("重合度账：共 %d 笔（黄 %d、黄里兜底 %d、红 %d），坏行 %d" % (len(行们), len(黄), len(兜底), len(红), 坏))

    看 = 行们 if not a.只 else [r for r in 行们 if r.get("判") == a.只]
    看 = 看[-a.条:]
    if not 看:
        print("这一档还没有一笔。")
        return 0

    print("")
    print("末尾 %d 笔（新→旧倒着排）：" % len(看))
    for r in reversed(看):
        # 2026-12-07 龙娘第三轮洞4：账有两代字段——核段头那本写 段/轴止/真起/真止/缘由，
        # 页匹配那本写 来源/轴起/轴止/页起/页止/类。读口必须两代都认，不然新账显示成一串问号。
        段 = r.get("段") or "（页匹配）"
        轴窗 = ("轴 %s-%s" % (r.get("轴起", "?"), r.get("轴止", "?"))) if r.get("轴起") is not None else ""
        页窗 = ("页 %s-%s" % (r.get("页起", r.get("真起", "?")), r.get("页止", r.get("真止", "?")))) if (
            r.get("页起") is not None or r.get("真起") is not None) else ""
        真窗 = 页窗 if r.get("页起") is not None else (
            ("真 %s-%s" % (r.get("真起", "?"), r.get("真止", "?"))) if r.get("真起") is not None else "")
        print("  %s %s [%s] %s %s %s %s（%s）"
              % (r.get("天", "?"), 段, r.get("会话", "?"), r.get("判", "?"),
                 ("来源 " + str(r.get("来源"))) if r.get("来源") else "来源 核段头",
                 轴窗, 真窗,
                 r.get("缘由") or r.get("类") or ""))

    低 = sorted([r for r in 行们 if isinstance(r.get("重合"), (int, float))], key=lambda r: r["重合"])[:5]
    print("")
    print("偏得最多的 5 笔：")
    for r in 低:
        段 = r.get("段") or (("页 %s" % r.get("页起")) if r.get("页起") is not None else "?")
        print("  %.1f%%  %s %s（%s/%s）" % (r["重合"] * 100, r.get("天", "?"), 段,
                                          r.get("判", "?"), r.get("缘由") or r.get("类") or ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
