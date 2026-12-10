# coding: utf-8
"""重建索引回归（2026-12-03 全审第 8、9 条）。

一、换名成功、写戳失败：两件线上产物必须从 .bak 回滚，并把「戳没写成」带回外层；
   不许留下「新产物配旧戳」。（全审第 8 条）
二、重建锁认「本进程已持有」：pid + nonce 逐字相等（没给 nonce 时看 pid）；
   同 pid 不同 nonce、或 nonce 只是锁原文的子串，都不许静默复用。（全审第 9 条）

只碰 tempfile；戳、锁、自动重建账全部改道或打桩，真库/真戳/真账一个字节不碰。
跑法：
    python .dsh-switchman\\v3\\run\\共用\\册\\测试_重建索引.py
退码：0 全过 / 1 有不过。
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from 共用.册 import 重建索引, 索引新旧

好 = 0
坏 = []


def 核(名, 得, 该):
    global 好
    if 得 == 该:
        好 += 1
        print("过  %s" % 名)
    else:
        坏.append("%s：得到 %r，应为 %r" % (名, 得, 该))
        print("红  %s：得到 %r，应为 %r" % (名, 得, 该))


def 验换名写戳失败回滚():
    """写戳抛错 → 两件都不换（回滚），成=False，话里写清「戳没写成／已回滚」。"""
    with tempfile.TemporaryDirectory(prefix="重建-戳-") as tmp:
        t = Path(tmp)
        线上库, 线上向量 = t / "v3.db", t / "emb.npz"
        临时库, 临时向量 = t / "v3.new.db", t / "emb.new.npz"
        线上库.write_bytes(b"OLD-DB")
        线上向量.write_bytes(b"OLD-VEC")
        临时库.write_bytes(b"NEW-DB")
        临时向量.write_bytes(b"NEW-VEC")
        with patch.object(重建索引, "_写戳", side_effect=OSError("造出来的：戳写不进去")):
            果 = 重建索引._换名(线上库, 线上向量, 临时库, 临时向量, ())
        核("换名-戳失败 成=False", 果["成"], False)
        核("换名-戳失败 回滚=True", 果["回滚"], True)
        核("换名-戳失败 话里写清戳和回滚",
           ("戳没写成" in 果["说"] and "已回滚" in 果["说"]), True)
        核("换名-戳失败 线上库回旧", 线上库.read_bytes(), b"OLD-DB")
        核("换名-戳失败 线上向量回旧", 线上向量.read_bytes(), b"OLD-VEC")
        核("换名-戳失败 临时件没留在线上", (临时库.exists(), 临时向量.exists()), (False, False))


def 验换名写戳成功():
    """写戳写成 → 成=True、戳文件在；自动重建账打桩，不碰真账。"""
    with tempfile.TemporaryDirectory(prefix="重建-戳成-") as tmp:
        t = Path(tmp)
        线上库, 线上向量 = t / "v3.db", t / "emb.npz"
        临时库, 临时向量 = t / "v3.new.db", t / "emb.new.npz"
        线上库.write_bytes(b"OLD-DB")
        线上向量.write_bytes(b"OLD-VEC")
        临时库.write_bytes(b"NEW-DB")
        临时向量.write_bytes(b"NEW-VEC")
        戳 = t / "index-stamp"
        with patch.object(重建索引.路径, "索引戳", return_value=戳), \
                patch.object(索引新旧, "记成", lambda *a, **k: None):
            果 = 重建索引._换名(线上库, 线上向量, 临时库, 临时向量, ())
        核("换名-戳写成 成=True", 果["成"], True)
        核("换名-戳写成 线上库是新件", 线上库.read_bytes(), b"NEW-DB")
        核("换名-戳写成 戳文件在", 戳.is_file(), True)


def 验锁认本进程持有():
    """同 pid：nonce 逐字相等才算自己；不同 nonce／子串都不复用。"""
    with tempfile.TemporaryDirectory(prefix="重建-锁-") as tmp:
        锁路 = Path(tmp) / ".auto-rebuild.lock"
        with patch.object(重建索引.路径, "自动重建锁", return_value=锁路):
            锁路.write_text("%d\n%.0f\n%s\n" % (os.getpid(), time.time(), "aaaa11112222"),
                            encoding="utf-8")
            核("锁-同pid同nonce 认已持有", 重建索引._抢重建锁("aaaa11112222"), "")
            核("锁-同pid不同nonce 不静默复用", 重建索引._抢重建锁("bbbb33334444"), None)
            核("锁-nonce 子串不算", 重建索引._抢重建锁("aaaa1111"), None)
            核("锁-没给nonce同pid 认本进程", 重建索引._抢重建锁(""), "")


def main():
    验换名写戳失败回滚()
    验换名写戳成功()
    验锁认本进程持有()
    print("合计：过 %d 败 %d" % (好, len(坏)))
    for x in 坏:
        print("  -", x)
    return 1 if 坏 else 0


if __name__ == "__main__":
    sys.exit(main())
