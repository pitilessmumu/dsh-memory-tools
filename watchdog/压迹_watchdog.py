# -*- coding: utf-8 -*-
r"""压缩轴探测器的看门狗：让它一直活着，D 盘那份程序换了也不用管。

判活不靠翻进程表，靠命名互斥体：探测器自己占着 `Local\dsh-yaji-watch`，
这里隔几秒试着同名建一次，报「已存在」就说明它在；建得起来说明它没了，拉起。

（2026-11-20 19:55 记账：任务管理器里会看到**两个** `压迹.py 盯`、两个看门狗——
voice venv 的 pythonw 是个启动器，会再拉一个基础解释器当子进程，一个逻辑进程＝两个
PID（父是启动器、子是基础解释器）。核对过不是双实例：互斥拦得住，再手起一个会自己退。）

自己也是单实例（`Local\dsh-yaji-watchdog`），用 pythonw 起，不闪窗口。
日志：.dsh-switchman\state\压迹\看门狗.log
"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

内 = Path(__file__).resolve().parent.parent            # .dsh-switchman
PYW = Path(r"C:\1user\Documents\deepseek-harness\default-workspace\.dsh-switchman\voice\.venv\Scripts\pythonw.exe")
# 2026-11-20 17:10：原来指 dsh 主运行时的 python——那份没装 zstandard，压迹一拉起就退出，
# 看门狗每 10 秒记一行「拉起来了」却永远没有压迹，17:00 起压迹空转了半小时。改成 voice 的 venv。
脚本 = 内 / "tools" / "压迹.py"
日志 = 内 / "state" / "压迹" / "看门狗.log"
探测互斥 = "Local\\dsh-yaji-watch"
自身互斥 = "Local\\dsh-yaji-watchdog"
轮 = 10.0
CREATE_NO_WINDOW = 0x08000000

核 = ctypes.WinDLL("kernel32", use_last_error=True)
核.CreateMutexW.restype = wintypes.HANDLE


def 记(行):
    try:
        日志.parent.mkdir(parents=True, exist_ok=True)
        if 日志.exists() and 日志.stat().st_size > 400_000:
            日志.write_text("", encoding="utf-8")
        with 日志.open("a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), 行))
    except Exception:
        pass


def 建互斥(名):
    """建一次同名互斥体：返回 (把手, 是不是已经有别人拿着)。"""
    把手 = 核.CreateMutexW(None, False, 名)
    return 把手, ctypes.get_last_error() == 183


def 活着():
    把手, 已有 = 建互斥(探测互斥)
    if 把手:
        核.CloseHandle(把手)
    return 已有


def 拉起():
    if not 脚本.exists():
        记("找不到探测器脚本：%s" % 脚本)
        return
    if not PYW.exists():
        记("找不到 pythonw：%s（会闪黑窗，先不拉）" % PYW)
        return
    try:
        subprocess.Popen([str(PYW), str(脚本), "盯"], cwd=str(内.parent),
                         creationflags=CREATE_NO_WINDOW, close_fds=True)
        记("探测器不在，拉起来了")
    except Exception as e:
        记("拉不起来：%s: %s" % (type(e).__name__, e))


def main():
    把手, 已有 = 建互斥(自身互斥)
    if 已有:
        return 0
    记("看门狗盯上了（轮 %.0f 秒）" % 轮)
    while True:
        try:
            if not 活着():
                拉起()
        except Exception as e:
            记("看门狗这一轮出岔子：%s: %s" % (type(e).__name__, e))
        time.sleep(轮)


if __name__ == "__main__":
    sys.exit(main())
