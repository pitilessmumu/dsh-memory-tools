# -*- coding: utf-8 -*-
r"""压缩轴探测器：只盯一件事——壳日志里那条「压缩开始」多没多一条。

木木 2026-11-18 01:03 定名：这条痕叫「压缩轴」。一条压缩轴 = 一刀；
上一条到这一条之间的全是原文，反编译、切三份页就拿这个当边界。

为什么切在压缩轴上不会多吃也不会漏：压缩那一小段里本来就没有拍
（当晚实测十一次压缩，窗口内零拍），两头是干净的。

换壳跟随（木木 01:05 点名要的）：不写死某个壳的文件。每轮重新列会话目录，
谁的日志在长就盯谁；换壳那天新文件一出现，自动接上，老壳的账留在原地不动。

用法：
    python 压迹.py 数 [天] [壳]     全扫一遍，报那天有几刀、各在几点
    python 压迹.py 轴 [天]          只印压缩轴表（读账，不扫日志）
    python 压迹.py 盯               常驻：文件变长才解新长出来那一截，见刀就切页
    python 压迹.py 盯 --一次        只走一轮（给测试用）
    python 压迹.py 账              看每个壳的账
    python 压迹.py 补切 [天] [壳]  对账：相邻两刀之间缺页就补切（页在就跳过）

状态落在 .dsh-switchman\state\压迹\：
    壳-<前8位>.json        每个壳一份，记偏移与已认的刀
    压缩轴-<天>.txt        人看的表，一行一刀：HH:MM:SS 壳 seq
    盯.log                 常驻那份的流水（无窗口跑的时候只有这儿看得见）
"""
import contextlib
import datetime
import glob
import io
import json
import os
import sys
import time
import traceback

import zstandard as zstd

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")

内 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # .dsh-switchman
跑 = os.path.join(内, "v3", "run")                                # 主程序的 run（模块住这儿）
TZ = datetime.timezone(datetime.timedelta(hours=8))
会话根 = os.environ.get("DSH_SESSIONS_DIR") or os.path.join(
    os.path.expanduser("~"), ".dsh", "sessions",
    "--C-Users-19229-Documents-deepseek-harness-default-workspace--")
态目录 = os.path.join(内, "state", "压迹")
魔术 = b"\x28\xb5\x2f\xfd"
块 = 1 << 22
互斥名 = "Local\\dsh-yaji-watch"

# 上一次 切页 没成的原因（人话一句）。盯 的尾行原来只有「没成」两个字，原因只落在 盯.log 里、
# 宿主那行看不见；切页 每次开头清空，没成的那几枝各写一句，盯 就在失败分档话里带出去。
最近因 = ""


def 现在():
    return datetime.datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def 今天():
    return datetime.datetime.now(TZ).strftime("%Y-%m-%d")


def 时刻(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, TZ).strftime("%Y-%m-%d %H:%M:%S")


