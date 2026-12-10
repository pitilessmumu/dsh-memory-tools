# -*- coding: utf-8 -*-
"""用固定原文 doc.txt 打一次摘要服务，结果写成 out-vN.md。"""
import json
import os
import sys
import time
import urllib.request

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
DOC = os.path.join(WS, ".dsh-switchman", "eval", "doc.txt")
URL = "http://127.0.0.1:8766/digest"

out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(WS, ".dsh-switchman", "eval", "out-v1.md")
text = open(DOC, "r", encoding="utf-8").read()
payload = json.dumps({"text": text, "focus": "", "max": 600}, ensure_ascii=False).encode("utf-8")
req = urllib.request.Request(URL, data=payload, headers={"Content-Type": "application/json"}, method="POST")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
t0 = time.time()
with opener.open(req, timeout=1800) as resp:
    data = json.loads(resp.read().decode("utf-8", "replace"))
dt = round(time.time() - t0, 1)
if not data.get("summary"):
    print(json.dumps(data, ensure_ascii=False)[:800])
    sys.exit(1)

head = "<!-- 生成时间 %s，chars_in=%s，segments=%s，elapsed=%s，墙钟=%.1fs -->\n\n" % (
    time.strftime("%Y-%m-%d %H:%M:%S"), data.get("chars_in"), data.get("segments"),
    data.get("elapsed"), dt)
body = "【结论】\n" + data["summary"] + "\n\n"
body += "【要点】\n" + "\n".join("- " + h for h in data.get("hits", [])) + "\n\n"
body += "【缺口】\n" + data.get("missed", "") + "\n"
open(out, "w", encoding="utf-8").write(head + body)
print("chars_in=%s segments=%s chars_out=%s elapsed=%s wall=%.1fs" % (
    data.get("chars_in"), data.get("segments"), data.get("chars_out"), data.get("elapsed"), dt))
print("out:", out)
