# coding: utf-8
"""全量回归一次跑完：目录即钩子。

不再手写清单——扫这三处（递归），文件名匹配 `测试*.py` 的自动入列：

  .dsh-switchman\\v3\\run
  .dsh-switchman\\run
  .dsh-switchman\\tools

排除：`__pycache__`、路径里带「旧」的目录、以「归档-」开头的目录。
两张例外名单（太慢 / 已知红）写在下面，里面的文件照跑、但不计入成败，输出里单独一段「例外观」。
扫完先做一次自检：盘上有、发现列表里没有、也不在例外名单里的，直接判红并列出路径。

跑法口径：PYTHONPATH 同时给 v3\\run 和 v3（模块测试认前者，抽屉那类认后者），
输出一律 UTF-8（不设的话子进程按 cp936 打，回读全是乱码，连「合计」都匹配不上）。
"""
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")

PY = sys.executable
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# ── 发现范围与判据 ──────────────────────────────────────────────
扫描根 = [
    r".dsh-switchman\v3\run",
    r".dsh-switchman\run",
    r".dsh-switchman\tools",
    # 2026-12-02：memory 下也长出测试了（开局提原料那份，37 项）。不加这一条它就等于
    # 「写了没人跑」——目录即钩子，落在这三处之外的测试一律扫不到，正是漏登记的老毛病。
    r".dsh-switchman\memory",
]
名字式 = re.compile(r"^测试.*\.py$")      # 「测试.py」也落在这条里

# ── 例外名单（照跑，不计入成败）────────────────────────────────
# 「太慢」：单跑就吃掉一大截时长的，挂在这儿别让它拖住整轮；结构留着，现在没有人。
太慢 = {
    # r".dsh-switchman\run\测试_某某.py": "单跑 8 分钟，超了整轮的忍受度",
}

# 「已知红」：红是测试自己的毛病（不是业务坏了），修好之前先不占红灯位。
已知红 = {
    # 2026-12-01 15:09 摘掉「日审三件」：那条红是测试自己把空天写死成当天、读到真柜数据，
    # 已经改成 2099-01-01，现在 25 项全过。修好就从名单里拿掉，别留着当长期免检证。
    # 2026-12-03 16:29 摘掉「注册口索引」：判() 五档后测试仍按 4 项解包，已按 5 项改好并补了一条
    # 「留用名单不从零证据里漏出来」的断言，现在退 0。修好就从名单里拿掉，别留着当长期免检证。
}


def 排除原因(相对):
    """返回排除理由；不该排除就返回 None。只认目录段，不认文件名。"""
    段 = 相对.split(os.sep)
    for d in 段[:-1]:
        if d == "__pycache__":
            return "__pycache__"
        # 2026-12-02：memory 底下有 .venv（几万个文件），扫进去纯属自找麻烦；
        # 点开头的一律当工具目录跳过。
        if d.startswith(".") or d in ("venv", "site-packages", "node_modules"):
            return "工具目录：%s" % d
        if "旧" in d:
            return "路径带「旧」目录：%s" % d
        if d.startswith("归档-"):
            return "归档目录：%s" % d
    return None


def 该剪(名):
    return 名 == "__pycache__" or "旧" in 名 or 名.startswith("归档-")


def 扫盘():
    """两路各走一遍：发现路剪枝，核对路全走不剪。

    两路一比，任何「被悄悄吃掉」的文件都会露出来——这是自检闸的底。
    """
    发现 = set()
    for 根 in 扫描根:
        基 = os.path.join(ROOT, 根)
        if not os.path.isdir(基):
            continue
        for 当前, 子目录们, 文件们 in os.walk(基):
            子目录们[:] = [d for d in 子目录们 if not 该剪(d)]
            for f in 文件们:
                if 名字式.match(f):
                    发现.add(os.path.relpath(os.path.join(当前, f), ROOT))

    盘上 = set()
    for 根 in 扫描根:
        基 = os.path.join(ROOT, 根)
        if not os.path.isdir(基):
            continue
        for 当前, _子目录们, 文件们 in os.walk(基):   # 不剪枝，全走
            for f in 文件们:
                if 名字式.match(f):
                    盘上.add(os.path.relpath(os.path.join(当前, f), ROOT))

    return 发现, 盘上


