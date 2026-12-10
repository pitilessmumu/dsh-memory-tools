# -*- coding: utf-8 -*-
# DECISION: 箱从三样改成两样（轴行／接力），原文页不再进箱 | when: 2026-11-21 | cause: 2026-11-21 定：箱只当压缩的防重复闸，原文页在 记忆\ 里；老箱里躺着的 原文\ 算历史遗留，不当格、不当多余、不参与判齐
# DECISION: 压缩要落的三样（轴行／原文页／接力）先落进一段一个箱子，名字就是天＋字母号 | when: 2026-11-12 | cause: 木木 11-12 06:29-06:34 定；以前三样随手放，压缩启动三次就放三遍，收尾归档时箱子里冒出三根轴（2026-11-21 改两样，此条留作历史）
# DECISION: 箱里格文件名写死、放时独占创建，这格已有文件就一个字不写 | when: 2026-11-12 | cause: 箱子名是这一段的身份证，留变体或覆盖就等于同一段有了两份
"""箱：压缩时要落的两样东西，先放进一个固定的箱子里（2026-11-21 起从三样改成两样）。

口径（2026-11-12 定三样；2026-11-21 改两样）：
  · 每次压缩写两样：轴行（轴.md）、接力（接力.md）
  · 原文页（原文\\对话.md / 原文\\思考.md）不再进箱：切页那条路 2026-11-21 起不再放箱，
    箱.py 的 开箱 也不再建 原文\\ 这一格
  · 老箱里已经躺着的 原文\\ 是历史遗留：查 不把它列成格、不报成多余；巡箱 只按
    「轴 + 接力」判齐。历史箱本来就一个字不动
  · 一段一个箱子，先落进 `.dsh-switchman/箱/<天>-<号>/`（例如 2026-11-12-D）。
    名字就是这一段的身份证（天 + 字母号），不带时间，所以同一个箱子永远认得出
  · 格子的文件名写死，不许变体、不许出现第二份：
        轴.md / 接力.md
  · 状态.json 只记「谁写的、什么时候、第几次往这个箱子放」。它不是格子，但也只有一个

对外七件事：
  箱路径  算箱子在哪（只算，不建）
  开箱    建箱子目录（不加锁、不覆盖已有文件；不再建 原文\\）
  查      只读：箱在不在、两格满没满、有没有多余的东西、放了几次
  放      独占创建往一格放一样；格名只收「轴」「接力」，这格已有文件就一个字不写，回（"已占", 现有内容）
  清箱    归档搬完后清空两格、历史遗留的原文与状态.json；箱子目录留着（空了 = 已经归档过），返回删了啥
  查全    扫所有箱子，进门先看有哪些箱子还没搬走

所有路径拼接一律 os.path.join；不联网、不调模型、不碰数据库。
用法不对一律抛 箱错误（中文文案），不吞、不偷偷换个名字接着写。
"""

import datetime
import json
import os
import sys

# ── 说话：本文件不往街上喊（木木 2026-11-14 02:15 定的口）─────────────────
# 话攒进「装我的那个程序」塞进来的缓冲区，由它一次说出去；没人塞（我手工跑这个文件时）
# 就直接说给终端，不吞话。这是本文件唯一允许开口的地方，别处一律 print → 说。
_说口 = None


def 说(文=""):
    口 = _说口
    if 口 is None:
        sys.stdout.write(str(文) + "\n")
    else:
        口.append(str(文) + "\n")

try:  # 被 import、被考卷调起时，打中文也不许乱码
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001 —— 老环境没有 reconfigure 就算了，不能为这件事挡住箱子
    pass

箱根名 = os.path.join(".dsh-switchman", "箱")
原文名 = "原文"
状态名 = "状态.json"
轴名 = "轴.md"
接力名 = "接力.md"
对话名 = "对话.md"
思考名 = "思考.md"

# 格名 → 相对箱子根的路径。2026-11-21 起只有两格：原文页不再进箱
格位 = {
    "轴": (轴名,),
    "接力": (接力名,),
}
# 箱根上只许有这几样；原文名 是历史箱留下的，认它、绝不报成多余（新箱根本不建）
根允许 = (轴名, 接力名, 原文名, 状态名)
原文允许 = (对话名, 思考名)  # 历史箱 原文\ 里只许有这两个；新箱不再有 原文\

TZ = datetime.timezone(datetime.timedelta(hours=8))  # 本地 +8，抄 datetime.now(TZ) 的 isoformat
谁 = os.environ.get("ERXIA_BOX_WHO") or "二夏"  # 状态.json 里的「谁」；程序调用可以用环境变量改署名


class 箱错误(Exception):
    """箱子用错了：格名不对、天/号不合法、内容不是文本、箱子建不出来。文案给人看，不许只丢一句失败。"""


