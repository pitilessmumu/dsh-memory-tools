# -*- coding: utf-8 -*-
"""时间轴的同一道门：金字塔立法（落盘校验面）。

# DECISION: 时间轴金字塔立法（木木 2026-11-12 02:06 重提，WB 2026-11-12 落地）
#   原话：「拉长尾巴可以，但顶住后面的东西就不能再拉；往上抬一行，必须保证下面是空的。」
#   本意：时间轴一层压一层，下面空着才许往上走；允许层与层之间有空隙（缝合法，11-07 定）。
#
#   这不是第二道守卫。qualify() 判「新起点能不能写」，本模块判「写下去以后，
#   这一行的止会不会顶穿下一行、起点会不会插进上一行」—— 同一道门的两个面，
#   判据只有本文件一处，别处不许再抄一把尺子。11-07 22:32「放行只许一道门」照旧。
#
#   为什么要单独成文件：落轴主路、主轴汇总、回档、排异上轴、合并排异都写轴，
#   以前各自 write_text，qualify 只在主路建新行时被调用一次，改止/重铺/追加
#   全从后门走 ——「四格守卫是个摆设」就是这个意思。现在所有写盘前统一过这里。
#
#   判据（两条，只认「本页」= 同一 sid，别的页在同一时段写是双绘范，不挡）：
#     一、改止：止 > 同页紧接着下一行的起点 → 收到那个起点，并报一句为什么被压住。
#        止 == 下一行起点是「接上」，合法；止 < 下一行起点是「缝」，合法。
#     二、抬起点：用**原始的止**（还没改止）判。本行起点落进前一行原止以内，
#        且本行没有把前一行剩下的尾巴整个接过去（本行止 <= 前一行原止）→
#        整趟不许落，一个字都不改，报出来。本行止已经越过前一行原止时，
#        尾巴全被本行接住，才允许把前一行收到本行起点。
#        —— 先改止再判占会让 e == s 漏过去（11-12 复审实测：
#        [09:00-11:00] + [10:30-10:45] 被剪成 09:00-10:30 还许写）。
#
#   跨零点：止 < 起的行按次日折算；起止带日期前缀时按**绝对日偏移**排序与比较
#   （`- 2026-11-06 23:20-2026-11-07 00:15` 与 11-07 那份轴里的 `23:30-23:50`
#   不在同一天，不许拿同钟点当一前一后）。同日里跨零点的段，只把它**后面**的
#   凌晨行归到次日格；排在前面的凌晨行仍是本日的，不跟着挪。
#
#   止写 `??` 的行不许再当「不参与」：它的起点照样给前一行当边界（前一行止越过它
#   就整趟不落），它自己判不了止只跳过「改止」这一半；它后面的行也不能算「下面空着」。
#
#   三、拍判据（木木 2026-11-12 03:5x 定，WB 落地）：轴上的时间头必须是钟索引里
#   真实存在的那一拍。钟在 `.dsh-switchman/state/clock/<天>.txt`，一行一拍
#   `22:24:16 夏`；天从 `_基准日(行们)` 拿。
#     · 止必须**秒级精确**等于某一拍，否则整趟不落、点名那一行，并报最近的
#       上一拍 / 下一拍各差几秒（只报、只拒，绝不替人把止剪到最近拍）。
#     · 起可能只写到分钟（`22:11`）：允许，但那一分钟里必须有一拍，没有就点名拒。
#     · 起或止落在钟覆盖范围之外（钟只记了当天一段）、钟文件读不到 —— 只记因、
#       不拦：没有钟绝不挡写入。fail-open 只留给「钟」这一样原料。
#     · 基准日**不 fail-open**（木木 2026-11-16 定：「门 fail-open 要删，基准日由
#       调用方传」）：调用方传 基准日（平时今天，补轴/整平传那天）；没传才退回
#       标题/日期前缀；两样都认不出就整份不落，因里写清「基准日认不出」——门
#       不再替调用方猜日子，也不许猜不出就放行。
#   这条判据只许写在本文件，别处不许再抄一把尺子。
#
#   四、拍判据只管这一趟动过的行（木木 2026-11-12 04:03 定）：判据一个字不改，只改它
#   作用在哪几行。`验金字塔(行们, 旧=None, 基准日=None)`：不给旧文 = 老调用方，拍这条只报不拦；
#   给了旧文 = 拿 Counter(旧) 把盘上老行逐行抵掉，抵掉的是「老行，本趟没动」只记因，
#   新增的行和内容变了的行才硬拒。不然 12 天的老行全过不了门，写轴就被冻住。
#
#   五、身份自洽（木木 2026-11-19 定，认号改造 T9）：「位置」和「身份」是两件事，分开判。
#   位置只看本页（验金字塔：谁压谁），身份只看这一天（查身份：一号一段、一段一号）。
#   拒三样：同一天同一个号落在两条段行（跨壳也算重号——号按天唯一）；同一 (壳, 起秒)
#   两行号不同（一段两个号）；同一 (壳, 起秒, 止秒) 两行同号（一段重复落）。
#   许：不同壳在同一时段各写一行（双绘范）、号跳号/乱序、止之间留空档、跨零点按 +86400
#   折算后再比。只罚本趟动过的行，盘上早就重号/重段的老账不重罚，否则那一天再也写不进去。
#   这条判据同样只许写在本文件，别处不许再抄一把尺子。
#
#   除了这一处读钟，其余仍是纯函数：不 import 任何工程模块、不写日志、不写盘。
#   调用方自己决定「不落」时退几码。返回 (许不许写, 新行们, 为什么列表)。
"""
import os
import re
from collections import Counter
from datetime import date, timedelta

