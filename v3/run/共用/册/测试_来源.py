# -*- coding: utf-8 -*-
"""来源.读坏的回归（2026-12-03 全审第 4 条）。

原来登记表读坏时按空表、warn 写「按全私聊处理」，于是整库都被默认成私聊放出去。
现在读坏要报「来源读坏」：chat_of 不冒充私聊，filter_segs 一条都不放行；文件不在
（真没登记过）照旧走原来的「没登记＝私聊」，不误伤。

登记表全是 tempfile 临时造的（SRC_MAP 指过去），不碰真 来源.json。
跑法（工作区根下）：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_来源.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

这里 = os.path.abspath(__file__)
run根 = os.path.dirname(os.path.dirname(os.path.dirname(这里)))
sys.path.insert(0, run根)

from 共用.册 import 来源  # noqa: E402

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


临时 = tempfile.TemporaryDirectory()
根 = Path(临时.name)
旧 = os.environ.get("SRC_MAP")


def 换表(路):
    """换登记表并把来源模块的 mtime 缓存清掉（它只认 mtime，不认路径）。"""
    os.environ["SRC_MAP"] = str(路)
    来源._cache["mtime"] = None


try:
    坏表 = 根 / "坏.json"
    坏表.write_text("{这不是 json", encoding="utf-8")
    换表(坏表)
    表 = 来源.load()
    核("读坏：warn 报「来源读坏」", any("来源读坏" in x for x in 表.warn), True)
    核("读坏：chat_of 不冒充私聊", 来源.chat_of("sid1"), "来源读坏")
    核("读坏：is_group 不把它当群聊", 来源.is_group("sid1"), False)
    kept, dropped = 来源.filter_segs([{"sid": "sid1"}, {"sid": "sid2"}], allow=False)
    核("读坏：一条都不当私聊放行", (len(kept), len(dropped)), (0, 2))
    核("读坏：filter_segs 也把「来源读坏」带回来",
       any("来源读坏" in x for x in kept.warn), True)

    好表 = 根 / "好.json"
    好表.write_text(json.dumps({"g1": {"chat": "group"}, "p1": {"chat": "private"}}),
                    encoding="utf-8")
    换表(好表)
    核("登记正常：群聊仍认群聊", 来源.chat_of("g1"), 来源.GROUP)
    核("登记正常：私聊仍认私聊", 来源.chat_of("p1"), 来源.PRIVATE)
    核("登记正常：没登记还是私聊（原有约定，不误伤）", 来源.chat_of("没登记"), 来源.PRIVATE)

    os.environ["SRC_MAP"] = str(根 / "不存在.json")
    来源._cache["mtime"] = None
    核("文件不在（真没登记过）：照旧私聊", 来源.chat_of("sid1"), 来源.PRIVATE)
finally:
    if 旧 is None:
        os.environ.pop("SRC_MAP", None)
    else:
        os.environ["SRC_MAP"] = 旧
    来源._cache["mtime"] = None
    临时.cleanup()

print("\n合计：过 %d，红 %d" % (好, 坏))
sys.exit(0 if 坏 == 0 else 1)
