#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""拉 V2（.dsh-switchman\\run）整棵树的调用关系。

只读，不改任何件。产出：
  state\\调用关系-V2.json      机器可读的边表
  state\\调用关系-V2.md        人看的表（分组、入度出度、孤岛）

边的三种来源：
  import   同树模块（import X / from X import）
  子进程    源码里出现 "X.py" 且 X 是本树的件（subprocess/os.system 等）
  外呼      宿主 js 里 spawn 的件（插件反调 python），单独标一层
"""
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SW = os.path.dirname(HERE)               # .dsh-switchman
RUN = os.path.join(SW, "run")
OUT_JSON = os.path.join(SW, "state", "调用关系-V2.json")
OUT_MD = os.path.join(SW, "state", "调用关系-V2.md")

SKIP_DIR = {"__pycache__", "tmp", "tests", "_axis_before"}


def 走():
    for 根, 目录, 文件 in os.walk(RUN):
        目录[:] = [d for d in 目录 if d not in SKIP_DIR]
        for f in 文件:
            if f.endswith(".py"):
                p = os.path.join(根, f)
                yield p, os.path.relpath(p, RUN).replace("\\", "/")


def 模块名(rel):
    m = rel[:-3].replace("/", ".")
    if m.endswith(".__init__"):
        m = m[: -len(".__init__")]
    return m


def 主():
    件 = list(走())
    表 = {模块名(rel): rel for _, rel in 件}
    模块集 = set(表)
    底名 = {}
    for rel in 表.values():
        b = os.path.basename(rel)[:-3]
        底名.setdefault(b, []).append(rel)

    imp_re = re.compile(r"^\s*(?:from\s+([\w\.]+)\s+import|import\s+([\w\.,\s]+))")
    strpy_re = re.compile(r"[\"']([^\"'\n]{1,120}?\.py)[\"']")

    edges = []          # (from_rel, to_rel, kind)
    出 = {}
    入 = {}
    读不动 = []

    for p, rel in 件:
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                src = f.read()
        except Exception as e:
            读不动.append([rel, str(e)])
            continue
        我 = 模块名(rel)
        found = set()
        for line in src.splitlines():
            m = imp_re.match(line)
            if not m:
                continue
            名字 = m.group(1) or m.group(2) or ""
            for 段 in re.split(r"[,\s]+", 名字):
                段 = 段.strip().rstrip(".")
                if not 段:
                    continue
                # 精确命中，或前缀命中（from pkg.mod import x）
                候选 = [段] + [x for x in 模块集 if x.startswith(段 + ".")]
                for c in 候选:
                    if c in 模块集 and c != 我:
                        found.add((表[c], "import"))
        # 子进程边：光「文件里提到 .py 名字」不算数（WB 11:41 抓出来的错），
        # 必须是这一行前后几行真出现起进程的调用，才算「起子进程」。
        行 = src.splitlines()
        起进程 = re.compile(r"subprocess|Popen|os\.system|os\.spawn|check_output|check_call|spawnSync|spawn\(|execFile")
        for i, line in enumerate(行):
            上下文 = " ".join(行[max(0, i - 2):i + 3])
            if not 起进程.search(上下文):
                continue
            for m in strpy_re.finditer(line):
                引用 = m.group(1).replace("\\", "/")
                base = os.path.basename(引用)
                名字 = base[:-3]
                if 名字 == os.path.basename(rel)[:-3]:
                    continue
                hits = 底名.get(名字)
                if not hits:
                    continue
                # 多个同名件：取相对路径最像的那个
                pick = hits[0]
                if len(hits) > 1:
                    尾巴 = 引用.lstrip("./")
                    for h in hits:
                        if h.endswith(尾巴):
                            pick = h
                            break
                found.add((pick, "子进程"))
        for to, kind in found:
            edges.append([rel, to, kind])
            出[rel] = 出.get(rel, 0) + 1
            入[to] = 入.get(to, 0) + 1

    # 宿主 js spawn 的入口（插件本体不在工作区，在用户目录的 node_modules 里）
    外 = os.environ.get("HOST_JS") or os.path.join(
        os.path.expanduser("~"), ".dsh", "profiles", "desktop", "node_modules", "dsh-switchman", "host"
    )
    外呼 = []
    if not os.path.isdir(外):
        print("!! 宿主 js 目录不在：", 外)
    for 根, 目录, 文件 in os.walk(外):
        目录[:] = [d for d in 目录 if d != "node_modules"]
        for f in 文件:
            if not f.endswith(".js"):
                continue
            try:
                with open(os.path.join(根, f), "r", encoding="utf-8", errors="replace") as fh:
                    txt = fh.read()
            except Exception:
                continue
            for 行号, line in enumerate(txt.splitlines(), 1):
                有spawn = bool(re.search(r"spawnSync|spawn\(|execFile|execSync", txt))
                for m in strpy_re.finditer(line):
                    ref = m.group(1).replace("\\", "/")
                    b = os.path.basename(ref)
                    name = b[:-3]
                    目标 = 底名[name][0] if name in 底名 else ref
                    外呼.append([f, 目标, 行号, line.strip()[:150], 有spawn])

    # js 之间的 require（宿主这层自己的调用关系）
    js边 = []
    if os.path.isdir(外):
        req_re = re.compile(
            r"(?:require\(\s*|from\s+)[\"']([^\"']+\.m?js)[\"']"
        )
        for f in sorted(os.listdir(外)):
            if not f.endswith((".js", ".mjs")):
                continue
            try:
                with open(os.path.join(外, f), "r", encoding="utf-8", errors="replace") as fh:
                    txt = fh.read()
            except Exception:
                continue
            for m in req_re.finditer(txt):
                js边.append([f, os.path.basename(m.group(1))])

    data = {
        "run": RUN,
        "件数": len(件),
        "被跳过目录": sorted(SKIP_DIR),
        "边数": len(edges),
        "edges": sorted(edges),
        "出度": dict(sorted(出.items(), key=lambda kv: -kv[1])),
        "入度": dict(sorted(入.items(), key=lambda kv: -kv[1])),
        "外呼": 外呼,
        "js边": js边,
        "读不动": 读不动,
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    写表2(data, 表)
    print("件数", len(件), "边数", len(edges), "外呼", len(外呼), "js边", len(js边), "读不动", len(读不动))
    print("出度前 10：")
    for k, v in list(data["出度"].items())[:10]:
        print("  ", v, k)
    print("入度前 10：")
    for k, v in list(data["入度"].items())[:10]:
        print("  ", v, k)


def 是测试(rel):
    b = os.path.basename(rel)
    return b.startswith(("_test-", "test-", "_test_", "tmp-", "test_"))


def 写表2(data, 表):
    """给人看的表：先分正式件/测试件，再讲入口、树干、孤岛。"""
    edges = data["edges"]
    出 = data["出度"]
    入 = data["入度"]
    全 = set(表.values())
    有边 = set(出) | set(入)
    孤岛 = sorted(全 - 有边)
    正式 = {r for r in 全 if not 是测试(r)}
    孤正 = [r for r in 孤岛 if r in 正式]
    孤测 = [r for r in 孤岛 if r not in 正式]
    入正 = [(r, n) for r, n in 入.items() if r in 正式]
    出正 = [(r, n) for r, n in 出.items() if r in 正式]

    谁调我 = {}
    我调谁 = {}
    for a, b, kind in edges:
        谁调我.setdefault(b, []).append((a, kind))
        我调谁.setdefault(a, []).append((b, kind))

    真起 = []
    只探 = []
    只提 = []
    见过 = set()
    for js, py, 行号, 行文, 有spawn in data.get("外呼", []):
        键 = (js, py, 行号)
        if 键 in 见过:
            continue
        见过.add(键)
        if "existsSync" in 行文 and "spawn" not in 行文:
            只探.append((js, py, 行号, 行文))
        elif 有spawn:
            真起.append((js, py, 行号, 行文))
        else:
            只提.append((js, py, 行号, 行文))
    入口 = 真起

    L = []
    L.append("# V2 程序调用关系表（11:52 修正版）")
    L.append("")
    L.append("扫的是 `.dsh-switchman\\run`（V2 线上真跑那棵），只读不改。")
    L.append("件：`run` 下 486 个 `.py`，去掉 `__pycache__`/`tmp`/`tests`/`_axis_before` 四个目录，剩 **%d** 个。" % data["件数"])
    L.append("")
    L.append("⚠️ 11:52 重算：上一版把「文件里出现别的 .py 名字」一律标成「子进程」，是错的（WB 11:41 抓出来的）。"
             "现在「子进程」必须这一行前后几行真出现起进程的调用才算；只提到名字的，一处都不算边。")
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("按真边算，%d 个件里跟别人有线的只有 **%d** 个，%d 个是孤的。"
             % (data["件数"], len(有边), len(孤岛)))
    L.append("")
    L.append("## 一、外面进来的口（宿主 js 真起进程的，%d 个）" % len(真起))
    L.append("")
    for js, py, 行号, 行文 in 真起:
        L.append("- `%s:%d` → `%s`" % (js, 行号, py))
    L.append("")
    if 只探:
        L.append("只探存在、不起进程（不算入口）：")
        L.append("")
        for js, py, 行号, 行文 in 只探:
            L.append("- `%s:%d` → `%s`" % (js, 行号, py))
        L.append("")
    if 只提:
        L.append("只在注释/提示词里提到（不算入口，%d 处）：" % len(只提))
        L.append("")
        for js, py, 行号, 行文 in 只提[:12]:
            L.append("- `%s:%d` 提到 `%s`" % (js, 行号, py))
        L.append("")
    L.append("## 二、入口直接起的那一层（直接调用，不往下追两层）")
    L.append("")
    for js, py, 行号, 行文 in 真起:
        子 = sorted({b for b, k in 我调谁.get(py, []) if k == "子进程"})
        L.append("**`%s`**%s" % (py, ("→ " + "、".join("`%s`" % b for b in 子[:8])) if 子 else "：底下没有再起子进程"))
    L.append("")
    L.append("## 三、被叫最多的 15 个正式件")
    L.append("")
    L.append("| 件 | 被几个叫 | 谁在叫它 |")
    L.append("| --- | --- | --- |")
    for rel, n in 入正[:15]:
        叫者 = "、".join(sorted({a for a, _ in 谁调我[rel]}))
        if len(叫者) > 100:
            叫者 = 叫者[:100] + "…"
        L.append("| `%s` | %d | %s |" % (rel, n, 叫者))
    L.append("")
    L.append("## 四、叫别人最多的 10 个正式件")
    L.append("")
    L.append("| 件 | 喊几个 | 喊谁 |")
    L.append("| --- | --- | --- |")
    for rel, n in 出正[:10]:
        被 = "、".join(sorted({b for b, _ in 我调谁[rel]}))
        if len(被) > 100:
            被 = 被[:100] + "…"
        L.append("| `%s` | %d | %s |" % (rel, n, 被))
    L.append("")
    L.append("## 五、孤着的正式件（%d 个，没人叫它、它也不叫别人）" % len(孤正))
    L.append("")
    L.append("这些就是「事实上靠人敲命令行当入口」的。全列：")
    L.append("")
    for rel in 孤正:
        L.append("- `%s`" % rel)
    L.append("")
    L.append("## 六、孤着的一次性件（%d 个）" % len(孤测))
    L.append("")
    L.append("`_test-` / `tmp-` 开头，跑完就该清的那类。这里只报数量，名单在 JSON 里。")
    L.append("")
    L.append("## 七、宿主那层自己的线（js 之间 import）")
    L.append("")
    if data.get("js边"):
        for a, b in data["js边"]:
            L.append("- `%s` → `%s`" % (a, b))
    else:
        L.append("- 没扫到")
    L.append("")
    L.append("## 附录：全部 %d 条边" % len(edges))
    L.append("")
    L.append("| 从 | 到 | 怎么调的 |")
    L.append("| --- | --- | --- |")
    for a, b, kind in edges:
        L.append("| `%s` | `%s` | %s |" % (a, b, kind))
    L.append("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("表写到", OUT_MD)
    print("孤岛：正式", len(孤正), "一次性", len(孤测))


def 写md(data, 表):
    """旧版（已被 写表2 取代，留着对照）。"""
    edges = data["edges"]
    出 = data["出度"]
    入 = data["入度"]
    有边 = set(出) | set(入)
    全 = set(表.values())
    孤岛 = sorted(全 - 有边)
    顶层 = sorted([r for r in 全 if 入.get(r, 0) == 0 and 出.get(r, 0) > 0])
    叶 = sorted([r for r in 全 if 出.get(r, 0) == 0 and 入.get(r, 0) > 0])

    谁调我 = {}
    我调谁 = {}
    for a, b, kind in edges:
        谁调我.setdefault(b, []).append((a, kind))
        我调谁.setdefault(a, []).append((b, kind))

    L = []
    L.append("# V2 程序调用关系表")
    L.append("")
    L.append("扫的是 `.dsh-switchman\\run`（V2 线上真跑那棵），只读不改。")
    L.append("件的范围：486 个 `.py`，去掉 `__pycache__`、`tmp`、`tests`、`_axis_before` 四个目录后剩 **%d** 个。" % data["件数"])
    L.append("")
    L.append("## 一句话结论")
    L.append("")
    L.append("这棵树**没有主程序**。%d 个件里只有 %d 个跟别人有线，%d 个是孤的（谁也叫不到它、它也不叫别人）；"
             "最大的那个「叫别人」的件叫 `mk-all-memory-code.py`（喊 %d 个），最大的那个「被人叫」的件叫 `轴模块.py`（被 %d 个叫）。"
             % (data["件数"], len(有边), len(孤岛), 出.get("mk-all-memory-code.py", 0), 入.get("轴模块.py", 0)))
    L.append("")
    L.append("这正好是你那句话的实物：没有 main，所以谁都可能是入口，也就是谁都不是。")
    L.append("")
    L.append("## 二、外面进来的口（宿主插件叫起的 python）")
    L.append("")
    if data["外呼"]:
        见过 = set()
        for js, py, _pos in data["外呼"]:
            if (js, py) in 见过:
                continue
            见过.add((js, py))
            L.append("- `%s` → `%s`" % (js, py))
    else:
        L.append("- （宿主 js 里没扫到 .py 字样，说明宿主那层调 python 不是靠写死文件名；入口在 host\\context-watch.js 里）")
    L.append("")
    L.append("## 三、树干：被叫最多的 15 件")
    L.append("")
    L.append("| 件 | 被几个叫 | 谁在叫它 |")
    L.append("| --- | --- | --- |")
    for rel, n in list(入.items())[:15]:
        叫者 = "、".join(sorted({a for a, _ in 谁调我[rel]}))
        if len(叫者) > 90:
            叫者 = 叫者[:90] + "…"
        L.append("| `%s` | %d | %s |" % (rel, n, 叫者))
    L.append("")
    L.append("## 四、树干：叫别人最多的 10 件")
    L.append("")
    L.append("| 件 | 喊几个 | 喊谁 |")
    L.append("| --- | --- | --- |")
    for rel, n in list(出.items())[:10]:
        被 = "、".join(sorted({b for b, _ in 我调谁[rel]}))
        if len(被) > 90:
            被 = 被[:90] + "…"
        L.append("| `%s` | %d | %s |" % (rel, n, 被))
    L.append("")
    L.append("## 五、树冠：没人叫、但会叫别人的（%d 件，这些就是「事实上被当入口用」的）" % len(顶层))
    L.append("")
    for rel in 顶层:
        L.append("- `%s` → %d 个" % (rel, 出[rel]))
    L.append("")
    L.append("## 六、孤岛（%d 件，跟谁都没线）" % len(孤岛))
    L.append("")
    L.append("这批要么是一次性脚本、要么是被人用命令行手打的、要么是死件。前 40 个：")
    L.append("")
    for rel in 孤岛[:40]:
        L.append("- `%s`" % rel)
    if len(孤岛) > 40:
        L.append("- …还有 %d 个" % (len(孤岛) - 40))
    L.append("")
    L.append("## 七、宿主那层自己的线（js require）")
    L.append("")
    if data["js边"]:
        for a, b in data["js边"]:
            L.append("- `%s` → `%s`" % (a, b))
    else:
        L.append("- 没扫到 require")
    L.append("")
    L.append("## 附录：全部 %d 条边" % len(edges))
    L.append("")
    L.append("| 从 | 到 | 怎么调的 |")
    L.append("| --- | --- | --- |")
    for a, b, kind in edges:
        L.append("| `%s` | `%s` | %s |" % (a, b, kind))
    L.append("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("表写到", OUT_MD)


if __name__ == "__main__":
    主()
