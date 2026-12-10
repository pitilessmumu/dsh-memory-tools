"""智谱 API 探针：确认 key 能用、哪些模型在、一轮复审大约花多少。

只读，不改任何配置。结果写 zhipu_probe.log（UTF-8），stdout 只给 ASV 摘要。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "https://open.bigmodel.cn/api/paas/v4"
HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(HERE, "..", "secrets", "zhipu.key")
LOG = os.path.join(HERE, "zhipu_probe.log")

# 候选模型名：新旧写法都试一遍，200 的就是能用的
CANDIDATES = [
    "glm-5.3-flash",
    "glm-5.3-flashx",
    "glm-4.7-flash",
    "glm-4-flash",
    "glm-4.5-flash",
    "glm-4-flash-250414",
]


def key():
    with open(KEY_FILE, "r", encoding="utf-8-sig") as f:
        return f.read().strip()


def call(model, prompt="只回两个字：在的", max_tokens=16):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0,
    }).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/chat/completions",
        data=body,
        headers={
            "Authorization": "Bearer " + key(),
            "Content-Type": "application/json",
        },
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8", "replace")
            return {"ok": True, "status": r.status, "ms": int((time.time() - t0) * 1000), "body": json.loads(raw)}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        return {"ok": False, "status": e.code, "ms": int((time.time() - t0) * 1000), "body": raw[:400]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "status": 0, "ms": int((time.time() - t0) * 1000), "body": "%s: %s" % (type(e).__name__, e)}


def main():
    out = []
    usable = []
    for m in CANDIDATES:
        r = call(m)
        if r["ok"]:
            txt = ""
            usage = {}
            try:
                txt = r["body"]["choices"][0]["message"]["content"]
                usage = r["body"].get("usage", {})
            except Exception:  # noqa: BLE001
                pass
            usable.append(m)
            out.append("OK   %-22s %4dms  reply=%r usage=%s" % (m, r["ms"], txt[:30], usage))
        else:
            out.append("FAIL %-22s %4dms  %s" % (m, r["ms"], str(r["body"])[:160]))

    out.append("")
    out.append("usable=%s" % ",".join(usable))

    # 拿一个能用的模型跑一次「接近真实复审」的请求，看 token 与耗时
    if usable:
        long_prompt = ("你是一名严格的代码复审员。下面是一段 PowerShell 脚本和它的报错。"
                       "请只指出确定的问题，不确定的不要编。\n\n--- 脚本 ---\n"
                       + ("param([string]$Path)\nif (Test-Path $Path) { Get-Content $Path | Measure-Object -Line }\n" * 40)
                       + "\n--- 报错 ---\n窗口一闪而过，退出码 1\n")
        r = call(usable[0], long_prompt, max_tokens=400)
        if r["ok"]:
            u = r["body"].get("usage", {})
            out.append("realistic_call model=%s ms=%d usage=%s" % (usable[0], r["ms"], u))
            out.append("reply_head=%r" % (str(r["body"]["choices"][0]["message"]["content"])[:200],))
        else:
            out.append("realistic_call FAIL %s" % (str(r["body"])[:200],))

    with open(LOG, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    # stdout 只要摘要，别把中文刷屏
    print("usable=%s" % ",".join(usable))
    print("log=%s" % LOG)


if __name__ == "__main__":
    main()
