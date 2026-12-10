# coding: utf-8
# DECISION: 判据照 V2 check-refs.py 第 11 项的原话「文档和代码提到的文件都得在 → 干净：没有指着不存在文件的引用」；原话出处 work\重切-20261115\切\2026-11-03\11.33-13.27\11.33-13.27-思考.md:3445 | when: 2026-11-16 | cause: B 阶段点名的哨位，口径不许自己发明，先找回原话再照着定
# DECISION: 本版只做「文档」那半——输入三份记忆正本；代码那半没做 | when: 2026-11-16 | cause: 现役代码注释里大半是 V2 老路名、示例和占位，一并扫会一次冒出几十条误报，先把文档面跑稳再谈代码面
# DECISION: 每串按三个根解析，不按「文件名全盘存在」认 | when: 2026-11-16 | cause: check-refs 老版只比 basename 在不在全盘，V2 下架后 run\xxx.py 照样算「在」，等于把这条哨位废掉；按根解析才真答「写的那条路还在不在」
# DECISION: 只报不拦——查() 不拦、不 exit，也不回「拦」的意思 | when: 2026-11-16 | cause: 这是体检不是闸；接进自查只印一行、不改退出码
# DECISION: 「已下架」单列一类，不跟真悬空混 | when: 2026-11-16 | cause: 木木 07:37 定：在 run-已下架-20261114 或 工地 run 里找到的不是写错、是搬家，静默放过等于把这条哨位废掉，混进悬空又天天叫狼
# DECISION: 工作区外/插件路径归没判 | when: 2026-11-16 | cause: .dsh\profiles、盘符、node_modules 本来就不在工作区三根里，按悬空报是诬告
# DECISION: run\ 开头的先试 工地 run 再判 | when: 2026-11-16 | cause: 记忆里「run\xxx.py」指的是现役那棵 run，不试这一下就整片误报
# DECISION: 没判明细落一份 json 到 work | when: 2026-11-16 | cause: 木木 07:37 要能查那 79 处；只在 说明 报个数等于查不了
# DECISION: 路径全问 路径.py，根可换只是给自测造临时树 | when: 2026-11-16 | cause: 册里不许硬编码绝对路径
# DECISION: 锚点行走只核「文件真有那一行」且那行不是空行/标题残片；行号越界也算悬 | when: 2026-11-16 | cause: 木木 08:53 定：V2 cite-check 没搬的两半归进这个模块，行号点空了就是编出来的出处
# DECISION: 光一个 .md 名的锚点按记忆/回执解析；别的扩展名裸名（context-watch.js、index.js）不猜也不报 | when: 2026-11-16 | cause: 插件件在盘上处处同名、不在三根里，按裸名硬找会整片诬告；.md 裸名才是记忆正本的写法
# DECISION: 该挂没挂宁少报不乱报：转述词得紧贴引号，模板占位（引文带 <>）不算，同一段里已有出处就不报 | when: 2026-11-16 | cause: 木木 08:53 点名「只在同一段（上下 3 行）里既有人话引号又完全没有 文件:行／年月日 时分 时才记」
# DECISION: 这两个新字段只并进 说() 那一行、只报不拦 | when: 2026-11-16 | cause: 自查已经在跑引用悬空，不许再加一行大输出，更不许动退码
"""引用悬空：文档里写着的文件，那个文件得真在。

来由（2026-11-02 立 V2 check-refs.py，2026-11-16 在 V3 补这条哨位）：
一天之内栽了三次同类的错——把文件改了名，脚本的用法说明还印着旧名；改了注释，
记忆里那句话没跟上；改了施工进度，注入摘要没同步。共同点是不报错、两边看着都对，
只有真去点一下才发现是空的。所以把文档里提到的文件名揪出来，逐个看它到底在不在。

判据（照原话，只做文档那半）：
  一、只认反引号里、或全角括号里的串；串要带已知扩展名（.py/.md/.json/.db…）；
  二、串必须带 `\\` 或 `/` 分隔符，按三个根解析：工作区根、场地（.dsh-switchman）、
      工地 run（.dsh-switchman\\v3\\run）；任一根下真有这个文件就算在；
  三、`run\\` 开头的串，先把 `run\\` 去掉、按工地 run 试一遍（记忆里写的 run 指现役那棵）；
  四、三根都没有，再到下架区（.dsh-switchman\\run-已下架-20261114）找；找到记「已下架」，
      单列一类报出来，不混进悬空也不静默放过；
  五、三根和下架区都没有 → 记一条「悬空」，报 文件:行号 和那串原文；
  六、只有文件名、通配符、带 <...> 占位、工作区外/插件路径（.dsh\\profiles、node_modules）、
      盘符路径、带 .. 的 → 解析不了，记进「没判」，明细落 work\\引用悬空-没判.json，不算悬空。
  七、行号锚点（`见 某某.md：123`、`记忆\流程与做法.md:1512`）要核那个文件真有那一行：
      文件找不到、行号越界、那一行是空行或标题残片 → 记一条「锚点悬空」；
      光一个非 .md 裸名（context-watch.js 这类插件件）不猜，静默跳过。
  八、「该挂没挂」：同一段（上下 3 行）里既有转述词紧贴引号原话、又完全没有
      `文件:行`／`年月日 时分`／链接 → 记一条；模板占位（引文里带 <>）不算，宁少报不乱报。

对外两个口：
  查(根=None) → {"条", "明细", "已下架", "已下架明细", "没判", "没判明细",
                 "锚点悬空", "锚点悬空明细", "该挂没挂", "该挂没挂明细", "说明", "查了"}
                读三份正本、写一份没判 json；正本不在、解不开、是空的都记进 说明，不抛。
                根=None 与 根="" 都走 路径.py 的默认根（空串不许当「当前目录」去扫真树）。
  说(结果)    → 一行人话：`引用悬空:真悬空 N 条、已下架 M 条、锚点悬空 X 条、该挂没挂 Y 处、没判 K 处`；
                没查成、没查全都要出声，不许安静。

册里的四条照旧：只 return 不 print、不 sys.exit、import 这一刻不干活、路径只问 路径.py。
"""
import io
import json
import os
import re
from pathlib import Path

