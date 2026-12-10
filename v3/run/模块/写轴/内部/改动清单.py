# -*- coding: utf-8 -*-
# DECISION: 改动清单是派生件——从玻璃.jsonl 按天重生成，永久保留、不设天数、不删笔 | when: 2026-11-11 | cause: 木木 11-11 06:01 定「永久保留、只留改的那一部分」；玻璃是源头，这份撕了能重来，不养第二份事实
# DECISION: 找工作区靠往上找「底下同时有 .dsh-switchman 和 .dsh-switchman\v3」的目录，不写死层数 | when: 2026-11-14 | cause: 11-14 从 v3 根搬进 内部\ 后，写死的三层 dirname 把玻璃算到不存在的路径，核() 一直退 2
"""轴改动清单：每一天的轴旁边立一份「这一天改过哪些笔」，永久保留。

木木 2026-11-11 06:01 定：
「这个东西可以永久保留……我们每改一笔，我们只要你改的那一部分……你把那个轴按天定文件……
你那个轴旁边就立个文件，就是说单独说改动当天轴改动清单……永久保留。」

所以这里只做三件事：
一、按天从 `.dsh-switchman\\axis\\玻璃.jsonl` 生成 `<正本>\\轴\\<天>-改动.md`——玻璃是源头，
    这一份是派生件，撕了能重生成（跟「表是派生件」同一条规矩）。
二、永久保留：没有「清旧」这一说，不设天数，不删笔。
三、只留改的那一部分：不抄整份轴，一笔一行，写清哪段、改前、改后、谁、批号、原话。

用法：
    python 改动清单.py --生成        全部天，缺的补、旧的按玻璃重写
    python 改动清单.py --天 2026-11-11
    python 改动清单.py --核          每天都有对应文件、笔数对得上（退 0 才算绿）
    python 改动清单.py --试          夹具，不碰真账
"""
import io
import json
import os
import sys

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

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 2026-11-14 06:31 修：这文件 11-14 从 v3 根搬进 v3\run\模块\写轴\内部\，写死的三层
# dirname 就不再是工作区根了——玻璃被算成 v3\run\模块\.dsh-switchman\axis\玻璃.jsonl
# （不存在），核() 一直退 2。搬家底下写死层数就是下一次断掉，所以改成往上找那个
# 「底下同时有 .dsh-switchman 和 .dsh-switchman\v3」的目录，找到就停；找不到才用文件所在层。
def _找工作区():
    这 = os.path.abspath(__file__)
    while True:
        上 = os.path.dirname(这)
        if (os.path.isdir(os.path.join(这, ".dsh-switchman", "v3"))
                or 上 == 这):
            return 这
        这 = 上


WS = _找工作区()
玻璃 = os.path.join(WS, ".dsh-switchman", "axis", "玻璃.jsonl")
正本轴 = os.path.join(WS, ".dsh-switchman", "axis", "正本", "轴")


def 玻璃路径():
    return os.environ.get("ERXIA_GLASS") or 玻璃


def 输出根():
    return os.environ.get("ERXIA_CHANGELOG_DIR") or 正本轴


def 读玻璃():
    出 = []
    try:
        with io.open(玻璃路径(), encoding="utf-8") as f:
            for 行 in f:
                if 行.strip():
                    try:
                        出.append(json.loads(行))
                    except ValueError:
                        continue
    except OSError:
        return []
    return 出


def 文件名(天):
    return "%s-改动.md" % 天


