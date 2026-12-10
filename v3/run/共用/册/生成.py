# -*- coding: utf-8 -*-
# DECISION: 快捷方式名字＝<天>-<段起钟点>-x.y-格名.lnk，撞了补 -2 | when: 2026-11-15 | cause: 木木 13:04／13:20 定：看名字就知道挂哪一格、是哪一天哪一段，快递员拿它送货不用回查柜
# DECISION: 只到架（格=[]）的针不再出桌面标签，只进暂存箱；等开格那一刻才出 | when: 2026-12-02 | cause: 木木 03:39–03:40 定：落针和生成两条路都在造架层标签，桌面树会攒出一批永远升不了格的标签
"""生成器：把账本上某一天的每一根针，落成抽屉树「天」文件夹里的一个 .lnk。

2026-11-14 从 ``v3\\生成器.py`` 的功能那半搬进册；门还在 ``v3\\生成器.py``（收参、说人话、定退码）。
搬法：册只 return，不 print、不 sys.exit；路径一律问 ``路径``——
建手（``路径.快捷方式建手()``）2026-11-14 从退役区接回工地 ``run\\``，
不接回来的话这份 `建` 今天是跑不动的（助手不在原地）。

口径没改：一根针挂几个格就落几个快捷方式，一个格一个文件夹，快捷方式只落在天那一层；
坐标、版本、子类这些分层口径全部回 ``抽屉`` 去算，这里不另写一套。
锚从针上取：带「轮」就用轮号，带「锚句」/「锚词」就用原话，都没有就空串（查看器自己退回段起点）。
名字＝``<天>-<段起钟点>-x.y-格名.lnk``（2026-11-15 13:04／13:20 木木定：文件名带天-段-坐标，
看名字就知道挂哪一格、是哪一天哪一段，快递员也拿它送货不用回查柜），撞了补个 ``-2``。
"""
import json
import os
import re
import shutil
import subprocess

from . import 路径, 抽屉

RE_坏名 = re.compile(r'[\\/:*?"<>|\r\n\t]')


def 洗名(名):
    """文件名只留能用的字；结尾的点和空格 Windows 会吃掉，也一起削掉。"""
    名 = RE_坏名.sub("_", str(名)).strip()
    名 = 名.rstrip(". ")
    return 名[:60] or "未名"


def 取锚(k):
    """针上带轮号就给轮号（这一段里第几轮），带原话就给原话；都没有就空串。

    轮号优先：木木 2026-11-10 22:27 定的锚就是轮号，不抄原话。
    """
    try:
        轮 = int(k.get("轮") or 0)
    except (TypeError, ValueError):
        轮 = 0
    if 轮 >= 1:
        return str(轮)
    for 键 in ("锚句", "锚词", "锚"):
        v = str(k.get(键) or "").strip()
        if v:
            return v
    return ""


def _架标签(根, 名基, 天, 段, x, 说法, 句, 坏, 查看器, pythonw, 工作区, 已用):
    """建一条只有架号、没有「.格」的标签；建不成往 ``坏`` 里记一条、回 None。

    2026-11-30 从 拼清单 里抽出来（外审扩展第 7 条）：升格一根针只消费它对应的那一架，
    余下的架还得有标签，不然那些目标就静默丢了。所以「格有了、还有余架」这条路要走它。
    2026-12-02 起「只到架」那一支不再走它（只到架不出标签，只进暂存箱），它只服务余架。
    """
    try:
        x = int(x)
    except (TypeError, ValueError):
        if 坏 is not None:
            坏.append({"天": 天, "段": 段, "架": repr(x), "因": "架号写坏了（不是整数），标签没建"})
        return None
    if x not in 抽屉.架名:
        if 坏 is not None:
            坏.append({"天": 天, "段": 段, "架": x, "因": "架号不在六架里，标签没建"})
        return None
    说法 = str(说法 or "").strip()
    if not 说法:
        if 坏 is not None:
            坏.append({"天": 天, "段": 段, "架": x,
                     "因": "只到架的针缺「说法」，没有草名可当格名，标签没建"})
        return None
    目录 = os.path.join(根, 抽屉.架名[x], 天)
    名 = "%s-%d-%s.lnk" % (名基, x, 洗名(说法))
    键 = (目录, 名)
    if 键 in 已用 and 已用[键] != (段, x, 0):
        名 = "%s-%d-%s-2.lnk" % (名基, x, 洗名(说法))
        键 = (目录, 名)
    已用[键] = (段, x, 0)
    参数 = '"%s" "%s" "%s" "%s"' % (查看器, 天, 段, 句.replace('"', '\\"'))
    return {
        "path": os.path.join(目录, 名),
        "天": 天,
        "段": 段,
        "坐标": str(x),
        "格名": 说法,
        "锚": 句,
        "target": pythonw,
        "arguments": 参数,
        "workdir": 工作区,
        "description": "%s %s · %s · 只到架，没有格%s" % (
            天, 段, 抽屉.架名[x], (" · 锚：第 %s 轮" % 句) if 句.isdigit()
            else ((" · 锚：" + 句[:24]) if 句 else " · 锚：段起点")),
        "icon": pythonw,
    }


