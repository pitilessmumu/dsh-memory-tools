# -*- coding: utf-8 -*-
# DECISION: 切段、切词、打分单独一层，不跟召回流程捆一起 | when: 2026-11-04 | cause: 结构理出来的
"""语料解析与字面打分：把 origin 下的东西认成「段」和「事」，再给它们算分。

这一层只管三件事——认出段头、把话切成词、算 BM25 口径的分。它不关心「召回怎么走」：
先给事还是先给段、要不要回钻、空档怎么解释，都是 recall.py 的事。

为什么要单独一层（2026-11-04 改的）：这些函数原来住在 recall.py 里，名字叫「召回」，
实际干的是切段和打分，db、db_build、hybrid、inject、quiz、vec、vec_eval、vec_rank
八个模块都伸手进来拿工具。名字和内容对不上，读的人以为在调召回流程，其实是在借扳手。

数据来源（路径问 共用\册\路径.py，不再问外面那份 config）：
  topics.md          三层里的「事」（每条一个锚点范围）
  corpus\\<sid>.md    三层里的「段」（段头 ## [锚点] 类型 时间）

段头格式：## [锚点] 类型 YYYY-MM-DD HH:MM:SS
日期 2026-11-02 才补上，旧的只有时分秒——两种都认，不认旧的会把整段并进上一段。
"""
import hashlib
import math
import re
import sys
from collections import Counter

from . import 回话, 路径  # 罐子里的路径只问这一册；外面那份 config 不再认识我
from . import 切句  # 小句切分 / 四槽 / 时间锚（2026-11-04 新开的一层，只产元数据；原 切句.py）
from . import 时间词  # 时间那张表只认册里这一份（词分三档要用它判「时间词」）

_输出已配 = False


def _配好输出():
    """第一次真正用到这一册时才配 stdout；import 那一刻不干活（册的规矩，2026-11-13）。

    原来这段躺在模块顶，import 一下就有副作用。现在挪进函数、只做一次，
    失败照旧静默——跟搬之前同一个口径，既不删也不放宽。
    """
    global _输出已配
    if _输出已配:
        return
    _输出已配 = True
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

def _话题路径():
    """事表在哪儿：第一次真正用到时才问路径，import 那一刻不干活（2026-11-13）。"""
    return 路径.话题()


def 语料目录():
    """语料目录：同上（db-build 这类活口也问这里，别自己拼路径）。"""
    return 路径.语料()

# STOP / FILLER 两张字表已撤（2026-11-05）。它们只服务「1-gram 单字」那条路：单字是硬切的产物，
# 才需要用「这个字是不是停用字」「这两个字是不是都落在填充表里」来救。换成真词之后，
# 「今天」「时候」是被当成一个词吐出来的，收不收该由 df/idf 说话，不该再由手挑的字表拦一道。
# 硬要留着，它会跟词表打架：词表里的词被字表判成碎片，闸门两边各说一套。

# 段头 ## [锚点] 类型 YYYY-MM-DD HH:MM:SS。日期 2026-11-02 才补上，旧的只有时分秒——
# 两种都认：不认旧的，那一段会被并进上一段的正文里，比时间缺日期更糟。
SEG_RE = re.compile(r"^##\s*\[([^\]]+)\]\s*(\S+)\s*((?:\d{4}-\d{2}-\d{2} )?\d{2}:\d{2}:\d{2})\s*$")
SESS_RE = re.compile(r"^会话\s+([0-9a-f]{6,})")
RANGE_RE = re.compile(r"([0-9a-f]{6,})(?![0-9a-f])-(\d{1,6})(?!\d)-([0-9a-f]{6,})(?![0-9a-f])-(\d{1,6})(?!\d)")
# 2026-11-29 23:31 外审点出：两头都缺右边界，超范围的数字（7 位以上）会被当成合法前缀吃进去。
# 段号上限按实数定在 6 位（aef2fa70 那壳现在 16,567 段，5 位），超了就不认——认错比不认糟。
ITEM_RE = re.compile(r"^\s*(\d+)\.\s*(.+?)\s*[｜|]\s*(.+?)\s*$")
# 段号不再只有两三位：aef2fa70 这类主壳已有 1.6 万段（语料段头是 %03d，四位数直接写四位）。
# 原 `\d{2,3}` 会把 `sid-166-sid-16567` 截成 166-165，事表尾部永远接不上去（2026-11-29 实测）。


def is_word(ch):
    return ch.isdigit() or ("a" <= ch.lower() <= "z") or ("\u4e00" <= ch <= "\u9fff")


