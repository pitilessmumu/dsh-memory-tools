# coding: utf-8
# DECISION: 送货只拆标签名字（天／HHMM／坐标／格名），不回头查柜 | when: 2026-11-15 | cause: 木木 13:04 定的链子里这一间只管「送」；地址既然写在名字上，拆得出来就够送
"""快递员（模块）：收 .lnk 标签，按标签自己的坐标送进 ``<架>\\<格>\\<天>\\``。

木木 2026-11-15 13:04 定的链子：判卷 → 落坐标 → 坐标转标签 → **快递员按坐标送** →
送不进就进暂存堆垒着 → 图书管理员够量自动开格。这一间只管「送」这一段。

标签的地址都写在名字上（``<天>-<段起钟点>-x.y-格名.lnk``），所以送货不用回查柜：
拆名字 → 看一眼柜里有没有这一格 → 建目录 → 搬进去。
重复的（目标已经有一份同名同坐标的）**跳过、不覆盖**——别把已经在那儿的标签冲掉。
送不进的（名字拆不出、柜里没这一格、天不合法）原样留着并说清原因，交给图书管理员垒。

只 return，不 print、不 sys.exit；路径规则一个字不在这里重写，全问 ``抽屉.路径()``。
"""
import os
import re
import shutil

try:  # 经 main 拉起时 run 在 sys.path 上，册是顶层包
    from 共用.册 import 抽屉 as _册
    from 共用.册 import 路径 as _路径
except ImportError:  # `python -m 模块.快递员.测试` 这种跑法
    from run.共用.册 import 抽屉 as _册
    from run.共用.册 import 路径 as _路径

__all__ = ["拆名", "送"]

# 生成器建的名字：2026-11-04-0022-2.13-交接.lnk（天 / 段起 HHMM / 坐标 / 格名）
RE_标签 = re.compile(
    r"^(?P<天>\d{4}-\d{2}-\d{2})-(?P<hh>\d{2})(?P<mm>\d{2})-(?P<x>\d+)\.(?P<y>\d+)-(?P<格名>.+)\.lnk$",
    re.I)
# 只到架的标签（木木 2026-11-23 定的新针形）：坐标只有架号、没有「.格」，
# 名字是 <天>-<段起>-<架号>-<说法>.lnk，例 2026-11-23-0403-2-抽屉链路.lnk。
RE_只到架 = re.compile(
    r"^(?P<天>\d{4}-\d{2}-\d{2})-(?P<hh>\d{2})(?P<mm>\d{2})-(?P<x>\d+)-(?P<说法>.+)\.lnk$",
    re.I)


def 拆名(名):
    """从一个标签文件名拆出 天／段起点／坐标／格名；拆不出回 None（不猜、不兜）。

    ``段`` 这里只有起点（生成器写名字时就只写 HHMM）；完整段要问柜里的针，
    见 ``_补段()``——暂存区记的段是 ``HH:MM-HH:MM``，只拿着起点垒不进去。
    """
    m = RE_标签.match(os.path.basename(str(名)))
    if not m:
        m = RE_只到架.match(os.path.basename(str(名)))
        if not m:
            return None
        # 只到架：坐标只有架号（条里不带「.格」），格名那栏放的是「说法」。
        return {"天": m.group("天"),
                "段": "%s:%s" % (m.group("hh"), m.group("mm")),
                "坐标": str(int(m.group("x"))),
                "格名": m.group("说法"),
                "只到架": True}
    return {"天": m.group("天"),
            "段": "%s:%s" % (m.group("hh"), m.group("mm")),
            "坐标": "%s.%s" % (m.group("x"), m.group("y")),
            "格名": m.group("格名")}


def _针认坐标(针, 坐标):
    """这根针认不认标签上这个坐标：``x.y`` 只认格，只有 ``x`` 只认架（两栏各说各的）。"""
    字 = str(坐标 or "")
    try:
        if "." in 字:
            x, y = [int(v) for v in 字.split(".", 1)]
            return any(isinstance(g, (list, tuple)) and len(g) >= 2 and g[0] == x and g[1] == y
                       for g in 针.get("格") or [])
        x = int(字)
    except (ValueError, TypeError):
        return False
    return x in [a for a in (针.get("架") or []) if isinstance(a, int)]


