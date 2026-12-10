# 一次性小跑：把刚打出来的待批轴单递到邮箱，并把卡片行打印出来。跑完即弃。
import io, importlib.util, os, sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

路 = os.path.join(根, ".dsh-switchman", "v3", "run", "模块", "写轴", "内部", "轴申请.py")
spec = importlib.util.spec_from_file_location("zhou_shenqing", 路)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

pid = sys.argv[1]
rec = m.load(根, pid)
print("状态:", rec.get("状态"))
print(m.brief(rec))
p = m.to_inbox(根, rec)
print("卡片:", p)
