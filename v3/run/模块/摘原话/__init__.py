# coding: utf-8
"""摘原话：从会话日志里把木木最后说的那句原话捞出来。

# DECISION: 做成模块（只 return 不 print） | when: 2026-11-12 | cause: 木木定的模块化——模块把结果交回主程序，由主程序对人说

对外两个函数，全部返回值，没有一个 print：
  找日志(会话号, 会话目录=None) -> 日志路径（按会话号找最新的一份；也可以单独问）
  摘(会话号=None, 日志=None, 会话目录=None) -> {
      "原话":   一字未改的那句（最多 2000 字）,
      "时间":   "01:37:12"（本地钟点；日志没带时间就是 ""）,
      "在哪":   "会话 session-xxxx 第 8 行",
      "谁":     "打的" / "说的",
      "答了没": True / False（这句之后有没有二夏的文字回话）,
      "序号":   日志里的 seq,
  }

出错只抛 ValueError / FileNotFoundError，消息里写清该给什么：
  - 会话号和日志路径都空          -> ValueError
  - 日志不在 / 按会话号找不到     -> FileNotFoundError
  - 日志里没有木木的话            -> ValueError
  - 解压、读盘出岔子              -> ValueError
"""

# 2026-11-13 尺三：ImportError 兜底删了——经 main 拉起时 run 已在 sys.path，兜底根本执行不到。
import 共用

import datetime
import glob
import io
import json
import os
import sys

# 归属判据已经进册（2026-11-13），不再往 sys.path 插「线上」。
from 共用.册.归属 import is_human  # noqa: E402

try:
    import zstandard as zstd
except ImportError:  # 没装也先让模块能 import；真要读日志时再报人话
    zstd = None

# 显示名：只决定返回里的「谁」写成「打的」还是「说的」
显示 = {"user": "打的", "dictation": "说的"}


def _文本(值, 名):
    """把参数收成干净字符串；给错类型就报人话，别让人猜。"""
    if 值 is None:
        return ""
    if isinstance(值, str):
        return 值.strip()
    if isinstance(值, os.PathLike):
        return os.fspath(值).strip()
    raise ValueError("%s 得是字符串或路径，你给的是 %r；给 会话号=\"…\" 或 日志=\"…\"" % (名, 值))


def _会话根(会话目录):
    """会话日志不在场地里，在 DSH 家目录的 .dsh\\sessions 下，共用库算不出来。

    所以留 会话目录 这个参数让调用方指路；只有没给时才用 expanduser("~") 兜底。
    """
    if 会话目录 is None or _文本(会话目录, "会话目录") == "":
        return os.path.join(os.path.expanduser("~"), ".dsh", "sessions")
    return os.path.abspath(os.path.expanduser(_文本(会话目录, "会话目录")))


def 找日志(会话号, 会话目录=None):
    """按会话号（前缀即可）找最新的一份 session.v4.jsonl.zstd，返回它的路径。"""
    号 = _文本(会话号, "会话号")
    if not 号:
        raise ValueError("找日志要一个会话号；不想给会话号，就直接把日志路径传进来")
    底 = _会话根(会话目录)
    if not os.path.isdir(底):
        raise FileNotFoundError("会话日志目录不在：%s。一般它在 ~\\.dsh\\sessions；"
                                "也可以用 会话目录=\"…\" 指到别处" % 底)
    花样们 = (
        os.path.join(底, "*", "session-%s*" % 号, "session.v4.jsonl.zstd"),
        os.path.join(底, "*", "*%s*" % 号, "session.v4.jsonl.zstd"),
    )
    命中们 = []
    for 花样 in 花样们:
        命中们.extend(glob.glob(花样))
    if 命中们:
        # 2026-12-01 全审第 17 步第 1 条：会话号是个前缀，`abc*` 会把 `abc1`、`abc2` 也一起
        # 收进来；原来直接按修改时间取最新，于是「前缀命中的新文件」能压过「精确那一份」，
        # 摘出来的是另一场对话的原话。现在分两档：目录名里那一段整段等于号（或 `session-<号>`），
        # 才算精确；有精确的就只从精确里挑，没有才退回前缀那档。
        def _段号(p):
            名 = os.path.basename(os.path.dirname(p))
            return 名[len("session-"):] if 名.startswith("session-") else 名

        精确 = [p for p in 命中们 if _段号(p) == 号]
        池 = 精确 or 命中们
        池.sort(key=os.path.getmtime, reverse=True)
        return 池[0]
    raise FileNotFoundError("按会话号 %s 在 %s 下找不到 session.v4.jsonl.zstd；"
                            "给个会话号前缀，或直接把日志路径传进来" % (号, 底))