from . import 路径
from . import 轴 as 轴册

# 2026-11-12 05:50 加：段号。行首允许一个可选字母号（`- A 04:16-05:11 …`）。
# 2026-11-14 修：号改成命名捕获（label）——原来是不捕获组，改止收止重砌行时
# 拿不回来，顶穿收止那一行会丢号（WB 补金字塔门测试时抓出来的）。命名组不挪老组号，
# 没有号的老行 label=None 照旧。
RE_LINE = re.compile(
    r"^- (?:(?P<label>%s)[ \t]+)?(?P<d1>\d{4}-\d{2}-\d{2} )?(?P<s>\d{1,2}:\d{2}(?::\d{2})?)-"
    r"(?P<d2>\d{4}-\d{2}-\d{2} )?(?P<e>\d{1,2}:\d{2}(?::\d{2})?|\?\?) "
    r"\[(?P<sid>[^\]]+)\](?P<body>.*)$"
    % 轴册.段号式
)
RE_TITLE = re.compile(r"^#\s*(?:轴\s*[·・]\s*)?(\d{4}-\d{2}-\d{2})\s*$")

# 收止的噪声阀：跟 axis-gap.py 的 NOISE 同值同由（上一行止带秒、下一行起只到分钟）。
# 2026-11-12 03:33 复审 9d65de8d 指出：没有这把尺子，门会把 00:35:30 削成 00:35:00，
# 11-06 那份真轴一次被削 13 行，12 行只差 5–73 秒——那是编时间，不是修轴。
NOISE = 90


def _sec(text):
    """HH:MM 或 HH:MM:SS → 秒；认不出给 None（?? 之类）。"""
    try:
        bits = [int(x) for x in text.split(":")]
    except (ValueError, AttributeError):
        return None
    if len(bits) == 2:
        return bits[0] * 3600 + bits[1] * 60
    if len(bits) == 3:
        return bits[0] * 3600 + bits[1] * 60 + bits[2]
    return None


def _fmt(sec, with_seconds):
    """秒 → 行头写法，保留原来那一行带不带秒的格式，别把 22:30 写成 22:30:00。"""
    sec = int(sec) % 86400
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return "%02d:%02d:%02d" % (h, m, s) if with_seconds else "%02d:%02d" % (h, m)


def _日(text):
    try:
        return date.fromisoformat(text.strip())
    except (ValueError, TypeError, AttributeError):
        return None