def 渲染(天, 条们):
    """一天一份，按记于排序；一笔一段，改前改后分开写。"""
    条们 = sorted(条们, key=lambda r: str(r.get("记于") or ""))
    行 = ["# %s 轴改动清单（永久保留）" % 天,
          "",
          "轴在 `%s.md`，这一份只记这一天轴上的改动：改哪一段、改之前、改之后、谁、批号、原话。" % 天,
          "源是 `.dsh-switchman\\axis\\玻璃.jsonl`——这一份是派生件，撕了能重生成。",
          "共 %d 笔。" % len(条们),
          ""]
    for i, r in enumerate(条们, 1):
        类型 = r.get("类型") or "改"
        行.append("## %d. %s %s%s" % (i, r.get("段") or "（没记段）", 类型,
                                      (" · " + r["批号"]) if r.get("批号") else ""))
        行.append("")
        if r.get("谁"):
            行.append("- 谁：%s" % r["谁"])
        if r.get("记于"):
            行.append("- 记于：%s" % r["记于"])
        if r.get("原话"):
            行.append("- 原话：「%s」" % r["原话"])
        原 = (r.get("原行") or "").strip()
        新 = (r.get("新行") or "").strip()
        行.append("")
        行.append("改之前：")
        行.append(("    " + 原) if 原 else "    （那时轴上还没有这一行）")
        行.append("")
        行.append("改之后：")
        行.append(("    " + 新) if 新 else "    （没记改之后的正文）")
        for 键 in ("归属日", "原文在", "对面"):
            if r.get(键):
                行.append("")
                行.append("- %s：%s" % (键, r[键]))
        行.append("")
    return "\n".join(行).rstrip("\n") + "\n"


def 生成(天=None):
    """按天写；给了天就只写那一天。返回写了几份。"""
    if os.environ.get("ERXIA_GLASS") and not os.environ.get("ERXIA_CHANGELOG_DIR"):
        # 夹具把玻璃改了道、却没给清单目录：不许把这批假账写进真正本轴。
        return 0
    全 = 读玻璃()
    if 天:
        全 = [r for r in 全 if str(r.get("天")) == str(天)]
    按天 = {}
    for r in 全:
        d = str(r.get("天") or "").strip()
        if d:
            按天.setdefault(d, []).append(r)
    根 = 输出根()
    os.makedirs(根, exist_ok=True)
    写了 = 0
    for d, 条们 in 按天.items():
        p = os.path.join(根, 文件名(d))
        文本 = 渲染(d, 条们)
        try:
            旧 = io.open(p, encoding="utf-8").read()
        except OSError:
            旧 = None
        if 旧 != 文本:
            with io.open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write(文本)
            写了 += 1
    return 写了


def 核():
    """每天有笔就得有清单、笔数对得上。量不出来（玻璃没了）退 2，不许假装绿。"""
    全 = 读玻璃()
    if not 全:
        说("核不出：玻璃一笔都没有（%s）" % 玻璃路径())
        return 2
    按天 = {}
    for r in 全:
        d = str(r.get("天") or "").strip()
        if d:
            按天.setdefault(d, []).append(r)
    坏 = []
    for d, 条们 in sorted(按天.items()):
        p = os.path.join(输出根(), 文件名(d))
        if not os.path.isfile(p):
            坏.append("%s 没有改动清单" % d)
            continue
        文本 = io.open(p, encoding="utf-8").read()
        if ("共 %d 笔" % len(条们)) not in 文本:
            坏.append("%s 笔数对不上（玻璃 %d 笔，清单里不是这个数）" % (d, len(条们)))
    if 坏:
        for x in 坏:
            说("不过：" + x)
        return 1
    说("对得上：%d 天、%d 笔，每天都有清单" % (len(按天), len(全)))
    return 0


