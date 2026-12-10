# coding: utf-8
"""看刀：只干一件事——看这个会话有没有落下新的压缩刀。

为什么单开这一支（木木 2026-12-02 15:00 定）：
    压迹「盯」每轮都跑，一跑十几秒（它要解日志、问段表、判页况、补切）。可它绝大多数轮次
    什么都没得干——日志根本没长。这里把「有没有新刀」拆成极薄的一层：
      · 先比一眼日志大小，跟上次一样就当场退（不解、不碰段表）；
      · 变长了才沿上次偏移解一小截，认刀；
      · 认到刀，把活原样交给 压迹 自己跑一趟（认刀、切页、记欠账、推游标全在它那儿），
        这一支绝不另写一份切页逻辑。

用法：
    python tools\\看刀.py 一次         # 有刀退 10，没刀退 0，看不成退 1
    python tools\\看刀.py 一次 --干跑   # 只认刀，不叫压迹

口径都借 压迹：列日志 / 读态 / 解 / 写态，一样都不另立。
"""
import os
import sys

_这里 = os.path.dirname(os.path.abspath(__file__))
_run = os.path.join(os.path.dirname(_这里), "v3", "run")
if _run not in sys.path:
    sys.path.insert(0, _run)


def _压迹():
    """把 tools 下那个 压迹 按文件路径装进来（它不在 v3\\run 里，不进登记表）。"""
    import importlib.util

    路 = os.path.join(_这里, "压迹.py")
    spec = importlib.util.spec_from_file_location("压迹", 路)
    模 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(模)
    return 模


def 看一次(干跑=False):
    """看一遍本会话。回 (码, 话)。码：10 有刀、0 没刀、1 看不成。"""
    P = _压迹()
    日志 = P.列日志()                 # 已按修改时间从新到旧排好，子代理那份早被踢掉
    if not 日志:
        return 0, "没有会话日志，没什么可看的"
    壳, 最末, 大小 = 日志[0]
    态 = P.读态(壳) or {}
    旧偏移 = int(态.get("偏移") or 0)
    if 大小 == int(态.get("上次大小") or 0) and 旧偏移 >= 大小:
        # 这一下就是全部的省：日志没长，连解都不解。
        return 0, "日志没变长（%d 字节），这一轮不用看" % 大小

    压点, 新偏移 = P.解(最末, 旧偏移)      # 解 回的是 (压点, 下一轮偏移)，不是状态
    if not 压点:
        # 没有刀：只把游标往前挪（跟 压迹 解完一趟会做的一样），不碰页、不问段表。
        新态 = dict(态)
        新态.update({"偏移": 新偏移, "压点": list(态.get("压点") or []),
                     "上次大小": 大小})
        P.写态(壳, 新态)
        return 0, "日志长到 %d 字节，解了新那一截，没有刀" % 大小
    if 干跑:
        return 10, "有 %d 刀（干跑，不叫压迹）" % len(压点)

    # 有刀：整段活交回 压迹，它认刀、切页、记欠账、推游标。
    import subprocess
    路 = os.path.join(_这里, "压迹.py")
    跑 = subprocess.run([sys.executable, 路, "盯", "--一次"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    尾 = (跑.stdout or "").strip().splitlines()
    return 10, "有 %d 刀，压迹跑完（退 %s）：%s" % (
        len(压点), 跑.returncode, 尾[-1] if 尾 else "")


def main(argv=None):
    参 = [str(x) for x in (sys.argv[1:] if argv is None else argv)]
    干跑 = "--干跑" in 参
    参 = [x for x in 参 if not x.startswith("--")]
    if 参 and 参[0] != "一次":
        print("用法：看刀.py 一次 [--干跑]")
        return 1
    try:
        码, 话 = 看一次(干跑=干跑)
    except Exception as e:  # noqa: BLE001 —— 这一支绝不许崩：崩了宿主那一轮就断了
        print("看刀没做成：%s: %s" % (type(e).__name__, e))
        return 1
    print(话)
    return 码


if __name__ == "__main__":
    sys.exit(main())
