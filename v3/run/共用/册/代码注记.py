# coding: utf-8
# DECISION: 扫注记时按 utf-8-sig 解码，BOM 不许把第一行的 DECISION 挡掉 | when: 2026-11-16 | cause: 模块\__init__.py 带 BOM，补注记时第 1 行的注记数不到，只能退到第 2 行
# DECISION: 口径换成尺一——只量册和模块两层，测试件放过，门只量问一下／生成调用清单 | when: 2026-11-16 | cause: 木木 06:34 否了「照 V2 原样」；V2 那张跳过前缀表放过 30 个 __init__.py，又拿 ASCII 前缀去认中文测试件，两层都量偏了
# DECISION: 欠账只出汇总一条、明细整份落沙箱 state 的 json | when: 2026-11-16 | cause: 索引戳第三行用空格拼，几十条路径会把那一行撑成读不完的一句；要看是哪几件就去翻 json
# DECISION: 基线缺失时允许首建，并把零注记件数带回去 | when: 2026-11-16 | cause: 不破例就永远建不了基线；破例必须留话，否则「首建」看着跟「干净」一样
"""代码注记：改了生产代码却没留下决策记录，就欠一条。

尺一（木木 2026-11-16 06:34 定）只量两层：
  册    `共用\\册\\*.py`
  模块  `模块\\**\\*.py`（`__init__.py` 和模块内脏都算）
测试件一律放过：文件名里带「测试」，或 `test_` / `test-` 开头。
门（`run` 根上那 8 个）不量；只有 `问一下.py`、`生成调用清单.py` 两件自带逻辑、
不算薄门，各算一条 `门:<名>`。

三条判据（跟 V2 的 check-decisions.py 同三条）：
  一、在基线上、内容哈希变了、注记的名字集合一条都没新增 → 欠（改了没留注记）；
  二、注记的名字少了（被删或改名）→ 欠（决策记录消失）；
  三、从没见过的文件一条注记都没有，或者改了却一条注记都没有 → 欠（零注记）。

「注记」= 一行 `# DECISION: 什么`，when/cause 不查（尺一原话）：`轴门.py` 那种多行块、
`轴戳.py` 那种括号式都算写过；三段齐全的，名字只取竖线前面那一截。

对外两个口：
  查()  → list[str]，只出汇总：`代码注记:<N>件`，加上每条 `门:<名>`；基线缺失另占一条。
          一条都不许有空格——调用方要拿空格把它们拼成一行写进索引戳第三行。
          明细（哪几件、每件欠哪条判据）整份重写进 `代码注记明细.json`。
  记()  → dict {"欠账", "记了", "首建", "零注记", "基线"}。查一遍，干净才写基线；
          有欠账一条都不写，唯一例外是基线缺失时的「首建」。

基线：<沙箱>\\state\\代码注记基线.json，按相对路径索引（相对 工地 的 run 那一层，
即 `共用\\册\\x.py` 这种写法）。每次 记() 整份重写，删掉、改名的条目不会永远留着。

册里的四条：只 return 不 print、不 sys.exit、import 这一刻不干活（不读盘、不建目录）、
路径只问 路径.py。
"""
import hashlib
import io
import json
import os
import re
import time

from . import 路径

# 一行 `# DECISION: 什么`。when/cause 可选（尺一不查），有的话名字只取前面那截。
# 别在两处各认一套：重建索引.py 那份宽表是给检索用的，这里这份是给「欠不欠」用的。
_注记 = re.compile(
    r"^[ \t]*#[ \t]*DECISION:[ \t]*(.+?)"
    r"(?:[ \t]*\|[ \t]*when:[ \t]*[^|\n]+?[ \t]*\|[ \t]*cause:[ \t]*[^|\n]+?)?"
    r"[ \t]*$", re.M)

# 三层里的「跳过目录」：旧\ 是搬剩的老脚本（只读留档），另两个不是代码；
# 模块底下还混着一个 .dsh-switchman 残迹，一起跳过。
_跳过目录 = frozenset(("旧", "__pycache__", ".venv", ".dsh-switchman"))

# 测试件的判法（木木 06:34 的口径）：名字里带「测试」，或 ASCII 的 test_ / test-。
_测试头 = ("test_", "test-")

# 册只量这一层；模块整棵走（__init__.py 和内脏都在里面）。
_层们 = (
    ("册", ("共用", "册"), False),
    ("模块", ("模块",), True),
)

# 门不量，只有这两件自带逻辑、不算薄门，各算一条。
_门要量 = ("问一下.py", "生成调用清单.py")

_前缀 = "代码注记:"
_门前缀 = "门:"
_缺基线 = _前缀 + "基线缺失"
_基线名 = "代码注记基线.json"
_明细名 = "代码注记明细.json"


def _扫描根():
    """生产代码的根：V3 工地自己的 run 那一层（v3\\run），册和模块都在它底下。

    不拿 路径.工地() 直接当根：那是 v3，共用\\册 其实在 v3\\run\\共用\\册。
    """
    return 路径.工地() / 路径.登记["run目录"]


