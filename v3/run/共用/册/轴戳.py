# -*- coding: utf-8 -*-
"""轴戳账：落盘那一刻拍一下；同一个东西有几分，按戳取最终版。

木木 2026-11-12 原话：
「以后你写轴，拿时间戳给我拍一下；你入库归档也是你拿时间戳给我拍一下。
 你确定的三份文件他妈的都是一个东西，然后你写了三份出来，你拿时间戳拍一下，
 以最后最终版本为准不就行。」

# DECISION: 轴戳账单独一本 jsonl，判据放在这一处（when: 2026-11-12 | cause: 同段被重试写成两三份）
# - 为什么不再加一道守卫：守卫判「许不许写」，还是在写之前猜；这本账判的是「同一件事
#   已经有第几份、哪份最新」，写的那一刻就把旧的顶掉，正本真的只剩一份（不是内存里改）。
# - 为什么判「相交」不判「同起点」：重试的起点会漂几十秒（11-06 22:11 与 22:26、
#   11-07 20:05 与 20:06、23:28 与 23:33），同起点认不出它们是一个东西，相交认得出。
# - 为什么限定「同一天 + 同一 sid」：不同会话同一时段是本项目允许的双绘范
#   （axis-at-compact.py 的 qualify 四格），不许互相顶。
# - 为什么账本 append-only：旧账一行不删，「顶掉」只影响正本，旧行原样进玻璃留证；
#   查询时按戳排序取最后，所以谁想回看第 N 份都查得到。
# - 没有账本 → fail-open：不因为账没建就不落轴；落了再补记第一笔。
"""

import datetime
import hashlib
import json
import os

from . import 路径

账本文件名 = "轴戳.jsonl"
退码旧戳 = 18  # 与 axis-at-compact.py 的 REFUSE_OLD_STAMP 同一个数，那边引用这里
退码账坏 = 25  # 判() 用：账读坏了，不拿空账放行；不占写轴码表（判不在那条路上）


class 账坏了(Exception):
    """戳账存在但读不出来（坏行/读失败）。不许当空账放行（2026-12-03 全审第 43 轴第 2 条）。"""


def 账本路径():
    """戳账的位置：场地 state 下，跟轴结账、轴运行账并排。"""
    return 路径.状态() / 账本文件名


def 现在戳():
    """落盘这一刻的 ISO 戳（微秒级、带本机时区），排序和比对都用它。

    2026-12-03（全审第 41 步第 6 条）：原来只到秒，同一秒里两次提交分不出先后，
    新的更正会被「严格大于」判成旧戳（退 18）。秒下再拍六位，正常重试就能排先后；
    真遇到同秒同戳，`判()` 会明确报「同秒不确定」，不再一律当旧。
    """
    return datetime.datetime.now().astimezone().isoformat(timespec="microseconds")


def 戳秒(戳):
    """ISO 戳 → epoch 秒（比大小用）；认不出给 0（老账/坏账排在最前，不抢占）。"""
    s = str(戳 or "").strip()
    if not s:
        return 0.0
    try:
        d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.datetime.now().astimezone().tzinfo)
    return d.timestamp()


def 段(起点, 止):
    """「HH:MM[:SS]」起止 → (起秒, 止秒)。

    止写成空 / 「??」给 None（不收尾的行不参与收敛，免得拿半个段误并）；
    止早于起 = 跨零点，止 +86400，跟 qualify / 轴门 的口径一致。
    """
    def _秒(t):
        parts = [int(x) for x in str(t or "").strip().split(":")[:3]]
        while len(parts) < 3:
            parts.append(0)
        return parts[0] * 3600 + parts[1] * 60 + parts[2]

    if not 起点 or not 止 or str(止).strip() in ("", "??"):
        return None
    try:
        s, e = _秒(起点), _秒(止)
    except (TypeError, ValueError):
        return None
    return (s, e + 86400 if e < s else e)