# DECISION: 带符号的 ASCII 命令名整串留，不拿标点当词界 | when: 2026-11-07 | cause: 封一层时实测 C++ 全丢、2-gram 只剩 gram
# 11-05 换刀审计（tmp\三层-可留不可留-20261105.md C 类）白纸黑字要求「英文/数字/路径/命令名
# 整串保留」，但 terms() 只认字母数字汉字，`+ - . _ / \ : #` 全被当分隔符：
#   'C++' -> []（c 是单字，KEEP_SINGLE=False 时丢）；'2-gram' -> ['gram']；'C:\Users\a.md' -> ['users','md']。
# 查 "C++" 命中 0 还不报错，只是安静地什么都搜不到——检索失明比多收一个噪音词坏。
# 规矩：符号只在「左边已经攒着纯 ASCII 标识符」时并入，中文边界一概不吞；
#       `+ #` 允许连续（C++ / C#），其余符号要求右边还接着 ASCII 字符，
#       免得英文句子末尾的句点被焊进词里（hello. 仍应是 hello）。
IDENT_INNER = set("+-._/\\:#")


# DECISION: 切词正门换成「词表最长匹配 + 分词器兜底」 | when: 2026-11-05 | cause: 2-gram 把词切碎、碎片把 idf 抬反
# 来由（数与出处见 记忆\错题集.md 与 tmp\三层-可留不可留-20261105.md）：
#   · 两字硬切把自家 283 个词切碎 90.8%；切出的单字 98.6% 是 df≥30 的无指向字；
#   · 碎片 idf 反而比真词高（「结构」3.17 过不了给两字碎片定的 3.6 那道闸），
#     于是闸门是靠碎片撑着的——换成真词，整句闭嘴。
# 切法：先拿 146 条自家词表做最长匹配（jieba 切不开「错题集」「悬浮球」「换说法」这类三字以上专名，
# 切出来是「错题/集」），词表没盖到的连续片段才交给 jieba（HMM=False，不让它自己造词）。
# 实测（tmp\terms-proto\对比报告.md）：token 总量降到 15%、单字占比 48.6%→0%、词表切碎 0 条。
# 词表的位置不在这儿算（2026-11-13 尺三）：问 路径.词表()，名字只留在登记表里。
KEEP_SINGLE = False   # 单字默认不收；留开关是为了量「收单字」到底帮不帮得上召回。
# 切词实现版本：改 terms() 的切法、符号处理、边界实现就 +1。
# 只锁实现，不锁词表内容（那是 vocab_hash）；两栏分开记，是 11-05 换刀的教训。
TOKENIZER_REV = 3
_TRIE = None
_TRIE代 = None   # 建 _TRIE 时词表的代际戳（_词表代()），一变就重建


def 词表路径():
    """词表在哪儿：问登记表（册\词表.txt）。别人要比词表新旧就问这里，别自己拼路径。"""
    return 路径.词表()


def vocab_version():
    """词表内容哈希前 8 位。**只反映词表本身**，不含单字开关。

    2026-11-05 的教训：一开始把 KEEP_SINGLE 揉进这个哈希，结果存量库一齐被判过期
    （同一张词表、同一个开关，版本却变了）——那是拿一句假话去治另一句假话。
    现在账分三栏：vocab_hash 看词表，keep_single 看开关，tokenizer_rev 看实现版本；建库三栏都写，对账三栏都比，
    缺一栏才说「不知道」。
    """
    try:
        return hashlib.sha1(词表路径().read_bytes()).hexdigest()[:8]
    except OSError:
        return "none"


def _词表代():
    """词表现在这一代的印记：(路径, mtime_ns, 字节数)；读不到给 None。

    2026-12-01 全审第34步：_TRIE / _WORDSET 原来懒加载一次就永久缓存，词表换了进程里
    还拿旧词切，直到重启。这里给一份便宜的代际戳：每次重建前对一下，变了就重建。
    不用 vocab_version() 的内容哈希，是因为 wordset() 每个 token 都要问一次，每次读整份
    词表再算 sha1 太贵；内容哈希仍归 vocab_version()，在建库/对账那条路上算。
    """
    try:
        p = 词表路径()
        st = p.stat()
    except OSError:
        return None
    return (str(p), st.st_mtime_ns, st.st_size)


def keep_single():
    """单字收不收（1/0）。建库写进 meta，查询端对一下。"""
    return 1 if KEEP_SINGLE else 0


def vocab_n():
    """词表条数（建库记进 meta 用）。读不到就是 0，不抛。"""
    try:
        return sum(1 for ln in 词表路径().read_text(encoding="utf-8").splitlines() if ln.strip())
    except OSError:
        return 0


