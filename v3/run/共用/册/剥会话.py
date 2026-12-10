# -*- coding: utf-8 -*-
# 2026-11-16 搬出 旧\run：这一步（会话原始流 → 剥净的人话语料）原来睡在留档区，
# 没有任何东西再调它，语料因此从 2026-11-08 00:14 之后就没再长过。它属于产线，
# 挪进册；本体一字未动，只把 `from attrib import …` 换成 `from 归属 import …`（同一套判据）。
# 把展开后的会话事件流切成「人话语料」：剥掉工具输出/系统提示/请求头/每轮重复注入，
# 用户与助手的自然语言文本按时间排成段落，每段给锚点 <会话短码>-<序号>。同文本全局去重。
# 用法：python extract-origin.py <rawDir> <outDir>
import json
import os
import sys
import re
import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

raw_dir = sys.argv[1]
out_dir = sys.argv[2]
corpus_dir = os.path.join(out_dir, 'corpus')
os.makedirs(corpus_dir, exist_ok=True)
# 2026-11-08 05:33 木木定：子代理在第一层分类就吐出去，主语料一个字不留。
# 2026-11-29 木木：「它可以生成，对不？就是说我可以不需要，但是我不能没有。」
# 所以生成能力留着，只把自动那一路闸上：默认不往 subagent-corpus 写；要生成时给
# `--生成子代理`（提料.py 会把它传进来）或设 ERXIA_SUBAGENT_CORPUS=1。
subagent_dir = os.path.join(out_dir, 'subagent-corpus')
生成子代理 = os.environ.get('ERXIA_SUBAGENT_CORPUS', '').strip().lower() in ('1', 'true', 'yes', 'on')
if '--生成子代理' in sys.argv:
    生成子代理 = True

TZ = datetime.timezone(datetime.timedelta(hours=8))

# 归属判据的唯一出处（册\归属.py）。走包内绝对导入，这里一个字都不动 sys.path：
# 本件由 提料.py 起子进程跑，那一层已经把 PYTHONPATH 三截给好了（2026-11-24 改）。
from 共用.册.归属 import is_program, is_subagent  # noqa: E402

# 每轮都会重复投递、或本就不是人话的噪音特征
NOISE_MARKS = (
    '<system-reminder>',
    '<path>',
    'Current runtime context.',
    'This is an automatically generated checkpoint condensing',
    'Tokens prefixed with @ are paths',
    'Time sampled while preparing turn',
    '系统提示',
    # —— 2026-11-04 加：换壳机制自己发的也不是木木打的字 ——
    # 来由：核「语料是不是二手货」时发现，木木那一路里混进 6 段 [SWITCHMAN:HANDOVER]，
    # 6450 字、占木木段 3.2%。内容是我自己写的交接状态，挂成「木木」的名字就是假的。
    # 判据只看开头那串机器标记，不看正文——正文是自由文字，按词匹配会误伤。
    # 2026-11-07：具体标记不再往这张表里列——is_noise() 先用 attrib.is_program() 过一遍，
    # 凡是 [SWITCHMAN:xxx] / [程序] 开头的一律算程序投的（原来只列 HANDOVER/WATERMARK 两种，
    # 到线作业单首行是 [程序]、标记在第二行，就这么漏进了语料）。
    'Using the compaction summary now in your context',
)
ERR_RE = re.compile(r'Traceback \(most recent call last\)|^\[stderr\]|\[exit code: [1-9]')

# —— 考题/杂问原话不入语料（2026-11-02 加）——
# 来由：安静闸（run\gate-check.py）拿十三句「库里没有的日常问题」试它会不会乱开口。
# 只要那几句的原话进了语料，闸就会撞上自己——2026-11-02 01:45 那段把
#「推荐一部电影、帮我写个请假条、手机怎么截图…」抄进正文，重建后杂问出声从 0/13 变 2/13。
# 判据：段正文里出现下列问法之一（含核心片段），整段不入库——这些词在自家语料里本来就
# 只出现在「讨论闸门」的段落里，剔掉它们不损失事实，留着就是把考卷答案喂给考生。
# 为什么整段剔、不去改正文：语料要和会话原文对得上，改过的正文就成了另一个人说的话。
QUIET_RES = (
    re.compile(r'推荐.{0,3}电影'),
    re.compile(r'请假条'),
    re.compile(r'手机怎么截图|苹果手机'),
    re.compile(r'会写代码吗'),
    re.compile(r'哪有好吃的'),
    re.compile(r'一年有几个月'),
    re.compile(r'怎么煮鸡蛋'),
    re.compile(r'会写诗吗'),
    re.compile(r'周杰伦'),
    re.compile(r'量子力学'),
    re.compile(r'东京有什么好玩'),
    re.compile(r'怎么减肥'),
    re.compile(r'要下雨吗|明天下雨'),
)

