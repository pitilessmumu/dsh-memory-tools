# -*- coding: utf-8 -*-
"""延伸物盘点：把「记忆正本派生出来的全部延伸物」一次列全。

盘的是派生件——不产生内容、只跟着正本走、所以会过期的那些。
正本 = 工作区 记忆\\ 下的 md（十四份册子 + 轴 + 回执 + 段流水）。
每样都报：算什么 / 落在哪 / 有没有 / 正本比它新吗 / 谁生成 / 谁读。

不许猜：生成点、读取点都是扫代码扫出来的（.dsh-switchman\\v3\\run\\共用\\册 等），
扫不到就写「没找到」，不编模块名。sqlite 只以 mode=ro 打开数行数，一个字节都不写。

跑法（工作目录 = 工作区根）：
    .dsh-switchman\\voice\\.venv\\Scripts\\python.exe -X utf8 .dsh-switchman\\run\\延伸物盘点.py

只读扫描；产物落 .dsh-switchman\\work\\延伸物盘点-<日期>.md 和 .json。
"""
import io
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()            # .dsh-switchman\run\延伸物盘点.py
SW = HERE.parent.parent                    # .dsh-switchman
WS = SW.parent                             # default-workspace
SB = SW / "sandbox-v3"
册 = SW / "v3" / "run" / "共用" / "册"
正本 = WS / "记忆"
出货 = SW / "work"

没 = "没找到"
今天 = time.strftime("%Y-%m-%d")
今时 = time.strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- 小工具

def _when(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _mb(n):
    if n >= 1024 * 1024:
        return "%.1f MB" % (n / 1048576.0)
    if n >= 1024:
        return "%.0f KB" % (n / 1024.0)
    return "%d B" % n


def 正本最新():
    """记忆\\ 下所有正本文件里最新的 mtime；一份都没有就 None。"""
    best, best_p = 0.0, ""
    if not 正本.is_dir():
        return None, ""
    for p in 正本.rglob("*"):
        try:
            if not p.is_file():
                continue
            m = p.stat().st_mtime
        except OSError:
            continue
        if m > best:
            best, best_p = m, p
    return (best, best_p) if best else (None, "")


def _量文件(p):
    st = p.stat()
    return {"文件": 1, "字节": st.st_size, "mtime": st.st_mtime,
            "最晚": str(p)}


def _量目录(d):
    数, 字, 最, 最p = 0, 0, 0.0, ""
    for p in d.rglob("*"):
        try:
            if not p.is_file():
                continue
            st = p.stat()
        except OSError:
            continue
        数 += 1
        字 += st.st_size
        if st.st_mtime > 最:
            最, 最p = st.st_mtime, str(p)
    return {"文件": 数, "字节": 字, "mtime": 最, "最晚": 最p}


def _量(patt):
    """单个文件 / 目录 / glob 三种都认。回 (有没有, 量, 人话)。"""
    p = Path(patt)
    try:
        if p.is_dir():
            v = _量目录(p)
            有 = v["文件"] > 0
            return 有, v, ("%d 个文件，共 %s，最后改 %s" % (v["文件"], _mb(v["字节"]), _when(v["mtime"]))
                          if 有 else "目录在，但是空的")
        if p.is_file():
            v = _量文件(p)
            return True, v, "%s，最后改 %s" % (_mb(v["字节"]), _when(v["mtime"]))
        if any(c in str(p) for c in "*?["):
            父 = p.parent
            命 = sorted(父.glob(p.name)) if 父.is_dir() else []
            命 = [x for x in 命 if x.exists()]
            if 命:
                数, 字, 最 = 0, 0, 0.0
                for x in 命:
                    if x.is_dir():
                        v = _量目录(x)
                        数 += v["文件"]
                        字 += v["字节"]
                        最 = max(最, v["mtime"])
                    else:
                        st = x.stat()
                        数 += 1
                        字 += st.st_size
                        最 = max(最, st.st_mtime)
                if 数:
                    return True, {"文件": 数, "字节": 字, "mtime": 最, "最晚": ""}, \
                        "%d 个文件/份，共 %s，最后改 %s" % (数, _mb(字), _when(最))
                return False, None, "命中的都是空目录"
    except OSError as e:
        return False, None, "读不到（%s）" % type(e).__name__
    return False, None, "没有"


def _sqlite计数(p, 表):
    """只读打开，数几张表各多少行。表缺就跳过，不猜、不建。"""
    if not Path(p).is_file():
        return ""
    try:
        con = sqlite3.connect("file:%s?mode=ro" % str(p).replace("\\", "/"), uri=True, timeout=3)
        try:
            有 = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            段 = []
            for t in 表:
                if t in 有:
                    段.append("%s %d" % (t, con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]))
            return "；".join(段)
        finally:
            con.close()
    except Exception as e:
        return "数不出来（%s）" % type(e).__name__


