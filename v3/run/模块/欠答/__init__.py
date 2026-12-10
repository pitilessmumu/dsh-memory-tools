# coding: utf-8
"""欠答：到线那一刻没答的问题，一条一条记着，答完才清。

# DECISION: 做成模块（只 return 不 print） | when: 2026-11-12 | cause: 木木定的模块化——模块把结果交回主程序，由主程序对人说

对外四个函数，全部返回值，没有一个 print：
  列()        -> 还没答的条目列表
  记(原话)    -> {"记下": 真/假, "重复": 真/假, "序号": 第几条, "条数": 共几条,
                  "说明": 人话, "条": 那条（没记下时是 None）}
  标(标识)    -> 标成答过的那条（标识 = 列() 里每条带的稳定 id，不是下标）
  清()        -> 清空的条数
数据只在一个地方：状态目录下的 owe.json；`OWE_FILE` 能指到别处（自测用）。
"""
import contextlib
import hashlib
import json
import os
import time

# 2026-11-13 尺三：ImportError 兜底删了（原来那行只退两层、插的是 模块\，import 共用照样找不到，本来就是空转）。
import 共用

最多 = 6  # 跟 owe.py 的 MAX 一个口径（2026-11-12 从源件确认）


def _文件():
    # 自测时可以指到别处，免得弄脏真清单（跟 owe.py 一个口子）
    return os.environ.get("OWE_FILE") or os.path.join(str(共用.调("状态")), "owe.json")


def _读状态原():
    """回 (条目, 坏, 原字节)。原字节 是这次真读到的原文，写回时用来核对别人有没有改过。

    坏 是「文件在、但读不动」的原因；文件根本不在不算坏——第一次记就该是空账。

    2026-11-30 修（外审扩展第 3 条）：原来这里把所有异常都折成空列表，于是 `记` 会拿空账
    写回去，把一份读不动的老账（里面可能还有没答的话）整份盖掉。现在把「没有文件」和
    「文件坏了」分开：坏的只报不改。
    """
    p = _文件()
    if not os.path.exists(p):
        return [], "", b""
    try:
        with open(p, "rb") as f:
            原 = f.read()
        d = json.loads(原.decode("utf-8"))
    except Exception as e:  # noqa: BLE001 —— 读不动就是读不动，具体异常原文留着给人看
        return [], "%s: %s" % (type(e).__name__, e), None
    if not isinstance(d, list):
        return [], "顶层不是列表（是 %s）" % type(d).__name__, 原
    # 2026-12-01 全审第25步第3条：原来只验顶层是 list。列表里混着 null／字符串时，
    # 列() 的 x.get 会抛，清() 却照样写 []——同一份坏账，读的时候炸、清的时候毁证据。
    # 现在整份都验：每一条都得是对象；有一条不是就整份算「读不动」，列/记/标/清一起拒绝。
    坏条 = next((i for i, x in enumerate(d, 1) if not isinstance(x, dict)), None)
    if 坏条 is not None:
        return [], "第 %d 条不是对象（是 %s）" % (坏条, type(d[坏条 - 1]).__name__), 原
    return d, "", 原


def _读状态():
    """回 (条目, 坏)。写回要用的原字节由 `_读状态原` 带出来，读的这一步仍走同一处。"""
    d, 坏, _ = _读状态原()
    return d, 坏


def _读():
    return _读状态()[0]


_锁等 = 5.0     # 抢写锁最多等这么久；等不到就抛，不静默丢这一步
_锁寿 = 10.0    # 锁文件超过这么久没动静就当残锁（写一份小 json 只要几毫秒）


