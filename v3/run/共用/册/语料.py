# -*- coding: utf-8 -*-
# DECISION: 回执的出处用文件名加行号，不用锚点 | when: 2026-11-02 | cause: 现场逼的
# DECISION: 语料生成器是产线第一道工序，搬进 册，不占门口 | when: 2026-11-16 | cause: 木木 07:42 拍——门口是给「从外面调进来」的件留的，它是流水线里承接上下文的一道工序，该住链内
# 为什么进册：册里本来就坐着 重建索引.py 这种「跑一次、看进度」的驱动件，工序住在链内。
# 为什么拆自举：册里的件一律不自举（全库规矩），依赖走册里已有的口——位置问 路径.py，
# 写入门槛问 册\空壳册.py；PYTHONPATH 三截由父进程（重建索引.跑()）给，子进程继承。
# 为什么还当子进程、不改进程内 import：它失败就是退出码（缺输入退 1、轴一行没认上退非 0），
# 重建索引.建() 靠「码 != 0」判这一步断没断；改成 import 会把失败语义从退出码变成异常，
# 「重建照样算成功、库却少一块」正是 2026-11-02 那条「缺输入要让重建接得住」的教训。
# 它旁边还睡着一件 write-gate.py（写入门槛）：按 `__file__` 的父目录加载，两件必须同层，
# 2026-11-16 一起搬进册；少搬一件第一步就 FileNotFoundError（在门那一层真撞过）。
# 行为一个字没改：出口、段号规则、退出码全照旧，只换了住的层、拆了自举。
"""把记忆稳定层（常设/规则/二夏记忆）切成段，写进 origin\\corpus，让检索能查到规矩。

为什么这么做：origin\\corpus 原来只有会话原文（894 段），常设里的「说重启必须带对象」
「先查轮子再加轮子」根本不在库里，问「以前定过什么规矩」字面 0 段、语义 0.516。
接力.md 不进来——它每轮都变，切进去下周就是过期交接，检索到反而误导。

段头格式：## [<sid>-NNN] <类型> <YYYY-MM-DD HH:MM:SS>
标题保留在正文里（这是关键：段标题是最强检索信号，丢了它就捞不回来）。

怎么跑：平时由 重建索引.建() 当子进程起（cwd = 工作区根，PYTHONPATH 由它给）。
手动单独跑要自己带三截，册里的件不自举：
    PYTHONPATH=.dsh-switchman\\v3\\run\\模块;.dsh-switchman\\v3\\run;.dsh-switchman\\v3
    python .dsh-switchman\\v3\\run\\共用\\册\\语料.py
缺了 PYTHONPATH 会在 `from 共用.册 import ...` 那一步就断（这不是它的错，是册的规矩）。
退出码：0 = 全成；1 = 缺输入（建出来的库不全）；sys.exit(字符串) = 轴一行都没认上。
"""
import datetime
import importlib.util
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from 共用.册 import 路径
from 共用.册 import 轴 as 轴册

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 2026-11-16 进册：册里的件一律不自举 sys.path，也不再 import 根上的 config——
# 位置只问 路径.py。写出口跟原来 config.CORPUS 同一条口径：V3 自己的沙箱语料。
# 2026-11-08 拔脐带：写出口原来写死 .dsh-switchman\origin\corpus（V2 的语料目录）。
# 工地重建一次，V2 的语料就被改写一次——这正是「一份代码改一处、两边都动」那种事。
WS = 路径.根()
OUT = 路径.语料()
V3LAB = OUT.parent.parent                         # .dsh-switchman\sandbox-v3
# DECISION: 规矩原料也归 V3 自己 | when: 2026-11-08 | cause: 木木问「你亲手切的纯净记忆原件跑哪去了」
# 原来这一行读的是母版的 记忆\：原文那根 11 月就断了，规矩这根一直没断，于是 V3 每次重建
# 都要现切 V2 的规矩文件（常设四册、规则、抽屉、错题集、壳内容……13 份）。
# 为什么非断不可（木木 2026-11-08 00:54 定的口径）：V2 是已经长成的那个身体，在它身上接着长，
# 长出来的只能是 V2.5，不是 V3。V3 要的是干净的一份底子，不是 V2 的延长线。
# 做法：原料各存一份——V2 那份冻结不动，V3 这份在 sandbox-v3\记忆 从今天起自己走。
MEM = 路径.记忆()

