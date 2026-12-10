# -*- coding: utf-8 -*-
"""压缩尝试对账：把插件记的「调压缩 / 结果」两行，和会话日志里的 compaction 事件配对，
判「这一刀到底压成没有」。

2026-12-04 夏沫在宿主 dsh-compaction-basic 里核出：正常提交后发无 error 的 end，catch 里
发带 error 的 end，**失败也发 end**；end 之后还有 flush，flush 可能抛持久化错误。
所以「配对 start/end」不等于成功，这里把三证分开写：

    提交证据 = 同 compactionId 恰好 1 条 summary 且恰好 1 条 end，且 end 的 data 里
               **没有 error 字段**（字段存在但为 null 也算异常，要分开报）
    调用结果 = 尝试账里「结果」那行的 调用结果（还没有就写「在途」）
    持久化   = 这次重读会话日志、并且**这一组确实绑上了**才算「可见」；没绑上不算读到

绑定规则（2026-12-04 插件 1.8.1 落地的真通道，夏沫在 dsh-command-compact 里核过）：

    每趟压缩用一个唯一 commandId，插件把它记成尝试账的「命令」（「调压缩」「结果」两行都记），
    并在「结果」行记下真实「回执」；压缩命令会把 commandId 原样写成 lifecycle 的
    sourceCommandId，成功 handler 回 sourceEventSeq（= summarySeq）。按这个优先级绑：
      一、回执有 compactionId：日志里同 id 的 start.sourceCommandId == 该行「命令」→ 绑上；
      二、否则回执有 sourceEventSeq：找 summary.seq 等于它的那条，拿它的 compactionId，
          再拿同 id start 的 sourceCommandId 与「命令」交叉核对，相等才算绑上；
      三、两者都没有 → 「本次绑定证据不足」，不用时间近邻、不用基线法；
      四、回执 kind=="success" 但没有 sourceEventSeq、也没有 compactionId → 那代表
          「没有可压的历史」（result=null），不是成功边界，也不许拿别的 start 顶上。
    命令与日志 sourceCommandId 不符记「冲突」并列出两边值，不当确定。
    旧账（没有「命令」「回执」）还留着 attemptId 通道兜底；宿主现在不写它。

    三证总判据：绑定确定 + 提交证据有 + 调用结果成功 + 持久化可见 + 无缺项，才「已证实成功」。

    日志完整性（2026-12-04 夏沫口径）：重读日志时统计「读不成 JSON」的行，范围是整份日志
    （第一行读到 EOF，不设时间窗）；只要坏行 > 0，就不敢说「同 id 的 start/summary/end
    各只有一条」，缺项里加一条「日志完整性：N 行读不成 JSON（第 … 行）」、结论落「未确认」，
    但已经查清的绑定事实（绑到哪个 cid、命令核对结果）照旧写出来，不吞。坏行 0 时行为不变。

    python .dsh-switchman\\run\\压缩尝试对账.py [--看] [--干跑]

不给参数等价于 --看 --干跑。--看 按 requestId 一人话一行；--干跑 不写任何文件。
写的时候往 state\\压缩尝试-对账.jsonl 追加一行一结果，并顺手把 state\\交接请求.json
里对得上 requestId 的那份状态改成「已证实」或「未确认」（干跑不改）。

退出码：0 跑完 / 1 读不到尝试账或日志（含日志命中多条、绑不唯一）/ 2 参数不对。
"""
import glob
import io
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import zstandard as zstd

东八 = timezone(timedelta(hours=8))
根 = os.getcwd()
状态夹 = os.path.join(根, ".dsh-switchman", "state")
尝试路 = os.path.join(状态夹, "压缩尝试.jsonl")
对账路 = os.path.join(状态夹, "压缩尝试-对账.jsonl")
请求路 = os.path.join(状态夹, "交接请求.json")
会话根 = os.path.join(os.path.expanduser("~"), ".dsh", "sessions")
用法 = "用法：压缩尝试对账.py [--看] [--干跑] [--机] [--只 <requestId>] [--会话根 <路>]（不给参数＝--看 --干跑）"


def 停(码, 话):
    print(话)
    raise SystemExit(码)


def 毫秒():
    return int(time.time() * 1000)


def 显示(路):
    try:
        return os.path.relpath(路, os.getcwd())
    except Exception:
        return 路


