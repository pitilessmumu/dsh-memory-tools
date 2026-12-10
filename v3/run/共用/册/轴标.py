# coding: utf-8
# DECISION: 挂坐标的实现在册里，根 axis.py 只留一行导入 | when: 2026-11-13 | cause: route 两处、存储、hybrid 都要挂坐标，实现留在根上就得让册反过来 import 根，一层套一层
# DECISION: 没 page_key 的段一个键都不加，留空也不回落成 0:00 | when: 2026-11-08 | cause: 从「只挂 kind=轴」扩到每一段正文时定：段头本来没钟点的 148 段、钟点落在轴缝里的 93 段，猜一个比空着坏
"""轴标：给一段挂轴坐标（哪天、第几页、几点到几点），没坐标的不猜。

2026-11-13 从根上 axis.py 的 tag() 原样搬进册。为什么在册里：route 两处、存储、hybrid
都要给结果段挂坐标，实现留在根模块上就得让册反过来 import 根（`册\\存储.py` 原来在
函数里 import axis），一层套一层。现在实现在册里，根 axis.py 只留一行导入给 route 用。

它只认册\\键.py 那三样（parse / of_line / RE_DAY），不读库、不写盘、不碰 config、不 print。
没 page_key 的段一个键都不加——段头本来没钟点的、钟点落在轴上没写到的缝里的，留空，不猜。
"""
from . import 键 as K


# 键和它记得的那段时间都在键册里定义（一处），这里只做两件本层的事：
# 段头没写日期时用天壳兜，以及把结果并进返回给调用方的段字典。
def coords(sid, time, text):
    """一行轴原文 → 坐标。日期取 time 的头十位，取不到退回 sid（天壳）。

    拆钟点、判跨零点、造键这些都不在这儿——在 key.of_line 里，一处定义。
    """
    day = str(time or "")[:10]
    if not K.RE_DAY.match(day):
        day = str(sid or "")[:10]
    return K.of_line(day, text)


def key_coords(k):
    """库里的键 → 坐标。拆不出返回空表，不猜。"""
    return K.parse(k)


_坐标组 = ("day", "page", "start", "end", "span", "next_day", "at", "page_key")


def _一起挂(s, c):
    """把一份坐标整组盖上去：日期、起止、跨度、键同进同退。

    2026-12-03（全审第 41 步第 7 条）：原来逐格 setdefault，段里旧起点还在、
    新日期从键补进来，于是同一段顶着两套坐标。现在要么整组换，要么一个都不动。
    """
    for kk in _坐标组:
        if kk in c:
            s[kk] = c[kk]


def tag(segs):
    """给返回结果里每一段挂上坐标（就地改，返回同一个列表）。

    2026-11-08 19:57（任务令第 2 项）：从「只挂 kind='轴'」扩到每一段正文。
    正文段的键是建库时算好的（天壳 + 段头时间落进哪条轴行的时间窗），存在
    segments.page_key 里；这里只负责把它拆成 day / page / start / end / span / at。
    没键的段一个键都不加：段头本来就没有钟点的（规矩 / 记忆那几册，148 段）
    和钟点落在轴上没写到的缝里的（93 段）——留空，不猜，也不许回落成 0:00。

    轴段仍走老路（从 text 的段头解析），因为库里的轴行 text 就是那一行原文。
    """
    for s in segs or []:
        if not isinstance(s, dict):
            continue
        k = s.get("page_key") or ""
        if k:
            c = key_coords(k)
            if c and (not s.get("day") or str(s.get("day")) != str(c.get("day"))):
                # 缺日、空日、或旧日期跟键里那天不是同一天：整组换，别让旧起点留下。
                _一起挂(s, c)
        if s.get("kind") != "轴":
            continue
        if s.get("day"):
            s.setdefault("axis_lane", True)
            continue
        c = coords(s.get("sid") or s.get("anchor"), s.get("time"), s.get("text"))
        _一起挂(s, c)
        s["axis_lane"] = True
    return segs
