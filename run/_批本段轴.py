# 一次性小跑：按木木 2026-12-09 20:12 的授权自行批这张轴单（留底写清来路），再落正本。
import importlib.util, io, json, os, sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(根, ".dsh-switchman", "v3", "run"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

内部 = os.path.join(根, ".dsh-switchman", "v3", "run", "模块", "写轴", "内部")
spec = importlib.util.spec_from_file_location("zhou_shenqing", os.path.join(内部, "轴申请.py"))
申 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(申)

批号 = "A20261209-183031-f5ff"
原话 = "你直接自行审批就行了。但是你需要留一个底出来（木木 2026-12-09 20:12 授权：补轴改轴这类单子由二夏自行批，但必须在单上留底）"
now = 申.load(根, 批号)
print("批前状态:", (now or {}).get("状态"))
if (now or {}).get("状态") != "已批":
    out = 申.approve(根, 批号, 原话, 批的人="二夏（自行审批，木木 20:12 授权）")
    print("approve 回:", type(out).__name__, out if not isinstance(out, dict) else {k: out.get(k) for k in ("状态", "批于", "批的人")})
after = 申.load(根, 批号)
print("批后状态:", (after or {}).get("状态"), "批的人:", (after or {}).get("批的人"), "批于:", (after or {}).get("批于"))
print("原话留底:", (after or {}).get("原话"))

from 模块.写轴 import 轴本体
r = 轴本体.cmd_land(根, "3954db17", start_arg="13:42:23", why="补轴（自行审批）")
print(json.dumps({k: r.get(k) for k in ("写了", "码", "模式", "理由", "段号", "起", "止", "行数")}, ensure_ascii=False))
