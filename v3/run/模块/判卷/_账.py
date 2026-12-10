# coding: utf-8
# DECISION: 钟／状态／账本供 闸／补跑／体检 用；import 时不建目录，落账那一刻才现建 | when: 2026-11-14 | cause: 模块 import 不许有副作用；从老 重审\_共用.py 搬来时去掉 makedirs 和 跑()，路径改问 共用.册.路径
"""账：判卷这一套的钟、状态、账本。

从老的 ``重审\\_共用.py`` 搬进来（2026-11-14），只动三处：
  · 路径一律问 ``共用.册.路径``（重审根／账／状态），不再拿 __file__ 退三级算工作区；
  · import 时不再 os.makedirs（模块 import 不许有副作用），目录等落账那一刻才现建；
  · 老 ``跑()`` 没跟过来——判卷这一套不再 spawn 自己人；闸里那三件体检在 ``_体检`` 里单说。

其余口径一个字没改：账按天追加、状态先读后补默认键。
（2026-11-23 判卷中转链退场：``落差异()`` 跟着收卷一起删了，这一件只剩闸／补跑／体检在用的那几样。）
"""
import datetime
import json
import os

from 共用.册 import 路径


def 现在():
    """本机钟（不带时区，跟老版一个口径：到点判定只比本机墙面时间）。"""
    return datetime.datetime.now()


def 今天():
    return datetime.date.today().isoformat()


def 钟():
    return 现在().strftime("%Y-%m-%d %H:%M")


def _建好(p):
    """要写文件之前先把上层目录建出来（import 时不建，调用时才建）。"""
    目录 = os.path.dirname(os.path.abspath(str(p)))
    if 目录:
        os.makedirs(目录, exist_ok=True)
    return str(p)


def _默认状态():
    return {"时点": "03:00", "账": {}, "最后跑": "", "上次清单": {}, "已审针": []}


_留证 = {"路": ""}


def 坏证():
    """上一次读状态失败时，坏文件被改名成什么；没这回事就空串（给调用方写进话里）。"""
    return _留证["路"] or ""


def _坏名(p):
    """``状态.json.坏-<时间>``；同一秒撞名就加序号，绝不盖掉上一份证据。"""
    基 = "%s.坏-%s" % (p, 现在().strftime("%Y%m%d-%H%M%S"))
    试 = 基
    n = 1
    while os.path.exists(试):
        n += 1
        试 = "%s-%d" % (基, n)
    return 试


def _留证们(p):
    """跟这份状态同目录的 ``状态.json.坏-*``（从新到旧）。"""
    d = os.path.dirname(os.path.abspath(p))
    头 = os.path.basename(p) + ".坏-"
    try:
        return sorted((os.path.join(d, n) for n in os.listdir(d) if n.startswith(头)),
                      reverse=True)
    except OSError:
        return []


def 读状态():
    """读 重审\\状态.json。

    回 dict = 读到（文件根本不在、也没坏过的痕迹，就回一份默认的形状）；
    回 ``None`` = **读不动，调用方见 None 就不许写**。
    老版这里退回默认值、随后整份覆盖写，已投／已审段／账／最后跑全丢（复审第 2 条）。
    坏 JSON（真坏）先改名留证 ``状态.json.坏-<时间>`` 再回 None；临时锁／没权限
    也回 None，但**不改名**——那只是这一刻读不动，动它等于毁了真账。
    还有一条：状态.json 不在、可是旁边躺着 ``.坏-*``，说明上一趟坏过还没人收，
    这时也回 None——否则「改名」等于把账静悄悄换成一份空的。
    """
    p = str(路径.重审状态())
    if not os.path.isfile(p):
        旧坏 = _留证们(p)
        if 旧坏:
            _留证["路"] = 旧坏[0]
            return None                 # 坏过还没人收：不许当新装
        return _默认状态()
    try:
        with open(p, encoding="utf-8") as f:
            原文 = f.read()
    except OSError:
        return None                 # 被锁／没权限：原样留着，一个字节不碰
    try:
        d = json.loads(原文.lstrip("\ufeff"))
        if not isinstance(d, dict):
            raise ValueError("顶层不是对象（%s）" % type(d).__name__)
    except Exception:
        try:
            去 = _坏名(p)
            os.replace(p, 去)
            _留证["路"] = 去
        except Exception:
            _留证["路"] = p      # 连改名都做不了：至少别让调用方以为能写
        return None
    d.setdefault("时点", "03:00")
    d.setdefault("账", {})
    d.setdefault("最后跑", "")
    d.setdefault("上次清单", {})
    d.setdefault("已审针", [])
    return d


def 写状态(d):
    """整份重写（先写 .tmp 再换名，半截崩了不毁真账）。

    ``d`` 不是一份状态（比如读失败传下来的 None）就当场抛：宁可这一趟没记账，
    也不拿一份空壳把真账整份盖掉（复审第 2 条）。
    """
    if not isinstance(d, dict):
        raise ValueError("写状态：拿到的不是一份状态（%r），不拿空壳盖真账" % (d,))
    p = _建好(路径.重审状态())
    临时 = p + ".tmp"
    with open(临时, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(临时, p)
    return p


def 落账(名, 正文):
    """把这一件的结果追加进 ``账\\<今天>.md``，返回账单路径。"""
    路 = _建好(路径.重审账() / ("%s.md" % 今天()))
    新文件 = not os.path.isfile(路)
    with open(路, "a", encoding="utf-8", newline="\n") as f:
        if 新文件:
            f.write("# 重审账 · %s\n" % 今天())
        f.write("\n## %s · %s\n\n%s\n" % (名, 钟(), 正文.rstrip()))
    return 路


统计头 = ("查了", "扫了", "页 ", "不对 ", "不过 ", "共 ", "合计", "usage:", "用法")


def 挑发现(文本):
    """从体检输出里挑出点名的那几行；统计头（几个字、几处）不算发现。"""
    出 = []
    for 行 in (文本 or "").splitlines():
        s = 行.strip()
        if not s:
            continue
        if s.startswith(统计头):
            continue
        出.append(s)
    return 出


def 比上次(名, 行们, 状):
    """跟上一轮的点名列表比，回 (新增, 已消, 有没有变)。"""
    上 = 状.get("上次清单", {}).get(名) or []
    上集 = set(上)
    新集 = set(行们)
    新增 = [x for x in 行们 if x not in 上集]
    已消 = [x for x in 上 if x not in 新集]
    return 新增, 已消, 上集 == 新集
