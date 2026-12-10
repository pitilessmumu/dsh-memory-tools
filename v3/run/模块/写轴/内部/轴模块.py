# DECISION: 读轴只此一个入口，要读先在这张引用声明表里登记只读引用 | when: 不明（补记于 2026-11-16） | cause: 原文件未写注记，补记时未找到当时缘由
# DECISION: 同一秒的留底版本号顺着上一号 +1，不再拿随机后缀去赌 | when: 2026-11-12 | cause: 4 位后缀只有 65536 种，同一秒两个进程会撞；11-09 先加到 6 位撑着，11-12 23:33 改成顺号
# DECISION: 写正本不在这层——往上只到 共用.调("写正本")，本模块只管读和留底 | when: 不明（补记于 2026-11-16） | cause: 门房／四格／位置／数量四关收在 写正本 一处，读入口自己再开一条写路就等于绕开那四关
# 轴引用：模块号=AX-CORE-000 权限=只读 为什么=轴读入口的唯一实现
"""轴的唯一读入口。

读轴的程序只能走这个模块；要读，先在本模块的引用声明表里登记只读引用。
轴正本放在 记忆/轴/<日期>.md（每天一个）和 记忆/轴.md（汇总）。
"""

import difflib
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
import time
from datetime import datetime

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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

模块号 = "AX-CORE-000"

# 模块号只认 AX- 两到六位大写字母或数字 - 三位数字
模块号格式 = re.compile(r"^AX-[A-Z0-9]{2,6}-\d{3}$")

# 声明表里每条记录必须有的键
必需键 = ("模块号", "谁", "权限", "为什么", "登记于")


class 轴错误(Exception):
    """轴模块的统一异常；所有报错文案都说中文。"""


def _正本根(cwd):
    """正本放在仓外（`.dsh-switchman/axis/正本/`），工作区那份是生成出来的视图。"""
    return os.path.join(cwd, ".dsh-switchman", "axis", "正本")


def 天数目录(cwd):
    """正本：每天一个文件的目录；将来再搬家只改这两处。"""
    return os.path.join(_正本根(cwd), "轴")


def 汇总文件(cwd):
    """正本：汇总文件的路径。"""
    return os.path.join(_正本根(cwd), "轴.md")


def 视图天数目录(cwd):
    """工作区那份只读视图（生成物，不是正本）。"""
    return os.path.join(cwd, "记忆", "轴")


def 视图汇总(cwd):
    """工作区那份只读视图（生成物，不是正本）。"""
    return os.path.join(cwd, "记忆", "轴.md")


def _声明路径(cwd):
    return os.path.join(cwd, ".dsh-switchman", "axis", "引用声明.json")


def _印路径(cwd):
    return os.path.join(cwd, ".dsh-switchman", "axis", "印.json")


