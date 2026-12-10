# coding: utf-8
"""注入：新壳进门时装配注入块——只 return，不 print、不 sys.exit、不起子进程、不落盘。

# DECISION: 做成模块（装配完交回，说话归主程序） | when: 2026-11-12 | cause: 木木定的树——模块一个能力一间，别跟 main 并排

源件是 `.dsh-switchman\\v3\\inject.py`（老版一边 print 一边 sys.exit）。搬过来只改四件事：
  一、打印改成往一块缓冲里追加，最后整块交回——本文件没有一个 print；
  二、sys.exit 改成抛 ValueError / FileNotFoundError，消息里写清该给什么；
  三、摘掉「顺手落盘」和「顺手起进程」的间接调用：抽片不再在这里跑，日审那一行不归这里
      （见返回里 料["不做"]）；
  四、路径不再自己算：记忆柜问 共用.调("记忆")，今天问 共用.调("现在", "day")。

对外只有一个主函数：
  组块(问="", 预算=1500, 记忆=None, 接力片=None, 接力键="", 今天=None, 备料=None)
      -> {"块": str, "料": dict}

  问      要接着办的事（一句话）。空串就按源件的顺序去找：接力片里的「接手怎么做」→
          施工进度.md 的「**下一步**」→ 现场.md 最后一条流水 → 片标题里的「下一步」；
          全找不到抛 ValueError（源件在这里 sys.exit）。
  预算    注入块的目标字数，int；小过 200 按 200 算（跟源件 max(200, ...) 一个口径）。
  记忆    记忆柜目录；不给就问 共用.调("记忆")。
  接力片  [(标题, 正文)]。不给就懒加载 relay.latest() 读最新一片，读不到退回 记忆\\接力.md；
          给 [] 表示「当它没有片」，只读累积的 接力.md（测试走这条）。
  接力键  片键（2026-11-12|页号|起止），只用来判「这一片是不是今天的」。
  今天    "2026-11-12"；不给就问 共用.调("现在", "day")。
  备料    dict，换掉真件用的，认这几个键（不给的键一律用懒加载的真件）：
            分词(text)->list
            打分(qv, tf, dl, idf, avgdl, miss)->float
            过闸(问)->bool                         问句闸：这句像不像在问记忆
            检索(问, 条数)->dict                   {segs, events, note, lines, route, err}
            段索引()->dict                         {锚: {sid, time, text, kind}}
            索引备注()->dict | None                {"match": True/False, "why": "..."}

返回的 料（中文键，全是这一块用了什么）：
  "问"       最终定下的问题
  "预算"     生效预算（可能是被抬到 200 的那个）
  "字"       块的实际长度
  "记账字"   源件口径的预算账（每加一段算 len+1，供对账用）
  "超预算"   bool
  "记忆"     用的是哪个记忆柜
  "接力源"   "片" / "累积 接力.md" / "没有接力"
  "片键"     判「今天这一片」用的键
  "小节"     [{"来源", "标题", "字"}]
  "段"       [{"锚", "属主", "层", "日", "事", "标题", "字"}]（层 = 今天/更早/标准记忆/兜底）
  "事"       [{"属主", "编号", "标题"}]
  "检索"     "ok" / "挂了：<原因>"
  "索引备注" 索引跟切词对不上时的人话（空 = 一致或不知道）
  "缺"       [缺了哪样料]
  "软失败"   [坏了但没把块搞崩的事]
  "不做"     [本模块明确不干、由主程序另调的事]
  "兜底"     bool（走了兜底那一段）

出错只抛两种：
  - 参数错（问/预算/记忆/接力片/今天/备料）        -> ValueError
  - 记忆柜不在                                   -> FileNotFoundError
"""
# 2026-11-13 尺三：ImportError 兜底删了——经 main 拉起时 run 已在 sys.path，兜底根本执行不到。
import 共用

import datetime
import math
import os
import re
import sys
from collections import Counter

# 临时依赖：hybrid 已经是册里的 找相关（工地根那份只剩一行转导壳），直接按名字拿；
# relay 还没搬、仍住在工地根上，按文件路径装（见 _接力件）。
# 不再把「工地」插进 sys.path——木木 2026-11-14 01:01：入口以外 insert 一律 0 处。
# 要数据路径别学这里——一律问 共用.调。
from 共用.册 import 切词, 存储, 找相关, 回话  # 切词、存储、找相关已进册，按名字拿

_节头 = "## "
_预算下限 = 200
_每源字上限 = 200        # 常设/接力每个来源最多一节、正文 200 字（木木 2026-11-02 说首条消息太长）
_分数门槛 = 0.5          # 0.4 几乎谁都放行；0.5 刚过 33 节规则池的中位数（2026-11-05 词级复核）
_段数上限 = 4
_段字下限 = 150
_段字上限 = 260
_兜底线 = 300            # 自动取料没匹配上（用字少于这个数）就退「最新交接原文」
_现场尾节 = 30           # 现场是流水账，只认最后三十节
_标准记忆 = {"ac000001": "常设", "ac000003": "规则", "ac000004": "二夏记忆", "ac000005": "抽屉"}
_种类权 = {"压缩摘要": 1.25, "事实": 1.2, "二夏": 1.0, "报错": 0.9, "木木": 0.85, "子代理": 0.95}
_备料键 = ("分词", "打分", "过闸", "检索", "段索引", "索引备注")


