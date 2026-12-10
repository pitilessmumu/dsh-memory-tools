# coding: utf-8
"""两库共用.py 玻璃判据回归：按真实落点 + 真读解析，不认源码里的字符串（2026-12-03 全审第 2 条）。

替身只换两个模块的 _玻璃路径()，玻璃内容全在 tempfile 里造；真玻璃/真轴一个字节不碰。
跑法（PYTHONPATH 三截由 壳.py 给）：
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\壳.py 测试_两库共用.py
退码：0 全过 / 1 有不过。
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile

import 共用  # noqa: E402
from 共用.册 import 弯 as 册弯  # noqa: E402
import 弯管  # noqa: E402

这里 = os.path.dirname(os.path.abspath(__file__))
脚本 = os.path.join(这里, "两库共用.py")

过 = 0
不过 = []


def 核(名, 条件, 因=""):
    global 过
    if 条件:
        过 += 1
    else:
        不过.append("%s%s" % (名, ("：" + 因) if 因 else ""))


def 跑一次(v3路, v2路):
    """把两库共用原样跑一遍，返回 (退码, 输出)。两个落点用替身给。"""
    原v3, 原v2 = 册弯._玻璃路径, 弯管._玻璃路径
    册弯._玻璃路径 = lambda: v3路
    弯管._玻璃路径 = lambda: v2路
    try:
        spec = importlib.util.spec_from_file_location("两库共用被测", 脚本)
        m = importlib.util.module_from_spec(spec)
        出 = io.StringIO()
        with contextlib.redirect_stdout(出):
            try:
                spec.loader.exec_module(m)
                码 = 0
            except SystemExit as e:
                码 = e.code if isinstance(e.code, int) else 1
        return 码, 出.getvalue()
    finally:
        册弯._玻璃路径, 弯管._玻璃路径 = 原v3, 原v2


def 造玻璃(目录, 名, 内容):
    路 = os.path.join(目录, 名)
    with io.open(路, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(内容)
    return 路


def 验同一份(目录):
    """两边给同一个文件、每行解得出：退 0。"""
    路 = 造玻璃(目录, "玻璃.jsonl",
                json.dumps({"天": "2026-12-03"}, ensure_ascii=False) + "\n")
    码, 出 = 跑一次(路, 路)
    核("同一份：退 0", 码 == 0, "码=%r 输出=%s" % (码, 出[-300:]))
    核("同一份：结论带「过」", "过" in 出, 出[-200:])


def 验两边不同(目录):
    """两个落点不是一处：源码里就算到处写着「玻璃.jsonl」也不许假过。"""
    甲 = 造玻璃(目录, "甲.jsonl", json.dumps({"天": "甲"}) + "\n")
    乙 = 造玻璃(目录, "乙.jsonl", json.dumps({"天": "乙"}) + "\n")
    码, 出 = 跑一次(甲, 乙)
    核("两边不同：退 1", 码 == 1, "码=%r" % (码,))
    核("两边不同：说「不是同一个文件」", "不是同一个文件" in 出, 出[-300:])
    核("两边不同：把乙的路点出来", os.path.normcase(乙) in 出, 出[-300:])


def 验读不动(目录):
    """落点对、文件在，但有一行解不动：退 1，说清哪份读不动。"""
    路 = 造玻璃(目录, "坏玻璃.jsonl",
                json.dumps({"天": "好"}) + "\n这一行不是 JSON\n")
    码, 出 = 跑一次(路, 路)
    核("读不动：退 1", 码 == 1, "码=%r" % (码,))
    核("读不动：说「玻璃文件读不动」", "玻璃文件读不动" in 出, 出[-300:])


def 验不在盘上(目录):
    """落点对，但文件不存在：退 1，说清不在。"""
    路 = os.path.join(目录, "没有这份.jsonl")
    码, 出 = 跑一次(路, 路)
    核("不在盘上：退 1", 码 == 1, "码=%r" % (码,))
    核("不在盘上：说「玻璃文件不在」", "玻璃文件不在" in 出, 出[-300:])


with tempfile.TemporaryDirectory(prefix="两库共用-玻璃-") as 目录:
    验同一份(目录)
    验两边不同(目录)
    验读不动(目录)
    验不在盘上(目录)

print("两库共用测试 共 %d 项：过 %d、不过 %d" % (过 + len(不过), 过, len(不过)))
for 因 in 不过:
    print("  不过：%s" % 因)
sys.exit(0 if not 不过 else 1)
