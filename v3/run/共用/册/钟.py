# coding: utf-8
# DECISION: 写任何时间戳一律问本机钟（astimezone），不用 UTC、不用模型心里的估算 | when: 2026-11-06 | cause: 连着几处把时间写错（现场里写 20:0x、实际 19:49），错不在打字，在凭印象写
"""钟：本机当前时间。写任何时间戳之前先问它，不许凭感觉。

2026-11-06 连着几处把时间写错（现场里写 20:0x，实际 19:49），错不在打字，在凭印象写。
一律以本机时钟为准（木木眼前那个时间），不用 UTC，也不用模型心里的估算。
"""
from datetime import datetime


def 现在(要="iso"):
    """取本机当前时间。要 = iso（默认，2026-11-12 11:44:03 +0800）/ hm（11:44）/ day（2026-11-12）/ unix（秒）。"""
    n = datetime.now().astimezone()
    if 要 == "hm":
        return n.strftime("%H:%M")
    if 要 == "day":
        return n.strftime("%Y-%m-%d")
    if 要 == "unix":
        return int(n.timestamp())
    return n.strftime("%Y-%m-%d %H:%M:%S %z")


def 说法(要="day"):
    """人话版：「2026-11-12 11:44」这种，给注入块和提示词用。"""
    n = datetime.now().astimezone()
    if 要 == "day":
        return n.strftime("%Y-%m-%d")
    return n.strftime("%Y-%m-%d %H:%M")
