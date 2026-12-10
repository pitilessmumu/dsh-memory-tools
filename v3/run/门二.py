# coding: utf-8
"""门二入口：给一段（天 + 段起毫秒 + 会话）和这一刀的压缩摘要文本，判四档并写一行账。

只记账、不拦流程、不改轴、不动切页。摘要文本由宿主在 compaction/summary 那一刻递进来
（写进一个临时文件，用 --摘要 指过来），本脚本不读会话日志、不按壳翻最新一条。

跑法：
    python .dsh-switchman\\v3\\run\\门二.py --天 2026-12-09 --段起毫秒 1796812138000 \\
        --会话 3954db17 --摘要 <摘要文本文件> [--根 <工作区根>] [--干跑]

退 0 = 判完了（不论哪一档，绿红黄都算跑完）；退 2 = 参数不对或摘要读不到（这一趟算没跑）。
"""
import argparse
import io
import os
import sys

try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except AttributeError:
    # 被 contextlib.redirect_stdout 之类的内存流接住时没有 .buffer：原样用，别把 import 炸了。
    pass
此处 = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, 此处)

from 共用.册 import 内容比对 as 比


def 读轴栏(根, 天, 段起毫秒, 会话):
    """按段起毫秒在这一天的正本轴里找那一行，拆出三栏；找不到回 None。

    2026-12-09 23:43：不再要宿主另写一份 JSON 交接。段起毫秒折成本地时钟点，跟轴行开头
    那个起秒对上、会话对上，就是这一段；栏从那一行原地拆。
    """
    import datetime
    import re
    p = os.path.join(根, ".dsh-switchman", "axis", "正本", "轴", "%s.md" % 天)
    try:
        with open(p, encoding="utf-8-sig") as f:
            行们 = f.read().splitlines()
    except OSError:
        return None
    钟 = datetime.datetime.fromtimestamp(int(段起毫秒) / 1000).strftime("%H:%M:%S")
    壳 = str(会话 or "")[:8].lower()
    # 行的起可能带日期（跨天段：`- D 2026-12-09 21:56:23-2026-12-10 00:15:13`），也可能不带
    # （`- C 18:28:58-21:55:27`）。日期是可选的，认的时候只比钟点（2026-12-10 02:15 落到正本
    # 的那一行就带日期，原来的正则直接认不到）。
    头 = re.compile(r"^- \S*\s*(?:\d{4}-\d{2}-\d{2}\s+)?(\d{2}:\d{2}:\d{2})\s*[-–].*?\[([0-9a-fA-F]{8})\]")
    # 第一栏紧跟在会话方括号后面，前面没有「｜」——所以分隔符要连「]」一起认，否则「做了什么」
    # 整栏被丢掉（2026-12-10 00:24 真摘要干跑逮到的：N 少了一半，只剩「停在哪」四根）。
    # 原话那栏的抬头里有钟点（21:54:38），冒号后面跟着数字的不算栏头，否则栏名会被劈在钟点里。
    栏头 = re.compile(r"(?:[｜|]|\])\s*(做了什么|聊了什么|停在哪|用量|缘由|原话[^｜|]*?)[：:](?!\d)")
    for 行 in 行们:
        # 2026-12-11（龙娘）：占位行按**行头结构**认（`- [ ]` / `- [x]`），
        # 不是「碰巧没三栏」——带栏头的 checkbox 行也不许当正文读。
        if re.match(r"^\s*-\s*\[[ xX]\]", 行):
            continue
        m = 头.match(行)
        if not m or m.group(1) != 钟 or m.group(2).lower() != 壳:
            continue
        段们 = list(栏头.finditer(行))
        if not 段们:
            # 2026-12-10：这是欠账占位行（`- [ ]` / `- [x] … 缺：判断不了`，land 铺完真行后自动结
            # 会把它划成 [x]）。它跟真行同一天、同一起秒、同一壳，以前这里直接 return None，
            # 于是排在真行前面的占位行把这一段的门二整个挡掉（22:19 那一刀就这么没跑）。
            # 占位行不是段行——跳过它，接着找后面那条真有栏的。
            continue
        栏们 = {}
        for i, m2 in enumerate(段们):
            s = m2.end()
            e = 段们[i + 1].start() if i + 1 < len(段们) else len(行)
            名 = "原话" if m2.group(1).startswith("原话") else m2.group(1)
            if 名 in ("用量", "缘由"):
                continue  # 只用来切断上一栏的尾巴，本身不进比对
            栏们[名] = 行[s:e].strip()
        return 栏们 or None
    return None


def 找日志(壳):
    """按壳号找这一趟的会话日志（.dsh\\sessions 下面那一份 zstd）；找不到回 None。"""
    import glob
    八 = str(壳 or "").replace("session-", "")[:8].lower()
    if len(八) < 8:
        return None
    们 = glob.glob(os.path.join(os.path.expanduser("~"), ".dsh", "sessions", "**",
                                "session-%s*" % 八, "session.v4.jsonl.zstd"), recursive=True)
    们 = [p for p in 们 if os.path.isfile(p)]
    return max(们, key=os.path.getmtime) if 们 else None