class _块:
    """注入块缓冲：每加一段就按源件口径记账（len + 1，行尾也算字）；预算到了就截/丢。"""

    __slots__ = ("行", "用字", "预算", "截过", "丢过")

    def __init__(self, 预算):
        self.行 = []
        self.用字 = 0
        self.预算 = 预算
        self.截过 = 0
        self.丢过 = 0

    def 加(self, 文字, 记账=True):
        """追加一段；回 True 表示这段真进了块（False = 预算不够，整段丢了）。

        记账=False 给源件里那些「打了但不入预算账」的行（小标题、事清单）。
        """
        文字 = str(文字)
        if not 记账:
            self.行.append(文字)
            return True
        余 = self.预算 - self.用字
        if 余 <= 1:
            self.丢过 += 1
            return False
        if len(文字) + 1 > 余:
            尾 = "…（截断）"
            # 留出末尾那个「行尾 +1」的账，截完仍在预算内。
            if len(尾) + 1 <= 余:
                文字 = 文字[:余 - len(尾) - 1] + 尾
            else:
                文字 = 文字[:余 - 1]
            self.截过 += 1
        self.行.append(文字)
        self.用字 += len(文字) + 1
        return True

    def 文(self):
        return "\n".join(self.行)


def _文本(值, 名):
    """把参数收成干净字符串；给错类型就报人话，别让人猜。"""
    if isinstance(值, str):
        return 值.strip()
    if isinstance(值, os.PathLike):
        return os.fspath(值).strip()
    raise ValueError("%s 得是字符串或路径，你给的是 %r" % (名, 值))