def _校验名(天, 号):
    """天、号是要拼进目录名的身份证，空的和带路径分隔符的一律不收（免得箱子跑出箱根）。"""
    for 名, 值 in (("天", 天), ("号", 号)):
        文本 = str(值 if 值 is not None else "").strip()
        if not 文本:
            raise 箱错误("箱子的%s不能空：一段一个箱子，天 + 号就是它的身份证" % 名)
        if 文本 in (".", "..") or any(c in 文本 for c in ("/", "\\", ":")):
            raise 箱错误("%s里不许带路径分隔符或「..」：%r（箱名只收 天 + 号）" % (名, 值))


def _箱根(cwd):
    return os.path.join(cwd, 箱根名)


def 箱路径(cwd, 天, 号):
    """箱子的绝对路径：`<cwd>/.dsh-switchman/箱/<天>-<号>/`。只算路径，不建目录。"""
    _校验名(天, 号)
    return os.path.abspath(os.path.join(_箱根(cwd), "%s-%s" % (str(天).strip(), str(号).strip())))


def 开箱(cwd, 天, 号):
    """建箱子目录，不加锁、不覆盖已有文件；返回箱路径。2026-11-21 起不再建 原文\\。"""
    目录 = 箱路径(cwd, 天, 号)
    try:
        os.makedirs(目录, exist_ok=True)
    except (FileExistsError, NotADirectoryError) as e:
        raise 箱错误("箱子建不出来，路径上可能有个同名文件：%s（%s）" % (目录, e))
    return 目录


def 查(cwd, 天, 号):
    """只读：箱在不在、两格满没满、有没有多余的东西、放了几次。不建目录、不改任何东西。"""
    return _查目录(箱路径(cwd, 天, 号))


def _查目录(目录):
    if not os.path.isdir(目录):
        return {"在": False, "格": {"轴": False, "接力": False},
                "多余": [], "次数": 0, "旧原文": 0}
    多余 = []
    for 名 in sorted(os.listdir(目录)):
        if 名 not in 根允许:
            多余.append(名)  # 轴-2.md、原文.bak、状态.json.tmp、跑进来的子目录……都算
    格 = {
        "轴": os.path.isfile(os.path.join(目录, 轴名)),
        "接力": os.path.isfile(os.path.join(目录, 接力名)),
    }
    # 历史遗留（2026-11-21）：老箱里的 原文\ 还在。认它、不列成格、不报成多余；
    # 里面只有 对话.md / 思考.md 是当年的原文格，别的一律照旧算多余。
    原文目录 = os.path.join(目录, 原文名)
    旧原文 = 0
    if os.path.isdir(原文目录):
        for 名 in sorted(os.listdir(原文目录)):
            if 名 not in 原文允许:
                多余.append(os.path.join(原文名, 名))
            elif os.path.isfile(os.path.join(原文目录, 名)):
                旧原文 += 1
    elif os.path.exists(原文目录):
        多余.append(原文名)  # 原文 该是个文件夹，被一个文件占了也算多余
    return {"在": True, "格": 格, "多余": 多余, "次数": _读次数(目录), "旧原文": 旧原文}


