# coding: utf-8
"""写轴：给一段（天、起、止、会话号、摘要各栏），把这一行写进轴正本。

# DECISION: 做成模块（只 return 不 print） | when: 2026-11-12 | cause: 木木定的模块化——只把「写轴」这一件能力搬成一间，门禁/批号/弹窗/豁免留在主程序那边，不焊进模块

源件是 `.dsh-switchman\\run\\axis-at-compact.py` 的 land（铺盘）那一段。搬过来只留
「写这一行进轴」本身真在用的判据：

  · 字数上限：「聊了什么」超过 360 字就不写（码 13）
  · 段号：行首那个字母号（A、B、…、AA）；没号先问页（页是号的主人），页上也没有才发一个
    （当天最大号 +1），认行时号优先、再退回「起点 + 会话号」
  · 止点：止不能缺、不能是 `??`（那还是桩）；补轴不再把止往下一行起点硬拽，
    止按调用方（旧路）或段表（新路）给的落（2026-11-18 木木活儿单第十四条）
  · 重铺 / 追加：同键（起点 + 会话号）覆盖那一行，认不到才追加；写文件那一刻按起点重铺排序
  · 改前留底：正本落盘走 轴模块 的原子写，同一份文件改前先记版本

没搬的（木木只要写轴这一件）：轴申请.py 的批号闸、弹窗、白名单、豁免、
AXIS-MISSING 记号、欠账的写与结、玻璃（记一笔）、箱子（清箱）、侦测收尾。
（2026-11-15 08:06 断根：落箱 接回这条写路——写一段 写完一行，也把这一行放进它自己号上的箱子。）

正本位置跟 轴模块.py 一致：<轴根>\\轴\\<天>.md（一天一份）与 <轴根>\\轴.md（汇总）。
轴根默认 共用.调("轴") + 正本，也就是 .dsh-switchman\\axis\\正本；不要自己写盘符。

对外函数（全部返回 dict，键全中文；只 return，不 print，不 sys.exit，不起子进程）：

  读轴(天, 起=None, 会话=None, 轴根=None) -> {
      "天", "轴", "存在": bool, "行数": int, "债行数": int,
      "轴行": [{"行","段号","起","止","会话","做了什么","聊了什么","停在哪","状态",
                "用量","缘由","字数","完整",
                "虚","子类","主体号","第几天","共几天","主体天"}, ...],
      "段号": ["A","B"], "本段": 上面那种字典再加 "认法"/"索引"，或 None}
      —— 2026-11-23 加：按天子类/虚行也读得出来（虚/子类=True，主体行 False）；
         旁行不是段，不进 "段号"、不参与认行。

  跨天行(天, 会话, 起, 止, 主体天="", 主体号="", 第几天=0, 共几天=0,
         做了什么="", 聊了什么="", 停在哪="", 虚=False) -> {"码","理由","行",…}
      —— 往 天 那天的轴写/更新一条「按天子类」（虚=False）或「虚行」（虚=True）。
         起止按那一天截（max(段起,零点) → min(段止,次日零点)），虚行写整天 00:00:00–23:59:59；
         幂等、写子类时换掉同段虚行、虚行不盖子类。不是段：发号/算段/算拍/重叠/检索全跳过。

  主体行(天, 起, 止, 会话, 段号="", 摘要=None, 用量="", 缘由="", 轴根=None, 主轴=True,
         cwd=None, 干跑=False) -> 写一段 那种回执（另带 干跑）
      —— 跨天段的主体行：天=归属天，起/止 都是带日期的完整写法、止用段表真末；先拿
         天+起 去段表认段（表(天) 的新口径＋认起们 两路都认），逐格对 起/真末/归属天/壳，
         对不上不写；写走现有写正本链，同键（主体或旁行）覆盖不追加。
         码 30 段表认不到这一段 / 31 跟段表对不上 / 32 同一秒认出不止一段。

  撤行(天, 会话, 起, 轴根=None, 干跑=False, 缘由="") -> 写一段 那种回执（行=被撤原行）
      —— 撤掉一条**主体行**（收拾孤儿行）：三重认（会话 + 起 + 是主体行），认不到回 40、
         认到不止一条或认到旁行回 41；先拿原行当缘由进轴改动账，再走现有写正本链，
         其余行按同一把尺重铺，汇总页同删那一行。干跑只回「会删哪一行」。

  重铺汇总(天=None, 起=None, 止=None, 天数=None, 轴根=None, 干跑=False) -> {
      "写了": bool, "干跑": bool, "汇总", "天": [天], "段": int, "行数": int,
      "备份", "备份目录", "视图", "变天": [(天, 旧行数, 新行数)], "文": 干跑时的新页全文}
      —— 按**天正本**（_读天轴全）重铺汇总页 轴.md，不是靠调用方给行。汇总页是壳、
         派生件：不给范围就铺全部天；给了天就只保证那天（别的天节原样留着）；
         给 起/止 或 天数=N 就只铺那一段（范围外的旧天节拿掉），壳可按看的人要几台
         「手机」现铸。主体与旁行照 _铺主轴 的排法铺，「N 段」只数主体；
         只动汇总页（正本 + 工作区那份视图汇总），不动天正本、不碰箱。幂等，跑两次一个样。

  该另开(天, 起, 会话, 摘要=None, 轴根=None) -> {
      "另开": bool, "理由", "天", "起", "会话", "轴", "旧行", "旧止", "建议起点"}
      —— 同键已结账、正文又不一样时 另开=True，建议起点 = 旧行止（要精确到第一拍请问钟）。

  写一段(天, 起=None, 止=None, 会话=None, 摘要=None, 段号="", 用量="", 缘由="",
        轴根=None, 主轴=True, cwd=None) -> {
      "写了": bool, "码": int, "理由", "提示", "模式": "新/追加/补轴/改写/冻结/拒绝",
      "天","起","止","会话","段号","行","行数","位置",
      "轴","主轴","主轴写": bool, "备份","视图","超了","上限","建议起点",
      "回执": [{"关": 门房/四格/位置/数量, "话"|"因": ...}]（写成了也带，四道闸各一句）}

   修用量(天, 起, 会话, 用量) -> {
      "改了": bool, "码": int, "理由", "天","起","会话","段号","原行","新行","备份","轴","主轴","行数"
   }
   —— 只换那一行的「用量：」一段，正文/段号/起止/行序不动；原行先留底到
   .dsh-switchman\backups\轴修用量-<天>-<时:分>\（写一段 碰不到用量，这一条是补那个口子）。
   码：0 改成 / 1 认不到这一行 / 2 用量认不出数字 / 3 本来就是这个用量。

码：0 写成了 / 4 覆盖（起点落在本页已占的段里）/ 5 回老壳（往前插）/ 7 写完回读对不上 /
    9 同键已结账、正文不同（旧行不动，该另开）/ 13 字数超限 / 14 空桩（只有时间没正文）/
    18 段号守卫拒 / 19 位置守卫（金字塔门）拒 / 22 新路这一段还没关（段表 止 是 None）/
    23 新路重复落（同一段已经有一行，旧行不动）/
    30 主体行：段表认不到这一段 / 31 主体行：跟段表对不上（起／真末／归属天／壳）/
    32 主体行：段表同一秒认出不止一段（不猜）/
    40 撤行：认不到这一条主体行 / 41 撤行：认到不止一条，或认到的是旁行（不是主体行）。
    18、19 由轴正本唯一写入口 共用.调("写正本") 判；门拒时正本一个字节都不动。

参数错一律 ValueError（天、起止、会话号、段号、摘要、轴根类型/形状不对）；轴正本目录不在
FileNotFoundError。返回值里的「理由 / 提示」是数据，不是给人看的话——话由主程序说。
"""
# 2026-11-13 尺三：原来的 ImportError 兜底已删——正经来路（经 main 拉起）run 早就在 sys.path 里，
# 兜底那行从来执行不到；「python 直接跑这个文件」这种跑法本来就不该有。
import 共用
from 共用.册 import 门房 as 门房册, 认段 as 认段册, 轴页 as 轴页册

import datetime
import os
import re
import shutil
import tempfile
import time

# 改前留底、原子写、刷视图在 内部\轴模块.py（V3 自己那份）。
# 2026-11-14 03:08：原来装的是 共用.调("线上")\轴模块.py——那是 V2 那份（38171B），
# 跟 内部 这份（34402B）不是同一份代码，等于写一段走 V2、轴本体走 V3。木木下令 V2 下架，
# 这里改成只认自己屋里的那份；两份不同这件事，等合并那一步再对平。
_轴模块 = None
_轴模块读不到 = ""


def _轴模块件():
    """按需装 内部\轴模块.py；读不到回 None（退回自己原子写，只是没有改前留底）。"""
    global _轴模块, _轴模块读不到
    if _轴模块 is not None:
        return _轴模块
    try:
        import importlib.util
        路 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "内部", "轴模块.py")
        spec = importlib.util.spec_from_file_location("轴模块", 路)
        件 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(件)
    except Exception as e:  # noqa: BLE001 —— 读不到就退回自己原子写，只是没有改前留底
        _轴模块读不到 = "轴模块读不到（正本不会留改前底稿）：%s" % e
        return None
    _轴模块 = 件
    return _轴模块

# ---------------------------------------------------------------- 一行轴
# 形状：- A 20:29-21:57:13 [aef2fa70] 做了什么：…｜聊了什么：…｜停在哪：…
# 行首段号可有可无；起止两头都可带可选日期前缀（跨天那一段）。捕获组顺序别动。
RE_LINE = re.compile(
    r"^- (?:[A-Za-z]{1,2}[ \t]+)?(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}:\d{2})(?::\d{2})?-"
    r"(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}:\d{2}(?::\d{2})?|\?\?)\s+\[([0-9a-z]{8})\](.*)$"
)
# 起点原文（可能带秒）：认键要比到秒。
RE_START = re.compile(r"^- (?:[A-Za-z]{1,2}[ \t]+)?(?:(?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}:\d{2}(?::\d{2})?)-")
_RE_LABEL = re.compile(r"^- ([A-Za-z]{1,2})[ \t]+")

# ---------------------------------------------------------------- 按天子类 / 虚行
# 木木 2026-11-23 20:21「跨天段与段表的底座」第四节：跨天段除归属天那条主体，非归属天各写一条
# 「按天子类」；那一天页还没切、内容还没有时先写一条「虚行」占位。两种都**不是段**：
# 不发号、不算段、不算拍、不参加重叠、不进检索，只在当天轴里让人翻得见。
# 行首那格不是字母号（`N1`／`子1`／`虚`），所以 RE_LINE 和 段行_re 一律认不中它们——
# 这是「守卫见着就跳」的第一道保障；凡要判「这行是不是一段」，一律先过 _是段行。
# 格式是定稿（2026-11-23 木木给的实样），一个字符都别改：
#   - N1 2026-11-21 16:46:20-2026-11-22 00:00:00 [aef2fa70]（子类，主体在 2026-11-22）做了什么：…｜聊了什么：…
#   - 虚 2026-11-22 00:00:00-2026-11-22 23:59:59 [aef2fa70]（虚行，正行在 2026-11-22；页还没切）
RE_子类 = re.compile(
    r"^- (?P<号>(?:[A-Za-z]{1,2}|子)\d{1,2}) "
    r"(?P<起日>\d{4}-\d{2}-\d{2}) (?P<起>\d{2}:\d{2}:\d{2})-"
    r"(?P<止日>\d{4}-\d{2}-\d{2}) (?P<止>\d{2}:\d{2}:\d{2}) "
    r"\[(?P<sid>[0-9a-fA-F]{8})[ \t]*\]"
    r"（子类，主体在 (?P<主体天>\d{4}-\d{2}-\d{2})）(?P<尾>.*)$"
)
RE_虚行 = re.compile(
    r"^- 虚 "
    r"(?P<起日>\d{4}-\d{2}-\d{2}) (?P<起>\d{2}:\d{2}:\d{2})-"
    r"(?P<止日>\d{4}-\d{2}-\d{2}) (?P<止>\d{2}:\d{2}:\d{2}) "
    r"\[(?P<sid>[0-9a-fA-F]{8})[ \t]*\]"
    r"（虚行，正行在 (?P<主体天>\d{4}-\d{2}-\d{2})；页还没切）(?P<尾>.*)$"
)


def _是子类(行):
    """这一行是不是「按天子类」（跨天段在非归属天的那一条）。"""
    return bool(RE_子类.match(行 or ""))


def _是虚行(行):
    """这一行是不是「虚行」（那一天页还没切时的占位）。"""
    return bool(RE_虚行.match(行 or ""))


def _是旁行(行):
    """子类 / 虚行：都不是段，守卫见着就跳。"""
    return _是子类(行) or _是虚行(行)


def _是段行(行):
    """真正的一段（主体）：RE_LINE 认得出、又不是旁行。"""
    return bool(RE_LINE.match(行 or "")) and not _是旁行(行)


def _旁行信息(行):
    """一条旁行的身份：{类, 会话, 主体号, 主体天, 第几天, 起日, 止日}；认不出回 {}。

    主体号只从号里剥（`N1` → `N`）；父号还没发时写的是 `子1`，剥出来是空串——
    那种行不占号序，也不许拿它去认号。
    """
    m = RE_子类.match(行 or "")
    if m:
        号 = m.group("号").upper()
        q = re.match(r"^(.*?)(\d+)$", 号)
        主体号 = (q.group(1) if q else "").upper()
        if 主体号 == "子":
            主体号 = ""
        return {"类": "子类", "号": 号, "会话": m.group("sid").lower(),
                "主体号": 主体号, "主体天": m.group("主体天"),
                "第几天": int(q.group(2)) if q else 0,
                "起日": m.group("起日"), "止日": m.group("止日")}
    m = RE_虚行.match(行 or "")
    if m:
        return {"类": "虚行", "号": "", "会话": m.group("sid").lower(),
                "主体号": "", "主体天": m.group("主体天"), "第几天": 0,
                "起日": m.group("起日"), "止日": m.group("止日")}
    return {}


def _同旁段(a, b):
    """两条旁行是不是「同一天同一段」——写子类时拿它认旧虚行/旧子类，保证幂等不追加。"""
    if not a or not b or a.get("会话") != b.get("会话"):
        return False
    if a.get("类") == "虚行" or b.get("类") == "虚行":
        # 虚行没有号：同会话、同主体天就当同段（写子类时把那条虚行换掉）。
        return bool(a.get("主体天")) and a.get("主体天") == b.get("主体天")
    if a.get("主体号") and b.get("主体号"):
        return a["主体号"] == b["主体号"]
    return (bool(a.get("主体天")) and a.get("主体天") == b.get("主体天")
            and a.get("第几天") == b.get("第几天"))


FIELD_DID = "做了什么"
FIELD_CHAT = "聊了什么"
FIELD_STOP = "停在哪"
FIELD_STATE = "状态"
FIELD_QUOTE = "原话"  # 2026-12-10 02:12 木木：原话也要能过写轴，不再只靠 land 直抄
FIELD_USED = "用量"
FIELD_WHY = "缘由"
FIELD_COLOR = "色"  # 2026-12-10 木木：轴上必须带颜色档，一栏定生死

# 草稿记号：写盘前擦掉的辅助线（「判断不了」不在里面，那是结论）。
DRAFT_MARKS = (
    "（草图）", "(草图)", "（待补）", "(待补)", "（猜）", "(猜)",
    "（占位）", "(占位)", "（临时）", "(临时)", "（未核实）", "(未核实)", "TBD",
)

# 合法空段（无对话段）：起止齐、没有三栏是定稿，不是桩。判据照抄源件的 RE_NO_DIALOG。
_NO_FIELD = r"(?:(?!(?:%s：)).)*" % "|".join(re.escape(n) for n in (FIELD_DID, FIELD_CHAT, FIELD_STOP))
RE_NO_DIALOG = re.compile(
    r"^- (?:[A-Za-z]{1,2}[ \t]+)?(?:(?:\d{4}-\d{2}-\d{2})\s+)?\d{2}:\d{2}(?::\d{2})?-"
    r"(?:(?:\d{4}-\d{2}-\d{2})\s+)?\d{2}:\d{2}(?::\d{2})?\s+\[[0-9a-z]{8}\]"
    r"(?!.*AXIS-MISSING)(?!.*用量：)(?!.*缘由：)" + _NO_FIELD + r"$"
)
NO_DIALOG_CONTENT = "\x00无对话段"

# 「聊了什么」这一栏的上限（木木 2026-11-09 03:40 定死）：轴是账，不是第二本现场。
CHAT_MAX = 360

# 新路（只收天+段号）从哪一天起开放（2026-11-18 第十四条复审）。
# 段表的号与老轴的标签不是一套（11-17 段表 A..K，轴上标签是 I…）；老天走新路会把
# 号对错、把旧行剪错，所以先拿这一天挡住。等活儿单第九条一次性重切重排之后再放开。
换切日 = "2026-11-18"

# 一次性重排老天：只放要重排的那几天，排完清空（木木 2026-11-18 05:45 点头）。
# 闸不拆，只给这几天开一个受控的口子——换切日挡的是「老天走新路会认错号」，
# 这几天正是要把号换成段表那套，所以从这儿过。
重排白名单 = frozenset(("2026-11-02",))

# 唯一写入口（共用.调("写正本")）带回来的码 → 本模块对外的码（2026-11-15 加）：
# 19 = 位置守卫（金字塔门）拒，跟 轴本体.REFUSE_PYRAMID 同码；
# 18 = 段号守卫拒（同一天重号 / 同一起点两个号）；21 = 门房拒（壳过不了）；
# 4 = 四格拒（位置回退后重领证也过不了）。
REFUSE_PYRAMID = 19
REFUSE_LABEL = 18
REFUSE_SHELL = 21
_写码 = {1: REFUSE_SHELL, 2: 4, 3: REFUSE_PYRAMID, 4: REFUSE_LABEL}

# 栏名后面跟全角或半角冒号都认；只在「｜ 后面紧跟栏名、栏名后面紧跟冒号」的地方切，
# 正文里的 ｜ 一律当正文（源件 2026-11-10 19:50 复审修的那一条）。
_栏名 = (FIELD_DID, FIELD_CHAT, FIELD_STOP, FIELD_STATE, FIELD_QUOTE, FIELD_USED, FIELD_WHY,
         FIELD_COLOR)
# 2026-12-10 02:19 G：原话那栏写作「原话（谁 几点，一字未改）：内容」，栏名后面是左括号不是冒号，
# 切栏时也只认冒号的话，这一栏压根切不出来，_拆栏 里新加的认法就碰不到它。两种都认。
_SPLIT_FIELDS = re.compile(r"[｜|](?=\s*(?:%s)(?:[：:]|[（(]))" % "|".join(re.escape(n) for n in _栏名))
# 行尾自己戴的批号标签（「｜改·批号」）不是正文，比正文之前先摘掉。
_TAG_TAIL = re.compile(r"[｜|]\s*(?:补|改)·[^｜|]*\s*$")


# ---------------------------------------------------------------- 收参数
def _文本(值, 名):
    """把参数收成干净字符串；给错类型报 ValueError，别让人猜。"""
    if isinstance(值, str):
        return 值.strip()
    if isinstance(值, os.PathLike):
        return os.fspath(值).strip()
    raise ValueError("%s 得是字符串或路径，你给的是 %r；给一个名字或一条路径" % (名, 值))


def _天(天):
    """天参数 -> "2026-11-12"；没给、形状不对、日子不存在都报 ValueError。"""
    if 天 is None:
        raise ValueError("要哪一天？给一个天，像 2026-11-12")
    s = _文本(天, "天")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if not m:
        raise ValueError("天得写成 2026-11-12 这样，你给的是 %r" % (天,))
    try:
        datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise ValueError("天不存在：%s；给一个真日期" % s) from None
    return s


def _时分(值, 名):
    """起 / 止 -> "HH:MM" 或 "HH:MM:SS"；缺了、不是时间、写到一天外面都报 ValueError。

    2026-11-29 加：也认带日期的那种（`2026-11-27 20:24:35`）。跨零点本来靠「止比起小」
    就能写，可**跨两天的段**（11-26 01:05:57 → 11-27 20:24:35，中间没有刀）不写日期根本
    写不下——补轴 这就卡在这里过一次。带日期就原样带过去，不替你换算。
    """
    if 值 is None:
        raise ValueError("%s没给；给 HH:MM 或 HH:MM:SS（止点不能是 ??，那还是桩）" % 名)
    s = _文本(值, 名)
    d = re.match(r"^(\d{4})-(\d{2})-(\d{2})[ \t]+(\d{1,2}):(\d{2})(?::(\d{2}))?$", s)
    if d:
        try:
            datetime.date(int(d.group(1)), int(d.group(2)), int(d.group(3)))
        except ValueError:
            raise ValueError("%s的日期不存在：%s；给一个真日期" % (名, s)) from None
        h, mi = int(d.group(4)), int(d.group(5))
        se = int(d.group(6) or 0)
        if h > 23 or mi > 59 or se > 59:
            raise ValueError("%s不是一天里的时间：%s" % (名, s))
        分 = "%02d:%02d" % (h, mi)
        if d.group(6) is not None:
            分 += ":%02d" % se
        return "%s-%s-%s %s" % (d.group(1), d.group(2), d.group(3), 分)
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", s)
    if not m:
        raise ValueError("%s得写成 HH:MM 或 HH:MM:SS，你给的是 %r" % (名, 值))
    h, mi, se = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if h > 23 or mi > 59 or se > 59:
        raise ValueError("%s不是一天里的时间：%s" % (名, s))
    if m.group(3) is None:
        return "%02d:%02d" % (h, mi)
    return "%02d:%02d:%02d" % (h, mi, se)


# 2026-11-29：起／止也认「日期＋钟点」的绝对写法（`2026-11-27 22:03:56`）。
# 一段可以横跨两三天（11-27 22:03 起、11-29 00:47 止，中间没有刀），只给钟点写不下；
# 段仍按「哪边占的分钟多」归 11-28（这条不动），轴行跟着归属天落，起止写成绝对时刻，
# 起日和归属天不是一天也没关系，页和轴还在同一份天文件里，不轴页分离。
# 只给钟点的老写法一个字节不变：下面这些只在这两格里有一格带日期时才走。
_带日_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ \t]+(\d{1,2}):(\d{2})(?::(\d{2}))?$")


def _是带日(值):
    """这一格是不是「日期＋钟点」的绝对写法；只给钟点（老写法）回 False。"""
    return bool(_带日_RE.match(str(值 or "").strip()))


def _日钟(值):
    """「日期＋钟点」→ (date, 当天秒数)；不是这个形状、或日期不存在回 None。"""
    m = _带日_RE.match(str(值 or "").strip())
    if not m:
        return None
    try:
        日 = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    h, mi, se = int(m.group(4)), int(m.group(5)), int(m.group(6) or 0)
    if h > 23 or mi > 59 or se > 59:
        return None
    return 日, h * 3600 + mi * 60 + se


def _钟字(秒):
    """当天秒数 → HH:MM:SS。"""
    return "%02d:%02d:%02d" % (秒 // 3600, 秒 % 3600 // 60, 秒 % 60)


def _收带日起止(起, 止):
    """带日期的 起／止 → (起绝对字, 止绝对字, 起钟点, 止钟点)，两头都补到秒。

    2026-11-29 加。规矩只三条，不替人猜天数：
      · 两头都带日期：止必须晚于起，不晚就报错（宁可停下，也不猜它跨了几天）；
      · 起带日期、止只给钟点：止落起那一天，钟点不晚于起就归次日（跨零点）；
      · 止带日期、起只给钟点：起落止那一天，钟点不早于止就归前一天。
    返回的两个钟点是给下面那些「按一天里的秒数」判事的闸用的（_四格／认行／门房），
    两个绝对字是给拼行和落盘用的——判据仍按钟点，写出来的是绝对时刻。
    """
    if _是带日(起) and _日钟(起) is None:
        raise ValueError("起 %r 的日期或钟点不存在" % (起,))
    if _是带日(止) and _日钟(止) is None:
        raise ValueError("止 %r 的日期或钟点不存在" % (止,))
    q起, q止 = _日钟(起), _日钟(止)
    if q起 and q止:
        起日, 起秒 = q起
        止日, 止秒 = q止
        if (止日, 止秒) <= (起日, 起秒):
            raise ValueError("止 %s 不在起 %s 之后：两头都带日期时不许倒着写，也不替它猜跨了几天"
                             % (止, 起))
    elif q起:
        起日, 起秒 = q起
        止秒 = _秒(止)
        if 止秒 < 0:
            raise ValueError("止 %r 认不出：给 HH:MM[:SS] 或带日期的写法" % (止,))
        止日 = 起日 + datetime.timedelta(days=1 if 止秒 <= 起秒 else 0)
    elif q止:
        止日, 止秒 = q止
        起秒 = _秒(起)
        if 起秒 < 0:
            raise ValueError("起 %r 认不出：给 HH:MM[:SS] 或带日期的写法" % (起,))
        起日 = 止日 - datetime.timedelta(days=1 if 起秒 >= 止秒 else 0)
    else:
        raise ValueError("起／止 都没有日期，不该走这一支")
    return ("%s %s" % (起日.isoformat(), _钟字(起秒)),
            "%s %s" % (止日.isoformat(), _钟字(止秒)),
            _钟字(起秒), _钟字(止秒))


def _会话(值):
    """会话号 -> 8 位小写（0-9a-z）；给了 session- 前缀也认，不够 8 位报 ValueError。"""
    if 值 is None:
        raise ValueError("会话号没给；给 8 位会话号，像 aef2fa70")
    s = _文本(值, "会话").replace("session-", "").strip().lower()
    s = s[:8]
    if not re.match(r"^[0-9a-z]{8}$", s):
        raise ValueError("会话号得是 8 位（0-9a-z），你给的是 %r" % (值,))
    return s


def _段号(值):
    """段号 -> 1-2 个大写字母；不给返回 ""（由写的时候发号）；给错形状报 ValueError。"""
    if 值 is None:
        return ""
    s = _文本(值, "段号").upper()
    if not s:
        return ""
    if not re.match(r"^[A-Z]{1,2}$", s):
        raise ValueError("段号只能是 1-2 个字母（A、B、…、AA），你给的是 %r" % (值,))
    return s


def _规整骨头(文):
    """落正本之前的轻规整（木木 2026-12-09 23:46）：括号里的分号换成逗号。

    为什么只动括号里的：三栏里每根骨头之间本来就用「；」隔开，拆骨就按「；」断；
    括号里的分号是注释里的并列，不是骨头边界，留着会把一根骨头断成两半。
    只换括号内的「；」（全角括号、半角括号、方括号、书名号都算括号内），别的一字不动。
    """
    文 = str(文 or "")
    if not 文:
        return 文
    深 = 0
    出 = []
    for c in 文:
        if c in "（(【[":
            深 += 1
        elif c in "）)】]":
            深 = max(0, 深 - 1)
        elif c == "；" and 深 > 0:
            c = "，"
        出.append(c)
    return "".join(出)


def _摘要(摘要):
    """摘要各栏 -> {做了什么, 聊了什么, 停在哪, 状态}，值先擦草稿记号。

    中文键、源件的英文键都认（做了什么/did、聊了什么/chat、停在哪/stop、状态/state）；
    多给的键不管。不是字典、值不是字符串报 ValueError。
    """
    if 摘要 is None:
        raise ValueError("摘要没给；给一个字典，至少要有 做了什么 / 聊了什么 / 停在哪 里的一栏")
    if not isinstance(摘要, dict):
        raise ValueError("摘要得是 {做了什么: ..., 聊了什么: ...} 这样的字典，你给的是 %r"
                         % type(摘要).__name__)
    out = {}
    for 中文, 英 in ((FIELD_DID, "did"), (FIELD_CHAT, "chat"), (FIELD_STOP, "stop"),
                     (FIELD_STATE, "state"), (FIELD_QUOTE, "quote"),
                     (FIELD_COLOR, "color")):
        v = 摘要.get(中文, 摘要.get(英, ""))
        if v is None:
            v = ""
        if not isinstance(v, str):
            raise ValueError("摘要[%s] 得是字符串，你给的是 %r" % (中文, type(v).__name__))
        out[中文] = _规整骨头(_clean(v))
    return out


# ---------------------------------------------------------------- 用量
def _用量(值):
    """用量入参 -> (裸数字核心, 认不出的原值)。

    为什么要在入参这层收（2026-11-14 09:05，K 行真撞上过）：_拼行 按约定自己套
    「用量：~%s tokens」，入参原样传「~190000 tokens」就拼成「~~190000 tokens tokens」。
    所以先把 ~／～ 前缀和尾巴的 tokens 剥掉，只留数字（可带 k/万 这种量级后缀）；
    「190000」「~190000」「190000 tokens」「~190000 tokens」「165k tokens」都认。
    认不出就回 ("", 原值)——宁可空着，也不把认不出的字塞进正本，由调用方报一句。
    """
    原 = "" if 值 is None else str(值).strip()
    if not 原:
        return "", ""
    核 = 原.replace("～", "~").strip().strip("~").strip()
    核 = re.sub(r"(?i)\s*tokens?\s*$", "", 核).strip().replace(" ", "")
    if re.fullmatch(r"\d+(?:\.\d+)?[kKwW万]?", 核):
        return 核, ""
    return "", 原


# ---------------------------------------------------------------- 正文小工具
def _clean(文):
    """擦草稿记号、把连续空白压成一个、去掉两头空和 ｜（照抄源件）。"""
    for mark in DRAFT_MARKS:
        文 = 文.replace(mark, "")
    return re.sub(r"\s{2,}", " ", 文).strip(" ｜|")


def _拆栏(尾):
    """一行轴 ｜ 后面的正文 -> {做了什么, 聊了什么, 停在哪, 状态, 用量, 缘由}。"""
    out = {}
    if not 尾:
        return out
    尾 = _TAG_TAIL.sub("", 尾)
    for part in _SPLIT_FIELDS.split(尾):
        part = part.strip()
        for 名 in _栏名:
            # 2026-12-10 02:18 G：原话那栏是「原话（谁 几点，一字未改）：内容」，
            # 栏名后面不是冒号而是左括号——只认冒号的话，这一栏会粘在前一栏尾巴上。
            # 所以栏名后面认两种：冒号，或者左括号（括号连同里面的抬头一起留在本栏里）。
            if 名 == FIELD_QUOTE:
                m = re.match(r"^" + re.escape(名) + r"(?=[：:（(])\s*", part)
                if m:
                    v = part[m.end():].strip()
                    右 = v.rfind("）：")
                    if 右 >= 0:
                        v = v[右 + 2:].strip()
                    elif v.startswith("："):
                        v = v[1:].strip()
                    if len(v) >= len(out.get(名) or ""):
                        out[名] = v
                continue
            m = re.match(r"^" + re.escape(名) + r"[：:]\s*", part)
            if m:
                v = part[m.end():].strip()
                # 同一栏出现两次：留长的那个，别让后者把前者的字数盖掉。
                if len(v) >= len(out.get(名) or ""):
                    out[名] = v
    return out


def _读号(行):
    """行首段号（大写）；没有给 ""。"""
    m = _RE_LABEL.match(行 or "")
    return m.group(1).upper() if m else ""


def _起秒字(起):
    """起（"HH:MM" 或 "HH:MM:SS"）-> 当天第几秒；认不出回 None（不认识就不排，退老口径）。"""
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", str(起 or "").strip())
    if not m:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3) or 0)