# 2026-11-13 03:24 改（木木：「它就是一份文本，只会增不会减」）：记忆正本不在工地里，
# 在家里——`工作区\记忆\`。谁要读谁来读，只读不写；不再往 sandbox-v3\记忆 抄一份。
# 抄本那八天跟正本分了家（规则.md 正本 29816 字节 / 抄本 10607），就是「存两份必烂一份」。
# 所以这本账只读正本，写的东西（段日期账、缺日期清单）一律落 V3 自己的状态目录。
状态 = V3LAB / "state"


# sid 用固定十六进制，避开 topics.md 的 RANGE_RE（要 [0-9a-f]{6,}）
FILES = [
    # 2026-11-02 常设拆成四册：常设.md 只剩目录页，不再入库——目录段短、标题密，
    # 会抢在正文前面当字面第一名，重排不认它就整条判安静（实测考卷掉一题）。
    # 正文以四册入库，同一个 sid ac000001、同一个权威等级。
    ("身体与设备", "ac000001", "规矩"),
    ("工具与命令", "ac000001", "规矩"),
    ("流程与做法", "ac000001", "规矩"),
    ("记忆插件", "ac000001", "规矩"),
    ("规则", "ac000003", "规则"),
    ("二夏记忆", "ac000004", "记忆"),
    # 抽屉：一件事一条（前因/当时/交代 + 历次变更）。2026-11-02 木木定，备份见 抽屉.md 头。
    ("抽屉", "ac000005", "记忆"),
    # 壳内容：每一壳定下了什么（一句结论 + 出处锚点 + 状态）。2026-11-02 加，骨架的「结论」那层。
    ("壳内容", "ac000008", "壳内容"),
    # 壳目录与片：中轴和右栏的半成品。做了不入库等于没做（2026-11-02 自己踩过）。
    ("壳目录", "ac000009", "壳目录"),
    ("片目录", "ac000010", "片"),
    # 规矩表：每条规矩靠什么强制（代码 / 报警 / 只写在纸上）。2026-11-02 加。
    ("规矩表", "ac000011", "规矩"),
    # 人物侧写：问「木木是什么样的人、在意什么」得查得到，别只让我恰好翻到。
    ("人物侧写-木木", "ac000012", "侧写"),
    # 施工进度：形象进度，问「现在到哪一步了」得查得到。
    ("施工进度", "ac000013", "进度"),
    ("错题集", "ac000015", "错题"),
    # 决策索引：从代码注记自动生成，让「某个决定为什么这么做」能被搜到。
    ("决策索引", "ac000014", "决策"),
]

# 2026-11-02 新增「回执」来源：第三方模型的结论一直躺在 zhipu\out 里没进过检索路径，
# 等于不存在——搬进记忆的结论必须追得回原话（出处链规范），所以把结果整份入库。
# 只收 out（结果），不收 in（我发出去的提问）：问件又长又多是源码粘贴，收益低、还容易夹题面。
RECEIPT_DIRS = [
    # 2026-11-08 同一条脐带：回执也别再从 .dsh-switchman\zhipu\out 拿，
    # 拷了一份进 sandbox-v3\zhipu\out（100 个 / 702616 B），从今天起各写各的。
    (V3LAB / "zhipu" / "out", "ac000006", "回执"),
]

# 写入门槛：题面、他人隐私、密钥，一律拦在库外（run\write-gate.py）
_gate_spec = importlib.util.spec_from_file_location(
    "wgate", str(Path(__file__).resolve().parent / "write-gate.py"))
_gate = importlib.util.module_from_spec(_gate_spec)
_gate_spec.loader.exec_module(_gate)

HEAD = "## [%s-%03d] %s %s\n\n%s\n"

