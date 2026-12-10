# -*- coding: utf-8 -*-
"""生成调用清单（全审第 63 条第 5、6 条）：
  · 别名表为空不再整份跳过，`模块.写轴.读轴` 这种直接调用照样数得到；
  · 认不出的属性调用标「未知」，不许写成「没人叫」；
  · 参数认不得就退 2，一个字节都不写。
跑法（工作区根下）：
  python .dsh-switchman\\run\\测试-调用清单-63.py
退 0 = 全过，退 1 = 有不过。
"""
import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "生成调用清单.py")
spec = importlib.util.spec_from_file_location("生成调用清单63", 脚本)
生成 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(生成)

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


夹 = tempfile.mkdtemp(prefix="调用清单-63-")
真文件们 = 生成._文件们
真各间, 真一间, 真调用点全, 真清单路 = 生成.各间, 生成.一间, 生成.调用点全, 生成.清单路
try:
    def 写(名, 文):
        路 = os.path.join(夹, 名)
        with open(路, "w", encoding="utf-8") as f:
            f.write(文)
        return 路

    # ── 五之一：空别名表 + 模块.X.Y 直接调用 ────────────────────────────
    甲 = 写("甲.py", "import 模块\n模块.写轴.读轴()\n")
    生成._文件们 = lambda: [甲]
    点, 未知, _名调 = 真调用点全()
    核("空别名表也数得到 模块.写轴.读轴", ("写轴", "读轴") in 点, True)
    核("这条是直接调用，不算未知", "读轴" in 未知, False)

    # ── 五之二：import 模块.写轴 as 写轴 这种别名也认 ────────────────────
    乙 = 写("乙.py", "import 模块.写轴 as 写轴\n写轴.读轴()\n")
    生成._文件们 = lambda: [乙]
    点, 未知, _名调 = 真调用点全()
    核("import 模块.写轴 as 写轴 认得出", ("写轴", "读轴") in 点, True)

    # ── 五之三：空别名表 + 认不出的属性调用 → 未知，不是「没人叫」 ──────
    丙 = 写("丙.py", "import 模块\n写轴.读轴()\n")
    生成._文件们 = lambda: [丙]
    点, 未知, _名调 = 真调用点全()
    核("认不出的那条不硬算成某间", ("写轴", "读轴") in 点, False)
    含("认不出的属性名进未知账", 未知.get("读轴"), "丙.py:2")
    生成._文件们 = lambda: [甲]

    # ── 五之四：拼() 对无人叫的条目先写「未知」 ─────────────────────────
    生成.各间 = lambda: ["假间"]
    生成.一间 = lambda _名: [("读轴", "()", "读一段轴")]
    生成.调用点全 = lambda: ({}, {"读轴": ["某.py:9"]}, {})
    文 = 生成.拼()
    含("拼出来标未知", 文, "未知")
    核("没有把未知写成没人用", "外面没人叫（只在测试或自己屋里用）" in 文, False)

    # ── 五之五：条四——靠名字调（共用.调("名", …)）单独记，不并进点名、不许当没人叫 ─
    丁 = 写("丁.py", 'import 共用\n共用.调("读轴")\n')
    生成._文件们 = lambda: [丁]
    _点, _未知, 名调 = 真调用点全()
    核("靠名字调记得到", "读轴" in 名调, True)
    核("靠名字调不并进外面点名", ("写轴", "读轴") in _点, False)
    含("靠名字调记了文件:行", 名调.get("读轴"), "丁.py:2")

    戊 = 写("戊.py", 'import 共用 as _共用\n_共用.调("读轴")\n')
    生成._文件们 = lambda: [戊]
    _点, _未知, 名调2 = 真调用点全()
    核("共用在本文件的别名也认", "读轴" in 名调2, True)

    己 = 写("己.py", 'import 共用\n共用.调(名字)\n')
    生成._文件们 = lambda: [己]
    _点, _未知, 名调3 = 真调用点全()
    核("第一个参数不是常量就不猜", "读轴" in 名调3, False)

    庚 = 写("庚.py", 'import 共用\n共用.取模块("写轴")("读轴")\n')
    生成._文件们 = lambda: [庚]
    _点, _未知, 名调4 = 真调用点全()
    核("取模块(...)(...) 那类不认", "读轴" in 名调4, False)

    生成.各间 = lambda: ["假间"]
    生成.一间 = lambda _名: [("读轴", "()", "读一段轴")]
    生成.调用点全 = lambda: ({}, {}, {"读轴": [("某.py:9", False)]})
    文2 = 生成.拼()
    含("有靠名字调就单列一行", 文2, "靠名字调 1 处：某.py:9")
    核("有靠名字调就不许说没人叫",
       "外面没人叫（只在测试或自己屋里用）" in 文2, False)

    生成._文件们 = lambda: [甲]

    # ── 六：参数认不得就不写文件、退非零 ────────────────────────────────
    单 = os.path.join(夹, "清单.md")
    with open(单, "w", encoding="utf-8") as f:
        f.write("旧内容")
    生成.清单路 = 单
    生成.各间 = lambda: []
    生成.一间 = lambda _名: []
    生成.调用点全 = lambda: ({}, {}, {})

    def 跑(参数):
        缓 = io.StringIO()
        with contextlib.redirect_stdout(缓):
            码 = 生成.main(参数)
        return 码, 缓.getvalue()

    for 参 in (["--乱写"], ["--核", "--多给"], ["--核", "--核"]):
        码, 出 = 跑(参)
        核("认不得的参数 %r 退 2" % (参,), 码, 2)
        含("认不得的参数 %r 说清用法" % (参,), 出, "用法")
        核("认不得的参数 %r 没写文件" % (参,), io.open(单, encoding="utf-8").read(), "旧内容")

    码, _ = 跑([])
    写后 = io.open(单, encoding="utf-8").read()
    核("不带参数才写", (码, 写后.startswith("# 调用清单")), (0, True))
finally:
    生成._文件们 = 真文件们
    生成.各间, 生成.一间, 生成.调用点全, 生成.清单路 = 真各间, 真一间, 真调用点全, 真清单路
    shutil.rmtree(夹, ignore_errors=True)

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
