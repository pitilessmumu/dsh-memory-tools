# -*- coding: utf-8 -*-
# DECISION: 尺二扫「册」时跳过驱动件，单印一行 | when: 2026-11-16 | cause: 语料.py／write-gate.py 是跑起来才动的驱动件（自己 print、自己 sys.exit），拿「零件只 return」量它们等于把工具的本分判成破规矩；名单只认 路径.py 那一份
"""归并版四把尺的合闸件（真判版，2026-11-14 00:3x 重写）。

挂靠：不进运行链——共用工具箱（run\共用\工具柜）里的尺，只用来量主程序，不被谁 import
当依赖，也不接进 V3 的调用链（2026-11-15 01:14 木木裁：像干完活给人家留的扳手、螺丝刀）。

判绿标准一字不改，抄 `.dsh-switchman\work\收口判据-20261113.md` 的 12:03 原口径：
  一、名字只写一处：`清单` 里名字不重（一个模块只许一个名）、报的数跟它真列出来的名字
    对平、`_待搬` 归零、`册\抽屉.py` 里有真函数体（不是空壳）、`册\钟.py` 与待搬的
    `clock-index.py` 同名不同物这处清掉。
      抽屉那一条 2026-11-15 01:03 换了判法（木木当场裁）：原来判「v3\抽屉.py 存在＝真身
    还堆在根上」，现在判「若在，只许是薄门」——看结构不看路径，门立起来不再假红。
  二、册只 return：册里 .py 的 `sys.stderr` 只许出现在写失败的 except 里（报丧一次，
    写进去了就闭嘴——2026-11-14 06:45 木木定的开关）、`sys.exit` 0 处、`print` 0 处、
    import 时真副作用 0 处。
      2026-11-24 重定口径（摸底报告 work\尺二债摸底-20261124.md）：这三条一律只看
    **import 这一刻真会执行到的路径**（跳过 def/class/lambda、跳过 `__main__` 守卫），
    只有真副作用（开文件/写盘/连库/起进程/网络/打印/退出）判红；纯计算与函数体里的
    print/exit 另报一行、不判红。考卷（`测试_*`）与驱动件不按零件量——名单在 路径.py。
  三、路径只认登记表：册里自拼路径 0 处、现役 .py 里 sys.path.insert 0 处
    （工具柜这一层从 2026-11-16 起也算现役、也进这把尺的账：柜里谁自己插路，一样红）。
  四、一个口进：宿主 F′ 1 行、main.py 直连 0、宿主不读镜像轴。

上一版（23:49）的五处放水，这一版逐条堵上：
  · 尺一不再只查「有没有报数」，查重／对平／待搬／抽屉／钟 各判各的（2026-11-14 06:39
  起不再钉 55 这个快照数，木木裁的）。
  · 尺二补 print，且 stderr 认三种形态（sys.stderr、from sys import stderr、print(file=...)）。
  · 尺三数「处」不数「件」，白名单不再由现盘生成——自举只报数、不豁免（85 待木木裁）。
  · 尺四改用 AST 判直连与闸的先后，不再靠字符串包含。

退 0 = 四把全绿；退 1 = 哪一条不绿，逐条列。
只读，不改任何东西。
"""
import ast
import io
import json
import os
import re
import subprocess
import sys

# 2026-11-15 搬进 共用\工具柜（工具箱位）：工具柜→共用→run→v3→.dsh-switchman→工作区根，五层。
根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "..", "..", "..", "..", ".."))
v3 = os.path.join(根, ".dsh-switchman", "v3")
run = os.path.join(v3, "run")
册 = os.path.join(run, "共用", "册")
宿主 = r"C:\1user\.dsh\profiles\desktop\node_modules\dsh-switchman\host"

# 路径由 壳.py 给（2026-11-16）：这件自己不插 sys.path；跑法 `python 壳.py 归并版四把.py`。
from 共用.册 import 路径 as _路径  # noqa: E402

py = str(_路径.解释器())

# 2026-11-16 驱动件：跑起来才动的件（自己 print、自己 sys.exit、由父进程当子进程起），
# 不是供人 import 的零件。名单只在 路径.py 写一处（路径.驱动件），这里只读；跳过它们，
# 单印一行「驱动件 N 件，不按零件量」——不拿它们顶业务件，也不让它们把尺二染红。
# 2026-11-24 名单补齐 提料.py／剥会话.py（它们本来就合这三条定义，见 路径.py 那段注释）。
驱动件 = set(getattr(_路径, "驱动件", ()))

