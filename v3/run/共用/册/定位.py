# coding: utf-8
"""定位：先决定「问的是哪一格 / 哪段时间 / 常设哪一册哪一节」，再取内容。

设计（2026-11-02，智谱 + WB 定论 + 木木的双轨想法）：
  记亿不是 1623 段平铺的文本，是一批有边界的单位。
  一段记忆的位置 =（实体，时间）这个坐标点：
      实体轴 → 抽屉格（一件东西一行，格里有现行状态、变更史、别名行）
      时间轴 → 片（按时间切，一片一段时间）
  问题就是个带约束的坐标查询：
      只带实体 → 只走实体轴
      只带时间 → 只走时间轴
      两者都带 → 双轨，取交集（「昨天做这个球都出了哪些问题」= 球 × 昨天）
      交集为空 → 降级成单轴（实体轴优先），不硬凑

三条硬约束：
  一、影子块/别名只当「门牌」，不当答案；定位只产出单位，不产出来源。
  二、智谱不可用时**跳过终判**（不是停手，也不是自己编）：走本地粗筛的结果。
  三、空档要显式：那段时间没记录就说没记录，不许让时间轴看起来连续。

# DECISION: 认格 / 认节从 route.py 搬进册 | when: 2026-11-13 | cause: 这两样是纯查询，册得能自己站稳，不许反过来咬工地根上的 route
# DECISION: 库路径每次问 路径.库当前()，import 那一刻不算路径 | when: 2026-11-13 | cause: 册的规矩——import 不干活
# DECISION: 候选筛默认从「关」改成「仅剔死」| when: 2026-11-19 | cause: 60 格里 15 条是十一格时代老名、6 条柜里已经没有了；木木 2026-11-19 点头——默认只剔柜里没有的、同名合并（约 60→50），不压前 3、不截断。回退两条口子：DSH_候选筛=0 / 关 / off 整门不筛（认格还是原样 60 格，一个字节不变）；DSH_候选筛=1 / 全量 走改动前那套「剔死＋按词面截前 3」
两样都是纯查询：只回答「问的是哪儿」，不判「要不要出声」，也不吐段。
"""
import os
import re
import sqlite3

from . import 回话, 外呼, 路径, 存储, 切词  # 终判那句只问外呼册（全库只有它拿密钥、连外网）
from .时间词 import parse_time

_cells = None
_cells_mtime = -1

# 认格这一门外呼给多少秒（2026-11-18 11:20，WB 回执第四条定的）。
# 实测同一问 2.0 / 4.1 / 43.4 / 107.0 / 127.0 秒，长尾是「慢」不是「坏」，固定上限怎么设
# 都会切掉一部分真答案；所以上限取短值，超时就记「没问到」——那是常态、可记账，
# 不该让它变成「抽屉说不是」。不重试：重试翻倍延迟，对「就是慢」的题没用。
#
# DECISION: 25 → 60（2026-11-19 06:08）| cause: 门开七道归因出来，五道空手全是
# 25 秒 TimeoutError（见 work\门开七道-0517\报表.md），而同一批实测里有 43.4 秒才
# 回来的真答案——25 是抽签，不是门。放到 60 能收住 43 秒那档；107/127 秒那两道仍
# 会切，但真对话里让人等两分钟已经算坏了，那不是超时救得了的，是外呼本身慢。
认格上限 = 60



def 库路():
    """当前该读哪份库：跟 config.DB 同一条口径（DB_INDEX 优先），但每次问 路径。

    原来这是模块级 DB = str(config.DB)——import 那一刻就算路径，册里不许这么干。
    """
    return str(路径.库当前())


# ---------------------------------------------------------------- 格

def cells(告警=None):
    """十一格：锚点、标题、别名行。别名行是定位的门牌，缺了准度就掉。

    读不到 / 查到 0 条这些事随返回值带回去：回的是 回话.表，多一份 .warn。
    """
    global _cells, _cells_mtime
    # 库文件动过就重读：重建索引后格子内容/别名可能变了，永久缓存等于「安静地用过期数据」。
    try:
        mt = os.path.getmtime(库路())
    except OSError:
        mt = 0
    if _cells is not None and mt == _cells_mtime:
        return _cells
    warn = 告警 if 告警 is not None else []
    out = []
    try:
        con = 存储.开()
        rows = list(con.execute(
            "SELECT anchor, text FROM segments WHERE sid='ac000005' ORDER BY anchor"))
        con.close()
    except (sqlite3.Error, 存储.库坏, FileNotFoundError) as e:
        # 库坏了不该炸断整条检索链：返回空表，上层自然走「定位不到 → 闭嘴」。
        warn.append("读抽屉格失败（%s），本次不做抽屉定位" % e)
        _cells, _cells_mtime = 回话.表([], warn=warn), mt
        return _cells
    for anchor, text in rows:
        head = alias = ""
        for ln in (text or "").splitlines():
            s = ln.strip()
            if not head and s.startswith("#"):
                head = s.lstrip("# ").strip()
            if s.startswith("找我的说法"):
                alias = s.split("：", 1)[-1].strip()
        if head:
            out.append({"anchor": anchor, "head": head, "alias": alias})
    if not out:
        warn.append("抽屉格查到 0 条（sid='ac000005' 可能失效）——实体轴会永远不命中")
    _cells, _cells_mtime = 回话.表(out, warn=warn), mt    # 缓存存带 warn 的表，第二次起别把诊断丢了
    return _cells


