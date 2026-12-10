# coding: utf-8
# DECISION: 撞名只加序号另存（谁-1、谁-2），原始那份绝不覆盖、绝不删、绝不搬进 _作废 | when: 2026-11-14 | cause: 挪进 _作废 就等于从投递消失；这是木木 11-14 八点定、替掉 ERXIA_DELIVER 开关的三条口径之一
# DECISION: 用压力板替掉开关：待上架压了卡就动，没卡就什么都不做 | when: 2026-11-14 | cause: 有东西压上来就动，不靠人守，也不留一个开关让人忘
"""投递（实现）：把产物投进邮箱，按坐标上架，压力板替人守着「待上架」。

2026-11-14 拆件：门口那份 ``v3\\投递.py`` 只收参数、说人话、给退码；实现全在这一间。
路径一律问 ``共用.册.路径``，这一份不自己拼盘上位置。import 时零动作：不碰盘、
不 print、不 sys.exit，函数只 return（说人话由门和调用方去做）。

三条口径（木木 2026-11-14 八点定，替掉原来那道 ERXIA_DELIVER 开关）：

一、**只加不覆盖**。目标同名已存在就加序号（谁-1、谁-2）另存一份，原始那份绝不
    覆盖、绝不删除。原先还有一版把撞名的挪进 ``_作废`` 子目录——那版作废：删盘就
    从投递消失，不许搬进任何 ``_作废`` 目录。投完源文件照旧删掉（工作区不留副本）。
二、**压力板**。判卷收卷把段卡压进 ``sandbox-v3\\待上架\\``，``踩()`` 一脚扫过去：
    有卡就按卡上坐标上架、上完刷目录表、回一行话；没卡就什么都不做，回 ""。
    这就是替掉开关的那道闸——有东西压上来就动，没开关、没人守。
三、**上架顺手落针**。卡上那段**文件确认已在**之后，``踩()`` 顺手调 ``模块\\落针.投``
    落一针（轮号从卡里来，没有就 None；刷快捷方式=True）。一针多格本来就允许，不跟已有
    针打架；目录表刷坏不连坐落针，落针失败**不让上架回滚**，在投递账里留一条
    ``落针失败``（带天/段/格/轮/文件/重试身份），机器照着重试。
"""
import contextlib
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
import time
import uuid

from 共用.册 import 抽屉, 路径
from 共用.册.投递 import (上架错, 投名, 解坐标, 检真日, 在下面, 缺层, 重名格,
                         前缀, 树名, 前台名, 目录文件名, 待入格账名, 段卡式)

# 试车口子：None＝生产（全问册）。测试把它们指到 $env:TEMP，一个字节都不碰真的。
待架目录 = None      # 待上架目录；None＝路径.待上架()
试柜 = None          # 抽屉柜（dict）；None＝读生产柜
试根 = None          # 上架/投递的允许根；None＝沙箱
试账 = None          # 投递账文件；None＝路径.投递账()


# ---------------------------------------------------------------- 位置
def 邮箱():
    """投递的老去处：inbox\\二夏文档（文档类交付）。"""
    return os.fspath(路径.邮箱文档())


def 账路径():
    """投递账：一行一笔，追着写。"""
    return os.fspath(路径.投递账())


def 树根():
    """邮箱树：跟抽屉柜同构（架→格→[版本/子类]→天）。真落点先放沙箱，不往 inbox 堆。"""
    return os.fspath(路径.邮箱树())


def 前台根(树=None):
    """前台（待入格）：没坐标、或柜里没这一格的，原样摆这儿等木木下一轮点头。"""
    return os.path.join(树 or 树根(), 前台名)


def 目录表路径(树=None):
    return os.path.join(树 or 树根(), 目录文件名)


def 待入格路径(树=None):
    return os.path.join(前台根(树), 待入格账名)


# ---------------------------------------------------------------- 小件
def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _记(行, p=None):
    """账：一行一笔往下追加。写不进去只喊一声，不让它把投递带崩。"""
    p = p or 试账 or 账路径()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(行, ensure_ascii=False) + "\n")
    except Exception as e:                   # noqa: BLE001
        sys.stderr.write("投递账没写成（%s）：%s\n" % (p, e))


def _占名(p):
    """独占创建一个新名，返回（可写的文件对象, 真正的路径）；被占就加序号重试。

    **不再「先看存在再 copy2」**：两个进程同时上架会同时判「没重名」、落到同一个
    dst，后一个失败回滚时把前一个刚写好的件连目录一起删掉——件没了、源也没了。
    ``O_CREAT|O_EXCL`` 是盘上的原子闸：谁先建到谁占住这个名字，另一个只能换序号。
    序号加在扩展名前面（``…-0840-1.md``），原来那份一个字节都不碰。
    """
    目录, 名 = os.path.split(p)
    主, 尾 = os.path.splitext(名)
    i = 0
    while True:
        q = p if i == 0 else os.path.join(目录, "%s-%d%s" % (主, i, 尾))
        try:
            fd = os.open(q, os.O_CREAT | os.O_EXCL | os.O_WRONLY
                         | getattr(os, "O_BINARY", 0), 0o666)
        except FileExistsError:
            i += 1
            continue
        return os.fdopen(fd, "wb"), q


