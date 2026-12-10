# coding: utf-8
"""标色：按门二账给轴上每一段打「色」。

数据源只读 `.dsh-switchman\\state\\门二.jsonl`（一行一条 JSON）。按 (天, 会话, 段起毫秒)
分组，同一组取**最后写的一条**（账是追加的，扫一遍记住最后一条就够了）。档 → 色：

    绿              -> 绿
    红              -> 红
    黄-写漏 / 黄-挂错 -> 黄-未核
    跳过 / 没记录     -> 默认不写；--补灰 才写「未判」

已经写着「黄-已核：…」的行**绝不许**被自动改回「黄-未核」或「绿」（除非 --强制）——
贴了黄就得核，核完那句话永远留着，是来历。

写盘只走轴正本唯一入口：模块.写轴._写 -> 共用.调("写正本")。做法跟 抄页起止 同一类：
读这一天原文、定位那一行、换掉那一行、整份交过去；绝不自己 io.open 正本。

跑法（工作区根下）：
    python .dsh-switchman\\v3\\run\\标色.py [--天 2026-12-09] [--写] [--补灰] [--强制] [--json]

人工核完直接落结论（一次只认一段，--天 + --段起，必要时再给 --会话）：
    python .dsh-switchman\\v3\\run\\标色.py --天 2026-12-09 --段起 21:56:23 \\
        --结论 "一句话" --写
    色写成「黄-已核：<那句话>」；这是人手的判定，以后再跑自动标色不会把它改回去。

补判（把「没色」变成会被追的欠账，木木 2026-12-10 03:25 定；G 03:31 收紧）：
    python .dsh-switchman\\v3\\run\\标色.py --补判 [N] [--写]
    只扫 2026-12-10 起、最近 N 天（默认 3）没有色栏的段；12-08、12-09 旧账不进窗口。
    账上已经有这一段的结论 → 只按账补色，不再跑比对，绝不记第二行；
    账上没有结论 → 用门二现成的口（import 调，不起子进程）跑一次，判成了记一行并补色；
    取不到摘要（退 2）就记一笔 state\\判欠账.jsonl，到此为止，不再追。
    默认干跑，--写 才真跑真标。

不给 --写 就是干跑，只报要改什么。退码：0 有东西可改（干跑）/已改；3 全都已是最新、
无可改；1 出错（说清卡在哪）。
"""
import argparse
import datetime
import json
import os
import re
import sys

此处 = os.path.dirname(os.path.abspath(__file__))
if 此处 not in sys.path:
    sys.path.insert(0, 此处)

from 模块 import 写轴 as 写轴模块  # noqa: E402

账相对 = os.path.join(".dsh-switchman", "state", "门二.jsonl")
欠账相对 = os.path.join(".dsh-switchman", "state", "判欠账.jsonl")
# 木木 2026-12-10 03:25：旧段（11-01～12-09）的灰不补；从今天这刀起才追。
补判起日 = "2026-12-10"


class 标色错(Exception):
    """标色出错：说清卡在哪，往上交给出错那一层。"""


def _根(根):
    """工作区根：不给就从本文件位置往上推（run → v3 → .dsh-switchman → 工作区）。"""
    if 根:
        return os.path.abspath(os.path.expanduser(str(根)))
    return os.path.dirname(os.path.dirname(os.path.dirname(此处)))


def 读账(根):
    """扫门二账 → {(天, 会话前8, 段起毫秒): 最后一条记录}；文件不在算空账。"""
    路 = os.path.join(_根(根), 账相对)
    账 = {}
    try:
        with open(路, encoding="utf-8") as f:
            for 行 in f:
                行 = 行.strip()
                if not 行:
                    continue
                try:
                    条 = json.loads(行)
                except ValueError:
                    continue
                if not isinstance(条, dict):
                    continue
                try:
                    键 = (str(条["天"]), str(条.get("会话") or "")[:8],
                         int(条["段起毫秒"]))
                except (KeyError, TypeError, ValueError):
                    continue
                账[键] = 条
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise 标色错("门二账读不出来：%s（%s）" % (路, e)) from None
    return 账


def 档到色(档, 补灰=False):
    """门二的档 -> 轴上的色；跳过 / 没记录默认不写（回空串）。"""
    档 = str(档 or "").strip()
    if 档 == "绿":
        return "绿"
    if 档 == "红":
        return "红"
    if 档.startswith("黄"):
        return "黄-未核"
    if 补灰:
        return "未判"          # 跳过 / 记录认不出：灰，补判入口
    return ""


