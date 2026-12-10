# coding: utf-8
"""暂存箱：刀落只垒箱，日审才并库。

木木 2026-11-27 21:23 定（原话「语料这个所谓重建一次花费确实很大……我给你加个暂存箱，
每次刀落，你都先给我进暂存箱，你不用先重建。但是进暂存箱里的东西可以参与检索。
……然后呢等到日审的时候，OK 开始重建。」）拆成四步：

  一、刀落只垒箱：这一段（天＋段＋号）进暂存箱，不重建索引库；
  二、箱里的东西当天就能被检索到；
  三、日审才重建：正式并进库、清箱；
  四、命中箱里的段，结果里要自报一声「这段还没并进库」。

2026-11-29 03:02 又补一句：机械能做的当场做掉。所以进箱时顺手把这一段的向量也算出来，
写箱自己的小 npz（绝不碰 emb.npz），当天语义也能摸到；算不出来就明说只走字面。

箱子跟主库同构：segments / seg_fts / terms / meta 四张，字段一字不差；另多一张
staging 账，记「哪一天、何时进箱、并了没有」。检索侧只把箱当补候选，主库一个字节
都不改——这里写库一律写 staging.db，读主库一律只读（见 存储.py 的 开箱 那一段）。

册里四条照旧：只 return 不 print、不 sys.exit、import 这一刻不干活、路径只问 路径.py。
"""
import contextlib
import hashlib
import os
import sqlite3
import time
from collections import Counter

from . import 路径, 切词


# ── 箱子在哪 ──────────────────────────────────────────────────────────────
def 箱子路():
    """暂存库：跟 v3.db 同一个索引目录，独立一份文件。"""
    return 路径.暂存库()


def 向量路():
    """箱自己的向量池：跟 emb.npz 同一个目录，独立一份文件（绝不写 emb.npz）。"""
    return 路径.暂存向量()


# 跟主库同构的四张表，外加 staging 账。
# seg_fts 用同一把刀切出来的 tokens；seg_vocab 是它的词表投影，术语表 terms 从它算。
_SCHEMA = """
CREATE TABLE IF NOT EXISTS segments(
    anchor TEXT PRIMARY KEY, sid TEXT, n INTEGER, kind TEXT, time TEXT,
    fname TEXT, line INTEGER, chars INTEGER, dl INTEGER, tokens TEXT, text TEXT,
    uid TEXT, page_key TEXT);
CREATE TABLE IF NOT EXISTS terms(term TEXT PRIMARY KEY, df INTEGER, idf REAL);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS seg_fts USING fts5(anchor UNINDEXED, tokens);
CREATE VIRTUAL TABLE IF NOT EXISTS seg_vocab USING fts5vocab(seg_fts, 'row');
CREATE TABLE IF NOT EXISTS staging(
    anchor TEXT PRIMARY KEY, 天 TEXT, 进箱时间 TEXT, 并入日期 TEXT DEFAULT '');
"""


def _开写():
    """写箱只有这一扇门：建表（幂等）＋拿连接。箱子第一次用时才建。

    2026-11-29 外审顺手查了 staging.db 这一头：它本来就是「从第一条 DML 起 sqlite3
    自动开事务、到最后 db.commit() 一次落盘」，半路异常走 close() 回滚——没有「读后写
    却不在事务里」的同类问题，所以这里不另加锁，只把等锁时间放宽到 30 秒：两个进程
    同时给不同段入箱时由 SQLite 自己把写串起来，别忙一下就直接 database is locked。
    """
    p = 箱子路()
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(p), timeout=30)
    db.executescript(_SCHEMA)
    return db


def _开读():
    """读箱一律只读 URI：检索这条路上永远不许把箱子写脏。没有箱就回 None。"""
    p = 箱子路()
    if not p.is_file() or p.stat().st_size == 0:
        return None
    return sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)


