# coding: utf-8
"""点头页：把 state\\点头页.json 渲染成那张「要你点头的事」的页（只 return，不 print）。

搬自 V2 下架区 ``run-已下架-20261114\\点头页.py``，只搬两件：``--生成`` 和 ``--自检``。
``--判`` 不搬：判据真跑那件事归 ``共用\\工具柜\\尺五-通电.py``（它本来就在真跑），
这一间一条判据都不跑，也不许偷偷跑一遍。

V2 那三样口径一行没改：
  判据三种形状 {"类型":"文件在","路径":...} / {"类型":"文本命中","路径":...,"文本":...} /
  {"类型":"命令","命令":...,"期望码":0}
  判据为 null 的条目：标了「等你点头」= 待你点头，没标 = 未接判据；两种都不当落地。
  号只增不改，缺的号必须落在注销表里（写死那张 ∪ state\\点头页-作废.json），注销号不许复用。

跟 V2 唯一一处硬分别：**结论从尺五盘上的账里读**。
尺五每跑一趟往 ``state\\尺五\\结果-<天>-<时>.json`` 落一份逐条结果（号／结论／说明／原话／用时），
这一间只拿最新那份说话。尺五没跑过、或者那趟没跑到这一条，页面上照实写「未跑判据」——
这是「没验过」，不是「落地」，也不是「没落地」。

对外六个名字：
  读条目()  条目表
  读点头()  他点过头的账
  读作废()  划号的账（注销表另一半）
  读尺五()  尺五最新那份结果账
  自检()    内置断言：号唯一、缺号都在注销表、判据形状合法、页面写得出
  生成()    渲染并落邮箱一处（inbox\\二夏文档；2026-11-16 起不留工作区副本）
"""
import hashlib
import json
import os
from datetime import datetime

from 共用.册 import 路径

判据类型集 = ("文件在", "文本命中", "命令")

# 结论一共十档，一条只落一档（页面上的汇总必须正好把每一条兜住）。
结论序 = ("落地", "没落地", "没验内容", "跳过", "没跑到", "未跑判据",
         "待你点头", "已点头", "未接判据", "过期")

# V2 原件里那张写死的注销表，一行不改搬过来（V2 下架区 点头页.py:492）：
# 10／23／53／54／58／62 是 11-12 07:23 木木放行后真删的；63–68 是 05:55 重排腾空后跳过的；
# 15 是 11-13 23:06 划掉的（那条自己写着「已核销，不用答」）。
写死注销号 = frozenset({10, 15, 23, 53, 54, 58, 62, 63, 64, 65, 66, 67, 68})


# ── 读 ───────────────────────────────────────────────────────────────
def 读条目():
    """条目表：回 {"成","错","条目","说明"}。路径问册，不自己拼。"""
    路 = os.fspath(路径.点头页条目())
    try:
        with open(路, "r", encoding="utf-8") as f:
            全 = json.load(f)
    except OSError as e:
        return {"成": False, "错": "条目表读不动（%s）：%s" % (路, e), "条目": [], "说明": ""}
    except ValueError as e:
        return {"成": False, "错": "条目表不是好 JSON（%s）：%s" % (路, e), "条目": [], "说明": ""}
    条目 = 全.get("条目") if isinstance(全, dict) else None
    if not isinstance(条目, list):
        return {"成": False, "错": "条目表里没有「条目」那张表：%s" % 路, "条目": [], "说明": ""}
    return {"成": True, "错": "", "条目": 条目, "说明": str(全.get("说明") or "")}


def _读点头详():
    """读点头账，连「读坏了」一起报：回 ({号: {...}}, 错)。错为空 = 真读到了，或真没建账。

    2026-12-01 全审第27步第2条：原来 读点头() 把「文件不在」和「读不动／不是好 JSON」
    都回 {}，页面照常生成，「账坏了」看起来就是「没人点头」。这里把两种分开；
    对外的 读点头() 签名和返回结构一个字不动，生成／自检 改用这个报错。
    """
    路 = os.fspath(路径.点头页点头())
    if not os.path.isfile(路):
        return {}, ""
    try:
        with open(路, "r", encoding="utf-8") as f:
            账 = json.load(f)
    except OSError as e:
        return {}, "点头账读不动（%s）：%s" % (路, e)
    except ValueError as e:
        return {}, "点头账不是好 JSON（%s）：%s" % (路, e)
    if not isinstance(账, dict):
        return {}, "点头账不是一张对象表（%s）" % 路
    return 账, ""


def 读点头():
    """他点过头的账：{号字符串: {"点头","原话","何时"…}}。账不在或读坏了都回 {}，不报错。

    （要分清「没建账」和「读坏了」用 _读点头详。）
    """
    return _读点头详()[0]