def _trie():
    """词表 → 前缀树（小写）。读不到词表就退回纯分词，并**叫一声**，不静默降级。

    2026-12-01 全审第34步：原来 _TRIE 一旦建好就再也不看词表；词表改了、删了、换了，
    这个进程里仍拿旧树切。现在每次先对一下词表代际，变了就重建（读不到也按空表重建，
    免得把「词表刚被挪走」一直瞒着）。
    """
    global _TRIE, _TRIE代
    今代 = _词表代()
    if _TRIE is not None and _TRIE代 == 今代:
        return _TRIE
    root, n = {}, 0
    warn = []
    try:
        for ln in 词表路径().read_text(encoding="utf-8").splitlines():
            w = ln.strip().lower()
            if not w:
                continue
            node = root
            for ch in w:
                node = node.setdefault(ch, {})
            node[""] = True
            n += 1
    except OSError as e:
        warn.append("词表读不到（%s：%s），这一轮退回纯分词——切出来的词形会和库里的对不上"
                    % (词表路径(), e))
    if not n:
        warn.append("词表是空的（%s）：专名会被分词器切碎（错题集→错题/集），此时检索结果不能当真"
                    % 词表路径())
    _TRIE = 回话.字典(root, warn=warn)
    _TRIE代 = 今代
    return _TRIE


def _jieba():
    """分词器懒加载：只在词表盖不到的片段上用。没有它就直接报错，不许静默退化成 2-gram。"""
    try:
        import jieba
    except ImportError:
        raise RuntimeError("缺依赖 jieba：切词层要用它兜词表没盖到的片段（pip install jieba）")
    try:
        jieba.setLogLevel(20)
    except Exception:
        pass
    return jieba


def _longest_match(run, i, trie):
    """run 从 i 起、词表里最长的那个词有多少字；没有就 0。"""
    node, best, j, n = trie, 0, i, len(run)
    while j < n:
        node = node.get(run[j])
        if node is None:
            break
        j += 1
        if "" in node:
            best = j - i
    return best


def _keep_ident(s):
    """英文/数字/命令名整串保留（2～24 字，首字符不是中文）。

    下界 2026-11-05 从 3 放宽到 2：原来 3 字起是为了让「多帧」「3b」这类两字碎片靠 2-gram 顶上，
    现在没有 2-gram 了，`ai`、`db`、`qa` 这种两字母词（聊天里天天出现）会整条消失——切词层
    静默失明比多收两个噪音词坏得多。
    """
    return 2 <= len(s) <= 24 and not ("\u4e00" <= s[0] <= "\u9fff")


def _cut_residue(s, out):
    """词表没盖到的连续片段：纯标识符整串留，否则交给分词器。"""
    if not s:
        return
    if not any("\u4e00" <= ch <= "\u9fff" for ch in s):
        if _keep_ident(s):
            out.append(s)
        return
    for tok in _jieba().cut(s, HMM=False):
        tok = tok.strip().lower()
        if not tok:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in tok):
            if len(tok) == 1:
                if KEEP_SINGLE:
                    out.append(tok)
            else:
                out.append(tok)
        elif _keep_ident(tok):
            out.append(tok)


def _cut_run(run, out, trie):
    """一段连续的词字符：词表最长匹配优先，剩下的碎片交给分词器。"""
    if not any("\u4e00" <= ch <= "\u9fff" for ch in run):
        if _keep_ident(run):
            out.append(run)
        return
    i, n, pend = 0, len(run), []
    while i < n:
        ln = _longest_match(run, i, trie)
        if ln:
            _cut_residue("".join(pend), out)
            pend = []
            out.append(run[i:i + ln])
            i += ln
        else:
            pend.append(run[i])
            i += 1
    _cut_residue("".join(pend), out)


def terms(text, 告警=None):
    """正文 → 词列表（全项目唯一切词出口）。段头别传进来：说话人和时间不是正文。

    2026-11-07 补：带符号的 ASCII 命令名（C++ / 2-gram / C:\\Users\\a.md）整串留，
    判据见上面 IDENT_INNER 的 DECISION。中文分词、词表最长匹配一律不变。
    时间词（「11月6号」）不进 token 是**有意的**：时间由 切句.time_anchor 和
    route 的时间解析管，不靠字面索引，别拿它当漏切来修。

    告警 给了就把词表读不到/词表为空这类诊断也记进去（同一趟里同一句不重复追加）；
    返回值上的 .warn 照旧挂着，调用方用 set() 吃掉返回值时还能从这份表里拿到。
    """
    _配好输出()
    out, cur, trie = [], [], _trie()
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if is_word(ch):
            cur.append(ch.lower())
            i += 1
            continue
        if (ch in IDENT_INNER and cur
                and all(c.isascii() and (c.isalnum() or c in IDENT_INNER) for c in cur)):
            nxt = text[i + 1] if i + 1 < n else ""
            if ch in "+#" or (nxt and nxt.isascii()
                              and (nxt.isalnum() or nxt in IDENT_INNER)):
                cur.append(ch)   # 夹在标识符中间，不是词界
                i += 1
                continue
        if cur:
            _cut_run("".join(cur), out, trie)
            cur = []
        i += 1
    if cur:
        _cut_run("".join(cur), out, trie)
    词 = 回话.表(out, warn=getattr(trie, "warn", None) or [])
    for _话 in 词.warn:
        if 告警 is not None and _话 not in 告警:
            告警.append(_话)          # 同一趟里同一句只加一次（query_plan 会连调三次 terms）
    return 词


