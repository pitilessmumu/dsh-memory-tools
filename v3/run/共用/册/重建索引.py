# coding: utf-8
# DECISION: 重建链搬进册，一条链从正本到库 | when: 2026-11-13 | cause: 路径.重建脚本() 指着一个不存在的 v3\run\rebuild-index.py，「查索引 --rebuild」等于空跑
# DECISION: 抄本单向、先备份后核对 | when: 2026-11-13 | cause: 木木原话「把他们全辞了，重新招一批新的」——旧抄本是 11-08 的快照，轴子目录根本没有
# DECISION: 语料那一步改问 路径.语料生成器()，件搬进 册 | when: 2026-11-16 | cause: 第一步原来每次真跑都从搬剩老脚本的留档区取件，那个区哪天清掉重建就断；件先进门、又按木木 07:42 的话挪进册（产线工序住链内，不占门口），仍是子进程、仍看退出码
# DECISION: 换名失败回滚 .bak，库与向量同进同退 | when: 2026-11-16 | cause: 两次 os.replace 不是原子的一对——Windows 上第二次可能 ACCESS_DENIED，原来会留下「新库＋老向量」还记「败」，检索从此拿错配的库答
# DECISION: 建() 换名成功就叫 索引新旧.记成() 写账 | when: 2026-11-16 | cause: 原来成功不写账、前台重建也不清账，账上「败」只有 main.py 自动重建 --清 能抹，人手动重建过了自动那半还永远停摆
"""重建索引：抄正本 → 三步建 → 原子换名。

三件事，各自只回答一件事：
  一手名单()         正本那一批的名字（十四份 md、轴正本目录、回执目录）
  抄正本(核对=True)   单向：清空 V3 记忆柜 → 从正本抄 → 逐份核对字节和 sha256
  建(换名=True)       语料 → 索引库 → 向量；三步全成才换名，换之前把旧库拷成 .bak，
                      开工前占 自动重建 那把锁（占不到就回「另一趟重建正在跑」），
                      两件换名是一对：第二件换不上就把第一件从 .bak 还原（库与向量同进同退）

为什么抄本必须单向：V3 记忆柜（sandbox-v3\\记忆）是 11-08 从正本抄走的一份快照，
里面没有「轴」子目录，语料那一路于是长年读不到轴行。这次只朝一个方向走——
正本 → 记忆柜，正本一个字节都不许写。

册里的件四条：只 return 不 print、不 sys.exit、import 这一刻不干活、路径只问 路径.py。
"""
import hashlib
import io
import os
import re
import shutil
import sqlite3
import sys
import time
import uuid
from pathlib import Path

from . import 路径, 切词, 流水线

# 备份根：这台机器的备份目录在 E 盘（工作区那份备份树是另一件事，别混）。
# 规矩（2026-11-01 定）：删改前备份到 E:\1home\backups\。
# 盘符收在 路径.py 的 _绝对 里，这里只问名字——册里不许再出现别的绝对路径
# （2026-11-13 外审挑出来过：原来这行自己硬写了一份）。

# 十四份正本 md（跟 mem-to-corpus.py 的 FILES 同名；名字只在这里写一次）
记忆们 = (
    "身体与设备", "工具与命令", "流程与做法", "记忆插件", "规则", "二夏记忆", "抽屉",
    "壳内容", "壳目录", "片目录", "规矩表", "人物侧写-木木", "施工进度", "错题集",
)


def 一手名单():
    """正本那一批的相对名字（相对 根()）：十四个 md、轴正本目录、回执目录。

    只报名字，不碰盘：抄正本() 拿这些名字去问 路径。
    """
    根 = 路径.根()

    def 相对(p):
        return str(Path(p).relative_to(根))

    return {
        "记忆": [相对(路径.记忆() / (名 + ".md")) for 名 in 记忆们],
        "轴": 相对(路径.轴正本()),
        "回执": 相对(路径.回执()),
    }


def _sha256(p):
    h = hashlib.sha256()
    with io.open(p, "rb") as f:
        for 块 in iter(lambda: f.read(1 << 20), b""):
            h.update(块)
    return h.hexdigest()


def _清空(目录):
    """把一个目录里的东西全删掉，目录本身留着。"""
    if not 目录.is_dir():
        return
    for 子 in 目录.iterdir():
        if 子.is_dir() and not 子.is_symlink():
            shutil.rmtree(子)
        else:
            子.unlink()


