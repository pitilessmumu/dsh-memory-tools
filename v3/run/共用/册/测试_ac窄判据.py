# coding: utf-8
"""ac 窄判据跨册回归：找相关 / 影子 / 量具 / 定位 都不许把真实 ac 会话排掉。

2026-12-01（外审第 9 条续）：时间片收口之后，另外四处也还写着宽口径
`sid NOT LIKE 'ac%'`。生产库里 `ac124d7d` 是真实会话（30 段），宽筛子会把它
当成标准测试 ID 排掉。这里各给一条只读用例，全部用 tempfile 临时库。
量具那条真调它自己的取数口 `_真实边界()`（自查() 的「真实边界」那行就是它）。
跑法：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_ac窄判据.py
"""
import io
import json
import os
import pathlib
import sqlite3
import sys
import tempfile

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
v3根 = os.path.dirname(run根)
sys.path.insert(0, v3根)
sys.path.insert(0, run根)

import numpy as np  # noqa: E402

from 共用.册 import 找相关, 影子, 定位  # noqa: E402
from 模块 import 量具  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


def 造库(行们):
    fd, 路 = tempfile.mkstemp(suffix=".db", prefix="ac窄判据-")
    os.close(fd)
    con = sqlite3.connect(路)
    try:
        con.execute("CREATE TABLE segments (anchor TEXT, sid TEXT, text TEXT, "
                    "time TEXT, page_key TEXT, kind TEXT)")
        con.executemany(
            "INSERT INTO segments (anchor, sid, text, time, page_key, kind) "
            "VALUES (?,?,?,?,?,?)", 行们)
        con.commit()
    finally:
        con.close()
    return 路


class 换环境:
    """临时把 DB_INDEX / VEC_INDEX 指到测试件，出来原样放回。"""

    def __init__(self, **kv):
        self.kv = kv
        self.旧 = {}

    def __enter__(self):
        for k, v in self.kv.items():
            self.旧[k] = os.environ.get(k)
            os.environ[k] = v
        return self

    def __exit__(self, *a):
        for k, v in self.旧.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False


临时 = tempfile.TemporaryDirectory()
try:
    # 1) 找相关._抽屉原话：条目给的是点时间窗，先按 1091 那口定页，再走 1103 取段。
    #    标准测试 ID 与真实 ac 会话同刻同 kind，只有 SQL 窄判据能分开。
    路1 = 造库([
        ("真-ac", "ac124d7d", "商场吃面那件事" + "啊" * 40,
         "2026-11-02 10:10:00", "P1", "木木"),
        ("标-ac", "ac000001", "商场标准条目" + "啊" * 40,
         "2026-11-02 10:10:00", "P0", "木木"),
    ])
    原vocab, 原build = 找相关.存储.vocab, 找相关.存储.build_query
    找相关.存储.vocab = lambda: (100, {"商场": 5})
    找相关.存储.build_query = lambda q, df, n, 告警=None: ({"商场": 1.0}, None)
    try:
        with 换环境(DB_INDEX=路1):
            得1 = 找相关._抽屉原话(
                "商场那事", [{"anchor": "抽屉-1", "text": "抽屉：\n- 2026-11-02 10:10\n"}])
    finally:
        找相关.存储.vocab, 找相关.存储.build_query = 原vocab, 原build
    核("找相关._抽屉原话 保留 ac 开头的真实会话（后六位有字母）",
       [c["anchor"] for c in 得1], ["真-ac"])

    # 2) 影子.建：真实 ac 会话是「问句」，不是「事实段」；标准测试 ID 才是事实段。
    路2 = 造库([
        ("标-ac", "ac000001", "标准条目", "2026-11-01 09:00:00", "P0", "记忆"),
        ("真-ac", "ac124d7d", "商场那事你记得吗", "2026-11-02 10:00:00", "P1", "木木"),
    ])
    池 = os.path.join(临时.name, "入口.npz")
    np.savez_compressed(池, anchors=np.array(["标-ac", "真-ac"]),
                        vecs=np.array([[1.0, 0.0], [0.0, 1.0]]))
    出npz = os.path.join(临时.name, "出.npz")
    出json = os.path.join(临时.name, "出.json")
    原encode, 原文件 = 影子.语义.encode, 影子._文件
    影子.语义.encode = (lambda 文们, is_query=False, batch=16:
                        np.tile(np.array([[1.0, 0.0]]), (len(文们), 1)))
    影子._文件 = lambda: (pathlib.Path(出npz), pathlib.Path(出json))
    try:
        with 换环境(DB_INDEX=路2, VEC_INDEX=池):
            得2 = 影子.建()
    finally:
        影子.语义.encode, 影子._文件 = 原encode, 原文件
    条目 = json.load(io.open(出json, encoding="utf-8"))["items"] if 得2.get("成") else []
    核("影子.建 把 ac 开头的真实会话当问句、不把它当事实段",
       (bool(得2.get("成")), 得2.get("事实段"), 条目[0]["from"] if 条目 else None,
        条目[0]["parent"] if 条目 else None),
       (True, 1, "真-ac", "标-ac"))

    # 3) 量具._真实边界：真调它的取数口（自查() 的「真实边界」那行）。
    路3 = 造库([
        ("标1", "ac000001", "", "2025-01-01 00:00:00", "", "记忆"),
        ("标2", "ac999999", "", "2030-01-01 00:00:00", "", "记忆"),
        ("真", "ac124d7d", "", "2026-11-02 10:00:00", "", "木木"),
        ("普", "3954db17", "", "2026-11-06 14:00:00", "", "木木"),
    ])
    with 换环境(DB_INDEX=路3):
        得3 = 量具._真实边界()
    核("量具._真实边界 不把 ac 开头的真实会话排出边界", 得3,
       ("2026-11-02 10:00:00", "2026-11-06 14:00:00"))

    # 4) 定位.segs_in_dates：正文计数要算真实 ac 会话，只排标准测试 ID。
    路4 = 造库([
        ("真", "ac124d7d", "", "2026-11-02 10:00:00", "", "木木"),
        ("标", "ac000001", "", "2026-11-02 09:00:00", "", "记忆"),
        ("普", "3954db17", "", "2026-11-02 11:00:00", "", "木木"),
    ])
    with 换环境(DB_INDEX=路4):
        得4 = 定位.segs_in_dates(["2026-11-02"])
    核("定位.segs_in_dates 把 ac 开头的真实会话算进正文",
       得4, {"2026-11-02": 2})
finally:
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