坏 = []
说明 = []
数 = {}


bom件 = set()


def 读(p):
    """读一份文件；开头带 BOM 的一律吃掉再解析（2026-11-24 木木定：两把尺统一吃 BOM）。

    来由：v3 里有三份 .py 开头带 UTF-8 BOM（模块\\__init__.py、扫虚段\\测试.py、
    收工\\测试.py）。旧版按 utf-8 读，BOM 解成 \ufeff，ast.parse 报 SyntaxError，
    尺三那边又 except SyntaxError: continue 静默跳过——BOM 文件里的 sys.path.insert
    四把一只看不见，跟 85 号判据（一直用 utf-8-sig）对不上账。utf-8-sig 只在文件
    开头吃 BOM，没 BOM 的文件一个字节都不变；顺手把读到过的 BOM 件记下来，结论里
    印一行「BOM 文件 N 件」，证明是读进去了，不是嘴上说吃了。
    """
    原 = io.open(p, "rb").read()
    if 原.startswith(b"\xef\xbb\xbf"):
        bom件.add(os.path.abspath(p))
    return 原.decode("utf-8-sig", errors="replace")


def 册件():
    return sorted(f for f in os.listdir(册) if f.endswith(".py"))


def 树(f, 全=None):
    return ast.parse(读(os.path.join(全 or 册, f)))


# ── 尺一：名字只写一处 ────────────────────────────────────────────────
p = subprocess.run([py, os.path.join(run, "main", "main.py"), "清单"],
                   cwd=run, capture_output=True, text=True, encoding="utf-8",
                   errors="replace", timeout=120)
出 = p.stdout or ""
条 = 0
if p.returncode != 0:
    坏.append("尺一：清单 退 %d" % p.returncode)
else:
    m = re.search(r"库能调的\s*(\d+)\s*个", 出)
    if not m:
        坏.append("尺一：清单 没报「库能调的 N 个」")
    else:
        条 = int(m.group(1))
        数["清单报数"] = 条
        # 2026-11-14 06:39 木木裁：55 是 11-13 那天的快照，没有自明性——这两天加了说法、
        # 收工两间（读/翻/有/记、是告别/要不要收/念一句）和弯写侧 11 条注册，数涨到 77 是
        # 对的。数数只能证明那天是 55，证明不了今天对不对，盘一动就假红。
        #
        # 06:40 再改一刀：不去解析清单的排版（名字长短不一，一解析就漏五条），直接问注册表。
        # 表里同名再记会抛，所以「同名两条」根本进不来；真该防的是木木 06:39 点名的那个毛病
        # ——**一个东西顶着两个名字**（两个名字调到同一个对象），那才是两条路通到一个东西。
        # 顺带把「清单报的数」跟表里真记着的条数对平，对不上就是账和嘴不一致。
        探针 = (
            "import json, 共用\n"
            "from 共用 import 注册 as R\n"
            # 2026-12-03 全审第 62 步：别名按「真实实现」聚合，不拿待装占位实例比 id。
            # 两个延迟名指向同一实现时，R.别名组() 会先把占位解析成真身再分组。
            'print(json.dumps({"总数": len(R._表), "别名": R.别名组(),'
            ' "待搬": sorted(R._位置), "旧名": sorted(R._旧名)}, ensure_ascii=False))\n'
        )
        q = subprocess.run([py, "-c", 探针], cwd=run, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        if q.returncode != 0:
            坏.append("尺一：注册表探针 退 %d：%s"
                      % (q.returncode, (q.stderr or "").strip()[:200]))
        else:
            账 = json.loads(q.stdout.strip().splitlines()[-1])
            数["清单名字数"] = 账["总数"]
            数["清单重名"] = len(账["别名"])
            if 账["别名"]:
                坏.append("尺一：一个东西顶着两个名字 %d 处（两条路通到一个东西）：%s"
                          % (len(账["别名"]),
                             "；".join("／".join(g) for g in 账["别名"][:5])))
            if 账["待搬"]:
                坏.append("尺一：注册表里还挂着 %d 个待搬：%s"
                          % (len(账["待搬"]), "、".join(账["待搬"])))
            if 账["总数"] != 条:
                坏.append("尺一：清单报 %d 个，注册表里真记着 %d 个——自己跟自己对不上"
                          % (条, 账["总数"]))

# 待搬：直接读 共用\__init__.py 的那个 dict，不认输出
_init = 树("__init__.py", run + "\\共用")
待搬 = []
for n in ast.walk(_init):
    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict):
        for t in n.targets:
            if isinstance(t, ast.Name) and t.id == "_待搬":
                待搬 = [k.value for k in n.value.keys if isinstance(k, ast.Constant)]
