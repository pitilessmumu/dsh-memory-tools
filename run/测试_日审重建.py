# -*- coding: utf-8 -*-
"""日审-重建 这条口的自测：判旧 → 重建 → 换名 → 并库清箱，三种清箱结果都撞一遍。

跑法（工作区根下）：
  $env:PYTHONIOENCODING='utf-8'
  .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\run\\测试_日审重建.py

数据全造在 tempfile.mkdtemp 里：假重建结果、假箱、假主库，真库、真箱、真日志一个字节不碰。
重建那一步用替身（绝不真跑七到九分钟）；并完清箱 用的是 共用\\册\\暂存箱.py 的真函数，
只把它的三个路径指到临时文件，三种结果（清/留/空箱）都是真跑出来的。
"""
import contextlib
import importlib.util
import io
import os
import sqlite3
import sys
import tempfile
import types

开关 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # …\\.dsh-switchman
for _p in (os.path.join(开关, "v3"), os.path.join(开关, "v3", "run")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

过 = [0]
错 = []


def 核(名, 得, 应):
    得, 应 = (tuple(得), tuple(应)) if isinstance(得, (tuple, list)) else (得, 应)
    if 得 == 应:
        过[0] += 1
        return True
    错.append("%s：得到 %r，应为 %r" % (名, 得, 应))
    return False


def _载(名, 路):
    spec = importlib.util.spec_from_file_location(名, 路)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


重建 = _载("日审重建", os.path.join(开关, "run", "日审-重建.py"))
壳 = _载("日审自测壳", os.path.join(开关, "v3", "日审自测.py"))

临时 = tempfile.mkdtemp(prefix="日审重建-测-")
日志p = os.path.join(临时, "日审-自测.log")


def _跑(**kw):
    依 = kw.setdefault("依", {})
    # 派生件两样在日审里各跑一次；测试默认给替身，绝不碰生产的事表/自述句。
    # 想撞失败的分支就在调用处显式传同名键（setdefault 不覆盖）。
    依.setdefault("生成事表", lambda: {"成": True, "新增": 0, "延伸": 0,
                                     "覆盖到": "", "话": "事标题 更新 0 条（测）"})
    依.setdefault("生成自述", lambda: {"成": True, "新增": 0,
                                     "覆盖到": "", "话": "自述句 更新 0 条（测）"})
    出 = io.StringIO()
    with contextlib.redirect_stdout(出):
        码 = 重建.跑(**kw)
    return 码, 出.getvalue()


def _日志行():
    if not os.path.isfile(日志p):
        return []
    with open(日志p, encoding="utf-8") as f:
        return [x for x in f.read().splitlines() if " | 日审重建 | " in x]


# ── 一、库最新：只清箱、不重建 ────────────────────────────────────────────
痕 = []


def 重建_不该跑():
    痕.append("重建")
    raise AssertionError("库是最新的，不该重建")


def 清箱_两段全并了():
    痕.append("清箱")
    return {"清": 2, "留": 0, "留的": [], "天": ""}


码, 出 = _跑(手跑=True, 日志=日志p, 依={
    "判旧": lambda: {"旧": False, "因": ""},
    "重建": 重建_不该跑,
    "清箱": 清箱_两段全并了,
})
核("库最新·不重建、只清箱", (码, 痕), (0, ["清箱"]))
核("库最新·说明跳过重建", "库是最新的，跳过重建" in 出, True)
核("库最新·清箱数报出来", "清箱：清 2 段、留 0 段" in 出, True)
核("库最新·结论全成", "结论：全成" in _日志行()[-1], True)

# ── 二、库旧了：重建 → 换名成 → 才清箱 ───────────────────────────────────
痕 = []
步 = [
    {"名": "提料", "码": 0, "秒": 1.2, "尾": "接上"},
    {"名": "语料", "码": 0, "秒": 2.3, "尾": "ok"},
    {"名": "索引库", "码": 0, "秒": 3.4, "尾": "ok"},
    {"名": "语义", "码": 0, "秒": 4.5, "尾": "ok"},
    {"名": "换名", "码": 0, "秒": 0.0, "尾": "成"},
    {"名": "快照", "码": 0, "秒": 0.6, "尾": "ok"},
]
果成 = {"步": 步, "换名": True, "全成": True, "回滚": False, "忙": False, "话": "全成"}


def 重建_成():
    痕.append("重建")
    return 果成


def 清箱_三段全并了():
    痕.append("清箱")
    return {"清": 3, "留": 0, "留的": [], "天": ""}


码, 出 = _跑(手跑=False, 日志=日志p, 依={
    "该审": lambda: {"该审": True, "为什么": "测"},
    "判旧": lambda: {"旧": True, "因": "记忆文件比索引新"},
    "重建": 重建_成,
    "清箱": 清箱_三段全并了,
})
核("旧了·重建成功才清箱且顺序对", (码, 痕), (0, ["重建", "清箱"]))
核("旧了·逐步报退出码和秒数", ("提料：exit=0，1.2 秒" in 出,
                              "换名：exit=0，0.0 秒" in 出,
                              "快照：exit=0，0.6 秒" in 出), (True, True, True))
核("旧了·说清换名成功", "换名成功，线上库已经是新的" in 出, True)
核("旧了·清箱数报出来", "清箱：清 3 段、留 0 段" in 出, True)

# ── 三、换名没成：一步也不许清箱 ──────────────────────────────────────────
果败 = {"步": [{"名": "换名", "码": 1, "秒": 0.0, "尾": "第二件换不上，已回滚"}],
        "换名": False, "全成": False, "回滚": True, "忙": False,
        "话": "换名失败，库与向量已一起回滚"}


def 清箱_不该跑():
    raise AssertionError("换名没成，绝不许清箱")


码, 出 = _跑(手跑=True, 日志=日志p, 依={
    "判旧": lambda: {"旧": True, "因": "切词口径换了"},
    "重建": lambda: 果败,
    "清箱": 清箱_不该跑,
})
核("换名没成·不清箱、退 1", (码, "没换成线上库" in 出), (1, True))
核("换名没成·日志结论", "结论：重建没成" in _日志行()[-1], True)

# ── 四、清箱有留下：退 3，留的是哪几段要说清 ─────────────────────────────
码, 出 = _跑(手跑=True, 日志=日志p, 依={
    "判旧": lambda: {"旧": False, "因": ""},
    "重建": 重建_不该跑,
    "清箱": lambda: {"清": 1, "留": 2, "留的": ["aaaa1111-1085", "bbbb2222-3"]},
})
核("有留下·退 3", (码, "留的是：aaaa1111-1085、bbbb2222-3" in 出), (3, True))
核("有留下·日志结论", "结论：留2" in _日志行()[-1], True)

# ── 五、DB_INDEX 指到临时库：不许拿那个库判「并没并」 ────────────────────
os.environ["DB_INDEX"] = os.path.join(临时, "别处的库.db")
try:
    码, 出 = _跑(手跑=True, 日志=日志p, 依={
        "判旧": lambda: {"旧": True, "因": "测"},
        "重建": lambda: 果成,
        "清箱": 清箱_不该跑,
    })
finally:
    os.environ.pop("DB_INDEX", None)
核("DB_INDEX 指到别处·不清箱、退 1", (码, "DB_INDEX" in 出), (1, True))

# ── 六、没到日审：一个字节都不动 ──────────────────────────────────────────
码, 出 = _跑(日志=日志p, 依={"该审": lambda: {"该审": False, "为什么": "还差 3 小时"}})
核("没到日审·退 0、不动库不动箱", (码, "日审还没到" in 出), (0, True))

# ── 七、日志：同一天同结论不重复刷（单开一份日志，前面几趟的账不混进来） ──
日志2p = os.path.join(临时, "日审-自测-去重.log")


def _跑两次同结论():
    for _ in range(2):
        _跑(手跑=True, 日志=日志2p, 依={
            "判旧": lambda: {"旧": False, "因": ""},
            "清箱": lambda: {"清": 2, "留": 0, "留的": []},
        })


_跑两次同结论()
_跑(手跑=True, 日志=日志2p, 依={
    "判旧": lambda: {"旧": False, "因": ""},
    "清箱": lambda: {"清": 1, "留": 2, "留的": ["aaaa1111-1085", "bbbb2222-3"]},
})
with open(日志2p, encoding="utf-8") as f:
    行们 = [x for x in f.read().splitlines() if " | 日审重建 | " in x]
核("日志·全成只留一行（重复跑不刷）", sum("结论：全成" in x for x in 行们), 1)
核("日志·不同结论各留一行", len(行们), 2)
核("日志·带时间、重建秒数、清箱结果",
   all(len(x.split(" | ")[0]) == 16 and "重建 " in x and "清箱 清 " in x for x in 行们), True)

# ── 八、日审自测.py --提醒 的接线上有没有念出这条口 ──────────────────────
旧下地, 旧提醒, 旧算 = 壳.日审.下地, 壳.日审.提醒行, 壳.日审.算
旧argv = sys.argv
try:
    壳.日审.下地 = lambda: True
    壳.日审.提醒行 = lambda 日志=None: "【日审：该审了】"
    壳.日审.算 = lambda: {"该审": True}
    sys.argv = ["日审自测.py", "--提醒"]
    出 = io.StringIO()
    with contextlib.redirect_stdout(出):
        码 = 壳.main()
    核("日审自测接线·该审时念出重建口", (码, "日审-重建.py" in 出.getvalue()), (3, True))

    壳.日审.提醒行 = lambda 日志=None: ""
    壳.日审.算 = lambda: {"该审": False}
    出 = io.StringIO()
    with contextlib.redirect_stdout(出):
        码 = 壳.main()
    核("日审自测接线·不该审时不念", (码, "日审-重建.py" in 出.getvalue()), (0, False))
finally:
    壳.日审.下地, 壳.日审.提醒行, 壳.日审.算 = 旧下地, 旧提醒, 旧算
    sys.argv = 旧argv

# ── 十、派生件：日审重建之后跑；判不清时清箱照做、退 1 ──────────────────
痕2 = []


def 事_成():
    痕2.append("事")
    return {"成": True, "新增": 2, "延伸": 0, "覆盖到": "2026-11-28",
            "话": "事标题 更新 2 条，覆盖到 2026-11-28"}


def 述_成():
    痕2.append("述")
    return {"成": True, "新增": 9, "覆盖到": "2026-11-28",
            "话": "自述句 更新 9 条，覆盖到 2026-11-28"}


码, 出 = _跑(手跑=True, 日志=日志p, 依={
    "判旧": lambda: {"旧": False, "因": ""},
    "清箱": lambda: {"清": 0, "留": 0, "留的": []},
    "生成事表": 事_成,
    "生成自述": 述_成,
})
核("派生件·库最新也跑、顺序 事→述", (码, 痕2), (0, ["事", "述"]))
with open(日志p, encoding="utf-8") as f:
    派生行 = [x for x in f.read().splitlines() if " | 派生件 | " in x]
核("派生件·日志写更新条数和覆盖到哪天",
   bool(派生行) and "更新 2 条" in 派生行[-1] and "更新 9 条" in 派生行[-1]
   and "覆盖到 2026-11-28" in 派生行[-1], True)

码, 出 = _跑(手跑=True, 日志=日志p, 依={
    "判旧": lambda: {"旧": False, "因": ""},
    "清箱": lambda: {"清": 1, "留": 0, "留的": []},
    "生成事表": lambda: {"成": False, "话": "事表判不清，整趟不写：区间重叠"},
    "生成自述": 述_成,
})
核("派生件判不清·清箱照做但退 1", (码, "事表判不清" in 出), (1, True))
核("派生件判不清·结论不盖成全成", "结论：派生件没成" in _日志行()[-1], True)

# ── 十一、并完清箱 的真函数：三种结果都真跑一遍（临时箱/临时主库） ──────────
from 共用.册 import 暂存箱  # noqa: E402

箱p = os.path.join(临时, "staging.db")
向量p = os.path.join(临时, "staging-emb.npz")
主库p = os.path.join(临时, "v3.db")
旧三样 = (暂存箱.箱子路, 暂存箱.向量路, 暂存箱.路径)
try:
    暂存箱.箱子路 = lambda: __import__("pathlib").Path(箱p)
    暂存箱.向量路 = lambda: __import__("pathlib").Path(向量p)
    暂存箱.路径 = types.SimpleNamespace(库当前=lambda: __import__("pathlib").Path(主库p))

    def 造主库(表):
        # 2026-11-30：并完清箱 现在要核正文哈希，主库这份桩也得有 text 列，
        # 不然真函数一问 text 就 OperationalError（跟真库字段对齐：真库 segments 里有 text）。
        con = sqlite3.connect(主库p)
        con.execute("CREATE TABLE IF NOT EXISTS segments(anchor TEXT PRIMARY KEY, text TEXT)")
        for a, 文 in 表:
            con.execute("INSERT OR REPLACE INTO segments(anchor, text) VALUES (?,?)", (a, 文))
        con.commit()
        con.close()

    db = 暂存箱._开写()
    for a, t, 文 in (("aaaa1111-1085", "2026-11-29 10:00", "第一段的正文"),
                     ("bbbb2222-3", "2026-11-29 11:00", "第二段的正文"),
                     ("cccc3333-9", "2026-11-29 12:00", "第三段的正文")):
        db.execute("INSERT INTO segments(anchor, time, tokens, text) VALUES (?,?,?,?)", (a, t, "", 文))
        db.execute("INSERT INTO staging(anchor, 天, 进箱时间) VALUES (?,?,?)",
                   (a, t[:10], "2026-11-29 13:00"))
    db.commit()
    db.close()

    造主库([("aaaa1111-1085", "第一段的正文")])
    果1 = 暂存箱.并完清箱()
    核("清箱真跑·主库只有一段", (果1["清"], 果1["留"], sorted(果1["留的"])),
       (1, 2, ["bbbb2222-3", "cccc3333-9"]))

    造主库([("bbbb2222-3", "第二段的正文"), ("cccc3333-9", "第三段的正文")])
    果2 = 暂存箱.并完清箱()
    核("清箱真跑·主库补齐后清空", (果2["清"], 果2["留"]), (2, 0))

    果3 = 暂存箱.并完清箱()
    核("清箱真跑·空箱", (果3["清"], 果3["留"], 果3["留的"]), (0, 0, []))
finally:
    暂存箱.箱子路, 暂存箱.向量路, 暂存箱.路径 = 旧三样

print("日审重建测试 共 %d 项：过 %d、不过 %d，退 %d"
      % (过[0] + len(错), 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
sys.exit(1 if 错 else 0)
