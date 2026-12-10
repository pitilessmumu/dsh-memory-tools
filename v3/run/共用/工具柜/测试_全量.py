# coding: utf-8
"""全量.py 超时回归：单件超时只算那一件，后面照跑，结论单列超时件（2026-12-03 全审第 3 条）。

替身只换 壳.跑，不真起任何子工具；不碰真跑批、不写生产文件。
跑法（PYTHONPATH 三截由 壳.py 给）：
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\壳.py 测试_全量.py
退码：0 全过 / 1 有不过。
"""
import contextlib
import io
import subprocess
import sys
import types

import 全量  # noqa: E402

过 = 0
不过 = []

# 六件各自要见的那句（照 全量.主 里的单子）
要见 = {
    "归并版四把.py": "四把全绿",
    "尺五-通电.py": "不过 0",
    "门一条.py": "过",
    "两库共用.py": "",
    "抽屉验收.py": "全对上",
    "报表对柜.py": "都跟柜对得上",
}


def 核(名, 条件, 因=""):
    global 过
    if 条件:
        过 += 1
    else:
        不过.append("%s%s" % (名, ("：" + 因) if 因 else ""))


def 跑一次(超时件=()):
    """替身跑 全量.主()，返回 (退码, 输出, 起过哪些件)。超时件当场抛 TimeoutExpired。"""
    起过 = []

    def 假跑(工具, 参数=(), 抓=False, 超时=None):
        起过.append(工具)
        if 工具 in 超时件:
            raise subprocess.TimeoutExpired(cmd=工具, timeout=超时 or 2400)
        句 = 要见.get(工具, "")
        return types.SimpleNamespace(returncode=0,
                                     stdout=(句 + "\n") if 句 else "✅ 过了\n",
                                     stderr="")

    原 = 全量.壳.跑
    全量.壳.跑 = 假跑
    出 = io.StringIO()
    try:
        with contextlib.redirect_stdout(出):
            码 = 全量.主([])
    finally:
        全量.壳.跑 = 原
    return 码, 出.getvalue(), 起过


def 验全绿():
    码, 出, 起过 = 跑一次()
    核("全绿：退 0", 码 == 0, "码=%r 输出=%s" % (码, 出[-300:]))
    核("全绿：六件都起了", len(起过) == 6, "起过=%r" % (起过,))
    核("全绿：结论写「六件全绿」", "六件全绿" in 出, 出[-200:])


def 验单件超时():
    """尺五超时：它算红并单列，后面三件照跑，退 1。"""
    码, 出, 起过 = 跑一次(超时件=("尺五-通电.py",))
    核("超时：退 1", 码 == 1, "码=%r" % (码,))
    核("超时：点名单件超时", "❌ 尺五-通电.py（超时）" in 出, 出[-400:])
    核("超时：说后面照跑", "后面照跑" in 出, 出[-400:])
    核("超时：结论单列「超时的：尺五-通电.py」",
       "超时的：尺五-通电.py" in 出, 出[-400:])
    核("超时：后面三件都起了（没被一起终止）",
       all(x in 起过 for x in ("两库共用.py", "抽屉验收.py", "报表对柜.py")),
       "起过=%r" % (起过,))
    核("超时：六件仍然都跑到", len(起过) == 6, "起过=%r" % (起过,))


验全绿()
验单件超时()
print("全量测试 共 %d 项：过 %d、不过 %d" % (过 + len(不过), 过, len(不过)))
for 因 in 不过:
    print("  不过：%s" % 因)
sys.exit(0 if not 不过 else 1)
