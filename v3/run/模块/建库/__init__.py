# coding: utf-8
"""建库：把语料和轴正本读成一份 SQLite 索引库（库只当索引，正文还在 origin\\corpus 的 markdown 里）。

2026-11-14 从工地根 ``v3\\db-build.py`` 整份搬进这一间：那份只留一扇薄门
（收参数、调 ``跑``、把退出码带出去），功能全在这儿。搬的时候逻辑一行没改：
收料、挂坐标、建表、写 meta、试查、报数，连打印的字都照原样。

几条口径（原注释一并搬来，别在这儿另写一份）：
  · 库只当索引：每段一条记录，存锚点、文件名、行号，正文留在 markdown 里；
  · 记账字段一起上：events 表带 weight / last_hit_at / hits / pinned / status；
  · 中文分词自己切：SQLite 自带的分词器不认中文，1-gram + 2-gram 切好存进
    FTS5 的 tokens，查询也用同一把刀；
  · 段身份用 uid（标题派生），anchor 只当展示序号（2026-11-02 定）；
  · 轴行从正本 记忆\\轴 单独读，不进 segments（2026-11-08 定）；
  · 默认只读，``--重建`` 才动库；库路径只问 ``路径.py``（``DB_INDEX`` 优先）。

对外只有一个名字：``跑(argv=None) -> int``（回退出码）。
它是命令行程序的身子，该打的照旧打到 stdout/stderr——门（``v3\\db-build.py``）
只负责收参数和带出退出码。import 这一间不跑任何东西、不打印。

库路径这一件：原来问的是工地根上的 ``config``（``config.DB`` / ``config.PROD_DB`` /
``config.AXIS_DIR``）。搬进「模块」以后不能 import 根上的 config（main.py 从 run
起手时它不在 sys.path 上），所以全改问 ``路径.py``：``库当前``／``库记忆``／``轴正本``。
config.DB 那道「指到生产库就拒跑」的闸也照着搬了过来，只是报错从 ConfigError
换成 RuntimeError——闸还在，不能因为换了个问路的就把闸拆了。
"""
import hashlib
import os
import pathlib
import sqlite3
import sys
import tempfile

from 共用.册 import 切词, 归属, 路径, 页, 段表
from 共用.册 import 键 as 键册
from 共用.册 import 空壳册


def _库():
    """这一趟写哪份库：DB_INDEX 优先，否则沙箱那份（跟 config.DB 同一条口径，问路径.py）。"""
    return 路径.库当前()


def _库目录():
    """生产 lab 目录：底下的 data\\、quiz\\ 要建出来（原来问 config.PROD_DB 往上两层）。"""
    return 路径.库记忆().parent.parent


# DECISION: 段身份用 uid，anchor 只当展示序号 | when: 2026-11-02 | cause: 现场逼的
# 病根：anchor 是「全册顺编的第几段」，被门槛滤掉一段只少一行、不重排，
# 所以补回一段（或滤掉一段）会让它后面所有锚点全体后移，文档里手写的引用静默指错。
# 2026-12-01 木木改定（17:05–17:11）：**页是父亲，段的名字 = 页键 + 段起点**，不许再拿
# 正文首行去凑。旧式子（会话号 + 标题哈希）在真语料 20755 段里撞了 190 组、1232 段，
# 撞了还按遍历顺序加 -2 后缀，删一节后面的号全移位。新公式只有一处：段表.段身份。
def 段身份(sid, text):
    """旧式子（uid_v1 专用）：会话号 + 正文首行归一后 sha1 前 8。

    2026-12-01 起正路公式搬到 `段表.段身份`（页键 + 段起点），新写的 uid 不再走这里。
    这个式子留着只为 **uid_v1**：库里已有的 uid 都是它算的，旧引用（anchor / uid / uid_v1）
    三个都认之后才断不了。名字不改，是怕老调用方找不到。
    """
    return 段表.旧身份(sid, text)


def _空壳挡(段):
    """一段 → (被挡的那一条 或 None, 它归到哪一页 或 None)。

    判据只在 空壳册 里，页表只在 册\\页.页归属 里，这里只把两样接起来：
    段头 `2026-11-06 19:17:33` → 页归属(天, 时分, 会话) → 那一页的起点 → 空壳册.blocked(页那天, 起点)。
    认不出日期（老段头只有时分秒）→ day 给空，放行，不猜哪天。
    「没页包住、按最近页起点兜底」的账由调用方收着打。

    2026-11-20：页归属 改读页头（段表.页们），起止/会话/页名都以页头为准，轴不当来源了；
    它现在也回「会话」，下面那道「只挡自己的页」的核验这才真的生效（以前那格恒为空）。
    """
    t = str(段.get("time") or "")
    day = t[:10] if len(t) >= 10 and t[4] == "-" and t[7] == "-" else ""
    if not day:
        return None, None
    归 = 页.页归属(day, t[11:19] if len(t) >= 19 else t[11:], 段.get("sid"))
    if not 归:
        return None, None
    # 2026-11-17 侦察：只挡「自己的页」。来源类/日期类文件过去会被归到别人会话的页上
    # （ac 的 696 段里 311 段落在别人页里），拿那种页来挡这一段就是误挡；判不了就放行。
    if 归.get("会话") and 段.get("sid") and str(归["会话"]) != str(段["sid"]):
        return None, 归
    # 带整段身份（页名 19.17-20.30）问，不只拿起点分钟：同一天同一分钟的另一段
    # 被排除不许连坐这一页（2026-12-03 全审第 57 步）。
    return 空壳册.blocked(归["天"], 归.get("页名") or 归["起点"]), 归


