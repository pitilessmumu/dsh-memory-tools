# coding: utf-8
"""壳.py 自检回归：库找不到必须非零退出并明说缺什么（2026-12-03 全审第 4 条）。

替身只换 壳.subprocess.run（那个去问库路径的子进程），不真开真库；够不着 tempfile 以外。
跑法（PYTHONPATH 三截由 壳.py 给）：
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\壳.py 测试_壳.py
退码：0 全过 / 1 有不过。
"""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import types

import 壳  # noqa: E402

过 = 0
不过 = []


def 核(名, 条件, 因=""):
    global 过
    if 条件:
        过 += 1
    else:
        不过.append("%s%s" % (名, ("：" + 因) if 因 else ""))


def 假子进程(库路):
    def 假跑(命, **kw):
        return types.SimpleNamespace(returncode=0,
                                     stdout=(库路 + "\n") if 库路 else "",
                                     stderr="")
    return 假跑


def 跑自检(库路):
    原 = 壳.subprocess.run
    壳.subprocess.run = 假子进程(库路)
    出 = io.StringIO()
    try:
        with contextlib.redirect_stdout(出):
            码 = 壳.自检()
    finally:
        壳.subprocess.run = 原
    return 码, 出.getvalue()


def 验缺库():
    """三截都在、子进程也 import 得到，只是库文件不在：必须退 1 并点名缺哪份库。"""
    库路 = os.path.join(tempfile.gettempdir(), "壳自检-绝对没有这份库.db")
    if os.path.isfile(库路):
        os.remove(库路)
    码, 出 = 跑自检(库路)
    核("缺库：退 1（不是 0）", 码 == 1, "码=%r 输出=%s" % (码, 出[-300:]))
    核("缺库：明说「缺库」", "缺库" in 出, 出[-300:])
    核("缺库：把缺的那份库路点出来", 库路 in 出, 出[-300:])
    核("缺库：不再用 ⚠️ 糊成通过", "❌ 库口" in 出, 出[-300:])


def 验库在():
    """库在盘上、只读开得成：自检照旧退 0，不许因为上一条修过头。"""
    with tempfile.TemporaryDirectory(prefix="壳自检-库-") as 目录:
        库路 = os.path.join(目录, "试.db")
        连 = sqlite3.connect(库路)
        try:
            连.execute("create table 有东西(x)")
            连.commit()
        finally:
            连.close()
        码, 出 = 跑自检(库路)
        核("库在：退 0", 码 == 0, "码=%r 输出=%s" % (码, 出[-300:]))
        核("库在：只读口验过", "写被拒" in 出, 出[-300:])


def 验命令口():
    """`壳.py --自检` 走的是同一个门：缺库也得非零退。"""
    库路 = os.path.join(tempfile.gettempdir(), "壳自检-命令口-没有.db")
    if os.path.isfile(库路):
        os.remove(库路)
    原 = 壳.subprocess.run
    壳.subprocess.run = 假子进程(库路)
    出 = io.StringIO()
    try:
        with contextlib.redirect_stdout(出):
            码 = 壳.主(["--自检"])
    finally:
        壳.subprocess.run = 原
    核("命令口：缺库退 1", 码 == 1, "码=%r" % (码,))


验缺库()
验库在()
验命令口()
print("壳测试 共 %d 项：过 %d、不过 %d" % (过 + len(不过), 过, len(不过)))
for 因 in 不过:
    print("  不过：%s" % 因)
sys.exit(0 if not 不过 else 1)