def 记(行, 也印=True):
    if 也印:
        print("%s %s" % (现在(), 行), flush=True)
    try:
        os.makedirs(态目录, exist_ok=True)
        路径 = os.path.join(态目录, "盯.log")
        if os.path.exists(路径) and os.path.getsize(路径) > 400_000:
            with open(路径, encoding="utf-8") as fh:
                留 = fh.read().splitlines()[-1500:]
            with open(路径, "w", encoding="utf-8") as fh:
                fh.write("\n".join(留) + "\n")
        with open(路径, "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (现在(), 行))
    except Exception:
        pass


def 单实例():
    """命名互斥体：已经有一个在盯就安静退出，不吵、不重复切。"""
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        核 = ctypes.WinDLL("kernel32", use_last_error=True)
        核.CreateMutexW.restype = wintypes.HANDLE
        把手 = 核.CreateMutexW(None, False, 互斥名)
        if not 把手:
            return True
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


def 是子代理(路径):
    """头一行写着 origin=subagent 的就是子代理的日志，不是木木的壳。

    木木 2026-11-18 01:59 定：子代理不进段账、不切页、不写轴（他的对话不是木木的拍）。
    子代理的日志一出生就是父壳历史的一份拷贝（ce54cf6e 那 158 把刀跟 aef2fa70
    一毫秒不差，就是它抄来的），所以算进来会凭空多出一倍的段。
    """
    try:
        with open(路径, "rb") as fh:
            rd = zstd.ZstdDecompressor().stream_reader(fh, read_across_frames=True)
            行 = io.TextIOWrapper(rd, encoding="utf-8", errors="replace").readline()
        return (json.loads(行.strip()).get("origin") == "subagent")
    except Exception:
        return False


def 列日志():
    """会话目录里所有壳日志，按修改时间从新到旧。换壳跟随就靠它每轮重列。

    纯 uuid 目录一个都不收（那 332 份全是子代理）；session- 前缀里也逐个认头一行，
    认出来是 origin=subagent 的一样踢掉。
    """
    出 = []
    for p in glob.glob(os.path.join(会话根, "session-*", "session.v4.jsonl.zstd")):
        名 = os.path.basename(os.path.dirname(p))
        壳 = 名.replace("session-", "")[:8]
        if 是子代理(p):
            continue
        try:
            出.append((os.path.getmtime(p), 壳, p, os.path.getsize(p)))
        except OSError:
            continue
    出.sort(reverse=True)
    return [(壳, p, 大) for _, 壳, p, 大 in 出]


def 态文件(壳):
    return os.path.join(态目录, "壳-%s.json" % 壳)


def 读态(壳):
    try:
        with open(态文件(壳), encoding="utf-8") as fh:
            对 = json.load(fh)
    except Exception:
        return None
    return {"偏移": int(对.get("偏移") or 0),
            "压点": [tuple(x) for x in (对.get("压点") or [])],
            # 2026-12-10 00:50：门二要知道「这一刀的摘要配的是哪一段」，摘要事件也按壳记一份，
            # 只用来去重（已经记过引用的不再记），不参与切页。
            "摘要": [tuple(x) for x in (对.get("摘要") or [])],
            "上次大小": int(对.get("上次大小") or 0),
            "跳过历史": bool(对.get("跳过历史")),
            # 2026-12-01 修（外审查出来的活锁）：这张计数的表原来只在内存里，
            # 每趟 --一次 都从 1 重新数，「连三圈放行」永远到不了 3——
            # 于是刀账不推、「下圈重试」永远等不到下一圈。必须落盘。
            "压点失败": {str(k): int(v) for k, v in (对.get("压点失败") or {}).items()}}


def 写态(壳, 态):
    os.makedirs(态目录, exist_ok=True)
    with open(态文件(壳), "w", encoding="utf-8") as fh:
        json.dump({"偏移": 态["偏移"], "压点": [list(x) for x in 态["压点"]],
                   "摘要": [list(x) for x in (态.get("摘要") or [])],
                   "上次大小": 态["上次大小"], "跳过历史": 态.get("跳过历史", False),
                   "压点失败": dict(态.get("压点失败") or {}),
                   "改": 现在()}, fh, ensure_ascii=False, indent=1)


引用文件 = os.path.join(内, "state", "轴摘要引用.json")


def 写摘要引用(壳, 段起ms, 刀ms, 摘要seq):
    """把「这一刀的那份摘要配的是哪一段」写进 state\\轴摘要引用.json。

    字段跟宿主 `记轴摘要引用` 那份对齐（壳／天／归属天／段起／段起毫秒／摘要{compactionId,
    summarySeq}／写于），外加一个 `刀`。**门二只认这一份**：本册不另存第二份引用，
    宿主那条路和这条路写的是同一张表（2026-12-10 00:50，木木「表是派生件，源头只有一处」）。
    写不进去只记一行，绝不让盯崩。
    """
    try:
        天 = 时刻(段起ms)[:10]
        书 = {}
        try:
            with open(引用文件, encoding="utf-8") as fh:
                书 = json.load(fh)
        except Exception:
            书 = {}
        if not isinstance(书, dict):
            书 = {}
        命中键 = (壳, 天, 时刻(段起ms)[11:])
        旧同段 = None
        for x in [书.get(壳)] + list(书.get("历史") or []):
            if isinstance(x, dict) and (x.get("壳"), x.get("天"), str(x.get("段起"))) == 命中键:
                旧同段 = x
                break
        条 = {"壳": 壳, "天": 天, "归属天": 天, "段起": 命中键[2],
              "段起毫秒": int(段起ms), "requestId": None, "命令": "压迹",
              "摘要": {"compactionId": None, "summarySeq": int(摘要seq)},
              "写于": int(time.time() * 1000), "刀": int(刀ms)}
        键 = 命中键
        # 2026-12-10：宿主那一路写下的「命令」是 switchman-*（auto / tool / req），那是「谁叫的这一刀」
        # 的唯一凭据；压迹只是事后补坐标，不许把自家的名字盖上去（22:19 那一刀就被盖成了「压迹」，
        # 验收「命令是不是 switchman-auto- 开头」当场看不着）。requestId、刀号同理保住。
        旧摘要 = (旧同段.get("摘要") or {}) if isinstance(旧同段, dict) else {}
        旧序 = 旧摘要.get("summarySeq")
        同一次 = True
        有身份 = bool(isinstance(旧同段, dict) and (
            str(旧同段.get("命令") or "").startswith("switchman-")
            or 旧同段.get("requestId") is not None
            or 旧摘要.get("compactionId")))
        if 旧序 is not None:
            try:
                同一次 = int(旧序) == int(摘要seq)
            except Exception:
                同一次 = False
        elif 有身份:
            # 2026-12-11（龙娘）：旧 seq 为空只是「不知道」，不等于同一次已证实。
            # 已经有宿主身份字段（命令/requestId/刀号）却核不出同一次，就不许把
            # 旧失败尝试的命令绑定搬到新摘要上——按绑定证据不足退回，保留原件。
            记("摘要引用绑定证据不足：壳 %s 段起 %s 旧记录有身份无 seq，这次是 %s——保留原件，不继承命令/刀号"
               % (壳, 命中键[2], 摘要seq))
            return False
        if not 同一次:
            记("摘要引用冲突：壳 %s 段起 %s 已记 seq %s，这次是 %s——保留原引用，不搬旧命令/刀号"
               % (壳, 命中键[2], 旧序, 摘要seq))
            return False
        if isinstance(旧同段, dict) and str(旧同段.get("命令") or "").startswith("switchman-"):
            条["命令"] = 旧同段["命令"]
            if 旧同段.get("requestId") is not None:
                条["requestId"] = 旧同段["requestId"]
            旧刀号 = 旧摘要.get("compactionId")
            if 旧刀号 and not 条["摘要"]["compactionId"]:
                条["摘要"]["compactionId"] = 旧刀号
        史 = [x for x in (书.get("历史") or []) if isinstance(x, dict)]
        书["历史"] = ([条] + [x for x in 史
                               if (x.get("壳"), x.get("天"), str(x.get("段起"))) != 键])[:24]
        书[壳] = 条
        目 = os.path.dirname(引用文件)
        os.makedirs(目, exist_ok=True)
        临 = "%s.%d.%d.tmp" % (引用文件, os.getpid(), int(time.time() * 1000) % 100000)
        with open(临, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(书, fh, ensure_ascii=False, indent=1)
        os.replace(临, 引用文件)
        return True
    except Exception:
        记("摘要引用没写下来：%s" % traceback.format_exc(limit=1))
        return False


def 记新摘要(壳, 态, 摘要们, 新压点):
    """这一截里新冒出来的摘要，各记一笔引用：段起＝这份摘要前面最近那把刀前面的那一把。

    跟切页同一个口径（没有前刀就向段表认领壳首段），这样门二拿到的段起跟页那一边
    切出来的是同一个。老摘要不倒回去补（不补做）。
    """
    已 = {tuple(x) for x in (态.get("摘要") or [])}
    全体 = sorted({(int(ms), seq) for ms, seq in
                   list(态.get("压点") or []) + list(新压点 or [])})
    for ms, seq in 摘要们:
        if (ms, seq) in 已:
            continue
        已.add((ms, seq))
        态.setdefault("摘要", []).append((ms, seq))
        前面 = [x[0] for x in 全体 if x[0] <= ms]
        if not 前面:
            记("摘要 seq %s 前面一把刀都没有，不记引用" % seq)
            continue
        刀 = 前面[-1]
        更前 = [x for x in 前面 if x < 刀]
        段起 = 更前[-1] if 更前 else _壳首起(壳, 刀)
        if 段起 is None:
            记("摘要 seq %s 前面没有前刀、段表也没有壳首段，这一笔引用先不写" % seq)
            continue
        if 写摘要引用(壳, 段起, 刀, seq):
            记("摘要引用记下：壳 %s 段起 %s（刀 %s）摘要 seq %s"
                % (壳, 时刻(段起)[11:], 时刻(刀)[11:], seq))


def 叫门二(壳, 段起ms):
    """拿这一段去问门二（轴 vs 这一刀的压缩摘要），只记账、不拦，退几都不往外抛。"""
    import subprocess
    try:
        入口 = os.path.join(跑, "门二.py")
        if not os.path.isfile(入口):
            记("门二入口不在：%s" % 入口)
            return False
        天 = 时刻(段起ms)[:10]
        完 = subprocess.run(
            [sys.executable, 入口, "--天", 天, "--段起毫秒", str(int(段起ms)), "--会话", 壳],
            capture_output=True, timeout=90)
        出 = (完.stdout or b"").decode("utf-8", "replace").strip()
        记("门二（段起 %s）：%s" % (时刻(段起ms)[11:], 出 or ("退 %d" % 完.returncode)))
        return 完.returncode == 0
    except Exception:
        记("门二没叫起来（不挡切页）：%s" % traceback.format_exc(limit=1))
        return False


_已记引用 = set()   # (壳, 段起毫秒, seq)：引用这一行只记一次，重试不重复记
_已叫门二 = set()   # (壳, 段起毫秒, seq)：同一段同一摘要只叫一次门二


def _门二判过(段起ms, 壳, seq):
    """门二的账（state\\门二.jsonl）里已经有「这一段、这份摘要」的结论没有。

    2026-12-10 改判据：原来去账上找「来路：日志 seq N」那句话，账上根本没有这句话，
    所以永远认不出。现在直接读账上的 `摘要序号`：同一 天、同一 会话（8 位）、段起按
    **秒**对齐（账上的 段起毫秒 带毫秒尾巴，轴行只到秒），且 `摘要序号 == int(seq)`，
    就是判过。不再去读「来路」里的任何文字。
    有就不再叫——重试跨进程（`盯 --一次` 每趟都是一个新进程、`压点失败` 却落盘接着数）
    也不会给同一段同一摘要记第二行。只读、找不到就当没判过。
    """
    路 = os.path.join(内, "state", "门二.jsonl")
    天 = 时刻(段起ms)[:10]
    秒 = int(段起ms) // 1000
    try:
        with open(路, encoding="utf-8") as fh:
            for 行 in fh:
                try:
                    对 = json.loads(行)
                except ValueError:
                    continue
                try:
                    if (str(对.get("天")) != 天
                            or str(对.get("会话") or "")[:8] != str(壳)[:8]
                            or int(对.get("段起毫秒")) // 1000 != 秒
                            or 对.get("摘要序号") is None
                            or int(对.get("摘要序号")) != int(seq)):
                        continue
                except (TypeError, ValueError):
                    continue
                return True
    except OSError:
        return False
    return False


def _段条们(值):
    """段起表里一把刀的条目：新形状是 [{"判","段起"}, …]（一段刀切出几段就几条），
    老形状是 {"判","段起"} 或直接给段起 int。统一成 [(判, 段起), …]。"""
    if isinstance(值, dict):
        值 = [值]
    elif isinstance(值, int):
        值 = [{"判": None, "段起": 值}]
    出 = []
    for 条 in 值 or []:
        if isinstance(条, dict):
            出.append((条.get("判"), 条.get("段起")))
        elif isinstance(条, int):
            出.append((None, 条))
    return 出


def 等摘要并叫门二(壳, 路径, 起偏移, 新, 段起表, 等=45):
    """一刀切完，它自己那份摘要大约二十秒后才落。等它落（最多 45 秒），记引用、叫门二。

    木木 2026-11-26 定的是「不靠常驻探测器，宿主一刀叫一次」——所以这一等只能在这里，
    不能指望外面还有个常驻进程替我们盯着。等不到就作罢：不猜、不翻最新一条、不补做。

    2026-12-10：段起表[刀] = [{"判": 判配对结果, "段起": 锁上的那一段的起}, …]——
    一把刀里切出几段就几条（切页 的 段们 带回来的），每一段配为真的各叫各的，不再只叫
    最后一段。一批刀也逐把过：摘要按「它前面最近那把刀」归到那把刀，再逐段记引用、叫门二。
    引用写上之后，只有这一段「判.配」为真才叫门二；判是 None 或配为 False（包括缺数那种
    抄成功）就只写引用、不叫。段起用切页锁上的那一段，不再拿刀序重算一个。
    同一段、同一摘要序号只叫一次：重试（没切成的下圈重来）不再重复记一行；`叫门二` 退 0
    才放键，退 2／没叫成就不放，允许下一圈同一段同一摘要序号再叫一次。
    """
    刀们 = sorted(新)
    if not 刀们:
        return False
    末端 = int(刀们[-1][0])
    刀刻们 = [int(x[0]) for x in 刀们]
    试过 = set()   # 这一趟里试过的键：门二没成也不在 45 秒里每 5 秒重叫，留给下一圈
    开 = time.time()
    while time.time() - 开 < 等:
        try:
            _, 摘要们, _ = 解(路径, 起偏移)
        except Exception:
            摘要们 = []
        有 = sorted((int(ms), seq) for ms, seq in 摘要们 if int(ms) >= 刀刻们[0])
        for ms, seq in 有:
            前刀 = [x for x in 刀刻们 if x <= ms]
            if not 前刀:
                continue
            刀 = 前刀[-1]          # 摘要属于它前面最近那把刀
            for 判, 段起 in _段条们(段起表.get(刀)):
                if 段起 is None:
                    continue
                段起 = int(段起)
                键 = (壳, 段起, int(seq))
                if 键 not in _已记引用:   # 重试：这一段这份引用的那一行已经记过
                    if not 写摘要引用(壳, 段起, 刀, seq):
                        continue
                    _已记引用.add(键)
                    记("摘要引用记下：壳 %s 段起 %s（刀 %s）摘要 seq %s"
                        % (壳, 时刻(段起)[11:], 时刻(刀)[11:], seq))
                # 引用写上之后才看判：只有「判.配」为真才叫门二；判 None／配 False
                # （包括缺数那种抄成功）只写引用、不叫。
                if not (判 or {}).get("配"):
                    continue
                if 键 in _已叫门二 or 键 in 试过:
                    continue
                试过.add(键)
                if _门二判过(段起, 壳, seq):
                    continue
                if 叫门二(壳, 段起):   # 退 0 才认；退 2／没叫成不放键，下一圈重试
                    _已叫门二.add(键)
        # 最后一把刀的摘要落了，才算这一批等到（它前面的刀不会比它晚落）。
        if any(ms >= 末端 for ms, seq in 有):
            return True
        time.sleep(5)
    记("这一刀的摘要等了 %d 秒还没落：这一趟不作数" % 等)
    return False


def 记轴表(壳, 压点):
    """人看的表：一天一个文件，一行一刀。同一刀不重复写。"""
    for ms, seq in 压点:
        天, 时 = 时刻(ms).split(" ")
        路径 = os.path.join(态目录, "压缩轴-%s.txt" % 天)
        已有 = ""
        if os.path.exists(路径):
            with open(路径, encoding="utf-8") as fh:
                已有 = fh.read()
        行 = "%s %s %s\n" % (时, 壳, seq)
        if 行 in 已有:
            continue
        with open(路径, "a", encoding="utf-8") as fh:
            if not 已有:
                fh.write("# 压缩轴 · %s · 一行一刀：时刻 壳 seq\n" % 天)
            fh.write(行)


def 解(路径, 起):
    """从起偏移解到文件尾：返回 (压点, 摘要们, 下一轮偏移)。

    下一轮偏移取「这一段里最后一个帧头」——尾巴万一是没写完的半帧，下一轮从帧头
    重解一整帧（几百字节），等它写完就好了。解不开只丢这一轮，不崩。

    摘要们（2026-12-10 00:50 加）：这一截里冒出来的 `compaction/summary`，[(毫秒, seq)]。
    刀只管切页，摘要只管「这一刀的摘要配的是哪一段」——门二靠它知道该拿哪一份摘要比。
    """
    try:
        大小 = os.path.getsize(路径)
    except OSError:
        return [], [], 起
    if 大小 <= 起:
        return [], [], 起
    下偏移 = 起
    with open(路径, "rb") as fh:
        fh.seek(起)
        基 = 起
        buf = b""
        while True:
            c = fh.read(块)
            if not c:
                break
            d = buf + c
            i = 0
            while True:
                j = d.find(魔术, i)
                if j < 0:
                    break
                下偏移 = 基 - len(buf) + j
                i = j + 1
            buf = d[-4:]
            基 += len(c)
    行们 = []
    with open(路径, "rb") as fh:
        fh.seek(起)
        rd = zstd.ZstdDecompressor().stream_reader(fh, read_across_frames=True)
        try:
            for 行 in io.TextIOWrapper(rd, encoding="utf-8", errors="replace"):
                行们.append(行)
        except Exception as e:
            记("解压中断（多半是尾巴半帧，下一轮再来）：%s" % e)
    压点 = []
    摘要们 = []
    for 行 in 行们:
        if '"compaction/start"' in 行:
            想要 = "compaction/start"
        elif '"compaction/summary"' in 行:
            想要 = "compaction/summary"
        else:
            continue
        try:
            对 = json.loads(行.strip())
        except Exception:
            continue
        if 对.get("type") != 想要:
            continue
        时 = 对.get("time")
        if not isinstance(时, (int, float)):
            continue
        if 想要 == "compaction/start":
            压点.append((int(时), 对.get("seq")))
        else:
            摘要们.append((int(时), 对.get("seq")))
    return 压点, 摘要们, 下偏移


def _天串们(起ms, 止ms):
    """起日到止日之间的每一天（含两头）。跨三天五天都列全，中间那天不许漏。"""
    起 = datetime.datetime.fromtimestamp(起ms / 1000, TZ).date()
    止 = datetime.datetime.fromtimestamp(止ms / 1000, TZ).date()
    出 = []
    天 = 起
    while 天 <= 止:
        出.append(天.strftime("%Y-%m-%d"))
        天 += datetime.timedelta(days=1)
    return 出


_段表缓存 = {}   # (函数名, 天) -> (成, 值／错)；一趟里同一天只问一次段表（2026-11-23 修性能）


def _清段表缓存():
    """清掉按天缓存的段表（补切一趟开头、每次真切页之前各清一次，跨趟不带旧表）。"""
    _段表缓存.clear()


def _段表快照失效():
    """段表把整个日志扫描结果按壳缓存（段表._扫过）；新刀落定后那份快照已旧——
    「以新刀闭合的段」在日志表里是 止=None 的未完段，不失效就永远切不出来
    （WB 2026-11-27 全审点名的常驻模式坑）。只在确认来了新刀之后调。"""
    try:
        if 跑 not in sys.path:
            sys.path.insert(0, 跑)
        from 共用.册 import 段表
        段表.快照失效()
        _清段表缓存()
    except Exception as e:
        记("段表快照作废没成（不拦后续）：%s: %s" % (type(e).__name__, e))


def _壳首起(壳, 刀ms):
    """这把刀是不是「壳首闭合的第一把刀」——是就回壳首毫秒（那一段的起），不是回 None。

    只认段表（WB 2026-11-27 定的改法，证伪了 Kimi 的「压迹自读日志第一行」——首行是
    session 头，壳首是第一条真动，段表.界们 的 源=="壳首" 才是壳首）：先取该壳的壳首界，
    再验段表里真有「起源==壳首、以这把刀闭合（±3 秒）」的段行——验不过就不认，
    免得探测器漏记了早先的刀时把壳首错配到后面的刀上。
    """
    try:
        if 跑 not in sys.path:
            sys.path.insert(0, 跑)
        from 共用.册 import 段表
        首 = None
        for 界 in 段表.界们(壳):
            if 界["源"] == "壳首":
                首 = 界["秒"]
                break
        if not 首 or 首 >= 刀ms:
            return None
        import datetime as _dt
        天 = _dt.datetime.fromtimestamp(首 / 1000, 段表.TZ).date()
        天止 = _dt.datetime.fromtimestamp(刀ms / 1000, 段表.TZ).date()
        while 天 <= 天止:
            天字 = 天.strftime("%Y-%m-%d")
            try:
                行们 = _问段表("日志表", 天字)
                行们 = [x for x in 行们 if str(x.get("壳") or "")[:8] == 壳[:8]]
            except Exception:
                行们 = []   # 段表读不出／硬闸：这一天先当没有，别让认领整条断掉
            for 行 in 行们:
                if (str(行.get("起源") or "") == "壳首"
                        and abs(int(行.get("止") or 0) - 刀ms) <= 3000):
                    return int(行.get("起") or 首)
            天 += _dt.timedelta(days=1)
        return None
    except Exception as e:
        记("壳首认领没成（不拦后续）：%s: %s" % (type(e).__name__, e))
        return None


def _问段表(函数名, 天):
    """按 (函数名, 天) 缓存 `段表.表(天)`／`段表.日志表(天)`：同一趟里同一天只问一次。

    段表每次调用都要全扫所有天目录（约 0.25 秒），补切 277 对刀原来一问一次、跑了
    74 秒；同一天的结果在一趟只读对账里不会变，所以按天收下。读不动时把这个异常
    原样抛出去（也缓存，整天不再重试），调用方的降级路（`_页在` 退回只看起点日、
    `_段们` 记「段表读不出」）跟没缓存时一模一样。
    """
    键 = (函数名, 天)
    if 键 not in _段表缓存:
        try:
            if 跑 not in sys.path:
                sys.path.insert(0, 跑)
            from 共用.册 import 段表
            _段表缓存[键] = (True, getattr(段表, 函数名)(天=天))
        except Exception as e:  # noqa: BLE001 —— 原样留给调用方走降级路
            _段表缓存[键] = (False, e)
    成, 值 = _段表缓存[键]
    if not 成:
        raise 值
    return 值


def _段们(壳, 起ms, 止ms):
    """段表（日志界）里这一壳落在（上一条刀, 这一条刀] 的段：([{起, 止, 天, 目录}, …], 问题们)。

    2026-11-23 三修（木木「一切从段表往外推」）：
      · 段界按「起日→止日」**逐天**问段表——跨三天五天，中间那天也得查；原来只查起止两天，
        11-21 16:46→11-23 04:19 那一段夹的 11-22 压根没查，于是切页以为那段不存在；
      · 段归哪天用段表给的 `天`（归属天），不拿起日；页就落在归属天那个天目录里；
      · 读不出／一行都没查到 → 记进「问题们」，调用方记欠账、**不许静默退回两刀切一整段**
        （那正是 16.46-04.15 那个截在 11-22 04:15:57 的坏页的来路）。

    只认已闭合的段：止为 None 的那一段还在长，提前切它下回就多一个同起秒的页（「同秒双页」
    那份账就是这么来的）。段表的壳给 8 位前缀或全 id 都认，按前 8 位对。
    段里的 `止` 取真末（这一段最后一次真的动过那一拍）；没有真末才退界止，页名跟 切一天 同一口径。
    """
    果, 问题们 = [], []
    try:
        if 跑 not in sys.path:
            sys.path.insert(0, 跑)
        from 共用.册 import 段表
    except Exception as e:
        问题们.append("段表装不上：%s: %s" % (type(e).__name__, e))
        return 果, 问题们
    for 天 in _天串们(起ms, 止ms):
        try:
            行们 = _问段表("日志表", 天)   # 按天缓存：一趟里这一天只问一次
        except Exception as e:
            问题们.append("段表读不出 %s：%s: %s" % (天, type(e).__name__, e))
            continue
        for 行 in 行们:
            会 = str(行.get("壳") or "")
            if 会[:8] != 壳[:8]:
                continue
            起 = int(行.get("起") or 0)
            界止 = 行.get("止")
            真末 = int(行.get("真末") or 0)
            if 真末 and 起 and 真末 >= 起:
                止 = 真末
            elif 界止 is not None:
                止 = int(界止)
            else:
                continue
            if not 起 or not 止:
                continue
            if 起 < 起ms - 1000 or 止 > 止ms + 1000:
                continue
            果.append({"起": 起, "止": 止, "天": str(行.get("天") or 天),
                       "目录": str(行.get("目录") or 行.get("段") or "")})
    果.sort(key=lambda d: (d["起"], d["止"]))
    if not 果 and not 问题们:
        问题们.append("段表里 %s → %s 这一段一行都没查到" % (时刻(起ms), 时刻(止ms)))
    return 果, 问题们


def 记欠账(壳, 起ms, 止ms, 问题们):
    """切页这里该有页、却没切成 → 记一条欠账，谁翻账都看得见（不静默）。

    落在 `.dsh-switchman\state\压迹\切页欠账.jsonl`，一行一条 JSON：记于／壳／起／止／问题。
    只追加，不改旧行；`补切` 会照这里重跑。
    2026-11-27 加：同一（壳,起,止）与末条相同就不追加——刀账不走之后下圈会重试，
    不挡的话重试会一分钟刷三条，账就成噪音了。
    """
    try:
        os.makedirs(态目录, exist_ok=True)
        路 = os.path.join(态目录, "切页欠账.jsonl")
        旧 = ""
        try:
            with open(路, encoding="utf-8") as fh:
                旧 = fh.read()
        except OSError:
            pass
        尾 = 旧.rstrip("\n").rsplit("\n", 1)[-1] if 旧.strip() else ""
        try:
            前 = json.loads(尾)
            if (前.get("壳") == 壳 and 前.get("起") == 时刻(起ms)
                    and 前.get("止") == 时刻(止ms)):
                return
        except Exception:
            pass
        条 = {"记于": 现在(), "壳": 壳, "起": 时刻(起ms), "止": 时刻(止ms),
              "问题": 问题们}
        with open(路, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(条, ensure_ascii=False) + "\n")
    except Exception as e:
        记("切页欠账写不进去：%s: %s" % (type(e).__name__, e))


def _页模块():
    """按登记表把 模块.切页 那扇门拿回来（切页／补切／页况都走这一处，别各拼一套）。"""
    if 跑 not in sys.path:
        sys.path.insert(0, 跑)
    import importlib
    return importlib.import_module("模块.切页")


def _写轴模块():
    """模块.写轴：补回填（抄页起止）走这一个口，别在外面另拼一套认行/抄写的路。"""
    if 跑 not in sys.path:
        sys.path.insert(0, 跑)
    import importlib
    return importlib.import_module("模块.写轴")


def 切页(壳, 起ms, 止ms):
    """把（上一条压缩轴, 这一条压缩轴] 之间该切的段逐段切三份页。切不动只记一行，绝不拦住探测。

    2026-11-20 19:35 改的（木木「把问题修复修复」）：段界不再拿「两刀之间」当一段，改问段表
    （日志界）。两刀之间夹着壳首（重启、换上下文）时那也是一条界，整段切就会把两段切进一个页，
    页名跟段名从此对不上。
    2026-11-23 三修（木木「一切从段表往外推」）：
      · 段表逐天问（见 `_段们`），跨天段的中间那天不再漏；
      · 交给切页的是**带日期的完整起止**（`YYYY-MM-DD HH:MM:SS`）＋段表给的归属天，
        页就落在归属天那个天目录里——原来只给钟点，止被解析成起日那天，跨天段的页落错天、
        末点差一天（16.46-04.15 那个坏页）；
      · 段表查不到／抛错 → **记欠账**（`记欠账`）、回 False，**不许静默退回两刀切一整段**。
    2026-11-29 改（木木「段表是页的孩子，拿它拦页出生是祖父悖论」）：上面第三条撤了。
    段表认不出不再当切页的前置闸——照切，退回按刀口切一整段，认不出的原因照旧记欠账，
    切完再让 `抄页起止` 去认（认得出就认，认不出再报）。理由：页先出生、段表才拿页去对，
    顺序反了就是拿结果拦原因；11-27 那两张页就是这么被拦死在门口的。

    2026-12-10：回的不再是 bool，是 {"成","段们","判","段起毫秒"}。段们 是这一段刀里切出的
    每一段各一条 [{"判","段起毫秒"}, …]；顶层的 判／段起毫秒 为兼容老调用方保留，取最后一
    条。判 是那一段的门一（判配对）结果（字典或 None），段起毫秒 是那一段的起（切一段 带回来
    的，不再拿刀序另算）。失败也把段们带出来：判为真、页没写成（码 6/7）那一种要单独看得见，
    不能夹在「成」里，压迹 照样能把门二叫上。判 为 None 时 段起毫秒 只是这一批的起，不拿来
    叫门二。
    """
    判, 段起毫秒 = None, int(起ms)
    回段们 = []          # 这一段刀里每切出一段各一条；顶层的 判／段起毫秒 取最后一条
    try:
        global 最近因
        最近因 = ""
        页 = _页模块()
        段们, 问题们 = _段们(壳, 起ms, 止ms)
        if 问题们 or not 段们:
            # 2026-11-29（木木）：段表认不出不许拦页出生，退回按刀口切一整段，
            # 认不出的原因照旧进欠账——账上看得见，页照样落地。
            因 = 问题们 or ["段表里这一段一行都没有"]
            记欠账(壳, 起ms, 止ms, ["段表没认出来，先按刀口切一整段"] + 因)
            记("段表没认出来（%s），按刀口切一整段：%s → %s"
               % ("；".join(因), 时刻(起ms), 时刻(止ms)))
            段们 = [{"起": int(起ms), "止": int(止ms), "天": 时刻(起ms)[:10], "目录": ""}]
        for 段 in 段们:
            天 = 段["天"]
            # 2026-12-05：段表给的止本来就是毫秒（真末），经 时刻() 转成字符串就只剩整秒，
            # 页尾那 0.977 秒里的最后一条会被 `t > cut_ms` 排掉（10 份页的页尾少一条就是这么来的）。
            # 所以把原始毫秒一起交下去；`止毫秒` 只管窗口上界，页名/页头照旧到秒。
            结果 = 页.切一段(天, 壳, 时刻(段["起"]), 时刻(段["止"]),
                              止毫秒=int(段["止"]))
            # 判／段起毫秒 从切一段 原样往上带（没有就是 None／段表这一段的起）。
            判 = 结果.get("判")
            段起毫秒 = int(结果.get("段起毫秒") or 段["起"])
            # 一把刀里切出几段就记几条：每段各自带自己的判和段起（等摘要并叫门二 逐段过）。
            回段们.append({"判": 判, "段起毫秒": 段起毫秒})
            # 2026-11-30（木木定的口径）：同一天、同一个壳、同一个起秒只许有一张页。
            # 切段 会回 同一秒＝"已有"/"要补页"；已有就是这一段已经有页，算成；
            # 要补页 是「有人先占了这一秒、这次止更长」——不硬盖、不另开目录，
            # 只记进现有的 切页欠账（补切／人照账走补页），并让 盯 按失败分档处理。
            同秒 = str(结果.get("同一秒") or "")
            if 同秒 == "已有":
                记("切页跳：%s %s–%s 这一秒已有页（起秒相同），没写任何东西"
                   % (天, 时刻(段["起"])[11:], 时刻(段["止"])[11:]))
                continue
            if 同秒 == "要补页":
                话 = (结果.get("问题") or ["这一秒有页、止不够长，要补页"])[0]
                记欠账(壳, 段["起"], 段["止"], ["要补页"] + [话])
                记("要补页：%s %s–%s %s" % (天, 时刻(段["起"])[11:],
                                          时刻(段["止"])[11:], 话))
                最近因 = 话
                return {"成": False, "段们": 回段们, "判": 判, "段起毫秒": 段起毫秒}
            报 = "、".join("%s %s 字" % (p.get("类", ""), p.get("字")) for p in 结果.get("页", []))
            记("切页成：%s %s–%s → %s" % (天, 时刻(段["起"])[11:], 时刻(段["止"])[11:],
                                       报 or 结果.get("问题") or "（没报页）"))
            # 页写成 ≠ 这一段落定：轴行回填失败（页在、轴上没这一行）也算欠——
            # WB 2026-11-27 实测反例「三份页写成＋抄页起止失败，仍记切页成」，堵在这里。
            坏 = [x for x in (结果.get("问题") or [])
                  if isinstance(x, str) and "轴行起止没抄" in x]
            if 坏:
                记欠账(壳, 段["起"], 段["止"], ["页已切、回填失败"] + 坏)
                记("回填欠账：%s %s–%s（页在、轴没接上，偏移不推进）"
                   % (天, 时刻(段["起"])[11:], 时刻(段["止"])[11:]))
                最近因 = "；".join(["页已切、回填失败"] + 坏)
                return {"成": False, "段们": 回段们, "判": 判, "段起毫秒": 段起毫秒}
        return {"成": True, "段们": 回段们, "判": 判, "段起毫秒": 段起毫秒}
    except Exception as e:
        最近因 = "%s: %s" % (type(e).__name__, e)
        记("切页没成（不拦后续）：%s" % 最近因)
        return {"成": False, "段们": 回段们, "判": 判, "段起毫秒": 段起毫秒}


def _分钟(hhmm):
    h, m = hhmm.split(".")
    return int(h) * 60 + int(m)


def _页况一天(天目, 前缀, 起m, 刀止):
    """在某个天目录里找「起分钟一样」的页，按**页头止**判：在／短／无（+页目录名）。

    2026-12-01：原来拿目录名里的止去比——补页不改目录名，补完目录名仍旧短，
    补切就会永远把它算「缺」、每趟重喊同一段。改成读页头：页头止才是页的真末。
    页头读不出才退回目录名（老页、坏页至少还认得出有没有）。
    """
    if not os.path.isdir(天目):
        return "无", ""
    try:
        名们 = os.listdir(天目)
    except OSError:
        return "无", ""
    try:
        页 = _页模块()
    except Exception:  # noqa: BLE001 —— 模块取不到就退回只看目录名（补切不许因此崩）
        页 = None
    候 = []
    for d in 名们:
        if not d.startswith(前缀 + "-"):
            continue
        路 = os.path.join(天目, d)
        if not os.path.isdir(路):
            continue
        止m = None
        try:
            头 = 页.读头(路)
        except Exception:  # noqa: BLE001 —— 读头本身不抛，这里只兜底
            头 = None
        if 头 and 头.get("止") is not None:
            止m = int(头["止"].hour) * 60 + int(头["止"].minute)
        if 止m is None:
            try:
                止m = _分钟(d.split("-", 1)[1])
            except (IndexError, ValueError):
                continue
        if 止m < 起m:
            止m += 1440
        if 起m <= 止m:
            候.append((止m, d))
    if not 候:
        return "无", ""
    止m, d = max(候)
    # 页要盖住整段：止点可以比刀止短一点（这段最后一拍在刀前），但要短得有限，
    # 不然一个只切了开头的小页会把整段算成「已有」。
    return ("在" if 止m >= 刀止 - 20 else "短"), d


def _页况(天, 起s, 止s):
    """这一段现在是什么状况：("在"/"短"/"无", 页在天目录名, 页目录名)。

    跨天页落**归属天**目录（22.02-07.00 的页在 11-21、16.46-04.19 的页在 11-22）：
    先问段表那一行的 天／归属天，几个目录都找；段表读不动就只看起点日（只读、不抛）。
    """
    前缀 = 起s[11:16].replace(":", ".")
    起m = _分钟(前缀)
    刀止 = _分钟(止s[11:16].replace(":", "."))
    if 刀止 < 起m:
        刀止 += 1440
    日们 = [天]
    try:
        行们 = _问段表("表", 天)   # 按天缓存：一趟里这一天只问一次（判据不变）
        for r in 行们 or []:
            if str(r.get("起字") or "")[11:16] != 起s[11:16]:
                continue
            for 格 in ("天", "归属天"):
                日 = str(r.get(格) or "")
                if 日 and 日 not in 日们:
                    日们.append(日)
    except Exception:  # noqa: BLE001 —— 段表读不动就退回只看起点日（不许抛）
        pass
    for 日 in 日们:
        况, 名 = _页况一天(os.path.join(os.path.dirname(内), "记忆", 日),
                           前缀, 起m, 刀止)
        if 况 != "无":
            return 况, 日, 名
    return "无", "", ""


def _页在(天, 起s, 止s):
    """这一段是不是已经有页了（旧问法，保留给老调用点）。"""
    return _页况(天, 起s, 止s)[0] == "在"


def _归属天(壳, 起ms, 止ms):
    """这一对刀之间那一段归哪天——用段表给了的 `天`（归属天），不拿起日。

    跨天段（如 11-24 18:24 → 11-25 12:24）归 11-25，起日却是 11-24；
    止段表读不出、或那一对刀正好跨着两段（没有唯一归属）时返回 None，
    调用方退回起日——退回是降级，不是静默改口径：报「缺」的那行照旧印出起日。
    """
    果, _问题们 = _段们(壳, 起ms, 止ms)
    if len(果) != 1:
        return None
    return 果[0].get("天") or None


def 补切(天=None, 只印=False):
    r"""对账式补齐：表里每一对相邻刀之间该有的页，缺了补切，页在就跳过。

    木木 2026-11-18 01:36 要的：跨零点那一段不许消失——对话页没有排异这一说。
    它今晚之所以漏，不是跨天，是探测器第一次见这个壳时只记表、不补旧账，
    正好把 23:17:34 和 00:33:30 两刀一起吞进历史。所以补齐按表对账，不按事件。

    2026-11-26 修：`天` 这个筛子原来拿**起日**比（`起s[:10]`），跨天段就被筛掉了——
    `补切 2026-11-25` 看不见 11-24 18:24→11-25 12:24 那一段。改成先问段表的归属天，
    段表读不出才退回起日。

    2026-12-01：页在、但页头止比刀止短一截 → 这一段的「同一秒旧页」缺尾巴，叫 `补页`
    （不是再切一遍，也不是记成缺）。判在／短／无看**页头止**，不看目录名——补页不改
    目录名，拿目录名判会永远短、每趟重喊同一段。
    """
    刀们 = []
    _清段表缓存()   # 一趟开头清一次：跨趟不带旧表（缓存注释里说的那个口子，原来没人调）
    for p in glob.glob(os.path.join(态目录, "壳-*.json")):
        壳 = os.path.basename(p)[2:-5]
        态 = 读态(壳)
        if not 态:
            continue
        for ms, seq in 态.get("压点") or []:
            刀们.append((ms, 壳))
    刀们.sort()
    缺 = 在 = 补 = 欠 = 0
    for ms, 壳 in 刀们:
        起s = 时刻(ms)
        前 = [x for x in 刀们 if x[1] == 壳 and x[0] < ms]
        if 前:
            上 = 前[-1][0]
        else:
            # 没有前刀：这一把可能是「壳首闭合的第一把刀」——向段表认领壳首段
            # （WB 2026-11-27：壳首段被两条自动路同时跳过的那个洞）。认领不着保持旧行为。
            上 = _壳首起(壳, ms)
            if 上 is None:
                continue
        上s = 时刻(上)
        if 天:
            归 = _归属天(壳, 上, ms)
            if 归 is not None:
                if 归 != 天:
                    continue
            elif 上s[:10] == 起s[:10]:
                if 天 != 起s[:10]:      # 同天段：段表没给，起日就是归宿
                    continue
            elif 天 not in _天串们(上, ms):
                continue                # 跨天段、段表还没闭合：它横跨的那几天都算它的
        段 = "%s-%s" % (上s[11:16].replace(":", "."), 起s[11:16].replace(":", "."))
        况, 页日, 页名 = _页况(上s[:10], 上s, 起s)
        if 况 == "在":
            在 += 1
            if 只印:
                print("在 %s %s" % (上s[:10], 段))
                continue
            # 2026-12-07（P2，今天 14:58 那段就卡在这儿）：页在 ≠ 轴上那一行已接上。
            # 「页已切、回填失败」原来没有重试路径——补切看见页在就跳过，那道欠账永远挂着，
            # 偏移也永远推不动。这里对「页在」的段再试一次回填：抄页起止 幂等（码 2＝本来就一致），
            # 只写轴行起止，页一个字节不动；失败才记欠账，不许把对账带崩。
            回天 = _归属天(壳, 上, ms) or (页日 or 上s[:10])
            try:
                回 = _写轴模块().抄页起止(回天, int(上), int(ms), 壳)
                回码 = 回.get("码")
                if 回码 == 0:
                    记("补回填成：%s %s" % (回天, 段))
                elif 回码 == 2:
                    pass            # 本来就一致：这一趟没什么可补的
                elif 回码 == 1:
                    # 门一没过＝轴上还没有这一段（草稿未落/认不到）。记一笔给下一个我看，
                    # 但**不算切页欠账**：补切的对账结论只该由「页缺/页短」决定，退码不许被回填改。
                    记("补回填等轴：%s %s 轴上还没有这一行（码 1），先记着" % (回天, 段))
                    记欠账(壳, 上, ms, ["页在、轴上还没这一行", 回.get("理由") or ""])
                else:
                    话 = "补回填没成：%s %s 码 %s %s" % (回天, 段, 回码, 回.get("理由") or "")
                    记(话)
                    记欠账(壳, 上, ms, ["页在、回填还没成"] + [话])
            except Exception as e:  # noqa: BLE001 —— 回填出岔子只记账，不许把对账带崩、也不许改退码
                记("补回填出岔子：%s %s %s: %s" % (回天, 段, type(e).__name__, e))
            continue
        if 况 == "短":
            # 页在、止不够长：这不是「缺页」，是同一秒旧页缺尾巴，叫补页。
            补 += 1
            页天 = 页日 or 上s[:10]
            print("补 %s %s（页止只到 %s，刀止 %s）"
                  % (页天, 段, 页名, 起s[11:16]))
            if not 只印:
                try:
                    果 = _页模块().补页(页天, 壳, 上s, 止=起s, 止毫秒=ms)
                except Exception as e:  # noqa: BLE001 —— 补页出岔子记欠账，不许把对账带崩
                    果 = {"补": "算不出",
                          "话": "补页出岔子：%s: %s" % (type(e).__name__, e)}
                if 果.get("补") in ("补了", "已经补过"):
                    记("补页成：%s %s %s" % (页天, 段, 果.get("话") or ""))
                else:
                    欠 += 1
                    话 = "补页没成：%s %s %s" % (页天, 段, 果.get("话") or "没给原因")
                    记(话)
                    print("  " + 话)
            _清段表缓存()   # 页头止变了，后面的对账不许拿旧表
            continue
        缺 += 1
        跨 = "（跨天，起 %s）" % 上s[:10] if 上s[:10] != 起s[:10] else ""
        print("缺 %s %s（%s–%s）%s" % (上s[:10], 段, 上s, 起s, 跨))
        if not 只印 and not 切页(壳, 上, ms)["成"]:
            欠 += 1
        _清段表缓存()   # 刚切出一页，天目录变了，后面的对账不许拿旧表
    print("对账：缺 %d 段、在 %d 段、补 %d 段%s"
          % (缺, 在, 补, "、切页欠账 %d 段（明细看 state\\压迹\\切页欠账.jsonl）" % 欠 if 欠 else ""))
    return 3 if 欠 else 0


def 新态(路径, 大):
    """第一次见到这个壳：今天还在写的就从头扫一遍补账（一个壳只扫一次），
    早就停笔的历史壳直接跳到文件尾、不补旧账——扫一遍 184MB 要一分多钟，不值。"""
    try:
        改 = os.path.getmtime(路径)
    except OSError:
        改 = 0
    今天动过 = datetime.datetime.fromtimestamp(改, TZ).strftime("%Y-%m-%d") == 今天()
    if 今天动过 and 大 > 0:
        压点, 摘要们, 偏移 = 解(路径, 0)
        # 老摘要只记账上「见过」，不倒回去补引用：那几段的页多半早切好了，
        # 现在补一笔引用就是给旧段重开一次门二——木木定的「不补做」。
        return ({"偏移": 偏移, "压点": 压点, "摘要": 摘要们, "上次大小": 大,
                 "跳过历史": False}, 压点)
    return {"偏移": 大, "压点": [], "摘要": [], "上次大小": 大, "跳过历史": True}, []


def 数(天=None, 壳=None):
    日志 = 列日志()
    if 壳:
        日志 = [x for x in 日志 if x[0] == 壳]
    if not 日志:
        记("会话目录里没找到壳日志：%s" % 会话根)
        return 1
    名, 路径, 大 = 日志[0]
    压点, _, _ = 解(路径, 0)
    出 = [(ms, seq) for ms, seq in 压点 if 天 is None or 时刻(ms).startswith(天)]
    标 = 天 or "整个文件"
    记("%s 里压缩轴 %d 条（壳 %s，%.1f MB）" % (标, len(出), 名, 大 / 1048576.0))
    for ms, seq in 出:
        print("  %s  seq %s" % (时刻(ms)[11:], seq))
    return 0


def _表首尾(天):
    """读某天表的第一刀和最后一刀（ms）；那天没表就 (None, None)。"""
    路径 = os.path.join(态目录, "压缩轴-%s.txt" % 天)
    if not os.path.exists(路径):
        return None, None
    首 = 尾 = None
    with open(路径, encoding="utf-8") as fh:
        for 行 in fh:
            吻 = 行.strip().split()
            if len(吻) < 2 or 吻[0].startswith("#"):
                continue
            try:
                t = datetime.datetime.strptime(天 + " " + 吻[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
            except ValueError:
                continue
            ms = int(round(t.timestamp() * 1000))
            if 首 is None:
                首 = ms
            尾 = ms
    return 首, 尾


def 轴(天=None):
    r"""印某天的刀。并且把前后两天的第一/最后一刀也印出来（木木 01:38 要的）：

    一段可以跨零点——这一天最后一刀到明天的第一刀之间还是一整段，
    只看一天的表会误判成「后面没有刀了」。所以两头都标一句，接得上就说接得上。
    """
    天 = 天 or 今天()
    路径 = os.path.join(态目录, "压缩轴-%s.txt" % 天)
    if not os.path.exists(路径):
        print("%s 还没有压缩轴表。先跑一遍 `压迹.py 盯 --一次`。" % 天)
        return 1
    日 = datetime.date.fromisoformat(天)
    前 = (日 - datetime.timedelta(days=1)).isoformat()
    后 = (日 + datetime.timedelta(days=1)).isoformat()
    _, 前尾 = _表首尾(前)
    后首, _ = _表首尾(后)
    if 前尾:
        print("# 上一天（%s）最后一刀 %s —— 这一天是从它之后接上来的" % (前, 时刻(前尾)))
    with open(路径, encoding="utf-8") as fh:
        print(fh.read().rstrip())
    if 后首:
        print("# 下一天（%s）第一刀 %s —— 这一天最后一刀到它之间是同一段，跨天不断" % (后, 时刻(后首)))
    return 0


def 账():
    os.makedirs(态目录, exist_ok=True)
    个 = sorted(glob.glob(os.path.join(态目录, "壳-*.json")))
    if not 个:
        print("还没有任何壳的账。")
        return 1
    有 = 0
    for p in 个:
        with open(p, encoding="utf-8") as fh:
            对 = json.load(fh)
        if 对.get("跳过历史") and not 对.get("压点"):
            continue
        有 += 1
        print("%s：偏移 %s，已认 %d 刀，上次大小 %s%s" % (
            os.path.basename(p)[2:-5], 对.get("偏移"), len(对.get("压点") or []),
            对.get("上次大小"), "，历史跳过" if 对.get("跳过历史") else ""))
    if not 有:
        print("只有历史壳的账（都标着跳过），没有在盯的。")
    return 0


def _失败一圈(态, 新, 因们=None):
    """一趟切页没成：给每把刀记一次失败，回（留着的刀, 要说的话们）。

    判据没变（失败账 <3 就留着重试、>=3 就放行交给欠账与补切），只把话分了两档：
      · 还没到 3：这一段回填没过（第 N 次），先记欠账，下一刀再补——有原因就把原因带上；
      · 到 3：三次没成，刀账照推，交给欠账与补切。
    话们 由调用方按顺序 记()；整批那句「偏移不推进」仍由调用方在还有 留 时说。
    """
    失败账 = 态.setdefault("压点失败", {})
    因们 = 因们 or {}
    留, 话们 = [], []
    for ms, seq in 新:
        次 = 失败账.get(str(ms), 0) + 1
        失败账[str(ms)] = 次
        if 次 >= 3:
            话们.append("切页对 %s：三次没成，刀账照推，交给欠账与补切" % 时刻(ms))
            continue
        因 = str(因们.get(ms) or "").strip()
        话们.append("切页对 %s：这一段回填没过（第 %d 次），先记欠账，下一刀再补%s"
                    % (时刻(ms), 次, ("：" + 因) if 因 else ""))
        留.append((ms, seq))
    return 留, 话们


def 盯(轮=20, 一次=False, 切=True, 补每隔=15):
    if not 一次 and not 单实例():
        return 0
    os.makedirs(态目录, exist_ok=True)
    见过 = {}
    到点 = 0
    记("盯上了（轮 %d 秒，切页%s，到点补切每 %d 圈）" % (轮, "开" if 切 else "关", 补每隔))
    while True:
        try:
            for 壳, 路径, 大 in 列日志():
                态 = 见过.get(壳) or 读态(壳)
                if 态 is None:
                    态, 初次 = 新态(路径, 大)
                    见过[壳] = 态
                    写态(壳, 态)
                    if 初次:
                        记轴表(壳, 初次)
                        记("接上壳 %s：已有压缩轴 %d 条%s" % (
                            壳, len(初次), "（历史壳，不补旧账）" if 态["跳过历史"] else ""))
                    continue
                见过[壳] = 态
                if 大 == 态["上次大小"]:
                    continue
                if 大 < 态["偏移"]:  # 文件被换掉/截断
                    态["偏移"] = 0
                    态["压点"] = []
                起偏移 = 态["偏移"]
                压点, 摘要们, 形态 = 解(路径, 起偏移)
                段起表 = {}
                # 2026-12-10（G 定的）：引用只由 等摘要并叫门二 那一处写，段起只用锁上的那一段。
                # 原来这里还有一处 记新摘要(壳, 态, 摘要们, 压点) 按刀序写引用，已删；函数本体留着。
                已认 = {(ms, seq) for ms, seq in 态["压点"]}
                新 = [(ms, seq) for ms, seq in 压点 if (ms, seq) not in 已认]
                if 新:
                    态["压点"].extend(新)
                    记轴表(壳, 新)
                    for ms, seq in 新:
                        记("压缩轴多一条：%s 壳 %s seq %s" % (时刻(ms), 壳, seq))
                    # 新刀落定后段表的按壳快照已旧，先作废再问段表——
                    # 不然「以新刀闭合的段」在日志表里是 止=None 的未完段，永远切不出来。
                    _段表快照失效()
                    切成 = True
                    因们 = {}
                    if 切:
                        全体 = sorted(态["压点"])
                        for ms, seq in 新:
                            前 = [x for x in 全体 if x[0] < ms]
                            if 前:
                                上 = 前[-1][0]
                            else:
                                # 没有前刀：向段表认领「壳首闭合的第一把刀」（WB 2026-11-27）
                                上 = _壳首起(壳, ms)
                                if 上 is None:
                                    记("这条前面没有上一条压缩轴、段表也没有壳首段，先不切（等下一次）")
                                    continue
                            果 = 切页(壳, 上, ms)
                            if not 果["成"]:
                                切成 = False
                                因们[ms] = 最近因
                            # 判／段起无论成没成都往上带：判为真、页没写成（码 6/7）那一种
                            # 也要能把门二叫上；同一段同一摘要只叫一次，重试不重复记一行。
                            # 一把刀里切出几段就存几条（切页 的 段们），等摘要并叫门二 逐段过。
                            条们 = 果.get("段们") or [{"判": 果.get("判"),
                                                        "段起毫秒": 果.get("段起毫秒")}]
                            段起表[ms] = [{"判": x.get("判"), "段起": x.get("段起毫秒")}
                                          for x in 条们]
                    if not 切成:
                        # 刀账不走（WB 2026-11-27 定的规矩：段不落表，刀账不走）——
                        # 有刀没切成，偏移不推进、这几把刀从已认里退回去，下一圈同一截
                        # 尾巴重新认刀重试；欠账已由 切页 记下，重试不重复记。
                        # 攻击卷 7（2026-11-27）抓到的活锁：永远切不成的刀会让这一壳
                        # 原地打转、每圈重读越来越长的尾巴。所以给三圈上限：到圈的刀
                        # 留在已认、偏移照推，欠账在账上，交给 补切／人工按账来。
                        # 分档话先由 _失败一圈 说，整批那句「偏移不推进」只在还有 留 的时候跟在后面。
                        留, 话们 = _失败一圈(态, 新, 因们)
                        for 话 in 话们:
                            记(话)
                        for ms, seq in 留:
                            try:
                                态["压点"].remove((ms, seq))
                            except ValueError:
                                pass
                        if 留:
                            记("切页有没成的：偏移不推进（刀账不走），下圈重试")
                            写态(壳, 态)
                            # 判真、页没写成（码 6/7）那一种也把门二叫上：引用照写、
                            # 门二照叫；重试时同一段同一摘要不再叫第二次（见 _已记引用）。
                            if 切 and 新 and 段起表:
                                try:
                                    等摘要并叫门二(壳, 路径, 起偏移, 新, 段起表)
                                except Exception:
                                    记("等摘要/叫门二出岔子（不挡切页）：%s"
                                      % traceback.format_exc(limit=1))
                            if 一次:
                                break   # 一趟模式别在这儿 continue 空转（没 sleep 也没出口），跳到收尾
                            continue
                    else:
                        for ms, seq in 新:
                            态.setdefault("压点失败", {}).pop(str(ms), None)
                态["偏移"] = 形态
                态["上次大小"] = 大
                写态(壳, 态)
                if 切 and 新 and 段起表:
                    # 先落态再等：等的时候这段账已经在盘上，被杀掉也不会重切一遍。
                    try:
                        等摘要并叫门二(壳, 路径, 起偏移, 新, 段起表)
                    except Exception:
                        记("等摘要/叫门二出岔子（不挡切页）：%s" % traceback.format_exc(limit=1))
        except Exception:
            记("盯的一轮出岔子（不退出，下一轮再来）：%s" % traceback.format_exc(limit=2))
        到点 += 1
        if 切 and (到点 == 1 or 到点 % 补每隔 == 0):
            # 2026-11-29（木木）：刀账不走不能靠「下一圈」——文件不再长的时候，
            # 没切成的刀就永远等不到下一次。所以挂在到点这一趟：每 补每隔 圈
            # 对今天、昨天各对一次账（补切 只认刀对刀，页在就跳过，重跑不重复切）。
            try:
                for 天s in (今天(), (datetime.datetime.now(TZ) - datetime.timedelta(days=1))
                            .strftime("%Y-%m-%d")):
                    流 = io.StringIO()
                    with contextlib.redirect_stdout(流):
                        补切(天s)
                    行们 = [x for x in 流.getvalue().splitlines() if x.strip()]
                    if 行们 and not 行们[-1].startswith("对账：缺 0 段"):
                        记("到点补切 %s：%s" % (天s, 行们[-1]))
            except Exception:
                记("到点补切出岔子（不退出，下趟再来）：%s" % traceback.format_exc(limit=2))
        if 一次:
            return 0
        time.sleep(轮)


if __name__ == "__main__":
    参数 = sys.argv[1:]
    if not 参数:
        print(__doc__)
        sys.exit(2)
    令 = 参数[0]
    天 = 壳 = None
    一次 = "--一次" in 参数
    不切 = "--不切" in 参数
    for a in 参数[1:]:
        if a.startswith("--"):
            continue
        if a[:4].isdigit():
            天 = a
        else:
            壳 = a
    if 令 == "数":
        sys.exit(数(天, 壳))
    if 令 == "轴":
        sys.exit(轴(天))
    if 令 == "账":
        sys.exit(账())
    if 令 == "盯":
        sys.exit(盯(一次=一次, 切=not 不切))
    if 令 == "补切":
        sys.exit(补切(天, 只印=不切))
    print("不认得「%s」，只会：数 / 轴 / 账 / 盯 / 补切" % 令)
    sys.exit(2)
