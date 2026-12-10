# -*- coding: utf-8 -*-
"""语义册的自测：分数必须跟它算分时那份正文绑在一起（全审 59-y ①②）。

判据：箱里的向量只许配箱里那份正文。同锚的语料正文是另一份时，不许把箱的分贴到
它身上（旧代码 `segs.get(a) or _箱段.get(a)` 就是这个病）；箱里找不到正文的分数
不用，并在结果里报出来。

只造临时 npz / 假箱、替身 encode，不碰真向量池、不加载模型。跑法（工作区根下）：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_语义.py
"""
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

import numpy as np  # noqa: E402

from 共用.册 import 语义, 暂存箱  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


# ── 一、箱分只配箱正文（同锚的语料正文不许顶上来）──────────────────────
临时 = tempfile.mkdtemp(prefix="语义-")
npz = os.path.join(临时, "emb.npz")
np.savez_compressed(
    npz,
    anchors=np.array(["主-A"]),
    vecs=np.array([[0.95, 0.0]], dtype=np.float32),
    fps=np.array([语义._文印("主库正文")]))

原 = (语义.索引路径, 语义.encode, 语义._parse_segments,
      暂存箱.读箱向量, 暂存箱.读箱)
try:
    语义.索引路径 = lambda: Path(npz)
    语义.encode = lambda texts, is_query=False, batch=16: np.asarray(
        [[1.0, 0.0]] * len(texts), dtype=np.float32)
    语义._parse_segments = lambda: [
        ("主-A", {"anchor": "主-A", "text": "主库正文", "kind": "原文", "time": "t1"}),
        # 同锚、另一份正文：箱里是新的，语料里还是旧的。
        ("箱-B", {"anchor": "箱-B", "text": "语料里的旧正文", "kind": "原文", "time": "t2"}),
        # 同锚同文：两边一样，配哪份都对。
        ("箱-E", {"anchor": "箱-E", "text": "两边一样的正文", "kind": "原文", "time": "t5"}),
    ]
    暂存箱.读箱向量 = lambda: (
        ["箱-B", "箱-C", "箱-D", "箱-E"],
        np.array([[0.90, 0.0], [0.80, 0.0], [0.70, 0.0], [0.60, 0.0]],
                 dtype=np.float32),
        [语义._文印("箱里的新正文"), 语义._文印("箱-C 的正文"),
         语义._文印("   "), 语义._文印("两边一样的正文")])
    暂存箱.读箱 = lambda: {"segs": [
        {"anchor": "箱-B", "text": "箱里的新正文", "kind": "原文", "time": "t2"},
        {"anchor": "箱-D", "text": "   ", "kind": "原文", "time": "t4"},
        {"anchor": "箱-E", "text": "两边一样的正文", "kind": "原文", "time": "t5"},
    ]}
    果 = 语义.search("q", k=10)
    by = {s["anchor"]: s for s in 果["segs"]}
    核("主库分配主库正文", (by.get("主-A") or {}).get("text"), "主库正文")
    核("主库那条不自报 staged", (by.get("主-A") or {}).get("staged"), None)
    核("箱分配箱正文（不拿语料同锚的旧正文顶）",
       (by.get("箱-B") or {}).get("text"), "箱里的新正文")
    核("箱那条自报 staged", (by.get("箱-B") or {}).get("staged"), True)
    核("箱分带的是箱的分", (by.get("箱-B") or {}).get("score"), 0.9)
    核("箱里没有正文的那份分不用", "箱-C" in by, False)
    核("空正文也不用", "箱-D" in by, False)
    核("两边同文照常配", (by.get("箱-E") or {}).get("text"), "两边一样的正文")
    弃锚 = [x["anchor"] for x in 果.get("弃") or []]
    核("不用掉的分报出来", sorted(弃锚), ["箱-C", "箱-D"])

    # 箱段读失败（箱向量还在）→ 箱分全部落空，不许拿语料正文接分
    暂存箱.读箱 = lambda: {"segs": []}
    果2 = 语义.search("q", k=10)
    核("箱正文读不到时箱分一条都不出",
       [s["anchor"] for s in 果2["segs"] if s.get("staged")], [])
    核("箱正文读不到时全部报出来",
       sorted(x["anchor"] for x in 果2.get("弃") or []),
       ["箱-B", "箱-C", "箱-D", "箱-E"])
finally:
    (语义.索引路径, 语义.encode, 语义._parse_segments,
     暂存箱.读箱向量, 暂存箱.读箱) = 原
    import shutil
    shutil.rmtree(临时, ignore_errors=True)

# ── 二、切块步长非法：不许跳正文、不许崩（全审 59-y ②）──────────────
_文 = "".join(chr(0x4E00 + i) for i in range(36))     # 36 个互不相同的字


def _切(块, 步, 文=_文):
    os.environ["VEC_CHUNK"] = str(块)
    os.environ["VEC_STRIDE"] = str(步)
    return 语义.chunks_of(文)


