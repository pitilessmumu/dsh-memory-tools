import sys, io, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

p = r".dsh-switchman\sandbox-v3\origin\topics.md"
行们 = io.open(p, encoding="utf-8").read().splitlines()
节 = None
错们 = {}
节数 = 0
for 行 in 行们:
    m = re.match(r"^会话\s+([0-9a-f]{8})\s*$", 行.strip())
    if m:
        节 = m.group(1)
        节数 += 1
        continue
    m2 = re.match(r"^\d+\.\s.*?｜\s*([0-9a-f]{8})-\d+-([0-9a-f]{8})-\d+\s*$", 行.strip())
    if m2 and 节:
        a, b = m2.group(1), m2.group(2)
        if a != 节 or b != 节:
            错们.setdefault(节, 0)
            错们[节] += 1
        elif a != b:
            错们.setdefault(节, 0)
            错们[节] += 1
print("事表共 %d 节" % 节数)
print("有指针串到他处的节：%d 本" % len(错们))
for k, v in list(错们.items())[:10]:
    print("  %s：%d 行" % (k, v))
