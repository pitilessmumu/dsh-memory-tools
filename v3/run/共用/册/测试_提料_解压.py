# coding: utf-8
"""提料解压的回归测试：返回的产物必须逐个真在盘上，缺了当失败、不许空料算成功。

2026-12-03 写，对的是全审第 37 步第 46 条：
  解压们 原来先把 (名, 出) 记进结果、源不在/为空就 continue，结果里带着根本不存在的
  输出；剥会话/并入 照常按成功走，等于拿空料报成功。现在返回 (产物, 缺)：
  每件都验存在且非空，缺的进第二个返回值，跑 遇到缺件当场退 1。
只造临时目录和临时压缩包，不碰真提料间、真语料、真会话。

跑法（cwd 随便）：
    python .dsh-switchman\\v3\\run\\共用\\册\\测试_提料_解压.py
"""
import importlib
import os
import sys
import tempfile
from pathlib import Path

import zstandard

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
提料 = importlib.import_module("共用.册.提料")

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


临时 = Path(tempfile.mkdtemp(prefix="提料解压-"))


def 压(路径, 文=b'{"type":"message"}\n'):
    p = Path(路径)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(zstandard.ZstdCompressor().compress(文))
    return p


# ---- 1. 正常解压：返回的产物真在 ----
case = 临时 / "正常"
z1 = 压(case / "src" / "aaa.zstd")
果, 缺 = 提料.解压们([("aaa", str(z1))], case / "收")
核("正常解压不缺", 缺, [])
核("返回一件且文件存在非空", len(果) == 1 and Path(果[0][1]).is_file()
   and Path(果[0][1]).stat().st_size > 0, True)

# ---- 2. 源不在、也没缓存：不许说「有产物」 ----
case = 临时 / "缺源"
果, 缺 = 提料.解压们([("bbb", str(case / "src" / "没有.zstd"))], case / "收")
核("源不在时结果里没有假产物", 果, [])
核("缺被报出来", [x[0] for x in 缺], ["bbb"])

# ---- 3. 源是 0 字节、也没缓存 ----
case = 临时 / "空源"
空 = case / "src" / "ccc.zstd"
空.parent.mkdir(parents=True, exist_ok=True)
空.write_bytes(b"")
果, 缺 = 提料.解压们([("ccc", str(空))], case / "收")
核("空源不算产物", 果, [])
核("空源被报缺", [x[0] for x in 缺], ["ccc"])

# ---- 4. 源不在但旧缓存在：沿用缓存，不算缺 ----
case = 临时 / "沿用缓存"
收 = case / "收"
收.mkdir(parents=True)
(收 / "session-ddd.jsonl").write_bytes(b'{"ok":1}\n')
果, 缺 = 提料.解压们([("ddd", str(case / "src" / "没有.zstd"))], 收)
核("旧缓存能沿用", [Path(p).name for _, p in 果], ["session-ddd.jsonl"])
核("沿用缓存不算缺", 缺, [])

# ---- 5. 坏压缩包：报缺、不留 .part ----
case = 临时 / "坏包"
坏包 = case / "src" / "eee.zstd"
坏包.parent.mkdir(parents=True, exist_ok=True)
坏包.write_bytes(b"not a zstd stream")
果, 缺 = 提料.解压们([("eee", str(坏包))], case / "收")
核("坏包没算成功", 果, [])
核("坏包被报缺", len(缺) == 1 and "解压失败" in 缺[0][1], True)
核("坏包不留 .part", list((case / "收").glob("*.part")), [])

# ---- 6. 逐件验存在 ----
case = 临时 / "逐件验"
z6a = 压(case / "src" / "f1.zstd")
z6b = 压(case / "src" / "f2.zstd")
果, 缺 = 提料.解压们([("f1", str(z6a)), ("f2", str(z6b))], case / "收")
核("逐件验存在", (len(果), 缺,
   all(Path(p).is_file() and Path(p).stat().st_size > 0 for _, p in 果)), (2, [], True))

# ---- 7. 跑 遇到缺产物就当场退 1，不往下剥 ----
case = 临时 / "跑失败"
原 = (提料.路径.工作, 提料.路径.会话, 提料.路径.剥会话器, 提料.原始们)
提料.路径.工作 = lambda: case
提料.路径.会话 = lambda: case / "sessions"
提料.路径.剥会话器 = lambda: case / "没有剥会话.py"
提料.原始们 = lambda: [("ggg", str(case / "sessions" / "没有.zstd"))]
try:
    码 = 提料.跑(["--不解压"])
finally:
    提料.路径.工作, 提料.路径.会话, 提料.路径.剥会话器, 提料.原始们 = 原
核("缺产物时 跑 退 1", 码, 1)
核("缺产物时没生成出/corpus", (case / "提料" / "出" / "corpus").exists(), False)

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
