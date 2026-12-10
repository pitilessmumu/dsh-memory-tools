import sys, io, re, json
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
from 模块 import 写轴

草 = open(r".dsh-switchman\axis-work\segments\2026-11-30.md", encoding="utf-8").read()
行们 = [l for l in 草.splitlines() if l.strip().startswith("- D ")]
if not 行们:
    print("找不到 - D 那行"); sys.exit(2)
行 = 行们[0]
print("草稿行头:", 行[:60])


def 栏(名, 下一个):
    m = re.search(re.escape(名) + r"：(.*?)｜" + re.escape(下一个), 行, re.S)
    return m.group(1).strip() if m else ""


摘 = {"做了什么": 栏("做了什么", "聊了什么"), "聊了什么": 栏("聊了什么", "停在哪")}
m = re.search(r"停在哪：(.*)$", 行)
摘["停在哪"] = m.group(1).strip() if m else ""
print("三栏字数:", {k: len(v) for k, v in 摘.items()})

干跑 = "--落" not in sys.argv
r = 写轴.写一段("2026-11-30", 段号="F", 摘要=摘, 干跑=干跑)
print(json.dumps({k: r.get(k) for k in ("写了", "码", "理由", "提示", "模式", "行", "段号", "起", "止", "会话") if k in r},
                 ensure_ascii=False, indent=1, default=str)[:2500])
