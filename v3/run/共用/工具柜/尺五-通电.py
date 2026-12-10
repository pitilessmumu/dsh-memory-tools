# -*- coding: utf-8 -*-
"""尺五：通电验收（内容验收的调度层）。2026-11-14 22:3x 木木定的第五层。

前四把（归并版四把.py）量的是形状：名字只写一处、册只 return、路径只认登记表、一个口进。
四把退 0 只说明这堆代码装得像那么回事，一句都没说明它算出来的东西对不对。
尺五量的是另一件：真跑起来，结果对不对。

它不新写任何检查（木木 22:29：「检测和检测，不是让你重复」）。每条落地的判据自己就写着
跑哪件验件（{"类型":"命令"} 那个字段），尺五只做三件事：
  读条目表 → 挨条真跑 → 汇总成一张带日期的页。

三类结论，不许混着报：
  过     判据是命令，真跑了，退码等于期望码
  不过   退码不等期望码 / 跑崩 / 超时
  无验件 判据是「文件在」或「文本命中」——只能证明文件在、字在，证明不了结果对。
         单列，既不算过也不算不过。2026-11-14 的账：46 条落地里 39 条命令、
         6 条文本命中、1 条文件在，所以无验件是 7 条，不是 8 条。

重件不默认跑（木木 22:37：「不是每次强制重建，花个 4 分钟，这太扯淡了」）：
86 号那件真的要重建索引，实测两分钟上下。它挂在「重件」名单里，默认跳过并写明，
要跑加 --重建。名单是显式写死的，不按文件名猜——添新的重件就往里加一行。

前四把红 → 尺五不跑，直接写明「没验内容」，退 1（木木 22:27：上一层的灯不亮不许往下摸）。

退码：0 = 没有不过（无验件和跳过都在结论里写明）/ 1 = 有不过，或前四把红 /
      2 = 用法错 / 3 = 一件都没跑到（条目表读不动、或全被跳过）

只读，不改任何东西；唯一写盘是结果账（state\\尺五\\）和 --页 时那张页。
"""
import io
import json
import os
import subprocess
import sys
import time
from datetime import datetime

本文件 = os.path.abspath(__file__)
验收目录 = os.path.dirname(本文件)      # 2026-11-15 起是 共用\工具柜（工具箱位），不再是「验收」那间
# 工具柜→共用→run→v3→.dsh-switchman→工作区根：五层。
根 = os.path.abspath(os.path.join(验收目录, "..", "..", "..", "..", ".."))

条目文件 = os.path.join(根, ".dsh-switchman", "state", "点头页.json")
结果目录 = os.path.join(根, ".dsh-switchman", "state", "尺五")
四把 = os.path.join(验收目录, "归并版四把.py")

# 2026-11-14 22:37 木木定：不许每次跑都重建。这是显式名单，不猜。
重件 = {
    86: "真重建索引（实测两分钟上下）",
}


def 今():
    return datetime.now()


def 读条目():
    with io.open(条目文件, "r", encoding="utf-8") as f:
        return json.load(f)["条目"]


def 摘原话(跑, 码, 期望):
    """从这一趟的输出里挑一句能当我汇报的原话：优先 ✗ 那行，其次末行，最后 stderr。"""
    出 = (跑.stdout or "").strip()
    错 = (跑.stderr or "").strip()
    行们 = [x.rstrip() for x in 出.splitlines() if x.strip()]
    if 码 != 期望:
        for x in reversed(行们):
            if "✗" in x:
                return x.strip()[:200]
        if 行们:
            return 行们[-1].strip()[:200]
        if 错:
            return 错.splitlines()[-1].strip()[:200]
        return "（一个字都没印）"
    return 行们[-1].strip()[:200] if 行们 else ""


