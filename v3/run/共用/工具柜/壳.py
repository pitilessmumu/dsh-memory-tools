# -*- coding: utf-8 -*-
"""壳：工具柜唯一的门，只干一件事——给环境（木木 2026-11-16 定：壳负责充电）。

四条口径（2026-11-16 08:39 定，这儿写一份，人话那份在 记忆\\流程与做法.md）：
  一、工具柜里放工具，不放电源：谁都不许自己 sys.path.insert 找路。
  二、环境由壳给：PYTHONPATH 三截（run\\模块、run、v3）+ PYTHONIOENCODING=utf-8。
     工具拿到环境就能 import，一个 insert 都不用写。
  三、通了电才有库口：库不在工具手里，在壳手里。壳给的连接一律只读。
  四、尺只许读库：尺一旦能写，它报出来的绿就不值钱。

壳自己不 import 册、不拼数据路径、不碰库：它只把环境递出去，等工具跑完，退码原样带回。

跑法（工作区根下，参数照给工具）：
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\壳.py 抽屉验收.py --不写
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\壳.py 归并版四把.py
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\壳.py --自检

退 0 = 工具绿（或自检全过）；否则原样带工具的退码；壳自己起不来才退 2。
"""
import os
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

本目录 = os.path.dirname(os.path.abspath(__file__))
# 工具柜→共用→run→v3→.dsh-switchman→工作区根：五层。
根 = os.path.abspath(os.path.join(本目录, "..", "..", "..", "..", ".."))
V3 = os.path.join(根, ".dsh-switchman", "v3")
RUN = os.path.join(V3, "run")
模块 = os.path.join(RUN, "模块")
三截 = [模块, RUN, V3]


def 环境():
    """给子进程的环境：路径三截 + UTF-8。工具靠它 import，不再自己插路。"""
    环 = dict(os.environ)
    旧 = 环.get("PYTHONPATH", "").strip()
    环["PYTHONPATH"] = os.pathsep.join(三截 + ([旧] if 旧 else []))
    环["PYTHONIOENCODING"] = "utf-8"
    return 环


def 跑(工具, 参数=(), 抓=False, 超时=None):
    """把一件工具交给子进程跑（cwd=工作区根）。抓=False 时输出直通，退码在返回值的 returncode。"""
    命 = [sys.executable, "-X", "utf8", os.path.join(本目录, 工具)] + [str(x) for x in 参数]
    常 = dict(env=环境(), cwd=根)
    if 抓:
        return subprocess.run(命, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=超时 or 2400, **常)
    return subprocess.run(命, timeout=超时, **常)


def 库口(库文件):
    """只读库口：给尺用的连接，mode=ro。要写就别走这儿——「尺只许读库」就落在这行上。"""
    import sqlite3
    路 = os.path.abspath(库文件).replace("\\", "/")
    return sqlite3.connect("file:%s?mode=ro" % 路, uri=True)


def 自检():
    """三件事：三截在不在、子进程能不能 import 册、库口只读开不开得成。

    库不在盘上 = 不过（不是三截都在就退 0）——自检没验到库口就不许报绿。
    """
    坏 = 0
    for 处 in 三截:
        if os.path.isdir(处):
            print("✅ 电：%s" % 处)
        else:
            print("❌ 电：%s 不在" % 处)
            坏 += 1
    p = subprocess.run([sys.executable, "-X", "utf8", "-c",
                        "import 共用.册.路径 as 路; print(路.库v3())"],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=环境(), cwd=根, timeout=180)
    if p.returncode != 0:
        print("❌ 电：子进程 import 不到 共用.册.路径（%s）"
              % ((p.stderr or "").strip().splitlines() or ["没说话"])[-1][:160])
        return 1
    库 = (p.stdout or "").strip().splitlines()[-1].strip()
    print("✅ 电：子进程 import 到册，库指 %s" % 库)
    if not os.path.isfile(库):
        # 库找不到就是自检没过：三截都在也不许退 0（2026-12-03 全审第 4 条）。
        print("❌ 库口：缺库——%s 不在盘上，这次自检没验到库口" % 库)
        return 1
    try:
        连 = 库口(库)
        try:
            连.execute("select count(*) from sqlite_master").fetchone()
            try:
                连.execute("create table _壳自检写不进来(x)")
                print("❌ 库口：只读库居然写进去了——这道口不是 ro")
                坏 += 1
            except Exception:
                print("✅ 库口：只读能开，写被拒（尺只许读库）")
        finally:
            连.close()
    except Exception as e:
        print("❌ 库口：只读开不了（%s）" % str(e)[:160])
        坏 += 1
    return 0 if 坏 == 0 else 1


def 主(argv=None):
    参数 = list(argv if argv is not None else sys.argv[1:])
    if not 参数 or 参数[0] in ("-h", "--帮", "--help"):
        print(__doc__.strip())
        return 0
    if 参数[0] == "--自检":
        return 自检()
    工具, 余 = 参数[0], 参数[1:]
    if not os.path.isfile(os.path.join(本目录, 工具)):
        print("❌ 壳：工具柜里没有 %s" % 工具)
        return 2
    return 跑(工具, 余).returncode


if __name__ == "__main__":
    sys.exit(主())
