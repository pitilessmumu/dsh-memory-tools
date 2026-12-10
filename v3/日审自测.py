# -*- coding: utf-8 -*-
"""日审自测的退码壳：逻辑全在 ``run\\模块\\日审`` 里，这一层只做 print + sys.exit。

为什么这一层不能并进屋里：册只 return、模块也只 return，「打印 + 退码」必须有人定
（2026-11-14 归拢时跟木木对过：三张考卷留在工地根，它们本来就没有朝街的门）。
为什么还按文件路径留在这儿、不改成 `main.py 日审`：调它的是插件（``host\\context-watch.js``
每轮装配 NOW 那行时跑一次）和注入那一步（``memory\\inject.py`` 子进程拉），两边都是按
文件路径、按退码认结果；换成主程序要多给 PYTHONPATH，还要重启 DSH 才生效。

跑法与退码（跟搬家前一个字不差）：
    python .dsh-switchman\\v3\\日审自测.py            # 追一行日志，退 3 = 该审了 / 0 = 还不用 / 1 = 账读不动
    python .dsh-switchman\\v3\\日审自测.py --提醒      # stdout 只吐那一行提示，退码同上
日志：.dsh-switchman\\state\\日审-自测.log（夹具可用 ERXIA_AUDIT_LOG 指到临时文件）
它**永不写日审账**：审是模型的事，程序替它判绿就等于没审。
"""
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
except Exception:  # noqa: BLE001 —— 控制台是 GBK 时 reconfigure 会抛，跟判定无关
    pass

# 2026-11-14：原来这文件里有 180 行实现（测/追一行/下地/记待机/提醒行），那份已经
# 整份搬进 run\模块\日审 了，这里只剩退码。
# 06:14 第一次改壳时这里挂了一个 `except ImportError: sys.path.insert(run)` 的兜底，
# 06:31 拆了：木木 01:01 裁的口径是「入口只许两处 insert（run\main\main.py、db-build.py），
# 其余 0」，这一处把尺三和 85 号判据一起弄红；而且它本来就不该有——run 在不在 sys.path
# 是调用方的事（注入那一步会按 PYTHONPATH 铺好），壳只负责认结果。真进不来就喊，退 1。
try:
    from 模块 import 日审
except ImportError:
    sys.stderr.write("日审自测跑不动：import 不到 模块.日审（run 不在 sys.path，"
                     "要调用方给 PYTHONPATH=<v3>\\run，别指望这层自己改 sys.path）\n")
    sys.exit(1)

日志 = os.environ.get("ERXIA_AUDIT_LOG") or None
跑不动 = "日审自测跑不动：%s"

# 2026-11-29：日审这一趟要把「重建＋并库清箱」带上（木木 2026-11-27 定：日审才重建）。
# 这里只把口子念出来，真跑由我在这一轮开头手跑——不许定时器，也不许钟自己起重建；
# 那条脚本自己还会再核一次「该不该审」，不该审就一个字节都不动。
# 2026-12-04 修（全审回执第 7 项）：「提醒到点」和「执行成功」是两个状态，原来那行念出来
# 像已经做过，读的人分不清。行里明写「还没跑、要你手跑」，不再让人误以为重建已经发生。
提醒重建行 = ("【日审·重建清箱】下面这条**还没跑**，要你在这一轮开头手跑（旧了就重建、"
              "换名成功再并库清箱）："
              "python .dsh-switchman\\run\\日审-重建.py")


def main():
    # --提醒：只吐「该顶在注入块最前面那一行」（顺手追一行日志）。
    # 注入那一步用子进程调它，不走 import——memory 层自己也有个 config.py，
    # 同进程里会把 v3 的 config 挡掉（2026-11-11 01:47 实测：抽屉一进来就 AttributeError）。
    # V3 没下地：stdout 必须空（注入块才不会被顶），日志一天一行待机，退 0。
    if "--提醒" in sys.argv[1:]:
        try:
            下 = 日审.下地()
        except Exception as e:  # noqa: BLE001 —— 读不动就直说，不拿安静盖住真故障
            print(跑不动 % e, file=sys.stderr)
            return 1
        if not 下:
            日审.记待机(日志=日志)
            return 0
        try:
            行 = 日审.提醒行(日志=日志)
            结 = 日审.算()
        except Exception as e:  # noqa: BLE001
            print(跑不动 % e, file=sys.stderr)
            return 1
        if 行.strip():
            print(行)
            # 该审了这一轮，「重建＋并库清箱」跟审一起做；命令念给模型，不给定时器。
            print(提醒重建行)
        return 3 if 结["该审"] else 0
    try:
        下 = 日审.下地()
    except Exception as e:  # noqa: BLE001
        print(跑不动 % e)
        return 1
    if not 下:
        得 = 日审.记待机(日志=日志)
        print(得["行"] if 得["新记"] else 得["行"] + "（今天已记过）")
        return 0
    try:
        结 = 日审.算()
    except Exception as e:  # noqa: BLE001 —— 账读不动就直说，不拿 0 冒充一切正常
        print(跑不动 % e)
        return 1
    得 = 日审.追一行(结, 日志=日志)
    print(得["行"] if 得["新记"] else 得["行"] + "（同一小时已记过）")
    return 3 if 结["该审"] else 0


if __name__ == "__main__":
    sys.exit(main())