def 相交(甲, 乙):
    """两个 [起, 止) 半开区间相交吗；缺一个就不算（不误并）。"""
    if not 甲 or not 乙:
        return False
    return 甲[0] < 乙[1] and 乙[0] < 甲[1]


def 点在内(甲, 秒):
    """秒（起点的钟面）落不落在 [起, 止) 里。"""
    return bool(甲) and 甲[0] <= 秒 < 甲[1]


def _读():
    """读整本账。**返回 None = 账本还不存在**（fail-open 的分界线）；
    文件在但空 → []；文件在但读不出来（坏行/读失败）→ 抛 账坏了，不许当空账放行。

    2026-12-03（全审第 43 轴第 2 条）：原来坏行一律跳过、读失败也回 []，账一坏就
    等于「没有任何历史版本」，已有轴版本的重提会被当成第一份放行。
    """
    p = 账本路径()
    if not os.path.isfile(p):
        return None
    out = []
    坏 = []
    非空 = 0
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            for 序, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                非空 += 1
                try:
                    row = json.loads(line)
                except ValueError as e:
                    坏.append("第 %d 行不是 JSON（%s）" % (序, e))
                    continue
                if not isinstance(row, dict):
                    坏.append("第 %d 行不是一条账（%s）" % (序, type(row).__name__))
                    continue
                if row.get("天") and row.get("sid"):
                    out.append(row)
    except OSError as e:
        raise 账坏了("账本读不出来（%s）" % e) from e
    if 坏:
        raise 账坏了("；".join(坏[:3]) + ("…共 %d 处" % len(坏) if len(坏) > 3 else ""))
    if 非空 and not out:
        raise 账坏了("账本有 %d 行，却没有一行能认的账" % 非空)
    return out


def 读账():
    """读整本账（外部查询用）：没有账本给空表，跟「读过、一笔没有」不区分。

    账坏了也回空表（外部只是列账，不拿它做写不写的闸）；要判「该不该落」走 判()，
    那里账坏会明确挡住（2026-12-03 全审第 43 轴第 2 条）。
    """
    try:
        return _读() or []
    except 账坏了:
        return []


def 版本们(天, sid, 起点, 止=None):
    """同一个东西已有的全部版本，按落盘戳从旧到新排。

    给了 止 → 按「同一天 + 同一 sid + 起止相交」认；
    不给止 → 按「起点落在旧行 [起, 止) 里」认（land 还没算出止时的第一道判）。
    没有账本 → None（调用方据此走老路）；有账本但一笔没有 → []。
    账读坏 → 抛 账坏了，不许当空账（2026-12-03 全审第 43 轴第 2 条）。
    """
    got = _读()
    if got is None:
        return None
    want = 段(起点, 止) if 止 is not None else None
    点 = None if 止 is not None else 段(起点, "23:59:59")
    if 点:
        try:
            点 = (点[0], 点[0] + 1)
        except TypeError:
            点 = None
    out = []
    for row in got:
        if str(row.get("天") or "") != str(天 or ""):
            continue
        if str(row.get("sid") or "") != str(sid or ""):
            continue
        span = 段(row.get("起点"), row.get("止"))
        if 止 is not None:
            if 相交(want, span):
                out.append(row)
        else:
            if span and 点 and 点在内(span, 点[0]):
                out.append(row)
    out.sort(key=lambda r: (戳秒(r.get("戳")), str(r.get("戳") or "")))
    return out


def 行hash(行):
    """一行的指纹（sha256 全 64 位）：账上认得出是哪一版正文，不看第几行。"""
    return hashlib.sha256(str(行 or "").encode("utf-8")).hexdigest()


def _账坏回(e, 戳):
    """账读坏时的统一回执：不写、标账坏、说清为什么（2026-12-03 全审第 43 轴第 2 条）。"""
    return {"写": False, "退码": 退码账坏, "账坏": True,
            "原因": "戳账读坏了（%s），不拿空账放行；这一笔先不落，请人工核账" % e,
            "第几次": 0, "戳": 戳, "版本": [], "顶掉": [], "老路": False}


