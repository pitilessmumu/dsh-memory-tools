# -*- coding: utf-8 -*-
# DECISION: 重建起分离进程，不走 powershell、不弹控制台 | when: 2026-11-02 | cause: 现场逼的
# DECISION: freshness.py 搬进册，对外名字「查索引」 | when: 2026-11-13 | cause: 工地收成一棵树，根上不再留孤儿脚本
# DECISION: 册里不 print / 不 sys.exit / import 那一刻不算路径 | when: 2026-11-13 | cause: 册只 return，说话交给 main；路径只问 路径.py
# DECISION: 索引过期改走「自动重建」一路，锁和账都睡沙箱 state，显式 DSH_ALLOW_REBUILD 那条道一字不动 | when: 2026-11-16 | cause: 原来只报一句 not-authorized、等人手动跑；过期就一直拿旧库答，人不在就永远不建
# DECISION: 自动重建这轮补的六处——成功清败账、起不来不算败、起后死补记、换名失败回滚、活 pid 不按时间判陈旧、nonce 不对不白吃 6 小时 | when: 2026-11-16 | cause: 独立复审八条条条属实，前四条是「失败永久停摆／一次性抖动换永久关闸／起后死无账／两次换名不原子」
# DECISION: 建() 自己没锁——前台重建和 work 里三个脚本（跑重建/真重建-0718/重建索引-1115）直接调它，所以 nonce 管不到后来者；这轮不动它 | when: 2026-11-16 | cause: 临时库按 pid 分名要改所有调用方，自动这一路的锁只护得住自己起的那个子进程
# DECISION: 这轮先用「换名失败回滚 .bak」而不是「临时库按 pid 分名」 | when: 2026-11-16 | cause: 回滚只改建() 内部，就能把「新库＋老向量」扳回一致；pid 分名要动调用方，留到下一轮
# DECISION: 锁陈旧先看 pid 死活，死了立刻清；拿不到句柄分「没权限／没这个 pid」 | when: 2026-11-18 | cause: 建库进程意外死掉后锁还挂在盘上，时间窗口里谁都进不来，重建连撞 already-running
"""索引新不新：记忆文件和语料比「当前这个库」新，就是旧的。

用法（人走的那个口折进主程序了，这里不带命令行）：
    python run\\main\\main.py 查索引            # 只看，打印旧/新（旧了退 1）
    python run\\main\\main.py 查索引 --rebuild  # 旧了就当场重建（前台，会等）

为什么挂在检索入口而不是养一个常驻进程：常驻进程会默默死掉，没人发现；
检索入口每次被叫醒时顺手比一下 mtime，成本是一次 stat，跑不掉也死不了。

对外：
  stale()                 回 (旧了没, 记忆最新, 戳里那个时间)
  rebuild_in_background() 起分离重建进程，回 started / already-running / not-authorized / failed
                          （设了 DSH_ALLOW_REBUILD 走这条老路，一字不改）
  自动重建()              索引过期时那条「自己走、有人管得住」的路，回 started / already-running /
                          too-soon / disabled / last-failed / failed（见函数头上的四道闸）
  跑自动重建(nonce)        子进程那一侧：核锁 → 真建一次 → 结果写账写日志 → 放锁，回退出码
  记成(来源)              一趟真换成了的重建成功：把账上的「上次果」改写成「成」（建() 自己叫）
  清自动账()              人工把「上次失败」这笔账清零（清完才会再自动重试）
  LAST_WHY / LAST_DEBT    stale() 说完留在这儿的两个字符串，hybrid 会读
  查()                    给 main.py 的「查索引」子命令用：多回一个重建退出码（没重建就是 None）
"""

import contextlib
import io
import json
import os
import subprocess
import time
import uuid

from . import 回话, 路径
from . import 切词 as _切词   # 词表跟着切词搬进册了，别再按本文件位置拼

# 2026-11-13 复审：词表路径不在这里算（那是「import 时干活」），要比 mtime 的地方现问切词
LOCK_QUIET = 600  # 锁十分钟内有动静就当重建还在跑，别再起一个

# ── 自动重建那四道闸的参数（2026-11-16）────────────────────────────────
# 2026-11-16 复审：原来那个 30 分钟硬上限（AUTO_LOCK_STALE）撤了——pid 还活着就不按时间判陈旧，
# 不然「清自动账」一执行（6 小时闸同时失效）就会把一趟真跑着的重建判陈旧、再起一趟。
# 换成这个：账停在「起」、超过 15 分钟还没落账、锁里那个 pid 又不在，才补记失败。
AUTO_START_STALE = 15 * 60  # 「起」超过 15 分钟没落账、锁里进程也不在 → 补记失败
# DECISION: 锁龄过 2 小时也算陈旧 | when: 2026-11-16 | cause: 撤掉 30 分钟上限后，pid 被复用且恰好活着会让锁永远被当「在建」，只剩人工删锁这一条路——又是一种永久停摆；正常一趟两三分钟，2 小时只可能是死锁
AUTO_LOCK_MAX = 2 * 3600     # 锁龄硬上限：pid 活着但锁超过这么久，判陈旧并写一行日志
AUTO_GAP = 6 * 3600         # 两次自动重建之间至少隔 6 小时
AUTO_LOG_MAX = 400          # 日志上限 400 行，超了从头砍，不许无限长

# 账的互斥（2026-11-17）：两个人同时写账，后写的把前一个的键整份冲掉——
# 「上次果=败」一丢，last-failed 永久停摆，只有人工「清自动账」能救。
_账锁老 = 3.0    # 账锁超过这么久没松开就当残锁（读改写只有几毫秒，3 秒是给慢盘留的）
_账锁等 = 0.5    # 抢账锁最多等半秒；抢不到这一趟不写账（宁可不记，也不拿旧账盖别人）
_账锁层 = 0      # 同一进程里嵌套进出账锁的层数；>0 时不再抢盘上的锁