_旧块, _旧步 = os.environ.get("VEC_CHUNK"), os.environ.get("VEC_STRIDE")
try:
    _c = _切(10, 0)
    核("步长为零不崩", isinstance(_c, list), True)
    核("步长为零不漏字", "".join(_c), _文)

    _c = _切(10, 25)
    核("步长大于块长不跳正文", "".join(_c), _文)

    _c = _切(10, 4)
    核("步长合法时照旧有重叠", len("".join(_c)) > len(_文), True)
    核("重叠时每个字都进过块", all(ch in "".join(_c) for ch in _文), True)

    _c = _切(0, 5)
    核("块长非法回默认、整段不丢", "".join(_c), _文)

    _c = _切("abc", "xyz")
    核("环境变量不是数字也不崩", "".join(_c), _文)
finally:
    for _k, _v in (("VEC_CHUNK", _旧块), ("VEC_STRIDE", _旧步)):
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v

# ── 三、旧格式池（没有 fps 列）→ 明确判「旧池，要重建」，不拿它算分 ──────
import shutil  # noqa: E402

临时3 = tempfile.mkdtemp(prefix="语义-旧-")
npz3 = os.path.join(临时3, "emb.npz")
np.savez_compressed(
    npz3,
    anchors=np.array(["旧-A"]),
    vecs=np.array([[1.0, 0.0]], dtype=np.float32))
原3 = (语义.索引路径, 语义.encode, 语义._parse_segments, 暂存箱.读箱向量)
try:
    语义.索引路径 = lambda: Path(npz3)
    语义.encode = lambda texts, is_query=False, batch=16: np.asarray(
        [[1.0, 0.0]] * len(texts), dtype=np.float32)
    语义._parse_segments = lambda: [
        ("旧-A", {"anchor": "旧-A", "text": "当前正文", "kind": "原文", "time": "t"})]
    暂存箱.读箱向量 = lambda: ([], None, None)
    果3 = 语义.search("q", k=10)
    核("旧池：话里点名旧格式", "旧格式" in str(果3.get("err") or ""), True)
    核("旧池：话里点名重建", "重建" in str(果3.get("err") or ""), True)
    核("旧池：一条分都不给", 果3.get("segs"), [])
finally:
    (语义.索引路径, 语义.encode, 语义._parse_segments, 暂存箱.读箱向量) = 原3
    shutil.rmtree(临时3, ignore_errors=True)

# ── 四、同锚正文换了、池没重建：旧主题的高分不许贴到新正文上 ────────────
临时4 = tempfile.mkdtemp(prefix="语义-换文-")
npz4 = os.path.join(临时4, "emb.npz")
np.savez_compressed(
    npz4,
    anchors=np.array(["旧-A", "新-B"]),
    vecs=np.array([[0.99, 0.0], [0.50, 0.0]], dtype=np.float32),
    fps=np.array([语义._文印("旧主题正文"), 语义._文印("新主题正文")]))
原4 = (语义.索引路径, 语义.encode, 语义._parse_segments, 暂存箱.读箱向量)
try:
    语义.索引路径 = lambda: Path(npz4)
    语义.encode = lambda texts, is_query=False, batch=16: np.asarray(
        [[1.0, 0.0]] * len(texts), dtype=np.float32)
    语义._parse_segments = lambda: [
        ("旧-A", {"anchor": "旧-A", "text": "完全另一主题的正文",
                  "kind": "原文", "time": "t1"}),
        ("新-B", {"anchor": "新-B", "text": "新主题正文",
                  "kind": "原文", "time": "t2"}),
    ]
    暂存箱.读箱向量 = lambda: ([], None, None)
    果4 = 语义.search("q", k=10)
    by4 = {s["anchor"]: s for s in 果4["segs"]}
    核("同锚换文：旧主题的 0.99 不返回", "旧-A" in by4, False)
    核("同锚换文：失配的锚要报出来", "旧-A" in (果4.get("失配") or []), True)
    核("同锚换文：指纹对得上的照常给分",
       (by4.get("新-B") or {}).get("score"), 0.5)
finally:
    (语义.索引路径, 语义.encode, 语义._parse_segments, 暂存箱.读箱向量) = 原4
    shutil.rmtree(临时4, ignore_errors=True)

# ── 五、建池时真的把指纹写进 npz ──────────────────────────────────────
临时5 = tempfile.mkdtemp(prefix="语义-建-")
npz5 = os.path.join(临时5, "emb.npz")
原5 = (语义.索引路径, 语义.encode, 语义._parse_segments)
try:
    语义.索引路径 = lambda: Path(npz5)
    语义.encode = lambda texts, is_query=False, batch=16: np.zeros(
        (len(texts), 2), dtype=np.float32)
    语义._parse_segments = lambda: [
        ("建-A", {"anchor": "建-A", "text": "正文甲", "kind": "原文"}),
        ("建-B", {"anchor": "建-B", "text": "正文乙", "kind": "原文"}),
    ]
    账5 = 语义.build(强=True)
    with np.load(npz5, allow_pickle=True) as z5:
        指纹 = [str(x) for x in z5["fps"]]
    核("建池：每行正文指纹都落进池",
       指纹, [语义._文印("正文甲"), 语义._文印("正文乙")])
    核("建池：回账仍是重建", 账5.get("重建"), True)
finally:
    (语义.索引路径, 语义.encode, 语义._parse_segments) = 原5
    shutil.rmtree(临时5, ignore_errors=True)

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
