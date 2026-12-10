# coding: utf-8
"""分拣尺：不记「最后答没答对」，只记「该走抽屉的有没有走、走对了格没有」。

为什么单独立这根尺子（WB 2026-11-18 11:40 复审第五条）：考卷是三层各跑一遍取最高，
分拣错了会被别的层答对盖住——这一批 17 道里就有 2 道是「门关了、别的门捞回来」，
考卷上看不出来。所以分拣必须自己记分，且**独立成列，不参与三层取最高**。

真值从哪儿来（这才是这根尺子站得住的地方）：
柜里每根针记了 sid + 天 + 轴起/轴止 + 格。拿着真题的原话锚点去库里取它的 time/sid，
落在哪根针的时间窗里，那根针的格就是「这段原话属于哪几格」——那就是真值。
一针多格是允许的（一针多格不叫挂错），所以真值是**格集**，命中其中任一格就算判对。

三个率（都读「外呼」字段，不读 track——WB 三-2 定死的）：
  门开率   = 外呼「问了」的道数 / 该进抽屉的道数
  判格准率 = 判出的格名撞上真值格名的道数 / 门开了且该进抽屉的道数
  错位率   = 最终答对（档≥2）却不是抽屉接的道数 / 答对的道数
判格准率的分母不含「没问到」——那是外呼抖动，不是分拣判错，两者不许混。

跑法：python .dsh-switchman\run\分拣尺.py
落：.dsh-switchman\state\分拣尺-<天>.json 与 .dsh-switchman\run\分拣尺.out.txt
"""
import datetime
import json
import os
import re
import sys
import time

sys.path[:0] = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "v3", "run")]

from 共用.册 import 抽屉, 存储, 定位, 咀嚼, 找相关, 回话  # noqa: E402
from 模块 import 量具  # noqa: E402

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def 限时(fn, 秒):
    import concurrent.futures as cf
    ex = cf.ThreadPoolExecutor(max_workers=1)
    try:
        return ex.submit(fn).result(timeout=秒)
    except cf.TimeoutError:
        return {"超时": True}
    except Exception as e:  # noqa: BLE001
        return {"崩": "%s: %s" % (type(e).__name__, e)}
    finally:
        ex.shutdown(wait=False)


def 净(名):
    """去掉 DB 标题尾巴上那个「（工具架 1.6）」——两套格名的唯一差别就是它。

    2026-11-18 12:11 撞出来的：第一次跑 16 道全「判对否」，一查不是分拣判错，
    是我拿两套不同源的名字求交集。DB 里 sid=ac000005 那些格的 # 标题带了架和坐标，
    柜里的格名不带；差这一个括号，交集永远是空，账就全做花了。
    """
    s = str(名 or "").strip()
    return re.sub(r"[（(][^（）()]*架\s*\d+\.\d+[）)]\s*$", "", s).strip()


# 15 条 v3 之前的旧条目名 → 柜格名（2026-11-18 16:2x 洗名单时核准）。
# 抽屉（sid=ac000005）里混着两代名字：01–15 是十一格时代的老条目（名字里没有坐标、
# 带日期和解释尾巴），16–60 是 v3 重建时带坐标建的（含后来补的球（挂件）等）。
# 柜是 50 格、名字干净。不把这 15 条翻过来，尺子就是拿两代名字求交集——
# 第一版 8/15% 的假账全出在这儿。
# 空字符串 = 柜里已经没有这一格（6 条），洗名单时标「历史」，不再当格念。
旧名 = {
    "换壳（自动开新会话这件事）": "换壳",
    "鼠标侧键听写": "侧键",
    "摘要引擎从 3B 换到 7B": "",
    "记忆检索（四层编号：A 切分 / B 召回 / C 排序 / D 判决）": "检索层",
    "记忆该怎么做（还没开工）": "",
    "球和桌面挂件融合（2026-11-01 09:35 立项，还没开工）": "球（挂件）",
    "说话和变声那套链（2026-10-30 定，2026-11-02 从流水账补成条目）": "说话方式",
    "后台服务起子进程别弹黑窗（2026-11-01 20:29 修好）": "",
    "任务先派鸡蛋（2026-11-01 10:15 定，当天放宽）": "",
    "电池坏了要报告并停手（2026-11-01 21:00 定）": "",
    "悬浮球（球）": "球（挂件）",
    "时间轴（顺时间爬的那条腿）": "时间轴",
    "音表（语音转文字的错字兜底）": "",
    "错题集（踩过的坑）": "错题集",
    "中文结构（中文何时算说完、词边界怎么划）": "中文结构",
}


