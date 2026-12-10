"""对照：用备份的旧 inject.py 跑同样的两句，看这两条判据在改前过不过。只读。"""
import os
import subprocess

WS = r"C:\1user\Documents\deepseek-harness\default-workspace"
PY = os.path.join(WS, ".dsh-switchman", "voice", ".venv", "Scripts", "python.exe")
OLD = r"E:\1home\backups\注入六样-20261113-0533\inject.py"
NEW = os.path.join(WS, ".dsh-switchman", "memory", "inject.py")
env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")


def run(script, q):
    p = subprocess.run([PY, script, "--问", q], capture_output=True, env=env,
                       cwd=WS, timeout=300)
    return p.stdout.decode("utf-8", "replace")


for name, path in (("旧", OLD), ("新", NEW)):
    a = run(path, "换壳名字验过没有")
    b = run(path, "zzz 火星 无关 zzz")
    print(name, "| 换壳问：", len(a.strip()), "字",
          "对账/自检/过滤:", any(k in a for k in ("对账", "换壳自检", "过滤")))
    print(name, "| 火星问：", len(b.strip()), "字", "兜底:", "兜底" in b)