def 读作废():
    """划号的账：回 {"成","错","在","号","条"}。

    在不在要如实报（页面上不写，但门那一层要说给人听）：不在就是不在，不替它造一份。
    """
    路 = os.fspath(路径.点头页作废())
    果 = {"成": True, "错": "", "在": os.path.isfile(路), "号": set(), "条": 0}
    if not 果["在"]:
        return 果
    try:
        with open(路, "r", encoding="utf-8") as f:
            账 = json.load(f)
    except OSError as e:
        return dict(果, 成=False, 错="作废账读不动（%s）：%s" % (路, e))
    except ValueError as e:
        return dict(果, 成=False, 错="作废账不是好 JSON（%s）：%s" % (路, e))
    if not isinstance(账, list):
        return dict(果, 成=False, 错="作废账不是一张表（要 list）：%s" % 路)
    for x in 账:
        if isinstance(x, dict) and isinstance(x.get("号"), int):
            果["号"].add(x["号"])
    果["条"] = len(果["号"])
    return 果


def 注销号():
    """自检用的注销表：写死那张 ∪ 作废账。第二条读不到就只用写死的，不因为读不到账就崩。"""
    废 = 读作废()
    return set(写死注销号) | set(废["号"]), 废


def 读尺五():
    """尺五最新那份结果账：回 {"有","时间","文件","四把退码","四把结论","逐条","错"}。

    逐条 = {号: {"号","标题","结论","说明","原话","用时"}}；结论是尺五那五个词
    （过／不过／无验件／跳过／没跑到／无判据）。本间只读，不改、不替它补。
    """
    夹 = os.fspath(路径.尺五结果())
    果 = {"有": False, "时间": "", "文件": "", "四把退码": None, "四把结论": "",
          "逐条": {}, "错": ""}
    if not os.path.isdir(夹):
        return dict(果, 错="尺五还没跑过（%s 不在），所以这一页没有一条判据结果是新的" % 夹)
    try:
        名们 = sorted(f for f in os.listdir(夹) if f.startswith("结果-") and f.endswith(".json"))
    except OSError as e:
        return dict(果, 错="尺五的账目录读不了（%s）：%s" % (夹, e))
    if not 名们:
        return dict(果, 错="尺五的账目录里一份结果都没有（%s）" % 夹)
    名 = 名们[-1]
    路 = os.path.join(夹, 名)
    try:
        with open(路, "r", encoding="utf-8") as f:
            账 = json.load(f)
    except OSError as e:
        return dict(果, 错="最新那份尺五账读不动（%s）：%s" % (名, e))
    except ValueError as e:
        return dict(果, 错="最新那份尺五账不是好 JSON（%s）：%s" % (名, e))
    次们 = 账.get("结果") if isinstance(账, dict) else None
    if not isinstance(次们, list):
        return dict(果, 错="最新那份尺五账里没有「结果」那张表（%s）" % 名)
    逐条 = {}
    for x in 次们:
        if isinstance(x, dict) and isinstance(x.get("号"), int):
            逐条[x["号"]] = x
    return {"有": True, "时间": str(账.get("时间") or ""), "文件": 名,
            "四把退码": 账.get("四把退码"), "四把结论": str(账.get("四把结论") or ""),
            "逐条": 逐条, "错": ""}


# ── 定档 ─────────────────────────────────────────────────────────────
def 尺五人话(次):
    """把尺五那一条的结论说成人话：说明 · 用时 · 原话（有哪样说哪样）。"""
    段 = []
    说明 = str(次.get("说明") or "").strip()
    if 说明:
        段.append(说明)
    用时 = 次.get("用时")
    if 用时 not in (None, ""):
        段.append("用了 %s 秒" % 用时)
    原话 = str(次.get("原话") or "").strip()
    if 原话:
        段.append("原话：" + 原话)
    return "·".join(段)


