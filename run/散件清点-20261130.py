"""散件清点（第 12 条的第一步）：把 run / tools / watchdog 顶层的 .py 逐件列出，
带首行注释、改于、被谁引用，并给一个「先动哪批」的建议档。

只读，不搬任何文件。输出：
  .dsh-switchman\\work\\散件清点-20261130.md   人看的清单
  .dsh-switchman\\work\\散件清点-20261130.tsv  机器用的表
"""
import os
import re
import glob
import io
import datetime

家 = os.getcwd()
_SW = os.path.join(家, ".dsh-switchman")
本脚本 = os.path.abspath(__file__)

# 一次性脚本的长相：下划线开头，或者动词开头（收/补/改/切/落/追/记/清/写/看/查/找/摸/探/验/跑）
一次性头 = ("_", "收", "补", "改", "切", "落", "追", "记", "清", "写", "看", "查", "找", "摸", "探", "验", "跑")

# 正门名单（2026-11-30）：名字像一次性、其实是天天要跑的正门，一件都不许归
正门 = {
    "记针单.py", "任务账.py", "跑全量-20261130.py", "交接-钟拍.py", "测试_记针单.py",
    "测试_交接钟拍.py", "验-柜树对账-20261129.py", "记完成-20261129.py", "切页-1130C.py",
    "落轴-1130C.py", "落轴-1130F.py", "改轴行-1751.py", "写轴草稿-1750.py",
    "查写轴门.py", "量针差.py", "针数守卫.py", "收轴-20261129.py",
}


def 散件们():
    出 = []
    for 目录名, 底 in (("run", os.path.join(_SW, "run")),
                       ("tools", os.path.join(_SW, "tools")),
                       ("watchdog", os.path.join(_SW, "watchdog"))):
        if not os.path.isdir(底):
            continue
        for 名 in sorted(os.listdir(底)):
            路 = os.path.join(底, 名)
            if not (os.path.isfile(路) and 名.endswith(".py")):
                continue
            if os.path.abspath(路) == 本脚本:
                continue
            出.append((目录名, 名, 路))
    return 出


def 首行注释(路):
    try:
        with open(路, encoding="utf-8", errors="replace") as f:
            行们 = [next(f, "") for _ in range(6)]
    except OSError:
        return "（读不动）"
    for 行 in 行们:
        s = 行.strip()
        if s.startswith("#"):
            s = re.sub(r"^-\*-.*?-\*-", "", s.lstrip("#")).strip()
            s = re.sub(r"^coding[:=]\s*\S+", "", s).strip()
            if s and not s.startswith("!"):
                return s[:46]
    return "（无首行注释）"


def 引用源():
    """全工作区里可能引用这些脚本的地方：.py / .js / .md / .lnk 参数。"""
    源 = []
    for 底 in (os.path.join(_SW, "v3"), os.path.join(_SW, "run"), os.path.join(_SW, "tools"),
               os.path.join(_SW, "watchdog"), os.path.join(家, "记忆"), os.path.join(家, "inbox")):
        for 路 in glob.glob(os.path.join(底, "**", "*"), recursive=True):
            if not os.path.isfile(路):
                continue
            if os.path.abspath(路) == 本脚本:
                continue
            # 只认代码与启动件：记忆/文档里提到文件名不算「引用」（2026-11-30 量过：
            # 把 .md 也算进来，493 件会全被判成「活」，那等于没分档）。
            if 路.endswith((".py", ".js", ".mjs", ".cmd", ".ps1", ".lnk")):
                if os.path.getsize(路) > 3 * 1024 * 1024:
                    continue
                源.append(路)
    宿主 = os.path.join(os.path.expanduser("~"), ".dsh", "profiles", "desktop", "node_modules",
                        "dsh-switchman")
    if os.path.isdir(宿主):
        for 路 in glob.glob(os.path.join(宿主, "**", "*.js"), recursive=True):
            if os.path.isfile(路):
                源.append(路)
    return 源