def _定日志(会话号, 日志, 会话目录):
    """摘之前先把「读哪份日志」定下来：日志路径优先，其次按会话号找。"""
    号 = _文本(会话号, "会话号")
    路 = _文本(日志, "日志")
    if not 号 and not 路:
        raise ValueError("摘原话要一个会话号或一条日志路径，两个都没给；"
                         "给 会话号=\"…\" 或 日志=\"…\"")
    if 路:
        真路 = os.path.abspath(os.path.expanduser(路))
        if not os.path.isfile(真路):
            raise FileNotFoundError("会话日志不在：%s。检查路径；"
                                    "或者改用 会话号 让库自己找" % 真路)
        return 真路
    return 找日志(号, 会话目录)


def _正文(content):
    """把 user/message 的 content 拼成一段纯文字（跟源件一个口径）。"""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    段 = []
    for p in content:
        if isinstance(p, dict) and p.get("type") == "text":
            段.append(p.get("text") or "")
    return "".join(段)


def _时刻(ms):
    """毫秒时间戳 -> 本地 "HH:MM:SS"；没带或不是数就回空串。"""
    if isinstance(ms, bool) or not isinstance(ms, (int, float)):
        return ""
    try:
        return datetime.datetime.fromtimestamp(ms / 1000).strftime("%H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return ""


def _逐条(路, 坏=None):
    """逐行吐 (行号, 字典)。.zstd 会话日志按解压流读，空行和坏行跳过。

    2026-12-01 全审第 17 步第 2 条：坏行跳过这件事原来没人知道（摘到的是前一条完整消息，
    也照样当「最后一句」）。坏 给了就把坏行数累进 坏[0]，由 摘() 换成一句降级提示。
    """
    if zstd is None:
        raise ValueError("这台机器没装 zstandard，解不开 .zstd 会话日志；"
                         "先装 zstandard，或换一条日志")
    with open(路, "rb") as fh:
        with zstd.ZstdDecompressor().stream_reader(fh) as rd:
            stream = io.TextIOWrapper(rd, encoding="utf-8", errors="replace")
            for 行号, 行 in enumerate(stream, 1):
                if not 行.strip():
                    continue
                try:
                    条 = json.loads(行)
                except Exception:
                    if 坏 is not None:
                        坏[0] += 1
                    continue
                if isinstance(条, dict):
                    yield 行号, 条
                elif 坏 is not None:
                    坏[0] += 1


def 摘(会话号=None, 日志=None, 会话目录=None):
    """摘出最后一条木木的原话，返回上面写的那份字典；摘不到就抛。"""
    路 = _定日志(会话号, 日志, 会话目录)

    最后 = None      # 最后一条木木的话
    在第几行 = 0
    答了 = False
    坏 = [0]

    try:
        for 行号, 条 in _逐条(路, 坏):
            类型 = 条.get("type") or ""
            数据 = 条.get("data") or {}
            if 类型 == "user/message":
                来源 = (数据.get("source") or {}).get("kind") or ""
                话 = _正文(数据.get("content")).strip()
                if not is_human(来源, 话):
                    continue
                最后 = {
                    "time": 条.get("time"),
                    "kind": 显示.get(来源, 来源),
                    "text": 话[:2000],
                    "seq": 条.get("seq"),
                }
                在第几行 = 行号
                答了 = False
            elif 类型 == "assistant/message":
                if 最后 is None:
                    continue
                块们 = (数据.get("message") or {}).get("content") or []
                for p in 块们:
                    if isinstance(p, dict) and p.get("type") == "text" and (p.get("text") or "").strip():
                        答了 = True
                        break
    except (ValueError, FileNotFoundError):
        raise
    except Exception as e:  # 解压/读盘出岔子也不许崩，翻译成人话
        raise ValueError("读日志失败：%s（%s）" % (路, e)) from None

    if 最后 is None:
        raise ValueError("日志里没有木木说的话：%s。确认这条会话里他至少说过一句——"
                         "程序投的（[SWITCHMAN: / [程序]）和子代理转述的不算" % 路)

    会话名 = os.path.basename(os.path.dirname(路)) or os.path.basename(路)
    在哪 = "会话 %s 第 %d 行" % (会话名, 在第几行)
    果 = {
        "原话": 最后["text"],
        "时间": _时刻(最后.get("time")),
        "在哪": 在哪,
        "谁": 最后["kind"],
        "答了没": 答了,
        "序号": 最后.get("seq"),
    }
    if 坏[0]:
        # 有解不开的行：摘到的可能不是真最后一句。照实说，别让人以为这就是全部。
        果["在哪"] = 在哪 + "（⚠ 这份日志里有 %d 行解不开，最后一句后面也许还有内容）" % 坏[0]
        果["坏行"] = 坏[0]
    return 果
