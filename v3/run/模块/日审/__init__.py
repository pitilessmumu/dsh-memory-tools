# coding: utf-8
# DECISION: 改成模块只 return，不 print、不拿退出码说话；日审账只读不写 | when: 2026-11-12 | cause: 木木定：对人说的每句话由主程序说；审是模型的事，程序替它判绿等于没审
"""日审：算「该不该审」，只读日审账；结果交回主程序，由主程序对人说。

为什么做成一间模块（木木 2026-11-12 定）：模块只 return 值，不往屏幕上写、不拿退出码
说话，对人说的每句话都由主程序说。原来那个脚本用退出码（3=该审了、0=还不用、1=账读不动）
表达结果，这里改成 {"该审": True/False, "为什么": "..."}；读不动就抛，不拿 0 冒充正常。

口径没变：
  · 只读 sandbox-v3/state/日审.json，绝不写它——审是模型的事，程序替它判绿等于没审；
  · 每次自测往日志追一行（同一小时、同样结论不重复记，只留最后 400 行）；
  · V3 没下地（柜里一根 V3 的针都没有）就只记一行「待机」，不催、不记逾期。

2026-11-23 木木改日审口径（只审当天）之后，这一间照旧只算钟：审的清单（今天落的针／
今天新开的格）在 抽屉.日审清单()，改名在 抽屉.改名()，记账在 抽屉.记日审()；
这里不替人判绿红。

对外五个函数，全部 return 值：
  算(现在=None, 账=None)                  -> {"该审","为什么","距上次小时","上次审","间隔小时","记录","当"}
  下地(柜=None)                           -> True/False（柜里有没有 V3 的针）
  追一行(结, 日志=None)                    -> {"行","新记"}（往日志追一行）
  记待机(现在=None, 日志=None)             -> {"行","新记"}（没下地时一天一行）
  提醒行(现在=None, 账=None, 日志=None, 柜=None) -> str（该审了给那一行，否则空串）
"""
import contextlib
import datetime
import json
import os
import time

# 2026-11-13 尺三：ImportError 兜底删了——经 main 拉起时 run 已在 sys.path，兜底根本执行不到。
import 共用

# 2026-11-14 抽屉搬进册：不再借 sys.path，直接从册里拿；要数据路径一律问 共用.调。
from 共用.册 import 抽屉  # noqa: E402

_日志名 = "日审-自测.log"
_行数上限 = 400
_待机标记 = "V3 未下地"


def _要现在(现在=None):
    """收一个带时区的 datetime；不给就问库的钟（共用.调("现在")）。"""
    if 现在 is None:
        return datetime.datetime.fromisoformat(共用.调("现在"))
    if not isinstance(现在, datetime.datetime):
        raise ValueError("「现在」得是 datetime（不给就现问本机钟）：你给的是 %r" % (现在,))
    if 现在.tzinfo is None:  # 裸时间按本机时区补，跟 抽屉.记日审 一个口径
        现在 = 现在.replace(tzinfo=datetime.datetime.fromisoformat(共用.调("现在")).tzinfo)
    return 现在


def _日志路径(日志=None):
    """日志落在哪：不给就问库的状态目录；给了就认给的，空的拒。"""
    if 日志 is None:
        return os.path.join(str(共用.调("状态")), _日志名)
    p = str(日志).strip()
    if not p:
        raise ValueError("日志路径得是一个文件，空的不行。不给就落到 state/%s。" % _日志名)
    return p


