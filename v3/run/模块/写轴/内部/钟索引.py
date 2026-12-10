#!/usr/bin/env python
# -*- coding: utf-8 -*-
# DECISION: 钟只按「壳 + 段」存，不再按天 | when: 2026-11-18 | cause: 第十五件：段跨零点，按天切一定在零点丢拍（木木 11-18 03:10 定的病根）
# DECISION: 旧名字一律留成薄壳，按天折成绝对窗口去问新接口 | when: 2026-11-18 | cause: 轴本体.钟段/核段头、空壳、弯、门房都还在按老形状调，先保它们一个字不改照跑
"""钟索引 —— 只服务轴守卫的拍账（时间戳）。2026-11-18 第十五件：按段对齐，不再按天。

病根（木木 2026-11-18 03:10 定）
--------------------------------
段是跨零点的，钟按天切就一定在零点处丢拍：11-16 最后一行止于 21:09:36、11-17
第一行从 00:00:00 起，中间三个小时两边都没有；11-17 → 11-18 那四十三分钟的洞也
是同一个病。所以一份拍属于哪个壳、落在哪一段，由**段表**（`共用\册\段表.py`）说，
不由「天」说。

存哪儿、什么形状
----------------
    .dsh-switchman/state/clock/壳/<壳 8 位>.txt   # 新账：一个壳一份，块 = 一段
    .dsh-switchman/state/clock/<YYYY-MM-DD>.txt   # 旧账：按天投影，给还直读日文件的几处

壳文件里一块就是一段，**块的键是段起毫秒**——不是段号：号整段重发，拿号当键
一重发就漂。段与段的边界一律取段表的 `止`（下一刀或下一个壳首；`-` 表示这一段
还开着）。格式：

    # <壳> 钟 · 段对齐 · 2026-11-18 第十五件：钟按段对齐，不再按天
    # 块 = 一段：[段起毫秒] 段止毫秒|- 拍数；下一行起是拍（毫秒 木|夏）
    [1763511000000] 1763514000000 6
    1763511010000 木
    1763511040000 夏
    ...

块头自带拍数，读的时候对不上、或者拍到段外去了，整块丢掉（宁可当没有，也不喂脏账）。

新接口（签名里没有「天」）
------------------------
    建壳(cwd, 壳=None, dsh_home=None)   → (壳目录 或 None, 拍数, 是否可用)
    建段(cwd, 壳, 起, 止=None)          → (壳路, 拍数)
    拍们(cwd, 壳, 起, 止=None)          → [(毫秒, '木'|'夏')]
    拍们_带覆盖(cwd, 壳, 起, 止=None)   → {"拍": [...], "状态": 五种之一, "依据": "..."}
    段拍(cwd, 壳, 起)                   → [(毫秒, '木'|'夏')]

    覆盖元数据（2026-12-02 外审第 1 条）：块头后面可以跟一行
    `# 覆盖 覆盖起毫秒 覆盖止毫秒`，写「这段账实际读到了哪一段」。零拍段也留块
    （拍数 0 + 覆盖行），于是「账建过、确实零拍」和「这一天压根没建」能分开。
    老账没有这行 → `拍们_带覆盖` 回「未知」，绝不当「已覆盖零拍」用。

时间一律**毫秒**（跟段表一个口径），窗口 **[起, 止) 左闭右开**：段表的 `止` 是下一刀，
那一刻属于下一段；`止=None` 表示到最新。跨零点不用调用方自己拆。

旧名字的语义没改，仍是薄壳（按天折成绝对窗口去问新接口），行里标了「旧路，调用方迁完再删」：
`read_clock` / `write_clock` / `build_day` / `build_all` / `ticks_between` / `next_tick_after` /
`last_tick` / `小单子` / `单子`。`first_tick` / `span_note` / `gap_spans` 三个零调用的已删
（2026-11-20 全仓复核：v3 生产路径和写轴测试都不调）。

什么算「一拍」
------------
- 木：`user/message` 且 kind ∈ (user, dictation) 且不是程序投的（attrib.is_program）。
  到线作业单、runtime-context、skill-catalog 这些一律不算 —— 判据借 attrib.py，不在这儿另写一份。
- 夏：`assistant/message` 且正文里有非空 text。只有 tool-call 的空转步不算（一天几百个，
  抄进来就把「小账本」撑成「大账本」了）。

依赖
----
读 `~/.dsh/sessions/.../*.zstd` 要 zstandard。**没有就静默退化**（返回不可用），
绝不让调用方崩；缺库时老的日文件照旧读得到（`_读旧天`）。
"""
import bisect
import datetime
import glob
import io
import json
import os
import re
import sys

TZ = datetime.timezone(datetime.timedelta(hours=8))
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HEAD_RE = re.compile(r"^\[([0-9a-z]{8})\]\s+(\d+)\s+拍\s+(\d{2}:\d{2}:\d{2})-(\d{2}:\d{2}:\d{2})\s*$")
TICK_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})\s+([木夏])\s*$")
# 新账：块头 `[段起毫秒] 段止毫秒|- 拍数`，一行一拍 `毫秒 木|夏`。
块头_RE = re.compile(r"^\[(\d{10,})\]\s+(\d{10,}|-)\s+(\d+)\s*$")
毫拍_RE = re.compile(r"^(\d{10,})\s+([木夏])\s*$")
# 覆盖元数据（2026-12-02 加）：紧跟在块头后面的一行注释，写「这段的账实际读到了哪一段」。
# 老账没有这一行 → 未知，绝不当成「已覆盖零拍」（外审龙娘 2026-12-02 第 1 条）。
覆盖_RE = re.compile(r"^#\s*覆盖\s+(\d{10,})\s+(\d{10,})\s*$")
# 五种状态是「空表怎么解」的判据；完整且真有拍时另记「已覆盖」（有拍不是零拍）。
覆盖状态们 = ("已覆盖零拍", "部分覆盖", "未建", "读坏", "未知")

版 = "2026-11-18 第十五件：钟按段对齐，不再按天"
壳子目录 = "壳"
偏移子目录 = "偏移"
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
_偏移块 = 65536
_TIME_FAST_RE = re.compile(r'"time"\s*:\s*(\d{12,}(?:\.\d+)?)')

# 这些 kind 不是木木说的话（程序投的），就算 kind=user 也要挡掉。
# 判据只有 attrib.py 一份；这里只是借过来用，别再写一份表。
# 2026-11-14 02:23 搬进写轴内部，改名「钟索引」：册里的「钟」是现在几点，这件是对话拍子的
# 索引，两样东西不许再共用一个名字（收口闸第一条点名的「同名不同物」）。
# 判据借 V3 册里那一份（共用.册.归属），不再 import attrib、也不再往 sys.path 插东西。
from 共用.册 import 归属 as attrib  # noqa: E402

WOOD_KINDS = attrib.HUMAN_KINDS

try:
    import zstandard as _zstd
except Exception:  # 没装 zstandard：整个模块退化，调用方照旧走老路
    _zstd = None


def available():
    return _zstd is not None


# ---------------------------------------------------------------- 路径

def sessions_root(cwd, dsh_home=None):
    """会话日志目录：`~/.dsh/sessions/--<cwd 拍扁>--`。

    DSH 把工作区绝对路径里的 `\\ / :` 全换成 `-`，两头再包 `--`。
    推导不出来就返回 None（宁可不建索引，也不猜错目录去读别人的会话）。
    """
    home = dsh_home or os.path.expanduser("~/.dsh")
    base = os.path.join(home, "sessions")
    if not os.path.isdir(base):
        return None
    flat = re.sub(r"[\\/:]+", "-", os.path.abspath(cwd)).strip("-")
    want = "--%s--" % flat
    cand = os.path.join(base, want)
    if os.path.isdir(cand):
        return cand
    # 退一步：按目录名前缀模糊找（路径可能有大小写/短名差异）
    for d in os.listdir(base):
        if d.lower() == want.lower():
            return os.path.join(base, d)
    return None


def clock_dir(cwd):
    return os.path.join(cwd, ".dsh-switchman", "state", "clock")


def clock_path(cwd, day):
    """旧路（调用方迁完再删）：老的日文件路径，弯 / 门房 / 轴门还在直读它。"""
    return os.path.join(clock_dir(cwd), "%s.txt" % day)


def 壳目录(cwd):
    """新账的目录：一个壳一份文件，住在 `state/clock/壳/` 底下。"""
    return os.path.join(clock_dir(cwd), 壳子目录)


def 壳路(cwd, 壳):
    return os.path.join(壳目录(cwd), "%s.txt" % _壳名(壳))


def 偏移目录(cwd):
    """2026-12-08 T1-A：按壳记录每个日志文件的 zstd 帧头字节偏移与已扫拍/跨度。"""
    return os.path.join(clock_dir(cwd), 偏移子目录)


def 偏移路(cwd, 壳):
    return os.path.join(偏移目录(cwd), "%s.json" % _壳名(壳))


def _壳路_在(钟根, cwd, 壳):
    """壳文件路径：钟根 给了就直接用它（夹具/扫虚段指到临时盘），否则走 cwd 的默认树。"""
    if 钟根:
        return os.path.join(str(钟根), 壳子目录, "%s.txt" % _壳名(壳))
    return 壳路(cwd, 壳)