# ---------------------------------------------------------------- 候选筛（2026-11-18）

# 为什么要这一层（木木 2026-11-18 16:17 点名、WB 14:24 给的法子）：
# 认格一次把 60 条抽屉名全塞给模型，里头混着 15 条十一格时代的老名（带日期尾巴、没坐标），
# 其中 6 条柜里已经没有了；门开了模型也挑不中柜里真有的格（17 道里 11 道）。
# 这里先用**本地词面**把候选压到 1–3 个：问句实词 × 格名 / 别名 / 柜里的「说法」，
# 不调模型；筛完照样让模型确认。默认是「仅剔死」（2026-11-19 木木点头，只剔柜里
# 已经没有的旧条目、同名合并，约 60→50，不压前 3、不截断）；要整门不筛就设
# DSH_候选筛=0 / 关 / off，走的老路一个字节都不变；要回改动前那套「剔死＋截前 3」
# 就设 DSH_候选筛=1 / 全量。回退随时可做，不用改代码。

筛_上限 = 3

# 老条目名 → 柜格名。跟 run\分拣尺.py 的「旧名」是同一张事实表：
# 01–15 是十一格时代的老名，柜是 50 格干净名；空字符串 = 柜里已经没有这一格。
_旧名 = {
    "换壳（自动开新会话这件事）": "换壳",
    "鼠标侧键听写": "侧键",
    "摘要引擎从 3B 换到 7B": "",
    "记忆检索（四层编号：A 切分 / B 召回 / C 排序 / D 判决）": "检索层",
    "记忆该怎么做（还没开工）": "",
    "球和桌面挂件融合（2026-11-01 09:35 立项，还没开工）": "球（挂件）",
    "说话和变声那套链（2026-10-30 定，2026-11-02 从流水账补成条目）": "说话方式",
    "后台服务起子进程别弹黑窗（2026-11-01 20:29 修好）": "",
    "任务先派鸡蛋（2026-11-01 10:15 定，当天放宽）": "",
    "电池坏了要报告并停手（2026-11-01 21:00 定）": "",
    "悬浮球（球）": "球（挂件）",
    "时间轴（顺时间爬的那条腿）": "时间轴",
    "音表（语音转文字的错字兜底）": "",
    "错题集（踩过的坑）": "错题集",
    "中文结构（中文何时算说完、词边界怎么划）": "中文结构",
}


def 净名(名):
    """去掉 DB 标题尾巴上那个「（工具架 1.6）」——柜里的格名不带它。

    跟 分拣尺.净 同一条口径；两边都在用，写在册里这一份是检索这条路的。
    """
    return re.sub(r"[（(][^（）()]*架\s*\d+\.\d+[）)]\s*$", "", str(名 or "").strip()).strip()


def 筛模式():
    """候选筛三档：'仅剔死' / '全量' / '关'，默认『仅剔死』。

    DSH_候选筛=仅剔死 / 2 / only_dead → 仅剔死：只剔柜里已经没有的旧条目、同名合并
                                        （约 60→50），不压前 3、不截断
    DSH_候选筛=1 / 全量 / on / true / yes / 是
                                     → 全量：剔死 + 按词面截前 3（改动前的老口径）
    DSH_候选筛=0 / 关 / off / 否 / no / false / 不
                                     → 关：整门不筛，认格还是 cells() 60 格老路
    没设 / 其它值                       → 仅剔死（2026-11-19 木木点头改的默认）

    回退怎么用：想一个字节都不动就走老路，设 DSH_候选筛=0；想回到改动前那套
    「全量截前 3」，设 DSH_候选筛=1。两样都只动环境变量，不碰代码。
    """
    v = os.environ.get("DSH_候选筛", "仅剔死").strip().lower()
    if v in ("0", "关", "off", "否", "no", "false", "不"):
        return "关"
    if v in ("1", "全量", "on", "true", "yes", "是"):
        return "全量"
    return "仅剔死"


