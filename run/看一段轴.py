# -*- coding: utf-8 -*-
r"""门：给一天一个段号，只翻出轴里那一条（连它下面的小条一起）。

用法：看一段轴.py <天> <段号> [--只打印]
天＝2026-11-02，段号＝M。没窗口时（命令行）默认打印，双击（pythonw）就弹窗。
只读：只读 记忆\轴\<天>.md 那一份视图，不写任何东西。
"""
import io
import os
import re
import sys

记忆根 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "记忆")
记忆根 = os.path.normpath(记忆根)


def 报错(话):
    try:
        if sys.stderr is not None:
            print("看一段轴：" + 话, file=sys.stderr, flush=True)
    except Exception:
        pass
    raise SystemExit(2)


def 读块(天, 号):
    """回 (行们, 说明)。行们是这一段在轴文件里的原文行，说明是给人看的上下文。"""
    路 = os.path.join(记忆根, "轴", 天 + ".md")
    if not os.path.exists(路):
        return None, None, "轴文件不在：" + 路
    行们 = io.open(路, encoding="utf-8").read().splitlines()
    头 = re.compile(r"^-\s*" + re.escape(号) + r"(?![0-9A-Za-z])")
    起 = None
    for i, 行 in enumerate(行们):
        if 头.match(行):
            起 = i
            break
    if 起 is None:
        return None, None, "这一天的轴里没有 %s 这一条" % 号
    块 = [行们[起]]
    末 = 起
    for j in range(起 + 1, len(行们)):
        行 = 行们[j]
        if 行.startswith("- ") or 行.startswith("#"):
            break
        块.append(行)
        末 = j
    上 = 行们[起 - 1] if 起 > 0 else ""
    return 块, (起, 末, 上), ""


def 拆行(块):
    """把一条轴拆成给人看的小块：段头、做了什么、聊了什么、小类。"""
    出 = []
    首 = 块[0]
    正 = 首[2:] if 首.startswith("- ") else 首
    # 段号后面可能紧跟「做了什么：」
    m = re.match(r"^(\S+)\s*(.*)$", 正)
    号 = m.group(1) if m else ""
    余 = m.group(2) if m else 正
    出.append(("h1", 号))
    for 行 in [余] + 块[1:]:
        文 = 行.strip()
        if not 文:
            continue
        if 文.startswith("·"):
            出.append(("h3", 文))
            continue
        for 段 in re.split(r"[｜|]", 文):
            段 = 段.strip()
            if not 段:
                continue
            if 段.startswith("做了什么") or 段.startswith("聊了什么"):
                出.append(("h2", 段[:5]))
                出.append(("note", 段[5:].lstrip("：: ")))
            else:
                出.append(("note", 段))
    return 出


def 弹窗(行们, 标题):
    import tkinter as tk

    根窗 = tk.Tk()
    根窗.title(标题)
    根窗.geometry("900x680")
    框 = tk.Text(根窗, wrap="word", font=("Microsoft YaHei UI", 10),
                padx=14, pady=12, spacing1=2, spacing3=6, bg="#fbfbfb")
    滚 = tk.Scrollbar(根窗, command=框.yview)
    框.configure(yscrollcommand=滚.set)
    滚.pack(side="right", fill="y")
    框.pack(side="left", fill="both", expand=True)
    框.tag_configure("h1", font=("Microsoft YaHei UI", 20, "bold"), spacing3=12)
    框.tag_configure("h2", font=("Microsoft YaHei UI", 12, "bold"),
                    foreground="#1a4d8f", spacing1=16, spacing3=6)
    框.tag_configure("h3", font=("Microsoft YaHei UI", 10, "bold"),
                    foreground="#2f6b3a", spacing1=10, spacing3=2)
    框.tag_configure("note", spacing3=4)
    for 类, 文 in 行们:
        框.insert("end", 文 + "\n", 类)
    框.configure(state="disabled")
    根窗.mainloop()


def 主(参数):
    只打印 = "--只打印" in 参数
    位置 = [a for a in 参数 if not a.startswith("--")]
    if len(位置) < 2:
        报错("用法：看一段轴.py <天> <段号> [小类关键词] [--只打印]")
    天, 号 = 位置[0].strip(), 位置[1].strip()
    小类 = 位置[2].strip() if len(位置) >= 3 else ""
    块, 位, 说明 = 读块(天, 号)
    if 块 is None:
        报错(说明)
    if not 块:
        报错(说明 or "空轴")
    if 小类:
        全 = " ".join(块)
        句 = [x.strip() for x in re.split(r"[；;]", 全) if 小类 in x]
        if not 句:
            报错("这一段里没有跟「%s」对得上的话" % 小类)
        是 = re.match(r"^-\s*(\S+)\s*([0-9:.\-]+)\s*(?:\[([^\]]*)\])?", 块[0])
        头 = ("- %s %s [%s]" % (是.group(1), 是.group(2), 是.group(3) or "")
              if 是 else 块[0])
        块 = [头] + ["　" + x for x in 句]
    else:
        # 不点名小类就把小条折起来，只留头一行和它的第一句
        for i in range(1, len(块)):
            if 块[i].strip().startswith("·"):
                块 = 块[:i]
                break
    标题 = "%s · 在 %s 的轴里" % (号, 天)
    if 小类:
        标题 = "%s · %s" % (小类, 标题)
    文们 = 拆行(块)
    # 命令行（有 stdout）直接打印；pythonw 双击没有 stdout，只能开窗。
    if 只打印 or sys.stdout is not None:
        print(标题)
        for _, 文 in 文们:
            print(文)
        return
    弹窗(文们, 标题)


if __name__ == "__main__":
    主(sys.argv[1:])
