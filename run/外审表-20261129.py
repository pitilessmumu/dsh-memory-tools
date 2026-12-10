# coding: utf-8
# -*- coding: utf-8 -*-
# DECISION: 外审四张表全部机器扫描、脚本可重跑；不碰任何生产代码，只写一份文档 | when: 2026-11-29 | cause: 外审是免费小模型，必须给表不给整模块
"""外审附件·四张表（衔尾蛇第 10/11/12/30 件）的机器扫描。

跑法（cwd 随便，脚本自己认路）：
    <venv python> .dsh-switchman\\run\\外审表-20261129.py
    只扫不写：        ... 外审表-20261129.py --只扫
输出：inbox\\夏沫\\二夏-外审附件-四张表-20261129.md

四个口径：
  表一  模块层里 from 模块 import ... 的每一处（判词 11-27 的六件），带所在函数/参数/有没有走注册口，
        外加「这个被调函数全库还有谁调」。
  表二  写轴/抽屉/量具/点头页 四个模块 __init__.py 的公开函数，数全库调用点并按
        同间 / 册 / 别间 / main.py / run 散件 / tools / 测试 分类；跨进程只认 main.py、tools、
        run 散件、工作区根脚本（宿主 js 只经 main.py，不直连模块）。
  表三  .dsh-switchman\\run、tools、watchdog 顶层 .py，四十个一组，只读文件名/首行注释/被引用情况。
  表四  模块\\注入.组块 的整段源码 + 归档里最近一份真实注入块原文。
"""
import ast
import glob
import io
import json
import os
import re
import sys

# ---------------------------------------------------------------- 路径

_这里 = os.path.dirname(os.path.abspath(__file__))          # .dsh-switchman\run
_SW = os.path.dirname(_这里)                                 # .dsh-switchman
根 = os.path.dirname(_SW)                                    # workspace
V3 = os.path.join(_SW, "v3", "run")
模块目录 = os.path.join(V3, "模块")
册目录 = os.path.join(V3, "共用", "册")
文档路 = os.path.join(根, "inbox", "夏沫", "二夏-外审附件-四张表-20261129.md")
宿主目录 = r"C:\1user\.dsh\profiles\desktop\node_modules\dsh-switchman\host"
事件目录 = os.path.join(_SW, "archive", "events")
本脚本 = os.path.abspath(__file__)

跳过目录 = {
    "__pycache__", ".venv", "site-packages", "node_modules", "backups", "sandbox-v3",
    "备件", "旧", "baseline", "archive", "origin", "origin-staging", "trial", "clone",
    "pylibs", "work", "tmp", "state", "reports", "docs", "recon", "qa", "raw", "notes",
    "重审", "轴-重做", "老天-重切", "箱", "analysis", "handover", "quiz", "eval",
    "clone_song", "miku_fix", "tts", "rvc", "voice", "uv-cache", "uv-python",
}


def 读(路):
    with open(路, encoding="utf-8", errors="replace") as f:
        return f.read()


def 相对(路):
    try:
        return os.path.relpath(路, 根).replace("\\", "/")
    except ValueError:
        return 路.replace("\\", "/")


def _走(底, 递归=True):
    """顶层或递归收 .py，跳过备份/旧件/缓存。"""
    out = []
    if not os.path.isdir(底):
        return out
    for 名 in sorted(os.listdir(底)):
        路 = os.path.join(底, 名)
        if 递归 and os.path.isdir(路):
            if 名 in 跳过目录 or 名.startswith("."):
                continue
            out.extend(_走(路, True))
        elif os.path.isfile(路) and 名.endswith(".py"):
            out.append(路)
    return out


