# -*- coding: utf-8 -*-
# DECISION: 谁发起不看人看 ERXIA_AXIS_CALLER——程序拉起放行，手动跑一概算「我发起」，没批号直接拒 | when: 2026-11-09 | cause: 木木 11-09 02:47 定「轴是程序的账，我只有读的份」；补轴、改轴、全库重整这些我发起的要先批
# DECISION: 批过的单子只认一次，正文再变一个字指印就对不上，等于没批 | when: 2026-11-09 | cause: 批准的是那一刻那一行，拿旧批复去写改过的新正文就等于绕过审批
"""轴写入的申请闸（木木 2026-11-09 02:47 定）。

规矩：轴是程序的账，我只有读的份。落正本（记忆\\轴\\<天>.md 与 记忆\\轴.md）只有两条路——
  · 程序发起（压缩链自动落轴、换壳落轴）：放行，不弹窗；
  · 我发起（补轴、改轴、全库重整）：先打申请，木木批了才许写，没批号程序直接拒。

谁发起不看人，看环境变量 ERXIA_AXIS_CALLER：压缩链自己拉起 axis-at-compact.py 时传「程序」，
我在命令行/脚本里手动跑的时候没有这个变量，一概算「我发起」。

申请单只写事实，不写理由：哪天、哪一段、原行、改成什么、谁建的、几时建的。
批准单只加三样：谁批的、批的原话、几时批的。批过的单子只认一次（用掉即作废），
正文再变一个字对不上指印，等于没批——要改就重新申请。

文件放在 .dsh-switchman\\axis-work\\apply\\<批号>.json，不另存一份。
"""

import datetime
import hashlib
import json
import os
import sys

# ── 说话：本文件不往街上喊（木木 2026-11-14 02:15 定的口）─────────────────
# 话攒进「装我的那个程序」塞进来的缓冲区，由它一次说出去；没人塞（我手工跑这个文件时）
# 就直接说给终端，不吞话。这是本文件唯一允许开口的地方，别处一律 print → 说。
_说口 = None


def 说(文=""):
    口 = _说口
    if 口 is None:
        sys.stdout.write(str(文) + "\n")
    else:
        口.append(str(文) + "\n")

WHO_PROGRAM = ("程序", "program")
WHO_ME = "二夏"

ST_PENDING = "待批"
ST_APPROVED = "已批"
ST_USED = "已用"
ST_REJECTED = "驳回"


def apply_dir(cwd):
    return os.path.join(cwd, ".dsh-switchman", "axis-work", "apply")


def _path(cwd, pid):
    return os.path.join(apply_dir(cwd), pid + ".json")


def fingerprint(day, start, sid, new_line):
    """这一段这张单子的指印：正文一个字变了，指印就变。"""
    raw = "|".join([str(day or ""), str(start or ""), str(sid or ""), (new_line or "").strip()])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def new_id():
    now = datetime.datetime.now()
    return "A%s-%s" % (now.strftime("%Y%m%d-%H%M%S"), os.urandom(2).hex())


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def _write_json(path, data):
    """写申请单。`axis-work\\apply` 下的单子改动前先留一底（走 轴模块._原子写）。

    2026-11-09 05:17：原来这里自己 open+replace，绕过了留底——单子被谁改过、改前什么样，
    一个字痕迹都没有。批号单是「改轴要批」那条规矩的凭据，凭据本身没痕迹说不过去。
    """
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    # 2026-11-09 05:2x：这里以前只接 ImportError。轴模块导入期也会抛别的异常
    # （语法错、OSError 之类），那种会顺着打单链直冒出去，单子根本落不了盘。
    # 现在一律接住，落到下面的兜底直写分支。
    # 2026-11-14 02:17：原来 `import 轴模块` + 往 sys.path 插本目录兜底。搬进写轴的
    # `内部\` 之后不许再插（木木 01:01：入口以外 insert 一律 0 处），改成按文件路径装
    # 同目录的 轴模块.py。装不上就直写，打单永远有路。
    轴模块 = None
    try:
        import importlib.util
        本目录 = os.path.dirname(os.path.abspath(__file__))
        spec = importlib.util.spec_from_file_location(
            "轴模块", os.path.join(本目录, "轴模块.py"))
        轴模块 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(轴模块)
    except Exception:  # noqa: BLE001 —— 装不上就直写，不许挡打单
        轴模块 = None
    if 轴模块 is not None:
        return 轴模块._原子写(path, text, 谁="轴申请.py")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def make(cwd, day, start, sid, old_line, new_line, who=WHO_ME, why=""):
    """打一张申请单（待批）。同一天同一段同一指印只留一张待批的，不刷屏。"""
    fp = fingerprint(day, start, sid, new_line)
    for rec in all_records(cwd):
        if rec.get("状态") == ST_PENDING and rec.get("指印") == fp:
            return rec
    pid = new_id()
    rec = {
        "批号": pid,
        "谁发起": who,
        "哪天": str(day or ""),
        "哪段": str(start or ""),
        "会话": str(sid or ""),
        "原行": (old_line or "").strip(),
        "改成": (new_line or "").strip(),
        "为什么": str(why or "").strip(),
        "指印": fp,
        "状态": ST_PENDING,
        "建于": datetime.datetime.now().isoformat(timespec="seconds"),
        "批于": "",
        "批的人": "",
        "原话": "",
        "用掉于": "",
    }
    _write_json(_path(cwd, pid), rec)
    return rec