def _现色(行):
    """一行轴现在写着的色；没有回空串。"""
    m = 写轴模块.RE_LINE.match(行 or "")
    if not m:
        return ""
    return str(写轴模块._拆栏(m.group(4)).get(写轴模块.FIELD_COLOR) or "")


def _认行(轴行, 起字, 会话):
    """按 (起秒, 会话) 认出这一行 -> (下标, 因)；认不到回 (-1, 因)。"""
    中 = [i for i, l in enumerate(轴行) if 写轴模块._同键(l, 起字, 会话)]
    if len(中) == 1:
        return 中[0], ""
    if len(中) > 1:
        return -1, "同一段认出 %d 行，不猜" % len(中)
    return -1, "轴上认不到 %s 这一行（会话 %s）" % (起字, 会话)


def _落一天(路, 原行们, 序, 改们, 根正, 缘由):
    """把这一天要改的行换进原文，整份交唯一写入口；返回 (码, 话)。

    跟 抄页起止 一个做法：定位那一行、换掉那一行、原文其余字节不动，过 写正本。
    """
    for 条 in 改们:
        原行们[序[条["下标"]]] = 条["新行"]
    新文 = "\n".join(原行们) + "\n"
    首 = 改们[0]
    落 = {}
    房钩 = lambda 天_, 行们_: 写轴模块._门房看(  # noqa: E731
        天_, 首["会话"], 首["起"], 首["止字"], "", 根正)
    码, 话, _备份 = 写轴模块._写(
        路, 新文, 落, 房钩, 写轴模块._四格发号, 缘由=缘由, 谁="二夏（标色）")
    if 码 == 0 and 写轴模块._是生产轴根(根正):
        # 2026-12-10 木木：写了色就得把视图一起刷（写正本那层不带刷视图）。
        # 视图是生成物，刷不上只记丧，绝不把已经落好的天正本带崩。
        try:
            写轴模块._刷视图(根正)
        except Exception:  # noqa: BLE001 —— 视图是旁路，失败不许挡已经落好的色
            pass
    return 码, 话


def _标一批(根, 要标, 写, 补灰, 强制, 轴根):
    """要标 = [(天, 门二记录)]；按天分组，一天只写一次。返回 {码, 改, 错}。"""
    按天 = {}
    for 天, 条 in 要标:
        按天.setdefault(str(天), []).append(条)
    改们, 错们 = [], []
    try:
        根正 = 写轴模块._轴根(轴根)
    except (ValueError, FileNotFoundError) as e:
        错们.append(str(e))
        return {"码": 1, "改": 改们, "错": 错们}

    for 天 in sorted(按天):
        条们 = sorted(按天[天], key=lambda x: int(x.get("段起毫秒") or 0))
        try:
            路, 存在, 轴行, _债 = 写轴模块._读天轴(天, 根正)
        except (ValueError, FileNotFoundError) as e:
            错们.append("%s：读轴失败（%s）" % (天, e))
            continue
        if not 存在:
            错们.append("%s：正本轴不在（%s）" % (天, 路))
            continue
        原文 = 写轴模块._读文本(路)
        原行们 = 原文.splitlines()
        序 = [k for k, l in enumerate(原行们) if 写轴模块._是段行(l)]
        if len(序) != len(轴行):
            # 读出来的段行跟原文对不上：宁可不写，也不猜是哪一行。
            错们.append("%s：轴行列表跟原文对不上（%d 对 %d），这一天一行都没动"
                         % (天, len(轴行), len(序)))
            continue
        本天改 = []
        for 条 in 条们:
            会话 = str(条.get("会话") or "")[:8]
            try:
                起字 = 写轴模块._毫秒时分(int(条["段起毫秒"]))
            except (KeyError, TypeError, ValueError):
                错们.append("%s：这条门二记录的段起毫秒认不出（%r）"
                            % (天, 条.get("段起毫秒")))
                continue
            新色 = 档到色(条.get("档"), 补灰)
            if not 新色:
                continue                      # 跳过 / 无记录：默认不写
            i, 因 = _认行(轴行, 起字, 会话)
            if i < 0:
                错们.append("%s %s：%s" % (天, 起字[:5], 因))
                continue
            旧行 = 轴行[i]
            旧色 = _现色(旧行)
            if 旧色.startswith("黄-已核：") and not 强制:
                continue                      # 核过的话永远留着，除非明说 --强制
            if 旧色 == 新色:
                continue
            新行 = 写轴模块.换色(旧行, 新色)
            if 新行 == 旧行:
                continue
            # N = 轴上拆出的骨头数，M = 摘要里认到的骨头数（门二账原样带过来，方向别写反）。
            本天改.append({"天": 天, "起": 起字, "旧色": 旧色, "新色": 新色,
                           "N": 条.get("N"), "M": 条.get("M"), "会话": 会话,
                           "段号": 写轴模块._读号(旧行), "下标": i,
                           "旧行": 旧行, "新行": 新行,
                           "止字": 写轴模块._行止(旧行) or ""})
        if not 本天改:
            continue
        # 不同毫秒尾巴的两条记录可能落在同一行：按行去重，留后到的那一条（段起更晚的）。
        按行 = {}
        for 条 in 本天改:
            按行[条["下标"]] = 条
        本天改 = [按行[k] for k in sorted(按行)]
        for 条 in 本天改:
            原行们[序[条["下标"]]] = 条["新行"]
        if not 写:
            改们.extend(本天改)
            continue
        码, 话 = _落一天(路, 原行们, 序, 本天改, 根正, "标色：按门二账打色")
        if 码:
            错们.append("%s：写正本入口拒（码 %s）：%s" % (天, 码, 话))
            continue
        改们.extend(本天改)
    return {"码": 1 if 错们 else (0 if 改们 else 3), "改": 改们, "错": 错们}


