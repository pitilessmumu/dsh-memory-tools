# coding: utf-8
"""中英对照表：木木 2026-12-10 定的「词典」——只增不改、加词必审、版本可追。

**这一版只立口，不接进比对**（G 2026-12-10 20:37：不许改 `内容比对`；把拉丁翻成中文
二字组去顶「骨头自身必须有中文命中」那一关，就是在教量具认英文，昨天「停在这层」没变卦）。

存储：`.dsh-switchman\\state\\中英对照.jsonl`，一行一条，**只追加**：
    {"英": "re-verified", "中": ["复验", "复看"], "来路": "摘要 seq 89459 Next Step 那节",
     "谁": "二夏", "审": "木木｜2026-12-11", "版本": "2026-12-11-1", "记于": "..."}

四条规矩：
  一、只追加；未审的新行不许盖掉已审的旧译。翻只看已审的，同一英文取**最后一条已审**。
  二、`审` 空着的条目**不参与比对**——审的人只有木木。别人（包括 G、龙娘）可以核来路，
     那不算审，不许写进 `审` 让词生效。
  三、`来路` 必须指到真摘要里**成对反复出现**的地方；只出现一次的不许造词。
     也不许拿收来的词回头改已经落好的颜色。
  四、自检只列两样：未审的条目；同一英文有两条已审、中文不完全相同。只列，不替人挑。
"""
import io
import json
import os

路 = os.path.join(".dsh-switchman", "state", "中英对照.jsonl")
_表头 = ("英", "中", "来路", "谁", "审", "版本", "记于", "撤销")


def 路径(根=None):
    return os.path.join(根 or os.getcwd(), 路)


def _读原样(根=None):
    路实 = 路径(根)
    if not os.path.isfile(路实):
        return []
    们 = []
    for 行 in io.open(路实, encoding="utf-8"):
        行 = 行.strip()
        if not 行:
            continue
        try:
            o = json.loads(行)
        except ValueError:
            continue          # 坏行当没写，不挡人，也不拿它去猜
        if isinstance(o, dict) and o.get("英"):
            们.append(o)
    return 们


def 读(根=None):
    """{英文: 最后一条**已审**的条目}。未审、撤销的都不进。"""
    果 = {}
    for o in _读原样(根):
        if o.get("撤销") or not str(o.get("审") or "").strip():
            continue
        果[str(o["英"])] = o
    return 果


def 翻(英, 根=None):
    """英文 -> 中文组（list）；没有已审译法就给空 list，绝不猜。"""
    o = 读(根).get(str(英 or "").strip())
    if not o:
        return []
    中 = o.get("中")
    return [str(x) for x in 中] if isinstance(中, list) else ([str(中)] if 中 else [])


def 有(英, 根=None):
    return str(英 or "").strip() in 读(根)


def 记(英, 中, 来路, 谁, 审="", 版本="", 记于=None, 根=None):
    """追加一条。只追加、不覆盖；给错参数当场拒，不写半个字。"""
    英 = str(英 or "").strip()
    if not 英:
        raise ValueError("记：英文是空的")
    中们 = [str(x).strip() for x in (中 if isinstance(中, (list, tuple)) else [中]) if str(x).strip()]
    if not 中们:
        raise ValueError("记：中文组是空的（一条至少给一个中文词）")
    if not str(来路 or "").strip():
        raise ValueError("记：来路是空的（必须指到真摘要里成对反复出现的地方）")
    if not str(谁 or "").strip():
        raise ValueError("记：谁的签字是空的")
    条 = {"英": 英, "中": 中们, "来路": str(来路), "谁": str(谁),
          "审": str(审 or ""), "版本": str(版本 or ""),
          "记于": 记于 or __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    路实 = 路径(根)
    os.makedirs(os.path.dirname(路实), exist_ok=True)
    with io.open(路实, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(条, ensure_ascii=False) + "\n")
    return 条


def 自检(根=None):
    """只列，不替人挑：未审的条目；同一英文两条已审但中文不完全相同。"""
    未审, 按英 = [], {}
    for o in _读原样(根):
        if o.get("撤销"):
            continue
        if not str(o.get("审") or "").strip():
            未审.append(o)
            continue
        按英.setdefault(str(o["英"]), []).append(o)
    冲突 = []
    for 英, 条们 in 按英.items():
        组们 = [sorted(str(x) for x in (o.get("中") if isinstance(o.get("中"), list) else [o.get("中")]))
                for o in 条们]
        if len({tuple(g) for g in 组们}) > 1:
            冲突.append({"英": 英, "条们": 条们})
    return {"未审": 未审, "冲突": 冲突, "已审英文数": len(按英)}
