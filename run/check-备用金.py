# -*- coding: utf-8 -*-
"""备用金可达性考卷（木木 2026-11-12 02:52 定；2026-11-13 10:17 改判据方向）。

备份 = 备用金：只在「要退回去」那一刻打开。其余一切——检索、判定、盘点、
校验、比对——只看正本。

判据方向（木木 2026-11-13 10:16 当场纠正，我原来的方向是反的）：

  写侧不管。往备份里放东西是规矩本身要的；写新版本（今天是第一版，后边
  V1、V2、V3）随便。唯一红线是**覆盖**，而覆盖要靠运行时判，这张静态考卷
  不假装抓得住——它只把写侧列出来给人看，不退 1。

  读侧要管。任何路径指向 E 盘那部备用金、又出现在读语境（glob / rglob /
  read_text / read_bytes / open 读模式 / 当比对基准）的，就是「拿退路当
  尺子」——备份里存的是过去的样子，拿过去量现在，永远对不上。这种退 1。

  认路径不认词。2026-11-13 之前只认「二夏-轴底」和 ERXIA_MASTER 两个词，
  换个写法（BK / E / backups）就看不见——当天归档的六个 _wb_ 取证件全是
  用 BK.glob 读备份，考卷一个都没报。现在改成认「大肥鱼之家 + backups」
  这个组合，以及单写盘根（拼接备份路径的源头）。

已知盲区（写在这儿，不装作能抓）：
  一、两个常量分开拼（一个 "E:\\1home"、一个 "backups" 再 join），
      只能抓到单写盘根那一半。
  二、路径从配置文件/环境变量里读进来的，静态看不见。
  三、覆盖发生在运行时，本考卷不判。

白名单（写死在 白名单() 里，改白名单本身就是一次要点头的改动）：
  2026-11-14 10:49 归零。原来那三条（run/回档.py、run/保底.py、run/check-备用金.py）
  已整批下架进 `run-已下架-20261114`，活区一件不剩。所以白名单不再留任何活区例外——
  活区一个越界都不许有。退役区整块分流去「退役登记」，见下。

退役区（2026-11-14 10:49 定，71 号）：
  `run-已下架-20261114` 不求退 0 的假绿，也不眼不见为净——它里面的每一处照样
  **逐处列出**，每处对着一张退役登记交代它为什么不再被调用。三条硬保证：
    一、活区扫描逻辑一行没动：活区有越界，照旧退 1，一处都不放过。
    二、退役目录里出现登记外的 .py 命中 → 退 1（没交代过的不放行）。
    三、登记件的同名文件出现在活区 → 退 1（被人偷偷搬回来，等于活件）。
  「查不到引用才算退役」这句，静态考卷自己不查调用图；依据由
  `work\\查引用-71-20261114.py` 复核（扫活区 366 个可执行/配置件，零引用），
  结论抄进下面 退役登记 的每一行。

用法：
  python run/check-备用金.py        只读扫全仓，干净退 0，越界退 1
  python run/check-备用金.py --试   量具自测（临时目录，不写工程盘）

# DECISION: 备份不参与判定，可达性由考卷焊死 | when: 2026-11-12 | cause: 门立好了又在旁边拆墙
# DECISION: 尺子只管读侧，写侧只列不拦 | when: 2026-11-13 | cause: 木木 10:16 指出写侧随便写、不覆盖就行
"""

import ast
import os
import pathlib
import sys
import tempfile

SW = pathlib.Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    "__pycache__", ".git", "backups", ".venv", "voice", "pylibs",
    "node_modules", "clone", "clone_song", "origin", "origin-staging",
    "secrets", "logs", "_temp", "pnpm-store", "indextts2-studio", "rvc",
    "miku_fix", "uv-cache", "uv-python", "archive", "备件",
}

# 退役区：整块不参与退 1，但要逐处交代（见 退役登记）。
# 故意**不**放进 SKIP_DIRS——放进去就看不见了，那是把判据放宽，不是排除。
退役目录 = "run-已下架-20261114"