def 钟(毫):
    """毫秒 → 东八「时:分:秒」；拿不到就一个问号，不许崩。"""
    try:
        return datetime.fromtimestamp(毫 / 1000, tz=东八).strftime("%H:%M:%S")
    except Exception:
        return "?"


def 刻(毫):
    """毫秒 → 东八「月-日 时:分:秒」。"""
    try:
        return datetime.fromtimestamp(毫 / 1000, tz=东八).strftime("%m-%d %H:%M:%S")
    except Exception:
        return "?"


def 剪(文, 长=60):
    文 = str(文 or "").replace("\n", " ").strip()
    return 文 if len(文) <= 长 else 文[:长] + "…"


def 报号(号们, 最多=12):
    """把行号列成人话：2、4；超过上限只报前几个和总数。"""
    号们 = sorted(set(x for x in 号们 if isinstance(x, int)))
    if not 号们:
        return ""
    头 = "、".join(str(x) for x in 号们[:最多])
    return 头 if len(号们) <= 最多 else "%s 等 %d 行" % (头, len(号们))


def 时刻毫秒(值):
    """尝试账的 at：ISO 串（JS toISOString）或毫秒数；认不出交回 None。"""
    if isinstance(值, (int, float)) and not isinstance(值, bool):
        return int(值)
    if not isinstance(值, str) or not 值.strip():
        return None
    try:
        return int(datetime.fromisoformat(值.strip().replace("Z", "+00:00")).timestamp() * 1000)
    except Exception:
        return None


def _aid(值):
    """只认非空字符串当 attemptId；None、数字、空串都不算。"""
    if isinstance(值, str) and 值.strip():
        return 值.strip()
    return None


def 取值(对, *名们):
    """字段名兜底：按顺序取第一个存在且非空的值，都没有交回 None。

    回执字段名是插件那边抄过来的（kind / sourceEventSeq / summarySeq / compactionId /
    sourceCommandId / text），但账是纸面契约，万一哪天改了名，这里多列几个常见写法，
    认不出就交回 None 让上层报「回执字段认不出」，不猜。
    """
    if not isinstance(对, dict):
        return None
    for 名 in 名们:
        if 名 in 对 and 对[名] not in (None, "", [], {}):
            return 对[名]
    return None


def 工作区名(路):
    """C:\\...\\default-workspace → --C-Users-...-default-workspace--（宿主那套目录名）。"""
    return "--%s--" % _slug(路.rstrip("\\/"))


def _slug(路):
    out = []
    上一 = False
    for 字 in 路:
        if ("0" <= 字 <= "9") or ("A" <= 字 <= "Z") or ("a" <= 字 <= "z"):
            out.append(字)
            上一 = False
        else:
            if not 上一:
                out.append("-")
                上一 = True
    return "".join(out)


def 找日志(会话):
    """先用原样会话号找、再试 session- 前缀；命中不唯一就报错，不取第一条。

    返回 (路, 错话)：找到唯一一份时错话是 None；找不到时两者都是 None；
    命中多条时路由 None、错话里写明几条第几条。
    """
    命中 = []
    工作区夹 = os.path.join(会话根, 工作区名(根))
    for 名 in (会话, "session-" + 会话):
        准 = os.path.join(工作区夹, 名, "session.v4.jsonl.zstd")
        if os.path.isfile(准):
            命中.append(准)
        for 路 in glob.glob(os.path.join(会话根, "*", 名, "session.v4.jsonl.zstd")):
            命中.append(路)
    去 = []
    见过 = set()
    for 路 in 命中:
        键 = os.path.normcase(os.path.abspath(路))
        if 键 in 见过:
            continue
        见过.add(键)
        去.append(路)
    if not 去:
        return None, None
    if len(去) > 1:
        return None, "命中 %d 条：%s" % (len(去), "；".join(显示(路) for 路 in 去[:3]))
    return 去[0], None