def _基准日(行们):
    """这一份轴归哪一天：先认标题 `# 轴 · YYYY-MM-DD`，再退到第一个日期前缀。

    有了基准日，带日期前缀的行才能折成绝对日偏移；没有日期前缀的普通行
    按基准日算（同一份轴里的同钟点就是同一天）。
    """
    for 行 in 行们:
        m = RE_TITLE.match(行.strip())
        if m:
            d = _日(m.group(1))
            if d is not None:
                return d
    for 行 in 行们:
        m = RE_LINE.match(行)
        if m and m.group("d1"):
            d = _日(m.group("d1"))
            if d is not None:
                return d
    # 不拿 d2 当基准（2026-11-12 六条硬伤之四）：基准日只认标题和 d1，d2 只给「止」
    # 折算日期。以前没标题时退到 d2，而 s_off 又只按 d1 算，于是
    # `23:20-2026-11-07 00:15` 被读成 11-07 23:20 - 11-08 00:15（差一整天）。
    return None


# ---------------------------------------------------------------- 钟索引（拍判据的原料）
# 钟 `.dsh-switchman/state/clock/<天>.txt`：段头 `[sid] 35 拍 18:27:45-18:43:31` 只当注释，
# 一行一拍 `HH:MM:SS 木|夏`。这里只认「拍在不在」，段头对不对账不归这道门管
# （clock-index.py 的 read_clock 管那件事）。
#
# 默认目录从本文件位置推；夹具可以改 `轴门.钟目录` 或给 DSH_AXIS_CLOCK 环境变量，
# 让它指到 tempfile 里去 —— 判据本身一个字都不用改。
# 2026-11-14 搬进共用册（v3\run\共用\册\轴门.py）：钟目录改问 路径.钟目录()（册里只有
# 路径.py 知道东西在哪），不再拿 __file__ 往上硬推层数。判据（占位 / 改止）一字没动。
RE_拍 = re.compile(r"^(\d{1,2}):(\d{2}):(\d{2})\s+[木夏]\s*$")


def 钟文件(天):
    """某一天的钟索引文件路径（只算路径，不碰盘）。夹具靠改 `DSH_AXIS_CLOCK` 指过去。"""
    目录 = os.environ.get("DSH_AXIS_CLOCK") or str(路径.钟目录())
    return os.path.join(目录, "%s.txt" % (天,))


class _钟:
    """一天的拍，按**最大空档**折成一个圈：跨零点的钟（18:27→次日 05:20）也读得对。

    圈 = 从最大空档后面那一拍起，顺时针走到空档前的最后一拍。`在内()` 判的
    「钟覆盖范围」就是这个圈；圈外面那段钟没记，按判不了处理（fail-open）。
    """

    def __init__(self, 拍):
        self.拍 = sorted(set(int(t) % 86400 for t in 拍))
        self.集 = set(self.拍)
        n = len(self.拍)
        if not n:
            self.起, self.长 = 0, -1
        elif n == 1:
            self.起, self.长 = self.拍[0], 0
        else:
            空 = [((self.拍[(i + 1) % n] - self.拍[i]) % 86400, i) for i in range(n)]
            最大, i = max(空)
            self.起 = self.拍[(i + 1) % n]
            self.长 = (86400 - 最大) % 86400

    def 有(self, 秒):
        return 秒 in self.集

    def 在内(self, 秒):
        """这一秒落在钟记过的那一段里吗（圈内）。"""
        if not self.拍:
            return False
        return (秒 - self.起) % 86400 <= self.长

    def 这一分钟(self, 秒):
        """这一分钟里的拍（分钟级起点只要求「有一拍」）。"""
        m = 秒 // 60
        return [t for t in self.拍 if t // 60 == m]

    def 上一拍(self, 秒):
        """不晚于 `秒` 的最近一拍（接上是 0 秒）；一拍都没有给 None。"""
        最好 = None
        for t in self.拍:
            d = (秒 - t) % 86400
            if 最好 is None or d < 最好[0]:
                最好 = (d, t)
        return 最好[1] if 最好 else None

    def 下一拍(self, 秒):
        """不早于 `秒` 的最近一拍（正好是拍就是 0 秒）；一拍都没有给 None。"""
        最好 = None
        for t in self.拍:
            d = (t - 秒) % 86400
            if 最好 is None or d < 最好[0]:
                最好 = (d, t)
        return 最好[1] if 最好 else None

    def 最近(self, 秒):
        """离 `秒` 最近的一拍（按秒数距离，不偏前不偏后）。收止用。"""
        选 = min(((min((秒 - t) % 86400, (t - 秒) % 86400), t) for t in self.拍),
                 default=(0, None))
        return 选[1]


def 读钟(天):
    """读某一天的钟 → `_钟`；没有这个文件 / 读不了 / 一拍都没有 → None（fail-open）。"""
    if 天 is None:
        return None
    try:
        p = 钟文件(天)
        with open(p, encoding="utf-8", errors="replace") as fh:
            行们 = fh.read().splitlines()
    except (OSError, ValueError, TypeError):
        return None
    拍 = []
    for 行 in 行们:
        m = RE_拍.match(行.strip())
        if m:
            拍.append(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)))
    return _钟(拍) if 拍 else None


