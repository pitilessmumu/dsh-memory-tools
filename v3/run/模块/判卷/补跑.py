# coding: utf-8
# DECISION: 开机补跑改由 main 拉起（快捷方式递不进 PYTHONPATH），不再等本机模型 | when: 2026-11-14 | cause: 复审第 8 条：原快捷方式指 v3\判卷.py --补跑，那扇门不许 insert sys.path，开机链其实起不来
"""开机／登录时的补跑：叫一声闸，闸自己看钟决定跑不跑（木木 2026-11-10 20:35 定的叫醒方式）。

不建计划任务，只在启动文件夹放一个指向本题的快捷方式（pythonw，不弹黑窗）。
2026-11-14 复审第 8 条：快捷方式原来指向 ``v3\\判卷.py --补跑``，可那扇门不许自己
insert sys.path、快捷方式又递不进 PYTHONPATH，这条开机链其实起不来。现在改走
``v3\\run\\main\\main.py 判卷 补跑``——sys.path 由 main 的入口给，退出码由 main 照传：
    pythonw.exe .dsh-switchman\\v3\\run\\main\\main.py 判卷 补跑
原来这里还有一手「本机模型没起来就隔 90 秒补一次一-归属」（那会儿出卷要等 LM Studio）。
2026-11-14 出卷改成纯文件活（读针清单、抄对话页、写卷子），没有模型可等，那一手就撤了——
不是忘了搬，是它等的东西已经不在这条链上。日志照旧写在 ``重审\\账\\开机-<天>.log``。
"""
import datetime
import os

from 共用.册 import 路径

from . import _账
from . import 闸 as _闸


def _追(日志, 话):
    with open(日志, "a", encoding="utf-8", newline="\n") as f:
        f.write("[%s] %s\n" % (datetime.datetime.now().strftime("%H:%M:%S"), 话))


def 补跑():
    """叫一声闸，把闸说的每句话落进开机日志。回 {"码","日志"}。

    整个身子包一层总兜底（复审第 1 条）：闸自己已经逐件兜住了，这里再兜一次，
    是为了「连日志都写不下去」（``路径.重审账()`` 抛 RuntimeError、目录建不出）时
    也一定回一份结果、一定在日志里留一行，而不是让 pythonw 静悄悄死在那儿。
    """
    try:
        日志 = os.path.join(str(路径.重审账()), "开机-%s.log" % _账.今天())
        os.makedirs(os.path.dirname(日志), exist_ok=True)
        _追(日志, "开机补跑开始")
    except Exception as e:  # noqa: BLE001 —— 连日志都开不了：回一份结果，别让门/宿主等不到答案
        # 2026-12-01 全审第 7 步第 3 条：原来这里回 码 0，日志都打不开、体检根本没启动，
        # 外层却当成功。现在回 1，让开机链知道这一趟没成。
        return {"码": 1, "日志": "", "闸码": 1,
                "坏": "开机日志都开不了：%s: %s" % (type(e).__name__, e)}

    try:
        结 = _闸.闸([])
    except Exception as e:  # noqa: BLE001 —— 闸真掀了也要把「崩在哪」写进日志再收工
        try:
            _追(日志, "闸崩了：%s: %s" % (type(e).__name__, e))
        except Exception:
            pass
        结 = {"码": 1, "话": []}
    else:
        for 话 in 结.get("话") or []:
            try:
                _追(日志, 话)
            except Exception:
                break
    try:
        _追(日志, "闸退 %d" % 结.get("码"))
        _追(日志, "开机补跑结束")
    except Exception:
        pass
    return {"码": 0, "日志": 日志, "闸码": 结.get("码")}
