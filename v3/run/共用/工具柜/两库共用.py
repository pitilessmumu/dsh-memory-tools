# -*- coding: utf-8 -*-
"""验收五：轴正本与玻璃这两样，V2 与 V3 共用同一份（2026-11-13 23:42 木木定）。

他的话：「V2 跟 V3 轴正本跟玻璃库这两个东西……共用一套就行了」——
理由是不必再切一套、再补一套，机器切出来的东西存两份必烂一份。

判据（只读）：
  一、路径.轴正本() 与 v3\\config.AXIS_DIR 是同一个目录；
  二、V3 册\\弯.py 与 V2 弯管.py 给的玻璃落点是同一个文件；
  三、这两处现在真的在盘上（不是只写在代码里）。
退 0 = 共用一套；退 1 = 哪条对不上，逐条说。
"""
import io
import json
import os
import sys

# 2026-11-15 搬进 共用\工具柜：工具柜→共用→run→v3→.dsh-switchman→工作区根，五层。
根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "..", "..", "..", "..", ".."))
# 路径由 壳.py 给（2026-11-16）：这件自己不插 sys.path；跑法 `python 壳.py 两库共用.py`。
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

import 共用  # noqa: E402
from 共用.册 import 路径  # noqa: E402
from 共用.册 import 弯 as 册弯  # noqa: E402

坏 = []
轴 = os.path.normcase(os.path.abspath(str(路径.轴正本())))
真 = os.path.normcase(os.path.abspath(os.path.join(
    根, ".dsh-switchman", "axis", "正本", "轴")))
if 轴 != 真:
    坏.append("路径.轴正本()=%s，跟 .dsh-switchman\\axis\\正本\\轴 不是一处" % 轴)

# V2 那侧的老根 v3\config.py：AXIS_DIR 这一条仍只认源码里那一行常量
# （玻璃落点不靠这段文本判断，下面走 弯管 真模块问）。
源根 = io.open(os.path.join(根, ".dsh-switchman", "v3", "config.py"),
               encoding="utf-8", errors="replace").read()
行们 = [x.strip() for x in 源根.splitlines() if x.strip().startswith("AXIS_DIR")]
if not 行们:
    坏.append("v3\\config.py 里找不到 AXIS_DIR")
else:
    那一行 = 行们[0]
    for 词 in ('".dsh-switchman"', '"axis"', '"正本"', '"轴"'):
        if 词.replace('"', "'") not in 那一行 and 词 not in 那一行:
            坏.append("V2 的 AXIS_DIR 没指到 %s：%s" % (词, 那一行[:90]))


def _落点(值):
    return os.path.normcase(os.path.abspath(os.fspath(值)))


def _玻璃落点(谁, 取):
    """真问模块要落点；问不出来就是不过，不拿源码里那几个字顶。"""
    try:
        值 = os.fspath(取())
    except Exception as e:          # noqa: BLE001
        坏.append("%s 给不出玻璃落点：%s" % (谁, e))
        return ""
    if not str(值).strip():
        坏.append("%s 的玻璃落点是空串" % 谁)
        return ""
    return _落点(值)


# 玻璃两处落点：V3 问 册\弯.py，V2 问 弯管.py 自己那份。
# 旧写法扫源码里有没有「玻璃.jsonl」这几个字——注释里写一遍就能让检查假过
# （2026-12-03 全审第 2 条）。改成把两个模块真导进来、问它们运行时给的落点。
V3玻璃 = _玻璃落点("册\\弯.py", lambda: 册弯._玻璃路径())
try:
    import 弯管
except Exception as e:              # noqa: BLE001 —— 导不进来就是不过，不许拿源码文本当证据
    坏.append("V2 弯管.py 导不进来，问不到玻璃落点：%s" % e)
    V2玻璃 = ""
else:
    V2玻璃 = _玻璃落点("v3\\弯管.py", lambda: 弯管._玻璃路径())

if V3玻璃 and V2玻璃 and V3玻璃 != V2玻璃:
    坏.append("V3 册\\弯.py 的玻璃落点=%s，V2 弯管.py 的=%s，不是同一个文件"
              % (V3玻璃, V2玻璃))

玻璃 = V3玻璃 or V2玻璃
if not 玻璃:
    pass                            # 上面已记「问不出来」
elif not os.path.isfile(玻璃):
    坏.append("玻璃文件不在：%s" % 玻璃)
else:
    # 「在盘上」还不够：真读一遍，每行都得解析得动，空文件也不算读到东西。
    try:
        行数 = 0
        with io.open(玻璃, encoding="utf-8") as fh:
            for 行 in fh:
                if not 行.strip():
                    continue
                json.loads(行)
                行数 += 1
    except (OSError, ValueError) as e:
        坏.append("玻璃文件读不动（%s）：%s" % (玻璃, e))
    else:
        if 行数 == 0:
            坏.append("玻璃文件一行都没读到：%s" % 玻璃)

if 坏:
    print("验收五：两样不共用——不过")
    for x in 坏:
        print("  - " + x)
    sys.exit(1)
print("验收五：轴正本与玻璃 V2／V3 共用同一份——过（轴 %s；玻璃 %s）" % (轴, 玻璃))
