# coding: utf-8
"""鸣铃三处回归：账目录只认登记表 / 两路按锚合并 / 写失败不回成功键。

跑法（工作区根下）：
  python .dsh-switchman\\v3\\run\\共用\\册\\测试_鸣铃.py

不读写真账：rings 的账全用 rows / batch 参数喂进去；mark_done 指到「父路径是文件」的坏路。
"""
import contextlib
import io
import os
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from 共用.册 import 鸣铃, 路径  # noqa: E402

错 = []
项 = [0]


def 要(名, 实, 期):
    项[0] += 1
    if 实 != 期:
        错.append("%s：要 %r，得到 %r" % (名, 期, 实))
    print("%s %s" % ("✅" if 实 == 期 else "❌", 名))


# ---------------------------------------------------------------- 5. 账目录只认一处
要("账目录 = 登记表的 状态()（场地\\state）",
   os.path.normcase(鸣铃._state("journal.jsonl")),
   os.path.normcase(os.path.join(os.fspath(路径.状态()), "journal.jsonl")))
要("账目录不再指工作区根下的 state（跟写端分家那处）",
   os.path.normcase(鸣铃._state("journal.jsonl")) == os.path.normcase(
       os.path.join(os.fspath(路径.根()), "state", "journal.jsonl")),
   False)

# ---------------------------------------------------------------- 6. 两路按锚合并
锚行 = {"day": "2026-11-02", "start": "23:57", "sid": "aef2fa70",
        "key": "aef2fa70-1174", "kind": 鸣铃.弯.类别["拒"],
        "why": "排队", "line": "", "code": 11}
锚段 = {"anchor": "aef2fa70-1174", "sid": "aef2fa70",
        "time": "2026-11-02 23:57:36", "why": "排队", "why_kind": "轴缝",
        "origin": True}
res = {"segs": [{"anchor": "aef2fa70-1174"}]}
声 = 鸣铃.rings("排队", res=res, rows=[锚行, dict(锚行)],
              batch={"aef2fa70-1174": 锚段}, done=set())
要("同一锚在两路（还带一份重复）只喊一声", 声, 1)
要("bells 也只挂一条", len(res.get("bells") or []), 1)

另一段 = {"anchor": "aef2fa70-1175", "sid": "aef2fa70",
          "time": "2026-11-02 23:57:41", "why": "排队", "why_kind": "轴缝",
          "origin": True}
另一行 = dict(锚行, key="aef2fa70-1175")
res2 = {"segs": [{"anchor": "aef2fa70-1174"}, {"anchor": "aef2fa70-1175"}]}
声2 = 鸣铃.rings("排队", res=res2, rows=[锚行, 另一行],
                batch={"aef2fa70-1174": 锚段, "aef2fa70-1175": 另一段}, done=set())
要("不同锚（哪怕同一分钟）照旧各喊一声", 声2, 2)

# ---------------------------------------------------------------- 7. 写失败不回成功键
tmp = tempfile.mkdtemp(prefix="鸣铃-测-")
拦路 = os.path.join(tmp, "这是一份文件不是目录")
io.open(拦路, "w", encoding="utf-8").write("x")
坏路 = os.path.join(拦路, "排异已入骨.json")
buf = io.StringIO()
with contextlib.redirect_stderr(buf):
    果 = 鸣铃.mark_done(["k1", "k2"], path=坏路)
要("写失败回空表，不回成功键", 果, [])
要("写失败要说明", "没记上" in buf.getvalue(), True)
要("坏路径下确实没有落盘", os.path.exists(坏路), False)

print("-" * 40)
if 错:
    print("共 %d 项：不过 %d" % (项[0], len(错)))
    for x in 错:
        print("  " + x)
    sys.exit(1)
print("共 %d 项：过 %d、不过 0" % (项[0], 项[0]))
sys.exit(0)
