# coding: utf-8
# DECISION: 调用清单是派生件、源头只有一处——各间真实函数签名 + ast 走出来的真实调用点，不手写、注释里提到的不算 | when: 2026-11-10 | cause: 木木 22:37 定的规矩：同一份事实手写两处，改一处忘一处就漂
"""生成调用清单：把每间对外真有名有姓的函数抄成一张表，并且数出「外面到底有几个人在叫它」。

为什么要生成、不手写（木木 2026-11-10 22:37 定的规矩：表是派生件，源头只有一处）：
同一份事实手写两处，改一处忘一处就漂。源头有两个：各间 `__init__.py` 里真实的函数签名，
和全库代码里真实的调用点（拿 ast 走一遍语法树，注释和说明文字里提到的不算）。

怎么跑（cwd = v3\\run，PYTHONPATH 指到 run，不许在代码里插 sys.path）：
    python 生成调用清单.py            写 .dsh-switchman\\v3\\调用清单.md
    python 生成调用清单.py --核       只比不写；跟盘上那份不一致退 1
参数只认这两样；多给/认不得 → 退 2，一个字节都不写。

清单里每一行是这样：名字(参数) → 外面点名几处、在哪；没人叫就直说没人叫。
「外面」= 这间自己的文件夹以外（同间互相调不算外面），测试文件单列。
"""
import ast
import datetime
import importlib
import inspect
import os
import sys

run = os.path.dirname(os.path.abspath(__file__))
根 = os.path.dirname(run)                    # v3
清单路 = os.path.join(根, "调用清单.md")
模块目录 = os.path.join(run, "模块")


def 各间():
    """「模块」下面每一间（有 __init__.py 的文件夹）的名字，按名字排。"""
    名们 = []
    for 名 in sorted(os.listdir(模块目录)):
        目 = os.path.join(模块目录, 名)
        if os.path.isdir(目) and os.path.isfile(os.path.join(目, "__init__.py")):
            名们.append(名)
    return 名们


def _签名(函):
    参 = inspect.signature(函)
    行 = []
    for 名, p in 参.parameters.items():
        if p.kind == p.VAR_POSITIONAL:
            行.append("*" + 名)
        elif p.kind == p.VAR_KEYWORD:
            行.append("**" + 名)
        elif p.default is p.empty:
            行.append(名)
        else:
            行.append("%s=%r" % (名, p.default))
    return ", ".join(行)


def _说明(函):
    文 = inspect.getdoc(函) or ""
    for line in 文.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def 一间(名):
    m = importlib.import_module("模块." + 名)
    out = []
    for 函名 in sorted(dir(m)):
        if 函名.startswith("_"):
            continue
        函 = getattr(m, 函名)
        if not inspect.isfunction(函):
            continue
        out.append((函名, _签名(函), _说明(函)))
    return out


# ── 数「外面谁在叫」：走语法树，注释和说明文字里提到的不算 ──────────────
def _文件们():
    """要扫的 .py：run 下全部 + v3 根上那几件；跳过 _ 开头、旧 目录。"""
    out = []
    for 底, 目录们, 文件们 in os.walk(run):
        目录们[:] = [d for d in 目录们 if not d.startswith("_") and d not in ("旧", "__pycache__")]
        for f in 文件们:
            if f.endswith(".py") and not f.startswith("_"):
                out.append(os.path.join(底, f))
    for f in os.listdir(根):
        p = os.path.join(根, f)
        if f.endswith(".py") and not f.startswith("_") and os.path.isfile(p):
            out.append(p)
    return out


