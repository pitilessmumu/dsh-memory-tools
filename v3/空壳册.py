# -*- coding: utf-8 -*-
"""空壳册（门）：规则20/22 的唯一判据（子袋／测试壳不进主轴、不算一拍、不进常规检索）。

真身不在这份里：读账、比法、缓存全在 ``run\\共用\\册\\空壳册.py``（2026-11-14 搬进册，
去掉了 ``import config``，排除账位置改问 ``路径.空壳排除()``）。这里只做转接——
``import 空壳册`` 之后 ``空壳册.blocked(...)`` 跟原来一字不差，而且 import 这一刻不读盘。

原来这份没有命令行入口（纯库），所以也没有「命令行用法」要保；保的是这五个名字：
norm_start / load / blocked / axis_ok / clear_cache，外加老名字 PATH（要它时才去问登记表）。
"""
import sys


def _模():
    """真身：从 run 那层起手（main.py／量具／测试都这么起）走顶层 共用；否则走 run 命名空间包。"""
    if "共用.册.空壳册" in sys.modules:
        return sys.modules["共用.册.空壳册"]
    try:
        from 共用.册 import 空壳册 as 模
    except ImportError:
        from run.共用.册 import 空壳册 as 模
    return 模


def norm_start(s):
    """`19.17-20.30` / `19:17` / `19:17:33` → `19:17`；认不出给空串。"""
    return _模().norm_start(s)


def load(path=None):
    """读排除账 → {"日期|起点": 条目}。文件不在/读不动都给空表（不抛错、不放毒）。"""
    return _模().load(path)


def blocked(day, page_or_start, path=None):
    """这一页是不是被判成「进主轴=否」。是 → 返回那一条；不是 → None。"""
    return _模().blocked(day, page_or_start, path)


def axis_ok(day, page_or_start, path=None):
    """给写轴/入库用的二值门：(能不能进, 被挡时的那一条)。"""
    return _模().axis_ok(day, page_or_start, path)


def clear_cache():
    """只给自测用：换了目录之后把缓存清掉，别读到上一轮的账。"""
    return _模().clear_cache()


def __getattr__(名):
    """老名字 PATH 还认：要它的时候才问登记表（import 这一刻不碰盘）。"""
    if 名 == "PATH":
        from 共用.册 import 路径 as _路径
        return _路径.空壳排除()
    raise AttributeError("空壳册 没有这个名字：%s" % 名)