def 取名(相对):
    主干 = os.path.basename(相对)[:-3]
    if 主干 == "测试":
        return os.path.basename(os.path.dirname(相对))
    if 主干.startswith("测试_") or 主干.startswith("测试-"):
        return 主干[3:]
    if 主干.startswith("测试"):
        return 主干[2:]
    return 主干


def 摆名(列表):
    """同名两个就各自带上父目录，免得「红的有」里分不清是谁。"""
    计 = {}
    for 相对 in 列表:
        计.setdefault(取名(相对), []).append(相对)
    表 = {}
    for 名, 组 in 计.items():
        for 相对 in 组:
            if len(组) > 1:
                表[相对] = "%s/%s" % (os.path.basename(os.path.dirname(相对)), 名)
            else:
                表[相对] = 名
    return 表


# 收尾行的写法各家不一样，按顺序认；一种都认不出就照实标「未统计」，不当 0 算。
# 只认「合计」会漏掉两千多项——段表打的是「共 269 项：过 269、不过 0」，写轴 603，落针 562……
收尾写法 = [
    # 合计：过 N 败 M ／ 合计：过 N，红 M ／ 合计 过 N 败 M
    ("合计", re.compile(r"合计\D{0,8}?过\s*(\d+)\D{0,8}?(?:败|红)\s*(\d+)")),
    # 共 N 项：过 N、不过 M
    ("共项", re.compile(r"共\s*\d+\s*项[：:]\s*过\s*(\d+)\s*[、,，]\s*(?:不过|红)\s*(\d+)")),
    # 共 N 项：全过 N 项（第二个数是「共」，败恒 0）
    ("全过", re.compile(r"共\s*(\d+)\s*项[：:]\s*全过\s*(\d+)")),
    # 结论：过 N 条，错 M 条
    ("结论", re.compile(r"过\s*(\d+)\s*条[，,]\s*错\s*(\d+)\s*条")),
    # 通过 N 项，失败 M 项
    ("通过", re.compile(r"通过\s*(\d+)\s*项[，,]\s*失败\s*(\d+)\s*项")),
    # 共 N 件：过 M 件（第一个数是「共」，败 = 共 - 过）
    ("共件", re.compile(r"共\s*(\d+)\s*件[：:]\s*过\s*(\d+)\s*件")),
    # 过 N／不过 M
    ("斜杠", re.compile(r"过\s*(\d+)\s*[／/]\s*不过\s*(\d+)")),
]


def 读数(文, 码):
    """返回 (过, 败, 出处)；认不出来就 (None, None, "")。"""
    for 名, 式 in 收尾写法:
        for 行 in 文.splitlines():
            m = 式.search(行)
            if not m:
                continue
            a, b = int(m.group(1)), int(m.group(2))
            if 名 == "全过":
                return a, 0, 名
            if 名 == "共件":
                return b, max(a - b, 0), 名
            return a, b, 名
    # unittest：Ran N tests ／ FAILED (failures=x, errors=y)
    m = re.search(r"Ran\s+(\d+)\s+tests?", 文)
    if m:
        共 = int(m.group(1))
        败 = None
        f = re.search(r"FAILED \(([^)]*)\)", 文)
        if f:
            败 = sum(int(x) for x in re.findall(r"(?:failures|errors)=(\d+)", f.group(1)))
        elif 码 == 0:
            败 = 0          # 退 0 才算全过；退非 0 又没写 FAILED 的，宁可不认，别硬报全过
        if 败 is not None and 败 <= 共:
            return 共 - 败, 败, "unittest"
    return None, None, ""

环 = dict(os.environ)
环["PYTHONPATH"] = os.pathsep.join([
    os.path.join(ROOT, r".dsh-switchman\v3\run"),
    os.path.join(ROOT, r".dsh-switchman\v3"),
])
环["PYTHONIOENCODING"] = "utf-8"
环["PYTHONUTF8"] = "1"

发现, 盘上 = 扫盘()

