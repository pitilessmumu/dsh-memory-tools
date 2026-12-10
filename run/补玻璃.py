# -*- coding: utf-8 -*-
"""补玻璃：底稿 + 全量玻璃重放 与 盘上正本 逐行配对，列出该补哪些笔。

只算、不写（默认干跑）；`--写` 才走 `轴模块.记一笔` 一笔一笔追加。

判据照回档：
  底稿 = axis\\版本\\ 里最早那份 `*-<天>.md`（那天第一次写正本之前的全文）；
  重放 = 回档.重放(底, 回档.这天的改动(编号们, 天, 全部笔))；
  盘上 = axis\\正本\\轴\\<天>.md；
  差异 = 逐行 diff（与 回档.差异们的 同一种 SequenceMatcher 口径）。
  轴行只认「- [号] [日期 ]起点-…」这种；欠账 `- [ ] …`、段数统计行不算轴行。

配对口径（木木 2026-11-24 定的）：
  两侧起点（段）都认得出、且各只有一行 → 「改」（原行=重放那行，新行=盘上那行）；
  起点相同但止点差出一小时的，是合并/拆分（整段改写），也不硬配，进「配不上」；
  一侧没有同段行 / 同段多行 / 段认不出 → 不硬配，整条进「配不上」清单；
  纯插入块 → 「补」，纯删除块 → 「删」（这类不用配、也不会认错）。
  「段」取盘上那一行认出来的起点：`- X 04:19:39-…` 取 04:19:39；
  带日期的新格式（`- N 2026-11-21 16:46:20-…`）取完整起点 `2026-11-21 16:46:20`。

用法：
  补玻璃.py                    干跑全部天（11-10 起；之前是机制前，不参与）
  补玻璃.py --天 2026-11-10    只跑一天
  补玻璃.py --写               先备份玻璃，再逐笔写（这一天/这些天）
  补玻璃.py --写 --天 2026-11-13
  干跑结果落 .dsh-switchman\\work\\补玻璃-干跑-<今天>.json（--写 落 -写-<时分>.json）

自验：干跑前后比 axis\\玻璃.jsonl 和 axis\\正本\\轴\\ 的 size/mtime/sha256，必须一致；
      不一致就退 2，不装作没动。

退出码：0 正常（有没有配不上都 0）；1 只有 --写 时写失败；2 跑不起来/自验失败。
"""
import difflib
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

WS = Path(__file__).resolve().parents[2]
SW = WS / ".dsh-switchman"
版本 = SW / "axis" / "版本"
正本 = SW / "axis" / "正本" / "轴"
玻璃 = SW / "axis" / "玻璃.jsonl"
备份根 = SW / "backups"
工作 = SW / "work"
轴模块路 = SW / "v3" / "run" / "模块" / "写轴" / "内部" / "轴模块.py"
谁 = "补玻璃（回档重放对盘上）"
天样子 = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------- 借回档那套

def _载回档():
    sys.path.insert(0, str(SW / "v3"))
    import 回档  # noqa: E402  只借用它的读法/重放/判据，不改它
    return 回档


def _载轴模块():
    import importlib.util
    spec = importlib.util.spec_from_file_location("_补玻璃_轴模块", str(轴模块路))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ---------------------------------------------------------------- 段与小工具

# `- A 04:19:39-21:45:04 …` / `- 04:19:39-21:45:04 …` / `- N1 2026-11-21 16:46:20- …`
# 欠账行 `- [ ] 2026-11-19 …` 不认（'- ' 后面不是号/时间）。
起点式 = re.compile(
    r"^- +"
    r"(?:([A-Za-z]{1,2}\d{0,2}) +)?"
    r"(?:(\d{4}-\d{2}-\d{2})[ T])?"
    r"(\d{1,2}[:.]\d{2}(?::\d{2})?)"
    r" *[-–—]"
)


