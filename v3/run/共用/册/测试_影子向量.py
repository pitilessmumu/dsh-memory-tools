# coding: utf-8
"""影子建块认的是 VEC_INDEX（2026-11-30 10:22 修的那处）——三件事：

  1. `语义.索引路径()` 认 VEC_INDEX（向量池跟库一个口径的前提）；
  2. VEC_INDEX 指到不存在的文件时，`影子.建()` 当场说「向量池不在」，而不是照读生产那份；
  3. 影子.py 里不许再出现 `路径.向量()` 直接调用（防回退）。

跑法（工作区根下）：
  python .dsh-switchman\\v3\\run\\共用\\册\\测试_影子向量.py

不读写真库、不建向量：第 2 条在「池不在」那一步就返回了。
"""
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from 共用.册 import 影子, 语义  # noqa: E402

错 = []
项 = [0]


def 要(名, 实, 期):
    项[0] += 1
    if 实 != 期:
        错.append("%s：要 %r，得到 %r" % (名, 期, 实))
    print("%s %s" % ("✅" if 实 == 期 else "❌", 名))


旧 = os.environ.get("VEC_INDEX")
临时 = os.path.join(tempfile.mkdtemp(prefix="影子向量-测-"), "不该存在.npz")
try:
    os.environ["VEC_INDEX"] = 临时
    要("语义.索引路径 认 VEC_INDEX", str(语义.索引路径()), 临时)

    果 = 影子.建()
    要("池不在时不往下走", bool(果.get("成")), False)
    要("池不在时说清是向量池", "向量池不在" in str(果.get("说") or ""), True)
finally:
    if 旧 is None:
        os.environ.pop("VEC_INDEX", None)
    else:
        os.environ["VEC_INDEX"] = 旧

# ---------------------------------------------------------------- 缓存随文件在不在失效
旧缓存 = dict(影子._cache)
原文件 = 影子._文件
缓存目录 = tempfile.mkdtemp(prefix="影子缓存-测-")
_npz = pathlib.Path(缓存目录) / "shadow.npz"
_jsn = pathlib.Path(缓存目录) / "shadow.json"
try:
    import numpy as np
    影子._文件 = lambda: (_npz, _jsn)
    影子._cache.clear()
    要("影子缺件时是空", 影子.count(), 0)
    np.savez_compressed(str(_npz), vecs=np.asarray([[1.0, 0.0], [0.0, 1.0]]))
    io.open(str(_jsn), "w", encoding="utf-8", newline="\n").write(
        json.dumps({"items": [{"q": "一", "parent": "p1"},
                              {"q": "二", "parent": "p2"}]}, ensure_ascii=False))
    要("补上文件后同进程立刻看得见", 影子.count(), 2)
    os.remove(str(_jsn))
    要("文件撤走后缓存跟着失效", 影子.count(), 0)
finally:
    影子._文件 = 原文件
    影子._cache.clear()
    影子._cache.update(旧缓存)
    shutil.rmtree(缓存目录, ignore_errors=True)

# ---------------------------------------------------------------- search 先按 parent 去重再取前 k
原编码 = 影子.语义.encode
原载入 = 影子._load
try:
    import numpy as np
    影子.语义.encode = lambda qs, is_query=False: np.asarray([[1.0, 0.0]] * len(qs))
    影子._load = lambda: {
        "vecs": np.asarray([[1.0, 0.0], [0.9, 0.43589], [0.7, 0.71414], [0.5, 0.86603]]),
        "items": [{"parent": "A", "q": "a"}, {"parent": "A", "q": "a2"},
                  {"parent": "B", "q": "b"}, {"parent": "C", "q": "c"}],
        "warn": []}
    果 = 影子.search("问", k=2, floor=0.6)
    要("search 同一父只占一个名额", [x["parent"] for x in 果], ["A", "B"])
    要("search 去重后仍按相似度降序", [x["sim"] for x in 果], [1.0, 0.7])
finally:
    影子.语义.encode = 原编码
    影子._load = 原载入

源 = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "影子.py"),
             encoding="utf-8").read()
# 只看代码行：当初修这处的注释里就写着「路径.向量()」，按整份文本查会自己把自己判红。
调用行 = [x.strip() for x in 源.splitlines() if "路径.向量(" in x and not x.strip().startswith("#")]
要("影子不再直接拿 路径.向量()", 调用行, [])

print("-" * 40)
if 错:
    print("共 %d 项：不过 %d" % (项[0], len(错)))
    for x in 错:
        print("  " + x)
    sys.exit(1)
print("共 %d 项：过 %d、不过 0" % (项[0], 项[0]))
sys.exit(0)