def 抄正本(核对=True):
    """把正本单向抄进 V3 记忆柜：先整柜备份，再清空，再抄，再逐份核对。

    顺序钉死（任何一步炸了都不留半份）：
      1. 先认源：十四份 md 和轴正本缺一份就整体失败，一个字节都还没动；
      2. 备份：整柜拷到 备份根\\抄本-<时间戳>\\（只拷不删源）；
      3. 清空记忆柜（木木：把他们全辞了）；
      4. 从正本抄十四份 md，再把 轴正本\\*.md 抄进 记忆柜\\轴\\；
      5. 核对：字节数 + sha256 逐份对，条数对（14 / 轴份数），正本前后哈希不许变。
    对不上就整体失败：把记忆柜清回去、从备份恢复原样，然后抛。
    """
    根 = 路径.根()
    柜 = 路径.记忆柜()
    轴目标 = 柜 / 路径.登记["记忆轴"]

    源记忆 = [(路径.记忆() / (名 + ".md"), 柜 / (名 + ".md")) for 名 in 记忆们]
    轴源 = sorted(p for p in 路径.轴正本().glob("*.md") if p.is_file())
    源轴 = [(p, 轴目标 / p.name) for p in 轴源]

    缺 = [str(s) for s, _ in 源记忆 + 源轴 if not s.is_file()]
    if 缺 or not 路径.轴正本().is_dir():
        raise FileNotFoundError("正本缺这几份，一个字节都没动：%s"
                                % ("、".join(缺) if 缺 else str(路径.轴正本())))

    # 抄之前先把正本的哈希记账：抄完再算一遍，对不上说明动过正本（那是硬错）
    前 = {s: (_sha256(s), s.stat().st_size) for s, _ in 源记忆 + 源轴}

    标签 = time.strftime("%Y%m%d-%H%M%S")
    备份 = 路径.备份根() / ("抄本-" + 标签)
    路径.备份根().mkdir(parents=True, exist_ok=True)
    做备份 = 柜.is_dir() and any(柜.iterdir())
    if 做备份:
        shutil.copytree(柜, 备份)

    # 柜里有两样不是抄件、是 V3 自己的账：段日期.json（语料那一步写的段账）。
    # 「把人全辞了」辞的是抄来的那些册子，账不能辞——账辞了，新招的这批就不知道每段是哪天的。
    留底 = {}
    for 名 in ("段日期.json",):
        旧件 = 柜 / 名
        if 旧件.is_file():
            留底[名] = 旧件.read_bytes()

    try:
        _清空(柜)
        柜.mkdir(parents=True, exist_ok=True)
        轴目标.mkdir(parents=True, exist_ok=True)
        for s, d in 源记忆:
            shutil.copy2(s, d)
        for s, d in 源轴:
            shutil.copy2(s, d)
        for 名, 数据 in 留底.items():
            (柜 / 名).write_bytes(数据)

        if 核对:
            for s, d in 源记忆 + 源轴:
                if not d.is_file():
                    raise AssertionError("抄完没有这一份：%s" % d)
                if d.stat().st_size != s.stat().st_size:
                    raise AssertionError("字节数对不上：%s（正本 %d / 抄本 %d）"
                                         % (d.name, s.stat().st_size, d.stat().st_size))
                if _sha256(d) != 前[s][0]:
                    raise AssertionError("sha256 对不上：%s" % d.name)
            n记 = len(list(柜.glob("*.md")))
            n轴 = len(list(轴目标.glob("*.md")))
            if n记 != len(记忆们) or n轴 != len(源轴):
                raise AssertionError("条数对不上：记忆 %d/%d，轴 %d/%d"
                                     % (n记, len(记忆们), n轴, len(源轴)))
            # 正本只读的证明：抄完再算一遍，正本哈希一个都不许变
            for s, _ in 源记忆 + 源轴:
                if (_sha256(s), s.stat().st_size) != 前[s]:
                    raise AssertionError("正本被改过：%s" % s)
    except BaseException:
        # 不留半份：清回去，有备份就从备份恢复原样
        try:
            _清空(柜)
            if 做备份 and 备份.is_dir():
                shutil.rmtree(柜, ignore_errors=True)
                shutil.copytree(备份, 柜)
        finally:
            raise

    return {"备份": str(备份) if 做备份 else "（柜子本来是空的，没备份）",
            "记忆": len(源记忆), "轴": len(源轴),
            "字节": sum(前[s][1] for s, _ in 源记忆 + 源轴),
            "核对": bool(核对)}