def 定一条(条, 账):
    """给一条定一个结论（说明顺带出来）。顺序钉死：过期 > 判据空（待点头／未接）> 尺五的账。

    判据空的那一批不看尺五——尺五那趟对它们只会写「无判据」，那不算信息。
    """
    if str(条.get("过期") or "").strip():
        return "过期", "按 V3 前提过期（留着不删，列在最后）：" + str(条.get("过期")).strip()
    判据 = 条.get("落地判据")
    if not 判据:
        if 条.get("等你点头"):
            return "待你点头", "标了「等你点头」（判据为 null），不默认勾"
        return "未接判据", "没有判据，不默认勾"
    if not 账.get("有"):
        return "未跑判据", "尺五还没跑过判据，这条没被验过（不是落地）"
    次 = 账["逐条"].get(条.get("号"))
    if not 次:
        return "未跑判据", "尺五 %s 那一趟没跑到这一条（不是落地）" % (账.get("时间") or "上次")
    # 2026-12-03 全审第27步第1条：只按号取结果不够——判据改了以后，旧账还在，
    # 新条目会被旧结论判成「落地」。尺五现在每条结果都带着当时跑的那份判据；
    # 对不上（或旧账根本没记判据）就不继承，说清来源和状态，绝不悄悄当通过。
    记判据 = 次.get("判据")
    if 记判据 != 条.get("落地判据"):
        来源 = "尺五 %s（%s）" % (账.get("文件") or "上次", 账.get("时间") or "时间不明")
        旧账 = "旧账没记判据" if 记判据 is None else "记的是另一版判据"
        return "未跑判据", ("%s：%s，不继承；这条现在的判据还没被验过（不是落地）"
                          % (来源, 旧账))
    结 = 次.get("结论")
    话 = 尺五人话(次)
    if 结 == "过":
        return "落地", "尺五真跑了：" + (话 or "退码对上期望")
    if 结 == "不过":
        return "没落地", "尺五真跑了，没过：" + (话 or "退码不对")
    if 结 == "无验件":
        return "没验内容", "尺五说这条判据只能证明文件在／字在，证明不了结果对（%s）" % (
            话 or "判据不是命令")
    if 结 == "跳过":
        return "跳过", "尺五跳过了（重件，要跑加 --重建）：" + (话 or "")
    if 结 == "没跑到":
        return "没跑到", "尺五这趟整趟超时，没轮到这条：" + (话 or "")
    if 结 == "无判据":
        return "未跑判据", "尺五跑的那天这条还没判据，新接的判据它还没验过"
    return "没验内容", "尺五给了个不认识的结论（%s）：%s" % (结, 话)


def 定档(条目表, 账, 点头表):
    """把「你已经点过头、判据还空着」的从「待你点头」里摘出来单列（V2 的老规矩，一行没改）。

    定档顺序：过期 > 你已点头（只在判据空的时候轮到这一档）> 判据那一档。
    你答过话不等于活做完了：判据补上才算落地。
    """
    已答 = {str(号): v for 号, v in (点头表 or {}).items()
            if isinstance(v, dict) and v.get("点头")}
    表 = []
    for 条 in 条目表:
        结论, 说明 = 定一条(条, 账)
        号 = str(条.get("号"))
        if 结论 in ("待你点头", "未接判据") and 号 in 已答:
            原话 = str(已答[号].get("原话") or "").strip()
            何时 = str(已答[号].get("何时") or "")[:10]
            说明 = ("你 %s 说过「%s」·判据还空着，活不一定做完" % (何时, 原话)).strip()
            结论 = "已点头"
        表.append((条, 结论, 说明))
    return 表


def 分项(表):
    """按十档各数一遍，顺序跟 结论序 一样——汇总行靠这几个数相加对上条目数。"""
    return tuple(sum(1 for _, r, _ in 表 if r == 名) for 名 in 结论序)


def 汇总行(共, 表):
    """一行说清这笔账：十档相加必须正好是条目数。"""
    数 = dict(zip(结论序, 分项(表)))
    段 = ["落地 %d" % 数["落地"], "没落地 %d" % 数["没落地"],
         "尺五没验内容 %d" % 数["没验内容"], "尺五跳过 %d" % 数["跳过"],
         "尺五没跑到 %d" % 数["没跑到"], "未跑判据 %d" % 数["未跑判据"],
         "待你点头 %d" % 数["待你点头"], "你已点头 %d" % 数["已点头"],
         "未接判据 %d" % 数["未接判据"], "过期 %d" % 数["过期"]]
    return "共 %d 条：" % 共 + " + ".join(段) + " = %d" % sum(数.values())


def 汇总对得上(共, 表):
    """每一条都得落进正好一档：表行数 = 条目数，十档相加也 = 条目数。"""
    if len(表) != 共:
        return "汇总对不上：条目 %d 条、判档 %d 行" % (共, len(表))
    加起来 = sum(分项(表))
    if 加起来 != 共:
        return "汇总对不上：" + 汇总行(共, 表) + "（漏报了）"
    return ""


# ── 渲染 ─────────────────────────────────────────────────────────────
def 转义(s):
    """转义：条目文字里有 & < > " 的一律照实体走，不跟版面打架。"""
    t = str(s)
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