def _现在():
    """本机时间，精确到分钟。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _读文本(path):
    """读 UTF-8 文本；文件不存在就返回空串，不当成错误。"""
    if not os.path.isfile(path):
        return ""
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


# ---------------------------------------------------------------- 改前留底
# 只给正本、两张 JSON、apply 下的文件留底。视图（记忆/轴*）是刷出来的生成物，
# *.tmp-* 是原子写的临时壳，state 是流水账：这三样写得极频繁，留底会炸。
# 2026-11-24 木木：汇总页（正本/轴.md）也豁免——它是「手机壳」，天正本才是手机；
# 壳是派生件，丢了能用 写轴.重铺汇总 从天正本重铺，所以留底只保手机、不保壳。
留底前缀 = (
    ".dsh-switchman/axis/正本/",
    ".dsh-switchman/axis-work/apply/",
)
留底文件 = (
    ".dsh-switchman/axis/印.json",
    ".dsh-switchman/axis/引用声明.json",
)
留底阈值 = 8192  # 字节：超过它就只在台账里带改动行；底稿一律整份留（2026-11-24）
# 大文件台账里只记改动行，可「改动行」本身也可能是一整份：40–60KB 的文件整段重写时，
# 每一行都是改动行，台账一行就几十 KB。2026-11-09 05:2x 加两个上限，先到先停。
改动行上限 = 200
改动行字节上限 = 32 * 1024


def _项目根(path):
    """从路径往上找 `.dsh-switchman`，把它上面那层当工作区根；找不到返回 None。"""
    段 = os.path.abspath(path).split(os.sep)
    for i in range(len(段) - 1, -1, -1):
        if 段[i] == ".dsh-switchman":
            return os.sep.join(段[:i]) or os.sep
    return None


def _相对路径(根, path):
    """相对工作区的路径，分隔符统一成 /。"""
    return os.path.relpath(path, 根).replace("\\", "/")


def _要留底(根, path):
    """在留底范围内返回相对工作区的路径（/ 分隔），否则返回 None。"""
    相对 = _相对路径(根, path)
    if ".tmp-" in os.path.basename(path):  # 原子写的临时壳，不是正式文件
        return None
    if 相对 in 留底文件:
        return 相对
    for 前缀 in 留底前缀:
        if 相对.startswith(前缀):
            return 相对
    return None


def _是汇总页(根, path):
    """是不是汇总页（正本/轴.md）：壳，派生件，能从每天正本重铺，所以留底豁免。

    判据不另拍字符串：只认 汇总文件(根) 这唯一一处给出的那条路（跟 玻璃路径 一样，
    路径由本模块的一个函数说了算），比绝对路径。2026-11-24 木木：汇总页是手机壳，
    天正本是手机；壳丢了 写轴.重铺汇总 能重铺，底稿只保手机、不保壳。
    """
    try:
        return os.path.normcase(os.path.abspath(path)) == os.path.normcase(
            os.path.abspath(汇总文件(根)))
    except (OSError, ValueError):
        return False


def _读字节(path):
    """原样读字节；文件不存在返回 None（那是新增，不是 0 字节的老文件）。"""
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def _版本记录(台账):
    """已用过的版本号集合 + 最后一条版本号；台账只追加，坏行跳过。"""
    已有 = set()
    上一 = ""
    if not os.path.isfile(台账):
        return 已有, 上一
    with open(台账, "r", encoding="utf-8", errors="replace") as f:
        for 行 in f:
            行 = 行.strip()
            if not 行:
                continue
            try:
                条 = json.loads(行)
            except ValueError:
                continue
            号 = str(条.get("版本号") or "") if isinstance(条, dict) else ""
            if 号:
                已有.add(号)
                上一 = 号
    return 已有, 上一


def _最后版本号(台账):
    """只取台账最后一条的版本号；文件不在或读不出返回空串。

    2026-11-09 05:2x：`_取版本号` 读完台账到真正追加之间有个窗口，两个进程同秒
    可能抽到同一个号。没有锁（见 `_留底` 开头的单写者假设），只能在追加前再读一次
    最后一条来收窄这个窗口——撞了就重抽，最多 3 次。"""
    try:
        with open(台账, "r", encoding="utf-8", errors="replace") as f:
            行们 = [行.strip() for 行 in f if 行.strip()]
    except OSError:
        return ""
    for 行 in reversed(行们):  # 末尾可能是坏行，往回找第一条能解析的
        try:
            条 = json.loads(行)
        except ValueError:
            continue
        if isinstance(条, dict) and 条.get("版本号"):
            return str(条["版本号"])
    return ""


def _取版本号(台账):
    """时间有序且唯一：YYYYMMDD-HHMMSS-六位随机，撞号就换一个。

    后缀用随机数而不是计数器，两个进程同时写也不会撞同号；同一秒内还要保证
    后一条比前一条大，所以跟台账最后一条比一下字符串（只比同戳的）。
    2026-11-09 05:2x：后缀从 4 位十六进制加到 6 位（4 位只有 65536 种，同一秒
    两个进程撞号的概率不够低）。
    2026-11-12 23:33：同一秒改成「顺着上一号 +1」，不再拿随机后缀去赌。
    病根：旧写法在同一秒里重抽随机数，要求它大于上一号；上一号后缀高位大（如 fd9e20）时
    每次重抽几乎都输，抽满 50 次就抛「版本号连撞」，留底静默作废——23:31 跑写轴测试
    时真撞上了（同一个测试里连着 land 两三次，全落同一秒）。现在同一秒一定排得下去，
    随机数只负责跨秒/跨进程的唯一性。"""
    已有, 上一 = _版本记录(台账)
    for 次 in range(50):
        戳 = datetime.now().strftime("%Y%m%d-%H%M%S")
        if 上一 and 戳 == 上一[:15] and len(上一) > 16:
            try:
                数 = int(上一[16:], 16) + 1
            except ValueError:
                数 = None
            # 顺着上一号往后一位：同秒严格递增，且格式一字不变（还是「戳-六位十六进制」）
            if 数 is not None and 数 <= 0xFFFFFF:
                号 = 戳 + "-%06x" % 数
                if 号 not in 已有:
                    return 号
            else:
                time.sleep(0.02)   # 后缀顶到 ffffff 或者上一号不规矩：等这一秒过去
            continue
        号 = 戳 + "-" + secrets.token_hex(3)
        if 号 in 已有:
            continue
        return 号
    raise RuntimeError("版本号连撞 50 次，放弃留底")


def _改动行(旧文, 新文):
    """按行比对，只返回改动过的那几行（行号 + 改前 + 改后）。"""
    旧行 = 旧文.split("\n")
    新行 = 新文.split("\n")
    行们 = []
    增 = 删 = 0
    for 标签, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, 旧行, 新行, autojunk=False).get_opcodes():
        if 标签 == "equal":
            continue
        if 标签 == "replace":
            for k in range(max(i2 - i1, j2 - j1)):
                旧 = 旧行[i1 + k] if i1 + k < i2 else ""
                新 = 新行[j1 + k] if j1 + k < j2 else ""
                行们.append({"行号": i1 + k + 1, "改前": 旧, "改后": 新})
                if i1 + k < i2:
                    删 += 1
                if j1 + k < j2:
                    增 += 1
        elif 标签 == "delete":
            for k in range(i1, i2):
                行们.append({"行号": k + 1, "改前": 旧行[k], "改后": ""})
                删 += 1
        elif 标签 == "insert":
            for k in range(j1, j2):
                行们.append({"行号": i1 + 1, "改前": "", "改后": 新行[k]})
                增 += 1
    return {"增": 增, "删": 删}, 行们


def _调用方():
    """谁在写：取 _原子写 的调用者，形如 `轴模块.py:登记`。"""
    try:
        帧 = sys._getframe(2)
        文件 = os.path.basename(帧.f_code.co_filename or "")
        函数 = 帧.f_code.co_name or ""
        return 文件 if 函数 in ("", "<module>") else "%s:%s" % (文件, 函数)
    except Exception:  # noqa: BLE001 —— 取不到调用方不配挡住写入
        return "轴模块"


def _追加台账(path, 行):
    """追加一行并落盘；失败时由调用方按原大小截回去，绝不留半条。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(行 + "\n")
        f.flush()
        os.fsync(f.fileno())


