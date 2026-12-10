# coding: utf-8
"""前文时间锚：只读指定会话近期日志，找不到就不继承，不选别的会话。

读取有界：首部最多64KiB解压文本，尾部最多16MiB压缩数据、64MiB解压文本及20万行。
这是机械日期线索，不判断两轮是否同一件事，也不修改原始日志。
"""
import datetime
import io
import json
import os
from pathlib import Path
import re

from . import 归属, 回话, 时间词, 段表

_压缩上限 = 16 * 1024 * 1024
_正文上限 = 64 * 1024 * 1024
_行上限 = 200_000
_帧头 = b"\x28\xb5\x2f\xfd"
_壳形 = re.compile(r"(?:[0-9a-f]{8}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\Z")

def _没有(告警, 原因):
    回话.记(告警, "前文时间没取到：" + 原因)
    return None

def _找日志(壳, 会话目录):
    根 = Path(段表._会话根(会话目录))
    候选 = []
    for 花样 in ("session-" + 壳 + "*", 壳 + "*"):
        for 目录 in 根.glob(花样):
            名 = 目录.name.removeprefix("session-").lower()
            if not _壳形.fullmatch(名) or not 名.startswith(壳):
                continue
            路 = 目录 / "session.v4.jsonl.zstd"
            if 路.is_file() and 路 not in 候选:
                候选.append(路)
    if len(候选) != 1:
        raise ValueError("会话号对应%d份日志，不能唯一确定本会话" % len(候选))
    return 候选[0]

def _尾文本(路):
    import zstandard
    try:
        with 路.open("rb") as f:
            with zstandard.ZstdDecompressor().stream_reader(f) as reader:
                头 = reader.read(65536).split(b"\n", 1)[0]
    except zstandard.ZstdError as e:
        raise ValueError("会话日志首部解不开") from e
    首 = json.loads(头)
    # 2026-12-01 全审第34步：首行可能是合法 JSON 却错形（列表、null、数字），原来直接
    # 首.get 就抛 AttributeError，而调用方只捕 OSError/ValueError/ImportError，整条前文
    # 时间读取会在这里断掉、连「没取到」都报不出来。现在先把「不是对象」翻成 ValueError，
    # 跟其它坏日志走同一条路：报没取到、不继承，也不去猜。
    if not isinstance(首, dict):
        raise ValueError("会话日志首行不是对象（是 %s）" % type(首).__name__)
    if 首.get("type") != "session" or 首.get("origin") == "subagent":
        raise ValueError("不是可用的主会话日志")
    with 路.open("rb") as f:
        大小 = os.fstat(f.fileno()).st_size
        f.seek(max(0, 大小 - _压缩上限))
        尾 = f.read(_压缩上限)
    位们, 位 = [], 尾.find(_帧头)
    while 位 >= 0:
        位们.append(位)
        位 = 尾.find(_帧头, 位 + 4)
    i = 0
    while i < len(位们):
        try:
            with zstandard.ZstdDecompressor().stream_reader(
                    io.BytesIO(尾[位们[i]:]), read_across_frames=True) as reader:
                文 = reader.read(_正文上限 + 1)
        except zstandard.ZstdError:
            i += 1
            continue
        if len(文) > _正文上限:
            i += max(1, (len(位们) - i) // 2)
            continue
        return 文.decode("utf-8", "replace")
    raise ValueError("日志尾部没有可独立解压的完整窗口，不全量扫描")

def _日期(内容, 基准):
    """沿用时间词逐次解析；一条消息提多个日期时拒绝选一天。"""
    剩 = 内容
    日集 = set()
    for _ in range(8):
        标, 日们 = 时间词.parse_time(剩, 今天=基准)
        if not 日们:
            if 时间词.反查窗(剩)[0]:
                return "歧义", None
            return ("单", next(iter(日集))) if 日集 else ("无", None)
        日集.update(日们)
        if len(日集) != 1 or not 标 or 标 not in 剩:
            return "歧义", None
        剩 = 剩.replace(标, "", 1)
    return "歧义", None

def 最近时间(壳=None, 几天=2, *, 会话目录=None, 现在=None, 告警=None):
    """回最近人话的唯一日期及原话、拍、壳；无会话、无日期或歧义回None。

    几天限制的是消息有多旧，不限制消息谈到的日期有多旧。
    会话目录、现在用于隔离测试；默认会话只认显式壳或宿主给的会话号。
    """
    if isinstance(几天, bool) or not isinstance(几天, int) or not 1 <= 几天 <= 30:
        raise ValueError("前文只允许回看1至30天")
    号 = str(壳 or os.environ.get("DSH_SESSION_ID") or os.environ.get("ERXIA_SESSION") or "").strip().lower()
    if not _壳形.fullmatch(号):
        return _没有(告警, "没有明确的本会话号，未改用最新会话")
    此刻 = 现在 or datetime.datetime.now().astimezone()
    if not isinstance(此刻, datetime.datetime):
        raise ValueError("现在应为datetime时间")
    此刻 = 此刻.astimezone()
    底 = 此刻 - datetime.timedelta(days=几天)
    try:
        路 = _找日志(号, 会话目录)
        前 = 路.stat()
        文 = _尾文本(路)
        后 = 路.stat()
        if (前.st_size, 前.st_mtime_ns) != (后.st_size, 后.st_mtime_ns):
            return _没有(告警, "读取时日志仍在变化，本次不继承")
    # 2026-12-01 全审第34步：AttributeError 也收进来兜底（首行错形那条已改成 ValueError，
    # 这一层是第二道：日志里别处再冒出属性错，也按「没取到」处理，不许把检索带崩）。
    except (OSError, ValueError, AttributeError, ImportError) as e:
        return _没有(告警, str(e))
    for 行 in reversed(文.splitlines()[-_行上限:]):
        if '"user/message"' not in 行:      # 先筛一道再解析：正文那几十 MB 里人话只占一小截
            continue
        try:
            条 = json.loads(行)
            if not isinstance(条, dict) or 条.get("type") != "user/message":
                continue
            数据 = 条.get("data") or {}
            内容 = 数据.get("content") or ""
            if isinstance(内容, list):
                内容 = "".join(str(p.get("text") or "") for p in 内容
                             if isinstance(p, dict) and p.get("type") == "text")
            if not isinstance(内容, str) or not 归属.is_human((数据.get("source") or {}).get("kind"), 内容):
                continue
            毫秒 = 条.get("time")
            if isinstance(毫秒, bool) or not isinstance(毫秒, (int, float)):
                continue
            时 = datetime.datetime.fromtimestamp(毫秒 / 1000, 此刻.tzinfo)
            if not 底 <= 时 <= 此刻:
                continue
            类, 日 = _日期(内容, 时.date())
            if 类 == "无":
                continue
            if 类 != "单":
                return _没有(告警, "最近的时间提及不是唯一可确认日期，不挑一天代替")
            if len(内容) > 16000:
                return _没有(告警, "最近的日期来自过长消息，不截断后冒充完整原话")
            return {"日": 日, "原话": 内容, "拍": 时.strftime("%H:%M"),
                    "壳": 号, "消息时间": 时.isoformat(), "来源": "本会话人话"}
        except (ValueError, TypeError, AttributeError, OverflowError, OSError):
            continue
    return _没有(告警, "有界尾部中没有近期人话的唯一日期")
