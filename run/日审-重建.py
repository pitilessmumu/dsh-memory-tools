# -*- coding: utf-8 -*-
"""日审那一趟：判旧 → 重建（旧了才跑）→ 换名成功 → 并库清箱。

木木 2026-11-27 21:23 定的口径：刀落只往暂存箱垒，**日审才重建**。重建一次七到九分钟
（实测 442／538 秒），所以不能架在压缩刀上；这一条就是日审开头手跑的那一下。

三件事按顺序，顺序不许换：
  一、先问「库旧没旧」——复用 ``共用.调("查索引")``（就是 ``main.py 查索引`` 那把尺，
      判据在 共用\\册\\索引新旧.stale()：戳比记忆/语料旧，或切词口径换了）。不旧就只清箱，
      说明「库是最新的，跳过重建」。
  二、旧了才重建。走 ``重建索引.建()``，它内部就是 ``流水线.跑(只=("提料","语料","索引库",
      "语义"))`` + 换名 + ``流水线.跑(只=("快照",))``；逐步报每步的退出码、秒数和尾句。
      **不直接调 流水线.跑()**：那条线只送料、不换名，跑完线上库还是旧的，接着清箱一段也
      清不掉（会把「没并进去」错报成「都在」）。换名在 建() 里，这是它管的第二件事。
  三、**换名成功之后**才调 ``暂存箱.并完清箱()``。换名前查到的是临时库或旧库，会把没并的
      当并了、把箱清空。清完报「清了几段、留了几段、留的是哪几段」；有留下的退 3。

顺序上它是日审的第一步：先跑它，再做抽针/改名，最后 ``抽屉.记日审()``。放到记账之后再跑，
日审账已经变成「刚审过」，这一条会按「还没到日审」拒绝动手（真要跑就显式给 --手跑）。

日志：往 ``state\\日审-自测.log`` 追一行（带时间、重建花了多久、清箱结果）；同一天同结论
不重复刷。日审账本身不碰——审是模型的事。

跑法（工作区根下，解释器用 voice\\.venv 那个）：
  .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\run\\日审-重建.py
      日审这一趟的正跑：没到日审就退 0、什么都不动；到了才判旧/重建/清箱。
  ... 日审-重建.py --手跑
      不等日审钟（手跑、验收用）。仍然判旧，旧了才重建。
  ... 日审-重建.py --干跑 [--手跑]
      只看：库旧没旧、箱里几段，不重建、不清箱、不写日志。

退出码：0 = 全成（或库最新、或还没到日审）；3 = 清箱有留下（要看是哪几段）；
        1 = 重建没成 / 清箱读不动 / 环境有 DB_INDEX 不敢清；2 = 参数不对。
"""
import argparse
import datetime
import os
import sys
import time

