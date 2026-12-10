# -*- coding: utf-8 -*-
"""玻璃对账：每一天，底稿 + 全量玻璃重放，轴正文跟盘上对不对得上（只演练，不写盘）。

底稿怎么取：
  这天有版本留底 → 取最早那份（版本留底就是「那次改动之前的全文」；最早那份 = 零改动版）。
  没有留底（新天 / 早期天）→ 拿「# <天> 时间主轴」+ 空行当底稿，只量得出「玻璃重放能退到哪」。

判据用回档自己的 --要一致（只比轴正文行；欠账块、标题、段数不归回档管）。

木木 2026-11-15 05:59 定的口径：这不是后台静默跑的东西，是人在「要退、要核、
心里没底」时主动敲一次，把改前改后摊在眼前看。所以它只照、不补、不退。
它不挂任何常驻：视图跟随已按木木 2026-11-15 23:57 的话退役（挪进
`.dsh-switchman\\backups\\视图跟随退役-20261115-2358\\`），要照就人敲这一条。
真退那一步（水下备用金对撞）归回档，不在这儿——这儿只拿水上那份（版本留底 + 玻璃）。

黄/红两档（木木 2026-11-24 定：历史不可考的天只标黄、不硬补、不改历史）：
  黄（★）= 差天里命中 `axis\\玻璃-黄星.jsonl` 的那些天：历史不可考（按段表整段重排
            没记账、只有空底、旧正则不认之类），只标黄、不加星号以外的处理。
  红     = 其余差天：账对不上，得补玻璃。

  黄星文件只手工追加；字段和「撤销」的写法见 `v3\\回档.py` 里 `路径_黄星()` 的说明。

暗差（木木 2026-11-24 定：只关「计数」、不并进红判）：
  回档的 `轴行差异()` 只从行首认轴正文行；差异里「不一样：盘上「…」／重放「…」」
  两侧都被包住，行首不是 `- `，所以一律不计——行都在、字不同的天会被判成过（假绿口子）。
  这里把「不一样」里两侧行头都像轴正文的条数单独数出来叫「暗差」：只显示、只进 JSON，
  不改红/黄/过的判定和退出码。暗差 0 的天不显示这几个字，输出跟以前一样干净。
  判据就用 `回档.轴行头样子`，不另造一套。


用法：
  玻璃对账.py                    照全部天，每天一行
  玻璃对账.py --天 2026-11-12    只照这一天
  玻璃对账.py --json             最后多打一行 JSON（手工/脚本收都行；视图跟随退役后没人自动收）
                                 `差天们` 每项带 标（黄/红）、星、处数、暗差、来源、原因；
                                 `暗差按天` 只列暗差非 0 的天，`暗差合计` 是汇总；
                                 `黄天数` / `红天数` 是汇总，`差` / `差天` 也照旧给。

退出码：0 = 全绿；1 = 有红；3 = 只黄不红（历史不可考，标黄不补）；2 = 跑不起来。
        旧调用方只判 0 / 非 0 也说得通。

测试改道（不碰真轴）：ERXIA_轴根=临时轴根、ERXIA_黄星=临时黄星账、
ERXIA_对账底稿=临时底稿目录。回档子进程会被 跑() 指到同一套玻璃/正本上。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

WS = Path(__file__).resolve().parents[2]
SW = WS / ".dsh-switchman"
回档 = SW / "v3" / "回档.py"  # 2026-11-16 00:53 回档真身只剩 V3 这一份，run 那份已删

# 2026-11-24：轴根可改道，测试用临时轴根；正常就是 SW/axis。
轴根 = Path(os.environ.get("ERXIA_轴根") or (SW / "axis"))
版本 = 轴根 / "版本"
正本 = 轴根 / "正本" / "轴"
玻璃 = 轴根 / "玻璃.jsonl"
黄星 = Path(os.environ.get("ERXIA_黄星") or (轴根 / "玻璃-黄星.jsonl"))
临时根 = Path(os.environ.get("ERXIA_对账底稿") or (SW / "work" / "_对账底稿"))

机制前 = "机制前"  # 还没开始留底的天：没有账是正常的，不记欠账、不进禁退名单


def 底稿(天):
    候选 = sorted(版本.glob("*-" + 天 + ".md")) if 版本.is_dir() else []
    if 候选:
        return 候选[0], "最早留底"
    p = 临时根 / (天 + ".md")
    p.write_text("# " + 天 + " 时间主轴\n\n", encoding="utf-8")
    return p, "无留底"


def 跑(参数):
    环境 = dict(os.environ)
    # 回档子进程要认同一套轴（测试用 ERXIA_轴根 改道时才有差别；平时与默认一致）。
    环境["ERXIA_GLASS"] = str(玻璃)
    环境["ERXIA_MEM"] = str(正本.parent)
    r = subprocess.run(
        [sys.executable, "-X", "utf8", str(回档)] + 参数,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=环境,
    )
    return r.returncode, (r.stdout or "") + (r.stderr or "")


_回档缓存 = {}


def 取回档():
    """把 回档.py 当模块载进来（只为借口径，不调它的主流程）；载不进来返回 None。

    读黄星、轴行头样子都从这儿取，口径只有回档那一份，这里不另造。
    失败原因记在 _回档缓存["错"]，读黄账时报一次。
    """
    if "模" in _回档缓存:
        return _回档缓存["模"]
    模 = None
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("二夏_回档_对账", str(回档))
        模 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(模)
    except Exception as e:
        _回档缓存["错"] = e.__class__.__name__ + "：" + str(e)
        模 = None
    _回档缓存["模"] = 模
    return 模


def 数暗差(出, 轴行头):
    """数「暗差」：回档差异里「不一样」且两侧行头都像轴正文的条数。

    回档的 轴行差异() 只从行首认轴正文行；「不一样：盘上「…」／重放「…」」两侧
    都被包住，行首不是 `- `，所以一律不计（行都在、字不同的天会被判过）。
    这里只数、只报，不改红/黄/过的判定。轴行头就是 回档.轴行头样子。
    回档列差异的上限是 40 条，超出的没列出来，这里也只数列出来的（跟处数同一口径）。
    """
    if 轴行头 is None:
        return 0
    数 = 0
    for 行 in 出.splitlines():
        s = 行.strip()
        if not s.startswith("不一样："):
            continue
        s = s[len("不一样："):]
        位 = s.find("」／重放「")
        if 位 < 0:
            continue
        左 = s[:位]
        右 = s[位 + len("」／重放「"):]
        if 左.startswith("盘上「"):
            左 = 左[len("盘上「"):]
        if 右.endswith("」"):
            右 = 右[:-1]
        if 轴行头.match(左.lstrip()) and 轴行头.match(右.lstrip()):
            数 += 1
    return 数


def 读黄账():
    """{天: 黄星记录}。直接借 回档.读黄星，口径只有一份。

    回档模块载不进来时：先在 stderr 说一句，然后当「没有黄星」算——
    差天一律判红（宁可误报红，也不静默放行）。
    """
    模 = 取回档()
    if 模 is None:
        print("读黄星账失败（差天一律按红算）：" + str(_回档缓存.get("错") or "回档载不进来"),
              file=sys.stderr)
        return {}
    try:
        return 模.读黄星()
    except Exception as e:
        print("读黄星账失败（差天一律按红算）：" + e.__class__.__name__ + "：" + str(e),
              file=sys.stderr)
        return {}


def 主(argv=None):
    参数 = list(sys.argv[1:] if argv is None else argv)
    只要 = ""
    if "--天" in 参数:
        i = 参数.index("--天")
        if i + 1 < len(参数):
            只要 = 参数[i + 1]
            参数 = 参数[:i] + 参数[i + 2:]
    要json = "--json" in 参数

    临时根.mkdir(parents=True, exist_ok=True)
    黄账 = 读黄账()
    轴行头 = getattr(取回档(), "轴行头样子", None)  # 数暗差用，判据只有回档那一份
    总笔 = len([1 for l in 玻璃.read_text(encoding="utf-8").splitlines() if l.strip()]) if 玻璃.is_file() else 0
    天们 = sorted(p.stem for p in 正本.glob("*.md") if re.match(r"^\d{4}-\d{2}-\d{2}$", p.stem))
    if 只要:
        天们 = [t for t in 天们 if t == 只要]
    # 机制起点：玻璃／版本留底是哪天才有的。那天之前没有账是正常的，不参与对账。
    留底们 = sorted(版本.glob("*.md")) if 版本.is_dir() else []
    起点 = re.search(r"(\d{4}-\d{2}-\d{2})", 留底们[0].name).group(1) if 留底们 else ""

    print("玻璃 %d 笔；正本 %d 天；留底机制起点 %s" % (总笔, len(天们), 起点 or "（无）"))
    print("")

    过, 差天们, 机制前天 = [], [], []
    来源们, 暗差们 = {}, {}
    for 天 in 天们:
        if 起点 and 天 < 起点:
            机制前天.append(天)
            print("%-12s %-8s 不参与对账（那时候还没有留底，本来就没有）" % (天, 机制前))
            continue
        稿, 来源 = 底稿(天)
        来源们[天] = 来源
        _, 出 = 跑(["--天", 天, "--底", str(稿), "--退到", str(总笔), "--要一致"])
        暗差 = 数暗差(出, 轴行头)
        暗差们[天] = 暗差
        暗差尾 = ("  暗差 %d 处" % 暗差) if 暗差 else ""
        if "轴正文对得上" in 出 or "跟盘上一样" in 出:
            过.append(天)
            print("%-12s %-8s 过（轴正文对得上）%s" % (天, 来源, 暗差尾))
            continue
        处 = re.search(r"轴正文跟盘上差 (\d+) 处", 出)
        处数 = int(处.group(1)) if 处 else None
        说明 = 黄账.get(天)
        标 = "黄" if 说明 else "红"
        差天们.append({
            "天": 天,
            "标": 标,
            "星": str(说明.get("星") or "") if 说明 else "",
            "处数": 处数,
            "暗差": 暗差,
            "来源": 来源,
            "原因": str(说明.get("原因") or "") if 说明 else "",
        })
        print("%-12s %-8s 差 %s 处%s%s" % (
            天, 来源, ("?" if 处数 is None else str(处数)),
            " ★黄" if 标 == "黄" else " 红", 暗差尾,
        ))

    黄 = [r for r in 差天们 if r["标"] == "黄"]
    红 = [r for r in 差天们 if r["标"] == "红"]
    无底稿 = [t for t in 天们 if 来源们.get(t) == "无留底"]
    暗差合计 = sum(暗差们.values())

    print("")
    片 = []
    if 过:
        片.append("对得上 %d 天" % len(过))
    if 黄:
        片.append("黄 %d 天（%s）★" % (len(黄), "、".join(r["天"] for r in 黄)))
    if 红:
        片.append("红 %d 天（%s）" % (len(红), "、".join(r["天"] for r in 红)))
    if 机制前天:
        片.append("机制前 %d 天不参与" % len(机制前天))
    一句话 = "玻璃 %d 笔；%s" % (总笔, "；".join(片) if 片 else "没有可量的天")
    # 暗差只提示、不改判定：0 就一个字都不加，输出跟以前一样干净。
    if 暗差合计:
        一句话 += "；暗差合计 %d 处（内容不同但不算红，只提示）" % 暗差合计
    print(一句话)

    if 黄:
        print("")
        print("黄（★ 历史不可考，只标黄、不硬补）：")
        for r in 黄:
            print("  %-12s %-8s 差 %s 处 —— %s" % (
                r["天"], r["星"] or "★",
                "?" if r["处数"] is None else r["处数"],
                r["原因"] or "（黄星没写原因）",
            ))
    if 红:
        print("")
        print("红（账对不上，要补玻璃）：%s" % "、".join(r["天"] for r in 红))

    if 要json:
        print(json.dumps({
            "总笔": 总笔,
            "天数": len(天们),
            "起点": 起点,
            "过": 过,
            "差": [r["天"] for r in 差天们],
            "差天": len(差天们),
            "差天们": 差天们,
            "暗差按天": {t: n for t, n in 暗差们.items() if n},
            "暗差合计": 暗差合计,
            "黄": [r["天"] for r in 黄],
            "红": [r["天"] for r in 红],
            "黄天数": len(黄),
            "红天数": len(红),
            "无底稿": 无底稿,
            "机制前": 机制前天,
            "一句话": 一句话,
        }, ensure_ascii=False))

    if not 回档.is_file():
        print("跑不起来：找不到 %s" % 回档, file=sys.stderr)
        return 2
    if 红:
        return 1
    if 黄:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(主())
