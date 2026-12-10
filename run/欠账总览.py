# -*- coding: utf-8 -*-
"""欠账总览：把四本各自躺着的账并排报一次。

来由（2026-11-29 外审合并回执）：切页欠账、缺轴、缺轮、自动重建失败四本账没有一处汇总，
所以没人说得清「现在共欠几件、最老的是哪件」。这个工具只读，不改任何账。

四本：
  ① 切页欠账：state\\压迹\\盯.log 里「切页有没成的」那几行
  ② 缺轮：sandbox-v3\\state\\缺轮针.jsonl 里没有「补了」的行
  ③ 自动重建：sandbox-v3\\state\\自动重建.json（上次结果、连续败几回）
  ④ 待并段：staging.db 的 segments 表（箱里还没并进主库的段）

用法：python .dsh-switchman\\run\\欠账总览.py [--细]
"""
import argparse
import io
import json
import os
import re
import sqlite3
import sys

_SW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
盯 = os.path.join(_SW, "state", "压迹", "盯.log")
缺轮 = os.path.join(_SW, "sandbox-v3", "state", "缺轮针.jsonl")
重建账 = os.path.join(_SW, "sandbox-v3", "state", "自动重建.json")
箱 = os.path.join(_SW, "sandbox-v3", "index", "staging.db")
待入箱 = os.path.join(_SW, "state", "待入箱.jsonl")


_区间 = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*(?:→|–|-)\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
欠类 = ("切页欠账", "回填欠账", "切页有没成的", "段表读不出", "段表没认出来")

# 复检用的小零件（2026-11-30 09:45）：从「话」里抠天、抠区间，跟轴行头两格的形状。
_天在话 = re.compile(r"(\d{4}-\d{2}-\d{2})")
_区间在话 = _区间
_带日轴行 = re.compile(r"^-\s+\S+\s+(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})-(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})")
_轴行 = re.compile(r"^-\s+\S+\s+(\d{2}):(\d{2}):(\d{2})-(\d{2}):(\d{2}):(\d{2})")
# 回填欠账那句的止常常不带日期（2026-11-27 20:24:35–22:03:56），这一天两头的
# 写法都得认：止日可省，省了就按起那天算；时分秒退回起之前就是跨了零点。
_区间宽 = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*(?:→|–|-)\s*(?:(\d{4}-\d{2}-\d{2})[ ])?(\d{2}:\d{2}:\d{2})")
import datetime as _嘀  # noqa: E402 —— 名字短一点，下面几处算时间用得多

_时区 = _嘀.timezone(_嘀.timedelta(hours=8))


def 切页欠():
    """切页这本账：回（盯.log 总行数，还没清的条目表）；文件不在回 (None, [])。

    条目是 {时, 类, 区间, 话}。

    2026-11-30 改（外审扩展第 12 条）：
      一、不再只留最近五条就拿来当「共欠几处」——全量数，明细另给；
      二、切页欠账 后面要是出现同区间的「切页成」，就算销账了（原来是历史成功白记一笔、
          旧欠一直挂着）；
      三、回填欠账 不自动销：它是「页在、轴没接上」，得人看轴接上没有，程序不猜。
    """
    if not os.path.isfile(盯):
        return None, [], "不在（还没跑过切页）"
    try:
        with io.open(盯, encoding="utf-8", errors="replace") as f:
            行们 = f.readlines()
    except OSError as e:
        return None, [], "读不出来（%s）" % type(e).__name__
    成过 = []                      # [(行号, 区间)]
    for i, line in enumerate(行们):
        if "切页成" in line:
            m = _区间.search(line)
            if m:
                成过.append((i, (m.group(1), m.group(2))))
    欠 = []
    for i, line in enumerate(行们):
        line = line.strip()
        if not line or not any(k in line for k in 欠类):
            continue
        m = _区间.search(line)
        区 = (m.group(1), m.group(2)) if m else None
        if "切页欠账" in line and 区 and any(j > i and w == 区 for j, w in 成过):
            continue               # 后来真切成过了
        欠.append({"时": line[:19], "类": next(k for k in 欠类 if k in line),
                   "区间": ("%s → %s" % 区) if 区 else "",
                   "话": line[:160]})
    return len(行们), 欠, ""


