# -*- coding: utf-8 -*-
"""计数问的自测：抽屉条目里「抽屉：」那一栏的日期索引行不是变更，不许数进去。

全审 59-y ③：一次变更同时在「变更列表」和「抽屉：」索引里各出现一次，旧代码按
`- 日期` 数，一次变更就报成两次。这里用临时库造格子，只认「日期 + 说明」的变更行。

跑法（工作区根下）：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_计数问.py
"""
import os
import sqlite3
import sys
import tempfile

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 计数问, 推翻  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


临时 = tempfile.mkdtemp(prefix="计数问-")
库 = os.path.join(临时, "mem.db")
格子 = {
    "ac000005-007": """## 侧键

前因：球上的侧键一开始是长按。

抽屉：
- 2026-11-01 06:30-06:51
- 2026-11-02 07:15-07:21
- 2026-11-03 → 第一次改成长按两秒
- 2026-11-04 08:00-09:00 → 第二次改成双击
- 2026-11-05 10:00 → 定下最终做法
- 2026-11-06 → 改回旧做法
""",
}
con = sqlite3.connect(库)
con.execute("CREATE TABLE segments (anchor TEXT, sid TEXT, text TEXT)")
con.executemany("INSERT INTO segments VALUES (?, ?, ?)",
                [(a, 计数问.DRAWER_SID, t) for a, t in 格子.items()])
con.commit()
con.close()

原推翻 = 推翻.filter_segs
推翻.filter_segs = lambda segs, report=None: segs   # 这一条只管数行，不读真推翻表
try:
    果 = 计数问.answer("侧键改过几次", con_path=库)
    核("日期索引行不算变更", 果["count_all"], 4)
    核("现存变更 3 条（撤销那条单列）", 果["count"], 3)
    核("撤销记录 1 条", 果["void"], 1)
    核("取回的行里没有纯索引行",
       [r for r in 果["rows"] if "→" not in r], [])
    核("整条正文照旧带回", bool(果["segs"][0]["text"]), True)
    核("格名认得对", 果["cell"], "侧键")

    # 回归原样：一条索引 + 一条变更，只许数 1
    格子["ac000005-008"] = """## 音量键

前因：音量键的事。

抽屉：
- 2026-11-01 06:30-06:51
- 2026-11-03 → 改过一次
"""
    con = sqlite3.connect(库)
    con.execute("INSERT INTO segments VALUES (?, ?, ?)",
                ("ac000005-008", 计数问.DRAWER_SID, 格子["ac000005-008"]))
    con.commit()
    con.close()
    果2 = 计数问.answer("音量键改过几次", con_path=库)
    核("索引行不再让一次变更报两次", (果2["count"], 果2["count_all"]), (1, 1))
finally:
    推翻.filter_segs = 原推翻
    import shutil
    shutil.rmtree(临时, ignore_errors=True)

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
