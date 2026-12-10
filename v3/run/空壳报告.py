# coding: utf-8
"""空壳报告：把 `空壳排除.json` 抄成一页给人看的 md。

只做三件：读账（路径全问 共用.册.路径）、调 模块.空壳.出报告（纯函数）、写盘。
判据不改、账的写法不改；账本身一个字节不动（这里只读它）。

跑法（解释器用场地\voice\.venv 那个，PYTHONPATH 指向 v3\run）：
  python .dsh-switchman\v3\run\空壳报告.py              # 全账
  python .dsh-switchman\v3\run\空壳报告.py 2026-11-01   # 只看那一天
报告落 场地\work\空壳报告-<天>.md（<天>：给了日子用日子，没给用今天）。
"""
import datetime
import sys
from pathlib import Path

from 共用.册 import 路径
from 模块 import 空壳


def _天(日子):
    """日子 → ``YYYY-MM-DD``；空 = 全账（回空串）；认不出／不是真日期直接拒。

    2026-12-03 全审第 63 条第 7 条：以前什么字符串都收，`出报告` 按它筛不到页，
    就静默写出一份「这天 0 页」的空报告——错日期被当成了「那天确实没有空壳」。
    现在格式和日历两关都过不了就抛 ValueError，一个字节都不写。
    """
    字 = str(日子 or "").strip()
    if not 字:
        return ""
    if (len(字) != 10 or 字[4] != "-" or 字[7] != "-"
            or not (字[:4] + 字[5:7] + 字[8:]).isdigit()):
        raise ValueError("日子要写成 YYYY-MM-DD（例 2026-11-01），收到：%r" % (日子,))
    try:
        datetime.date.fromisoformat(字)
    except ValueError:
        raise ValueError("日子不是真实日期：%r" % (日子,)) from None
    return 字


def 落点(日子="", 出目录=None):
    """报告落在哪：场地\\work\\空壳报告-<天>.md（出目录 只在自测时给）。"""
    天 = _天(日子) or datetime.date.today().isoformat()
    d = Path(出目录) if 出目录 is not None else 路径.工作()
    return d / ("空壳报告-%s.md" % 天)


def 出(日子="", 账路=None, 出目录=None):
    """读账 → md → 写盘，回 (报告路径, 行数)。日期先验，不合法就拒，不碰账也不落盘。"""
    日子 = _天(日子)
    路 = Path(账路) if 账路 is not None else 路径.空壳排除()
    if not 路.is_file():
        raise FileNotFoundError("空壳排除账不在：%s" % 路)
    账 = 空壳._读账(路)                       # 读账口径跟写账人共用一份，不另抄
    文 = 空壳.出报告(账, 日子)
    文件 = 落点(日子, 出目录)
    文件.parent.mkdir(parents=True, exist_ok=True)
    with open(文件, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(文)
    return 文件, len(文.splitlines())


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    日子 = argv[0].strip() if argv else ""
    try:
        路, 行数 = 出(日子)
    except (OSError, ValueError) as e:
        print("空壳报告没出成：%s" % e)
        return 1
    print("空壳报告：%s（%d 行）" % (路, 行数))
    return 0


if __name__ == "__main__":
    sys.exit(main())
