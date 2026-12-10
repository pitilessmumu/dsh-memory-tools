# 2026-12-11 02:20 把 seq 100698 的摘要正文（content 块数组）拼成纯文本，写 摘要-100698.txt。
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
    with zstd.ZstdDecompressor().stream_reader(f) as r:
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
    raise SystemExit("没找到 seq 100698")

data = 命中["data"]


def 拼(块们):
    出 = []
    for 块 in 块们 or []:
        if isinstance(块, dict):
            if 块.get("type") == "text":
                出.append(str(块.get("text") or ""))
        elif isinstance(块, str):
            出.append(块)
    return "\n".join(出)


文 = 拼(data.get("summary"))
if not 文.strip():
    文 = 拼(data.get("rawOutput"))
print("compactionId =", data.get("compactionId"))
print("摘要字数 =", len(文))
出 = os.path.join(根, ".dsh-switchman", "work", "摘要-100698.txt")
io.open(出, "w", encoding="utf-8", newline="\n").write(文)
print("写到：", 出)
print("开头：", 文[:160].replace("\n", " "))
