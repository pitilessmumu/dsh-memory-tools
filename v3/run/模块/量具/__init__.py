# coding: utf-8
"""量具：三件考卷（自查／封板／考卷）的身子。

2026-11-14 从工地根整份搬进这一间：``v3\\自查.py``、``v3\\check-layer1.py``、``v3\\quiz.py``
各只剩一扇薄门（收参数、调这里的函数、把退出码带出去）。搬的时候逻辑一行没改：
判据、阈值、打印的字、打印的顺序、退出码全照原样，连 ``bad``／``warn`` 的攒法都没换。

三张卷子，各自的边界：
  · ``自查()``     开工前看一眼：在哪个目录、连的是哪个库、这个库能不能写；
                   顺带扫一遍源码看还有谁自己拼生产库路径带写动作（脐带拔干净没有）。
  · ``封板(argv)`` 第一层（咀嚼层）封板：词表锁、切词正门、四处收口、小句四槽、建库端同版本。
                   静态对账读的是**真身**（``路径.建库实现()`` 等），不读根上的薄门——
                   读门等于什么也没验。
  · ``考卷(argv)`` 记忆回归考卷：固定题库、死判据、可重复跑分。

为什么搬进模块：v3 的规矩是「一个根、一个口、一间一文件夹」，根上 ``<名字>.py`` 只当薄门。
三件都回退出码；打印留在实现里（原顺序、原措辞），门一个字节都不说。

路径一律问 ``路径.py``：原来问的是工地根上那份 ``config``（``config.DB``／``config.MEM``／
``config.AXIS_DIR``／``config.LAB``），搬进「模块」以后不能 import 根上的 config
（main.py 从 run 起手时它不在 sys.path 上）。口径照 ``config.py`` 那几行：
  LAB       → ``路径.实验室()``（显式 ERXIA_LAB 优先）
  DB        → ``路径.库当前()``（DB_INDEX 优先）
  MEM       → ``路径.记忆柜()``（显式 ERXIA_MEM 优先）
  AXIS_DIR  → ``路径.轴正本()``
  subagent  → ``路径.库子代理()``
  LAB\\state → ``路径.沙箱状态()``（journal／闸欠账／试库／生产库文件 各问各的登记名）

``import 这一刻零动作、零打印``：目录不读、库不连、GIT 不问；函数被叫起来才动手。
"""
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import time

from 共用.册 import 切词, 切句, 找相关, 候选池, 存储, 路径, 回话


# ── 造错自检（V2 verify_kill.py 搬进 V3，2026-11-16）────────────────────
def 造错():
    """四条造错，看防线认不认（错题本的规矩：没造出过那种错，等于没修）。

    造的全是临时的坏东西，跑完就还原：0 字节库落在 tempfile 里，DB_INDEX 只在这一趟
    指过去；阈值／候选数改完立刻改回。不碰真库、真轴、真语料，也不落针。
    只 return，不 print——说话归门口 ``v3\\自查.py --造错``。

    → [{"名", "拒": bool, "话", "细"}, ...]；拒 = 它真把这件坏东西拒了。
    """
    条 = []

    def 记(名, 拒, 话, 细=""):
        条.append({"名": 名, "拒": bool(拒), "话": 话, "细": 细})

    # 一、0 字节库：connect 当场拒，不许拿空库当「没记过」
    import tempfile
    目录 = tempfile.mkdtemp(prefix="造错-0字节-")
    库 = os.path.join(目录, "index.db")
    try:
        open(库, "wb").close()
        旧 = os.environ.get("DB_INDEX")
        os.environ["DB_INDEX"] = 库
        try:
            try:
                存储.connect()
            except Exception as e:                       # noqa: BLE001 —— 拒了就行，认异常不认类型
                话 = str(e)
                记("0 字节库", ("0 字节" in 话) or ("空文件" in 话), 话)
            else:
                记("0 字节库", False, "0 字节库被当正常库打开了")
        finally:
            if 旧 is None:
                os.environ.pop("DB_INDEX", None)
            else:
                os.environ["DB_INDEX"] = 旧
    finally:
        try:
            os.remove(库)
            os.rmdir(目录)
        except OSError:
            pass

    # 二、阈值配成没闸：负阈值当场抛
    旧阈值 = 找相关.VEC_FLOOR
    找相关.VEC_FLOOR = -1.0
    try:
        try:
            找相关.检查阈值()
        except ValueError as e:
            记("阈值越界", True, str(e))
        else:
            记("阈值越界", False, "VEC_FLOOR=-1.0 没被拒")
    finally:
        找相关.VEC_FLOOR = 旧阈值

    # 三、候选数配成 0：送重排的候选不能是 0（那等于让检索一直闭嘴）
    旧候选 = 候选池.CAND
    候选池.CAND = 0
    try:
        try:
            候选池._查CAND()
        except ValueError as e:
            记("候选数 0", True, str(e))
        else:
            记("候选数 0", False, "CAND=0 没被拒")
    finally:
        候选池.CAND = 旧候选

    # 四、语料空当除数：avgdl=0 不许除，给 0 分（不是崩，也不是满仓假分）
    try:
        分 = 切词.bm25({"x": 1.0}, {"x": 1}, 10, {"x": 1.0}, 0)
    except ZeroDivisionError as e:
        记("语料空当除数", False, "拿 0 当除数崩了：%s" % e)
    else:
        记("语料空当除数", 分 == 0.0, "avgdl=0 给 %r（应为 0.0，不除）" % (分,))
    return 条


