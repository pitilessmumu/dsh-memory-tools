# 2026-12-11 02:25 木木准：给旧那条门二结论留证——标注它是修尾巴之前的旧判、那根是假缺，别让人当写漏去改轴。
# 只加一个键，不动别行、不改档位和数字。改前先备份到 E 盘。
import io
import json
import os
import shutil
import time

根 = r"C:\1user\Documents\deepseek-harness\default-workspace"
账 = os.path.join(根, ".dsh-switchman", "state", "门二.jsonl")

备 = os.path.join(r"E:\1home\backups", "门二-%s.jsonl" % time.strftime("%Y%m%d-%H%M%S"))
shutil.copy2(账, 备)
print("备份：", 备)

行们 = io.open(账, encoding="utf-8").read().splitlines()
证 = ("这是 2026-12-11 02:17:38 的旧判，当时门二拆骨头没摘行尾的程序元字段"
      "（｜改·批号／｜色／｜用量），把自己给自己戴的批号尾巴当成了一根骨头，"
      "所以 N=18 里有一根是假缺（文字是「｜改·A20261211-021553-4154」）。"
      "02:20 修好后同段重判是 N=17 M=13（同一天更晚那条）。此条留作缺陷证据："
      "别拿它当写漏去改轴，也别把这两条当重复账删掉。")
命中 = 0
出新 = []
for 行 in 行们:
    if not 行.strip():
        continue
    try:
        条 = json.loads(行)
    except ValueError:
        raise SystemExit("账里有解析不了的行，停手")
    if 条.get("写于") == "2026-12-11T02:17:38" and 条.get("N") == 18:
        条["留证"] = 证
        行 = json.dumps(条, ensure_ascii=False)
        命中 += 1
    出新.append(行)

if 命中 != 1:
    raise SystemExit("命中 %d 条，停手" % 命中)

io.open(账, "w", encoding="utf-8", newline="\n").write("\n".join(出新) + "\n")
print("标好 %d 条；总行数 %d" % (命中, len(出新)))
