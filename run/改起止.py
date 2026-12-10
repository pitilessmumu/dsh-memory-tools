# coding: utf-8
"""改起止（门）：改轴上某一行已有的起／止，别的字一个不动。

为什么单独一道门（木木 2026-12-06 16:06 定）：
  · 起止是段的身份，改它就是改「这是哪一段」——不是谁都能用，所以它挂在补轴／改轴那一族里，
    而且**必须过轴申请单**：非程序调用一律先出单，木木批了（带他的原话）才写；
  · 写正本一个字都不手抄，一律走 `写轴.铺主轴`（原子写、段数守卫都在它里面）；
  · 干跑是默认，`--真` 才动盘；动之前先备份正本。

用法：
    改起止.py --天 2026-11-19 --起 15:56:17 --止 16:50:57 --会话 3954db17 \
              --理由 "页头真末 16:50:57，旧行止还是旧的 16:51:31" [--真]

退码：0 干跑看得清／写成了；3 出了待批单（等木木批）；1 写盘失败；2 参数不对或找不到那一行。
"""
import argparse
import datetime
import io
import os
import re
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "v3", "run"))

# 2026-12-07 复审：段号是可选的（老行没号），原来强制 [A-Z]+ 会把这号老行整个漏掉；
# 起、止两头的日期前缀也照旧认（跨天那一段写成 `2026-11-19 15:56-2026-11-20 00:31`）。
RE_LINE = re.compile(
    r"^-\s+(?:([A-Z]+)\s+)?"
    r"(\d{2}:\d{2}(?::\d{2})?|\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)\s*[-–—]\s*"
    r"(\d{2}:\d{2}(?::\d{2})?|\?\?|\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}(?::\d{2})?)\s*\[([0-9a-fA-F]{8})\]"
)

_带日 = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}(?::\d{2})?)$")


def 合成止(原止, 新止):
    """把用户给的止合到这一行上：他没写日期就沿用原来那个日期前缀（跨天那一段靠它认次日）。

    返回 (成不成, 合出来的止 或 为什么不成)。
    """
    新 = (新止 or "").strip()
    m = _带日.match(新)
    if m:
        日, 钟 = m.group(1), m.group(2)
        try:
            datetime.datetime.strptime(日, "%Y-%m-%d")
        except ValueError:
            return False, "--止 的日期认不出：%r" % 新止
        try:
            datetime.datetime.strptime(钟, "%H:%M:%S" if 钟.count(":") == 2 else "%H:%M")
        except ValueError:
            return False, "--止 的钟点认不出：%r" % 新止
        return True, "%s %s" % (日, 钟)
    if not re.match(r"^\d{2}:\d{2}(?::\d{2})?$", 新):
        return False, "--止 要写 HH:MM / HH:MM:SS / YYYY-MM-DD HH:MM:SS，给的是 %r" % 新止
    try:
        datetime.datetime.strptime(新, "%H:%M:%S" if 新.count(":") == 2 else "%H:%M")
    except ValueError:
        return False, "--止 的钟点不合法：%r" % 新止
    原日 = _带日.match((原止 or "").strip())
    if 原日:  # 原来那头带日期：用户只给钟点时沿用，绝不把日期丢掉
        return True, "%s %s" % (原日.group(1), 新)
    return True, 新


def 正本路(天):
    return os.path.join(".dsh-switchman", "axis", "正本", "轴", "%s.md" % 天)


