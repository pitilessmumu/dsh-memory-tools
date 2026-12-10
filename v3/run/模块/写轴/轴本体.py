# -*- coding: utf-8 -*-
# DECISION: 同一段轴只占一行，按「起点时间＋会话号」认领覆盖，绝不追加 | when: 2026-11-05 | cause: 木木 11-05 定的口径——覆盖更新而不是追加；落轴重跑一次多一行，同一段就再也对不上
# DECISION: 失败一律 fail-open：打印 AXIS-FAIL 并退 0，绝不挡住压缩 | when: 2026-11-05 | cause: 落轴只是压缩链里的一步，轴上没写成功也得让压缩先过去，欠账留给下一个模型补
# DECISION: 落正本只走 共用.调("写正本")，本文件自己不许 open 正本 | when: 2026-11-15 | cause: 门房（壳）→四格（领证发号）→位置（验金字塔＋段号查重）→数量 四关只有一扇门在判，自己写就绕开了它们
"""轴：压缩链里固定的一步（收拾草图 / 判齐 / 铺盘 / 欠账）。

口径（木木 2026-11-05 定）：
  · 每轮写现场顺手补轴 = 画草图，模型写进契约文件
        .dsh-switchman/axis-work/segments/<日期>.md
  · 压缩那一刻插件「收拾草图」：机械清洗（占位/临时/猜的记号）→ 补齐时间与用量 →
    只剩「聊了什么 / 停在哪」这种要判断的，才叫醒模型补
  · 叫醒之后先看整体：跟模型记得的这一段对一眼，歪了允许整行重写；上下文不对就写
    「判断不了」，不许装作看清（宁可不交，也不交歪的）
  · 同一段轴只占一行，按「起点时间 + 会话号」认领，覆盖更新，绝不追加
  · 例外（2026-11-06 加）：那一段结过账、人又回来了 → 旧行一个字不动，另开一行
    只指向它（判据在 current_start 的 ledger 参数，结账记录在 .dsh-switchman/state/轴结账.json）
  · 段头不许虚长（木木 2026-11-12 00:50 定）：止点取这一段范围内的末拍，不取现在 / 压缩时刻。
    原先还按「相邻两拍隔超过一小时就断段、空档不归任何一段」切行——**2026-11-18 02:57 木木废掉**：
    段就是两次压缩之间，人睡了也在这一段里，空档在段里标「休息」，不切段。
    上轴之前仍拿钟索引核「起点 = 头一拍、止点 = 末拍」，对不上退 1，绝不把虚的段头写进正本
  · 叫醒前先查齐：有止时间 + 有停在哪 = 齐了，一行都不许动
  · 机械内容绝不顶上去：叫醒也没成功，只留 AXIS-MISSING 记号 + 一条「欠账」，写给下一个模型

子命令（context-watch.js 依次调）：
  sanitize  清洗 + 补齐（毫秒级，纯文本）
  check     判齐：0=齐 / 1=不齐（可叫醒）/ 2=判断不了（欠账，别再等）
  land      铺进 记忆/轴/<日期>.md 与 记忆/轴.md（按 key 覆盖，不追加；保留欠账区）
  debt      写/更新一条「欠账」，给下一个模型看
  mark-missing 写 AXIS-MISSING 记号（给机器看，与欠账并存）

失败一律 fail-open：打印 AXIS-FAIL 并以 0 退出，绝不挡住压缩。
"""

import datetime
import json
import os
import re
import subprocess  # 不是用来起进程的：测试要把它整件换成「一碰就炸」的假件，证明本文件一个子进程都不起
import sys

import 共用 as _共用  # 2026-11-14：落盘前过金字塔门、落盘后重算段数声明，都从共用库按名字取
from 共用.册 import 空壳册 as _空壳  # 规则20/22：被空壳排除册判成「不进主轴」的页，往正本一个字都不落
from 共用.册 import 门房 as _门房册  # 2026-11-14 夜：轴最外面那扇门（册放判据，这里只请它判一次）
# 2026-12-07：双圆重合度只有一把尺，本体在 共用\册\轴页.py（门二五格判配对也在那儿）。
from 共用.册.轴页 import 双圆两头差, 双圆交集, 双圆重合度, 重合度_绿, 重合度_黄, 轴行起止秒  # noqa: E402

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

# 2026-11-12 21:28：这一份搬进了 v3 工地（原来住在 .dsh-switchman\run\axis-at-compact.py）。
# 2026-11-14 02:17：四件老邻居（轴模块 / 箱 / 轴申请 / 改动清单）也搬进来了，就住本模块的
# `内部\`，跟这一间同进同退。V2 那边原件照旧躺着不动（木木 02:06：落轴链在 V3 长齐之前
# 原件一件别动），但这间用的是自己这份。
# 2026-11-14 02:23：钟索引（原 线上\run\clock-index.py）也搬进来了，改名「钟索引.py」住
# 同一个 `内部\`——册里那件「钟」是现在几点，这件是对话拍子的索引，两样不再共用一个名字。
# 到这里，写轴这条链一个字节都不问 V2 那条线上路径了。
# 装载照旧按文件路径（见下面 _按路径装），不往 sys.path 插任何东西——
# 木木 2026-11-14 01:01：入口以外 insert 一律 0 处。
_依赖目录 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "内部")


