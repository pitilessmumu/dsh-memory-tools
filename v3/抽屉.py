# coding: utf-8
"""抽屉（门）：柜子外面那个业务员——问一句、列一栏、翻目录、报日审。

用法（工作区根下）：
    python .dsh-switchman\\v3\\抽屉.py --问 抽屉
    python .dsh-switchman\\v3\\抽屉.py --列 3
    python .dsh-switchman\\v3\\抽屉.py --列            # 六架全列
    python .dsh-switchman\\v3\\抽屉.py --目录
    python .dsh-switchman\\v3\\抽屉.py --日审
    python .dsh-switchman\\v3\\抽屉.py --验            # 跑自检

出口码：0 找到了 / 1 问空了（或这一架空格）/ 2 参数不对 / 3 日审该审了。
他只翻登记卡（格名／说法／子类），不看正文、不搜轴；按内容找是「检索」那条路，不是这儿。
逻辑一行都不在这儿：全在 run\\共用\\册\\抽屉.py；这扇门只解析参数、说人话、给码。
"""
import argparse
import datetime
import sys

# 2026-11-13 尺三：不 insert sys.path——直接 python 跑时本目录（v3）就是 sys.path[0]，
# 门里 import run 就够了（跟 门房.py 同一写法）。
from run.模块 import 抽屉 as _抽屉  # noqa: E402


def _说(文=""):
    sys.stdout.write(str(文) + "\n")


def _参(argv=None):
    p = argparse.ArgumentParser(prog="抽屉", description="抽屉的业务员：按登记卡找格、列格、翻目录、报日审。")
    p.add_argument("--问", default="", help="一句话／一个词：格名、说法、子类都能撞上")
    p.add_argument("--列", nargs="?", const=0, type=int, default=None,
                   help="只列这一架（1 工具 / 2 事情 / 3 人 / 4 感情 / 5 物 / 6 推翻的东西）；"
                        "只写 --列 不给号＝六架全列")
    p.add_argument("--目录", action="store_true", help="翻整本目录（一格一行）")
    p.add_argument("--日审", action="store_true", help="只读地报日审账：该审了没有、上次抽的哪三根")
    p.add_argument("--柜", default="", help="柜文件；不给按登记表的抽屉柜")
    p.add_argument("--验", action="store_true", help="跑自检")
    return p.parse_args(argv)


def _问(柜, 词):
    """问一句：撞几格交几张卡；一格没撞上就说明白，不拿相近的顶。"""
    结论 = _抽屉.问(柜, 词)
    命中 = 结论["命中"]
    if not 命中:
        _说("登记卡上没有「%s」——他只翻登记卡；按内容找走 检索 那条路。" % 词.strip())
        return 1
    if 结论["散"]:
        _说("命中 %d 格，他不挑，整排端出来：" % len(命中))
    for r in 命中:
        if 结论["散"]:
            _说("  %s %s／%s · 说法「%s」 · %d 针" % (r["坐标"], r["架"], r["名"], r["说法"], r["针数"]))
        else:
            _说("一格命中：%s %s／%s · 说法「%s」 · %d 针"
                % (r["坐标"], r["架"], r["名"], r["说法"], r["针数"]))
        for 针 in r["针"]:
            尾 = (" 轮 %s" % 针["轮"]) if 针.get("轮") else ""
            _说("    %s %s 起点 %s%s" % (针["天"], 针["段"], 针["起点"] or "—", 尾))
    _说("正文不在柜里，在轴上：拿 天＋段 去取原话。")
    return 0


def _列(柜, 架号):
    行 = _抽屉.列(柜, 架号 if 架号 else None)
    按架 = {}
    for r in 行:
        按架.setdefault(r["x"], []).append(r)
    架们 = [架号] if 架号 else sorted(_抽屉.架名)
    for x in 架们:
        组 = 按架.get(x, [])
        _说("## %d %s（%d 格%s）" % (x, _抽屉.架名[x], len(组), "，空着" if not 组 else ""))
        if not 组:
            _说("  （空格不删、不当毛病，等下一根针）")
            continue
        for r in 组:
            _说("  %s %s · 说法「%s」 · %d 针%s"
                % (r["坐标"], r["名"], r["说法"], r["针数"],
                   (" · 子类 " + r["子类"]) if r["子类"] else ""))
    _说("")
    if not 行:
        _说("这一架／这几架都还空着。六架的完整目录用 --目录。")
        return 1
    _说("%d 格、%d 针。一格一行的整本目录用 --目录，具体坐标在 --目录 后面的针表里。"
        % (len(行), sum(r["针数"] for r in 行)))
    return 0


def 主(argv=None):
    """跑一趟：回退出码（0 找到了 / 1 问空了 / 2 参数不对 / 3 日审该审了）。"""
    参 = _参(argv)
    if 参.验:
        from run.模块.抽屉 import 测试
        return 测试.跑()
    动词 = []
    if 参.问.strip():
        动词.append("问")
    if 参.列 is not None:
        动词.append("列")
    if 参.目录:
        动词.append("目录")
    if 参.日审:
        动词.append("日审")
    if len(动词) != 1:
        _说("参数不对：一次只干一件事（--问 词 / --列 [架号] / --目录 / --日审 / --验）")
        return 2
    if 参.列 is not None and 参.列 and 参.列 not in (1, 2, 3, 4, 5, 6):
        _说("参数不对：架号只有 1 到 6（1 工具 / 2 事情 / 3 人 / 4 感情 / 5 物 / 6 推翻的东西）")
        return 2
    柜 = _抽屉.柜(参.柜.strip() or None)
    if 动词[0] == "问":
        return _问(柜, 参.问)
    if 动词[0] == "列":
        return _列(柜, 参.列)
    if 动词[0] == "目录":
        _说(_抽屉.目录(柜, datetime.date.today().isoformat(), 备注=""))
        return 0
    审 = _抽屉.日审()
    _说(("⚠️ " if 审["该审了"] else "") + "日审：" + str(审["话"]))
    for r in (审.get("记录") or [])[-3:]:
        线 = "%s 审了：%s · 三根 %s" % (r.get("何时") or "（没记何时）", r.get("结果") or "",
                                       "、".join(str(x) for x in (r.get("三根") or [])) or "（没记）")
        if r.get("红在哪"):
            线 += " · 红在 " + str(r["红在哪"])
        _说("  " + 线)
    return 3 if 审["该审了"] else 0


if __name__ == "__main__":
    sys.exit(主())
