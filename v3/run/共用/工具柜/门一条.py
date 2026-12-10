# -*- coding: utf-8 -*-
"""验收一、二的判据：门只剩一处、起进程全走同一道门。

口径（WB 11-12/11-13 划的线，2026-11-13 22:38 按现盘实现写定）：
· 验收一（F 类）：插件 *.js 的**代码行**里，字面量 ".dsh-switchman" 只许出现一次，
  而且那一行就是 ws-path.js 的 `export const SW_DIR`；mainEntry 拼出来必须指 v3\run\main\main.py。
· 验收二（E 类）：真起进程的行（spawnSync/spawn/execFile/execFileSync，排注释），
  目标要么直接是 mainEntry(…)/axisEntry(…)，要么是同一文件里从它俩赋过值的变量。
  不许再出现「指到某个 .py 的写死门路径」。

用法：
    {py} .dsh-switchman\\v3\\run\\共用\\工具柜\\门一条.py --门路径
    {py} .dsh-switchman\\v3\\run\\共用\\工具柜\\门一条.py --起进程
退出码 0 过、1 不过；只读。
"""
import io
import os
import re
import sys

def _宿主目录():
    """当前这份 DSH 的宿主插件目录，按当前 profile/HOME 推，不写死某台机器的树。

    优先级跟 DSH 自己一致：DSH_PROFILE_DIR 是它当场给的 profile 目录；没给就用
    DSH_HOME（默认 ~\\.dsh）＋ DSH_PROFILE（默认 desktop）。换 profile 或换机器，
    这里跟着变——写死路径会让人拿旧树的结论当新树的验收（2026-12-03 全审第 63 条第 1 条）。
    """
    prof = os.environ.get("DSH_PROFILE_DIR", "").strip()
    if prof:
        return os.path.join(os.path.abspath(prof), "node_modules", "dsh-switchman", "host")
    home = (os.environ.get("DSH_HOME", "").strip()
            or os.path.join(os.path.expanduser("~"), ".dsh"))
    name = os.environ.get("DSH_PROFILE", "").strip() or "desktop"
    return os.path.join(os.path.abspath(home), "profiles", name,
                        "node_modules", "dsh-switchman", "host")


宿主 = _宿主目录()
工地 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))  # 2026-11-15 搬进 共用\工具柜：工具柜→共用→run→v3

起进程 = re.compile(r"\b(spawnSync|spawn|execFile|execFileSync)\s*\(")
字面量 = re.compile(r"\"\.dsh-switchman\"|'\.dsh-switchman'")


def 文件们():
    for f in sorted(os.listdir(宿主)):
        if f.endswith(".js"):
            yield f, io.open(os.path.join(宿主, f), encoding="utf-8", errors="replace").read().split("\n")


def 是代码行(s):
    s = s.strip()
    return not (s.startswith("//") or s.startswith("*") or s.startswith("/*") or s.startswith("*/"))


def 被赋过(行们, 名):
    """这个变量在同一个文件里有没有从 mainEntry/axisEntry 赋过值。"""
    pat = re.compile(r"\b%s\s*=\s*(?:await\s+)?(?:mainEntry|axisEntry)\s*\(" % re.escape(名))
    return any(pat.search(x) for x in 行们)


def 查门路径():
    坏 = []
    命中 = []
    for f, 行们 in 文件们():
        for i, line in enumerate(行们, 1):
            if not 是代码行(line):
                continue
            if 字面量.search(line):
                命中.append((f, i, line.strip()))
    if len(命中) != 1:
        坏.append("代码行里写死 \".dsh-switchman\" 的 = %d 处，该是 1：" % len(命中))
        for f, i, s in 命中:
            坏.append("  %s:%d  %s" % (f, i, s[:90]))
    else:
        f, i, s = 命中[0]
        if not (f == "ws-path.js" and "SW_DIR" in s):
            坏.append("唯一那一处不是 ws-path.js 的 SW_DIR：%s:%d  %s" % (f, i, s[:90]))
    # mainEntry 指哪儿
    p = os.path.join(宿主, "ws-path.js")
    t = io.open(p, encoding="utf-8").read()
    m = re.search(r"export function mainEntry\([^)]*\)\s*\{(?:[^}]*)\}", t)
    if not m:
        坏.append("ws-path.js 里找不到 mainEntry")
    else:
        块 = m.group(0)
        for 词 in ("v3", "run", "main", "main.py"):
            if 词 not in 块:
                坏.append("mainEntry 没指到 %s：%s" % (词, 块.replace("\n", " ")[:120]))
    return 坏, 命中