def 翻名(名):
    """抽屉条目的名字 → 柜格名。回 None 表示柜里没有这一格。"""
    if 名 in 旧名:
        return 旧名[名] or None
    return 净(名) or None


def 洗名单(候选):
    """把 ac000005 的候选洗成「柜里真有的格」，回 (洗过的表, 逐条映射)。

    三件事，对应三种处置：
      念   —— 名字换成柜格名，进候选；
      并   —— 同一件事有两条（旧条目 vs v3 条目，或两条旧条目），留一条，
              anchor 优先留干净条目那条（旧条目的 alias 不准，干净条目的才带门牌）；
      历史 —— 柜里已经没有这一格，不再当格念；模型选不到它，账上就不会再把
              「判到旧条目」记成判错。

    可重跑：每次从 定位.cells() 现读，不写库、不改检索链。映射里「把握」：
      实 = 名字直接对得上（含 9 条旧名映射）；
      猜 = 靠语义推的，要人核——历史 6 条里 3 条与现有格相关（见 存疑），
           按「同一件事才合并」的规矩没有并，先标历史。
    """
    干净 = {}
    for c in 候选:
        h = c.get("head") or ""
        n = 翻名(h)
        if n and 净(h) == n:
            干净.setdefault(n, c["anchor"])
    存疑 = {
        "电池坏了要报告并停手（2026-11-01 21:00 定）": "球（挂件）",
        "后台服务起子进程别弹黑窗（2026-11-01 20:29 修好）": "hookd",
        "音表（语音转文字的错字兜底）": "侧键",
    }
    out, 映射, 已 = [], [], {}
    for c in 候选:
        h = c.get("head") or ""
        n = 翻名(h)
        if n is None:
            映射.append({"anchor": c["anchor"], "原": h, "格": None,
                         "处置": "历史", "把握": "猜" if h in 存疑 else "实",
                         "存疑": 存疑.get(h)})
            continue
        if n in 已:
            映射.append({"anchor": c["anchor"], "原": h, "格": n,
                         "处置": "并到 " + 已[n], "把握": "实"})
            continue
        if n in 干净 and 干净[n] != c["anchor"]:
            映射.append({"anchor": c["anchor"], "原": h, "格": n,
                         "处置": "并到 " + 干净[n], "把握": "实"})
            continue
        已[n] = c["anchor"]
        out.append({"anchor": c["anchor"], "head": n, "alias": c.get("alias") or ""})
        映射.append({"anchor": c["anchor"], "原": h, "格": n,
                     "处置": "念", "把握": "实"})
    return out, 映射


def 真值(柜, con, 锚):
    """这段原话属于哪几格。回 (格名集合, 说明)。"""
    row = con.execute("SELECT time, sid FROM segments WHERE anchor=?", (锚,)).fetchone()
    if not row:
        return set(), "库里没有这条锚"
    t, sid = row
    if not t or not sid:
        return set(), "这条锚没有 time/sid"
    天 = t[:10]
    撞 = [k for k in (柜.get("针") or [])
          if str(k.get("sid") or "") == str(sid)
          and k.get("天") == 天
          and str(k.get("轴起") or "") <= t <= str(k.get("轴止") or "9999")]
    if not 撞:
        return set(), "没落在任何针的时间窗里（这段没落针）"
    名 = {(int(x), int(y)): g.get("名")
          for g in (柜.get("格") or []) for x, y, g in [(g["x"], g["y"], g)]}
    格们 = set()
    for k in 撞:
        for xy in (k.get("格") or []):
            格们.add(净(名.get((int(xy[0]), int(xy[1]))) or "%d.%d" % (xy[0], xy[1])))
    return 格们, "撞上 %d 根针" % len(撞)


