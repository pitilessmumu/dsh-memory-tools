# coding: utf-8
"""轴问：轴行按天取、按时间问（轴车道那一层的「哪几天、哪几行、哪一页」）。

# DECISION: by_time / days / rows_of / hot_rows / page_of 从工地根上的 axis.py 搬进册 | when: 2026-11-14 | cause: 册里没有的那五个功能要收进册，根上的 axis.py 只留门脸；这一层只认册内的件（轴窗.rows / 轴窗.window / 时间词），一个根依赖都没有

搬的时候行为一个字没动，只有一处按规矩重排：**册只 return 字段，人话由门来说**。
`by_time` 闸关着时只回 `lane_off: True`（连 `lane_env` 一起，那是那一刻 AXIS_LANE 的
原值），不再自己拼「轴车道关着，这条道没查，不等于轴上没有行」那句——那句是给眼睛看的，
归 `v3\\axis.py` 那道门。为什么必须分开：册是管子，别的入口（route / 时间片）拉起来时
多 print 一行就是多一行输出，册里一处 print 全库都跟着变。

轴行本身在 `轴窗.rows()` 里（进程内只读一次库，读 axis_rows 那张表）；本册不碰库、
不写盘、不碰 config、不 print、不 sys.exit。
"""
import datetime
import os

from .时间词 import parse_time, parse_hours
from .键 import crosses_midnight
from .轴窗 import LANE_ENV, _min, lane_on, rows, window


# ---------------------------------------------------------------- 一天一份

def days():
    """轴行覆盖了哪几天（升序）。一天一份，这里就是那几份的名字。"""
    return sorted({r["day"] for r in rows() if r.get("day")})


def _前一天(day):
    """日期的前一天（ISO）；认不出给空串。"""
    try:
        d = datetime.date(*[int(x) for x in str(day)[:10].split("-")])
        return (d - datetime.timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        return ""


def _跨夜(r):
    """这一行是不是跨了零点（止点早于起点）。按秒比，同分钟短段不算跨。"""
    return crosses_midnight(r.get("start"), r.get("end"))


def rows_of(day):
    """按天取回一份：当天自己的行 + **前一天跨零点、尾巴还落在这天**的行。

    2026-12-03（全审第 41 步第 3 条）：原来只按行内 day 相等过滤，28 日 22:00
    起、29 日 00:47 止的行查 29 日凌晨会当场给空。跨夜段是「前一天起、第二天止」，
    按「从相邻天也查得到」补进来；不跨夜的昨天行不混进来。
    过期天的「截取」是归档不是删：这里随时取回，只是窗口默认不装。
    """
    d = str(day or "")
    前 = _前一天(d)
    return [r for r in rows()
            if r.get("day") == d or (前 and r.get("day") == 前 and _跨夜(r))]


def hot_rows(today=None, cross_page=False):
    """窗口该装哪几天：today；跨页干活时连 yesterday 一起装。

    2026-11-08 20:05（任务令第 3 项）。木木 05:58 原话：「我允许说什么情况下，
    就是我跨页干活的情况下的话，这个壳上包含了昨天的时间轴跟今天的时间轴……
    一旦中间我休息了，昨天的其实就可以截取了，除非说你需要去看的时候就去。」

    所以：装的是行，不是文件；老天不删、不移，取回用 rows_of()。连休息前后
    都没判——跨页与否由调用方给（壳里带没带昨天，它自己知道），这里不猜。
    """
    t = str(today or datetime.date.today().isoformat())[:10]
    keep = {t}
    if cross_page:
        try:
            y = datetime.date(*[int(x) for x in t.split("-")]) - datetime.timedelta(days=1)
            keep.add(y.isoformat())
        except Exception:
            pass
    return [r for r in rows() if r.get("day") in keep]


def page_of(day, hhmm):
    """那一格属于哪一页：由轴行反查，AI 不许自己编页号。

    2026-11-08 20:06（任务令第 5 项第 7 条）：页号由程序分配（窗口开合时盖戳），
    AI 只在程序给的页上填内容。这里是唯一出口：给日期和时刻，回页号；轴上没有
    那一格就回空串——宁可拒绝，不许拿「大概是哪个会话」顶上。

    2026-12-03（全审第 41 步第 3 条）：rows_of 现在会把前一天跨零点那行带进来；
    查到它时把查询时刻顺延一天再比，否则凌晨 00:30 永远落不进 22:00 起的那一行。
    """
    d = str(day or "")
    t = _min(hhmm)
    for r in rows_of(d):
        a, b = _min(r["start"]), _min(r["end"])
        if _跨夜(r):
            b += 24 * 60
        tt = t if r.get("day") == d else t + 24 * 60
        # 2026-11-30（外审扩展第 10 条）：边界跟 段表.找段 统一成半开区间 起<=t<止。
        # 原来两端都闭，10-11 点页和 11-12 点页相邻时，11:00 归哪一页全看遍历顺序。
        if a <= tt < b:
            return r["page"] or ""
    return ""


# ---------------------------------------------------------------- 按时间

def by_time(q, k=8):
    """按时间那条：把「某天某段时间」解析成日期+时段，返回落在轴上的行。

    解析不出具体日期（「最近」「上次」）就返回 None，交给原来的时间轴，
    不在这里硬猜。

    总闸关着时**必须说清是闸关着**，不许报「轴上没有行」——那是在说谎：
    轴上有近两百行，只是这条道没开。所以闸关着就回 lane_off=True（连 lane_env
    一起），由门去把这句话说给人听；册里一个字不 print。
    """
    label, dates = parse_time(q)
    hours = parse_hours(q)
    if not dates:
        return None
    if not lane_on():
        return {"label": label, "dates": dates, "hours": hours, "axis_segs": [],
                "lane_off": True, "lane_env": os.environ.get(LANE_ENV, "0")}
    found = window(dates, hours, k=k)
    return {"label": label, "dates": dates, "hours": hours, "axis_segs": found}
