# coding: utf-8
# DECISION: 影子块只进向量层、自己永不当答案 | when: 2026-11-02 | cause: 现场逼的
"""影子：拿真人问法当桥，把「该命中的事实段」拉进候选。

三条硬约束（WB 挑刺报告，2026-11-02）：
  一、影子块只进向量层，**不进字面索引**。否则字面第一名变成影子块，对账退化成
     「字面认影子块、重排也认影子块」，安全机制被架空。
  二、影子块**永远不作为答案**：命中只返回它指回的事实段（parent）。
  三、质量不过关的宁可不要：相似度不到线的不进候选。

数据来自 run\\build-shadow.py（变体 A：从聊天记录借真人问法），只读，这一册不写它。
嵌入只认 语义 册那一把刀，路径只问 路径 册。
"""
import io
import json
import os
import re
import sqlite3

from . import 回话, 路径, 语义

_cache = {}


def _文件():
    """影子块那两份（npz + json），住在 V3 自己的索引目录里。

    2026-11-13 23:0x（木木定，81 号）：原来读的是 V2 生产侧那个索引目录，
    等于把检索的一半挂在一棵马上要被换掉的树上。断了，改读 V3 自己那份。
    """
    基 = 路径.索引v3()
    return 基 / "shadow.npz", 基 / "shadow.json"


def _戳(npz, jsn):
    """两份影子文件的身份：在不在、mtime、大小。缺的那份记 None。"""
    out = []
    for p in (npz, jsn):
        try:
            s = p.stat()
            out.append((str(p), s.st_mtime_ns, s.st_size))
        except OSError:
            out.append((str(p), None, None))
    return tuple(out)


def _load():
    npz, jsn = _文件()
    # 2026-12-03：_cache 原来只要有内容就永远不再读盘——缺件时缓存的空表会一直空到
    # 重启进程。现在每次都按「在不在 + mtime + 大小」对一次，文件补上/换掉就重读。
    戳 = _戳(npz, jsn)
    if _cache.get("戳") == 戳:
        return _cache
    import numpy as np  # lazy：只在真读影子块时才要 numpy，别让「import 共用」连带炸
    try:
        d = np.load(npz, allow_pickle=True)
        vecs = d["vecs"]
        items = json.load(io.open(jsn, encoding="utf-8"))["items"]
    except FileNotFoundError:
        # 文件不存在是正常的（还没建影子块），不吵
        _cache.update({"vecs": None, "items": [], "warn": [], "戳": 戳})
        return _cache
    except Exception as e:
        # DECISION: 影子块读挂了要出声 | when: 2026-11-02 | cause: 做歪的
        # 原来所有异常一律静默返回空——npz 损坏、json 格式变了、文件写一半，
        # 全都表现为「影子块永远不命中」，一句日志没有（智谱挑出来的）。
        # 这是诊断，不是对人说话（人话在 main），所以随返回值带回去，不自己喊。
        _cache.update({"vecs": None, "items": [],
                       "warn": ["影子块读取失败（%s）——本轮跳过，不是「没有命中」"
                                % type(e).__name__], "戳": 戳})
        return _cache
    _cache.update({"vecs": vecs, "items": items, "warn": [], "戳": 戳})
    return _cache


def count():
    return len(_load()["items"])


def search(q, k=3, floor=0.62):
    """返回 [{parent, sim, q}]：影子块命中后指向的事实段，按相似度降序。"""
    import numpy as np
    c = _load()
    if c["vecs"] is None or not c["items"]:
        return 回话.表([], warn=c.get("warn") or [])
    qv = 语义.encode([q], is_query=True)[0]
    n = np.linalg.norm(qv)
    if not n:
        return []
    sims = (c["vecs"] @ qv) / (np.linalg.norm(c["vecs"], axis=1) * n)
    # DECISION: 零向量出的 nan 不许混进候选 | when: 2026-11-02 | cause: 做歪的
    # 某行向量全零时 sims 出 nan，而 `s < floor` 对 nan 判 False——nan 一路通过质量线。
    # 语义 册用 clip(1e-9) 防了，这里没有（智谱挑出来的）。nan 一律当 -1。
    sims = np.nan_to_num(sims, nan=-1.0, posinf=-1.0, neginf=-1.0)
    order = np.argsort(-sims)
    out = []
    见父 = set()
    for i in order:
        if len(out) >= k:
            break
        s = float(sims[i])
        if s < floor:
            break                      # 已按相似度降序，后面的只会更低
        it = c["items"][int(i)]
        parent = it["parent"]
        # 2026-12-03：先按 parent 去重再收前 k 个；同一个父的几条不许把名额占满。
        if parent in 见父:
            continue
        见父.add(parent)
        out.append({"parent": parent, "sim": round(s, 3), "q": it["q"][:40]})
    return 回话.表(out, warn=c.get("warn") or [])