def _别名(树):
    """这一份文件里，哪些名字指的是「模块.某间」：import 的、from 的、m = 取模块("X") 的。"""
    表 = {}
    for 节 in ast.walk(树):
        if isinstance(节, ast.ImportFrom) and 节.module == "模块":
            for a in 节.names:
                表[a.asname or a.name] = a.name
        elif isinstance(节, ast.ImportFrom) and (节.module or "").startswith("模块."):
            间 = 节.module.split(".", 1)[1]
            for a in 节.names:
                if a.name == 间:
                    表[a.asname or a.name] = 间
        elif isinstance(节, ast.Import):
            # `import 模块.写轴 as 写轴`：绑的是「模块.写轴」这一层，
            # 以前只认 ImportFrom，这种文件别名表为空、整份被跳过（2026-12-03 全审第 63 条第 5 条）。
            for a in 节.names:
                段们 = a.name.split(".")
                if len(段们) == 2 and 段们[0] == "模块":
                    表[a.asname or 段们[1]] = 段们[1]
        elif isinstance(节, ast.Assign) and isinstance(节.value, ast.Call):
            调 = 节.value.func
            if isinstance(调, ast.Name) and 调.id == "取模块" and 节.value.args:
                a0 = 节.value.args[0]
                if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                    for t in 节.targets:
                        if isinstance(t, ast.Name):
                            表[t.id] = a0.value
    return 表


def _叫谁(节, 别名表):
    """一个调用节点指的是 (间, 函) 还是 None。"""
    if not isinstance(节, ast.Call):
        return None
    调 = 节.func
    if not isinstance(调, ast.Attribute):
        return None
    函 = 调.attr
    底 = 调.value
    if isinstance(底, ast.Name) and 底.id in 别名表:
        return (别名表[底.id], 函)
    if isinstance(底, ast.Attribute) and isinstance(底.value, ast.Name) and 底.value.id == "模块":
        return (底.attr, 函)
    if isinstance(底, ast.Call) and isinstance(底.func, ast.Name) and 底.func.id == "取模块" and 底.args:
        a0 = 底.args[0]
        if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
            return (a0.value, 函)
    return None


def _是测试(路):
    """这个调用点算不算测试文件（2026-12-10 G 画的口径）。

    只认两种：文件名正好是 `测试.py`，或者以 `测试_` 开头。
    **不许写成「凡是以 测试 开头」**——那会把 `测试-xxx.py` 这种横线命名的也卷进来，
    统计数一松就跳。横线那类以后真放进 v3\\run 再单独议。
    """
    名 = os.path.basename(路)
    return 名 == "测试.py" or 名.startswith("测试_")


def _共用名们(树):
    """这份文件里哪些名字指向 `共用`（`import 共用` 和 `import 共用 as X`）。

    2026-12-10 G：条四只认「对象是共用或它在本文件里的别名」这一种按名字调，
    别的一律不猜。
    """
    名们 = set()
    for 节 in ast.walk(树):
        if isinstance(节, ast.Import):
            for a in 节.names:
                if a.name == "共用":
                    名们.add(a.asname or "共用")
        elif isinstance(节, ast.ImportFrom):
            for a in 节.names:
                if a.name == "共用":
                    名们.add(a.asname or "共用")
    return 名们


def _按名调(节, 共用名们):
    """`共用.调("名字", …)` -> "名字"；不是这种写法就 None。

    条四口径（G 2026-12-10 16:50）：属性名是 `调`、对象是共用（或本文件别名）、
    第一个参数是**字符串常量**，才算。第一个参数不是常量的不猜；`取模块(...)("名")`
    那种是另一类，这次不认；旧名不另认。
    """
    if not isinstance(节, ast.Call):
        return None
    f = 节.func
    if not isinstance(f, ast.Attribute) or f.attr != "调":
        return None
    if not isinstance(f.value, ast.Name) or f.value.id not in 共用名们:
        return None
    if not 节.args:
        return None
    a0 = 节.args[0]
    if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
        return a0.value
    return None