def 拼清单(柜, 天, 根=None, 查看器=None, pythonw=None, 坏=None, 只到架=None):
    """算出所有要建的快捷方式，不落盘。

    回 (清单, 前五个名字, 带锚的针数, 这一天的针数)；四个都算完就回，打电话的活不在这一层。
    ``坏`` 传一个 list 进来，就把「造不出标签的针」一条条攒进去（余架的架号不在六架、缺说法），
    不静默丢——返回值的四栏一个不改，老调用方不用动。
    ``只到架`` 也传一个 list：只到架（格为空、只有架）的针**一个标签都不出**（2026-12-02
    木木定：它们只进暂存箱，等开格那一刻才出标签），这里把「因为没格所以没出标签」的针
    一条条攒进去（天／段／架们／说法），由调用方在回执里报——不许静默少算。
    """
    根 = os.fspath(根 or 路径.快捷方式树())
    查看器 = os.fspath(查看器 or 路径.查看器())
    pythonw = os.fspath(pythonw or 路径.pythonw())
    工作区 = os.fspath(路径.根())

    针们 = sorted([k for k in 柜["针"] if k["天"] == 天],
                  key=lambda k: (k["段"], str(k.get("支") or "A")))
    清单 = []
    已用 = {}
    带锚 = 0
    for k in 针们:
        段 = k["段"]
        句 = 取锚(k)
        if 句:
            带锚 += 1
        锚说明 = (" · 锚：第 %s 轮" % 句) if 句.isdigit() else ((" · 锚：" + 句[:24]) if 句 else " · 锚：段起点")
        钟 = 段.split("-")[0].replace(":", "")
        # 名字要自足：天 + 段起点 + 坐标（木木 2026-11-15 13:04 定的「文件名带天-段-坐标」）。
        # 快递员拿一个 .lnk 就能读出送哪去，不用回查柜；拉开抽屉看名字也知道是哪一天哪一段。
        名基 = "%s-%s" % (天, 钟)
        # 只到架的针（木木 2026-11-23 定的新形状：格=[]、架=[2]、说法=一句人话）：
        # 2026-12-02 木木改了口径——它们不出桌面标签，只进暂存箱（落针那一步垒），
        # 等定到格、开格那一刻才出标签。这里不再调 _架标签（函数留着：升格之后还有
        # 「余架」要走它，那是格已定、还有别的架没落格，性质不同）。
        if not (k.get("格") or []):
            说法 = str(k.get("说法") or "").strip()
            if 只到架 is not None:
                只到架.append({"天": 天, "段": 段,
                              "架们": list(k.get("架") or []), "说法": 说法})
            continue
        for (x, y) in k["格"]:
            g = 抽屉.取格(柜, x, y)
            层 = 抽屉.路径(柜, x, y, 天)          # 段不进路径，这里不传
            目录 = os.path.join(根, *层)
            标 = "%d.%d" % (x, y)
            # 名字里必须带坐标（木木 2026-11-15 13:20 定：这一条排在最前面）：
            # 拉开抽屉看文件名就知道它挂哪一格、哪一段，不用点开、不用回查柜。
            名 = "%s-%s-%s.lnk" % (名基, 标, 洗名(g["名"]))
            键 = (目录, 名)
            if 键 in 已用 and 已用[键] != (段, x, y):
                名 = "%s-%s-%s-2.lnk" % (名基, 标, 洗名(g["名"]))
                键 = (目录, 名)
            已用[键] = (段, x, y)
            参数 = '"%s" "%s" "%s" "%s"' % (
                查看器, 天, 段, 句.replace('"', '\\"'))
            清单.append({
                "path": os.path.join(目录, 名),
                # 这五栏是给对账用的（2026-11-15 木木要「拉开抽屉数文件」）：
                # 期望标签长什么样，源头只在这一处算，对账不另抄一套口径。
                "天": 天,
                "段": 段,
                "坐标": "%d.%d" % (x, y),
                "格名": g["名"],
                "锚": 句,
                "target": pythonw,
                "arguments": 参数,
                "workdir": 工作区,
                "description": "%s %s · %s/%s%s%s" % (
                    天, 段, 抽屉.架名[x], g["名"],
                    ("/" + g["子类"]) if g.get("子类") else "",
                    锚说明),
                "icon": pythonw,
            })
        # 2026-11-30（外审扩展第 7 条）：已经开成格、但还留着别的架的针，余下那些架也得有标签。
        # 原来这里的循环走完就进下一根针，余架静默丢掉——升格一根针就等于删掉它其他目标。
        余说法 = str(k.get("说法") or "").strip()
        for x in (k.get("架") or []):
            it = _架标签(根, 名基, 天, 段, x, 余说法, 句, 坏,
                         查看器, pythonw, 工作区, 已用)
            if it:
                清单.append(it)
    return 清单, [os.path.basename(e["path"]) for e in 清单[:5]], 带锚, len(针们)


