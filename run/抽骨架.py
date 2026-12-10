# -*- coding: utf-8 -*-
"""机械抽「骨架原料」：每个模块的公开函数名＋参数、docstring 首行、行数。

不是我的转述——AST 抽出来的，谁来抽都一样。给外援看结构用。
用法：python .dsh-switchman\run\抽骨架.py > .dsh-switchman\work\kimi\骨架原料.md
"""
import ast
import io
import os

根 = r'.dsh-switchman/v3/run/模块'
册根 = r'.dsh-switchman/v3/run/共用/册'


def 抽(路径):
    源 = io.open(路径, encoding='utf-8').read()
    树 = ast.parse(源)
    首 = (ast.get_docstring(树) or '').strip().splitlines()
    名 = []
    for 节 in 树.body:
        if isinstance(节, (ast.FunctionDef, ast.AsyncFunctionDef)) and not 节.name.startswith('_'):
            参 = [a.arg for a in 节.args.args if a.arg not in ('self', 'cls')]
            名.append('%s(%s)' % (节.name, ', '.join(参)))
    return (首[0].strip() if 首 else ''), 名, len(源.splitlines())


print('## 模块（v3\\run\\模块\\<名>\\__init__.py）')
for d in sorted(os.listdir(根)):
    p = os.path.join(根, d, '__init__.py')
    if not os.path.isfile(p):
        continue
    首, 名, 行数 = 抽(p)
    print('\n### %s ［%d 行］' % (d, 行数))
    print('一句：%s' % (首 or '(没 docstring)'))
    if 名:
        print('公开：' + '；'.join(名))

print('\n\n## 底册（v3\\run\\共用\\册\\<名>.py）')
for f in sorted(os.listdir(册根)):
    if not f.endswith('.py'):
        continue
    p = os.path.join(册根, f)
    首, 名, 行数 = 抽(p)
    print('\n### %s ［%d 行］' % (f[:-3], 行数))
    print('一句：%s' % (首 or '(没 docstring)'))
    if 名:
        print('公开：' + '；'.join(名))