def _json数(p, 键=None):
    try:
        d = json.load(io.open(str(p), encoding="utf-8"))
    except Exception:
        return ""
    if isinstance(d, dict):
        if 键 and isinstance(d.get(键), list):
            return "%s %d 条" % (键, len(d[键]))
        return "顶层 %d 个键" % len(d)
    if isinstance(d, list):
        return "%d 条" % len(d)
    return ""


def _行数(p):
    try:
        return sum(1 for _ in io.open(str(p), encoding="utf-8", errors="replace"))
    except Exception:
        return 0


# ---------------------------------------------------------------- 清单
# 域：记忆链路内 = 重建/检索这条链上的派生件；旁支 = 由记忆派生、但不参与检索。

清单 = [
    {
        "名": "语料-会话 md",
        "算": "记忆正本按会话切成的语料，提料那一步的产物",
        "落": str(SB / "origin" / "corpus" / "*.md"),
        "域": "记忆链路内",
        "生": "提料.py:273（并入(语料, 路径.语料()）",
        "读": "反查.py:50；索引新旧.py:97（算新旧时扫）",
    },
    {
        "名": "事标题 topics.md",
        "算": "语料的三层里的「事」，每条一个锚点范围",
        "落": str(SB / "origin" / "topics.md"),
        "域": "记忆链路内",
        "生": 没 + "（V3 现行链里只有读，没有写）",
        "读": "切词.py:350 parse_topics()；存储.py:317（只当提示语提一句）",
    },
    {
        "名": "索引库 v3.db",
        "算": "段表 segments、词频 terms、页键 page_key、轴行 axis_rows；字面检索全靠它",
        "落": str(SB / "index" / "v3.db"),
        "域": "记忆链路内",
        "生": "重建索引.py:393 建()（语料 → 建库子进程 → 语义 → 换名）",
        "读": "存储.py:273（connect 取段）；找相关.py:520/1038（页键、轴窗）",
        "数": lambda p: _sqlite计数(p, ["segments", "terms", "axis_rows"]),
    },
    {
        "名": "语义向量池 emb.npz",
        "算": "每段的 bge 向量；重建五步里「语义」那一步的产物",
        "落": str(SB / "index" / "emb.npz"),
        "域": "记忆链路内",
        "生": "语义.py:105 build()（写 :124 np.savez_compressed）",
        "读": "语义.py:130 search()；影子.py:121（建影子块时读）",
    },
    {
        "名": "影子块 shadow.npz + shadow.json",
        "算": "真人问法 → 它该命中的事实段；只进向量层、永不作为答案",
        "落": str(SB / "index" / "shadow.npz") + "；" + str(SB / "index" / "shadow.json"),
        "域": "记忆链路内",
        "生": "影子.py:106 建()（写 :170-175）",
        "读": "影子.py:41 _load()",
        "数": lambda p: (_json数(SB / "index" / "shadow.json", "items")
                        if p.endswith("shadow.npz") else ""),
    },
    {
        "名": "自述句 selfdesc.json",
        "算": "给段落配的一句「人话自述」，检索时当第二把尺子",
        "落": str(SB / "index" / "selfdesc.json"),
        "域": "记忆链路内",
        "生": 没 + "（自述.py 只有 _load/count/scores，没有 build）",
        "读": "自述.py:30 _load()",
        "数": lambda p: _json数(p),
    },
    {
        "名": "别名索引 _alias_index",
        "算": "抽屉里「找我的说法：…」那几行，现场从库里挑出来拼成内存表",
        "落": "只在进程里，不落盘",
        "域": "记忆链路内",
        "生": "找相关.py:266 _alias_index()（SELECT text LIKE '%找我的说法%'）",
        "读": "找相关.py:310 local_fallback()",
    },
    {
        "名": "决策索引 state\\决策索引.md",
        "算": "扫代码里的 # DECISION: 注记拼成的表，让「这决定为什么这么做」搜得到",
        "落": str(SB / "state" / "决策索引.md"),
        "域": "记忆链路内",
        "生": "重建索引.py:174 扫决策()（写 :217）",
        "读": "语料.py:386（当第 14 份语料源）",
    },
    {
        "名": "快照",
        "算": "记忆\\、run\\、v3\\ 代码、state、宿主 js 的一份打包；没有版本管理的那几样全靠它",
        "落": str(SW / "backups" / "快照-*"),
        "域": "旁支",
        "生": "快照.py:203 建()（:235 命名，落 .dsh-switchman\\backups）",
        "读": "快照.py:390 --回退（只回灌轴正本）",
    },
    {
        "名": "切词口径戳 .index-stamp",
        "算": "三行：建库时间 / 词表版本:单字开关:TOKENIZER_REV / 欠账",
        "落": str(SW / "v3" / "run" / ".index-stamp"),
        "域": "记忆链路内",
        "生": "重建索引.py:250 _写戳()（TOKENIZER_REV 在 切词.py:95）",
        "读": "索引新旧.py:129（拼口径比对）",
    },
    {
        "名": "段表缓存 _扫过",
        "算": "扫壳结果按壳缓存在进程里；新刀落下就整表重置",
        "落": "只在进程里，不落盘",
        "域": "记忆链路内",
        "生": "段表.py:130（_扫过[壳] = 记）",
        "读": "段表.py:131-134（同一进程内的下一次问）",
    },
    {
        "名": "段日期账 段日期.json",
        "算": "每段落在正本哪一天；语料那一步写的账",
        "落": str(SB / "state" / "段日期.json"),
        "域": "记忆链路内",
        "生": "语料.py:156 STAMPF（写 :183）",
        "读": "重建索引.py:117（抄正本时留底）",
        "数": lambda p: _json数(p),
    },
    {
        "名": "缺日期清单 缺日期.md",
        "算": "每次重建重写的「解析不出日期」的段清单",
        "落": str(SB / "state" / "缺日期.md"),
        "域": "记忆链路内",
        "生": "语料.py:479",
        "读": 没 + "（册里没有读它的地方）",
    },
    {
        "名": "针单 state\\针单.jsonl",
        "算": "压缩交接时由模型手写的一行一根针；程序只读不写",
        "落": str(SB / "state" / "针单.jsonl"),
        "域": "记忆链路内",
        "生": 没 + "（程序侧不写；路径.py:39 注明「模型手写」）",
        "读": 没 + "（册里没找到读它的地方）",
    },
    {
        "名": "针单收账 针单-收.jsonl",
        "算": "投过哪根针的收账，重跑靠它跳过",
        "落": str(SB / "state" / "针单-收.jsonl"),
        "域": "记忆链路内",
        "生": 没 + "（路径.py:270 只登记位置）",
        "读": 没 + "（册里没找到读它的地方）",
    },
    {
        "名": "抽屉柜 state\\抽屉柜.json",
        "算": "一格＝主体名＋一句说法，一根针＝一段坐标；抽屉树的正本账",
        "落": str(SB / "state" / "抽屉柜.json"),
        "域": "记忆链路内",
        "生": "抽屉.py:265 建柜()（:119 柜路径）",
        "读": "抽屉.py:2180（只读不写盘地取格）",
        "数": lambda p: _json数(p),
    },
    {
        "名": "抽屉视图 目录/账本/针表",
        "算": "抽屉柜给人看的三张镜像；派生自柜，不产生新事实",
        "落": str(SB / "reports" / "抽屉目录.md") + "；" + str(SB / "reports" / "抽屉账本.md") + "；" + str(SB / "reports" / "抽屉针表.md"),
        "域": "记忆链路内",
        "生": "抽屉.py:1596-1624（三张一起铺）",
        "读": "日审三件.py:42（--柜）；进门.py:74（进门要读账本）",
    },
    {
        "名": "邮箱树",
        "算": "投递按坐标落的那棵树：架 → 格 → [版本/子类] → 天",
        "落": str(SB / "邮箱树"),
        "域": "记忆链路内",
        "生": "投递.py:80 → 模块.件.上架（有生成，行号未定位）",
        "读": 没 + "（册里没找到读它的地方）",
    },
    {
        "名": "子代理语料 origin\\subagent-corpus",
        "算": "子代理会话单独切的语料；不进主库",
        "落": str(SB / "origin" / "subagent-corpus" / "*.md"),
        "域": "旁支",
        "生": "剥会话.py:392（写 subagent-corpus）",
        "读": 没 + "（主链读的是 subagent.db，不是这个目录）",
    },
    {
        "名": "沙箱记忆柜 sandbox-v3\\记忆",
        "算": "正本单向抄进 V3 的副本；重建之前那份快照",
        "落": str(SB / "记忆"),
        "域": "旁支",
        "生": "重建索引.py:83 抄正本()",
        "读": 没 + "（2026-11-13 起语料直接读正本）",
    },
    {
        "名": "空壳页 state\\空壳页.json",
        "算": "空壳会话的页账；空壳名单从它来",
        "落": str(SB / "state" / "空壳页.json"),
        "域": "旁支",
        "生": 没 + "（册里没找到写它的地方）",
        "读": 没 + "（册里没找到读它的地方）",
        "数": lambda p: _json数(p),
    },
    {
        "名": "空壳名单 reports\\空壳名单.md",
        "算": "空壳页的镜像，给人看的一张名单",
        "落": str(SB / "reports" / "空壳名单.md"),
        "域": "旁支",
        "生": 没 + "（v3\\run\\空壳报告.py:27 只写 work\\空壳报告-<天>.md，不写这一份）",
        "读": 没 + "（册里没找到读它的地方）",
    },
]


