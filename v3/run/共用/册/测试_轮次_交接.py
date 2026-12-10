# coding: utf-8
"""轮次册的交接回归：UTC 交接跨午夜要先换时区、再筛日期（2026-12-03 全审第 3 条）。

`handed over at: 2026-12-01T16:15Z` 是北京 12-02 00:15，算 12-02 这一段里的交接；
原来拿年月日先跟 天 比，换算前就被筛掉，这一段少一轮。

只造 tempfile 里的 接力.md 和 handover 目录，路径.记忆/路径.接力 全打桩，
不读生产记忆、不碰任何 state。
跑法（工作区根下）：
  $env:PYTHONPATH="<工作区>\\.dsh-switchman\\v3\\run;.dsh-switchman\\v3"
  $env:PYTHONIOENCODING="utf-8"
  python .dsh-switchman\\v3\\run\\共用\\册\\测试_轮次_交接.py
"""
import os
import shutil
import sys
import tempfile

from 共用.册 import 路径, 轮次

错 = []
过 = [0]
根 = tempfile.mkdtemp(prefix="轮次交接-全审60-")
记忆 = os.path.join(根, "记忆")
接力 = os.path.join(根, "handover")
os.makedirs(记忆)
os.makedirs(接力)


def 核(名, 得, 该):
    if 得 == 该:
        过[0] += 1
    else:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))


# 本机钟的接力.md（不带时区）
with open(os.path.join(记忆, "接力.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("# 接力\n\n## 压缩交接 — 2026-12-02 08:30\n\n本机钟的交接。\n")

# 带 UTC 的交接文档：16:15Z = 北京次日 00:15；15:30Z = 北京当日 23:30
with open(os.path.join(接力, "交接-1.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("handed over at: 2026-12-01T16:15:00Z\n\n（UTC 跨午夜那条）\n")
with open(os.path.join(接力, "交接-2.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("handed over at: 2026-12-01T15:30:00Z\n\n（UTC 未跨午夜那条）\n")

原记忆, 原接力 = 路径.记忆, 路径.接力
try:
    路径.记忆 = lambda: 记忆
    路径.接力 = lambda: 接力

    核("UTC 16:15Z 算进北京 12-02 凌晨段",
       "00:15" in 轮次._段内交接("2026-12-02", (0, 0, 0), (1, 0, 0), 跨零点=True), True)
    核("UTC 16:15Z 不算进 12-01（换算后已到次日）",
       "00:15" in 轮次._段内交接("2026-12-01", (22, 0, 0), (23, 59, 0), 跨零点=True), False)
    核("UTC 15:30Z 算进 12-01 晚上段",
       "23:30" in 轮次._段内交接("2026-12-01", (23, 0, 0), (23, 59, 0), 跨零点=True), True)
    核("UTC 15:30Z 不算进 12-02",
       "23:30" in 轮次._段内交接("2026-12-02", (0, 0, 0), (1, 0, 0), 跨零点=True), False)
    核("本机钟 08:30 照旧算进 12-02",
       "08:30" in 轮次._段内交接("2026-12-02", (8, 0, 0), (9, 0, 0)), True)
finally:
    路径.记忆, 路径.接力 = 原记忆, 原接力
    shutil.rmtree(根, ignore_errors=True)

总 = 过[0] + len(错)
print("轮次交接测试 共 %d 项：过 %d、不过 %d，退 %d" % (总, 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
print("合计：过 %d 败 %d" % (过[0], len(错)))
sys.exit(1 if 错 else 0)
