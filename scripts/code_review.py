#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""代码复审：确定性检查 + 模型判读（默认智谱 glm-5.3-flash，可选本机 LM Studio）。

设计原则（木木 2026-10-31 定的第四条规矩）：
- 机器能确定的事（行尾、BOM、括号配对、嵌套深度、非 ASCII）由本脚本直接算，
  不交给模型猜；
- 模型只负责「这些数字意味着什么、还有哪些肉眼看不出的坑」，它给的是线索，
  不是结论；
- 模型不可用 / 超时 / 返回空 → 明确报错，绝不假装审过。

用法：
    python code_review.py <脚本路径> [--error 报错文件] [--provider zhipu|local] [--model 模型名]

输出：屏幕上给结论，同时落一份到 .dsh-switchman/review/<时间戳>.md
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

LM_STUDIO = "http://127.0.0.1:1234/v1/chat/completions"
DEFAULT_MODEL = "qwen2.5-3b-instruct"

# 智谱（云端，木木 2026-10-31 定：有鸡蛋先吃鸡蛋；本机 local 永远是退路）
ZHIPU_API = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
ZHIPU_MODEL = "glm-5.3-flash"
ZHIPU_TIMEOUT = 300
# 命门：不加这句，5.3 系会把 max_tokens 全烧在思考上，正文一个字都不吐
ZHIPU_EXTRA = {"reasoning_effort": "low"}
KEY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "secrets", "zhipu.key")
MAX_CODE_CHARS = 14000
TIMEOUT = 180

HERE = os.path.dirname(os.path.abspath(__file__))
REVIEW_DIR = os.path.join(os.path.dirname(HERE), "review")


