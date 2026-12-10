# -*- coding: utf-8 -*-
# DECISION: 会话原始流 → 语料这一步进产线（册\提料.py） | when: 2026-11-16 20:35 | cause: 语料从 2026-11-08 00:14 之后一段没长过——提料那件被搬进 旧\run 留档区，谁也没再调它；对话一年不进料，检索只能说「库外」
"""提料：把 DSH 会话原始流剥成对话语料（产线第一道工序）。

三步：
  一、解压  家目录\\.dsh\\sessions\\**\\session.v4.jsonl.zstd → 缓存目录里的 session-<会话>.jsonl（只解变过的）。
  二、剥    起 剥会话.py（判据在 归属.py：程序投的、子代理的、注入块、工具输出一律不进）→ 临时出目录。
  三、并入  真语料里已有的段**一个字不改**，只把它后面新长的段接上去。老锚点因此全部保住，
           书里／文档里／抽屉针上那些 aef2fa70-123 的引用一个都不断。

为什么不整体覆盖：这条语料是库的主键来源（anchor 只是展示序号，uid 是段身份），
整体重写会让老段位移，等于把抽屉里所有针一起拔了。11-08 那一趟就是这么接的
（保留旧 2870 段、从 20:19:55 接到 4971 段），这里照旧。

用法（外面只认这三句）：
    python 提料.py           跑一趟：解压 → 剥 → 并入
    python 提料.py --只看     解压 → 剥 → 只报并多少，不动真语料
    python 提料.py --不解压   缓存已经最新时才用（省那几分钟）
    python 提料.py --生成子代理  连 subagent-corpus 一起整份重生成（默认关；
                               木木 2026-11-29：「它可以生成……但是我不能没有」）

退出码：0 成了；1 没成（尾巴一句说清停在哪）；3 剥会话那一步自己退了非 0，码照传。
"""
import os
import re
import shutil
import subprocess
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import zstandard

from 共用.册 import 路径

# 段头 ## [锚] 类型 YYYY-MM-DD HH:MM:SS。跟建库（切词.SEG_RE）同一条口径。
SEG_RE = re.compile(r"^##\s*\[([^\]]+)\]\s*(\S+)\s+((?:\d{4}-\d{2}-\d{2} )?\d{2}:\d{2}:\d{2})\s*$")
CHUNK = 4 << 20


def 说(msg):
    print(msg, flush=True)


def 提料间():
    """提料自己的间：场地\\work\\提料（raw＝解压缓存，出＝剥完的临时语料）。"""
    return 路径.工作() / "提料"


def 原始们():
    """会话原始流：[(会话名, zstd 路径)]，按会话名排。

    会话目录有两种命名：多数是裸 uuid，另有 32 个带 `session-` 前缀（同一件事两种写法）。
    这里一律折成裸 uuid——剥会话那边认的是「去掉 session- 再取前 8 位」，带着前缀进去
    会折成空名字，324 个会话全挤进同一个文件（2026-11-16 20:39 第一次跑就踩了）。
    """
    根 = 路径.会话()
    if not os.path.isdir(根):
        raise SystemExit("会话日志根不在：%s" % 根)
    们 = []
    for dp, _dn, fn in os.walk(根):
        if "session.v4.jsonl.zstd" in fn:
            名 = os.path.basename(dp)
            if 名.startswith("session-"):
                名 = 名[len("session-"):]
            们.append((名, os.path.join(dp, "session.v4.jsonl.zstd")))
    们.sort()
    return 们


