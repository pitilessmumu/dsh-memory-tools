# coding: utf-8
# DECISION: 轴上只补一行空段，正文一个字不写 | when: 2026-11-16 | cause: 木木 02:00 四条原话；V2 那版把批里 360 个汉字的摘要贴上轴，这版不抄
"""排异上轴：排异库里有批、轴上那一段空着，就在轴上补一行空段——正文一个字都不写。

木木 2026-11-16 02:00 定（原话四条：只落空段一行 / 正文不写 / 明细进玻璃 / 别替他编壳）：
轴上补的那一行只有两样东西——「这段时间没有对话」和「排异 N 条，明细在玻璃」。
V2 那一版（`run-已下架-20261114\\排异上轴.py`）把批里 360 个汉字的轴摘要贴上轴，
这一版不抄它：正文留在排异库里，轴上只留一个指路的段。

判据一处不另立：段行认 `共用.册.轴门.RE_LINE`，落盘只走 `共用.调("写正本")`
（门房 → 四格 → 位置 → 数量），这里只算「该补哪一行」、把 会话/起/止 递给门房。

用法（命令行在 `v3\\run\\排异上轴.py`）：
    --看 [--天 X]   只算该补哪几行，一个字不写（默认）
    --做 [--天 X]   真补：先备份这一天的正本，再走 写正本 落
退码：0 没有该补的／补成了；3 有该补的没补／门拒；2 量不出来（正本不在、批账读不出）。
"""
import json
import os
import shutil

import 共用
from 共用.册 import 路径, 轴门

行话 = "这段时间没有对话"
明细 = "明细在玻璃"


# ---------------------------------------------------------------- 原料
def _根(根=None):
    """轴正本根（含「轴」子目录那一层）：不给就问册。"""
    return os.path.abspath(str(根)) if 根 else os.path.join(str(路径.轴()), "正本")


def _天路(根, 天):
    return os.path.join(_根(根), "轴", "%s.md" % (天,))


