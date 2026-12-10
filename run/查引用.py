# coding: utf-8
"""拿一批名字去全库（含 旧\\、测试、宿主 js）里找引用：判「真没人提」还是「动态点名了」。

静态调用图看不见 getattr／按字符串派发，所以删之前拿这一把再核一遍。
"""
import io
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

名们 = [x.strip() for x in sys.argv[1:] if x.strip()]
if not 名们:
    print("用法：python 查引用.py 名字1 名字2 …")
    raise SystemExit(2)

根们 = [".", os.path.expanduser("~/.dsh/profiles/desktop/node_modules/dsh-switchman")]
跳 = (os.sep + ".git" + os.sep, os.sep + "__pycache__" + os.sep, os.sep + "backups" + os.sep)

计 = {n: [] for n in 名们}
for 根 in 根们:
    for 处, 目们, 名表 in os.walk(根):
        if any(k in 处 for k in 跳):
            continue
        目们[:] = [d for d in 目们 if d not in (".git", "__pycache__", "node_modules", "backups")]
        for f in 名表:
            if not f.endswith((".py", ".js", ".mjs", ".cjs", ".json", ".md")):
                continue
            路 = os.path.join(处, f)
            try:
                行们 = io.open(路, encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                continue
            for i, t in enumerate(行们, 1):
                for n in 名们:
                    if n in t:
                        计[n].append("%s:%d" % (路.replace(os.sep, "/"), i))

for n in 名们:
    处们 = 计[n]
    print("\n%s：%d 处" % (n, len(处们)))
    for x in 处们[:8]:
        print("    " + x)