_DECISION_RE = re.compile(
    r"^\s*#\s*DECISION:\s*(.+?)\s*\|\s*when:\s*([^|]+?)\s*\|\s*cause:\s*(.+?)\s*$", re.M)


def 扫决策(写回=None):
    """现扫 V3 本体的 `# DECISION:` 注记，生成当天的决策表。

    为什么只扫本体（木木 2026-11-13 03:09 定的口径）：V2 那棵 `.dsh-switchman\\run` 和
    工地里的 `旧\\` 都是搬过来之前的账；V3 重写时该留的决定已经用新注记重记过一遍，
    没重记的就是作废了。扫进来只会让库里多一批听着像、其实早不管用的东西。
    旧表已经归档进 `抽屉\\推翻的东西\\V2 的决策索引`，只供回头看，不参与检索。

    写回不给就写进 V3 记忆柜（语料那一步认那儿）；这一步不许读任何旧表。
    """
    工地 = 路径.工地()
    # 落到状态目录，不落正本：正本只读，生成物不往家里塞（木木 03:23「它只是一份文本」，
    # 生成的东西不算家里的账）。语料那一步专门认这个位置。
    目标 = Path(写回) if 写回 else (路径.沙箱() / 路径.登记["状态"] / "决策索引.md")
    rows, 文件数 = [], 0
    for p in sorted(工地.rglob("*.py")):
        部件 = set(p.parts)
        if "旧" in 部件 or "__pycache__" in 部件 or ".venv" in 部件:
            continue
        try:
            文本 = io.open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        hits = [(m.group(1), m.group(2), m.group(3))
                for m in _DECISION_RE.finditer(文本)]
        if not hits:
            continue
        文件数 += 1
        相对 = os.path.relpath(str(p), str(工地)).replace("\\", "/")
        rows.append((相对, hits))

    头 = ("# 决策索引（自动生成，别手改）\n\n"
          "这份是从 V3 工地代码里的 `# DECISION:` 注记抽出来的，唯一目的是让这些决策能被检索到。\n"
          "只扫 V3 本体（不含 `旧\\`）；V2 那份旧表已归档进抽屉，不参与检索。\n"
          "改代码时在文件头留一条注记，重建时会自己进表。\n\n")
    块 = [头]
    for 相对, hits in rows:
        块.append("## %s\n" % 相对)
        for 决定, 何时, 因由 in hits:
            块.append("- %s（%s，%s）\n" % (决定, 何时, 因由))
        块.append("\n")

    目标.parent.mkdir(parents=True, exist_ok=True)
    with io.open(目标, "w", encoding="utf-8") as f:
        f.write("".join(块))
    return {"表": str(目标), "文件": 文件数, "条": sum(len(h) for _, h in rows)}


def _数(库):
    """从库里数三个数（段 / 轴行 / 词）。库不在就三个 0，不猜。"""
    if not Path(库).is_file():
        return {"段": 0, "轴行": 0, "词": 0}
    con = sqlite3.connect(str(库))
    try:
        取 = lambda t: con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        return {"段": 取("segments"), "轴行": 取("axis_rows"), "词": 取("terms")}
    finally:
        con.close()


def _欠账():
    """这一回重建该在戳里留名的欠账（每条都不许带空格：戳第三行用空格拼）。

    2026-11-16 06:2x：这一栏原来写空（旧链是写 debts 的），读端 索引新旧.LAST_DEBT 于是
    永远读到空——报警器挂在墙上、线被剪了。这次接回来：守卫红了不拦换名（拦了等于让
    整条库停止更新，比它要防的病更重），只把名字写进戳，检索时印出来。
    """
    欠 = []
    try:
        from . import 代码注记
        欠.extend(x for x in 代码注记.查() if x)
    except Exception as e:  # 守卫读不到也要留名：静默比红灯更坏
        欠.append("代码注记:读不到(%s)" % type(e).__name__)
    return 欠


def _写戳(欠账=()):
    """索引戳三行：时间 / 切词口径 / 欠账。格式跟 索引新旧 读的一模一样。

    第三行是空格拼的欠账清单，空就是「这趟没欠」——**不许省掉这一行**：
    两行戳和「有欠账栏但空」在纸上长得不一样，读端才能分清「没欠」和「没人记」。
    """
    口径 = "%s:%d:%d" % (切词.vocab_version(), 切词.keep_single(), 切词.TOKENIZER_REV)
    戳 = 路径.索引戳()
    戳.parent.mkdir(parents=True, exist_ok=True)
    条 = " ".join(x for x in 欠账 if x)
    with io.open(戳, "w", encoding="utf-8") as f:
        f.write("%.0f\n%s\n%s\n" % (time.time(), 口径, 条))
    return str(戳)