# 退役登记：路径 → 它为什么不再被调用。每条都要能复核（谁引用它 / 谁判它下架）。
# 只认这个目录下的相对路径；同名文件出现在活区，等于它被搬回来了，退 1。
退役登记 = {
    # 2026-11-15 06:52–06:59 木木当场把三件叫回活区，退役登记随之清空：
    #   保底.py   —— 每天过完把当天原文放进备用金（第 ⑨ 项进门自检调它）；
    #   回档.py   —— 仍在活区，但已禁止拿备用金当底（黑名单 11-01～11-14）；
    #   本考卷     —— 搬回 run\，当「谁都不许惦记备用金」的看门狗。
    # 三件都在活区跑着，就不再是退役件；退役区里那三份只是旧副本。
}
退件名 = {os.path.basename(k) for k in 退役登记}

读语境 = {
    "glob", "rglob", "iterdir", "read_text", "read_bytes", "readlines", "readline",
    "read", "listdir", "walk", "scan", "exists", "is_file", "is_dir", "stat",
    "load", "loads", "read_csv", "read_json", "read_table", "read_excel",
}
写语境 = {
    "copy", "copy2", "copyfile", "copytree", "write_text", "write_bytes",
    "mkdir", "makedirs", "rename", "replace", "move", "dump", "dumpz",
    "save", "savez", "savez_compressed", "rmtree", "unlink",
}


def 白名单():
    """活区里的例外。2026-11-15 06:59 木木把三件叫回活区，例外跟着重开。

    只有这三条，每条都要说得出理由；别的件读备用金，一律退 1。
    """
    return {
        # 它就是往备用金里放东西的那一个：放之前必须看柜子里有没有这一天。
        "run/保底.py",
        # 考卷自己：量具里写着备用金路径当样本，扫到自己不算越界。
        "run/check-备用金.py",
        # 只剩夹具那一处 stat 真底、证明「真的 E 盘没被碰过」；读侧那半边已锁死（黑名单）。
        # 2026-11-16 00:53 木木放行：回档迁进 V3 之后真身只剩 v3\回档.py，run 那份已删，
        # 白名单跟着改认 V3——不是放宽，是把名字对准还活着的那一份。
        "v3/回档.py",
    }


def 是备份根(串):
    """这条常量是不是指向 E 盘那部备用金。认路径不认词，返回标识或空串。"""
    s = 串.replace("/", "\\")
    low = s.lower()
    if "二夏-轴底" in s or "erxia_master" in low:
        return "轴底"
    if "大肥鱼之家" in s and "backups" in low:
        return "E盘备份根"
    if s.rstrip("\\") in ("E:\\1home", "e:\\1home"):
        return "盘根·拼接源头"
    return ""


def _调名(点):
    if isinstance(点, ast.Attribute):
        return 点.attr
    if isinstance(点, ast.Name):
        return 点.id
    return ""


def _标父(树):
    for 父 in ast.walk(树):
        for 子 in ast.iter_child_nodes(父):
            子._父 = 父


def _写模式(调用):
    """open(...) 是不是写模式（w/a/x）。"""
    模式 = ""
    if len(调用.args) > 1 and isinstance(调用.args[1], ast.Constant):
        模式 = str(调用.args[1].value or "")
    for kw in 调用.keywords:
        if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
            模式 = str(kw.value.value or "")
    return any(c in 模式 for c in "wax")


def _指向备份(节点, 表):
    """这个表达式静态看是不是落在那部备用金上（含已知变量名）。"""
    if 节点 is None:
        return False
    for 子 in ast.walk(节点):
        if isinstance(子, ast.Constant) and isinstance(子.value, str) and 是备份根(子.value):
            return True
        if isinstance(子, ast.Name) and 子.id in 表:
            return True
    return False


def _变量表(树):
    """把「这个变量指着备用金」这件事迭代到不动点，最多三轮。

    只靠常量单点判断会漏掉最常见的写法：BK = Path(r"E:\\...\\backups") 然后
    BK.glob(...)；也会把文档字符串里提一句备份路径误判成越界。表建起来，
    判断落在「谁在用这个方法」上。
    """
    表 = set()
    for _ in range(3):
        变了 = False
        for 点 in ast.walk(树):
            if isinstance(点, ast.Assign):
                目标们 = [t for t in 点.targets if isinstance(t, ast.Name)]
                值 = 点.value
            elif isinstance(点, ast.AnnAssign) and isinstance(点.target, ast.Name):
                目标们, 值 = [点.target], 点.value
            else:
                continue
            if 值 is None or not _指向备份(值, 表):
                continue
            for t in 目标们:
                if t.id not in 表:
                    表.add(t.id)
                    变了 = True
        if not 变了:
            break
    return 表