def 筛开着():
    """这一层开不开：默认开（『仅剔死』）；DSH_候选筛=0 / 关 / off 时关。"""
    return 筛模式() != "关"


def _候选条目(cs, 告警=None):
    """cells 的 60 条 → 候选条目：干净的柜格名、同名合并、柜里已没有的旧条目剔掉。

    返回 [{"anchor","head","alias"}]。读不到柜账时只按净名去重、不判死活——
    宁可退化成「没筛干净」，也不许因为柜账读不到就把抽屉整门关掉。
    """
    warn = 告警 if 告警 is not None else []
    柜 = {}
    try:
        from . import 抽屉
        账 = 抽屉.读()
        柜 = {x.get("名"): (x.get("说法") or "") for x in (账.get("格") or []) if x.get("名")}
    except Exception as e:  # noqa: BLE001 —— 柜账是筛子，不是闸；坏了退化成不去重
        回话.记(warn, "候选筛读不到柜账（%s: %s），这次只按抽屉名筛、不剔旧条目"
                     % (type(e).__name__, e))
    out = {}
    for c in cs:
        h = c["head"]
        名 = 净名(h)
        说法 = ""
        if 柜:
            if 名 in 柜:
                说法 = 柜[名]
            elif h in _旧名:
                名 = _旧名[h]
                if not 名:            # 柜里已经没有这一格
                    continue
                说法 = 柜.get(名, "")
            else:
                continue              # 净名不在柜里，也不是认得的旧条目：脏候选，不进
        if not 名:
            continue
        if 名 in out:
            # 老条目和新格指的是同一柜格：合成一格，别名并起来，别让模型看见两个同名格。
            a = (c.get("alias") or "").strip()
            if a and a not in out[名]["alias"]:
                out[名]["alias"] = (out[名]["alias"] + "、" + a).strip("、")
            continue
        alias = (c.get("alias") or "").strip()
        if 说法 and 说法 not in alias:
            alias = (alias + "；" + 说法).strip("；")
        out[名] = {"anchor": c["anchor"], "head": 名, "alias": alias}
    return list(out.values())


def _实词(q, 嚼过=None):
    """问句里能指向东西的词：优先用 咀嚼.嚼 拆好的「词」，没有就当场切。

    只留两字以上、不是功能词的那些（跟 咀嚼._内容词 同一条判据）。
    """
    词们 = []
    if isinstance(嚼过, dict):
        词们 = 嚼过.get("词") or []
    if not 词们:
        词们 = 切词.terms(q)
    return [w for w in 词们 if len(w) >= 2 and not 切词.is_func_word(w)]


def 筛候选(q, 嚼过=None, 告警=None, cs=None, 模式=None):
    """问模型之前先筛候选；不调模型、不改库。

    默认档（『仅剔死』，2026-11-19 木木点头）：只走 _候选条目（剔掉柜里已经没有的
    旧条目、同名合并，约 60→50），不按词面打分、不压前 3、不截断。
    模式='全量'：剔死后按词面压到 1–3 个（改动前的老口径）。
    模式='关'：整门不筛（调用方根本不该进这里，走 cells() 60 格老路）。

    全量档的打分：实词出现在格名里 +3，出现在别名/柜的说法里 +2。
    一处都不重合时**退回全柜名单**（只去掉柜里已没有的旧条目）——
    词面这一层没有信号就不替模型关门，宁可让它看 50 格，也不许筛出 0 格。
    """
    warn = 告警 if 告警 is not None else []
    条们 = _候选条目(list(cs) if cs is not None else cells(告警=warn), warn)
    if (筛模式() if 模式 is None else 模式) == "仅剔死":
        return 条们
    词 = _实词(q, 嚼过)
    打 = []
    for 条 in 条们:
        s = 0
        for w in 词:
            if w in 条["head"]:
                s += 3
            if w in 条["alias"]:
                s += 2
        if s:
            打.append((s, 条))
    if not 打:
        回话.记(warn, "候选筛：问句实词跟格名/别名没有一处重合，退回全柜 %d 格（只去掉柜里已没有的旧条目）"
                     % len(条们))
        return 条们
    打.sort(key=lambda x: (-x[0], x[1]["anchor"]))
    return [x[1] for x in 打[:筛_上限]]


# ---------------------------------------------------------------- 时间轴