def 认起点(行):
    """盘上/重放那一行认出来的起点（段）；认不出给空串。"""
    m = 起点式.match(str(行 or "").strip())
    if not m:
        return ""
    时 = m.group(3).replace(".", ":")
    if re.fullmatch(r"\d{1,2}:\d{2}", 时):
        时 += ":00"  # 老的 `04:32-06:11` 补齐到秒，好跟盘上对
    if m.group(2):
        return m.group(2) + " " + 时
    return 时


def 是轴候选(行):
    """像轴行那样以「- 」开头、又不是欠账 `- [ ]`/`- [x]` 的行（认不出起点时也要点名）。"""
    s = str(行 or "").strip()
    if not s.startswith("- "):
        return False
    return not re.match(r"^- +\[[ xX]?\]", s)


def 摘要(行, 长=60):
    文 = " ".join(str(行 or "").split())
    return 文 if len(文) <= 长 else 文[:长] + "…"


# 止点：起点式吃掉「起点-」之后，余下开头就是止点（日期可选、时分秒可选）
止点式 = re.compile(r"^\s*(?:(\d{4}-\d{2}-\d{2})[ T])?(\d{1,2}[:.]\d{2}(?::\d{2})?)")


def 止秒(行):
    """那一行的止点换成一整天里的秒数；认不出给 None。跨零点不去猜。"""
    s = str(行 or "").strip()
    m = 起点式.match(s)
    if not m:
        return None
    m2 = 止点式.match(s[m.end():])
    if not m2:
        return None
    时 = m2.group(2).replace(".", ":")
    if re.fullmatch(r"\d{1,2}:\d{2}", 时):
        时 += ":00"
    hh, mm, ss = (int(x) for x in 时.split(":"))
    return hh * 3600 + mm * 60 + ss


def 差秒(a, b):
    d = abs(a - b)
    return min(d, 86400 - d)


def 指纹(路们):
    """一组文件的 (相对路径, 字节, mtime_ns, sha256)；给自验用。"""
    结果 = []
    for p in 路们:
        try:
            st = p.stat()
            结果.append((str(p), st.st_size, st.st_mtime_ns,
                         hashlib.sha256(p.read_bytes()).hexdigest()))
        except OSError:
            结果.append((str(p), -1, -1, "（读不到）"))
    return 结果


# ---------------------------------------------------------------- 底稿

def 取底稿(天):
    """返回 (底路 或 None, 来源说法)。来源照 玻璃对账：最早那份当底。"""
    候选 = sorted(版本.glob("*-" + 天 + ".md")) if 版本.is_dir() else []
    if not 候选:
        return None, "没有底稿"
    名 = 候选[0].name
    版本号 = 名[: -len("-" + 天 + ".md")] if 名.endswith("-" + 天 + ".md") else 名
    return 候选[0], "最早留底 %s（共 %d 份）" % (版本号, len(候选))


def 读版本账():
    """版本.jsonl：天 → 条目（只留正本那几份的账）。"""
    账 = {}
    路 = SW / "axis" / "版本.jsonl"
    if not 路.is_file():
        return 账
    for ln in 路.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            条 = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(条, dict):
            continue
        m = re.search(r"(\d{4}-\d{2}-\d{2})\.md$", str(条.get("文件") or ""))
        if not m:
            continue
        账.setdefault(m.group(1), []).append(条)
    return 账