from . import 路径

_前缀 = "引用悬空:"
_没判件 = "引用悬空-没判.json"

# 三份记忆正本；位置由 路径.py 的记忆目录拼，本件不写任何路径。
_正本 = ("抽屉.md", "常设.md", "流程与做法.md")

# 只认带这些扩展名的串；再多就是猜，少一个就把 .lnp/.jsonl 这类真账漏掉。
_末 = re.compile(r"\.(?:py|md|json|jsonl|db|lnp|npz|txt|ps1|html|js|lnk|sqlite|csv|yaml|yml)$",
                 re.I)

# 只认反引号里、或全角括号里的串：这是文档里「引用一件东西」的固定写法；
# 正文里顺嘴提一个名字不算引用（老版实测九十二处里几乎全是假阳性）。
_装 = re.compile(r"`([^`\n]+)`|（([^）\n]+)）")
# 串里再切：空白和中文标点断不开的算一条；引号、方括号、花括号、竖线是句法不是路径。
_片段 = re.compile(r"[^\s，。、；：？！「」『』（）()\[\]{}'\"`|]+")

# 行号锚点：`见 某某.md：123`、`记忆\流程与做法.md:1512`。带扩展名又跟着行号的才算。
_锚 = re.compile(
    r"([^\s`（）()（）「」『』，。；：:]+?\.(?:py|md|json|jsonl|db|lnp|npz|txt|ps1|html|js|lnk|sqlite|csv|yaml|yml))"
    r"[:：](\d+)", re.I)
