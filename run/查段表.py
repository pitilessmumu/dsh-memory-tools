import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from 共用 import 段表

天 = sys.argv[1] if len(sys.argv) > 1 else "2026-11-30"
表, 话 = 段表.表(天)
print(type(表).__name__)
print(repr(表)[:1200])
print("---", 话)