def 读压缩事件(路):
    """重读一遍会话日志，只收 compaction/* 事件；坏行要连「不带压缩字样」的也数到。

    返回 (事们, 坏行号们)：整份日志逐行解析，空行跳过，读不成 JSON 的记行号、不抛；
    文件读不动才抛 OSError。范围是整份日志（第一行到 EOF），不设时间窗——坏行可能
    藏在任何地方，包括压缩事件之前/之后，所以统计不做窗口裁剪。
    """
    事 = []
    坏 = []
    减 = zstd.ZstdDecompressor()
    with open(路, "rb") as f:
        文 = io.TextIOWrapper(减.stream_reader(f), encoding="utf-8", errors="replace")
        for 行号, 行 in enumerate(文, 1):
            if not 行.strip():
                continue
            try:
                o = json.loads(行)
            except Exception:
                坏.append(行号)
                continue
            if not isinstance(o, dict):
                continue
            类 = o.get("type")
            if not isinstance(类, str) or not 类.startswith("compaction/"):
                continue
            数 = o.get("data") or {}
            cid = 数.get("compactionId")
            if not cid:
                continue
            事.append({
                "type": 类,
                "seq": o.get("seq"),
                "time": o.get("time") if isinstance(o.get("time"), (int, float)) else None,
                "cid": cid,
                "attemptId": _aid(数.get("attemptId")),
                "sourceCommandId": 数.get("sourceCommandId"),
                # error 的「不存在 / 存在但为 null / 存在且有值」三态要分开，不能只存值
                "error在": "error" in 数,
                "error": 数.get("error"),
            })
    return 事, 坏


def 读尝试账():
    """返回 (行们, 坏行号们, 错话)。每行补一个 _行号（1 起）；文件不在时错话是「不在」。"""
    try:
        with open(尝试路, "r", encoding="utf-8") as f:
            文 = f.read()
    except FileNotFoundError:
        return None, [], "不在"
    except OSError as e:
        return None, [], "读不动（%s）" % e
    行们 = []
    坏 = []
    for 行号, 行 in enumerate(文.splitlines(), 1):
        if not 行.strip():
            continue
        try:
            行o = json.loads(行)
        except Exception:
            坏.append(行号)
            continue
        if isinstance(行o, dict):
            行o["_行号"] = 行号
            行们.append(行o)
        else:
            坏.append(行号)
    return 行们, 坏, None


def 分堆(行们):
    堆 = {}
    for 行 in 行们:
        rid = 行.get("requestId")
        if not rid:
            continue
        堆.setdefault(str(rid), []).append(行)
    return 堆


def 列(事们, 类, cid):
    """同 id 的同类事件全列出来，不替调用方挑一条。"""
    return [e for e in 事们 if e["type"] == 类 and e["cid"] == cid]


def _近(候选):
    """候选 start 里最近的一条（只用于显示，不用于判定归属）。"""
    if not 候选:
        return None
    return min(候选, key=lambda e: (e["time"] or 0, e["seq"] or 0))


