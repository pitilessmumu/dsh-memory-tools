# coding: utf-8
"""钟本段薄出口（副本）：只调 `钟索引.本段`，把事实打成一行 JSON 给 host。

规矩（龙娘 2026-12-05 第 6 轮）：
  · 逻辑完全调 `钟索引.本段`，不另立事实源、不重写扫描器；
  · 查询时刻用「当前查询时刻」，不拿目标起点充查询时刻（否则看不见后来的外部刀）；
  · `新鲜=True` 失效进程内段表缓存，不许拿旧缓存假称没有新刀；
  · 已定起只经本段内部那个「整秒唯一界」判定规范化一次，输出窗口的规范毫秒。

用法：
    python 钟段.py --cwd <工作区> --壳 <完整会话号> --已定起 <目标起点毫秒> [--查询 <毫秒>]
退出码：0 有事实 / 1 读不出或认不出 / 2 参数不对。
"""
import json
import os
import sys
import time

# 第 10 轮外审：不在导入时把「按脚本层级猜的根」塞进 sys.path——那样显式根缺模块时
# 会顺着 sys.path 命中生产 v3/run，等于偷借生产实现。只在 main 里插唯一受控根。
_脚本旁 = os.path.normpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "v3", "run")
)


def 定依赖根(cwd, 显式=None):
    """选唯一受控依赖根：显式注入 > 请求绑定的工作区；都不可用就回 None（报不可用）。

    不回退到「脚本所在根」——那只允许作为显式模式（调用方自己传 --依赖根）使用。
    """
    if 显式:
        return os.path.normpath(显式) if os.path.isdir(显式) else None
    按工作区 = os.path.join(cwd, ".dsh-switchman", "v3", "run")
    if os.path.isdir(按工作区):
        return 按工作区
    return None


def 停(码, 话):
    sys.stdout.write(json.dumps({"ok": False, "错": 话}, ensure_ascii=False) + "\n")
    raise SystemExit(码)


def main(参):
    值 = {}
    i = 0
    while i < len(参):
        a = 参[i]
        if a not in ("--cwd", "--壳", "--已定起", "--查询", "--依赖根", "--会话根"):
            停(2, "认不得参数 %s" % a)
        if i + 1 >= len(参):
            停(2, "%s 后面没跟值" % a)
        值[a] = 参[i + 1]
        i += 2
    if "--壳" not in 值:
        停(2, "缺 --壳")
    if "--已定起" not in 值:
        停(2, "缺 --已定起")
    try:
        已定起 = int(值["--已定起"])
    except ValueError:
        停(2, "--已定起 要毫秒整数")
    try:
        查询 = int(值.get("--查询") or int(time.time() * 1000))
    except ValueError:
        停(2, "--查询 要毫秒整数")
    cwd = 值.get("--cwd") or os.getcwd()
    依赖 = 定依赖根(cwd, 值.get("--依赖根"))
    if 依赖 is None:
        停(1, "依赖根不可用：既没有显式 --依赖根，cwd 下也没有 .dsh-switchman/v3/run")
    if 依赖 not in sys.path:
        sys.path.insert(0, 依赖)
    壳 = 值["--壳"].strip()

    try:
        from 模块.写轴.内部 import 钟索引
    except Exception as e:  # noqa: BLE001
        停(1, "钟索引装不上：%s: %s" % (type(e).__name__, e))

    try:
        事实 = 钟索引.本段(cwd, 壳, 查询, 已定起=已定起, 新鲜=True,
                         会话根=(值.get("--会话根") or None))
    except Exception as e:  # noqa: BLE001
        停(1, "本段算不出：%s: %s" % (type(e).__name__, e))

    if not isinstance(事实, dict):
        停(1, "本段返回的不是对象：%r" % (事实,))

    出 = {
        "ok": True,
        "壳": 壳,
        "查询": 查询,
        "已定起": 已定起,
        "window": 事实.get("window"),
        "status": 事实.get("status"),
        "evidence": 事实.get("evidence"),
    }
    sys.stdout.write(json.dumps(出, ensure_ascii=False, default=str) + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main(sys.argv[1:]))
