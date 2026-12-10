# coding: utf-8
"""咀嚼改造的 12 题对账工具（不新起进程：import main 直接调 主()）。

用法（在任意目录都行，路径按本文件算）：
    python 咀嚼-对账.py --存 咀嚼-基线.json
    python 咀嚼-对账.py --存 咀嚼-改后.json --比 咀嚼-基线.json

每题之间把「共用*」从 sys.modules 里摘掉再重新 import main，模拟命令行每跑一次
都是一个新进程（定位的格子缓存、找相关的新鲜度只查一次、route 缓存都归零）。
只抓 stdout 和退出码；stderr 是诊断，不参与比对（命令行的人也不看它）。
"""
import contextlib
import importlib.util
import io
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
V3 = HERE.parent / "v3"
MAIN = V3 / "run" / "main" / "main.py"

# 12 题：四个命令各 3 题；覆盖带日期、带时段、抽屉格、常设节、普通检索
题 = [
    {"名": "时间片-带日期带时段", "命令": "时间片", "参": ["11月4号早上6点聊了什么"]},
    {"名": "时间片-带日期", "命令": "时间片", "参": ["11月5号那天聊了什么"]},
    {"名": "时间片-带时段", "命令": "时间片", "参": ["昨天下午干了什么"]},
    {"名": "认格-悬浮球", "命令": "认格", "参": ["悬浮球是什么"]},
    {"名": "认格-侧键", "命令": "认格", "参": ["侧键有什么用"]},
    {"名": "认格-多帧", "命令": "认格", "参": ["多帧是什么"]},
    {"名": "认节-犯错和任务清单", "命令": "认节", "参": ["犯错和任务清单"]},
    {"名": "认节-换壳水位", "命令": "认节", "参": ["换壳的水位是多少"]},
    {"名": "认节-加新功能", "命令": "认节", "参": ["加新功能前先干什么"]},
    {"名": "找相关-抽屉格", "命令": "找相关", "参": ["压缩那格的闸"]},
    {"名": "找相关-普通", "命令": "找相关", "参": ["记忆索引库用什么存的"]},
    {"名": "找相关-日期加名字", "命令": "找相关", "参": ["昨天悬浮球出了什么问题"]},
]


def _清共用():
    """把库那几张名字从 sys.modules 摘掉，下一题重新 import（等于新进程）。"""
    for k in list(sys.modules):
        if k == "共用" or k.startswith("共用."):
            del sys.modules[k]


def 跑一题(命令, 参):
    _清共用()
    spec = importlib.util.spec_from_file_location("main_under_test", str(MAIN))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            码 = m.主([命令] + list(参))
        except SystemExit as e:          # 主() 自己不 sys.exit，留着兜底
            码 = e.code
    return {"输出": buf.getvalue(), "码": int(码) if 码 is not None else 0}


def 跑全部():
    out = []
    for q in 题:
        r = 跑一题(q["命令"], q["参"])
        r.update({"名": q["名"], "命令": q["命令"], "参": q["参"]})
        out.append(r)
        print("跑完 %-22s 码 %d  %s" % (q["名"], r["码"],
                                       (r["输出"].splitlines() or [""])[0][:60]))
    return out


def 比(基线, 改后):
    if len(基线) != len(改后):
        print("题数不一样：基线 %d、改后 %d" % (len(基线), len(改后)))
        return 1
    差 = 0
    for a, b in zip(基线, 改后):
        if a["输出"] == b["输出"] and a["码"] == b["码"]:
            print("同  %s" % a["名"])
            continue
        差 += 1
        print("差  %s（%s）" % (a["名"], a["命令"]))
        for i, (x, y) in enumerate(zip(a["输出"].splitlines(), b["输出"].splitlines()), 1):
            if x != y:
                print("   第 %d 行  基线：%s" % (i, x))
                print("            改后：%s" % y)
        la, lb = a["输出"].splitlines(), b["输出"].splitlines()
        if len(la) != len(lb):
            print("   行数不同：基线 %d、改后 %d" % (len(la), len(lb)))
        if a["码"] != b["码"]:
            print("   退出码：基线 %d、改后 %d" % (a["码"], b["码"]))
    print("\n共 %d 题，同 %d、差 %d" % (len(改后), len(改后) - 差, 差))
    return 0 if 差 == 0 else 1


def main(argv):
    出路 = None
    比路 = None
    i = 0
    while i < len(argv):
        if argv[i] == "--存" and i + 1 < len(argv):
            出路 = pathlib.Path(argv[i + 1])
            i += 2
        elif argv[i] == "--比" and i + 1 < len(argv):
            比路 = pathlib.Path(argv[i + 1])
            i += 2
        elif argv[i] == "--两比" and i + 2 < len(argv):
            a = json.loads(pathlib.Path(argv[i + 1]).read_text(encoding="utf-8"))
            b = json.loads(pathlib.Path(argv[i + 2]).read_text(encoding="utf-8"))
            return 比(a["题"], b["题"])
        else:
            print("不认识的参数：%s" % argv[i])
            return 2
    if 比路:
        基线 = json.loads(比路.read_text(encoding="utf-8"))
        return 比(基线["题"], 跑全部())
    数据 = {"v3": str(V3), "题": 跑全部()}
    if 出路:
        出路.parent.mkdir(parents=True, exist_ok=True)
        出路.write_text(json.dumps(数据, ensure_ascii=False, indent=1), encoding="utf-8")
        print("写进 %s" % 出路)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

