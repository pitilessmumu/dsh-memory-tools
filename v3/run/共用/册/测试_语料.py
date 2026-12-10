# coding: utf-8
"""语料生成器的桩测：先校验、后落盘；校验失败时上一份可用语料一个字节都不许动。

跑法（工作区根下）：
  $env:PYTHONPATH="<工作区>\\.dsh-switchman\\v3\\run;.dsh-switchman\\v3"
  $env:PYTHONIOENCODING="utf-8"
  python -B .dsh-switchman\\v3\\run\\共用\\册\\测试_语料.py

只造临时目录（记忆、状态、回执、轴、语料），把 语料 模块的 OUT/MEM/状态/STAMPF/
RECEIPT_DIRS 和 路径.轴正本 指过去，不碰生产语料、生产记忆、真 state。
钉的是 2026-12-03 全审 58 批第 3 条：语料校验失败退出了、嘴上说「不换库」，
可「上次可用的语料」在失败之前就被新文件覆盖了。现在先写暂存，校验全过才换。
"""
import atexit
import contextlib
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

from 共用.册 import 路径
from 共用.册 import 语料

底们 = []
错 = []
过 = [0]

原 = {
    "OUT": 语料.OUT,
    "MEM": 语料.MEM,
    "状态": 语料.状态,
    "STAMPF": 语料.STAMPF,
    "RECEIPT_DIRS": 语料.RECEIPT_DIRS,
    "轴正本": 路径.轴正本,
}


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 新根(名):
    路 = tempfile.mkdtemp(prefix="语料-测-" + 名 + "-")
    底们.append(路)
    return Path(路)


def 造源(根, 轴文=True):
    """造一份最小的正本：14 份记忆、决策索引、空回执目录、轴正本。"""
    mem = 根 / "记忆"
    st = 根 / "state"
    回执 = 根 / "回执"
    轴 = 根 / "轴"
    for d in (mem, st, 回执, 轴):
        d.mkdir(parents=True, exist_ok=True)
    for 名, _sid, _kind in 语料.FILES:
        if 名 == "决策索引":
            continue
        (mem / (名 + ".md")).write_text(
            "# %s\n\n## 一段（2026-12-01 定）\n\n%s\n" % (名, "这是一段有实义内容的正文。" * 4),
            encoding="utf-8")
    (st / "决策索引.md").write_text(
        "# 决策索引\n\n## 一件.py\n\n- 某个决定（2026-12-01，因为现场需要决定）\n",
        encoding="utf-8")
    if 轴文:
        (轴 / "2026-12-01.md").write_text(
            "# 轴 · 2026-12-01\n\n- 2026-12-01 10:00-10:30 [aaaaaaaa] 做了什么\n",
            encoding="utf-8")
    return {"根": 根, "记忆": mem, "状态": st, "回执": 回执, "轴": 轴,
            "语料": 根 / "corpus"}


def 指(源):
    """把语料模块的输入输出全指到临时目录，清掉上一趟的全局账。"""
    语料.OUT = 源["语料"]
    语料.MEM = 源["记忆"]
    语料.状态 = 源["状态"]
    语料.STAMPF = 源["状态"] / "段日期.json"
    语料.RECEIPT_DIRS = [(源["回执"], "ac000006", "回执")]
    语料.MISSING[:] = []
    语料.MISS[:] = []
    语料.STAMPS_EXTRA.clear()
    语料.STAMPS = {}
    路径.轴正本 = lambda: 源["轴"]


def 跑(源):
    """真跑 main()，吞掉进度输出（只关心落盘结果）。"""
    指(源)
    with contextlib.redirect_stdout(io.StringIO()):
        return 语料.main()


def 暂存目录(源):
    return 源["语料"].with_name(源["语料"].name + ".暂存-%d" % os.getpid())