def _发号(行们, 天=None, 壳=None, 起=None):
    """给这一天站下一个号：走进排号那扇门（木木 2026-11-28 00:40：排号是发号唯一的门，不是可选项）。

    三样（天／壳／起）给全就排队；给不全才退回老口径 max+1——那种场合没有身份可排
    （比如给一条老行补号），退回是兜底，不是另一条路。
    """
    秒 = _起秒字(起)
    if 天 and 壳 and 秒 is not None:
        try:
            return _本体().排号(行们, 天, 壳, 秒, str(天))
        except Exception:  # noqa: BLE001 —— 排队口里还有兜底；真抛了退老算法，不许把领号带崩
            pass
    return _本体().issue_label(行们)


# 号源（2026-11-20 认号改造收尾 T18）：页是号的主人——发号之前先问页。
# 页根只为桩测留一个口子：正经来路不设它，问的就是 路径.记忆() 底下那一天。
页根 = None


def _页在(天, 起, 会话, 重键=None):
    """这一段对应的页头（页是号的主人）；没有这一页、壳对不上、读不到 → {}。

    键是「页的起秒」——页的起就是刀口，跟段表的段起同一秒，不对分钟、不对段名；
    起秒怎么算交给 段表._起秒化 那一份，不许在这里再抄一个时间解析。
    `重键` 同 `段表.认` 的做法：同一秒落了两个页，页索引会把那一秒撤掉，把那个起秒塞进
    这个 set 里交上去，让上面能对这一刻留一句话——不许静默当成「页上没有号」。
    """
    try:
        from 共用.册 import 段表 as 段表册, 页 as 页册
        起秒 = 段表册._起秒化(天, 起)
        if 起秒 is None:
            return {}
        中 = 页册.号们(天, 页根=页根, 重键=重键).get(int(起秒)) or {}
    except Exception:  # noqa: BLE001 —— 问页失败等于没有这一页
        return {}
    if str(中.get("会话") or "")[:8] != str(会话 or "")[:8]:
        return {}
    return 中


def _页号(中):
    """页头那一格上的号（大写）；没有就回 ""。"""
    return str((中 or {}).get("号") or "").strip().upper()


def _归页(天, 会话, 页中, 号):
    """把号写回页头那一格（页是号的主人，T18 第二半）。

    只做一件事：页上那格是空的、而这一段刚拿到号，就把号写进页头（三份页一起改）。
    页上已经有号、跟这个号不一样 —— **一律不动页**，只回一句话交给改号那一步：
    页是主人、轴是抄本，抄本对不上该改的是抄本，不许反过来把页盖掉（T16 口径）。
    改页头号 自己有身份闸（会话对不上、三份不齐，一律 raise），这里接住换成一句人话。
    """
    号 = str(号 or "").strip().upper()
    if not 号 or not 页中:
        return ""
    现号 = _页号(页中)
    if 现号 == 号:
        return ""
    if 现号:
        return ("页头挂的是 %s、这一趟轴上写的是 %s：没动页（页是主人，抄本对不上该改抄本）"
                % (现号, 号))
    try:
        from 共用.册 import 页 as 页册
        回 = 页册.改页头号(天, 页中.get("目录") or "", 号, 会话=会话, 页根=页根)
    except Exception as e:  # noqa: BLE001 —— 页没改成只是页上还空着，轴已经落好了
        return "号 %s 没写回页头（%s）：页上还空着，等改号那一步补" % (号, e)
    return "号 %s 已交给页（%s，%s）" % (号, 页中.get("目录") or "", 回)


def _行起(行):
    """一行轴开头的起点原文：带秒就带秒（RE_LINE 只截到分钟）。"""
    m = RE_START.match(行 or "")
    return m.group(1) if m else ""


def _行止(行):
    """一行轴的止原文；认不出给 ""。"""
    m = RE_LINE.match(行 or "")
    return m.group(2) if m else ""