# ── 自检闸 ────────────────────────────────────────────────────
# 一：盘上有、发现里没有、也不在两张例外名单里 → 漏发现，判红。
# 二：例外名单点了盘上不存在的文件 → 名单过期，也是红（红位被一个空壳占着，等于没有）。
# 三：发现列表里有盘上已经没有的 → 不该发生，同样判红。
排除集 = {x for x in 盘上 if 排除原因(x)}
未解释 = sorted(盘上 - 发现 - 排除集 - set(太慢) - set(已知红))
名单悬空 = sorted((set(太慢) | set(已知红)) - 盘上)
发现过时 = sorted(发现 - 盘上)
自检坏 = bool(未解释 or 名单悬空 or 发现过时)

print("扫：盘上 %d 个，入列 %d 个，按规矩排除 %d 个（%s）"
      % (len(盘上), len(发现), len(排除集),
         "、".join(sorted({排除原因(x) for x in 排除集})) or "无"))
解释 = []
for 相对 in 未解释:
    解释.append("漏发现 %s（盘上有、发现里没有、也不在例外名单）" % 相对)
for 相对 in 名单悬空:
    解释.append("例外名单悬空 %s（盘上没这个文件）" % 相对)
for 相对 in 发现过时:
    解释.append("发现过时 %s（发现里有、盘上已经没有）" % 相对)
print("自检：%s" % ("通过——盘上每个测试都有着落" if not 自检坏 else "红，见下"))
for x in 解释:
    print("      " + x)

目标 = sorted(发现)
名表 = 摆名(目标)

总过 = 总败 = 0
合计过 = 0            # 其中从「合计」行认出来的那部分，单列一笔好对照旧账
未统计数 = 0
红们 = []
例外观 = []

for 相对 in 目标:
    名 = 名表[相对]
    路 = os.path.join(ROOT, 相对)
    理由 = 太慢.get(相对) or 已知红.get(相对)
    类 = "太慢" if 相对 in 太慢 else ("已知红" if 相对 in 已知红 else "")

    try:
        r = subprocess.run([PY, 路], cwd=ROOT, capture_output=True, timeout=900, env=环)
        文 = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace"))
        码 = r.returncode
    except subprocess.TimeoutExpired:
        文 = ""
        码 = None

    过, 败, 出处 = 读数(文, 码)

    if 码 is None:
        尾巴行 = "跑过 900 秒没停"
    elif 过 is None:
        尾巴行 = "未统计（一个计数都没打）"
    else:
        尾巴行 = "过 %d 败 %d" % (过, 败)

    if 类:                                  # 例外：照跑，只观不动
        例外观.append((类, 名, 相对, 码, 尾巴行, 理由, 文))
        continue

    if 过 is None:
        未统计数 += 1
    elif 出处 == "合计":
        合计过 += 过

    if 码 == 0 and (败 is None or 败 == 0):
        总过 += 过 or 0
        print("[绿] %-12s %s 退 0" % (名, 尾巴行))
    else:
        红们.append(名)
        总过 += 过 or 0
        总败 += 败 or 0
        print("[红] %-12s %s 退 %s" % (名, 尾巴行, 码 if 码 is not None else "超时"))
        for x in 文.splitlines()[-10:]:
            print("      " + x)

if 例外观:
    print("-" * 40)
    print("例外观（照跑，不计入上面成败）：")
    for 类, 名, 相对, 码, 尾巴行, 理由, 文 in 例外观:
        if 码 is None:
            退 = "超时"
        else:
            退 = "退 %d" % 码
        print("  [%s] %-12s %s  %s" % (类, 名, 退, 尾巴行))
        print("      理由：%s" % 理由)
        末 = [x for x in 文.splitlines() if x.strip()][-1:]
        if 末:
            print("      末行：%s" % 末[0].strip()[:120])

print("-" * 40)
if 自检坏:
    红们.append("自检闸")
    print("总：过 %d 败 %d；红的有 %s（含自检闸）" % (总过, 总败, "、".join(红们)))
else:
    print("总：过 %d 败 %d；红的有 %s" % (总过, 总败, "、".join(红们) if 红们 else "没有"))
print("（%d 个文件，其中「合计」行认出的 %d 项；其余按各家自己的收尾写法认——共 N 项／Ran N tests／"
      "结论：过 N 条／通过 N 项／过 N／不过 M／共 N 件）" % (len(目标), 合计过))
if 未统计数:
    print("（另有 %d 个一个计数都没打，照实记「未统计」，没当成 0 加进上面的数）" % 未统计数)
sys.exit(1 if 红们 else 0)