# 问句的样子：短、带疑问词或问号（照抄 V2 build-shadow.py 那条）
_问句 = re.compile(r"吗|呢|？|\?|怎么|为什么|为啥|哪个|哪几|能不能|是不是|要不要|多少|什么")


def _归一(v):
    import numpy as np
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    n[n == 0] = 1.0
    return v / n


def _压白(t):
    return " ".join(str(t or "").split())


def 建(下限=0.60, 上限=400):
    """从 V3 自己的库借真人问法，重造影子块，写进 V3 索引目录。

    2026-11-13 23:0x（木木定，81 号）：这两份原来只读 V2 生产侧，等于检索的一半挂在
    一棵马上要被换掉的树上。做法照抄 V2 的变体 A（零模型成本）：聊天记录里木木真问过的
    话本来就是现成的「换说法」，挑出来配它最像的事实段（标准测试 ID：ac＋六位数字那批）。
    只进向量层、永远不当答案——那三条硬约束照旧。返回账，不 print。
    """
    import numpy as np
    # 2026-11-30 10:22：向量池要跟库一个口径——库用的是 库当前()（认 DB_INDEX），
    # 向量却拿 路径.向量()（不认 VEC_INDEX）。重建到临时库那趟，两个就一个指临时、
    # 一个指生产。改成 语义.索引路径()，它认 VEC_INDEX，跟 库当前() 是一对。
    池 = 语义.索引路径()
    if not os.path.exists(str(池)):
        return {"成": False, "说": "V3 的向量池不在（先跑 main.py 建语义）"}
    库 = 路径.库当前()
    if not os.path.exists(str(库)):
        return {"成": False, "说": "V3 的库不在：%s" % 库}
    z = np.load(str(池), allow_pickle=True)
    anchors, vecs = z["anchors"], z["vecs"]
    # 2026-11-30 10:22：只读连接别手拼 file: URI——路径里带 # 或 % 会被当 URI 结构
    # （外审这天在暂存箱撞过同一件事）。库是 Path，直接 as_uri。
    con = sqlite3.connect(库.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        事实 = {a for (a,) in con.execute(
            "SELECT anchor FROM segments WHERE %s" % 回话.标准测试ID的SQL())}
        汇总, 计数 = {}, {}
        for a, v in zip(anchors, vecs):
            if a not in 事实:
                continue
            汇总[a] = 汇总.get(a, 0) + v
            计数[a] = 计数.get(a, 0) + 1
        if not 汇总:
            return {"成": False, "说": "库里没有事实段（标准测试 ID），影子块没处落"}
        段们 = list(汇总)
        段阵 = _归一(np.array([汇总[a] / 计数[a] for a in 段们]))
        rows = list(con.execute(
            "SELECT anchor, text FROM segments WHERE %s AND kind = '木木'"
            % 回话.非标准测试ID的SQL()))
    finally:
        con.close()

    候选 = []
    for a, t in rows:
        t = _压白(t)
        if not (6 <= len(t) <= 80):
            continue
        if not _问句.search(t):
            continue
        候选.append((a, t))
    if not 候选:
        return {"成": False, "说": "库里没有可用的问句（kind=木木 且像问句的）", "事实段": len(段们)}

    问阵 = _归一(np.asarray(语义.encode([t for _, t in 候选], is_query=True)))
    sims = 问阵 @ 段阵.T
    最好 = sims.argmax(axis=1)
    分 = sims.max(axis=1)

    挑 = []
    for i, (a, t) in enumerate(候选):
        if float(分[i]) < float(下限):
            continue
        挑.append((i, {"q": t, "parent": 段们[int(最好[i])],
                       "sim": round(float(分[i]), 3), "from": a}))
    挑.sort(key=lambda x: -x[1]["sim"])
    挑 = 挑[:int(上限)]
    if not 挑:
        return {"成": False, "说": "一条都没配对上（相似度都低于 %.2f）" % float(下限),
                "事实段": len(段们), "问句": len(候选)}

    条目 = [it for _, it in 挑]
    npz, jsn = _文件()
    np.savez_compressed(str(npz), vecs=np.asarray([问阵[i] for i, _ in 挑]),
                        ids=np.array(["shadow-%04d" % k for k in range(len(条目))]))
    io.open(str(jsn), "w", encoding="utf-8", newline="\n").write(
        json.dumps({"note": "影子块：真人问法 → 它该命中的事实段。不进字面索引，只进向量层。",
                    "items": 条目}, ensure_ascii=False, indent=1) + "\n")
    _cache.clear()  # 刚写下的新影子块，下一问就用上
    return {"成": True, "事实段": len(段们), "问句": len(候选), "取": len(条目),
            "npz": str(npz), "json": str(jsn),
            "npz字节": os.path.getsize(str(npz)), "json字节": os.path.getsize(str(jsn))}