def 活的py():
    """全库口径：v3 活树 + run 顶层 + tools 顶层 + watchdog + memory 顶层 + 工作区根 .py。"""
    out = []
    out += _走(V3, True)
    for 底 in (os.path.join(_SW, "run"), os.path.join(_SW, "tools"),
               os.path.join(_SW, "watchdog"), os.path.join(_SW, "memory")):
        out += _走(底, False)
    for 名 in sorted(os.listdir(根)):
        路 = os.path.join(根, 名)
        if os.path.isfile(路) and 名.endswith(".py"):
            out.append(路)
    seen, uniq = set(), []
    for 路 in out:
        a = os.path.abspath(路)
        if a in seen or a == 本脚本:
            continue
        seen.add(a)
        uniq.append(a)
    return uniq


# ---------------------------------------------------------------- AST 工具

class 文件:
    def __init__(self, 路):
        self.路 = 路
        self.源 = 读(路)
        try:
            self.树 = ast.parse(self.源, 路)
        except SyntaxError:
            self.树 = None
        self.表 = self._别名() if self.树 else {}

    def _别名(self):
        表 = {}
        for n in ast.walk(self.树):
            if isinstance(n, ast.ImportFrom) and n.module:
                m = n.module
                if m == "模块":
                    for a in n.names:
                        表[a.asname or a.name] = ("间", a.name)
                elif m.startswith("模块."):
                    parts = m.split(".")
                    间 = ".".join(parts[1:])
                    for a in n.names:
                        if a.name == parts[-1]:
                            表[a.asname or a.name] = ("间", 间)
                        else:
                            表[a.asname or a.name] = ("函", 间, a.name)
            elif isinstance(n, ast.Import):
                for a in n.names:
                    if a.name.startswith("模块."):
                        表[a.asname or a.name.split(".")[0]] = ("间", a.name.split(".", 1)[1])
            elif isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
                f = n.value.func
                if isinstance(f, ast.Name) and f.id == "取模块" and n.value.args:
                    a0 = n.value.args[0]
                    if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                        for t in n.targets:
                            if isinstance(t, ast.Name):
                                表[t.id] = ("间", a0.value)
        return 表

    def 调用点(self):
        """-> [(间, 函数, 节点)]，只认模块限定的调用，注释里提的不算。"""
        out = []
        if not self.树:
            return out
        表 = self.表
        for n in ast.walk(self.树):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            if isinstance(f, ast.Attribute):
                底 = f.value
                中 = None
                if isinstance(底, ast.Name) and 底.id in 表:
                    中 = 表[底.id]
                elif isinstance(底, ast.Call) and isinstance(底.func, ast.Name) and 底.func.id == "取模块" and 底.args:
                    a0 = 底.args[0]
                    if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                        中 = ("间", a0.value)
                elif isinstance(底, ast.Attribute) and isinstance(底.value, ast.Name) and 底.value.id == "模块":
                    中 = ("间", 底.attr)
                if 中 and 中[0] == "间":
                    out.append((中[1], f.attr, n))
            elif isinstance(f, ast.Name) and f.id in 表 and 表[f.id][0] == "函":
                out.append((表[f.id][1], 表[f.id][2], n))
        return out

    def 所在函数(self, 行):
        优 = None
        if not self.树:
            return "（模块级）"
        for n in ast.walk(self.树):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.lineno <= 行 <= (n.end_lineno or n.lineno):
                if 优 is None or n.lineno > 优.lineno:
                    优 = n
        return 优.name if 优 else "（模块级）"


def 参数文字(节点, 上限=70):
    try:
        t = ast.unparse(节点)
    except Exception:
        t = "?"
    t = re.sub(r"\s+", " ", t)
    return t if len(t) <= 上限 else t[:上限] + "…"


# ---------------------------------------------------------------- 表一：模块互调六处

表一六件 = [
    ("投递", 553, "落针", "投"),
    ("排异上轴", 167, "整平", "_门房根"),
    ("排异上轴", 174, "写轴", "_四格发号"),
    ("收口", 23, "判卷", "_账"),
    ("日审三件", 56, "对账", "算"),
    ("空壳", 61, "写轴.内部", "钟索引"),
    ("量具", 758, "检索", "main"),
]