def 建(清单路径, 清单=None):
    """把清单交给 PowerShell 那份助手去建 .lnk。回 (成了没, 一句说明)。

    清单本身由 生() 写好落盘；这里只管打电话、收话。
    """
    建手 = 路径.快捷方式建手()
    if not 建手.is_file():
        return False, "缺建快捷方式的助手：%s" % 建手
    环境 = dict(os.environ)
    环境["DSH_LNK_MANIFEST"] = os.fspath(清单路径)   # 中文路径走环境变量，别走 -File 参数
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.fspath(建手)],
        capture_output=True, env=环境)
    出 = (r.stdout or b"").decode("utf-8", "replace").strip()
    错 = (r.stderr or b"").decode("utf-8", "replace").strip()
    if r.returncode != 0 or not 出.startswith("OK"):
        return False, "建快捷方式失败（退出码 %s）：%s %s" % (r.returncode, 出, 错)
    return True, 出


def _只架话(只到架, 前几个=5):
    """只到架的针那句回执：几根、为什么不出标签、前几条是谁（天／段／架号／说法）。

    2026-12-02 木木定「不许静默」：只到架不再出标签，但回执里必须看得出少出了几条、
    少的是哪几条。攒进 ``只到架`` 的记录由 拼清单 给（天／段／架们／说法）。
    """
    if not 只到架:
        return ""
    前 = ["%s %s 架%s 说法「%s」" % (
        e["天"], e["段"], "、".join(str(x) for x in e["架们"]), e["说法"] or "（空）")
        for e in 只到架[:前几个]]
    return "有 %d 根只到架、因为没格所以没出标签（等开成格才出）：%s" % (len(只到架), "；".join(前))


def 生(天, 根=None, 柜=None, 清单=None, 查看器=None, pythonw=None, 干跑=False):
    """一整趟：读柜 → 算清单 → （干跑就停）→ 写清单 → 打电话建。

    回一份结论 dict：天/根/针数/格眼/带锚/前五/干跑/清单路径/成/说；
    另带 ``只到架``（那几根没出标签的针）和 ``只到架数``（几根），回执里不静默少算。
    """
    天 = 抽屉.检天(天)
    柜 = 柜 if isinstance(柜, dict) else 抽屉.读(柜)
    根 = os.fspath(根 or 路径.快捷方式树())

    只架 = []
    条目, 前五, 带锚, 针数 = 拼清单(柜, 天, 根=根, 查看器=查看器, pythonw=pythonw,
                                 只到架=只架)
    只架话 = _只架话(只架)
    果 = {
        "天": 天, "根": 根, "针数": 针数, "格眼": len(条目), "带锚": 带锚,
        "前五": 前五, "干跑": bool(干跑), "清单路径": None, "成": None, "说": "",
        "只到架": 只架, "只到架数": len(只架),
    }
    if 干跑:
        果["说"] = 只架话
        return 果

    清单路径 = 清单 or os.path.join(os.fspath(路径.针目录()), "清单-%s.json" % 天)
    os.makedirs(os.path.dirname(os.path.abspath(清单路径)), exist_ok=True)
    with open(清单路径, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"items": 条目}, f, ensure_ascii=False, indent=1)
    果["清单路径"] = 清单路径
    果["成"], 果["说"] = 建(清单路径, 条目)
    if 只架话:
        果["说"] = ("%s；%s" % (果["说"], 只架话)) if 果["说"] else 只架话
    return 果


