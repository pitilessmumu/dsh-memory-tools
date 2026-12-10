# coding: utf-8
"""摘原话模块的单模块测试：不碰主程序，直接喂它、逐条对返回。

跑法：python .dsh-switchman\\v3\\run\\模块\\摘原话\\测试.py
假会话日志造在 tempfile.mkdtemp 里（zstd 压缩的 v4 jsonl，跟真日志一个格式），
不碰真的会话日志、不写任何真文件。
预期全是写死的：它该怎么返回我知道，所以结果必须一字不差。
"""
import datetime
import json
import os
import sys
import tempfile

import zstandard as zstd

# 2026-11-14 00:42 木木：路径只认登记表——本文件不再改 sys.path；跑它先设 PYTHONPATH=.dsh-switchman\v3\run

from 模块 import 摘原话  # noqa: E402

错 = []
过 = [0]   # 过几项——结论行要报数，不能只说「失败 N 条」


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 抛(f):
    try:
        f()
    except Exception as e:
        return type(e).__name__
    return "没抛"


def 毫秒(时, 分, 秒):
    return int(datetime.datetime(2026, 11, 12, 时, 分, 秒).timestamp() * 1000)


def 造(底, 名, 行):
    """造一份假会话日志：<底>/层-甲/<名>/session.v4.jsonl.zstd。

    真日志在 sessions/<一层>/session-<号>/ 下，所以这里也套一层，别让测试数据和
    真结构不一样——找日志的花样就是按这个层次写的。
    """
    目录 = os.path.join(底, "层-甲", 名)
    os.makedirs(目录, exist_ok=True)
    路 = os.path.join(目录, "session.v4.jsonl.zstd")
    if 行:
        原文 = ("\n".join(json.dumps(x, ensure_ascii=False) for x in 行) + "\n").encode("utf-8")
    else:
        原文 = b""
    with open(路, "wb") as f:
        f.write(zstd.ZstdCompressor().compress(原文))
    return 路


def 用户(kind, 话, 时, 序号):
    return {"type": "user/message", "time": 时, "seq": 序号,
            "data": {"source": {"kind": kind},
                     "content": [{"type": "text", "text": 话}]}}


def 回话(话):
    return {"type": "assistant/message",
            "data": {"message": {"content": [{"type": "text", "text": 话}]}}}


底 = tempfile.mkdtemp(prefix="摘原话-测-")

# 一、正常摘一条：程序投的、子代理转述的、空回话、空行都要跳过
造(底, "session-测-1", [
    用户("user", "第一句", 毫秒(0, 0, 1), 1),
    回话("答第一句"),
    用户("user", "[SWITCHMAN:WATERMARK] 水位", 毫秒(0, 0, 2), 2),
    用户("dictation", "第二句 语音", 毫秒(0, 0, 3), 3),
    用户("user", "Background subagent xxx finished and will do no further work", 毫秒(0, 0, 4), 4),
    回话("  "),
    "",
    用户("user", "最后一句", 毫秒(1, 37, 12), 7),
    回话(""),
])
得 = 摘原话.摘(会话号="测-1", 会话目录=底)
核("正常-原话", 得["原话"], "最后一句")
核("正常-时间", 得["时间"], "01:37:12")
# 造 里故意塞了一行解不开的：现在不许闷着——在哪 后面要带上「几行解不开」的降级提示。
核("正常-在哪带降级提示", 得["在哪"],
   "会话 session-测-1 第 8 行（⚠ 这份日志里有 1 行解不开，最后一句后面也许还有内容）")
核("正常-坏行数", 得.get("坏行"), 1)
核("正常-谁", 得["谁"], "打的")
核("正常-答了没", 得["答了没"], False)
核("正常-序号", 得["序号"], 7)

# 二、这句之后有二夏的文字回话：答了没 要变 True，谁 按 kind 写「说的」
造(底, "session-测-2", [
    用户("dictation", "这句答过了", 毫秒(2, 5, 9), 9),
    回话("答了"),
])
得 = 摘原话.摘(日志=os.path.join(底, "层-甲", "session-测-2", "session.v4.jsonl.zstd"))
核("答过-原话", 得["原话"], "这句答过了")
核("答过-时间", 得["时间"], "02:05:09")
核("答过-在哪", 得["在哪"], "会话 session-测-2 第 1 行")
核("答过-谁", 得["谁"], "说的")
核("答过-答了没", 得["答了没"], True)
核("答过-序号", 得["序号"], 9)

# 三、日志为空：摘不出来 -> ValueError
造(底, "session-空", [])
核("空日志要抛", 抛(lambda: 摘原话.摘(日志=os.path.join(底, "层-甲", "session-空", "session.v4.jsonl.zstd"))),
   "ValueError")

# 四、日志不存在：直接给路径 -> FileNotFoundError
核("日志不存在要抛", 抛(lambda: 摘原话.摘(日志=os.path.join(底, "没有这份", "session.v4.jsonl.zstd"))),
   "FileNotFoundError")
核("会话号找不到要抛", 抛(lambda: 摘原话.摘(会话号="没有这个会话", 会话目录=底)),
   "FileNotFoundError")

# 五、参数是空的：会话号和日志都不给 -> ValueError
核("参数全空要抛", 抛(lambda: 摘原话.摘()), "ValueError")
核("参数全空白要抛", 抛(lambda: 摘原话.摘(会话号="  ", 日志="  ")), "ValueError")
核("参数类型不对要抛", 抛(lambda: 摘原话.摘(会话号=123)), "ValueError")

print("摘原话测试 共 %d 项：过 %d、不过 %d，退 %d"
      % (过[0] + len(错), 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
print("合计：过 %d 败 %d" % (过[0], len(错)))
sys.exit(1 if 错 else 0)
