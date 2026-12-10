# -*- coding: utf-8 -*-
"""剥会话的回归（2026-12-03 全审第 1、2 条）。

一、去重键原来取「前 120 字 + 总字数」：两段不同的话开头一样长就撞，乙段被吞。
   现在按整段内容的指纹判重，只有真正一模一样的注入才算重复。
二、JSONL 一行可以是合法的 JSON 列表；排序键在类型校验之前就调 .get，会
   AttributeError 把整批会话带崩。现在先判类型再取。

跑法（脚本本体是模块级代码，只能起子进程跑；只造临时目录，不碰真语料）：

    python .dsh-switchman\\v3\\run\\共用\\册\\测试_剥会话.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

这里 = Path(__file__).resolve()
run根 = 这里.parents[2]
脚本 = 这里.parent / "剥会话.py"

好 = 坏 = 0


def 核(名, 得, 该):
    global 好, 坏
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏 += 1
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


前缀 = "甲" * 120
甲 = 前缀 + "AAAA"
乙 = 前缀 + "BBBB"          # 与甲同前缀、同长度，内容不同


def _事件(类型, 毫秒, 文本=None):
    if 文本 is None:
        return {"type": 类型, "time": 毫秒}
    return {"type": 类型, "time": 毫秒,
            "data": {"message": {"content": [{"type": "text", "text": 文本}]}}}


def main():
    临时 = tempfile.TemporaryDirectory()
    try:
        原始 = Path(临时.name) / "raw"
        出 = Path(临时.name) / "out"
        原始.mkdir()
        行们 = [
            {"type": "session", "createdAt": 1764000000000, "delegationDepth": 0},
            _事件("user/message", 1764000001000, 甲),
            [1, 2, 3],                       # 合法 JSON 列表：老代码在 sort 里崩
            _事件("user/message", 1764000002000, 乙),
            _事件("user/message", 1764000003000, 甲),   # 真重复：仍该被吞
        ]
        (原始 / "aaaaaaaa.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in 行们) + "\n",
            encoding="utf-8")

        环境 = dict(os.environ)
        环境["PYTHONPATH"] = str(run根)
        环境["PYTHONIOENCODING"] = "utf-8"
        果 = subprocess.run([sys.executable, str(脚本), str(原始), str(出)],
                            capture_output=True, text=True, encoding="utf-8",
                            cwd=str(run根), env=环境, timeout=120)
        核("列表事件没把整批带崩（退出码 0）", 果.returncode, 0)
        语料 = (出 / "corpus" / "aaaaaaaa.md").read_text(encoding="utf-8")
        核("同前缀同长度的两段都在（乙没被吞）",
           [段 in 语料 for 段 in ("AAAA", "BBBB")], [True, True])
        核("只有两个段头（一份真重复仍被吞）", 语料.count("## [aaaaaaaa-"), 2)
        报 = (出 / "origin-report.md").read_text(encoding="utf-8")
        核("重复注入计数报 1", "剔掉的重复注入 1 次" in 报, True)
    finally:
        临时.cleanup()

    print("\n合计：过 %d，红 %d" % (好, 坏))
    return 0 if 坏 == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