def read_text(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def deterministic_checks(path: str, raw: bytes) -> list[str]:
    """能机器确定的毛病，全部在这一层算死。"""
    facts: list[str] = []
    name = os.path.basename(path).lower()

    # 1) BOM
    if raw.startswith(b"\xef\xbb\xbf"):
        facts.append("文件带 UTF-8 BOM（EF BB BF）。.cmd 带 BOM 会让第一行变成乱码命令；.ps1 反而需要 BOM 才能正确读中文。")
    elif raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        facts.append("文件是 UTF-16 编码，Windows 命令行工具多半读不了。")

    # 2) 行尾
    crlf = raw.count(b"\r\n")
    lf_only = raw.count(b"\n") - crlf
    if lf_only > 0 and crlf > 0:
        facts.append("行尾混用：CRLF %d 行、单独 LF %d 行。混用最容易让 cmd 解析错位。" % (crlf, lf_only))
    elif lf_only > 0:
        facts.append("全部行尾都是单独 LF（%d 行），没有 CRLF。.cmd/.bat 在这种文件上会解析错，典型症状是窗口一闪就没。" % lf_only)

    # 3) .cmd 里的非 ASCII
    if name.endswith((".cmd", ".bat")):
        non_ascii = sorted({ch for ch in raw.decode("utf-8", "replace") if ord(ch) > 127})
        if non_ascii:
            sample = "".join(non_ascii[:12])
            facts.append(".cmd 里出现了非 ASCII 字符（共 %d 种，例如：%s）。在没先 chcp 的情况下，这些字符按 GBK 解码会把命令行拆碎。" % (len(non_ascii), sample))

    text = raw.decode("utf-8", "replace")

    # 4) 括号配对粗查
    for open_ch, close_ch, label in (("(", ")", "圆括号"), ("{", "}", "花括号")):
        if text.count(open_ch) != text.count(close_ch):
            facts.append("%s不配对：%s %d 个、%s %d 个。" % (label, open_ch, text.count(open_ch), close_ch, text.count(close_ch)))

    # 5) PowerShell 嵌套深度粗查（if/foreach/function 的块深度）
    depth = 0
    max_depth = 0
    in_here = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("@'") or stripped.startswith('@"'):
            in_here = True
        if in_here:
            if stripped in ("'@", '"@'):
                in_here = False
            continue
        if re.match(r"^(if|foreach|for|while|switch|function|try)\b", stripped) and "{" in stripped:
            depth += 1
            max_depth = max(max_depth, depth)
        if stripped == "}":
            depth = max(0, depth - 1)
    if max_depth >= 3:
        facts.append("PowerShell 块嵌套最深到 %d 层（if/foreach/function 累计）。超过两层就该考虑提前退出拆开。" % max_depth)

    # 6) 单行长度（一行塞太多是引号打架的源头）
    longest = 0
    longest_no = 0
    for idx, line in enumerate(text.splitlines(), 1):
        if len(line) > longest:
            longest = len(line)
            longest_no = idx
    if longest > 400:
        facts.append("第 %d 行长度 %d 字符。单行压这么长，引号和括号很难对。" % (longest_no, longest))
    return facts


def scrub(text: str) -> str:
    """出门前抹掉本机身份：工作区绝对路径、用户目录、机器名。

    云端模型不需要知道木木的 Windows 账号叫什么，也不需要知道我装在哪。
    """
    if not text:
        return text
    out = re.sub(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/:*?\"<>|\s]+", "%USERPROFILE%", text, flags=re.IGNORECASE)
    out = re.sub(r"[\\/]+Documents[\\/]+deepseek-harness[\\/]+default-workspace",
                 "<workspace>", out, flags=re.IGNORECASE)
    out = re.sub(r"[A-Za-z]:[\\/]+大肥鱼之家", "<私密目录>", out)
    # 兜底：任何长得像智谱密钥的串（32 位 hex + 点 + secret）一律抹掉
    out = re.sub(r"[0-9a-fA-F]{32}\.[A-Za-z0-9]{8,}", "<密钥已抹掉>", out)
    return out


def key_guard(text: str) -> None:
    """出门前最后一道闸：文本里只要出现当前密钥，直接拒绝发送。

    密钥是木木的「小尾巴」，被揪住就麻烦了。宁可这一轮不发，也不能带出去。
    """
    try:
        key = load_zhipu_key()
    except Exception:  # noqa: BLE001  读不到密钥就交给后面的正常报错
        return
    if key and key in text:
        raise RuntimeError("待发文本里出现了智谱密钥，已拒绝发送。先把密钥从那段文字里删掉再跑。")


def load_zhipu_key() -> str:
    """密钥只落盘、只进请求头，绝不打印。"""
    path = os.path.abspath(KEY_PATH)
    if not os.path.isfile(path):
        raise RuntimeError("找不到智谱密钥文件：%s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        key = fh.read().strip()
    if not key:
        raise RuntimeError("智谱密钥文件是空的：%s" % path)
    return key


def call_model(provider: str, model: str, code: str, facts: list[str], error_text: str) -> tuple[str, str]:
    """返回 (模型原文, 用量说明)。拿不到正文就抛异常，绝不返回空字符串冒充审过。"""
    # 先拦原始文本：脱敏会静默抹掉密钥，那不等于安全，这里要响亮地拒绝
    key_guard(code + error_text)
    system = (
        "你是给 PowerShell / 批处理脚本挑毛病的审稿人。只说你从代码里看得到的东西，"
        "不许编。输出格式：先一句总结论（有没有发现真问题），然后逐条列，每条写明行号和证据；"
        "没发现就明确说没发现。不要重写整个脚本，不要客套。"
        "\n注意：脚本里的 %USERPROFILE% 和 <workspace> 是我把本机真实路径替换成的占位符，"
        "不是脚本缺陷，不要当成问题报出来。"
    )
    user = "下面是要审的脚本。\n\n【机器已经算出的确定事实】\n"
    user += "\n".join("- " + f for f in facts) if facts else "（没有异常）"
    user += "\n\n【脚本原文】\n```\n" + scrub(code) + "\n```\n"
    if error_text.strip():
        user += "\n【运行时出现的报错】\n```\n" + scrub(error_text.strip()[:4000]) + "\n```\n"
    user += "\n请判断：这个脚本会不会跑不起来、或者跑起来行为不对？给出具体行号和原因。"

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    key_guard(system + user)
    body = {"model": model, "temperature": 0.1, "messages": messages}

    if provider == "zhipu":
        url = ZHIPU_API
        timeout = ZHIPU_TIMEOUT
        body.update(ZHIPU_EXTRA)
        body["max_tokens"] = 2600
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer " + load_zhipu_key(),
        }
    else:
        url = LM_STUDIO
        timeout = TIMEOUT
        body["max_tokens"] = 900
        headers = {"Content-Type": "application/json"}

    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")

    try:
        data = json.loads(raw)
        msg = data["choices"][0]["message"]
    except (ValueError, KeyError, IndexError):
        raise RuntimeError("接口回来的不是预期结构：%s" % raw[:400])

    usage = data.get("usage") or {}
    reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
    meta = "completion %s 字 / 思考 %s 字" % (usage.get("completion_tokens", "?"), len(reasoning))
    content = (msg.get("content") or "").strip()
    if not content:
        raise RuntimeError("模型正文是空的（%s，max_tokens 大概被思考吃光了）" % meta)
    return content, meta


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("script")
    parser.add_argument("--error", default=None, help="运行时报错文本所在文件")
    parser.add_argument("--provider", default="zhipu", choices=["zhipu", "local"],
                        help="zhipu=云端智谱（默认），local=本机 LM Studio")
    parser.add_argument("--model", default=None, help="模型名；不填按 provider 取默认")
    args = parser.parse_args()

    if args.provider == "zhipu":
        model = args.model or ZHIPU_MODEL
        where = "智谱云 %s" % model
    else:
        model = args.model or DEFAULT_MODEL
        where = "本机 LM Studio %s" % model

    if not os.path.isfile(args.script):
        print("找不到脚本：%s" % args.script)
        return 1

    raw = read_text(args.script)
    code = raw.decode("utf-8", "replace")
    if len(code) > MAX_CODE_CHARS:
        code = code[:MAX_CODE_CHARS] + "\n…（后面截断，太长）"

    error_text = ""
    if args.error:
        if not os.path.isfile(args.error):
            print("找不到报错文件：%s" % args.error)
            return 1
        error_text = read_text(args.error).decode("utf-8", "replace")

    facts = deterministic_checks(args.script, raw)

    print("=" * 60)
    print("复审：%s" % args.script)
    print("机器算出来的确定事实：")
    if facts:
        for item in facts:
            print("  · " + item)
    else:
        print("  · 没查出确定的毛病（行尾、编码、括号、嵌套都正常）")

    verdict = ""
    meta = ""
    model_error = ""
    try:
        verdict, meta = call_model(args.provider, model, code, facts, error_text)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:  # noqa: BLE001  拿不到响应体也不该盖住状态码
            detail = ""
        model_error = "%s 回了 HTTP %s%s" % (where, exc.code, ("：" + detail) if detail else "")
    except urllib.error.URLError as exc:
        model_error = "连不上 %s：%s" % (where, exc)
    except Exception as exc:  # noqa: BLE001  模型这趟出问题必须原样报出来
        model_error = "%s 这一趟没成：%s: %s" % (where, type(exc).__name__, exc)

    print("")
    if model_error:
        print("【模型没干活】" + model_error)
        print("这不是「审过了」，是没审成。按木木的规矩：明说，不偷偷换个模型糊过去。")
        if args.provider == "zhipu":
            print("（鸡蛋没了不耽误吃饭：加 --provider local 换回本机那个。）")
    else:
        print("【%s 的看法】（%s）" % (where, meta))
        print(verdict)

    os.makedirs(REVIEW_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = os.path.join(REVIEW_DIR, "review-%s.md" % stamp)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("# 复审 %s\n\n- 时间：%s\n- 模型：%s\n- 对象：%s\n\n## 确定事实\n\n" % (stamp, datetime.datetime.now(), where, args.script))
        fh.write(("\n".join("- " + f for f in facts) if facts else "- 无异常") + "\n\n")
        fh.write("## 模型看法\n\n" + ((verdict + "\n\n> 用量：" + meta) if verdict else "（没审成：" + model_error + "）") + "\n")
    print("")
    print("底稿：%s" % out)
    return 0 if not model_error else 2


if __name__ == "__main__":
    sys.exit(main())
