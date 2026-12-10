# coding: utf-8
# DECISION: 牌子只许四个（子袋／换壳／测试壳／错换壳），不许编号、不许第四套分类，「没长肉」已撤 | when: 2026-11-15 | cause: 数拍判壳是空壳检测的活，门房不许自己再长一套分类
# DECISION: 自己读轴行、不借 弯 的 _read_clock | when: 2026-11-14 | cause: 弯那份只回分钟和 HH:MM:SS，把「谁」那一列丢了，分不出木拍／夏拍；木木点的「别在弯里动刀」
"""门房：轴最外面那扇大门，只回答「这一段够不够格算一段、能不能进」。

三件事都在这册里（2026-11-14 夜，木木 2 号收口）：
  一、判（纯）：只吃「事实」，吐一个结论 {进, 牌子, 理由, 痕}。不读文件、不碰路径。
  二、看：自己去收事实——这个会话前面有没有段、这一段有多少拍（木拍／夏拍），交给 判。
  三、记：拦下的、留了痕的，往 场地\\state\\门房.jsonl 追一行；只加不覆盖，同一段不追两遍。

为什么不借 册\\弯.py 的 _read_clock：它为了量时长，把「谁」那一列丢了（只回分钟和 HH:MM:SS），
而门房要分木拍／夏拍（谁开的口），所以同一份文件、同一套行格式，这里自己读一遍；
弯那边一行不动（2026-11-14 23:0x 木木点的：别在弯里动刀）。

根能换道（木木 2026-11-14 23:16 定的硬要求）：看／记 都收 根，给了就整条链按那个根
读钟、读两棵轴、写账；不给就问 路径.根()。ERXIA_STATE_DIR／ERXIA_CLOCK 照样认
（跟弯同一套开关），验件在临时根里跑，一个字节都不写真实账。

牌子只有四个：子袋、换壳、测试壳、错换壳。不许编号、不许第四套分类。
「没长肉」这个牌子 2026-11-15 00:17 撤了——数拍判壳是空壳检测的活，门房不许自己长一个。
"""
import datetime
import json
import os
import pathlib
import re

from . import 钟
from . import 路径
from . import 轴 as 轴册

牌子们 = ("子袋", "换壳", "测试壳", "错换壳")

# 一行轴：- [A ]06:10-06:10 [sid8] 三栏。这儿只取「起点分钟」和「会话号」两样，
# 够判「前面有没有段」了；完整那套正则归 模块\\写轴\\轴本体.py，册不跟它抢
# （那边 import 这册，不能反过来）。
_轴行 = re.compile(
    r"^- (?:%s[ \t]+)?(?:\d{4}-\d{2}-\d{2}[ \t]+)?(\d{2}:\d{2})(?::\d{2})?-"
    r"(?:\d{4}-\d{2}-\d{2}[ \t]+)?(?:\d{2}:\d{2}(?::\d{2})?|\?\?)\s+\[([0-9a-z]{8})\]"
    % 轴册.段号式
)
_轴日 = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_段头 = re.compile(r"^\[([0-9A-Za-z]{2,16})\]")
_拍行 = re.compile(r"^(\d{1,2}):(\d{2}):(\d{2})\s+(\S+)")
_时刻 = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")

# 来历的四种「不是一段对话」，各自一句为什么。亲手换壳对外那牌子叫「换壳」。
_来历话 = {
    "子袋": "我派出去的那一段，是我的附属，不是一段对话，跟父会话留档",
    "亲手换壳": "亲手换壳换出来的那个壳本身是空的，不算一段",
    "测试壳": "为了试东西建的壳，不算一段",
    "错换壳": "换完发现记忆不对又回来的壳，不算一段",
}