def _壳名(壳):
    """壳号统一成 8 位小写（日志目录名、轴行、段表都只带这 8 位）。"""
    return str(壳 or "").replace("session-", "").strip().lower()[:8]


# ---------------------------------------------------------------- 时间

def _天底毫(day):
    """某天的 00:00:00 毫秒（本机时区）。"""
    d = datetime.datetime.strptime(str(day), "%Y-%m-%d").replace(tzinfo=TZ)
    return int(d.timestamp() * 1000)


def _日(ms):
    return datetime.datetime.fromtimestamp(float(ms) / 1000, TZ).strftime("%Y-%m-%d")


def hm(sec):
    return "%02d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60)


# ---------------------------------------------------------------- 读源

def _iter_jsonl(path):
    """逐个事件 yield。读不了就 yield 空（调用方当没有数据）。"""
    if _zstd is None:
        return
    try:
        with open(path, "rb") as fh:
            raw = _zstd.ZstdDecompressor().stream_reader(fh).read()
    except Exception:
        return
    for ln in raw.decode("utf-8", "replace").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            o = json.loads(ln)
        except Exception:
            continue
        # 2026-12-08 22:12（二夏）：真实会话日志里混着裸数字行（12 行，形如 `3`），
        # json.loads 出来是 int，下游 `_一拍(o)` 直接 AttributeError，整趟扫描炸掉。
        # 坏行/非对象行一律当没有这一行，跟上面 JSON 坏行一个待遇。
        if not isinstance(o, dict):
            continue
        yield o


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for x in content:
            if isinstance(x, dict) and x.get("type") == "text":
                t = x.get("text")
                if isinstance(t, str):
                    out.append(t)
        return "".join(out)
    return ""


def _is_program(text):
    """程序投的消息（[SWITCHMAN: / [程序] 开头）。判据只有 attrib.py 一份。"""
    return attrib.is_program(text or "")


def _一拍(o):
    """一行日志算不算一拍 → '木' / '夏' / None。判据就这一份，日志与旧接口共用。"""
    t = o.get("type") or ""
    if t not in ("user/message", "assistant/message"):
        return None
    ts = o.get("time")
    if not isinstance(ts, (int, float)) or ts <= 0:
        return None
    d = o.get("data") or {}
    if t == "user/message":
        kind = ((d.get("source") or {}).get("kind") or "")
        if kind not in WOOD_KINDS:
            return None
        txt = _text_of(d.get("content"))
        if not txt.strip() or _is_program(txt):
            return None
        return "木"
    msg = d.get("message") or {}
    txt = _text_of(msg.get("content"))
    if not txt.strip():
        return None  # 纯 tool-call 的空转步不算一拍
    return "夏"


def ticks_of_session(path):
    """旧路（调用方迁完再删）：一个会话日志里所有「拍」：[(hms, '木'|'夏', day)]。

    day 用本机时区归属（跨轴零点也一样按真实日期分，不折算）。
    """
    out = []
    for o in _iter_jsonl(path):
        who = _一拍(o)
        if not who:
            continue
        dt = datetime.datetime.fromtimestamp(o["time"] / 1000, TZ)
        out.append((dt.strftime("%H:%M:%S"), who, dt.strftime("%Y-%m-%d")))
    out.sort(key=lambda x: x[0])
    return out


def 拍们_日志(路们):
    """一个壳的日志们里所有的拍 → [(毫秒, '木'|'夏')]，按时间升序。

    同一毫秒同一人只留一条：一个会话目录里有时不止一份日志，拼起来会重叠，
    重算一遍账不该把同一句话数成两拍。
    """
    out = []
    for p in 路们:
        for o in _iter_jsonl(p):
            who = _一拍(o)
            if not who:
                continue
            out.append((int(round(float(o["time"]))), who))
    out.sort(key=lambda t: t[0])
    去重 = []
    for t in out:
        if 去重 and 去重[-1] == t:
            continue
        去重.append(t)
    return 去重


def session_files(cwd, dsh_home=None):
    """{sid8: [zstd 路径, ...]}"""
    root = sessions_root(cwd, dsh_home)
    if not root:
        return {}
    out = {}
    for d in os.listdir(root):
        p = os.path.join(root, d)
        if not os.path.isdir(p) or not d.startswith("session-"):
            continue
        sid = d[len("session-"):][:8].lower()
        if not re.match(r"^[0-9a-z]{8}$", sid):
            continue
        fs = sorted(glob.glob(os.path.join(p, "*.zstd")))
        if fs:
            out[sid] = fs
    return out


# ---------------------------------------------------------------- 段表（边界只认它）

def _段行们():
    """日志界的全部行（毫秒）——钟要的是日志界，不是页清单。读不到（没装 zstandard / 没日志）→ []，退化成一天一块。"""
    try:
        from 共用.册 import 段表
        return 段表.日志表()
    except Exception:  # noqa: BLE001 —— 段表只是边界，读不到不许把钟带崩
        return []


def _段止(起):
    """段表里起毫秒为 `起` 的那一段，止是几毫秒（未完 → None）。查不到也 None。"""
    for 行 in _段行们():
        if int(行["起"]) == int(起):
            return int(行["止"]) if 行["止"] is not None else None
    return None


def _归块(拍, 行们):
    """[(毫秒, 谁)] → {段起毫秒: {"止": 毫秒|None, "拍": [...]}}。

    每拍按段表找它落在哪一段；落不进任何段（段表没扫到这个壳、或在第一个界之前）的，
    按「天底」兜一块——一天一块是旧路兜底，只为不丢拍，不冒充段。
    """
    rows = sorted((r for r in 行们 if int(r.get("起") or 0)), key=lambda r: int(r["起"]))
    界们 = [int(r["起"]) for r in rows]
    块 = {}
    for ms, who in sorted(拍, key=lambda t: t[0]):
        i = bisect.bisect_right(界们, ms) - 1
        if i >= 0:
            r = rows[i]
            止 = int(r["止"]) if r["止"] is not None else None
            if 止 is None or ms < 止:
                键 = 界们[i]
                块.setdefault(键, {"止": 止, "拍": []})["拍"].append((ms, who))
                continue
        键 = _天底毫(_日(ms))
        块.setdefault(键, {"止": 键 + 86400000, "拍": []})["拍"].append((ms, who))
    return 块


# ---------------------------------------------------------------- 新账读写

def _读壳_详情(cwd, 壳, 钟根=None):
    """一壳的账 + 它能不能读 → {"路","在","可读","坏","块"}。

    块 → {段起毫秒: {"止": int|None, "拍": [(毫秒, 谁)], "覆盖起": int, "覆盖止": int}}。
    块头对不上（拍数不符 / 拍到段外）就整块丢掉，并记「坏」：宁可当没有，也不喂脏账。
    `# 覆盖 起 止` 是 2026-12-02 加的覆盖元数据；老账没有它，块照读、状态留给调用方判「未知」。
    """
    p = _壳路_在(钟根, cwd, 壳)
    r = {"路": p, "在": os.path.exists(p), "可读": True, "坏": False, "块": {}}
    if not r["在"]:
        return r
    try:
        lines = io.open(p, encoding="utf-8", errors="replace").read().splitlines()
    except Exception:
        r["可读"] = False
        r["坏"] = True
        return r
    out = {}
    cur = None
    claim = None   # (拍数, 止毫秒|None)
    buf = []
    cov = None
    bad = [False]

    def flush():
        if cur is None or claim is None:
            return
        n, 止 = claim
        if len(buf) != n:
            bad[0] = True
            return
        if any(ms < cur or (止 is not None and ms >= 止) for ms, _w in buf):
            bad[0] = True  # 拍到段外去了：这一段是坏的
            return
        b = {"止": 止, "拍": buf}
        if cov is not None:
            b["覆盖起"], b["覆盖止"] = cov
        out[cur] = b

    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            m = 覆盖_RE.match(s)
            if m:
                # 覆盖行必须紧跟块头、在拍之前；位置不对就是格式坏。
                if cur is None or buf:
                    bad[0] = True
                else:
                    c0, c1 = int(m.group(1)), int(m.group(2))
                    if c0 > c1:
                        bad[0] = True
                    else:
                        cov = (c0, c1)
            continue
        m = 块头_RE.match(s)
        if m:
            flush()
            cur = int(m.group(1))
            buf = []
            cov = None
            止字 = m.group(2)
            claim = (int(m.group(3)), (int(止字) if 止字 != "-" else None))
            continue
        t = 毫拍_RE.match(s)
        if t and cur is not None:
            buf.append((int(t.group(1)), t.group(2)))
            continue
        bad[0] = True   # 认不出的行：文件格式坏了
    flush()
    r["块"] = out
    r["坏"] = bad[0]
    return r


def _读壳(cwd, 壳):
    """一壳的块 → {段起毫秒: {"止": int|None, "拍": [...], "覆盖起":..., "覆盖止":...}}。

    旧签名原样保留；老调用方只认「止 / 拍」，覆盖字段多出来不影响它们。
    """
    return _读壳_详情(cwd, 壳)["块"]