def 对一笔(rid, 组, 缓冲):
    """算一个 requestId 的三证与结论。

    判定顺序：先定下界（最后一次带 at 的调压缩），再看日志能不能唯一找到，
    再看有没有 start，再靠 attemptId 绑「这一次」，绑上了才谈三证。
    时间近邻只用来给人看「候选是谁」，绝不拿来当归属。
    """
    调行 = [r for r in 组 if r.get("阶段") == "调压缩"]
    结行 = [r for r in 组 if r.get("阶段") == "结果"]
    提示 = []

    下界 = None
    末调 = None
    for r in 调行:
        t = 时刻毫秒(r.get("at"))
        if t is None:
            提示.append("调压缩行缺 at（第 %s 行）" % (r.get("_行号") or "?"))
            continue
        if 下界 is None or t >= 下界:
            下界 = t
            末调 = r

    会话 = (末调 or (结行[-1] if 结行 else None) or 组[-1]).get("会话") or ""
    目标段 = (末调 or {}).get("目标段") or None
    attemptId = _aid((末调 or {}).get("attemptId"))

    结行用 = []
    结果缺at号 = []
    for r in 结行:
        t = 时刻毫秒(r.get("at"))
        if t is None:
            结果缺at号.append(r.get("_行号"))
            提示.append("结果行缺 at（第 %s 行），没拿来用" % (r.get("_行号") or "?"))
            continue
        if 下界 is not None and t < 下界:
            提示.append("结果行早于最后一次调压缩（第 %s 行），没拿来用"
                        % (r.get("_行号") or "?"))
            continue
        a = _aid(r.get("attemptId"))
        if attemptId is not None and a is not None and a != attemptId:
            提示.append("结果行属于别的 attemptId（第 %s 行），没拿来用"
                        % (r.get("_行号") or "?"))
            continue
        结行用.append(r)
    末结 = 结行用[-1] if 结行用 else None

    调用结果 = (末结 or {}).get("调用结果") or "在途"
    调用原因 = (末结 or {}).get("原因") or ""

    命令 = 取值(末结 or {}, "命令", "commandId", "commandID")
    if isinstance(命令, str) and 命令.strip():
        命令 = 命令.strip()
    else:
        命令 = None
    回执 = (末结 or {}).get("回执")
    if not isinstance(回执, dict) or not 回执:
        回执 = None
    回执刀 = 取值(回执, "compactionId", "compaction_id", "压缩刀", "刀")
    回执seq = 取值(回执, "sourceEventSeq", "source_event_seq", "summarySeq", "summary_seq")
    回执kind = 取值(回执, "kind", "结果", "type")

    果 = {
        "对账于毫秒": 毫秒(),
        "requestId": rid,
        "会话": 会话,
        "目标段": 目标段,
        "请求时刻毫秒": 下界,
        "调用结果": 调用结果,
        "调用原因": 调用原因 or None,
        "命令": 命令,
        "回执": 回执,
        "attemptId": attemptId,
        "绑定": "未判",
        "绑定依据": None,
        "候选数": 0,
        "候选最近": None,
        "压缩刀": None,
        "证据明细": None,
        "提交证据": "未判",
        "持久化": "未确认",
        "结论": "未确认",
        "缺": [],
        "提示": 提示,
        "日志路": None,
        "日志坏行": [],
    }

    if 下界 is None:
        果["缺"] = ["调用时刻（尝试账里没有带 at 的「调压缩」行%s）"
                    % ("" if 调行 else "，只有前置不过")]
        return 果

    if not 会话:
        果["缺"] = ["会话（尝试账里没写会话号）"]
        return 果

    if 会话 not in 缓冲:
        路, 错 = 找日志(会话)
        if 路 is None:
            缓冲[会话] = (None, [], 错 or "找不到日志", None)
        else:
            try:
                事们, 坏 = 读压缩事件(路)
                缓冲[会话] = (事们, 坏, None, 路)
            except Exception as e:
                缓冲[会话] = (None, [], "读不动（%s）" % e, 路)
    事们, 日志坏, 日志错, 日志路 = 缓冲[会话]
    果["日志路"] = 日志路
    果["日志坏行"] = 日志坏

    if 事们 is None:
        if 日志错 and "命中" in 日志错:
            果["结论"] = "未确认（会话日志命中多条）"
        else:
            果["结论"] = "未确认（日志读不到）"
        果["提交证据"] = "无（日志读不到）"
        果["缺"] = ["日志（%s）" % 日志错]
        return 果

    日志坏话 = None
    if 日志坏:
        日志坏话 = ("日志完整性：%d 行读不成 JSON（第 %s 行）"
                   % (len(日志坏), 报号(日志坏)))

    def 落(果行):
        """坏行存在时补一条完整性缺项、结论压成未确认；绑定事实原样留着。

        2026-12-04 夏沫的口径：坏行里可能藏着同 id 的重复事件，「同 id 各只有一条」
        就证不出来；唯一性不成立时不许判已证实，但已经查清的 cid / seq / 命令核对照写。
        """
        if 日志坏话:
            果行["缺"] = list(果行.get("缺") or []) + [日志坏话]
            果行["结论"] = "未确认"
        return 果行

    候选 = [e for e in 事们
            if e["type"] == "compaction/start"
            and e["time"] is not None and e["time"] >= 下界]
    果["候选数"] = len(候选)
    近 = _近(候选)
    if 近 is not None:
        果["候选最近"] = {"seq": 近["seq"], "time": 近["time"]}

    起 = None
    依据 = None
    争 = None      # 绑定冲突的说明
    不足 = None    # 绑不上的原因
    结论话 = "未确认（本次绑定证据不足）"

    def 找起(cid):
        return [e for e in 事们 if e["type"] == "compaction/start" and e["cid"] == cid]

    def 核命令(事):
        """回执指到的那条 start，用它的 sourceCommandId 与尝试账的「命令」交叉核对。"""
        if 命令 is None:
            return "不足", "尝试账没记「命令」，回执指到 %s 也交叉核对不了" % 事["cid"]
        日志命令 = 事.get("sourceCommandId")
        if 日志命令 == 命令:
            return "确定", None
        return "冲突", ("命令与日志 sourceCommandId 不符（尝试账 %r / 日志 %r）"
                       % (命令, 日志命令))

    if 回执刀:
        # 一、回执直接给了 compactionId
        同 = 找起(回执刀)
        if not 同:
            不足 = "回执的 compactionId=%s 在日志里没有对应 start" % 回执刀
            结论话 = "未确认（回执 compactionId 在日志里没有对应 start）"
        elif len(同) > 1:
            争 = ("回执的 compactionId=%s 在日志里有 %d 条 start（%s），不挑一个"
                  % (回执刀, len(同), "、".join("#%s" % e["seq"] for e in 同)))
        else:
            态, 话 = 核命令(同[0])
            if 态 == "确定":
                起 = 同[0]
                依据 = "回执 compactionId + sourceCommandId 交叉核对"
            elif 态 == "冲突":
                争 = 话
            else:
                不足 = 话
    elif 回执seq is not None:
        # 二、回执只给 seq：先靠 summary.seq 找刀，再交叉核对命令
        序 = 回执seq
        if isinstance(序, str) and 序.strip().isdigit():
            序 = int(序.strip())
        摘们 = [e for e in 事们
                if e["type"] == "compaction/summary" and e["seq"] == 序]
        if not 摘们:
            不足 = "回执的 sourceEventSeq=%s 在日志里找不到对应 summary" % 回执seq
            结论话 = "未确认（回执 seq 在日志里找不到 summary）"
        else:
            cid们 = []
            for e in 摘们:
                if e["cid"] not in cid们:
                    cid们.append(e["cid"])
            if len(cid们) > 1:
                争 = ("回执的 sourceEventSeq=%s 对到 %d 条不同 compactionId（%s），不挑一个"
                      % (回执seq, len(cid们), "、".join(cid们)))
            else:
                同 = 找起(cid们[0])
                if not 同:
                    不足 = ("回执 seq=%s 的 summary 有，但它那条 start 不在日志里"
                            % 回执seq)
                    结论话 = "未确认（回执 seq 的 start 不在日志里）"
                elif len(同) > 1:
                    争 = ("回执 seq=%s 指到的 compactionId=%s 有 %d 条 start，不挑一个"
                          % (回执seq, cid们[0], len(同)))
                else:
                    态, 话 = 核命令(同[0])
                    if 态 == "确定":
                        起 = 同[0]
                        依据 = "回执 sourceEventSeq + sourceCommandId 交叉核对"
                    elif 态 == "冲突":
                        争 = 话
                    else:
                        不足 = 话
    elif str(回执kind or "").lower() == "success":
        # 四、result=null 也会回 kind=success，但没有 seq → 没有可压的历史，不是成功边界
        果["绑定"] = "不足"
        果["提交证据"] = "无（没有可压的历史）"
        果["结论"] = "未确认（没有可压的历史（回执无 seq））"
        果["缺"] = ["没有可压的历史（回执 kind=success，但没有 sourceEventSeq / compactionId）"]
        return 落(果)
    elif attemptId:
        # 旧账兜底：宿主现在不写 attemptId，这段留着给上一版账
        if not 候选:
            果["绑定"] = "无候选"
            果["提交证据"] = "无（没找到 start）"
            果["结论"] = "未确认（日志里没找到对应压缩事件）"
            果["缺"] = ["日志里没找到对应压缩事件（下界 %s 之后没有 start）" % 刻(下界)]
            return 落(果)
        配上 = [e for e in 候选 if e.get("attemptId") == attemptId]
        if len(配上) == 1:
            起 = 配上[0]
            依据 = "attemptId（旧通道）"
        elif len(配上) > 1:
            争 = ("本次 attempt 在日志里有 %d 条 start（%s），不挑一个"
                  % (len(配上), "、".join("#%s" % e["seq"] for e in 配上)))
        else:
            不足 = "本次绑定证据不足（日志里没有 attemptId=%s 的 start）" % attemptId
    else:
        # 三、没有回执可用、也没有旧 attemptId
        if 回执:
            提示.append("回执字段认不出（有：%s），没拿它绑"
                        % "、".join(str(k) for k in 回执.keys()))
        不足 = ("本次绑定证据不足（尝试账没记「命令」，回执也没有可用的 "
                "compactionId / sourceEventSeq）")

    if 起 is None:
        果["绑定"] = "冲突" if 争 else "不足"
        果["提交证据"] = "无（绑定冲突）" if 争 else "未判（绑定不确定）"
        果["结论"] = "未确认" if 争 else 结论话
        果["缺"] = [争] if 争 else [不足 or "本次绑定证据不足"]
        return 落(果)

    果["绑定"] = "确定"
    果["绑定依据"] = 依据
    cid = 起["cid"]
    # 这一组确实绑上、读到了，才标可见（夏沫复审第一条：不许提前标）
    果["持久化"] = "可见"

    起们 = 列(事们, "compaction/start", cid)
    摘们 = 列(事们, "compaction/summary", cid)
    终们 = 列(事们, "compaction/end", cid)
    果["证据明细"] = {
        "start": len(起们),
        "summary": len(摘们),
        "end": len(终们),
        "end错误": [("无字段" if not e["error在"]
                    else ("null" if e["error"] is None else 剪(e["error"], 40)))
                   for e in 终们],
    }
    果["压缩刀"] = {
        "compactionId": cid,
        "start": {"seq": 起["seq"], "time": 起["time"]},
        "summary": [{"seq": e["seq"], "time": e["time"]} for e in 摘们],
        "end": [{"seq": e["seq"], "time": e["time"],
                 "error在": e["error在"], "error": e["error"]} for e in 终们],
    }

    缺 = []
    提交 = None
    if len(起们) != 1:
        提交 = "无（同 id 有 %d 个 start）" % len(起们)
        缺.append("同 id 有 %d 条 start（%s），不挑一个"
                  % (len(起们), "、".join("#%s" % e["seq"] for e in 起们)))
    elif len(摘们) != 1:
        提交 = "无（没有 summary）" if not 摘们 else "无（同 id 有 %d 个 summary）" % len(摘们)
        缺.append("同 id 有 %d 条 summary（%s）" % (len(摘们), "、".join("#%s" % e["seq"] for e in 摘们))
                  if 摘们 else "同 id 没有 summary")
    elif len(终们) != 1:
        提交 = "无（没有 end）" if not 终们 else "无（同 id 有 %d 个 end）" % len(终们)
        缺.append("同 id 有 %d 条 end（%s）" % (len(终们), "、".join("#%s" % e["seq"] for e in 终们))
                  if 终们 else "同 id 没有 end")
    else:
        终 = 终们[0]
        if not 终["error在"]:
            提交 = "有"
        elif 终["error"] is None:
            提交 = "无（end 的 error 是 null）"
            缺.append("提交证据（end 的 error 字段存在但为 null）")
        else:
            提交 = "无（end 带 error：%s）" % 剪(终["error"], 40)
            缺.append("提交证据（end 带 error：%s）" % 剪(终["error"], 40))

    if 提交 != "有" and not any(x.startswith("提交证据") for x in 缺):
        缺.append("提交证据（%s）" % 提交)

    if 结行 and not 结行用 and 结果缺at号:
        缺.append("结果行缺 at（第 %s 行），本次结果不可用"
                  % ("、".join(str(x) for x in 结果缺at号 if isinstance(x, int)) or "?"))

    if 调用结果 == "在途":
        缺.append("调用结果（还没有「结果」行）")
    elif 调用结果 != "成功":
        缺.append("调用成功（尝试账报%s%s）"
                  % (调用结果, ("：" + 剪(调用原因, 40)) if 调用原因 else ""))
    if 调用结果 == "失败" and 提交 == "有":
        缺.append("冲突：调用报失败，日志里有 summary 与无 error 的 end")

    果["提交证据"] = 提交
    果["缺"] = 缺
    齐 = (果["绑定"] == "确定" and 果["提交证据"] == "有"
          and 果["调用结果"] == "成功" and 果["持久化"] == "可见" and not 缺)
    果["结论"] = "已证实成功" if 齐 else "未确认"
    return 落(果)