# 一问一答并段：已撤（2026-11-05）。原来这里是 MERGE_QA 开关，默认关、留着当对照组。
# 撤掉而不是继续关着，理由是它不只是「掉分」，是**造出假段**：并完只剩「木木」一个说话人、
# 只剩问句那一刻的时间，字数从 162+1377 变成一段 1540（实物见 记忆\现场.md 11-05 01:2x）。
# 拿原话查时 42 条命中里 36 条是自匹配——问句就躺在被命中的那一段里，等于自己找自己。
# 量过的数留在这里备查：段数 1655→1522、换说法 命中8/答偏5/闭嘴7 → 命中7/答偏7/闭嘴6。
# 替代方案在取回层：db.with_neighbors（命中第 N 段就把 N±2 一起带上；2026-11-30 从 ±1 改成 ±2）。


def parse_segments():
    """认段：读 corpus\\*.md 的段头，切小句、打标签。

    2026-11-04 改的（原来是「一条消息一段」）。两件事一起做，都在这一层：
      一、小句：按 切句.cut 的四条判据（句末标点硬断 / 呼语软断 / 时间锚看句首 /
          疑问词原位）把每段切成小句，只做段内结构，不改原文一个字。
      二、标签：source（kind + 手打/dictation）、time_anchor（认不出就空，不猜）、
          phon（占位，空）、clauses（每小句的四槽：意图/时间/实体或动作/语气与连接）。

    原先还有第三步「并段」（木木问、二夏紧接回答就焊成一段），2026-11-05 撤了——理由见上面。

    签名没变，调用方一行都不用改。
    """
    _配好输出()
    CORPUS = 语料目录()
    segs = SegMap()
    告警 = []          # 小句标注层的告警（词表没找到之类），整段读完一并带回去
    if not CORPUS.is_dir():
        raise FileNotFoundError("缺语料目录：" + str(CORPUS))
    for f in sorted(CORPUS.glob("*.md")):
        sid = f.stem
        raw = []
        anchor, kind, tm, buf = None, "", "", []
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            m = SEG_RE.match(line)
            if m:
                if anchor:
                    raw.append(_mk_seg(sid, anchor, kind, tm, "\n".join(buf).strip(), 告警=告警))
                anchor, kind, tm, buf = m.group(1), m.group(2), m.group(3), []
            elif anchor is not None:
                buf.append(line)
        if anchor:
            raw.append(_mk_seg(sid, anchor, kind, tm, "\n".join(buf).strip(), 告警=告警))
        for s in raw:
            # 2026-12-01 全审第34步：同一个锚点在语料里出现两次时，原来后一条把前一条
            # 悄悄顶掉——段表少一段，也没人知道。锚点是别处共用的键，不能在段表这一层
            # 改名，所以仍按后件覆盖（口径不变），但把这件事记进 .warn 让它露出来。
            if s["anchor"] in segs:
                告警.append("重复锚点 %s（%s）：后一条覆盖前一条，语料里有两个同名段头"
                            % (s["anchor"], sid))
            segs[s["anchor"]] = s
    segs.warn = list(告警)
    return segs


class SegMap(dict):
    """段表：键是段的锚点。

    这里原先有一层「别名」（被并掉的答句锚点指回并后的那一段）。并段 2026-11-05 撤了，
    别名就没有来源了，留着只会让人以为还有并段这回事，所以一起去掉。

    多带一份 .warn：小句标注（切句.annotate）的告警不能在这一层被吞掉。
    """

    def __init__(self, *a, warn=None, **kw):
        super().__init__(*a, **kw)
        self.warn = list(warn or [])


def _mk_seg(sid, anchor, kind, tm, text, 告警=None):
    """一段原文 → 一条带元数据的段。原文一个字不动（text 就是原文拼接）。"""
    meta = 切句.annotate(text, tm)
    if 告警 is not None:
        告警.extend(getattr(meta, "warn", None) or [])   # 标注层的诊断往上传，别到这儿就断
    return {"sid": sid, "anchor": anchor, "kind": kind, "time": tm, "text": text,
            "source": {"kind": kind, "mode": meta["mode"]},
            "time_anchor": meta["time_anchor"],
            "phon": meta["phon"],
            "clauses": meta["clauses"]}


def parse_topics():
    docs, sid = [], ""
    TOPICS = _话题路径()
    if not TOPICS.is_file():
        raise FileNotFoundError("缺事表：" + str(TOPICS))
    for line in TOPICS.read_text(encoding="utf-8", errors="replace").splitlines():
        m = SESS_RE.match(line.strip())
        if m:
            sid = m.group(1)
            continue
        m = ITEM_RE.match(line)
        if not m:
            continue
        r = RANGE_RE.search(m.group(3))
        if r:
            # 2026-12-01 全审第34步：范围两端各带一个会话号，原来只拿左端当 sid，
            # 右端那个号一个字不核——跨会话的「甲-1-乙-9」会被记成甲会话里的一段假范围。
            # 现在两端不是同一个壳就整条不收：事表是派生物，宁可少一条也不造一条错的。
            if r.group(1) != r.group(3):
                continue
            docs.append({"sid": r.group(1), "seq": int(m.group(1)),
                         "title": m.group(2).strip(),
                         "a": int(r.group(2)), "b": int(r.group(4))})
    return docs