def _回滚(dst, 建过):
    """坏件删掉、这一趟新建的目录删掉（只删空的），别把半截东西留在格里。"""
    try:
        if os.path.isfile(dst):
            os.remove(dst)
    except OSError:
        pass
    for d in reversed(建过 or []):
        try:
            os.rmdir(d)                        # 非空就停，别动别人的东西
        except OSError:
            break


# ---------------------------------------------------------------- 投（老路：进 inbox）
def 投(文件们, 目标=None, 根=None, 账=None, 覆盖=False, 时刻=None):
    """把文件投进邮箱，成功一件删源一件。返回 0 成了 / 3 弯了 / 1 全没成 / 2 空清单。

    先整批验一遍再动手：有一个不在允许根下面就整批不投（宁可一件不投，也不投一半、
    更不能删错地方）。投一件记一行账，删之前比 sha256——复制坏了就不删源。

    **只加不覆盖**（2026-11-14 木木定）：目标同名已存在就加序号（谁-1、谁-2）另存
    一份，原始那份绝不覆盖、绝不删除。``覆盖`` 参数留着给老命令行，但它不再盖任何
    东西——真盖掉木木可能已经看过的那份，账上再清楚也是换了他手上的东西。
    名字带投出时刻（见 投名），同一分钟投两次就靠序号分。
    账= 只有试车用：把账写到临时文件；时刻= 同理，给测试钉死用。
    """
    目标 = 目标 or 邮箱()
    根 = 根 or 试根 or os.fspath(路径.沙箱())
    账 = 账 or 试账 or 账路径()

    文件们 = [os.path.abspath(p) for p in 文件们]
    if not 文件们:
        print("投递：跳过（没有要投的文件）")
        return 2

    坏 = []
    for p in 文件们:
        if not os.path.isfile(p):
            坏.append("%s 不存在" % p)
        elif not 在下面(p, 根):
            坏.append("%s 不在允许根 %s 下面（不许删沙箱外的东西）" % (p, 根))
        elif 在下面(p, 目标):
            坏.append("%s 已经在邮箱里了" % p)
    if 坏:
        print("投递：弯了，整批没投")
        for s in 坏:
            print("  · " + s)
        return 3

    建过 = []                               # 邮箱目录是不是这一趟才建的（回滚时只删自己建的）
    if not os.path.isdir(目标):
        建过 = [os.path.abspath(目标)]
    os.makedirs(目标, exist_ok=True)
    成了, 失败 = [], []
    for p in 文件们:
        dst = None                            # 只有占名成功了才有资格回滚
        try:
            f, dst = _占名(os.path.join(目标, 投名(p, 时刻)))
            try:
                with open(p, "rb") as 源:
                    shutil.copyfileobj(源, f)
                f.flush()
                os.fsync(f.fileno())
            finally:
                f.close()
            # 哈希只在删源之前算（读坏了还能回滚：源还在）。算出来这两份缓存着，
            # 拼账行只用缓存值——删完源件之后一个字节都不再读，第三次读抛异常
            # 就不会出现「源已删、收件又被回滚删掉」两头皆空。
            h源 = _sha(p)
            h收 = _sha(dst)
            if h源 != h收:
                raise IOError("复制后校验不一致")
            os.remove(p)                     # 投完工作区不留副本
            成了.append(dst)
            _记({"at": _now(), "from": p, "to": dst, "sha256": h收}, 账)
        except Exception as e:               # noqa: BLE001
            # 失败即回滚：只删自己占住的那一份（dst 为 None 说明名字都没占到，
            # 那就什么都没碰过），这一趟新起的目录删掉、账上留一行。
            if dst is not None:
                _回滚(dst, 建过)
            失败.append("%s → %s：%s（半截的已删）" % (p, dst or "（没占到名）", e))
            _记({"at": _now(), "状态": "投递失败", "from": p, "to": dst,
                 "原因": str(e)}, 账)
    if 失败:
        print("投递：弯了（成 %d 件，败 %d 件）" % (成了 and len(成了) or 0, len(失败)))
        for s in 失败:
            print("  · " + s)
        return 3 if 成了 else 1
    for d in 成了:
        print("投递：%s" % d)
    print("投递：成了 %d 件，源文件已删（工作区不留副本）" % len(成了))
    return 0


