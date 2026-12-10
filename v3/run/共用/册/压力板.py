# -*- coding: utf-8 -*-
# DECISION: V3 板上压 .lnk 标签（V2 压段卡），踩一脚＝交给 快递员.送、送不进的整批交 图书管理员.收 | when: 2026-11-15 | cause: 木木 13:37 又点了 08:02-08:37 那个 MC 比方——不是等人按的开关，是干完→放板上→板一沉→机器人来取
"""压力板（册）：判卷洗完把标签压上来，一脚踩下去，投递机器人来取活。

木木 2026-11-14 08:02-08:37 的 MC 比方，2026-11-15 13:37 又点了一次：这不是等人按的
开关，是「干完→放到板上→板一沉→机器人来取」。V2 里压上去的是段卡，V3 换成 .lnk 标签：

    判卷收卷（刷完标签）→ 把这一趟建出来的标签压上板 → 踩一脚 → 快递员送、管理员收

踩一脚做两件事：把压上来的标签交 ``快递员.送``（名字里带坐标，送得进的就落地），再把
送不进的那批整批交 ``图书管理员.收``（够量就开格、核得上现成格就落进去）。件们为空就
只扫暂存里垒着的旧账——这就是「到点兜底扫残留」；件们和暂存都空，回「没踩」，一个字节
都不动。

锁：``state\\.正在踩``（O_CREAT|O_EXCL，超过半小时当残锁），到点兜底与收卷收卷不会
两脚同时踩。册只 return，不 print、不 sys.exit。
"""
import os
import time

from . import 路径, 抽屉 as _册

锁名 = ".正在踩"
锁寿 = 1800


def _抢锁(锁处):
    """开得到锁回 fd；开不到（另一脚在踩）回 None；锁烂了（超时）先删再开。"""
    os.makedirs(os.path.dirname(os.path.abspath(锁处)), exist_ok=True)
    try:
        return os.open(锁处, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(锁处) < 锁寿:
                return None
            os.remove(锁处)
            return os.open(锁处, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError:
            return None
    except OSError:
        return None


def 踩(件们=None, 柜=None, 堆=None, 树=None, 干跑=False,
       存柜到=None, 存堆到=None, 锁处=None):
    """压上板、踩一脚：件们 送进树，送不进的垒起来；再把暂存里够量的开格。

    件们 是这一脚压上来的 .lnk 列表（判卷收卷给的就是这一趟建出来的那些）；不给就只扫
    暂存里的旧账。回一份 dict：``踩了``（真动了没有）、``送到``、``送不进``、``收``
    （管理员那份原样）、``话``（给人看的一行，没活时是 ""）、``锁``（"忙" 表示另一脚在踩）。
    """
    # 2026-11-29 外审第十三条（核过属实）：册不反向 import 模块，两件活都从注册口叫。
    # 共用\__init__ 早就把「快递员 → 送」「图书管理员 → 收」延迟挂好了（同一个函数、
    # 同一份参数表），这里只报名字；真身等第一次取的时候才 import，循环 import 照旧不碰。
    import 共用 as _共用

    件们 = [os.fspath(p) for p in (件们 or [])]
    # 锁外只粗看一眼「有没有活」，免得白抢一次锁；真正要用的那份在锁里重读（见下面 try 里）。
    _预柜 = 柜 if isinstance(柜, dict) else _册.读(柜)
    _预堆 = 堆 if isinstance(堆, dict) else _册.读暂存(堆)
    有堆 = bool(_册.看堆(_预堆, 柜=_预柜)) if _预堆 else False

    出 = {"踩了": False, "锁": "", "送到": [], "送不进": [], "收": None,
          "话": "", "干跑": bool(干跑)}
    if not 件们 and not 有堆:
        return 出                       # 板上没东西：有活就投，没活不动

    if not 干跑:
        fd = _抢锁(os.fspath(锁处 or os.path.join(os.fspath(路径.状态()), 锁名)))
        if fd is None:
            出["锁"] = "忙"
            return 出
    else:
        fd = None

    try:
        # 2026-11-30（外审扩展第 8 条）：柜和堆在锁里重读。原来抢锁之前就读好了，
        # 那段时间别人写进去的针，会被这一脚手里的旧副本整根盖掉。
        柜 = 柜 if isinstance(柜, dict) else _册.读(柜)
        堆 = 堆 if isinstance(堆, dict) else _册.读暂存(堆)
        送果 = _共用.调("快递员", 件们, 树=树, 柜=柜, 干跑=干跑) if 件们 else {
            "送到": [], "重复": [], "没名": [], "送不进": []}
        条们 = [条 for 条 in 送果["送不进"] if 条.get("坐标")]
        收果 = _共用.调("图书管理员", 条们, 柜=柜, 堆=堆, 树=树, 干跑=干跑,
                        存柜到=存柜到, 存堆到=存堆到)
        出.update({
            "踩了": True,
            "送到": 送果["送到"],
            "送不进": 送果["送不进"],
            "收": 收果,
        })
        开 = len(收果.get("开了") or [])
        落 = len(收果.get("落进现成") or [])
        # 2026-12-03 全审第 4 条：垒着几段要听管理员的实际回执（垒了／垒不上），
        # 不能拿「带坐标的送不进」一律当成垒上了——管理员说垒不上，摘要却报「垒着 1」。
        收垒 = 收果.get("垒了")
        垒不上 = len(收果.get("垒不上") or [])
        垒 = len(送果["送不进"]) - len(条们)
        垒着 = len(收垒) if 收垒 is not None else max(0, len(条们) - 垒不上)
        句 = "踩了一脚：送到 %d" % len(送果["送到"])
        if 垒:
            句 += "，没名 %d" % 垒
        if 条们:
            句 += "，垒着 %d" % 垒着
        if 垒不上:
            句 += "，垒不上 %d" % 垒不上
        if 开:
            句 += "，开格 %d" % 开
        if 落:
            句 += "，落进现成 %d" % 落
        出["话"] = 句
        return 出
    finally:
        if fd is not None:
            os.close(fd)
            try:
                os.remove(os.fspath(锁处 or os.path.join(os.fspath(路径.状态()), 锁名)))
            except OSError:
                pass
