import sys, io, json
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from 共用.册 import 存储, 路径

d = json.load(io.open(r".dsh-switchman\sandbox-v3\index\selfdesc.json", encoding="utf-8"))
锚们 = list(d.keys())
con = 存储.connect()
try:
    计 = {}
    for i in range(0, len(锚们), 500):
        批 = 锚们[i:i + 500]
        q = "SELECT anchor, kind, length(text) FROM segments WHERE anchor IN (%s)" % ",".join("?" * len(批))
        for a, k, n in con.execute(q, 批):
            计[(k or "?")] = 计.get((k or "?"), 0) + 1
finally:
    con.close()
总 = sum(计.values())
print("自述表 %d 条，按说话人：" % len(锚们))
for k, v in sorted(计.items(), key=lambda x: -x[1]):
    print("  %-8s %5d（%.0f%%）" % (k, v, 100.0 * v / 总))
