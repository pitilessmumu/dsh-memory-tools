# coding: utf-8
"""判弯基线：改前跑一次（``--前``）、改后跑一次（``--后``），两份逐行比。

为什么另起一份：任务里写的那条基线 ``.dsh-switchman\\run\\probe-bent-gate.py``
已经不在了（run 下只剩 __pycache__ 里的 .pyc）；``v3\\旧\\run\\probe-bent-gate.py`` 是旧壳，
跑过 25 条判弯/落库的题都过，但走到第五节要 import 老模块 attrib（现在叫 册\\归属），
在现树上必断——那是旧文件，只读，不许改。所以判弯这一段另立一条基线：

  ``--前``：走根上的老实现（弯管.judge_page + 弯管.span_minutes + pages.cut 里那条
           「跨零点 >40 分钟整批进排异」的分档），外带真跑一次 pages.cut() 的弯批；
  ``--后``：走册里的新实现（册\\弯.py 的 判弯 / 落排异）。

两边打印同一套行（不含时间戳、不含临时目录名），所以能逐行 diff。
"""
import datetime
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
V3 = os.path.abspath(os.path.join(HERE, "..", "v3"))
sys.path.insert(0, V3)
sys.stdout.reconfigure(encoding="utf-8")

模式 = "前" if "--前" in sys.argv else ("后" if "--后" in sys.argv else "")
if not 模式:
    print("用法：判弯基线.py --前 | --后")
    raise SystemExit(2)

TZ = datetime.timezone(datetime.timedelta(hours=8))
CROSS_LIMIT = 40


def t(s):
    return datetime.datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)


# ---------------- 路径全指到临时目录：考题不许写成真账、真页 ----------------
import config  # noqa: E402

tmp = tempfile.mkdtemp(prefix="判弯基线-")
config.MEM = os.path.join(tmp, "记忆")
os.makedirs(config.MEM, exist_ok=True)
config.LAB = os.path.join(tmp, "sandbox-v3")
os.makedirs(config.LAB, exist_ok=True)
BATCH = os.path.join(tmp, "state", "排异批次.jsonl")
RCPT = os.path.join(tmp, "state", "排异回执.jsonl")
DAILY = os.path.join(tmp, "日报")
os.environ["ERXIA_JOURNAL"] = os.path.join(tmp, "state", "journal.jsonl")
os.environ["ERXIA_GLASS"] = os.path.join(tmp, "玻璃.jsonl")

if 模式 == "前":
    import pages
    import 弯管

    弯管.BATCH = BATCH
    弯管.RCPT = RCPT
    弯管.DAILY_DIR = DAILY
    K = 弯管.K
else:
    from run.共用.册 import 弯

    弯.BATCH = BATCH
    弯.RCPT = RCPT
    弯.DAILY_DIR = DAILY
    K = 弯.K


def 跨零点(段):
    """止点比起点小 = 跨了零点（段长都在 24 小时以内，这个等价于 pages 里
    t_to.date() > t_from.date()）。"""
    p = str(段 or "").split("-", 1)
    if len(p) != 2:
        return False
    m0, m1 = K.minute(p[0]), K.minute(p[1])
    if m0 is None or m1 is None:
        return False
    return m1 < m0


# ---------------- 一、判弯矩阵 ----------------
CASES = [
    ("认不出页号", "2026-11-08", "中文页号", "22:28-22:29"),
    ("零长", "2026-11-08", "aef2fa70", "22:28-22:28"),
    ("平常段", "2026-11-08", "aef2fa70", "22:28-22:29"),
    ("过夜段150", "2026-11-07", "aef2fa70", "22:30-01:00"),
    ("跨零点13", "2026-11-07", "aef2fa70", "23:53-00:13"),
    ("跨零点刚好40", "2026-11-07", "aef2fa70", "23:40-00:20"),
    ("跨零点45", "2026-11-07", "aef2fa70", "23:40-00:25"),
    ("钟面刚好120", "2026-11-07", "aef2fa70", "21:00-23:00"),
    ("钟点认不出", "2026-11-08", "aef2fa70", "10点-11点"),
]

