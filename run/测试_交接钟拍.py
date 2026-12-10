# coding: utf-8
"""交接-钟拍 的 _刀顶 自检：顶取会话日志最后一条 compaction/start（2026-12-09 改）。

跑法（工作区根下）：
  python .dsh-switchman\\run\\测试_交接钟拍.py

问的是：最后一条真刀要认得出；别的壳的刀不许算进来；比此刻晚的刀不认；
没有日志、没有刀就回 None；坏行跳过；刀账旧行不再当顶（这条也顺手钉住）。
"""
import json
import os
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import importlib.util  # noqa: E402

_路 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "交接-钟拍.py")
_spec = importlib.util.spec_from_file_location("交接钟拍", _路)
钟拍 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(钟拍)

try:
    import zstandard
except ImportError:
    print("缺 zstandard：_刀顶 读不了会话日志，这组自检跳过")
    sys.exit(0)

错 = []


def 要(名, 实, 期):
    if 实 != 期:
        错.append("%s：要 %r，得到 %r" % (名, 期, 实))
    print("%s %s" % ("✅" if 实 == 期 else "❌", 名))


class 假钟索引:
    """只回会话根：让 _刀顶 去临时盘找日志，不碰真 ~/.dsh。"""

    def __init__(self, 根):
        self.根 = 根

    def sessions_root(self, cwd):
        return self.根


def 造(事件, 坏行=""):
    根 = tempfile.mkdtemp(prefix="钟拍-测-")
    目 = os.path.join(根, "session-00000000-0000-4000-8000-000000000000")
    os.makedirs(目)
    行们 = [json.dumps({"type": "session"})]
    for t in 事件:
        行们.append(json.dumps({"type": "compaction/start", "time": t, "data": {}}))
    if 坏行:
        行们.append(坏行)
    raw = ("\n".join(行们) + "\n").encode("utf-8")
    with open(os.path.join(目, "session.v4.jsonl.zstd"), "wb") as f:
        f.write(zstandard.ZstdCompressor().compress(raw))
    return 根


此刻 = time.time()
早 = int((此刻 - 7200) * 1000)
晚 = int((此刻 - 3600) * 1000)
未来 = int((此刻 + 3600) * 1000)

根 = 造([早, 晚])
钟拍._try_module = lambda cwd: 假钟索引(根)
要("取最后一条 compaction/start", 钟拍._刀顶(根, "3954db17", 此刻), 晚 / 1000.0)

要("别的壳的刀不算进来", 钟拍._刀顶(根, "ffffffff", 此刻), None)

根 = 造([未来])
钟拍._try_module = lambda cwd: 假钟索引(根)
要("比此刻晚的刀不认", 钟拍._刀顶(根, "3954db17", 此刻), None)

根 = 造([早], 坏行="这条不是 JSON，但带着 compaction/start")
钟拍._try_module = lambda cwd: 假钟索引(根)
要("坏行跳过，前面的好刀照认", 钟拍._刀顶(根, "3954db17", 此刻), 早 / 1000.0)

空 = tempfile.mkdtemp(prefix="空-")
钟拍._try_module = lambda cwd: 假钟索引(空)
要("没有会话日志就回 None", 钟拍._刀顶(空, "3954db17", 此刻), None)

# 刀账旧行不再当顶：目录里只有刀账、没有会话日志 → None
刀根 = tempfile.mkdtemp(prefix="刀账-")
目 = os.path.join(刀根, ".dsh-switchman", "state", "clock")
os.makedirs(目)
with open(os.path.join(目, "刀账.txt"), "w", encoding="utf-8") as f:
    f.write("2026-11-29T23:44:44 session-00000000-0000-4000-8000-000000000000\n")
钟拍._try_module = lambda cwd: 假钟索引(刀根)
要("刀账旧行不再当顶", 钟拍._刀顶(刀根, "3954db17", 此刻), None)

print("-" * 40)
if 错:
    print("共 6 项：不过 %d" % len(错))
    for x in 错:
        print("  " + x)
    sys.exit(1)
print("共 6 项：过 6、不过 0")
sys.exit(0)
