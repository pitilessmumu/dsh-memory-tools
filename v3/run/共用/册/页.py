# coding: utf-8
"""页：原文页那一套本事——找会话日志、算 seq 窗口、切段、拼三份、只写不盖地落盘。

# DECISION: 切分内核从 模块\切页 原样下沉进册 | when: 2026-11-13 | cause: 木木定「模块只把册里的名字组合成一件活」；内核留在模块里，册就还是个空壳
# DECISION: 读轴 搬进 册\轴.py（轴归轴册） | when: 2026-11-13 | cause: 页只管页；段边界怎么解析归轴册，这里只问 轴.读轴()
# DECISION: 轴改读 路径.轴正本()（场地\axis\正本\轴），不再读 记忆\轴 那份镜像 | when: 2026-11-13 | cause: 镜像只是副本，段边界的真身是正本；两份同 md5 时切出来的页逐字节不变

册里三条规矩照办：只 return、不 print、不 sys.exit、不起子进程、import 这一刻不干活；
要路径只问 路径.py；册内互调一律 `from . import X`（这一份只借 路径、归属 和 轴）。

对外四个名字，模块 切页 就靠它们把「切一段 / 切一天 / 找日志」三件事拼起来：

  找日志(会话号, 会话目录=None) -> 日志路径
  切段(天, 会话号, 起, 止, 会话目录=None, 日志=None, 落盘=None, 接力=None, 含止=True) -> dict
  切一天(天, 会话号=None, 轴=None, 会话目录=None, 落盘=None, 接力=None, 只这一段=None) -> dict
  拼三份(对话, 思考, 接力, 头, 注=None) -> dict
  页归属(天, 时分, 会话=None) -> dict|None（段头时间属于哪一页；空壳闸唯一问这一处）

切段 的返回（一份页一条，字段全中文；2026-11-18 起 起/止 带秒，页头带秒但不带段号）：
  {"天": "2026-11-12", "段名": "10.20-10.44", "起": "10:20:00", "止": "10:44:00",
   "会话": "aef2fa70", "日志": "…", "目录": "…",
   "页": [{"段": "10.20-10.44", "类": "对话", "会话": "aef2fa70",
           "文件": "…\\10.20-10.44-对话.md", "字": 1234, "写": "写了"}],   # 三条：对话/思考/接力
   "切了几页": 3, "问题": [], "记录": 4, "对话条": 2, "思考块": 1, "接力块": 0,
   "非木木来源": 2}

切一天 的返回（字段名一个没变；「轴」这一格现在回空串——这一趟不读轴了）：
  {"天": "2026-11-12", "轴": "", "几段": 2,
   "段": [{"段": "10.21-10.44", "起": "10:21:00", "止": "10:44:00", "会话": "aef2fa70",
           "页数": 3, "字": 3010, "接力": False, "问题": ""}],
   "页": [...], "切了几页": 6, "问题": [...],
   "主轴": "…", "主轴字": 812, "主轴写": "写了"}

出错只抛 ValueError / FileNotFoundError，消息是中文人话，说清该给什么：
  · 天 不是 "YYYY-MM-DD"、会话号空或类型不对、起止认不出、止不晚于起、落盘/轴/接力 给了空串
    或不认识的类型                                    -> ValueError
  · 轴文件不在、会话日志不在（按会话号找不到）          -> FileNotFoundError
  · 日志解不开、seq 与时间不同序、区间里一条记录都没有   -> ValueError
  · 一天里某一段切不出来（切一天）：不抛，记进「问题」，其余段照切——一个坏段不该拖死一整天。

两条口径（2026-11-18 第十五件改了第一条，别按老话改回去）：
  一是段边界只认 **段表**（册\段表.py，按会话日志现算：刀＝compaction/start，壳首＝那个壳第一次
     真的动过），不再读轴正本。木木 11-18 03:10 定「切页的边界只认时间戳」——轴行是当年人拍的，
     拿它当边界就是两份事实，一漂就悄悄漂。段号一天一套从 A 起，跨零点不拆、归起点那天。
  二是同一个会话里，一段的止点 ＝ **这一段最后一次真的动过那一刻**（木木 11-09 05:14 的老解法）。
     木木开口、我回正文、我思考才算「动过」；系统注入、工具回执不算，它们只把页撑长。
     切一天 直接把段表的 真末 当页的止（不是下一刀，也不再拿下一段起点去放窗口）；切段 还给
     的是任意窗口，所以还在 _切 里再截一次真末。两头分开，别混（2026-11-15 混过一次，15 天
     重切当场抓出来：丢了 29152 条真内容）。
  三是跨零点：段表 里一段跨零点不拆、归起点那天，止 / 真末 是次日的毫秒值；页头把止那一半的
     日期也写全（`2026-11-17 K 23:17:34–2026-11-18 00:30:57`）。切段 的跨零点还是认
     「止只写钟点、又早于起」那种写法（`23:50` → `00:31`，止归次日，2026-11-13 修）。
  四是毫秒到秒一律**截断**，不四舍五入；源头只认毫秒，往下每层只做截断。

「接力」那一页的料不在 记忆\\接力.md，在 场地\\handover\\*.md：文件名开头就是 UTC 时间戳，
取「不晚于这一段最后一条记录 +2 分钟」里最新的一份，抠它「## Task state」（没有就
「## 现在停在哪儿」）到下一个「## 」之间的原文。给了 接力=<某份 md> 就直接用那一份。
这样切出来的页跟源件切出来的一字不差（2026-11-12 那天逐字节比过），换库改口径时别只改一半。

落盘：默认写 记忆\\<天>\\<起止>\\<起止>-<类>.md（跟源件同一个位置）。给了 落盘 就用
落盘\\<天>\\<起止>\\…（换的是「记忆」那层根，天那一层照旧，免得几天混成一个文件夹）。
只写不盖：同名页已经存在就报「已有」，绝不覆盖。切一天 还会写
记忆\\<天>\\<天>-时间主轴.md（2026-11-18 起按段表现写一张目录，行形如 `- A 10:21:00-10:44:00 [aef2fa70]`，
跟轴册.读轴 认的段行一个模样），同样只写不盖；已经在但不一致只记问题。
"""
import datetime
import glob
import hashlib
import io
import json
import os
import re
import shutil
import time

# 归属判据已经进册（2026-11-13），这里按册内互调的规矩借，不再从外面拿。
# 轴也进了册（2026-11-13）：段边界只问 轴册.读轴()，页里不再留解析轴的代码。
# 这里叫 轴册，是因为 切一天 有个参数就叫 轴，不能让它把模块名遮住。
from . import 回话, 路径, 归属, 轴 as 轴册, 段表

# 2026-11-18 第十五件：切一天 的段边界改问 段表（段表 里 `from . import 页` 是函数内惰性装的，
# 模块这一层互不成环）。2026-11-20 起 页归属 那条「时间→页」也改读页头（段表.页们），
# 不再读轴：页名/起止/会话都以页头为准，轴只是抄本。
_纪元 = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)

_zstd = None
_zstd已试 = False


def _zstd模块():
    """第一次真要解 .zstd 时才 import zstandard；import 那一刻不干活（册的规矩，2026-11-13）。

    原来这段在模块顶 try import。现在挪进函数、只试一次；没装就返回 None，
    调用处照旧报同一句人话（类型和消息一字不改）。
    """
    global _zstd, _zstd已试
    if not _zstd已试:
        _zstd已试 = True
        try:
            import zstandard as _z
        except ImportError:  # 没装也先让册能 import；真要读日志时再报人话
            _z = None
        _zstd = _z
    return _zstd

TZ = datetime.timezone(datetime.timedelta(hours=8))  # 这台机器就是 Asia/Shanghai，跟源件一个口径

# 接力目录名不在这儿写（2026-11-13 尺三）：问 路径.接力()，名字只在登记表里。

NO_DLG = "（这段没有对话）"
NO_THK = "（这段没有思考）"
NO_RLY = "（这段没找到当时的接力）"
NOTE_DLG = ("[打] = 键盘打的（kind=user），[说] = 语音转的（kind=dictation）。"
            "二夏的回话是模型输出，不标来源。")
NOTE_THK = ("抽自 assistant/message 的 `data.message.content[]` 里 `type` 为 `reasoning` 的块。"
            "空的就是空的，没有补写。")
NOTE_RLY = "这份是当时的交接文档，不是接力原文。"

接力文件名_re = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2})-(\d{2})-(\d{2})-(\d{3})Z")
交接段头们 = ("## Task state", "## 现在停在哪儿")

显示 = {"user": "[打]", "dictation": "[说]"}


# ---------------------------------------------------------------- 参数与时间

def _字(值, 名):
    """把参数收成干净字符串；类型不对就报人话。"""
    if isinstance(值, os.PathLike):
        return os.fspath(值)
    if not isinstance(值, str):
        raise ValueError("%s 得是字符串，你给的是 %r" % (名, 值))
    return 值


def _路径(值, 名):
    """参数里的路径：空串、类型不对都当场报，不猜。"""
    字 = _字(值, 名).strip()
    if not 字:
        raise ValueError("%s 是空的；要么不给（按默认位置），要么给一份真路径" % 名)
    return os.path.abspath(os.path.expanduser(字))


