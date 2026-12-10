# coding: utf-8
"""补语料：只跑流水线的「提料」「语料」两步（增量），索引库／语义／快照一个都不碰。

刀落那一刻由宿主叫起来（跟切页跟刀并列的那一趟），也可以手跑：
    python .dsh-switchman\\tools\\补语料.py
规矩（木木 2026-11-27 21:23、2026-11-29 03:02）：机械能做的当场做掉，必须人判的留日审；
重建一次七到九分钟，绝不架在压缩刀上，所以这里只跑最便宜的两步。

2026-11-29 加（木木定的「刀落只垒箱、箱里的东西当天能检索」）：这一趟跑完提料+语料
之后，顺手把**这次真正该进箱的段**塞进暂存箱（带向量）。不再加第三颗宿主钩子——
宿主已经叫的这一颗把活一起干完。

挑段的判据（2026-11-29 外审补上第二条）：一是「锚点新增」——跑之前扫一遍语料里所有
段锚点（只认段头，不切小句），跑完再扫一遍，差集就是这次新增；二是「箱里已有同锚点
但正文变了」——同一锚点被重切过时锚点差集是空的，箱里那份文本和向量会一直是旧的，
检索还拿它当新内容返回。所以只拿箱里已有的段（日审就清箱，量很小）跟语料现算的哈希
比，正文变了的重新入箱；正文没变就一行都不写，幂等照旧（暂存箱.入箱 自己保证）。
有上限 STAGING_MAX（默认 50）——刀落通常只新增一段几段；一次补进一整天的历史
（上千段）时不把箱塞爆，按时间从新到旧取前 50，超出的报数；它们已在语料里，日审
重建会自然并进库。
"""
import os
import sys
import time

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
工作区 = os.path.dirname(根)
for p in (os.path.join(根, "v3"), os.path.join(根, "v3", "run")):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def 扫锚点():
    """扫一遍语料：{anchor: {sid, n, time, fname, line}}。只认段头行，不切小句。"""
    from 共用.册 import 路径 as 路径册
    from 共用.册 import 切词

    目录 = 路径册.语料()
    out = {}
    if not 目录.is_dir():
        return out
    for f in sorted(目录.glob("*.md")):
        cur = None
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines):
            m = 切词.SEG_RE.match(line)
            if m:
                if cur is not None:
                    out[cur["anchor"]] = cur
                cur = {"anchor": m.group(1), "sid": f.stem, "kind": m.group(2),
                       "time": m.group(3), "fname": f.name, "line": i + 2}
        if cur is not None:
            out[cur["anchor"]] = cur
    return out


def 正文变了的(后):
    """箱里已有、但语料里的正文已经变了的锚点（2026-11-29 外审）。

    外审指出：原来只拿「跑前 / 跑后」两份锚点表取差集，同锚点被重切过（锚点没变、
    正文变了）的段差集是空的，箱里那份文本和向量就一直旧着，检索还拿它当新内容回。
    这里只比「箱里已有的那些」——箱子日审就清，量很小；比的是哈希，不是整段字符串。
    语料里已经取不到的锚点不碰（那是删段，不归这条路管）；取段出错就交给入箱去报，
    不在这儿装作没变。
    """
    from 共用.册 import 暂存箱 as 箱册

    d = 箱册.读箱()
    if not d["有"] or not d["n"]:
        return []
    变 = []
    for s in d["segs"]:
        a = s["anchor"]
        if a not in 后:
            continue
        try:
            现 = 箱册.取段(s["sid"], s["n"], "")
        except Exception:  # noqa: BLE001 —— 取不到也当变了，让入箱那一步把原因报出来
            变.append(后[a])
            continue
        if 箱册.正文哈希(现["text"]) != 箱册.正文哈希(s.get("text")):
            变.append(后[a])
    return 变


def _账路():
    """「没塞进箱的段」这本账在哪：<场地>\\state\\待入箱.jsonl。"""
    from 共用.册 import 路径 as 路径册

    return os.path.join(os.fspath(路径册.状态()), "待入箱.jsonl")


def 读待办():
    """读待入箱账：{锚: {锚, 天, sid, 失败, 试过, 最近试于}}。坏行跳过，文件不在回空表。"""
    import json

    p = _账路()
    out = {}
    if not os.path.isfile(p):
        return out
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:  # noqa: BLE001 —— 坏行跳过，不把整本账带崩
                continue
            if isinstance(d, dict) and d.get("锚"):
                out[d["锚"]] = d
    return out


def 写待办(账):
    """整本重写（临时件 + 换名）。空账就写一个空文件，留个痕迹。"""
    import json

    p = _账路()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for d in 账.values():
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    os.replace(tmp, p)
    return p


def 补待办(待办, 后, 入箱=None, 现在=None):
    """把上一趟没塞进箱的段再试一次。回补成几段。

    2026-11-30 加（外审全审第 3 条）：原来失败的段就那么丢了——下一趟它已经在旧语料里、
    又不在箱里，「锚点新增」和「正文变了」两份名单都不含它，永远补不回来；隔离复核里
    首次入箱失败，第二轮尝试 0 次、错误列表还是空的。现在失败就落账，下一趟先补账：
    补成了销账；语料里那段没了（删段、或重切换了锚）也销账，不挂着一个永远补不上的。
    """
    补成 = 0
    if not 待办:
        return 0
    if 入箱 is None:
        from 共用.册 import 暂存箱 as 箱册

        入箱 = 箱册.入箱
    for 锚 in list(待办):
        d = 待办[锚]
        现 = 后.get(锚)
        if 现 is None:
            待办.pop(锚)
            continue
        try:
            天 = (现.get("time") or "")[:10]
            号 = 锚.rsplit("-", 1)[-1]
            入箱(天, 现["sid"], 号, 算向量=True)
            补成 += 1
            待办.pop(锚)
        except Exception as e:  # noqa: BLE001 —— 还是塞不进就记着，下一趟再来
            d["失败"] = "%s: %s" % (type(e).__name__, e)
            d["试过"] = int(d.get("试过") or 0) + 1
            d["最近试于"] = str(现在 or "")
    return 补成