# ---------------------------------------------------------------- a. 校验全过：整批换进语料目录
根 = 新根("全过")
源 = 造源(根)
# 预置旧产物和旧元数据：正常路径要断言「整批都换成新的」，不是只多出新件。
源["语料"].mkdir(parents=True)
旧规 = 源["语料"] / "ac000003.md"
旧规.write_text("旧的规则语料\n", encoding="utf-8")
(源["状态"] / "段日期.json").write_text('{"旧段": "2000-01-01"}\n', encoding="utf-8")
旧账字节 = (源["状态"] / "段日期.json").read_bytes()
(源["状态"] / "缺日期.md").write_text("旧的缺日期清单\n", encoding="utf-8")
跑(源)
核("全过-退出正常", True, True)
核("全过-语料目录在", 源["语料"].is_dir(), True)
核("全过-规矩册写出来了", (源["语料"] / "ac000001.md").is_file(), True)
核("全过-决策索引写出来了", (源["语料"] / "ac000014.md").is_file(), True)
核("全过-旧的规则语料被整批换成新的",
   "旧的规则语料" not in 旧规.read_text(encoding="utf-8"), True)
核("全过-日期账重写成本趟的",
   (源["状态"] / "段日期.json").read_bytes() != 旧账字节, True)
核("全过-缺日期清单重写了",
   "旧的缺日期清单" not in (源["状态"] / "缺日期.md").read_text(encoding="utf-8"), True)
核("全过-暂存目录已清", 暂存目录(源).exists(), False)
核("全过-段日期账写了", 语料.STAMPF.is_file(), True)

# ---------------------------------------------------------------- b. 轴一行都没认上：旧语料不许动
根 = 新根("轴空")
源 = 造源(根, 轴文=False)          # 轴目录在，但一行都认不上 → 硬闸退
源["语料"].mkdir(parents=True)
旧件 = 源["语料"] / "ac000001.md"
旧件.write_text("上一份可用的语料\n", encoding="utf-8")
旧字节 = 旧件.read_bytes()
退 = None
try:
    跑(源)
except SystemExit as e:
    退 = e
核("轴空-确实退了", isinstance(退, SystemExit), True)
核("轴空-退话说格式没认上", "轴一行都没认上" in str(getattr(退, "code", "")), True)
核("轴空-旧语料原样", 旧件.read_bytes(), 旧字节)
核("轴空-没多出新件", (源["语料"] / "ac000003.md").exists(), False)
核("轴空-暂存目录已清", 暂存目录(源).exists(), False)
核("轴空-缺日期清单没写", (源["状态"] / "缺日期.md").exists(), False)

# ---------------------------------------------------------------- c. 缺输入：校验栽在最后，旧语料也不许动
根 = 新根("缺输入")
源 = 造源(根)
(源["记忆"] / "规则.md").unlink()     # 少一份正本 → MISSING 非空
源["语料"].mkdir(parents=True)
旧件 = 源["语料"] / "ac000001.md"
旧件.write_text("上一份可用的语料\n", encoding="utf-8")
旧字节 = 旧件.read_bytes()
退 = None
try:
    跑(源)
except SystemExit as e:
    退 = e
核("缺输入-确实退了", isinstance(退, SystemExit), True)
核("缺输入-退码是 1", getattr(退, "code", None), 1)
核("缺输入-旧语料原样", 旧件.read_bytes(), 旧字节)
核("缺输入-没多出新件", (源["语料"] / "ac000003.md").exists(), False)
核("缺输入-暂存目录已清", 暂存目录(源).exists(), False)


# ---------------------------------------------------------------- d. 标题日期没补零：写出去前补成两位
# 2026-12-03 全审第 5 条：`2026-1-5` 原样写进段头，下游 切词.SEG_RE 只认 `YYYY-MM-DD`，
# 这一段会被并进上一段正文。现在 语料.补零日 在写盘前统一补零。
根 = 新根("补零")
源 = 造源(根)
(源["记忆"] / "规则.md").write_text(
    "# 规则\n\n## 一段（2026-1-5 定）\n\n%s\n" % ("这是一段有实义内容的正文。" * 4),
    encoding="utf-8")