样式 = """
  body { background:#fbfaf7; color:#24211d; font-family:"Microsoft YaHei","PingFang SC","Segoe UI",sans-serif;
         font-size:19px; line-height:1.85; max-width:1000px; margin:0 auto; padding:12px 28px 8px;
         box-sizing:border-box; height:100vh; display:flex; flex-direction:column; overflow:hidden; }
  h1 { font-size:24px; font-weight:600; margin:0 0 2px; flex:0 0 auto; }
  .sub { font-size:13.5px; color:#7a736a; margin-bottom:6px; line-height:1.7; flex:0 0 auto; }
  .bar { background:#fbfaf7; border-bottom:1px solid #e3ded5; padding:4px 0 6px; flex:0 0 auto;
         font-size:15px; color:#6d665d; }
  .bar b { color:#24211d; }
  /* 上下两框：各自滚动，中间那道横杠能拖 */
  #panes { flex:1 1 auto; min-height:0; display:flex; flex-direction:column; margin-top:8px; }
  .pane { overflow-y:auto; border:1px solid #e3ded5; border-radius:12px; background:#fff; padding:0 20px 14px; }
  .panehead { position:sticky; top:0; z-index:5; background:#fff; padding:12px 0 8px; margin-bottom:6px;
              font-size:16px; color:#6d665d; border-bottom:1px solid #f0ece3; }
  .panehead b { color:#24211d; font-size:19px; }
  #上 { flex:0 0 50%; min-height:92px; }
  #下 { flex:1 1 auto; min-height:92px; }
  #drag { flex:0 0 10px; cursor:row-resize; display:flex; align-items:center; justify-content:center;
          color:#bcb3a3; font-size:13px; letter-spacing:3px; user-select:none; }
  #drag:hover { color:#8a8378; }
  .empty { color:#9a9182; font-size:17px; padding:16px 0; }
  .item { margin:0 0 14px; padding-bottom:11px; border-bottom:1px dashed #e8e3da; }
  .num { font-weight:600; }
  .tag { font-size:14px; color:#4a6b4a; background:#e8f0e4; border-radius:4px; padding:1px 7px; margin-left:8px; }
  .tag.t-WB { color:#a33; background:#fbe9e7; }
  .tag.t-过期 { color:#6d665d; background:#e9e5dc; }
  .sug { font-size:15px; color:#5a6b7a; line-height:1.85; margin-top:4px; padding-left:10px; border-left:3px solid #cdd8e2; }
  .cut { margin:52px 0 6px; padding-top:20px; border-top:3px double #d5cfc4; }
  .cut h2 { font-size:22px; margin:0 0 8px; color:#6d665d; font-weight:600; }
  .cutsub { font-size:15px; color:#8a8378; line-height:1.9; }
  .item.过期 .q { color:#6d665d; }
  .item.过期 .num { color:#a9a296; }
  .why { font-size:16px; color:#6d665d; line-height:1.85; margin-top:3px; }
  .row { margin-top:8px; display:flex; align-items:baseline; gap:20px; flex-wrap:wrap; }
  .nod { font-size:17px; }
  .nod.yes { color:#2f6b2f; font-weight:600; }
  .nod.no { color:#9a9182; }
  .land { font-size:16px; }
  .land.yes { color:#2f6b2f; font-weight:600; }
  .land.no { color:#8a5a2a; }
  .land.none { color:#9a9182; }
  .land.wait { color:#8a5a2a; font-weight:600; }
  .land.done { color:#2f4f7a; font-weight:600; }
  .land.soft { color:#7a6a3a; }
  .lnote { color:#9a9182; font-size:14px; }
  .foot { margin-top:6px; font-size:13px; color:#6d665d; line-height:1.6; flex:0 0 auto; }
  .foot summary { cursor:pointer; color:#8a8378; font-size:13px; }
  .foot[open] { max-height:26vh; overflow-y:auto; }
  input.pick { width:22px; height:22px; vertical-align:-4px; margin-right:8px; accent-color:#2f6b2f; cursor:pointer; }
  .pickline { font-size:18px; color:#2f6b2f; cursor:pointer; }
  #选 { flex:0 0 auto; margin-top:6px; background:#fff6d6; border:2px solid #d9c98a; border-radius:10px;
        padding:3px 14px; font-size:15px; color:#4a463f; z-index:20; }
  #选 b { font-size:22px; color:#24211d; letter-spacing:1px; user-select:all; }
"""

结论样式 = {
    "落地": ("yes", "落地 ☑"),
    "没落地": ("no", "落地 ☐"),
    "没验内容": ("soft", "尺五没验内容"),
    "跳过": ("soft", "尺五跳过"),
    "没跑到": ("soft", "尺五没跑到"),
    "未跑判据": ("soft", "未跑判据"),
    "待你点头": ("wait", "待你点头"),
    "已点头": ("done", "你已点头"),
    "未接判据": ("none", "未接判据"),
}


