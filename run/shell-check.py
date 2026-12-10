# -*- coding: utf-8 -*-
"""换壳自检：新壳进门第一件事跑这个，把三项报出来再干活。

为什么要有它（2026-11-02 木木问「换壳时每个壳必须带日期，你是否强执行了没有」）：
以前只有「实现」——宿主换壳时自动往首条消息插日期标签、顺手 rename 会话标题——
**没有任何校验，插失败也不喊**。现在改成机器查：
  ① 首条消息首行有没有完整日期（【MM-DD HH:mm · …】）
  ② 会话列表里的标题有没有同一个日期
  ③ 注入块多少字（宿主机日志里的实测值，不是估的）
三项都从磁盘上的真实数据读（会话原文 + 投影缓存 + 宿主日志），不靠我记。

跑法：python .dsh-switchman\\run\\shell-check.py           查最新那个会话
      python .dsh-switchman\\run\\shell-check.py aef2fa70  查指定的（id 前缀够）
退出码：三项全过 0，否则 1。
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

WS = Path(r"C:\1user\Documents\deepseek-harness\default-workspace")
DSH = Path(r"C:\1user\.dsh")
PROJ = DSH / "storages" / "session_projcache" / "sessions"
SESS = DSH / "sessions" / "--C-Users-19229-Documents-deepseek-harness-default-workspace--"
HOST_LOG = DSH / "logs" / "switchman-host.log"
UNPACK = WS / ".dsh-switchman" / "run" / "unpack-session.js"
ELECTRON = Path(r"D:\1app\DeepSeek Harness.exe")

DATE_HEAD = re.compile(r"^\s*【(\d{2})-(\d{2}) (\d{2}):(\d{2})")
# 「· 主题」是加分项不是日期项：2026-11-05 换壳那天注入块超时，主题取不到，标题只剩
# 【11-05 23:50】。日期是有的（木木要的就是日期），所以日期项照过，主题缺了单独报一句。
DATE_TOPIC = re.compile(r"【\d{2}-\d{2} \d{2}:\d{2} · ")
INJ_LINE = re.compile(r"记忆注入块已生成[：:]\s*(\d+)\s*字")
LOG_TS = re.compile(r"^\[(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)Z\]")
INJ_FLOOR = 300     # 注入块少于这个字数，等于没注入
# 2026-11-05 加：只认半小时内的那一条。不加这一条，11-03 的旧绿行会把今天连续两天的
# 「注入块全部超时失败」盖住——报绿比报红更坏（第八条第五款：说「好了」得答得出拿什么比的）。
INJ_FRESH_SEC = 1800


def newest_proj(prefix=None):
    files = [p for p in PROJ.glob("*.json")]
    if prefix:
        files = [p for p in files if prefix in p.name]
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def read_title(proj_path):
    d = json.loads(proj_path.read_text(encoding="utf-8"))
    return ((d.get("record") or {}).get("rows") or {}).get("title", {}).get("val") or ""


def find_zstd(sid):
    d = SESS / sid
    if d.is_dir():
        z = sorted(d.glob("*.zstd"))
        if z:
            return z[0]
    cand = sorted(SESS.glob(sid + "*"))
    for c in cand:
        if c.is_dir():
            z = sorted(c.glob("*.zstd"))
            if z:
                return z[0]
    return None


def decode_first_user(zstd):
    """解多帧 zstd 的会话原文，取第一条 user/message 的正文。"""
    out = Path(tempfile.gettempdir()) / "shell-check-dump.jsonl"
    env = dict(os.environ)
    env["ELECTRON_RUN_AS_NODE"] = "1"
    r = subprocess.run([str(ELECTRON), str(UNPACK), str(zstd), str(out)],
                       capture_output=True, env=env, timeout=180)
    # 别用 text=True：子进程输出里混着非 UTF-8 字节，Windows 会按 GBK 解、当场抛
    # UnicodeDecodeError（2026-11-02 踩过），拿 bytes 自己按 utf-8 宽松解。
    msg = (r.stderr or r.stdout or b"").decode("utf-8", "replace")[:200]
    if r.returncode != 0 and not out.is_file():
        return None, msg
    with out.open(encoding="utf-8") as f:
        for ln in f:
            try:
                d = json.loads(ln)
            except Exception:
                continue
            if d.get("type") != "user/message":
                continue
            for part in (d.get("data") or {}).get("content") or []:
                if part.get("type") == "text" and (part.get("text") or "").strip():
                    return part["text"], None
    return None, "会话原文里没有 user/message"


def last_inject():
    """最后一条「注入块已生成」的字数和它有多旧（秒）。没生成过返回 (None, None)。"""
    if not HOST_LOG.is_file():
        return None, None
    n = None
    age = None
    now = datetime.datetime.now(datetime.timezone.utc)
    for ln in HOST_LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        m = INJ_LINE.search(ln)
        if not m:
            continue
        n = int(m.group(1))
        t = LOG_TS.match(ln)
        age = None
        if t:
            try:
                ts = datetime.datetime.fromisoformat(t.group(1)).replace(tzinfo=datetime.timezone.utc)
                age = (now - ts).total_seconds()
            except Exception:
                age = None
    return n, age


def main():
    prefix = sys.argv[1] if len(sys.argv) > 1 else None
    proj = newest_proj(prefix)
    if not proj:
        print("找不到会话缓存，没法自检（%s）" % PROJ)
        return 1
    sid = proj.stem
    title = read_title(proj)
    print("会话：%s" % sid)

    ok = 0
    late = 0

    # ① 首条消息首行日期
    z = find_zstd(sid)
    text, err = (None, "找不到会话原文 .zstd")
    if z:
        text, err = decode_first_user(z)
    if not text:
        print("① 首条首行日期：查不到（%s）" % err)
    else:
        first = text.splitlines()[0] if text.splitlines() else ""
        m = DATE_HEAD.match(first)
        if m:
            ok += 1
            tip = "" if DATE_TOPIC.match(first) else "（日期有，但没有「· 主题」——注入块没取到）"
            print("① 首条首行日期：有 —— %s%s" % (first[:40], tip))
        else:
            print("① 首条首行日期：**没有** —— 首行是：%s（压缩路续跑不换壳，这一项本来就不适用）"
                  % (first[:60] or "（空）"))

    # ② 会话标题日期
    t = DATE_HEAD.match(title or "")
    if t:
        ok += 1
        tip = "" if DATE_TOPIC.match(title or "") else "（日期有，没有主题）"
        print("② 会话标题日期：有 —— %s%s" % (title[:40], tip))
    else:
        print("② 会话标题日期：**没有** —— 标题是：%s（压缩路续跑不换壳，这一项本来就不适用）"
              % (title[:60] or "（空）"))

    # ③ 注入块字数
    n, age = last_inject()
    if n is None:
        print("③ 注入块字数：宿主机日志里没有那一行（%s）" % HOST_LOG)
    else:
        stale = age is None or age > INJ_FRESH_SEC
        if n >= INJ_FLOOR and not stale:
            ok += 1
        if stale:
            print("③ 注入块字数：**这次没生成** —— 日志里最后一条是 %d 字，已经是 %.1f 小时前；"
                  "注入块常年超时的账在 记忆\\接力.md" % (n, (age or 0) / 3600))
        else:
            print("③ 注入块字数：%d 字（下限 %d）%s"
                  % (n, INJ_FLOOR, "" if n >= INJ_FLOOR else " **偏少**"))

    # ④ helper 与看门狗（2026-11-02 加）：环境一异常，换壳后会被放大，进门先扫一眼。
    # DECISION: 换壳自检加 helper 与开关两项 | when: 2026-11-02 | cause: 现场逼的
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:8766/health", timeout=6) as r:
            h = json.loads(r.read().decode("utf-8", "replace"))
        late += 1
        print("④ helper：在跑（%s，pid %s）" % (h.get("model"), h.get("pid")))
    except Exception:
        print("④ helper：**没在跑** —— 看门狗该会拉起，等一分钟再看；"
              "还不行翻 .dsh-switchman\\helper\\watchdog.log")

    # ⑤ 换壳开关：临时开成 true 的必须改回 false，不然水位到线它会自己换壳
    # 2026-11-06 改：木木 03:5x 定「验通就设成默认」，配置注释里记着来龙去脉（第 90-98 行）。
    # 不再一律判红：true 且前面注释写了「设成默认」，就是常态开着，不是忘了关。
    cfg = r"C:\1user\.dsh\profiles\desktop\cordis.patch.yml"
    try:
        txt = open(cfg, encoding="utf-8").read()
        if "wmNewSessionHandover: true" in txt:
            idx = txt.find("wmNewSessionHandover: true")
            before = txt[max(0, idx - 1200):idx]
            if "设成默认" in before or "默认回 true" in before:
                print("⑤ 换壳开关：true（已验通设默认，见 cordis.patch.yml 第 90-98 行注释）")
            else:
                print("⑤ 换壳开关：**还是 true** —— 临时测试忘了关；换不换由木木说（11-01 定）")
        else:
            print("⑤ 换壳开关：false（常态）")
    except Exception as e:
        print("⑤ 换壳开关：读不到（%s）" % type(e).__name__)

    # ⑥ 听写指向（2026-11-02 加）：target-session.txt 必须指着当前会话，
    # 否则木木对着球说的话全投到别的会话去了，我这头一句都收不到。
    # 这条以前写在记忆里当规矩（「每开新会话第一件事就改」），靠记性，今天就忘了一次。
    try:
        tgt = open("C:\1user/Documents/deepseek-harness/default-workspace/.dsh-switchman/dictation/target-session.txt", encoding="utf-8-sig").read().strip()
        if not tgt:
            print("⑥ 听写指向：空着（=自动挑，可能投错会话）")
        elif sid and tgt != sid:
            print("⑥ 听写指向：**指着别的会话** —— %s；当前是 %s，改过来，不然听写收不到" % (tgt, sid))
        else:
            print("⑥ 听写指向：当前会话，对的")
    except Exception as e:
        print("⑥ 听写指向：读不到（%s）" % type(e).__name__)

    # ⑦ 归档四步链（2026-11-04 加）：以前靠我想起来才跑，今天积压 0.67MB / 598 帧才被
    # 翻出来——「手动跑才有」就等于没自动保存。焊在进门第一个动作上，不靠记性。
    # 成本：一次 pwsh + 一行输出，约三百字；比事后重新捞一遍原文便宜三个数量级。
    # DECISION: 归档增量焊进 shell-check | when: 2026-11-04 | cause: 想不起来就等于没跑
    try:
        node = Path(r"C:\1user\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe")
        run_js = WS / ".dsh-switchman" / "run" / "archive-run.mjs"
        if not node.is_file() or not run_js.is_file():
            print("⑦ 归档增量：**缺文件** —— %s" % (run_js if not run_js.is_file() else node))
        else:
            r = subprocess.run([str(node), str(run_js)], capture_output=True,
                               cwd=str(WS), timeout=180)
            out = (r.stdout or b"").decode("utf-8", "replace")
            err = (r.stderr or b"").decode("utf-8", "replace")
            lines = [l.strip() for l in out.splitlines() if l.strip()]
            if r.returncode != 0:
                print("⑦ 归档增量：**跑挂了** rc=%d —— %s"
                      % (r.returncode, (err or out)[-160:].replace("\n", " ")))
            else:
                head = next((l for l in lines if l.startswith("会话 ")), "")
                tot = next((l for l in lines if l.startswith("切了")), "")
                m1 = re.search(r"会话\s*(\d+)\s*个：新抄\s*(\d+)\s*个[（(]([^）)]*)", head)
                m2 = re.search(r"合计\s*([\d,]+)\s*字", tot)
                if m1:
                    print("⑦ 归档增量：%s 个会话，新抄 %s 个（%s），库内合计 %s 字"
                          % (m1.group(1), m1.group(2), m1.group(3) or "0 MB",
                             m2.group(1) if m2 else "?"))
                else:
                    print("⑦ 归档增量：跑完但读不出汇总 —— %s" % (head[:100] or "无输出"))
    except subprocess.TimeoutExpired:
        print("⑦ 归档增量：**超时** —— 后台还在跑，过会儿看 .dsh-switchman\\archive\\archive-state.json")
    except Exception as e:
        print("⑦ 归档增量：**没跑成**（%s: %s）" % (type(e).__name__, e))

    # ⑧ 日审（2026-11-11 01:28 木木定）：每天审一次，**进门第一件事就审**，不许拖到收尾——
    # 收尾时人已经累了，审出来也是走过场。程序只算时间、只记账，审和判绿红是我的事；
    # 审完自己记，**不向他点头要批**，记完在 记忆\现场.md 里单独空一块告知他就行。
    # DECISION: 日审焊进进门自检 | when: 2026-11-11 | cause: 靠记性审，就等于没审
    print("")
    print("—— 日审 ——")
    try:
        v3 = WS / ".dsh-switchman" / "v3"
        if str(v3) not in sys.path:
            sys.path.insert(0, str(v3))
        # 2026-11-14 拆骨把 `取册` 那个 importlib 层撤了，改直接走册；
        # 2026-11-15 04:55 这行还是老写法 → ⑧ 一直报 ModuleNotFoundError，改成跟 抽屉自检.py 一样。
        import run.共用.册.抽屉 as 抽屉  # noqa: F401
        审 = 抽屉.算日审()
        if 审["该审了"]:
            print("⑧ 日审：**%s** —— 先审再干活，不许拖到收尾。" % 审["话"])
            print("   抽三根针，柜里的坐标跟原文对一遍，判绿还是红；审完自己记，不问他。")
            print("   记法：走册里的 `抽屉.记日审(三根, 结果, 红在哪)`（V3 的 `册\\抽屉.py`），不手改 json；")
            print("         记完在 `记忆\\现场.md` 里单独空一块写「日审：绿／红 + 三根」，让他一眼看见。")
        else:
            print("⑧ 日审：%s" % 审["话"])
    except Exception as e:
        print("⑧ 日审：读不到（%s: %s）" % (type(e).__name__, e))
    print("")

    # ⑨ 备用金：一天一份、一天过完了再放（木木 2026-11-15 06:56–06:57 定）。
    # 「放进去就不再动」——所以这里只补缺的天，老的一份不覆盖；今天还没过完，程序自己跳。
    # DECISION: 备用金焊进进门自检 | when: 2026-11-15 | cause: 靠我记得放，断了四天（11-12 只放了 830 字节半截）
    print("")
    print("—— 备用金 ——")
    try:
        保底 = WS / ".dsh-switchman" / "run" / "保底.py"
        if not 保底.is_file():
            print("⑨ 备用金：找不到 %s" % 保底)
        else:
            r = subprocess.run([sys.executable, "-X", "utf8", str(保底), "--放"],
                               capture_output=True, encoding="utf-8", errors="replace")
            出 = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            尾巴 = [x for x in 出 if x.startswith("新放 ") or "还没过完" in x or "放：" in x]
            print("⑨ 备用金：%s" % ("；".join(尾巴) if 尾巴 else "没话可说（退 %d）" % r.returncode))
    except Exception as e:
        print("⑨ 备用金：放不了（%s: %s）" % (type(e).__name__, e))
    # ⑩ 快照：只报「最后一份是几小时前」，超过 WARN_HOURS 才顶一句（不在这儿建，
    # 建快照挂在 重建索引 成功之后；这里只负责让它别悄悄烂掉）。
    # DECISION: 快照挂进门自检只报不建 | when: 2026-11-15 | cause: 一天没跑没人知道，它怕的就是「以为有备份」
    try:
        快照 = WS / ".dsh-switchman" / "v3" / "快照.py"
        if not 快照.is_file():
            print("⑩ 快照：找不到 %s" % 快照)
        else:
            r = subprocess.run([sys.executable, "-X", "utf8", str(快照), "--check"],
                               capture_output=True, encoding="utf-8", errors="replace")
            出 = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            print("⑩ 快照：%s" % (出[-1] if 出 else "没话可说（退 %d）" % r.returncode))
    except Exception as e:
        print("⑩ 快照：查不了（%s: %s）" % (type(e).__name__, e))

    # ⑪ 备用金可达性考卷（木木 2026-11-16 00:52 定：接进进门自检）。
    # 11-13 定的「三条门口」里这一条本来该常跑，可 V2 那个收口闸（归并版四把）11-14 整批下架之后
    # 就没人跑它了——考卷一直在盘上躺着，越界了也没人喊。落在进门自检这儿：每次换壳当场看见。
    # 它只读扫件、不动任何东西：报「活区越界 N 处」就是有脚本惦记 E 盘那部备用金。
    try:
        考卷 = WS / ".dsh-switchman" / "run" / "check-备用金.py"
        if not 考卷.is_file():
            print("⑪ 备用金考卷：找不到 %s" % 考卷)
        else:
            r = subprocess.run([sys.executable, "-X", "utf8", str(考卷)],
                               capture_output=True, encoding="utf-8", errors="replace")
            出 = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            头 = next((x for x in 出 if x.startswith("通过：") or x.startswith("不通过：")), "")
            越 = [x for x in 出 if "活区越界" in x]
            print("⑪ 备用金考卷：%s" % ("；".join([头] + 越) if 头 else "没话可说（退 %d）" % r.returncode))
    except Exception as e:
        print("⑪ 备用金考卷：跑不了（%s: %s）" % (type(e).__name__, e))
    print("")

    print("自检 %d/3 %s（④⑤⑥⑦⑧ 只报不判，见上几行；压缩路续跑时 ① ② 不适用）"
          % (ok, "PASS" if ok == 3 else "FAIL"))
    return 0 if ok == 3 else 1


if __name__ == "__main__":
    sys.exit(main())