# 转述词要紧贴着引号：只把「原话」当普通名词用的句子不算，否则整份文档一片红。
_转述 = (
    re.compile(r"原话[^。\n]{0,12}[「“『]"),
    re.compile(r"(?:他|她|木木|对方)(?:的)?话[^。\n]{0,8}[「“『]"),
    re.compile(r"(?:他|她|木木|对方)\s*(?:在)?\s*\d{1,2}[:：]\d{2}\s*(?:说|讲|问|答|回)[^。\n]{0,8}[「“『]"),
    re.compile(r"(?:他|她|木木|对方)\s*(?:说|讲|问|答|回)[^。\n]{0,4}[「“『]"),
    re.compile(r"[」”』][^。\n]{0,10}(?:是他的?原话|是他的?话|是他说的)"),
)
# 人话引号：直角引号、弯引号、双直角引号。
_引 = re.compile(r"[「“『][^」”』\n]{2,}[」”』]")
# 出处三样：文件:行、年月日 时分（分钟写成 0x 这种模糊写法也认）、链接。
_出处 = re.compile(
    r"[^\s`（）()「」，。；：]+\.(?:py|md|json|jsonl|db|lnp|npz|txt|ps1|html|js|lnk|sqlite|csv|yaml|yml)[:：]\d+"
    r"|\d{4}-\d{1,2}-\d{1,2}\s*\d{1,2}[:：]\d{1,2}[0-9xX]?"
    r"|\d{1,2}月\d{1,2}日\s*\d{1,2}[:：]\d{1,2}"
    r"|https?://", re.I)


def _相对(p, 根路):
    """明细里的件：相对工作区根、反斜杠（`记忆\\流程与做法.md` 这种写法）。算不出就只给文件名。"""
    try:
        return os.path.relpath(str(p), str(根路)).replace("/", "\\")
    except (OSError, ValueError):
        return Path(p).name


