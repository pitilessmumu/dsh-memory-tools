import sys, re, inspect
sys.path.insert(0, r".dsh-switchman\run")
import 轴模块 as M
src = inspect.getsource(M._留底)
print(src)