def _截回(path, 大小, 行字节):
    """把刚追加的那一行撤掉；只有文件结尾正好是这一行（或它的半截）时才动。

    返回是否截回成功：
      · True  = 台账现在没有那一行（真截了，或者本来就没多出字节）；
      · False = 结尾不是这一行（半行被谁接着写了、或别的进程又追加了）——没截回。
    2026-11-09 05:2x：以前没有返回值，`_撤回留底` 就无从知道到底收回没有。"""
    try:
        if not os.path.isfile(path) or os.path.getsize(path) <= 大小:
            return True  # 没东西可截：台账本来就在原长度（或文件都没建起来）
        with open(path, "rb") as f:
            f.seek(大小)
            尾 = f.read()
        if 尾 == 行字节 or (len(尾) < len(行字节) and 行字节.startswith(尾)):
            os.truncate(path, 大小)
            return True
    except OSError:
        pass
    return False


def _撤回留底(台账, 前大小, 行字节, 底稿):
    """主写入失败时把刚记的那一条收回：台账截回原长度，底稿删掉。

    2026-11-09 05:2x：以前不管 `_截回` 成没成都删底稿。万一台账没截回去（尾半行
    被谁接着写了），账上就多一条记录、而它指向的改前底稿却被删了——那条记录成了
    死链。现在只有真截回成功才删底稿；没截回就留着底稿，并往 stderr 喊一声。"""
    真截回 = _截回(台账, 前大小, 行字节)
    if not 底稿:
        return
    if 真截回:
        try:
            os.remove(底稿)
        except OSError:
            pass
    else:
        说("台账可能多了一条，底稿留着：%s" % 底稿, file=sys.stderr)


