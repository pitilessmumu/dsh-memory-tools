# DECISION: 自述句当第二把尺子 | when: 2026-11-03 | cause: 现场逼的
# -*- coding: utf-8 -*-
"""自述（原 selfdesc.py）—— 给段落配一句「人话自述」，用短句尺度救长段的换说法。

为什么要有它（2026-11-03 实测）：重排模型对「问题 vs 240 字整段」分不开——
查「智谱的输出里混进了别的东西」，正确答案那段只给 0.074，而杂问能给 0.10；
但同样的内容换成一句短自述，同一对给 **0.9952**。差了两个数量级。

智谱和 WB 都指到同一个方向：把「换说法」的判断从检索时挪到写语料时，
用短句这个 rerank 能分的尺度。别名行是格子级的，这个是段落级的。

存哪：memory-lab\\index\\selfdesc.json，形如 {"ac000015-008": "一句自述"}
查哪：hybrid 的核心重排之后，对有自述句的段取 max(原文分, 自述句分)
"""
import io
import json
import os

from . import 回话, 路径  # 罐子里的路径只问这一册


def _自述表路径():
    """自述句表在哪儿：第一次真正用到时才问路径，import 那一刻不干活（2026-11-13）。"""
    return str(路径.库v3().parent / "selfdesc.json")   # 拔脐带：跟着 V3 的库目录


_cache = {"mtime": None, "map": {}}


def _load():
    """按 mtime 缓存；文件不在就当没有（不是错）。"""
    p = _自述表路径()
    warn = []
    try:
        mt = os.path.getmtime(p)
    except OSError:
        return {}
    if _cache["mtime"] == mt:
        # 缓存里存的是带 warn 的字典（以前存 plain dict，第二次起就把读坏那句话吃了）
        老 = _cache["map"]
        return 回话.字典(老, warn=getattr(老, "warn", None) or [])
    try:
        m = json.load(io.open(p, encoding="utf-8"))
    except Exception as e:
        warn.append("自述句表读坏了（%s）——本轮当没有自述句" % type(e).__name__)
        m = {}
    else:
        if not isinstance(m, dict):
            # 生成端（派生件._读自述）遇到这种形状直接拒写；读取端以前静默换成 {}，
            # 告警为空，看的人以为「本来就没有自述句」。现在照样报出来（2026-12-03 全审 58 批第 2 条）。
            warn.append("自述句表顶层不是对象（%s）——本轮当没有自述句" % type(m).__name__)
            m = {}
        else:
            坏 = [k for k, v in m.items() if not isinstance(v, str)]
            if 坏:
                # 生成端同样拒写；读取端不许把坏值当 0 分混过去：剔掉坏值，并留下告警。
                warn.append("自述句表有 %d 个值不是字符串（例：%s）——这些段当没有自述句"
                            % (len(坏), 坏[0]))
                m = {k: v for k, v in m.items() if isinstance(v, str)}
    _cache["mtime"] = mt
    _cache["map"] = 回话.字典(m, warn=warn)
    return _cache["map"]


def count():
    return len(_load())


def scores(q, anchors):
    """给一批 anchor 返回「跟自述句的相关分」；没有自述句的给 0。

    只对**真有自述句**的那几段调重排——不铺开算，否则每问要多几百次推理。
    """
    m = _load()
    warn = []
    out = [0.0] * len(anchors or [])
    todo = [(i, m[a]) for i, a in enumerate(anchors or []) if a in m and m[a]]
    if not todo:
        # 早返回也得把表本身的 warn 带上：表读坏了却没自述句可用时，这句话同样不能吞
        return 回话.表(out, warn=getattr(m, "warn", None) or [])
    try:
        from . import 打分 as _rk
        sc = _rk.rerank(q, [t for _, t in todo], 告警=warn)
        for (i, _), v in zip(todo, sc):
            out[i] = float(v)
    except Exception as e:
        warn.append("自述句比不了（%s）——按没有处理" % type(e).__name__)
    return 回话.表(out, warn=(getattr(m, "warn", None) or []) + warn)
