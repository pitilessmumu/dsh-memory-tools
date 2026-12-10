# -*- coding: utf-8 -*-
"""轮次表（门）：只收参数、说人话、给退码；实现全在 ``run\\模块\\轮次表``，判据在 ``册\\轮次``。

口径（木木 2026-11-10 22:27／22:28 定，跟 V2 一件不差）：一轮＝他问＋我答；他连着问两句算
同一轮；不抄原话、不看原文和思考页。数出来的「第几轮」就是针上那个 ``轮``。

    python 轮次表.py 2026-11-14 08:02-08:37
    python 轮次表.py 2026-11-14 08.02-08.37 --头 30      # 页目录那种写法也认
    python 轮次表.py 2026-11-14                         # 一天里轴上每一段
    python 轮次表.py 2026-11-14 --落                     # 顺手重写 重审\\轮次表-2026-11-14.md

退出码：0 数出来了；1 数不出来（页／轴不在、这一段没有他开口、整天／落表里有一段没数出来）；2 参数不对。
只读：轴、柜、页一个字不写；产物只有 重审\\轮次表-<天>.md（给了 --落 才写）。
"""
import sys

try:
    from 模块 import 轮次表 as 件
except ImportError as e:                     # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("轮次表：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 —— 老 python 或已换流，都不该连累这张表
    pass

用法 = ("用法：轮次表.py <天> [<段>] [--头 N] [--落]\n"
       "  例：轮次表.py 2026-11-14 08:02-08:37\n"
       "      轮次表.py 2026-11-14             # 一天里轴上每一段\n"
       "      轮次表.py 2026-11-14 --落        # 重写 重审\\轮次表-2026-11-14.md")


def _拆参(argv):
    """命令行拆成（天, 段, 头, 落）——别把多层 if 塞进命令行。"""
    天, 段, 头, 落 = "", "", 件.裁默认, False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--落":
            落 = True
            i += 1
            continue
        if a == "--头":
            if i + 1 >= len(argv):
                raise ValueError("--头 后面要跟个数（取他开口那句多少字）：--头 30")
            try:
                头 = int(argv[i + 1])
            except ValueError:
                raise ValueError("--头 后面要跟个数：收到 %r" % argv[i + 1]) from None
            if 头 < 1:
                raise ValueError("--头 从 1 起：收到 %d" % 头)
            i += 2
            continue
        if a.startswith("-"):
            raise ValueError("不认识的开关：%s" % a)
        if not 天:
            天 = a
        elif not 段:
            段 = a
        else:
            raise ValueError("多给了一样：%s（一段就够，别把一整天都塞进来）" % a)
        i += 1
    if not 天:
        raise ValueError("要说哪一天：轮次表.py 2026-11-14 [08:02-08:37]")
    return 天, 段, 头, 落


def _印一段(果, 头):
    """把一端的数排成人话（V2 那张表的写法：第几轮、他开口的头几十字、我答的头几十字）。"""
    if not 果["成"]:
        print("数不出来：%s" % 果["错"])
        return 1
    含连 = "，连问并进同一轮"
    print("%s %s：%d 轮（只看对话页%s，跟查看器一个口径）"
          % (果["天"], 果["段"], 果["轮数"], 含连))
    if 果["说明"]:
        print("  %s" % 果["说明"])
    if 果["玻璃"].get("说明"):
        print("  %s" % 果["玻璃"]["说明"])
    for r in 果["轮们"]:
        连 = "（连问 %d 次）" % r["连问"] if r["连问"] > 1 else ""
        print("  %2d 轮 [%s]%s 他：%s" % (r["号"], r["问时"], 连, r["头"][:头]))
        print("       [%s] 我：%s" % (r["答时"] or "?", (r["答头"] or "—")[:头]))
    return 0


def _印一天(果, 头):
    """一天：每段一行「几轮」，再逐段展开（--头 只收窄、不展开时就一行一行看）。"""
    if not 果["成"]:
        print("数不出来：%s" % 果["错"])
        return 1
    来源 = "轴上" if 果.get("退轴") else "页里"
    print("%s：%s %d 段" % (果["天"], 来源, len(果["段们"])))
    for 段 in 果["段们"]:
        标 = "" if 段["可当锚"] or 段["轮数"] == 0 else "（轮号先别当锚）"
        print("  %-14s %d 轮%s" % (段["段"], 段["轮数"], 标))
        if 段["轮数"] == 0 and 段["说明"]:
            print("                 %s" % 段["说明"])
        for r in 段["轮们"]:
            连 = "（连问 %d 次）" % r["连问"] if r["连问"] > 1 else ""
            print("    %2d 轮 [%s]%s 他：%s" % (r["号"], r["问时"], 连, r["头"][:头]))
    if 果["问题"]:
        print("数不出来的段：")
        for x in 果["问题"]:
            print("  - %s" % x)
        return 1                     # 有段没数出来 ≠ 整天数出来了
    return 0


def 主(argv):
    try:
        天, 段, 头, 落 = _拆参([str(x) for x in argv])
    except ValueError as e:
        print("轮次表：%s\n%s" % (e, 用法))
        return 2

    落败 = 0
    if 落:
        try:
            表 = 件.落表(天)
        except (ValueError, FileNotFoundError) as e:
            print("轮次表：表没落成（%s）" % e)
            return 1
        if not 表["成"]:
            print("轮次表：表没落成（%s）" % 表["错"])
            return 1
        print("表落好了：%s（%d 段、%d 轮）" % (表["路径"], len(表["段们"]), 表["轮数"]))
        for x in 表["问题"]:
            print("  - %s" % x)
        落败 = 1 if 表["问题"] else 0     # 有段没数出来：表落了也退非零，失败段上面已列
        if 段:
            print("")
        else:
            return 落败
    try:
        if 段:
            return _印一段(件.数(天, 段, 裁=头), 头) or 落败
        if not 落:
            return _印一天(件.数一天(天), 头)
    except (ValueError, FileNotFoundError) as e:
        print("数不出来：%s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