def 跑一条(条, 允许重建):
    号 = 条.get("号")
    标题 = 条.get("标题", "")
    判据 = 条.get("落地判据")

    if not 判据:
        return {"号": 号, "标题": 标题, "结论": "无判据", "说明": "没有落地判据（待你点头的那批）"}

    类型 = 判据.get("类型")
    if 类型 != "命令":
        return {"号": 号, "标题": 标题, "结论": "无验件",
                "判据": 判据,
                "说明": "判据是「%s」，只能证明文件在/字在，证明不了结果对" % 类型}

    if 号 in 重件 and not 允许重建:
        return {"号": 号, "标题": 标题, "结论": "跳过",
                "判据": 判据,
                "说明": "重件：%s；要跑加 --重建" % 重件[号]}

    期望 = 判据.get("期望码", 0)
    超时 = 判据.get("超时", 60)
    try:
        超时 = int(超时)
    except (TypeError, ValueError):
        超时 = 60
    命令 = str(判据.get("命令", "")).replace("{py}", '"' + sys.executable + '"')

    起 = time.time()
    try:
        跑 = subprocess.run(命令, shell=True, cwd=根, timeout=超时,
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    except subprocess.TimeoutExpired:
        return {"号": 号, "标题": 标题, "结论": "不过", "用时": round(time.time() - 起, 1),
                "判据": 判据,
                "说明": "超时：%d 秒没退（判据的「超时」字段）" % 超时, "原话": ""}
    except Exception as e:
        return {"号": 号, "标题": 标题, "结论": "不过", "用时": round(time.time() - 起, 1),
                "判据": 判据,
                "说明": "跑不起来：" + str(e)[:160], "原话": ""}

    用时 = round(time.time() - 起, 1)
    if 跑.returncode == 期望:
        return {"号": 号, "标题": 标题, "结论": "过", "用时": 用时,
                "判据": 判据,
                "说明": "退 %d（期望 %d）" % (跑.returncode, 期望),
                "原话": 摘原话(跑, 跑.returncode, 期望)}
    return {"号": 号, "标题": 标题, "结论": "不过", "用时": 用时,
            "判据": 判据,
            "说明": "退 %d（期望 %d）" % (跑.returncode, 期望),
            "原话": 摘原话(跑, 跑.returncode, 期望)}


def 跑四把():
    起 = time.time()
    try:
        跑 = subprocess.run([sys.executable, 四把], cwd=根, timeout=900,
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    except subprocess.TimeoutExpired:
        return 1, "四把超时（900 秒没退）", round(time.time() - 起, 1)
    except Exception as e:
        return 1, "四把跑不起来：" + str(e)[:160], round(time.time() - 起, 1)
    尾 = [x for x in (跑.stdout or "").strip().splitlines() if x.strip()]
    return 跑.returncode, (尾[0] if 尾 else "（四把一个字都没印）"), round(time.time() - 起, 1)


def 上一份():
    """上一次的结果账（不含本次），给「修完再过」当对照。"""
    if not os.path.isdir(结果目录):
        return None
    fs = sorted(f for f in os.listdir(结果目录) if f.startswith("结果-") and f.endswith(".json"))
    if not fs:
        return None
    try:
        with io.open(os.path.join(结果目录, fs[-1]), "r", encoding="utf-8") as f:
            return fs[-1], json.load(f)
    except Exception:
        return None


def 比上次(次们, 上):
    if not 上:
        return []
    上不过 = {x["号"] for x in 上.get("结果", []) if x["结论"] == "不过"}
    这次不过 = {x["号"] for x in 次们 if x["结论"] == "不过"}
    这次过 = {x["号"] for x in 次们 if x["结论"] == "过"}
    修了 = sorted(上不过 & 这次过)
    还在 = sorted(上不过 & 这次不过)
    新冒 = sorted(这次不过 - 上不过)
    行 = []
    if 修了:
        行.append("上次不过、这回过了 %d 条：%s" % (len(修了), "、".join(str(x) for x in 修了)))
    if 还在:
        行.append("上次不过、这回还不过 %d 条：%s" % (len(还在), "、".join(str(x) for x in 还在)))
    if 新冒:
        行.append("这回新冒出来 %d 条：%s" % (len(新冒), "、".join(str(x) for x in 新冒)))
    if not 行:
        行.append("跟上一份比没有变化")
    return 行


def 存账(次们, 四把码, 四把话):
    时 = 今()
    os.makedirs(结果目录, exist_ok=True)
    # 2026-12-03 全审第 62 步：同一秒的两次结果以前同名互盖（后一份盖前一份）。
    # 现在同秒再跑就往后挂递增号，两份都留在盘上；排序上 _02 排在原份之后、下一秒之前，
    # 上一份() 仍然拿得到最后跑的那份。
    基 = "结果-%s" % 时.strftime("%Y%m%d-%H%M%S")
    名 = 基 + ".json"
    号 = 2
    账 = {"时间": 时.strftime("%Y-%m-%d %H:%M:%S"), "四把退码": 四把码,
          "四把结论": 四把话, "结果": 次们}
    # 用独占创建（"x"）占住名字：同秒两趟就算几乎同时到，也只有一趟拿到原份，
    # 另一趟拿到 FileExistsError 后换 _02，不会两边都以为自己是原份再互相盖。
    while True:
        try:
            f = io.open(os.path.join(结果目录, 名), "x", encoding="utf-8", newline="\n")
            break
        except FileExistsError:
            名 = "%s_%02d.json" % (基, 号)
            号 += 1
    try:
        json.dump(账, f, ensure_ascii=False, indent=1)
    finally:
        f.close()
    return 名


# ── 出页 ──────────────────────────────────────────────────────────────
# 样式抄自 run-已下架-20261114\点头页.py 的 CSS（同一套视觉）。没抽公共件的原因：
# 点头页.py 在下架区，抽出来要动它；等它搬进 V3 时再抽。
样式 = """
  body { background:#fbfaf7; color:#24211d; font-family:"Microsoft YaHei","PingFang SC","Segoe UI",sans-serif;
         font-size:20px; line-height:1.95; max-width:900px; margin:0 auto; padding:44px 40px 90px; }
  h1 { font-size:30px; font-weight:600; margin:0 0 8px; }
  .sub { font-size:16px; color:#7a736a; margin-bottom:22px; line-height:1.9; }
  .bar { position:sticky; top:0; background:#fbfaf7; border-bottom:1px solid #e3ded5; padding:10px 0;
         font-size:17px; color:#6d665d; z-index:9; }
  .bar b { color:#24211d; }
  .item { margin:0 0 22px; padding-bottom:16px; border-bottom:1px dashed #e8e3da; }
  .num { font-weight:600; }
  .bad { color:#a33; font-weight:600; font-size:16px; }
  .good { color:#2f6b2f; font-weight:600; font-size:16px; }
  .none { color:#8a5a2a; font-size:16px; }
  .skip { color:#9a9182; font-size:16px; }
  .say { font-size:16px; color:#6d665d; line-height:1.85; margin-top:4px; }
  .say code { background:#f1ede4; padding:1px 5px; border-radius:3px; }
  .foot { margin-top:36px; font-size:16px; color:#6d665d; line-height:1.95;
          border-top:1px solid #e3ded5; padding-top:20px; }
"""


def 转义(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def 出页(次们, 四把码, 四把话, 比行, 时):
    不过 = [x for x in 次们 if x["结论"] in ("不过", "没跑到")]
    无验 = [x for x in 次们 if x["结论"] == "无验件"]
    过 = [x for x in 次们 if x["结论"] == "过"]
    跳过 = [x for x in 次们 if x["结论"] == "跳过"]

    行 = ["<!DOCTYPE html>", '<html lang="zh-CN">', "<head>", '<meta charset="utf-8">',
          '<meta name="viewport" content="width=device-width, initial-scale=1">',
          "<title>二夏 · 尺五通电验收</title>", "<style>" + 样式.strip("\n") + "</style>",
          "</head>", "<body>", "<h1>尺五 · 通电验收</h1>"]
    行.append('<div class="sub">' + 时.strftime("%Y-%m-%d %H:%M") + " 跑的一趟<br>"
             "前四把（形状）：" + 转义(四把话) + " · 退 " + str(四把码) + "<br>"
             "这一页只放内容验收的结果。过了的不铺开，重点在下面两块：不过的、无验件的。</div>")
    行.append('<div class="bar">跑 <b>' + str(len(次们)) + "</b> 条　·　过 <b>" + str(len(过))
             + "</b>　·　不过 <b>" + str(len(不过)) + "</b>　·　无验件 <b>" + str(len(无验))
             + "</b>　·　跳过 <b>" + str(len(跳过)) + "</b></div>")

    if 比行:
        行.append('<div class="bar" style="position:static;border:0;padding-top:6px">'
                 + "；".join(转义(x) for x in 比行) + "</div>")

    if not 不过:
        行.append('<div class="item"><div class="good">这一趟没有不过的。</div>'
                 "<div class=\"say\">别急着高兴——先看下面「无验件」那一块，"
                 "那里每一条都还没被验过内容。</div></div>")

    for x in 不过:
        行.append('<section class="item">')
        行.append('<div><span class="num">' + 转义(x["号"]) + "</span>　" + 转义(x["标题"])
                 + '<span class="bad">　' + 转义(x["结论"]) + "</span></div>")
        行.append('<div class="say">' + 转义(x.get("说明", ""))
                 + ("　·　用了 " + str(x.get("用时")) + " 秒" if x.get("用时") else "") + "</div>")
        if x.get("原话"):
            行.append('<div class="say">验件的原话：<code>' + 转义(x["原话"]) + "</code></div>")
        行.append("</section>")

    if 无验:
        行.append('<div class="item"><div class="none">无验件 ' + str(len(无验))
                 + " 条——这几条从来没被验过内容，不算过。</div>"
                 '<div class="say">判据只写了「文件在」或「文本命中」，它证明得了文件在、字在，'
                 "证明不了结果对。要么给它们补一件验件，要么就承认这几条没验。</div></div>")
        for x in 无验:
            行.append('<section class="item"><div><span class="num">' + 转义(x["号"]) + "</span>　"
                     + 转义(x["标题"]) + '<span class="none">　无验件</span></div>'
                     '<div class="say">' + 转义(x.get("说明", "")) + "</div></section>")

    if 跳过:
        行.append('<div class="item"><div class="skip">跳过 ' + str(len(跳过))
                 + ' 条（重件，默认不跑；要跑加 <code>--重建</code>）</div>')
        for x in 跳过:
            行.append('<div class="say"><span class="num">' + 转义(x["号"]) + "</span>　"
                     + 转义(x["标题"]) + "　·　" + 转义(x.get("说明", "")) + "</div>")
        行.append("</div>")

    行.append('<div class="foot">这张页由 <code>.dsh-switchman\\run-已下架-20261114\\验收\\尺五-通电.py'
             " --页</code> 出。结果账在 <code>.dsh-switchman\\state\\尺五\\</code>，"
             "每跑一趟存一份，下一趟拿它当对照。<br>"
             "看过之后不用在页上点任何东西：哪几条要修、哪几条先不动，你说号，我一条一条跟你过。</div>")
    行.append("</body>")
    行.append("</html>")
    return "\n".join(行) + "\n"


def 自检():
    """只测尺五这一块：判据怎么算过、怎么算不过、无验件、重件、页面出得来。

    为什么要有它（木木 22:34：「你得先证明它会红」）：第一趟跑完 38 条全过，
    全过既可能是东西真好，也可能是尺子根本不会红。这条自检就是拿假条子喂它，
    红的那几条必须真红，绿的那几条必须真绿——测不出毛病的检测等于没有。
    """
    错 = []

    def 记(名, 条, 望, 允许重建=False):
        r = 跑一条(条, 允许重建)
        if r["结论"] != 望:
            错.append("%s：期望「%s」，实际「%s」（%s）" % (名, 望, r["结论"], r.get("说明", "")))
        return r

    红 = {"类型": "命令", "命令": '{py} -c "import sys;sys.exit(1)"', "期望码": 0}
    绿 = {"类型": "命令", "命令": '{py} -c "import sys;sys.exit(0)"', "期望码": 0}
    反 = {"类型": "命令", "命令": '{py} -c "import sys;sys.exit(1)"', "期望码": 1}
    慢 = {"类型": "命令", "命令": '{py} -c "import time;time.sleep(5)"', "期望码": 0, "超时": 1}

    记("命令退 0 期望 0", {"号": 9001, "标题": "红测", "落地判据": 绿}, "过")
    记("命令退 1 期望 0（该红）", {"号": 9002, "标题": "红测", "落地判据": 红}, "不过")
    记("命令退 1 期望 1", {"号": 9003, "标题": "红测", "落地判据": 反}, "过")
    记("超时要算不过", {"号": 9004, "标题": "红测", "落地判据": 慢}, "不过")
    记("文本命中 = 无验件", {"号": 9005, "标题": "红测",
                             "落地判据": {"类型": "文本命中", "路径": "AGENTS.md", "文本": "二夏"}}, "无验件")
    记("文件在 = 无验件", {"号": 9006, "标题": "红测",
                           "落地判据": {"类型": "文件在", "路径": "AGENTS.md"}}, "无验件")
    记("重件默认跳过", {"号": 86, "标题": "红测", "落地判据": 绿}, "跳过")
    记("重件 --重建 才跑", {"号": 86, "标题": "红测", "落地判据": 绿}, "过", 允许重建=True)
    记("没判据", {"号": 9007, "标题": "红测"}, "无判据")

    页 = 出页([{"号": 9002, "标题": "假装不过的一条", "结论": "不过",
                "说明": "退 1（期望 0）", "原话": "✗ 这里是原话"},
              {"号": 9005, "标题": "假装无验件的一条", "结论": "无验件", "说明": "判据是「文本命中」"}],
             0, "归并版四把（真判）——过", ["跟上一份比没有变化"], 今())
    for 要 in ("假装不过的一条", "✗ 这里是原话", "无验件", "</html>"):
        if 要 not in 页:
            错.append("出页里缺「%s」" % 要)

    if 错:
        print("尺五自检不通过：")
        for e in 错:
            print("  - " + e)
        return 1
    print("尺五自检通过：红的路 3 条、绿的 2 条、无验件 2 条、重件 2 条、出页 1 趟")
    return 0


def main():
    参数 = sys.argv[1:]
    if "--自检" in 参数:
        return 自检()
    允许重建 = "--重建" in 参数
    要页 = "--页" in 参数
    只跑 = None
    # 2026-11-24 修参数检查：`--只 51,28` 是文档写法，可下面那圈只放过纯数字，
    # 逗号串被当成「不认识的参数」直接退 2——按文档用就进不去。这里把 --只 后面那格单独放过。
    # 2026-12-03 全审第 62 步：`--只` 后面没给值（或给的是下一个选项／空号）以前会被当成
    # 「没写 --只」悄悄放开到全部——跑错范围还退 0。缺值就是用法错，明确退 2，绝不默认全跑。
    只值位 = set()
    用法 = "用法：尺五-通电.py [--重建] [--页] [--只 51,28]"
    for i, a in enumerate(参数):
        if a != "--只":
            continue
        if i + 1 >= len(参数) or 参数[i + 1].startswith("-"):
            print("缺值：--只 后面要给条目号（例如 --只 51,28）——缺值不等于全跑，不跑。")
            print(用法)
            return 2
        只值位.add(i + 1)
        只跑 = {int(x) for x in 参数[i + 1].replace("，", ",").split(",") if x.strip().isdigit()}
        if not 只跑:
            print("缺值：--只 后面没给出有效的条目号（给的是「%s」）——不跑。" % 参数[i + 1])
            print(用法)
            return 2
    for i, a in enumerate(参数):
        if i in 只值位 or a in ("--重建", "--页", "--只") or a.isdigit():
            continue
        print("不认识的参数：" + a)
        print(用法)
        return 2

    时 = 今()
    try:
        条目表 = 读条目()
    except Exception as e:
        print("条目表读不动（%s）：%s" % (条目文件, e))
        return 3

    四把码, 四把话, 四把秒 = 跑四把()
    print("前四把（形状）：退 %d · %s · %s 秒" % (四把码, 四把话, 四把秒))
    if 四把码 != 0:
        print("前四把没过，尺五不跑——没验内容。先把形状那四层弄干净，再往下摸。")
        return 1

    待跑 = [x for x in 条目表 if x.get("落地判据")]
    # 2026-11-16 02:52：标了「过期」的条目不跑——前提没了，判据留着只作留痕。
    # 它们原来照样跑，18/48/49/50/70/71/74/78 八条红全是这类噪声，把真红挤到看不清。
    已过期 = [x for x in 待跑 if str(x.get("过期") or "").strip()]
    待跑 = [x for x in 待跑 if not str(x.get("过期") or "").strip()]
    if 已过期:
        print("过期不跑：%d 条（%s）" % (len(已过期), "、".join(str(x.get("号")) for x in 已过期)))
    if 只跑 is not None:
        待跑 = [x for x in 待跑 if x.get("号") in 只跑]
        if not 待跑:
            print("点名要跑的条目一个都不在待跑里（%s）——不跑，也不当全跑。"
                  % "、".join(str(x) for x in sorted(只跑)))
            return 3
    if not 待跑:
        print("没有可跑的条目。")
        return 3

    次们 = []
    总起 = time.time()
    for 条 in 待跑:
        if time.time() - 总起 > 1800:
            次们.append({"号": 条.get("号"), "标题": 条.get("标题", ""), "结论": "没跑到",
                         "说明": "整趟超了 1800 秒，这条没轮到（不是不过，是没跑）", "原话": ""})
            continue
        次们.append(跑一条(条, 允许重建))
        print("  %-3s %-4s %s" % (次们[-1]["号"], 次们[-1]["结论"], 次们[-1]["标题"][:34]))

    过 = [x for x in 次们 if x["结论"] == "过"]
    不过 = [x for x in 次们 if x["结论"] == "不过"]
    没到 = [x for x in 次们 if x["结论"] == "没跑到"]
    无验 = [x for x in 次们 if x["结论"] == "无验件"]
    跳过 = [x for x in 次们 if x["结论"] == "跳过"]
    # 2026-12-03 全审第 62 步：一件都没真跑、全被跳过时退 0 等于报「成功」——这里单列出来，
    # 结论里写明、退 3（跟「一件都没跑到」同一档），跳过不能冒充跑过。
    全是跳过 = bool(次们) and len(跳过) == len(次们)

    上 = 上一份()
    比行 = 比上次(次们, 上[1] if 上 else None)
    账名 = 存账(次们, 四把码, 四把话)

    print("")
    print("尺五（通电验收）—— %s" % 时.strftime("%Y-%m-%d %H:%M"))
    print("  跑了 %d 条：过 %d · 不过 %d · 无验件 %d · 跳过重件 %d · 没跑到 %d"
          % (len(次们), len(过), len(不过), len(无验), len(跳过), len(没到)))
    if 不过:
        print("  不过：")
        for x in 不过:
            print("    %-3s %s ｜ %s ｜ %s" % (x["号"], x["标题"][:22], x.get("说明", ""),
                                              x.get("原话", "")[:120]))
    if 无验:
        print("  无验件（只能证明文件在/字在，证明不了结果对）：%s"
              % "、".join(str(x["号"]) for x in 无验))
    if 跳过:
        print("  跳过（重件，--重建 才跑）：%s"
              % "、".join("%s（%s）" % (x["号"], x.get("说明", "")) for x in 跳过))
    if 全是跳过:
        print("  这一趟实际验了 0 条：%d 条全是跳过的重件（--重建 才跑）——不能当成功。" % len(跳过))
    print("  对上一份（%s）：" % (上[0] if 上 else "没有上一份"))
    for x in 比行:
        print("    " + x)
    print("  结果账：%s" % os.path.relpath(os.path.join(结果目录, 账名), 根))

    if 要页:
        日 = 时.strftime("%Y-%m-%d")
        夹 = os.path.join(根, "inbox", "二夏文档", 日)
        os.makedirs(夹, exist_ok=True)
        页名 = "二夏-尺五通电验收-%s-%s.html" % (日, 时.strftime("%H%M"))
        页路 = os.path.join(夹, 页名)
        with io.open(页路, "w", encoding="utf-8", newline="\n") as f:
            f.write(出页(次们, 四把码, 四把话, 比行, 时))
        print("  页：%s" % os.path.relpath(页路, 根))

    if 全是跳过:
        return 3
    return 1 if (不过 or 没到) else 0


if __name__ == "__main__":
    sys.exit(main())
