# -*- coding: utf-8 -*-
"""点头页（门）：只收参数、说人话、给退码；实现全在 ``run\\模块\\点头页``。

搬自 V2 下架区 ``run-已下架-20261114\\点头页.py``，只搬两件：``--生成`` 和 ``--自检``。
``--判`` 不搬：判据真跑那件事归 ``共用\\工具柜\\尺五-通电.py``（它本来就在真跑）。
所以这一间**一条判据都不跑**：``--生成`` 只读尺五留在盘上的结果账
（``state\\尺五\\结果-*.json`` 最新那份），那趟没跑到的就照实写「未跑判据」。

    python 点头页.py --生成     # 落两处页面（inbox\\二夏文档 那份、工作区根那份，同一份）
    python 点头页.py --自检     # 内置断言：号／形状／页面写得出（不跑判据）
    python 点头页.py --help     # 这份说明

退出码：0 成了；1 没成（自检不过／页面写不出来／两处对不上）；2 参数不对。
"""
import os
import sys

try:
    from 模块 import 点头页 as 件
except ImportError as e:                      # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("点头页：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 —— 老 python 或已换流，都不该连累这一页
    pass

try:
    from 共用.册 import 路径
except ImportError:                           # 路径册是跑的必需品；缺了就说清，不猜
    路径 = None

用法 = """用法：点头页.py --生成 / --自检 / --help
  --生成   读 state\\点头页.json，重写两处页面（inbox\\二夏文档 那份 与 工作区根那份，同一份）
  --自检   内置断言：号唯一、缺号都在注销表、判据形状合法、页面写得出（一条判据都不跑）
  --help   这份说明

判据真跑不在这儿：那是 共用\\工具柜\\尺五-通电.py 的事，--生成 只念它留在盘上的结果账。
退出码：0 成了；1 没成；2 参数不对。"""


def _相对(路):
    """打印用的短路径：能相对工作区根就相对，不能就照原样。"""
    if not 路径:
        return 路
    try:
        return os.path.relpath(路, os.fspath(路径.根()))
    except (ValueError, OSError):
        return 路


def _印生成():
    """--生成：先说汇总，再说尺五的账是哪天的，最后贴输出路径和 sha256。"""
    果 = 件.生成()
    if not 果["成"]:
        print("生成没成：")
        for x in 果["错"]:
            print("  - " + x)
        return 1

    print(件.汇总行(果["共"], 果["表"]))
    账 = 果["账"]
    if 账.get("有"):
        四把 = ("前四把退 %s" % 账.get("四把退码")) if 账.get("四把退码") is not None else "前四把没记"
        print("判据结论的来源：尺五 %s 那一趟（%s，%s）——这一页一条判据都没跑"
              % (账.get("时间") or "?", 账.get("文件") or "?", 四把))
    else:
        print("判据结论的来源：没有——%s" % (账.get("错") or "尺五没有结果账"))
        print("              有判据的那几条一律写「未跑判据」：没验过，不当落地")

    未跑 = [str(条.get("号")) for 条, 结论, _ in 果["表"] if 结论 == "未跑判据"]
    if 未跑:
        print("未跑判据 %d 条：%s（尺五那趟没验到，别当它们落地了）"
              % (len(未跑), "、".join(未跑)))

    print("投出 %d 处：" % len(果["路"]))
    for p in 果["路"]:
        print("  " + _相对(p))
    print("  字节 %d · sha256 %s" % (果["字节"], 果["sha256"]))
    return 0


def _印自检():
    """--自检：过了就一行结论，不过就逐条列出来；注销表的后半份在不在也照实说。"""
    果 = 件.自检()
    if not 果["成"]:
        print("自检不通过：")
        for x in 果["错"]:
            print("  - " + x)
        return 1

    分 = 果["分型"]
    print("自检通过：%d 条，最长号 %d（缺的号都在注销表里），判据 %d 条"
          "（文件在 %d / 文本命中 %d / 命令 %d），待你点头 %d 条，你已点头 %d 条，"
          "过期 %d 条，未接判据 %d 条"
          % (果["条目数"], 果["最长号"], 果["判据数"],
             分.get("文件在", 0), 分.get("文本命中", 0), 分.get("命令", 0),
             果["待点头"], 果["已点头"], 果["过期"], 果["未接"]))
    废 = 果["作废"] or {}
    if 废.get("在"):
        print("注销表：写死 %d 个 ∪ state\\点头页-作废.json %d 个（那份在，真读了）"
              % (len(件.写死注销号), 废.get("条", 0)))
    else:
        print("注销表：只有写死那 %d 个——state\\点头页-作废.json 不在，没替它造一份"
              % len(件.写死注销号))
    print("临时页：%s（自检渲染的那份，只落 tmp，不往 inbox 塞）" % _相对(果["临时"]))
    return 0


def 主(argv):
    """一句话派活：认识的给退码，不认识的说清用法。"""
    参数 = [str(x) for x in argv]
    if not 参数:
        print(用法)
        return 2
    动作 = 参数[0]
    if 动作 in ("--help", "-h", "help"):
        print(用法)
        return 0
    if 动作 == "--生成":
        if len(参数) > 1:
            print("不认识的参数：%s（--生成 不收别的）\n%s" % (" ".join(参数[1:]), 用法))
            return 2
        return _印生成()
    if 动作 == "--自检":
        if len(参数) > 1:
            print("不认识的参数：%s（--自检 不收别的）\n%s" % (" ".join(参数[1:]), 用法))
            return 2
        return _印自检()
    print("不认识的参数：%s\n%s" % (动作, 用法))
    return 2


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