def 解压们(们, 收, 不解压=False):
    """把变过的原始流解到 收 目录；返回 ([(会话名, jsonl 路径)], 缺产物列表)。

    2026-12-03 全审第 37 步：返回的每一件都必须真在盘上、非空。
    原来先把 (名, 出) 记进结果，源不在/为空就 continue，结果里便带着根本不存在的
    输出；后面 剥会话/并入 照常按成功走，等于拿空料报成功。现在缺的进第二个返回值，
    调用方必须当失败报出来，不许接着往下走。
    """
    os.makedirs(收, exist_ok=True)
    # 先把不该在的 .jsonl 清掉：上一趟用别的命名留下的残件会被剥会话当成另几个会话，
    # 白算一遍还重复计入（2026-11-16 20:39 那趟就是这个样子）。
    # 2026-11-30 修：这里算的是「该在」的名单，得跟下面真写出去的名字一模一样——
    # 原来写 "%s.jsonl"、下面写 "session-%s.jsonl"，于是每趟开头都把自己上一趟的缓存删掉，
    # 源没变也重解一遍（外审全审第 10 条，隔离复核里同一份没变的源连着解了两次）。
    该在 = set("session-%s.jsonl" % 名 for 名, _ in 们)
    for p in 收.glob("*.jsonl"):
        if p.name not in 该在:
            p.unlink()
    果 = []
    缺 = []
    解了 = 跳了 = 0
    t0 = time.time()
    for 名, zst in 们:
        出 = os.path.join(收, "session-%s.jsonl" % 名)
        if 不解压 and os.path.exists(出) and os.path.getsize(出) > 0:
            果.append((名, 出))
            跳了 += 1
            continue
        有源 = os.path.exists(zst) and os.path.getsize(zst) > 0
        if 有源 and os.path.exists(出) and os.path.getsize(出) > 0 \
                and os.path.getmtime(出) >= os.path.getmtime(zst):
            果.append((名, 出))
            跳了 += 1
            continue
        if not 有源:
            # 源不在/为空：旧缓存还在就沿用，没有就记缺——不许拿不存在的输出充产物。
            if os.path.exists(出) and os.path.getsize(出) > 0:
                果.append((名, 出))
                跳了 += 1
            else:
                缺.append((名, "源不在或为空，也没有旧缓存"))
            continue
        临 = 出 + ".part"
        try:
            d = zstandard.ZstdDecompressor()
            n = 0
            with open(zst, "rb") as f, open(临, "wb") as g:
                r = d.stream_reader(f)
                while True:
                    b = r.read(CHUNK)
                    if not b:
                        break
                    g.write(b)
                    n += len(b)
                r.close()
            os.replace(临, 出)
        except Exception as e:
            try:
                if os.path.exists(临):
                    os.remove(临)
            except OSError:
                pass
            缺.append((名, "解压失败：%s: %s" % (type(e).__name__, e)))
            continue
        果.append((名, 出))
        解了 += 1
        说("  解压 %s %.1fMB" % (名[:8], n / 1048576.0))
    # 收口再逐个验一遍：返回的每一件都得真在盘上、非空，缺一件就从「有产物」里拿掉。
    for 名, 出 in list(果):
        if not (os.path.isfile(出) and os.path.getsize(出) > 0):
            缺.append((名, "返回的产物不存在或为空：%s" % 出))
            果 = [x for x in 果 if x[1] != 出]
    for 名, 因 in 缺[:8]:
        说("  ❌ 解压缺 %s：%s" % (名[:8], 因))
    说("解压：新解 %d 件、沿用缓存 %d 件、缺 %d 件，用 %.1f 秒"
       % (解了, 跳了, len(缺), time.time() - t0))
    return 果, 缺


def 切段(文本):
    """把一份语料按段头切开：[{锚, 类, 时, 文}]，文保留原样（只去尾部空白）。"""
    段们 = []
    临 = None
    缓 = []
    for line in 文本.splitlines():
        m = SEG_RE.match(line)
        if m:
            if 临 is not None:
                段们.append({"锚": 临[0], "类": 临[1], "时": 临[2], "文": "\n".join(缓).strip()})
            临 = (m.group(1), m.group(2), m.group(3))
            缓 = []
        elif 临 is not None:
            缓.append(line)
    if 临 is not None:
        段们.append({"锚": 临[0], "类": 临[1], "时": 临[2], "文": "\n".join(缓).strip()})
    return 段们


def _同(a, b):
    return (a["类"], a["时"], a["文"]) == (b["类"], b["时"], b["文"])


def _时刻键(时):
    """段头时间折成可比的三元组 (有日, 天, 钟)。

    段头有两种写法：带日期的 'YYYY-MM-DD HH:MM:SS' 和老的纯时间 'HH:MM:SS'。
    直接拿字符串比会错：纯时间 "20:00:00" 在字典序上比 "2026-11-30 …" 还大，
    老段反而把带日期的新段顶掉（2026-12-03 全审第 37 步）。
    纯时间不知道是哪一天，按「比任何带日期的都旧」算——宁可多接一段，
    也不许拿没日期的旧段把带日期的新段顶掉。
    """
    s = (时 or "").strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})$", s)
    if m:
        return (1, m.group(1), m.group(2))
    m = re.match(r"^(\d{2}:\d{2}:\d{2})$", s)
    if m:
        return (0, "", m.group(1))
    return (0, "", s)


def _接(头, 尾):
    """把 尾 这几段按段头格式接到 头 文本后面。"""
    s = 头
    if not s.endswith("\n\n"):
        s = s.rstrip("\n") + "\n\n"
    for x in 尾:
        s += "## [%s] %s %s\n\n%s\n\n" % (x["锚"], x["类"], x["时"], x["文"])
    return s


def _锚们(段们):
    """(前缀, 最大序号)。认不出序号的返回 (前缀, 0)。"""
    if not 段们:
        return "", 0
    首 = 段们[0]["锚"]
    前 = 首.rsplit("-", 1)[0]
    mx = 0
    for x in 段们:
        a = x["锚"]
        if "-" in a:
            t = a.rsplit("-", 1)[1]
            if t.isdigit():
                mx = max(mx, int(t))
    return 前, mx


