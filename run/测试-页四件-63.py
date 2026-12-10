# -*- coding: utf-8 -*-
"""页四件（全审第 63 条第 2 条）：预判和执行用同一份判弯结论，不许照着过期预判去切。

不跑 V2、不读页、不写任何数据：只验两条——
  · 跨零点长段那一支会被预判算进来（V2.cut 自己还会判弯）；
  · 真切的时候 V2.cut 内部那次 judge_page 被钉成预判结果（切完原样放回，抛异常也放回）。
跑法（工作区根下，PYTHONPATH 指到 v3\\run）：
  python .dsh-switchman\\run\\测试-页四件-63.py
退 0 = 全过，退 1 = 有不过。
"""
import datetime
import importlib.util
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "共用", "工具柜", "页四件.py")
spec = importlib.util.spec_from_file_location("页四件63", 脚本)
页 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(页)

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


冬 = datetime.timezone(datetime.timedelta(hours=8))
起跨 = datetime.datetime(2026, 11, 1, 23, 0, tzinfo=冬)
止跨 = datetime.datetime(2026, 11, 2, 0, 10, tzinfo=冬)        # 70 分钟
同天 = datetime.datetime(2026, 11, 1, 8, 0, tzinfo=冬)

核("跨零点 70 分钟：预判必须算上那一支", 页._跨零点会判弯(起跨, 止跨, 70, 40), True)
核("跨零点正好 40 分钟：V2 走正路，不算弯", 页._跨零点会判弯(起跨, 止跨, 40, 40), False)
核("不跨零点 200 分钟：那一支不触发", 页._跨零点会判弯(同天, 同天, 200, 40), False)


class 假弯:
    def __init__(self):
        self.调用 = 0

    def judge_page(self, *_a, **_k):
        self.调用 += 1
        raise AssertionError("切的时候不许再自己判一次")


class 假V2:
    def __init__(self):
        self._弯管 = 假弯()


假 = 假V2()
得 = 页._判一次就切(假, "2026-11-01-1-2300-0010",
                 lambda: 假._弯管.judge_page("2026-11-01", "abc", "23:00-00:10"))
核("切的时候拿到的是预判结果", 得, ("2026-11-01-1-2300-0010", ""))
核("切的时候原判弯一次都没跑", 假._弯管.调用, 0)


def 会再判弯(件):
    """放回之后 judge_page 又回到原来那个会抛的实现。"""
    try:
        件._弯管.judge_page("2026-11-01", "abc", "23:00-00:10")
    except AssertionError:
        return True
    return False


核("切完把 judge_page 原样放回", 会再判弯(假), True)


假2 = 假V2()


def 切崩():
    raise RuntimeError("切到一半崩了")


try:
    页._判一次就切(假2, "键", 切崩)
except RuntimeError:
    pass
核("切崩了也要把 judge_page 放回", 会再判弯(假2), True)

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
