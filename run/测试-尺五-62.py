# -*- coding: utf-8 -*-
"""尺五（通电验收）第 62 步两条的测试：点名缺值不许放开到全部、同秒两份结果都要在。

不跑四把、不跑条目表里的命令、不写 state：
  · 缺值只在参数解析阶段就退 2，碰不到读条目；
  · 跑全趟时把 读条目／跑四把／跑一条／存账／上一份 换成替身，只验调度；
  · 结果账写到 tempfile，跑完自己清。
跑法（工作区根下）：
  python .dsh-switchman\\run\\测试-尺五-62.py
退 0 = 全过，退 1 = 有不过。
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "共用", "工具柜", "尺五-通电.py")
spec = importlib.util.spec_from_file_location("尺五通电", 脚本)
尺 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(尺)

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


def 跑(fn, 参数=None):
    """把打印收起来，回 (退出码, 全部打印)；参数走 sys.argv（main 自己读）。"""
    缓 = io.StringIO()
    旧 = sys.argv
    sys.argv = ["尺五-通电.py"] + list(参数 or [])
    try:
        with contextlib.redirect_stdout(缓):
            try:
                码 = fn()
            except SystemExit as e:
                码 = e.code
    finally:
        sys.argv = 旧
    return 码, 缓.getvalue()


条1 = {"号": 1, "标题": "甲", "落地判据": {"类型": "命令", "命令": '{py} -c "pass"'}}
条2 = {"号": 2, "标题": "乙", "落地判据": {"类型": "命令", "命令": '{py} -c "pass"'}}
重件条 = {"号": 86, "标题": "重件", "落地判据": {"类型": "命令", "命令": '{py} -c "pass"'}}

真 = {k: getattr(尺, k) for k in ("读条目", "跑四把", "跑一条", "存账", "上一份", "结果目录", "今")}
try:
    # ── 1. --只 缺值：明确报错退非 0，绝不默认全跑 ─────────────────────────
    码, 文 = 跑(尺.main, ["--只"])
    核("--只 在末尾没给值：退 2", 码, 2)
    含("--只 缺值：说清缺值", 文, "缺值")
    含("--只 缺值：说明缺值不等于全跑", 文, "缺值不等于全跑")

    码, 文 = 跑(尺.main, ["--只", "--页"])
    核("--只 后面跟下一个选项：退 2", 码, 2)
    含("--只 吃掉 --页：说清缺值", 文, "缺值")

    码, 文 = 跑(尺.main, ["--只", "，"])
    核("--只 后面没有有效号：退 2", 码, 2)
    含("--只 空号：说清没给出有效条目号", 文, "没给出有效的条目号")

    # ── 2. 点名只跑一条：没被放开到全部 ───────────────────────────────────
    跑过 = []

    def 假跑一条(条, 允许重建=False):
        跑过.append(条["号"])
        return {"号": 条["号"], "标题": 条.get("标题", ""), "结论": "过",
                "说明": "退 0（期望 0）", "原话": ""}

    尺.读条目 = lambda: [条1, 条2]
    尺.跑四把 = lambda: (0, "四把假过", 0.1)
    尺.跑一条 = 假跑一条
    尺.存账 = lambda 次们, 码, 话: "结果-假.json"
    尺.上一份 = lambda: None

    码, 文 = 跑(尺.main, ["--只", "1"])
    核("--只 1：退 0", 码, 0)
    核("--只 1：只跑了号 1，没放开到全部", 跑过, [1])
    含("--只 1：总结写「跑了 1 条」", 文, "跑了 1 条")

    跑过[:] = []
    码, 文 = 跑(尺.main, ["--只", "999"])
    核("--只 999：一个都不在待跑，退 3", 码, 3)
    核("--只 999：什么都没跑", 跑过, [])
    含("--只 999：说清一个都不在", 文, "一个都不在待跑里")

    # ── 3. 只有跳过：退 3，且结论里看得出来 ───────────────────────────────
    尺.跑一条 = 真["跑一条"]
    尺.读条目 = lambda: [重件条]
    跑过[:] = []
    码, 文 = 跑(尺.main, [])
    核("全是跳过：退 3（不拿 0 冒充成功）", 码, 3)
    核("全是跳过：一条都没真跑", 跑过, [])
    含("全是跳过：写「全是跳过」", 文, "全是跳过")
    含("全是跳过：写实际验了 0 条", 文, "实际验了 0 条")

    # ── 4. 同一秒两次结果账：两份都在，上一份是后跑的那份 ─────────────────
    尺.存账 = 真["存账"]
    尺.上一份 = 真["上一份"]
    夹 = tempfile.mkdtemp(prefix="尺五-账-")
    尺.结果目录 = 夹
    尺.今 = lambda: datetime(2026, 12, 3, 8, 0, 0)
    名1 = 尺.存账([{"号": 1, "结论": "过"}], 0, "四把过")
    名2 = 尺.存账([{"号": 2, "结论": "不过"}], 0, "四把过")
    核("同秒两份：文件名不同", 名1 != 名2, True)
    核("同秒两份：第一份叫原份", 名1, "结果-20261203-080000.json")
    核("同秒两份：第二份带递增号", 名2, "结果-20261203-080000_02.json")
    核("同秒两份：两个文件都在", (os.path.isfile(os.path.join(夹, 名1)),
                                  os.path.isfile(os.path.join(夹, 名2))), (True, True))
    with io.open(os.path.join(夹, 名1), encoding="utf-8") as f:
        账1 = json.load(f)
    with io.open(os.path.join(夹, 名2), encoding="utf-8") as f:
        账2 = json.load(f)
    核("同秒两份：内容没有互相覆盖", (账1["结果"][0]["号"], 账2["结果"][0]["号"]), (1, 2))
    上 = 尺.上一份()
    核("同秒两份：上一份拿到后跑的那份", (上[0], 上[1]["结果"][0]["号"]), (名2, 2))
    shutil.rmtree(夹, ignore_errors=True)
finally:
    for k, v in 真.items():
        setattr(尺, k, v)

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
