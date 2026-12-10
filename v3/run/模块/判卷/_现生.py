# coding: utf-8
# 老判卷链的残留（2026-11-23 木木 04:03 定稿）：出卷退场后这里已无入口，
# 本文件的 ``现成清单()`` 只给旧脚本对照用；别再往这儿加新调用。
# DECISION: 老判卷链残留，2026-11-23 起不再有入口；出卷清单只给旧脚本对照，别再往这儿加新调用 | when: 2026-11-23 | cause: 出卷—看卷—收卷已退场（木木 04:03 定稿）；死清单只有 11-04 的 24 段、状态里全判过，裸页补针这条链从来没接上
"""现生：出卷要的那张「该判哪些段」的清单，从柜和页现拼（不再读 11-04 那张死清单）。

病根（2026-11-21 只读侦察，施工图 ``.dsh-switchman\\work\\针清单-现生成-施工图.md``）：
``判卷.出()`` 原来只从 ``路径.针清单()`` 挑段——那是 ``沙箱\\针\\清单-2026-11-04.json``，
24 段、全在 11-04、状态里已经全判过，所以 ``--出`` 永远退 2「全判过了」，可审恒空。
它天生只覆盖「已经有针」的段，是重判针的工具；给裸页补针这条链从来没接上
（476 页里 74 页没针、11-21 一根新针都没有）。

这一件的口径（施工图那一份，头一条是最要紧的）：
  · 只读柜和页，不碰状态、不碰卷、不写柜；只有 ``落盘=True`` 那一步写缓存文件；
  · 段的来源：这天页目录（``页.号们``，同壳同起秒去重）＋当天轴行（``轴.读轴``）＋
    柜里那些页/轴都认不到的针（重判针还得看得见它）；
  · 有针的段照柜里那个格写、多格并列；裸页段写「未挂」；
  · 条目 ``description`` 仍是 ``_拆针`` 认的老样子：``天 段 · 架/格 · 锚：…``（有针）／
    ``天 段 · 未挂 · 锚：—``（裸页）——格式不在这儿另写一套，直接取 ``生成.拼清单`` 的；
  · 天内范围默认最近 ``天数`` 天（默认 3 天），也可以 ``天="YYYY-MM-DD"`` 只来一天；
  · 已判过的段这一层不管：``出()`` 照老样子拿状态里的 已审段 过滤，两处只判一次。
"""
import datetime
import json
import os
import shutil

from 共用.册 import 抽屉, 生成, 路径, 轴, 段表
from 共用.册 import 页 as 页册

from . import _账, _柜

默认天数 = 3


