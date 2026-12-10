# -*- coding: utf-8 -*-
"""离线探针 D：分段照抄原句 + 合并带位置锚点（首句开发方、末句退役/Zero）。"""
import os
import sys

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
sys.path.insert(0, os.path.join(WS, "helper_service"))
import helper_server as h  # noqa: E402

SEG = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
TAG = sys.argv[2] if len(sys.argv) > 2 else "d"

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
    "你是中文摘要助手。下面是若干片段各自抄下来的原句。你只做两件事：挑句子、排先后，不许自己写新句子。\n"
    "【结论】\n"
    "按时间顺序把材料里的关键事实整句照抄，每句一行，最多 6 句，总字数不超过 600。\n"
    "第一句必须写清哪一年开始、谁开发的；最后一句必须写最新版本或退役；中间写关键对局的比分。\n"
    "只能照抄原句，一个字都不许改，不许把两句拼成一句；材料里没有的数字一句也不要写。\n"
    "【要点】\n"
    "挑 6 条最有用的原句照抄，每条一行，开头写清主语（AlphaGo / Master / AlphaGo Zero）。\n"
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
                 {"role": "user", "content": "重点：整份材料的主要结论。\n\n各段要点：\n\n" + merged}], 600)
summary, hits, missed = h.parse_answer(raw, 600)

out = ["# 探针 %s seg=%d 段数=%d 合并输入=%d 字" % (TAG, SEG, len(segs), len(merged)),
       "\n## 结论（%d 字）\n%s" % (len(summary), summary),
       "\n## 要点\n" + "\n".join("- " + x for x in hits),
       "\n## 缺口\n" + missed,
       "\n## 合并输入\n" + merged]
path = os.path.join(WS, ".dsh-switchman", "eval", "probe-%s-%d.md" % (TAG, SEG))
open(path, "w", encoding="utf-8").write("\n".join(out))
keys = ["2014", "5:0", "4:1", "三比零", "60战", "九段", "退役", "21天", "40天", "100:0", "3天"]
print(TAG, SEG, "segs=%d merged=%d summary=%d" % (len(segs), len(merged), len(summary)))
print("summary_keys=" + ",".join(k for k in keys if k in summary))
print("material_keys=" + ",".join(k for k in keys if k in merged))
