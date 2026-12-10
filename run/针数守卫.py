# -*- coding: utf-8 -*-
"""针数守卫：一根针在三处都在，才算它活着。

木木 2026-11-17 06:27 说透的柜子实情，这条守卫就是照它写的：
  · 空格合法——柜子开过、东西后来挪走了、名字还留着，他没让撤，所以
    「柜里 0 根针」不是毛病，一个格都不报；
  · 一格底下本来就该挂很多根针（记忆插件 V3 那一格就是「应该有很多个针」），
    所以「多」不是错，绝不拿总数相减；
  · 针是线，一头拴轴上那一段、一头拴这个抽屉；抽屉里那天的实体是快捷方式。
    所以一根针要认的是「天 + 段」，不是「这一格共有几根」。

一根针逐处分：
  1) 柜（state\\抽屉柜.json）——有这根，后两处才有意义；
  2) 快捷方式树（sandbox-v3\\抽屉\\<架>\\<格>\\<天>\\<天>-<HHMM>-<x>.<y>-<名>.lnk）；
  3) 格文档（记忆\\抽屉.md）该格「抽屉：」底下那一行。
缺哪一处就点名哪一处，只报不动手：不补、不删、不改。
「文档里缺哪几行」只在这里算一次，`重铺 --只补` 直接调 对格()，不另抄一套口径。

退出码：0 三处都对得上；3 有缺的（红）；1 守卫自己读不到东西。
"""
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_HERE), "v3", "run"))
from 共用.册 import 抽屉  # noqa: E402
from 共用.册 import 路径 as 路径册  # noqa: E402

架名 = {1: "工具", 2: "事情", 3: "人", 4: "感情", 5: "物", 6: "推翻的东西"}
文档 = os.path.join("记忆", "抽屉.md")

# 格文档的针行只写到起点（「- 2026-11-02 00:27 → …」），分钟偶尔是手写的 x
# （「21:5x」），所以按「天 + 起点」认，x 当任意数字比。
RE_行时 = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}):([\d xX]{2})")
# 快捷方式名字：<天>-<HHMM>-<x>.<y>-<格名>.lnk（撞名时坐标后面多一个 -2）
RE_标签 = re.compile(r"^(?P<天>\d{4}-\d{2}-\d{2})-(?P<hh>\d{2})(?P<mm>\d{2})-"
                     r"(?P<x>\d+)\.(?P<y>\d+)-.+\.lnk$", re.I)


def 块们(文):
    """按 "## " 切成块：标题 → 块全文。"""
    出 = []
    for 块 in re.split(r"(?m)^(?=## )", 文):
        m = re.match(r"## (.+)", 块)
        if m:
            出.append((m.group(1).strip(), 块))
    return 出


def 针行(块):
    """块里「抽屉：」底下那几行针，拆成 [(天, 起点 "HH:MM")]。

    占位句「这一格还没挂针…」不是针，不算——2026-11-17 06:26 初跑时它把空格
    数成了「文档多一行」。块里根本没有「抽屉：」节时回 None。
    """
    i = 块.find("抽屉：")
    if i < 0:
        return None
    段 = 块[i + len("抽屉："):].split("\n---")[0]
    出 = []
    for ln in 段.splitlines():
        ln = ln.strip()
        if not ln.startswith("- ") or "还没挂针" in ln:
            continue
        m = RE_行时.search(ln)
        if m:
            出.append((m.group(1), "%s:%s" % (m.group(2), m.group(3))))
    return 出


def 名键(名):
    """「中文结构（中文何时算说完…）」→ 中文结构；也认「（X架 2.6）」那种后缀。"""
    return re.sub(r"[（(].*?[）)]\s*$", "", (名 or "").strip())


def 块界(文):
    """[(起, 止)]：每个 "## " 标题块的字符区间（重铺也用它切块）。"""
    起们 = [m.start() for m in re.finditer(r"(?m)^## ", 文)]
    return list(zip(起们, 起们[1:] + [len(文)]))


def 块表(文):
    """格文档切成块：[{起, 止, 标题, 文}]。"""
    return [{"起": s, "止": e,
             "标题": re.match(r"## (.+)", 文[s:]).group(1).strip(),
             "文": 文[s:e]}
            for s, e in 块界(文)]