def 渲染(条目表, 表, 点头表, 账, 含时=None, 坏账=""):
    """整页排出来，回字符串。页面上的条目文字一律来自条目表，这里一个字都不编。

    ``坏账``：点头账读坏了的人话（2026-12-01 全审第27步第2条）。给了就顶在页首，
    免得「账坏了」被当成「没人点头」；不给（默认）跟原来一模一样。
    """
    共 = len(条目表)
    数 = dict(zip(结论序, 分项(表)))
    时间行 = (含时 or datetime.now()).strftime("%Y-%m-%d %H:%M")
    # 2026-12-01 全审第27步第3条：分母本来就减掉了过期条，分子却把过期条的点头也数进去，
    # 过期且点过头的会出现「1 / 0」。分子照分母的口径一起排掉过期。
    已点头数 = sum(1 for 条 in 条目表
                   if not str(条.get("过期") or "").strip()
                   and (点头表.get(str(条["号"])) or {}).get("点头"))

    行 = ["<!DOCTYPE html>", '<html lang="zh-CN">', "<head>", '<meta charset="utf-8">',
          '<meta name="viewport" content="width=device-width, initial-scale=1">',
          "<title>二夏 · 要你点头的事</title>", "<style>" + 样式.strip("\n") + "</style>",
          "</head>", "<body>", "<h1>要你点头的事</h1>"]

    if 账.get("有"):
        尺五段 = ("这一页一条判据都没跑：每条的结论都是尺五 %s 那一趟留在盘上的"
                  "（账：%s）" % (账.get("时间") or "上次", 账.get("文件") or ""))
    else:
        尺五段 = ("尺五还没跑过（%s），所以有判据的那几条一律写「未跑判据」——"
                  "没验过，不当落地" % (账.get("错") or "没有结果账"))
    行.append('<div class="sub">二夏 · 生成于 ' + 时间行 + " · 共 " + str(共)
             + " 条 · " + 转义(尺五段) + "<br>"
             "一条只给一个结论：落地／没落地／尺五没验内容／尺五跳过／未跑判据／待你点头／"
             "你已点头／过期。上面那框是还要你说话的，下面是留底、不给勾。"
             "判据空着而你点过头的写「你已点头」，附你当天的原话——那不等于落地。</div>")

    if 坏账:
        行.append('<div class="sub" style="color:#a33">' + 转义(
            "点头账读坏了：" + str(坏账) + " —— 下面「已点头」一律按没点过算，别拿这页当准。") + "</div>")

    行.append('<div class="bar">已点头 <b>' + str(已点头数) + "</b> / " + str(共 - 数["过期"])
             + " 条　·　已落地 <b>" + str(数["落地"]) + "</b> 条　·　待你点头 <b>"
             + str(数["待你点头"]) + "</b> 条　·　你已点头但判据还空着 <b>"
             + str(数["已点头"]) + "</b> 条　·　未跑判据 <b>" + str(数["未跑判据"])
             + "</b> 条　·　尺五没验内容 <b>" + str(数["没验内容"]) + "</b> 条"
             + ("　·　尺五跳过 <b>%d</b> 条" % 数["跳过"] if 数["跳过"] else "")
             + ("　·　过期 <b>%d</b> 条（列在最后）" % 数["过期"] if 数["过期"] else "")
             + "</div>")

    行.append('<div id="选">勾中的号：<b id="号串">—</b>'
             '　（勾完把这串号贴给二夏，我照着记；页面自己不会写盘）</div>')

    def 一条(条, 结论, 说明):
        号 = str(条["号"])
        标题 = 条.get("标题", "")
        问什么 = 条.get("问什么", "")
        过期 = 结论 == "过期"
        点过 = bool((点头表.get(号) or {}).get("点头")) and not 过期

        行.append('<section class="item' + (" 过期" if 过期 else "") + '" id="n' + 转义(号) + '">')
        标签 = ""
        if 过期:
            标签 += '<span class="tag t-过期">过期</span>'
        # 木木 2026-11-12 03:57 定：WB 追加的条目必须在页面上标「WB 写的」，方便他拿单子跟二夏对。
        if 条.get("来源") == "WB 写的":
            标签 += '<span class="tag t-WB">WB 写的</span>'
        行.append('<div class="q"><span class="num">' + 转义(号) + "</span>　" + 转义(标题) + 标签 + "</div>")

        if 问什么 and 问什么 != 标题 and not 问什么.startswith("（已办"):
            行.append('<div class="why">要你答的：' + 转义(问什么) + "</div>")

        拟 = str(条.get("拟改题干") or "").strip()
        if 拟 and not 过期:
            行.append('<div class="sug">我拟改的题干（你的字没动，等你点头才换）：' + 转义(拟) + "</div>")

        if 过期:
            行.append('<div class="row"><span class="land none">' + 转义(说明) + "</span></div>")
            行.append("</section>")
            return

        if 点过:
            点头段 = '<span class="nod yes">已点头 ☑</span>'
        else:
            点头段 = ('<label class="nod pickline"><input type="checkbox" class="pick" data-n="'
                     + 转义(号) + '"> 点头</label>')

        样式名, 说法 = 结论样式.get(结论, ("none", 结论))
        落地段 = ('<span class="land ' + 样式名 + '">' + 转义(说法) + "</span>"
                 ' <span class="lnote">· ' + 转义(说明) + "</span>")
        行.append('<div class="row">' + 点头段 + 落地段 + "</div>")
        行.append("</section>")

    活 = [(条, c, s) for 条, c, s in 表 if c != "过期"]
    旧 = [(条, c, s) for 条, c, s in 表 if c == "过期"]

    def 点过(条):
        return bool((点头表.get(str(条["号"])) or {}).get("点头"))

    待我 = [x for x in 活 if not 点过(x[0])]
    点了 = [x for x in 活 if 点过(x[0])]

    行.append('<div id="panes">')
    行.append('<div class="pane" id="上"><div class="panehead">还没点头的 <b>' + str(len(待我))
             + "</b> 条　·　这一框就是他还要说话的</div>")
    for 条, 结论, 说明 in 待我:
        一条(条, 结论, 说明)
    if not 待我:
        行.append('<div class="empty">这一框空了：没有等着你点头的。</div>')
    行.append("</div>")
    行.append('<div id="drag" title="拖我：调上下两框的高低"></div>')
    下头 = "你点过头的 <b>" + str(len(点了)) + "</b> 条　·　留底，不算待办"
    if 旧:
        下头 += "；另有 " + str(len(旧)) + " 条过期在最下面"
    行.append('<div class="pane" id="下"><div class="panehead">' + 下头 + "</div>")
    for 条, 结论, 说明 in 点了:
        一条(条, 结论, 说明)
    if 旧:
        行.append('<div class="cut"><h2>下面这些按 V3 前提已经过期</h2>'
                 '<div class="cutsub">问题问的是「V2 身体里插着 V3」那个世界的对象'
                 '（V2 的件、run 仓、上线、搬运、两库共用还是另起）。'
                 'run\\ 已经下架、V3 就是身体，这些问不出答案了。'
                 "<b>一条都没删</b>，号照旧，只是挪到下边——你觉得哪条还没死，说一声我提回去。</div></div>")
        for 条, 结论, 说明 in 旧:
            一条(条, 结论, 说明)
    行.append("</div>")
    行.append("</div>")

    账话 = ("尺五 %s 那一趟的账（%s，前四把%s）" %
            (账.get("时间") or "?", 账.get("文件") or "?",
             ("退 %s" % 账.get("四把退码")) if 账.get("四把退码") is not None else "没记"))
    行.append(
        '<details class="foot"><summary>这页怎么来的（点开看，平时收着，不占地方）</summary>'
        "这张单子原本十二件，现在长到 " + str(共) + " 件了。"
        "条目和判据在 <code>.dsh-switchman\\state\\点头页.json</code>，页面由 "
        "<code>.dsh-switchman\\v3\\run\\点头页.py --生成</code> 重新渲染；"
        "自检用 <code>--自检</code>。<br>"
        "判据只有三种形状：文件在、文本命中、命令。判据为 null 的，要么是等你一句话的口径题（写「待你点头」），"
        "要么算「未接判据」——两种都不当成落地。<br>"
        "<b>这一页一条判据都不跑</b>：结论全是从 " + 转义(账话) + " 里读来的。"
        "这趟没跑到的那几条写「未跑判据」，要新结果就让尺五再跑一趟（它真跑，退码按期望判）。<br>"
        "过期的（木木 2026-11-14 23:38 定）：<b>一条都不删</b>，号照旧，列在下框最下面，"
        "不占待你点头的数，也不给勾；觉得哪条还没死，说一声提回上边。</details>"
    )
    行.append("<script>")
    行.append("(function(){")
    行.append('var b=document.querySelectorAll("input.pick"),o=document.getElementById("号串");')
    行.append('function f(){var a=[];for(var i=0;i<b.length;i++){if(b[i].checked){a.push(b[i].getAttribute("data-n"));}}')
    行.append('o.textContent=a.length?a.join(" "):"—";}')
    行.append('for(var i=0;i<b.length;i++){b[i].addEventListener("change",f);}')
    行.append("f();})();")
    行.append("(function(){")
    行.append('var dg=document.getElementById("drag"),up=document.getElementById("上"),pn=document.getElementById("panes");')
    行.append("if(!dg||!up||!pn)return;dg.textContent='⋯⋯⋯';var on=false;")
    行.append('dg.addEventListener("mousedown",function(e){on=true;e.preventDefault();document.body.style.cursor="row-resize";});')
    行.append('window.addEventListener("mousemove",function(e){if(!on)return;var r=pn.getBoundingClientRect();'
             'var h=e.clientY-r.top-7,max=r.height-130;if(h<90)h=90;if(h>max)h=max;up.style.flex="0 0 "+h+"px";});')
    行.append('window.addEventListener("mouseup",function(){on=false;document.body.style.cursor="";});')
    行.append("})();")
    行.append("</script>")
    行.append("</body>")
    行.append("</html>")
    return "\n".join(行) + "\n"