def 收语料():
    """把语料和事表读成待入库的行，顺带记下每段在文件里的起始行。"""
    segs, events = [], []
    for f in sorted(切词.语料目录().glob("*.md")):
        sid, anchor, kind, tm, start = f.stem, None, "", "", 0
        buf = []
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines):
            m = 切词.SEG_RE.match(line)
            if m:
                if anchor:
                    segs.append({"anchor": anchor, "sid": sid, "kind": kind, "time": tm,
                                 "fname": f.name, "line": start, "text": "\n".join(buf).strip()})
                anchor, kind, tm, start, buf = m.group(1), m.group(2), m.group(3), i + 2, []
            elif anchor is not None:
                buf.append(line)
        if anchor:
            segs.append({"anchor": anchor, "sid": sid, "kind": kind, "time": tm,
                         "fname": f.name, "line": start, "text": "\n".join(buf).strip()})
    for d in 切词.parse_topics():
        events.append({"sid": d["sid"], "seq": d["seq"], "title": d["title"],
                       "a": d["a"], "b": d["b"]})
    # 规则20/22（2026-11-14 接回活链；2026-11-14 09:4x 改按页整页挡）：
    # 空壳排除册判成「进主轴=否」的那一页，整页正文段都不进库。
    # 一段属于哪一页只问 册\页.页归属（页表判据只那一处，2026-11-20 起它读的是页头）：
    # 段头时间落进哪一页的起止、
    # 就按那一页自己的起点和日期问 blocked。以前拿段头自己的时分去比页起点，只有
    # 时间正好等于页起点那一分钟的段被挡，一页里其余段全漏进去了。
    _前 = len(segs)
    _留, _挡, _兜底 = [], 0, []
    for s in segs:
        条, 归 = _空壳挡(s)
        if 条:
            _挡 += 1
            continue
        if 归 and 归.get("兜底"):
            _兜底.append(s.get("anchor"))
        _留.append(s)
    segs = _留
    if _挡:
        print("空壳排除：正文段摘掉 %d 段（进主轴=否的页）" % _挡)
    if _兜底:
        print("空壳排除兜底：%d 段落在当天最后一段之后、没有页包住它，"
              "按「当天不晚于它的最近那个页起点」归属（例：%s）" % (len(_兜底), _兜底[0]))
    return segs, events


# 轴行：正本 记忆\轴\<日期>.md 里的一行一段。
# 「哪一行算轴行、这一行的钟点和页号怎么变成键」只在 键 册里定义一次，
# 这里不另写正则——以前这里一份、自查一份，注释还写着「逐字一致」，那是并列排放。


def 收轴行():
    """轴行单独收——轴是事后写的按天摘要，不是当时说的话，不该住进 segments。

    2026-11-08 木木定（WB 方向单第一节）：轴的正本一直是 记忆\\轴\\<日期>.md，
    库里那些行只是重建时顺手生成的索引。所以索引该从正本读，而不是从语料里
    再把混进去的轴页抠出来——那样正本改了库不会跟着改，还得靠人记得重导。
    """
    # 2026-11-08 20:45：轴只读母版那一份（config.AXIS_DIR），不跟 MEM 走沙箱。
    # 沙箱那份是 00:44 的快照，11-08 少了 06:39 那行，一比就少 5 行。
    # 2026-11-14 搬进模块：路径改问 路径.轴正本()（config.AXIS_DIR 的同一处）。
    d = 路径.轴正本()
    out = []
    _挡 = 0
    if not d or not d.is_dir():
        print("⚠️ 找不到轴正本目录：%s（轴索引会是空的）" % d, file=sys.stderr)
        return out
    for f in sorted(d.glob("*.md")):
        day = f.stem
        if not 键册.RE_DAY.match(day):
            continue
        n = 0
        for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            c = 键册.of_line(day, line)      # 认不出的一律给空 span，跟「不是轴行」一回事
            if not c["span"]:
                continue
            # 规则20/22（2026-11-14 接回活链）：空壳排除册判成「进主轴=否」的页，轴行不进库。
            # 只问 空壳册 那一份判据（比「日期 + 起点分钟」，页名 `19.17-20.30` 与 `19:17` 同键）。
            if 空壳册.blocked(day, c["start"]):
                _挡 += 1
                continue
            n += 1
            out.append({"anchor": "%s-%03d" % (day, n), "day": day, "page": c["page"],
                        "start": c["start"], "end": c["end"], "span": c["span"],
                        "sid": day, "n": n, "fname": f.name, "line": i,
                        "text": line.strip(), "page_key": c["page_key"]})
    if _挡:
        print("空壳排除：轴行 %d 条不进库（进主轴=否的页）" % _挡)
    return out


