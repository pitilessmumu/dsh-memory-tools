# coding: utf-8
"""一次性：把 11:32:58-12:19:29 这一段按轴的正规行格式补上，并在接力顶部补一块模型写的交接。
只动这两处，别的一字不改；跑完可以删。
"""
import io
import os

根 = r"C:\1user\Documents\deepseek-harness\default-workspace"
轴 = os.path.join(根, ".dsh-switchman", "axis-work", "segments", "2026-11-12.md")
接力 = os.path.join(根, "记忆", "接力.md")

轴行 = (
    "- M 11:32:58-12:19:29 [aef2fa70] 做了什么：按木木的话把 V3 重排成「一个根 + 一间一间模块」——"
    "`v3\\run` 下只剩 `main\\main.py`、`共用\\`、`模块\\`；已接进三间模块（欠答、摘原话、日审），"
    "各自单模块测试 0 条失败，main 能认关键词并调用（「该不该做日审」→还不用审；「还有哪些话没答」→干净）。"
    "同时把 V2 调用关系表按 WB 11:41 口径重算（真边 244→45、宿主真入口 9→8、F′ 10→1），"
    "v3 根 47 件误挪进「旧」后整包还原（`日审自测.py`、`inject.py` 是插件正在用的），根上加了 README 指路。"
    "｜聊了什么：木木 11:46 到 12:16 把结构说死——一个根、往上只能走 main、旁边不许再挂一棵树；"
    "模块化＝把功能打包出去、在主程序里写一行调用，模块只 return 不 print，间接调用不算数，一次性工具不许进主程序；"
    "他要的是「门面里填肉」，不是再动门面。"
    "｜停在哪：核页、切页两颗子代理还在跑（核页测试已绿、切页测试挂着一条窗口报错）；"
    "main 的 `_模块表` 还差 写轴/切页/核页/注入 四行；宿主 8 条真入口一条都还没改指 main。"
    "｜用量：~195k tokens"
)

接块 = """## 压缩交接 — 2026-11-12 12:16（session aef2fa70）

- 上一轮干了什么：把 V3 收成「一个根 + 一间一间模块」，`v3\\run` 下只剩 main、共用、模块；欠答、摘原话、日审三间已由 main 亲手调通，测试全绿；V2 调用关系按 WB 口径重算（真边 45、宿主真入口 8）。
- 哪儿没做完、卡在哪：核页、切页两间刚落到盘上，核页测试已绿、切页测试还挂着一条（`段起点 11-12 10:20:00 以后这个会话里没有记录`），main 的模块表还差四行没加，宿主那 8 条真入口一条没改。
- 接手怎么做：先跑 `.dsh-switchman\\v3\\run\\模块\\核页\\测试.py` 与 `切页\\测试.py`，绿了就把两间加进 `main\\main.py` 的 `_模块表`、`_认问题`、`子命令`，用 `main.py 清单` 和投一句话各验一次；再往 写轴（axis-at-compact.py，1347 行）、注入（inject.py，628 行）搬。

"""

with io.open(轴, encoding="utf-8", newline="") as f:
    文 = f.read()

记号 = "- L 11:32:58-?? [aef2fa70]"
if 记号 not in 文:
    print("轴上没找到那个桩，什么都没改")
else:
    头 = 文[:文.index(记号)]
    with io.open(轴, "w", encoding="utf-8", newline="\n") as f:
        f.write(头.rstrip("\n") + "\n" + 轴行 + "\n")
    print("轴：已把 11:32:58 那一段换成正规行（%d 字节）" % os.path.getsize(轴))

with io.open(接力, encoding="utf-8", newline="") as f:
    接 = f.read()
if "压缩交接 — 2026-11-12 12:16" in 接:
    print("接力：已经有一块了，没重复写")
else:
    with io.open(接力, "w", encoding="utf-8", newline="\n") as f:
        f.write(接块 + 接)
    print("接力：顶部补了一块（现 %d 字节）" % os.path.getsize(接力))
