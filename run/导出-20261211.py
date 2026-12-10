# -*- coding: utf-8 -*-
# 2026-12-11 02:29 发布导出第一步（龙娘 02:27 裁定）：先出「依赖闭包导出 + 脱敏扫描」这包，
# 不推远端、不改生产、不碰 gh。
#   ① 按白名单把要发布的东西复制到隔离目录（不在生产树里 git add）
#   ② 出一份 manifest：源位置 / 目的路径 / SHA256 / 字节 / 用途
#   ③ 出一份排除清单，每条写为什么排除
#   ④ 对**要发布的那份副本**（不是生产树）做脱敏扫描，分「阻断 / 待审」两级，报告里命中值遮盖
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

家 = os.path.expanduser("~")
插件 = os.path.join(家, ".dsh", "profiles", "desktop", "node_modules", "dsh-switchman")
工作区 = r"C:\1user\Documents\deepseek-harness\default-workspace"
目标 = r"E:\1home\projects\dsh-export-20261211"

# ── 白名单：按目录/后缀放行。龙娘点名：别按扩展名 glob 漏承重点，所以目录级放行后面还有一份排除 ──
白 = [
    (插件, "plugin", [".js", ".mjs", ".cjs", ".json", ".md"], {"node_modules", "__pycache__", ".git"}),
    (os.path.join(工作区, ".dsh-switchman", "v3"), "tools/v3", [".py"], {"__pycache__", ".git"}),
    (os.path.join(工作区, ".dsh-switchman", "run"), "tools/run", [".py", ".mjs"], {"__pycache__", ".git"}),
]

# 排除清单：命中的一律不复制（每条要能说出理由）
排除目录 = {"node_modules", "__pycache__", ".git", ".venv", "venv", "secrets", "secret",
            "backups", "state", "work", "箱", "axis", "box", "handoff", "logs", "models"}
排除名 = {"bili_credential.json", "credentials.json", "config.local.json", ".env"}


def 走(根, 标, 后缀们, 跳):
    出 = []
    for 处, 子们, 文件们 in os.walk(根):
        子们[:] = [d for d in 子们 if d not in 跳]
        for 名 in 文件们:
            if os.path.splitext(名)[1].lower() not in 后缀们:
                continue
            if 名 in 排除名:
                continue
            全 = os.path.join(处, 名)
            持 = os.path.relpath(全, 根).replace("\\", "/")
            出.append((全, 标 + "/" + 持))
    return 出


文件们 = []
缺目录 = []
for 根, 标, 后缀们, 跳 in 白:
    if not os.path.isdir(根):
        缺目录.append(根)
        continue
    文件们.extend(走(根, 标, 后缀们, set(跳) | 排除目录))

# 去重（同一个目的路径只留一份），按目的路径排序
见过 = {}
for 全, 目 in sorted(文件们, key=lambda x: x[1]):
    见过.setdefault(目, 全)
文件们 = [(全, 目) for 目, 全 in sorted(见过.items())]

if os.path.isdir(目标):
    shutil.rmtree(目标)
os.makedirs(目标, exist_ok=True)

清单 = []
for 全, 目 in 文件们:
    落 = os.path.join(目标, 目.replace("/", os.sep))
    os.makedirs(os.path.dirname(落), exist_ok=True)
    shutil.copy2(全, 落)
    with open(落, "rb") as f:
        哈 = hashlib.sha256(f.read()).hexdigest()
    清单.append({"源": 全, "目": 目, "sha256": 哈, "字节": os.path.getsize(落)})

