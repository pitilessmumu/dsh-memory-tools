# -*- coding: utf-8 -*-
"""交接-钟拍.py — 压缩（进小黑屋）之前，把这一段的「拍」全拍出来，**每条带天**。

为什么要有它（木木 2026-11-18 06:06 定死的一条）：
压缩那一刻看不见零点在哪边，跨天的会话会被当成一天；带上天，跨天一眼就看得见。
所以交接文档里必须有这一节，而且是**压缩前强制刷新**过的（不许拿十分钟缓存糊弄）。

做什么：
  1. 强制刷新钟索引：调 `模块\\写轴\\内部\\钟索引.py` 的 `建壳()`，从会话日志重算这一壳的账
     （模块没有/没装 zstandard → 退成只读盘上的账，表尾照实写明「没刷」）。
  2. 拿 cwd + 会话号（8 位）+ 一个时间窗（默认最近 30 小时），把窗里的拍取出来。
     会话号在这一窗里一拍都没有 → 退一步：按时间窗把**所有会话段**的拍都扫进来
     （宁可多列几段，也不能空着）。
  3. 按天分组渲染成 markdown：拍多的那天列首末 + 「这一天 N 拍，从 X 到 Y」，
     拍少（≤20 拍）的那天全列；总行数上限 80 行，超了就只列首末并注明省略。
  4. 表尾钉一行「跨天：几天、哪几天、共几拍」——这一行就是这张表的意义所在。

fail-open（硬要求）：拿不到钟、python 跑挂、任何异常 —— 只吐一行
`- 钟拍没拿到：<原因>`，退 0。绝不能让压缩因为这一段失败。

用法：
  python .dsh-switchman\\run\\交接-钟拍.py --session aef2fa70
  python .dsh-switchman\\run\\交接-钟拍.py --session session-aef2fa70-cd51 --hours 30
  python .dsh-switchman\\run\\交接-钟拍.py --from 2026-11-02T22:00:00 --to 2026-11-03T02:00:00
  python .dsh-switchman\\run\\交接-钟拍.py --no-refresh          # 只读盘，不重建索引
  python .dsh-switchman\\run\\交接-钟拍.py --cwd <工作区> --session 8位 --max-rows 80
"""

import argparse
import datetime
import io
import json
import os
import re
import sys
import time

# 脚本自己知道它在哪：<工作区>\.dsh-switchman\run\交接-钟拍.py
HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.abspath(os.path.join(HERE, "..", ".."))
MODULE_ROOT = os.path.join(WORKSPACE, ".dsh-switchman", "v3", "run")

HEADING = "## 钟拍（压缩前强制刷，每条带天）"

# 旧日文件的格式（见 钟索引.py 的 HEAD_RE / TICK_RE）
HEAD_RE = re.compile(r"^\[([0-9a-z]{8})\]\s+(\d+)\s+拍\s+(\d{2}:\d{2}:\d{2})-(\d{2}:\d{2}:\d{2})\s*$")
TICK_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})\s+([木夏])\s*$")
# 新账（一壳一份）的格式
块头_RE = re.compile(r"^\[(\d{10,})\]\s+(\d{10,}|-)\s+(\d+)\s*$")
毫拍_RE = re.compile(r"^(\d{10,})\s+([木夏])\s*$")

PER_DAY_ALL = 20   # 一天 ≤ 这么多拍就全列
ROW_CAP = 80       # 整节行数上限（含标题、日小结、表尾）


def _shell(session):
    """会话号统一成 8 位小写（跟 钟索引._壳名 一个口径）。"""
    return str(session or "").replace("session-", "").strip().lower()[:8]


def _day_of(sec):
    return datetime.datetime.fromtimestamp(float(sec)).strftime("%Y-%m-%d")


def _hms_of(sec):
    return datetime.datetime.fromtimestamp(float(sec)).strftime("%H:%M:%S")