def 查无底稿线索(天, 玻璃条, 账, 现本路):
    """无底稿的天：版本账、玻璃已有笔、backups 里的同名副本各给一句实话。"""
    线索 = {"版本账": {}, "玻璃": {}, "备份副本": {}}

    条们 = 账.get(天, [])
    首 = 条们[0] if 条们 else None
    线索["版本账"] = {
        "条数": len(条们),
        "首条": None if not 首 else {
            "记于": 首.get("记于", ""),
            "文件": 首.get("文件", ""),
            "原sha1": 首.get("原sha1", ""),
            "方式": (首.get("改动内容") or {}).get("方式", ""),
            "谁": 首.get("谁", ""),
        },
    }

    笔 = [b for b in 玻璃条 if str(b["数"].get("天") or "") == 天]
    线索["玻璃"] = {
        "笔数": len(笔),
        "有原行的笔": sum(1 for b in 笔 if str(b["数"].get("原行") or "").strip()),
    }

    现sha = 指纹([现本路])[0][3] if 现本路.is_file() else "（正本不在）"
    副本 = []
    非正本同名 = 0
    if (SW / "backups").is_dir():
        for p in sorted((SW / "backups").rglob(天 + ".md")):
            try:
                st = p.stat()
                原 = p.read_bytes()
                h = hashlib.sha256(原).hexdigest()
                首行 = 原.decode("utf-8-sig", "replace").splitlines()[0] if 原 else ""
            except OSError:
                continue
            if not 首行.startswith("# 轴"):
                非正本同名 += 1  # axis-work\\segments 那种段表副本，不是正本
                continue
            副本.append({
                "路径": str(p.relative_to(SW)),
                "字节": st.st_size,
                "sha256": h[:12],
                "同现正本": (h == 现sha),
            })
    线索["备份副本"] = {
        "份数": len(副本),
        "与现本不同的": [c for c in 副本 if not c["同现正本"]],
        "同名非正本": 非正本同名,
    }

    # 一句人话：能不能找到能用的底
    首日在当天 = bool(首) and str(首.get("记于") or "")[:10] == 天
    if 首日在当天 and not str(首.get("原sha1") or "").strip() \
            and "新增" in str((首.get("改动内容") or {}).get("方式", "")):
        线索["一句话"] = ("版本账首条 %s 是「新增」、原sha 为空 → 当天文件从零建，"
                     "改前真身就是空（玻璃 %d 笔、有原行 %d 笔，拼不出别的旧文本）。"
                     "要用只能拿「空」当底（等于玻璃对账的『无留底』那一路），不算造假，但要你点头。"
                     % (首.get("记于", ""), len(笔), 线索["玻璃"]["有原行的笔"]))
    elif 线索["备份副本"]["与现本不同的"]:
        线索["一句话"] = ("backups 里 %d 份正本副本，其中 %d 份跟现本不同；但都是当天中途状态，"
                     "晚于该天起点，不能直接当底，找不到该天起点那份。"
                     % (线索["备份副本"]["份数"], len(线索["备份副本"]["与现本不同的"])))
    elif 副本:
        线索["一句话"] = ("backups 里 %d 份正本副本，sha256 全跟现本一样（是改后同一份，不是底）；"
                     "版本账 %d 条、玻璃原行 %d 笔也拼不出旧文本 —— 找不到。"
                     % (len(副本), len(条们), 线索["玻璃"]["有原行的笔"]))
    else:
        线索["一句话"] = ("backups 里找不到这一天的正本副本；版本账 %d 条、玻璃原行 %d 笔"
                     "也拼不出旧文本 —— 找不到。"
                     % (len(条们), 线索["玻璃"]["有原行的笔"]))
    return 线索


# ---------------------------------------------------------------- 配对

