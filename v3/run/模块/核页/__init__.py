# coding: utf-8
"""核页：核一页原文页三份齐不齐、对话页每条正文在不在。

# DECISION: 做成模块（只 return 不 print） | when: 2026-11-12 | cause: 木木定的模块化——模块把结果交回主程序，由主程序对人说

源件是 `.dsh-switchman\\run\\check-pages.py`（老版靠 print 和退出码表达结果，这里一律改成返回值）。
只 return，没有一个 print，不 sys.exit，不起子进程。

对外函数（全部返回值）：
  解段名(名)            -> (起点分钟, 止点分钟) 或 None
  分钟差(a, b)          -> 两个「一天里的分钟」按 24 小时回绕的差
  规整段名(名)          -> "HH.MM-HH.MM"（页账的键就是这个口径）
  找页(页根, 段)        -> (页目录, 页目录名, 起点差, 止点差)；找不到抛 FileNotFoundError
  页正文(路径)          -> 一条一条正文的列表
  页指纹(页目录)        -> {"size": 字节数, "mtime": 秒} 或 None
  读账(账=None)         -> {"版本": int, "记录": {键: 记录}}
  写账(记录, 天, 账=None) -> {"写": 条数, "账": 路径}
  核一页(页目录, 原文=None, 会话目录=None, 事件目录=None) -> 见下
  核一天(天, 页根=None, 账=None, 会话目录=None, 事件目录=None, 记账=True) -> 见下
  核(天=None, 段=None, 页根=None, 账=None, 会话目录=None, 事件目录=None, 记账=True) -> 见下

核一页返回：
  {"页": 目录名, "齐": bool, "问题": [人话], "缺": ["-思考.md", ...],
   "空段": bool, "条": 正文条数, "对": 逐字对上条数, "字": 对上正文合计字数,
   "会话": 八位会话号或 "", "原文源": "会话日志" / "events 归档" / "调用方给的原文" / "",
   "原文备注": "" 或读源失败的原因, "原文条数": int,
   "对不上": [{"字数": n, "开头": 前 80 字}],
   "指纹": {"size":..., "mtime":...} 或 None, "目录": 页目录}
核一天 / 核返回：
  {"天": "2026-11-06", "段": 单页时的段名（按天时 ""）,
   "页": [上一层的字典...], "页数": int, "不过": 所有页问题条数之和,
   "齐": bool, "问题": ["页名：问题", ...],
   "账": {"写": 条数, "账": 路径}, "容差": {"起点差": 分, "止点差": 分}（只单页有，按天时 {}）}

路径一律问库（共用.调），本文件不写盘符、不数层数。原文的会话日志在 ~\\.dsh\\sessions 下，
共用库算不出来，所以留 会话目录 让调用方指路（跟 摘原话 一个口子）；events 归档在 场地\\archive\\events，
库没给这个名字，这里从 共用.调("场地") 往下接。

页账的**盘上形状**照旧是英文 {version, records:{"天|段"（带会话后缀的页是 "天|段|会话"）: {ok, pages, bad, mode, stamp, day, seg, at}}}——
放行闸（triple-core.js 的 pagesVerdict）读的就是这些字段名，改名字等于把闸废掉；
中文只活在返回结构里。mode 的 "seg"/"day" 对应中文的 单页/按天。

出错只抛 ValueError / FileNotFoundError，消息里写清该给什么：
  - 天 / 段 / 页目录 没给或给错                   -> ValueError
  - 页目录、这一天的页根、要核的那一页不在         -> FileNotFoundError
  - 页账形状坏了 / 读不出来                        -> ValueError（原文件一个字都不动，跟源件 exit 2 一个意思）
"""
# 2026-11-13 尺三：ImportError 兜底删了——经 main 拉起时 run 已在 sys.path，兜底根本执行不到。
import 共用

import datetime
import glob
import io
import json
import os
import re
import tempfile

try:
    import zstandard as zstd
except ImportError:  # 没装也先让模块能 import；真要读会话日志时再退回 events
    zstd = None

HEAD = re.compile(r"^\*\*.*?\[\d{2}:\d{2}:\d{2}\]\*\*$")
SIDRE = re.compile(r"会话\s+([0-9a-f]{8})")
# 段名：`04.12-04.43` / `4:12-4:43` 都认；切页脚本撞名时会给目录补 `-<8位十六进制>`
# （build-origin-day.py:231，如 `04.12-04.43-5fc9b3ab`），这里必须一起认。
SEGNAME = re.compile(r"^\s*(\d{1,2})[.:](\d{2})\s*[-–—]\s*(\d{1,2})[.:](\d{2})(?:-[0-9a-f]{8})?\s*$")
# 撞名时切页脚本补的那个 `-<sid8>`：页账的键要带上它，两个会话同钟点才不互相覆盖。
SIDSUF = re.compile(r"-([0-9a-f]{8})$")
# 容差与放行闸同口径：min(3 分钟, 段长/2)；短段给 3 分钟会跨到邻段去。
TOL_MIN = 3.0
# 合法空段的记号（2026-11-07 定）：它是记号不是内容，不拿它去跟原文对账。
空段记号 = {"（这段没有对话）", "(这段没有对话)", "（这段时间没有对话）"}
# 中文模式 -> 页账里那个英文 mode（闸那边只认 seg/day）
_模式 = {"单页": "seg", "按天": "day"}