# ── 从语料里取一段 ────────────────────────────────────────────────────────
def _主库身份(anchor, text=None, sid=None):
    """同一锚点在主库里那份 {"uid", "uid_v1", "page_key"}；主库没建/没这段/读不动都回 None。

    为什么不自己算：建库那边已经拿轴行算过 page_key 了，箱里再拿页头算一遍是**另一把尺**，
    算出来对不上就是同一段两个身份（木木 2026-12-01 17:10 明说）。

    2026-12-03 全审第 1 条：同锚点不等于同正文。段被重切过之后，主库那份是旧正文，
    它的 uid／页键也是旧版本的；正文不同还照抄，等于把旧身份焊到新正文上。更糟的是
    旧页键的中段是**会话号**，重切后这一段可能已经不在那个会话的页里。所以正文不同、
    或页键里的会话不是这一段自己的，就打个「异文」戳，_段身份 见了不许继承。
    """
    try:
        from . import 存储
        主 = 存储.段身份_of(anchor)
        if not 主:
            return None
        主 = dict(主)
        if text is not None:
            旧 = 存储.by_ref(anchor)
            # by_ref 也认 uid／uid_v1，锚点没对上就不是同一行，不当成旧正文。
            if 旧 and 旧[0] == anchor and 正文哈希(旧[3] or "") != 正文哈希(text):
                主["异文"] = "正文"
        if sid and 主.get("page_key"):
            部 = str(主["page_key"]).split("|")
            if len(部) == 3 and 部[1] and 部[1].lower() != str(sid).strip().lower():
                主["异文"] = 主.get("异文") or "会话"
                主["页键会话"] = 部[1]
        return 主
    except Exception:  # noqa: BLE001 —— 主库没建、读不动都只让这一段走后面的口，不掀翻入箱
        return None


def _段身份(s):
    """这一段叫什么：调 段表 那一处公式（页键 + 段起点），不再自己抄一份。

    回 {"uid", "page_key", "源", "报警"}。页键按顺序问：
      1. 主库同一锚点那份 page_key（建库已经算过，箱里直接抄——两处天然同一把尺）；
      2. 页头（页.页归属 → 页名 → 段表.页键）。
    两条都要过 `段表.段页装得下` 这道自检：**段表自己也会错**，页的起止装不下这一段
    就判定认错了，退回兜底身份并报警，不许照抄越界的页名。
    两样都没有（箱里是新段、主库还没建）也按兜底＋报警——静默兜底就是悄悄丢页。
    """
    from . import 段表
    越界 = ""
    主 = _主库身份(s.get("anchor"), s.get("text"), s.get("sid"))
    异文 = bool(主 and 主.get("异文"))
    if 异文:
        # 2026-12-03 全审第 1 条：同锚但正文不同（或主库页键是另一个会话的），主库那份
        # 是旧版本的 uid／页键，一个字都不许抄；下面按这一段自己的页头重算并标待核。
        因 = ("正文跟主库那份不同" if 主["异文"] == "正文"
              else "主库页键属于另一个会话 %s" % (主.get("页键会话") or "?"))
        越界 = "同锚点%s，不继承主库旧 uid／页键，按自己的页头重算（待核）" % 因
    if 主 and 主.get("page_key") and not 异文:
        k = 主["page_key"]
        if 段表.段页装得下(k, s.get("time")):
            # 主库已经算过这一段的页键和 uid（库里现在真正在用的那个名字）：直接抄，
            # 两处不可能对不上。主库那份 uid 是空的才现场按同一处公式算。
            uid = 主.get("uid") or 段表.段身份(k, s.get("time"))
            return {"uid": uid, "page_key": k, "源": "主库页键", "报警": ""}
        越界 = "主库页键 %s 的起止装不下这一段（段起 %s），判定认错了" % (k, s.get("time") or "")
    elif 主 and 主.get("uid") and not 异文:
        # 主库自己也没认到页（uid 是 v1: 兜底）：照抄，别让同一段两个身份；但这件事要说出来。
        return {"uid": 主["uid"], "page_key": "", "源": "主库兜底",
                "报警": "主库这一段也没有页键（uid 照抄主库，这个名字里没有页）"}
    try:
        from . import 页
        时刻 = str(s.get("time") or "")
        归 = 页.页归属(s.get("天") or 时刻[:10], 时刻[11:19], s.get("sid"))
        if 归 and 归.get("页名"):
            k = 段表.页键(归["天"], 归["页名"], 归.get("会话") or s.get("sid"))
            if k and 段表.段页装得下(k, 时刻):
                return {"uid": 段表.段身份(k, 时刻), "page_key": k,
                        "源": "页头", "报警": 越界}
            if k:
                越界 = (越界 + "；" if 越界 else "") + "页头页键 %s 的起止装不下这一段" % k
    except Exception:  # noqa: BLE001 —— 页头读不动只让这一段退兜底，不掀翻入箱
        pass
    return {"uid": 段表.兜底身份(s.get("sid"), s.get("text")), "page_key": "",
            "源": "兜底",
            "报警": (越界 + "；" if 越界 else "") + "认不到页，这个名字里没有页"}