def _写壳(cwd, 壳, 块):
    """原子写一壳的账 → (路, 真拍数)。块按段起毫秒排，块内按毫秒排。"""
    d = 壳目录(cwd)
    os.makedirs(d, exist_ok=True)
    行 = ["# %s 钟 · 段对齐 · %s · 只服务轴守卫，别读原文" % (_壳名(壳), 版),
          "# 块 = 一段：[段起毫秒] 段止毫秒|- 拍数；下一行起是拍（毫秒 木|夏）",
          "# 覆盖 = 紧跟在块头后：# 覆盖 覆盖起毫秒 覆盖止毫秒（老账没有这行 → 未知）"]
    总 = 0
    for 键 in sorted(块):
        b = 块[键]
        拍 = sorted(b["拍"], key=lambda t: t[0])
        有覆盖 = b.get("覆盖起") is not None and b.get("覆盖止") is not None
        if not 拍 and not 有覆盖:
            continue
        行.append("[%d] %s %d" % (键, b["止"] if b["止"] is not None else "-", len(拍)))
        if 有覆盖:
            行.append("# 覆盖 %d %d" % (int(b["覆盖起"]), int(b["覆盖止"])))
        行 += ["%d %s" % (ms, w) for ms, w in 拍]
        总 += len(拍)
    p = 壳路(cwd, 壳)
    tmp = os.path.join(d, ".%s.tmp-%d" % (os.path.basename(p), os.getpid()))
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(行) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, p)
    return p, 总


def _壳们(cwd):
    """新账里已经有文件的壳，升序。"""
    try:
        return sorted(os.path.splitext(n)[0] for n in os.listdir(壳目录(cwd))
                      if n.endswith(".txt") and not n.startswith("."))
    except OSError:
        return []


# ---------------------------------------------------------------- 覆盖元数据（2026-12-02）

def _日志跨度(路们):
    """这些会话日志里事件的最早 / 最晚毫秒 → (起, 止, 都能读吗)。

    覆盖元数据只能写「账实际读到了哪一段」：日志读不动（解压失败、坏文件）就
    不许冒充覆盖，回 ok=False，调用方不写覆盖行（读口会回「未知」）。
    """
    if _zstd is None:
        return (None, None, False)
    起 = None
    止 = None
    能读 = True
    for p in 路们:
        try:
            with open(p, "rb") as fh:
                raw = _zstd.ZstdDecompressor().stream_reader(fh).read()
        except Exception:
            能读 = False
            continue
        for ln in raw.decode("utf-8", "replace").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                o = json.loads(ln)
            except Exception:
                continue
            if not isinstance(o, dict):
                continue
            ts = o.get("time")
            if not isinstance(ts, (int, float)) or ts <= 0:
                continue
            ms = int(round(float(ts)))
            if 起 is None or ms < 起:
                起 = ms
            if 止 is None or ms > 止:
                止 = ms
    return (起, 止, 能读)


def _夹覆盖(键, 止, 日志起, 日志止):
    """块 [键, 止) 与日志实际读到的 [日志起, 日志止] 的交集 → (覆盖起, 覆盖止)。

    交集可以是空的（覆盖起 == 覆盖止）：那表示账没读到这一段，读口会判「部分覆盖」，
    绝不当成「已覆盖零拍」。
    """
    键 = int(键)
    c0 = max(键, int(日志起))
    # 日志跨度是「最后一个事件的时刻」，覆盖区间是左闭右开：末尾 +1 毫秒，
    # 免得建段/建壳恰好在末拍那一刻收尾时，那一拍被算到覆盖外面去。
    日志末 = int(日志止) + 1
    if 止 is None:
        e = 日志末
    else:
        e = min(int(止), 日志末)
    c1 = max(c0, int(e))
    return (c0, c1)


def _补壳覆盖(块, 行们, 壳, 日志起, 日志止):
    """建壳时补覆盖：这一段账读了哪些段，就写哪些段。

    段表里的每一段都给一个块（哪怕这一段零拍），块里带覆盖元数据；段表没扫到的
    拍按天兜的块，也按日志跨度夹一次。零拍段从此能和「没建」分开。
    """
    s = _壳名(壳)
    见到 = set()
    for r in 行们:
        if _壳名(r.get("壳")) != s or r.get("起") is None:
            continue
        键 = int(r["起"])
        止 = None if r.get("止") is None else int(r["止"])
        b = 块.setdefault(键, {"止": 止, "拍": []})
        b["止"] = 止
        b["覆盖起"], b["覆盖止"] = _夹覆盖(键, 止, 日志起, 日志止)
        见到.add(键)
    for 键, b in 块.items():
        if 键 in 见到:
            continue
        b["覆盖起"], b["覆盖止"] = _夹覆盖(键, b.get("止"), 日志起, 日志止)


def _合并去重拍(拍们):
    """按时间升序排序并去除完全相同的 (毫秒, '木'|'夏') 重复项。"""
    out = sorted(拍们, key=lambda t: t[0])
    去重 = []
    for t in out:
        if 去重 and 去重[-1] == t:
            continue
        去重.append(t)
    return 去重


