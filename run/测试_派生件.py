# -*- coding: utf-8 -*-
"""派生件（事标题 / 自述句）的自测：补缺、幂等、不覆盖手改、判不清停手。

跑法（工作区根下，解释器用 voice\\.venv 那个）：
  .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\run\\测试_派生件.py

所有假语料、假事表、假自述句、备份目录都造在 tempfile.mkdtemp 里；
生产的 topics.md / selfdesc.json / 备份树一个字节不碰。
"""
import importlib.util
import json
import os
import sys
import tempfile

开关 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # …\\.dsh-switchman
for _p in (os.path.join(开关, "v3"), os.path.join(开关, "v3", "run")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

过 = [0]
错 = []


def 核(名, 得, 应):
    if 得 == 应:
        过[0] += 1
        return True
    错.append("%s：得到 %r，应为 %r" % (名, 得, 应))
    return False


def 含(名, 文, 词):
    核(名, 词 in (文 or ""), True)


def _载(名, 路):
    spec = importlib.util.spec_from_file_location(名, 路)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


from 共用.册 import 派生件  # noqa: E402 —— 包内相对 import 只有按包导入才成立

派生 = 派生件
临时 = tempfile.mkdtemp(prefix="派生件-测-")
语料 = os.path.join(临时, "corpus")
os.makedirs(语料, exist_ok=True)
备份 = os.path.join(临时, "backups")

长文 = "这是一段用来测派生件的正文，讲清楚一件事的来龙去脉。" * 10
短文 = "太短，不配自述。"


def 写语料(名, sid, 标题, 日, 段们):
    行 = ["# %s | %s | %s 10:00\n\n" % (sid, 标题, 日)]
    for i, (类, 文) in enumerate(段们, start=1):
        行.append("## [%s-%03d] %s %s 10:%02d:00\n\n%s\n\n" % (sid, i, 类, 日, i, 文))
    with open(os.path.join(语料, 名 + ".md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(行))


# ── 一、事标题：两本都没人写时补齐，重跑幂等 ─────────────────────────────
写语料("aaaa1111", "aaaa1111", "会话甲", "2026-11-27",
       [("木木", 长文), ("二夏", 长文)])
写语料("bbbb2222", "bbbb2222", "会话乙", "2026-11-28",
       [("木木", 短文), ("二夏", 长文)])
事p = os.path.join(临时, "topics.md")

果1 = 派生.生成事表(语料目录=语料, 事表=事p, 备份目录=备份)
核("事表·第一次补 2 条", (果1["成"], 果1["新增"], 果1["延伸"]), (True, 2, 0))
含("事表·覆盖到最新一天", 果1.get("覆盖到") or "", "2026-11-28")
文1 = open(事p, encoding="utf-8").read()
含("事表·新会话有会话头和区间", 文1, "会话 aaaa1111\n1. 会话甲 ｜ aaaa1111-001-aaaa1111-002")
核("事表·第一次从无到有不留空备份", 果1.get("备份") or "", "")

果2 = 派生.生成事表(语料目录=语料, 事表=事p, 备份目录=备份)
文2 = open(事p, encoding="utf-8").read()
核("事表·重跑不新增", (果2["成"], 果2["新增"], 果2["延伸"]), (True, 0, 0))
核("事表·重跑一个字节不动", 文2, 文1)

# ── 二、事标题：只接尾巴，手写的那几条原样保留 ───────────────────────────
写语料("cccc3333", "cccc3333", "会话丙", "2026-11-29",
       [("木木", 长文), ("二夏", 长文), ("木木", 长文), ("二夏", 长文)])
手写 = ("# 会话「事」切分\n\n会话 cccc3333\n"
        "1. 手写第一条 ｜ cccc3333-001-cccc3333-001\n"
        "2. 手写第二条 ｜ cccc3333-002-cccc3333-002\n")
手p = os.path.join(临时, "手写topics.md")
open(手p, "w", encoding="utf-8", newline="\n").write(手写)
果3 = 派生.生成事表(语料目录=语料, 事表=手p, 备份目录=备份)
文3 = open(手p, encoding="utf-8").read()
核("事表·只接未覆盖的尾巴（另两本新会话照补）",
   (果3["成"], 果3["新增"], 果3["延伸"]), (True, 2, 1))
核("事表·改前留了一份", os.path.isfile(果3.get("备份") or ""), True)
含("事表·手写两条一字不改", 文3, 手写.rstrip("\n"))
含("事表·尾巴从第 3 段起", 文3, "3. ")
含("事表·尾巴终于第 4 段", 文3, "cccc3333-003-cccc3333-004")

# ── 三、事标题：这一本断号只停这一本；整份读不动才整趟停手 ───────────────
坏 = ("# 会话「事」切分\n\n会话 cccc3333\n"
      "1. 断号一 ｜ cccc3333-001-cccc3333-002\n"
      "2. 断号二 ｜ cccc3333-004-cccc3333-005\n")
坏p = os.path.join(临时, "坏topics.md")
open(坏p, "w", encoding="utf-8", newline="\n").write(坏)
果4 = 派生.生成事表(语料目录=语料, 事表=坏p, 备份目录=备份)
文4 = open(坏p, encoding="utf-8").read()
核("事表·断号只停这一本，新会话照补", (果4["成"], 果4["新增"], 果4["延伸"]), (True, 2, 0))
核("事表·断号那本尾巴没动", 文4.count(" cccc3333-"), 2)
含("事表·断号报出来", 果4["话"], "断号")

坏2 = "1. 没有区间 ｜ 这里没有会话号\n"
坏2p = os.path.join(临时, "认不出topics.md")
open(坏2p, "w", encoding="utf-8", newline="\n").write(坏2)
前 = open(坏2p, "rb").read()
果4b = 派生.生成事表(语料目录=语料, 事表=坏2p, 备份目录=备份)
核("事表·有条目认不出区间，整趟不写", (果4b["成"], 果4b["新增"]), (False, 0))
核("事表·整趟停手一个字节不动", open(坏2p, "rb").read(), 前)

# ── 四、自述句：只补长段，手写的一条原样保留，重跑幂等 ───────────────────
述p = os.path.join(临时, "selfdesc.json")
json.dump({"aaaa1111-001": "手工写的，不许动"}, open(述p, "w", encoding="utf-8"),
          ensure_ascii=False)
果5 = 派生.生成自述(语料目录=语料, 自述表=述p, 备份目录=备份)
表5 = json.load(open(述p, encoding="utf-8"))
核("自述·没有可补时的成", 果5["成"], True)
核("自述·锚在但源文首句变了要重算", 表5.get("aaaa1111-001"), 派生._首句(长文))
核("自述·重算过的备份路径不是空串", bool(果5.get("备份")), True)
核("自述·重算过的备份文件真在", os.path.isfile(果5.get("备份") or ""), True)
核("自述·长段补上、短段不配", ("bbbb2222-002" in 表5, "bbbb2222-001" in 表5), (True, False))
核("自述·补的句不是空的", bool(表5.get("aaaa1111-002")), True)

文5 = open(述p, encoding="utf-8").read()
果6 = 派生.生成自述(语料目录=语料, 自述表=述p, 备份目录=备份)
核("自述·重跑不新增", (果6["成"], 果6["新增"]), (True, 0))
核("自述·重跑一个字节不动", open(述p, encoding="utf-8").read(), 文5)

# ── 五、自述句：表读坏，判不清停手、不覆盖 ───────────────────────────────
坏述p = os.path.join(临时, "坏selfdesc.json")
open(坏述p, "w", encoding="utf-8").write("[]\n")
前2 = open(坏述p, "rb").read()
果7 = 派生.生成自述(语料目录=语料, 自述表=坏述p, 备份目录=备份)
核("自述·顶层不是对象判不清", (果7["成"], 果7["新增"]), (False, 0))
核("自述·判不清一个字节不动", open(坏述p, "rb").read(), 前2)

# ── 六、事标题：断号那一本整本不接（不拿「最大 b + 1」把断号盖过去）──────
断语料 = os.path.join(临时, "断号语料")
os.makedirs(断语料, exist_ok=True)
断行 = ["# dddd4444 | 断号会话 | 2026-11-30 10:00\n\n"]
for i in range(1, 11):
    断行.append("## [dddd4444-%03d] 木木 2026-11-30 10:%02d:00\n\n%s\n\n"
                % (i, i, "这是一段够长的正文，用来把断号那一本接不接讲清楚。" * 8))
open(os.path.join(断语料, "dddd4444.md"), "w", encoding="utf-8", newline="\n").write("".join(断行))
断p = os.path.join(临时, "断号topics.md")
open(断p, "w", encoding="utf-8", newline="\n").write(
    "# 会话「事」切分\n\n会话 dddd4444\n"
    "1. 到二 ｜ dddd4444-001-dddd4444-002\n"
    "2. 到五 ｜ dddd4444-004-dddd4444-005\n")
断前 = open(断p, "rb").read()
果断 = 派生.生成事表(语料目录=断语料, 事表=断p, 备份目录=备份)
核("事表·断号那一本不接尾巴", (果断["成"], 果断["新增"], 果断["延伸"]), (True, 0, 0))
核("事表·断号那一本一个字节不动", open(断p, "rb").read(), 断前)
含("事表·断号报出来、说清这一本不动", 果断["话"], "断号")

# ── 七、语料有源读不动：计数、点名、不许报「全成」──────────────────────
漏语料 = os.path.join(临时, "漏语料")
os.makedirs(漏语料, exist_ok=True)
open(os.path.join(漏语料, "eeee5555.md"), "w", encoding="utf-8", newline="\n").write(
    "# eeee5555 | 能读的 | 2026-11-30 11:00\n\n"
    "## [eeee5555-001] 木木 2026-11-30 11:00:00\n\n%s\n" % 长文)
os.makedirs(os.path.join(漏语料, "坏掉.md"))          # glob 收得到，read_text 抛 OSError
漏p = os.path.join(临时, "漏topics.md")
果漏 = 派生.生成事表(语料目录=漏语料, 事表=漏p, 备份目录=备份)
核("事表·漏源不许报全成", 果漏["成"], False)
核("事表·漏源计数", len(果漏.get("漏") or []), 1)
核("事表·能读的那本照写", 果漏["新增"], 1)
含("事表·漏源点名", 果漏["话"], "坏掉.md")
含("事表·漏源说清不算全成", 果漏["话"], "不算全成")
果漏述 = 派生.生成自述(语料目录=漏语料, 自述表=os.path.join(临时, "漏selfdesc.json"),
                      备份目录=备份, 干跑=True)
核("自述·漏源不许报全成", 果漏述["成"], False)
核("自述·漏源计数", len(果漏述.get("漏") or []), 1)
含("自述·漏源说清不算全成", 果漏述["话"], "不算全成")

# ── 八、自述：新表第一次写，备份栏也得给个实话，不许回空串 ─────────────
新述p = os.path.join(临时, "新selfdesc.json")
果新 = 派生.生成自述(语料目录=语料, 自述表=新述p, 备份目录=备份)
核("自述·第一次写照实报成", 果新["成"], True)
核("自述·新文件备份栏不是空串", bool(str(果新.get("备份") or "").strip()), True)
核("自述·新文件备份栏说明没旧件", "没有旧件" in str(果新.get("备份") or ""), True)

print("派生件测试 共 %d 项：过 %d、不过 %d，退 %d"
      % (过[0] + len(错), 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
print("合计：过 %d 败 %d" % (过[0], len(错)))
sys.exit(1 if 错 else 0)