def _文本(值, 名):
    """把参数收成干净字符串；给错类型就报人话，别让人猜。"""
    if isinstance(值, str):
        return 值.strip()
    if isinstance(值, os.PathLike):
        return os.fspath(值).strip()
    raise ValueError("%s 得是字符串或路径，你给的是 %r；给一个名字或一条路径" % (名, 值))


def _现在():
    """写账的时间戳：2026-11-12T12:18:05+08:00。

    口径跟源件一致（闸按 ISO 字符串的字典序比新旧）。时间值问库（共用.调("现在", "unix")），
    格式在这里拼——闸只认 ISO 这个形状。
    """
    return datetime.datetime.fromtimestamp(int(共用.调("现在", "unix"))).astimezone().isoformat(
        timespec="seconds"
    )


def _页径(页目录):
    """页目录参数 -> 绝对路径；没给/给错报 ValueError，不在报 FileNotFoundError。"""
    if 页目录 is None:
        raise ValueError(
            "核一页要一个页目录（里面有 名-对话.md / 名-思考.md / 名-接力.md）；"
            "也可以用 核(天=..., 段=...) 让库自己找"
        )
    路 = _文本(页目录, "页目录")
    if not 路:
        raise ValueError("页目录是空的；给一页的目录，像 记忆\\2026-11-06\\04.13-04.44")
    绝 = os.path.abspath(os.path.expanduser(路))
    if not os.path.isdir(绝):
        raise FileNotFoundError(
            "页目录不在：%s。核一页要一整页的目录（里面有 名-对话.md / 名-思考.md / 名-接力.md）" % 绝
        )
    return 绝


def _天(天):
    """天参数 -> "2026-11-06"；没给、形状不对、日子不存在都报 ValueError。"""
    if 天 is None:
        raise ValueError("要核哪一天？给一个天，像 2026-11-06")
    s = _文本(天, "天")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if not m:
        raise ValueError("天得写成 2026-11-06 这样，你给的是 %r" % (天,))
    try:
        datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise ValueError("天不存在：%s；给一个真日期，像 2026-11-06" % s) from None
    return s


def _页根(页根, 天):
    """这一天的页目录：问库（记忆/<天>）或调用方指路；不在报 FileNotFoundError。"""
    if 页根 is None:
        底 = os.path.join(str(共用.调("记忆")), 天)
    else:
        路 = _文本(页根, "页根")
        if not 路:
            raise ValueError("页根是空的；不给就按 记忆\\%s 找，要给就给一整天的目录" % 天)
        底 = os.path.abspath(os.path.expanduser(路))
    if not os.path.isdir(底):
        raise FileNotFoundError(
            "这一天的页目录不在：%s；先确认天给对了（%s），或者这一段还没切页" % (底, 天)
        )
    return 底


def _账路(账=None):
    """页账文件：问库（state/页账.json）或调用方指路；这里只定位置，不读也不建。"""
    if 账 is None:
        return os.path.join(str(共用.调("状态")), "页账.json")
    路 = _文本(账, "账")
    if not 路:
        raise ValueError("账是空的；不给就按 state\\页账.json 找，要给就给一个文件路径")
    绝 = os.path.abspath(os.path.expanduser(路))
    if os.path.isdir(绝):
        raise ValueError("账得是一个文件，不是目录：%s" % 绝)
    return 绝


def 解段名(名):
    """段名 -> (起点分钟, 止点分钟)；不是段名给 None。"""
    m = SEGNAME.match(str(名 or ""))
    if not m:
        return None
    时1, 分1, 时2, 分2 = (int(m.group(i)) for i in range(1, 5))
    # 2026-12-01 全审第 23 步第 2 条：原来只看形状不看范围，`99.99-00.00` 也认；
    # 进了 分钟差 会回绕出负数差，负差永远过得了容差那道排除、被当成「刚好命中」。
    # 现在时必须是 0-23、分必须是 0-59，越界的一律当认不出。
    if not (0 <= 时1 <= 23 and 0 <= 时2 <= 23 and 0 <= 分1 <= 59 and 0 <= 分2 <= 59):
        return None
    return (时1 * 60 + 分1, 时2 * 60 + 分2)


