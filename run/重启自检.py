# -*- coding: utf-8 -*-
"""重启自检：一眼看出「盘上的新代码到底进没进内存」。

用法：
    python .dsh-switchman\run\重启自检.py

退码：0 = 新代码已在内存；1 = 盘上是新的、内存还是旧的（要重启）；
      2 = 跑不起来（找不到文件或进程）。

只读，不改任何东西。
"""
import hashlib
import os
import subprocess
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .dsh-switchman
工作区 = os.path.dirname(根)
源 = os.path.join(工作区, "plugins-src", "dsh-switchman-1.8.1", "host", "context-watch.js")
家 = os.path.expanduser("~")
已装 = os.path.join(家, ".dsh", "profiles", "desktop", "node_modules", "dsh-switchman",
                  "host", "context-watch.js")
状态 = os.path.join(根, "state")


def 指纹(路):
    h = hashlib.sha256()
    with open(路, "rb") as f:
        for 块 in iter(lambda: f.read(1 << 20), b""):
            h.update(块)
    return h.hexdigest().upper()


def 宿主起始():
    """拿 DeepSeek Harness 主进程的最早启动时间（毫秒），拿不到回 None。

    让 PowerShell 只回一串 ASCII 数字：中文路径/GBK 解码在这台机器上会炸过。
    """
    ps = ("$p = Get-Process | Where-Object { $_.ProcessName -eq 'DeepSeek Harness' } | "
          "Sort-Object StartTime | Select-Object -First 1; "
          "if ($p) { [int64]($p.StartTime.ToUniversalTime() - "
          "[datetime]'1970-01-01').TotalMilliseconds }")
    try:
        出 = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                            capture_output=True, text=True, encoding="ascii",
                            errors="ignore", timeout=30)
        话 = (出.stdout or "").strip()
        return float(话) if 话 else None
    except Exception:
        return None


def main():
    for 路 in (源, 已装):
        if not os.path.isfile(路):
            print("跑不起来：找不到 %s" % 路)
            return 2
    源印, 装印 = 指纹(源), 指纹(已装)
    同 = 源印 == 装印
    文件时 = os.path.getmtime(已装) * 1000
    起 = 宿主起始()

    print("源   %s  %s" % (源印[:16], os.path.basename(os.path.dirname(os.path.dirname(源)))))
    print("已装 %s  %s" % (装印[:16], "与源一致" if 同 else "!! 与源不一致，先同步再重启"))
    if 起 is None:
        print("宿主起始：读不到（继续按文件时间判断）")
        已入 = None
    else:
        已入 = 起 >= 文件时
        print("宿主起始 %s，文件改于 %s → %s"
              % (_本地(起), _本地(文件时), "新代码已在内存" if 已入 else "内存里还是旧代码"))

    for 名 in ("交接请求.json", "压缩尝试.jsonl", "闸欠账.jsonl"):
        路 = os.path.join(状态, 名)
        有 = os.path.exists(路)
        行 = ""
        if 有 and 名.endswith(".jsonl"):
            with open(路, encoding="utf-8", errors="replace") as f:
                行 = "，%d 行" % sum(1 for _ in f)
        print("%-14s %s%s" % (名, "有" if 有 else "没有", 行))

    if not 同:
        return 1
    if 已入 is False:
        return 1
    return 0


def _本地(毫秒):
    import datetime
    return datetime.datetime.fromtimestamp(毫秒 / 1000).strftime("%Y-%m-%d %H:%M:%S")


if __name__ == "__main__":
    sys.exit(main())
