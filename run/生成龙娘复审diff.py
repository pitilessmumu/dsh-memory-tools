# -*- coding: utf-8 -*-
"""给龙娘做复审用：把 12-03 这批共十五轮改动的「改前→改后」逐文件串成一份 unified diff。

为什么不能拿单个备份目录直接对正本：同一个文件被好几批改过（抽屉.py 五次、认段.py 两次、
语料.py 三次、注册.py 两次）。每批的备份是「那一批动手前」的样子，所以正确的下一版是：
同一文件在后续批次里的第一份备份，没有才是正本。这个脚本就按这条链拼。

只读，不写任何生产文件，只在末尾输出一份 md 给龙娘看。
"""
import difflib
import io
import os

W = r'C:\1user\Documents\deepseek-harness\default-workspace'
RUN = os.path.join(W, r'.dsh-switchman\v3\run')
BK = os.path.join(W, r'.dsh-switchman\backups')
OUT = os.path.join(W, r'inbox\二夏文档\二夏-给龙娘-改动总diff-20261203.md')

BATCH = [
    '全审50剥-20261203-0640', '全审51-j-0644', '全审52-c-0647', '全审52-c-0655',
    '全审53-t-0714', '全审54-s-0720', '全审55-c-0728', '全审56-p-0728',
    '全审57-v-0735', '全审58-q-0735', '全审59-y-0744', '全审60-z-0745',
    '全审61-h-0756', '全审62-w-0758', '全审63-m-0808',
]
SKIP_EXT = ('.pyc', '.log', '.json', '.jsonl', '.diff', '.md', '.txt')

# 正本索引：basename -> [绝对路径]
idx = {}
for root, dirs, files in os.walk(RUN):
    dirs[:] = [d for d in dirs if d != '__pycache__']
    for f in files:
        if f.endswith('.py'):
            idx.setdefault(f, []).append(os.path.join(root, f))


def to_live(p):
    """备份里的相对路径 -> 正本绝对路径（认不出回 None）。"""
    b = os.path.basename(p)
    if b.endswith('__init__.py') and b != '__init__.py':
        stem = b[:-len('__init__.py')].rstrip('_')
        for c in idx.get('__init__.py', []):
            if os.path.basename(os.path.dirname(c)) == stem:
                return c
        return None
    cands = idx.get(b)
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    best, score = None, -1
    for c in cands:
        a = p.replace('\\', '/').split('/')
        bb = os.path.relpath(c, RUN).replace('\\', '/').split('/')
        n = 0
        while n < min(len(a), len(bb)) and a[-1 - n] == bb[-1 - n]:
            n += 1
        if n > score:
            best, score = c, n
    return best


# 每个正本文件的历史：[(批次标签, 备份文件)]
hist = {}
for b in BATCH:
    d = os.path.join(BK, b)
    if not os.path.isdir(d):
        continue
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x != '__pycache__']
        for f in files:
            if f.endswith(SKIP_EXT):
                continue
            p = os.path.join(root, f)
            live = to_live(p)
            if not live:
                continue
            hist.setdefault(live, []).append((b, p))

parts = []
总增 = 总删 = 0
for live in sorted(hist, key=lambda x: os.path.relpath(x, RUN)):
    chain = hist[live]
    # 版本序列：每批的备份（改前），末尾接正本
    seq = [(b, p) for b, p in chain]
    seq.append(('正本（08:20）', live))
    rel = os.path.relpath(live, RUN)
    hunks = []
    for i in range(len(seq) - 1):
        (b1, p1), (b2, p2) = seq[i], seq[i + 1]
        try:
            a = io.open(p1, encoding='utf-8', errors='replace').read().splitlines()
            c = io.open(p2, encoding='utf-8', errors='replace').read().splitlines()
        except OSError:
            continue
        d = list(difflib.unified_diff(a, c, fromfile='%s｜改前' % b1,
                                      tofile='%s｜改后' % (b2 if b2 != '正本（08:20）' else b1 + ' 的改后'),
                                      n=3, lineterm=''))
        if not d:
            continue
        加 = sum(1 for L in d if L.startswith('+') and not L.startswith('+++'))
        删 = sum(1 for L in d if L.startswith('-') and not L.startswith('---'))
        总增 += 加
        总删 += 删
        hunks.append((b1, 加, 删, d))
    if hunks:
        parts.append((rel, hunks))

body = ['# 这批改动：逐文件 diff（给龙娘复审用）', '',
        '生成时间 2026-12-03 14:4x，由 `.dsh-switchman\\run\\生成龙娘复审diff.py` 生成，只读不写。',
        '',
        '怎么读：每个文件下面按批次排，每段是「那一批动手前 → 它改完（或后面第一批的改前，没有就是正本）」。'
        '同一段 diff 的 fromfile 就是这一批的备份目录名，tofile 写的是它的下一版。',
        '',
        '合计：文件 %d 个，新增行 %d，删除行 %d。' % (len(parts), 总增, 总删), '']

for rel, hunks in parts:
    body.append('## %s' % rel)
    body.append('')
    for b, 加, 删, d in hunks:
        body.append('### %s（+%d / -%d）' % (b, 加, 删))
        body.append('')
        body.append('```diff')
        body.extend(d)
        body.append('```')
        body.append('')

text = '\n'.join(body) + '\n'
os.makedirs(os.path.dirname(OUT), exist_ok=True)
io.open(OUT, 'w', encoding='utf-8', newline='\n').write(text)
print('文件 %d 个，+%d / -%d 行，写到 %s（%d 字）' % (len(parts), 总增, 总删, os.path.basename(OUT), len(text)))