def _读偏移(cwd, 壳):
    """读取一壳的增量偏移态；缺失或损坏时回空字典（自动退回全量重建）。"""
    p = 偏移路(cwd, 壳)
    if not os.path.isfile(p):
        return {}
    try:
        with io.open(p, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or data.get("版本") != 1:
            return {}
        files = data.get("文件")
        return files if isinstance(files, dict) else {}
    except Exception:
        return {}


def _写偏移(cwd, 壳, 文件态):
    """原子写一壳的增量偏移态；失败不抛（最多下轮回退全量）。"""
    d = 偏移目录(cwd)
    p = 偏移路(cwd, 壳)
    tmp = os.path.join(d, ".%s.tmp-%d" % (os.path.basename(p), os.getpid()))
    try:
        os.makedirs(d, exist_ok=True)
        payload = {"版本": 1, "壳": _壳名(壳), "文件": 文件态}
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
            fh.flush()
        os.replace(tmp, p)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass


def _找最后帧头(路径, 起):
    """从起偏移往文件尾扫描，返回最后一个 zstd 帧头（28 B5 2F FD）的字节偏移。"""
    下偏移 = 起
    with open(路径, "rb") as fh:
        fh.seek(起)
        基 = 起
        buf = b""
        while True:
            c = fh.read(_偏移块)
            if not c:
                break
            d = buf + c
            i = 0
            while True:
                j = d.find(_ZSTD_MAGIC, i)
                if j < 0:
                    break
                下偏移 = 基 - len(buf) + j
                i = j + 1
            buf = d[-4:]
            基 += len(c)
    return 下偏移


def _单趟扫文件(路径, 起=0):
    """从字节偏移 `起` 单趟解压到文件尾，同时提取拍、事件跨度与最后帧头偏移。

    返回 (拍列表, 日志起, 日志止, 下偏移, 能读, 截断尾)。
    非消息行用正则快提 time，避免对 tool/result / thinking 做整行 json.loads。
    """
    if _zstd is None:
        return ([], None, None, 起, False, False)
    try:
        下偏移 = _找最后帧头(路径, 起)
    except OSError:
        return ([], None, None, 起, False, False)

    拍 = []
    日志起 = None
    日志止 = None
    解出行 = 0
    截断尾 = False
    try:
        with open(路径, "rb") as fh:
            fh.seek(起)
            rd = _zstd.ZstdDecompressor().stream_reader(fh, read_across_frames=True)
            for ln in io.TextIOWrapper(rd, encoding="utf-8", errors="replace"):
                ln = ln.strip()
                if not ln:
                    continue
                解出行 += 1
                is_msg = ('"user/message"' in ln) or ('"assistant/message"' in ln)
                if is_msg:
                    try:
                        o = json.loads(ln)
                    except Exception:
                        continue
                    if not isinstance(o, dict):
                        continue
                    ts = o.get("time")
                    if isinstance(ts, (int, float)) and ts > 0:
                        ms = int(round(float(ts)))
                        if 日志起 is None or ms < 日志起:
                            日志起 = ms
                        if 日志止 is None or ms > 日志止:
                            日志止 = ms
                    who = _一拍(o)
                    if who:
                        拍.append((int(round(float(o["time"]))), who))
                else:
                    m = _TIME_FAST_RE.search(ln)
                    if m is not None:
                        ms = int(round(float(m.group(1))))
                        if 日志起 is None or ms < 日志起:
                            日志起 = ms
                        if 日志止 is None or ms > 日志止:
                            日志止 = ms
                    elif '"time"' in ln:
                        try:
                            o = json.loads(ln)
                        except Exception:
                            continue
                        if isinstance(o, dict):
                            ts = o.get("time")
                            if isinstance(ts, (int, float)) and ts > 0:
                                ms = int(round(float(ts)))
                                if 日志起 is None or ms < 日志起:
                                    日志起 = ms
                                if 日志止 is None or ms > 日志止:
                                    日志止 = ms
    except Exception:
        if 起 == 0 and 解出行 == 0:
            return ([], None, None, 0, False, False)
        if 起 > 0 and 解出行 == 0:
            return ([], None, None, 起, False, True)
        截断尾 = True
        # 完整前缀已解出（典型是尾巴半帧未刷完）：保留已解出的行，下偏移留在最后帧头待下轮重解
    return (拍, 日志起, 日志止, 下偏移, True, 截断尾)


def _增量扫壳日志(cwd, 壳, 路们, 全量=False):
    """按壳增量扫描所有日志文件 → (去重拍列表, 日志起, 日志止, 全部能读吗)。

    2026-12-08 T1-A：
      · 未改动文件（大小 + mtime_ns + 首 64 字节一致）→ 0 字节解压直出；
      · 追加新帧文件（首 64 字节一致、偏移有效、大小不缩）→ seek(上次帧头偏移) 单趟增量续扫；
      · 首次建账 / 截断重写 / 坏偏移 / 全量=True → 自动回退从 0 单趟全量扫，绝不脏账。
    """
    if _zstd is None:
        return ([], None, None, False)
    旧态 = {} if 全量 else _读偏移(cwd, 壳)
    新态 = {}
    总拍 = []
    总起 = None
    总止 = None
    全能读 = True

    def _合跨度(a, b, fn):
        if a is None:
            return b
        if b is None:
            return a
        return fn(a, b)

    for p in 路们:
        try:
            st = os.stat(p)
            大小 = int(st.st_size)
            mtime_ns = int(st.st_mtime_ns)
            with open(p, "rb") as fh:
                首64 = fh.read(64).hex()
        except OSError:
            全能读 = False
            continue

        k = os.path.normcase(os.path.abspath(p))
        旧 = 旧态.get(k) if isinstance(旧态, dict) else None
        旧合法 = (
            isinstance(旧, dict)
            and isinstance(旧.get("大小"), int)
            and isinstance(旧.get("mtime_ns"), int)
            and isinstance(旧.get("偏移"), int)
            and isinstance(旧.get("首64"), str)
            and isinstance(旧.get("拍"), list)
        )

        # 1) 未变动：0 解压直出
        if (not 全量) and 旧合法 and 旧["大小"] == 大小 and 旧["mtime_ns"] == mtime_ns and 旧["首64"] == 首64:
            老拍 = [(int(t[0]), str(t[1])) for t in 旧["拍"] if isinstance(t, (list, tuple)) and len(t) == 2]
            总拍.extend(老拍)
            总起 = _合跨度(总起, 旧.get("起"), min)
            总止 = _合跨度(总止, 旧.get("止"), max)
            新态[k] = 旧
            continue

        # 2) 追加新帧：从上次最后帧头偏移增量续扫
        增量成 = False
        if (
            (not 全量)
            and 旧合法
            and 旧["首64"] == 首64
            and 旧["偏移"] > 0
            and 大小 >= 旧["大小"]
            and 大小 >= 旧["偏移"]
        ):
            新拍, 新起, 新止, 下偏移, 能读, _截 = _单趟扫文件(p, 起=旧["偏移"])
            if 能读:
                老拍 = [(int(t[0]), str(t[1])) for t in 旧["拍"] if isinstance(t, (list, tuple)) and len(t) == 2]
                合拍 = _合并去重拍(老拍 + 新拍)
                合起 = _合跨度(旧.get("起"), 新起, min)
                合止 = _合跨度(旧.get("止"), 新止, max)
                总拍.extend(合拍)
                总起 = _合跨度(总起, 合起, min)
                总止 = _合跨度(总止, 合止, max)
                新态[k] = {
                    "大小": 大小,
                    "mtime_ns": mtime_ns,
                    "首64": 首64,
                    "偏移": max(旧["偏移"], 下偏移),
                    "起": 合起,
                    "止": 合止,
                    "拍": [[ms, w] for ms, w in 合拍],
                }
                增量成 = True

        if 增量成:
            continue

        # 3) 全量单趟扫（首次建账 / 文件重写 / 截断 / 增量失败自愈 / 全量=True）
        新拍, 新起, 新止, 下偏移, 能读, 截断尾 = _单趟扫文件(p, 起=0)
        if not 能读:
            全能读 = False
            continue
        合拍 = _合并去重拍(新拍)
        总拍.extend(合拍)
        总起 = _合跨度(总起, 新起, min)
        总止 = _合跨度(总止, 新止, max)
        # 若文件是半截损坏（0 事件）不落偏移；有完整事件则落偏移供下轮增量
        if 新起 is not None or not 截断尾:
            新态[k] = {
                "大小": 大小,
                "mtime_ns": mtime_ns,
                "首64": 首64,
                "偏移": 下偏移,
                "起": 新起,
                "止": 新止,
                "拍": [[ms, w] for ms, w in 合拍],
            }

    if 新态:
        _写偏移(cwd, 壳, 新态)
    return (_合并去重拍(总拍), 总起, 总止, 全能读)


# ---------------------------------------------------------------- 新接口

def 建壳(cwd, 壳=None, dsh_home=None, 全量=False):
    """按壳重建钟索引（段对齐，不按天）。壳不给就重建全部。

    2026-11-18 第十五件：钟按段对齐，不再按天。
    2026-12-08 T1-A：默认走 zstd 帧头单趟增量扫描（`全量=True` 可强制从 0 重建）。

    # DECISION: 钟按段对齐，不再按天 | when: 2026-11-18 | cause: 木木 11-18 03:10：段跨零点，按天切就在零点丢拍

    段界只认段表（`共用\册\段表.py` 的 `止`）；段表读不到才退化成一天一块（不丢拍）。
    重建完顺手把老日文件按天投影一遍（旧路，弯 / 门房 / 轴门还直读它）。

    → (壳目录 或 None, 写入拍数, 是否可用)。缺 zstandard / 找不到会话目录 →
    (None, 0, False)，调用方照旧走老路。
    """
    if _zstd is None:
        return (None, 0, False)
    files = session_files(cwd, dsh_home)
    if not files:
        return (None, 0, False)
    行们 = _段行们()
    名单 = [_壳名(壳)] if 壳 else sorted(files)
    总 = 0
    天们 = set()
    for s in 名单:
        if s not in files:
            continue
        拍, 日志起, 日志止, 能读 = _增量扫壳日志(cwd, s, files[s], 全量=全量)
        块 = _归块(拍, 行们)
        # 2026-12-02：账读到了哪一段，就写哪一段的覆盖元数据；零拍段也留块。
        if 能读 and 日志起 is not None:
            _补壳覆盖(块, 行们, s, 日志起, 日志止)
        _写壳(cwd, s, 块)
        总 += len(拍)
        天们 |= {_日(ms) for ms, _w in 拍}
    _落旧天们(cwd, 天们)   # 旧路，调用方迁完再删
    return (壳目录(cwd), 总, True)


def 建段(cwd, 壳, 起, 止=None, 全量=False):
    """重建一段：按壳 + 段起毫秒，一块一段。

    2026-11-18 第十五件：钟按段对齐，不再按天。
    2026-12-08 T1-A：默认走 zstd 帧头单趟增量扫描（`全量=True` 可强制从 0 重建）。

    # DECISION: 钟按段对齐，不再按天 | when: 2026-11-18 | cause: 木木 11-18 03:10
    段号不参与：号会整段重发，键用**段起毫秒**。止不给就问段表；段表也查不到这一段
    就接到最新（止=None）。这一段现在一拍都没有 → 旧块摘掉（不留脏拍）。

    → (壳路, 拍数)。缺 zstandard / 这个壳没有日志 → (壳路, 0)。
    """
    s = _壳名(壳)
    起 = int(起)
    止 = _段止(起) if 止 is None else int(止)
    p = 壳路(cwd, s)
    if _zstd is None:
        return (p, 0)
    files = session_files(cwd)
    if s not in files:
        return (p, 0)
    全拍, 日志起, 日志止, 能读 = _增量扫壳日志(cwd, s, files[s], 全量=全量)
    拍 = [(ms, w) for ms, w in 全拍
          if ms >= 起 and (止 is None or ms < 止)]
    块 = _读壳(cwd, s)
    块.pop(起, None)
    b = {"止": 止, "拍": 拍}
    # 2026-12-02：只声明「这次建段真的读到了哪一段」，读不到就留空，读口回未知/部分覆盖。
    有覆盖 = bool(能读 and 日志起 is not None)
    if 有覆盖:
        b["覆盖起"], b["覆盖止"] = _夹覆盖(起, 止, 日志起, 日志止)
    if 拍 or 有覆盖:
        块[起] = b
    _写壳(cwd, s, 块)
    _落旧天们(cwd, {_日(ms) for ms, _w in 拍})
    return (p, len(拍))


def 拍们(cwd, 壳, 起, 止=None):
    """绝对时间窗里的拍：**毫秒**，窗口 **[起, 止) 左闭右开**；止=None 到最新。

    2026-11-18 第十五件：钟按段对齐，不再按天。

    # DECISION: 钟按段对齐，不再按天 | when: 2026-11-18 | cause: 木木 11-18 03:10
    跨零点不用调用方自己拆——一段从 23:5x 走到 00:0x，把段表的起止毫秒丢进来就全在。
    同一毫秒的先后照日志里的先后（稳定排序），不按「谁」的编码比。
    """
    s = _壳名(壳)
    起 = int(起)
    止 = None if 止 is None else int(止)
    块 = _读壳(cwd, s)
    out = []
    for 键 in sorted(块):
        for ms, who in 块[键]["拍"]:
            if ms >= 起 and (止 is None or ms < 止):
                out.append((ms, who))
    out.sort(key=lambda t: t[0])
    return out


def _拍在块(块, 起, 止):
    out = []
    for 键 in sorted(块):
        for ms, who in 块[键]["拍"]:
            if ms >= 起 and (止 is None or ms < 止):
                out.append((ms, who))
    out.sort(key=lambda t: t[0])
    return out


def _窗口的天(起, 止):
    """[起, 止) 跨到的天（本机时区）；止=None 只算起那天。"""
    起 = int(起)
    if 止 is None:
        return [_日(起)]
    止 = int(止)
    末 = 止 - 1 if 止 > 起 else 起
    d = datetime.datetime.fromtimestamp(起 / 1000.0, TZ).date()
    e = datetime.datetime.fromtimestamp(末 / 1000.0, TZ).date()
    天们 = []
    while d <= e and len(天们) < 400:
        天们.append(d.isoformat())
        d += datetime.timedelta(days=1)
    return 天们


def _旧日账路(钟根, cwd, 天):
    if 钟根:
        return os.path.join(str(钟根), "%s.txt" % 天)
    return clock_path(cwd, 天)


def _有空隙(起, 止, cwd, 钟根):
    """[起, 止) 里有没有老日文件：有就是「未知」（老账没元数据），没有才是「未建」。"""
    for 天 in _窗口的天(起, 止):
        if os.path.exists(_旧日账路(钟根, cwd, 天)):
            return True
    return False


def _覆盖切片(块, 起, 止, cwd, 钟根):
    """窗口 [起, 止) 按块和覆盖元数据切开的每一截，各带一个状态。

    回到 (切片, 末)：切片 = [(lo, hi, "已覆盖"|"部分覆盖"|"未知"|"未建")]。
    `止=None` 表示到最新：末取所有块里最远那个「有覆盖的止」。
    """
    起 = int(起)
    未知开口 = False
    if 止 is None:
        末 = 起
        for 键, b in 块.items():
            e = b.get("止")
            if e is None:
                e = b.get("覆盖止")
                if e is None:
                    未知开口 = True
                    e = int(键)      # 块没元数据：只认到段起，后面算未知
            if e is not None and int(e) > 末:
                末 = int(e)
    else:
        末 = int(止)
    if 末 <= 起:
        # 块存在但覆盖不到窗口（开口块也一样）：那是「部分覆盖」，不是「没建」。
        for 键, b in 块.items():
            b起 = int(键)
            b止 = b.get("止")
            if b起 <= 起 and (b止 is None or int(b止) > 起):
                状态 = "部分覆盖" if (b.get("覆盖起") is not None and b.get("覆盖止") is not None) else "未知"
                return ([(起, 起, 状态)], 起)
        状态 = "未知" if _有空隙(起, 起 + 1, cwd, 钟根) else "未建"
        return ([(起, 起, 状态)], 起)
    片 = []
    for 键 in sorted(块):
        b = 块[键]
        b起 = int(键)
        b止 = b.get("止")
        lo = max(起, b起)
        hi = min(末, int(b止)) if b止 is not None else 末
        if hi <= lo:
            continue
        c0, c1 = b.get("覆盖起"), b.get("覆盖止")
        if c0 is None or c1 is None:
            片.append((lo, hi, "未知"))
            continue
        c0 = max(int(c0), b起)
        c1 = min(int(c1), int(b止)) if b止 is not None else int(c1)
        if c1 <= lo or c0 >= hi:
            片.append((lo, hi, "部分覆盖"))
            continue
        if lo < c0:
            片.append((lo, min(c0, hi), "部分覆盖"))
        a, z = max(lo, c0), min(hi, c1)
        if z > a:
            片.append((a, z, "已覆盖"))
        if hi > c1:
            片.append((max(c1, lo), hi, "部分覆盖"))
    片.sort(key=lambda x: (x[0], x[1]))
    补齐 = []
    游 = 起
    for lo, hi, st in 片:
        lo, hi = max(lo, 游), max(hi, 游)
        if hi <= lo:
            continue
        if lo > 游:
            状态 = "未知" if _有空隙(游, lo, cwd, 钟根) else "未建"
            补齐.append((游, lo, 状态))
        补齐.append((lo, hi, st))
        游 = hi
    if 游 < 末:
        状态 = "未知" if _有空隙(游, 末, cwd, 钟根) else "未建"
        补齐.append((游, 末, 状态))
    if 未知开口 and not any(x[2] == "未知" for x in 补齐):
        补齐.append((末, 末, "未知"))     # 开口块的尾巴没有元数据：判不了
    return (补齐, 末)


def 拍们_带覆盖(cwd, 壳, 起, 止=None, 钟根=None):
    """同 `拍们`，但把「账到底覆没覆盖这段」一起带回来 —— 2026-12-02 外审第 1 条。

    → {"拍": [(毫秒, 谁)], "状态": 五种之一, "依据": "一句人话"}

    五种状态（`拍` 为空时尤其要看它；`未知`/`未建` 绝不能当「已覆盖零拍」）：
      · 已覆盖零拍 —— 账确实建过这段，覆盖元数据完整，窗口内真的一拍没有；
      · 部分覆盖   —— 账只盖住窗口的一部分（读到一半 / 日志只到中间）；
      · 未建       —— 窗口里有一段压根没账（壳文件不在、段表没这一段、老日文件也没有）；
      · 读坏       —— 壳文件在，但读不动 / 格式坏（块头对不上、认不出的行）；
      · 未知       —— 有账但缺覆盖元数据（老账），分不清「零拍」还是「没建」。
    覆盖完整且窗口里真有拍时回 `已覆盖`（有拍不是零拍，不硬塞进「已覆盖零拍」）。
    老签名 `拍们(cwd, 壳, 起, 止=None)` 一个字没动；这个口只加不改。
    """
    s = _壳名(壳)
    起 = int(起)
    止 = None if 止 is None else int(止)
    d = _读壳_详情(cwd, s, 钟根=钟根)
    拍 = _拍在块(d["块"], 起, 止)
    if not d["在"]:
        旧 = _有空隙(起, 止 if 止 is not None else 起 + 1, cwd, 钟根)
        if 旧:
            return {"拍": [], "状态": "未知",
                    "依据": "壳文件不在，只有没覆盖元数据的老日文件——分不清零拍还是没建"}
        return {"拍": [], "状态": "未建",
                "依据": "壳文件不在，窗口里的老日文件也没有：这一段没建账"}
    if not d["可读"] or d["坏"]:
        return {"拍": 拍, "状态": "读坏",
                "依据": "壳文件在但读不动/格式坏：%s" % d["路"]}
    片, 末 = _覆盖切片(d["块"], 起, 止, cwd, 钟根)
    sts = [x[2] for x in 片]
    if "未知" in sts:
        状态 = "未知"
        依据 = "有账但缺覆盖元数据（老账），分不清是零拍还是没建"
    elif "未建" in sts:
        状态 = "未建"
        依据 = "窗口里有一段没有账（不是零拍，是没建）"
    elif "部分覆盖" in sts:
        状态 = "部分覆盖"
        依据 = "账只盖住窗口的一部分（读到 %s），没盖住的那截判不了" % _日(末)
    else:
        状态 = "已覆盖零拍" if not 拍 else "已覆盖"
        依据 = ("覆盖元数据完整：这段账确实建过，窗口内 %d 拍" % len(拍))
    return {"拍": 拍, "状态": 状态, "依据": 依据}


def 段拍(cwd, 壳, 起):
    """这一段里的拍 —— 按**段起毫秒**认段，不认段号。

    2026-11-18 第十五件：钟按段对齐，不再按天。

    # DECISION: 钟按段对齐，不再按天 | when: 2026-11-18 | cause: 木木 11-18 03:10
    段号整段重发（号只是方便，不是门），所以换号以后问同一段，问出来还是这些拍。
    这一段还没有块 → []（不拿相邻段凑）。
    """
    b = _读壳(cwd, _壳名(壳)).get(int(起))
    return list(b["拍"]) if b else []


# ---------------------------------------------------------------- 旧日文件（投影 / 兜底）

def _读旧天(cwd, day):
    """读老的日文件 → {sid: [(sec, '木'|'夏')]}；段头对不上就整段丢掉。

    旧路（调用方迁完再删）：新账里还没有的壳靠它兜进来（迁移期、夹具）。
    """
    p = clock_path(cwd, day)
    out = {}
    if not os.path.exists(p):
        return out
    cur = None
    claim = None  # 段头声明的 (拍数, 首, 末)
    buf = []
    try:
        lines = io.open(p, encoding="utf-8", errors="replace").read().splitlines()
    except Exception:
        return out

    def flush():
        if cur is None:
            return
        if claim is not None:
            n, a, b = claim
            if len(buf) != n:
                return  # 拍数不符 → 这段是坏的，不采信
            if buf and (hm(buf[0][0]) != a or hm(buf[-1][0]) != b):
                return  # 首末不符（文件被手改过/写了一半）→ 整段丢掉
        out.setdefault(cur, []).extend(buf)

    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = HEAD_RE.match(s)
        if m:
            flush()
            cur = m.group(1)
            claim = (int(m.group(2)), m.group(3), m.group(4))
            buf = []
            continue
        t = TICK_RE.match(s)
        if t and cur is not None:
            buf.append((int(t.group(1)) * 3600 + int(t.group(2)) * 60 + int(t.group(3)), t.group(4)))
    flush()
    return out


def _render_day(day, by_sid):
    lines = ["# %s 钟 · 只服务轴守卫（验段起止），别读原文" % day,
             "# 一行一拍：HH:MM:SS 木|夏；段头 = 会话号 + 拍数 + 首末（守卫拿它自查）"]
    for sid in sorted(by_sid):
        ticks = sorted(by_sid[sid], key=lambda x: x[0])
        if not ticks:
            continue
        hm_ = lambda sec: "%02d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60)
        lines.append("[%s] %d 拍 %s-%s" % (sid, len(ticks), hm_(ticks[0][0]), hm_(ticks[-1][0])))
        for sec, who in ticks:
            lines.append("%s %s" % (hm_(sec), who))
    return "\n".join(lines) + "\n"


def _写旧天(cwd, day, by_sid):
    d = clock_dir(cwd)
    os.makedirs(d, exist_ok=True)
    p = clock_path(cwd, day)
    text = _render_day(day, by_sid)
    tmp = os.path.join(d, ".%s.tmp-%d" % (os.path.basename(p), os.getpid()))
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, p)
    return p


