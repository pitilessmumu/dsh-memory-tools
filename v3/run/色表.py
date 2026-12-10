# -*- coding: utf-8 -*-
"""轴颜色表：把正本轴的段行与门二结论账按 (天, 会话前8, 段起到秒) 对齐，铺成一张带底色的 xlsx。

一格一行 = 轴上的一个段。底色 = 当前档（绿/红/黄-未核/黄-已核/欠判/未判；账上判了「跳过」不铺），
文字一律留着：哪一栏来自轴、哪一栏来自账，看列名就知道。

灰底上的三个词（木木 2026-12-10 03:25 定、03:29 拆开）：
  欠标 = 12-10 起、账上判过了、轴上还没写色（判了没落到轴上）
  欠判 = 12-10 起、账上也没记录、轴上也没色（这一刀压根没判过）
  未判 = 再往前的没色段，不追账（默认不列，要看才加 --全量）
欠标、欠判都写红字，都进顶部统计，分开报。

只读：正本轴 `.dsh-switchman\\axis\\正本\\轴\\<天>.md` 与账 `.dsh-switchman\\state\\门二.jsonl`。
一个字节都不往 `记忆\\`、`.dsh-switchman\\axis\\`、`.dsh-switchman\\state\\` 写。

跑法：
    python .dsh-switchman\\v3\\run\\色表.py                       # 只列 12-10 起的账，写到 inbox\\二夏文档\\二夏-轴颜色表.xlsx
    python .dsh-switchman\\v3\\run\\色表.py --全量                # 从 2026-11-01 起全列
    python .dsh-switchman\\v3\\run\\色表.py --从 2026-12-01 --到 2026-12-10
    python .dsh-switchman\\v3\\run\\色表.py --json                # 干跑，只打统计不写文件

退 0 = 干完；退 1 = 出错（说清卡在哪）。
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

此处 = os.path.dirname(os.path.abspath(__file__))
根 = os.path.abspath(os.path.join(此处, "..", "..", ".."))

列名 = ["天", "段起", "会话", "段号", "色", "档", "N", "M",
        "缺口", "缺的骨头", "核否", "结论", "变色时间", "摘要序号"]
列宽 = {"天": 11, "段起": 22, "会话": 10, "段号": 6, "色": 12, "档": 10,
        "N": 5, "M": 5, "缺口": 6, "缺的骨头": 80, "核否": 6, "结论": 52,
        "变色时间": 19, "摘要序号": 9}

底色 = {
    "绿": "C6EFCE",
    "红": "FFC7CE",
    "黄-未核": "FFEB9C",
    "黄-已核": "FFD966",
    "未判": "D9D9D9",
}

# 段行头：`- A 21:56:23-00:15:13 [3954db17]`；起止都可能带日期（跨天段），也可能整行没有段号
# （2026-11-04 的 `- 00:00:00-00:22:57`）。号只认字母号（A..Z、AA、N1）。
段行 = re.compile(
    r"^- (?:(?P<号>[A-Z]{1,2}\d?)\s+)?"
    r"(?:(?P<起日>\d{4}-\d{2}-\d{2})\s+)?(?P<起>\d{2}:\d{2}:\d{2})\s*[-–]\s*"
    r"(?:(?P<止日>\d{4}-\d{2}-\d{2})\s+)?(?P<止>\d{2}:\d{2}:\d{2})\s*"
    r"\[(?P<壳>[0-9a-fA-F]{6,})\]"
)
# 行尾尾标（补·批号 / 改·批号）先摘掉，再认 `｜色：`
尾标 = re.compile(r"(?:[｜|]\s*(?:补|改)\s*[·・][^｜|]*)+$")
色栏 = re.compile(r"[｜|]\s*色\s*[：:]\s*(.*)$")


class 出错(Exception):
    pass


# 新账起点：写死的常量，绝不跟系统日期走（木木 2026-12-10 03:30 定）。
# 跟日期走的话，过一天 12-10 那些欠账就从表上掉下去了；止点才是「到今天」。
新账起点 = datetime.date(2026, 12, 10)


def 读轴(根, 天们):
    """读范围内每天的正本轴，回 (段行们, 欠账占位行数, 坏行们)。"""
    轴目录 = os.path.join(根, ".dsh-switchman", "axis", "正本", "轴")
    段行们 = []
    占位 = 0
    坏行们 = []
    读过 = []
    for 天 in 天们:
        p = os.path.join(轴目录, "%s.md" % 天)
        try:
            with open(p, encoding="utf-8-sig") as f:
                行们 = f.read().splitlines()
        except OSError as e:
            raise 出错("轴正本读不到：%s（%s）" % (p, e))
        读过.append(天)
        日 = datetime.date.fromisoformat(天)
        for 序, 行 in enumerate(行们, 1):
            if not 行.startswith("- "):
                continue
            m = 段行.match(行)
            if not m:
                # `- [ ] ... 缺：判断不了` 这类是欠账占位，不是段行；别的真是坏行就报出来
                if "缺：判断不了" in 行 or 行.startswith("- [ ]") or 行.startswith("- [x]"):
                    占位 += 1
                else:
                    坏行们.append("%s:%d %s" % (天, 序, 行[:60]))
                continue
            起日 = m.group("起日")
            起 = datetime.datetime.combine(
                datetime.date.fromisoformat(起日) if 起日 else 日,
                datetime.time.fromisoformat(m.group("起")),
                tzinfo=datetime.timezone(datetime.timedelta(hours=8)),
            )
            原行 = 行
            去尾 = 尾标.sub("", 原行)
            m色 = 色栏.search(去尾)
            色文 = m色.group(1).strip() if m色 else ""
            段行们.append({
                "天": 天,
                "起日": 起日 or 天,
                "起": 起,
                "起文": (m.group("起日") + " " if m.group("起日") else "") + m.group("起"),
                "止文": (m.group("止日") + " " if m.group("止日") else "") + m.group("止"),
                "会话": m.group("壳")[:8].lower(),
                "段号": m.group("号") or "",
                "色文": 色文,
                "行号": 序,
            })
    return 段行们, 占位, 坏行们, 读过


def 归色(色文):
    """把轴上的色文归到五档之一，回 (类别, 结论)。认不出的按未判算并留着原文。"""
    文 = (色文 or "").strip()
    if not 文 or 文.startswith("未判"):
        return "未判", ""
    if 文.startswith("绿"):
        return "绿", ""
    if 文.startswith("红"):
        return "红", ""
    if 文.startswith("黄-未核") or 文.startswith("黄－未核"):
        return "黄-未核", ""
    for 头 in ("黄-已核：", "黄-已核:", "黄－已核：", "黄－已核:"):
        if 文.startswith(头):
            return "黄-已核", 文[len(头):].strip()
    if 文.startswith("黄-已核") or 文.startswith("黄－已核"):
        return "黄-已核", 文.split("-", 1)[-1].split("核", 1)[-1].lstrip("：: ").strip()
    return "未判", ""


def 读账(根):
    """读门二结论账，同一段取最后写的一条。回 (按段索引, 跳过行数, 段数)。"""
    p = os.path.join(根, ".dsh-switchman", "state", "门二.jsonl")
    try:
        with open(p, encoding="utf-8-sig") as f:
            行们 = f.read().splitlines()
    except OSError as e:
        raise 出错("门二账读不到：%s（%s）" % (p, e))
    最新 = {}
    坏 = 0
    条数 = 0
    for 序, 行 in enumerate(行们, 1):
        s = 行.strip()
        if not s:
            continue
        try:
            条 = json.loads(s)
        except ValueError:
            坏 += 1
            continue
        try:
            键 = (str(条["天"]), str(条["会话"])[:8].lower(), int(条["段起毫秒"]) // 1000)
        except (KeyError, TypeError, ValueError):
            坏 += 1
            continue
        条数 += 1
        旧 = 最新.get(键)
        新写于 = str(条.get("写于") or "")
        if 旧 is None or (新写于, 序) >= (旧[0], 旧[1]):
            最新[键] = (新写于, 序, 条)
    return {k: v[2] for k, v in 最新.items()}, 坏, 条数


def 压骨头(缺):
    片 = []
    for x in (缺 or []):
        s = str(x).strip()
        if s:
            片.append(s)
    句 = "；".join(片)
    if len(句) > 200:
        句 = 句[:200] + "…"
    return 句


def 整数(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def 组装(段行们, 账):
    """按 (天, 会话, 段起秒) 对齐；账里那一条挂到轴上那一行。回 (行们, 账未对上, 重复)。"""
    索引 = {}
    for i, r in enumerate(段行们):
        索引.setdefault((r["天"], r["会话"], int(r["起"].timestamp())), []).append(i)
        if r["起日"] != r["天"]:
            索引.setdefault((r["起日"], r["会话"], int(r["起"].timestamp())), []).append(i)
    仅壳钟 = {}
    for i, r in enumerate(段行们):
        仅壳钟.setdefault((r["会话"], int(r["起"].timestamp())), []).append(i)

    挂上 = {}
    未对上 = []
    for 键, 条 in 账.items():
        天, 壳, 秒 = 键
        候选 = 索引.get(键)
        匹配方式 = "天+壳+秒"
        if not 候选:
            候选 = 仅壳钟.get((壳, 秒))
            匹配方式 = "壳+秒"
        if not 候选:
            未对上.append({"天": 天, "会话": 壳, "段起秒": 秒, "档": 条.get("档"),
                           "写于": 条.get("写于")})
            continue
        if len(候选) > 1:
            挂上.setdefault(候选[0], []).append((条, 匹配方式 + "(多个候选)"))
        else:
            挂上.setdefault(候选[0], []).append((条, 匹配方式))

    行们 = []
    重复 = 0
    for i, r in enumerate(段行们):
        条目们 = 挂上.get(i) or []
        if len(条目们) > 1:
            重复 += 1
        条 = 条目们[0][0] if 条目们 else None
        类别, 结论 = 归色(r["色文"])
        档 = str(条.get("档") or "") if 条 else ""
        N = 整数(条.get("N")) if 条 else None
        M = 整数(条.get("M")) if 条 else None
        行们.append({
            "天": r["天"],
            "段起": r["起文"],
            "会话": r["会话"],
            "段号": r["段号"],
            "色": 类别,
            "色文": r["色文"],
            "档": 档,
            "N": N,
            "M": M,
            "缺口": (N - M) if (N is not None and M is not None) else None,
            "缺的骨头": 压骨头(条.get("缺")) if 条 else "",
            "核否": "已核" if 类别 == "黄-已核" else ("欠核" if 类别 == "黄-未核" else ""),
            "结论": 结论 if 类别 == "黄-已核" else "",
            "变色时间": str(条.get("写于") or "") if 条 else "",
            "摘要序号": 条.get("摘要序号") if 条 else None,
            "跳过": 档 == "跳过",
            "_序": i,
        })
    行们.sort(key=lambda x: (x["天"], 段行们[x["_序"]]["起"], x["_序"]))
    return 行们, 未对上, 重复


def 算欠账(根, 窗口起, 今天):
    """12-10 起（窗口起～今天）里轴上还没写色的段，按账上有没有档拆成两种：
    欠标 = 账上判过了、轴上没落；欠判 = 这一刀压根没判过。表里可以不列这几天，
    这个数照样算真——欠账不能因为没显示就不算。"""
    轴目录 = os.path.join(根, ".dsh-switchman", "axis", "正本", "轴")
    窗口天 = []
    d = 窗口起
    while d <= 今天:
        天 = d.isoformat()
        if os.path.isfile(os.path.join(轴目录, "%s.md" % 天)):
            窗口天.append(天)
        d += datetime.timedelta(days=1)
    if not 窗口天:
        return {"欠标": 0, "欠判": 0, "合计": 0, "明细": []}
    段行们, _, _, _ = 读轴(根, 窗口天)
    账, _, _ = 读账(根)
    行们, _, _ = 组装(段行们, 账)
    欠 = [r for r in 行们 if r["色"] == "未判" and not r["跳过"]]
    标 = [r for r in 欠 if r["档"]]
    判 = [r for r in 欠 if not r["档"]]
    return {
        "欠标": len(标),
        "欠判": len(判),
        "合计": len(欠),
        "明细": [{"天": r["天"], "段起": r["段起"], "会话": r["会话"], "段号": r["段号"],
                  "档": r["档"], "种": "欠标" if r["档"] else "欠判"} for r in 欠],
    }


def 统计(行们, 未对上, 账条数, 占位, 坏行们, 读过, 重复, 欠账=None, 窗口起=None):
    窗口文 = 窗口起.isoformat() if 窗口起 else None

    def 显色(r):
        # 表里怎么写就怎么数：新段（12-10 起）轴上没色 = 账上有档写「欠标」、没档写「欠判」；
        # 老段没色才是「未判」，不追账。
        if 窗口文 and r["色"] == "未判" and not r["跳过"] and r["天"] >= 窗口文:
            return "欠标" if r["档"] else "欠判"
        return r["色"]

    色数 = {}
    for r in 行们:
        显 = 显色(r)
        色数[显] = 色数.get(显, 0) + 1
    期望 = {"绿": "绿", "红": "红", "黄-未核": "黄", "黄-已核": "黄"}
    冲突 = [r for r in 行们 if r["色"] in 期望 and r["档"] and r["档"] != "跳过"
            and not r["档"].startswith(期望[r["色"]])]
    有账 = sum(1 for r in 行们 if r["档"] or r["N"] is not None)
    欠账 = 欠账 or {"欠标": 0, "欠判": 0, "合计": 0, "明细": []}
    return {
        "生成于": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "天数": len(读过),
        "起": 读过[0] if 读过 else None,
        "止": 读过[-1] if 读过 else None,
        "总行数": len(行们),
        "各色": {k: 色数.get(k, 0) for k in ("绿", "红", "黄-未核", "黄-已核",
                                             "欠标", "欠判", "未判")},
        "跳过": sum(1 for r in 行们 if r["跳过"]),
        "有账的段": 有账,
        "账原始条数": 账条数,
        "欠标": 欠账["欠标"],
        "欠判": 欠账["欠判"],
        "欠账": 欠账["合计"],
        "欠账明细": 欠账["明细"],
        "色档冲突": [{"天": r["天"], "段起": r["段起"], "色": r["色"], "档": r["档"]}
                     for r in 冲突],
        "账没对上轴": 未对上,
        "重复挂账": 重复,
        "欠账占位行": 占位,
        "认不出的轴行": 坏行们,
    }

def 写表(行们, 出, 生成于, 窗口起=None):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
    except ImportError as e:
        raise 出错("缺 openpyxl：%s（换 dsh runtime 自带的 python 跑）" % e)

    书 = Workbook()
    页 = 书.active
    页.title = "轴颜色表"
    末列 = get_column_letter(len(列名))

    说明 = ("轴颜色表 · 生成于 %s · 底色=当前档，文字留着来历；"
            "旧段未判不追账，新段必须有颜色" % 生成于)
    页.merge_cells("A1:%s1" % 末列)
    格 = 页["A1"]
    格.value = 说明
    格.font = Font(bold=True, size=12)
    格.alignment = Alignment(horizontal="left", vertical="center")
    页.row_dimensions[1].height = 26

    表头底 = PatternFill("solid", fgColor="E8E8E8")
    边 = Border(*[Side(style="thin", color="BFBFBF")] * 4)
    for j, 名 in enumerate(列名, 1):
        格 = 页.cell(row=2, column=j, value=名)
        格.font = Font(bold=True)
        格.fill = 表头底
        格.alignment = Alignment(horizontal="center", vertical="center")
        格.border = 边
        页.column_dimensions[get_column_letter(j)].width = 列宽[名]
    页.row_dimensions[2].height = 22

    居中列 = {"天", "段起", "会话", "段号", "色", "档", "N", "M", "缺口", "核否"}
    窗口文 = 窗口起.isoformat() if 窗口起 else None
    for i, r in enumerate(行们, 3):
        填 = None
        if not r["跳过"]:
            填 = PatternFill("solid", fgColor=底色[r["色"]])
        # 新段（12-10 起）轴上还没色，按账上有没有档分两个词（木木 2026-12-10 03:29 定）：
        #   账上有档 → 欠标（判过了没落到轴上）｜账上没档 → 欠判（这一刀压根没判过）
        # 两种都是欠账、都写红字；底色仍是灰，旧段不这么标——「以前的灰的就不管了」。
        欠账 = bool(窗口文 and r["色"] == "未判" and not r["跳过"] and r["天"] >= 窗口文)
        种 = ("欠标" if r["档"] else "欠判") if 欠账 else ""
        for j, 名 in enumerate(列名, 1):
            值 = 种 if (种 and 名 == "色") else r[名]
            格 = 页.cell(row=i, column=j, value=值)
            格.border = 边
            格.alignment = Alignment(
                horizontal="center" if 名 in 居中列 else "left",
                vertical="center",
            )
            if 填 is not None:
                格.fill = 填
            if 种 and 名 == "色":
                格.font = Font(bold=True, color="C00000")
            # 欠标那行的「档」格写成深橙加粗，免得淹在灰海里找不到。不改底色，图例不多一档。
            if 种 == "欠标" and 名 == "档":
                格.font = Font(bold=True, color="C55A11")

    页.freeze_panes = "A3"
    页.auto_filter.ref = "A2:%s%d" % (末列, len(行们) + 2)
    页.sheet_view.showGridLines = True

    出 = os.path.abspath(出)
    os.makedirs(os.path.dirname(出), exist_ok=True)
    try:
        书.save(出)
    except OSError as e:
        raise 出错("写不出去：%s（%s）" % (出, e))
    return 出


def 取天们(根, 从, 到):
    轴目录 = os.path.join(根, ".dsh-switchman", "axis", "正本", "轴")
    天们 = sorted(
        os.path.basename(p)[:-3]
        for p in glob.glob(os.path.join(轴目录, "*.md"))
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.md", os.path.basename(p))
    )
    if not 天们:
        raise 出错("轴目录里一天都没有：%s" % 轴目录)
    if 从:
        天们 = [d for d in 天们 if d >= 从]
    if 到:
        天们 = [d for d in 天们 if d <= 到]
    if not 天们:
        raise 出错("--从/--到 这段区间里没有轴文件（%s ~ %s）" % (从 or "最早", 到 or "最晚"))
    return 天们


def 主():
    ap = argparse.ArgumentParser(description="轴颜色表：正本轴 × 门二结论账 → 带底色的 xlsx")
    ap.add_argument("--出", default=None, help="xlsx 输出路径（默认 inbox\\二夏文档\\二夏-轴颜色表.xlsx）")
    ap.add_argument("--从", default=None, help="起始天 YYYY-MM-DD（含）；不给就只列 12-10 起的账")
    ap.add_argument("--到", default=None, help="结束天 YYYY-MM-DD（含）")
    ap.add_argument("--全量", action="store_true", help="列全部历史（2026-11-01 起），不给就只看新账")
    ap.add_argument("--json", action="store_true", help="干跑：只打统计，不写文件")
    ap.add_argument("--根", default=None, help="工作区根（默认按脚本位置推）")
    a = ap.parse_args()

    global 根
    if a.根:
        根 = os.path.abspath(a.根)
    出 = a.出 or os.path.join(根, "inbox", "二夏文档", "二夏-轴颜色表.xlsx")

    今天 = datetime.date.today()
    窗口起 = 新账起点
    到 = a.到 or 今天.isoformat()
    从 = None if a.全量 else (a.从 or 窗口起.isoformat())

    try:
        天们 = 取天们(根, 从, 到)
        段行们, 占位, 坏行们, 读过 = 读轴(根, 天们)
        账, 坏账, 账条数 = 读账(根)
        行们, 未对上, 重复 = 组装(段行们, 账)
        # 表只列一段区间时，区间外那几天的账当然对不上轴里没读的行——那不是账坏了，
        # 是没让它们进表，单拎出来，别当成错报。
        首, 末 = (读过[0], 读过[-1]) if 读过 else ("", "")
        区间外 = [x for x in 未对上 if not (首 <= x["天"] <= 末)]
        未对上 = [x for x in 未对上 if 首 <= x["天"] <= 末]
        欠账 = 算欠账(根, 窗口起, 今天)
        统 = 统计(行们, 未对上, 账条数, 占位, 坏行们, 读过, 重复, 欠账, 窗口起)
        统["账段数"] = len(账)
        统["区间外的账"] = 区间外
        统["窗口起"] = 窗口起.isoformat()
        统["今天"] = 今天.isoformat()
        统["全量"] = bool(a.全量)
        if a.json:
            print(json.dumps(统, ensure_ascii=False, indent=2))
            return 0

        路 = 写表(行们, 出, 统["生成于"], 窗口起)

        print("轴颜色表")
        print("  脚本：%s" % os.path.abspath(__file__))
        窗口标签 = 窗口起.strftime("%m-%d")
        print("  范围：%s ~ %s（%d 天，%s）" % (
            统["起"], 统["止"], 统["天数"],
            "全量" if a.全量 else "只列新账（%s 起）" % 窗口标签))
        print("  行数：%d 行（轴上段行 %d，跳过的欠账占位 %d）" % (统["总行数"], len(段行们), 占位))
        print("  各色：" + "，".join("%s %d" % (k, v) for k, v in 统["各色"].items())
              + ("，跳过(不铺) %d" % 统["跳过"] if 统["跳过"] else ""))
        print("  ★ %s 起欠账：%d 段（欠标 %d 段 + 欠判 %d 段）" % (
            窗口标签, 统["欠账"], 统["欠标"], 统["欠判"]))
        for x in 统["欠账明细"]:
            print("    %s %s [%s] 段号 %s %s 档 %s" % (
                x["天"], x["段起"], x["会话"], x["段号"] or "-", x["种"],
                x["档"] or "（还没判）"))
        print("  账：原始 %d 条 → 去重后 %d 段；挂上轴 %d 段；账上没对上轴 %d 段"
              % (账条数, len(账), 统["有账的段"], len(未对上)))
        if 区间外:
            print("  （另有 %d 段账在表区间外，没列：%s）" % (
                len(区间外),
                "、".join(sorted({x["天"] for x in 区间外}))))
        if 统["色档冲突"]:
            print("  色与档对不上：%d 段" % len(统["色档冲突"]))
            for x in 统["色档冲突"][:10]:
                print("    %s %s 色=%s 档=%s" % (x["天"], x["段起"], x["色"], x["档"]))
        for x in 未对上:
            print("    ! 账没对上轴：%s [%s] 段起秒 %d 档 %s" % (x["天"], x["会话"],
                                                              x["段起秒"], x["档"]))
        if 坏账:
            print("    ! 账里读不动的行：%d 条（跳过）" % 坏账)
        if 坏行们:
            print("    ! 认不出的轴行：%d 行" % len(坏行们))
            for s in 坏行们[:10]:
                print("      " + s)
        if 重复:
            print("    ! 同一段挂上多条账：%d 段（取最后写的一条）" % 重复)
        print("  已写出：%s" % 路)
        return 0
    except 出错 as e:
        print("卡住：%s" % e, file=sys.stderr)
        return 1
    except Exception as e:  # 不许闷死：任何意外都报在哪一行
        import traceback
        print("卡住（意外）：%s" % e, file=sys.stderr)
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(主())
