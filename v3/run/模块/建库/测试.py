# coding: utf-8
"""建库夹具：重建失败时旧索引必须一个字节不动（2026-11-30 外审第 10 步第 1 条）。

只碰 tempfile；DB_INDEX、ERXIA_SANDBOX 都指到临时树，真库/真语料一个字节不碰。
跑法（PYTHONPATH 指到 .dsh-switchman\\v3\\run，跟其他模块的夹具一样，不许自己改 sys.path）：
    python .dsh-switchman\\v3\\run\\模块\\建库\\测试.py
退码：0 全过 / 1 有不过（每条不过都印原因）。
"""
import contextlib
import hashlib
import io
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import 共用  # noqa: E402
from 模块 import 建库  # noqa: E402

过 = 0
不过 = []


def 核(名, 条件, 因=""):
    global 过
    if 条件:
        过 += 1
    else:
        不过.append("%s%s" % (名, ("：" + 因) if 因 else ""))


def 验段身份():
    """段身份公式（2026-12-01 木木定）：页键 + 段起点；认不到页才兜底，且带 v1: 前缀。"""
    from 共用.册 import 段表
    k = 段表.页键("2026-12-01", "07.54-10.40", "aef2fa70")
    核("页键形状 = 天|页号|起止", k == "2026-12-01|aef2fa70|07:54-10:40", k)
    核("正路 uid = 页键@段起点",
       段表.段身份(k, "2026-12-01 09:05:10") == "2026-12-01|aef2fa70|07:54-10:40@09:05:10")
    核("同页不同起点 → uid 不同",
       段表.段身份(k, "2026-12-01 09:05:10") != 段表.段身份(k, "2026-12-01 09:06:10"))
    核("正文看起来一样也不影响：uid 只看页键和时刻",
       段表.段身份(k, "2026-12-01 09:05:10") == 段表.段身份(k, "2026-12-01 09:05:10"))
    核("兜底身份带 v1: 前缀",
       段表.兜底身份("aef2fa70", "stderr").startswith("v1:aef2fa70#"))
    核("自检：段时刻在页起止内 → 装得下",
       段表.段页装得下(k, "2026-12-01 09:05:10") is True)
    核("自检：段时刻在页起止外 → 认错了",
       段表.段页装得下(k, "2026-12-01 19:05:10") is False)
    跨 = 段表.页键("2026-11-30", "23.44-07.53", "aef2fa70")
    核("跨零点页：次日凌晨装得下",
       段表.段页装得下(跨, "2026-12-01 01:20:00") is True)
    核("跨零点页：过了页止就装不下",
       段表.段页装得下(跨, "2026-12-01 08:00:00") is False)


def _段(锚, sid, 正文, 时刻, 页键):
    return {"anchor": 锚, "sid": sid, "kind": "主", "time": 时刻,
            "fname": "测试.md", "line": 1, "text": 正文, "page_key": 页键}


