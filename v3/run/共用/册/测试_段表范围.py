# coding: utf-8
"""段表缩口：一个壳进不进表，看它是不是这一天的记忆线（2026-12-09 口径）。

钉四件：
  一、外审窗：日志有、记忆里 0 页 → 不进表；
  二、测试壳：页在、被 空壳册.blocked 命中 → 整壳不进表；
  三、子代理（origin=subagent）→ 不进表；
  四、别的工作区（首行 cwd 不是 路径.根()）→ 不进表。
另钉两条「不限壳」的口子：当天跟刀走不读页、还没有页的那些天保持原样。

夹具全在临时目录：临时会话根 + 临时页根 + 临时排除账，不碰真盘。
（往期限壳用 `段表._设页头限壳(True)` 显式打开：设根 之后默认不限，那是给假日志试切留的。）

跑法（工作区根下）：
  $env:PYTHONPATH="<工作区>\\.dsh-switchman\\v3\\run"
  $env:PYTHONUTF8="1"
  python .dsh-switchman\\v3\\run\\共用\\册\\测试_段表范围.py
"""
import datetime
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import zstandard as zstd

from 共用.册 import 段表, 空壳册, 路径  # noqa: E402

TZ = datetime.timezone(datetime.timedelta(hours=8))
纪元 = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
天 = "2026-11-12"          # 往期：有页
无页天 = "2026-11-10"      # 往期：任何一段都没盖住这天
天全挡 = "2026-11-14"      # 往期：页都在、但全被 blocked 剔掉

底们 = []
错 = []
过 = [0]


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 时刻(时, 分, 秒=0, 哪=天):
    年, 月, 日 = (int(x) for x in 哪.split("-"))
    刻 = datetime.datetime(年, 月, 日, 时, 分, 秒, tzinfo=TZ)
    return (刻 - 纪元) // datetime.timedelta(milliseconds=1)


def 造壳(根, 号, 行们, origin="main", cwd=None):
    """一个会话目录：第一行必须是 session 那行（带 origin／cwd，缩口就认这两格）。"""
    目录 = os.path.join(根, "session-" + 号)
    os.makedirs(目录, exist_ok=True)
    首 = {"type": "session", "id": 号, "origin": origin,
          "cwd": str(路径.根()) if cwd is None else cwd}
    原文 = ("\n".join(json.dumps(x, ensure_ascii=False) for x in [首] + 行们) + "\n").encode("utf-8")
    with open(os.path.join(目录, "session.v4.jsonl.zstd"), "wb") as f:
        f.write(zstd.ZstdCompressor().compress(原文))


def 木木(话, 时, 序):
    return {"type": "user/message", "time": 时, "seq": 序,
            "data": {"source": {"kind": "user"}, "content": [{"type": "text", "text": 话}]}}


def 刀(时, 序):
    return {"type": "compaction/start", "time": 时, "seq": 序, "data": {}}


def 造页(页根, 天字, 段名, 首行):
    目录 = os.path.join(页根, 天字, 段名)
    os.makedirs(目录, exist_ok=True)
    with open(os.path.join(目录, "%s-对话.md" % 段名), "w", encoding="utf-8", newline="\n") as f:
        f.write(首行 + "\n\n正文不管。\n")


def 一段日志(序起=1):
    return [
        木木("第一句", 时刻(10, 0), 序起),
        刀(时刻(10, 30), 序起 + 1),
        木木("刀后那句", 时刻(10, 40), 序起 + 2),
    ]


根 = tempfile.mkdtemp(prefix="段表范围-会话-")
页根 = tempfile.mkdtemp(prefix="段表范围-页-")
账根 = tempfile.mkdtemp(prefix="段表范围-账-")
底们 += [根, 页根, 账根]
账路 = os.path.join(账根, "空壳排除.json")

# 五个壳：一个有页、一个外审（无页）、一个测试壳（有页被 blocked）、一个子代理、一个别的工作区。
造壳(根, "aef2fa70", 一段日志())                       # 有页 → 该进
造壳(根, "b5371018", 一段日志())                       # 外审窗：日志有、页 0 → 该出
造壳(根, "cccccccc", 一段日志())                       # 测试壳：页被 blocked → 整壳该出
造壳(根, "dddddddd", 一段日志(), origin="subagent")     # 子代理 → 该出
造壳(根, "eeeeeeee", 一段日志(), cwd="D:\\别的工作区")  # 别的工作区 → 该出

造页(页根, 天, "09.00-09.30", "2026-11-12 A 09:00:00–09:30:00 · 会话 aef2fa70")
造页(页根, 天, "10.00-10.30", "2026-11-12 B 10:00:00–10:30:00 · 会话 cccccccc")

# 另一天：壳有日志、页也在，但那一页本身被 blocked —— 整天的壳集合应当被剔空。
造壳(根, "ffffffff", [
    木木("全挡那天的第一句", 时刻(10, 0, 哪=天全挡), 1),
    刀(时刻(10, 30, 哪=天全挡), 2),
])
造页(页根, 天全挡, "10.00-10.30", "2026-11-14 C 10:00:00–10:30:00 · 会话 ffffffff")