def 选钟(基准, 加天=0):
    """这一行的钟：跨零点优先用次日的钟；那天没有钟就退回基准日的钟。

    为什么要有这个回退：钟文件是**按真实日期**一天一个，可夹具（和「钟只记了当天
    一段」那种）会把 18:27→次日 05:20 写在同一份文件里。次日有钟就用次日的，
    没有就还读这一份——两条路都只读，不猜时间。
    """
    if 基准 is None:
        return None
    if 加天:
        钟 = 读钟(基准 + timedelta(days=加天))
        if 钟 is not None:
            return 钟
    return 读钟(基准)


def 日偏移(m, 端, 基准):
    """这一行的「起」或「止」落在基准日的第几天（0 = 当天，1 = 次日）。

    有日期前缀就按前缀算；止早于起就是跨了零点。口径跟 验金字塔 折 s_abs/e_abs
    一样，门里只此一处，别处不要再算一遍。
    """
    if 基准 is None:
        return 0
    d1, d2 = m.group("d1"), m.group("d2")
    s, e = _sec(m.group("s")), _sec(m.group("e"))
    跨零点 = s is not None and e is not None and e < s
    if 端 == "s":
        d = _日(d1) if d1 else None
        if d is None and d2:
            d = _日(d2)
            if d is not None:
                return (d - 基准).days - (1 if 跨零点 else 0)
        return (d - 基准).days if d is not None else 0
    d = _日(d2) if d2 else None
    if d is not None:
        return (d - 基准).days
    d = _日(d1) if d1 else None
    if d is not None:
        return (d - 基准).days + (1 if 跨零点 else 0)
    return 1 if 跨零点 else 0


