# -*- coding: utf-8 -*-
"""离线 A/B：试「照抄型」提示词 + 不同切段大小，看材料里能不能保住 5:0 / 4:1 / 3:0。"""
import os
import re
import sys

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
sys.path.insert(0, os.path.join(WS, "helper_service"))
import helper_server as h  # noqa: E402

SEG = int(sys.argv[1]) if len(sys.argv) > 1 else 1200
TAG = sys.argv[2] if len(sys.argv) > 2 else "b"

SEG_SYS = (
    "你是中文摘要助手。下面是长文的第 {i}/{n} 个片段。严格按下面两段输出，段名照抄，前后不要任何别的话：\n"
    "【结论】\n"
    "不超过 150 字。按时间顺序写这个片段里的每个事件，每件事一句，句子里必须带年份或比分，"
    "格式如「2015年10月，AlphaGo 5:0 胜樊麾」。数字原样照抄，片段里没有的数字不要写。\n"
    "【要点】\n"
    "最多 4 条，每条一行，必须是原文里的完整句子，一个字都不改（含数字和标点）。"
)
MERGE_SYS = (
    "你是中文摘要助手。下面是若干片段的摘要。你只做两件事：挑句子、排先后。不许自己写句子。\n"
    "【结论】\n"
    "从下面材料里挑出带年份和比分的句子，整句照抄，按时间从早到晚排，每句一行，最多 6 句，总字数不超过 600。\n"
    "只能照抄，不许改写、不许合并两句、不许改任何数字；材料里没有的数字一个也不要写。\n"
    "【要点】\n"
    "挑 6 条最有用的原句照抄，每条一行。\n"
    "【缺口】\n"
    "只写材料里确实没提到的东西，拿不准就写「没有明显缺口」。"
)

text = open(os.path.join(WS, ".dsh-switchman", "eval", "doc.txt"), "r", encoding="utf-8").read()
segs = h.split_segments(text, SEG)
blocks = []
for i, seg in enumerate(segs, 1):
    msgs = [{"role": "system", "content": SEG_SYS.format(i=i, n=len(segs))},
            {"role": "user", "content": "重点：这一段的主要事实。\n\n这一段：\n\n" + seg}]
    raw = h.call_lm(msgs, 200)
    s, hh, _ = h.parse_answer(raw, 200)
    blocks.append("第 %d 段：%s\n%s" % (i, s, "\n".join("- " + x for x in hh[:4])))
merged = "\n\n".join(blocks)

raw = h.call_lm([{"role": "system", "content": MERGE_SYS},
                 {"role": "user", "content": "重点：整份材料的主要结论。\n\n各段要点：\n\n" + merged}], 600)
summary, hits, missed = h.parse_answer(raw, 600)

out = ["# 探针 %s seg=%d 段数=%d 合并输入=%d 字" % (TAG, SEG, len(segs), len(merged)),
       "\n## 结论（%d 字）\n%s" % (len(summary), summary),
       "\n## 要点\n" + "\n".join("- " + x for x in hits),
       "\n## 缺口\n" + missed,
       "\n## 合并输入\n" + merged]
path = os.path.join(WS, ".dsh-switchman", "eval", "probe-%s-%d.md" % (TAG, SEG))
open(path, "w", encoding="utf-8").write("\n".join(out))
keys = ["2014", "5:0", "4:1", "3:0", "60", "九段", "退役", "21天", "40天", "100:0", "3天"]
print(TAG, SEG, "segs=%d merged=%d summary=%d" % (len(segs), len(merged), len(summary)))
print("结论命中:", [k for k in keys if k in summary])
print("材料命中:", [k for k in keys if k in merged])
