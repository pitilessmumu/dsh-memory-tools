# 2026-12-11 02:18 从会话日志里把这一刀的压缩摘要原文捞出来（seq 100698 / compactionId 8cb8e295）。
# 只读日志，写一个临时摘要文件给门二用；不改会话、不改账。
import io
import json
import os
import sys

import zstandard as zstd

根 = r"C:\1user\Documents\deepseek-harness\default-workspace"
日志 = r"C:\1user\.dsh\sessions\--C-Users-19229-Documents-deepseek-harness-default-workspace--\session-00000000-0000-4000-8000-000000000000\session.v4.jsonl.zstd"
出 = os.path.join(根, ".dsh-switchman", "work", "摘要-100698.txt")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

目标seq = 100698
命中 = None
n = 0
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
                n += 1
                if 目标seq is None:
                    continue
                if b"100698" not in b and b"8cb8e295" not in b:
                    continue
                try:
                    rec = json.loads(b.decode("utf-8"))
                except Exception:
                    continue
                if rec.get("seq") == 目标seq or "8cb8e295" in json.dumps(rec, ensure_ascii=False)[:400]:
                    命中 = rec
                    break
            if 命中 is not None:
                break

print("扫过行数：", n)
if 命中 is None:
    raise SystemExit("没找到 seq 100698 那条")
print("键：", list(命中.keys()))
文 = 命中.get("text") or 命中.get("summary") or 命中.get("content") or ""
if isinstance(文, list):
    文 = "\n".join(str(x) for x in 文)
文 = str(文)
print("摘要字数：", len(文))
print("开头：", 文[:200].replace("\n", " "))
io.open(出, "w", encoding="utf-8", newline="\n").write(文)
print("写到：", 出)