def _查拍(行们, 基准, 因, 旧=None):
    """拍判据：止必须是钟上真实的一拍；起只到分钟的，那一分钟里必须有拍。

    这条只管「这一趟真正动过的行」（2026-11-12 04:03 木木定：判据不动，只改它作用在哪几行）：
      · 旧 is None —— 老调用方报不上来哪些行是本趟写的：全查，但**只报不拦**；
        真报了东西才在因里加一句「老调用方，拍这条只报不拦」（干净时不多话）。
      · 旧 给了 —— 拿 Counter(旧) 把盘上老行一行一行抵掉：抵掉的是「老行，本趟没动」，
        只记因不拦；只有新增的行和内容变了的行才硬拒。
    不这么分，12 天的老行会被一起硬拒，写轴整个冻住（04:0x 之前就是这个毛病）。

    返回 False = 不许落。钟不可用 / 这一段在钟覆盖范围外 → 只记因、不拦（fail-open），
    绝不因为没钟把写入挡死。只报、只拒，绝不替人改时间。
    """
    if 基准 is None:
        因.append("钟：没有钟可用（这份轴认不出基准日），这条没查 —— 拍判据不拦")
        return True
    基钟 = 读钟(基准)
    if 基钟 is None:
        因.append("钟：没有钟可用（%s 读不到），这条没查 —— 拍判据不拦" % 钟文件(基准))
        return True

    if 旧 is None:
        待查 = None  # 老调用方：哪些行动过不知道，全查、只报不拦
    else:
        # 用 Counter 抵：同一行文在盘上有几份就抵几份，剩下没抵掉的位置就是本趟新增/改过的。
        # 重铺只是换位置、行文不变，照样抵得掉；改了内容/加了秒的老行抵不掉，按新行查。
        剩 = Counter(旧)
        待查 = set()
        for i, 行 in enumerate(行们):
            if 剩[行] > 0:
                剩[行] -= 1
                continue
            待查.add(i)
    拦 = 待查 is not None
    已道明 = [拦]

    def _报(句):
        """记一条因。老调用方第一次真报东西时，先把「只报不拦」道明（干净的时候不多话）。"""
        if not 拦 and not 已道明[0]:
            因.append("钟：老调用方，拍这条只报不拦（没给旧文，认不出哪些行是本趟动的）")
            已道明[0] = True
        因.append(句)

    许 = True
    for i, 行 in enumerate(行们):
        m = RE_LINE.match(行)
        if not m:
            continue
        if 拦 and i not in 待查:
            因.append("第%d行 老行，本趟没动 —— 拍判据只查本趟新增/改过的行" % (i + 1))
            continue
        s, e = _sec(m.group("s")), _sec(m.group("e"))
        if s is None or e is None:
            continue  # 止写 ?? 的行判不了，跳过（不参与这条）

        止钟 = 选钟(基准, 日偏移(m, "e", 基准)) or 基钟
        if not 止钟.有(e):
            if not 止钟.在内(e):
                _报("第%d行 止 %s 落在钟覆盖范围外（钟里没有这一段）→ 判不了，不拦"
                    % (i + 1, m.group("e")))
            else:
                上, 下 = 止钟.上一拍(e), 止钟.下一拍(e)
                if 拦:
                    许 = False
                _报(
                    "第%d行 止 %s 不是拍；最近的上一拍 %s（差 %d 秒），下一拍 %s（差 %d 秒）"
                    % (i + 1, m.group("e"),
                       _fmt(上, True), (e - 上) % 86400,
                       _fmt(下, True), (下 - e) % 86400))

        if m.group("s").count(":") < 2:
            起钟 = 选钟(基准, 日偏移(m, "s", 基准)) or 基钟
            if not 起钟.这一分钟(s):
                if 起钟.在内(s):
                    上, 下 = 起钟.上一拍(s), 起钟.下一拍(s)
                    if 拦:
                        许 = False
                    _报(
                        "第%d行 起点 %s 只到分钟，那一分钟里没有拍；"
                        "最近的上一拍 %s（差 %d 秒），下一拍 %s（差 %d 秒）"
                        % (i + 1, m.group("s"),
                           _fmt(上, True), (s - 上) % 86400,
                           _fmt(下, True), (下 - s) % 86400))
                else:
                    _报("第%d行 起点 %s 落在钟覆盖范围外（钟里没有这一段）→ 判不了，不拦"
                        % (i + 1, m.group("s")))
    return 许