def _read_shell_file(path, lo_sec, hi_sec):
    """读一壳的账（毫秒行）→ [(秒, '木'|'夏')]，只留窗里的。坏块整块丢（同 钟索引）。"""
    out = []
    if not os.path.exists(path):
        return out
    try:
        lines = io.open(path, encoding="utf-8", errors="replace").read().splitlines()
    except Exception:
        return out
    cur = None
    claim = None
    buf = []

    def flush():
        if cur is None or claim is None:
            return
        n, zhi = claim
        if len(buf) != n:
            return
        if any(ms < cur or (zhi is not None and ms >= zhi) for ms, _w in buf):
            return
        for ms, who in buf:
            sec = ms / 1000.0
            if lo_sec <= sec < hi_sec:
                out.append((sec, who))

    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = 块头_RE.match(s)
        if m:
            flush()
            cur = int(float(m.group(1)))
            buf = []
            zhi字 = m.group(2)
            claim = (int(m.group(3)), (int(float(zhi字)) if zhi字 != "-" else None))
            continue
        t = 毫拍_RE.match(s)
        if t and cur is not None:
            buf.append((int(float(t.group(1))), t.group(2)))
    flush()
    return out


def _read_day_files(clock_dir, lo_sec, hi_sec, only_sid=None):
    """读旧日文件（按天一份，HH:MM:SS 行）→ [(秒, '木'|'夏')]，只留窗里的。

    only_sid 给了就只要那一段；没给就把所有会话的段都收（退一步「宁可多列」）。
    """
    out = []
    try:
        names = sorted(n for n in os.listdir(clock_dir) if n.endswith(".txt"))
    except OSError:
        return out
    for name in names:
        day = name[:-4]
        try:
            base = datetime.datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        day0 = base.timestamp()
        if day0 + 86400 <= lo_sec or day0 >= hi_sec:
            continue  # 这一天整段在窗外
        try:
            lines = io.open(os.path.join(clock_dir, name), encoding="utf-8", errors="replace").read().splitlines()
        except Exception:
            continue
        cur = None
        claim = None
        buf = []

        def flush():
            if cur is None:
                return
            if only_sid is not None and cur != only_sid:
                return
            if claim is not None:
                n, a, b = claim
                if len(buf) != n:
                    return  # 拍数不符 → 这段坏了，不采信
            for sec, who in buf:
                if lo_sec <= sec < hi_sec:
                    out.append((sec, who))

        for ln in lines:
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            m = HEAD_RE.match(s)
            if m:
                flush()
                cur = m.group(1)
                claim = (int(m.group(2)), m.group(3), m.group(4))
                buf = []
                continue
            t = TICK_RE.match(s)
            if t and cur is not None:
                buf.append((day0 + int(t.group(1)) * 3600 + int(t.group(2)) * 60 + int(t.group(3)), t.group(4)))
        flush()
    return out


def _try_module(cwd):
    """把 钟索引 模块拿进来（拿不到返回 None，不抛）。"""
    if MODULE_ROOT not in sys.path:
        sys.path.insert(0, MODULE_ROOT)
    try:
        from 模块.写轴.内部 import 钟索引 as Z
        return Z
    except Exception:
        return None


def _refresh(Z, cwd, sid):
    """强制刷新这一壳的钟索引（从会话日志重算）→ 一句人话说明刷成没刷成。

    这是本脚本的「不许用缓存」那一条：建壳() 直接扫会话日志重算，绕开任何十分钟缓存。
    """
    if Z is None:
        return "钟索引模块没装进来，读的是盘上的账（没刷）"
    try:
        if not Z.available():
            return "钟索引缺 zstandard，读的是盘上的账（没刷）"
    except Exception:
        pass
    t0 = time.time()
    try:
        got = Z.建壳(cwd, sid)
        dt = time.time() - t0
        n = got[1] if isinstance(got, (tuple, list)) and len(got) > 1 else None
        成 = bool(got[2]) if (isinstance(got, (tuple, list)) and len(got) > 2) else None
        # 2026-11-18 06:17 复审揪出来的：建壳没刷成时回 (None, 0, False)，
        # 原来只看拍数，照样印「强制刷新…0 拍」——没刷成也说刷了，就是拿缓存糊弄。
        # 06:18 再修：只认第三位那个真假；刷成了但这一壳确实 0 拍，不算没刷成。
        if 成 is False:
            return "没刷成（建壳回了 False），读的是盘上的账"
        if 成 is None and isinstance(n, int) and n <= 0:
            return "没刷成（建壳没回拍数），读的是盘上的账"
        return "强制刷新：建壳 %s，%.1f 秒%s" % (sid, dt, "" if n is None else "，%d 拍" % n)
    except Exception as exc:  # noqa: BLE001 —— 刷新只是「更准」，刷不了照样出表
        return "强制刷新失败（%s），读的是盘上的账" % (exc,)