def 验撞号与越界页键():
    """2026-12-02 外审复验：同页同秒撞号用正文尾缀消歧；越界页键不许落进 page_key 列。"""
    from 共用.册 import 段表, 存储
    k = 段表.页键("2026-12-01", "07.54-10.40", "aef2fa70")
    甲 = _段("2026-12-01-001", "aef2fa70", "同秒甲：先说的这一句", "2026-12-01 09:05:10", k)
    乙 = _段("2026-12-01-002", "aef2fa70", "同秒乙：后说的那一句", "2026-12-01 09:05:10", k)
    丙 = _段("2026-12-01-003", "aef2fa70", "同页别秒的第三段", "2026-12-01 09:06:10", k)

    行们, _f, _d, 账 = 建库._打包([甲, 乙])
    甲号, 乙号 = 行们[0][11], 行们[1][11]
    底 = 段表.段身份(k, 甲["time"])
    核("撞号-两段正文不同 → uid 不同", 甲号 != 乙号, "%r / %r" % (甲号, 乙号))
    核("撞号-两段都带正文尾缀",
       (甲号, 乙号) == (
           "%s~%s" % (底, hashlib.sha1(甲["text"].encode("utf-8")).hexdigest()[:6]),
           "%s~%s" % (底, hashlib.sha1(乙["text"].encode("utf-8")).hexdigest()[:6])),
       "%r / %r" % (甲号, 乙号))
    核("撞号-计数照旧（一组两段算 1）",
       (账["撞"], 账["撞未消"]) == (1, 0), (账["撞"], 账["撞未消"]))

    行们3, _f3, _d3, _账3 = 建库._打包([甲, 乙, 丙])
    号3 = {r[0]: r[11] for r in 行们3}
    核("撞号组不受同页别的段影响",
       (号3[甲["anchor"]], 号3[乙["anchor"]]) == (甲号, 乙号),
       (号3[甲["anchor"]], 号3[乙["anchor"]]))
    丙号 = 号3[丙["anchor"]]
    核("没撞的那段名字就是基础形", 丙号 == 段表.段身份(k, 丙["time"]), 丙号)

    # 删掉同页别的一段（连同秒那组里的甲也删掉），剩下的丙号必须逐字不变。
    行删, _f5, _d5, _账5 = 建库._打包([乙, 丙])
    核("删掉同页别的一段-剩下那段 UID 逐字不变", 行删[1][11] == 丙号, 行删[1][11])

    # 落库后 by_ref 各自取得回自己（存储.py 的 LIMIT 1 不能被同一个 UID 骗过去）
    with tempfile.TemporaryDirectory(prefix="建库-撞号-") as tmp:
        库路 = os.path.join(tmp, "v3.db")
        con = sqlite3.connect(库路)
        con.execute("CREATE TABLE segments(anchor TEXT PRIMARY KEY, sid TEXT, n INTEGER, kind TEXT, "
                    "time TEXT, fname TEXT, line INTEGER, chars INTEGER, dl INTEGER, tokens TEXT, "
                    "text TEXT, uid TEXT, uid_v1 TEXT, page_key TEXT)")
        con.executemany("INSERT INTO segments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", 行们)
        con.commit()
        con.close()
        旧 = os.environ.get("DB_INDEX")
        os.environ["DB_INDEX"] = 库路
        try:
            取甲, 取乙 = 存储.by_ref(甲号), 存储.by_ref(乙号)
        finally:
            if 旧 is None:
                os.environ.pop("DB_INDEX", None)
            else:
                os.environ["DB_INDEX"] = 旧
        核("撞号-by_ref 甲取得回自己",
           ((取甲[0], 取甲[3]) if 取甲 else None) == (甲["anchor"], 甲["text"]), 取甲)
        核("撞号-by_ref 乙取得回自己",
           ((取乙[0], 取乙[3]) if 取乙 else None) == (乙["anchor"], 乙["text"]), 取乙)

    越 = _段("2026-12-01-004", "aef2fa70", "时刻在页外的那一段", "2026-12-01 19:05:10", k)
    越行, _f4, _d4, 越账 = 建库._打包([越])
    核("越界-uid 退回 v1: 前缀", 越行[0][11].startswith("v1:"), 越行[0][11])
    核("越界-落库 page_key 是空串", 越行[0][13] == "", 越行[0][13])
    核("越界-账里算越界、不算无页",
       (越账["越界"], 越账["无页"]) == (1, 0), (越账["越界"], 越账["无页"]))
    核("越界-诊断里点名那个越界键",
       bool(越账["越界们"]) and 越账["越界们"][0][2] == k, 越账["越界们"])


