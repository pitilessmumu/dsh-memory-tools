# -*- coding: utf-8 -*-
"""轴段车道（2026-11-07）：把「按名字」「按时间」两条问法接到库里那 135 行轴上。

**当前状态（2026-11-08 20:35 改）：车道仍关着，但读的已经不是 segments 里的轴段。**
轴行独立成 `axis_rows` 一张表（140 行 / 8 天，正本 `记忆\\轴\\<日期>.md`），正文段各自
带 `page_key`，`tag()` 从「只挂轴段」扩到「每一段都挂坐标」。`window()` 还在总闸后面：
两道数据门没过（11-07 轴上 18 段只切出 8 个页目录），开了就是拿摘要顶原文。要试开：
`AXIS_LANE=1`。

只读：不写库、不碰正本、不把轴再复制一份——以库为准。写轴的是 run/axis-*.py 那套脚本，
与本模块无关；车道关着的时候它照常在写。

坐标不改表结构：日期取 sid（2026-11-06）；页号（会话号）和起止从 text 的段头
`- 22:30-23:18 [aef2fa70] 做了什么：…` 里解析出来，挂成
day / page / start / end / span / at / page_key 几个键（解析不出来就留空，不猜）。
将来跳原文页用《日期+页号+起止》这把键：page_key = "2026-11-06|aef2fa70|22:30-23:18"。

为什么按名字那条还要单独修（2026-11-07 查出来的）：
  FTS5 的 unicode61 把一串连续汉字当一个 token，而 seg_fts.tokens 列是**已经切好的
  词级 token**（空格分隔）。所以 `seg_fts MATCH '闸'` 要命中，前提是库里真有一个
  token 叫「闸」；而建库切词时单字一律丢（corpus.KEEP_SINGLE=False，闸不在词表里），
  轴上那行「压缩这一格的闸」切出来根本没有 闸——不是轴没入库，是这个字没进索引。
  名字那条的正解是补词表再重建索引（见 memory\\词表.txt），这个模块只补「按时间」
  和坐标两件事，名字那条不在这里另起一套字面索引。

用法（自测）：
  python axis.py --时间 "6号晚上九点那段干了什么"
  python axis.py --坐标 2026-11-06-029
"""
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 2026-11-14 拆骨：这一份从 222 行收到门脸。册里没有的那五个
# （days / rows_of / hot_rows / page_of / by_time）搬进 run\共用\册\轴问.py，
# 实现只剩一处；打标和坐标早在 轴标.py（2026-11-13）。
# 门只管三样：收参（argv）、说人话（print）、定退码（return 0，出口 sys.exit）。
# 下面三行把名字拿回来——老调用方写的 axis.tag / axis.rows_of / axis.window 照旧能叫。
from run.共用.册.轴标 import coords, key_coords, tag  # noqa: E402
from run.共用.册.轴问 import by_time, days, hot_rows, page_of, rows_of  # noqa: E402
from run.共用.册.轴窗 import LANE_ENV, _min, lane_on, rows, window  # noqa: E402


def _span(hours):
    """时段那句人话：有钟点就「%d–%d 点」，没有就「整天」。"""
    return "%d–%d 点" % (hours[0], hours[1]) if hours else "整天"


def _time_note(r):
    """`--时间` 三种结果各自的人话。册只回字段（lane_off / lane_env / axis_segs），话在这儿说。"""
    dates, span = "、".join(r["dates"]), _span(r["hours"])
    if r.get("lane_off"):
        # 2026-11-07 就定下的人话：闸关着不等于轴上没有行，别让问的人以为轴是空的。
        return ("%s %s：轴车道关着（AXIS_LANE=%s），这条道没查，不等于轴上没有行。"
                "要看那段时间走 route.piece，它给窗口和原文。"
                % (dates, span, r.get("lane_env", "0")))
    if r["axis_segs"]:
        return ("%s %s 落在轴上的 %d 行（按段头起止与时段求交）"
                % (dates, span, len(r["axis_segs"])))
    return ("%s %s 轴上没有行（轴只收写了轴的那几段，别的时候可能只记在聊天里）"
            % (dates, span))


def main():
    """门口：argv 进、人话出。退码只有 0——这条道没有别的结局。"""
    av = sys.argv[1:]
    if not av:
        print(__doc__)
        return 0
    if "--时间" in av:
        q = av[av.index("--时间") + 1]
        r = by_time(q)
        if not r:
            print("这句没落到具体日期：%s" % q)
            return 0
        print(_time_note(r))
        if r.get("lane_off"):
            print('（要调这条道：AXIS_LANE=1 python axis.py --时间 "%s"）' % q)
            return 0
        for s in r["axis_segs"]:
            print("  %s  %s" % (s["at"], (s["text"] or "")[:70]))
        return 0
    if "--坐标" in av:
        ref = av[av.index("--坐标") + 1]
        for s in rows():
            if s["anchor"] == ref:
                print(s["at"])
                print(s["text"])
                return 0
        print("轴里没有 %s" % ref)
        return 0
    q = av[0]
    hits = [s for s in rows() if q in (s["text"] or "")]
    print("轴里含「%s」的有 %d 行" % (q, len(hits)))
    for s in hits[:8]:
        print("  %s  %s" % (s["at"], (s["text"] or "")[:70]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
