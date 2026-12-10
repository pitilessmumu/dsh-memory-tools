# coding: utf-8
"""同一批回归（2026-12-01 外审第 14 条）。

重建索引._换名 是两个 os.replace（先库、后向量），中间有一瞬是「新库＋旧向量」。
这里就造那个假局面：查询开始时库已经换新、向量还是旧的；查询跨过换名完成的那一刻时，
候选池.读两路 要察觉前后凭据变了、把两路整对重读一次，交回同一批。两遍都对不上就
照实记一句、仍交回读到的，不抛、不无限重试。找相关 的回退路（rerank=False/重排出错）
也是先库后向量，同样要进这道闸。只造临时文件，不碰生产库、不碰记忆柜。
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 候选池, 存储, 语义, 找相关, 切问

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


def _写(路, 字节, 秒):
    路.parent.mkdir(parents=True, exist_ok=True)
    路.write_bytes(字节)
    os.utime(str(路), ns=(秒 * 10 ** 9, 秒 * 10 ** 9))


class _局:
    """一个临时局：库/向量都是假文件，读端只认文件里写了什么。"""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        根 = Path(self._tmp.name)
        self.库 = 根 / "v3.db"
        self.向量 = 根 / "emb.npz"
        self.库新 = 根 / "v3.new.db"
        self.向量新 = 根 / "emb.new.npz"
        _写(self.库新, b"DB-NEW-BATCH", 1700000200)
        _写(self.向量新, b"VEC-NEW", 1700000200)
        # 查询开始时的假局面：库已经换新，向量还是旧的（_换名 刚换完第一件）。
        _写(self.库, b"DB-NEW-BATCH", 1700000200)
        _写(self.向量, b"VEC-OLD-0", 1700000100)
        self.次数 = {"存储": 0, "语义": 0}
        self.告警 = []

    def 关(self):
        self._tmp.cleanup()

    # —— 三份假的读端：只认临时文件里写了什么，不碰真的库 ——

    def 假存储(self, q, nseg=8, ndoc=5, 告警=None):
        self.次数["存储"] += 1
        return {"segs": [{"anchor": self.库.read_bytes().decode("utf-8")}]}

    def 假语义_换名一次(self, q, k=8, floor=0.0):
        self.次数["语义"] += 1
        if self.次数["语义"] == 1:
            os.replace(str(self.向量新), str(self.向量))      # 读这一刻，换名第二件落地
        return {"segs": [{"anchor": self.向量.read_bytes().decode("utf-8")}]}

    def 假语义_不换(self, q, k=8, floor=0.0):
        self.次数["语义"] += 1
        return {"segs": [{"anchor": self.向量.read_bytes().decode("utf-8")}]}

    def 假语义_一直变(self, q, k=8, floor=0.0):
        self.次数["语义"] += 1
        n = self.次数["语义"]
        self.向量.write_bytes(b"VEC-OLD-" + b"x" * n)          # 每读一次大小都变
        os.utime(str(self.向量), ns=((1700000300 + n) * 10 ** 9,) * 2)
        return {"segs": [{"anchor": self.向量.read_bytes().decode("utf-8")}]}

    def _打补丁(self, 假语义):
        return (patch.object(存储, "库路", return_value=self.库),
                patch.object(语义, "索引路径", return_value=self.向量),
                patch.object(存储, "search", side_effect=self.假存储),
                patch.object(语义, "search", side_effect=假语义))

    def 读两路(self, 假语义):
        p1, p2, p3, p4 = self._打补丁(假语义)
        with p1, p2, p3, p4:
            return 候选池.读两路("问一句", 5, self.告警)

    def 读回退路(self, 假语义):
        p1, p2, p3, p4 = self._打补丁(假语义)
        with p1, p2, p3, p4, \
                patch.object(切问, "补词", side_effect=lambda q: (q, [])), \
                patch.object(找相关, "_回声处置",
                             side_effect=lambda q, segs, 跳过=None: (segs, [])):
            return 找相关._search("问一句", k=3, rerank=False, 告警=self.告警)


# ── 一、换名换到一半：头一次读跨过换名，整对重读一次后两路都是新的 ──
局 = _局()
try:
    r, v = 局.读两路(局.假语义_换名一次)
    核("换名换到一半：字面是新那批", r["segs"][0]["anchor"], "DB-NEW-BATCH")
    核("换名换到一半：向量也是新那批", v["segs"][0]["anchor"], "VEC-NEW")
    核("换名换到一半：旧向量已被换掉", 局.向量.read_bytes(), b"VEC-NEW")
    核("换名换到一半：只重读一次", 局.次数, {"存储": 2, "语义": 2})
    核("换名换到一半：对上了就不吵", 局.告警, [])
finally:
    局.关()

# ── 二、两次都对不上：只重读一次，照实报一句，仍交回读到的，不抛 ──
局 = _局()
try:
    r, v = 局.读两路(局.假语义_一直变)
    核("两次都对不上：只重读一次，不无限重试", 局.次数, {"存储": 2, "语义": 2})
    核("两次都对不上：只报一句", len(局.告警), 1)
    核("两次都对不上：报的是「这一批没对齐」", 局.告警 and "这一批没对齐" in 局.告警[0], True)
    核("两次都对不上：仍交回读到的向量", v["segs"][0]["anchor"].startswith("VEC-OLD-"), True)
    核("两次都对不上：没抛，字面结果还在", r["segs"][0]["anchor"], "DB-NEW-BATCH")
finally:
    局.关()

# ── 三、没换名：默认单次读，不重读、不吵 ──
局 = _局()
try:
    _写(局.向量, b"VEC-NEW", 1700000200)                     # 一开始就是同一批
    r, v = 局.读两路(局.假语义_不换)
    核("没换名：只读一次", 局.次数, {"存储": 1, "语义": 1})
    核("没换名：字面照旧", r["segs"][0]["anchor"], "DB-NEW-BATCH")
    核("没换名：向量照旧", v["segs"][0]["anchor"], "VEC-NEW")
    核("没换名：不吵", 局.告警, [])
finally:
    局.关()

# ── 四、找相关的回退路（rerank=False/重排出错）：混批也整段重读一次 ──
局 = _局()
try:
    out = 局.读回退路(局.假语义_换名一次)
    anchors = {s["anchor"] for s in out["segs"]}
    核("回退路：混批也重读一次", 局.次数, {"存储": 2, "语义": 2})
    核("回退路：两路都是换名后那一批", anchors, {"DB-NEW-BATCH", "VEC-NEW"})
    核("回退路：对上了就不吵", 局.告警, [])
finally:
    局.关()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