def aid(sid, n):
    return "%s-%03d" % (sid, n)


def tvec(toks):
    return {t: 1.0 + math.log(c) for t, c in Counter(toks).items()}


K1, B = 1.2, 0.75

# 换个说法就不认得了，是人也不会这样。只放真正会混的几组，别贪多——加宽了会把不相干的段一起捞上来。
ALIAS = [
    ["多帧", "zstd", "解压", "会话原文", "jsonl"],
    ["钩子", "hook", "hookd", "低完整性", "UIPI"],
    ["硬链接", "mklink", "junction", "同步"],
    ["停摆", "卡住", "不动了", "不投了", "断了"],
    ["闪黑窗", "黑窗口", "黑窗", "闪一下"],
    ["报错", "错误", "stderr", "报错原文"],
]

# —— 下面四个数都是 2026-11-05 按「词级」新分布重定的（量法见 tmp\dist.py / dist2.py）——
# 词表 12175 个词、1663 段。idf 分位：P1=2.53、P2=2.96、P5=3.62、P50=6.50、P90=7.01。
# df 分位：P90=1.3%、P95=2.6%、P99=7.9%，最大值 33.6%（一个）——词级 df 比碎片低一个数量级。
DEAD_DF = 0.25   # df > 25% 段的词先摘掉。旧 0.3 在新词表下只卡 4 个词（0.03%），等于没开闸；
                 # 0.25 卡 9 个（0.07%）：一个/不是/现在/自己/没有/就是/11/md 这类纯功能词与
                 # 文件名碎片。为什么不更低：0.20 会把「记忆/文件/什么」也摘掉（df 382/415/396），
                 # 而「记忆」是 q07/q08 字面候选的载体词——实测 gold 讲得清 5/11 掉到 3/11；
                 # 功能词（怎么/时候/什么）现在由 query_plan 的功能字过滤管，不用 df 线代劳。
RARE_IDF = 3.0   # 「够具体」的唯一一条 idf 线。旧世界按单字/两字碎片分了两档（3.0/3.6），
                 # 词级没有单字碎片了，收成一条。3.0 落在全词表 P2（卡掉 258 词、2.1%），
                 # 旧 3.6 落在 P5（卡 5%）；被 3.6 误杀的正是核心内容词：结构 3.13、钩子 3.09、
                 # 事件 3.08、任务清单 3.08、功能 3.02——在领域语料里它们本来就常见，不是碎片。
SEEN_MIN = 0.5   # 认识率闸：整句 idf 质量里至少一半得是记忆认识的词。
                 # 旧 0.4 是按碎片质量定的（碎片 df 高、分母被撑大，四成已算多）。
                 # 词级下一个语料里没有的内容词直接拿满 idf（8.11，P97 以上），
                 # 「一个不认识 + 一个认识」的上限只有 0.41；0.5 卡在 [0.41, 0.658] 这道缝里，
                 # 0.658 是 14 条计分题里认识率最低的一条（q02）。
HIT_FLOOR = 0.30  # bm25 命中线，recall 与 db 共用这一个数（两条路必须同一台秤）。
                  # 复核：重定后真实题的最高分最低 0.486（桌面上偶尔闪一下黑窗口），
                  # 0.3 仍落在「0 分／碎命中」与「真命中」之间的空档里，不动。

# —— 问句侧的功能字过滤（2026-11-05 恢复，只作用于问题，不碰入库 token）——
# 22cfac4 撤 STOP/FILLER 时写的理由是「收不收该由 df/idf 说话」。这条在「今天天气怎么样」
# 上被证伪：新词表把它切成「今天天气 / 怎么样」，前者 df=5、idf 5.71，后者 df=16、idf 4.61——
# 在 1663 段里确实稀，可一个字都不指向记忆，只是语料里恰好有一句 ASR 测试「今天天气不错」。
# 旧世界靠 FILLER 把「今天/天气/怎么/样」这类两字碎片扔掉；换刀后这条防线跟着 2-gram 一起没了，
# 安静题于是出声（0.79）。这里把同一张字表恢复成**问句侧**判据：整词都由功能字组成的，
# 不当检索词；词表里的项目术语豁免（人工认定的内容词）。它只在 query_plan 里生效，
# 索引里的 token 一个不改，所以不用重建库。
FUNC_CHARS = set("今天明昨现最刚气怎什时感知觉么样候该应当知")


_WORDSET = None
_WORDSET代 = None