def _collect(Z, cwd, sid, lo_sec, hi_sec):
    """窗里的拍 → ([(秒, '木'|'夏')], 来源说明, 是不是按时间窗扫了全部会话段)。"""
    rows = []
    notes = []
    clock_dir = os.path.join(cwd, ".dsh-switchman", "state", "clock")
    shell_path = os.path.join(clock_dir, "壳", "%s.txt" % sid) if sid else None

    if sid and shell_path:
        if Z is not None:
            try:
                got = Z.拍们(cwd, sid, int(lo_sec * 1000), int(hi_sec * 1000))
                rows += [(ms / 1000.0, who) for ms, who in got]
                if got:
                    notes.append("钟索引接口")
            except Exception:
                pass
        plain = _read_shell_file(shell_path, lo_sec, hi_sec)
        rows += plain
        if plain:
            notes.append("壳账 %s.txt" % sid)

    swung = False
    if not rows:
        # 退一步：这一壳在窗里一拍都没有 —— 按时间窗把所有会话段都扫进来，宁可多列几段。
        # 但兜底必须有界：2026-11-18 06:18 复审指出，去掉 --hours 以后这里等于「扫全部历史」，
        # 新壳的第一份交接可能写出「跨天 18 天」。兜底只往回看 48 小时。
        swung = True
        兜底底 = max(lo_sec, hi_sec - 48 * 3600)
        if Z is not None:
            try:
                for other in Z._壳们(cwd):
                    try:
                        got = Z.拍们(cwd, other, int(兜底底 * 1000), int(hi_sec * 1000))
                    except Exception:
                        continue
                    rows += [(ms / 1000.0, who) for ms, who in got]
            except Exception:
                pass
        try:
            for other in sorted(os.listdir(os.path.join(clock_dir, "壳"))):
                if other.endswith(".txt") and not other.startswith("."):
                    rows += _read_shell_file(os.path.join(clock_dir, "壳", other), 兜底底, hi_sec)
        except OSError:
            pass
        rows += _read_day_files(clock_dir, 兜底底, hi_sec, only_sid=None)
        if rows:
            notes.append("按时间窗（往回 48 小时）扫了全部会话段")

    # 去重：同一秒同一人只留一条（壳账是毫秒、旧日文件是秒，不去重会把同一拍数成两拍）
    seen = {}
    for sec, who in rows:
        key = (int(sec), who)
        if key not in seen:
            seen[key] = sec
        elif sec < seen[key]:
            seen[key] = sec
    out = sorted(((sec, who) for (s, who), sec in seen.items()))
    return out, "、".join(dict.fromkeys(notes)) if notes else "壳账/日文件", swung


