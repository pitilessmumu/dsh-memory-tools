"""重建归档 manifest（2026-11-30 18:54）：原来的脚本每次用 "w" 写，第二次跑把第一批
269 行盖掉了。这里按归档目录现成的文件重写一份全的：原路 = run\\<名>，新路 = 归档\\<名>。
顺带把 归档散件-20261130.py 改成追加，别再盖。
"""
import io
import os

家 = os.getcwd()
_SW = os.path.join(家, ".dsh-switchman")
归档 = os.path.join(_SW, "run", "归档-20261130")
记 = os.path.join(_SW, "work", "散件归档-20261130.manifest.tsv")

名们 = sorted(n for n in os.listdir(归档) if os.path.isfile(os.path.join(归档, n)))
with io.open(记, "w", encoding="utf-8", newline="\n") as f:
    f.write("原路\t新路\n")
    for n in 名们:
        f.write("%s\t%s\n" % (os.path.join(_SW, "run", n), os.path.join(归档, n)))
print("manifest 重建：%d 条" % len(名们))

# 脚本改成追加
p = os.path.join(_SW, "run", "归档散件-20261130.py")
s = io.open(p, encoding="utf-8").read()
if 'mf.write("原路\\t新路\\n")' in s:
    s = s.replace('with io.open(记, "w", encoding="utf-8", newline="\\n") as mf:\n    mf.write("原路\\t新路\\n")',
                  '新单 = not os.path.isfile(记)\n'
                  'with io.open(记, "a", encoding="utf-8", newline="\\n") as mf:\n'
                  '    if 新单:\n'
                  '        mf.write("原路\\t新路\\n")')
    io.open(p, "w", encoding="utf-8", newline="\n").write(s)
    print("归档脚本改成追加")
else:
    print("归档脚本没改（锚点没找到，手工看）")