def 分钟差(a, b):
    """两个「一天里的分钟」差多少，按 24 小时回绕算（23:58 与 00:01 只差 3 分钟）。"""
    # 2026-12-01 全审第 23 步第 2 条：先把号归到 0..1439 再回绕；越界号直接减会算出负数，
    # 负数在找页那边永远不 `>tol`，等于把非法钟点当合法。
    a, b = int(a) % 1440, int(b) % 1440
    d = abs(a - b)
    return min(d, 1440 - d)


def 规整段名(名):
    """段名统一成 HH.MM-HH.MM（页账键里的起止部分就是这个口径；后缀 `-<sid8>` 在这里去掉）。"""
    p = 解段名(名)
    if p is None:
        return str(名 or "").strip()
    hm = lambda x: "%02d.%02d" % (x // 60, x % 60)
    return "%s-%s" % (hm(p[0]), hm(p[1]))


def _页身份(段):
    """页目录名 / 段名 -> (规整段名, 页目录上的会话号或 "")。

    会话号只认切页脚本撞名时补的那个 `-<sid8>` 后缀；没有就给 ""，键照旧两段。
    """
    名 = str(段 or "").strip()
    m = SIDSUF.search(名)
    return 规整段名(名), (m.group(1) if m else "")


def _账键(天, 段名, 会话=""):
    """页账的键：`天|段`，带会话后缀的页写成 `天|段|会话`。

    2026-12-01 外审第 23 步第 1 条：以前两个会话同钟点的页都按 `天|段` 写，后写的
    把先写的整条盖掉。现在把页目录上的 `-<sid8>` 并进键里，各记各的；没有会话后缀
    的页仍是两段键，老账原样能读，不做迁移。
    """
    return "%s|%s|%s" % (天, 段名, 会话) if 会话 else "%s|%s" % (天, 段名)


# 页头第一行：`2026-11-30 H 17:54:36–20:39:13 · 会话 3954db17`；跨天时止端把日期写全。
PAGEHEAD = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})\s+\S+\s+"
    r"(\d{2}):(\d{2}):(\d{2})\s*[-–—]\s*(?:(\d{4})-(\d{2})-(\d{2})\s+)?"
    r"(\d{2}):(\d{2}):(\d{2})"
)


def _页头真起止(目录):
    """读页头第一行拿到这一页的真起止（unix 秒）；没页头、认不出来给 None。"""
    名 = None
    for f in sorted(os.listdir(目录)):
        if f.endswith("-对话.md"):
            名 = f
            break
    if 名 is None:
        return None
    try:
        头 = io.open(os.path.join(目录, 名), encoding="utf-8", errors="replace").readline().strip()
    except OSError:
        return None
    m = PAGEHEAD.match(头)
    if not m:
        return None
    起 = datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                           int(m.group(4)), int(m.group(5)), int(m.group(6)))
    if m.group(7):
        止 = datetime.datetime(int(m.group(7)), int(m.group(8)), int(m.group(9)),
                               int(m.group(10)), int(m.group(11)), int(m.group(12)))
    else:
        止 = 起.replace(hour=int(m.group(10)), minute=int(m.group(11)), second=int(m.group(12)))
        if 止 <= 起:            # 只写钟点又比起点小：这是过了零点
            止 += datetime.timedelta(days=1)
    return int(起.timestamp()), int(止.timestamp())


def _页头对(want, 真):
    """请求的那一段跟页头真起止差多少分钟 → (起点差, 止点差, 整段包住吗)。

    2026-12-01 全审第 23 步第 3 条：同名目录以前见名就信、直接回 0 容差不读页头；
    页目录被重命名或还没重切时，名字说的是这一段、页里的内容却是另一段，核页就核错了页。
    这一处把「名字 → 页头真起止」的差算出来，让 找页 能拿它否决一个说谎的名字。
    """
    起秒, 止秒 = 真
    日零 = int(datetime.datetime.fromtimestamp(起秒).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp())
    段起, 段止 = 日零 + want[0] * 60, 日零 + want[1] * 60
    if 段止 < 段起:
        段止 += 86400
    if 段起 < 起秒 - 43200:      # 段名那一半在前一天的深夜
        段起, 段止 = 段起 + 86400, 段止 + 86400
    return ((段起 - 起秒) / 60.0, (止秒 - 段止) / 60.0,
            起秒 <= 段起 and 段止 <= 止秒)


