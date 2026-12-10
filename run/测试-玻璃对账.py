# -*- coding: utf-8 -*-
"""玻璃对账「黄★／红」两档的临时轴根测试：不碰真轴、真玻璃、真黄星。

木木 2026-11-24 定的口径：
  黄（★）= 差天进了 `axis\\玻璃-黄星.jsonl` 的那些天——历史不可考，只标黄、不硬补；
  红     = 其余差天——账对不上，要补玻璃。
  退出码：只黄不红 → 3；有红 → 1；全绿 → 0。
  暗差（2026-11-24 加）：回档差异里「不一样」且两侧行头都像轴正文的条数；
  只显示、只进 JSON，不改判定和退出码；暗差 0 时输出里不出现「暗差」字样。

跑法（工作区根目录）：
  python .dsh-switchman\\run\\测试-玻璃对账.py
退 0 = 全过，退 1 = 有不过。临时轴根自己清。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

WS = Path(__file__).resolve().parents[2]
对账 = WS / ".dsh-switchman" / "run" / "玻璃对账.py"

行甲 = "- A 05:45:07-06:10:29 [aef2fa70] 做了什么：%s"
差行 = "- D 09:00:00-09:30:00 [aef2fa70] 做了什么：盘上多出来的一行"
黄星条 = {"天": "2026-11-18", "范围": "整天", "原因": "夹具：历史不可考",
          "星": "★★★★★", "谁": "二夏", "记于": "2026-11-24 18:00:00"}


def 建根(天们, 黄星条们=None):
    """天们 = [(天, 底行们, 正本行们)]；返回临时轴根（含玻璃、底稿目录）。"""
    根 = Path(tempfile.mkdtemp(prefix="二夏-对账-试-"))
    (根 / "正本" / "轴").mkdir(parents=True)
    (根 / "版本").mkdir()
    (根 / "底稿").mkdir()
    for 天, 底行们, 正本行们 in 天们:
        (根 / "版本" / ("20261101-000000-aaaa-" + 天 + ".md")).write_text(
            "\n".join(["# 轴 · " + 天, ""] + 底行们 + [""]), encoding="utf-8", newline="")
        (根 / "正本" / "轴" / (天 + ".md")).write_text(
            "\n".join(["# 轴 · " + 天, ""] + 正本行们 + [""]), encoding="utf-8", newline="")
    (根 / "玻璃.jsonl").write_text(
        json.dumps({"天": "2026-12-01", "段": "00:00-00:10", "类型": "改",
                    "原行": "", "新行": "", "记于": "2026-12-01 00:00:00"},
                   ensure_ascii=False) + "\n",
        encoding="utf-8", newline="")
    if 黄星条们 is not None:
        (根 / "黄星.jsonl").write_text(
            "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in 黄星条们),
            encoding="utf-8", newline="")
    return 根


def 跑(根, 参数):
    环境 = dict(os.environ)
    环境["ERXIA_轴根"] = str(根)
    环境["ERXIA_黄星"] = str(根 / "黄星.jsonl")
    环境["ERXIA_对账底稿"] = str(根 / "底稿")
    环境["ERXIA_演练档"] = str(根 / "演练档")
    环境["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, "-X", "utf8", str(对账)] + 参数,
                       capture_output=True, text=True, encoding="utf-8",
                       env=环境, timeout=180)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def 取json(出):
    for 行 in reversed(出.strip().splitlines()):
        行 = 行.strip()
        if 行.startswith("{"):
            try:
                return json.loads(行)
            except Exception:
                continue
    return None


def 项(记录):
    return {x["天"]: x for x in (记录 or {}).get("差天们", [])}


def 主():
    结果 = []
    根们 = []

    def 记(名, 过, 细=""):
        结果.append((名, bool(过), 细))

    try:
        # 1. 只黄不红：差天进了黄星 → 出「★黄」、JSON 带标/星、退 3
        根 = 建根([("2026-11-18", [], [行甲 % "新的"])], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        黄项 = 项(记录).get("2026-11-18") or {}
        记("只黄不红 → 退 3、出「★黄」",
          码 == 3 and "2026-11-18" in 出 and "★黄" in 出
          and 记录 is not None and 记录.get("黄天数") == 1 and 记录.get("红天数") == 0,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])
        记("黄项 JSON 带「标=黄」「星=★★★★★」和处数",
          黄项.get("标") == "黄" and 黄项.get("星") == "★★★★★" and 黄项.get("处数") == 1,
          "黄项=" + str(黄项))

        # 2. 黄 + 红：黄天照标黄，红天不算黄 → 退 1，两项标各是各的
        根 = 建根([
            ("2026-11-18", [], [行甲 % "新的"]),
            ("2026-11-19", [], [差行]),
        ], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        项们 = 项(记录)
        记("黄 + 红 → 退 1，黄红各归各的",
          码 == 1 and 记录 is not None and 记录.get("黄天数") == 1 and 记录.get("红天数") == 1
          and 项们.get("2026-11-18", {}).get("标") == "黄"
          and 项们.get("2026-11-19", {}).get("标") == "红"
          and 项们.get("2026-11-19", {}).get("星") == ""
          and "红（账对不上，要补玻璃）：2026-11-19" in 出,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 3. 全绿：底稿跟正本一样 → 退 0
        根 = 建根([("2026-11-20", [行甲 % "一样"], [行甲 % "一样"])], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        记("全绿 → 退 0、过 1 天",
          码 == 0 and 记录 is not None and 记录.get("过") == ["2026-11-20"]
          and 记录.get("黄天数") == 0 and 记录.get("红天数") == 0,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 4. 撤销行：黄星账里追加一行「撤销」，该天回到红
        根 = 建根([
            ("2026-11-18", [], [行甲 % "新的"]),
            ("2026-11-19", [], [差行]),
        ], [黄星条])
        根们.append(根)
        with open(str(根 / "黄星.jsonl"), "a", encoding="utf-8", newline="") as f:
            f.write(json.dumps({"天": "2026-11-18", "撤销": True, "谁": "二夏",
                                "记于": "2026-11-24 18:01:00", "原因": "夹具撤销"},
                               ensure_ascii=False) + "\n")
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        记("撤销行把黄天摘回去 → 退 1、黄 0 红 2",
          码 == 1 and 记录 is not None and 记录.get("黄天数") == 0
          and 记录.get("红天数") == 2 and "★黄" not in 出,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 5. 黄星文件不在：不崩、差天全按红、退 1
        根 = 建根([("2026-11-18", [], [行甲 % "新的"])], [黄星条])
        根们.append(根)
        (根 / "黄星.jsonl").unlink()
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        记("黄星文件不在 → 差天全红、退 1",
          码 == 1 and 记录 is not None and 记录.get("红天数") == 1
          and 记录.get("黄天数") == 0,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 6. 黄星账里有坏行：跳过坏行、黄天照认、不崩
        根 = 建根([
            ("2026-11-18", [], [行甲 % "新的"]),
            ("2026-11-19", [], [差行]),
        ], [黄星条])
        根们.append(根)
        with open(str(根 / "黄星.jsonl"), "a", encoding="utf-8", newline="") as f:
            f.write("这不是 JSON\n")
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        记("黄星账里坏行：跳过、不崩，黄天照认",
          码 == 1 and 记录 is not None and 记录.get("黄天数") == 1
          and 记录.get("红天数") == 1,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 7. 假绿口子：两侧行数一样、一条内容不同 → 暗差 1、仍判「过」、退 0
        根 = 建根([("2026-11-21", [行甲 % "老"], [行甲 % "新"])], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        记("两侧行数一样、一条内容不同 → 暗差 1、仍判过、退 0",
          码 == 0 and 记录 is not None and 记录.get("过") == ["2026-11-21"]
          and 记录.get("暗差合计") == 1
          and 记录.get("暗差按天") == {"2026-11-21": 1}
          and "暗差 1 处" in 出 and "过（轴正文对得上）" in 出,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 8. 「不一样」两侧都不是轴行（标题/说明那种）→ 不算暗差
        根 = 建根([("2026-11-21", ["## 注甲"], ["## 注乙"])], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        记("两侧都非轴行的「不一样」不算暗差",
          码 == 0 and 记录 is not None and 记录.get("过") == ["2026-11-21"]
          and 记录.get("暗差合计") == 0 and 记录.get("暗差按天") == {},
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 9. 暗差 0 时输出里不该出现「暗差」字样（不加那一条尾巴）
        根 = 建根([("2026-11-22", [行甲 % "一样"], [行甲 % "一样"])], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, [])
        记("暗差 0 时输出里没有「暗差」字样",
          码 == 0 and "暗差" not in 出 and "过（轴正文对得上）" in 出,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 10. 轴行暗差与非轴差异混着：只数轴行那条
        根 = 建根([("2026-11-23", [行甲 % "老", "## 注甲"],
                    [行甲 % "新", "## 注乙"])], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        记("轴行暗差与非轴差异混着 → 只数 1 条",
          码 == 0 and 记录 is not None and 记录.get("暗差合计") == 1
          and 记录.get("暗差按天") == {"2026-11-23": 1} and "暗差 1 处" in 出,
          "码=" + str(码) + " 出=" + 出.replace("\n", " / ")[:300])

        # 11. 红天也照数暗差：判定还是红、退出码还是 1（暗差不并进红判）
        根 = 建根([("2026-11-21", [行甲 % "老"], [行甲 % "新", 差行])], [黄星条])
        根们.append(根)
        码, 出 = 跑(根, ["--json"])
        记录 = 取json(出)
        差项 = 项(记录).get("2026-11-21") or {}
        记("红天也数暗差，判定和退出码不变",
          码 == 1 and 差项.get("标") == "红" and 差项.get("处数") == 1
          and 差项.get("暗差") == 1 and 记录.get("暗差合计") == 1
          and "暗差 1 处" in 出,
          "码=" + str(码) + " 差项=" + str(差项) + " 出=" + 出.replace("\n", " / ")[:300])
    finally:
        for 根 in 根们:
            shutil.rmtree(str(根), ignore_errors=True)

    过 = sum(1 for _, p, _ in 结果 if p)
    不过 = len(结果) - 过
    for 号, (名, p, 细) in enumerate(结果, 1):
        行 = str(号) + ". " + ("过" if p else "不过") + " " + 名
        if not p and 细:
            行 += " —— " + 细
        print(行)
    print("玻璃对账测试 共 %d 项：过 %d、不过 %d" % (len(结果), 过, 不过))
    print("合计：过 %d 败 %d" % (过, 不过))
    return 0 if 不过 == 0 else 1


if __name__ == "__main__":
    raise SystemExit(主())