数["待搬"] = len(待搬)
if 待搬:
    坏.append("尺一：_待搬 还剩 %d 个：%s" % (len(待搬), "／".join(待搬)))

# 抽屉：册里得有真函数体；根上的 v3\抽屉.py 若在，只许是薄门
# 2026-11-15 01:03 木木当场裁：一个模块一扇门（判卷、门房都这么站），门只解析参数、说人话、给码。
# 原来那条判的是「v3\抽屉.py 存在＝真身还堆在根上」——11-13 搬家那天的临时闸，只看路径不看结构，
# 门一立就假红（它连门里写的是什么都不读）。换成判门：import 只许标准库＋run 下、insert 0 处、
# 不自己开文件拼路径、库房动词 0 处、单个函数不过 45 行。比原来那条严，不是放水。
抽屉 = 树("抽屉.py")
defs = [n for n in 抽屉.body if isinstance(n, ast.FunctionDef)]
空壳 = []
for d in defs:
    体 = [s for s in d.body if not (isinstance(s, ast.Expr)
                                  and isinstance(s.value, ast.Constant))]
    if 体 and all(isinstance(s, ast.Raise) for s in 体) and len(defs) <= 3:
        空壳.append(d.name)
数["抽屉函数"] = len(defs)
if not defs:
    坏.append("尺一：册\\抽屉.py 里没有函数")
elif 空壳:
    坏.append("尺一：册\\抽屉.py 还是空壳（%s 只抛 NotImplementedError）" % "／".join(空壳))

门路 = os.path.join(v3, "抽屉.py")
if os.path.exists(门路):
    门 = ast.parse(读(门路))
    函 = [n for n in 门.body if isinstance(n, ast.FunctionDef)]
    门坏 = []
    if not 函:
        门坏.append("一个函数都没有")
    最长 = max((n.end_lineno - n.lineno + 1) for n in 函) if 函 else 0
    数["抽屉门行数"] = len(读(门路).splitlines())
    数["抽屉门最长函数"] = 最长
    if 最长 > 45:
        门坏.append("最长的函数 %d 行（四十五以内）" % 最长)
    标准 = {"argparse", "sys", "os", "re", "datetime", "json", "time"}
    库房动词 = {"落针", "摘针", "加格", "删格", "推翻", "核账", "存", "建柜",
                "记日审", "日审结账", "铺"}
    for n in ast.walk(门):
        if isinstance(n, ast.Import):
            门坏 += ["import " + a.name for a in n.names
                     if a.name.split(".")[0] not in 标准]
        elif isinstance(n, ast.ImportFrom):
            首 = (n.module or "").split(".")[0]
            if 首 not in 标准 and 首 != "run":
                门坏.append("from %s import …" % (n.module or "?"))
        elif isinstance(n, ast.Call):
            f = n.func
            叫 = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if 叫 == "insert":
                门坏.append("sys.path.insert")
            elif 叫 == "open":
                门坏.append("自己开文件 open()")
            elif (叫 == "join" and isinstance(f, ast.Attribute)
                  and isinstance(f.value, ast.Attribute) and f.value.attr == "path"):
                门坏.append("自己拼路径 os.path.join")
            elif 叫 in 库房动词:
                门坏.append("门里碰库房动词 " + 叫)
    if 门坏:
        坏.append("尺一：v3\\抽屉.py 这扇门不是薄门——%s" % "；".join(门坏[:6]))