def _用法(点):
    """往上走八层，看第一次撞见的调用名叫什么 → 读侧 / 写侧 / 待判。"""
    上 = getattr(点, "_父", None)
    跳 = 0
    while 上 is not None and 跳 < 8:
        if isinstance(上, ast.Call):
            名 = _调名(上.func)
            if 名 == "open":
                模式 = ""
                if len(上.args) > 1 and isinstance(上.args[1], ast.Constant):
                    模式 = str(上.args[1].value or "")
                for kw in 上.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                        模式 = str(kw.value.value or "")
                return "写侧" if any(c in 模式 for c in "wax") else "读侧"
            if 名 in 读语境:
                return "读侧"
            if 名 in 写语境:
                return "写侧"
        上 = getattr(上, "_父", None)
        跳 += 1
    return "待判"


def 扫文件(路径):
    """→ (读侧命中, 写侧命中)。读侧才退 1；写侧只列。

    utf-8-sig 吃掉历史脚本开头那个 BOM（首版 133 处假红全是 U+FEFF）。
    解析不了 / 文件过大 → 退化成全文文本扫，按「说不清用途」记读侧红：
    宁可粗一点，也不许靠写坏语法绕过。
    """
    try:
        文 = 路径.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as e:
        return [(0, "读不了", str(e)[:60])], []
    if len(文) > 1024 * 1024 or _解析不了(文):
        标 = 是备份根(文)
        return ([(0, "文本兜底·" + 标, 标)] if 标 else []), []
    try:
        树 = ast.parse(文)
    except (SyntaxError, ValueError):
        return [], []
    _标父(树)
    表 = _变量表(树)
    红, 白 = [], []
    见过 = set()
    for 点 in ast.walk(树):
        if not isinstance(点, ast.Constant) or not isinstance(点.value, str):
            continue
        标 = 是备份根(点.value)
        if not 标:
            continue
        行 = getattr(点, "lineno", 0)
        样 = 点.value.replace("\n", " ")[:40]
        用 = _用法(点)
        if 用 == "写侧":
            白.append((行, "写侧·" + 标, 样))
        elif 用 == "读侧":
            红.append((行, "读侧·" + 标, 样))
            见过.add(行)
        elif 标 == "轴底":
            红.append((行, "单写轴底·够得着", 样))
        # 其余待判＝这个常量没进任何读/写调用（文档、说明、待拼的片段），不报
    for 点 in ast.walk(树):
        if not isinstance(点, ast.Call):
            continue
        名 = _调名(点.func)
        if isinstance(点.func, ast.Attribute):
            目标 = 点.func.value
        elif isinstance(点.func, ast.Name):
            目标 = 点
        else:
            continue
        常量直接写在实参里 = isinstance(点.func, ast.Name) and any(
            isinstance(a, ast.Constant) and isinstance(a.value, str) and 是备份根(a.value)
            for a in 点.args)
        if 常量直接写在实参里:
            continue  # 上面那轮已经判过，别重复点名
        if not _指向备份(目标, 表):
            continue
        if 名 == "open":
            性质 = "写侧" if _写模式(点) else "读侧"
        elif 名 in 读语境:
            性质 = "读侧"
        elif 名 in 写语境:
            性质 = "写侧"
        else:
            continue
        行 = getattr(点.func, "lineno", 0) or getattr(点, "lineno", 0)
        样 = 名
        if 性质 == "读侧":
            if 行 not in 见过:
                红.append((行, "读侧·从变量读", 样))
        elif 性质 == "写侧":
            白.append((行, "写侧·从变量写", 样))
    return 红, 白


def _解析不了(文):
    try:
        ast.parse(文)
        return False
    except (SyntaxError, ValueError):
        return True