# 轴行：旧写法「- 22:30-23:18 [aef2fa70] …」，新写法「- 2026-11-06 23:20-2026-11-07 00:15 [aef2fa70] …」
# 只认带会话号的正文行；欠账区那 15 条「- [ ] 日期 …」天然被排除。
RE_AXIS_ROW = re.compile(r"^-\s+(?:%s[ \t]+)?(?:(\d{4}-\d{2}-\d{2}) )?(\d{1,2}:\d{2})(?::\d{2})?-[^\[]*\[[0-9a-z]{6,}\]"
                         % 轴册.段号式)

# —— 入库前过滤「没有实义内容」的段（2026-11-02 加）——
# 来由：智谱说权威加权按文件乘不对，正解是入库前把「只有标题、链接、指针」的段挡在库外。
# 这种段字面分高、重排不认，最会抢位（2026-11-02 册首页的标题行就是这么把考卷顶掉一题的）。
# 数法：去掉段标题行、markdown 链接、指向句（正文在…/详见…/见「…」）之后还剩多少实义字符。
THIN_CHARS = 20      # 少于这个数就不入库
SEG_MAX = 2000       # 一份回执切块上限：再长就切，切不碎的段检索不回来

# —— 回执污染过滤（判据与 extract-origin.py 同一套）——
QUIET_RES = (
    re.compile(r'推荐.{0,3}电影'),
    re.compile(r'请假条'),
    re.compile(r'手机怎么截图|苹果手机'),
    re.compile(r'会写代码吗'),
    re.compile(r'哪有好吃的'),
    re.compile(r'一年有几个月'),
    re.compile(r'怎么煮鸡蛋'),
    re.compile(r'会写诗吗'),
    re.compile(r'周杰伦'),
    re.compile(r'量子力学'),
    re.compile(r'东京有什么好玩'),
    re.compile(r'怎么减肥'),
    re.compile(r'要下雨吗|明天下雨'),
)
QUIZ_BACK_RES = (
    re.compile(r'今天天气怎么样'),
    re.compile(r'Blender'),
    re.compile(r'明天股票会涨吗'),
    re.compile(r'红烧肉怎么做'),
    re.compile(r'李白是哪个朝代的'),
)
POINTER = re.compile(r"(正文在|详见|见第|见「|见`|指向|参见)[^。\n]*")
LINK = re.compile(r"\[[^\]]*\]\([^)]*\)")
WHOLE_POINTER = re.compile(r"^\s*[（(]?\s*(正文|细则|细节|全文|见|详见)[^\n]{0,60}$")

# 记忆文件没有逐段时间戳（段是「## 小标题」切的，不是按发言时刻），所以日期只能取源文件
# 的最后修改时间——那是真日期，可靠到「那天改过」，但同一文件内各段先后分不出来。
# 时分秒没有来源，统一写 00:00:00 占位，不许拿建库时刻冒充（2026-11-02 木木定）。
TIME_UNKNOWN = "00:00:00"
# 每一段的创建日期：第一次入库那天定死，写进这张表，以后只读不改。
# 不能用文件 mtime——文件改一个字 mtime 就变今天，整册的历史日期会被抹平（木木 2026-11-02 指出）。
# 2026-11-08 拔脐带：这里原来指向 .dsh-switchman\memory\ ——那是 V2 的仓。00:46 那趟重建
# 真写进去过，V2 仓当场变脏（段日期.json / 缺日期.md 各 +8 行）。两本账跟着 MEM 一起归 V3。
STAMPF = 状态 / "段日期.json"
STAMPS = {}
MISS = []          # 新出现又没写日期的段，(sid, 标题)
RE_DAY = __import__("re").compile(r"20\d{2}-\d{1,2}-\d{1,2}")


