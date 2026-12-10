# -*- coding: utf-8 -*-
"""轮次表（全审第 63 条第 8 条）：回执按真实来源报「页里／轴上」，有段没数出来就退非零。

不读真页、不写表：数一天／落表都换成替身，只看回执和退码。
跑法（工作区根下，PYTHONPATH 指到 v3\\run）：
  python .dsh-switchman\\run\\测试-轮次表-63.py
退 0 = 全过，退 1 = 有不过。
"""
import contextlib
import importlib.util
import io
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "轮次表.py")
spec = importlib.util.spec_from_file_location("轮次表63", 脚本)
轮 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(轮)

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


def 跑(函, 参数=None):
    缓 = io.StringIO()
    with contextlib.redirect_stdout(缓):
        try:
            码 = 函(参数) if 参数 is not None else 函()
        except SystemExit as e:
            码 = e.code
    return 码, 缓.getvalue()


def 一段(名="08:00-08:30"):
    return {"段": 名, "轮数": 0, "可当锚": True, "说明": "", "轮们": []}


# ── 一、来源按真实来：页优先时说「页里」，退轴才说「轴上」 ──────────────
果 = {"成": True, "错": "", "天": "2026-11-01", "段们": [一段()], "问题": [],
      "退轴": False, "退轴说": ""}
码, 文 = 跑(lambda: 轮._印一天(果, 60))
核("页里：退 0", 码, 0)
含("页里：回执说页里", 文, "页里 1 段")
核("页里：不许说轴上", "轴上" in 文, False)

果退 = dict(果, 退轴=True, 退轴说="页还没切")
码, 文 = 跑(lambda: 轮._印一天(果退, 60))
核("退轴：退 0", 码, 0)
含("退轴：回执说轴上", 文, "轴上 1 段")

# ── 二、有段没数出来：列出来并退非零 ───────────────────────────────
果坏 = dict(果, 问题=["2026-11-01 09:00-09:30：页不在"], 段们=[一段(), 一段("09:00-09:30")])
码, 文 = 跑(lambda: 轮._印一天(果坏, 60))
核("有段失败：退 1", 码, 1)
含("有段失败：列出失败段", 文, "数不出来的段")
含("有段失败：写出是哪一段", 文, "09:00-09:30")

真数, 真落 = 轮.件.数一天, 轮.件.落表
try:
    轮.件.数一天 = lambda 天: 果坏
    码, 文 = 跑(轮.主, ["2026-11-01"])
    核("主：全天有一条失败退 1", 码, 1)
    含("主：照样把失败段列出来", 文, "09:00-09:30")

    轮.件.数一天 = lambda 天: 果
    码, _ = 跑(轮.主, ["2026-11-01"])
    核("主：全数出来退 0", 码, 0)

    轮.件.落表 = lambda 天: {"成": True, "错": "", "路径": "假表.md", "天": 天,
                             "轮数": 0, "段们": [], "问题": ["2026-11-01 10:00-10:30：页不在"]}
    码, 文 = 跑(轮.主, ["2026-11-01", "--落"])
    核("主：落表有失败段退 1", 码, 1)
    含("主：落表也列出失败段", 文, "10:00-10:30")

    轮.件.落表 = lambda 天: {"成": True, "错": "", "路径": "假表.md", "天": 天,
                             "轮数": 0, "段们": [], "问题": []}
    码, _ = 跑(轮.主, ["2026-11-01", "--落"])
    核("主：落表没失败退 0", 码, 0)
finally:
    轮.件.数一天, 轮.件.落表 = 真数, 真落

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
