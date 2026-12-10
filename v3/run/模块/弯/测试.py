# coding: utf-8
"""弯写侧单模块测试：搬段 / 写玻璃 / 空槽 / 兜底。

判据照 弯管.py 自己那组跨轴夹具（2026-11-14 前在文件尾部，约 :1400-1470）原样重跑，
只是这次落点是册里的 弯.mirror_write / move_note / gaps 等函数，走 共用.调() 的名字。

跑法（工作区根下，或者 cwd 在 v3）：
  $env:PYTHONIOENCODING='utf-8'
  $env:PYTHONPATH='<v3>\\run'
  python <v3>\\run\\模块\\弯\\测试.py

玻璃 / 归属账 / 超线账全部指到 tempfile.mkdtemp 里（ERXIA_GLASS / ERXIA_LINE，
归属账走 path 参数），不碰真账。差一条就退 1。
"""
import datetime
import json
import os
import shutil
import sys
import tempfile

from 共用.册 import 弯
from 共用.册 import 键 as K
import 共用

错 = []
过 = [0]


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 对(名, 条件, 值=""):
    if 条件:
        过[0] += 1
    else:
        错.append("%s：%r" % (名, 值))


tmp = tempfile.mkdtemp(prefix="弯写侧-")
旧环境 = {k: os.environ.get(k) for k in ("ERXIA_GLASS", "ERXIA_LINE", "ERXIA_MOVE")}
try:
    os.environ["ERXIA_GLASS"] = os.path.join(tmp, "玻璃.jsonl")
    os.environ.pop("ERXIA_LINE", None)
    os.environ.pop("ERXIA_MOVE", None)

    # ---------------------------------------------------------------- 搬段 / 归属账
    mp = os.path.join(tmp, "归属.jsonl")
    段, a, b = 共用.调("搬段", "2026-11-08", "23:50", "00:40")
    核("搬段-段名", 段, "23:50-00:40")
    核("搬段-起点数轴", a, K.point("2026-11-08", "23:50"))
    核("搬段-止点落到次日", b, K.point("2026-11-09", "00:40"))
    核("搬段-认不出回空", 共用.调("搬段", "不是天", "23:50", "00:40"), ("", None, None))
    等段, 等起, 等止 = 共用.调("搬段", "2026-11-08", "09:15", "09:15")
    对("搬段-等时分段是 0 分钟、不翻日",
       (等段, 等起, 等止 - 等起) == ("09:15-09:15", K.point("2026-11-08", "09:15"), 0),
       (等段, 等起, 等止, 等止 - 等起))

    page_dir = os.path.join(tmp, "记忆", "2026-11-08", "23.50-00.40")
    os.makedirs(page_dir, exist_ok=True)
    with open(os.path.join(page_dir, "23.50-00.40-对话.md"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("# 2026-11-08 23:50–2026-11-09 00:40 · 会话 aef2fa70\n\n"
                 "[打] = 键盘打的。\n\n**木木 [23:50]**\n\n聊到第二天了\n")

    e = 共用.调("搬注", "2026-11-08", "2026-11-09", "23:50-00:40", 10, 40,
                sid="aef2fa70", key="2026-11-08|aef2fa70|23:50-00:40",
                pages=page_dir, path=mp)
    对("搬注-一笔落盘、起止连成一条数轴",
       bool(e) and e.get("start_point") == K.point("2026-11-08", "23:50")
       and e.get("end_point") == K.point("2026-11-09", "00:40"), e)
    核("搬注-同一笔不重记",
       共用.调("搬注", "2026-11-08", "2026-11-09", "23:50-00:40", 10, 40,
               sid="aef2fa70", path=mp), None)
    核("搬注-段认不出回 None",
       共用.调("搬注", "2026-11-08", "2026-11-09", "不是段", 10, 40, sid="x", path=mp), None)
    核("公交车-起点日查得到", len(共用.调("搬行", path=mp, day="2026-11-08")), 1)
    核("公交车-归属日查得到", len(共用.调("搬行", path=mp, day="2026-11-09")), 1)
    核("搬进-落在空档里的那一笔", len(共用.调("搬进", K.point("2026-11-08", "23:55"), K.point("2026-11-09", "00:10"), rows=[e])), 1)
    片 = 共用.调("搬片", e)
    对("搬片-被划走那天只占 10 分钟",
       bool(片) and 片[1] - 片[0] == 10 and 片[0] == K.point("2026-11-08", "23:50"), 片)

    # ---------------------------------------------------------------- 写玻璃（双面镜）
    前 = 共用.调("玻璃写", {})
    核("玻璃写-没给归属笔就空手回", (前.get("写了几笔"), 前.get("错")), (0, []))

    结果 = 共用.调("玻璃写", e)
    对("玻璃写-两天各一笔", 结果.get("写了几笔") == 2 and not 结果.get("错"), 结果)
    mpath = 结果.get("路径")
    with open(os.environ["ERXIA_GLASS"], "r", encoding="utf-8") as fh:
        玻璃 = [json.loads(x) for x in fh if x.strip()]
    镜 = [r for r in 玻璃 if r.get("类型") == "跨轴归入" and r.get("段") == "23:50-00:40"]
    核("跨轴镜像不再立文件：两天各一笔玻璃",
       sorted(r.get("天") for r in 镜), ["2026-11-08", "2026-11-09"])
    对("跨轴镜像：真目录里没有 -镜像.md",
       not os.path.exists(os.path.join(tmp, "记忆", "2026-11-08", "23.50-00.40-镜像.md"))
       and not os.path.exists(os.path.join(tmp, "记忆", "2026-11-09", "23.50-00.40-镜像.md")),
       mpath)
    对("玻璃那笔：页键/归属日/原文绝对目录/多几分钟/正文只一份 都齐",
       all(r.get("页键") == "2026-11-08|aef2fa70|23:50-00:40"
           and r.get("归属日") == "2026-11-09"
           and page_dir in str(r.get("原文在"))
           and "多 30 分钟" in r.get("新行", "")
           and "正文只一份" in r.get("新行", "") for r in 镜), 镜[:1])
    对("玻璃那笔：三件套都看得到、拿不走", all(r.get("三层") == ["对话", "思考", "接力"] for r in 镜), 镜[:1])
    for _d, _对面 in (("2026-11-08", "2026-11-09"), ("2026-11-09", "2026-11-08")):
        一 = 共用.调("玻璃映射", day=_d, span="23:50-00:40")
        对("双面镜：%s 这边能看到对面 %s" % (_d, _对面),
           len(一) == 1 and 一[0].get("对面") == _对面
           and "正文只一份" in 一[0].get("新行", "")
           and os.path.isdir(str(一[0].get("原文在"))), 一[:1])
    重 = 共用.调("玻璃写", e)
    核("同一段重跑不重复记玻璃（新增 0 笔）", 重.get("写了几笔"), 0)
    核("同一段重跑不重复记玻璃（还是 2 行）",
       len([x for x in open(os.environ["ERXIA_GLASS"], encoding="utf-8") if x.strip()]), 2)
    对("玻璃只给指向、不给正文：没有段头缩略、没有对话原文",
       all("段头缩略" not in json.dumps(r, ensure_ascii=False)
           and "做了什么：" not in str(r.get("新行", ""))
           and os.path.isdir(str(r.get("原文在"))) for r in 镜), 镜[:1])

    # ---------------------------------------------------------------- 玻璃坏行：不许整份当空
    坏p = os.path.join(tmp, "玻璃-坏行.jsonl")
    好条 = [r for r in 镜 if str(r.get("天")) == "2026-11-08"][0]
    with open(坏p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(好条, ensure_ascii=False) + "\n")
        fh.write("{这一行不是 JSON\n")
    os.environ["ERXIA_GLASS"] = 坏p
    读坏 = 共用.调("玻璃映射", day="2026-11-08", span="23:50-00:40")
    对("玻璃映射-一条坏行不把整份读成空",
       len(读坏) == 1 and 读坏[0].get("天") == "2026-11-08", 读坏)
    对("玻璃映射-坏行计数并报出来",
       any("1 行读不动" in w for w in getattr(读坏, "warn", [])), getattr(读坏, "warn", []))
    坏前 = open(坏p, encoding="utf-8").read()
    写坏 = 共用.调("玻璃写", e)
    对("玻璃写-读坏不许当空再追加",
       (写坏.get("写了几笔"), bool(写坏.get("错")),
        open(坏p, encoding="utf-8").read() == 坏前) == (0, True, True), 写坏)

    # ---------------------------------------------------------------- 轴头行
    head = 共用.调("轴头行", "2026-11-09", path=mp)
    对("轴顶：归属那天的头上写着跨轴归入、原文在哪",
       any("跨轴归入 23:50-00:40" in x and page_dir in x for x in head), head)
    对("轴顶：被划走那天的头上写着划出",
       any("划出 23:50-00:40" in x for x in 共用.调("轴头行", "2026-11-08", path=mp)), "")

    # ---------------------------------------------------------------- 空槽
    items = [{"day": "2026-11-08", "line": "- 21:00-22:00 [aef2fa70] 做了什么：前"},
             {"day": "2026-11-09", "line": "- 23:50-00:40 [aef2fa70] 做了什么：跨轴归入"},
             {"day": "2026-11-09", "line": "- 01:00-02:00 [aef2fa70] 做了什么：后"}]
    gm = 共用.调("数空档", items, bent={}, moved=共用.调("搬行", path=mp))
    对("归属：划进来的那行按账上的坐标摆回原点，不多算 24 小时",
       all(g["minutes"] < 200 for g in gm),
       [(g["from"], g["to"], g["minutes"]) for g in gm])
    对("归属：槽里这一笔记「程序」，带 owner_day 和 key",
       any(g["owner_day"] == "2026-11-09"
           and g["key"] == "2026-11-08|aef2fa70|23:50-00:40" for g in gm), gm)
    对("归属：say 说清整段归哪根轴、那边多几分钟、不是漏记、顺着键能调回来",
       any("整段归 2026-11-09 的轴" in g["say"] and "多 30 分钟" in g["say"]
           and "不是漏记" in g["say"] and "2026-11-08|aef2fa70|23:50-00:40" in g["say"]
           for g in gm), [g["say"] for g in gm])
    对("归属：被划走那天缺的那一块单独报一条存根（10 分钟）",
       any(g.get("stub") and g["minutes"] == 10 and g["owner_day"] == "2026-11-09"
           for g in gm), gm)
    对("归属：没有归属账时一条归属账都不多报",
       not any(g.get("stub") or g["owner_day"]
               for g in 共用.调("数空档", items, bent={}, moved=[])), "")

    # ---------------------------------------------------------------- 兜底 / 重叠 / 超线
    起, 止, 说 = 共用.调("垫时间", datetime.datetime(2026, 11, 8, 23, 50, 37),
                        datetime.datetime(2026, 11, 9, 0, 40))
    核("垫时间-起点取第一条消息", 起, "23:50")
    核("垫时间-止点让到下一段前 1 分钟", 止, "00:39")
    对("垫时间-说明里写清留了多少空余", "留 1 分钟空余" in 说, 说)
    冲 = 共用.调("垫时间", datetime.datetime(2026, 11, 8, 23, 59),
                datetime.datetime(2026, 11, 9, 0, 0))
    对("垫时间-挤到没有空余就喊冲突、不硬切", "冲突" in 冲[2] and 冲[1] == "", 冲)
    核("垫时间-认不出就不兜", 共用.调("垫时间", "不是时间")[0], "")
    对("看重叠-首尾撞在同一分钟也算重叠",
       共用.调("看重叠", "10:00", "11:00", "11:00", "12:00"), True)
    核("看重叠-错开一分钟就不算", 共用.调("看重叠", "10:00", "11:00", "11:01", "12:00"), False)
    核("看重叠-认不出就不判", 共用.调("看重叠", "x", "11:00", "11:01", "12:00"), False)

    lp = os.path.join(tmp, "超线.jsonl")
    超 = 共用.调("跨行注", "2026-11-08", "aef2fa70", "23:50-00:40", 90,
                page_key="2026-11-08|aef2fa70|23:50-00:40", path=lp,
                detail={"breaks": 1, "minutes": 75})
    对("跨行注-90 分钟记一笔「超线」、带上断开次数",
       bool(超) and 超.get("kind") == "超线" and 超.get("breaks") == 1
       and os.path.isfile(lp), 超)
    核("跨行注-30 分钟不记", 共用.调("跨行注", "2026-11-08", "x", "a-b", 30, path=lp), None)
    核("跨行注-130 分钟归判弯、不记", 共用.调("跨行注", "2026-11-08", "x", "a-b", 130, path=lp), None)

    # ---------------------------------------------------------------- 册自己的闸
    源 = open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "共用", "册", "弯.py"), encoding="utf-8").read()
    核("册-不打印", 源.count("print("), 0)
    核("册-不 sys.exit", 源.count("sys.exit"), 0)
    核("册-不起子进程", 源.count("subprocess"), 0)
    核("册-不 import config", 源.count("import config"), 0)
    for 名 in ("玻璃写", "搬段", "搬行", "搬片", "搬注", "搬进", "跨行注",
               "轴头行", "垫时间", "看重叠", "数空档"):
        核("注册-%s" % 名, 共用.有(名), True)
finally:
    for k, v in 旧环境.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    shutil.rmtree(tmp, ignore_errors=True)

print("共 %d 项：过 %d、不过 %d，退 %d"
      % (过[0] + len(错), 过[0], len(错), 1 if 错 else 0))
for x in 错:
    print("  -", x)
print("合计：过 %d 败 %d" % (过[0], len(错)))
sys.exit(1 if 错 else 0)