# 钟：册\钟.py 在、有 现在()；现役里不再有 clock-index.py
钟件 = os.path.join(册, "钟.py")
钟有 = os.path.exists(钟件) and any(
    isinstance(n, ast.FunctionDef) and n.name == "现在" for n in 树("钟.py").body)
数["钟"] = 1 if 钟有 else 0
if not 钟有:
    坏.append("尺一：册\\钟.py 不在或没有 现在()")
野钟 = []
for dp, dn, fn in os.walk(v3):
    # 2026-11-15 木木裁：工具柜是「共用」里挂靠的工具箱位，不进运行链——数现役的作用域划到这儿为止。「量具」那一栏留给 模块\量具（另一间，这一趟没跟改），口径照旧。
    dn[:] = [d for d in dn if d not in ("旧", "backups", "__pycache__", ".git", "量具", "工具柜")]
    if "clock-index.py" in fn:
        野钟.append(os.path.relpath(os.path.join(dp, "clock-index.py"), v3))
if 野钟:
    坏.append("尺一：现役里还有 clock-index.py %d 件：%s" % (len(野钟), "、".join(野钟)))

# ── 尺二：册只 return ────────────────────────────────────────────────
def _点(n, 名):
    return isinstance(n, ast.Name) and n.id == 名


def _属(n, 模块, 名):
    return (isinstance(n, ast.Attribute) and n.attr == 名
            and isinstance(n.value, ast.Name) and n.value.id == 模块)


def _从sys导入(树_, 名):
    for n in ast.walk(树_):
        if isinstance(n, ast.ImportFrom) and n.module == "sys":
            if any(a.name == 名 and not a.asname for a in n.names):
                return True
    return False


def _except里(树_):
    """回一组 id()：落在 except 分支里的节点。报丧的嘴只许开在这儿。

    2026-11-14 06:45 木木定的开关：报不报只看「有没有落到册上」——写进去了就闭嘴，
    没写进去每次都得报。所以 stderr 只许出现在写失败的 except 里，成功路径一句都不许多。
    """
    里 = set()

    def 走(n, 在=False):
        if isinstance(n, ast.ExceptHandler):
            在 = True
        for 子 in ast.iter_child_nodes(n):
            if 在:
                里.add(id(子))
            走(子, 在)

    for 语句 in getattr(树_, "body", []):
        走(语句)
    return 里


# ── 尺二口径（2026-11-24 重定，摸底报告 work\尺二债摸底-20261124.md）─────────
# 旧口径三处毛病：①整棵 AST 数 print/exit，不看位置——函数体里、__main__ 守卫里的都算成
# 「import 时干活」；②走() 对 For/Try/With 先整棵 walk 再走子句，同一处数两遍（实测重复 310）；
# ③「活」＝一切非常量厂调用，os.path.join／str.replace／isinstance 这类纯计算全算成真副作用。
# 现在统一一句：尺二量的是「import 这一刻真会发生的副作用」，不是「文件里出现过什么调用」。
#   · 位置：只看 import 时执行得到的路径（def/class/lambda 不下钻，__main__ 守卫整块跳过）；
#   · 粒度：只有真副作用动词（开文件/写盘/连库/起进程/网络/打印/退出）判红，
#     纯计算与函数体里的 print/exit 另报一行、不判红；
#   · 考卷（测试_*）与驱动件压根不按零件量（名单在 路径.py，这里只读）。


def _调用名(调):
    f = 调.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ""


# 真副作用动词：命中这些才算「import 时干活」。名单只收「会碰盘/碰库/起进程/走网/出声/退码」的，
# 宁可少收（少收只是多报纯计算，不会把真副作用放过去）。
副作用动词 = {
    "open", "read", "write", "writelines", "readlines", "flush", "close",
    "mkdir", "makedirs", "remove", "unlink", "rename", "replace", "rmtree",
    "mkdtemp", "mkstemp", "chmod", "copy", "copy2", "copytree", "move", "link", "symlink",
    "connect", "execute", "executemany", "commit", "rollback", "executescript",
    "urlopen", "urlretrieve", "system", "Popen", "run", "call", "check_call",
    "check_output", "getoutput", "spawn", "kill", "terminate", "send", "sendall", "recv",
    "print", "exit",
}


def _是入口守卫(测):
    return (isinstance(测, ast.Compare) and _点(测.left, "__name__")
            and any(isinstance(c, ast.Constant) and c.value == "__main__"
                    for c in 测.comparators))


