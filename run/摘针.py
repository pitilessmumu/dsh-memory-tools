# coding: utf-8
"""摘针（门）：把一根挂错／被推翻的针从柜里摘掉，留证、记账、可回滚。

口径（木木 2026-11-10、2026-11-30 定，2026-12-06 06:0x 要这道门）：
  · 理由只有两档：`推翻` / `挂错`（挂错是统称：认到别的格、段键重切之后旧了、同一段重复挂，都算挂错）。
  · 摘之前先把原针完整留证（账里一份，E 盘备份一份），不许「删了就没了」。
  · 理由写 `推翻` 的，第六架（推翻的东西）里该有成对的针：原规矩那一段 + 推翻它那一段。
    这里只提醒，不替你补——补针是落针的事。

用法：
    摘针.py --天 2026-11-19 --段 15:56-16:51 --格 2.11 \
            --理由 挂错 --说明 "段键旧：轴止改 16:50:57，新键 15:56-16:50" [--支 A] [--真]

默认干跑（只报会摘哪根、不写盘）；加 `--真` 才真摘。
退码：0 摘成／干跑有得摘；3 没找到这根针（没动手）；1 写盘失败；2 参数不对。
"""
import argparse
import datetime
import io
import json
import os
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "v3", "run"))

import 共用  # noqa: E402

账路 = os.path.join(".dsh-switchman", "state", "摘针账.jsonl")


def main(argv):
    ap = argparse.ArgumentParser(description="摘一根挂错／被推翻的针（默认干跑）")
    ap.add_argument("--天", required=True)
    ap.add_argument("--段", required=True)
    ap.add_argument("--格", required=True)
    ap.add_argument("--理由", required=True, choices=["推翻", "挂错"])
    ap.add_argument("--说明", required=True)
    ap.add_argument("--支", default="")
    ap.add_argument("--真", action="store_true", dest="真")
    a = ap.parse_args(argv)

    if a.理由 == "推翻":
        print("提醒：理由写「推翻」的，第六架里该有成对的针（原规矩那段＋推翻它那段）；"
              "这边只摘不补，补针走落针。")

    柜 = 共用.抽屉.读()
    命中 = []
    for 针 in 柜.get("针") or []:
        if str(针.get("天")) != a.天 or str(针.get("段")) != a.段:
            continue
        if a.支 and str(针.get("支") or "") != a.支:
            continue
        格们 = ["%s.%s" % (g[0], g[1]) if isinstance(g, (list, tuple)) else str(g)
                for g in (针.get("格") or [])]
        if a.格 not in 格们:
            continue
        命中.append(针)

    if not 命中:
        print("没找到：%s %s 里没有挂 %s 的针（一个字没动）" % (a.天, a.段, a.格))
        return 3
    if len(命中) > 1:
        print("命中 %d 根，不猜是哪一根；请加 --支 指定。候选：%s"
              % (len(命中), "、".join(str(x.get("支") or "?") for x in 命中)))
        return 3

    针 = 命中[0]
    print("会摘：%s %s 支%s 的 %s（锚第 %s 轮，落于 %s）"
          % (针.get("天"), 针.get("段"), 针.get("支") or "?", a.格,
             针.get("轮"), 针.get("落于")))
    print("理由：%s｜说明：%s" % (a.理由, a.说明))
    if not a.真:
        print("干跑：没写盘。要真摘，加 --真。")
        return 0

    何时 = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    账行 = {"何时": 何时, "天": a.天, "段": a.段, "格": a.格, "理由": a.理由,
            "说明": a.说明, "原针": 针}

    try:
        柜路 = 共用.抽屉.柜路径()
        bakdir = r"E:\1home\backups"
        os.makedirs(bakdir, exist_ok=True)
        # 2026-12-07 复审：备份名只到秒，一秒内摘两根就互相覆盖，证据只剩一份。
        # 加上微秒，还不够就加序号，保证一次摘针一份备份。
        _现在 = datetime.datetime.now()
        戳 = _现在.strftime("%Y%m%d-%H%M%S-%f")
        bak = os.path.join(bakdir, "摘针-%s-柜.json" % 戳)
        _序 = 2
        while os.path.exists(bak):
            bak = os.path.join(bakdir, "摘针-%s-%d-柜.json" % (戳, _序))
            _序 += 1
        shutil.copy2(柜路, bak)
        print("柜已备份：%s" % bak)
    except Exception as e:  # noqa: BLE001 —— 备份不成就别动柜
        print("备份没成（%s），一个字没动" % e)
        return 1

    try:
        柜["针"] = [x for x in (柜.get("针") or []) if x is not 针]
        共用.抽屉.存(柜)
    except Exception as e:  # noqa: BLE001
        print("写柜失败（%s）——备份在 %s，照它恢复" % (e, bak))
        return 1

    # 2026-12-07 复审：柜先提交、记账后写，记账一失败这根针就「摘了没账」，谁也查不回来。
    # 所以账写不进去就把柜从刚才那份备份还原回去，两样要么都在、要么都不在。
    try:
        os.makedirs(os.path.dirname(账路), exist_ok=True)
        with io.open(账路, "a", encoding="utf-8") as f:
            f.write(json.dumps(账行, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001
        try:
            shutil.copy2(bak, 共用.抽屉.柜路径())
            print("记账失败（%s）——柜已按备份还原，这根针还在原处" % e)
        except Exception as e2:  # noqa: BLE001
            print("记账失败（%s），还原柜也失败（%s）——照 %s 手工恢复" % (e, e2, bak))
        return 1
    print("摘了；记账在 %s" % 账路)
    print("柜里现在 %d 根针。" % len(柜.get("针") or []))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