def _按路径装(名, 文件名, 目录=None):
    """按文件路径装本模块 `内部\` 里的邻居（轴模块／箱／轴申请／改动清单／钟索引）；不碰 sys.path。

    装完顺手把这一趟的说话缓冲区塞给它（`说` 见文件头那段）：邻居说的话也进同一个口，
    不另开一扇门。装的那会儿还没有缓冲区（import 期）就先给 None，跑起来由 接话() 补。
    """
    import importlib.util
    path = os.path.join(_依赖目录 if 目录 is None else 目录, 文件名)
    spec = importlib.util.spec_from_file_location(名, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._说口 = _说口
    return mod


def 接话():
    """把本趟的缓冲区补塞给 import 期就装好的邻居（那会儿 _说口 还是 None）。"""
    for 邻居 in (_轴模块, _箱):
        if 邻居 is not None:
            邻居._说口 = _说口

# 一行轴：- 20:29-21:57:13 [aef2fa70] 做了什么：…｜聊了什么：…｜停在哪：…
# 起、止两头都允许带可选日期前缀：跨天那一段写成 `- 2026-11-06 23:20-2026-11-07 00:15 [sid] …`，
# 老正则第一个 token 就死了 → 整条链读不到它 → 起点回落成 00:00 → 闸与切页跟着记成 0000。
# （2026-11-07 02:25 加；止只取 00:15，跨零点由 row_span 折算 +86400。）
RE_LINE = re.compile(
    # 2026-11-12 05:47：行首允许带一个段号（木木定的「身份证」，A、B、C…，一天从 A 起）。
    # 号只管认段，不参与时间；没有号的老行照旧认。捕获组顺序不变，号写成不捕获组，
    # 免得下游 group(1..4) 全错位。
    r"^- (?:[A-Za-z]{1,2}[ \t]+)?(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}:\d{2})(?::\d{2})?-"
    r"(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}:\d{2}(?::\d{2})?|\?\?)\s+\[([0-9a-z]{8})\](.*)$"
)
# 起点原文（可能带秒）：新格式「接着上一段」那一行的起点是旧止，带秒
RE_START = re.compile(r"^- (?:[A-Za-z]{1,2}[ \t]+)?(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}:\d{2}(?::\d{2})?)-")
# 欠账那条：（日期）（起-止）[会话号]。2026-11-11 05:05 修：原来「起」后面写的是空格、
# 「止」前面没写连字符，而 build_debt 写出来的是 `01:15:51-01:19:59`（连字符连着），
# 于是一条真行都 match 不上 —— upsert_debt 每次都当它不存在、再追加一条新的，
# 补过的 [x] 也永远认不回来。今天正本里就攒出两条同起点的假债。
RE_DEBT = re.compile(r"^- \[[ x]\] (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}(?::\d{2})?)-(\d{2}:\d{2}(?::\d{2})?|\?\?) \[([0-9a-z]{8})\]")

_写轴包缓存 = None


def _写轴包():
    """写轴包的懒加载件：旁行的判据只在 写轴.__init__ 一处（避免这里再抄一份正则）。"""
    global _写轴包缓存
    if _写轴包缓存 is None:
        from 模块 import 写轴 as _包
        _写轴包缓存 = _包
    return _写轴包缓存


def _是旁行(行):
    """这一行是不是跨天段的旁注（按天子类／虚行）：land 重拼时必须原样带回。"""
    try:
        return bool(_写轴包()._是旁行(行))
    except Exception:  # noqa: BLE001 —— 判不准就当普通行，不拿它去动正本
        return False

# 草稿记号：机械清洗要擦掉的辅助线（「判断不了」不在里面——那是结论，不是噪声）
DRAFT_MARKS = (
    "（草图）", "(草图)", "（待补）", "(待补)", "（猜）", "(猜)",
    "（占位）", "(占位)", "（临时）", "(临时)", "（未核实）", "(未核实)", "TBD",
)
# 2026-11-07 02:39 删掉 "??"：正文里出现 `x.note ?? x.why` 这种写法（不是我编的，是今晚
# 真写进 why 的那句），`??` 被当成草稿记号 → is_draft() 恒真 → 这一行永远「没收尾」，
# 于是 current_start 一直认回旧键、段落不再长新行，最后 clean() 擦掉 `??` 再隔 12 分钟，
# 就造出 `HH:MM-??` 孤儿行（账本 4 / 正本 3）。「止写成 ??」这件事 is_draft/banked_ok 另有判断，删了不漏。

FIELD_DID = "做了什么："
FIELD_CHAT = "聊了什么："
FIELD_STOP = "停在哪："
FIELD_STATE = "状态："
STATE_UNDECIDABLE = "判断不了"
# 无对话段（2026-11-07 木木定）：起止与会话号齐全、正文里没有三栏（含明写「这段时间没有对话」一类），
# 一律算写完的正文——不是草稿、不是占位、不要求补三栏。判据与 doctor.py 的 RE_NO_DIALOG 同一条
# 正则，写死；`??` 止不算（那还是没收尾），AXIS-MISSING 是程序记号不算正文，带 `用量：`/`缘由：`
# 的也不算（记了用量说明那段有对话，缺的是正文，不是空段）。
_NO_FIELD = r"(?:(?!(?:%s)).)*" % "|".join(re.escape(f) for f in (FIELD_DID, FIELD_CHAT, FIELD_STOP))
# 2026-11-12 05:50 加：段号（行首可选字母号，不捕获）。带号的行也要照样认成无对话段。
RE_NO_DIALOG = re.compile(
    r"^- (?:[A-Za-z]{1,2}[ \t]+)?(?:(?:\d{4}-\d{2}-\d{2})\s+)?\d{2}:\d{2}(?::\d{2})?-"
    r"(?:(?:\d{4}-\d{2}-\d{2})\s+)?\d{2}:\d{2}(?::\d{2})?\s+\[[0-9a-z]{8}\]"
    r"(?!.*AXIS-MISSING)(?!.*用量：)(?!.*缘由：)" + _NO_FIELD + r"$"
)
NO_DIALOG_CONTENT = "\x00无对话段"
MARK_MISSING = "AXIS-MISSING 这一段没落进正本（程序只知道草稿没定稿，不判断模型写没写）"
DEBT_HEAD = "## 欠账（下一个我：先看这里）"

# 拒绝编码表（2026-11-07 定；doctor.py 的「拒绝 N 次缺 code+why+hint」判的就是这张表）。
# 每一次拒绝都往 state\journal.jsonl 落一行 item=block，code/why/hint 三样缺一即红：
#   4 = 覆盖：起点落在本页已占的那一段里（qualify 现有）
#   5 = 回老壳：本页前后都有地（2026-11-16 19:33 批号后 qualify 不再发这个码，改判补轴；
#       码留着给老日志和 reject.py 翻话，别复用）
#   6 = no-segment：land 按起点认不到段行
#   7 = verify-failed：land 写完回读对不上
#   8 = 算不出起点：不许回落成 00:00（返回值仍是 4，账上单列）
#   9 = 已结账且正文不同：先拆行，绝不覆盖
#  12 = 没有批号：我发起的补轴/改轴，木木没批过就不许落正本（2026-11-09 02:47 定；
#       10、11 是切页那边的码，不抢。程序发起的自动落轴不看这一格）
REFUSE_COVER = 4
REFUSE_OLD_SHELL = 5
REFUSE_NO_SEGMENT = 6
REFUSE_VERIFY = 7
REFUSE_NO_START = 8
REFUSE_SETTLED = 9
REFUSE_NO_APPROVAL = 12
REFUSE_CHAT_LONG = 13
# 14 = 空桩：这一行只有时间、没有三栏正文（2026-11-12 07:08 加）。以前这种行照样落进正本、
#      再占住箱子的轴格，看着像写完了，事后要拿批号回来补——桩不是正文，不许顶位置。
REFUSE_EMPTY = 14
# 16 = land 开了 `--弹窗` 而人没批（拒绝或没人点）。13 后面这几格留给轴行两栏的空话、
# 同段撞车那两条规矩（2026-11-10 起木木要回原文再定判据，判据落定前不抢号）。
REFUSE_POPUP = 16
# 17 = 段头跟钟索引对不上（2026-11-12 00:53 那道闸）：落正本之前拿钟核「起点 = 头一拍、
# 止点 = 末拍」，对不上就退 1，宁可这一趟不落，也不把虚的段头写进正本。
REFUSE_CLOCK_MISMATCH = 17
# 18 = 金字塔门（木木 2026-11-12 02:06 定的那道）：落盘前过「改止会不会顶穿下一行、
# 起点会不会插进上一行」——「拉长尾巴可以，但顶住后面的就不能再拉；往上抬一行，下面必须空着」。
# 判据只在 内部\轴门.py 一处（验金字塔），别处不许再抄一把尺子。2026-11-14 从下架目录搬回接上。
# （码 18 被轴戳的「退码旧戳」占着，金字塔门退到 19，不抢。）
REFUSE_PYRAMID = 19
# 20 = 箱子闸（2026-11-15 08:17 改回真闸）。箱子的本意就是闸（木木 2026-11-12 06:28：
# 「见重先判……判不准就停下来把两边摆出来看，绝不硬写」）。以前落箱只打一句话、正本照落，
# 等于「撞一下就放你走」——2026-11-15 08:14 木木当场点出这条，改回：箱里那一格放不进去，
# 或者已经有一份**不一样**的，就停在这里，正本一个字都不落。
REFUSE_BOX = 20

# 「聊了什么」这一栏的上限（2026-11-09 03:40 木木定死）：轴是账，不是流水账；
# 细节归 记忆\现场.md，这一栏只放结论和决定。超了 land 直接拒，码 13。
CHAT_MAX = 360

# 钟索引断段阈值（秒）：段内相邻两拍隔得比这还远，就算中间断过，这一段到此为止。
# 木木 2026-11-12 00:50 定：有间断的不算长段；00:53 授权程序自己断。
断段秒 = 60 * 60


def _apply_mod():
    """轴申请闸。单独一个文件、按路径加载：不让写轴这条链多背一个 import 依赖。"""
    return _按路径装("轴申请", "轴申请.py")


def _axis_mod():
    """轴的读入口模块（`轴模块.py`）：视图怎么刷、印怎么打都归它，这里不另写一套。"""
    return _按路径装("轴模块", "轴模块.py")


def _箱模块():
    """箱（`箱.py`）：落轴前把这一行记进箱；读不到也不许挡住落轴。"""
    return _按路径装("箱", "箱.py")


try:  # 2026-11-09 05:16：留底那一套在 轴模块 里，正本落盘前要它记一条改前底稿
    _轴模块 = _axis_mod()
    _轴模块读不到 = ""
except Exception as _e:  # noqa: BLE001 —— 读不到就退化成直接写，但必须喊一声，不许装作留了
    _轴模块 = None
    _轴模块读不到 = "轴模块读不到（正本不会留改前底稿）：%s" % _e
try:  # 2026-11-12 06:39：箱子（甲：落轴前先把这一行记进箱）；读不到也不许挡住落轴
    _箱 = _箱模块()
    _箱读不到 = ""
except Exception as _e:  # noqa: BLE001
    _箱 = None
    _箱读不到 = "箱模块读不到（落轴不会进箱子）：%s" % _e


def flush_views(cwd):
    """正本写完，把工作区那份只读视图刷一遍（视图是生成物，不是正本）。

    刷不上不算落轴失败——正本已经是对的，但这里必须喊出声（stderr）并留一条丧：
    2026-11-15 抓到它静默吞过一次，视图在 11-14 09:04 冻了整整一天没人发现。
    丧写进 `.dsh-switchman\\axis\\视图-失败.log`，探测仪的视图账会读到。"""
    try:
        m = _axis_mod()
        刷的 = m.刷视图(cwd, "AX-LAND-001")
        差 = m.视图差异(cwd)
        if 差:
            _记视图丧(cwd, "刷完仍对不上：%s" % "；".join(差[:5]))
        return 刷的
    except Exception as e:  # noqa: BLE001 —— 视图是附带的，别让它把落轴带崩
        _记视图丧(cwd, "刷视图炸了：%s" % e)
        说("VIEW flush-failed（正本已写，视图没刷上：%s）" % e)
        return None


def _记视图丧(cwd, 为什么):
    """视图没刷上留一条丧（一行一条）。写不动就算了，别把落轴带崩。"""
    try:
        import io
        import time
        目 = os.path.join(os.fspath(cwd), ".dsh-switchman", "axis")
        os.makedirs(目, exist_ok=True)
        with io.open(os.path.join(目, "视图-失败.log"), "a",
                     encoding="utf-8", newline="\n") as f:
            f.write("%s\t%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), 为什么))
    except Exception:  # noqa: BLE001
        pass


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            # 别人（PowerShell 等）写过的文件可能带 BOM，第一行会匹配不中
            return f.read().lstrip("\ufeff")
    except (FileNotFoundError, OSError):
        return ""


def write_text(path, text, 批号="", 谁=""):
    """写文件。正本、印、声明表、批号单这四类先留底再落盘（走 轴模块._原子写）。

    别的路径（工作件 segments、结账记录、视图）照旧直接写：视图刷得极频繁，逐笔留底会炸。
    2026-11-09 05:16：以前这里一律直接 open，land 落正本根本不经过 `_原子写`，
    等于「改前留底」只在纸上有、正本这一格是空的；WB 那张纸上「land 也走它」是错的。
    2026-11-09 05:2x：`谁` 以前默认写死成 `axis-at-compact.py:land`，可写欠账区
    （write_debt_block）也走这里，欠账那笔会被记成 land 干的。现在默认空串，交给
    `轴模块._原子写` 用 `_调用方()` 自己认；land 那两处、写欠账那处各自显式传。
    """
    if _轴模块 is not None:
        根 = _轴模块._项目根(path)
        if 根 and _轴模块._要留底(根, path):
            return _轴模块._原子写(path, text, 批号=批号, 谁=谁)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def paths(cwd, day):
    # 正本搬进仓外（2026-11-09 03:35 木木点头）：`.dsh-switchman/axis/正本/`。
    # 工作区那份 `记忆\轴*` 是刷出来的只读视图，直接写它等于白写（下次 land 一刷就盖回去），
    # 所以这里只往正本写，写完整篇刷一遍视图（flush_views）。
    return {
        "seg": os.path.join(cwd, ".dsh-switchman", "axis-work", "segments", day + ".md"),
        "day": os.path.join(cwd, ".dsh-switchman", "axis", "正本", "轴", day + ".md"),
        "main": os.path.join(cwd, ".dsh-switchman", "axis", "正本", "轴.md"),
        "ledger": os.path.join(cwd, ".dsh-switchman", "state", "轴结账.json"),
    }


def read_ledger(cwd):
    """结账记录：{"<day>|<sid8>": {"start": "HH:MM", "end": "HH:MM:SS"}}。

    读不到、坏了，一律当空的——轴不能因为它挡压缩。"""
    text = read_text(paths(cwd, "")["ledger"])
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_ledger(cwd, day, sid, start, end):
    """落盘成功才记账：这一段（day|sid）已经结过账，止是 end。"""
    if not start or not end or end == "??":
        return
    data = read_ledger(cwd)
    data["%s|%s" % (day, sid)] = {"start": start, "end": end}
    write_text(paths(cwd, "")["ledger"], json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def sid8(session):
    s = (session or "").replace("session-", "")
    return (s[:8] or "unknown").lower()


def now_hms():
    return datetime.datetime.now().strftime("%H:%M:%S")


# ---------------------------------------------------------------- 段号（2026-11-12 05:50 加：段号）
# 木木定：每段发一个字母号，一天从 A 起，钉在段开头（`- A 04:16:05-05:11:39 [sid] …`），
# 以后认段优先认号，不靠「起点 + 会话号」那把旧键；没有号的老行照旧工作。
_RE_LABEL = re.compile(r"^- ([A-Za-z]{1,2})[ \t]+")


def read_label(line):
    """读号：取行首那个字母号，没有就返回空串（2026-11-12 05:50 加：段号）。

    宽容：大小写都认；认不出就返回空串，由调用方退回「起点 + 会话号」，绝不因为号拒写。"""
    m = _RE_LABEL.match(line or "")
    return m.group(1) if m else ""


def _label_num(text):
    """段号 → 序号：A=1、Z=26、AA=27（只用来比大小，取当天最大号）。"""
    n = 0
    for ch in (text or "").upper():
        if "A" <= ch <= "Z":
            n = n * 26 + ord(ch) - 64
    return n


def _label_text(num):
    """序号 → 段号：1=A、26=Z、27=AA。"""
    out = ""
    while num > 0:
        num, r = divmod(num - 1, 26)
        out = chr(65 + r) + out
    return out


def issue_label(lines):
    """发号：给当天发下一个号（2026-11-12 05:50 加：段号）。

    取这一天已出现过的**最大号 +1**（A、B、C…，超过 26 个接 AA、AB）。号按天唯一
    （同一天同一会话内当然也唯一）；别的会话、别的程序写下的号一样算用过。
    传进来的 lines 要把工作件和正本都带上：清过工作件时，正本里用掉的号不能再发一遍。
    号跳号、缺号、乱序都只算「用过」，不重排、不补写别人已有的行，**也不回头填别人
    空出来的号**（2026-11-19 木木定：原来取最小未用号会去补洞，一补就撞）。补过的号
    必然不连续（新段接在最大号后面），max+1 只往未开垦处走。
    发号只有这一个实现：写轴的 `_发号` 转手到这里，不另抄一份进位。
    """
    used = []
    for line in lines or []:
        lab = read_label(line)
        if lab:
            used.append(_label_num(lab))
    return _label_text(max(used) + 1 if used else 1)


_领锁 = None
_在领 = {}


def _起秒字(起):
    """起（"HH:MM" 或 "HH:MM:SS"）-> 当天第几秒；认不出回 None（不认识就不排）。"""
    m = __import__("re").match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", str(起 or "").strip())
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3) or 0)


def _排或老(lines, 天, 壳, 起, 起日=None):
    """能排就排（2026-11-28 木木：排号是发号唯一的门）；天／壳／起 给不全才退老算法。

    给不全的场合是真的没有身份可排——比如给一条老行补号、或者调用方拿不到天。
    """
    秒 = _起秒字(起)
    if 天 and 壳 and 秒 is not None:
        try:
            return 排号(lines, 天, 壳, 秒, 起日 or 天)
        except Exception:  # noqa: BLE001 —— 排队口自己还有兜底；真抛了退老算法
            pass
    return issue_label(lines)


def _内存排号(lines, 天, 壳, 起秒, 起日=None, 等秒=0.02):
    """进程内排队（木木 2026-11-27 21:48 定）：模块自己记着现在有几个人在领。

    「你在它内置一个集合，当前调用的人数是几；没有人就是 1，来一个加一个」——原话。

    三步，缺一步就会撞：
      一、进来先把自己挂进 `_在领`（键＝壳＋带日期的起点），挂完**让开锁等一小会儿**
         （默认 20 毫秒）——不等的话，前一个已经出锁、后一个才进来，集合里永远只有一个人，
         名次永远是 1，等于没排。
      二、回来按起点重排一遍，我是第几个就拿「已用的最大号（含刚发出还没落盘的那些）」+ 名次。
      三、把发出去的号留在集合里占住，按时间戳过期（60 秒）——不占住的话，A 落地后
         B 才来，B 读到的底还是老的，又会撞；A 落地的行会在下一次 `lines` 里出现，两条路
         都对得上，多留一会儿也不亏。

    跨天：起日 折成天数偏移算进键里，起点在昨天的自然排最前、拿 A。
    局限（写死在明处）：这是**进程内**的；两个不同的 python 进程各算各的还是会撞，
    那种只能靠文件锁，或者靠落盘后 `查身份` 那道闸兜（撞了整份不落，不会静默写进去）。
    """
    import threading
    import time as _time
    global _领锁
    if _领锁 is None:
        _领锁 = threading.Lock()
    起偏移 = 0
    if 起日:
        try:
            import datetime as _dt
            起偏移 = (_dt.date.fromisoformat(str(起日)[:10])
                      - _dt.date.fromisoformat(str(天)[:10])).days * 86400
        except Exception:
            起偏移 = 0
    天字 = str(天 or "").strip()
    键 = (天字, int(起秒) + 起偏移, str(壳 or ""))
    with _领锁:
        _在领[键] = (None, _time.time())        # 先挂上，还没号
    _time.sleep(max(0.0, float(等秒)))            # 让同来的另一个也挂上
    used = []
    for line in lines or []:
        lab = read_label(line)
        if lab:
            used.append(_label_num(lab))
    底 = max(used) if used else 0
    with _领锁:
        现在 = _time.time()
        for k in [k for k, (_n, _t) in _在领.items() if 现在 - _t > 60]:
            _在领.pop(k, None)
        # 木木 2026-11-28 00:54：「先领完之后你出去……出去几个减几个」。
        # 所以人一站完号、那号真落进 lines 了，就把这条从集合里撤掉——别靠 60 秒等着过期。
        # 撤掉之后名次自然往前挪，底也不用再把这个号算一遍（它已经在 used 里了）。
        for k, (n, _t) in list(_在领.items()):
            if k[0] == 天字 and isinstance(n, int) and n in used:
                _在领.pop(k, None)
        # 底看「前面所有人」——已落盘的号（used）＋ 已发出还没落盘的号（占住的）。
        # 木木 21:51：餐厅一直在，你来得晚前面一定有人；只认已落盘的话，占着号没落盘的那些
        # 就等于不存在，后来的人会撞上它们。
        # 2026-11-28 00:51 修：集合里必须按**天**隔开——号是按天算的（一天从 A 起），
        # 不隔天的话昨天占住的「U」会把今天的第一段顶成 V（写轴测试「跨天-子类不占号序」
        # 就是这么红的）。键里加天，底也只数同一天的。
        底 = max([底] + [n for k, (n, _t) in _在领.items()
                         if isinstance(n, int) and k[0] == 天字 and k != 键])
        # 名次只在「同一批还没拿到号的」里面算：已经占住号的（值不是 None）不参与排队，
        # 否则它会把后来的人一路往后顶（21:50 实测：单发一个拿到 C）。
        名次 = sorted(k for k, (n, _t) in _在领.items()
                      if n is None and k[0] == 天字).index(键) + 1
        号值 = 底 + 名次
        _在领[键] = (号值, 现在)                 # 占住这个号
    return _label_text(号值)


def 排号(lines, 天, 壳, 起秒, 起日=None, 根=None, 等秒=0.15):
    """排队发号（对外口）：一个进程内的集合 + 按起点排序，出岔子退回 issue_label。

    2026-11-28 00:49 木木定的：不要登记目录、不要文件那套——「写个集合，集合冒泡排序就可以了」。
    所以只剩两层：内存集合（_内存排号）→ 老算法兜底。登记文件那一层（_排号实现）停用，
    留着只会让人以为还有第二条路。

    局限说在明处：集合只在同一个进程里看得见。两个进程同时站号时，兜底是落盘前的 `查身份`
    （撞了整份不落，绝不静默写错号）。
    另外 根 / 等秒 两个参数留着不删：调用方还在传，删了就成签名打架。
    """
    try:
        return _内存排号(lines, 天, 壳, 起秒, 起日)
    except Exception:
        return issue_label(lines)

def to_sec(text):
    """'HH:MM[:SS]' → 当天秒数。

    2026-11-29：带日期的起（`2026-11-27 22:03:56`）只取钟点那一截，不再拿整串去
    int('2026-11-27 22') 崩掉。这一格的口径一直是「一天里的第几秒」，日期由调用方/天
    那一层管——补轴那条路起可以带日期，别处顺手把整串喂进来时得能过。
    """
    s = str(text or "").strip()
    if len(s) > 8 and s[:4].isdigit() and s[4] == "-":
        s = s.replace("T", " ", 1).split(" ", 1)[-1].strip()
    parts = [int(x) for x in s.split(":")[:3]]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


_FIELD_ALL = (FIELD_DID, FIELD_CHAT, FIELD_STOP, FIELD_STATE)
# 栏名后面跟全角或半角冒号都认（复审第 1 条：半角「聊了什么:」以前认不出，字数直接算 0）。
_FIELD_HEAD = "|".join(re.escape(n[:-1]) for n in _FIELD_ALL) + "[：:]"
# 只在「｜ 后面紧跟栏名、栏名后面紧跟冒号」的地方切；正文里的 ｜ 一律当正文。
# 2026-11-10 19:50（WB 外审 R1）：原来只认栏名不认冒号，正文里写「｜做了什么这个词」还被切开。
_SPLIT_FIELDS = re.compile(r"[｜|](?=\s*(?:%s))" % _FIELD_HEAD)
# 行尾自己戴的批号标签不是正文：比「正文有没有变」之前先摘掉。
# （R1 的病根就是它被吞进「停在哪」，于是同一行重投被判成「正文变了」，冻结失效。）
_TAG_TAIL = re.compile(r"[｜|]\s*(?:补|改)·[^｜|]*\s*$")


def parse_fields(rest):
    """'做了什么：…｜聊了什么：…｜停在哪：…｜用量：…' → dict。

    2026-11-10 06:50 复审第 1 条：以前见到 ｜ 就切，正文里写个「A｜B」就把「聊了什么」
    切碎——400 字能只算 200，加一句短的还能算成 5，字数闸（码 13）等于没有。
    现在只有「｜ 后面紧跟已知栏名」才切，其余 ｜ 归正文。
    """
    out = {}
    if not rest:
        return out
    rest = _TAG_TAIL.sub("", rest)  # 行尾的「｜补·批号」不算正文
    for part in _SPLIT_FIELDS.split(rest):
        part = part.strip()
        for name, key in ((FIELD_DID, "did"), (FIELD_CHAT, "chat"),
                          (FIELD_STOP, "stop"), (FIELD_STATE, "state")):
            head = name[:-1]
            m = re.match(r"^" + re.escape(head) + r"[：:]\s*", part)
            if m:
                val = part[m.end():].strip()
                # 同一栏出现两次（多半是想把长正文挤掉）：留长的那个，别让后者覆盖前者的字数。
                if len(val) >= len(out.get(key) or ""):
                    out[key] = val
    return out


def chat_len(line):
    """这一行『聊了什么』多少字（不算栏名）；认不出字段就返回 0。"""
    m = RE_LINE.match(line)
    if not m:
        return 0
    return len(parse_fields(m.group(4)).get("chat") or "")


def clean(text):
    for mark in DRAFT_MARKS:
        text = text.replace(mark, "")
    return re.sub(r"\s{2,}", " ", text).strip(" ｜|")


# 摘要那几栏的名字：跟 写轴._摘要 收的是同一套（做了什么／聊了什么／停在哪／状态／原话／色）。
_摘要栏名 = ("做了什么", "聊了什么", "停在哪", "状态", "原话", "色")
_摘要栏头 = re.compile(r"^\s*(?:%s)(?:[：:]\s*|(?=（))" % "|".join(
    re.escape(名字) for 名字 in _摘要栏名))


def _规整一片(片, 规整):
    """一片正文：开头是摘要栏名就连值一起规整，不是（用量／缘由／旁注）就原样返回。"""
    m = _摘要栏头.match(片)
    if not m:
        return 片
    return 片[:m.end()] + 规整(片[m.end():])


def _规整摘要栏(尾):
    """正文尾巴过一道轻规整：只换摘要各栏**值**里的括号分号，跟 写一段 的 _摘要 一致。

    2026-12-10（木木）：`写一段` 落正文前过 `_规整骨头`，`cmd_land` 这条草稿落正本的路
    原来没过，于是同一段正文两个入口落盘、门二拆出来的骨头根数不一样。这里照 `写一段`
    的口径，在栏值这一层过：栏名、栏间的「｜」、用量／缘由这些不在摘要里的字，一个都不动。
    """
    尾 = str(尾 or "")
    if not 尾:
        return 尾
    try:
        包 = _写轴包()
        规整, 切 = 包._规整骨头, 包._SPLIT_FIELDS
    except Exception:  # noqa: BLE001 —— 轻规整读不到包，不许把 land 带崩
        return 尾
    出, 起 = [], 0
    for 界 in 切.finditer(尾):
        if 界.start() > 起:
            出.append(_规整一片(尾[起:界.start()], 规整))
        出.append(界.group(0))
        起 = 界.end()
    if 起 < len(尾):
        出.append(_规整一片(尾[起:], 规整))
    return "".join(出)


def _正文三样(m):
    """比「正文没变」用的三样（content_of）：两边都先过同一道轻规整。

    草稿里的括号分号跟已经规整过的正本算同一份正文——不然重放时冻结认不回来，
    或者被认成「人回来了」（written_record）、止定论也对不上，白撞箱子闸。
    """
    try:
        规整 = _写轴包()._规整骨头
    except Exception:  # noqa: BLE001 —— 读不到包就按原样比，别把 land 带崩
        规整 = lambda 文: 文
    return tuple(规整(x) for x in (content_of(m) or ("", "", "")))


def read_lines(path):
    return [l.rstrip("\n") for l in read_text(path).splitlines() if l.strip()]


def is_no_dialog(m):
    """这一行是不是合法空段（无对话段）：判据只认 RE_NO_DIALOG，不认「没有对话」这种模糊词。"""
    return m is not None and RE_NO_DIALOG.match(m.string) is not None


def is_draft(m):
    """这一行还是草图：没止时间 / 没停在哪 / 带草稿记号。

    无对话段例外：起止齐、没有三栏是定稿，不是「没写停在哪」（2026-11-07 木木定）。"""
    if m is None:
        return True
    if is_no_dialog(m):
        return False
    end = m.group(2)
    if end in ("", "??"):
        return True
    if not parse_fields(m.group(4)).get("stop"):
        return True
    return any(mark in m.group(4) for mark in DRAFT_MARKS)


def is_undecidable(m):
    return m is not None and parse_fields(m.group(4)).get("state") == STATE_UNDECIDABLE


def start_head(line):
    """一行轴开头的起点原文：带秒就带秒，别被 RE_LINE 截成分钟。"""
    m = RE_START.match(line)
    return m.group(1) if m else ""


def find_exact(lines, start, sid):
    """比 find_key 严：起点要一字不差，带秒的不会被截成分钟认走。"""
    for i, line in enumerate(lines):
        if start_head(line) != start:
            continue
        m = RE_LINE.match(line)
        if m and m.group(3) == sid:
            return i, m
    return -1, None


def norm_start(text):
    """比起点时统一到带秒：`06:57` 与 `06:57:00` 同，`06:57:11` 是另一个。"""
    text = (text or "").strip()
    if not text:
        return ""
    return text if len(text.split(":")) >= 3 else text + ":00"


def legacy_full_start(lines, sid, legacy):
    """老逻辑给的起点只到分钟；若那一行原文的起点带秒，就取原文那串。

    切出来的「接着」行起点带秒（`06:57:11`），RE_LINE 只认到 `06:57`，不补这一手，
    它自己再被放下、再回来就判不出「写过」，旧行照样会被盖。"""
    for line in reversed(lines or []):
        m = RE_LINE.match(line)
        if not m or m.group(3) != sid:
            continue
        head = start_head(line)
        if head and head[:5] == (legacy or "")[:5]:
            return head
        return legacy
    return legacy


def banked_ok(m):
    """正本上这一行算不算「写过了」：有止、有内容、没带草稿记号。

    「停在哪」缺了也算写过——正本是落过盘的东西，不拿工作件那套完整度去要求它。
    无对话段同样算写过：没有三栏是它本来的样子，不是缺（2026-11-07 木木定）。"""
    if m is None or m.group(2) in ("", "??"):
        return False
    if is_no_dialog(m):
        return True
    if not parse_fields(m.group(4)).get("did"):
        return False
    return not any(mark in m.group(4) for mark in DRAFT_MARKS)


def 戴批号(line, rec, 类型="改"):
    """批过的那一笔在行尾声明批号（2026-11-09 03:53 木木定：原文一定要声明）。

    只在「我发起、木木批过」那条路上加；程序自己落的不加。同一段重复落不会戴两遍。"""
    pid = (rec or {}).get("批号") or ""
    if not pid:
        return line
    tag = "｜%s·%s" % (类型, pid)
    if tag in line:
        return line
    return line.rstrip() + tag


def content_of(m):
    """比「是不是新写的东西」只看正文三样：用量和缘由每次都会变，不能算新。

    无对话段没有三栏，给它一个固定的比法：同样是无对话段 = 正文没变（冻结不移），
    跟真有正文的行 = 正文变了（另起一行，绝不覆盖）。"""
    if m is None:
        return None
    if is_no_dialog(m):
        return (NO_DIALOG_CONTENT, "", "")
    f = parse_fields(m.group(4))
    return (f.get("did", ""), f.get("chat", ""), f.get("stop", ""))


def find_norm(lines, start, sid):
    """按规范化起点（无秒补 :00）认行，返回 (index, match)。"""
    want = norm_start(start)
    if not want:
        return -1, None
    for i, line in enumerate(lines):
        m = RE_LINE.match(line)
        if not m or m.group(3) != sid:
            continue
        if norm_start(start_head(line) or m.group(1)) == want:
            return i, m
    return -1, None


def written_record(day, sid, seg_lines, day_rows, start):
    """这一段写过了没有 → (旧行的止, 正本行号, 正本行匹配, 工作件行号)，否则 None。

    只认正本（`记忆\\轴\\<day>.md`）：同起点、有止、有内容的那一行就是「这一段写过了」。
    判正本不判工作件——人回来的时候，工作件那行正好是刚写下的草稿（没止、没停在哪），
    照工作件判会判成「没写过」，于是旧行被盖掉，那正是要防的那一下。

    重试不拆：工作件这行的正文与正本一样（落盘就是把工作件抄进正本），照旧更新同一行。
    正文只比 做了什么／聊了什么／停在哪——用量和缘由每次都会变，拿它们比会把重试当成回来。

    反向封行（2026-11-06）：工作件里连这一行都没有（si<0，草稿被清过）也算「写过」——
    键已经被正本占住了，拿它新开一行迟早会落成覆盖正本那一行。所以判据只看正本有没有键，
    不要求工作件也留着那行；返回里的 si=-1 表示「没有草稿正文可搬，只照着旧段另起一行」。"""
    si, sm = find_exact(seg_lines, start, sid)
    if si < 0:
        si, sm = find_norm(seg_lines, start, sid)
    j, dm = find_norm(day_rows, start, sid)
    if j < 0 or not banked_ok(dm):
        return None
    if si >= 0 and _正文三样(sm) == _正文三样(dm):
        return None
    return dm.group(2), j, dm, si


# ---------------------------------------------------------------- 钟索引（时间戳原料）
# 木木 2026-11-09 01:02 定：钟索引焊进正常检索流程，不当小工具 ——
# 「以后凡是写时间的程序，都要接进主路」。起点、下一段的起点都从它取拍。
# 三条边界照抄契约第五节：它是原料不是守卫（不判、不放行、不拦）；
# 省的是读原文不是读代码；读不到必须 fail-open 回老路，绝不因为它拒写轴。
_CLOCK = None


def _clock():
    """按需加载本模块 `内部\钟索引.py`。加载不了返回 None（fail-open）。"""
    global _CLOCK
    if _CLOCK is None:
        try:
            mod = _按路径装("clock_index", "钟索引.py")
            _CLOCK = mod if mod.available() else False
        except Exception:
            _CLOCK = False
    return _CLOCK or None


def clock_setup(cwd, sid, day=None):
    """装配一次钟索引 → (模块, cwd, day, sid) 或 None。

    没工作区、没装 zstandard、这个壳/这天一份账都没有 —— 一律 None，调用方照老路走。
    2026-11-18 第十五件：新账是 `state/clock/壳/<壳8>.txt`，老日文件只是它的投影；
    两个认一个都算有账（过渡期老日文件还在，先建过的壳才有壳文件）。
    """
    if not cwd:
        return None
    mod = _clock()
    if not mod:
        return None
    d = day or datetime.date.today().isoformat()
    try:
        refresh_clock(mod, cwd, d, sid)
        if not (os.path.exists(mod.clock_path(cwd, d)) or os.path.exists(mod.壳路(cwd, sid))):
            return None
        return (mod, cwd, d, sid)
    except Exception:
        return None


_CLOCK_FRESH = set()  # 这一进程里已经重拍过的 (cwd, day)


def refresh_clock(mod, cwd, day, sid, max_age=600):
    """今天的账停得太久就先重拍一次 —— 木木 01:01 定的「这一轮写时间时再拍一下」。

    索引停在旧地方时不许硬用旧拍（起点会退回上一段），也不许就此放弃；
    重建账再问。一次进程只重拍一次，别每问一句就重扫日志。
    只刷今天：昨天以前的账是定论，不碰。

    2026-11-18 第十五件：有壳文件（新账）就看壳文件的末拍，重建也重建整个壳（`建壳`）；
    只有老日文件时才走老路（`build_day`，按天、只重算本会话那一段）。
    """
    if day != datetime.date.today().isoformat():
        return
    key = (cwd, day)
    if key in _CLOCK_FRESH:
        return
    _CLOCK_FRESH.add(key)
    try:
        if os.path.exists(mod.壳路(cwd, sid)):
            底 = int(datetime.datetime.strptime(day, "%Y-%m-%d").replace(
                tzinfo=_TZ8).timestamp() * 1000)
            现在 = int(datetime.datetime.now().timestamp() * 1000)
            末 = mod.拍们(cwd, sid, 底, 现在 + 1000)
            if 末 and 现在 - 末[-1][0] <= max_age * 1000:
                return
            mod.建壳(cwd, sid)
            return
        if not os.path.exists(mod.clock_path(cwd, day)):
            mod.build_day(cwd, day, sid)
            return
        last = mod.last_tick(cwd, day, sid)
        if not last:
            return
        t0 = datetime.datetime.strptime(day, "%Y-%m-%d").timestamp()
        if datetime.datetime.now().timestamp() - (t0 + last[0]) > max_age:
            mod.build_day(cwd, day, sid)
    except Exception:
        return


def clock_first_hms(ctx):
    """本会话当天第一拍 → HH:MM:SS；取不到给 ""。

    **谁先开口就算谁**（木木 2026-11-09 05:11 改定，推翻 22:27 的「我这一侧优先」）：
    空页起点取当天最早那一拍，不管那句话是谁说的。老写法先挑二夏、二夏一条都没有才用
    木木第一句，代价是木木比二夏早开口的那几十秒（11-09 实测 49 秒）落在页外，等于他那句
    没被记过。起点是「第一次真的有人说话」，不是「二夏第一次说话」。
    """
    if not ctx:
        return ""
    mod, cwd, day, sid = ctx
    try:
        got = mod.ticks_between(cwd, day, sid, 0)
        if not got:
            return ""
        return mod.hm(got[0][0])
    except Exception:
        return ""


def clock_next_hms(ctx, after_hms):
    """after_hms 之后的第一拍 → HH:MM:SS；取不到给 ""。

    这才是起点该用的东西：起点是「上一段止之后第一次真的有人说话」，不是「当天
    轴上最晚的止」（会顶到未来，补轴永远无输入），也不是「现在」。
    """
    if not ctx or not after_hms:
        return ""
    mod, cwd, day, sid = ctx
    try:
        got = mod.next_tick_after(cwd, day, sid, to_sec(after_hms))
        return mod.hm(got[0]) if got else ""
    except Exception:
        return ""


def hms(sec):
    """秒 → HH:MM:SS（钟索引的写法）；止点带秒才跟钟对得上。"""
    sec = int(sec) % 86400
    return "%02d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60)


_TZ8 = datetime.timezone(datetime.timedelta(hours=8))


def _整秒毫(毫):
    """毫秒时刻 → 整秒毫点（向下取整：`19:39:24.784` → `19:39:24.000`）。

    木木 2026-11-21 06:49 定「不要毫秒，到秒就行了」：判段／取钟窗口／核段头／段上界
    一律到秒，段表存的是日志原始毫秒，进窗口前先落到整秒。方向必须向下、不四舍五入：
    同一秒里的同一点（上一段的止 19:39:24.784 与下一段的起 19:39:24）归一后相等，
    左闭右开窗口不重不漏；四舍五入会把 19:39:24.784 抬成 19:39:25，19:39:24 又落回上一段。
    """
    return (int(毫) // 1000) * 1000


def _段窗(天, 起, 会话):
    """问段表：这一行落在哪一段 → {"天","号","起毫","止毫","底毫"}；查不到 → None。

    2026-11-18 第十五件（最后拆掉的一处「按天」）：钟的拍按**段**取，不按天取。
    段是跨零点的，按天取就一定在零点丢拍（11-16→11-17 丢三小时、11-17→11-18 丢
    四十三分钟，两笔都是它）。所以窗口只由段表给：`起毫` = 这一段自己的界，
    `止毫` = 段表的止（`None` = 这一段还开着，要到最新）。

    **窗口一律到秒**（木木 2026-11-21 06:49）：段表的 起／止 是日志原始毫秒（止常带
    .xxx），先 `_整秒毫()` 向下取整再出窗口。不取整就会出现 2026-11-21 那个 bug：
    问段时刻是整秒 19:39:24、上一段的止是 19:39:24.784，判段落进上一段，钟段在上一段
    窗口里取拍，拼出 19:39:24-19:39:07 的倒挂行（核段头 code 17）。

    `底毫` 是这一行的天底（把毫秒折成轴上的秒用）。轴行归段起那天，跨零点的段折出来
    的秒会超过 86400 —— `hms()` 取模，显示的仍是次日的钟点；秒数单调，段内先后不翻。
    """
    try:
        秒 = to_sec(str(起))
        底 = datetime.datetime.strptime(str(天), "%Y-%m-%d").replace(tzinfo=_TZ8)
        毫 = int((底 + datetime.timedelta(seconds=秒)).timestamp() * 1000)
        前 = 底 - datetime.timedelta(days=1)
    except Exception:  # noqa: BLE001 —— 段表拿不到就不挡落轴
        return None
    for _天, _毫, _底 in ((str(天), 毫, 底), (前.date().isoformat(), 毫 - 86400 * 1000, 前)):
        try:
            段 = _共用.调("段找", _天, _毫)
        except Exception:  # noqa: BLE001 —— 现算段表读不到（没装 zstandard / 不在段里）就退回
            continue
        if not isinstance(段, dict) or (段.get("壳") or "")[:8] != 会话:
            continue
        try:
            起毫 = int(段.get("起") or 0)
        except Exception:  # noqa: BLE001
            continue
        if not 起毫:
            continue
        止 = 段.get("止")
        return {
            "天": _天,
            "号": 段.get("号") or "",
            "起毫": _整秒毫(起毫),
            "止毫": _整秒毫(止) if 止 is not None else None,
            "底毫": _整秒毫(_底.timestamp() * 1000),
        }
    return None


def _段表止(天, 起, 会话):
    """问段表：这一段的止是几点（HH:MM:SS）；查不到 / 这一段还开着 → ""。

    2026-11-18 第十四条复审（洞五）：补轴按段表的止写，压缩链落轴拼行原来用 qualify 的
    end_fix（会被下一行起点钳住），同一天同一段能出两个不同的止。这里把段表的止取来，
    当拼行止的唯一来源；拿不到才退回调用方给的 end_fix。
    第十五件起钟段也认这同一个止（`段上界`），两处不再各算一套。
    """
    窗 = _段窗(天, 起, 会话)
    if not 窗 or 窗["止毫"] is None:
        return ""
    try:
        return datetime.datetime.fromtimestamp(窗["止毫"] / 1000, _TZ8).strftime("%H:%M:%S")
    except Exception:  # noqa: BLE001
        return ""


def 拼回填行(天, 起, 会话, 段号, 尾, end_fix):
    """补轴拼行：止取段表里这一段的止（唯一来源），拿不到才退回调用方给的 end_fix。

    2026-11-18 第十四条复审（洞五）：不再用 qualify 的 end_fix 钳止——那个止会被
    轴上后一行的起点拽住，跟补轴按段表写的止同一天能出两个版本。
    第十五件起钟段也认这同一个止（`段上界` → `_段窗`），两处不再各算一套。
    """
    止 = _段表止(天, 起, 会话) or hm(end_fix)
    return "- %s%s-%s [%s]%s" % ((段号 + " ") if 段号 else "", 起, 止, 会话, 尾)


def 钟段(ctx, start_hms, 上限秒=None):
    """从 start 起，把本会话这一段的钟拍收成**一段**（2026-11-18 02:57 起不再按空档切）。

    2026-11-18 第十五件：窗口改由**段表**给（`_段窗` → `钟索引.拍们`），不再按天取。
    段跨零点时按天取一定在零点丢拍；段表读不到、或这个壳的新账还没建，才退回按天
    （过渡期兜底，fail-open，绝不因为钟把轴带崩）。

    → [(首秒, 末秒, 拍数), ...]；读不到索引、或者连续拍不足两拍 → None
    （调用方一律回老路，fail-open，绝不许因为钟把轴带崩）。

    上限秒 是**不含**的：写轴这一刻（或下一段起点）那一拍属于下一段，不归这一段。
    为什么原来会切（木木 2026-11-12 00:50）：段 = 两次压缩之间，可这段时间里人可能
    去睡觉、出门，钟面上中间一大片没拍，就不能记成「一直在聊」。那段病叫「段头虚长」，
    治法是止点取末拍——这一半留着；「切成几行、空档不归任何一段」这一半 11-18 02:57 废掉。

    **窗口到秒**（木木 2026-11-21 06:49）：`_段窗` 的 起毫／止毫 已向下取整到整秒，
    所以这里取拍用的窗口不含毫秒；钟拍本身仍按毫秒落进窗口、折成秒（//1000）后给下游。
    """
    if not ctx or not start_hms:
        return None
    mod, cwd, day, sid = ctx
    起秒 = to_sec(start_hms)
    窗 = _段窗(day, start_hms, sid)
    try:
        if 窗 and os.path.exists(mod.壳路(cwd, sid)):
            底 = 窗["底毫"]
            hi = 窗["止毫"]
            if 上限秒 is not None:
                h2 = 底 + int(上限秒) * 1000
                hi = h2 if hi is None else min(hi, h2)
            got = [((int(ms) - 底) // 1000, w)
                   for ms, w in mod.拍们(cwd, sid, 窗["起毫"], hi)]
        else:
            hi = (int(上限秒) - 1) if 上限秒 else None
            got = mod.ticks_between(cwd, day, sid, 起秒, hi)
    except Exception:
        return None
    if not got:
        return None
    # 2026-11-18 02:57 木木：「先把断段废掉」。段 = 两次压缩之间，中间人睡了、出门了，
    # 那也是这一段，不再按「隔超过一小时」劈成几行——空档以后在段里标「休息」，不切段。
    runs, cur = [], [got[0]]
    for t in got[1:]:
        cur.append(t)
    runs.append(cur)
    if len(runs[0]) < 2:
        return None  # 段内不足两拍：没有「末拍」可言，回老路
    return [(r[0][0], r[-1][0], len(r)) for r in runs if len(r) >= 2]


def 钟末拍(ctx, start_hms, 上限秒=None):
    """这一段该记到哪：第一条连续拍的末拍（HH:MM:SS）；切不了给 ""。"""
    runs = 钟段(ctx, start_hms, 上限秒)
    return hms(runs[0][1]) if runs else ""


def 下一段起(rows, sid, start):
    """正本上本页在 start 之后最近那一行的起点 → HH:MM:SS；没有给 ""。

    这是这一段的地界：11-07 那行 17:38 已经另起一段了，重写 06:37 那行时
    绝不许越过它去把 17:38 的拍算进这一段。"""
    want = to_sec(start) if start else 0
    best = None
    for row in rows or []:
        m = RE_LINE.match(row)
        if not m or m.group(3) != sid or is_marker(row):
            continue
        try:
            s = to_sec(start_head(row) or m.group(1))
        except Exception:
            continue
        if s <= want:
            continue
        if best is None or s < best:
            best = s
    return hms(best) if best is not None else ""


def 段上界(rows, sid, start, now_text=None, cwd=None, day=None):
    """这一段的时间上限（秒，不含）：这一段**自己的止**，拿不到才回老尺。

    2026-11-18 第十五件：有段表就认段表的止 —— 那才是这一段的界（下一刀 / 下一个壳首），
    而且它不按天折：23:17 起、次日 00:33 止的那一段，止是 88380 秒（`hms()` 显示 00:33）。
    老尺（不越过下一段起点、也不越过写轴这一刻）只留给段表读不到的时候。

    **一律按整秒**（木木 2026-11-21 06:49「不要毫秒，到秒就行了」）：`_段窗` 出来的
    起／止已经是整秒毫点，这里再显式用秒相减（不把毫秒带进减法），跟 `钟段`／`核段头`
    收到的 上限秒 同一把尺。

    这一段还开着（`止毫` 是 None）→ 收到写轴这一刻；跨零点时「现在」的钟点比起点小，
    要加一天再比，不然上限落在起点前面、整段零拍。
    """
    if cwd and day:
        窗 = _段窗(day, start, sid)
        if 窗:
            底秒 = 窗["底毫"] // 1000
            if 窗["止毫"] is not None:
                return 窗["止毫"] // 1000 - 底秒
            hi = to_sec(now_text or now_hms())
            if hi < to_sec(start):
                hi += 86400
            return hi
    hi = to_sec(now_text or now_hms())
    nxt = 下一段起(rows, sid, start)
    if nxt:
        hi = min(hi, to_sec(nxt))
    return hi


def 断段尾行(start, sid, runs, 已有=None, 天=None):
    """主行只写到第一段末拍；后面每接上一段，各补一行指针（空档不归任何一段）。

    正文不拆（模型给的是一整段话），它只挂在主行上：主行的键就是这一段的起点，
    换键写正文会让 check / land 认不到自己刚写的那一行。后面那几行只说明
    「又接上了、正文并进哪一行」，不再抄一遍「聊了什么」——抄一遍等于同一段话写两次。

    2026-11-12 05:57 尾行发号：尾行也要带段号。老行（`已有` 里同键那行）有号就沿用那个号，
    没号就发一个当天最大号+1（2026-11-19 改：原来是「最小未用号」，会去补别人空出来的洞）；
    发出的行立刻 append 回 `已有`，这样同一次落轴里
    主行跟尾行、尾行跟尾行都不会撞号（主行那一版带号的 line 由调用方放进 `已有`）。
    号只是方便，不是门：这里一个判断都不挡写。
    """
    已有 = list(已有 or [])
    out = []
    for k in range(1, len(runs)):
        a, b, _n = runs[k]
        f = {
            "did": "（断段）%s–%s 之间没拍，%s 起又接上；这一段正文并进 %s–%s 那一行"
                   % (hms(runs[k - 1][1]), hms(a), hms(a), start, hms(runs[0][1])),
            "stop": "这一段到 %s 为止" % hms(b),
        }
        # 2026-11-12 05:57 尾行发号：老行有号沿用，没有就发一个（不重排、不补别人已有的号）
        _i, _m = find_key(已有, hms(a), sid)
        _lab = read_label(已有[_i]) if _i >= 0 else ""
        if not _lab:
            _lab = _排或老(已有, 天, sid, start)
        _row = build_line(hms(a), hms(b), sid, f, "", "", label=_lab)
        已有.append(_row)  # 记上这一行的号，后面的尾行不再撞它
        out.append((hms(a), _row))
    return out


# 双圆重合度（木木 2026-12-07 11:15–11:17 定）：判据本体住在 共用\册\轴页.py——门二五格
# 判配对也在那儿。这里只借用（import 在文件头的依赖区），绝不在本地再抄一份：
# 两把尺就是下一次「轴按 0.9 判、页按 0.85 判」的起点。
重合度账 = os.path.join(".dsh-switchman", "state", "重合度账.jsonl")


def _记重合度(cwd, day, sid, start, 止轴, 真起, 真止, 比, 判, 缘由=""):
    """把这一次算出来的重合度记进账（放行 + 监测，不是硬卡）。记账坏了不许挡写轴。

    账在 `.dsh-switchman\\state\\重合度账.jsonl`，一行一笔，回头查得出哪一段偏低、偏低多少。
    绿（≥重合度_绿）不记——天天记账就没人看了；黄、红都记，`缘由` 写清是比例黄还是兜底黄。
    同一段同一判连着记过就不再记（land 重试会重复走到这里，别把账灌成噪声）。
    """
    if not cwd:
        return
    try:
        目 = os.path.join(cwd, 重合度账)
        os.makedirs(os.path.dirname(目), exist_ok=True)
        行 = {
            "天": day or "",
            "段": norm_start(start),
            "会话": sid,
            "轴止": norm_start(止轴),
            "真起": 真起,
            "真止": 真止,
            "重合": round(比, 4),
            "判": 判,
            "缘由": 缘由,
            "写于": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        # 同一段同一判连着记过就不再记：land 重试会把同一笔反复走到这里，别把账灌成噪声。
        上次 = {}
        if os.path.exists(目):
            try:
                with open(目, encoding="utf-8") as f:
                    尾巴 = f.read().strip().splitlines()
                if 尾巴:
                    上次 = json.loads(尾巴[-1])
            except Exception:  # noqa: BLE001 —— 读不动就当没有上一笔，照记
                上次 = {}
        if all(上次.get(k) == 行[k] for k in ("天", "段", "会话", "判", "缘由")):
            return
        with open(目, "a", encoding="utf-8") as f:
            f.write(json.dumps(行, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001 —— 记账是监测件，坏了也不许把写轴带崩
        # 但不能静默：账写不进去时「监测」会变成一张空账，看起来像「没有偏低段」。
        sys.stderr.write("重合度记账失败（%s）：%s\n" % (e, 重合度账))


def _底毫(day):
    """某一天的 00:00（+08:00）折成毫秒；认不出回 None。"""
    if not day:
        return None
    try:
        d = datetime.datetime.strptime(str(day)[:10], "%Y-%m-%d").replace(
            tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
        return int(d.timestamp() * 1000)
    except (ValueError, TypeError, OSError):
        return None


def 核段头(line, cwd, sid, day=None, 上限秒=None):
    """落正本之前拿钟索引核这一行：起点 = 这一段的头一拍、止点 = 末拍。

    → (True, "") 对得上，或者核不了（读不到索引 / 不足两拍，fail-open）；
      (False, 差在哪) 对不上 —— 调用方退 1，不许把虚的段头写进正本。
    只读钟索引，不碰原文页（木木 2026-11-07 22:27 定：守卫读小账，不读原文）。

    上限秒 必须跟 land 算止点用的那个上界（段上界）一致：下一段起点离这一段末拍不到
    一小时时，不带界的 钟段 会把下一段的拍并进第一段连续块，核出来的止点比这一行长，
    明明对得上却被判「对不上」（复审 2026-11-12 01:01 抓的）。

    **到秒口径**（木木 2026-11-21 06:49「不要毫秒，到秒就行了」）：喂进来的 段上界／钟段
    已经是整秒（窗口由 `_段窗` 向下取整）；这里比的是钟段出来的 `hms(a)`／`hms(b)`（整秒），
    只有「比到分钟」那一步是有意的——轴行的起点在 RE_LINE 里本来就被截成分钟，秒只用来对钟。
    毫秒不参与这一步。2026-11-21 的 code 17 不是这里判得粗，是 找段 用毫秒把整秒 19:39:24
    判进了上一段（窗口取错），修在 段表.找段／`_段窗`。
    """
    if not cwd:
        return True, ""
    m = RE_LINE.match(line or "")
    if not m or m.group(2) in ("", "??"):
        return True, ""
    start = start_head(line) or m.group(1)
    runs = 钟段(clock_setup(cwd, sid, day), start, 上限秒)
    if not runs:
        return True, ""
    a, b, n = runs[0]
    # 2026-12-06 06:11 木木定：段起不许再逼着「壳首 == 首拍」对齐。
    # 壳首是壳开口那一刻（例：13:30:47），首拍是第一句话落地那一刻（13:31:00），差十几秒是常态；
    # 轴行照页头/壳首写，钟索引给首拍，两边一比就判不合、整段 land 被跳过（12-05 13:30 那段就是这么丢的）。
    # 2026-12-07 11:15 木木再定：不许再按「差几秒」判，改判「双圆重合度」= 交集 ÷ 并集。
    #   ≥95% 静默放行；85%–95% 放行但记账；<85% 才拦。用放行＋监测代替临时硬卡——
    #   偏十几秒主体内容不受影响，硬卡等于把正确的段判成错的、整段跳过，比偏十几秒贵得多。
    # 2026-12-07 龙娘第三轮洞2：这一段原来先把两头的真实日期丢掉、只留钟点，再靠「起差最小」
    # 猜 0/±86400——于是「14:30 → 次日 16:09」写成当天 16:09 也能静默过。现在改成保留绝对日期：
    #   · 轴这一行用现成的 `轴行起止秒`（它认日期前缀、认跨零点）；
    #   · 钟那边保留原始偏移（b 可以 > 86400），加同一个底日毫秒升成绝对时刻。
    # 两边摆到同一个坐标系之后才比；任何一边认不出绝对起止就按「核不了」放行（fail-open）。
    # 第四轮洞2：底日必须跟钟段实际用的那个窗同一天。钟段的偏移来自 `_段窗` 的底毫，
    # 它可能认回前一天；这里原来自己算 `_底毫(day)`（而 land 传的 day 是**归属天**），
    # 两份底日差一天就把完全写对的跨日行判成 0%。所以复用同一个窗，只认不出才退回当天。
    窗 = None
    try:
        窗 = _段窗(day, start, sid)
    except Exception:  # noqa: BLE001
        窗 = None
    底毫 = int(窗["底毫"]) if (窗 and 窗.get("底毫")) else _底毫(day)
    轴绝对 = None
    try:
        轴绝对 = 轴行起止秒(line, str(day or ""))
    except Exception:  # noqa: BLE001 —— 轴行认不出日期，交给下面 fail-open
        轴绝对 = None
    比 = None
    if norm_start(start) == norm_start(m.group(2)):
        # 零长行（`23:17-23:17`）：认不出它盖了多长——「核不了」，不是「对不上」，按 fail-open 放行。
        # 注意得在升绝对时刻**之前**判：轴行起止秒 会把「止 == 起」当跨零点折成一天，
        # 到那时就成了「整整一天」的假区间。
        return True, ""
    if 底毫 is not None and 轴绝对 and None not in (轴绝对[0], 轴绝对[1]):
        # 轴行起止秒 给的是 **epoch 秒**；钟那边 a/b 是「那一天的秒」（b 可能 > 86400），
        # 加同一个底日秒就升成绝对时刻。两边都按秒比，别把毫秒混进来。
        底秒 = 底毫 // 1000
        起轴, 止轴 = int(轴绝对[0]), int(轴绝对[1])
        起钟, 止钟 = 底秒 + int(a), 底秒 + int(b)
        if 起轴 == 止轴:
            # 零长行认不出它盖了多长——「核不了」，按 fail-open 放行。
            return True, ""
        比 = 双圆重合度(起轴, 止轴, 起钟, 止钟)
        交 = 双圆交集(起轴, 止轴, 起钟, 止钟)
        差起, 差止 = 双圆两头差(起轴, 止轴, 起钟, 止钟)
        if 比 is None or 交 is None or 差起 is None:
            return True, ""                              # 规整不了：核不了，按 fail-open
        if 比 >= 重合度_绿:
            return True, ""                                  # 绿：静默，不记账
        if 交 > 0 and 差起 <= 90 and 差止 <= 90:
            # 兜底绿：短段上比例太苛刻（36 秒的段偏 10 秒就掉到 65%），两头都只差十几秒就别拦。
            # 2026-12-07 龙娘复审 E：**交集必须真的存在**——完全相离的短段两头差也能凑进 90 秒，
            # 那种放行是假绿。也照样记一笔「黄·兜底」，不然短段的错位永远查不出来。
            _记重合度(cwd, day, sid, start, m.group(2), hms(a), hms(b), 比, "黄", "兜底")
            return True, ""
        if 比 >= 重合度_黄:
            _记重合度(cwd, day, sid, start, m.group(2), hms(a), hms(b), 比, "黄", "比例")
            return True, ""
    if 比 is not None:
        _记重合度(cwd, day, sid, start, m.group(2), hms(a), hms(b), 比, "红", "比例")
    return False, ("这一行写 %s-%s，钟索引里这一段是 %s-%s（第一段连续拍 %d 拍，断成 %d 段；重合度 %s）"
                   % (start, m.group(2), hms(a), hms(b), n, len(runs),
                      "算不出" if 比 is None else "%.1f%%" % (比 * 100)))


def 钟单行(cwd, sid, day, start, 止=None):
    """写轴之前出这一段的「钟单」：真多长、木木开口几轮、中间断没断（木木 2026-11-12 01:00 定）。

    单子本身在钟索引里（拍在它手里），这里只负责调它、把几行打出来；
    钟面止默认取「写轴这一刻」，跟这一趟本来要写的止对齐。读不到单子给 ""，
    一个字节都不挡写轴（fail-open）。

    2026-11-18 第十五件：跨零点的段，钟面止的钟点比起点小（23:17 起、现在 00:33），
    直接比就等于空窗口、单子不出。这里把「现在」加一天再递进去 —— 单子只给人看，
    但一段真聊了多久是它唯一该说话的地方。"""
    mod = _clock()
    if not mod or not cwd or not start:
        return ""
    try:
        fn = getattr(mod, "单子", None)
        if fn is None:
            return ""
        起 = to_sec(start)
        止秒 = to_sec(止) if 止 else to_sec(now_hms())
        if 止秒 < 起:
            止秒 += 86400
        return fn(cwd, day, sid, 起, 止秒) or ""
    except Exception:  # noqa: BLE001 —— 单子是给人看的，出不来也不许挡写轴
        return ""


def guessed_start(lines, sid, now_sec=None, cwd=None, day=None):
    """猜起点，猜不出返回 None —— 不许回落成 00:00（木木 2026-11-07 00:36 定的守卫）。

    回落 00:00 不是兜底，是把地撬开：00:15 那趟压缩就是这么把一个 23:20 起的段
    算成了 00:00 起，闸按 0000 去核，我写的行按 2230 落，两把键对不上，
    正本里那一行等于没认领到。"""
    if lines and not is_marker(lines[-1]):
        m = RE_LINE.match(lines[-1])
        # 无对话段是**已经完结**的段：它的起点不是这一次的起点，接着它的止往下写
        # （跳过下面「未收尾/12 分钟内」那条，落到 best = 当天最晚的止）。
        if m and m.group(3) == sid and not is_no_dialog(m):
            # 「判断不了」也是没收尾：起点必须认回它，否则 check 会把它当成新段而漏判
            if is_draft(m) or is_undecidable(m):
                return m.group(1)
            end = m.group(2)
            if end not in ("", "??"):
                if now_sec is None:
                    now_sec = to_sec(now_hms())
                gap = now_sec - to_sec(end)
                if 0 <= gap <= 12 * 60:
                    return m.group(1)
    best = ""
    for line in lines:
        m = RE_LINE.match(line)
        if not m or m.group(2) in ("", "??"):
            continue
        # 程序写的记号不算「一个段的止」：2026-11-06 23:20:11 那行记号把「止」写成 23:20:11，
        # 被当成当天最晚的止之后算出的起点是 23:20 —— 认不到 22:30 那一段，land 就这么 skip 了。
        # 记号是「这段没落进正本」的标签，不是任何段的边界。
        if is_marker(line):
            continue
        if not best or to_sec(m.group(2)) > to_sec(best):
            # 2026-11-07 02:39：以前截成 [:5]（只到分钟）。上一段的止带秒（02:17:32），
            # 砍成 02:17 之后算出的起点正好落回上一段那 15 秒里面 → 每次压缩都认回旧键，
            # 段落永远不长新行（彩排 C 就是这么把一整趟并进 02:18 那行的）。
            best = m.group(2)
    if best:
        # 接在「上一段止之后第一次真的有人说话」上（钟索引给拍）；索引读不到就照老路用那个止。
        return clock_next_hms(clock_setup(cwd, sid, day), best) or best
    # 轴上一条都没有：这里不给起点（老路返回 None）。空页该从哪起要看**正本**占过哪儿，
    # 那件事只有 current_start 手里有，放在这儿会漏掉正本、起点退回到页头。
    return None


def _legacy_start(lines, sid, now_sec=None, cwd=None, day=None):
    """老路子：猜不出就给空串，**不再回落 00:00**。

    2026-11-07 02:25 改。原来 `or "00:00"` 等于把「算不出起点」装成「起点是零点」：
    11-06 那条跨天行（带日期前缀）读不到，起点就被算成 00:00，闸与切页跟着记成 0000，
    同一次交接里轴那把键成了 2026-11-06|…|00:00、接力那把成了 2026-11-07|…|00:00 —— 差一天那条红就是这么来的。
    空串是程序本来就认的信号（JS 侧见 start 为空就不落盘、不传 --start），比一个假的时间点诚实。
    """
    return guessed_start(lines, sid, now_sec, cwd, day) or ""


def own_last_end(rows, sid):
    """本页（本会话）在轴上已经占到哪个止 —— 同页不容许重叠，这就是那块地的边界。"""
    best = ""
    for row in rows:
        m = RE_LINE.match(row)
        if not m or m.group(3) != sid or is_marker(row):
            continue
        end = m.group(2)
        if end in ("", "??"):
            continue
        if not best or to_sec(end) > to_sec(best):
            best = end
    return best


def day_pages(rows):
    """这一天轴上出现过哪几个页（会话号）。"""
    out = []
    for row in rows:
        m = RE_LINE.match(row)
        if not m or is_marker(row):
            continue
        if m.group(3) not in out:
            out.append(m.group(3))
    return out


def row_span(line):
    """一行轴行占住的那一段时间：(起秒, 止秒)；止写成 ?? 或空时给 None。记号不算。"""
    m = RE_LINE.match(line)
    if not m or is_marker(line):
        return None
    end = m.group(2)
    return (to_sec(m.group(1)), None if end in ("", "??") else to_sec(end))


def qualify(raw, sid, start):
    """写轴的资格：四格（木木 2026-11-07 00:36 定，判序不许换）。

    只看**本页**（同一个会话号）占过的地：别的页在一个时段里写，是双绘范，不挡。

    一、2026-11-18 撤「时间窗覆盖判定」（木木活儿单第十四条）：不再拿本页某一行
       [起,止) 去判「起点落没落在别人的窗口里」。重叠只剩四格那一问——这对刀（这一段）
       走过没有——由 写一段 按硬键（天 + 段起毫秒 + 会话号）回答；真撞上的重叠由位置闸
       （验金字塔）在落盘前拒，这里不再另立一道。
    二、前面有（本页有行的止 <= 起点）、后面没东西：老壳回来了，接着往下写（追加）。
    三、后面有：补轴。止 = 后面那行的起，**不许**拿现在当止。
       2026-11-16 19:33 木木批号后改：原来「前后都有」判「回老壳」拒 5，现在一律补轴。
       道理是他 2026-11-14 03:15 那条——草稿里的料就是让你写成正文的，空档里那一段
       从来没落过，它就是该补的那一段。而「回老壳」在压缩链上天生就是这种形状：
       一段尾巴要等脑壳守到线、强制压缩之后才回来落，落的时候本页后面已经有人写了。
       拒它，那口空档就永远空着（照抄 写轴\__init__.py:412-416 的判法）。
    四、前后都没有：新页，叠加，放行。

    跨零点（复审 2026-11-07 01:48 抓的真洞）：`23:50-00:31` 这种行的止小于起，
    按原样比，落在里面的起点拦不住、写在它前面的补轴又被判成回老壳永久落不了盘。
    所以止早于起的一律折算 +86400；起点也跟着出两种读法（今天这一格 / 过了零点之后的次日），
    次日那种读法只在「本页确实有行跨过零点、起点又在凌晨」时才成立。
    任何一种读法判成覆盖，都直接拒 —— 覆盖没有商量余地。

    返回 (mode, code, why, hint, end_fix)。mode ∈ replay / new / append / backfill / refuse；
    end_fix 只在 backfill 里有值（这一段该写到几点为止）。

    2026-11-07 22:32 木木定：**放行只有这一道门，不许有第二道。**
    原来另有一个 slot_guard（落笔守卫）也判「起点早于本页最后止 → 拒」，那把枪已经删掉——
    它跟四格判的是同一件事却判得更死：补轴（backfill）的起点天生早于本页最后止，
    在它眼里全是「覆盖」，一律拒，于是 backfill 从建仓到现在一次都没进来过。
    钟索引（clock-index）只提供时间戳，是**原料**，不判定、不放行、不拦。

    2026-11-19 认号改造 T9 补一句，只改注释、行为一个字不动：这里判的是**位置**
    （本页谁压谁）。**身份自洽**（一天一个号、一段一个号、一段只落一次）由
    `共用册\轴门.查身份` 管，在 写正本 的位置关里过——两件事别混，也别在这里补第二道。
    """
    # 起点为空 = sanitize 没算出起点（2026-11-07 02:25：不再回落 00:00，就可能是空串）。
    # 这里当场拒（码 8），fail-closed：拿 00:00 顶上等于往轴上写一个假的时间点。
    if not start:
        return ("refuse", 8, "起点是空的：sanitize 没算出这一段从哪儿起",
                "先看账本那天最后一行读得出来没有（带日期前缀的行也算），再重跑 sanitize", None)
    start_sec = to_sec(start)
    own = []
    for line in raw:
        m = RE_LINE.match(line)
        sp = row_span(line)
        if sp and m and m.group(3) == sid:
            s, e = sp
            if e is not None and e < s:
                e += 86400  # 止归次日，按连续时间比
            own.append((s, e))
    reads = [start_sec]
    if start_sec < 12 * 3600 and any(e is not None and e > 86400 for _s, e in own):
        reads.append(start_sec + 86400)  # 次日那种读法
    picked = ("new", 0, "", "", None)
    for at in reads:
        picked = _judge(own, at, start)  # 后一种读法（次日）覆盖前一种
    return picked


def _judge(own, at, start):
    """按一个具体起点，判它是四格里的哪一格。own 里的止已经折算过跨零点。

    2026-11-18 撤「时间窗覆盖判定」（木木活儿单第十四条）：这里不再拿人拍的
    [起,止) 窗口判「起点落没落在别人的段里」。重叠只剩四格那一问——这对刀（这一段）
    走过没有——由 写一段 按硬键（天 + 段起毫秒 + 会话号）回答；真撞上的重叠由位置闸
    （验金字塔）在落盘前拒。这里只按前后有没有已落的地，判追加/补轴/新页。
    """
    before = [e for s, e in own if e is not None and e <= at]
    after = [s for s, e in own if s > at]
    if before and after and at > max(before):
        # 2026-11-16 19:33 批号：原来这里判回老壳拒 5，改成补轴。
        # 回老壳的形状就是「前面已收在轴上、后面还有一段」——压缩之后回来的尾巴天生这样，
        # 拒一次那口空档就永远不落正本（账上留结不掉的「判断不了」）。
        # 止由轴上后一行给，不是现在；判法照抄 写轴\__init__.py:412-416（木木 2026-11-14 03:15）。
        # 注意起点正好接在本页最后止上（at == max(before)）走下面的追加，不算回老壳。
        return ("backfill", 0, "",
                "补轴：止由轴给 %s，不是现在" % hm(min(after)), min(after))
    if before:
        return ("append", 0, "", "", None)
    if after:
        return ("backfill", 0, "",
                "补轴：止由轴给 %s，不是现在" % hm(min(after)), min(after))
    return ("new", 0, "", "", None)


def _本页重叠(行们, sid, 起, 止=None):
    """本页（同一会话号）这一行跟已落行撞不撞；只给 cmd_check 和 断段补行这两处用。

    2026-11-18 第十四条复审：qualify 撤掉「拿人拍时间窗判覆盖」之后，检查模式和断段补行
    这两个下游各自还要报重叠——检查模式不许安静放过、断段补行不许 append 进已占的地。
    判据就放在这两个调用点手边，**不挂回 qualify**，也不是新的一道门。

    止 给 None：只看「起」落没落在别人窗口里（cmd_check 手里只有起点）。
    止 给了：两段 [起,止) 相交（断段补行手里有整行）。
    跨零点按 +86400 折算，凌晨起点再按次日读一次（跟 qualify 老口径一致）；
    同一把键（同起点同会话）不算撞——调用方已经用 find_key 排除了重投。
    返回撞上的那一行原文；没撞给 ""。
    """
    try:
        起秒 = to_sec(起)
    except (AttributeError, TypeError, ValueError):
        return ""
    止秒 = None
    if 止 not in (None, "", "??"):
        try:
            止秒 = to_sec(止)
        except (AttributeError, TypeError, ValueError):
            止秒 = None
        if 止秒 is not None and 止秒 < 起秒:
            止秒 += 86400
    for line in 行们:
        m = RE_LINE.match(line)
        sp = row_span(line)
        if not m or not sp or m.group(3) != sid:
            continue
        s, e = sp
        if e is None:
            continue
        if e < s:
            e += 86400
        reads = [(起秒, 止秒)]
        if 起秒 < 12 * 3600 and e > 86400:
            reads.append((起秒 + 86400, None if 止秒 is None else 止秒 + 86400))
        for a, b in reads:
            if b is None:
                if s < a < e:
                    return line
            elif s < b and a < e:
                return line
    return ""


def _并断段尾行(axis, tail, sid, cwd, day):
    """把断段补行合进正本；撞上已结账 / 已占的窗口就只跳这一行，并记 note_skip。

    2026-11-18 第十四条复审（洞三）：这里的「跳过」不是放行，是「这一行不写」；
    到线之后没有人回头读 stdout（见 note_skip :1755 的教训），所以跳过必须上账：
    天、起止、会话、为什么跳，一样都不许省。
    """
    写了, 跳过 = [], []
    for _s2, _l2 in tail:
        _止2 = (row_span(_l2) or (None, None))[1]
        _尾 = hms(_止2) if _止2 is not None else "?"
        _k, _m2 = find_key(axis, _s2, sid)
        if _k >= 0 and banked_ok(_m2):
            _因 = ("断段补行跳过：正本这一段已经写过了（天 %s，起止 %s-%s，会话 %s）"
                   % (day, _s2, _尾, sid))
            说("LAND 断段跳过 %s（正本这一段已经写过了）" % _s2)
            note_skip(cwd, day, sid, _s2, _因)
            跳过.append((_s2, _因))
            continue
        if _k < 0 and _本页重叠(axis, sid, _s2, _止2):
            # qualify 不再拿时间窗判覆盖，断段补行得自己看这一行的 [起,止) 有没有跟本页
            # 已落行相交——相交就跳过这一行，别 append 进已占的地（也不能整趟拒）。
            _因 = ("断段补行跳过：本页在这一段的窗口里已经有地了，不插进去"
                   "（天 %s，起止 %s-%s，会话 %s）" % (day, _s2, _尾, sid))
            说("LAND 断段跳过 %s（本页在这一段的窗口里已经有地了，不插进去）" % _s2)
            note_skip(cwd, day, sid, _s2, _因)
            跳过.append((_s2, _因))
            continue
        if _k >= 0:
            axis[_k] = _l2
        else:
            axis.append(_l2)
        写了.append((_s2, _l2))
    return lay_rows(axis), 写了, 跳过


def hm(sec):
    """秒 → HH:MM（守卫提示里用，秒不往提示里塞）。"""
    if sec is None:
        return ""
    sec = int(sec) % 86400
    return "%02d:%02d" % (sec // 3600, (sec % 3600) // 60)


def next_start(day_rows, sid, old_end, old_start, cwd=None, day=None):
    """新一行的起点：接在**本页自己的**最晚止上。

    2026-11-07 22:40 改（补轴被顶死的根因）：原来这里不分会话，取「当天最晚的止」，
    理由是「跨壳时接本会话旧行止会把两段压在一起」。那个理由防错了东西——
    真正会撞的只有**同一页**（qualify 只看本页，双绘范是允许的），而代价是：
    本页结到 10:00、别的会话跑到 15:00 时，本段起点被顶成 15:00，10:00-15:00 这段
    本页的话永远补不进来；本页一行都没有时更糟，起点直接是「现在」，一段早上八点的
    对话会被盖章成晚上十点。四格里的 backfill（往前补）因此从来没有输入过
    （state/ 里 0 条 backfill 记录，从建仓到现在一次都没触发）。

    现在只认本页：别的会话跑到哪儿与本页无关。撞旧起点（零长度段）或正本已有同键时，
    再从那里按秒往后推一格。"""
    latest = old_end if old_end not in ("", "??") else ""
    for row in day_rows:
        m = RE_LINE.match(row)
        if not m or m.group(2) in ("", "??"):
            continue
        if m.group(3) != sid:
            continue  # 别的页占的地不算本页的边界（原来缺这一行，起点才会被顶到别人后面）
        if is_marker(row):
            continue  # 记号带的「止」不是段边界
        if not latest or to_sec(m.group(2)) > to_sec(latest):
            latest = m.group(2)
    # 钟索引：起点 = 最后止之后的第一拍（人真的又说话了），不是「现在」也不是秒推。
    # 索引读不到、后面没拍、或者那一拍正好就是旧起点那一分钟（撞键）→ 落到下面老路。
    ctx = clock_setup(cwd, sid, day)
    cand = clock_next_hms(ctx, latest) if latest else clock_first_hms(ctx)
    if cand and norm_start(cand) != norm_start(old_start):
        j, _ = find_norm(day_rows, cand, sid)
        if j < 0:
            return cand
    latest = latest or now_hms()
    if norm_start(latest) != norm_start(old_start):
        j, _ = find_norm(day_rows, latest, sid)
        if j < 0:
            return latest
    base = datetime.datetime.combine(datetime.date.today(), datetime.time()) + datetime.timedelta(seconds=to_sec(latest))
    for k in range(1, 120):
        stamp = (base + datetime.timedelta(seconds=k)).strftime("%H:%M:%S")
        if norm_start(stamp) == norm_start(old_start):
            continue
        j, _ = find_norm(day_rows, stamp, sid)
        if j < 0:
            return stamp
    return base.strftime("%H:%M:%S")


def _按正本补起(start, raw, sid, cwd, day):
    """草稿是暂存箱，落完那几行就搬走了 —— 它记不得上一段止在哪。

    2026-11-12 07:02 现的原形：06:10 那段刚落进正本、草稿里那行也搬走了，草稿最后一个止退回
    05:11 那行的 06:10:05，于是 check 和 land 一起把「本段起点」算成 06:10:05——指到一段
    已经落好的地上，check 永远报 MISSING，下一次压缩会照着这把旧键重写一遍。
    正本比草稿晚，就以正本本页最后那一行的止为准，取它后面第一拍（跟「空草稿」那条同一条路）。
    """
    if not start:
        return start
    end = own_last_end(raw, sid)
    if not end or end == "??":
        return start
    try:
        if to_sec(end) <= to_sec(start):
            return start
    except Exception:  # noqa: BLE001 —— 时间解析不了就照旧走，不在这儿另立门
        return start
    return clock_next_hms(clock_setup(cwd, sid, day), end) or start


# 页后回填的另一半（木木 2026-11-20 第二件）：land 闭合那一刻页还没切，写不到真末；
# 这一段要是页先于 land 存在（补轴场景），起止直接抄页头。`_页根` 是给桩测指页根的口子
# （生产里永远 None：只查生产页根，且只有轴根是生产正本时才查）。
_页根 = None


def _绝对毫(天, 起字):
    """「天 + HH:MM[:SS]」→ 绝对毫秒。天由调用方给对（跨零点时是段起那天）。"""
    秒 = to_sec(str(起字))
    底 = datetime.datetime.strptime(str(天), "%Y-%m-%d").replace(tzinfo=_TZ8)
    return int((底 + datetime.timedelta(seconds=秒)).timestamp() * 1000)


def _页头起止(目录天, 起毫, 会话, 轴路=None):
    """这一段已经切出页了吗？→ ({"起","止","起秒","止秒","差","目录"} 或 None, 话)。只读。

    2026-12-04 第一刀拆参：`目录天` 只用于页索引（归属目录），`起毫` 是目标的绝对毫秒
    （只在交 _找页 时转秒一次）。原来同一个天既查目录又拼起点，跨日就错。

    页在的判据、容忍、同秒双页（宁可不认）全在 写轴._找页 那一处，这里只管门禁：
    只有轴根是生产正本才查页——切页/写轴的桩测拿的是临时轴根，绝不能拿真页去顶桩测
    那几行的时间（真页 11-20 04:11:19 离写轴桩 04:16:05 只差 286 秒，正好在 300 秒容忍里）。
    """
    根 = _页根
    if 根 is None:
        try:
            应 = os.path.join(str(_共用.调("轴")), "正本")
            实 = os.path.dirname(os.path.dirname(os.path.abspath(轴路))) if 轴路 else ""
        except Exception as e:  # noqa: BLE001 —— 判不出门禁就不查页，绝不猜
            return None, "生产轴根问不到（%s），没查页" % e
        if not 实 or os.path.normcase(实) != os.path.normcase(os.path.abspath(应)):
            return None, "轴根不是生产正本，没查页"
    try:
        from 模块 import 写轴 as _写轴包  # 函数内 import：写轴包 import 本文件，顶层会绕回来
        起秒 = int(起毫) // 1000
        return _写轴包._找页(目录天, 起秒, 会话, 根=根)
    except Exception as e:  # noqa: BLE001 —— 页这一半出事绝不把 land 带崩
        return None, "页那一半没跑通（%s），没查页" % e


def current_start(lines, sid, now_sec=None, day_rows=None, cwd=None, day=None):
    """本段起点：最后一行还是本会话的「未收尾」状态 → 它的起点；否则取已有最大「止」。

    未收尾有两种：带草图记号/缺字段；或者刚写完（12 分钟内）——模型忘了写草图记号时，
    靠这条兜住，避免同一段被写成两根。

    day_rows（正本，可缺省）多判一条：这一段已经结过账、正本上有整行、而工作件这次写的是
    新东西 → 返回旧行那个止，另起一行只指向旧的，绝不认回旧键去覆盖。重试（正文没变）
    不触发，照旧更新同一行。只多认一件事：新格式的起点带秒，认键按原文那一串返回，
    否则 upsert 永远认领不到自己刚写的那一行。"""
    legacy = _legacy_start(lines, sid, now_sec, cwd, day)
    if cwd:
        rows = day_rows
        if rows is None:
            rows = read_lines(paths(cwd, day or datetime.date.today().isoformat())["day"])
        end = own_last_end(rows, sid)
        ctx = clock_setup(cwd, sid, day)
        if not legacy:
            # 工作件一条都没有（新的一段，或空壳刚醒过来）：起点接在**本页今天最后止**之后的
            # 第一拍；本页今天还没有行，才取本会话最早那一拍。正本要算进来 —— 只看工作件的话，
            # 起点会早于本页已经占过的地，四格只会判「覆盖」，那一整天就再也长不出新行。
            legacy = (clock_next_hms(ctx, end) if end else clock_first_hms(ctx)) or ""
        elif end and to_sec(legacy) <= to_sec(end):
            # 2026-11-15 11:46（木木：起点不许取到已经落过的那块地上）：
            # 工作件只是参考件，里面可能留着一根早被人认领的空桩——今天那根 `- E 07:51:37-??`，
            # 那块地正本上早就是 H 07:51-08:31:13 了。拿桩的起点去判齐、去写欠账，
            # 起点就落进已落的那一行里：四格只会判「覆盖」，欠账也会记成一个假时段
            # （11:32 那条 07:51:37-11:33:26 就是这么来的，底下 H/Z/E 早就写到 09:50 了）。
            # 起点永远只能接在正本本页最后止之后；桩的起点不比它晚，就按正本重算。
            legacy = (clock_next_hms(ctx, end) if end else legacy) or legacy
    full = legacy_full_start(lines, sid, legacy)
    if day_rows is not None:
        hit = written_record(datetime.date.today().isoformat(), sid, lines, day_rows, full)
        if hit:
            return next_start(day_rows, sid, hit[0], full, cwd, day)
    if lines:
        m = RE_LINE.match(lines[-1])
        if m and m.group(3) == sid:
            head = start_head(lines[-1])
            # 2026-11-07 04:46（本段被跳过、闸判缺轴的根因）：
            # 这一段「原文起点带秒」只在**同一分钟**时才可以顶替 legacy —— 那时它只是把 legacy
            # 补到秒（RE_LINE 只截到分钟），upsert 才认领得到自己刚写的那一行，这是原意。
            # 老写法是无条件 `head != m.group(1)` 就返回 head：最后一行已经结好账（02:28:15-03:32）时，
            # legacy 是它的**止**（03:32）= 本段真正的起点，head 却是它的**起**（02:28:15）——
            # 两个不是同一分钟，却照样被 head 顶掉，于是 sanitize / check / land 全把「上一段」当成本段：
            # check 判上一段 COMPLETE → 插件报 already-complete → 这一段（04:18 起）一个字没写、
            # 那一格也没叫醒；闸按真起点 04:18 去核，自然判缺轴、缺样硬放行。
            # 比「同一分钟」而不用 norm_start（带秒 vs 补 :00 会判不等）：head 只是把 legacy
            # 补到秒，分钟必须一样才算同一行；分钟不同就是上一段，绝不顶掉 legacy。
            if head and legacy and head[:5] == legacy[:5]:
                return head
    return legacy


def same_key(line, start, sid):
    """这一行是不是「同一个起点 + 同一个会话号」那把键。

    比到秒（复审 2026-11-07 01:48 抓的洞）：老写法用 RE_LINE 截出来的 `HH:MM` 去比，
    于是 `06:57` 和 `06:57:11` 被当成同一把键，落 06:57 时会把 06:57:11 那行当重复删掉。"""
    m = RE_LINE.match(line)
    if not m or m.group(3) != sid:
        return False
    return norm_start(start_head(line) or m.group(1)) == norm_start(start)


def key_rows(lines, start, sid):
    """同键的所有行号：同一段被抄成两行时不止一个。"""
    return [i for i, line in enumerate(lines) if same_key(line, start, sid)]


def is_marker(line):
    """程序自己写的「没落进正本」记号，不是模型写的正文。

    只认前缀 `AXIS-MISSING`，不认整句：2026-11-06 23:27 改了后半句文案
    （旧文案「叫醒模型也没成功」是程序并不知道的因果，WB 复审当场点掉），
    盘上还留着旧文案的行，认整句会让它们变成「正文」。"""
    return "AXIS-MISSING" in line


def find_key(lines, start, sid):
    """按「起点时间 + 会话号」认领，返回 (index, match)。

    起点带秒的新行按原文认；老行（HH:MM）照旧按 RE_LINE 截出来的起点认。
    同键有两行时（记号与正文并存、或者同一段被抄了两遍），取最后一行**带正文的**：
    追加写在后面，越靠后越新；记号永远让位给正文 —— 一个「没写」的记号
    绝不许顶掉同段已经写好的那一行（2026-11-06 23:20 就是这么丢掉 22:30 那行的）。"""
    rows = key_rows(lines, start, sid)
    if not rows:
        return -1, None
    solid = [i for i in rows if not is_marker(lines[i])]
    pick = solid[-1] if solid else rows[-1]
    return pick, RE_LINE.match(lines[pick])


def find_label(lines, sid, label):
    """按「同一天 + 同一会话 + 同号」认行（2026-11-12 05:50 加：段号）。

    号优先；没有号的老行不走这里，退回 find_key 的「起点 + 会话号」。
    宽容（木木 2026-11-12 05:52 定）：号重复、号写错、号跳号都不当错误，也不整趟拒写 ——
    号认不唯一就返回「认不到」，交回调用方按起点认；号只是方便，不是新的门。
    同号只有一行时取那一行（有正文的行优先于 AXIS-MISSING 记号）。"""
    if not label:
        return -1, None
    rows = []
    for i, line in enumerate(lines):
        m = RE_LINE.match(line)
        if m and m.group(3) == sid and read_label(line) == label:
            rows.append(i)
    if not rows:
        return -1, None
    solid = [i for i in rows if not is_marker(lines[i])]
    if len(solid) > 1:
        return -1, None  # 同一天同一会话同号不止一行：不猜，退回起点认
    pick = solid[0] if solid else rows[-1]
    return pick, RE_LINE.match(lines[pick])


def _upsert_行们(行们, line, start, sid):
    """把一行并进内存里的这份草稿：认领到就换那一行，没认领到才追加（不落盘）。

    2026-11-27 22:39 木木拆细的那件：草稿只有一种写法——整份读出来、内存里改、整份写回去。
    所以「覆盖还是新增」只能是**那一次整份写**里 find_key 认没认到，不跨三次压缩累计。
    这条路只改传进来的表，落盘由调用方一次 write_text 完成（同一份草稿一秒只该写一次）。
    """
    i, _ = find_key(行们, start, sid)
    if i >= 0:
        行们[i] = line
    else:
        行们.append(line)
    return 行们


def upsert(seg_path, line, start, sid):
    """同一段只占一行：认领到就覆盖那一行，没认领到才追加。"""
    lines = read_lines(seg_path)
    write_text(seg_path, "\n".join(_upsert_行们(lines, line, start, sid)) + "\n")


def build_line(start, end, sid, fields, used, reason, label=""):
    # 2026-11-12 05:50 加：段号。label 可选，老调用方不传就照旧出一行没有号的老格式。
    head = "- %s%s-%s [%s]" % ((label + " ") if label else "", start, end, sid)
    parts = []
    did, chat, stop = clean(fields.get("did", "")), clean(fields.get("chat", "")), clean(fields.get("stop", ""))
    state = clean(fields.get("state", ""))
    if did:
        parts.append(FIELD_DID + did)
    if chat:
        parts.append(FIELD_CHAT + chat)
    if stop:
        parts.append(FIELD_STOP + stop)
    if state:
        parts.append(FIELD_STATE + state)
    if used:
        parts.append("用量：~%s tokens" % used)
    if reason:
        parts.append("缘由：%s" % reason)
    return head + (" " + "｜".join(parts) if parts else "")


def extract_debt(raw_lines):
    """取出欠账区（从「## 欠账」到第一行轴行之前），原样保留。"""
    out = []
    on = False
    for line in raw_lines:
        if line.startswith("## 欠账"):
            on = True
            out.append(line)
            continue
        if on:
            if RE_LINE.match(line):
                break
            out.append(line)
    while out and not out[-1].strip():
        out.pop()
    return out


def upsert_debt(lines, entry_start, entry_end, sid, degree, origin_hint, day):
    """欠账条目按（日期+起点分钟+会话号）覆盖；补过的（[x]）不动。

    2026-11-11 05:05：起点的秒不参与比较。同一条段，check 给的起点可能带秒、我后来写
    的可能只到分钟，拿整串比会认成两条、于是叠出假债；一段一分钟就一格，按分钟认不会错配。
    2026-12-05 外审洞四：这把键里必须带日期。`day` 以前只进了格式化，于是 12-03 和 12-04
    同一钟点的两条债被当成同一条：汇总 `轴.md` 后写的盖掉先写的，旧日 `[x]` 还会把新日的
    `[ ]` 吞掉。现在 key = (日期, 起点分钟, 会话号)，同一日/同段内分钟兼容照旧，跨日绝不合并。
    「怎么补」那两行附属文本也跟着所更新的那一笔走：更新条目时只换紧跟着的 `怎么补：` 行。
    """
    key = (day, (entry_start or "")[:5], sid)
    kept, done = [], False
    i = 0
    while i < len(lines):
        line = lines[i]
        m = RE_DEBT.match(line)
        if m and (m.group(1), m.group(2)[:5], m.group(4)) == key:
            done = True
            if line.startswith("- [x]"):
                # 补过的旧债不动（连它的附属文本一起原样留着）
                kept.append(line)
                i += 1
                continue
            kept.append(build_debt(day, entry_start, entry_end, sid, degree, origin_hint, False))
            i += 1
            # 附属文本紧跟着这一笔：只把「怎么补：」换成这次指向的原件，其余缩进行不动
            while i < len(lines) and lines[i].startswith(INDENT) and lines[i].strip():
                if lines[i].strip().startswith("怎么补："):
                    kept.append(INDENT + "怎么补：先看 %s 那份切好的原件；没有才回会话日志。"
                                % origin_hint)
                else:
                    kept.append(lines[i])
                i += 1
            continue
        kept.append(line)
        i += 1
    if not done:
        kept.append(build_debt(day, entry_start, entry_end, sid, degree, origin_hint, False))
        kept.append(INDENT + "怎么补：先看 %s 那份切好的原件；没有才回会话日志。" % origin_hint)
        kept.append(INDENT + "补完把这条改成 [x]，别删。")
    return kept


INDENT = "      "


def settle_debt(lines, day, start, sid):
    """land 把这一段的轴行铺进正本之后，顺手把欠账区里同一把键还挂着 `[ ]` 的那条划成 `[x]`。

    不划就是假债：check 判不出齐、先写一条欠账，模型随后把三栏写全、land 成功，可那条欠账
    没人结 —— 下一个我读到「只有草稿没定稿」，回原文重查一遍才发现是假的。
    2026-11-11 05:05 抓到的三条全是这么来的（木木的规矩：量具假阳性优先于文书欠账）。
    只认「同一天 + 同一分钟 + 同一会话」；别的日子、别的会话一个字不碰。"""
    out, n = [], 0
    for line in lines:
        m = RE_DEBT.match(line)
        if (m and line.startswith("- [ ]") and m.group(1) == day
                and m.group(2)[:5] == (start or "")[:5] and m.group(4) == sid):
            line = "- [x]" + line[len("- [ ]"):] + "（%s 自动结：land 已把这一段铺进正本）" % day
            n += 1
        out.append(line)
    return out, n


def build_debt(day, start, end, sid, degree, origin_hint, checked):
    """写一条欠账。day 是**归属天**，由调用方一路传到底。

    2026-12-05 外审洞四：原来这里自己取 today，文件正确写到 12-03.md，条目里却写 12-05，
    settle_debt 按 day 比对认不回。操作时间 at 真要记就另起一格，不许再借条目日期。"""
    box = "[x]" if checked else "[ ]"
    return "- %s %s %s-%s [%s] 缺：%s" % (box, day, start, end, sid, degree)


def origin_sample_hint(cwd, day, start):
    """欠账里指的那份「切好的原件」路径（只给路径，不验证存在）。"""
    return ".dsh-switchman\\axis-work\\origin-samples\\%s-%s.md" % (day, start.replace(":", ""))


def _段行们(行们):
    """按 轴门 那把判行的尺（共用册\\轴门.RE_LINE）抓段行，顺序不动。

    欠账条（`- [ ] …`）、节标题、空行、表头都认不成段行，抓不到——欠账写只许动那些。
    """
    from 共用.册 import 轴门 as _轴门  # 函数内 import：本文件与共用册顶层的装法互不干扰
    return [行 for 行 in 行们 if _轴门.RE_LINE.match(行)]


def _留底钩造(谁):
    """改前留底的旁路 (路, 文) -> 说明；跟老 write_text 走 轴模块._原子写 时是同一个口径。

    留底失败只说一句，绝不挡主写入（轴模块 那边的老规矩）。
    """
    def _钩(路_, 文_):
        if _轴模块 is None:
            return "没留底（轴模块没读到）"
        try:
            根 = _轴模块._项目根(路_)
            if not (根 and _轴模块._要留底(根, 路_)):
                return "没留底（轴根不在场地里）"
            _轴模块._留底(路_, 文_, 谁=谁)
        except Exception as e:  # noqa: BLE001 —— 留底是旁路，失败不许挡主写入
            return "没留底（改前版本没记上：%s）" % e
        return "改前留底（axis/版本.jsonl）"
    return _钩


def _欠账写盘(path, day, 旧行们, 新行们, sid):
    """欠账这一笔落盘：只走 共用.调("写正本") 这一扇门（门房 → 四格 → 位置 → 数量）。

    口径是木木 2026-11-15 定的，判据一行都不许改：
      一、欠账写只许改**欠账区与表头**，段行一个字节都不许动。所以下面两道钩都不看
          别的，只认一件事：段行有没有变。表头（`N 段` 那句）照旧交给入口的数量守卫
          按实际段行重算——它只改那个数字，改的正是表头，这条口径允许。
      二、门房钩：拿本次要写的段行跟盘上旧文件的段行**逐行按顺序**比。一模一样才许进；
          多一行、少一行、改一个字都拒，理由照原话写。放在门房而不是四格，是因为
          「这份东西能不能进正本」这一关先过；到这里拒，正本一个字节都还没碰。
      三、「四格」在入口里是领证发号那一步。欠账写要是也去要号，就会给老段换号——
          可欠账写并没有新段要落。所以段行没变就原样返回（不发新号、不换号），
          真变了就拒（门房那关已经拦过一道，这是第二道，宁可拒两次也不许漏）。
      四、位置守卫 / 数量守卫由入口照常过，不为欠账开任何豁免：这一天本来就顶穿，
          欠账写照样被位置守卫拒。这是对的——拒了由入口自己往
          `.dsh-switchman\\state\\轴改动账.jsonl` 记一条「拒·<码>」，账上有痕就够了。

    path 是天正本 `<轴根>\\轴\\<天>.md`；返回 (码, 话)，码跟 写正本 同一张表。
    """
    旧段行 = _段行们(旧行们)

    def _房钩(天_, 行们_):
        """门房钩：段行逐行对不上就拒（不是「少写一点也能过」，是一个字节都不许碰）。"""
        if _段行们(行们_) == 旧段行:
            return True, "欠账写：段行 %d 行跟盘上逐行一致（会话 %s）" % (
                len(旧段行), sid or "无")
        return False, "欠账写不许顺手改段行（段行逐行对不上）"

    def _格钩(天_, 行们_, 回执_):
        """四格钩：段行没变就原样返回；位置守卫退回来重领证时同样不换号，只能许或拒。"""
        if _段行们(行们_) != 旧段行:
            return False, list(行们_), "欠账写不许顺手改段行（段行逐行对不上）"
        return True, list(行们_), "欠账写：段行没变，号照旧（不发新号、不换号）"

    轴根 = os.path.dirname(os.path.dirname(path))
    结果 = {}
    码, 话 = _共用.调("写正本", day, 新行们, 缘由="欠账", 轴根=轴根,
                      留底=_留底钩造("axis-at-compact.py:欠账"), 结果=结果,
                      门房=_房钩, 四格=_格钩)
    # 入口那几句话里不一定带关名（因是拼在 因 里的），这里把过的那几关按名字补到话尾，
    # 好让 cmd_debt 一句话就能说出「过到哪一关 / 被哪一关挡下」。
    关们 = [str(一.get("关") or "") for 一 in (结果.get("回执") or []) if isinstance(一, dict)]
    if 关们:
        话 = "%s；过%d关（%s）" % (话, len(关们), "/".join(x for x in 关们 if x))
    return 码, 话


def _是天正本(path, day):
    """这份路是不是某一天的天正本（`…\\轴\\<天>.md`）。

    唯一入口只认 `<轴根>\\轴\\<天>.md` 这一种形状（共用册\\轴写.py 文件头写着「不碰轴.md」），
    汇总页 `正本\\轴.md` 不在它的范围里，认出来别拿它当天的路去写。
    """
    return (os.path.basename(path) == "%s.md" % day
            and os.path.basename(os.path.dirname(os.path.abspath(path))) == "轴")


def write_debt_block(path, day, start, end, sid, degree, cwd):
    """只换欠账区，别的字节一个不动（2026-11-12 06:30 木木定）。

    老写法把整篇重写成「标题 + 欠账块 + 文件里所有轴行平铺」：`## 2026-11-06` 这类
    节标题、空行、目录行全丢；之后 铺主轴 找不到自己的节就在末尾补一个，早先平铺的
    轴行全归到第一个节名下 —— 汇总轴 `正本\\轴.md` 11-06 一节压着 48 行、跟日文件
    对不上，根子就在这一下。文件头（`# 轴 · …` 与 `N 段` 那两行）也保持原样，
    不再按当前天数/段数重算。

    2026-11-15 收口：天正本这一份不再自己 write_text，改走唯一入口（见 _欠账写盘）；
    汇总页 `正本\\轴.md` 不是天正本、入口明文不管它，照老口径原样写（跟 铺主轴 同一路）。
    返回 (码, 话)：码 0=写成，别的见 写正本 那张码表；汇总页那一趟固定回 0。
    """
    lines = read_text(path).splitlines()
    hint = origin_sample_hint(cwd, day, start)
    s = -1
    for k, l in enumerate(lines):
        if l.startswith("## 欠账"):
            s = k
            break
    if s < 0:
        # 没有欠账区：插在文件头之后（第一条轴行之前；一条轴行都没有就插在末尾）
        s = len(lines)
        for k, l in enumerate(lines):
            if RE_LINE.match(l):
                s = k
                break
        e, raw_body = s, []
    else:
        # 欠账区的止：从 s+1 往后，碰到第一行轴行、或者第一个节标题就停（`## 欠账` 自己那行不算）
        e = s + 1
        while e < len(lines) and not (RE_LINE.match(lines[e]) or lines[e].startswith("## ")):
            e += 1
        raw_body = lines[s + 1:e]
    body = [l for l in raw_body if not l.startswith(DEBT_HEAD)]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    body = upsert_debt(body, start, end, sid, degree, hint, day)
    block = [DEBT_HEAD, ""] + body
    out = lines[:s] + block + [""] + lines[e:]
    if not _是天正本(path, day):
        # 汇总页（正本\轴.md）：唯一入口只认 <轴根>\轴\<天>.md，这一份照老口径写。
        # 它不是「一天的轴」，段行横跨好几天、谁也判不了位置，硬塞给入口会被位置守卫
        # 按天的尺误杀；视图由 flush_views 从它刷。
        write_text(path, "\n".join(out).rstrip("\n") + "\n", 谁="axis-at-compact.py:欠账")
        return 0, "汇总页照老口径写（不是天正本，唯一入口不管它）"
    return _欠账写盘(path, day, lines, out, sid)


def _钟秒(毫):
    """毫秒 → 本地 HH:MM:SS（轴行键只到秒）。"""
    return datetime.datetime.fromtimestamp(int(毫) / 1000).strftime("%H:%M:%S")


def _本段目标(cwd, sid, 起点字="", 起点毫=None):
    """第一刀：这一段从哪儿起，只问钟索引（本壳上一把刀的 start；没压过是壳首）。

    2026-12-05 外审洞一：**非工作区与依赖故障分状态**，不再一律回 {}。
    以前 {} 同时代表「不是工作区」和「钟装不上」，调用方只能按真值放行——
    临时根里确有 .dsh-switchman\\v3、只是 `_clock()` 加载失败时，事实口就回 {}，
    check 于是拿今天查轴、把今天已有同钟点的行报成 COMPLETE。现在：
      · 非工作区 → {"状态": "非工作区"}，只有明确的这条才允许走旧接口；
      · 钟装不上/没有 本段 接口 → {"状态": "依赖不可用"}，生产结构下一律「判断不了」；
      · 本段() 抛异常/没回表 → {"状态": "异常"}，同样判断不了。
    2026-12-04 跨日起点补口：调用方手里只有 HH:MM:SS（没有日期）时把钟点交进来，
    走钟索引的「按钟点找唯一的界」——跨日那一段的起是昨天的钟点，不能被当成今天。
    2026-12-05 外审洞一：跑() 已经认出绝对毫秒，就别再降成钟点（同壳两天同一钟点会不唯一）。
    起点毫 优先走 `本段(已定起=起点毫)`；起点字 仍走 `已定字`（人手补历史段时用它）。
    """
    if 起点字 and 起点毫 is not None:
        raise ValueError("_本段目标：起点字（钟点）和 起点毫（绝对毫秒）只能给一个")
    # 2026-12-04：桩测/临时根不问钟索引——它会读生产会话根，把真数据带进夹具。
    # 门禁照 _页头起止 那一套：根里没有 .dsh-switchman\v3 就当不是生产工作区。
    if not os.path.isdir(os.path.join(str(cwd), ".dsh-switchman", "v3")):
        return {"状态": "非工作区",
                "原因": "根里没有 .dsh-switchman\\v3，不当生产工作区"}
    m = _clock()
    if not m or not hasattr(m, "本段"):
        return {"状态": "依赖不可用",
                "原因": "钟索引加载失败或没有 本段 接口"}
    try:
        if 起点毫 is not None:
            r = m.本段(cwd, sid, int(datetime.datetime.now().timestamp() * 1000),
                       已定起=起点毫)
        else:
            r = m.本段(cwd, sid, int(datetime.datetime.now().timestamp() * 1000),
                       已定字=起点字 or None)
    except Exception as e:  # noqa: BLE001 —— 读不到要如实回报，不许退回旧猜
        return {"状态": "异常", "原因": "%s: %s" % (type(e).__name__, e)}
    if not isinstance(r, dict):
        return {"状态": "异常", "原因": "本段() 没回表：%r" % (r,)}
    w = r.get("window") or {}
    s = r.get("status") or {}
    return {"状态": s.get("状态") or "", "起": w.get("起"), "止": w.get("止"),
            "真末": w.get("真末"), "归属天": w.get("归属天") or "",
            "原因": s.get("失败原因") or ""}


def _目标认(目):
    """这一段的目标是不是真的认出来了（已认 + 有绝对起）。"""
    return bool(目) and 目.get("状态") == "已认" and bool(目.get("起"))


def _非工作区(目):
    """明确是「根里没有 .dsh-switchman\\v3」——只有这一条可以走旧接口。"""
    return bool(目) and 目.get("状态") == "非工作区"


def _双起点(start_arg, start_ms):
    """--start（钟点）和 --start-ms（绝对毫秒）同时给：混两把目标，入口直接拒。"""
    return bool(start_arg) and start_ms is not None


def _判不了就记(cwd, 动作, sid, start_arg, 目):
    """目标不是「已认」、或者归属天是空的：记一条可追溯欠账，说一句人话，回 2。

    2026-12-05 外审洞二：check/land/debt 以前只在「已认」时才调日期，失败就悄悄拿 today
    往下走——事实口明明报「不唯一」，check 仍用今天查轴，把今天同钟点的行报成 COMPLETE；
    debt 也照落今天。这里把「判断不了」当终止：return 2 = 别等这一趟，不是拦住压缩。
    kind 写清是哪一种（外审洞二）：无目标 / 目标不唯一 / 归属天空。
    """
    状 = 目.get("状态") or ""
    起 = 目.get("起")
    天 = 目.get("归属天") or ""
    if 状 != "已认" or not 起:
        kind = "目标不唯一" if 状 == "身份不唯一" else "无目标"
    else:
        kind = "归属天空"
    原因 = 目.get("原因") or 状 or "目标读不到"
    话 = "%s 判断不了（%s）：%s；不拿今天顶，也不退回旧猜法" % (动作, kind, 原因)
    # 账上的键尽量留得出来：优先用调用方给的钟点，再退到刚认出的绝对起；天用归属天，
    # 归属天空就退到「起那天」——都不拿 today 顶。
    记起 = str(start_arg or "")
    if not 记起 and 起:
        记起 = _钟秒(起)
    if not 天 and 起:
        天 = datetime.datetime.fromtimestamp(起 / 1000).strftime("%Y-%m-%d")
    note_skip(cwd, 天, sid, 记起, 话, kind=kind)
    说(话)
    return 2


def cmd_sanitize(cwd, session, used, reason, start_arg="", start_ms=None):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    # 2026-12-05 外审洞三：两把目标不许同时给（一个钟点、一个绝对毫秒），入口就拒。
    if _双起点(start_arg, start_ms):
        说("SANITIZE 参数不对：--start 和 --start-ms 只能给一个（同时给会混两把目标）")
        return 2
    # 2026-11-15 07:57：空会话号到此为止，一个字都不写。
    # 原来空 sid 也往下走，认行认不出、起点算歪，会把草稿里当天那行刷掉
    # （07:55 手动敲到点没带会话号，就把 07:09 那行刷没了）。洗草稿只认「有号的这一趟」。
    if not sid:
        说("SANITIZE no-session 没会话号，这一趟不洗草稿")
        return 1
    # 2026-12-04 第一刀：工作件按「段起那天」找，正本仍按今天（归属天由 _归天 算）。
    # 11:58 建段、00:01 才提交的，草稿在昨天、正本看归属——两个日期不许共用一个 today。
    # 2026-12-04 跨日起点：显式给的 HH:MM:SS 原样交给钟索引（sanitize 自己不注入起点，
    # 到点那一趟不带 --start，行为跟以前一模一样）。
    # 2026-12-05 外审洞一：起点毫 优先（跑() 注入的绝对毫秒），起点字 仍给显式 --start 用。
    _目 = _本段目标(cwd, sid, start_arg or "", start_ms)
    _定位日 = day
    if _目.get("状态") == "已认" and _目.get("起"):
        _定位日 = datetime.datetime.fromtimestamp(_目["起"] / 1000).strftime("%Y-%m-%d")
        # 正本按归属天落（未关段 _归天 回起日；已关段按两边分钟多的一边），不再拿提交日顶着。
        if _目.get("归属天"):
            day = _目["归属天"]
    p = paths(cwd, day)
    if _定位日 != day:
        p["seg"] = paths(cwd, _定位日)["seg"]
    lines = read_lines(p["seg"])
    day_rows = read_lines(p["day"])
    # 2026-12-04 第一刀：段起只认钟索引给的目标（本壳上一把刀的 start）；读不到才退回旧路，
    # 而且旧路只用来认旧行，不许再定段（下一步把「认不到就判断不了」接上）。
    # 木木 2026-12-04 定：读不到就留空记欠账，不拿草稿/首拍/现在顶。sanitize 不再猜。
    if not (_目.get("状态") == "已认" and _目.get("起")):
        说("SANITIZE 判断不了 本段目标读不到（%s）：不洗草稿，也不拿草稿/首拍/现在顶"
          % (_目.get("原因") or _目.get("状态") or "未知"))
        return 2
    start = _钟秒(_目["起"])
    legacy_start = start
    legacy_full = legacy_full_start(lines, sid, legacy_start)
    hit = written_record(day, sid, lines, day_rows, legacy_full)
    # 2026-11-07 04:46：起点算不出来时**一个字都不写**。
    # 老写法会 upsert 一条 `- -?? [sid]`（起点是空串），那是一条 RE_LINE 都认不出的假行：
    # 谁都不认它，只会把工作件搅脏，下一趟还得靠人去删。空起点是「这一段判不了」的信号，
    # 交给调用方（插件）走欠账——那边现在也不再拿这种状态去 check 了。
    if not start:
        说("SANITIZE no-start 算不出这一段从哪儿起（不写假行）")
        return 1
    i, m = find_key(lines, start, sid)
    if is_no_dialog(m):
        # 合法空段（2026-11-07 木木定）：起止齐、三栏缺席是定稿，不许被这一趟改写成
        # 「有头无正文」的空行，也不许给它补三栏。这一次压缩属于它后面那一段，起点后移到它的止。
        start = next_start(lines, sid, m.group(2), start, cwd, day)
        i, m = find_key(lines, start, sid)
    if hit is not None:
        # 这一段写过了，而工作件这次写的是新东西：人回来了。
        # 旧行一个字不改（连止都不动），另起一行只指向它。
        # old_i<0 是「草稿里连那行都没了」：没有正文可搬，只落一行指向旧的，等模型来写正文。
        old_end, j, banked, old_i = hit
        if old_i >= 0:
            old_m = RE_LINE.match(lines[old_i])
            fields = parse_fields(old_m.group(4))  # 这次写的正文，改挂到新起点下
            lines[old_i] = day_rows[j]             # 正本那行原样写回
        else:
            fields = {}
        tip = "接着 %s–%s 那段，那一份不动" % (legacy_full, old_end)
        fields["did"] = (tip + "。" + fields.get("did", "")).strip("。 ")
        # 止点不拿「现在」（木木 2026-11-12 00:50）：取这一段范围内的末拍，切不了才回老路。
        _end = (钟末拍(clock_setup(cwd, sid, day), start, 段上界(day_rows, sid, start, cwd=cwd, day=day))
                or (_钟秒(_目["真末"]) if _目.get("真末") else ""))
        # 2026-11-12 05:50 加：段号。人回来另起的这一段是新段，先看它自己有没有号；
        # 没有就发一个。不沿用旧段那一个 —— 同一天同一会话里两个同号，land 会认错行。
        _label = read_label(lines[i]) if 0 <= i < len(lines) else ""
        _old_label = read_label(day_rows[j]) if 0 <= j < len(day_rows) else ""
        if not _label or _label == _old_label:
            _label = _排或老(lines + day_rows, day, sid, start)
        new_line = build_line(start, _end, sid, fields, used, reason, _label)
        # 2026-11-27 22:39：原来这里先 write_text 整份写一遍、紧接着 upsert 又读又写一遍，
        # 同一秒里草稿被整份写两次（第一遍白写）。合成一次：内存里并好这一行，整份写一回。
        _upsert_行们(lines, new_line, start, sid)
        write_text(p["seg"], "\n".join(lines) + "\n")
        说("SANITIZE split start=%s old=%s stop=%s" % (start, legacy_full, "yes" if fields.get("stop") else "no"))
        return 0
    if m is None:
        # 2026-11-12 05:50 加：段号。新段先发号，写进桩（`- A 05:11:47-?? [sid]`）。
        _label = _排或老(lines + day_rows, day, sid, start)
        upsert(p["seg"], "- %s%s-?? [%s]" % ((_label + " ") if _label else "", start, sid), start, sid)
        说("SANITIZE new start=%s" % start)
        return 0
    fields = parse_fields(m.group(4))
    # 2026-11-12 07:07（木木让查「为什么会有根桩把坑占住」，查到就是这一行）：
    # 到线时模型没写正文，草稿里只剩早先那根 `- 06:10:17-?? [sid]` 空桩。这一趟要是照样给它
    # 盖上止、补上用量，这根桩就变成「时间齐、有用量、没三栏」的行——看着像这一段写完了。
    # land 照它铺进正本、再照它占住箱子的轴格，那个坑就被占死，真行后来反倒进不去（还得批号去补）。
    # 所以：没有三栏正文就一个字都不动，让 `??` 留着 —— check 会一直报 INCOMPLETE，闸知道这一格缺。
    if not (fields.get("did") or fields.get("chat") or fields.get("stop")):
        说("SANITIZE 留着桩 start=%s（还没有三栏正文，不替它盖止）" % start)
        return 0
    # 2026-11-07 02:49（复审改判据）：止是不是定论，看**正本同键那一行**，不看账本。
    # 账本（轴结账.json）是缓存、一天一会话只存一格，槽会被后一段占掉、也会落后现实；
    # 只有「正本已经按这同一份正文结过账」才说明这一段的止是定论。
    # 以前每次压缩都盖成 now：正文一个字没变、正本也没跟着改，止却一路往后漂
    # （02:28 那次账本从 02:17 变 02:28:15、什么都没落盘，就是这么来的）。
    # 2026-12-04 第一刀第二刀：止默认取事实口的本段末拍（钟的开口），不再拿 now 顶。
    end = _钟秒(_目["真末"]) if _目.get("真末") else ""
    vh, vm = find_key(day_rows, start, sid)
    if vm is not None and vm.group(2) not in ("", "??") and _正文三样(vm) == _正文三样(m):
        end = vm.group(2)
    # 木木 2026-11-12 00:50 定：止点取「这一段范围内的末拍」，不取现在 / 压缩这一刻。
    # 尾巴空（11-07：末拍 06:54，之后一大片没拍）就收到末拍；中间断了（相邻两拍隔超过
    # 断段秒）只写到断开前那一段的末拍，后面接上的那几段由 land 各补一行，空档不归任何一段。
    # 读不到索引、这一段不足两拍 → end 一个字都不动（fail-open，回老路）。
    _runs = 钟段(clock_setup(cwd, sid, day), start, 段上界(day_rows, sid, start, cwd=cwd, day=day))
    if _runs:
        end = hms(_runs[0][1])
        if len(_runs) > 1:
            说("SANITIZE 断段 start=%s：钟里这一段断成 %d 段，这一行只写到 %s（空档不归这一段）"
                  % (start, len(_runs), end))
    _单 = 钟单行(cwd, sid, day, start)
    if _单:
        说(_单)
    # 2026-11-12 05:50 加：段号。这一段原来有号就留着（重写不能把号弄丢）；
    # 正本里同键那一行带着号也借过来；都没有才发新号。
    _label = read_label(m.group(0))
    if not _label and vm is not None:
        _label = read_label(vm.group(0))
    if not _label:
        _label = _排或老(lines + day_rows, day, sid, start)
    line = build_line(start, end, sid, fields, used, reason, _label)
    upsert(p["seg"], line, start, sid)
    说("SANITIZE ok start=%s end=%s stop=%s" % (start, end, "yes" if fields.get("stop") else "no"))
    return 0


def cmd_check(cwd, session, start_arg="", start_ms=None):
    """0=齐 / 1=不齐（可叫醒）/ 2=判断不了（欠账，别再等）。

    `--start` 由调用方盖章传进来（程序已经算好的那一把键）：给了就只认这个起点，
    不再自己重算一遍 —— 2026-11-06 23:27 修 WB 复审 B4 的第一根因
    （check 与 land 各算一个段起点，模型按下 check 的键写、land 按自己的键认不到）。
    2026-12-05 外审洞一：`--start-ms` 是跑() 注入的绝对毫秒，认界比钟点可靠。"""
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    # 2026-12-04 第一刀 B1：三个日期拆开——seg 用定位日（段起那天），正本用归属天，
    # 钟窗用定位日；操作 at 仍是今天，只进记录。
    # 2026-12-04 跨日起点：调用方盖的 HH:MM:SS 原样交给钟索引按钟点找界。
    # 2026-12-05 外审洞二：目标不是「已认」、或者归属天是空的，就地终止（return 2），
    # 不许再拿 today 查轴——那会把今天同钟点的行误报成 COMPLETE。
    # 2026-12-05 外审洞一：只有明确「非工作区」才走旧接口；钟装不上是「依赖不可用」，
    # 生产结构下一律 return 2 并记欠账，不再把空目标当真值放行。
    # 2026-12-05 外审洞三：--start 与 --start-ms 同时给会混两把目标，入口直接拒。
    if _双起点(start_arg, start_ms):
        说("CHECK 参数不对：--start 和 --start-ms 只能给一个（同时给会混两把目标）")
        return 2
    _目 = _本段目标(cwd, sid, start_arg or "", start_ms)
    _认 = _目标认(_目)
    if not _非工作区(_目) and not (_认 and _目.get("归属天")):
        return _判不了就记(cwd, "CHECK", sid, start_arg, _目)
    _定位日 = day
    if _认:
        _定位日 = datetime.datetime.fromtimestamp(_目["起"] / 1000).strftime("%Y-%m-%d")
        day = _目["归属天"]
    p = paths(cwd, day)
    if _定位日 != day:
        p["seg"] = paths(cwd, _定位日)["seg"]
    lines = read_lines(p["seg"])
    # 兜底口径只有一个：跟 sanitize / land 一样用 current_start(seg, sid)。
    # 以前 check 不传 day_rows、land 传，两边会算出两个起点（WB 复审 B4 的主犯）——
    # 现在谁都不传；调用方想盖章就给 --start。
    start = start_arg or (_钟秒(_目["起"]) if _认 else "")
    if not start:
        start = current_start(lines, sid, cwd=cwd, day=_定位日)
    # 2026-11-15 08:02：盖了章的键不许再被补起改写。以前不管有没有 --start 都补一次，
    # 于是压缩链拿着「这一段 = 07:09:32」进来，补起一看正本本页最后止是 07:50:51、
    # 钟里它后面还有拍，就把起点推到 07:51:37 —— 那是下一段的起点，正本当然没有那一行，
    # 判齐当场报 MISSING。段刚写完就永远判不齐，跟桩那个坑一样是死循环。
    # 自己算的那种（没盖章）才补，补起本来就是为「草稿认不出、得照正本接上去」准备的。
    # 2026-12-05 外审洞一：--start-ms 也是「盖章」，同样不许补起改写。
    if not start_arg and start_ms is None and not _认:
        start = _按正本补起(start, read_lines(p["day"]), sid, cwd, day)
    # 压缩前先问一句「这块地有没有主」（木木 2026-11-07 01:1x 定的活）：
    # 资格判定和 land 用同一把尺（qualify），别到了写的时候才拒——
    # 那时候正文已经写好了，白写一趟。同键重投不算冲突。
    raw = read_lines(p["day"])
    mode, code, why, hint, _end = qualify(raw, sid, start)
    if mode == "refuse" and find_key(raw, start, sid)[0] < 0:
        note_skip(cwd, day, sid, start, why)
        note_refuse(cwd, day, sid, start, code, why, hint)
        说("BLOCKED start=%s mode=%s（%s；%s）" % (start, mode, why, hint))
        # 返回 2（判断不了 / 别再等），不返回 1：调用方只认 status、不读 out，
        # 1 会被当成「可叫醒」，于是白叫一趟模型、那格 land 还是拒（复审 2026-11-07 01:48）。
        # 程序已经判死这一格，就别烧他的 token 了 —— 记账、放行压缩、下一趟按尾巴写。
        return 2
    # 2026-11-18 第十四条复审（洞四）：检查模式不再搬「覆盖判定」，也不再借四格的码 4。
    # 就问跟补轴同一对问话：① 这一段是不是已经落过（_同段行 那条硬键：天＋段起秒＋会话）
    # → 23；② 这一段起点是不是落在别人已落行的窗口里 → 24。两个都是我们自己的码。
    # 理由必须写明「这是检查：没写，只是不许写」——账上记的码也换成 23／24。
    if find_key(raw, start, sid)[0] < 0:
        from . import _同段行, _落在别人窗口  # 同一对问话，不另抄一份判据
        _旧 = _同段行(raw, start, sid)
        if _旧 >= 0:
            _话 = ("这是检查（没写，只是不许写）：「%s」这一段（%s 起，会话 %s）已经落过一行："
                   "这是重复落，旧行不动" % (day, start, sid))
            _提 = "同一段不许连落两次；要改这一段就走改轴（旧行不动、正文不同走另开）"
            note_skip(cwd, day, sid, start, _话)
            note_refuse(cwd, day, sid, start, 23, _话, _提)
            说("BLOCKED start=%s mode=duplicate（%s）" % (start, _话))
            return 2
        _撞 = _落在别人窗口(raw, sid, start)
        if _撞:
            _话 = ("这是检查（没写，只是不许写）：起点 %s 落在本页已落行「%s」的窗口里，"
                   "落进去会剪到别人（或跟它重叠）；这一格已经有主"
                   % (start, _撞.strip()))
            _提 = "别在这一段上再写：等那一行改短或重切；要写就挑空档里的起点"
            note_skip(cwd, day, sid, start, _话)
            note_refuse(cwd, day, sid, start, 24, _话, _提)
            说("BLOCKED start=%s mode=overlap（%s）" % (start, _话))
            return 2
    # 2026-11-15 08:00（木木定：轴的草稿不进流程，它只是参考件——写轴、补轴时看一眼）：
    # 判齐**以正本为准**。正本同一把键上有整行、止不是问号，这一段就是写完了；
    # 草稿里那行（尤其一根止是 ?? 的空桩）没有否决权。
    # 以前是先认草稿，草稿里只要有这一行就走不到正本——一根桩能把正本六行全挡住，
    # 而 sanitize 又不许替桩盖止（:1392），于是「桩在 = 不齐」是永久状态，今天就这么憋了一整天。
    _j, _mj = find_key(raw, start, sid)
    if _j >= 0 and _mj is not None and _mj.group(2) not in ("", "??"):
        说("COMPLETE start=%s end=%s（正本已落）" % (start, _mj.group(2)))
        return 0
    i, m = find_key(lines, start, sid)
    if m is None:
        说("MISSING no-segment start=%s（正本也没有这一行）" % start)
        return 1
    # 尺子放在手边（木木 2026-11-12 05:19 定）：字数上限 360 只有 land 那一刻才量，
    # 于是写的时候心里没数、写完了整行被剪——那一趟连「止」都没进去（05:14:48 就是这样，
    # 「聊了什么」370 字被字数闸拒，草稿停在 `??`）。这里把同一个 360 提前报出来，
    # 只报不拦：闸还是 land 里那一道，不在这儿另立门。
    _n = chat_len(lines[i]) if i >= 0 else 0
    if not is_marker(lines[i]):
        说("WORDS 聊了什么 %d/%d (%s)" % (
            _n, CHAT_MAX, "还余 %d 字" % (CHAT_MAX - _n) if _n <= CHAT_MAX
            else "多出 %d 字，落轴会被拒" % (_n - CHAT_MAX)))
    if is_undecidable(m):
        说("UNDECIDABLE start=%s" % start)
        return 2
    # 2026-11-15 08:04（木木：把根处理掉 —— 草稿里那个止为什么会没有）：
    # 止不该存在草稿里。草稿那行是 sanitize 起来时占坑写的，只知道起点；止要等下一次到线
    # 才盖，可盖止那道闸（:1392）不许替没有三栏的桩盖，于是桩永远 ??。
    # 止其实一直算得出来：本页这一段的末拍就在钟索引里（land 早就在用同一条）。
    # 所以：草稿的止是空/`??` 时，判齐直接问钟要末拍；钟也取不到才报「判不了」。
    _end_txt = m.group(2)
    if _end_txt in ("", "??"):
        _end_txt = 钟末拍(clock_setup(cwd, sid, day), start, 段上界(raw, sid, start, cwd=cwd, day=day)) or ""
    if not _end_txt:
        说("INCOMPLETE no-end start=%s（草稿没有止，钟里也取不到末拍）" % start)
        return 1
    if is_no_dialog(m):
        # 合法空段（2026-11-07 木木定）：没有三栏不是「正文不全」，不许叫醒模型来补三栏。
        说("COMPLETE no-dialog start=%s end=%s" % (start, m.group(2)))
        return 0
    if not parse_fields(m.group(4)).get("stop"):
        说("INCOMPLETE no-stop start=%s" % start)
        return 1
    dirty = [k for k in DRAFT_MARKS if k in m.group(4)]
    if dirty:
        说("INCOMPLETE draft-marks=%s" % ",".join(dirty))
        return 1
    说("COMPLETE start=%s end=%s" % (start, m.group(2)))
    return 0


def note_skip(cwd, day, sid, start, reason, kind="land-skip"):
    """land 认不到段行时**不许只打一行 stdout**：到线之后没有人回头读 stdout。

    2026-11-06 23:27 加（木木：「欠账欠账为什么叫欠账呢？轴括号里边是空的」＋
    WB 复审 B6：skip 现在只打 stdout，等于没记）。追加进
    .dsh-switchman/state/闸欠账.jsonl —— 那份账的读端今晚刚接上（贴进交接文档头）。
    理由永远不留空：程序手上只有这句「按哪个起点没认到」，就写这句。
    2026-12-05 外审洞二：kind 放开——「无目标 / 目标不唯一 / 归属天空」各记各的，
    事后翻账才看得出是哪种判断不了，不用从理由里猜。老调用不传，照旧 land-skip。"""
    try:
        d = os.path.join(cwd, ".dsh-switchman", "state")
        os.makedirs(d, exist_ok=True)
        row = {
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
            "kind": kind,
            "mode": "skip",
            "sessionId": sid,
            "key": "%s|%s|%s" % (day, sid, start),
            "n": None,
            "blockMax": 3,
            "missing": ["轴"],
            "reasons": [{"item": "轴", "why": reason}],
        }
        with open(os.path.join(d, "闸欠账.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as e:  # 记账不许把交接带崩
        说("SKIP-DEBT failed %s" % e)


def note_refuse(cwd, day, sid, start, code, why, hint, mode="refuse"):
    """每一次拒绝都留一条**可念给人听**的判词：state\\journal.jsonl 里 item=block 的那一行。

    2026-11-07 加（doctor 报 11-06 一次、11-07 两次拒绝没留 code+why+hint）。
    doctor.py 按 item=block + at 换回本机时区取日期来数，缺 code/why/hint 任一项即红；
    所以 why/hint 直接拿 qualify 给的那两句（或屏幕上正在念的那句），不另编一套。

    at 与账上现有行同格式（UTC 带 Z）：doctor 的 local_day 会换回本机时区再取日期，
    写成「本机时间 + Z」反而会被推成前一天/后一天。返回值一律不改，只加记账。"""
    try:
        d = os.path.join(cwd, ".dsh-switchman", "state")
        os.makedirs(d, exist_ok=True)
        row = {
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "item": "block",
            "key": "%s|session-%s|%s" % (day, sid, start),
            "code": code,
            "why": why,
            "hint": hint,
            "session": sid,
            "start": start,
            "mode": mode,
        }
        with open(os.path.join(d, "journal.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as e:  # 记账不许挡住压缩
        说("REFUSE-NOTE failed %s" % e)


# 「问人」的口（2026-11-14 02:33）：模块不自己起进程，弹窗由主程序起、把结果回灌进来。
# 签名：口(正文, 标题, 等秒) -> (退出码, 它最后说的那句)。没装 = 没人点。
问人 = None


def 装问人(f):
    """主程序进来时把「弹窗怎么问」装上；给了 None 就拆掉。"""
    global 问人
    问人 = f


def ask_popup(body, title="轴写入申请", wait=0):
    """起 `run\\问一下.py` 那张卡：只有「批准」「拒绝」两键（规矩在 记忆\\规则.md 181）。

    只由 land 的 `--弹窗` 开关调用，**默认不走**：压缩链是无人值守的，弹窗在那儿等于挂死
    （问一下.py 自己的文件头也写了这条）。返回 (退出码, 它最后打印的那句)——
    0=批、1=拒、2=没人点（窗没弹起来同 2）。起不来绝不抛，按 2 处理。
    `wait` 只给夹具：正数才让窗到点自己收（那也算拒绝），平时是 0 = 一直等。
    """
    # 2026-11-14 02:33：这张卡不归模块起（木木 02:11「模块不许自己起进程」、76 号 8→1）。
    # 主程序进来时装一个「问人」的口，由它起窗、把结果回灌；没装就当没人点（2），
    # 跟以前「窗没弹起来」同一个口径，绝不把没批当成批。
    口 = 问人
    if 口 is None:
        return 2, "弹窗没接上（主程序没装「问人」口）"
    try:
        _码, 话 = 口(body, title, wait)
    except Exception as e:  # noqa: BLE001 —— 弹窗是旁路，起不来就当没人点
        return 2, "弹窗起不来（%s: %s）" % (type(e).__name__, e)
    话 = (话 or "").strip()
    # 复审第 2 条（2026-11-10 06:52）：光看退出码 0 就认批，是把「拿不准」当「批准」——
    # 问一下.py 哪天提前 return 0、或者被人换了、被壳包一层，就会把没批当成批。
    # 现在要它自己最后一句说「批准」才算；说不出来一律按没人点（2）收。
    if _码 == 0 and not 话.startswith("批准"):
        return 2, "退出码 0 但没说「批准」：%s" % (话 or "（没有输出）")
    return _码, 话


# ---------------------------------------------------------------- 侦测器（规则13 接进运行链）
# 木木 2026-11-09 04:12 定的：挂上的程序每次跑出非零或抛异常，都要当场记一笔、当众报出来一次，
# 同一个程序崩第几次要数出来。2026-11-10 06:3x 接进运行链：每一趟（含出错）在 main() 的
# finally 里收一次尾 —— 崩了就按它自己的口径记进 `axis\\侦测-错误.jsonl`、用它的 `数错` 数次数，
# 再调一次 `轴声明扫描.py --查`，把这一趟的结果并进 `state\\轴运行账.jsonl`。
# 三条边界照抄它自己的口径：只读、不改被查的程序、不拦它运行；整个收尾全部 fail-open，
# 侦测器读不到也绝不许把落轴或压缩带崩。
_SCAN = None
SELF_PROG = ".dsh-switchman\\run\\axis-at-compact.py"  # 在侦测册里认它（相对工作区）
RUN_LEDGER = os.path.join(".dsh-switchman", "state", "轴运行账.jsonl")


def _scan_mod():
    """按路径加载 `轴声明扫描.py`，读不到返回 None（fail-open）。"""
    global _SCAN
    if _SCAN is None:
        try:
            import importlib.util
            path = os.path.join(_依赖目录, "轴声明扫描.py")
            spec = importlib.util.spec_from_file_location("轴声明扫描", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _SCAN = mod
        except Exception as e:  # noqa: BLE001 —— 侦测器没读到，运行账照记，只是数不出次数
            说("DETECT 侦测器读不到（%s: %s）" % (type(e).__name__, e))
            _SCAN = False
    return _SCAN or None


def _detector_mount(scan, cwd):
    """把自己挂上去（册子里有记录就不再挂；挂/摘永远一笔一行，历史不抹）。

    规则13 的原话是「挂不挂由他说了算」，这一次是他点名要接进运行链的（2026-11-10），
    所以第一次跑自动挂一笔，理由里写清是哪条规矩、哪天接的。出口记 stderr：
    它崩的时候报错就走这条，`--查` 那边不读日志文件，只认这本错误账。
    """
    try:
        root = os.path.abspath(cwd)
        rel = scan.规范化(root, SELF_PROG)
        if not rel:
            return False
        if rel in scan.读侦测册(root):
            return True
        if not os.path.isfile(os.path.join(root, SELF_PROG)):
            return False
        scan.记侦测笔(root, {
            "动作": "挂",
            "程序": rel,
            "出口": "stderr",
            "挂于": scan.现在(),
            "为什么": "规则13（记忆\\规则.md 197）：侦测器接进运行链，自己崩了自己当众报（2026-11-10 接）",
        })
        说("DETECT 挂上 %s（出口 stderr，只读）" % rel)
        return True
    except Exception as e:  # noqa: BLE001
        说("DETECT 挂不上（%s: %s）" % (type(e).__name__, e))
        return False


def _detector_crash(scan, cwd, crash):
    """这一趟崩了：按侦测器那本账记一笔，再把「崩第几次」数出来。

    计数不另起一套：`记错误` 写进 `侦测-错误.jsonl`，次数直接用它的 `数错` 数同一份账——
    两套数法早晚对不上。返回 (第几次, 首行)；记不上就 (0, 首行)，不许把收尾带崩。
    """
    text = str(crash or "").strip()
    first = text.splitlines()[-1][:300] if text else "AXIS-FAIL（没有异常原文）"
    if not scan:
        return 0, first
    try:
        root = os.path.abspath(cwd)
        rel = scan.规范化(root, SELF_PROG)
        sign = scan.签名(first)
        num = scan.找题(scan.错题库(root), first)[0]
        scan.记错误(root, rel, "stderr", SELF_PROG, scan.类别(first), num, sign, first)
        count, _last = scan.数错(root, rel)
        return int(count), first
    except Exception as e:  # noqa: BLE001
        说("DETECT 记不上（%s: %s）" % (type(e).__name__, e))
        return 0, first


def _detector_sweep(cwd):
    """跑一次 `轴声明扫描.py --查`：读已挂出口的新增错误行、出盘问单。

    返回 (返回码, 盘问单张数, 输出文本)；跑不起来是 (None, 0, 原因)。绝不抛。
    """
    path = os.path.join(_依赖目录, "轴声明扫描.py")
    if not os.path.isfile(path):
        return None, 0, "轴声明扫描.py 不在：%s" % path
    # 2026-11-14 02:28：原来这里起子进程跑 `python 轴声明扫描.py --查`。木木定的「模块不许自己
    # 起进程」+ 76 号 8→1：改成同一个进程里调它（它本来就按路径装着，见 _scan_mod），
    # 输出收进列表，不再借 stdout 传话。
    mod = _scan_mod()
    if mod is None:
        return None, 0, "轴声明扫描.py 装不起来（按路径加载失败）"
    行们 = []
    try:
        码 = mod.查(os.path.abspath(cwd), 出=行们)
    except Exception as e:  # noqa: BLE001 —— 侦测器崩了也不许挡压缩
        return None, 0, "跑不起来（%s: %s）" % (type(e).__name__, e)
    out = "\n".join(str(x) for x in 行们).strip()
    return 码, out.count("—— 盘问单 ——"), out


def _run_note(cwd, row):
    """轴运行账：一趟一行。侦测器给的盘问结果并进同一行，不另开一本账。"""
    try:
        d = os.path.join(cwd, ".dsh-switchman", "state")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(cwd, RUN_LEDGER), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001
        说("RUN-LEDGER failed %s" % e)


def 侦测收尾(cwd, cmd, rc, crash):
    """每一趟跑完（含出错）都在这里收一次尾：记崩、当众报、调 --查、并进运行账。

    两处口径（2026-11-10 06:53，复审第 7、8 条）：
    - sanitize 是压缩链的热路径，文件头承诺「毫秒级、纯文本」，不许为了收尾去起子进程；
      它只在真崩了的时候收（那时候慢一点无所谓）。check 照收，因为它的结果本来就要并账。
    - 整个收尾连 BaseException 一起兜（Ctrl+C 也算）：不然等弹窗或 --查 时按了 Ctrl+C，
      会把已经定好的 12/13/16/3 换成一个 traceback + 1。
    """
    if cmd == "sanitize" and not crash:
        return
    try:
        count, first = 0, ""
        try:
            scan = _scan_mod()
            # 复审第 9 条：拒绝那几趟（12/13/16）根本没动正本，不该往侦测册里记一笔「挂」；
            # 真崩了照记（那时候要看的就是崩）。
            if scan and (crash or rc not in (REFUSE_NO_APPROVAL, REFUSE_CHAT_LONG, REFUSE_POPUP)):
                _detector_mount(scan, cwd)
            if crash:
                count, first = _detector_crash(scan, cwd, crash)
                说("DETECT 崩了（第 %d 次）：%s（%s）" % (count, first, cmd))
            code, sheets, out = _detector_sweep(cwd)
            if sheets:
                说(out)  # 盘问单当众报一次，不许只躺在账里
            elif out and code not in (0, None):
                说("DETECT --查 返回 %s：%s" % (code, out[-400:]))
            _run_note(cwd, {
                "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "程序": SELF_PROG,
                "子命令": cmd,
                "退出码": rc,
                "崩": bool(crash),
                "第几次崩": count,
                "盘问": {"返回码": code, "单数": sheets},
                "错在哪": first,
            })
        except Exception as e:  # noqa: BLE001 —— 收尾失败也不许盖掉原来的结果
            说("DETECT 收尾失败（%s: %s）" % (type(e).__name__, e))
    except BaseException as e:  # noqa: BLE001 —— 连 Ctrl+C 都不许改退出码
        说("DETECT 收尾被打断（%s）" % type(e).__name__)


def lay_rows(rows):
    """重铺：按起点排；同起点的短的在前（谁先结束谁当基底），再按页号。

    排序只在**写文件那一刻**发生 —— 写入永远 append，一条既有的行只换位置、
    不改内容（改内容只有一种合法情况：同键重投且正文一字不差 → 冻结不动）。
    这就是「不许复写时间轴」落在代码里的样子：正本是视图，账本是事实。"""
    def key(line):
        m = RE_LINE.match(line)
        if not m:
            return (0, 0, "")
        s = to_sec(m.group(1))
        e = m.group(2)
        return (s, to_sec(e) if e not in ("", "??") else s, m.group(3))
    return sorted(rows, key=key)


def 铺主轴(cwd, day, sid, line, start, 批号=""):
    """把一行铺进 `记忆/轴.md` 的 `## <day>` 那一节：同键覆盖，绝不跨日。

    主轴是汇总页，一天一节；认行按「起点 + 会话号」那把键，别的日子一个字不碰
    （同一分钟不同天也会撞键，复审 2026-11-07 01:48 抓的洞）。标题、空行、欠账原地不动，
    只重排这一节里的轴行。断段补的那几行也走这里，一行一调，各占各的键。
    2026-11-12 05:50 加：段号。这一行带号就优先按「同天 + 同会话 + 同号」认，认不到再回旧键。
    """
    p = paths(cwd, day)
    mrows = read_text(p["main"]).splitlines()
    label = read_label(line)
    sec = -1
    for k, row in enumerate(mrows):
        if row.strip() == "## " + day:
            sec = k
            break
    if sec < 0:
        mrows += ["", "## " + day, "", line]
    else:
        end = len(mrows)
        for k in range(sec + 1, len(mrows)):
            if mrows[k].startswith("## "):
                end = k
                break
        hits = []
        for k in range(sec + 1, end):
            mm = RE_LINE.match(mrows[k])
            if not mm or mm.group(3) != sid:
                continue
            if label:
                if read_label(mrows[k]) == label:
                    hits.append(k)
            elif norm_start(start_head(mrows[k]) or mm.group(1)) == norm_start(start):
                hits.append(k)
        if not hits and label:
            # 带号但主轴里还没有这个号（第一次铺）：退回旧键认，别铺出第二条。
            for k in range(sec + 1, end):
                mm = RE_LINE.match(mrows[k])
                if (mm and mm.group(3) == sid
                        and norm_start(start_head(mrows[k]) or mm.group(1)) == norm_start(start)):
                    hits.append(k)
        if hits:
            keep = hits[-1]
            mrows[keep] = line
            if len(hits) > 1:
                drop = set(hits) - {keep}
                mrows = [r for k, r in enumerate(mrows) if k not in drop]
        else:
            at = end
            if at > 0 and not mrows[at - 1].strip():
                at -= 1  # 插在本节末尾那个空行前面，别把空行挤到新行和本节之间
            mrows.insert(at, line)
    # 主轴这一节也重铺：只重排这一节里的轴行，标题、空行、欠账原地不动
    sec = -1
    for k, row in enumerate(mrows):
        if row.strip() == "## " + day:
            sec = k
            break
    if sec >= 0:
        mend = len(mrows)
        for k in range(sec + 1, len(mrows)):
            if mrows[k].startswith("## "):
                mend = k
                break
        pos = [k for k in range(sec + 1, mend) if RE_LINE.match(mrows[k])]
        if len(pos) > 1:
            for slot, txt in zip(pos, lay_rows([mrows[k] for k in pos])):
                mrows[slot] = txt
    write_text(p["main"], "\n".join(mrows).rstrip("\n") + "\n",
               批号=批号, 谁="axis-at-compact.py:land")


def 清箱(seg_lines, start, end, sid, label="", 搬走=()):
    """搬完清箱（木木 2026-11-12 06:29 定）：草稿是暂存箱，正本落了就把这一段搬走的那几行删掉。

    认行同一个口径：带号按号认（read_label），没号按「起点 + 会话号」认（find_key 那套）；
    顺带删掉本会话那根还没结的桩（止=??、起点落在这趟这一段的起止之间）；
    `搬走` 是 甲 那一步搬正文用的草稿行下标（真货那行可能带的是上一段的止当起点，光按键认不到它）。
    别的行一律不动 —— 别的会话、别段没搬的都留着；全删空就是空文件，那正表示箱子空了。
    返回 (删掉的行数, 剩下的行数, 剩下的行)。"""
    _起 = to_sec(start) if start else None
    _止 = to_sec(end) if end and end != "??" else None
    keep, gone = [], 0
    for k, l in enumerate(seg_lines):
        m = RE_LINE.match(l)
        if m and m.group(3) == sid:
            hit = k in 搬走
            if not hit and label and read_label(l) == label:
                hit = True
            if not hit and same_key(l, start, sid):
                hit = True
            if not hit and m.group(2) == "??" and _起 is not None and _止 is not None:
                _头 = to_sec(start_head(l) or m.group(1))
                hit = _起 <= _头 <= _止
            if hit:
                gone += 1
                continue
        keep.append(l)
    return gone, len(keep), keep


def 落箱(cwd, 天, 号, line):
    """甲（木木 2026-11-12 06:39 定，2026-11-15 08:17 改回真闸）：落轴前先把这一行放进箱子。

    返回 (码, 话)：码 0 = 可以落正本；非 0 = 箱子这关没过，正本一个字都不许写（REFUSE_BOX）。
    箱子是闸不是痕迹：塞不进去就停下来打开看，不许撞一下就放行。放行的只有三种：
      · 没号（不为箱子发号，老路照走）；
      · 空桩（桩不进箱，也轮不到它写正本，上面 14 会拒）；
      · 箱里已有这一格且跟这次一字不差（同一趟重来，用箱里那份）。
    箱模块读不到、写不进去、箱里那份跟这次不一样——一律拒，并把两边摆出来。
    """
    号 = str(号 or "").strip()
    if not 号:
        return 0, ""  # 没号不进箱子，照老路走
    # 2026-11-12 07:02：桩（只有头、没有三栏正文）不进箱。上一趟正本和箱子都先落了一根空桩，
    # 等真行来的时候箱子说「跟这次要写的不一样，不覆盖」，真行反而进不去——箱子就这么白占了。
    _m0 = RE_LINE.match(line)
    if _m0 is None or not _m0.group(4).strip():
        return 0, "LAND 箱里没放（这一行还没正文，空桩不进箱）"
    if _箱 is None:
        return REFUSE_BOX, "LAND 箱没放成（箱模块没读到）—— 箱子这关没过，正本这一行不落"
    新 = line + "\n"
    try:
        结果 = _箱.放(cwd, 天, 号, "轴", 新)
    except Exception as e:  # noqa: BLE001 —— 权限 / 同名文件 / 任何异常都算没放进
        return REFUSE_BOX, ("LAND 箱没放成（%s）—— 箱子这关没过，正本这一行不落" % (e,))
    if 结果[0] == "放了":
        return 0, "LAND 箱里放了这一格（%s-%s）" % (天, 号)
    旧 = 结果[1] or ""
    if 旧.rstrip() == 新.rstrip():
        return 0, "LAND 箱里已有这一格（一样，不重写）"
    _旧首 = (旧.strip().splitlines() or [""])[0][:60]
    return REFUSE_BOX, (
        "LAND 箱里这一格跟这次要写的不一样（旧 %d 字 / 新 %d 字）—— 塞不进去就得打开看："
        "箱里是「%s」；这次想写的是「%s」。先清箱或先定哪份对，判不准就别硬写"
        % (len(旧.rstrip()), len(新.rstrip()), _旧首, line.strip()[:60]))


def 草稿止(seg_lines, start, sid):
    """草稿里这一段写没写止 → "HH:MM[:SS]" 或 None。

    门房要知道这一段是不是零长（起止同一分钟），止只能从草稿那一行认：按「会话号 + 起点」
    认一行，认不到、或者止还是 `??`（桩）就给 None —— 认不出就是不零长，不替它猜。
    """
    i, m = find_key(seg_lines, start, sid)
    if i < 0 or m is None:
        return None
    end = m.group(2)
    return end if end and end != "??" else None


def cmd_land(cwd, session, start_arg="", why="", popup=False, popup_wait=0, start_ms=None):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    # 2026-12-04 第一刀 C：工作件按定位日（段起那天）、正本按归属天、钟窗按定位日。
    # 2026-12-04 跨日起点：调用方盖的 HH:MM:SS 原样交给钟索引按钟点找界。
    # 2026-12-05 外审洞一/洞二：起点毫 优先；目标不是「已认」或归属天空，就地终止，
    # 不许拿 today 写轴。只有明确「非工作区」才走旧接口；钟装不上是依赖不可用。
    # 2026-12-05 外审洞三：--start 与 --start-ms 同时给会混两把目标，入口直接拒。
    if _双起点(start_arg, start_ms):
        说("LAND 参数不对：--start 和 --start-ms 只能给一个（同时给会混两把目标）")
        return 2
    _目 = _本段目标(cwd, sid, start_arg or "", start_ms)
    _认 = _目标认(_目)
    if not _非工作区(_目) and not (_认 and _目.get("归属天")):
        return _判不了就记(cwd, "LAND", sid, start_arg, _目)
    _定位日 = day
    if _认:
        _定位日 = datetime.datetime.fromtimestamp(_目["起"] / 1000).strftime("%Y-%m-%d")
        day = _目["归属天"]
    p = paths(cwd, day)
    if _定位日 != day:
        p["seg"] = paths(cwd, _定位日)["seg"]
    seg = read_lines(p["seg"])
    raw = read_lines(p["day"])
    # 调用方盖章的键优先：land 以前自己再算一遍，算出来的跟 check 告诉模型的那个可能不是同一个
    # （WB 复审 B4 的主犯），于是「模型写了、land 认不到」，正本里只剩程序记号。
    strict = guessed_start(seg, sid, cwd=cwd, day=day)
    if start_arg:
        start = start_arg
    elif _认:
        # 2026-12-05 外审洞一：跑() 注入的是绝对毫秒，认出的起直接当键，不再降成钟点回查。
        start = _钟秒(_目["起"])
    else:
        start = current_start(seg, sid, cwd=cwd, day=day)
        if strict is None and norm_start(start) == norm_start("00:00"):
            note_skip(cwd, day, sid, "", "算不出起点：不许回落成 00:00")
            note_refuse(cwd, day, sid, "", REFUSE_NO_START,
                        "算不出起点：不许回落成 00:00",
                        "本页最后止=%s" % (own_last_end(raw, sid) or "还没有行，请拿现在的时间盖章"))
            说("LAND refused 算不出起点（不许回落成 00:00）—— 本页最后止=%s"
                  % (own_last_end(raw, sid) or "还没有行，请拿现在的时间盖章"))
            return 4
    # 草稿搬空之后它记不得上一段止在哪：正本更晚就以正本的止为准（跟 check 同一把尺）
    # 2026-11-15 08:02：跟 check 同一条——盖了章的键不许被补起改写，只有自己算的才补。
    # 2026-12-05 外审洞一：--start-ms 也是「盖章」，同样不许补起改写。
    if not start_arg and start_ms is None and not _认:
        start = _按正本补起(start, raw, sid, cwd, day)
    # 页后回填的另一半（木木 2026-11-20 第二件）：这一段要是有页（页先于 land 存在，
    # 补轴场景），起止直接抄页头——页的起是刀口、止是真末；钟段那套末拍会差几秒到几分钟。
    # 没有页才照旧回钟末拍。认行/认键仍用 start：草稿和正本那一行都是按这个键写的，
    # 起只差几秒就换键会让下面 find_key 认不到自己的行。
    _页抄, _页话 = _页头起止(day, _绝对毫(_定位日, start), sid, p["day"])
    _起写 = _页抄["起"] if _页抄 else start
    # 门房（2026-11-14 夜，木木 2 号收口）：轴最外面那扇大门，只回答「这一段够不够格算一段」。
    # 摆在发段号之前——被拒的段不该吃掉一个段号；拦也是「不落」，不是「报错」（压缩链不许被卡死）。
    # 判据、收事实、记账全在 册\门房.py；这里只认草稿里这一段的止点，然后请它判一次。
    try:
        _止 = 草稿止(seg, start, sid)
        _门房判 = _门房册.看(day, sid, start, _止, 根=cwd,
                            来历="亲手换壳" if os.environ.get("ERXIA_AXIS_SHELL") == "1" else "",
                            使用=(os.environ.get("ERXIA_USED") or "").strip() or None)
        _门房记账 = _门房册.记(_门房判, day, sid, start, _止, 根=cwd)
        # 门房只递话、不判的时候（换壳路的保险），把这句话喊出来给新换的那个壳看
        # （木木 2026-11-15 00:25：「门房觉得这个壳有点像测试壳…递出来一句话给你新换那个壳问一嘴」）。
        _门房话 = str(_门房判.get("痕") or "").strip()
        if _门房话:
            说("LAND 门房递一句 start=%s（%s）" % (start, _门房话))
        if not _门房判.get("进"):
            _因 = _门房判.get("理由") or "门房没放行"
            # 同一段被拦第二遍：门房账已经记过、闸欠账也写过一遍，不重复涨欠账
            if not (_门房记账 or {}).get("重"):
                note_skip(cwd, day, sid, start, _因)
            说("LAND 门房拦下 start=%s（牌子：%s；%s）"
              % (start, _门房判.get("牌子") or "", _因))
            return 0
    except Exception as _e:  # noqa: BLE001 —— 门房判不了绝不把 land 带崩（轴出问题不挡压缩）
        说("门房判不了（%s: %s），这一关跳过" % (type(_e).__name__, _e))
    # 2026-11-12 05:50 加：段号。先认草稿那一行的号；草稿没号就看正本同键那行；
    # 都没有就发一个。放在 qualify 之前拿，后面认行（含幂等重试）才能优先按号。
    i, m = find_key(seg, start, sid)
    label = read_label(seg[i]) if i >= 0 else ""
    if not label:
        _k0, _m0 = find_key(raw, start, sid)
        if _k0 >= 0:
            label = read_label(raw[_k0])
    if not label:
        label = _排或老(seg + raw, day, sid, start)
    # 2026-12-09（哈基米判结构、木木点头）：草稿里的号是从上一段抄下来的，抄重了不许顶着用。
    # 正本里这个号已经被**别的起点**占住，就作废它、按现有全表重发一个——旧行一个字不动。
    # 真事：这一段（23:50:03 起）草稿写成 `- A`，而 12-08 的 A 是 03:15:15 那段的，于是撞到箱子闸
    # （REFUSE_BOX 20）；那一下是靠箱子闸才没把 03:15 那段顶掉，不是号没撞上。
    if label:
        _撞, _ = find_label(raw, sid, label)
        if _撞 >= 0 and find_key([raw[_撞]], start, sid)[0] < 0:
            说("LAND 号撞车 start=%s（草稿写 %s，正本那行是别的段）——作废这个号，重发一个"
              % (start, label))
            label = _排或老(seg + raw, day, sid, start)
    mode, code, why, hint, end_fix = qualify(raw, sid, start)
    if mode == "refuse":
        hit, _m = find_label(raw, sid, label)   # 2026-11-12 05:50 加：段号，优先按号认
        # 2026-12-09：号对上、段不是这一段的，不许当「幂等重试」——那会把别人那段冻成本段的正文。
        if hit >= 0 and find_key([raw[hit]], start, sid)[0] < 0:
            hit = -1
        if hit < 0:
            hit, _m = find_key(raw, start, sid)
        if hit >= 0:
            # 幂等重试：这一行本来就是本页自己占的，按老规矩走「同键正文一模一样就冻结」
            mode, code, why, hint, end_fix = "replay", 0, "", "", None
    if mode == "refuse":
        note_skip(cwd, day, sid, start, why)
        note_refuse(cwd, day, sid, start, code, why, hint)
        说("LAND refused start=%s（%s；%s）" % (start, why, hint))
        return code
    if m is None:
        # 2026-11-12 06:30（木木定）：按起点认不到，先看草稿里**这一段自己那根还没结的桩**
        # （`- 06:13:30-?? [sid]`，止就是问号）。正好一根就认它 —— 不然 sanitize 写的桩
        # 在正本里挂着 `??`，草稿那行真货永远进不去，这一趟压缩白跑、下次按另一把钥匙再来。
        # 零根走原来的 skip；一根以上不猜，把几根都点名报出来。
        _桩 = []
        for _k, _l in enumerate(seg):
            _mm = RE_LINE.match(_l)
            if _mm and _mm.group(3) == sid and _mm.group(2) == "??":
                _桩.append((_k, _mm))
        if len(_桩) == 1:
            i, m = _桩[0]
            说("LAND 接桩 start=%s（草稿里那根没结的桩，认它）" % start)
        elif len(_桩) > 1:
            说("LAND 不接桩 start=%s（草稿里本会话有 %d 根没结的桩：%s；认不出是哪一根）"
                  % (start, len(_桩), "、".join(seg[_k].strip()[:48] for _k, _ in _桩)))
    if m is None:
        # 认不到时手里其实有键：把 key 报出来，并把这次 skip 记账（WB 复审 B6）
        why = "land 按起点 %s 认不到段行：草稿写的起点跟程序算的键不一样" % start
        note_skip(cwd, day, sid, start, why)
        note_refuse(cwd, day, sid, start, REFUSE_NO_SEGMENT, why,
                    "程序算的键就是这个起点，按它重写那一行")
        说("LAND skip no-segment start=%s（程序算的键就是这个起点，按它重写那一行）" % start)
        return 0
    line = seg[i]
    _尾 = _规整摘要栏(m.group(4))
    if _尾 != m.group(4):
        # 只换了正文栏值里的括号分号：按原位置接回整行；下面「正文没变就冻结」两边
        # 也过同一道规整再比（_正文三样），所以重放仍认得回冻结，不会白撞箱子闸。
        line = line[:m.start(4)] + _尾
    _搬走 = -1
    if not _尾.strip() and m.group(2) == "??":
        # 接的桩是空壳（sanitize 只盖了时间戳）：三栏在草稿那行真货里，按桩的起点去兜里找它。
        # 只认「本会话、有正文、起止区间盖住桩的起点、而且还没进正本」的那一行 ——
        # 已经进正本的是上一段，绝不把它的正文搬过来。
        _t = to_sec(start_head(line) or m.group(1))
        for _k, _l in enumerate(seg):
            _mm = RE_LINE.match(_l)
            if not _mm or _mm.group(3) != sid or _mm.group(2) in ("", "??") or not _mm.group(4).strip():
                continue
            _头 = start_head(_l) or _mm.group(1)
            if not (to_sec(_头) <= _t <= to_sec(_mm.group(2))):
                continue
            if find_key(raw, _头, sid)[0] >= 0:
                continue
            _尾 = _规整摘要栏(_mm.group(4))
            _搬走 = _k
            line = "- %s%s-%s [%s]%s" % ((label + " ") if label else "", start, m.group(2), sid, _尾)
            break
    if mode == "backfill" and end_fix is not None:
        # 补轴：止取段表里这一段的止（唯一来源），草稿里写的止不作数 —— 不许拿现在收个尾把中间封死。
        # 2026-11-12 05:50 加：段号跟着一起带上，重砌行也不能把号丢掉。
        # 2026-11-18 第十四条复审（洞五）：不再拿 qualify 的 end_fix 钳止；那个止会被后一行
        # 起点拽住，跟补轴按段表写的止同一天出两个版本。段表拿不到才退回 end_fix。
        line = 拼回填行(day, start, sid, label, _尾, end_fix)
    # 2026-11-12 07:08（同一条病，最后一关）：只有时间、没有三栏的行不算正文，绝不能铺进正本，
    # 也不许占箱子的轴格。上一趟就是这么让一根空桩顶了整段的位置，事后还得拿着批号回来补。
    _lf = parse_fields((RE_LINE.match(line) or m).group(4))
    if not (_lf.get("did") or _lf.get("chat") or _lf.get("stop")):
        why = "这一行只有时间、没有三栏正文（空桩），不算写完了"
        note_skip(cwd, day, sid, start, why)
        note_refuse(cwd, day, sid, start, REFUSE_EMPTY, why,
                    "先把「做了什么 / 聊了什么 / 停在哪」写进草稿那一行，再落")
        说("LAND 不落空行 start=%s（只有时间、没有正文，等模型来写）" % start)
        return 0
    # 规则20/22（2026-11-14 接回活链）：空壳排除册判成「进主轴=否」的页，往正本一个字都不落。
    # 问在钟核对／落箱／申请闸之前：被排除的页连箱子都不占、不耗批号，也不进主轴、不算一拍。
    # 读不到账、账坏了 → 空壳册 一律放行（账没建不等于全体不进轴），这里不许另写一份判据。
    _排 = _空壳.blocked(day, start)
    if _排:
        _因 = "空壳排除册判这一页进主轴=否（分类：%s）" % (_排.get("分类") or "子袋/测试壳")
        note_skip(cwd, day, sid, start, _因)
        说("LAND skip 空壳排除 start=%s（%s，不进主轴、不算一拍）" % (start, _因))
        # 换壳路上撞到空壳：开关开着也照走一遍流程，查出是空壳就当场喊一句、让他自己裁
        # （木木 2026-11-15 00:23：「该走流程我还要走一遍…你向我问一句都可以，流程不能忘不能放」）。
        if os.environ.get("ERXIA_AXIS_SHELL") == "1":
            说("LAND 换壳路上这个像测试壳 start=%s（会话 %s）：这一页不落，得向木木问一句——"
                "是活太重、我思考量占满、他没说上几句，还是真测试壳（不是我自己判的）"
                % (start, sid))
        return 0
    # 木木 2026-11-12 00:50 定：上轴之前拿钟索引拍一下。
    # 止点 = 这一段第一条连续拍的末拍（不是「现在」，也不是压缩那一下）。
    # 地界 = 这一段自己的止（段表给的：下一刀 / 下一个壳首）：17:38 那一拍已经在下一段里了，
    # 不许算进这一段。读不到段表才退回老尺（不越过下一段起点、不越过这一刻）。
    # 读不到索引、这一段不足两拍 → 一个字都不动（fail-open，回老路）。
    _上限 = 段上界(raw, sid, start, cwd=cwd, day=day)
    if mode == "backfill" and end_fix is not None and not _段表止(day, start, sid):
        # 2026-11-18 第十五件：段表的止现在直接从 段上界 来（同一个源），不再拿 qualify 的
        # end_fix 钳第二遍 —— 两个止不是一个口径时，会把钟段在段内自己钳短。
        # 只有段表查不到这一段（过渡期 / 老段）才退回 end_fix 兜一下。
        _上限 = min(_上限, int(end_fix))
    _单 = 钟单行(cwd, sid, day, start)
    if _单:
        说(_单)
    _runs = 钟段(clock_setup(cwd, sid, day), start, _上限)
    _tail = []
    if _runs:
        # 2026-11-12 05:50 加：段号跟着一起带上（重砌行也不能把号丢掉）。
        line = "- %s%s-%s [%s]%s" % ((label + " ") if label else "", _起写, hms(_runs[0][1]), sid, _尾)
        # 2026-11-12 05:57 尾行发号：把带号的主行和已有行一起递进去，尾行沿用老号 / 发新号都不撞主行
        _tail = 断段尾行(start, sid, _runs, seg + raw + [line], 天=day)
        if _tail:
            说("LAND 断段 start=%s：钟里这一段断成 %d 段，第一行到 %s，后面各补一行"
                  % (start, len(_runs), hms(_runs[0][1])))
    if _页抄:
        # 页在：起止抄页头（起=刀口、止=真末），钟段那套末拍只留给没有页的段。
        line = "- %s%s-%s [%s]%s" % ((label + " ") if label else "",
                                      _页抄["起"], _页抄["止"], sid, _尾)
        说("LAND 抄页 start=%s（页头 %s-%s，%s）"
           % (_页抄["起"], _页抄["起"], _页抄["止"], _页话 or "页在"))
    # 加闸（木木 2026-11-12 00:53）：这一行的起止要跟钟索引里这一段的拍对得上
    # （起点 = 头一拍、止点 = 末拍）。对不上就退 1、说清差在哪，一个字节都不落正本。
    if _页抄:
        # 页是主人：这里抄的止是真末，跟钟末拍本来就不是一拍，拿钟核必红；页在就不核钟。
        _好, _差 = True, ""
    else:
        _好, _差 = 核段头(line, cwd, sid, day, _上限)
    if not _好:
        note_skip(cwd, day, sid, start, _差)
        note_refuse(cwd, day, sid, start, REFUSE_CLOCK_MISMATCH, _差,
                    "按钟索引里这一段的拍重写起点/止点（起点 = 头一拍、止点 = 末拍），别把虚的段头写进正本")
        说("LAND refused 段头跟钟对不上 start=%s（%s）" % (start, _差))
        return 1
    # 字数闸（2026-11-09 03:40 木木定死）：「聊了什么」超过 360 字就拒，别把轴写成第二本现场。
    # 2026-11-10 06:27 澄清：360 本来就是对的。06:25 我照语音转出来的「300」改成 300，
    # 那是同音字误听（转写没润色），他当场纠正，改回 360。「做了什么」那栏不设上限。
    # 摆在申请闸前面：这是格式不合，不该动他那张单子。
    _n = chat_len(line)
    if _n > CHAT_MAX:
        why = "「聊了什么」%d 字，超过上限 %d 字（结论留轴上，细节进 记忆\\现场.md）" % (_n, CHAT_MAX)
        note_skip(cwd, day, sid, start, why)
        note_refuse(cwd, day, sid, start, REFUSE_CHAT_LONG, why, "把这栏压到 %d 字以内再落" % CHAT_MAX)
        说("LAND refused start=%s（%s）" % (start, why))
        return REFUSE_CHAT_LONG
    # 按天文件：表头 → 欠账区 → 轴行，三段拼接；轴行按 key 覆盖
    # 2026-11-23 修（independent 复审）：按天子类／虚行不是段（RE_LINE 认不中），
    # 但它们是当天轴的一份旁注，land 重拼整份正本时必须原样带回；不然下一次 land
    # 落那一天就把它们静默删掉。跟 写轴.写一段／修用量 一个口径：主体认行、旁行旁放。
    旁行 = [l for l in raw if _是旁行(l)]
    axis = [l for l in raw if RE_LINE.match(l) and not _是旁行(l)]
    # 先清重复：同一把键在正本里只留最后一行带正文的，其余（旧记号、重复抄写）删掉
    dup = key_rows(axis, start, sid)
    if len(dup) > 1:
        keep = find_key(axis, start, sid)[0]
        axis = [l for k, l in enumerate(axis) if k not in dup or k == keep]
    # 2026-11-12 05:50 加：段号。有号就先按「同一天 + 同会话 + 同号」认正本那一行，
    # 认不到再退回旧键（起点 + 会话号）；没有号的老行照旧。
    hit, settled = find_label(axis, sid, label)
    if hit < 0:
        hit, settled = find_key(axis, start, sid)
    axy = _apply_mod()

    def _deny(rec, why_now):
        # 2026-11-14 修：这句话里没有 %s 却做了 % 格式化，走「我发起但没批号」那条必 TypeError。
        # 批号有就缀在末尾，没有就只说流程——两种都不许崩。
        _批号 = str(rec.get("批号", "") or "")
        hint = ("把这行事实念给木木；批了记下他这句原话再原样重跑"
                "（申请闸的「批」原来走 轴申请.py 的命令行，2026-11-14 02:46 拆壳时那扇门收掉了，"
                "主程序这个子命令还没开）")
        if _批号:
            hint += "；这张单子的批号 %s 还待批" % _批号
        note_skip(cwd, day, sid, start, why_now)
        note_refuse(cwd, day, sid, start, REFUSE_NO_APPROVAL, why_now, hint)
        说("LAND refused 要批号 start=%s" % start)
        说(axy.brief(rec))
        return REFUSE_NO_APPROVAL

    asked = False
    verdict, rec = "program", None
    if hit >= 0:
        if settled is not None and m is not None and banked_ok(settled):
            if _正文三样(m) == _正文三样(settled):
                # 同键幂等：正文三样一字没变 → 正本这一行不动，连止和用量都不动。
                # 每次重试都抄一遍「止=现在、用量=现在」，等于每次重试重新盖章，历史会漂。
                # 2026-11-07 02:49：冻结也要把账记上。以前这里直接 return，
                # 账本（轴结账.json）停在上一段，下一次谁都不知道这一趟其实走过。
                # 注意 settled 是 find_key 给的 re.Match，不是行串 —— 复审当场抓到
                # 第一版 `RE_LINE.match(settled)` 必抛 TypeError，被 main 的 fail-open
                # 吞成 rc=0，等于没改（复审 2026-11-07 02:43）。
                write_ledger(cwd, day, sid, start, settled.group(2))
                # 正本这一行没动，但工作区那份视图可能没刷过、或者被谁硬写过一遍；
                # 冻结照样刷一次，顺手把视图拉回正本（2026-11-09 03:38 夹具抓到）。
                flush_views(cwd)
                说("LAND frozen start=%s（正文没变，账本按旧止记账）" % start)
                return 0
            # 正文变了还落在已结账的键上：上游没拆干净。默认绝不覆盖，留给下一趟 sanitize 拆行；
            # 但「改已结账那一行」正是我要干的活，所以这里也过闸：程序发起或木木批过才许改
            # （2026-11-09 03:00：原来这一格无条件拒，改轴连申请的路都没有）。
            verdict, rec = axy.gate(cwd, day, start, sid, settled.group(0), line, why=why)
            asked = True
            if verdict == "refused":
                return _deny(rec, "正本已结账、正文不同，改它要批号（%s 还待批）" % rec.get("批号", ""))
        axis[hit] = line
    else:
        axis.append(line)
    axis = lay_rows(axis)  # 重铺：写入只 append，排顺序是这一刻的事
    # 申请闸（2026-11-09 02:47）：正本要动字，先问一句谁发起的。程序发起（压缩链、换壳）
    # 放行；我发起的补轴/改轴必须有木木批过的单子，没有就拒、顺手把申请单打出来。
    # 只拦「正本正文变化」这一下：结账记账、欠账区、AXIS-MISSING 记号都不走这里。
    if not asked:
        old_line = settled.group(0) if (hit >= 0 and settled is not None) else ""
        verdict, rec = axy.gate(cwd, day, start, sid, old_line, line, why=why)
    if verdict == "refused":
        return _deny(rec, "我发起的轴写入没有批号（批号 %s 还待批）" % rec.get("批号", ""))
    # 批过的那一笔：行尾声明批号（正本自己带着，玻璃上另记改前改后）
    if verdict == "approved" and rec:
        _旧 = settled.group(0) if (hit >= 0 and settled is not None) else ""
        _新行 = 戴批号(line, rec, "补" if not _旧.strip() else "改")
        if _新行 != line:
            line = _新行
            # 刚放进 axis 的是没戴批号那版，换掉它（同键那一行；2026-11-12 05:50 加：也认同号）
            axis = [_新行 if (same_key(l, start, sid) or (label and read_label(l) == label)) else l
                    for l in axis]
    # 规则6（记忆\规则.md 181）：弹窗只给「批准 / 拒绝」两键，卡面只放「哪天、哪段、多少字、
    # 批号」四样（规则.md 183）。**默认不走**：只有 land 带 --弹窗 才弹，压缩链不弹。
    # 退出码：批了照旧往下落（0 或后面那几道门自己的码）；没批一律 REFUSE_POPUP（16）——
    # 2026-11-10 06:49 改：原来照 问一下.py 的 0/1/2 往外传，可 1 在这套纪律里是「真出错」，
    # 于是「他没点」会被上游当成程序崩了；码只留一个 16，拒和没人点分开写在账和输出里。
    # 这三格里正本一个字都不许动 —— 他没答之前不替他拿主意。
    if popup:
        _pid = rec.get("批号", "") if (verdict == "approved" and rec) else "（程序自动，无批号）"
        _body = "哪天 %s　哪段 %s　%d 字　批号 %s" % (day, start, len(line), _pid)
        _code, _say = ask_popup(_body, wait=popup_wait)
        if _code != 0:
            why = "弹窗没批（%s）：%s" % ("没人点" if _code == 2 else "拒绝", _say or "没有回话")
            # 复审第 3 条：gate 已经把单子 consume 掉了，可这一趟一个字都没落——把单子退回
            # 「已批」，他点一次批准还能原样重跑，不用再批一次。
            if verdict == "approved" and rec:
                try:
                    _back, _msg = axy.退回(cwd, rec.get("批号", ""), why)
                    说("轴单退回：%s %s" % ("成" if _back else "没成", _msg or ""))
                except Exception as _e:  # noqa: BLE001 —— 退不回去也要把话说清，不许闷掉
                    说("轴单没退回去（%s: %s），这一张要重新批" % (type(_e).__name__, _e))
            note_skip(cwd, day, sid, start, why)
            note_refuse(cwd, day, sid, start, REFUSE_POPUP, why,
                        "等木木点了「批准」再原样重跑；他没答之前一个字不落，也不换别的路写")
            说("LAND refused 弹窗 start=%s（%s）" % (start, why))
            return REFUSE_POPUP
        说("弹窗：%s" % (_say or "批准"))
    # 断段补行（木木 2026-11-12 00:50）：主行只到第一段末拍，后面接上的那几段各补一行指针。
    # 这几行是程序按钟索引机械断的，跟着主行这一趟一起落；正本上已经结过账的同键行一个字
    # 不动，也不许插进本页已经占住的地里（那会变成同页重叠）。
    写了 = [(start, line)]
    if _tail:
        axis, _断写, _断跳 = _并断段尾行(axis, _tail, sid, cwd, day)
        写了.extend(_断写)
        说("LAND 断段共 %d 行 start=%s（%s 之后没拍的时段不归任何一段）"
              % (len(写了), start, hms(_runs[0][1])))
    debt = extract_debt(raw)
    debt, _settled_n = settle_debt(debt, day, start, sid)
    if _settled_n:
        说("LAND 顺手结掉 %d 条假债 start=%s（同一段的欠账，正文已经铺进正本）" % (_settled_n, start))
    # 甲（木木 2026-11-12 06:39 定，2026-11-15 08:17 改回真闸）：把这一行铺进正本之前，先往箱子里放一份。
    # 放不进去、或者箱里已有一份不一样的，就停在这里——箱子是闸，不是痕迹。
    _箱码, _箱话 = 落箱(cwd, day, label, line)
    if _箱话:
        说(_箱话)
    if _箱码:
        note_skip(cwd, day, sid, start, _箱话)
        note_refuse(cwd, day, sid, start, REFUSE_BOX, _箱话,
                    "打开箱子看两边（箱里那份 / 这次要写的），定哪份对：清箱重放，或者照箱里那份补；判不准就别硬写")
        说("LAND refused 箱子闸 start=%s" % start)
        return REFUSE_BOX
    # 金字塔门（木木 2026-11-12 02:06 定，2026-11-14 接回）：落盘前最后一道闸。
    # 判「改止会不会顶穿下一行、起点会不会插进上一行」。判据在 共用册\轴门.py（验金字塔），
    # 这里按名字取；取不到这道门绝不许悄悄放行——门是骨髓上唯一的锁，锁掉了正本谁都能写。
    try:
        _门 = _共用.有("验金字塔")
    except Exception as _e:  # noqa: BLE001
        _门 = False
    if not _门:
        为什么 = "金字塔门读不到，落盘前这道「顶穿/插行」的闸没了"
        note_skip(cwd, day, sid, start, 为什么)
        note_refuse(cwd, day, sid, start, REFUSE_PYRAMID, 为什么,
                    "把 共用册\\轴门.py 的「验金字塔」挂回注册表；没这道门正本一个字都不许落")
        说("LAND refused 金字塔门没了 start=%s" % start)
        return REFUSE_PYRAMID
    _许, _门后, _门因 = _共用.调("验金字塔", axis, None, day)
    if not _许:
        _句 = "；".join(_门因) or "金字塔门不通过（未给具体因）"
        为什么 = "金字塔门拒：%s" % _句
        note_skip(cwd, day, sid, start, 为什么)
        note_refuse(cwd, day, sid, start, REFUSE_PYRAMID, 为什么,
                    "这一行会让上一层压住下一层 / 插进上一行；按门里说的行重写起点/止点再落")
        说("LAND refused 金字塔门 start=%s（%s）" % (start, _句))
        return REFUSE_PYRAMID
    if _门因:
        说("LAND 金字塔门收止 start=%s（%s）" % (start, "；".join(_门因)))
    # 门可能把顶穿的止收到下一行起点：用门吐回来的行落盘，别用没修过的 axis
    axis = _门后
    # 旁行不是段、不参与门/发号/段数；落盘前按同一把尺并回轴区（跟 写一段 的 _并轴行 一致），
    # 保证内容一字不改、只在它们该在的位置。段数声明只数主体。
    if 旁行:
        try:
            axis = _写轴包()._并轴行(axis, 旁行, day)
        except Exception:  # noqa: BLE001 —— 排不进去也别丢，按原序缀在后面
            axis = list(axis) + [l for l in 旁行 if l not in axis]
    _主体数 = sum(1 for l in axis if RE_LINE.match(l) and not _是旁行(l))
    head = "# 轴 · %s\n\n%d 段。一段 = 上一次压缩到这一次压缩之间。\n\n" % (day, _主体数)
    block = ("\n".join(debt).rstrip("\n") + "\n\n") if debt else ""
    # 2026-11-15 起写正本只走这一个入口：门房（壳）→ 四格（领证发号）→ 位置（验金字塔 + 段号查重）
    # → 数量（段数声明按实际段行重算）→ 原子写。这里不再自己 write_text；
    # 门房/四格钩子用本趟手里已有的 会话 / 起点 / 止点 现拼，判据仍在 门房册 和 写轴包，不另抄一把。
    _轴根 = os.path.dirname(os.path.dirname(p["day"]))
    _落止 = (RE_LINE.match(line) or m).group(2)
    _用量 = (os.environ.get("ERXIA_USED") or "").strip()
    _批号 = rec.get("批号", "") if (verdict == "approved" and rec) else ""

    def _留底钩(路_, 文_):
        """改前留底（旁路）：跟老 write_text 走 轴模块._原子写 时记的那一版同一个口径。"""
        if _轴模块 is None:
            return "没留底（轴模块没读到）"
        try:
            根 = _轴模块._项目根(路_)
            if not (根 and _轴模块._要留底(根, 路_)):
                return "没留底（轴根不在场地里）"
            _轴模块._留底(路_, 文_, 批号=_批号, 谁="axis-at-compact.py:land")
        except Exception as e:  # noqa: BLE001 —— 留底是旁路，失败不许挡主写入
            return "没留底（改前版本没记上：%s）" % e
        return "改前留底（axis/版本.jsonl）"

    def _房钩(天_, 行们_):
        """门房钩：这段轴所依附的壳够不够格（判据在 门房册；这里只递事实）。"""
        from 模块 import 写轴 as _写轴包  # 函数内 import：写轴包 import 本文件，顶层会绕回来
        return _写轴包._门房看(天_, sid, start, _落止, _用量, _轴根)

    def _格钩(天_, 行们_, 回执_):
        """四格钩：第一趟认已定的号；位置退回来时按回执只给点名那一行换号（判据在 写轴包）。"""
        from 模块 import 写轴 as _写轴包
        return _写轴包._四格发号(天_, 行们_, 回执_)

    _落 = {}
    try:
        _码, _话 = _共用.调("写正本", day, (head + block + "\n".join(axis) + "\n").splitlines(),
                            缘由="land", 轴根=_轴根, 留底=_留底钩, 结果=_落,
                            门房=_房钩, 四格=_格钩)
        if _码 in (5, 6):  # 写盘 / 参数：老口径是抛，调用方按「轴不许挡住压缩」吞
            raise (OSError(_话) if _码 == 5 else ValueError(_话))
    except BaseException:
        # 复审第 5 条：批过了、弹窗也点了，可这一下写盘抛了 —— 正本一个字没动，
        # 单子却不能算用掉。退回再往上抛（上面 main 按「轴不许挡住压缩」吞，但账会说清）。
        if verdict == "approved" and rec:
            try:
                axy.退回(cwd, rec.get("批号", ""), "写盘失败，退回")
            except Exception as _e:  # noqa: BLE001
                说("轴单没退回去（%s: %s）" % (type(_e).__name__, _e))
        raise
    if _码:
        # 入口拒了：门房/四格/位置/段号里有一关没过，写正本保证正本一个字节都没动。
        _为什么 = "写正本入口拒（码 %d）：%s" % (_码, _话 or "没给理由")
        if _码 == 1:  # 门房：跟上面那道门房同一口径 —— 不落，不报错，别卡住压缩
            note_skip(cwd, day, sid, start, _为什么)
            说("LAND 门房（写正本入口）拦下 start=%s（%s）" % (start, _话 or "没给理由"))
            return 0
        _码表 = {2: REFUSE_NO_SEGMENT, 3: REFUSE_PYRAMID, 4: REFUSE_NO_SEGMENT}.get(
            _码, REFUSE_NO_SEGMENT)
        note_skip(cwd, day, sid, start, _为什么)
        note_refuse(cwd, day, sid, start, _码表, _为什么,
                    "号与位置由 写正本 的四格/位置守卫判；按回执里点名的行改号或改起止再落，别硬插")
        说("LAND refused 写正本入口 start=%s（%s）" % (start, _为什么))
        return _码表
    # 四格可能在位置退回来时换过号、位置可能收过止：一律用入口吐回来的那份行记账。
    _后行们 = list(_落.get("行们") or [])
    if _后行们:
        # 入口可能不带旁行回来（旁行不是段）；比对只看主体，别把「旁行被过滤掉」
        # 误报成「入口改过段行」，也保住 axis 里的旁行直到这一趟收尾。
        _后段行 = [l for l in _后行们 if RE_LINE.match(l) and not _是旁行(l)]
        _前段行 = [l for l in axis if RE_LINE.match(l) and not _是旁行(l)]
        if _后段行 != _前段行:
            说("LAND 写正本入口改过段行：按它吐回来的那 %d 行落" % len(_后段行))
            try:
                axis = _写轴包()._并轴行(_后段行, 旁行, day)
            except Exception:  # noqa: BLE001 —— 排不进去也别丢，按原序缀上
                axis = list(_后段行) + [l for l in 旁行 if l not in _后段行]
        if _后段行:
            写了 = [(s, next((l for l in _后段行 if same_key(l, s, sid)), l)) for s, l in 写了]
            line = next((l for l in _后段行 if same_key(l, start, sid)), line)
    # 段数声明统一在册这一层复核（2026-11-13 起落盘前重算，2026-11-15 收进 写正本 的数量关）：
    # 入口已经按实际段行重算过；这里只读回核一遍，核不上就响亮喊一声、绝不安静放过。
    try:
        _轴册 = getattr(_共用, "轴册", None)
        if _轴册 is not None:
            _声 = _轴册.写声明(day, 轴=p["day"])
            _轴册.核声明(day, 轴=p["day"])
            if _声.get("改"):
                说("LAND 段数声明重算 %s → %d 段" % (day, _声["新"]))
    except Exception as _e:  # noqa: BLE001 —— 声明没核上不许把落轴带崩，但必须喊
        说("LAND 段数声明没核上（%s: %s）" % (type(_e).__name__, _e))
    # 主轴：只在「## <day>」这一节里认行，绝不跨日覆盖（同一分钟不同天也会撞键）
    铺主轴(cwd, day, sid, line, start,
           批号=(rec.get("批号", "") if (verdict == "approved" and rec) else ""))
    for _s2, _l2 in 写了[1:]:  # 断段补的那几行，同日同一节里各占一行
        铺主轴(cwd, day, sid, _l2, _s2)
    # 写侧核验（2026-11-06 23:43，WB 合并清单第 3 条／智谱第 1 条）：
    # 以前代码里许了一句「写完立刻核、核不过当场修」，实际一行实现都没有，land skip 静默吞掉真行。
    # 现在写完就回读：这一行在不在、跟刚写的那行是不是一字不差；对不上就响亮报警并入账，
    # 不再让「写了没落进去」这种事等到压缩时才被闸发现。
    _正本 = read_lines(p["day"])
    _缺 = []
    for _s, _l in 写了:
        _得 = [x for x in _正本 if same_key(x, _s, sid)]
        if not _得 or _得[-1].strip() != _l.strip():
            _缺.append(_s)
    if _缺:
        why = "land 写完回读对不上：正本里找不到刚落的这一行（%s）" % "、".join(_缺)
        note_skip(cwd, day, sid, start, why)
        note_refuse(cwd, day, sid, start, REFUSE_VERIFY, why, "写完回读对不上，已记账")
        说("LAND verify-failed start=%s（写完回读对不上，已记账）" % start)
        return 3
    # 落了盘才记账：这一段结过账了（起点 + 止），下次人回来就另起一行
    fin = RE_LINE.match(line)
    write_ledger(cwd, day, sid, start, fin.group(2) if fin else m.group(2))
    flush_views(cwd)
    # 玻璃（2026-11-09 03:53 木木定）：批过的那一笔写在玻璃上，正本一个字都不印批号。
    # 玻璃是贴上去的二次图形，撕了轴照样读；批号、原话、原行/新行都在 `.dsh-switchman\axis\玻璃.jsonl`。
    # 2026-11-12 08:27 木木补的话：水面下（程序自己落的）也得记账，只是不挂批号。
    # 以前这里是 `if verdict == "approved" and rec:`，程序自己落的壳一笔都不进账，
    # 回档就找不到「这行壳是怎么来的」——11-12 的 E/F 就是这么缺的出生证明。
    # 类型照实：落的是壳（没有「做了什么：」那一栏）记「空」，本来没有这一行记「补」，
    # 本来有正文被换掉记「改」。
    try:
        旧行 = settled.group(0) if (hit >= 0 and settled is not None) else ""
        是壳 = "做了什么：" not in line
        类型 = "空" if (是壳 and not 旧行.strip()) else ("补" if not 旧行.strip() else "改")
        _axis_mod().记一笔(
            cwd, day, start, (rec or {}).get("批号", ""),
            类型, 旧行, line,
            (rec or {}).get("原话", ""),
            "二夏（木木批）" if str((rec or {}).get("原话") or "").strip()
            else "程序（压缩链落轴）")
    except Exception as e:  # noqa: BLE001 —— 玻璃没记上不许把落轴带崩
        说("GLASS failed（正本已写，玻璃没记上：%s）" % e)
    # 2026-11-15 08:00（木木定：轴的草稿不进流程，它只是参考件——写轴、补轴时看一眼）：
    # 以前这里是「搬完清箱」，把草稿里已经搬走的那几行删掉，理由是「箱子里越堆越多、
    # 下次启动又把桩和真货当新东西」。这条理由现在不成立：
    #   · 判齐以正本为准（:1465 起），草稿里有没有这一行都不影响判；
    #   · 「这一段写过了没有」只认正本（written_record，:544），草稿里的桩从来不算证据；
    #   · 本段起点按正本最后一行的止 + 钟索引下一拍算（current_start / _按正本补起），
    #     草稿里留着旧行不会把起点带歪。
    # 而反过来，删掉就真丢了参考：补轴、写轴要「原来那段长什么样」，草稿是唯一还有落款的地方。
    # 所以不删了。正本已经写好了，这一句也不许把这一趟判成失败。
    说("LAND 草稿留着 start=%s（参考件，不再清箱）" % start)
    pages = day_pages(raw)
    tag = "" if mode in ("new", "append") else "（%s）" % mode
    if len(pages) > 1:
        说("LAND ok start=%s%s（本日轴上 %d 个页：%s —— 双绘范，各写各的线，谁也盖不着谁）"
              % (start, tag, len(pages), "、".join(pages)))
    else:
        说("LAND ok start=%s%s" % (start, tag))
    return 0


def cmd_debt(cwd, session, degree, start_arg="", start_ms=None):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    # 2026-12-04 C：欠账写的是正本，按归属天；草稿按定位日。
    # 2026-12-04 跨日起点：调用方盖的 HH:MM:SS 原样交给钟索引按钟点找界。
    # 2026-12-05 外审洞一/洞二：起点毫 优先；目标不是「已认」或归属天空，就地终止，
    # 不许拿 today 落欠账。只有明确「非工作区」才走旧接口；钟装不上是依赖不可用。
    # 2026-12-05 外审洞三：--start 与 --start-ms 同时给会混两把目标，入口直接拒。
    if _双起点(start_arg, start_ms):
        说("DEBT 参数不对：--start 和 --start-ms 只能给一个（同时给会混两把目标）")
        return 2
    _目 = _本段目标(cwd, sid, start_arg or "", start_ms)
    _认 = _目标认(_目)
    if not _非工作区(_目) and not (_认 and _目.get("归属天")):
        return _判不了就记(cwd, "DEBT", sid, start_arg, _目)
    _定位日 = day
    if _认:
        _定位日 = datetime.datetime.fromtimestamp(_目["起"] / 1000).strftime("%Y-%m-%d")
        day = _目["归属天"]
    lines = read_lines(paths(cwd, _定位日)["seg"])
    start = start_arg or (_钟秒(_目["起"]) if _认 else current_start(lines, sid, cwd=cwd, day=day))
    # 2026-12-04（C 收尾）：欠账那个区间写的是**这一段**的起止，不是记账的时刻。
    # 原来这里是 `end = now_hms()`，于是 16:51 记一笔，那一段就被写成「23:58:00-16:51:33」，
    # 跨了十七个钟头——跟今天上午轴行写歪同一类病：拿「现在」顶「止」。
    # 止只认两样：钟索引给的末拍（本段最后一拍，木木 2026-12-04 定的口径），
    # 钟里没有末拍才退回这一段的刀口止；两样都没有写 `??`（协议里本来就认的「未知止」），
    # 不拿 now 顶上、也不留空——空止写出 `23:58:00- [会话]`，RE_DEBT 认不回来，重试又追加一份
    # （2026-12-05 外审洞三）。
    end = (_钟秒(_目["真末"]) if _目.get("真末")
           else (_钟秒(_目["止"]) if _目.get("止") else "??"))
    _码, _话 = 0, ""
    for path in (paths(cwd, day)["day"], paths(cwd, day)["main"]):
        _c, _t = write_debt_block(path, day, start, end, sid, degree or "全没写", cwd)
        if _是天正本(path, day):
            # 报的是天正本那一趟的码；汇总页那趟只写视图源，不参与判。
            _码, _话 = _c, _t
    flush_views(cwd)
    # 码照报：0=写成 / 1 门房 / 2 四格 / 3 位置 / 4 段号 / 5 写盘 / 6 参数。
    # 退出码照老规矩仍是 0——「轴不许挡住压缩」，欠账没写进去也不许把这一趟拉红；
    # 拒的那一笔入口已经记进 `.dsh-switchman\state\轴改动账.jsonl`（动作「拒·<码>」）。
    说("DEBT %s %s-%s [%s] 码=%d%s" % (degree or "全没写", start, end, sid, _码,
                                     ("（%s）" % _话) if _话 else ""))
    return 0


def cmd_mark_missing(cwd, session, start_arg="", start_ms=None):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    # 2026-12-04 C：记号只写工作件，按定位日（段起那天）。
    # 2026-12-05 外审洞五：标缺必须吃同一个固定目标。以前解析器收了 --start-ms、分发器却没传下来，
    # 于是「标 12-03 旧段」静默落到 12-04 当前段。现在起点字/起点毫走跟 check/land/debt 同一条口。
    # 2026-12-05 外审洞三：--start 与 --start-ms 同时给会混两把目标，入口直接拒。
    if _双起点(start_arg, start_ms):
        说("MARK 参数不对：--start 和 --start-ms 只能给一个（同时给会混两把目标）")
        return 2
    _目 = _本段目标(cwd, sid, start_arg or "", start_ms)
    _认 = _目标认(_目)
    if not _非工作区(_目) and not _认:
        return _判不了就记(cwd, "MARK", sid, start_arg, _目)
    _定位日 = day
    if _认:
        _定位日 = datetime.datetime.fromtimestamp(_目["起"] / 1000).strftime("%Y-%m-%d")
        if _目.get("归属天"):
            day = _目["归属天"]
    p = paths(cwd, _定位日)
    lines = read_lines(p["seg"])
    start = start_arg or (_钟秒(_目["起"]) if _认 else current_start(lines, sid, cwd=cwd, day=day))
    i, _ = find_key(lines, start, sid)
    if i >= 0 and not is_marker(lines[i]):
        # 这一段已经有正文了，记号是给「真没写」用的，不许反过来盖掉真行
        说("MARK skip 这一段已经有正文了 start=%s" % start)
        return 0
    upsert(p["seg"], "- %s-%s [%s] %s" % (start, now_hms(), sid, MARK_MISSING), start, sid)
    说("MARK %s" % MARK_MISSING)
    return 0


def _参(argv):
    """把 跑 收到的那串参数解成 dict——本间不另开一条命令行，参数就这十个。

    认得：第一个位置参数是子命令（sanitize/check/land/debt/mark-missing）；其后
    --cwd/--session/--used/--reason/--degree/--start/--why 各带一个值；
    --start-ms 带一个绝对毫秒整数（2026-12-05 外审洞一：跑() 注入它，不再把毫秒降成钟点）；
    --弹窗 是开关，--弹窗限时 带一个整数（只有夹具给正数）。
    认不出就抛 ValueError——跑 那边收成「参数不对」，码 2。
    """
    值 = {"cmd": "", "cwd": "", "session": "", "used": "", "reason": "",
          "degree": "", "start_arg": "", "start_ms": None, "why": "",
          "popup": False, "popup_wait": 0}
    别名 = {"--cwd": "cwd", "--session": "session", "--used": "used", "--reason": "reason",
            "--degree": "degree", "--start": "start_arg", "--why": "why"}
    余 = list(argv)
    if 余 and not str(余[0]).startswith("-"):
        值["cmd"] = 余.pop(0)
    while 余:
        k = 余.pop(0)
        if k == "--弹窗":
            值["popup"] = True
            continue
        if k == "--弹窗限时":
            if not 余:
                raise ValueError("--弹窗限时 后面缺一个整数")
            try:
                值["popup_wait"] = int(余.pop(0))
            except (TypeError, ValueError):
                raise ValueError("--弹窗限时 要一个整数")
            continue
        if k == "--start-ms":
            if not 余:
                raise ValueError("--start-ms 后面缺一个整数毫秒")
            try:
                值["start_ms"] = int(余.pop(0))
            except (TypeError, ValueError):
                raise ValueError("--start-ms 要一个整数毫秒")
            continue
        if k in 别名:
            if not 余:
                raise ValueError("%s 后面缺一个值" % k)
            值[别名[k]] = 余.pop(0)
            continue
        raise ValueError("不认识的参数：%s" % k)
    if 值["cmd"] not in ("sanitize", "check", "land", "debt", "mark-missing"):
        raise ValueError("子命令得是 sanitize/check/land/debt/mark-missing，给的是 %r" % (值["cmd"],))
    if not str(值["cwd"] or "").strip():
        raise ValueError("--cwd 必须给")
    # 2026-12-05 外审洞三：钟点和绝对毫秒是两把目标，同时给不挑一个、直接说不清。
    if _双起点(值["start_arg"], 值["start_ms"]):
        raise ValueError("--start 和 --start-ms 只能给一个（一个给钟点、一个给绝对毫秒；"
                         "同时给会把日期和查行起点混成两把目标）")
    return 值


def main(argv):
    参 = _参(argv)
    cwd = 参["cwd"]
    rc = 0
    crash = ""
    try:
        if 参["cmd"] == "sanitize":
            # 2026-12-04 跨日起点：sanitize 也认显式 --start（缺省空串＝照旧，注入只在 跑() 里给
            # check/land/debt，sanitize 从不自动注入）。2026-12-05 外审洞一：--start-ms 也透传。
            rc = cmd_sanitize(cwd, 参["session"], 参["used"], 参["reason"],
                              参["start_arg"], 参["start_ms"])
        elif 参["cmd"] == "check":
            rc = cmd_check(cwd, 参["session"], 参["start_arg"], 参["start_ms"])
        elif 参["cmd"] == "land":
            rc = cmd_land(cwd, 参["session"], 参["start_arg"], 参["why"],
                          popup=参["popup"], popup_wait=参["popup_wait"],
                          start_ms=参["start_ms"])
        elif 参["cmd"] == "debt":
            rc = cmd_debt(cwd, 参["session"], 参["degree"], 参["start_arg"], 参["start_ms"])
        else:
            # 2026-12-05 外审洞五：标缺也吃同一个固定目标（--start / --start-ms 透传）。
            rc = cmd_mark_missing(cwd, 参["session"], 参["start_arg"], 参["start_ms"])
        return rc
    except Exception as e:  # noqa: BLE001 —— 轴出问题绝不挡住压缩
        说("AXIS-FAIL %s: %s" % (type(e).__name__, e))
        crash = "%s: %s" % (type(e).__name__, e)  # 崩了也要让 finally 数得出这是第几次
        return 0
    finally:
        # 规则13（记忆\规则.md 197）：每次跑完（含出错）都收一次尾 —— 记崩、当众报、
        # 调一次 轴声明扫描 的查，结果并进轴运行账。收尾自己绝不抛（见函数里那层网）。
        侦测收尾(cwd, 参["cmd"], rc, crash)


def 跑(argv):
    """按老脚本那五个子命令跑一趟，把要说的话收回来，一个字节都不往外面打。

    这间房子对外的口就这一个：main.py 拿到（文本, 码）后自己打印，模块里谁都不许说话。
    2026-11-14 02:19 改：原来靠 redirect_stdout 把话偷过来（街上还在，只是被罩住），
    现在改真口——这屋子和它装的三件邻居都说进同一个缓冲区，跑完由调用方一次说出去。
    本文件不再有 __main__ 入口——老的 run\axis-at-compact.py 已退休，外面拉不起第二棵树。
    """
    global _说口
    缓冲 = []
    _说口 = 缓冲
    接话()  # 邻居是 import 期装的，那会儿还没有缓冲区，这里补一次
    try:
        try:
            码 = main(list(argv))
        except (ValueError, TypeError) as e:  # 参数不对收在屋里，不往外抛
            说("轴：参数不对（%s）" % (e,))
            码 = 2
    finally:
        _说口 = None
        接话()  # 跑完把他们手里的口也收回来——不然邻居攥着一个死缓冲区，往后说的话全落进坑里
        文 = "".join(缓冲)
    for 提 in (_轴模块读不到, _箱读不到):
        if 提:
            文 = "NOTE %s\n" % 提 + 文
    return 文, 码


# ── 申请闸那一扇（2026-11-14 02:47）：原来靠 `轴申请.py --批/--驳/--列/--看` 四条命令行，
# 拆壳时那扇门收掉了；功能不丢，接到这里——本间仍然只 return，由主程序那一个口说出去。
def 申请(动作, 编号="", 原话="", cwd=None):
    """批 / 驳 / 列 / 看 一张轴写入申请单，返回 (要说的话, 码)。活全在 内部\轴申请.py。"""
    模 = _apply_mod()
    cwd = os.path.abspath(cwd or os.getcwd())
    动 = str(动作 or "").strip()
    号 = str(编号 or "").strip()
    try:
        if 动 == "批":
            得 = 模.approve(cwd, 号, str(原话 or ""))
            return "批了：%s\n%s" % (号, 模.brief(得) if isinstance(得, dict) else 得), 0
        if 动 == "驳":
            模.reject(cwd, 号, str(原话 or ""))
            return "驳了：%s（原话记下了）" % 号, 0
        if 动 == "看":
            得 = 模.load(cwd, 号)
            if not isinstance(得, dict):
                return "没有 %r 这张申请单（列一下待批的看编号）" % 号, 1
            return 模.brief(得), 0
        if 动 == "列":
            们 = 模.pending(cwd)
            行 = ["待批 %d 张" % len(们)]
            for r in 们:
                行.append(模.brief(r))
            return "\n".join(行), 0
        raise ValueError("动作只能是 批 / 驳 / 列 / 看，给的是 %r" % 动作)
    except Exception as e:  # noqa: BLE001 —— 申请闸坏了要说人话，不抛 traceback
        return "申请闸：%s（%s）" % (e, type(e).__name__), 1
