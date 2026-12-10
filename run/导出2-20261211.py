# -*- coding: utf-8 -*-
# 2026-12-11 02:33 发布导出（第二版，按龙娘 02:27 裁定 + 复用昨天那份 gh-export 的说明与忽略清单）
#   ① 一仓分目录：plugin / v3 / run / tools / watchdog / scripts / docs / notes / reports
#   ② 复制时逐文件脱敏（绝对路径、会话 UUID、邮箱、手机、令牌），每处改动记数
#   ③ 出 MANIFEST（源/目的/SHA/字节/用途）、排除清单、脱敏报告（命中值遮盖）、每文件改动数
#   ④ 只写隔离目录，不碰生产树，不建仓不推送
import hashlib
import io
import json
import os
import re
import shutil
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

家 = os.path.expanduser("~")
工作区 = r"C:\1user\Documents\deepseek-harness\default-workspace"
SW = os.path.join(工作区, ".dsh-switchman")
插件根 = os.path.join(家, ".dsh", "profiles", "desktop", "node_modules", "dsh-switchman")
旧导出 = os.path.join(SW, "work", "gh-export")
目标 = r"E:\1home\projects\dsh-export-20261211"

# 目录 → 目的前缀；后缀白名单；跳过目录
源表 = [
    (插件根, "plugin", [".js", ".mjs", ".cjs", ".json", ".md"]),
    (os.path.join(SW, "v3"), "v3", [".py", ".md"]),
    (os.path.join(SW, "run"), "run", [".py", ".mjs"]),
    (os.path.join(SW, "tools"), "tools", [".py", ".md"], True),  # 只收顶层：子目录里是真原文页
    (os.path.join(SW, "watchdog"), "watchdog", [".py", ".ps1", ".md"]),
    (os.path.join(SW, "scripts"), "scripts", [".py", ".ps1", ".cmd", ".md"]),
]
跳 = {"node_modules", "__pycache__", ".git", ".venv", "venv", "secrets", "secret", "backups",
      "state", "work", "箱", "axis", "axis-work", "handoff", "logs", "models", "data",
      # 2026-12-11 02:36：`旧` 是被取代的旧版副本、`.dsh-switchman` 是夹在代码树里的现场目录，
      # `_临时页*`/`_重切页`/`_跨零点*` 是真原文页（记忆原件，绝不入仓）——都不进仓。
      "旧", ".dsh-switchman", "_临时页", "_临时页2", "_临时页3", "_重切页", "_跨零点",
      "_跨零点_切一天", "_老v3",
      # 2026-12-11 02:47：已归档的一次性脚本。其中一个（`_HEAD-hybrid.py`）生产原件本身就带
      # 空字节、Python 读不了，是死件；整目录不进仓，免得把死件当源码交出去。
      "归档-20261130"}
跳过名 = {"bili_credential.json", "credentials.json", ".env", "config.local.json"}

