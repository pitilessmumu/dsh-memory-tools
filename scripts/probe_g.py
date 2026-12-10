# -*- coding: utf-8 -*-
"""离线探针 G：合并改成逐行转抄（不挑不写，只抄「第 N 段：」后面那行）。"""
import os
import sys

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
sys.path.insert(0, os.path.join(WS, "helper_service"))
import helper_server as h  # noqa: E402

SEG = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
TAG = sys.argv[2] if len(sys.argv) > 2 else "g"

SEG_SYS = (
    "你是中文摘要助手。下面是长文的第 {i}/{n} 个片段。你的任务只有「照抄」，不许改写。\n"
    "严格按下面两段输出，段名照抄，前后不要任何别的话：\n"
    "【结论】\n"
    "原样抄这一段里带比分的那一句（「数字:数字」这种）；没有比分，就原样抄带年份的第一句。"
    "只抄一句，一个字都不许改。\n"
    "【要点】\n"
    "最多 5 条，每条一行，原样复制这一段里带年份或数字的句子，一个字都不改（含数字和标点）。"
    "不要总结，不要改写，不要写原文里没有的数字。"
)
MERGE_SYS = (
    "你在做逐行转抄，不是写摘要。下面每一段的第一行都是「第 N 段：一句话」。\n"
    "【结论】\n"
    "把每一段冒号后面那一句话原样抄下来，按顺序，每句一行，最多 6 句，总字数不超过 600。\n"
    "一个字都不许改，不许合并两句，不许概括，不许加自己的话，不许写材料里没有的数字。\n"
    "【要点】\n"
    "把上面抄过的句子再原样列 6 条，每条一行。\n"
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
    blocks.append("第 %d 段：%s\n%s" % (i, s, "\n".join("- " + x for x in hh[:5])))
merged = "\n\n".join(blocks)

raw = h.call_lm([{"role": "system", "content": MERGE_SYS},
                 {"role": "user", "content": "下面各段，逐行转抄：「第 N 段：」后面那句原样抄一遍。\n\n" + merged}], 600)
summary, hits, missed = h.parse_answer(raw, 600)

out = ["# 探针 %s seg=%d 段数=%d 合并输入=%d 字" % (TAG, SEG, len(segs), len(merged)),
       "\n## 结论（%d 字）\n%s" % (len(summary), summary),
       "\n## 要点\n" + "\n".join("- " + x for x in hits),
       "\n## 缺口\n" + missed]
open(os.path.join(WS, ".dsh-switchman", "eval", "probe-%s-%d.md" % (TAG, SEG)), "w", encoding="utf-8").write("\n".join(out))
keys = ["2014", "5:0", "4:1", "三比零", "60战", "九段", "退役", "21天", "40天", "100:0", "3天"]
print(TAG, SEG, "segs=%d merged=%d summary=%d" % (len(segs), len(merged), len(summary)))
print("summary_keys=" + ",".join(k for k in keys if k in summary))
print("material_keys=" + ",".join(k for k in keys if k in merged))
