# -*- coding: utf-8 -*-
"""只读核对龙娘指出的三处：柜里 17:54/17:58 两根、20:40 那根的原文页头。"""
import io
import json
import os

W = r'C:\1user\Documents\deepseek-harness\default-workspace'
d = json.load(io.open(os.path.join(W, r'.dsh-switchman\sandbox-v3\state\抽屉柜.json'), encoding='utf-8'))
针 = d['针']
print('--- 段以 17:5x 或 20:4x 开头的针 ---')
for x in 针:
    s = str(x.get('段') or '')
    if s.startswith(('17:54', '17:58', '20:40', '20:39')):
        print(json.dumps(x, ensure_ascii=False))

p = os.path.join(W, r'记忆\2026-12-01\20.40-14.30\20.40-14.30-对话.md')
print('--- 原文页存在', os.path.exists(p), '---')
if os.path.exists(p):
    head = io.open(p, encoding='utf-8', errors='replace').read().splitlines()[:4]
    for L in head:
        print('  ', L[:200])