def 验挂坐标报数():
    """「落进轴的时间窗」用真命中数：缝键不算命中（不能拿总段数减无页数倒推）。"""
    from 共用.册 import 段表
    k = 段表.页键("2026-12-01", "09.00-10.00", "aef2fa70")
    段们 = [
        _段("2026-12-01-001", "aef2fa70", "九点这一句在轴里", "2026-12-01 09:05:10", ""),
        _段("2026-12-01-002", "aef2fa70", "十点半在缝里", "2026-12-01 10:30:00", ""),
        _段("2026-12-01-003", "aef2fa70", "段头没有钟点", "", ""),
    ]
    轴行 = [{"anchor": "2026-12-01-001", "day": "2026-12-01", "page": "1",
             "start": "09:00", "end": "10:00", "span": "09:00-10:00",
             "sid": "aef2fa70", "n": 1, "fname": "轴.md", "line": 1,
             "text": "- A 09:00:00-10:00:00 [aef2fa70]", "page_key": k}]
    with tempfile.TemporaryDirectory(prefix="建库-报数-") as tmp:
        外, 错 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(外), contextlib.redirect_stderr(错):
            建库._建库文件(Path(tmp) / "v3.db", 段们, [], 轴行)
        话 = 外.getvalue()
    核("报数-轴命中 1 段（缝键不算）", "1 段落进轴的时间窗" in 话, 话[-400:])
    核("报数-不再拿减法倒推（没有 2 段）", "2 段落进轴的时间窗" not in 话, 话[-400:])


def main():
    验段身份()
    验撞号与越界页键()
    验挂坐标报数()
    with tempfile.TemporaryDirectory(prefix="建库夹具-") as tmp:
        根 = Path(tmp)
        沙箱 = 根 / "sandbox"
        (沙箱 / "origin" / "corpus").mkdir(parents=True)
        (沙箱 / "origin" / "topics.md").write_text("", encoding="utf-8")

        库路 = 根 / "index" / "v3.db"
        库路.parent.mkdir(parents=True)
        con = sqlite3.connect(str(库路))
        con.execute("CREATE TABLE 旧标记(x TEXT)")
        con.execute("INSERT INTO 旧标记 VALUES ('旧索引还活着')")
        con.commit()
        con.close()
        旧字节 = 库路.read_bytes()

        os.environ["ERXIA_SANDBOX"] = str(沙箱)
        os.environ["DB_INDEX"] = str(库路)
        原库目录 = 建库._库目录
        原收轴 = 建库.收轴行
        建库._库目录 = lambda: 根 / "lab"
        try:
            def _读轴炸():
                raise OSError("夹具：读轴正本失败")

            建库.收轴行 = _读轴炸
            外, 错 = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(外), contextlib.redirect_stderr(错):
                码 = 建库.跑(["--重建"])
            话 = 错.getvalue()
            核("读轴失败：退 1（不是 0，也不是崩）", 码 == 1, "码=%r" % (码,))
            核("读轴失败：话里说清旧索引没动", "旧索引没动" in 话, 话[-160:])
            核("读轴失败：旧库还在原处", 库路.is_file())
            核("读轴失败：旧库逐字节没动", 库路.read_bytes() == 旧字节)
            con = sqlite3.connect(str(库路))
            try:
                有旧表 = con.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='旧标记'"
                ).fetchone()[0] == 1
                旧行 = con.execute("SELECT x FROM 旧标记").fetchone()
            finally:
                con.close()
            核("读轴失败：旧表还在（没被换成空表壳）",
               有旧表 and 旧行 == ("旧索引还活着",))
            核("读轴失败：没留下临时库",
               not list((根 / "index").glob("v3.db.build-*")))

            建库.收轴行 = lambda: []
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                码2 = 建库.跑(["--重建"])
            核("修好后重跑：退 0", 码2 == 0, "码=%r" % (码2,))
            con = sqlite3.connect(str(库路))
            try:
                表们 = {r[0] for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                con.close()
            核("重跑成功：新库真的换上来（旧表没了、segments 在）",
               "旧标记" not in 表们 and "segments" in 表们, "表=%r" % (sorted(表们),))
        finally:
            建库._库目录 = 原库目录
            建库.收轴行 = 原收轴
            os.environ.pop("DB_INDEX", None)
            os.environ.pop("ERXIA_SANDBOX", None)

    print("过 %d／不过 %d" % (过, len(不过)))
    for 因 in 不过:
        print("  不过：%s" % 因)
    return 0 if not 不过 else 1


if __name__ == "__main__":
    sys.exit(main())