@contextlib.contextmanager
def _写锁(p):
    """欠答账的跨进程写锁：O_CREAT|O_EXCL 建锁，出门只删自己那一把。

    跟 暂存箱._向量锁、索引新旧._账锁 是同一套做法，不另发明一种。
    """
    lock = p + ".lock"
    nonce = os.urandom(8).hex()
    正文 = ("%d|%s|%.3f" % (os.getpid(), nonce, time.time())).encode("ascii")
    截止 = time.time() + _锁等
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                龄 = time.time() - os.path.getmtime(lock)
            except OSError:
                continue                      # 刚被别人放掉，马上重抢
            if 龄 > _锁寿:
                # 残锁：删之前重读一遍，确认还是同一份（跟 暂存箱._向量锁 一个口径）
                try:
                    with open(lock, "rb") as f:
                        旧 = f.read()
                    if 旧 != 正文 and time.time() - os.path.getmtime(lock) > _锁寿:
                        os.unlink(lock)
                        continue
                except OSError:
                    pass
            if time.time() >= 截止:
                raise TimeoutError("欠答账的锁等不到：%s（另一个写手还占着）" % lock)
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
        # 先把锁读完、关掉，再删：Windows 上删一个还开着的文件会 PermissionError，
        # 吞掉它就等于永远不释放锁（2026-12-03 实测踩到）。
        try:
            旧 = open(lock, "rb").read()
        except OSError:
            旧 = None
        if 旧 == 正文:
            try:
                os.unlink(lock)
            except OSError:
                pass


def _写(条目, 原):
    """整份写回：唯一临时名 + 跨进程锁 + 写前重读比对。

    2026-12-03 全审第25步第3条：原来固定 owe.json.tmp、读-改-写全程无锁，两个写手
    会互相覆盖。现在临时件名带 pid + 随机串；写前在锁里重读一遍，跟这次读到的
    原字节 不一致就抛，绝不拿旧账盖新账；锁等不到也抛，不许静默降级。
    """
    p = _文件()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with _写锁(p):
        现在 = b""
        if os.path.exists(p):
            with open(p, "rb") as f:
                现在 = f.read()
        if 现在 != (原 if 原 is not None else b""):
            raise RuntimeError("欠答账在写之前被别人改了（%s）：这次不写，先重读再标" % p)
        tmp = "%s.%d-%s.tmp" % (p, os.getpid(), os.urandom(6).hex())
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                # 不在这里截尾：满额该由 记() 先挪一条已答，或者明说没记下；
                # 写的时候闷声切掉最老那条，就是 2026-11-09 修过的那个 bug。
                json.dump(条目, f, ensure_ascii=False, indent=1)
            os.replace(tmp, p)
        finally:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass


def _净(原话):
    """老 owe.py 的 norm：去掉首尾空白、行尾统一成 \\n。"""
    话 = (原话 or "").strip()
    return 话.replace("\r\n", "\n").replace("\r", "\n")


def _同话(甲, 乙):
    """同一句话：去空白后（含行内空白压成一个空格）一样就算同一句。"""
    return " ".join(_净(甲).split()) == " ".join(_净(乙).split())


def _现在():
    """记时间戳的口径跟 owe.py 一致：`11-12 11:54`。"""
    日 = 共用.调("现在", "day")[5:]
    return "%s %s" % (日, 共用.调("现在", "hm"))


def _标识(条):
    """条目的稳定标识：自带 id 优先；老账没有 id 就用正文指纹。两样都空回 ""。"""
    i = str(条.get("id") or "").strip()
    if i:
        return i
    话 = _净(条.get("text"))
    if not 话:
        return ""
    return "t-" + hashlib.sha1(话.encode("utf-8")).hexdigest()[:16]


def 列():
    """还没答的条目，按记进去的顺序。每条都带稳定 id（老账没有 id 的按正文指纹补）。"""
    条目, 坏 = _读状态()
    if 坏:
        raise RuntimeError("欠答账读不动了（%s）：%s。原件一个字没动，先看这份文件。" % (坏, _文件()))
    见得 = [x for x in 条目 if not x.get("done")]
    for x in 见得:
        # 空字符串 id 也算「没有」，按正文指纹补；非空 id 原样保留（它是稳定的那一份）。
        if not str(x.get("id") or "").strip():
            i = _标识(x)
            if i:
                x["id"] = i
    return 见得