def wordset():
    """词表集合（小写），按词表代际懒加载。读不到就是空集，功能字过滤会失效但不崩。

    2026-12-01 全审第34步：原来只懒加载一次，词表加减词以后这个进程里永远用旧的集合，
    功能字过滤（is_func_word）跟着失真。现在每次对一下代际戳，变了就重读。
    """
    global _WORDSET, _WORDSET代
    今代 = _词表代()
    if _WORDSET is not None and _WORDSET代 == 今代:
        return _WORDSET
    try:
        _WORDSET = {ln.strip().lower() for ln in 词表路径().read_text(encoding="utf-8").splitlines()
                    if ln.strip()}
    except OSError:
        _WORDSET = set()
    _WORDSET代 = 今代
    return _WORDSET


def is_func_word(t):
    """整词都由功能字组成（今天/天气/怎么样/时候/什么）→ 不指向记忆，不当检索词。"""
    return len(t) >= 2 and t not in wordset() and all(ch in FUNC_CHARS for ch in t)


# ── 词分三档（木木 2026-11-30 定）：事件词 > 时间词 > 语气词 ─────────────────
# 只给「拆词＋全量比拼」这一层用（存储.search 打分、找相关 的字面兜底闸）。
# 时间轴、抽屉、原文页三层一个字都不读这里（2026-11-30 木木划的范围）。
# 词表不另立：时间词问 时间词 册，呼语/意图/四槽问 切句 现成那几张表，
# 下面这一个小集合只补「四槽表没盖到的口语虚词」该落哪一档，不参与切词。
档_事件 = "事件词"
档_时间 = "时间词"
档_语气 = "语气词"

_语气补充 = frozenset((
    "这个", "那个", "这些", "那些", "这样", "那样", "这边", "那边", "这里", "那里",
    "哪个", "哪些", "哪儿", "哪里", "多少", "几个", "就是", "不是", "没有", "然后",
    "所以", "但是", "因为", "如果", "那么", "其实", "真的", "反正", "大概", "好像",
    "感觉", "觉得", "一下", "一点", "怎么样", "什么", "怎么", "为什么",
))


def _是时间词(t):
    """token 级判时间词：先问 时间词 册，再看切句补的那十来个口语时间词。

    "11"、"4" 这种从「11月4号」切剩的纯数字也算时间词：月/号在切词里是词界，
    剩下的数字不是事件词，别让它顶到事件档去（2026-11-30 实测 terms("11月4号…")
    只吐出 "11"）。
    """
    if t.isdigit() and len(t) <= 2:
        return True
    try:
        if 时间词.parse_time(t)[0] or 时间词.parse_hours(t) or 时间词.反查窗(t)[0]:
            return True
    except Exception:
        pass
    return t in 时间词.合成词 or t in 切句.TIME_EXTRA


def 词档(t):
    """一个 token 落哪一档：事件词 / 时间词 / 语气词。

    判据借现成的表，不另造词表：
      时间词 —— 时间词 册（日期/时段/未来词/合成词）+ 切句.TIME_EXTRA；
      语气词 —— 切句 的四槽表（意图/语气与连接）、呼语表 CALLS、疑问/意图词形，
                再加 _语气补充 里那些四槽没盖到的口语虚词；
      事件词 —— 剩下的实词（含语料里没见过的新词：它就是「具体东西」）。
    """
    t = str(t or "").strip().lower()
    if not t:
        return 档_语气
    if _是时间词(t):
        return 档_时间
    try:
        _槽 = 切句.vocab().get(t)
    except Exception:
        _槽 = None
    if _槽 == "时间":
        return 档_时间
    if _槽 in ("意图", "语气与连接"):
        return 档_语气
    if _槽 == "实体或动作":
        return 档_事件
    if t in 切句.CALLS or t in _语气补充:
        return 档_语气
    if is_func_word(t) or 切句.RE_INTENT.match(t):
        return 档_语气
    return 档_事件


# 档权：事件词压时间词一头；语气词基本不出力，但留着当分母的一点点底噪。
# 只在 存储.search 打分前乘一次，别在 时间片/抽屉/原文页 里用。
档权 = {档_事件: 1.0, 档_时间: 0.5, 档_语气: 0.1}


def 按档加权(qv):
    """全量打分前把问句词按档乘权（事件词 1.0 / 时间词 0.5 / 语气词 0.1）。

    改的是「谁更像在问这件事」的分子与分母之比，不改哪些段能进候选；
    门槛、召回、rerank 一个都不动。
    """
    return {t: round(float(w) * 档权.get(词档(t), 1.0), 6) for t, w in (qv or {}).items()}


def 命中事件词(q, text, 告警=None):
    """正文里命中了问句的哪几个事件词。只认事件档：只对上时间词/语气词的不算。"""
    ev = [t for t in terms(q, 告警=告警) if 词档(t) == 档_事件]
    if not ev:
        return []
    body = set(terms(text or "", 告警=告警))
    return [t for t in ev if t in body]