def 正文哈希(text):
    """正文的 SHA-1 哈希：给「同锚点正文变没变」一把两边都能算的尺（2026-11-29 外审）。

    外审指出 tools\\补语料.py 只靠「跑前/跑后锚点差集」认新段：同一锚点被重切过、
    正文变了但锚点没变的段，差集会把它当旧的，箱里那份文本和向量就一直是旧的。
    那里改成拿这份哈希跟箱里存的正文比；整段比字符串又长又容易踩行尾口径，所以比哈希。
    跟 _段身份 的 uid 不是一回事——uid 只看段头标题，这里看整段正文。
    """
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def 取段(段, 号, 天=""):
    """（段, 号）→ 语料里那一段的行；天 给了就核一下段头的日期。

    语料是 origin\\corpus\\<会话号>.md，段头 `## [锚点] 类型 时间`。
    锚点不补零（写的是 1085 就 1085），所以按尾部数字认号，别只认 %03d。
    """
    sid = str(段 or "").strip()
    if sid.endswith(".md"):
        sid = sid[:-3]
    if not sid:
        raise ValueError("段（会话号）不能空")
    try:
        n = int(str(号).strip())
    except (TypeError, ValueError):
        raise ValueError("号要一个整数，给的是：%r" % (号,)) from None
    p = 路径.语料() / (sid + ".md")
    if not p.is_file():
        raise FileNotFoundError("语料里没有这个会话：%s（找的是 %s）" % (sid, p))
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    cur, out = None, []
    for i, line in enumerate(lines):
        m = 切词.SEG_RE.match(line)
        if m:
            if cur is not None:
                out.append(cur)
            cur = {"anchor": m.group(1), "kind": m.group(2), "time": m.group(3),
                   "line": i + 2, "buf": []}
        elif cur is not None:
            cur["buf"].append(line)
    if cur is not None:
        out.append(cur)
    hit = None
    for s in out:
        a = s["anchor"]
        tail = a.rsplit("-", 1)[-1]
        if a.rsplit("-", 1)[0] != sid or not tail.isdigit():
            continue
        if int(tail) == n:
            hit = s
            break
    if hit is None:
        raise LookupError("语料里没这一段：%s 第 %d 号（这份会话共 %d 段）" % (sid, n, len(out)))
    text = "\n".join(hit["buf"]).strip()
    tm = hit["time"]
    d = tm[:10] if len(tm) >= 10 and tm[4] == "-" and tm[7] == "-" else ""
    if 天 and d and d != str(天):
        raise ValueError("给的天是 %s，可这一段段头写的是 %s（%s）——先把天对上再入箱"
                         % (天, d, tm))
    return {"anchor": hit["anchor"], "sid": sid, "n": n, "kind": hit["kind"],
            "time": tm, "fname": p.name, "line": hit["line"], "text": text,
            "天": d or str(天 or "")}


# ── 箱内派生：词表 / meta ─────────────────────────────────────────────────
def _重算词表(db):
    """terms 表从箱自己的 seg_vocab 重算；df/idf 都只按箱内段算。

    检索时用的是「主库 df + 箱内 df」的合并口径（见 存储.py），这张表只保证
    箱子自己是自洽的、日审并库前能独立对账。
    """
    n = db.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
    db.execute("DELETE FROM terms")
    db.execute("INSERT INTO terms(term, df, idf) SELECT term, doc, 0 FROM seg_vocab")
    if n:
        db.execute("UPDATE terms SET idf = ln(1.0 + (? - df + 0.5) / (df + 0.5))", (n,))


def _重算meta(db):
    """箱子的自述：段数、平均长度、覆盖范围、切词口径——跟主库 meta 同名同义。"""
    n = db.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
    dl = db.execute("SELECT COALESCE(SUM(dl), 0) FROM segments").fetchone()[0] or 0
    lo, hi = db.execute("SELECT MIN(time), MAX(time) FROM segments").fetchone()
    kv = {
        "n_segments": str(n),
        "avgdl": str((dl / n) if n else 0.0),
        "cover_min": lo or "",
        "cover_max": hi or "",
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tokenizer": "wordlist+jieba",
        "tokenizer_rev": str(切词.TOKENIZER_REV),
        "vocab_hash": 切词.vocab_version(),
        "vocab_n": str(切词.vocab_n()),
        "keep_single": str(切词.keep_single()),
    }
    for k, v in kv.items():
        db.execute("INSERT OR REPLACE INTO meta(k, v) VALUES (?, ?)", (k, v))


