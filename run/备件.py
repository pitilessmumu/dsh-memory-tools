# -*- coding: utf-8 -*-
"""备件：把「轴 / 正本账 / 记忆册 / 程序」四类打一份，三处各存一份。

木木 2026-11-11 06:04 定：
外面那份（E:\\1home\\backups）停在 11-06，之后没抄过去；备份和正本同一个盘，盘一坏两边一起没。
所以要三类（轴 / 正本 / 记忆）＋ V3 那套程序，往三处各存一份：
  1. 工作区 .dsh-switchman\\backups\\备件\\<戳>\\
  2. 外面 E:\\1home\\backups\\二夏-备件\\<戳>\\
  3. V3 工地 sandbox-v3\\备件\\<戳>\\（他 06:05 点的：工地里也留一份）

只抄这几类，不抄原文大目录（记忆\\2026-*）、不抄那一万多个零碎 .bak。

用法：--存 | --列 | --核（三处齐不齐）| --试
"""
import io
import os
import shutil
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SW = os.path.join(WS, ".dsh-switchman")
戳格式 = "%Y%m%d-%H%M%S"

# 四类：(标签, 源目录, 收不收, 子目录要不要递归)
组 = [
    ("轴", os.path.join(SW, "axis"), lambda n: True, True),
    ("账", os.path.join(SW, "state"), lambda n: n.endswith(".json") or n.endswith(".jsonl"), False),
    ("记忆", os.path.join(WS, "记忆"), lambda n: n.endswith(".md"), False),
    ("程序", os.path.join(SW, "v3"), lambda n: n.endswith(".py"), False),
    ("程序-run", os.path.join(SW, "run"), lambda n: n.endswith(".py") and os.sep + "重审" not in n, False),
]


def 目标们():
    return [
        os.path.join(SW, "backups", "备件"),
        os.path.join("E:" + os.sep, "大肥鱼之家", "backups", "二夏-备件"),
        os.path.join(SW, "sandbox-v3", "备件"),
    ]


def 戳():
    import datetime
    return datetime.datetime.now().strftime(戳格式)


def 存(戳=None, 目标=None, 源=WS):
    """打一份备件；返回 (戳, 抄了几个, 去了几处, 没去成的处)。"""
    戳 = 戳 or globals()["戳"]()
    sw = os.path.join(源, ".dsh-switchman")
    到 = 目标 if 目标 is not None else 目标们()
    件 = []
    for 标签, 路径, 收, 递归 in [
        ("轴", os.path.join(sw, "axis"), lambda n: True, True),
        ("账", os.path.join(sw, "state"), lambda n: n.endswith(".json") or n.endswith(".jsonl"), False),
        ("记忆", os.path.join(源, "记忆"), lambda n: n.endswith(".md"), False),
        # 2026-11-15 08:22：程序那两类改成递归。11-11 定这条时 v3 的 .py 都摊在顶层，
        # 现在全挪进了 v3\run\模块\ 和 v3\run\共用\册\，只抄顶层等于只存了个壳
        # （11-11 那份 1014 个文件，今天照老写法只剩 269 个）。
        # 子目录名会拼进标签（程序/v3/run/模块/写轴），三处目录里按原树摊开。
        ("程序", os.path.join(sw, "v3"), lambda n: n.endswith(".py"), True),
        ("程序-run", os.path.join(sw, "run"), lambda n: n.endswith(".py"), True),
    ]:
        if not os.path.isdir(路径):
            continue
        for 名 in sorted(os.listdir(路径)):
            p = os.path.join(路径, 名)
            if 递归 and os.path.isdir(p):
                for 根, _子们, 文件们 in os.walk(p):
                    for 子 in sorted(文件们):
                        if 收(子):
                            件.append((标签 + "/" + os.path.relpath(根, 路径).replace(os.sep, "/"),
                                       子, os.path.join(根, 子)))
            elif os.path.isfile(p) and 收(p):
                件.append((标签, 名, p))
    去成, 没去成 = [], []
    for d in 到:
        try:
            for 标签, 名, q in 件:
                t = os.path.join(d, 戳, 标签, 名)
                os.makedirs(os.path.dirname(t), exist_ok=True)
                shutil.copyfile(q, t)
            去成.append(d)
        except OSError as e:
            没去成.append("%s（%s）" % (d, e))
    return 戳, len(件), 去成, 没去成