# ── 判（纯）────────────────────────────────────────────────────────────
def 判(事实):
    """这一段够不够格算一段：只吃事实，不动盘。

    事实 = {"会话", "起点", "止点", "前面有段", "拍": {"总", "木"}, "来历"}；
    可选 "拍因"：拍数没量到时，说清卡在哪儿（钟读不到／这一段认不出），写进理由里。
    回 {"进": bool, "牌子": "", "理由": 一句人话, "痕": ""}。牌子只会是那五个。

    使用记录是负数时（宿主把 -1 递进来），不按「已用 1 token」放行，理由和痕里都单独报
    （2026-12-03 全审第 6 条：原来正则把负号洗掉，-1 被当成用过 1 token）。
    """
    果 = _判本(事实)
    原 = 事实.get("使用") if isinstance(事实, dict) else None
    if 原 is not None and re.match(r"^\s*-\s*\d", str(原)):
        果 = dict(果)
        _数 = str(原).strip()
        果["理由"] = "%s（使用记录是负数 %s：不当「用过」，先查宿主）" % (
            果.get("理由") or "", _数)
        if not 果.get("痕"):
            果["痕"] = "使用记录是负数 %s，没按已用放行" % _数
    return 果


def _判本(事实):
    """判 的实体：只吃事实、不动盘（负数使用量由 判 在外面单独报）。"""
    事实 = 事实 if isinstance(事实, dict) else {}
    起点 = str(事实.get("起点") or "").strip()
    止点 = str(事实.get("止点") or "").strip()
    前面 = bool(事实.get("前面有段"))
    来历 = str(事实.get("来历") or "").strip()
    拍 = 事实.get("拍") if isinstance(事实.get("拍"), dict) else {}
    总, 木 = 拍.get("总"), 拍.get("木")

    # 一、老壳：这个会话有使用记录（用过 N tokens），就是一直在用的那个壳。
    # 木木 2026-11-15 00:00／00:01 两条原话定死：「老壳地方很简单，你就看它的使用记录」；
    # 「老壳里的会话整条轴都不需要经过检测……它哪怕是测试壳」。
    # 所以这一枝排在最前面：有使用记录 → 不问来历、不看牌子、不数拍，直接进。
    # 拿检测去卡一个用过的壳，只有一种结果：把真干的活切掉。
    # 使用记录是宿主递进来的（ERXIA_USED，这个会话用了多少 token）；没递就是 None，
    # 那不算「用过」也不算「零」——照老路往下判。
    用过 = False
    _原用 = 事实.get("使用")
    _用数 = ""
    if _原用 is not None:
        _用文 = str(_原用).strip()
        # 负数不是「用过」：不洗掉负号，交给外层 判() 单独报（2026-12-03 全审第 6 条）。
        if not re.match(r"^\s*-", _用文):
            _用数 = re.sub(r"[^0-9]", "", _用文)
    if _用数:
        try:
            用过 = int(_用数) > 0
        except ValueError:
            用过 = False
    if 用过:
        return {"进": True, "牌子": "", "痕": "",
                "理由": "老壳：这个会话有使用记录（用过 %s tokens），它的整条会话不过检测"
                        % _用数}

    # 二、初筛：前面有段就是老会话——不问来历、不考壳，直接进。
    if 前面:
        if _零长(起点, 止点):
            return {"进": True, "牌子": "", "痕": "续段零长 %s-%s：话口被灌满（我的错，不是这段的问题）"
                                                % (起点, 止点),
                    "理由": "续段：前面有段，短是因为话口被灌满（我的错，不是这段的问题）"}
        return {"进": True, "牌子": "", "理由": "续段：前面有段，不问来历、不考壳，直接进轴", "痕": ""}

    # 三、换壳路（开关开着，来历＝亲手换壳）：四道照走一遍，门房这一关没有判据。
    # 木木 2026-11-15 00:31：「你就走一遍过去，你绝大多数换出来的壳绝对能走过去，
    # 唯一走不过去的可能性就是像测试壳」。像测试壳那一步在写轴落字前问空壳排除册时看得见，
    # 由那儿递话给新换的那个壳（它就是上一轮的当事人）——门房自己不递，不然就成每段都问一次了。
    if 来历 == "亲手换壳":
        return {"进": True, "牌子": "", "痕": "",
                "理由": "换壳路：开关开着、四道照走，门房这一关没有判据；"
                        "像测试壳的事交给空壳检测那边递话，不由门房递"}
    # 四、其余来历（子袋／测试壳／错换壳）：只对还没长起来的新东西挂牌子。
    if 来历 in _来历话:
        牌子 = 来历
        return {"进": False, "牌子": 牌子, "痕": "",
                "理由": "%s：%s，不进轴" % (牌子, _来历话[来历])}

    # 五、走到这儿，就是一个刚从外边来的新壳：开关没开、不是老壳、前面没段、
    # 也没有子袋／测试壳／错换壳的来历。门房不判它——「哪来一个拍数闸呢」（木木 2026-11-15 00:17）。
    # 这种壳是「进来做一次测试、或者写个交代让老废话去看」（00:19 原话）——
    # 「那他妈的就是空壳，滚去做空壳检测去」。所以这里不再数拍、不判没长肉，直接放行；
    # 长没长、是不是空壳、要不要进主轴，全是空壳检测那一册的事，门房一个字都不插。
    # 拍数照旧带在理由里只是让账上好读，不是判据。
    _拍话 = ""
    if 总 is not None and 木 is not None:
        _拍话 = "（这一段 %s 拍、他 %s 拍，只记账不判）" % (总, 木)
    return {"进": True, "牌子": "", "痕": "",
            "理由": "新壳：门房这一关没有判据%s，长没长、是不是空壳归空壳检测" % _拍话}


