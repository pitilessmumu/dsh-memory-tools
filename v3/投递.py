# -*- coding: utf-8 -*-
"""投递（门）：只收参数、说人话、给退码；实现全在 ``run\\模块\\投递``，纯件在 ``册\\投递``。

2026-11-14 拆件：这份从 940 行缩成一扇门。投、上架、刷目录、压力板 踩() 都已搬走，
这里一个实现都不留——命令行口径跟拆件之前一字不差，退出码含义也不动：

    python 投递.py --自检                    # 自检（跑 模块\\投递\\测试.py 那一套）
    python 投递.py 文件…                     # 投（只加不覆盖，同名加序号）
    python 投递.py --覆盖 文件…              # 老开关还认，但已不覆盖：一律另存一份
    python 投递.py --上架 --坐标 2.11 --天 2026-11-04 --段 05:50-06:31
                   [--锚句 …] [--原文页 …] 文件…
                                            # 按坐标落进邮箱树那一格那一天
    python 投递.py --刷目录                   # 只重扫邮箱树、重写树根 目录.md

退出码：0 全成；1 全没成／目录表没写成；2 跳过（空清单）；3 弯了（整批不投／
有件没上架、摆到了前台）。原来的「开关关着退 2」随 ERXIA_DELIVER 一起没了。
"""
import sys

try:
    from 模块 import 投递 as 件
except ImportError as e:                     # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("投递：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

带值开关 = ("--坐标", "--天", "--段", "--锚句", "--原文页")
无值开关 = ("--覆盖", "--上架", "--刷目录", "--自检")


def _拆参(argv):
    """命令行拆成（带值开关的值, 文件们, 无值开关的集合）。别把多层 if 塞进命令行。"""
    值, 文件们, 旗 = {}, [], set()
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in 带值开关:
            if i + 1 >= len(argv):
                raise 件.上架错("%s 后面缺值" % a)
            值[a] = argv[i + 1]
            i += 2
            continue
        if a in 无值开关:
            旗.add(a)
            i += 1
            continue
        if a.startswith("--"):
            raise 件.上架错("不认识的开关：%s（能用的：%s）"
                           % (a, " ".join(带值开关 + 无值开关)))
        文件们.append(a)
        i += 1
    return 值, 文件们, 旗


if __name__ == "__main__":
    try:
        值, 文件们, 旗 = _拆参(sys.argv[1:])
    except 件.上架错 as e:
        print("投递：弯了（%s）" % e)
        sys.exit(3)

    if "--自检" in 旗 or (not 文件们 and not 旗):
        from 模块.投递 import 测试
        sys.exit(测试.main())

    if "--刷目录" in 旗:
        try:
            print("目录表：%s" % 件.刷目录())
        except Exception as e:                 # noqa: BLE001
            print("刷目录：弯了（%s）" % e)
            sys.exit(1)
        if not 文件们:
            sys.exit(0)

    if "--上架" in 旗 or "--坐标" in 值:
        sys.exit(件.上架(文件们, 坐标=值.get("--坐标"), 天=值.get("--天"),
                        段=值.get("--段"), 锚句=值.get("--锚句", ""),
                        原文页=值.get("--原文页", ""), 覆盖="--覆盖" in 旗))

    sys.exit(件.投(文件们, 覆盖="--覆盖" in 旗))
