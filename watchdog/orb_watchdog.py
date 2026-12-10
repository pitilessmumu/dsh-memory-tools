# -*- coding: utf-8 -*-
"""看门狗：让悬浮球跟着 DSH 本体同生共死。

木木 2026-11-01 20:38 定：球只是跟我说话的窗口，不单独活着。
  本体（DeepSeek Harness.exe）在 → 球在；
  本体没了 → 球和钩子一起收掉。

不碰 DSH 内部接口，只盯进程名，所以本体崩了、被强杀也能收干净。
子进程一律 CREATE_NO_WINDOW，自己也没有控制台（用 pythonw 跑），不会闪窗口。
"""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

WS = Path(__file__).resolve().parent.parent           # .dsh-switchman
DICT = WS / "dictation"
PYW = WS / "voice" / ".venv" / "Scripts" / "pythonw.exe"
ORB = DICT / "orb.py"
LOG = DICT / "watchdog.log"
PIDF = DICT / "watchdog.pid"
ORB_PIDF = DICT / "orb.pid"
HOOKD_PIDF = DICT / "hookd.pid"

HOST_EXE = "deepseek harness.exe"     # DSH 本体
POLL_SECONDS = 2.0
CREATE_NO_WINDOW = 0x08000000
LOG_MAX_BYTES = 512 * 1024

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)


def log(msg):
    try:
        if LOG.exists() and LOG.stat().st_size > LOG_MAX_BYTES:
            LOG.write_text("", encoding="utf-8")
        with LOG.open("a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _pids():
    arr = (wintypes.DWORD * 4096)()
    needed = wintypes.DWORD()
    if not psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(needed)):
        return []
    n = needed.value // ctypes.sizeof(wintypes.DWORD)
    return [arr[i] for i in range(n) if arr[i]]


def exe_name(pid):
    """pid → 小写 exe 文件名；拿不到返回空串（进程已退或无权限）。"""
    h = k32.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return ""
        return os.path.basename(buf.value).lower()
    finally:
        k32.CloseHandle(h)


def host_alive():
    return any(exe_name(p) == HOST_EXE for p in _pids())


def read_pid(path):
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except Exception:
        return None


def pid_alive(pid):
    if not pid:
        return False
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    k32.CloseHandle(h)
    return True


def ball_alive():
    pid = read_pid(ORB_PIDF)
    if pid and pid_alive(pid) and exe_name(pid).startswith("python"):
        return pid
    return None


def kill_pid(pid, what):
    if not pid or not pid_alive(pid):
        return
    h = k32.OpenProcess(0x0001, False, pid)      # PROCESS_TERMINATE
    if not h:
        log("收 %s 失败：打不开 pid %s" % (what, pid))
        return
    try:
        if k32.TerminateProcess(h, 1):
            log("收掉 %s（pid %s）" % (what, pid))
        else:
            log("收 %s 失败：TerminateProcess 返回 0（pid %s）" % (what, pid))
    finally:
        k32.CloseHandle(h)


def start_ball():
    if not ORB.exists():
        log("找不到 orb.py：%s" % ORB)
        return
    subprocess.Popen(
        [str(PYW), str(ORB), "--trigger", "hook", "--side-button", "1"],
        cwd=str(DICT),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
        close_fds=True,
    )
    log("本体在、球不在 → 拉起悬浮球")


def acquire_single():
    """单实例用命名互斥体，不用 pid 文件：两个一起启动时 pid 文件互相看不见（2026-11-01 20:39 撞出过两个看门狗）。"""
    global _MUTEX
    _MUTEX = k32.CreateMutexW(None, False, "Local\\dsh-orb-watchdog")
    if not _MUTEX:
        return True
    if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
        return False
    PIDF.write_text(str(os.getpid()), encoding="utf-8")
    return True


def once():
    host = host_alive()
    ball = ball_alive()
    return host, ball


def main():
    if "--status" in sys.argv:
        host, ball = once()
        print("本体在=%s 球pid=%s" % (host, ball))
        return 0
    if "--once" in sys.argv:
        host, ball = once()
        print("本体在=%s 球pid=%s" % (host, ball))
        if host and not ball:
            start_ball()
        elif not host and ball:
            kill_pid(ball, "悬浮球")
            kill_pid(read_pid(HOOKD_PIDF), "钩子")
        return 0
    if not acquire_single():
        print("已经有一个看门狗在跑（pid %s）" % read_pid(PIDF))
        return 0
    log("看门狗启动（pid %s），盯 %s，每 %.0f 秒看一次" % (os.getpid(), HOST_EXE, POLL_SECONDS))
    was_host = None
    try:
        while True:
            host = host_alive()
            if host != was_host:
                log("本体%s" % ("起来了" if host else "退出了"))
                was_host = host
            ball = ball_alive()
            if host and not ball:
                start_ball()
            elif not host and ball:
                kill_pid(ball, "悬浮球")
                kill_pid(read_pid(HOOKD_PIDF), "钩子")
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if read_pid(PIDF) == os.getpid():
                PIDF.unlink()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