# 跨天页：一段从 D-1 跨到 D，页只落在 D-1 的目录里；算 D 那天时它照样盖住 D。
造壳(根, "aa11bb22", [
    木木("跨天那段的第二句", 时刻(1, 0, 哪="2026-11-13"), 1),
    刀(时刻(2, 0, 哪="2026-11-13"), 2),
    木木("跨天后那句", 时刻(2, 10, 哪="2026-11-13"), 3),
])
造页(页根, 天, "22.00-04.00", "2026-11-12 X 22:00:00–2026-11-13 04:00:00 · 会话 aa11bb22")

# 同一张跨天页被 blocked：它盖住的那几天，这个壳整壳沉下去。
造壳(根, "bb22cc33", [
    木木("被挡跨天段的第二句", 时刻(1, 0, 哪="2026-11-17"), 1),
    刀(时刻(2, 0, 哪="2026-11-17"), 2),
])
造页(页根, "2026-11-16", "22.00-04.00",
     "2026-11-16 Y 22:00:00–2026-11-17 04:00:00 · 会话 bb22cc33")

with open(账路, "w", encoding="utf-8") as f:
    json.dump({"schema": 2, "页": [
        {"日期": 天, "页名": "10.00-10.30", "起点": "10:00",
         "分类": "测试壳", "judge": "test_shell", "原因": "测试壳的页"},
        {"日期": 天全挡, "页名": "10.00-10.30", "起点": "10:00",
         "分类": "测试壳", "judge": "test_shell", "原因": "整天的页都是测试壳的"},
        {"日期": "2026-11-16", "页名": "22.00-04.00", "起点": "22:00",
         "分类": "测试壳", "judge": "test_shell", "原因": "跨天页是测试壳的"},
    ]}, f, ensure_ascii=False, indent=2)

# 段表 问 blocked 时走 路径.空壳排除()；这里临时指到夹具账上，收尾还原。
原_空壳排除 = 路径.空壳排除
路径.空壳排除 = lambda: Path(账路)
空壳册.clear_cache()

try:
    段表.设根(根)          # 假会话根（_不读轴 也一起置起来）
    段表.设页根(页根)
    段表.设轴根(None)      # 不读轴：这里只测「壳进不进表」
    段表._设页头限壳(True)  # 往期限壳显式打开（设根 之后默认不限）

    核("夹具-blocked 确实挡住那一页", 空壳册.blocked(天, "10.00-10.30") is not None, True)

    限定 = 段表.日志表(天=天)
    核("范围-那天只剩有页的壳", sorted({r["壳"] for r in 限定}), ["aef2fa70"])
    核("范围-有页的壳两段都在（不是被整个抹平）", len(限定), 2)
    核("范围-外审窗不在表里", "b5371018" in {r["壳"] for r in 限定}, False)
    核("范围-测试壳不在表里", "cccccccc" in {r["壳"] for r in 限定}, False)
    核("范围-号也没跑到外审窗头上", [r["号"] for r in 限定], ["A", "B"])

    # 整份日志（不给天＝不缩口）：证明那几条日志是真的读得到，是缩口把它们挡在外面。
    全 = {r["壳"] for r in 段表.日志表()}
    核("范围-整份里外审窗确实在（夹具不是死的）", "b5371018" in 全, True)
    核("范围-整份里测试壳确实在（是 blocked 挡的）", "cccccccc" in 全, True)
    核("范围-整份里子代理也没有", "dddddddd" in 全, False)
    核("范围-整份里别的工作区也没有", "eeeeeeee" in 全, False)

    # 两条「不限壳」的口子：当天不读页；没有页的那天保持原样。
    核("范围-没页的那天不限壳", 段表._页头壳们(无页天), None)
    今天 = datetime.datetime.now(TZ).strftime("%Y-%m-%d")
    核("范围-当天不读页、不限壳", 段表._页头壳们(今天), None)

    # 一天的页全被挡住：壳集合就是空的，表里一行都不留（不是退回整份日志）。
    核("范围-页全被挡的那天壳集合空", 段表._页头壳们(天全挡), set())
    核("范围-页全被挡的那天表里一行都没有", 段表.日志表(天=天全挡), [])

    # 跨天段：页挂在 11-12 目录下、盖到 11-13；算 11-13 时那个壳仍得在。
    跨 = 段表.日志表(天="2026-11-13")
    核("范围-跨天段在它跨到的第二天仍认那个壳", sorted({r["壳"] for r in 跨}), ["aa11bb22"])
    核("范围-跨天段在第二天两段都在（没被抹空）", len(跨), 2)

    # 同一张跨天页被 blocked：它盖住的 11-17 那边该壳整壳沉下去。
    挡跨 = 段表.日志表(天="2026-11-17")
    核("范围-跨天页被挡后第二天壳沉下去", "bb22cc33" in {r["壳"] for r in 挡跨}, False)
    核("范围-跨天页被挡后第二天壳集合是空的", 段表._页头壳们("2026-11-17"), set())
    核("范围-跨天页被挡后第二天表是空的", 挡跨, [])
finally:
    路径.空壳排除 = 原_空壳排除
    空壳册.clear_cache()
    段表._设页头限壳(None)
    段表.设根(None)
    段表.设页根(None)
    段表.设轴根(None)
    for 路 in 底们:
        shutil.rmtree(路, ignore_errors=True)

print("段表范围测试 共 %d 项：过 %d、不过 %d，退 %s"
      % (过[0] + len(错), 过[0], len(错), 0 if not 错 else 1))
for 一 in 错:
    print("红  " + 一)
sys.exit(0 if not 错 else 1)