def _读日志(p):
    if os.path.isdir(p):
        raise ValueError("日志路径是个目录，得给到文件（比如 state/日审-自测.log）：%s" % p)
    if not os.path.isfile(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            return [x for x in f.read().splitlines() if x.strip() != ""]
    except UnicodeDecodeError as e:
        raise ValueError("自测日志不是 UTF-8 文本（%s）：%s。清掉它重新记。" % (p, e)) from None


@contextlib.contextmanager
def _锁(路):
    """日志「读—改—整份写」这一段上锁：同目录 .lock 文件，O_EXCL 抢。

    2026-12-01 全审第 21 步第 3 条：原来读、改、整份写毫不过问并发，两个调用同时
    追一行会各拿旧文、一个把另一个盖掉。锁文件超过 60 秒没放就当持有者死了清掉；
    实在抢不到就照写不误——日志少一行，比日审提醒被一条锁卡死强。
    """
    锁路 = 路 + ".lock"
    目录 = os.path.dirname(os.path.abspath(路))
    os.makedirs(目录, exist_ok=True)
    拿 = None
    for _ in range(100):
        try:
            拿 = os.open(锁路, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(锁路) > 60:
                    os.remove(锁路)
                    continue
            except OSError:
                pass
            time.sleep(0.02)
        except OSError:
            break                      # 目录不可写之类：让后面的读写自己报真错
    try:
        yield
    finally:
        if 拿 is not None:
            os.close(拿)
            try:
                os.remove(锁路)
            except OSError:
                pass


def _写日志(p, 旧):
    """整份重写（只留最后 400 行），行尾统一 LF。

    2026-12-01 全审第 21 步第 3 条：原来直接 open(...,"w") 截断写，中途失败会留半份；
    现在先写同目录临时件、成功再 os.replace 换名，换名那一刻才动真文件。
    """
    目录 = os.path.dirname(os.path.abspath(p))
    os.makedirs(目录, exist_ok=True)
    临 = "%s.tmp-%d" % (p, os.getpid())
    try:
        with open(临, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(旧[-_行数上限:]) + "\n")
        os.replace(临, p)
    finally:
        if os.path.exists(临):
            try:
                os.remove(临)
            except OSError:
                pass


def _距话(结):
    if 结.get("上次审"):
        return "距上次 %.1f 小时（上次 %s）" % (结.get("距上次小时") or 0, 结["上次审"])
    return "从没审过"


def _行(结):
    """把 算() 的结论拼成日志那一行。结不对就抛，告诉它该给什么。"""
    if not isinstance(结, dict):
        raise ValueError("「结」要的是 算() 交回来的 dict：你给的是 %r" % (结,))
    当 = 结.get("当")
    if not isinstance(当, datetime.datetime):
        raise ValueError("「结」里缺「当」（datetime）：拿 算() 的返回值来，别自己拼：%r" % (结,))
    if "该审" not in 结:
        raise ValueError("「结」里缺「该审」（True/False）：拿 算() 的返回值来：%r" % (结,))
    return "%s | %s | %s | %s" % (
        当.strftime("%Y-%m-%d %H:%M"),
        _距话(结),
        "该审" if 结["该审"] else "不用",
        str(结.get("为什么") or "").strip(),
    )


def 算(现在=None, 账=None):
    """算一次日审状态，只读不写。没账＝从没审过＝该审，不建账、不写账。

    账：日审账的路径；不给就用旧的默认（sandbox-v3/state/日审.json，走 抽屉）。
        给了就必须真存在——指错文件是调用方的错，不拿「从没审过」糊过去。
    返回：{"该审": bool, "为什么": str, "距上次小时": float|None,
           "上次审": str|None, "间隔小时": int, "记录": list, "当": datetime}
    """
    现在 = _要现在(现在)
    if 账 is not None:
        账 = str(账).strip()
        if not 账:
            raise ValueError("「账」要的是一个文件路径，空的不行；不给就按从没审过算。")
        if not os.path.isfile(账):
            raise FileNotFoundError(
                "没有这份日审账：%s。要给就给 sandbox-v3/state/日审.json 这种文件；"
                "不想审过就别给，按从没审过算。" % 账)
    try:
        r = 抽屉.算日审(path=账, 现在=现在)
    except json.JSONDecodeError as e:
        raise ValueError("日审账不是能读的 JSON（%s）：%s。要么修好它，要么把它移走当从没审过。"
                         % (账 or 抽屉.日审路径(), e)) from None
    except 抽屉.抽屉错 as e:  # 旧的错类也是 ValueError，这里统一成内建 ValueError，别把旧包漏出去
        raise ValueError(str(e)) from None
    return {
        "该审": bool(r["该审了"]),
        "为什么": str(r.get("话") or ""),
        "距上次小时": r.get("距上次小时"),
        "上次审": r.get("上次审"),
        "间隔小时": r.get("间隔小时"),
        "记录": list(r.get("记录") or []),
        "当": 现在,
    }


def 下地(柜=None):
    """V3 下地没有：柜里有没有 V3 的针（版本按段起点那天算）。

    柜：抽屉柜的路径；不给就用旧的默认（sandbox-v3/state/抽屉柜.json，走 抽屉）。
    柜还没建＝没下地（False），不算错；给了路径却不在＝调用方指错，抛 FileNotFoundError。
    """
    if 柜 is None:
        p = 抽屉.柜路径()
    else:
        p = str(柜).strip()
        if not p:
            raise ValueError("「柜」要的是一个文件路径，空的不行；不给就用默认的抽屉柜。")
        if not os.path.isfile(p):
            raise FileNotFoundError("没有这只抽屉柜：%s。要给就给 sandbox-v3/state/抽屉柜.json。" % p)
    if not os.path.isfile(p):
        return False
    try:
        柜子 = 抽屉.读(p)
    except json.JSONDecodeError as e:
        raise ValueError("抽屉柜不是能读的 JSON（%s）：%s。先修柜，别把空柜当没下地。" % (p, e)) from None
    except 抽屉.抽屉错 as e:
        raise ValueError(str(e)) from None
    except (TypeError, KeyError, AttributeError) as e:
        raise ValueError("抽屉柜读不动（%s）：%s。它得是 抽屉.读() 认得的那只柜（一个对象，不是列表）。" % (p, e)) from None
    针们 = 柜子.get("针") or []
    try:
        return any(抽屉.版本(k["天"]) == "V3" for k in 针们)
    except 抽屉.抽屉错 as e:
        raise ValueError(str(e)) from None
    except (KeyError, TypeError) as e:
        raise ValueError("抽屉柜里有针缺「天」（%s）：数据坏了，先补上或摘掉那根。" % (e,)) from None


def 追一行(结, 日志=None):
    """往自测日志追一行；同一小时、同样结论和理由不重复记。返回 {"行","新记"}。"""
    行 = _行(结)
    p = _日志路径(日志)
    with _锁(p):
        旧 = _读日志(p)
        if 旧:
            尾 = 旧[-1].split(" | ")
            新 = 行.split(" | ")
            # 2026-12-01 全审第 21 步第 2 条：原来只比「该审／不用」，同一小时里理由
            # 变了也当重复、一个字不记。理由（第 4 栏）也一起比。
            if (len(尾) >= 4 and len(新) >= 4
                    and 尾[0][:13] == 新[0][:13] and 尾[2] == 新[2] and 尾[3] == 新[3]):
                return {"行": 行, "新记": False}
        旧.append(行)
        _写日志(p, 旧)
    return {"行": 行, "新记": True}


def 记待机(现在=None, 日志=None):
    """没下地时留一行「V3 未下地，日审待机」，同一天只记一次。返回 {"行","新记"}。"""
    现在 = _要现在(现在)
    行 = "%s | %s（柜里没有 V3 的针） | 待机 | 日审待机：不催、不记逾期" % (
        现在.strftime("%Y-%m-%d %H:%M"), _待机标记)
    p = _日志路径(日志)
    with _锁(p):
        旧 = _读日志(p)
        今天 = 现在.strftime("%Y-%m-%d ")
        if any(x.startswith(今天) and _待机标记 in x for x in 旧):
            return {"行": 行, "新记": False}
        旧.append(行)
        _写日志(p, 旧)
    return {"行": 行, "新记": True}


def 提醒行(现在=None, 账=None, 日志=None, 柜=None):
    """该审了给要顶在注入块最前面的那一行；没下地给空串，还不用审但日志坏了给一句坏话。

    跟旧脚本一样顺手记一行日志（没下地就一天一行待机），绝不写日审账。
    账坏了、柜坏了照旧抛，让主程序说给人听；日志坏了不吞提醒（见下）。
    """
    if not 下地(柜):
        记待机(现在=现在, 日志=日志)
        return ""
    结 = 算(现在=现在, 账=账)
    日志坏 = ""
    try:
        追一行(结, 日志=日志)
    except Exception as e:  # noqa: BLE001 —— 日志是附加的，不能压掉已算出的提醒
        # 2026-12-01 全审第 21 步第 1 条：原来日志一坏就抛，main 把提醒吞成空串，
        # 调用方分不清「不用审」和「日志坏了」。提醒照给，坏话附在行尾一起说。
        日志坏 = "（自测日志没写成：%s: %s）" % (type(e).__name__, str(e)[:120])
    if not 结["该审"]:
        return 日志坏
    return ("【日审：该审了（%s）—— 进门先审今天：拿 抽屉.日审清单() 把今天落的针"
            "逐根回原文对一遍（判绿红、红写清哪根为什么），今天新开的格顺手用 抽屉.改名() "
            "改正经名，审完 抽屉.记日审() 自己记账，不用他点头】" % _距话(结)) + 日志坏
