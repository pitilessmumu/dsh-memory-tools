# coding: utf-8
"""自检：名字能不能当合同用——叫对了能跑，叫错了说人话。"""
import sys
from pathlib import Path

# 2026-11-14 00:42 木木：路径只认登记表——本文件不再改 sys.path；跑它先设 PYTHONPATH=.dsh-switchman\v3\run
import 共用


def 试(标题, 动作):
    try:
        结果 = 动作()
        print("%-24s 成  %s" % (标题, 结果))
    except Exception as e:
        print("%-24s 喊  %s" % (标题, e))


试("调 根", lambda: 共用.调("根"))
试("调 归属", lambda: 共用.调("归属", "人", "随便一句话"))
试("调 认时间", lambda: 共用.调("认时间", "昨天上午九点"))
试("叫漏了参数", lambda: 共用.调("要"))
试("参数给多了", lambda: 共用.调("要", "a", "b"))
试("叫个不存在的名字", lambda: 共用.调("归属啊"))
试("调还没搬的名字", lambda: 共用.调("切段"))
print()
清 = 共用.清单()
print("能调的名字", len(清["能调"]), "个；还没搬", len(清["还没搬"]), "个")
for 名 in ("根", "要"):
    print("  %s  %s  %s" % (名, 清["能调"][名]["要"], 清["能调"][名]["说"]))