def 扫目录(根, 免=None):
    """→ (活区越界, 写侧清单, 退役区命中, 活区同名)。

    必须边走边剪枝：rglob 会先把整棵树走完再过滤，光 backups 里上万份零碎
    文件就能把考卷拖死（2026-11-12 首次落地实测卡住，改成 os.walk 剪枝）。

    退役区（run-已下架-20261114）不剪掉，照扫：命中进「退红」逐处交代，
    不进「红」——活区跟退役区从这里分开，活区那个桶一处都不放过。
    """
    免 = 白名单() if 免 is None else 免
    根 = pathlib.Path(根)
    红, 白, 退红, 同名 = [], [], [], []
    for 当前, 子目录们, 文件们 in os.walk(str(根)):
        子目录们[:] = [d for d in 子目录们
                       if d not in SKIP_DIRS and not d.startswith(".")]
        for f in 文件们:
            if not f.endswith(".py"):
                continue
            p = pathlib.Path(当前) / f
            名 = str(p.relative_to(根)).replace("\\", "/")
            if 名 in 免:
                continue
            在退役区 = 名 == 退役目录 or 名.startswith(退役目录 + "/")
            # 登记过的退役件，同名出现在活区 → 它被搬回来了，就是活件，要报
            if f in 退件名 and not 在退役区:
                同名.append((名, 0, "活区同名·退役件被搬回", f))
            读侧, 写侧 = 扫文件(p)
            桶 = 退红 if 在退役区 else 红
            for 行, 标, 例 in 读侧:
                桶.append((名, 行, 标, 例))
            for 行, 标, 例 in 写侧:
                白.append((名, 行, 标, 例))
    return sorted(红), sorted(白), sorted(退红), sorted(同名)


def 判定(红, 退红, 同名):
    """→ (退出码, 该说的理由们, 没交代的退役件)。三条都退 1，一条也不放水。"""
    没交代 = sorted({名 for 名, _行, _标, _例 in 退红} - set(退役登记))
    坏 = []
    if 红:
        坏.append("活区越界 %d 处" % len(红))
    if 同名:
        坏.append("退役件被搬回活区 %d 处" % len(同名))
    if 没交代:
        坏.append("退役区有 %d 件没登记（没交代清楚就不算退役）：%s"
                  % (len(没交代), "、".join(没交代)))
    return (1 if 坏 else 0), 坏, 没交代


def 量具():
    """--试：临时目录造样本，验「读侧抓得到 / 写侧不拦 / 不误伤 / 退役区怎么算」。"""
    with tempfile.TemporaryDirectory(prefix="vault-selftest-") as d:
        根 = pathlib.Path(d)
        (根 / "run").mkdir()
        (根 / "run" / "偷看.py").write_text(
            'P = r"E:\\1home\\backups\\二夏-轴底\\轴"\n', encoding="utf-8")
        (根 / "run" / "干净.py").write_text('P = "只看正本"\n', encoding="utf-8")
        (根 / "run" / "带BOM干净.py").write_text('\ufeffP = "只看正本"\n', encoding="utf-8")
        (根 / "run" / "坏语法干净.py").write_text('def ((( \nP = "只看正本"\n', encoding="utf-8")
        (根 / "run" / "坏语法偷看.py").write_text(
            'def ((( \nP = r"E:\\1home\\backups\\二夏-轴底"\n', encoding="utf-8")
        # 不含「轴底」、用 BK.glob 读备份 —— 改判据前一个都抓不到
        (根 / "run" / "读备份.py").write_text(
            'from pathlib import Path\n'
            'BK = Path(r"E:\\1home\\backups")\n'
            'for p in BK.glob("二夏-*"):\n    pass\n', encoding="utf-8")
        (根 / "run" / "读备份另一名.py").write_text(
            'import pathlib\n'
            'E = pathlib.Path("E:\1home/backups")\n'
            't = (E / "x.jsonl").read_text(encoding="utf-8")\n', encoding="utf-8")
        # 写侧：往备份里放，带版本名 —— 不该红
        (根 / "run" / "存档.py").write_text(
            'import shutil\n'
            'shutil.copy2("a", r"E:\\1home\\backups\\二夏-玻璃-V1.jsonl")\n', encoding="utf-8")
        # 单写盘根：拼接备份路径的源头
        (根 / "run" / "盘根.py").write_text(
            'R = r"E:\\1home"\n', encoding="utf-8")
        # 本地 backups 不该误伤
        (根 / "run" / "本地备份.py").write_text(
            'from pathlib import Path\n'
            'SW = Path(".")\n'
            'BK = SW / "backups"\n'
            'for p in BK.glob("*"):\n    pass\n', encoding="utf-8")
        # 退役区：登记过的两件照样读备份 —— 不该进退 1 的红，但要逐处列出来
        退 = 根 / 退役目录
        退.mkdir()
        for 名 in ("回档.py", "保底.py"):
            (退 / 名).write_text('P = r"E:\\1home\\backups\\二夏-轴底"\n', encoding="utf-8")
        # 退役区里没登记的件 —— 不许悄悄放行
        (退 / "野件.py").write_text('P = r"E:\\1home\\backups\\二夏-轴底"\n', encoding="utf-8")
        红, 白, 退红, 同名 = 扫目录(根)
        红名 = [g[0] for g in 红]
        白名 = [g[0] for g in 白]
        退名 = [g[0] for g in 退红]
        同名单 = [g[0] for g in 同名]
        退本 = 退役目录 + "/回档.py"
        过 = [
            ("越界抓得到", "run/偷看.py" in 红名),
            ("干净不误伤", "run/干净.py" not in 红名),
            ("BOM 文件不误伤", "run/带BOM干净.py" not in 红名),
            ("解析不了的干净文件不误伤", "run/坏语法干净.py" not in 红名),
            ("写坏语法也绕不过文本兜底", "run/坏语法偷看.py" in 红名),
            ("BK.glob 读备份抓得到", "run/读备份.py" in 红名),
            ("换个变量名读备份抓得到", "run/读备份另一名.py" in 红名),
            ("单写盘根不误报", "run/盘根.py" not in 红名),
            ("写侧不拦", "run/存档.py" not in 红名),
            ("写侧被列出来", "run/存档.py" in 白名),
            ("本地 backups 不误伤", "run/本地备份.py" not in 红名),
            # 退役区三条：列出来、不进退 1、登记外的要红
            ("退役区逐处列出来", 退本 in 退名 and 退役目录 + "/保底.py" in 退名),
            ("退役区不进活区红", 退本 not in 红名),
            ("登记外的退役件不进假绿", 退役目录 + "/野件.py" in 退名),
        ]
        码, 坏, 没交代 = 判定(红, 退红, 同名)
        过 += [
            ("登记外的退役件让考卷退 1", 码 == 1 and any("没登记" in x for x in 坏)),
        ]
        # 同名搬回：把退役件照原样放一份进活区，必须被点名
        (根 / "run" / "回档.py").write_text(
            'P = r"E:\\1home\\backups\\二夏-轴底"\n', encoding="utf-8")
        _红2, _白2, _退2, 同名2 = 扫目录(根)
        过.append(("退役件搬回活区被点名", "run/回档.py" in [g[0] for g in 同名2]))
        过.append(("搬回的同名件也进退 1 的红", "run/回档.py" in [g[0] for g in _红2]))
    bad = [n for n, ok in 过 if not ok]
    for n, ok in 过:
        print("  %s %s" % ("过" if ok else "不过", n))
    print("备用金量具 %d 过 / %d 不过" % (len(过) - len(bad), len(bad)))
    return 1 if bad else 0