# ── 自检 ─────────────────────────────────────────────────────────────
def 自检():
    """内置断言（V2 那四段，一行口径没改）：回 {"成","错","条目数",…}。

    一段判据都不跑，也不起任何进程——判据真跑是尺五的事，这里只管「形状对不对、号干净不干净、
    页面写不写得出来」。
    """
    错 = []
    读 = 读条目()
    if not 读["成"]:
        return {"成": False, "错": [读["错"]], "条目数": 0, "最长号": 0, "判据数": 0,
                "分型": {}, "待点头": 0, "已点头": 0, "过期": 0, "未接": 0,
                "档数": {}, "注销": 0, "作废": None}
    条目表 = 读["条目"]
    注销, 废 = 注销号()

    # 一、号唯一、正整数、缺号只许是历史注销的那几个，注销号不许复用
    号们 = [条.get("号") for 条 in 条目表]
    坏 = [x for x in 号们 if not (isinstance(x, int) and x > 0)]
    if 坏:
        错.append("号不是正整数：%s" % 坏)
    if len(set(号们)) != len(号们):
        错.append("号有重复")
    正常号 = [x for x in 号们 if isinstance(x, int) and x > 0]
    缺 = sorted(set(range(1, max(正常号) + 1)) - set(正常号)) if 正常号 else []
    野 = [x for x in 缺 if x not in 注销]
    if 野:
        错.append("号不连续：%s（这些号不在注销表里）" % 野)
    复用 = sorted(set(正常号) & 注销)
    if 复用:
        错.append("已注销的号又被用上：%s（文档里的历史引用会指错）" % 复用)

    # 二、条目不重复（标题不重复、非空），归类也不能空
    标题们 = [条.get("标题", "") for 条 in 条目表]
    if len(set(标题们)) != len(标题们):
        错.append("标题有重复")
    for 条 in 条目表:
        if not 条.get("标题"):
            错.append("号 %s 标题为空" % 条.get("号"))
        if not 条.get("归类"):
            错.append("号 %s 归类为空" % 条.get("号"))

    # 三、判据形状合法；null 判据必须标「等你点头」，否则就是未接（不许漏报）
    统计 = dict((k, 0) for k in 判据类型集)
    待点数 = 0
    未接号 = []
    for 条 in 条目表:
        判据 = 条.get("落地判据")
        号 = 条.get("号")
        if 判据 is None:
            if 条.get("等你点头"):
                待点数 += 1
            else:
                未接号.append(号)
            continue
        if not isinstance(判据, dict):
            错.append("号 %s 判据不是对象" % 号)
            continue
        类型 = 判据.get("类型")
        if 类型 not in 判据类型集:
            错.append("号 %s 判据类型非法：%s" % (号, 类型))
            continue
        if 类型 == "文件在":
            if not 判据.get("路径"):
                错.append("号 %s 文件在缺路径" % 号)
                continue
        elif 类型 == "文本命中":
            if not 判据.get("路径") or not 判据.get("文本"):
                错.append("号 %s 文本命中缺路径或文本" % 号)
                continue
        elif 类型 == "命令":
            if not 判据.get("命令"):
                错.append("号 %s 命令为空" % 号)
                continue
            if not isinstance(判据.get("期望码"), int):
                错.append("号 %s 期望码不是整数" % 号)
                continue
        统计[类型] += 1

    if 未接号:
        错.append("号 %s 没判据也没标「等你点头」（=未接判据）"
                  % "、".join(str(x) for x in 未接号))
    接判据 = sum(统计.values())
    if 接判据 + 待点数 + len(未接号) != len(条目表):
        错.append("自检汇总对不上：判据 %d + 待你点头 %d + 未接 %d ≠ 条目 %d"
                  % (接判据, 待点数, len(未接号), len(条目表)))

    # 四、页面能写出来：先渲染到内存，再真落一份临时件、读回比对
    # DECISION: 自检的「待你点头」改按定档口径数，跟页面同一把尺 | when: 2026-11-16 | cause: 自检报 17、页面报 11+5+1，两套口径各数各的，木木拿两个数对不上
    账 = 读尺五()
    点头表, 点头错 = _读点头详()
    if 点头错:
        错.append(点头错 + "；下面「已点头」按没点过算")
    表 = 定档(条目表, 账, 点头表)
    内容 = 渲染(条目表, 表, 点头表, 账, 坏账=点头错)
    对不上 = 汇总对得上(len(条目表), 表)
    if 对不上:
        错.append(对不上)
    档数 = dict(zip(结论序, 分项(表)))
    if not 内容.strip():
        错.append("渲染结果为空")
    if not 内容.rstrip().endswith("</html>"):
        错.append("渲染结果没有 </html> 收尾")
    缺号 = [条.get("号") for 条 in 条目表 if 'id="n' + str(条.get("号")) + '"' not in 内容]
    if 缺号:
        错.append("页面里缺号：%s" % "、".join(str(x) for x in 缺号[:8]))

    临时 = os.fspath(路径.临时() / "自检-点头页.html")
    try:
        os.makedirs(os.path.dirname(临时), exist_ok=True)
        with open(临时, "w", encoding="utf-8", newline="\n") as f:
            f.write(内容)
        with open(临时, "r", encoding="utf-8") as f:
            回读 = f.read()
        if 回读 != 内容:
            错.append("页面写出去再读回来不一致")
    except OSError as e:
        错.append("页面写不出来：%s" % e)

    return {"成": not 错, "错": 错, "条目数": len(条目表),
            "最长号": (max(正常号) if 正常号 else 0), "判据数": 接判据,
            "分型": 统计, "待点头": 档数["待你点头"], "已点头": 档数["已点头"],
            "过期": 档数["过期"], "未接": 档数["未接判据"], "档数": 档数,
            "注销": len(注销), "作废": 废, "临时": 临时}