def 并入(源目录, 真目录, 只看=False):
    """把 源目录 里剥好的语料并进 真目录。返回人话一句。"""
    新增段 = 0
    新文件 = []
    接上 = []
    冲突 = []
    没动 = 0
    for p in sorted(源目录.glob("*.md")):
        新 = 切段(p.read_text(encoding="utf-8", errors="replace"))
        if not 新:
            continue
        真 = 真目录 / p.name
        if not 真.exists():
            新增段 += len(新)
            新文件.append("%s(%d)" % (p.name, len(新)))
            if not 只看:
                真目录.mkdir(parents=True, exist_ok=True)
                真.write_text(p.read_text(encoding="utf-8", errors="replace"),
                               encoding="utf-8", newline="\n")
            continue
        旧文 = 真.read_text(encoding="utf-8", errors="replace")
        旧 = 切段(旧文)
        k = min(len(旧), len(新))
        同 = k > 0 and all(_同(旧[i], 新[i]) for i in range(k))
        前, mx = _锚们(旧)
        if 同 and len(新) > len(旧):
            尾 = 新[len(旧):]
        elif 同:
            没动 += 1
            continue
        else:
            # 老段跟这次剥出来的对不上（判据变过／流的开头变过）：不整篇重写，
            # 只把「时间不早于老段最晚那一刻、正文老库里没有」的段接上去，序号接着老锚点排。
            # 2026-12-03 全审第 37 步修两处：
            #   一、同秒的新段也要进——最晚那一刻常是老段的最后一秒，同秒的新话原来被 > 挡掉；
            #   二、不能拿时间字符串直接比——老段没日期（纯 "HH:MM:SS"）时，
            #       "2026-…" 在字典序上可能比它小，新段永远接不上。这里走 _时刻键()。
            最晚键 = max([_时刻键(x["时"]) for x in 旧], default=(0, "", ""))
            有 = set(x["文"] for x in 旧)
            尾 = [x for x in 新
                 if _时刻键(x["时"]) >= 最晚键 and x["文"] not in 有]
            冲突.append("%s(老 %d 段／新 %d 段，只接 %d 段)"
                        % (p.name, len(旧), len(新), len(尾)))
        if not 尾:
            没动 += 1
            continue
        # 序号一律接着老锚点排，避免跟库里已有的锚点撞号。
        起 = mx + 1
        for i, x in enumerate(尾):
            x["锚"] = "%s-%03d" % (前 or x["锚"].rsplit("-", 1)[0], 起 + i)
        新增段 += len(尾)
        接上.append("%s+%d(到 %d)" % (p.name, len(尾), 起 + len(尾) - 1))
        if not 只看:
            真.write_text(_接(旧文, 尾), encoding="utf-8", newline="\n")
    人话 = ["并入：接上 %d 段、新会话 %d 个、没动 %d 个" % (新增段, len(新文件), 没动)]
    if 接上:
        人话.append("  接上：" + "、".join(接上[:12]) + ("…" if len(接上) > 12 else ""))
    if 新文件:
        人话.append("  新会话：" + "、".join(新文件[:12]) + ("…" if len(新文件) > 12 else ""))
    if 冲突:
        人话.append("  ⚠️ 老段跟这次剥出来的对不上的有 %d 份（只按时间和正文往后接）：%s"
                    % (len(冲突), "；".join(冲突[:6]) + ("…" if len(冲突) > 6 else "")))
    if 只看:
        人话.append("  （--只看：真语料一个字没动）")
    return "\n".join(人话)


