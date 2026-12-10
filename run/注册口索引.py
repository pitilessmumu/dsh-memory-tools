# -*- coding: utf-8 -*-
"""注册口索引：把「注册的名字」和「谁真在叫它」摆到一张表上。

为什么要有这东西（2026-11-29）：宽口收和散件分档都卡在同一句话上——「零调用就该收成私件」。
可注册口有三副面孔，静态扫 `模块.函数` 只看得见一副：
  ① 注册.记(名, 模块.函数, 说明)                     属性式，扫得着
  ② 注册.记延迟(名, "模块.写轴", "工作件行们", 说明)   模块名在字符串里，扫属性一辈子扫不到
  ③ 共用.调(名, …)                                    调用点只剩别名字符串
外审 2026-11-29 点名的 34 个「零调用」里，有 5 个其实有调用者，就是这么漏掉的。这份索引把
注册端和消费端都扫出来，再判谁真没人叫。

用法：
    python .dsh-switchman\\run\\注册口索引.py --看             # 摘要：几名、几个零消费、几个悬空
    python .dsh-switchman\\run\\注册口索引.py --查 查索引       # 这个名字：目标、注册处、谁在叫
    python .dsh-switchman\\run\\注册口索引.py --出              # 写 state\\注册口索引.json + 一份 md
"""
import argparse
import ast
import datetime
import glob
import io
import json
import os
import sys

_这里 = os.path.abspath(__file__)
_SW = os.path.dirname(os.path.dirname(_这里))
V3 = os.path.join(_SW, "v3", "run")
宿主目录 = r"C:\1user\.dsh\profiles\desktop\node_modules\dsh-switchman\host"
JSON路 = os.path.join(_SW, "state", "注册口索引.json")
# 留用名单：认了要留的口写在这儿（名字 → 理由），扫描时单列一档，不再算「待清理」。
留用路 = os.path.join(_SW, "state", "注册口留用.json")
MD路 = os.path.join(_SW, "notes", "注册口索引-20261129.md")

_跳目录 = ("backups", "旧码", "快照", "__pycache__", "uv-cache", "work")


def 读(路):
    with io.open(路, encoding="utf-8", errors="replace") as f:
        return f.read()


def _走(底, 递归=True):
    出 = []
    if not os.path.isdir(底):
        return 出
    for 名 in sorted(os.listdir(底)):
        if 名 in _跳目录 or 名.startswith("."):
            continue
        路 = os.path.join(底, 名)
        if os.path.isdir(路):
            if 递归:
                出.extend(_走(路, 递归))
        else:
            出.append(路)
    return 出


def 活源():
    路们 = [p for p in _走(V3) if p.endswith(".py")]
    # 2026-11-30 09:56：v3 根上那些「门」也要扫。find.py／recall.py／回档.py／投递.py／
    # 日审三件.py 这些命令行入口就住在这儿，不扫它们，它们用过的口全被算成零证据
    # （`取("反查")` 就在 find.py:40）。递归=False：v3\run 上面已经扫过了，别扫两遍。
    路们 += [p for p in _走(os.path.join(_SW, "v3"), 递归=False) if p.endswith(".py")]
    路们 += [p for p in _走(os.path.join(_SW, "run"), 递归=False) if p.endswith(".py")]
    路们 += [p for p in _走(os.path.join(_SW, "tools"), 递归=False) if p.endswith(".py")]
    路们 += [p for p in _走(os.path.join(_SW, "watchdog")) if p.endswith(".py")]
    if os.path.isdir(宿主目录):
        路们 += [p for p in glob.glob(os.path.join(宿主目录, "*.js"))
                if ".bak" not in os.path.basename(p)]
    出 = []
    for p in 路们:
        if os.path.abspath(p) == _这里:
            continue
        try:
            出.append((p, 读(p)))
        except OSError:
            pass
    return 出


