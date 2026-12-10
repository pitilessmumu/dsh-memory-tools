# coding: utf-8
"""量具（模块）的测试：库读坏 / 空卷必须退非 0，不许拿「读不到」当「通过」。

跑法（PYTHONPATH 指向 run，脚本里不改 sys.path）：
    $env:PYTHONPATH=".dsh-switchman\v3\run;.dsh-switchman\v3"
    python .dsh-switchman\v3\run\模块\量具\测试.py

不碰生产库、不跑真检索：
  · 库读坏 / 空库用 tempfile 里现造的 SQLite，路径替身只在这一个测试进程里换、跑完还原；
  · 考卷的取数口 _一次 与锚表 _锚表 换成替身，一道真题都不跑。
"""
import contextlib
import io
import os
import sqlite3
import tempfile
from pathlib import Path

import 共用
from 模块 import 量具

错 = []
过 = [0]


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


def 跑(fn):
    """把函数的打印收起来，回 (退出码, 全部打印)。"""
    缓 = io.StringIO()
    with contextlib.redirect_stdout(缓):
        码 = fn()
    return 码, 缓.getvalue()


@contextlib.contextmanager
def 库指向(库):
    """把量具眼里的「当前库／生产库」换成临时文件，绕开与本测无关的 Git、脐带扫描和接力。

    只改这个测试进程里的模块属性，退出时原样放回；不碰生产库一个字节。
    """
    真 = (量具.路径.库当前, 量具.路径.生产库文件, 量具.路径.库子代理,
          量具.路径.记忆柜, 量具.路径.轴正本,
          量具._git, 量具.scan_umbilical, 量具.check_tokenizer_rev)
    真空 = tempfile.mkdtemp(prefix="量具-空轴-")
    真调, 真取 = 共用.调, 共用.取
    量具.路径.库当前 = lambda: Path(库)
    量具.路径.生产库文件 = lambda: Path(库)
    量具.路径.库子代理 = lambda: Path(os.path.join(真空, "没有这个子代理库.db"))
    量具.路径.记忆柜 = lambda: os.path.join(真空, "记忆.json")
    量具.路径.轴正本 = lambda: Path(真空)
    量具._git = lambda *a, **k: ""
    量具.scan_umbilical = lambda: []
    量具.check_tokenizer_rev = lambda: ("替身：切词指纹跟这两条无关", 0)
    共用.调 = lambda 名, *a, **k: [] if 名 == "接力全部片" else 真调(名, *a, **k)
    共用.取 = lambda 名, *a, **k: os.path.join(真空, "接力") if 名 == "接力根" else 真取(名, *a, **k)
    try:
        yield
    finally:
        (量具.路径.库当前, 量具.路径.生产库文件, 量具.路径.库子代理,
         量具.路径.记忆柜, 量具.路径.轴正本,
         量具._git, 量具.scan_umbilical, 量具.check_tokenizer_rev) = 真
        共用.调, 共用.取 = 真调, 真取


# ── 1. 库读坏：--need-db 不能印一句「库读不动」还退 0 ───────────────────────
坏库 = os.path.join(tempfile.mkdtemp(prefix="量具-坏库-"), "index.db")
with open(坏库, "wb") as f:
    f.write(b"not a sqlite database, but not empty either")
with 库指向(坏库):
    码, 文 = 跑(lambda: 量具.自查(["--need-db"]))
核("库读坏：--need-db 退非 0", 码, 1)
含("库读坏：话里说清是「库读不动」", 文, "库读不动")
含("库读坏：点明「该读到的没读到」", 文, "该读到的没读到")


# ── 2. 空库：表在、一段正文都没有，也不算读到了 ─────────────────────────────
空目录 = tempfile.mkdtemp(prefix="量具-空库-")
空库 = os.path.join(空目录, "index.db")
_c = sqlite3.connect(空库)
_c.execute("create table segments(time text, sid text, kind text, page_key text, day text)")
_c.execute("create table axis_rows(page_key text, day text)")
_c.commit()
_c.close()
with 库指向(空库):
    码, 文 = 跑(lambda: 量具.自查(["--need-db"]))
核("空库：--need-db 退非 0", 码, 1)
含("空库：话里说清一条正文都没有", 文, "一条正文都没有")


# ── 3. 空卷：所有题都回空，整卷不能退 0 ────────────────────────────────────
真一次, 真锚表 = 量具._一次, 量具._锚表
量具._锚表 = lambda: {}
量具._一次 = lambda q, 秒=150: {"route": "全量", "segs": []}
try:
    码, 文 = 跑(lambda: 量具.考卷([]))