def 表一(文件们):
    """-> [dict]，每件一行（排异上轴两行）。"""
    结果 = []
    for 间, 行号, 被间, 被名 in 表一六件:
        路 = os.path.join(模块目录, 间, "__init__.py")
        f = next((x for x in 文件们 if x.路 == 路), None) or 文件(路)
        import节点 = None
        if f.树:
            for n in ast.walk(f.树):
                if isinstance(n, ast.ImportFrom) and n.lineno == 行号:
                    import节点 = n
        alias = ""
        if import节点:
            alias = import节点.names[0].asname or import节点.names[0].name
        所在 = f.所在函数(行号)
        延迟 = "模块级 import" if 所在 == "（模块级）" else "延迟：%s 内" % 所在
        if import节点 and import节点.lineno == 行号 and 间 == "投递":
            延迟 += "（try/except，失败退回 from .. import）"
        if 间 == "日审三件":
            延迟 += "（try/except，失败退回 run.模块）"
        # 调用点
        调用 = []
        if f.树 and 被名 not in ("钟索引", "_账"):
            for n in ast.walk(f.树):
                if not isinstance(n, ast.Call):
                    continue
                if isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                        and n.func.value.id == alias:
                    调用.append(n)
                elif isinstance(n.func, ast.Name) and n.func.id == alias:
                    调用.append(n)
        if 被名 == "钟索引":
            调用 = [n for n in ast.walk(f.树)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "mod"
                    and n.func.attr in ("read_clock", "ticks_between")]
        if 被名 == "_账":
            调用 = [n for n in ast.walk(f.树)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "_账"]
        传参 = "；".join(参数文字(n.func) + "(" + ", ".join(参数文字(a, 24) for a in n.args)
                        + ")" for n in 调用[:4])
        if not 传参:
            传参 = "（只把模块对象存起来，用的时候再取）"
        # 这个被调函数除了这里还有谁调
        桶 = {}
        for g in 文件们:
            if g.路 == 路:
                continue
            for 间2, 名2, 节点 in g.调用点():
                if 间2 == 被间 and 名2 == 被名:
                    桶.setdefault(相对(g.路), []).append(节点.lineno)
        if 被名 == "钟索引":
            桶 = {}
        if 桶:
            总 = sum(len(v) for v in 桶.values())
            段 = "；".join("%s×%d" % (k, len(v)) for k, v in sorted(桶.items(), key=lambda x: -len(x[1])))
            同函 = "%d 处：%s" % (总, 段)
        else:
            同函 = "0 处（成品里没有第二个调用者）"
        结果.append({
            "调用方": "%s\\__init__.py:%d" % (间, 行号),
            "被调": ("%s.%s" % (被间, 被名)) if 被名 != "钟索引"
                   else "写轴.内部.钟索引（.read_clock/.ticks_between）",
            "传参": 传参,
            "延迟": 延迟,
            "注册": "否（直接 import，不走 共用.调）",
            "同函": 同函,
            "间": 间,
        })
    return 结果


# ---------------------------------------------------------------- 表二：宽口收

表二四件 = ["写轴", "抽屉", "量具", "点头页"]


def 公开函数(间):
    路 = os.path.join(模块目录, 间, "__init__.py")
    f = 文件(路)
    out = []
    if f.树:
        for n in f.树.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"):
                out.append(n.name)
    return out


def 归类(路, 间):
    r = 相对(路)
    名 = os.path.basename(路)
    is_测试 = 名.startswith("测试") or 名 == "测试.py"
    if 名 in ("测试.py",) or 名.startswith("测试_") or 名.startswith("测试-"):
        is_测试 = True
    if r.startswith(".dsh-switchman/v3/run/模块/"):
        别间 = r.split("模块/")[1].split("/")[0]
        if 别间 == 间:
            return "同间测试" if is_测试 else "同间"
        return "别间测试" if is_测试 else "别间"
    if is_测试:
        return "测试"
    if "/共用/册/" in r:
        return "册"
    if r.endswith("main/main.py"):
        return "main"
    if r.startswith(".dsh-switchman/run/"):
        return "run散件"
    if r.startswith(".dsh-switchman/tools/"):
        return "tools"
    if r.startswith(".dsh-switchman/watchdog/"):
        return "watchdog"
    if r.startswith(".dsh-switchman/memory/"):
        return "memory"
    if r.startswith(".dsh-switchman/v3/run/"):
        return "v3根脚本"
    return "根脚本"