def 补零日(日):
    """2026-1-5 → 2026-01-05；不是「年-月-日」的原样回（0000-00-00 这类别乱动）。

    2026-12-03 全审第 5 条：语料原来把标题里没补零的日期原样写进段头，下游
    切词.SEG_RE 只认 `\\d{4}-\\d{2}-\\d{2}`，这一段就被当正文并进上一段（整段丢掉）。
    写出去之前统一补零，两边口径回到一处。
    """
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(日 or "").strip())
    if not m:
        return 日
    return "%04d-%02d-%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def load_stamps():
    # DECISION: 日期表读坏了不许当第一次 | when: 2026-11-03 | cause: 做歪的
    # 原来任何异常都返回 {}，等于「所有段都是新出现的」——于是全部走 today() 兜底并写回表定死，
    # 整册历史日期被「今天」覆盖，而且因为已存进表，之后连 MISS 都不再报（智谱挑出来的）。
    if not STAMPF.exists():
        return {}                      # 第一次跑，正常
    try:
        import json as _j
        return _j.loads(STAMPF.read_text(encoding="utf-8"))
    except Exception as e:
        sys.stderr.write("段日期表读坏了（%s）——不敢当第一次，直接停，免得把整册日期写成今天\n"
                         % type(e).__name__)
        raise SystemExit(1)


