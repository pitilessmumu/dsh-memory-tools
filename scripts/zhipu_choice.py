"""智谱复审模型选型测试：同一道题，三种配置，比输出质量和耗时。

只读，只写日志。结果 zhipu_choice.log（UTF-8）。
"""
import json
import os
import time
import urllib.error
import urllib.request

BASE = "https://open.bigmodel.cn/api/paas/v4"
HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(HERE, "..", "secrets", "zhipu.key")
LOG = os.path.join(HERE, "zhipu_choice.log")

PROMPT = """你是严格的代码复审员。下面是一段 Windows 上的 PowerShell 脚本和它的真实表现。
请只指出你确定的问题，不确定的不要编。按「问题 / 为什么 / 怎么改」三行一条来写。

--- 脚本 start.ps1 ---
$ErrorActionPreference = "Stop"
if (Test-Path -Path "C:\\1user\\Desktop\\logs") { if ($args.Count -gt 0) { if ($args[0] -eq "-clean") { Get-ChildItem "C:\\1user\\Desktop\\logs" | Remove-Item -Force -Recurse | Out-Null } else { Write-Host "参数不对" } } else { Write-Host "没有参数" } }
$files = Get-ChildItem "C:\\1user\\Desktop\\logs" -Filter *.log
foreach ($f in $files) { $c = Get-Content $f.FullName; $n = $c.Count; if ($n -gt 100) { Write-Host "$($f.Name) 太长" } }

--- 真实表现 ---
在桌面双击 start.cmd（内容是 powershell -File start.ps1 -clean）运行时，黑窗口一闪就没了，
什么都看不到，也没清理掉任何东西。直接手动跑没问题。
"""


def key():
    with open(KEY_FILE, "r", encoding="utf-8-sig") as f:
        return f.read().strip()


def call(model, thinking=None, max_tokens=1200):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": max_tokens,
        "temperature": 0.2,
    }
    if thinking:
        payload["thinking"] = {"type": thinking}
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/chat/completions",
        data=body,
        headers={"Authorization": "Bearer " + key(), "Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
            msg = j["choices"][0]["message"]
            return {
                "ok": True,
                "ms": int((time.time() - t0) * 1000),
                "text": (msg.get("content") or "").strip(),
                "reasoning": (msg.get("reasoning_content") or "").strip(),
                "usage": j.get("usage", {}),
            }
    except urllib.error.HTTPError as e:
        return {"ok": False, "ms": int((time.time() - t0) * 1000), "text": "",
                "reasoning": "", "usage": {},
                "err": e.read().decode("utf-8", "replace")[:300]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "ms": int((time.time() - t0) * 1000), "text": "",
                "reasoning": "", "usage": {}, "err": "%s: %s" % (type(e).__name__, e)}


CASES = [
    ("glm-5.3", "enabled", 8000),
]


def main():
    lines = []
    for model, thinking, mx in CASES:
        r = call(model, thinking, mx)
        tag = "%s/thinking=%s/max=%d" % (model, thinking, mx)
        if not r["ok"]:
            lines.append("=== %s\nFAIL %s" % (tag, r.get("err")))
            continue
        u = r["usage"]
        rt = u.get("completion_tokens_details", {}).get("reasoning_tokens", 0)
        lines.append(
            "=== %s\nms=%d prompt=%s completion=%s reasoning=%s\n--- text ---\n%s\n--- reasoning_head ---\n%s"
            % (tag, r["ms"], u.get("prompt_tokens"), u.get("completion_tokens"), rt,
               r["text"][:1500], r["reasoning"][:200])
        )
    with open(LOG, "w", encoding="utf-8") as f:
        f.write("\n\n".join(lines) + "\n")
    print("log=%s" % LOG)
    for model, thinking, mx in CASES:
        print("%s/thinking=%s" % (model, thinking))


if __name__ == "__main__":
    main()