跑(源)
文 = (源["语料"] / "ac000003.md").read_text(encoding="utf-8")
头行 = next(行 for 行 in 文.splitlines() if 行.startswith("## [ac000003-"))
核("补零-段头写 2026-01-05", " 2026-01-05 00:00:00" in 头行, True)
核("补零-段头不再写 2026-1-5", " 2026-1-5 " in 头行, False)
核("补零-这一段正文还在", "这是一段有实义内容的正文" in 文, True)


# ---------------------------------------------------------------- e. 第二次替换就失败：整批回滚
# 2026-12-03 全审64 第二条：以前逐个 os.replace，甲换上了、乙失败，语料目录就新旧混合，
# 日期账可能也早写下了。现在先备份全部目标、逐个换名，任一失败按备份恢复全部；
# 日期账和缺日期清单做临时件跟产物同一次提交，也在回滚范围里。
根 = 新根("换名炸")
源 = 造源(根)
源["语料"].mkdir(parents=True)
旧件 = {}
for 名 in ("ac000001.md", "ac000003.md"):
    旧件[名] = ("旧内容 " + 名 + "\n").encode("utf-8")
    (源["语料"] / 名).write_bytes(旧件[名])
旧账 = '{"旧段": "2000-01-01"}\n'
(源["状态"] / "段日期.json").write_text(旧账, encoding="utf-8")
旧缺 = "旧的缺日期清单\n"
(源["状态"] / "缺日期.md").write_text(旧缺, encoding="utf-8")

原换名 = 语料._换名
暂 = 暂存目录(源)
次 = [0]


def 坏换名(源路, 目标):
    if Path(源路).parent == 暂:
        次[0] += 1
        if 次[0] == 2:
            raise OSError(28, "模拟磁盘满（注入）")
    return 原换名(源路, 目标)


退 = None
语料._换名 = 坏换名
try:
    try:
        跑(源)
    except OSError as e:
        退 = e
finally:
    语料._换名 = 原换名
核("换名炸-确实失败了", isinstance(退, OSError), True)
核("换名炸-真换到第二下才炸", 次[0], 2)
核("换名炸-旧件每个字节都没变",
   {名: (源["语料"] / 名).read_bytes() for 名 in 旧件}, 旧件)
核("换名炸-没多出新件",
   sorted(p.name for p in 源["语料"].glob("*.md")), ["ac000001.md", "ac000003.md"])
核("换名炸-日期账没变",
   (源["状态"] / "段日期.json").read_text(encoding="utf-8"), 旧账)
核("换名炸-缺日期清单没变",
   (源["状态"] / "缺日期.md").read_text(encoding="utf-8"), 旧缺)
核("换名炸-暂存目录已清", 暂存目录(源).exists(), False)
核("换名炸-备份目录没留", list(源["语料"].parent.glob(".语料提交-*")), [])
核("换名炸-state 没留临时件", list(源["状态"].glob(".*.tmp-*")), [])


# ---------------------------------------------------------------- 收尾
def _清场():
    语料.OUT = 原["OUT"]
    语料.MEM = 原["MEM"]
    语料.状态 = 原["状态"]
    语料.STAMPF = 原["STAMPF"]
    语料.RECEIPT_DIRS = 原["RECEIPT_DIRS"]
    路径.轴正本 = 原["轴正本"]
    语料.MISSING[:] = []
    语料.MISS[:] = []
    for p in 底们:
        shutil.rmtree(p, ignore_errors=True)


atexit.register(_清场)

总 = 过[0] + len(错)
print("语料测试 共 %d 项：过 %d、不过 %d，退 %d"
      % (总, 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
print("合计：过 %d 败 %d" % (过[0], len(错)))
sys.exit(1 if 错 else 0)
