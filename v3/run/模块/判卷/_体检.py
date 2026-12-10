# coding: utf-8
# DECISION: 判据不搬，spawn 下架区原脚本，只搬「从哪儿起、跟谁交代」 | when: 2026-11-14 | cause: 二／三／四／五的判据原样躺在 V2 脚本里，V3 没有对应门；路径一律问 路径（木木 14 口径）
# DECISION: 单件超时封死 600 秒（check-refs 900），不许回 1800 | when: 2026-11-14 | cause: 改同进程后没有外层总闸，单件放大最坏让开机补跑堵近两小时（复审第 5 条）
"""二·页账／三·引用／四·无键／五·三柱：跑下架区里那几件只读体检，把点名行捞出来跟上一轮比。

为什么还要 spawn：这三件的判据（逐字对页、轴页配对、断链、轴缝）原样躺在 V2 脚本里，
V3 没有对应门；判据不许改，所以只搬「从哪儿起、跟谁交代结果」这两层。
按木木 2026-11-14 的口径「确实必须 spawn 的，路径要问 路径 模块，不许写死」：
脚本位置问 ``路径.下架区()``、解释器问 ``路径.解释器()``、cwd 问 ``路径.根()``，
这个文件里没有一句写死的路径。跟老版的差别只有一处：不再 print，回 (码, 末)。
"""
import os
import re
import subprocess

from 共用.册 import 路径

from . import _账


def _没跑成(出):
    """这一趟是「程序没跑成」还是脚本自己下的结论：跑超时／起不来／找不到程序都算没跑成。

    2026-12-01 全审第 6 步第 1 条：跑() 对超时和崩都回 1，跟老脚本「退 1＝有发现」同码；
    只看退出码分不出来，必须认这几句原话。
    """
    s = str(出 or "")
    return ("跑超时" in s) or ("跑不起来" in s) or ("找不到程序" in s)


def 跑(脚本, 参数=None, 超时=600):
    """跑下架区里一个只读脚本，回 (退出码, 输出全文)。跑不起来不算崩，退 1 带原因。

    超时默认 600 秒，跟老 ``_共用.跑`` 一字不差；``check-refs`` 那一件显式给 900
    （老版就是这么写的）。**不许再回 1800**：同进程的闸没有外层总闸了，单件一放大，
    开机补跑最坏能堵近两小时（复审第 5 条）。
    """
    参数 = 参数 or []
    路 = os.path.join(str(路径.下架区()), 脚本)
    if not os.path.isfile(路):
        return 1, "找不到程序：%s" % 路
    命 = [str(路径.解释器()), 路] + [str(a) for a in 参数]
    环境 = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    try:
        结 = subprocess.run(命, cwd=str(路径.根()), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=超时, env=环境)
        return 结.returncode, (结.stdout or "") + (结.stderr or "")
    except subprocess.TimeoutExpired:
        return 1, "跑超时（%d 秒）：%s" % (超时, 脚本)
    except Exception as e:  # noqa: BLE001 —— 起不来按「没跑成」收，不掀整趟闸
        return 1, "跑不起来：%s（%s）" % (脚本, e)


