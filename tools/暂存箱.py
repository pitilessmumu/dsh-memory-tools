# coding: utf-8
"""暂存箱：刀落那一刻把这一段垒进箱，不重建索引库；也能手跑看箱/清箱。

木木 2026-11-27 21:23 定「刀落只垒箱、日审才重建」，2026-11-29 03:02 又补
「机械能做的当场做掉」——所以进箱时顺手把这一段的向量也算出来，写箱自己的
小 npz（绝不碰 emb.npz）；算不出来就明说，检索那边只走字面。

这轮先做成能手跑的一段，宿主钩子是下一步的事（不许改 context-watch.js）。

手跑（工作区根下，解释器用 voice\.venv 那个）：
  .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\tools\\暂存箱.py --天 2026-11-29 --段 3954db17 --号 1085
  .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\tools\\暂存箱.py --看
  .dsh-switchman\\voice\\.venv\\Scripts\\python.exe .dsh-switchman\\tools\\暂存箱.py --清 --天 2026-11-29
"""
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(根, "v3"), os.path.join(根, "v3", "run")):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def _参(argv):
    o = {"天": "", "段": "", "号": "", "看": False, "清": False, "并完清箱": False,
         "算向量": True}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--看":
            o["看"] = True
        elif a == "--清":
            o["清"] = True
        elif a == "--并完清箱":
            o["并完清箱"] = True
        elif a == "--不算向量":
            o["算向量"] = False
        elif a in ("--天", "--段", "--号", "--锚"):
            if i + 1 >= len(argv):
                raise ValueError("%s 后面要跟一个值" % a)
            v = argv[i + 1]
            if a == "--锚":
                if "-" not in v:
                    raise ValueError("--锚 要像 3954db17-1085")
                sid, _, n = v.rpartition("-")
                o["段"], o["号"] = sid, n
            else:
                o[a[2:]] = v
            i += 1
        else:
            raise ValueError("不认识的参数：%s（认 --天/--段/--号/--锚/--看/--清/--并完清箱/"
                             "--不算向量）" % a)
        i += 1
    return o


def 看箱():
    from 共用.册 import 暂存箱
    d = 暂存箱.读箱()
    if not d["有"]:
        print("箱是空的（还没有 staging.db）：%s" % 暂存箱.箱子路())
        return 0
    print("暂存箱：%d 段，共 %d 词，文件 %s" % (d["n"], d["dl"], 暂存箱.箱子路()))
    for s in d["segs"]:
        账 = d["账"].get(s["anchor"]) or {}
        print("  [%s] %s %s  %d 字  进箱 %s%s"
              % (s["anchor"], s["kind"], s["time"], s["chars"],
                 账.get("进箱时间") or "-",
                 "（已并库）" if 账.get("并入日期") else ""))
    pv = 暂存箱.向量路()
    print("向量池：%s%s" % (pv, "" if pv.is_file() else "（没有，语义只走主池）"))
    return 0


def main(argv):
    o = _参(argv)
    from 共用.册 import 暂存箱
    if o["看"]:
        return 看箱()
    if o["并完清箱"]:
        # 日审重建之后跑它：主库里已经有这个 anchor 才删箱里那一条；
        # 找不到的留着报出来（退 3），别把没并进去的一起清掉。
        r = 暂存箱.并完清箱(o["天"])
        print("并完清箱：清 %d 段（主库里已经有了）" % r["清"])
        if r["留"]:
            print("留下 %d 段（主库里还没有，没删）：%s%s"
                  % (r["留"], "、".join(r["留的"][:5]), "等" if r["留"] > 5 else ""))
            return 3
        return 0
    if o["清"]:
        r = 暂存箱.清箱(o["天"])
        print("清箱：拿掉 %d 段%s" % (r["清"], ("（只清 %s）" % o["天"]) if o["天"] else ""))
        return 0
    if not (o["段"] and o["号"]):
        print("要入箱：--天 2026-11-29 --段 3954db17 --号 1085（或用 --锚 3954db17-1085）")
        print("看箱：--看；清箱：--清 [--天 2026-11-29]；"
              "日审重建后：--并完清箱 [--天 2026-11-29]")
        return 2
    r = 暂存箱.入箱(o["天"], o["段"], o["号"], 算向量=o["算向量"])
    print("进箱：%s（%s %s）%d 字、%d 词；箱里现在 %d 段"
          % (r["anchor"], r["time"], r["kind"], r["chars"], r["词数"], r["箱里"]))
    if r["向量"].get("好了"):
        print("向量：算好了 %d 块（写 %s），当天语义能摸到这一段"
              % (r["向量"]["块"], r["向量"]["路径"]))
    else:
        print("向量：没算（%s）——这一段只走字面，日审重建时再补"
              % (r["向量"].get("原因") or "原因不明"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:  # noqa: BLE001 —— 手跑入口，失败把原因说清就退
        print("暂存箱炸了：%s: %s" % (type(e).__name__, e))
        sys.exit(2)
