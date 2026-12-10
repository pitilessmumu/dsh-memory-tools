# -*- coding: utf-8 -*-
# DECISION: 侦测只读、--查 绝不自动写错题集；要落账得用 --塞（备份、原子替换、写前写后各扫编号） | when: 不明（补记于 2026-11-16） | cause: 原文件未写注记，补记时未找到当时缘由
# DECISION: 默认目录只留 .dsh-switchman\v3，去掉已经下架的 V2 run 那层 | when: 2026-11-14 | cause: 留着它只会扫一个空目录，看着像「都扫过了」——别拿空目录冒充覆盖面
"""轴声明侦测：给单个程序挂一个只读的「小弟弟」，盯着它的总报错日志，一有错就来盘问。

用法：
  python 轴声明扫描.py                                      打 --表 摘要（默认）
  python 轴声明扫描.py --挂 <程序> [--出口 <日志|stderr>] [--为什么 "…"]
  python 轴声明扫描.py --摘 <程序> [--为什么 "…"]
  python 轴声明扫描.py --查                                读已挂出口的新增行，出盘问单
  python 轴声明扫描.py --报                                把最近一张盘问单原样打出来
  python 轴声明扫描.py --塞 <答好的.json>                   把四层答案写进 记忆\\错题集.md
  python 轴声明扫描.py --表                                已挂清单（默认就是它）
  python 轴声明扫描.py --说明                              只打挂上时那段人话，然后退出
  python 轴声明扫描.py --全量                              静态清单：不判红、不返 1
  python 轴声明扫描.py --跑 <程序> [--参数 …]               一次性脚本替补：透传退出码

--查 只读已挂的那几个出口：按 .dsh-switchman\\state\\侦测-读取位.json 里的偏移只看新增行，
老行绝不重复报。新增里 ERROR / 错误 / 失败 / Traceback / 异常 任一命中就取签名（抹掉时间戳、
路径、数字、会话号），再拿「有区分度片段」去跟 记忆\\错题集.md 各条的症状对：至少共享一个
≥4 字且不在停用词表里的片段（或两个以上 3 字片段）才算「像某号」，够不上就是「新账」——
switchman、dsh、error、session 这类满屏都有的词不当证据。次数记在
.dsh-switchman\\axis\\侦测-台账.json（签名 → 编号、次数、首次见于、最后一次见于）。每条出一张
短盘问单：错在哪一行、哪一类、错题集第几号（没有写「新账」）、这是第几次、列四问。没有新错就
一行都不打。--查 绝不自动写错题集；要落账得用 --塞，它备份、原子替换、写前写后各扫一遍编号。

不挂程序、不挂它的日志，就一个字都不碰。挂/摘记在 .dsh-switchman\\axis\\侦测.jsonl，一笔一行。
静态查轴声明（碰轴、轴引用声明、往轴上写）降成 --全量，只当清单。
"""

import json
import os
import re
import sys
from datetime import datetime


# 本间不朝街喊（木木 2026-11-14 02:15 那条口径）：轴本体装我时把 _出 指到它自己的列表，
# 我要说的话全落进那根管子；没有列表（手工跑这个文件）才打到屏幕上。
_出 = None


def _说(文="", file=None):
    """说话：有管子走管子，没管子才打屏。

    2026-11-14 07:02 木木问出来的：原来没管子时 `_说` 又调自己，手工跑这个文件必然
    RecursionError——「攒着火不出声」的管子只该在轴本体装了它时才存在，手工跑得能出声。
    """
    if _出 is not None:
        _出.append(str(文))
        return
    print(文, file=file or sys.stdout)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

白名单 = ("axis-at-compact.py", "轴模块.py", "轴搬家.py")
默认目录 = (".dsh-switchman\\v3",)
# 2026-11-14：原来这里是 (".dsh-switchman\\run", ".dsh-switchman\\v3")。V2 那层 run 今天整层下架了，
# 留着它只会扫一个空目录，看着像「都扫过了」——把它去掉，别拿空目录冒充覆盖面。
侦测册 = os.path.join(".dsh-switchman", "axis", "侦测.jsonl")
错误册 = os.path.join(".dsh-switchman", "axis", "侦测-错误.jsonl")
台账册 = os.path.join(".dsh-switchman", "axis", "侦测-台账.json")
读取位册 = os.path.join(".dsh-switchman", "state", "侦测-读取位.json")
最近盘问 = os.path.join(".dsh-switchman", "state", "侦测-最近盘问.txt")
备份目录 = os.path.join(".dsh-switchman", "backups")
错题集相对 = os.path.join("记忆", "错题集.md")
默认出口 = "stderr"