def _回滚(已换, 备份):
    """把这一趟已经换上去的线上件从 .bak 还原；换名之前线上没有那一件的，删掉新件。

    回 (全还原没, 人话)。每一步失败都只记进人话里，不抛：这时候最要紧的是有人知道
    「库和向量现在可能不一致」，抛出去反而只剩一句异常名。
    """
    说 = []
    全 = True
    for 旧 in 已换:
        背 = 备份.get(旧)
        if 背 is not None and 背.is_file():
            try:
                os.replace(str(背), str(旧))
                说.append("%s 用 %s 还原" % (旧.name, 背.name))
            except OSError as e:
                全 = False
                说.append("%s 还原失败（%s）" % (旧.name, e))
        else:
            try:
                if 旧.is_file():
                    旧.unlink()
                说.append("%s 原来没有，已删掉新件" % 旧.name)
            except OSError as e:
                全 = False
                说.append("%s 删不掉（%s）" % (旧.name, e))
    return 全, ("；".join(说) if 说 else "没有需要还原的")


def _换名(线上库, 线上向量, 临时库, 临时向量, 欠账=()):
    """把临时库 / 临时向量换到线上；两件是一对，第二件换不上就把第一件从 .bak 还原。

    2026-11-16 复审：两次 os.replace 不是原子的一对。Windows 上第二次（向量）可能因为读端
    开着库而 ACCESS_DENIED；原来第一次已经换成、第二次抛出去，线上就成了「新库＋老向量」，
    戳也没写，检索从此拿错配的库答，这一趟还记「败」。现在失败自动回滚 .bak（换名前已经
    拷过备份）：库与向量要么一起新、要么一起旧。回滚后由 建() 把这一趟记「败」，尾里带
    「已回滚」。回 {"成", "回滚", "说", "备份"}。
    """
    标签 = time.strftime("%Y%m%d-%H%M%S")
    备份 = {}
    for 旧 in (线上库, 线上向量):
        if 旧.is_file():
            背 = 旧.with_name(旧.name + ".bak-" + 标签)
            shutil.copy2(旧, 背)
            备份[旧] = 背
    已换 = []
    序号 = 0
    try:
        for 新, 旧 in ((临时库, 线上库), (临时向量, 线上向量)):
            序号 += 1
            os.replace(str(新), str(旧))
            已换.append(旧)
    except OSError as e:
        回成, 回说 = _回滚(已换, 备份)
        return {"成": False, "回滚": 回成,
                "说": "换名第 %d 件失败（%s: %s）；%s%s"
                        % (序号, type(e).__name__, e,
                           "已回滚：" if 回成 else "回滚没全成：", 回说),
                "备份": {str(k): str(v) for k, v in 备份.items()}}
    try:
        _写戳(欠账)
    except Exception as e:  # noqa: BLE001 —— 戳没写成也是没交代清楚，回滚并说给人
        # 2026-12-03 全审第 8 条：原来换名成功后写戳没有 try，戳一抛就留下「新产物配旧戳」。
        # 现在把已经换上去的两件从 .bak 还原，并把这句人话带回去（外层把它记进换名那一步）。
        回成, 回说 = _回滚(已换, 备份)
        return {"成": False, "回滚": 回成,
                "说": "换名换了、索引戳没写成（%s: %s）；%s%s"
                        % (type(e).__name__, e,
                           "已回滚：" if 回成 else "回滚没全成：", 回说),
                "戳": "没写成",
                "备份": {str(k): str(v) for k, v in 备份.items()}}
    try:
        # 建成功就把自动重建账上的「败」改成「成」（2026-11-16）：手动重建也算数，
        # 不然自动那半永远卡在 last-failed。账写不上不该把一趟建成的重建判失败。
        from . import 索引新旧
        索引新旧.记成("重建索引.建")
    except Exception:
        pass
    return {"成": True, "回滚": None, "说": "",
            "备份": {str(k): str(v) for k, v in 备份.items()}}


