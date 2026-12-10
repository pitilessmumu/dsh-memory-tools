"""按名单把 run 顶层的散件挪进 归档-20261130（只挪不删，manifest 追加）。

用法：python .dsh-switchman\\run\\_挪这一批.py 文件名1 文件名2 …
"""
import io
import os
import shutil
import sys

家 = os.getcwd()
run = os.path.join(家, ".dsh-switchman", "run")
归档 = os.path.join(run, "归档-20261130")
记 = os.path.join(家, ".dsh-switchman", "work", "散件归档-20261130.manifest.tsv")
名们 = [x for x in sys.argv[1:] if x.strip()]
if not 名们:
    print("没给名字")
    raise SystemExit(2)
os.makedirs(归档, exist_ok=True)
新单 = not os.path.isfile(记)
搬 = 0
with io.open(记, "a", encoding="utf-8", newline="\n") as f:
    if 新单:
        f.write("原路\t新路\n")
    for 名 in 名们:
        旧 = os.path.join(run, 名)
        新 = os.path.join(归档, 名)
        if not os.path.isfile(旧):
            print("没有：", 名)
            continue
        if os.path.exists(新):
            print("已在归档里，跳过：", 名)
            continue
        shutil.move(旧, 新)
        f.write("%s\t%s\n" % (旧, 新))
        搬 += 1
print("挪走 %d 件" % 搬)