# ---- 静态查轴（--全量 用） --------------------------------------------------

碰轴_路径 = re.compile(r"""记忆[\s"'\\/,()\[\].+]{0,12}轴""")
碰轴_正本 = re.compile(r"(?s)(?=.*\.dsh-switchman)(?=.*axis)(?=.*(?:正本|玻璃))")
碰轴_入口 = re.compile(r"轴模块\.py")
声明行 = re.compile(r"#\s*轴引用：模块号=(AX-[A-Z0-9]{2,6}-\d{3})\s*权限=([^\s]+)")
轴字面 = re.compile(r"轴|axis|正本|玻璃")
轴路径函数 = (
    "天数目录", "汇总文件", "视图天数目录", "视图汇总", "读天", "读全",
    "列天", "玻璃路径", "_正本根", "_声明路径", "_印路径",
)
轴路径调用 = re.compile(r"(?:轴模块\s*\.\s*)?(?:%s)\s*\(" % "|".join(轴路径函数))
赋值 = re.compile(r"^\s*([^\W\d]\w*)\s*(?::[^=\n]*)?=(?!=)")
路径拼装 = re.compile(r"os\.path\.join|/|\.parent\b|parents\[|Path\(")
写模式 = re.compile(r"""open\s*\([\s\S]{0,300}?["'](?:[wa][b+]*|b[wa][b+]*)["']""")
写别 = re.compile(r"write_text\(|\.unlink\(\)|os\.remove\(|shutil\.copy")

# ---- 日志里的错误行与签名 ----------------------------------------------------

错误行 = re.compile(
    r"(?i:traceback|error|exception|critical|fatal)"
    r"|失败|出错|异常|崩|错误"
    r"|退出码\s*[1-9]|exit code\s*[1-9]|returncode\s*[1-9]"
)
类别们 = (
    ("Traceback", re.compile(r"Traceback")),
    ("ERROR", re.compile(r"ERROR")),
    ("失败", re.compile(r"失败")),
    ("异常", re.compile(r"异常")),
    ("错误", re.compile(r"错误")),
)
时间戳 = re.compile(
    r"\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?)?"
)
时刻 = re.compile(r"\b\d{1,2}:\d{2}:\d{2}(?:[.,]\d+)?\b")
路径们 = re.compile(
    r"[A-Za-z]:[\\/][^\s，。；：、\"'）】]*"
    r"|[\\/][^\s，。；：、\"'）】]*[\\/][^\s，。；：、\"'）】]*"
)
会话们 = re.compile(r"(?i)\b(?:sess(?:ion)?)[-_:#]?[0-9a-z]{4,}\b|\b[0-9a-f]{12,}\b")
数字们 = re.compile(r"\d+")
空白 = re.compile(r"\s+")
标题行 = re.compile(r"^##\s+(LOCAL-\d{3,})\s*(.*)$")
第几次行 = re.compile(r"^\*\*第几次\*\*：\s*(\d+)（首次\s*([^，）]*)，([^）]*)）")


def 相对路(根, 路):
    return os.path.relpath(路, 根).replace("/", "\\")


def 读文本(路):
    """按 utf-8-sig → gbk 的顺序读，最后兜底 replace。"""
    with open(路, "rb") as 文件:
        原始 = 文件.read()
    for 编码 in ("utf-8-sig", "gbk"):
        try:
            return 原始.decode(编码)
        except UnicodeDecodeError:
            pass
    return 原始.decode("utf-8", "replace")


def 写文本(路, 文本):
    """原子替换：先写同目录临时文件，再 os.replace。"""
    目录 = os.path.dirname(路) or "."
    if not os.path.isdir(目录):
        os.makedirs(目录, exist_ok=True)
    临时 = 路 + ".tmp-%d" % os.getpid()
    with open(临时, "w", encoding="utf-8", newline="\n") as 文件:
        文件.write(文本)
    os.replace(临时, 路)


def 追加一行(路, 文本):
    目录 = os.path.dirname(路)
    if 目录 and not os.path.isdir(目录):
        os.makedirs(目录, exist_ok=True)
    with open(路, "a", encoding="utf-8", newline="\n") as 文件:
        文件.write(文本 + "\n")


