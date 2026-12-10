# -*- coding: utf-8 -*-
"""轴的「收拾草图」工具（草稿 v2，尚未接进插件）。

木木 2026-11-05 定的口径：
  · 每轮写现场顺手补轴 = 画草图，模型写进契约文件
        .dsh-switchman/axis-work/segments/<日期>.md
  · 压缩那一刻插件「收拾草图」，三步：
        1) 机械清洗——擦掉占位/临时/猜的记号，别让辅助线流进定稿
        2) 补上不用想的东西——起止时间、当天段号（写进文件头的 N 段）、用量
        3) 只剩「聊了什么 / 停在哪」这种要判断的，才叫醒模型补
  · 同一段轴在文件里只占一行，按「起点时间 + 会话号」认领，覆盖更新，绝不追加
  · 叫醒之前先查齐：已有止时间、也有「停在哪」= 齐了，一行都不许动，直接往下压
  · 机械内容绝不许顶上去：叫醒也没成功，只留 `AXIS-MISSING 这段没写轴` 记号

子命令（context-watch.js 依次调）：
  sanitize     清洗 + 补齐（毫秒级，纯文本）
  check        判齐；齐了退出码 0，不齐退出码 1 并打印原因
  land         把这一段铺进 记忆/轴/<日期>.md 与 记忆/轴.md（按 key 覆盖，不追加）
  mark-missing 写 AXIS-MISSING 记号（最后一道）

失败一律 fail-open：打印 AXIS-FAIL 并以 0 退出，绝不挡住压缩。
"""

import argparse
import datetime
import os
import re
import sys

# 一行轴：- 20:29-21:57:13 [aef2fa70] 做了什么：…｜聊了什么：…｜停在哪：…
RE_LINE = re.compile(r"^- (\d{2}:\d{2})(?::\d{2})?-(\d{2}:\d{2}(?::\d{2})?|\?\?)\s+\[([0-9a-z]{8})\](.*)$")

# 草稿记号：机械清洗要擦掉的辅助线
DRAFT_MARKS = (
    "（草图）", "(草图)", "（待补）", "(待补)", "（猜）", "(猜)",
    "（占位）", "(占位)", "（临时）", "(临时)", "（未核实）", "(未核实)", "TBD", "??",
)

FIELD_DID = "做了什么："
FIELD_CHAT = "聊了什么："
FIELD_STOP = "停在哪："
MARK_MISSING = "AXIS-MISSING 这段没写轴（叫醒模型也没成功）"


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            # 别人（PowerShell 等）写过的文件可能带 BOM，第一行会匹配不中
            return f.read().lstrip("\ufeff")
    except (FileNotFoundError, OSError):
        return ""


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def paths(cwd, day):
    return {
        "seg": os.path.join(cwd, ".dsh-switchman", "axis-work", "segments", day + ".md"),
        "day": os.path.join(cwd, "记忆", "轴", day + ".md"),
        "main": os.path.join(cwd, "记忆", "轴.md"),
    }


def sid8(session):
    s = (session or "").replace("session-", "")
    return (s[:8] or "unknown").lower()


def now_hms():
    return datetime.datetime.now().strftime("%H:%M:%S")


def parse_fields(rest):
    """'做了什么：…｜聊了什么：…｜停在哪：…｜用量：…' → dict。"""
    out = {}
    for part in re.split(r"[｜|]", rest):
        part = part.strip()
        for name, key in ((FIELD_DID, "did"), (FIELD_CHAT, "chat"), (FIELD_STOP, "stop")):
            if part.startswith(name):
                out[key] = part[len(name):].strip()
    return out


def clean(text):
    for mark in DRAFT_MARKS:
        text = text.replace(mark, "")
    return re.sub(r"\s{2,}", " ", text).strip(" ｜|")


def read_lines(path):
    return [l.rstrip("\n") for l in read_text(path).splitlines() if l.strip()]


def is_draft(m):
    """这一行还是草图：没止时间 / 没停在哪 / 带草稿记号。"""
    if m is None:
        return True
    end = m.group(2)
    if end in ("", "??"):
        return True
    if not parse_fields(m.group(4)).get("stop"):
        return True
    return any(mark in m.group(4) for mark in DRAFT_MARKS)


def to_sec(text):
    parts = [int(x) for x in text.split(":")[:3]]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def current_start(lines, sid, now_sec=None):
    """本段起点：最后一行还是本会话的「未收尾」状态 → 它的起点；否则取已有最大「止」。

    未收尾有两种：带草图记号/缺字段；或者刚写完（12 分钟内）——模型忘了写草图记号时，
    靠这条兜住，避免同一段被写成两根（木木第 4 条）。"""
    if lines:
        m = RE_LINE.match(lines[-1])
        if m and m.group(3) == sid:
            if is_draft(m):
                return m.group(1)
            end = m.group(2)
            if end not in ("", "??"):
                if now_sec is None:
                    now_sec = to_sec(now_hms())
                gap = now_sec - to_sec(end)
                if 0 <= gap <= 12 * 60:
                    return m.group(1)
    best = "00:00"
    for line in lines:
        m = RE_LINE.match(line)
        if m and m.group(2) not in ("", "??"):
            best = max(best, m.group(2)[:5])
    return best