# —— 考卷「反向题」的题面也不许进语料（2026-11-02 加）——
# 来由：反向题（quiz.py 里 quiet=True 那五道）是靠「库里根本没有这个问题」来判安静的。
# 今天新增的会话里有三段把题面原话抄进了正文（子代理回归报告、给子代理的派单、压缩摘要），
# 重建后「怎么用 Blender 做一集动画」重排直接 0.97 撞在那段报告上，考卷从 19/19 掉到 17/19。
# 判据：这五句题面只要出现就整段不入库——它们不是记忆，出现一定是元对话（报告/派单/摘要）。
# 正题的题面不这么处理：常设的小标题本来就是题面（「加新功能之前先干什么」），删了反而把答案删了。
# —— 出题清单也不许进语料（2026-11-02 下午加的）——
# 来由：木木把二十句换说法测试题贴进对话，智谱出的那份也存成了回执。都在语料里，
# 于是每个换说法问题都能高分配中它自己那句题——测出来的「闭嘴率 0」是假的。
# 判据：一段里出现 5 处以上「（第 N 件）」这种出题标记，整段不入库（它不是记忆，是题）。
RE_QUIZSHEET = re.compile(r"（第\s*\d+\s*件）")

QUIZ_BACK_RES = (
    re.compile(r'今天天气怎么样'),
    re.compile(r'Blender'),
    re.compile(r'明天股票会涨吗'),
    re.compile(r'红烧肉怎么做'),
    re.compile(r'李白是哪个朝代的'),
)

# 逐段点名剔掉的（不是规则能表达的个案，写清为什么）：
# aef2fa70-340 是木木的一条语音转写（「人写代码的时候…我的经验很少」），
# 与杂问题「我会写代码吗」重排 0.52、字面也沾「写代码」，重建后它一开口杂问就出声 1/13。
# 那段话的实质（不服闭门造车、先查库再外搜）由下一条 aef2fa70-341 归纳进了常设，剔掉不丢事实。
DROP_IF = (
    ('aef2fa70', '你最后一句，我我想这病这句话', '木木的语音转写，撞「我会写代码吗」'),
)

# 工具结果里「结论性事实」的样子：哈希比对、版本断言、合计计数、明确的缺失判定。
# 只留人写的断言，代码行一律不捞（行号开头、注释符号、print/log/return 全部挡掉）。
FACT_RES = (
    re.compile(r'(?:相同|一致|不同|不一致).{0,24}\b[0-9a-fA-F]{8,}\b'),
    re.compile(r'(?:版本|version|ver)\s*[:：]?\s*[vV]?\d+\.\d+'),
    re.compile(r'(?:共|一共|总计|合计)\s*\d+\s*(?:个|条|行|次|项)'),
)
CODE_MARKS = ('//', '/**', '*/', 'print(', 'log(', 'return ', 'def ', 'import ', '{"', ' = ', '===')


def pick_facts(txt):
    """把工具输出切成短片段再挑事实——表格和长行整行太胖，按整行判断会把该留的整行挡掉。"""
    out = []
    for s in re.split(r'[。；\n|]', txt):
        s = s.strip()
        if not s or len(s) > 180:
            continue
        if s[0] in '<{[(' or any(m in s for m in CODE_MARKS):
            continue
        if re.match(r'^\d+\s*:', s):        # 带行号的代码片段
            continue
        for rx in FACT_RES:
            if rx.search(s):
                out.append(s[:160])
                break
        if len(out) >= 3:
            break
    return '\n'.join(out)[:300]


# 推不出日期的段统一写这个，不编一个像样的日期（2026-11-02 木木定的规矩）。
# 事件流里的 time 是毫秒时间戳，本来就是完整日期时刻，所以会话段一律是真日期。
NO_DATE = '0000-00-00 00:00:00'


def stamp(ms):
    """毫秒时间戳 -> 'YYYY-MM-DD HH:MM:SS'（东八区）。

    以前只写 %H:%M:%S，跨档案按时间对齐时同一天的不同时刻全糊在一起。
    没有时间戳就写 NO_DATE，别拿建库那天的日期顶上去。
    """
    try:
        if not ms:
            return NO_DATE
        return datetime.datetime.fromtimestamp(ms / 1000, TZ).strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return NO_DATE