# ── 生成 ─────────────────────────────────────────────────────────────
def _sha(路):
    """算一个文件的 sha256（十六进制）。两处页面必须一模一样，靠它说话。"""
    算 = hashlib.sha256()
    with open(路, "rb") as f:
        for 块 in iter(lambda: f.read(65536), b""):
            算.update(块)
    return 算.hexdigest()


def 生成(含时=None):
    """渲染并落邮箱一处（inbox\\二夏文档），回 {"成","错","路","字节","sha256",…}。

    文件名固定；写完从盘上读回来核字节数与 sha256，对不上就算没成。2026-11-16 起只投邮箱
    一处，原来「工作区根同名副本」和两处互比的校验随那次决定作废（2026-12-01 全审第27步第4条）。
    """
    读 = 读条目()
    if not 读["成"]:
        return {"成": False, "错": [读["错"]], "路": [], "字节": 0, "sha256": "",
                "表": [], "账": {}, "共": 0}
    条目表 = 读["条目"]
    时 = 含时 or datetime.now()
    账 = 读尺五()
    点头表, 点头错 = _读点头详()
    错 = []
    if 点头错:
        错.append(点头错 + "；这页的「已点头」全按没点过算")
    表 = 定档(条目表, 账, 点头表)
    内容 = 渲染(条目表, 表, 点头表, 账, 含时=时, 坏账=点头错)

    # 2026-11-16 05:12 木木定：别再每次投一份新页面，邮箱里堆了十几份分不清哪份是最新的。
    # 页面名字固定，每次就地重写；哪一刻生成的看页面正文顶上那一行。
    名 = "%s.html" % 路径.点头页名()
    # 2026-11-16 05:13：只投邮箱那一处。木木的规矩是「交付完工作区不留副本」，两份迟早版本对不上。
    两处 = [os.fspath(路径.邮箱文档() / 名)]
    位们 = []
    for p in 两处:
        临 = p + ".tmp"
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            # 2026-12-01 全审第27步第4条：原来直接 open(p,"w") 截断重写，写一半失败就只剩半页；
            # 现在先写同目录临时件、写完整了再 os.replace 换名（失败时旧页原样留着）。
            with open(临, "w", encoding="utf-8", newline="\n") as f:
                f.write(内容)
            os.replace(临, p)
        except OSError as e:
            错.append("页面写不进去（%s）：%s" % (p, e))
            try:
                os.unlink(临)
            except OSError:
                pass
            continue
        try:
            位们.append(os.path.getsize(p))
        except OSError as e:
            错.append("写完读不到大小（%s）：%s" % (p, e))
    # 2026-12-01 全审第27步第4条：只剩一处路径，原来 len(...)==2 的两处互比永远不触发，
    # 改成逐份跟内存里这份内容对账（先字节数，再 sha256）。
    期望字节 = len(内容.encode("utf-8"))
    if 位们 and 位们[0] != 期望字节:
        错.append("页面字节数不对：盘上 %d，应 %d" % (位们[0], 期望字节))
    期望sha = hashlib.sha256(内容.encode("utf-8")).hexdigest()
    for p in (两处 if 位们 else []):     # 没写成的那份不必再核 sha，错已经在上面记了
        try:
            sha = _sha(p)
        except OSError as e:
            错.append("算不出 sha256（%s）：%s" % (p, e))
            continue
        if sha != 期望sha:
            错.append("页面 sha256 跟刚渲染的不一样（%s）：%s / %s" % (p, sha, 期望sha))
    对不上 = 汇总对得上(len(条目表), 表)
    if 对不上:
        错.append(对不上)

    return {"成": not 错, "错": 错, "路": 两处, "字节": (位们[0] if 位们 else 0),
            "sha256": (期望sha if 位们 else ""), "表": 表, "账": 账,
            "共": len(条目表)}
