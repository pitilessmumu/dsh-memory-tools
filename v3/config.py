# -*- coding: utf-8 -*-
"""路径和配置：一个地方说了算，别在十个文件里各写一遍。

这是什么东西：全项目唯一一处「路径从哪儿来」的定义。它不 import 本项目任何模块，
依赖方向是单向的——所有人都来拿，它谁也不找。

2026-11-04 改硬了一处：**找不到根就报错，不再猜**。原来最后一句是「什么都找不到就
当代码在根下面一层」，猜错了也不喊；十六个模块拿着错路径往下跑，建库报成功、检索全空，
错题本 LOCAL-075 就是这么来的。宁可 import 就崩，也不要带着错路径活着。

根目录怎么找：优先看环境变量 `ERXIA_HOME`；没设就从本文件往上走，找到同时能看见
`origin` 或 `lab` 的那一层当根。这样你放在 D 盘、放在别的目录名下面都行。

    erxia-memory/          <- 根（ROOT）
      memory/              <- 代码（HERE），本文件就在这儿
      origin/              <- 语料：corpus/*.md + topics.md
      lab/                 <- 索引库、模型、答案簿，都是生成物，不进仓库
        index/mem.db
        models/bge-small-zh/
        models/bge-reranker/

环境变量（都有默认值，不设也能跑）：
    ERXIA_HOME     根目录
    DB_INDEX       索引库位置，重建时指到临时库
    ERXIA_MODELS   模型目录
    VEC_MODEL      语义模型目录
    RERANK_MODEL   重排模型目录
    ZHIPU_KEY      定位层用的云端 key（不设就读 lab/secrets/zhipu.key，也没有就跳过定位）
    SRC_MAP        来源登记表（群聊拒收那张，默认 lab/来源.json）
    ALLOW_GROUP    设为 1 才收群聊内容
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


class ConfigError(RuntimeError):
    """路径或配置不对。抛这个而不是 sys.exit：让调用方决定是退出还是换一条路。"""


def _find_root():
    """定根目录。找不到就抛 ConfigError——这里不猜（见文件头）。"""
    env = os.environ.get("ERXIA_HOME")
    if env:
        p = Path(env).resolve()
        if not p.is_dir():
            raise ConfigError("ERXIA_HOME 指的不是一个目录：%s" % p)
        return p
    p = HERE
    for _ in range(6):          # 往上最多走六层，够用了，别无限跑
        if (p / "origin").is_dir() or (p / "lab").is_dir():
            return p
        if p.parent == p:
            break
        p = p.parent
    raise ConfigError(
        "找不到根目录：从 %s 往上六层都没看见 origin/ 或 lab/。\n"
        "  要么设 ERXIA_HOME 指到仓库根，要么把代码放在含 origin/ 的那层下面。\n"
        "  这里故意不猜一个默认值——猜错了不会报错，只会让十六个模块一起走错路。" % HERE)


ROOT = _find_root()

# DECISION: 这台机器多一层「工作区根」 | when: 2026-11-04 | cause: 库和模型不在 ROOT 下
# 生产里五个文件各自算了一遍「工作区根」——三个套 dirname 三层、两个写死绝对路径——
# 六处的值当天对得上，但那是六份事实：哪天对不上不会报错，只会让某个模块悄悄读错目录。
# 仓库没有这一层（它的 ROOT 就是仓库根），所以这条差异只写在这儿，别处照仓库。
WS = ROOT.parent

ORIGIN = ROOT / "origin"
CORPUS = ORIGIN / "corpus"
TOPICS = ORIGIN / "topics.md"
# DECISION: 这台机器的 LAB 不在 ROOT 下 | when: 2026-11-04 | cause: 布局差异，不改会连锁死亡
# 仓库是 <根>/lab；这台机器是 <根的兄弟目录>/memory-lab（库 22MB 在那儿，搬不动也不该搬）。
# 差异只此一处：DB / MODELS / SRC_MAP 全从 LAB 派生，所以只换这一行就都对了。
LAB = Path(os.environ.get("ERXIA_LAB", str(ROOT.parent / "memory-lab")))
PROD_DB = LAB / "index" / "mem.db"

# DECISION: 工地沙箱 | when: 2026-11-08 | cause: 23:39 事故——默认值把生产库 unlink 了再重建
# 病根：DB 的默认值就是生产库，于是「不写 DB_INDEX」等于「指向生产库」，而省略一定会有人干。
# 现在分三档：显式 DB_INDEX 用它；在 v3 目录里跑（HERE.name == "v3"）落沙箱；其余（母版）落生产库。
# 另外一条硬线：算出来的目标只要是生产库，一律拒跑——动生产库是母版动作，要木木签字。
# 这条只在 v3 这份 config 里，母版那份不动；两份分叉是有意的。
SANDBOX_LAB = Path(os.environ.get("ERXIA_SANDBOX",
                                  str(ROOT.parent / ".dsh-switchman" / "sandbox-v3")))


# DECISION: 「在不在工地里」不看本文件在第几层 | when: 2026-11-12 | cause: 木木要搬库
# 旧写法是 `HERE.name == "v3"`——本文件一搬进子目录，这个名字就不叫 v3 了，于是落进
# else 指生产库、下一行当场抛拒跑：整个工地起不来，而且报的是「你要动生产库」，看不出真因。
# 认法跟找根同一套思路：往上走，见到「叫 v3 且下面有 run」的那层就是工地根，不数层数。
def _找工地根():
    for up in [HERE, *HERE.parents]:
        if up.name == "v3" and (up / "run").is_dir():
            return up
    return None


工地根 = _找工地根()          # 工地（v3）那棵树的根；不在工地里就是 None（母版那份 config 就是）
RUN = (工地根 or HERE) / "run"  # 戳、锁、重建脚本那层：工地里是 v3\run，独立拷贝时就在脚本旁边

_env_db = os.environ.get("DB_INDEX", "").strip()
if _env_db:
    _target = Path(_env_db).expanduser()
elif 工地根 is not None:
    _target = SANDBOX_LAB / "index" / "v3.db"
else:
    _target = PROD_DB
if _target.resolve() == PROD_DB.resolve():
    raise ConfigError(
        "拒跑：这个入口会写生产库 %s。\n"
        "  工地（v3）的库在 %s。\n"
        "  动生产库是母版动作，要木木签字；工地的活请在沙箱里跑。"
        % (PROD_DB, SANDBOX_LAB / "index" / "v3.db"))
DB = _target
MODELS = Path(os.environ.get("ERXIA_MODELS", str(LAB / "models")))
SECRETS = ROOT / "secrets"   # 这台机器的 key 在 .dsh-switchman\secrets\zhipu.key
SRC_MAP = Path(os.environ.get("SRC_MAP", str(LAB / "来源.json")))

__all__ = ["HERE", "ROOT", "WS", "ORIGIN", "CORPUS", "TOPICS", "LAB", "DB",
           "MODELS", "SECRETS", "SRC_MAP", "工地根", "RUN", "ConfigError", "check"]


def check(need_db=False):
    """开工前自检：该在的都在吗？缺东西当场抛 ConfigError，不返回半成品。

    这是什么东西：把「路径错了」这件事提前到入口处炸，而不是等某个模块拿着空路径
    去 connect、让 sqlite 静默建一个空库（LOCAL-075 / LOCAL-080）。
    调用时机：建库、注入、检索的命令行入口，第一行就调。
    need_db=True 时连索引库一起验（读库的场合用；建库时传 False）。
    """
    bad = []
    if not ORIGIN.is_dir():
        bad.append("缺语料根目录：%s" % ORIGIN)
    if not CORPUS.is_dir():
        bad.append("缺语料目录：%s" % CORPUS)
    elif not list(CORPUS.glob("*.md")):
        bad.append("语料目录里一个 .md 都没有：%s" % CORPUS)
    if not TOPICS.is_file():
        bad.append("缺事表：%s" % TOPICS)
    if bad:
        raise ConfigError("配置自检没过：\n  " + "\n  ".join(bad))
    try:
        LAB.mkdir(parents=True, exist_ok=True)
        DB.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ConfigError("建不出 lab 目录（%s）：%s" % (LAB, e))
    if need_db:
        if not DB.is_file():
            raise ConfigError("索引库还没建：%s\n  先跑 python db-build.py" % DB)
        if DB.stat().st_size == 0:
            raise ConfigError("索引库是 0 字节的空文件：%s\n"
                              "  这是 sqlite 建库失败留下的壳，删掉再跑 python db-build.py" % DB)
    return []


def key(name="zhipu"):
    """云端 key：先看环境变量，再看 lab/secrets/<name>.key。都没有就返回空串。"""
    env = os.environ.get(name.upper() + "_KEY") or os.environ.get("ERXIA_KEY")
    if env:
        return env.strip()
    p = SECRETS / (name + ".key")
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def 说配置():
    """路径和自检印成一块文字（2026-11-14 收进 main.py 的「配置」一扇门）。

    原来是本文件末尾那扇 `python config.py`：它执行在第 182 行「拔脐带」重定义之前，
    印的是旧路径。函数不一样——它在调用时才读全局，读到的是重定义之后的值。
    """
    行 = ["ROOT     %s  %s" % (ROOT, "有" if ROOT.is_dir() else "缺")]
    for k, v in [("CORPUS", CORPUS), ("TOPICS", TOPICS), ("LAB", LAB),
                 ("DB", DB), ("MODELS", MODELS), ("SRC_MAP", SRC_MAP),
                 ("AXIS_DIR", AXIS_DIR)]:
        行.append("%-8s %s  %s" % (k, v, "有" if Path(v).exists() else "缺"))
    try:
        check()
        行.append("自检：过")
    except ConfigError as e:
        行.append("自检：没过\n%s" % e)
    return "\n".join(行)

# 2026-11-08 拔脐带（第三根）
# 病根：两个身体读同一份 origin\corpus，补一次语料两边一起变（今晚考卷 16→14 就是这么来的）。
# 现在 v3 读自己的 sandbox-v3\origin\corpus，母版那份原地冻结。
# 追加在文件末尾是有意的：前面那些行是母版原样，改它们会让两份 config 更难对。
_SB_ORIGIN = SANDBOX_LAB / "origin"
CORPUS = _SB_ORIGIN / "corpus"
TOPICS = _SB_ORIGIN / "topics.md"
SECRETS = SANDBOX_LAB / "secrets"

# 2026-11-08 拔脐带（第四根）：围着库的那几样也归 V3。
# 病根：db.py / vec.py / sources.py / selfdesc.py 四个模块各自算一遍 memory-lab，
# 库分了家，围着库的东西没分——V3 的语义索引会往 V2 的 emb.npz 里写，
# 来源表和自述从 V2 的库目录读。木木 01:06 说「先断干净」，断的就是这些。
# MODELS 是例外：模型 3.8 GB 只在母版有一份，只读共用不污染，所以指回生产那边。
_PROD_LAB = PROD_DB.parent.parent
# 2026-11-11 05:58 修：这里原来写死 `LAB = SANDBOX_LAB`，把第 78 行的 ERXIA_LAB 盖死了——
# 于是「设了 ERXIA_LAB 却还是写进沙箱」，静默写错地方（今晚切页就栽在这上面：
# land 把正本写到 sandbox-v3 的空目录，报 AXIS-FAIL 也看不出来）。
# 现在：显式给了 ERXIA_LAB 就用它（指生产要自己写出来），没给才落沙箱，默认行为一字不变。
_ENV_LAB = os.environ.get("ERXIA_LAB", "").strip()
LAB = Path(_ENV_LAB) if _ENV_LAB else SANDBOX_LAB
SRC_MAP = Path(os.environ.get("SRC_MAP", str(LAB / "来源.json")))
MODELS = Path(os.environ.get("ERXIA_MODELS", str(_PROD_LAB / "models")))
# 2026-11-10 06:44：MEM 加一个显式出口，拔脐带那根不动。
# 病根：MEM 死钉在沙箱，生产切页时 pages 仍从沙箱读 接力.md，于是生产原文页永远写着
# 「没有模型写的接力块」；当时只能 monkeypatch config.MEM 绕过，绕过不算修好。
# 现在：默认还是沙箱（工地照旧碰不到生产记忆），要读生产那份就显式
# ERXIA_MEM=<workspace>\记忆。和 DB_INDEX 同一个形状：默认安全，指生产必须写出来。
# 这里不设「指生产就拒」——切生产原文页本来就是生产动作，拒了等于这条路走不通。
_env_mem = os.environ.get("ERXIA_MEM", "").strip()
MEM = Path(_env_mem) if _env_mem else SANDBOX_LAB / "记忆"


def set_mem(path):
    """运行时改记忆柜：改我自己，也把别的模块 import 时抄走的那份改回来。

    2026-11-10 19:52（WB 外审第三节第 3 问，隐患 A/B）：
    - freshness / inject / relay 在 import 那一刻就把 config.MEM 抄成模块常量
      （`MEM_DIR` / `MEM` / `ROOT`），只改 config.MEM 它们不跟着变——哪天切页链多 import
      一个就静默读错，还不报错。这里是「程序定死」，不是靠没人 import。
    - 另外 MEM 原本是 Path，之前 cut-origin 赋的是 str，`config.MEM / "轴"` 会 TypeError。
      这个函数一律收成 Path，类型不再会变。
    用法：只在进程内确实要换柜的入口调（现在是 cut-origin.py 的生产入口）。
    """
    global MEM
    p = Path(path)
    MEM = p
    for 模块名, 属性 in (("freshness", "MEM_DIR"), ("inject", "MEM"), ("relay", "ROOT")):
        mod = sys.modules.get(模块名)
        if mod is None or not hasattr(mod, 属性):
            continue
        if 属性 == "MEM_DIR":
            setattr(mod, 属性, str(p))
        elif 属性 == "ROOT":
            setattr(mod, 属性, p / "接力")
        else:
            setattr(mod, 属性, p)
    return p

# 轴正本的唯一增长落点（2026-11-08 20:45 定，WB 外审第 6 条逼出来的）
# 盘上事实：8 份轴文件里 7 份两边同大小同 mtime，只有 11-08 不同——母版 8545 B / 06:39，
# 沙箱 1953 B / 00:44。写轴那套脚本落在母版，沙箱那份是 00:44 的快照。
# 所以轴不跟着 MEM 走沙箱：它只读母版这一处，不再存第二份（木木 05:20：存两份必烂一份）。
# 2026-11-13 03:05 改：原来指 记忆\轴，那是**副本**——有监听程序跟着正本刷，两份 md5 一样、
# mtime 同一秒，可到底是第二个落点。真身在 场地\axis\正本\轴，写轴那套也只认那儿。
# 建库读副本，等于把「存两份必烂一份」又犯一遍。
AXIS_DIR = WS / ".dsh-switchman" / "axis" / "正本" / "轴"
