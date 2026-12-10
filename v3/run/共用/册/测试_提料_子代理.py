# coding: utf-8
"""提料子代理语料的回归测试：--只看 不写；重生成先拷后整批换名，失败不留半批。

2026-12-03 写，对的是全审第 37 步第 47 条：
  一、--只看 叠加 --生成子代理 时，原来照样清旧件、逐个拷新件——干跑把真数据改了；
  二、原来是先删旧再拷，拷到一半失败就只剩半批。现在先拷到同级临时目录再整批换名，
     换不上就把旧批挪回来。
只造临时目录和假剥会话件，不碰真提料间、真语料、真会话。

跑法（cwd 随便）：
    python .dsh-switchman\\v3\\run\\共用\\册\\测试_提料_子代理.py
"""
import contextlib
import importlib
import io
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


临时 = Path(tempfile.mkdtemp(prefix="提料子代理-"))
假剥 = 临时 / "假剥会话.py"
假剥.write_text(
    "# -*- coding: utf-8 -*-\n"
    "import os, sys\n"
    "收, 出 = sys.argv[1], sys.argv[2]\n"
    "os.makedirs(os.path.join(出, 'corpus'), exist_ok=True)\n"
    "open(os.path.join(出, 'corpus', 's.md'), 'w', encoding='utf-8').write(\n"
    "    '## [s-001] 木木 2026-11-30 10:00:00\\n\\n新话\\n\\n')\n"
    "if os.environ.get('FAKE_SUB') == '1':\n"
    "    d = os.path.join(出, 'subagent-corpus'); os.makedirs(d, exist_ok=True)\n"
    "    open(os.path.join(d, 'aaa.md'), 'w', encoding='utf-8').write('先拷进去的\\n')\n"
    "    if os.environ.get('FAKE_BAD') == '1':\n"
    "        os.makedirs(os.path.join(d, 'zzz.md'))\n"
    "    open(os.path.join(d, 'sub.md'), 'w', encoding='utf-8').write(\n"
    "        '## [sub-001] 二夏 2026-11-30 10:00:00\\n\\n子代理新话\\n\\n')\n"
    "print('sessions=1 segs=1')\n",
    encoding="utf-8")

原 = (提料.路径.工作, 提料.路径.会话, 提料.路径.剥会话器, 提料.路径.语料,
     提料.原始们)
提料.路径.剥会话器 = lambda: 假剥


def 备会话(case):
    """给 跑 一件真的（临时）原始流，解压那步能过；剥会话还是假件。"""
    z = case / "sessions" / "fake.zstd"
    z.parent.mkdir(parents=True, exist_ok=True)
    z.write_bytes(zstandard.ZstdCompressor().compress(b"{}\n"))
    提料.原始们 = lambda: [("fake", str(z))]


def 备(case, 旧文="旧批"):
    # 跟 跑 里 子真 = 路径.语料().parent / "subagent-corpus" 同一个位置
    子真 = case / "subagent-corpus"
    子真.mkdir(parents=True, exist_ok=True)
    (子真 / "old.md").write_text(旧文, encoding="utf-8")
    return 子真


def 跑(case, argv, 有子):
    os.environ["FAKE_SUB"] = "1" if 有子 else "0"
    提料.路径.工作 = lambda: case
    提料.路径.会话 = lambda: case / "sessions"
    提料.路径.语料 = lambda: case / "语料"
    备会话(case)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            码 = 提料.跑(argv)
    finally:
        os.environ.pop("FAKE_SUB", None)
    return 码, buf.getvalue()


try:
    # ---- A. --只看 + --生成子代理：一份都不动 ----
    case = 临时 / "A"
    子真 = 备(case)
    码, 出话 = 跑(case, ["--只看", "--生成子代理"], 有子=True)
    核("只看退 0", 码, 0)
    核("只看没清旧批", (子真 / "old.md").is_file()
       and (子真 / "old.md").read_text(encoding="utf-8") == "旧批", True)
    核("只看没写新批", (子真 / "sub.md").exists(), False)
    核("只看的话里说明了", "--只看" in 出话, True)

    # ---- B. 正常生成：整批换，旧件清掉、不留临时目录 ----
    case = 临时 / "B"
    子真 = 备(case)
    码, 出话 = 跑(case, ["--生成子代理"], 有子=True)
    核("生成退 0", 码, 0)
    核("新批写上了", (子真 / "sub.md").is_file(), True)
    核("旧批清掉了", (子真 / "old.md").exists(), False)
    核("没留 .new-tmp/.old-tmp", list(子真.parent.glob("subagent-corpus.*-tmp")), [])

    # ---- C. 拷到一半失败：旧批一个字不动，也不留半批 ----
    case = 临时 / "C"
    子真 = 备(case)
    抛了 = False
    提料.路径.工作 = lambda: case
    提料.路径.会话 = lambda: case / "sessions"
    提料.路径.语料 = lambda: case / "语料"
    备会话(case)
    os.environ["FAKE_SUB"] = "1"
    os.environ["FAKE_BAD"] = "1"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            提料.跑(["--生成子代理"])
    except Exception:
        抛了 = True
    finally:
        os.environ.pop("FAKE_SUB", None)
        os.environ.pop("FAKE_BAD", None)
    核("拷失败会抛出来（不吞）", 抛了, True)
    核("旧批原样还在", (子真 / "old.md").is_file()
       and (子真 / "old.md").read_text(encoding="utf-8") == "旧批", True)
    核("没混进半批", (子真 / "aaa.md").exists() or (子真 / "sub.md").exists(), False)
    核("没留临时目录", list(子真.parent.glob("subagent-corpus.*-tmp")), [])

    # ---- D. 这趟没有子代理段：旧批照旧，不写 ----
    case = 临时 / "D"
    子真 = 备(case)
    码, 出话 = 跑(case, ["--生成子代理"], 有子=False)
    核("没子代理段仍退 0", 码, 0)
    核("旧批没动", (子真 / "old.md").is_file(), True)
    核("话里说没写", "没有子代理段" in 出话, True)
finally:
    提料.路径.工作, 提料.路径.会话, 提料.路径.剥会话器, 提料.路径.语料, \
        提料.原始们 = 原

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