def flat_text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ''
    out = []
    for c in content:
        if isinstance(c, dict) and c.get('type') == 'text':
            t = c.get('text')
            if isinstance(t, str):
                out.append(t)
    return '\n'.join(out)


def is_noise(t):
    t0 = t.lstrip()
    # 程序自己投的一律不进语料：换壳提示、水位线、到线作业单…
    # 前缀表在 attrib.py（原来这里只列了 HANDOVER / WATERMARK 两种，
    # 到线作业单首行是 `[程序]`、标记在第二行，漏了 → 会被当成木木的话入语料）。
    if is_program(t0):
        return True
    for m in NOISE_MARKS:
        if m in t0[:200]:
            return True
    return False


def is_error(s):
    return bool(ERR_RE.search(s[:600])) if s else False


report_rows = []
index_f = open(os.path.join(out_dir, 'origin-index.tsv'), 'w', encoding='utf-8', newline='')
index_f.write('anchor\tsession\ttime\tkind\tchars\thead\n')

grand = {'kept_chars': 0, 'dropped_chars': 0, 'segs': 0}
kind_count = {}
skip = {'noise': 0, 'dup': 0}
other_types = {}
seen = set()

# raw 目录按天分子目录（raw\20261101\、raw\20261102\…），所以逐层走一遍再按文件名排，
# 不只看第一层——否则新一天解出来的会话会被静默跳过（2026-11-02 踩到：sessions=0）。
raw_files = []
for dirpath, _dirnames, filenames in os.walk(raw_dir):
    for fn in filenames:
        if fn.endswith('.jsonl'):
            raw_files.append((fn, os.path.join(dirpath, fn)))
raw_files.sort()

