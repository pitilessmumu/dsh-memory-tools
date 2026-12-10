# -*- coding: utf-8 -*-
"""拼「教练材料」：原文 + 3B 差输出 + 现有三段提示词 + 评委意见，喂给智谱。"""
import io
import os
import sys

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
EVAL = os.path.join(WS, ".dsh-switchman", "eval")
OUT = os.path.join(EVAL, "coach-input.md")

doc = open(os.path.join(EVAL, "doc.txt"), "r", encoding="utf-8").read()

raw = open(os.path.join(EVAL, "judge.txt"), "r", encoding="utf-8").read()
head, _, rest = raw.partition("===== 摘要A（3B） =====")
bad, _, _ = rest.partition("===== 摘要B")
bad = bad.strip()

sys.path.insert(0, os.path.join(WS, "helper_service"))
import helper_server as h  # noqa: E402

lim = str(h.DEFAULT_MAX)
seg_sys = h.build_segment_messages("（示例段落）", 1, 4, "")[0]["content"]
merge_sys = h.build_merge_messages("（示例段要点）", h.DEFAULT_MAX, "")[0]["content"]
short_sys = h.build_messages("（示例正文）", "", h.DEFAULT_MAX, False)[0]["content"]

params = """DEFAULT_MAX = %s（三段输出里【结论】的字数上限）
MAX_CHARS = %s（单次直接喂给模型的正文字数上限）
SEG_CHARS = %s（超过这么多字就先分段压，再合并）
SEG_MIN = %s
max_tokens = min(4096, max(400, max_chars * 2 + 200))
temperature = 0.2
模型：qwen2.5-3b-instruct（本地 LM Studio，3B 参数，上下文约 8k）
""" % (h.DEFAULT_MAX, h.MAX_CHARS, h.SEG_CHARS, h.SEG_MIN)

verdict = """【评委意见（上一轮智谱给的，原文照抄）】
1. 哪份更忠实：B（智谱自己的摘要）。A 保留的时间线、比分几乎全丢。
2. A 的问题逐条：
- 事实错误（最严重）：「AlphaGo Zero 在 3 天内超越所有之前的版本」——原文是 3 天以 100:0 超越 AlphaGo Lee，40 天才超过所有之前的版本。时间与结论均走样。
- 张冠李戴：「效能大幅提升」原文指新版算法使耗能量下降 10000-40000 TDP，A 把它贴在 AlphaGo Zero 句上，归因错误。
- 关键事实缺失：2014 年由 Google DeepMind 开发、5:0 胜樊麾、4:1 胜李世石、3:0 胜柯洁、获授予职业九段、退役——全部未提。没有开发方和三大里程碑对战，属于严重漏项。
- 轻微走样：「60 连胜引发广泛讨论」——原文「广泛讨论」是对李世石之战的表述，Master 之战原文用「轰动围棋界」，措辞挪用。
- 缺口自相矛盾：缺口一栏说缺「初始开发时间」，但原文明确写了 2014 年，这是 A 漏抄而非原文缺失。
3. 打分：3/10。"""

questions = """【请你回答的问题（当教练，不是当评委）】
1. 这篇约 7300 字的文档，切段大小该定多少字一段最合适？为什么？（要照顾 3B 的 8k 上下文和它「一段看太多就只记得开头」的毛病）
2. 每段【结论】该给多少字？现在只给 80 字，是不是导致合并时丢事实的主因？给个具体数字。
3. 分段提示词该怎么写？（现在要求「结论不超过 80 字 + 最多 3 条原句」）合并提示词该怎么写？（现在要求「不要逐段罗列、最多两个关键细节、最多 6 条要点」）请直接给出可粘贴的中文提示词全文，分「分段用」「合并用」两段。
4. 3B 这种小模型的能力边界在哪？哪些要求写了它也做不到、反而挤占它的注意力，应该直接删掉？
5. 针对评委点出的四类错（数字合并错、归因错、关键事实漏、缺口自相矛盾），提示词层面各自怎么防？给出具体写法。

要求：别讲泛泛的道理，给能直接抄进代码的中文提示词；字数控制在你认为 3B 能稳定执行的范围。"""

parts = [
    "# 长文档摘要调教：教练材料\n",
    "## 一、固定测试原文（约 %d 字）\n\n%s\n" % (len(doc), doc),
    "## 二、3B 上一轮的输出（评委打 3/10）\n\n%s\n" % bad,
    "## 三、现在的实现参数\n\n%s\n" % params,
    "## 四、现在的提示词全文\n\n### 短文档（一次压完）system\n\n%s\n\n### 分段 system\n\n%s\n\n### 合并 system\n\n%s\n" % (short_sys, seg_sys, merge_sys),
    "## 五、评委意见\n\n%s\n" % verdict,
    "## 六、要你回答的问题\n\n%s\n" % questions,
]
open(OUT, "w", encoding="utf-8").write("\n".join(parts))
print("wrote", OUT, os.path.getsize(OUT))