def 入箱新增(前, 后, 上限=50):
    """这次该入箱的段 = 锚点新增 或 箱里同锚点但正文变了。

    回（入箱几段，超上限几段，没塞进去的话，其中正文变重进几段，补上趟欠账几段）。
    前/后 都是 扫锚点() 那种表。上限只防一次补进一整天的历史把箱塞爆，超出的报数
    ——它们已在语料里，日审重建会并进库。正文没变就一行都不写（幂等照旧）。

    失败的段落进「待入箱」账（state\\待入箱.jsonl），下一趟开头先补它——2026-11-30 加，
    见 补待办 的说明。
    """
    from 共用.册 import 暂存箱 as 箱册

    待办 = 读待办()
    补成 = 补待办(待办, 后)
    新 = [d for a, d in 后.items() if a not in 前]
    try:
        变 = 正文变了的(后)
    except Exception:  # noqa: BLE001 —— 箱读不到不能反过来把「新增」也挡掉；下一趟再比
        变 = []
    变锚 = {d["anchor"] for d in 变}
    # 按锚点去重（新和变理论上不重叠，防一手），从新到旧；段头没日期排最后。
    看 = {}
    for d in 新 + 变:
        看[d["anchor"]] = d
    待 = list(看.values())
    待.sort(key=lambda d: d.get("time") or "", reverse=True)
    入箱, 重进, 错 = 0, 0, []
    for d in 待[:上限]:
        try:
            天 = (d.get("time") or "")[:10]
            号 = d["anchor"].rsplit("-", 1)[-1]
            箱册.入箱(天, d["sid"], 号, 算向量=True)
            入箱 += 1
            if d["anchor"] in 变锚:
                重进 += 1
            待办.pop(d["anchor"], None)
        except Exception as e:  # noqa: BLE001 —— 一段塞不进只记一笔，别把这一趟弄崩
            错.append("%s（%s: %s）" % (d.get("anchor"), type(e).__name__, e))
            # 落账：下一趟开头由 补待办 再试，别让这一段悄悄没了
            待办[d["anchor"]] = {
                "锚": d["anchor"], "天": (d.get("time") or "")[:10], "sid": d.get("sid"),
                "失败": "%s: %s" % (type(e).__name__, e),
                "试过": int((待办.get(d["anchor"]) or {}).get("试过") or 0) + 1,
                "最近试于": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
    if 待办 is not None:
        写待办(待办)
    return 入箱, max(0, len(待) - 上限), 错, 重进, 补成


def 主(argv=None):
    import importlib

    钟 = time.time()
    流 = importlib.import_module("共用.册.流水线")
    前, 扫错 = None, ""
    try:
        前 = 扫锚点()
    except Exception as e:  # noqa: BLE001 —— 扫不到就不入箱，补语料照跑
        扫错 = "%s: %s" % (type(e).__name__, e)
    成, 步们, 停 = 流.跑(只=("提料", "语料"))
    入箱, 超, 错, 重进, 补成 = 0, 0, [], 0, 0
    if 成 and 前 is not None:
        try:
            后 = 扫锚点()
            上限 = 50
            try:
                上限 = max(1, int(os.environ.get("STAGING_MAX", "50") or 50))
            except ValueError:
                上限 = 50
            入箱, 超, 错, 重进, 补成 = 入箱新增(前, 后, 上限)
        except Exception as e:  # noqa: BLE001 —— 入箱是旁路，失败只出声
            错 = ["整趟没入箱（%s: %s）" % (type(e).__name__, e)]
    尾们 = []
    for 步 in 步们:
        if isinstance(步, dict):
            尾们.append("%s:%s" % (步.get("名"), (步.get("尾") or "")[:120]))
    行 = "补语料 %s 用时 %.1f 秒｜%s" % ("成" if 成 else "没成", time.time() - 钟,
                                         "；".join(尾们))
    if 成:
        行 += "｜入箱 %d 段" % 入箱
        if 补成:
            行 += "（另补上趟欠账 %d 段）" % 补成
        if 重进:
            行 += "（其中同锚点正文变了重进 %d 段）" % 重进
        if 前 is None:
            行 += "（入箱跳过：语料扫描失败，%s）" % 扫错
        if 超:
            行 += "（另有 %d 段新增超过上限没塞，已在语料里，日审重建会并进库）" % 超
        if 错:
            行 += "（%d 段没塞进去：%s）" % (len(错), "；".join(错[:2]))
    print(行)
    return 0 if 成 else 1


if __name__ == "__main__":
    try:
        sys.exit(主())
    except Exception as e:  # noqa: BLE001 —— 补语料是旁路，失败只出声，绝不把宿主那条链带崩
        print("补语料炸了：%s: %s" % (type(e).__name__, e))
        sys.exit(2)