def _入口调用(树_):
    """import 时真会执行到的 Call：单遍下钻，遇 def/class/lambda 与 __main__ 守卫就停。"""
    出 = []

    def 走(n):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            return
        if isinstance(n, ast.If) and _是入口守卫(n.test):
            return
        if isinstance(n, ast.Call):
            出.append(n)
        for 子 in ast.iter_child_nodes(n):
            走(子)

    走(树_)
    return 出


def _函数体调用(树_):
    """函数体里的 Call（import 时不执行，只用来报「打印归入口」那行提醒）。"""
    出 = []
    for n in ast.walk(树_):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            出 += [x for x in ast.walk(n) if isinstance(x, ast.Call)]
    return 出


def _本地副作用函数(树_):
    """同文件里「被模块级调到、且函数体里有真副作用」的本地函数名（一层层传递算到位）。

    为什么要有它：模块级写 `记一句(...)`，副作用藏在那个函数里，单看调用名看不出来；
    不认这一步就会把这种真活儿报成纯计算。
    """
    函数 = {n.name: n for n in ast.walk(树_)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    有 = {名 for 名, n in 函数.items()
         if any(_调用名(x) in 副作用动词 for x in ast.walk(n) if isinstance(x, ast.Call))}
    变 = True
    while 变:
        变 = False
        for 名, n in 函数.items():
            if 名 in 有:
                continue
            if any(_调用名(x) in 有 for x in ast.walk(n) if isinstance(x, ast.Call)):
                有.add(名)
                变 = True
    return 有


def 出口数(树_, 名):
    """sys.名 的用法数。

    stderr 照旧整棵数（报丧那几处除外）：那是开关，不看位置。
    exit 只数 import 时执行得到的（函数体、__main__ 守卫里的不算——那是入口的嘴，
    2026-11-24 改口径前它们被误算成「import 时干活」）。
    """
    if 名 == "stderr":
        报丧 = _except里(树_)
        n = 0
        for x in ast.walk(树_):
            if id(x) in 报丧:
                continue
            if _属(x, "sys", 名):
                n += 1
            elif _点(x, 名) and _从sys导入(树_, 名):
                n += 1
        return n
    n = 0
    for 调 in _入口调用(树_):
        if _属(调.func, "sys", 名):
            n += 1
        elif _点(调.func, 名) and _从sys导入(树_, 名):
            n += 1
    return n


def print数(树_):
    """只数 import 时会执行的 print（函数体里的另报提醒，不判红）。"""
    return sum(1 for 调 in _入口调用(树_) if _点(调.func, "print"))


def import时干活(树_):
    """回（真副作用行号们, 纯计算处数, 函数体里 print/exit 提醒数）。

    单遍：每处 Call 只经过一次（旧版对 For/Try/With 重复计，2026-11-24 修）。
    """
    本地 = _本地副作用函数(树_)
    真 = []
    纯 = 0
    for 调 in _入口调用(树_):
        名 = _调用名(调)
        if 名 in 副作用动词 or (名 in 本地 and isinstance(调.func, ast.Name)):
            真.append(getattr(调, "lineno", 0))
        else:
            纯 += 1
    提醒 = sum(1 for 调 in _函数体调用(树_) if _调用名(调) in ("print", "exit"))
    return 真, 纯, 提醒


总stderr = 总exit = 总print = 总活 = 纯算处 = 提醒处 = 0
细 = []
提醒细 = []
# 2026-11-24：量具不再只认 测试_进门.py 一件，改成整族 测试_*（八件自测 + 进门闸那件）。
# 它们是「import 就整套跑」的考卷，不是供 main 调的零件：按量具单列、不按册规矩量、也不判绿；
# 但数照报，不拿「整件排除」顶业务件（WB 指过那是洞）。来由：work\尺二债摸底-20261124.md。
量具前缀 = "测试_"
量具件们 = []
量具账 = [0, 0, 0, 0]      # stderr / exit / print / 真副作用
驱动名们 = []
for f in 册件():
    if f in 驱动件:
        驱动名们.append(f)
        continue
    t = 树(f)
    真, 纯, 提醒 = import时干活(t)
    a, b, c = 出口数(t, "stderr"), 出口数(t, "exit"), print数(t)
    if f.startswith(量具前缀):
        量具件们.append(f)
        for i, v in enumerate((a, b, c, len(真))):
            量具账[i] += v
        continue
    纯算处 += 纯
    提醒处 += 提醒
    总stderr += a
    总exit += b
    总print += c
    总活 += len(真)
    if 提醒:
        提醒细.append("%s(%d)" % (f, 提醒))
    if a or b or c or 真:
        细.append("%s(stderr %d/exit %d/print %d/真副作用 %d @%s)"
                  % (f, a, b, c, len(真), ",".join(str(x) for x in 真[:5])))
数["册 stderr"] = 总stderr
数["册 exit"] = 总exit
数["册 print"] = 总print
数["册 import 时真副作用"] = 总活
数["模块级纯计算（不计）"] = 纯算处
数["函数体内 print/exit（提醒，不判）"] = 提醒处
数["量具件（%s*，不判绿）" % 量具前缀] = (
    "%d 件 stderr %d/exit %d/print %d/真副作用 %d"
    % (len(量具件们), 量具账[0], 量具账[1], 量具账[2], 量具账[3]))
if 总stderr:
    坏.append("尺二：册里 sys.stderr %d 处：%s" % (总stderr, "；".join(细[:4])))
if 总exit:
    坏.append("尺二：册里 sys.exit %d 处：%s" % (总exit, "；".join(细[:4])))
if 总print:
    坏.append("尺二：册里 print %d 处：%s" % (总print, "；".join(细[:4])))
if 总活:
    坏.append("尺二：册里 import 时真副作用 %d 处（开文件/连库/起进程这类）：%s"
              % (总活, "；".join(细[:4])))
# 纯计算与函数体里的打印都不判红（2026-11-24 口径）：前者不碰盘，后者 import 时根本不执行。
if 纯算处:
    说明.append("尺二：模块级纯计算 %d 处（不算副作用，不判红）" % 纯算处)
if 提醒处:
    说明.append("尺二：函数体里 print/exit %d 处（%s，import 时不执行，不判红）"
                % (提醒处, "、".join(提醒细[:5])))

# ── 尺三：路径只认登记表 ──────────────────────────────────────────────
自拼 = []
for f in 册件():
    for i, 行 in enumerate(读(os.path.join(册, f)).splitlines(), 1):
        s = 行.strip()
        if s.startswith("#"):
            continue
        if re.search(r"(os\.path\.join|Path)\(", s) and re.search(r'["\']\.\.|\.dsh-switchman', s):
            自拼.append("册\\%s:%d" % (f, i))
数["册自拼"] = len(自拼)
if 自拼:
    坏.append("尺三：册里自拼路径 %d 处：%s" % (len(自拼), "、".join(自拼[:6])))

插 = []
读不了 = []   # 2026-11-24：解析不了的文件不再静默 continue，攒着在结论里点名
分类 = {"入口自举": [], "走登记表": [], "自拼字面量": []}
for dp, dn, fn in os.walk(v3):
    # 2026-11-16 木木定：工具柜这一层也进尺三的账（柜里的工具不许自己插 sys.path，环境由 壳.py 给）；
    # 尺一那边（野钟）仍旧不算工具柜——它不进运行链。
    dn[:] = [d for d in dn if d not in ("旧", "backups", "__pycache__", ".git", "量具")]
    for f in fn:
        if not f.endswith(".py"):
            continue
        p2 = os.path.join(dp, f)
        rel = os.path.relpath(p2, v3)
        src = 读(p2)
        try:
            t = ast.parse(src)
        except SyntaxError as e:
            # 2026-11-24：以前这里无声 continue，等于「读不懂就当他没问题」——BOM 文件
            # 就是这样从尺三眼下溜过去的。改吃 BOM 之后还报 SyntaxError 的，是真坏件：
            # 不判红（行为不变），但结论文里必须点名，谁都能看见这几份没被量到。
            读不了.append("%s（第 %s 行：%s）" % (rel, e.lineno, e.msg))
            continue
        for x in ast.walk(t):
            if not (isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)
                    and x.func.attr == "insert"
                    and _属(x.func.value, "sys", "path")):
                continue
            行 = src.splitlines()[x.lineno - 1] if x.lineno <= len(src.splitlines()) else ""
            # insert(0, 路径)：路径在最后一个实参上
            实参 = ast.get_source_segment(src, x.args[-1]) if x.args else ""
            源 = 实参 or ""
            if 源.isidentifier():
                # 路径藏在变量里（HERE = Path(__file__)…／_线上 = 共用.调("线上")）：
                # 把那个变量的赋值行也算进来，不然一眼看成「字面量」。
                源 += "\n" + "\n".join(
                    行 for 行 in src.splitlines()
                    if re.match(r"^\s*%s\s*=" % re.escape(源), 行))
            if "共用.调(" in 源:
                k = "走登记表"
            elif "__file__" in 源:
                k = "入口自举"
            else:
                k = "自拼字面量"
            分类[k].append("%s:%d" % (rel, x.lineno))
            插.append((rel, x.lineno, k, 行.strip()[:90]))