def _留底(path, text, 批号="", 谁=""):
    """在 os.replace 之前记一条版本：谁、什么时候、改前改后、凭什么批号。

    返回 (台账, 追加前大小, 本行字节, 底稿绝对路径或 "")，os.replace 失败时用来撤回；
    不在留底范围返回 None。台账只追加，底稿按版本号单独存。

    2026-11-24 木木：不论文件大小都整份留底（改前全文）；「方式=新增」也落一份
    0 字节底稿，让新开的天从第一天起就有底。台账里「改动内容」照旧——小文件记
    「整份底稿」，大文件仍带改动行——只多一个「底稿」路径，老字段一个没动。

    2026-11-24 木木补的一条豁免：**汇总页（正本/轴.md）不落底稿、台账也不记一条**。
    汇总页是「手机壳」，天正本是「手机」——壳是派生件，丢了能用 `写轴.重铺汇总`
    从天正本整页重铺（所以留底只保手机）。以前每笔写都把 400KB 上下的汇总页整份
    抄进 版本/，一天能堆 1–5MB，没意义。判据走 `_是汇总页`（只认 `汇总文件(根)`）。"""
    # 单写者假设（2026-11-09 05:2x 复审确认的已知限制，别硬造锁）：
    # 本仓同一时刻只有一个进程往正本写；「原字节」是 replace 之前另读的一份，
    # 读它和 replace 之间没有锁，所以并发写同一个文件时，台账记下的「改前版本」
    # 可能不是真被覆盖的那一版。整仓的写路径（land、回退、刷视图）现在都是串行的，
    # 加锁会把一次写入变成可能卡住的等待，换来的只是防一个当前不存在的用法；
    # 真要并发再加。记录里用 "并发":"未校验" 把这个缺口明写出来，不装作校验过。
    根 = _项目根(path)
    if not 根:
        return None
    相对 = _要留底(根, path)
    if not 相对:
        return None
    if _是汇总页(根, path):
        # 壳不保：汇总页是派生件，丢了用 写轴.重铺汇总 从天正本重铺（2026-11-24 木木）。
        return None
    旧字节 = _读字节(path)
    新字节 = text.encode("utf-8")
    台账 = os.path.join(根, ".dsh-switchman", "axis", "版本.jsonl")
    底稿目录 = os.path.join(根, ".dsh-switchman", "axis", "版本")
    号 = _取版本号(台账)
    # 追加前再确认一次最后一条：读台账和真追加之间还有窗口，撞了就重抽（最多 3 次）。
    for _次 in range(3):
        if _最后版本号(台账) != 号:
            break
        号 = _取版本号(台账)
    底稿 = ""
    备注 = ""
    if 旧字节 is None:
        改动 = {"方式": "新增"}
        增删 = {"增": text.count("\n") + (1 if text and not text.endswith("\n") else 0), "删": 0}
        改前 = b""  # 新开的一天：底稿就是空的，从第一天起就有底（2026-11-24 木木）
    else:
        改前 = 旧字节
        旧文 = 旧字节.decode("utf-8", errors="replace")
        增删, 行们 = _改动行(旧文, text)
        if len(旧字节) <= 留底阈值:
            # 小文件：记录里只放底稿路径，改动行不必再进台账
            改动 = {"方式": "整份底稿"}
        else:
            # 大文件：记录里仍带改动行（行号 + 改前 + 改后），但底稿照样整份留。
            # 2026-11-09 05:2x：整段重写时「改动行」就是整份（40–60KB 的文件能记出
            # 几十 KB 的一行），所以加两个上限：最多 200 行或 32KB，先到先停。
            # 至少记一行（单行本身超 32KB 也不拆行）；剩下的只留一句「略」，
            # 全文按同一条里的新 sha1 去认。
            收 = []
            用字节 = 0
            for 行条 in 行们:
                估算 = len(json.dumps(行条, ensure_ascii=False).encode("utf-8")) + 1
                if len(收) >= 改动行上限 or (收 and 用字节 + 估算 > 改动行字节上限):
                    break
                收.append(行条)
                用字节 += 估算
            改动 = {"方式": "改动行", "行": 收}
            记下 = len(收)  # 「略」也是往 改动["行"] 里追加的，先把真记下的条数拿住
            if 记下 < len(行们):
                改动["行"].append({"略": "其余 %d 行未记，见当次全文 sha" % (len(行们) - 记下)})
                备注 = "超大改动，只记前 %d 行" % 记下
    # 2026-11-24 木木：不论大小都整份留底。以前超过 8192 字节只记改动行，
    # 11-20 那种天连一份底稿都没有——玻璃对账判「无底稿」、回档没依据。
    os.makedirs(底稿目录, exist_ok=True)
    底稿路径 = os.path.join(底稿目录, 号 + "-" + os.path.basename(path))
    with open(底稿路径, "wb") as f:
        f.write(改前)
        f.flush()
        os.fsync(f.fileno())
    底稿 = 底稿路径
    改动["底稿"] = _相对路径(根, 底稿路径)
    条 = {
        "版本号": 号,
        "记于": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "文件": 相对,
        "原sha1": hashlib.sha1(旧字节).hexdigest() if 旧字节 is not None else "",
        "新sha1": hashlib.sha1(新字节).hexdigest(),
        "原字节": len(旧字节) if 旧字节 is not None else 0,
        "新字节": len(新字节),
        "增删行数": 增删,
        "批号": str(批号 or ""),
        "谁": str(谁 or "轴模块"),
        "并发": "未校验",
        "改动内容": 改动,
    }
    if 备注:
        条["备注"] = 备注
    行 = json.dumps(条, ensure_ascii=False)
    行字节 = (行 + "\n").encode("utf-8")
    前大小 = os.path.getsize(台账) if os.path.isfile(台账) else 0
    try:
        _追加台账(台账, 行)
    except Exception:
        # 追加这一步就断了：同样走「截回成不成都由 _撤回留底 判」，不再自己删底稿
        _撤回留底(台账, 前大小, 行字节, 底稿)
        raise
    return 台账, 前大小, 行字节, 底稿


