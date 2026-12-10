# -*- coding: utf-8 -*-
"""面板看不见的那批到底长什么样：状态值分布、界面那 29 条的完整字段。只读。"""
import collections
import io
import json
import os

W = r'C:\1user\Documents\deepseek-harness\default-workspace'
p = os.path.join(W, r'.dsh-switchman\state\任务清单.json')
d = json.load(io.open(p, encoding='utf-8'))
条 = d['条们']
print('状态值分布（全部）', collections.Counter(str(t.get('状态')) for t in 条))
未 = [(i, t) for i, t in enumerate(条, 1) if t.get('状态') != 'completed']
print('状态值分布（未完成）', collections.Counter(str(t.get('状态')) for _, t in 未))
print('--- 界面/宿主脚本 那批的前两条 ---')
n = 0
for i, t in 未:
    lu = t.get('路径')
    if isinstance(lu, list) and lu and lu[0] == '界面':
        print(i, json.dumps(t, ensure_ascii=False)[:300])
        n += 1
        if n >= 2:
            break
print('--- 面板上看得见的那条（日常维护/备份/搬盘）---')
for i, t in 未:
    lu = t.get('路径')
    if isinstance(lu, list) and len(lu) >= 2 and lu[0] == '日常维护' and lu[1] == '备份':
        print(i, json.dumps(t, ensure_ascii=False)[:300])
print('--- 各路径首段的未完成数 ---')
c = collections.Counter()
for _, t in 未:
    lu = t.get('路径')
    c[lu[0] if isinstance(lu, list) and lu else '（非列表）'] += 1
print(dict(c))