def 跑(argv):
    只看 = "--只看" in argv
    不解压 = "--不解压" in argv
    # 2026-11-29 木木：「它可以生成，对不？就是说我可以不需要，但是我不能没有。」
    # 子代理语料默认不写；要的话一句 `--生成子代理`，剥会话收到同名开关后才落盘。
    生成子代理 = "--生成子代理" in argv
    间 = 提料间()
    收 = 间 / "raw"
    出 = 间 / "出"
    # 出目录整棵重来：剥出来的是这一次的全量，混进上一趟的残件会重复计入。
    # （2026-11-16 20:40 踩过：只清了顶层的账和报告，corpus 里上一趟那个残件被当成新会话。）
    shutil.rmtree(str(出), ignore_errors=True)
    os.makedirs(str(出), exist_ok=True)

    说("提料：会话日志根 %s" % 路径.会话())
    们 = 原始们()
    说("原始流 %d 件" % len(们))
    if not 们:
        说("❌ 一件原始流都没找到，没什么可提的：%s" % 路径.会话())
        return 1
    件们, 缺 = 解压们(们, 收, 不解压=不解压)
    if 缺:
        # 缺产物就不许往下走：剥会话拿到残缺的收目录仍会退 0，最后就成了「空料成功」。
        说("❌ 解压有 %d 件没拿到产物（停在这里，不往下剥）：" % len(缺))
        for 名, 因 in 缺[:8]:
            说("  %s：%s" % (名[:8], 因))
        if len(缺) > 8:
            说("  ……还有 %d 件" % (len(缺) - 8))
        return 1

    件 = 路径.剥会话器()
    if not 件.exists():
        说("❌ 剥会话那件不在：%s" % 件)
        return 1
    说("剥会话：%s" % 件.name)
    t0 = time.time()
    环 = dict(os.environ)
    # 2026-11-24：剥会话不再自己 insert 找路，环境得由起子进程这一边给（壳那套口径：
    # PYTHONPATH 三截）。少了这一句，子进程 import 不到 共用.册.归属。
    run = 路径.册().parent.parent
    三截 = [run / "模块", run, run.parent]
    旧 = 环.get("PYTHONPATH", "").strip()
    环["PYTHONPATH"] = os.pathsep.join([str(x) for x in 三截] + ([旧] if 旧 else []))
    环["PYTHONIOENCODING"] = "utf-8"
    cmd = [sys.executable, "-X", "utf8", str(件), str(收), str(出)]
    if 生成子代理:
        cmd.append("--生成子代理")
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=环)
    尾 = [x for x in (r.stdout or "").strip().splitlines() if x.strip()]
    说("剥会话退 %d（%.1f 秒）" % (r.returncode, time.time() - t0))
    for line in 尾[-6:]:
        说("  " + line)
    if r.returncode != 0:
        for line in (r.stderr or "").strip().splitlines()[-4:]:
            说("  " + line)
        return 3

    # 子代理语料默认不写。开了 --生成子代理：把这一趟剥到临时目录的那份整份搬回沙箱
    # （整批换名，等价于重生成；只动 subagent-corpus 这一棵，主语料一个字不碰）。
    # 2026-12-03 全审第 37 步修两处：
    #   一、--只看 是干跑，连子代理语料也不许清、不许写；
    #   二、原来是先删旧再逐个拷，拷到一半失败就只剩半批。现在先拷到同级临时目录，
    #       整批换名；换不上就把旧的挪回来——失败不留半批，也不丢旧的。
    if 生成子代理:
        子源 = 出 / "subagent-corpus"
        子真 = 路径.语料().parent / "subagent-corpus"
        if not 子源.is_dir():
            说("子代理语料：这一趟没有子代理段，没写")
        elif 只看:
            说("子代理语料：--只看，没动（这一趟可生成 %d 份 → %s）"
               % (len(list(子源.glob("*.md"))), 子真))
        else:
            子真.parent.mkdir(parents=True, exist_ok=True)
            临 = 子真.with_name(子真.name + ".new-tmp")
            旧名 = 子真.with_name(子真.name + ".old-tmp")
            # 上次换名中途断掉留下的摊子：旧的还在就先挪回正位，别把唯一一份删了。
            if not 子真.exists() and 旧名.exists():
                os.replace(str(旧名), str(子真))
            shutil.rmtree(str(临), ignore_errors=True)
            shutil.rmtree(str(旧名), ignore_errors=True)
            临.mkdir(parents=True)
            try:
                n = 0
                for p in sorted(子源.glob("*.md")):
                    shutil.copy2(p, 临 / p.name)
                    n += 1
                if 子真.exists():
                    os.replace(str(子真), str(旧名))
                os.replace(str(临), str(子真))
            except Exception:
                # 换名到一半失败：旧的先挪回来，临时批整棵扔掉，绝不留半批。
                shutil.rmtree(str(临), ignore_errors=True)
                if not 子真.exists() and 旧名.exists():
                    os.replace(str(旧名), str(子真))
                raise
            shutil.rmtree(str(旧名), ignore_errors=True)
            说("子代理语料：整批重生成 %d 份 → %s" % (n, 子真))

    语料 = 出 / "corpus"
    if not 语料.is_dir():
        说("❌ 剥完没见 corpus 目录：%s" % 语料)
        return 1
    说(并入(语料, 路径.语料(), 只看=只看))

    语料期 = 路径.语料()
    段们 = []
    for p in sorted(语料期.glob("*.md")):
        if p.name.startswith("ac") or re.match(r"^\d{4}-\d{2}-\d{2}\.md$", p.name):
            continue
        段们.extend(切段(p.read_text(encoding="utf-8", errors="replace")))
    对 = [x["时"] for x in 段们 if x["时"][:4] == "2026"]
    说("真语料里的对话段：%d 段，最晚一段 %s" % (len(段们), max(对) if 对 else "（空）"))
    return 0


if __name__ == "__main__":
    sys.exit(跑(sys.argv[1:]))
