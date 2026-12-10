# coding: utf-8
# DECISION: 判据顺序钉死——先扫「他开不开口」，数拍退成第四步的依据 | when: 2026-11-14 | cause: 木木 08:36 定死不许换；同一个 session 切出来的段按「这段对话的延续」处理，不进门
# DECISION: 数拍的数字和比较符号从旧件原样搬，只改入口判据 | when: 2026-11-14 | cause: 06:53 从 旧\run\空壳检测.py 的 judge() 搬来，一个数没改
# DECISION: 时间轴断口只留标记、不排除 | when: 2026-11-14 | cause: 一断口就把主轴白删一截
"""空壳：一页有没有长成（真对话 / 断口 / 测试壳 / 真空壳）。

判据顺序（木木 2026-11-14 08:36 定死，不许换）：
  ⓪ 进门先过一道闸（木木 2026-11-12 08:25）：只有该会话的第一页才判空壳。同一个 session 里
     切出来的段，不管拍多拍少一律不进这道门，按「这段对话的延续」处理。`判页()` 只吃一页，
     所以 是首页 由扫页的人算好传进来；没传（None）就保持老人行为并写明「判不了是不是首页」。
  ① 这一页里有没有「他」开口 —— 扫对话正文，逐句走 `共用.册.归属.is_human(kind, text)`；
     程序投的、子代理回执都不算人。找得到一句 → 真对话，结束。
  ② 找不到 → 可疑。
  ③ 可疑先问弯管：这一段是不是异常的时间轴断口（页键造不出 / 过夜段 / 跨零点长段 /
     段内时间跳变）。是断口 → 「断口」：留标记、不排除——一断口就把主轴白删一截。
  ④ 不是断口才分：思考页 >= 思考线（默认 20000 字节）→ 测试壳；否则 → 真空壳。

第四步的数拍还是原来那套（2026-11-14 06:53 从 `旧\\run\\空壳检测.py` 的 `judge()` 原样搬来，
数字和比较符号一个没改）：
  总拍 < 总拍线（默认 5）或 木拍 <= 木拍线（默认 2）→ 没长成 → 再看思考页字节。
新判据只把「有没有他开口」提到最前面，数拍退成第四步的依据；
`判()` / `判一页()` 原样留着，别删。
另有「待判」：钟索引给不出这一段的账时不猜，跟原 judge 的 wait_clock 一样。

没搬的两样（它们决定的是「进不进主轴」，不是「是不是空壳」）：
  · 第①步子袋（会话头 origin / delegationDepth）——旧件里单列一栏；
  · 第三样「有没有接着长」（往后几页找本页线索）——旧件里只在真空壳上判进主轴。
  这两样要进 V3，先得有会话日志头和后续页的读法，不在这次搬的判据里。

数拍、认人不另写：拍来自 V3 自己的钟索引（`模块\\写轴\\内部\\钟索引.py`），
它认「木」拍时走 `共用.册.归属`；断口判断全借 `共用.册.弯`（判弯 / measure_span），
不另写一套时长口径。这里只判，不数第二遍。

写账：`按天写账()` 把这一天的判定并进 `<沙箱>\\state\\空壳排除.json`（口径照旧的那份：
「页」只收进主轴=否 的测试壳/真空壳，「断口」单列一栏只留标记、不排除），一天只写一次。
出报告：`出报告(排除, 日子="")` 把排除账抄成一页 md（纯函数，只拼字符串，不 print、不写盘）。
路径只问库（`共用.册.路径`）；import 这一刻不碰盘、不 print、不 sys.exit。
"""
import datetime
import json
import os
import re
import tempfile
from pathlib import Path

from 共用.册 import 归属, 路径

总拍线默认 = 5
木拍线默认 = 2
思考线默认 = 20000

_会话 = re.compile(r"会话\s*([0-9a-f]{8})")
_页名 = re.compile(r"^(\d{1,2})[.:](\d{2})[-–—](\d{1,2})[.:](\d{2})")

_钟模块 = None


def _钟():
    """按需装 V3 自己那份钟索引；装不上回 None（数拍就让给人判「待判」，不猜）。"""
    global _钟模块
    if _钟模块 is None:
        try:
            from 模块.写轴.内部 import 钟索引
        except Exception:                                   # noqa: BLE001 缺件就走「待判」
            return None
        _钟模块 = 钟索引
    return _钟模块


# ---------------------------------------------------------------- 判

def 判(总拍, 木拍, 思考字节, 总拍线=总拍线默认, 木拍线=木拍线默认, 思考线=思考线默认):
    """四样数 → 一份判定。

    总拍 / 木拍 给 None（钟索引缺这一段）→ 分类「待判」，不拿相近的数凑。
    思考字节给 None（这一页没有思考页）→ 按不到线算，走真空壳（跟原 judge 一样）。
    """
    if 总拍 is None or 木拍 is None:
        return {"分类": "待判", "判据": "wait_clock", "总拍": None, "木拍": None,
                "二夏拍": None, "思考字节": 思考字节, "没长成": None,
                "原因": "钟索引没有这一段的账，先重建钟再判"}
    总拍, 木拍 = int(总拍), int(木拍)
    总拍线, 木拍线, 思考线 = int(总拍线), int(木拍线), int(思考线)
    base = {"总拍": 总拍, "木拍": 木拍, "二夏拍": 总拍 - 木拍,
            "思考字节": 思考字节, "没长成": False, "原因": ""}
    if 总拍 >= 总拍线 and 木拍 > 木拍线:
        return dict(base, 分类="真对话", 判据="real")
    base["没长成"] = True
    if 思考字节 is not None and int(思考字节) >= 思考线:
        return dict(base, 分类="测试壳", 判据="test_shell",
                    原因="没长成（总拍 %s 木拍 %s），思考 %d 字节 ≥ %d"
                         % (总拍, 木拍, int(思考字节), 思考线))
    if 思考字节 is None:
        原因 = "没长成（总拍 %s 木拍 %s），没有思考页" % (总拍, 木拍)
    else:
        原因 = ("没长成（总拍 %s 木拍 %s），思考 %d 字节 < %d"
                % (总拍, 木拍, int(思考字节), 思考线))
    return dict(base, 分类="真空壳", 判据="vacuous", 原因=原因)


# ---------------------------------------------------------------- 页