RE_名字头 = re.compile(r"^(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})-")
RE_段参数 = re.compile(r'"([^"]*查看器\.py)"\s+"([^"]*)"\s+"([^"]*)"\s+"((?:[^"\\]|\\.)*)"')

# 读 .lnk 参数：一次 PowerShell 走完这一天的（跟 工作\快捷方式多32-0619\对账.py 同一套手法），
# 一个一个起进程读 47 个太慢。结果走临时文件，别指望 -Command 的 stdout 能保住中文。
_PS_参数 = r"""
$ErrorActionPreference='Stop'
$root = '__ROOT__'
$pat  = '__PAT__'
$out  = '__OUT__'
$w = New-Object -ComObject WScript.Shell
$rows = @()
Get-ChildItem $root -Recurse -Filter *.lnk -File -Force |
  Where-Object { $_.Name -like $pat } |
  ForEach-Object {
    $s = $w.CreateShortcut($_.FullName)
    $rows += [pscustomobject]@{ rel = $_.FullName.Substring($root.Length + 1); args = $s.Arguments }
  }
$rows | ConvertTo-Json -Depth 3 | Set-Content -Path $out -Encoding utf8
"""


def 读参数(根, 天):
    """读这一天每个 .lnk 参数里写的段和锚：{路径: {"段": 段, "锚": 锚}}。

    只认名字以 ``<天>-`` 开头的（跟 ``刷()`` 挑「这一天的标签」同一个口）。
    参数读不出来的给空串——那也算「跟柜里的不一样」，刷的时候重建。
    名字只带段起点和坐标，段止改了名字不变、轮号变了名字也不变；所以段和锚
    两样都要收回来交给 ``刷()`` 比（2026-12-03 全审第 6 条）。
    """
    import tempfile
    出 = os.path.join(tempfile.gettempdir(), "lnk参数-%s-%d.json" % (天, os.getpid()))
    ps = (_PS_参数.replace("__ROOT__", os.fspath(根))
         # 收名必须是「天-四位起点-…」：本版一度放宽成 `天-*.lnk`，会把同一天里手放的
         # 怪名副本也收进「多」被删掉（2026-11-19 07:35 复审第 4 条）。
         .replace("__PAT__", "%s-[0-9][0-9][0-9][0-9]-*.lnk" % 天)
         .replace("__OUT__", 出))
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-Command", ps], capture_output=True)
        if not os.path.exists(出):
            # 一个 .lnk 都没匹配上时，PowerShell 的管道不产出、也不建那个文件（空天、新天）。
            # 这不是错，是「盘上没有这一天的标签」——照实回空表；不挡就在这里抛 FileNotFoundError。
            return {}
        with open(出, encoding="utf-8-sig") as f:
            d = json.load(f)
    finally:
        if os.path.exists(出):
            os.remove(出)
    d = d if isinstance(d, list) else ([d] if d else [])
    表 = {}
    for r in d:
        m = RE_段参数.search(r.get("args") or "")
        表[os.path.join(os.fspath(根), r["rel"])] = (
            {"段": m.group(3), "锚": m.group(4).replace('\\"', '"')}
            if m else {"段": "", "锚": ""})
    return 表