def _补段(柜, 天, 段起, 坐标=None):
    """拿「天 + 段起点」去柜里的针上找完整段；找不到就原样回起点（不编终点）。

    2026-12-01 全审第11步第1条：原来只比「天 + 段起」，同一分钟里别的架的针也会被拿来当
    完整段（只到架的标签最容易被套上某格那一段）。现在带上标签自己的坐标：先认格里有这一格
    （只到架的认架号）的针；同一 (天, 段起) 命中不止一根又认不出来时，宁可不补终点。
    """
    同 = [k for k in 柜.get("针") or []
          if k.get("天") == 天 and str(k.get("段") or "").startswith(段起 + "-")]
    if not 同:
        return 段起
    if 坐标 is not None:
        认 = [k for k in 同 if _针认坐标(k, 坐标)]
        if 认:
            return 认[0]["段"]
        # 一根带着坐标信息的都没认出：要么老针根本没记坐标、且只有一根，照旧用；其余一律不猜。
        if len(同) == 1 and not any((k.get("格") or k.get("架")) for k in 同):
            return 同[0]["段"]
        return 段起
    return 同[0]["段"] if len(同) == 1 else 段起


def 送(文件们, 树=None, 柜=None, 干跑=False):
    """把一批 .lnk 按坐标送进抽屉树。

    回 ``{"成", "送到": [路径], "重复": [路径],
    "送不进": [{path,天,段,坐标,格名,因}], "没名": [路径]}``。
    ``送不进`` 里每条都带 ``格名``——图书管理员拿它当草名垒进暂存，少这一栏就垒不上。
    ``成`` 只表示这一趟没抛错；有送不进的不算失败——那是图书管理员的活。
    """
    树 = os.path.abspath(os.fspath(树 or _路径.快捷方式树()))
    柜 = 柜 if 柜 is not None else _册.读(_路径.抽屉柜())
    出 = {"成": True, "送到": [], "重复": [], "送不进": [], "没名": [], "干跑": bool(干跑)}

    for 源 in 文件们:
        源 = os.path.abspath(源)
        名 = os.path.basename(源)
        条 = 拆名(名)
        if 条 is None:
            出["没名"].append(源)
            出["送不进"].append({"path": 源, "天": "", "段": "", "坐标": "", "格名": "",
                               "因": "名字里没有地址（要 <天>-<段起>-x.y-格名.lnk），不知道该送哪"})
            continue
        条["段"] = _补段(柜, 条["天"], 条["段"], 条.get("坐标"))   # 名字里只有起点，垒要完整段
        try:
            _册.检天(条["天"])
        except (ValueError, TypeError) as e:
            出["送不进"].append({"path": 源, "天": 条["天"], "段": 条["段"],
                               "坐标": 条["坐标"], "格名": 条["格名"],
                               "因": "地址写坏了：%s" % e})
            continue
        if 条.get("只到架"):
            # 只到架的标签不进树上找格：格定不下来，直接交图书管理员垒（草名＝说法）。
            出["送不进"].append({"path": 源, "天": 条["天"], "段": 条["段"],
                               "坐标": 条["坐标"], "格名": 条["格名"],
                               "因": "只到架，没有格"})
            continue
        try:
            x, y = [int(v) for v in 条["坐标"].split(".")]
        except (ValueError, TypeError) as e:
            出["送不进"].append({"path": 源, "天": 条["天"], "段": 条["段"],
                               "坐标": 条["坐标"], "格名": 条["格名"],
                               "因": "地址写坏了：%s" % e})
            continue

        try:
            目 = os.path.join(树, *_册.路径(柜, x, y, 条["天"]))
        except Exception as e:  # noqa: BLE001 —— 格不在、天不对，都算送不进
            出["送不进"].append({"path": 源, "天": 条["天"], "段": 条["段"],
                               "坐标": 条["坐标"], "格名": 条["格名"],
                               "因": "这一格送不进去：%s" % e})
            continue

        到 = os.path.join(目, 名)
        if os.path.exists(到):
            try:
                旧空壳 = os.path.getsize(到) == 0
            except OSError:
                旧空壳 = False
            # 2026-12-01 全审第11步第2条：原来只要同名就记「重复」，连目标是个 0 字节的空壳
            # 也算「已经有了」，新的有效标签被永远挡在门外。现在只有非空的旧件才跳过；
            # 0 字节的旧壳让位给新件（空文件里没有任何东西可保）。
            if not 旧空壳 or os.path.abspath(到) == os.path.abspath(源):
                出["重复"].append(到)      # 只加不覆盖：已经在的那份一个字节都不碰
                continue
        if 干跑:
            出["送到"].append(到)
            continue
        try:
            os.makedirs(目, exist_ok=True)
            shutil.move(源, 到)
        except OSError as e:
            出["送不进"].append({"path": 源, "天": 条["天"], "段": 条["段"],
                               "坐标": 条["坐标"], "格名": 条["格名"],
                               "因": "搬不进去：%s" % e})
            continue
        出["送到"].append(到)
    return 出