def 一道(q, 锚, 柜, con, 锚表):
    行 = {"q": q, "锚": 锚}
    行["真值格"], 行["真值话"] = 真值(柜, con, 锚)
    行["该进抽屉"] = bool(行["真值格"])

    x = 限时(lambda: 咀嚼.嚼(q), 20)
    嚼过 = x if isinstance(x, dict) and "词" in x else None
    y = 限时(lambda: 咀嚼.分析(嚼过), 10) if 嚼过 else None
    定向 = y if isinstance(y, dict) and "归谁" in y else None

    t0 = time.time()
    r1 = 限时(lambda: 定位.route(q, 嚼过=嚼过, 定向=定向), 90)
    行["分拣秒"] = round(time.time() - t0)
    if "超时" in r1 or "崩" in r1:
        行.update(外呼="（整门超时/崩）", track="-", 判出名=[])
    else:
        格anchor到名 = {c["anchor"]: c["head"] for c in (定位.cells() or [])}
        行["外呼"] = r1.get("外呼") or "（无此字段）"
        行["track"] = r1.get("track") or "-"
        行["判出名"] = [净(格anchor到名.get(a, a)) for a in (r1.get("cells") or [])]
        行["判出格"] = [翻名(x) for x in 行["判出名"]]
        行["旧名无对应"] = [x for x in 行["判出格"] if x is None]
        行["判出格"] = [x for x in 行["判出格"] if x]
    行["判对"] = bool(set(行.get("判出格") or []) & 行["真值格"])

    t0 = time.time()
    r2 = 限时(lambda: 找相关.search(q, k=8), 240)
    行["生产秒"] = round(time.time() - t0)
    if "超时" in r2 or "崩" in r2:
        行.update(生产="（超时/崩）", 落点="-", 档=0)
    else:
        段 = r2.get("segs") or []
        行["生产"] = r2.get("route") or "-"
        行["落点"] = (段[0].get("anchor") if 段 else "-") or "-"
        行["档"] = 量具._档(行["落点"], 锚, 锚表,
                            1 if 行["生产"] == "格定位" else 3) if 行["落点"] != "-" else 0
    行["答对"] = 行["档"] >= 2
    行["错位"] = bool(行["答对"] and 行["生产"] != "格定位")
    return 行


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    柜 = 抽屉.读()
    原候选 = 定位.cells() or []
    洗过, 映射 = 洗名单(原候选)
    if 洗过:
        # 换掉 定位 的进程内缓存：judge 的 _grid_text() 和 route 的 cells() 读同一张表，
        # 序号才和 anchor 对得上。不动检索链代码，只在本进程把 60 条候选洗成柜里 50 格。
        定位._cells = 回话.表(洗过, warn=[])
        定位._cells_mtime = os.path.getmtime(定位.库路())
    else:
        print("警告：候选名单洗完是空的（原 %d 条），这一轮账没法看" % len(原候选))
    con = 存储.connect()
    锚表 = 量具._锚表()

    题 = [(c["q"], c.get("锚")) for c in 量具.CASES if c.get("锚")]
    已 = set(q for q, _ in 题)
    for q, 锚 in [("任务清单跟我 deepseek 上面那个蓝色能点开的任务清单是一个东西吗", "2f86d109-031"),
                  ("我记得我们聊过中文结构的 当时我记得我们还聊过不知一次的来者 你还记得吗", "aef2fa70-2642"),
                  ("我记得我们聊过要将悬浮球和桌面宠物融合 做一个我们自己的桌宠 我们写过这方面的代码和方案吗", "2f86d109-046")]:
        if q not in 已:
            题.append((q, 锚))

    表 = []
    print("名单：候选 %d → 念 %d（并 %d、历史 %d）"
          % (len(原候选), len(洗过),
             len([m for m in 映射 if m["处置"].startswith("并")]),
             len([m for m in 映射 if m["处置"] == "历史"])))
    print("分拣尺：%d 道真题（真值＝原话锚点落在哪根针上的格集）" % len(题))
    for i, (q, 锚) in enumerate(题, 1):
        try:
            行 = 一道(q, 锚, 柜, con, 锚表)
        except Exception as e:  # noqa: BLE001
            行 = {"q": q, "锚": 锚, "该进抽屉": False, "真值格": set(), "判出名": [],
                  "外呼": "炸了 %s" % type(e).__name__, "track": "-", "生产": "-",
                  "落点": "-", "档": 0, "答对": False, "错位": False, "判对": False}
        行["序"] = i
        表.append(行)
        print("  %02d %-4s %-8s 真值%-2d 判对%-2s %s"
              % (i, "该进" if 行["该进抽屉"] else "—", 行.get("外呼", "-")[:8],
                 len(行["真值格"]), "是" if 行.get("判对") else "否",
                 "／".join(sorted(行["真值格"]))[:26]))
        sys.stdout.flush()
    con.close()

    应进 = [r for r in 表 if r["该进抽屉"]]
    门开 = [r for r in 应进 if r.get("外呼") == "问了"]
    判对 = [r for r in 门开 if r.get("判对")]
    答对 = [r for r in 表 if r.get("答对")]
    错位 = [r for r in 表 if r.get("错位")]
    没问到 = [r for r in 表 if r.get("外呼") == "没问到"]

    def 率(a, b):
        return "%.0f%%" % (100.0 * a / b) if b else "—"

    分 = {
        "天": datetime.date.today().isoformat(),
        "题数": len(表),
        "应进抽屉": len(应进),
        "门开": len(门开),
        "门开率": 率(len(门开), len(应进)),
        "判对格": len(判对),
        "判格准率": 率(len(判对), len(门开)),
        "答对": len(答对),
        "错位": len(错位),
        "错位率": 率(len(错位), len(答对)),
        "没问到": len(没问到),
        "门开判空": len([r for r in 门开 if not (r.get("判出格") or [])]),
        "旧名无对应": len([r for r in 表 if r.get("旧名无对应")]),
    }
    print("\n应进抽屉 %d 道｜门开 %d（%s）｜判对格 %d（%s）｜答对 %d｜分层错位 %d（%s）｜外呼没问到 %d"
          % (分["应进抽屉"], 分["门开"], 分["门开率"], 分["判对格"], 分["判格准率"],
             分["答对"], 分["错位"], 分["错位率"], 分["没问到"]))
    print("门开了却没给出柜里有的格：%d 道（其中判到柜里已没的旧条目 %d 道）"
          % (分["门开判空"], 分["旧名无对应"]))
    if 错位:
        print("分层错位（答对了但不是抽屉接的）：")
        for r in 错位:
            print("  %02d %s ← %s" % (r["序"], r["q"][:34], r["生产"]))

    日 = datetime.date.today().isoformat()
    os.makedirs(os.path.join(根, "state"), exist_ok=True)
    名单 = {"候选": len(原候选), "念": len(洗过),
            "并": len([m for m in 映射 if m["处置"].startswith("并")]),
            "历史": len([m for m in 映射 if m["处置"] == "历史"]),
            "映射": 映射}
    p = os.path.join(根, "state", "分拣尺-%s.json" % 日)
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"分": 分, "名单": 名单, "行": [{k: (sorted(v) if isinstance(v, set) else v)
                                                 for k, v in r.items()} for r in 表]},
                  f, ensure_ascii=False, indent=1)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "分拣尺.out.txt")
    with open(out, "w", encoding="utf-8") as f:
        列 = ["序", "该进抽屉", "外呼", "track", "真值格", "判出名", "判出格", "旧名无对应",
              "判对", "生产", "落点", "档", "答对", "错位", "q"]
        f.write("\t".join(列) + "\n")
        for r in 表:
            f.write("\t".join(str(r.get(k, "")) for k in 列) + "\n")
    print("\n账：%s\n表：%s" % (p, out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