def segs_in_dates(dates):
    """那几天各有几段**正文**，返回 {日期: 段数}（排除标准测试 ID）。

    数的是「那天开口说了几句话」，不是「那天有几条记录」。轴行是事后摘要，
    算进来就会把 11-05 报成 396（实际 386）——差的那 10 条全是轴。
    2026-11-11 A1：轴已另立 axis_rows，segments 里一格轴都没有，原来那句
    `AND kind≠'轴'` 成了空转的筛子，摘掉；排除那批 ac 条目的筛子还留着。
    2026-12-01（外审第 9 条）：原来写成 `sid NOT LIKE 'ac%'`，会把 sid 恰好以
    ac 开头的真实会话（生产库里 ac124d7d 有 30 段）也当成附件排掉；改成 回话
    的窄判据（只排长度 8、ac 开头、后六位全数字的标准测试 ID）。语义相同，一并收。
    """
    if not dates:
        return {}
    con = 存储.开()
    out = {}
    for d in dates:
        n = con.execute(
            "SELECT COUNT(*) FROM segments "
            "WHERE %s AND time LIKE ?" % 回话.非标准测试ID的SQL(),
            (d + "%",)).fetchone()[0]
        out[d] = n
    con.close()
    return out


# ---------------------------------------------------------------- 大模型终判

def _格行(条们):
    lines = []
    for i, c in enumerate(条们, 1):
        lines.append("第 %d 格：%s" % (i, c["head"]))
        if c["alias"]:
            lines.append("    （他可能这么问：%s）" % c["alias"][:160])
    return "\n".join(lines)


def _grid_text():
    return _格行(cells())


def _判体(候选, qs):
    """把候选格和要判的句子拼成一次终判的 prompt；候选 1–3 个时也走这一段。"""
    n = len(候选)
    都不是 = n + 1
    return """下面是一个人的记忆库抽屉里的 %d 个格子（分六架：工具、事情、人、感情、物、推翻的东西），
每格记一个工具、一个做法或一件事。格子后面括号里，是他自己以前可能怎么问这件事。

%s

第 %d 格：以上都不是（问的事跟上面 %d 格无关）

下面是 %d 句话。请逐句判断：这句话问的是第几格？最多选两个（确实跨两格时才选两个）。

规矩：
一、只看意思对不对得上，不要被用词不同骗了。他可能完全不说格子的名字。
二、上面 %d 格讲的事跟这句话明显不是一回事，就选第 %d 格，不要硬凑。
三、第 %d 格是正经答案，不是兜底。

输出格式，每句一行，严格照这个，不要解释：
1. 7
2. %d
3. 3,7

以下：
%s
""" % (n, _格行(候选), 都不是, n, len(qs), n, 都不是, 都不是, 都不是,
       "\n".join("%d. %s" % (i + 1, q) for i, q in enumerate(qs)))


def _解析(txt, 候选数):
    """模型回话 → {第几句: [格序号...]}；1..候选数+1（最后一格是「都不是」）。"""
    picks = {}
    for m in re.finditer(r"(?m)^\s*(\d+)[.、:：]\s*([\d,，\s]+)$", txt):
        idx = int(m.group(1))
        nums = [int(x) for x in re.findall(r"\d+", m.group(2))]
        picks[idx] = [x for x in nums if 1 <= x <= 候选数 + 1]
    return picks


def judge(qs, timeout=180, 告警=None, 候选表=None):
    """一次判一批。返回 [ [格序号...] 或 [] ]，顺序跟 qs 对齐；None 表示终判不可用。

    候选表=None：老路，把 cells() 全塞进去、一次问完——候选筛关着时就走这条，原样不动。
    候选表=[[格, ...], ...]：每句只拿筛出来的候选（跟 qs 对齐），一句一问；
      序号是**候选表里那一组的序号**，调用方拿同一组往下映射锚点。

    2026-11-17 03:35 修：这段 prompt 还停在抽屉只有十一个「工具」格的时候，柜子长到
    六架 51 格以后没人回来改——于是模型照 prompt 的「第 12 格＝以上都不是」答 12，
    15 这类真格号又被 `1 <= n <= 12` 这道过滤扔掉。四道口语题零认格就是这么来的
    （③中文结构模型明明答了 15，被过滤成空）。现在格数和「都不是」那一格都按实际算。
    """
    if not qs:
        return []
    if 候选表 is not None:
        out = []
        for q, 候选 in zip(qs, 候选表):
            候选 = list(候选 if 候选 is not None else cells(告警=告警))
            txt = 外呼.chat(_判体(候选, [q]), timeout=timeout, 告警=告警)
            if txt is None:
                return None
            picks = _解析(txt, len(候选))
            if not picks:
                回话.记(告警, "终判一句都没解析出来（候选筛后的 prompt）")
            out.append([x for x in picks.get(1, []) if x != len(候选) + 1])
        return out
    cs = cells(告警=告警)
    txt = 外呼.chat(_判体(cs, qs), timeout=timeout, 告警=告警)
    if txt is None:
        return None
    picks = _解析(txt, len(cs))
    out = []
    for i in range(len(qs)):
        nums = picks.get(i + 1, [])
        out.append([x for x in nums if x != len(cs) + 1])
    if len(picks) < len(qs):
        # 模型输出格式歪了、漏了几行：那些句会被当成「都不是」，跟「模型认真判了 12」不可区分。
        回话.记(告警, "终判只解析出 %d/%d 行，其余按「都不是」处理" % (len(picks), len(qs)))
    return out