数["现役 insert 处"] = len(插)
数["读不了的文件"] = len(读不了)
if 读不了:
    说明.append("尺三：%d 个文件读不了（解析失败，没被量到，不是没问题）：%s"
               % (len(读不了), "、".join(读不了[:5])))
数["自拼字面量"] = len(分类["自拼字面量"])
数["入口自举"] = len(分类["入口自举"])
数["走登记表"] = len(分类["走登记表"])
# 木木 2026-11-14 01:01：「把入口留下吧」——入口只许这两处，别的必须 0。
入口件 = {"run\\main\\main.py", "db-build.py"}
全部处 = [(k, x) for k, v in 分类.items() for x in v]
入口处 = [(k, x) for k, x in 全部处 if x.split(":")[0] in 入口件]
非入口处 = [(k, x) for k, x in 全部处 if x.split(":")[0] not in 入口件]
数["入口 insert（允许 2）"] = len(入口处)
数["入口以外 insert（要 0）"] = len(非入口处)
if len(入口处) > 2:
    坏.append("尺三：入口 insert %d 处（木木 01:01 只许 2 处：main.py／db-build.py）"
              % len(入口处))
if 非入口处:
    坏.append("尺三：入口以外仍改 sys.path 的 %d 处（要 0）：%s"
              % (len(非入口处), "、".join("%s" % x for _, x in 非入口处)))
