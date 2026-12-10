# -*- coding: utf-8 -*-
"""找一个 node.exe 并用它 --check 宿主插件；顺带报一行结论。"""
import os
import subprocess
import sys

候 = []
for 根 in [r"D:\1app", os.environ.get("LOCALAPPDATA", ""), r"C:\Program Files\nodejs"]:
    if not 根 or not os.path.isdir(根):
        continue
    for dirpath, dirnames, filenames in os.walk(根):
        if dirpath.count(os.sep) - 根.count(os.sep) > 6:
            dirnames[:] = []
            continue
        if "node.exe" in filenames:
            候.append(os.path.join(dirpath, "node.exe"))
            break
    if 候:
        break

if not 候:
    print("NO NODE")
    sys.exit(9)

node = 候[0]
js = os.path.expanduser(r"~\.dsh\profiles\desktop\node_modules\dsh-switchman\host\context-watch.js")
r = subprocess.run([node, "--check", js], capture_output=True, text=True, encoding="utf-8", errors="replace")
print("node=", node)
print("check exit=", r.returncode, (r.stderr or "")[:300])