def main():
    if "--试" in sys.argv:
        return 量具()
    红, 白, 退红, 同名 = 扫目录(SW)
    码, 坏, 没交代 = 判定(红, 退红, 同名)
    print("备用金可达性：扫 %s 下所有 .py，活区白名单 %d 个，活区越界 %d 处，退役区 %d 处"
          % (SW.name, len(白名单()), len(红), len(退红)))
    for 名, 行, 标, 例 in 红:
        print("  [活区] %s:%s  %s  %s" % (名, 行, 标, 例))
    for 名, _行, 标, 例 in 同名:
        print("  [搬回] %s  %s  %s" % (名, 标, 例))
    if 退红:
        print("退役区 %s（整块不参退 1，逐处列出、逐处交代）：" % 退役目录)
        现 = ""
        for 名, 行, 标, 例 in 退红:
            if 名 != 现:
                现 = 名
                依据 = 退役登记.get(名, "【没登记：这件不交代，考卷退 1】")
                print("  %s" % 名)
                print("      依据：%s" % 依据)
            print("      :%s  %s  %s" % (行, 标, 例))
    if 白:
        print("写侧 %d 处（允许，覆盖由运行时判）：" % len(白))
        for 名, 行, 标, 例 in 白[:10]:
            print("  %s:%s  %s  %s" % (名, 行, 标, 例))
    if 坏:
        print("不通过：备份只在回退那一刻打开，别的脚本不许读它当尺子（木木 2026-11-13 10:16）")
        for x in 坏:
            print("  - " + x)
        return 码
    print("通过：活区没有脚本读备用金；退役区 %d 处全部登记在案（活区零引用）" % len(退红))
    return 0


if __name__ == "__main__":
    sys.exit(main())
