#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""2026-12-08 T1-A 验收测试：钟索引 zstd 帧头单趟增量引擎。

核对：
  1. 多帧追加后，增量 建壳 与 全量=True 建壳 产出的壳文件逐字节一致；
  2. 文件未变动时 0 次解压直出；
  3. 追加新帧时严格从 上次帧头偏移 > 0 增量续扫（不回扫 0）；
  4. 尾巴半帧截断不崩、补齐完整帧后自愈并与全量一致；
  5. 文件被截断或原地重写（哪怕更大）自动回退从 0 全量扫，绝不留脏拍；
  6. 损坏的偏移 JSON 自动自愈；
  7. 坏 zstd 日志维持不写假覆盖、不落假偏移契约；
  8. 建段 同样走增量并与全量一致。
"""
import io
import json
import os
import shutil
import sys
import tempfile
import zstandard

# 确保 v3/run 在 sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
_V3_RUN = os.path.normpath(os.path.join(_HERE, "..", ".."))
if _V3_RUN not in sys.path:
    sys.path.insert(0, _V3_RUN)

from 模块.写轴.内部 import 钟索引 as Z  # noqa: E402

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


def 编帧(事件们):
    raw = ("\n".join(json.dumps(e, ensure_ascii=False) for e in 事件们) + "\n").encode("utf-8")
    return zstandard.ZstdCompressor().compress(raw)


def 造木(ms, txt="你好"):
    return {"type": "user/message", "time": ms, "data": {"source": {"kind": "user"}, "content": txt}}


def 造夏(ms, txt="在的"):
    return {"type": "assistant/message", "time": ms, "data": {"message": {"content": [{"type": "text", "text": txt}]}}}


def 造空转(ms):
    return {"type": "assistant/message", "time": ms, "data": {"message": {"content": [{"type": "tool_use", "name": "read"}]}}}


def 造程序(ms):
    return {"type": "user/message", "time": ms, "data": {"source": {"kind": "user"}, "content": "[SWITCHMAN:NOW] 00:00"}}


def 造工具结果(ms):
    return {"type": "tool/result", "time": ms, "data": {"output": "x" * 2048}}


def 造环境():
    root = tempfile.mkdtemp(prefix="clock-inc-")
    cwd = os.path.join(root, "ws")
    dsh_home = os.path.join(root, "dsh")
    os.makedirs(cwd, exist_ok=True)
    import re as _re
    flat = _re.sub(r"[\\/:]+", "-", os.path.abspath(cwd)).strip("-")
    proj_name = "--%s--" % flat
    sess_dir = os.path.join(dsh_home, "sessions", proj_name, "session-00000000-0000-4000-8000-000000000000")
    os.makedirs(sess_dir, exist_ok=True)
    log_path = os.path.join(sess_dir, "session.v4.jsonl.zstd")
    return root, cwd, dsh_home, log_path


def 读文本(p):
    with io.open(p, "r", encoding="utf-8") as fh:
        return fh.read()


def main():
    # 暂禁段表依赖（让测试只隔离在临时盘）
    原段行们 = Z._段行们
    Z._段行们 = lambda: []
    roots = []
    try:
        # ── I1 + I2 + I3: 多帧追加 + 0 解压快路 + 增量 offset > 0 + 与全量逐字节一致
        root, cwd, dsh_home, log_path = 造环境()
        roots.append(root)
        T0 = 1796600000000  # 2026-12-07 附近
        f1 = 编帧([造木(T0 + 1000, "第一句"), 造工具结果(T0 + 2000), 造程序(T0 + 3000), 造夏(T0 + 4000, "回复一")])
        f2 = 编帧([造空转(T0 + 5000), 造木(T0 + 6000, "第二句"), 造夏(T0 + 7000, "回复二")])
        with open(log_path, "wb") as fh:
            fh.write(f1 + f2)

        _, n1, ok1 = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home)
        核("I1a 首次建壳成功且拍数=4", ok1 and n1 == 4, "n1=%s ok1=%s" % (n1, ok1))
        核("I1b 偏移文件已生成", os.path.isfile(Z.偏移路(cwd, "aabbccdd")))

        # I2: 文件无变动 → 0 次调用 _单趟扫文件
        调用记录 = []
        原扫 = Z._单趟扫文件

        def 探针扫(路, 起=0):
            调用记录.append(起)
            return 原扫(路, 起=起)

        Z._单趟扫文件 = 探针扫
        try:
            _, n2, ok2 = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home)
            核("I2 未变动文件 0 解压直出（_单趟扫文件调用=0）", ok2 and n2 == 4 and len(调用记录) == 0, "calls=%s" % (调用记录,))

            # I3: 追加第 3 帧（含跨零点 +10 小时）→ 必须从 起 > 0 增量续扫
            f3 = 编帧([造木(T0 + 36_000_000, "跨天句"), 造工具结果(T0 + 36_001_000), 造夏(T0 + 36_002_000, "跨天答")])
            with open(log_path, "ab") as fh:
                fh.write(f3)
            _, n3, ok3 = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home)
            核("I3a 追加新帧只走增量（起 > 0 且仅调用 1 次）", ok3 and n3 == 6 and len(调用记录) == 1 and 调用记录[0] > 0, "calls=%s n3=%s" % (调用记录, n3))
        finally:
            Z._单趟扫文件 = 原扫

        增量文 = 读文本(Z.壳路(cwd, "aabbccdd"))
        _, n_full, ok_full = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home, 全量=True)
        全量文 = 读文本(Z.壳路(cwd, "aabbccdd"))
        核("I3b 增量建壳与全量建壳产出的壳账 100% 逐字节一致", ok_full and n_full == 6 and 增量文 == 全量文)

        # ── I4: 尾巴半帧截断不崩，补齐完整帧后自愈并与全量一致 ──────────────────
        f4 = 编帧([造木(T0 + 36_010_000, "第四帧木"), 造夏(T0 + 36_011_000, "第四帧夏")])
        原长 = os.path.getsize(log_path)
        with open(log_path, "ab") as fh:
            fh.write(f4[: max(5, len(f4) // 2)])  # 故意截断半帧
        _, n_half, ok_half = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home)
        核("I4a 尾巴半帧截断时不崩且保住已有 6 拍", ok_half and n_half == 6, "n_half=%s" % n_half)

        # 把半帧补成完整 f4
        with open(log_path, "r+b") as fh:
            fh.truncate(原长)
            fh.seek(原长)
            fh.write(f4)
        _, n_heal, ok_heal = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home)
        补齐增量文 = 读文本(Z.壳路(cwd, "aabbccdd"))
        Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home, 全量=True)
        补齐全量文 = 读文本(Z.壳路(cwd, "aabbccdd"))
        核("I4b 补齐完整帧后增量自愈拿到 8 拍且与全量逐字节一致", ok_heal and n_heal == 8 and 补齐增量文 == 补齐全量文, "n_heal=%s" % n_heal)

        # ── I5: 原地重写为更大的不同文件（首 64 字节变了）→ 自动回退全量不留旧拍 ──
        新内容 = 编帧([造木(T0 + 80_000_000, "全新会话A" + "z" * 4000), 造夏(T0 + 80_001_000, "全新回复A" + "y" * 4000)])
        with open(log_path, "wb") as fh:
            fh.write(新内容)
        _, n_rew, ok_rew = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home)
        核("I5 文件原地重写后自动回退全量，绝不残留旧拍（拍数=2）", ok_rew and n_rew == 2, "n_rew=%s" % n_rew)

        # ── I6: 损坏的偏移 JSON 自动自愈 ────────────────────────────────────────
        with io.open(Z.偏移路(cwd, "aabbccdd"), "w", encoding="utf-8") as fh:
            fh.write("{broken json!!!")
        _, n_bad_off, ok_bad_off = Z.建壳(cwd, "aabbccdd", dsh_home=dsh_home)
        重读偏移 = Z._读偏移(cwd, "aabbccdd")
        核("I6 损坏偏移 JSON 自动自愈并重写合法偏移", ok_bad_off and n_bad_off == 2 and len(重读偏移) == 1)

        # ── I7: 坏 zstd 日志保持不写假覆盖契约 ───────────────────────────────────
        root2, cwd2, dsh_home2, log_path2 = 造环境()
        roots.append(root2)
        with open(log_path2, "wb") as fh:
            fh.write(b"not-a-zstd-stream-at-all")
        _, n_corrupt, ok_corrupt = Z.建壳(cwd2, "aabbccdd", dsh_home=dsh_home2)
        详情2 = Z._读壳_详情(cwd2, "aabbccdd")
        核("I7 坏 zstd 日志不崩、拍数=0 且不写假覆盖", ok_corrupt and n_corrupt == 0 and len(详情2["块"]) == 0)

        # ── I8: 建段 同样走增量并与全量一致 ─────────────────────────────────────
        root3, cwd3, dsh_home3, log_path3 = 造环境()
        roots.append(root3)
        原files = Z.session_files
        Z.session_files = lambda c, h=None: {"aabbccdd": [log_path3]}
        try:
            with open(log_path3, "wb") as fh:
                fh.write(编帧([造木(T0 + 1000, "段内木1"), 造夏(T0 + 2000, "段内夏1")]))
            _, dn1 = Z.建段(cwd3, "aabbccdd", T0, T0 + 100_000)
            with open(log_path3, "ab") as fh:
                fh.write(编帧([造木(T0 + 3000, "段内木2"), 造夏(T0 + 4000, "段内夏2")]))
            _, dn2 = Z.建段(cwd3, "aabbccdd", T0, T0 + 100_000)
            段增文 = 读文本(Z.壳路(cwd3, "aabbccdd"))
            _, dn_full = Z.建段(cwd3, "aabbccdd", T0, T0 + 100_000, 全量=True)
            段全文 = 读文本(Z.壳路(cwd3, "aabbccdd"))
            核("I8 建段增量续扫（2→4 拍）与全量建段逐字节一致", dn1 == 2 and dn2 == 4 and dn_full == 4 and 段增文 == 段全文)
        finally:
            Z.session_files = 原files
        # ── I9: 同毫秒同人去重口径钉死（与老 拍们_日志 一致） ───────────────────
        root4, cwd4, dsh_home4, log_path4 = 造环境()
        roots.append(root4)
        with open(log_path4, "wb") as fh:
            fh.write(
                编帧([造木(T0 + 5000, "同毫秒甲"), 造木(T0 + 5000, "同毫秒乙"), 造夏(T0 + 5000, "同毫秒夏")])
                + 编帧([造木(T0 + 5000, "跨帧同毫秒丙")])
            )
        old_dedup = Z.拍们_日志([log_path4])
        _, n_dedup, ok_dedup = Z.建壳(cwd4, "aabbccdd", dsh_home=dsh_home4)
        inc_ticks = Z.拍们(cwd4, "aabbccdd", T0, T0 + 100_000)
        核(
            "I9 同毫秒相邻去重（木木并 1、木夏木保序）与老 拍们_日志 口径完全一致",
            ok_dedup and n_dedup == 3 and len(old_dedup) == 3 and inc_ticks == old_dedup,
            "n=%s old=%s inc=%s" % (n_dedup, old_dedup, inc_ticks),
        )
    finally:
        Z._段行们 = 原段行们
        for r in roots:
            shutil.rmtree(r, ignore_errors=True)

    print("钟索引增量测试 共 %d 项：过 %d、不过 %d，退 %d" % (PASS + FAIL, PASS, FAIL, 0 if FAIL == 0 else 1))
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
