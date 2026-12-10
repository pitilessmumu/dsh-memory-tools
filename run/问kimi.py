# -*- coding: utf-8 -*-
"""问 Kimi（月之暗面）：把一段问题连同几份文件一起递过去，拿回正文。

为什么要有这个：DSH 的子代理模型授权是按会话定死的，新接的外援在旧会话里派不出去
（2026-11-26 实测两次都被拒）。木木不想为这件事换壳，所以走这条直连的路——我写好料、
它出方案，我复核。

用法：
    python 问kimi.py --问 "这段代码有什么问题" --带 某文件.py
    python 问kimi.py --问 "..." --模型 kimi-k3.1-pro --轮上限 90
    python 问kimi.py --问 "..." --出 .dsh-switchman\\work\\kimi\\答复.md

约定：
  · key 只从环境变量 MOONSHOT_API_KEY 读，**不接受命令行传 key**（2026-11-26 那把就是这么
    进了会话日志的，别再犯）。
  · 带进去的文件只读，不改；每份超过 200000 字符直接拒（防止把整仓塞进去）。
  · 只调一次 chat/completions，不流式、不重试花活；失败把状态码和原文打出来。
退出码：0 拿到正文；1 调不通；2 参数不对。
"""
import argparse
import io
import json
import os
import sys
import urllib.error
import urllib.request

接口 = "https://api.moonshot.cn/v1/chat/completions"
默认模型 = "kimi-k3"
单词上限 = 200000


def 读键():
    k = (os.environ.get("MOONSHOT_API_KEY") or "").strip()
    if not k:
        sys.exit("没有 MOONSHOT_API_KEY——key 只从环境变量读，不在命令行里传。")
    return k


def 读文(路径):
    """按顺序试几种编码读：PowerShell 的 `>` 重定向会产出 UTF-16 带 BOM，别让它卡住。"""
    for 编码 in ("utf-8-sig", "utf-16", "gbk"):
        try:
            with io.open(路径, encoding=编码) as f:
                return f.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise SystemExit("读不了 %s：utf-8 / utf-16 / gbk 都不认" % 路径)


def 拼料(问, 文件们):
    段们 = [问.strip()]
    for p in 文件们:
        文 = 读文(p)
        if len(文) > 单词上限:
            sys.exit("%s 有 %d 字符，超过 %d，先裁再递" % (p, len(文), 单词上限))
        段们.append("\n\n===== 文件：%s =====\n%s" % (p, 文))
    return "\n".join(段们)


def 问(题, 模型, 上限, 系统):
    """发一次，走流式。

    2026-11-26 实测：非流式遇到长思考会被服务端掐断（RemoteDisconnected「对端没回就关了」），
    短问题又没事。所以一律 stream=true，边收边攒——连接一直在动，不会被当成空闲掐掉。
    返回 {"正文": str, "用量": dict}。
    """
    体 = {
        "model": 模型,
        "messages": ([{"role": "system", "content": 系统}] if 系统 else [])
        + [{"role": "user", "content": 题}],
        # 不带 temperature：K3 这类模型只认 1（实测 0.3 直接 400），交给服务端默认。
        "max_tokens": 上限,
        "stream": True,
        # 有的厂商要在流式里显式要一次用量才给；不给就当没有，不报错。
        "stream_options": {"include_usage": True},
    }
    请 = urllib.request.Request(
        接口,
        data=json.dumps(体, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": "Bearer " + 读键(),
        },
        method="POST",
    )
    正, 思, 用量, 末因 = [], [], {}, ""
    try:
        with urllib.request.urlopen(请, timeout=600) as 回:
            for 行 in 回:
                文 = 行.decode("utf-8", "replace").strip()
                if not 文 or not 文.startswith("data:"):
                    continue
                载 = 文[5:].strip()
                if 载 == "[DONE]":
                    break
                try:
                    包 = json.loads(载)
                except ValueError:
                    continue
                if 包.get("usage"):
                    用量 = 包["usage"]
                for 选 in 包.get("choices") or []:
                    if 选.get("finish_reason"):
                        末因 = 选["finish_reason"]
                    角 = 选.get("delta") or {}
                    if 角.get("content"):
                        正.append(角["content"])
                    # 思考型模型会先吐 reasoning_content：正文没出来时拿它兜底，
                    # 并且说明「这是思考，不是交付物」（2026-11-26：上限 12000 全被思考吃光）。
                    if 角.get("reasoning_content"):
                        思.append(角["reasoning_content"])
    except urllib.error.HTTPError as e:
        详 = e.read().decode("utf-8", "replace")[:2000]
        sys.exit("调用失败 HTTP %s：%s" % (e.code, 详))
    except urllib.error.URLError as e:
        sys.exit("连不上：%s" % e.reason)
    正文 = "".join(正).strip()
    if not 正文 and 思:
        正文 = "（下面是思考过程——正文没吐出来，多半是 max_tokens 被思考吃光，finish=%s）\n\n%s" % (
            末因 or "?",
            "".join(思).strip(),
        )
    return {"正文": 正文, "用量": 用量, "末因": 末因}


def main():
    爪 = argparse.ArgumentParser(add_help=True, description="问 Kimi：一段问题 + 几份文件")
    爪.add_argument("--问", required=True, dest="问", help="要问的话")
    爪.add_argument("--带", nargs="*", default=[], dest="带", help="一并递过去的文件（只读）")
    爪.add_argument("--模型", default=默认模型, dest="模型")
    爪.add_argument("--轮上限", type=int, default=32000, dest="上限", help="回复 token 上限（K3 是思考型，给小了全被思考吃光）")
    爪.add_argument("--系统", default="", dest="系统", help="可选的系统提示")
    爪.add_argument("--出", default="", dest="出", help="把正文另存到这个文件")
    参 = 爪.parse_args()

    题 = 拼料(参.问, 参.带)
    得 = 问(题, 参.模型, 参.上限, 参.系统)
    正 = 得["正文"]
    用量 = 得["用量"] or {}
    if not 正:
        sys.exit("回了空正文（流式里一句 content 都没收到）")
    if 参.出:
        目录 = os.path.dirname(os.path.abspath(参.出))
        if 目录:
            os.makedirs(目录, exist_ok=True)
        with io.open(参.出, "w", encoding="utf-8", newline="\n") as f:
            f.write(正 + "\n")
    print(正)
    # 用量走 stdout：走 stderr 会被 PowerShell 当成报错噪音，整条命令看着像失败（实测过）。
    print(
        "\n--- 用量：prompt %s / completion %s / 合计 %s（%s）"
        % (
            用量.get("prompt_tokens", "?"),
            用量.get("completion_tokens", "?"),
            用量.get("total_tokens", "?"),
            参.模型,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