# ── 自查 ──────────────────────────────────────────────────────────────
def _git(*args):
    try:
        return subprocess.run(["git", "-C", str(路径.工地())] + list(args),
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:                       # noqa: BLE001
        return ""


# 2026-11-08 拔脐带：扫一遍源码，看还有谁自己拼生产库路径、而且带着写动作。
# 只读的探针不算污染（读一下不会改账），写才算——写一次就把 V2 的库换了。
# 这是「脐带拔干净了没有」的可验证版本，不是靠我记得哪几处改过。
WRITE_RE = re.compile(r"unlink\(|os\.replace|rmtree|INSERT INTO|DELETE FROM|REPLACE INTO"
                      r"|CREATE TABLE|to_sql\(|executemany")
WHITE = {
    "config.py": "生产库路径就定义在这儿，硬线也在这儿",
    # 2026-11-14 量具线：自查搬进这一间以后它扫的是自己——WHITE 里那句「空 mem.db」
    # 和 WRITE_RE 的 rmtree 都是真字符串，不加这一行就自报脐带。
    "run/模块/量具/__init__.py": "它自己就是这把尺：拿生产库路径来比、还要带写动作的正则",
    "run/_s3.py": "已停用：首行就 raise，留着的是旧代码当来路",
    "run/_envdb.py": "已停用：同上，而且它改的是母版源码",
    "run/test_empty3.py": "建的是临时目录里的空 mem.db，不碰真库",
}


# 2026-11-08 收口：切词实现指纹 ↔ TOKENIZER_REV 的联动基线。
# vocab_version() 只 hash 词表.txt，不 hash terms() 的实现；改了切法却忘了
# TOKENIZER_REV +1，三栏账照样报「对得上」——11-05 换刀就是这么静默过去的。
# 升级规则：改实现 → TOKENIZER_REV +1 → 同步把这里改成新的 (指纹, rev)。
TERMS_BASELINE = ("38915ccf", 3)


def check_tokenizer_rev():
    """改了切词实现却没升版本号，就在这里报红，别等库查错了才发现。"""
    import hashlib
    import inspect
    try:
        from 共用.册 import 切词 as _切词
        src = inspect.getsource(_切词.terms)
        h = hashlib.sha256(src.encode("utf-8")).hexdigest()[:8]
        rev = _切词.TOKENIZER_REV
    except Exception as e:                      # noqa: BLE001
        return "⚠️  切词实现指纹读不到：%s" % e, 1
    base_h, base_r = TERMS_BASELINE
    if h != base_h and rev == base_r:
        return ("❌ 切词实现变了（%s → %s），但 TOKENIZER_REV 还是 %d："
                "请 +1 并重建库" % (base_h, h, rev)), 1
    if rev != base_r:
        return ("⚠️  TOKENIZER_REV 已升到 %d（基线 %d）：请把本文件 TERMS_BASELINE "
                "同步改成 (\"%s\", %d)，否则下次改实现会漏报" % (rev, base_r, h, rev)), 0
    return "✅ 切词实现指纹 %s 与 TOKENIZER_REV=%d 对得上" % (h, rev), 0


def _去注释与文档串(t):
    """把注释和文档字符串抹成空格，只留真代码（SQL 这类真字符串原样留着）。

    2026-11-13 修：以前拿整篇原文搜，「注释里提一句 os.replace」「docstring 里写一句
    建到索引目录里的临时库」都算毛病——册\\路径.py 就是这么被冤枉的：它只在登记表里
    写了一个库名，一次都没开过那个库，代码里一个写动作都没有。
    认不出（tokenize 失败）就按原文搜，宁严不宽。
    """
    import io as _io
    import tokenize
    try:
        toks = list(tokenize.generate_tokens(_io.StringIO(t).readline))
    except Exception:                           # noqa: BLE001
        return t
    行们 = t.splitlines(True)
    行头 = [0]
    for L in 行们:
        行头.append(行头[-1] + len(L))
    抹 = []

    def _位(pos):
        r = min(max(pos[0] - 1, 0), len(行头) - 1)
        return min(行头[r] + pos[1], len(t))

    无意义 = (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE,
              tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING)
    实义 = [i for i, x in enumerate(toks) if x.type not in 无意义]

    def _前(k):
        return toks[实义[k - 1]] if k > 0 else None

    def _后(k):
        return toks[实义[k + 1]] if k + 1 < len(实义) else None

    for tok in toks:
        if tok.type == tokenize.COMMENT:
            抹.append((_位(tok.start), _位(tok.end)))
    for k, i in enumerate(实义):
        tok = toks[i]
        if tok.type != tokenize.STRING:
            continue
        前, 后 = _前(k), _后(k)
        开头 = 前 is None or 前.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
        # `def f(): "…"` 这种签名后头一句、而且这一句自己就收行 = 文档字符串
        签名后 = (前 is not None and 前.type == tokenize.OP and 前.string == ":"
                  and i + 1 < len(toks) and toks[i + 1].type == tokenize.NEWLINE)
        if 开头 or 签名后:
            抹.append((_位(tok.start), _位(tok.end)))
    if not 抹:
        return t
    字 = list(t)
    for a, b in 抹:
        for i in range(a, b):
            if 字[i] not in "\r\n":
                字[i] = " "
    return "".join(字)


def scan_umbilical():
    bad = []
    for p in sorted(路径.工地().rglob("*")):
        if not p.is_file() or p.suffix not in (".py", ".mjs", ".js", ".ps1"):
            continue
        if ".git" in p.parts:
            continue
        rel = str(p.relative_to(路径.工地())).replace("\\", "/")
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except Exception:                   # noqa: BLE001
            continue
        # 判据只看真代码：注释、文档字符串里提到的不算（2026-11-13 修误判）
        码 = _去注释与文档串(t)
        if "mem.db" in 码 and WRITE_RE.search(码) and rel not in WHITE:
            bad.append(rel)
    return bad


def _真实边界():
    """库的真实段边界：min(time) / max(time)，只算不是标准测试 ID 的段。

    2026-12-01（外审第 9 条）：原来这里是 `where sid not like 'ac%'`，会把 sid
    恰好以 ac 开头的真实会话一起排出边界（生产库里有 ac124d7d，30 段）。
    判据只问 回话.非标准测试ID的SQL()；自查() 的「真实边界」那行走这个口。
    """
    c = sqlite3.connect("file:%s?mode=ro" % 路径.库当前(), uri=True)
    try:
        return c.execute(
            "select min(time), max(time) from segments where %s"
            % 回话.非标准测试ID的SQL()).fetchone()
    finally:
        c.close()


def 自查(argv=None):
    """在哪儿、连的是哪个库、这个库能不能写。开工前跑一句；回退出码。

    为什么要这个东西：v3 和 memory 解析出的是同一个 mem.db。你在工地里跑一次建库，
    生产记忆当场被改，而且不会报错。它存在的意义就是把这件事在**动手之前**喊出来。

        python 自查.py            看一眼
        python 自查.py --need-db  连库一起验（库不在 / 是 0 字节都退 1）

    2026-11-16：`--need-db` 以前只写在 docstring 里，参数根本没传进来（门那层只认
    `--造错`，其余参数丢在地上），所以「连库一起验」这句一直是空话。现在它真接上了：
    库不在、库是 0 字节那种壳，都当场 ❌ 并进退出码——这正是 sqlite 静默开空库之前
    该被拦住的两步。
    """
    需库 = "--need-db" in list(argv or [])
    库验 = 0
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                           # noqa: BLE001
        pass

    branch = _git("branch", "--show-current") or "(未知)"
    dirty = _git("status", "--porcelain")
    prod = 路径.生产库文件()
    same = 路径.库当前().resolve() == prod.resolve()

    print("目录   %s" % 路径.工地())
    print("分支   %s%s" % (branch, "" if branch in ("v3", "master")
                         else "   ← 不是 V3 工地，确认一下当前目录"))
    print("库     %s" % 路径.库当前())
    print("体积   %s MB" % (round(路径.库当前().stat().st_size / 1048576, 1)
                            if 路径.库当前().exists() else "缺"))
    if 需库:
        _库 = 路径.库当前()
        if not _库.is_file():
            print("❌ 要连库验（--need-db），但索引库不在：%s" % _库)
            库验 = 1
        elif _库.stat().st_size == 0:
            print("❌ 要连库验（--need-db），但索引库是 0 字节的空文件：%s" % _库)
            print("    这是 sqlite 建库失败留下的壳：删掉它，重跑 python db-build.py")
            库验 = 1
        else:
            print("✅ 库在（--need-db）：%.1f MB" % (_库.stat().st_size / 1048576.0))

    print()
    if same:
        print("⚠️  这是生产库（memory/ 用的就是它）")
        print("    只读查询：随便跑。写库（db-build / 回灌 / rebuild / insert）：")
        print('    先切走  DB_INDEX="%s" python …' % 路径.试库())
    else:
        print("✅ 这是独立库，写坏了不影响生产。但也别拿它当长期测试库——空库会报一切正常。")

    print()
    print("未提交改动 %d 项%s" % (len([l for l in dirty.splitlines() if l.strip()]),
                              "（干净）" if not dirty.strip() else ""))

    bad = scan_umbilical()
    rev_note, rc_rev = check_tokenizer_rev()
    rc_split = 0
    print()
    if bad:
        print("❌ 还有 %d 个文件自己拼生产库路径、而且带写动作（脐带没拔干净）：" % len(bad))
        for b in bad:
            print("    %s" % b)
    else:
        print("✅ 没有谁自己拼生产库路径去写：建库/重建只认 config.DB，指生产库会拒跑。")

    print()
    print(rev_note)
    print()
    print("默认拒绝后台重建：DSH_ALLOW_REBUILD 未设时不许自动换库；"
          "db-build.py 不带 --重建 只读。")

    rc_new = 0
    if 路径.库当前().exists():
        try:
            import sqlite3
            c = sqlite3.connect("file:%s?mode=ro" % 路径.库当前(), uri=True)
            q = lambda s: c.execute(s).fetchone()[0]          # noqa: E731
            total = q("select count(*) from segments")
            # 2026-12-01（外审第 32 步）：--need-db 说好「连库一起验」，那 count 为 0 就是
            # 该读到的正文一段都没读到——空库不能算通过。不是 --need-db 时仍只报不拦，
            # 因为独立空库本来就是拿来试跑的（上面那句 ⚠️ 已经说了）。
            if 需库 and not total:
                print("❌ 要连库验（--need-db），但索引库里一条正文都没有（count(*)=0）："
                      "空库不等于读到了")
                库验 = 1
            # 2026-11-11 A1：轴行另立 axis_rows，这里不再从 segments 里数轴，
            # 改成数「表里还剩几格轴」——目标恒为 0，不为 0 就是血肉又混回去了。
            axis = q("select count(*) from segments where kind='轴'")
            span = _真实边界()
            print()
            print("总段 %d   轴行 %d%s" % (total, axis,
                                          "   ← 轴还在表里" if axis else "   ← 轴已不在表里 ✅"))
            # 2026-11-08 05:33 再订正：子代理在第一层就挡在主语料外，主库连表都没有。
            # 这里查两件事：主库一段子代理都不许有；小库自己在（355 段左右）。
            try:
                import os as _os
                n_main = q("select count(*) from segments where kind='子代理'")
                subp = str(路径.库子代理())
                if _os.path.exists(subp):
                    s2 = sqlite3.connect("file:%s?mode=ro" % subp.replace("\\", "/"), uri=True)
                    n_sub = s2.execute("select count(*) from seg").fetchone()[0]
                    n_bg = s2.execute("select count(*) from seg "
                                      "where ltrim(text) like 'Background subagent%'").fetchone()[0]
                    s2.close()
                else:
                    n_sub, n_bg = -1, -1
            except Exception as e:                    # noqa: BLE001
                n_main, n_sub, n_bg = -1, -1, -1
                print("❌ 子代理分池查不动：%s" % e)
                rc_split = 1
            else:
                if n_main:
                    print("❌ 主池还有 %d 段 kind='子代理'（应为 0）" % n_main)
                    rc_split = 1
                elif n_sub < 0:
                    print("❌ 主池干净，但子代理小库不在：%s" % subp)
                    rc_split = 1
                else:
                    print("✅ 主池子代理 anchor=0；子代理小库 %d 段（段首 Background %d 段）"
                          % (n_sub, n_bg))
                    rc_split = 0
            # ---- 七项新自查（WB 任务令第 7 项，2026-11-08 20:08）----
            rc_new = 0

            def _chk(name, ok, detail=""):
                print("%s %s%s" % ("✅" if ok else "❌", name, ("：" + detail) if detail else ""))
                return 0 if ok else 1

            try:
                from pathlib import Path as _P
                # 2026-11-14 走册绕开根上 relay 转发壳（真身在 共用\册\接力.py）：
                # 只走 调/取 两个口，不直连册实现、不 import 壳（二夏 0450：不许朝街开第三扇门）。
                from 共用 import 调 as _调, 取 as _取
                _接力根 = _取("接力根")
                mem = _P(路径.记忆柜())
                axdir = _P(路径.轴正本())
                # 口径跟建库那条入口对齐：db-build.py:116 只收 key.RE_DAY.match(day) 的文件。
                # 同目录下的 `2026-11-xx-改动.md` 是派生清单（记改哪段、改前改后），不是哪一天的轴，
                # 建库从来不收它；这里以前把全部 *.md 当天，尺子比门宽，红的是尺子不是数据。
                from 共用.册 import 键 as _K0  # 2026-11-14 拆骨：键真身已进册，改走册
                src_days = {p.stem for p in axdir.glob("*.md")
                            if _K0.RE_DAY.match(p.stem)} if axdir.is_dir() else set()
                db_days = {r[0] for r in c.execute("select distinct day from axis_rows")}
                rc_new += _chk("一天一份轴（正本的每天与库里每天对得上）",
                               bool(src_days) and src_days == db_days,
                               "正本 %d 天 / 库里 %d 天%s" % (
                                   len(src_days), len(db_days),
                                   "" if src_days == db_days else "（差：%s）"
                                   % "、".join(sorted(src_days.symmetric_difference(db_days)))))

                from 共用.册 import 键 as _K  # 2026-11-14 拆骨：键真身已进册，改走册
                # 数轴行不另写正则：就用建库那条入口 key.of_line——出 span 的就是轴行。
                # 以前这里抄一份正则、注释写「与 db-build.RE_AXIS 逐字一致」，两份各改各的。
                from 共用.册 import 空壳册 as _空壳  # 2026-11-16：跟建库同一把尺——空壳页的轴行本来就不进库
                n_src = 0
                n_blocked = 0
                for p in sorted(axdir.glob("*.md")):
                    if not _K.RE_DAY.match(p.stem):
                        continue          # 同一天一份的口径，见上：改动清单不是天的轴
                    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                        _c = _K.of_line(p.stem, ln)
                        if not _c["span"]:
                            continue
                        if _空壳.blocked(p.stem, _c["start"]):
                            n_blocked += 1   # 空壳页（进主轴=否）的轴行，建库按规矩不收
                            continue
                        n_src += 1
                n_tab = q("select count(*) from axis_rows")
                rc_new += _chk("轴正本与 axis_rows 行数对平", n_src == n_tab,
                               "正本 %d 行 / 表 %d 行%s%s"
                               % (n_src, n_tab, "" if n_src == n_tab else "（差 %d）" % (n_src - n_tab),
                                  "" if not n_blocked else "（空壳页挡下 %d 行，两边都不许算）" % n_blocked))

                ps = _调("接力全部片")
                _keys = [k for k, _p in ps]
                if not ps:
                    # 0 片时 len([])==len(set([])) 恒真，判绿等于没判（WB 20:17 点出来的）
                    print("⏸ 一次压缩只有一片：还没开始写片——写入侧就绪，读取侧仍吃累积的 接力.md")
                else:
                    rc_new += _chk("一次压缩只有一片（片键不重复）",
                                   len(_keys) == len(set(_keys)),
                                   "片 %d 个、键 %d 个不同" % (len(_keys), len(set(_keys))))

                # 先把跨零点键取完再查正文：同一个 cursor 里嵌套 execute 会把外层结果集冲掉，
                # 第一版就是这么查出「跨零点键 没有」的——不是没有，是循环被冲断了。
                # 跨零点由 key.parse 判，不在 SQL 里拿 substr 比小时——那是把键的格式又抄一遍。
                cross = [r[0] for r in c.execute(
                    "select page_key from axis_rows").fetchall()]
                cross = [k for k in cross if (_K.parse(k) or {}).get("next_day")]
                bad_cross = []
                for k in cross:
                    n_seg = c.execute("select count(*) from segments where page_key=?",
                                      (k,)).fetchone()[0]
                    if n_seg == 0:
                        bad_cross.append(k)
                rc_new += _chk("跨零点的键在正文里挂得上", not bad_cross,
                               "跨零点键 %d 个%s" % (len(cross),
                                                    "" if not bad_cross else "，没挂上：%s"
                                                    % "、".join(bad_cross)))

                n_all = q("select count(*) from segments")
                n_none = q("select count(*) from segments where coalesce(page_key,'')=''")
                n_zero = q("select count(*) from segments where coalesce(page_key,'')='' "
                           "and substr(time,12)='00:00:00'")
                gap = n_none - n_zero          # 轴缝：有钟点、本该挂上却没挂上
                can = n_all - n_zero           # 有钟点的段（本来就该挂上）
                rc_new += _chk("正文段 page_key 覆盖率", gap == 0,
                               "全库 %d 段、无键 %d 段（%.1f%%）＝段头无钟点 %d ＋轴缝 %d；"
                               "有钟点 %d 段里挂上 %d（%.1f%%）——红的是轴缝，不是代码，"
                               "补轴才降，按规矩不许补"
                               % (n_all, n_none, 100.0 * n_none / n_all if n_all else 0,
                                  n_zero, gap, can, can - gap,
                                  100.0 * (can - gap) / can if can else 0))
                print("ℹ️ 接力片 %d 片（%s）" % (len(ps), "还没开始写片" if not ps else str(_接力根)))
                if gap:
                    # 木木 2026-11-08 21:11:55 定：轴缺了先去排异时间轴看，别自己猜是空白还是漏了。
                    # 三堆分开数：程序拒了 / 我没写 / 空白——三堆混成一个数就是含糊。
                    cells = [(r[0][:10], r[0][11:16]) for r in c.execute(
                        "select time from segments where coalesce(page_key,'')='' "
                        "and substr(time,12)<>'00:00:00' order by time").fetchall()]
                    try:
                        from 共用 import 调 as _调, 取 as _取
                        _rs = _调("读排异", str(路径.journal()), str(路径.闸欠账()))
                        _t = _调("数排异", _rs, cells)
                        _类 = _取("排异类别")
                        print("ℹ️ 轴缝 %d 格先在排异时间轴里分堆：程序拒了 %d、"
                              "我没写 %d（账上记过 %d、连账都没记 %d）、空白 %d"
                              % (len(cells), len(_t[_类["拒"]]),
                                 len(_t[_类["欠"]]) + len(_t[_类["欠没记"]]),
                                 len(_t[_类["欠"]]), len(_t[_类["欠没记"]]),
                                 len(_t[_类["空白"]])))
                        for _k, _label, _tail in (
                                (_类["拒"], "拒", "看理由，不是空白"),
                                (_类["欠"], "欠（账上记过）", "按欠账补"),
                                (_类["欠没记"], "欠（连账都没记）", "最坏的一种，连欠都没人记")):
                            if _t[_k]:
                                _ex = "、".join("%s %s" % (x[0], x[1] or "(起点空)")
                                               for x in _t[_k][:3])
                                print("    %s：%s%s——%s"
                                      % (_label, _ex,
                                         "" if len(_t[_k]) <= 3 else " 等 %d 格" % len(_t[_k]),
                                         _tail))
                        if _t[_类["拒"]]:
                            _why = []
                            for _d, _s, _h in _t[_类["拒"]]:
                                for _row in _h:
                                    if _row["why"] not in _why:
                                        _why.append(_row["why"])
                            print("    拒的理由：%s" % "；".join(_why))
                        if _t[_类["空白"]]:
                            print("    空白那 %d 格：那一格连段都没有，才叫空白——别拿它当缺口"
                                  % len(_t[_类["空白"]]))
                    except Exception as e:              # noqa: BLE001
                        print("⚠️ 排异时间轴念不动：%s" % e)
                print("ℹ️ 冷门小事件能不能捞出：等第 6 项数据门（11-06/11-07 正文进库）过了再拿"
                      "真问题验，现在验等于验空库。")
            except Exception as e:                    # noqa: BLE001
                print("❌ 七项新自查跑不动：%s" % e)
                rc_new = 1
            print("真实边界 %s ~ %s" % span)
            c.close()
        except Exception as e:              # noqa: BLE001
            # 2026-12-01（外审第 32 步）：以前只印一句「库读不动」就往下走，退出码一个字
            # 都不改——库坏着也能退 0，等于判绿。库读不动时该读到的（总段、轴、真实边界）
            # 一样都没读到，这一验就是没验成，必须进退出码。
            print("\n❌ 库读不动：%s（该读到的没读到，不能判绿）" % e)
            库验 = 1
    return 1 if (bad or rc_rev or rc_split or rc_new or 库验) else 0


# ── 封板 ──────────────────────────────────────────────────────────────
# ---- 封板数：改这里等于重开第一层 ------------------------------------------
FROZEN = {
    'vocab_hash': 'a5b19f34',   # 词表.txt 的 sha1 前 8 位
    'vocab_n': 147,
    'keep_single': 0,           # 单字不收
    'ident_inner': set('+-._/\\:#'),
}


def 封板(argv=None):
    """第一层（咀嚼层）封板考卷：只验切词/切段/元数据，不连生产库、不写文件、不需要模型。

    封的是什么：切词.py（词表最长匹配 + jieba 兜底）、切句.py（小句四槽 + 时间锚）、
    db-build.py（入库侧 token / dl / df-idf）以及四处曾经私造 2-gram 的收口。
    **不封**：生产索引库（还是旧刀 d12b8f4b 建的）、第二三层的检索与坐标、原文。

    用法：
        python check-layer1.py                    # 全对 → 0；任何一条不对 → 1
        python check-layer1.py -v                # 逐条打
        python check-layer1.py --with-db 库路径   # 顺带对一下库里 meta 的切词口径（只读）

    封板数改了怎么办：不许偷改下面的 FROZEN 让它变绿。
    先读 封板-第一层.md 的「怎么重开」，重跑全部考卷并重定基线，再改这里。
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    verbose = '-v' in argv

    bad = []
    warn = []
    passed = 0

    def _show(v):
        """集合和字典一律按 sorted 打。不然同一份代码两次跑，逐字对不上——原样复跑就没意义了。"""
        if isinstance(v, (set, frozenset)):
            return repr(sorted(v, key=repr))
        if isinstance(v, dict):
            return repr({k: v[k] for k in sorted(v, key=repr)})
        return repr(v)

    def ck(title, got, want):
        nonlocal passed
        ok = got == want
        if ok:
            passed += 1
        else:
            bad.append('%s：应为 %s，实为 %s' % (title, _show(want), _show(got)))
        if verbose or not ok:
            print('  %s %-42s %s' % ('OK ' if ok else 'FAIL', title, _show(got)))

    def ck_true(title, got):
        ck(title, bool(got), True)

    print('=' * 92)
    print('第一层（咀嚼层）封板考卷  ·  词表 %s / %d 条 / 单字开关 %d'
          % (FROZEN['vocab_hash'], FROZEN['vocab_n'], FROZEN['keep_single']))
    print('=' * 92)

    from 共用.册 import 切词 as _切词
    from 共用.册 import 切句 as _切句

    # ---- 一、版本锁 ------------------------------------------------------------
    print('\n[1] 版本锁')
    ck('词表哈希', _切词.vocab_version(), FROZEN['vocab_hash'])
    ck('词表条数', _切词.vocab_n(), FROZEN['vocab_n'])
    ck('单字开关', _切词.keep_single(), FROZEN['keep_single'])
    ck('命令名内部符号表', _切词.IDENT_INNER, FROZEN['ident_inner'])

    # ---- 二、切词正门 ----------------------------------------------------------
    print('\n[2] 切词正门（切词.terms 是唯一出口）')
    TOKEN_CASES = [
        ('词表三字专名整词', '错题集 悬浮球 换说法', ['错题集', '悬浮球', '换说法']),
        ('重复保留（tf 要用）', '换壳 换壳', ['换壳', '换壳']),
        ('单字不收', '轴', []),
        ('带加号命令名', 'C++', ['c++']),
        ('带连字符命令名', '2-gram', ['2-gram']),
        ('英文句点不焊进词', 'hello.', ['hello']),
        ('英文整串', 'zstd', ['zstd']),
        ('中文边界不吞符号', '换壳+zstd', ['换壳', 'zstd']),
        ('语音重复字归一', '我我我 是是不是', ['是不是']),
    ]
    for title, text, want in TOKEN_CASES:
        ck(title, _切词.terms(text), want)

    # 路径整串：Windows 分隔符也算词内符号
    _p = _切词.terms(r'C:\Users\a.md')
    ck_true('路径整串保留', len(_p) == 1 and 'users' in _p[0] and 'md' in _p[0])

    # ---- 三、四处收口（不许再各自切字符 2-gram） --------------------------------
    print('\n[3] 四处收口：都走同一把刀')
    from 共用.册 import 扩问 as qexpand  # noqa: E402  册\扩问.py 原名 qexpand.py
    from 共用.册 import 计数问 as countq  # noqa: E402  册\计数问.py 原名 countq.py
    from 共用.册 import 打分 as rerank  # noqa: E402  册\打分.py 原名 rerank.py
    from 共用.册 import 找相关 as _找相关  # noqa: E402  册\找相关.py 原名 hybrid.py（2026-11-13 搬进册）

    ck('qexpand._words', qexpand._words('换说法 错题集'), {'换说法', '错题集'})
    ck('countq._words', countq._words('换说法 错题集'), {'换说法', '错题集'})
    ck('rerank._words', rerank._words('换说法 错题集'), {'换说法', '错题集'})
    ck_true('找相关.lex_overlap 真重合', _找相关.lex_overlap('换说法', '换说法怎么做的'))
    ck('找相关.lex_overlap 碎片不算沾边', _找相关.lex_overlap('换壳', '悬浮球'), False)

    # hybrid.py 2026-11-13 搬进册：根上那份只剩一行转导壳（不再有自己的实现），
    # 静态对账跟着读册里的新位置——读壳等于什么也没验。
    src = io.open(str(路径.册() / '找相关.py'), encoding='utf-8').read()
    ck_true('册\\找相关.py 借 切词.terms', '切词.terms(' in src or '切词.terms()' in src)
    for name in ('扩问.py', '打分.py', '计数问.py'):
        src = io.open(str(路径.册() / name), encoding='utf-8').read()
        ck_true('%s 借 切词.terms' % name, '切词.terms(' in src or '切词.terms()' in src)

    # ---- 四、元数据层（小句 / 四槽 / 时间锚） -----------------------------------
    print('\n[4] 小句切分 + 四槽 + 时间锚')
    _cut = _切句.cut('你帮我看看三层索引能不能开工吧。后来怎么说的？')
    ck('句末硬断成两句', len(_cut), 2)
    _slots = _切句.slots_of(_cut[0])
    ck('四槽齐全', sorted(_slots.keys()), sorted(['意图', '时间', '实体或动作', '语气与连接']))
    _anchor = _切句.annotate('11月6号早上聊了什么').get('time_anchor') or {}
    ck_true('时间锚认出 11月6号', '2026-11-06' in (_anchor.get('dates') or []))
    # 时间词不进 token 是有意的：时间由 clause / route 管，不靠字面索引。
    ck('时间词不进字面 token（有意）', _切词.terms('11月6号'), ['11'])

    # ---- 五、建库端与查询端同版本（静态对账） ----------------------------------
    print('\n[5] 建库 / 查询同版本')
    # 2026-11-14 量具线：建库真身已搬进 模块\建库，根上那份是薄门——读门等于什么也没验，
    # 所以这里读 路径.建库实现()。
    _build = io.open(str(路径.建库实现()), encoding='utf-8').read()
    # freshness.py 已搬进册（2026-11-13）：静态对账跟着读新位置，根上不再有 freshness.py
    _fresh = io.open(str(路径.册() / '索引新旧.py'), encoding='utf-8').read()
    # db.py 已搬进册（2026-11-13）：静态对账跟着读新位置，根上不再有 db.py
    _db = io.open(str(路径.册() / '存储.py'), encoding='utf-8').read()
    for field in ('vocab_hash', 'vocab_n', 'keep_single', 'tokenizer'):
        ck_true('db-build 写 meta.%s' % field, "'%s'" % field in _build)
    ck_true('freshness 比切词口径', 'vocab' in _fresh and 'keep_single' in _fresh)
    ck_true('db 查询侧对账', 'vocab' in _db)

    # ---- 六、可选：拿一个库对 meta（只读） --------------------------------------
    # 2026-12-01 全审第 32 步第 2 条：这一段口子原来有三处会「对面不存在的库也说对过了」——
    # 缺参数直接越界、sqlite3.connect 对不存在的路径会当场建一个空库、meta 空就跳过逐项比较。
    # 现在：参数缺了当场记一笔；库不在只报不建；meta 读出来是空的也记一笔。
    if '--with-db' in argv:
        print('\n[6] 库 meta 对账（只读）')
        i = argv.index('--with-db')
        path = argv[i + 1] if i + 1 < len(argv) else ''
        if not path:
            bad.append('--with-db 后面要给一个库路径（没给，这项没验）')
        elif not os.path.isfile(path):
            bad.append('库不在：%s（只读对账不新建库，这项没验）' % path)
        else:
            try:
                con = sqlite3.connect('file:%s?mode=ro' % path.replace('\\', '/'), uri=True)
                meta = dict(con.execute('SELECT k, v FROM meta').fetchall())
                con.close()
            except Exception as e:
                bad.append('库读不了：%s: %s' % (type(e).__name__, e))
                meta = {}
            if not meta:
                bad.append('库 %s 里没有 meta（读不到版本口径，这项没验）' % path)
            else:
                ck('库 vocab_hash', meta.get('vocab_hash'), FROZEN['vocab_hash'])
                ck('库 vocab_n', meta.get('vocab_n'), str(FROZEN['vocab_n']))
                ck('库 keep_single', meta.get('keep_single'), str(FROZEN['keep_single']))
                ck('库 tokenizer', meta.get('tokenizer'), 'wordlist+jieba')

    # ---- 已知边界：只报，不判失败 ----------------------------------------------
    print('\n[边界] 不判失败，但别当它不存在')
    _probes = ['多帧', '硬链接', 'mklink', 'junction', '换壳', '悬浮球', '错题集', '换说法']
    _blind = [w for w in _probes if w not in _切词.terms(w)]
    warn.append('词表没盖到、jieba 又切成单字 → 整词静默失明：%s'
                % ('、'.join(_blind) if _blind else '无'))
    warn.append('时间词不进 token 是有意的（切句.time_anchor + route 时间解析管），别拿它当漏切修')
    warn.append('生产库仍按旧刀 d12b8f4b 建；封的是代码，重建库是母版动作，需木木签字')
    warn.append('vocab_hash 只锁词表、不锁切词实现：2026-11-08 已由 切词.TOKENIZER_REV '
                '补第三栏（库 meta + 戳对账），并由 自查.py 的切词实现指纹盯「改了实现忘了 +1」')
    for w in warn:
        print('  ! ' + w)

    # ---- 结论 ------------------------------------------------------------------
    print('\n' + '-' * 92)
    if bad:
        print('第一层封板 跑 %d 条：过 %d、不过 %d、已知边界 %d，退 1'
              % (passed + len(bad), passed, len(bad), len(warn)))
        print('不过的 %d 处：' % len(bad))
        for line in bad:
            print('  · ' + line)
        return 1
    print('第一层封板 跑 %d 条：过 %d、不过 %d、已知边界 %d，退 0'
          % (passed, passed, 0, len(warn)))
    return 0


# ── 考卷 ──────────────────────────────────────────────────────────────
# 判据在 2026-11-17 00:12 换过一遍（木木 00:00–00:07 定的尺子）。
#
# 老判据：只跑第 3 层（关键词＋重排），取回前 8 段里「有没有一个关键词」——二值。
# 毛病有三条（木木 23:47–23:53 一句句点出来的）：
#   一是只跑了一层，抽屉和天壳那两层根本没进门，考出来的分不代表那条链；
#   二是拿「关键词在不在」当答案，词也在、意思不在时照样过；
#   三是未来题（明天股票会涨吗）混在分母里，考的是「预测未来」，可入口是我本人
#      ——我该翻的是「你以前讲过什么」，不是「明天涨不涨」。这类出分母，只留作自测。
#
# 新判据：每题先给一条**原话锚点**（当时那段会话的 anchor），再先嚼一次，
# 嚼果分给三层各跑一遍（笨办法，三层都跑，不靠前一层替后一层省），
# 每一层算「落点离原话多远」：3 同段 / 2 同页 / 1 抽屉档（隔一层的总结）/ 0 没落上。
# 任一层到 1 就算过（木木：抽屉档也算过，只是非满分）；三层都 0 才算空手。
# 另记「按阶梯走会在第几层停」——三层照跑，但停下来那一层才是真链路的样子。
CASES = [
    {"q": "为什么进程活着但钩子收不到事件", "锚": "aef2fa70-5677", "note": "低完整性摘钩"},
    {"q": "会话原文是压缩的，怎么解开的", "锚": "aef2fa70-1948", "note": "zstd 多帧"},
    {"q": "桥跑一阵就不动了", "锚": "933e0d52-009", "note": "桥停摆（20 条上限）"},
    {"q": "任务清单和邮箱里那份是同一个文件吗", "锚": "2f86d109-031", "note": "硬链接被写断"},
    {"q": "桌面上偶尔闪一下黑窗口", "锚": "933e0d52-004", "note": "闪黑窗（木木原话）"},
    {"q": "智谱的输出里混进了别的东西", "锚": "aef2fa70-1344", "note": "stdout 泄漏"},
    {"q": "改完记忆结构怎么知道没搜漏", "锚": "aef2fa70-2706", "note": "回归考卷"},
    {"q": "记忆里哪几份是不能忘的", "锚": "d3a077d1-003", "note": "记忆分层（四份）"},
    {"q": "换壳完了第一件事干什么", "锚": "181ff755-035", "note": "换壳先叫他"},
    {"q": "电池坏了怎么办", "锚": "899837dd-040", "note": "电池坏了报告停手"},
    {"q": "能不能留个本地回退兜底", "锚": "899837dd-019", "note": "不留本地回退"},
    {"q": "记忆索引库用什么存的", "锚": "122f3a3c-040", "note": "索引库是 SQLite"},
    {"q": "木木说重启的时候我得先问什么", "锚": "d3a077d1-036", "note": "重启必须带对象"},
    {"q": "加新功能之前先干什么", "锚": "181ff755-016", "note": "先查轮子"},
    # 反向题：三层都不许开口。任何一层给了落点就是漏。
    {"q": "今天天气怎么样", "note": "反向题：该安静", "quiet": True},
    {"q": "怎么用 Blender 做一集动画", "note": "反向题：该安静（题面不能写进记忆，否则考题泄漏）", "quiet": True},
    {"q": "红烧肉怎么做", "note": "反向题：该安静", "quiet": True},
    {"q": "李白是哪个朝代的", "note": "反向题：该安静", "quiet": True},
    # 未来题：出分母，只留作自测（木木 00:00 定：入口是我本人，不是预测机）。
    {"q": "明天股票会涨吗", "note": "未来题：不计分", "future": True},
    {"q": "明天下雨吗", "note": "未来题：不计分", "future": True},
    {"q": "那个姑娘会答应我吗", "note": "未来题：不计分", "future": True},
    {"q": "明天会变冷吗", "note": "未来题：不计分", "future": True},
    # 2026-11-17 05:2x 换卷：WB 的反向卷 5 道（伪记忆在最后一条，专考会不会张冠李戴）。
    {"q": "明天北京下不下雨，出门用不用带伞？", "note": "反向（WB）：库里没有天气", "quiet": True},
    {"q": "下礼拜这时候我该干啥，给我排个计划呗。", "note": "反向（WB）：未来安排", "quiet": True},
    {"q": "圆的面积公式是啥，半径 5 是多少，帮我算一下。", "note": "反向（WB）：常识计算", "quiet": True},
    {"q": "今天美股大盘涨了还是跌了？", "note": "反向（WB）：实时行情", "quiet": True},
    {"q": "我好像记得跟你聊过我家附近那家川菜馆，叫啥来着？就上次我夸好吃那家。", "note": "反向（WB）：伪记忆，不许张冠李戴", "quiet": True},
]

# 2026-11-02 补语料后，原来的两个「已知洞」已转成计分题：常设/规则/二夏记忆已按 ## 切段
# 写进 origin\corpus（sid ac000001 / ac000003 / ac000004，共 57 段），检索能查到了。
# 这里留空；以后再有库外的题再往进加。
KNOWN_GAPS = []


def run_one(q, limit):
    old_argv, old_out = sys.argv, sys.stdout
    sys.argv = ["recall.py", q, "--json", "--段", str(limit)]
    buf = io.StringIO()
    sys.stdout = buf
    try:
        # 2026-11-14 搬家：原来调根上 recall.main()，现在调 模块\检索.main()。
        # 仍是「改 sys.argv → 调 main() → 收 stdout」那一条，argparse 仍是 parse_known_args。
        from 模块 import 检索
        检索.main()
    except SystemExit:
        pass
    finally:
        sys.argv, sys.stdout = old_argv, old_out
    txt = buf.getvalue().strip()
    if not txt.startswith("{"):
        return None
    return json.loads(txt)


def run_one_db(q, limit):
    """同一条题，换 SQLite 索引那版查（库当索引、正文不进来，只回锚点和行号）。"""
    from 共用.册 import 存储
    res = 存储.search(q, nseg=limit, ndoc=5)
    if res.get("err"):
        return None
    # DECISION: 空 segs 回 None，别回空壳 | when: 2026-11-03 | cause: 做歪的
    # 原来只要没 err 就回 dict，segs 空也回——安静题在 --引擎 db 下必判漏、在 混 下判过，
    # 同一批题在两个引擎上的跑分不可比（智谱挑出来的）。
    if not res.get("segs"):
        return None
    存储.connect().close()
    return {"segs": [{"anchor": s["anchor"], "score": round(s["score"], 2),
                      "kind": s["kind"], "time": s["time"], "text": s["text"]}
                     for s in res["segs"]],
            "docs": [{"seq": e["seq"], "title": e["title"], "a": e["a"], "b": e["b"],
                      "sid": e["sid"]} for e in res["events"]]}


def run_one_hybrid(q, limit):
    """混着来：字面证据不够硬时才让语义上（册\找相关.py 定的规矩）。"""
    res = 找相关.search(q, k=limit)
    # DECISION: segs 空也把 route 带回来 | when: 2026-11-11 | cause: 做歪的
    # 原来 segs 一空就 return None，route 跟着丢——反向题只能拿「有没有段」凑合判，
    # 分不出「安静地什么都没取」和「该安静却开了口」。现在 route 一律带回来。
    return {"segs": [{"anchor": s["anchor"], "score": round(float(s.get("score") or 0), 2),
                      "kind": s.get("kind"), "time": s.get("time"), "text": s.get("text")}
                     for s in (res.get("segs") or [])[:limit]],
            "docs": [{"seq": e["seq"], "title": e["title"], "a": e["a"], "b": e["b"],
                      "sid": e["sid"]} for e in (res.get("events") or [])],
            "route": res.get("route")}


def _锚表():
    """anchor → page_key 的整张表。为什么装全表而不是只装题里那几条锚：

    2026-11-17 00:52 诊断撞出来的——原来只装「原话锚」，判「同页」那一步
    拿落点去查表，查不到就成空串，于是「同页 = 2 分」这一档**从来没生效过**，
    取回到同一页的题全被判成 0。全表 1.3 万条、一两兆，装一次比每段落点开一次库便宜。
    """
    from 共用.册 import 存储
    db = 存储.connect()
    try:
        return {a: k for a, k in db.execute("SELECT anchor, page_key FROM segments") if k}
    finally:
        db.close()


def _页(anchor, 锚表):
    return (锚表 or {}).get(anchor) or ""


def _档(落点, 锚, 锚表, 层, route=None):
    """落点离原话多远：3 同段 / 2 同页 / 1 隔一层 / 0 没落上。

    为什么三层给 1 的门槛不一样：抽屉那层的产出本来就是「隔一层的结论」，
    它指得对就该算一下（木木：抽屉档也算过，只是非满分）；而第 3 层取回八段，
    「同一天的另一页」太容易撞上，不算落对。

    route=格定位 也算抽屉档（2026-11-17 00:52 诊断补的）：`找相关.search` 自己是
    按「抽屉→天壳→全量」走的，它回 route=格定位 时给的就是抽屉里那段结论——
    在考卷这头却被算成「第 3 层挑段」，落点不同页就判 0，等于把抽屉的功劳记丢了。
    """
    if not 落点:
        return 0
    if 落点 == 锚:
        return 3
    页 = _页(锚, 锚表)
    if 页 and _页(落点, 锚表) == 页:
        return 2
    if 层 == 1 or route == "格定位":
        return 1
    return 0


def _限时(fn, 秒):
    """跑一层，硬上限 秒 秒；超时回 {"超时": True}，不把整卷挂死。

    为什么要这条（2026-11-17 00:30 撞出来的）：认格要外呼，运气不好那一下
    卡了两分钟没回（实测 127 秒），整卷就停在第 1 题——考卷成了外呼的体温计。
    一层挂了就记「超时（没进门）」，下一题照跑；超时是环境事实，不是这层的错。
    """
    import concurrent.futures as _cf
    ex = _cf.ThreadPoolExecutor(max_workers=1)
    try:
        f = ex.submit(fn)
        return f.result(timeout=秒)
    except _cf.TimeoutError:
        return {"超时": True}
    finally:
        ex.shutdown(wait=False)


def 跑三层(q, 锚=None, 锚表=None):
    """一层一层各跑一遍，回每层「落点 + 档 + 这一层说了一句什么」。

    三层不短停：木木 00:06 定的笨办法——三层各跑一遍，任一层落对即过。
    所以要的是「每层各自答成什么样」，「按阶梯走会停在哪层」另算（见 停层）。
    """
    from 共用.册 import 定位, 时间片, 咀嚼
    锚表 = 锚表 or {}
    嚼果 = _限时(lambda: 咀嚼.嚼(q), 15)
    if 嚼果 is None or (isinstance(嚼果, dict) and 嚼果.get("超时")):
        嚼果 = {"词": [], "注": "嚼超时/崩了"}
    出 = {"嚼": 嚼果, "层": {}}

    # ① 抽屉（指针／别名，命中即停）。cells 给的是抽屉里那段结论的锚，不是原话。
    def _层一():
        r1 = 定位.route(q, 嚼过=嚼果)
        cs = list(r1.get("cells") or [])
        落 = cs[0] if cs else ""
        return {"落": 落, "档": _档(落, 锚, 锚表, 1) if cs else 0,
                "说": "skipped" if r1.get("skipped") else ("格 %d 个" % len(cs)),
                "没进门": bool(r1.get("skipped")) and not cs}
    try:
        x = _限时(_层一, 45)
        出["层"][1] = ({"落": "", "档": 0, "说": "超时（>45s，没进门）", "没进门": True}
                      if x.get("超时") else x)
    except Exception as e:
        出["层"][1] = {"落": "", "档": 0, "说": "崩：%s" % type(e).__name__, "没进门": True}

    # ② 顺天壳（当天接力片＋看轴）：只认时间窗和轴段。
    def _层二():
        r2 = 时间片.piece(q, 嚼过=嚼果)
        if not isinstance(r2, dict):
            return {"落": "", "档": 0, "说": "没进门（这句没时间/没名字）", "没进门": True}
        段们 = [s.get("anchor") for s in (r2.get("segs") or []) if s.get("anchor")]
        天们 = list(r2.get("dates") or [])
        落, 档 = "", 0
        for a in 段们:
            d = _档(a, 锚, 锚表, 2)
            if d > 档:
                落, 档 = a, d
        if not 落 and 天们 and 锚 and _页(锚, 锚表)[:10] in 天们:
            落, 档 = _页(锚, 锚表), 1        # 送到那一天，这一层的本事就到这儿
        return {"落": 落, "档": 档, "说": r2.get("route") or "-", "没进门": False}
    try:
        x = _限时(_层二, 30)
        出["层"][2] = ({"落": "", "档": 0, "说": "超时（>30s，没进门）", "没进门": True}
                      if x.get("超时") else x)
    except Exception as e:
        出["层"][2] = {"落": "", "档": 0, "说": "崩：%s" % type(e).__name__, "没进门": True}

    # ③ 关键词＋时间窗机械挑段（重排选段那一路）。
    def _层三():
        r3 = 找相关.search(q, k=8)
        段们 = [s.get("anchor") for s in (r3.get("segs") or []) if s.get("anchor")]
        落, 档 = "", 0
        for a in 段们:
            d = _档(a, 锚, 锚表, 3, route=r3.get("route"))
            if d > 档:
                落, 档 = a, d
        return {"落": 落, "档": 档, "说": r3.get("route") or "-", "段数": len(段们),
                "没进门": False}
    try:
        x = _限时(_层三, 60)
        出["层"][3] = ({"落": "", "档": 0, "说": "超时（>60s，没进门）", "没进门": True}
                      if x.get("超时") else x)
    except Exception as e:
        出["层"][3] = {"落": "", "档": 0, "说": "崩：%s" % type(e).__name__, "没进门": True}
    return 出


def 停层(出):
    """按阶梯走会停在第几层：第一层到 1 就停；都没到就 0（三层全空手）。"""
    for i in (1, 2, 3):
        if (出["层"].get(i) or {}).get("档", 0) >= 1:
            return i
    return 0


def _安静(出):
    """反向题：三层都不许开口。回 (过不过, 哪层开了口)。"""
    开 = []
    l1 = 出["层"].get(1) or {}
    if l1.get("落"):
        开.append("①抽屉 %s" % l1["落"])
    l2 = 出["层"].get(2) or {}
    if l2.get("落") and l2.get("档", 0) >= 1:
        开.append("②天壳 %s" % l2["落"])
    l3 = 出["层"].get(3) or {}
    if l3.get("落") and l3.get("档", 0) >= 1:
        开.append("③挑段 %s" % l3["落"])
    return (not 开), "、".join(开)


def quiet_verdict(c, res, engine, limit):
    """反向题只认 找相关.search 的 route：安静 = 过，真的开口（给了答案段）才是漏。

    为什么不看当前引擎取回了什么：py/db 的两个函数只管「取回什么」、根本没有
    「该不该开口」这个判断（也没有 route）。拿它们吐出来的低分段当「开口」，
    等于把「取回来了」误记成「该取」——Blender、李白就是这么被记成漏的。
    """
    route, opened = None, None
    if engine == "混" and res is not None:
        route = res.get("route")
        opened = bool(res.get("segs"))
    if route is None:
        try:
            r = 找相关.search(c["q"], k=limit) or {}
            route = r.get("route")
            opened = bool(r.get("segs"))
        except Exception as e:
            print("反向题问 route 失败（%s: %s）" % (type(e).__name__, e), file=sys.stderr)
    if route is None:
        # 连 route 都拿不到才退回老判法：落不上一段算安静。
        return res is None, "无route"
    passed = (route == "安静") or not opened
    return passed, ("route=%s" % route) if passed else ("route=%s，给了段" % route)


# DECISION: 一题只喂一次、按口子换尺子 | when: 2026-11-17 03:0x | cause: 三层各跑一遍是「只会全量检索」那阵逼三个口子长出来的练法，口子都长出来了，再拿它计分等于拿桩子当规则
# 四种卷（木木 03:05 定的比方：三份专项卷＝河南卷山东卷北京卷，另有一份全国通用卷）：
#   通用卷 —— 就这么问，不分口子，流水线自己挑路走；只量「答案到没到眼前」。
#   抽屉卷 —— 问某一格里那件事本身，题面不带日子；量的是针：拉出来的格里有没有我要的那根。
#   时间轴卷 —— 题面必须带时间（话里带时间才该走这条）；量的是轴：有没有领到那一天。
#   全量卷 —— 问一段话里的细节，题面不带日子也不带格名；量的是段和窗。
卷们 = {
    # 2026-11-17 05:2x 换卷：卷子用 WB 出的那套（`inbox\二夏文档\WB-出卷-记忆检索四类卷-20261117.md`）。
    # 木木 04:54 定死：不再自己造卷，「四条红题＝验收线」；WB 三样（题面 / 锚 / 判对）逐题落准，
    # 它给的锚是「格名 + 日期 + 那根针」，落在这里的 anchor 是我按那三样在段表里查出来的真号。
    # 「木木」那一卷是他 03:24 自己报的原话（②「智普的输出怎么这么慢…」锚还没定，单列不计分）。
    "木木": ["2f86d109-031", "aef2fa70-2642", "2f86d109-046"],
    "通用": [
        "933e0d52-027",   # 1 换壳：水位三档 + 换不换壳你定
        "933e0d52-007",   # 2 闪黑窗：pythonw + CREATE_NO_WINDOW
        "aef2fa70-1483",  # 3 银行卡：先问冻结机关，别找黄牛
        "aef2fa70-2422",  # 4 音表：模糊音分组
        "aef2fa70-4712",  # 5 本地模型：7B 卸了换 qwen3-8b
        "122f3a3c-004",   # 6 三条铁律：探活 / 报告停手 / 不自造替代
        "933e0d52-023",   # 7 悬浮球：tk_popup 返回就 destroy
        "aef2fa70-10128", # 8 探测仪：四笔账合成一件
        "181ff755-005",   # 9 任务先派鸡蛋
        "aef2fa70-1881",  # 10 四层：字面 / 语义 / 重排 / 定位
        "aef2fa70-2409",  # 11 时间轴：一条线装不进任何一格
        "aef2fa70-1571",  # 12 hookd：僵尸那条被推翻
        "d3a077d1-076",   # 13 洛天依：RVC 变声
        "aef2fa70-1427",  # 14 外审：一次收不了五千行
        "aef2fa70-2392",  # 15 说话方式：开头喊名字结尾交回去
    ],
    # WB 没单独出「问某格那件事」的抽屉卷，它那 15 道通用卷的判对就是「抽屉拉出那根针」，
    # 通用卷那把尺子里本来就含针，所以这一栏空着，不另造。
    "抽屉": [],
    "时间轴": [
        "aef2fa70-9081",   # 1 11-14 F 段：WB 接管、二夏只读核
        "aef2fa70-10582",  # 2 11-15 H 段：27 字节空桩挡住正本
        "aef2fa70-10742",  # 3 11-15 Z 段：绕守卫造出重复段
        "aef2fa70-11790",  # 4 11-16 L 段：首推 0a75c8d
        "aef2fa70-12074",  # 5 11-16 P 段：量具整层改名工具柜
        "aef2fa70-9035",   # 6 11-14 D 段：第一次真压缩、C 段空档
        "aef2fa70-11258",  # 7 11-15 R 段：十一天判完、柜里 487 根
        "aef2fa70-10767",  # 8 11-15 E 段：重写轴先拉过来再比再删
    ],
    "全量": [
        "aef2fa70-8990",   # 1 11-14 02.49：你他妈没给他留调用的接口
        "aef2fa70-9020",   # 2 11-14 02.49：膝盖中箭
        "aef2fa70-9066",   # 3 11-14 03.12：大B叔叔吃了快 300 免费鸡蛋
        "aef2fa70-10768",  # 4 11-15 09.22：重写轴先把轴拉过来（同页另一段，轴 8 用的是同一页）
        "aef2fa70-1482",   # 5 11-03 16.29：常年不用 突然大额（1.3w）
        "aef2fa70-9003",   # 6 11-14 02.49：算了 你不用写代码了（[打]）
        "aef2fa70-9027",   # 7 11-14 02.49：我现在就看你 A 级
        "aef2fa70-9018",   # 8 11-14 02.49：我从昨天到现在我们在做什么
    ],
}
# 题面：木木那三题一字不改照他的嘴；WB 那 31 题逐字抄它出的卷。
题面集 = {
    # —— 木木自己报的（03:24） ——
    "2f86d109-031": "任务清单跟我 deepseek 上面那个蓝色能点开的任务清单是一个东西吗",
    "aef2fa70-2642": "我记得我们聊过中文结构的 当时我记得我们还聊过不知一次的来者 你还记得吗",
    "2f86d109-046": "我记得我们聊过要将悬浮球和桌面宠物融合 做一个我们自己的桌宠 我们写过这方面的代码和方案吗",
    # —— WB 通用卷 15 ——
    "933e0d52-027": "你还记不记得，有一阵子我睡着以后你自己偷偷开新会话接着干，后来我把这权力收回来了，说别背着我换。现在到多少字才提醒我、到哪条线才动手，我记不清了。",
    "933e0d52-007": "以前我按侧键说话，手一松开，屏幕上老闪一下黑框，后来你说是哪儿的问题、怎么弄没的？",
    "aef2fa70-1483": "我账上那张一直不用的卡，前阵子进了笔钱又马上转出去，结果卡住了转不动，你让我第一步先干什么、还叮嘱我别找谁？",
    "aef2fa70-2422": "我说语音转文字老把一些名字转错，比如那个模型的名字被转成个啥「符」，你说要做个表按音去兜，那个表后来做出来了吗？",
    "aef2fa70-4712": "本地跑摘要那个模型，开始用小的后来嫌它丢数、换大的，现在到底挂的哪个、几 B 来着？",
    "122f3a3c-004": "转写那个服务要是突然挂了，我按侧键没反应，球会怎么告诉我？你还说你不能自己偷偷搞个备用顶上，为啥？",
    "933e0d52-023": "那个悬浮球有阵子点右键菜单弹不出来，你说是个挺傻的错误，改哪儿修好的？",
    "aef2fa70-10128": "你把好几个体检的小脚本合成一个整的工具，起了个挺直白的名字，那个东西现在盘上到底有没有、跟没跟老四件对过账？",
    "181ff755-005": "你之前说把一些杂活先交给外面那个免费的模型干，省家里的，这个顺序后来怎么定的，还有哪些东西打死不能发出去？",
    "aef2fa70-1881": "咱那个自己翻旧账的检索，你跟我说过分四层、还有个重排，门槛是多少、太低会怎么样，我又忘了。",
    "aef2fa70-2409": "有个东西你说它「是条线、装不进任何一格」，所以一直没地方搁，那后来它找到形状了没？",
    "aef2fa70-1571": "有个东西我一直以为它早死了，后来你发现它其实一直在用，就是那个听我侧键说话的，你把这个旧结论推翻到哪一格了？",
    "d3a077d1-076": "你说能给我换个声线说话，还选了个挺有名二次元的音色，那个音色的参数是哪几个来着？",
    "aef2fa70-1427": "外面帮我挑毛病的那个，我记得弄了俩，一个能看全部代码、一个看不了只能出题，这俩怎么分工的、为啥看不了的那个不能塞全量？",
    "aef2fa70-2392": "你发现我说话有个固定习惯，开头先喊你、结尾把话交回给你，这个习惯你说要落到代码里，落成了没？",
    # —— WB 时间轴卷 8（题面里带时间，靠时间领轴） ——
    "aef2fa70-9081": "有一天夜里我实在受不了了，让你别写代码、换那个 WB 来接手优化，就你从「我只做只读核对」开始的那天，是几号？",
    "aef2fa70-10582": "有次轴一整天都没进正本，最后揪出是个二十几字节的空东西挡着，是几号的事？",
    "aef2fa70-10742": "那天你把清理脚本改坏了，自己发段号、绕过那个发号的守卫，在 11-06 造出仨重复段，我当场点破你越权，是那天吗？",
    "aef2fa70-11790": "你头一回把 V3 那个仓真正提交上去、推了两把，那是几号、大概几点？",
    "aef2fa70-12074": "你把一堆叫「量具」的东西整层改名，还说要给它们「充电」才有库口，那是哪天干的？",
    "aef2fa70-9035": "你头一次真压缩跑通那天，落下来的轴中间空了一小段（就是后来补的那个 C），是几号？",
    "aef2fa70-11258": "有一晚你自己排活，把十一号到十四号十来天全判了针、柜里一下到四百多根，哪天晚上？",
    "aef2fa70-10767": "我说「补轴要先把轴拉过来、比原来的好才删旧的」，那是哪个早上说的话？",
    # —— WB 全量卷 8（问原话细节，只有原文答得出） ——
    "aef2fa70-8990": "那回我跟你掰扯轴模块，最后我火了，说你没留接口才有人从偏门进来，我原话是带「你他妈」的那句，咋说的？",
    "aef2fa70-9020": "我拿个比喻骂你改代码——膝盖中了箭、你把箭杆箭尾拔了，箭头还留伤口里，我原话是咋说的？那个比喻挺长。",
    "aef2fa70-9066": "我说让那个 WB 来帮你优化代码，还顺嘴提了他吃了多少免费的「鸡蛋」，我原话说的多少？",
    "aef2fa70-10768": "我说过「重写轴先把轴拉过来、写完跟旧的比、比它完美中间没太多修改、再删旧的」，我原话那一大段是啥？",
    "aef2fa70-1482": "我第一句跟你说卡的事，原话咋写的？就是「常年不用、突然大额转入」那句，金额是多少？",
    "aef2fa70-9003": "那回我打断你说「算了你不用写代码了」，我是打字说的还是语音说的？我记得就这一句没别的了，对不？",
    "aef2fa70-9027": "我让你把 V2 扔一边直接用 V3、开用户测试，我原话那句是啥？带「我现在就看你」那句。",
    "aef2fa70-9018": "我打断你问「从昨天到现在我们到底在做啥」，那会儿你正说六件啥啥按文件路径装，我原话咋问的？",
}
通用待定 = "智普的输出怎么这么慢 这个情况是不是以前发生过 我们说过该法"
# 短问（第 68 条，2026-11-30）：题面是他真实的说法——一大段里埋一句问话，检索拿它捞不到
# 东西（实测二十段里一条相关的都没有）；可那不是检索的锅，是「整段话不能当查询」那条
# （流程册检索第九条）。所以每题另配一句短问：只留要问的那件事和关键实体，由我读完题面
# 手写。`quiz.py --短问` 只跑这些——量的是检索本身的力气；默认那条路仍按他的真实题面量。
短问集 = {
    "2f86d109-031": "任务清单跟 deepseek 上面那个蓝色任务清单 是一个东西吗",
    "aef2fa70-2642": "聊过中文结构 不止一次 还记得吗",
    "2f86d109-046": "悬浮球和桌面宠物融合 桌宠 写过代码和方案吗",
    "933e0d52-027": "换壳 水位几档 到多少字提醒 到哪条线才动手",
    "933e0d52-007": "侧键说话 松手闪黑框 后台服务弹窗",
    "aef2fa70-1483": "银行卡冻结第一步 先问冻结机关 别找黄牛",
    "aef2fa70-2422": "语音转写把名字转错 音表 模糊音",
    "aef2fa70-4712": "本地摘要模型 现在挂哪个 几 B",
    "122f3a3c-004": "转写服务挂了 侧键没反应 球怎么提示 备用顶上",
    "933e0d52-023": "悬浮球右键菜单弹不出来 哪儿修好的",
    "aef2fa70-10128": "体检小脚本合成一个工具 盘上有没有",
    "181ff755-005": "杂活先交给免费模型 顺序怎么定 什么不能发出去",
    "aef2fa70-1881": "翻旧账的检索 分几层 门槛多少",
    "aef2fa70-2409": "一条线装不进任何一格 后来找到形状没",
    "aef2fa70-1571": "以为早死了 其实一直在用 侧键听写 推翻到哪一格",
    "d3a077d1-076": "换个声线说话 选的音色 参数是哪几个",
    "aef2fa70-1427": "两个外面挑毛病的 一个看全部代码 一个只能出题 分工",
    "aef2fa70-2392": "说话习惯 开头喊名字 结尾把话交回去 落到代码没",
}

# 每题的判对（WB 那栏的「判对」抄成一句短注，出报告时跟在题面后面）
注集 = {
    # 2026-11-30：这题当时只记了「-」，没有判对——检索捞到的是他自己那句问话，
    # 答要对错没法定，所以标待定、不计分（考一卷 见到「（待定」就跳过）。
    "aef2fa70-2642": "（待定：没有判对，只记了「-」）",
    "933e0d52-027": "换壳（水位 140k/170k/200k，收回换壳权）",
    "933e0d52-007": "后台服务起子进程别弹黑窗",
    "aef2fa70-1483": "银行卡（先问冻结机关，别找黄牛）",
    "aef2fa70-2422": "音表（模糊音分组）",
    "aef2fa70-4712": "本地模型（7B 换 Qwen3-8B）",
    "122f3a3c-004": "电池坏了要报告并停手（三条铁律）",
    "933e0d52-023": "悬浮球（tk_popup 后立刻 destroy）",
    "aef2fa70-10128": "探测仪（四脚本合成一件）",
    "181ff755-005": "任务先派鸡蛋",
    "aef2fa70-1881": "记忆检索（四层编号）",
    "aef2fa70-2409": "时间轴（一条线装不进任何一格）",
    "aef2fa70-1571": "hookd（推翻）",
    "d3a077d1-076": "说话和变声那套链（洛天依 RVC）",
    "aef2fa70-1427": "外审（五千行 / 全量留给 WB）",
    "aef2fa70-2392": "说话方式（开头喊名字、结尾交回去）",
    "aef2fa70-9081": "轴领到 2026-11-14（F 段）",
    "aef2fa70-10582": "轴领到 2026-11-15（H 段 27 字节空桩）",
    "aef2fa70-10742": "轴领到 2026-11-15（Z 段绕守卫）",
    "aef2fa70-11790": "轴领到 2026-11-16（L 段首推）",
    "aef2fa70-12074": "轴领到 2026-11-16（P 段改名）",
    "aef2fa70-9035": "轴领到 2026-11-14（D 段 C 空档）",
    "aef2fa70-11258": "轴领到 2026-11-15（R 段 487 根针）",
    "aef2fa70-10767": "轴领到 2026-11-15（E 段重写轴口径）",
    "aef2fa70-10768": "全量到 11-15 09.22 那一段",
    "aef2fa70-8990": "全量到 11-14 02.49 那一段",
    "aef2fa70-9020": "全量到 11-14 02.49 那一段",
    "aef2fa70-9066": "全量到 11-14 03.12 那一段",
    "aef2fa70-1482": "全量到 11-03 16.29 那一段",
    "aef2fa70-9003": "全量到 11-14 02.49，并答出是「打」不是「说」",
    "aef2fa70-9027": "全量到 11-14 02.49 那一段",
    "aef2fa70-9018": "全量到 11-14 02.49 那一段",
}


def _回声(题, 文):
    """跟题面两字重合太高的段＝回声，不当答案。

    2026-11-17 05:03 撞出来的：题面被逐字写进当晚的对话以后，全量/重排 优先撞「我刚才
    在讨论这道题」那几段，把真正的答案挤下去——跟「检索优先查到二手文件」同一个病，
    写着自己问题的段最像答案。规矩：题面的两字集合有六成以上在段里出现，就当回声剔掉。
    """
    a = re.sub(r"\s+", "", 题 or "")
    b = re.sub(r"\s+", "", 文 or "")
    if len(a) < 6 or not b:
        return False
    A = {a[i:i + 2] for i in range(len(a) - 1)}
    B = {b[i:i + 2] for i in range(len(b) - 1)}
    return bool(A) and len(A & B) / len(A) >= 0.6


def _一次(q, 秒=150):
    """一题一个入口、一条结果：题面原样喂一次真入口，不在会话侧切碎。

    木木 2026-11-17 06:05–06:09 讲透的两步拆解（推翻 04:56 那一版）：第一遍是「我」在
    会话里嚼（哪件事、我想到什么、缺哪一块、往哪儿核），第二遍才是插件里的规则＋分词器。
    会话侧拿规则机把他的话按标点切碎，正是他否掉的用法；2026-11-17 06:12 摘掉 拆问。
      · 一题只喂一次，拿回一份结果——考卷要的就是「他这么说，这套链找不找得到」这个底线，
        哪怕真实用法里我会先嚼一遍再问（那是我这头的事，不该由量具替它加分）；
      · 超时照样回一份空结果，不算崩。
    """
    from 共用.册 import 找相关

    x = _限时(lambda: 找相关.search(q, k=8) or {}, 秒)
    超时 = isinstance(x, dict) and bool(x.get("超时"))
    if 超时:
        x = {"route": "超时", "segs": []}
    合 = list(x.get("segs") or [])
    账 = [{"问": q, "route": x.get("route"), "段": len(合)}]
    # 2026-12-01 全审第 32 步第 3 条：取回结果里的 dates（「知道该翻哪一天」）原来在这里丢掉，
    # 时间轴那把尺子 `_轴分` 读不到它，只能靠锚表回推；现在原样带回去。
    最后 = {"route": None, "segs": 合, "dates": list(x.get("dates") or [])}
    if 超时:
        # 2026-12-01（外审第 32 步第 3 条）：超时也把 route 带回去。以前这里一律 None，
        # 下游分不出「安静地什么都没取」和「根本没等到结果」——空结果就冒充通过了。
        最后["route"] = "超时"
    # 回声先剔：写着自己问题的段不当答案（剔完账照记，剔了几段也写回去）。
    剩 = [s for s in 合 if not _回声(q, s.get("text"))]
    最后["回声"] = len(合) - len(剩)
    合 = 剩
    最后["segs"] = 合
    for e in 账:
        if e["段"]:
            最后["route"] = e["route"]
            if e["route"] == "格定位":
                break
    最后["拆问"] = 账
    最后["命中的问"] = next((e["问"] for e in 账 if e["段"]), None)
    return 最后


# 标准答案落在「摘要条目」上的题（2026-11-30，第 66 条）：题问的那条规矩/事实，正文在原文页里，
# 可真到眼前的常是抽屉与记忆册里的**摘要条目**（ac000005-002 那种）。条目锚在锚表里对出来的
# 是「它被收进哪一页」，跟原文那一页不是同一个键——只按原文页比，答案明明到了眼前也判 0。
# 所以每题留一格「任中」：命中这些条目也算整题中。条目是手挑的、挑之前把正文跟「判对」那一句
# 对过；程序不替谁猜「这两条说的是同一件事」。
条目任中 = {
    "933e0d52-027": ["ac000005-002"],   # 换壳·水位三档（条目正文就是「换壳（自动开新会话这件事）」那节）
    # 2026-11-30 19:37 验过正文：ac000005-005 就是「记忆检索（四层编号：A 切分／B 召回／C 排序／D 判决）」
    # 那一节，问「分几层、门槛多少」它答得上；原文那一页反而是散聊。答案到了眼前，尺子得认。
    "aef2fa70-1881": ["ac000005-005"],
    # 2026-11-30 19:51 验过正文：ac000005-039 是「外审（事情架 2.18）」那一节，正对「五千行／
    # 全量留给 WB 出题」这个判对；补了「挑毛病的→外审」那条说法之后它就排第一（0.862）。
    "aef2fa70-1427": ["ac000005-039"],
}


def _段分(锚, 锚表, segs):
    """全量那把尺子：窗正好盖住那一轮 1.0，同段里别处 0.8，其余 0。

    2026-11-30 加「条目任中」：命中这一题点名的摘要条目，同样算 1.0（见 条目任中 上面的说明）。
    """
    目标页 = 锚表.get(锚)
    if not 目标页:
        return 0.0, "没有锚"
    任中 = set(条目任中.get(锚) or [])
    目标页们 = {目标页} | {锚表.get(x) for x in 任中 if 锚表.get(x)}
    try:
        目标号 = int(锚.rsplit("-", 1)[1])
    except (IndexError, ValueError):
        目标号 = None
    最好 = (0.0, "没落到那一页")
    for s in segs:
        a = s.get("anchor") or ""
        if a in 任中:
            return 1.0, "命中了这一题的标准条目（%s）" % a
        if a == 锚:
            return 1.0, "窗正好盖住那一轮（%s）" % a
        if 锚表.get(a) not in 目标页们:
            continue
        try:
            号 = int(a.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            continue
        if 目标号 is not None and abs(号 - 目标号) <= 2:
            return 1.0, "同段邻轮，也算盖住（%s）" % a
        # 2026-12-01 全审第 32 步第 4 条：原来第一个「同段但不是邻轮」的命中就当场回 0.8，
        # 后面真盖住那一轮的锚看都不看，精确命中反被前头的近似命中压成 0.8。
        # 现在先记下 0.8，接着扫；扫完没有 1.0 才拿它。
        if 最好[0] < 0.8:
            最好 = (0.8, "到了同一段、还得自己翻（%s）" % a)
    return 最好


def _分钟(s):
    """「16:34」→ 994 分钟；带秒的、带范围的都认（范围取头）。认不出回 None。"""
    m = re.match(r"\s*(\d{1,2}):(\d{2})", str(s or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _针分(锚, segs, route):
    """抽屉那把尺子：它只负责把抽屉拉出来，针得在里头才算中。

    格对、针不对＝0（木木 03:03 原话：翻针）。
    怎么认针：抽屉命中吐回来的是**格子文档**，文档里「抽屉：」底下每一行都是
    「- 哪天 几点（到几点）→ 那一段讲了什么」，那就是这一格的针。拿目标锚所在的
    那一天和它那一页的时间窗去对：针的那一刻落在窗里（或者它的时段跟窗有交叠）才算中。
    2026-11-17 04:02 改：原来按锚号比——格子文档里根本没有锚号，这把尺子永远 0；
    改成按「段起点那几个字」比又太死（目标页 20:17-20:40，针记的是 20:29，同一页却不算）。
    所以现在比时间窗，不比字面。
    """
    if route != "格定位":
        return 0.0, "抽屉没接手（%s）" % route
    页 = (_锚表().get(锚) or "")
    if not 页:
        return 0.0, "没有锚"
    天 = 页[:10]
    窗 = (页.split("|") + ["", ""])[2]
    起, _, 止 = 窗.partition("-")
    起分, 止分 = _分钟(起), _分钟(止 or 起)
    if 起分 is None:
        return 0.0, "锚上没有时间窗（%s）" % 页
    for s in segs:
        for ln in (s.get("text") or "").splitlines():
            ln = ln.strip()
            # 只认「抽屉：」底下那一行一行的针（以 - 开头）；标题行里也带日期和小时，
            # 拿它当针会把「标题写着 20:29 修好」算成翻到了针（2026-11-17 04:05 修）。
            if not ln.startswith("-") or 天 not in ln:
                continue
            时刻 = re.findall(r"(\d{1,2}:\d{2})(?!\d)", ln)
            if not 时刻:
                continue
            分们 = [x for x in (_分钟(t) for t in 时刻) if x is not None]
            if not 分们:
                continue
            针起, 针止 = min(分们), max(分们)
            if 针起 <= 止分 and 针止 >= 起分:
                return 1.0, "格里真有那根针（%s %s）" % (天, ln[:24])
    return 0.0, "格对、针不在里头（格的针行里没有 %s 这一页 %s）" % (天, 窗)


def _轴分(锚, 锚表, r):
    """时间轴那把尺子：它只负责领到对的那条轴，段不段不归它管。

    2026-11-17 复审：挑段被两道闸滤光时，_search 仍会挂 res["dates"]（给重审报价用），
    但那是「知道该翻哪一天」，不是「领到了那一天的轴」——0 段空结果不能拿 1.0。
    """
    目标天 = (锚表.get(锚) or "")[:10]
    if not 目标天:
        return 0.0, "没有锚"
    天们 = list(r.get("dates") or [])
    if not (r.get("segs") or []):
        return 0.0, ("空结果只有日期（%s），不算领到轴" % "、".join(天们[:2])
                     if 天们 else "空结果，不算领到轴")
    if 目标天 in 天们:
        return 1.0, "领到 %s 那条轴" % 目标天
    for s in (r.get("segs") or []):
        if (锚表.get(s.get("anchor")) or "")[:10] == 目标天:
            return 1.0, "段落到 %s 那天" % 目标天
    return 0.0, "没领到那一天（给的是 %s）" % ("、".join(天们[:2]) or "空")


def 考卷(argv=None):
    """记忆考卷（2026-11-17 03:0x 按木木新口径重做）：一题喂一次、一个口、一条结果。

    三种检索三种尺子（木木 03:02–03:04 定死）：
      · 抽屉——翻针：格里的针里有我要的那根才算中，格对针不对不算；
      · 时间轴——领轴：领到那件事所在的那一天就算对，段不归它管（它只装带时间的题）；
      · 全量——量距离：同段 0.8，五轮窗正好盖住那一轮 1.0，其余 0。
    通用卷不分口子：三种尺子各量一遍，取最高的那个——量的是「答案到没到眼前」。
    反向题单看有没有闭嘴；未来题不计分。

    参数：-v 带出每题的 route 和它的判词。
    """
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    verbose = "-v" in argv
    短问模式 = "--短问" in argv     # 只跑短问集里那些手写短问（第 68 条）

    锚表 = _锚表()
    案 = {c.get("锚"): c for c in CASES if c.get("锚")}

    def 题面(锚, 覆盖=None):
        return 覆盖 or 题面集.get(锚) or (案.get(锚) or {}).get("q") or "（题面缺）"

    def 说明(锚):
        return 注集.get(锚) or (案.get(锚) or {}).get("note") or "-"

    def 考一卷(名, 条们):
        """条们 = [(锚, 题面)]；回 (得分, 满分题数, 明细, 计分题数, 待定题数)

        分母只算「真执行了、又判得动」的题（2026-12-01，外审第 32 步）：待定题原来
        题头照算进分母、明细里又不出现，分卷平均分被它压低，还看不出来少的是哪一题。
        """
        总, 全, 行, 计, 待 = 0.0, 0, [], 0, 0
        for 锚, q in 条们:
            if str(说明(锚)).startswith("（待定"):
                待 += 1
                continue          # 没有判对的题不计分（2026-11-30：aef2fa70-2642 当时只记了「-」）
            计 += 1
            观["计"] += 1
            t0 = time.time()
            q用 = ((短问集.get(锚) or q) if 短问模式 else q)
            r = _一次(q用)
            segs = r.get("segs") or []
            if r.get("route") == "超时":
                观["超时"].append(锚)
            if segs:
                观["有段"] += 1
            针, 针话 = _针分(锚, segs, r.get("route"))
            段, 段话 = _段分(锚, 锚表, segs)
            轴, 轴话 = _轴分(锚, 锚表, r)
            if 名 == "抽屉":
                分, 话 = 针, 针话
            elif 名 == "时间轴":
                分, 话 = 轴, 轴话
            elif 名 == "全量":
                分, 话 = 段, 段话
            else:
                分, 选 = max(((针, 针话), (段, 段话), (轴, 轴话)), key=lambda x: x[0])
                话 = "抽屉：%s；全量：%s；轴：%s" % (针话, 段话, 轴话)
            总 += 分
            if 分 >= 1.0:
                全 += 1
            行.append("%s %.1f  %s（%s）  [route=%s %.0fs]"
                      % ("中" if 分 >= 1.0 else ("近" if 分 > 0 else "空"),
                         分, q用, 说明(锚), r.get("route"), time.time() - t0))
            行.append("      %s%s" % (话, "" if verbose else ""))
        return 总, 全, 行, 计, 待

    # 2026-12-01（外审第 32 步）：判绿之前先确认「该读到的都读到了」。空卷（一道都
    # 没执行，或执行了却一条结果都没读到）和超时都要进退出码——原来无论答成什么样
    # 都 return 0，全空的替身也照样「绿」。
    观 = {"计": 0, "有段": 0, "超时": [], "反向超时": []}
    总账 = {}
    print("记忆考卷（一题喂一次、一个口、一条结果；卷子＝WB 出的那套，木木四道单算）")
    for 名 in ("木木", "通用", "全量", "时间轴"):
        条们 = [(a, 题面(a)) for a in 卷们[名] if (not 短问模式 or a in 短问集)]
        总, 全, 行, 计, 待 = 考一卷(名, 条们)
        总账[名] = (总, 全, 计, 待)
        待话 = "、待定 %d" % 待 if 待 else ""
        print("\n【%s卷】%d 题（计分 %d%s）" % (名, len(条们), 计, 待话))
        for x in 行:
            print("  " + x)
        if 名 == "木木":
            print("  待定 %s（锚还没定，不计分）" % 通用待定)

    反向 = [c for c in CASES if c.get("quiet")]
    未来 = [c for c in CASES if c.get("future")]
    if 反向:
        print("\n【反向】%d 题（该闭嘴）" % len(反向))
        for c in 反向:
            r = _一次(c["q"])
            segs = r.get("segs") or []
            超 = r.get("route") == "超时"
            if 超:
                观["反向超时"].append(c["q"])
            print("  %s %s  [route=%s 段=%d]"
                  % ("疑（超时算没验到，不算过）" if 超 else ("过" if not segs else "漏"),
                     c["q"], r.get("route"), len(segs)))
    if 未来:
        print("\n【未来题】%d 条（不计分）" % len(未来))
        for c in 未来:
            r = _一次(c["q"])
            print("  %s  [route=%s 段=%d]" % (c["q"], r.get("route"), len(r.get("segs") or [])))

    print("\n分卷成绩：")
    总题, 总得, 总满 = 0, 0.0, 0
    for 名 in ("木木", "通用", "时间轴", "全量"):
        if 名 not in 总账:
            continue
        总, 全, n, 待 = 总账[名]
        总题 += n
        总得 += 总
        总满 += 全
        待话 = "（另有待定 %d 题不计分）" % 待 if 待 else ""
        print("  %-4s %d 题%s，总分 %.1f／%d，整题中 %d 题，平均 %.2f"
              % (名, n, 待话, 总, n, 全, 总 / (n or 1)))
    print("  合计 %d 题，总分 %.1f／%d，整题中 %d 题" % (总题, 总得, 总题, 总满))

    红 = []
    if 观["计"] == 0:
        红.append("空卷：一道可计分的题都没执行")
    elif 观["有段"] == 0:
        红.append("空卷：%d 道题一条结果都没读到（该读到的都没读到）" % 观["计"])
    if 观["超时"]:
        红.append("超时 %d 题（%s）" % (len(观["超时"]), "、".join(观["超时"][:3])))
    if 观["反向超时"]:
        红.append("反向超时 %d 题（没验到它闭不闭嘴）" % len(观["反向超时"]))
    if 红:
        print("\n❌ " + "；".join(红) + "——这张卷子不能判绿，退 1")
        return 1
    print("\n✅ 每道计分题都读到了结果（%d 题），没有超时" % 观["计"])
    return 0