def 判(天, sid, 起点, 止=None, 戳=None, 点=False):
    """这一笔该不该落、是不是同一段的第 N 份。

    返回 dict：
      写      True = 按这次落盘；False = 本次戳更旧、同秒判不出先后，或账读坏了，不许写
      退码    0、退码旧戳(18) 或 退码账坏(25)
      同秒    【只有戳秒相同才出现】True = 先后判不出来，原因里写「同秒不确定」
      账坏    【只有账读坏才出现】True = 不许当空账放行
      原因    给人看的一句话
      第几次  同一段已有笔数 + 1（写不写都算得出来）
      戳      这一趟用的落盘戳
      版本    同一段已有的版本（按戳旧→新）
      顶掉    【只有写=True 且有旧版时】旧版本列表，调用方据此把正本里的旧行撤掉
      老路    True = 账本还不存在，收敛不生效，照老路写（写了再补记第一笔）
    """
    戳 = 戳 or 现在戳()
    try:
        got = _读()
    except 账坏了 as e:
        return _账坏回(e, 戳)
    if got is None:
        return {"写": True, "退码": 0, "原因": "戳账还没建，照老路落，落完补记第一笔",
                "第几次": 1, "戳": 戳, "版本": [], "顶掉": [], "老路": True}
    try:
        if 点:
            versions = 版本们(天, sid, 起点, None) or []
        else:
            versions = 版本们(天, sid, 起点, 止) or []
    except 账坏了 as e:
        return _账坏回(e, 戳)
    n = len(versions) + 1
    if not versions:
        return {"写": True, "退码": 0, "原因": "同一段还没有版本", "第几次": n,
                "戳": 戳, "版本": [], "顶掉": [], "老路": False}
    newest = versions[-1]
    本次秒, 最新秒 = 戳秒(戳), 戳秒(newest.get("戳"))
    if 本次秒 > 最新秒:
        return {"写": True, "退码": 0,
                "原因": "同一段第 %d 份，本次戳更新，顶掉旧的" % n,
                "第几次": n, "戳": 戳, "版本": versions, "顶掉": list(versions), "老路": False}
    if 本次秒 == 最新秒:
        # 2026-12-03（全审第 41 步第 6 条）：同秒没有先后判据。原来「严格大于」把同秒的
        # 新戳也当旧戳退掉；现在明确报「同秒不确定」，不写也不冒充「更旧」。
        return {"写": False, "退码": 退码旧戳, "同秒": True,
                "原因": "同一段第 %d 份：本次落盘戳 %s 与账上最新 %s 同秒，"
                        "先后判不出来（同秒不确定），这一笔先不落，请人工确认"
                        % (n, 戳, newest.get("戳")),
                "第几次": n, "戳": 戳, "版本": versions, "顶掉": [], "老路": False}
    return {"写": False, "退码": 退码旧戳,
            "原因": "同一段第 %d 份：本次落盘戳 %s 早于账上最新的 %s（%s 起），"
                    "按戳取最终版，这一笔不许退行"
                    % (n, 戳, newest.get("戳"), newest.get("起点")),
            "第几次": n, "戳": 戳, "版本": versions, "顶掉": [], "老路": False}


def 记一笔(天, 起点, 止, sid, 行, 戳=None, 第几次=None):
    """把这一笔戳记进账（调用方判完、正本落盘前后调用都行）。

    第几次 不传就现算（同段已有笔数 + 1）；传了就用判出来的那个，避免两次读账之间
    又插进一笔把号数顶歪。账本目录不存在就建。
    """
    戳 = 戳 or 现在戳()
    if 第几次 is None:
        版本 = 版本们(天, sid, 起点, 止) or []
        第几次 = len(版本) + 1
    条 = {
        "天": str(天 or ""),
        "起点": str(起点 or ""),
        "止": str(止 or ""),
        "sid": str(sid or ""),
        "戳": 戳,
        "第几次": int(第几次),
        "行hash": 行hash(行),
    }
    p = 账本路径()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(条, ensure_ascii=False) + "\n")
    return 条
