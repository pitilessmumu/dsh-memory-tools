# -*- coding: utf-8 -*-
"""离线探针：按当前提示词压每一段，看 3B 到底交回什么，判断丢在哪一步。"""
import os
import sys

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
sys.path.insert(0, os.path.join(WS, "helper_service"))
import helper_server as h  # noqa: E402

text = open(os.path.join(WS, ".dsh-switchman", "eval", "doc.txt"), "r", encoding="utf-8").read()
segs = h.split_segments(text)
out = []
blocks = []
for i, seg in enumerate(segs, 1):
    raw = h.call_lm(h.build_segment_messages(seg, i, len(segs), ""), 200)
    s, hh, _ = h.parse_answer(raw, 200)
    block = "第 %d 段：%s\n%s" % (i, s, "\n".join("- " + x for x in hh[:4]))
    blocks.append(block)
    out.append("===== 第 %d/%d 段（原文 %d 字）=====\n%s" % (i, len(segs), len(seg), raw.strip()))
merged = "\n\n".join(blocks)
out.append("\n\n===== 合并输入（%d 字）=====\n%s" % (len(merged), merged))
path = os.path.join(WS, ".dsh-switchman", "eval", "probe-segments.txt")
open(path, "w", encoding="utf-8").write("\n\n".join(out))
print("segments:", len(segs), "merged_chars:", len(merged))
# 只打一行摘要，全文看文件
print(" ".join("s%d:%d" % (i, len(s)) for i, s in enumerate([b.split("\n")[0] for b in blocks], 1))[:300])
