# coding: utf-8
"""看写轴那五个老动作（刷=清理 / 查 / 落 / 欠 / 标缺）还有没有活人点。

判死因要分清两件事：换代（有接班的、有心关掉的）还是静默（没人接、没人知道）。
这个脚本只回答「还有谁在点」：不点它 ＝ 从调用链上掉下来了。
"""
import io
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.join(".dsh-switchman", "v3")
P = [
    ("刷/sanitize", re.compile(r"写轴[\"']\s*\)?\.刷\(")),
    ("落/land", re.compile(r"写轴[\"']\s*\)?\.落\(")),
    ("查/check", re.compile(r"写轴[\"']\s*\)?\.查\(")),
    ("欠/debt", re.compile(r"写轴[\"']\s*\)?\.欠\(")),
    ("标缺", re.compile(r"写轴[\"']\s*\)?\.标缺\(")),
    ("跑/五动作", re.compile(r"写轴[\"']\s*\)?\.跑\(")),
]
计 = {名: [] for 名, _ in P}

for 处, _, 名们 in os.walk(根):
    for f in 名们:
        if not f.endswith(".py"):
            continue
        路 = os.path.join(处, f)
        p = 路.replace("/", os.sep)
        if (os.sep + "旧" + os.sep) in p:
            continue
        行们 = io.open(路, encoding="utf-8", errors="replace").read().splitlines()
        for i, t in enumerate(行们, 1):
            for 名, rg in P:
                if rg.search(t):
                    计[名].append("%s:%d（%s）" % (路.replace(os.sep, "/"), i,
                                                "测试" if p.endswith("测试.py") else "活"))
for 名, _ in P:
    print("%-12s %d 处" % (名, len(计[名])))
    for x in 计[名][:6]:
        print("    " + x)
