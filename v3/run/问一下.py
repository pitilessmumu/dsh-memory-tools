# -*- coding: utf-8 -*-
# DECISION: 弹窗只给批准/拒绝两个按钮、不自己关（不许「没人点就按拒绝」），压缩链里绝不调用它 | when: 2026-11-09 | cause: 木木 03:11 定、03:13 改掉超时默认；02:49 点过无人值守会挂死，替他拒等于替他做决定
"""备选弹窗：DSH 问题卡拉不起来的时候，用它顶上（木木 2026-11-09 03:11 定）。

平时不启用。只有一种场合用：我要向木木要一次批，而 DSH 的问题卡拉不起来
（没有 answerer、卡发不出去、会话已经断开）。这时候才起这个小窗。

两条硬规矩：
  · 窗上只有两个按钮：批准、拒绝。不摆第三个，不摆「稍后再说」。
  · **不自己关**（2026-11-09 03:13 木木改的：不许「120 秒没人点就按拒绝」——
    他没答之前替他做决定，等于替他拒了）。窗一直顶在最上面等他点，
    只在超时参数被显式给成正数时才自动关，那也不是默认。
  · 压缩链里绝不调用它：无人值守时会挂死（02:49 木木点过这一条），只在我人在的时候手动起。

退出码：0 = 批准；1 = 拒绝；2 = 没弹起来（一律当拒绝，但报得不一样）。没点就一直等。
"""

import argparse
import sys

TITLE = "轴写入申请"
BODY = "（没有正文）"


def _ask_ui(title, body, timeout_sec):
    """起一个小窗，返回 ("批准"|"拒绝"|"没弹起来", 说明)。"""
    try:
        import tkinter as tk
    except Exception as exc:  # noqa: BLE001
        return "没弹起来", "这台机器上没有 tkinter：%s" % exc

    try:
        root = tk.Tk()
    except Exception as exc:  # noqa: BLE001 —— 没有桌面会话时 Tcl 会抛
        return "没弹起来", "起不了窗（大概没有桌面会话）：%s" % exc

    answer = {"v": "拒绝", "why": "窗口被关掉了（算拒绝）"}
    root.title(title)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    try:
        root.geometry("+%d+%d" % (320, 240))
    except Exception:  # noqa: BLE001
        pass

    frame = tk.Frame(root, padx=18, pady=14)
    frame.pack(fill="both", expand=True)

    tk.Label(frame, text=body, justify="left", anchor="w", wraplength=560,
             font=("Microsoft YaHei UI", 11)).pack(fill="both", expand=True)

    row = tk.Frame(frame)
    row.pack(fill="x", pady=(14, 0))

    def yes():
        answer["v"], answer["why"] = "批准", "点了批准"
        root.destroy()

    def no():
        answer["v"], answer["why"] = "拒绝", "点了拒绝"
        root.destroy()

    tk.Button(row, text="批准", width=10, command=yes,
              font=("Microsoft YaHei UI", 11)).pack(side="left", expand=True)
    tk.Button(row, text="拒绝", width=10, command=no,
              font=("Microsoft YaHei UI", 11)).pack(side="right", expand=True)

    def keep_on_top():
        """一直顶在最上面：每 800 毫秒抬一次，别被别的窗口盖住、
        也别让他压根没看见。"""
        try:
            if root.winfo_exists():
                root.lift()
                root.attributes("-topmost", True)
                root.after(800, keep_on_top)
        except Exception:  # noqa: BLE001 —— 窗已经关了就别再烦
            pass

    tip = tk.Label(frame, text="", fg="#666", font=("Microsoft YaHei UI", 9))
    tip.pack(fill="x", pady=(8, 0))

    if timeout_sec > 0:
        deadline = [int(root.tk.call("clock", "milliseconds")) + int(timeout_sec) * 1000]

        def tick():
            left = int(deadline[0] - root.tk.call("clock", "milliseconds"))
            if left <= 0:
                answer["v"], answer["why"] = "拒绝", "超时没人点，按拒绝算"
                root.destroy()
                return
            tip.config(text="%d 秒没人点就关（这一版不默认开）" % (left // 1000))
            root.after(500, tick)

        root.after(0, tick)

    root.after(0, keep_on_top)
    root.protocol("WM_DELETE_WINDOW", no)
    try:
        root.focus_force()
        root.lift()
    except Exception:  # noqa: BLE001
        pass
    root.mainloop()
    return answer["v"], answer["why"]


def main(argv):
    ap = argparse.ArgumentParser(description="备选弹窗：DSH 问题卡拉不起来时用")
    ap.add_argument("--标题", dest="title", default=TITLE)
    ap.add_argument("--正文", dest="body", default="")
    ap.add_argument("--超时", dest="timeout", type=int, default=0,
                    help="0（默认）= 一直等他点；正数才自动关，且算拒绝")
    a = ap.parse_args(argv)

    body = a.body.strip() or BODY
    verdict, why = _ask_ui(a.title, body, a.timeout)
    print("%s（%s）" % (verdict, why))
    if verdict == "批准":
        return 0
    if verdict == "拒绝":
        return 1
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
