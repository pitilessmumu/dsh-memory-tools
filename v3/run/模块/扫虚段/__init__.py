# coding: utf-8
# DECISION: 钟或索引读不到单列「钟缺／索引缺口」，绝不当成 0 拍 | when: 不明（补记于 2026-11-16） | cause: 量不出来不等于虚胖；把读不到记成 0，名单里就全是假的虚胖段
# DECISION: 只读正本轴，E 盘备用金一个字节都不读 | when: 不明（补记于 2026-11-16） | cause: 备用金是回退那一刻的灾备，拿它盘点等于拿过去量现在
"""扫虚段：盘正本轴，列「钟面很长、其实没材料」的虚胖段（只读）。

来由：V2 有一件一次性的 扫虚段.py，判据是对的，可日子和输出去向都写死在 2026-11-12，
第二天就没人敢用。这一间只把那层「盘一遍、列名单」的外壳搬进 V3：日子由调用方给，
要落盘就落 state\\ 且文件名带当天——代码里没有一个具体日期。

判据一份都不在这里。钟面问 共用.册.弯.span_minutes，有材料几分钟问 弯.measure_span
（它就是 弯管.py 第 120–206 行那份内核，册里那份是原样搬过来的）。这一间只做三件事：
读轴行、拿两份数比大小、把名单排好。口径哪天改，这里跟着改，绝不养第二份。

只看正本 `.dsh-switchman\\axis\\正本\\轴\\<天>.md`。E 盘备用金是灾备，只在回退那一刻
打开；盘点拿它当尺子就是拿过去量现在（run\\check-备用金.py 那张考卷管的就是这个），
所以这里一个字节都不读。

四类结果，各归各的，不混着报：
  · 虚胖     —— 钟面 − 材料 > 60，或者钟索引**确认覆盖**这一段（已覆盖零拍）却 0 拍、
                轴上却写着正文；
  · 正常     —— 差没到线，而且覆盖状态判得了；
  · 索引缺口 —— 覆盖状态是部分覆盖 / 未建 / 读坏 / 未知：0 拍只说明索引没盖全，
                判不了，不能当虚胖证据，单列出来（不排除任何有效段）；
  · 钟缺     —— 这一天的钟、或者这个会话的拍读不到：量不出来就照实说，绝不当成 0。
"""
import datetime
import io
import re
from pathlib import Path

from 共用.册 import 键 as K
from 共用.册 import 弯, 轴 as 轴册, 路径

# 虚胖线：钟面比材料多出的分钟数，超过它才算虚胖。跟 V2 判据同一个数，
# 「60」本身不算（差 61 起才报），这一条不改；改的是量法，量法在 弯 里。
虚胖线 = 60
# 轴行正文的标记。这里只判「标记后面有没有字」，不抄正文、不把正文带出这一间。
正文标记 = "做了什么："
_天文件 = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")

_本机钟 = datetime.timezone(datetime.timedelta(hours=8))
_钟册 = None


def _钟():
    """按需装 V3 自己的钟索引；装不上回 None（那就退回「判不了」，不猜 0 拍）。"""
    global _钟册
    if _钟册 is None:
        try:
            from 模块.写轴.内部 import 钟索引
        except Exception:                                   # noqa: BLE001 缺件就判不了
            return None
        _钟册 = 钟索引
    return _钟册


def _底毫(天):
    """某天 00:00:00 的 epoch 毫秒（+08，跟钟索引一个口径）；认不出回 None。"""
    try:
        d = datetime.datetime.strptime(str(天), "%Y-%m-%d").replace(tzinfo=_本机钟)
    except (TypeError, ValueError):
        return None
    return int(d.timestamp() * 1000)


def _轴目录(轴根=None):
    """轴正本目录。轴根 只给夹具传（指到临时盘），平时问 路径.py，不在这儿拼字面量。"""
    return Path(轴根) if 轴根 is not None else Path(路径.轴正本())


def _路的天(路):
    """文件名是不是一天的轴（`2026-11-14.md`）；`-改动.md` 这类派生件不算一天。"""
    m = _天文件.match(Path(路).name)
    return m.group(1) if m else None