def _起止(页名):
    """页名 `19.17-20.30` → (起秒, 止秒)；认不出 → None（跟源件 page_span 同一条线）。"""
    m = _页名.match(str(页名 or ""))
    if not m:
        return None
    if int(m.group(1)) > 23 or int(m.group(3)) > 24:
        return None
    lo = int(m.group(1)) * 3600 + int(m.group(2)) * 60
    hi = int(m.group(3)) * 3600 + int(m.group(4)) * 60
    return (lo, hi)


# ---------------------------------------------------------------- 判定窗口（2026-11-23 收口）
#
# 原来窗口是从页名拆的分钟（`03.23-03.25` → 03:23:00–03:25:00），段表里那一段是到秒的
# （`03:23:41–03:26:43`），边界差那一下，拍就漏在窗外：11-06 那页实测总拍 0、木拍 0，
# 被当成「没有他开口」。
# 2026-11-23 19:20 收口（木木定「不许再靠天+1 外推」）：窗口统一问段表 `盖住(天)`——
# 跨三天五天的段也取段表里那对**绝对起止**（epoch 秒），`窗口来源` 写「段表」；
# 段表没有这一段才退回页名分钟，并在结果里写明「窗口来源＝页名（段表没有这一段）」。

_段表册 = None


def _段表():
    """按需装 `共用.册.段表`；装不上回 None（那就退回页名窗口，写明来源，不崩）。"""
    global _段表册
    if _段表册 is None:
        try:
            from 共用.册 import 段表
        except Exception:                                   # noqa: BLE001 缺件就退回页名窗口
            return None
        _段表册 = 段表
    return _段表册


def _时区(段=None):
    """段表用的时区（东八）；段表没装上也照东八算，不拿 UTC 冒充本机钟。"""
    return getattr(段, "TZ", None) or datetime.timezone(datetime.timedelta(hours=8))


def _时刻秒(毫, 段=None):
    """段表毫秒（epoch）→ 当天第几秒（只用来跟页名分钟对，不判日期）。"""
    if 毫 is None:
        return None
    try:
        t = datetime.datetime.fromtimestamp(int(毫) / 1000, _时区(段))
    except (TypeError, ValueError, OSError):
        return None
    return t.hour * 3600 + t.minute * 60 + t.second