def 调用点全():
    """-> ({(间, 函): [(相对路:行, 是不是测试), ...]},
           {属性名: [相对路:行, ...]},
           {名字: [(相对路:行, 是不是测试), ...]})。

    第二份是「认不出是谁在叫」：别名表空、文件又沾着「模块」这一层时，像
    ``写轴.读轴()`` 这种属性调用没法断言它不属于某个间——宁可标未知，也不写成
    「没人叫」（2026-12-03 全审第 63 条第 5 条）。

    第三份是**靠名字调**（`共用.调("名字", …)`）——语法树看不见它调的是谁，
    单独记一份给清单单列一行；既不许并进「外面点名」，也不许当「没人叫」。
    """
    得 = {}
    未知 = {}
    名字调 = {}
    for 路 in _文件们():
        try:
            with open(路, encoding="utf-8") as f:
                源 = f.read()
            树 = ast.parse(源, 路)
        except (OSError, SyntaxError):
            continue
        别名表 = _别名(树)
        共用名们 = _共用名们(树)
        # 空别名表不再等于「这份文件跟模块这一层无关」：`模块.写轴.读轴` 和
        # `import 模块.写轴 as 写轴` 都不需要别名表。只有没法归到某个间的属性调用
        # 才记成「未知」，让清单别把「没认出来」说成「没人叫」。
        空表沾模块 = (not 别名表) and any(
            词 in 源 for 词 in ("import 模块", "from 模块", "取模块("))
        for 节 in ast.walk(树):
            中 = _叫谁(节, 别名表)
            相对 = os.path.relpath(路, 根).replace("\\", "/")
            if not 中:
                按名 = _按名调(节, 共用名们)
                if 按名 is not None:
                    名字调.setdefault(按名, []).append(
                        ("%s:%d" % (相对, 节.lineno), _是测试(路)))
                    continue
                if (空表沾模块 and isinstance(节, ast.Call)
                        and isinstance(节.func, ast.Attribute)):
                    未知.setdefault(节.func.attr, []).append("%s:%d" % (相对, 节.lineno))
                continue
            间, _函 = 中
            自家 = os.path.join(模块目录, 间)
            if os.path.abspath(路).startswith(os.path.abspath(自家) + os.sep):
                continue  # 同间互相调，不算外面
            得.setdefault(中, []).append(("%s:%d" % (相对, 节.lineno),
                                         _是测试(路)))
    return 得, 未知, 名字调


def 调用点():
    """只要调用点那份（旧口，保持原样）。"""
    return 调用点全()[0]


# 2026-12-10 龙娘裁定：清单自己带着「上次生成于」，别只靠文件 mtime 猜；
# 核对时这一行不算内容（不然每生成一次就判一次不一致），年龄只告警、不判失败。
生成于前缀 = "生成于："
龄告警天 = 7


def _剥生成于(文):
    """把「生成于：…」那一行摘掉——时间戳不该让 --核 每次都判不一致。"""
    return "\n".join(l for l in str(文 or "").splitlines()
                     if not l.startswith(生成于前缀))


def _上次生成于(文):
    """从清单里读回「上次生成于」的原文；没有就空串（老版本清单还没这行）。"""
    for l in str(文 or "").splitlines():
        if l.startswith(生成于前缀):
            return l[len(生成于前缀):].strip()
    return ""