def _抢重建锁(nonce=""):
    """占重建那把锁：回 nonce 表示这一趟新占的，回 "" 表示锁本来就在本进程手里。

    别人占着（pid 还活着）回 None——调用方据此回一句「另一趟重建正在跑」，不抛异常。
    锁就是 索引新旧 自动重建用的同一把（沙箱\\state\\.auto-rebuild.lock）：
    同一路径、同一 O_EXCL、同一套 nonce，不另起一套。自动那条路在外层已经占过锁，
    锁里 pid 就是本进程（nonce 也对得上），这里认出来直接放行，建完由外层自己放。
    前台重建和直接调 建() 的脚本没有外层锁，就在这儿占、在这儿放。
    2026-12-03 全审第 9 条：认「本进程已持有」看 pid + nonce 逐字相等（没给 nonce 时看 pid），
    不再拿「nonce 是锁原文的子串」蒙；同 pid 不同 nonce 交给陈旧/忙判，不静默复用。
    2026-11-17 外审：占完必须重读复核——两个进程同时清一把陈旧锁时，可能一个把
    另一个刚占的新锁删掉；不复核就会两个一起进 建()，各删各的固定名临时件。
    """
    from . import 索引新旧
    锁pid, 锁起, 文本 = 索引新旧._读锁()
    if not 文本.strip():
        # 没有锁，或者只剩一个 0 字节空壳：先清掉空壳，不然 O_EXCL 永远占不上
        if not 索引新旧._清陈旧锁():
            return None
    else:
        # 锁文本是 pid / 起始秒 / nonce 三行。nonce 要逐字比，不许拿「是原文子串」蒙
        # （时间戳或 pid 里恰好有那串也会命中）；同 pid 不同 nonce 不算本进程的，
        # 交给下面的陈旧/忙判，不静默复用（2026-12-03 全审第 9 条）。
        _片 = 文本.split()
        锁nonce = _片[2] if len(_片) >= 3 else ""
        if 锁pid == os.getpid() and (not nonce or 锁nonce == nonce):
            return ""                       # 锁在我自己手里，不重复占
        if not 索引新旧._锁陈旧(锁pid, 锁起):
            return None                     # 别人真在跑，这一趟不动
        if not 索引新旧._清陈旧锁():
            return None                     # 抢着清陈旧锁时被别人抢先了
    nonce = nonce or uuid.uuid4().hex[:12]
    if not 索引新旧._占锁(os.getpid(), nonce):
        return None                         # 两个进程同时抢，只有一个能占到
    time.sleep(0.05)
    锁pid2, _, 文本2 = 索引新旧._读锁()
    if 锁pid2 != os.getpid() or nonce not in 文本2:
        # 2026-11-17 复审：复核失败时刚占到的那把锁还挂在盘上（读锁抖一下就会这样），
        # 别人看 pid 还活着会一直忙到 AUTO_LOCK_MAX（2 小时）。这一趟既然不建，先把锁还回去；
        # _放锁 只删 nonce 对得上的那一把，锁真被换成别人的就一根手指都不碰。
        索引新旧._放锁(nonce)
        return None                         # 锁不是我的了：这一趟不建，交给外层回忙
    return nonce


def _忙结果():
    """另一趟重建正在跑：交回一份说得清的结果（全成=False，调用方据此退非零），不抛。

    数照旧从线上库读（重建写的是临时库），读不了就给三个 0——这时候最要紧的是
    那句话能说出来，不是把计数凑齐。
    """
    from . import 索引新旧
    锁pid, 锁起, _ = 索引新旧._读锁()
    库 = 路径.库v3()
    try:
        数 = _数(库)
    except Exception:
        数 = {"段": 0, "轴行": 0, "词": 0}
    return {"步": [], "换名": False, "全成": False, "回滚": False, "忙": True,
            "决策": {}, "欠账": [],
            "库": str(库), "数": 数,
            "话": "另一趟重建正在跑（pid %s，起于 %s），这一趟不动"
                    % (锁pid or "?", 索引新旧._时(锁起) if 锁起 else "不明")}


