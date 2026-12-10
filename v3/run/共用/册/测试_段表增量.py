#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""2026-12-08 T1-B 验收测试：段表._扫 前缀/尾巴零重叠 zstd 帧头增量引擎。

核对：
  1. 多帧追加（含刀、真动、同毫秒多条、坏行、session 行）后，增量 _扫 与从 0 全量 _扫 的
     刀 / 真动 / 壳首 / 读状态(坏行/有会话行/事件行) 100% 逐字段精确一致（零双计）；
  2. 快照失效() 清空内存缓存后，文件未变动 → 0 次解压直出；
  3. 追加新帧 + 快照失效() → 严格从 前缀偏移 > 0 增量续扫，绝不从 0 重扫；
  4. 文件原地重写（含变大但首 64 字节变了）→ 自动回退从 0 全量扫，不留脏刀/脏真动；
  5. 损坏的偏移 JSON 自动自愈；
  6. 测试临时盘（未调 _设偏移目录）绝不落盘。
"""
import io
import json
import os
import shutil
import sys
import tempfile
import zstandard

_HERE = os.path.dirname(os.path.abspath(__file__))
_V3_RUN = os.path.normpath(os.path.join(_HERE, "..", ".."))
if _V3_RUN not in sys.path:
    sys.path.insert(0, _V3_RUN)

from 共用.册 import 段表  # noqa: E402

PASS = 0
FAIL = 0


def 核(名, 条件, 详=""):
    global PASS, FAIL
    if 条件:
        PASS += 1
        print("  过  %s" % 名)
    else:
        FAIL += 1
        print("  红  %s%s" % (名, (" — %s" % 详) if 详 else ""))


def 编帧(行们):
    文本们 = []
    for x in 行们:
        文本们.append(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False))
    raw = ("\n".join(文本们) + "\n").encode("utf-8")
    return zstandard.ZstdCompressor().compress(raw)


def 造会话行(ms):
    return {"type": "session", "time": ms, "origin": "user"}


def 造刀(ms):
    return {"type": "compaction/start", "time": ms, "seq": 1}


def 造木(ms, txt="你好"):
    return {"type": "user/message", "time": ms, "data": {"source": {"kind": "user"}, "content": txt}}


def 造夏(ms, txt="在的"):
    return {"type": "assistant/message", "time": ms, "data": {"message": {"content": [{"type": "text", "text": txt}]}}}


def 造坏行():
    return '{"type":"user/message","time":1796600001234,BROKEN_JSON'


def 全量无缓存扫(壳, 路):
    原目 = 段表._偏移目录
    段表._设偏移目录(None)
    段表.设根(os.path.dirname(os.path.dirname(路)))
    try:
        return 段表._扫(壳, 路)
    finally:
        段表.设根(None)
        段表._设偏移目录(原目)
        段表.快照失效()


def main():
    root = tempfile.mkdtemp(prefix="seg-inc-")
    cache_dir = os.path.join(root, "cache")
    sess_dir = os.path.join(root, "sessions", "session-11223344-aaaa")
    os.makedirs(sess_dir, exist_ok=True)
    log_path = os.path.join(sess_dir, "session.v4.jsonl.zstd")
    T0 = 1796600000000

    try:
        # ── S1: 首次多帧扫描 + 0 字节快路 + 追加新帧增量扫描（含同毫秒与坏行）
        f1 = 编帧([造会话行(T0), 造木(T0 + 1000, "甲"), 造木(T0 + 1000, "同毫秒乙"), 造坏行()])
        f2 = 编帧([造刀(T0 + 2000), 造夏(T0 + 3000, "回复一")])
        with open(log_path, "wb") as fh:
            fh.write(f1 + f2)

        段表._设偏移目录(cache_dir)
        段表.快照失效()
        r1 = 段表._扫("11223344", log_path)
        ref1 = 全量无缓存扫("11223344", log_path)
        核("S1 首次两帧扫与无缓存全量扫 100% 逐字段一致", r1 == ref1, "r1=%s ref1=%s" % (r1, ref1))

        # S2: 快照失效后文件未变动 → 0 次调用 _扫流
        调用起 = []
        原扫流 = 段表._扫流

        def 探针扫流(fh, 起, 止, zstd, 页):
            调用起.append((起, 止))
            return 原扫流(fh, 起, 止, zstd, 页)

        段表._扫流 = 探针扫流
        try:
            段表.快照失效()
            r2 = 段表._扫("11223344", log_path)
            核("S2 快照失效且文件未变 → 0 次解压直出", r2 == ref1 and len(调用起) == 0, "calls=%s" % (调用起,))

            # S3: 追加 f3 + f4（含新刀、新坏行、同毫秒）→ 严格从 前缀偏移 > 0 续扫，零双计
            f3 = 编帧([造木(T0 + 4000, "续一"), 造刀(T0 + 5000), 造坏行()])
            f4 = 编帧([造夏(T0 + 6000, "续二"), 造木(T0 + 6000, "同毫秒续三")])
            with open(log_path, "ab") as fh:
                fh.write(f3 + f4)
            段表.快照失效()
            r3 = 段表._扫("11223344", log_path)
            核(
                "S3a 追加两帧后只从 前缀偏移 > 0 续扫（不回扫 0）",
                len(调用起) == 2 and all(起 > 0 for 起, _ in 调用起),
                "calls=%s" % (调用起,),
            )
        finally:
            段表._扫流 = 原扫流

        ref3 = 全量无缓存扫("11223344", log_path)
        核("S3b 增量续扫后的 刀/真动/壳首/坏行/事件行 与全量扫 100% 精确一致", r3 == ref3, "r3=%s ref3=%s" % (r3, ref3))

        # S4: 原地重写为更大的不同文件（首 64 字节变了）→ 自动回退从 0 全量扫
        新帧 = 编帧([造会话行(T0 + 90000), 造木(T0 + 91000, "新文" + "x" * 3000), 造刀(T0 + 92000)])
        with open(log_path, "wb") as fh:
            fh.write(新帧)
        段表.快照失效()
        r4 = 段表._扫("11223344", log_path)
        ref4 = 全量无缓存扫("11223344", log_path)
        核("S4 文件原地重写后自动回退全量，不残留旧刀/旧真动", r4 == ref4 and len(r4["刀"]) == 1, "r4=%s" % (r4,))

        # S5: 损坏的偏移 JSON 自动自愈
        for n in os.listdir(cache_dir):
            if n.endswith(".json"):
                with io.open(os.path.join(cache_dir, n), "w", encoding="utf-8") as fh:
                    fh.write("{corrupt!!!")
        段表.快照失效()
        r5 = 段表._扫("11223344", log_path)
        核("S5 损坏偏移 JSON 自动自愈并产出精确结果", r5 == ref4)

        # S6: 未显式 _设偏移目录 时对临时盘不落盘
        段表._设偏移目录(None)
        段表.设根(os.path.join(root, "sessions"))
        前文件 = set(os.listdir(sess_dir))
        段表._扫("11223344", log_path)
        后文件 = set(os.listdir(sess_dir))
        核("S6 临时盘不落任何偏移旁文件", 前文件 == 后文件)
    finally:
        段表.设根(None)
        段表._设偏移目录(None)
        段表.快照失效()
        shutil.rmtree(root, ignore_errors=True)

    print("段表增量测试 共 %d 项：过 %d、不过 %d，退 %d" % (PASS + FAIL, PASS, FAIL, 0 if FAIL == 0 else 1))
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