def 认块(表, x, y, 名):
    """按坐标、名字给这一格挑块；挑不出（分数太低）回 None。

    打分不取「第一个像的」：推翻了的那几格名字只差一个「（推翻）」——6.4「换壳（推翻）」
    和 2.8「换壳」去括号之后一模一样，只按名字认会把两格的针行塞进同一块，2026-11-17
    06:32 就是这么把 `记忆\\抽屉.md` 写坏的（已从备份还原）。所以：
      · 标题里写着坐标且对得上，最硬（「（事情架 2.9）」这种）；
      · 名字里带（推翻）的，只配标题也带「推翻」的块，反之扣分；
      · 再比整名、前缀、去括号的主名。
    """
    最优, 最高 = None, 0
    k = 名键(名)
    是推翻 = "推翻" in 名
    候选 = []
    for b in 表:
        标题 = b["标题"]
        if ("推翻" in 标题) != 是推翻:     # 推翻的格只配推翻的块，反过来也一样
            continue
        分 = 0
        m = re.search(r"(\d+)\.(\d+)", 标题)
        if m and int(m.group(1)) == x and int(m.group(2)) == y:
            分 += 1000
        if 标题 == 名:
            分 += 100
        elif 标题.startswith(名):
            分 += 60
        if 名键(标题) == k:
            分 += 20
        elif k and k in 标题:
            分 += 10
        if 分:
            候选.append((分, b))
            if 分 > 最高:
                最优, 最高 = b, 分
    if 最高 >= 20:
        return 最优
    # 光靠「标题里有这个名字」认到的，只有唯一一个才算——两个都像就说不准了
    # （「球（挂件）」的「球」同时出现在「球和桌面挂件融合」和「悬浮球（球）」里）。
    像 = [b for 分, b in 候选 if 分 == 最高]
    return 像[0] if len(像) == 1 else None


def 钟同(a, b):
    """文档里的钟点和针上的起点比：小时按数字，分钟里的 x 当任意数字。"""
    if len(a) != 5 or len(b) != 5:
        return a == b
    if a[:2] != b[:2]:
        return False
    return all(ca in ("x", "X") or ca == cb for ca, cb in zip(a[3:], b[3:]))


def 对格(柜, 文=None):
    """逐格对一次格文档，回一份清单；守卫和重铺都从这一处拿答案。

    每一条：{"x", "y", "名", "针": [(天, 段), …], "态": "", "缺": [(天, 段), …]}
    「态」为空＝这一格有「抽屉：」节；"无节"＝有这一块但没有抽屉节；"无格"＝文档里
    整块找不到。柜里 0 根针的空格不进这份清单——空格合法（木木 06:27）。
    针只跟文档里的「天 + 起点」比：文档那一行本来只写到起点，终点在柜里。
    """
    if 文 is None:
        文 = open(文档, encoding="utf-8").read()
    表块 = 块表(文)
    出 = []
    for g in 柜.get("格") or []:
        x, y, 名 = g.get("x"), g.get("y"), g.get("名") or ""
        针们 = [(str(k.get("天") or ""), str(k.get("段") or ""))
                for k in (柜.get("针") or []) if [x, y] in (k.get("格") or [])]
        if not 针们:
            continue
        命中 = 认块(表块, x, y, 名)
        行们 = 针行(命中["文"]) if 命中 else None
        已用, 缺 = set(), []
        for 天, 段 in 针们:
            起 = 段.split("-")[0].strip()
            命中行 = None
            for i, (天2, 钟) in enumerate(行们 or []):
                if i not in 已用 and 天2 == 天 and 钟同(钟, 起):
                    命中行 = i
                    break
            if 命中行 is None:
                缺.append((天, 段))
            else:
                已用.add(命中行)
        出.append({"x": x, "y": y, "名": 名, "针": 针们,
                   "态": "" if 行们 is not None else ("无格" if 命中 is None else "无节"),
                   "缺": 缺})
    return 出


def 树指数():
    """把快捷方式树全翻一遍：{天: [{"坐标", "钟", "路"}]}，另回认不出名字的那批。

    「钟」是文件名里那四个数字（HHMM），起点、止点都认——生成器写的是段起点
    （生成.py 的 `钟 = 段.split("-")[0]`），早先手工建的那批有写止点的
    （2026-11-05-1727-2.6-中文结构.lnk 对的是 16:34-17:27 那根）。认不出名字的
    既不算在、也不拿去顶别的针。
    """
    根 = os.fspath(路径册.快捷方式树())
    出, 怪 = {}, []
    for 目录, _子, 件们 in os.walk(根):
        for 件 in 件们:
            if not 件.lower().endswith(".lnk"):
                continue
            m = RE_标签.match(件)
            if not m:
                怪.append(os.path.join(目录, 件))
                continue
            出.setdefault(m.group("天"), []).append({
                "坐标": "%d.%d" % (int(m.group("x")), int(m.group("y"))),
                "钟": m.group("hh") + m.group("mm"),
                "路": os.path.join(目录, 件),
            })
    return 出, 怪