def 一句话(果):
    """一行里把七样报全：请求时刻、调用结果、绑定、刀、起/摘/终、提交、持久化、结论。"""
    部 = [刻(果["请求时刻毫秒"]) if 果["请求时刻毫秒"] else "请求时刻不明"]
    if 果["目标段"]:
        部.append("段=%s|%s" % (果["目标段"].get("天") or "?",
                               果["目标段"].get("段") or "?"))
    部.append("调用=%s" % 果["调用结果"])
    绑定 = 果.get("绑定")
    if 绑定 == "确定":
        部.append("绑定=确定")
    elif 绑定 == "不足":
        近 = 果.get("候选最近")
        if 果.get("候选数"):
            部.append("绑定=不足（候选 %d 条%s）"
                      % (果["候选数"],
                         "，最近 #%s %s" % (近["seq"], 钟(近["time"])) if 近 else ""))
        else:
            部.append("绑定=不足")
    elif 绑定 == "冲突":
        部.append("绑定=冲突")
    elif 绑定 == "无候选":
        部.append("绑定=无候选")
    else:
        部.append("绑定=未判")

    刀 = 果.get("压缩刀")
    if 刀 is None:
        部.append("刀=（未绑定，候选 %d 条）" % (果.get("候选数") or 0)
                  if 果.get("候选数") else "刀=（没找到）")
    else:
        部.append("刀=%s" % 刀["compactionId"][:8])
        部.append("起=#%s %s" % (刀["start"]["seq"], 钟(刀["start"]["time"])))
        if len(刀["summary"]) == 1:
            部.append("摘=#%s %s" % (刀["summary"][0]["seq"], 钟(刀["summary"][0]["time"])))
        elif len(刀["summary"]) > 1:
            部.append("摘=%s（%d 条）"
                      % ("、".join("#%s" % e["seq"] for e in 刀["summary"]), len(刀["summary"])))
        else:
            部.append("摘=没有")
        if len(刀["end"]) == 1:
            终 = 刀["end"][0]
            段 = "终=#%s %s" % (终["seq"], 钟(终["time"]))
            if 终["error在"]:
                段 += "（error=null）" if 终["error"] is None else "（带 error：%s）" % 剪(终["error"], 40)
            部.append(段)
        elif len(刀["end"]) > 1:
            部.append("终=%s（%d 条）"
                      % ("、".join("#%s" % e["seq"] for e in 刀["end"]), len(刀["end"])))
        else:
            部.append("终=没有")

    部.append("提交=%s" % 果["提交证据"])
    部.append("持久化=%s" % 果["持久化"])
    行 = "  ".join(部) + "  → " + 果["结论"]
    if 果["缺"]:
        行 += "；缺：" + "、".join(果["缺"])
    if 果.get("提示"):
        行 += "；提示：" + "、".join(果["提示"])
    return 行


