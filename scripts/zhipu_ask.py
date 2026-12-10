#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""给智谱派活的通用通道（木木 2026-10-31 拍板：别的活也能交给智谱）。

用法：
    python zhipu_ask.py --prompt "问题"
    python zhipu_ask.py --file 长文.txt --sys "你是资料整理员" --max 4000

    --model   glm-5.3-flash（默认，1500 万免费包） / glm-5.3-flashx / glm-5.3（贵）
    --out     结果另存到这个路径（不填就自动落到 .dsh-switchman/zhipu/out/）

定位（木木 2026-10-31 定，同一天又补了一句）：自家大米是真大米，这是领来的免费鸡蛋。
顺序是有鸡蛋先吃鸡蛋——能白干的活先让它干，省下自家大米；但自家大米不是禁食的，该吃就吃，别为省额度把事办砸。
退路建在本机：这个通道哪天没了（到期、涨价、封号），用到它的地方都得能退回来跑，只是差一点，不是瘫掉。

三条纪律：
- 密钥只从 secrets/zhipu.key 读，只进请求头，绝不打印、绝不写日志。
- 拿不到正文就报错，不返回空字符串冒充答过。
- 每次调用记一行用量到 zhipu/usage.log，11-30 到期的包别白烧。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
DEFAULT_MODEL = "glm-5.3-flash"
TIMEOUT = 300
# 命门：5.3 系强制思考，不加这句正文会被思考吃光
EXTRA = {"reasoning_effort": "low"}
MAX_INPUT_CHARS = 120000

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KEY_PATH = os.path.join(ROOT, "secrets", "zhipu.key")
OUT_DIR = os.path.join(ROOT, "zhipu", "out")
USAGE_LOG = os.path.join(ROOT, "zhipu", "usage.log")


def load_key() -> str:
    path = os.path.abspath(KEY_PATH)
    if not os.path.isfile(path):
        raise RuntimeError("找不到智谱密钥文件：%s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        key = fh.read().strip()
    if not key:
        raise RuntimeError("智谱密钥文件是空的：%s" % path)
    return key


def scrub(text: str) -> str:
    """出门前抹掉本机身份：用户目录、工作区路径、私密目录。"""
    if not text:
        return text
    out = re.sub(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/:*?\"<>|\s]+", "%USERPROFILE%", text, flags=re.IGNORECASE)
    out = re.sub(r"[\\/]+Documents[\\/]+deepseek-harness[\\/]+default-workspace",
                 "<workspace>", out, flags=re.IGNORECASE)
    out = re.sub(r"[A-Za-z]:[\\/]+大肥鱼之家", "<私密目录>", out)
    # 兜底：任何长得像智谱密钥的串一律抹掉
    out = re.sub(r"[0-9a-fA-F]{32}\.[A-Za-z0-9]{8,}", "<密钥已抹掉>", out)
    return out


def key_guard(text: str) -> None:
    """出门前最后一道闸：文本里只要出现当前密钥，直接拒绝发送。"""
    try:
        key = load_key()
    except Exception:  # noqa: BLE001  读不到密钥就交给后面的正常报错
        return
    if key and key in text:
        raise RuntimeError("待发文本里出现了智谱密钥，已拒绝发送。先把密钥从那段文字里删掉再跑。")


def read_input(args) -> tuple[str, str]:
    """返回 (正文, 来源说明)。"""
    if args.file:
        path = os.path.abspath(args.file)
        if not os.path.isfile(path):
            raise RuntimeError("找不到输入文件：%s" % path)
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        source = os.path.basename(path)
    else:
        text = args.prompt or ""
        source = "命令行"
    text = text.strip()
    if not text:
        raise RuntimeError("没有输入：--prompt 和 --file 至少给一个")
    if len(text) > MAX_INPUT_CHARS:
        text = text[:MAX_INPUT_CHARS] + "\n…（后面截断，原文 %d 字）" % len(text)
    return text, source


def ask(model: str, system: str, user: str) -> tuple[str, dict, float]:
    key_guard(system + user)
    body = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 12000,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    body.update(EXTRA)
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        API,
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + load_key()},
    )
    started = time.time()
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        raw = resp.read().decode("utf-8", "replace")
    elapsed = time.time() - started

    try:
        data = json.loads(raw)
        msg = data["choices"][0]["message"]
    except (ValueError, KeyError, IndexError):
        raise RuntimeError("接口回来的不是预期结构：%s" % raw[:400])

    usage = data.get("usage") or {}
    reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
    content = (msg.get("content") or "").strip()
    if not content:
        raise RuntimeError("模型正文是空的（思考写了 %d 字，max_tokens 大概被吃光）" % len(reasoning))
    usage["reasoning_chars"] = len(reasoning)
    return content, usage, elapsed


