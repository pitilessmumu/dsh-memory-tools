# coding: utf-8
"""任务账的正门：给 `state\\任务清单.json` 一个能天天用的口，别再写一次性脚本改它。

来由（木木 2026-11-30 10:35）：这份账停在 11-29 22:04，不是坏了，是没人负责写——
62 条是二十四支一次性脚本一条条敲进去的。规矩定的是压缩交接那一下写，可交接时只写
了接力和轴，把它漏了；平时干完一条也没有地方销。

用法（工作区根下，v3 那个解释器都行）：

    python .dsh-switchman\\run\\任务账.py --列            # 全部，带序号
    python .dsh-switchman\\run\\任务账.py --列 --未完成    # 只看没做完的
    python .dsh-switchman\\run\\任务账.py --加 "要不要给抽屉加第三档理由" [--状态 pending]
    python .dsh-switchman\\run\\任务账.py --销 12         # 按序号销掉（状态改 completed）
    python .dsh-switchman\\run\\任务账.py --销 12 --备注 "验过：退 0"
    python .dsh-switchman\\run\\任务账.py --改 12 --状态 in_progress
    python .dsh-switchman\\run\\任务账.py --核            # 交接前跑：更新于不是今天就退 3

退码：0 成了／2 参数不对或认不出那一条／3 --核 时这账不是今天的。

规矩：状态只认 pending／in_progress／completed；按内容去重（同一句话不加第二条）；
每次真写都推「更新于」到现在；写盘走临时文件 + 原子替换，写一半断电也不会烂账。
"""
import argparse
import datetime
import io
import json
import os
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")

_SW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
路 = os.path.join(_SW, "state", "任务清单.json")
状态们 = ("pending", "in_progress", "completed")
_时区 = datetime.timezone(datetime.timedelta(hours=8))


def 现在():
    return datetime.datetime.now(_时区)


def 载():
    if not os.path.isfile(路):
        return {"更新于": "", "条们": []}
    with io.open(路, encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise ValueError("任务账不是个字典：%r" % type(d).__name__)
    d.setdefault("条们", [])
    return d


def 存(d):
    d["更新于"] = 现在().strftime("%Y-%m-%d %H:%M")
    文 = json.dumps(d, ensure_ascii=False, indent=1) + "\n"
    底 = os.path.dirname(路)
    os.makedirs(底, exist_ok=True)
    临 = tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=底,
                                     prefix=".任务清单-", suffix=".tmp", delete=False)
    try:
        临.write(文)
        临.close()
        os.replace(临.name, 路)
    finally:
        if os.path.exists(临.name):
            os.unlink(临.name)


def _条(d, 号):
    try:
        i = int(号) - 1
    except (TypeError, ValueError):
        return -1, None
    条们 = d["条们"]
    if 0 <= i < len(条们):
        return i, 条们[i]
    return -1, None


def _文(t):
    """一条任务的正文。老条用「内容」；2026-12-10 03:11 收尾脚本补的那几条用了「题」＋「路径」，
    一律都认，否则清单上会显示成空行（当场踩到过）。"""
    return str(t.get("内容") or t.get("题") or "")


def 列(d, 未完成=False):
    for i, t in enumerate(d["条们"], 1):
        状 = t.get("状态") or "?"
        if 未完成 and 状 == "completed":
            continue
        print("%2d [%-11s] %s" % (i, 状, _文(t).replace("\n", " ")[:100]))
    未 = sum(1 for t in d["条们"] if (t.get("状态") or "") != "completed")
    print("共 %d 条，没做完 %d 条；更新于 %s" % (len(d["条们"]), 未, d.get("更新于") or "（空）"))


def 加(d, 内容, 状态="pending"):
    内容 = " ".join(str(内容 or "").split())
    if not 内容:
        print("要加什么？--加 后面跟一句话")
        return 2
    if 状态 not in 状态们:
        print("状态只认 %s" % "／".join(状态们))
        return 2
    for t in d["条们"]:
        if _文(t).strip() == 内容:
            print("已经有这一条了（第 %d 条），没重复加" % (d["条们"].index(t) + 1))
            return 0
    d["条们"].append({"内容": 内容, "状态": 状态})
    存(d)
    print("加了第 %d 条：%s" % (len(d["条们"]), 内容[:60]))
    return 0


def 销(d, 号, 备注=""):
    i, t = _条(d, 号)
    if t is None:
        print("没有第 %s 条" % 号)
        return 2
    if t.get("状态") == "completed" and not 备注:
        print("第 %s 条本来就是 completed" % 号)
        return 0
    t["状态"] = "completed"
    if 备注:
        t["备注"] = str(备注)
    存(d)
    print("销掉第 %s 条：%s" % (号, _文(t)[:60]))
    return 0


def 改(d, 号, 状态="", 内容=""):
    i, t = _条(d, 号)
    if t is None:
        print("没有第 %s 条" % 号)
        return 2
    if 状态:
        if 状态 not in 状态们:
            print("状态只认 %s" % "／".join(状态们))
            return 2
        t["状态"] = 状态
    if 内容:
        t["内容"] = " ".join(str(内容).split())
    存(d)
    print("改好第 %s 条：%s" % (号, (t.get("内容") or "")[:60]))
    return 0


def 核(d):
    更 = str(d.get("更新于") or "")
    今天 = 现在().strftime("%Y-%m-%d")
    if 更.startswith(今天):
        print("任务账是今天的（%s），交接这一关算过" % 更)
        return 0
    未 = sum(1 for t in d["条们"] if (t.get("状态") or "") != "completed")
    print("任务账不是今天的（更新于 %s），交接前得写一笔："
          "`python .dsh-switchman\\run\\任务账.py --销 N --备注 …` 或 --加 …（现在没做完 %d 条）"
          % (更 or "（空）", 未))
    return 3


def 主(argv=None):
    ap = argparse.ArgumentParser(add_help=True, description="任务账正门：列／加／销／改／核")
    ap.add_argument("--列", dest="列", action="store_true")
    ap.add_argument("--未完成", dest="未完成", action="store_true")
    ap.add_argument("--加", default="")
    ap.add_argument("--销", default="")
    ap.add_argument("--改", default="")
    ap.add_argument("--状态", default="")
    ap.add_argument("--内容", default="")
    ap.add_argument("--备注", default="")
    ap.add_argument("--核", dest="核", action="store_true")
    参 = ap.parse_args(argv)

    try:
        d = 载()
    except (OSError, ValueError) as e:
        print("任务账读不动：%s: %s" % (type(e).__name__, e))
        return 1

    if 参.核:
        return 核(d)
    if 参.加:
        return 加(d, 参.加, 参.状态 or "pending")
    if 参.销:
        return 销(d, 参.销, 参.备注)
    if 参.改:
        return 改(d, 参.改, 参.状态, 参.内容)
    列(d, 参.未完成)
    return 0


if __name__ == "__main__":
    sys.exit(主())