def _秒(text):
    """HH:MM[:SS] -> 一天里的秒数；认不出给 -1。"""
    try:
        parts = [int(x) for x in str(text).strip().split(":")]
    except (TypeError, ValueError):
        return -1
    if not parts or len(parts) > 3:
        return -1
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def _hm(sec):
    """秒 -> HH:MM。"""
    if sec is None:
        return ""
    sec = int(sec) % 86400
    return "%02d:%02d" % (sec // 3600, (sec % 3600) // 60)


def _记号(行):
    """程序写的「没落进正本」记号，不是正文。"""
    return "AXIS-MISSING" in 行


def _同键(行, 起, 会话):
    """这一行是不是「同一个起点（比到秒）+ 同一个会话号」。"""
    m = RE_LINE.match(行 or "")
    if not m or m.group(3) != 会话:
        return False
    return _秒(_行起(行) or m.group(1)) == _秒(起)


def _占(行):
    """一行占住的时间 (起秒, 止秒)；止是 ?? 或空给 None；记号不算。"""
    m = RE_LINE.match(行 or "")
    if not m or _记号(行):
        return None
    end = m.group(2)
    return (_秒(m.group(1)), None if end in ("", "??") else _秒(end))


def _无对话(行):
    """这一行是不是合法空段（无对话段）。"""
    return RE_NO_DIALOG.match(行 or "") is not None


def _完整(行):
    """正本上这一行算不算「写完了」：有止、有做了什么和停在哪、没带草稿记号；空段算写完。

    2026-11-16 06:02 收紧（原来只认「做了什么」）：只写了半栏的行被当成已结账，
    同键再想补齐就撞码 9「旧行不动」，只能另起一行留个废行。交接那道闸本来就按
    「有没有停在哪」判这一行写没写完，两边口径对齐——半行就是桩，桩可以覆盖。
    「聊了什么」不强求：没有对话的段本来就可以空着。
    """
    m = RE_LINE.match(行 or "")
    if not m or m.group(2) in ("", "??"):
        return False
    if _无对话(行):
        return True
    f = _拆栏(m.group(4))
    if not f.get(FIELD_DID) or not f.get(FIELD_STOP):
        return False
    return not any(mark in m.group(4) for mark in DRAFT_MARKS)


def _正文(行):
    """比「是不是同一份正文」只看三栏；空段给固定记号。认不出给 None。"""
    m = RE_LINE.match(行 or "")
    if not m:
        return None
    if _无对话(行):
        return (NO_DIALOG_CONTENT, "", "")
    f = _拆栏(m.group(4))
    return (f.get(FIELD_DID, ""), f.get(FIELD_CHAT, ""), f.get(FIELD_STOP, ""))


# ---------------------------------------------------------------- 段表（新路）
# 2026-11-18 03:10 木木活儿单第十四条：补轴不再收起点终点，只收「哪一段」，
# 起止和壳自己去 段表 取。段表一律毫秒，这里是唯一换算的地方：往下截断到秒，
# 不四舍五入（木木第十二条：源头只认日志毫秒，往下每层只做截断）。
_TZ = datetime.timezone(datetime.timedelta(hours=8))


def _毫秒时分(ms, 名="段表时间"):
    """段表的毫秒 -> "HH:MM:SS"（截断到秒，跨零点只留钟点）。给错类型报 ValueError。"""
    try:
        v = int(ms)
    except (TypeError, ValueError):
        raise ValueError("%s不是毫秒数：%r" % (名, ms)) from None
    return datetime.datetime.fromtimestamp(v / 1000, _TZ).strftime("%H:%M:%S")


def _段(天, 段号):
    """问段表要一段：天 + 段号 → 那一行（号/壳/起/止/真末/未完…，时间毫秒）。

    单独拿成一个函数是为了能替身：测试直接换掉它，不碰真日志、不装 zstandard。
    """
    return 共用.调("段一段", 天, 段号)


# 刀口起止（木木 2026-11-19 17:20 定的口径）：一段真正的起止只有压缩刀那一份。
# 写一段 的旧路收的是调用方按消息钟点估出来的 HH:MM:SS——照它落轴，跟刀切出来的那一段差几十秒，
# 11-19 的 I/J 两行就是这么写歪的（10:28:37 对刀口的 10:27:24）。所以新落一行之前先拿「起」
# 回段表问「落在哪一段刀界」，问得到就按刀口的起/止写；问不到一律原样，不猜、不抛。
_刀口容差 = 300


def _刀口起止(天, 会话, 起, 止):
    """调用方给的 (起, 止) → (刀口起, 刀口止, 留痕话)；不够窄就原样回、留痕话空。

    窄条件四条，缺一条都不换（木木 17:20 口径；2026-11-19）：
      一、给定起落进同一壳、同一天的某一段刀界（落不进＝日志读不到／那一段还没切 → 原样）；
      二、刀口起与给定起相差不超过 300 秒（超了＝很可能给错了段，保持原样、不加新判断、不抛）；
      三、给定止也落在同一段刀界里（止越过下一刀＝给的那一段根本不是这一段 → 原样）；
      四、那一段的刀口止得是真止（末段后面还没有下一刀，算不出止 → 原样）。
    段表读不到（日志不在、zstd 没装）只当没问过，一律原样——写轴不许被段表带崩。
    钟点全按一天里的秒数比（跟 _四格/_落在别人窗口 一个口径），跨零点的止加 86400。
    """
    起秒, 止秒 = _秒(起), _秒(止)
    if 起秒 < 0 or 止秒 < 0:
        return 起, 止, ""
    try:
        段 = 共用.段表.界含(天, 会话, 起)
    except Exception:  # noqa: BLE001 —— 问不到刀界就把调用方给的照写，不许抛
        return 起, 止, ""
    if not 段 or 段.get("止") is None:
        return 起, 止, ""
    刀起字 = _毫秒时分(段["起"] * 1000, "刀口起")
    刀止字 = _毫秒时分(段["止"] * 1000, "刀口止")
    刀起, 刀止 = _秒(刀起字), _秒(刀止字)
    if 刀起 < 0 or 刀止 < 0:
        return 起, 止, ""
    if 刀止 < 刀起:
        刀止 += 86400          # 跨零点：止归次日
    止比 = 止秒 + 86400 if 止秒 < 起秒 else 止秒
    if abs(刀起 - 起秒) > _刀口容差:
        return 起, 止, ""
    if not (刀起 <= 止比 <= 刀止):
        return 起, 止, ""
    return 刀起字, 刀止字, "起止按刀口：%s-%s（给定 %s-%s）" % (刀起字, 刀止字, 起, 止)


def _同段行(轴行, 起, 会话):
    """这对刀（这一段）走过没有：同一页里有没有一行的起点就是这一段起。

    硬键是 (天, 段起毫秒, 会话号)，不拿段号当键——段号补进一段就整段重发。
    轴行只存到秒（老行只到分钟），所以毫秒先截到秒再比；老行只到分钟时才退到分钟。
    2026-11-18 第十四条复审洞一：止是 `??` 的桩不算「落过」——桩是等正文来盖的，
    拿它当已落会把真货挡在码 23 外面。
    2026-11-18 第十四条复审洞二：同一分钟里可能有两段；能比到秒就先按秒比，
    退到分钟时若这一分钟的止压不到这一秒（或判不清）就放行，交给位置闸判，
    宁可放行也不误拒。**绝不用它去剪老行的止**（剪止由一之对方那条码 24 挡）。
    返回那一行的下标，没有 -1。
    """
    起文本 = str(起 or "").strip()
    起秒 = _秒(起文本)
    if 起秒 < 0:
        return -1
    起带秒 = len(起文本.split(":")) >= 3
    分钟候选 = []
    for i, line in enumerate(轴行):
        m = RE_LINE.match(line)
        if not m or m.group(3) != 会话 or _记号(line):
            continue
        if _行止(line) in ("", "??"):
            continue  # 桩：只有时间没有止，不算落过（洞一）
        head = _行起(line) or m.group(1)
        s = _秒(head)
        if s < 0:
            continue
        老带秒 = len(head.split(":")) >= 3
        if 老带秒 and 起带秒:
            if s == 起秒:  # 两边都到秒：硬键就是这一秒
                return i
            continue
        if not 老带秒 and s // 60 == 起秒 // 60:
            分钟候选.append(i)
    # 只有真到分钟的老行才退分钟这一层：止的分钟不晚于起的那一分钟，判不清就放行。
    for i in 分钟候选:
        e = _秒(_行止(轴行[i]))
        if e < 0 or e // 60 <= 起秒 // 60:
            continue
        return i
    return -1


def _落在别人窗口(轴行, 会话, 起):
    """新路落盘前自检：起点是不是落在**本页另一条已落行**的窗口里。

    2026-11-18 第十四条复审抓的洞：起点落在老行内部时，四格判「新」，位置闸改止那一段
    （共用册\\轴门.py:477-496）会把老行的止剪到新起点，前面那截正文就归错了人。
    所以新路在落盘前先拒（码 24），**绝不许**让位置闸去改别人已经落好的行。

    判的是「会不会改到别行」，不是「这一段算不算已覆盖」——覆盖判定仍然不许搬回
    _四格（那是木木 2026-11-18 当日撤掉的东西）。只给新路用，不是第二道门。
    返回撞上的那一行原文；没撞给 ""。
    """
    起秒 = _秒(起)
    if 起秒 < 0:
        return ""
    for line in 轴行:
        m = RE_LINE.match(line)
        sp = _占(line)
        if not m or not sp or m.group(3) != 会话:
            continue
        s, e = sp
        if e is None:
            continue
        if e < s:
            e += 86400  # 跨零点：止归次日（跟 _四格 一个口径）
        reads = [起秒]
        if 起秒 < 12 * 3600 and e > 86400:
            reads.append(起秒 + 86400)  # 凌晨起点按次日再读一次
        for at in reads:
            if s < at < e:
                return line
    return ""


# ---------------------------------------------------------------- 四格：追加 / 补轴 / 新页
def _四格(轴行, 会话, 起):
    """写轴的资格：只看本页（同一会话号）占过的地；别的会话是双绘范，不挡。

    返回 (mode, code, why, hint)；mode ∈ new / append / backfill / refuse。
    判定只有一份，转手问 轴本体.qualify（惰性加载，不在这儿抄第二套：两份并存迟早各改各的）。
    qualify 多回的 end_fix 是压缩链的钟核验上界/提示；新路按调用方给的止落，用不上，
    明确丢掉（不往拼行里传），别让它悄悄变成第二个止。
    """
    mode, 码, 理由, 提示, _end_fix = _本体().qualify(轴行, 会话, 起)
    return (mode, 码, 理由, 提示)


# ---------------------------------------------------------------- 认行 / 读正本
def _找行(轴行, 起, 会话, 段号=""):
    """认这一段那一行，返回 (下标, 认法)；认不到 (-1, "")。

    段号优先（同一天 + 同会话 + 同号，正文行优先于 AXIS-MISSING 记号）；号认不唯一或
    没有号，就退回「起点 + 会话号」。号只是方便，不是新的门。
    """
    if 段号:
        命中 = []
        for i, line in enumerate(轴行):
            m = RE_LINE.match(line)
            if m and m.group(3) == 会话 and _读号(line) == 段号:
                命中.append(i)
        正文 = [i for i in 命中 if not _记号(轴行[i])]
        if len(正文) == 1:
            return 正文[0], "段号"
        if not 正文 and len(命中) == 1:
            return 命中[0], "段号"
    hits = [i for i, line in enumerate(轴行) if _同键(line, 起, 会话)]
    if not hits:
        # 2026-11-18 复审洞一：桩的起点只到分钟（`09:00-??`）时，跟新路按段表算出的秒
        # 对不上；同一页同一分钟里只有一根止是 ?? 的桩，就认它来盖——草稿/桩要能被正文覆盖。
        # 多根不猜（同分钟真有两段时，宁可交给位置闸判，也不改错别人的行）。
        起分钟 = _秒(起) // 60
        桩 = []
        for i, line in enumerate(轴行):
            m = RE_LINE.match(line)
            if not m or m.group(3) != 会话 or _记号(line):
                continue
            if _行止(line) not in ("", "??"):
                continue
            s = _秒(_行起(line) or m.group(1))
            if s >= 0 and s // 60 == 起分钟:
                桩.append(i)
        if len(桩) == 1:
            return 桩[0], "起始+会话（桩同分钟）"
        return -1, ""
    solid = [i for i in hits if not _记号(轴行[i])]
    return (solid[-1] if solid else hits[-1]), "起始+会话"


def _本天序(天):
    """"YYYY-MM-DD" -> 天序（date.toordinal）；认不出回 None。"""
    if not 天:
        return None
    try:
        return datetime.datetime.strptime(str(天)[:10], "%Y-%m-%d").date().toordinal()
    except (ValueError, TypeError):
        return None


def _主行排序键(line, 本天):
    """主体行的重铺键：(起日序, 起秒, 止秒, 会话号)。跟 _重铺 同一把尺。"""
    m = RE_LINE.match(line)
    if not m:
        return (0, 0, 0, "")
    q = _RE_抄头.match(line[:m.start(3) - 1]) if m.start(3) > 0 else None
    日 = q.group(3) if q else None
    日序 = None
    if 日:
        try:
            日序 = datetime.datetime.strptime(日, "%Y-%m-%d").date().toordinal()
        except (ValueError, TypeError):
            日序 = None
    if 日序 is None:
        日序 = 本天 if 本天 is not None else 99999999
    s = _秒(m.group(1))
    e = m.group(2)
    return (日序, s, _秒(e) if e not in ("", "??") else s, m.group(3))


def _重铺(行们, 天=None):
    """重铺：按**绝对起**排，同起点的短的在前，再按会话号；只换位置，不改内容。

    2026-11-21 17:00 修（病根）：原来只拿钟点去排，跨天那一段的起带日期前缀，钟点是
    昨天的 22:02，一排就被排到当天最后——16:45 把 L 落进 11-21 正本时，A 那一行被挤到
    L 后面，`测试_页领号` 当场报红（B..G、L、A）。现在把起日折成「天序」再排：
    带日期前缀的行用自己的日期，没前缀的行用这一节的 `天`；跨天那一段自然排在最前。
    """
    本天 = _本天序(天)
    return sorted(行们, key=lambda line: _主行排序键(line, 本天))


def _并轴行(主体们, 旁们, 天=None):
    """主体行 + 旁行合成一份轴区，按绝对起排；旁行是旁注不是段，排进来只为翻轴顺眼。

    主体行用 `_主行排序键`（跟 _重铺 同一把尺），旁行用行里写死的起日/起秒。
    同一时刻主体排在前（旁行是它的注）。
    """
    本天 = _本天序(天)
    全 = [(_主行排序键(l, 本天), 0, l) for l in 主体们]
    for l in 旁们:
        m = RE_子类.match(l) or RE_虚行.match(l)
        if not m:
            continue
        try:
            日序 = datetime.datetime.strptime(m.group("起日"), "%Y-%m-%d").date().toordinal()
        except (ValueError, TypeError):
            日序 = 本天 if 本天 is not None else 99999999
        s = _秒(m.group("起"))
        e = _秒(m.group("止"))
        全.append(((日序, s, e if e >= 0 else s, m.group("sid")), 1, l))
    全.sort(key=lambda x: (x[0], x[1]))
    return [l for _, _, l in 全]


def _轴根(轴根):
    """轴正本根 -> 绝对路径；不给就问库（共用.调("轴")/正本）；目录不在报 FileNotFoundError。"""
    if 轴根 is None:
        底 = os.path.join(str(共用.调("轴")), "正本")
    else:
        路 = _文本(轴根, "轴根")
        if not 路:
            raise ValueError("轴根是空的；不给就按 共用.调(\"轴\")/正本 找，要给就给正本那一层目录")
        底 = os.path.abspath(os.path.expanduser(路))
    if not os.path.isdir(底):
        raise FileNotFoundError("轴正本目录不在：%s；先确认工地对，或者把轴根指到正本那一层" % 底)
    return 底


def _天轴路(根, 天):
    return os.path.join(根, "轴", 天 + ".md")


def _主轴路(根):
    return os.path.join(根, "轴.md")


def _读文本(路):
    """读 UTF-8 文本；文件不在算空串，读不出来报 ValueError（别拿空串去盖掉读不出的正本）。"""
    try:
        with open(路, "r", encoding="utf-8") as f:
            return f.read().lstrip("\ufeff")
    except FileNotFoundError:
        return ""
    except OSError as e:
        raise ValueError("轴文件读不出来：%s（%s）" % (路, e)) from None


def _取债(行们):
    """取出欠账区（「## 欠账」到第一行轴行之前），原样保留。"""
    out = []
    on = False
    for line in 行们:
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


def _读天轴全(天, 根):
    """读一天的轴的全部行（主体、按天子类、虚行都在里面）-> (路径, 存在, 行们, 欠账行)。

    写路重铺天轴时要把旁行原样带回去，所以这一份不筛（2026-11-23 加）。
    """
    路 = _天轴路(根, 天)
    存在 = os.path.isfile(路)
    行们 = [l.rstrip("\n") for l in _读文本(路).splitlines() if l.strip()]
    return 路, 存在, 行们, _取债(行们)


def _读天轴(天, 根):
    """读一天的轴 -> (路径, 存在, 轴行列表, 欠账行列表)。轴行只认主体。

    按天子类 / 虚行不是段，写段、认行、发号都不该看见它们；要连着旁行一起读用 _读天轴全。
    """
    路, 存在, 行们, 债 = _读天轴全(天, 根)
    return 路, 存在, [l for l in 行们 if _是段行(l)], 债


def _会留底(路):
    """这一条路落盘时会不会走 轴模块 的改前留底。"""
    m = _轴模块件()
    if m is None:
        return False
    try:
        根 = m._项目根(路)
        return bool(根 and m._要留底(根, 路))
    except Exception:  # noqa: BLE001 —— 接口变了就按「没留底」如实报
        return False


def _记改前(路, 文):
    """改前留底（旁路）：在场地的正本上走 轴模块 记一条版本；返回备份口径。

    2026-11-15 起落盘只走 共用.调("写正本")，这一钩子由它在 os.replace 之前调；
    留底失败只回一句话，绝不挡主写入（跟 轴模块._原子写 的老口径一致）。
    """
    m = _轴模块件()
    if m is None or not _会留底(路):
        return "没留底（轴根不在场地里，或轴模块没读到）"
    try:
        m._留底(路, 文, 谁="写轴模块")
    except Exception as e:  # noqa: BLE001 —— 留底是旁路，失败不许挡主写入
        return "没留底（改前版本没记上：%s）" % e
    return "改前留底（axis/版本.jsonl）"


def _门房根(轴根):
    """从 轴正本根 往上找 .dsh-switchman，拿它上面那层当工作区根（门房按它读轴/钟）。

    算法住 门房.根 一处，这里只转调（2026-12-01 合并：写轴/整平/排异上轴 原来各抄一份）。
    """
    from 共用.册 import 门房 as _门房册
    return _门房册.根(轴根)


def _门房看(天, 会话, 起, 止, 用量, 轴根):
    """门房：这段轴所依附的壳够不够格；回 (进, 话)。老壳/续段/新壳现在都放行。"""
    try:
        结论 = 门房册.看(天, 会话, 起, 止, 根=_门房根(轴根), 来历="", 使用=用量 or "")
    except Exception as e:  # noqa: BLE001 —— 门房没跑通等于没过
        return False, "门房没跑通：%s" % e
    return bool(结论.get("进")), str(结论.get("理由") or "")


def _记门房痕(天, 会话, 起, 止, 根, 回执, 号=""):
    """门房「痕」：真落盘之后，把这一趟的回执挂回门房账（木木 2026-11-15 11:01 追问的那栏）。

    门房.记 只记「拦下的」和「留了痕的」——进得去又没痕的不记，所以判「进」的那些
    一直没留过账。这一钩就是补那个痕。记账是旁路：失败只吞，不许把已经落好的正本带崩。
    """
    try:
        关们 = [str(一.get("关") or "") for 一 in (回执 or []) if isinstance(一, dict)]
        痕 = "写正本落盘 号%s 回执%d关（%s）" % (号 or "-", len(关们), "/".join(关们) or "无")
        门房册.记({"进": True, "痕": 痕, "牌子": "写正本", "理由": "落盘后补痕"},
                 天, 会话, 起, 止, 根=_门房根(根))
    except Exception:  # noqa: BLE001 —— 补痕失败不许挡已经落好的正本
        return


def _四格发号(天, 行们, 回执):
    """四格：第一趟认调用方已经定好的号；位置守卫退回来时只给点名那一行换一个新号。

    不挪时间、不硬插（木木 2026-11-15 11:00 定）；点的是盘上老行就不替它换号。
    """
    if not 回执:
        return True, list(行们), ""
    行号 = 回执.get("行")
    if not isinstance(行号, int) or not (1 <= 行号 <= len(行们)):
        return False, list(行们), "位置守卫没点名是哪一行，四格重领证不知道给谁发号"
    if not 回执.get("本趟动的", True):
        return False, list(行们), "位置守卫点的是盘上老行，四格不替老行换号"
    原 = 行们[行号 - 1]
    m = _RE_LABEL.match(原)
    if not m:
        return False, list(行们), "被点名那一行没有段号，四格不发第二个号"
    _m2 = RE_LINE.match(原)
    新号 = _发号(行们, 天, (_m2.group(3) if _m2 else None), (_m2.group(1) if _m2 else None))
    新行们 = list(行们)
    新行们[行号 - 1] = "- %s %s" % (新号, 原[m.end():])
    return True, 新行们, "四格重领证：段号 %s → %s（时间没动）" % (m.group(1).upper(), 新号)


def _原子写(路, 文):
    """同目录临时文件 + os.replace（汇总页 轴.md 用；它不在改前留底的范围内）。"""
    目录 = os.path.dirname(路) or "."
    os.makedirs(目录, exist_ok=True)
    fd, 临时 = tempfile.mkstemp(prefix="." + os.path.basename(路) + ".tmp-", dir=目录)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(文)
            f.flush()
        os.replace(临时, 路)
    except BaseException:
        try:
            os.remove(临时)
        except OSError:
            pass
        raise


def _本段毫(天, 起字):
    """本段的绝对起毫：带日期就用自己的日期，只给钟点就按轴那一天拼；认不出回 None。"""
    s = str(起字 or "").strip()
    if not s:
        return None
    parts = s.split()
    day, clock = (parts[0], parts[-1]) if len(parts) >= 2 else (str(天 or ""), s)
    if re.match(r"^\d{4}-\d{2}-\d{2}$", day) is None:
        return None
    if re.match(r"^\d{2}:\d{2}(?::\d{2})?$", clock) is None:
        return None
    fmt = "%Y-%m-%d %H:%M:%S" if clock.count(":") == 2 else "%Y-%m-%d %H:%M"
    try:
        return int(datetime.datetime.strptime(day + " " + clock, fmt).replace(tzinfo=_TZ).timestamp() * 1000)
    except ValueError:
        return None


def _记本段落定(起毫, 会话):
    """写正本成功那一刻，把这一段的起点刷进 state\\轴-本段.json。

    落完不清：清掉以后、还没敲门时，读起点的只能拿段界的止兜，那不是这一段的头。
    失败不碰：这一趟没进门由 对账 自己写它那一次的失败；别的失败不许把上一份擦掉。
    会话优先存整串（宿主递进来的 ERXIA_SESSION），对不上就存 8 位；读端两种都认。
    """
    try:
        if isinstance(起毫, bool) or not isinstance(起毫, int) or 起毫 <= 0:
            return
        壳 = _会话(会话)
        全 = str(os.environ.get("ERXIA_SESSION") or "").strip()
        全壳 = 全.replace("session-", "").strip().lower()
        会话字 = 全 if 全 and 全壳[:8] == 壳 else 壳
        # 轴行只写到秒，状态里的 起毫 却可能带毫秒（对账 写的那一份）。同一段、同一秒时
        # 沿用它原来的毫秒，别把目标起毫截短——宿主算「本段齐」是拿两边起毫全等比的。
        旧 = _读轴状态()
        旧毫 = 旧.get("起毫")
        旧壳 = str(旧.get("会话") or "").replace("session-", "").strip().lower()[:8]
        if (isinstance(旧毫, int) and not isinstance(旧毫, bool)
                and abs(旧毫 - 起毫) < 1000 and 旧壳 == 壳):
            起毫 = 旧毫
        值 = {
            "at": 共用.调("现在"),
            "天": 共用.调("现在", "day"),
            "起": datetime.datetime.fromtimestamp(起毫 / 1000, _TZ).strftime("%H:%M:%S"),
            "起毫": 起毫,
            "齐": True,
            "码": 0,
            "落码": 0,
            "会话": 会话字,
        }
        _写轴状态(值)
    except Exception:  # noqa: BLE001 —— 刷状态是旁路，失败不许带崩已经落好的正本
        pass


def _写(路, 文, 结果=None, 门房=None, 四格=None, 缘由="写轴模块", 谁="", 本段=None):
    """写一条轴正本；只走 共用.调("写正本") 这一扇门（门房 → 四格 → 位置 → 数量）。

    缘由 会原样进 轴改动账（撤行 拿它把被撤那一行的原文抄进留痕，2026-11-23）。
    谁 是玻璃上「谁改的」那一格（2026-11-29 补）：补轴写「二夏（补轴）」，跟压缩链
    自己记的「程序（压缩链落轴）」分开；不给就由写正本那层写「程序（写正本）」。
    本段 给了（{"起毫", "会话"}）且这一趟真写成时，顺手把这一段刷进 state\\轴-本段.json：
    成功落轴不写状态、状态停在上一趟箱闸失败的毛病就是从这儿补的（2026-12-09）。
    返回 (码, 话, 备份)。码翻成本模块的 21/4/19/18；写盘/参数错原样返回，
    调用方把它当异常往上抛（老口径「写不成就抛」不变）。
    """
    天 = os.path.splitext(os.path.basename(路))[0]
    轴根 = os.path.dirname(os.path.dirname(路))
    记 = []

    def _钩(路_, 文_):
        说明 = _记改前(路_, 文_)
        记.append(说明)
        return 说明

    码, 话 = 共用.调("写正本", 天, 文.splitlines(), 缘由=缘由,
                     轴根=轴根, 留底=_钩, 结果=结果, 门房=门房, 四格=四格, 谁=谁)
    备份 = 记[0] if 记 else "没留底（正本没写）"
    本码 = _写码.get(码, 码)
    # 只有真写成（写正本回 0）才刷；回执里的门拒/位置拒/箱拒一律不碰状态文件。
    # 临时轴根（桩测/换根）不刷：状态文件是生产那一份，测试不许写真现场。
    if 本码 == 0 and isinstance(本段, dict) and _是生产轴根(轴根):
        _记本段落定(本段.get("起毫"), 本段.get("会话") or "")
    return 本码, 话, 备份


def _拼天轴(天, 债, 轴行):
    """一天的轴文件：表头 -> 欠账区 -> 轴行（轴行已经重铺过）。

    表头那句「N 段」只数主体（`_是段行`）：按天子类 / 虚行不是段，不许把段数抬上去
    （木木 2026-11-23「跨天段与段表的底座」第四节）。
    """
    段数 = sum(1 for l in 轴行 if _是段行(l))
    头 = "# 轴 · %s\n\n%d 段。一段 = 上一次压缩到这一次压缩之间。\n\n" % (天, 段数)
    块 = ("\n".join(债).rstrip("\n") + "\n\n") if 债 else ""
    return 头 + 块 + "\n".join(轴行) + "\n"


def 换色(行, 值):
    """给一行轴换掉/补上「色」栏：有就替换它的值，没有就追加到行尾。

    位置口径（2026-12-10 木木）：色栏在整行最后；但行尾若有「｜补·批号」/「｜改·批号」
    这种尾标（见 _TAG_TAIL），色要排在尾标**前面**——尾标得留在最后，_TAG_TAIL 才剥得掉。
    值以「黄-已核：」开头时，冒号后面那段是核过的结论，原样接在后面，一字不动、也不再补
    一个冒号（跟 FIELD_QUOTE 以「（」开头原样接同一个路数）。
    """
    值 = str(值 or "").strip()
    行 = str(行 or "").rstrip()
    if not 值:
        return 行
    尾 = ""
    m = _TAG_TAIL.search(行)
    if m:
        尾 = 行[m.start():]
        行 = 行[:m.start()].rstrip()
    新栏 = FIELD_COLOR + "：" + 值
    现 = re.search(r"[｜|]\s*" + re.escape(FIELD_COLOR) + r"\s*[：:]", 行)
    if 现:
        后 = len(行)
        for 隔 in ("｜", "|"):
            k = 行.find(隔, 现.end())
            if k >= 0:
                后 = min(后, k)
        行 = 行[:现.start()] + "｜" + 新栏 + 行[后:]
    else:
        行 = 行 + "｜" + 新栏
    return 行 + 尾


def _拼行(起, 止, 会话, 号, 栏, 用量, 缘由):
    """拼一行轴：段号 + 起止 + 会话号 + 摘要各栏。"""
    head = "- %s%s-%s [%s]" % ((号 + " ") if 号 else "", 起, 止, 会话)
    parts = []
    for 名 in (FIELD_DID, FIELD_CHAT, FIELD_STOP, FIELD_STATE):
        if 栏.get(名):
            parts.append(名 + "：" + 栏[名])
    # 原话那一栏自带抬头（原话（谁 几点，一字未改）：内容），抬头里的日期要跟着走，
    # 所以值以「（」开头就原样接，不另加冒号。
    if 栏.get(FIELD_QUOTE):
        v = 栏[FIELD_QUOTE]
        parts.append(FIELD_QUOTE + (v if v.startswith("（") else "：" + v))
    if 用量:
        parts.append("用量：~%s tokens" % 用量)
    if 缘由:
        parts.append("缘由：%s" % 缘由)
    行 = head + (" " + "｜".join(parts) if parts else "")
    # 色栏永远在整行最后（尾标由 换色 排在它后面剥掉）；黄-已核 的结论原样接。
    if 栏.get(FIELD_COLOR):
        行 = 换色(行, 栏[FIELD_COLOR])
    return 行


class 汇总页读不出(ValueError):
    """汇总页（派生件）读不出来：天正本已经落好，这一趟只是没刷成汇总页。

    2026-11-20 19:50：`_读文本` 把页读失败包成 ValueError，可调用方只捕 OSError，
    结果正本写成了却被报成失败（语义不对）。所以只把「读汇总页」这一步单独标出来，
    调用方按「问题」记；别的 ValueError（真 bug）照样往上抛，不许吞成成功。
    """


def _铺主轴(路, 天, 行, 起, 会话, 号, 旁键=None):
    """把这一行铺进汇总页的 `## <天>` 那一节：同键覆盖，别的日子一个字不碰。

    旁键 不为 None ＝ 这一行是按天子类/虚行：按 旁键 认同段那条旧旁行（幂等，不铺第二条），
    认不到才追加。主体行（旁键=None）照原路认。
    """
    try:
        行们 = _读文本(路).splitlines()
    except ValueError as e:
        raise 汇总页读不出(str(e)) from None
    sec = -1
    for k, row in enumerate(行们):
        if row.strip() == "## " + 天:
            sec = k
            break
    if sec < 0:
        if 行们 and 行们[-1].strip():
            行们.append("")
        行们 += ["## " + 天, "", 行]
    else:
        end = len(行们)
        for k in range(sec + 1, len(行们)):
            if 行们[k].startswith("## "):
                end = k
                break
        hits = []
        if 旁键 is not None:
            for k in range(sec + 1, end):
                if _是旁行(行们[k]) and _同旁段(_旁行信息(行们[k]), 旁键):
                    hits.append(k)
        else:
            for k in range(sec + 1, end):
                m = RE_LINE.match(行们[k])
                if not m or m.group(3) != 会话:
                    continue
                if 号:
                    if _读号(行们[k]) == 号:
                        hits.append(k)
                elif _同键(行们[k], 起, 会话):
                    hits.append(k)
            if not hits and 号:
                # 带号但汇总页还没有这个号（第一次铺）：退回旧键认，别铺出第二条。
                for k in range(sec + 1, end):
                    if _同键(行们[k], 起, 会话):
                        hits.append(k)
        if hits:
            keep = hits[-1]
            行们[keep] = 行
            if len(hits) > 1:
                drop = set(hits) - {keep}
                行们 = [r for i, r in enumerate(行们) if i not in drop]
        else:
            at = end
            if at > 0 and not 行们[at - 1].strip():
                at -= 1  # 插在本节末尾那个空行前面
            行们.insert(at, 行)
    # 只重排这一节里的轴行；标题、空行、欠账原地不动
    sec = -1
    for k, row in enumerate(行们):
        if row.strip() == "## " + 天:
            sec = k
            break
    if sec >= 0:
        mend = len(行们)
        for k in range(sec + 1, len(行们)):
            if 行们[k].startswith("## "):
                mend = k
                break
        pos = [k for k in range(sec + 1, mend) if RE_LINE.match(行们[k])]
        if len(pos) > 1:
            for slot, txt in zip(pos, _重铺([行们[k] for k in pos], 天)):
                行们[slot] = txt
    _原子写(路, "\n".join(行们).rstrip("\n") + "\n")


def _记视图丧(根, 为什么):
    """视图没刷上必须留一条丧。2026-11-15 抓到的教训：它静默吞掉过一次，
    视图在 11-14 09:04 冻了整整一天没人发现。账本走 .dsh-switchman\\axis\\视图-失败.log。"""
    try:
        import io
        import time
        目 = os.path.dirname(os.path.abspath(os.fspath(根)))
        路 = os.path.join(目, "视图-失败.log")
        with io.open(路, "a", encoding="utf-8", newline="\n") as f:
            f.write("%s\t%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), 为什么))
    except Exception:  # noqa: BLE001 —— 记丧再失败也不能把落轴带崩，但上面那句已经喊出去了
        pass


def _玻璃对账照一眼():
    """抖完顺路拿底稿照一眼（木木 11-15 05:59 ＋ 11-16 00:45 定）。

    玻璃对账 不另起钟：正本刚被写动、视图刚刷完，就是那一下「抖动」。
    一分钟内只照一次（连着抖不重复照）；照的结果落 <状态>\\玻璃对账-最近.json，
    照不上也落一行带「错」，绝不抛。

    2026-11-16 00:49 修：原来这段藏在 _刷视图 里，用了 sys 却没 import sys，
    NameError 被 except 吞掉——等于从来没照过一次，而且看不出来。所以提到模块这一层、
    把结果落到盘上：它要么留下时间戳和结论，要么留下错，不许静默。
    """
    try:
        import json  # noqa: PLC0415
        import subprocess  # noqa: PLC0415
        import sys as _sys  # noqa: PLC0415
        import time as _t  # noqa: PLC0415
        from 共用.册 import 路径 as 路径册  # noqa: PLC0415

        状态 = 路径册.状态()
        状态.mkdir(parents=True, exist_ok=True)
        戳 = 状态 / "玻璃对账-限频"
        记录 = 状态 / "玻璃对账-最近.json"
        脚本 = 路径册.场地() / "run" / "玻璃对账.py"
        今 = _t.time()
        try:
            if 今 - 戳.stat().st_mtime < 60:
                return
        except OSError:
            pass
        try:
            戳.write_text("%.0f" % 今, encoding="utf-8")
        except OSError:
            pass
        if not 脚本.is_file():
            return

        起 = _t.time()
        r = subprocess.run(
            [_sys.executable, "-X", "utf8", str(脚本), "--json"],
            capture_output=True, text=True, encoding="utf-8", timeout=120,
        )
        收 = {"时间": _t.strftime("%Y-%m-%d %H:%M:%S"), "退出码": r.returncode,
              "秒": round(_t.time() - 起, 1), "脚本": str(脚本)}
        末 = [l for l in (r.stdout or "").splitlines() if l.strip().startswith("{")]
        if 末:
            try:
                j = json.loads(末[-1])
            except ValueError:
                j = None
            if isinstance(j, dict):
                for k in ("总笔", "差", "差天", "一句话"):
                    if k in j:
                        收[k] = j[k]
            else:
                收["错"] = "对照结果没解析出来"
        else:
            收["错"] = ((r.stdout or "") + (r.stderr or "")).strip()[-300:] or "没有输出"
        记录.write_text(json.dumps(收, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 —— 照一眼是附带的，出事只落一行错，绝不带崩写轴
        try:
            import json as _j  # noqa: PLC0415
            import time as _t2  # noqa: PLC0415
            from 共用.册 import 路径 as _路径  # noqa: PLC0415
            _状态 = _路径.状态()
            _状态.mkdir(parents=True, exist_ok=True)
            (_状态 / "玻璃对账-最近.json").write_text(_j.dumps(
                {"时间": _t2.strftime("%Y-%m-%d %H:%M:%S"), "退出码": -1,
                 "错": "%s: %s" % (type(e).__name__, e)},
                ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


def _刷视图(根):
    """正本写完，把工作区那份只读视图刷一遍（视图是生成物，不是正本）。

    刷不上不改落轴的结果（正本已经对了），但**必须留丧**：写日志＋把话喊出来。"""
    m = _轴模块件()

    if m is None:
        _记视图丧(根, "轴模块没读到，视图没刷")
        return "没刷（轴模块没读到）"
    try:
        cwd = m._项目根(os.path.join(根, "轴"))
        if not cwd:
            _记视图丧(根, "轴根不在场地里，视图没刷")
            return "没刷（轴根不在场地里）"
        数 = len(m.刷视图(cwd, "AX-LAND-001"))
        差 = m.视图差异(cwd)
        if 差:
            _记视图丧(根, "刷完仍对不上：%s" % "；".join(差[:5]))
        _玻璃对账照一眼()
        return "刷了 %d 个" % 数
    except Exception as e:  # noqa: BLE001 —— 视图是附带的，别让它把写轴带崩
        _记视图丧(根, "刷视图炸了：%s" % e)
        return "没刷成（%s）" % e


# ---------------------------------------------------------------- 重铺汇总（派生页）
# 2026-11-24：11-22 那节整节缺失、11-23 缺 C 行——昨晚写主体行时给了 主轴=False，今天重跑
# 同参数走「冻结」早返回，汇总页就没再铺。病根不在写段，在「汇总页只能一行一行跟着铺」：
# 只要有一趟没跟，就悄悄缺下去，谁也发现不了。所以补一个从正本重铺的正式入口。
# 边界钉死：这是派生视图，只读天正本、只写汇总页；天正本、箱子、玻璃账一个字都不碰。
_天名式 = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _正本天们(根):
    """正本\\轴 底下有哪些天（YYYY-MM-DD.md），升序；目录读不到算空。"""
    目录 = os.path.join(根, "轴")
    try:
        名们 = os.listdir(目录)
    except OSError:
        return []
    出 = []
    for 名 in 名们:
        if not 名.endswith(".md"):
            continue
        天 = 名[:-3]
        if _天名式.match(天) and os.path.isfile(os.path.join(目录, 名)):
            出.append(天)
    return sorted(出)


def _拆汇总页(文):
    """汇总页 -> (页头行们, 节们[(标题行, 体行们)])；体行原样留着，末尾空行拼页时统一收。"""
    头 = []
    节们 = []
    当前 = None
    for l in 文.splitlines():
        if l.startswith("## "):
            当前 = [l, []]
            节们.append(当前)
        elif 当前 is None:
            头.append(l)
        else:
            当前[1].append(l)
    return 头, 节们


def _节是天(标题):
    """这个 `## …` 标题是不是一天（`## 2026-11-22`）。欠账那种别的节不认。"""
    return 标题.startswith("## ") and bool(_天名式.match(标题[3:].strip()))


def _收边空行(行们):
    """去掉首尾的空行（原地改传进来的那份 list）；节内中间的空行原样留着，拼页时头尾各留一个。"""
    while 行们 and not 行们[0].strip():
        行们.pop(0)
    while 行们 and not 行们[-1].strip():
        行们.pop()
    return 行们


def _改段数声明(头们, 段数):
    """页头那句「N 段。」只数主体；找不到就补一句，别把页头别的字碰掉。"""
    for k, l in enumerate(头们):
        m = re.match(r"^(\d+)(\s*段。.*)$", l)
        if m:
            头们[k] = "%d%s" % (段数, m.group(2))
            return
    位 = 0
    while 位 < len(头们) and 头们[位].strip():
        位 += 1
    头们[位:位] = ["", "%d 段。一段 = 上一次压缩到这一次压缩之间。" % 段数]


def _铺天节(天, 根):
    """读一天正本 → 汇总页里这一天该有的块（"## 天"、空行、主体与旁行按轴序）；正本不在回 None。

    排法跟 _铺主轴 一样：主体用 _重铺 那把尺、旁行（子类/虚行）插在它该在的位置（_并轴行）。
    """
    _路, 存在, 行们, _债 = _读天轴全(天, 根)
    if not 存在:
        return None
    主体 = [l for l in 行们 if _是段行(l)]
    旁们 = [l for l in 行们 if _是旁行(l)]
    块 = []
    for l in _并轴行(主体, 旁们, 天):
        if l not in 块:  # 同一行抄重了也只留一条（幂等：跑两次一个样）
            块.append(l)
    return ["## " + 天, ""] + 块


def _刷汇总视图(根):
    """把刚铺好的正本汇总页照进工作区那份只读视图；**只动汇总页，天视图一个字节不碰**。

    照 _刷视图 的老口径：视图是生成物，刷不上只留丧、不许把已经铺好的正本带崩。
    2026-11-24：不整份 刷视图，是因为天视图已经是正本的逐字副本，再抄一遍只会让
    `记忆\\轴\\<天>.md` 的 mtime 无谓地翻新（木木明确说过天正本别动）。
    """
    m = _轴模块件()
    if m is None:
        _记视图丧(根, "轴模块没读到，汇总视图没刷")
        return "没刷（轴模块没读到）"
    try:
        cwd = m._项目根(os.path.join(根, "轴"))
        if not cwd:
            _记视图丧(根, "轴根不在场地里，汇总视图没刷")
            return "没刷（轴根不在场地里）"
        源 = _主轴路(根)
        目标 = m.视图汇总(cwd)
        文 = _读文本(源)
        try:
            旧 = _读文本(目标)
        except ValueError:
            旧 = None
        if 旧 == 文:
            return "没动（视图汇总已跟正本一致）"
        os.makedirs(os.path.dirname(目标), exist_ok=True)
        m._清只读(目标)
        m._原子写(目标, 文)
        m._置只读(目标)
        return "刷了 1 个"
    except Exception as e:  # noqa: BLE001 —— 视图是附带的，别把已经铺好的正本带崩
        _记视图丧(根, "刷汇总视图炸了：%s" % e)
        return "没刷成（%s）" % e


def _备份汇总页(根, 主路):
    """改前备份：正本汇总页 → 正本-轴.md，工作区视图汇总页 → 轴.md（木木要看的那份）。

    落 .dsh-switchman\\backups\\汇总重铺-<年月日-时分>\\；项目根认不出就如实说没备份。
    """
    m = _轴模块件()
    try:
        cwd = m._项目根(os.path.join(根, "轴")) if m is not None else None
    except Exception:  # noqa: BLE001 —— 备份是旁路，认不出就当没备份
        cwd = None
    if not cwd:
        return "没备份（项目根认不出：正本树不在 .dsh-switchman 底下）", ""
    目录 = os.path.join(cwd, ".dsh-switchman", "backups",
                        "汇总重铺-" + time.strftime("%Y%m%d-%H%M"))
    os.makedirs(目录, exist_ok=True)

    def _抄(源, 名):
        """抄一份；视图那份是只读的，别把只读位也抄到备份上（下一趟再备份会写不进去）。"""
        目标 = os.path.join(目录, 名)
        if os.path.exists(目标):
            try:
                os.chmod(目标, 0o666)
            except OSError:
                pass
        shutil.copy(源, 目标)
        try:
            os.chmod(目标, 0o666)
        except OSError:
            pass

    抄了 = []
    if os.path.isfile(主路):
        _抄(主路, "正本-轴.md")
        抄了.append("正本-轴.md")
    if m is not None:
        try:
            视图路 = m.视图汇总(cwd)
        except Exception:  # noqa: BLE001
            视图路 = ""
        if 视图路 and os.path.isfile(视图路):
            _抄(视图路, "轴.md")
            抄了.append("轴.md")
    if not 抄了:
        return "没备份（没有可抄的文件）", 目录
    return "备份 %d 份：%s" % (len(抄了), "、".join(抄了)), 目录


def 重铺汇总(天=None, 起=None, 止=None, 天数=None, 轴根=None, 干跑=False):
    """按天正本重铺汇总页（轴.md）：派生视图，不动天正本、不碰箱。

    汇总页是「手机壳」，天正本才是「手机」：壳是派生件，能按范围现铸、丢了能整页
    重铺（留底那边也按这个口径豁免了壳、只保手机，2026-11-24 木木）。所以有四种给法：

      · 什么都不给            = 全量：按正本里的全部天重铺，旧天节一个不留；
      · 天="2026-11-12"       = 只保证那一天跟正本一致（别的天节原样留着）；
      · 起/止（各可省一端）    = 只铺这一段里的天，范围外的旧天节一律拿掉；
      · 天数=N                = 铺最近 N 天（含今天），也是范围铺。

    参数冲突（天 跟 起/止/天数 一起给、天数 跟 起/止 一起给、起晚于止）一律 ValueError。
    「N 段」只数主体（旁行不是段，不许把段数抬上去）。干跑=True 只回会写成什么样、不落盘。
    """
    根 = _轴根(轴根)
    主路 = _主轴路(根)
    try:
        旧文 = _读文本(主路)
    except ValueError as e:
        raise 汇总页读不出(str(e)) from None
    旧头, 旧节们 = _拆汇总页(旧文)
    旧天节 = {}
    for 标题, 体 in 旧节们:
        if _节是天(标题):
            旧天节[标题[3:].strip()] = [标题] + list(体)

    if 天 is not None and (起 is not None or 止 is not None or 天数 is not None):
        raise ValueError("重铺汇总：天 和 起/止/天数 只能给一种——要么给一天，要么给一段，要么全量")
    if 天数 is not None and (起 is not None or 止 is not None):
        raise ValueError("重铺汇总：天数 和 起/止 不能一起给——天数=N 就是最近 N 天")

    if 天 is not None:
        要 = _天(天)
        天路 = _天轴路(根, 要)
        if not os.path.isfile(天路):
            raise FileNotFoundError("这一天的正本不在：%s；汇总页照正本铺，没正本不凭空造" % 天路)
        重铺天们 = [要]
        天序 = sorted(set(旧天节) | {要})
    elif 起 is not None or 止 is not None or 天数 is not None:
        # 范围铺：只按范围里的正本天出节，范围外的旧天节就是要被拿掉的东西。
        正本天们 = _正本天们(根)
        if 天数 is not None:
            if isinstance(天数, bool) or not isinstance(天数, (int, str)):
                raise ValueError("重铺汇总：天数 得是正整数，你给的是 %r" % (天数,))
            try:
                数 = int(str(天数).strip())
            except ValueError:
                raise ValueError("重铺汇总：天数 得是正整数，你给的是 %r" % (天数,)) from None
            if 数 < 1:
                raise ValueError("重铺汇总：天数 至少是 1，你给的是 %r" % (天数,))
            止日 = datetime.date.today()
            起日 = 止日 - datetime.timedelta(days=数 - 1)
            起, 止 = 起日.isoformat(), 止日.isoformat()
        else:
            起 = _天(起) if 起 is not None else ""
            止 = _天(止) if 止 is not None else ""
            if 起 and 止 and 起 > 止:
                raise ValueError("重铺汇总：起 %s 晚于 止 %s；一段的日子给反了" % (起, 止))
        重铺天们 = [d for d in 正本天们 if (not 起 or d >= 起) and (not 止 or d <= 止)]
        if not 重铺天们:
            raise FileNotFoundError(
                "这一段的轴正本一天都没有（起=%s 止=%s）：%s；先确认轴根指对了"
                % (起 or "最早", 止 or "最晚", os.path.join(根, "轴")))
        天序 = list(重铺天们)
    else:
        重铺天们 = _正本天们(根)
        if not 重铺天们:
            raise FileNotFoundError("轴正本目录里一天都没有：%s；先确认轴根指对了" % os.path.join(根, "轴"))
        天序 = list(重铺天们)

    新天节 = {}
    for d in 重铺天们:
        块 = _铺天节(d, 根)
        if 块 is None:
            raise FileNotFoundError("这一天的正本读不出来：%s" % _天轴路(根, d))
        新天节[d] = 块

    # 别的节（欠账等）原样留着，只挪位置到天节前面，内容一个字不动
    保留节们 = [(标题, list(体)) for 标题, 体 in 旧节们 if not _节是天(标题)]

    段数 = 0
    天块们 = []
    变天 = []
    for d in 天序:
        if d in 新天节:
            块 = 新天节[d]
        elif d in 旧天节:
            块 = [旧天节[d][0], ""] + _收边空行(list(旧天节[d][1:]))
        else:
            continue
        段数 += sum(1 for l in 块 if _是段行(l))
        天数 = sum(1 for l in 块 if _是段行(l))
        旧块 = 旧天节.get(d)
        旧数 = sum(1 for l in 旧块 if _是段行(l)) if 旧块 else 0
        if 旧块 is None or _收边空行(list(旧块[1:])) != _收边空行(list(块[1:])):
            变天.append((d, 旧数, 天数))
        天块们.append(块)

    头们 = _收边空行(list(旧头))
    if not 头们:
        头们 = ["# 轴 · 汇总"]
    _改段数声明(头们, 段数)

    行们 = list(头们) + [""]
    for 标题, 体 in 保留节们:
        行们 += [标题, ""] + _收边空行(体) + [""]
    for 块 in 天块们:
        行们 += 块 + [""]
    文 = "\n".join(行们).rstrip("\n") + "\n"

    同一份 = (旧文 == 文)
    回执 = {"汇总": 主路, "天": 天序, "段": 段数, "行数": len(文.splitlines()),
            "变天": 变天, "干跑": bool(干跑)}
    if 干跑:
        回执.update({"写了": False, "备份": "没备份（干跑）", "备份目录": "",
                     "视图": "没刷（干跑）", "文": 文})
        return 回执
    if 同一份:
        # 正本已经是重铺后的样子：别再动它，但视图可能落后，照一眼
        回执.update({"写了": False, "备份": "没写（汇总页已是重铺后的样子）",
                     "备份目录": "", "视图": _刷汇总视图(根)})
        return 回执
    备份, 备份目录 = _备份汇总页(根, 主路)
    _原子写(主路, 文)
    视图 = _刷汇总视图(根)
    _玻璃对账照一眼()
    回执.update({"写了": True, "备份": 备份, "备份目录": 备份目录, "视图": 视图})
    return 回执


# ---------------------------------------------------------------- 对外
def _读主体行秒(根, 天字):
    """读某一天正本里的主体行（只读，给读旁行时认主体号/共几天用）：[{号,会话,起秒,止秒}]。"""
    出 = []
    try:
        文 = _读文本(_天轴路(根, 天字))
    except (ValueError, OSError):
        return 出
    for l in 文.splitlines():
        if not _是段行(l):
            continue
        m = RE_LINE.match(l)
        try:
            起秒, 止秒 = 轴页册.轴行起止秒(l, 天字)
        except Exception:  # noqa: BLE001 —— 认不出就当没有这一行
            continue
        出.append({"号": _读号(l), "会话": (m.group(3) or "").lower() if m else "",
                   "起秒": 起秒, "止秒": 止秒})
    return 出


def _旁落几(起秒, 止秒, 要天):
    """主体那段跨几天、要问的那一天是第几天 → (第几天, 共几天)；认不出回 (0, 0)。

    止正好是零点时算前一天（那一秒其实是下一段的地盘）：跟段表「半开区间」同一口径。
    """
    try:
        起日 = datetime.datetime.fromtimestamp(int(起秒), _TZ).date()
        止日 = datetime.datetime.fromtimestamp(int(止秒) - 1, _TZ).date()
        要日 = datetime.datetime.strptime(str(要天), "%Y-%m-%d").date()
    except (TypeError, ValueError, OSError):
        return 0, 0
    共 = (止日 - 起日).days + 1
    第 = (要日 - 起日).days + 1
    if 共 < 1 or not (1 <= 第 <= 共):
        return 0, 0
    return 第, 共


def _拆旁行(行, 根=None):
    """一条旁行（子类/虚行）-> 字典（读轴 用，字段跟主体行同一个形状，另带那五格）。"""
    信 = _旁行信息(行)
    m = RE_子类.match(行) or RE_虚行.match(行)
    f = _拆栏(m.group("尾") or "") if m else {}
    起 = "%s %s" % (m.group("起日"), m.group("起")) if m else ""
    止 = "%s %s" % (m.group("止日"), m.group("止")) if m else ""
    主体号 = 信.get("主体号") or ""
    主体天 = 信.get("主体天") or ""
    第, 共 = int(信.get("第几天") or 0), 0
    if 根 and 主体天:
        同壳 = [x for x in _读主体行秒(根, 主体天) if x["会话"] == 信.get("会话")]
        if 信.get("类") == "虚行":
            日00 = datetime.datetime.strptime(m.group("起日"), "%Y-%m-%d").replace(tzinfo=_TZ)
            低, 高 = int(日00.timestamp()), int(日00.timestamp()) + 86400
            中 = [x for x in 同壳 if x["起秒"] is not None and x["止秒"] is not None
                  and int(x["起秒"]) <= 低 and 高 <= int(x["止秒"])]
        else:
            中 = [x for x in 同壳 if 主体号 and x["号"] == 主体号]
        if len(中) == 1:
            x = 中[0]
            if not 主体号:
                主体号 = x["号"]
            if x["起秒"] is not None and x["止秒"] is not None:
                共 = _旁落几(x["起秒"], x["止秒"], 主体天)[1]
                if 信.get("类") == "虚行":
                    第 = _旁落几(x["起秒"], x["止秒"], m.group("起日"))[0]
    return {
        "行": 行,
        "段号": 信.get("号") or "",
        "起": 起,
        "止": 止,
        "会话": 信.get("会话") or "",
        FIELD_DID: f.get(FIELD_DID, ""),
        FIELD_CHAT: f.get(FIELD_CHAT, ""),
        FIELD_STOP: f.get(FIELD_STOP, ""),
        FIELD_STATE: f.get(FIELD_STATE, ""),
        FIELD_USED: f.get(FIELD_USED, ""),
        FIELD_WHY: f.get(FIELD_WHY, ""),
        "字数": len(f.get(FIELD_CHAT) or ""),
        "完整": bool(f.get(FIELD_DID) or f.get(FIELD_CHAT) or f.get(FIELD_STOP)),
        "虚": 信.get("类") == "虚行",
        "子类": 信.get("类") == "子类",
        "主体号": 主体号,
        "第几天": 第,
        "共几天": 共,
        "主体天": 主体天,
    }


def _拆行(行, 根=None):
    """一行轴 -> 字典（读轴 用）。旁行（按天子类/虚行）也认，另带 虚/子类/主体号等五格。"""
    if _是旁行(行):
        return _拆旁行(行, 根)
    m = RE_LINE.match(行)
    f = _拆栏(m.group(4)) if m else {}
    return {
        "行": 行,
        "段号": _读号(行),
        "起": _行起(行) or (m.group(1) if m else ""),
        "止": m.group(2) if m else "",
        "会话": m.group(3) if m else "",
        FIELD_DID: f.get(FIELD_DID, ""),
        FIELD_CHAT: f.get(FIELD_CHAT, ""),
        FIELD_STOP: f.get(FIELD_STOP, ""),
        FIELD_STATE: f.get(FIELD_STATE, ""),
        FIELD_USED: f.get(FIELD_USED, ""),
        FIELD_WHY: f.get(FIELD_WHY, ""),
        "字数": len(f.get(FIELD_CHAT) or ""),
        "完整": _完整(行),
        "虚": False,
        "子类": False,
        "主体号": _读号(行),
        "第几天": 0,
        "共几天": 0,
        "主体天": "",
    }


def 读轴(天, 起=None, 会话=None, 轴根=None):
    """读一天的轴；给了 起 + 会话，再挑出这一段那一行（段号优先、再起点）。

    天轴文件不存在不算错（那一天还没写过）：存在=False、行数=0。轴正本目录不在报
    FileNotFoundError；文件读不出来报 ValueError。返回结构见文件头。

    2026-11-23 加（跨天段「三种行」）：每一行另带 `虚`／`子类`／`主体号`／`第几天`／
    `共几天`／`主体天`。主体行 虚/子类 为 False、主体号就是它自己的号；按天子类和虚行
    带 True 并指回它那条主体（主体号认不出时留空）。旁行不是段：不进 `段号` 那串，
    也不参与 起+会话 的认行。
    """
    天 = _天(天)
    根 = _轴根(轴根)
    路, 存在, 全部行, 债 = _读天轴全(天, 根)
    轴行 = [l for l in 全部行 if _是段行(l) or _是旁行(l)]
    主体行 = [l for l in 轴行 if _是段行(l)]
    行们 = [_拆行(l, 根) for l in 轴行]
    本段 = None
    if 起 is not None or 会话 is not None:
        if 起 is None or 会话 is None:
            raise ValueError("要挑这一段，起 和 会话 得一起给（认行要两把钥匙）")
        起 = _时分(起, "起")
        会话 = _会话(会话)
        i, 怎么 = _找行(主体行, 起, 会话)
        if i >= 0:
            本段 = dict(_拆行(主体行[i], 根), 认法=怎么, 索引=i)
    return {
        "天": 天, "轴": 路, "存在": 存在, "行数": len(轴行),
        "轴行": 行们,
        "段号": [x["段号"] for x in 行们 if x["段号"] and not x["子类"] and not x["虚"]],
        "债行数": len(债), "本段": 本段,
    }


def 该另开(天, 起, 会话, 摘要=None, 轴根=None):
    """这一段该不该另起一行：同键已结账、正文又不一样 → 另开，旧行一个字不动。

    给的 摘要 用来比正文三栏；不给就只说「同键已结账」，不猜正文变没变。
    建议起点 = 旧行止（接在它后面；要「止之后第一拍」请问钟那一件，本模块不读钟）。
    """
    天 = _天(天)
    起 = _时分(起, "起")
    会话 = _会话(会话)
    根 = _轴根(轴根)
    路, _存在, 轴行, _债 = _读天轴(天, 根)
    out = {"另开": False, "理由": "", "天": 天, "起": 起, "会话": 会话,
           "轴": 路, "旧行": "", "旧止": "", "建议起点": ""}
    i, _怎么 = _找行(轴行, 起, 会话)
    if i < 0:
        out["理由"] = "这把键（起点 + 会话号）还没有行，直接写"
        return out
    旧 = 轴行[i]
    out["旧行"] = 旧
    out["旧止"] = _行止(旧)
    out["建议起点"] = "" if out["旧止"] in ("", "??") else out["旧止"]
    if not _完整(旧):
        out["理由"] = "同键那一行还没写完（止是 ?? 或没正文），覆盖它就行"
        return out
    if 摘要 is None:
        out["理由"] = "同键已结账；给摘要才比得出正文变没变（不给就按旧行不动处理）"
        return out
    栏 = _摘要(摘要)
    新 = (栏.get(FIELD_DID, ""), 栏.get(FIELD_CHAT, ""), 栏.get(FIELD_STOP, ""))
    if _正文(旧) == 新:
        out["理由"] = "同键同正文：冻结，旧行不动"
        return out
    out["另开"] = True
    out["理由"] = "同键已结账、正文不同：旧行不动，另起一行"
    return out


def _报(写了, 码=0, 理由="", 提示="", 模式="", 天="", 起="", 止="", 会话="", 段号="",
        行="", 行数=0, 位置="", 轴="", 主轴="", 主轴写=False, 备份="", 视图="",
        超了=0, 建议起点="", 回执=None):
    """统一返回形状：每个字段都在，主程序不用猜。"""
    return {
        "写了": bool(写了), "码": int(码), "理由": 理由, "提示": 提示, "模式": 模式,
        "天": 天, "起": 起, "止": 止, "会话": 会话, "段号": 段号,
        "行": 行, "行数": int(行数), "位置": 位置,
        "轴": 轴, "主轴": 主轴, "主轴写": bool(主轴写), "备份": 备份, "视图": 视图,
        "超了": int(超了), "上限": CHAT_MAX, "建议起点": 建议起点,
        "回执": list(回执 or []),
    }


def _落箱这一行(天, 行, cwd=None, 根=None):
    """断根（木木 2026-11-15 08:06 定）：这一行写进正本之前，先放进它自己号上的箱子。

    号只从这一行身上取（轴本体.read_label），不再让外面回头扫正本、按分钟反查——那条路
    今天断过一次：写一段 补进去的 A/B/D/G 四行，箱子里只有原文两格，轴格一直是空的。
    cwd 是工作区根（箱根跟着它走）；不给就问库。

    返回 (码, 话)：码 0 = 可以写正本；非 0 = 箱子这关没过，正本这一行不许写（2026-11-15 08:17
    改回真闸，木木的原话：塞不进去就打开看，不是撞一下就放你走）。
    """
    本体 = _本体()
    try:
        号 = 本体.read_label(行)
        if not 号:
            # 不许静默：号取不到也得看见这一行没进箱。写一段 自己会发号，这条只兜底。
            return 0, "这一行没号，没进箱（箱子要「天 + 号」才认得出是哪一段）"
        if cwd is None:
            # 2026-11-15：箱子跟着轴正本根走，不再一律钉在真工地上——临时轴根
            # （测试、换根）不该把格子塞进真箱子；正本根是默认那层时，两边是同一个地方。
            底 = _门房根(根) if 根 else str(共用.调("根"))
        else:
            底 = os.path.abspath(os.path.expanduser(_文本(cwd, "cwd")))
        return 本体.落箱(底, 天, 号, 行)
    except Exception as e:  # noqa: BLE001 —— 箱这层出任何错都算没放进，不许写正本
        return getattr(本体, "REFUSE_BOX", 20), "箱没落成（%s）—— 箱子这关没过，正本这一行不写" % (e,)


def 写一段(天, 起=None, 止=None, 会话=None, 摘要=None, 段号="", 用量="", 缘由="", 轴根=None, 主轴=True,
          cwd=None, 干跑=False):
    """把这一段写成一行，铺进轴正本（同键覆盖、认不到追加、写时重铺）。

    两条路（2026-11-18 木木活儿单第十四条）：

      新路（补轴，只收「哪一段」）——只给 天 + 段号（再加 摘要）：起、止、壳自己问 段表
        （共用.调("段一段")），不许多一个参数。先挡三样：老天不走新路（天早于 换切日，
        码 25）；段表里查不到这一段（码 26，段号写错/那天没切）；段表里 止 是 None
        （后面再没有刀或壳首，码 22——不等于「还开着」，停手了要等换壳或改轴）。
        同一段连落第二次按重复拒（码 23，硬键 = 天 + 段起毫秒 + 会话号，段号不参与——
        补进一段会整段重发号）。起点落在本页**另一条已落行**窗口里也拒（码 24）：
        否则位置闸会把老行的止剪到新起点，绝不拿别人的行来凑。
      旧路（不收段号的老调用，兼容留着）——天 + 起 + 止 + 会话 + 摘要，行为照旧；
        只是**不再把止往下一行起点硬拽**（止点钳制已撤，真撞上的重叠由位置闸拒）。

    旧路新落一行之前先拿「起」回段表问刀界（共用.段表.界含()）：它落在同一壳、同一天的某一段，
    且刀口起跟给定起差不超过 300 秒、给定的止也在那一段里，就按刀口的起/止写——
    人的钟点是估的，段的真起止只有压缩刀那一份（木木 2026-11-19 17:20 定）。
    换成功时提示里留一句「起止按刀口：…（给定 …）」，返回里多一格 刀口；
    落不进刀界 / 差超 300 秒 / 末段还没切出来，都原样落调用方给的，不抛。

    天 = "2026-11-12"；起 / 止 = "HH:MM" 或 "HH:MM:SS"（止不能是 ??）；会话 = 8 位会话号；
    **2026-11-29 起**：起（或止）也可以写成带日期的绝对时刻 `2026-11-27 22:03:56`——跨两三天
    的段（中间没有刀）只给钟点写不下。段仍按「哪边占的分钟多」归天，轴行落**归属天**那份正本
    （跟页同一天，不轴页分离），起止两头照绝对时刻写；判事的闸仍按钟点（跟老写法同一把尺）。
    摘要 = {做了什么, 聊了什么, 停在哪, 状态}（中文或 did/chat/stop/state）；
    段号 不给就沿用同键旧行的号、没有就发当天最大号+1（号只由轴发，段表只读）。
    主轴=True 同时铺 轴.md 汇总；False 不铺；给字符串就写到那条路。
    cwd = 工作区根（箱根跟着它走，默认问库）；只影响箱子，不影响正本落在哪。
    干跑=True 只算到「这一行该长什么样」就回（不落箱、不写正本、不回读）：给压缩刀落之前的
    「提前写轴」先看要落的那一行，别拿它冒充落盘——门房/位置/箱子/回读/声明/归页 都没跑。

    返回见文件头。只有参数错（ValueError）和轴正本目录不在（FileNotFoundError）抛；
    覆盖 / 回老壳 / 已结账 / 字数超限 / 空桩 / 段表没止 / 重复落 / 会剪旧行 / 老天 /
    段表里没这一段，都只是「写了=False + 码」，不抛。
    正本落盘之前先过箱子（断根 + 真闸）：箱里这一格放不进去、或已有一份不一样的，
    这一趟就拒（码 20），正本一个字不写——箱子是闸，不是痕迹。
    落盘本身只走 共用.调("写正本")（2026-11-15，木木 11:00 定死判序）：门房（壳）→
    四格（领证发号/归属）→ 位置（验金字塔 + 段号查重；有东西就带回收回四格重领证，
    不能自己挪、不能硬插）→ 数量（段数声明按实际段行重算）。缺哪道都不落盘。
    """
    天 = _天(天)
    本段毫 = None
    新路 = bool(段号) and 起 is None and 止 is None and 会话 is None
    if 新路:
        段号 = _段号(段号)
        # 老天不走新路（2026-11-18 第十四条复审）：段表的号与老轴的标签不是一套
        # （11-17 段表 A..K，轴上标签是 I…），拿段号去老天上认行会认错、还会剪错旧行。
        if 天 < 换切日 and 天 not in 重排白名单:
            return _报(False, 码=25,
                        理由="「%s」是老天的轴，不走新路（只收段号那条）：段表的号跟老轴的标签"
                             "不是一套，照段号认行会认错行、甚至把旧行的止剪短。等一次性重切重排"
                             "（活儿单第九条）之后再走这条路；现在要补老天，请用旧路给起止"
                             % (天,),
                        提示="旧路：补轴 <天> <起> <止> <会话号> <做了什么> <聊了什么> <停在哪>",
                        模式="拒绝", 天=天, 段号=段号)
        try:
            段 = _段(天, 段号)
        except ValueError:
            # 段表里没有这一段（比如号写错、或那天还没切出这一段）：别让裸 ValueError 把调用方崩了。
            return _报(False, 码=26,
                        理由="「%s」这一天没有「%s」这一段：段表里查不到（号可能写错，"
                             "或者那天还没切出这一段）" % (天, 段号),
                        提示="先问段表这一天有哪些号（段表 表(天=…))，照它给的号再来；别自己编号",
                        模式="拒绝", 天=天, 段号=段号)
        if 段.get("止") is None:
            # 段表里止空只说明「后面再没有刀或壳首」，不等于「还开着」：最后一段也可能是停手了。
            return _报(False, 码=22,
                        理由="「%s」这一段的段表里没有止（段号 %s，会话 %s）：后面再没有刀或壳首，"
                             "算不出它该到哪里停" % (天, 段号, 段.get("壳") or ""),
                        提示="没有止不等于还没关——如果是停手了，等一次换壳或改轴再处理；"
                             "现在落会把这一段封死",
                        模式="拒绝", 天=天, 段号=段号)
        # T8（2026-11-19）：号只由轴发。段表这一行号空 = 轴上还没这一行；新路手里就没有号，
        # 不许退回去让段表编一个「临时号」（v1 那条已撤）——补轴得先走旧路把轴行落下来。
        显号 = str(段.get("号") or "").strip().upper()
        if not 显号:
            return _报(False, 码=27,
                        理由="段表这一行还没有轴号（轴上没这一行）：先按旧路补轴，别用新路",
                        提示="旧路：补轴 <天> <起> <止> <会话号> <做了什么> <聊了什么> <停在哪>",
                        模式="拒绝", 天=天, 段号=段号)
        段号 = 显号
        起 = _毫秒时分(段.get("起"), "段起")
        止 = _毫秒时分(段.get("止"), "段止")
        会话 = _会话(段.get("壳"))
        # 新路的起止被换算成钟点；跨天段的真起日只有段表那份绝对毫秒里有，先留好。
        _段起 = 段.get("起")
        本段毫 = _段起 if isinstance(_段起, int) and not isinstance(_段起, bool) and _段起 > 0 else None
        带日 = False                      # 新路的起止是段表刻度换算出来的钟点，不带日期
        闸起, 闸止 = 起, 止
    else:
        起 = _时分(起, "起")
        止 = _时分(止, "止点")
        会话 = _会话(会话)
        段号 = _段号(段号)
        带日 = _是带日(起) or _是带日(止)
        if 带日:
            # 2026-11-29：起（或止）写成绝对时刻——跨两三天的段终于写得下了（11-27 22:03 起、
            # 11-29 00:47 止，中间没有刀）。段还是一整段、仍按分钟多寡归 11-28（那条不动）；
            # 轴行也落归属天那份正本，起止写绝对时刻，跟页同一天，不再轴页分离。
            # 下面那些闸仍按钟点判（_四格／认行／门房都是「一天里的秒数」那把尺），只有拼行、
            # 落盘用绝对时刻；旧路「止不晚于起＝跨天」的闸对带日期的不适用（日期已经说清了）。
            起, 止, 闸起, 闸止 = _收带日起止(起, 止)
        else:
            闸起, 闸止 = 起, 止
            # 跨天闸（2026-11-25 木木「先把衔尾蛇做完」）：旧路只收钟点，止不晚于起就是跨零点那一段。
            # 这种段必须走 主体行（两端带日期），旧路硬写会拼出一条没日期、止比起还早的野轴行。
            起秒, 止秒 = _秒(起), _秒(止)
            if 起秒 >= 0 and 止秒 >= 0 and 止秒 <= 起秒:
                return _报(False, 码=33,
                            理由="止 %s 不晚于起 %s：这是跨天段，旧路只收钟点写不出带日期的主体行"
                                 % (止, 起),
                            提示="跨天段走 写轴.主体行(天, 起带日期, 止带日期, 会话, 摘要) 或 补轴 的正路；"
                                 "旧路只给同一天里止在起之后的段",
                            模式="拒绝", 天=天, 起=起, 止=止, 会话=会话)
    栏 = _摘要(摘要)
    用量, 用量废 = _用量(用量)
    缘由 = "" if 缘由 is None else _文本(缘由, "缘由")
    根 = _轴根(轴根)
    路, 存在, 全部行, 债 = _读天轴全(天, 根)
    轴行 = [l for l in 全部行 if _是段行(l)]      # 写段只认主体：旁行不参与认行/发号/重叠
    旁行 = [l for l in 全部行 if _是旁行(l)]      # 重铺天轴时原样带回（2026-11-23）

    if 新路:
        # 四格那一问：这对刀（这一段）走过没有？硬键是 (天, 段起毫秒, 会话号)，
        # 段号不参与——补进一段会整段重发号，拿号当键第二次就漏过去了。
        _旧 = _同段行(轴行, 起, 会话)
        if _旧 >= 0:
            return _报(False, 码=23,
                        理由="「%s」这一段（段号 %s，%s 起，会话 %s）已经落过一行：这是重复落，"
                             "旧行不动" % (天, 段号, 起, 会话),
                        提示="同一段不许连落两次；要改这一段就走改轴（旧行不动、正文不同走另开）",
                        模式="拒绝", 天=天, 起=起, 止=止, 会话=会话, 段号=段号,
                        行=轴行[_旧], 行数=len(轴行), 轴=路)
        # 起点落在本页另一条已落行的窗口里：位置闸会把那一行的止剪到新起点，正文就归错人。
        # 这一种在新路里先拒（码 24），理由要指向那一行的起止，不能只说「重叠」。
        _撞行 = _落在别人窗口(轴行, 会话, 起)
        if _撞行:
            _撞起 = _行起(_撞行) or "?"
            _撞止 = _行止(_撞行) or "??"
            _撞起秒, _撞止秒, _新止秒 = _秒(_撞起), _秒(_撞止), _秒(止)
            if _撞起秒 >= 0:
                if 0 <= _撞止秒 < _撞起秒:
                    _撞止秒 += 86400
                if 0 <= _新止秒 < _撞起秒:
                    _新止秒 += 86400
            # 2026-11-18 复审补：码 24 拦两种形状，理由得分开说——
            # 新止没越过老止（接不上）：位置闸本来就会拒，落进去只是重叠；
            # 新止越过老止：位置闸会真把老行的止剪到新起点，那截正文就归错人。
            _会剪 = not (_撞起秒 >= 0 and _撞止秒 >= 0 and _新止秒 >= 0) or _新止秒 > _撞止秒
            if _会剪:
                _因 = ("「%s」这一段起 %s 落在 %s 这一行（%s-%s）里面（会话 %s）："
                       "新止越过这一行的止，硬落会让位置闸把它的止剪到 %s，"
                       "前面那截正文就归错了行"
                       % (天, 起, _读号(_撞行) or "另一条", _撞起, _撞止, 会话, 起))
            else:
                _因 = ("「%s」这一段起 %s 压在这一行（%s-%s）里面（会话 %s）："
                       "落进去会跟它重叠（位置闸会拒），别拿这一趟去改别人已经落好的行"
                       % (天, 起, _撞起, _撞止, 会话))
            return _报(False, 码=24, 理由=_因,
                        提示="先改那一行（把止收到 %s），或者等重切；别让这一趟去改别人已经落好的行"
                             % (起,),
                        模式="拒绝", 天=天, 起=起, 止=止, 会话=会话, 段号=段号,
                        行=_撞行, 行数=len(轴行), 轴=路)

    mode, 码, 理由, 提示 = _四格(轴行, 会话, 闸起)

    if 用量废:
        # 认不出的用量不往正本里塞，但也不许安静吞掉——在提示里留一句，让调用方看得见。
        提示 = (提示 + "；" if 提示 else "") + (
            "用量「%s」认不出数字（只认 190000 / ~190000 / 190000 tokens / 165k 这类写法），按没给处理"
            % 用量废)

    # 段号先认：同一天同一会话里同号不止一行，这号就认不了，按起点认、写入时换新号；
    # 号是新的（当天还没有）就照用，不因为没有过这个号就把它扔掉。
    显号 = 段号
    if 显号:
        同号 = []
        for _k, _l in enumerate(轴行):
            _m = RE_LINE.match(_l)
            if _m and _m.group(3) == 会话 and _读号(_l) == 显号:
                同号.append(_k)
        if len([_k for _k in 同号 if not _记号(轴行[_k])]) > 1:
            显号 = ""
    # 新路认行只认硬键（起点 + 会话号），不拿段号当钥匙：号会整段重发，老行可能还挂着旧号。
    i, 怎么 = _找行(轴行, 闸起, 会话, "" if 新路 else 显号)

    # 2026-12-09（哈基米判结构、木木点头）：草稿带来的号是从上一段抄下来的，抄重了不许顶着用。
    # `_找行` 认号**不看起点**——号对上了就把那行当成「这一趟要改写的地」。号要是别人那行的，
    # 这一趟就会去改写别人那段（12-09 那段差点把 03:15:15 那段顶掉），最后撞在箱子闸上（20）。
    # 所以：号认到的行起点不是这一段的，就当没号，按起点重认；号是当天已有、但认不到行的，也当没号。
    if 显号 and i >= 0 and 怎么 == "段号" and not _同键(轴行[i], 闸起, 会话):
        # 差得少（起点只漂了几秒到几分钟）那是**同一段写偏了**，照旧认它改写、不丢号；
        # 差过容差（15 分钟 → 木木 2026-12-08「起点条件放宽」那把尺）才算别人那行。
        # 不这么分开，同一段改个起点就会被判成撞号：号丢了、按新起点又认不回去，
        # 旧行留着、这一趟白追加一行（2026-12-09 G 复审点出来的反例）。
        if abs(_秒(_行起(轴行[i])) - _秒(闸起)) > 900:
            显号 = ""
            i, 怎么 = _找行(轴行, 闸起, 会话, "")
    elif 显号 and i < 0:
        for _l in 轴行:
            _m = RE_LINE.match(_l)
            if _m and _m.group(3) == 会话 and _读号(_l) == 显号:
                显号 = ""
                break

    if mode == "refuse":
        if i >= 0:
            # 同键 / 同号那一行本来就是这一趟要写的地：走「改写」这条路（跟源件 replay 一个意思）。
            mode, 码, 理由, 提示 = "改写", 0, "", ""
        else:
            return _报(False, 码=码, 理由=理由, 提示=提示, 模式="拒绝",
                       天=天, 起=起, 止=止, 会话=会话, 段号=显号,
                       行数=len(轴行), 轴=路)

    # 止点钳制已撤（2026-11-18 木木活儿单第十四条）：止按调用方（旧路）或段表（新路）给的落，
    # 不许再拿轴上一行的起点把它硬拽回来；真撞上的重叠交给位置闸（验金字塔）。
    止用 = 止

    # T8（2026-11-19）旧路发号优先级钉死：调用方给的号 > 轴上这一行已有的号 > 页上的号 > _发号（max+1）。
    # 中间那一档先认行再取号——补一段时老行可能还挂着旧号，不能重新发一个把号挪走；
    # 页那一档是 T18（2026-11-20）加的：页是号的主人，这一段页上要是已经领了号，轴上这一行
    # 就抄它，不许另发一个把号挪走。段表那一档还是不许有：段表只读，它自己不号。
    # 问页必须排在下面「刀口换」之后——页的起是刀口，用调用方估的起问几乎永远对不上。
    if not 显号 and i >= 0:
        显号 = _读号(轴行[i])

    # 新落一行（追加/补空档）之前，把调用方估的起止换回刀口（木木 2026-11-19 17:20 口径）。
    # 改写/冻结已有行走不到这儿：i>=0 的行必须先按原起止认出来，换起止就改了键和判定。
    # 新路的起止本来就问段表（＝刀口），不重复问。
    刀口换 = None
    if i < 0 and not 新路 and not 带日:
        # 带日期的不问刀口：给的已经是段表那把绝对尺，再让「天＋钟点」拼出来的刀口来换，
        # 反而可能把两端日期换没了（跨天段的起止本来就只有段表那一份，2026-11-29）。
        刀口起, 刀口止, 刀口话 = _刀口起止(天, 会话, 闸起, 闸止)
        if 刀口话:
            刀口换 = {"起": 起, "止": 止用}
            起, 止用 = 刀口起, 刀口止
            提示 = (提示 + "；" if 提示 else "") + 刀口话

    # 页是号的主人：这一段页上已经有号就抄它。问页一次、结果留着后面「归页」接着用
    # （问两遍就会出「第一次没读到、第二次读到了，于是把页上的号盖掉」那种事）。
    页中, 页重 = {}, set()
    # 问页的起必须是绝对时刻：带日期的起本身就是段表那个刀口，直接拿它问；
    # 老写法照旧拿行上的钟点（页键是一天里的秒数，跟段表一个口径）。
    页查起 = 起 if 带日 else ((_行起(轴行[i]) or 起) if i >= 0 else 起)
    页中 = _页在(天, 页查起, 会话, 重键=页重)
    if 页重:
        提示 = ((提示 + "；" if 提示 else "")
                + "这一秒落了两个页、页号认不出（不猜），照轴发")
    if not 显号:
        页号 = _页号(页中)
        if 页号:
            显号 = 页号
            提示 = ((提示 + "；" if 提示 else "")
                    + "段号 %s 是页上认的（页是号的主人，轴上这一行只是抄本）" % 页号)
    if not 显号:
        显号 = _发号(轴行, 天, 会话, 闸起)

    行 = _拼行(起, 止用, 会话, 显号, 栏, 用量, 缘由)

    # 字数闸（木木 2026-11-09 03:40 定死）：超了就不写，别把轴写成第二本现场。
    字 = len(栏.get(FIELD_CHAT) or "")
    if 字 > CHAT_MAX:
        return _报(False, 码=13,
                   理由="「聊了什么」%d 字，超过上限 %d 字" % (字, CHAT_MAX),
                   提示="把这栏压到 %d 字以内再落；细节进 记忆\\现场.md" % CHAT_MAX,
                   模式="拒绝", 天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
                   行数=len(轴行), 轴=路, 超了=字)

    # 空桩：只有时间、没有三栏正文，不算写完了，不许顶位置。
    if not (栏.get(FIELD_DID) or 栏.get(FIELD_CHAT) or 栏.get(FIELD_STOP)):
        return _报(False, 码=14,
                   理由="这一行只有时间、没有三栏正文（空桩），不算写完了",
                   提示="先把「做了什么 / 聊了什么 / 停在哪」写进摘要，再落",
                   模式="拒绝", 天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
                   行数=len(轴行), 轴=路)

    if i >= 0:
        旧 = 轴行[i]
        if _完整(旧):
            if _正文(旧) == _正文(行):
                # 同键幂等：正文三样一字没变 → 正本这一行不动，连止和用量都不动。
                return _报(True, 码=0, 模式="冻结",
                           天=天, 起=起, 止=_行止(旧) or 止用, 会话=会话,
                           段号=_读号(旧) or 显号, 行=旧, 行数=len(轴行),
                           位置="旧行（第 %d 行）" % (i + 1),
                           轴=路, 主轴="", 主轴写=False, 备份="",
                           视图=_刷视图(根))
            # 已经结账的正文不同：旧行一个字不动，交给调用方另起一行（改轴要主程序拿主意）。
            return _报(False, 码=9,
                       理由="同键已结账、正文不同：旧行不动，另起一行",
                       提示="另开请用 该另开() 给的 建议起点；旧行不改、不删",
                       模式="拒绝", 天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
                       行=旧, 行数=len(轴行), 轴=路,
                       建议起点=_行止(旧))
        # 还没写完（桩 / 草稿）：覆盖它。
        轴行[i] = 行
        位置 = "改写第 %d 行" % (i + 1)
        mode = "改写"
    else:
        轴行.append(行)
        位置 = "追加"

    轴行 = _重铺(轴行, 天)

    # 干跑（2026-11-21「提前写轴」）：把这一行算到「该长什么样」就停手——箱子、门房、位置、
    # 数量、回读、归页一律不跑，正本一个字节不写。插在箱子闸前而不是更早，是为了让
    # 「同键已结账（9）／改写还是追加」这些不改盘的判也一并跑过，干跑报的行才和真落的一致。
    if 干跑:
        果 = _报(False, 码=0, 模式="干跑", 天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
                  行=行, 行数=len(轴行), 位置="干跑（没落盘）", 轴=路)
        果["干跑"] = True
        return 果

    # 箱子闸（木木 2026-11-12 06:28 定的本意，2026-11-15 08:17 改回真闸）：正本落盘之前先过箱。
    # 放不进去、或者箱里已有一份不一样的，就停在这里——塞不进去就打开看，不是撞一下就放你走。
    箱码, 箱话 = _落箱这一行(天, 行, cwd, 根)
    if 箱话:
        提示 = (提示 + "；" if 提示 else "") + 箱话
    if 箱码:
        return _报(False, 码=箱码, 理由=箱话,
                    提示="打开箱子看两边（箱里那份 / 这次要写的），定哪份对：清箱重放，或者照箱里那份写；判不准就别硬写",
                    模式="拒绝", 天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
                    行=行, 行数=len(轴行), 位置=位置, 轴=路)

    文 = _拼天轴(天, 债, _并轴行(轴行, 旁行, 天))
    落 = {}
    房钩 = lambda 天_, 行们_: _门房看(天_, 会话, 闸起, 闸止, 用量, 根)  # noqa: E731
    码, 话, 备份 = _写(路, 文, 落, 房钩, _四格发号,
                      谁=("二夏（补轴）" if mode == "backfill" else "二夏（写一段）"),
                      本段={"起毫": 本段毫 if 本段毫 is not None else _本段毫(天, 起), "会话": 会话})
    if 码:
        if 码 not in (REFUSE_SHELL, 4, REFUSE_PYRAMID, REFUSE_LABEL):
            raise OSError(话)  # 写盘/参数错：老口径是抛，不许变成「写了=False」混过去
        提示 = {
            REFUSE_SHELL: "门房说这个壳进不来：先看门房给的理由（老壳 / 续段 / 牌子），别硬写",
            4: "四格说这一格过不了：重领证也过不了就先看位置回执，别硬写",
            REFUSE_PYRAMID: "这一行会让上一层压住下一层 / 插进上一行：按门里说的行重写起点/止点再落",
            REFUSE_LABEL: "段号只由 写正本 发（接着当天最大号往后发）；段表只读，不许自己造号",
        }[码]
        return _报(False, 码=码, 理由=话, 提示=提示, 模式="拒绝",
                    天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
                    行=行, 行数=len(轴行), 位置=位置, 轴=路,
                    回执=落.get("回执") or [])
    # 位置门可能把这一行的止收到下一行起点：回读、返回、主轴都该用门收过的那一版。
    # 2026-11-18 第十四条复审（洞二）：四格发号可能把新行的号换掉（重号换号不算失败），
    # 回读只认硬键（起点 + 会话号），号以**盘上真写成的那个**为准——不能再拿旧号去比，
    # 否则写成的是 B、返回却报「写了=False 码=7」。
    for _门行 in (落.get("行们") or 轴行):
        if _同键(_门行, 闸起, 会话):
            行 = _门行
            显号 = _读号(行) or 显号
            # 带日期的行止要带日期回来（_行止 只截钟点）；门收过哪一版就报哪一版。
            止用 = (_行止全(行) if 带日 else _行止(行)) or 止用
            break
    _记门房痕(天, 会话, 闸起, 闸止, 根, 落.get("回执"), 显号)

    主路, 主轴写, 主要说 = "", False, ""
    if 主轴:
        if 主轴 is True or 主轴 is None:
            主路 = _主轴路(根)
        else:
            主路 = os.path.abspath(os.path.expanduser(_文本(主轴, "主轴")))
        try:
            _铺主轴(主路, 天, 行, 闸起, 会话, 显号)
            主轴写 = True
        except (OSError, 汇总页读不出) as e:
            主要说 = "主轴没写成（%s）；天轴已经落好" % e

    # 写完回读：这一行在不在、是不是一字不差。
    _路2, _在2, 回读, _债2 = _读天轴(天, 根)
    if not any(l.strip() == 行.strip() for l in 回读):
        return _报(False, 码=7,
                   理由="写完回读对不上：天轴里找不到刚落的这一行",
                   提示="查盘：%s" % 路, 模式="拒绝",
                   天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
                   行=行, 行数=len(回读), 位置=位置, 轴=路,
                   备份=备份, 视图="")

    # 断根（木木 2026-11-15 08:06 定）：箱子的那一格在落盘之前就放进去了（见上面「箱子闸」）。

    # 段数声明统一在册这一层重算（2026-11-13）：写路只算自己的行数，声明一律走
    # 共用.轴册.写声明（从实际段行数算，不拿加一减一凑）。写完立刻读回核一遍，
    # 声明跟实际段行数不一致就抛——这是写路的闸，不许安静放过。
    共用.轴册.写声明(天, 轴=路)
    共用.轴册.核声明(天, 轴=路)

    # T8（2026-11-19）：认段 的「天 → 号表」是进程内缓存，补轴写完一行以后同进程里
    # 还拿旧账认页，会认不出刚发的那个号；写完就清，代价只有一次重建（按天、一整天一次）。
    认段册.清缓存()

    # 发出去的号当场交给页（页是号的主人，2026-11-20 T18 第二半）：排在写完、回读核过、
    # 声明核过之后——前面任何一关返 7 或抛，页头一个字节都不该动。
    try:
        归话 = _归页(天, 会话, 页中, 显号)
    except Exception as e:  # noqa: BLE001 —— 归页是旁路，它出事不许带崩已经落好的正本
        归话 = "号 %s 没写回页头（%s）：页上还空着，等改号那一步补" % (显号, e)
    if 归话:
        提示 = (提示 + "；" if 提示 else "") + 归话

    # 2026-11-17：写成了也把四道闸的回执带出去——「过没过」不该只靠「写成了」倒推，
    # 正门（main.py 补轴）要能当场说清门房／四格／位置／数量各回了一句什么。
    果 = _报(True, 码=0, 理由=主要说, 提示=提示, 模式={"new": "新", "append": "追加", "backfill": "补轴"}.get(mode, mode),
               天=天, 起=起, 止=止用, 会话=会话, 段号=显号,
               行=行, 行数=len(轴行), 位置=位置,
               轴=路, 主轴=主路, 主轴写=主轴写, 备份=备份,
               回执=落.get("回执") or [], 视图=_刷视图(根))
    if 刀口换:
        # 留痕：这一行的起止不是手敲的，是把「起」拿回刀界换出来的（见 _刀口起止）。
        果["刀口"] = {"起": 起, "止": 止用,
                     "给定起": 刀口换["起"], "给定止": 刀口换["止"]}
    return 果


# ---------------------------------------------------------------- 修用量
def _换用量(行, 核):
    """只换一行里的「用量：」那一段；没有就补在末尾；核是空串就把这一段摘掉。

    做法是按 ｜ 切开一段段过、其余各段原样拼回——正文、段号、起止、段的先后都不动。
    """
    段 = ("用量：~%s tokens" % 核) if 核 else ""
    新块, 换过 = [], False
    for x in 行.split("｜"):
        if re.match(r"^\s*用量\s*[：:]", x):
            if 段 and not 换过:
                新块.append(段)
                换过 = True
            continue
        新块.append(x)
    if 段 and not 换过:
        新块.append(段)
    return "｜".join(新块)


def _留底原行(天, 起, 会话, 旧):
    """改前留底：轴修用量-<天>-<时:分>\\ 下放一份原行，另追一行改动记录；返回目录。"""
    目录 = os.path.join(str(共用.调("根")), ".dsh-switchman", "backups",
                        "轴修用量-%s-%s" % (天.replace("-", ""), datetime.datetime.now().strftime("%H%M")))
    os.makedirs(目录, exist_ok=True)
    号 = _读号(旧) or "无号"
    文件 = os.path.join(目录, "%s-%s-原行.md" % (号, 起.replace(":", "")))
    if not os.path.exists(文件):
        with open(文件, "w", encoding="utf-8", newline="\n") as f:
            f.write(旧 + "\n")
    with open(os.path.join(目录, "改动记录.log"), "a", encoding="utf-8", newline="\n") as f:
        f.write("%s %s %s %s\n" % (datetime.datetime.now().strftime("%H:%M:%S"), 号, 起, 会话))
    return 目录


def 修用量(天, 起, 会话, 用量):
    """只改一行轴的用量：正文、段号、起止、行序一个字不动。

    为什么单开这个口子（2026-11-14 09:05）：写一段 的三栏正文没变就走「冻结」，
    连用量都不碰——正本里已经落错的用量就没法用 写一段 改回来。
    这里只做一件事：认行 → 换「用量：」那一段 → 原行先留底 → 天轴、汇总页、视图各刷一遍。

    天 = "2026-11-14"；起 / 会话 认行；用量收裸数字或带 ~／tokens 的写法，认不出就退 2 不写。
    返回 {"改了": bool, "码", "理由", "天", "起", "会话", "段号", "原行", "新行",
          "备份", "轴", "主轴", "行数"}。
    码：0 改成 / 1 这一天里认不到这一行 / 2 用量认不出数字 / 3 这一行本来就是这个用量 /
        18 段号守卫拒 / 19 位置守卫（金字塔门）拒（后两个由唯一写入口判，正本没动）。
    """
    天 = _天(天)
    起 = _时分(起, "起")
    会话 = _会话(会话)
    核, 废 = _用量(用量)
    if 废:
        return {"改了": False, "码": 2, "理由": "用量「%s」认不出数字，按没给处理，没写" % 废,
                "天": 天, "起": 起, "会话": 会话, "段号": "", "原行": "", "新行": "",
                "备份": "", "轴": "", "主轴": "", "行数": 0}
    根 = _轴根(None)
    路, 存在, 全部行, 债 = _读天轴全(天, 根)
    轴行 = [l for l in 全部行 if _是段行(l)]      # 改用量只认主体
    旁行 = [l for l in 全部行 if _是旁行(l)]      # 旁行原样带回，别被这一趟顺手丢掉
    i, _怎么 = _找行(轴行, 起, 会话)
    if i < 0:
        return {"改了": False, "码": 1, "理由": "这一天里认不到 %s 那一行（会话 %s）" % (起, 会话),
                "天": 天, "起": 起, "会话": 会话, "段号": "", "原行": "", "新行": "",
                "备份": "", "轴": 路, "主轴": "", "行数": len(轴行)}
    旧 = 轴行[i]
    新 = _换用量(旧, 核)
    if 新 == 旧:
        return {"改了": False, "码": 3, "理由": "这一行的用量本来就是这个，没动",
                "天": 天, "起": 起, "会话": 会话, "段号": _读号(旧), "原行": 旧, "新行": 旧,
                "备份": "", "轴": 路, "主轴": "", "行数": len(轴行)}
    备份 = _留底原行(天, 起, 会话, 旧)
    # 只换这一行；起止没变，行序不可能变，所以这里不碰 _重铺——「不重排」是这条口子的硬规矩。
    轴行[i] = 新
    落 = {}
    房钩 = lambda 天_, 行们_: _门房看(天_, 会话, 起, _行止(旧) or "", "", 根)  # noqa: E731
    码, 话, _ = _写(路, _拼天轴(天, 债, _并轴行(轴行, 旁行, 天)), 落, 房钩, _四格发号,
                   谁="二夏（修用量）")
    if 码:
        if 码 not in (REFUSE_SHELL, 4, REFUSE_PYRAMID, REFUSE_LABEL):
            raise OSError(话)
        return {"改了": False, "码": 码, "理由": 话, "天": 天, "起": 起, "会话": 会话,
                "段号": _读号(新), "原行": 旧, "新行": 新, "备份": 备份,
                "轴": 路, "主轴": "", "行数": len(轴行),
                "回执": 落.get("回执") or []}
    # 位置门可能收过止：拿盘上那一版做返回值和主轴，别报一个没落进去的止。
    for _门行 in (落.get("行们") or 轴行):
        if _同键(_门行, 起, 会话) and (not _读号(新) or _读号(_门行) == _读号(新)):
            新 = _门行
            break
    _记门房痕(天, 会话, 起, _行止(新) or "", 根, 落.get("回执"), _读号(新))
    主路, 主轴写 = "", False
    try:
        主路 = _主轴路(根)
        _铺主轴(主路, 天, 新, 起, 会话, _读号(新))
        主轴写 = True
    except (OSError, 汇总页读不出) as e:
        主路 = "主轴没改成（%s）" % e
    _刷视图(根)
    return {"改了": True, "码": 0, "理由": "", "天": 天, "起": 起, "会话": 会话,
            "段号": _读号(新), "原行": 旧, "新行": 新, "备份": 备份,
            "轴": 路, "主轴": 主路 if 主轴写 else "", "行数": len(轴行)}


# ---------------------------------------------------------------- 撤行（撤掉一条主体行，2026-11-23）
# 木木 2026-11-23 活儿：收拾孤儿行要一条正当入口——别拿手改正本。只撤**主体行**；
# 认行按 天 + 会话 + 起（到分钟；给了秒就按秒）三重认，认到两条就是认不准，绝不多删。
# 动手前先把那一行的原文抄进 缘由 交给 写正本 的改动账（跟 修用量 的留底一个路数：
# 撤掉的那一行必须找得回来）；其余走现有写正本链，别的行原样、顺序按同一把尺重铺。

def _撤主轴(路, 天, 旧):
    """把一行从汇总页 `## 天` 那一节里删掉（别的日子、别的行一个字节不碰）。

    返回 True = 删掉了；False = 汇总页没这一节／这一行本来就不在上面（不算错）。
    """
    try:
        行们 = _读文本(路).splitlines()
    except ValueError as e:
        raise 汇总页读不出(str(e)) from None
    if not 行们:
        return False
    sec = -1
    for k, row in enumerate(行们):
        if row.strip() == "## " + 天:
            sec = k
            break
    if sec < 0:
        return False
    end = len(行们)
    for k in range(sec + 1, len(行们)):
        if 行们[k].startswith("## "):
            end = k
            break
    去 = {k for k in range(sec + 1, end) if 行们[k].strip() == 旧.strip()}
    if not 去:
        return False
    _原子写(路, "\n".join(r for k, r in enumerate(行们) if k not in 去).rstrip("\n") + "\n")
    return True


def 撤行(天, 会话, 起, 轴根=None, 干跑=False, 缘由=""):
    """撤掉 `天` 那天正本里的一条**主体行**（收拾孤儿行用；旁行不走这条口）。

    `天` = 轴文件在哪一天；`会话` = 8 位会话号；`起` = "HH:MM" 或 "HH:MM:SS"
    （不要求日期）。认行是三重：同 `会话` + `起`（只给分钟就按那一分钟认，给了秒就按秒认）
    + **是主体行**。认到 0 条回码 40；同一分钟（或同一秒）认到不止一条、或者认到的是
    按天子类／虚行，一律回码 41——认不准就不动盘，绝不误删跨天回来的同分钟行。

    写：先拿那一行原文当 缘由 交给 写正本（进轴改动账，撤掉的行找得回来），再走现有
    写正本链（门房 → 四格 → 位置 → 数量 → 留底/原子写）；删掉那一行后按 `_重铺` 同一把尺
    重排其余行，旁行原样带回；写完回读、重算段数声明、清认段缓存、汇总页删同一行、刷视图。
    箱子不碰：撤行是减法，不往箱子塞新料。

    干跑=True 只回「会删哪一行」（`行` 就是那一行原文），不落盘、不回读、不动汇总页。

    返回跟 主体行 同一形状（`写了/码/理由/提示/模式/行/…`）。
    码：0 撤了（干跑时也回 0、另带 干跑=True）/ 7 回读对不上 / 18、19、21 各闸 /
        40 这一天里认不到这一条主体行 / 41 认到不止一条，或认到的是旁行（不是主体行）。
    参数错（天、起、会话、轴根）照老口径抛 ValueError；轴正本目录不在抛 FileNotFoundError。
    """
    天 = _天(天)
    会话 = _会话(会话)
    起 = _时分(起, "起")
    缘由 = _文本(缘由, "缘由") if 缘由 else ""
    根 = _轴根(轴根)
    路, 存在, 全部行, 债 = _读天轴全(天, 根)
    轴行 = [l for l in 全部行 if _是段行(l)]      # 只认主体
    旁行 = [l for l in 全部行 if _是旁行(l)]      # 原样带回，别被这一趟顺手丢掉
    起秒 = _秒(起)
    带秒 = len(起.split(":")) >= 3

    def _这一行(行):
        """这一行是不是「同会话 + 起对得上」；返回认法或 ""。"""
        m = RE_LINE.match(行 or "")
        if not m or m.group(3) != 会话 or _记号(行):
            return ""
        s = _秒(_行起(行) or m.group(1))
        if s < 0:
            return ""
        if 带秒:
            return "起（到秒）" if s == 起秒 else ""
        return "起（到分钟）" if s // 60 == 起秒 // 60 else ""

    命中 = [k for k, l in enumerate(轴行) if _这一行(l)]
    if not 命中:
        # 认到的若是旁行（子类/虚行）：也说清「旁行不走撤行」，别让人以为没有。
        旁中 = []
        for k, l in enumerate(旁行):
            信 = _旁行信息(l)
            if 信.get("会话") != 会话:
                continue
            _m = RE_子类.match(l) or RE_虚行.match(l)
            旁起 = _秒(_m.group("起")) if _m else -1
            if 旁起 < 0:
                continue
            if (带秒 and 旁起 == 起秒) or (not 带秒 and 旁起 // 60 == 起秒 // 60):
                旁中.append(k)
        if 旁中:
            return _报(False, 码=41,
                        理由="认到的是旁行、不是主体行（%s）：旁行（子类／虚行）不走撤行"
                             % "；".join(旁行[k] for k in 旁中),
                        提示="旁行不是段，要收拾它得走跨天行那条口（写子类／虚行会覆盖同段那一条），别拿撤行删",
                        模式="拒绝", 天=天, 起=起, 会话=会话,
                        行=旁行[旁中[0]], 行数=len(轴行), 轴=路)
        return _报(False, 码=40,
                    理由="这一天里认不到 %s 那一条主体行（会话 %s）：没有、或者早被撤了"
                         % (起, 会话),
                    提示="先读这一天的轴，照上面的起／会话认；旁行不是段，不在这条口的范围里",
                    模式="拒绝", 天=天, 起=起, 会话=会话, 行数=len(轴行), 轴=路)
    if len(命中) > 1:
        return _报(False, 码=41,
                    理由="「%s」这一%s里认到 %d 条主体行（会话 %s）：认不准删哪一条，一条都不删"
                         % (起, "秒" if 带秒 else "分钟", len(命中), 会话),
                    提示="给更准的起（到秒）再试；同一秒只能有一条主体行",
                    模式="拒绝", 天=天, 起=起, 会话=会话,
                    行=轴行[命中[0]], 行数=len(轴行), 轴=路)

    i = 命中[0]
    旧 = 轴行[i]
    段号 = _读号(旧)
    if 干跑:
        果 = _报(False, 码=0, 模式="干跑", 天=天, 起=起, 会话=会话, 段号=段号,
                  行=旧, 行数=len(轴行), 位置="干跑（没落盘）", 轴=路)
        果["干跑"] = True
        return 果

    # 撤掉这一行：其余行按同一把尺重铺，旁行原样带回。
    轴行 = [l for k, l in enumerate(轴行) if k != i]
    轴行 = _重铺(轴行, 天)
    文 = _拼天轴(天, 债, _并轴行(轴行, 旁行, 天))
    留痕 = "撤行；被撤原行：%s" % 旧 + (("；" + 缘由) if 缘由 else "")
    落 = {}
    房钩 = lambda 天_, 行们_: _门房看(天_, 会话, 起, _行止(旧) or "", "", 根)  # noqa: E731
    码, 话, 备份 = _写(路, 文, 落, 房钩, _四格发号, 缘由=留痕, 谁="二夏（撤行）")
    if 码:
        if 码 not in (REFUSE_SHELL, 4, REFUSE_PYRAMID, REFUSE_LABEL):
            raise OSError(话)
        提示 = {
            REFUSE_SHELL: "门房说这个壳进不来：先看门房给的理由（老壳 / 续段 / 牌子），别硬写",
            4: "四格说这一格过不了：重领证也过不了就先看位置回执，别硬写",
            REFUSE_PYRAMID: "位置门说这么删会让轴不成金字塔：先看门里说的行，别硬删",
            REFUSE_LABEL: "段号守卫拒：撤行不该动号，先看门里说了什么",
        }[码]
        return _报(False, 码=码, 理由=话, 提示=提示, 模式="拒绝",
                    天=天, 起=起, 会话=会话, 段号=段号,
                    行=旧, 行数=len(轴行), 位置="没撤", 轴=路,
                    回执=落.get("回执") or [], 备份=备份)

    # 写完回读：那一行不能再在盘上；旁行和剩下的行按真写成的算。
    _路2, _在2, 回读, _债2 = _读天轴全(天, 根)
    if any(l.strip() == 旧.strip() for l in 回读):
        return _报(False, 码=7,
                    理由="写完回读对不上：被撤的那一行还在天轴里",
                    提示="查盘：%s" % 路, 模式="拒绝",
                    天=天, 起=起, 会话=会话, 段号=段号,
                    行=旧, 行数=len(回读), 位置="没撤", 轴=路, 备份=备份)
    _记门房痕(天, 会话, 起, _行止(旧) or "", 根, 落.get("回执"), 段号)

    共用.轴册.写声明(天, 轴=路)
    共用.轴册.核声明(天, 轴=路)
    认段册.清缓存()

    主路, 主轴写, 主要说 = "", False, ""
    try:
        主路 = _主轴路(根)
        if _撤主轴(主路, 天, 旧):
            主轴写 = True
    except (OSError, 汇总页读不出) as e:
        主要说 = "汇总页没撤成（%s）；天轴已经落好" % e

    return _报(True, 码=0, 理由=主要说, 提示="", 模式="撤销",
                天=天, 起=起, 会话=会话, 段号=段号,
                行=旧, 行数=len(轴行), 位置="第 %d 行撤掉" % (i + 1),
                轴=路, 主轴=主路 if 主轴写 else "", 主轴写=主轴写, 备份=备份,
                回执=落.get("回执") or [], 视图=_刷视图(根))


# ---------------------------------------------------------------- 跨天行（按天子类 / 虚行）
# 木木 2026-11-23 20:21「跨天段与段表的底座」第四节定稿：一段跨几天时，主体行只在归属天；
# 别的天各写一条「按天子类」（写那一天那截的正文，起止是那天的真实一截），那天页还没切
# 就先写一条「虚行」占位。两种都**不是段**：发号、算段、算拍、重叠、检索一律跳过；
# 这一趟只把它们写进当天轴，并顺手铺汇总页、刷视图（跟 写一段 同一套刷新，不另开写路）。
_日零 = datetime.timedelta(days=1)


def _收时刻(值, 名):
    """起/止 -> (datetime(+08:00), 带没带日期)；认不出抛 ValueError。"""
    if isinstance(值, datetime.datetime):
        return (值 if 值.tzinfo else 值.replace(tzinfo=_TZ)), True
    if isinstance(值, datetime.date):
        return datetime.datetime(值.year, 值.month, 值.day, tzinfo=_TZ), True
    s = _文本(值, 名)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.datetime.strptime(s, fmt).replace(tzinfo=_TZ), True
        except ValueError:
            pass
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = datetime.datetime.strptime(s, fmt)
            return datetime.datetime(1970, 1, 1, t.hour, t.minute, t.second, tzinfo=_TZ), False
        except ValueError:
            pass
    raise ValueError("%s 得写成 2026-11-21 16:46:20（带日期）或 16:46:20（不带日期），你给的是 %r"
                     % (名, 值))


def _收跨起止(天, 起, 止):
    """起/止 -> (起刻, 止刻, 两头都带日期没有)；缺日期的一头按另一头/天补，倒置抛 ValueError。"""
    日 = datetime.datetime.strptime(天, "%Y-%m-%d").replace(tzinfo=_TZ)
    起刻, 起带日 = _收时刻(起, "起")
    止刻, 止带日 = _收时刻(止, "止")
    if 起带日 and not 止带日:
        止刻 = 止刻.replace(year=起刻.year, month=起刻.month, day=起刻.day)
        if 止刻 <= 起刻:
            止刻 += _日零
    elif 止带日 and not 起带日:
        起刻 = 起刻.replace(year=止刻.year, month=止刻.month, day=止刻.day)
        if 起刻 > 止刻:
            起刻 -= _日零
    elif not 起带日 and not 止带日:
        起刻 = 起刻.replace(year=日.year, month=日.month, day=日.day)
        止刻 = 止刻.replace(year=日.year, month=日.month, day=日.day)
        if 止刻 <= 起刻:
            止刻 += _日零
    if 止刻 <= 起刻:
        raise ValueError("止 %s 不在起 %s 之后：跨天这一截算不准，别瞎写" % (止, 起))
    return 起刻, 止刻, bool(起带日 and 止带日)


def 跨天行(天, 会话, 起, 止, 主体天="", 主体号="", 第几天=0, 共几天=0,
           做了什么="", 聊了什么="", 停在哪="", 虚=False, 轴根=None):
    """往 `天` 这一天的轴写/更新一条「按天子类」或「虚行」（跨天段的旁注）。

    参数顺序照木木 2026-11-23 定的（`轴根` 是最后多出来的一个可选口，只给测试/试跑换根；
    正经来路不给，走生产正本）：
      · 天        要写哪一天的轴（"YYYY-MM-DD"）
      · 会话      8 位会话号
      · 起/止     这一段**整段**的真实起止（datetime，或 "2026-11-21 16:46:20" 这种带日期写法；
                  只写钟点时按 天 拼那一截）
      · 主体天    这一段归哪一天（主体行在哪个天）；空 ＝ 按 起止 用 段表._归天 现算
      · 主体号    主体行的字母号；还没发号就留空（子类写成 `子1`，不发新号、不占号序）
      · 第几天 / 共几天  主体段里这是第几天／一共几天；起止带日期时按起止现算
      · 做了什么 / 聊了什么 / 停在哪  那一天那截的正文（跟主体行同一套栏名）
      · 虚=True   写「虚行」占位（页还没切）；False 写「按天子类」

    起止按那一天截：起 ＝ max(段起, 那天零点)，止 ＝ min(段止, 次日零点)；虚行写整天的
    00:00:00–23:59:59。算不准（段不经过这天、止不在起之后、看不出归哪天）一律抛 ValueError，
    不瞎写。幂等：同一天同会话同一段已有旁行就改写，不追加第二条；写子类时把同段那条
    虚行换掉；虚行不盖已有的子类（那一段料已经齐了）。落盘走 写轴 现有的 _写（留底/原子写/
    门房/写正本）＋汇总页＋视图；旁行不是段，门房/位置/数量守卫见着跳过。

    返回 {"码": 0/非0, "理由": "", "行": 写成的旁行, "天", "会话", "轴", "主轴", "备份",
          "视图", "子类": bool, "虚": bool, "段号", "第几天", "共几天"}；
    参数错 / 算不准抛 ValueError，写盘错照 写一段 老口径抛 OSError。
    """
    天 = _天(天)
    会话 = _会话(会话)
    虚 = bool(虚)
    起刻, 止刻, 带日 = _收跨起止(天, 起, 止)
    起日 = 起刻.date()
    止日 = (止刻 - datetime.timedelta(seconds=1)).date()
    共算 = (止日 - 起日).days + 1
    日序 = datetime.datetime.strptime(天, "%Y-%m-%d").date()
    第算 = (日序 - 起日).days + 1
    if not (1 <= 第算 <= 共算):
        raise ValueError("「%s」不在这段（%s → %s）里：截不出这一天的起止，先核起止"
                         % (天, 起日, 止日))
    主体天 = _天(主体天) if str(主体天 or "").strip() else ""
    if not 主体天 and 带日:
        try:
            from 共用.册 import 段表 as _段表册
            主体天 = _段表册._归天(int(起刻.timestamp() * 1000), int(止刻.timestamp() * 1000))
        except Exception:  # noqa: BLE001 —— 算不出就下面报，不猜
            主体天 = ""
    if not 主体天:
        raise ValueError("主体天 没给、也算不出来：子类／虚行必须写清正行（主体）在哪个天")
    主体号 = _段号(主体号)
    try:
        第几天, 共几天 = int(第几天 or 0), int(共几天 or 0)
    except (TypeError, ValueError):
        raise ValueError("第几天／共几天 得是整数") from None
    if 带日:
        第, 共 = 第算, 共算
    else:
        第 = 第几天 or 1
        共 = 共几天 or 第
    if 第 < 1 or 共 < 第:
        raise ValueError("第几天／共几天 不对（第 %d 天／共 %d 天）" % (第, 共))
    日零 = datetime.datetime(日序.year, 日序.month, 日序.day, tzinfo=_TZ)
    if 虚:
        截起, 截止 = 日零, 日零 + _日零 - datetime.timedelta(seconds=1)
    else:
        截起, 截止 = max(起刻, 日零), min(止刻, 日零 + _日零)
        if 截起 >= 截止:
            raise ValueError("这一段不经过「%s」：截不出那一天的起止" % 天)
    起字 = 截起.strftime("%Y-%m-%d %H:%M:%S")
    止字 = 截止.strftime("%Y-%m-%d %H:%M:%S")
    栏们 = []
    for 名, 值 in ((FIELD_DID, 做了什么), (FIELD_CHAT, 聊了什么), (FIELD_STOP, 停在哪)):
        v = _clean("" if 值 is None else str(值))
        if v:
            栏们.append(名 + "：" + v)
    尾 = "｜".join(栏们)
    if 虚:
        新行 = "- 虚 %s-%s [%s]（虚行，正行在 %s；页还没切）" % (起字, 止字, 会话, 主体天)
    else:
        号 = (主体号 or "子") + str(第)
        新行 = "- %s %s-%s [%s]（子类，主体在 %s）%s" % (号, 起字, 止字, 会话, 主体天, 尾)
    新信 = _旁行信息(新行)
    if not 新信:
        raise ValueError("拼出来的跨天行认不出（这是程序自己的毛病）：%s" % 新行)

    根 = _轴根(轴根)
    路, 存在, 全部行, 债 = _读天轴全(天, 根)
    轴行 = [l for l in 全部行 if _是段行(l)]      # 旁行不参与认行/发号/重叠
    旁行 = [l for l in 全部行 if _是旁行(l)]
    旧旁 = None
    for _l in 旁行:
        _信 = _旁行信息(_l)
        if not _同旁段(_信, 新信):
            continue
        if 虚 and _信.get("类") == "子类":
            # 虚行不许盖真子类：同段料已经齐了，这一趟等于白写，旧行一个字不动。
            return {"码": 0, "理由": "同段已有子类（%s），虚行没写、也没动它" % _l,
                    "行": _l, "天": 天, "会话": 会话, "轴": 路, "子类": False, "虚": True,
                    "段号": "", "第几天": 第, "共几天": 共,
                    "主轴": "", "备份": "", "视图": ""}
        旧旁 = _l
        break
    if 旧旁 is not None:
        旁行 = [新行 if l == 旧旁 else l for l in 旁行]
    else:
        旁行 = 旁行 + [新行]
    文 = _拼天轴(天, 债, _并轴行(轴行, 旁行, 天))
    落 = {}
    房钩 = lambda 天_, 行们_: (True, "旁行（子类/虚行）不是段：门房不判")  # noqa: E731
    码, 话, 备份 = _写(路, 文, 落, 房钩, _四格发号, 谁="二夏（跨天行）")
    if 码:
        if 码 not in (REFUSE_SHELL, 4, REFUSE_PYRAMID, REFUSE_LABEL):
            raise OSError(话)
        return {"码": 码, "理由": 话, "行": "", "天": 天, "会话": 会话, "轴": 路,
                "子类": not 虚, "虚": 虚, "段号": "", "第几天": 第, "共几天": 共,
                "主轴": "", "备份": 备份, "回执": 落.get("回执") or [], "视图": ""}
    # 回读为准（木木 10:47）：正本里找不到刚落的这一行，不许报写完。
    _路2, _在2, 回读, _债2 = _读天轴全(天, 根)
    if not any(l.strip() == 新行.strip() for l in 回读):
        return {"码": 7, "理由": "写完回读对不上：天轴里找不到刚落的这一行",
                "行": 新行, "天": 天, "会话": 会话, "轴": 路, "子类": not 虚, "虚": 虚,
                "段号": "", "第几天": 第, "共几天": 共,
                "主轴": "", "备份": 备份, "视图": ""}
    主路, 主轴写 = "", False
    try:
        主路 = _主轴路(根)
        _铺主轴(主路, 天, 新行, 起字, 会话, "", 旁键=新信)
        主轴写 = True
    except (OSError, 汇总页读不出) as e:  # noqa: BLE001 —— 汇总页是派生件，没改成只留话
        主路 = "主轴没改成（%s）" % e
    return {"码": 0, "理由": "", "行": 新行, "天": 天, "会话": 会话,
            "轴": 路, "主轴": 主路 if 主轴写 else "", "备份": 备份, "视图": _刷视图(根),
            "子类": not 虚, "虚": 虚,
            "段号": "" if 虚 else (主体号 or "子") + str(第),
            "第几天": 第, "共几天": 共}


# ---------------------------------------------------------------- 跨天段的主体行（正式入口，2026-11-23）
# 木木 2026-11-23 活儿：一整段跨几天时，**主体行只在归属天**，起止两端都写全日期：
#   - N 2026-11-21 16:46:20-2026-11-23 04:19:23 [aef2fa70] 做了什么：…｜聊了什么：…
# 别的天那几条「按天子类／虚行」由 跨天行() 写（那些不是段）。这一条以前没有正经入口：
# 写一段 的新路只收「天 + 段号」、段表那对止还是**刀口**（不是真末），写出来又不带日期；
# 旧路只收 HH:MM[:SS] 钟点。于是跨天段的主体行只能靠手改。这一条补上：
# 先拿 天 + 起 去段表认段（认到了再逐格对：起／真末／归属天／壳），对上了才走现有写正本链
# （门房 → 四格 → 位置 → 数量，一字不改），同一键已有行就覆盖，不追加第二条。

def _毫秒到秒(值):
    """段表那一格毫秒 → 整秒；给不出（None／问题行）回 None。"""
    try:
        return int(值) // 1000
    except (TypeError, ValueError):
        return None


def _秒到整字(秒):
    """epoch 秒 → "YYYY-MM-DD HH:MM:SS"（人话用）；给不出回 "?"。"""
    try:
        return datetime.datetime.fromtimestamp(int(秒), _TZ).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return "?"


def _段表认起(天, 起刻):
    """拿「归属天 + 带日期的起」去段表认这一段 → (候选行们, 段表没读通的一句话)。

    两路都认（2026-11-23「跨天段与段表的底座」）：
      · `段表.表(天)`——新口径把**跨过这天**的段也列出来，行带 `归属天`；跨天段的页落在
        归属天目录里，这是主路；
      · `段表.认起们(起日, 起钟)`——按段表里那一对绝对日期找，兜住 表(天) 列不全的形状。
    只读；两路都没跑通也只回 (空表, 话)，绝不抛——写轴不许被段表带崩。
    """
    行们, 话 = [], ""
    try:
        行们 += [dict(r) for r in (共用.段表.表(天=天) or [])]
    except Exception as e:  # noqa: BLE001 —— 段表读不出来只算「认不到」，由回执里说
        话 = "段表读不出来：%s" % e
    try:
        行们 += [dict(r) for r in (共用.段表.认起们(
            起刻.strftime("%Y-%m-%d"), 起刻.strftime("%H:%M")) or [])]
    except Exception:  # noqa: BLE001 —— 第二路是兜底，它坏不影响第一路
        pass
    # 表() 与 认起们() 可能把同一段列两遍：按 (起, 壳, 目录) 去重。
    见, 独 = set(), []
    for r in 行们:
        键 = (r.get("起"), str(r.get("壳") or "").strip().lower()[:8], str(r.get("目录") or ""))
        if 键 in 见:
            continue
        见.add(键)
        独.append(r)
    return 独, 话


def _行止全(行):
    """一行轴止的原文：带日期就带日期（`2026-12-03 04:19:23`），老行只有钟点就给钟点。"""
    m = RE_LINE.match(行 or "")
    if not m:
        return ""
    止钟 = m.group(2)
    if 止钟 in ("", "??"):
        return 止钟
    q = _RE_抄头.match(行[:m.start(3) - 1]) if m.start(3) > 0 else None
    if q and q.group(4):
        return q.group(4).strip() + " " + 止钟
    return 止钟


def 主体行(天, 起, 止, 会话, 段号="", 摘要=None, 用量="", 缘由="", 轴根=None, 主轴=True,
           cwd=None, 干跑=False):
    """把一整段（尤其跨天段）的**主体行**写进它归属天的轴正本（先认段表，再写）。

    `天` = **归属天**（轴文件落在哪一天）；`起`／`止` 必须是带日期的完整写法
    `YYYY-MM-DD HH:MM:SS`（或到分钟），`止` 用段表的**真末**，不是下一刀的刀口——
    跨天段的主体行两端都带日期（`- N 2026-11-21 16:46:20-2026-11-23 04:19:23 [sid] …`）。

    先校验再写（木木 2026-11-23 定）：拿 天 + 起 去段表认这一段——
      · `段表.表(天)` 的新口径会把跨过这天的段一并列出来（带 `归属天`）；
      · `段表.认起们(起日, 起钟)` 那一路也认（按段表里那一对绝对日期）。
    认到了再逐格对（到秒）：`起 == 段表起`、`止 == 真末`（段表没有真末就退它的 `止`）、
    `天 == 归属天`、`会话 == 段表壳`。对不上 / 认不到 / 同一秒认出不止一段，一律
    「写了=False + 码」，不抛、一个字节不写；段表认不到就回码 30，绝不自己编一段。

    写的时候不另开写路：拼行照跨天主体行那一版（两端带日期），落盘走现有
    `_写`（门房 → 四格 → 位置 → 数量 → 留底／原子写）＋箱子闸＋回读＋段数声明＋归页＋
    汇总页＋刷视图，跟 写一段 同一条链。号仍照「页是主人」：给的段号先按现有校验用，
    没有就问页，页上也没有才由轴发。

    幂等：同一天同一起点同一会话已经有一行（主体行，或同键的按天子类／虚行）→ 就地覆盖
    /更新那一行，不追加第二条；别的天的文件一个字不碰。旁行（子类／虚行）不算段，
    重铺时按 `_并轴行` 原样带回（同一起点主体在前、旁行在后）。

    干跑=True 只算到「这一行该长什么样」就回（回执里带 `行`），不落箱、不写盘、不回读；
    口径跟 写一段 的 干跑 一致。

    返回跟 写一段 同一形状（`写了/码/理由/提示/模式/行/…`），另带 `干跑` 一格（干跑时 True）。
    码：0 写成了 / 13 字数超限 / 14 空桩 / 18 段号守卫 / 19 位置守卫 / 20 箱子 /
        21 门房 / 30 段表认不到这一段 / 31 跟段表对不上 / 32 同一秒认出不止一段。
    参数错（天、起止形状／不带日期、会话、段号、摘要、轴根）照老口径抛 ValueError；
    轴正本目录不在抛 FileNotFoundError。
    """
    天 = _天(天)
    起刻, 起带日 = _收时刻(起, "起")
    止刻, 止带日 = _收时刻(止, "止")
    if not (起带日 and 止带日):
        raise ValueError(
            "主体行 的 起、止 都要带日期（像 2026-11-21 16:46:20）：跨天段靠日期分哪一天，"
            "只给钟点分不出来；你给的是 起 %r、止 %r" % (起, 止))
    if 止刻 <= 起刻:
        raise ValueError("止 %s 不在起 %s 之后：跨天这一截算不准，别瞎写" % (止, 起))
    会话 = _会话(会话)
    段号 = _段号(段号)
    栏 = _摘要(摘要)
    用量, 用量废 = _用量(用量)
    缘由 = "" if 缘由 is None else _文本(缘由, "缘由")
    起字 = 起刻.strftime("%Y-%m-%d %H:%M:%S")
    止字 = 止刻.strftime("%Y-%m-%d %H:%M:%S")
    起钟 = 起刻.strftime("%H:%M:%S")     # 门房/四格/认行/铺主轴那几处仍按钟点（跟写一段一个口径）
    止钟 = 止刻.strftime("%H:%M:%S")
    起秒, 止秒 = int(起刻.timestamp()), int(止刻.timestamp())

    # 一、先拿段表认这一段；认不到 / 认不准一律停手，段表不认的段不许自己编。
    候选们, 读话 = _段表认起(天, 起刻)
    同一秒 = [r for r in 候选们 if _毫秒到秒(r.get("起")) == 起秒]
    if not 同一秒:
        return _报(False, 码=30,
                    理由="段表里认不到这一行（天 %s，起 %s，会话 %s）%s：段表不认的段不写，"
                         "别自己编一段" % (天, 起字, 会话, ("；" + 读话) if 读话 else ""),
                    提示="先看 段表 表(%s) 里有哪些段、起止是哪一刻；跨天段的起是绝对起点"
                         "（带日期），止用段表的真末，不是下一刀的刀口" % 天,
                    模式="拒绝", 天=天, 起=起字, 止=止字, 会话=会话, 段号=段号)
    if len(同一秒) > 1:
        return _报(False, 码=32,
                    理由="段表里「%s」这一秒认出 %d 段（会话 %s）：认不准是哪一段，不瞎写"
                         % (起字, len(同一秒), 会话),
                    提示="先核页／段表：同一秒落了两个段，认清楚是哪一段再来",
                    模式="拒绝", 天=天, 起=起字, 止=止字, 会话=会话, 段号=段号)
    段 = 同一秒[0]
    段起秒 = _毫秒到秒(段.get("起"))
    真末秒 = _毫秒到秒(段.get("真末"))
    if not 真末秒:
        # 没有真末（None）或真末是 0（段表说「没动过」）都退到它的 止。
        真末秒 = _毫秒到秒(段.get("止"))
    归属天 = str(段.get("归属天") or "")
    段壳 = str(段.get("壳") or "").strip().lower()[:8]
    差 = []
    if 段起秒 != 起秒:
        差.append("起 %s（段表是 %s）" % (起字, _秒到整字(段起秒)))
    if 真末秒 is None:
        差.append("止 %s（段表这一行没有真末、也没有止）" % 止字)
    elif 真末秒 != 止秒:
        差.append("止 %s（段表真末是 %s；刀口不是真末）" % (止字, _秒到整字(真末秒)))
    if 归属天 != 天:
        差.append("天 %s（段表说这一段归 %s）" % (天, 归属天 or "?"))
    if 段壳 != 会话:
        差.append("会话 %s（段表这一段是 %s）" % (会话, 段壳 or "?"))
    if 差:
        return _报(False, 码=31,
                    理由="跟段表对不上：%s" % "；".join(差),
                    提示="照段表改：起用段表那一段的绝对起、止用真末（不是刀口）、天写归属天、"
                         "会话写段表的壳；改准了再写",
                    模式="拒绝", 天=天, 起=起字, 止=止字, 会话=会话, 段号=段号)

    根 = _轴根(轴根)
    路, 存在, 全部行, 债 = _读天轴全(天, 根)
    轴行 = [l for l in 全部行 if _是段行(l)]      # 旁行不参与认行/发号/四格
    旁行 = [l for l in 全部行 if _是旁行(l)]      # 重铺时原样带回（跨天段的子类/虚行）

    mode, 码, 理由, 提示 = _四格(轴行, 会话, 起钟)
    if 用量废:
        提示 = (提示 + "；" if 提示 else "") + (
            "用量「%s」认不出数字（只认 190000 / ~190000 / 190000 tokens / 165k 这类写法），按没给处理"
            % 用量废)

    # 号：给的段号先按现有校验用；同一天同一会话里同号多行就认不了，退回按起点认。
    显号 = 段号
    if 显号:
        同号 = []
        for _k, _l in enumerate(轴行):
            _m = RE_LINE.match(_l)
            if _m and _m.group(3) == 会话 and _读号(_l) == 显号:
                同号.append(_k)
        if len([_k for _k in 同号 if not _记号(轴行[_k])]) > 1:
            显号 = ""
    i, 怎么 = _找行(轴行, 起钟, 会话, 显号)

    # 2026-12-09（跟 写一段 同一刀，哈基米判结构）：号认到的行起点不是这一段的，就当没号、按起点重认。
    # `_找行` 认号不看起点；号是别人那行的（草稿抄上一段抄重了），再往下就是改写别人那段、撞箱子闸。
    if 显号 and i >= 0 and 怎么 == "段号" and not _同键(轴行[i], 起钟, 会话):
        # 同 写一段 那一刀：差得少是同一段写偏了（改写），差过 15 分钟才是别人那行（丢号）。
        if abs(_秒(_行起(轴行[i])) - _秒(起钟)) > 900:
            显号 = ""
            i, 怎么 = _找行(轴行, 起钟, 会话, "")
    elif 显号 and i < 0:
        for _l in 轴行:
            _m = RE_LINE.match(_l)
            if _m and _m.group(3) == 会话 and _读号(_l) == 显号:
                显号 = ""
                break

    if mode == "refuse":
        if i >= 0:
            mode, 码, 理由, 提示 = "改写", 0, "", ""
        else:
            return _报(False, 码=码, 理由=理由, 提示=提示, 模式="拒绝",
                        天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                        行数=len(轴行), 轴=路)

    if not 显号 and i >= 0:
        显号 = _读号(轴行[i])

    # 页是号的主人：这一段页上已经有号就抄它（问页用带日期的起，_起秒化 认日期）。
    页中, 页重 = {}, set()
    页查起 = (_行起(轴行[i]) or 起字) if i >= 0 else 起字
    页中 = _页在(天, 页查起, 会话, 重键=页重)
    if 页重:
        提示 = ((提示 + "；" if 提示 else "")
                + "这一秒落了两个页、页号认不出（不猜），照轴发")
    if not 显号:
        页号 = _页号(页中)
        if 页号:
            显号 = 页号
            提示 = ((提示 + "；" if 提示 else "")
                    + "段号 %s 是页上认的（页是号的主人，轴上这一行只是抄本）" % 页号)
    if not 显号:
        显号 = _发号(轴行, 天, 会话, 起字)

    行 = _拼行(起字, 止字, 会话, 显号, 栏, 用量, 缘由)

    字 = len(栏.get(FIELD_CHAT) or "")
    if 字 > CHAT_MAX:
        return _报(False, 码=13,
                    理由="「聊了什么」%d 字，超过上限 %d 字" % (字, CHAT_MAX),
                    提示="把这栏压到 %d 字以内再落；细节进 记忆\\现场.md" % CHAT_MAX,
                    模式="拒绝", 天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                    行数=len(轴行), 轴=路, 超了=字)
    if not (栏.get(FIELD_DID) or 栏.get(FIELD_CHAT) or 栏.get(FIELD_STOP)):
        return _报(False, 码=14,
                    理由="这一行只有时间、没有三栏正文（空桩），不算写完了",
                    提示="先把「做了什么 / 聊了什么 / 停在哪」写进摘要，再落",
                    模式="拒绝", 天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                    行数=len(轴行), 轴=路)

    # 幂等：同键（天 + 起点秒 + 会话）那一行，主体行就原地覆盖；同键若是旁行，
    # 把那条旁行换成主体行（这一条入口就是来把跨天主体行写正，不许并出第二行）。
    位置 = "追加"
    if i >= 0:
        旧 = 轴行[i]
        if _正文(旧) == _正文(行) and _行止全(旧) == 止字:
            # 同一行一字没变：连止和用量都不动，正本一个字节不写。
            return _报(True, 码=0, 模式="冻结",
                        天=天, 起=起字, 止=止字, 会话=会话, 段号=_读号(旧) or 显号,
                        行=旧, 行数=len(轴行), 位置="旧行（第 %d 行）" % (i + 1),
                        轴=路, 主轴="", 主轴写=False, 备份="", 视图=_刷视图(根))
        轴行[i] = 行
        位置 = "改写第 %d 行" % (i + 1)
        mode = "改写"
    else:
        旁中 = -1
        起日字 = 起刻.strftime("%Y-%m-%d")
        for _k, _l in enumerate(旁行):
            信 = _旁行信息(_l)
            if (信.get("会话") == 会话 and 信.get("起日") == 起日字
                    and 信.get("起") == 起钟):
                旁中 = _k
                break
        if 旁中 >= 0:
            旁行 = [l for _k, l in enumerate(旁行) if _k != 旁中]
            轴行.append(行)
            位置 = "改写（同键旁行换主体）"
            mode = "改写"
        else:
            轴行.append(行)

    轴行 = _重铺(轴行, 天)

    if 干跑:
        果 = _报(False, 码=0, 模式="干跑", 天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                  行=行, 行数=len(轴行), 位置="干跑（没落盘）", 轴=路)
        果["干跑"] = True
        return 果

    箱码, 箱话 = _落箱这一行(天, 行, cwd, 根)
    if 箱话:
        提示 = (提示 + "；" if 提示 else "") + 箱话
    if 箱码:
        return _报(False, 码=箱码, 理由=箱话,
                    提示="打开箱子看两边（箱里那份 / 这次要写的），定哪份对：清箱重放，或者照箱里那份写；判不准就别硬写",
                    模式="拒绝", 天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                    行=行, 行数=len(轴行), 位置=位置, 轴=路)

    文 = _拼天轴(天, 债, _并轴行(轴行, 旁行, 天))
    落 = {}
    房钩 = lambda 天_, 行们_: _门房看(天_, 会话, 起钟, 止钟, 用量, 根)  # noqa: E731
    码, 话, 备份 = _写(路, 文, 落, 房钩, _四格发号, 谁="二夏（主体行）",
                      本段={"起毫": int(起刻.timestamp() * 1000), "会话": 会话})
    if 码:
        if 码 not in (REFUSE_SHELL, 4, REFUSE_PYRAMID, REFUSE_LABEL):
            raise OSError(话)
        提示 = {
            REFUSE_SHELL: "门房说这个壳进不来：先看门房给的理由（老壳 / 续段 / 牌子），别硬写",
            4: "四格说这一格过不了：重领证也过不了就先看位置回执，别硬写",
            REFUSE_PYRAMID: "这一行会让上一层压住下一层 / 插进上一行：按门里说的行重写起点/止点再落",
            REFUSE_LABEL: "段号只由 写正本 发（接着当天最大号往后发）；段表只读，不许自己造号",
        }[码]
        return _报(False, 码=码, 理由=话, 提示=提示, 模式="拒绝",
                    天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                    行=行, 行数=len(轴行), 位置=位置, 轴=路,
                    回执=落.get("回执") or [])
    # 位置门可能换号 / 收止：回读、返回、主轴都按盘上真写成的那一版。
    for _门行 in (落.get("行们") or 轴行):
        if _同键(_门行, 起钟, 会话):
            行 = _门行
            显号 = _读号(行) or 显号
            止字 = _行止全(行) or 止字
            break
    _记门房痕(天, 会话, 起钟, 止钟, 根, 落.get("回执"), 显号)

    主路, 主轴写, 主要说 = "", False, ""
    if 主轴:
        if 主轴 is True or 主轴 is None:
            主路 = _主轴路(根)
        else:
            主路 = os.path.abspath(os.path.expanduser(_文本(主轴, "主轴")))
        try:
            _铺主轴(主路, 天, 行, 起钟, 会话, 显号)
            主轴写 = True
        except (OSError, 汇总页读不出) as e:
            主要说 = "主轴没写成（%s）；天轴已经落好" % e

    _路2, _在2, 回读, _债2 = _读天轴(天, 根)
    if not any(l.strip() == 行.strip() for l in 回读):
        return _报(False, 码=7,
                    理由="写完回读对不上：天轴里找不到刚落的这一行",
                    提示="查盘：%s" % 路, 模式="拒绝",
                    天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                    行=行, 行数=len(回读), 位置=位置, 轴=路,
                    备份=备份, 视图="")

    共用.轴册.写声明(天, 轴=路)
    共用.轴册.核声明(天, 轴=路)
    认段册.清缓存()

    try:
        归话 = _归页(天, 会话, 页中, 显号)
    except Exception as e:  # noqa: BLE001 —— 归页是旁路，它出事不许带崩已经落好的正本
        归话 = "号 %s 没写回页头（%s）：页上还空着，等改号那一步补" % (显号, e)
    if 归话:
        提示 = (提示 + "；" if 提示 else "") + 归话

    return _报(True, 码=0, 理由=主要说, 提示=提示,
                模式={"new": "新", "append": "追加", "backfill": "补轴"}.get(mode, mode),
                天=天, 起=起字, 止=止字, 会话=会话, 段号=显号,
                行=行, 行数=len(轴行), 位置=位置,
                轴=路, 主轴=主路, 主轴写=主轴写, 备份=备份,
                回执=落.get("回执") or [], 视图=_刷视图(根))


# ---------------------------------------------------------------- 抄页起止（页后回填）
# 2026-11-20 第二件：页永远后于轴（压缩发生 → 轴行先写 → 刀落 → 页才切出来），所以轴行
# 闭合那一刻只能写钟末拍，写不到页头的真末。等页切出来，回头把那一行的起止抄成页头的
# 起（刀口）与止（真末）；号、壳、正文一个字不动——号仍由轴发，这一趟不动号的来源。
_页容忍 = None


def _时刻字(秒):
    """epoch 秒 → "HH:MM:SS"（+08:00 的钟点）；拿不到给 ""。"""
    try:
        return datetime.datetime.fromtimestamp(int(秒), _TZ).strftime("%H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


def _页容差():
    """页起对段起的容忍秒数：跟 段表.页近似容忍 同一把尺（拿不到才退回 300，不另立尺子）。

    尺子本体在 轴页.取容差 那一处（2026-11-21 轴页耦合：写轴和轴页各写一个数就是漂的起点），
    这里只把它的数缓存下来，不另算。
    """
    global _页容忍
    if _页容忍 is None:
        try:
            _页容忍 = int(轴页册.取容差())
        except Exception:  # noqa: BLE001 —— 尺子读不到就退回同一个数，不猜别的
            _页容忍 = 300
    return _页容忍


def _找页(天, 起秒, 会话, 根=None, 重键=None):
    """页那一半：拿 (天, 会话前8, 起秒±容差) 在页索引里认这一段的页 → (dict|None, 话)。

    有页 → {"起","止"(HH:MM:SS),"起刻","止刻","起秒","止秒","目录","差"}；认不到回 (None, 话)。
    同秒双页（页索引把那一秒撤掉的那几秒）不猜；±容差里同壳不止一张也不猜——两种都留话。
    键是页的起秒（页的起就是刀口，跟段表段起同一秒），不拿段名/分钟去对。
    `根`=None 走生产 记忆 目录（`页根` 那个桩测口）；`重键` 由调用方给 set，收「被撤出索引的秒」。
    """
    起秒 = int(起秒)
    try:
        from 共用.册 import 页 as 页册
        索引 = 页册.号们(天, 页根=根, 重键=重键)
    except Exception as e:  # noqa: BLE001 —— 页读不到就是没有这一页，但要留话
        return None, "读不到 %s 的页（%s）" % (天, e)
    if 重键 and 起秒 in 重键:
        return None, "这一秒落了两张页（同秒双页，页索引里没有这一键），不猜"
    中 = 索引.get(起秒)
    差 = None
    if 中 is None or str(中.get("会话") or "")[:8] != str(会话 or "")[:8]:
        容差 = _页容差()
        近 = []
        for 键, 果 in 索引.items():
            try:
                差_ = int(键) - 起秒
            except (TypeError, ValueError):
                continue
            if abs(差_) > 容差 or str(果.get("会话") or "")[:8] != str(会话 or "")[:8]:
                continue
            近.append((abs(差_), 差_, 果))
        近.sort(key=lambda x: x[0])
        if len(近) > 1:
            return None, ("±%d 秒里有 %d 张同壳的页（%s），不猜"
                          % (容差, len(近), "、".join("%+d" % t[1] for t in 近[:4])))
        if not 近:
            return None, "这一天没有 %s 这一段的页（会话 %s）" % (起秒, 会话)
        差, 中 = 近[0][1], 近[0][2]
    起刻, 止刻 = 中.get("起"), 中.get("止")
    if 起刻 is None or 止刻 is None:
        return None, "页头上起止不全（%s）" % (中.get("目录") or "没名字的页")
    return {"起": 起刻.strftime("%H:%M:%S"), "止": 止刻.strftime("%H:%M:%S"),
            "起刻": 起刻, "止刻": 止刻,
            "起秒": 中.get("起秒"), "止秒": 中.get("止秒"),
            "目录": 中.get("目录") or "", "差": 差}, ""


def _容差页(页索引, 起秒, 会话):
    """页索引里「这一秒 ±页容差、同壳」唯一的那一张 → (页 dict|None, 差秒|None)。

    只给提示（页头号、页止）用：抄页起止 的抄写仍走 框／页 那一份（2026-12-09 21:05 G 定）。
    同秒命中同壳就用它；±容差里同壳不止一张 → 不猜，回 None（跟 _找页 同一条）。
    """
    中 = 页索引.get(起秒)
    if 中 is not None and str(中.get("会话") or "")[:8] == str(会话 or "")[:8]:
        return 中, 0
    容差 = _页容差()
    近 = []
    for 键, 果 in 页索引.items():
        try:
            差 = int(键) - int(起秒)
        except (TypeError, ValueError):
            continue
        if abs(差) > 容差 or str(果.get("会话") or "")[:8] != str(会话 or "")[:8]:
            continue
        近.append((abs(差), 差, 果))
    近.sort(key=lambda x: x[0])
    if len(近) != 1:
        return None, None
    return 近[0][2], 近[0][1]


def _按号认(轴行, 会话, 号):
    """按段号认行 → (下标, 因)；因非空＝这一档没成并说清卡在哪，空串＝这一档没命中。

    同一条判法两处要用（页头号、调用方段号），各抄一份就是下一次「号认对、行认错」的起点。
    """
    同号, 正文 = [], []
    for i, l in enumerate(轴行):
        m = RE_LINE.match(l)
        if not m or m.group(3) != 会话 or _读号(l) != 号:
            continue
        同号.append(i)
        if not _记号(l):
            正文.append(i)
    if len(正文) == 1:
        return 正文[0], ""
    if len(正文) > 1:
        return -1, "号 %s 在同一天命中 %d 行正文，不猜" % (号, len(正文))
    if 同号:
        return -1, "号 %s 只命中 AXIS-MISSING 记号行，不抄" % 号
    return -1, ""


def _认抄行(轴行, 起秒, 会话, 段号="", 页头号="", 止秒=None, 天=None):
    """认这一段在轴正本里的那一行 → (下标, 旧行, 认法) 或 (-1, "", 为什么)。

    判序（2026-11-29 木木定「认行只认号」）：
      零、页头号——页是号的主人，页头上那个号非空就拿它当号认（07:00 那种「轴取错起点、
          起秒对不上」的活口：号还对得上，先靠号认回那一行）；
      一、段号（同会话 + 同号，正文行优先于 AXIS-MISSING 记号）；
      二、起秒精确——同键唯一一行正文，硬对齐，不是容差；
      三、±页容差 只用来**挑候选**（同壳、非 AXIS-MISSING 记号里差最小的一行），认不认
          交给 轴页.判配对 拿两边起止验几何：绿／黄才认（黄在认法里写明为什么），红／判不了
          回 (-1, "", "差异：<判配对 的原话>")，不认。全系统只剩一把时间尺子，而且它只当
          核对、不当身份（木木 2026-11-29：拿时间键猜身份是错的）。

    2026-11-29 修掉一个真 bug：这一档原来拿「当天第几秒」去比 epoch 秒，永远差着几万倍，
    所以无号时 ±300 一直走不到——11-29 那张攻击卷记的「没段号没页头号时 ±300 不生效」
    就是它。现在两边都折成当日起秒再比，容差这一档才真的活着。

    止秒 拿不到（None）时退回老口径（容差里唯一一行才认），但认法/理由里必须写明
    「几何没验（缺止）」——不许默默按老路子认下来。天 不给就从 起秒 推（页起那天就是
    轴行所在那份轴的天）。

    页头号是软提示（2026-11-21 复审）：它认失败不许把整趟判死，退回调用方的段号再走一遍；
    都没成，才落回起秒/容差判序。段号命中多行/只命中记号行时仍当场判死，不拿时间键猜身份。
    """
    起字 = datetime.datetime.fromtimestamp(int(起秒), _TZ).strftime("%H:%M:%S")
    起日秒 = _秒(起字)
    页头因 = ""
    if 页头号:
        i, 因 = _按号认(轴行, 会话, 页头号)
        if i >= 0:
            return i, 轴行[i], "页头号"
        页头因 = 因
        # 页头号是软提示：认失败就退回调用方的段号再试一遍（复审第 5 条）
        if 段号 and 段号 != 页头号:
            i, 因2 = _按号认(轴行, 会话, 段号)
            if i >= 0:
                return i, 轴行[i], "段号（页头号不灵，退回段号）"
            if 因2:
                return -1, "", 因2
        # 页头号没命中也退回段号（号不同这一步已经在上面试过；一样就没必要再试）
    elif 段号:
        i, 因 = _按号认(轴行, 会话, 段号)
        if i >= 0:
            return i, 轴行[i], "段号"
        if 因:
            return -1, "", 因
    精确 = [i for i, l in enumerate(轴行) if _同键(l, 起字, 会话)]
    正文 = [i for i in 精确 if not _记号(轴行[i])]
    if len(正文) == 1:
        认法 = "起秒" + ("（页头号不灵，退回起秒）" if 页头因 else "")
        return 正文[0], 轴行[正文[0]], 认法
    if len(正文) > 1:
        return -1, "", "同一起点 %s 有 %d 行正文，不猜" % (起字, len(正文))
    if 精确:
        return -1, "", "起点 %s 只命中 AXIS-MISSING 记号行，不抄" % 起字
    容差 = _页容差()
    近 = []
    for i, l in enumerate(轴行):
        if _记号(l):
            continue
        m = RE_LINE.match(l)
        if not m or m.group(3) != 会话:
            continue
        s = _秒(_行起(l) or m.group(1))
        if s >= 0 and abs(s - 起日秒) <= 容差:
            近.append((abs(s - 起日秒), i))
    近.sort()
    if not 近:
        尾 = "这一天里认不到 %s 那一行（会话 %s）" % (起字, 会话)
        if 页头因:
            尾 = "；".join([页头因, 尾])
        return -1, "", 尾
    后缀 = "（页头号不灵，退回±容差）" if 页头因 else ""
    if 止秒 is None:
        # 止没给：几何验不了，退回老口径（容差里唯一一行才认），但必须把「没验」写在脸上。
        if len(近) == 1:
            return (近[0][1], 轴行[近[0][1]],
                    "±%d 秒里唯一一行（几何没验（缺止））%s" % (容差, 后缀))
        return -1, "", "±%d 秒里有 %d 行同壳的轴行，不猜（几何没验（缺止））" % (容差, len(近))
    近下标 = 近[0][1]
    天字 = 天 or datetime.datetime.fromtimestamp(int(起秒), _TZ).strftime("%Y-%m-%d")
    try:
        轴起秒, 轴止秒 = 轴页册.轴行起止秒(轴行[近下标], 天字)
        判 = 轴页册.判配对(轴起秒, 轴止秒, int(起秒), int(止秒))
    except Exception as e:  # noqa: BLE001 —— 耦合验不了就按「判不了」报差异，不认
        return -1, "", "差异：几何没验成（%s）" % e
    # 2026-12-07 龙娘第二轮 E-3：页匹配这条回填路也可能出黄/假绿，得真落账才算监测。
    # 第三轮：写账失败要报出来，但不能因此拦掉原本可写的轴——业务结果照旧。
    账错 = _记页重合度(天字, 会话, "挑近", 轴起秒, 轴止秒, int(起秒), int(止秒), 判)
    if 判.get("配"):
        if 判.get("黄"):
            认法 = "耦合（黄：%s，%s）" % (判.get("类") or "", 判.get("缺话") or "页包轴")
        else:
            认法 = "耦合（绿：%s）" % (判.get("类") or "配上")
        if 账错:
            认法 += "；%s" % 账错
        return 近下标, 轴行[近下标], "±%d 秒里最近一行，%s%s" % (容差, 认法, 后缀)
    return -1, "", "差异：%s%s" % (判.get("说") or "判配对 没给说法", ("；" + 账错) if 账错 else "")


_RE_抄头 = re.compile(
    r"^(.*?)((?:(\d{4}-\d{2}-\d{2})[ \t]+)?\d{2}:\d{2}(?::\d{2})?)-"
    r"((?:\d{4}-\d{2}-\d{2})[ \t]+)?(\d{2}:\d{2}(?::\d{2})?|\?\?)(\s*)$")


def _换起止(旧, 起刻, 止刻, 天):
    """只换一行里的起/止两格：号、会话、正文一个字不动，日期前缀照原行的风格留。

    原起／原止带日期就写全日期，不带就不带——跨零点那一行照旧写成 `16:51:31-03:31:41`
    （读轴按「止小于起＝跨了零点」折算），不替它多加一个日期。

    2026-11-21 17:55 修（干跑实测出来的真 bug）：起格的日期原来写的是**这一节的天**（`天`），
    跨天那一段就写歪——A 那行（11-20 22:02:22 → 11-21 07:00:02）回填一次会被写成
    `2026-11-21 22:02:22-…`，起点跳到明天。起格的日期要跟**起刻自己的日期**走，`天` 只在
    拿不到起刻日期时才兜底。
    """
    m = RE_LINE.match(旧 or "")
    if not m or m.start(3) < 1:
        return ""
    头, 尾 = 旧[:m.start(3) - 1], 旧[m.start(3) - 1:]
    q = _RE_抄头.match(头)
    if not q:
        return ""
    前缀, 起日, 止日, 隙 = q.group(1), q.group(3), q.group(4), q.group(6)
    起日字 = 起刻.strftime("%Y-%m-%d") if getattr(起刻, "strftime", None) else str(天 or "")
    新起 = ((起日字 + " ") if 起日 else "") + 起刻.strftime("%H:%M:%S")
    新止 = 止刻.strftime("%Y-%m-%d %H:%M:%S") if 止日 else 止刻.strftime("%H:%M:%S")
    return 前缀 + 新起 + "-" + 新止 + 隙 + 尾


def _是生产轴根(根):
    """这个轴根是不是生产正本（决定要不要刷只读视图；桩测/干跑绝不刷真视图）。"""
    try:
        应 = os.path.join(str(共用.调("轴")), "正本")
    except Exception:  # noqa: BLE001
        return False
    return os.path.normcase(os.path.abspath(根)) == os.path.normcase(os.path.abspath(应))


def _页目录路(天, 页根, 名):
    """一个页目录的绝对路径：桩测用 页根，生产用 路径.记忆()。只读，拿不到回 ""。

    只给 提第一句（套不上时回页看开头第一句）用；读不到就是没有那句附言，不许抛。
    """
    if not 名:
        return ""
    if 页根 is not None:
        return os.path.join(str(页根), 天, str(名))
    try:
        from 共用.册 import 路径 as _路径册
        return os.path.join(str(_路径册.记忆()), 天, str(名))
    except Exception:  # noqa: BLE001 —— 找不到生产页根就是没有附言，不猜
        return ""


def _抢号(天, 会话, 起秒, 轴号, 页根, 索引):
    """轴在页**进门前**把号发好：把轴上那一行的号写进这一页的页头 → {"做了","旧号","新号","页","话"}。

    口径（木木 2026-11-21 定稿）：这不是「抢」东西，是**发号的顺序**——号本来就在轴手里
    （轴是抄本、先领号再写行），页进门的时候手里就该已经有号，拿着号走现成那条路
    （门房认壳 → 四格判归属 → 位置守卫查重），不用在里头自己再领一遍。这里只把「发号」
    这一步接在页进门之前。

    四条边界缺一条就不写（不许放宽）：
      一、这一页能确定：当天页索引里起秒跟调用方传进来的起秒**完全相等**、会话同壳，且只这一张；
          不按 ±容差 找，也不拿框的「近」顶——那种不是「这一页」；
      二、页头**没号**（页是主人：已经有号就原样不动，轴不覆盖它；轴也不许替它编一个）；
      三、轴上那一行号非空；
      四、读完到写之间没撞车（写前回读页头号还是刚才那个），写完回读核得上。

    只走 `页.改页头号`——它自己有备份、原子换、身份闸，只改页头号那一格；页头时间、页的
    正文字节都不碰，轴一行也不动。任何一步不满足/写不进/回读核不过 → 做了=False 带一句因，
    绝不抛（抢号只是给差异报话补一句，不许把主流程带崩）。

    现状（2026-11-21 定稿）：它的**活路径**是门一判出绿（近似重合／轴比页早一丢丢）或黄
    （页包轴）——这一趟要照页头改轴之前，先把号发到页头（轴在页进门前发号），跟绿的流程
    一模一样。门一判红（轴包页／相交／相离／体量倒挂）的码 9 出口**不调它**：红是一个字节
    都不写，页头也不碰。全程只用现成的 页.改页头号，不新写任何门房/四格/位置/字数的判据。
    """
    回 = {"做了": False, "旧号": "", "新号": "", "页": "", "话": ""}
    新号 = str(轴号 or "").strip().upper()
    if not 新号:
        回["话"] = "轴上这一行没有号，没得抢"
        return 回
    中 = (索引 or {}).get(int(起秒)) or {}
    if not 中 or str(中.get("会话") or "")[:8] != 会话:
        回["话"] = ("调用方点的这一秒（%s）没有这一页（会话 %s），不确定是哪一页，不抢"
                    % (_时刻字(起秒), 会话 or "没给"))
        return 回
    目录 = str(中.get("目录") or "")
    旧号 = _页号(中)
    回.update({"旧号": 旧号, "新号": 新号, "页": 目录})
    if not 目录:
        回["话"] = "这一页没有目录名，不抢"
        return 回
    if 旧号:
        回["话"] = ("页已经有号 %s，原样不动（轴只给没号的页发号；页是号的主人）" % 旧号)
        return 回
    路 = _页目录路(天, 页根, 目录)
    try:
        from 共用.册 import 页 as 页册
    except Exception as e:  # noqa: BLE001 —— 页册拿不到就是抢不了，报一句因
        回["话"] = "没抢成：取不到页册（%s）" % e
        return 回
    try:
        现 = 页册.读头(路) if 路 else None
    except Exception:  # noqa: BLE001 —— 读头 本身不抛，这里只兜底
        现 = None
    if not 现:
        回["话"] = "没抢成：页头回读不出来（页 %s）" % 目录
        return 回
    if str(现.get("会话") or "")[:8] != 会话:
        回["话"] = "没抢成：读完到写之间这一页换了壳（页 %s）" % 目录
        return 回
    现号 = _页号(现)
    if 现号 != 旧号:
        回["话"] = ("没抢成：读完到写之间页头号变了（%s→%s，页 %s），不抢"
                    % (旧号 or "空", 现号 or "空", 目录))
        return 回
    try:
        页册.改页头号(天, 目录, 新号, 会话=会话, 页根=页根)
    except Exception as e:  # noqa: BLE001 —— 写不进就是没抢成，绝不抛
        回["话"] = "没抢成：页头没写进去（%s: %s）" % (type(e).__name__, e)
        return 回
    try:
        后 = 页册.读头(路) if 路 else None
    except Exception:  # noqa: BLE001
        后 = None
    后号 = _页号(后 or {})
    if 后号 != 新号:
        回["话"] = ("没抢成：写完回读到 %s（该是 %s，页 %s）"
                    % (后号 or "空", 新号, 目录))
        return 回
    回["做了"] = True
    回["话"] = "号已落到页头（%s→%s，页 %s）" % (旧号 or "空", 新号, 目录)
    return 回


def _别行段们(轴行, 天, 会话, 跳过):
    """当天同壳的**别的**轴行折成一段段时间 → [{"起秒","止秒","标签"}]（黄那格核缺口用）。

    `跳过` 是这一趟正在改的那一行下标（它自己不算「别的轴行」）。标签写「第 N 行（号）」，
    N 是这一天**段行**里的第几行（1 起，只数认得出的正文行，AXIS-MISSING 记号行不算）——
    跟 自检 那边同一条口径：它拿 段表._轴详 的段行序号来写，两边不串号。
    记号行、别的壳、起止认不出的都不进——核缺口不许拿读不出来的行去凑。
    """
    段们 = []
    序 = 0
    for j, 行 in enumerate(轴行):
        if _记号(行):
            continue                      # 记号行不算「第几行」，跟 自检 的段行序号对齐
        m = RE_LINE.match(行)
        if not m:
            continue
        序 += 1                           # 段行序号按整天的段行数（含别的壳），跟 自检 同一个口径
        if m.group(3) != 会话 or j == 跳过:
            continue
        起秒, 止秒 = 轴页册.轴行起止秒(行, 天)
        if 起秒 is None or 止秒 is None:
            continue
        号 = _读号(行)
        段们.append({"起秒": int(起秒), "止秒": int(止秒),
                     "标签": "第 %d 行%s" % (序, ("（%s）" % 号) if 号 else "")})
    return 段们


def 抄页起止(天, 起毫, 止毫, 会话, 段号="", 轴根=None, 页根=None):
    """页切出来之后，把轴正本里这一行的起止抄成页头的起（刀口）与止（真末）。

    为什么单开这个口子（木木 2026-11-20 第二件）：页永远后于轴——压缩发生、轴行闭合那
    一刻页还没切，轴止只能写钟末拍（下一刀/壳首），比真末晚几秒到几分钟。页切出来以后
    回头补成页头那一份；号、壳、正文、备注一个字不动（号仍由轴发，这一趟不动号源）。

    2026-11-21 轴页耦合定稿（木木）——这里分**两道门**，别混成一道：
      锁、存在性：轴行在不在、页在不在（判据就是判配对，锁上才谈抄）。轴行在页不在 → 不改轴、留一句「页还没切/没这一段」，
            不抢号、不报警、不判圆的五格；轴不在页在 → 不归本口子管（页走自己的 页领号，
            门房认壳 → 四格判归属发号 → 位置守卫查重）；两个都在才进第二道门。认不唯一
            （多行/多页/同秒双页）照旧不猜、报出来。
            守卫数也不一样，这是**身份差出来的、不是实现漏的**：①轴是抄本、要把正文落成一行 →
            门房→四格→位置→**字数上限**四道；页是主人、只交「会话号＋真起止」这张照片不落行 →
            门房→四格→位置三道。②差的那一道是字数上限，管的是「轴那一行正文写多长」。③页是
            主人、只交照片不落行，而且**页是聊天的痕迹**——一段里干活多聊得少就短、聊得多干得
            少就长，字数差得明显是正常的、不是毛病；所以那道闸对页**既用不上也不该有**，以后谁
            也不许看着「轴有、页没有」就顺手给页补一个——那是把痕迹当公文。
      门一、五格：把轴那段跟页那段看成两个圆怎么摆（判据在 轴页.判配对，这道闸就只干这个）——
            近似重合/轴比页早一丢丢＝绿，照抄；页包轴＝黄，照页头抄＋报警（多出来两截＝
            这一行没盖住的内容，可能缺失）＋先把轴上那个号落到页头；轴包页/相交/相离＝红，
            只报差异（码 9），一个字节不写。
    认行加一档「页头号优先」；框套不上（两圆摆不成能抄的形状）就按调用方起秒（＝段起＝
    页头真起秒）直接取页、再过门一；取不到才报差异（码 9）。抢号只写页头号那一格，轴一行不动。
    两张证（2026-11-21 定稿）：**轴交出去的是名**（会话号＋字母号，轴行首那一格）；
    **页交回来的是照片**（会话号＋秒级真起止，三份页头）。这里只换轴行起止两格＝把照片抄进名那行。

    天 = "2026-11-20"；起毫 = 这一段的起（毫秒，段表/页头同一个量）；止毫 = 真末（毫秒，可空）；
    会话 = 8 位壳号；段号 给了就按号优先认行（页头有号时页头号优先）；轴根 不给走生产正本；
    页根 不给走生产 记忆。
    返回 {"抄了","码","理由","天","起","止","会话","段号","旧起","旧止","新起","新止",
          "轴行","新行","轴","行数","冲突","回执","备份","主轴","抢号","黄","判"}。
    抢号 = {"做了":bool,"旧号","新号","页","话"}（码 9 或页包轴的抢号结果，别的一律是没抢的形）。
    黄 = [一句句]（页包轴那种「内容可能缺失：多出来两截…」的警报；没黄就是空表）。
    判 = 门一（判配对）的结果（认不到页/轴时为 None）。
    码：0 抄了 / 1 锁不上——认不到这一段（没有这一行，或没有这一段的页）/ 2 本来就跟页头一致 /
        3 同秒双页（不猜）/ 4 这一行是欠账行（欠账区 `- [x]`/`- [ ]`，不动）/
        5 多行或多页不猜 / 6 位置守卫（金字塔）预检不过 / 7 写正本入口拒 / 8 页读不到 /
        9 门一判红（轴包页／相交／相离／体量倒挂），不改轴、页头也不动，只报差异。
    跳过与冲突一律带一句「理由」，不静默。
    """
    天 = _天(天)
    会话 = _会话(会话)
    段号 = _段号(段号)
    起秒 = int(起毫) // 1000
    根 = _轴根(轴根)
    基 = {"抄了": False, "码": 1, "理由": "", "天": 天, "起": _时刻字(起秒),
          "止": _时刻字(int(止毫) // 1000) if 止毫 else "",
          "会话": 会话, "段号": 段号, "旧起": "", "旧止": "", "新起": "", "新止": "",
          "轴行": "", "新行": "", "轴": "", "行数": 0, "冲突": [], "回执": [],
          "备份": "", "主轴": "", "黄": [], "判": None, "账诊": [],
          "抢号": {"做了": False, "旧号": "", "新号": "", "页": "", "话": ""}}
    路, 存在, 轴行, _债 = _读天轴(天, 根)
    基["轴"] = 路
    基["行数"] = len(轴行)

    # 一、锁的头一半：把这一天的页索引先拿全（页是这一趟的尺子，也是号的主人）。
    #     同秒双页 → 不猜（码 3）；页读不到 → 码 8。这两种都不进圆的五格。
    重 = set()
    try:
        from 共用.册 import 页 as 页册
        页索引 = 页册.号们(天, 页根=页根, 重键=重)
    except Exception as e:  # noqa: BLE001 —— 页读不到就是这一趟没有尺子，码 8 照旧
        return dict(基, 码=8, 理由="读不到 %s 的页（%s）" % (天, e))
    if 起秒 in 重:
        return dict(基, 码=3, 理由="这一秒落了两张页（同秒双页，页索引里没有这一键），不猜")

    # 二、锁的后一半：认轴行（页头号优先：页是号的主人，07:00 那种轴取了错起点
    #     就靠号认回那一行）。认不到 → 码 1/4/5，不进圆的五格、不抢号、不报警。
    #     页头号是软提示，先过一道交叉核对：调用方点了段号的，页头号必须跟它一致；
    #     对不上就不许用页头号（复审探针：轴上只有 B 行、页头写 B、调 A，不核就会把 B 行改掉）。
    页头 = 页索引.get(起秒) or {}
    if str(页头.get("会话") or "")[:8] != 会话:
        页头 = {}
    if not 页头:
        # 2026-12-09 21:05 G：精确键空掉时，用容差那条路已经认到的同一张页——
        # 页头起秒比轴行晚一两秒是常态，提示（页头号／页止）不该跟着空；
        # 认不唯一就不猜（_容差页 回 None）。抄写仍走下面 页 那一份，这里只影响提示。
        页头, _ = _容差页(页索引, 起秒, 会话)
        页头 = 页头 or {}
    页头号 = _页号(页头)
    号冲话 = ""
    if 页头号 and 段号 and 页头号 != 段号:
        号冲话 = "页头号 %s 跟调用方点的段号 %s 对不上，不用页头号" % (页头号, 段号)
        页头号 = ""
    # 2026-11-29：容差那档挑出候选后要交给 判配对 验几何，得把这一页的止也递进去
    #（调用方的真末优先；没给就抄页头那一份）。
    页止秒 = int(止毫) // 1000 if 止毫 else 页头.get("止秒")
    i, 旧, 认法 = _认抄行(轴行, 起秒, 会话, 段号, 页头号, 止秒=页止秒, 天=天)
    if i < 0:
        # 欠账行在欠账区（`- [x]`），不在轴行里；单独认一句，别报成「轴行丢了」。
        _RE_DEBT = getattr(_本体(), "RE_DEBT", None)
        债 = []
        if _RE_DEBT is not None:
            for 行 in (_读文本(路) if 存在 else "").splitlines():
                m = _RE_DEBT.match(行)
                if not m or m.group(4) != 会话:
                    continue
                try:
                    底 = datetime.datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=_TZ)
                    s = int(底.timestamp()) + _秒(m.group(2))
                except (ValueError, TypeError):
                    continue
                if abs(s - 起秒) <= _页容差():
                    债.append(行)
        if 债:
            return dict(基, 码=4, 理由="这一秒在欠账区是欠账行（%s），欠账行不动"
                       % 债[0].strip()[:48])
        # 2026-11-27 22:42（木木）：草稿里明明有这一段，就不许答「没轴」——轴出生在刀前、
        # 写的是草稿，正本要等落。先问草稿：问到就照实说、这一趟一个字节不动。
        # 不给根：草稿在工作区那棵树下（根 这个是正本根，两处不是一层）。
        try:
            _草 = 共用.调("工作件认段", 天, 起秒, 会话)
        except Exception:  # noqa: BLE001 —— 问不到就按老路判，别把这一趟带崩
            _草 = None
        if _草:
            return dict(基, 码=1,
                        理由="锁不上：轴在草稿、正本还没落（号 %s）——这一趟不判圆、不动"
                             % (_草.get("号") or "还没发"))
        # 锁不上：轴行认不到。再看页在不在——页在、轴上没这一行，就是「页在、轴不在」那一种
        # 「轴不在、页在」：那些页走它自己的 页领号（门房→四格→位置三道，不查字数），
        # 不归耦合这口子管，这一趟一个字节不动。
        点在 = 页索引.get(起秒) or {}
        if str(点在.get("会话") or "")[:8] == 会话:
            因们 = [x for x in (("锁不上：页在、轴上没有这一行（会话 %s）——页走它自己的 页领号，"
                                "这一趟不动" % 会话), 认法, 号冲话) if x]
        else:
            因们 = [x for x in (认法, 号冲话) if x] or ["锁不上：认不出这一行"]
        return dict(基, 码=1, 理由="；".join(因们))

    # 三、从轴行取概略起止（跨天照 册\轴.py 折算；止是 ?? 时只回起，按缺数走兜底），拿框套页
    轴起秒, 轴止秒 = 轴页册.轴行起止秒(旧, 天)
    if 轴起秒 is None:
        return dict(基, 码=5, 理由="这一行的起读不出来（%s），不猜" % 旧[:48])
    框 = 轴页册.找页框(天, 会话, 轴起秒, 轴止秒, 页根=页根, 重键=重, 索引=页索引)
    # 窄口（复审第三轮第 1 条 + 2026-11-21 圆判）：调用方没给段号、认行靠页头号单独作数时，
    # 页头号可能是脏的——再核一次「轴行起跟调用方点的起秒」。圆判能配（页包轴／早一丢丢）就
    # 放行；配不了（轴包页／相交／相离）才报差异退码 9。
    if 认法 == "页头号" and not 段号:
        try:
            起对不上 = abs(int(轴起秒) - int(起秒)) > _页容差()
        except (TypeError, ValueError):
            起对不上 = True
        if 起对不上:
            中 = 页索引.get(起秒) or {}
            if str(中.get("会话") or "")[:8] == 会话:
                判 = 轴页册.判配对(轴起秒, 轴止秒, 中.get("起秒"), 中.get("止秒"))
                近 = str(中.get("目录") or "")
                # 2026-12-07 龙娘第四轮洞3（P2）：记账失败原来拼进 判["说"]——判是几何结论，
                # 后面会被判配对 / 记差异覆盖，成功那条路上一个字都不剩。
                # 现在单列进 账诊：它是「账没记成」的诊断证据，不参与几何判、不挡业务写，
                # 成功回执里也带着（见 3783 行那句 注、以及 抄页起止们 的汇总话）。
                账错 = _记页重合度(天, 会话, "页头号", 轴起秒, 轴止秒, 中.get("起秒"), 中.get("止秒"), 判)
                if 账错:
                    基["账诊"].append("页头号：%s" % 账错)
            else:
                判 = 框.get("判")
                近 = str(框.get("近") or "")
            if not (判 or {}).get("配"):
                差异 = 轴页册.记差异(判, 天, 会话, _读号(旧), 近)
                第一句 = 轴页册.提第一句(_页目录路(天, 页根, 近))
                冲突 = (["页 %s 开头第一句：%s" % (近, 第一句)] if 第一句 else [])
                冲突.append("页头号单独作数、轴行起跟调用方点的起秒对不上（圆也配不上）：不改轴")
                return dict(基, 码=9, 理由=差异, 冲突=冲突)
    页 = 框.get("页")
    框话 = str(框.get("话") or "")
    框拒话 = ""
    if 页:
        # 框选中的页必须就是调用方点的那一张：起毫已经把「哪一页」指清楚了（复审第 4 条）。
        # 唯一例外是调用方那个起秒这一天根本没有页——那正是「轴起错、页才是对的那一段」，
        # 框要救的就是它；这种放行，但理由里必须写明。
        try:
            框起秒 = int(页.get("起秒"))
        except (TypeError, ValueError):
            框起秒 = None
        if 框起秒 != 起秒:
            点中 = 页索引.get(起秒) or {}
            点中同壳 = str(点中.get("会话") or "")[:8] == 会话
            if 点中同壳:
                框拒话 = ("框套到的是另一张页（起 %s，不是调用方点的 %s），退回按段起秒取页"
                          % (_时刻字(框起秒), _时刻字(起秒)))
                页 = None
                框话 = ""
            else:
                例外 = ("调用方点的起秒 %s 在这一天没有页，按轴起 %s 的框认到页 %s"
                        % (_时刻字(起秒), _时刻字(轴起秒), 页.get("目录") or ""))
                框话 = (框话 + "；" + 例外) if 框话 else 例外
    抢 = None
    if not 页:
        # 框套不上（两圆摆不成能抄的形状）：按调用方起秒直接取页。这个起秒本来就是页给的
        # （段表段起＝页头真起秒），精确键必然命中，是比框更硬的一路；只有这一秒没有同壳页时，
        # `_找页` 才会退到 ±页容差 里同壳唯一一张（老扫描，留着，认到了照样过圆判）。
        页, 页话 = _找页(天, 起秒, 会话, 根=页根, 重键=重)
        if not 页:
            if "同秒双页" in 页话:
                return dict(基, 码=3, 理由=页话)
            if "读不到" in 页话 or "页头" in 页话:
                return dict(基, 码=8, 理由=页话)
            判 = 框.get("判")
            近 = str(框.get("近") or "")
            if not 判 and not 近:
                # 锁不上：轴行在、页不在。轴这一趟没页可判，只留「等页」——
                # 不发号、不报警、不判圆的五格（轴自己那四道在写轴那一刻已经走完、号早发好了）。
                return dict(基, 码=1,
                            理由=("锁不上：轴在、页不在（这一天没有 %s 附近同壳的页，会话 %s）"
                                 "——等页切出来再抄，这一趟不改轴"
                                 % (_时刻字(起秒), 会话 or "没给")))
            # 有同壳页但框套不上、按段起秒也认不到页 → 只报差异（红格不写、页头也不动；
            # 发号只发生在绿／黄那两格）。
            差异 = 轴页册.记差异(判, 天, 会话, 段号 or _读号(旧), 近)
            第一句 = 轴页册.提第一句(_页目录路(天, 页根, 近))
            冲突 = ["页 %s 开头第一句：%s" % (近, 第一句)] if 第一句 else []
            return dict(基, 码=9, 理由=差异, 冲突=冲突)
        判说 = str((框.get("判") or {}).get("说") or "")
        差页 = 页.get("差")
        if 差页 is not None:
            取页话 = "按段起秒在 ±%d 秒里找到同壳唯一一张" % _页容差()
        else:
            取页话 = "按段起秒直接取页"
        if 框拒话:
            框话 = 框拒话 + "；" + 取页话
        elif 判说:
            框话 = "框没套上（%s），%s" % (判说, 取页话)
        else:
            框话 = "框没套上，" + 取页话

    # 三、门一（五格，双圆）：轴行认到了、页也认到了，才把两段看成两个圆判怎么摆。
    #   体量一并交进去：轴体量＝轴那一行正文字数，页体量＝页那三份文件字数；页永远比轴大，
    #   量出倒挂就直接红（不许自动修）。在不在是上面那些「锁不上」的退口；判配对只判两边都认到了
#   之后怎么摆——它不管在不在一侧。（Grok 2026-12-09 23:20）
    判页 = 轴页册.判配对(轴起秒, 轴止秒, 页.get("起秒"), 页.get("止秒"),
                        轴体量=轴页册.量轴(旧),
                        页体量=轴页册.量页(_页目录路(天, 页根, 页.get("目录") or "")))
    基["判"] = 判页
    类 = str(判页.get("类") or "")
    if not 判页.get("配") and 类 != "缺数":
        # 红（轴包页／相交／相离／体量倒挂）：只报不修，一个字节不写，页头也不动——
        # 发号只发生在绿／黄（页包轴）那两格，红格连号都不碰。
        差异 = 轴页册.记差异(判页, 天, 会话, 段号 or _读号(旧), 页.get("目录") or "")
        第一句 = 轴页册.提第一句(_页目录路(天, 页根, 页.get("目录") or ""))
        冲突 = (["页 %s 开头第一句：%s" % (页.get("目录") or "", 第一句)] if 第一句 else [])
        冲突.append("%s：不改轴，只报差异" % (类 or "套不上"))
        return dict(基, 码=9, 理由=差异, 冲突=冲突)

    # 绿／黄／缺数都是这一趟要写的：先把轴这个号在页进门前发到页头（页头空着才写，有号不动）。
    if 抢 is None:
        try:
            点起 = int(页.get("起秒"))
        except (TypeError, ValueError):
            点起 = 起秒
        抢 = _抢号(天, 会话, 点起, _读号(旧), 页根, 页索引)
        基["抢号"] = 抢
    if 抢.get("话"):
        框话 = (框话 + "；" + 抢["话"]) if 框话 else 抢["话"]
    if 类 == "页包轴":
        # 黄：页那个圆把轴整个包住——先把轴的身份抢过来（写页头号）、再照页头改起止、再报黄。
        # 多出来那两截是这一行没盖住的内容（可能缺失），先核有没有被别的轴行盖住：
        # 盖上了是正常分配（写清由第几行盖），没盖上才是真缺口。
        段们 = _别行段们(轴行, 天, 会话, i)
        两截话 = []
        for 缺口起, 缺口止, 名 in ((页.get("起秒"), 轴起秒, "页起→轴起"),
                                   (轴止秒, 页.get("止秒"), "轴止→页止")):
            try:
                缺口起, 缺口止 = int(缺口起), int(缺口止)
            except (TypeError, ValueError):
                continue
            盖 = 轴页册.缺口盖住(段们, 缺口起, 缺口止)
            窗口 = "%s–%s（%s）" % (轴页册._钟(缺口起), 轴页册._钟(缺口止),
                                  轴页册._时长(缺口止 - 缺口起))
            if 盖:
                两截话.append("%s %s 已由%s盖住" % (名, 窗口, 盖))
            else:
                两截话.append("%s %s 没被别的轴行盖住（真缺口）" % (名, 窗口))
        框话 = "；".join(x for x in (框话, str(判页.get("说") or ""), "照页头改轴") if x)
        基["黄"].append("页包轴，内容可能缺失：%s；%s"
                        % (str(判页.get("缺话") or ""), "；".join(两截话)))
    elif 类 == "缺数":
        # 2026-12-09 23:15 Grok：缺数里只有一种仍抄——轴止是 ??、页的起止都在、而且这张页是这一趟
        # 已经认到的（能走到这里的页都认到了）。其余缺数一律不写，一个字节不动，码 5 说清是缺数。
        # 抄了这一种也不叫锁上；内容比对（新门二）不比对，它下一刀才挂。
        if 轴止秒 is not None or 页.get("起秒") is None or 页.get("止秒") is None:
            return dict(基, 码=5,
                        理由=("缺数：这一行不是「轴止 ??、页的起止都在」那一种（轴止=%s，页起止=%s/%s），"
                              "不抄，一个字节不动"
                              % (_时刻字(轴止秒) if 轴止秒 is not None else "空",
                                 _时刻字(页.get("起秒")), _时刻字(页.get("止秒")))))
        框话 = (框话 + "；轴止缺数（??），照页头补" if 框话 else "轴止缺数（??），照页头补")

    # 三、只换起止两格（其余字节原样），先过位置守卫预检
    新起, 新止 = 页["起"], 页["止"]
    新 = _换起止(旧, 页["起刻"], 页["止刻"], 天)
    if not 新:
        return dict(基, 码=5, 理由="这一行的起止格拆不出来（%s）" % 旧[:48])
    基.update({"旧起": _行起(旧), "旧止": _行止(旧), "新起": 新起, "新止": 新止,
               "轴行": 旧, "段号": _读号(旧) or 段号 or 页头号})
    if 新 == 旧:
        return dict(基, 码=2, 理由="这一行的起止本来就跟页头一致，没动")
    试 = list(轴行)
    试[i] = 新
    try:
        许, 门后, 门因 = 共用.调("验金字塔", 试, None, 天)
    except Exception as e:  # noqa: BLE001 —— 门跑不通就是不许写
        许, 门后, 门因 = False, 试, ["位置守卫（验金字塔）没跑通：%s" % e]
    if not 许:
        return dict(基, 码=6, 冲突=list(门因),
                    理由="位置守卫（金字塔）预检不过，没写：%s" % ("；".join(门因) or "没给理由"))
    if list(门后) != 试:
        改 = [j for j in range(len(试)) if j < len(门后) and 门后[j] != 试[j]]
        return dict(基, 码=6, 冲突=["门要动第 %s 行" % "、".join(str(j + 1) for j in 改)],
                    理由="位置守卫预检要剪别行的止（第 %s 行），这一趟不写——回填不许顺手改别人"
                         % "、".join(str(j + 1) for j in 改))

    # 四、按原文行逐行替换后走唯一写入口（别用 _拼天轴：它会丢空行）
    原文 = _读文本(路) if 存在 else ""
    原行们 = 原文.splitlines()
    序 = [k for k, l in enumerate(原行们) if RE_LINE.match(l)]
    if i >= len(序):
        return dict(基, 码=5, 理由="轴行列表跟原文对不上（第 %d 行没有对应原文行），不写" % (i + 1))
    原行们[序[i]] = 新
    新文 = "\n".join(原行们) + "\n"
    落 = {}
    房钩 = lambda 天_, 行们_: _门房看(天_, 会话, 新起, 新止, "", 根)  # noqa: E731
    码, 话, 备份 = _写(路, 新文, 落, 房钩, _四格发号, 谁="二夏（抄页起止）")
    if 码:
        if 码 not in (REFUSE_SHELL, 4, REFUSE_PYRAMID, REFUSE_LABEL):
            raise OSError(话)
        return dict(基, 码=7, 理由="写正本入口拒（码 %s）：%s" % (码, 话),
                    回执=落.get("回执") or [], 备份=备份)
    新行 = 新
    for _行 in (落.get("行们") or []):
        _m = RE_LINE.match(_行)
        if _m and _m.group(3) == 会话 and _读号(_行) == 基["段号"]:
            新行 = _行      # 位置门可能收过止：一律用盘上那一版
            break
    基["新行"] = 新行
    基["新起"] = _行起(新行) or 新起
    基["新止"] = _行止(新行) or 新止
    基["备份"] = 备份
    基["回执"] = 落.get("回执") or []
    try:
        _铺主轴(_主轴路(根), 天, 新行, 基["新起"], 会话, 基["段号"])
        基["主轴"] = _主轴路(根)
    except (OSError, 汇总页读不出) as e:  # noqa: BLE001 —— 汇总页是派生件，没改成只留话，正本已经对了
        基["主轴"] = "主轴没改成（%s）" % e
    if _是生产轴根(根):
        _刷视图(根)   # 视图是生成物；桩测/干跑（临时轴根）绝不刷真视图
    注 = "页头 %s-%s" % (基["新起"], 基["新止"])
    if 号冲话:
        注 += "；" + 号冲话     # 号漂移（页头号跟调用方点的段号对不上）成功了也要留痕，别静默
    if 框话:
        注 += "；" + 框话     # 框没套上、±容差 兜底，或同壳多张按最新——都写进这一句
    if 止毫 and 页.get("止秒") is not None and int(页["止秒"]) != int(止毫) // 1000:
        注 += "（页止跟段表的真末差 %+d 秒，按页头抄）" % (int(页["止秒"]) - int(止毫) // 1000)
    if 页.get("差"):
        注 += "；页起跟段起差 %+d 秒（页是主人，照样抄）" % 页["差"]
    if 认法 and 认法 != "段号" and 认法 != "起秒":
        注 += "；认行按 %s" % 认法
    if 基["账诊"]:
        # 洞3：账没记成也要在成功回执里看得见——但它只是附注，业务已经写成，不许因此翻码。
        注 += "；账没记成（%s），业务照样抄" % "；".join(基["账诊"])
    return dict(基, 抄了=True, 码=0, 理由=注)


# 「轴认页」的桩测口（2026-11-21 第二批 B）：生产永远是 None，走 _轴根(None) / 路径.记忆()；
# 只有自测会把它设成临时根，测完必须还原 None（照 页册.页根 那个口子的做法）。
认页轴根 = None
认页页根 = None


def 轴认页(天, 会话="", 干跑=False):
    """轴发起的那一半（第二批 B）：读当天轴正本，逐行按**轴行自己的起止**去认页，抄回页头起止。

    口径（木木 2026-09-08 / 2026-11-21）：**轴发起、轴给名、页回真起止**。认哪一页、拿哪一行
    的号，都由轴这一头定；页只交「会话号＋真起止」这张照片，页侧不拿钟点找轴。这个口子是
    「轴发起」的正式入口，谁都能调：到线、压迹、人。手上有两张证：**轴交出去的是名**
    （会话号＋字母号，落在轴行首）,**页交回来的是照片**（会话号＋真起止，落在三份页头）——
    每一行就调 `抄页起止`（起毫/止毫取这一行自己的起止、段号取这一行的号），不另写一条认页/抄写路。

    天 = "2026-11-20"；会话 给了就只做那个壳（8 位，大小写不敏感）；干跑=True 只出计划不落盘：
    把这一天的轴正本和页目录各抄一份到临时根，照真路跑一遍，写只落在副本上，结果里的「抄了」
    就是计划（`抄页起止` 没有干跑口，也不在这里另造第二条写路）。临时根/副本建不起来就整趟
    不跑、只回一句「干跑没跑成」——一个字节不写（复审 P1：干跑绝不写真盘）。

    返回 {"天","会话","行数","做":[{...}],"抄了":n,"跳过":m,"话":[...],"干跑":bool,
          "黄":[...],"缺页":n,"偏":n,"五格":{"配上":n,"页包轴":n,"轴包页":n,"相交":n,
          "相离":n,"缺数":n,"量不出":n,"体量倒挂":n}}：
      行数 = 当天轴正本里匹配段行的总数（含 AXIS-MISSING 记号行；记号行不进「做」）；
      做 = 逐行结果（每条是 `抄页起止` 的返回，另带 "行" = 当天轴里的第几行）；
      抄了 = 真抄成几行；跳过 = 其余（含本来就一致）；会话 过滤掉的行不进「做」也不进「跳过」；
      话 = 每一行没抄成的原因，一行一句（码 0/2 不进，别拿无事可说当问题）；
      黄 = 门一判出「页包轴」的警报，每条写清天/段号/会话 + 「页包轴，内容可能缺失：多出来…
           两截、盖没盖住」；
      缺页 = 轴在、页不在的段数（只留「等页」，不判五格）；五格 = 门一各格各几段（缺数、
             量不出、体量倒挂也各自记数）；
             偏 = 门一判了配、但方向不是轴在前（差在容差里）的段数。
    """
    import shutil

    天 = _天(天)
    席 = _会话(会话) if 会话 not in (None, "") else ""
    基 = {"天": 天, "会话": 席, "行数": 0, "做": [], "抄了": 0, "跳过": 0,
          "话": [], "干跑": bool(干跑), "黄": [], "缺页": 0, "偏": 0,
          "五格": {"配上": 0, "页包轴": 0, "轴包页": 0, "相交": 0, "相离": 0,
                  "缺数": 0, "量不出": 0, "体量倒挂": 0, "偏得可修": 0}}   # 偏得可修：2026-12-07 新黄档，必须进统计
    根 = _轴根(认页轴根)
    页根 = 认页页根
    底 = ""
    if 干跑:
        # 真根只读：这一天的轴正本 + 页目录各抄一份到临时根，后面照真路跑（写只落副本）。
        # 哨兵（复审 P1）：临时根没建好之前 根/页根 一律置 None——中间哪一步抛了也绝不会
        # 拿着真根进循环写真盘；建不起来就整趟不跑，只回一句「干跑没跑成」。
        根 = None
        页根 = None
        try:
            底 = tempfile.mkdtemp(prefix="轴认页-干跑-")
            真根 = _轴根(认页轴根)
            临根 = os.path.join(底, ".dsh-switchman", "axis", "正本")
            os.makedirs(os.path.join(临根, "轴"))
            源轴 = _天轴路(真根, 天)
            if os.path.isfile(源轴):
                shutil.copy2(源轴, _天轴路(临根, 天))
            临页根 = os.path.join(底, "页")
            from 共用.册 import 路径 as 路径册
            源页根 = str(认页页根) if 认页页根 is not None else str(路径册.记忆())
            源页 = os.path.join(源页根, 天)
            if os.path.isdir(源页):
                shutil.copytree(源页, os.path.join(临页根, 天))
            else:
                基["话"].append("干跑：页根里没有 %s，这一趟计划里不会有页" % 天)
            根, 页根 = 临根, 临页根    # 副本齐了才换成临时根
        except Exception as e:  # noqa: BLE001 —— 建不起来就整趟不跑，绝不拿真根写盘
            if 底:
                shutil.rmtree(底, ignore_errors=True)
                底 = ""
            基["话"].append("干跑没跑成：临时根/副本没建起来（%s: %s），一个字节没写"
                            % (type(e).__name__, e))
            return 基
    try:
        _路, _存在, 轴行, _债 = _读天轴(天, 根)
        基["行数"] = len(轴行)
        for i, 行 in enumerate(轴行):
            m = RE_LINE.match(行)
            if not m or _记号(行):
                continue                      # 记号线不是正文行，没页可认
            壳 = m.group(3)
            if 席 and 壳 != 席:
                continue
            起秒, 止秒 = 轴页册.轴行起止秒(行, 天)
            条目 = {"行": i + 1, "段号": _读号(行), "起": _行起(行) or m.group(1),
                    "止": _行止(行)}
            if 起秒 is None:
                条目.update({"码": 1, "抄了": False, "理由": "这一行的起读不出来，不猜"})
                基["做"].append(条目)
                基["跳过"] += 1
                基["话"].append("第 %d 行：%s" % (i + 1, 条目["理由"]))
                continue
            try:
                果 = 抄页起止(天, int(起秒) * 1000,
                               int(止秒) * 1000 if 止秒 is not None else None,
                              壳, 段号=条目["段号"], 轴根=根, 页根=页根)
            except Exception as e:  # noqa: BLE001 —— 一行出事只记一行，别把整趟带崩
                条目.update({"码": -1, "抄了": False,
                             "理由": "抄页起止没跑通：%s: %s" % (type(e).__name__, e)})
                基["做"].append(条目)
                基["跳过"] += 1
                基["话"].append("第 %d 行（%s）：%s"
                                % (i + 1, 条目["段号"] or "无号", 条目["理由"]))
                continue
            条目.update(果)
            基["做"].append(条目)
            for _账 in (果.get("账诊") or []):
                基["话"].append("第 %d 行（%s）：重合度账没记成（%s），业务没受影响"
                                % (i + 1, 果.get("段号") or 条目["段号"] or "无号", _账))
            判条 = 果.get("判") or {}
            if 判条.get("类") in 基["五格"]:
                基["五格"][判条["类"]] += 1
            if 判条.get("配") and 判条.get("方向") == "偏":
                基["偏"] += 1          # 差在容差里、但方向不是轴在前：单独记一笔，抽查看得见
            if 果.get("码") == 1 and "锁不上" in str(果.get("理由") or ""):
                基["缺页"] += 1          # 门一：轴行在、页不在，只留「等页」，不判五格
            for 一 in (果.get("黄") or []):
                基["黄"].append("%s %s（%s）：%s"
                                % (天, 果.get("段号") or 条目["段号"] or "无号", 壳, 一))
            if 果.get("抄了"):
                基["抄了"] += 1
            else:
                基["跳过"] += 1
                if 果.get("码") not in (2,):   # 码 2＝本来就一致，不是问题
                    基["话"].append("第 %d 行（%s）：码 %s %s"
                                    % (i + 1, 果.get("段号") or 条目["段号"] or "无号",
                                       果.get("码"), 果.get("理由") or ""))
        if 基["偏"]:
            基["话"].append("门一：差在容差里但方向偏（页比轴早，不是轴在前）%d 行" % 基["偏"])
        return 基
    finally:
        if 底:
            shutil.rmtree(底, ignore_errors=True)


# ── 压缩链那五个动作（原 .dsh-switchman\run\axis-at-compact.py 的活，2026-11-12 收进来）──
# 为什么整份搬、不重写：这条链每趟压缩都要走，重写一遍等于拿正本冒险。
# 搬法是「先搬进来、再拆话」：实现原样放在 轴本体.py 里，这里只把它说的话收回来。
_本体函 = None


def _本体():
    """按名字取轴本体（搬进来的那份老实现），第一次用到才加载——import 期不干活。"""
    global _本体函
    if _本体函 is None:
        from . import 轴本体

        _本体函 = 轴本体
    return _本体函


def 跑(动作, 参数=(), 根=None):
    """跑一趟压缩链的动作，话带回去，这间屋子一个字都不往外打。

    动作只有老脚本那五个：sanitize / check / land / debt / mark-missing。
    参数是原样的命令行尾巴（--start 09:12、--used 180k 这种），根默认问库。
    返回 {"动作", "码", "出"}：码 0=齐/成，1=不齐，2=判断不了，别的一律当失败。
    """
    名 = str(动作 or "").strip()
    if 名 not in ("sanitize", "check", "land", "debt", "mark-missing"):
        raise ValueError("写轴只有这五个动作：sanitize / check / land / debt / mark-missing；给的是「%s」" % 名)
    # 空串不能丢：`--session ""` 是「没给会话号」，丢了就变成 `--session` 孤零零一个，
    # argparse 当场报「expected one argument」——整趟压缩链就断在这儿（2026-11-12 21:31 测试撞出来的）。
    尾巴 = [str(x) for x in (参数 or ()) if x is not None]
    if "--cwd" not in 尾巴:
        尾巴.extend(["--cwd", str(根 or 共用.调("根"))])
    # 2026-12-04 第一刀：check/land/debt 没带 --start 时，段起只问钟索引（本壳上一把刀的 start）。
    # 显式 --start 照旧优先；问不到就不补，让各自的老路照旧（下一步再把「认不到就判断不了」接上）。
    # 2026-12-05 外审洞一：注入绝对毫秒，不许再降成 HH:MM:SS —— 同一壳两天都有 00:10:00 时，
    # 拿钟点回查会被判「不唯一」，外层明明已经认出是哪一段。--start-ms 与 --start 都算盖章。
    if 名 in ("check", "land", "debt", "mark-missing") and "--start" not in 尾巴 and "--start-ms" not in 尾巴:
        try:
            _会 = 尾巴[尾巴.index("--session") + 1] if "--session" in 尾巴 else ""
        except (ValueError, IndexError):
            _会 = ""
        try:
            _目 = _本体()._本段目标(str(根 or 共用.调("根")), _会)
        except Exception:  # noqa: BLE001 —— 目标算不出不挡老路，也不许拿别的东西顶
            _目 = {}
        if _目.get("状态") == "已认" and _目.get("起"):
            尾巴 = list(尾巴) + ["--start-ms", str(int(_目["起"]))]
    文, 码 = _本体().跑([名] + 尾巴)
    # 2026-12-01 全审第 4 步第 3 条：轴本体 那边「崩了也退 0」（免得挡住压缩），可退 0 的意思
    # 只是「别挡住压缩」，不是「这一段落成了」。它崩的时候会打一行 AXIS-FAIL，这里认那一行，
    # 把码翻成 3 交上去——调用方见非 0 就不再判齐、不再当这一段已经落地，压缩链照样不被打断。
    if 码 == 0 and "AXIS-FAIL" in (文 or ""):
        码 = 3
    return {"动作": 名, "码": 码, "出": 文}


def 刷(根=None, 会话="", 用量="", 缘由="", 起毫=None):
    """sanitize：收拾草图（机械清洗 + 补齐时间用量）。

    2026-12-05 外审洞二：`起毫` 是已经认定过一次的绝对毫秒，沿 sanitize 传下去，
    不再让它从 stdout 的 `start=HH:MM:SS` 里重新猜（那一步会把日期降回钟点）。
    """
    尾巴 = ["--session", str(会话 or ""), "--used", str(用量 or ""),
            "--reason", str(缘由 or "")]
    if 起毫 is not None:
        尾巴 += ["--start-ms", str(int(起毫))]
    return 跑("sanitize", 尾巴, 根=根)


def 查(起="", 会话="", 根=None, 起毫=None):
    """check：判这一段齐不齐（码 0 齐 / 1 不齐 / 2 判断不了）。"""
    尾巴 = ["--session", str(会话 or "")]
    if 起毫 is not None:
        尾巴 += ["--start-ms", str(int(起毫))]
    elif str(起 or "").strip():
        尾巴.extend(["--start", str(起).strip()])
    return 跑("check", 尾巴, 根=根)


def 落(起="", 会话="", 用量="", 缘由="", 根=None, 起毫=None):
    """land：把这一段铺进 记忆\轴\那天.md 和 记忆\轴.md（按键覆盖，不追加）。"""
    尾巴 = ["--session", str(会话 or ""), "--used", str(用量 or ""), "--reason", str(缘由 or "")]
    if 起毫 is not None:
        尾巴 += ["--start-ms", str(int(起毫))]
    elif str(起 or "").strip():
        尾巴.extend(["--start", str(起).strip()])
    return 跑("land", 尾巴, 根=根)


def 欠(度="判断不了", 起="", 会话="", 根=None, 起毫=None):
    """debt：写/更新一条欠账，给下一个我看。"""
    尾巴 = ["--session", str(会话 or ""), "--degree", str(度 or "判断不了")]
    if 起毫 is not None:
        尾巴 += ["--start-ms", str(int(起毫))]
    else:
        尾巴 += ["--start", str(起 or "")]
    return 跑("debt", 尾巴, 根=根)


def 标缺(会话="", 根=None, 起="", 起毫=None):
    """mark-missing：给机器看的记号（AXIS-MISSING），与欠账并存。

    2026-12-05 外审洞五：标缺也吃同一个固定目标——起毫 给了就标那一段（可以是旧段），
    不再默默标到当前段。
    """
    尾巴 = ["--session", str(会话 or "")]
    if 起毫 is not None:
        尾巴 += ["--start-ms", str(int(起毫))]
    elif str(起 or "").strip():
        尾巴 += ["--start", str(起).strip()]
    return 跑("mark-missing", 尾巴, 根=根)


def 装问人(f):
    """把「弹窗怎么问」交给主程序装（2026-11-14 02:35）。

    本间对外的口：主程序只认这一个名字，不伸手进 轴本体 摸 `_本体()`。
    给了 None 就拆掉；没装 = 没人点，绝不把没批当成批。
    """
    return _本体().装问人(f)


# ── 轴对账（2026-11-14 02:26 从 main.py 711-817 整段搬进来）────────────────────
# 搬的理由只有一个：这是写轴的事。收拾草稿、判齐、落盘、写结论，全是这一间的手艺；
# 主程序那边只该敲一下门（到点）然后读结论，不该自己拼草稿路、自己写状态文件
# （木木 02:11：主进程是唯一的口，模块只被调、只 return、只认登记表）。
import json  # noqa: E402 —— 只给这一段的轴状态读写用

_轴状态名 = "轴-本段.json"


def _重合度账路():
    """页匹配的监测账落在哪：状态目录下的 重合度账.jsonl（跟核段头那本同一本）。"""
    目录 = os.environ.get("ERXIA_STATE_DIR") or str(共用.调("状态"))
    return os.path.join(目录, "重合度账.jsonl")


def _记页重合度(天, 会话, 来源, 轴起, 轴止, 页起, 页止, 判):
    """把页匹配这一次的几何结果记进 重合度账（2026-12-07 龙娘第二轮 E-3）。

    判配对／记差异 保持纯函数不写盘，写账归这里（消费方）。
    去重只去「同证据重试」：天/会话/来源/四个端点/重合/类 全一样才跳；
    同档但偏移不同（重合值变了）照记——那正是要监测的东西。
    返回 "" 表示写成功（或同证据已记过）；写不进去返回原因，由调用方报出来，不静默。
    """
    try:
        行 = {
            "天": str(天 or ""),
            "会话": str(会话 or ""),
            "来源": 来源,
            "轴起": 轴起,
            "轴止": 轴止,
            "页起": 页起,
            "页止": 页止,
            "重合": (判 or {}).get("重合"),
            "判": "黄" if (判 or {}).get("黄") else ("绿" if (判 or {}).get("配") else "红"),
            "缘由": "兜底" if (判 or {}).get("兜底") else "比例",
            "类": (判 or {}).get("类") or "",
            "写于": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        路 = _重合度账路()
        os.makedirs(os.path.dirname(路), exist_ok=True)
        键 = ("天", "会话", "来源", "轴起", "轴止", "页起", "页止", "重合", "类")
        上次 = {}
        if os.path.exists(路):
            try:
                with open(路, encoding="utf-8") as f:
                    尾 = f.read().strip().splitlines()
                if 尾:
                    上次 = json.loads(尾[-1])
            except Exception:  # noqa: BLE001 —— 读不动就当没有上一笔
                上次 = {}
        if all(上次.get(k) == 行[k] for k in 键):
            return ""
        with open(路, "a", encoding="utf-8") as f:
            f.write(json.dumps(行, ensure_ascii=False) + "\n")
        return ""
    except Exception as e:  # noqa: BLE001
        return "写重合度账失败：%s" % e


def _轴状态路():
    """结论落在哪：默认问库的状态目录；测试时用 ERXIA_STATE_DIR 指到临时目录（不碰真账）。"""
    目录 = os.environ.get("ERXIA_STATE_DIR") or str(共用.调("状态"))
    return os.path.join(目录, _轴状态名)


def _轴草稿路(天, 根=None):
    """草稿（这一段写在哪）：工作区\\.dsh-switchman\\axis-work\\segments\\<天>.md。"""
    根 = 根 or str(共用.调("根"))
    return os.path.join(根, ".dsh-switchman", "axis-work", "segments", "%s.md" % 天)


def _草稿段起点行(行, 天, m):
    """草稿行 -> 绝对起秒（+08:00）；认不出回 None。

    没带日期前缀的按这一天算（同一份草稿里的同钟点就是同一天），带了就按它自己的日期。
    草稿的起可能只到分（sanitize 老格式），那就按那一分钟的 0 秒算——调用方同一套尺。
    """
    日 = (m.group("d1") or "").strip() or str(天)
    时 = str(m.group("s") or "")
    形 = "%Y-%m-%d %H:%M:%S" if 时.count(":") == 2 else "%Y-%m-%d %H:%M"
    try:
        return int(datetime.datetime.strptime((日 + " " + 时)[:len(形) + 4], 形)
                   .replace(tzinfo=_TZ).timestamp())
    except ValueError:
        return None


def 工作件认段(天, 起秒, 会话, 根=None):
    """在当天草稿（工作件）里认这一段：硬键只有「起秒 + 壳」，回 {"行","号"} 或 None。

    2026-11-27 22:41（木木拆的）：轴出生比刀早，号刀前就发在草稿上；正本要等落。
    所以「轴在不在」必须先问草稿——不然草稿明明有、正本还没落，页和门都答「没轴」，
    页就再领一个号，一段两个号。号空＝有轴没证，别当没轴。
    认行用 共用册\\轴门 那把 RE_LINE（带命名组、起能到秒）；本模块那把只认到分且不抓号。
    """
    壳 = str(会话 or "")[:8].lower()
    天字 = str(天 or "")[:10]
    if not 壳 or not 天字:
        return None
    try:
        要 = int(起秒)
    except (TypeError, ValueError):
        return None
    from 共用.册 import 轴门 as _轴门册
    for 行 in 工作件行们(天字, 根):
        m = _轴门册.RE_LINE.match(行)
        if not m or str(m.group("sid") or "")[:8].lower() != 壳:
            continue
        段起 = _草稿段起点行(行, 天字, m)
        if 段起 is None:
            continue
        # 到秒的必须同一秒；只到分的老格式按「同一分钟」认（草稿的起只到分，页头到秒）
        只到分 = str(m.group("s") or "").count(":") < 2
        if 段起 != 要 and not (只到分 and abs(段起 - 要) < 60):
            continue
        return {"行": 行, "号": (m.group("label") or "").strip().upper()}
    return None


def 工作件行们(天, 根=None):
    """当天草稿（工作件）里的段行，只读——给 页领号 数「号同源」用。

    2026-11-27 结构体检一号：页（册）原来直接 import 写轴、抠 `_轴草稿路` 读草稿——
    册翻模块的私件。现在收成这一个口：草稿是写轴的私件，谁要谁从门里要（共用.调）。
    口径跟那边一致：草稿不存在回空表（工作件是参考件，不是判据）；行口径跟正本一样走 RE_LINE。
    """
    路 = _轴草稿路(天, 根)
    if not os.path.isfile(路):
        return []
    return [行.rstrip("\r\n")
            for 行 in open(路, encoding="utf-8").read().splitlines()
            if RE_LINE.match(行)]


def _读轴状态():
    """读上一趟的结论。没这文件＝{}；文件坏了不许当空——把坏的留证、报出来。

    2026-12-01 全审第 3 步第 2 条：原来 OSError 和 ValueError 一起回 {}，坏掉的 JSON 于
    和「还没写过」长得一模一样，下一步就按「没有起点」重新开一段。现在坏了改名留证，
    并在返回值里塞一句 `_坏`，让上面知道这一趟是在瘸着走。
    """
    try:
        with open(_轴状态路(), encoding="utf-8") as f:
            值 = json.load(f)
        return 值 if isinstance(值, dict) else {"_坏": "轴状态不是对象，已当空的看"}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        坏 = {"_坏": "轴状态读不动（%s: %s）" % (type(e).__name__, e)}
        try:
            路 = _轴状态路()
            备 = 路 + ".bad-%s" % time.strftime("%Y%m%d-%H%M%S")
            os.replace(路, 备)
            坏["_坏件"] = 备
        except OSError:
            pass
        return 坏


def _写轴状态(值):
    """先写临时件、写满再换名。

    2026-12-01 全审第 3 步第 2 条：原来直接对目标 open("w")——那条路先截断再写，中途被杀就
    只剩半份 JSON，而读端又把它当「没写过」。换名是原子的，盘上永远是完整的一份。
    """
    路 = _轴状态路()
    os.makedirs(os.path.dirname(路), exist_ok=True)
    临时 = 路 + ".tmp"
    with open(临时, "w", encoding="utf-8", newline="\n") as f:
        json.dump(值, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(临时, 路)


def _轴起点(文):
    """sanitize 吐的 start=HH:MM[:SS]；拿不到就是「判不了这一段从哪儿起」。"""
    m = re.search(r"start=(\d{2}:\d{2}(?::\d{2})?)", 文 or "")
    return m.group(1) if m else ""


def _毫字(毫):
    """绝对毫秒 → HH:MM:SS（只做展示；认目标/查行仍用毫秒）。"""
    return datetime.datetime.fromtimestamp(int(毫) / 1000, _TZ).strftime("%H:%M:%S")


def 对账(根=None):
    """压缩前那一步：收拾草稿 → 判齐 → 齐了落盘（把 sanitize/check/land 合成一次）。

    2026-11-13 第一批（木木 10:43 定的「按钮收到屋里」）：宿主原来按名字点 sanitize、check、
    land、debt、mark-missing 五个动作，遥控器在门外就能一段段替你写轴。现在它只敲一下门，
    把「这一段是哪个会话、用了多少、是不是换壳」当料递进来（环境变量），干什么由这里定；
    结论写进 state\\轴-本段.json，宿主只读那个文件，不再点菜。
    什么时候洗：只在宿主说「这是压缩前第一下」（ERXIA_AXIS_FIRST=1）或者手里没有起点时洗。
    轮询每两秒敲一次门，洗太多遍会把刚写的那一行冲掉，还会把止漂到「现在」。
    根：默认问库；给了就认给的（测试拿临时根跑，不碰真正本）。
    """
    根 = 根 or str(共用.调("根"))
    会话 = os.environ.get("ERXIA_SESSION", "")
    用量 = os.environ.get("ERXIA_USED", "")
    缘由 = os.environ.get("ERXIA_AXIS_REASON", "")
    换壳 = os.environ.get("ERXIA_AXIS_SHELL") == "1"
    # 这一下是屋里自己按的（不是外面递进来的名字）：落盘那扇批号闸要的就是这个身份
    os.environ["ERXIA_AXIS_CALLER"] = "程序"
    天 = 共用.调("现在", "day")
    草稿 = _轴草稿路(天, 根)
    旧 = _读轴状态()
    坏话 = str(旧.get("_坏") or "")
    起 = 旧.get("起") if isinstance(旧.get("起"), str) else ""
    # 2026-12-05 外审洞二：状态文件里也存绝对起毫。起（钟点）从此只做展示，
    # 认目标、查行、区间一律用起毫，绝不再从 sanitize 的 stdout 把日期降回钟点。
    起毫 = 旧.get("起毫")
    if isinstance(起毫, bool) or not isinstance(起毫, int):
        起毫 = None
    # 2026-12-01 全审第 3 步第 2 条：旧起点得先问一句「你是我这一段的吗」。跨了天、换了会话，
    # 那根起点指的是另一天、另一个会话的段头；照用就会认到别人的段上（判成齐，或者按错的起点
    # 把这一段的草稿刷掉）。天和会话两样都对上才认，缺一样就当没有起点，让 sanitize 重新量。
    if (起 or 起毫 is not None) and (
            str(旧.get("天") or "") != str(天) or str(旧.get("会话") or "") != str(会话)):
        起, 起毫 = "", None
    if 起毫 is not None:
        起 = _毫字(起毫)
    _旧起有 = bool(起)      # 旧状态里有没有起点（不含这一趟刚从钟索引认出来的）
    第一下 = os.environ.get("ERXIA_AXIS_FIRST") == "1"
    # 2026-11-15 07:57（木木当场要求：别收进现场，直接把问题处理掉）：
    # 没有会话号就一个字都不许动草稿。原来空会话号照洗，sanitize 按空 sid 认行认不出，
    # 会把草稿里当天那行刷掉——07:55 我就这么把 07:09 那行刷没了，齐从 true 掉到 0。
    # 这一段判不了就从这儿退出去，让宿主看见「缺会话号」而不是看见一个假的「不齐」。
    if not 会话:
        try:
            mtime = os.path.getmtime(草稿)
        except OSError:
            mtime = 0
        值 = {
            "at": 共用.调("现在"),
            "天": 天,
            "起": 起,
            "齐": None,
            "码": 2,
            "缺": "没会话号：不收拾草稿、也不判齐（敲门的没把 ERXIA_SESSION 递进来）",
            "会话": "",
            "草稿mtime": mtime,
        }
        _写轴状态(值)
        return 值
    if 第一下:
        # 新一趟不许继承上一趟的起点：那一段早结账了，拿它去判齐会判到别的段上
        起, 起毫 = "", None
    # 2026-12-05 外审洞二：一次认定完整目标——还没有绝对起毫时问钟索引要（本壳上一把刀的起）。
    # 认到了就写进状态文件，后面几轮直接复用，不再每两秒重认一遍（也避免压缩中途刀界变化
    # 把目标漂到下一段）。sanitize/check/land/debt 全传 --start-ms；钟点只做展示，
    # 再也不从 sanitize 吐的 start=HH:MM:SS 里猜第二次（那一步会把日期降回钟点）。
    if 起毫 is None:
        try:
            _目 = _本体()._本段目标(根, 会话)
        except Exception:  # noqa: BLE001 —— 认不到走旧接口，不拿别的东西顶
            _目 = {}
        if _目.get("状态") == "已认" and _目.get("起"):
            起毫 = int(_目["起"])
            起 = _毫字(起毫)
    if 第一下 or not _旧起有:
        洗 = 刷(会话=会话, 用量=用量, 缘由=缘由, 根=根, 起毫=起毫)
        if 起毫 is None:
            起 = _轴起点(洗.get("出")) or 起
    try:
        mtime = os.path.getmtime(草稿)
    except OSError:
        mtime = 0
    if 起毫 is None and not 起:
        值 = {
            "at": 共用.调("现在"),
            "天": 天,
            "起": "",
            "齐": None,
            "缺": "没起点（判不了这一段从哪儿起）",
            "会话": 会话,
            "草稿mtime": mtime,
        }
        _写轴状态(值)
        return 值
    查得 = 查(起=起, 会话=会话, 根=根, 起毫=起毫)
    码 = 查得.get("码")
    齐 = 码 == 0 and "COMPLETE" in (查得.get("出") or "")
    落码 = None
    缺 = ""
    if 码 == 3:
        # 轴本体 自己崩了（AXIS-FAIL 被 跑 翻成码 3）。这时候「判不了齐」之外还有一层：
        # 崩多半出在落盘那几行，再叫一次 落 只是再崩一次，所以这里不落，只留欠账＋把话写清。
        欠(度="轴崩了", 起=起, 会话=会话, 根=根, 起毫=起毫)
        缺 = "轴这一趟自己崩了（AXIS-FAIL），判不了齐；别当这一段已经落地"
    elif 码 == 2:
        欠(度="判断不了", 起=起, 会话=会话, 根=根, 起毫=起毫)
        落码 = 落(起=起, 会话=会话, 用量=用量, 缘由=缘由, 根=根, 起毫=起毫).get("码")
        齐 = None
    elif 齐:
        落码 = 落(起=起, 会话=会话, 用量=用量, 缘由=缘由, 根=根, 起毫=起毫).get("码")
        # 2026-11-30 修（外审扩展第 1 条）：「草稿内容判齐」和「正本已经提交」是两件事。
        # 原来落盘失败也把 齐 留着，宿主看见 齐=true 就回 already-complete、不再看 落码。
        # 现在落码非零就把 齐 降成 None（＝不知道），并写清为什么，宿主那条路自然不放行。
        if 落码 not in (0, None):
            齐 = None
            缺 = "草稿齐了，但正本没落成（落码 %s）；原件还在，别当这一段已经落地" % (落码,)
    elif 换壳:
        # 换壳那条路不叫醒（旧会话马上归档，叫醒它只会和归档抢）：缺内容就记账再落
        标缺(会话=会话, 根=根, 起毫=起毫)
        欠(度="只有草稿没定稿", 起=起, 会话=会话, 根=根, 起毫=起毫)
        落码 = 落(起=起, 会话=会话, 用量=用量, 缘由=缘由, 根=根, 起毫=起毫).get("码")
    值 = {
        "at": 共用.调("现在"),
        "天": 天,
        "起": 起,
        "起毫": 起毫,
        "齐": 齐,
        "码": 码,
        "落码": 落码,
        "会话": 会话,
        "草稿mtime": mtime,
    }
    if 缺:
        值["缺"] = 缺
    if 坏话:
        # 上一趟的结论文件坏了（已改名留证）：这一趟是在瘸着走，得让读的人知道。
        值["状态坏了"] = 坏话
    _写轴状态(值)
    return 值


def 申请(动作, 编号="", 原话="", cwd=None):
    """批 / 驳 / 列 / 看 一张轴写入申请单，返回 (要说的话, 码)。

    # DECISION: 拆掉 轴申请.py 的命令行，功能并进本间 | when: 2026-11-14 02:47 | cause: 木木要「一个根、一个口」，不许模块里另开一扇命令行；入口只留主程序
    """
    from . import 轴本体
    return 轴本体.申请(动作, 编号=编号, 原话=原话, cwd=cwd)