def 配一块(tag, 盘上行们, 重放行们):
    """把一个 diff 块配成笔；返回 (笔列表, 配不上列表, 备选)。"""
    笔, 配不上 = [], []
    盘轴 = [(x, 认起点(x)) for x in 盘上行们]
    重轴 = [(x, 认起点(x)) for x in 重放行们]
    盘轴 = [(x, k) for x, k in 盘轴 if k]
    重轴 = [(x, k) for x, k in 重轴 if k]

    if tag in ("insert", "delete"):
        侧 = 盘轴 if tag == "insert" else 重轴
        类型 = "补" if tag == "insert" else "删"
        for 行, k in 侧:
            笔.append({"类型": 类型, "段": k, "原行": "" if 类型 == "补" else 行,
                       "新行": 行 if 类型 == "补" else ""})
        # 纯插入/删除里认不出段的，不敢动手，列出来（非轴行不算）
        for 行 in (盘上行们 if tag == "insert" else 重放行们):
            if 是轴候选(行) and not 认起点(行):
                配不上.append({"侧": "盘上" if tag == "insert" else "重放",
                              "段": "", "行": 行, "原因": "段认不出，不敢补/删"})
        return 笔, 配不上, {"删": len(重轴) if tag == "delete" else 0,
                           "补": len(盘轴) if tag == "insert" else 0}

    盘键 = {}
    for 行, k in 盘轴:
        盘键.setdefault(k, []).append(行)
    重键 = {}
    for 行, k in 重轴:
        重键.setdefault(k, []).append(行)

    改数 = 0
    for k in sorted(set(盘键) & set(重键)):
        左 = 盘键[k]
        右 = 重键[k]
        if len(左) == 1 and len(右) == 1:
            # 起点相同、止点却差出一小时的，是「合并/拆分」那一路（整段改写），不当「改」硬配
            s左, s右 = 止秒(左[0]), 止秒(右[0])
            if s左 is not None and s右 is not None and 差秒(s左, s右) > 3600:
                配不上.append({"侧": "盘上", "段": k, "行": 左[0], "原因":
                              "起点相同但止点差约 %d 分钟（疑似合并/拆分，整段改写，不当「改」硬配）"
                              % (差秒(s左, s右) // 60)})
                配不上.append({"侧": "重放", "段": k, "行": 右[0], "原因":
                              "起点相同但止点差约 %d 分钟（疑似合并/拆分，整段改写，不当「改」硬配）"
                              % (差秒(s左, s右) // 60)})
                continue
            笔.append({"类型": "改", "段": k, "原行": 右[0], "新行": 左[0]})
            改数 += 1
        else:
            for 行 in 左:
                配不上.append({"侧": "盘上", "段": k, "行": 行,
                              "原因": "同段多行（盘上 %d / 重放 %d），配不清哪行对哪行"
                              % (len(左), len(右))})
            for 行 in 右:
                配不上.append({"侧": "重放", "段": k, "行": 行,
                              "原因": "同段多行（盘上 %d / 重放 %d），配不清哪行对哪行"
                              % (len(左), len(右))})
    for k in sorted(set(盘键) - set(重键)):
        for 行 in 盘键[k]:
            配不上.append({"侧": "盘上", "段": k, "行": 行,
                          "原因": "重放侧没有同段行（整段改写，不当「补」硬拆）"})
    for k in sorted(set(重键) - set(盘键)):
        for 行 in 重键[k]:
            配不上.append({"侧": "重放", "段": k, "行": 行,
                          "原因": "盘上侧没有同段行（整段改写，不当「删」硬拆）"})
    for 行 in 盘上行们:
        if 是轴候选(行) and not 认起点(行):
            配不上.append({"侧": "盘上", "段": "", "行": 行,
                          "原因": "是轴行样子但段认不出"})
    for 行 in 重放行们:
        if 是轴候选(行) and not 认起点(行):
            配不上.append({"侧": "重放", "段": "", "行": 行,
                          "原因": "是轴行样子但段认不出"})
    # 备选：整段重写若按「删光旧行 + 补上新行」机械拆，会是多少笔（这轮不采用，只报）
    return 笔, 配不上, {"删": len(重轴), "补": len(盘轴), "改": 改数}


# ---------------------------------------------------------------- 算一天

def 算一天(天, 回档, 编号们, 总笔, 记账):
    底路, 底来源 = 取底稿(天)
    现本路 = 正本 / (天 + ".md")
    结果 = {
        "天": 天,
        "底稿": 底路.name if 底路 else "",
        "底稿来源": 底来源,
        "盘上段数": None,
        "重放段数": None,
        "待补": {"补": 0, "改": 0, "删": 0, "合": 0},
        "笔": [],
        "配不上": [],
        "块": [],
        "非轴行差异": 0,
        "备选整段重写": {"删": 0, "补": 0},
    }
    if not 现本路.is_file():
        结果["错误"] = "盘上没有这一天的正本：" + str(现本路.relative_to(WS))
        return 结果

    try:
        盘上行们, _, _ = 回档.读轴(现本路)
    except Exception as e:  # noqa: BLE001
        结果["错误"] = "盘上正本读不开：%s" % e
        return 结果

    if 底路 is None:
        结果["无底稿线索"] = 查无底稿线索(天, 编号们, 记账, 现本路)
        # 盘上段数还是能数
        结果["盘上段数"] = sum(1 for x in 盘上行们 if 认起点(x))
        return 结果

    try:
        底行们, _, _ = 回档.读轴(底路)
        重放后, 问题, _说明 = 回档.重放(底行们, 回档.这天的改动(编号们, 天, 总笔))
    except Exception as e:  # noqa: BLE001
        结果["错误"] = "重放跑不起来：%s" % e
        return 结果
    结果["重放问题"] = 问题
    结果["盘上段数"] = sum(1 for x in 盘上行们 if 认起点(x))
    结果["重放段数"] = sum(1 for x in 重放后 if 认起点(x))

    for 块号, (tag, i1, i2, j1, j2) in enumerate(
            difflib.SequenceMatcher(a=盘上行们, b=重放后, autojunk=False).get_opcodes(), 1):
        if tag == "equal":
            continue
        左 = 盘上行们[i1:i2]
        右 = 重放后[j1:j2]
        左轴 = [x for x in 左 if 认起点(x)]
        右轴 = [x for x in 右 if 认起点(x)]
        结果["非轴行差异"] += (len(左) - len(左轴)) + (len(右) - len(右轴))
        if not 左轴 and not 右轴:
            continue
        笔, 配不上, 备选 = 配一块(tag, 左, 右)
        for b in 笔:
            b["天"] = 天
            b["块"] = 块号
            结果["笔"].append(b)
            结果["待补"][b["类型"]] += 1
        结果["待补"]["合"] += len(笔)
        for p in 配不上:
            p["天"] = 天
            p["块"] = 块号
            结果["配不上"].append(p)
        结果["块"].append({
            "块": 块号, "类型": tag,
            "盘上行": len(左), "重放行": len(右),
            "盘上轴行": len(左轴), "重放轴行": len(右轴),
            "配对成改": 备选.get("改", 0),
            "配不上": len(配不上),
            "备选删": 备选.get("删", 0), "备选补": 备选.get("补", 0),
        })
        结果["备选整段重写"]["删"] += 备选.get("删", 0)
        结果["备选整段重写"]["补"] += 备选.get("补", 0)
    return 结果


# ---------------------------------------------------------------- 报告

def 模式路():
    return 工作


def 打报告(每天, 合计, 玻璃前, 正本前, 玻璃后, 正本后):
    print("玻璃 %d 笔；正本 %d 天；目标 %d 天（机制前 %d 天不参与）"
          % (合计["玻璃笔数"], 合计["正本天数"], len(每天), 合计["机制前天"]))
    print("")
    for r in 每天:
        if r.get("错误"):
            print("%-12s 跑不起来：%s" % (r["天"], r["错误"]))
            continue
        if not r["底稿"]:
            线索 = r.get("无底稿线索") or {}
            print("%-12s → 待补 0 笔／配不上 —／底稿：没有（axis\\版本 无 *-%s.md）"
                  % (r["天"], r["天"]))
            continue
        d = r["待补"]
        print("%-12s → 待补 %d 笔（补%d/改%d/删%d）／配不上 %d 条（段 盘%d:重放%d）／底稿 %s"
              % (r["天"], d["合"], d["补"], d["改"], d["删"],
                 len(r["配不上"]), r["盘上段数"], r["重放段数"], r["底稿来源"]))
    print("")
    d = 合计["待补"]
    print("合计：待补 %d 笔（补%d/改%d/删%d），覆盖 %d 天；配不上 %d 条／%d 天；无底稿 %d 天；非轴行差异 %d 处"
          % (d["合"], d["补"], d["改"], d["删"], 合计["覆盖天"],
             len(合计["配不上"]), 合计["配不上天"], 合计["无底稿天"],
             合计["非轴行差异"]))
    # 配不上举例
    例 = 合计["配不上"][:8]
    if 例:
        print("")
        print("配不上举例（最多 8 条）：")
        for p in 例:
            print("  %s 块%s %s「%s」：%s" % (p["天"], p["块"], p["侧"],
                                         摘要(p["行"], 46), p["原因"]))
    # 无底稿三天的线索
    无底 = [r for r in 每天 if not r["底稿"] and not r.get("错误")]
    if 无底:
        print("")
        print("无底稿的天（能不能从别处找到底）：")
        for r in 无底:
            线索 = r.get("无底稿线索") or {}
            账 = 线索.get("版本账") or {}
            副 = 线索.get("备份副本") or {}
            print("  %s：版本账 %s 条；玻璃 %s 笔（有原行 %s 笔）；backups 正本副本 %s 份（另有段表同名 %s 份不算）"
                  % (r["天"], 账.get("条数", "?"),
                     (线索.get("玻璃") or {}).get("笔数", "?"),
                     (线索.get("玻璃") or {}).get("有原行的笔", "?"),
                     副.get("份数", "?"), 副.get("同名非正本", 0)))
            print("      → %s" % (线索.get("一句话") or "没有线索"))
    # 自验
    print("")
    玻璃好 = (玻璃前 == 玻璃后)
    正本好 = (正本前 == 正本后)
    print("自验：玻璃 %s（sha256 %s，字节 %s，mtime_ns %s）"
          % ("未动" if 玻璃好 else "被动了！",
             玻璃前[0][3][:12] if 玻璃前 else "（没有）",
             玻璃前[0][1] if 玻璃前 else "?",
             玻璃前[0][2] if 玻璃前 else "?"))
    print("     正本 %s（%d 个文件）" % ("未动" if 正本好 else "被动了！", len(正本前)))
    return 玻璃好 and 正本好


# ---------------------------------------------------------------- 写

def 真写(每天, 回档):
    待写 = [(r["天"], b) for r in 每天 for b in r["笔"]]
    if not 待写:
        print("没有待补的笔，不写（玻璃一个字节没动）。")
        return 0
    try:
        模 = _载轴模块()
    except Exception as e:  # noqa: BLE001
        print("轴模块载不进来，不写：%s" % e)
        return 1
    时分 = datetime.now().strftime("%Y%m%d-%H%M%S")
    备份 = 备份根 / ("玻璃补笔-" + 时分)
    备份.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(玻璃), str(备份 / "玻璃.jsonl"))
    print("先备份：%s" % 备份)
    print("写前玻璃：sha256 %s，%d 字节" % (指纹([玻璃])[0][3], 玻璃.stat().st_size))
    成 = 败 = 0
    for 天, b in 待写:
        try:
            模.记一笔(str(WS), 天, b["段"], "", b["类型"], b["原行"], b["新行"], "", 谁)
            成 += 1
        except Exception as e:  # noqa: BLE001
            败 += 1
            print("  写失败（%s %s）：%s" % (天, b["段"], e))
    print("写完：成 %d 笔、败 %d 笔" % (成, 败))
    print("写后玻璃：sha256 %s，%d 字节" % (指纹([玻璃])[0][3], 玻璃.stat().st_size))
    return 0 if 败 == 0 else 1


# ---------------------------------------------------------------- 入口

def 主(argv):
    要写 = False
    只要 = ""
    号 = 0
    while 号 < len(argv):
        词 = argv[号]
        if 词 == "--写":
            要写 = True
            号 += 1
        elif 词 == "--天":
            if 号 + 1 >= len(argv):
                print("--天 后面要跟一天（例：--天 2026-11-10）")
                return 2
            只要 = argv[号 + 1]
            号 += 2
        elif 词.startswith("--天="):
            只要 = 词[len("--天="):]
            号 += 1
        elif 词 in ("-h", "--帮助", "--help"):
            print(__doc__)
            return 0
        else:
            print("看不懂这个参数：%s（只认 --天 2026-11-10 / --写）" % 词)
            return 2
    if 只要 and not 天样子.match(只要):
        只要 = 只要.strip()

    if not 轴模块路.is_file():
        print("跑不起来：找不到 %s" % 轴模块路)
        return 2
    if not 玻璃.is_file():
        print("跑不起来：找不到 %s" % 玻璃)
        return 2
    try:
        回档 = _载回档()
    except Exception as e:  # noqa: BLE001
        print("跑不起来：回档载不进来（%s）" % e)
        return 2

    玻璃前 = 指纹([玻璃])
    正本前 = 指纹(sorted(正本.glob("*.md")))
    现本天 = sorted(p.stem for p in 正本.glob("*.md") if 天样子.match(p.stem))
    # 机制起点：版本留底最早那天；跟 玻璃对账 一个算法
    留底们 = sorted(版本.glob("*.md")) if 版本.is_dir() else []
    起点 = ""
    if 留底们:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", 留底们[0].name)
        起点 = m.group(1) if m else ""
    机制前 = [t for t in 现本天 if 起点 and t < 起点]
    目标 = [t for t in 现本天 if not 起点 or t >= 起点]
    if 只要:
        if 只要 not in 目标:
            print("没有可跑的天：%s（机制前或正本里没有这一天）" % 只要)
            return 2
        目标 = [只要]

    条们, 坏 = 回档.读玻璃()
    if not 条们:
        print("跑不起来：玻璃解析不出笔（%s）" % 坏)
        return 2
    编号们 = 回档.编号后(条们)
    总笔 = len(编号们)
    记账 = 读版本账()

    每天 = [算一天(t, 回档, 编号们, 总笔, 记账) for t in 目标]

    合计 = {
        "玻璃笔数": 总笔,
        "正本天数": len(现本天),
        "机制前天": len(机制前),
        "待补": {"补": 0, "改": 0, "删": 0, "合": 0},
        "覆盖天": 0,
        "配不上": [],
        "配不上天": 0,
        "无底稿天": 0,
        "非轴行差异": 0,
        "备选整段重写": {"删": 0, "补": 0},
    }
    for r in 每天:
        if r.get("错误"):
            continue
        for k in ("补", "改", "删", "合"):
            合计["待补"][k] += r["待补"][k]
        if r["待补"]["合"]:
            合计["覆盖天"] += 1
        if r["配不上"]:
            合计["配不上天"] += 1
            合计["配不上"].extend(r["配不上"])
        if not r["底稿"]:
            合计["无底稿天"] += 1
        合计["非轴行差异"] += r["非轴行差异"]
        for k in ("删", "补"):
            合计["备选整段重写"][k] += r["备选整段重写"][k]

    print("模式：%s" % ("写（真追加玻璃）" if 要写 else "干跑（一个字节都不写）"))
    玻璃后 = 指纹([玻璃])
    正本后 = 指纹(sorted(正本.glob("*.md")))
    if not 打报告(每天, 合计, 玻璃前, 正本前, 玻璃后, 正本后):
        print("自验失败：干跑不该动玻璃/正本。停下。")
        return 2

    结果 = {
        "生成于": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "模式": "写" if 要写 else "干跑",
        "玻璃": {
            "路径": str(玻璃.relative_to(WS)),
            "sha256": 玻璃前[0][3],
            "字节": 玻璃前[0][1],
            "mtime_ns": 玻璃前[0][2],
        },
        "起点": 起点,
        "机制前天": 机制前,
        "每天": 每天,
        "合计": 合计,
    }
    工作.mkdir(parents=True, exist_ok=True)
    if 要写:
        结路 = 工作 / ("补玻璃-写-%s.json" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    elif 只要:
        结路 = 工作 / ("补玻璃-干跑-%s.json" % 只要)
    else:
        结路 = 工作 / ("补玻璃-干跑-%s.json" % datetime.now().strftime("%Y%m%d"))
    结路.write_text(json.dumps(结果, ensure_ascii=False, indent=1), encoding="utf-8")
    print("")
    print("清单落盘：%s" % 结路.relative_to(WS))

    if 要写:
        return 真写(每天, 回档)
    return 0


if __name__ == "__main__":
    raise SystemExit(主(sys.argv[1:]))