for fn, path in raw_files:
    short = fn[:-6]
    # 2026-11-08 加：语料文件名和锚点前缀一直是 8 位会话短码（aef2fa70.md / aef2fa70-001），
    # 而解包出来的事件流叫 session-<整串 uuid>.jsonl。原来直接拿文件名当短码，重抽会生成
    # session-aef2fa70-…-001 这一整套新锚点，旧锚点当场全废（书里、文档里手写的引用一起断）。
    # 所以在这里折成「去掉 session- 前缀后的前 8 位」，与存量语料同名同锚。
    if short.startswith('session-'):
        short = short[len('session-'):]
    short = short[:8]
    events = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                pass
    # 2026-12-03 全审第 2 条：JSONL 里一行可以是合法的 JSON 列表（不是对象），
    # 排序键在类型校验之前就调 .get → AttributeError 把整批会话带崩。先判类型再取。
    events.sort(key=lambda e: (e.get('seq')
                               if isinstance(e, dict) and isinstance(e.get('seq'), int) else -1))

    # 只收「木木和二夏的对话」：会话头里 delegationDepth>0 的是我派出去的活，整个跳过。
    # 2026-11-04 木木定：子代理会话一律不用。
    # 来由：补会话时多进了 17 个，杂问闸当场从 0/13 变 1/13（「我会写代码吗」在 393c4d1f-001 出声）；
    # 那些会话里挂着「木木说的话」，其实是我派活的提示词，不是木木打的字。
    # 判据只看会话头这一个数，不看正文、不列名单——名单会漂。
    _head = next((e for e in events if isinstance(e, dict) and e.get('type') == 'session'), None)
    _depth = _head.get('delegationDepth') if isinstance(_head, dict) else None
    if isinstance(_depth, int) and _depth > 0:
        skip['subagent'] = skip.get('subagent', 0) + 1
        continue

    title = ''
    created = 0
    spliced_ids = set()
    kept = []
    dropped = 0
    seg_no = 0

    def push(kind, txt, tm):
        global seg_no
        if isinstance(txt, list):
            txt = flat_text(txt)
        if not isinstance(txt, str):
            return
        txt = txt.strip()
        if not txt:
            return
        if is_noise(txt):
            skip['noise'] += 1
            return
        for rx in QUIET_RES:
            m = rx.search(txt)
            if m:
                skip['quiet'] = skip.get('quiet', 0) + 1
                print('  剔掉杂问原话段（命中「%s」）：%s' % (
                    m.group(0), txt.replace('\n', ' ')[:40]))
                return
        if len(RE_QUIZSHEET.findall(txt or "")) >= 5:
            skip['quizsheet'] = skip.get('quizsheet', 0) + 1
            print('  剔掉出题清单段（%d 处「第 N 件」）：%s'
                  % (len(RE_QUIZSHEET.findall(txt)), (txt or '')[:40].replace('\n', ' ')))
            return
        for rx in QUIZ_BACK_RES:
            m = rx.search(txt)
            if m:
                skip['quiz'] = skip.get('quiz', 0) + 1
                print('  剔掉反向题题面段（命中「%s」）：%s' % (
                    m.group(0), txt.replace('\n', ' ')[:40]))
                return
        for sid, head, why in DROP_IF:
            if sid == short and txt.startswith(head):
                skip['drop'] = skip.get('drop', 0) + 1
                print('  删掉点名段（%s）：%s' % (why, txt.replace('\n', ' ')[:40]))
                return
        # 2026-12-03 全审第 1 条：原来拿「前 120 字 + 总字数」当键，两段不同的话
        # 只要开头一样长就撞，乙段被当成重复吞掉。改用整段内容的指纹（整串文本本身），
        # 只有真正一模一样的注入才判重。
        key = txt
        if key in seen:
            skip['dup'] += 1
            return
        seen.add(key)
        seg_no += 1
        kept.append((kind, txt, tm))

    for ev in events:
        if not isinstance(ev, dict):
            continue
        t = ev.get('type')
        data = ev.get('data') if isinstance(ev.get('data'), dict) else {}
        tm = ev.get('time') or 0
        if t == 'session':
            created = ev.get('createdAt') or 0
            continue
        if t == 'session/title':
            title = data.get('title') or title
            continue
        if t == 'agent/inbox/spliced':
            for it in data.get('inserted') or []:
                if not isinstance(it, dict):
                    continue
                if it.get('id'):
                    spliced_ids.add(it['id'])
                kind = '木木' if it.get('role') == 'user' else '注入'
                body = flat_text(it.get('content'))
                if body.lstrip().startswith('Agent ') and 'sent a message' in body[:200]:
                    kind = '子代理'
                push(kind, body, tm)
            continue
        if t == 'user/message':
            if data.get('id') in spliced_ids:
                dropped += len(json.dumps(data, ensure_ascii=False))
                continue
            msg = data.get('message') or {}
            txt = flat_text(msg.get('content') if isinstance(msg, dict) else None) or flat_text(data.get('content'))
            push('木木', txt, tm)
            continue
        if t == 'assistant/message':
            msg = data.get('message') or {}
            content = msg.get('content') if isinstance(msg, dict) else None
            if isinstance(content, list):
                for c in content:
                    if not isinstance(c, dict):
                        continue
                    if c.get('type') == 'text':
                        push('二夏', c.get('text') or '', tm)
                    elif c.get('type') == 'reasoning':
                        dropped += len(c.get('text') or '')
            continue
        if t == 'tool/call':
            dropped += len(json.dumps(data, ensure_ascii=False))
            continue
        if t == 'tool/result':
            msg = data.get('message') or {}
            txt = flat_text(msg.get('content') if isinstance(msg, dict) else None)
            flagged = bool(msg.get('isError')) or bool(data.get('error'))
            if flagged or is_error(txt):
                body = txt.strip()[:400]
                if not body and data.get('error'):
                    body = json.dumps(data.get('error'), ensure_ascii=False)[:400]
                push('报错', body, tm)
                dropped += max(0, len(txt) - 400)
            else:
                fact = pick_facts(txt)
                if fact:
                    push('事实', fact, tm)
                    dropped += max(0, len(txt) - len(fact))
                else:
                    dropped += len(txt)
            continue
        if t == 'compaction/summary':
            txt = data.get('summary') or data.get('text') or data.get('markdown') or ''
            if isinstance(txt, dict):
                txt = txt.get('text') or ''
            push('压缩摘要', txt, tm)
            continue
        if t in ('system/message', 'request/header', 'request/context', 'step/start', 'step/end',
                 'turn/start', 'turn/end', 'session-log-deepseek/delivery-accepted'):
            dropped += len(json.dumps(ev, ensure_ascii=False))
            continue
        other_types[t] = other_types.get(t, 0) + 1
        dropped += len(json.dumps(ev, ensure_ascii=False))

    if not kept:
        report_rows.append({'short': short, 'title': title, 'segs': 0, 'kept': 0, 'dropped': dropped, 'empty': True})
        continue

    kept_chars = sum(len(k[1]) for k in kept)
    out_path = os.path.join(corpus_dir, short + '.md')
    date_str = datetime.datetime.fromtimestamp((created or kept[0][2]) / 1000, TZ).strftime('%Y-%m-%d %H:%M')
    header = '# %s | %s | %s\n\n' % (short, title or '(无标题)', date_str)
    main_lines, sub_lines = [], []
    for i, (kind, txt, tm) in enumerate(kept, start=1):
        anchor = '%s-%03d' % (short, i)
        head = txt.replace('\n', ' ').replace('\t', ' ')[:60]
        if is_subagent(txt):
            # 2026-11-08 05:33：认出是子代理就当场吐到隔离语料，主语料不写它。
            # 段号仍按事件流原序排，所以主池里的 anchor 不会因为少了这批而整体前移。
            kind = '子代理'
            sub_lines.append('## [%s] %s %s\n\n%s\n\n' % (anchor, kind, stamp(tm), txt))
        else:
            main_lines.append('## [%s] %s %s\n\n%s\n\n' % (anchor, kind, stamp(tm), txt))
        index_f.write('%s\t%s\t%s\t%s\t%d\t%s\n' % (anchor, short, stamp(tm), kind, len(txt), head))
        kind_count[kind] = kind_count.get(kind, 0) + 1

    if main_lines or not os.path.exists(out_path):
        with open(out_path, 'w', encoding='utf-8', newline='\n') as g:
            g.write(header)
            g.write(''.join(main_lines))
    elif os.path.exists(out_path):
        os.remove(out_path)          # 整册都是子代理：主语料不留空壳
    if sub_lines and 生成子代理:
        os.makedirs(subagent_dir, exist_ok=True)
        with open(os.path.join(subagent_dir, short + '.md'), 'w',
                  encoding='utf-8', newline='\n') as g:
            g.write(header)
            g.write(''.join(sub_lines))

    grand['kept_chars'] += kept_chars
    grand['dropped_chars'] += dropped
    grand['segs'] += len(kept)
    report_rows.append({'short': short, 'title': title or '(无标题)', 'segs': len(kept),
                        'kept': kept_chars, 'dropped': dropped, 'empty': False})