def 验金字塔(行们, 旧=None, 基准日=None):
    """落盘前过门。返回 (许不许写, 新行们, 为什么列表)。

    行们：轴文件的全部行（含标题、欠账、空行）。认不出的行原样保留，不猜。
    旧：只为兼容调用签名留着，门里已经不用（拍判据 2026-11-12 04:52 从门口摘除）。
    基准日：这份轴归哪一天，**由调用方传**（平时今天，补轴/整平传那天）。没传才
    退回标题/日期前缀；两样都认不出就整份不落——不再 fail-open（2026-11-16 定）。
    同一 sid 才算「本页」；止写 ?? 的行起点仍当边界，只是自己不收止。
    """
    出 = list(行们)
    因 = []
    许 = True
    基准 = _日(基准日) if 基准日 not in (None, "") else None
    if 基准 is None:
        基准 = _基准日(行们)
    if 基准 is None:
        return False, 出, [
            "基准日认不出，这份轴不落：调用方没传基准日，轴里也没有标题 `# 轴 · YYYY-MM-DD`"
            "或日期前缀 —— 门不替人猜日子（2026-11-16 木木定：删 fail-open，给不出就不放行）"]
    组 = {}

    for i, 行 in enumerate(出):
        m = RE_LINE.match(行)
        if not m:
            continue
        s = _sec(m.group("s"))
        if s is None:
            continue
        e = _sec(m.group("e"))
        d1, d2 = m.group("d1"), m.group("d2")
        s_off = 0
        if 基准 is not None and d1:
            d1日 = _日(d1)
            if d1日 is not None:
                s_off = (d1日 - 基准).days * 86400
        elif 基准 is not None and d2:
            # d2-only 行（`- 23:20-2026-11-07 00:15`）：起点没写日期，按「止日往前推」
            # 定位——止时间比起时间小就是跨了零点，起点在止日前一天；否则同一天。
            # 这样 s_off 和 e_off 用的是同一个 d2 口径，不会一个按 d1、一个按 d2。
            d2日 = _日(d2)
            if d2日 is not None:
                s_off = (d2日 - 基准).days * 86400
                if e is not None and e < s:
                    s_off -= 86400
        s_abs = s + s_off
        if e is None:
            e_abs = None
        else:
            e_off = s_off
            if 基准 is not None and d2:
                d2日 = _日(d2)
                if d2日 is not None:
                    e_off = (d2日 - 基准).days * 86400
            e_abs = e + e_off
            if e_abs < s_abs:
                e_abs += 86400
        组.setdefault(m.group("sid"), []).append({
            "i": i, "s": s_abs, "e": e_abs, "原e": e_abs,
            "s0": s, "m": m, "sid": m.group("sid"),
            "有日期": bool(d1 or d2),
        })

    for sid, 本页 in 组.items():
        # 同日里跨零点的段，只把它**后面**的凌晨行归到次日格。排在它前面的
        # 凌晨行是本日的（整天轴的最后一段跨到次日，一早的行在它前面），
        # 一起挪会把整天顺序打乱、还会凭空剪出重叠。
        跨位 = [x["i"] for x in 本页
                if x["e"] is not None
                and x["e"] // 86400 > x["s"] // 86400
                and x["s"] // 86400 == 0]
        if 跨位:
            起 = min(跨位)
            for x in 本页:
                if (not x["有日期"] and x["i"] > 起 and x["s0"] < 12 * 3600
                        and not (x["e"] is not None
                                 and x["e"] // 86400 > x["s"] // 86400)):
                    x["s"] += 86400
                    if x["e"] is not None:
                        x["e"] += 86400
                        x["原e"] += 86400
        本页.sort(key=lambda x: (x["s"], x["e"] if x["e"] is not None else 10 ** 9))

    # 一、（2026-11-12 04:52 摘除）这里原来还有一道「拍判据」：止必须秒级对上钟里某一拍。
    # 木木 04:20-04:26 说透了：守卫只管三件事——这一段是不是这一段、内容在不在这段、该往哪排，
    # 它不管秒；一次真重叠，四格里已经有解法（止由后面那行给、顶穿就上浮、前后都占就回老壳）。
    # 这条是我自己加的、方向错了（契约要的是「取」起点，我写成了「拒」起点），已经从门口拿掉。
    # `_查拍()` 还留着，只当只读核对用：问「哪些行的时间头不在钟上」，不拦任何写入。

    # 二、占位：先拿**原始的止**判，命中就整趟不落、一个字不改。
    for sid, 本页 in 组.items():
        for k, 行 in enumerate(本页):
            for 前 in 本页[:k]:
                if 前["原e"] is None:
                    许 = False
                    前止 = "??（不明）"
                elif 前["原e"] <= 行["s"]:
                    continue
                elif 前["s"] == 行["s"]:
                    # 同一页两行同起点：谁压谁分不出来，也是「下面不空」
                    许 = False
                    前带秒 = 前["m"].group("e").count(":") == 2
                    前止 = _fmt(前["原e"], 前带秒)
                elif 行["e"] is None or 行["e"] <= 前["原e"]:
                    许 = False
                    前带秒 = 前["m"].group("e").count(":") == 2
                    前止 = _fmt(前["原e"], 前带秒)
                else:
                    # 本行止已越过前一行原止：尾巴整个被本行接住，允许改止
                    continue
                因.append(
                    "第%d行 起点 %s 下面不空（前一行止 %s）→ 整趟不落"
                    "（金字塔：往上抬一行，下面必须是空的）"
                    % (行["i"] + 1, 行["m"].group("s"), 前止)
                )
                break
    if not 许:
        return False, list(行们), 因

    # 三、改止：占位判完才动；顶住下一行起点就收，不许一路拉过去把下一行盖住。
    for sid, 本页 in 组.items():
        for k, 行 in enumerate(本页):
            if 行["e"] is None:
                continue
            后 = [x["s"] for x in 本页[k + 1:] if x["s"] > 行["s"]]
            if not 后:
                continue
            上界 = min(后)
            if 行["e"] <= 上界:
                continue
            if 行["e"] - 上界 <= NOISE:
                # 差在噪声以内：下一行起点只到分钟（00:35），本行止带秒（00:35:30），
                # 拿整分去剪真秒数就是编时间。判据跟 axis-gap.py 的 NOISE=90 同一把尺子。
                continue
            m = 行["m"]
            带秒 = m.group("e").count(":") == 2
            因.append(
                "第%d行 止 %s 顶住下一行起点 %s → 收到 %s"
                "（金字塔：顶住后面的就不能再拉）"
                % (行["i"] + 1, m.group("e"), _fmt(上界, 带秒), _fmt(上界, 带秒))
            )
            行["e"] = 上界

        # 只重建被压过止的行，别的行一个字不动（不许顺手改格式）
        for 行 in 本页:
            if 行["e"] == 行["原e"]:
                continue
            m = 行["m"]
            带秒 = m.group("e").count(":") == 2
            前日期 = m.group("d1") or ""
            止日 = ""
            if 前日期 and 基准 is not None:
                起日 = 基准 + timedelta(days=行["s"] // 86400)
                新止日 = 基准 + timedelta(days=行["e"] // 86400)
                if 新止日 != 起日:
                    止日 = 新止日.isoformat() + " "
            elif m.group("d2"):
                # d2-only 行：那个日期是这一行唯一的日期标记，改止后不许丢
                # （2026-11-12 六条硬伤之四：以前只认 d1，23:20-2026-11-07 00:15
                #  被收成 23:20-00:10，第二天就分不出是哪天了）。
                原止日 = _日(m.group("d2"))
                if 原止日 is not None:
                    if 基准 is not None:
                        新止日 = 基准 + timedelta(days=行["e"] // 86400)
                    else:
                        原e = _sec(m.group("e"))
                        起日 = 原止日
                        if 原e is not None and 原e < 行["s0"]:
                            起日 -= timedelta(days=1)
                        新止日 = 起日 + timedelta(days=行["e"] // 86400)
                    止日 = 新止日.isoformat() + " "
            号 = (m.group("label") + " ") if m.group("label") else ""
            出[行["i"]] = "- %s%s%s-%s%s [%s]%s" % (
                号, 前日期, m.group("s"), 止日, _fmt(行["e"], 带秒), sid, m.group("body")
            )
    return 许, 出, 因


# ------------------------------------------------------------ 身份自洽（认号改造 T9）
# 2026-11-19：段号从「显示把手」升级成「轴发的号」，于是必须有一道闸回答两件事——
# 同一天里这个号是不是只落在一条段行上，这一条段行是不是只有一个号。
# 位置（谁压谁）仍归 验金字塔；这里一个字都不判位置，两把尺子不许混。


def _动过的行(行们, 旧行们):
    """本趟新增/改过的行号（0 起）：拿 Counter 把盘上旧行逐行抵掉，剩下的就是动过的。

    旧行们=None（调用方报不上来哪些行是本趟写的）＝每一行都当动过的。
    这是唯一的定义处：轴写._动过的行 改成转调这里，不再自己维护第二份。
    """
    if 旧行们 is None:
        return set(range(len(行们)))
    剩 = Counter(旧行们)
    动 = set()
    for i, 行 in enumerate(行们):
        if 剩[行] > 0:
            剩[行] -= 1
        else:
            动.add(i)
    return 动


def 身份键(行, 基准=None):
    """一行的身份证：(号, 壳, 起秒, 止秒)。认不成段行给 None；号可能是空串。

    止写 `??` / 空 → None（那样的行判不了止，只参与「起」那一半）。
    跨零点把止 +86400 折算，跟 验金字塔 折 e_abs 同一个口径（止早于起就是次日），
    于是 `23:20-00:15` 的止是 86400+900，不是 900。
    基准日给了才折日期前缀——同一份轴里带日期的行按绝对日偏移比，不拿同钟点当同一天。
    """
    m = RE_LINE.match(行)
    if not m:
        return None
    s = _sec(m.group("s"))
    e = _sec(m.group("e"))
    if s is None:
        return (m.group("label") or "", m.group("sid"), None, None)
    s_abs = s
    e_abs = e
    if 基准 is not None:
        s_abs = s + 日偏移(m, "s", 基准) * 86400
        if e is not None:
            e_abs = e + 日偏移(m, "e", 基准) * 86400
    if e_abs is not None and e_abs < s_abs:
        e_abs += 86400
    return (m.group("label") or "", m.group("sid"), s_abs, e_abs)


def 查身份(行们, 旧行们=None):
    """四格的身份自洽闸：一天一个号、一段一个号、一段只落一次。

    拒三样（只罚本趟动过的行，拿 Counter 抵旧行；盘上老账不重罚，否则那一天再也写不进去）：
      一、同一天同一个号落在两条段行 —— 跨壳也算重号，号按天唯一；大小写不另算一个号
          （A 与 a 是同一个号，2026-12-03 全审第 43 轴第 3 条）；
      二、同一 (壳, 起秒) 两行、号不同 —— 同一段被发了两个号；
      三、同一 (壳, 起秒, 止秒) 两行同号 —— 同一段重复落。
    不拒：不同壳在同一时段各写一行（双绘范）、号跳号/乱序/不连续、止之间留空档、
    跨零点（止按 +86400 折算后再比）。位置（谁压谁）不归这里，归 验金字塔。
    返回 (许不许写, 行号 1 起, 为什么列表)；许=True 时行号是 None。
    """
    行们 = list(行们)
    动 = _动过的行(行们, 旧行们)
    基准 = _基准日(行们)
    因 = []
    号位 = {}
    起位 = {}
    段位 = {}
    for i, 行 in enumerate(行们):
        m = RE_LINE.match(行)
        if not m:
            continue
        k = 身份键(行, 基准)
        if k is None:
            continue
        号, sid, s, e = k
        号键 = (号 or "").upper()   # 查重和「一段一个号」都按统一大小写比
        if s is None:
            continue
        if 号键:
            if 号键 in 号位:
                j = 号位[号键]
                if i in 动 or j in 动:
                    因.append("第%d行 段号 %s 跟第%d行重号 → 整份不落"
                             "（同一天不许重号，跨壳也算；大小写不另算一个号）"
                             % (i + 1, 号, j + 1))
                    return False, i + 1, 因
            else:
                号位[号键] = i
        if (sid, s) in 起位:
            j, 旧号 = 起位[(sid, s)]
            if (旧号 or "").upper() != 号键 and (i in 动 or j in 动):
                因.append("第%d行 起点 %s 已经给过段号 %s，这一行又用 %s → 整份不落"
                         "（同一段不许两个号）"
                         % (i + 1, m.group("s"), 旧号 or "空", 号 or "空"))
                return False, i + 1, 因
        else:
            起位[(sid, s)] = (i, 号)
        if (sid, s, e) in 段位:
            j = 段位[(sid, s, e)]
            if i in 动 or j in 动:
                因.append("第%d行 跟第%d行壳、起、止全一样 → 整份不落（同一段重复落）"
                         % (i + 1, j + 1))
                return False, i + 1, 因
        else:
            段位[(sid, s, e)] = i
    return True, None, 因