def 挂坐标(segs, ax_rows):
    """给每段正文挂上「它在哪一格」：段头时间落进哪条轴行的时间窗。

    2026-11-08（WB 任务令第 2 项）：正文段本来就有日期（天壳）和段头小时间，
    丢的不是时间，是「我属于哪一格」这根挂钩。挂不上的（轴还没写到的时段）
    留空并报数——不猜，也不许回落成 0:00。

    2026-11-08 19:55 补跨零点（任务令第 5 项）：原先只在天内比时分，23 点以后的
    段一律挂不上，第二天 0 点的段也一律挂不上（实测 740 段里绝大多数是这两拨）。
    改法是把「天 + 时分」拼成一条连续数轴（天序号×1440 + 分钟）：轴行 end 小于
    start 就是跨零点，顺延到次日。这样凌晨那几百段自动归到起点日那一页，键也
    是那一页的键——三样同键，跟原文页目录、接力块对得上。

    2026-12-01 木木要「三种残缺分开报、别混成一个数」，所以每段多记一格
    `_页键源`（"轴"＝轴行时间窗命中，"缝"＝有页无轴退成缝键，"无"＝两样都没有），
    函数也不再只回一个 miss 数，改回一份账：
      · 命中 / 缝 / 无 是**段**的三个数（有页键的段最后是 命中+缝，兜底的是 无）；
      · 轴无键 是**轴行**的数（有轴无页：轴行在、页键认不出）。
    """
    rows = []
    no_key = 0
    for a in ax_rows:
        s = 键册.span_at(a.get("page_key"))   # 键就是坐标，不再从 start/end 另算一遍
        if not s:
            no_key += 1
            continue
        rows.append(s)
    rows.sort()
    if no_key:
        # 静默跳过等于悄悄丢格子（木木不许）：缺页号或起止成不了段，说一声，别闷着。
        # 这是「有轴无页」：轴行在、页键认不出，它盖住的段只能落缝键或兜底。
        print("⚠️ 有轴无页：%d 条轴行没有可用页键（缺页号，或起止成不了段），"
              "它们盖住的段挂不上真页键，只能落缝键或兜底" % no_key, file=sys.stderr)
    miss = 0
    gap = 0
    命中 = 0
    gap锚, 无锚 = [], []
    # 2026-11-11 A2：轴缝里的段也得挂上坐标。
    # 原来挂不上就留空（11-01~11-07 一共 93 段），A2 要的是「每一段正文都挂着」。
    # 不许补写轴行（方向单第五节），所以给一把「缝」键：页仍是他自己那个会话号，
    # 起止取两边相邻轴行的端点（前一条的 end、后一条的 start）——缝是算出来的，不是猜的。
    # 头尾没有邻居时才贴到当天 00:00 / 23:59，那也是当天的边，不是编的钟点。
    ends = sorted({r[1] for r in rows})
    starts = sorted({r[0] for r in rows})

    def _时分(ordmin):
        # ordmin 是「天序号×1440 + 当天分钟」，要先扒回当天的分钟再拆时和分。
        # 02:46 头一版漏了这个取模，拆出「739919:00」这种钟点，键.make 认不出、
        # 缝键一个都没落下——探针里看见的，不是猜的。
        same_day = ordmin % 1440
        return "%02d:%02d" % (same_day // 60, same_day % 60)

    for s in segs:
        tm = str(s.get("time") or "")
        t = 键册.point(tm[:10], tm[11:16])
        hit = ""
        源 = "无"
        if t is not None:
            # 线性扫 140 行 × 6 千段 = 几十万次比较，比二分稳：轴行万一起止
            # 有重叠或短行，二分只认「起点最靠后的那条」，会把能装下它的
            # 前一条跳过去（11-02 那 113 段就是这么丢的）。重叠时取起点最靠后的。
            for a0, a1, k in rows:
                if a0 > t:
                    break
                if t <= a1:
                    hit = k
                    源 = "轴"
        if not hit and t is not None:
            # 找缝：前一条的止点、后一条的起点（都是绝对分钟数）
            day0 = t - t % 1440
            prev = max([e for e in ends if e < t], default=day0)
            nxt = min([st for st in starts if st > t], default=day0 + 1439)
            k = 键册.make(tm[:10], s.get("sid") or "", "%s-%s" % (_时分(prev), _时分(nxt)))
            if k:
                hit = k
                源 = "缝"
        if not hit:
            miss += 1
            无锚.append((s.get("anchor"), s.get("sid")))
        elif 源 == "缝":
            gap += 1
            gap锚.append(s.get("anchor"))
        else:
            # 真命中轴行时间窗的段数：报数只认这个数，不再拿「总段数 - 无页数」倒推
            # （那样会把挂缝键的也混进去，跟四类数不是一个口径）。
            命中 += 1
        s["page_key"] = hit
        s["_页键源"] = 源
    if gap:
        print("有页无轴：挂上缝键 %d 段（轴行没盖住这些时段，页用会话号、起止取两边邻居——"
              "名字里的页是算出来的，不是页名）" % gap)
    return {"命中": 命中, "缝": gap, "无": miss,
            "轴无键": no_key, "缝锚": gap锚, "无锚": 无锚}


def _打包(pool):
    """一段一批行：切词、算 uid、备 FTS。主池和子代理池用同一把刀，口径不许分叉。

    2026-12-01（木木 17:05–17:11 定）：uid 走 `段表.段身份`（页键 + 段起点），
    不再拿正文首行当身份。拿到页键还要过一道自检 `段表.段页装得下`——
    段表自己也会错，页的起止装不下这一段就判定「段表认错了」，退回兜底身份，
    不许照抄越界的页名。旧式子照旧算一份写进 uid_v1（含当年的 -2 后缀），
    旧引用（anchor / uid / uid_v1）才断不了。

    2026-12-02（外审复验高）：同一页里两段起点落在同一秒、正文不同时，基础 uid 会撞。
    撞号组里每一段再挂 `~正文 sha1 前 6 位`（形如 `页键@HH:MM:SS~xxxxxx`），
    只动真撞号的段，没撞的一个字节都不改，也不许按遍历顺序加 `-2`——删同页别的段，
    剩下那段的号必须逐字不变。越界退回兜底的那批，落库 page_key 写空串，
    越界键只留在诊断（_报段身份 的前几条）里，不交给读方。

    回 (行们, FTS 行们, 总词数, 身份账)。身份账给 `_报段身份` 报数用。
    """
    packed, ftss, dl = [], [], 0
    seen_v1 = {}
    账 = {"正路": 0, "命中": 0, "缝": 0, "越界": 0, "无页": 0, "撞": 0,
          "撞未消": 0, "越界们": [], "无页们": []}
    # 第一遍只算基础身份（页键 + 段起点），第二遍才知道谁跟谁撞在同一个名字上。
    # 尾缀只取「这一段自己的正文」，跟遍历顺序无关——删掉同页别的段，剩下那段的号不动。
    基础 = []
    for s in pool:
        pk = str(s.get("page_key") or "").strip()
        基础.append(段表.段身份(pk, s.get("time"))
                    if pk and 段表.段页装得下(pk, s.get("time")) else "")
    组 = {}
    for u in 基础:
        if u:
            组[u] = 组.get(u, 0) + 1
    终号 = {}
    for i, s in enumerate(pool):
        toks = 切词.terms(s["text"])
        dl += len(toks)
        # 旧式子：必须逐字复现旧库的 uid（同册撞号的后缀也照旧加），
        # 否则旧引用改查 uid_v1 一样会断——这是「旧引用不能断」那一半。
        uid_v1 = 段表.旧身份(s["sid"], s["text"])
        seen_v1[uid_v1] = seen_v1.get(uid_v1, 0) + 1
        if seen_v1[uid_v1] > 1:
            uid_v1 = "%s-%d" % (uid_v1, seen_v1[uid_v1])
        pk = str(s.get("page_key") or "").strip()
        源 = s.get("_页键源") or ("轴" if pk else "无")
        uid = 基础[i]
        # 越界的页键只留在下面的诊断里；落库那一列写空串，不许把拒用的键交给读方。
        写页键 = pk if uid else ""
        if uid:
            账["正路"] += 1
            账["缝" if 源 == "缝" else "命中"] += 1
            if 组[uid] > 1:
                # 真撞号才加尾缀：同页同秒的两段不同正文，各拿自己正文的 sha1 前 6 位分开。
                # 没撞的段一个字节都不动；也绝不按遍历顺序加 -2 那种序号。
                uid = "%s~%s" % (uid, hashlib.sha1(s["text"].encode("utf-8")).hexdigest()[:6])
            终号[uid] = 终号.get(uid, 0) + 1
        else:
            if pk:
                # 段表给了名字，但页的起止装不下这一段：认错了，退回兜底并报警。
                账["越界"] += 1
                if len(账["越界们"]) < 5:
                    账["越界们"].append((s.get("anchor"), s.get("sid"), pk, s.get("time") or ""))
            else:
                # 页和轴两样都没有：只能兜底，名字里没有页。
                账["无页"] += 1
                if len(账["无页们"]) < 5:
                    账["无页们"].append((s.get("anchor"), s.get("sid")))
            uid = 段表.兜底身份(s["sid"], s["text"])
        packed.append((s["anchor"], s["sid"], int(s["anchor"].rsplit("-", 1)[-1]), s["kind"], s["time"],
                       s["fname"], s["line"], len(s["text"]), len(toks),
                       " ".join(toks), s["text"], uid, uid_v1, 写页键))
        ftss.append((s["anchor"], " ".join(toks)))
    # 撞号照旧按「同组多出来的段数」记（一组两段算 1），只是现在每一段都带内容尾缀了。
    账["撞"] = sum(n - 1 for n in 组.values() if n > 1)
    # 正文一字不差的同秒两段，内容尾缀也分不开——这是真的没消掉，得如实报，不能装作消了。
    账["撞未消"] = sum(n - 1 for n in 终号.values() if n > 1)
    return packed, ftss, dl, 账


def _报段身份(账, 挂, 总):
    """段身份的报数：三种残缺分开说清、兜底的那批点名（木木 2026-12-01 17:09／17:11）。

    三种残缺（各自一个数，四类相加就是总段数）：
      · 认到页身份 —— 轴行时间窗命中，名字 = 页键 + 段起点；
      · 有页无轴 —— 轴行没盖住，退成缝键（名字里的页是算出来的，不是页名）；
      · 段表认错 —— 有页键，但页的起止装不下这一段自己的时刻；
      · 两样都没有 —— 页和轴都没有，用兜底身份（名字里没有页）。
    另有「有轴无页」单报轴行的数（轴行在、页键认不出），不混进段的四类。
    """
    print("段身份：认到页身份 %d 段；有页无轴、退成缝键 %d 段；段表认错 %d 段；"
          "两样都没有、用兜底 %d 段（合计 %d）"
          % (账["命中"], 账["缝"], 账["越界"], 账["无页"], 总))
    _和 = 账["命中"] + 账["缝"] + 账["越界"] + 账["无页"]
    if _和 != 总:
        print("⚠️ 段身份账对不上：四类合计 %d，段数 %d（报数是分类的，漏了就得查）" % (_和, 总))
    if 挂.get("轴无键"):
        print("⚠️ 有轴无页：%d 条轴行没有可用页键（缺页号，或起止成不了段），"
              "它们盖住的段只能落缝键或兜底" % 挂["轴无键"])
    if 账["缝"]:
        print("⚠️ 有页无轴：%d 段轴行没盖住，退成缝键（页用会话号、起止取两边邻居）" % 账["缝"])
    if 账["越界"]:
        print("⚠️ 段表认错：%d 段的页键起止装不下它自己的时刻，已退回兜底身份（不照抄越界页名）。"
              "前几条：%s"
              % (账["越界"], "、".join("%s(%s，页键 %s，段起 %s)" % x for x in 账["越界们"])))
    if 账["无页"]:
        print("⚠️ 两样都没有：%d 段用兜底身份，**这些段的名字里没有页**。前几条：%s"
              % (账["无页"], "、".join("%s(%s)" % x for x in 账["无页们"])))
    if 账["撞"]:
        print("⚠️ 正路撞号：%d 段（同一页同一秒切出两段？已用正文 sha1 前 6 位做内容尾缀消歧，"
              "名字形如 页键@HH:MM:SS~xxxxxx；没撞的段名字一个字节都没动）" % 账["撞"])
    if 账.get("撞未消"):
        print("⚠️ 撞号没消掉：%d 段的正文也一字不差，内容尾缀分不开（像是同一段被收了两次，查语料）"
              % 账["撞未消"])


def _旧事件记账(旧库):
    """重建前先把旧库 events 的「记账字段」抄下来：{(sid, seq): 五元组}。

    2026-12-01 全审第 10 步第 3 条：重建原来只插 (sid, seq, title, a, b)，weight / last_hit_at /
    hits / pinned / status 全按默认值重来——「这条被点过多少次、置没置顶、是不是停用」一次重建就清零，
    而这段历史没有任何别处存着。现在先把旧库那几列读出来，插的时候按 (sid, seq) 带回去。
    旧库不在、表不在、列不在，一律当「没有记账」处理，不拦重建。
    """
    空 = {}
    try:
        if not 旧库 or not os.path.isfile(str(旧库)):
            return 空
        conn = sqlite3.connect(str(旧库))
        try:
            列们 = {r[1] for r in conn.execute("PRAGMA table_info(events)").fetchall()}
            if not {"sid", "seq"} <= 列们:
                return 空
            要 = [c for c in ("weight", "last_hit_at", "hits", "pinned", "status") if c in 列们]
            if not 要:
                return 空
            问 = "SELECT sid, seq, %s FROM events" % ", ".join(要)
            出 = {}
            for r in conn.execute(问).fetchall():
                值 = {c: r[i + 2] for i, c in enumerate(要)}
                出[(r[0], r[1])] = 值
            return 出
        finally:
            conn.close()
    except sqlite3.Error:
        return 空


def _建库文件(路径, segs, events, ax_rows, 旧记账=None):
    """把一份新库造在 路径（临时文件）里：建表、写正文/轴/事、试查。

    只在临时文件上写；旧库由调用方在成功后换名。异常照抛，连接在 finally 里关，
    免得 Windows 上临时文件被占着删不掉。
    """
    db = sqlite3.connect(str(路径))
    try:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE segments(
            anchor TEXT PRIMARY KEY, sid TEXT, n INTEGER, kind TEXT, time TEXT,
            fname TEXT, line INTEGER, chars INTEGER, dl INTEGER, tokens TEXT, text TEXT,
            uid TEXT, uid_v1 TEXT, page_key TEXT);
        CREATE TABLE events(
            sid TEXT, seq INTEGER, title TEXT, a INTEGER, b INTEGER,
            weight REAL DEFAULT 1.0, last_hit_at TEXT, hits INTEGER DEFAULT 0,
            pinned INTEGER DEFAULT 0, status TEXT DEFAULT 'active',
            PRIMARY KEY(sid, seq));
        CREATE TABLE axis_rows(
            anchor TEXT PRIMARY KEY, day TEXT, page TEXT, start TEXT, end TEXT,
            span TEXT, sid TEXT, n INTEGER, fname TEXT, line INTEGER, text TEXT,
            page_key TEXT);
        CREATE TABLE terms(term TEXT PRIMARY KEY, df INTEGER, idf REAL);
        CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
        CREATE VIRTUAL TABLE seg_fts USING fts5(anchor UNINDEXED, tokens);
        CREATE VIRTUAL TABLE seg_vocab USING fts5vocab(seg_fts, 'row');
    """)
        _挂账 = 挂坐标(segs, ax_rows)
        print("正文段挂坐标：%d 段落进轴的时间窗，%d 段挂不上（轴还没写到那些钟点，或段头本来就没有钟点）"
              % (_挂账["命中"], _挂账["无"]))
        rows, fts, total_dl, _身账 = _打包(segs)
        _报段身份(_身账, _挂账, len(segs))
        db.executemany(
            "INSERT INTO segments(anchor, sid, n, kind, time, fname, line, chars, dl, tokens, text, uid, uid_v1, page_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        # 轴行另立一张表：从正本 记忆\轴\<日期>.md 直接读，不经过语料。
        db.executemany(
            "INSERT INTO axis_rows(anchor, day, page, start, end, span, sid, n, fname, line, text, page_key) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(a["anchor"], a["day"], a["page"], a["start"], a["end"], a["span"], a["sid"],
              a["n"], a["fname"], a["line"], a["text"], a["page_key"]) for a in ax_rows])
        db.execute("INSERT INTO meta(k, v) VALUES ('n_axis_rows', ?)", (str(len(ax_rows)),))
        db.executemany("INSERT INTO seg_fts(anchor, tokens) VALUES (?,?)", fts)
        db.execute("INSERT INTO meta(k, v) VALUES ('avgdl', ?)",
                   (total_dl / max(1, len(segs)),))
        # 覆盖范围（2026-11-04 加）：库必须知道自己从哪天开始有记忆。
        # 来由：目前只入库了约三分之一会话，问更早的事时检索安静地返回空，
        # 使用者分不清「没记过」和「那批会话根本没进来」。这几个键是给检索侧报边界用的。
        _times = sorted(s["time"] for s in segs if s.get("time"))
        _srcs = set(s["fname"] for s in segs if s.get("fname"))
        db.execute("INSERT INTO meta(k, v) VALUES ('built_at', datetime('now','localtime'))")
        db.execute("INSERT INTO meta(k, v) VALUES ('cover_min', ?)", (_times[0] if _times else "",))
        db.execute("INSERT INTO meta(k, v) VALUES ('cover_max', ?)", (_times[-1] if _times else "",))
        db.execute("INSERT INTO meta(k, v) VALUES ('n_segments', ?)", (str(len(segs)),))
        db.execute("INSERT INTO meta(k, v) VALUES ('n_sources', ?)", (str(len(_srcs)),))
        # 切词口径（2026-11-05 加）：库里的 df/idf/tokens 都是「某一把刀」切出来的。刀换了而库不重建，
        # 查询端会拿着新切法的词去旧词表里找，MATCH 命中 0 也不报错，只会安静地什么都搜不到。
        # 所以把刀的名字、词表内容哈希、词表条数写进库，db.search 每次开工对一下，对不上就说清楚。
        db.execute("INSERT INTO meta(k, v) VALUES ('tokenizer', ?)", ("wordlist+jieba",))
        db.execute("INSERT INTO meta(k, v) VALUES ('vocab_hash', ?)", (切词.vocab_version(),))
        db.execute("INSERT INTO meta(k, v) VALUES ('vocab_n', ?)", (str(切词.vocab_n()),))
        # DECISION: 单字开关单独记进 meta | when: 2026-11-05 | cause: 词表哈希管不了它，它一翻切出来的词形整批换样
        # 单字开关单独一栏（2026-11-05 补）：词表哈希管不了它，而它一翻，切出来的词形
        # 整批换样。老库没有这一行 = 不知道，对账时按「不知道」说，不冒充对得上。
        db.execute("INSERT INTO meta(k, v) VALUES ('keep_single', ?)", (str(切词.keep_single()),))
        # 切词实现版本（2026-11-08 加）：词表哈希管不了切法本身。改一次切法 +1，老库没这一行 = 不知道。
        db.execute("INSERT INTO meta(k, v) VALUES ('tokenizer_rev', ?)", (str(切词.TOKENIZER_REV),))
        # n_events 等 events 表插完再写：解析出来的条数里有重复（topics.md 有会话被切两遍），
        # 拿 len(events) 记会虚高（2026-11-04 实测 157 vs 实际 145）。
        # 每个词的 df 和 idf 一次算好存表，查询时只按需取，不用每次扫全库
        db.execute("INSERT INTO terms(term, df, idf) SELECT term, doc, 0 FROM seg_vocab")
        db.execute("UPDATE terms SET idf = ln(1.0 + (? - df + 0.5) / (df + 0.5))", (len(segs),))
        rows, fts = [], []
        seen = set()
        dup = 0
        旧记账 = 旧记账 or {}
        for e in events:
            if (e["sid"], e["seq"]) in seen:  # topics.md 里个别会话被切过两遍，去掉重复
                dup += 1
                continue
            seen.add((e["sid"], e["seq"]))
            老 = 旧记账.get((e["sid"], e["seq"])) or {}
            rows.append((e["sid"], e["seq"], e["title"], e["a"], e["b"],
                         老.get("weight", 1.0), 老.get("last_hit_at"),
                         int(老.get("hits") or 0), int(老.get("pinned") or 0),
                         老.get("status") or "active"))
        db.executemany(
            "INSERT INTO events(sid, seq, title, a, b, weight, last_hit_at, hits, pinned, status) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        db.execute("INSERT INTO meta(k, v) VALUES ('n_events', ?)",
                   (str(db.execute("SELECT COUNT(*) FROM events").fetchone()[0]),))
        db.commit()
        n = db.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
        m = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        # 抽一段验一下能不能按 token 找回去。探针用词表里的真词（旧版拿「钩子 OR 钩」验，
        # 那是「词 + 它的单字」，只有 2-gram 世界才这么验）。
        probe = db.execute(
            "SELECT anchor FROM seg_fts WHERE seg_fts MATCH ? ORDER BY bm25(seg_fts) LIMIT 3",
            ("换壳 OR 悬浮球 OR 错题集",)).fetchall()
        # 关连接之前把 WAL 收干净，临时文件旁边不留 -wal/-shm。
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return n, m, probe
    finally:
        db.close()


def _清临时(临时):
    """失败时把临时库连它的 WAL/SHM 一起清掉；清不掉也不盖住原来的错。"""
    for p in (临时, pathlib.Path(str(临时) + "-wal"), pathlib.Path(str(临时) + "-shm")):
        try:
            p.unlink()
        except Exception:  # noqa: BLE001 —— 清理是收尾，别盖住原来的错
            pass


def _发布(临时, 库):
    """临时库建成了：同目录 os.replace 原子换名，再清掉旧库留下的 WAL/SHM。

    换名之前旧库一个字节都没动；换名之后旧库的 -wal/-shm 立刻清掉，
    留着会被新库当成自己的读。清理失败不改变「已发布」这个事实。
    """
    os.replace(str(临时), str(库))
    for 尾 in ("-wal", "-shm"):
        try:
            (库.parent / (库.name + 尾)).unlink()
        except Exception:  # noqa: BLE001 —— 已经换名成功，清理失败不改「已发布」这个事实
            pass


def 跑(argv=None):
    """建库这一趟：收语料 → 收轴行 → 挂坐标 → 建库 → 报数。回退出码（0）。

    argv 是命令行参数（不含脚本名）；不给就按本进程的 sys.argv（老版就是这么判开关的）。
    ``--看家底`` 只报数、``--重建`` 才动库，两个都没有就只读——跟搬进模块之前一字不差。
    """
    参数 = list(sys.argv if argv is None else argv)
    库 = _库()
    # 2026-11-14 搬件：这道闸原来在 config.py 里（DB_INDEX 指到生产库就 import 即抛）。
    # 现在库路径改问 路径.py，闸也跟过来——宁可当场拒，不许静默把生产库 unlink 了。
    if 库.resolve() == 路径.库记忆().resolve():
        raise RuntimeError(
            "拒跑：这个入口会写生产库 %s。\n"
            "  工地（v3）的库在 %s。\n"
            "  动生产库是母版动作，要木木签字；工地的活请在沙箱里跑。"
            % (路径.库记忆(), 路径.库v3()))

    segs, events = 收语料()
    # 群聊默认拒收（2026-11-04）：入库端就拦，别等到检索才发现别人的话混在里面。
    # 出口还有一道（hybrid.search），两道都拦是故意的——一道管新接入，一道管旧库。
    try:
        from 共用.册 import 来源
        _n0 = len(segs)
        _来源话 = []
        segs = 来源.sweep(segs, 告警=_来源话)
        for _话 in _来源话:
            print("来源：%s" % _话)
        if len(segs) != _n0:
            print("群聊拒收：入库 %d 段，拿掉 %d 段" % (len(segs), _n0 - len(segs)))
    except Exception as e:
        # 2026-12-01 全审第 10 步第 2 条：这道闸管的是「群聊、别人的话不许进主池」，跳过它
        # 等于整批放进去了。原来只打一行 stderr 就继续建库，那一次库已经脏了却没人知道。
        # 现在默认拒建；真要硬来必须明说 --跳过来源过滤（路留着，但不许默认走）。
        if "--跳过来源过滤" in 参数:
            print("来源过滤跳过（%s: %s）—— 是你明说要跳的；照建，但这份库的群聊闸等于没有"
                  % (type(e).__name__, e), file=sys.stderr)
        else:
            print("拒建：来源过滤起不来（%s: %s）。\n"
                  "  这道闸拦的是群聊/别人的话混进主索引，跳过它整库都可能脏。\n"
                  "  确实要建就显式加 --跳过来源过滤。" % (type(e).__name__, e), file=sys.stderr)
            return 1
    # 第一层（extract-origin）已经分叉，主语料里不该有子代理。这里只做兜底：
    # 宁可少收，不许混进主池——漏了会报数，不会静悄悄进库。
    _bad = set(s["anchor"] for s in segs
               if s["kind"] == "子代理" or 归属.is_subagent(s["text"]))
    if _bad:
        segs = [s for s in segs if s["anchor"] not in _bad]
        print("⚠️ 主语料里还有子代理 %d 段，已拦下（查 extract-origin 为什么没分叉）" % len(_bad))
    # 轴行不进正文池（2026-11-08）：轴是事后写的按天摘要，不是原话。以前混在语料里、
    # 住进 segments，检索时靠七八处 kind≠'轴' 一分一分筛——出口堵住了，病根没除。
    # 现在它单独进 axis_rows（从正本读），这里只把语料里混着的旧轴页摘掉。
    _ax_in = [s for s in segs if s["kind"] == "轴"]
    if _ax_in:
        segs = [s for s in segs if s["kind"] != "轴"]
        print("轴行 %d 条从正文池摘出（改由正本 记忆\\轴 单独进 axis_rows）" % len(_ax_in))
    print("语料 %d 段、事 %d 条" % (len(segs), len(events)))
    if "--看家底" in 参数:
        chars = sum(len(s["text"]) for s in segs)
        print("正文合计 %d 字，库路径 %s" % (chars, 库))
        return 0

    # 2026-11-08 收口：默认只读。--help、无参数、拼错的参数都不许删库。
    # 23:39 事故就是「--help 也走到 unlink()」；当时只改了 config 的默认值，
    # 出事那一行自己没闸。现在闸就落在 unlink() 前面，谁想删库都得明说。
    if "--重建" not in 参数:
        print("db-build.py 默认只读，没动库：%s" % 库)
        print("要全量重建请显式加 --重建（旧库由 rebuild-index.py 先备份再换名）。")
        print("只报数用 --看家底。")
        return 0

    库.parent.mkdir(parents=True, exist_ok=True)
    for p in (_库目录() / "data", _库目录() / "quiz"):
        p.mkdir(parents=True, exist_ok=True)

    # 轴行先读出来：读轴失败就当场退，旧索引一个字节都不动。
    # （原来先 unlink 旧库、再读轴，读轴一炸就只剩一个空表壳，旧索引再也回不来。）
    try:
        ax_rows = 收轴行()
    except Exception as e:  # noqa: BLE001 —— 读轴失败要回一句人话，别把旧库带走
        print("重建失败：读轴正本出错了（%s: %s）。旧索引没动：%s"
              % (type(e).__name__, e, 库), file=sys.stderr)
        print("修好轴正本后重跑同一条命令即可（旧库还在原处）。", file=sys.stderr)
        return 1

    # 新库先建在旧库旁边的临时文件里；建完、试查通过，才同目录换名盖上去。
    # 换名之前旧库一个字节都不动：中途失败就把临时文件清掉，旧索引照旧能用。
    fd, 临时路 = tempfile.mkstemp(prefix=库.name + ".build-", suffix=".tmp",
                                  dir=str(库.parent))
    os.close(fd)
    临时 = pathlib.Path(临时路)
    try:
        n, m, probe = _建库文件(临时, segs, events, ax_rows, 旧记账=_旧事件记账(库))
        _发布(临时, 库)
    except Exception as e:  # noqa: BLE001 —— 失败要能重跑，旧索引必须完好
        _清临时(临时)
        print("重建失败：%s: %s" % (type(e).__name__, e), file=sys.stderr)
        print("旧索引没动：%s；临时库已清理，修好后重跑同一条命令即可。" % (库,),
              file=sys.stderr)
        return 1
    size = 库.stat().st_size / 1024 / 1024
    print("入库：段 %d、事 %d、库 %.1f MB。试查『钩子』前三条：%s"
          % (n, m, size, ", ".join(r[0] for r in probe)))
    return 0