def _全部天(轴根=None):
    """正本里有哪些天的轴，按天排。读不到目录就明说，不拿空名单冒充「全部干净」。"""
    d = _轴目录(轴根)
    if not d.is_dir():
        raise FileNotFoundError("轴正本目录不在：%s（扫虚段只读正本，不碰备用金）" % d)
    return [天 for 天 in (_路的天(p) for p in sorted(d.glob("*.md"))) if 天]


def _读一天(天, 轴根=None):
    """读一天的轴原文。天写不成 YYYY-MM-DD、文件不在，都当场报，不猜日子。"""
    try:
        datetime.date.fromisoformat(str(天))
    except (TypeError, ValueError):
        raise ValueError('天 要写成 "YYYY-MM-DD"（只认本机钟那种写法），收到 %r' % (天,)) from None
    p = _轴目录(轴根) / ("%s.md" % 天)
    if not p.is_file():
        raise FileNotFoundError("这一天没有轴正本：%s" % p)
    try:
        with io.open(p, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError as e:
        raise ValueError("轴读不动：%s（%s）" % (p, e)) from None


def _段行(天, 原文):
    """把一天轴拆成段。段行正则借 轴 册那一把尺——轴格式只认一处，不在别处再写一条。

    2026-12-01 全审第 12 步：跨天行两头带四位日期前缀时，这里原来只认钟点、把日期丢了，
    于是 23:48→07:54 这种段算成「止 07:54 早于起 23:48」，钟面是负的、查钟也查错一天。
    现在跟着 轴.读轴 的口径走：有日期就用日期，没有就按标题那一天；止早于起仍然折到次日，
    分钟数超过 1440 表示「第二天」，段名照轴行原样写。
    """
    出 = []
    for 行 in (原文 or "").split("\n"):
        md = 轴册.段行日_re.match(行)
        if not md:
            continue
        起日, 起时, 起分, _起秒, 止日, 止时, 止分, _止秒, 会话 = md.groups()
        起日 = 起日 or 天
        止日 = 止日 or 起日
        try:
            跨 = (datetime.date.fromisoformat(止日) - datetime.date.fromisoformat(起日)).days
        except ValueError:
            跨 = 0
        起 = int(起时) * 60 + int(起分)
        止点 = int(止时) * 60 + int(止分)
        if 跨 == 0 and 止点 < 起:
            跨 = 1                      # 止早于起＝跨过零点，止是第二天那一刻
        止 = 止点 + 跨 * 1440
        位 = 行.find(正文标记)
        出.append({
            "天": 起日,
            # 段名用分钟精度：轴只精确到分，弯 的钟面口径也是分钟（止点那一整分钟都算这段）。
            "段": "%02d:%02d-%02d:%02d" % (起 // 60, 起 % 60, 止点 // 60, 止点 % 60),
            "起": 起,
            "止": 止,
            "会话": 会话.lower(),
            "有正文": bool(位 >= 0 and 行[位 + len(正文标记):].strip()),
        })
    return 出


def _钟拍账(天, 会话, 起, 止, 钟根=None):
    """这一段在钟索引里有多少拍、账到底覆没覆盖这一段。

    只借 弯 的读钟口拿拍（材料仍由 弯.measure_span 量）；「覆盖」改问钟索引的
    `拍们_带覆盖`（2026-12-02 外审第 1 条）：
      · 已覆盖零拍 / 已覆盖 → 判得了，0 拍才是真零拍；
      · 部分覆盖 / 未建 / 读坏 / 未知 → 判不了，0 拍只说明索引没盖全，不能当虚胖证据。
    回 dict：钟 / 拍 / 盖住 / 判得了 / 状态 / 为什么。
    """
    拍们, 为什么 = 弯._read_clock(天, 会话, 钟根)
    if 为什么:
        return {"钟": False, "拍": 0, "盖住": False, "判得了": False,
                "状态": "钟缺", "为什么": 为什么}
    基 = K.point(天, "00:00")
    if 基 is None:
        return {"钟": False, "拍": 0, "盖住": False, "判得了": False,
                "状态": "钟缺", "为什么": "%r 不是一天" % (天,)}
    跨零点 = 止 < 起
    低 = 基 + 起
    高 = 基 + 止 + (1440 if 跨零点 else 0)
    if 跨零点:
        # 跨零点的后半截在次日的钟里；两天拼起来才是这个会话连续的数轴。
        次日 = (datetime.date.fromisoformat(天) + datetime.timedelta(days=1)).isoformat()
        后, _后为什么 = 弯._read_clock(次日, 会话, 钟根)
        拍们 = 拍们 + 后
    拍们.sort(key=lambda t: t[0])
    段内 = sum(1 for t, _谁 in 拍们 if 低 <= t < 高 + 1)

    # 覆盖状态只问钟索引。窗口折成绝对毫秒，止那一分钟也算（跟 弯 的 `高 + 1` 同口径）。
    状态, 依据, 带拍 = "未知", "钟索引带覆盖读口不可用", None
    mod = _钟()
    底 = _底毫(天)
    if mod is not None and 底 is not None:
        try:
            窗起 = 底 + int(起) * 60000
            窗止 = 底 + (int(止) + 1 + (1440 if 跨零点 else 0)) * 60000
            根 = str(路径.根()) if 钟根 is None else None
            带 = mod.拍们_带覆盖(根, 会话, 窗起, 窗止, 钟根=钟根)
            状态 = str(带.get("状态") or "未知")
            依据 = str(带.get("依据") or "")
            带拍 = 带.get("拍")
        except Exception as e:                              # noqa: BLE001 读口坏了就判不了
            状态 = "未知"
            依据 = "钟索引带覆盖读口出错（%s）" % type(e).__name__
    if 带拍 is not None:
        段内 = len(带拍)
    判得了 = 状态 in ("已覆盖零拍", "已覆盖")
    return {"钟": True, "拍": 段内, "盖住": 判得了, "判得了": 判得了,
            "状态": 状态, "为什么": "" if 判得了 else 依据}


def _盘一段(行, 钟根=None):
    """一段轴行 → 一份账：钟面、材料、差、四类里归哪一类。"""
    钟面 = 弯.span_minutes(行["段"])
    if 钟面 is None:
        return dict(行, 钟面=0, 材料=0, 差=0, 拍=0, 块=0, 钟量成=False,
                    零拍有正文=False, 索引缺口=False, 钟缺=True, 虚胖=False,
                    判得了=False, 覆盖状态="未知", 备注="钟面认不出")
    量 = 弯.measure_span(行["天"], 行["会话"], 行["段"], 钟根)
    材料 = int(量.get("minutes") or 0)
    差 = int(钟面) - 材料
    拍账 = _钟拍账(行["天"], 行["会话"], 行["起"], 行["止"], 钟根)
    判得了 = bool(拍账["判得了"])
    # 2026-12-02 外审第 1 条：只有「账确实建过并覆盖这一段」时，0 拍才是真零拍。
    # 部分覆盖 / 未建 / 读坏 / 未知 一律判不了，单列「索引缺口」，不排除任何有效段。
    零拍有正文 = bool(行["有正文"] and 判得了 and 拍账["拍"] == 0)
    索引缺口 = bool(拍账["钟"] and not 判得了)
    钟缺 = not 拍账["钟"]
    虚胖 = bool(判得了 and (差 > 虚胖线 or 零拍有正文))
    return dict(行, 钟面=int(钟面), 材料=材料, 差=差, 拍=int(拍账["拍"]),
                块=int(量.get("blocks") or 0), 钟量成=bool(量.get("clock")),
                判得了=判得了, 覆盖状态=str(拍账.get("状态") or "未知"),
                零拍有正文=零拍有正文, 索引缺口=索引缺口, 钟缺=钟缺,
                虚胖=虚胖,
                备注="" if 判得了 else str(拍账.get("为什么") or ""))


def _今天(现在=None):
    """落盘文件名用的日期：本机钟，调用方可以传（夹具传同一个时刻，免得跨零点抖）。"""
    t = 现在
    if t is None:
        return datetime.date.today()
    if isinstance(t, datetime.datetime):
        return t.date()
    if isinstance(t, datetime.date):
        return t
    return datetime.date.fromisoformat(str(t))


def _落一盘(结, 现在=None, 落根=None):
    """把这份名单落成 md。只落 state\\（或夹具给的临时目录），文件名带当天，绝不写死日子。"""
    天 = _今天(现在)
    目录 = Path(落根) if 落根 is not None else Path(路径.状态())
    路 = 目录 / ("虚胖盘点-%s.md" % 天.strftime("%Y%m%d"))
    行 = ["# 虚胖段盘点 %s" % 天.isoformat(), "",
          "扫描：正本轴 %d 天、%d 段；虚胖 %d 段（其中「0 拍却有正文」%d 段）"
          % (len(结["天们"]), 结["行数"], len(结["虚胖"]),
             sum(1 for r in 结["虚胖"] if r["零拍有正文"])),
          "口径：钟面 = 止 − 起（跨零点 +1440）；材料 = 钟索引按「相邻两拍隔超过 60 分钟"
          "断开、取最长一截」；虚胖 = 钟面 − 材料 > %d，或钟索引**确认覆盖**这一段却 0 拍、"
          "轴上却写着正文。判据在 共用\\册\\弯.py（同 弯管.py 第 120–206 行那份，这里只调用）；"
          "覆盖状态问 钟索引.拍们_带覆盖（2026-12-02 外审第 1 条）。"
          % 虚胖线,
          "",
          "## 虚胖"]
    行 += [_一条(r) for r in 结["虚胖"]] or ["（没有）"]
    行 += ["", "## 索引缺口（部分覆盖/未建/读坏/未知，判不了；0 拍不算虚胖证据）"]
    行 += [_一条(r) for r in 结["索引缺口"]] or ["（没有）"]
    行 += ["", "## 钟缺（这一天的钟或这个会话读不到，按钟面算，没量出材料）"]
    行 += [_一条(r) for r in 结["钟缺"]] or ["（没有）"]
    行 += ["", "这是只读盘点：没写轴、没写玻璃、没碰 E 盘备用金。", ""]
    try:
        目录.mkdir(parents=True, exist_ok=True)
        with io.open(路, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(行))
        return str(路)
    except OSError as e:
        raise ValueError("名单没落成（只许落 state\\）：%s（%s）" % (路, e)) from None


def _一条(r):
    """一行账写成人话。0 拍那一类单独带标记，不跟普通虚胖混在一起。"""
    标 = "｜0 拍却有正文" if r["零拍有正文"] else ""
    钟 = "" if r["钟量成"] else "｜钟没量成，按钟面算"
    覆 = "" if r.get("判得了") else "｜覆盖=%s，判不了" % (r.get("覆盖状态") or "未知")
    return ("- %s %s [%s] 钟面 %d 分 / 材料 %d 分 / 差 %d 分 / 拍 %d%s%s%s"
            % (r["天"], r["段"], r["会话"], r["钟面"], r["材料"], r["差"], r["拍"],
               标, 钟, 覆))


def 盘点(天=None, 轴根=None, 钟根=None, 落盘=False, 落根=None, 现在=None):
    """盘一天（天="YYYY-MM-DD"）或全部天（天=None）→ 一份名单。

    只读：轴、钟都只读；落盘 也只是把名单写进 state\\（文件名带当天），
    不写轴、不写玻璃、不碰 E 盘备用金。

    轴根 / 钟根 / 落根 只给夹具用（指到临时目录），平时一律问 路径.py。
    返回：天们 / 行数 / 虚胖 / 索引缺口 / 钟缺 / 正常 / 线 / 落盘。
    """
    if 天:
        _读一天(天, 轴根)          # 先验日子写得对、这一天的轴真在，再动手
        天们 = [str(天)]
    else:
        天们 = _全部天(轴根)
    行们 = []
    for 一 in 天们:
        行们 += [_盘一段(r, 钟根) for r in _段行(一, _读一天(一, 轴根))]
    虚胖 = sorted([r for r in 行们 if r["虚胖"]],
                  key=lambda r: (-r["差"], r["天"], r["起"]))
    缺口 = sorted([r for r in 行们 if r["索引缺口"]], key=lambda r: (r["天"], r["起"]))
    钟缺 = sorted([r for r in 行们 if r["钟缺"]], key=lambda r: (r["天"], r["起"]))
    结 = {"天们": 天们, "行数": len(行们), "虚胖": 虚胖, "索引缺口": 缺口,
          "钟缺": 钟缺, "线": 虚胖线,
          "正常": len(行们) - len(虚胖) - len(缺口) - len(钟缺), "落盘": ""}
    if 落盘:
        结["落盘"] = _落一盘(结, 现在=现在, 落根=落根)
    return 结