def 页账():
    """二·页账：今天的页跟轴对不对得上。回 (码, 末)。"""
    点名 = "二-页账"
    今 = _账.今天()
    码1, 出1 = 跑("check-pages.py", 超时=600)
    码2, 出2 = 跑("轴页对账.py", ["--day", 今], 超时=600)
    # 2026-12-01 全审第 6 步第 1 条：原来超时也退 1，被当成脚本「有发现」的正常范围，
    # 发现 被算成空、写回 上次清单，下一轮整页都报「新增」。没跑成就停，不碰状态。
    没成 = [(名, 出) for 名, 出 in (("check-pages", 出1), ("轴页对账", 出2)) if _没跑成(出)]
    if 没成:
        坏话 = "；".join("%s 没跑成：%s" % (名, (出 or "").strip()[:160]) for 名, 出 in 没成)
        _账.落账(点名, "页账这一轮没跑成，没动上次清单。\n\n" + 坏话)
        return 1, "页账没跑成：" + 坏话

    # check-pages 的正文几乎都是「逐字对上」的流水，只有「不过 N」才是结论
    不过 = 0
    页数 = ""
    for 行 in (出1 or "").splitlines():
        s = 行.strip()
        if s.startswith("页 "):
            页数 = s
            if "不过" in s:
                try:
                    不过 = int(s.split("不过")[-1].strip().split()[0])
                except Exception:
                    不过 = 0
    发现 = []
    if 不过:
        发现 += [x for x in _账.挑发现(出1)
               if "全部逐字对上" not in x and "基准：" not in x]
        if not 发现:
            发现.append("页账不过 %d 页（check-pages 没点名是哪几页）" % 不过)
    # 轴页对账把「有轴无页 / 有页无轴」标在行尾
    发现 += [x for x in (出2 or "").splitlines() if "←" in x]
    状 = _账.读状态()
    新增, 已消, _没变 = _账.比上次(点名, 发现, 状 or {})
    if 状 is not None:                      # 读不动就不写：不拿默认值盖真账
        状.setdefault("上次清单", {})[点名] = 发现[:300]
        _账.写状态(状)

    行 = "页账：%s；点名 %d 条（新增 %d、销掉 %d）。check-pages 退 %d，轴页对账 退 %d。" % (
        页数 or "没报页数", len(发现), len(新增), len(已消), 码1, 码2)
    if 状 is None:
        行 += "（状态读不动，这一轮没记上次清单：%s）" % (_账.坏证() or "被锁或没权限")
    _账.落账(点名, 行 + "\n\n" +
            ("新增：\n" + "\n".join("- " + x for x in 新增) + "\n\n" if 新增 else "") +
            ("这一轮点名：\n" + "\n".join("- " + x for x in 发现) if 发现 else "没点名。"))
    if 码1 not in (0, 1, 3) or 码2 not in (0, 1, 3):
        return (1 if not 发现 else 3), 行
    return (3 if 发现 else 0), 行


def 引用():
    """三·引用：纸上写的路径还找不找得到；只看新增。回 (码, 末)。"""
    点名 = "三-引用"
    码, 出 = 跑("check-refs.py", 超时=900)
    if _没跑成(出):
        return 1, 出
    if 码 not in (0, 1, 3):
        return 1, "check-refs.py 这次不像在报断链（退 %d）：%s" % (码, (出 or "").strip()[:200])

    发现 = _账.挑发现(出)
    状 = _账.读状态()
    新增, 已消, _没变 = _账.比上次(点名, 发现, 状 or {})
    if 状 is not None:
        状.setdefault("上次清单", {})[点名] = 发现[:300]
        _账.写状态(状)

    头 = [x for x in (出 or "").splitlines() if x.strip().startswith("查了")]
    行 = "引用：%s；断链 %d 条（新增 %d、销掉 %d）。" % (
        头[0].strip() if 头 else "它没报扫了几份", len(发现), len(新增), len(已消))
    if 状 is None:
        行 += "（状态读不动，这一轮没记上次清单：%s）" % (_账.坏证() or "被锁或没权限")
    _账.落账(点名, 行 + "\n\n" +
            ("新增：\n" + "\n".join("- " + x for x in 新增) + "\n\n" if 新增 else "") +
            ("销掉：\n" + "\n".join("- " + x for x in 已消) + "\n\n" if 已消 else "") +
            ("这一轮点名：\n" + "\n".join("- " + x for x in 发现) if 发现 else "没断链。"))
    return (3 if 发现 else 0), 行


def 无键():
    """四·无键段与轴缝：段写了轴上没这一行，或者两段中间断了档。回 (码, 末)。"""
    点名 = "四-无键"
    码, 出 = 跑("axis-gap.py", ["--cwd", str(路径.根())], 超时=600)
    if _没跑成(出):
        return 1, 出

    发现 = _账.挑发现(出)
    计数 = ""
    for 行 in 发现:
        if 行.startswith("同页重叠"):
            计数 = 行
    发现 = [x for x in 发现 if not x.startswith("同页重叠")]
    状 = _账.读状态()
    新增, 已消, _没变 = _账.比上次(点名, 发现, 状 or {})
    if 状 is not None:
        状.setdefault("上次清单", {})[点名] = 发现[:300]
        _账.写状态(状)

    行 = "无键段与轴缝：点名 %d 条（新增 %d、销掉 %d），axis-gap 退 %d。%s" % (
        len(发现), len(新增), len(已消), 码, ("数：" + 计数) if 计数 else "")
    if 状 is None:
        行 += "（状态读不动，这一轮没记上次清单：%s）" % (_账.坏证() or "被锁或没权限")
    _账.落账(点名, 行 + "\n\n" +
            ("新增：\n" + "\n".join("- " + x for x in 新增) + "\n\n" if 新增 else "") +
            ("这一轮点名：\n" + "\n".join("- " + x for x in 发现) if 发现 else "没缝。"))
    if 码 not in (0, 1, 2, 3):
        return 1, 行
    return (3 if 发现 else 0), 行


