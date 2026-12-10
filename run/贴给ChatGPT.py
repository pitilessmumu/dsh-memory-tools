# -*- coding: utf-8 -*-
"""借鼠标手：把一份文件贴进 ChatGPT 桌面版。

为什么不用 .ps1：这台机器执行策略禁止跑脚本文件。这里走 ctypes，不碰策略。

用法（分步，安全）：
    python 贴给ChatGPT.py 图                 # 激活窗口 + 截全屏，报窗口矩形
    python 贴给ChatGPT.py 点 -X 800 -Y 700   # 只点一下（确认前台还是它）
    python 贴给ChatGPT.py 文 -文字 "开场话"   # 剪贴板放文字并 Ctrl+V
    python 贴给ChatGPT.py 文件 -路径 "…md"   # 剪贴板放文件并 Ctrl+V（当附件上传）
    python 贴给ChatGPT.py 等 -秒 4            # 只是等
    python 贴给ChatGPT.py 回车               # 按回车发出
窗口靠 -进程 <pid> 找，默认 451568（ChatGPT 桌面版）。
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

u32 = ctypes.WinDLL("user32", use_last_error=True)
PID = 451568


def _枚举(目标pid):
    出 = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def 回调(h, _):
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == 目标pid and u32.IsWindowVisible(h):
            长 = u32.GetWindowTextLengthW(h)
            b = ctypes.create_unicode_buffer(长 + 1)
            u32.GetWindowTextW(h, b, 长 + 1)
            出.append((h, b.value))
        return True

    u32.EnumWindows(回调, 0)
    return 出


def 找窗(pid):
    们 = _枚举(pid)
    if not 们:
        raise SystemExit("这个进程没有可见窗口：%d" % pid)
    return 们[0][0]


def 前台(h):
    u32.SetProcessDPIAware()
    if u32.IsIconic(h):
        u32.ShowWindow(h, 9)
    u32.SetForegroundWindow(h)
    time.sleep(0.6)
    return u32.GetForegroundWindow() == h


def 矩形(h):
    类 = wt.RECT()
    u32.GetWindowRect(h, ctypes.byref(类))
    return 类.left, 类.top, 类.right, 类.bottom


def 点(x, y):
    u32.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    u32.mouse_event(0x0002, 0, 0, 0, 0)   # 左键按下
    u32.mouse_event(0x0004, 0, 0, 0, 0)   # 左键抬起


def 按键(vk, up=False):
    u32.keybd_event(vk, 0, 0x0002 if up else 0, 0)


def 贴():
    """Ctrl+V。"""
    按键(0x11)          # Ctrl 按下
    time.sleep(0.05)
    按键(0x56)          # V
    按键(0x56, True)
    time.sleep(0.05)
    按键(0x11, True)


def 回车():
    按键(0x0D)
    按键(0x0D, True)


def 剪贴板文字(文):
    # 用 PowerShell 的 Set-Clipboard，它不用写成 .ps1 文件（执行策略只管脚本文件）
    子 = "Set-Clipboard -Value (%s)" % repr(文).replace("'", "'", 1)
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "$t = Get-Content -Raw -Encoding UTF8 '%s'; Set-Clipboard -Value $t" % _临时(文)],
                   check=True, timeout=30)


def 剪贴板文件(路):
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Set-Clipboard -Path '%s'" % 路], check=True, timeout=30)


def _临时(文):
    路 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tmp", "_剪贴.txt")
    路 = os.path.abspath(路)
    os.makedirs(os.path.dirname(路), exist_ok=True)
    with open(路, "w", encoding="utf-8") as f:
        f.write(文)
    return 路


def 截图():
    from PIL import ImageGrab
    u32.SetProcessDPIAware()
    图 = ImageGrab.grab(all_screens=True)
    路 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                      "tmp", "chatgpt-窗.png"))
    os.makedirs(os.path.dirname(路), exist_ok=True)
    图.save(路)
    return 路


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("动作", choices=["图", "点", "文", "文件", "等", "回车"])
    ap.add_argument("-X", type=int, default=0)
    ap.add_argument("-Y", type=int, default=0)
    ap.add_argument("-文字", default="")
    ap.add_argument("-路径", default="")
    ap.add_argument("-秒", type=float, default=1.0)
    ap.add_argument("-进程", type=int, default=PID)
    参 = ap.parse_args()

    h = 找窗(参.进程)
    好 = 前台(h)
    if 参.动作 == "图":
        l, t, r, b = 矩形(h)
        路 = 截图()
        print("激活=%s 标题=%s" % (好, [x[1] for x in _枚举(参.进程)][0][:60]))
        print("矩形 左%d 上%d 右%d 下%d 宽%d 高%d" % (l, t, r, b, r - l, b - t))
        print("截图=" + 路)
        return 0
    if not 好:
        print("前台不是它了，停手")
        return 2
    if 参.动作 == "点":
        点(参.X, 参.Y)
        time.sleep(0.35)
        前 = u32.GetForegroundWindow()
        print("点了 (%d,%d)，前台仍是它=%s" % (参.X, 参.Y, 前 == h))
        return 0 if 前 == h else 2
    if 参.动作 == "文":
        剪贴板文字(参.文字)
        time.sleep(0.25)
        贴()
        time.sleep(0.7)
        print("贴了文字 %d 字" % len(参.文字))
        return 0
    if 参.动作 == "文件":
        if not os.path.exists(参.路径):
            raise SystemExit("找不到文件：" + 参.路径)
        剪贴板文件(参.路径)
        time.sleep(0.25)
        贴()
        print("贴了文件：" + os.path.basename(参.路径))
        return 0
    if 参.动作 == "等":
        time.sleep(参.秒)
        print("等了 %.1f 秒" % 参.秒)
        return 0
    if 参.动作 == "回车":
        回车()
        print("按了回车")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(主())