# ---------------------------------------------------------------- 单条定位

RE_ACT = re.compile(r"聊|做|弄|干|说|提|发生|忙|搞|修|改|定|讲|写|试|调|跑|弄过|在做|干了|"
                    r"查|找|测|验|建|删|配|装|换|删掉")


def route(q, use_llm=True, 嚼过=None, 定向=None, 告警=None, 筛=None):
    """返回定位结果（2026-11-18 11:20 按木木＋WB 的口径把三个量拆开）：
       cells  —— 命中的格锚点列表（空 = 这一层没交出东西，不等于「不是」）
       time   —— 时间轴的标签
       dates  —— 具体日期（None = 有时间意图但说不出哪天）
       hits   —— {日期: 那天的聊天段数}，用来判断空档
       外呼   —— '问了' / '没问到'（问了，模型超时或没密钥没回话）/ '没问'（use_llm=False）
       track  —— '实体' / '时间' / '双轨' / '都不是' / '没问' / '没问到'
                 「都不是」只表示「问了，模型说哪一格都不是」这一种情况；
                 「没问到」「没问」各自单列，不许再冒充「都不是」。
       skipped—— 等同于 外呼 != '问了'（量具那一层按这个判「没进门」）
       note   —— 冲突和异常都写在这儿（不许静默）
    嚼过 = 咀嚼.嚼() 的返回；给了就直接用里面那份时间，不再问第二遍时间词。
    定向 = 咀嚼.分析() 的返回。**它只当先验提示，不再当关门的证据**（见下面那段注释）；
      归谁含「认格」、模型却判「哪一格都不是」→ note 记下这条冲突。
    筛 = 候选筛开不开；None（默认）看环境变量 DSH_候选筛。默认『仅剔死』：
      只剔柜里已经没有的旧条目、同名合并（约 60→50）再交给模型确认；
      筛=True 也是这一档（显式开＝走默认档），筛=False 就是关；
      DSH_候选筛=1 / 全量 时剔死后按词面压到 1–3 个；DSH_候选筛=0 / 关 / off 时
      整门不筛，走老路（60 格全塞）。
    """
    warn = 告警 if 告警 is not None else []
    归 = list((定向 or {}).get("归谁") or []) if isinstance(定向, dict) else []
    if isinstance(嚼过, dict) and "时间" in 嚼过:
        t = 嚼过.get("时间") or {}
        label, dates = t.get("哪天"), t.get("日期")
    else:
        label, dates = parse_time(q)
    hits = segs_in_dates(dates) if dates else {}
    # 2026-11-18 11:20 撤闸（木木 11:05 判「这是定位的问题」＋ WB 11:15 回执第一条）。
    #
    # 原来这儿是一道闸：定向（归谁）里不含「认格」，就整门不调模型判格，「省掉那通外呼」。
    # 撤掉的理由只有一句：「归谁」的任何取值都没有承诺过「别层一定没有」——
    #   · 「时间片」只是「这句带时间」，2026-11-17 03:45 已经因为这个理由摘过一次；
    #   · 「找相关」是兜底，意思是「没有明确归属」，也就是「问得含糊」；
    #     含糊的句子最不该预先关抽屉（含糊时规则判不准，模型反而可能找对）；
    #   · 「认节」是另一扇门（常设册节），它开着不等于抽屉里没有。
    # 实测（2026-11-18 11:0x，17 道真题带原话锚）：5 道被这道闸关掉，
    # 而强迫问的时候 5 道全部命中 1 格，其中 3 道最终落偏、没落到原话页。
    #
    # 代价照实说：每题多付一次认格外呼（实测 4–127 秒，中位约 10 秒）。
    # 所以外呼给了个短上限 认格上限，超时记「没问到」——不许冒充「都不是」。
    # WB 的第二条（本地先把 60 格筛成候选再问）现在做出来了，而且 2026-11-19 木木
    # 点头改了默认：不设环境变量就走「仅剔死」——只剔柜里已经没有的旧条目、同名合并
    # （约 60→50），不压前 3、不截断。两条回退口子：DSH_候选筛=0 / 关 / off 整门不筛
    # （认格还是原样 60 格，走老路）；DSH_候选筛=1 / 全量 走改动前那套「剔死＋截前 3」。
    # 默认改成『仅剔死』的理由：全量档的词面天花板压不住（17 道真题里常有该收的格被
    # 截掉），而 60 格里真正该走的只有那 15 条老名/死条目；只剔死既少 10 条噪声，
    # 又不替模型关门。
    要判格 = bool(use_llm)
    模 = 筛模式() if 筛 is None else ("仅剔死" if 筛 else "关")
    要筛 = 模 != "关"
    候选表 = None
    if 要判格 and 要筛:
        # 先筛再问：筛出来的这一组就是下面映射锚点用的那一组，两边必须是同一份。
        候选表 = [筛候选(q, 嚼过=嚼过, 告警=warn, 模式=模)]
    picks = judge([q], timeout=认格上限, 告警=warn, 候选表=候选表) if 要判格 else None
    if not 要判格:
        外呼 = "没问"
        # 这一叉原来漏了赋值，use_llm=False 走到下面 note = note外呼 就是 NameError
        # （WB 2026-11-18 11:40 复审挑出来的。生产上三个调用点都没传 False，所以一直没炸，
        #  但它是公开参数、docstring 还写着这一档，将来做候选筛或降级就会踩。）
        note外呼 = "认格这一门没问（use_llm=False），抽屉这一层没有结论——不许当成「都不是」"
    elif picks is None:
        外呼 = "没问到"
        note外呼 = "认格这一门没问到（外呼超时或没有密钥），抽屉这一层没有结论——不许当成「都不是」"
    else:
        外呼 = "问了"
        note外呼 = ""
    skipped = 外呼 != "问了"
    idxs = (picks or [[]])[0]
    # 候选筛开着时，序号指的是筛出来的那一组；关着时还是 cells() 全表。
    cs = 候选表[0] if 候选表 else cells(告警=warn)
    # cells 命中进程内缓存时直接返回那张表，不会再往 warn 里写——把缓存表上的诊断并进来，
    # 否则同进程第二次 route 的告警就消失了。已经在 warn 里的不重复加（缓存未命中时
    # cells 是拿同一个 warn 建的表，这里会再读到同一句）。
    for _话 in (getattr(cs, "warn", None) or ()):
        if _话 not in warn:
            warn.append(_话)
    got = [cs[i - 1]["anchor"] for i in idxs if 0 < i <= len(cs)]

    if got and dates:
        track = "双轨"
    elif got:
        track = "实体"
    elif (dates or label) and RE_ACT.search(q or ""):
        # DECISION: 时间轨要有动作词才认 | when: 2026-11-02 | cause: 做歪的
        # 「今天天气怎么样」命中「今天」，但没有「聊/做/改」这类词，piece() 本来就不会查；
        # 可 route() 仍标「时间」轨，上层若据此报「今天没有记录」，就是对着天气问句撒谎。
        track = "时间"
    elif 外呼 == "没问":
        track = "没问"
    elif 外呼 == "没问到":
        track = "没问到"
    else:
        # 走到这儿只有一种情况：问了，模型说哪一格都不是。
        track = "都不是"
    note = note外呼
    if "认格" in 归 and not got and not skipped:
        _冲突 = ("分析器判的是「认格」，模型却判「哪一格都不是」"
                 "——这条冲突记在这儿，不静默")
        note = (note + "；" + _冲突) if note else _冲突
    return 回话.附表({"q": q, "cells": got, "time": label, "dates": dates, "hits": hits,
                     "外呼": 外呼, "定向": 归, "track": track, "skipped": skipped,
                     "note": note}, warn)