def _落旧天们(cwd, days=None):
    """旧路（调用方迁完再删）：把新账按天投影回老格式日文件。

    弯 / 门房 / 轴门 还直读 `<天>.txt`；新账里还没有的壳照旧从老文件里捞，
    别把没迁的壳从日文件里抹掉。壳文件只读一遍、按天分桶再写。
    """
    days = set(days) if days is not None else None
    桶, 底们 = {}, {}
    for s in _壳们(cwd):
        块 = _读壳(cwd, s)
        for 键 in sorted(块):
            for ms, who in 块[键]["拍"]:
                d = _日(ms)
                if days is not None and d not in days:
                    continue
                base = 底们.get(d)
                if base is None:
                    base = 底们[d] = _天底毫(d)
                桶.setdefault(d, {}).setdefault(s, []).append(((ms - base) // 1000, who))
    for d in sorted(days if days is not None else 桶):
        by_sid = dict(桶.get(d) or {})
        for s, 拍 in _读旧天(cwd, d).items():
            by_sid.setdefault(s, 拍)
        if not by_sid and not os.path.exists(clock_path(cwd, d)):
            continue
        _写旧天(cwd, d, by_sid)


def _落旧天(cwd, day):
    _落旧天们(cwd, {day})
    return clock_path(cwd, day)


# ---------------------------------------------------------------- 旧名字（薄壳，调用方迁完再删）

def read_clock(cwd, day):
    """旧路（调用方迁完再删）：按天折成绝对窗口 [天底, 次日零点) 去问新接口。

    → {sid: [(sec, '木'|'夏'), ...]}。新账里还没有的壳，照老格式从日文件补进来。
    """
    底 = _天底毫(day)
    out = {}
    for s in _壳们(cwd):
        got = 拍们(cwd, s, 底, 底 + 86400000)
        if got:
            out[s] = [((ms - 底) // 1000, w) for ms, w in got]
    for s, 拍 in _读旧天(cwd, day).items():
        out.setdefault(s, 拍)
    return out


def 写一天_带覆盖(cwd, day, by_sid, 覆盖=None):
    """写一天的账，覆盖元数据由调用方声明（2026-12-02 新增，只给夹具/迁移用）。

    把这天的拍写进壳文件（一天一块，键 = 天底毫秒；只换这一天，别的天不动），
    再把这一天按新账投影回老日文件。→ (日文件路, 真拍数)，跟老接口一个口径。

    `覆盖`（{壳: (覆盖起毫秒, 覆盖止毫秒)}）不给就按「这一天的账整段建过」写
    （调用方把这一天的拍全给了）；给了就照给的写，让「只记到早上」这种半截账能被
    读口判成「部分覆盖」，不冒充整段。显式给了壳、拍是空表，也算「建过、零拍」，
    会留一个 0 拍的块（覆盖元数据在）。
    """
    底 = _天底毫(day)
    末 = 底 + 86400000
    覆盖 = 覆盖 or {}
    for sid, ticks in (by_sid or {}).items():
        s = _壳名(sid)
        块 = _读壳(cwd, s)
        for 键 in list(块):
            b = 块[键]
            b["拍"] = [(ms, w) for ms, w in b["拍"] if not (底 <= ms < 末)]
            if not b["拍"] and b.get("覆盖起") is None:
                块.pop(键)
        新 = sorted([(底 + int(sec) * 1000, w) for sec, w in ticks], key=lambda t: t[0])
        cov = 覆盖.get(s) or 覆盖.get(sid) or (底, 末)
        块[底] = {"止": 末, "拍": 新,
                  "覆盖起": int(cov[0]), "覆盖止": int(cov[1])}
        _写壳(cwd, s, 块)
    p = _落旧天(cwd, day)
    return p, sum(len(v) for v in (by_sid or {}).values())


def write_clock(cwd, day, by_sid):
    """旧路（调用方迁完再删）：写一天的账（夹具在用）；签名、返回值一个字没动。

    内部走 `写一天_带覆盖`，不给覆盖 就按「这一天的账整段建过」写（跟老口径一致）。
    """
    return 写一天_带覆盖(cwd, day, by_sid)


def build_day(cwd, day, sid=None, dsh_home=None):
    """旧路（调用方迁完再删）：重建某一天。sid 给了就只重那一个壳。

    内部按壳建新账（段对齐），再把这一天（以及这个壳碰到的别的天）投影回老日文件。
    → (日文件路, 这一天写入拍数, 是否可用)；不可用时 (None, 0, False)。
    """
    if _zstd is None:
        return (None, 0, False)
    files = session_files(cwd, dsh_home)
    if not files:
        return (None, 0, False)
    if sid:
        建壳(cwd, sid, dsh_home)
    else:
        建壳(cwd, None, dsh_home)
    _落旧天(cwd, day)  # 这一天哪怕这个壳没拍，也把日文件投出来（老日文件要在）
    n = sum(len(v) for v in read_clock(cwd, day).values())
    return (clock_path(cwd, day), n, True)


def build_all(cwd, dsh_home=None):
    """旧路（调用方迁完再删）：全部壳重建。→ (钟目录, 拍数, 是否可用)。"""
    if _zstd is None:
        return (None, 0, False)
    if not session_files(cwd, dsh_home):
        return (None, 0, False)
    _目, n, 可用 = 建壳(cwd, None, dsh_home)
    return (clock_dir(cwd), n, 可用)


def ticks_between(cwd, day, sid, lo_sec, hi_sec=None):
    """旧路（调用方迁完再删）：本会话在 [lo, hi] 之间的拍（秒，两头都含）。

    内部按天折成绝对窗口去问新接口（毫秒、左闭右开），回还是秒。
    hi_sec=None 表示到当天结束（老日文件本来就只有那一天，口径不变）。

    排序只按**秒**（稳定排序，同秒的保持日志里的先后）。原来写的是 sorted(out)，
    元组按（秒, 谁）比，同一秒里「夏」会排到「木」前面（Unicode 里 夏 < 木）：
    2026-11-07 06:47:57 那对（木问 .218 / 夏答 .723）被翻成「夏、木」，后面紧跟
    06:48:27 的木，凭空造出一对相邻「木」，11-07 就被算成 13 轮、并了 1 次
    （真数据 14 轮、0 次，见 2026-11-12 01:04 查实）。
    """
    s = _壳名(sid)
    if os.path.exists(壳路(cwd, s)):
        底 = _天底毫(day)
        lo = 底 + int(lo_sec) * 1000
        hi = (底 + 86400000) if hi_sec is None else 底 + (int(hi_sec) + 1) * 1000
        return [((ms - 底) // 1000, w) for ms, w in 拍们(cwd, s, lo, hi)]
    got = (_读旧天(cwd, day).get(s) or _读旧天(cwd, day).get(str(sid)) or [])
    out = [t for t in got if t[0] >= lo_sec and (hi_sec is None or t[0] <= hi_sec)]
    return sorted(out, key=lambda t: t[0])


def next_tick_after(cwd, day, sid, after_sec):
    """旧路（调用方迁完再删）：本会话在 after_sec 之后的第一拍 → (sec, '木'|'夏') 或 None。

    这就是起点该用的东西：起点是「上一段止之后第一次真的有人说话」，
    不是「当天轴上最晚的止」。后者会把起点顶到未来（补轴永远无输入）。
    """
    got = ticks_between(cwd, day, sid, after_sec + 1)
    return got[0] if got else None


def last_tick(cwd, day, sid, before_sec=None):
    """旧路（调用方迁完再删）：当天最后一拍（before_sec 给了就不晚于它）。"""
    got = ticks_between(cwd, day, sid, 0, before_sec)
    return got[-1] if got else None


def 小单子(cwd, day, sid, lo_sec, hi_sec=None, split_sec=3600):
    """旧路（调用方迁完再删）：这一段的「钟单」原料：真聊了多久、木木开口几轮、中间断没断。

    lo..hi 是**本来要写到轴上的那段钟面**（这一段起点 → 写轴这一刻），不是「现在才开始算」。
    只在钟账里数拍，不读原文页（木木 2026-11-07 22:27 定：守卫读小账，不读原文）。

    木木 2026-11-12 01:00 定：「让你能判定一下这段话真的有这么长，还有它中间是有空的」。
    → dict；这一段一拍都没有 → None（调用方照旧写轴，fail-open）。
    """
    got = ticks_between(cwd, day, sid, lo_sec, hi_sec)
    if not got:
        return None
    hi = hi_sec if hi_sec is not None else got[-1][0]
    块 = []
    for sec, who in got:
        # 相邻两拍超过 split_sec（严格大于）才算断开，正好一小时算连着
        if 块 and sec - 块[-1]["止"] <= split_sec:
            块[-1]["止"] = sec
            块[-1]["拍"] += 1
            块[-1]["木"] += 1 if who == "木" else 0
        else:
            块.append({"起": sec, "止": sec, "拍": 1, "木": 1 if who == "木" else 0})
    断 = []
    for a, b in zip(块, 块[1:]):
        断.append({"起": a["止"], "到": b["起"], "秒": b["起"] - a["止"]})
    # 尾巴空也算断过：11-07 就是末拍 06:54 之后一直没拍，断到 17:38（写轴这一刻）
    if hi - 块[-1]["止"] > split_sec:
        断.append({"起": 块[-1]["止"], "到": hi, "秒": hi - 块[-1]["止"]})
    轮 = 并 = 木 = 同秒 = 0
    prev, prev_sec = "", None
    for _sec, who in got:
        if who == "木":
            木 += 1
            if prev == "木":
                并 += 1      # 他连着问，中间没有回复 → 并进同一轮
                if _sec == prev_sec:
                    同秒 += 1  # 同一秒里两条木拍：只算一轮，单子里注明
            else:
                轮 += 1
        prev, prev_sec = who, _sec
    好块 = [b for b in 块 if b["拍"] >= 2]   # 只一拍的块不算一段（跟轴的口径一致）
    return {
        "起": lo_sec, "止": hi, "块": 块, "好块": 好块, "断": 断,
        "拍": len(got), "木": 木, "轮": 轮, "并": 并, "同秒": 同秒,
        "最长": max([b["止"] - b["起"] for b in 好块] or [0]),
        "最大断": max([x["秒"] for x in 断] or [0]),
        "最大断那截": max(断, key=lambda x: x["秒"]) if 断 else None,
    }


def _分(sec):
    """秒 → 分钟（四舍五入：11-07 那段 1004 秒要写成 17 分钟）。"""
    return int(round(abs(sec) / 60.0))


def _时长(sec):
    m = _分(sec)
    h, m = divmod(m, 60)
    if h and m:
        return "%d 小时 %d 分" % (h, m)
    if h:
        return "%d 小时" % h
    return "%d 分钟" % m


def 单子(cwd, day, sid, lo_sec, hi_sec=None, split_sec=3600):
    """旧路（调用方迁完再删）：一页给人看的「钟单」→ 文本；读不出来给 ""。

    写轴的 sanitize / land 在动笔前调它、把这几行打出来：这段话真有多长、木木开口几轮、
    中间断没断、这一行该写一行还是切几行。数全从钟账来，不碰原文页。
    """
    try:
        d = 小单子(cwd, day, sid, lo_sec, hi_sec, split_sec)
    except Exception:
        return ""
    if not d:
        return ""
    好 = d["好块"]
    行 = ["钟单 [%s] %s–%s · 钟面 %d 分钟"
          % (sid, hm(d["起"]), hm(d["止"]), _分(d["止"] - d["起"]))]
    if 好:
        k = max(好, key=lambda b: b["止"] - b["起"])
        行.append("  真 %d 分钟 · 块 %d 个 · 最长连续块 %s–%s（%d 拍）· 钟面内 %d 拍"
                  % (_分(k["止"] - k["起"]), len(好), hm(k["起"]), hm(k["止"]), k["拍"], d["拍"]))
    else:
        行.append("  真 0 分钟 · 块 0 个 · 钟面内 %d 拍（没有一块够两拍）" % d["拍"])
    行.append("  轮 %d 次 · 木 %d 拍 · 并了 %d 次%s"
              % (d["轮"], d["木"], d["并"],
                 ("（同一秒两条木拍 %d 处，算一轮）" % d["同秒"]) if d.get("同秒") else ""))
    if d["断"]:
        g = d["最大断那截"]
        行.append("  断 %d 次 · 块 %d 个 · 最大空档 %s（%s → %s）"
                  % (len(d["断"]), len(好), _时长(d["最大断"]), hm(g["起"]), hm(g["到"])))
    else:
        行.append("  断 0 次 · 块 %d 个 · 没有空档" % len(好))
    if not 好:
        行.append("  结论：这一趟回老路（钟面上没有够两拍的连续块），止点按老口径")
    elif len(好) == 1:
        行.append("  结论：写一行，止 %s" % hm(好[0]["止"]))
    else:
        行.append("  结论：切 %d 行，第一行止 %s，末行止 %s"
                  % (len(好), hm(好[0]["止"]), hm(好[-1]["止"])))
    return "\n".join(行)


# ---------------------------------------------------------------- CLI

def _主():
    import argparse
    ap = argparse.ArgumentParser(description="钟索引：按壳 + 段对齐（段界只认段表）")
    ap.add_argument("--day", default="")
    ap.add_argument("--session", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    cwd = os.getcwd()
    if a.check:
        for s in _壳们(cwd):
            块 = _读壳(cwd, s)
            拍数 = sum(len(b["拍"]) for b in 块.values())
            print("%s  %d 块  %d 拍" % (s, len(块), 拍数))
        print("老日文件：%d 份" % len([n for n in os.listdir(clock_dir(cwd))
                                      if DAY_RE.match(os.path.splitext(n)[0])])
              if os.path.isdir(clock_dir(cwd)) else "老日文件：0 份")
        return 0
    if a.all:
        p, n, ok = build_all(cwd)
        print("全部：%s，%d 拍，可用=%r" % (p, n, ok))
        return 0 if ok else 1
    if not a.day:
        ap.error("给 --day / --all / --check 其中一个")
    p, n, ok = build_day(cwd, a.day, a.session or None)
    print("重建 %s%s：%s，%d 拍，可用=%r"
          % (a.day, (" / " + a.session) if a.session else "", p, n, ok))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_主())


# ---------------------------------------------------------------- 段窗事实口
# 木木 2026-12-04 15:13–15:26 定，龙娘 15:31/15:35 两纸审过。第一刀只开这一口。
# 起只认上一把刀的 start（没压过认壳首），止认本壳下一道刀界，真末只认钟的开口。
# 不认轴号、不读页、不记退轴、不写盘、不偷 now；失败一律留空 + 原因，不拿别的东西顶。
def 本段(cwd, 壳, 时刻, 已定起=None, 已定字=None, 会话根=None, 新鲜=False):
    """本壳在「时刻」这一刻落在哪一段。返回 {window, status, evidence}。

    · 起：上一把刀的 start（毫秒）；没压过的壳取壳首；读不到就空。
    · 止：本壳下一道刀界；还没有下一刀就是 None（未关），不拿真末封口。
    · 真末：这一窗最后一次开口，走既有 `拍们_带覆盖` 的覆盖判据（[起, 止) 左闭右开；
      未关窗的上界取「查询时刻 + 1 毫秒」以含端点）。
    · 身份：会话根真的限制查询；给了完整壳号要跟源目录对得上；同前八位多候选一律不唯一。
    · 已定字：只给 HH:MM:SS 钟点（不带日期）时不猜日期——本壳的界里这个钟点有且只有一个、
      且那一刻已经到，才认；0 个或 2 个以上一律不成立，不取第一个。
    · 时刻：绝对整数毫秒，bool/浮点/字符串一律拒。归属天只走段表 _归天，失败就报未知。
    """
    import glob

    from 共用.册 import 段表 as _段表

    if isinstance(时刻, bool) or not isinstance(时刻, int):
        raise ValueError("时刻得是绝对整数毫秒，你给的是 %r（%s）" % (时刻, type(时刻).__name__))
    if 已定起 is not None and (isinstance(已定起, bool) or not isinstance(已定起, int)):
        raise ValueError("已定起得是绝对整数毫秒或 None，你给的是 %r" % (已定起,))
    # 2026-12-04 跨日起点补口：写轴四个入口收到的显式起点是 HH:MM:SS，没有日期。
    # 病根：跨日那一段的起是**昨天**的钟点，拿「今天 + 这个钟点」算绝对毫秒必然落空，
    # check/land 认不到那一段，串链就断在 LAND skip no-segment。所以这里不猜日期，
    # 只问钟索引「本壳有没有唯一一个界，钟点是 X」。
    if 已定起 is not None and 已定字 is not None:
        raise ValueError("已定起 和 已定字 只能给一个：一个带日期，一个只看钟点")
    # 2026-12-05 外审（形状校验）：`^...$` 的 `$` 会放过末尾换行，`99:99:99` 也照样收。
    # 改成 fullmatch＋时分秒范围核；越界一律 ValueError，不把坏钟点带进界匹配。
    if 已定字 is not None:
        _坏 = not isinstance(已定字, str) or not re.fullmatch(r"\d{2}:\d{2}:\d{2}", 已定字)
        if not _坏:
            _时, _分, _秒 = (int(x) for x in 已定字.split(":"))
            _坏 = not (0 <= _时 <= 23 and 0 <= _分 <= 59 and 0 <= _秒 <= 59)
        if _坏:
            raise ValueError("已定字得是 00-23:00-59:00-59 的 HH:MM:SS 整串（末尾不许带换行），"
                             "你给的是 %r" % (已定字,))
    if not isinstance(壳, str) or not 壳.strip():
        raise ValueError("壳得是会话号字符串，你给的是 %r" % (壳,))

    全壳 = 壳.strip().lower()
    if 全壳.startswith("session-"):
        全壳 = 全壳[len("session-"):]
    短 = 全壳.replace("-", "")[:8]
    给了全号 = len(全壳.replace("-", "")) > 8

    窗 = {"壳": 全壳, "短号": 短, "起": None, "止": None, "真末": None,
          "起日": "", "定位日": "", "归属天": ""}
    状 = {"状态": "", "未完": None, "真末状态": "", "失败原因": ""}
    据 = {"起源": "", "止源": "", "真末源": "", "界源": "", "拍账": "", "查询时刻": 时刻,
          "覆盖": ""}

    根 = os.path.abspath(str(会话根)) if 会话根 else os.path.abspath(str(_段表._会话根(None)))
    据["界源"] = 根
    候选 = []
    for 目 in sorted(glob.glob(os.path.join(根, "*"))):
        路 = os.path.join(目, "session.v4.jsonl.zstd")
        if not os.path.isfile(路):
            continue
        名 = os.path.basename(目)
        if not 名.startswith("session-"):
            continue
        全 = 名[len("session-"):].strip().lower()
        if 全.replace("-", "")[:8] != 短:
            continue
        if 给了全号 and 全 != 全壳:
            continue
        候选.append((全, 路))
    if not 候选:
        状["状态"] = "不存在"
        状["失败原因"] = ("这个会话根下没有壳 %s（完整号对不上，或目录不在）" % 全壳
                      if 给了全号 else "这个会话根下没有前八位是 %s 的壳" % 短)
        return {"window": 窗, "status": 状, "evidence": 据}
    if len(候选) > 1:
        状["状态"] = "身份不唯一"
        状["失败原因"] = "前八位 %s 命中 %d 个壳：%s" % (短, len(候选), "、".join(x[0][:12] for x in 候选))
        return {"window": 窗, "status": 状, "evidence": 据}

    全, 日志路 = 候选[0]
    窗["壳"] = 全
    据["界源"] = 日志路
    if 新鲜:
        try:
            _段表.快照失效()
        except Exception:  # noqa: BLE001 —— 失效口坏了不挡这一问，但 evidence 要留痕
            据["覆盖"] = "快照失效没跑通"
    try:
        记 = _段表._扫(短, 日志路)
    except Exception as e:  # noqa: BLE001 —— 段表读坏要报出来，不能变成「这个壳不存在」
        状["状态"] = "读坏"
        状["失败原因"] = "界扫不出来：%s: %s" % (type(e).__name__, e)
        return {"window": 窗, "status": 状, "evidence": 据}

    据["读状态"] = 记.get("读状态") or {}
    界们 = []
    if 记.get("壳首"):
        界们.append({"秒": int(记["壳首"]), "源": "壳首"})
    for t in 记.get("刀") or ():
        界们.append({"秒": int(t), "源": "刀"})
    界们.sort(key=lambda x: (x["秒"], 0 if x["源"] == "壳首" else 1))
    if not 界们:
        读 = 记.get("读状态") or {}
        坏 = int(读.get("坏行") or 0)
        会话 = bool(读.get("有会话行"))
        事件 = int(读.get("事件行") or 0)
        if 坏:
            状["状态"] = "读坏"
            状["失败原因"] = "日志里有 %d 行 JSON 读不出来，这个壳的界不可信" % 坏
        elif 事件 == 0 and 会话:
            状["状态"] = "只有会话行"
            状["失败原因"] = "日志只有 session 行，没有任何消息、也没有刀"
        elif 事件 == 0:
            状["状态"] = "空日志"
            状["失败原因"] = "日志一条事件都没有：这个壳没留下任何东西"
        else:
            状["状态"] = "无有效活动"
            状["失败原因"] = "有 %d 条事件，但没有一次开口、也没有刀：这个壳还没真正动过" % 事件
        return {"window": 窗, "status": 状, "evidence": 据}

    if 已定起 is not None:
        命中 = [x for x in 界们 if x["秒"] // 1000 == 已定起 // 1000]
        if not 命中:
            状["状态"] = "目标不成立"
            状["失败原因"] = "已定起 %s 不在本壳的界里（显式目标跟日志对不上，不盲信）" % 已定起
            return {"window": 窗, "status": 状, "evidence": 据}
        if len(命中) > 1:
            状["状态"] = "身份不唯一"
            状["失败原因"] = "已定起 %s 同一秒命中 %d 个界，不取第一个" % (已定起, len(命中))
            return {"window": 窗, "status": 状, "evidence": 据}
        if 命中[0]["秒"] > 时刻:
            状["状态"] = "目标不成立"
            状["失败原因"] = "已定起 %s 晚于查询时刻 %s：那一刻这个目标还不存在" % (命中[0]["秒"], 时刻)
            return {"window": 窗, "status": 状, "evidence": 据}
        起项 = 命中[0]
    elif 已定字 is not None:
        命中 = [x for x in 界们
                if datetime.datetime.fromtimestamp(x["秒"] / 1000, TZ).strftime("%H:%M:%S") == 已定字]
        # 将来的界不可能是目标：只留查询时刻之前（含）的那几个。
        命中 = [x for x in 命中 if x["秒"] <= 时刻]
        if not 命中:
            状["状态"] = "目标不成立"
            状["失败原因"] = "本壳的界里没有钟点 %s（或那一刻还没到）" % 已定字
            return {"window": 窗, "status": 状, "evidence": 据}
        if len(命中) > 1:
            状["状态"] = "身份不唯一"
            状["失败原因"] = "同一钟点 %s 在本壳的界里有 %d 个，得带日期或换钟点" % (已定字, len(命中))
            return {"window": 窗, "status": 状, "evidence": 据}
        起项 = 命中[0]
    else:
        前面 = [x for x in 界们 if x["秒"] <= 时刻]
        if not 前面:
            状["状态"] = "尚未开始"
            状["失败原因"] = "查询时刻 %s 早于本壳第一个界 %s" % (时刻, 界们[0]["秒"])
            return {"window": 窗, "status": 状, "evidence": 据}
        if sum(1 for x in 前面 if x["秒"] == 前面[-1]["秒"]) > 1:
            状["状态"] = "身份不唯一"
            状["失败原因"] = "查询时刻之前最后一个界在同一毫秒有两个，不取第一个"
            return {"window": 窗, "status": 状, "evidence": 据}
        起项 = 前面[-1]

    起毫 = int(起项["秒"])
    窗["起"] = 起毫
    据["起源"] = 起项["源"]
    序号 = 界们.index(起项)
    止毫 = None
    if 序号 + 1 < len(界们):
        下一 = int(界们[序号 + 1]["秒"])
        if 下一 <= 时刻:
            止毫 = 下一
    窗["止"] = 止毫
    状["未完"] = 止毫 is None
    据["止源"] = "尚未有下一刀" if 止毫 is None else "刀"

    窗["起日"] = _日(起毫)
    窗["定位日"] = 窗["起日"]
    try:
        窗["归属天"] = _段表._归天(起毫, 止毫)
    except Exception as e:  # noqa: BLE001 —— 归属只走 _归天，读坏就报未知，不偷回起日
        窗["归属天"] = ""
        状["归属状态"] = "失败：%s: %s" % (type(e).__name__, e)

    上界 = 止毫 if 止毫 is not None else 时刻 + 1
    账路 = _壳路_在(None, cwd, 短)
    据["拍账"] = 账路
    try:
        回 = 拍们_带覆盖(cwd, 短, 起毫, 上界)
    except Exception as e:  # noqa: BLE001 —— 拍账读坏报读坏，不拿空当真零拍
        回 = {"拍": [], "状态": "读坏", "依据": "%s: %s" % (type(e).__name__, e)}
    拍 = 回.get("拍") or []
    覆盖 = str(回.get("状态") or "")
    据["覆盖"] = "%s（%s）" % (覆盖, 回.get("依据") or "")
    窗["真末"] = max(t for t, _ in 拍) if 拍 else None
    if 覆盖 == "已覆盖":
        状["真末状态"] = "有拍"
    elif 覆盖 == "已覆盖零拍":
        状["真末状态"] = "无拍"
    elif 覆盖 in ("部分覆盖", "未建", "未知", "读坏"):
        状["真末状态"] = "未知" if 覆盖 == "未知" else ("覆盖不足" if 覆盖 == "部分覆盖" else "读坏" if 覆盖 == "读坏" else "未建")
    else:
        状["真末状态"] = "未知"
    据["真末源"] = "拍们_带覆盖：%s" % 覆盖

    状["状态"] = "已认"
    return {"window": 窗, "status": 状, "evidence": 据}