def 标一段(根, 天, 段起毫秒, 会话, 写=False, 补灰=False, 强制=False, 轴根=None):
    """只标「这一天 + 这一段」的那一行（门二记完结论在同一进程里叫这一口）。

    返回 {"码","改","错"}：码 0 改了 / 3 本来就不用改 / 1 出错。
    """
    账 = 读账(根)
    键 = (str(天), str(会话 or "")[:8], int(段起毫秒))
    条 = 账.get(键)
    if 条 is None:
        return {"码": 3, "改": [], "错": ["门二账上没有这一段（%s %s %s）"
                                          % (天, str(会话 or "")[:8], 段起毫秒)]}
    return _标一批(根, [(天, 条)], 写, 补灰, 强制, 轴根)


def 标人工(根, 天, 段起, 会话="", 结论="", 写=False, 强制=False, 轴根=None):
    """人工核完，把这一段直接落成「黄-已核：<结论>」（一次只认一段）。

    这是人手写的判定，优先级最高：以后再跑自动标色（没给 --结论 的那种）不会把它改回
    黄-未核／绿／红。已经有别的结论时默认不动（怕把上一句话的来历盖掉），--强制 才换。
    返回 {"码","改","错"}：0 改了 / 3 已经是这一句 / 1 出错（缺参数、认不到、认到多行、写拒）。
    """
    改们, 错们 = [], []
    try:
        天 = 写轴模块._天(天)
    except ValueError as e:
        return {"码": 1, "改": 改们, "错": [str(e)]}
    结论 = str(结论 or "").strip()
    if not 结论:
        return {"码": 1, "改": 改们, "错": ["--结论 是空的：给一句话"]}
    if "\n" in 结论 or "\r" in 结论:
        return {"码": 1, "改": 改们, "错": ["--结论 只能是一行：换行会把轴行切断"]}
    if "｜" in 结论 or "|" in 结论:
        return {"码": 1, "改": 改们, "错": ["--结论 里不能有竖线（｜/|）：它会把轴栏切断"]}
    try:
        起全 = 写轴模块._时分(段起, "段起")
        壳 = 写轴模块._会话(会话) if 会话 else ""
        根正 = 写轴模块._轴根(轴根)
    except (ValueError, FileNotFoundError) as e:
        return {"码": 1, "改": 改们, "错": [str(e)]}
    起字 = 起全.split()[-1]
    起秒 = 写轴模块._秒(起字)
    带秒 = len(起字.split(":")) >= 3
    try:
        路, 存在, 轴行, _债 = 写轴模块._读天轴(天, 根正)
    except (ValueError, FileNotFoundError) as e:
        return {"码": 1, "改": 改们, "错": ["%s：读轴失败（%s）" % (天, e)]}
    if not 存在:
        return {"码": 1, "改": 改们, "错": ["%s：正本轴不在（%s）" % (天, 路)]}
    中 = []
    for i, l in enumerate(轴行):
        m = 写轴模块.RE_LINE.match(l)
        if not m or (壳 and m.group(3) != 壳):
            continue
        s = 写轴模块._秒(写轴模块._行起(l) or m.group(1))
        if s < 0:
            continue
        if (带秒 and s == 起秒) or (not 带秒 and s // 60 == 起秒 // 60):
            中.append(i)
    if not 中:
        return {"码": 1, "改": 改们,
                "错": ["%s：轴上认不到 %s 这一行%s"
                       % (天, 起字, ("（会话 %s）" % 壳) if 壳 else "")]}
    if len(中) > 1:
        return {"码": 1, "改": 改们,
                "错": ["%s %s：认到 %d 行，把 --段起 给到秒，或加 --会话"
                       % (天, 起字, len(中))]}
    i = 中[0]
    旧行 = 轴行[i]
    旧色 = _现色(旧行)
    新色 = "黄-已核：" + 结论
    if 旧色 == 新色:
        return {"码": 3, "改": 改们, "错": 错们}
    if 旧色.startswith("黄-已核：") and not 强制:
        return {"码": 1, "改": 改们,
                "错": ["%s %s：这一段已经有结论（%s）；要换传 --强制" % (天, 起字, 旧色)]}
    新行 = 写轴模块.换色(旧行, 新色)
    原文 = 写轴模块._读文本(路)
    原行们 = 原文.splitlines()
    序 = [k for k, l in enumerate(原行们) if 写轴模块._是段行(l)]
    if len(序) != len(轴行):
        return {"码": 1, "改": 改们,
                "错": ["%s：轴行列表跟原文对不上（%d 对 %d），没写"
                       % (天, len(轴行), len(序))]}
    条 = {"天": 天, "起": 起字, "旧色": 旧色, "新色": 新色, "N": None, "M": None,
          "会话": 写轴模块.RE_LINE.match(旧行).group(3),
          "段号": 写轴模块._读号(旧行), "下标": i, "旧行": 旧行, "新行": 新行,
          "止字": 写轴模块._行止(旧行) or ""}
    if 写:
        码, 话 = _落一天(路, 原行们, 序, [条], 根正, "标色：人工核完落结论")
        if 码:
            return {"码": 1, "改": 改们,
                    "错": ["%s：写正本入口拒（码 %s）：%s" % (天, 码, 话)]}
    return {"码": 0, "改": [条], "错": 错们}


def _补判天们(根正, 天数, 起日, 只天=None):
    """补判要扫的天：只从 2026-12-10 起——12-08、12-09 是旧账，不进窗口。"""
    try:
        起日 = 写轴模块._天(起日) if 起日 else 补判起日
    except ValueError as e:
        raise 标色错("补判起日不对：%s" % e) from None
    起日 = max(起日, 补判起日)          # 只从这一天起，谁也别往前扩
    if 只天:
        天 = 写轴模块._天(只天)
        return [天] if 天 >= 起日 else []
    try:
        数 = int(天数)
    except (TypeError, ValueError):
        数 = 3
    if 数 < 1:
        raise 标色错("--补判 的天数至少是 1")
    今天 = datetime.date.today()
    起 = 今天 - datetime.timedelta(days=数 - 1)
    起字 = max(起.isoformat(), 起日)
    止字 = 今天.isoformat()
    return [d for d in 写轴模块._正本天们(根正) if 起字 <= d <= 止字]


def _读欠账(根):
    """读判欠账（只读）；文件不在算空账。"""
    路 = os.path.join(_根(根), 欠账相对)
    出 = []
    try:
        with open(路, encoding="utf-8") as f:
            for 行 in f:
                try:
                    条 = json.loads(行)
                except ValueError:
                    continue
                if isinstance(条, dict):
                    出.append(条)
    except FileNotFoundError:
        return []
    except OSError as e:
        raise 标色错("判欠账读不出来：%s（%s）" % (路, e)) from None
    return 出


def _记欠账(根, 天, 会话, 段起, 原因):
    """往判欠账记一笔（同天/同会话/同段起只记一次，到此为止不再追）；记了回 True。"""
    路 = os.path.join(_根(根), 欠账相对)
    键 = (str(天), str(会话), str(段起))
    for 条 in _读欠账(根):
        if (str(条.get("天")), str(条.get("会话")), str(条.get("段起"))) == 键:
            return False
    os.makedirs(os.path.dirname(路), exist_ok=True)
    行 = {"天": str(天), "会话": str(会话), "段起": str(段起),
          "原因": str(原因), "写于": datetime.datetime.now().isoformat(timespec="seconds")}
    with open(路, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(行, ensure_ascii=False) + "\n")
    return True


def _补判(根, 天数, 起日, 写, 轴根, 只天=None):
    """补判：扫补判天窗里没有色栏的段；默认干跑。

    只补一次，不许反复追（G 2026-12-10 复核）：
      · 门二账上已经有这一段的结论 → 只按账补色，不再跑比对，也绝不往账里记第二行；
      · 账上没有结论 → 用门二现成的口（import 调，不起子进程）跑一次：判成了记一行、
        补上色；退 2（取不到摘要）就记一笔判欠账，到此为止；
      · 已经有判欠账的段不再追（只有账上后来有了结论，才按「只补色」处理）。
    """
    import contextlib
    import io
    try:
        根正 = 写轴模块._轴根(轴根)
        天们 = _补判天们(根正, 天数, 起日, 只天)
    except (ValueError, FileNotFoundError, 标色错) as e:
        return {"码": 1, "判": [], "欠": [], "停": [], "错": [str(e)]}
    if not 天们:
        return {"码": 3, "判": [], "欠": [], "停": [], "错": [],
                "话": "补判天窗里没有正本天（12-08、12-09 旧账不进窗口）"}
    账 = 读账(根)
    # 账上认「这一段」按秒：轴行只写到秒，门二账上的段起毫秒可能带毫秒尾巴。
    账秒 = {}
    for (_天, _会, _毫), _条 in 账.items():
        账秒[(_天, _会, int(_毫) // 1000)] = _条
    欠键 = {(str(x.get("天")), str(x.get("会话")), str(x.get("段起")))
            for x in _读欠账(根)}
    import 门二                     # 先装好；它的 stdout 包装只在 import 时做一次
    判们, 欠们, 停们, 错们 = [], [], [], []

    def _记账(天, 会话, 起绝, 原因, 回码=None, 档=""):
        """记一笔欠账（内存键也加进去，这一趟后面不再追）。"""
        if 写:
            _记欠账(根, 天, 会话, 起绝, 原因)
        欠键.add((str(天), str(会话), str(起绝)))
        欠们.append({"天": 天, "起": 起绝, "会话": 会话, "原因": 原因,
                    "门二码": 回码, "档": 档})

    for 天 in 天们:
        try:
            路, 存在, 轴行, _债 = 写轴模块._读天轴(天, 根正)
        except (ValueError, FileNotFoundError) as e:
            错们.append("%s：读轴失败（%s）" % (天, e))
            continue
        if not 存在:
            continue
        for 行 in 轴行:
            if 写轴模块._记号(行) or _现色(行):
                continue                      # 记号行 / 已经有色的段都不碰
            if 写轴模块._行止(行) in ("", "??"):
                continue                      # 桩不是段
            m = 写轴模块.RE_LINE.match(行)
            if not m:
                continue
            会话 = m.group(3)
            起原 = 写轴模块._行起(行) or m.group(1)
            起绝 = 起原 if " " in 起原 else "%s %s" % (天, 起原)
            键 = (str(天), 会话, 起绝)
            毫 = 写轴模块._本段毫(天, 起原)
            if 毫 is None:
                _记账(天, 会话, 起绝, "段起毫秒认不出（%s）" % 起原)
                continue
            条 = 账秒.get((str(天), 会话, int(毫) // 1000))
            if 条 is not None:
                # 账上已有结论：只补色、不再跑比对，绝不记第二行。
                目标 = 档到色(条.get("档"), 补灰=True) or "未判"
                账毫 = int(条.get("段起毫秒") or 毫)
                if 写:
                    再 = 标一段(根, 天, 账毫, 会话, 写=True, 补灰=True, 轴根=轴根)
                    if int(再.get("码") or 0) == 1:
                        _记账(天, 会话, 起绝,
                              "账上已有结论但标色失败：%s"
                              % "；".join(再.get("错") or [])[:160],
                              档=条.get("档"))
                        continue
                判们.append({"天": 天, "起": 起绝, "旧色": "", "新色": 目标,
                            "N": 条.get("N"), "M": 条.get("M"), "会话": 会话,
                            "段号": 写轴模块._读号(行), "门二码": None,
                            "档": 条.get("档"), "只补色": True})
                continue
            if 键 in 欠键:
                # 已经记过欠账：到此为止，不再追（账上后来有结论的，走上面那一支）。
                停们.append({"天": 天, "起": 起绝, "会话": 会话,
                            "段号": 写轴模块._读号(行)})
                continue
            参数 = ["--天", 天, "--段起毫秒", str(毫), "--会话", 会话,
                    "--根", _根(根)]
            if not 写:
                参数.append("--干跑")
            捕 = io.StringIO()
            异常 = ""
            try:
                with contextlib.redirect_stdout(捕):
                    回码 = 门二.main(参数)
            except Exception as e:  # noqa: BLE001 —— 门二炸了也记成欠账，不反复追
                回码 = 1
                异常 = "%s: %s" % (type(e).__name__, e)
            出 = (捕.getvalue() or 异常).strip()
            判m = re.search(r"：([^｜\n]+)｜N=(\d+)\s+M=(\d+)", 出)
            档 = 判m.group(1) if 判m else ""
            N = int(判m.group(2)) if 判m else None
            M = int(判m.group(3)) if 判m else None
            if 回码 == 0:
                if not 档:
                    _条 = 读账(根).get((str(天), 会话, int(毫)))
                    if _条:
                        档 = str(_条.get("档") or "")
                        N, M = _条.get("N"), _条.get("M")
                目标 = 档到色(档, 补灰=True) or "未判"
                账秒[(str(天), 会话, int(毫) // 1000)] = {
                    "档": 档, "N": N, "M": M, "段起毫秒": 毫}
                if 写:
                    再 = 标一段(根, 天, 毫, 会话, 写=True, 补灰=True, 轴根=轴根)
                    if int(再.get("码") or 0) == 1:
                        _记账(天, 会话, 起绝,
                              "门二判成（%s）但标色失败：%s"
                              % (档 or "没档", "；".join(再.get("错") or [])[:160]),
                              回码=回码, 档=档)
                        continue
                判们.append({"天": 天, "起": 起绝, "旧色": "", "新色": 目标,
                            "N": N, "M": M, "会话": 会话, "段号": 写轴模块._读号(行),
                            "门二码": 回码, "档": 档, "只补色": False})
                continue
            原因 = 出.replace("\n", " ").strip() or ("门二退 %d" % 回码)
            _记账(天, 会话, 起绝, 原因, 回码=回码, 档=档)
            if 回码 != 2:
                错们.append("%s %s：门二退 %d：%s"
                            % (天, _起时分(起绝), 回码, 原因[:160]))
    码 = 1 if 错们 else (0 if (判们 or 欠们) else 3)
    return {"码": 码, "判": 判们, "欠": 欠们, "停": 停们, "错": 错们}


def _起时分(起):
    """轴行的起 -> 「时分」（跨天行带日期时只取钟点前 5 个字）。"""
    return str(起 or "").split()[-1][:5]


def _报告行(条):
    行 = "%s %s %s → %s" % (条["天"], _起时分(条["起"]), 条["旧色"] or "无", 条["新色"])
    if 条.get("N") is None and 条.get("M") is None:
        return 行
    return 行 + " %s/%s" % (
        条.get("N") if 条.get("N") is not None else "?",
        条.get("M") if 条.get("M") is not None else "?")


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True, description="按门二账给轴行打色")
    ap.add_argument("--天", help="只标这一天（YYYY-MM-DD）；不给就扫账里所有天")
    ap.add_argument("--段起", help="人工核完那一段的起（HH:MM[:SS]，可带日期）")
    ap.add_argument("--会话", help="人工核完那一段的会话号（同一时刻不止一段时给）")
    ap.add_argument("--结论", help="人工核完的结论：写成「黄-已核：<这句话>」")
    ap.add_argument("--补判", nargs="?", const=3, type=int, metavar="N",
                    help="补判模式：只扫 2026-12-10 起、最近 N 天（默认 3）没色栏的段；"
                         "账上已有结论只补色、不跑比对；没有结论才跑门二；默认干跑")
    ap.add_argument("--写", action="store_true", help="真写正本；不给就是干跑")
    ap.add_argument("--补灰", action="store_true", help="跳过 / 无记录也写「未判」（灰）")
    ap.add_argument("--强制", action="store_true", help="连「黄-已核：…」也改（默认绝不改）")
    ap.add_argument("--json", action="store_true", help="结果按一行 JSON 出")
    ap.add_argument("--根", help="工作区根（默认从本文件位置往上推）")
    ap.add_argument("--轴根", help="轴正本根（默认 共用.调(\"轴\")/正本）")
    a = ap.parse_args(argv)

    if a.补判 is not None:
        # 补判：把「没色」当欠账追。默认干跑，--写 才真跑真标。
        if a.结论 is not None or a.段起 or a.会话:
            print("标色没跑：--补判 和 --结论 / --段起 / --会话 只能选一种")
            return 1
        if a.补判 < 1:
            print("标色没跑：--补判 的天数至少是 1")
            return 1
        回 = _补判(a.根, a.补判, 补判起日, a.写, a.轴根, a.天)
        判们, 欠们, 停们, 错们 = 回["判"], 回["欠"], 回["停"], 回["错"]
        if a.json:
            print(json.dumps({
                "判": 判们, "欠": 欠们, "停": 停们,
                "合计": {"判": len(判们), "欠": len(欠们), "停": len(停们)},
                "写": bool(a.写), "错": 错们,
            }, ensure_ascii=False))
        else:
            for x in 判们:
                尾 = "账上已有结论，只补色" if x.get("只补色") else ("门二退 %d" % x["门二码"])
                print("%s %s 无 → %s %s/%s（%s）" % (
                    x["天"], _起时分(x["起"]), x["新色"],
                    x["N"] if x["N"] is not None else "?",
                    x["M"] if x["M"] is not None else "?", 尾))
            for x in 欠们:
                print("%s %s 判不了：%s（门二退 %s，%s）" % (
                    x["天"], _起时分(x["起"]), str(x["原因"])[:120],
                    x["门二码"] if x["门二码"] is not None else "?",
                    "记欠账" if a.写 else "会记欠账"))
            for x in 停们:
                print("%s %s 已有欠账，不再追" % (x["天"], _起时分(x["起"])))
            if not 判们 and not 欠们 and not 停们:
                print(回.get("话") or "补判天窗里没有要补的段")
            print("合计：判 %d 段、欠账 %d 段、已有欠账不再追 %d 段%s" % (
                len(判们), len(欠们), len(停们), "，已写" if a.写 else "（干跑，没写）"))
            for x in 错们:
                print("出错：%s" % x)
        return 回["码"]

    if a.结论 is None and (a.段起 or a.会话):
        print("标色没跑：--段起 / --会话 只跟 --结论 一起用（人工核完落结论）")
        return 1
    if a.结论 is not None:
        # 人工核完：一次只认一段（--天 + --段起，必要时再给 --会话）。
        缺 = []
        if not a.天:
            缺.append("--天")
        if not a.段起:
            缺.append("--段起")
        if 缺:
            print("标色没跑：--结论 一次只认一段，缺 %s" % "、".join(缺))
            return 1
        回 = 标人工(a.根, a.天, a.段起, a.会话 or "", a.结论,
                  a.写, a.强制, a.轴根)
    else:
        要天 = ""
        if a.天:
            try:
                要天 = 写轴模块._天(a.天)
            except ValueError as e:
                print("标色没跑：%s" % e)
                return 1
        try:
            账 = 读账(a.根)
        except 标色错 as e:
            print("标色没跑：%s" % e)
            return 1
        要标 = []
        for (天, _会话, _毫), 条 in 账.items():
            if 要天 and 天 != 要天:
                continue
            要标.append((天, 条))
        回 = _标一批(a.根, 要标, a.写, a.补灰, a.强制, a.轴根)
    改们, 错们 = 回["改"], 回["错"]

    if a.json:
        print(json.dumps({
            "改": [{"天": x["天"], "起": x["起"], "旧色": x["旧色"], "新色": x["新色"],
                    "N": x.get("N"), "M": x.get("M"), "会话": x["会话"], "段号": x["段号"]}
                   for x in 改们],
            "合计": len(改们), "写": bool(a.写), "错": 错们,
        }, ensure_ascii=False))
    else:
        for x in 改们:
            print(_报告行(x))
        print("合计：%d 行%s" % (len(改们), "，已改" if a.写 else "（干跑，没写）"))
        for x in 错们:
            print("出错：%s" % x)
    if 错们:
        return 1
    return 0 if 改们 else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