# ── 向量：进箱时顺手算，算不了就明说 ──────────────────────────────────────
# 2026-11-29 外审指出：原来 _算向量 把整份 staging-emb.npz 读进内存、改完再直接
# np.savez_compressed 写正式路径。两个后果——
#   一、两个进程同时给不同段入箱，后写完的会把先写完的那一份整份盖掉，那一段的向量
#       当天就没了（检索漏段）；
#   二、单进程写到一半崩，正式文件可能变成半截，整份向量池读不出来。
# 修法：读改写整段抱进一把跨进程锁，并且先写同目录临时件、再 os.replace 原子换名。
# 锁用独占创建（O_CREAT|O_EXCL）的锁文件，跟 索引新旧._账锁、压力板._抢锁、投递 是
# 同一套做法，不另发明一种；锁的粒度到整份 npz 就够，不细到单段。
_锁寿 = 20.0    # 锁文件超过这么久没动静就当残锁（写一份小 npz 只要几毫秒到几秒）
_锁等 = 30.0    # 抢锁最多等这么久；等不到只让这一段没有向量，不把入箱拖死


def _锁路(p):
    return p.with_name(p.name + ".lock")


@contextlib.contextmanager
def _向量锁(p):
    """整份向量池的跨进程互斥：O_CREAT|O_EXCL 建锁，出门只删自己那一把。

    锁里写 pid/nonce/起始秒。判残锁只看 mtime；放锁时核 nonce，锁被接管了就一根
    手指都不碰（索引新旧 2026-11-17 外审踩过「无条件 unlink 删掉别人的锁」）。
    """
    lock = _锁路(p)
    lock.parent.mkdir(parents=True, exist_ok=True)
    nonce = os.urandom(8).hex()
    正文 = ("%d|%s|%.3f" % (os.getpid(), nonce, time.time())).encode("ascii")
    截止 = time.time() + _锁等
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                龄 = time.time() - lock.stat().st_mtime
            except FileNotFoundError:
                continue                      # 刚被别人放掉，马上重抢
            if 龄 > _锁寿:
                # 残锁：删之前重读一遍，确认还是同一份（跟 索引新旧._账锁 一个口径）
                try:
                    旧 = lock.read_bytes()
                    if lock.read_bytes() == 旧 and time.time() - lock.stat().st_mtime > _锁寿:
                        lock.unlink()
                        continue
                except (FileNotFoundError, PermissionError):
                    pass
            if time.time() >= 截止:
                raise TimeoutError("向量池的锁等不到：%s（另一进程在写？）" % lock)
            time.sleep(0.02)
            continue
        else:
            try:
                os.write(fd, 正文)
            finally:
                os.close(fd)
            break
    try:
        yield
    finally:
        try:
            if lock.read_bytes() == 正文:
                lock.unlink()
        except (FileNotFoundError, PermissionError):
            pass


def _存向量(p, anchors, vecs, fps=None):
    """先写同目录临时件、再 os.replace 原子换名（2026-11-29 外审）。

    临时件名必须以 .npz 结尾：np.savez_compressed 见名字不带 .npz 会自己再加一个，
    os.replace 就对不上目标了。换名失败重试几拍——Windows 上读的一方可能正开着它。

    2026-12-03 全审 65-p2 ①：fps 跟 anchors 一行一份，记下这一行向量建的时候
    那段正文的指纹；跟主池一样，检索只认「池里指纹 == 当前正文指纹」的行。
    老池没有这一列时传空串，等于判它们没分。
    """
    import numpy as np

    临 = p.with_name(".%s.tmp-%d.npz" % (p.stem, os.getpid()))
    fps = [str(x) for x in (fps or [])]
    if len(fps) != len(anchors):
        fps = [""] * len(anchors)
    try:
        np.savez_compressed(str(临), anchors=np.array(anchors),
                            vecs=vecs.astype(np.float32),
                            fps=np.array(fps))
        for i in range(40):
            try:
                os.replace(str(临), str(p))
                return
            except PermissionError:
                if i == 39:
                    raise
                time.sleep(0.05)
    finally:
        try:
            if 临.is_file():
                临.unlink()
        except OSError:
            pass


