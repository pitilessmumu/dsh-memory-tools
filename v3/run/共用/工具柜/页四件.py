# coding: utf-8
# 页四件：分别验 切页 / 核页 / 抽片 / 摘原话 各自的契约，再把三份页跟 V2 旧\pages.py 逐字节对账
# 挂靠：不进运行链
"""工具：四块各自的活干得好不好，不验结构、只验产物。

跑法（工作区根下，走壳给环境）：
    python .dsh-switchman\\v3\\run\\共用\\工具柜\\壳.py 页四件.py

四块的判据（每条都打印「比的是什么、差在哪」）：
  切页：从段表挑一段真段（真末在后，优先跨零点），切进临时目录，拿**同一段的段表行**
        比这次切出来的页：页头里的号／起／止／会话对得上、跨零点两个日期都在、页名
        （目录名）的起止对得上、块时间落在段内；再切一遍必须是「已有」且一个字节不变。
        2026-11-18 第十五件：不再逐字节比老生产页——页头带号、止取真末以后，老页是旧口径，
        拿它当尺子只会一直报红。
  核页：拿生产页核一遍必须是绿（条数>0、逐条对上）；再把副本改一个字，
        必须变红且点出对不上的条——只会放行不会抓错的核页不算验过。
  抽片：拿真实 `记忆\\接力.md` + 真实页账，片根指到临时目录（生产里已经抽过，
        只有换空目录才走得到「写」这条路）；判三件事：块账不漏（会写+已有+没抽=块数）、
        每片正文等于块正文、重跑不覆盖。
  摘原话：拿真实会话日志，另写一份不调该模块的独立复算（同一条契约：最后一条人话），
        逐字段比原话/时间/序号/谁/答了没。

串起来那条：V2 的 pages.cut() 还在 `v3\\旧\\pages.py`，同一段、同一窗口各切一遍到临时目录，
三份逐字节比；对不上就指出差在哪一份、第几行。

不许造假通过：输入凑不出、旧产物不在、模块抛异常，一律记「没法验」并写清缺什么。
落盘只在 tempfile 建的临时目录里；本文件不进运行链，不 import 进正式代码。
"""
import datetime
import glob
import io
import json
import os
import re
import sys
import tempfile

# 本文件在 v3\run\共用\工具柜\ 下：往上第三层是 v3，第二层是 run。
_V3 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
_RUN = os.path.join(_V3, "run")
# 路径由 壳.py 给（2026-11-16）：这件自己不插 sys.path；跑法 `python 壳.py 页四件.py`。

import 共用  # noqa: E402
from 共用.册 import 轴 as 轴册  # noqa: E402
from 共用.册 import 抽片 as 抽片册  # noqa: E402
from 共用.册 import 路径 as 路径册  # noqa: E402
from 共用.册 import 接力 as 接力册  # noqa: E402
from 共用.册 import 段表 as 段表册  # noqa: E402
from 模块 import 切页, 核页, 抽片, 摘原话  # noqa: E402

# 里那三种灯
绿, 红, 没法验 = "绿", "红", "没法验"

# 起止认得出、同一天、不是弯段的候选（第一段就是 2026-11-12 那段真页）
候选 = [("2026-11-12", "09.40-10.45"), ("2026-11-14", "02.31-02.34")]


def _读(p):
    with open(p, "rb") as fh:
        return fh.read()


def _文本(p):
    return io.open(p, encoding="utf-8", newline="").read()


def _说(块, 灯, 行们):
    """一块的结论：绿/红/没法验 + 证据行。"""
    print("【%s】%s" % (块, 灯))
    for x in 行们:
        print("    " + x)


def _比字节(a, b):
    """逐字节比两份文本，回（同不同，一句证据）。"""
    ta, tb = _文本(a), _文本(b)
    if ta == tb:
        return True, "逐字节相同（%d 字）" % len(ta)
    la, lb = ta.split("\n"), tb.split("\n")
    首 = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
    return False, ("不同：行数 %d vs %d，首个不同在第 %d 行：A=%r B=%r"
                   % (len(la), len(lb), 首 + 1,
                      (la[首][:60] if 首 < len(la) else "<无>"),
                      (lb[首][:60] if 首 < len(lb) else "<无>")))


# ---------------------------------------------------------------- 找一段真段

