# coding: utf-8
"""按戳整平的命令行门：`--看` 只报不写，`--做` 真落盘。

退码：0 干净／写成；3 有要收的或拒跑；1 跑崩；2 用法错（argparse 自己退 2）。
话由模块给，这里只负责打印和带退出码；模块里不 print、不 sys.exit。
"""
import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="整平.py",
        description="按戳整平：同段多份按落盘戳顶掉旧的，止不是钟上的拍就收回去；"
                    "默认只报不写。")
    组 = ap.add_mutually_exclusive_group()
    组.add_argument("--看", action="store_true", help="只报不写（默认）")
    组.add_argument("--做", action="store_true", help="真写：先备份，再改键、落正本、校验")
    ap.add_argument("--改键", action="store_true",
                    help="显式走改键路（等于承认在改身份证；默认只收零针段，有针段跳过）")
    ap.add_argument("--天", default="", metavar="YYYY-MM-DD",
                    help="只处理一天；不给就全库")
    args = ap.parse_args(argv)

    from 模块 import 整平

    if args.做:
        果 = 整平.做(args.天, 真写=True, 改键=args.改键)
    else:
        果 = 整平.看(args.天, 改键=args.改键)
    for 行 in 果.get("话") or []:
        print(行)
    return int(果.get("码") or 0)


if __name__ == "__main__":
    sys.exit(main())
