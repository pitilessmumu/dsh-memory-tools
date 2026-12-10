"""散件第一批辨认（只看，不动）：把「待看·零引用」前 N 件的事实摆出来。

每件给：行数、有没有 argparse/__main__、有没有可复用的 def、开头四行非空正文。
"""
import io
import os
import re
import sys

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
起 = int(sys.argv[2]) if len(sys.argv) > 2 else 0

家 = os.getcwd()
表 = os.path.join(家, ".dsh-switchman", "work", "散件清点-20261130.tsv")
待看 = []
with io.open(表, encoding="utf-8") as f:
    f.readline()
    for 行 in f:
        片 = 行.rstrip("\n").split("\t")
        if len(片) >= 3 and 片[2] == "待看·零引用":
            待看.append(片[1])

块 = 待看[起:起 + N]
print("待看共 %d 件，这次看第 %d–%d 件：\n" % (len(待看), 起 + 1, 起 + len(块)))
for 名 in 块:
    路 = os.path.join(家, ".dsh-switchman", "run", 名)
    try:
        文 = io.open(路, encoding="utf-8", errors="replace").read()
    except OSError:
        print("·", 名, "（读不动）")
        continue
    行们 = 文.splitlines()
    有arg = "argparse" in 文 or "sys.argv" in 文
    有def = len(re.findall(r"^def ", 文, re.M))
    有main = "__main__" in 文
    正文 = [l.strip() for l in 行们 if l.strip() and not l.strip().startswith("#")]
    头 = " / ".join(正文[:4])[:120]
    print("· %-30s %3d行 def%d %s%s%s" % (
        名, len(行们), 有def,
        "arg" if 有arg else "   ", "main" if 有main else "    ",
        ("｜" + 头) if 头 else ""))