def 取摘要文(日志, 序号):
    """从会话日志里取出 seq==序号 的那条 compaction/summary 正文；没有回空串。

    zstandard 是这一册唯一的外部依赖，只在真去翻日志时才 import：只给 --摘要 文件时不碰它。
    """
    import json
    try:
        import zstandard as zstd
    except ImportError:
        return ""
    with open(日志, "rb") as f:
        d = zstd.ZstdDecompressor()
        with d.stream_reader(f) as r:
            for 行 in io.TextIOWrapper(r, encoding="utf-8", errors="replace"):
                if '"compaction/summary"' not in 行:
                    continue
                try:
                    e = json.loads(行)
                except ValueError:
                    continue
                if e.get("type") != "compaction/summary" or int(e.get("seq") or -1) != int(序号):
                    continue
                文 = ""
                for b in ((e.get("data") or {}).get("summary") or []):
                    if isinstance(b, dict) and b.get("type") == "text":
                        文 += b.get("text") or ""
                return 文
    return ""


def 读引用序号(根, 天, 段起毫秒, 会话):
    """从宿主压后落的那份轴摘要引用里，取这一段的摘要序号；没有回 None。

    引用只有一处：`.dsh-switchman\\state\\轴摘要引用.json`（宿主 记轴摘要引用 写的），
    本册不再自己存第二份——两份同源文件就是两张会打架的表（2026-12-10 00:40）。
    """
    import json
    p = os.path.join(str(根), ".dsh-switchman", "state", "轴摘要引用.json")
    try:
        with open(p, encoding="utf-8") as f:
            书 = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(书, dict):
        return None
    八 = str(会话 or "")[:8].lower()
    抄 = []
    for k, v in 书.items():
        if k == "历史":
            抄.extend([x for x in (v or []) if isinstance(x, dict)])
        elif isinstance(v, dict) and str(k)[:8].lower() == 八:
            抄.append(v)
    for 条 in 抄:
        毫 = 条.get("段起毫秒")
        # 按秒对，不按毫秒：轴行上的起只到秒，宿主/压迹记的段起毫秒带毫秒尾巴
        # （2026-12-10 00:25 逮到：1796824583675 对 1796824583000 被判「没有引用」）。
        if 毫 is None or int(毫) // 1000 != int(段起毫秒) // 1000:
            continue
        if str(条.get("天") or "") not in (str(天), str(条.get("归属天") or "")):
            continue
        序 = (条.get("摘要") or {}).get("summarySeq")
        if 序:
            return int(序)
    return None


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--天", required=True)
    ap.add_argument("--段起毫秒", required=True, type=int)
    ap.add_argument("--会话", required=True)
    ap.add_argument("--摘要", help="这一刀压缩摘要的文本文件（宿主已把正文落成文件时用这个）")
    ap.add_argument("--序号", type=int, help="回执上的 summarySeq：自己去会话日志里取那一份")
    ap.add_argument("--根", default=os.path.dirname(os.path.dirname(os.path.dirname(此处))))
    ap.add_argument("--干跑", action="store_true")
    a = ap.parse_args(argv)

    # 序：这一刀回执上的 summarySeq；走 --摘要 文件那条路没有序号，保持 None 记进账里。
    摘, 来路, 序 = "", "", None
    if a.摘要:
        try:
            with open(a.摘要, encoding="utf-8") as f:
                摘 = f.read()
        except OSError as e:
            print("门二没跑：摘要读不到（%s）" % e)
            return 2
        来路 = a.摘要
    else:
        序 = a.序号 or 读引用序号(a.根, a.天, a.段起毫秒, a.会话)
        if not 序:
            print("门二没跑：这一趟没有摘要引用（宿主没写下 summarySeq），不按壳去翻最新一条")
            return 2
        日志 = 找日志(a.会话)
        if not 日志:
            print("门二没跑：找不到会话 %s 的日志" % a.会话[:8])
            return 2
        摘 = 取摘要文(日志, 序)
        来路 = "日志 seq %d" % 序
        if not 摘:
            print("门二没跑：日志里没有 seq %d 那条压缩摘要（或这个解释器没装 zstandard——"
                  "翻日志要用 .dsh-switchman\\voice\\.venv 那个 python）" % 序)
            return 2
    if not 摘.strip():
        print("门二没跑：摘要文件是空的")
        return 2

    栏 = 读轴栏(a.根, a.天, a.段起毫秒, a.会话)
    if 栏 is None:
        print("门二没跑：正本轴上找不到这一段（%s 起、会话 %s）" % (a.天, a.会话[:8]))
        return 2

    结论 = 比.判(栏, 摘)
    行 = {"天": a.天, "段起毫秒": a.段起毫秒, "会话": a.会话[:8],
          "档": 结论["档"], "N": 结论["N"], "M": 结论["M"], "缺": 结论["缺"],
          "为什么": 结论["为什么"], "来路": 来路}
    标色码 = None
    if not a.干跑:
        # 摘要序号与来路一起记进门二账：压迹 的跨进程去重就认这两样（不再看来路里的文字）。
        比.记结论(a.根, 结论, a.天, a.段起毫秒, a.会话,
                摘要序号=序, 来路=来路)
        # 2026-12-10 木木：记完结论顺带把这一段在轴上标色。同一进程里 import 调，不起
        # 子进程；标色自己退几只报一行 `标色=<码>`，绝不改门二这一趟的退码。
        try:
            import 标色
            回 = 标色.标一段(a.根, a.天, a.段起毫秒, a.会话, 写=True)
            标色码 = int(回.get("码") or 0)
        except Exception:  # noqa: BLE001 —— 标色失败不许把门二自己的退码搞坏
            标色码 = 1
    print("门二 %s %s：%s｜N=%d M=%d%s" % (
        a.天, a.会话[:8], 结论["档"], 结论["N"], 结论["M"],
        ("｜缺：" + "；".join(结论["缺"])) if 结论["缺"] else ""))
    if 标色码 is not None:
        print("标色=%d" % 标色码)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