def 选段():
    """挑一段「段表里有、生产页三份都在、裁弯判过不弯」的段。回 (天, 段名, 段那一行, 生产页目录)。

    2026-11-20：段改从段表.页表抄（一行一份页），不再读轴正本——页名/起止/会话都以页头为准，
    页还没切的天不在段表里，自然挑不到。段那一行照旧给出「段/号/起/止/会话」五个键
    （起止是带时区的 datetime，跟轴那一版同型），另带原样的「表行」。
    """
    for 天, 页名 in 候选:
        try:
            行们 = 段表册.页表(天=天)
        except Exception:                   # noqa: BLE001 —— 读不到就换下一个候选天
            continue
        行 = next((x for x in 行们 if (x.get("目录") or "") == 页名), None)
        if 行 is None or 行.get("起") is None or 行.get("止") is None:
            continue
        段 = {"段": 行["目录"], "号": 行.get("号") or "",
              "起": _毫秒刻(行["起"]), "止": _毫秒刻(行["止"]),
              "会话": (行.get("壳") or "").lower(), "表行": 行}
        页目录 = os.path.join(str(共用.调("记忆")), 天, 页名)
        if not all(os.path.isfile(os.path.join(页目录, "%s-%s.md" % (页名, 类)))
                   for 类 in ("对话", "思考", "接力")):
            continue
        return 天, 页名, 段, 页目录
    return None


# ---------------------------------------------------------------- 一、切页

def _毫秒刻(ms):
    return datetime.datetime.fromtimestamp(
        float(ms) / 1000, datetime.timezone(datetime.timedelta(hours=8)))


def 选段表行():
    """挑一段「轴上领到号、真末在后」的段；优先跨零点（把「两个日期都写全」真验到）。

    2026-11-18 第十五件：切页的段边界只认段表（时间）；页头的**号**只认轴行——
    号源不是「轴」的行页头那格是空的，拿它来验页头就等于拿空号比空号，验不出东西。
    2026-11-20：认号先问页，号源多一档「页」；那种行的页头**有**号，照样能验。
    """
    try:
        行们 = 段表册.表()
    except Exception as e:  # noqa: BLE001 —— 段表读不出来就照实说，不造假通过
        return None, "段表读不出来：%s: %s" % (type(e).__name__, e)
    好 = [r for r in 行们
          if r.get("号源") in ("页", "轴") and int(r.get("真末") or 0) > int(r["起"])]
    if not 好:
        return None, "段表里没有「轴上有号、真末在后」的段（一段都切不出正文、页头也没号可验），验不了页头"
    跨 = [r for r in 好
          if _毫秒刻(r["真末"]).date() != _毫秒刻(r["起"]).date()]
    return (跨[0] if 跨 else 好[-1]), ""


