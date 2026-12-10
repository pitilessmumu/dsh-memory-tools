# -*- coding: utf-8 -*-
"""门一条（全审第 63 条第 1 条）：宿主目录按当前 profile/HOME 推，不写死某台机器的树。

不读宿主真身、不跑验收；只验推路径那一条和「宿主不在就不许报过」。
跑法（工作区根下）：
  python .dsh-switchman\\run\\测试-门一条-63.py
退 0 = 全过，退 1 = 有不过。
"""
import contextlib
import importlib.util
import io
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

根 = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
脚本 = os.path.join(根, ".dsh-switchman", "v3", "run", "共用", "工具柜", "门一条.py")
spec = importlib.util.spec_from_file_location("门一条63", 脚本)
门 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(门)

过 = [0]
错 = []


def 核(名, 得, 该):
    if 得 != 该:
        错.append("%s：得到 %r，应为 %r" % (名, 得, 该))
    else:
        过[0] += 1


def 含(名, 文, 词):
    核(名, 词 in str(文 or ""), True)


def 带环境(补, 去, 做):
    """临时改环境变量跑一次，跑完原样放回。"""
    旧 = {k: os.environ.get(k) for k in set(补) | set(去)}
    try:
        for k in 去:
            os.environ.pop(k, None)
        for k, v in 补.items():
            os.environ[k] = v
        return 做()
    finally:
        for k, v in 旧.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# 一、DSH_PROFILE_DIR 是当场给的那份 profile：优先按它算
得 = 带环境({"DSH_PROFILE_DIR": os.path.join("D:\\", "另一台", "profiles", "手工"),
             "DSH_HOME": os.path.join("D:\\", "不该用"),
             "DSH_PROFILE": "也不该用"},
            set(), 门._宿主目录)
核("profile 目录优先", 得, os.path.join(os.path.abspath(os.path.join("D:\\", "另一台", "profiles", "手工")),
                                       "node_modules", "dsh-switchman", "host"))

# 二、没有 profile 目录时：DSH_HOME + DSH_PROFILE
得 = 带环境({"DSH_HOME": os.path.join("E:\\", "家"), "DSH_PROFILE": "别的壳"},
            {"DSH_PROFILE_DIR"}, 门._宿主目录)
核("HOME + PROFILE 推", 得, os.path.join(os.path.abspath(os.path.join("E:\\", "家")),
                                       "profiles", "别的壳", "node_modules", "dsh-switchman", "host"))

# 三、两个都没给：家目录 .dsh + 默认 desktop
得 = 带环境({}, {"DSH_HOME", "DSH_PROFILE", "DSH_PROFILE_DIR"}, 门._宿主目录)
核("家目录兜底", 得, os.path.join(os.path.expanduser("~"), ".dsh", "profiles", "desktop",
                                 "node_modules", "dsh-switchman", "host"))

# 四、源码里不许再写死这台机器的家目录
文 = io.open(脚本, encoding="utf-8").read()
核("不再写死 C:\\1user", "C:\\1user" in 文, False)
核("也没有写死 .dsh\\profiles\\desktop 的绝对路径", r"C:\Users" in 文, False)

# 五、宿主不在：cli 不许当「0 处问题」报过
真宿主 = 门.宿主
try:
    门.宿主 = os.path.join(根, ".dsh-switchman", "work", "不存在的宿主-63")
    缓 = io.StringIO()
    旧 = sys.argv
    sys.argv = ["门一条.py", "--起进程"]
    try:
        with contextlib.redirect_stdout(缓):
            码 = 门.main()
    finally:
        sys.argv = 旧
    核("宿主不在退 1", 码, 1)
    含("宿主不在说清推出来的路径", 缓.getvalue(), "宿主目录不在")
finally:
    门.宿主 = 真宿主

print("合计 过 %d 败 %d" % (过[0], len(错)))
for e in 错:
    print("  ✗ " + e)
raise SystemExit(1 if 错 else 0)