def _时刻字(秒):
    """当天第几秒 → `03:23:41`。"""
    if 秒 is None:
        return ""
    秒 = int(秒)
    return "%02d:%02d:%02d" % (秒 // 3600, 秒 % 3600 // 60, 秒 % 60)


def _绝对字(秒, 段=None):
    """epoch 秒 → `2026-01-05 22:00:41`。"""
    try:
        return datetime.datetime.fromtimestamp(int(秒), _时区(段)).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


def _窗钟(秒, 段=None):
    """绝对 epoch 秒 → `03:23:41`（只取钟面）。"""
    try:
        return datetime.datetime.fromtimestamp(int(秒), _时区(段)).strftime("%H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


def _窗口字(起止, 段=None):
    """窗口 → `03:23:41-03:26:43`（同一天）；跨天写全 `2026-01-05 22:00:41-2026-01-08 03:00:02`。"""
    if not 起止:
        return ""
    起 = int(起止[0])
    起全 = _绝对字(起, 段)
    if 起止[1] is None:
        return 起全
    止 = int(起止[1])
    止全 = _绝对字(止, 段)
    if 起全[:10] == 止全[:10]:
        return "%s-%s" % (_窗钟(起, 段), _窗钟(止, 段))
    return "%s-%s" % (起全, 止全)


def _页名窗(天, 页名, 段=None):
    """页名分钟 → 绝对窗口 (起 epoch 秒, 止 epoch 秒)；认不出回 None。

    页名只有钟点，按它落的 `天` 这天折算；止比启小＝跨零点，止算到次日。
    """
    页起止 = _起止(页名)
    if not 页起止:
        return None
    try:
        底 = datetime.datetime.strptime(str(天 or ""), "%Y-%m-%d").replace(tzinfo=_时区(段))
    except (TypeError, ValueError):
        return None
    底秒 = int(底.timestamp())
    起 = 底秒 + int(页起止[0])
    止 = 底秒 + int(页起止[1])
    if 止 <= 起:
        止 += 86400
    return (起, 止)


def _选表行(天, 会话号, 页名, 行们, 段=None):
    """在段表 `盖住(天)` 的行里认这一页是哪一行：先按目录名，再按「壳＋起点分钟」。"""
    短 = str(会话号 or "").strip().lower()[:8]
    同 = [r for r in (行们 or []) if isinstance(r, dict)
          and r.get("起") is not None
          and (not 短 or str(r.get("壳") or "").strip().lower()[:8] == 短)]
    if not 同:
        return None
    for r in 同:                                            # 一、目录名一模一样：就是这一页
        if str(r.get("目录") or "") == str(页名):
            return r
    页起止 = _起止(页名)
    if not 页起止:
        return None
    lo = 页起止[0]
    近 = []                                                 # 二、段表起字分钟对得上，取止最接近的
    for r in 同:
        起秒 = _时刻秒(r.get("起"), 段)
        if 起秒 is None or 起秒 // 60 != lo // 60:
            continue
        差 = abs(起秒 - lo)
        止秒 = _时刻秒(r.get("止"), 段)
        if 止秒 is not None:
            差 += abs(止秒 - 页起止[1])
        近.append((差, r))
    近.sort(key=lambda x: x[0])
    return 近[0][1] if 近 else None


def 窗口(天, 会话号, 页名, 段=None, 页根=None):
    """这一页的判定窗口 → (起止, 来源)。

    `起止` 是**绝对**的 `(起 epoch 秒, 止 epoch 秒)`；止为 None＝这一段还开着。
    2026-11-23 收口（木木 19:20 定「不许再靠天+1 外推」）：统一问段表 `盖住(天)`——
    这一天被哪些段跨过，按段表里那对绝对起止取窗口，跨三天五天一样准；来源写「段表」。
    段表没有这一段才退回页名分钟，来源写明「页名（段表没有这一段）」；
    段表没有 `盖住`（老替身）时同样退回页名分钟，不崩。
    """
    页起止 = _起止(页名)
    if not 页起止:
        return None, "页名（认不出页名）"
    mod = 段 if 段 is not None else _段表()
    if mod is None or not 会话号:
        return _页名窗(天, 页名, mod), "页名（段表没有这一段）"
    行们 = []
    if callable(getattr(mod, "盖住", None)):
        try:
            try:
                行们 = mod.盖住(天, 页根=页根) or []
            except TypeError:
                行们 = mod.盖住(天) or []
        except Exception:                                   # noqa: BLE001 段表读不动就退回页名
            行们 = []
    选 = _选表行(天, 会话号, 页名, 行们, mod)
    if 选 is None or 选.get("起") is None:
        return _页名窗(天, 页名, mod), "页名（段表没有这一段）"
    起 = int(选["起"]) // 1000
    止 = None if 选.get("止") is None else int(选["止"]) // 1000
    return (起, 止), "段表"


def _首页集(大根):
    """全库一遍：每个会话按「日期+起点」最靠前那页 → {会话: (天, 页名)}。

    木木 2026-11-12 08:25 的规矩要这组数：同一个 session 里切出来的段一律不进空壳门，
    只有该会话的第一页才判空壳。单页判不出来（`判页` 只吃一页），所以由扫页的人先算好传进去；
    这里也不把 194 页读进 `判页`。会话号读不出的页进不来——那种页算「算不出首页」。
    """
    首 = {}
    根 = Path(大根)
    if not 根.is_dir():
        return {}
    for 天dir in sorted(根.iterdir(), key=lambda p: p.name):
        if not 天dir.is_dir():
            continue
        for p in sorted(天dir.iterdir(), key=lambda x: x.name):
            if not p.is_dir():
                continue
            try:
                页 = 读页(p)
            except (OSError, ValueError):
                continue
            会话 = 页.get("会话")
            if not 会话:
                continue
            span = 页.get("起止")
            键 = (str(页.get("天")), span[0] if span else 86400, str(页.get("页名")))
            if 会话 not in 首 or 键 < 首[会话][0]:
                首[会话] = (键, (页.get("天"), 页.get("页名")))
    return {k: v[1] for k, v in 首.items()}


def _是首页(首, 页):
    """这一页是不是它那个会话的第一页：True / False；会话号认不出 → None（算不出）。"""
    会话 = 页.get("会话")
    if not 会话:
        return None
    return 首.get(会话) == (页.get("天"), 页.get("页名"))


def _读会话(对话):
    """对话文件首行写着「… 会话 aef2fa70」；只读这一行，不读正文。"""
    if 对话 is None:
        return None
    try:
        with open(对话, encoding="utf-8", errors="replace") as fh:
            first = fh.readline(4096)
    except OSError:
        return None
    m = _会话.search(first)
    return m.group(1).lower() if m else None


def 读页(页目录):
    """一页的三份文件、会话号、钟面起止（只读，一个字节不改）。

    不是一页就抛 ValueError——别让人拿个空路径当空壳。
    """
    p = Path(页目录)
    if not p.is_dir():
        raise ValueError("这不是一页：%s" % p)
    份 = {}
    for f in sorted(p.glob("*.md")):
        for 类 in ("对话", "思考", "接力"):
            if f.name.endswith("-%s.md" % 类):
                份[类] = f
    思考 = 份.get("思考")
    return {
        "天": p.parent.name,
        "页名": p.name,
        "会话": _读会话(份.get("对话")),
        "思考字节": 思考.stat().st_size if 思考 else None,
        "起止": _起止(p.name),
        "文件": {k: (份[k].name if 份.get(k) else None) for k in ("对话", "思考", "接力")},
    }


# ---------------------------------------------------------------- 拍（借钟索引）

_本机钟 = datetime.timezone(datetime.timedelta(hours=8))


def _天底毫(天):
    """某天 00:00:00 的 epoch 毫秒（+08，跟钟索引同一个口径）；天认不出回 None。"""
    try:
        d = datetime.datetime.strptime(str(天), "%Y-%m-%d").replace(tzinfo=_本机钟)
    except (TypeError, ValueError):
        return None
    return int(d.timestamp() * 1000)


def _数一天_详情(天, 会话号, lo, hi, 钟, 根, 含尾=True):
    """一天那一截 → (拍或 None, 覆盖状态)。

    2026-12-02 外审第 1 条：不再拿「空表」猜意思。问钟索引的 `拍们_带覆盖`
    （毫秒、窗口 [起, 止)），只有状态是 `已覆盖零拍` / `已覆盖` 才敢用这份拍：
      · 已覆盖零拍 → ([], "已覆盖零拍")（这段账建过，确实 0 拍，可以往下判空壳）；
      · 部分覆盖 / 未建 / 读坏 / 未知 → (None, 那个状态)（判不了，不排除这一页）。
    老模块没有 `拍们_带覆盖` 时才退回旧口径（整天先探有没有账）。

    `含尾`：段表窗口的止是左闭右开，传 False，别把下一段的第一秒算进来；
    页名分钟窗口沿用老口径（止那一秒也算），传 True。
    """
    mod = 钟 if 钟 is not None else _钟()
    if mod is None or not 会话号:
        return (None, "未知")
    base = str(根 or 路径.根())
    底 = _天底毫(天)
    if 底 is None:
        return (None, "未知")
    try:
        起 = 底 + int(lo or 0) * 1000
        止 = None if hi is None else 底 + (int(hi) + (1 if 含尾 else 0)) * 1000
        带 = getattr(mod, "拍们_带覆盖", None)
        if 带 is not None:
            got = 带(base, 会话号, 起, 止)
            状态 = str((got or {}).get("状态") or "")
            if 状态 not in ("已覆盖零拍", "已覆盖"):
                return (None, 状态 or "未知")
            return ([((ms - 底) // 1000, w) for ms, w in (got.get("拍") or [])], 状态)
        # 老模块兜底：还是原来那套（整天先探，再数窗内）——只给没升级的盘用。
        if not mod.拍们(base, 会话号, 底, 底 + 86400000):
            return (None, "未知")
        return ([((ms - 底) // 1000, w)
                 for ms, w in mod.拍们(base, 会话号, 起, 止)], "已覆盖")
    except Exception:                                       # noqa: BLE001 读不动就判不了
        return (None, "读坏")


def _数一天(天, 会话号, lo, hi, 钟, 根):
    """一天那一截的拍：钟索引判不了这一段 → None（待判）。（薄壳，调用方照旧）"""
    return _数一天_详情(天, 会话号, lo, hi, 钟, 根)[0]


def _绝对拍_带状态(起, 止, 会话号, 钟, 根, 段=None, 止含=True):
    """绝对窗口 → (拍或 None, 覆盖状态)；任何一天判不了就整段 None，不拿半截冒充全部。

    2026-11-23 收口：窗口现在是段表的绝对起止，跨三天五天也能数——按天切开，逐天数。
    2026-12-02 外审第 1 条：全段确实零拍时回 []（不是 None）；部分覆盖 / 未建 /
    读坏 / 未知 一律回 (None, 那个状态)，让空壳不排除、扫虚段单列。
    `止含`：段表窗传 False（止左闭右开），页名窗传 True（老口径，止那一秒也算）。
    """
    tz = _时区(段)
    try:
        起日 = datetime.datetime.fromtimestamp(int(起), tz).date()
        止日 = 起日 if 止 is None else datetime.datetime.fromtimestamp(int(止), tz).date()
    except (TypeError, ValueError, OSError):
        return (None, "未知")
    各 = []
    d = 起日
    while d <= 止日:
        底 = int(datetime.datetime.combine(d, datetime.time()).replace(tzinfo=tz).timestamp())
        lo = max(0, int(起) - 底)
        hi = None if 止 is None else min(86399, int(止) - 底)
        if hi is None or hi >= lo:
            各.append((d.isoformat(), lo, hi))
        d += datetime.timedelta(days=1)
    if not 各:
        return (None, "未知")
    拍们 = []
    状态们 = []
    for 天字, lo, hi in 各:
        got, 状态 = _数一天_详情(天字, 会话号, lo, hi, 钟, 根, 含尾=止含)
        if got is None:
            return (None, 状态)
        拍们 += got
        状态们.append(状态)
    状态 = "已覆盖零拍" if not 拍们 else "已覆盖"
    if "已覆盖" in 状态们:
        状态 = "已覆盖"
    return (sorted(拍们, key=lambda t: t[0]), 状态)


def _绝对拍(起, 止, 会话号, 钟, 根, 段=None, 止含=True):
    """绝对窗口（epoch 秒）→ 拍列表；判不了回 None（薄壳，调用方照旧）。"""
    return _绝对拍_带状态(起, 止, 会话号, 钟, 根, 段, 止含)[0]


def 数拍(天, 会话号, 起秒=0, 止秒=None, 钟=None, 根=None, 页名=None, 段=None):
    """这一页在钟索引里的拍 → [(秒, '木'|'夏')]；索引给不出这一段 → None（待判）。

    窗口先问段表（`窗口()`，绝对起止）；给了 页名 而段表没有这一段，才退回页名分钟。
    钟 / 根 只在自测时传（指到临时盘）；平时问库，不自己拼路径。
    """
    if 页名:
        窗, 源 = 窗口(天, 会话号, 页名, 段=段, 页根=根)
        if 窗:
            return _绝对拍(窗[0], 窗[1], 会话号, 钟, 根, 段,
                          止含=(源 != "段表"))
    return _数一天(天, 会话号, 起秒, 止秒, 钟, 根)


# ---------------------------------------------------------------- 合起来

def 判一页(页目录, 总拍线=总拍线默认, 木拍线=木拍线默认, 思考线=思考线默认,
           钟=None, 根=None, 段=None, 页根=None):
    """一页 → 判定（带页名、天、会话、拍、窗口来源）。

    判定窗口先问段表（`窗口()`：段表里那对**绝对**起止，跨三天五天都对）；段表没有这一段
    才退回页名分钟，并在返回的「窗口来源」里写明（2026-11-23 19:11 木木点出：差一秒就拍漏在窗外；
    19:20 收口：窗口一律取段表绝对起止，不再按「邻天」拆）。
    """
    页 = 读页(页目录)
    起止, 来源 = 窗口(页["天"], 页["会话"], 页["页名"], 段=段, 页根=页根)
    拍 = None
    钟覆盖 = "未知"
    if 页["会话"] and 起止:
        拍, 钟覆盖 = _绝对拍_带状态(int(起止[0]), None if 起止[1] is None else int(起止[1]),
                                    页["会话"], 钟, 根, 段,
                                    止含=(来源 != "段表"))
    总拍 = None if 拍 is None else len(拍)
    木拍 = None if 拍 is None else sum(1 for _秒, 谁 in 拍 if 谁 == "木")
    out = 判(总拍, 木拍, 页["思考字节"], 总拍线, 木拍线, 思考线)
    out["天"] = 页["天"]
    out["页名"] = 页["页名"]
    out["会话"] = 页["会话"]
    out["起点"] = "%02d:%02d" % (页["起止"][0] // 3600, 页["起止"][0] % 3600 // 60) \
        if 页["起止"] else ""
    out["窗口"] = ([int(起止[0]), None if 起止[1] is None else int(起止[1])]
                   if 起止 else None)
    out["窗口来源"] = 来源
    out["起止"] = _窗口字(起止, 段)
    out["钟覆盖"] = 钟覆盖
    out["拍"] = 拍
    return out


def 判一天(天, 记忆=None, 总拍线=总拍线默认, 木拍线=木拍线默认, 思考线=思考线默认,
           钟=None, 根=None):
    """某一天下所有页逐页判，按页名起点排；那天没有页 → []。

    记忆 只在自测时传（指到临时目录）；平时问库。
    """
    大根 = Path(记忆) if 记忆 is not None else 路径.记忆()
    d = 大根 / str(天)
    if not d.is_dir():
        return []
    页们 = [x for x in d.iterdir() if x.is_dir()]
    页们.sort(key=lambda x: (_起止(x.name) or (86400, 86400)))
    return [判一页(x, 总拍线, 木拍线, 思考线, 钟=钟, 根=根,
                   页根=(大根 if 记忆 is not None else None)) for x in 页们]


# ==================================================================
# 新四步（木木 2026-11-14 08:36 定，顺序不许换）
#
#   ① 他开口了吗（归属.is_human 逐句判）→ 有：真对话，结束
#   ② 没有 → 可疑
#   ③ 可疑先问弯管：异常的时间轴断口 → 断口（留标记、不排除）
#   ④ 不是断口：思考页 >= 20000 字节 → 测试壳；否则 → 真空壳
#
# 断口一律借 共用.册.弯 的判据，不另写一套。
# ==================================================================

# 对话页里的消息头：`**[打] 木木 [10:31:00]**` / `**二夏 [10:31:20]**`。
# 老页没有 [打]/[说] 也认，kind 按 user 算（旧件里老页就是这么算他的）。
_开口头 = re.compile(
    r"^\*\*(?:\[(?P<标>[^\]]*)\]\s*)?(?P<谁>木木|二夏)\s*\[(?P<钟>[^\]]+)\]\*\*\s*$")

_弯册 = None


def _弯():
    """按需装 `共用.册.弯`；装不上回 None（判页就让这一步空着，不崩）。

    弯 在 import 时就会算路径（`路径.场地()` 那几个），跟着本模块一起 import
    就等于 import 时碰盘；所以跟 `_钟()` 一样按需装。
    """
    global _弯册
    if _弯册 is None:
        try:
            from 共用.册 import 弯
        except Exception:                                   # noqa: BLE001 缺件就让断口这步空着
            return None
        _弯册 = 弯
    return _弯册


def _对话件(页目录):
    """一页的对话件（`*-对话.md`）；没有回 None。只找文件名，不读正文。"""
    for f in sorted(Path(页目录).glob("*-对话.md")):
        return f
    return None


def _收(谁, 标, 钟, 正文, 出):
    """把攒好的一段消息收进 `出`：只有「他的话」才收，判据走 归属.is_human。"""
    if 谁 != "木木":
        return
    文 = "".join(正文).strip()
    if not 文:
        return
    kind = "dictation" if "说" in (标 or "") else "user"
    if 归属.is_human(kind, 文):
        出.append((钟, kind, 文))


def 读开口(页目录):
    """这一页里「他开口」的每一句：[(钟点, kind, 正文)]；只读，一个字节不改。

    kind 走 归属 的两类：默认 user（键盘打的），标了 [说] 的是 dictation（语音转的）。
    正文再交给 `归属.is_human` 判一遍——程序投的（[SWITCHMAN: / [程序] / 换壳注入块）、
    子代理回执都不算他的话。没有对话件、读不动、认不出消息头 → 空表。
    """
    路 = _对话件(页目录)
    if 路 is None:
        return []
    出, 谁, 钟, 标, 正文 = [], None, "", "", []
    try:
        with open(路, encoding="utf-8", errors="replace") as fh:
            for 行 in fh:
                m = _开口头.match(行.rstrip("\n"))
                if m:
                    _收(谁, 标, 钟, 正文, 出)
                    谁, 钟, 标 = m.group("谁"), m.group("钟"), m.group("标") or ""
                    正文 = []
                    continue
                if 谁 is not None:
                    正文.append(行)
    except OSError:
        return []
    _收(谁, 标, 钟, 正文, 出)
    return 出


def _段(起止):
    """(起秒, 止秒) → `22:30-01:00`；认不出回空串。"""
    if not 起止:
        return ""
    return "%02d:%02d-%02d:%02d" % (起止[0] // 3600, 起止[0] % 3600 // 60,
                                   起止[1] // 3600, 起止[1] % 3600 // 60)


def 问弯(天, 会话号, 段):
    """可疑页先问弯管：这一段是不是异常的时间轴断口。回 {"断口", "依据", "备注"}。

    判据不另写，全借 `共用.册.弯`：
      · `弯.判弯` —— 页键造不出 / 过夜段（钟索引量，>120 分钟）/ 跨零点长段（>40 分钟）；
      · `弯.measure_span` 的 breaks —— 段内相邻两拍隔超过 60 分钟（时间跳变）。
    钟索引读不到时按弯自己的 fail-open 口径（按钟面算）走，不拿「读不到钟」当断口。
    弯装不上/自己抛了：不判断口，把原因放进「备注」，让第四步的原因是完整的。
    """
    if not 段:
        return {"断口": True, "依据": "断口：页名里认不出起止，坐标不成立", "备注": ""}
    弯 = _弯()
    if 弯 is None:
        return {"断口": False, "依据": "", "备注": "弯管没装上，断口这一步没判"}
    try:
        判 = 弯.判弯(天, 会话号, 段)
    except Exception as e:                                  # noqa: BLE001 弯坏了不许把判页带崩
        return {"断口": False, "依据": "",
                "备注": "弯管判不了（%s），断口这一步没判" % type(e).__name__}
    if 判.get("弯"):
        return {"断口": True, "依据": "断口（弯管）：%s" % 判["弯"], "备注": ""}
    try:
        量 = 弯.measure_span(天, 会话号, 段)
    except Exception as e:                                  # noqa: BLE001 同上
        return {"断口": False, "依据": "",
                "备注": "弯管量不了（%s），时间跳变没判" % type(e).__name__}
    if 量.get("breaks"):
        return {"断口": True,
                "依据": ("断口（时间跳变）：%s 里最长一截 %d 分钟，中间断了 %d 次"
                         % (段, int(量.get("minutes") or 0), int(量["breaks"]))),
                "备注": ""}
    return {"断口": False, "依据": "", "备注": ""}


def 判页(页目录, 思考线=思考线默认, 钟=None, 根=None, 是首页=None, 段=None):
    """新四步判一页 → 判定（分类 / 判据 / 原因 / 依据 / 拍与思考页字节）。

    进门前先过一道闸（木木 2026-11-12 08:25 定的）：只有该会话的第一页才判空壳。
    是首页 由扫页的人用页表算好传进来（`_首页集`）：
      · True  → 照下面四步判；
      · False → 同一 session 里切出来的延续段，一律归「真对话」、判据 continuation，
                原因写明这条规矩——不新造分类名，就按「这段对话的延续」处理；
      · None  → 没给页表，老人行为照旧，并在返回值里写明「没给页表、判不了是不是首页」。

    四步（是首页=True 时）：
    ① 他开口 → 真对话（读到一句就结束，不等数拍）；
    ② 没有 → 可疑；
    ③ 可疑先问 弯：断口 → 「断口」，只留标记、不排除；
    ④ 不是断口：思考页 >= 思考线 → 测试壳，否则真空壳。
    数拍照旧借 判一页()，只当第四步的依据（总拍/木拍/拍），不参与前三步。
    不是一页照样抛 ValueError（借 判一页 的那条线）。
    """
    旧 = 判一页(页目录, 思考线=思考线, 钟=钟, 根=根, 段=段)
    out = {k: 旧.get(k) for k in ("天", "页名", "起点", "会话", "思考字节",
                                 "总拍", "木拍", "二夏拍", "拍", "钟覆盖",
                                 "窗口", "窗口来源", "起止")}
    out["是首页"] = 是首页
    out["首页说明"] = "" if 是首页 is not None else "没给页表、判不了是不是首页"
    if 是首页 is False:
        out["开口"] = None
        out["依据"] = ""
        out.update(分类="真对话", 判据="continuation",
                   原因=("同一 session 里切出来的段（按 日期+起点 排，不是该会话第一页）："
                         "木木 2026-11-12 08:25 定的规矩，老会话的段不管拍多拍少一律不进空壳门，"
                         "按这段对话的延续处理"))
        return out
    # 2026-12-01 全审第 28 步第 1 条：没有对话件的时候，「他没开口」和「这一页读不出」
    # 是两回事。以前一律往下走、最后落成真空壳，等于把一张读坏的页当空壳排除掉。
    # 现在读不出就不判空壳，归「可疑」——_写一天 不收这一类，下游照旧看得见这一页。
    if _对话件(页目录) is None:
        out.update(分类="可疑", 判据="no_convo",
                   原因="可疑：这一页没有 -对话.md，读不出他开没开口——不判空壳、不排除")
        return out
    开 = 读开口(页目录)
    out["开口"] = len(开)
    out["依据"] = ""
    if 开:
        out.update(分类="真对话", 判据="human",
                   原因="他开口 %d 句（首句 %s）：不是空壳" % (len(开), 开[0][0]))
        return out
    # 弯管只要钟面（分钟窗口），一律取页名那对分钟——段表的绝对起止不参与弯的判。
    问 = 问弯(旧.get("天"), 旧.get("会话"), _段(_起止(旧.get("页名"))))
    if 问["断口"]:
        out.update(分类="断口", 判据="break", 原因=问["依据"])
        return out
    out["依据"] = 问["备注"]
    # 2026-12-01 全审第 28 步第 1 条：断口这一步没判成（弯管没装上／判不了／量不了）时，
    # 「不是断口」只是没判，不是判过了。以前照样往第四步走、落成真空壳；现在归「可疑」，
    # 没有凭据就不排除。
    if 问["备注"]:
        out.update(分类="可疑", 判据="no_bend_judgement",
                   原因="可疑：断口这一步没判成（%s）——没有凭据说它是空壳，先不排除" % 问["备注"])
        return out
    # 2026-12-02 外审第 1 条：钟索引判不了这一段（部分覆盖 / 未建 / 读坏 / 未知）时，
    # 「0 拍」不是「确实零拍」。不许再往下落成真空壳/测试壳排除掉，归「可疑」单列。
    if 旧.get("总拍") is None:
        out.update(分类="可疑", 判据="no_clock",
                   原因=("可疑：钟索引判不了这一段（覆盖状态 %s）——"
                         "0 拍不能当零拍，不判空壳、不排除" % (旧.get("钟覆盖") or "未知")))
        return out
    思考 = 旧.get("思考字节")
    总, 木 = 旧.get("总拍"), 旧.get("木拍")
    if 总 is None:
        拍话 = "钟索引没有这一段的账"
    elif int(总) > 0:
        拍话 = "有拍（总拍 %s、木拍 %s），没他开口" % (总, 木)
    else:
        拍话 = "没有拍，也没他开口"
    if 思考 is not None and int(思考) >= int(思考线):
        out.update(分类="测试壳", 判据="test_shell",
                   原因=("测试壳（思考 %d 字节 >= %d）：%s、不是断口；"
                         "不进主轴、不算一拍、不进常规检索"
                         % (int(思考), int(思考线), 拍话)))
    elif 思考 is None:
        out.update(分类="真空壳", 判据="vacuous",
                   原因="真空壳：%s、不是断口、这一页没有思考页" % 拍话)
    else:
        out.update(分类="真空壳", 判据="vacuous",
                   原因=("真空壳：%s、不是断口，思考 %d 字节 < %d"
                         % (拍话, int(思考), int(思考线))))
    return out


# ---------------------------------------------------------------- 按天写账

def _今天(现在=None):
    """本机钟的今天（YYYY-MM-DD）。自测可传 现在（datetime 或日期串）。"""
    if 现在 is None:
        return datetime.date.today().isoformat()
    if isinstance(现在, datetime.datetime):
        return 现在.date().isoformat()
    return str(现在)


def _钟面(现在=None):
    """写进账里的时间戳（YYYY-MM-DD HH:MM:SS）。"""
    t = 现在 if isinstance(现在, datetime.datetime) else datetime.datetime.now()
    return t.strftime("%Y-%m-%d %H:%M:%S")


def _扫一天(天, 记忆=None, 思考线=思考线默认, 钟=None, 根=None, 段=None):
    """某一天下所有页按新四步逐页判，按起点排；那天没有页 → []。

    这道闸（只有该会话第一页才判空壳）也带上：只看当天算不出首页，所以先翻全库
    （`_首页集`）找该会话最早那页，再逐页把 是首页 传给 判页。
    段 只在自测时传（段表替身）；平时走 `_段表()`。
    """
    大根 = Path(记忆) if 记忆 is not None else 路径.记忆()
    d = 大根 / str(天)
    if not d.is_dir():
        # 2026-12-01 全审第 28 步：页目录不在 ≠ 这天 0 页。原来这里回 []，按天写账就把这一天
        # 旧的排除记录整批删掉，旧的空壳页于是重新回流到下游。现在回 None（判不了），
        # 由 按天写账 当场说清、一个字节都不写。
        return None
    页们 = [x for x in d.iterdir() if x.is_dir()]
    页们.sort(key=lambda x: (_起止(x.name) or (86400, 86400)))
    首 = _首页集(大根)
    出 = []
    for x in 页们:
        try:
            页 = 读页(x)
        except (OSError, ValueError):
            页 = {}
        出.append(判页(x, 思考线, 钟=钟, 根=根, 是首页=_是首页(首, 页), 段=段))
    return 出


def _一条(结果):
    """一页判定 → 账上的一条。字段照现有 schema，不新发明一套。

    `起止`／`窗口来源` 是 2026-11-23 新加的：起止写判定窗口那对到秒的时间，
    窗口来源写明这对时间是从段表取的还是退回页名分钟的。老字段一个不改。
    """
    return {"日期": 结果.get("天") or "", "页名": 结果.get("页名") or "",
            "起点": 结果.get("起点") or "", "起止": 结果.get("起止") or "",
            "窗口来源": 结果.get("窗口来源") or "",
            "分类": 结果.get("分类") or "",
            "judge": 结果.get("判据") or "", "后续": "—",
            "原因": 结果.get("原因") or ""}


def _读账(路):
    """读排除账：还没建 → {}；读不动 → 抛 ValueError（不许拿空账盖掉真账）。"""
    p = Path(路)
    if not p.is_file():
        return {}
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise ValueError("空壳排除账读不动（%s）：%s" % (p, e))
    # 2026-12-01 全审第 28 步第 5 条：顶层不是对象＝账本身坏了，不是「还没建账」。
    # 以前回 {} 当成空账，接着按空账重造，整份排除记录被无声抹掉。
    if not isinstance(data, dict):
        raise ValueError("空壳排除账形状不对（要一个 JSON 对象）：%s（顶层是 %s）"
                         % (p, type(data).__name__))
    return data


_口径 = ("进主轴=否 的页：测试壳（思考页字节 >= 20000）与真空壳（没有他开口、不是断口、"
         "思考不到线）——不挂名、不进主轴、不算一拍、不进常规检索。断口（页键造不出 / "
         "过夜段 / 跨零点长段 / 段内时间跳变）只留标记、不排除。原文一个字不动；"
         "只有木木问起某一天时才去翻原文。判据顺序：他开口 → 可疑 → 问弯 → 思考页"
         "（木木 2026-11-14 08:36 定）。只有该会话的第一页才判空壳；同一 session 里切出来的段"
         "（按 日期+起点 排，不是第一页）一律不进这道门，按这段对话的延续处理（木木 2026-11-12 08:25）。"
         "判定窗口的起止按段表（`共用\\册\\段表.py` 的对外读口）那一段到秒的起止取，"
         "段表没有这一段才退回页名的分钟窗口、并在「窗口来源」写明"
         "（2026-11-23 19:11 木木点出：边界差那一秒，拍就漏在窗外）。")


def _合账(账, 天, 结果, 现在):
    """把这一天的判定并进账（只在内存里拼），回 (new, 统计)。

    页：只收测试壳/真空壳（进主轴=否）；断口另立一栏，只留标记、不进「页」，
    读账的 册\\空壳册 照旧只看「页」，断口不会被误挡在主轴外面。
    """
    旧页 = {(str(x.get("日期") or ""), str(x.get("页名") or "")): x
            for x in (账.get("页") or []) if isinstance(x, dict)}
    旧断 = {(str(x.get("日期") or ""), str(x.get("页名") or "")): x
            for x in (账.get("断口") or []) if isinstance(x, dict)}

    def 并旧(条, 旧表):
        """同一天同一页重判：新口径字段覆盖，老的附加字段（如手工补的「备注」）留着。"""
        老 = 旧表.get((str(条.get("日期") or ""), str(条.get("页名") or "")))
        if 老:
            for k, v in 老.items():
                if k not in 条 and v not in (None, ""):
                    条[k] = v
        return 条

    页 = [x for x in (账.get("页") or [])
          if isinstance(x, dict) and str(x.get("日期")) != str(天)]
    断 = [x for x in (账.get("断口") or [])
          if isinstance(x, dict) and str(x.get("日期")) != str(天)]
    for r in 结果:
        if r.get("分类") in ("测试壳", "真空壳"):
            页.append(并旧(_一条(r), 旧页))
        elif r.get("分类") == "断口":
            断.append(并旧(_一条(r), 旧断))
    页.sort(key=lambda x: (str(x.get("日期") or ""), str(x.get("起点") or "")))
    断.sort(key=lambda x: (str(x.get("日期") or ""), str(x.get("起点") or "")))
    统计 = {"天": str(天), "池": len(结果), "账上页": len(页), "账上断口": len(断)}
    for 类 in ("真对话", "断口", "测试壳", "真空壳", "可疑"):
        统计[类] = sum(1 for r in 结果 if r.get("分类") == 类)
    new = dict(账)
    new.update({"schema": int(账.get("schema") or 1), "生成时间": _钟面(现在),
                "口径": _口径,
                "谁写": ("模块\\空壳（v3\\run\\模块\\空壳\\__init__.py 的 按天写账）；"
                         "谁读：册\\空壳册（写轴落字前、入库收语料前）"),
                "记账日期": _今天(现在), "计数": len(页),
                "统计": 统计, "页": 页, "断口": 断})
    return new, 统计


def _写一天(天, 结果, 账路=None, 现在=None):
    """把这一天的判定并进排除账（别的天原样留着），回统计 dict。

    2026-12-03 全审第 28 步：读-改-写全程原来无锁，两个写手各读一份旧账、先后换名，
    后写的把先写的整份盖掉。仓里现成的锁只有 压力板 那把 O_EXCL 单人锁，不是读写锁；
    这里不另造一套，改成：唯一临时名 + 写前重读比对字节，变了就整个重来一次，
    再变就抛——宁可让人看见冲突，也不静默盖掉别人的账。
    """
    p = Path(账路 or 路径.空壳排除())
    p.parent.mkdir(parents=True, exist_ok=True)
    for 试 in (1, 2):
        # 字节和解析尽量取同一刻；写前再拿一次字节比，变了就是中间有别的写手。
        原 = p.read_bytes() if p.is_file() else None
        账 = _读账(p)
        new, 统计 = _合账(账, 天, 结果, 现在)
        # 2026-12-01 全审第 28 步第 5 条：临时文件名原来固定，两个按天写账同时跑会写到
        # 同一个临时文件，换名后留下半份账。现在每次开一个唯一临时文件，换名仍是原子的。
        fd, tmp = tempfile.mkstemp(prefix=".空壳排除-", suffix=".tmp", dir=str(p.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(new, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            现 = p.read_bytes() if p.is_file() else None
            if 现 != 原:
                # 读完之后有人写过：这次的 new 是照旧账拼的，不能盖上去。丢掉重来。
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                if 试 == 1:
                    continue
                raise ValueError("空壳排除账在读完之后又被别人改了（%s）："
                                 "重试一次仍冲突，这次不写，请重跑。" % p)
            os.replace(tmp, p)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return 统计


def 按天写账(天=None, 现在=None, 记忆=None, 账路=None, 思考线=思考线默认, 钟=None, 根=None,
             段=None):
    """把这一天的页按新四步重判一遍，写回空壳排除账；一天只写一次。

    返回一行话：这天写了几页、四类各几页、账上池里几页。
    今天已经写过（账里「记账日期」== 今天）→ 回 ""，一个字节都不写——那行会顶在
    每轮的到点输出里，不能每次到点都念一句。
    账读不动 → 回那一句「读不动」，绝不拿空账盖掉真账。
    算不出某页是不是首页（会话号读不出、翻遍全库也找不到该会话）→ 不判、不写账，
    回一句带「退 1」的明说，不许默默当首页放行。
    """
    今天 = _今天(现在)
    天 = str(天 or 今天)
    路 = Path(账路 or 路径.空壳排除())
    try:
        账 = _读账(路)
    except ValueError as e:
        return str(e)
    # 2026-12-01 全审第 28 步第 4 条：去重以前只看「记账日期是不是今天」，于是今天写过
    # 任何一天之后，再指定另一个目标天（补写昨天）也会被当成「今天写过了」跳过。
    # 现在还要看账里记的是不是同一个目标天。
    if (str(账.get("记账日期") or "") == 今天
            and str((账.get("统计") or {}).get("天") or "") == 天):
        return ""
    结果 = _扫一天(天, 记忆=记忆, 思考线=思考线, 钟=钟, 根=根, 段=段)
    if 结果 is None:
        # 页目录不在：判不了这一天，绝不当「0 页」把旧账删掉。
        return ("按天写账 %s：这一天的页目录不在（%s），不是「这天 0 页」——没判，账一个字节没动"
                % (天, (Path(记忆) if 记忆 is not None else 路径.记忆()) / str(天)))
    算不出 = [r.get("页名") or "" for r in 结果 if r.get("是首页") is None]
    if 算不出:
        return ("按天写账 %s 算不出首页（退 1）：%d 页认不出会话号（%s），"
                "翻遍全库也定不了哪页是首页——今天不判、账不写"
                % (天, len(算不出), "、".join(算不出[:5])))
    统计 = _写一天(天, 结果, 账路=路, 现在=现在)
    return ("按天写账 %s：这天 %d 页——真对话 %d、断口 %d、测试壳 %d、真空壳 %d%s；"
            "账上池里 %d 页（其中断口 %d 页）"
            % (天, 统计["池"], 统计["真对话"], 统计["断口"], 统计["测试壳"],
               统计["真空壳"],
               ("、可疑 %d（没判成，不排除）" % 统计["可疑"]) if 统计.get("可疑") else "",
               统计["账上页"], 统计["账上断口"]))


# ---------------------------------------------------------------- 出报告

# 账上的「原因」是现成的一句话；思考字节只从这句话里取，不另翻页、不重判。
_思考数 = re.compile(r"思考\s*(\d+)\s*(?:字节|B)")


def _格(v):
    """md 表格里的一个格子：空 → —，竖线转义，换行压成空格。"""
    if v is None or v == "":
        return "—"
    return str(v).replace("|", "\\|").replace("\n", " ")


def _思考字节(条):
    """从一条账的「原因」里取思考页字节数；取不到回 None（没有思考页或老账没记）。"""
    m = _思考数.search(str(条.get("原因") or ""))
    return int(m.group(1)) if m else None


def 出报告(排除, 日子=""):
    """账 → 一页 md（纯函数：只拼字符串，不 print、不写盘、不改账）。

    排除 是 `_读账()` 读出来的那份 dict；日子 给了就只列那一天，不给就列全账。
    只做分类和数：账上几页、测试壳几页、真空壳几页、逐页一行（页名、分类、
    理由里的思考字节、判据、原话理由）；断口另算，它不是空壳、不进「页」的行数。
    """
    if not isinstance(排除, dict):
        raise ValueError("空壳排除账不是一份 dict：%r" % (type(排除).__name__,))
    日 = str(日子 or "")
    页 = [x for x in (排除.get("页") or []) if isinstance(x, dict)]
    断 = [x for x in (排除.get("断口") or []) if isinstance(x, dict)]
    if 日:
        页 = [x for x in 页 if str(x.get("日期") or "") == 日]
        断 = [x for x in 断 if str(x.get("日期") or "") == 日]
    页.sort(key=lambda x: (str(x.get("日期") or ""), str(x.get("起点") or ""),
                          str(x.get("页名") or "")))
    数 = {}
    for x in 页:
        类 = str(x.get("分类") or "")
        数[类] = 数.get(类, 0) + 1
    测试 = 数.get("测试壳", 0)
    真空 = 数.get("真空壳", 0)
    别 = sum(n for 类, n in 数.items() if 类 not in ("测试壳", "真空壳"))

    out = ["# 空壳报告（%s）" % (日 or "全账"), ""]
    out.append("只读 `空壳排除.json`；判据一个字没有动，这份只把账上的分类和数抄成一页。")
    out.append("")
    out.append("%s共 %d 页：测试壳 %d 页、真空壳 %d 页。"
               % ("这天" if 日 else "账上", len(页), 测试, 真空))
    if 别:
        out.append("")
        out.append("另外 %d 页的分类不在空壳两类里，账上照原样列着，没改。" % 别)
    if 断:
        out.append("")
        out.append("另有断口 %d 页：只留标记、不排除，不算在上面这 %d 页里。"
                   % (len(断), len(页)))
    out.append("")
    if 页:
        out.append("| 日期 | 页名 | 分类 | 思考 B | 判据 | 理由 |")
        out.append("|---|---|---|---:|---|---|")
        for x in 页:
            b = _思考字节(x)
            out.append("| %s | %s | %s | %s | %s | %s |" % (
                _格(x.get("日期")), _格(x.get("页名")), _格(x.get("分类")),
                "—" if b is None else b, _格(x.get("judge")), _格(x.get("原因"))))
    else:
        out.append("（这一天没有空壳页。）" if 日 else "（账上一页都没有。）")
    out.append("")
    out.append("这份只管分类和数，玻璃那笔按 WB 2026-11-16 回执押后。")
    return "\n".join(out) + "\n"
