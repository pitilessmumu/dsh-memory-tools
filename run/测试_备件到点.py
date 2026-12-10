# coding: utf-8
"""主入口 `_备件到点()` 的专项测试：三处备份目标逐处核对，缺哪处补哪处。

守的是外审第 1 步第 1 条（`main.py` 的循环原来在第一处命中就 return）：
  一、只有一处有当天副本时，备件模块只被叫去补缺的那两处，并且沿用已有那处的戳；
  二、三处都有当天副本时，一句不多说，也不调 存()；
  三、三处都没有当天副本时，一次补齐三处、用新戳。

数据全造在 tempfile.mkdtemp 里；备件模块用替身，真备件、真备份目录一个字节不碰。
"""
import importlib.util
import os
import shutil
import tempfile

开关 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # …\.dsh-switchman


def _载主程序():
    spec = importlib.util.spec_from_file_location(
        "备件测试主程序", os.path.join(开关, "v3", "run", "main", "main.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


main = _载主程序()
过 = [0]
错 = []


def 核(名, 得, 应):
    if 得 == 应:
        过[0] += 1
    else:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 应))


def 写(路, 文):
    os.makedirs(os.path.dirname(路), exist_ok=True)
    with open(路, "w", encoding="utf-8", newline="\n") as f:
        f.write(文)


class 替身备件:
    """只记调用、不抄文件：存() 回一个像样子的四元组，目标就是传进来的那几处。"""

    def __init__(self, 目标们):
        self._目标 = list(目标们)
        self.调用 = []

    def 目标们(self):
        return list(self._目标)

    def 存(self, 戳=None, 目标=None, 源=None):
        戳 = 戳 or "20261201-999999"
        目标 = list(self._目标 if 目标 is None else 目标)
        self.调用.append((戳, 目标))
        return 戳, 7, 目标, []


底 = tempfile.mkdtemp(prefix="备件到点-")
try:
    # 一、只有第一处有当天副本：补缺的两处，沿用第一处的戳，第一处不重写
    三处 = [os.path.join(底, x) for x in ("工作区", "E盘", "工地")]
    已有戳 = "20261201-000341"
    哨兵 = os.path.join(三处[0], 已有戳, "轴.jsonl")
    写(哨兵, "本来就在，不许重写\n")
    哨兵mtime = os.path.getmtime(哨兵)
    件 = 替身备件(三处)
    话 = main._备件到点(件=件, 今天="20261201")
    核("只剩一处-只补缺的两处", 件.调用, [(已有戳, [三处[1], 三处[2]])])
    核("只剩一处-已有那处不进补写名单", 三处[0] in 件.调用[0][1], False)
    核("只剩一处-沿用已有戳", 件.调用[0][0], 已有戳)
    核("只剩一处-话里报去了 2 处", "去了 2 处" in 话, True)
    核("只剩一处-原有副本没被重写", open(哨兵, encoding="utf-8").read(), "本来就在，不许重写\n")
    核("只剩一处-原有副本 mtime 没动", os.path.getmtime(哨兵), 哨兵mtime)

    # 二、三处都有当天副本：一句话都不多说，存() 一次都不调
    件 = 替身备件(三处)
    for d in 三处[1:]:
        os.makedirs(os.path.join(d, 已有戳), exist_ok=True)
    核("三处都有-不说话", main._备件到点(件=件, 今天="20261201"), "")
    核("三处都有-不调存", 件.调用, [])

    # 三、三处都没有当天副本：一次补齐三处，戳由备件模块给
    件 = 替身备件(三处)
    话 = main._备件到点(件=件, 今天="20261202")
    核("三处都缺-补三处", 件.调用, [("20261201-999999", 三处)])
    核("三处都缺-话里报去了 3 处", "去了 3 处" in 话, True)
finally:
    shutil.rmtree(底, ignore_errors=True)

print("\n合计 过 %d 败 %d" % (过[0], len(错)))
for x in 错:
    print("  -", x)
raise SystemExit(1 if 错 else 0)
