#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""快照：一条命令，把「没有版本管理的那几样」全部兜住。

为什么存在
    记忆\\、run\\*.py、宿主 5 个 js、state\\、axis-work\\ 都不在 git 里。
    2026-11-07 之前靠人一份一份手抄，抄了 211 项、204M，然后忘掉。
    忘掉的后果不是"少一份备份"，是"以为有备份"。

怎么省空间
    每个文件按内容 sha256 比对上一份快照：
      没变 → 硬链接过去（不占空间，顺手保留历史）
      变了 → 复制
    全都变了 → 建新目录；全都没变 → 不建，只更新 checked_at。
    所以跑一百次也不会爆，最多占一份的增量。

怎么不靠人记得
    1. 挂在 rebuild-index.py 成功之后自动跑（数据真变了才有意义）
    2. 体检 doctor.py 有一行 [备]，超过 48 小时没快照就报黄
    3. 7 天前的自动清掉，但至少留最近 3 份

用法（2026-11-15 搬到 v3\\，根仍是 .dsh-switchman，跟回档一样上溯两层）
    python .dsh-switchman\\v3\\快照.py              # 该做就做，不该做就跳过
    python .dsh-switchman\\v3\\快照.py --force      # 强制建一份（内容一样也建）
    python .dsh-switchman\\v3\\快照.py --list       # 看现有快照与占用
    python .dsh-switchman\\v3\\快照.py --check      # 只看状态，不写任何东西（退出码 0/1）
    python .dsh-switchman\\v3\\快照.py --回退       # dry-run：打印会用最新快照覆盖哪些轴正本
    python .dsh-switchman\\v3\\快照.py --回退 --写  # 真回灌（正本走轴模块的原子写，先自动留底）