def 验切页(tmp):
    选, 为什么 = 选段表行()
    if 选 is None:
        return 没法验, [为什么]
    天, 壳 = 选["天"], 选["壳"][:8]
    起毫, 真末 = int(选["起"]), int(选["真末"])
    起刻, 止刻 = _毫秒刻(起毫), _毫秒刻(真末)
    跨日 = 止刻.date() != 起刻.date()
    起字, 应止 = 起刻.strftime("%H:%M:%S"), (
        止刻.strftime("%Y-%m-%d %H:%M:%S") if 跨日 else 止刻.strftime("%H:%M:%S"))
    段名应 = "%s-%s" % (起刻.strftime("%H.%M"), 止刻.strftime("%H.%M"))
    只这段 = 段名应   # 全名匹，别把「正好止在 22.57」的上一段也拉进来
    落 = os.path.join(tmp, "切")
    行 = ["输入：段表 %s %s %s–%s · 会话 %s（起 %d 毫秒，真末 %d 毫秒）"
          % (天, 选["号"], 起字, 应止, 壳, 起毫, 真末),
          "产物：%s" % 落,
          "比的是：同一段的段表行 ↔ 这次切出来的页（页头号/起/止/会话、页名起止、"
          "块时间在段内；不再逐字节比老页）"]
    try:
        果 = 切页.切一天(天, 只这一段=只这段, 落盘=落)
    except Exception as e:  # noqa: BLE001 —— 跑不起来就照实说
        return 没法验, 行 + ["跑不起来：%s: %s" % (type(e).__name__, e)]
    行.append("切了一天：段数 %d，切了几页 %d，问题 %r"
              % (果["几段"], 果["切了几页"], 果["问题"]))
    该段 = [x for x in 果["段"] if x.get("起") == 起字]
    if not 该段:
        return 红, 行 + ["没切出段表这一段（%s）：切出来的段是 %r"
                        % (段名应, [x.get("段") for x in 果["段"]])]
    段回 = 该段[0]
    页们 = [p for p in 果["页"] if p["段"] == 段回.get("段")]
    if len(页们) != 3:
        return 红, 行 + ["契约破了：一段应出三份页，实际 %d（%s）" % (len(页们), 段回.get("段"))]
    对话 = next((p for p in 页们 if p["类"] == "对话"), None)
    if not 对话 or not os.path.isfile(对话["文件"]):
        return 红, 行 + ["对话页没落盘（%s）" % (对话 or {}).get("文件")]
    坏 = []

    # 一、页头：号 / 日期 / 起 / 止 / 会话，逐项跟段表那一行对
    try:
        首行 = io.open(对话["文件"], encoding="utf-8").readline().rstrip("\r\n")
    except OSError as e:
        首行 = ""
        坏.append("页头：对话页读不回来（%s）" % e)
    行.append("页头：%s" % 首行)
    群 = 首行.split(" · 会话 ")
    会话字 = 群[1] if len(群) == 2 else ""
    左 = 群[0].split(" ")
    if len(群) != 2:
        坏.append("页头：没有「· 会话」那一格")
    if len(左) < 3:
        坏.append("页头：日期／段号／起止三格不全")
    else:
        日字, 号字, 时段 = 左[0], 左[1], " ".join(左[2:])
        号应, 止字 = 选["号"], ""
        起字实, _, 止字 = 时段.partition("–")
        if 日字 != 天:
            坏.append("页头日期：是 %r，段表归 %s" % (日字, 天))
        if 号字 != 号应:
            坏.append("页头段号：是 %r，段表那一行是 %r" % (号字, 号应))
        if 起字实 != 起字:
            坏.append("页头起点：是 %r，段表是 %r" % (起字实, 起字))
        if 会话字 != 壳:
            坏.append("页头会话：是 %r，段表那一行是 %r" % (会话字, 壳))
        if 止字 != 应止:
            坏.append("页头止点：是 %r，段表真末是 %r%s"
                      % (止字, 应止, "（跨零点两个日期都要写全）" if 跨日 else ""))
        if 跨日 and not re.match(r"^\d{4}-\d{2}-\d{2}\s", 止字):
            坏.append("跨零点：止那一半没写全日期（%r，应该写成「YYYY-MM-DD HH:MM:SS」）" % 止字)
        if not 跨日 and "-" in 止字:
            坏.append("页头止点：没跨零点却写成了 %r" % 止字)

    # 二、页名（目录名）：起止跟段表对得上（撞名会补 -<会话号>，那是允许的）
    目录名 = os.path.basename(os.path.dirname(对话["文件"]))
    if 目录名 not in (段名应, "%s-%s" % (段名应, 壳)):
        坏.append("页名（目录名）：是 %r，按段表起止应为 %r" % (目录名, 段名应))
    if 段回.get("止") != 止刻.strftime("%H:%M:%S"):
        坏.append("返回的段止：是 %r，段表真末是 %r"
                  % (段回.get("止"), 止刻.strftime("%H:%M:%S")))

    # 三、块时间在段内（对话页每条正文头 [HH:MM:SS]，跨零点按连续数轴算）
    起秒 = 起刻.hour * 3600 + 起刻.minute * 60 + 起刻.second
    止秒 = (止刻.hour * 3600 + 止刻.minute * 60 + 止刻.second) + (86400 if 跨日 else 0)
    块时们 = re.findall(r"\[(\d{2}):(\d{2}):(\d{2})\]", _文本(对话["文件"]))
    if not 块时们:
        坏.append("块时间：对话页里一个 [HH:MM:SS] 都没找到，验不了「块在段内」")
    出 = []
    for 时, 分, 秒 in 块时们:
        t = int(时) * 3600 + int(分) * 60 + int(秒)
        if 跨日 and t < 起秒:
            t += 86400
        if t < 起秒 or t > 止秒:
            出.append("%s:%s:%s" % (时, 分, 秒))
    if 出:
        坏.append("块时间：%d 处不在段内（%s），段是 %s–%s"
                  % (len(出), "、".join(sorted(set(出))[:5]), 起字, 应止))
    行.append("块时间：%d 处，全在 %s–%s 之内" % (len(块时们), 起字, 应止))

    # 四、页本身：三份都落了、返回字数跟文件一致、首次切应为「写了」
    for p in 页们:
        if not os.path.isfile(p["文件"]):
            坏.append("%s：没落盘" % p["类"])
            continue
        if p["写"] != "写了":
            坏.append("%s：首次切应为「写了」，实际 %r" % (p["类"], p["写"]))
        if p["字"] != len(_文本(p["文件"])):
            坏.append("%s：返回字数 %d 跟文件 %d 不符"
                      % (p["类"], p["字"], len(_文本(p["文件"]))))
    行.append("三份页：%s" % "、".join(
        "%s %d 字（%s）" % (p["类"], p["字"], p["写"]) for p in 页们))

    # 再切一遍：只写不盖（验的是这次切的产物，不碰老页）
    前 = {p["类"]: _读(p["文件"]) for p in 页们}
    try:
        果2 = 切页.切一天(天, 只这一段=只这段, 落盘=落)
    except Exception as e:  # noqa: BLE001
        return 红, 行 + ["第二遍切不起来：%s: %s" % (type(e).__name__, e)]
    二段 = [x for x in 果2["段"] if x.get("起") == 起字]
    二页 = [p for p in 果2["页"] if 二段 and p["段"] == 二段[0].get("段")]
    坏2 = []
    if len(二页) != 3:
        坏2.append("第二遍：应出三份页，实际 %d" % len(二页))
    for p in 二页:
        if p["写"] != "已有":
            坏2.append("第二遍 %s：应报「已有」，实际 %r" % (p["类"], p["写"]))
        elif _读(p["文件"]) != 前.get(p["类"]):
            坏2.append("第二遍 %s：字节被改了（只写不盖破了）" % p["类"])
    坏 += 坏2
    行.append("第二遍：三份都报「已有」且字节不变" if not 坏2 else "第二遍有问题，见下")
    坏 = ["%s %s：%s" % (天, 段名应, x) for x in 坏]   # 报清「哪一段、哪一项、差在哪」
    return (红 if 坏 else 绿), 行 + (坏 or ["判据：页头和页名跟段表那一行对得上、"
                                          "跨零点两日期都在、块时间在段内、只写不盖，全过"])


