"""把 tools 那批判成「归」的散件搬进 run\\归档-20261130（只挪不删，manifest 追加）。

来源：work\\散件分档-tools-20261130.tsv 里 决=归 的行；另加两件「问」里我看过、确实一次性的
（建册-弯.py 抽源码的、归档-pages.py 挪文件的）。留：make_done_wav.py、咀嚼-自检.py、
watchdog\\orb_watchdog.py（看门狗是活件，不是散件）。
"""
import io
import os
import shutil

家 = os.getcwd()
_SW = os.path.join(家, ".dsh-switchman")
tools = os.path.join(_SW, "tools")
归档 = os.path.join(_SW, "run", "归档-20261130")
表 = os.path.join(_SW, "work", "散件分档-tools-20261130.tsv")
记 = os.path.join(_SW, "work", "散件归档-tools-20261130.manifest.tsv")

名们 = []
with io.open(表, encoding="utf-8") as f:
    f.readline()
    for 行 in f:
        片 = 行.rstrip("\n").split("\t")
        if len(片) >= 2 and 片[1] == "归":
            名们.append(片[0])
for 加 in ("建册-弯.py", "归档-pages.py"):
    if 加 not in 名们:
        名们.append(加)

os.makedirs(归档, exist_ok=True)
搬 = 0
缺 = []
with io.open(记, "w", encoding="utf-8", newline="\n") as m:
    m.write("原路\t新路\n")
    for 名 in 名们:
        旧 = os.path.join(tools, 名)
        新 = os.path.join(归档, 名)
        if not os.path.isfile(旧):
            缺.append(名)
            continue
        if os.path.exists(新):
            新 = os.path.join(归档, "tools-" + 名)
        shutil.move(旧, 新)
        m.write("%s\t%s\n" % (旧, 新))
        搬 += 1
print("要挪 %d，挪走 %d；盘上没有 %d 件%s" % (
    len(名们), 搬, len(缺), ("（" + "、".join(缺[:5]) + "）") if 缺 else ""))