def _基线():
    """基线落在哪儿：<沙箱>\\state\\代码注记基线.json。

    跟 空壳排除／日审账／暂存 睡同一层（V3 自己的机器账都在这儿），不往场地\state 里塞。
    """
    return 路径.沙箱状态() / _基线名


def _明细():
    """明细跟基线睡同一个 state；挂在 _基线() 旁边，测试只要改一处就不会碰真账。"""
    return _基线().with_name(_明细名)


def _相对(p, 根):
    """基线里的键：相对 run 那一层、反斜杠，跟 `共用\\册\\重建索引.py` 这种写法一致。"""
    return os.path.relpath(str(p), str(根)).replace("/", "\\")


def _是测试(名):
    """测试件：名字里带「测试」，或以 test_ / test- 开头。"""
    return ("测试" in 名) or 名.startswith(_测试头)


def _候选(根, 子, 递归):
    """一层里该量的 .py（绝对路径）。读不动目录就当这一层是空的，不炸。"""
    出 = []
    底 = 根.joinpath(*子) if 子 else 根
    if 递归:
        for 目录, 子目录们, 文件名们 in os.walk(str(底)):
            子目录们[:] = sorted(x for x in 子目录们 if x not in _跳过目录)
            for 名 in sorted(文件名们):
                if 名.endswith(".py") and not _是测试(名):
                    出.append(os.path.join(目录, 名))
    else:
        try:
            名们 = sorted(os.listdir(str(底)))
        except OSError:
            return 出
        for 名 in 名们:
            p = os.path.join(str(底), 名)
            if os.path.isfile(p) and 名.endswith(".py") and not _是测试(名):
                出.append(p)
    return 出


def _名单(根):
    """三层该量的 .py → [(相对路径, 绝对路径, 层)]，顺序稳定（册 → 模块 → 门）。"""
    出 = []
    for 层, 子, 递归 in _层们:
        for p in _候选(根, 子, 递归):
            出.append((_相对(p, 根), p, 层))
    for 名 in _门要量:
        p = os.path.join(str(根), 名)
        if os.path.isfile(p):
            出.append((_相对(p, 根), p, "门"))
    return 出


def _扫一个(p):
    """一份文件的（哈希, 注记名们）。读不动给 (None, [])——读不动不算欠账，也不算干净。"""
    try:
        with io.open(p, "rb") as f:
            raw = f.read()
    except OSError:
        return None, []
    h = hashlib.sha256(raw).hexdigest()[:16]
    文本 = raw.decode("utf-8-sig", "replace")
    return h, [m.group(1) for m in _注记.finditer(文本)]


def _读基线(件=None):
    """读基线 → (按相对路径索引的文件表, 缺了没)。

    文件不在、读不动、不是 dict、文件表是空的——一律算「缺」。
    V2 的老毛病是基线丢了被当成「第一次见所有文件」，于是永远干净；这里缺就是缺，查() 会点名。
    """
    p = _基线() if 件 is None else 件
    try:
        with io.open(p, encoding="utf-8") as f:
            底 = json.load(f)
    except (OSError, ValueError):
        return {}, True
    if not isinstance(底, dict):
        return {}, True
    表 = 底.get("文件")
    if not isinstance(表, dict) or not 表:
        return {}, True
    return 表, False


def _旧名(旧):
    """老基线存的是 [决策, when, cause] 三元组，新基线存名字——两种都认。"""
    出 = set()
    for x in (旧.get("decisions") or []):
        if isinstance(x, (list, tuple)) and x:
            出.add(x[0])
        elif isinstance(x, str) and x:
            出.add(x)
    return 出


def _比(根=None, 基线件=None):
    """扫一遍、跟基线对一遍 → (欠们, 现在这份文件表, 缺基线没)。

    欠们是 [(相对路径, 层, [判据...])]，判据是「零注记」「改了没新注记」「注记消失」里的人话。
    """
    根 = _扫描根() if 根 is None else 根
    旧表, 缺 = _读基线(基线件)
    欠 = []
    今表 = {}
    for 相, p, 层 in _名单(根):
        h, 名们 = _扫一个(p)
        if h is None:
            # 2026-12-01 全审第 34 步：读不动既不是「没改」也不是「干净」。以前这里直接 continue，
            # 一旦刷新基线，这一件就从表里消失（下一遍它变成「从没见过」，历史全丢）。现在两件事：
            # 欠里记一条「读不动」，记() 见欠就不写基线；旧记录原样留在今表，不被抹掉。
            欠.append((相, 层, ["读不动（这一遍没扫成，基线里原样留着）"]))
            旧 = 旧表.get(相)
            if isinstance(旧, dict) and 旧:
                今表[相] = 旧
            continue
        今表[相] = {"hash": h, "decisions": 名们}
        旧 = 旧表.get(相)
        if not isinstance(旧, dict) or not 旧:
            # 从没见过：新起的文件也要有注记，一条都没有就是漏记（不是「免检」）。
            if not 名们:
                欠.append((相, 层, ["零注记"]))
            continue
        if 旧.get("hash") == h:
            continue
        if not 名们:
            # 改了却一条注记都没有，仍算零注记（V2 那条判据的原话）。
            欠.append((相, 层, ["零注记"]))
            continue
        旧名 = _旧名(旧)
        今名 = set(名们)
        # 一条文件只报一条判据：名字消失最具体，先报它；没消失又没新增，才是「改了没留注记」。
        判据 = []
        if 旧名 - 今名:
            # 注记被删或改名（删的时候「没新增」也成立，不重复报）。
            判据.append("注记消失")
        elif not (今名 - 旧名):
            # 改了却没有新名字：欠「改了没留注记」。
            判据.append("改了没新注记")
        if 判据:
            欠.append((相, 层, 判据))
    return 欠, 今表, 缺