def _今():
    """这一刻的短写法，只给备份目录起名字用（册里不自己看钟，这是唯一例外）。"""
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def 刷(天, 柜=None, 根=None, 干跑=False, 备份到=None, 跳过=()):
    """把某一天的标签刷成柜里该有的样子：多的备份后删掉，缺的建出来，别的天的标签一个不碰。

    木木 2026-11-15 13:33 定：判卷收完卷就直接走这条，不再拐 V2 的段卡／待上架／投递.
    这跟 ``生()`` 的区别是「会删」：柜里的针改挂别的格之后，旧坐标那个标签就成了残留，
    光靠 ``生()`` 会越堆越多。所以先算期望，再把「名字里的天就是这一天、却不在期望里」的
    那几个先备份再删——范围只到这一天，别人的标签不许动。

    2026-11-19 定（11-01 那 41 个旧指针）：缺的判据从「盘上没有」改成「盘上没有，
    或 .lnk 参数里的段 ≠ 柜里这根针的段」。名字只带段起点（``拼清单`` 里那一行），
    段止改了名字不变，只比路径就会漏掉「名字对、参数却还指着旧段」的那一批。
    2026-12-03（全审第 6 条）：参数里的锚（轮号/原话）也一起比，轮变了同样算缺。
    建手报没建成时，要建的清单全进 ``没建``、一条也不进 ``建了``（全审第 7 条）。

    跳过：段起点（``22:57`` 这种）在里面的，从「缺」里剔掉、不建，理由由调用方说
    （2026-11-19：22:57 那两根柜值是 23:42，比盘上 23:49 还旧，真末在 00:19:53，刷过去是退步）。
    """
    天 = 抽屉.检天(天)
    柜 = 柜 if isinstance(柜, dict) else 抽屉.读(柜)
    根 = os.path.abspath(os.fspath(根 or 路径.快捷方式树()))
    坏 = []
    只架 = []
    条目, _前五, _带锚, _针数 = 拼清单(柜, 天, 根=根, 坏=坏, 只到架=只架)
    期望 = {e["path"] for e in 条目}
    该有 = {e["path"]: {"段": e["段"], "锚": e.get("锚") or ""} for e in 条目}
    跳 = {str(x).strip() for x in (跳过 or ()) if str(x).strip()}

    # 「现有」是 {路径: {段, 锚}}，不是光一个路径集合：名字只带段起点（`拼清单` 那一行），
    # 段止改了名字不变、轮号变了名字也不变，所以只比路径会漏掉「名字对、参数里指的却还是
    # 旧那一段 / 旧那一轮」的 .lnk。
    # 2026-11-19 定：缺 = 盘上没有，或参数里的段 ≠ 柜里这根针的段。
    # 2026-12-03（全审第 6 条）：锚（轮号/原话）也跟着比，轮变了同样重建。
    现有 = 读参数(根, 天)
    多 = sorted(set(现有) - 期望)
    对不上 = {p for p, e in 该有.items() if 现有.get(p) != e}
    缺 = sorted({p for p in 对不上 if 该有[p]["段"].split("-")[0] not in 跳})
    # 跳过的单独记一份，打印时只报条数；它们既不当缺（不建），也不当多（不删）。
    跳过们 = sorted({p for p in 对不上 if 该有[p]["段"].split("-")[0] in 跳})
    果 = {"天": 天, "根": 根, "在盘": len(现有), "该有": len(期望), "多": 多, "缺": 缺,
          "缺明细": [{"path": p, "段": 该有[p]["段"], "锚": 该有[p]["锚"],
                     "盘上段": (现有.get(p) or {}).get("段"),
                     "盘上锚": (现有.get(p) or {}).get("锚")}
                     for p in 缺],
          # 坏：造不出标签的针（余架的架号不在六架、缺说法）。以前静默跳过，柜看着绿、标签却缺。
          "坏": 坏,
          # 只到架的针一根标签都不出（2026-12-02 木木定），回执里点名，不许静默少算。
          "只到架": 只架, "只到架数": len(只架),
          "跳过": 跳过们, "跳过点名": sorted(跳),
          "删了": [], "建了": [], "没建": [], "备份": "", "成": None, "说": "",
          "干跑": bool(干跑)}
    if 干跑:
        果["说"] = _只架话(只架)
        return 果

    if 多:
        备 = os.fspath(备份到 or os.path.join(os.fspath(路径.工作区备份()),
                                              "标签-刷-%s-%s" % (天, _今())))
        for 源 in 多:
            到 = os.path.join(备, os.path.relpath(源, 根))
            os.makedirs(os.path.dirname(到), exist_ok=True)
            shutil.copy2(源, 到)
            os.remove(源)
            果["删了"].append(源)
        果["备份"] = 备

    if 缺:
        要建 = [e for e in 条目 if e["path"] in set(缺)]
        清单路径 = os.path.join(os.fspath(路径.针目录()), "清单-%s-补.json" % 天)
        os.makedirs(os.path.dirname(os.path.abspath(清单路径)), exist_ok=True)
        with open(清单路径, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"items": 要建}, f, ensure_ascii=False, indent=1)
        成, 说 = 建(清单路径, 要建)
        果["成"], 果["说"] = 成, 说
        if 成:
            果["建了"] = [e["path"] for e in 要建]
        else:
            # 建手说没建成：清单里那些一条都不算「建了」，单独列进「没建」，
            # 不许把「要建」全塞进「建了」糊弄过去（2026-12-03 全审第 7 条）。
            果["建了"] = []
            果["没建"] = [e["path"] for e in 要建]
    else:
        果["成"] = True
        果["说"] = "不缺，没建"
    只架话 = _只架话(只架)
    if 只架话:
        果["说"] = ("%s；%s" % (果["说"], 只架话)) if 果["说"] else 只架话
    return 果
