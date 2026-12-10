import sys, io, json
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from 模块 import 切页

r = 切页.切一天("2026-11-30", 会话号="3954db17", 只这一段="07.54")
if isinstance(r, dict):
    print(json.dumps({k: (v if not isinstance(v, list) else [str(x)[:200] for x in v]) for k, v in r.items()}, ensure_ascii=False, indent=1)[:3000])
else:
    print(repr(r)[:3000])