def 放(cwd, 天, 号, 格, 内容):
    """往一格放一样东西（独占创建），顺手把 状态.json 的次数加一。

    这格已经有文件就一个字不写，返回 ("已占", 现有内容)，让调用方自己决定复用还是报错；
    写成功返回 ("放了", 内容)。不许先 exists 再写——那是两次判断的竞态。
    """
    if 格 not in 格位:
        raise 箱错误("格名只收「轴」「接力」（原文页 2026-11-21 起不再进箱），拿到的是：%r" % (格,))
    if not isinstance(内容, str):
        raise 箱错误("内容只收文本（str），拿到的是：%s" % type(内容).__name__)
    目录 = 箱路径(cwd, 天, 号)
    路径 = os.path.join(目录, *格位[格])
    try:
        os.makedirs(os.path.dirname(路径), exist_ok=True)  # 放 不要求先开箱，但目录得在
    except (FileExistsError, NotADirectoryError) as e:
        raise 箱错误("箱子建不出来，路径上可能有个同名文件：%s（%s）" % (目录, e))
    try:  # O_CREAT|O_EXCL：判「在不在」和「建」是同一次系统调用，没有中间空窗
        句柄 = os.open(路径, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
    except FileExistsError:
        return ("已占", _读文本(路径))
    try:
        with os.fdopen(句柄, "wb") as f:
            f.write(内容.encode("utf-8"))
    except Exception:  # 写半截不能留：留了下次查会当真
        try:
            os.unlink(路径)
        except OSError:
            pass
        raise
    _记次数(目录)
    return ("放了", 内容)


def 清箱(cwd, 天, 号):
    """归档搬完之后用：删掉轴、接力两格、历史遗留的原文和 状态.json，箱子目录留着（空的）。

    删之前把删掉了什么列出来返回，不静默；历史箱 原文\\ 里还有没搬走的，就留着让 查 点出来。
    """
    目录 = 箱路径(cwd, 天, 号)
    删了 = []
    if not os.path.isdir(目录):
        return 删了
    for 名 in (轴名, 接力名):
        if _删(os.path.join(目录, 名)):
            删了.append(名)
    原文目录 = os.path.join(目录, 原文名)
    for 名 in 原文允许:
        if _删(os.path.join(原文目录, 名)):
            删了.append(os.path.join(原文名, 名))
    try:
        os.rmdir(原文目录)  # 只删得掉空的；里面有目录或多余文件就留着
    except OSError:
        pass
    if _删(os.path.join(目录, 状态名)):
        删了.append(状态名)
    return 删了


def 查全(cwd):
    """扫 `.dsh-switchman/箱/` 下所有箱子，返回 [(箱子名, 查(...))]，按名字排序。"""
    根 = _箱根(cwd)
    try:
        名们 = sorted(os.listdir(根))
    except FileNotFoundError:
        return []
    except OSError as e:
        raise 箱错误("箱子目录读不出来：%s（%s）" % (根, e))
    return [(名, _查目录(os.path.join(根, 名))) for 名 in 名们
            if os.path.isdir(os.path.join(根, 名))]


def _读文本(路径):
    try:
        with open(路径, encoding="utf-8", errors="replace") as f:
            return f.read()  # 只读回来给调用方看，读不完全也不许因为一个坏字节崩在「已占」上
    except OSError as e:
        raise 箱错误("这一格看着有人占了，但内容读不回来：%s（%s）" % (路径, e))


def _读次数(目录):
    try:
        return int(_读状态(os.path.join(目录, 状态名)).get("次数") or 0)
    except (TypeError, ValueError):
        return 0  # 次数写坏了也照旧读得出三格满没满，不因为一个数把整箱报成不在


def _读状态(路径):
    try:
        with open(路径, encoding="utf-8") as f:
            条 = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        说("箱：状态.json 读不出来，这一趟按空账算（%s）：%s" % (e, 路径), file=sys.stderr)
        return {}
    return 条 if isinstance(条, dict) else {}


def _记次数(目录):
    """状态.json 读-改-写：次数加一，顺手记下谁、什么时候；先写 .tmp 再 os.replace。"""
    路径 = os.path.join(目录, 状态名)
    try:
        前 = int(_读状态(路径).get("次数") or 0)
    except (TypeError, ValueError):
        前 = 0
    _写状态(路径, {"谁": 谁, "什么时候": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
                   "次数": 前 + 1})


def _写状态(路径, 条):
    临时 = 路径 + ".tmp"
    try:
        with open(临时, "w", encoding="utf-8", newline="\n") as f:
            json.dump(条, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(临时, 路径)
    except Exception:
        try:
            os.unlink(临时)  # 半截 .tmp 不许留在箱子里冒充证据
        except OSError:
            pass
        raise


def _删(路径):
    try:
        os.remove(路径)
        return True
    except FileNotFoundError:
        return False
    except OSError as e:  # 是目录、被占用之类：喊一声，别当删掉了
        说("箱：删不掉，留着：%s（%s）" % (路径, e), file=sys.stderr)
        return False


def 巡箱(cwd):
    """只读巡箱（丙）：每个箱子一行，末尾一行汇总。不建目录、不写盘。

    行格式：<箱名> 轴=满/空 接力=满/空 旧原文=N 次数=N 多余=M
    只按「轴 + 接力」两格判齐；旧原文 只报老箱留下的 原文\\ 里还有几个文件（0/1/2），
    不参与齐不齐，也不当多余。2026-11-21 起箱从三样改成两样。
    汇总：共 N 只箱，全满 M 只，有空 N-M 只，有多余 K 只（K = 有多余东西的箱子数）
    """
    箱子们 = 查全(cwd)
    全满 = 0
    有多余 = 0
    for 名, 处 in 箱子们:
        格 = 处["格"]
        两格都满 = 格["轴"] and 格["接力"]
        if 两格都满:
            全满 += 1
        if 处["多余"]:
            有多余 += 1
        说("%s 轴=%s 接力=%s 旧原文=%d 次数=%d 多余=%d" % (
            名,
            "满" if 格["轴"] else "空",
            "满" if 格["接力"] else "空",
            处.get("旧原文", 0),
            处["次数"],
            len(处["多余"]),
        ))
    说("共 %d 只箱，全满 %d 只，有空 %d 只，有多余 %d 只"
          % (len(箱子们), 全满, len(箱子们) - 全满, 有多余))
