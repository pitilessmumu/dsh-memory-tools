# -*- coding: utf-8 -*-
"""交接请求（副本改造版）：手动/提前压缩的凭据，插件 host 只读它。

跟生产版的区别（2026-12-05，提前压缩四轮定稿）：
  · 状态从「待压缩」一把梭改成四态：准备中 → 待压缩 → 压缩中 → 已结；
    初建只到「准备中」，四样齐了、逐项读回通过才封存成「待压缩」。
  · 同 requestId 可以逐项补齐（`补`），不换号、不重发完整作业单。
  · 记 `来源`（用户意图 / 水位）和 `触发`（原始的、可核的消息或命令引用）；
    来源只是标签，证据是触发那条引用，不许模型自填冒充。
  · 拒绝规则不再拿「状态在跑」一刀切：同号补齐放行，跨号且旧请求未结才拒。

    python 交接请求.py 写 --段 2026-12-04|02:38 --起点 <毫秒> --会话 <id> --来源 用户意图 [--触发 <引用>] [--强制]
    python 交接请求.py 补 --requestId <id> --名 轴|接力|清单|针单 --快照 <路径> [--证据 <json>]
    python 交接请求.py 封存 --requestId <id>
    python 交接请求.py 读
    python 交接请求.py 清

退出码：0 成 / 1 读写失败或状态不对 / 2 参数不对。
只写 state\\交接请求.json 这一个文件。
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid

状态路 = os.path.join(os.getcwd(), ".dsh-switchman", "state", "交接请求.json")
尝试路 = os.path.join(os.getcwd(), ".dsh-switchman", "state", "压缩尝试.jsonl")
四样名 = ("轴", "接力", "清单", "针单")
未结 = ("准备中", "待压缩", "压缩中", "已调用成功", "待核")

用法 = ("用法：\n"
        "  写   --段 <天|段> --起点 <毫秒> --会话 <id> --来源 <用户意图|水位> [--触发 <引用>] [--强制]\n"
        "  补   --requestId <id> --名 轴|接力|清单|针单 --快照 <路径> [--证据 <json>]\n"
        "  封存 --requestId <id>\n"
        "  发布 --requestId <id> --版本 <期望版本> --字段 <json>   （host 唯一的状态更新入口）\n"
        "  核   --requestId <id> [--cwd <工作区>]                   （问一次本段事实口：目标段被切过没有）\n"
        "  迁出 --requestId <32位> --原因 迁出|人工放弃 --说明 <话> [--版本 N] [--原sha <sha>]\n"
        "  读 / 清\n")


def 停(码, 话):
    print(话)
    raise SystemExit(码)


def 毫秒():
    return int(time.time() * 1000)


def 显示(路):
    try:
        return os.path.relpath(路, os.getcwd())
    except Exception:
        return 路


def 读文(路):
    try:
        with open(路, "r", encoding="utf-8") as f:
            return f.read(), None
    except FileNotFoundError:
        return None, "不在"
    except OSError as e:
        return None, "读不动（%s）" % e


def 解(文):
    try:
        o = json.loads(文)
    except Exception:
        return None
    return o if isinstance(o, dict) else None


def 落盘(路, 内容):
    os.makedirs(os.path.dirname(路), exist_ok=True)
    tmp = 路 + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(内容, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, 路)


class 写锁:
    """按请求文件的写锁：读-改-写期间独占，最多等 3 秒。

    第 16 轮外审改：不用 O_EXCL 锁文件——那样进程被强杀会留下死锁，只能等超时。
    改用操作系统级文件锁（Windows msvcrt / POSIX flock），进程退出由内核自动释放；
    锁父目录先建好，首次取锁不在 os.open 上炸。
    """

    路 = 状态路 + ".lock"

    def __enter__(self):
        os.makedirs(os.path.dirname(self.路), exist_ok=True)
        self.f = open(self.路, "a+b")
        # msvcrt 锁的是「当前位置起 1 字节」，空文件先垫一字节。
        self.f.seek(0, os.SEEK_END)
        if self.f.tell() == 0:
            self.f.write(b"x")
            self.f.flush()
        for _ in range(30):
            try:
                self.f.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                time.sleep(0.1)
        raise TimeoutError("有人正在写交接请求（锁 %s），等 3 秒没拿到" % 显示(self.路))

    def __exit__(self, *a):
        try:
            self.f.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            self.f.close()
        except Exception:
            pass
        return False


def 拆段(文):
    部 = 文.split("|")
    if len(部) != 2:
        return None
    天, 段 = 部[0].strip(), 部[1].strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", 天):
        return None
    if not re.fullmatch(r"\d{2}:\d{2}", 段):
        return None
    return 天, 段


def 取现():
    """读现有凭据：没有给 (None, None)，读坏给 (None, 原因)。"""
    文, 错 = 读文(状态路)
    if 文 is None:
        return None, (None if 错 == "不在" else "读不动 %s：%s" % (显示(状态路), 错))
    现 = 解(文)
    if 现 is None:
        return None, "旧凭据不是 JSON：%s" % 显示(状态路)
    return 现, None


def 读尝试行():
    """读尝试账（压缩尝试.jsonl）。坏行跳过，读不动就交回空表——裁决宁少不多。"""
    rows = []
    try:
        with open(尝试路, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except (FileNotFoundError, OSError):
        return rows
    return rows


def 账体检():
    """迁出前先给尝试账做个体检：读不动、有坏行，一律不许当成「没有在途」。

    2026-12-07 龙娘复审 B：原来 读尝试行() 把坏行跳过、把读不动吞成空表，
    迁出就直接删活动位——「分不清」被当成了「没有」。返回 (可读, 说明)：
      · 文件不存在 → 可读，但说明里写清「不能据此断定从未调用」（她点的 A 那条）；
      · 读不动 / 有坏行 → 不可读，迁出必须拒。
    """
    if not os.path.exists(尝试路):
        return True, "没有尝试账：不能据此断定从未调用过压缩"
    坏 = 0
    try:
        with open(尝试路, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    if not isinstance(json.loads(line), dict):
                        坏 += 1
                except Exception:
                    坏 += 1
    except OSError as e:
        return False, "尝试账读不动：%s" % e
    if 坏:
        return False, "尝试账里有 %d 行解析不了：分不清还有没有在途命令" % 坏
    return True, ""


def 账分类(号):
    """把这一笔请求的尝试账分成三类：调过的命令、回来的命令、还没回来的命令。

    第 18 轮复审反例2 的教训：「有结果行」不等于「证实没提交」——
    第一调用返回 connection lost 也会落一行结果，可日志里可能已经提交了。
    所以这里只回答「调没调、回没回」，提交与否一律交 `压缩尝试对账.py` 判。
    """
    调 = {}
    结 = set()
    for row in 读尝试行():
        if str(row.get("requestId") or "") != str(号):
            continue
        命令 = str(row.get("命令") or "")
        if 命令 == "":
            continue
        阶段 = str(row.get("阶段") or "")
        if 阶段 == "调压缩":
            调[命令] = row.get("at")
        elif 阶段 == "结果":
            结.add(命令)
    return {
        "调过": sorted(调),
        "回来": sorted(结),
        "在途": sorted(c for c in 调 if c not in 结),
    }


def 对账一笔(号, cwd, 会话根=None):
    """调既有对账入口（同目录 压缩尝试对账.py --机 --只 <号>），拿一行 JSON。

    只问一笔、只读不写。对账给「已证实成功」才叫有提交证据；其余（含读不到日志、
    绑定不足、绑冲突）一律当未确认——宁可不结，也不拿段窗冒充提交。
    """
    脚本 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "压缩尝试对账.py")
    if not os.path.isfile(脚本):
        return {"ok": False, "错": "压缩尝试对账.py 不在"}
    参 = [sys.executable, "-X", "utf8", 脚本, "--机", "--只", 号]
    if 会话根:
        参 += ["--会话根", 会话根]
    try:
        r = subprocess.run(参, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "错": "对账起不来：%s: %s" % (type(e).__name__, e)}
    for line in reversed((r.stdout or "").strip().split("\n")):
        try:
            o = json.loads(line)
        except Exception:
            continue
        if isinstance(o, dict):
            return o
    return {"ok": False, "错": ((r.stdout or "") + (r.stderr or "")).strip()[:300] or "对账没输出"}


def 问钟段(cwd, 壳, 已定起, 依赖根=None, 会话根=None):
    """创建入口自己问本段事实口（同目录 钟段.py）。回 JSON 对象；出口不在回 None。

    第 12 轮外审：来源不能由调用方自报「钟本段」——必须真问一次，
    拿 window.起 当规范起，并把 status/window/evidence 留作凭据。
    """
    钟路 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "钟段.py")
    if not os.path.isfile(钟路):
        return None
    参 = [sys.executable, "-X", "utf8", 钟路, "--cwd", cwd, "--壳", 壳,
          "--已定起", str(已定起)]
    if 依赖根:
        参 += ["--依赖根", 依赖根]
    if 会话根:
        参 += ["--会话根", 会话根]
    r = subprocess.run(参, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return {"ok": False, "错": ((r.stdout or "") + (r.stderr or "")).strip()[:300]}
    try:
        return json.loads(((r.stdout or "").strip().split("\n") or [""])[-1])
    except Exception:
        return {"ok": False, "错": "钟段输出不是 JSON"}


def 快照(名, 路):
    """算一份快照；文件不在或读不动就停。"""
    真路 = os.path.abspath(路)
    try:
        with open(真路, "rb") as f:
            文 = f.read()
    except FileNotFoundError:
        停(1, "%s 的快照找不到：%s" % (名, 路))
    except OSError as e:
        停(1, "%s 的快照读不动：%s（%s）" % (名, 路, e))
    return {"路径": 路, "sha256": hashlib.sha256(文).hexdigest(),
            "字节": len(文), "改于": int(os.path.getmtime(真路) * 1000)}


def 量快照(路):
    """不抛的量快照：文件不在或读不动回 None（封存时逐项复核用）。"""
    try:
        with open(os.path.abspath(路), "rb") as f:
            文 = f.read()
        return {"sha256": hashlib.sha256(文).hexdigest(), "字节": len(文)}
    except OSError:
        return None


def 解析(参, 要, 可多=False):
    """把 --k v 收成 dict；可多时同名收列表。"""
    值 = {}
    i = 0
    while i < len(参):
        a = 参[i]
        if a == "--强制":
            值["--强制"] = True
            i += 1
            continue
        if a not in 要:
            停(2, "参数不对：认不得 %s" % a)
        if i + 1 >= len(参):
            停(2, "参数不对：%s 后面没跟值" % a)
        if a in 值 and not 可多:
            停(2, "参数不对：%s 写了两遍" % a)
        if 可多:
            值.setdefault(a, []).append(参[i + 1])
        else:
            值[a] = 参[i + 1]
        i += 2
    return 值


def 写(参):
    值 = 解析(参, ("--段", "--起点", "--会话", "--来源", "--触发", "--四样", "--四样快照",
                   "--规范起", "--cwd", "--依赖根", "--会话根"),
             可多=True)
    if "--段" not in 值:
        停(2, "参数不对：缺 --段 2026-12-04|02:38")
    if "--起点" not in 值:
        停(2, "参数不对：缺 --起点 <毫秒整数>")
    if "--会话" not in 值:
        停(2, "参数不对：缺 --会话 <完整会话号>")
    if "--来源" not in 值:
        停(2, "参数不对：缺 --来源 用户意图|水位")
    目标段 = 拆段(值["--段"][0])
    if 目标段 is None:
        停(2, "参数不对：--段 要写成 2026-12-04|02:38")
    try:
        起点 = int(值["--起点"][0].strip())
    except ValueError:
        停(2, "参数不对：--起点 要毫秒整数")
    if 起点 <= 0:
        停(2, "参数不对：--起点 要正数毫秒")
    会话 = 值["--会话"][0].strip()
    if not 会话:
        停(2, "参数不对：--会话 是空的")
    来源 = 值["--来源"][0].strip()
    if 来源 not in ("用户意图", "水位"):
        停(2, "参数不对：--来源 只能是 用户意图 或 水位")
    触发 = (值.get("--触发") or [""])[0].strip()
    if 来源 == "用户意图" and not 触发:
        停(2, "参数不对：来源是用户意图时必须给 --触发（原始消息或命令引用），标签不算证据")

    # 第 12 轮外审：来源不能由调用方自报。创建入口自己去问本段事实口，
    # 只有「已认 + window.起 == --起点」才建；认不回、读不到、目标不成立一律可恢复失败，
    # 绝不改成另一段。--规范起 只保留作旧调用方的显式意图核对，不再当权威。
    起点来源 = ""
    钟证 = 问钟段((值.get("--cwd") or [os.getcwd()])[0], 会话, 起点,
                 依赖根=(值.get("--依赖根") or [None])[0],
                 会话根=(值.get("--会话根") or [None])[0])
    if 钟证 is None:
        停(1, "钟段出口不可用（同目录找不到 钟段.py）：初建立不起来——不拿调用方给的起点当权威")
    if 钟证.get("ok") is not True:
        停(1, "钟本段口读不出来：%s" % (钟证.get("错") or "没有 ok"))
    事实态 = (钟证.get("status") or {}).get("状态")
    if 事实态 != "已认":
        停(1, "钟本段口说这段现在是「%s」，不是已认：初建不许建，也不许改成别的段" % 事实态)
    窗起 = (钟证.get("window") or {}).get("起")
    if 窗起 != 起点:
        停(1, "钟本段口的规范起是 %r，--起点 给的是 %r：对不上就不建" % (窗起, 起点))
    起点来源 = "钟本段"

    四样 = {}
    四样路 = (值.get("--四样") or [None])[0]
    if 四样路:
        四文, 四错 = 读文(四样路)
        if 四文 is None:
            停(1, "读不到四样：%s（%s）" % (四样路, 四错))
        四样 = 解(四文)
        if 四样 is None:
            停(2, "参数不对：四样不是 JSON 对象：%s" % 四样路)

    快照们 = {}
    for 项 in 值.get("--四样快照") or []:
        if "=" not in 项:
            停(2, "参数不对：--四样快照 要写成 名=路径：%s" % 项)
        名, 路 = 项.split("=", 1)
        名, 路 = 名.strip(), 路.strip()
        if not 名 or not 路:
            停(2, "参数不对：--四样快照 名或路径是空的：%s" % 项)
        快照们[名] = 快照(名, 路)
    if 快照们:
        四样 = {**四样, "快照": 快照们}

    现, 坏 = 取现()
    if 坏:
        停(1, 坏)
    强制 = bool(值.get("--强制"))
    if 现 and 现.get("状态") in 未结 and not 强制:
        停(1, "已经有一份没结的请求：requestId %s 状态「%s」写于 %s。要开新的先 `封存`/`清`，"
              "或加 --强制 覆盖" % (现.get("requestId") or "没写", 现.get("状态"), 现.get("写于")))

    内容 = {
        "版本": 1,
        "requestId": uuid.uuid4().hex,
        "会话": 会话,
        "目标段": {"天": 目标段[0], "段": 目标段[1]},
        "目标起点毫秒": 起点,
        "起点来源": 起点来源,
        # 第 13 轮外审：不能只记「钟本段」三个字——把这次凭什么认这一段的证据一起存档，
        # 事后能追查询时刻、规范 window、读状态和界源。
        "钟证": {
            "window": 钟证.get("window"),
            "status": 钟证.get("status"),
            "evidence": 钟证.get("evidence"),
            "查询": 钟证.get("查询"),
        },
        "来源": 来源,
        "触发": 触发,
        # 2026-12-11 01:40（龙娘裁定）：业务契约按**显式模式**字段选，不靠「已补是不是空」去猜。
        # 写出来的凭据一律是「提前触发」；「封存」只由封存那一步打上。
        # host 见到模式缺失或坏类型，一律按「封存」从严处理，不自动洗成新模式。
        "模式": "提前",
        "四样": 四样,
        "已补": {},
        "状态": "准备中",
        "写于": 毫秒(),
        "尝试": [],
    }
    # 强制覆盖：旧请求整份留进 历史，并标明这是人工放弃，不是「已证实提交」。
    if 现 and 现.get("状态") in 未结 and 强制:
        内容["历史"] = [{"旧请求": 现, "放弃于": 毫秒(),
                        "放弃说明": "--强制 人工放弃，未经三证，不算成功"}]
    try:
        落盘(状态路, 内容)
    except OSError as e:
        停(1, "写不进去 %s：%s" % (显示(状态路), e))
    print("已写（准备中）：requestId %s，段 %s|%s，起点 %d，来源 %s"
          % (内容["requestId"], 目标段[0], 目标段[1], 起点, 来源))


def 补(参):
    值 = 解析(参, ("--requestId", "--名", "--快照", "--证据", "--版本"))
    for k in ("--requestId", "--名", "--快照"):
        if k not in 值:
            停(2, "参数不对：缺 %s" % k)
    号 = 值["--requestId"].strip()
    名 = 值["--名"].strip()
    if 名 not in 四样名:
        停(2, "参数不对：--名 只能是 %s" % "、".join(四样名))
    现, 坏 = 取现()
    if 坏:
        停(1, 坏)
    if 现 is None:
        停(1, "没有交接请求：%s" % 显示(状态路))
    if 现.get("requestId") != 号:
        停(1, "requestId 对不上：盘上是 %s，你给的是 %s。同号才能补，不换号"
              % (现.get("requestId") or "没写", 号))
    版本 = 值.get("--版本")
    if 版本 is not None:
        try:
            版 = int(str(版本).strip())
        except ValueError:
            停(2, "参数不对：--版本 要整数")
        if 版 != int(现.get("版本") or 0):
            停(1, "版本对不上：盘上 %s，你给 %s（重读再补，别拿旧版本盖新版本）"
                % (现.get("版本"), 版))
    状态 = 现.get("状态")
    # 2026-12-05 外审洞6：封存后发现缺项也要能补——补完退回「准备中」重新封存，
    # 不许「封存了就再也补不了」把整条链卡死。
    if 状态 not in ("准备中", "待压缩"):
        停(1, "现在状态是「%s」，只有「准备中」和「待压缩」能补" % 状态)
    快 = 快照(名, 值["--快照"])
    # 洞1：空文件不算交过。sha256 相等不能证明内容有用，字节数为 0 的直接拒。
    if 快["字节"] <= 0:
        停(1, "%s 的快照是空文件（0 字节），空文件不算交过：%s" % (名, 值["--快照"]))
    现.setdefault("已补", {})[名] = {
        "快照": 快,
        "证据": (值.get("--证据") or "").strip(),
        "补于": 毫秒(),
    }
    if 状态 == "待压缩":
        现["状态"] = "准备中"
        现["退回于"] = 毫秒()
        现["退回因"] = "封存后又补了 %s，材料变了要重新封存" % 名
    # 第 12 轮外审：每次成功变更都要递增版本（补项、退回准备中都算），
    # 否则 host 的旧回调只比 requestId 就会认错版本。
    现["版本"] = int(现.get("版本") or 0) + 1
    try:
        落盘(状态路, 现)
    except OSError as e:
        停(1, "写不进去 %s：%s" % (显示(状态路), e))
    还缺 = [x for x in 四样名 if x not in (现.get("已补") or {})]
    print("已补：%s；还缺 %s" % (名, "、".join(还缺) if 还缺 else "无（可以封存）"))


def 封存(参):
    值 = 解析(参, ("--requestId", "--版本"))
    if "--requestId" not in 值:
        停(2, "参数不对：缺 --requestId")
    号 = 值["--requestId"].strip()
    现, 坏 = 取现()
    if 坏:
        停(1, 坏)
    if 现 is None:
        停(1, "没有交接请求：%s" % 显示(状态路))
    if 现.get("requestId") != 号:
        停(1, "requestId 对不上：盘上是 %s" % (现.get("requestId") or "没写"))
    版本 = 值.get("--版本")
    if 版本 is not None:
        try:
            版 = int(str(版本).strip())
        except ValueError:
            停(2, "参数不对：--版本 要整数")
        if 版 != int(现.get("版本") or 0):
            停(1, "版本对不上：盘上 %s，你给 %s（重读再封存）" % (现.get("版本"), 版))
    if 现.get("状态") != "准备中":
        停(1, "现在状态是「%s」，只有「准备中」能封存" % 现.get("状态"))
    已补 = 现.get("已补") or {}
    缺 = [x for x in 四样名 if x not in 已补]
    if 缺:
        停(1, "还缺 %s，四样不齐不许封存（也就不许压）" % "、".join(缺))
    # 洞1：封存前逐项重算快照——补的时候报的那一份，跟封存这一刻盘上的必须同一份。
    # 空文件、补过之后又改过、文件被删，三种都不许封存；已经到待压缩的退回准备中。
    for 名 in 四样名:
        记 = (已补.get(名) or {}).get("快照") or {}
        现量 = 量快照(记.get("路径") or "")
        if 现量 is None:
            现["状态"] = "准备中"
            现["退回因"] = "%s 的快照文件现在读不到（%s），退回准备中" % (名, 记.get("路径"))
            落盘(状态路, 现)
            停(1, 现["退回因"])
        if 现量["字节"] <= 0:
            现["状态"] = "准备中"
            现["退回因"] = "%s 是空文件，空文件不算交过，退回准备中" % 名
            落盘(状态路, 现)
            停(1, 现["退回因"])
        if 现量["sha256"] != 记.get("sha256"):
            现["状态"] = "准备中"
            现["退回因"] = ("%s 在补之后变过：补时 %s，现在 %s——退回准备中，重新补"
                            % (名, str(记.get("sha256"))[:12], 现量["sha256"][:12]))
            落盘(状态路, 现)
            停(1, 现["退回因"])
    现["状态"] = "待压缩"
    现["模式"] = "封存"  # 走过逐项复核这条路，才叫封存模式
    现["封存于"] = 毫秒()
    现["版本"] = int(现.get("版本") or 1) + 1
    try:
        落盘(状态路, 现)
    except OSError as e:
        停(1, "写不进去 %s：%s" % (显示(状态路), e))
    print("已封存：requestId %s（四样齐，状态 待压缩）" % 号)


def 读(参):
    if 参:
        停(2, "参数不对：读 不带参数")
    文, 错 = 读文(状态路)
    if 文 is None:
        if 错 == "不在":
            停(1, "没有交接请求：%s" % 显示(状态路))
        停(1, "读不动 %s：%s" % (显示(状态路), 错))
    if 解(文) is None:
        停(1, "交接请求不是 JSON：%s" % 显示(状态路))
    sys.stdout.write(文 if 文.endswith("\n") else 文 + "\n")


def 清(参):
    if 参:
        停(2, "参数不对：清 不带参数")
    现, 坏 = 取现()
    if 坏:
        停(1, 坏)
    if 现 is None:
        停(1, "没有交接请求：%s" % 显示(状态路))
    旧 = 现.get("状态")
    现["状态"] = "已结"
    try:
        落盘(状态路, 现)
    except OSError as e:
        停(1, "写不进去 %s：%s" % (显示(状态路), e))
    print("已结：requestId %s（原状态 %s）" % (现.get("requestId") or "没写", 旧 or "没写"))


def 发布(参):
    """host 唯一的状态更新入口：锁内重读、比 requestId+预期版本、合并字段、版本+1。

    第 17 轮外审：host 不再直接 readTextIfAny→writeFileSync，改调这里。
    输出一行 JSON：{"ok":true,"版本":N} 或 {"ok":false,"类":"版本冲突|写失败","错":"…"}。
    """
    值 = 解析(参, ("--requestId", "--版本", "--字段"))
    if "--requestId" not in 值 or "--版本" not in 值:
        sys.stdout.write(json.dumps({"ok": False, "类": "参数", "错": "缺 --requestId 或 --版本"},
                                    ensure_ascii=False) + "\n")
        return 2
    号 = 值["--requestId"].strip()
    try:
        期望 = int(str(值["--版本"]).strip())
    except ValueError:
        sys.stdout.write(json.dumps({"ok": False, "类": "参数", "错": "--版本 要整数"},
                                    ensure_ascii=False) + "\n")
        return 2
    补丁 = {}
    if 值.get("--字段"):
        try:
            补丁 = json.loads(值["--字段"])
        except Exception:
            sys.stdout.write(json.dumps({"ok": False, "类": "参数", "错": "--字段 不是 JSON"},
                                        ensure_ascii=False) + "\n")
            return 2
        if not isinstance(补丁, dict):
            sys.stdout.write(json.dumps({"ok": False, "类": "参数", "错": "--字段 要是对象"},
                                        ensure_ascii=False) + "\n")
            return 2
    现, 坏 = 取现()
    if 坏 or 现 is None:
        sys.stdout.write(json.dumps({"ok": False, "类": "写失败", "错": 坏 or "没有请求"},
                                    ensure_ascii=False) + "\n")
        return 1
    if 现.get("requestId") != 号:
        sys.stdout.write(json.dumps({"ok": False, "类": "版本冲突", "错": "requestId 对不上",
                                    "盘上": 现.get("requestId")}, ensure_ascii=False) + "\n")
        return 1
    if int(现.get("版本") or 0) != 期望:
        sys.stdout.write(json.dumps({"ok": False, "类": "版本冲突",
                                    "错": "盘上 %s，你给 %s" % (现.get("版本"), 期望),
                                    "盘上": 现.get("版本")}, ensure_ascii=False) + "\n")
        return 1
    现.update(补丁)
    现["版本"] = 期望 + 1
    现["发布于"] = 毫秒()
    try:
        落盘(状态路, 现)
    except OSError as e:
        sys.stdout.write(json.dumps({"ok": False, "类": "写失败", "错": str(e)},
                                    ensure_ascii=False) + "\n")
        return 1
    sys.stdout.write(json.dumps({"ok": True, "版本": 现["版本"]}, ensure_ascii=False) + "\n")
    return 0


def 迁出(参):
    """把活动位的旧请求迁出去：原件字节原样归档 + 旁注 meta，再把活动位拿走。

    A/B 两条路共用这一条：A 是「迁出」、B 是「人工放弃」，区别只在原因与说明。
    谁也不改状态、不写已结——迁出之后活动位是「没有请求」，不是「已结」。
    必须在共享写锁里调（main 已经罩住了）。
    """
    值 = 解析(参, ("--requestId", "--原因", "--说明", "--版本", "--原sha"))
    号 = (值.get("--requestId") or "").strip()
    if not re.fullmatch(r"[0-9a-f]{32}", 号):
        停(2, "--requestId 要完整 32 位小写 hex：%r" % 号)
    原因 = (值.get("--原因") or "").strip()
    if 原因 not in ("迁出", "人工放弃"):
        停(2, "--原因 只能是 迁出 / 人工放弃：%r" % 原因)
    说明 = (值.get("--说明") or "").strip()
    if 说明 == "":
        停(2, "--说明 必填：写清未确认原因与审计引用")
    现, 坏 = 取现()
    if 坏 or 现 is None:
        停(1, 坏 or "活动位没有请求，没得迁")
    if 现.get("requestId") != 号:
        停(1, "requestId 对不上：盘上 %s，你给 %s" % (现.get("requestId"), 号))
    # 迁出不是取消：压缩中/待核、或者账里还有没回来的调用，一律拒迁，
    # 让它走既有对账/恢复；人工放弃说明也不能代替「停掉真实调用」。
    if str(现.get("状态") or "") in ("压缩中", "待核"):
        停(1, "状态「%s」不许迁：先走对账/恢复（迁出不是取消）" % 现.get("状态"))
    在途 = 账分类(号)["在途"]
    if 在途:
        停(1, "尝试账里还有在途命令 %s：等它回来或走对账（迁出不是取消）" % "、".join(在途))
    # 2026-12-07 龙娘复审 B：账读不动 / 有坏行时，「在途为空」什么都不证明——
    # 不许拿它当「没有在途」去删活动位。
    账可读, 账话 = 账体检()
    if not 账可读:
        停(1, "%s——分不清有没有在途，不许迁（活动位没动）" % 账话)
    if 账话:
        print(账话, file=sys.stderr)
    try:
        with open(状态路, "rb") as f:
            原 = f.read()
    except OSError as e:
        停(1, "原件读不动：%s" % e)
    原sha = hashlib.sha256(原).hexdigest()
    期版 = 值.get("--版本")
    if 期版 is not None:
        try:
            if int(str(期版).strip()) != int(现.get("版本") or 0):
                停(1, "版本对不上：盘上 %s，你给 %s" % (现.get("版本"), 期版))
        except ValueError:
            停(2, "--版本 要整数")
    期望sha = (值.get("--原sha") or "").strip().lower()
    if 期望sha and 期望sha != 原sha:
        停(1, "原指纹对不上：盘上 %s…，你给 %s…" % (原sha[:16], 期望sha[:16]))
    归档夹 = os.path.join(os.path.dirname(状态路), "交接请求-归档")
    try:
        os.makedirs(归档夹, exist_ok=True)
        戳 = time.strftime("%Y%m%d-%H%M%S")
        基 = "%s-%s-%s" % (号, str(现.get("状态") or "?"), 戳)
        路 = None
        for i in range(100):
            试 = os.path.join(归档夹, "%s%s.json" % (基, "" if i == 0 else "-%d" % i))
            try:
                句柄 = open(试, "xb")  # 排他创建：同名绝不覆盖既有归档
            except FileExistsError:
                continue
            路 = 试
            break
        if 路 is None:
            停(1, "归档名撞满 100 次，没敢写（活动位没动）")
        with 句柄:
            句柄.write(原)
        with open(路, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != 原sha:
                停(1, "归档字节与原件不一致（活动位没动）")
        with open(路 + ".meta.json", "x", encoding="utf-8", newline="\n") as f:
            json.dump({
                "requestId": 号, "状态": 现.get("状态"), "版本": 现.get("版本"),
                "写于": 现.get("写于"), "原因": 原因, "说明": 说明,
                "原件sha256": 原sha, "原件字节": len(原),
                "迁出于": 毫秒(),
            }, f, ensure_ascii=False, indent=2)
            f.write("\n")
        # 删活动位之前两样都要核过：归档字节对了、旁注也写全了。
        with open(路 + ".meta.json", encoding="utf-8") as f:
            注 = json.load(f)
        if not isinstance(注, dict) or 注.get("原件sha256") != 原sha:
            停(1, "旁注没写全（活动位没动）")
        os.remove(状态路)
    except OSError as e:
        停(1, "迁出不完整：%s（活动位还在不在，请用 `读` 核）" % e)
    print("已迁出：%s → %s（原因 %s；活动位现在是空的）" % (显示(状态路), 显示(路), 原因))


def 核(参):
    """重启 / 结果不明之后的裁决口：只读，一个字都不改盘；改状态仍走 `发布`。

    第 18 轮复审（龙娘）打回后重写：**段窗不能代替三证**。
      · 段窗（window.止 有值）只能证明「按段表口径目标已跨界」，不能证明本次 attempt 成功——
        compaction/start 本身可能随后失败；反过来「止 是 null」也不能证明未发起：
        原调用可能尚在途、日志还没持久可见。
      · 所以判据分三层，缺一层就往下退：
        ① 在途：尝试账里「调压缩/在途」有、却没有任何「结果」行的命令 → 还在途，不许重投；
        ② 跨界：window 基础三项（壳一致、起==目标起、状态已认）都对，且 止 有值 → 目标已跨界；
        ③ 仍开：三项都对、止 是 null、且没有在途命令 → 才可以重新认领。
      · 拿不准就报拿不准，host 保持待核。
    输出一行 JSON：
      {"ok":true,"结论":"在途|已被切|仍开|拿不准","在途":[命令…],"窗起":…,"止":…,"目标起":…}
    退出码：0 拿到结论 / 1 问不到（凭据不在、钟段不可用、输出读不出）。
    """
    值 = 解析(参, ("--requestId", "--cwd", "--依赖根", "--会话根"))
    现, 坏 = 取现()
    if 坏 or 现 is None:
        sys.stdout.write(json.dumps({"ok": False, "类": "写失败", "错": 坏 or "没有请求"},
                                    ensure_ascii=False) + "\n")
        return 1
    号 = (值.get("--requestId") or "").strip()
    if 号 == "":
        号 = str(现.get("requestId") or "")
    elif 现.get("requestId") != 号:
        sys.stdout.write(json.dumps({"ok": False, "类": "版本冲突", "错": "requestId 对不上",
                                    "盘上": 现.get("requestId")}, ensure_ascii=False) + "\n")
        return 1
    try:
        起 = int(现.get("目标起点毫秒") or 0)
    except (TypeError, ValueError):
        起 = 0
    壳 = str(现.get("会话") or "")
    if 起 <= 0 or 壳 == "":
        sys.stdout.write(json.dumps({"ok": False, "类": "参数",
                                    "错": "凭据里没有目标起点毫秒或会话"}, ensure_ascii=False) + "\n")
        return 1
    账 = 账分类(号)
    在途 = 账["在途"]
    cwd = 值.get("--cwd") or os.getcwd()
    r = 问钟段(cwd, 壳, 起, 值.get("--依赖根"), 值.get("--会话根"))
    if not isinstance(r, dict) or r.get("ok") is not True:
        sys.stdout.write(json.dumps({"ok": False, "类": "问不到",
                                    "错": str((r or {}).get("错") or "钟段没给结论")[:300],
                                    "在途": 在途}, ensure_ascii=False) + "\n")
        return 1
    窗 = r.get("window") if isinstance(r.get("window"), dict) else {}
    态 = r.get("status") if isinstance(r.get("status"), dict) else {}
    窗起 = 窗.get("起")
    止 = 窗.get("止")
    整数起 = isinstance(窗起, int) and not isinstance(窗起, bool)
    整数止 = isinstance(止, int) and not isinstance(止, bool)
    # 基础三项与 目标仍开 同一口径：壳对得上、起严格等于目标起、状态已认。
    基础对 = (str(窗.get("壳") or "") == 壳 and 整数起 and 窗起 == 起
              and str(态.get("状态") or "") == "已认")
    对账 = None
    if len(账["回来"]) > 0:
        对账 = 对账一笔(号, cwd, 值.get("--会话根"))
    已证实 = (isinstance(对账, dict) and 对账.get("ok") is True
              and str(对账.get("结论") or "").startswith("已证实"))
    if 已证实:
        结论 = "已提交"
    elif len(在途) > 0:
        结论 = "在途"
    elif len(账["回来"]) > 0:
        # 有调用结果、但对账没证实：可能提交了但日志读不到、也可能真没提交。
        # 这一档**永远**不许按段窗自动退待压缩——这就是反例1（connection lost）那条。
        结论 = "未确认"
    elif not 基础对:
        结论 = "拿不准"
    elif 整数止 and 止 > 起:
        结论 = "已被切"
    else:
        结论 = "仍开"
    账摘 = None if not isinstance(对账, dict) else {
        "结论": 对账.get("结论"),
        "提交证据": 对账.get("提交证据"),
        "持久化": 对账.get("持久化"),
        "调用结果": 对账.get("调用结果"),
        "绑定": 对账.get("绑定"),
        "缺": 对账.get("缺"),
        "刀": 对账.get("刀"),
        "错": 对账.get("错"),
    }
    sys.stdout.write(json.dumps({"ok": True, "结论": 结论, "在途": 在途, "窗起": 窗起, "止": 止,
                                "目标起": 起, "状态": 态.get("状态"), "对账": 账摘,
                                "账": {"调过": 账["调过"], "回来": 账["回来"]}},
                                ensure_ascii=False, default=str) + "\n")
    return 0


def main(参):
    if not 参:
        print(用法)
        return 2
    命 = 参[0]
    余 = 参[1:]
    if 命 in ("-h", "--help", "help"):
        print(用法)
        return 0
    if 命 == "读":
        读(余)
        return 0
    if 命 == "核":
        return 核(余)
    if 命 not in ("写", "补", "封存", "清", "发布", "迁出"):
        print(用法)
        return 2
    # 第 12 轮外审：所有写路径罩在同一把锁里，锁内重读-比版本-再发布；
    # 并发的两个补项不会读到同一个版本各自 +1 再互相盖掉。
    try:
        with 写锁():
            if 命 == "写":
                写(余)
            elif 命 == "补":
                补(余)
            elif 命 == "封存":
                封存(余)
            elif 命 == "发布":
                return 发布(余)
            elif 命 == "迁出":
                return 迁出(余)
            else:
                清(余)
    except TimeoutError as e:
        # 第 18 轮（host 改走发布入口之后）：锁忙必须也是一行 JSON，
        # 否则 host 只能从退出码猜「写失败」，分不出「等一下再写」和「盘坏了」。
        if 命 == "发布":
            sys.stdout.write(json.dumps({"ok": False, "类": "锁忙", "错": str(e)},
                                        ensure_ascii=False) + "\n")
            return 1
        停(1, str(e))
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main(sys.argv[1:]))