def _龄天(文里时间):
    """「上次生成于」-> 距今几天（float）；读不出来给 None，绝不猜。"""
    try:
        t = datetime.datetime.strptime(str(文里时间 or "").strip(), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None
    return (datetime.datetime.now() - t).total_seconds() / 86400.0


def 拼(生成于=""):
    点, 未知, 名字调 = 调用点全()
    行 = [
        "# 调用清单（生成的，别手改）",
        "",
        "%s%s" % (生成于前缀, 生成于 or "（没写时间）"),
        "每行两截：前半是名字和参数（从 `__init__.py` 的真签名来），后半是「外面谁在叫它」"
        "（拿 ast 走语法树数出来的，注释和说明文字里提到的不算）。",
        "名字不以 _ 开头的才算合同，带下划线的是屋里的，外面别碰。「外面」= 这间自己的文件夹以外。",
        "",
        "重新生成（cwd = `v3\\run`，PYTHONPATH 指到 run）：`python 生成调用清单.py`；",
        "只核对不写：`python 生成调用清单.py --核`（跟盘上不一致退 1；顺带报这份清单多大了）。",
        "",
    ]
    空手 = 0
    for 名 in 各间():
        函数们 = 一间(名)
        行.append("## %s（%d 个名字）" % (名, len(函数们)))
        行.append("")
        for 函名, 参, 说 in 函数们:
            点们 = 点.get((名, 函名), [])
            真 = [p for p, 测 in 点们 if not 测]
            测 = [p for p, 测 in 点们 if 测]
            名调们 = 名字调.get(函名, [])
            名调真 = [p for p, 测 in 名调们 if not 测]
            名调测 = [p for p, 测 in 名调们 if 测]
            if 真:
                后 = "外面点名 %d 处：%s" % (len(真), "、".join(真))
            elif 函名 in 未知:
                后 = ("外面没人叫，但有 %d 处调用点认不出是不是它（未知，先别当没人用）：%s"
                      % (len(未知[函名]), "、".join(未知[函名])))
            elif 名调真 or 名调测:
                # 条四（G 2026-12-10 16:50）：靠名字调的不并进「外面点名」，
                # 但**绝对不许**再写成「外面没人叫」——那会让接口收缩删错口。
                后 = "外面没有直接点名的调用（靠名字调，见下一行）"
            else:
                后 = "外面没人叫（只在测试或自己屋里用）"
                空手 += 1
            if 测:
                后 += "；测试 %d 处" % len(测)
            行.append("- %s(%s)" % (函名, 参))
            行.append("    %s" % 说 if 说 else "    （没写说明）")
            行.append("    %s" % 后)
            if 名调们:
                行.append("    靠名字调 %d 处：%s" % (
                    len(名调们), "、".join(p for p, _测 in 名调们)))
        行.append("")
    行.append("合计 %d 个名字，其中外面没人叫的 %d 个。" % (
        sum(len(一间(n)) for n in 各间()), 空手))
    return "\n".join(行).rstrip("\n") + "\n"


def main(argv):
    参数 = list(argv)
    不认 = [a for a in 参数 if a != "--核"]
    if 不认:
        print("认不得的参数：%s" % "、".join(不认))
        print("用法：生成调用清单.py（重写清单）／生成调用清单.py --核（只比不写）")
        return 2
    if 参数.count("--核") > 1:
        print("--核 给一次就够：收到 %d 次" % 参数.count("--核"))
        print("用法：生成调用清单.py（重写清单）／生成调用清单.py --核（只比不写）")
        return 2
    时间 = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    新 = 拼(时间)
    旧 = ""
    if os.path.isfile(清单路):
        with open(清单路, encoding="utf-8") as f:
            旧 = f.read()
    if "--核" in 参数:
        if _剥生成于(旧) != _剥生成于(新):
            print("调用清单跟真签名/真调用点对不上，重生成一次：python 生成调用清单.py")
            return 1
        print("调用清单跟真签名、真调用点一致")
        上次 = _上次生成于(旧)
        盘时 = "（清单还没生成过）"
        if os.path.isfile(清单路):
            盘时 = datetime.datetime.fromtimestamp(
                os.path.getmtime(清单路)).strftime("%Y-%m-%d %H:%M:%S")
        print("上次生成于：%s；清单文件改于：%s"
              % (上次 or "（清单里没这行，是老版本）", 盘时))
        龄 = _龄天(上次)
        if 龄 is not None and 龄 > 龄告警天:
            print("⚠ 这份清单已经 %.1f 天没重生成（超过 %d 天）——先重生成再信它；"
                  "这一条只是告警，内容一致就不算失败。" % (龄, 龄告警天))
        return 0
    with open(清单路, "w", encoding="utf-8", newline="\n") as f:
        f.write(新)
    print("写了 %s（%d 字）" % (清单路, len(新)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