def 缺轮欠():
    if not os.path.isfile(缺轮):
        return None, []
    try:
        with io.open(缺轮, encoding="utf-8", errors="replace") as f:
            行们 = [x for x in f if x.strip()]
    except OSError:
        return None, []
    没补 = []
    for x in 行们:
        try:
            o = json.loads(x)
        except ValueError:
            continue
        if not o.get("补了"):
            没补.append("%s %s → %s（写于 %s）"
                      % (o.get("天", "?"), o.get("段", "?"),
                         "、".join(o.get("格们") or []) or "没格", o.get("写于", "?")))
    return len(行们), 没补


def _时刻(v):
    """epoch 秒 → 人读的本地时间；认不出就原样回。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if f <= 0:
        return "没记"
    import datetime
    return datetime.datetime.fromtimestamp(f).strftime("%Y-%m-%d %H:%M")


def 重建欠():
    """回（一句人话，还欠着没有）。账不在＝还没跑过，不算欠；读不出来＝算欠。"""
    if not os.path.isfile(重建账):
        return "账不在（还没跑过自动重建）", False
    try:
        with io.open(重建账, encoding="utf-8") as f:
            o = json.load(f)
    except (OSError, ValueError):
        return "账读不出来", True
    果 = o.get("上次果") or o.get("结果") or "空"
    连败 = o.get("连败") or o.get("连续失败") or 0
    话 = "上次果=%s 起于=%s 连续败=%s" % (
        果, _时刻(o.get("上次起") or o.get("起于") or 0), 连败)
    try:
        败着 = int(连败) > 0
    except (TypeError, ValueError):
        败着 = True
    if str(果) not in ("成", "成功", "ok", "OK"):
        败着 = True
    return 话, 败着


def 待并欠():
    if not os.path.isfile(箱):
        return None
    try:
        con = sqlite3.connect("file:%s?mode=ro" % 箱, uri=True)
        n = con.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
        con.close()
        return n
    except Exception as e:  # noqa: BLE001
        return "读不出（%s）" % type(e).__name__


def 待入箱欠():
    """没塞进暂存箱的段（tools\补语料.py 落的那本账）。文件不在＝没欠过，回 (False, [])。"""
    if not os.path.isfile(待入箱):
        return False, []
    条们 = []
    try:
        with io.open(待入箱, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if o.get("锚"):
                    条们.append("%s（%s，试过 %s 次%s）" % (
                        o.get("锚"), o.get("天") or "?",
                        o.get("试过") or 1,
                        "，" + str(o.get("失败"))[:60] if o.get("失败") else ""))
    except OSError:
        return True, ["账读不出来"]
    return True, 条们


def 复检(条):
    """回盘核一条旧账：现在还欠不欠。回 "" = 还欠或判不了，非空 = 已了（那句话写为什么）。

    2026-11-30 09:45 加。盯.log 是流水不是现状：段表早修好了、缺的页后来按跨天页补上了，
    可那几行旧账一直挂着（25 条里大部分早就不欠）。这里逐条回盘上核：
      段表读不出／段表没认出来 → 再问一次 段表.表(那天)，问得出来就是已了；
      切页欠账                → 这段区间有没有一张页盖住（跨天页按止算）；
      回填欠账                → 轴正本里有没有一行盖住这个区间（页在、轴接上没有）。
    判不了（读不动、认不出天、区间为空）一律当还欠——不拿「核不动」冒充「已了」。
    """
    类 = 条.get("类") or ""
    话 = 条.get("话") or ""
    if 类.startswith("段表"):
        m = _天在话.search(话)
        if not m:
            return ""
        try:
            from 共用.册 import 段表
            段表.表(m.group(1), 问题=[])
        except Exception:  # noqa: BLE001 —— 还是读不出，就还欠着
            return ""
        return "段表现在读得出 %s 了" % m.group(1)
    区 = _区间宽.search(话)
    if not 区:
        # 「切页有没成的：偏移不推进」这种只记了时刻、没有区间：改看那天所有段是不是都有页了。
        if 类 == "切页有没成的":
            return _那天全有页((条.get("时") or "")[:10])
        return ""
    起 = 区.group(1)
    止日 = 区.group(2) or 起[:10]
    止 = 止日 + " " + 区.group(3)
    if not 区.group(2) and 止[:19] < 起[:19]:   # 止没写日期又比起早 = 跨了零点
        d = _嘀.datetime.strptime(起[:10], "%Y-%m-%d").date() + _嘀.timedelta(days=1)
        止 = d.strftime("%Y-%m-%d") + " " + 区.group(3)
    if 类 == "回填欠账":
        return _轴盖住(起, 止)
    if 类 in ("切页欠账", "切页有没成的"):
        return _页盖住(起, 止)
    return ""


def _到秒(字):
    return _嘀.datetime.strptime(字, "%Y-%m-%d %H:%M:%S").replace(tzinfo=_时区).timestamp()


def _页盖住(起, 止):
    """这段区间有没有一张页盖住。回 ""（没有或读不动）或 一句已了。

    容差 120 秒：页的止就是刀口，下一段的起常常比它晚几秒（20:24:30 对 20:24:35 那种），
    严格套住会把「其实盖住了」判成没盖。跨天的页挂在起那天，所以两天都翻。
    """
    from 共用.册 import 段表

    起秒, 止秒 = _到秒(起), _到秒(止)
    if 止秒 < 起秒:                      # 止早于起 = 这一段跨了零点
        止秒 += 86400
    # 页不一定挂在起那天下：11-27 22:03 → 11-29 00:47 那张就躺在 记忆\2026-11-28\ 里。
    # 所以区间跨几天就把这几天都翻一遍（最多七天，再长就只翻两头，别为一条旧账扫全盘）。
    起日 = _嘀.datetime.strptime(起[:10], "%Y-%m-%d").date()
    止日 = _嘀.datetime.strptime(止[:10], "%Y-%m-%d").date()
    天数 = (止日 - 起日).days
    天们 = []
    for k in range(0, min(天数, 6) + 1):
        天们.append((起日 + _嘀.timedelta(days=k)).strftime("%Y-%m-%d"))
    if 天数 > 6:
        天们.append(止日.strftime("%Y-%m-%d"))
    for 天 in 天们:
        try:
            页们 = 段表.页们(天, 问题=[]) or []
        except Exception:  # noqa: BLE001
            return ""
        for p in 页们:
            a, b = p.get("起"), p.get("止")
            if a is None or b is None:
                continue
            if int(a) / 1000.0 <= 起秒 + 120 and int(b) / 1000.0 >= 止秒 - 120:
                return "有一张页盖住了（%s 号%s）" % (天, p.get("号") or "?")
    return ""


def _那天全有页(天):
    """那一天段表里的每一段，现在都有一张页盖住吗。回 "" 或 一句已了。"""
    from 共用.册 import 段表

    if not 天:
        return ""
    天们 = [_嘀.datetime.strptime(天, "%Y-%m-%d").date() + _嘀.timedelta(days=k) for k in (-1, 0, 1)]
    页们 = []
    段们 = []
    try:
        for d in 天们:
            页们.extend(段表.页们(d.strftime("%Y-%m-%d"), 问题=[]) or [])
        段们 = 段表.表(天, 问题=[]) or []
    except Exception:  # noqa: BLE001
        return ""
    缺 = 0
    for 段 in 段们:
        a, b = 段.get("起"), 段.get("止")
        if a is None or b is None:
            缺 += 1
            continue
        好 = False
        for p in 页们:
            pa, pb = p.get("起"), p.get("止")
            if pa is None or pb is None:
                continue
            if int(pa) <= int(a) + 120000 and int(pb) >= int(b) - 120000:
                好 = True
                break
        if not 好:
            缺 += 1
    if 缺 or not 段们:
        return ""
    return "那天 %d 段现在都有页了" % len(段们)


def _轴盖住(起, 止):
    """轴正本里有没有一行盖住这个区间。读不到轴就回 ""（当还欠）。"""
    import io

    from 共用.册 import 路径 as 路径册

    天 = 起[:10]
    p = os.path.join(str(路径册.记忆()), "轴", 天 + ".md")
    if not os.path.isfile(p):
        return ""
    try:
        文 = io.open(p, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""
    起秒, 止秒 = _到秒(起), _到秒(止)
    if 止秒 < 起秒:                      # 止早于起 = 这一段跨了零点
        止秒 += 86400
    for 行 in 文.splitlines():
        # 两端带日期的回填行（- B 2026-11-29 00:47:59-2026-11-29 16:35:00）先照它自己的日期算；
        # 老式只写钟点的才补「这一天」。2026-11-30 09:52 加，之前带日期的行一条都认不出。
        m0 = _带日轴行.match(行)
        try:
            if m0:
                a = _到秒("%s %s" % (m0.group(1), m0.group(2)))
                b = _到秒("%s %s" % (m0.group(3), m0.group(4)))
            else:
                m = _轴行.search(行)
                if not m:
                    continue
                a = _到秒("%s %s:%s:%s" % (天, m.group(1), m.group(2), m.group(3)))
                b = _到秒("%s %s:%s:%s" % (天, m.group(4), m.group(5), m.group(6)))
            if b < a:                    # 止小于起 = 跨零点，加一天
                b += 86400
        except ValueError:
            continue
        if a <= 起秒 + 120 and b >= 止秒 - 120:
            return "轴正本里有这一行了（%s）" % (行.strip()[:24])
        # 轴行的起是「头一拍」，刀口常比它早几分钟（23:44:44 的刀、23:48:53 的头一拍），
        # 严格套住会把「已经接上了」判成没接。退一步：轴行跟这段有重叠就算接上了。
        if a < 止秒 and b > 起秒:
            return "轴正本里有这一段了（%s）" % 行.strip()[:24]
    return ""


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--细", action="store_true")
    参 = ap.parse_args()

    print("== 欠账总览（只读）==")
    总行, 切欠, 切因 = 切页欠()
    # 2026-12-04 修（全审回执第 11 项顺手发现的回归）：还欠、没补 只在「账读到了」的分支里
    # 赋值，结论行却无条件用它们——盯.log 不在或缺轮账不在时，退出不是「读不出来」而是
    # NameError。先给空表，读不到就等于「没有可核的欠条」，结论行照旧走。
    还欠 = []
    没补 = []
    if 总行 is None:
        print("① 切页欠账：盯.log %s" % (切因 or "读不出来"))
    else:
        from collections import Counter

        # 2026-11-30 09:45：账上那几条先别照念，逐条回盘核一遍——盯.log 记的是当时的话，
         # 段表修好、缺页后来按跨天页补齐之后，那些行还挂着。已了的不销账，单独摆出来。
        已了 = []
        还欠 = []
        for x in 切欠:
            因 = 复检(x)
            if 因:
                已了.append((x, 因))
            else:
                还欠.append(x)
        c = Counter(x["类"] for x in 还欠)
        细 = "、".join("%s %d" % (k, v) for k, v in c.items())
        print("① 切页欠账：盯.log %d 行，账上 %d 条；回盘核过还欠 %d 条%s"
              % (总行, len(切欠), len(还欠), ("（" + 细 + "）") if 细 else "（0 条）"))
        if 已了:
            print("     另有 %d 条复检已了（不销账，摆在这儿）：" % len(已了))
            for x, 因 in 已了[:5]:
                print("       · %s %s —— %s" % (x["时"], x["类"], 因))
        if 还欠:
            print("     最老一条：%s" % 还欠[0]["话"][:120])
        if 参.细:
            for s in 还欠[-10:]:
                print("     " + s["话"])

    总, 没补 = 缺轮欠()
    if 总 is None:
        print("② 缺轮：缺轮针.jsonl 不在")
    else:
        print("② 缺轮：共 %d 条，其中没补 %d 条%s"
              % (总, len(没补), "" if 没补 else "（全补了）"))
        for s in 没补[:4]:
            print("     " + s)

    重建话, 重建欠着 = 重建欠()
    print("③ 自动重建：%s%s" % (重建话, "（还欠着）" if 重建欠着 else ""))

    n = 待并欠()
    print("④ 待并段（暂存箱）：%s" % ("箱不在" if n is None else "%s 段" % n))

    有待入箱, 待箱条 = 待入箱欠()
    if not 有待入箱:
        print("⑤ 待入箱（入箱失败的段）：没这本账（没欠过）")
    else:
        print("⑤ 待入箱（入箱失败的段）：%d 段%s" % (len(待箱条), "" if 待箱条 else "（空的）"))
        for s in 待箱条[:4]:
            print("     " + s)

    还有 = bool(还欠) or bool(没补) or 重建欠着 or isinstance(n, str) or bool(n) or bool(待箱条)
    print("\n结论：%s"
          % ("四本账都空着" if not 还有
             else "还有欠着的东西，明细见上；要清哪一本按它自己的入口走，别手抠"))
    return 0


if __name__ == "__main__":
    sys.exit(主())