def _读向量池(p):
    """读箱自己的小 npz：(anchors, vecs, fps)。老池没有 fps 列就回空串列表。

    只在箱子这一路用；读坏的异常由调用方自己兜（入箱/清箱都不许被它带崩）。
    """
    import numpy as np

    with np.load(p, allow_pickle=True) as z:
        a = [str(x) for x in z["anchors"]]
        v = np.array(z["vecs"])
        f = [str(x) for x in z["fps"]] if "fps" in z.files else [""] * len(a)
    if len(f) != len(a):
        f = [""] * len(a)
    return a, v, f


def _摘旧向量(anchor):
    """把箱向量池里这个锚点的旧块全摘掉——这一段这次没有新向量，不许拿旧的冒充。

    2026-12-03 全审第 7 条：正文先提交、向量后算。算失败时旧块还留在池里，检索
    会拿旧正文的向量配新正文。失败就摘掉旧块，宁可这一段没有向量。
    """
    p = 向量路()
    if not p.is_file():
        return
    import numpy as np

    with _向量锁(p):
        old_a, old_v, old_f = _读向量池(p)
        keep = [i for i, a in enumerate(old_a) if a != anchor]
        if len(keep) == len(old_a):
            return
        _存向量(p, [old_a[i] for i in keep], old_v[keep],
                [old_f[i] for i in keep])


def _算向量(anchor, text):
    """给这一段算向量，写箱自己的 npz。失败只回原因，绝不把入箱带崩。

    为什么要在这儿算（木木 2026-11-29 03:02）：机械能当场做的就做掉——当天
    语义也能摸到这一段。算不出来（模型没装、onnx 缺、内存不够）就说明白，
    检索那边只走字面，不假装有向量。

    2026-11-29 外审：编码放在锁外（模型那一步最慢，抱住锁会把别的进程全堵住）；
    只有「读整份 → 摘同锚点旧块 → 接新块 → 写整份」这一段进锁，写法见上面说明。
    """
    try:
        import numpy as np

        from . import 语义

        chunks = 语义.chunks_of(text)
        if not chunks:
            raise ValueError("这一段没有正文")
        vecs = 语义.encode(chunks).astype(np.float32)
        p = 向量路()
        p.parent.mkdir(parents=True, exist_ok=True)
        with _向量锁(p):
            old_a, old_v, old_f = [], None, []
            if p.is_file():
                try:
                    # 用 with 把 NpzFile 关掉再换名：Windows 上有人开着它，os.replace 会
                    # 被占（虽然 _存向量 有重试，但这里能早关就早关）。
                    old_a, old_v, old_f = _读向量池(p)
                except Exception:
                    old_a, old_v, old_f = [], None, []
            # 幂等：同一段的旧块先摘掉，再按这一段的新块序列接回去。
            keep = [i for i, a in enumerate(old_a) if a != anchor]
            new_a = [old_a[i] for i in keep] + [anchor] * len(chunks)
            new_f = [old_f[i] for i in keep] + [语义._文印(text)] * len(chunks)
            if old_v is not None and keep:
                new_v = np.concatenate([old_v[keep], vecs], axis=0)
            else:
                new_v = vecs
            _存向量(p, new_a, new_v, new_f)
        return {"好了": True, "块": len(chunks), "路径": str(p)}
    except Exception as e:  # noqa: BLE001 —— 向量是顺手算的，失败只交代原因
        # 2026-12-03 全审第 7 条：算失败不能把旧块留在池里冒充新正文的向量。
        摘 = "没试"
        try:
            _摘旧向量(anchor)
            摘 = "已摘旧向量"
        except Exception:  # noqa: BLE001 —— 摘不掉也不许把入箱带崩
            摘 = "旧向量没摘掉"
        return {"好了": False, "原因": "%s: %s" % (type(e).__name__, e), "旧向量": 摘}


