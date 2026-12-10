# coding: utf-8
"""排异上轴的命令行门：`--看` 只报不写，`--做` 真落盘。

退码：0 没有该补的／补成了；3 有该补的没补／门拒；1 跑崩；2 用法错（argparse 自己退 2）。
话由模块给，这里只负责打印和带退出码；模块里不 print、不 sys.exit。
"""
import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="排异上轴.py",
        description="排异库里有批、轴上那一段空着，就补一行空段（只写「这段时间没有对话」"
                    "和「排异 N 条，明细在玻璃」，正文不写）；默认只报不写。")
    组 = ap.add_mutually_exclusive_group()
    组.add_argument("--看", action="store_true", help="只报该补哪几行（默认）")
    组.add_argument("--做", action="store_true", help="真补：先备份这一天正本，再走 写正本 落")
    ap.add_argument("--天", default="", metavar="YYYY-MM-DD",
                    help="只处理一天；不给就按排异账里有的天")
    args = ap.parse_args(argv)

    from 模块 import 排异上轴

    if args.做:
        果 = 排异上轴.做(args.天, 真写=True)
    else:
        果 = 排异上轴.看(args.天)
    for 行 in 果.get("话") or []:
        print(行)
    return int(果.get("码") or 0)


if __name__ == "__main__":
    sys.exit(main())