def write_usage(model: str, usage: dict, elapsed: float, source: str) -> None:
    os.makedirs(os.path.dirname(USAGE_LOG), exist_ok=True)
    line = "%s\t%s\tprompt=%s\tcompletion=%s\t思考=%s\t%.1fs\t%s\n" % (
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        model,
        usage.get("prompt_tokens", "?"),
        usage.get("completion_tokens", "?"),
        usage.get("reasoning_chars", 0),
        elapsed,
        source,
    )
    with open(USAGE_LOG, "a", encoding="utf-8") as fh:
        fh.write(line)


def bail(args, msg: str) -> int:
    """失败只走一个出口；--json 时 stdout 只能是 JSON，给插件解析用。"""
    if args.json:
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
    else:
        print("【没答成】" + msg)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default=None)
    parser.add_argument("--file", default=None)
    parser.add_argument("--sys", default="你是靠谱的助手。直接给结论，不客套，不编。")
    parser.add_argument("--sysfile", default=None, help="系统提示词从文件读（长提示词用这个，避免命令行编码问题）")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", action="store_true", help="只往 stdout 打一行 JSON（给调用方解析）")
    args = parser.parse_args()

    try:
        user, source = read_input(args)
        system = args.sys
        if args.sysfile:
            with open(args.sysfile, "r", encoding="utf-8") as fh:
                system = fh.read().strip() or system
        key_guard(system + user)  # 先拦原始文本，脱敏抹掉不等于安全
        clean = scrub(user)
        dirty = user != clean
        if dirty:
            clean = "（提示：文中的 %USERPROFILE% 和 <workspace> 是本机真实路径的占位替换，不代表内容有错。）\n\n" + clean
        content, usage, elapsed = ask(args.model, scrub(system), clean)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:  # noqa: BLE001
            detail = ""
        return bail(args, "HTTP %s%s" % (exc.code, ("：" + detail) if detail else ""))
    except urllib.error.URLError as exc:
        return bail(args, "连不上智谱：%s" % exc)
    except Exception as exc:  # noqa: BLE001
        return bail(args, "%s: %s" % (type(exc).__name__, exc))

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or os.path.join(OUT_DIR, "zhipu-%s.md" % stamp)
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    head = "# 智谱 %s\n\n- 时间：%s\n- 输入来源：%s\n- prompt %s / completion %s / 思考 %s 字 / %.1f 秒\n\n" % (
        args.model,
        datetime.datetime.now(),
        source,
        usage.get("prompt_tokens", "?"),
        usage.get("completion_tokens", "?"),
        usage.get("reasoning_chars", 0),
        elapsed,
    )
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(head + content + "\n")

    write_usage(args.model, usage, elapsed, source)

    if args.json:
        print(json.dumps({
            "ok": True,
            "text": content,
            "model": args.model,
            "usage": usage,
            "elapsed": round(elapsed, 1),
            "scrubbed": dirty,
            "out": out,
        }, ensure_ascii=False))
        return 0

    if dirty:
        print("（出门前脱敏了：本机路径换成了占位符）")
    print(content)
    print("")
    print("用量：prompt %s / completion %s / %.1f 秒" % (
        usage.get("prompt_tokens", "?"), usage.get("completion_tokens", "?"), elapsed))
    print("底稿：%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