def _出(欠, 缺=False):
    """欠账的人话版：汇总一条 + 门逐条；基线缺失另占一条。

    条目里一个空格都不许有（调用方拿空格把它们拼成索引戳第三行）。
    """
    出 = []
    if 缺:
        出.append(_缺基线)
    数 = sum(1 for _相, 层, _据 in 欠 if 层 != "门")
    if 数:
        出.append("%s%d件" % (_前缀, 数))
    for 相, 层, _据 in 欠:
        if 层 == "门":
            出.append(_门前缀 + os.path.basename(相))
    return 出


def _落明细(欠, 缺):
    """明细整份重写（不追加）：哪几件、什么层、每件欠哪条判据。

    写不动就安静退开——明细丢了不该把查() 拖垮，索引戳那行照样能出。
    """
    件 = _明细()
    条目 = []
    for 相, 层, 判据 in 欠:
        名 = (_门前缀 + os.path.basename(相)) if 层 == "门" else 相
        条目.append({"件": 名, "层": 层, "欠": list(判据)})
    数据 = {
        "于": time.strftime("%Y-%m-%d %H:%M:%S"),
        "基线缺失": bool(缺),
        "汇总": _出(欠, 缺),
        "件": sum(1 for _相, 层, _据 in 欠 if 层 != "门"),
        "明细": 条目,
    }
    try:
        件.parent.mkdir(parents=True, exist_ok=True)
        临时 = 件.with_name(件.name + ".tmp")
        with io.open(临时, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(数据, ensure_ascii=False, indent=1) + "\n")
        os.replace(str(临时), str(件))
    except OSError:
        return None
    return 件


def 查():
    """欠账清单：只出汇总（`代码注记:<N>件` + 每条 `门:<名>`），一个空格都不带。

    基线缺失排在最前面（`代码注记:基线缺失`）——它不挡人看别的欠账，但绝不能装作干净：
    基线缺着，这一遍谁改过就看不出，只能靠「零注记」这一条兜。
    明细顺手整份重写进 state 的 json（哪几件、每件欠哪条）。
    """
    欠, _今, 缺 = _比()
    _落明细(欠, 缺)
    return _出(欠, 缺)


def 记():
    """查一遍；干净就把这一遍的文件表整份写回基线。

    返回 {"欠账", "记了", "首建", "零注记", "基线"}。
    首建：基线缺失／坏掉时照实记一份（不然永远开始不了），零注记件数照样带回去——
    这一遍之后它们就算「见过」了，不把数报出来，等于悄悄抹掉。
    有欠账（且不是首建）时一条都不写：被检查的人自己跑一次就把证据抹了，检查等于没有。
    """
    件 = _基线()
    欠, 今表, 缺 = _比(基线件=件)
    首建 = bool(缺)
    记了 = False
    if 首建 or not 欠:
        _写基线(件, 今表)
        记了 = True
    零 = sum(1 for v in 今表.values() if not v.get("decisions"))
    return {"欠账": [] if 记了 else _出(欠),
            "记了": 记了, "首建": 首建, "零注记": 零, "基线": str(件)}


def _写基线(件, 今表):
    """整份重写（删掉、改名的条目所以不会永远留着），先写 .tmp 再换名，半路断了不留半份。

    留痕写在文件自己身上（最近 20 次：什么时候记的、记了多少条）。V2 另开一个 .log，
    这里不多养一个文件——账只有一份，读的人不会漏。
    """
    留痕 = []
    try:
        with io.open(件, encoding="utf-8") as f:
            旧 = json.load(f)
        if isinstance(旧, dict) and isinstance(旧.get("留痕"), list):
            留痕 = [x for x in 旧["留痕"] if isinstance(x, dict)][-19:]
    except (OSError, ValueError):
        pass
    记于 = time.strftime("%Y-%m-%d %H:%M:%S")
    留痕.append({"于": 记于, "条": len(今表)})
    数据 = {"版": 2, "记于": 记于, "留痕": 留痕, "文件": 今表}
    件.parent.mkdir(parents=True, exist_ok=True)
    临时 = 件.with_name(件.name + ".tmp")
    with io.open(临时, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(数据, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    os.replace(str(临时), str(件))