def 改交接请求(结果们):
    """对得上 requestId 的那份交接请求，状态改成「已证实」/「未确认」。"""
    try:
        with open(请求路, "r", encoding="utf-8") as f:
            现 = json.load(f)
    except FileNotFoundError:
        return "交接请求不在，没改"
    except Exception as e:
        return "交接请求读不动（%s），没改" % 剪(e, 40)
    if not isinstance(现, dict):
        return "交接请求不是 JSON 对象，没改"
    对 = [x for x in 结果们 if 现.get("requestId") and x["requestId"] == 现["requestId"]]
    if not 对:
        return "交接请求跟这次对账对不上，没改"
    新 = "已证实" if 对[-1]["结论"].startswith("已证实") else "未确认"
    if 现.get("状态") == 新:
        return "交接请求本来就是「%s」" % 新
    现["状态"] = 新
    try:
        with open(请求路, "w", encoding="utf-8", newline="\n") as f:
            json.dump(现, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except OSError as e:
        return "交接请求写不进去（%s），没改成" % 剪(e, 40)
    return "交接请求：状态改成「%s」" % 新


def main(参):
    global 会话根
    if 参 in (["-h"], ["--help"], ["help"]):
        print(用法)
        return 0
    机 = False
    只 = None
    选项 = []
    i = 0
    while i < len(参):
        a = 参[i]
        if a in ("--看", "--干跑"):
            选项.append(a)
            i += 1
            continue
        if a == "--机":
            机 = True
            i += 1
            continue
        if a in ("--只", "--会话根"):
            if i + 1 >= len(参):
                停(2, "参数不对：%s 后面没跟值\n%s" % (a, 用法))
            if a == "--只":
                只 = 参[i + 1].strip()
            else:
                会话根 = os.path.abspath(参[i + 1])
            i += 2
            continue
        停(2, "参数不对：认不得 %s\n%s" % (a, 用法))
    参 = 选项

    干跑 = ("--干跑" in 参) or (not 参) or 机

    行们, 坏行号们, 错 = 读尝试账()
    if 行们 is None:
        if 机:
            print(json.dumps({"ok": False, "类": "没有尝试账",
                              "错": ("还没有尝试账：%s" % 显示(尝试路)) if 错 == "不在"
                              else ("读不到尝试账：%s（%s）" % (显示(尝试路), 错))},
                             ensure_ascii=False))
            return 1
        if 错 == "不在":
            停(1, "还没有尝试账：%s" % 显示(尝试路))
        停(1, "读不到尝试账：%s（%s）" % (显示(尝试路), 错))
    # 第 20 轮：坏行是账本身的事实，照报；机读时只能进 JSON/stderr，不许先撂一句人话。
    if 坏行号们:
        if 机:
            sys.stderr.write("尝试账第 %s 行读不成 JSON，跳过。\n" % 报号(坏行号们))
        else:
            print("尝试账第 %s 行读不成 JSON，跳过。" % 报号(坏行号们))
    堆 = 分堆(行们)
    if not 堆:
        if 机:
            print(json.dumps({"ok": False, "类": "没有尝试账", "错": "尝试账里一条都分不出"},
                             ensure_ascii=False))
            return 1
        停(1, "还没有尝试账：%s" % 显示(尝试路))
    # --只：执行范围就收在这里——账照整份读（完整性、坏行依据都不丢），
    # 但从这一行往后只对目标那一组跑判据，别人的日志一行都不读、别人的坏行也不污染退出码。
    if 只 is not None:
        堆 = {rid: 组 for rid, 组 in 堆.items() if str(rid) == 只}
        if not 堆:
            if 机:
                print(json.dumps({"ok": False, "类": "没有这一笔",
                                  "错": "尝试账里没有 requestId %s" % 只,
                                  "账坏行": 报号(坏行号们) if 坏行号们 else ""},
                                 ensure_ascii=False))
                return 1
            停(1, "尝试账里没有 requestId %s" % 只)

    缓冲 = {}
    结果们 = [对一笔(rid, 组, 缓冲) for rid, 组 in 堆.items()]
    结果们.sort(key=lambda x: (x["请求时刻毫秒"] or 0, x["requestId"]))

    日志坏 = 0
    for 果 in 结果们:
        if not 机:
            print(一句话(果))
        if 果["结论"] in ("未确认（日志读不到）", "未确认（会话日志命中多条）"):
            日志坏 += 1

    # --机：给宿主读的一行一 JSON（只问一笔时就是这一笔）。不开写、不打印人话。
    if 机:
        选 = [x for x in 结果们 if 只 is None or str(x.get("requestId") or "") == 只]
        if not 选:
            print(json.dumps({"ok": False, "错": "尝试账里没有这一笔（requestId %s）" % (只 or "?")},
                             ensure_ascii=False))
            return 1
        for 果 in 选:
            刀 = 果.get("压缩刀")
            print(json.dumps({
                "ok": True,
                "requestId": 果.get("requestId"),
                "结论": 果.get("结论"),
                "提交证据": 果.get("提交证据"),
                "持久化": 果.get("持久化"),
                "调用结果": 果.get("调用结果"),
                "绑定": 果.get("绑定"),
                "缺": 果.get("缺") or [],
                "候选数": 果.get("候选数") or 0,
                "刀": None if not isinstance(刀, dict) else {
                    "compactionId": 刀.get("compactionId"),
                    "startSeq": (刀.get("start") or {}).get("seq"),
                    "startMs": (刀.get("start") or {}).get("time"),
                    "摘要条数": len(刀.get("summary") or []),
                    "终条数": len(刀.get("end") or []),
                },
            }, ensure_ascii=False))
        return 1 if 日志坏 else 0

    已报 = set()
    for 果 in 结果们:
        if 果.get("日志坏行") and 果.get("会话") not in 已报:
            已报.add(果.get("会话"))
            print("日志 %s：第 %s 行像压缩事件但读不成 JSON，跳过。"
                  % ((果.get("会话") or "?")[:8], 报号(果["日志坏行"])))

    已证实 = sum(1 for x in 结果们 if x["结论"].startswith("已证实"))
    未确认 = len(结果们) - 已证实
    print("共 %d 个请求：已证实 %d、未确认 %d" % (len(结果们), 已证实, 未确认))

    if 干跑:
        print("干跑，没写任何文件。")
    else:
        try:
            os.makedirs(状态夹, exist_ok=True)
            with open(对账路, "a", encoding="utf-8", newline="\n") as f:
                for 果 in 结果们:
                    f.write(json.dumps(果, ensure_ascii=False) + "\n")
        except OSError as e:
            停(1, "对账写不进去 %s：%s" % (显示(对账路), e))
        print("对账写到 %s" % 显示(对账路))
        print(改交接请求(结果们))

    return 1 if 日志坏 else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main(sys.argv[1:]))