finally:
    量具._一次, 量具._锚表 = 真一次, 真锚表
核("空卷：退非 0", 码, 1)
含("空卷：话里说清是空卷", 文, "空卷")
含("空卷：点明「该读到的都没读到」", 文, "该读到的都没读到")


# ── 4. 待定题不进分母；有结果时不误伤 ─────────────────────────────────────
量具._锚表 = lambda: {}
量具._一次 = lambda q, 秒=150: {"route": "全量",
                                "segs": [{"anchor": "没有这个锚", "text": "有结果"}]}
try:
    码, 文 = 跑(lambda: 量具.考卷([]))
finally:
    量具._一次, 量具._锚表 = 真一次, 真锚表
核("待定：木木卷题头 3 题、计分 2、待定 1",
   "【木木卷】3 题（计分 2、待定 1）" in 文, True)
含("待定：分卷成绩另报「另有待定 1 题不计分」", 文, "另有待定 1 题不计分")
核("有结果时不误伤：退 0", 码, 0)


# ── 5. 反向超时：空结果不许冒充「安静地过了」 ───────────────────────────────
真限时 = 量具._限时
量具._限时 = lambda fn, 秒: {"超时": True}      # 不真等 150 秒，只验「超时」这条路的出口
try:
    _超 = 量具._一次("随便一句不该等的话")
finally:
    量具._限时 = 真限时
核("超时那条路：_一次 把 route 带回来（不丢成 None）", _超.get("route"), "超时")
核("超时那条路：段是空的", _超.get("segs"), [])

反问题 = {c["q"] for c in 量具.CASES if c.get("quiet")}


def 替一次(q, 秒=150):
    if q in 反问题:
        return {"route": "超时", "segs": []}
    return {"route": "全量", "segs": [{"anchor": "没有这个锚", "text": "有结果"}]}


量具._锚表 = lambda: {}
量具._一次 = 替一次
try:
    码, 文 = 跑(lambda: 量具.考卷([]))
finally:
    量具._一次, 量具._锚表 = 真一次, 真锚表
核("反向超时：退非 0", 码, 1)
含("反向超时：不写成「过」，写成「疑」", 文, "疑（超时算没验到，不算过）")
含("反向超时：结论里点明没验到", 文, "没验到它闭不闭嘴")


# ── 6. 外审第 32 步第 2 条：--with-db 缺参数 / 库不在，都不许当对过了 ────────
对账目录 = tempfile.mkdtemp(prefix="量具-对账-")
with 库指向(os.path.join(对账目录, "没有这个库.db")):
    码, 文 = 跑(lambda: 量具.封板(["--with-db"]))
核("--with-db 缺参数：退非 0", 码, 1)
含("--with-db 缺参数：说清没给路径", 文, "后面要给一个库路径")

缺库 = os.path.join(对账目录, "不存在.db")
with 库指向(缺库):
    码, 文 = 跑(lambda: 量具.封板(["--with-db", 缺库]))
核("--with-db 库不在：退非 0", 码, 1)
含("--with-db 库不在：说清只读不建库", 文, "只读对账不新建库")
核("--with-db 库不在：不许当场建一个空库", os.path.exists(缺库), False)


# ── 7. 外审第 32 步第 3 条：_一次 要把 dates 带回来 ─────────────────────────
from 共用.册 import 找相关 as _找相关  # noqa: E402

真搜 = _找相关.search
_找相关.search = lambda q, k=8: {"route": "全量", "segs": [], "dates": ["2026-11-01"]}
try:
    _带 = 量具._一次("随便一句")
finally:
    _找相关.search = 真搜
核("_一次：dates 原样带回", _带.get("dates"), ["2026-11-01"])


# ── 8. 外审第 32 步第 4 条：前面有近似命中，后面的精确锚仍拿满分 ────────────
锚表2 = {"t-100": "2026-11-01|09:00-10:00", "t-200": "2026-11-01|09:00-10:00"}
分, _话 = 量具._段分("t-100", 锚表2, [{"anchor": "t-200"}, {"anchor": "t-100"}])
核("_段分：后面有精确锚就拿 1.0（不被前面的 0.8 截住）", 分, 1.0)
分2, _话2 = 量具._段分("t-100", 锚表2, [{"anchor": "t-200"}])
核("_段分：只有近似命中仍是 0.8", 分2, 0.8)


print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
