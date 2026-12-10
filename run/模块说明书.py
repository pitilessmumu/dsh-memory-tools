# -*- coding: utf-8 -*-
"""模块说明书：每个模块／每本册「是干什么的、里面有什么、每样是干什么的」。

全部从源码抽，不凭记忆写：
  ① 模块的头部 docstring（那段本来就是「这是干什么的」）
  ② 里面每个公开函数、带它自己的第一句 docstring
  ③ 行数、路径

用法：python .dsh-switchman\\run\\模块说明书.py [--出 <md 路径>]
"""
import argparse
import ast
import datetime
import io
import os
import sys

_SW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V3 = os.path.join(_SW, "v3", "run")
模块根 = os.path.join(V3, "模块")
册根 = os.path.join(V3, "共用", "册")
出默 = os.path.join(os.path.dirname(_SW), "inbox", "二夏文档", "二夏-模块说明书-20261129.md")


def 首段(文, 树):
    """模块头说明：取文件第一段 docstring（不是函数里的）。"""
    d = ast.get_docstring(树) or ""
    if not d:
        return "（这个文件头没写说明）"
    行们 = [x.strip() for x in d.splitlines() if x.strip()]
    return " ".join(行们[:3])[:300]


def 函数们(树):
    出 = []
    for n in 树.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_"):
            d = (ast.get_docstring(n) or "").strip().splitlines()
            话 = d[0].strip() if d else ""
            出.append((n.name, 话[:110], n.end_lineno - n.lineno + 1))
    return 出


def 收(路):
    try:
        with io.open(路, encoding="utf-8", errors="replace") as f:
            文 = f.read()
        树 = ast.parse(文)
    except (OSError, SyntaxError) as e:
        return {"路": 路, "错": "%s: %s" % (type(e).__name__, e)}
    return {"路": 路, "首段": 首段(文, 树), "函数": 函数们(树), "行数": 文.count("\n") + 1}


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--出", default=出默)
    参 = ap.parse_args()

    模们 = []
    if os.path.isdir(模块根):
        for 名 in sorted(os.listdir(模块根)):
            路 = os.path.join(模块根, 名, "__init__.py")
            if os.path.isfile(路):
                模们.append((名, 收(路)))

    册们 = []
    if os.path.isdir(册根):
        for 名 in sorted(os.listdir(册根)):
            if 名.endswith(".py") and not 名.startswith("测试") and 名 != "__init__.py":
                册们.append((名[:-3], 收(os.path.join(册根, 名))))

    文 = ["# 模块说明书（2026-11-29 自动生成，不许手改）", "",
          "来源：`v3\\run\\模块\\*\\__init__.py` 与 `v3\\run\\共用\\册\\*.py`。"
          "每条的「说明」是文件头 docstring 的前几句原话，函数后面的短句是它自己的第一行说明。"
          "生成器：`run\\模块说明书.py`。", "",
          "一共 %d 个模块、%d 本册。" % (len(模们), len(册们)), ""]

    def 写一节(标题, 条目们):
        文.append("## " + 标题)
        文.append("")
        for 名, o in 条目们:
            文.append("### `%s`（%d 行）" % (名, o.get("行数", 0)))
            if "错" in o:
                文.append("读不出来：%s" % o["错"])
                文.append("")
                continue
            文.append("")
            文.append("说明：" + o["首段"])
            文.append("")
            函 = o["函数"]
            if 函:
                文.append("里面有这些（%d 个公开函数）：" % len(函))
                文.append("")
                for fn, 话, 行数 in 函:
                    文.append("- `%s`（%d 行）%s" % (fn, 行数, ("—— " + 话) if 话 else "——（没写说明）"))
            else:
                文.append("里面没有公开函数（只有私有实现或常量）。")
            文.append("")

    写一节("模块（v3\\run\\模块）", 模们)
    写一节("册（v3\\run\\共用\\册）", 册们)

    文.append("## 附：这份说明书回答不了的东西")
    文.append("")
    文.append("它只抽「文件头怎么写的」和「函数叫什么」。函数写得对不对、这句说明跟实现是否一致，它判不了——"
              "那正好是要外审去看的：抽一条函数说明，去对它的实现，看有没有「说明还在讲旧行为」的。")
    文.append("")

    路 = 参.出
    os.makedirs(os.path.dirname(路), exist_ok=True)
    with io.open(路, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(文))
    print("模块 %d 个、册 %d 本" % (len(模们), len(册们)))
    print("写出 %d 字节 -> %s" % (len("\n".join(文).encode("utf-8")), os.path.relpath(路, os.path.dirname(_SW))))
    for 名, o in 模们 + 册们:
        if "错" in o:
            print("  读不出：%s（%s）" % (名, o["错"]))
    return 0


if __name__ == "__main__":
    sys.exit(主())
