# -*- coding: utf-8 -*-
"""摸钟索引的调用面（第二版）：不管接收者叫什么（mod. / Z. / 钟索引.），
只要点了钟索引的函数名就算，并把接收者名和行号一起报出来。只读。"""
import os
import re

根 = os.path.join(".dsh-switchman", "v3", "run")
功能 = ["建壳", "建段", "拍们_带覆盖", "拍们", "段拍", "read_clock", "write_clock",
        "写一天_带覆盖", "clock_path", "clock_dir", "壳目录", "壳路", "HEAD_RE",
        "单子", "小单子", "ticks_between", "last_tick", "next_tick_after",
        "build_day", "build_all", "available", "sessions_root", "hm", "拍们_日志"]
跳过目录 = ("测试", "考卷")
跳过文件 = ("钟索引", "测试", "考卷", "摸钟索引")
模式 = re.compile(r"([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)\.(" + "|".join(功能) + r")\b")

for 目录, _, 文件们 in os.walk(根):
    if any(s in 目录 for s in 跳过目录):
        continue
    for 名 in sorted(文件们):
        if not 名.endswith(".py") or any(s in 名 for s in 跳过文件):
            continue
        路 = os.path.join(目录, 名)
        try:
            行们 = open(路, encoding="utf-8").read().splitlines()
        except OSError:
            continue
        见 = []
        for i, 行 in enumerate(行们, 1):
            干 = 行.strip()
            if 干.startswith("#"):
                continue
            for m in 模式.finditer(行):
                if m.group(1) in ("self", "os", "sys", "re"):
                    continue
                见.append("%d:%s.%s" % (i, m.group(1), m.group(2)))
        if 见:
            print(os.path.relpath(路, 根), "->", " ".join(见))