def find_key(lines, start, sid):
    """按「起点时间 + 会话号」认领，返回 (index, match)。"""
    for i, line in enumerate(lines):
        m = RE_LINE.match(line)
        if m and m.group(1) == start and m.group(3) == sid:
            return i, m
    return -1, None


def upsert(seg_path, line, start, sid):
    """同一段只占一行：认领到就覆盖那一行，没认领到才追加。"""
    lines = read_lines(seg_path)
    i, _ = find_key(lines, start, sid)
    if i >= 0:
        lines[i] = line
    else:
        lines.append(line)
    write_text(seg_path, "\n".join(lines) + "\n")


def build_line(start, end, sid, fields, used):
    head = "- %s-%s [%s]" % (start, end, sid)
    parts = []
    did, chat, stop = clean(fields.get("did", "")), clean(fields.get("chat", "")), clean(fields.get("stop", ""))
    if did:
        parts.append(FIELD_DID + did)
    if chat:
        parts.append(FIELD_CHAT + chat)
    if stop:
        parts.append(FIELD_STOP + stop)
    if used:
        parts.append("用量：~%s tokens" % used)
    return head + (" " + "｜".join(parts) if parts else "")


def cmd_sanitize(cwd, session, used):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    p = paths(cwd, day)
    lines = read_lines(p["seg"])
    start = current_start(lines, sid)
    i, m = find_key(lines, start, sid)
    if m is None:
        upsert(p["seg"], "- %s-?? [%s]" % (start, sid), start, sid)
        print("SANITIZE new start=%s" % start)
        return 0
    line = build_line(start, now_hms(), sid, parse_fields(m.group(4)), used)
    upsert(p["seg"], line, start, sid)
    print("SANITIZE ok start=%s stop=%s" % (start, "yes" if parse_fields(m.group(4)).get("stop") else "no"))
    return 0


def cmd_check(cwd, session):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    p = paths(cwd, day)
    lines = read_lines(p["seg"])
    start = current_start(lines, sid)
    i, m = find_key(lines, start, sid)
    if m is None:
        print("MISSING no-segment start=%s" % start)
        return 1
    if m.group(2) in ("", "??"):
        print("INCOMPLETE no-end")
        return 1
    if not parse_fields(m.group(4)).get("stop"):
        print("INCOMPLETE no-stop")
        return 1
    dirty = [k for k in DRAFT_MARKS if k in m.group(4)]
    if dirty:
        print("INCOMPLETE draft-marks=%s" % ",".join(dirty))
        return 1
    print("COMPLETE start=%s end=%s" % (start, m.group(2)))
    return 0


def cmd_land(cwd, session):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    p = paths(cwd, day)
    seg = read_lines(p["seg"])
    start = current_start(seg, sid)
    i, m = find_key(seg, start, sid)
    if m is None:
        print("LAND skip no-segment")
        return 0
    line = seg[i]
    # 按天文件：只取轴行（不要把头部的标题、「N 段」说明当内容），整行按 key 覆盖
    rows = [l for l in read_lines(p["day"]) if RE_LINE.match(l)]
    hit = -1
    for j, row in enumerate(rows):
        mm = RE_LINE.match(row)
        if mm and mm.group(1) == start and mm.group(3) == sid:
            hit = j
            break
    if hit >= 0:
        rows[hit] = line
    else:
        rows.append(line)
    head = "# 轴 · %s\n\n%d 段。一段 = 上一次压缩到这一次压缩之间。\n\n" % (day, len(rows))
    write_text(p["day"], head + "\n".join(rows) + "\n")
    # 主轴：今天那节在末尾就覆盖/追加，没有这节就先起一节
    mtext = read_text(p["main"])
    mrows = mtext.splitlines()
    hit = -1
    for j, row in enumerate(mrows):
        mm = RE_LINE.match(row)
        if mm and mm.group(1) == start and mm.group(3) == sid:
            hit = j
            break
    if hit >= 0:
        mrows[hit] = line
    elif ("## " + day) in mtext:
        mrows.append(line)
    else:
        mrows += ["", "## " + day, "", line]
    write_text(p["main"], "\n".join(mrows).rstrip("\n") + "\n")
    print("LAND ok start=%s" % start)
    return 0


def cmd_mark_missing(cwd, session):
    day = datetime.date.today().isoformat()
    sid = sid8(session)
    p = paths(cwd, day)
    lines = read_lines(p["seg"])
    start = current_start(lines, sid)
    upsert(p["seg"], "- %s-%s [%s] %s" % (start, now_hms(), sid, MARK_MISSING), start, sid)
    print("MARK %s" % MARK_MISSING)
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="轴：收拾草图 / 判齐 / 铺盘 / 记号")
    ap.add_argument("cmd", choices=["sanitize", "check", "land", "mark-missing"])
    ap.add_argument("--cwd", required=True)
    ap.add_argument("--session", default="")
    ap.add_argument("--used", default="")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "sanitize":
            return cmd_sanitize(a.cwd, a.session, a.used)
        if a.cmd == "check":
            return cmd_check(a.cwd, a.session)
        if a.cmd == "land":
            return cmd_land(a.cwd, a.session)
        return cmd_mark_missing(a.cwd, a.session)
    except Exception as e:  # noqa: BLE001 —— 轴出问题绝不挡住压缩
        print("AXIS-FAIL %s: %s" % (type(e).__name__, e))
        return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
