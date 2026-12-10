# coding: utf-8
# DECISION: 轴车道的三样（lane_on / rows / window）从根 axis.py 搬进册 | when: 2026-11-13 | cause: 时间片要问「那段时间轴上有行吗」，册里不许 import 工地根上的文件
"""轴窗：轴车道那一小件——开没开、取哪几行、按段头起止跟时段求交。

2026-11-13 从工地根上的 axis.py 搬进来（lane_on / rows / window 连 _min / _ROWS / LANE_ENV
一起），搬的时候行为一个字没动。为什么搬得动：这三样只认册内的件——`存储.connect()` 读库、
`轴标.coords()` 拆坐标、`键.of_line` 造键，一个根依赖都没有（不像 axis.py 本体还要 `key` 和
`pages`）。根上那份现在只留一行导入，实现只此一处，别再各养一份。

为什么必须有它：时间片（piece）里有两处「时段问句先看轴上有没有行」。册里不许 import
根上的 axis.py，于是这两处在册里就得问得出同样的答案。总闸关着（默认）时 window() 直接
返空表——那是 2026-11-07 定死的行为，不是这里新加的。
"""
import datetime
import os

from . import 存储
from .轴标 import coords

LANE_ENV = "AXIS_LANE"


def lane_on():
    """轴车道开没开。

    2026-11-16 20:22 木木当场放行「三件来吧」：默认改成**开**。
    原来默认关（2026-11-07 定），关着的时候时间片里的「时段问句先看轴上有没有行」
    永远拿空表，轴那 241 行只能靠全量检索碰运气碰到。C 阶段第 2 步要的就是
    「提词没命中就顺天壳往下爬」——这条道不通，第二步就只有半条。
    要关回来照旧给环境变量：AXIS_LANE=0（或 off/false/no），不用改代码。
    """
    v = os.environ.get(LANE_ENV, "1").strip().lower()
    return v not in ("0", "off", "false", "no")


# ---------------------------------------------------------------- 轴行

_ROWS = None
_ROWS_路 = None


def rows(force=False):
    """库里那 135 行轴（带坐标），进程内只读一次库——**但一份库一份缓存**。

    2026-12-03（全审第 41 步第 2 条）：缓存原来只认「读没读过」，不认库路径；
    同一进程换了库（DB_INDEX／沙箱）还拿旧轴。现在键是当前库路，换库自然重读；
    force=True 仍可强制重读同一份库。

    不受总闸影响：doctor 的 [轴][账] 两行、`--坐标` 自测都要看真实行数，
    闸关着也得读得出来。受闸的只有 window() 一个。
    """
    global _ROWS, _ROWS_路
    库 = os.path.abspath(str(存储.库路()))
    if _ROWS is not None and _ROWS_路 == 库 and not force:
        return _ROWS
    con = 存储.connect()
    try:
        # 2026-11-08：轴行另立 axis_rows 一张表，不再从 segments 里按 kind='轴' 捞。
        # 正本是 记忆\轴\<日期>.md，表是它的索引；以后改正本只需重建，不必重导语料。
        try:
            cur = con.execute("SELECT anchor, sid, n, day, text FROM axis_rows "
                              "ORDER BY day, start, n")
            out = []
            for a, sd, n, dy, tx in cur:
                c = coords(dy, dy, tx)
                out.append({"anchor": a, "sid": sd, "n": n, "kind": "轴",
                            "time": dy, "text": tx or "", "axis_lane": True, **c})
        except Exception as e:
            # 2026-11-11 A1：这里原来有一条「读不到 axis_rows 就退回 segments 按 kind='轴' 捞」
            # 的暗道。那等于轴行还留着第二条出口，A1 要清的正是它——现在直接报错，
            # 让人去重建（python db-build.py --重建），不许悄悄降级成老路。
            raise RuntimeError(
                "axis_rows 表读不到（%s: %s）。轴行只有这一处来源，"
                "别退回 segments 按 kind 筛——先跑 python db-build.py --重建"
                % (type(e).__name__, e)) from e
    finally:
        con.close()
    _ROWS = out
    _ROWS_路 = 库
    return out


# ---------------------------------------------------------------- 按时间


def _min(hhmm, default=0):
    try:
        h, m = str(hhmm or "").split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return default


def _绝对分(day, 分):
    """「哪一天的第几分钟」折成一个能跨天比大小的数。day 认不出就回 None。"""
    try:
        d = datetime.date(*[int(x) for x in str(day)[:10].split("-")])
    except Exception:
        return None
    return d.toordinal() * 1440 + int(分)


def window(dates, hours=None, k=8):
    """那几天、那个时段落在轴上的行（按段头起止与时段求交集，不按 time 字段的小时）。

    为什么不用 time 字段的小时：一行的 time 是起点，可「九点那段」可能是一条
    20:58 起、盖住 21:00 的行。用起止区间求交才不漏。

    2026-11-30 修（外审扩展第 10 条）：原来第一步 `r["day"] not in wanted` 就把跨天的行
    挡掉了——28 日 22:00 起、29 日 00:47 止的那一行，查 29 日 0-1 点会当场过滤成空。
    现在把「天+分钟」折成绝对分，按真区间求交：三天长页、两次凌晨同钟点都靠这一条。

    总闸关着（默认）就返回空表——调用方 `if axis_rows:` 自然不接管，
    时段问句退回「时间轴 + 窗口」，行为与 V2 一致。
    """
    if not lane_on():
        return []
    wanted = [str(d or "")[:10] for d in (dates or []) if d]
    if not wanted:
        return []
    窗 = []
    for d in wanted:
        s = _绝对分(d, 0)
        if s is not None:
            窗.append((s, s + 1440))
    out = []
    for r in rows():
        a0 = _绝对分(r["day"], _min(r["start"]))
        if a0 is None:
            continue
        a = _min(r["start"])
        b = _min(r["end"], a)
        if b <= a:
            b += 24 * 60
        起, 止 = a0, a0 + (b - a)
        命中 = [(w0, w1) for w0, w1 in 窗 if 止 > w0 and 起 < w1]
        if not 命中:
            continue
        if not hours:
            out.append(r)
            continue
        w0, w1 = int(hours[0]) * 60, int(hours[1]) * 60
        if any(止 > s + w0 and 起 < s + w1 for s, _ in 窗):
            out.append(r)
    out.sort(key=lambda r: (r["day"], r["start"]))
    return out[:k]
