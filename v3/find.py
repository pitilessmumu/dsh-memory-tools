# -*- coding: utf-8 -*-
"""按关键词在语料里反查锚点——查 ground truth、查某句话出自哪一段的手用量具。

功能不在这份里：切段、认段头、找命中都在共用的「反查」那一本（册\反查.py），
这里只收参数、说人话、定退出码。2026-11-14 拆出来的，原先整份功能挤在这一个文件里。

用法：python find.py UIPI --宽=80
      python find.py UIPI "28 B5 2F FD"
"""
import sys

from run.共用 import 取

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

默认宽 = 80


def 主(argv):
    kws, 宽 = [], 默认宽
    for a in argv:
        if a.startswith("--宽="):
            try:
                宽 = int(a.split("=", 1)[1])
            except ValueError:
                print("--宽 要一个整数，给的是：%s" % a.split("=", 1)[1])
                return 2
        elif a.startswith("--"):
            print("不认识的参数：%s（只认 --宽=数字）" % a)
            return 2
        else:
            kws.append(a)
    if not kws:
        print('给关键词：python find.py UIPI "28 B5 2F FD"')
        return 2

    段 = 取("反查")(kws, 宽=宽)
    if not 段:
        print("语料里没有一段含：%s" % "、".join(kws))
        return 0
    for s in 段:
        print("[%s] %s %s  命中:%s" % (s["锚"], s["类型"], s["时间"], ",".join(s["命中"])))
        print("  " + s["片段"])
    print("共 %d 段。" % len(段))
    return 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
