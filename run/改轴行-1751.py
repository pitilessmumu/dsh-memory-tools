import io, json

# ① 整行重写：这一段真起点是 10:45:09（不是 10:40:42）
p = r".dsh-switchman\axis-work\segments\2026-11-30.md"
行们 = io.open(p, encoding="utf-8").read().splitlines()
新 = ("- D 10:45:09-17:51:00 [3954db17] 做了什么：把任务清单从第 7 条推到第 61 条——"
     "抽屉直写那笔（整平回滚补 mtime 与重铺、落针四处 except 补抽屉错、柜树对账换邮箱树、"
     "记忆\\抽屉.md 补 208 行）、模块互调（投递走注册口）、宽口收（写轴 clean 改私有、"
     "抽屉两个壳摘掉）、五轮窗 ±2、日审重建 769 秒、跨天缺轮查清、注入改指路、摘要标记与证据分级、"
     "事表裁 082→078、挂错改统称、出口并列；后半天按木木口述把检索这一路整成八条规矩落进流程册，"
     "出口加说话人和时间，自述句按人分门槛补 5632 条，写了给外审的改动清单"
     "｜聊了什么：前半段从「段表和页是什么关系」讲到那道缝、再讲到检索的到底是谁的话、时间感怎么定义"
     "（他纠正我三回：抢跑改自述句表、问句堆单列、拿分数冒充判断）；中间一大段是帮他查 Minecraft 卡"
     "（内存泄漏、HMCL 自动分配给了 16G、整合包最新 1.2.4）"
     "｜停在哪：清单剩 6 条（12 散件、50 等重启、59 方案已定、60②③）；考卷判分失效（第 66 条）"
     "得先修才好调权重；改动清单已写好，等他说改完再送龙娘")
找 = [i for i, l in enumerate(行们) if l.startswith("- D ")]
if not 找:
    raise SystemExit("没找到 D 行，停手")
行们[找[0]] = 新
io.open(p, "w", encoding="utf-8", newline="\n").write("\n".join(行们) + "\n")
print("D 行已整行重写（起点 10:45:09），共 %d 字" % len(新))

# ② 针单追加一行
单 = r".dsh-switchman\sandbox-v3\state\针单.jsonl"
条 = {"天": "2026-11-30", "段": "10:45", "格们": ["2.21"], "名": "", "说法": "",
      "轮": None, "写于": "2026-11-30 17:51:00"}
旧 = io.open(单, encoding="utf-8").read() if io.path.isfile(单) else ""
末 = "" if not 旧 or 旧.endswith("\n") else "\n"
io.open(单, "w", encoding="utf-8", newline="\n").write(旧 + 末 + json.dumps(条, ensure_ascii=False) + "\n")
print("针单追加：", json.dumps(条, ensure_ascii=False))