def load(cwd, pid):
    rec = _read_json(_path(cwd, str(pid or "").strip()))
    return rec if rec else None


def all_records(cwd):
    d = apply_dir(cwd)
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for name in names:
        if not name.endswith(".json"):
            continue
        rec = _read_json(os.path.join(d, name))
        if rec is not None:
            out.append(rec)
    return out


def pending(cwd):
    return [r for r in all_records(cwd) if r.get("状态") == ST_PENDING]


def approve(cwd, pid, 原话, 批的人="木木"):
    """批一张单子。没有原话不算批准——批了什么、为什么批，得有一句人话。"""
    rec = load(cwd, pid)
    if rec is None:
        return None, "没有这张单子：%s" % pid
    if rec.get("状态") == ST_USED:
        return None, "这张单子已经用掉了：%s" % pid
    if rec.get("状态") == ST_REJECTED:
        return None, "这张单子驳回了，不能翻案，要写就重新申请"
    real = str(原话 or "").strip()
    if not real:
        return None, "驳回：批准必须带一句原话（你当时怎么说的），空着不算批"
    rec["状态"] = ST_APPROVED
    rec["批于"] = datetime.datetime.now().isoformat(timespec="seconds")
    rec["批的人"] = str(批的人 or "木木")
    rec["原话"] = real
    _write_json(_path(cwd, rec["批号"]), rec)
    return rec, ""


def reject(cwd, pid, 原话, 批的人="木木"):
    rec = load(cwd, pid)
    if rec is None:
        return None, "没有这张单子：%s" % pid
    if rec.get("状态") == ST_USED:
        return None, "这张单子已经用掉了，不能撤回"
    rec["状态"] = ST_REJECTED
    rec["批于"] = datetime.datetime.now().isoformat(timespec="seconds")
    rec["批的人"] = str(批的人 or "木木")
    rec["原话"] = str(原话 or "").strip()
    _write_json(_path(cwd, rec["批号"]), rec)
    return rec, ""


def 退回(cwd, pid, 为什么=""):
    """把一张「已用」的单子退回成「已批」。

    为的是这一格：单子在写盘前就被 consume 掉了，可写盘前还有一道弹窗（land --弹窗）。
    他要是点了拒绝或没点，正本一个字没落，单子却已经废了——按提示重跑只会撞 12，
    等于逼他再批一次。没落笔就不算用掉，所以退回。
    只在「确定没写进正本」的路径上调，别拿它绕开用掉的记账。
    """
    rec = load(cwd, pid)
    if rec is None:
        return None, "没有这张单子：%s" % pid
    if rec.get("状态") != ST_USED:
        return None, "这张单子不是已用（现在是 %s），不用退" % rec.get("状态")
    rec["状态"] = ST_APPROVED
    rec["用掉于"] = ""
    rec["退回于"] = datetime.datetime.now().isoformat(timespec="seconds")
    rec["退回话"] = str(为什么 or "").strip()
    _write_json(_path(cwd, rec["批号"]), rec)
    return rec, ""


def consume(cwd, day, start, sid, new_line):
    """拿一张对得上的批准单，用掉它。指印、哪天、哪段三样都得对上。"""
    fp = fingerprint(day, start, sid, new_line)
    for rec in sorted(all_records(cwd), key=lambda r: r.get("批于") or ""):
        if rec.get("状态") != ST_APPROVED or rec.get("指印") != fp:
            continue
        if str(rec.get("哪天")) != str(day) or str(rec.get("哪段")) != str(start):
            continue
        rec["状态"] = ST_USED
        rec["用掉于"] = datetime.datetime.now().isoformat(timespec="seconds")
        _write_json(_path(cwd, rec["批号"]), rec)
        return rec
    return None


