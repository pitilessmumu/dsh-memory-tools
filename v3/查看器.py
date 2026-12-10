# -*- coding: utf-8 -*-
"""查看器（门）：给它一天、一段、一句锚话，只翻出对话页里的五轮。

功能不在这份里：读页、拼日线、拼轮、找锚、取窗口、玻璃查/跳、渲染、落 md
全在共用的「查看」那一本（``册\\查看.py``）。这里只做三件事：收参数、开窗口、定退出码。

木木 2026-11-10 06:25 的原话就是验收标准：
「你点一下它，然后你能直接进到这个原文里边，而且你只显示它上面两轮以及下面……以及中间这一轮对话」

所以册里只认「对话」那一页，思考页一个字都不碰；一轮＝木木问＋二夏答，连续几问并进同一轮；
锚那一轮、上面两轮、下面两轮，五轮封顶，界外就截断并写明截断。

用法（.lnk 里就是这么填的，四个位置参数按顺序）：
    查看器.py <天> <段> [锚]
天＝2026-11-04，段＝05:29-05:30，锚可以给 3（这一段第 3 轮）、也可以给一句原话，给空串就退回段起点。
另有两个开关：``--md 路径`` 指定落一份 markdown 到哪，``--只打印`` 只往 stdout 吐、不开窗口。

开不开窗口看 stdout：python.exe 跑（stdout 在）就只打印，pythonw.exe 跑（stdout 是 None）
就弹一个只读窗口——双击 .lnk 走的是后一条，所以点开一定有东西看，不会一闪就没。
"""
import sys
import traceback

from run.共用.册 import 查看

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def 说(*段):
    """往 stdout 说话；pythonw 下 stdout 是 None，这里不许炸。"""
    try:
        if sys.stdout is not None:
            print(*段, flush=True)
    except Exception:
        pass


def 报错(话):
    """出错：stdout、stderr 各一句「查看器：…」，然后退 2。前缀和退码只在这一层。"""
    说("查看器：" + 话)
    try:
        if sys.stderr is not None:
            print("查看器：" + 话, file=sys.stderr, flush=True)
    except Exception:
        pass
    raise SystemExit(2)


def 弹窗(行们, 标题):
    """pythonw 下 stdout 没有，五轮只在内存里，必须有窗口才叫「点开能看」。"""
    import tkinter as tk

    根窗 = tk.Tk()
    根窗.title(标题)
    根窗.geometry("980x740")
    框 = tk.Text(根窗, wrap="word", font=("Microsoft YaHei UI", 10),
                 padx=14, pady=12, spacing1=2, spacing3=4, bg="#fbfbfb")
    滚 = tk.Scrollbar(根窗, command=框.yview)
    框.configure(yscrollcommand=滚.set)
    滚.pack(side="right", fill="y")
    框.pack(side="left", fill="both", expand=True)
    框.tag_configure("h1", font=("Microsoft YaHei UI", 16, "bold"), spacing3=10)
    框.tag_configure("h2", font=("Microsoft YaHei UI", 12, "bold"), foreground="#1a4d8f",
                    spacing1=14, spacing3=4)
    框.tag_configure("h3", font=("Microsoft YaHei UI", 10, "bold"), foreground="#2f6b3a",
                    spacing1=8, spacing3=2)
    框.tag_configure("note", foreground="#777777")
    for 类, 文 in 行们:
        框.insert("end", 文 + "\n", 类)
    框.configure(state="disabled")
    根窗.mainloop()


def 主(参数):
    """收参 → 让册算 → 把结果说给人听 → 定退码。"""
    开关 = {"md": None, "只打印": False, "记忆根": None}
    位置 = []
    i = 0
    while i < len(参数):
        a = 参数[i]
        if a == "--md" and i + 1 < len(参数):
            开关["md"] = 参数[i + 1]
            i += 2
        elif a == "--记忆根" and i + 1 < len(参数):
            开关["记忆根"] = 参数[i + 1]
            i += 2
        elif a == "--只打印":
            开关["只打印"] = True
            i += 1
        else:
            位置.append(a)
            i += 1
    if len(位置) < 2:
        报错("用法：查看器.py <天> <段> [锚] [--md 路径] [--只打印]")
    天 = 位置[0].strip()
    段 = 位置[1].strip()
    锚句 = (位置[2].strip() if len(位置) > 2 else "")
    错 = 查看.检参(天, 段)
    if 错:
        报错(错)

    果 = 查看.查(天, 段, 锚句, md=开关["md"], 记忆根=开关["记忆根"])
    if not 果["成"]:
        报错(果["错"])

    落盘 = 果["落盘"]
    if 落盘["路径"] and 落盘["成"]:
        说("已落盘：%s" % 落盘["路径"])
    elif 落盘["路径"]:
        说("落盘失败（%s）：%s" % (落盘["错"], 落盘["路径"]))
    else:
        说("玻璃层只读：这一页不落副本；要留底就加 --md 路径。")
    说(果["文本"])

    # stdout 在＝命令行里跑（实测走这条，五轮就在 stdout）；stdout 是 None＝pythonw 双击，
    # 那才开窗口。--只打印 一律不开窗（这是测试用的路，本来就不开窗）。
    if sys.stdout is None and not 开关["只打印"]:
        try:
            弹窗(果["行们"], "%s %s · %s" % (果["天"], 段, 果["说明"]))
        except Exception:
            查看.记错("窗口没打开：\n" + traceback.format_exc())
            说("窗口没打开" + ("；内容已经落在 %s" % 落盘["路径"]
                              if 落盘["路径"] else "（玻璃只读，没落副本）"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(主(sys.argv[1:]))
    except SystemExit:
        raise
    except BaseException:
        查看.记错("顶层没接住：\n" + traceback.format_exc())
        raise