def 表二(文件们):
    结果 = []
    for 间 in 表二四件:
        行们 = []
        for 函 in 公开函数(间):
            点们 = []
            for g in 文件们:
                for 间2, 名2, 节点 in g.调用点():
                    if 间2 == 间 and 名2 == 函:
                        点们.append((g.路, 节点.lineno))
            桶 = {}
            for 路, 行 in 点们:
                桶.setdefault(归类(路, 间), []).append("%s:%d" % (相对(路), 行))
            测试键 = ("同间测试", "别间测试", "测试")
            测试 = sum(len(桶.get(k, [])) for k in 测试键)
            同间 = len(桶.get("同间", []))
            外键 = [k for k in 桶 if k not in 测试键 and k != "同间"]
            外 = sum(len(桶[k]) for k in 外键)
            跨 = []
            for k, 标签 in (("main", "main.py"), ("run散件", "run 散件"), ("tools", "tools"),
                            ("v3根脚本", "v3 根脚本"), ("根脚本", "工作区根脚本"),
                            ("watchdog", "watchdog")):
                if 桶.get(k):
                    跨.append("%s×%d" % (标签, len(桶[k])))
            外例 = "；".join("%s %s" % (k, "、".join(桶[k][:2])) for k in 外键)
            行们.append({
                "函数": "%s.%s" % (间, 函),
                "总": len(点们),
                "同间": 同间,
                "测试": 测试,
                "外": 外,
                "跨": "有：" + "；".join(跨) if 跨 else "无",
                "外例": 外例,
                "main例": "、".join(桶.get("main", [])[:2]),
                "散件例": "、".join((桶.get("run散件", []) + 桶.get("tools", []))[:2]),
                "有外": bool(外) or bool(跨),
            })
        行们.sort(key=lambda x: (-x["总"], x["函数"]))
        结果.append((间, 行们))
    return 结果


# ---------------------------------------------------------------- 表三：散件

def 散件们():
    out = []
    for 目录名, 底 in (("run", os.path.join(_SW, "run")),
                       ("tools", os.path.join(_SW, "tools")),
                       ("watchdog", os.path.join(_SW, "watchdog"))):
        for 名 in sorted(os.listdir(底)):
            路 = os.path.join(底, 名)
            if not (os.path.isfile(路) and 名.endswith(".py")):
                continue
            if os.path.abspath(路) == 本脚本:
                continue
            out.append((目录名, 名, 路))
    return out


def 首行注释(路):
    with open(路, encoding="utf-8", errors="replace") as f:
        行们 = [next(f, "") for _ in range(6)]
    注释 = []
    for 行 in 行们:
        s = 行.strip()
        if s.startswith("#"):
            注释.append(s.lstrip("#").strip())
    for s in 注释:
        s = re.sub(r"^-\*-.*?-\*-", "", s).strip()
        s = re.sub(r"^coding[:=]\s*\S+", "", s).strip()
        if s:
            return s[:40]
    return "（无首行注释）"


def 引用索引(源们):
    """-> [(相对路, 源文)]，给表三查引用。"""
    out = []
    for 路 in 源们:
        if 路.endswith((".py", ".js")):
            try:
                out.append((路, 读(路)))
            except OSError:
                pass
    if os.path.isdir(宿主目录):
        for 路 in glob.glob(os.path.join(宿主目录, "*.js")):
            if ".bak" in os.path.basename(路) or re.search(r"\.\d{8}", os.path.basename(路)):
                continue
            try:
                out.append((路, 读(路)))
            except OSError:
                pass
    return out