"""
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                 # .dsh-switchman
WS = os.path.dirname(ROOT)                   # default-workspace
BACKUPS = os.path.join(ROOT, "backups")
HOST = os.path.join(os.path.expanduser("~"), ".dsh", "profiles", "desktop",
                    "node_modules", "dsh-switchman")

KEEP_DAYS = 7        # 7 天前的删
KEEP_MIN = 3         # 但至少留最近 3 份
REFRESH_HOURS = 24   # 内容没变时，超过这个时间才另起一份（只为留时间点）
WARN_HOURS = 48      # 体检用：多久没快照算黄

# 被打包的东西：(快照里的子目录名, 源路径, 取法)
#   取法 file = 单个文件；dir = 整个目录；glob = 顶层匹配
ITEMS = [
    ("记忆",     os.path.join(WS, "记忆"),                       "dir"),
    ("run-py",   os.path.join(ROOT, "run"),                      "py"),
    # 2026-11-15 08:33：V3 的代码早就不在 run\ 下了（模块搬进 v3\run\），
    # 上面那条 run-py 只剩十来个老件；这两条把真代码罩上。v3\旧\ 是退役副本，不算。
    ("v3-py",    os.path.join(ROOT, "v3"),                       "py"),
    ("v3-run",   os.path.join(ROOT, "v3", "run"),                "dir"),
    ("host-js",  HOST,                                           "hostjs"),
    ("state",    os.path.join(ROOT, "state"),                    "dir"),
    ("axis-work", os.path.join(ROOT, "axis-work"),               "dir"),
    ("axis-正本", os.path.join(ROOT, "axis", "正本"),             "dir"),
]

HOST_JS = ["client.js",
           os.path.join("host", "context-watch.js"),
           os.path.join("host", "triple-core.js"),
           os.path.join("host", "routes.js"),
           os.path.join("host", "dictation-target.js")]

# 不进快照的
SKIP_DIRS = {"__pycache__", ".git", "_cut-tmp", "node_modules", ".venv"}
SKIP_EXT = {".pyc", ".pyo", ".lock"}
SKIP_NAMES = {".DS_Store", "Thumbs.db"}


def log(s=""):
    print(s)
    sys.stdout.flush()


# ---------------------------------------------------------------- 收集

def _walk(base):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn in SKIP_NAMES:
                continue
            if os.path.splitext(fn)[1].lower() in SKIP_EXT:
                continue
            p = os.path.join(dirpath, fn)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            yield p


def collect():
    """返回 [(快照内相对路径, 源绝对路径)]，按相对路径排序。"""
    out, missing = [], []
    for label, src, how in ITEMS:
        if not os.path.exists(src):
            missing.append(label)
            continue
        if how == "file":
            out.append((label, src))
        elif how == "py":
            for fn in sorted(os.listdir(src)):
                p = os.path.join(src, fn)
                # .py 是代码，.md 是说明（快照-说明.md 这种也得兜住，不然它自己裸着）
                if fn.endswith(".py") or fn.endswith(".md"):
                    if os.path.isfile(p):
                        out.append((label + "/" + fn, p))
        elif how == "hostjs":
            for rel in HOST_JS:
                p = os.path.join(src, rel)
                if os.path.isfile(p):
                    out.append((label + "/" + rel.replace(os.sep, "/"), p))
                else:
                    missing.append(label + "/" + rel)
        else:  # dir
            for p in _walk(src):
                rel = os.path.relpath(p, src).replace(os.sep, "/")
                out.append((label + "/" + rel, p))
    out.sort()
    return out, missing


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- 现有快照

def snapshots():
    """[(目录名, 绝对路径, mtime, manifest 或 None)]，新的在前。"""
    if not os.path.isdir(BACKUPS):
        return []
    rows = []
    for name in os.listdir(BACKUPS):
        if not name.startswith("快照-"):
            continue
        d = os.path.join(BACKUPS, name)
        if not os.path.isdir(d):
            continue
        mf = os.path.join(d, "manifest.json")
        man = None
        if os.path.isfile(mf):
            try:
                man = json.load(io.open(mf, encoding="utf-8"))
            except Exception:
                man = None
        try:
            mt = os.path.getmtime(d)
        except OSError:
            mt = 0
        rows.append((name, d, mt, man))
    rows.sort(key=lambda r: r[0], reverse=True)
    return rows


def logic_size(p):
    """逻辑大小：把所有文件按实际大小加起来，不管是不是硬链接。
    单看一份快照"装了多少东西"用这个。"""
    tot = 0
    for dirpath, _, filenames in os.walk(p):
        for fn in filenames:
            try:
                tot += os.lstat(os.path.join(dirpath, fn)).st_size
            except OSError:
                pass
    return int(tot)


def real_size(paths):
    """真实占用：同一 inode 只算一次。看磁盘被吃掉多少用这个。"""
    seen = set()
    tot = 0
    for p in paths:
        for dirpath, _, filenames in os.walk(p):
            for fn in filenames:
                fp = os.path.join(dirpath, fn)
                try:
                    st = os.lstat(fp)
                except OSError:
                    continue
                key = (st.st_dev, st.st_ino)
                if key in seen:
                    continue
                seen.add(key)
                tot += st.st_size
    return int(tot)


# ---------------------------------------------------------------- 做

def make(files, prev, force=False, quiet=False):
    """建一份快照。prev = 上一份的 manifest（可为 None）。返回 (目录名, 动作, 数字)。"""
    prev_files = (prev or {}).get("files", {})
    prev_dir = (prev or {}).get("_dir")

    # 逐文件算哈希，只读一次
    cur = {}
    for rel, src in files:
        try:
            cur[rel] = {"sha": sha(src), "size": os.path.getsize(src), "src": src}
        except OSError as e:
            if not quiet:
                log("  跳过（读不到）：%s  %s" % (rel, e))

    same = sum(1 for k, v in cur.items() if prev_files.get(k, {}).get("sha") == v["sha"])
    changed = len(cur) - same
    gone = [k for k in prev_files if k not in cur]

    # 全都没变：看上一份多久了
    if prev and changed == 0 and not gone and not force:
        age_h = (time.time() - prev.get("created_at", 0)) / 3600.0
        if age_h < REFRESH_HOURS:
            prev["checked_at"] = time.time()
            mf = os.path.join(prev_dir, "manifest.json")
            try:
                io.open(mf, "w", encoding="utf-8").write(
                    json.dumps({k: v for k, v in prev.items() if k != "_dir"},
                               ensure_ascii=False, indent=1))
            except Exception:
                pass
            return None, "跳过", {"same": same, "changed": 0, "gone": 0,
                                  "age_h": age_h, "dir": prev_dir}

    name = "快照-" + time.strftime("%Y%m%d-%H%M%S")
    d = os.path.join(BACKUPS, name)
    while os.path.exists(d):                      # 同一秒跑两次
        time.sleep(1)
        name = "快照-" + time.strftime("%Y%m%d-%H%M%S")
        d = os.path.join(BACKUPS, name)

    linked = copied = 0
    for rel, info in sorted(cur.items()):
        dst = os.path.join(d, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        old = prev_files.get(rel)
        did_link = False
        if old and old.get("sha") == info["sha"] and prev_dir:
            oldp = os.path.join(prev_dir, rel.replace("/", os.sep))
            if os.path.isfile(oldp):
                try:
                    os.link(oldp, dst)          # 硬链接：不占空间
                    did_link = True
                    linked += 1
                except OSError:
                    pass
        if not did_link:
            try:
                shutil.copy2(info["src"], dst)
                copied += 1
            except OSError as e:
                if not quiet:
                    log("  复制失败：%s  %s" % (rel, e))
                continue
        info.pop("src", None)                   # manifest 里不留绝对路径以外的冗余

    man = {
        "created_at": time.time(),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "checked_at": time.time(),
        "files": cur,
        "count": len(cur),
        "linked": linked,
        "copied": copied,
        "gone": gone,
        "prev": os.path.basename(prev_dir) if prev_dir else None,
    }
    io.open(os.path.join(d, "manifest.json"), "w", encoding="utf-8").write(
        json.dumps(man, ensure_ascii=False, indent=1))
    return name, "新建", {"same": same, "changed": changed, "gone": len(gone),
                          "linked": linked, "copied": copied, "dir": d}


def prune(quiet=False):
    rows = snapshots()
    if len(rows) <= KEEP_MIN:
        return []
    cutoff = time.time() - KEEP_DAYS * 86400
    removed = []
    for i, (name, d, mt, _man) in enumerate(rows):
        if i < KEEP_MIN:
            continue                            # 最近 N 份永不删
        if mt < cutoff:
            try:
                shutil.rmtree(d)
                removed.append(name)
            except OSError as e:
                if not quiet:
                    log("  删不掉：%s  %s" % (name, e))
    return removed


# ---------------------------------------------------------------- 显示

def latest_age_hours():
    rows = snapshots()
    if not rows:
        return None
    _n, _d, _mt, man = rows[0]
    if man and man.get("checked_at"):
        return (time.time() - man["checked_at"]) / 3600.0
    return (time.time() - _mt) / 3600.0


def show_list():
    rows = snapshots()
    if not rows:
        log("还没有任何快照。")
        return
    log("%-22s %6s %6s %9s  %s" % ("快照", "文件", "新增", "逻辑大小", "检查于"))
    for name, d, _mt, man in rows:
        man = man or {}
        log("%-22s %6d %6d %8.1fM  %s" % (
            name,
            man.get("count", -1),
            man.get("copied", -1),
            logic_size(d) / 1048576.0,
            time.strftime("%m-%d %H:%M", time.localtime(man.get("checked_at", _mt)))))
    real = real_size([d for _n, d, _mt, _m in rows])
    logic = sum(logic_size(d) for _n, d, _mt, _m in rows)
    log("—" * 62)
    log("共 %d 份：逻辑合计 %.1f MB，磁盘真实占用 %.1f MB（硬链接省下 %.1f MB）"
        % (len(rows), logic / 1048576.0, real / 1048576.0,
           (logic - real) / 1048576.0))


# ---------------------------------------------------------------- 回退

# `--回退` 只回灌新加的这一项：轴正本。快照里的 记忆/run/state 不动 ——
# 那是「整仓兜底」，不是拿来回滚的（回滚代码会把今天写的脚本一起抹掉）。
回退项 = {"axis-正本": os.path.join(ROOT, "axis", "正本")}


def _轴模块():
    """按路径载 轴模块.py；回灌也走它的 `_原子写`，才会自动留一次底。

    2026-11-15 08:33：搬进 v3 之后这两个内部件落在 `v3\\run\\模块\\写轴\\内部\\`，
    不再是本文件同目录。接口没变（_原子写 / 刷视图 签名对得上），所以照旧按路径载。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "轴模块_快照回退", os.path.join(_写轴内部(), "轴模块.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _轴申请():
    """按路径载 轴申请.py；回灌要核批号，不认口头。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "轴申请_快照回退", os.path.join(_写轴内部(), "轴申请.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _写轴内部():
    """写轴内部件所在目录：先看本目录，再看 v3\\run\\模块\\写轴\\内部。找不到就直说。"""
    for p in (HERE,
              os.path.join(HERE, "run", "模块", "写轴", "内部")):
        if os.path.isfile(os.path.join(p, "轴模块.py")):
            return p
    raise FileNotFoundError(
        "找不到写轴内部件（轴模块.py / 轴申请.py）：看了 %s 和 %s"
        % (HERE, os.path.join(HERE, "run", "模块", "写轴", "内部")))


def 回退(写=False, 批号=""):
    """把最新一份快照里的轴正本回灌回来。

    默认 dry-run：只打印会覆盖/新增哪些文件，一个字节都不写。
    加 `--写 --批号 A2026…` 才真回灌；批号必须是木木批过、还没用掉的那张单。
    每个文件经 `轴模块._原子写`，它在 os.replace 之前留底，批号也记进那条留底里。

    2026-11-09 05:2x：顺序改成「先把所有源文件读出来解码完，再统一写」。解码阶段
    失败就一个字节都不写；写阶段逐个 try，失败就停在那个文件上、说清是哪个、退出码
    非 0，且不销号、不刷视图。只有全部写成才刷视图。"""
    rows = snapshots()
    if not rows:
        log("❌ 还没有任何快照，没得回退")
        return 1
    名, d, _mt, man = rows[0]
    if not man or not isinstance(man.get("files"), dict):
        log("❌ %s 没有可用的 manifest.json，不知道里面有什么" % 名)
        return 1
    任务 = []
    for rel in sorted(man["files"]):
        标签, _, 尾 = rel.partition("/")
        if 标签 not in 回退项 or not 尾:
            continue
        任务.append((rel,
                     os.path.join(d, rel.replace("/", os.sep)),
                     os.path.join(回退项[标签], 尾.replace("/", os.sep))))
    if not 任务:
        log("❌ %s 里没有 axis-正本（这份快照可能早于正本迁移）" % 名)
        return 1
    log("回退源：%s（%s）" % (名, man.get("created") or ""))
    会覆盖 = 会新增 = 不变 = 0
    for rel, 源, 目标 in 任务:
        相对 = os.path.relpath(目标, WS).replace(os.sep, "/")
        if not os.path.isfile(源):
            log("  跳过（快照里缺这个文件）：%s" % 相对)
            continue
        if os.path.isfile(目标) and sha(目标) == sha(源):
            不变 += 1
            continue
        if os.path.isfile(目标):
            会覆盖 += 1
            log("  会覆盖：%s（现在 %d 字节 → 快照 %d 字节）"
                % (相对, os.path.getsize(目标), os.path.getsize(源)))
        else:
            会新增 += 1
            log("  会新增：%s（快照 %d 字节）" % (相对, os.path.getsize(源)))
    log("合计：覆盖 %d、新增 %d、不变 %d" % (会覆盖, 会新增, 不变))
    # 快照里没有、工作区多出来的正本文件：不动。删文件不可逆，只报出来。
    多 = []
    for 标签, 基 in 回退项.items():
        if not os.path.isdir(基):
            continue
        for dirpath, _dirs, files in os.walk(基):
            for fn in files:
                p = os.path.join(dirpath, fn)
                # manifest 里的键是「标签/相对路径」、用 / 分隔；这里必须照着拼，
                # 用 os.path.join 会拼出反斜杠，比对永远不等，结果把全部正本报成「多出来的」（2026-11-09 05:18 抓到的假报警）
                rel = 标签 + "/" + os.path.relpath(p, 基).replace(os.sep, "/")
                if rel not in man["files"]:
                    多.append(os.path.relpath(p, WS).replace(os.sep, "/"))
    if 多:
        log("  快照里没有、工作区多出来的（不动）：%s" % "、".join(sorted(多)))
    if not 写:
        log("（dry-run：一个字节都没写；确认要回灌再加 --写 --批号 <木木批过的单号>）")
        return 0
    if 会覆盖 == 0 and 会新增 == 0:
        log("没有要回灌的文件")
        return 0
    # 回退也是一次改轴：要过同一道申报（木木 2026-11-09「回退本身也是一次修改」）
    if not 批号:
        log("❌ 回退要批号：先打单、等木木批，再带 --批号 回来（这次一个字节都没写）")
        return 1
    申请 = _轴申请()
    rec = 申请.load(WS, 批号)
    if not rec:
        log("❌ 查不到批号 %s 的单子（%s）" % (批号, 申请.apply_dir(WS)))
        return 1
    if rec.get("状态") != 申请.ST_APPROVED:
        log("❌ 批号 %s 现在是「%s」，不是「已批」，不许回灌（这次一个字节都没写）"
            % (批号, rec.get("状态")))
        return 1
    轴 = _轴模块()
    # 真正要写的：快照里缺的跳过、和目标已同 sha 的跳过。
    待写 = []
    for rel, 源, 目标 in 任务:
        if not os.path.isfile(源):
            continue
        if os.path.isfile(目标) and sha(目标) == sha(源):
            continue
        待写.append((rel, 源, 目标))
    # 第一遍：把所有源文件读取 + 解码完。这一步任何一份失败就一个字节都不写 ——
    # 2026-11-09 05:2x 以前是一边逐文件 decode 一边直写，第二个文件解不开时第一个
    # 已经被换掉了，正本成了半套，异常还直冒到 main。先全读、再全写，才谈得上「要么不动」。
    正文表 = []
    for rel, 源, 目标 in 待写:
        相对 = os.path.relpath(目标, WS).replace(os.sep, "/")
        try:
            with open(源, "rb") as f:
                正文 = f.read().decode("utf-8")
        except (OSError, UnicodeDecodeError) as e:
            log("❌ 回灌前置读取失败：%s（%s）" % (相对, e))
            log("   一个字节都没写：先把快照里那份修好（或换一份快照）再来")
            return 1
        正文表.append((相对, 目标, 正文))
    # 第二遍：统一写。逐个 try，失败就停、指名道姓、退出码非 0；不再往下写，
    # 也不销号、不刷视图 —— 正本已经写进去的前几份留着，但绝不能假装整批成了。
    做了 = 0
    for 相对, 目标, 正文 in 正文表:
        try:
            # 走 _原子写：它在 os.replace 之前会把当前这份正本记进 版本.jsonl（带批号）
            轴._原子写(目标, 正文, 批号=批号, 谁="快照.py:回退")
        except Exception as e:  # noqa: BLE001 —— 写坏了要停在这一个上，把话说清
            log("❌ 回灌写到第 %d/%d 个失败：%s（%s）"
                % (做了 + 1, len(正文表), 相对, e))
            log("   已写成 %d 个，后面的没再写；批号没销、视图没刷，先查这一份再重来"
                % 做了)
            return 1
        做了 += 1
    log("回灌 %d 个文件（每个都先留了底，批号 %s）" % (做了, 批号))
    # 只有全部写成才销号、才刷视图（下面两条在写了半套时根本到不了）
    try:
        回收 = 申请.load(WS, 批号)
        if 回收 and 回收.get("状态") == 申请.ST_APPROVED:
            回收["状态"] = 申请.ST_USED
            回收["用掉于"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            申请._write_json(申请._path(WS, 批号), 回收)
    except Exception as e:  # noqa: BLE001 —— 回灌已成了，销号失败只报不炸
        log("⚠️ 回灌完了，但批号没销掉（下次别再用它）：%s" % e)
    try:
        轴.刷视图(WS, "AX-LAND-001")
        log("视图已按正本刷一遍、印已重打")
    except Exception as e:  # noqa: BLE001 —— 回灌本身已成了，刷视图失败只报不炸
        log("⚠️ 正本回灌完了，但刷视图失败：%s" % e)
    return 0


# ---------------------------------------------------------------- 主

def main(argv):
    force = "--force" in argv
    if "--回退" in argv:
        批号 = ""
        if "--批号" in argv:
            k = argv.index("--批号")
            if k + 1 < len(argv):
                批号 = argv[k + 1]
        return 回退(写="--写" in argv, 批号=批号)
    if "--list" in argv:
        show_list()
        return 0
    if "--check" in argv:
        h = latest_age_hours()
        if h is None:
            log("❌ 从来没快照过")
            return 1
        rows = snapshots()
        log("%s  最后一次检查 %.1f 小时前（%d 份）" %
            ("✅" if h < WARN_HOURS else "⚠️", h, len(rows)))
        return 0 if h < WARN_HOURS else 1

    os.makedirs(BACKUPS, exist_ok=True)
    files, missing = collect()
    if missing:
        log("⚠️ 缺这几样（源不存在，跳过）：%s" % "、".join(missing))
    if not files:
        log("❌ 一个文件都没收集到，不建快照")
        return 1

    rows = snapshots()
    prev = None
    if rows:
        _n, d, _mt, man = rows[0]
        if man:
            man = dict(man)
            man["_dir"] = d
            prev = man

    t0 = time.time()
    name, action, info = make(files, prev, force=force)
    if action == "跳过":
        log("跳过：内容与上一份一致（%d 个文件全同），上次 %s，%.1f 小时前"
            % (info["same"], os.path.basename(info["dir"]), info["age_h"]))
        return 0

    log("快照 %s" % name)
    log("  %d 个文件：复制 %d（新增或改动），硬链接 %d（未变），消失 %s"
        % (info["same"] + info["changed"], info["copied"], info["linked"],
           info["gone"] if info["gone"] else 0))
    log("  逻辑 %.1f MB，增量只有上面那 %d 个文件，用时 %.1fs"
        % (logic_size(info["dir"]) / 1048576.0, info["copied"], time.time() - t0))
    rm = prune()
    if rm:
        log("  清掉 %d 份超过 %d 天的：%s" % (len(rm), KEEP_DAYS, "、".join(rm)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