# ---------------------------------------------------------------- 按坐标上架
# 口径正本：``v3\\自动化链-20261110.md``（寄、上架、出目录表、把扣下的摆前台）。
# 这一节只落实现：坐标由二夏写，程序不判该不该寄；程序只负责按坐标落、扫树出表、
# 把没格可落的原样摆前台。路径规则一个字都不在这里重写——全问 抽屉.路径()。
def _柜(柜=None):
    """柜：给了就用给的（自检用）；试柜 指了就用试柜；都没指才读生产柜。"""
    if 柜 is not None:
        return 柜
    if 试柜 is not None:
        return 试柜
    p = os.fspath(路径.抽屉柜())
    if not os.path.isfile(p):
        return None
    return 抽屉.读(p)


def 上架(文件们, 坐标=None, 天=None, 段=None, 锚句="", 原文页="", 树=None,
        柜=None, 根=None, 账=None, 覆盖=False, 时刻=None, 前台账=None, 明细=None):
    """按坐标放进邮箱树的那一格；没坐标／没这一格就原样摆前台，报「回寄给你了」。

    三件事按口径办（自动化链-20261110.md）：
      1. 上架——按坐标落目录，架、格、天一层层进去，绝不摊平。路径问 抽屉.路径()，
         工具架版本层、事情架子类层、日期闸都在那一处；
      2. 格不在就不许自己刻抽屉、不许往地上放、不许换格硬塞：原样摆前台，每件记
         坐标、锚句、原文页三样，退出码给 3（要木木下一轮点头）；
      3. 摆完就刷目录表（刷目录），目录是树的影子，不是第二份真相。

    树里已有同名时**不再退 2 挡回去**：加序号（谁-1、谁-2）另存一份，原始那份一个
    字节都不碰（跟 投 同一条「只加不覆盖」）。落针不在这层：``踩()`` 上架成功后才
    顺手落，落不成不回滚。

    退出码：0 全上架；3 有件进前台（含坐标/天/段写坏）／部分失败；2 空清单；
    1 一件也没成／目录表没刷成／同架格重名拒上。

    ``明细``：给一个 dict，就在里面填三样结构化结果（给 ``踩`` 读，不再靠数退码猜）：
      ``"文件"`` [{"源","到","成","原因","sha256"}]——件到底落没落成；
      ``"目录"`` {"成","表","原因"}——目录表这一趟刷没刷成；
      ``"针"`` 这层不填（落针在 ``踩``，由它写）。
    件落成、目录表却刷坏的，两份结果各归各的，不再互相连坐。
    """
    树 = os.path.abspath(树 or 树根())
    根 = 根 or 试根 or os.fspath(路径.沙箱())
    账 = 账 or 试账 or 账路径()
    明细 = {} if 明细 is None else 明细
    明细.setdefault("文件", [])
    明细.setdefault("针", [])
    明细["目录"] = {"成": False, "表": "", "原因": "还没走到刷目录"}

    文件们 = [os.path.abspath(p) for p in 文件们]
    if not 文件们:
        print("上架：跳过（没有要上架的文件）")
        return 2

    坏 = []
    for p in 文件们:
        if not os.path.isfile(p):
            坏.append("%s 不存在" % p)
        elif not 在下面(p, 根):
            坏.append("%s 不在允许根 %s 下面（上架只收沙箱里的产物）" % (p, 根))
        elif 在下面(p, 树):
            坏.append("%s 已经在邮箱树里了" % p)
    if 坏:
        print("上架：弯了，整批没动")
        for s in 坏:
            print("  · " + s)
        return 3

    天 = str(天 or "").strip()
    段 = str(段 or "").strip()
    坐标 = str(坐标 or "").strip()
    层, 台因, 标 = None, "没给坐标，不知道挂哪一格", ""
    x = y = 版 = None
    坏因 = ""

    try:
        if 天:
            抽屉.检天(天)
            检真日(天)
        if 段:
            抽屉.检段(段)
        柜 = _柜(柜)
        if 坐标:
            x, y, 版 = 解坐标(坐标)
            if not 天:
                raise 上架错("给了坐标就得给天（YYYY-MM-DD）：版本层和天的文件夹都靠它")
            if 版 and 版 != 抽屉.版本(天):
                raise 上架错("坐标写的是 %s，按天 %s 算应是 %s（版本起日 %s）"
                             % (版, 天, 抽屉.版本(天), 抽屉.起日))
            标 = "%d.%d" % (x, y)
            if x == 抽屉.工具架:
                标 += "@" + (版 or 抽屉.版本(天))
            if 柜 is None:
                台因 = "抽屉柜还没立，不知道有哪些格"
            else:
                try:
                    抽屉.取格(柜, x, y)
                except 抽屉.抽屉错:
                    台因 = "柜里没有这一格（不自己刻抽屉）"
                else:
                    层 = 抽屉.路径(柜, x, y, 天)
    except (上架错, 抽屉.抽屉错) as e:
        # 解析坏了不许悄悄收成一句「整批没动」就退场：原件照样摆到前台，
        # 账上记一行（坐标、锚句、原文页、失败原因），退 3 让木木下一轮看得见。
        坏因 = str(e)
        层, 标 = None, ""
        台因 = "坐标/天/段写坏了：%s（不猜、不刻抽屉）" % 坏因

    # 同架里两个格重名 → 两个坐标落成同一个目录，两边都报「上架成功」。
    # 抽屉.py 那边不改，这道闸只能摆在这里：上架前查，重名直接拒（退 1）。
    if 柜 is not None and x is not None and not 坏因:
        重格 = 重名格(柜, x)
        if 重格:
            print("上架：弯了（%s架里有格重名，两个坐标会落成同一个目录），整批没动"
                  % 抽屉.架名[x])
            for 名, 坐们 in 重格:
                print("  · 重名：%s ← %s" % (名, " / ".join(坐们)))
            _记({"at": _now(), "状态": "重名拒上", "坐标": 坐标, "天": 天,
                 "重名": {名: 坐们 for 名, 坐们 in 重格}}, 账)
            return 1

    成了, 失败, 台面 = [], [], []
    for p in 文件们:
        名 = 投名(p, 时刻)
        目录 = os.path.join(树, *(层 or [前台名]))
        建过 = 缺层(os.path.join(目录, 名), 树)   # 这一趟要新建的目录，失败了照它删
        dst = None                            # 只有占名成功了才有资格回滚
        try:
            os.makedirs(目录, exist_ok=True)
            f, dst = _占名(os.path.join(目录, 名))
            try:
                with open(p, "rb") as 源:
                    shutil.copyfileobj(源, f)
                f.flush()
                os.fsync(f.fileno())
            finally:
                f.close()
            # 哈希只在删源之前算（理由同 投：删完之后不再读，第三次读炸了也不会
            # 落到「源已删、收件又被回滚」）。两份值缓存着拼账行。
            h源 = _sha(p)
            h收 = _sha(dst)
            if h源 != h收:
                raise IOError("复制后校验不一致")
            os.remove(p)                       # 上架完工作区不留副本
        except Exception as e:                 # noqa: BLE001
            # 失败即回滚：只删自己占住的那一份，目录只删这一趟新建、且空了的。
            if dst is not None:
                _回滚(dst, 建过)
            失败.append("%s → %s：%s（半截的已删）" % (p, dst or "（没占到名）", e))
            明细["文件"].append({"源": p, "到": dst or "", "成": False, "原因": str(e)})
            _记({"at": _now(), "状态": "上架失败", "from": p, "to": dst, "坐标": 坐标,
                 "天": 天, "段": 段, "原因": str(e)}, 账)
            continue
        if 层:
            成了.append(dst)
            明细["文件"].append({"源": p, "到": dst, "成": True, "sha256": h收})
            _记({"at": _now(), "from": p, "to": dst, "状态": "上架", "坐标": 标,
                 "天": 天, "段": 段, "sha256": h收}, 账)
        else:
            台 = {"文件": os.path.basename(dst), "到": dst, "坐标": 坐标, "天": 天, "段": 段,
                 "锚句": str(锚句 or "").strip(), "原文页": str(原文页 or "").strip(),
                 "原因": 台因, "at": _now()}
            台面.append(台)
            if 前台账 is not None:
                前台账.append(台)
            明细["文件"].append({"源": p, "到": dst, "成": True, "sha256": h收,
                                "前台": True})
            _记(台, 待入格路径(树))
            _记({"at": 台["at"], "from": p, "to": dst, "状态": "前台", "坐标": 坐标,
                 "天": 天, "段": 段, "原因": 台因, "sha256": h收}, 账)

    for d in 成了:
        print("上架：%s" % d)
    if 台面:
        print("上架：%d 件没上架，原样摆到前台了（回寄给你了）" % len(台面))
        for r in 台面:
            print("  · %s（坐标 %s：%s）" % (r["文件"], r["坐标"] or "没给", r["原因"]))
    if 失败:
        print("上架：弯了（成 %d 件，败 %d 件）" % (len(成了), len(失败)))
        for s in 失败:
            print("  · " + s)
    elif not 台面:
        print("上架：成了 %d 件，源文件已删（工作区不留副本）" % len(成了))

    目录坏 = ""
    try:
        表 = 刷目录(树=树, 柜=柜)
        print("目录表：%s" % 表)
        明细["目录"] = {"成": True, "表": 表, "原因": ""}
    except Exception as e:                     # noqa: BLE001
        # 目录表刷不出来就是树不完整：跟 --刷目录 那条路一个口径，一律算错、退 1。
        # 但「目录没刷成」只算目录这一样坏；文件那一样早就在明细里落好了。
        目录坏 = str(e)
        sys.stderr.write("目录表没刷成：%s\n" % 目录坏)
        明细["目录"] = {"成": False, "表": "", "原因": 目录坏}
        _记({"at": _now(), "状态": "目录表失败", "树": 树, "原因": 目录坏}, 账)

    if 目录坏:
        return 1
    if 失败:
        return 3 if (成了 or 台面) else 1
    return 3 if 台面 else 0