# ---------------------------------------------------------------- 盘

def 盘一项(it):
    if "不落盘" in it["落"]:
        return {"名": it["名"], "算什么": it["算"], "落在哪": it["落"], "域": it["域"],
                "有没有": "只在进程里，不落盘（用完就没）", "存在": True,
                "字节": 0, "最后修改": "", "正本更新": "判不了（不落盘）",
                "生成": it["生"], "读": it["读"]}

    p = it["落"].split("；")[0]
    有, v, 话 = _量(p)
    补 = ""
    try:
        数 = it.get("数")
        if 数 and 有:
            补 = 数(p) or ""
    except Exception as e:
        补 = "数不出来（%s）" % type(e).__name__
    if 补:
        话 = 话 + "；" + 补

    row = {
        "名": it["名"],
        "算什么": it["算"],
        "落在哪": it["落"],
        "域": it["域"],
        "有没有": 话 if 有 else "没有",
        "存在": bool(有),
        "字节": (v or {}).get("字节") if 有 else 0,
        "最后修改": _when(v["mtime"]) if 有 and v.get("mtime") else "",
        "生成": it["生"],
        "读": it["读"],
    }

    if not 有:
        row["正本更新"] = "判不了（它不在）"
    elif it["域"] == "记忆链路内" and "不落盘" in it["落"]:
        row["正本更新"] = "判不了（不落盘）"
    elif not v.get("mtime"):
        row["正本更新"] = "判不了（空壳）"
    else:
        row["正本更新"] = "是" if 本_最 and 本_最 > v["mtime"] else "否"
        if 本_最 and 本_最 > v["mtime"]:
            row["正本更新"] += "（%s 差 %s）" % ("正本新", _dur(本_最 - v["mtime"]))
    return row


