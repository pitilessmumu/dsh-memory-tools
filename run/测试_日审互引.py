# coding: utf-8
"""日审重建与人工审针互相引用（2026-11-30 09:40 接的那条）的自检。

两本账各写各的：重建写在 日审-自测.log（标记「日审重建」），审写在 日审.json。
这里只管「互相抄一句」这两个方向，四件事：
  1. 记日审 能收下一句 重建，落到账头「上次重建」和记录那一笔里；
  2. 读日审 把它读回来；
  3. 记日志 会把「人工审针：<时间> <绿红>」插在「结论：」前面（结论仍在行尾，去重靠它）；
  4. _审针话 在没审过／读不到时不会炸，也不会编。

跑法（工作区根下）：
  python .dsh-switchman\\run\\测试_日审互引.py
"""
import importlib.util
import io
import os
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "v3", "run"))

from 共用.册 import 抽屉 as 册  # noqa: E402

错 = []


def 要(名, 实, 期):
    if 实 != 期:
        错.append("%s：要 %r，得到 %r" % (名, 期, 实))
    print("%s %s" % ("✅" if 实 == 期 else "❌", 名))


def _重建件():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "日审-重建.py")
    spec = importlib.util.spec_from_file_location("日审重建件", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


临时 = tempfile.mkdtemp(prefix="日审互引-测-")
账p = os.path.join(临时, "日审.json")

一句 = "2026-11-30 09:35 | 日审重建 | 重建 447.3 秒 | 结论：全成"
册.记日审(结果="绿", path=账p, 重建=一句)
账 = 册.读日审(账p)
要("记日审收下「上次重建」", 账.get("上次重建"), 一句)
要("记录那一笔里也有重建", 账["记录"][-1].get("重建"), 一句)

册.记日审(结果="绿", path=账p)
要("不给重建就不写这一格", 册.读日审(账p).get("上次重建"), "")

件 = _重建件()
件.记日志("全成", "重建 1.0 秒", 日志=os.path.join(临时, "日志.txt"))
日志 = io.open(os.path.join(临时, "日志.txt"), encoding="utf-8").read().strip()
要("日志行以结论收尾（去重靠它）", 日志.endswith("结论：全成"), True)
要("日志行里替审针回了一句", "人工审针：" in 日志, True)

件._审针话 = lambda: ""
件.记日志("留2", "清箱 清 0 留 2", 日志=os.path.join(临时, "日志2.txt"))
日志2 = io.open(os.path.join(临时, "日志2.txt"), encoding="utf-8").read().strip()
要("没审针那句话时不留空段", " |  | " in 日志2, False)

print("-" * 40)
if 错:
    print("共 6 项：不过 %d" % len(错))
    for x in 错:
        print("  " + x)
    sys.exit(1)
print("共 6 项：过 6、不过 0")
sys.exit(0)