def 读json行(路):
    结果 = []
    if not os.path.isfile(路):
        return 结果
    for 行 in 读文本(路).splitlines():
        行 = 行.strip()
        if not 行:
            continue
        try:
            笔 = json.loads(行)
        except ValueError:
            continue
        if isinstance(笔, dict):
            结果.append(笔)
    return 结果


def 读json(路):
    路 = 路 if os.path.isabs(路) else 路
    if not os.path.isfile(路):
        return {}
    try:
        return json.loads(读文本(路))
    except (OSError, ValueError):
        return {}


def 现在():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def 规范化(根, 路):
    """相对根的反斜杠形式；根外的保留绝对路径。"""
    路 = str(路 or "").strip().strip('"').strip("'")
    if not 路:
        return ""
    全 = 路 if os.path.isabs(路) else os.path.join(根, 路)
    全 = os.path.normpath(全)
    try:
        相 = os.path.relpath(全, 根)
    except ValueError:
        return 全
    if 相 == ".." or 相.startswith(".." + os.sep):
        return 全
    return 相.replace("/", "\\")


def 找文件(根, 目录们):
    结果 = []
    见过 = set()
    for 目录 in 目录们:
        全 = 目录 if os.path.isabs(目录) else os.path.join(根, 目录)
        if not os.path.isdir(全):
            continue
        for 当前, 子目录们, 文件们 in os.walk(全):
            子目录们[:] = sorted(d for d in 子目录们 if d != "__pycache__")
            for 名 in sorted(文件们):
                if not 名.lower().endswith(".py"):
                    continue
                路 = os.path.join(当前, 名)
                真 = os.path.realpath(路)
                if 真 in 见过:
                    continue
                见过.add(真)
                结果.append(路)
    结果.sort(key=lambda 路: 相对路(根, 路))
    return 结果


# ---- 侦测册 / 读取位 / 台账 --------------------------------------------------


def 读侦测册(根):
    挂在 = {}
    for 笔 in 读json行(os.path.join(根, 侦测册)):
        程序 = 规范化(根, 笔.get("程序"))
        if not 程序:
            continue
        动作 = str(笔.get("动作", "")).strip()
        if 动作 == "挂":
            挂在[程序] = 笔
        elif 动作 == "摘":
            挂在.pop(程序, None)
    return 挂在


def 记侦测笔(根, 笔):
    追加一行(os.path.join(根, 侦测册), json.dumps(笔, ensure_ascii=False))


def 说明文字():
    return "\n".join(
        [
            "这个侦测器只读：只读已挂的那几份报错日志，不改被查的程序，也不拦它运行。",
            "不挂谁，就一个字都不碰谁的日志；挂一笔、摘一笔都记在 .dsh-switchman\\axis\\侦测.jsonl。",
            "它盯的是总报错日志：--查 只看上次之后的新行，有 ERROR/错误/失败/Traceback/异常 就出盘问单。",
            "想让它盯别的程序，--挂 <程序> --出口 <那份日志>；不想盯了用 --摘 摘掉。",
            "--查 只出盘问单、绝不自动改 记忆\\错题集.md；要落账用 --塞 <答好的.json>。",
        ]
    )


def 读读取位(根):
    位 = 读json(os.path.join(根, 读取位册))
    结果 = {}
    if isinstance(位, dict):
        for 键, 值 in 位.items():
            try:
                结果[str(键)] = int(值)
            except (TypeError, ValueError):
                continue
    return 结果