def 找页(页根, 段):
    """单页请求找页目录：先精确（原样名，带后缀也认），再按页头真起止「包住」，最后容差。

    包住那一档（2026-11-30 加）是给「页名用刀口起、段名用第一拍」这种常差好几分钟的情况：
    只要段名那一段整个落在某张页的真起止里就认（几张都包住就取包得最紧的），不问名字差几分。
    容差口径照抄 triple-core.js 的 pagesVerdict：起点差、止点差都在
    `min(3 分钟, 段长/2)` 之内，取「起点差 + 止点差」最小的那一页（不取 readdir 里
    第一个碰上的——撞到邻段就核错了页）。
    返回 (目录路径, 页目录名, 起点差, 止点差)；找不到抛 FileNotFoundError。
    """
    名 = _文本(段, "段")
    if 解段名(名) is None:
        raise ValueError("段名认不出来：%r；要 04.13-04.44 或 4:13-4:44 这样的" % (段,))
    if 页根 is None:
        raise ValueError("找页要一个页根（这一天的页目录）；也可以直接调 核(天=..., 段=...)")
    底 = os.path.abspath(os.path.expanduser(_文本(页根, "页根")))
    if not os.path.isdir(底):
        raise FileNotFoundError("这一天的页目录不在：%s；先确认天给对了，或者页还没切" % 底)
    want = 解段名(名)
    span = want[1] - want[0] if want[1] >= want[0] else want[1] + 1440 - want[0]
    tol = min(TOL_MIN, max(1.0, span / 2.0))
    for cand in (名, 规整段名(名)):
        路 = os.path.join(底, cand) if cand else ""
        if not (cand and os.path.isdir(路)):
            continue
        # 2026-12-01 全审第 23 步第 3 条：读页头真起止再信这个名字。对不上就跳过，
        # 让后面的「包住／容差」去找真正盖住这一段的那一页；没页头的照旧按名字认。
        真 = _页头真起止(路)
        if 真 is None:
            return 路, cand, 0.0, 0.0
        起差, 止差, 包含 = _页头对(want, 真)
        if not 包含 and (起差 > tol or 止差 > tol):
            continue
        return 路, cand, 起差, 止差
    # 一档半、按「这一段整个落在页头真起止里」认（2026-11-30 加）。页名用的是刀口起
    # （17.54），段名用的是第一拍（17.58），两个常差好几分钟，下面那条 3 分钟容差够不着，
    # 明明有页也判「没切」。这一档只看包不包住，取包得最紧的那张；跨零点按页头那天算。
    包住 = []
    for 候选 in sorted(os.listdir(底)):
        if 解段名(候选) is None:
            continue
        路 = os.path.join(底, 候选)
        if not os.path.isdir(路):
            continue
        真 = _页头真起止(路)
        if 真 is None:
            continue
        起差, 止差, 包含 = _页头对(want, 真)
        if 包含:
            包住.append(((起差 + 止差), 候选, 起差, 止差))
    if 包住:
        包住.sort()
        return os.path.join(底, 包住[0][1]), 包住[0][1], 包住[0][2], 包住[0][3]
    best = None
    for 候选 in os.listdir(底):
        p = 解段名(候选)
        if p is None or not os.path.isdir(os.path.join(底, 候选)):
            continue
        路 = os.path.join(底, 候选)
        真 = _页头真起止(路)
        if 真 is not None:
            起差, 止差, 包含 = _页头对(want, 真)
            if not 包含 and (起差 > tol or 止差 > tol):
                continue
        else:
            起差, 止差 = 分钟差(p[0], want[0]), 分钟差(p[1], want[1])
            if 起差 > tol or 止差 > tol:
                continue
        score = 起差 + 止差
        if best is None or score < best[0]:
            best = (score, 候选, 起差, 止差)
    if best is None:
        raise FileNotFoundError(
            "在 %s 下找不到这一段的页目录（%s）；这一段还没切，或者段名跟页目录差得超过容差 %.1f 分钟"
            "，按页头真起止也装不下这一段"
            % (底, 规整段名(名), tol)
        )
    return os.path.join(底, best[1]), best[1], best[2], best[3]


def _拆正文(md):
    """把一整页 Markdown 切成一条一条正文；页头、--- 后面的附表都不算。"""
    body = md.split("\n---\n")[0]
    parts, cur = [], None
    for ln in body.split("\n"):
        if HEAD.match(ln.strip()):
            if cur is not None:
                parts.append("\n".join(cur).strip())
            cur = []
        elif cur is not None:
            cur.append(ln)
    if cur is not None:
        parts.append("\n".join(cur).strip())
    return [p for p in parts if p]


def 页正文(路径):
    """切出一页正文（一条一条）；文件不在抛 FileNotFoundError，读不出来抛 ValueError。"""
    p = os.path.abspath(os.path.expanduser(_文本(路径, "页")))
    if not os.path.isfile(p):
        raise FileNotFoundError("页文件不在：%s；给一页 .md 的路径" % p)
    try:
        md = io.open(p, encoding="utf-8").read()
    except OSError as e:
        raise ValueError("页文件读不出来：%s（%s）" % (p, e)) from None
    return _拆正文(md)


