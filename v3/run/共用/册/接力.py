# coding: utf-8
# DECISION: 一次压缩／一次换壳只生成一片，写完即封、同名不覆盖 | when: 2026-11-14（搬进册） | cause: 木木 05:58 原话「就像抽纸一样，一份抽纸只对应一段会话，不应该累积下来」；旧件不删，累积的 接力.md 只停止增长
"""接力片：一次压缩 / 一次换壳只生成一片。

木木 05:58 原话：「接力这个东西，我当时跟他讲的时候就像抽纸一样。一份抽纸只对应
一段会话，就是说一次上下轮压缩嘛，或者说是一次换壳。它应该是一次只有一片的，不
应该像这样子累积下来。」

三条硬规矩：
  1. 写完即封：同名片已存在就不覆盖（「只能拒绝，不能覆盖」，先到先得）。
  2. 不靠人记得：片名自带日期 + 页号 + 起止，取最新一片不用 mtime 猜。
  3. 旧件不删：累积的 接力.md 停止增长，但物理留着，归档不删。

键的格式跟库里一致：2026-11-08|aef2fa70|19:52-19:53（日期|页号|起止），
跟 segments.page_key / axis_rows.page_key 是同一把钥匙——轴、接力、原文页三样同键。

2026-11-14 从工地根 ``v3\\relay.py`` 整份搬进册：``import config`` 和 ``import key``
的兜底删掉，改 ``from . import 键, 路径``；命令行 main()（带 print、读 sys.argv）不跟着搬。
"""
import os
import re
from pathlib import Path

from . import 键, 路径

def _根():
    """接力片放在哪：RELAY_ROOT 或 记忆柜\\接力（不是母版 记忆\\）。

    2026-11-14 06:44 改成「用到再问」：原来这是一句模块级常量，一 import 就去问记忆柜
    地址，尺二判它「import 时干活」。算个地址没有副作用，但规矩是 import 那一下不许动手，
    所以收进函数。测试想指临时目录照旧设 RELAY_ROOT，改在 import 之后也认了。
    """
    return Path(os.environ.get("RELAY_ROOT") or (路径.记忆柜() / "接力"))


def __getattr__(名):
    """ROOT 这个老名字还留着（注册表「接力根」、老调用方都按属性取），但要到取的时候才算。"""
    if 名 == "ROOT":
        return _根()
    raise AttributeError("接力 没有这个属性：%s" % 名)

RE_KEY = 键.RE_KEY   # 键的格式只认 键.py 那一份，接力不再各写一段正则


def _有内容(p):
    """片在盘上且有字节才算「有」；零字节是写了一半的壳，不算既有。

    2026-12-03（全审第 37 步）：零字节件占住正式名字时，重跑要能重新写；
    已经有内容的件照旧一个字节都不动。
    """
    if not p:
        return False
    try:
        return Path(p).is_file() and Path(p).stat().st_size > 0
    except (OSError, TypeError):
        return False


def _name(span):
    """19:52-19:53 -> 19.52-19.53（文件名里不能有冒号，Windows）"""
    return span.replace(":", ".")


def 片路径(page_key):
    """键 -> 片路径。键不合格式就返回 None，不猜。"""
    m = RE_KEY.match(str(page_key or "").strip())
    if not m:
        return None
    day, page, start, end = m.groups()
    return _根() / day / ("%s_%s.md" % (_name("%s-%s" % (start, end)), page))


def 键自片(path):
    """片路径 -> 键。名字不是这规矩就返回空串。"""
    p = Path(path)
    stem = p.stem
    if "_" not in stem or "-" not in stem:
        return ""
    span, page = stem.rsplit("_", 1)
    span = span.replace(".", ":")
    return 键.make(p.parent.name, page, span)


def 有片(page_key):
    """这一键有没有非空的片；零字节不算有（重跑能重新写）。"""
    return _有内容(片路径(page_key))


def 写片(page_key, title, body, force=False):
    """写一片。已有非空片就不覆盖，返回 (路径, 是否真写)；零字节不算已有，可重写。"""
    p = 片路径(page_key)
    if not p:
        raise ValueError("page_key 不合格式（要 日期|页号|起止）：%r" % (page_key,))
    p.parent.mkdir(parents=True, exist_ok=True)
    if _有内容(p) and not force:
        return p, False
    text = "## %s\n\n%s\n" % (str(title or "压缩交接").strip(), str(body or "").strip())
    p.write_text(text, encoding="utf-8")
    return p, True


def _时间键(kp):
    """片的排序键：先比「哪一天」，再比「几点起」，最后才拿整键兜底。

    2026-11-30 修（外审扩展第 4 条）：键长成「日期|页号|起止」，而页号就是会话号，
    整键排序等于同一天先按会话号排、时间反而排后面——23:00 那片会被 01:00 那片压在后面，
    「最新片」取到的是会话号大的那条。这里把起止提到页号前面比（跨午夜只比起点到也够，
    因为同一天里起得晚的一定更新）。
    """
    段们 = kp[0].split("|")
    day = 段们[0] if 段们 else ""
    span = 段们[2] if len(段们) > 2 else ""
    return (day, span, kp[0])


def 全部片():
    """全部片，按「日期 + 起止」排（等于时间先后）。"""
    out = []
    if not _根().is_dir():
        return out
    for d in _根().iterdir():
        if not d.is_dir() or not 键.RE_DAY.match(d.name):
            continue
        for f in sorted(d.glob("*.md")):
            k = 键自片(f)
            if k and _有内容(f):
                out.append((k, f))
    out.sort(key=_时间键)
    return out


def 最新片():
    """最新一片 (键, 路径)，没有就 None。"""
    got = 全部片()
    return got[-1] if got else None


def 读片(page_key):
    """按键读一片全文；没有这一片（或它只是零字节的壳）返回 None。"""
    p = 片路径(page_key)
    if not _有内容(p):
        return None
    return p.read_text(encoding="utf-8", errors="replace")