# 入口只做 sys.path：册和模块都在 .dsh-switchman\v3 底下，不指望调用方铺好。
_开关 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # …\.dsh-switchman
for _p in (os.path.join(_开关, "v3"), os.path.join(_开关, "v3", "run")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
except Exception:  # noqa: BLE001 —— 控制台是 GBK 时 reconfigure 会抛，跟判定无关
    pass

_日志标记 = " | 日审重建 | "


def _现在():
    """本机钟，带时区（跟 抽屉.本机现在 一个口径）。"""
    return datetime.datetime.now().astimezone()


def _日审状态():
    """该不该审：复用 模块\\日审.算()（只读日审账，不写）。"""
    from 模块 import 日审

    return 日审.算()


def _判旧():
    """库旧没旧：复用 共用.调("查索引") —— 跟 main.py 查索引 同一把尺，不另造。

    回 {"旧": bool, "因": 人话, "最新": 记忆/语料最新 mtime, "戳": 索引戳时间}。
    """
    import 共用
    from 共用.册 import 索引新旧

    旧, 最新, 戳, _ = 共用.调("查索引")
    return {"旧": bool(旧), "因": 索引新旧.LAST_WHY, "最新": 最新, "戳": 戳}


def _重建():
    """整层加工 + 换名：复用 重建索引.建()（它内部调 流水线.跑 那五步）。"""
    from 共用.册 import 重建索引

    return 重建索引.建()


def _清箱():
    """并库清箱：换名成功之后才许调（换名前查到的是临时库或旧库）。"""
    from 共用.册 import 暂存箱

    return 暂存箱.并完清箱()


def _生成事表():
    """事标题：语料 → topics.md，只往后接（派生件.生成事表）。"""
    from 共用.册 import 派生件

    return 派生件.生成事表()


def _生成自述():
    """自述句：语料长段 → selfdesc.json，只补缺（派生件.生成自述）。"""
    from 共用.册 import 派生件

    return 派生件.生成自述()


def 记派生日志(事, 述, 日志=None, 现在=None):
    """往 日审-自测.log 追一行「这次更新了几条、覆盖到哪天」；同一天同内容不重复刷。

    跟 记日志 用同一份日志、同一个 400 行上限（模块\\日审 那三件），但标记是「派生件」，
    不挤占「日审重建」那一枚——两笔账各看各的。
    """
    from 模块 import 日审 as 日审册

    p = 日志 or 日审册._日志路径()
    现在 = 现在 or _现在()
    今天 = 现在.strftime("%Y-%m-%d")
    try:
        旧 = 日审册._读日志(p)
    except Exception as e:  # noqa: BLE001 —— 日志读不动不能把这一趟的结论吞掉
        print("日志读不动（%s）：%s" % (p, e))
        return False
    行 = "%s | 派生件 | %s | %s" % (现在.strftime("%Y-%m-%d %H:%M"),
                                     (事 or {}).get("话") or "事标题 没跑",
                                     (述 or {}).get("话") or "自述句 没跑")
    if any(x == 行 or (x.startswith(今天) and " | 派生件 | " in x and x.endswith(行[17:]))
           for x in 旧):
        return False
    try:
        日审册._写日志(p, 旧 + [行])
    except Exception as e:  # noqa: BLE001 —— 日志写不进，事照做，把路径和错说清
        print("日志写不进（%s）：%s" % (p, e))
        return False
    return True


def _生成派生件(依, 日志=None, 现在=None):
    """日审里的派生件那一步：事标题、自述句各跑一次，失败只记账不推翻重建。

    两样都是「只补缺、不覆盖手改」，判不清时生成函数自己会停手（成=False），
    这里只负责把结果说出来、写一行日志。回 (成没全成, 事结果, 自述结果)。
    """
    果 = {}
    for 名, 键, 替 in (("事标题", "生成事表", _生成事表), ("自述句", "生成自述", _生成自述)):
        try:
            果[名] = (依.get(键) or 替)()
        except Exception as e:  # noqa: BLE001 —— 派生件炸了也要把重建/清箱那笔账说完
            果[名] = {"成": False, "话": "%s 没成（%s: %s）" % (名, type(e).__name__, e)}
        print("  " + (果[名].get("话") or 名))
    记派生日志(果["事标题"], 果["自述句"], 日志=日志, 现在=现在)
    return (bool(果["事标题"].get("成")) and bool(果["自述句"].get("成")),
            果["事标题"], 果["自述句"])


def _说步骤(步们):
    """逐步报：名、退出码、秒数、尾句。"""
    for x in 步们 or []:
        print("  %s：exit=%s，%.1f 秒%s"
              % (x.get("名") or "?",
                 x.get("码") if x.get("码") is not None else "?",
                 float(x.get("秒") or 0),
                 ("（%s）" % x["尾"]) if x.get("尾") else ""))


def _审针话():
    """替人工审针回一句：最近一次审是什么时候、绿还是红（2026-11-30 09:40 两本账互引）。

    重建这笔写在日志里，审那笔写在 日审.json；这里把审账那一句抄进重建行，反过来
    `v3\\日审三件.py --记` 也会把重建这句抄进审账。只读、失败就回空串——交叉引用坏了
    不许把重建这笔账说成没跑。
    """
    try:
        from 共用.册 import 抽屉 as _抽屉
        账 = _抽屉.读日审()
    except Exception:  # noqa: BLE001
        return ""
    时 = str(账.get("上次审") or "").strip()
    if not 时:
        return "人工审针：还没审过"
    return "人工审针：%s %s" % (时[:16].replace("T", " "), 账.get("上次结果") or "?")


def 记日志(结论, 内容, 日志=None, 现在=None):
    """往 日审-自测.log 追一行；同一天同结论不重复刷。回记没记。

    行形状：``2026-11-29 15:20 | 日审重建 | 重建 442.0 秒（5 步全成，换名成） | 清箱 清 3 留 0 | 结论：全成``
    日志路径和读写复用 模块\\日审 那三件（同一份日志、同一个 400 行上限），不另养一份格式。
    """
    from 模块 import 日审 as 日审册

    p = 日志 or 日审册._日志路径()
    现在 = 现在 or _现在()
    今天 = 现在.strftime("%Y-%m-%d")
    try:
        旧 = 日审册._读日志(p)
    except Exception as e:  # noqa: BLE001 —— 日志读不动不能把这一趟的结论吞掉
        print("日志读不动（%s）：%s" % (p, e))
        return False
    尾 = "结论：" + str(结论)
    for 行 in 旧:
        if (行.startswith(今天) and _日志标记 in 行
                and 行.rstrip().endswith(尾)):
            return False
    行 = "%s%s%s" % (现在.strftime("%Y-%m-%d %H:%M"), _日志标记, 内容)
    针话 = _审针话()
    if 针话:
        行 += " | " + 针话
    行 += " | " + 尾
    try:
        日审册._写日志(p, 旧 + [行])
    except Exception as e:  # noqa: BLE001 —— 日志写不进，事照做，把路径和错说清
        print("日志写不进（%s）：%s" % (p, e))
        return False
    return True


def 跑(手跑=False, 干跑=False, 日志=None, 依=None, 现在=None):
    """日审这一趟的正身：判旧 → 重建（旧了才跑）→ 换名 → 清箱。回退出码。

    依：给测试换替身的口袋（都是可调用）——``该审() / 判旧() / 重建() / 清箱()``。
    不给就都用真的。
    """
    依 = 依 or {}
    现在 = 现在 or _现在()

    if not 手跑:
        try:
            该 = (依.get("该审") or _日审状态)()
        except Exception as e:  # noqa: BLE001 —— 日审账读不动就别动库，也别拿 0 冒充正常
            print("日审账读不动：%s: %s" % (type(e).__name__, e))
            记日志("日审账读不动", "判该审没成（%s: %s） | 重建 没跑 | 清箱 没跑"
                   % (type(e).__name__, e), 日志=日志, 现在=现在)
            return 1
        if not 该.get("该审"):
            print("日审还没到（%s）——这一趟不重建、不清箱。"
                  % (该.get("为什么") or "按日审账算的"))
            return 0

    try:
        旧 = (依.get("判旧") or _判旧)()
    except Exception as e:  # noqa: BLE001 —— 查不出旧不旧，就不能重建、更不能清箱
        print("查库旧没旧跑不动：%s: %s" % (type(e).__name__, e))
        记日志("判旧没成", "判旧没成（%s: %s） | 重建 没跑 | 清箱 没跑"
               % (type(e).__name__, e), 日志=日志, 现在=现在)
        return 1
    旧话 = (旧.get("因") or "").strip()

    if 干跑:
        print("库%s%s" % ("旧了（正跑会重建）" if 旧.get("旧") else "是最新的（正跑会跳过重建）",
                          ("：" + 旧话) if 旧话 else ""))
        try:
            from 共用.册 import 暂存箱
            d = 暂存箱.读箱()
            箱话 = ("箱里 %d 段" % d["n"]) if d.get("有") else "箱是空的"
        except Exception as e:  # noqa: BLE001 —— 干跑只看，读不动就说读不动
            箱话 = "箱读不动（%s: %s）" % (type(e).__name__, e)
        print("干跑：%s；不重建、不清箱、不写日志。" % 箱话)
        return 0

    if 旧.get("旧"):
        print("库旧了%s" % (("：" + 旧话) if 旧话 else ""))
        t0 = time.time()
        try:
            果 = (依.get("重建") or _重建)()
        except Exception as e:  # noqa: BLE001 —— 重建崩了要停在这儿，绝不清箱
            秒 = time.time() - t0
            print("重建跑不动：%s: %s（%.1f 秒）" % (type(e).__name__, e, 秒))
            记日志("重建没成", "重建 %.1f 秒（%s: %s） | 清箱 没跑" % (秒, type(e).__name__, e),
                   日志=日志, 现在=现在)
            return 1
        秒 = time.time() - t0
        _说步骤(果.get("步"))
        if 果.get("忙"):
            print("另一趟重建在跑，这一趟没建（%.1f 秒）：%s" % (秒, 果.get("话") or ""))
            记日志("重建没成", "重建 %.1f 秒（另一趟在跑） | 清箱 没跑" % 秒,
                   日志=日志, 现在=现在)
            return 1
        if not 果.get("换名"):
            print("没换成线上库，这一趟不算重建成（%.1f 秒）：%s"
                  % (秒, 果.get("话") or "没有换名"))
            记日志("重建没成", "重建 %.1f 秒（没换名%s） | 清箱 没跑"
                   % (秒, "，已回滚" if 果.get("回滚") else ""),
                   日志=日志, 现在=现在)
            return 1
        重建话 = "重建 %.1f 秒（%d 步全成，换名成）" % (秒, len(果.get("步") or []))
        print("换名成功，线上库已经是新的（重建共 %.1f 秒）。" % 秒)
    else:
        重建话 = "重建 0 秒（库是最新的，跳过重建）"
        print("库是最新的，跳过重建%s。" % (("（" + 旧话 + "）") if 旧话 else ""))

    # 派生件也挂在日审这一趟（木木 2026-11-27 00:12 定的第三问：挂哪儿、谁在那一刻更新）。
    # 重建成功或库本来最新都跑：它们读的是语料，跟库新旧无关；重建败了在上一段就 return 了。
    派生好, 事果, 述果 = _生成派生件(依, 日志=日志, 现在=现在)

    # 换名成功（或本来就用最新库）之后才清箱。DB_INDEX 指到临时库时 并完清箱 会查错库，
    # 这种环境一律不清：宁可不并，也不把没并的当并了。
    if os.environ.get("DB_INDEX", "").strip():
        print("环境里有 DB_INDEX=%s，并完清箱会去查那个库、不是线上库；这一趟不清箱。"
              % os.environ.get("DB_INDEX"))
        记日志("不清箱", "%s | 清箱 没跑（DB_INDEX 指到别处）" % 重建话,
               日志=日志, 现在=现在)
        return 1

    try:
        清 = (依.get("清箱") or _清箱)()
    except Exception as e:  # noqa: BLE001 —— 主库读不到 / 箱坏了，都得说清而不是假装清完
        print("并完清箱跑不动：%s: %s（%s）" % (type(e).__name__, e, 重建话))
        记日志("清箱没成", "%s | 清箱 没跑（%s: %s）" % (重建话, type(e).__name__, e),
               日志=日志, 现在=现在)
        return 1

    留 = int(清.get("留") or 0)
    留的 = [str(x) for x in (清.get("留的") or [])]
    异文 = [str(x) for x in (清.get("异文") or [])]
    print("清箱：清 %d 段、留 %d 段%s" % (
        int(清.get("清") or 0), 留,
        ("（其中同锚点异文 %d 段，没删）" % len(异文)) if 异文 else ""))
    if 异文:
        # 2026-11-30：并完清箱 现在按正文哈希核版本，同锚点「主库旧正文、箱里新正文」不算并完，
        # 不删、只报。宁可箱子多留一条，也不拿「清箱」把新版抹掉。
        print("  异文（同锚点、正文跟主库不一样，没删）：%s" % "、".join(异文[:8]))
    if 留:
        print("  留的是：%s" % "、".join(留的))
        结论 = "留%d" % 留
    elif 异文:
        结论 = "异文%d" % len(异文)
    elif not 派生好:
        # 清箱做完了，但派生件判不清没写——不拿「全成」盖住它。看日志「 | 派生件 | 」那一行。
        结论 = "派生件没成"
    else:
        结论 = "全成"
    内容 = "%s | 清箱 清 %d 留 %d 异文 %d%s" % (
        重建话, int(清.get("清") or 0), 留, len(异文), "" if 派生好 else " | 派生件 没成")
    记日志(结论, 内容, 日志=日志, 现在=现在)
    return 3 if 留 else (0 if 派生好 else 1)


def 主(argv=None):
    p = argparse.ArgumentParser(add_help=True,
                                description="日审那一趟：判旧 → 重建（旧了才跑）→ 并库清箱")
    p.add_argument("--手跑", action="store_true",
                   help="不等日审钟（手跑/验收用）；仍然判旧，旧了才重建")
    p.add_argument("--干跑", action="store_true",
                   help="只看库旧没旧、箱里几段，不重建、不清箱、不写日志")
    p.add_argument("--日志", default=None,
                   help="日志路径；默认 state\\日审-自测.log（测试用临时文件）")
    参 = p.parse_args(argv)
    try:
        return 跑(手跑=参.手跑, 干跑=参.干跑, 日志=参.日志)
    except Exception as e:  # noqa: BLE001 —— 手跑入口，失败把原因说清就退
        print("日审重建炸了：%s: %s" % (type(e).__name__, e))
        return 1


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