def _dur(秒):
    秒 = int(max(0, 秒))
    if 秒 < 3600:
        return "%d 分钟" % (秒 // 60)
    if 秒 < 86400:
        return "%.1f 小时" % (秒 / 3600.0)
    return "%.1f 天" % (秒 / 86400.0)


def main():
    global 本_最
    本_最, 本_最p = 正本最新()

    rows = []
    for it in 清单:
        try:
            rows.append(盘一项(it))
        except Exception as e:
            rows.append({"名": it["名"], "算什么": it["算"], "落在哪": it["落"],
                         "域": it["域"], "有没有": "盘歪了（%s）" % type(e).__name__,
                         "存在": False, "字节": 0, "最后修改": "",
                         "正本更新": "判不了", "生成": it["生"], "读": it["读"]})

    没有 = [r for r in rows if not r["存在"]]
    没人生成 = [r for r in rows if r["生成"].startswith("没找到")]
    没人读 = [r for r in rows if r["读"].startswith("没找到")]
    过期 = [r for r in rows if r["正本更新"].startswith("是")]

    md = []
    md.append("# 延伸物盘点 — %s" % 今天)
    md.append("")
    md.append("生成于 %s。正本 = `%s`；正本最新 mtime = %s（`%s`）。"
              % (今时, 正本, _when(本_最) if 本_最 else "读不到", 本_最p))
    md.append("")
    md.append("「正本比它新吗」拿正本最新 mtime 跟它比；进程内、不落盘的写「判不了」。")
    md.append("注：正本最新那一笔若晚于这批成品（本次是同一晚 20:2x 建的），它们会一起标「过期」——"
              "那是同一次时差，不是每样各坏各的；要紧的是哪几样根本没有生成点。")
    md.append("「谁生成/谁读」是扫 `.dsh-switchman\\v3\\run\\共用\\册` 与 `v3\\*.py` 得到的，"
              "扫不到一律写「没找到」，不编。")
    md.append("")
    md.append("| 名字 | 算什么 | 落在哪 | 有没有 | 正本比它新吗 | 谁生成它 | 谁读它 | 域 |")
    md.append("|---|---|---|---|---|---|---|---|")
    for r in rows:
        md.append("| %s | %s | `%s` | %s | %s | %s | %s | %s |" % (
            r["名"], r["算什么"], r["落在哪"], r["有没有"], r["正本更新"],
            r["生成"], r["读"], r["域"]))
    md.append("")
    md.append("## 汇总")
    md.append("")
    md.append("一共盘出 **%d** 样：有 **%d** 样、没有 **%d** 样；"
              "「没人生成」**%d** 样、「没人读」**%d** 样；正本比它新（过期）**%d** 样。"
              % (len(rows), len(rows) - len(没有), len(没有),
                 len(没人生成), len(没人读), len(过期)))
    md.append("")
    md.append("- 没有的：" + ("、".join(r["名"] for r in 没有) if 没有 else "无"))
    md.append("- 没人生成的：" + ("、".join(r["名"] for r in 没人生成) if 没人生成 else "无"))
    md.append("- 没人读的：" + ("、".join(r["名"] for r in 没人读) if 没人读 else "无"))
    md.append("- 过期（正本比它新）的：" + ("、".join(r["名"] for r in 过期) if 过期 else "无"))
    md.append("")
    md.append("口径：「没找到」= 在 `v3\\run\\共用\\册` 和 `v3\\*.py` 里扫不到，**不等于盘上没人写**——"
              "针单、针单收、空壳页这几样 20:24 仍在更新，写者多半在 `模块\\` 或插件侧，还要再追一层。")
    md.append("")
    md.append("## 给任务清单用的子卡名")
    md.append("")
    md.append("「索引」那张卡底下，一样一个短名（直接往清单里填）：")
    md.append("")
    for r in rows:
        短 = r["名"].split("（")[0].split(" state")[0].split(" reports")[0].split(" origin")[0]
        短 = 短.replace("\\", "-").strip()
        md.append("- `%s`%s" % (短, "" if r["存在"] else "（现在没有）"))
    md.append("")

    出货.mkdir(parents=True, exist_ok=True)
    md_p = 出货 / ("延伸物盘点-%s.md" % 今天)
    js_p = 出货 / ("延伸物盘点-%s.json" % 今天)
    md_p.write_text("\n".join(md) + "\n", encoding="utf-8")
    out = {
        "生成": 今时,
        "正本": str(正本),
        "正本最新": _when(本_最) if 本_最 else "",
        "正本最新文件": str(本_最p),
        "共": len(rows),
        "有": len(rows) - len(没有),
        "没有": [r["名"] for r in 没有],
        "没人生成": [r["名"] for r in 没人生成],
        "没人读": [r["名"] for r in 没人读],
        "过期": [r["名"] for r in 过期],
        "项": rows,
    }
    js_p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print("共 %d 样 | 有 %d | 没有 %d | 没人生成 %d | 没人读 %d | 过期 %d"
          % (len(rows), len(rows) - len(没有), len(没有),
             len(没人生成), len(没人读), len(过期)))
    print(str(md_p))
    print(str(js_p))
    return 0


本_最 = 0.0
本_最p = ""

if __name__ == "__main__":
    sys.exit(main())