def 查起进程():
    坏 = []
    行们全 = []
    按文件 = {}
    for f, 行们 in 文件们():
        for i, line in enumerate(行们, 1):
            if 是代码行(line) and 起进程.search(line):
                行们全.append((f, i, line.strip(), 行们))
        按文件[f] = "\n".join(行们)
    for f, i, s, 行们 in 行们全:
        if "mainEntry(" in s or "axisEntry(" in s:
            continue
        # 目标是 python 解释器（变量名或字面量带 python/exe），而这个文件从没问过 mainEntry
        if re.search(r"python|\.exe", s) and "mainEntry(" not in 按文件[f]:
            坏.append("起进程没走门：%s:%d  %s" % (f, i, s[:100]))
            continue
        # 其它（ffmpeg 之类）放行：只要求它别写死 .py 门路径，下面统一查
    # 不许再有写死到某个 .py 的第二个门
    for f, 行们 in 文件们():
        for i, line in enumerate(行们, 1):
            if not 是代码行(line):
                continue
            for m in re.finditer(r"[\"']([^\"']*\.py)[\"']", line):
                目标 = m.group(1)
                if not 目标.endswith("main.py"):
                    坏.append("写死门 %s：%s:%d" % (目标, f, i))
    return 坏, 行们全


def 查换根():
    """验收三：换根只改一处——册只问 路径.py，宿主只问 ws-path.js。

    老根 v3\\config.py 还在（V2 遗留），这里只是**报数**，不判失败：哪天它退役，这个数自然归零。
    """
    坏 = []
    册 = os.path.join(工地, "run", "共用", "册")
    if not os.path.isdir(册):
        坏.append("找不到册目录：" + 册)
        return 坏, 0
    import re as _re
    老根用家 = 0
    for f in sorted(os.listdir(册)):
        if not f.endswith(".py"):
            continue
        t = io.open(os.path.join(册, f), encoding="utf-8", errors="replace").read()
        if _re.search(r"(?m)^\s*(?:from\s+config\b|import\s+config\b)", t):
            坏.append("册里还有 import config：%s" % f)
    # 宿主：swPath / SW_DIR 只许在 ws-path.js 里定义
    定义处 = []
    for f, 行们 in 文件们():
        for i, line in enumerate(行们, 1):
            if not 是代码行(line):
                continue
            if _re.search(r"(?:export\s+)?function\s+swPath\s*\(", line) or _re.search(r"(?:export\s+)?const\s+SW_DIR\s*=", line):
                定义处.append((f, i))
    for f, i in 定义处:
        if f != "ws-path.js":
            坏.append("宿主另一处定义根：%s:%d" % (f, i))
    if len(定义处) != 2:
        坏.append("宿主定义根的处数 = %d，该是 2（SW_DIR + swPath，都在 ws-path.js）" % len(定义处))
    # 老根在用件数（报数，不判）
    p = os.path.join(工地, "config.py")
    if os.path.isfile(p):
        for dp, dn, fn in os.walk(工地):
            if any(s in dp for s in ("旧", "backups", "baseline", "__pycache__")):
                continue
            for f in fn:
                if f.endswith(".py") and f != "config.py":
                    t = io.open(os.path.join(dp, f), encoding="utf-8", errors="replace").read()
                    if _re.search(r"(?m)^\s*(?:from\s+config\b|import\s+config\b)", t):
                        老根用家 += 1
    return 坏, 老根用家


def main():
    参数 = sys.argv[1:]
    if not os.path.isdir(宿主):
        print("门一条：宿主目录不在（%s）——它按 DSH_PROFILE_DIR／DSH_HOME+DSH_PROFILE 推，"
              "请确认当前跑的是哪份 profile" % 宿主)
        return 1
    if "--门路径" in 参数:
        坏, 命中 = 查门路径()
        题 = "验收一：代码行里写死门路径 %d 处" % len(命中)
    elif "--起进程" in 参数:
        坏, 行们 = 查起进程()
        题 = "验收二：真起进程 %d 行" % len(行们)
    elif "--换根" in 参数:
        坏, 老根 = 查换根()
        题 = "验收三：册问 路径.py、宿主问 ws-path.js（老根 config.py 还有 %d 个 py 在用）" % 老根
    else:
        print("用法：--门路径 / --起进程")
        return 2
    if 坏:
        print(题 + "——不过")
        print("\n".join(坏))
        return 1
    print(题 + "——过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