def _天字(天):
    """天 收成 "YYYY-MM-DD"；认不出就抛（参数写错要当场说，不许悄悄退回老清单）。"""
    if isinstance(天, (datetime.date, datetime.datetime)):
        return 天.strftime("%Y-%m-%d")
    字 = str(天 or "").strip()
    try:
        return datetime.datetime.strptime(字, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError('天 要写成 "YYYY-MM-DD"，你给的是 %r；例如 天="2026-11-21"' % (天,)) from None


def _根(页根=None):
    """页根：默认是 记忆（页就落在那儿）；夹具给了 页根 就换道，生产一个字节不动。"""
    return os.fspath(页根) if 页根 is not None else os.fspath(路径.记忆())


def 天们(天数=默认天数, 页根=None):
    """页根下真有页的天，取最近 ``天数`` 天。

    天从页目录来（``段表._天天们`` 那把现成的尺，不另写一份 listdir），也不拿本机钟倒推：
    今天还没切页就不进范围，不硬塞——出卷要抄的是原页，没页的天抄不出东西。
    """
    try:
        n = max(1, int(天数))
    except (TypeError, ValueError):
        n = 默认天数
    return 段表._天天们(_根(页根))[-n:]


def _段名(目录):
    """"03.31-04.11" → "03:31-04:11"：页目录名换成老清单那种段名，出卷和读节选都认这一种。"""
    return str(目录 or "").replace(".", ":")


def _轴行们(天):
    """当天轴行；轴文件不在、读不动就回空表——轴是补料，不是前置（当天没有轴也照样出卷）。"""
    try:
        return (轴.读轴(天) or {}).get("段") or []
    except Exception:  # noqa: BLE001 —— 轴读不动只少一路补料，不许把整张清单拖死
        return []


def _秒(刻):
    """datetime → epoch 秒；认不出回 None（只当分组的键用，不进任何落盘的东西）。"""
    try:
        return int(刻.timestamp())
    except Exception:  # noqa: BLE001
        return None


def _起点刻(字):
    """「YYYY-MM-DD HH:MM[:SS]」→ datetime；认不出回 None。"""
    字 = str(字 or "").strip()
    for 式 in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.datetime.strptime(字, 式)
        except ValueError:
            continue
    return None


def _分钟键(起):
    """「YYYY-MM-DD HH:MM[:SS]」→ HH:MM；认不出回空串。

    2026-12-01 全审第 7 步第 5 条：原来拿 起[-5:] 当分钟键，带秒的轴起会截成「42:55」，
    查找端给的是「07:42」，分壳／分两档永远认不上。分钟只能从日期后面那五位取。
    """
    字 = str(起 or "")
    if len(字) >= 16 and 字[10] == " ":
        return 字[11:16]
    return ""


def _针索引(柜, 天):
    """这一天柜里的针，按认法分组：(轴起秒)／(壳, 起点分钟)／(起点分钟)／(段名)。

    身份证口径跟 ``抽屉.针身份`` 一个样：轴起优先（秒级），老针没有轴起才退回起点（分钟）。
    先按天分好组再认，省得每一段都把整柜扫一遍。
    """
    秒, 分壳, 分, 名 = {}, {}, {}, {}
    for k in 柜.get("针") or []:
        if str(k.get("天") or "") != 天:
            continue
        身 = 抽屉.针身份(k)
        if not 身:
            continue
        起 = 身.get("轴起") or ""
        钟 = _分钟键(起)
        if 身.get("精度") == "秒":
            秒.setdefault(起, []).append(k)
        分壳.setdefault(((身.get("sid") or ""), 钟), []).append(k)
        分.setdefault(钟, []).append(k)
        名.setdefault(k.get("段") or "", []).append(k)
    return 秒, 分壳, 分, 名


def _壳合(身, 段壳):
    """这根针能不能算进这一段：针上有壳就只认同一个壳；针没壳（老针没记 sid）才放行。

    2026-11-22 复审抓的跨壳误配：柜里只有壳 bbbbbbbb 的一根老针（无轴起、起点 07:00），
    页是壳 aef2fa70 的 07:00 段——按分钟认针不看壳，就会把别人壳的格标到这一段头上。
    """
    sid = str(身.get("sid") or "").strip().lower()
    return (not sid) or (not 段壳) or sid == 段壳


def _认针(段, 索引):
    """这一段在柜里挂在哪几根针上：先秒、再壳＋分钟、再分钟，最后才退回段名。

    段名只是页目录的名字，重切一次整串就变（11-04 那批轴上是 22:09-23:08、柜里叫
    22:09-23:06），拿名字比会把同一段认成两段——所以名字放在最后。
    每一档都过 `_壳合`：有壳的针必须壳也对得上，认不上就不认（宁可这一段标「未挂」，
    也不许拿别人壳的格冒充）。
    """
    秒, 分壳, 分, 名 = 索引
    起 = 段.get("起")
    壳 = str(段.get("会话") or "").strip().lower()
    if isinstance(起, datetime.datetime):
        钟 = 起.strftime("%H:%M")
        for 表, 键 in ((秒, 起.strftime("%Y-%m-%d %H:%M:%S")),
                       (分壳, (壳, 钟)), (分, 钟)):
            命中 = [k for k in (表.get(键) or []) if _壳合(抽屉.针身份(k) or {}, 壳)]
            if 命中:
                return 命中
    return [k for k in (名.get(段.get("段") or "") or [])
            if _壳合(抽屉.针身份(k) or {}, 壳)]


def _拼一天(柜, 天):
    """``生成.拼清单`` 算这一天（回 (清单, 剔掉的坏针数)）。

    描述格式只认 生成.py 那一处，这儿不另抄一套。柜里万一有针挂着一个已经不存在的格
    （删格留了旧针），拼清单会抛；那种针先剔掉，把剔了几根带回去说一句——
    一根坏针不许让一整天的段都退回老清单。
    """
    可用 = {(g.get("x"), g.get("y")) for g in 柜.get("格") or []}
    留, 坏 = [], 0
    for k in 柜.get("针") or []:
        if str(k.get("天") or "") != 天:
            continue
        格们 = [(对[0], 对[1]) for 对 in (k.get("格") or []) if len(对) >= 2]
        if 格们 and all(对 in 可用 for 对 in 格们):
            留.append(k)
        else:
            坏 += 1
    近 = dict(柜)
    近["针"] = 留
    清单 = 生成.拼清单(近, 天)[0]
    return 清单, 坏


def 段们(天, 柜, 页根=None):
    """这一天该判哪些段，每段带上「柜里挂在哪几根针上」。

    回来是按出卷该看的顺序排好的：有页的段（页目录＋当天轴行，同壳同起秒去重）在前、
    按起点排；只有针、页和轴都认不到的段排在最后——读不出原文的段 ``出()`` 会跳过，
    排在后面才不白占一份卷子的名额。
    """
    天 = _天字(天)
    合并 = {}
    for v in (页册.号们(天, 页根=_根(页根)) or {}).values():
        键 = (str(v.get("会话") or "").lower(), int(v.get("起秒") or 0))
        合并[键] = {"天": 天, "段": _段名(v.get("目录")), "起": v.get("起"),
                    "止": v.get("止"), "会话": str(v.get("会话") or "").lower(),
                    "有页": True}
    for r in _轴行们(天):
        键 = (str(r.get("会话") or "").lower(), _秒(r.get("起")))
        if 键 in 合并:
            continue          # 同壳同起秒：页头那一份已经有了，轴那行不再出一段
        合并[键] = {"天": 天, "段": _段名(r.get("段")), "起": r.get("起"),
                    "止": r.get("止"), "会话": str(r.get("会话") or "").lower(),
                    "有页": False}
    出 = sorted(合并.values(),
                key=lambda r: (not r["有页"],
                               r["起"].strftime("%Y-%m-%d %H:%M:%S")
                               if isinstance(r.get("起"), datetime.datetime) else ""))

    索引 = _针索引(柜, 天)
    用过 = set()
    for 段 in 出:
        命中 = [k for k in _认针(段, 索引) if id(k) not in 用过]
        for k in 命中:
            用过.add(id(k))
        段["针"] = 命中

    # 页/轴都认不到、柜里却挂着的针：重判针还得看得见它（它们按柜里记的段名单独成段）。
    # 2026-11-22 复审：段名跟已有的段撞名的不再单列——卷面按「天 段」认段，两个同名的段
    # 会并成一条，别人壳的格就混进这一段的「现在挂」里；宁可少这一段，也不许报错格。
    已有名 = {段["段"] for 段 in 出}
    成组 = {}
    for k in 柜.get("针") or []:
        if str(k.get("天") or "") != 天 or id(k) in 用过:
            continue
        名 = k.get("段") or ""
        if 名 and 名 not in 已有名:
            成组.setdefault(名, []).append(k)
    for 名, ks in sorted(成组.items()):
        出.append({"天": 天, "段": 名, "起": _起点刻(ks[0].get("起点")), "止": None,
                   "会话": str(ks[0].get("sid") or "").lower(), "有页": False, "针": ks})
    return 出


def _换前缀(描, 天, 段名):
    """把 `生成.拼清单` 那条描述的「天 段」换成本条目的段名，格和锚原样不动。

    复审第二处：拼清单是按**柜里那根针的旧段名**拼的；页重剪一次，旧名就跟页目录对不上，
    `出()` 拿旧名去读节选会读不到 → 漏段。条目自己的段名以页/轴这一头为准，所以只换前缀。
    """
    碎 = str(描 or "").split(" · ", 2)
    if len(碎) == 3 and 段名:
        return "%s %s · %s · %s" % (天, 段名, 碎[1], 碎[2])
    return 描


def 现拼(天们, 柜, 页根=None):
    """把若干天的段拼成一张清单（纯算，不落盘）。

    每条只留 ``天``／``段``／``description`` 三样：``出()`` 只认 description，
    其余栏目是老清单留下的壳，不复制。
    """
    条目 = []
    段数 = 有针段 = 裸页段 = 坏针 = 0
    for 天 in 天们:
        清单, 坏 = _拼一天(柜, 天)
        坏针 += 坏
        按格 = {(it.get("段"), it.get("坐标")): it for it in 清单}
        for 段 in 段们(天, 柜, 页根=页根):
            段数 += 1
            描述们 = []
            if 段.get("针"):
                有针段 += 1
                for k in 段["针"]:
                    拿到 = 0
                    for 对 in k.get("格") or []:
                        it = 按格.get((k.get("段"), "%d.%d" % (对[0], 对[1])))
                        if it:
                            # 段名换成本条目的（页/轴那一头），格和锚照柜里原样
                            描述们.append(_换前缀(it["description"], 天, 段["段"]))
                            拿到 += 1
                    if not 拿到:
                        坏针 += 1
                if not 描述们:
                    # 挂着针却算不出格：照老出卷那句话写「没读出来」，不冒充未挂
                    描述们.append("%s %s · （没读出来） · 锚：—" % (天, 段["段"]))
            else:
                裸页段 += 1
                描述们.append("%s %s · 未挂 · 锚：—" % (天, 段["段"]))
            for 描 in 描述们:
                条目.append({"天": 天, "段": 段["段"], "description": 描})
    return {"items": 条目, "天们": list(天们), "条目数": len(条目), "段数": 段数,
            "有针段": 有针段, "裸页段": 裸页段, "坏针": 坏针}


def _留旧(路):
    """覆盖写之前把旧清单拷成 ``清单-现生成.旧-<时间>.json``（同秒撞名加序号，绝不盖掉）。"""
    根, 扩 = os.path.splitext(路)
    基 = "%s.旧-%s%s" % (根, _账.现在().strftime("%Y%m%d-%H%M%S"), 扩)
    试, n = 基, 1
    while os.path.exists(试):
        n += 1
        试 = "%s-%d" % (基, n)
    shutil.copyfile(路, 试)
    return 试


def 落缓存(果, 路=None):
    """把清单落到 ``沙箱\\针\\清单-现生成.json``（不带日期、覆盖写；旧的先备份一份）。

    备份件 ``清单-现生成.旧-<时间>.json`` 这一版不清理（只留底，没人读它）——要清再另说，
    省得自动删东西又删出一次事故。
    """
    路 = os.fspath(路) if 路 is not None else os.fspath(路径.现成针清单())
    os.makedirs(os.path.dirname(os.path.abspath(路)), exist_ok=True)
    if os.path.isfile(路):
        _留旧(路)
    正文 = {
        "生成时间": _账.钟(),
        "说明": "出卷用的清单：柜里的针＋当天的页现拼。description 仍是"
                "「天 段 · 架/格 · 锚：…」；裸页段写「未挂」。",
        "天们": 果.get("天们") or [],
        "条目数": 果.get("条目数") or 0,
        "段数": 果.get("段数") or 0,
        "有针段": 果.get("有针段") or 0,
        "裸页段": 果.get("裸页段") or 0,
        "坏针": 果.get("坏针") or 0,
        "items": 果.get("items") or [],
    }
    临 = "%s.tmp-%d" % (路, os.getpid())
    with open(临, "w", encoding="utf-8", newline="\n") as f:
        json.dump(正文, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(临, 路)
    return 路


def 现成清单(天=None, 天数=默认天数, 柜=None, 页根=None, 落盘=True):
    """出卷的清单：柜里的针＋当天的页现拼一张。只读柜和页；``落盘=True`` 才写缓存。

    回 ``现拼()`` 那一份，外加 ``"落"``（写到的缓存路径；``落盘=False`` 时是空串）。
    ``天`` 给了就只来这一天，``天数`` 是默认范围（最近 N 天）。
    """
    柜 = 柜 if 柜 is not None else _柜.读柜()
    if 柜 is None:
        raise ValueError("柜读不到：%s（清单要从柜里的针来，柜没了就只能退回老清单）"
                         % (抽屉.柜路径(),))
    天们_ = [_天字(天)] if 天 else 天们(天数=天数, 页根=页根)
    果 = 现拼(天们_, 柜, 页根=页根)
    果["落"] = ""
    果["落坏"] = ""
    if 落盘:
        try:
            果["落"] = 落缓存(果)
        except Exception as e:  # noqa: BLE001 —— 缓存写不进去只少一份留底，清单本身照用
            果["落坏"] = "%s: %s" % (type(e).__name__, e)
    return 果