# ------------------------------------------------- 第四级：常设四册（先判册，再判节）

_SECTS = None


def sects():
    """四册的认路标记：{册名: [(节短名, 问什么话来这节), ...]}。

    读不到就回空表，那句话挂在返回的 回话.字典.warn 上，册不自己喊。
    """
    global _SECTS
    if _SECTS is None:
        try:
            from . import 段号索引
            _d = 段号索引.load()
            _SECTS = 回话.字典(_d, warn=getattr(_d, "warn", None) or [])
        except Exception as e:
            _SECTS = 回话.字典({}, warn=["节描述读不到（%s: %s），这一级不做"
                                         % (type(e).__name__, e)])
    return _SECTS


def _book_grid(告警=None):
    """册级 prompt 的正文：每册一行，后头跟着它里面的节短名（只当线索，不写认路句）。

    告警 给了就把 sects() 表上的 .warn 并进去（判册的 prompt 编不出来时也要报）。
    """
    _表 = sects()
    if 告警 is not None:
        for _话 in (getattr(_表, "warn", None) or ()):
            if _话 not in 告警:
                告警.append(_话)
    lines = []
    for i, (book, items) in enumerate(_表.items(), 1):
        names = "、".join(n for n, _ in items)
        lines.append("第 %d 册：%s（%d 节：%s）" % (i, book, len(items), names))
    return "\n".join(lines)