def _读台面(树=None):
    """前台账（jsonl，一行一件）。坏行跳过，不让一行烂账带崩目录。"""
    out = []
    p = 待入格路径(树)
    if not os.path.isfile(p):
        return out
    with open(p, "r", encoding="utf-8") as f:
        for 线 in f:
            线 = 线.strip()
            if not 线:
                continue
            try:
                out.append(json.loads(线))
            except ValueError:
                continue
    return out


def _扫层(p):
    """扫一格：几个文件、最新一个天文件夹是哪天、哪些散件摊在外头没进天。

    散件＝不在「天」文件夹里的文件：格根上、版本层上、子类层上的都算。
    天文件夹里的才是按规矩落下的，不算散。返回（文件数，最新天，散件相对路径）。
    """
    数, 天们, 散 = 0, [], []
    for 底, 子们, 文件们 in os.walk(p):
        是天 = bool(抽屉.RE_天.match(os.path.basename(底)))
        if 是天:
            天们.append(os.path.basename(底))
        else:
            散.extend(os.path.relpath(os.path.join(底, f), p) for f in 文件们)
        数 += len(文件们)
    return 数, (max(天们) if 天们 else ""), 散


def 刷目录(树=None, 柜=None):
    """扫一遍邮箱树，重写树根那份 目录.md：一格一行。

    一格一行，写格名、这一格里几个文件、最新一个是哪天。目录表是树的影子（口径
    「目录表不是第二份真相」）：删了能由树重生成，所以这里只读树、只写这一份表，
    不改柜、不动文件。工具架的版本层和事情架的子类层靠扫描认，不另写一遍路径规则。
    """
    树 = os.path.abspath(树 or 树根())
    柜 = _柜(柜)
    位 = {}
    for g in (柜 or {}).get("格") or []:
        位.setdefault((抽屉.架名.get(g["x"]), g["名"]), (g["x"], g["y"]))

    头 = 抽屉.本机现在().strftime("%Y-%m-%d %H:%M")
    out = ["# 邮箱目录 — %s" % 头, "",
           "一格一行：坐标 格名 · 几件 · 最新一天。这是扫树扫出来的影子，删了能重生成。", ""]
    杂 = []
    散件们 = []
    for x in sorted(抽屉.架名):
        架p = os.path.join(树, 抽屉.架名[x])
        if not os.path.isdir(架p):
            continue
        行们 = []
        for 名 in sorted(os.listdir(架p)):
            子p = os.path.join(架p, 名)
            if not os.path.isdir(子p):
                杂.append("%s（摊在架根上，不是格）" % os.path.relpath(子p, 树))
                continue
            数, 末, 散 = _扫层(子p)
            坐 = 位.get((抽屉.架名[x], 名))
            号 = ("`%d.%d`" % 坐) if 坐 else "（柜里没这格）"
            行 = "- %s %s · %d 件 · 最新 %s" % (号, 名, 数, 末 or "—")
            if 散:
                行 += " · %d 件散件（没进天，不该摊平）" % len(散)
                散件们.extend(os.path.join(抽屉.架名[x], 名, s) for s in 散)
            行们.append(行)
        out += ["## %d %s（%d 格）" % (x, 抽屉.架名[x], len(行们)), ""]
        out += 行们 if 行们 else ["（空）"]
        out.append("")

    台 = _读台面(树)
    在台 = [r for r in 台 if r.get("到") and os.path.isfile(r["到"])]
    os.makedirs(前台根(树), exist_ok=True)
    有名 = {r.get("文件") for r in 在台}
    多出 = sorted(n for n in os.listdir(前台根(树))
                if n != 待入格账名 and os.path.isfile(os.path.join(前台根(树), n))
                and n not in 有名)
    out += ["## 前台（待入格，%d 件）" % len(在台), ""]
    if not 在台:
        out.append("（空）")
    for r in 在台:
        out.append("- `%s` · 坐标 %s · 天 %s · 段 %s · 锚句「%s」 · 原文页 `%s` · %s"
                   % (r.get("文件", ""), r.get("坐标") or "没给", r.get("天") or "—",
                      r.get("段") or "—", r.get("锚句") or "（没给）",
                      r.get("原文页") or "（没给）", r.get("原因") or ""))
    for n in 多出:
        out.append("- `%s`（台面上有文件、账上没有记录）" % n)
    out.append("")

    if 散件们:
        out += ["## 散件（摊在格里、没进天文件夹）", ""]
        out += ["- `%s`" % s for s in 散件们]
        out.append("")

    if 杂:
        out += ["## 不认识的东西（不刻抽屉、不摊架根）", ""]
        out += ["- " + s for s in 杂]
        out.append("")

    os.makedirs(树, exist_ok=True)
    p = os.path.join(树, 目录文件名)
    临 = os.path.join(树, ".%s.tmp-%d" % (目录文件名, os.getpid()))
    try:
        with open(临, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(临, p)
    finally:
        if os.path.exists(临):
            os.remove(临)
    return p


# ---------------------------------------------------------------- 压力板（踩）
def _一行(s):
    """把一句话压成一行：返回给调用方的那行话里不许带换行。"""
    return " ".join(str(s or "").split())


def _读卡(路):
    """读一张段卡：天/段从名字来，坐标、原文页、轮从行里来；名字不对就抛 ValueError。

    认的是判卷收卷写的那种：``二夏-段卡-<天>-<时.分>-<时.分>.md``，卡里写着
    ``- 坐标：2.11``、``- 原文页：记忆/…``；``- 轮：N`` 有就认，没有就 None。
    """
    名 = os.path.basename(路)
    m = 段卡式.match(名)
    if not m:
        raise ValueError("名字不是段卡（要 二夏-段卡-<天>-<时>.<分>-<时>.<分>.md）")
    出 = {"路": 路, "天": m.group(1),
          "段": "%s:%s-%s:%s" % (m.group(2), m.group(3), m.group(4), m.group(5)),
          "坐标": "", "原文页": "", "轮": None}
    with open(路, encoding="utf-8", errors="replace") as f:
        行们 = f.read().splitlines()
    for 行 in 行们:
        s = 行.strip()
        if s.startswith("- 坐标："):
            出["坐标"] = s[len("- 坐标："):].strip()
        elif s.startswith("- 原文页："):
            出["原文页"] = s[len("- 原文页："):].strip()
        elif s.startswith("- 轮：") or s.startswith("- 轮:"):
            v = s.split("：", 1)[-1] if "：" in s else s.split(":", 1)[-1]
            try:
                出["轮"] = int(v.strip())
            except ValueError:
                出["轮"] = None
    return 出


def _落一根(天, 段, 坐标, 轮):
    """上架成了才顺手落针；函数里 import 落针，免得两间在 import 时打结。

    落针失败不许把上架回滚——东西已经在树上了，针没落成是另一笔账。
    工具架坐标可能带版本（``1.2@V3``），落针._清格 只认「架.格」：这里只把**传参
    那一份**摘掉 @，卡上和树上的名字一个字都不动。
    """
    格 = str(坐标 or "").split("@")[0].strip()
    # 2026-11-30（任务清单第 10 条）：原来 `from 模块 import 落针` 直连，另给一句
    # `except ImportError: from .. import 落针` 兜底——注册口里的「落针」本来就是给这条
    # 路开的，却一直没人走；那句兜底也是死代码（本文件第 31 行硬 import `共用.册`，
    # 以 `run.模块.投递` 进来的路根本不存在）。改走正门，名字表里只留一处。
    try:
        from 共用 import 调
        r = 调("落针", 天=天, 段=段, 格们=格, 轮=轮, 刷快捷方式=True)
    except Exception as e:                   # noqa: BLE001 —— 落针炸了也不许掀上架
        return False, "落针抛了：%s" % e
    return bool(r.get("成")), str(r.get("说") or "")


# ---------------------------------------------------------------- 锁
def _锁身份():
    """这一次踩的持有人身份：pid＋随机 token＋立锁时刻。认人靠 token，pid 只用来判活。"""
    return {"pid": os.getpid(), "token": uuid.uuid4().hex, "at": _now()}


def _读锁(p):
    """读锁里的身份。老锁（纯文字）／坏锁／空锁都回 None——那种只能按时间判残。"""
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            文 = f.read(4096).strip()
    except OSError:
        return None
    try:
        值 = json.loads(文)
    except ValueError:
        return None
    if isinstance(值, dict) and 值.get("token"):
        return 值
    return None


def _活(pid):
    """这号进程还在不在：Windows 问 kernel32（os.kill(pid,0) 在 Windows 会真杀进程）。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k.GetExitCodeProcess.argtypes = [ctypes.c_void_p,
                                         ctypes.POINTER(ctypes.c_ulong)]
        k.GetExitCodeProcess.restype = ctypes.c_int
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            # 拒绝访问＝这号进程在（只是不让我查）；无效参数才＝没这号进程。
            return ctypes.get_last_error() == 5
        try:
            code = ctypes.c_ulong(0)
            if not k.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259              # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _可接管(旧, 锁):
    """这把锁能不能接：有身份就看持有人活没活（活着一律不接，哪怕很旧）；
    没有可验证身份（老格式/坏锁/有 token 没 pid）才退回「超过半小时」——时间只是
    最后一道兜底。"""
    if 旧 is not None:
        try:
            pid = int(旧.get("pid"))
        except (TypeError, ValueError):
            pid = 0
        if pid > 0:
            return not _活(pid)
    try:
        return (time.time() - os.path.getmtime(锁)) >= 1800
    except OSError:
        return False


def _拿锁(锁, 我):
    """O_CREAT|O_EXCL 占锁；占不到先看能不能接管，能就原子挪走再抢。

    挪走以后要复核「挪走的真是刚才判残的那把」：不是就还回去，绝不硬抢别人新立的锁。
    """
    for _ in range(3):
        try:
            fd = os.open(锁, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
        except FileExistsError:
            旧 = _读锁(锁)
            if not _可接管(旧, 锁):
                return False
            回收 = "%s.stale-%d-%s" % (锁, os.getpid(), 我["token"])
            try:
                os.replace(锁, 回收)
            except OSError:
                return False
            拿走 = _读锁(回收)
            if 拿走 != 旧:
                # 挪走的是别人刚立的新锁：原位空着就还回去，不替别人做主。
                if not os.path.exists(锁):
                    try:
                        os.replace(回收, 锁)
                    except OSError:
                        pass
                try:
                    os.remove(回收)
                except OSError:
                    pass
                return False
            try:
                os.remove(回收)
            except OSError:
                pass
            continue
        except OSError:
            return False
        try:
            os.write(fd, json.dumps(我, ensure_ascii=False).encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        return True
    return False


def _放锁(锁, 我):
    """只放自己拿的那把：先读当前 token，对不上（已被接管／换了持有人）就一个字节不动。"""
    if not 我:
        return
    现 = _读锁(锁)
    if not 现 or 现.get("token") != 我.get("token"):
        return
    try:
        os.remove(锁)
    except OSError:
        pass


def _格(坐标):
    """落针只认「架.格」：把工具架的 @版本 摘掉（传参那一份，不动卡和树）。"""
    return str(坐标 or "").split("@")[0].strip()


def _落针身份(天, 段, 坐标, 轮):
    """一条落针记录的身份：重试时按它去重／对账，不看人话。"""
    return "针|%s|%s|%s|%s" % (天, 段, _格(坐标), "" if 轮 is None else 轮)


def 踩(树=None):
    """压力板：扫 待上架 里的段卡，按卡上坐标上架，上完刷目录表。

    回 ``(话, 详情)``：话是给人看的一行（没东西压着时 ""）；详情至少四栏——
    ``"上架"`` [(天,段,坐标)]、``"前台"`` [(天,段,坐标,原因)]、``"没上"`` [(天,段,原因)]、
    ``"认不出"`` [(文件名,原因)]。**前台不是上架成功**：卡被摆到前台等木木点头，
    话里不许把前台说成落到了那个坐标；判卷只把「上架」那栏记成已投。

    上架结果拆成三样，机器各读各的（不再靠数退码猜）：
      ``"文件"`` [{"天","段","源","到","成","原因"}]——件落没落；
      ``"目录"`` [{"天","段","成","原因"}]——目录表刷没刷（以这一脚最后一次刷为准）；
      ``"针"``   [{"天","段","格","轮","成","原因","重试身份","文件"}]——针落没落。
    落针只看「文件确认已在」，目录表刷坏不连坐；针没落成的另在投递账里留一条
    ``"落针失败"``，带 天/段/格/轮/文件/重试身份，机器照着重试，不用新开一套账。

    没东西压着就什么都不做，回 ("", {})。待上架 下先开一个 ``.正在踩`` 锁
    （O_CREAT|O_EXCL）：开不到就认为另一脚正在踩，直接回 ("", {})——到点兜底和
    判卷收卷不会两脚同时踩。锁里写 pid＋token：接管前核对持有人活没活，活着一律
    不接；释放前核对 token 还是不是自己那把，不是就绝不动别人的锁。
    """
    目录 = os.fspath(待架目录 or 路径.待上架())
    根 = os.fspath(试根 or 路径.沙箱())
    if not os.path.isdir(目录):
        return "", {}
    锁 = os.path.join(目录, ".正在踩")
    我 = _锁身份()
    if not _拿锁(锁, 我):
        return "", {}
    try:
        卡们 = sorted(os.path.join(目录, n) for n in os.listdir(目录)
                     if n.endswith(".md") and os.path.isfile(os.path.join(目录, n)))
        if not 卡们:
            return "", {}

        上架们, 前台们, 没上, 认不出, 针话 = [], [], [], [], []
        文件们, 目录们, 针们 = [], [], []
        for 路 in 卡们:
            try:
                卡 = _读卡(路)
            except (ValueError, OSError) as e:
                认不出.append((os.path.basename(路), str(e)))
                文件们.append({"天": "", "段": "", "源": os.path.basename(路), "到": "",
                              "成": False, "原因": str(e)})
                continue
            记台, 单明 = [], {}
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    码 = 上架([路], 坐标=卡["坐标"], 天=卡["天"], 段=卡["段"],
                              原文页=卡["原文页"], 树=树, 柜=试柜, 根=根, 账=试账,
                              前台账=记台, 明细=单明)
            except Exception as e:           # noqa: BLE001 —— 一张卡炸了不许掀整盘
                没上.append((卡["天"], 卡["段"], "上架抛了：%s" % e))
                文件们.append({"天": 卡["天"], "段": 卡["段"], "源": 路, "到": "",
                              "成": False, "原因": "上架抛了：%s" % e})
                continue

            件 = next((x for x in (单明.get("文件") or []) if x.get("成")), None)
            到 = str((件 or {}).get("到") or "")
            件在 = bool(到) and os.path.isfile(到)
            文件们.append({"天": 卡["天"], "段": 卡["段"], "源": 路, "到": 到,
                          "成": 件在,
                          "原因": "" if 件在 else str((件 or {}).get("原因") or "上架没落成")})
            目录们.append({"天": 卡["天"], "段": 卡["段"],
                          "成": bool((单明.get("目录") or {}).get("成")),
                          "原因": str((单明.get("目录") or {}).get("原因") or "")})

            if os.path.isfile(路):
                没上.append((卡["天"], 卡["段"], "上架退 %d，卡还压着" % 码))
                continue
            if 记台:
                前台们.append((卡["天"], 卡["段"], 卡["坐标"],
                              str(记台[0].get("原因") or "")))
                continue
            上架们.append((卡["天"], 卡["段"], 卡["坐标"]))
            if not 卡["坐标"]:
                continue

            # 落针只按「文件确认已在」触发：上架因为目录表刷坏退 1，也照样落，
            # 不让一张已经上架的卡因为它那一针被永久漏掉。
            身份 = _落针身份(卡["天"], 卡["段"], 卡["坐标"], 卡["轮"])
            条 = {"天": 卡["天"], "段": 卡["段"], "格": _格(卡["坐标"]),
                  "轮": 卡["轮"], "重试身份": 身份, "文件": 到}
            if not 件在:
                条.update({"成": False, "原因": "文件没确认在，不落针"})
                针们.append(条)
                _记({"at": _now(), "状态": "落针失败", "天": 卡["天"], "段": 卡["段"],
                     "格": _格(卡["坐标"]), "轮": 卡["轮"], "坐标": 卡["坐标"],
                     "文件": 到, "原因": "文件没确认在，不落针", "重试身份": 身份},
                   试账 or 账路径())
                continue
            成, 说 = _落一根(卡["天"], 卡["段"], 卡["坐标"], 卡["轮"])
            条.update({"成": bool(成), "原因": "" if 成 else 说})
            针们.append(条)
            针话.append(说 if 成 else "针没落成：" + 说)
            if not 成:
                _记({"at": _now(), "状态": "落针失败", "天": 卡["天"], "段": 卡["段"],
                     "格": _格(卡["坐标"]), "轮": 卡["轮"], "坐标": 卡["坐标"],
                     "文件": 到, "原因": 说, "重试身份": 身份}, 试账 or 账路径())

        表坏 = ""
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                刷目录(树=树, 柜=试柜)
        except Exception as e:               # noqa: BLE001
            表坏 = str(e)
        # 目录这一样以这一脚最后一次刷为准：最后刷成了，就都算成；最后没刷成，都算败。
        for 条 in 目录们:
            if 表坏:
                条["成"], 条["原因"] = False, 表坏
            elif not 条.get("成"):
                条["成"], 条["原因"] = True, ""

        句 = ["吃掉 %d 张段卡" % (len(上架们) + len(前台们))]
        if 上架们:
            句.append("上架 " + "；".join("%s %s→%s" % x for x in 上架们[:4]))
        if 前台们:
            句.append("摆前台 %d 张（要人点头）：%s" % (
                len(前台们),
                "；".join("%s %s 坐标 %s（%s）" % (t, d, z or "没给", r)
                         for t, d, z, r in 前台们[:3])))
        if 没上:
            句.append("没上成 %d 张，卡留在待上架（%s）" % (
                len(没上), "；".join("%s %s（%s）" % x for x in 没上[:3])))
        if 认不出:
            句.append("认不出 %d 张，原样留着（%s）" % (
                len(认不出), "；".join("%s（%s）" % x for x in 认不出[:3])))
        成针 = [s for s in 针话 if not s.startswith("针没落成")]
        败针 = [s for s in 针话 if s.startswith("针没落成")]
        if 成针:
            句.append("落针 %d 根" % len(成针))
        if 败针:
            句.append("；".join(败针[:3]))
        句.append("目录表没刷成：%s" % 表坏 if 表坏 else "目录表已刷")
        return ("待上架：" + _一行("，".join(句)),
                {"上架": 上架们, "前台": 前台们, "没上": 没上, "认不出": 认不出,
                 "文件": 文件们, "目录": 目录们, "针": 针们})
    finally:
        _放锁(锁, 我)