def save_stamps(d):
    try:
        import json as _j
        STAMPF.write_text(_j.dumps(d, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                          encoding="utf-8")
    except Exception as e:
        print("段日期表写不进去：%s" % e)
        MISSING.append("段日期表（写不进去）")


def title_of(body):
    for ln in (body or "").splitlines():
        s = ln.strip()
        if s.startswith("#"):
            return s.lstrip("#").strip()[:40]
        if s:
            return s[:40]
    return ""


NO_DATE = "0000-00-00 00:00:00"


def day_stamp(p):
    """源文件最后修改日 + 00:00:00；mtime 读不到才写 0000-00-00。"""
    try:
        d = datetime.datetime.fromtimestamp(Path(p).stat().st_mtime).strftime("%Y-%m-%d")
        return "%s %s" % (d, TIME_UNKNOWN)
    except Exception:
        return NO_DATE


def substance(body):
    """去掉标题、链接、指针之后还剩多少实义字符（中文字 + 字母数字）。"""
    keep = []
    for ln in (body or "").splitlines():
        s = ln.strip()
        if not s or s.startswith("#") or WHOLE_POINTER.match(s):
            continue
        s = POINTER.sub("", LINK.sub("", s))
        keep.append(re.sub(r"[`*_>|\-—…·・\s]+", "", s))
    rest = "".join(keep)
    return rest


def substance_len(body):
    rest = substance(body)
    return len(re.findall(r"[\u4e00-\u9fff]", rest)) + len(re.findall(r"[A-Za-z0-9]", rest))


def receipt_hit(text):
    """回执污染检测：命中返回命中的问法原文，没命中返回 None。

    判据和 extract-origin.py 里那两套一样：回执里夹着考卷题目和杂问原话（我把题目贴给过智谱），
    进了语料考卷和安静闸就自己撞自己，历史上踩过两次（19→17、出声 0→2）。
    """
    for rx in QUIET_RES + QUIZ_BACK_RES:
        m = rx.search(text)
        if m:
            return m.group(0)
    return None


def split_body(text, cap=SEG_MAX):
    """把一份回执照长度切块。

    不切碎就没法检索：一份 47K 的回执当成一段，语义块被截断、字面又被海量词稀释，
    问「智谱第三轮说了什么」反而捞不到它。按行攒到 cap 就断，块数写进段首。
    """
    blocks, cur, size = [], [], 0
    for ln in text.splitlines():
        cur.append(ln)
        size += len(ln) + 1
        if size >= cap:
            blocks.append("\n".join(cur))
            cur, size = [], 0
    if cur:
        blocks.append("\n".join(cur))
    return blocks


def receipt_segments():
    """回执入库：一份文件切成几段，段首第一行是文件名——回执最强的检索信号。

    段号按文件名排序编，所以新增一份名字排在前面的回执会让后面整体挪号。
    **这是可接受的**：回执的出处用「文件名:行号」引用，不用锚点；换来源才需要锚点稳。
    """
    segs = {}
    for d, sid, kind in RECEIPT_DIRS:
        if not d.is_dir():
            print("缺目录：%s" % d)
            MISSING.append(str(d))
            continue
        buf = segs.setdefault(sid, [])
        newest = None
        for p in sorted(d.iterdir(), key=lambda x: x.name):
            if not (p.is_file() and p.suffix.lower() in (".md", ".txt")):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace").strip()
            except Exception as e:
                print("跳过读不动的回执：%s（%s）" % (p.name, e))
                continue
            if not text:
                print("跳过空回执：%s" % p.name)
                continue
            # DECISION: 回执污染按段拦，不按整份 | when: 2026-11-03 | cause: 做歪的
            # 原来一份 47K 的回执里出现一次污染词，整份（含无关的有用结论）全出局，
            # 而且源文件还在、下轮还剔、永远剔——死循环式的静默丢弃（智谱挑出来的）。
            _blocks_pre = split_body(text)
            _kept_pre, _dropped_pre = [], 0
            for _b in _blocks_pre:
                if receipt_hit(_b):
                    _dropped_pre += 1
                    continue
                _kept_pre.append(_b)
            if _dropped_pre:
                print("剔掉 %d/%d 段回执（命中污染词）：%s"
                      % (_dropped_pre, len(_blocks_pre), p.name))
            if not _kept_pre:
                print("整份回执都被剔掉，跳过：%s" % p.name)
                continue
            _blocks_pre_hint = _kept_pre
            stamp = day_stamp(p)
            if newest is None or stamp > newest:
                newest = stamp
            blocks = _blocks_pre_hint
            total = len(blocks)
            for i, b in enumerate(blocks, 1):
                tag = "<%s>" % p.name if total == 1 else "<%s> 第 %d/%d 段" % (p.name, i, total)
                buf.append((kind, "%s（文件日期 %s）\n\n%s" % (tag, stamp[:10], b)))
        if buf:
            STAMPS_EXTRA[sid] = newest or NO_DATE
    return segs


STAMPS_EXTRA = {}

# DECISION: 错题集也进语料，能搜得到 | when: 2026-11-03 | cause: 现场逼的
# 错题集原来是 kb.json + 一份 md 读物，都不在语料里——问「这个坑以前怎么修的」
# 检索和定位都指不到。现在 记忆\错题集.md 入库（ac000015），权重 0.90。
# 抽屉那一格先不加（木木 2026-11-03 定：等插件做完再加，然后做测试）。
# DECISION: 缺输入要让重建接得住 | when: 2026-11-02 | cause: 做歪的
# 原来缺目录/缺文件只 print 一行、照样退出 0，rebuild-index 的 rc |= step(...) 永远看到 0，
# 时间戳照写，检索侧以为索引是新的——「重建成功」绿了，重建的东西却少了一大块（智谱挑出来的）。
MISSING = []


def _keep_out(day, start):
    """规则20：子袋/测试壳（以及真空壳无后续）那几页不进常规检索。

    判据只有一份——检测器写的排除册（册\\空壳册.py）。读不到账一律放行，
    绝不让「账还没建」变成「整本轴都不进语料」。
    """
    try:
        from 共用.册 import 空壳册
        return 空壳册.blocked(day, start) is None
    except Exception:
        return True


def axis_write(out):
    r"""把 记忆\轴\<日期>.md 的每一行当成一段写进语料（2026-11-07：轴接入索引）。

    轴不放进 FILES 名单：那条路按 `^## ` 切段、时间只到「日」（强制 00:00:00），
    一天会被压成一坨，问「那段时间」永远命不中。这里一行一段，
    time 用这一行自己的起点（SEG_RE 要秒，补 :00），kind 记「轴」，sid 用日期。
    只读 记忆\轴\*.md（正本），不读 记忆\轴.md（当日副本＋欠账清单，收了就是重复）。

    2026-11-10：轴行并入前过一道规则20 的门（`_keep_out`）——子袋/测试壳那几页
    判出来就不进常规检索，原文留着，他问起某一天时我去翻。"""
    # 2026-11-13 03:24：轴不再进语料。以前抄本里有个 记忆\轴 的旧镜像，后来那目录干脆没了，
    # 于是库里 173 条轴行全走 axis_rows 这一路——那才是现在线上跑的口径。
    # 再让轴行进一遍 segments，同一批轴行就有了两个身份：一处改了别处不知道。
    # 轴的真身只有一处（.dsh-switchman\axis\正本\轴），由 db-build 的 collect_axis 收。
    return 0

    axis_dir = MEM / "轴"
    if not axis_dir.is_dir():
        return 0
    total = 0
    for p in sorted(axis_dir.glob("*.md")):
        rows = []
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
            m = RE_AXIS_ROW.match(ln)
            if not m or _gate.check(ln)[0]:
                continue
            hh, mm = [int(x) for x in m.group(2).split(":")[:2]]
            day = m.group(1) or p.stem
            if not _keep_out(day, "%02d:%02d" % (hh, mm)):
                print("  轴行 %s %02d:%02d 被排除（子袋/测试壳不进常规检索）" % (day, hh, mm))
                continue
            rows.append(HEAD % (p.stem, len(rows) + 1, "轴",
                                "%s %02d:%02d:00" % (day, hh, mm), ln))
        if not rows:
            continue
        (out / (p.stem + ".md")).write_text("".join(rows), encoding="utf-8")
        print("轴 %s -> corpus（%d 行）" % (p.stem, len(rows)))
        total += len(rows)
    return total


def _暂存目录():
    """这一趟先写这里，校验全过才换进 OUT；名字带 pid，崩溃留下的残件下次自己清。"""
    暂存 = OUT.with_name(OUT.name + ".暂存-%d" % os.getpid())
    shutil.rmtree(str(暂存), ignore_errors=True)
    暂存.mkdir(parents=True, exist_ok=True)
    return 暂存


# ---------------------------------------------------------------- 整批提交
# 2026-12-03 全审64 第二条：逐个 os.replace 进 OUT，中途一个失败，前面已经换上的
# 就留成新旧混合，外层 finally 只清暂存、不回滚。这里改成「先备份全部将被覆盖的
# 目标，再逐个换名；任一步失败按备份把每个目标原子写回，原来没有的删掉」。
# 日期账、缺日期清单也做成临时件，跟产物同一次提交、同一个回滚范围。
_换名 = os.replace        # 单列一层：测试在第二次换名时注入失败，不碰生产代码路径


def _写临时(目录, 名, 文本):
    """把 文本 写成 目录 下的同盘临时件（写完 fsync），返回路径，等最后一次性换名。"""
    fd, 路 = tempfile.mkstemp(prefix="." + 名 + ".tmp-", dir=str(目录))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(文本)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        try:
            os.unlink(路)
        except OSError:
            pass
        raise
    return Path(路)


def _写回字节(路径, 原):
    """回滚用：把备份字节写成同目录临时件再换名，失败不留半截。"""
    路径 = Path(路径)
    fd, 临 = tempfile.mkstemp(prefix="." + 路径.name + ".rollback-", dir=str(路径.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(原)
            f.flush()
            os.fsync(f.fileno())
        _换名(临, str(路径))
    except BaseException:
        try:
            os.unlink(临)
        except OSError:
            pass
        raise


def _整批提交(批次):
    """把 [(临时件, 目标)] 整批提交；任一步失败就按备份恢复全部目标，再原样抛出。

    备份目录放 OUT 旁边（同盘、读的人不扫这里），成功或回滚完就删。恢复失败不吞：
    带着原始失败一起抛 RuntimeError，让人看得见哪些目标没恢复回去。
    """
    批次 = [(Path(源), Path(目标)) for 源, 目标 in 批次]
    备份目录 = tempfile.mkdtemp(prefix=".语料提交-", dir=str(OUT.parent))
    备份 = []
    已换 = 0
    try:
        for i, (源, 目标) in enumerate(批次):
            if 目标.exists():
                背 = os.path.join(备份目录, "%03d" % i)
                shutil.copy2(str(目标), 背)
                备份.append((目标, 背))
            else:
                备份.append((目标, None))
        for 源, 目标 in 批次:
            _换名(str(源), str(目标))
            已换 += 1
    except BaseException as e:
        # 只回滚已经换上去的那几个；还没轮到的不动，免得拿同样的权限错误再撞一次。
        回滚错 = []
        for 目标, 背 in reversed(备份[:已换]):
            try:
                if 背 is None:
                    if 目标.exists():
                        os.unlink(str(目标))
                else:
                    with open(背, "rb") as f:
                        原 = f.read()
                    _写回字节(目标, 原)
            except OSError as e2:
                回滚错.append("%s（%s）" % (目标, e2))
        if 回滚错:
            raise RuntimeError("语料提交失败，回滚也没全成：%s；原始失败：%s"
                               % ("；".join(回滚错), e)) from e
        raise
    finally:
        shutil.rmtree(备份目录, ignore_errors=True)


def _产出(暂存):
    # 一个 sid 可能对应多个文件（2026-11-02 常设拆四册），先按 sid 攒起来，
    # 最后合写一个 corpus 文件、段号连续编——anchor 是主键，分开写会撞。
    segs, names, stamps = {}, {}, {}
    for name, sid, kind in FILES:
        # 决策索引是现扫出来的（V3 本体那 90 条注记），住在状态目录；
        # 别的十四个都是从正本读。这一条不许从正本读——正本里那份是 V2 的旧表，已经归档进抽屉了。
        src = (状态 / "决策索引.md") if name == "决策索引" else (MEM / (name + ".md"))
        if not src.is_file():
            print("缺文件：%s" % src)
            MISSING.append(str(src))
            continue
        stamps[sid] = day_stamp(src)
        names.setdefault(sid, []).append(name)
        text = src.read_text(encoding="utf-8", errors="replace")
        parts = re.split(r"(?m)^## ", text)
        buf = segs.setdefault(sid, [])

        pre = parts[0].strip()
        pre = re.sub(r"(?m)^# .*\n?", "", pre).strip()
        if pre:
            buf.append((kind, "记忆文件「%s」前言：\n%s" % (name, pre)))

        for p in parts[1:]:
            p = p.rstrip()
            if not p.strip():
                continue
            # 把被 split 掉的 "## " 还给标题，标题进正文
            buf.append((kind, "## " + p))

    # 2026-11-02：回执目录并入，段落攒进同一个 sid 的 buf
    for sid, buf in receipt_segments().items():
        segs.setdefault(sid, []).extend(buf)
        names.setdefault(sid, []).append("回执")
        stamps.setdefault(sid, STAMPS_EXTRA.get(sid, NO_DATE))

    total, dropped, blocked = 0, 0, 0
    global STAMPS
    STAMPS = load_stamps()
    name_of = {}
    for nm, sd, kd in FILES:
        name_of.setdefault(sd, nm + ".md")
    for sd in segs:
        name_of.setdefault(sd, sd + ".md")
    for sid, buf in segs.items():
        label = "+".join(names[sid])
        out = []
        # 段号 n 按「所有段」编，滤掉的只少一行、不重排——保 anchor 稳定，
        # 不然前面少一段，后面全体挪号，文档里引用的锚点全失效。
        for n, (kind, body) in enumerate(buf, 1):
            _blocked, _why, _ = _gate.check(body)
            if _blocked:
                blocked += 1
                print("  拦下 %s-%03d（%s）：%s" % (sid, n, _why[0],
                      (body.splitlines() or [""])[0][:36]))
                continue
            sl = substance_len(body)
            if sl < THIN_CHARS:
                dropped += 1
                print("  滤掉 %s-%03d（实义 %d 字）：%s" % (
                    sid, n, sl, (body.splitlines() or [""])[0][:40]))
                continue
            key = sid + '|' + title_of(body)
            ttl = title_of(body)
            day = STAMPS.get(key)
            if not day:
                m = RE_DAY.search(ttl)
                if m:
                    day = m.group(0)
                else:
                    day = datetime.date.today().isoformat()
                    MISS.append((sid, ttl))      # 没写日期，机器记着催
            # 2026-12-03 全审第 5 条：标题或旧账里的 2026-1-5 一律补成 2026-01-05 再写，
            # 下游 切词.SEG_RE 只认补零日期；旧账顺手改正，下一趟就不用再补。
            day = 补零日(day)
            STAMPS[key] = day
            out.append(HEAD % (sid, n, kind, day + " " + TIME_UNKNOWN, body))
        header = "# %s | 记忆：%s | %s\n\n" % (sid, label, stamps[sid][:16])
        (暂存 / (sid + ".md")).write_text(header + "\n".join(out), encoding="utf-8")
        print("%s -> %s（%d 段，时间 %s）" % (label, sid, len(out), stamps[sid]))
        total += len(out)
    axis_n = axis_write(暂存)
    # 2026-11-13 03:27：轴行不再进语料（见 axis_write 顶上那段），改由 db-build 从轴正本收进 axis_rows。
    # 但「轴一行都没认上」这道硬闸必须留着，只是检查的地方换了：这里数一遍轴正本里认得的行，
    # 数不出来就硬停——绝不允许「库照样建成、只是少一百多条轴行」再被原子换名（2026-11-07 的教训）。
    _轴正本 = 路径.轴正本()
    _轴行 = 0
    if _轴正本.is_dir():
        for _p in sorted(_轴正本.glob("*.md")):
            for _ln in _p.read_text(encoding="utf-8", errors="replace").splitlines():
                if RE_AXIS_ROW.match(_ln) and not _gate.check(_ln)[0]:
                    _轴行 += 1
    if _轴行 == 0:
        sys.exit("轴一行都没认上（轴正本 %s）：格式没认上，不换库" % _轴正本)
    print("轴正本认得 %d 行（由建库那一步收进 axis_rows，不再重复进语料）" % _轴行)
    print("合计 %d 段，滤掉 %d 段，门槛拦下 %d 段" % (total, dropped, blocked))
    if MISSING:
        print("!! 缺 %d 处输入（上面列了）——这次建出来的库是不全的" % len(MISSING))
        sys.exit(1)
    # 2026-12-03 全审64 第二条：校验全过才落盘，产物和元数据整批提交。
    # 日期账、缺日期清单也先写成同盘临时件（这一步不碰任何现存文件），跟产物一起
    # 交给 _整批提交；任一替换失败就按备份恢复全部，元数据也在同一个回滚范围里。
    import json as _j
    缺日期文本 = "".join([
        "# 缺日期的段（每次重建重写）\n",
        "这些段是新出现的、标题里又没写日期，只能按「第一次看到那天」记。\n",
        "要修：在标题里补上真实日期（如「## 某某（2026-11-02 定）」），下次重建就改了。\n",
    ] + ["- %s ｜ %s\n" % (sid, ttl) for sid, ttl in MISS])
    批次 = []
    try:
        OUT.mkdir(parents=True, exist_ok=True)
        STAMPF.parent.mkdir(parents=True, exist_ok=True)
        状态.mkdir(parents=True, exist_ok=True)
        for _f in sorted(暂存.glob("*.md")):
            批次.append((_f, OUT / _f.name))
        批次.append((_写临时(
            STAMPF.parent, STAMPF.name,
            _j.dumps(STAMPS, ensure_ascii=False, indent=1, sort_keys=True) + "\n"), STAMPF))
        批次.append((_写临时(状态, "缺日期.md", 缺日期文本), 状态 / "缺日期.md"))
        _整批提交(批次)
    finally:
        # 提交成功时临时件已经被换名走了；失败/回滚时把剩下的临时件清掉，不留在 state 里。
        for _源, _ in 批次:
            try:
                if _源.is_file():
                    os.unlink(str(_源))
            except OSError:
                pass
    if MISS:
        print("!! 缺日期 %d 条（清单：%s）" % (len(MISS), 状态 / "缺日期.md"))
        for sid, ttl in MISS[:5]:
            print("   %s ｜ %s" % (sid, ttl))


def main():
    暂存 = _暂存目录()
    try:
        return _产出(暂存)
    finally:
        shutil.rmtree(str(暂存), ignore_errors=True)


if __name__ == "__main__":
    main()