def rule_first(segs, qv, limit=2, 告警=None):
    """该保底的规矩段：标题里出现问句里的词就抬，返回 anchor 列表。

    为什么要有这个（2026-11-04）：一条规矩常常只命中「重启」这种到处都有的词，
    分数赢不过几千字的流水段——重启那句正解 0.335、第 8 名 0.489，靠分数永远进不去。
    但问「该先问什么」这类问题时，规矩就是正解，不该被流水段挤掉。

    **不看 idf，不看 df，不看任何语料统计量**。上一版按 idf≥2.0 挑，那个数是从「重启」
    自己的 idf 2.22 反推的，语料一长就漂，每加一批语料都得重扫一遍——那种要把人叫回来
    调的规则就是维护成本。这一版只认布尔：标题里有没有问句里的词（两字以上）。
    语料长到天上去也不用改，这是它比阈值版稳的地方。
    """
    hits = []
    _告警 = 告警 if 告警 is not None else []
    for a, s in segs.items():
        if s.get("kind") != "规矩":
            continue
        head = (s.get("text") or "").split("\n")[0]
        words = [t for t in terms(head, 告警=_告警) if len(t) >= 2 and t in qv]
        if words:
            hits.append((-len(words), -max(len(t) for t in words), a))
    hits.sort()
    return 回话.表([a for _n, _l, a in hits[:limit]], warn=_告警)


def bm25(q, tf, dl, idf, avgdl, miss=0.0):
    """匹配度，落在 0～2.2 之间：命中词的 idf 质量 ÷ 整句词的 idf 质量。

    以前用「求和」+余弦，两种都踩过坑：求和让一堆低信息量的词（今天、怎么）凑出高分，
    余弦把「说得最全的长段」压下去。改成算占比，一句闲话就压不住真正对上的词。
    miss 是「语料里根本没有的词」按多少 idf 记——给高值，问错方向的话自己就沉下去。
    """
    if not q or not dl or not avgdl or avgdl <= 0:
        # avgdl <= 0 说明语料里一段都没有：拿它当除数会 ZeroDivisionError，
        # 而在调用方看来只是「这一问没分」——又是一个静默失败。直接给 0。
        return 0.0
    num, den = 0.0, 0.0
    for t, w in q.items():
        base = w * idf.get(t, miss)
        den += base
        f = tf.get(t)
        if not f:
            continue
        num += base * f * (K1 + 1.0) / (f + K1 * (1.0 - B + B * dl / avgdl))
    if den <= 0:
        return 0.0
    return min(num / den, K1 + 1.0)


def idf_of(doc, n):
    """df → idf（BM25 那一条）。段级 idf 和查询闸都走这一个公式，别两处各写一份。"""
    return math.log(1.0 + (n - doc + 0.5) / (doc + 0.5))


# 英文/数字串是可靠的信号：它在语料里要么有、要么没有。中文碎片靠不住，英文靠得住——
# 问一个语料里一段都没有的英文名，问的就是记忆外的事。（2026-11-04：Blender 那句
# 靠中文碎片「么用」够格开口、拿 0.310，加这条才让它安静。全部英文串都缺席才判静，
# 有一条在语料里就照常检索，免得误杀「UIPI 和 Blender 插件」这种混着问的。）
RE_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_\-\.]{2,}")


