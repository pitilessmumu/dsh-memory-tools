# coding: utf-8
"""工具箱总开关：六件工具挨个跑一遍，只报红绿。挂靠：不进运行链，不被谁 import。

用法（工作区根下或有哪儿都行）：
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\全量.py
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\全量.py --全      # 尺五跑全量（慢，几分钟）

环境由 壳.py 给（2026-11-16）：这里只转手，不自己给 PYTHONPATH、不自己插 sys.path。

退 0 = 六件全绿；退 1 = 有红的，逐条点名。哪件崩了也照样算红，不拿异常冒充绿。
单件超时只算那一件失败/超时，继续跑后面的，结论里把超时件单独列一行（2026-12-03 全审第 3 条）。

抽屉验收那一件特殊：它退 3 的意思是「账对上了，但日审该审了」——不是账错。
所以它允许 0 和 3，3 标黄并原样带出它自己那句，不拿 ✅ 糊过去。
"""
import os
import subprocess
import sys

import 壳

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

本目录 = os.path.dirname(os.path.abspath(__file__))
# 工具柜→共用→run→v3→.dsh-switchman→工作区根：五层。
根 = os.path.abspath(os.path.join(本目录, "..", "..", "..", "..", ".."))


def 跑(名, 参数, 要见, 允许码=(0,), 超时们=None):
    # 环境一律由 壳.py 给（2026-11-16）：路径三截 + UTF-8，子进程不再自己插 sys.path。
    try:
        p = 壳.跑(名, 参数, 抓=True, 超时=2400)
    except subprocess.TimeoutExpired:
        # 单件超时只算这一件失败/超时，不许把后面几件一起终止（2026-12-03 全审第 3 条）。
        print("❌ %s（超时）：2400 秒没跑完，只记这一件超时，后面照跑" % 名)
        if 超时们 is not None:
            超时们.append(名)
        return False
    出 = (p.stdout or "") + (p.stderr or "")
    缺 = [x for x in 要见 if x not in 出]
    好 = p.returncode in 允许码 and not 缺
    线 = ""
    for 行 in reversed([x for x in 出.splitlines() if x.strip()]):
        if 行.strip().startswith(("✅", "❌", "✗", "四把", "尺五", "验收", "日审", "总结")):
            线 = 行.strip()
            break
    if not 线:
        线 = ([x for x in 出.splitlines() if x.strip()] or ["（一句话都没说）"])[-1].strip()
    标 = "⚠" if (好 and p.returncode != 0) else ("✅" if 好 else "❌")
    print(标 + " %s（退 %d）：%s" % (名, p.returncode, 线[:150]))
    if 缺:
        print("     没见到：%s" % "、".join(缺))
    return 好


def 主(argv=None):
    参数 = list(argv if argv is not None else sys.argv[1:])
    全 = "--全" in 参数
    print("工具柜全量——%s" % os.path.basename(本目录))
    print("")
    名们 = ("归并版四把", "尺五", "门一条", "两库共用", "抽屉验收", "报表对柜")
    超时们 = []
    绿 = [
        跑("归并版四把.py", [], ["四把全绿"], 超时们=超时们),
        跑("尺五-通电.py", [] if 全 else ["--只", "2"], ["不过 0"], 超时们=超时们),
        跑("门一条.py", ["--门路径"], ["过"], 超时们=超时们),
        跑("两库共用.py", [], [], 超时们=超时们),
        跑("抽屉验收.py", [], ["全对上"], 允许码=(0, 3), 超时们=超时们),
        跑("报表对柜.py", [], ["都跟柜对得上"], 超时们=超时们),
    ]
    print("")
    if all(绿):
        print("六件全绿。")
        return 0
    print("有红的：%s" % "、".join(n for n, g in zip(名们, 绿) if not g))
    if 超时们:
        print("超时的：%s" % "、".join(超时们))
    return 1


if __name__ == "__main__":
    sys.exit(主())