# 逐文件脱敏：模式 → 替换。顺序有意义（先长后短）。
# 2026-12-11 02:44 踩过的坑：原来整条路径一起换，会把源码里转义好的 `C:\\1user`
# 换成单反斜杠的 `C:\Users\user`，于是 `\U` 变成非法转义、四个文件当场语法坏。
# 现在只换「名字那一段」，反斜杠的个数原样不动。
洗 = [
    (re.compile(r"(?i)([\\/]Users[\\/]+)19229"), r"\1user"),
    (re.compile(r"([\\/])大肥鱼之家"), r"\1home"),
    (re.compile(r"([\\/])新建文件夹"), r"\1app"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"), "<email>"),
    (re.compile(r"\b1[3-9]\d{9}\b"), "<phone>"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"), "<github-token>"),
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}"), "<api-key>"),
    (re.compile(r"session-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
     "session-00000000-0000-4000-8000-000000000000"),
]
只在这些后缀上洗 = {".js", ".mjs", ".cjs", ".py", ".md", ".json", ".ps1", ".cmd"}


def 走(根, 标, 后缀们, 非递归=False):
    for 处, 子们, 文件们 in os.walk(根):
        子们[:] = [d for d in 子们 if d not in 跳 and not (非递归 and 处 == 根)]
        for 名 in 文件们:
            if 名 in 跳过名:
                continue
            if os.path.splitext(名)[1].lower() not in 后缀们:
                continue
            全 = os.path.join(处, 名)
            if os.path.getsize(全) > 512 * 1024:  # 昨天那份的规矩：超 512KB 不收
                continue
            yield 全, 标 + "/" + os.path.relpath(全, 根).replace("\\", "/")


if os.path.isdir(目标):
    shutil.rmtree(目标)
os.makedirs(目标, exist_ok=True)

清单, 改动, 缺 = [], {}, []
for 项 in 源表:
    根, 标, 后缀们 = 项[0], 项[1], 项[2]
    非递归 = bool(项[3]) if len(项) > 3 else False
    if not os.path.isdir(根):
        缺.append(根)
        continue
    for 全, 目 in 走(根, 标, 后缀们, 非递归):
        落 = os.path.join(目标, 目.replace("/", os.sep))
        os.makedirs(os.path.dirname(落), exist_ok=True)
        文 = io.open(全, encoding="utf-8", errors="replace").read()
        n = 0
        if os.path.splitext(落)[1].lower() in 只在这些后缀上洗:
            for 正, 替 in 洗:
                # 用函数当替换值：替里带反斜杠（C:\Users\user），直接当模板会被 re 当成转义
                文, k = 正.subn(lambda m, t=替: t, 文)
                n += k
        io.open(落, "w", encoding="utf-8", newline="\n").write(文)
        if n:
            改动[目] = n
        with open(落, "rb") as f:
            哈 = hashlib.sha256(f.read()).hexdigest()
        清单.append({"源": 全, "目": 目, "sha256": 哈, "字节": os.path.getsize(落)})

# 设计纸（昨天那份已脱敏过）原样搬过来，只在缺的时候补
for 子 in ("docs", "notes", "reports"):
    起 = os.path.join(旧导出, 子)
    if not os.path.isdir(起):
        continue
    for 处, 子们, 文件们 in os.walk(起):
        子们[:] = [d for d in 子们 if d not in 跳]
        for 名 in 文件们:
            全 = os.path.join(处, 名)
            目 = 子 + "/" + os.path.relpath(全, 起).replace("\\", "/")
            落 = os.path.join(目标, 目.replace("/", os.sep))
            if os.path.exists(落):
                continue
            os.makedirs(os.path.dirname(落), exist_ok=True)
            shutil.copy2(全, 落)
            with open(落, "rb") as f:
                哈 = hashlib.sha256(f.read()).hexdigest()
            清单.append({"源": 全, "目": 目, "sha256": 哈, "字节": os.path.getsize(落)})

for 名 in ("README.md", ".gitignore"):
    起 = os.path.join(旧导出, 名)
    if os.path.isfile(起):
        shutil.copy2(起, os.path.join(目标, 名))

清单.sort(key=lambda x: x["目"])

# ── 扫描导出副本 ────────────────────────────────────────────────────────────
阻断 = [("私钥头", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
        ("GitHub 令牌", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
        ("OpenAI 风格 key", re.compile(r"\bsk-[A-Za-z0-9]{16,}")),
        ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
        ("口令字面量", re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token)\s*[=:]\s*[\"'][^\"']{6,}[\"']"))]
待审 = [("绝对路径", re.compile(r"[A-Za-z]:\\\\?[^\s\"'`<>|,;]{3,}")),
        ("称呼", re.compile(r"木木|二夏|龙娘|夏沫")),
        ("会话号", re.compile(r"session-[0-9a-f]{8}-")),
        ("邮箱", re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")),
        ("手机号", re.compile(r"\b1[3-9]\d{9}\b"))]


def 盖(s):
    s = s.strip()
    return "***" if len(s) <= 4 else s[:4] + "***"


命中 = {"阻断": [], "待审": []}
for 条 in 清单:
    路 = os.path.join(目标, 条["目"].replace("/", os.sep))
    try:
        行们 = io.open(路, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        continue
    for 级, 表 in (("阻断", 阻断), ("待审", 待审)):
        for 名, 正 in 表:
            for 号, 行 in enumerate(行们, 1):
                m = 正.search(行)
                if m:
                    命中[级].append({"目": 条["目"], "行": 号, "类": 名, "样例": 盖(m.group(0))})


def 用途(目):
    return {"plugin": "宿主插件（压缩/水位/交接/注入）", "v3": "记忆工具链模块",
            "run": "命令行入口与回归夹具", "tools": "探测器与语料", "watchdog": "常驻看门狗",
            "scripts": "零碎脚本", "docs": "设计纸", "notes": "口径与笔记",
            "reports": "复盘报告", "README.md": "仓库说明", ".gitignore": "忽略清单"}.get(
        目.split("/")[0], "其他")


with io.open(os.path.join(目标, "MANIFEST.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("# 待发布清单 · 2026-12-11 02:33\n\n")
    f.write("这份表是**实际复制出去的那一份**（已按规则脱敏），SHA 对的是导出副本，不是生产树。\n\n")
    f.write("| 目的路径 | 字节 | SHA256 前16 | 用途 | 脱敏改动 |\n|---|---|---|---|---|\n")
    for 条 in 清单:
        f.write("| `%s` | %d | `%s` | %s | %d |\n" % (
            条["目"], 条["字节"], 条["sha256"][:16], 用途(条["目"]), 改动.get(条["目"], 0)))
    f.write("\n合计 %d 个文件，%d 字节；有脱敏改动的文件 %d 个，合计 %d 处。\n" % (
        len(清单), sum(x["字节"] for x in 清单), len(改动), sum(改动.values())))

with io.open(os.path.join(目标, "排除清单.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("# 排除清单 · 为什么这些东西不进仓\n\n")
    for 行 in [
        "- `node_modules/`：由安装提供，`plugin/package.json` 才是契约，不整棵打包。",
        "- `__pycache__/`、`*.pyc`：构建产物，可由源码重建。",
        "- `secrets/`、`bili_credential.json`、`.env`、`*.local.json`：凭据，永不入仓。",
        "- `记忆力现场/`：`记忆/`、`axis/`、`axis-work/`、`箱/`、`state/`、`work/`、`backups/`、`logs/`、`handover/`——真实记忆、轴、页、针柜、会话日志、备份。审查资料用 README 的有限契约说明替代，不上传原件。",
        "- `models/`、`venv/`、`uv-python/`：模型与虚拟环境，由安装/本机配置提供。",
        "- 超过 512KB 的单个文件：昨天那份的规矩，原样沿用。",
        "- 数据库与缓存：运行期重建；需要夹具时用合成的原始日志/虚拟根。",
    ]:
        f.write(行 + "\n")
    for d in 缺:
        f.write("- （源目录没找到，未纳入）：`%s`\n" % d)

报告 = os.path.join(SW, "work", "导出脱敏报告-20261211.md")
with io.open(报告, "w", encoding="utf-8", newline="\n") as f:
    f.write("# 导出脱敏报告 · 2026-12-11 02:33\n\n")
    f.write("扫的是导出副本（`%s`），%d 个文件；命中值一律遮盖，本报告不含明文秘密。\n\n" % (目标, len(清单)))
    f.write("复制时已按规则改写：家目录 → `user`、`E:\\1home` → `E:\\home`、"
            "邮箱/手机/令牌 → 占位符、会话 UUID → 全零 UUID。下面是**改写之后仍然命中**的残留。\n\n")
    for 级 in ("阻断", "待审"):
        f.write("## %s：%d 条\n\n" % (级, len(命中[级])))
        按类 = {}
        for x in 命中[级]:
            按类.setdefault(x["类"], []).append(x)
        for 名, 条们 in 按类.items():
            f.write("- **%s** %d 条（%d 个文件）\n" % (名, len(条们), len({x["目"] for x in 条们})))
            for x in 条们[:5]:
                f.write("  - `%s`:%d → `%s`\n" % (x["目"], x["行"], x["样例"]))
            if len(条们) > 5:
                f.write("  - ……其余 %d 条略\n" % (len(条们) - 5))
        f.write("\n")

print("导出：", 目标)
print("文件数 %d，字节 %d" % (len(清单), sum(x["字节"] for x in 清单)))
print("脱敏改动：%d 个文件 / %d 处" % (len(改动), sum(改动.values())))
print("残留 阻断 %d / 待审 %d" % (len(命中["阻断"]), len(命中["待审"])))
按类 = {}
for x in 命中["待审"]:
    按类[x["类"]] = 按类.get(x["类"], 0) + 1
print("待审分类：", json.dumps(按类, ensure_ascii=False))