def 取树(树, 天, 坐标, 钟们):
    """在这一天的标签里取一枚坐标对、钟点对得上的；取走就标用掉，别一根顶两针。"""
    for e in 树.get(天) or []:
        if e.get("用"):
            continue
        if e["坐标"] == 坐标 and e["钟"] in 钟们:
            e["用"] = True
            return e
    return None


def _点名(条们, 几条=4):
    话 = "、".join("%s %s" % (天, 段) for 天, 段 in 条们[:几条])
    if len(条们) > 几条:
        话 += "…（共 %d 根）" % len(条们)
    return 话


def main():
    柜 = 抽屉.读()
    if not os.path.exists(文档):
        print("针数守卫：读不到格文档 %s" % 文档)
        return 1
    表 = 对格(柜)
    树, 怪 = 树指数()

    红 = []
    缺文总 = 缺树总 = 针眼 = 0
    空格 = sum(1 for g in (柜.get("格") or [])
               if not [k for k in (柜.get("针") or []) if [g.get("x"), g.get("y")] in (k.get("格") or [])])
    for 条 in 表:
        x, y, 名, 针们 = 条["x"], 条["y"], 条["名"], 条["针"]
        针眼 += len(针们)
        缺树 = []
        for 天, 段 in 针们:
            起 = 段.split("-")[0].strip()
            止 = 段.split("-")[1].strip() if "-" in 段 else 起
            钟们 = (起.replace(":", ""), 止.replace(":", ""))
            if 取树(树, 天, "%d.%d" % (x, y), 钟们) is None:
                缺树.append((天, 段))
        缺文总 += len(条["缺"])
        缺树总 += len(缺树)

        话 = []
        if 条["态"] == "无格":
            话.append("格文档里整块没有这一格（柜里 %d 根针一根都没落纸）" % len(针们))
        elif 条["态"] == "无节":
            话.append("格文档这一块没有「抽屉：」节（%d 根针一根都没落纸）" % len(针们))
        if 条["缺"]:
            话.append("文档缺针行 %d 根：%s" % (len(条["缺"]), _点名(条["缺"])))
        if 缺树:
            话.append("抽屉里缺快捷方式 %d 个：%s" % (len(缺树), _点名(缺树)))
        if 话:
            红.append((len(条["缺"]) + 2 * len(缺树),
                       "%s架 %d.%d「%s」（柜里 %d 根）：%s"
                       % (架名.get(x, x), x, y, 名, len(针们), "；".join(话))))

    树多余 = [(天, e) for 天, es in 树.items() for e in es if not e.get("用")]

    print("针数守卫：柜里 %d 根针、%d 个针眼（一格挂几根就数几次）；空格 %d 个（合法，不报）。"
          % (len(柜.get("针") or []), 针眼, 空格))
    print("  三处合计：文档缺针行 %d 根（占 %d 个针眼的 %d%%），抽屉里缺快捷方式 %d 个。"
          % (缺文总, 针眼, round(缺文总 * 100.0 / (针眼 or 1)), 缺树总))
    if 怪:
        print("  名字认不出的标签 %d 个（没拿去顶任何针）：%s"
              % (len(怪), "、".join(os.path.basename(p) for p in 怪[:4])))
    if 树多余:
        样 = "、".join("%s %s" % (天, os.path.basename(e["路"])) for 天, e in 树多余[:4])
        print("  抽屉里 %d 个标签的针柜里已经没有（不算红，别删；点开看：%s%s）"
              % (len(树多余), 样, "…" if len(树多余) > 4 else ""))
    else:
        print("  抽屉里每一枚标签都认得回柜里的针。")

    if not 红:
        print("针数守卫：绿。%d 个有针的格，一根一根都对得上。" % len(表))
        return 0
    红.sort(key=lambda t: -t[0])
    print("针数守卫：红 %d 格（只报不动手，空格不算）。缺文档针行的跑「重铺 --只补」；"
          "缺快捷方式的先对柜里的天、段，再补标签。" % len(红))
    for _重, 话 in 红:
        print("  · " + 话)
    return 3


if __name__ == "__main__":
    sys.exit(main())
