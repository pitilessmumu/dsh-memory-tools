# 一次性小跑：给「12-09 正本两行对调」补一张轴单，按木木 20:12 授权自行批，留底写清来路。
import importlib.util, io, os, sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(根, ".dsh-switchman", "v3", "run"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

内部 = os.path.join(根, ".dsh-switchman", "v3", "run", "模块", "写轴", "内部")
spec = importlib.util.spec_from_file_location("zhou_shenqing", os.path.join(内部, "轴申请.py"))
申 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(申)

轴正 = os.path.join(根, ".dsh-switchman", "axis", "正本", "轴", "2026-12-09.md")
行们 = [l.rstrip("\n") for l in io.open(轴正, encoding="utf-8") if l.startswith("- ")]
现在 = "\n".join(行们)
原行 = "\n".join(reversed(行们))          # 换之前：B 在上、A 在下
print("现在的顺序：", [l[:3] for l in 行们])

rec = 申.make(根, "2026-12-09", "13:42:23", "3954db17", 原行, 现在,
              why="补轴把 B 插在 A 上，按起止换回 A 上 B 下（正本与视图两份，改前已备份）")
pid = rec.get("批号")
print("单号:", pid)
原话 = "可以可以的（木木 2026-12-09 20:12 授权：补轴改轴这类单子我自行批，但必须留底；20:27 对补单这件事说「可以可以的」）"
申.approve(根, pid, 原话, 批的人="二夏（自行审批，木木 20:12 授权）")
after = 申.load(根, pid)
print("状态:", (after or {}).get("状态"), "| 批的人:", (after or {}).get("批的人"))
print("为什么:", (after or {}).get("为什么"))