index_f.close()

report_rows.sort(key=lambda r: -r['kept'])
total_chars = grand['kept_chars'] + grand['dropped_chars']
lines = ['# 会话原文剥离总账', '']
lines.append('会话数 %d，保留段落 %d 段，保留 %d 字，原事件流累计 %d 字，保留 %.1f%%。'
             % (len(report_rows), grand['segs'], grand['kept_chars'], total_chars,
                100.0 * grand['kept_chars'] / max(total_chars, 1)))
lines.append('')
lines.append('段落类型：' + '，'.join('%s %d 段' % (k, v) for k, v in sorted(kind_count.items(), key=lambda x: -x[1])))
lines.append('')
lines.append('剔掉的重复注入 %d 次、噪音块 %d 个。' % (skip['dup'], skip['noise']))
lines.append('')
lines.append('## 逐会话')
lines.append('')
lines.append('| 会话 | 标题 | 段数 | 保留字 | 剥掉字 |')
lines.append('| --- | --- | --- | --- | --- |')
for r in report_rows:
    lines.append('| %s | %s | %d | %d | %d |' % (r['short'], r['title'][:28], r['segs'], r['kept'], r['dropped']))
lines.append('')
lines.append('## 未归类的其它事件类型（前 15）')
lines.append('')
for k, v in sorted(other_types.items(), key=lambda x: -x[1])[:15]:
    lines.append('- %s × %d' % (k, v))
lines.append('')

with open(os.path.join(out_dir, 'origin-report.md'), 'w', encoding='utf-8', newline='\n') as f:
    f.write('\n'.join(lines))

print('sessions=%d segs=%d keptChars=%d droppedChars=%d keptPct=%.1f%% dupSkipped=%d noiseSkipped=%d quietSkipped=%d quizSkipped=%d quizsheet=%d namedDropped=%d subagentSkipped=%d'
      % (len(report_rows), grand['segs'], grand['kept_chars'], grand['dropped_chars'],
         100.0 * grand['kept_chars'] / max(total_chars, 1), skip['dup'], skip['noise'],
         skip.get('quiet', 0), skip.get('quiz', 0), skip.get('quizsheet', 0), skip.get('drop', 0),
         skip.get('subagent', 0)))