def _pick_nums(txt, hi):
    """从模型回话里抠出节/册序号。

    实测它有时候只回一个「4」——不照格式来。先按格式那一行抠，抠不到就取全文第一个数：
    宁可少认（判不出就当没命中），也不许把无关的数字硬当序号。
    """
    if not txt:
        return []
    m = re.search(r"(?m)^\s*\d+[.、:：]\s*([\d,，\s]+)$", txt)
    raw = m.group(1) if m else txt
    out = []
    for x in re.findall(r"\d+", raw):
        n = int(x)
        if 1 <= n <= hi and n not in out:
            out.append(n)
    return out[:2] if not m else out


def _judge_book_带状态(q, timeout=90, 告警=None):
    """判册并带回状态：册名/None，外加「有册／无册／没问到／没问」四态。

    2026-12-03 全审第 6 条：原来 None 一锅端了三种情况——模型答「哪一册都不是」、
    模型根本没回话、压根没册可问。上层把这三种都写成「模型却判哪一册都不是」，
    等于把「没问到」装成「问到了」。现在状态单独带回，判册的老口照旧只取册名。
    """
    warn = 告警 if 告警 is not None else []
    _表 = sects()
    for _话 in (getattr(_表, "warn", None) or ()):
        if _话 not in warn:
            warn.append(_话)              # sects 的 .warn 以前在取 keys 时被丢掉了
    books = list(_表.keys())
    if not books:
        return None, "没问"
    body = """下面是一个人的记忆库，分成四册，每册管一类事。每册后面括号里，是它里面各节的短名。

%s

第 %d 册：以上都不是

下面一句话，问的是第几册？最多选两册（确实跨两册时才选两个）。

规矩：
一、只看意思对不对得上，不要被用词不同骗了。他可能完全不提册名，说的事却在某一册里。
二、四册讲的事跟这句话明显不是一回事，就选第 %d 册；那是正经答案，不是兜底。
三、这是找路，不是答题，别猜他要什么答案。

输出只有一行，照这个格式，不要解释：
1. 3

以下是这句话：
1. %s
""" % (_book_grid(告警=warn), len(books) + 1, len(books) + 1, q)

    txt = 外呼.chat(body, timeout=timeout, 告警=warn)
    if txt is None:
        return None, "没问到"
    # 上限放到 len(books)+1：模型照格式选「以上都不是」时也要认得出来，不能把它
    # 和「回话读不出序号」糊成同一种空。
    nums = _pick_nums(txt, len(books) + 1)
    if not nums:
        return None, "没问到"
    if nums[0] > len(books):
        return None, "无册"
    # 只认第一个：两册命中时先取最像的那册，避免一次拉两册回来塞满上下文
    return books[nums[0] - 1], "有册"


def judge_book(q, timeout=90, 告警=None):
    """问的是哪一册。返回册名（或 None = 都不是 / 判不了）。"""
    return _judge_book_带状态(q, timeout=timeout, 告警=告警)[0]


def _judge_sect_带状态(q, book, timeout=90, 告警=None):
    """判节并带回状态：节短名列表，外加「有节／无节／没问到／没问」四态。

    2026-12-03 全审第 6 条：和判册同一件事——空列表原来同时表示「都不是」和
    「模型没回话」，上层据此写冲突记录，把「没问到」写成「判了都不是」。
    """
    warn = 告警 if 告警 is not None else []
    _表 = sects()
    for _话 in (getattr(_表, "warn", None) or ()):
        if _话 not in warn:
            warn.append(_话)              # 同上：sects 的诊断不能在这一层断掉
    items = _表.get(book) or []
    if not items:
        return [], "没问"
    lines = []
    for i, (name, desc) in enumerate(items, 1):
        lines.append("第 %d 节：%s —— %s" % (i, name, desc))
    body = """下面是「%s」这一册里的 %d 节。每节后面那句，是「问什么话来这节」——它写的是人嘴里
真会说的话，不是内容摘要。

%s

第 %d 节：以上都不是

下面一句话，问的是第几节？最多选两节（这件事确实跨两节时才选两个）。

规矩：
一、拿这句话去比「问什么话来这节」那一句，哪一节的话跟他问的最像就是它。
二、不要因为两句话有几个词一样就选；要问的**是同一件事**。
三、这一册里没有对得上的，就选第 %d 节；那是正经答案，不是兜底。

输出只有一行，照这个格式，不要解释：
1. 7

以下是这句话：
1. %s
""" % (book, len(items), "\n".join(lines), len(items) + 1, len(items) + 1, q)

    txt = 外呼.chat(body, timeout=timeout, 告警=warn)
    if txt is None:
        return [], "没问到"
    nums = _pick_nums(txt, len(items) + 1)
    if not nums:
        return [], "没问到"
    out = []
    for n in nums:
        if n > len(items):
            continue              # 「以上都不是」不是节名，跳过它而不是当序号用
        name = items[n - 1][0]
        if name not in out:
            out.append(name)
    return out[:2], ("有节" if out else "无节")