def is_program(caller=None):
    who = (caller if caller is not None else os.environ.get("ERXIA_AXIS_CALLER", "")) or ""
    return who.strip().lower() in [w.lower() for w in WHO_PROGRAM]


def parent_is_host():
    """拉我起来的爹是不是宿主（node）。宿主还没重启、新环境变量还没生效时，
    压缩链拉起的 land 靠这一眼仍然认成「程序发起」。

    只在 Windows 上问一次；问不出来就当不是（宁可要我批，不可悄悄放行）。"""
    if os.name != "nt":
        return False
    try:
        import ctypes

        class _PBI(ctypes.Structure):
            _fields_ = [
                ("Reserved1", ctypes.c_void_p),
                ("PebBaseAddress", ctypes.c_void_p),
                ("Reserved2", ctypes.c_void_p * 2),
                ("UniqueProcessId", ctypes.c_void_p),
                ("InheritedFromUniqueProcessId", ctypes.c_void_p),
            ]

        k32 = ctypes.windll.kernel32
        ntdll = ctypes.windll.ntdll
        handle = k32.GetCurrentProcess()
        pbi = _PBI()
        need = ctypes.c_ulong(0)
        if ntdll.NtQueryInformationProcess(handle, 0, ctypes.byref(pbi), ctypes.sizeof(pbi), ctypes.byref(need)) != 0:
            return False
        ppid = int(pbi.InheritedFromUniqueProcessId or 0)
        if ppid <= 0:
            return False
        h = k32.OpenProcess(0x1000, False, ppid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(1024)
            if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return False
            exe = os.path.basename(buf.value).lower()
        finally:
            k32.CloseHandle(h)
        return exe in ("node.exe", "node")
    except Exception:  # noqa: BLE001 —— 问不出来就按「我发起」处理
        return False


def gate(cwd, day, start, sid, old_line, new_line, caller=None, why=""):
    """落笔前问一句。返回 (结论, 单子)：结论 = program / approved / refused。

    refused 时顺手打一张待批申请单，并把批号带回去——弹窗里要写的就那几行事实。"""
    if caller is not None:
        if is_program(caller):
            return "program", None
    elif is_program() or parent_is_host():
        return "program", None
    rec = consume(cwd, day, start, sid, new_line)
    if rec is not None:
        return "approved", rec
    rec = make(cwd, day, start, sid, old_line, new_line, why=why)
    return "refused", rec


def brief(rec):
    """弹窗里给木木看的那几行（2026-11-09 03:10 他定的次序）：

    先摆问题（改之前），再摆改完什么效果（改之后），然后才说为什么——
    这两段摆前面是为了他不用瞪着眼睛找；批号、哪天哪段是标签，压到最后一行。"""
    if not rec:
        return ""
    rows = [
        "改之前：%s" % (rec.get("原行") or "（这一段还没有行）"),
        "改之后：%s" % (rec.get("改成") or ""),
        "为什么：%s" % (rec.get("为什么") or "（没写）"),
        "哪天 %s　哪段 %s　批号 %s" % (rec.get("哪天", ""), rec.get("哪段", ""), rec.get("批号", "")),
    ]
    return "\n".join(rows)


CARD_MAX = 120          # 卡面正文硬上限（2026-11-10 06:25 木木定：卡上只留四样，长文落文件）


def to_inbox(cwd, rec):
    """单子全文落一份到邮箱，卡面只给路径。"""
    d = os.path.join(cwd, "inbox", "二夏文档")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "二夏-轴单-%s.txt" % (rec.get("批号") or "无号"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(brief(rec) + "\n")
    return path


def card(cwd, rec):
    """卡面只放四样：哪天、哪段、多少字、批号（2026-11-09 03:39 他划的）。

    863 字整段塞进卡里，按钮被挤到看不见——那回他根本没机会点。
    所以这里由程序出卡面，长文自动落邮箱，卡上只给路径；超长直接不许弹。"""
    new_line = rec.get("改成") or ""
    n = len(new_line)
    rows = ["哪天 %s　哪段 %s　%d 字　批号 %s"
            % (rec.get("哪天", ""), rec.get("哪段", ""), n, rec.get("批号", ""))]
    if n > CARD_MAX:
        p = to_inbox(cwd, rec)
        rows.append("全文在 inbox\\二夏文档\\%s" % os.path.basename(p))
    text = "\n".join(rows)
    if len(text) > CARD_MAX + 60:
        raise SystemExit("卡面 %d 字，超过上限，不许弹（长文该落文件）" % len(text))
    return text