if 入口处:
    说明.append("尺三：入口 insert %d 处（%s，木木 01:01 放行）"
                % (len(入口处), "、".join(x for _, x in 入口处)))

# ── 尺四：一个口进 ──────────────────────────────────────────────────
字面 = []
for f in sorted(os.listdir(宿主)):
    if not f.endswith(".js"):
        continue
    for i2, 行 in enumerate(读(os.path.join(宿主, f)).splitlines(), 1):
        s = 行.strip()
        if s.startswith("//") or s.startswith("*"):
            continue
        if '".dsh-switchman"' in s or "'.dsh-switchman'" in s:
            字面.append((f, i2, s))
数["宿主 F′"] = len(字面)
if len(字面) != 1:
    坏.append("尺四：宿主 F′ 有 %d 行（要 1 行）：%s"
              % (len(字面), "；".join("%s:%d" % (a, b) for a, b, _ in 字面[:4])))
else:
    f, i2, s = 字面[0]
    if "SW_DIR" not in s:
        坏.append("尺四：唯一那行 F′ 不是 SW_DIR：%s:%d" % (f, i2))

mainpy = 读(os.path.join(run, "main", "main.py"))
mt = ast.parse(mainpy)


def _函数(树_, 名):
    for n in 树_.body:
        if isinstance(n, ast.FunctionDef) and n.name == 名:
            return n
    return None


主f, 认f, 办f = _函数(mt, "主"), _函数(mt, "认"), _函数(mt, "办")


def _直连(体):
    """子命令[名][0](...) 这种按名字下标直调。"""
    if 体 is None:
        return []
    return [x.lineno for x in ast.walk(体)
            if isinstance(x, ast.Call) and isinstance(x.func, ast.Subscript)
            and isinstance(x.func.value, ast.Subscript)]


直连 = _直连(主f)
碰表 = [n.lineno for n in ast.walk(主f)
        if isinstance(n, ast.Name) and n.id == "子命令"] if 主f else []