def _原子写(path, text, 批号="", 谁=""):
    """同目录临时文件写完再 os.replace；失败时清掉临时文件。

    写正式文件前先在 `axis/版本.jsonl` 记一条改前留底（只限正本、两张 JSON、
    apply 下的文件；汇总页 正本/轴.md 是派生壳，豁免不留）。留底失败只往 stderr
    喊一声，绝不挡主写入。"""
    目录 = os.path.dirname(path) or "."
    os.makedirs(目录, exist_ok=True)
    谁 = 谁 or _调用方()
    fd, 临时 = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".tmp-", dir=目录)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        记 = None
        try:
            记 = _留底(path, text, 批号=批号, 谁=谁)
        except Exception as e:  # noqa: BLE001 —— 留底是旁路，失败不许挡主写入
            说("留底失败（主写入照常）：%s" % e, file=sys.stderr)
        记 = 记 or None
        try:
            os.replace(临时, path)
        except BaseException:
            if 记:
                _撤回留底(*记)
            raise
    except BaseException:
        try:
            os.remove(临时)
        except OSError:
            pass
        raise


def 声明表(cwd):
    """读引用声明表；文件不存在时返回空表。返回 dict。"""
    path = _声明路径(cwd)
    if not os.path.isfile(path):
        return {"版本": 1, "声明": {}}
    try:
        data = json.loads(_读文本(path))
    except ValueError as e:
        raise 轴错误("引用声明表不是合法 JSON：%s" % e)
    if not isinstance(data, dict):
        raise 轴错误("引用声明表的最外层不是对象")
    声明 = data.get("声明")
    if not isinstance(声明, dict):
        声明 = {}
        data["声明"] = 声明
    if "版本" not in data:
        data["版本"] = 1
    return data