def 核(戳=None):
    """三处都得有同一份、件数一样。退 0 才绿，量不出来退 2。"""
    到 = 目标们()
    if 戳 is None:
        有们 = [sorted(os.listdir(d)) for d in 到 if os.path.isdir(d)]
        if not 有们:
            print("核不出：三处一份备件都没有")
            return 2
        戳 = sorted(set.intersection(*[set(x) for x in 有们]))[-1] if all(有们) else None
        if not 戳:
            每处 = ["%s:%d" % (d, len(os.listdir(d))) for d in 到 if os.path.isdir(d)]
            print("三处对不上同一份：" + "；".join(每处))
            return 1
    数 = []
    for d in 到:
        p = os.path.join(d, 戳)
        if not os.path.isdir(p):
            数.append((d, None))
            continue
        n = sum(len(fs) for _r, _ds, fs in os.walk(p))
        数.append((d, n))
    缺 = [d for d, n in 数 if n is None]
    ns = [n for d, n in 数 if n is not None]
    if 缺:
        print("缺：%s" % "、".join(缺))
        return 1
    if len(set(ns)) != 1:
        print("三处件数不一样：%s" % "；".join("%s=%d" % (os.path.basename(os.path.dirname(d)), n) for d, n in 数))
        return 1
    print("齐：%s 三处各 %d 个文件" % (戳, ns[0]))
    return 0


def 列():
    for d in 目标们():
        if not os.path.isdir(d):
            print("%-58s 没有" % d)
            continue
        们 = sorted(os.listdir(d))
        print("%-58s %d 份，最新 %s" % (d, len(们), 们[-1] if 们 else "-"))


def 试():
    import tempfile
    对 = 错 = 0

    def 断(名, 条件, 详=""):
        nonlocal 对, 错
        if 条件:
            对 += 1
            print("  过  " + 名)
        else:
            错 += 1
            print("  不过 " + 名 + ("  <- " + 详 if 详 else ""))

    tmp = tempfile.mkdtemp(prefix="备件-")
    try:
        源 = os.path.join(tmp, "ws")
        sw = os.path.join(源, ".dsh-switchman")
        for d in ("axis/正本/轴", "state", "v3", "run"):
            os.makedirs(os.path.join(sw, d), exist_ok=True)
        os.makedirs(os.path.join(源, "记忆"), exist_ok=True)
        io.open(os.path.join(sw, "axis", "玻璃.jsonl"), "w", encoding="utf-8").write("{}\n")
        io.open(os.path.join(sw, "axis", "正本", "轴", "2026-11-11.md"), "w", encoding="utf-8").write("轴\n")
        io.open(os.path.join(sw, "state", "点头页.json"), "w", encoding="utf-8").write("{}\n")
        io.open(os.path.join(sw, "state", "不要我.txt"), "w", encoding="utf-8").write("x")
        io.open(os.path.join(sw, "v3", "弯管.py"), "w", encoding="utf-8").write("x=1\n")
        io.open(os.path.join(sw, "run", "备件.py"), "w", encoding="utf-8").write("x=1\n")
        io.open(os.path.join(源, "记忆", "常设.md"), "w", encoding="utf-8").write("x\n")
        os.makedirs(os.path.join(源, "记忆", "2026-11-11", "05.21-05.45"), exist_ok=True)
        io.open(os.path.join(源, "记忆", "2026-11-11", "05.21-05.45", "对话.md"), "w", encoding="utf-8").write("x\n")
        到 = [os.path.join(tmp, "backups")]
        t, n, 去成, 没去成 = 存("20261111-999999", 到, 源)
        断("抄了 6 件", n == 6, "实际 %d" % n)
        断("去成了", len(去成) == 1 and not 没去成)
        断("轴按子目录收", os.path.isfile(os.path.join(到[0], t, "轴", "正本", "轴", "2026-11-11.md")))
        断("账只收 json", os.path.isfile(os.path.join(到[0], t, "账", "点头页.json"))
           and not os.path.exists(os.path.join(到[0], t, "账", "不要我.txt")))
        断("记忆不抄原文大目录", not os.path.exists(os.path.join(到[0], t, "记忆", "2026-11-11")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d 过 / %d 不过" % (对, 错))
    return 0 if 错 == 0 else 1


def main(argv):
    if "--试" in argv:
        return 试()
    if "--列" in argv:
        列()
        return 0
    if "--核" in argv:
        return 核()
    if "--存" in argv or not argv:
        t, n, 去成, 没去成 = 存()
        print("备件 %s：%d 个文件，去了 %d 处" % (t, n, len(去成)))
        for d in 去成:
            print("  " + d)
        for d in 没去成:
            print("  没去成 " + d)
        return 0 if not 没去成 else 1
    print("用法：--存 | --列 | --核 | --试")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