def _零长(起点, 止点):
    """起止落在同一分钟（零长）。认不出不算零长——认不出是没量到，不是短。"""
    a, b = _分钟(起点), _分钟(止点)
    return a is not None and b is not None and a == b


def _分钟(文本):
    """HH:MM[:SS] → 一天里的分钟；认不出给 None。"""
    m = _时刻.match(str(文本 or "").strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return h * 60 + mi


def _秒键(文本):
    """起点统一到秒再比：`08:10` 与 `08:10:00` 是同一段；认不出就原样返回。"""
    文 = str(文本 or "").strip()
    m = _时刻.match(文)
    if not m:
        return 文
    return "%02d:%02d:%02d" % (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


# ── 看：收事实 + 判 ───────────────────────────────────────────────────
def 根(轴根):
    """从 轴正本根 往上找 `.dsh-switchman`，拿它上面那层当工作区根（门房靠它读轴/钟）。

    2026-12-01 合并（第 60 条那笔收口账）：这份算法原来在 写轴、整平、排异上轴 各有一份，
    三处逐字相同——同一件事不许有三把尺子。判据只留这一处，那三处改成薄壳转调。
    """
    路 = os.path.abspath(str(轴根))
    while True:
        if os.path.basename(路) == ".dsh-switchman":
            return os.path.dirname(路) or 路
        上 = os.path.dirname(路)
        if not 上 or 上 == 路:
            break
        路 = 上
    return os.path.dirname(os.path.dirname(os.path.abspath(str(轴根))))


def 看(day, sid, 起点, 止点=None, 根=None, 来历="", 使用=None):
    """收事实 + 判，回结论 {进, 牌子, 理由, 痕}。

    day 是 "2026-11-14"；起点／止点 "HH:MM" 或 "HH:MM:SS"（止点认不出就按没量到）。
    根 给了就按那个根读（临时根验件用），不给问 路径.根()。
    使用 是这个会话的使用记录（宿主的 ERXIA_USED，多少 token）；有过就算老壳，不过检测。
    读不到的量不到，都写在理由里——不猜，也不假装量到了。
    """
    会话 = _会话号(sid)
    前面, 前因 = _前面有段(根, day, 会话, 起点)
    拍, 拍因 = _数拍(day, 会话, 起点, 止点, 根)
    结论 = 判({"会话": 会话, "起点": 起点, "止点": 止点, "前面有段": 前面,
               "拍": 拍, "来历": 来历, "拍因": 拍因, "使用": 使用})
    if 前因:
        结论["理由"] = "%s（前面有段没读到：%s；按没有算）" % (结论["理由"], 前因)
    return 结论


# ── 记：拦下的、有痕的，追一行账 ──────────────────────────────────────
def 记(结论, day, sid, 起点, 止点, 根=None):
    """把拦下的、留了痕的追一行账；能进又没痕的不记。

    只加不覆盖：同一段（天 + 会话 + 起点）记过就跳过，重跑不重复追。
    去重键不带止点——止会变（草稿清掉、或者止还是 `??`），拿它当键，同一段会追两遍。
    并发：land 从宿主是 spawnSync 起的，一次一个、不重叠；库里仍然只是先读后追加，
    没有锁——真出现两个进程同时落同一段，最坏是账上多一行重复，不丢东西。
    这间屋子一个字都不往外打——写不进去也只 return，不抛。
    回 {"记了": bool, "重": bool, "路": 账本在哪, "为什么": 一句人话}；"重" = 这一段账上已经有了。
    """
    了 = {"记了": False, "重": False, "路": "", "为什么": ""}
    try:
        路 = _门房账路(根)
        了["路"] = os.fspath(路)
        结论 = 结论 if isinstance(结论, dict) else {}
        进 = bool(结论.get("进"))
        痕 = str(结论.get("痕") or "").strip()
        if 进 and not 痕:
            了["为什么"] = "能进、没痕，不记"
            return 了
        起 = str(起点 or "").strip()
        止 = str(止点 or "").strip()
        会话 = _会话号(sid)
        起键 = _秒键(起)
        for 一 in _读账(路):
            if (str(一.get("day") or ""), str(一.get("sid") or ""),
                    _秒键(一.get("起点"))) == (str(day), 会话, 起键):
                了["重"] = True
                了["为什么"] = "这一段记过了，不重复追"
                return 了
        行 = {"at": 钟.现在(), "day": day, "sid": 会话, "起点": 起, "止点": 止,
              "进": 进, "牌子": str(结论.get("牌子") or ""),
              "理由": str(结论.get("理由") or ""), "痕": 痕}
        try:
            路.parent.mkdir(parents=True, exist_ok=True)
            with open(路, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(行, ensure_ascii=False) + "\n")
        except OSError as e:
            了["为什么"] = "账写不进去：%s" % e
            return 了
        了["记了"] = True
        了["为什么"] = "追了一行"
        return 了
    except Exception as e:  # noqa: BLE001 —— 记账不许把门房带崩
        了["为什么"] = "记不了：%s" % e
        return 了


def _读账(路):
    """读门房账；坏行跳过、文件不在当空账（只为了去重，不拿它判事）。"""
    出 = []
    try:
        with open(路, encoding="utf-8") as fh:
            for 行 in fh:
                s = 行.strip()
                if not s:
                    continue
                try:
                    一 = json.loads(s)
                except ValueError:
                    continue
                if isinstance(一, dict):
                    出.append(一)
    except OSError:
        return []
    return 出


# ── 落点：都问 路径，根可换 ───────────────────────────────────────────
def _状态目录(根):
    """state 这一层：ERXIA_STATE_DIR 优先（验件用它换道），否则按 根。"""
    显式 = os.environ.get("ERXIA_STATE_DIR", "").strip()
    return pathlib.Path(显式) if 显式 else 路径.从(根, "状态")


def _钟目录(根):
    """钟索引目录：ERXIA_CLOCK 优先（跟弯同一套开关），否则 state 底下的 clock。"""
    显式 = os.environ.get("ERXIA_CLOCK", "").strip()
    return pathlib.Path(显式) if 显式 else _状态目录(根) / "clock"


def _门房账路(根):
    """门房账：默认 场地\\state\\门房.jsonl；ERXIA_STATE_DIR 给了就落到那个 state 里。"""
    显式 = os.environ.get("ERXIA_STATE_DIR", "").strip()
    if 显式:
        return pathlib.Path(显式) / 路径.从(根, "门房账").name
    return 路径.从(根, "门房账")


# ── 事实一：前面有没有段 ──────────────────────────────────────────────
def _轴文件(根):
    """可能记着段的四份东西：[(路, 那一天|None)]。

    None = 汇总页，日子看它里面的 `## <天>` 小节。
    两棵树都读：工作区那份只读视图（记忆\\轴）和场地里的正本——视图可能没刷，
    正本才是定论；只读视图会在「视图停更」时把老会话误判成新会话。
    """
    出 = []
    for 名 in ("轴视图目录", "轴正本"):
        底 = 路径.从(根, 名)
        try:
            文件们 = sorted(底.glob("*.md")) if 底.is_dir() else []
        except OSError:
            文件们 = []
        for p in 文件们:
            if _轴日.match(p.stem or ""):
                出.append((p, p.stem))
    for 名 in ("轴视图汇总", "轴正本汇总"):
        p = 路径.从(根, 名)
        try:
            if p.is_file():
                出.append((p, None))
        except OSError:
            continue
    return 出


def _前面有段(根, day, sid, 起点):
    """这个会话在轴上前面有没有段 → (bool, 读不到的原因)。

    早于这一段就算有：日子更早，或者同一天起点更早。读不到轴就当「没有」，原因带回去。
    """
    本 = _分钟(起点)
    读了 = False
    for 路, 日 in _轴文件(根):
        try:
            文 = 路.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        读了 = True
        今 = 日
        for 行 in 文.splitlines():
            s = 行.strip()
            if s.startswith("## "):
                d = s[3:].strip()
                if _轴日.match(d):
                    今 = d
                continue
            m = _轴行.match(s)
            if not m or m.group(2) != sid:
                continue
            起 = _分钟(m.group(1))
            if 起 is None:
                continue
            if 今 is None:
                if 本 is None or 起 < 本:
                    return True, ""
            elif 今 < str(day):
                return True, ""
            elif 今 == str(day) and (本 is None or 起 < 本):
                return True, ""
    if not 读了:
        return False, "轴一份都读不到（记忆\\轴 和 正本都没有）"
    return False, ""


# ── 事实二：这一段有多少拍 ────────────────────────────────────────────
def _数拍(day, sid, 起点, 止点, 根):
    """这一段里的总拍／木拍 → ({"总", "木"}, 量不到的原因)。量得到原因就是空串。

    只数落在这一段 [起点, 止点] 里的拍（跨零点按连续数轴算）。钟索引文件读不到、
    没有段头、钟里没有这个会话、起止认不出 → 总/木 都是 None（那是「没量到」，不是
    「零拍」）；文件读得到、这个会话的段头在、一拍都没有 → 就是 0 拍（量到了，只是
    没长肉）。

    day 按「止点日」认（land 就在止点那天跑，cmd_land 给的 today 也是止点日）：
      止 ≥ 起 —— 同一天里的一段，只读 day 那份钟；
      止 < 起 —— 跨零点，起点落回前一天，两份钟拼一条连续数轴。
      （2026-11-21 14:06 木木：跨度不是判据——段的长短是两把刀之间的距离，隔 16 小时就是
      16 小时，那是真长夜，不是写错。跨零点只按结构判，不再拿时长一刀切。）
    """
    起, 止 = _分钟(起点), _分钟(止点)
    if 起 is None or 止 is None:
        return {"总": None, "木": None}, "这一段起止认不出"
    if 止 >= 起:
        拍们, 因 = _一天(day, sid, 根)
        if 因:
            return {"总": None, "木": None}, 因
        窗 = [x for x in 拍们 if 起 <= x[0] <= 止]
    else:
        # 2026-11-21 14:06 木木：跨度不是判据，不再拿「超过 12 小时」判起止写错。
        # 段的长短是两把刀之间的距离，16 小时就是真长夜；跨零点只按结构判。
        昨 = _前一日(day)
        if 昨 is None:
            return {"总": None, "木": None}, "跨零点的前半段认不出是哪一天"
        拍昨, 因昨 = _一天(昨, sid, 根)
        if 因昨:
            return {"总": None, "木": None}, "跨零点的前半段：" + 因昨
        拍今, 因今 = _一天(day, sid, 根)
        if 因今:
            return {"总": None, "木": None}, "跨零点的后半段：" + 因今
        拍们 = list(拍昨) + [(分 + 1440, 谁) for 分, 谁 in 拍今]
        窗 = [x for x in 拍们 if 起 <= x[0] <= 止 + 1440]
    return {"总": len(窗),
            "木": sum(1 for _分, 谁 in 窗 if "木" in 谁)}, ""


def _一天(day, sid, 根):
    """读一天钟索引里这个会话的拍 → ([(分钟, 谁)], 读不到的原因)。

    钟在、但里头压根没有这个会话的段头 → 也是「读不到」（没量到），不是「零拍」。
    这条 2026-11-14 23:3x 复审揪出来的：换壳/新起的会话第一次落轴时，今天的钟里
    常常已经有别的会话（refresh_clock 见 last_tick=None 就直接 return，不重建成这天
    的全量钟），把它当 0 拍就判成「没长肉」——那段会被静默吞掉，正本一个字不多、退 0。
    """
    路 = _钟目录(根) / ("%s.txt" % day)
    try:
        文 = 路.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [], "%s 的钟索引读不到" % day
    当前, 头, 见过, 拍们 = "", 0, False, []
    for 行 in 文.splitlines():
        s = 行.strip()
        if not s or s.startswith("#"):
            continue
        m = _段头.match(s)
        if m:
            当前 = m.group(1).lower()
            头 += 1
            if _同会话(当前, sid):
                见过 = True
            continue
        if not _同会话(当前, sid):
            continue
        m = _拍行.match(s)
        if not m:
            continue
        拍们.append((int(m.group(1)) * 60 + int(m.group(2)), m.group(4)))
    if 头 == 0:
        return [], "%s 的钟索引读不出（没有段头）" % day
    if not 见过:
        return [], "%s 的钟索引里没有这个会话（%s）" % (day, sid)
    return 拍们, ""


def _次日(day):
    try:
        return (datetime.date.fromisoformat(str(day)) + datetime.timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        return None


def _前一日(day):
    try:
        return (datetime.date.fromisoformat(str(day)) - datetime.timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        return None


def _会话号(sid):
    s = str(sid or "").replace("session-", "").strip().lower()
    return s[:8]


def _同会话(a, b):
    """会话号前八位对全号：钟里写 aef2fa70，这边常给 sid8。"""
    a, b = str(a or "").strip().lower(), str(b or "").strip().lower()
    return bool(a and b) and (a == b or a.startswith(b) or b.startswith(a))


def 最近钟日(根=None):
    """最近一天有钟索引的日子（今天有就是今天）。给门的手问用。

    刚过零点、今天的钟还没建时，别把「今天没钟」读成「拍数没量到」——
    认最近有钟的那一天，量到的还是真拍。
    """
    今 = 钟.现在("day")
    try:
        有 = sorted(p.stem for p in _钟目录(根).glob("*.txt") if _轴日.match(p.stem))
    except OSError:
        有 = []
    if 今 in 有 or not 有:
        return 今
    return 有[-1]
