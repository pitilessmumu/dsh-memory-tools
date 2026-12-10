# -*- coding: utf-8 -*-
"""判卷（门）：目录出口，外加闸和开机补跑。

2026-11-23 04:03 木木定稿：出卷—看卷—收卷—差异表—已投账这条中转链退场。归属模块
以后只出目录——完整抽屉目录（六架全格＋每格一句说法），末尾一个出口「以上都不是」；
判是二夏自己做的，程序不判。这扇门只剩三样：认参数、说人话、把退出码带出去。

    python .dsh-switchman\\v3\\判卷.py --目录           # 六架全格＋每格一句说法，末尾「以上都不是」
    python .dsh-switchman\\v3\\判卷.py --闸 [--看|--几点 HH:MM|--现在就跑|--只 名]
    python .dsh-switchman\\v3\\判卷.py --补跑         # 开机/登录叫一声闸（手动跑；要 PYTHONPATH）

退出码：
  目录 0
  闸   0 四件全干净 / 3 有发现 / 2 没到点跳过 / 1 有程序真跑崩
  补跑 0（闸的码写在开机日志里，补跑器自己永远是 0，跟老版一样）

启动文件夹那枚 ``二夏-重审开机补跑.lnk`` **不走这扇门**（复审第 8 条）：这扇门不许
自己 ``sys.path.insert``（尺三只留 main.py／db-build.py 两处），而快捷方式又递不进
PYTHONPATH，所以 .lnk 改成 ``pythonw.exe ...\\v3\\run\\main\\main.py 判卷 补跑``——
sys.path 由 main 的入口给，退出码也由 main 照传。
"""
import sys

try:
    from 模块 import 判卷
    from 模块.判卷 import 闸 as 闸件
    from 模块.判卷 import 补跑 as 补跑件
except ImportError as e:                     # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("判卷：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

用法 = ("用法：判卷.py --目录 / "
        "--闸 [--看|--几点 HH:MM|--现在就跑|--只 名] / --补跑")


def _说(结):
    for 话 in 结.get("话") or []:
        print(话)
    return int(结.get("码") or 0)


def main(参):
    if 参 and 参[0] in ("-h", "--help", "help"):
        print(用法)
        return 0
    if not 参:
        print(用法)
        return 1

    if "--补跑" in 参:
        return _说(补跑件.补跑())

    if "--闸" in 参:
        闸参 = [x for x in 参 if x != "--闸"]
        return _说(闸件.闸(闸参))

    if "--目录" in 参:
        return _说(判卷.目录())

    print(用法)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