主调过 = {x.func.id for x in ast.walk(主f)
          if isinstance(x, ast.Call) and isinstance(x.func, ast.Name)} if 主f else set()
认有工具口 = bool(认f) and any(
    isinstance(x, ast.Return) and isinstance(x.value, ast.Tuple) and x.value.elts
    and isinstance(x.value.elts[0], ast.Constant) and x.value.elts[0].value == "工具"
    for x in ast.walk(认f))
办有工具 = bool(办f) and any(
    isinstance(x, ast.Compare)
    and any(isinstance(c, ast.Constant) and c.value == "工具"
            for c in x.comparators)
    for x in ast.walk(办f))
闸行 = []
for x in ast.walk(mt):
    if (isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)
            and x.func.attr == "调"):
        a = x.args
        if a and isinstance(a[0], ast.Constant) and a[0].value == "进门":
            闸行.append(x.lineno)
数["主里直连"] = len(直连)
数["主里碰子命令表"] = len(碰表)
数["主交出认办"] = int({"认", "办"} <= 主调过)
数["认有工具口"] = int(认有工具口)
数["办有工具分支"] = int(办有工具)
数["进门闸"] = len(闸行)
if 直连:
    坏.append("尺四：主() 仍按名字下标直连子命令 %d 处（第 %s 行；要 0 处）"
              % (len(直连), "、".join(str(x) for x in 直连)))
if 碰表:
    坏.append("尺四：主() 还在自己拿子命令表派活 %d 处（第 %s 行；要 0——调度权在 认/办）"
              % (len(碰表), "、".join(str(x) for x in 碰表)))
if not {"认", "办"} <= 主调过:
    坏.append("尺四：主() 没把整句交给 认()／办()（它调过：%s）" % "、".join(sorted(主调过)))
if not 认有工具口:
    坏.append("尺四：认() 里没有工具口那条（闸认了工具名才交给办）")
if not 办有工具:
    坏.append("尺四：办() 里没有「工具」分支（执行点不唯一）")

镜像 = []
for f in sorted(os.listdir(宿主)):
    if not f.endswith(".js"):
        continue
    for i2, 行 in enumerate(读(os.path.join(宿主, f)).splitlines(), 1):
        if 行.strip().startswith("//"):
            continue
        if re.search(r'(join|swPath)\([^)]*"记忆"[^)]*"轴"', 行) or \
           re.search(r'(join|swPath)\([^)]*"轴"[^)]*"记忆"', 行):
            镜像.append("%s:%d" % (f, i2))
数["读镜像轴"] = len(镜像)
if 镜像:
    坏.append("尺四：宿主还在读镜像轴 %d 处：%s" % (len(镜像), "、".join(镜像[:5])))

# ── 结论 ─────────────────────────────────────────────────────────────
# 2026-11-24：把「真读到过几件 BOM 文件」印出来——吃了 BOM 得有证据，不然下次又靠猜。
数["BOM 文件（utf-8-sig 读入）"] = len(bom件)
print("归并版四把（真判）——" + ("过" if not 坏 else "不过（%d 处）" % len(坏)))
for k in ("清单报数", "清单名字数", "清单重名", "待搬", "抽屉函数", "钟",
          "册 stderr", "册 exit", "册 print",
          "册 import 时真副作用", "模块级纯计算（不计）",
          "函数体内 print/exit（提醒，不判）", "量具件（测试_*，不判绿）",
          "册自拼", "现役 insert 处", "读不了的文件", "BOM 文件（utf-8-sig 读入）",
          "自拼字面量", "入口自举", "走登记表", "宿主 F′",
          "主里直连", "主里碰子命令表", "主交出认办", "认有工具口", "办有工具分支",
          "进门闸", "读镜像轴"):
    print("  %s：%s" % (k, 数.get(k)))
if 驱动名们:
    print("  驱动件 %d 件，不按零件量：%s" % (len(驱动名们), "、".join(驱动名们)))
for x in 坏:
    print("  ✗ " + x)
for x in 说明:
    print("  · " + x)
if 坏:
    sys.exit(1)
print("四把全绿：名字 %s 个、一个不重 / 册只 return / 册自拼 0·insert 0 / 一个口进"
      % 数.get("清单报数"))