def 试():
    """夹具：造四笔玻璃（补/改/虚拟轴/跨轴归入），核生成出来的清单对不对。"""
    import shutil
    import tempfile
    global 玻璃, 正本轴
    旧玻璃, 旧正本 = 玻璃, 正本轴
    tmp = tempfile.mkdtemp(prefix="改动清单-")
    对 = 错 = 0

    def 断(名, 条件, 详=""):
        nonlocal 对, 错
        if 条件:
            对 += 1
            说("  过  " + 名)
        else:
            错 += 1
            说("  不过 " + 名 + ("  <- " + 详 if 详 else ""))

    try:
        玻璃 = os.path.join(tmp, "玻璃.jsonl")
        正本轴 = os.path.join(tmp, "轴")
        os.makedirs(正本轴)
        笔们 = [
            {"天": "2026-11-11", "段": "05:21:10", "类型": "补", "批号": "A1", "谁": "二夏（木木批）",
             "原行": "", "新行": "- 05:21:10-05:45:00 [aef2fa70] 做了什么：甲",
             "原话": "批准", "记于": "2026-11-11 05:58:14"},
            {"天": "2026-11-11", "段": "04:52:50", "类型": "改", "批号": "A2", "谁": "二夏",
             "原行": "改前那一行", "新行": "改后那一行", "原话": "", "记于": "2026-11-11 06:00:00"},
            {"天": "2026-11-10", "段": "01:00", "类型": "虚拟轴", "批号": "", "谁": "程序",
             "原行": "", "新行": "这里是测试壳", "原话": "", "记于": "2026-11-10 19:35:10"},
            {"天": "2026-11-08", "段": "23:53-00:13", "类型": "跨轴归入", "批号": "", "谁": "程序",
             "原行": "", "新行": "整段归 2026-11-08", "原话": "", "记于": "2026-11-11 05:38:25",
             "归属日": "2026-11-08", "原文在": r"记忆\2026-11-07\23.53-00.13"},
        ]
        with io.open(玻璃, "w", encoding="utf-8", newline="\n") as f:
            for b in 笔们:
                f.write(json.dumps(b, ensure_ascii=False) + "\n")

        写 = 生成()
        断("生成 3 天 3 份", 写 == 3, "实际 %d" % 写)
        断("核绿", 核() == 0)
        p = os.path.join(正本轴, 文件名("2026-11-11"))
        文 = io.open(p, encoding="utf-8").read()
        断("同一天两笔都进去", "共 2 笔" in 文, 文[:200])
        断("写了改之前", "改前那一行" in 文)
        断("写了改之后", "改后那一行" in 文)
        断("写了批号和原话", ("A1" in 文) and ("批准" in 文))
        断("永久保留的字样在", "永久保留" in 文)
        断("不抄整份轴（没有别的段的正文）", "04:22:36" not in 文)

        # 少一份就得报
        os.remove(os.path.join(正本轴, 文件名("2026-11-10")))
        断("缺文件退 1", 核() == 1)
        生成()
        断("补回来又绿", 核() == 0)

        # 玻璃没了要老实退 2，不许假装绿
        os.remove(玻璃)
        断("量不出来退 2", 核() == 2)
    finally:
        玻璃, 正本轴 = 旧玻璃, 旧正本
        shutil.rmtree(tmp, ignore_errors=True)

    说("\n%d 过 / %d 不过" % (对, 错))
    return 0 if 错 == 0 else 1


# 2026-11-14 06:31 补：这文件搬进 内部\ 时把门口的 if __name__ 弄丢了，于是
# `python 改动清单.py --核` 什么都不干、退 0——假绿比红更坏（点头页 6 号就是这么红的）。
# 现在参数缺了退 2，不认识也退 2，只有真跑完才 0/1。
def 命令行(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--试" in argv:
        return 试()
    if "--核" in argv:
        return 核()
    天 = None
    if "--天" in argv:
        i = argv.index("--天")
        天 = argv[i + 1] if i + 1 < len(argv) else None
        if not 天:
            说("--天 后面要跟一个日子，例如 --天 2026-11-14")
            return 2
    if "--生成" in argv or 天:
        写 = 生成(天)
        说("生成了 %d 份（玻璃读到 %d 笔，清单目录 %s）" % (写, len(读玻璃()), 输出根()))
        return 0
    说("用法：python 改动清单.py --生成 | --天 2026-11-14 | --核 | --试")
    return 2


if __name__ == "__main__":
    sys.exit(命令行())