def 写读取位(根, 位):
    写文本(
        os.path.join(根, 读取位册),
        json.dumps(位, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def 读台账(根):
    账 = 读json(os.path.join(根, 台账册))
    return 账 if isinstance(账, dict) else {}


def 写台账(根, 账):
    写文本(
        os.path.join(根, 台账册),
        json.dumps(账, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


# ---- 签名 / 错题集 ----------------------------------------------------------


def 签名(行):
    """把时间戳、路径、数字、会话号抹掉，取首行文字当签名。"""
    s = 时间戳.sub("<时间>", str(行 or "").strip())
    s = 时刻.sub("<时间>", s)
    s = 路径们.sub("<路径>", s)
    s = 会话们.sub("<会话>", s)
    s = 数字们.sub("<数>", s)
    s = 空白.sub(" ", s).strip()
    return s[:300]


def 类别(行):
    for 名, 式 in 类别们:
        if 式.search(行):
            return 名
    return "错误"


def 错题集路(根):
    return os.path.join(根, 错题集相对)


def 读错题集(根):
    路 = 错题集路(根)
    return 读文本(路) if os.path.isfile(路) else ""


def 切块(文本):
    """返回 (行列表, [[编号, 起行, 止行]…])，行号 0 起。"""
    行们 = 文本.splitlines()
    块们 = []
    for 序, 行 in enumerate(行们):
        匹配 = 标题行.match(行)
        if 匹配:
            块们.append([匹配.group(1), 序])
    for i in range(len(块们)):
        块们[i].append(块们[i + 1][1] if i + 1 < len(块们) else len(行们))
    return 行们, 块们


def 错题库(根):
    """[{编号, 起, 止, 行签们, 症状}…]，一次查里只算一遍。"""
    文本 = 读错题集(根)
    if not 文本:
        return []
    行们, 块们 = 切块(文本)
    库 = []
    for 编号, 起, 止 in 块们:
        块文 = "\n".join(行们[起:止])
        症状 = 块文
        匹配 = re.search(r"\*\*症状\*\*：(.+)", 块文)
        if 匹配:
            症状 = 匹配.group(1)
        库.append(
            {
                "编号": 编号,
                "行签们": [签名(行) for 行 in 行们[起:止] if 行.strip()],
                "症状": 症状,
                "症状净": 净文(症状),
            }
        )
    return 库


def 去占位(签):
    for 占 in ("<路径>", "<时间>", "<会话>", "<数>", " "):
        签 = 签.replace(占, "")
    return 签


def 净文(文本):
    """抹掉占位但留下空格：给片段比对用，别把两个词粘成一个。"""
    s = 签名(文本)
    for 占 in ("<路径>", "<时间>", "<会话>", "<数>"):
        s = s.replace(占, " ")
    return 空白.sub(" ", s).strip()


# 判重只认「有区分度片段」。下面这几类词满屏都是，拿它们当共同证据等于没判：
#   日志框架/套件名（switchman、dsh）、通用报错词（error、traceback、failed、失败、错误、异常、警告）、
#   通用技术词（session、python、exe、http、200、none、true、false）、英文虚词与日志噪声（cannot、the、exit、status…）。
# 另外「纯数字 / 纯标点 / 长度小于 3」的片段一律不算证据，由 有区分度() 挡掉。
停用片段 = frozenset(
    """
    switchman dsh error errors traceback exception critical fatal failed failure fail
    warning warnings warn session sessions python exe http https none null true false
    cannot can read reading properties undefined the and for with from this that
    exit code status active agent subagent spawn node npm log logger stack
    """.split()
) | frozenset(
    """失败 错误 异常 警告 出错 崩溃 报错 问题 无法 不可用 不影响交接 回落到压缩交接""".split()
)


def 有区分度(片):
    """长度 ≥3、不是停用词、不是纯数字/纯标点，才配当证据。"""
    if not 片 or len(片) < 3:
        return False
    if not re.search(r"[0-9A-Za-z\u4e00-\u9fff]", 片):
        return False
    if re.fullmatch(r"[0-9]+", 片):
        return False
    return 片.lower() not in 停用片段


def 片段们(行):
    """错误行里能当证据的片段：模块名、函数名、具体的报错主短语；通用词一律不算。"""
    净 = 净文(行)
    片 = set()
    for 匹配 in re.finditer(r"[A-Za-z_][A-Za-z0-9_]{2,}", 净):
        片.add(匹配.group(0))
    # 英文两词短语（cannot archive 这类）；两个词都是停用词的（the session、active subagent）不算
    for 匹配 in re.finditer(r"([A-Za-z_][A-Za-z0-9_]{2,})[ \t]+([A-Za-z_][A-Za-z0-9_]{2,})", 净):
        合 = 匹配.group(1) + " " + 匹配.group(2)
        if len(合) >= 8 and not all(词.lower() in 停用片段 for 词 in 合.split(" ")):
            片.add(合)
    for 块 in re.split(r"[^\w\u4e00-\u9fff]+", 净):
        if 块 and re.search(r"[\u4e00-\u9fff]", 块):
            片.add(块)
    return {块 for 块 in 片 if 有区分度(块)}


def 文中含(文本, 片):
    """中文按子串，英文按整词（免得 read 命中 reading、bac 命中 backup）。"""
    if re.search(r"[\u4e00-\u9fff]", 片):
        return 片 in 文本
    return (
        re.search(r"(?<![0-9A-Za-z_])%s(?![0-9A-Za-z_])" % re.escape(片), 文本, re.I)
        is not None
    )


def 命中片段(行, 题, 片们=None):
    """(盘问单里写的共同片段, 分数)；够不上门槛就返回 ("", 0)。

    门槛：至少共享一个 ≥4 字的有区分度片段；或共享两个以上 3 字片段。
    """
    共 = [块 for 块 in (片们 if 片们 is not None else 片段们(行)) if 文中含(题["症状净"], 块)]
    if not 共:
        return "", 0
    长 = sorted((块 for 块 in 共 if len(块) >= 4), key=lambda 块: (len(块), 块))
    if 长:
        return 长[-1], 10 + len(长[-1])
    短 = sorted(块 for 块 in 共 if len(块) == 3)
    if len(短) >= 2:
        return "、".join(短[:3]), len(短)
    return "", 0


def 找题(库, 行, 片们=None):
    """返回 (编号, 共同片段)；先整行同签名，再按有区分度片段命中症状。

    够不上门槛就是新账，不许硬凑。
    """
    净 = 去占位(签名(行))
    if 净:
        for 题 in 库:
            # 整行跟那条的症状一字不差：判同一条，盘问单直接写「第几号」
            if 去占位(题["症状"]) == 净:
                return 题["编号"], ""
            for 行签 in 题["行签们"]:
                if 行签 and 去占位(行签) == 净:
                    return 题["编号"], ""
    if 片们 is None:
        片们 = 片段们(行)
    最好 = ("", "")
    最好分 = 0
    for 题 in 库:
        片, 分 = 命中片段(行, 题, 片们)
        if 分 > 最好分:
            最好 = (题["编号"], 片)
            最好分 = 分
    return 最好


def 下一编号(文本):
    最大 = 0
    for 匹配 in re.finditer(r"LOCAL-(\d{3,})", 文本):
        最大 = max(最大, int(匹配.group(1)))
    return "LOCAL-%03d" % (最大 + 1)


def 数错(根, 相对):
    次数 = 0
    最后 = ""
    for 笔 in 读json行(os.path.join(根, 错误册)):
        if 规范化(根, 笔.get("程序")) == 相对:
            次数 += 1
            最后 = str(笔.get("出错于") or 最后)
    return 次数, 最后


def 记错误(根, 相对, 出口, 位置, 类别名, 编号, 签, 行):
    追加一行(
        os.path.join(根, 错误册),
        json.dumps(
            {
                "程序": 相对,
                "出口": 出口,
                "出错于": 现在(),
                "位置": 位置,
                "类别": 类别名,
                "编号": 编号,
                "签名": 签,
                "首行": str(行)[:300],
            },
            ensure_ascii=False,
        ),
    )


def 盘问单(位置, 类别名, 编号, 次数, 行, 像=""):
    if 编号 and 像:
        题 = "像 %s，共同出现『%s』" % (编号, 像)
    elif 编号:
        题 = "第 %s 号" % 编号
    else:
        题 = "新账"
    return "\n".join(
        [
            "—— 盘问单 ——",
            "错在哪一行：%s" % 位置,
            "哪一类：%s" % 类别名,
            "错题集：%s" % 题,
            "这是第 %d 次" % 次数,
            "四问：判重过了没？ 什么条件下会犯？ 根因是哪一步错了？ 解法与预防是什么？",
        ]
    )


# ---- --查 / --报 ------------------------------------------------------------


def 查(根, 追旧账=False, 全出=False, 出=None):
    """读已挂出口的新增错误行、出盘问单。

    2026-11-14 02:28：加 `出`（列表）——写轴那边改成同一进程里调它，不再起子进程；
    给了列表就往里收，不给照旧 print（命令行单跑时用的就是这条老路）。
    """
    挂在 = 读侦测册(根)
    位 = 读读取位(根)
    账 = 读台账(根)
    库 = 错题库(根)
    位变了 = False
    账变了 = False
    最后单 = ""
    总 = 0
    已出 = 0
    for 相对 in sorted(挂在):
        笔 = 挂在[相对]
        出口 = str(笔.get("出口") or "").strip()
        if not 出口 or 出口.lower() == "stderr":
            continue
        出口路 = 出口 if os.path.isabs(出口) else os.path.join(根, 出口)
        if not os.path.isfile(出口路):
            continue
        键 = 规范化(根, 出口路)
        大小 = os.path.getsize(出口路)
        # 没有记录过偏移就从当前末尾起算（老行不重复报）；只有 --追旧账 才从 0 读
        偏移 = 0 if 追旧账 else int(位.get(键, 大小))
        if 偏移 > 大小:
            偏移 = 0
        if 偏移 >= 大小:
            continue
        with open(出口路, "rb") as 文件:
            文件.seek(0)
            起始行 = 文件.read(偏移).count(b"\n") + 1
            文件.seek(偏移)
            新 = 文件.read()
        末尾换行 = 新.rfind(b"\n")
        if 末尾换行 < 0:  # 半行还没写完，下次再看
            continue
        用 = 新[: 末尾换行 + 1]
        位[键] = 偏移 + len(用)
        位变了 = True
        for 序, 行 in enumerate(用.decode("utf-8", "replace").splitlines()):
            行 = 行.strip()
            if not 行 or not 错误行.search(行):
                continue
            签 = 签名(行)
            类 = 类别(行)
            片们 = 片段们(行)
            编号, 像 = 找题(库, 行, 片们)
            旧 = 账.get(签) if isinstance(账.get(签), dict) else {}
            旧号 = str(旧.get("编号") or "") if 旧.get("已落账") else ""
            次数 = int(旧.get("次数", 0)) + 1 if 旧 else 1
            首次 = 旧.get("首次见于") or 现在()
            账[签] = {
                "编号": 编号 or 旧号,
                "次数": 次数,
                "首次见于": 首次,
                "最后一次见于": 现在(),
            }
            if 旧.get("已落账"):
                账[签]["已落账"] = True
            账变了 = True
            位置 = "%s:%d" % (出口 if os.path.isabs(出口) else 出口, 起始行 + 序)
            记错误(根, 相对, 出口, 位置, 类, 编号, 签, 行)
            总 += 1
            if 全出 or 已出 < 5:
                单 = 盘问单(位置, 类, 编号, 次数, 行, 像)
                最后单 = 单
                if 出 is None:
                    _说(单)
                else:
                    出.append(单)
                已出 += 1
    if 总 > 已出:
        _多 = "还有 %d 张没出，加 --全出 才全给" % (总 - 已出)
        if 出 is None:
            _说(_多)
        else:
            出.append(_多)
    if 位变了:
        写读取位(根, 位)
    if 账变了:
        写台账(根, 账)
    if 最后单:
        写文本(os.path.join(根, 最近盘问), 最后单 + "\n")
    return 0


def 报(根):
    路 = os.path.join(根, 最近盘问)
    if not os.path.isfile(路):
        _说("还没有盘问单（先跑一次 --查）")
        return 0
    sys.stdout.write(读文本(路))
    return 0


# ---- --塞：把答好的四层写进错题集 ------------------------------------------


def 备份错题集(根, 文本):
    时间名 = datetime.now().strftime("%Y%m%d-%H%M%S")
    备份路 = os.path.join(根, 备份目录, "错题集-%s.md" % 时间名)
    写文本(备份路, 文本)
    return 备份路


def 塞(根, 答路):
    路 = 答路 if os.path.isabs(答路) else os.path.join(根, 答路)
    if not os.path.isfile(路):
        _说("找不到答案文件：%s" % 答路, file=sys.stderr)
        return 2
    try:
        答 = json.loads(读文本(路))
    except ValueError as 错:
        _说("答案文件不是合法 JSON：%s" % 错, file=sys.stderr)
        return 2
    if not isinstance(答, dict):
        _说("答案文件要是一个 JSON 对象。", file=sys.stderr)
        return 2
    必填 = ("标题", "症状", "根因", "解法", "失败类型", "预防", "锁在哪", "签名")
    缺 = [键 for 键 in 必填 if not str(答.get(键) or "").strip()]
    if 缺:
        _说("答案缺字段：%s" % "、".join(缺), file=sys.stderr)
        return 2
    签 = str(答["签名"]).strip()

    文本 = 读错题集(根)
    行们, 块们 = 切块(文本)
    库 = 错题库(根)
    账 = 读台账(根)
    旧账 = 账.get(签) if isinstance(账.get(签), dict) else {}
    编号 = str(旧账.get("编号") or "") or 找题(库, 签)[0]
    目标 = None
    if 编号:
        目标 = next((i for i, 块 in enumerate(块们) if 块[0] == 编号), None)
        if 目标 is None:
            编号 = ""
    if not 编号:
        编号 = 下一编号(文本)
    今天 = 现在()[:10]
    备份 = 备份错题集(根, 文本)

    if 目标 is None:
        次数 = 1
        首次文 = "%s，%s" % (编号, 今天)
        块 = "\n".join(
            [
                "",
                "## %s %s" % (编号, str(答["标题"]).strip()),
                "**第几次**：1（首次 %s）" % 首次文,
                "",
                "**症状**：%s" % str(答["症状"]).strip(),
                "**根因**：%s" % str(答["根因"]).strip(),
                "**解法**：%s" % str(答["解法"]).strip(),
                "**失败类型**：%s" % str(答["失败类型"]).strip(),
                "**预防**：%s" % str(答["预防"]).strip(),
                "**锁在哪**：%s" % str(答["锁在哪"]).strip(),
                "",
            ]
        )
        新文本 = 文本 + ("" if not 文本 or 文本.endswith("\n") else "\n") + 块
    else:
        起, 止 = 块们[目标][1], 块们[目标][2]
        新行们 = list(行们)
        命中 = None
        for i in range(起, 止):
            匹配 = 第几次行.match(新行们[i])
            if 匹配:
                命中 = (i, 匹配)
                break
        if 命中:
            i, 匹配 = 命中
            次数 = int(匹配.group(1)) + 1
            首次文 = "%s，%s" % (匹配.group(2), 匹配.group(3))
            新行们[i] = "**第几次**：%d（首次 %s）" % (次数, 首次文)
        else:
            次数 = int(旧账.get("次数", 0)) + 1
            首次文 = "%s，%s" % (str(旧账.get("首次见于") or 今天)[:10], 今天)
            新行们.insert(起 + 1, "**第几次**：%d（首次 %s）" % (次数, 首次文))
        新文本 = "\n".join(新行们) + "\n"

    写文本(错题集路(根), 新文本)

    # 写完扫回来：新块真在里面、编号唯一
    校验文 = 读错题集(根)
    _校验行, 校验块 = 切块(校验文)
    号们 = [块[0] for 块 in 校验块]
    if 行们 is not None and (编号 not in 号们 or 号们.count(编号) != 1):
        写文本(错题集路(根), 文本)
        _说("写完扫回没通过（%s 不在或重号），已还原备份。" % 编号, file=sys.stderr)
        return 1

    账[签] = {
        "编号": 编号,
        "次数": 次数,
        "首次见于": str(旧账.get("首次见于") or 首次文.replace("，", " ")[:19]),
        "最后一次见于": 现在(),
        "已落账": True,
    }
    写台账(根, 账)
    if 目标 is None:
        _说("塞进 %s（第 %d 次）" % (编号, 次数))
    else:
        _说("%s 次数 → %d" % (编号, 次数))
    return 0


# ---- --表 / --说明 / --全量 -------------------------------------------------


def 打表(根, 目录们):
    挂在 = 读侦测册(根)
    已挂 = sorted(挂在)
    if 已挂:
        _说("已挂侦测 %d 个：" % len(已挂))
    else:
        _说("已挂侦测 0 个")
    for 相对 in 已挂:
        笔 = 挂在[相对]
        次数, 最后 = 数错(根, 相对)
        行 = "【已挂】%s｜盯：%s｜挂于 %s｜累计错 %d 次" % (
            相对,
            笔.get("出口") or "",
            笔.get("挂于") or "（没记）",
            次数,
        )
        if 次数 and 最后:
            行 += "，最后一次 %s" % 最后
        _说(行)
    文件们 = 找文件(根, 目录们)
    已挂集合 = set(已挂)
    没挂 = sum(1 for 路 in 文件们 if 相对路(根, 路) not in 已挂集合)
    _说("另有 %d 个程序没挂侦测" % 没挂)
    return 0


def 收轴变量(源码):
    变量 = set()
    行们 = 源码.splitlines()
    for _ in range(3):
        新 = set()
        for 行 in 行们:
            if 行.lstrip().startswith("#"):
                continue
            匹配 = 赋值.match(行)
            if not 匹配:
                continue
            名 = 匹配.group(1)
            if 名 in 变量 or 名 in 新:
                continue
            右 = 行[匹配.end():]
            if 轴字面.search(右) or 轴路径调用.search(右):
                新.add(名)
            elif 路径拼装.search(右) and any(
                re.search(r"(?<!\w)%s(?!\w)" % re.escape(x), 右) for x in (变量 | 新)
            ):
                新.add(名)
        if not 新:
            break
        变量 |= 新
    return 变量


def 写行号(源码):
    行号们 = set()
    for 匹配 in 写模式.finditer(源码):
        行号们.add(源码.count("\n", 0, 匹配.end() - 1) + 1)
    for 匹配 in 写别.finditer(源码):
        行号们.add(源码.count("\n", 0, 匹配.start()) + 1)
    return 行号们


def 疑似写(源码):
    行号们 = 写行号(源码)
    if not 行号们:
        return False
    变量们 = 收轴变量(源码)
    行们 = 源码.splitlines()
    for 号 in 行号们:
        窗口 = "\n".join(行们[max(0, 号 - 4) : 号])
        if 轴字面.search(窗口):
            return True
        for 名 in 变量们:
            if re.search(r"(?<!\w)%s(?!\w)" % re.escape(名), 窗口):
                return True
    return False


def 看一份(源码):
    碰 = bool(
        碰轴_路径.search(源码)
        or 碰轴_正本.search(源码)
        or 碰轴_入口.search(源码)
    )
    声明 = None
    for 行 in 源码.splitlines()[:10]:
        匹配 = 声明行.search(行)
        if 匹配:
            声明 = (匹配.group(1), 匹配.group(2))
            break
    return 碰 or 声明 is not None, 声明, 疑似写(源码)


def 跑全量(根, 目录们):
    挂在 = 读侦测册(根)
    文件们 = 找文件(根, 目录们)
    还没挂 = []
    for 路 in 文件们:
        相对 = 相对路(根, 路)
        if 相对 in 挂在:
            continue
        还没挂.append((相对, 看一份(读文本(路))))
    碰轴们 = [(相对, 看见) for 相对, 看见 in 还没挂 if 看见[0]]
    写轴们 = [
        相对
        for 相对, 看见 in 碰轴们
        if 看见[2] and os.path.basename(相对) not in 白名单
    ]
    _说(
        "--全量 扫描 %d 个程序：已挂 %d / 没挂 %d"
        % (len(文件们), len(挂在), len(还没挂))
    )
    _说(
        "没挂的里面疑似碰轴的有 %d 个（其中疑似往轴上写 %d 个）："
        % (len(碰轴们), len(写轴们))
    )
    for 相对, _ in 碰轴们:
        _说("  %s%s" % (相对, "  [疑似往轴上写]" if 相对 in 写轴们 else ""))
    return 0


# ---- 挂 / 摘 / 跑 -----------------------------------------------------------


def 挂上(根, 目标, 出口, 为什么):
    相对 = 规范化(根, 目标)
    if not 相对:
        _说("没给程序路径。", file=sys.stderr)
        return 2
    全 = 相对 if os.path.isabs(相对) else os.path.join(根, 相对)
    if not os.path.isfile(全):
        _说("找不到这个文件，没挂：%s" % 相对, file=sys.stderr)
        return 2
    出口 = str(出口 or 默认出口).strip() or 默认出口
    出口键 = 默认出口 if 出口.lower() == "stderr" else 规范化(根, 出口)
    记侦测笔(
        根,
        {
            "动作": "挂",
            "程序": 相对,
            "出口": 出口键,
            "挂于": 现在(),
            "为什么": 为什么 or "本人要挂这个侦测（没写理由）",
        },
    )
    _说("挂上了：%s（盯：%s）" % (相对, 出口键))
    if 出口键 != 默认出口:
        位 = 读读取位(根)
        if 出口键 not in 位:
            出口路 = 出口键 if os.path.isabs(出口键) else os.path.join(根, 出口键)
            位[出口键] = os.path.getsize(出口路) if os.path.isfile(出口路) else 0
            写读取位(根, 位)
    _说(说明文字())
    return 0


def 摘下(根, 目标, 为什么):
    相对 = 规范化(根, 目标)
    if not 相对:
        _说("没给程序路径。", file=sys.stderr)
        return 2
    if 相对 not in 读侦测册(根):
        _说("它本来就没挂：%s" % 相对)
        return 0
    记侦测笔(
        根,
        {"动作": "摘", "程序": 相对, "摘于": 现在(), "为什么": 为什么 or "本人要摘这个侦测"},
    )
    _说("摘掉了：%s（册子里留了记录，它的日志以后不碰）" % 相对)
    return 0