def 页指纹(页目录):
    """对话页指纹 {size, mtime(秒)}；没有对话页给 None。

    字段名必须与 triple-core.js 的 NOTE_STALE 分支一致（size / mtime，mtime 是秒）。
    """
    目录 = os.path.abspath(os.path.expanduser(_文本(页目录, "页目录")))
    if not os.path.isdir(目录):
        raise FileNotFoundError("页目录不在：%s；指纹要一页的目录" % 目录)
    convo = glob.glob(os.path.join(glob.escape(目录), "*-对话.md"))
    if not convo:
        return None
    try:
        st = os.stat(convo[0])
    except OSError:
        return None
    # 闸那边是 Math.floor(mtimeMs/1000)，这里 int(st_mtime) 对正数就是向下取整。
    return {"size": st.st_size, "mtime": int(st.st_mtime)}


def _脏话(名, 值):
    raise ValueError("%s 得是 {段名: 记录} 里的字典，你给的是 %r" % (名, type(值).__name__))


def _读账原(路):
    """读页账原样（英文形状，一个字段不改）；不存在算空账；形状坏了抛 ValueError。

    形状坏了**一个字都不许动原文件**——以前会拿空账顶上、把别的段的绿账整份抹掉，那是数据事故。
    """
    if not os.path.exists(路):
        return {"version": 1, "records": {}}
    try:
        raw = io.open(路, encoding="utf-8").read()
        old = json.loads(raw)
    except Exception as e:
        raise ValueError(
            "页账读不出来（%s）：%s；这份账得是 {version, records:{...}}，坏的账原文件一个字都不许动" % (路, e)
        ) from None
    if not isinstance(old, dict) or not isinstance(old.get("records"), dict):
        raise ValueError("页账形状不对（要 {version, records:{...}}）：%s" % 路)
    return old


def 读账(账=None):
    """读页账，返回 {"版本": int, "记录": {键: 记录}}；键是 "天|段"，带会话后缀的页是 "天|段|会话"。"""
    old = _读账原(_账路(账))
    版本 = old.get("version")
    return {"版本": 版本 if isinstance(版本, int) and not isinstance(版本, bool) else 1,
            "记录": dict(old["records"])}