def _读(路):
    """读完一份文本；不在、读不动都给空串（缺料不是错，缺了记事）。"""
    try:
        with open(路, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _小节(路, 尾=None):
    """一份 .md 按「## 」切小节，返回 [(标题, 正文)]；文件不在给 []。"""
    if not os.path.isfile(路):
        return []
    出, 题, 缓 = [], "", []
    for 行 in _读(路).splitlines():
        if 行.startswith(_节头):
            if 题:
                出.append((题, "\n".join(缓).strip()))
            题, 缓 = 行[len(_节头):].strip(), []
        elif 题:
            缓.append(行)
    if 题:
        出.append((题, "\n".join(缓).strip()))
    if 尾:
        出 = 出[-尾:]
    return 出


def _压行(文字, 上限):
    """压成一行并在句子边界截断：直接切常把半句话留在首条消息里。"""
    s = re.sub(r"\s+", " ", str(文字 or ""))
    if len(s) <= 上限:
        return s
    cut = s[:上限]
    for sep in ("。", "；", "！", "？"):
        i = cut.rfind(sep)
        if i >= 上限 * 0.5:
            return cut[: i + 1]
    return cut.rstrip() + "…"


def _压段(文字, 上限):
    """历史段的裁剪：优先句子边界，但不低于 min(150, 上限)；硬切时别腰斩锚点。

    跟 _压行 的差别是「下限」——历史段掉到一百字上下就没法当例子用了。
    """
    s = re.sub(r"\s+", " ", str(文字 or ""))
    上限 = max(20, min(_段字上限, int(上限)))
    底 = min(_段字下限, 上限)
    if len(s) <= 上限:
        return s
    cut = s[:上限]
    best = -1
    for sep in ("。", "；", "！", "？"):
        i = cut.rfind(sep)
        if i > best:
            best = i
    if best + 1 >= 底:
        return cut[: best + 1]
    soft = max(cut.rfind(" "), cut.rfind("/"))
    if soft + 1 >= 底:
        return cut[: soft + 1].rstrip() + "…"
    return cut[: 上限 - 1].rstrip() + "…"


def _整数(值):
    """宽容取整：hybrid 的 events 给「3条」这类串时取其中第一个整数，取不到算 0。"""
    m = re.search(r"-?\d+", str(值 if 值 is not None else ""))
    return int(m.group()) if m else 0


def _标记(文本, 名字, 要星=True):
    """取一行「名字：……」——要星=True 认 **名字**（基调和下一步是加粗写的），
    要星=False 认裸名字（接力的「接手怎么做：」没加粗）。取到去掉前缀星号，取不到给空串。"""
    图 = (r"\*\*%s\*\*" % re.escape(名字)) if 要星 else re.escape(名字)
    m = re.search(图 + r"[:：]\s*(.+)", 文本 or "")
    if not m:
        return ""
    return re.sub(r"^[-*\s]+", "", m.group(1)).replace("**", "").strip()


def _收备料(备料):
    """调用方给的 备料 -> 只认那六个键的 dict；键写错、值不是函数都当场报。"""
    if 备料 is None:
        return {}
    if not isinstance(备料, dict):
        raise ValueError("备料 得是 dict（认 %s），你给的是 %r" % ("、".join(_备料键), type(备料).__name__))
    出 = {}
    for k, v in 备料.items():
        if k not in _备料键:
            raise ValueError("备料 里不认识的键 %r；只认 %s" % (k, "、".join(_备料键)))
        if v is not None and not callable(v):
            raise ValueError("备料[%r] 得是函数（或者不给）" % (k,))
        if v is not None:
            出[k] = v
    return 出


def _分词(备料):
    return 备料.get("分词") or 切词.terms


def _打分(备料):
    return 备料.get("打分") or 切词.bm25


def _过闸(备料, 问, 软失败):
    """问句闸：这句像不像在问记忆。算不出来就放行（源件也是这个兜底）。"""
    f = 备料.get("过闸")
    if f:
        try:
            return bool(f(问))
        except Exception as e:  # noqa: BLE001
            软失败.append("问句闸算不出来，按「像在问记忆」放行（%s）" % type(e).__name__)
            return True
    try:
        n, df = 存储.vocab()
        return 切词.query_plan(问, df, n)["err"] is None
    except (Exception, SystemExit) as e:  # 子件里 sys.exit 是 SystemExit，不是 Exception
        软失败.append("问句闸跳过（%s），按「像在问记忆」放行" % type(e).__name__)
        return True


def _检索(备料, 问, 条数, 软失败):
    """历史材料检索。挂了不抛，返回带 err 的 dict，让块里留一句实话。"""
    f = 备料.get("检索")
    try:
        res = f(问, 条数) if f else 找相关.search(问, k=条数)
    except (Exception, SystemExit) as e:
        坏 = "%s: %s" % (type(e).__name__, str(e)[:120])
        软失败.append("历史检索挂了（%s）" % 坏)
        return {"err": 坏, "segs": [], "events": []}
    if not isinstance(res, dict):
        软失败.append("历史检索回来的不是 dict（%r）" % type(res).__name__)
        return {"err": "检索回来的不是 dict", "segs": [], "events": []}
    return res


def _段索引(备料, 软失败):
    """段表（锚 -> 元数据）。读不出来只少「按段取正文」，按空表走。"""
    f = 备料.get("段索引")
    try:
        got = f() if f else 切词.parse_segments()
        return dict(got or {})
    except (Exception, SystemExit) as e:
        软失败.append("段索引读不出来（%s）" % type(e).__name__)
        return {}


def _索引备注(备料, 软失败):
    """索引跟现在的切词对不上的话。不知道就 None，不冒充一致。"""
    f = 备料.get("索引备注")
    try:
        return f() if f else 存储.index_note()
    except (Exception, SystemExit):
        软失败.append("索引版本读不出来，这一块不报")
        return None


def _问(问):
    if 问 is None:
        return ""
    if not isinstance(问, str):
        raise ValueError("问 得是一句话（字符串），你给的是 %r" % type(问).__name__)
    return 问.strip()


def _预算(预算):
    if isinstance(预算, bool) or not isinstance(预算, int):
        try:
            if not isinstance(预算, str):
                raise TypeError
            预算 = int(预算.strip())
        except (TypeError, ValueError):
            raise ValueError(
                "预算 得是整数（注入块目标字数，像 1500），你给的是 %r" % (预算,)
            ) from None
    return max(_预算下限, int(预算))


def _今天(今天):
    if 今天 is None:
        return str(共用.调("现在", "day"))
    s = _文本(今天, "今天")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if not m:
        raise ValueError("今天 得写成 2026-11-12 这样，你给的是 %r" % (今天,))
    try:
        datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise ValueError("今天不存在：%s；给一个真日期，像 2026-11-12" % s) from None
    return s


def _记忆(记忆):
    """记忆柜目录：不给就问库；给了就必须是个在的目录。"""
    if 记忆 is None:
        return os.fspath(共用.调("记忆"))
    路 = _文本(记忆, "记忆")
    if not 路:
        raise ValueError("记忆 是空的；给一个记忆柜目录，像 记忆\\，或者不给、让库来指")
    绝 = os.path.abspath(os.path.expanduser(路))
    if not os.path.isdir(绝):
        raise FileNotFoundError("记忆柜不在：%s；给一个装着 常设.md / 接力.md 的目录" % 绝)
    return 绝


def _接力(接力片, 接力键, 记忆, 缺):
    """读接力：片优先（一次压缩一片），没片才退累积的 接力.md。

    源件读片之前会先 import 抽片 抽一遍——那是**落盘**动作，本模块不干（见 料["不做"]）；
    这一抽现在由主程序在 组块 之前先跑（模块\抽片，2026-11-14 02:38 接上）。
    返回 ([(标题, 正文)], 片键, 来源)。
    """
    if 接力片 is not None:
        if not isinstance(接力片, (list, tuple)):
            raise ValueError("接力片 得是 [(标题, 正文)] 的列表，你给的是 %r" % type(接力片).__name__)
        片 = []
        for x in 接力片:
            if not isinstance(x, (list, tuple)) or len(x) != 2:
                raise ValueError("接力片 里每一项得是 (标题, 正文)，这一项是 %r" % (x,))
            片.append((str(x[0] or ""), str(x[1] or "")))
        # 给空列表 = 「当它没有片」：不碰 relay，直接往累积账走。
        if 片:
            return 片, str(接力键 or ""), "片"
    else:
        try:
            got = 共用.调("接力最新")
        except (Exception, SystemExit) as e:
            缺.append("接力片（%s）" % type(e).__name__)
            got = None
        if got:
            键, 路 = got
            片节 = _小节(路)
            # 2026-12-01 全审第26步第1条：原来拿到片路径就直接把 _小节(路) 交出去，片里没有
            # 「## 」小节时交出空表，累积的 接力.md 被挡住，_定问题 也没有片可挑、最后直接抛。
            # 现在空片记一笔缺料，落回累积账。
            if 片节:
                return 片节, str(键 or ""), "片"
            缺.append("接力片（%s 里没有「## 」小节）" % 路)
    累积 = os.path.join(记忆, "接力.md")
    if os.path.isfile(累积):
        return _小节(累积), str(接力键 or ""), "累积 接力.md"
    return [], str(接力键 or ""), "没有接力"


def _定问题(问, 片们, 记忆):
    """定这一块要接着办的事：--问 优先，其次接力的「接手怎么做」、施工进度的「下一步」。

    这一句排在最前面，因为后面取料、打分、预算都围着它算——先定问题再取才不会取偏。
    源件在这里 sys.exit，这里抛 ValueError。
    """
    q = 问
    if not q:
        for _标题, 正文 in 片们:
            行 = _标记(正文, "接手怎么做", 要星=False)
            if 行:
                q = 行[:80]
                break
    if not q:
        q = _标记(_读(os.path.join(记忆, "施工进度.md")), "下一步")[:80]
    if not q:
        live = os.path.join(记忆, "现场.md")
        if os.path.isfile(live):
            lines = [x.strip() for x in _读(live).splitlines()]
            lines = [x for x in lines if x and not x.startswith("#")]
            if lines:
                bullets = [x for x in lines if x.startswith("- ") and "还没做" not in x and "下一步" not in x]
                pick = bullets[-1] if bullets else lines[-1]
                pick = re.sub(r"^[-*\s]+", "", pick)
                pick = re.sub(r"^\d{1,2}[:：]\d{2}[0-9A-Za-z]*\s*", "", pick)
                pick = re.sub(r"（[^）]{0,40}）", "", pick)
                q = pick.replace("**", "")[:50]
    if not q:
        for 标题, 正文 in reversed(片们):
            if "下一步" in 标题 or "下一壳" in 标题:
                q = (标题 + " " + " ".join(正文.splitlines()[:3])).strip()
                break
    if not q:
        q = 片们[-1][0] if 片们 else ""
    if not q:
        raise ValueError(
            "既没给 问，接力里也没找到「下一步」；给一句话，或者先在 记忆\\施工进度.md 里写上 **下一步**"
        )
    return q


def _任务与基调(块, 问, 记忆):
    """最前面两块固定指针：这壳要接着办的事、当前基调。

    放「规则」不放「信息」（2026-11-02 智谱定的）：信息按需去取，规则常驻。
    """
    块.加("【这壳要接着办的事】" + re.sub(r"\s+", " ", 问)[:300])
    基调 = _标记(_读(os.path.join(记忆, "施工进度.md")), "基调")
    if 基调:
        块.加("\n【当前基调】" + re.sub(r"\s+", " ", 基调)[:160])


def _开工前(块, 记忆, 缺):
    """开工提醒 + 一段人话进度：先立规矩再看细节，不然新壳一头扎进旧例子。"""
    块.加("\n【开工前必须先读】")
    块.加("动手之前先读 记忆\\施工进度.md —— 那是「在盖什么、到第几层」的唯一依据。")
    块.加("下面两种情况必须先读：①他提到任何在做的线、任务或决定；②你要改任何生产文件。")
    块.加("纯闲聊（他说累、想聊会儿）不用读，也不用主动提工程的事。")
    raw = _读(os.path.join(记忆, "施工进度.md"))
    if not raw:
        缺.append("施工进度.md（缺「当前基调」和「现在到哪儿了」）")
        return
    # 只带「注入摘要」那一节：全文两千多字，截前七百字会截到文件自己的说明、截不到进度。
    m = re.search(r"(?ms)^##\s*注入摘要.*?(?=^##\s|\Z)", raw)
    plain = m.group(0) if m else raw
    plain = "\n".join(
        x for x in plain.splitlines() if not x.startswith("#") and not x.startswith("---")
    ).strip()
    if plain:
        块.加("\n【现在到哪儿了】")
        # 2026-11-30（任务清单第 30 条）：这里原来把「注入摘要」搬 700 字进来。改成指路——
        # 必读的那几份让壳自己读，注入块只负责说清「去哪儿读、读哪一节」。它本来就该属
        # 交接这一环（新壳开工），不是「轴出生」那一环，1500 字预算也不是靠搬运填满的。
        块.加("（进度不搬进来了：读 记忆\\施工进度.md 的「注入摘要」那一节；必读那四份也自己读——"
              "记忆\\接力.md、记忆\\常设.md、E:\\1home\\记忆\\二夏记忆.md、规则.md。"
              "注入块只指路，不替它们搬运。）")


def _规则小节(块, 问, 记忆, 备料, 料, 缺):
    """规矩和交接口径：常设/接力/现场的小节按 BM25 打分，过问句闸，每个来源最多留一节。

    先打这一段，因为规矩比旧例子硬，而且字数少——先占预算才不会被历史段挤掉。
    """
    分词, 打分 = _分词(备料), _打分(备料)
    pool = []
    for 来源, 件名 in (("常设", "常设.md"), ("接力", "接力.md"), ("现场", "现场.md")):
        节们 = _小节(os.path.join(记忆, 件名), _现场尾节 if 来源 == "现场" else None)
        if not 节们:
            缺.append("%s（没有小节可挑）" % 件名)
        for 标题, 正文 in 节们:
            if len(正文) < 30:
                continue
            toks = list(分词(标题 + " " + 正文[:1500]) or [])
            pool.append({"tag": 来源, "title": 标题, "body": 正文,
                         "tf": Counter(toks), "dl": len(toks)})
    if not pool:
        return
    df = Counter()
    for d in pool:
        for t in d["tf"]:
            df[t] += 1
    n = max(1, len(pool))
    sidf = {t: math.log(1.0 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    avgdl = sum(d["dl"] for d in pool) / n
    qv = {t: 1.0 for t in 分词(问)}
    miss = math.log(1.0 + (n + 0.5) / 0.5)
    for d in pool:
        d["score"] = float(打分(qv, d["tf"], d["dl"], sidf, avgdl, miss) or 0.0)
    pool.sort(key=lambda d: -d["score"])
    about = _过闸(备料, 问, 料["软失败"])
    for 来源 in ("常设", "接力"):
        命中 = [d for d in pool if d["tag"] == 来源 and d["score"] > _分数门槛 and about][:1]
        if not 命中:
            continue
        块.加("\n【%s里对得上的小节】" % 来源)
        for d in 命中:
            行 = "· " + d["title"] + "：" + _压行(d["body"], _每源字上限)
            块.加(行)
            料["小节"].append({"来源": 来源, "标题": d["title"], "字": len(行)})


def _证据(res, 料):
    """注入与直接检索共用证据口径；高相关分不会把摘要变成原文。"""
    证 = 回话.证据(res, 软失败=料.get("软失败"), 索引备注=料.get("索引备注"))
    return 证["级"], 证["因"]

def _取历史(块, 问, 预算, 备料, 料):
    """取历史料：混合检索、索引过期提示、时间轴兜底。返回检索结果（dict）。"""
    res = _检索(备料, 问, 8, 料["软失败"])
    if res.get("err"):
        料["检索"] = "挂了：%s" % res["err"]
        块.加("· 历史检索这次挂了（%s）——下面这一段是空的，不是真没有" % res["err"], 记账=False)
    else:
        料["检索"] = "ok"
    备注 = _索引备注(备料, 料["软失败"])
    if 备注 and 备注.get("match") is False:
        料["索引备注"] = str(备注.get("why") or "")
        # 过期库照样出段、分也不低，不吭声就叫「看着成功」——只报一行，代价是一次连接。
        块.加("\n【索引跟现在的切词对不上：%s】下面这些段可能是错位的，别当答案直接讲。"
              % 料["索引备注"], 记账=False)
    note = str(res.get("note") or "")
    lines = res.get("lines") or []
    if note and not (res.get("segs") or []):
        块.加("\n【时间兜底：%s】" % (res.get("route") or "回话"))
        块.加("· " + note)
        剩 = max(0, min(8, (预算 - 块.用字) // 40))
        for ln in lines[:剩]:
            块.加("  " + str(ln))
    elif note:
        # 2026-11-30 修（外审全审第 1 条）：原来这一支只在「一段都没命中」时才写 note，
        # 有命中就整条吞掉。可 note 里装的是「抽屉按时间窗取回几段原话」「这一格记着聊过几处」
        # 「索引跟现在的切词对不上」「这些段是暂存箱来的」「命中了但被拦下」——有命中时恰恰最需要它。
        # 只补一行状态，不再铺时间轴（时间轴那几行只在空手时才有意义）。
        块.加("· " + note, 记账=False)

    _级, _因 = _证据(res, 料)
    料["证据"] = {"级": _级, "因": _因}
    块.加("· 【证据：%s】%s" % (_级, _因), 记账=False)
    return res


def _层(属主, 时刻, 今天):
    """优先级：今天的会话原文 > 更早的会话原文 > 标准记忆文件（木木 2026-11-02 定）。

    先认 sid 再认日期：标准记忆的时间一律是入库那天 00:00:00，拿日期判会全判错。
    """
    时刻 = str(时刻 or "")
    if 属主 in _标准记忆:
        return 2
    if 时刻.startswith("0000") or len(时刻) < 10:
        return 2
    return 0 if 时刻.startswith(今天) else 1


def _段正文(meta, s):
    """这一段要打的正文：暂存命中优先，段表只补暂存没给正文的那一边。

    2026-12-03 全审第26步第4条：原来一律 ``meta.get("text") or s.get("text")``，
    同锚的普通段表正文会盖掉暂存箱刚切出来的新正文——箱里的段还没并库，段表那份是旧的。
    """
    if s.get("staged") and str(s.get("text") or "").strip():
        return s.get("text")
    return meta.get("text") or s.get("text") or ""


def _排段(res, doc_of, segs, 今天, 丢=None):
    """给候选段排队，再按「同一份文件最多两段、同一件事最多两段」去重。

    2026-11-30（外审全审第 11 条）：短段、问句段原来是**无声**淘汰的——检索明明命中了，
    进块时被这一层丢掉，模型看不到、也不知道丢过。现在把每一段的丢弃原因记进 ``丢``
    （调用方塞一个 list 进来），块尾报个数，料里留全量。

    2026-12-04 修（同一条的后半）：原来长度是**否决票**，短段连排队都不进。长度不是价值，
    改成**排序票**——短段/问句段照样入队，只是排在同一层的长段后面；名额有剩就进来，
    真没进才记一笔。这样「短」只影响先后，不再直接判死。
    """
    ranked = []
    for s in (res or {}).get("segs") or []:
        if not isinstance(s, dict):
            continue
        锚 = str(s.get("anchor") or "")
        if not 锚:
            continue
        meta = segs.get(锚) or {}
        正文 = re.sub(r"\s+", " ", str(_段正文(meta, s)))
        # 问句、太短的段当「以前怎么做的」证据偏弱，但弱不等于不能用：排后面，别直接扔。
        短 = bool(not s.get("neighbor")
                  and (len(正文) < 150 or ("？" in 正文[:120] and len(正文) < 600)))
        属主 = meta.get("sid") or s.get("sid") or 锚.split("-")[0]
        时刻 = meta.get("time") or s.get("time") or ""
        e = doc_of.get(锚) or {}
        分 = float(s.get("score") or 0) * _种类权.get(s.get("kind") or meta.get("kind"), 1.0)
        ranked.append((_层(属主, 时刻, 今天), -分, 锚, s, 正文, 属主, 时刻,
                       e.get("seq"), e.get("title"), 1 if 短 else 0))
    ranked.sort(key=lambda x: (x[0], x[9], x[1]))
    picked, 主数, 事数 = [], Counter(), Counter()
    for item in ranked:
        短标 = "（短证据）" if item[9] else ""
        if len(picked) >= _段数上限:
            if 丢 is not None:
                丢.append({"锚": item[2], "因": "超出段数上限 %d（后面的都没排）%s"
                           % (_段数上限, 短标)})
            break
        属主, 事号 = item[5], item[7]
        if 主数[属主] >= 2 or 事数[(属主, 事号)] >= 2:
            if 丢 is not None:
                丢.append({"锚": item[2], "因": "同一份文件或同一件事已经排满两段%s" % 短标})
            continue
        主数[属主] += 1
        事数[(属主, 事号)] += 1
        picked.append(item)
    return picked


def _打历史(块, 片们, 片键, 今天, picked, events, res, 预算, 料):
    """打历史部分：先补接力最新一节，再按预算摊开选中的段，最后列这条线上的事。"""
    已打 = {x["标题"] for x in 料["小节"]}
    # 今天这一层：片标题不以日期开头了，所以「是不是今天」看键里的日期，键没有才看标题——两样都试。
    片今天 = bool(片们) and (str(片键)[:10] == 今天 or 片们[0][0].startswith(今天))
    if (片今天 and 片们[0][0] not in 已打
            # picked 为空时 not any(...) 为真，于是会补上接力头一节——这正是想要的（设计，不是 bug）。
            and not any(x[0] == 0 for x in picked)):
        头长 = min(600, max(0, 预算 - 块.用字 - 450))
        正文 = re.sub(r"\s+", " ", 片们[0][1])
        if 头长 >= 150 and 正文:
            示 = 正文[:头长] + ("…" if len(正文) > 头长 else "")
            块.加("\n【本壳刚做完的（接力最新一节，%s）】" % 今天, 记账=False)
            行 = "· " + 片们[0][0] + "：" + 示
            块.加(行)
            料["小节"].append({"来源": "接力（本壳刚做完）", "标题": 片们[0][0], "字": len(行)})

    left = max(0, 预算 - 块.用字)
    n_seg = min(_段数上限, len(picked))
    while n_seg > 0 and left < _段字下限 * n_seg:
        n_seg -= 1
    if n_seg == 0 and picked:
        # 预算真不够时，宁可给一条短的，也别一条都不给。
        n_seg = 1
    if n_seg:
        per = min(_段字上限, left // n_seg)
        块.加("\n【以前在哪儿做过、怎么判的】")
        for 层, _负分, 锚, _s, 正文, 属主, 时刻, 事号, 题目, _短 in picked[:n_seg]:
            源 = ("标准记忆 " + _标准记忆[属主]) if 属主 in _标准记忆 else ("壳 " + 属主)
            时文 = str(时刻 or "")
            if 层 == 0:
                日 = "今天 " + 时文[11:16]
            elif 时文.startswith("0000") or len(时文) < 10:
                日 = "日期不明"
            else:
                日 = 时文[:16] or "日期不明"
            头事 = ("第%s事 %s" % (事号, 题目)) if 事号 else "未归事"
            前缀 = "· [%s] %s · %s · %s：" % (锚, 源, 日, 头事)
            # 前缀（锚点/来源/日期/事）也吃预算，不然四行下来隐性超两三百字。
            余 = max(20, min(per, 预算 - 块.用字 - len(前缀) - 1))
            段文 = _压段(正文, 余)
            行 = 前缀 + 段文
            # 2026-12-01 全审第26步第4条：原来不管 块.加 有没有真塞进去都往 料["段"] 记一笔，
            # 预算紧时成品里没有这一段、料里却说用了。现在只有真落了才记（结尾硬截那半
            # 由 组块 末尾按行首前缀再筛一遍）。
            if not 块.加(行):
                continue
            料["段"].append({"锚": 锚, "属主": 属主, "层": ("今天", "更早", "标准记忆")[层],
                             "日": 日, "事": 事号, "标题": 题目 or "", "字": len(行)})

    # 这条线上的事：只报标题，正文不占预算（源件这几行也不入预算账）。
    强 = [e for e in events if isinstance(e, dict) and _整数(e.get("hits")) >= 2][:3]
    if 强:
        块.加("\n【这条线上的事，按相关度】")
        for e in 强:
            行 = ("· %s 第%s事 %s [%s-%03d-%s-%03d]"
                  % (e.get("sid"), e.get("seq"), e.get("title"),
                     e.get("sid"), _整数(e.get("a")), e.get("sid"), _整数(e.get("b"))))
            块.加(行, 记账=False)
            料["事"].append({"属主": e.get("sid"), "编号": e.get("seq"), "标题": e.get("title")})
    return n_seg


def _兜底(块, 片们, res, segs, picked, 预算, 料):
    """自动取料没匹配上（用字 < 300）就退「最新交接原文 + 最相关的两段」，最后报一句预算账。"""
    if 块.用字 >= _兜底线:
        return
    料["兜底"] = True
    块.加("\n【兜底：问题没匹配上，以下是最新交接原文】", 记账=False)
    已打 = {x["标题"] for x in 料["小节"]}
    for 标题, 正文 in 片们[:2]:
        if 标题 in 已打:
            continue
        余 = 预算 - 块.用字
        帽 = min(420, 余 - len(标题) - 2)
        if 帽 < 40:
            continue
        文 = re.sub(r"\s+", " ", 正文)[:帽]
        if 文:
            行 = "· " + 标题 + "：" + 文
            块.加(行)
            已打.add(标题)
            料["小节"].append({"来源": "兜底", "标题": 标题, "字": len(行)})
    if not picked and (res or {}).get("segs"):
        块.加("\n【这条线上最相关的几段（兜底）】", 记账=False)
        for s in res["segs"][:2]:
            if not isinstance(s, dict):
                continue
            锚 = s.get("anchor")
            余 = 预算 - 块.用字
            帽 = min(_段字上限, 余 - len(str(锚)) - 4)
            if 帽 < 40:
                break
            正文 = re.sub(r"\s+", " ", str(_段正文(segs.get(锚) or {}, s)))[:帽]
            if not 正文:
                continue
            行 = "· [%s] %s" % (锚, 正文)
            # 同上（全审第26步第4条）：预算是从 块 现算的，加不进去就不算用过。
            if not 块.加(行):
                continue
            料["段"].append({"锚": str(锚), "属主": s.get("sid") or "", "层": "兜底",
                             "日": "", "事": None, "标题": "", "字": len(行)})
    if 块.用字 > 预算:
        块.加("\n（超预算了：实取 %d 字，目标 %d。下次收窄问题。）" % (块.用字, 预算), 记账=False)


def 组块(问="", 预算=1500, 记忆=None, 接力片=None, 接力键="", 今天=None, 备料=None):
    """装配这一块注入，返回 {"块": 块文本, "料": 用了什么}。对外说明见文件头。

    「块」里的话是**料**（要顶在新壳第一条消息里的内容），不是对这个人的话；
    这一句一句由源件的固定小标题组成，原样搬过来。日审那一行不在这里——主程序先问
    模块\\日审 的 提醒行()，拼在这块前面。
    """
    料表 = _收备料(备料)
    缺, 软失败 = [], []
    不做 = [
        "抽片：源件在 load_relay 里顺手调 抽片.抽一遍() 落盘；这里摘掉了，本模块不写盘。"
        "抽片由主程序先调（模块\\抽片，2026-11-14 02:38 已搬进来并接在 组块 之前）。",
        "日审：那一行不归这里。主程序先问 模块\\日审 的 提醒行()，拼在这块前面。",
    ]

    问 = _问(问)
    预算 = _预算(预算)
    今天 = _今天(今天)
    柜 = _记忆(记忆)
    片们, 片键, 接力源 = _接力(接力片, 接力键, 柜, 缺)
    if not 片们:
        缺.append("接力（片和 接力.md 都没有）")
    问题 = _定问题(问, 片们, 柜)

    块 = _块(预算)
    料 = {"问": 问题, "预算": 预算, "记忆": 柜, "接力源": 接力源, "片键": 片键,
          "小节": [], "段": [], "事": [], "检索": "", "索引备注": "",
          "缺": 缺, "软失败": 软失败, "不做": 不做, "兜底": False, "超预算": False}

    _任务与基调(块, 问题, 柜)
    _开工前(块, 柜, 缺)
    _规则小节(块, 问题, 柜, 料表, 料, 缺)
    res = _取历史(块, 问题, 预算, 料表, 料)
    events = [e for e in (res.get("events") or []) if isinstance(e, dict)]
    doc_of = {}
    for e in events:
        for s2 in e.get("segs") or []:
            # hybrid 万一哪天把段表换成锚字符串列表，别在这里 AttributeError。
            if isinstance(s2, dict) and s2.get("anchor"):
                doc_of[s2["anchor"]] = e
    segs = _段索引(料表, 料["软失败"]) if res.get("segs") else {}
    丢段 = []
    picked = _排段(res, doc_of, segs, 今天, 丢=丢段)
    料["丢段"] = 丢段
    _打历史(块, 片们, 片键, 今天, picked, events, res, 预算, 料)
    _兜底(块, 片们, res, segs, picked, 预算, 料)

    尾 = ""
    if 块.截过 or 块.丢过:
        尾 = "（预算 %d 字：截断 %d 段、整段丢掉 %d 段）" % (预算, 块.截过, 块.丢过)
    if 料.get("丢段"):
        _话 = "（另有 %d 段没排进来：短证据／超上限／排满，明细见 料.丢段）" % len(料["丢段"])
        尾 = (尾 + _话) if 尾 else _话

    文 = 块.文()
    # 2026-11-30 修（外审全审第 2 条）：`加(记账=False)` 的行（小标题、事清单、检索挂掉
    # 的提示、上面那行预算报数）不过预算账，所以「最终全文不超过预算」这句承诺其实不成立——
    # 隔离复核里预算 1500、实际 1600、超预算=False。这里改用 len(文) 真核一次：
    # 先给尾行留位置，正文从**行边界**上砍（别把坐标、否定、编号劈成半句）。
    料["硬截"] = 0
    if 文 or 尾:
        占位标记 = "\n…（预算 %d 字，后面还有 %s 字没塞进来）" % (预算, "999999")
        限 = 预算 - (len(尾) + 1 if 尾 else 0) - len(占位标记)
        if len(文) + (len(尾) + 1 if 尾 else 0) > 预算:
            料["硬截"] = 1
            if 限 < 1:
                文 = 文[:max(1, 预算 - 1)] + "…"
            else:
                砍 = 文[:限]
                刀口 = 砍.rfind("\n")
                文 = (砍[:刀口] if 刀口 > 0 else 砍)
                文 += "\n…（预算 %d 字，后面还有 %d 字没塞进来）" % (预算, max(0, len(块.文()) - len(文)))
    if 尾:
        文 = (文 + "\n" + 尾) if 文 else 尾

    # 2026-12-01 全审第26步第4条（后半）：结尾按预算硬裁会整行砍掉尾巴，被砍掉的那些段
    # 原来还留在 料["段"] 里，料跟成品对不上。这里按每段行首的「· [锚]」回成品里核一遍。
    if 料["段"]:
        料["段"] = [x for x in 料["段"] if ("· [%s]" % x.get("锚")) in 文]

    料["字"] = len(文)
    料["记账字"] = 块.用字
    料["超预算"] = len(文) > 预算
    料["截过"] = 块.截过
    料["丢过"] = 块.丢过
    return {"块": 文, "料": 料}


# DECISION: 只交回块和料、不打印不退出 | when: 2026-11-12 | cause: 换壳注入要能测、能拼、能被人换着用法——写死屏幕和退出码就只剩命令行一条路了
