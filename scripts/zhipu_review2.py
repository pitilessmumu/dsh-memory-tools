"""复审题 + reasoning_effort=low：看能不能在合理时间内出正文。

复用 zhipu_choice.py 里的 PROMPT / BASE / key()。只读，只写日志。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from zhipu_choice import BASE, PROMPT, key  # noqa: E402

LOG = os.path.join(HERE, "zhipu_review2.log")


def call(model, mx, extra):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": mx,
        "temperature": 0.2,
    }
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
                    "usage": j.get("usage", {})}
    except urllib.error.HTTPError as e:
        return {"ok": False, "ms": int((time.time() - t0) * 1000),
                "err": e.read().decode("utf-8", "replace")[:300]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "ms": int((time.time() - t0) * 1000),
                "err": "%s: %s" % (type(e).__name__, e)}


CASES = [
    ("glm-5.3", 3000, {"reasoning_effort": "low"}),
    ("glm-5.3-flash", 3000, {"reasoning_effort": "low"}),
]


def main():
    lines = []
    for model, mx, extra in CASES:
        r = call(model, mx, extra)
        tag = "%s mx=%d %s" % (model, mx, extra)
        if not r["ok"]:
            lines.append("=== %s\nFAIL %s" % (tag, r.get("err")))
            continue
        u = r["usage"]
        rt = u.get("completion_tokens_details", {}).get("reasoning_tokens", 0)
        lines.append("=== %s\nms=%d finish=%s prompt=%s completion=%s reasoning=%s\n--- text ---\n%s"
                     % (tag, r["ms"], r["finish"], u.get("prompt_tokens"),
                        u.get("completion_tokens"), rt, r["text"][:2000]))
    out = "\n\n".join(lines) + "\n"
    with open(LOG, "w", encoding="utf-8") as f:
        f.write(out)
    print(out)


if __name__ == "__main__":
    main()
