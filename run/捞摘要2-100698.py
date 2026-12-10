# 2026-12-11 02:19 看 seq 100698 那条的 data 结构，把摘要正文挖出来。
import io
import json
import os
import sys

import zstandard as zstd

根 = r"C:\1user\Documents\deepseek-harness\default-workspace"
日志 = r"C:\1user\.dsh\sessions\--C-Users-19229-Documents-deepseek-harness-default-workspace--\session-00000000-0000-4000-8000-000000000000\session.v4.jsonl.zstd"
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

命中 = None
with open(日志, "rb") as f:
    d = zstd.ZstdDecompressor()
    with d.stream_reader(f) as r:
        缓冲 = b""
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            缓冲 += chunk
            行们 = 缓冲.split(b"\n")
            缓冲 = 行们.pop()
            for b in 行们:
                if b'"seq":100698' not in b and b'"seq": 100698' not in b:
                    continue
                try:
                    命中 = json.loads(b.decode("utf-8"))
                except Exception:
                    continue
                break
            if 命中:
                break

if not 命中:
    raise SystemExit("没找到")

data = 命中.get("data")
print("type =", 命中.get("type"))
print("data 类型 =", type(data).__name__)
if isinstance(data, dict):
    print("data 键 =", list(data.keys()))
    for k, v in data.items():
        s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        print("  %-14s %s 字：%s" % (k, len(s), s[:120].replace("\n", " ")))
else:
    s = str(data)
    print(s[:400])

# 取最长的那个字符串当摘要正文
最好 = None
if isinstance(data, dict):
    for k, v in data.items():
        if isinstance(v, str) and (最好 is None or len(v) > len(最好[1])):
            最好 = (k, v)
if 最好:
    出 = os.path.join(根, ".dsh-switchman", "work", "摘要-100698.txt")
    io.open(出, "w", encoding="utf-8", newline="\n").write(最好[1])
    print("取 %s（%d 字）写到 %s" % (最好[0], len(最好[1]), 出))