# ── 对外三样：入箱 / 读箱 / 清箱 ─────────────────────────────────────────
def 入箱(天, 段, 号, 算向量=True):
    """把（天, 段, 号）这一段垒进暂存箱。幂等：同一段写两遍只留一份。

    回一份账：锚点、天、时间、字数、词数、箱里现有几段、向量算没算。
    这一趟只写 staging.db / staging-emb.npz，主库一个字节都不碰。

    2026-11-29 外审顺手查过 staging.db 这一头：segments / seg_fts / staging / terms /
    meta 的写全在同一段隐式事务里，最后 db.commit() 一次落盘，半路异常 close() 回滚；
    没有「读后写却不在事务里」的问题，所以不另加锁（见 _开写 的说明）。
    """
    s = 取段(段, 号, 天)
    toks = 切词.terms(s["text"])
    身份 = _段身份(s)          # 2026-12-01：页键 + 段起点，公式只有 段表 那一处
    uid, page_key = 身份["uid"], 身份["page_key"]
    db = _开写()
    try:
        db.execute(
            "INSERT OR REPLACE INTO segments(anchor, sid, n, kind, time, fname, line, chars, "
            "dl, tokens, text, uid, page_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (s["anchor"], s["sid"], s["n"], s["kind"], s["time"], s["fname"], s["line"],
             len(s["text"]), len(toks), " ".join(toks), s["text"], uid, page_key))
        # FTS5 不能 INSERT OR REPLACE：先按 rowid 删同锚点的旧行，再插一份。
        for (rid,) in db.execute("SELECT rowid FROM seg_fts WHERE anchor = ?",
                                 (s["anchor"],)).fetchall():
            db.execute("DELETE FROM seg_fts WHERE rowid = ?", (rid,))
        db.execute("INSERT INTO seg_fts(anchor, tokens) VALUES (?, ?)",
                   (s["anchor"], " ".join(toks)))
        db.execute("INSERT OR REPLACE INTO staging(anchor, 天, 进箱时间, 并入日期) "
                   "VALUES (?, ?, ?, '')",
                   (s["anchor"], s["天"], time.strftime("%Y-%m-%d %H:%M:%S")))
        _重算词表(db)
        _重算meta(db)
        db.commit()
        n = db.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
    finally:
        db.close()
    if 算向量:
        向量 = _算向量(s["anchor"], s["text"])
    else:
        # 没让算也算「这一段这次没有向量」：同锚旧块留着就会配新正文冒充。
        摘 = "没试"
        try:
            _摘旧向量(s["anchor"])
            摘 = "已摘旧向量"
        except Exception:  # noqa: BLE001
            摘 = "旧向量没摘掉"
        向量 = {"好了": False, "原因": "这一趟没让算", "旧向量": 摘}
    return {"anchor": s["anchor"], "天": s["天"], "time": s["time"], "kind": s["kind"],
            "chars": len(s["text"]), "dl": len(toks), "词数": len(set(toks)),
            "箱里": n, "向量": 向量,
            # 2026-12-01：箱里这一段的身份从哪来，说清楚；兜底的那批带一句报警。
            "uid": uid, "page_key": page_key, "uid源": 身份["源"], "报警": 身份["报警"]}


def 读箱():
    """检索侧读箱：回段表、箱内 df、箱内段数、总词数、staging 账。

    df 从 segments.tokens 自己数（不依赖 fts5vocab 在只读连接里能不能开），
    箱里段数很少，这一步很便宜。没有箱就回一份空的，调用方照常跑主库。
    """
    out = {"有": False, "n": 0, "dl": 0, "segs": [], "df": {}, "账": {}}
    db = _开读()
    if db is None:
        return out
    try:
        out["有"] = True
        rows = db.execute(
            "SELECT anchor, sid, n, kind, time, fname, line, chars, dl, tokens, text, page_key "
            "FROM segments ORDER BY time").fetchall()
        df = Counter()
        for r in rows:
            out["segs"].append({
                "anchor": r[0], "sid": r[1], "n": r[2], "kind": r[3], "time": r[4],
                "fname": r[5], "line": r[6], "chars": r[7], "dl": r[8], "tokens": r[9],
                "text": r[10], "page_key": r[11] or "", "staged": True})
            out["dl"] += int(r[8] or 0)
            for t in set((r[9] or "").split()):
                df[t] += 1
        out["n"] = len(rows)
        out["df"] = dict(df)
        try:
            out["账"] = {r[0]: {"天": r[1], "进箱时间": r[2], "并入日期": r[3]}
                         for r in db.execute(
                             "SELECT anchor, 天, 进箱时间, 并入日期 FROM staging")}
        except sqlite3.Error:
            out["账"] = {}
    finally:
        db.close()
    return out