def _天(天):
    """天 -> "YYYY-MM-DD"。"""
    if isinstance(天, datetime.datetime):
        天 = 天.date()
    if isinstance(天, datetime.date):
        return 天.strftime("%Y-%m-%d")
    字 = _字(天, "天").strip()
    try:
        return datetime.datetime.strptime(字, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise ValueError('天 要写成 "YYYY-MM-DD"，你给的是 %r；例如 天="2026-11-12"' % (天,)) from None


def _会话号(会话号, 必填=True):
    """会话号 -> 去掉 session- 前缀的 id（前 8 位就够）。"""
    if 会话号 is None and not 必填:
        return ""
    字 = _字(会话号, "会话号").strip()
    if not 字:
        raise ValueError('会话号 是空的；给会话 id（前 8 位就够），例如 会话号="aef2fa70"')
    if 字.lower().startswith("session-"):
        字 = 字[8:]
    return 字


def _时刻(值, 天字, 名):
    """起/止 -> 带 +08:00 的 datetime。认 "HH:MM[:SS]"，也认 "YYYY-MM-DD HH:MM[:SS]"。"""
    if isinstance(值, datetime.datetime):
        return 值 if 值.tzinfo is not None else 值.replace(tzinfo=TZ)
    if isinstance(值, str):
        字 = 值.strip()
        for 式 in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                return datetime.datetime.strptime(字, 式).replace(tzinfo=TZ)
            except ValueError:
                pass
        for 式 in ("%H:%M:%S", "%H:%M"):
            try:
                刻 = datetime.datetime.strptime(字, 式)
                d = datetime.datetime.strptime(天字, "%Y-%m-%d")
                return datetime.datetime(d.year, d.month, d.day, 刻.hour, 刻.minute, 刻.second,
                                         tzinfo=TZ)
            except ValueError:
                pass
    raise ValueError('%s 认不出来：%r；要 "HH:MM"、"HH:MM:SS" 或 "YYYY-MM-DD HH:MM[:SS]"'
                     % (名, 值))


# ---------------------------------------------------------------- 时间 → 页（空壳闸问这一处）

_页表缓存 = {}


def _页行(天):
    """某天页目录里的页表（连前一天起、止落到这一天的跨零点页一起）。

    # DECISION: 页归属的页表只从页目录＋页头抄 | when: 2026-11-20 | cause: 段表就是页的清单（木木 14:26–14:51 定）——页头的起止/会话才是真的，轴那份只是抄本

    扫 `记忆\\<天>\\<HH.MM-HH.MM>\\` 读页头，走 `段表.页们`（跟段表同一把尺）：
    起是刀口、止是页头真末、会话取页头那 8 位、页名就是页目录名。
    页还没切的天这里就是空表——调用方放行，不猜（段界不许自己算、号不自己编）。
    回 [{"起": datetime, "止": datetime, "天": 页自己那天, "起点": "HH:MM",
         "会话": "aef2fa70", "页名": "08.10-08.22"}]，按起点排好。
    认不出天、页目录不在、当天没页 → 空表。
    """
    if 天 in _页表缓存:
        return _页表缓存[天]
    rows = []
    try:
        d = datetime.datetime.strptime(str(天 or "").strip(), "%Y-%m-%d")
    except (TypeError, ValueError):
        _页表缓存[天] = rows
        return rows
    今 = d.strftime("%Y-%m-%d")
    昨 = (d - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    for 页天 in (昨, 今):
        try:
            果 = 段表.页们(天=页天)
        except Exception:                    # noqa: BLE001 —— 读不到就是没页，调用方放行
            continue
        for x in 果:
            # 页头拆不出（号源=问题）的页认不出起止：判不了就不拿它判。
            if (x.get("号源") or "") == "问题" or x.get("起") is None or x.get("止") is None:
                continue
            起 = _毫秒刻(x["起"])
            止 = _毫秒刻(x["止"])
            # 前一天的表只要跨到这一天的页；当天那张整张都要
            if 页天 != 今 and 止.strftime("%Y-%m-%d") != 今:
                continue
            rows.append({"起": 起, "止": 止, "天": 页天,
                         "起点": 起.strftime("%H:%M"),
                         "会话": (x.get("壳") or "").strip().lower(),
                         "页名": x.get("目录") or ""})
    rows.sort(key=lambda r: (r["起"], r["止"]))
    _页表缓存[天] = rows
    return rows


def 页归属(天, 时分, 会话=None):
    """段头（哪天 + 时分秒）属于哪一页 —— 页表判据只有这一处，别处不许再写一份。

    回 {"天": 页自己那天, "起点": "HH:MM", "页名": "08.10-08.22", "会话": 页头那 8 位,
        "兜底": bool}；
    认不出天/时分、当天一页都没有（页还没切） → None（调用方放行，不猜哪天）。

    口径：
      · 页表只从页目录＋页头抄（`_页行`），页名/起止/会话都不是从轴推的；
      · 页包住它（起 <= t <= 止）；几页都包住时取起点最靠后的那页（跟 挂坐标 同一条）；
      · 页跨零点：前一天起、止落到这一天的页照样算这一天，回的是页自己那天 + 它自己的起点；
      · 给了 会话 就只在这个会话自己的页里找——一段正文属于它那个会话的页，不会被
        同一时刻别人那一页吃掉（2026-11-14 加；重叠页只按时间认会误伤别的会话）；
        这个会话没有自己的页就回 None（判不了，不拦），绝不回退成全量；
        来源类（ac…）和日期名本来不是会话记录，直接不判（2026-11-17 复审）；
      · 没有页包住它：按「当天不晚于它的最近那个页起点」算，兜底=True，让调用方记一笔。
    """
    try:
        d = datetime.datetime.strptime(str(天 or "").strip(), "%Y-%m-%d")
    except (TypeError, ValueError):
        return None
    m = re.match(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?", str(时分 or ""))
    if not m:
        return None
    try:
        t = datetime.datetime(d.year, d.month, d.day, int(m.group(1)), int(m.group(2)),
                              int(m.group(3) or 0), tzinfo=TZ)
    except ValueError:
        return None
    rows = _页行(d.strftime("%Y-%m-%d"))
    if not rows:
        return None
    号 = str(会话 or "").strip().lower()
    if 号 and (re.match(r"^ac0{4}[0-9a-f]{2}$", 号) or re.match(r"^\d{4}-\d{2}-\d{2}$", 号)):
        # 来源类（ac…：常设／规则／抽屉）和日期名文件不是会话记录，页里没有它们的页。
        # 拿会话页去判它们的空壳，只会把整段正文误挡出库（2026-11-17 复审：70 个文件里
        # 14 个 ac…、13 个日期名，都对不上会话页）。
        return None
    if 号:
        用 = [r for r in rows if r["会话"] == 号]
        if not 用:
            # 这个会话在这一天没有自己的页：判不了就不拦。以前这里回退成全部页，
            # 等于拿同一时刻别人会话的页去挡它的正文——那是拿别人的空壳判它。
            return None
    else:
        用 = rows
    包 = [r for r in 用 if r["起"] <= t <= r["止"]]
    if 包:
        r = max(包, key=lambda x: (x["起"], x["止"]))
        return {"天": r["天"], "起点": r["起点"], "页名": r["页名"], "会话": r["会话"],
                "兜底": False}
    前 = [r for r in 用 if r["起"] <= t]
    if 前:
        r = max(前, key=lambda x: (x["起"], x["止"]))
        return {"天": r["天"], "起点": r["起点"], "页名": r["页名"], "会话": r["会话"],
                "兜底": True}
    return None


def _带日期(值):
    """起/止 是不是写成了带日期的样子（"YYYY-MM-DD HH:MM"）。

    带日期就是写死了哪一天，不许替它猜次日；只写钟点时才有「次日」这回事。
    """
    if isinstance(值, datetime.datetime):
        return True
    return bool(re.match(r"\s*\d{4}-\d{1,2}-\d{1,2}", _字(值, "起止")))


def _秒(ms):
    """毫秒时间戳 -> 本地 "HH:MM:SS"。"""
    try:
        return datetime.datetime.fromtimestamp((ms or 0) / 1000, TZ).strftime("%H:%M:%S")
    except (OverflowError, OSError, ValueError, TypeError):
        return "00:00:00"


def _毫秒(刻):
    """datetime → 整数毫秒。整算，不走 `.timestamp()*1000` 那趟浮点（差 1 毫秒就差一条记录）。"""
    return (刻 - _纪元) // datetime.timedelta(milliseconds=1)


def _毫秒刻(ms):
    """整数毫秒 → 东八区 datetime（秒与毫秒分开加，不经过浮点）。"""
    秒, 毫 = divmod(int(ms), 1000)
    return datetime.datetime.fromtimestamp(秒, TZ) + datetime.timedelta(milliseconds=毫)


def _页头(天字, 段号, 起, 止, 会话):
    """页头：`2026-11-17 A 00:11:23–01:50:04 · 会话 aef2fa70`。

    # DECISION: 页头带段号与秒、止取真末 | when: 2026-11-18 | cause: 木木 11-18 03:10 定第二条：段号写在日期后面、跟轴行首那个字母对齐；起是刀那一刻、止是真末（不是下一刀）；跨零点两个日期都写全；毫秒往下只截断
    # DECISION: 页头那个号由调用方从轴取来传入 | when: 2026-11-19 | cause: 号只从轴出（单子-v2 口径四）：页和段表都是领证方；段表只是把轴号投影出来，页不许自己再算一遍（2026-11-20 T14 已取代：号先由轴交给页，此后页是号的主人、轴上那一行降为抄本）

    起止都先截到秒（截断，不四舍五入）。止跨到别的日期时，止那一半写全 `YYYY-MM-DD HH:MM:SS`；
    没跨就只写 `HH:MM:SS`。页头那个号由调用方传入：生产路径上它已经是从页自己那一份拿的
    （T14 之后页是号的主人，轴上那一行是抄本）；`切段` 按任意窗口切、没有对应的段行，
    就不写那一格。页不许自己另算一个号。
    """
    起秒 = 起.replace(microsecond=0)
    止秒 = 止.replace(microsecond=0)
    if 止秒.date() != 起秒.date():
        止字 = 止秒.strftime("%Y-%m-%d %H:%M:%S")
    else:
        止字 = 止秒.strftime("%H:%M:%S")
    号字 = ("%s " % 段号) if 段号 else ""
    return "%s %s%s–%s · 会话 %s" % (起秒.strftime("%Y-%m-%d"), 号字,
                                    起秒.strftime("%H:%M:%S"), 止字, 会话)


def _正文(content):
    """把 content（可能是字符串或块列表）拼成纯文字，跟源件一个口径。"""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    段 = []
    for p in content:
        if isinstance(p, dict) and p.get("type") == "text":
            段.append(p.get("text") or "")
    return "".join(段)


def _头(s, n=90):
    return re.sub(r"\s+", " ", s).strip()[:n]


def _同会话(轴的, 号):
    a, b = 轴的.lower(), 号.lower()
    return a.startswith(b) or b.startswith(a)


# ---------------------------------------------------------------- 找日志 / 读日志

def _会话根(会话目录):
    """会话日志在 DSH 家目录的 .dsh\\sessions 下（不跟工作区走）。

    位置一律问 路径.会话()，这里不许自己拼 ~ 和目录名——换机器、换家目录那一句就断。
    调用方也可以用 会话目录 指到别处。
    """
    if 会话目录 is None:
        return str(路径.会话())
    字 = _字(会话目录, "会话目录").strip()
    if not 字:
        return str(路径.会话())
    return os.path.abspath(os.path.expanduser(字))


def 找日志(会话号, 会话目录=None):
    """按会话号（前缀即可）找 session.v4.jsonl.zstd。

    精确目录名 `session-<号>` 优先；前缀同时命中好几条会话时**报出来**，不静默挑最新的一份
    （2026-12-03 全审第 3 条：原来同前缀多份就按 mtime 静默选，选错了没人知道）。
    """
    号 = _会话号(会话号)
    底 = _会话根(会话目录)
    if not os.path.isdir(底):
        raise FileNotFoundError("会话日志目录不在：%s。一般它在 %s；"
                                "也可以用 会话目录=\"…\" 指到别处" % (底, 路径.会话()))
    命中 = []
    花样们 = (os.path.join(底, "*", "session-%s" % 号, "session.v4.jsonl.zstd"),
              os.path.join(底, "*", "session-%s*" % 号, "session.v4.jsonl.zstd"))
    for 花样 in 花样们:
        命中 = glob.glob(花样)
        if 命中:
            break
    if not 命中:
        raise FileNotFoundError("按会话号 %s 在 %s 下找不到 session.v4.jsonl.zstd；"
                                "给个会话号前缀，或者直接把日志路径传进来（日志=\"…\"）" % (号, 底))
    命中 = sorted(set(命中))
    # 精确目录名优先：`session-<号>` 就是这一条会话，不跟前缀撞。
    精确 = [p for p in 命中
            if os.path.basename(os.path.dirname(p)) == "session-%s" % 号]
    候选 = 精确 if len(精确) == 1 else 命中
    if len(候选) > 1:
        raise ValueError(
            "会话号 %s 命中多份 session.v4.jsonl.zstd，不替你挑最新的一份：\n%s\n"
            "把会话号写全，或直接把日志路径传进来（日志=\"…\"）"
            % (号, "\n".join("  " + p for p in 候选)))
    return 候选[0]


def _读对(路):
    """流式读一遍日志，只拿 (seq, time)，顺带核 seq 与时间同序。"""
    zstd = _zstd模块()
    if zstd is None:
        raise ValueError("这台机器没装 zstandard，解不开 .zstd 会话日志；先装 zstandard")
    seq_re = re.compile(rb'"seq"\s*:\s*(\d+)')
    t_re = re.compile(rb'"time"\s*:\s*(\d{10,16})')
    # 2026-11-15：turn/step 只拿来判「这两条是不是同一拍」，不进返回值——
    # 返回值仍是 (seq, time)，_窗口 那套一个字不动。
    turn_re = re.compile(rb'"turn"\s*:\s*(\d+)')
    step_re = re.compile(rb'"step"\s*:\s*(\d+)')
    对 = []
    组 = {}
    try:
        with open(路, "rb") as fh:
            with zstd.ZstdDecompressor().stream_reader(fh) as rd:
                stream = io.TextIOWrapper(rd, encoding="utf-8", errors="replace")
                for 行 in stream:
                    if not 行.strip():
                        continue
                    b = 行.encode("utf-8", "replace")
                    m1, m2 = seq_re.search(b), t_re.search(b)
                    if not m1 or not m2:
                        continue
                    seq = int(m1.group(1))
                    对.append((seq, int(m2.group(1))))
                    m3, m4 = turn_re.search(b), step_re.search(b)
                    组[seq] = (int(m3.group(1)), int(m4.group(1))) if (m3 and m4) else None
    except Exception as e:  # 解压/读盘出岔子也不许崩，翻译成人话
        raise ValueError("读日志失败：%s（%s）" % (路, e)) from None
    对.sort()
    for i in range(1, len(对)):
        if 对[i][1] < 对[i - 1][1]:
            # 同一 turn + step 里的那两条（一条回复 + 它自己发起的那次工具调用）是同一拍写的一对，
            # 时间戳差一两毫秒、先后略倒，不算时间轴乱了——照它切也不会错位（窗口按分钟算）。
            # 只放这一种；跨步骤的倒序照旧整份拒绝，别把真乱序也放过去。
            前组, 后组 = 组.get(对[i - 1][0]), 组.get(对[i][0])
            if 前组 is not None and 前组 == 后组:
                continue
            raise ValueError("会话日志的 seq 跟时间不同序（%s -> %s），照它切会切歪：%s"
                             % (对[i - 1], 对[i], 路))
    return 对


class _日志表:
    """一个会话一份 (seq, time) 表。一天里同一会话几十段，只读一遍。"""

    def __init__(self):
        self._表 = {}

    def 取(self, 号, 会话目录, 日志=None):
        键 = (号, os.path.abspath(os.path.expanduser(_字(日志, "日志"))) if 日志 else "")
        if 键 not in self._表:
            路 = 键[1] or 找日志(号, 会话目录)
            if not os.path.isfile(路):
                raise FileNotFoundError("会话日志不在：%s。检查路径；或者改用 会话号 让库自己找" % 路)
            self._表[键] = (路, _读对(路))
        return self._表[键]


class 空窗(ValueError):
    """这一段在自己的会话日志里一个 seq 都没有：是空档，不是错。

    它是 ValueError 的一种，别处照旧当「切不出来」处理；只有 切一天 碰上轴上写着
    「这段时间没有对话」的那一行（段["无对话"]）时，才把它当合法的 0 页（2026-11-13 加）。
    """


class 同秒页(Exception):
    """同一（天、壳、起秒）已经有页了：拦在落盘之前，一个字节都不写。

    木木 2026-11-30 定的口径：同一天、同一个壳、同一个起秒，就是同一段，只许有一张页。
    「已有」＝ 这次新切到的止不比旧页的止长，这一秒什么都不用做；
    「要补页」＝ 新止比旧页长，这一轮不硬盖、也不另开目录；`切段` 接住这一枝会
    直接调 `补页`，补不成才把话喊回去（尾巴交给 补切／人）。
    2026-12-01：尾巴不再交给「下一个人」——`切段` 接住这一枝时直接调 `补页`，
    以旧页为底把尾巴补进去（补页自己做备份、幂等、只动止那一行和页末）。
    """

    def __init__(self, 类, 话, 段名="", 旧止=None, 止效=None, 日路=""):
        super().__init__(话)
        self.类 = 类              # "已有" / "要补页"
        self.话 = 话
        self.段名 = 段名          # 盘上那一页的目录名（同秒的那一张）
        self.旧止 = 旧止          # 旧页的止（datetime，认不出时为 None）
        self.止效 = 止效          # 这次要落到的止（datetime）
        self.日路 = 日路          # 已经读开的那份会话日志（补页拿去复用，少找一次）


def _窗口(对, 起, 止, 下一段起=None, 含止=True, 止毫秒=None):
    """算这一段的 (lo, hi) seq 窗口。

    窗口只划「这一段能看多远」：有下一段就取到它的起点（不含），没有就取到段自己的止。
    它**不是**页的止点——页的止点在 _切 里截到「这一段最后一次真的动过那一刻」（2026-11-15）。

    这两件事 2026-11-15 先被我混成一件了，当天用 15 天的重切抓回来：窗口如果也截到轴的止，
    轴把止写短的那一段（11-08 03:40 轴写 03:57、真话一直到 06:45）后半截真话就整段丢了。
    所以两头分开：窗口取宽，把「止写得比真话短」那部分真话也看见；页的止点取窄，不吃空档。
    宽到下一段起点为止（那是别人先定的界，一秒不许越）。

    2026-11-18：止毫秒 给了就直接拿它当 cut（切一天 从段表拿的是整数毫秒，不再经浮点换一遍）。
    """
    lo_ms = _毫秒(起)
    if 下一段起 is not None:
        cut_ms, 含 = _毫秒(下一段起), False
    else:
        cut_ms, 含 = (int(止毫秒) if 止毫秒 is not None else _毫秒(止)), bool(含止)
    lo = next((s for s, t in 对 if t >= lo_ms), None)
    hi = None
    for s, t in 对:
        if 含 and t > cut_ms:
            continue
        if (not 含) and t >= cut_ms:
            continue
        hi = s
    if lo is None:
        raise 空窗("段起点 %s 以后这个会话里没有记录" % 起.strftime("%m-%d %H:%M:%S"))
    if hi is None:
        raise 空窗("段止点 %s 之前这个会话里没有记录" % 止.strftime("%m-%d %H:%M:%S"))
    if hi < lo:
        raise 空窗("seq 区间为空（%d>%d）：这个会话下一段的起点把整段切掉了" % (lo, hi))
    return lo, hi


def _取记录(路, lo, hi):
    """按 seq 窗口取记录（流式解压），compaction/* 一律不要。"""
    zstd = _zstd模块()
    if zstd is None:
        raise ValueError("这台机器没装 zstandard，解不开 .zstd 会话日志；先装 zstandard")
    seq_re = re.compile(rb'"seq"\s*:\s*(\d+)')
    记 = []
    try:
        with open(路, "rb") as fh:
            with zstd.ZstdDecompressor().stream_reader(fh) as rd:
                stream = io.TextIOWrapper(rd, encoding="utf-8", errors="replace")
                for 行 in stream:
                    if not 行.strip():
                        continue
                    m = seq_re.search(行.encode("utf-8", "replace"))
                    if not m:
                        continue
                    s = int(m.group(1))
                    if s < lo or s > hi:
                        continue
                    try:
                        条 = json.loads(行)
                    except Exception:
                        continue
                    if not isinstance(条, dict):
                        continue
                    if str(条.get("type", "")).startswith("compaction/"):
                        continue
                    记.append(条)
    except Exception as e:
        raise ValueError("读日志失败：%s（%s）" % (路, e)) from None
    记.sort(key=lambda o: (o.get("time") or 0, o.get("seq") or 0))
    return 记


# ---------------------------------------------------------------- 三份的原料

def _动过(条):
    """这一条算不算「真的动过」：木木开口、我回正文、我思考。

    # DECISION: 判据从 _收 里抽出来成一个函数 | when: 2026-11-18 | cause: 段表要按「最后一次真动过」算每段真末，又只能扫一遍日志；判据抄一份出去就是两份事实，抽出来两边调同一个
    """
    类型 = 条.get("type")
    数据 = 条.get("data") or {}
    if 类型 == "user/message":
        kind = (数据.get("source") or {}).get("kind") or "(none)"
        文 = _正文(数据.get("content")).strip()
        if not 文 or 归属.is_subagent(文):
            return False
        标 = 显示.get(kind)
        return bool(标 and 归属.is_human(kind, 文))
    if 类型 == "assistant/message":
        块们 = (数据.get("message") or {}).get("content") or []
        for p in 块们:
            if not isinstance(p, dict):
                continue
            if p.get("type") == "text" and (p.get("text") or "").strip():
                return True
            if p.get("type") == "reasoning" and (p.get("text") or "").strip():
                return True
    return False


def _收(行们):
    """分三堆：对话条、思考块、非木木来源（附表）。归属判据来自 归属，跟源件一个口径。

    第四个返回值是「最后一次真动过那一刻」（毫秒，没动过给 0）：
    木木说话了，或者我回了正文／想过，才算动过。系统注入、工具回执、子代理回执不算——
    它们只把页撑长，不把对话撑长（2026-11-15 木木：虚胖的解法和「段尾截到最后一次真动过」
    是同一句话，早讲过很多次）。
    """
    对话, 思考, 别的 = [], [], []
    真末 = 0

    def _动(o):
        nonlocal 真末
        try:
            真末 = max(真末, int(o.get("time") or 0))
        except (TypeError, ValueError):
            pass

    for o in 行们:
        类型 = o.get("type")
        数据 = o.get("data") or {}
        ts = _秒(o.get("time") or 0)
        seq = o.get("seq")
        if 类型 == "user/message":
            kind = (数据.get("source") or {}).get("kind") or "(none)"
            文 = _正文(数据.get("content")).strip()
            if not 文:
                别的.append((ts, seq, kind, "(空)"))
                continue
            if 归属.is_subagent(文):
                # 2026-11-15：子代理回执不进页、也不进附表（跟 V2 旧件 旧\pages.py:320-326 同一条）：
                # 它的落点只有隔离语料→小库，页里再列一行就是第二个落点。
                continue
            标 = 显示.get(kind)
            if 标 and 归属.is_human(kind, 文):
                对话.append((ts, seq, "**%s 木木 [%s]**\n\n%s" % (标, ts, 文)))
            else:
                注 = "（kind=user，但正文是系统注入）" if (标 and 归属.is_program(文)) else ""
                别的.append((ts, seq, kind + 注, _头(文)))
        elif 类型 == "assistant/message":
            块们 = (数据.get("message") or {}).get("content") or []
            文字 = []
            for i, p in enumerate(块们, 1):
                if not isinstance(p, dict):
                    continue
                if p.get("type") == "text":
                    s = (p.get("text") or "").strip()
                    if s:
                        文字.append(s)
                elif p.get("type") == "reasoning":
                    s = p.get("text") or ""
                    if not s.strip():
                        continue
                    思考.append((ts, seq, i,
                               "**思考 [%s] seq %s · 块 %d**\n\n%s" % (ts, seq, i, s.strip())))
            if 文字:
                对话.append((ts, seq, "**二夏 [%s]**\n\n%s" % (ts, "\n\n".join(文字))))
        if _动过(o):
            _动(o)
    return 对话, 思考, 别的, 真末


def _接力目录():
    return os.fspath(路径.接力())


def _交接段(路):
    """交接文档里那一截：从「## Task state」（没有就「## 现在停在哪儿」）到下一个「## 」。"""
    try:
        行们 = io.open(路, encoding="utf-8").read().split("\n")
    except Exception as e:
        raise ValueError("读接力文件失败：%s（%s）" % (路, e)) from None
    起 = None
    for 头 in 交接段头们:
        起 = next((i for i, 行 in enumerate(行们) if 行.startswith(头)), None)
        if 起 is not None:
            break
    if 起 is None:
        return "\n".join(行们).strip()
    止 = next((i for i in range(起 + 1, len(行们)) if 行们[i].startswith("## ")), len(行们))
    return "\n".join(行们[起:止]).strip()


def _挑接力(接力, 段末ms):
    """挑这一段的接力，回 (路径, 文本) 或 (None, None)。

    默认到 场地\\handover\\ 里挑：文件名开头是 UTC 时间戳，取「不晚于段末 +2 分钟」里最新的那份
    （源件就是这么挑的，不是按 记忆\\接力.md 的标题时间）。
    给了 接力 就直接用那一份、不看时间；不存在就当这一段没有接力。
    """
    if 接力 is not None:
        return (接力, _交接段(接力)) if os.path.isfile(接力) else (None, None)
    最优 = None
    for 路 in glob.glob(os.path.join(_接力目录(), "*.md")):
        m = 接力文件名_re.match(os.path.basename(路))
        if not m:
            continue
        try:
            刻 = datetime.datetime(*[int(x) for x in m.groups()[:6]], tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
        ms = int(刻.timestamp() * 1000)
        if ms <= 段末ms + 120000 and (最优 is None or ms > 最优[0]):
            最优 = (ms, 路)
    if 最优 is None:
        return None, None
    return 最优[1], _交接段(最优[1])


def _接力正文(路, 文本):
    """接力页的正文行。

    源件那份四块合一里「没有接力」这句会出现两遍（出处那行、正文那行各一遍），那是它先拼一张
    样品单再切回来留下的副产物；三份页本身没这个必要，所以这里只写一遍，这一处是故意不照抄的。
    """
    if not 路:
        return [NO_RLY]
    try:
        相对 = os.path.relpath(路, str(路径.根())).replace("/", "\\")
    except ValueError:
        相对 = os.path.basename(路)
    return ["出处：`%s`，取其中的交接段。" % 相对, "", 文本]


# ---------------------------------------------------------------- 三份正文

def _对话正文(对话):
    """对话页的正文行：只有原话（木木 + 二夏）。

    源件那份四块合一的样品单里还有一张「非木木来源」附表，但它挂在第四块后面（H_APP 之后），
    而三份页只取 H_DLG→H_THK、H_THK→H_RLY、H_RLY→H_APP 三刀——附表一刀都没进，
    三份页里从来就没有它（真页也是这样）。所以这里不拼附表；条数只回在返回值里。
    """
    if not 对话:
        return [NO_DLG]
    行们 = []
    for i, 条 in enumerate(对话):
        if i:
            行们.append("")
        行们 += 条[2].split("\n")
    return 行们


def _附表(别的):
    """对话页末尾那张「非木木来源」表：正文照 V2（旧\\pages.py:471-478）一字不差。

    列是 时间 | seq | kind | 开头 90 字（旧\\pages.py:115 的 head、:317、:332）。
    子代理回执不在这张表里——_收() 已经把它踢掉，跟 V2 一个口径。
    """
    标题 = ("附：非木木来源的记录（系统注入等，不算原话）" if 别的
            else "附：本段没有非木木来源的记录")
    行们 = ["", "---", "", 标题, "",
            "这些是日志里的 user/message，但不是木木说的话：kind 是系统注入等；"
            "都不计入上面的原话。子代理的结束回执不列在这里——它只进隔离语料和小库。", ""]
    if 别的:
        行们 += ["| 时间 | seq | kind | 开头 |", "| --- | --- | --- | --- |"]
        行们 += ["| %s | %s | %s | %s |" % (ts, seq, k, h.replace("|", "｜"))
                 for ts, seq, k, h in 别的]
    return "\n".join(行们)


def _思考正文(思考):
    if not 思考:
        return [NO_THK]
    行们 = []
    for i, 条 in enumerate(思考):
        if i:
            行们.append("")
        行们 += 条[3].split("\n")
    return 行们


def _页文本(头, 注, 正文):
    行们 = [头, ""]
    if 注:
        行们 += [注, ""]
    行们 += 正文
    return "\n".join(行们).rstrip("\n") + "\n"


def 拼三份(对话, 思考, 接力, 头, 注=None):
    """拼三份页的正文：给原料和抬头，回 {"对话": 文本, "思考": 文本, "接力": 文本}。

    对话、思考 是 _收() 分出来的那两堆；接力 是 (路径, 文本) 这一对（没有就 (None, None)）；
    头 是三份共用的抬头行；注 是按类给的说明行（{"对话": …, "思考": …, "接力": …}），
    不给就按这一份的口径自己挑：有对话才写对话的说明，思考同理，接力那份一直写。
    三份都带结尾换行，正文顺序跟源件一字不差。
    """
    注们 = dict(注 or {})
    接力路, 接力文本 = 接力 if 接力 else (None, None)
    return {
        "对话": _页文本(头, 注们.get("对话", NOTE_DLG if 对话 else ""), _对话正文(对话)),
        "思考": _页文本(头, 注们.get("思考", NOTE_THK if 思考 else ""), _思考正文(思考)),
        "接力": _页文本(头, 注们.get("接力", NOTE_RLY), _接力正文(接力路, 接力文本)),
    }


# ---------------------------------------------------------------- 落盘：只写不盖

def _写页(路, 文本):
    """写一份页：同目录临时文件 + 原子占位。回 "写了" / "已有"（绝不覆盖）。"""
    if os.path.exists(路):
        return "已有"
    目录 = os.path.dirname(os.path.abspath(路))
    os.makedirs(目录, exist_ok=True)
    临 = os.path.join(目录, ".%s.tmp-%d" % (os.path.basename(路), os.getpid()))
    with open(临, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(文本)
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.link(临, 路)          # 目标是已存在时原子失败——这是「只写不盖」的真闸
    except FileExistsError:
        os.unlink(临)
        return "已有"
    except OSError:
        if os.path.exists(路):   # 文件系统不支持硬链接时退回「先查再换名」
            os.unlink(临)
            return "已有"
        os.replace(临, 路)
        return "写了"
    else:
        os.unlink(临)
        return "写了"


# ---------------------------------------------------------------- 切一段（内部）

def _切料(天字, 起, 止, 号, 会话目录, 日志, 含止, 下一段起, 段名, 表单,
          止毫秒=None):
    """读日志、算窗口、收三堆、把止截到真末——**不落盘、不判同秒**。

    `_切` 拿它去落新页，`补页` 拿它去比旧页多出来的尾巴；两边共用这一份，
    不另写一套读日志／拼正文。这里一个字都不写盘，日志按 `表单`（`_日志表`）缓存。

    回 {路, lo, hi, 行们, 对话, 思考, 别的, 真末, 止效, 段名}。
    """
    路, 对 = 表单.取(号, 会话目录, 日志)
    lo, hi = _窗口(对, 起, 止, 下一段起, 含止, 止毫秒)
    行们 = _取记录(路, lo, hi)
    if not 行们:
        raise ValueError("seq 窗口 %d-%d 里一条记录都没取到：%s" % (lo, hi, 路))
    # 先认「最后一次真的动过」在哪：木木开口／我回正文／我思考都算，系统注入与工具回执不算。
    对话, 思考, 别的, 真末 = _收(行们)
    止效 = 止
    if 真末 and 真末 > _毫秒(起):
        止效 = _毫秒刻(真末)
        行们 = [o for o in 行们 if int(o.get("time") or 0) <= 真末]
        对话, 思考, 别的, _末 = _收(行们)
        旧尾, 新尾 = 止.strftime("%H.%M"), 止效.strftime("%H.%M")
        if 旧尾 != 新尾:
            # 段名 = 起.HH.MM-止.HH.MM[-会话号]；只换中间那段「止」，撞名后缀一个字不动
            块 = 段名.split("-")
            if len(块) >= 2:
                块[1] = 新尾
                段名 = "-".join(块)
    return {"路": 路, "lo": lo, "hi": hi, "行们": 行们,
            "对话": 对话, "思考": 思考, "别的": 别的, "真末": 真末,
            "止效": 止效, "段名": 段名}


def _切(天字, 起, 止, 号, 会话目录, 日志, 落盘根, 接力, 含止, 下一段起, 段名, 表单,
        段号=None, 止毫秒=None, 同秒拦=False):
    """切一段并落三份页。回 (页们, 段信息, 原料计数)。

    2026-11-15 改：页的止点不再照轴上那个止直接切，而是截到「这一段最后一次真的动过那一刻」
    （木木 11-09 05:14 定的老解法）。轴上那个止是落轴时写的压缩钟点，常把几个钟头的空白
    也算在段里；页跟着它切就是虚胖。止点、页名、抬头三处一起用真末，页名跟内容就不再脱节。
    一条真话都没有的段（纯注入／空段）不编：止照轴上的，内容只剩附表。

    2026-11-18 第十五件：多了 段号（只 切一天 有，写进页头）和 止毫秒（切一天 从段表拿的整数
    毫秒；给了它，窗口和「真末比较」都不再经 `.timestamp()*1000`）。切一天 传进来的 止 已经是
    真末，所以这段里的「再截一次真末」对它是空操作；切段 传的是任意止，照旧截。

    2026-11-30：多了 同秒拦（只 切段 传 True）。落盘前按（天、壳、起秒）先看这一秒有没有页：
    没有照落；有且新止 <= 旧止 → 抛 同秒页("已有")；有且新止更长 → 抛 同秒页("要补页")。
    切一天 不传，行为一个字不动（它按段表一段一张，目录名本来就唯一）。
    2026-12-01：读日志／收三堆／截真末抽进 `_切料`，`补页` 跟这里吃同一份，不另写解析。
    """
    料 = _切料(天字, 起, 止, 号, 会话目录, 日志, 含止, 下一段起, 段名, 表单,
               止毫秒=止毫秒)
    路 = 料["路"]
    对话, 思考, 别的 = 料["对话"], 料["思考"], 料["别的"]
    真末, 止效, 段名 = 料["真末"], 料["止效"], 料["段名"]
    行们 = 料["行们"]
    # 同起秒只许有一张页（木木 2026-11-30 定的口径）：落盘前先按（天、壳、起秒）看一眼。
    # 到这儿 止效／段名 都已定下（真末截过了），比的才是「真要写下去的那个止」，不是刀口那个止。
    if 同秒拦:
        旧名, 旧头, 旧因 = _找这一页(天字, _毫秒(起), 号[:8], os.path.dirname(落盘根))
        if 旧头 is not None:
            旧止 = _毫秒刻(int(旧头["止秒"]) * 1000)
            新止 = 止效.replace(microsecond=0)   # 页头只写到秒，比也在秒上比（别拿毫秒去比出假「更长」）
            if 新止 <= 旧止:
                raise 同秒页("已有", "已有（起秒相同）", 旧名, 旧止, 新止, 日路=路)
            raise 同秒页("要补页",
                         "这一秒有页、止只到 %s，这次切到 %s，要补页"
                         % (_秒字(旧止), _秒字(新止)), 旧名, 旧止, 新止, 日路=路)
        if 旧因 and "同一秒同壳落了" in 旧因:
            # 旧伤（同一秒已经两张以上）：绝不写第三张；话喊回去，交给人核。
            raise 同秒页("要补页", "%s；不写第三张，要人核" % 旧因, "", None, 止效, 日路=路)
    接力路, 接力文本 = _挑接力(接力, 行们[-1].get("time") or 0)
    sid8 = 号[:8]
    头 = _页头(天字, 段号, 起, 止效, sid8)
    目录 = os.path.join(落盘根, 段名)
    文本们 = 拼三份(对话, 思考, (接力路, 接力文本), 头)
    # 2026-11-15：对话页末尾接上「非木木来源」附表（原来只算条数、不落字，见 _附表）
    文本们["对话"] = 文本们["对话"].rstrip("\n") + "\n" + _附表(别的) + "\n"
    页们 = []
    for 类 in ("对话", "思考", "接力"):
        文件 = os.path.join(目录, "%s-%s.md" % (段名, 类))
        文本 = 文本们[类]
        页们.append({"段": 段名, "类": 类, "会话": sid8, "文件": 文件,
                    "字": len(文本), "写": _写页(文件, 文本)})
    段信息 = {"段": 段名,
             "起": 起.replace(microsecond=0).strftime("%H:%M:%S"),
             "止": 止效.replace(microsecond=0).strftime("%H:%M:%S"),
             "止毫": _毫秒(止效),
             "会话": sid8, "页数": len(页们), "字": sum(p["字"] for p in 页们),
             "接力": bool(接力路), "问题": ""}
    return 页们, 段信息, {"记录": len(行们), "对话条": len(对话), "思考块": len(思考),
                       "接力块": 1 if 接力路 else 0, "非木木来源": len(别的), "日志": 路}


# ---------------------------------------------------------------- 对外：切一段

def 切段(天, 会话号, 起, 止, 会话目录=None, 日志=None, 落盘=None, 接力=None, 含止=True,
         段号="", 止毫秒=None):
    """切一段：给天 + 会话号 + 起止，落三份原文页，返回页在哪、各多少字。

    起止只写 "HH:MM" 就按 天 那天算；写成 "YYYY-MM-DD HH:MM" 就按写的那天算。
    跨零点：止只写钟点又早于起（"23:50" → "00:31"），止按次日算——窗口从当天起点算到次日止点。
    含止=True 时止点那一秒的记录也算这一段（这个会话的最后一段就这么切）。

    `段号`（2026-11-20 T13）：那条路原来不写页头的号。现在页是号的主人，单段切也得把号写进去。
    调用方给就用；没给就问一次（此刻轴上那一行就是它出生时领的号，见 `问号`）——**不按序编**，
    问不到就留空，页头那一格空着也比写个假号强。

    2026-11-30（木木定的口径）：同一天、同一个壳、同一个起秒，就是同一段，只许有一张页。
    落盘前先看这一秒有没有页：没有照落；有、这次止没更长 → 回「已有（起秒相同）」，
    一个字节不写（`问题` 里就是这句话，`同一秒`＝"已有"）；有、这次止更长 → 不硬盖、
    不另开目录，先看一眼能不能补：能补就当场以旧页为底补尾巴（`补页`），
    补成了回正常结果（`同一秒` 空、`补页` 带明细）；补不成才回
    「这一秒有页、止只到 X，这次切到 Y，要补页」（`同一秒`＝"要补页"），并把原因带上。

    2026-12-05：多了 `止毫秒`（切页那条路的末拍本来就带毫秒）。给了它，窗口上界就
    直接用毫秒，不再先经 `时刻()` 截成整秒——页尾少一条的根就在那一次截断（末拍
    16:33:40.977 被截成 16:33:40.000，`t > cut_ms` 正好把 977 毫秒里的最后一条排掉）。
    不给＝照旧从字符串还原，老调用一个字不动。

    2026-12-10：返回里多了「判」（`抄页起止` 算出的门一结果，字典或 None）和「段起毫秒」
    （这一段的起，毫秒）——判配对的结果原来在这一层被吞掉，压迹那头拿不到「配没配上」。
    """
    天字 = _天(天)
    号 = _会话号(会话号)
    起刻 = _时刻(起, 天字, "起")
    止刻 = _时刻(止, 天字, "止")
    # 跨零点（2026-11-13 修的真口子）：止只写钟点、又早于起，那个止就是次日的钟点
    # ——轴上的 `23:50-00:31` 就是这么一行。只折算「止早于起」这一种；带日期写死的止不猜，
    # 也绝不拿它去碰「段止点 = 同会话下一段起点（不含）」那条口径（那条在 _窗口 里，一个字没动）。
    if 止刻 < 起刻 and not _带日期(止):
        止刻 = 止刻 + datetime.timedelta(days=1)
    if 止刻 <= 起刻:
        raise ValueError("区间倒了或为空：%s → %s；止要在起之后"
                         % (起刻.strftime("%H:%M:%S"), 止刻.strftime("%H:%M:%S")))
    段号字 = (段号 or "").strip().upper()
    if 段号字 and not re.match(r"^[A-Z]+$", 段号字):
        raise ValueError("段号 只能是字母（A／Z／AA 这种），给的是 %r" % 段号)
    if not 段号字:
        _号, _源 = 问号(天字, _毫秒(起刻), 号)
        段号字 = _号 if _源 in ("轴", "轴·分钟", "页") else ""
    根 = (os.path.join(_路径(落盘, "落盘"), 天字) if 落盘 is not None
          else os.path.join(str(路径.记忆()), 天字))
    接力路 = _路径(接力, "接力") if 接力 is not None else None
    段名 = "%s-%s" % (起刻.strftime("%H.%M"), 止刻.strftime("%H.%M"))
    try:
        页们, 段信息, 料 = _切(天字, 起刻, 止刻, 号, 会话目录, 日志, 根, 接力路,
                            bool(含止), None, 段名, _日志表(), 段号=段号字, 同秒拦=True,
                            止毫秒=止毫秒)
    except 同秒页 as e:
        # 2026-12-01：同起秒、新真末更长——不再只喊「要补页」就撒手。
        # 拿旧页当底当场补一次；补页 自己会备份、幂等、算不出就回原因。
        补 = None
        if e.类 == "要补页" and e.段名:
            try:
                补 = 补页(天字, 号, 起刻, 止=止刻, 止毫秒=止毫秒, 会话目录=会话目录,
                          日志=(e.日路 or 日志), 落盘=落盘,
                          页根=(os.path.dirname(根) if 落盘 is not None else None),
                          备份根=(os.path.join(str(落盘), "_补页备份")
                                  if 落盘 is not None else None))
            except Exception as ex:  # noqa: BLE001 —— 补页出岔子也不许把切段带崩
                补 = {"补": "算不出",
                      "话": "补页出岔子：%s: %s" % (type(ex).__name__, ex)}
            if 补.get("补") in ("补了", "已经补过"):
                return {"天": 天字, "段名": 补.get("段名") or e.段名, "号": 段号字,
                        "起": 起刻.replace(microsecond=0).strftime("%H:%M:%S"),
                        "止": 补.get("新止") or (e.止效 or 止刻).replace(
                            microsecond=0).strftime("%H:%M:%S"),
                        "会话": 号[:8],
                        "目录": (os.path.dirname(补["页"][0]["文件"])
                                 if 补.get("页") else ""),
                        "页": 补.get("页") or [], "切了几页": 0, "同一秒": "",
                        "旧止": (e.旧止.replace(microsecond=0).strftime("%H:%M:%S")
                                 if e.旧止 else ""),
                        "补页": 补, "问题": 补.get("问题") or [],
                        "判": 补.get("判"), "段起毫秒": 补.get("段起毫秒"),
                        "记录": 补.get("记录", 0), "对话条": 补.get("对话条", 0),
                        "思考块": 补.get("思考块", 0), "接力块": 0,
                        "非木木来源": 补.get("非木木来源", 0),
                        "日志": 补.get("日志", "")}
            # 补不成：把补页给的原因并进那句「要补页」，让欠账看得见为什么补不动。
            e.话 = "%s；补页没成：%s" % (e.话, 补.get("话") or "没给原因")
        # 这一秒已经有页了：页、轴、号一个字节都不写，只把话带回去。
        return {"天": 天字, "段名": e.段名 or 段名, "号": 段号字,
                "起": 起刻.replace(microsecond=0).strftime("%H:%M:%S"),
                "止": (e.止效 or 止刻).replace(microsecond=0).strftime("%H:%M:%S"),
                "会话": 号[:8], "目录": "", "页": [], "切了几页": 0,
                "同一秒": e.类,
                "旧止": e.旧止.replace(microsecond=0).strftime("%H:%M:%S") if e.旧止 else "",
                "补页": 补, "问题": [e.话], "记录": 0, "对话条": 0, "思考块": 0,
                "接力块": 0, "非木木来源": 0, "日志": ""}
    except 空窗 as e:
        # 对外只抛 ValueError（册的老合同）：空窗 是它的子类，换成本名再抛，
        # 免得外面按类型名判的人拿到一个没见过的名字。切一天 认空档走的是里面的路。
        raise ValueError(str(e)) from None
    问题 = [段信息["问题"]] if 段信息["问题"] else []
    # 判／段起毫秒：门一（判配对）的结果从 抄页起止 原样带出去（压迹 要按它决定叫不叫门二）。
    判, 段起毫秒 = None, _毫秒(起刻)
    # 页后回填（2026-11-20 第二件）：生产这条路是压迹走的——它调 切一段，不调 切一天，
    # 所以这一钩必须挂在这儿，否则「页切出来了、轴上还挂着钟末拍」永远没人补。
    # 门和 切一天 那边一样：只有正路（落盘=None）才动轴，桩测的临时根一个字不碰生产轴。
    if 落盘 is None:
        抄 = _页后抄轴(天字, _毫秒(起刻), 段信息.get("止毫"), 号,
                       段号=段号字, 名=段信息["段"])
        问题 += 抄.get("问题") or []
        判, 段起毫秒 = 抄.get("判"), 抄.get("段起毫秒")
        # 页归天之后（2026-11-21 T21）：页头还空着号（有页无轴）→ 页自己走三道闸领一个。
        # 只有正路（落盘=None）才走；桩测的临时根一个字不碰生产页、生产轴。
        if not 段号字:
            领 = _页后领号(天字, _毫秒(起刻), 号, 段信息["段"], os.path.dirname(根))
            if 领.get("号"):
                段号字 = 领["号"]
            问题 += 领.get("问题") or []
    # 这里不放箱（2026-11-15，2026-11-20 补一句）：段号现在有了，但放箱仍旧只走 切一天。
    # 箱子是压缩的防重复闸，跟着压缩那道门走；单段切把箱子抢了，压缩那道门就少一层防重。
    # 所以单段路只写页头，不落箱。
    return {"天": 天字, "段名": 段信息["段"], "号": 段号字,
            "起": 段信息["起"], "止": 段信息["止"],
            "会话": 段信息["会话"], "目录": os.path.dirname(页们[0]["文件"]),
            "页": 页们, "切了几页": len(页们), "问题": 问题,
            "判": 判, "段起毫秒": 段起毫秒,
            "记录": 料["记录"], "对话条": 料["对话条"], "思考块": 料["思考块"],
            "接力块": 料["接力块"], "非木木来源": 料["非木木来源"], "日志": 料["日志"]}


# ---------------------------------------------------------------- 对外：补页（2026-12-01）

_补三份类 = ("对话", "思考", "接力")

# 2026-12-01：补页要防两只脚同时踩同一页（压迹常驻 + 人手跑一次）。
# 锁落在**这一页自己的目录旁边**（同一天那层），不放全局、不动 路径.py；
# 锁里写谁／几点／进程号，老过 _补页锁寿 可被接管；放锁核对正文，绝不删后到的那一把。
_补页锁寿 = 1800.0          # 秒；补页正常几秒到几十秒，半小时没动静当残锁
_补页锁名 = ".补页锁-%s-%s"


def _补页锁路(页根, 天字, 起刻, 壳):
    """这一页的补页锁放哪：`<页根>\\<天>\\.补页锁-<起 HH.MM.SS>-<壳 8 位>`。"""
    return os.path.join(str(页根), 天字,
                        _补页锁名 % (起刻.strftime("%H.%M.%S"), str(壳)[:8].lower()))


def _抢补页锁(锁路):
    """O_CREAT|O_EXCL 抢这一页的补页锁：抢到回锁正文（bytes），抢不到回 None，绝不抛。

    锁里写谁（pid／用户／主机）、几点、进程号和一个 nonce。别人拿着、又没老过 _补页锁寿
    → 回 None（调用方说「这一页正有人在补」）。老了先重读一遍、确认还是同一份再删，删掉重抢。
    不建目录：天目录得先有页才存在，调用方确认过才来抢锁。
    """
    正文 = json.dumps({
        "锁": "补页",
        "谁": "pid=%d 用户=%s 主机=%s" % (
            os.getpid(), os.environ.get("USERNAME") or "?",
            os.environ.get("COMPUTERNAME") or "?"),
        "几点": datetime.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"),
        "进程": os.getpid(),
        "nonce": os.urandom(8).hex(),
    }, ensure_ascii=False).encode("utf-8")
    while True:
        try:
            fd = os.open(os.path.abspath(锁路), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                with open(锁路, "rb") as fh:
                    旧 = fh.read()
                龄 = time.time() - os.path.getmtime(锁路)
            except FileNotFoundError:
                continue                     # 刚被别人放掉，马上重抢
            except OSError:
                return None                  # 读不动／没权限：当别人拿着，不去碰它
            if 龄 > _补页锁寿:
                try:
                    with open(锁路, "rb") as fh:
                        旧二 = fh.read()
                    if 旧二 == 旧 and time.time() - os.path.getmtime(锁路) > _补页锁寿:
                        os.remove(os.path.abspath(锁路))
                        continue
                except OSError:
                    pass
            return None
        except OSError:
            return None
        try:
            os.write(fd, 正文)
        finally:
            os.close(fd)
        return 正文


def _放补页锁(锁路, 正文):
    """放自己那一把：正文（含 nonce）一字不差才删；锁被人接管了就一根手指不碰。不抛。"""
    try:
        with open(锁路, "rb") as fh:
            现 = fh.read()
        if 现 == 正文:
            os.remove(锁路)
    except OSError:
        pass


def _补页旧版名(路):
    """这一份页的「旧版」临时位：同目录、点号开头，换名坏了也在原地。"""
    return os.path.join(os.path.dirname(路),
                        ".%s.旧-%d" % (os.path.basename(路), os.getpid()))


def _按旧版恢复(旧版们, 临们):
    """把旧版按 os.replace 盖回原位，顺手清掉临时件；回没恢复成功的清单（空表＝全恢复）。

    逐份干、不抛：一份恢复失败不许把别的也拖住。
    """
    坏 = []
    for 旧, 路 in 旧版们:
        try:
            if not os.path.exists(旧):
                raise OSError("旧版不在了：%s" % 旧)
            os.replace(旧, 路)
        except OSError as e:
            坏.append("%s（%s）" % (路, e))
    for 临, _路 in 临们:
        try:
            if os.path.exists(临):
                os.unlink(临)
        except OSError:
            pass
    return 坏


def _补回(类, 话, **kw):
    """补页 的返回形：补／话／问题 + 明细。调用方只认 `补` 和 `话` 也够。"""
    出 = {"补": 类, "话": 话, "问题": [], "天": "", "段名": "", "起": "",
          "旧止": "", "新止": "", "旧止毫": None, "新止毫": None,
          "尾巴": {"对话": 0, "思考": 0}, "备份": "", "页": [],
          "记录": 0, "对话条": 0, "思考块": 0, "非木木来源": 0, "日志": ""}
    出.update(kw)
    return 出


def _日志界(壳, 起毫):
    """这一壳在 起毫 之后的下一道**刀**（日志界）→ 毫秒；没有下一刀回 None（这一段还开着）。

    只借 段表.界们 扫好的「刀／壳首」表，不碰段表本体、不碰页。读不出来就抛 ValueError：
    补页 见到它就不补——宁可不补，也不猜一个止把下一段的话吃进来。
    """
    try:
        界们 = 段表.界们(壳=壳)
    except Exception as e:  # noqa: BLE001 —— 读不出日志界就是算不出，翻成一句人话
        raise ValueError("%s: %s" % (type(e).__name__, e)) from None
    for b in 界们:
        try:
            秒 = int(b.get("秒") or 0)
        except (TypeError, ValueError):
            continue
        if 秒 <= int(起毫):
            continue
        if (b.get("源") or "") != "刀":
            # 同一壳在 起毫 之后不该再出壳首；真出了也不当界（壳首比刀早，会把段切短）。
            continue
        return 秒
    return None


def _换页头止(首行, 旧头, 新止秒):
    """只换页头那一行的止：日期／号／起／会话原字一个不动。回 (新首行, 新止字)。"""
    左, 隔, 右 = 首行.partition("–")
    if not 隔:
        raise ValueError("页头里没有「–」：%r" % 首行)
    _旧字, 隔2, 会话尾 = 右.partition(" · 会话 ")
    if not 隔2:
        raise ValueError("页头里没有「 · 会话 」：%r" % 首行)
    if 新止秒.date() != 旧头["起"].date():
        新止字 = 新止秒.strftime("%Y-%m-%d %H:%M:%S")
    else:
        新止字 = 新止秒.strftime("%H:%M:%S")
    return 左 + "–" + 新止字 + " · 会话 " + 会话尾, 新止字


def _旧块们(旧文, 类):
    """把旧页正文切成一个个整块（块以 `**` 开头，块内可能自带空行）。

    对话页先去掉页末附表，再去掉上一次补页留下的「（补页：…）」尾行——
    那一行不属于任何一块，留着会让最后一块对不上日志。（2026-12-03 全审第 1 条）
    """
    体 = (旧文 or "").split("\n", 1)
    体 = 体[1] if len(体) > 1 else ""
    if 类 == "对话":
        位 = 体.rfind("\n---\n\n附：")
        if 位 >= 0:
            体 = 体[:位]
    体 = re.sub(r"\n（补页：止由 [^\n]*）[ \t]*\n?$", "", 体)
    体 = 体.rstrip("\n")
    if 类 == "对话":
        头式 = re.compile(r"^\*\*(?:[^\n]*[ 　])?木木 \[\d{2}:\d{2}:\d{2}\]\*\*$"
                          r"|^\*\*二夏 \[\d{2}:\d{2}:\d{2}\]\*\*$")
    else:
        头式 = re.compile(r"^\*\*思考 \[\d{2}:\d{2}:\d{2}\] seq \d+ · 块 \d+\*\*$")
    块们 = []
    for 片 in 体.split("\n\n"):
        if 头式.match(片.split("\n", 1)[0]):
            块们.append(片)
        elif 块们:
            块们[-1] += "\n\n" + 片
    return 块们


def _尾巴按位置(条们, 旧文, 类):
    """按出现位置找出旧页里还没有的尾巴：数每块在旧页里出现过几次，多出来的才算新。

    不拿整页子串判重——整页子串会把「后来重复说过的同一句话」当成旧的丢掉
    （2026-12-03 全审第 1 条）。按块逐个比、按出现次数算，重复几次就补几次。
    """
    旧块们 = _旧块们(旧文, 类)
    旧数 = {}
    for 块 in 旧块们:
        旧数[块] = 旧数.get(块, 0) + 1
    见过 = {}
    出 = []
    for 条 in 条们:
        块 = 条[2] if 类 == "对话" else 条[3]
        第 = 见过.get(块, 0) + 1
        见过[块] = 第
        if 第 > 旧数.get(块, 0):
            出.append(条)
    return 出


def _补尾巴(文, 类, 尾条, 别的):
    """以旧页正文为底，把新尾巴插进去；对话页的附表按新的 别的 重排（旧行是新的前缀）。

    回 (旧首行, 新正文身)。正文身保留旧页的每一行，只在末尾接新块；
    对话页的附表整张换新（旧行一条不丢——调用方先验过旧行都还在新表里）。
    """
    首, 身 = 文.split("\n", 1)
    前 = 身
    标记 = "\n---\n\n附："
    位 = 前.rfind(标记)          # 附表在页末；用最后一次出现，正文里偶尔带了同样的字也不切错
    if 位 >= 0:
        前 = 前[:位]
    前 = 前.rstrip("\n")
    if 尾条:
        块文 = [条[2] for 条 in 尾条] if 类 == "对话" else [条[3] for 条 in 尾条]
        前 += "\n\n" + "\n\n".join(块文)
    if 类 == "对话":
        新身 = 前 + "\n" + _附表(别的) + "\n"
    else:
        新身 = 前 + "\n"
    return 首, 新身


def _备份补页(条目, 备份根, 天字, 段名, 信息):
    """把旧的三份页原样拷进 `补页-<时间>\\`，另写 manifest（原文件、字节、sha256）。

    先备份后写：备份没写成，调用方绝不往下写。回 (备份目录, manifest 路, manifest)。
    """
    根 = 备份根 or str(路径.工作区备份())
    时间 = datetime.datetime.now(TZ).strftime("%Y%m%d-%H%M%S")
    目 = os.path.join(str(根), "补页-%s" % 时间)
    n = 1
    while os.path.exists(目):
        n += 1
        目 = os.path.join(str(根), "补页-%s-%d" % (时间, n))
    os.makedirs(目, exist_ok=True)
    manifest = {"补页": 信息, "记于": 时间, "文件": []}
    for 类, 路 in 条目:
        if not os.path.isfile(路):
            continue
        with open(路, "rb") as fh:
            raw = fh.read()
        sub = os.path.join(目, 天字, 段名)
        os.makedirs(sub, exist_ok=True)
        备份 = os.path.join(sub, "%s-%s.md" % (段名, 类))
        shutil.copy2(路, 备份)
        manifest["文件"].append({"原文件": 路, "字节": len(raw),
                                 "sha256": hashlib.sha256(raw).hexdigest(),
                                 "备份": 备份, "类": 类})
    if not manifest["文件"]:
        raise ValueError("三份页一份都没找到，没东西可备份")
    路 = os.path.join(目, "manifest.json")
    with open(路, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return 目, 路, manifest


def 补页(天, 壳, 起秒, 止=None, 止毫秒=None, 会话目录=None, 日志=None, 落盘=None,
         页根=None, 备份根=None):
    """补这一页缺的尾巴（对外入口）：先抢这一页的补页锁，抢不到就回「这一页正有人在补」。

    锁落在页目录旁边（`记忆\\<天>\\.补页锁-<起 HH.MM.SS>-<壳8>`）：不设全局锁、不动 路径.py。
    锁里写谁／几点／进程号；老过 `_补页锁寿` 可接管；放锁核对正文，不删后到的那一把。
    抢不到锁**一个字节不写**，也不抛栈。真正的活在 `_补页本` 里（参数、返回、语义一字未动）。
    """
    天字 = _天(天)
    try:
        号 = _会话号(壳)
    except ValueError as e:
        return _补回("算不出", "壳 不对：%s" % e)
    sid8 = 号[:8].lower()
    起毫 = _起毫秒(天字, 起秒)
    if 起毫 is None:
        return _补回("算不出", "起秒认不出来：%r" % (起秒,), 天=天字)
    起刻 = _毫秒刻(起毫)
    根 = 页根
    if 根 is None and 落盘 is not None:
        根 = os.path.dirname(os.path.join(_路径(落盘, "落盘"), 天字))
    if 根 is None:
        根 = str(路径.记忆())
    锁路 = _补页锁路(根, 天字, 起刻, sid8)
    参 = dict(止=止, 止毫秒=止毫秒, 会话目录=会话目录, 日志=日志, 落盘=落盘,
              页根=页根, 备份根=备份根)
    if not os.path.isdir(os.path.dirname(锁路)):
        # 天目录都没有，这一页不可能在：不建目录、不落锁，让 _补页本 原样回「没页」。
        return _补页本(天, 壳, 起秒, **参)
    锁 = _抢补页锁(锁路)
    if 锁 is None:
        return _补回("忙", "这一页正有人在补（锁在 %s），不写盘" % 锁路,
                     天=天字, 起=_秒字(起刻), 锁路=锁路)
    try:
        return _补页本(天, 壳, 起秒, **参)
    finally:
        _放补页锁(锁路, 锁)


def _补页本(天, 壳, 起秒, 止=None, 止毫秒=None, 会话目录=None, 日志=None, 落盘=None,
          页根=None, 备份根=None):
    """把这一秒旧页缺的尾巴补进去：以旧页为底，只加不减，先备份，幂等。

    干什么：按（天、壳、起秒）找到已有的那张页 → 用 `_切料`（跟 `切段` 同一份读日志／
    收三堆／截真末）重切这一段 → 比出新多出来的对话／思考块 → 以旧页正文为底接在末尾，
    页头那一行的止改成新的真末，页末加一行「（补页：止由 X 补到 Y）」。

    硬边界（2026-12-01）：
      · 页目录名不改；旧内容一个字不删；改前先把三份拷进 `补页-<时间>\\` 并写 manifest；
      · 落锁后才干活：两只脚同时补同一页，后到的回「这一页正有人在补」，一个字节不写；
      · 换名前把三份旧页拷到同目录 `.旧-<pid>` 位；逐个 replace，中途失败按旧版全部盖回，
        恢复也失败就报「按 manifest 手工恢复」并给出 manifest 路；
      · 新止只认日志真末，且不许越过日志界（这一壳 起秒 之后的下一道刀）；日志界算不出来
        就不补、回一句原因；
      · 同一（天、壳、起秒）补完再补一次：新真末 <= 旧止 → 回「已经补过（止已是 Y）」，
        连备份都不写，一个字节不落。

    `止` 是调用方给的上界（通常就是段表那一刀）；给了也不会越过日志界，越了就按日志界收窄。
    `落盘`／`页根`／`备份根` 只给桩测用：生产一律走 记忆\\ 和 `.dsh-switchman\\backups\\`。
    回 {"补": "补了"/"已经补过"/"没页"/"算不出", "话": 人话, ...}。
    """
    天字 = _天(天)
    try:
        号 = _会话号(壳)
    except ValueError as e:
        return _补回("算不出", "壳 不对：%s" % e)
    sid8 = 号[:8].lower()
    起毫 = _起毫秒(天字, 起秒)
    if 起毫 is None:
        return _补回("算不出", "起秒认不出来：%r" % (起秒,), 天=天字)
    起刻 = _毫秒刻(起毫)
    页根 = (os.path.dirname(os.path.join(_路径(落盘, "落盘"), 天字))
            if 页根 is None and 落盘 is not None else 页根)
    旧名, 旧头, 因 = _找这一页(天字, 起毫, sid8, 页根)
    if 旧头 is None:
        return _补回("没页", "这一秒没有这个会话的页：%s" % 因, 天=天字,
                     起=_秒字(起刻))
    旧止秒 = int(旧头.get("止秒") or 0)
    旧止 = _毫秒刻(旧止秒 * 1000)
    旧止字 = (旧头.get("时段") or "").partition("–")[2] or _秒字(旧止)
    # 日志界：只认这一壳 起秒 之后的下一个刀；读不出来就不补，绝不拿一个猜的止去补。
    try:
        界毫 = _日志界(sid8, 起毫)
        界错 = ""
    except ValueError as e:
        界毫, 界错 = None, str(e)
    # 上界：调用方给的止，与日志界取近；还开着（没有下一刀）的那一段才用「现在」。
    # 2026-12-07（P2「补页丢毫秒」）：止原来只到秒——这一段的真末若在那一秒的后半截，
    # 窗口上界就把最后一条切掉了，而且页头止也只记到秒，下一趟判「已经补过」，永远补不上。
    # 现在优先吃 止毫秒（段表给的本来就是毫秒），没给才退回按 止 解析到秒。
    止毫 = None
    if 止毫秒 is not None:
        try:
            止毫 = int(止毫秒)
        except (TypeError, ValueError):
            return _补回("算不出", "止毫秒 认不出来：%r" % (止毫秒,), 天=天字, 段名=旧名,
                         起=_秒字(起刻), 旧止=旧止字)
        if 止毫 <= 起毫:
            return _补回("算不出", "止毫秒 不晚于起秒，不补", 天=天字, 段名=旧名,
                         起=_秒字(起刻), 旧止=旧止字)
    elif 止 is not None:
        try:
            止刻 = _时刻(止, 天字, "止")
            # 跟 切段 同一条跨零点口径：止只写钟点、又早于起，那个止按次日算。
            if 止刻 < 起刻 and not _带日期(止):
                止刻 = 止刻 + datetime.timedelta(days=1)
            止毫 = _毫秒(止刻)
        except ValueError as e:
            return _补回("算不出", "止 认不出来：%s" % e, 天=天字, 段名=旧名,
                         起=_秒字(起刻), 旧止=旧止字)
    注 = ""
    if 界错:
        return _补回("算不出", "日志界算不出来，不补：%s" % 界错, 天=天字, 段名=旧名,
                     起=_秒字(起刻), 旧止=旧止字)
    if 界毫 is not None:
        if 止毫 is None:
            止毫 = 界毫
        elif 止毫 > 界毫:
            注 = ("给的止 %s 越过日志界 %s，按日志界收窄"
                  % (_秒字(_毫秒刻(止毫)), _秒字(_毫秒刻(界毫))))
            止毫 = 界毫
    elif 止毫 is None:
        止毫 = _毫秒(datetime.datetime.now(TZ))
    # 重切这一段：读日志／收三堆／截真末全部复用 `_切料`，不另写一套解析。
    # 2026-12-03 全审第 2 条：上界就是这一壳已知的下一刀时，按「下一段起点（不含）」切，
    # 不再拿「含止=True」把下一刀那一秒也算进旧段。
    下一刀 = _毫秒刻(界毫) if (界毫 is not None and 止毫 == 界毫) else None
    try:
        料 = _切料(天字, 起刻, _毫秒刻(止毫), 号, 会话目录, 日志,
                   下一刀 is None, 下一刀, "", _日志表())
    except (ValueError, FileNotFoundError) as e:
        return _补回("算不出", "这一段按日志切不出来：%s" % e, 天=天字, 段名=旧名,
                     起=_秒字(起刻), 旧止=旧止字)
    真末 = int(料.get("真末") or 0)
    if not 真末:
        return _补回("算不出", "这一段日志里一次真的动过都没有，补不出真末",
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                     日志=料.get("路", ""))
    新止 = 料["止效"].replace(microsecond=0)
    新止毫 = _毫秒(新止)
    if 界毫 is not None and 新止毫 > 界毫:
        return _补回("算不出", "真末 %s 越过日志界 %s，不补"
                     % (_秒字(新止), _秒字(_毫秒刻(界毫))),
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                     新止=_秒字(新止), 新止毫=新止毫, 日志=料.get("路", ""))
    # 2026-12-07（P2）：判「补过没补过」看真末毫秒，不看秒。旧页头只记到秒，
    # 真末落在那一秒的后半截时，按秒比会判「已经补过」，最后一条永远进不来。
    if 真末 <= 旧止秒 * 1000:
        return _补回("已经补过", "已经补过（止已是 %s）" % _秒字(旧止),
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                     新止=_秒字(旧止), 旧止毫=旧止秒 * 1000, 新止毫=旧止秒 * 1000,
                     日志=料.get("路", ""))
    # 旧三份：读原文、拆页头、核对是这一秒这个壳的那一页。
    根 = 页根 if 页根 is not None else str(路径.记忆())
    目录 = os.path.join(str(根), 天字, 旧名)
    文件们 = [(类, os.path.join(目录, "%s-%s.md" % (旧名, 类))) for 类 in _补三份类]
    缺份 = [类 for 类, 路 in 文件们 if not os.path.isfile(路)]
    if 缺份:
        return _补回("算不出", "旧页缺份：%s；不补半份" % "、".join(缺份),
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
    旧文, 头们 = {}, {}
    for 类, 路 in 文件们:
        if not os.path.isfile(路):
            continue
        try:
            文 = io.open(路, encoding="utf-8", newline="").read()
        except OSError as e:
            return _补回("算不出", "旧页读不开（%s）：%s" % (类, e),
                         天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
        首 = 文.split("\n", 1)[0]
        果, 果因 = _页头拆因(首, 天字)
        if 果 is None:
            return _补回("算不出", "旧页头拆不出（%s：%s），不补" % (类, 果因),
                         天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
        if int(果["起秒"]) != int(起毫) // 1000 or (果.get("会话") or "").lower() != sid8:
            return _补回("算不出", "旧页头跟这一秒／这个壳对不上（%s），不补" % 类,
                         天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
        旧文[类], 头们[类] = 文, 果
    if not 旧文:
        return _补回("没页", "这一秒的页目录在，三份 md 一份都没读到",
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
    # 尾巴：只看旧页里还没有的整块原文（不靠钟点排序，跨天也不会把尾巴排错）。
    # 2026-12-03 全审第 1 条：按出现位置吃掉旧的，不拿整页子串判重——
    # 用户后来重复说过的同一句话，子串判重会把那一块当成旧的丢掉。
    尾对话 = _尾巴按位置(料["对话"], 旧文.get("对话", ""), "对话")
    尾思考 = _尾巴按位置(料["思考"], 旧文.get("思考", ""), "思考")
    if not 尾对话 and not 尾思考:
        # 真末比旧止晚、但整块原文都已经在旧页里（同一秒的后半截已经补过了）：
        # 不许再写一遍——否则每跑一次就多一行「（补页：…）」，页永远在长。
        return _补回("已经补过", "已经补过（止已是 %s，尾巴是空的）" % _秒字(旧止),
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                     新止=_秒字(旧止), 旧止毫=旧止秒 * 1000, 新止毫=旧止秒 * 1000,
                     日志=料.get("路", ""))
    # 附表：旧表的行必须仍在新表里（日志只许追加；对不上就是日志变了，不拿旧页开刀）。
    新附 = _附表(料["别的"])
    标记 = "\n---\n\n附："
    if 标记 in 旧文.get("对话", ""):
        旧附 = 旧文["对话"][旧文["对话"].rfind(标记) + len(标记):]
        旧行们 = [x for x in 旧附.splitlines()
                 if x.startswith("| ") and not x.startswith("| ---")]
        新行们 = set(新附.splitlines())
        if any(x not in 新行们 for x in 旧行们):
            return _补回("算不出", "旧页附表的行在新日志里找不到，日志可能变了，不补",
                         天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
    # 拼三份：旧页每一行都在，只换页头止、接尾巴、补附表、页末加一行。
    新文们 = {}
    try:
        for 类, 路 in 文件们:
            if 类 not in 旧文:
                continue
            旧文_, 旧头_ = 旧文[类], 头们[类]
            新头, 新止字 = _换页头止(旧文_.split("\n", 1)[0], 旧头_, 新止)
            尾 = 尾对话 if 类 == "对话" else (尾思考 if 类 == "思考" else [])
            _首, 新身 = _补尾巴(旧文_, 类, 尾, 料["别的"])
            # 旧正文一个字没少：旧身（去掉附表）必须仍是新身的一段。
            旧身 = 旧文_.split("\n", 1)[1]
            位 = 旧身.rfind(标记)
            旧前 = (旧身[:位] if 位 >= 0 else 旧身).rstrip("\n")
            if 旧前 and 旧前 not in 新身:
                return _补回("算不出", "旧正文在补后的页里找不到，怕删了旧内容，不写",
                             天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
            新文 = 新头 + "\n" + 新身
            新文 = (新文.rstrip("\n") + "\n"
                    + "（补页：止由 %s 补到 %s）\n" % (旧止字, 新止字))
            新文们[类] = 新文
    except ValueError as e:
        return _补回("算不出", "拼补页正文没成：%s" % e, 天=天字, 段名=旧名,
                     起=_秒字(起刻), 旧止=旧止字)
    if not 新文们:
        return _补回("算不出", "没有可写的页", 天=天字, 段名=旧名,
                     起=_秒字(起刻), 旧止=旧止字)
    # 先备份，再写；备份没成绝不往下走。
    信息 = {"天": 天字, "段名": 旧名, "起": _秒字(起刻), "旧止": 旧止字,
            "新止": _秒字(新止), "壳": sid8}
    try:
        备份目, manifest路, _manifest = _备份补页(
            [(类, 路) for 类, 路 in 文件们 if 类 in 旧文], 备份根, 天字, 旧名, 信息)
    except Exception as e:  # noqa: BLE001 —— 备份这一步失败就是不补
        return _补回("算不出", "备份没写成，不补：%s: %s" % (type(e).__name__, e),
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字)
    # 先写临时文件，全写成了再动正式页（中途失败也不留半份新页）。
    临们 = []
    try:
        for 类, 文本 in 新文们.items():
            路 = dict(文件们)[类]
            临 = os.path.join(os.path.dirname(路),
                              ".%s.tmp-%d" % (os.path.basename(路), os.getpid()))
            with open(临, "w", encoding="utf-8", newline="") as fh:
                fh.write(文本)
                fh.flush()
                os.fsync(fh.fileno())
            临们.append((临, 路))
    except OSError as e:
        for 临, _ in 临们:
            try:
                os.unlink(临)
            except OSError:
                pass
        return _补回("算不出", "临时文件没写成，不补：%s" % e, 天=天字, 段名=旧名,
                     起=_秒字(起刻), 旧止=旧止字, 备份=备份目, manifest=manifest路)
    # 换名前先把三份旧页**拷**到同目录 `.旧-<pid>` 位。拷贝而不是挪走：挪走会留一个
    # 「三份页同时不在原位」的窗口，进程这会儿崩了页就看不见；拷贝则正式页一直是旧的那份。
    旧版们 = []
    try:
        for _临, 路 in 临们:
            旧 = _补页旧版名(路)
            shutil.copy2(路, 旧)
            旧版们.append((旧, 路))
    except OSError as e:
        for 旧, _路 in 旧版们:
            try:
                os.unlink(旧)
            except OSError:
                pass
        for 临, _路 in 临们:
            try:
                os.unlink(临)
            except OSError:
                pass
        return _补回("算不出", "旧版副本没做成，页一个字节没动；备份在 %s：%s" % (备份目, e),
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                     备份=备份目, manifest=manifest路)
    # 逐个 replace；任何一步失败，就把三份按旧版全部盖回（已换的盖回旧文，没换的归位）。
    try:
        for 第, (临, 路) in enumerate(临们, 1):
            os.replace(临, 路)
    except OSError as e:
        坏 = _按旧版恢复(旧版们, 临们)
        if 坏:
            return _补回("算不出",
                         "换名写到一半失败（第 %d 份），恢复也失败了，按 manifest 手工恢复；"
                         "manifest=%s；备份在 %s；没恢复的：%s：%s"
                         % (第, manifest路, 备份目, "、".join(坏), e),
                         天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                         备份=备份目, manifest=manifest路, 恢复="失败")
        return _补回("算不出",
                     "换名写到一半失败（第 %d 份），已恢复（三份回到补页前）；备份在 %s：%s"
                     % (第, 备份目, e),
                     天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                     备份=备份目, manifest=manifest路, 恢复="已恢复")
    # 三份都换好了，旧版位清掉（清不掉只留一个点号开头的散件，不影响页）。
    for 旧, _路 in 旧版们:
        try:
            os.unlink(旧)
        except OSError:
            pass
    # 页后抄轴：只在生产页根、正路（落盘=None）时走——桩测的临时根一个字不碰生产轴。
    问题 = [注] if 注 else []
    判, 段起毫秒 = None, 起毫
    if 页根 is None and 落盘 is None:
        抄 = _页后抄轴(天字, 起毫, 新止毫, 号, 段号=(旧头.get("号") or ""), 名=旧名)
        问题 += 抄.get("问题") or []
        判, 段起毫秒 = 抄.get("判"), 抄.get("段起毫秒")
    页们 = [{"段": 旧名, "类": 类, "会话": sid8, "文件": 路,
             "字": len(新文们[类]), "写": "补了"}
            for 类, 路 in 文件们 if 类 in 新文们]
    return _补回("补了",
                 "补了：止由 %s 补到 %s（对话 +%d、思考 +%d）"
                 % (旧止字, 新止字, len(尾对话), len(尾思考)),
                 天=天字, 段名=旧名, 起=_秒字(起刻), 旧止=旧止字,
                 新止=_秒字(新止), 旧止毫=旧止秒 * 1000, 新止毫=新止毫,
                 尾巴={"对话": len(尾对话), "思考": len(尾思考)},
                 备份=备份目, 页=页们, 问题=问题,
                 判=判, 段起毫秒=段起毫秒,
                 记录=len(料["行们"]), 对话条=len(料["对话"]),
                 思考块=len(料["思考"]), 非木木来源=len(料["别的"]),
                 日志=料.get("路", ""))


# ---------------------------------------------------------------- 放箱（2026-11-21 取消：箱改两样，原文不再进箱）

# 2026-11-15 补的口子：切页只管把页落进 记忆\，从 V3 搬内核起 `箱\<天>-<段号>\原文\` 那一格
# 一直是空的（11-14 六个箱子全空）。V2 时代这条接线是有的——压缩启动时顺手把这一段的两份
# 原文塞进箱子，谁先占了格，谁就不用再写一遍。箱子是压缩的防重复闸，不是切页的前置：
# 这一步出任何岔子都只记一句「问题」，切页的结果照原样返回。
#
# 箱.py 住在写轴模块的 `内部\`（模块\写轴\内部\箱.py）。2026-11-27 结构体检：单段路早就不
# 落箱（上面 916 行的注释），页里那台「惰性装 箱.py」的机器连同 `_箱根` 已是死代码——
# 整块撤掉（备份见 backups\页.收反调前-20261127-1957.bak）。册不 import 模块，从这往下兑现。


def _摘页(页们, 类):
    """从这一段的页里挑出某一类的文件路径；没有这一类回 None。"""
    for p in 页们:
        if p.get("类") == 类:
            return p.get("文件")
    return None


def _放箱(天字, 号, 页们):
    """空着：2026-11-21 起箱只有轴、接力两样，原文页不再进箱。

    留着这个名字只为旧调用点/旧脚本不至于 AttributeError；一律回空，也绝不碰历史箱。
    历史箱里的 原文\\ 由 箱.py 当历史遗留认（不判多余、不参与判齐），这里一个字不动。
    """
    return []


# ---------------------------------------------------------------- 对外：切一天

def _号序(i):
    """0 → A，25 → Z，26 → AA。

    这里另写一份，不借 段表._号：自查是拿它去查 段表 给的号，用被查的那份自己的标准来查自己
    就等于没查（「表是派生件」说的是数据源头只有一处；验数据的那把尺子得是独立的）。
    """
    字 = ""
    i += 1
    while i:
        i, 余 = divmod(i - 1, 26)
        字 = chr(ord("A") + 余) + 字
    return 字


def _起名(段们):
    """文件夹名：起止撞名（不同会话）就补 -<sid8>，跟源件一样。"""
    用过 = set()
    for 段 in 段们:
        n = 段["段"]
        if n in 用过:
            段["目录"] = "%s-%s" % (n, 段["会话"])
        else:
            段["目录"] = n
            用过.add(n)


def _秒字(刻):
    """datetime → "HH:MM:SS"（毫秒截掉，不四舍五入）。"""
    return 刻.replace(microsecond=0).strftime("%H:%M:%S")


def _查页头(天字, 段, 页们):
    """自查一段的页头：号 / 起 / 止 / 会话 跟那一段的轴号对不对；跨零点的止日期写全没写。

    读的是盘上那份对话页的头一行——查的是真落下来的东西，不是内存里那串。
    号那一格只跟**这一段的轴号**比（`段["号"]` 是 切一天 从轴取来、没过段表再算一遍的那一个）；
    轴号为空时页头也必须为空，不报错——「轴上还没号」那句由 切一天 自己记进 问题。
    """
    路 = _摘页(页们, "对话")
    if not 路:
        return []
    行 = 段["行"]
    轴号 = 段.get("号") or ""
    try:
        首行 = io.open(路, encoding="utf-8").readline().rstrip("\r\n")
    except OSError as e:
        return ["%s 自查：%s 的对话页读不回来：%s" % (天字, 段["目录"], e)]
    坏 = []
    群 = 首行.split(" · 会话 ")
    if len(群) != 2:
        坏.append("没有「· 会话」那一格")
    elif 群[1] != 行["壳"][:8]:
        坏.append("会话是 %r，段表那一行是 %r" % (群[1], 行["壳"][:8]))
    左 = 群[0].split(" ")
    if len(左) < 2:
        坏.append("日期／起止这两格不全")
    else:
        日字 = 左[0]
        # 页头没号时是「日期 起–止」（两格），有号时是「日期 号 起–止」（三格起）。
        if "–" in 左[1]:
            号字, 时段 = "", " ".join(左[1:])
        else:
            号字, 时段 = 左[1], " ".join(左[2:])
        if 日字 != 天字:
            坏.append("日期是 %r，不是 %s" % (日字, 天字))
        if 号字 != 轴号:
            坏.append("段号是 %r，轴上这一段是 %r" % (号字, 轴号 or "空"))
        起字, _, 止字 = 时段.partition("–")
        应起 = _秒字(段["起"])
        if 起字 != 应起:
            坏.append("起是 %r，应为 %r" % (起字, 应起))
        跨日 = 段["止"].date() != 段["起"].date()
        应止 = (段["止"].strftime("%Y-%m-%d %H:%M:%S") if 跨日
                else 段["止"].strftime("%H:%M:%S"))
        if 止字 != 应止:
            坏.append("止是 %r，应为 %r%s"
                      % (止字, 应止, "（跨零点两个日期都要写全）" if 跨日 else ""))
    if not 坏:
        return []
    return ["%s 自查：%s（轴号 %s）的页头不对：%s"
            % (天字, 段["目录"], 轴号 or "空", "；".join(坏))]


def 段目录名(行):
    """段表一行 → 页目录名（T8 提出来的，跟 切一天 同一个口径：起-真末，分钟到分）。

    页的止取 真末（这一段最后一次真的动过），没有才退 界止（下一道刀／壳首），都没有就是「未切」。
    切一天 也走这一处——补轴要按同一个名字去找页，两处各写一份，日子一长就漂。
    """
    起毫 = int(行["起"])
    起刻 = _毫秒刻(起毫)
    真末 = int(行.get("真末") or 0)
    界止 = 行.get("止")
    if 真末 and 真末 >= 起毫:
        止刻 = _毫秒刻(真末)
    elif 界止 is not None:
        止刻 = _毫秒刻(int(界止))
    else:
        止刻 = None
    if 止刻 is None:
        return "%s-未切" % 起刻.strftime("%H.%M")
    return "%s-%s" % (起刻.strftime("%H.%M"), 止刻.strftime("%H.%M"))


def _页后抄轴(天字, 起毫, 止毫, 壳, 段号="", 名=""):
    """页落盘之后的**触发器**：把「会话号＋真起止」这张照片交给轴，判与抄都由轴决定。

    方向（木木 2026-09-08 / 2026-11-21 第二批 B）：**轴发起、轴给名、页回真起止**。页这一
    侧只负责把照片交出去（调 写轴.抄页起止；认哪一页、认哪一行、抄不抄，全在轴那头——轴的
    正式入口是 `写轴.轴认页`）。页**不找轴**：这一册里没有任何「拿钟点 ± 容差去扫轴行、
    按时间找回自己那一行」的代码，这里也不许长出第二条写轴路。`段表.认` 里那条 ±300
    认的是**页**（页是主人，差几秒不该丢主），不是拿它去认轴——那一条跟这里是两件事，别混。

    为什么只在这里调（木木 2026-11-20 第二件）：页永远后于轴——轴行闭合那一刻页还没切，
    轴止只能写钟末拍；页切出来了才有真末可抄。门在调用方：只有正路（落盘=None）才调，
    桩测落盘指向临时根，拿它的段去写生产轴就是顶穿别人的地。
    回填是旁路：它出事只留一句「问题」，绝不许把切页带崩。

    （2026-11-20 17:10 补：生产那条路是 压迹 走 `切一段`，它不经过 切一天——这里原来只挂在
     切一天 上，所以宿主改成「只核页不切页」以后回填一次都没真跑过。两份调用都改成传毫秒。）

    2026-12-10：回的不是光一张「问题」了，是 {"问题","判","段起毫秒","页"}——`抄页起止`
    算出来的判配对结果（门一）原来在这儿被吞掉，压迹那头就拿不到「这一段到底配没配上」。
    「判」是字典（{"配":bool,"类":…}）或 None（认不到页／轴）；「段起毫秒」就是这一段的起。
    这一册仍然只说「问题」、不记引用、不起子进程——判只往上传，怎么用是压迹的事。
    """
    回 = {"问题": [], "判": None,
          "段起毫秒": int(起毫) if 起毫 is not None else None, "页": 名}
    try:
        import 共用
        果 = 共用.调("抄页起止", 天字, int(起毫), 止毫, 壳, 段号=段号 or "")
    except Exception as e:  # noqa: BLE001 —— 回填是旁路，出事留话、不带崩切页
        回["问题"] = ["%s %s [%s] 抄页起止没跑通：%s: %s"
                      % (天字, 名 or "", 壳, type(e).__name__, e)]
        return 回
    回["判"] = 果.get("判")
    if 果.get("码") not in (0, 2):
        回["问题"] = ["%s %s [%s] 轴行起止没抄：%s（码 %s）"
                      % (天字, 名 or "", 壳, 果.get("理由") or "没给理由", 果.get("码"))]
    return 回


def _页后领号(天字, 起毫, 壳, 段名, 页根):
    """页落盘之后：这一页页头还空着号（有页无轴）→ 让页自己走三道闸领一个。

    这是「页归天之后」的调用位（2026-11-21 T21）：页已经把真起止落好了，号还没人给，就轮到
    页自己去领（`页领号`）。**旁路**：领到号回它，领不到只交一句「问题」，绝不许把切页带崩；
    有号的一律不动（`页领号` 自己会先读页头，有号就原样回）。
    回 {"号": 领到的号, "问题": [一句人话, …]}；只有真去问过、又没领到，才带问题。
    """
    路 = os.path.join(str(页根), 天字, 段名)
    try:
        头 = 读头(路)
    except Exception:  # noqa: BLE001 —— 读头 本身不抛，这里只是兜底
        头 = None
    if 头 is None:
        return {"号": "", "问题": ["%s %s（%s）页头读不出，没去领号" % (天字, 段名, 壳)]}
    if 头["号"]:
        return {"号": 头["号"], "问题": []}
    try:
        果 = 页领号(天字, int(起毫), 壳, 页根=页根)
    except Exception as e:  # noqa: BLE001 —— 领号是旁路，出事留话、不带崩切页
        return {"号": "", "问题": ["%s %s（%s）页自己领号没跑通：%s: %s"
                                   % (天字, 段名, 壳, type(e).__name__, e)]}
    if 果.get("号"):
        return {"号": 果["号"], "问题": []}
    return {"号": "", "问题": ["%s %s（%s）这一段轴上没有号，页自己也没领到：%s"
                               % (天字, 段名, 壳, 果.get("因") or "没给原因")]}


def 切一天(天, 会话号=None, 轴=None, 会话目录=None, 落盘=None, 接力=None, 只这一段=None):
    """切一天：按**日志界**（段表.日志表：刀∪壳首＋配止）把整天切成原文页，返回页们 + 问题清单。

    # DECISION: 段边界改读日志界（会话日志现算），不读轴正本、也不读对外段表 | when: 2026-11-18 | cause: 木木 11-18 03:10 定「切页的边界只认时间戳」；轴行是当年人拍的，拿它当边界就是两份事实，一漂就悄悄漂。2026-11-20 段表接生产：段表＝页清单，拿它当切页输入就是照着自己切自己，所以切页只吃 日志表()

    会话号：只切这一路会话（壳）的段（不给就切全天所有段，各按自己的日志算窗口）。
    只这一段：只切文件夹名含这个串的段（先单跑一段验通用时用）。
    轴：只为门面兼容留着（老门口带这个参数），值一概不看——界现在从 日志界 来。
    一个段切不出来不抛，记进「问题」，其余段照切；整天级的问题（日志界里一段都没有）才抛。
    止为 None（还没下一刀）的那一段：拿 真末 当页的止（含止），并在「问题」里标一句。
    每一段的 段们回 里带着「判」（门一判配对的结果，字典或 None）与「段起毫秒」，
    给上面按段决定叫不叫门二用（2026-12-10）。
    """
    天字 = _天(天)
    行们 = 段表.日志表(天=天字)
    if not 行们:
        raise ValueError("%s 的日志界里一段都没有：日志界按会话日志现算（刀＝compaction/start、"
                         "壳首＝那个壳第一次真的动过）；这天一个界都没扫到，先确认这天有会话日志"
                         % 天字)
    号 = _会话号(会话号, 必填=False) if 会话号 not in (None, "") else ""
    只要 = _字(只这一段, "只这一段").strip() if 只这一段 is not None else ""
    根 = (os.path.join(_路径(落盘, "落盘"), 天字) if 落盘 is not None
          else os.path.join(str(路径.记忆()), 天字))
    接力路 = _路径(接力, "接力") if 接力 is not None else None

    段们 = []
    for 行 in 行们:
        壳 = 行["壳"]
        if 号 and not _同会话(壳, 号):
            continue
        起毫, 界止, 真末 = int(行["起"]), 行["止"], int(行["真末"] or 0)
        起刻 = _毫秒刻(起毫)
        if 真末 and 真末 >= 起毫:
            # 页的止 ＝ 真末（不是下一刀），含止：真末那一刻的记录就是这一段最后一句话。
            # 用 >=：壳首那一段的真末就等于起（这一段只有开口那一句），也得切
            页止毫, 含止 = 真末, True
        elif 界止 is not None:
            # 这一段一次真话都没有：界止归下一段，窗口取到它（不含），页里只剩附表
            页止毫, 含止 = int(界止), False
        else:
            页止毫, 含止 = None, False
        页止刻 = _毫秒刻(页止毫) if 页止毫 is not None else None
        段名 = 段目录名(行)
        # T14（2026-11-20）：号先由轴交给页，此后页是号的主人，轴上那一行降为抄本。所以页头那个号
        # 取段表认来的这一份（页上持号时号源是「页」，页上没有才退回「轴／轴·分钟」）；认不到（无轴）
        # 就留空，绝不退回去让段表按序编一个。设根顺序 是桩测替身（设根 之后才可能出现，生产路径
        # 永远不调 设根），测试里页头照旧有号，不算段表自己发号。
        这号 = 行["号"] if 行["号源"] in ("页", "轴", "轴·分钟", "设根顺序") else ""
        段们.append({"号": 这号, "壳": 壳, "会话": 壳,
                     "起": 起刻, "止": 页止刻, "页止毫": 页止毫, "含止": 含止,
                     "段": 段名, "目录": 段名, "行": 行})
    _起名(段们)

    表单 = _日志表()
    页们, 段们回, 问题, 查们 = [], [], [], []
    选过 = 0
    for 段 in 段们:
        if 只要 and 只要 not in 段["目录"]:
            continue
        选过 += 1
        起字 = _秒字(段["起"])
        if 段["页止毫"] is None:
            说 = ("%s %s [%s] 这一段还没关、真末也没有（壳一次真话都没动过），切不出页"
                  % (天字, 段["目录"], 段["壳"]))
            问题.append(说)
            段们回.append({"段": 段["目录"], "起": 起字, "止": "", "会话": 段["壳"],
                          "页数": 0, "字": 0, "接力": False, "问题": "还没关、真末也没有"})
            continue
        止字 = _秒字(段["止"])
        if not 段["号"]:
            # 段表这一刻还没有号：页头那一格先空着；页切出来以后由页自己走三道闸领（有页无轴，
            # 2026-11-21 T21）——老话「先补轴再切页」已经作废，别再按它卡页。
            问题.append("%s %s（%s）这一段轴上还没有号，页头那一格先空着；页切出来以后自己领号"
                        % (天字, 段["目录"], 段["壳"]))
        try:
            这批, 这段, 料 = _切(天字, 段["起"], 段["止"], 段["壳"], 会话目录, None,
                              根, 接力路, 段["含止"], None, 段["目录"], 表单,
                              段号=段["号"], 止毫秒=段["页止毫"], 同秒拦=True)
        except 同秒页 as e:
            # 2026-12-01（第 75 条）：切一天 这条手动/回填路也开同秒拦——同一天、同一壳、
            # 同一起秒只许一张页。要补页就当场补一次（补页 自己备份、幂等、算不出回原因）；
            # 补不成就记一句，别在这儿硬塞第二个目录。
            补 = None
            if e.类 == "已有":
                # 这一秒已有页、这次止也没更长：什么都不用做，静默跳过（跟只写不盖一样）
                continue
            if e.类 == "要补页":
                try:
                    补 = 补页(天字, 段["壳"], 段["起"], 止=段["止"],
                              止毫秒=段.get("页止毫"), 会话目录=会话目录,
                              日志=(e.日路 or None), 落盘=落盘,
                              页根=(os.path.dirname(根) if 落盘 is not None else None),
                              备份根=(os.path.join(str(落盘), "_补页备份")
                                      if 落盘 is not None else None))
                except Exception as ex:  # noqa: BLE001 —— 补页出岔子也不许把切一天带崩
                    补 = {"补": "算不出", "话": "补页出岔子：%s: %s" % (type(ex).__name__, ex)}
            # 2026-12-03 全审第 5 条：同秒补页原来只往「问题」里写一句，段们回 里没有这一段，
            # 结构计数看着像没事。补成的按补页实际页数／字数进计数，没补成的也留一条 0 页。
            补了 = bool(补) and 补.get("补") in ("补了", "已经补过")
            if 补了:
                段名补 = 补.get("段名") or e.段名 or 段["目录"]
                页们补 = 补.get("页") or []
                if 页们补:
                    页数补 = len(页们补)
                    字补 = sum(int(p.get("字") or 0) for p in 页们补)
                else:
                    # 「已经补过」不回页清单：按盘上那一页现量，别让它从计数里消失。
                    目录补 = os.path.join(根, 段名补)
                    页数补, 字补 = 0, 0
                    for 路补 in glob.glob(os.path.join(目录补, "*.md")):
                        页数补 += 1
                        try:
                            字补 += len(io.open(路补, encoding="utf-8", newline="").read())
                        except (OSError, UnicodeDecodeError):
                            pass
                话 = "同秒：%s（页头止 %s）" % (补.get("补"), 补.get("新止") or "?")
                问题.append("%s %s [%s] %s" % (天字, 段["目录"], 段["壳"], 话))
                段们回.append({"段": 段名补, "起": 起字, "止": 补.get("新止") or 止字,
                              "会话": 段["壳"], "页数": 页数补, "字": 字补,
                              "接力": False, "问题": 话})
            else:
                话 = (补 or {}).get("话") or "这一秒已有页、新的止更长，要补页"
                问题.append("%s %s [%s] 同秒：%s" % (天字, 段["目录"], 段["壳"], 话))
                段们回.append({"段": 段["目录"], "起": 起字, "止": 止字, "会话": 段["壳"],
                              "页数": 0, "字": 0, "接力": False, "问题": 话})
            continue
        except (空窗, ValueError, FileNotFoundError) as e:
            # 空窗 是 ValueError 的子类，并成一枝；一段切不出来只记一句，别的段照切
            说 = "%s %s [%s] %s" % (天字, 段["目录"], 段["壳"], e)
            问题.append(说)
            段们回.append({"段": 段["目录"], "起": 起字, "止": 止字, "会话": 段["壳"],
                          "页数": 0, "字": 0, "接力": False, "问题": str(e)})
            continue
        页们 += 这批
        段们回.append(这段)
        # 2026-11-21：箱从三样改成两样，原文页不再放进箱子（历史箱一个字不动），这里不再调 _放箱。
        查们.append((段, 这批))
        # 页后回填（2026-11-20 第二件）：页已经落盘，回头把轴上那一行的起止抄成页头的
        # 起（刀口）与止（真末）。只有正路（落盘=None）才动轴：桩测落盘指向临时根，
        # 拿它的段去写生产轴就是顶穿别人的地。
        if 落盘 is None:
            抄 = _页后抄轴(天字, int(段["起"].timestamp() * 1000), 段.get("页止毫"),
                           段["壳"], 段号=段.get("号") or "",
                           名=段.get("目录") or 段.get("段") or "")
            问题 += 抄.get("问题") or []
            # 判／段起毫秒 挂回这一段自己那一行（切一天 一次可能切好几段，各带各的）。
            这段["判"] = 抄.get("判")
            这段["段起毫秒"] = 抄.get("段起毫秒")
            # 页归天之后（2026-11-21 T21）：页头还空着号（有页无轴）→ 页自己走三道闸领一个。
            # 只有正路（落盘=None）才走；桩测的临时根一个字不碰生产页、生产轴。
            if not 段["号"]:
                领 = _页后领号(天字, _毫秒(段["起"]), 段["壳"], 段["目录"],
                              os.path.dirname(根))
                if 领.get("号"):
                    段["号"] = 领["号"]      # 下面的自查按段号核页头，别拿空号去比
                    段["行"]["号"] = 领["号"]  # 同一趟写的主轴也该带上这个号
                问题 += 领.get("问题") or []
        if 段["行"]["未完"]:
            # 木木 11-18 03:10：未完的那一段页切到真末，但要在问题里说清「还没关」
            问题.append("%s %s（%s）这一段还没关，页切到真末 %s"
                        % (天字, 段["目录"], 段["号"], 止字))

    if 号 and 选过 == 0:
        问题.append("%s 的段表里没有会话 %s 的段（段表里有：%s）"
                    % (天字, 号, "、".join(sorted({行["壳"] for 行 in 行们}))))

    # 四、自查（2026-11-20 改）：页是号的主人，页头里的号跟段表认来的这一份一致（页持号时
    # 轴上那一行只是抄本）；跨零点那一段的止，日期写全。「从 A 起连续」那条删掉了——补轴以后
    # 号必然跳、会乱序，那是新口径要的。
    号们 = [行["号"] for 行 in 行们 if 行["号"]]
    if len(set(号们)) != len(号们):
        问题.append("%s 自查：段号重号（%s）" % (天字, "、".join(号们)))
    # 有号就必须是号的主人那一份（页上的号；页上还没有时，用轴行里那一份抄本）；号源出现
    # 「新发」或别的（段表自己编号）就是错，一个都不许混进来。
    非轴 = [行 for 行 in 行们
            if 行["号"] and 行["号源"] not in ("页", "轴", "轴·分钟", "设根顺序")]
    if 非轴 or any(行["号源"] == "新发" for 行 in 行们):
        问题.append("%s 自查：有号的段号源不是轴（%s）"
                    % (天字, "、".join("%s=%s" % (行["号"], 行["号源"]) for 行 in 非轴) or "新发"))
    for 段, 这批 in 查们:
        问题 += _查页头(天字, 段, 这批)

    # 主轴（2026-11-18 改）：切一天 不再读轴正本，主轴按段表现写一张目录。
    # 行跟 轴册.读轴 认的段行一个模样（`- A 10:21:00-10:44:00 [aef2fa70]`），当目录照旧读得出来。
    行们文 = ["# %s 时间主轴（按段表现算）" % 天字, "", "今天 %d 段。" % len(行们), ""]
    for 行 in 行们:
        起刻 = _毫秒刻(int(行["起"]))
        if int(行["真末"] or 0):
            末刻 = _毫秒刻(int(行["真末"]))
        elif 行["止"] is not None:
            末刻 = _毫秒刻(int(行["止"]))
        else:
            末刻 = 起刻
        行们文.append("- %s %s-%s [%s]%s"
                      % (行["号"], 起刻.strftime("%H:%M:%S"), 末刻.strftime("%H:%M:%S"),
                         行["壳"][:8], "（未完，页切到真末）" if 行["未完"] else ""))
    if 只要:
        # 只切一段时不写全天段数：写了会被读成「全天就这么一段」
        尾 = "这次只切了这一段：%s，别段没动。\n" % ("、".join(x["段"] for x in 段们回) or 只要)
    else:
        尾 = "下面 %d 个文件夹各是一段，先看这张再决定翻哪段。\n" % len(行们)
    轴文本 = "\n".join(行们文) + "\n\n" + 尾
    主轴路 = os.path.join(根, "%s-时间主轴.md" % 天字)
    主轴字 = len(轴文本)
    主轴写 = _写页(主轴路, 轴文本)
    if 主轴写 == "已有":
        try:
            旧 = io.open(主轴路, encoding="utf-8").read()
        except Exception:
            旧 = None
        if 旧 is not None and 旧 != 轴文本:
            问题.append("%s 的主轴已经在了但跟这次算的不一样，没覆盖：%s" % (天字, 主轴路))

    # 「轴」这一格照老合同留着（返回字段一个不许变），但这一趟一个轴文件都没读，回空串。
    return {"天": 天字, "轴": "", "几段": len(行们), "段": 段们回, "页": 页们,
            "切了几页": len(页们), "问题": 问题,
            "主轴": 主轴路, "主轴字": 主轴字, "主轴写": 主轴写}


# ---------------------------------------------------------------- 对外：改一段三份页的页头号

class 核不上(ValueError):
    """「这一页不对劲，别动」——不是参数打错了，是停手信号（复审 P2-10 那条闸的退码要 3）。

    单列一个类型，是为了让调用方能把它跟「参数给错了」（退 2）分开：两个都是拒绝、都一个
    字节没写，但一个是「先去看基座」，一个是「重打一遍命令」。只给调用方认，不改变
    ValueError 的兼容性（它本来就是 ValueError 的子类）。
    """


def 改页头号(天, 段名, 新号, 干跑=False, 会话=None, 页根=None):
    """只换一段三份页第一行里的段号那一格（T6 新增；给补轴「乙·改显示」用，别处别调）。

    页头的起止字、会话号一个字不动：从盘上第一行拆出「日期 号 起止 · 会话」，只把号那一格
    换成新号（起止按原样照抄，不重新格式化）。正文一个字节不碰（只换第一行）。三道拒：三份缺
    一份、第一行解析不出、第一行会话号跟 `会话` 不符（给了才核；绝不改别人的页）。旧号已经等于
    新号 → 回 "没变"，不写盘。

    撤号（新号 给空 None／""）：木木 2026-11-20 04:27 定「撤号＝改号，只改页头」。走同一条写盘路，
    只是第一行写成 `日期 起止 · 会话 sid`（号那一格整格拿掉），并多一道**身份核验**：撤之前必须
    用会话号＋起止核得上轴上同一行（自检那边同一套判法，300 秒容忍、起落在窗口里也算），
    核不上（红、或者轴上还没有这一行）就 raise、一个字节不写——撤号必须点名是谁的页（`会话` 必给）。

    页根：只在手跑/验收时给（T8 加的）——换的是页目录和备份两处，备份跟着页走，
    落 `<页根>\\.备份\\认号改造-20261119\\页头\\<天>\\<段名>\\`，不拿临时页去占生产备份的位置；
    生产不给，页在 记忆\\<天>、备份在工作区备份树（老口径一个字不变）。

    写之前把三份按原字节复制到备份目录（已经备份过的不覆盖，留第一次那份原样）；写走临时文件 +
    os.replace——`_写页` 是「只写不盖」，这里要的是「可覆盖但有备份」的另一条路。

    干跑=True：只算不改，不备份、不落盘，回 "干跑：<新首行>"，给验收对页头用。
    """
    天字 = _天(天)
    名 = _字(段名, "段名").strip()
    if not 名:
        raise ValueError("段名 是空的；给页目录名，例如 段名=\"19.15-19.19\"")
    if not _RE_页目.match(名):
        raise ValueError("段名 得是页目录那种写法（HH.MM-HH.MM），给的是 %r" % 名)
    新 = ("" if 新号 is None else _字(新号, "新号")).strip().upper()
    撤 = not 新
    if not 撤 and not re.match(r"^[A-Z]+$", 新):
        raise ValueError("新号 只能是字母（A／Z／AA 这种），给的是 %r" % 新号)
    # 撤号必须点名是谁的页：不给会话号就没法核身份，一律拒（核身份要拿会话号去轴上对）。
    if 撤:
        会话字 = _会话号(会话, 必填=True)[:8]
    else:
        会话字 = _会话号(会话, 必填=False)[:8] if 会话 not in (None, "") else ""
        # 改号也要点名是谁的页（复审 P2-10）：真写盘时不给会话号，就等于「谁的页都敢改」。
        if not 干跑 and not 会话字:
            raise ValueError("改号要点名是谁的页：给 会话=…（只有 干跑=True 时可以不给人）")

    目录 = os.path.join(str(页根), 天字, 名) if 页根 is not None else os.path.join(str(路径.记忆()), 天字, 名)
    三份 = [(类, os.path.join(目录, "%s-%s.md" % (名, 类))) for 类 in ("对话", "思考", "接力")]
    缺 = [类 for 类, _路 in 三份 if not os.path.isfile(_路)]
    if 缺:
        raise ValueError("%s %s 的三份页不齐（缺 %s），一份都不改"
                         % (天字, 名, "、".join(缺)))

    # 三道拒都在动手写之前判完：读回三份第一行，逐份拆。
    # 页头的起止字按**原样**保留（不重新格式化：老页是 `19:16–19:18`、新页带秒，
    # 一律照抄那一段字），只把号那一格换掉——「别动会话号和起止」这条要字节不动。
    首行们, 旧号们, 旧会话们, 时段们, 日字们 = [], set(), set(), set(), set()
    首行存 = None
    for 类, 路 in 三份:
        try:
            首行 = io.open(路, encoding="utf-8").readline().rstrip("\r\n")
        except OSError as e:
            raise ValueError("%s-%s.md 读不回来：%s" % (名, 类, e)) from None
        if 首行存 is None:
            首行存 = 首行        # 撤号核身份要拿整行拆（`_页头拆` 认同一套），留第一份就够
        # 拆第一行只走 `_页头拆因` 这一套（判法跟 `_页头拆` 同一份，不另立一份）；
        # 它回 None 时按「因」报回原来那三句拒的话。
        头, 因 = _页头拆因(首行, 天字)
        if 头 is None:
            if 因[0] in ("空", "会话格"):
                raise ValueError("%s-%s.md 的第一行解析不出「· 会话」那一格：%r" % (名, 类, 首行))
            if 因[0] == "日期与起止":
                raise ValueError("%s-%s.md 的第一行解析不出日期与起止：%r" % (名, 类, 首行))
            if 因[0] == "日期":
                raise ValueError("%s-%s.md 的页头日期是 %r，不是 %s" % (名, 类, 因[1], 天字))
            raise ValueError("%s-%s.md 的第一行解析不出起止：%r" % (名, 类, 首行))
        日字, 旧号, 时段, 旧会话 = 头["日"], 头["号原"], 头["时段"], 头["会话原"]
        if 会话字 and 旧会话 != 会话字:
            raise 核不上("%s-%s.md 的会话是 %r，不是 %r——不改别人的页"
                         % (名, 类, 旧会话, 会话字))
        首行们.append((类, 路))
        旧号们.add(旧号)
        旧会话们.add(旧会话)
        时段们.add(时段)
        日字们.add(日字)
    if len(旧号们) != 1 or len(旧会话们) != 1 or len(时段们) != 1 or len(日字们) != 1:
        raise ValueError("%s %s 的三份页第一行不一致（号 %r、会话 %r），一份都不改"
                         % (天字, 名, sorted(旧号们), sorted(旧会话们)))
    旧号 = 旧号们.pop()
    if not 撤 and 旧号 == 新:
        return "没变"
    if 撤 and not 旧号:
        return "没变（页头本来就没号）"
    日外, 时外, 会话外 = 日字们.pop(), 时段们.pop(), 旧会话们.pop()

    # 撤号前的身份核验（木木 04:27 定：撤之前必须先用「会话号＋起止」核得上才许撤）。
    # 这是**撤号前的一道只读身份闸**（核不上／对到好几个就拒，一个字节不写），不是「页拿钟点
    # 找轴」去认段、抄起止——认与抄在轴那头（`写轴.轴认页`），页这边不靠它决定别的页怎么写。
    # 判法跟自检那边同一套（`自检.比一页`）——粗筛看号、细筛看会话号＋起止，这里只要细筛那一半：
    # 核得上就是这一页、这一行；核不上（对到别的壳、同一个身份好几行、轴上还没有这一行）
    # 就 raise，一个字节不写。宁可留着一个错号，也不能把别人的页清空。
    核 = ""
    if 撤:
        from . import 自检 as _自检      # 惰性：自检 顶层 import 页，顶层互相 import 会成环
        from . import 段表 as _段表
        头 = _页头拆(首行存, 天字)
        if 头 is None:
            raise ValueError("%s %s 的页头拆不出（第一行 %r），核不了身份，不撤"
                             % (天字, 名, 首行存))
        try:
            轴行们 = _段表._轴详(天字)
        except Exception:
            轴行们 = []
        头["目录"] = 名       # 拒绝话里要说是哪一页（`_页头拆` 不带目录，`读头` 才补）
        果 = _自检.比一页(头, 轴行们)
        # 红也拒（2026-11-20 复审 P0-2）：红是「轴上重号／同一个身份好几行」，那是基座的事，
        # 红的时候撤号等于拿显示去盖基座——一个字节都不许写。
        if 果.get("轴行") is None or 果.get("档") == "红":
            raise 核不上("%s %s 撤号没核上身份：%s——拒，一个字节没写"
                         % (天字, 名, 果.get("话") or "轴上找不到跟这一页对得上的那一行"))
        核 = "核上 %s %s（档 %s）" % (果["轴行"]["段名"], 果["轴行"]["号"] or "轴上那行没号",
                                    果["档"])

    # 撤号：第一行写成 `日期 起止 · 会话 sid`（号那一格整格拿掉，不留空位）；
    # 改号：`日期 号 起止 · 会话 sid`，起止、会话照抄原字。
    if 撤:
        新首行 = "%s %s · 会话 %s" % (日外, 时外, 会话外)
    else:
        新首行 = "%s %s%s · 会话 %s" % (日外, "%s " % 新, 时外, 会话外)
    if 干跑:
        return "干跑：%s%s" % (新首行, ("（%s）" % 核) if 核 else "")

    # 备份：按原字节抄三份，已经备份过的不覆盖（留第一次那份原样）。临时页根时备份也跟着走，
    # 不许假页的「原样」占掉生产备份的位置（T8：手跑用临时页）。
    if 页根 is not None:
        背 = os.path.join(str(页根), ".备份", "认号改造-20261119", "页头", 天字, 名)
    else:
        背 = os.path.join(str(路径.工作区备份()), "认号改造-20261119", "页头", 天字, 名)
    os.makedirs(背, exist_ok=True)
    for 类, 路 in 首行们:
        靶 = os.path.join(背, "%s-%s.md" % (名, 类))
        if not os.path.isfile(靶):
            with open(路, "rb") as 源f, open(靶, "wb") as 靶f:
                靶f.write(源f.read())

    # 只换第一行：正文原样接在后面。
    # 两段式（复审 P1-5）：先把三份临时文件**全部**写好，全部就绪了才逐个 os.replace——
    # 这样「第三份写不出来」不会留下「前两份已经改了」的半截页；万一 replace 到一半失败
    # （杀毒锁文件、权限），拿刚才那份备份把已经换过的抄回去，一份都不留半改。
    待换 = []
    try:
        for 类, 路 in 首行们:
            正文 = io.open(路, encoding="utf-8", newline="").read()
            余 = 正文.split("\n", 1)
            # 原行尾照原样（复审 P3-11）：CRLF 的页不许被改成 LF，只换第一行的字。
            尾 = "\r" if 余[0].endswith("\r") else ""
            新文 = 新首行 + 尾 + ("\n" + 余[1] if len(余) == 2 else "\n")
            临 = os.path.join(目录, ".%s.tmp-%d" % (os.path.basename(路), os.getpid()))
            with io.open(临, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(新文)
                fh.flush()
                os.fsync(fh.fileno())
            待换.append((类, 路, 临))
        已换 = []
        try:
            for 类, 路, 临 in 待换:
                os.replace(临, 路)
                已换.append((类, 路))
        except OSError as e:
            # 换到一半炸了：已经换过的按备份抄回去（备份是动笔之前那一刻的原字节）。
            回滚糟 = []
            for 类, 路 in 已换:
                靶 = os.path.join(背, "%s-%s.md" % (名, 类))
                if not os.path.isfile(靶):
                    回滚糟.append("%s-%s（备份不见了）" % (名, 类))
                    continue
                try:
                    with open(靶, "rb") as 源f:
                        原 = 源f.read()
                    临回 = 路 + ".rollback-%d" % os.getpid()
                    with open(临回, "wb") as fh:
                        fh.write(原)
                        fh.flush()
                        os.fsync(fh.fileno())
                    os.replace(临回, 路)
                except OSError as e2:
                    回滚糟.append("%s-%s（%s）" % (名, 类, e2))
            尾话 = ("；回滚也失败：%s——请照备份手工抄回" % "、".join(回滚糟)
                    if 回滚糟 else "；已经换过的已按备份抄回")
            raise OSError("%s 的页换到一半失败（%s）%s" % (名, e, 尾话)) from None
    finally:
        for _类, _路, 临 in 待换:
            try:
                if os.path.isfile(临):
                    os.remove(临)
            except OSError:
                pass
    if 撤:
        return "撤了：%s（%s）" % (新首行, 核)
    return "改了：%s" % 新首行


# ---------------------------------------------------------------- 页自己那一份号（T12，2026-11-20；T21，2026-11-21 页侧领号）
#
# DECISION: 页头的号可以被程序读回来 | when: 2026-11-20 | cause: 木木 03:30 定「号由轴交给页，
# 此后页是号的主人」。原先页头那格只是显示，认号只问轴；要交，就得让页这一份能被机器读到。
#
# DECISION: 有页无轴，页自己走三道闸领号 | when: 2026-11-21 | cause: 木木 10:30 定「轴缺了，
# 页自己去领号」——页不能跟着没有字母号，不然后边补起来更麻烦。取号权按「缺了谁才轮到另一个」：
# 轴和页都在 → 只有轴取号、页照轴抄；有页无轴 → 页自己走 门房（认壳）→ 四格（判归属）→
# 位置（不占别人的地、段号查重），过了就用 轴本体.issue_label 领一个，写进页头（号同源）。
# 2026-11-21 14:26 木木把「页这边不许自己发号」这条老禁令当场作废、删掉：不留开关，也不留坟头。
#
# 只守一条（木木 10:56）：一个段只发一个号。所以页去领号之前先看段表这一段判过没有
# （甲/乙/丙/零）；判过就照抄、不再过第二遍闸（轴和页只要一个过了四格，天和号就定案，10:34）。
# 字数上限不查（木木 10:35）：那道闸管的是轴上那一行写多长，页不写行。

_RE_页目 = re.compile(r"^\d{2}\.\d{2}-\d{2}\.\d{2}$")
_三份类 = ("对话", "思考", "接力")


def _领号回(号="", 源="", 写="", 因="", 天="", 段名="", 闸=None):
    """页领号 的返回形：号/源/写/因 + 天/段名/闸（闸 是留给调用方按需填的，判序在 因 里说清）。"""
    return {"号": (号 or "").strip().upper(), "源": 源 or "", "写": 写 or "",
            "因": 因 or "", "天": 天 or "", "段名": 段名 or "", "闸": 闸 or {}}


def _起毫秒(天字, 页起):
    """页起 -> 整数毫秒；认不出回 None（不猜、绝不回落 0:00）。

    认这几种：datetime、epoch 毫秒/秒、"HH:MM[:SS]"、"YYYY-MM-DD HH:MM[:SS]"。
    小于一天的整数按「当天第几秒」算；问号 传的是 epoch 毫秒，走第一档。
    """
    if isinstance(页起, datetime.datetime):
        return _毫秒(页起 if 页起.tzinfo is not None else 页起.replace(tzinfo=TZ))
    if isinstance(页起, bool):
        return None
    if isinstance(页起, (int, float)):
        v = int(页起)
        if v >= 10 ** 11:
            return v
        if v >= 10 ** 9:
            return v * 1000
        if 0 <= v < 86400:
            零 = datetime.datetime.strptime(天字, "%Y-%m-%d").replace(tzinfo=TZ)
            return _毫秒(零 + datetime.timedelta(seconds=v))
        return None
    if isinstance(页起, str):
        try:
            return _毫秒(_时刻(页起, 天字, "页起"))
        except ValueError:
            return None
    return None


def _找这一页(天字, 起毫, 会话, 页根):
    """按「天 + 页起秒 + 会话」在页目录里找那一页 → (页目录名, 页头 dict, 因)。

    起比到**整秒**（页头就是秒级）；同一秒同壳落了两张就不猜是哪一张。
    页根 只在手跑/自测时给（临时副本）；生产给 None，问 路径.记忆()。
    """
    根 = os.path.join(str(页根), 天字) if 页根 is not None else os.path.join(str(路径.记忆()), 天字)
    try:
        名们 = sorted(os.listdir(根))
    except OSError:
        return "", None, "页目录不在：%s" % 根
    中 = []
    for 名 in 名们:
        if not _RE_页目.match(名) or not os.path.isdir(os.path.join(根, 名)):
            continue
        果, _因 = 读头因(os.path.join(根, 名))
        if 果 is None:
            continue
        if str(果.get("会话") or "").lower() != 会话.lower():
            continue
        if int(果["起秒"]) != int(起毫) // 1000:
            continue
        中.append((名, 果))
    if len(中) == 1:
        return 中[0][0], 中[0][1], ""
    if len(中) > 1:
        return "", None, "同一秒同壳落了 %d 张页（%s），不猜是哪一张" % (
            len(中), "、".join(名 for 名, _ in 中))
    return "", None, "这一秒没有这个会话的页（页起 %s）" % _秒(int(起毫))


def _读轴行们(天字):
    """当天轴正本里的段行 → (行们, 读不回来的话)。文件不在算空表；读坏了回空 + 一句因。"""
    try:
        from . import 轴 as 轴册
        原文 = str(轴册.读轴(天字).get("原文") or "")
    except FileNotFoundError:
        return [], ""
    except Exception as e:  # noqa: BLE001 —— 读不回来就说清，绝不拿半份去判
        return [], "轴正本读不出来（不猜）：%s: %s" % (type(e).__name__, e)
    from . import 轴门 as 轴门册
    return [行.rstrip("\r\n") for 行 in 原文.splitlines() if 轴门册.RE_LINE.match(行)], ""


def _读工作件行们(天字):
    """当天工作件（写轴的草稿）里的段行；读不到算空表——它是参考件，不是判据。

    2026-11-27 结构体检：草稿是写轴的私件，册不翻——改从门里要（共用.调("工作件行们")），
    行的过滤（RE_LINE）也搬进写轴那侧。
    """
    try:
        import 共用
        return [行.rstrip("\r\n")
                for 行 in (共用.调("工作件行们", 天字, str(路径.根())) or [])]
    except Exception:  # noqa: BLE001 —— 工作件读不到不影响领号
        return []


def _页号行们(天字, 页根):
    """当天页头上已有的号，拼成一行一条给 issue_label 读（号同源：页发过的号不许再发一遍）。

    只读；还没号/读不出的页跳过。多一个来源不会让号变小，只会防止「两张页领到同一个号」。
    """
    try:
        索引 = 号们(天字, 页根=页根)
    except Exception:  # noqa: BLE001 —— 页读不到不影响，轴那边照样能发号
        return []
    出 = []
    for _起, 中 in sorted(索引.items()):
        号 = str((中 or {}).get("号") or "").strip().upper()
        if not 号:
            continue
        出.append("- %s 00:00:00-00:00:01 [%s]" % (号, (中.get("会话") or "00000000")[:8]))
    return 出


def _轴行形状(天字, 头, 号):
    """把页头那对真起止拼成一行轴该有的样子（只用来过位置闸，不落盘）。

    跟 轴门.RE_LINE 同一个写法：`- 号 HH:MM:SS-HH:MM:SS [sid]`；跨零点的止带日期前缀。
    """
    起刻, 止刻 = 头["起"], 头["止"]
    号字 = ("%s " % 号) if 号 else ""
    if 止刻.date() != 起刻.date():
        return "- %s%s %s-%s %s [%s]" % (号字, 起刻.strftime("%Y-%m-%d"),
                                         起刻.strftime("%H:%M:%S"),
                                         止刻.strftime("%Y-%m-%d"),
                                         止刻.strftime("%H:%M:%S"), 头["会话"])
    return "- %s%s-%s [%s]" % (号字, 起刻.strftime("%H:%M:%S"),
                               止刻.strftime("%H:%M:%S"), 头["会话"])


def _把探测行放进去(正本行们, 探测行, 天字):
    """探测行放进当天正本行们 → (候选行们, 因)。

    同一 (壳, 起秒) 的老行有就**原地换掉**（轴回来要抄的就是这一行）；没有就按起秒插到该在
    的位置——跟 验金字塔 按列表顺序判金字塔是同一把尺。放不进去回 (None, 因)，不猜。
    """
    from . import 轴门 as 轴门册
    # 身份键 的 基准 要 date 对象（验金字塔 那边自己认字符串，这里别混）
    基准 = datetime.date.fromisoformat(天字)
    探键 = 轴门册.身份键(探测行, 基准)
    if 探键 is None:
        return None, "探测行拼出来认不出：%r" % (探测行,)
    _号, sid, 探起, _ = 探键
    出 = list(正本行们)
    for i, 行 in enumerate(出):
        k = 轴门册.身份键(行, 基准)
        if k and k[1] == sid and k[2] == 探起:
            出[i] = 探测行
            return 出, ""
    位 = len(出)
    for i, 行 in enumerate(出):
        k = 轴门册.身份键(行, 基准)
        if not k or k[2] is None:
            continue
        if k[2] > 探起:
            位 = i
            break
    出.insert(位, 探测行)
    return 出, ""


def _落页头号(回, 天字, 段名, 号, 会话字, 页根, 源):
    """把号写进三份页头（走现成的 改页头号，有备份、原子换），然后回报。

    号领到了却没写进页头＝等于没领：按失败回，不许装成功（下一次再领也不会因此多一个号，
    issue_label 是无状态的 max+1）。
    """
    try:
        话 = 改页头号(天字, 段名, 号, 会话=会话字, 页根=页根)
    except Exception as e:  # noqa: BLE001 —— 写不进去就是没领成
        return _领号回(天=天字, 段名=段名,
                       因="号 %s 领到了，可页头没写成（%s: %s）：这一页还是没号"
                           % (号, type(e).__name__, e))
    回.update({"号": 号, "源": 源, "写": 话})
    return 回


def _草稿挡(天字, 头, 会话字, 根=None):
    """这一步要不要被草稿挡住：回 (挡, 号, 话, 警)。

    2026-11-28 00:31 木木点出来的坏味道：这段判据原来埋在 段表认领 → 门房 → 四格 三道后面，
    要单测它就得伪造一整天的段表和壳账——那是判据位置放错了，不是测试难写。
    抽成一条纯判据：给 天／页头／壳／草稿根，只读草稿，回四样。

    2026-11-29 00:15 补门二（木木「开始做吧」）：认到轴行之后不能直接抄号，得拿五格判配不配——
    绿（近似重合／轴比页早一丢丢）照抄；黄（页包轴）照抄但要把多出来那两截的警报带出来；
    红（轴包页／相交／相离／体量倒挂）不抄也不发号，把差异写清；量不出就说不猜。

    挡＝真，号 空，话 说清为什么挡（配不上／有轴没证／问不到草稿）；
    挡＝真，号 有值，话 空（草稿上已经有号且判得过，照抄那一个，警 里带黄档警报）；
    挡＝假，号 空，话 空，警 空（草稿里没有这一段，往下走段表／四格／排号）。
    """
    import 共用  # 本册各处都是按需 import（不指望调用方先绑好）
    try:
        草 = 共用.调("工作件认段", 天字, int(头["起"].timestamp()), 会话字,
                     str(根 or 路径.根()))
    except Exception as e:  # noqa: BLE001 —— 问不到就不发号：不猜，说清卡在哪
        return (True, "", "问不到草稿（不猜、不发号）：%s: %s" % (type(e).__name__, e), "")
    if not 草:
        return (False, "", "", "")
    号 = str(草.get("号") or "").strip().upper()
    # 门二：认到这一行之后再判五格（2026-11-29 补）
    try:
        from . import 轴页 as 轴页册
        轴起, 轴止 = 轴页册.轴行起止秒(草.get("行"), 天字)
        判 = (轴页册.判配对(轴起, 轴止, int(头["起"].timestamp()), int(头["止"].timestamp()))
              if 轴起 is not None else None)
    except Exception:  # noqa: BLE001 —— 判不了就按缺数处理，不猜
        判 = None
    if 判 is None:
        return (True, "", "草稿里有这一段，可判不出配不配（缺数），不猜、不发号", "")
    # 2026-12-10 02:10 木木定：轴止还空（`??` 或没写）、可轴起跟页起对得上，就按起判。
    # 这是纸上「缺数例外」在领号这一侧的落地：页起止都在、页也认到了，就不该整道拒——
    # 今晚（12-09 21:56:23）就是卡在这：页起 21:56:23 跟轴起一秒不差，只因为轴止是 `??`
    # 被判缺数，号发不出去，正本也就一直没这一行。判配对那本册不动，只在这里放这一格。
    if ((not 判.get("配")) and str(判.get("类") or "") == "缺数"
            and 轴起 is not None and 轴止 is None):
        # 不拿容差：页这一侧本来就没有自己的时间尺（正本 339 项夹具盯着这一条）。
        # 起秒要一模一样——门一那道容差是轴那一侧的尺子，页不许自己拿一把。
        if int(轴起) == int(头["起"].timestamp()):
            判 = {"配": True, "类": "配上", "黄": False,
                 "警": "轴止还空，但起秒跟页起一模一样，按起判（缺数里唯一还走的那一格）"}
    if 判.get("配"):
        警 = 判.get("警") or ""
        if isinstance(警, (list, tuple)):
            警 = "；".join(str(x) for x in 警 if x)
        if not 号:
            return (True, "", "草稿里已有这一段（有轴没证）：%s —— 不领号，等轴那行补证"
                    % str(草.get("行") or "")[:80], "")
        return (True, 号, "", str(警 or ""))
    return (True, "",
            "这一页跟轴上那一行配不上（%s）：%s —— 不抄号、也不发新号"
            % (判.get("类") or "判不出", 判.get("说") or ""), "")


def 页领号(天, 页起, 会话, 页根=None):
    """有页无轴：页自己走 门房 → 四格 → 位置 三道闸领一个号，写进这一页的三份页头。

    给「天 + 页起 + 会话」：天 = "YYYY-MM-DD"（页目录那一层）；页起 = 这一页页头的起
    （datetime／"HH:MM[:SS]"／epoch 毫秒都认）；会话 = 8 位会话号；页根 只在手跑/自测时给
    临时副本，生产给 None（问 路径.记忆()）。

    判序（木木 2026-11-21 10:30／10:34／10:56 定，判序不许换）：
      零、读页头：已经有号 → 原样回它，一个字节不动（一个段只发一个号，不重发）；
      一、先看段表这一段判过没有（`段表.补轴认领`）：乙/零（已有号）→ 照抄；
          丙（段表判过这一段有错）→ 停，不动；认不出（不是甲/乙/丙/零）→ 停；
      二、门房：认壳（`门房.看`）；壳过不了 → 停；
      三、四格：判归属（`轴本体.qualify`）；refuse → 停；
      四、发号：`轴本体.issue_label`，拿当天 正本行 + 工作件行 + 页头上已有的号 一起算 max+1
          （号同源；页发过的号不许再发一遍）；
      五、位置：把这一行按页头真起止放进当天正本，过 `轴门.验金字塔`（不占别人的地）与
          `轴门.查身份`（段号查重）；拒、或者守卫要剪这一行 → 停，一个字不写；
      六、写页头：走现成的 `改页头号`（三份页一起改、有备份、原子换）。
    任何一步拿不到（页找不到、段界认不出、号算不出、闸拒、页头写不进）→ 不写、不猜，
    返回号空 + 因说清卡在哪；绝不回落成 0:00，也绝不按序编一个号。

    返回 {"号", "源", "写", "因", "天", "段名", "闸"}；源 ∈ 页头 / 段表 / 新发。
    """
    天字 = _天(天)
    会话字 = _会话号(会话, 必填=True)[:8].lower()
    起毫 = _起毫秒(天字, 页起)
    if 起毫 is None:
        return _领号回(天=天字, 因="页起 认不出（不猜、不回落 0:00）：%r" % (页起,))
    段名, 头, 因 = _找这一页(天字, 起毫, 会话字, 页根)
    if 头 is None:
        return _领号回(天=天字, 因=因)
    回 = _领号回(天=天字, 段名=段名)
    if 头["号"]:
        回.update({"号": 头["号"], "源": "页头",
                   "写": "没动（页头已经有号 %s）" % 头["号"]})
        return 回

    # 一、段表判过没有：判过就照抄，不再过第二遍闸（两次判可能判出两天，木木 10:34）。
    try:
        from . import 段表 as 段表册
        认 = 段表册.补轴认领(天字, 起秒=int(起毫 // 1000), 会话=会话字)
    except Exception as e:  # noqa: BLE001 —— 问段表失败等于判不了
        return _领号回(天=天字, 段名=段名,
                       因="段表问不到（不猜）：%s: %s" % (type(e).__name__, e))
    情形 = str(认.get("情形") or "")
    段 = 认.get("段") or {}
    if 情形 == "丙":
        return _领号回(天=天字, 段名=段名,
                       因="段表判过这一段有错（丙），不动：%s" % (认.get("诊断") or "没给诊断"))
    if 情形 in ("零", "乙"):
        号 = str(认.get("应改显示") or 认.get("号") or "").strip().upper()
        if not 号:
            return _领号回(天=天字, 段名=段名,
                           因="段表说这一段判过了（%s），却没给出号" % 情形)
        return _落页头号(回, 天字, 段名, 号, 会话字, 页根, "段表")
    if 情形 != "甲":
        return _领号回(天=天字, 段名=段名, 因="段表给的情形认不出（%r），不猜" % (情形,))
    段天 = str(段.get("天") or "")
    if 段天 and 段天 != 天字:
        return _领号回(天=天字, 段名=段名,
                       因="段界判这一段归 %s，不是页目录的 %s：天对不上，不动" % (段天, 天字))

    # 二、门房：这一步对页不做了（木木 2026-11-28 00:34：「他都压缩了、都剪成页了，
    # 你管它新壳脑壳呢」）。门房判的是「这个壳够不够格往正本落一行」，页不落行、只编号，
    # 壳的身份早由页目录和页头自己证明了。壳认不出那种事在下面读页头时就露出（读不到就不发号）。

    # 三、四格：判这一段落在哪一格（追加 / 补轴 / 新页）。走门（2026-11-27 结构体检）：

    # 三、四格：判这一段落在哪一格（追加 / 补轴 / 新页）。走门（2026-11-27 结构体检）：
    # 发号的唯一实现住在 写轴\轴本体，册不 import 模块——从门里要。
    import 共用
    from . import 轴门 as 轴门册
    正本行们, 读因 = _读轴行们(天字)
    if 读因:
        return _领号回(天=天字, 段名=段名, 因=读因)
    起字 = 头["起"].strftime("%H:%M:%S")
    try:
        模式, 码, 理由, 提示, _尾 = 共用.调("四格", 正本行们, 会话字, 起字)
    except Exception as e:  # noqa: BLE001 —— 四格没跑通等于没过
        return _领号回(天=天字, 段名=段名,
                       因="四格没跑通（不猜）：%s: %s" % (type(e).__name__, e))
    if 模式 == "refuse":
        return _领号回(天=天字, 段名=段名,
                       因="四格拒（码 %s）：%s%s" % (码, 理由 or "", ("；" + 提示) if 提示 else ""))

    # 四、发号之前先认草稿（木木 2026-11-27 22:41 拆的）：轴出生比刀早，号刀前就发在草稿上，
    # 正本要等落。判据抽在 _草稿挡 里（2026-11-28 00:31 木木点出：埋在管线里就没法单测）。
    _起 = 头["起"]
    挡, 草稿号, 挡因, 草稿警 = _草稿挡(天字, 头, 会话字)
    if 挡 and not 草稿号:
        return _领号回(天=天字, 段名=段名, 因=挡因)

    # 五、发号：当天正本 + 工作件 + 页头已有的号，一起算 max+1（号同源）。
    if 草稿号:
        新号, 源 = 草稿号, "草稿"
    else:
        号行们 = list(正本行们) + _读工作件行们(天字) + _页号行们(天字, 页根)
        # 2026-11-27 木木定的排队发号：先数有几个人在领、再按起点比先后（跨天带日期一起比）。
        # 走门，不直接 import 模块；排号 自己会在算不出人数时退回 issue_label。
        新号 = str(共用.调("排号", 号行们, 天字, 会话字,
                         _起.hour * 3600 + _起.minute * 60 + _起.second,
                         _起.strftime("%Y-%m-%d")) or "").strip().upper()
        源 = "新发"
    if not re.match(r"^[A-Z]+$", 新号 or ""):
        return _领号回(天=天字, 段名=段名,
                       因="号算不出（轴本体.issue_label 给的是 %r）" % (新号,))

    # 五、位置：把这一行按页头真起止放进当天正本，过 验金字塔 + 段号查重。
    候选, 拼因 = _把探测行放进去(正本行们, _轴行形状(天字, 头, 新号), 天字)
    if 候选 is None:
        return _领号回(天=天字, 段名=段名, 因=拼因)
    try:
        许, 门后, 位因 = 轴门册.验金字塔(候选, None, 天字)
    except Exception as e:  # noqa: BLE001 —— 位置守卫没跑通等于没过
        return _领号回(天=天字, 段名=段名,
                       因="位置守卫（验金字塔）没跑通（不猜）：%s: %s" % (type(e).__name__, e))
    if not 许:
        return _领号回(天=天字, 段名=段名,
                       因="位置守卫拒（不占别人的地）：%s" % ("；".join(位因) or "没给理由"))
    if 门后 != 候选:
        return _领号回(天=天字, 段名=段名,
                       因="位置守卫要剪这一行/改别人的止（不占别人的地，也不许它替我改）：%s"
                           % ("；".join(位因) or "它会把这一行剪短"))
    try:
        许2, 行号, 因2 = 轴门册.查身份(候选, 正本行们)
    except Exception as e:  # noqa: BLE001 —— 段号查重没跑通等于没过
        return _领号回(天=天字, 段名=段名,
                       因="段号查重没跑通（不猜）：%s: %s" % (type(e).__name__, e))
    if not 许2:
        return _领号回(天=天字, 段名=段名,
                       因="段号查重拒（第 %s 行）：%s" % (行号, "；".join(因2) or "没给理由"))

    # 六、写进三份页头（现成的 改页头号，不自己写文件）。
    得 = _落页头号(回, 天字, 段名, 新号, 会话字, 页根, 源)
    if 草稿警:                      # 黄档（页包轴）：号照抄，但把「内容可能缺失」那句带出去
        得["警"] = 草稿警
    return 得


def 问号(天, 起毫, 壳):
    """问一次「这一段领到号没有」→ (号, 号源)。有号就回；没号让页自己去领，领不到才回空。

    改口径（2026-11-21 14:26，木木）：「页这边不许自己发号」那条老禁令作废、已删。现在：
      · 段表认到号（页上持号，或轴上抄本）→ 直接回 (号, 号源)；
      · 段表也没有 → 让页自己去领（`页领号`：有页无轴才走三道闸；页还没切出来就领不了）；
      · 领不到 → ("","")。绝不按序编一个，也不拿 0:00 之类的假号顶上。
    页不找轴（2026-11-21 第二批 B）：这里问的是 `段表.认` 那一套判序（页先、轴抄本后），
    不拿钟点 ± 容差去扫轴行——那是轴发起那头（`写轴.轴认页`）的活，页这边不另立一条。
    可能写页头：页真在、页头确实没号、三道闸都过了，才写（`页领号` 负责，有备份、原子换）。
    段表 / 页 反过来 import 页，所以这里一律惰性装——import 这一刻不干活。
    老合同「不抛」照旧。
    """
    try:
        from . import 段表
        号, 源 = 段表.认(天, 起毫, 壳)
    except Exception:
        return ("", "")
    if 号:
        return (号 or "", 源 or "")
    try:
        果 = 页领号(天, 起毫, 壳)
    except Exception:  # noqa: BLE001 —— 问号 不抛
        return ("", "")
    新号 = str(果.get("号") or "").strip().upper()
    return (新号, "页") if 新号 else ("", "")


def _跨进天(起日, 止字, 天字):
    """跨天页能不能落在「起日之后」的天目录里 → True/False。只读、不抛。

    木木 2026-11-21 14:32 判天新口径：跨零点那一段按**哪边占的分钟多**归哪边划到那天，
    而页头写的永远是**起日**——所以跨天页会躺在比它页头日期晚的那一天目录里。
    只放这一种：起日是合法日期且早于目录天，止**写死了日期**、那个日期不早于目录天。
    止只写钟点的老页头没法证明它跨进哪天，照旧判「日期不对」。
    """
    if not re.match(r"^\d{4}-\d{1,2}-\d{1,2}$", 起日 or ""):
        return False
    if not (起日 < 天字):
        return False
    if not _带日期(止字):
        return False
    return 止字.strip().split(" ")[0] >= 天字


def _页头拆因(首行, 天字):
    """页头一行 → (dict, 因)；拆不出回 (None, (哪一格, 那一段原字))。只读、不抛。

    认的是 `_页头` 那一版：`日期 [号] 起–止 · 会话 sid`，号那一格可缺（老页、轴还没发号的页）。
    起止字按**原样**保留（不重新格式化——老页写 `19:16–19:18`、新页带秒，一律照抄），
    另给 起秒／止秒 两把整数尺子，`号原`／`时段`／`会话原` 三样留给调用方照抄原字。
    判法只有这一份：`_页头拆` 与 `改页头号` 都从这儿拆，不另立一套。
    「因」是给调用方报话用的：空／会话格／日期与起止／日期／起止／时刻。
    """
    行 = (首行 or "").rstrip("\r\n").strip()
    if not 行:
        return None, ("空", "")
    群 = 行.split(" · 会话 ")
    if len(群) != 2:
        return None, ("会话格", 行)
    左 = 群[0].split(" ")
    if len(左) < 2:
        return None, ("日期与起止", 行)
    if "–" in 左[1]:
        号字, 时段 = "", " ".join(左[1:])
    else:
        号字, 时段 = 左[1], " ".join(左[2:])
    起字, _中, 止字 = 时段.partition("–")
    if not 起字 or not 止字:
        return None, ("起止", 时段)
    if 左[0] != 天字 and not _跨进天(左[0], 止字, 天字):
        return None, ("日期", 左[0])
    try:
        起刻 = _时刻(起字, 左[0], "起")
        止刻 = _时刻(止字, 左[0], "止")
    except ValueError:
        return None, ("时刻", 时段)
    # 跨零点（2026-11-20 19:58 补）：老页头把跨天的止只写钟点（`23:50–00:31`、`23:26–00:32`），
    # 按同一天算就得到「止早于起」的脏行——段表跟着脏。止只写钟点、又早于起，就按次日算；
    # 跟 `切一段` 里那条跨零点折算同一个口径（带日期写死的止不猜）。
    if 止刻 < 起刻 and not _带日期(止字):
        止刻 = 止刻 + datetime.timedelta(days=1)
    号 = 号字.upper() if re.match(r"^[A-Za-z]+$", 号字 or "") else ""
    return {"号": 号, "起": 起刻, "止": 止刻,
            "起秒": int(_毫秒(起刻) // 1000), "止秒": int(_毫秒(止刻) // 1000),
            "会话": 群[1].strip()[:8], "会话原": 群[1].strip(), "号原": 号字,
            "时段": 时段, "日": 左[0], "首行": 行}, None


def _页头拆(首行, 天字):
    """页头一行 → dict；拆不出回 None。只读、不抛（拆法与「因」见 `_页头拆因`）。"""
    return _页头拆因(首行, 天字)[0]


def 读头因(页目录):
    """读一个页目录的页头 → (dict 或 None, 因)。因说清卡在哪一步拆不出。只读、不抛。

    因就这几类：`"目录不对"`（不是页目录）、`"三份都没有"`（三份 md 一个都没读到）、
    `("读不开", 路)`（页文件打不开）、`("解码错", 路)`（页文件不是 utf-8）、
    或 `_页头拆因` 给的那一格（如 `("会话格", 原行)`）。
    拆得出时因是 None。`读头` 只取前一项，行为跟以前一字不差。
    """
    目录 = os.path.abspath(os.fspath(页目录))
    if not os.path.isdir(目录):
        return None, "目录不对"
    名 = os.path.basename(目录.rstrip("\\/"))
    if not _RE_页目.match(名):
        return None, "目录不对"
    天字 = os.path.basename(os.path.dirname(目录.rstrip("\\/")))
    因 = "三份都没有"
    for 类 in _三份类:
        路 = os.path.join(目录, "%s-%s.md" % (名, 类))
        if not os.path.isfile(路):
            continue
        try:
            首行 = io.open(路, encoding="utf-8").readline()
        except OSError:
            因 = ("读不开", 路)
            continue
        except UnicodeDecodeError:
            # 2026-12-03 全审第 4 条：解码错原来没接住，一页坏字把后面所有页头一起阻断。
            # 单页降级，接着读下一份。
            因 = ("解码错", 路)
            continue
        果, 果因 = _页头拆因(首行, 天字)
        if 果 is not None:
            果["目录"] = 名
            return 果, None
        因 = 果因
    return None, 因


def 读头(页目录):
    """读一个页目录的页头 → dict（键同 `_页头拆`，另带「目录」）或 None。只读、不抛。

    天从目录的上一层目录名取（页就在 `<页根>\\<天>\\<段名>\\`），段名从本层取。
    优先 `-对话.md`，缺了往后找 `-思考.md`、`-接力.md`；三份都读不到、或第一行拆不出 → None。
    拆不出的原因见 `读头因`（这里只取果，行为跟以前一样）。
    """
    return 读头因(页目录)[0]


def 号们(天, 页根=None, 重键=None, 问题=None):
    """一天里所有页的号：{起秒: {...}}（值同 `读头`）。只读、不抛。

    页的起就是刀口，段表那边的段起也是刀口，所以这把键对得上；不用段名（分钟）去对。
    「号」可能是空串——这一段轴上还没发号，照样收进来，免得下游把「有页没号」当成「没有这一页」。
    同一个起秒落了两个页（不同壳同秒切）就不放进索引：宁可不认，也不给错号。

    `重键`（可选 set，2026-11-20 06:05 为 WB 挑1 加的）：把「因为同秒双页被撤出索引」的那些
    起秒塞进去，让上面（段表）能对这一秒**留一句话**——不然这一秒退回轴抄本，谁也看不见。
    `问题`（可选 list，2026-11-20 19:45 加）：名字是页目录、页头却拆不出的，往这里追加
    `{"目录": 名, "因": 读头因 的因}`——不然整页会静默消失。不给就照旧不报。
    """
    天字 = _天(天)
    根 = os.path.join(str(页根), 天字) if 页根 is not None else os.path.join(str(路径.记忆()), 天字)
    try:
        名们 = sorted(os.listdir(根))
    except OSError:
        return {}
    索引, 重 = {}, set()
    for 名 in 名们:
        if not _RE_页目.match(名) or not os.path.isdir(os.path.join(根, 名)):
            continue
        果, 因 = 读头因(os.path.join(根, 名))
        if 果 is None:
            # 页目录在、页头拆不出：整页不静默消失，交给调用方留一行（问题 给了才记）。
            if 问题 is not None:
                问题.append({"目录": 名, "因": 因})
            continue
        键 = 果["起秒"]
        if 键 in 索引:
            重.add(键)
            continue
        索引[键] = 果
    for 键 in 重:
        索引.pop(键, None)
    if 重键 is not None:
        重键.update(重)
    return 索引