def _render(ticks, sid, window_desc, source, refresh_note, read_at, swung, max_rows=ROW_CAP):
    lines = [HEADING, ""]
    if not ticks:
        lines.append("- 钟拍没拿到：%s 里一条拍都没有" % window_desc)
        lines.append("- %s" % refresh_note)
        lines.append("")
        return lines

    by_day = {}
    for sec, who in ticks:
        by_day.setdefault(_day_of(sec), []).append((sec, who))
    days = sorted(by_day)
    total = len(ticks)

    if swung:
        lines.append("- 这一壳在窗里没有拍，下面是按时间窗扫到的**全部会话段**（宁可多列，不空着）")
    lines.append("- 时间窗：%s — %s" % (window_desc, sid or "（没给会话号，按时间窗）"))
    lines.append("")

    # 每行预算：标题/来源/窗 + 每天一句小结 + 尾两行
    overhead = len([x for x in lines if x]) + len(days) + 3
    budget = max(4, max_rows - overhead)
    if total <= PER_DAY_ALL and total <= budget:
        for day in days:
            for sec, who in by_day[day]:
                lines.append("- %s %s %s" % (day, _hms_of(sec), who))
    else:
        per_day = max(1, min(3, (budget // max(1, len(days))) // 2))
        # 「每天 ≤20 拍全列」要花预算：先按每天「首 per_day + 一句小结 + 末 per_day」留底价，
        # 剩下的预算才拿去把少的那几天全列。2026-11-18 06:18 复审：原来拿全局 budget 当每天
        # 的上限，十七天各十来拍会列到两百多行，撞上硬截把最新的天（含今天）截掉。
        底价 = min(len(days) * (2 * per_day + 1), budget)
        余 = max(0, budget - 底价)
        全列 = set()
        for day in reversed(days):  # 从最新的天往前发预算：不够时先保今天这一天
            if len(by_day[day]) <= PER_DAY_ALL and len(by_day[day]) <= 余:
                全列.add(day)
                余 -= len(by_day[day])
        for day in days:
            got = by_day[day]
            n = len(got)
            if day in 全列:
                # 这一天的拍少（≤20 拍，且预算够），全列（连小结都不用写，看行就是）
                for sec, who in got:
                    lines.append("- %s %s %s" % (day, _hms_of(sec), who))
                continue
            head = got[:per_day]
            tail = got[-per_day:]
            for sec, who in head:
                lines.append("- %s %s %s" % (day, _hms_of(sec), who))
            lines.append(
                "  这一天 %d 拍，从 %s 到 %s（木 %d / 夏 %d）；中间 %d 拍省了，只列首末"
                % (
                    n,
                    _hms_of(got[0][0]),
                    _hms_of(got[-1][0]),
                    sum(1 for _s, w in got if w == "木"),
                    sum(1 for _s, w in got if w == "夏"),
                    max(0, n - len(head) - len(tail)),
                )
            )
            for sec, who in tail:
                lines.append("- %s %s %s" % (day, _hms_of(sec), who))

    # 超过上限：硬截，写明截了几行（宁可少列，也不把文档撑爆）
    if len(lines) > max_rows:
        cut = len(lines) - (max_rows - 5)
        lines = lines[: max_rows - 5]
        lines.append("  （超 %d 行上限，末尾截掉 %d 行；要看全的就翻 state\\clock\\ 里的账）" % (max_rows, cut))

    # 表尾两行：跨天 + 读盘时间
    if len(days) == 1:
        span = "%s（当天没跨天）" % days[0]
    else:
        span = "%s / %s" % (days[0], " / ".join(d[5:] for d in days[1:]))
    lines.append("")
    lines.append("- 跨天：%d 天（%s），共 %d 拍" % (len(days), span, total))
    lines.append("- 读盘时间 %s（%s；来源 %s）" % (read_at, refresh_note, source))
    lines.append("")
    return lines


def _parse_ts(text):
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue
    raise ValueError("看不懂这个时间：%s" % text)


def _刀顶(cwd, sid, 此刻):
    """按会话日志里最后一条 `compaction/start` 定「顶」（严格早于这次开跑）。

    2026-12-09 改：刀账不再追加（宿主那条「拍完就往刀账记一笔」的假追加已停），
    顶直接问会话日志本身——最后一条 compaction/start 才是真落下的刀；亲手按的
    /compact 也在这条路上，被闸拦下的尝试不在。旧刀账的行留着，但不再当顶。

    2026-11-18 06:26 木木指的那块压板：医院量身高的板子不压住头顶，量出来的数就往上蔓延。
    刀就是那块板子：下一次拍从最后一条真刀往后走，左边界自然钉住，十七天的老账进不来。
    没有日志、没有这壳、没有刀 → None，退成有界的兜底，并在表里写明。
    """
    if not sid:
        return None
    Z = _try_module(cwd)
    if Z is None:
        return None
    try:
        root = Z.sessions_root(cwd)
    except Exception:  # noqa: BLE001 —— 找不到会话根就退兜底，不猜目录
        root = None
    if not root:
        return None
    try:
        import zstandard
    except Exception:  # noqa: BLE001 —— 没装解压件就退兜底，不拿刀账冒充
        return None
    best = None
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return None
    for name in names:
        if not name.startswith("session-"):
            continue
        if _shell(name) != sid:
            continue
        p = os.path.join(root, name, "session.v4.jsonl.zstd")
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "rb") as fh:
                # 读法照 段表._扫流：整条流解压、逐行看 type，坏行跳过。
                rd = zstandard.ZstdDecompressor().stream_reader(fh, read_across_frames=True)
                for ln in io.TextIOWrapper(rd, encoding="utf-8", errors="replace"):
                    if '"compaction/start"' not in ln:
                        continue
                    try:
                        o = json.loads(ln)
                    except Exception:  # noqa: BLE001 —— 坏行跳过，别为一行毁掉整把顶
                        continue
                    if not isinstance(o, dict) or o.get("type") != "compaction/start":
                        continue
                    t = o.get("time")
                    if isinstance(t, bool) or not isinstance(t, (int, float)) or t <= 0:
                        continue
                    v = float(t) / 1000.0
                    if v >= 此刻:
                        continue
                    if best is None or v > best:
                        best = v
        except Exception:  # noqa: BLE001 —— 这一份日志读不动就跳下一份
            continue
    return best


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--cwd", default=WORKSPACE)
    ap.add_argument("--session", default="")
    ap.add_argument("--hours", type=float, default=None)
    ap.add_argument("--from", dest="lo", default="")
    ap.add_argument("--to", dest="hi", default="")
    ap.add_argument("--no-refresh", dest="refresh", action="store_false", default=True)
    ap.add_argument("--max-rows", type=int, default=ROW_CAP)
    args = ap.parse_args(argv)

    cwd = os.path.abspath(args.cwd)
    sid = _shell(args.session)
    read_at = time.strftime("%H:%M:%S")
    now = time.time()
    hi_sec = _parse_ts(args.hi) if args.hi else now
    # 默认窗口 = 从最近一刀起，到此刻。刀是那块压板：没有它，拍会往左一路蔓延回这条壳的第一拍。
    if args.lo:
        lo_sec = _parse_ts(args.lo)
        窗说 = "指定窗口"
        lo字 = _day_of(lo_sec) + " " + _hms_of(lo_sec)
    elif args.hours is not None:
        lo_sec = hi_sec - args.hours * 3600
        窗说 = "最近 %.0f 小时" % args.hours
        lo字 = _day_of(lo_sec) + " " + _hms_of(lo_sec)
    else:
        顶 = _刀顶(cwd, sid, hi_sec)
        if 顶 is not None:
            lo_sec = 顶
            窗说 = "从最近一刀起（这一段的顶）"
            lo字 = _day_of(lo_sec) + " " + _hms_of(lo_sec)
        else:
            # 没有真刀：只拍最近 6 小时，并在表里说是退的，不假装这是这一段的头
            lo_sec = hi_sec - 6 * 3600
            窗说 = "没有会话日志里的刀，退成最近 6 小时（不是这一段的头）"
            lo字 = _day_of(lo_sec) + " " + _hms_of(lo_sec)
    window_desc = "%s → %s（%s）" % (
        lo字,
        _day_of(hi_sec) + " " + _hms_of(hi_sec),
        窗说,
    )

    Z = _try_module(cwd)
    if not args.refresh:
        refresh_note = "没刷（--no-refresh，读的是盘上的账）"
    else:
        refresh_note = _refresh(Z, cwd, sid) if sid else "没刷（没给会话号）"

    ticks, source, swung = _collect(Z, cwd, sid, lo_sec, hi_sec)
    return _render(ticks, sid, window_desc, source, refresh_note, read_at, swung, args.max_rows)


if __name__ == "__main__":
    try:
        out = main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 —— fail-open：压缩绝不许因为这一段失败
        out = [HEADING, "", "- 钟拍没拿到：%s: %s" % (type(exc).__name__, exc), ""]
    try:
        # Windows 上 stdout 默认把 \n 翻成 CRLF，写进交接文档就成了混行尾（复审 06:15 实测 22 对 22）。
        sys.stdout.reconfigure(newline="\n", encoding="utf-8")
    except Exception:  # noqa: BLE001 —— 这条只是「行尾更干净」，改不了也照常输出
        pass
    sys.stdout.write("\n".join(out) + "\n")
    sys.exit(0)
