# -*- coding: utf-8 -*-
# 落轴：把 compress 里的归并结果铺成「按天分文件 + 主轴只放今天」
import os, re, shutil, datetime, io, sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = r"C:\Users\user\Documents\deepseek-harness\default-workspace"
COMP = os.path.join(BASE, ".dsh-switchman", "axis-work", "compress")
MEM = os.path.join(BASE, "记忆")
AXDIR = os.path.join(MEM, "轴")
AXMAIN = os.path.join(MEM, "轴.md")
BK = os.path.join(BASE, ".dsh-switchman", "backups")

DAYS = [
    ("2026-11-01", "11-01-归并.md"),
    ("2026-11-02", "11-02-归并.md"),
    ("2026-11-03", "11-03-归并.md"),
    ("2026-11-04", "11-04-归并.md"),
    ("2026-11-05", "11-05-归并.md"),
]
TODAY = "2026-11-05"
BLANK = "这段时间没有对话"

RE_TIME = re.compile(r"^- (\d{2}):(\d{2})(?::\d{2})?-(\d{2}):(\d{2})(?::\d{2})?\b")


def load(fn):
    p = os.path.join(COMP, fn)
    out = []
    for line in open(p, encoding="utf-8"):
        s = line.rstrip("\r\n").strip()
        if not s:
            continue
        if s.startswith("<!--") or s.startswith("#"):
            continue
        out.append(s)
    return out


# 压缩时现写的新段（axis-at-compact.py 落在这里），回填归并之后要接在当天末尾，
# 否则重跑本脚本会把「压缩那一刻写的」段冲掉。
SEG = os.path.join(BASE, ".dsh-switchman", "axis-work", "segments")


def load_segments(day):
    p = os.path.join(SEG, day + ".md")
    out = []
    if not os.path.exists(p):
        return out
    for line in open(p, encoding="utf-8"):
        s = line.rstrip("\r\n").strip()
        if not s:
            continue
        if s.startswith("<!--") or s.startswith("#"):
            continue
        out.append(s)
    return out


def span(lines):
    first = last = None
    for l in lines:
        m = RE_TIME.match(l)
        if m:
            if first is None:
                first = "%s:%s" % (m.group(1), m.group(2))
            last = "%s:%s" % (m.group(3), m.group(4))
    return (first or "?"), (last or "?")


data = {}
for day, fn in DAYS:
    lines = load(fn)
    # 当天压缩时写的新段接在归并结果后面（去重，按整行相等）
    have = set(lines)
    lines = lines + [s for s in load_segments(day) if s not in have]
    data[day] = lines

# 备份旧主轴
os.makedirs(BK, exist_ok=True)
old_done = [f for f in os.listdir(BK) if f.startswith("轴-旧流水1899条-")] if os.path.isdir(BK) else []
if os.path.exists(AXMAIN) and os.path.getsize(AXMAIN) > 100000 and not old_done:
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = os.path.join(BK, "轴-旧流水1899条-%s.md" % stamp)
    shutil.copy2(AXMAIN, dst)
    print("backup:", os.path.basename(dst), os.path.getsize(dst))
    edir = r"E:\家里备份\backups"
    try:
        os.makedirs(edir, exist_ok=True)
        shutil.copy2(AXMAIN, os.path.join(edir, os.path.basename(dst)))
        print("backup-E: ok")
    except Exception as e:
        print("backup-E: skipped (%s)" % type(e).__name__)

os.makedirs(AXDIR, exist_ok=True)

summary = []
for day, fn in DAYS:
    lines = data[day]
    a, b = span(lines)
    n = sum(1 for l in lines if l.startswith("- "))
    nb = sum(1 for l in lines if BLANK in l)
    head = [
        "# 轴 · %s" % day,
        "",
        "%d 段。一段 = 上一次压缩到这一次压缩之间。" % n
        + ("（其中 %d 段那会儿没人说话。）" % nb if nb else ""),
        "",
    ]
    body = head + lines + [""]
    p = os.path.join(AXDIR, "%s.md" % day)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(body))
    summary.append((day, n, nb, a, b, os.path.getsize(p)))

# 主轴：目录 + 今天
toc = [
    "# 轴",
    "",
    "一段 = 上一次压缩到这一次压缩之间。文字是压缩那一刻写的，不是事后补的。",
    "先在这儿看哪天，往前的进 `记忆\\轴\\<日期>.md`，今天这份直接贴在下面。",
    "",
]
for day, n, nb, a, b, _ in summary:
    if day == TODAY:
        toc.append("- %s · %d 段 · %s–%s（下面）" % (day, n, a, b))
    else:
        toc.append("- %s · %d 段 · %s–%s → `记忆\\轴\\%s.md`" % (day, n, a, b, day))
toc += [
    "- 2026-10-30 / 10-31 · 没有原文、也没有压缩点，那两天的账只在记忆册里，轴不铺",
    "",
    "## %s" % TODAY,
    "",
]
main = toc + data[TODAY] + [""]
with open(AXMAIN, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(main))

print("main size:", os.path.getsize(AXMAIN))
for day, n, nb, a, b, sz in summary:
    print("day %s segments=%d blank=%d span=%s-%s bytes=%d" % (day, n, nb, a, b, sz))
print("total segments:", sum(s[1] for s in summary))
