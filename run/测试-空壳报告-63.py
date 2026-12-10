# -*- coding: utf-8 -*-
"""空壳报告（全审第 63 条第 7 条）：日期不合法直接拒，不许静默写出一份空报告。

不碰真空壳排除账：账和落点都指到临时目录。
跑法（工作区根下）：
  python .dsh-switchman\\run\\测试-空壳报告-63.py
退 0 = 全过，退 1 = 有不过。
"""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "空壳报告.py")
spec = importlib.util.spec_from_file_location("空壳报告63", 脚本)
空 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(空)

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


def 抛(名, 函):
    try:
        函()
    except ValueError:
        过[0] += 1
    except Exception as e:  # noqa: BLE001
        错.append("%s：抛的是 %s: %s，应为 ValueError" % (名, type(e).__name__, e))
    else:
        错.append("%s：没抛，错日期被放过了" % 名)


夹 = tempfile.mkdtemp(prefix="空壳报告-63-")
账 = os.path.join(夹, "空壳排除.json")
with open(账, "w", encoding="utf-8") as f:
    json.dump({"页": [{"日期": "2026-11-01", "页名": "08.00-08.30", "分类": "真空壳",
                       "judge": "vacuous", "原因": "没长成"}]}, f, ensure_ascii=False)
出目录 = os.path.join(夹, "出")
try:
    for 坏日子 in ("2026-11-1", "20261101", "2026-13-01", "2026-02-30", "abc", "2026/11/01"):
        抛("落点拒 %r" % 坏日子, lambda d=坏日子: 空.落点(d, 出目录=出目录))
        抛("出() 拒 %r（还没碰账）" % 坏日子,
           lambda d=坏日子: 空.出(d, 账路=os.path.join(夹, "根本没有.json"), 出目录=出目录))
    核("坏日期一个文件都没落",
       os.listdir(出目录) if os.path.isdir(出目录) else [], [])

    缓 = io.StringIO()
    with contextlib.redirect_stdout(缓):
        码 = 空.main(["2026-13-01"])
    核("main 坏日期退 1", 码, 1)
    含("main 坏日期说清没出成", 缓.getvalue(), "空壳报告没出成")

    # 合法日期：照常出，且认得这一天的那一页
    路, 行数 = 空.出("2026-11-01", 账路=账, 出目录=出目录)
    核("合法日期落的文件名", os.path.basename(str(路)), "空壳报告-2026-11-01.md")
    文 = io.open(str(路), encoding="utf-8").read()
    含("报告里有这一页", 文, "08.00-08.30")
    核("行数 > 0", 行数 > 0, True)

    # 全账（空日期）不拦
    核("空日期按今天落", os.path.basename(str(空.落点("", 出目录=出目录))),
       "空壳报告-%s.md" % datetime.date.today().isoformat())
finally:
    shutil.rmtree(夹, ignore_errors=True)

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
