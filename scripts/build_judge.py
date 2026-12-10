# -*- coding: utf-8 -*-
"""拼裁判材料：原文 + 本轮摘要 + 上一轮评分口径，让智谱按同一口径打 1-10 分。"""
import os
import sys

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
EVAL = os.path.join(WS, ".dsh-switchman", "eval")

out_file = sys.argv[1]
tag = sys.argv[2]
doc = open(os.path.join(EVAL, "doc.txt"), "r", encoding="utf-8").read()
new = open(os.path.join(EVAL, out_file), "r", encoding="utf-8").read()

prev = """上一轮（3B 旧版参数）评委给的是 3/10，口径如下，这一轮请用同一口径：
- 事实错误（数字、时间、归因错了）扣得最狠；
- 关键事实缺失（开发方与年份、三场里程碑对局、授予称号、退役、Zero 的 3天/21天/40天/100:0）算严重漏项；
- 轻微走样（措辞挪用）小扣；
- 缺口一栏自相矛盾（把原文写了的东西说成没写）单列一条。
"""

ask = """请当严格评委，只回答下面四件事，不要客套、不要复述原文：
1. 这份摘要有没有事实错误？逐条列出，指出原文原话是什么、摘要写成了什么。
2. 有没有漏掉关键事实？逐条列出漏了什么。只算「原文里有、摘要没提」的，不要拿原文没有的要求它。
3. 缺口一栏有没有自相矛盾？原文写过的东西被说成没写，就算一条。
4. 按上一轮同一口径，给 1-10 分（整数），并用一句话说最该改的一处。
"""

body = [
    "# 裁判材料（%s）\n" % tag,
    "## 一、原文（约 %d 字）\n\n%s\n" % (len(doc), doc),
    "## 二、被评的摘要（3B 新版）\n\n%s\n" % new,
    "## 三、评分口径\n\n%s\n" % prev,
    "## 四、要你回答的\n\n%s\n" % ask,
]
path = os.path.join(EVAL, "judge-in-%s.txt" % tag)
open(path, "w", encoding="utf-8").write("\n".join(body))
print("wrote", path, os.path.getsize(path))