def _取栏(全, 名):
    """从 doctor 的输出里取「名 值」：值到三个空格、``/`` 分隔或行尾止。

    doctor 的每一柱是「项 值 / 项 值 …   ✓／✗ …」：项之间拿 `` / `` 隔，红绿前面是三个空格。
    """
    m = re.search(re.escape(名) + r"\s*(.*?)(?=\s{3,}|\s/\s|$)", 全, re.M)
    return (m.group(1).strip() if m else "")


def 三柱():
    """五·三柱：可重切／草稿键比／三样日期／库里的轴账。判据原样留在 doctor.py 里，这儿只搬结果。

    为什么还是 spawn（照 WB 2026-11-16 回执的口径）：这四栏的判据——页里留着原件时正文能不能
    逐字重切、正本与草稿的键比、三样日期跨天、``记忆\\轴\\*.md`` 与库里 ``kind='轴'`` 的差——
    全写死在下架区 ``doctor.py`` 里，V3 没有对应门，判据不许改，所以只搬「从哪儿起、跟谁
    交代结果」这两层，跟上面三件一个路子；位置问 ``路径.下架区()``，一句写死的都没有。
    只抄这四栏的红：``[页]``／``[轴]`` 里别的红（页账不过、AXIS-MISSING 占位、拒绝记录、
    欠账）二·页账和别的账已经在报，搬过来就是同一件事报两遍。
    """
    点名 = "五-三柱"
    今 = _账.今天()
    码, 出 = 跑("doctor.py", ["--day", 今], 超时=600)
    if _没跑成(出):
        return 1, 出
    if 码 not in (0, 1, 2, 3):
        return 1, "doctor.py 这次不像在体检（退 %d）：%s" % (码, (出 or "").strip()[:200])

    全 = 出 or ""
    可重切 = _取栏(全, "可重切")
    三样 = _取栏(全, "三样日期")
    m = re.search(r"键比\s*正本\s*(\d+)\s*个\s*/\s*草稿\s*(\d+)\s*个", 全)
    键正, 键草 = (m.group(1), m.group(2)) if m else ("", "")
    m = re.search(r"正本\s*(\d+)\s*/\s*库里\s*(\d+)", 全)
    库正, 库数 = (m.group(1), m.group(2)) if m else ("", "")
    if not (可重切 or 键正 or 库正):
        # 跑起来了但一栏都没解析出来：报「判不了」，不许当绿（复审第 7 条的思路）
        return 1, "doctor.py 跑完了但四栏一栏也没解析出来（退 %d）：%s" % (码, 全.strip()[:200])

    发现 = []
    for 行 in 全.splitlines():
        if "✗" not in 行:
            continue
        for 段 in 行.split("✗", 1)[1].split("；"):
            s = 段.strip()
            if any(k in s for k in ("可重切", "键比", "唯一键", "三样日期", "库里")):
                发现.append(s)
    状 = _账.读状态()
    新增, 已消, _没变 = _账.比上次(点名, 发现, 状 or {})
    if 状 is not None:
        状.setdefault("上次清单", {})[点名] = 发现[:300]
        _账.写状态(状)

    行 = ("三柱：可重切 %s；键比 正本 %s / 草稿 %s；三样日期 %s；"
          "库里 kind='轴' 正本 %s / 库里 %s。点名 %d 条（新增 %d、销掉 %d），doctor 退 %d。") % (
        可重切 or "没报", 键正 or "?", 键草 or "?", 三样 or "没报",
        库正 or "?", 库数 or "?", len(发现), len(新增), len(已消), 码)
    if "空壳名单缺/过期" in 全:
        行 += "（空壳名单缺/过期：键比里那层空壳过滤这一轮没生效，红了先看空壳账）"
    if 状 is None:
        行 += "（状态读不动，这一轮没记上次清单：%s）" % (_账.坏证() or "被锁或没权限")
    _账.落账(点名, 行 + "\n\n" +
            ("新增：\n" + "\n".join("- " + x for x in 新增) + "\n\n" if 新增 else "") +
            ("销掉：\n" + "\n".join("- " + x for x in 已消) + "\n\n" if 已消 else "") +
            ("这一轮点名：\n" + "\n".join("- " + x for x in 发现) if 发现 else "三柱都干净。"))
    return (3 if 发现 else 0), 行