def _读(p, 相, 说明):
    """读一份正本 → str；读不动记进 说明 并回 None（读不动不算干净，也不算悬空）。

    严格按 UTF-8 解：解不开就整份不读，不拿 replace 把乱码当成正文去判。
    """
    try:
        with io.open(str(p), encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        说明.append("%s 解不开（不是 UTF-8），没查" % 相)
        return None
    except OSError as e:
        说明.append("读不动：%s（%s）" % (相, e.strerror or type(e).__name__))
        return None


def _候选(文):
    """从正文里揪「像引用」的串 → [(行号, 串)]，同一行同一个串只记一次。

    只从两种容器里取：反引号、全角括号。扩展名是最后一道筛：不带扩展名的、
    或者带 `架/格` 这种中文斜杠写法的，都不进候选。
    """
    出 = []
    见过 = set()
    for m in _装.finditer(文):
        段 = m.group(1) if m.group(1) is not None else m.group(2)
        行 = 文.count("\n", 0, m.start()) + 1
        for 原 in _片段.findall(段):
            串 = 原.strip().strip("。，、；;：:！？!?")
            if not _末.search(串):
                continue
            串 = re.sub(r":\d+$", "", 串)          # `文件.py:12` 这种带行号的写法，比的是文件
            if not _末.search(串) or (行, 串) in 见过:
                continue
            见过.add((行, 串))
            出.append((行, 串))
    return 出


def _工作区外(归):
    """这条串是不是「压根不在工作区里」的：插件安装目录、node_modules、.dsh\\profiles。

    这类串按三根解析必然落空，报成悬空就是诬告；归 没判，原因写清楚。
    """
    low = 归.lower()
    if "node_modules" in low or ".dsh\\profiles" in low:
        return True
    return 归.startswith("dsh-switchman\\host\\") or 归.startswith("dsh-switchman\\")


def _判(串, 根们, 下架根, 场地名):
    """一条引用 → (类别, 原因或实际路径)。

    类别四样：在 / 已下架 / 悬空 / 没判。只认「写出来的那条路」：
    三个根里原样找得到才算在；`run\` 开头的先把前缀剥掉、再按同一批根试
    （记忆里写的 run 指现役那棵 run），别的一律不动——不拿 basename 去凑，
    那等于让老路名自动豁免。下架区只在「已下架」这个小类别里当线索，不当成找到。
    """
    if any(ch in 串 for ch in "*?<>{}"):
        return "没判", "通配符/占位"
    if "://" in 串:
        return "没判", "网址"
    if re.match(r"^[A-Za-z]:[\\/]", 串) or 串.startswith("\\\\"):
        try:
            return ("在", "") if Path(串).is_file() else ("悬空", "")
        except OSError:
            return "悬空", ""
    净 = 串.replace("/", "\\").strip("\\")
    if 净.startswith(".\\"):
        净 = 净[2:]
    if not 净 or "\\" not in 净:
        return "没判", "只有文件名"
    if ".." in 净.split("\\"):
        return "没判", "带 .."
    # `.json/.jsonl` 这种是扩展名列举，不是路径；除第一段外有以点开头的段就不算引用
    if any(段.startswith(".") for 段 in 净.split("\\")[1:]):
        return "没判", "扩展名列举/带点段"
    # 2026-12-03 全审第 4 条：`run\` 开头的引用先剥前缀再查根。原来只在「下架区」
    # 那一段剥过，查根时原样拿 `run\...` 去拼，带前缀的引用就永远判悬空。
    候们 = [净]
    if 净.lower().startswith("run\\"):
        候们.append(净[4:])
    for 候 in 候们:
        for r in 根们:
            try:
                if (r / 候).is_file():
                    return "在", ""
            except OSError:
                continue
    # 线索：下架区里同名的老件（去掉 .dsh-switchman\ / run\ 前缀再找），只报「已下架」
    变体 = [净]
    if 净.startswith(场地名 + "\\"):
        变体.append(净[len(场地名) + 1:])
    for v in list(变体):
        if v.startswith("run\\"):
            变体.append(v[4:])
    for v in 变体:
        try:
            p = 下架根 / v
            if p.is_file():
                return "已下架", str(p)
        except OSError:
            continue
    return "悬空", ""


def _锚根(根路, 记忆, 根):
    """锚点解析用的根：记忆 → 回执 → 工作区 → 场地 → 工地 → 工地 run。名字全从 登记 表拼。"""
    场地名 = 路径.登记["场地"]
    场地根 = 根路 / 场地名
    工地 = 场地根 / 路径.登记["工地"]
    根们 = [记忆]
    if 根 is None:
        try:
            根们.append(路径.回执())
        except Exception:                       # noqa: BLE001
            pass
    根们.extend([根路, 场地根, 工地, 工地 / 路径.登记["run目录"]])
    return 根们


def _解锚(串, 记忆, 根们, 根):
    """一条行号引用 → (目标文件或 None, 该不该判)。

    光一个非 .md 裸名（context-watch.js、index.js）指的多是插件件，盘上处处同名，
    猜着找只会诬告，回 (None, False) 静默跳过；.md 裸名是记忆正本的固定写法，要找。
    """
    s = 串.replace("/", "\\").strip("\\")
    裸 = "\\" not in s
    if s.startswith(路径.登记["记忆"] + "\\"):
        s = s[len(路径.登记["记忆"]) + 1:]
        if not s:
            return None, False
    if 裸:
        if not s.lower().endswith(".md"):
            return None, False
        找 = [记忆] + ([路径.回执()] if 根 is None else [])
        for r in 找:
            try:
                if (r / s).is_file():
                    return r / s, True
            except OSError:
                continue
        return None, True
    for r in 根们:
        try:
            if (r / s).is_file():
                return r / s, True
        except OSError:
            continue
    return None, True


def _读行(p, 说明):
    """把被引的件一行一行读出来；读不动记进 说明 回 None（读不动不算悬点，也不算干净）。"""
    try:
        with io.open(str(p), encoding="utf-8") as f:
            return f.read().splitlines()
    except UnicodeDecodeError:
        说明.append("锚点件解不开（不是 UTF-8）：%s" % Path(p).name)
        return None
    except OSError as e:
        说明.append("锚点件读不动：%s（%s）" % (Path(p).name, e.strerror or type(e).__name__))
        return None


def _锚点(文, 相, 记忆, 根们, 根, 明细, 说明):
    """把「文件:行」一条条走一遍：文件在不在、那一行空不空、是不是标题残片 → 填 明细。"""
    见过 = set()
    for m in _锚.finditer(文):
        件串 = m.group(1)
        if "://" in 件串:
            continue
        目, 可判 = _解锚(件串, 记忆, 根们, 根)
        if not 可判:
            continue
        行 = 文.count("\n", 0, m.start()) + 1
        号 = int(m.group(2))
        if (相, 行, 件串, 号) in 见过:
            continue
        见过.add((相, 行, 件串, 号))
        if 目 is None:
            why = "文件找不到"
        else:
            行们 = _读行(目, 说明)
            if 行们 is None:
                continue
            if 号 < 1 or 号 > len(行们):
                why = "行号越界（共 %d 行）" % len(行们)
            else:
                原 = 行们[号 - 1].strip()
                净 = re.sub(r"^[-*#>•·、,，.。:：\s]+", "", 原)
                if not 原:
                    why = "那一行是空行"
                elif re.match(r"^#{1,6}\s", 原) or len(净) < 4:
                    why = "那一行是标题残片"
                else:
                    continue
        明细.append({"件": 相, "行": 行, "处": "%s:%d" % (相, 行),
                     "串": 件串, "锚": 号, "为什么": why})


def _该挂没挂(文, 相, 明细):
    """同一段（上下 3 行）里既有人话引号、又完全没有出处 → 记一条。

    宁可少报：转述词得紧贴着引号、模板占位（引文带 <>）不算、同一段里已经有
    `文件:行`／`年月日 时分`／链接的都不算。
    """
    行们 = 文.splitlines()
    for i, 句 in enumerate(行们):
        if not any(p.search(句) for p in _转述):
            continue
        窗 = "\n".join(行们[max(0, i - 3):i + 4])
        # 先认转述词这一行上的引号，再退到整段里找——报出来的得是紧跟着那句话的引文。
        m = _引.search(句) or _引.search(窗)
        if m is None:
            continue
        引文 = m.group(0)
        if "<" in 引文 or ">" in 引文:           # 模板占位，不是真引文
            continue
        if _出处.search(窗):
            continue
        明细.append({"件": 相, "行": i + 1, "处": "%s:%d" % (相, i + 1),
                     "引文": 引文[:40],
                     "为什么": "同一段里没有 文件:行 也没有 年月日 时分"})


def _落没判(根, 明细, 说明):
    """没判明细落 work\\引用悬空-没判.json：给「那几十处到底是什么」一个能翻的地方。"""
    作品 = 路径.工作() if 根 is None else 路径.从(根, "工作")
    p = 作品 / _没判件
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with io.open(str(p), "w", encoding="utf-8") as f:
            json.dump({"计数": len(明细), "没判": 明细}, f, ensure_ascii=False, indent=2)
    except OSError as e:
        说明.append("没判明细没落成（%s）" % (e.strerror or type(e).__name__))


def _查(根, 明细, 说明):
    """真跑一遍，把明细和 说明 就地填满 → 结果 dict。异常由 查() 兜，这里不吞。"""
    记忆 = 路径.从(根, "记忆")          # 根=None 时就是 路径.记忆()，册里不许自己拼
    根路 = 路径.根() if 根 is None else Path(根)
    # 三个根都由登记表拼：场地那个名字本身不能再走 路径.从("场地")（它会再叠一层 .dsh-switchman）
    场地名 = 路径.登记["场地"]
    场地根 = 根路 / 场地名
    工地 = 场地根 / 路径.登记["工地"]
    根们 = (根路, 场地根, 工地 / 路径.登记["run目录"])
    下架根 = 场地根 / 路径.登记["下架区"]
    已下架明细 = []
    没判明细 = []
    锚点明细 = []
    该挂明细 = []
    锚根们 = _锚根(根路, 记忆, 根)
    查了 = 0
    见过 = set()
    for 名 in _正本:
        p = 记忆 / 名
        相 = _相对(p, 根路)
        if not p.is_file():
            说明.append("正本不在：%s" % 相)
            continue
        文 = _读(p, 相, 说明)
        if 文 is None:
            continue
        if not 文.strip():
            说明.append("正本是空的：%s" % 相)
            continue
        查了 += 1
        for 行, 串 in _候选(文):
            if (相, 行, 串) in 见过:
                continue
            见过.add((相, 行, 串))
            判, 因 = _判(串, 根们, 下架根, 场地名)
            处 = "%s:%d" % (相, 行)
            if 判 == "在":
                continue
            if 判 == "没判":
                没判明细.append({"件": 相, "行": 行, "处": 处, "串": 串, "为什么": 因})
                continue
            if 判 == "已下架":
                已下架明细.append({"件": 相, "行": 行, "处": 处, "串": 串,
                                 "实际": _相对(因, 根路)})
                continue
            明细.append({"件": 相, "行": 行, "处": 处, "串": 串})
        _锚点(文, 相, 记忆, 锚根们, 根, 锚点明细, 说明)
        _该挂没挂(文, 相, 该挂明细)
    _落没判(根, 没判明细, 说明)
    return {"条": len(明细), "明细": 明细,
            "已下架": len(已下架明细), "已下架明细": 已下架明细,
            "没判": len(没判明细), "没判明细": 没判明细,
            "锚点悬空": len(锚点明细), "锚点悬空明细": 锚点明细,
            "该挂没挂": len(该挂明细), "该挂没挂明细": 该挂明细,
            "说明": 说明, "查了": 查了}


def 查(根=None):
    """全量体检一遍：三份记忆正本里提到的文件，按三个根 + 下架区解析。

    读三份正本，写一份 work\\引用悬空-没判.json（没判明细）。读不到的输入写进 说明，
    绝不往外抛（自查靠这一条不被拖死）。根=None 和 根="" 都走 路径.py 的默认根。
    返回 {"条", "明细", "已下架", "已下架明细", "没判", "没判明细",
          "锚点悬空", "锚点悬空明细", "该挂没挂", "该挂没挂明细", "说明", "查了"}。
    """
    明细 = []
    说明 = []
    if isinstance(根, str) and not 根.strip():
        根 = None
    try:
        return _查(根, 明细, 说明)
    except Exception as e:                      # noqa: BLE001
        说明.append("查不动（%s）" % type(e).__name__)
        return {"条": len(明细), "明细": 明细, "已下架": 0, "已下架明细": [],
                "没判": 0, "没判明细": [],
                "锚点悬空": 0, "锚点悬空明细": [], "该挂没挂": 0, "该挂没挂明细": [],
                "说明": 说明, "查了": 0}


def _数(结果, 名):
    try:
        return int(结果.get(名) or 0)
    except (TypeError, ValueError):
        return 0


def 说(结果):
    """把 查() 的返回压成一行人话：真悬空、已下架、锚点悬空各几条，该挂没挂、没判各几处。

    没查成（一份正本都没读）、没查全（有说明）都必须出声，
    不许让「什么都没查成」和「查了、真干净」印出一模一样的一行。
    """
    if not isinstance(结果, dict):
        return _前缀 + "结果读不动"
    条数 = _数(结果, "条")
    已下架 = _数(结果, "已下架")
    锚点 = _数(结果, "锚点悬空")
    该挂 = _数(结果, "该挂没挂")
    没判 = _数(结果, "没判")
    查了 = _数(结果, "查了")
    说明 = [str(x).strip() for x in (结果.get("说明") or []) if str(x).strip()]
    if 查了 <= 0:
        return "%s没查成（%s）" % (_前缀, "；".join(说明[:2]) or "一份正本都没读到")

    段 = []
    for 名, 数, 键, 量 in (("真悬空", 条数, "明细", "条"),
                          ("已下架", 已下架, "已下架明细", "条"),
                          ("锚点悬空", 锚点, "锚点悬空明细", "条"),
                          ("该挂没挂", 该挂, "该挂没挂明细", "处")):
        项 = [x for x in (结果.get(键) or [])[:3] if isinstance(x, dict)]
        处 = "、".join(x.get("处") or "?" for x in 项)
        if 处:
            段.append("%s %d %s（%s%s）" % (名, 数, 量, 处, " …" if 数 > len(项) else ""))
        else:
            段.append("%s %d %s" % (名, 数, 量))
    段.append("没判 %d 处" % 没判)
    一行 = _前缀 + "、".join(段)
    if 说明:
        注 = "；".join(说明[:2]) + ("…" if len(说明) > 2 else "")
        一行 += "；没查全（%s）" % 注
    return 一行