def _读字(路):
    """读成文字；不在／读不了回 None（跟「读出来是空文件」分开）。"""
    try:
        with open(路, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _批账详(路=None):
    """排异批次账详细读：回 (条们, 坏行号们, 非空账行数)。

    2026-12-03 全审第 16 步：坏行原来静默跳过——批账整份坏掉时也回空表，
    收尾按「该补 0 行」退 0，跟「正常零条」同一个出口。坏行现在计数带出去，
    由调用方报出来；全坏由 算一天／做 退 2（量不出来）。
    """
    p = 路 or str(路径.排异批次())
    if not os.path.isfile(p):
        return [], [], 0
    出 = []
    坏 = []
    总 = 0
    with open(p, encoding="utf-8", errors="replace") as f:
        for 行号, 行 in enumerate(f, 1):
            行 = 行.strip()
            if not 行:
                continue
            总 += 1
            try:
                条 = json.loads(行)
            except ValueError:
                坏.append(行号)
                continue
            if isinstance(条, dict) and 条.get("batch"):
                出.append(条)
            else:
                # JSON 读得动、但不是一条批（没 batch）：同样算认不出，不猜。
                坏.append(行号)
    return 出, 坏, 总


def _批账(路=None):
    """只要认得出的批（老口子照旧回列表；坏行明细走 _批账详）。"""
    return _批账详(路)[0]


def _批们详(天="", 路=None):
    """按批号并批，另把批账的坏行、总行数、有效条数带出来。"""
    条们, 坏行, 账行 = _批账详(路)
    组 = {}
    for 条 in 条们:
        if 天 and 条.get("day") != 天:
            continue
        b = 条["batch"]
        批 = 组.setdefault(b, {"批号": b, "天": 条.get("day") or "", "sid": 条.get("sid") or "",
                              "span": "", "条": 0, "why": 条.get("why_kind") or ""})
        批["条"] += 1
        if 条.get("span") and not 批["span"]:
            批["span"] = 条["span"]
        if not 批["sid"]:
            批["sid"] = 条.get("sid") or ""
    return {"批们": sorted(组.values(), key=lambda x: (x["天"], x["span"])),
            "坏行": 坏行, "账行": 账行, "有效": len(条们)}


def _批们(天="", 路=None):
    """按批号并成一批：一个批里有五样，轴上只认这个批一次。"""
    return _批们详(天, 路)["批们"]


def _起止(文):
    """`06:37-17:38` → (起秒, 止秒)；跨零点按次日补。认不出回 None。"""
    if not 文 or "-" not in 文:
        return None
    左, 右 = 文.split("-", 1)
    s, e = 轴门._sec(左.strip()), 轴门._sec(右.strip())
    if s is None or e is None:
        return None
    if e < s:
        e += 86400
    return s, e


def _段行们(行们, 天=""):
    """(行号, 起秒, 止秒, 原文)；认不出的行不算段行，原样留着。

    2026-12-01 全审第 16 步：行首可以带四位日期（跨天行两头都有）。原来这里把日期整个丢掉，
    于是「起日不是这一天」的行也照这一天的钟去比——那属于另一份轴文件，拿来比会挡错段。
    现在带了日期又不等于 天 的行直接不算这一段（没带日期的照旧按 天 算）。
    """
    出 = []
    for i, 行 in enumerate(行们):
        m = 轴门.RE_LINE.match(行)
        if not m:
            continue
        起日 = (m.groupdict().get("d1") or "").strip()
        if 天 and 起日 and 起日 != str(天):
            continue
        s, e = 轴门._sec(m.group("s")), 轴门._sec(m.group("e"))
        if s is None or e is None:
            continue
        if e < s:
            e += 86400
        出.append((i, s, e, 行))
    return 出


# ---------------------------------------------------------------- 算
def 算一天(天, 根=None, 批路=None):
    """这一天该补哪几行。回 {码, 路, 行们, 应补, 说}；不写盘。"""
    路 = _天路(根, 天)
    文 = _读字(路)
    if 文 is None:
        return {"码": 2, "路": 路, "行们": [], "应补": [],
                "说": "正本这天不在：%s" % (路,)}
    行们 = 文.splitlines()
    段 = _段行们(行们, 天)
    批情 = _批们详(天, 批路)
    if 批情["坏行"] and not 批情["有效"] and 批情["账行"]:
        # 2026-12-03 全审第 16 步：整份批账一行都认不出 = 量不出来，不是「没有批」。
        # 这里退 2，跟「正常零条」分开；坏行号一并带出去，别让人对着空表猜。
        return {"码": 2, "路": 路, "行们": 行们, "应补": [],
                "说": "批账 %d 行全认不出（坏行：第 %s 行）——不是没有批，是账读不动"
                      % (批情["账行"],
                         "、".join(str(n) for n in 批情["坏行"][:12]))}
    应补 = []
    for 批 in 批情["批们"]:
        se = _起止(批["span"])
        if not se:
            continue  # 没 span 的批不知道占哪一段，不猜
        if not 批["sid"]:
            continue  # 批里没会话号，上不了门房：不替它编一个壳
        s, e = se
        if any(批["批号"] in x for _, _, _, x in 段):
            continue  # 轴上已经点过这个批的名，不重复补
        if any(not (e <= rs or re_ <= s) for _, rs, re_, _ in 段):
            continue  # 那一段轴上有人写了，就不算空段
        应补.append({
            "天": 天, "批号": 批["批号"], "sid": 批["sid"], "span": 批["span"],
            "起": s, "止": e, "条": 批["条"],
            "行": "- %s [%s] %s（排异 %d 条，%s）"
                  % (批["span"], 批["sid"], 行话, 批["条"], 明细),
        })
    # 2026-12-01 全审第 16 步第 3 条：只跟轴上的段比，等于放过「这一批和上一批自己重叠」——
    # 同一天两个新批首尾压在一起时，预览会并排列出两行，落下去就是两段叠在同一段时间上。
    # 这里按起点排一遍，前一批已经占住的区间，后一批压上去就不要了（先来的那批留着）。
    收了 = []
    for 补 in sorted(应补, key=lambda x: x["起"]):
        if any(not (补["止"] <= y["起"] or y["止"] <= 补["起"]) for y in 收了):
            continue
        收了.append(补)
    应补 = 收了
    return {"码": 0, "路": 路, "行们": 行们, "应补": 应补, "说": ""}


def _插一天(行们, 补们):
    """按起止把空段行插进那一天，别的行一个字节不动（插入，不重排、不改写）。"""
    行们 = list(行们)
    for 补 in sorted(补们, key=lambda x: x["起"]):
        段 = _段行们(行们)
        位 = None
        for i, s, e, _ in 段:
            if s >= 补["止"]:
                位 = i
                break
        if 位 is None:
            位 = (段[-1][0] + 1) if 段 else len(行们)
        行们.insert(位, 补["行"])
    return 行们


# ---------------------------------------------------------------- 落
def _门房根(根):
    """从 轴正本根 往上找 .dsh-switchman，拿它上面那层当工作区根。

    口径只有一处：门房.根（2026-12-01 合并，写轴/整平/这里 三处薄壳都转它）。
    """
    from 共用.册 import 门房 as _门房册
    return _门房册.根(_根(根))


def _钩们(根, 补们):
    """门房钩 / 四格钩：递事实给册，判据仍在那两处，这里不另判。"""
    from 共用.册 import 门房 as 门房册
    from 模块 import 写轴 as 写轴包

    def 房钩(天_, 行们_):
        房根 = _门房根(根)
        for 补 in 补们:
            起, 止 = 补["span"].split("-", 1)
            try:
                结 = 门房册.看(天_, 补["sid"], 起.strip(), 止.strip(), 根=房根)
            except Exception as e:  # noqa: BLE001 —— 门房没跑通等于没过
                return False, "门房没跑通：%s" % e
            if not 结.get("进"):
                return False, "门房拒 %s %s：%s" % (补["sid"], 补["span"], 结.get("理由"))
        return True, "门房：%d 段都进" % len(补们)

    def 格钩(天_, 行们_, 回执_=None):
        return 写轴包._四格发号(天_, 行们_, 回执_)

    return 房钩, 格钩


def 做(天="", 根=None, 批路=None, 真写=False, 备份目录=None):
    """补空段行。真写=False（默认）只报；真写=True 才落盘。

    真写时先按字节备份这一天正本，备份目录不给就 <SW>\\backups\\排异上轴-<本机戳>。
    """
    根 = _根(根)
    话 = []
    # 2026-12-03 全审第 16 步：坏行先报出来；整份坏掉就退 2，不落进「没有该补的」那条路。
    账情 = _批们详("", 批路)
    if 账情["坏行"]:
        话.append("批账坏行 %d 条（第 %s 行）：认不出的行没算进去。"
                  % (len(账情["坏行"]),
                     "、".join(str(n) for n in 账情["坏行"][:12])))
        if not 账情["有效"] and 账情["账行"]:
            return {"码": 2, "话": 话, "该补": 0, "落了": 0}
    天们 = [天] if 天 else sorted({x["天"] for x in 账情["批们"] if x.get("天")})
    该补总 = 0
    落了 = 0
    缺天 = 0
    for 天i in 天们:
        算 = 算一天(天i, 根=根, 批路=批路)
        if 算["码"] == 2:
            # 2026-12-01 全审第 16 步第 1 条：正本这天不在，原来只记一句话就接着走，
            # 收尾还按「该补 0 行」退 0——「没看」和「看过了没有要补的」长得一模一样。
            缺天 += 1
            话.append("%s：%s" % (天i, 算["说"]))
            continue
        补们 = 算["应补"]
        if not 补们:
            continue
        该补总 += len(补们)
        话.append("%s：该补 %d 行" % (天i, len(补们)))
        for 补 in 补们:
            话.append("  %s" % 补["行"])
        if not 真写:
            continue
        新行们 = _插一天(算["行们"], 补们)
        备份 = None
        try:
            # 备份落工作区那棵备份树（位置问册：路径.工作区备份()），不写 E 盘那份（沙箱不让写）。
            目录 = 备份目录 or os.path.join(
                os.fspath(路径.工作区备份()), "排异上轴-%s" % _本机戳())
            os.makedirs(目录, exist_ok=True)
            备份 = os.path.join(目录, "%s.md" % (天i,))
            if os.path.exists(备份):
                # 2026-12-01 全审第 16 步第 4 条：备份目录的戳只到分钟，同一分钟里重跑一次
                # copy2 就把上一份盖了——真出事想回滚时只剩最后一份。重名就加序号，一份不丢。
                n = 2
                while os.path.exists(os.path.join(目录, "%s-%d.md" % (天i, n))):
                    n += 1
                备份 = os.path.join(目录, "%s-%d.md" % (天i, n))
            shutil.copy2(算["路"], 备份)
        except OSError as e:
            话.append("  不写：备份没成（%s）" % e)
            continue
        房钩, 格钩 = _钩们(根, 补们)
        结果 = {}
        码, 落话 = 共用.调("写正本", 天i, 新行们, 缘由="排异上轴", 轴根=根,
                        留底=None, 结果=结果, 门房=房钩, 四格=格钩)
        if 码:
            话.append("  不落（码 %d）：%s" % (码, 落话 or "没给理由"))
            continue
        落了 += len(补们)
        话.append("  落了 %d 行；备份 %s" % (len(补们), 备份))
    if not 该补总:
        话.append("没有该补的：排异库里每个批在轴上都有人写，或者轴压根没空那一段。")
    if 真写:
        话.append("合计：补了 %d 行。" % 落了)
        码 = 0 if (落了 == 该补总 and not 缺天) else 3
    else:
        码 = 0 if (not 该补总 and not 缺天) else 3
    return {"码": 码, "话": 话, "该补": 该补总, "落了": 落了}


def 看(天="", 根=None, 批路=None):
    return 做(天, 根=根, 批路=批路, 真写=False)


def _本机戳():
    import datetime
    return datetime.datetime.now().strftime("%Y%m%d-%H%M")