LAST_WHY = ""  # 最近一次 stale() 为什么判旧——给调用方印人话，不靠猜
LAST_DEBT = ""  # 戳第三行：代码注记欠账（空 = 没有）。索引是新的，但代码注记没跟着清


# DECISION: 新鲜度要比切词口径和词表，不只比 md 的 mtime | when: 2026-11-05 | cause: 换刀那天索引明明过期了，检查说它是新的
# 2026-11-13 12:10：只量真正进索引的那几份。原来把 记忆\ 下所有 .md 都算成
# 「记忆最新」，可 现场.md／接力.md／记忆\轴.md 根本不进库（进库的是 重建索引 的
# 「记忆们」那十四份 + 轴正本），于是每写一次现场就报一次「索引过期」——
# 09:36 外审那回是差 1811 秒，12:06 我这一趟是差 10508 秒，全是假阳性。
_名单缓存 = None
_名单试过 = False


def _记忆名单():
    """进索引的那几份（不带 .md）。拿不到就返回 None，退回老口径（宁可多报，不装新）。"""
    global _名单缓存, _名单试过
    if _名单试过:
        return _名单缓存
    _名单试过 = True
    try:
        from .重建索引 import 记忆们 as _名
        名单 = {str(x) for x in _名}
        _名单缓存 = 名单 or None
    except Exception:
        _名单缓存 = None
    return _名单缓存


def _newest():
    t = 0.0
    记忆目录 = 路径.记忆()
    名单 = _记忆名单()
    # 记忆柜 / 语料 / 记忆柜里的轴，三处都问 路径（记忆柜是 V3 自己那份，不是工作区正本）
    # 2026-11-13 03:29：改看正本。抄本那一份已经不参与建库了，盯着它等于盯一个空壳——
    # 正本天天在长、抄本不动，还会一直报「是新的」，那才是最坏的一种新。
    for d, pat in ((记忆目录, ".md"), (路径.语料(), ".md"), (路径.轴正本(), ".md")):
        if not os.path.isdir(d):
            continue
        for n in os.listdir(d):
            if n.endswith(pat):
                if d == 记忆目录 and 名单 is not None and n[:-3] not in 名单:
                    continue  # 不在库里的（现场/接力/轴视图），改了也不算过期
                try:
                    t = max(t, os.path.getmtime(os.path.join(d, n)))
                except OSError:
                    pass
    # 词表也是索引的一部分：它一改，库里的 df/idf 全作废（2026-11-05 加）。
    try:
        t = max(t, os.path.getmtime(str(_切词.词表路径())))
    except OSError:
        pass
    return t


def _stamp_vocab():
    """戳里记的切词口径。老戳只有一行时间、没有第二行，返回空串。"""
    try:
        with io.open(路径.索引戳(), encoding="utf-8") as f:
            parts = f.read().split()
        return parts[1] if len(parts) > 1 else ""
    except Exception:
        return ""


def _now_vocab():
    """口径串 = 词表哈希 + 单字开关 + 实现版本（`hash:single:rev`）。三栏都要，缺一栏对不上。"""
    try:
        return "%s:%d:%d" % (_切词.vocab_version(), _切词.keep_single(), _切词.TOKENIZER_REV)
    except Exception:
        return ""


def _stamp_debt():
    """戳第三行：旁检查欠账（空 = 干净）。按行读，别按空白切——这行本身含空格。"""
    try:
        with io.open(路径.索引戳(), encoding="utf-8") as f:
            lines = f.read().splitlines()
        return lines[2].strip() if len(lines) > 2 else ""
    except Exception:
        return ""


def _stale_别的库(库, newest):
    """DB_INDEX 指到别的库时的新鲜度：只比这份库自己的 mtime，绝不读默认戳。

    为什么选这条路而不是「读它同目录同名的那份戳」：写戳的只有 重建索引._写戳()，
    它问的始终是 路径.索引戳()（默认库那份），别的库盘上根本不会有自己的戳。
    硬要求同目录同名戳，等于让每个 DB_INDEX 库永远判「没有戳＝过期」；把写端也
    改成跟着 DB_INDEX 走，又会让「重建到临时库」那一趟把戳写到临时库旁边，
    默认库反而永远读不到新戳——那是把每天在跑的那条路改坏。库文件 mtime 是唯一
    跟这份库绑死、又绝不可能串到别的库的时间源，所以用它。
    """
    global LAST_WHY, LAST_DEBT
    LAST_DEBT = ""          # 戳的第三行（欠账）在别的库上无从得知，不冒充
    try:
        ts = os.path.getmtime(str(库))
    except OSError:
        LAST_WHY = "自定义索引库不在（%s）" % 库
        return True, newest, 0.0
    if newest > ts + 1:
        LAST_WHY = "记忆文件或语料比这份索引库新（%.0f > %.0f）" % (newest, ts)
        return True, newest, ts
    LAST_WHY = ""
    return False, newest, ts


def stale():
    """索引戳比记忆文件旧 = 索引过期。没有戳也算过期（第一次）。

    2026-11-05 加第二道：戳里记了切词口径，和现在这代对不上也算过期。mtime 只看得见
    「文件改了没」，看不见「切词换刀了没」——换刀那天的病就在这儿。

    2026-12-01：新鲜度跟着「当前这个库」走。默认库（库v3()）仍读 路径.索引戳()，
    这条老路一个字节没动；DB_INDEX 指到别的库时改看库文件自己的 mtime（见 _stale_别的库）。
    """
    global LAST_WHY, LAST_DEBT
    newest = _newest()
    库 = 路径.库当前()
    if not 路径.是默认库(库):
        return _stale_别的库(库, newest)
    # 2026-12-03 全审第 6 条：默认库文件本身没了，戳再新、词表再对也不是「新鲜」——
    # 原来只查戳在不在，库被删了仍回 False，日审可能因此跳过恢复。
    if not os.path.exists(str(库)):
        LAST_DEBT = _stamp_debt()
        LAST_WHY = "默认索引库不在（%s）" % 库
        return True, newest, 0.0
    LAST_DEBT = _stamp_debt()
    if not os.path.exists(路径.索引戳()):
        LAST_WHY = "没有索引戳（第一次建，或者戳丢了）"
        return True, newest, 0.0
    try:
        with io.open(路径.索引戳(), encoding="utf-8") as f:
            ts = float(f.read().split()[0] or 0)
    except Exception:
        LAST_WHY = "索引戳读不出来"
        return True, newest, 0.0
    have = _stamp_vocab()
    now = _now_vocab()
    if now and have != now:
        LAST_WHY = "切词口径换了：索引按 %s 建的，现在是 %s（词表:单字开关:实现版本）" % (have or "未记", now)
        return True, newest, ts
    if newest > ts + 1:
        LAST_WHY = "记忆文件或语料比索引新（%.0f > %.0f）" % (newest, ts)
        return True, newest, ts
    LAST_WHY = ""
    return False, newest, ts