# ---------------------------------------------------------------- 二、核页

def _改一字(页目录, 副本):
    """把对话页第一条正文改一个字，返回改在第几行。改不动就抛。"""
    os.makedirs(副本, exist_ok=True)
    for f in glob.glob(os.path.join(glob.escape(页目录), "*.md")):
        with open(f, "rb") as src, open(os.path.join(副本, os.path.basename(f)), "wb") as dst:
            dst.write(src.read())
    对话 = glob.glob(os.path.join(glob.escape(副本), "*-对话.md"))[0]
    行们 = _文本(对话).split("\n")
    见到头 = False
    for i, ln in enumerate(行们):
        s = ln.strip()
        if not 见到头:
            # 页头、说明都在这之前；第一条 **…[HH:MM:SS]** 才是正文的开始
            见到头 = bool(__import__("re").match(r"^\*\*.*?\[\d{2}:\d{2}:\d{2}\]\*\*$", s))
            continue
        if len(s) >= 20 and not s.startswith(("**", "[", "---", "附：", "|")):
            行们[i] = ln + "（改）"
            with io.open(对话, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("\n".join(行们))
            return i + 1
    raise ValueError("对话页里找不到可改的正文行")


def 验核页(tmp):
    选 = 选段()
    if 选 is None:
        return 没法验, ["没有可核的生产页（轴里找不到三份齐的段）"]
    天, 页名, 段, 生 = 选
    账 = os.path.join(tmp, "核", "页账.json")
    行 = ["输入：天=%s 段=%s 页根=%s 会话日志根=%s"
          % (天, 页名, os.path.dirname(生), 路径册.会话()),
          "产物：页账 %s（临时，不写 state\\页账.json）" % 账,
          "比的是：生产页每条正文 vs 会话日志原文（逐条包含）"]
    try:
        正 = 核页.核(天=天, 段=页名, 页根=os.path.dirname(生), 账=账, 记账=True)
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["跑不起来：%s: %s" % (type(e).__name__, e)]
    页 = 正["页"][0]
    行.append("正例：齐=%r 条=%d 对=%d 原文源=%r 原文条数=%d"
              % (正["齐"], 页["条"], 页["对"], 页["原文源"], 页["原文条数"]))
    坏 = []
    if not 正["齐"]:
        坏.append("生产页核不过：%r" % (正["问题"],))
    if 页["条"] <= 0:
        坏.append("对话页条数为 0")
    if 页["对"] != 页["条"]:
        坏.append("只有 %d/%d 条对上" % (页["对"], 页["条"]))
    if 页["原文源"] not in ("会话日志", "events 归档", "events 归档（会话日志读不出来时的退路）"):
        坏.append("没读到原文（原文源=%r 备注=%r）" % (页["原文源"], 页["原文备注"]))
    if not os.path.isfile(账):
        坏.append("记账=True 但页账没落盘")
    else:
        记 = json.load(io.open(账, encoding="utf-8"))
        键 = "%s|%s" % (天, 页名)
        if 键 not in 记.get("records", {}):
            坏.append("页账里没有键 %s" % 键)
    # 负例：改一个字，必须抓出来
    副本 = os.path.join(tmp, "核", "坏页")
    try:
        _改一字(生, 副本)
    except Exception as e:  # noqa: BLE001
        return 暂时(行 + ["负例做不出来：%s: %s" % (type(e).__name__, e)])
    try:
        负 = 核页.核一页(副本)
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["负例跑不起来：%s: %s" % (type(e).__name__, e)]
    行.append("负例（改一字）：齐=%r 对=%d/%d 对不上 %d 条"
              % (负["齐"], 负["对"], 负["条"], len(负["对不上"])))
    if 负["齐"]:
        坏.append("改了字还判绿——核页抓不住错字")
    if 负["对"] >= 负["条"]:
        坏.append("改字后仍全部对上")
    if not 负["对不上"]:
        坏.append("改字后没点出哪条对不上")
    return (红 if 坏 else 绿), 行 + (坏 or ["判据：正例全绿、负例必红，两条都过"])


def 暂时(行们):
    """负例做不出来时用：这不是绿也不是红，是缺料。"""
    return 没法验, 行们


# ---------------------------------------------------------------- 三、抽片

def _块文(块):
    return "\n".join(块["正文"]).strip()


def 验抽片(tmp):
    接力 = os.path.join(str(共用.调("记忆")), "接力.md")
    账 = os.path.join(str(共用.调("状态")), "journal.jsonl")
    片根 = os.path.join(tmp, "片")
    生产根 = str(接力册._根())
    行 = ["输入：接力=%s（%d 条模型块）" % (接力, len(抽片册.模型块(接力)) if os.path.isfile(接力) else -1),
          "输入：页账=%s（%d 个段）" % (账, len(抽片册.页账(账))),
          "产物：片根=%s（临时，用 RELAY_ROOT 改道；不写 %s）" % (片根, 生产根)]
    if not os.path.isfile(接力):
        return 没法验, 行 + ["接力.md 不在，没有块可抽"]
    坏 = []
    try:
        块们 = 抽片册.模型块(接力)
        生产前 = sorted((k, os.path.getsize(p)) for k, p in 接力册.全部片())
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["跑不起来：%s: %s" % (type(e).__name__, e)]
    # 先验 片根 这个参数：文档说它「只给测试改」，那就该改得动
    旧 = os.environ.pop("RELAY_ROOT", None)
    try:
        try:
            试探 = 抽片.抽一遍(接力=接力, 账=账, 片根=os.path.join(tmp, "片-试探"), dry=True)
            会写 = len(试探["会写"])
        except Exception as e:  # noqa: BLE001
            return 没法验, 行 + ["片根试探跑不起来：%s: %s" % (type(e).__name__, e)]
        行.append("片根参数：传空目录后 dry 会写 %d、已有 %d（该像空片根：会写>0、已有=0）"
                  % (会写, len(试探["已有"])))
        if 会写 == 0:
            坏.append("片根 参数是死的：传了空目录仍去读 %s（已有 %d），文档写的「只给测试改」不成立；"
                      "实际只有环境变量 RELAY_ROOT 能改道" % (生产根, len(试探["已有"])))
    finally:
        if 旧 is not None:
            os.environ["RELAY_ROOT"] = 旧
    # 用文档承认的开关 RELAY_ROOT 真跑一遍（这一段不碰生产根）
    os.environ["RELAY_ROOT"] = 片根
    try:
        dry = 抽片.抽一遍(接力=接力, 账=账, dry=True)
        行.append("dry（RELAY_ROOT=临时）：会写 %d 片、已有 %d、没抽 %d；块数 %d"
                  % (len(dry["会写"]), len(dry["已有"]), len(dry["没抽"]), len(块们)))
        if dry["几片"] != len(dry["会写"]):
            坏.append("dry 回几片=%d 但会写=%d" % (dry["几片"], len(dry["会写"])))
        if len(dry["会写"]) + len(dry["已有"]) + len(dry["没抽"]) != len(块们):
            坏.append("块账对不上：会写+已有+没抽=%d，块数=%d"
                      % (len(dry["会写"]) + len(dry["已有"]) + len(dry["没抽"]), len(块们)))
        if any(not str(x[1]).strip() for x in dry["没抽"]):
            坏.append("有块被丢进「没抽」却没写原因")
        if not dry["会写"]:
            return 没法验, 行 + ["临时片根下没有可写的片（会写=0），正向路径没输入"]
        一 = 抽片.抽一遍(接力=接力, 账=账, dry=False)
    except Exception as e:  # noqa: BLE001
        os.environ.pop("RELAY_ROOT", None)
        return 红, 行 + ["真抽跑不起来：%s: %s" % (type(e).__name__, e)]
    finally:
        pass
    行.append("真跑：写了 %d 片、已有 %d、没抽 %d（写+已有 应等于 dry 的会写 %d）"
              % (len(一["写"]), len(一["已有"]), len(一["没抽"]), len(dry["会写"])))
    if len(一["写"]) + len(一["已有"]) != len(dry["会写"]):
        坏.append("真跑 写+已有=%d，dry 说会写 %d（块被吞了或有块重复写）"
                  % (len(一["写"]) + len(一["已有"]), len(dry["会写"])))
    从标题 = {}
    for b in 块们:
        从标题.setdefault(b["标题"], []).append(b)
    for 键, 路 in 一["写"]:
        if not os.path.isfile(路):
            坏.append("%s 没落盘：%s" % (键, 路))
            continue
        # 片由 relay.写片 用 Path.write_text 写，Windows 上换行是 CRLF；比内容时归一
        文 = _文本(路).replace("\r\n", "\n")
        首 = 文.split("\n", 1)[0]
        题 = 首[3:].strip() if 首.startswith("## ") else ""
        if not any(文 == "## %s\n\n%s\n" % (b["标题"], _块文(b))
                   for b in 从标题.get(题, [])):
            坏.append("%s 的片正文跟接力.md 同名块不是逐字相等（题=%r）" % (键, 题))
    # 重跑不覆盖
    前 = {路: _读(路) for _, 路 in 一["写"]}
    try:
        二 = 抽片.抽一遍(接力=接力, 账=账, dry=False)
    except Exception as e:  # noqa: BLE001
        os.environ.pop("RELAY_ROOT", None)
        return 红, 行 + ["第二遍抽不起来：%s: %s" % (type(e).__name__, e)]
    行.append("重跑：写了 %d、已有 %d" % (len(二["写"]), len(二["已有"])))
    if 二["写"]:
        坏.append("重跑还写了 %d 片（先到先得破了）" % len(二["写"]))
    if len(二["已有"]) < len(一["写"]):
        坏.append("重跑已有 %d < 首跑写了 %d" % (len(二["已有"]), len(一["写"])))
    for 路, 旧字节 in 前.items():
        if _读(路) != 旧字节:
            坏.append("%s 被重跑覆盖" % os.path.basename(路))
    os.environ.pop("RELAY_ROOT", None)
    # 生产根一个字节没动（这段本来就不许借验抽片去写生产）
    产后 = sorted((k, os.path.getsize(p)) for k, p in 接力册.全部片())
    if 产后 != 生产前:
        坏.append("生产片根被动了：%d 片 -> %d 片" % (len(生产前), len(产后)))
    行.append("生产根：%d 片，验完仍是 %d 片（没动）" % (len(生产前), len(产后)))
    return (红 if 坏 else 绿), 行 + (坏 or ["判据：块账不漏、片正文=块正文、重跑不覆盖、生产根没动，四条都过"])


# ---------------------------------------------------------------- 四、摘原话

人话类 = ("user", "dictation")
程序前缀 = ("[SWITCHMAN:", "[程序]", "Background subagent")


def _是人话(kind, 文):
    """独立复算用的判据：跟模块同一条契约，但不调它（四条口径抄自 册\归属.py 的说明）。"""
    if kind not in 人话类 or not 文:
        return False
    t = 文.lstrip()
    if any(t.startswith(p) for p in 程序前缀):
        return False
    首 = t.splitlines()[0].strip()
    if 首.startswith("【") and 首.endswith("】"):
        return False
    if t.startswith("你是二夏，接着"):
        return False
    return True


def 验摘原话(tmp):
    import zstandard as zstd
    路 = 摘原话.找日志("aef2fa70")
    行 = ["输入：日志=%s" % 路, "产物：摘() 的返回值（不落盘）",
          "比的是：模块摘的「最后一条人话」vs 本文件按同一条契约独立复算的一份"]
    try:
        果 = 摘原话.摘(会话号="aef2fa70")
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["跑不起来：%s: %s" % (type(e).__name__, e)]
    # 独立复算
    最后 = None
    答了 = False
    with open(路, "rb") as fh:
        with zstd.ZstdDecompressor().stream_reader(fh) as rd:
            for 行号, ln in enumerate(io.TextIOWrapper(rd, encoding="utf-8", errors="replace"), 1):
                if not ln.strip():
                    continue
                try:
                    o = json.loads(ln)
                except Exception:
                    continue
                if not isinstance(o, dict):
                    continue
                t = o.get("type")
                d = o.get("data") or {}
                if t == "user/message":
                    文 = "".join(p.get("text") or "" for p in (d.get("content") or [])
                                if isinstance(p, dict) and p.get("type") == "text")
                    kind = (d.get("source") or {}).get("kind") or ""
                    if _是人话(kind, 文.strip()):
                        最后 = {"文": 文.strip(), "seq": o.get("seq"), "time": o.get("time"), "行": 行号}
                        答了 = False
                elif t == "assistant/message" and 最后 is not None:
                    for p in ((d.get("message") or {}).get("content") or []):
                        if isinstance(p, dict) and p.get("type") == "text" and (p.get("text") or "").strip():
                            答了 = True
                            break
    if 最后 is None:
        return 没法验, 行 + ["日志里独立复算也找不到人话，没有可比的基准"]
    时 = datetime.datetime.fromtimestamp((最后["time"] or 0) / 1000).strftime("%H:%M:%S")
    行.append("复算：行 %d seq %s 时间 %s 答了没=%r 原话头 %r"
              % (最后["行"], 最后["seq"], 时, 答了, 最后["文"][:40]))
    行.append("模块：%s seq %s 时间 %s 答了没=%r 原话头 %r"
              % (果["在哪"], 果["序号"], 果["时间"], 果["答了没"], 果["原话"][:40]))
    坏 = []
    if 果["原话"] != 最后["文"][:2000]:
        坏.append("原话不同：模块 %r… / 复算 %r…" % (果["原话"][:60], 最后["文"][:60]))
    if 果["序号"] != 最后["seq"]:
        坏.append("序号不同：%r vs %r" % (果["序号"], 最后["seq"]))
    if 果["时间"] != 时:
        坏.append("时间不同：%r vs %r" % (果["时间"], 时))
    if bool(果["答了没"]) != 答了:
        坏.append("答了没不同：%r vs %r" % (果["答了没"], 答了))
    if 果["谁"] not in ("打的", "说的"):
        坏.append("谁=%r 不是「打的/说的」" % (果["谁"],))
    return (红 if 坏 else 绿), 行 + (坏 or ["判据：五个字段跟独立复算全同"])


# ---------------------------------------------------------------- 五、跟 V2 串起来

def _载V2():
    import importlib.util
    路 = os.path.join(_V3, "旧", "pages.py")
    if not os.path.isfile(路):
        raise FileNotFoundError("V2 本体不在：%s" % 路)
    spec = importlib.util.spec_from_file_location("页四件_旧pages", 路)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _跨零点会判弯(起, 止, 分钟, 上限):
    """V2.cut 除 judge_page 外还有一支会自己判弯：跨零点且总长超过 CROSS_LIMIT。

    预判若只看 judge_page，就会漏掉这一支；切的时候它照样把整批写进真排异库。
    返回 True = 这一趟不能拿「预判不弯」去切。
    """
    return bool(起.date() != 止.date() and 分钟 is not None and 分钟 > 上限)


def _判一次就切(V2, 页键, 切):
    """把 V2.cut 内部那次判弯钉死成刚算出的预判，再让它切（切完原样放回）。

    预判和执行原来是两段：先 judge_page 看一眼「不弯」，隔几行 V2.cut 又自己判一次；
    中间页／钟可能被别人改了，cut 就会按新结论把整批写进真排异库——预判等于作废。
    这里让 cut 看到的那次判弯就是预判结果，两段用的是同一份结论（2026-12-03 全审第 63 条第 2 条）。
    """
    原 = V2._弯管.judge_page
    V2._弯管.judge_page = lambda *_a, **_k: (页键, "")
    try:
        return 切()
    finally:
        V2._弯管.judge_page = 原


def 验链(tmp):
    选 = 选段()
    if 选 is None:
        return 没法验, ["没有可比的段"]
    天, 页名, 段, 生 = 选
    起, 止, 号 = 段["起"], 段["止"], 段["会话"]
    行 = ["输入：天=%s 段=%s 会话=%s 起止=%s→%s（跟轴正本一致，带秒）"
          % (天, 页名, 号, 起.strftime("%H:%M:%S"), 止.strftime("%H:%M:%S"))]
    try:
        V2 = _载V2()
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["V2 旧件载不进来：%s: %s" % (type(e).__name__, e)]
    # 先确认这段不弯——V2 判弯会把整批写进 记忆\轴\排异，那一步绝不能碰真账。
    # 预判也要把 V2.cut 自己那条「跨零点长段」算进来，否则切的时候会绕开预判。
    段字 = "%s-%s" % (起.strftime("%H:%M"), 止.strftime("%H:%M"))
    try:
        import 弯管
        预判键, 弯因 = 弯管.judge_page(天, 号, 段字)
        分钟 = 弯管.span_minutes(段字)
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["判弯判不起来，不敢跑 V2（怕它往真排异库写）：%s: %s" % (type(e).__name__, e)]
    if 弯因:
        return 没法验, 行 + ["这一段 V2 判弯（%s），跑它会往真排异库写，跳过" % 弯因]
    if _跨零点会判弯(起, 止, 分钟, V2.CROSS_LIMIT):
        return 没法验, 行 + ["这一段跨零点且超过 %d 分钟（%s 分钟）：V2.cut 还会自己判弯，"
                            "预判和切不是同一份结论，跳过" % (V2.CROSS_LIMIT, 分钟)]
    v2根 = os.path.join(tmp, "链", "v2")
    v3根 = os.path.join(tmp, "链", "v3")
    行 += ["产物A：V2 cut() → %s" % v2根, "产物B：V3 切一段(含止=False) → %s" % v3根]
    try:
        r2 = _判一次就切(V2, 预判键, lambda: V2.cut(号, 起, 止, out_dir=v2根))
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["V2 cut 跑不起来：%s: %s" % (type(e).__name__, e)]
    if r2.get("kind") != V2.KIND_OK:
        return 没法验, 行 + ["V2 这趟不是「成了」而是 %r：%s" % (r2.get("kind"), r2.get("skipped") or r2.get("bent"))]
    行.append("V2：kind=%s 记录 %d 条（对话 %d / 思考 %d / 接力块 %d / 附表 %d）"
              % (r2["kind"], r2["rows"], r2["dialog"], r2["think"], r2["relay"], r2["other"]))
    try:
        r3 = 切页.切一段(天, 号, 起.strftime("%H:%M:%S"), 止.strftime("%H:%M:%S"),
                        落盘=v3根, 含止=False)
    except Exception as e:  # noqa: BLE001
        return 没法验, 行 + ["V3 切一段跑不起来：%s: %s" % (type(e).__name__, e)]
    行.append("V3：记录 %d 条（对话 %d / 思考 %d / 接力块 %d / 非木木 %d）"
              % (r3["记录"], r3["对话条"], r3["思考块"], r3["接力块"], r3["非木木来源"]))
    差, 同 = [], []
    for 类 in ("对话", "思考", "接力"):
        a = os.path.join(v2根, "%s-%s.md" % (页名, 类))
        b = os.path.join(v3根, 天, 页名, "%s-%s.md" % (页名, 类))
        if not (os.path.isfile(a) and os.path.isfile(b)):
            差.append("%s：有一边没落盘（V2=%r V3=%r）" % (类, os.path.isfile(a), os.path.isfile(b)))
            continue
        同一, 证 = _比字节(a, b)
        if 同一:
            同.append(类)
            行.append("%s：%s" % (类, 证))
            continue
        行.append("%s：%s" % (类, 证))
        # 说清差在哪一步
        if 类 == "对话":
            主2 = _文本(a).split("\n---\n")[0].rstrip("\n")
            主3 = _文本(b).rstrip("\n")
            差.append("对话：%s" % ("正文（原话）逐字节相同，差在 V2 后面多挂了一张「非木木来源」附表（%d 行）"
                                 % (len(_文本(a).split("\n")) - len(主2.split("\n")))
                                 if 主2 == 主3 else "正文本身就不同（原话区也不一致）"))
        elif 类 == "思考":
            l2, l3 = _文本(a).split("\n"), _文本(b).split("\n")
            不同行 = [i + 1 for i, (x, y) in enumerate(zip(l2, l3)) if x != y]
            差.append("思考：%s" % ("正文逐字节相同，只差第 %s 行（说明行换了说法）" % 不同行
                                 if 不同行 == [3] else "不同行：%s" % 不同行[:5]))
        else:
            差.append("接力：整份不同——V2 从 记忆\\接力.md 抠标题落在段内的块（这趟 %d 块），"
                      "V3 从 场地\\handover 挑「不晚于段末+2分钟」的最新交接文档（这趟 %d 块）"
                      % (r2["relay"], r3["接力块"]))
    if 差:
        return 红, 行 + ["对不上。差在哪："] + 差
    return 绿, 行 + ["三份逐字节全同（%s），跟 V2 等价" % "、".join(同)]


# ---------------------------------------------------------------- 汇总

def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    tmp = tempfile.mkdtemp(prefix="页四件-")
    print("临时目录：%s（验完不删，留着看）" % tmp)
    print("=" * 78)
    结果 = []
    for 名, 函 in (("切页", 验切页), ("核页", 验核页), ("抽片", 验抽片),
                   ("摘原话", 验摘原话), ("串起来 vs V2", 验链)):
        try:
            灯, 行 = 函(tmp)
        except Exception as e:  # noqa: BLE001 —— 工具自己崩了也不许冒充结论
            灯, 行 = 没法验, ["工具自己抛了：%s: %s" % (type(e).__name__, e)]
        _说(名, 灯, 行)
        结果.append((名, 灯))
        print("-" * 78)
    print("四块：")
    for 名, 灯 in 结果:
        print("  %s：%s" % (名, 灯))
    链 = dict(结果).get("串起来 vs V2")
    print("四块串起来跟 V2 对不对得上：%s" % {
        绿: "对得上", 红: "对不上（差在哪见上）", 没法验: "没法验（缺什么见上）"}.get(链, "没法验"))
    if any(灯 == 红 for _, 灯 in 结果):
        return 1
    if any(灯 == 没法验 for _, 灯 in 结果):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