def 读箱向量():
    """检索侧读箱的向量池：回 (anchors 列表, 向量矩阵, fps 或 None)。没有箱就回空。

    2026-12-03 全审 65-p2 ①：fps 是每行建向量时那段正文的指纹，跟主池同一把尺；
    老箱池没有这一列就回 None，由 语义.search 判成「老池，不拿它算分」。
    """
    p = 向量路()
    if not p.is_file():
        return [], None, None
    try:
        import numpy as np

        with np.load(p, allow_pickle=True) as z:
            a = [str(x) for x in z["anchors"]]
            v = z["vecs"]
            f = [str(x) for x in z["fps"]] if "fps" in z.files else None
        return a, v, f
    except Exception:  # noqa: BLE001 —— 箱子向量坏了只让语义走字面，不掀翻检索
        return [], None, None


def 查箱(expr, limit=400):
    """在箱的 seg_fts 上做一次 MATCH，回候选锚点（按 bm25 排）。

    expr 跟主库那条是同一个（存储.py 的 match_expr 拼的）；箱里没有的词
    在 MATCH 里按 0 命中处理，不报错。只读，没有箱就回空表。
    """
    if not expr:
        return []
    db = _开读()
    if db is None:
        return []
    try:
        return [r[0] for r in db.execute(
            "SELECT anchor FROM seg_fts WHERE seg_fts MATCH ? ORDER BY bm25(seg_fts) LIMIT ?",
            (expr, int(limit))).fetchall()]
    except sqlite3.Error:
        return []
    finally:
        db.close()


def _删段们(anchors, 要哈希=None):
    """删箱里这几段：segments + seg_fts + staging，外加向量池里同锚点的块。

    只写 staging.db / staging-emb.npz，主库一个字节不碰。
    返回真删掉的条数（按箱里实际存在的算）—— 清箱 和 并完清箱 共用这一处。

    2026-12-03 全审第 6 条：并完清箱 已经按正文哈希算好了该清哪些，这里原来只按
    anchor 删，读箱和删箱之间同一锚点被重写就会误删新版本。要哈希 给了就删前复核
    那一行正文的哈希，对不上的不删；复核和删除在同一段事务里，按 rowid 删。
    """
    anchors = [str(a) for a in (anchors or []) if a]
    if not anchors:
        return 0
    p = 箱子路()
    if not p.is_file():
        return 0
    db = sqlite3.connect(str(p), timeout=30)
    删过 = set()
    try:
        rows = db.execute(
            "SELECT rowid, anchor, text FROM segments WHERE anchor IN (%s)"
            % ",".join("?" * len(anchors)), tuple(anchors)).fetchall()
        for rid, a, t in rows:
            if 要哈希 is not None and 正文哈希(t or "") != 要哈希.get(a):
                continue
            for (fid,) in db.execute("SELECT rowid FROM seg_fts WHERE anchor = ?",
                                     (a,)).fetchall():
                db.execute("DELETE FROM seg_fts WHERE rowid = ?", (fid,))
            db.execute("DELETE FROM segments WHERE rowid = ?", (rid,))
            db.execute("DELETE FROM staging WHERE anchor = ?", (a,))
            删过.add(a)
        _重算词表(db)
        _重算meta(db)
        db.commit()
    finally:
        db.close()
    if 删过:
        try:
            import numpy as np

            pv = 向量路()
            if pv.is_file():
                # 2026-11-29 外审：清箱跟入箱会碰同一份 npz，这里也必须走同一把锁、
                # 同一条「临时件 + os.replace」；否则清箱这一下能把别人刚写进去的
                # 向量整份盖掉，或者留下半截文件。删空时写一份 0 块的空池，不 unlink
                # （读的一方可能正开着它，Windows 上删不掉；空池读出来也还是空）。
                with _向量锁(pv):
                    old_a, vecs, old_f = _读向量池(pv)
                    keep = [i for i, a in enumerate(old_a) if a not in 删过]
                    if keep:
                        _存向量(pv, [old_a[i] for i in keep], vecs[keep],
                                [old_f[i] for i in keep])
                    else:
                        _存向量(pv, [], vecs[:0], [])
        except Exception:  # noqa: BLE001 —— 向量清不干净不影响库；下次入箱会覆盖同锚点
            pass
    return len(删过)