def 记(原话):
    """把一句没答的话记进去（一字不改）。

    两条保护照 owe.py 的老语义搬过来（2026-11-12 复审发现搬漏了）：
      - 同一句（去空白后相同）已经挂着没答：不新增，返回「重复」标记和它在第几条；
      - 满额（最多 6 条，跟 owe.py 的 MAX 一样）：先挪一条已答的腾位（老脚本挪最老那条），
        一条已答的都没有就一条不丢、返回「没记下」。
    """
    话 = _净(原话)
    if not 话:
        raise ValueError("欠答要的是原话，空的记不了")
    条目, 坏, 原 = _读状态原()
    if 坏:
        # 2026-11-30（外审扩展第 3 条）：读不动的账不许按空账写回，原件留着才是恢复依据。
        return {"记下": False, "重复": False, "序号": 0, "条数": 0, "故障": 坏,
                "说明": "欠答账读不动了（%s）——一个字没动，先看 %s" % (坏, _文件()),
                "条": None}

    # 同一句话不重复记：已经在清单上挂着没答，就指回「列() 看得见的那份」第几条
    # 2026-12-01 全审第25步第1条：原来拿 enumerate(条目, 1) 的全账下标当序号，而 列()
    # 先滤掉已答项；前面有已答的时，回执里说「第 N 条」指的是另一条。现在跟 列() 同口径数。
    for n, it in enumerate((x for x in 条目 if not x.get("done")), 1):
        if _同话(it.get("text"), 话):
            return {"记下": False, "重复": True, "序号": n, "条数": len(条目),
                    "说明": "已经在清单上，第 %d 条（没重复记）" % n, "条": it}

    # 满额：先挪掉已答的腾位；条数不正常地超了，就一条一条挪，绝不动没答的
    挪过 = []
    while len(条目) >= 最多:
        答过 = [n for n, it in enumerate(条目) if it.get("done")]
        if not 答过:
            return {"记下": False, "重复": False, "序号": 0, "条数": len(条目),
                    "说明": "清单满了（%d 条）而且一条已答的都没有——没记下，先答掉一条再来"
                            % 最多,
                    "条": None}
        # 清单新的在前，老的在后：最老的那条已答在最后
        挪过.append(条目.pop(答过[-1]))

    新 = {"id": "t-" + hashlib.sha1(话.encode("utf-8")).hexdigest()[:16],
          "at": _现在(), "text": 话, "done": False, "done_at": ""}
    条目.insert(0, 新)
    _写(条目, 原)

    说明 = "记下了，第 1 条；清单现在 %d 条没清" % sum(1 for x in 条目 if not x.get("done"))
    if 挪过:
        说明 += "（腾位挪走 %d 条已答）" % len(挪过)
    return {"记下": True, "重复": False, "序号": 1, "条数": len(条目),
            "说明": 说明, "条": 新}


def 标(标识):
    """把「列出来能看到」的那一条标成答过了，返回那一条。

    2026-12-03 全审第25步第2条：原来按可见列表的下标取条，列到标之间清单一变
    （别人记了一条、答了一条）就会标到另一条。现在只认稳定标识：条目自带 id，
    老账没有 id 就用正文指纹；没有稳定标识的条目当场拒，不许猜。数字下标不再接受——
    列() 会把每条 id 一起印出来，标的时候抄那个。
    """
    全部, 坏, 原 = _读状态原()
    if 坏:
        raise RuntimeError("欠答账读不动了（%s）：%s。这次不标，先看原文件。" % (坏, _文件()))
    见得 = [x for x in 全部 if not x.get("done")]
    key = str(标识 or "").strip()
    if not key:
        raise ValueError("标要给条目 id：先 列()，把每条前面的 id 抄过来")
    if key.isdigit():
        raise ValueError("按序号标会标错条（列表一变就错）；用 列() 里每条前面的 id，"
                         "像 标 t-1a2b3c4d")
    标识们 = []
    for 条 in 见得:
        i = _标识(条)
        if not i:
            raise ValueError("清单里有一条没有稳定标识（id 和正文都空），不能标；"
                             "先看原文件：%s" % _文件())
        标识们.append(i)
    命中 = [条 for 条, i in zip(见得, 标识们) if i == key]
    if not 命中:
        raise IndexError("没有 id 为 %r 的欠答条；先 列() 看现在的 id" % key)
    if len(命中) > 1:
        raise ValueError("id %r 对上 %d 条（正文重复），不能猜是哪条" % (key, len(命中)))
    条 = 命中[0]
    条["done"] = True
    条["done_at"] = _现在()
    _写(全部, 原)
    return 条


def 清():
    """全清（只在确认都答过时用），返回清掉几条。账读不动就拒绝——清一份读不动的账等于销毁证据。"""
    条目, 坏, 原 = _读状态原()
    if 坏:
        raise RuntimeError("欠答账读不动了（%s）：%s。这次不清，先看原文件。" % (坏, _文件()))
    _写([], 原)
    return len(条目)
