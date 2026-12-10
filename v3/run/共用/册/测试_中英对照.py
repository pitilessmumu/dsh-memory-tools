# coding: utf-8
"""中英对照表的夹具：只测这张表本身，不测也不许它接进内容比对。"""
import importlib.util
import io
import os
import shutil
import sys
import tempfile

此 = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("中英对照", os.path.join(此, "中英对照.py"))
表 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(表)

过, 错们 = 0, []


def 核(名, 得, 该):
    global 过
    if 得 == 该:
        过 += 1
    else:
        错们.append("%s：得到 %r，应为 %r" % (名, 得, 该))


夹 = tempfile.mkdtemp(prefix="中英对照-")
try:
    # 一、文件不在：一律空，绝不猜
    核("没文件时翻是空", 表.翻("re-verified", 根=夹), [])
    核("没文件时有是假", 表.有("re-verified", 根=夹), False)

    # 二、未审的条目不参与
    表.记("re-verified", ["复验"], "摘要 seq 89459 Next Step 那节", "二夏", 根=夹)
    核("未审不参与比对", 表.翻("re-verified", 根=夹), [])

    # 三、加了审就能翻
    表.记("re-verified", ["复验", "复看"], "摘要 seq 89459 Next Step 那节", "二夏",
         审="木木｜2026-12-11", 版本="2026-12-11-1", 根=夹)
    核("已审能翻", 表.翻("re-verified", 根=夹), ["复验", "复看"])

    # 四、未审的新行不许盖掉已审的旧译
    表.记("re-verified", ["再验"], "别处", "二夏", 根=夹)
    核("未审盖不动已审", 表.翻("re-verified", 根=夹), ["复验", "复看"])

    # 五、同一英文取最后一条已审
    表.记("re-verified", ["复验"], "摘要 seq 89459 同节", "二夏",
         审="木木｜2026-12-12", 版本="2026-12-12-1", 根=夹)
    核("后一条已审盖前一条", 表.翻("re-verified", 根=夹), ["复验"])

    # 六、来路空着不许写
    坏 = 0
    try:
        表.记("x", ["甲"], "", "二夏", 根=夹)
    except ValueError:
        坏 = 1
    核("来路空着不许写", 坏, 1)

    # 七、自检：未审 + 同一英文两套已审中文
    表.记("re-verified", ["再验"], "别处", "二夏",
         审="木木｜2026-12-12", 版本="2026-12-12-2", 根=夹)
    捡 = 表.自检(根=夹)
    核("自检列出未审条数", len(捡["未审"]), 2)   # 二、四 各留了一条未审
    核("自检抓到两套译法", [x["英"] for x in 捡["冲突"]], ["re-verified"])

    # 八、坏行当没写，不炸
    with io.open(表.路径(夹), "a", encoding="utf-8", newline="\n") as f:
        f.write("这不是 JSON\n")
    核("坏行不炸", 表.有("re-verified", 根=夹), True)
finally:
    shutil.rmtree(夹, ignore_errors=True)

print("中英对照测试 共 %d 项：过 %d、不过 %d" % (过 + len(错们), 过, len(错们)))
for x in 错们[:8]:
    print("  - " + x)
sys.exit(1 if 错们 else 0)
