# coding: utf-8
"""门房（门）：轴最外面那扇大门，手问一段「够不够格算一段、能不能进」。

用法（工作区根下）：
    python .dsh-switchman\\v3\\门房.py --会话 aef2fa70 --起点 06:10 --止点 06:10
    python .dsh-switchman\\v3\\门房.py --会话 aef2fa70 --起点 06:10 --止点 06:10 --来历 子袋
    python .dsh-switchman\\v3\\门房.py --验            # 跑自检

出口码：0 能进 / 1 不能进 / 2 参数不对。人话只输出一行结论。
判据一个字都不在这儿：全在 run\\共用\\册\\门房.py；这扇门只解析参数、说人话、给码。
"""
import argparse
import datetime
import re
import sys

# 2026-11-13 尺三：不 insert sys.path——直接 python 跑时本目录（v3）就是 sys.path[0]，
# 门里 import run 就够了（跟 弯管.py 同一写法）。
from run.共用.册 import 门房 as _门房  # noqa: E402

_时刻 = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$")


def _说(文=""):
    sys.stdout.write(str(文) + "\n")


def _参(argv=None):
    p = argparse.ArgumentParser(prog="门房", description="轴最外面那扇门：这一段够不够格算一段、能不能进。")
    p.add_argument("--会话", default="", help="8 位会话号")
    p.add_argument("--起点", default="", help="HH:MM 或 HH:MM:SS")
    p.add_argument("--止点", default="", help="HH:MM 或 HH:MM:SS；不给按没量到处理")
    p.add_argument("--根", default="", help="工作区根；不给按当前目录")
    p.add_argument("--来历", default="", help="子袋 / 亲手换壳 / 测试壳 / 错换壳 / 真对话 / 不知道")
    p.add_argument("--使用", default="", help="这个会话的使用记录（多少 token，宿主的 ERXIA_USED）；有过就算老壳、不过检测")
    p.add_argument("--天", default="", help="哪一天；不给认今天（今天还没钟就认最近有钟的一天）")
    p.add_argument("--验", action="store_true", help="跑自检")
    return p.parse_args(argv)


def 主(argv=None):
    """跑一趟：回退出码（0 能进 / 1 不能进 / 2 参数不对）。"""
    参 = _参(argv)
    if 参.验:
        from run.模块.门房 import 测试
        return 测试.跑()
    if not 参.会话.strip() or not 参.起点.strip():
        _说("参数不对：--会话 和 --起点 都得给（--验 是跑自检）")
        return 2
    for 名, 值 in (("--起点", 参.起点), ("--止点", 参.止点)):
        if 值 and not _时刻.match(值.strip()):
            _说("参数不对：%s 得写成 HH:MM 或 HH:MM:SS，给的是「%s」" % (名, 值))
            return 2
    根 = 参.根.strip() or None
    day = 参.天.strip() or _门房.最近钟日(根)
    止 = 参.止点.strip() or None
    结论 = _门房.看(day, 参.会话, 参.起点.strip(), 止, 根=根, 来历=参.来历,
                    使用=参.使用.strip() or None)
    _门房.记(结论, day, 参.会话, 参.起点.strip(), 止, 根=根)
    进 = bool(结论.get("进"))
    牌子 = str(结论.get("牌子") or "")
    痕 = str(结论.get("痕") or "")
    块 = ["能进" if 进 else "不能进"]
    if 牌子:
        块.append("牌子：" + 牌子)
    块.append(str(结论.get("理由") or ""))
    if 痕:
        块.append("痕：" + 痕)
    _说("｜".join(块))
    return 0 if 进 else 1


if __name__ == "__main__":
    sys.exit(主())