def 登记(cwd, 模块号, 谁, 为什么):
    """登记或覆盖一份只读引用。

    权限写死为「只读」，接口里没有权限参数，写权限传不进来。
    重复登记同一模块号视为覆盖：保留原「登记于」，另写「改于」。
    返回写进去的那条记录。
    """
    号 = (模块号 or "").strip()
    if not 模块号格式.match(号):
        raise 轴错误(
            "模块号格式不合：%r；只认形如 AX-XXX-000（AX- 两到六位大写字母或数字 - 三位数字）"
            % (模块号,)
        )
    data = 声明表(cwd)
    声明 = data["声明"]
    现在 = _现在()
    旧 = 声明.get(号)
    if isinstance(旧, dict):
        记录 = {
            "模块号": 号,
            "谁": str(谁 or "").strip(),
            "权限": "只读",
            "为什么": str(为什么 or "").strip(),
            "登记于": 旧.get("登记于") or 现在,
            "改于": 现在,
        }
    else:
        记录 = {
            "模块号": 号,
            "谁": str(谁 or "").strip(),
            "权限": "只读",
            "为什么": str(为什么 or "").strip(),
            "登记于": 现在,
        }
    声明[号] = 记录
    data["版本"] = 1
    data["声明"] = 声明
    _原子写(_声明路径(cwd), json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return dict(记录)


def _校验调用方(cwd, 调用方模块号):
    """没登记的模块号直接拒绝；本模块自己的模块号直接放行。"""
    号 = (调用方模块号 or "").strip()
    if 号 == 模块号:
        return
    声明 = 声明表(cwd).get("声明") or {}
    if 号 not in 声明:
        raise 轴错误(
            "模块号 %s 没登记，读轴要在 .dsh-switchman\\axis\\引用声明.json 里登记只读引用"
            % (号 or "（空）")
        )


def 读天(cwd, day, 模块号调用方):
    """读某一天（day 形如 2026-11-09）；文件不存在返回空串。"""
    _校验调用方(cwd, 模块号调用方)
    名 = str(day or "").strip()
    if not 名:
        raise 轴错误("要读哪一天没给：--天 形如 2026-11-09")
    if not 名.lower().endswith(".md"):
        名 += ".md"
    正本 = os.path.join(天数目录(cwd), 名)
    if os.path.isfile(正本):
        return _读文本(正本)
    # 搬家前后那几秒、或者正本被谁动了：退回工作区那份，别让调用方读成空
    return _读文本(os.path.join(视图天数目录(cwd), 名))


def 列天(cwd, 调用方模块号):
    """正本里有哪几天，返回形如 ['2026-11-07', '2026-11-08']（升序）。"""
    _校验调用方(cwd, 调用方模块号)
    天目录 = 天数目录(cwd)
    if not os.path.isdir(天目录):
        return []
    return [名[:-3] for 名 in sorted(os.listdir(天目录)) if 名.lower().endswith(".md")]


def 读全(cwd, 调用方模块号):
    """读汇总文件；文件不存在返回空串。"""
    _校验调用方(cwd, 调用方模块号)
    if os.path.isfile(汇总文件(cwd)):
        return _读文本(汇总文件(cwd))
    return _读文本(视图汇总(cwd))


def 检查声明(cwd):
    """返回问题列表；空列表表示没问题。"""
    问题 = []
    try:
        data = 声明表(cwd)
    except 轴错误 as e:
        问题.append(str(e))
        return 问题
    声明 = data.get("声明") or {}
    if not isinstance(声明, dict):
        问题.append("引用声明表里的「声明」不是对象")
        return 问题
    for 号, 条 in 声明.items():
        if not 模块号格式.match(str(号)):
            问题.append("模块号格式不对：%s" % (号,))
        if not isinstance(条, dict):
            问题.append("%s 的记录不是对象" % (号,))
            continue
        for 键 in 必需键:
            if 键 not in 条:
                问题.append("%s 缺键：%s" % (号, 键))
        if 条.get("权限") != "只读":
            问题.append("%s 的权限不是只读：%r" % (号, 条.get("权限")))
        if not str(条.get("为什么") or "").strip():
            问题.append("%s 的「为什么」为空" % (号,))
    return 问题


def _目录下当天文件(目录):
    """目录下所有 .md（不递归），不存在返回空列表。"""
    结果 = []
    if os.path.isdir(目录):
        for 名 in sorted(os.listdir(目录)):
            path = os.path.join(目录, 名)
            if os.path.isfile(path) and 名.lower().endswith(".md"):
                结果.append(path)
    return 结果


def _要印的文件(cwd):
    """正本（天文件＋汇总）和视图（天文件＋汇总）都印；不存在的跳过。

    正本印的是「谁动过它」，视图印的是「land 刷过之后有没有人再写」。
    """
    结果 = []
    for 目录 in (天数目录(cwd), 视图天数目录(cwd)):
        结果.extend(_目录下当天文件(目录))
    for path in (汇总文件(cwd), 视图汇总(cwd)):
        if os.path.isfile(path):
            结果.append(path)
    return 结果


def _相对(cwd, path):
    """相对 cwd 的路径，分隔符统一成 /。"""
    return os.path.relpath(path, cwd).replace("\\", "/")


def _显示(相对路径):
    """给人看的时候用 Windows 的反斜杠。"""
    return 相对路径.replace("/", "\\")


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for 块 in iter(lambda: f.read(65536), b""):
            h.update(块)
    return h.hexdigest()


def 印(cwd):
    """给轴文件印 sha1，原子写到 印.json。返回写进去的 dict。"""
    现在 = _现在()
    条目 = {}
    for path in _要印的文件(cwd):
        相对 = _相对(cwd, path)
        条目[相对] = {"sha1": _sha1(path), "大小": os.path.getsize(path), "记于": 现在}
    data = {"文件": 条目, "记于": 现在}
    _原子写(_印路径(cwd), json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return data


def 核印(cwd):
    """重新算 sha1，返回差异列表；没差异返回空列表。"""
    差异 = []
    path = _印路径(cwd)
    旧 = {}
    if os.path.isfile(path):
        try:
            data = json.loads(_读文本(path))
        except ValueError as e:
            raise 轴错误("印文件不是合法 JSON：%s" % e)
        if isinstance(data, dict) and isinstance(data.get("文件"), dict):
            旧 = data["文件"]
    当前 = {}
    for 文件路径 in _要印的文件(cwd):
        当前[_相对(cwd, 文件路径)] = 文件路径
    for 相对, 文件路径 in 当前.items():
        if 相对 not in 旧:
            差异.append("「%s」新增" % _显示(相对))
            continue
        旧条 = 旧[相对] if isinstance(旧[相对], dict) else {}
        现在大小 = os.path.getsize(文件路径)
        if str(旧条.get("sha1")) != _sha1(文件路径) or 旧条.get("大小") != 现在大小:
            差异.append(
                "「%s」变了（大小 %s→%s）" % (_显示(相对), 旧条.get("大小"), 现在大小)
            )
    for 相对 in 旧:
        if 相对 not in 当前:
            差异.append("「%s」不见了" % _显示(相对))
    return 差异


写模块白名单 = ("AX-CORE-000", "AX-LAND-001", "AX-FLSH-001")

天文件名 = re.compile(r"^\d{4}-\d{2}-\d{2}\.md$")


def _清只读(path):
    """视图平时是只读的，要刷先放开；失败不报错（可能本来就可写）。"""
    if os.path.isfile(path):
        try:
            os.chmod(path, os.stat(path).st_mode | 0o200)
        except OSError:
            pass


def _置只读(path):
    """刷完再锁上。挡的是顺手一改，不是同一个账号下的硬写（那种靠印来发现）。"""
    if os.path.isfile(path):
        try:
            os.chmod(path, os.stat(path).st_mode & ~0o222)
        except OSError:
            pass


def 刷视图(cwd, 模块号调用方):
    """把正本刷成工作区那份只读视图；只有 land（AX-LAND-001）和本模块能刷。

    返回刷了哪些文件（相对路径列表）。刷完顺手重新印一遍。
    """
    号 = (模块号调用方 or "").strip()
    if 号 not in 写模块白名单:
        raise 轴错误(
            "模块号 %s 没有刷视图的权限；视图只许 land（AX-LAND-001）和视图跟随（AX-FLSH-001）刷" % (号 or "（空）")
        )
    刷的 = []
    正本天 = 天数目录(cwd)
    视图天 = 视图天数目录(cwd)
    os.makedirs(视图天, exist_ok=True)
    有名 = set()
    for 源 in _目录下当天文件(正本天):
        名 = os.path.basename(源)
        有名.add(名)
        目标 = os.path.join(视图天, 名)
        _清只读(目标)
        _原子写(目标, _读文本(源))
        _置只读(目标)
        刷的.append(_相对(cwd, 目标))
    # 正本没有了的天文件，视图里别留着当第二份数据（只删长得像天文件名的）
    for 目标 in _目录下当天文件(视图天):
        名 = os.path.basename(目标)
        if 名 in 有名 or not 天文件名.match(名):
            continue
        _清只读(目标)
        try:
            os.remove(目标)
            刷的.append("删 " + _相对(cwd, 目标))
        except OSError:
            pass
    源 = 汇总文件(cwd)
    if os.path.isfile(源):
        目标 = 视图汇总(cwd)
        _清只读(目标)
        _原子写(目标, _读文本(源))
        _置只读(目标)
        刷的.append(_相对(cwd, 目标))
    印(cwd)
    return 刷的


def 视图差异(cwd):
    """视图和正本对不对得上；返回问题列表，空列表表示一致。"""
    差异 = []
    正本天 = 天数目录(cwd)
    视图天 = 视图天数目录(cwd)
    正本名 = {}
    for 源 in _目录下当天文件(正本天):
        正本名[os.path.basename(源)] = 源
    视图名 = {}
    for 目标 in _目录下当天文件(视图天):
        视图名[os.path.basename(目标)] = 目标
    for 名, 源 in sorted(正本名.items()):
        if 名 not in 视图名:
            差异.append("「%s」正本有、视图没刷" % _显示(os.path.join("记忆", "轴", 名)))
            continue
        if _sha1(源) != _sha1(视图名[名]):
            差异.append("「%s」视图和正本对不上（差 %d 字节）"
                    % (_显示(os.path.join("记忆", "轴", 名)),
                       os.path.getsize(源) - os.path.getsize(视图名[名])))
    for 名 in sorted(视图名):
        if 名 not in 正本名:
            差异.append("「%s」视图多出来、正本没有" % _显示(os.path.join("记忆", "轴", 名)))
    if os.path.isfile(汇总文件(cwd)) and os.path.isfile(视图汇总(cwd)):
        if _sha1(汇总文件(cwd)) != _sha1(视图汇总(cwd)):
            差异.append("「记忆\\轴.md」视图和正本对不上")
    elif os.path.isfile(汇总文件(cwd)) and not os.path.isfile(视图汇总(cwd)):
        差异.append("「记忆\\轴.md」正本有、视图没刷")
    return 差异


def 玻璃路径(cwd):
    """贴在轴上的那层玻璃：正本不许印批号，批过的那一笔记在这里（一行一条 JSON）。"""
    return os.path.join(cwd, ".dsh-switchman", "axis", "玻璃.jsonl")


_改动模块 = {"m": None}


def _刷改动清单(cwd, 天):
    """每一天的轴旁边立一份「这一天改过哪些笔」，永久保留（木木 2026-11-11 06:01 定）。

    那一份是派生件：源头还是这层玻璃，撕了能重生成。所以这里写失败绝不影响记玻璃本身——
    记玻璃是正事，刷清单是顺手，顺手的事不许把正事带崩。
    """
    try:
        import importlib.util
        if _改动模块["m"] is None:
            # 2026-11-14 02:17：原来问的是 cwd\.dsh-switchman\run\改动清单.py（V2 线上那份）。
            # 这一份现在是写轴自己的邻居，跟 轴模块.py 住同一格，问 __file__ 就够了。
            p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "改动清单.py")
            spec = importlib.util.spec_from_file_location("_改动清单", p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            _改动模块["m"] = m
        # 2026-11-14 02:19：它说的话也进这一趟同一个缓冲区（木木定的一个口）。
        _改动模块["m"]._说口 = _说口
        _改动模块["m"].生成(天)
    except Exception:
        pass


def 记一笔(cwd, 天, 段, 批号, 类型, 原行, 新行, 原话="", 谁=""):
    """往玻璃上记一笔：改前什么样子、改后是哪一行、谁改的、什么时候、凭哪张批号。

    正本那行自带批号（戴批号），玻璃是贴在轴上的二次图形：撕了轴照样读（2026-11-09 03:53 木木定）。"""
    条 = {
        "天": str(天 or ""),
        "段": str(段 or ""),
        "批号": str(批号 or ""),
        "类型": str(类型 or ""),
        "谁": str(谁 or ""),
        "原行": str(原行 or ""),
        "新行": str(新行 or ""),
        "原话": str(原话 or ""),
        "记于": _现在(),
    }
    path = 玻璃路径(cwd)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(条, ensure_ascii=False) + "\n")
    _刷改动清单(cwd, 条["天"])
    return 条


def 读玻璃(cwd, 天=None):
    """读玻璃上的条目；给了天就只留那一天的。"""
    path = 玻璃路径(cwd)
    if not os.path.isfile(path):
        return []
    条们 = []
    for ln in _读文本(path).splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            条 = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(条, dict):
            continue
        if 天 and str(条.get("天") or "") != str(天):
            continue
        条们.append(条)
    return 条们


def 玻璃标记(条):
    """玻璃上一笔给人看的短标记，形如〔补·A20261109-033813-c4f0〕。"""
    类型 = str(条.get("类型") or "").strip() or "改"
    批号 = str(条.get("批号") or "").strip()
    return "〔%s%s〕" % (类型, "·" + 批号 if 批号 else "")


def 去号(行):
    """段头号（2026-11-12 起 `- E 06:10:17-…`）→ `- 06:10:17-…`；没号的原样返回。"""
    return re.sub(r"^(-[ \t]+)[A-Za-z]{1,2}[ \t]+", r"\1", 行)


def 带玻璃(cwd, text, 天=None):
    """把玻璃叠在轴行上显示（只改显示，不碰正本）。"""
    条们 = 读玻璃(cwd, 天)
    if not 条们:
        return text
    按段 = {}
    for 条 in 条们:
        按段.setdefault(str(条.get("段") or ""), []).append(条)
    out = []
    for 行 in str(text or "").splitlines():
        标 = []
        for 段, 组 in 按段.items():
            if 段 and 去号(行).startswith("- " + 段):
                标.extend(玻璃标记(条) for 条 in 组)
        out.append(行 + ("  " + "".join(标) if 标 else ""))
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def 找行(text, start):
    """给一个 HH:MM:SS 起点，返回那一行；没有返回 None。"""
    起点 = str(start or "").strip()
    if not 起点:
        return None
    模式 = re.compile(r"(?<!\d)" + re.escape(起点) + r"(?!\d)")
    for 行 in str(text or "").splitlines():
        if 模式.search(行):
            return 行
    return None