def _点名(节点):
    if isinstance(节点, ast.Name):
        return 节点.id
    if isinstance(节点, ast.Attribute):
        底 = _点名(节点.value)
        return (底 + "." + 节点.attr) if 底 else 节点.attr
    return ""


def _字(节点):
    if isinstance(节点, ast.Constant) and isinstance(节点.value, str):
        return 节点.value
    return ""


def 扫(源们):
    """-> {"注册": {名: {...}}, "消费": {名: [位置…]}, "直调": {函数名: [位置…]}}

    「直调」是第四种证据：模块之间不经过注册口，直接 `抽屉.记日审(...)`。它按**函数名**收，
    不辨模块，所以只算「同名直调」——不能当铁证，但足以把「零消费」这个词说准。
    """
    册 = {}
    费 = {}
    直 = {}
    测 = {}
    裸费 = {}   # 不带模块前缀的 取/调：先记这儿，只认注册过的名字
    for 路, 文 in 源们:
        相 = os.path.relpath(路, os.path.dirname(_SW)).replace("\\", "/")
        if 相.endswith(".js"):
            continue
        基 = os.path.basename(路)
        # 测试和自检里会故意叫不存在的名字（`共用\自检.py` 就有一句 调("归属啊") 验证要抛 KeyError），
        # 那不是悬空，单列一档，别把夹具当 bug。
        是测试 = 基.startswith("测试") or 基 == "自检.py"
        try:
            # 2026-11-30 10:11：文件头带 BOM 的真不少（注入/__init__.py 就是），
            # ast.parse 遇到 U+FEFF 直接 SyntaxError，而这儿的 except 是静的——整个文件
            # 悄悄被跳过，里面所有 `调/取` 都不算数，于是「接力最新」明明被 注入:360 调着，
            # 索引却报零消费。剥掉 BOM 再解析。
            树 = ast.parse(文.lstrip("\ufeff"))
        except SyntaxError:
            continue
        # 循环登记：`for _名 in ("根", "轴", …): 注册.记(_名, getattr(路径, _名))`。
        # 这种名字在变量里，按常量扫一辈子扫不到，只会被误报成「悬空」。
        for n in ast.walk(树):
            if not isinstance(n, ast.For):
                continue
            内 = list(ast.walk(n))
            是登记 = any(isinstance(x, ast.Call) and
                       _点名(x.func).endswith(("注册.记", "注册.记延迟", "注册.记位置"))
                       and x.args and not isinstance(x.args[0], ast.Constant) for x in 内)
            if not 是登记:
                continue
            常量们 = [e.value for e in getattr(n.iter, "elts", [])
                    if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            for 名 in 常量们:
                册.setdefault(名, {"目标": "（循环登记，名字来自 for 的常量表）", "延迟": False,
                                 "位置登": False, "说明": "循环登记，静态表只能看见常量表",
                                 "注册处": "%s:%d" % (相, getattr(n, "lineno", 0))})
        for n in ast.walk(树):
            if not isinstance(n, ast.Call):
                continue
            点 = _点名(n.func)
            if not 点:
                continue
            位置 = "%s:%d" % (相, getattr(n, "lineno", 0))
            if 点.endswith("注册.记") or 点.endswith("注册.记延迟") or 点.endswith("注册.记位置"):
                参 = n.args
                名 = _字(参[0]) if 参 else ""
                if not 名:
                    continue
                延迟 = 点.endswith("记延迟")
                位置登 = 点.endswith("记位置")
                if 延迟:
                    间 = _字(参[1]) if len(参) > 1 else ""
                    属 = _字(参[2]) if len(参) > 2 else ""
                    目标 = (间 + "." + 属) if (间 or 属) else ""
                else:
                    目标 = _点名(参[1]) if len(参) > 1 else ""
                说明 = _字(参[-1]) if len(参) > (2 if 延迟 else 1) else ""
                册[名] = {"目标": 目标, "延迟": 延迟, "位置登": 位置登,
                          "说明": 说明[:80], "注册处": 位置}
                continue
            段 = 点.split(".")
            # 2026-11-30 09:54：裸名字也要认。`取("反查")`、`调("找相关")` 这种不带模块前缀的
            # 写法（find.py:40、共用\自检.py 里都有）原来撞在下面那条 `len(段) < 2` 上被丢掉，
            # 于是这些口明明有人在用，索引却报「一条证据都没有」。
            if 段[-1] in ("调", "取") or 段[-1].endswith(("取", "调")):
                名 = _字(n.args[0]) if n.args else ""
                槽 = 费 if len(段) > 1 else 裸费
                if 名 and not 是测试:
                    槽.setdefault(名, []).append(位置)
                elif 名:
                    测.setdefault(名, []).append(位置)
                continue
            if len(段) < 2:
                continue
            if not 是测试:
                直.setdefault(段[-1], []).append(位置)
    for k, v in 裸费.items():
        if k in 册:                       # 只有真注册过的名字才算消费，别把本地同名函数算进来
            费.setdefault(k, []).extend(v)
    return {"注册": 册, "消费": 费, "直调": 直, "测试里叫的": 测}


def _末段(目标):
    return (目标 or "").split(".")[-1]


def 留用():
    """读留用名单：{名字: 理由}。文件不在、读坏了都当没有，绝不因此报错。"""
    try:
        with io.open(留用路, encoding="utf-8") as f:
            d = json.load(f)
        return {str(k): str(v or "") for k, v in (d or {}).items()}
    except (OSError, ValueError):
        return {}


def 判(索引):
    """五档：有消费／只有同名直调／零证据／留用（认了要留）／悬空。"""
    册, 费, 直 = 索引["注册"], 索引["消费"], 索引["直调"]
    有费, 只直调, 零 = [], [], []
    for k, v in 册.items():
        if 费.get(k):
            有费.append(k)
        elif 直.get(_末段(v["目标"])):
            只直调.append(k)
        else:
            零.append(k)
    # 留用名单里的名字从「零证据」里挑出来单列：它有理由，不是欠账。
    名们 = 留用()
    留 = [k for k in 零 if k in 名们]
    零 = [k for k in 零 if k not in 名们]
    悬空 = sorted([k for k in 费 if k not in 册])
    return sorted(有费), sorted(只直调), sorted(零), sorted(留), 悬空


def 摘要(索引):
    有费, 只直, 零, 留, 悬 = 判(索引)
    测 = 索引.get("测试里叫的") or {}
    只测 = sorted([k for k in 测 if k not in 索引["注册"]])
    return ("注册名 %d 个：有 `调` 消费 %d／只有同名直调 %d／一条证据都没有 %d／留用 %d／悬空 %d"
            "（另有 %d 个名字只在测试里被叫，单列不算悬空%s）"
            % (len(索引["注册"]), len(有费), len(只直), len(零), len(留), len(悬), len(只测),
               ("：" + "、".join(只测[:5])) if 只测 else ""))


def 出(索引):
    册, 费, 直 = 索引["注册"], 索引["消费"], 索引["直调"]
    有费, 只直, 零, 留, 悬 = 判(索引)
    账 = {
        "更新于": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "摘要": 摘要(索引),
        "注册": {k: dict(v, 消费=费.get(k) or [], 同名直调=直.get(_末段(v["目标"])) or [])
               for k, v in sorted(册.items())},
        "有消费": 有费, "只同名直调": 只直, "零证据": 零, "留用": 留, "悬空": 悬,
    }
    文 = ["# 注册口索引（2026-11-29 由 run\\注册口索引.py 生成，不许手改）", "",
          "判四档，别再把「没有 `调(\"名字\")`」直接当死：",
          "",
          "一是有 `调` 消费——铁证；二是只有**同名直调**（模块之间直接 `抽屉.记日审(...)`，"
          "按函数名认、不辨模块，算线索不算铁证）；三是一条证据都没有；四是悬空（`调` 了个谁都没注册的名字）。",
          "",
          "扫的是活的源：`v3\\run` 全部 py、`v3` 根上那些门、`run` 顶层、`tools` 顶层、`watchdog`（2026-11-30 起把 v3 根也扫进来）。"
          "不吃 `backups`／`旧码`／`快照`／`work`。宿主 js 不进（它只拼命令行，不认注册表）。",
          "", 摘要(索引), "",
          "## 一条证据都没有", "",
          "这一档**仍不等于没人要**：宿主、计划任务、快捷方式、人工命令四条路这里扫不到；"
          "要收之前先把这四条核过。", "",
          "| 名字 | 目标 | 注册处 | 说明 |", "|---|---|---|---|"]
    for k in 零:
        v = 册[k]
        文.append("| %s | %s | %s | %s |" % (k, v["目标"] or "—", v["注册处"], v["说明"] or ""))
    文 += ["", "## 留用（认了要留，理由写在这儿）", ""]
    理由 = 留用()
    if 留:
        文 += ["| 名字 | 理由 |", "|---|---|"]
        for k in 留:
            文.append("| %s | %s |" % (k, 理由.get(k) or "（没写理由）"))
    else:
        文.append("（还没有留用的）")
    文 += ["", "## 只有同名直调（可能是它在用，也可能是撞名）", "",
           "| 名字 | 目标 | 同名直调处（前二） |", "|---|---|---|"]
    for k in 只直:
        v = 册[k]
        击 = 直.get(_末段(v["目标"])) or []
        文.append("| %s | %s | %s |" % (k, v["目标"], "、".join(击[:2])))
    文 += ["", "## 悬空（`调` 了没注册的名字）", ""]
    if 悬:
        文.append("| 名字 | 谁在叫 |")
        文.append("|---|---|")
        for k in 悬:
            文.append("| %s | %s |" % (k, "、".join(费[k][:3])))
    else:
        文.append("没有。")
    文 += ["", "## 有 `调` 消费的注册名", ""]
    文.append("、".join(有费) or "（一个都没有）")
    文.append("")
    os.makedirs(os.path.dirname(JSON路), exist_ok=True)
    with io.open(JSON路, "w", encoding="utf-8", newline="\n") as f:
        json.dump(账, f, ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(MD路), exist_ok=True)
    with io.open(MD路, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(文))
    return 账


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--看", action="store_true")
    ap.add_argument("--查", default="")
    ap.add_argument("--出", action="store_true")
    参 = ap.parse_args()
    索引 = 扫(活源())
    if 参.查:
        名 = 参.查
        册 = 索引["注册"].get(名)
        费 = 索引["消费"].get(名) or []
        if not 册 and not 费:
            print("这个名字既没注册、也没人调：%s" % 名)
            return 1
        if 册:
            print("目标：%s%s" % (册["目标"] or "（没写）", "（延迟注册，模块名写在字符串里）" if 册["延迟"] else ""))
            print("注册处：%s" % 册["注册处"])
            print("说明：%s" % (册["说明"] or "（没写）"))
        else:
            print("这个名字没注册过（悬空）。")
        print("消费：%s" % ("；".join(费[:5]) + ("…共%d处" % len(费) if len(费) > 5 else "") if 费 else "零消费"))
        return 0
    if 参.出:
        账 = 出(索引)
        print(账["摘要"])
        print("写了 %s" % os.path.relpath(JSON路, os.path.dirname(_SW)))
        print("写了 %s" % os.path.relpath(MD路, os.path.dirname(_SW)))
        return 0
    print(摘要(索引))
    有费, 只直, 零, 留, 悬 = 判(索引)
    if 留:
        print("认了要留（不算欠账）：%s" % "、".join(留))
    if 零:
        print("一条证据都没有（前十个）：%s" % "、".join(零[:10]))
    if 只直:
        print("只有同名直调（前十个）：%s" % "、".join(只直[:10]))
    if 悬:
        print("悬空：%s" % "、".join(悬))
    return 0


if __name__ == "__main__":
    sys.exit(主())
