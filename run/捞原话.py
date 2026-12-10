# -*- coding: utf-8 -*-
"""按时间窗捞「小黑屋／照放」相关对话（木夏两侧），每条截 200 字。只读。"""
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import zstandard as zstd

家 = os.path.expanduser("~")
日志 = os.path.join(
    家, ".dsh", "sessions",
    "--C-Users-19229-Documents-deepseek-harness-default-workspace--",
    "session-00000000-0000-4000-8000-000000000000", "session.v4.jsonl.zstd")
键 = [k for k in (sys.argv[1].split(",") if len(sys.argv) > 1 else ["小黑屋", "照放"]) if k]
截 = int(sys.argv[2]) if len(sys.argv) > 2 else 200
东八 = timezone(timedelta(hours=8))
起 = datetime(2026, 12, 4, 2, 20, tzinfo=东八)
止 = datetime(2026, 12, 4, 5, 10, tzinfo=东八)
坏 = ("[程序]", "compacted-summary", "system-reminder", "Instructions from")
减 = zstd.ZstdDecompressor()
条 = []
with open(日志, "rb") as f:
    文 = io.TextIOWrapper(减.stream_reader(f), encoding="utf-8", errors="replace")
    for 行 in 文:
        if not any(k in 行 for k in 键):
            continue
        try:
            o = json.loads(行)
        except Exception:
            continue
        类 = o.get("type") or ""
        if 类 not in ("user/message", "assistant/message"):
            continue
        时 = o.get("time")
        if not isinstance(时, (int, float)):
            continue
        刻 = datetime.fromtimestamp(时 / 1000, tz=东八)
        if not (起 <= 刻 <= 止):
            continue
        d = o.get("data") or {}
        c = d.get("content") if 类 == "user/message" else (d.get("message") or {}).get("content")
        正文 = c if isinstance(c, str) else "".join(
            x.get("text", "") for x in (c or []) if isinstance(x, dict))
        if not 正文.strip() or any(b in 正文 for b in 坏):
            continue
        谁 = "木" if 类 == "user/message" else "夏"
        条.append((刻, 谁, 正文))
for 刻, 谁, 正文 in 条:
    位置 = [i for i, k in enumerate(键) if k in 正文]
    标 = 键[位置[0]] if 位置 else ""
    print("%s %s[%s] %s" % (刻.strftime("%H:%M:%S"), 谁, 标, 正文[:截].replace("\n", " ")))
print("共", len(条), "条")