def _locked():
    try:
        return time.time() - os.path.getmtime(路径.重建锁()) < LOCK_QUIET
    except OSError:
        return False


# ── 自动重建：锁、账、日志（2026-11-16）─────────────────────────────────
# 这一段只回答四件事：现在有没有人在建、上一趟什么时候起的、成了还是败了、要不要记一行。
# 真建不在这儿，在 重建索引.建()；这里只负责「谁有资格去建」和「建完谁落账」。
# 三样东西都睡沙箱 state（路径问 路径.py），不碰工作区、不碰记忆正本。


def _读账():
    """读自动重建那本账；读不出来、或不是一份表，就当没账（宁可多试一次，不装懂）。"""
    try:
        with io.open(路径.自动重建账(), encoding="utf-8") as f:
            账 = json.load(f)
        return 账 if isinstance(账, dict) else {}
    except Exception:
        return {}


def _写账(账):
    """整份重写账：先写带 pid 的临时件再 os.replace，读的人不会读到半本。"""
    p = 路径.自动重建账()
    tmp = p.with_name(p.name + ".tmp%d" % os.getpid())
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(账, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return False
    return True


def _读文本(p):
    """读一个锁文件的原文；不在、读不出来一律回空串（0 字节锁和没有锁在这里长得一样）。"""
    try:
        with io.open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


@contextlib.contextmanager
def _账锁():
    """账的互斥：读-改-写整段抱在同一把锁里，别人刚写的键不会被这份旧账盖掉。

    为什么不用 自动重建锁：那把锁代表「一趟重建正在跑」，一跑两三分钟；账却要在这
    中间反复更新（起、弃、结果）。共用一把，写账就得等整趟重建跑完。
    锁是 自动重建.json 旁边那个 .lock：O_EXCL 占，出门只删「我自己的」那一把
    （2026-11-17 外审：原来出门无条件 unlink，A 的锁被 B 接管后 A 会把 B 的锁删掉）。
    空壳（0 字节）和超过 3 秒没松的残锁可以清，但删之前都重读一遍原文，
    对得上才删。最多等 0.5 秒，抢不到 yield False——这一趟不写账。
    同一进程里嵌套进来（写账 → 写日志去重）不重复抢盘上的锁。
    """
    global _账锁层
    if _账锁层:
        _账锁层 += 1
        try:
            yield True
        finally:
            _账锁层 -= 1
        return
    p = 路径.自动重建账()
    q = p.with_name(p.name + ".lock")
    try:
        q.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    token = "%d:%s" % (os.getpid(), uuid.uuid4().hex[:8])
    截止 = time.time() + _账锁等
    fd = -1
    while True:
        try:
            fd = os.open(str(q), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            break
        except OSError:
            原 = _读文本(q)
            try:
                龄 = time.time() - os.path.getmtime(str(q))
            except OSError:
                龄 = 0.0
            if not 原.strip() or 龄 > _账锁老:
                # 空壳/残锁：删之前重读一遍，还是这一份才删（中间换了新锁就放手）
                if _读文本(q) == 原:
                    try:
                        q.unlink()
                    except OSError:
                        pass
            if time.time() >= 截止:
                yield False
                return
            time.sleep(0.02)
    try:
        os.write(fd, ("%d\n%.0f\n%s\n" % (os.getpid(), time.time(), token)).encode("utf-8"))
    except OSError:
        if not _读文本(q).strip():      # 只删自己刚建的那个空壳
            try:
                q.unlink()
            except OSError:
                pass
        yield False
        return
    finally:
        os.close(fd)
    if token not in _读文本(q):
        # 刚建的锁被别人当空壳清掉又换了：不进临界区，也不删别人的锁
        yield False
        return
    _账锁层 = 1
    try:
        yield True
    finally:
        _账锁层 = 0
        if token in _读文本(q):     # 只删自己那一把；被接管了就放手
            try:
                q.unlink()
            except OSError:
                pass


def _读锁():
    """读锁：回 (pid, 起始秒, 原文)。锁不在或解析不出来，pid/起始秒都是 0。"""
    try:
        with io.open(路径.自动重建锁(), encoding="utf-8") as f:
            文本 = f.read()
    except OSError:
        return 0, 0.0, ""
    parts = 文本.split()
    pid, 起 = 0, 0.0
    if parts:
        try:
            pid = int(parts[0])
        except ValueError:
            pid = 0
    if len(parts) > 1:
        try:
            起 = float(parts[1])
        except ValueError:
            起 = 0.0
    return pid, 起, 文本


# DECISION: 判死要分清「没这个 pid」和「没权限」 | when: 2026-11-18 | cause: OpenProcess 拿不到句柄就回 False，会把别人正跑着的锁判死清掉；判不了必须当活着
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000   # Windows 上查一个 pid 在不在的最小权限
SYNCHRONIZE = 0x00100000                     # 再加这个才能等它；只查权限不够
_ERROR_ACCESS_DENIED = 5                     # 拿不到句柄时这个码说明进程在、只是不让碰
_ERROR_INVALID_PARAMETER = 87                # 这个码说明压根没有这个 pid
_WAIT_OBJECT_0 = 0                           # 等到了 → 进程已经退出
_WAIT_TIMEOUT = 258                          # 没等到 → 还活着


def _进程活着(pid):
    """这个 pid 还在不在；只用来判陈旧，不用来判「锁是不是我的」（那个还看 nonce）。

    Windows 上不许用 os.kill(pid, 0)——那是真要人命（TerminateProcess）。
    OpenProcess 拿不到句柄时不能一律当死：ERROR_ACCESS_DENIED(5) 是没权限、进程还在；
    ERROR_INVALID_PARAMETER(87) 才是没有这个 pid；别的错码判不了，按活着算。
    拿到句柄也不能只凭「拿到了」就说活——别人手里还攥着这个已退出进程的句柄时，
    OpenProcess 照样成功；所以再 WaitForSingleObject(柄, 0) 看一眼它有没有已退出。
    pid <= 0 或不是数字 → 没有这个进程，回 False（_锁陈旧 会退回时间判据）。
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            核 = ctypes.WinDLL("kernel32", use_last_error=True)
            核.OpenProcess.restype = ctypes.c_void_p
            柄 = 核.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
            if not 柄:
                错 = ctypes.get_last_error()
                if 错 == _ERROR_ACCESS_DENIED:
                    return True             # 没权限碰它 → 它还在
                if 错 == _ERROR_INVALID_PARAMETER:
                    return False            # 没有这个 pid
                return True                 # 别的错码判不了，也当活着
            try:
                果 = 核.WaitForSingleObject(ctypes.c_void_p(柄), 0)
            finally:
                核.CloseHandle(ctypes.c_void_p(柄))
            if 果 == _WAIT_OBJECT_0:
                return False                # 已经退出（句柄还留在别人手里也骗不过这一下）
            return True                     # 258 = 还在跑；WAIT_FAILED 等判不了，当活着
        except Exception:
            # 判不了就当它活着：宁可这一趟不建，也不许两个一起建
            return True
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


# DECISION: 活 pid 不按时间判陈旧 | when: 2026-11-16 | cause: 30 分钟硬上限会在「清自动账」后把一趟真跑着的重建判陈旧，两个一起写库
# DECISION: pid 明确已死就直接算陈旧，不用等时间窗 | when: 2026-11-18 | cause: 建库进程意外死掉后锁还挂在盘上，时间窗口里谁都进不来，重建连撞 already-running
def _锁陈旧(pid, 起):
    """陈旧 = （pid 明确已死）或（原来的时间判据成立：锁龄过 AUTO_LOCK_MAX）。

    2026-11-18 补：pid 能读出来、又不是 0，且进程已经不在了 → 立刻陈旧，不用等时间窗。
    pid 读不出来 / 是 0 / 不是数字时只按时间判（起也读不出来时龄算成无穷大，照样陈旧），
    不抛异常。pid 只用来判陈旧，不用来判活——锁是不是自己那一把仍旧看 nonce。
    """
    try:
        有pid = int(pid) > 0
    except (TypeError, ValueError):
        有pid = False
    if 有pid and not _进程活着(pid):
        return True
    try:
        龄 = time.time() - float(起)
    except (TypeError, ValueError):
        return False
    if 龄 > AUTO_LOCK_MAX:
        _写日志("%s | 锁 | pid %s %s，但锁已 %.0f 分钟，判陈旧（pid 可能被复用）"
                % (_时(), pid, "还活着" if 有pid else "不明", 龄 / 60.0),
                键="%s|锁超龄" % time.strftime("%Y-%m-%d %H"))
        return True
    return False


def _占锁(pid, nonce):
    """O_EXCL 建锁：建上了回 True，建不上说明别人先占了（绝不覆盖别人的锁）。"""
    p = 路径.自动重建锁()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except OSError:
        return False
    try:
        os.write(fd, ("%d\n%.0f\n%s\n" % (int(pid), time.time(), nonce)).encode("utf-8"))
    finally:
        os.close(fd)
    return True


def _改锁(pid, nonce):
    """把锁里的 pid 换成真在建的那个（子进程自己的）。锁不在、或 nonce 不是我的，一个字不动。

    2026-11-17 外审：原来用 open("w") 直接截断，写到一半被杀就留一个 0 字节空锁，
    后来的人既占不上、又清不掉。现在写临时件再 os.replace；换之前再核一次 nonce，
    中间被换成别人的锁就撤手。
    """
    _, _, 文本 = _读锁()
    if not 文本 or nonce not in 文本:
        return False
    p = 路径.自动重建锁()
    临时 = p.with_name(p.name + ".tmp%d" % os.getpid())
    try:
        with io.open(临时, "w", encoding="utf-8") as f:
            f.write("%d\n%.0f\n%s\n" % (int(pid), time.time(), nonce))
        if nonce not in _读锁()[2]:        # 写临时件这会儿锁被换了，别拿它盖别人
            临时.unlink()
            return False
        os.replace(str(临时), str(p))
    except OSError:
        try:
            临时.unlink()
        except OSError:
            pass
        return False
    return True


def _清陈旧锁():
    """清一把陈旧锁；看着还活着就回 False，一根手指都不碰。

    2026-11-17 外审：原来「读 → 判 → 删」中间不核原文，会把刚换上的新活锁删掉。
    现在删之前重读一遍，pid/起/原文都对得上才删。
    空文本（0 字节空壳）也顺手删掉：不删的话 O_EXCL 永远占不上，
    就是「另一趟重建正在跑」永久停摆。删之前同样重读一次，被换成真锁就放手。
    """
    p = 路径.自动重建锁()
    pid, 起, 文本 = _读锁()
    if not 文本.strip():
        if not p.exists():
            return True
        if _读文本(p) != 文本:             # 中间被换成真锁了，放手
            return False
        try:
            p.unlink()
        except OSError:
            return False
        return True
    if not _锁陈旧(pid, 起):
        return False
    pid2, 起2, 文本2 = _读锁()
    if (pid2, 起2, 文本2) != (pid, 起, 文本):
        return False                        # 判完陈旧到真删之间被换过，放手
    try:
        p.unlink()
    except OSError:
        return False
    return True


def _放锁(nonce):
    """放锁：只删自己那一把（nonce 对得上才动），顺手把老锁 重建锁 也撤掉。"""
    _, _, 文本 = _读锁()
    if not 文本 or (nonce and nonce not in 文本):
        return False
    try:
        路径.自动重建锁().unlink()
    except OSError:
        return False
    try:
        路径.重建锁().unlink()   # 老锁只管十分钟；建完就撤，别让下一次前台重建白等
    except OSError:
        pass
    return True


def _时(ts=None):
    """日志里那个时间：本机时区的「年-月-日 时:分:秒」。"""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts if ts else time.time()))


def _砍日志(p):
    """日志超过 400 行就从头砍，只留最后 400 行。"""
    try:
        with io.open(p, encoding="utf-8", errors="replace") as f:
            行 = f.readlines()
    except OSError:
        return
    if len(行) <= AUTO_LOG_MAX:
        return
    tmp = p.with_name(p.name + ".tmp%d" % os.getpid())
    try:
        with io.open(tmp, "w", encoding="utf-8") as f:
            f.writelines(行[-AUTO_LOG_MAX:])
        os.replace(tmp, p)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def _写日志(行, 键=None):
    """往沙箱 state\\自动重建.log 追一行，超 400 行砍头。

    给了键就按「小时|结论」去重：同一小时内同一个结论只留一行，别把日志写成心跳。
    """
    if 键 is not None:
        with _账锁() as 上了锁:
            if not 上了锁:
                return False
            账 = _读账()
            if 账.get("日志键") == 键:
                return False
            账["日志键"] = 键
            _写账(账)
    p = 路径.自动重建日志()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with io.open(p, "a", encoding="utf-8") as f:
            f.write(str(行).rstrip("\n") + "\n")
        _砍日志(p)
    except OSError:
        return False
    return True


def _不出手(码, 因, 说明):
    """这一趟不动：写一行日志（同一小时同结论不重复记），把码交回去。"""
    _写日志("%s | 不动 | %s | 因：%s | 码：%s"
            % (_时(), 说明, (因 or LAST_WHY or "戳比文件旧").strip(), 码),
            键="%s|%s" % (time.strftime("%Y-%m-%d %H"), 码))
    return 码


def _记结果(成, 码, 尾=""):
    """子进程建完记一笔：成了还是败了、退出码、用时。失败只记一笔（不重试），写进账里等人看。"""
    with _账锁() as 上了锁:
        if not 上了锁:
            return False
        账 = _读账()
        now = time.time()
        起 = float(账.get("上次起") or 0)
        账["上次果"] = "成" if 成 else "败"
        账["上次码"] = int(码)
        账["上次终"] = now
        账["用时秒"] = round(now - 起, 1) if 起 else 0
        账["连续败"] = 0 if 成 else int(账.get("连续败") or 0) + 1
        if 尾:
            账["上次步"] = 尾
        账成 = _写账(账)
        日志成 = _写日志("%s | 果 | exit=%d %s | 用时 %.1fs%s"
                          % (_时(), int(码), "成了" if 成 else "败了", float(账.get("用时秒") or 0),
                             (" | " + str(尾)) if 尾 else ""))
    # 2026-12-03 全审第 7 条：写账/写日志的结果不许丢；没写进去就不能回 True
    # （调用方拿 True 当「落账成功」，写失败还回 True 等于把失败藏起来）。
    return bool(账成 and 日志成)


# DECISION: 重建成功即把自动账上的「上次果」改成「成」 | when: 2026-11-16 | cause: 手动重建过了、索引也新鲜了，账上还挂着「败」，自动那半永久停摆，只有 main.py 自动重建 --清 能救
def 记成(来源="重建"):
    """一趟真换成了的重建成功：把账上的「上次果」改写成「成」，连续败、起不来一起归零。

    2026-11-16 复审补的（失败永久停摆那一条）：`重建索引.建()` 成功不写账、前台重建成功也不
    清账，账上的「败」只有 `main.py 自动重建 --清` 能抹——人手动重建过了、索引也新鲜了，自动
    那半还永远卡在 last-failed。现在 `建()` 换名成功后直接叫这里：main 的重建索引、查索引
    --rebuild、work 里那三个直接调 建() 的脚本，所有手动路径一起认，不用再记得去清账。
    """
    with _账锁() as 上了锁:
        if not 上了锁:
            return False
        账 = _读账()
        now = time.time()
        账["上次果"] = "成"
        账["上次码"] = 0
        账["上次终"] = now
        账["连续败"] = 0
        账["起不来"] = 0
        账["上次步"] = "换成了（%s）" % 来源
        账成 = _写账(账)
    日志成 = _写日志("%s | 成 | 换成了（%s）" % (_时(), 来源))
    # 2026-12-03 全审第 7 条：写账/写日志失败不许照样回 True
    return bool(账成 and 日志成)


def 清自动账():
    """人工清零：把「上次失败」那笔抹掉，下次索引过期就又能自动试一次。回一句人话。

    2026-11-16 复审：锁里那个 pid 还活着时不归零「上次起」——那趟真在跑，6 小时闸要是也被
    这一下抹平，就只剩锁一道闸，下一趟查询很容易把活锁误判成陈旧、两个一起写库。
    """
    with _账锁() as 上了锁:
        if not 上了锁:
            return "另一趟正在写自动重建账，这次没清成，过一会儿再试"
        账 = _读账()
        if not 账:
            return "自动重建账本来就是空的（%s）" % 路径.自动重建账()
        果 = 账.get("上次果") or "（没记）"
        锁pid, 锁起, 锁文本 = _读锁()
        在建 = bool(锁文本.strip()) and not _锁陈旧(锁pid, 锁起)
        if 在建:
            账["连续败"] = 0
            _写账(账)
            _写日志("%s | 清 | 人工清零（上一趟是 %s；有一趟还在跑，起跑时间和结果没动）"
                    % (_时(), 果))
            return ("自动重建账已清零（上一趟是 %s）：有一趟重建正在跑，起跑时间和上次结果都没动，"
                    "等它自己落账；失败原因看 %s" % (果, 路径.自动重建日志()))
        账["上次果"] = "人工清零"
        账["上次起"] = 0
        账["连续败"] = 0
        账["清零于"] = time.time()
        _写账(账)
        _写日志("%s | 清 | 人工清零（上一趟是 %s）" % (_时(), 果))
        return ("自动重建账已清零（上一趟是 %s）：起跑时间归零，下次索引过期就会再试一次；"
                "失败原因看 %s" % (果, 路径.自动重建日志()))


# DECISION: 「起」超 15 分钟且锁里 pid 不在就补记「败」并告警 | when: 2026-11-16 | cause: 子进程死在 import 时账永远停在「起」，不记败、连续败不涨、不告警，每 6 小时静默重试还看着像刚建成
def _起僵了(账, 锁文本, 锁pid):
    """账上停在「起」、起跑超过 15 分钟，锁里的 pid 又不在 → 子进程多半死在 import 那一步。

    2026-11-16 复审：账在 Popen 之前就写成「起」，而子进程那侧的 `from . import 重建索引`
    在 try 之外；它要是在那一步死了，账永远停在「起」——不记败、连续败不涨、不告警，
    每 6 小时静默重试一次，`找相关` 还会说「不到 6 小时」，看着像刚建成。
    """
    if 账.get("上次果") != "起":
        return False
    try:
        起 = float(账.get("上次起") or 0)
    except (TypeError, ValueError):
        起 = 0
    if not 起 or time.time() - 起 < AUTO_START_STALE:
        return False
    if 锁文本.strip() and _进程活着(锁pid):
        return False   # 真还在建（跑长了也算），别冤枉它
    return True


def _补记僵死(告警=None):
    """把「起了却没落账」补记成失败，并告警一行（同一趟只补一次：补完账上就是「败」了）。"""
    说 = "起跑后没落账（超过 15 分钟，锁里的进程也不在了）——多半死在 import 那一步"
    _记结果(False, 1, 说)
    回话.记(告警, "上次自动重建%s，已补记为失败；这次仍用旧索引。" % 说)


def _重建命令():
    """后台自动重建实际要跑的命令：走主入口的「自动重建」，不直连脚本（跟老路一个讲究）。"""
    return [str(路径.解释器()), str(路径.入口()), "自动重建"]


def _起子进程(命令):
    """起一个分离的子进程（不弹黑框、不继承控制台），回它的 pid；起不来就抛。"""
    flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags |= subprocess.CREATE_NO_WINDOW
    if hasattr(subprocess, "DETACHED_PROCESS"):
        flags |= subprocess.DETACHED_PROCESS
    p = subprocess.Popen([str(x) for x in 命令], cwd=str(路径.根()),
                         creationflags=flags,
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return int(p.pid)


def 自动重建(告警=None, 因=""):
    """索引过期时自己走一趟重建，但有人管得住：四道闸全过才起，起完立刻回，一秒都不等。

    a) 没有别的重建在跑：锁在 沙箱\\state\\.auto-rebuild.lock，写 pid ＋ 起始时间；
       锁里那个 pid 还活着就算在建（跑再久也不按时间判陈旧），不在了才清掉重起。
    b) 距上一次自动重建 ≥ 6 小时（账：沙箱\\state\\自动重建.json）。
    c) 没设 DSH_NO_AUTO_REBUILD（老写法 DSH_NO_AUTOREBUILD 也算；设了任何值、哪怕是空值就是关）。
    d) 上一次自动重建不是失败收场：失败只记一笔、不重试，等人 清自动账() 或一次成功的手动重建。

    起的是分离子进程（入口的「自动重建」），本次查询仍用旧索引；换名靠 重建索引.建()，
    三步全成才 os.replace，第二件换不上就回滚 .bak，库与向量同进同退。
    起不来（Popen 被拦、解释器路径不对）只记「起不来」，不算败、不占 6 小时额度，下次还会试；
    子进程要是死在 import 那一步，下一次查询见「起」超 15 分钟且锁里 pid 已死，补记失败并告警。
    """
    if "DSH_NO_AUTO_REBUILD" in os.environ or "DSH_NO_AUTOREBUILD" in os.environ:
        return _不出手("disabled", 因, "DSH_NO_AUTO_REBUILD 设着，不自动重建")
    账 = _读账()
    pid, 起锁, 文本 = _读锁()
    if _起僵了(账, 文本, pid):
        _补记僵死(告警)
        账 = _读账()
    if 文本.strip() and not _锁陈旧(pid, 起锁):
        return _不出手("already-running", 因,
                       "有一个重建在跑（pid %s，起于 %s）"
                       % (pid or "?", _时(起锁) if 起锁 else "不明"))
    if _locked():
        return _不出手("already-running", 因, "老锁 重建锁 十分钟内有动静，当它还在建")
    if 账.get("上次果") == "败":
        return _不出手("last-failed", 因,
                       "上一次自动重建失败收场（exit=%s，%s），不重试，等人清零"
                       % (账.get("上次码", "?"), _时(float(账.get("上次终") or 0))))
    上次 = float(账.get("上次起") or 0)
    if 上次 and time.time() - 上次 < AUTO_GAP:
        return _不出手("too-soon", 因, "距上一次自动重建不到 6 小时（上次起于 %s）" % _时(上次))

    nonce = uuid.uuid4().hex[:12]
    if not _清陈旧锁():
        return _不出手("already-running", 因, "锁看着还活着，这一趟不动")
    if not _占锁(os.getpid(), nonce):
        # 两个进程同时清一把陈旧锁：只有一个抢到 O_EXCL，另一个到这儿就退
        return _不出手("already-running", 因, "锁被别的进程先占了")
    # 占了再核一遍：万一刚清掉的是别人的新锁、别人反手又占了，这一把不算数
    time.sleep(0.05)
    if nonce not in _读锁()[2]:
        return _不出手("already-running", 因, "锁被别的进程接管了")

    因由 = (因 or LAST_WHY or "戳比文件旧").strip()
    _写日志("%s | 起 | 因：%s | 锁：拿到 | nonce=%s 发起 pid=%d（子进程起来会把自己的 pid 写进锁）"
            % (_时(), 因由, nonce, os.getpid()))
    # 起跑前这笔账要跟「记结果」互斥：两个人一前一后读同一本旧账，后写的会把先写的冲掉。
    前起, 前果 = 0, ""
    账写了 = False
    with _账锁() as 上了锁:
        if 上了锁:
            账 = _读账()
            前起 = 账.get("上次起") or 0
            前果 = 账.get("上次果") or ""
            账["上次起"] = time.time()
            账["上次果"] = "起"
            账["上次因"] = 因由
            账["日志键"] = ""
            _写账(账)
            账写了 = True
    try:
        # 顺手把老锁写上：显式那条路（以及下一次自动）看 重建锁 就知道有人在建
        io.open(路径.重建锁(), "w", encoding="utf-8").write("%.0f\n" % time.time())
    except OSError:
        pass
    try:
        pid子 = _起子进程(_重建命令() + [nonce])
    except Exception as e:
        _放锁(nonce)
        # 2026-11-16 复审：起不来只是一次性环境抖动（解释器路径不对、Popen 被拦），原来记「败」
        # 等于换一道永久关闸，比要防的病重。只记「起不来」：上次的果和起跑时间原样还原，
        # 6 小时额度没被吃掉，下次查询还会再试。
        次数 = int(_读账().get("起不来") or 0)
        if 账写了:      # 起跑那笔没写成就别还原：拿瞎编的 0 去盖真账更坏
            with _账锁() as 上了锁:
                if 上了锁:
                    账 = _读账()
                    账["上次起"] = 前起
                    账["上次果"] = 前果 or "起不来"
                    账["起不来"] = int(账.get("起不来") or 0) + 1
                    _写账(账)
                    次数 = int(账["起不来"])
        _写日志("%s | 起不来 | %s: %s | 不记败（下次还会试，已连续 %d 次）"
                % (_时(), type(e).__name__, e, 次数))
        回话.记(告警, "索引重建起不来：%s（这次不算失败，下次还会试）" % e)
        return "failed"
    if not _改锁(pid子, nonce):
        # 2026-11-17 复审补：这一处不看返回值，锁就停在父进程的 pid 上（父马上就退）。
        # 父**不许**在这儿放锁——子进程还要拿它建；真正的闸在子那边：子进程改锁也失败会回 2、不建。
        # 这里只留一句，好让盘上的锁和日志对得上。
        _写日志("%s | 改锁 | 锁里 pid 没换成子进程 %d（nonce=%s）；子进程会再核一次，改不动它回 2 不建"
                % (_时(), pid子, nonce))
    return "started"


def 跑自动重建(nonce=""):
    """子进程那一侧：核锁 → 真建一次 → 结果写账、写日志 → 放锁。回 0 成 / 1 没成 / 2 不该我干 / 3 撞忙。

    为什么要核锁：两个进程同时清一把陈旧锁时，只有一个该真建；锁里那份 nonce 是父进程
    给的，对不上就说明这一趟已经被别人接管了，一个字都不许往库里写。
    不带 nonce 就是人手工叫的：也占一把锁，免得跟自动那趟撞上。
    """
    from . import 重建索引          # 就地 import：import 这一刻谁都不干活
    if nonce:
        if nonce not in _读锁()[2]:
            # 2026-11-16 复审：父进程在 Popen 之前就写了「上次起」；这一趟既然没资格建，
            # 6 小时额度就不该被它吃掉。回 2 之前把起跑时间归零，「起」也降回「弃」。
            with _账锁() as 上了锁:
                if 上了锁:
                    账 = _读账()
                    if 账.get("上次起") or 账.get("上次果") == "起":
                        账["上次起"] = 0
                        if 账.get("上次果") == "起":
                            账["上次果"] = "弃"
                        _写账(账)
            _写日志("%s | 弃 | 锁不是这一趟的（nonce=%s）；起跑时间归零，6 小时额度没被吃掉"
                    % (_时(), nonce))
            return 2
        if not _改锁(os.getpid(), nonce):
            # 2026-11-17 复审：改锁失败，锁里还是父进程那个（快死的）pid。别人随后把它判陈旧
            # 清掉、另起一趟，这一趟却凭 nonce 照样进了 建()——两个一起建。所以这一趟不建：
            # 先把锁还回去（只删 nonce 对得上的那把），起跑那笔也归零，不白吃 6 小时额度。
            _, _, 文 = _读锁()
            还是我的 = bool(文) and nonce in 文
            _放锁(nonce)
            if 还是我的:        # 锁一直是这一趟的（写失败/读抖），才敢动账；被别人接管的不碰
                with _账锁() as 上了锁:
                    if 上了锁:
                        账 = _读账()
                        if 账.get("上次起") or 账.get("上次果") == "起":
                            账["上次起"] = 0
                            if 账.get("上次果") == "起":
                                账["上次果"] = "弃"
                            _写账(账)
            _写日志("%s | 弃 | 锁里 pid 换不动（改锁失败，nonce=%s）；这一趟不建，锁已还"
                    % (_时(), nonce))
            return 2
    else:
        nonce = "人工"
        if not _清陈旧锁() or not _占锁(os.getpid(), nonce):
            return 2
    try:
        结 = 重建索引.建(nonce=nonce)      # 锁是这一趟在外层占的：建() 认得 nonce，不会再占第二把
        忙 = bool(结.get("忙"))
        成 = bool(结.get("全成"))
        # 失败那几步把尾带进账：换名回滚的「已回滚」就在这一步的尾里（只带非 0 的，成功那几步不吵）。
        尾 = "；".join(
            "%s exit=%s%s" % (x.get("名"), x.get("码"),
                              ("（%s）" % x.get("尾")) if (x.get("码") and x.get("尾")) else "")
            for x in (结.get("步") or []))
        码 = 3 if 忙 else (0 if 成 else 1)
    except Exception as e:
        忙, 成, 码, 尾 = False, False, 1, "%s: %s" % (type(e).__name__, e)
    try:
        if 忙:
            # 2026-11-17 外审：撞忙既不是成也不是败，不许写账——写成「败」就把自动重建
            # 永久钉在 last-failed 上。只追一句日志，上次果/连续败/上次码一个都不碰。
            _写日志("%s | 忙 | 另一趟重建在跑，这一趟不落账（不算失败）" % _时())
        else:
            _记结果(成, 码, 尾)
    finally:
        _放锁(nonce)
    return 码


def rebuild_in_background(告警=None):
    """起一个分离的重建进程：不阻塞当前这次检索。

    不用 powershell（会被 360 判成「隐藏执行 PowerShell」），直接拉 python；
    也不弹控制台窗口，免得木木看见黑框一闪。

    2026-11-08 收口：默认拒绝。后台重建会换掉索引库，必须显式给
    DSH_ALLOW_REBUILD=1 才放行。以前是「默认允许 + 外挂 DSH_NO_AUTOREBUILD
    去关」，env 只要没继承到就等于没闸——把安全压在进程祖先上，压不住。
    手动前台重建（python run\\main\\main.py 查索引 --rebuild）不走这里，不受影响。

    2026-11-16 起这一口分两岔：给了 DSH_ALLOW_REBUILD 的走下面那段老路（别的照旧）；
    没给的不再回 not-authorized，改走 自动重建()——四道闸全过才自己走，人照样管得住。
    老路 2026-11-16 复审也补了一道关断：DSH_ALLOW_REBUILD 和 DSH_NO_AUTO_REBUILD 同时设着时
    关断优先——不然它就是「失败不自重试」唯一的后门（设着关也照建，还不落账）。
    """
    # 2026-11-29 23:20 外审点出：这一口原来按「值非空」判，`=0`／`=false` 算放行，
    # 跟 找相关.py 那边「按变量存不存在」判又不一致。两层统一成精确等于 "1"。
    if os.environ.get("DSH_ALLOW_REBUILD", "").strip() != "1":
        # 2026-11-16：没显式放行不再一律回 not-authorized，改走 自动重建() 那四道闸。
        # 设了 DSH_ALLOW_REBUILD 的，下面这段照旧，只多了起跑前那道关断检查。
        return 自动重建(告警=告警)
    if "DSH_NO_AUTO_REBUILD" in os.environ or "DSH_NO_AUTOREBUILD" in os.environ:
        return "disabled"
    if _locked():
        return "already-running"
    try:
        io.open(路径.重建锁(), "w", encoding="utf-8").write("%.0f\n" % time.time())
    except Exception:
        pass
    flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags |= subprocess.CREATE_NO_WINDOW
    if hasattr(subprocess, "DETACHED_PROCESS"):
        flags |= subprocess.DETACHED_PROCESS
    py = str(路径.解释器())
    try:
        # 后台重建也走主入口（2026-11-13）：原来拉的是 v3\run\rebuild-index.py，那文件不存在，
        # 于是「后台重建」只会写一把锁、然后什么都没发生——比不重建更坏，因为锁看着像在跑。
        subprocess.Popen([py, str(路径.入口()), "重建索引", "--不抄"], cwd=str(路径.根()),
                         creationflags=flags,
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        回话.记(告警, "索引重建起不来：%s" % e)
        return "failed"
    return "started"


# DECISION: 前台重建只回码，那一行字交给 main.py 说 | when: 2026-11-13 | cause: 册不说话，main 才说话
# DECISION: 前台重建改走 重建索引 这一册，不再 subprocess 那个不存在的 rebuild-index.py | when: 2026-11-13 | cause: 路径.重建脚本() 指的是 v3\run\rebuild-index.py，盘上根本没有这个文件，于是「查索引 --rebuild」八天来一直空跑
def 前台重建():
    """旧了就当场重建一遭（前台，会等）：回 0 成 / 1 没成 / 3 撞忙，一个字都不印。

    抄正本不在这一步里做——那是另一件事（重建索引 子命令才连带抄），
    这里只管「库要不要重算」。

    2026-11-17 外审：另一种重建正在跑时，建() 交回「忙」的结果（全成=False）。
    那不是「没建成」，是「这趟没资格建」，退 1 会让人以为重建失败，所以单列退 3。
    """
    from . import 重建索引          # 就地 import：两个册互相看得见，但 import 这一刻谁都不干活
    try:
        结 = 重建索引.建()
    except Exception:
        return 1
    if 结.get("忙"):
        return 3
    return 0 if 结.get("全成") else 1


def 查(重建=False):
    """查索引：回 (旧了没, 记忆最新, 戳里那个时间, 重建退出码或 None)。

    原来这条命令是 freshness.py 的 main()：印一行 + --rebuild 前台重建。那一行字现在由
    main.py 的「查索引」子命令说，这里只把「要不要重建、重建退了几」算回来。
    """
    is_old, newest, ts = stale()
    重建码 = None
    if 重建 and is_old:
        重建码 = 前台重建()
    return is_old, newest, ts, 重建码