# ── 脱敏扫描：扫的是**导出副本**，扫报告里命中值一律遮盖 ───────────────────────
阻断 = [
    ("私钥头", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub 令牌", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}")),
    ("OpenAI 风格 key", re.compile(r"\bsk-[A-Za-z0-9]{16,}")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("口令字面量", re.compile(r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token)\s*[=:]\s*[\"'][^\"']{6,}[\"']")),
    ("Cookie 字面量", re.compile(r"(?i)\b(?:set-)?cookie\s*[:=]\s*[^\n]{10,}")),
]
待审 = [
    ("绝对路径", re.compile(r"[A-Za-z]:\\\\?[^\s\"'`<>|,;]{3,}")),
    ("旧称呼", re.compile(r"木木|二夏|龙娘|夏沫")),
    ("会话号", re.compile(r"session-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")),
    ("邮箱", re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")),
    ("手机号", re.compile(r"\b1[3-9]\d{9}\b")),
]


def 盖(s):
    s = s.strip()
    if len(s) <= 4:
        return "***"
    return s[:4] + "***" + ("" if len(s) < 10 else "…")


命中 = {"阻断": [], "待审": []}
for 条 in 清单:
    路 = os.path.join(目标, 条["目"].replace("/", os.sep))
    try:
        文 = io.open(路, encoding="utf-8", errors="replace").read()
    except OSError:
        continue
    行们 = 文.splitlines()
    for 级, 表 in (("阻断", 阻断), ("待审", 待审)):
        for 名, 正 in 表:
            for 号, 行 in enumerate(行们, 1):
                m = 正.search(行)
                if m:
                    命中[级].append({"目": 条["目"], "行": 号, "类": 名, "样例": 盖(m.group(0))})

# ── 落盘：manifest、排除清单 ────────────────────────────────────────────────
def 用途(目):
    if 目.startswith("plugin/host"):
        return "宿主钩子与压缩/水位/交接主逻辑"
    if 目.startswith("plugin/lib"):
        return "插件内部库"
    if 目.startswith("plugin/"):
        return "插件声明、配置与说明"
    if 目.startswith("tools/v3"):
        return "记忆工具链（轴/页/抽屉/检索/门二/标色）"
    if 目.startswith("tools/run"):
        return "一次性运行脚本与回归夹具"
    return "其他"


with io.open(os.path.join(目标, "MANIFEST.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("# 待发布清单 · 2026-12-11\n\n")
    f.write("导出源：插件 `%s`、工作区 `.dsh-switchman\\{v3,run}`。\n" % "~/.dsh/profiles/desktop/node_modules/dsh-switchman")
    f.write("说明：这张表是**实际复制出去的那一份**，SHA 对的是导出副本，不是生产树。\n\n")
    f.write("| 目的路径 | 字节 | SHA256 | 用途 |\n|---|---|---|---|\n")
    for 条 in 清单:
        f.write("| `%s` | %d | `%s` | %s |\n" % (条["目"], 条["字节"], 条["sha256"][:16], 用途(条["目"])))
    f.write("\n合计 %d 个文件，%d 字节。\n" % (len(清单), sum(x["字节"] for x in 清单)))

with io.open(os.path.join(目标, "排除清单.md"), "w", encoding="utf-8", newline="\n") as f:
    f.write("# 排除清单 · 为什么这些东西不进仓\n\n")
    f.write("- `node_modules/`：由安装提供（`package.json` 才是契约），不整棵打包。\n")
    f.write("- `__pycache__/`、`*.pyc`：构建产物，可由源码重建。\n")
    f.write("- `secrets/`、`bili_credential.json`、`.env`、`*.local.json`：凭据，永不入仓。\n")
    f.write("- `记忆/`、`.dsh-switchman/{axis,箱,state,work,backups,logs}`：真实记忆、轴、页、针柜、会话日志、备份——审查资料用 README 的有限契约说明替代，不上传原件。\n")
    f.write("- `models/`、`venv/`：模型与虚拟环境，由安装/本机配置提供。\n")
    f.write("- 数据库与缓存：由运行期重建；需要夹具时用合成的原始日志/虚拟根。\n")
    if 缺目录:
        for d in 缺目录:
            f.write("- （源目录没找到，未纳入）：`%s`\n" % d)

报告 = os.path.join(工作区, ".dsh-switchman", "work", "导出脱敏报告-20261211.md")
with io.open(报告, "w", encoding="utf-8", newline="\n") as f:
    f.write("# 导出脱敏报告 · 2026-12-11 02:29\n\n")
    f.write("扫的是导出副本（`%s`），共 %d 个文件。命中值一律遮盖。\n\n" % (目标, len(清单)))
    for 级 in ("阻断", "待审"):
        f.write("## %s：%d 条\n\n" % (级, len(命中[级])))
        按类 = {}
        for x in 命中[级]:
            按类.setdefault(x["类"], []).append(x)
        for 名, 条们 in 按类.items():
            f.write("- **%s** %d 条（%d 个文件）\n" % (名, len(条们), len({x["目"] for x in 条们})))
            for x in 条们[:6]:
                f.write("  - `%s`:%d → `%s`\n" % (x["目"], x["行"], x["样例"]))
            if len(条们) > 6:
                f.write("  - ……其余 %d 条略\n" % (len(条们) - 6))
        f.write("\n")

print("导出目录：", 目标)
print("文件数：", len(清单), "合计字节：", sum(x["字节"] for x in 清单))
print("阻断命中：", len(命中["阻断"]), " 待审命中：", len(命中["待审"]))
按类 = {}
for x in 命中["待审"]:
    按类[x["类"]] = 按类.get(x["类"], 0) + 1
print("待审分类：", json.dumps(按类, ensure_ascii=False))
print("报告：", 报告)