def 清箱(天=""):
    """清箱：删掉箱里的段；给了 天 就只清那一天。

    这是「不看主库、直接清」的手口子（保留）。日审重建之后请用 并完清箱()——
    它先确认主库真有这一段，找不到的留着报出来，别把没并进去的一起清掉。
    """
    p = 箱子路()
    if not p.is_file():
        return {"清": 0}
    db = _开读()
    try:
        if 天:
            # 2026-12-03 全审第 2 条：老段头只有时分、没有日期，日期只记在 staging.天 里。
            # 只看 segments.time 会把「账上明明是这一天」的段漏掉；两条都认、UNION 去重。
            anchors = [r[0] for r in db.execute(
                "SELECT anchor FROM segments WHERE substr(time, 1, 10) = ? "
                "UNION SELECT anchor FROM staging WHERE substr(天, 1, 10) = ?",
                (天, 天))]
        else:
            anchors = [r[0] for r in db.execute("SELECT anchor FROM segments")]
    finally:
        db.close()
    return {"清": _删段们(anchors)}


def 并完清箱(天=None):
    """日审重建跑完之后：逐段确认主库真有这个 anchor，有就删箱这一条，没有就留着报出来。

    为什么这么判（木木 2026-11-27 定「日审才重建、正式并进库、清箱」）：
    箱里的段本来就在语料里，重建走的是 语料 → 库，所以「并库」不需要搬正文，
    只要确认主库真有了这个 anchor，再删箱里那一条。找不到的说明重建没把它并进去
    （被空壳排除挡了、语料后来又被改掉），留着不删、报出来——不许拿「清箱」把
    没并进去的也一起抹掉。

    查的是 路径.库当前()（只读，不碰主库）。重建脚本里要在换名成功之后再调：
    换名前调，查到的是临时库或旧库，会把没并的当并了。
    """
    d = 读箱()
    if not d["有"] or not d["n"]:
        return {"清": 0, "留": 0, "留的": [], "异文": [], "天": 天 or ""}
    # 2026-11-30 修（外审全审第 4 条）：原来只认主库有没有这个 anchor，同锚点
    # 「主库旧正文、箱里新正文」也会被当并完删掉。现在把正文哈希一起带上：
    # 只有「同锚点且同正文」才算这一个版本真进了库。异文的不删——删错了找不回来，
    # 留下只是箱子多一条，宁可留。
    箱里 = {}
    账 = d.get("账") or {}
    for s in d["segs"]:
        日 = (s.get("time") or "")[:10]
        if not (len(日) == 10 and 日[4] == "-" and 日[7] == "-"):
            # 2026-12-03 全审第 2 条：老段头只有时分，日期只在箱账 staging.天 里。
            日 = str((账.get(s.get("anchor")) or {}).get("天") or "")[:10]
        if 天 and 日 != str(天)[:10]:
            continue
        箱里[s["anchor"]] = 正文哈希(s.get("text") or "")
    锚 = list(箱里)
    if not 锚:
        return {"清": 0, "留": 0, "留的": [], "异文": [], "天": 天 or ""}
    p = 路径.库当前()
    if not p.is_file() or p.stat().st_size == 0:
        raise FileNotFoundError("主库读不到，没法确认有没有并进去：%s" % p)
    con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        有 = {}
        for i in range(0, len(锚), 200):
            批 = 锚[i:i + 200]
            for r in con.execute(
                    "SELECT anchor, text FROM segments WHERE anchor IN (%s)"
                    % ",".join("?" * len(批)), tuple(批)):
                有[r[0]] = 正文哈希(r[1] or "")
    finally:
        con.close()
    清 = [a for a in 锚 if a in 有 and 有[a] == 箱里[a]]
    异文 = [a for a in 锚 if a in 有 and 有[a] != 箱里[a]]
    留 = [a for a in 锚 if a not in 有]
    if 清:
        # 2026-12-03 全审第 6 条：把算好的哈希一起递下去，删前复核正文；
        # 读箱之后同一锚点被重写成新版本的话，对不上哈希，不删。
        _删段们(清, {a: 箱里[a] for a in 清})
    return {"清": len(清), "留": len(留), "留的": 留, "异文": 异文, "天": 天 or ""}
