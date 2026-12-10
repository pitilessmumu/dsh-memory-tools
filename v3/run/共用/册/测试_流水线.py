# -*- coding: utf-8 -*-
"""流水线的两处回归（2026-12-03 全审第 4、5 条）。

第 4 条：原来先按「从」截尾、再在截后的名单里按「只」挑，被截掉的步静默不跑。
现在先算「只」点名的那一组，再用「从」截；截掉的步如果在「只」里，当场抛。
第 5 条：原来 _尾 先看 stdout，stdout 有内容就再也不看 stderr，真错误被盖掉。
现在 stdout 末行和 stderr 末行都带回来。

跑法（工作区根下）：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_流水线.py
"""
import os
import sys
import types

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 流水线  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


def 抛(名, fn, 含=None):
    """核一次「必须抛」；含 给了就再核异常话里有那个词。"""
    global 好, 坏
    try:
        fn()
    except ValueError as e:
        if 含 and 含 not in str(e):
            坏 += 1
            print("红  %s：抛了，但话里没有 %r：%s" % (名, 含, e))
        else:
            好 += 1
            print("过  %s" % 名)
        return
    except Exception as e:  # noqa: BLE001 —— 抛错类型不对也要报红
        坏 += 1
        print("红  %s：抛了 %s，应为 ValueError" % (名, type(e).__name__))
        return
    坏 += 1
    print("红  %s：没抛" % 名)


原表 = 流水线.步骤表
假表 = tuple({"名": n, "层": "加工", "件": "", "参数": (), "环境": {}}
             for n in ("甲", "乙", "丙", "丁"))


class 假输出:
    def __init__(self, stdout=b"", stderr=b""):
        self.stdout = stdout
        self.stderr = stderr


try:
    流水线.步骤表 = 假表

    # ── 一、先挑后截：正常组合、参数顺序、从某步起 ─────────────────────
    核("只挑某几步（按表里顺序，不按参数顺序）",
       [x["名"] for x in 流水线._选("", ("丁", "乙"))], ["乙", "丁"])
    核("从某步起、只里的步都在它之后：照跑",
       [x["名"] for x in 流水线._选("乙", ("丁", "乙"))], ["乙", "丁"])
    核("只从某步起（不点名只）：照旧截到尾",
       [x["名"] for x in 流水线._选("丙", ())], ["丙", "丁"])

    # ── 二、截断不许静默少跑：只里点过名的步被「从」截掉就抛 ───────────
    抛("从丙起、只里点名了甲：抛，不静默少跑",
       lambda: 流水线._选("丙", ("甲", "丙")), "甲")
    抛("从丙起、只里点名了甲和乙：抛",
       lambda: 流水线._选("丙", ("乙", "甲")), "乙")
    抛("不认的步名照样抛",
       lambda: 流水线._选("", ("戊",)), "没有这几步")

    # ── 三、_尾：stdout 和 stderr 都要带回来 ────────────────────────────
    核("只有 stdout：还是那一行", 流水线._尾(假输出(stdout="跑到甲\n".encode("utf-8"))), "跑到甲")
    核("只有 stderr：原样带回来", 流水线._尾(假输出(stderr="真的错了\n".encode("utf-8"))), "真的错了")
    两样 = 流水线._尾(假输出(stdout="跑到甲\n".encode("utf-8"),
                            stderr="真的错了\n".encode("utf-8")))
    核("stdout 有内容、stderr 也有：两样都在，不许盖掉",
       bool("跑到甲" in 两样 and "真的错了" in 两样), True)
    核("stdout 和 stderr 都在时给 stderr 留标记",
       "stderr：" in 流水线._尾(假输出(stdout="进度\n".encode("utf-8"),
                                     stderr="boom\n".encode("utf-8"))), True)
    核("两边都空：空串", 流水线._尾(假输出()), "")
finally:
    流水线.步骤表 = 原表

print("流水线回归 共 %d 项：过 %d、不过 %d" % (好 + 坏, 好, 坏))
sys.exit(0 if 坏 == 0 else 1)