def query_plan(query, df, n, 告警=None):
    """一问 → 检索要用的词和四道闸。

    告警 给了就把切词层的诊断（词表读不到/词表为空）记进去，并从返回 dict 的
    "warn" 里再挂一份——调用方只取 qv 也不会把它吞掉。

    **谁在用**：recall.py（每次现算段表那版）和 db.py 的 build_query()（走 SQLite
    索引那版）。两边原来各抄了一份，改一处漏一处，两条路径的分数立刻不可比；
    现在判据只在这里一份，谁也别在自家再写一遍。

    返回 dict：
      qlist       原样切出来的词（不动权重）
      qv          砍完废词、挂完同义组之后的词 → 权重
      qlong       两字以上的词（截句用）
      seen_ratio  认识率（有质量的前提下，认识词的 idf 质量占整句多少）
      enough_seen 认识率过没过 SEEN_MIN
      rare        够具体的词（RARE_IDF 那道闸，词表里的项目术语直接算）
      specific    bool(rare)
      alias_terms 同义组带进来的词（原样，按挂上的顺序）
      unseen      语料里根本没有的词按多少 idf 记
      ids_missing 问句里语料一条都没有的英文/数字串（全部缺席时才是全部）
      err         该闭嘴时的中文理由；不闭嘴是 None
    """
    _告警 = 告警 if 告警 is not None else []
    qlist = terms(query, 告警=_告警)
    qv = {}
    for t in qlist:
        qv.setdefault(t, 1.0)
    # 一句话里绝大多数词都是废话，先按出现广度砍掉（一个/不是/现在/记忆这类）
    qv = {t: w for t, w in qv.items() if df.get(t, 0) <= DEAD_DF * n}
    # 判据只看「指向记忆的词」：功能字（今天/怎么/时候/什么）不算具体、也不计认识率。
    # 但它们**留在 qv 里当打分的分母**——q07 实测：把「怎么」从 qv 摘掉会让字面候选变窄，
    # 重排/对账失败后被抽屉定位顶掉，gold 从讲得清掉成没接住。判据与打分分开两套词。
    judged = {t: w for t, w in qv.items() if not is_func_word(t)}

    unseen = math.log(1.0 + (n + 0.5) / 0.5)
    out = {"qlist": qlist, "qv": qv, "qlong": [], "seen_ratio": 0.0,
           "enough_seen": False, "rare": set(), "specific": False,
           "alias_terms": [], "unseen": unseen, "ids_missing": [],
           "err": None, "err_kind": None}

    if not judged:
        out["err"] = "这句里没有能当检索词的成分（要问的是记忆里的事，不是天气）。"
        out["err_kind"] = "empty"
        return 回话.附表(out, _告警)

    # 换个说法也得认：命中同义组就把它那组的词一起挂上，权重给一半
    for group in ALIAS:
        if not any(g in query or g in qv for g in group):
            continue
        for g in group:
            for t in terms(g, 告警=_告警):
                if t not in qv:
                    qv[t] = 0.5
                    if not is_func_word(t):
                        judged[t] = 0.5
                    out["alias_terms"].append(t)
    qlong = [t for t in qv if len(t) >= 2]
    out["qlong"] = qlong

    # 底噪：这句话里大半的词在语料里根本不存在，就不是在问记忆里的事（只看判据词）
    total_mass = sum(w * idf_of(df.get(t, 0), n) for t, w in judged.items())
    seen_mass = sum(w * idf_of(df[t], n) for t, w in judged.items() if df.get(t))
    ratio = seen_mass / total_mass if total_mass else 0.0
    out["seen_ratio"] = ratio
    out["enough_seen"] = total_mass > 0 and ratio >= SEEN_MIN
    if not out["enough_seen"]:
        out["err"] = ("这句里大半的词记忆里没有（%.0f%% 认识）。要问的是记忆里的事吗？"
                      % (100.0 * ratio))
        out["err_kind"] = "unseen"
        return 回话.附表(out, _告警)

    ids = {m.lower() for m in RE_IDENT.findall(query)}
    missing = sorted(t for t in ids if df.get(t, 0) == 0)
    if ids and len(missing) == len(ids):
        out["ids_missing"] = missing
        out["err"] = "这句里的 %s 记忆里一条都没有——问的不是这里的事。" % "、".join(missing)
        out["err_kind"] = "ident"
        return 回话.附表(out, _告警)

    # 一句真问题里，总得有一两个「具体的词形」（UIPI、多帧、硬链接这种）。
    # 只对上今天、怎么这类到处都是的词，说明问的不是记忆里的事——单字一律不算。
    # df.get(t) 这一条不能省：语料里没有的词 idf 按 unseen 记，不卡 df 会当成「够稀」。
    # 词表里的 147 条是人工认定的项目术语/专名，按定义就算具体（「木木」df 196、idf 只有 2.14，
    # 靠 idf 线永远进不来，但它确实是能定住位置的主体词）。
    # 2026-11-07 补：单字那一条对**词表里的词**不适用——「闸」是人工登记的项目术语，
    # 却因为 len>=1 被前一道筛掉，于是「压缩那格的闸」永远判 vague、FTS 一次都不跑。
    # 词表以外仍旧单字不算，免得「我」「是」这种字把杂问放进来。
    rare = {t for t in judged if df.get(t) and
            (t in wordset() or (len(t) >= 2 and idf_of(df[t], n) >= RARE_IDF))}
    out["rare"] = rare
    out["specific"] = bool(rare)
    if not rare:
        out["err"] = "这句里没有能定住位置的具体词（今天、怎么这类不算）。换个说法。"
        out["err_kind"] = "vague"
        return 回话.附表(out, _告警)

    # 长问题别截词：试过只留最「值钱」的十二个词，结果反而把同义组挤掉、把闲话抬上来，
    # 考卷从 10/10 掉到 8/10。凑热闹的长句交给调用方先收窄（inject.py 就是这么干的）。
    return 回话.附表(out, _告警)


def snippet(text, qlong, width):
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= width:
        return t
    pos = -1
    for term in sorted(qlong, key=len, reverse=True):
        p = t.find(term)
        if p >= 0:
            pos = p
            break
    start = 0 if pos < 0 else max(0, pos - width // 3)
    if start + width > len(t):
        start = max(0, len(t) - width)
    return ("…" if start else "") + t[start:start + width] + \
           ("…" if start + width < len(t) else "")