def 引用索引(源们, 名们):
    """-> {stem: ["相对路:行", ...]}。只搜带 .py / import / 调 / python 的行，压掉正文里的同名词。"""
    stems = {名[:-3] for 名 in 名们}
    索引 = {}
    for 路, 文 in 源们:
        for i, 行 in enumerate(文.splitlines(), 1):
            if not any(k in 行 for k in (".py", "import ", "调(", "python", "Popen", "subprocess")):
                continue
            for stem in stems:
                if stem in 行:
                    索引.setdefault(stem, []).append("%s:%d" % (相对(路), i))
    return 索引


def 查引用(名, 索引, 自己相对):
    stem = 名[:-3]
    命中 = [x for x in 索引.get(stem, []) if x.split(":")[0] != 自己相对]
    return 命中


# ---------------------------------------------------------------- 表四：注入

def 组块源码():
    路 = os.path.join(模块目录, "注入", "__init__.py")
    f = 文件(路)
    行们 = f.源.splitlines()
    if not f.树:
        return "（读不到 模块\\注入\\__init__.py）", 0
    for n in f.树.body:
        if isinstance(n, ast.FunctionDef) and n.name == "组块":
            return "\n".join(行们[n.lineno - 1:n.end_lineno]), n.lineno
    return "（没找到 组块）", 0


def 注入样本():
    候选 = []
    for p in glob.glob(os.path.join(事件目录, "*.jsonl")):
        try:
            for 行 in open(p, encoding="utf-8"):
                if "【这壳要接着办的事】" not in 行:
                    continue
                o = json.loads(行)
                t = o.get("time") or 0
                堆 = []

                def 收(o):
                    if isinstance(o, str):
                        堆.append(o)
                    elif isinstance(o, dict):
                        for v in o.values():
                            收(v)
                    elif isinstance(o, list):
                        for v in o:
                            收(v)

                收(o)
                for s in 堆:
                    if s.startswith("【这壳要接着办的事】") and "【现在到哪儿了】" in s and 700 < len(s) < 3200:
                        候选.append((t, os.path.basename(p), s))
        except Exception:
            continue
    if not 候选:
        return None
    候选.sort(key=lambda x: x[0], reverse=True)
    t, 名, s = 候选[0]
    import datetime
    时刻 = datetime.datetime.fromtimestamp(t / 1000).strftime("%Y-%m-%d %H:%M") if t else "时间不明"
    return {"时刻": 时刻, "来源": 名, "文": s, "字": len(s)}


# ---------------------------------------------------------------- 生成文档

def md_table(表头, 行们):
    出 = ["| " + " | ".join(表头) + " |", "|" + "|".join(["---"] * len(表头)) + "|"]
    for 行 in 行们:
        出.append("| " + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in 行) + " |")
    return "\n".join(出)


def 生成(只扫=False):
    文件们 = [文件(p) for p in 活的py()]
    print("活文件", len(文件们))
    一 = 表一(文件们)
    二 = 表二(文件们)
    散 = 散件们()
    源们 = 引用索引([(p, open(p, encoding="utf-8", errors="replace").read()) for p in 活的py()],
                  [os.path.basename(p) for p in 活的py()])
    print("表二各组", [(a, len(b)) for a, b in 二])
    print("散件", len(散))
    for a, b in 二:
        print("===", a, len(b))
        for r in b:
            print("  ", r["函数"], "总", r["总"], "同间", r["同间"], "测试", r["测试"], "外", r["外"], "跨", r["跨"], "|", r["外例"], "|", r["main例"])
    for r in 一:
        print("T1", r["调用方"], r["被调"], r["传参"], r["延迟"], "同函", r["同函"][:4], len(r["同函"]))
    return


if __name__ == "__main__":
    生成("--只扫" in sys.argv)
