# coding: utf-8
"""推翻判据的回归测试：三条路同一套「是不是同一段话」，片段引用不算推翻。

2026-12-03 写，对的是全审第 37 步第 44 条：
  一、锚点直查 / 漂移兜底 / 检索出口 三处原来两套口径（包含 vs 起头），
      「新段只引用了旧话一截」会被当成旧结论清掉；现在都走 _同一段（归一化后整段起头）。
  二、append 写指纹改成归一化后取 12 字，跟比对口径同一套。
只造临时库和临时登记表，不读写真库、真登记表。

跑法（cwd 随便）：
    python .dsh-switchman\\v3\\run\\共用\\册\\测试_推翻.py
"""
import importlib
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)
推翻 = importlib.import_module("共用.册.推翻")

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


临时 = Path(tempfile.mkdtemp(prefix="推翻-"))
库 = 临时 / "t.db"
表 = 临时 / "supersede.json"
表2 = 临时 / "supersede-append.json"

con = sqlite3.connect(str(库))
con.execute("CREATE TABLE segments (anchor TEXT PRIMARY KEY, sid TEXT, text TEXT)")
con.executemany("INSERT INTO segments VALUES (?,?,?)", [
    ("old-001", "sidA", "稳定层七十七段，现在就是这样。"),
    ("cite-003", "sidC", "你之前说「稳定层七十七段」，现在改成七十八段了。"),
    ("drift-010", "sidD", "漂移后的旧话，正文接着写。"),
    ("pre-011", "sidE", "先垫一句，漂移片段在后面。"),
    ("ap-100", "sidZ", "  ABC  稳定层七十七段，正文很长。"),
    ("ap-101", "sidZ", "稳定层七十八段。"),
])
con.commit()
con.close()

# ---- A. 判据本身：整段起头才算同一段 ----
核("起头命中", 推翻._同一段("稳定层七十七段，现在就是这样。", "稳定层七十七段"), True)
核("中间引用不算",
   推翻._同一段("你之前说「稳定层七十七段」，现在改成七十八段了。", "稳定层七十七段"), False)
核("归一化后起头也算", 推翻._同一段("  稳定层七十七段\n后面", " 稳定层七十七段 "), True)
核("空指纹不算", 推翻._同一段("随便什么", ""), False)

# ---- B. 锚点直查 / 漂移兜底 ----
条目 = [
    {"old": "old-001", "old_head": "稳定层七十七段", "old_sid": "sidA"},
    {"old": "cite-003", "old_head": "稳定层七十七段", "old_sid": "sidC"},
    {"old": "丢了-999", "old_head": "漂移后的旧话", "old_sid": "sidD"},
    {"old": "丢了-998", "old_head": "漂移片段", "old_sid": "sidE"},
]
db = sqlite3.connect(str(库))
mapping, stale, lost = 推翻._resolve_now(条目, db)
db.close()
核("锚点直查认出真旧段", mapping.get("old-001", {}).get("old"), "old-001")
核("同锚只带片段引用不认",
   "cite-003" not in mapping and any(x["old"] == "cite-003" for x in lost), True)
核("漂移兜底按起头认回",
   "drift-010" in mapping and bool(mapping["drift-010"].get("drifted")), True)
核("漂移兜底不认中间片段",
   all(x["old"] != "丢了-998" for x in mapping.values())
   and any(x["old"] == "丢了-998" for x in lost), True)

# ---- C. 出口 + 三路同口径（真 registry + 真 DB，只换路径） ----
表.write_text(json.dumps({"version": 1, "entries": 条目}, ensure_ascii=False),
             encoding="utf-8")
原表, 原库 = 推翻.路径.推翻表, 推翻.路径.库当前
推翻.路径.推翻表 = lambda: 表
推翻.路径.库当前 = lambda: 库
try:
    推翻._CACHE.update({"key": None, "map": {}, "stale": {}})
    segs = [
        {"anchor": "old-001", "text": "稳定层七十七段，现在就是这样。"},
        {"anchor": "drift-010", "text": "漂移后的旧话，正文接着写。"},
        {"anchor": "cite-003", "text": "你之前说「稳定层七十七段」，现在改成七十八段了。"},
        {"anchor": "pre-011", "text": "先垫一句，漂移片段在后面。"},
        {"anchor": "other-500", "text": "跟推翻无关的一段。"},
    ]
    rep = {}
    留 = {x["anchor"] for x in 推翻.filter_segs(segs, rep)}
    核("真旧段被滤", "old-001" not in 留, True)
    核("漂移认回的旧段也被滤", "drift-010" not in 留, True)
    核("片段引用的新段不被滤", "cite-003" in 留, True)
    核("中间带旧话的新段不被滤", "pre-011" in 留, True)
    核("无关段不被滤", "other-500" in 留, True)
    核("记账只算两条真旧",
       (rep.get("n_dropped"), rep.get("n_in"), rep.get("n_out")), (2, 5, 3))

    # 出口单独核：调用方给的正文只是中间引用时，必须放行并报「疑似」
    原resolve = 推翻._resolve
    推翻._resolve = lambda path=None: (
        {"x-1": {"old": "x-1", "old_head": "稳定层七十七段", "new": "", "why": ""}},
        {"warn": [], "stale": [], "lost": [], "fp_hit": 0})
    try:
        rep2 = {}
        留2 = [x["anchor"] for x in 推翻.filter_segs(
            [{"anchor": "x-1", "text": "你之前说「稳定层七十七段」，现在改了。"}], rep2)]
        核("出口对中间引用放行", 留2, ["x-1"])
        核("出口把这次放行记成疑似", bool(rep2.get("suspect")), True)
        rep3 = {}
        留3 = list(推翻.filter_segs(
            [{"anchor": "x-1", "text": "稳定层七十七段，现在就是这样。"}], rep3))
        核("出口对起头命中的照滤", (留3, rep3.get("n_dropped")), ([], 1))
    finally:
        推翻._resolve = 原resolve
finally:
    推翻.路径.推翻表, 推翻.路径.库当前 = 原表, 原库

# ---- D. append 写指纹：归一化后取 12 字 ----
推翻.路径.库当前 = lambda: 库
try:
    e = 推翻.append("ap-100", "ap-101", "测试指纹", path=表2)
finally:
    推翻.路径.库当前 = 原库
要 = 推翻._norm("  ABC  稳定层七十七段，正文很长。")[:推翻.HEAD_CHARS]
核("append 存的指纹是归一化后的 12 字", e.get("old_head"), 要)
核("指纹不以空白起头", not e.get("old_head", " ")[:1].isspace(), True)

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
