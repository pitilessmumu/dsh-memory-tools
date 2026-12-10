"""快速判定：GLM-5.3 在普通任务上到底能不能出正文。

只读，只写日志 zhipu_quick.log。
"""
import json
import os
import time
import urllib.error
import urllib.request

BASE = "https://open.bigmodel.cn/api/paas/v4"
HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(HERE, "..", "secrets", "zhipu.key")
LOG = os.path.join(HERE, "zhipu_quick.log")

PROMPT = "用两句中文说明 PowerShell 里 $ErrorActionPreference 是干什么的。"


def key():
    with open(KEY_FILE, "r", encoding="utf-8-sig") as f:
        return f.read().strip()


def call(model, mx, extra=None):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": mx,
        "temperature": 0.2,
    }
    if extra:
        payload.update(extra)
    req = urllib.request.Request(
        BASE + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + key(), "Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
            c = j["choices"][0]
            return {"ok": True, "ms": int((time.time() - t0) * 1000),
                    "finish": c.get("finish_reason"),
                    "text": (c["message"].get("content") or "").strip(),
                    "reasoning": (c["message"].get("reasoning_content") or "").strip(),
                    "usage": j.get("usage", {})}
    except urllib.error.HTTPError as e:
        return {"ok": False, "ms": int((time.time() - t0) * 1000),
                "err": e.read().decode("utf-8", "replace")[:300]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "ms": int((time.time() - t0) * 1000),
                "err": "%s: %s" % (type(e).__name__, e)}


CASES = [
    ("glm-5.3", 1000, {"thinking": {"type": "enabled"}}),
    ("glm-5.3", 1000, {"thinking": {"type": "enabled", "effort": "low"}}),
    ("glm-5.3", 1000, {"thinking": {"type": "enabled"}, "reasoning_effort": "low"}),
]


def main():
    lines = []
    for model, mx, extra in CASES:
        r = call(model, mx, extra)
        tag = "%s mx=%d extra=%s" % (model, mx, extra)
        if not r["ok"]:
            lines.append("=== %s\nFAIL %s" % (tag, r.get("err")))
            continue
        u = r["usage"]
        rt = u.get("completion_tokens_details", {}).get("reasoning_tokens", 0)
        lines.append("=== %s\nms=%d finish=%s prompt=%s completion=%s reasoning=%s\ntext=%r\nreasoning_head=%r"
                     % (tag, r["ms"], r["finish"], u.get("prompt_tokens"),
                        u.get("completion_tokens"), rt, r["text"][:400], r["reasoning"][:120]))
    with open(LOG, "w", encoding="utf-8") as f:
        f.write("\n\n".join(lines) + "\n")
    with open(LOG, "r", encoding="utf-8") as f:
        print(f.read())


if __name__ == "__main__":
    main()