def judge_sect(q, book, timeout=90, 告警=None):
    """在这一册里，问的是哪几节。返回节短名列表（空 = 都不是）。"""
    return _judge_sect_带状态(q, book, timeout=timeout, 告警=告警)[0]


def _norm(s):
    """只留中文和字母数字，用来比节名。

    为什么要有这一步：节描述里写的是短名（「犯错和任务清单两条硬规矩」），
    册子里那条标题带冒号（「犯错和任务清单：两条硬规矩」）——不归一化就永远对不上，
    而且错得很安静（锚点为空，上层当「这节没命中」）。2026-11-02 实测踩到。
    """
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", s or "")


def _sect_anchor(book, name, 告警=None):
    """节在库里的锚点。

    实情（2026-11-02 查证，别再猜）：四册合成一个 sid='ac000001'，段标题只有节名，
    **不带册名**（`## 悬浮球（二夏的嘴和耳朵）`），fname 全是 ac000001.md。
    所以这里只按节名归一化匹配；册名只用来缩小「这一节属于哪一册」，不参与匹配。
    """
    try:
        con = 存储.开()
        rows = list(con.execute(
            "SELECT anchor, text FROM segments WHERE sid='ac000001' ORDER BY anchor"))
        con.close()
    except (sqlite3.Error, 存储.库坏, FileNotFoundError) as e:
        回话.记(告警, "读常设段失败（%s）" % e)
        return None
    want = _norm(name)
    if not want:
        return None
    for anchor, text in rows:
        head = (text or "").split("\n", 1)[0]
        if want in _norm(head):
            return anchor
    return None


def route_sect(q, 嚼过=None, 定向=None, 告警=None):
    """分层定位入口：先判册，再判节。

    返回 {"book", "sects": [短名...], "anchors": [...], "skipped", "note"}；
    册判不出来（模型不可用 / 都不是）时 book=None，调用方自己退回去。

    嚼过 = 咀嚼.嚼() 的返回。这一级只问模型「哪一册哪一节」，时间拆出来也用不上，
    所以这里收下但不读——留着这个口，主程序才能把同一份嚼好的东西原样分给四个门。
    定向 = 咀嚼.分析() 的返回。给了它，这一门就按「归谁」决定要不要调模型判节：
      归谁非空、又不含「认节」→ 不调模型，note 写明这句不是问册节；
      归谁含「认节」、模型却判「哪一册都不是」/「哪一节都不是」→ note 记下冲突。
    """
    warn = 告警 if 告警 is not None else []
    归 = list((定向 or {}).get("归谁") or []) if isinstance(定向, dict) else []
    if 归 and "认节" not in 归:
        return 回话.附表({"book": None, "sects": [], "anchors": [], "skipped": True,
                         "note": "分析器判的是「%s」，不是常设册节；这一门没调模型判节"
                                 % "／".join(归)}, warn)
    book, 册态 = _judge_book_带状态(q, 告警=warn)
    if not book:
        note = ""
        if 册态 == "没问到":
            # 2026-12-03 全审第 6 条：没回话不是「判了都不是」，这一态要单独说。
            note = ("分析器判的是「认节」，模型没回话（没问到），"
                    "不是判「哪一册都不是」——这一轮没有结论"
                    if 归 else "模型没回话（没问到），不是判「哪一册都不是」——这一轮没有结论")
        elif 册态 == "没问":
            note = "没有可判的册（没问），这一门这一轮没有结论"
        elif 归:
            note = "分析器判的是「认节」，模型却判「哪一册都不是」——这条冲突记在这儿，不静默"
        return 回话.附表({"book": None, "sects": [], "anchors": [], "skipped": True,
                         "note": note}, warn)
    names, 节态 = _judge_sect_带状态(q, book, 告警=warn)
    anchors = []
    for n in names:
        a = _sect_anchor(book, n, 告警=warn)
        if a:
            anchors.append(a)
    note = ""
    if 归 and not names:
        if 节态 == "没问到":
            note = ("分析器判的是「认节」，模型没回话（没问到），"
                    "不是判这一册里「哪一节都不是」——这一轮没有结论")
        elif 节态 == "没问":
            note = "分析器判的是「认节」，这一册没有可判的节（没问）——这一轮没有结论"
        else:
            note = "分析器判的是「认节」，模型却判这一册里「哪一节都不是」——这条冲突记在这儿"
    return 回话.附表({"book": book, "sects": names, "anchors": anchors, "skipped": False,
                     "note": note}, warn)
