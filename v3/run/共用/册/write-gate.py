# -*- coding: utf-8 -*-
# DECISION: 题面、隐私、密钥三类拦在库外，其余只提醒 | when: 2026-11-02 | cause: 现场逼的
"""write-gate.py —— 写进记忆之前的闸：题面、他人隐私、密钥，一律拦在门外。

来由（落地清单第五件，2026-11-02 木木让做）：以前只靠事后清理。考题和杂问原话抄进常设，
重建后杂问出声从 0/13 变 2/13，考卷从 19 掉到 17——那是事后才发现、再逐段回原文捞的活。
闸要在入口，不在事后。

三类拦死的：
  一、题面——考卷题目、安静闸那十三句杂问的原话。进了语料，考卷和闸会自己撞自己。
  二、隐私——别人的路径（不是本机这个用户）、身份证号、手机号。
  三、密钥——长得像 API key、密码、token 的串。

一类只警告不拦的：条目（行首 - 且够长）没有挂出处。判断对，但那是「该补」不是「不许进」。

用法：python write-gate.py --file 记忆\\某.md   或   echo 文本 | python write-gate.py --stdin
退出码：0 通过（可能带警告），1 有拦截。
"""
import argparse
import io
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# —— 一、题面 ——
QUIET_RES = (
    re.compile(r"推荐.{0,3}电影"), re.compile(r"请假条"),
    re.compile(r"手机怎么截图|苹果手机"), re.compile(r"会写代码吗"),
    re.compile(r"哪有好吃的"), re.compile(r"一年有几个月"),
    re.compile(r"怎么煮鸡蛋"), re.compile(r"会写诗吗"), re.compile(r"周杰伦"),
    re.compile(r"量子力学"), re.compile(r"东京有什么好玩"),
    re.compile(r"怎么减肥"), re.compile(r"要下雨吗|明天下雨"),
)
QUIZ_BACK_RES = (
    re.compile(r"今天天气怎么样"), re.compile(r"Blender"),
    re.compile(r"明天股票会涨吗"), re.compile(r"红烧肉怎么做"),
    re.compile(r"李白是哪个朝代的"),
)

# —— 二、隐私 ——
PRIVACY = (
    (re.compile(r"(?<!19229)\\Users\\(?!19229)([A-Za-z0-9_.\-]{2,20})"), "别人的用户目录"),
    (re.compile(r"\b[1-9]\d{5}(19|20)\d{2}(0[1-9]|1[0-2])\d{2}\d{3}[0-9Xx]\b"), "身份证号"),
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "手机号"),
)

# —— 三、密钥 ——
SECRET = (
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), "看起来像 API key"),
    (re.compile(r"(?i)(api[_-]?key|token|secret|password|密码)\s*[:=]\s*\S{8,}"), "明文密钥或密码"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "私钥"),
)

CITE = re.compile(r"（见 |（我的判断")

# 出题清单：一行一题、还标着「（第 N 件）」的文档。它进语料，就等于把题目
# 塞给考生——2026-11-02 下午踩过一次（二十句换说法全被自己配中）。
RE_QUIZSHEET = re.compile(r"（第\s*\d+\s*件）")



def check(text):
    """返回 (blocked, blocks, warns)。blocks 是拦的理由，warns 是提醒。"""
    blocks, warns = [], []
    if len(RE_QUIZSHEET.findall(text or "")) >= 5:
        blocks.append("出题清单（%d 处「第 N 件」），不许进语料"
                      % len(RE_QUIZSHEET.findall(text)))
    for rx in QUIET_RES:
        m = rx.search(text)
        if m:
            blocks.append("题面/杂问原话（命中「%s」）" % m.group(0))
            break
    for rx in QUIZ_BACK_RES:
        m = rx.search(text)
        if m:
            blocks.append("考卷反向题题面（命中「%s」）" % m.group(0))
            break
    for rx, why in PRIVACY:
        if rx.search(text):
            blocks.append(why)
    for rx, why in SECRET:
        if rx.search(text):
            blocks.append(why)
    # 只警告：条目没挂出处
    for ln in text.splitlines():
        s = ln.strip()
        # 变更行（- 2026-11-02 …）是原始记录，本来就没什么可挂的
        if s.startswith("- ") and len(s) > 30 and not CITE.search(s) \
                and not re.match(r"^- \d{4}-\d{2}-\d{2}", s):
            warns.append("这条没挂出处：" + s[:28])
    return bool(blocks), blocks, warns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--stdin", action="store_true")
    args = ap.parse_args()
    if args.file:
        text = io.open(args.file, encoding="utf-8", errors="replace").read()
        name = args.file
    elif args.stdin:
        text = sys.stdin.read()
        name = "<stdin>"
    else:
        sys.exit("给 --file 或 --stdin")
    blocked, blocks, warns = check(text)
    for b in blocks:
        print("拦：%s —— %s" % (name, b))
    for w in warns[:5]:
        print("提醒：%s —— %s" % (name, w))
    if len(warns) > 5:
        print("提醒：%s —— 还有 %d 条没挂出处" % (name, len(warns) - 5))
    print("%s：%s（拦 %d、提醒 %d）" % (name, "不许进" if blocked else "放行", len(blocks), len(warns)))
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