def 读(路):
    with open(路, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def 相对(路):
    try:
        return os.path.relpath(路, 家)
    except ValueError:
        return 路


def main():
    件们 = 散件们()
    锚们 = {}
    for 目录名, 名, 路 in 件们:
        锚们.setdefault(名[:-3], []).append(路)

    索引 = {k: [] for k in 锚们}
    桩 = sorted(锚们, key=len, reverse=True)
    RE_桩 = re.compile("|".join(re.escape(x) for x in 桩)) if 桩 else None
    for 路 in 引用源():
        自 = os.path.abspath(路)
        try:
            文 = 读(路)
        except OSError:
            continue
        if RE_桩 is None:
            break
        for i, 行 in enumerate(文.splitlines(), 1):
            for stem in set(RE_桩.findall(行)):
                if 自 in 锚们.get(stem, []):
                    continue
                索引[stem].append("%s:%d" % (相对(自), i))

    一次性别 = {
        "run": lambda n: n.endswith(".py") and (n.startswith(一次性头) or re.search(r"\d{4,}", n) is not None),
        "tools": lambda n: False,
        "watchdog": lambda n: False,
    }

    def 是一次性(名):
        if 名 in 正门 or 名.startswith("测试_") or 名.startswith("验-"):
            return False
        return 名.endswith(".py") and (名.startswith(一次性头) or re.search(r"\d{4,}", 名) is not None)

    行们 = []
    for 目录名, 名, 路 in 件们:
        refs = 索引.get(名[:-3], [])
        活 = [r for r in refs if not 相对r一次性(r)]
        缓 = [r for r in refs if 相对r一次性(r)]
        if 活:
            档 = "活"
        elif 缓:
            档 = "跟一次性"
        elif 目录名 == "run" and (名 in 正门 or 名.startswith("测试_") or 名.startswith("验-")):
            # 名字像一次性、其实是天天要跑的正门（记针单、任务账、跑全量、夹具那些）。
            # 2026-11-30 19:57 单独列一档：混在「待看」里会让人以为它们也该收。
            档 = "正门·留"
        elif 目录名 == "run" and 是一次性(名):
            档 = "一次性·零引用"
        else:
            档 = "待看·零引用"
        try:
            mt = datetime.datetime.fromtimestamp(os.path.getmtime(路)).strftime("%m-%d %H:%M")
        except OSError:
            mt = "?"
        行们.append({"目录": 目录名, "名": 名, "档": 档, "首行": 首行注释(路),
                     "改于": mt, "引用": len(refs), "引用者": refs[:3]})

    计 = {}
    for r in 行们:
        计[r["档"]] = 计.get(r["档"], 0) + 1

    出 = os.path.join(_SW, "work", "散件清点-20261130.md")
    os.makedirs(os.path.dirname(出), exist_ok=True)
    with io.open(出, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 散件清点 · 2026-11-30\n\n")
        f.write("run / tools / watchdog 顶层 .py：%d 件。档的含义：\n\n" % len(行们))
        f.write("- 活：被非一次性脚本（v3 的门、模块、宿主插件）引用，先别动；\n")
        f.write("- 跟一次性：只被一次性脚本引用，跟它一起走；\n")
        f.write("- 一次性·零引用：名字就是一次性的，全工作区没人引用；\n")
        f.write("- 待看·零引用：名字不像一次性、也没人引用，得一件件看。\n\n")
        f.write("计：%s\n\n" % "、".join("%s %d 件" % (k, v) for k, v in sorted(计.items(), key=lambda x: -x[1])))
        for 档 in ("活", "跟一次性", "待看·零引用", "一次性·零引用"):
            块 = [r for r in 行们 if r["档"] == 档]
            if not 块:
                continue
            f.write("\n## %s（%d 件）\n\n" % (档, len(块)))
            for r in 块:
                f.write("- `%s\\%s` ｜ %s ｜ 改于 %s ｜ 引用 %d%s\n"
                        % (r["目录"], r["名"], r["首行"], r["改于"], r["引用"],
                           ("（%s）" % "、".join(r["引用者"])) if r["引用者"] else ""))

    tsv = os.path.join(_SW, "work", "散件清点-20261130.tsv")
    with io.open(tsv, "w", encoding="utf-8", newline="\n") as f:
        f.write("目录\t文件名\t档\t首行\t改于\t引用数\t引用者\n")
        for r in 行们:
            f.write("%s\t%s\t%s\t%s\t%s\t%d\t%s\n"
                    % (r["目录"], r["名"], r["档"], r["首行"], r["改于"], r["引用"],
                       " ".join(r["引用者"])))
    print("散件 %d 件" % len(行们))
    print("计：%s" % "、".join("%s %d" % (k, v) for k, v in sorted(计.items(), key=lambda x: -x[1])))
    print("写了：%s" % 相对(出))


def 相对r一次性(行):
    """引用那一行是不是出自一次性脚本。

    2026-11-30 18:53 修：`测试_*.py`、`验-*.py` 也是常驻的（跑全量天天叫它们），原来它们
    被当成一次性，于是「只被测试引用」的正门（`任务账.py` 就是这样）被分进「跟一次性」——
    按那档去挪会把天天要跑的正门一起卷走。这一类现在一律算常驻。
    """
    路 = 行.split(":")[0]
    底 = os.path.basename(路)
    if not 底.endswith(".py"):
        return False
    if 底 in 正门 or 底.startswith("测试_") or 底.startswith("验-"):
        return False
    if 底.startswith(一次性头) or re.search(r"\d{4,}", 底):
        return True
    # v3 的门和模块、宿主插件、main 都算常驻
    return not any(k in 路.replace("\\", "/") for k in
                   ("/.dsh-switchman/v3/", "/模块/", "/main/", "node_modules"))


if __name__ == "__main__":
    main()