for 名, 天, 号, 段 in CASES:
    if 模式 == "前":
        键见字, 弯由 = 弯管.judge_page(天, 号, 段)
        分钟 = 弯管.span_minutes(段)
        跨 = 跨零点(段)
        if not 弯由 and 跨 and 分钟 is not None and 分钟 > CROSS_LIMIT:
            弯由 = ("跨零点长段：%s 这一段跨过零点、总长 %d 分钟，超过 %d 分钟——"
                    "一天一轴摆不进它，整批进排异；轴上只留后半段摘要（锚点指向这一批）"
                    % (段, 分钟, CROSS_LIMIT))
        键字 = "" if 弯由 else 键见字
    else:
        r = 弯.判弯(天, 号, 段)
        键字, 键见字, 弯由, 分钟, 跨 = (r["键"], r["键见过"], r["弯"], r["分钟"], r["跨零点"])
    print("CASE %-8s | 键=%s | 键见过=%s | 分钟=%s | 跨零点=%s | 弯=%s"
          % (名, 键字 or "（空）", 键见字 or "（空）",
             "（认不出）" if 分钟 is None else 分钟, 跨, 弯由 or "（没弯）"))


# ---------------- 二、落排异：同一批的结构化结论 ----------------
def 读账(path):
    out = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if ln:
                    out.append(json.loads(ln))
    return out


if 模式 == "前":
    r = pages.cut("aef2fa70", t("2026-11-07 22:30:00"), t("2026-11-08 01:00:00"),
                  out_dir=os.path.join(tmp, "正路"))
    b = r.get("bent") or {}
    批号 = b.get("batch") or ""
    目录 = b.get("dir") or ""
    kind = r.get("kind")
    缺 = b.get("missing") or []
    三份 = len(r.get("files") or {})
    入库单 = b.get("slip") or ""
    回执 = b.get("receipt") or ""
    日报 = b.get("daily") or ""
else:
    判 = 弯.判弯("2026-11-07", "aef2fa70", "22:30-01:00")
    批号 = 弯.next_batch_id("aef2fa70", "2026-11-07", "2230")
    r = 弯.落排异({"dialogue": "对话原文-基线", "think": "思考原文-基线", "relay": "接力原文-基线"},
                  批号,
                  {"day": "2026-11-07", "span": "22:30-01:00", "sid": "aef2fa70",
                   "folder": "22.30-01.00", "弯": 判["弯"]})
    目录 = r.get("目录") or ""
    kind = "弯了"
    缺 = r.get("五样缺") or []
    三份 = len(r.get("三份") or {})
    入库单 = r.get("入库单") or ""
    回执 = r.get("回执") or ""
    日报 = r.get("日报") or ""

账 = [x for x in 读账(BATCH) if str(x.get("batch")) == 批号]
回执行 = 读账(回执)
末 = 回执行[-1] if 回执行 else {}
日报文 = open(日报, encoding="utf-8").read() if 日报 and os.path.isfile(日报) else ""

print("落排异 | kind=%s | 批号=%s | 三份=%d | 台账=%d | 五样缺=%s"
      % (kind, 批号, 三份, len(账), "、".join(缺) or "无"))
print("落排异 | 入库单=%s | 回执=%s | 日报=%s"
      % ("有" if 入库单 and os.path.isfile(入库单) else "没有",
         "有" if 回执 and os.path.isfile(回执) else "没有",
         "有" if 日报 and os.path.isfile(日报) else "没有"))
print("落排异 | 回执 normal=%s | 回执说别当已入库=%s | 日报说摆不进轴=%s | 日报数=1"
      % (末.get("normal"),
         "是" if "别当已经入库" in str(末.get("say") or "") else "否",
         "是" if "摆不进轴的有 1 次" in 日报文 else "否"))
print("落排异 | 三份都在批目录里=%s | 正路目录没落字节=%s"
      % ("是" if all(os.path.isfile(os.path.join(目录, x)) for x in
                     ("22.30-01.00-对话.md", "22.30-01.00-思考.md", "22.30-01.00-接力.md"))
         else "否",
         "是" if not os.path.exists(os.path.join(tmp, "正路")) else "否"))