def 建(换名=True, nonce=""):
    """重建一遭：提料 → 语料 → 索引库 → 语义向量，四步全成才换名；换成了再拍快照。

    五步的形状、从哪取件、什么参数、盖什么环境变量，全在 流水线.步骤表 里；
    这里只管线管不着的两件：临时库/临时向量的清场与「换名」，以及快照的时机。

    每步都是子进程调现成的入口（不在册里再造一套）：
      0. 共用\\册\\提料.py（会话原始流 → 对话语料；只往后接，老段不动）
      1. 共用\\册\\语料.py（正本 → 语料）   cwd = 工作区根
      2. db-build.py --重建               DB_INDEX 指到 v3.new.db
      3. main.py 建语义 --强               VEC_INDEX 指到 emb.new.npz
    换名（os.replace）之前先把线上 v3.db / emb.npz 拷成 .bak-<时间戳>；
    任何一步非 0、或两个新文件没齐，就不换名，旧库原样不动，也不写戳；
    两个都换成了才写戳。第二次换名失败按 .bak 回滚，库与向量同进同退。
    快照只在换名叫成了之后跑：库没换成线上，拍出来的只是临时库，不算数。

    2026-11-17 补：开工前先占 自动重建 那把锁（跟自动那条路同一把、同一套 nonce）。
    自动那趟在外层已经占着，锁里 pid 就是本进程，认出来直接建、建完由它放；前台重建
    和老路没有外层锁，就在这里占、在这里放。占不到就交回一份「另一趟重建正在跑」
    的结果（全成=False，调用方据此退非零），不抛异常。为什么必须占：两条路同时进
    建()，会各删各的临时库／临时向量（固定名），再交错两次 os.replace，线上可能留下
    「A 的库 + B 的向量」，.bak 也救不回。
    """
    自占 = _抢重建锁(nonce)
    if 自占 is None:
        return _忙结果()
    try:
        return _建主体(换名)
    finally:
        if 自占:
            from . import 索引新旧      # 就地 import：两个册互相看得见，import 这一刻谁都不干活
            索引新旧._放锁(自占)


def _建主体(换名=True):
    """建() 的实体：锁已经占好了，这里只管四步、换名、快照（不碰锁）。"""
    # DECISION: 建() 里手推的四步改成调 流水线 | when: 2026-11-16 | cause: 木木 07:58 定的「线」——步骤得是一张表、成没成得收得回来、败了得知道停在哪；四段 if 加一步就要改代码
    临时库 = 路径.临时库()
    临时向量 = 路径.临时向量()
    线上库 = 路径.库v3()
    线上向量 = 路径.向量()

    for f in (临时库, 临时向量):
        try:
            f.unlink()
        except OSError:
            pass

    # 先把当天的决策表扫出来：语料那一步要读它，扫晚了就还是上一份。
    # 这一步以前在 V2 那份链里是「未接」，所以库里的决策一直是一张八天前的照片。
    决策 = 扫决策()

    # 头四步走线；快照等换名——线只按序送料，不替 建() 决定什么时候换名。
    # 线判「全成」只看每一步的码；两个临时件在不在，是 建() 自己的事（换名的前提）。
    # 2026-11-16 20:41：只名单里补「提料」——它加进了步骤表，但这里只认点名，
    # 不点名它就不跑（那一趟语料一段没涨，白重建了一回）。
    线成, 步, _停 = 流水线.跑(只=("提料", "语料", "索引库", "语义"))
    全成 = 线成 and 临时库.is_file() and 临时向量.is_file()
    欠账 = _欠账()
    换成了 = False
    回滚了 = False
    if 全成 and 换名:
        换 = _换名(线上库, 线上向量, 临时库, 临时向量, 欠账)
        if 换["成"]:
            换成了 = True
        else:
            # 库与向量已经回滚到换名之前；这一趟记「败」，但尾里写明「已回滚」，
            # 账和日志里都看得见，不用等人去猜线上那两件是不是还配着。
            全成 = False
            回滚了 = bool(换.get("回滚"))
            步.append({"名": "换名", "码": 1, "秒": 0.0, "尾": 换["说"]})

    if 换成了:
        # DECISION: 快照挂在重建索引成功之后 | when: 2026-11-15 | cause: 快照自己的说明里就这么写，
        # 一句没兑现，11-14 整天没人跑，变成「想起来才快照」。失败了只记一笔，不把重建算失败。
        # 2026-11-16：这一步也走线（只=("快照",)），位置收进 路径.快照脚本()，不再在这拼字面路径。
        _, 快照步, _ = 流水线.跑(只=("快照",))
        步.extend(快照步)

    # 回滚成功时线上那对是旧的、完整的，数它们比数一个已经被换走的临时库诚实。
    看库 = 线上库 if (换成了 or 回滚了) else 临时库
    果 = {"步": 步, "换名": 换成了, "全成": 全成, "回滚": 回滚了,
          "决策": 决策, "欠账": 欠账,
          "库": str(看库), "数": _数(看库)}
    # 说() 认这整份结果（换名／回滚／每步的码和尾），人话照旧由 main.py 说出口。
    果["话"] = 流水线.说(果)
    return 果