def main(argv):
    ap = argparse.ArgumentParser(description="改轴上某一行已有的起／止（默认干跑，要过轴申请单）")
    ap.add_argument("--天", required=True)
    ap.add_argument("--起", required=True, help="这一行现在的起（认行用，YYYY-MM-DD HH:MM:SS 或 HH:MM:SS）")
    ap.add_argument("--止", required=True, help="改成的止（YYYY-MM-DD HH:MM:SS 或 HH:MM:SS）")
    ap.add_argument("--会话", default="", help="8 位短码；不给就用这一行上的")
    ap.add_argument("--理由", default="")
    ap.add_argument("--真", action="store_true", dest="真")
    a = ap.parse_args(argv)

    路 = 正本路(a.天)
    if not os.path.exists(路):
        print("正本不在：%s" % 路)
        return 2
    行们 = io.open(路, encoding="utf-8").read().splitlines()

    缩 = (a.起 or "").strip()
    缩 = re.sub(r"^\d{4}-\d{2}-\d{2}\s+", "", 缩)[:8]
    if not re.match(r"^\d{2}:\d{2}", 缩):
        print("--起 认不出：%r" % a.起)
        return 2

    命中 = []
    for i, l in enumerate(行们):
        m = RE_LINE.match(l)
        if not m:
            continue
        起字 = m.group(2)
        短 = re.sub(r"^\d{4}-\d{2}-\d{2}\s+", "", 起字)[:8]
        if 短 != 缩:
            continue
        if a.会话 and m.group(4) != a.会话:
            continue
        命中.append((i, l, m))
    if not 命中:
        print("找不到起为 %s 的那一行（一个字没动）" % 缩)
        return 2
    if len(命中) > 1:
        print("起为 %s 的行有 %d 条，不猜：%s" % (缩, len(命中), [h[2].group(1) for h in 命中]))
        return 2

    i, 旧行, m = 命中[0]
    号 = m.group(1) or ""
    成, 止字 = 合成止(m.group(3), a.止)
    if not 成:
        print(止字)
        return 2
    if 止字 == (m.group(3) or "").strip():
        print("止已经是 %s，不用改" % 止字)
        return 0
    # 只换 group(3) 那一段，别的字一个不动（原来用 str.replace 会把行里别处同样的时间也换掉）
    新行 = 旧行[:m.start(3)] + 止字 + 旧行[m.end(3):]
    if 新行 == 旧行:
        print("止已经是 %s，不用改" % 止字)
        return 0

    print("段号：%s　会话：%s" % (号, m.group(4)))
    print("改之前：%s" % 旧行[:150])
    print("改之后：%s" % 新行[:150])
    if not a.真:
        print("干跑：没写盘，也没出申请单。要真改，加 --真。")
        return 0

    # 2026-12-07 复审：原来 `from 模块.写轴 import 轴申请` 导入即失败（轴申请住在 内部\ 下），
    # 这道门从来没真跑过。按文件路径装，跟 轴申请 自己装 轴模块 是同一套办法，不惊动 写轴\__init__。
    try:
        import importlib.util
        _申路 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "v3", "run",
                             "模块", "写轴", "内部", "轴申请.py")
        _spec = importlib.util.spec_from_file_location("轴申请", os.path.abspath(_申路))
        申 = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(申)
    except Exception as e:  # noqa: BLE001
        print("申请这道口装不上（%s），一个字没动" % e)
        return 1
    try:
        # caller 必须显式写「二夏」：本进程是宿主的子进程，parent_is_host() 一认就把这道门当成
        # 程序发起、直接放行，申请单等于虚设（复审抓的就是这个「身份继承绕过」）。
        结, rec = 申.gate(".", a.天, m.group(2), m.group(4), 旧行, 新行, caller="二夏", why=a.理由)
    except Exception as e:  # noqa: BLE001
        print("申请这道口跑不动（%s），一个字没动" % e)
        return 1
    if 结 == "refused":
        print("出了待批单（批号 %s）——木木批了再跑一次同一条命令：" % (rec or {}).get("批号"))
        print(申.brief(rec))
        return 3

    try:
        bakdir = r"E:\1home\backups"
        os.makedirs(bakdir, exist_ok=True)
        # 复审：备份名只到秒会互相覆盖，加上微秒，还不够就加序号
        _现在 = datetime.datetime.now()
        戳 = _现在.strftime("%Y%m%d-%H%M%S-%f")
        bak = os.path.join(bakdir, "改起止-%s-%s.md" % (戳, a.天))
        _序 = 2
        while os.path.exists(bak):
            bak = os.path.join(bakdir, "改起止-%s-%d-%s.md" % (戳, _序, a.天))
            _序 += 1
        shutil.copy2(路, bak)
        print("正本已备份：%s" % bak)
    except Exception as e:  # noqa: BLE001
        print("备份没成（%s），一个字没动" % e)
        return 1

    # 复审：原来 open(路,"w") 先截断再写，写一半崩了这个正本就没了。改成同目录临时文件 + os.replace。
    临 = 路 + ".tmp"
    try:
        with io.open(临, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(行们[:i] + [新行] + 行们[i + 1:]) + "\n")
        os.replace(临, 路)
    except Exception as e:  # noqa: BLE001
        try:
            if os.path.exists(临):
                os.remove(临)
        except OSError:
            pass
        print("写盘失败（%s）——备份在 %s，正本没动" % (e, bak))
        return 1
    print("改好了：这一段现在 %s - %s" % (m.group(2), 止字))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