def 写账(记录, 天, 账=None):
    """把这一次核过的段 upsert 进页账，整份重写（不追加）。

    记录 = {段名: {"齐": bool, "页": int, "不过": int, "模式": "单页"/"按天", "指纹": {...} 或无}}
    段名可以带页目录上的 `-<sid8>`：键会写成 "天|段|会话"，两个会话同钟点各记各的。
    返回 {"写": 条数, "账": 路径}；旧账坏了抛 ValueError，原文件一个字都不动。
    """
    天 = _天(天)
    if not isinstance(记录, dict):
        raise ValueError("写账要一份 {段名: 记录} 的字典，你给的是 %r" % type(记录).__name__)
    路 = _账路(账)
    now = _现在()
    old = _读账原(路)
    for 段, r in 记录.items():
        if not isinstance(r, dict):
            _脏话(段, r)
        段名, 会话 = _页身份(段)
        rec = {
            "ok": bool(r.get("齐")),
            "pages": int(r.get("页") or 1),
            "bad": int(r.get("不过") or 0),
            "mode": _模式.get(r.get("模式") or "按天", "day"),
        }
        指纹 = r.get("指纹")
        if isinstance(指纹, dict) and 指纹.get("size") is not None and 指纹.get("mtime") is not None:
            rec["stamp"] = {"size": int(指纹["size"]), "mtime": int(指纹["mtime"])}
        rec.update({"day": 天, "seg": 段名, "at": now})
        old["records"][_账键(天, 段名, 会话)] = rec
    old["version"] = 1
    old["at"] = now
    os.makedirs(os.path.dirname(路), exist_ok=True)
    # 2026-12-01 全审第 23 步第 5 条：原来临时文件名固定叫 `页账.json.tmp`，两个进程同时核页
    # 会写同一个临时文件，后换名的那个把前一个的半份内容顶上去。现在每次开一个唯一临时文件，
    # 换名仍是原子的；整份合并还是后写赢（没上锁，这一档留给调用方串行），至少不会写出坏账。
    fd, tmp = tempfile.mkstemp(prefix=".页账-", suffix=".tmp", dir=os.path.dirname(路) or ".")
    try:
        with io.open(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(old, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, 路)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {"写": len(记录), "账": 路}


def _会话根(会话目录):
    """会话日志不在场地里，在 ~\\.dsh\\sessions 下，共用库算不出来。

    所以留 会话目录 让调用方指路；只有没给时才用 expanduser("~") 兜底。
    """
    if 会话目录 is None:
        return os.path.join(os.path.expanduser("~"), ".dsh", "sessions")
    路 = _文本(会话目录, "会话目录")
    if not 路:
        return os.path.join(os.path.expanduser("~"), ".dsh", "sessions")
    return os.path.abspath(os.path.expanduser(路))


def _事件根(事件目录):
    """events 归档在 场地\\archive\\events；库没给这个名字，从 场地 往下接。"""
    if 事件目录 is None:
        return os.path.join(str(共用.调("场地")), "archive", "events")
    路 = _文本(事件目录, "事件目录")
    if not 路:
        return os.path.join(str(共用.调("场地")), "archive", "events")
    return os.path.abspath(os.path.expanduser(路))


def _逐行文本(行们):
    """从一行一条的会话事件里抠对话正文（跟源件一个口径）。"""
    out = []
    for 行 in 行们:
        行 = 行.strip()
        if not 行:
            continue
        o = json.loads(行)
        if not isinstance(o, dict):
            continue
        t = o.get("type")
        if t == "user/message":
            for c in (o.get("data") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "text" and c.get("text"):
                    out.append(c["text"].strip())
        elif t == "assistant/message":
            for c in ((o.get("data") or {}).get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "text" and c.get("text"):
                    out.append(c["text"].strip())
    return out


def _会话正文(sid, 会话目录):
    """从宿主会话日志（zstd，多帧）读这一会话的对话正文。返回 (正文列表或 None, 备注)。

    为什么认会话日志（2026-11-06 21:18）：events 归档在 19:17 那次重启后就停写了，
    拿它当原文基准会把 19:17 之后切出的每一页都判成「改过字」。
    """
    if zstd is None:
        return None, "没装 zstandard，解不开 .zstd 会话日志"
    底 = _会话根(会话目录)
    hits = glob.glob(os.path.join(glob.escape(底), "*", "session-%s*" % sid, "session.v4.jsonl.zstd"))
    if not hits:
        hits = glob.glob(os.path.join(glob.escape(底), "*", "*%s*" % sid, "session.v4.jsonl.zstd"))
    if not hits:
        return None, ""
    hits.sort(key=os.path.getmtime, reverse=True)
    try:
        with open(hits[0], "rb") as fh:
            rd = zstd.ZstdDecompressor().stream_reader(fh)
            return _逐行文本(io.TextIOWrapper(rd, encoding="utf-8", errors="replace")), ""
    except Exception as e:
        return None, "会话日志读不出来（%s）" % e


def _事件正文(sid, 事件目录):
    """从 events 归档读（会话日志读不出来时的退路）；找不到给 None。"""
    命中 = glob.glob(os.path.join(glob.escape(_事件根(事件目录)), "session-%s*.jsonl" % sid))
    if not 命中:
        return None
    命中.sort()
    try:
        return _逐行文本(io.open(命中[0], encoding="utf-8"))
    except OSError as e:
        raise ValueError("events 归档读不出来：%s（%s）" % (命中[0], e)) from None


def _找原文(sid, 会话目录, 事件目录):
    """先会话日志，再 events 归档；都没有给 (None, "", 备注)。"""
    列, 备注 = _会话正文(sid, 会话目录)
    if 列 is not None:
        return 列, "会话日志", 备注
    ev = _事件正文(sid, 事件目录)
    if ev is not None:
        return ev, "events 归档（会话日志读不出来时的退路）" if 备注 else "events 归档", 备注
    return None, "", 备注


def _收原文(原文):
    """调用方给的原文 -> 一条一条的列表。"""
    if isinstance(原文, str):
        return [原文]
    if isinstance(原文, (list, tuple)):
        return [str(x) for x in 原文 if str(x).strip()]
    raise ValueError("原文得是一条一条的列表（或一条字符串），你给的是 %r" % type(原文).__name__)


def _比对(正文, 原文列):
    """逐条对：整条命中、拼起来命中、或只差空白都算没改字；返回对不上的那几条。"""
    bigs = ["\n".join(原文列), "".join(原文列), "\n\n".join(原文列)]
    浓缩 = lambda s: re.sub(r"\s+", "", s)
    bigs_n = [浓缩(b) for b in bigs]
    坏 = []
    for t in 正文:
        if t in 原文列:
            continue
        if any(t in b for b in bigs):
            continue
        if any(浓缩(t) in b for b in bigs_n):
            continue
        坏.append(t)
    return 坏


def _收(结果):
    结果["齐"] = not 结果["问题"]
    return 结果


def 核一页(页目录, 原文=None, 会话目录=None, 事件目录=None):
    """核一页：三份齐不齐、对话页每条正文在不在原文里。问题记进 问题，不 print 也不抛页面问题。

    只有参数错（ValueError）和页目录不在（FileNotFoundError）抛；原文找不到、缺份、
    改字都只是这一页的 问题（跟源件按页记一条不过一个口径）。
    原文 可以给一条一条的列表（测试/调用方自带基准）；不给就按页头里的会话号去会话日志、
    再退 events 归档里找。
    """
    目录 = _页径(页目录)
    名 = os.path.basename(目录)
    结果 = {
        "页": 名, "齐": False, "问题": [], "缺": [], "空段": False,
        "条": 0, "对": 0, "字": 0, "会话": "", "原文源": "", "原文备注": "",
        "原文条数": 0, "对不上": [], "指纹": None, "目录": 目录,
    }
    convo = glob.glob(os.path.join(glob.escape(目录), "*-对话.md"))
    if not convo:
        结果["问题"].append("缺 -对话.md（这一段没有页）")
        结果["缺"].append("-对话.md")
        return _收(结果)
    convo.sort()
    对话 = convo[0]
    stem = 对话[: -len("-对话.md")]
    for suf in ("-思考.md", "-接力.md"):
        if not os.path.isfile(stem + suf):
            结果["问题"].append("缺 %s" % suf)
            结果["缺"].append(suf)
    try:
        # 2026-12-01 全审第 23 步第 5 条：指纹和正文原来分两次读（先 stat 再 open），
        # 两次之间页被改过就会拿新戳配旧文、或反过来。现在从同一个句柄 fstat 取戳。
        with io.open(对话, encoding="utf-8") as fh:
            md = fh.read()
            st = os.fstat(fh.fileno())
        结果["指纹"] = {"size": st.st_size, "mtime": int(st.st_mtime)}
    except OSError as e:
        结果["问题"].append("对话页读不出来（%s）" % e)
        return _收(结果)
    raw = md.split("\n---\n")[0]
    body_only = [l.strip() for l in raw.split("\n")[1:] if l.strip()]
    结果["空段"] = bool(body_only) and all(l in 空段记号 for l in body_only)
    正文 = _拆正文(md)
    # 空段的记号不是内容，不计条数（源件对它也不报条数）
    结果["条"] = 0 if 结果["空段"] else len(正文)
    头 = md.split("\n", 1)[0]
    m = SIDRE.search(头)
    结果["会话"] = m.group(1) if m else ""
    # 合法空段：页头以下只有记号，不算不过；记号混在真对话里照旧按正文核。
    if 结果["空段"]:
        if not m:
            结果["问题"].append("页头里没会话号")
        return _收(结果)
    if not 正文:
        结果["问题"].append("对话页空")
        return _收(结果)
    if 原文 is None:
        if not m:
            结果["问题"].append("页头里没会话号")
            return _收(结果)
        列, 源, 备注 = _找原文(m.group(1), 会话目录, 事件目录)
        结果["原文源"], 结果["原文备注"] = 源, 备注
        if 列 is None:
            话 = "原文找不到会话 %s（会话日志和 events 归档都没有）" % m.group(1)
            if 备注:
                话 += "：%s" % 备注
            结果["问题"].append(话)
            return _收(结果)
        原文列 = 列
    else:
        原文列 = _收原文(原文)
        结果["原文源"] = "调用方给的原文"
    结果["原文条数"] = len(原文列)
    坏 = _比对(正文, 原文列)
    结果["对"] = len(正文) - len(坏)
    结果["字"] = sum(len(t) for t in 正文 if t not in 坏)
    if 坏:
        结果["问题"].append("%d 条里只有 %d 条逐字对上" % (len(正文), 结果["对"]))
        结果["对不上"] = [{"字数": len(t), "开头": t[:80].replace("\n", " ")} for t in 坏]
    return _收(结果)


def _记录(页, 模式):
    """核一页的结果 -> 页账里那一条（中文形状）。"""
    rec = {"齐": 页["齐"], "页": 1, "不过": len(页["问题"]), "模式": 模式}
    if 页.get("指纹"):
        rec["指纹"] = 页["指纹"]
    return rec


def 核一天(天, 页根=None, 账=None, 会话目录=None, 事件目录=None, 记账=True):
    """核这一天的所有页（老版按天模式：没对话页的目录当它不存在）。返回见文件头。

    记账=False 就只核不写盘（测试、或调用方想先看结果再决定写不写）。
    """
    天 = _天(天)
    底 = _页根(页根, 天)
    页们, 记录 = [], {}
    for d in sorted(glob.glob(os.path.join(glob.escape(底), "*"))):
        if not os.path.isdir(d):
            continue
        if not glob.glob(os.path.join(glob.escape(d), "*-对话.md")):
            continue
        p = 核一页(d, 会话目录=会话目录, 事件目录=事件目录)
        页们.append(p)
        # 键按页目录原名给（带 `-<sid8>` 的页由写账拆成「段 + 会话」），两个会话同钟点不互相盖。
        记录[os.path.basename(d)] = _记录(p, "按天")
    账报 = {"写": 0, "账": _账路(账)}
    if 记录 and 记账:
        账报 = 写账(记录, 天, 账)
    问题 = ["%s：%s" % (p["页"], x) for p in 页们 for x in p["问题"]]
    # 2026-12-01 全审第 23 步第 4 条：零页不是「全过了」。原来这里 齐=True，上游把「这一天
    # 一页都没切出来」当成「核完没问题」，检查覆盖被误报成通过。现在零页只回 None（不知道），
    # 并把这个事实写进 问题，让看的人知道这一天根本没核。
    if not 页们:
        问题 = ["这一页都没有（%s）：没东西可核，不算齐" % (底,)]
    return {
        "天": 天, "段": "", "页": 页们, "页数": len(页们),
        "不过": sum(len(p["问题"]) for p in 页们),
        "齐": (None if not 页们 else (not 问题)), "问题": 问题, "账": 账报, "容差": {},
    }


def 核(天=None, 段=None, 页根=None, 账=None, 会话目录=None, 事件目录=None, 记账=True):
    """对账入口：给 段 就核这一页，不给就核这一天。返回见文件头。

    段名先精确同名，再容差匹配（跟放行闸同口径）。页不存在抛 FileNotFoundError——
    没切出页来就没东西可核，也不写账（写了就是一条对空目录的脏账）。
    """
    天 = _天(天)
    段名 = "" if 段 is None else _文本(段, "段")
    if not 段名:
        return 核一天(天, 页根=页根, 账=账, 会话目录=会话目录, 事件目录=事件目录, 记账=记账)
    if 解段名(段名) is None:
        raise ValueError("段名认不出来：%r；要 04.13-04.44 或 4:13-4:44 这样的" % (段,))
    d, 名, 起差, 止差 = 找页(_页根(页根, 天), 段名)
    p = 核一页(d, 会话目录=会话目录, 事件目录=事件目录)
    记录 = {名: _记录(p, "单页")}
    账报 = {"写": 0, "账": _账路(账)}
    if 记账:
        账报 = 写账(记录, 天, 账)
    问题 = ["%s：%s" % (p["页"], x) for x in p["问题"]]
    return {
        "天": 天, "段": 规整段名(段名), "页": [p], "页数": 1,
        "不过": len(p["问题"]), "齐": p["齐"], "问题": 问题, "账": 账报,
        "容差": {"起点差": 起差, "止点差": 止差},
    }


def 覆盖(页目录, 原文=None, 会话目录=None, 事件目录=None):
    """页里「该有的消息有没有漏」：按两边在源里的顺序对位，找中间被跳过去的。

    2026-11-30 加（外审扩展第 11 条）。`_比对` 只核「页里每条都能在原文里找到」，
    所以原文是「前因、结果、后续」、页里只抄了「结果」，或者抄成「后续、前因」，
    它都判过——那不等于收割完整。这里补一层：把页里正文按顺序在原文里对位，
    两个对位点之间原文里还有的**真消息**、页里却没有，就算漏，逐条记下来并附原文那一行。

    两条口径写明白：
      · 只报不判：「齐」还是原来那一套（改字核对）。要不要把齐升级到这一层，是口径决定，
        先给证据——所以本函数不改 核一页 的结论。
      · 只挑「像真消息」的：空行不算；程序投的（`[SWITCHMAN:` / `[程序]` / `Background subagent`）
        不算；不到 20 字的（「好」「嗯」这类）不算——不然满屏都是噪声。
    回 {"漏": [{"夹在": [上一处, 下一处], "原文": 行}], "页条": n, "源条": m, "注": ""}。
    """
    目录 = _页径(页目录)
    out = {"漏": [], "页条": 0, "源条": 0, "注": ""}
    convo = glob.glob(os.path.join(glob.escape(目录), "*-对话.md"))
    if not convo:
        out["注"] = "缺 -对话.md"
        return out
    convo.sort()
    try:
        md = io.open(convo[0], encoding="utf-8").read()
    except OSError as e:
        out["注"] = "对话页读不出来（%s）" % e
        return out
    正文 = _拆正文(md)
    out["页条"] = len(正文)
    列 = _收原文(原文) if 原文 is not None else None
    if 列 is None:
        m = SIDRE.search(md.split("\n", 1)[0])
        if m:
            列, _源, 备 = _找原文(m.group(1), 会话目录, 事件目录)
            out["注"] = 备 or ""
    if 列 is None:
        out["注"] = out["注"] or "没有原文基准，核不了漏"
        return out
    out["源条"] = len(列)

    def 像真消息(s):
        t = (s or "").strip()
        if len(t) < 20:
            return False
        for p in ("[SWITCHMAN:", "[程序]", "Background subagent"):
            if t.startswith(p):
                return False
        return True

    位 = []
    起 = 0
    for t in 正文:
        t = (t or "").strip()
        if not t:
            continue
        缩 = re.sub(r"\s+", "", t)
        for i in range(起, len(列)):
            if t == 列[i].strip() or 缩 == re.sub(r"\s+", "", 列[i]):
                位.append((i, t))
                起 = i + 1
                break
    if not 位:
        out["注"] = "页里这些正文一条都对不上原文的顺序位置（先看 _比对 的结论）"
        return out
    上一, 上句 = -1, "（页首）"
    for i, t in 位:
        for j in range(上一 + 1, i):
            if 像真消息(列[j]):
                out["漏"].append({"夹在": [上句, t], "原文": 列[j].strip()[:160]})
        上一, 上句 = i, t
    return out
