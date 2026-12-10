# -*- coding: utf-8 -*-
"""落针（门）：把一次判出来的归属写成柜里的针，写完自己刷标签、踩压力板。

口径正本是 ``work\\衔尾蛇-一张纸.md`` 末节「归属与落针」与 ``work\\落针一套流程.md``：
判是二夏的事，程序不判；这扇门只管「照我给的坐标落针」。落完针 → 生成标签 → 放上板
（板自己通电，投递员来取）→ 送不进的由图书管理员垒起来。这些身子都在
``run\\模块\\落针``、``run\\共用\\册\\生成``、``run\\共用\\册\\压力板`` 里，这扇门只认
参数、说人话、把退出码带出去。

    python .dsh-switchman\\v3\\落针.py 批.json     # 一批针（一段几件事就是几条）
    python .dsh-switchman\\v3\\落针.py -           # 从标准输入读这一批

批的形状（顶层是 ``{"针": [...]}`` 或直接一个数组都认），一条一个针：

    {"天": "2026-11-23", "段": "04:03-04:18", "格们": ["2.19"], "轮": 1}
    {"天": "2026-11-23", "段": "06:44-08:10", "架们": [2], "说法": "这段在讲抽屉链"}
    {"天": "2026-11-23", "段": "09:00-09:30", "格们": "2.11,2.18"}   # 一针多格

- ``格们`` 给格（``"2.19"``／``["2.19","2.11"]``／``"2.11,2.18"``）；一条也没有就写 ``架们``
  加一句 ``说法``——那是「归这一架，眼下没有一格配得上」。
- ``轮`` 不给＝缺轮：针先写进柜、不送（不刷标签、不上板），等补轮再送。补轮就再跑一遍
  同一条、带上 ``轮``。
- 一段讲了几件事就写几条；同一段同一格重复落是幂等的，不会长出两根一样的针。
- 批量落针走 ``模块\\落针.批``：按挂的架分三趟（工具架 1.x → 人／感情／物 → 事情架 2.x
  兜底），每趟柜只读一次、趟末写一次，标签与压力板整批末各一次。

退出码：0 全落成全送到 / 3 有缺轮（先写不送）或有几条没落成 / 2 批读不动 / 1 参数错或全没落成
"""
import json
import sys

try:
    from 模块 import 落针
except ImportError as e:                     # 没设 PYTHONPATH 就直接跑：别甩 traceback
    print("落针：跑不动（缺 PYTHONPATH，指到 .dsh-switchman\\v3\\run）：%s" % e)
    raise SystemExit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

用法 = ("用法：落针.py <批.json> [--干跑] / 落针.py -     # 批：{\"针\": [{天,段,格们|架们+说法,轮}]}")


def _坐标(条):
    """格们：接受列表、逗号串、单个 "2.19"。"""
    值 = 条.get("格们")
    if 值 is None:
        return []
    if isinstance(值, str):
        值 = [x for x in 值.replace("，", ",").split(",") if x.strip()]
    return list(值)


def _架们(条):
    值 = 条.get("架们")
    if 值 is None:
        return []
    if isinstance(值, (str, int)):
        值 = [值]
    架 = []
    for x in 值:
        try:
            架.append(int(str(x).strip()))
        except (TypeError, ValueError):
            raise ValueError("架们 要写成数字（1-6），收到 %r" % (x,))
    return 架


def main(参):
    if not 参 or 参[0] in ("-h", "--help", "help"):
        print(用法)
        return 0 if 参 else 1
    干跑 = "--干跑" in 参
    位置 = [x for x in 参 if not str(x).startswith("--")]
    if not 位置:
        print(用法)
        return 1
    路 = 位置[0]
    try:
        if 路 == "-":
            原文 = sys.stdin.read()
        else:
            # utf-8-sig：记事本/PowerShell 存出来的批常带 BOM，别为这个把它们判成坏批。
            with open(路, encoding="utf-8-sig") as f:
                原文 = f.read()
        批 = json.loads(原文 or "{}")
    except (OSError, ValueError) as e:
        print("落针：这一批读不动（%s: %s）" % (type(e).__name__, e))
        return 2

    条们 = 批.get("针") if isinstance(批, dict) else 批
    if not isinstance(条们, list) or not 条们:
        print("落针：批里一条针都没有（要 {\"针\": [...]} 或一个数组）")
        return 2

    # 一整批交给 落针.批：三趟（工具架 → 人／感情／物 → 事情架），每趟柜只读一次、
    # 趟末写一次；标签与压力板整批末各一次。单条失败进 漏，不连累别人。
    出 = 落针.批(条们, 干跑=干跑)

    # 逐趟一行。
    for 趟 in 出.get("趟") or []:
        if not 趟.get("条数"):
            continue
        print("%s：%d 条，成 %d、没落成 %d"
              % (趟.get("架组") or "?", 趟["条数"], 趟.get("成") or 0, 趟.get("败") or 0))

    # 失败条目点名。
    for 漏 in 出.get("漏") or []:
        条 = 漏.get("条目") if isinstance(漏.get("条目"), dict) else {}
        try:
            格们 = _坐标(条)
        except ValueError:
            格们 = []
        try:
            架们 = _架们(条)
        except ValueError:
            架们 = []
        名 = "%s %s → %s" % (条.get("天") or "?", 条.get("段") or "?",
                             "、".join(格们) or ("%s 架" % (架们 or "?")))
        print("第 %s 条没落成：%s（%s）"
              % (漏.get("序") or "?", 名, 漏.get("为什么") or "没说为什么"))

    成数 = 出.get("成数") or 0
    缺轮 = 出.get("缺轮") or 0
    败 = len(出.get("漏") or [])
    刷 = 出.get("刷") or {}
    标签数 = sum(len((果 or {}).get("建了") or [])
                 for 果 in 刷.values() if isinstance(果, dict))
    板话 = 出.get("踩") or "（没踩）"
    if 干跑:
        板话 = "（干跑没踩）"
    elif not 刷:
        板话 = "（没刷标签，也没踩）"
    print("落针：成 %d，缺轮 %d，没落成 %d，标签 %d 张，板：%s"
          % (成数, 缺轮, 败, 标签数, 板话))
    if 出.get("说"):
        print("  %s" % 出["说"])
    for 天, 果 in 刷.items():
        if isinstance(果, dict) and 果.get("成") is False:
            print("  标签没刷成（%s）：%s" % (天, 果.get("说") or "没说为什么"))

    if 败 and not 成数:
        return 1
    if 败 or 缺轮:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
