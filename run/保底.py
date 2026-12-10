#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""保底层：给轴的正文（正本）留一份老的、可靠的那份底。

保底层是什么：
  正本第一次裁出一天，这里就落下那一份；以后永远是那一份。
  正本后来补行、填占位、记一笔，保底照旧不动——不覆盖，也不报错，静静跳过。
  这些改动跟保底没关系：改动只活在玻璃（原行/新行）和轴改动清单里。
  真要用的时候，拿老的这份当底，按改动流程一笔笔往上一靠，就回到原来那个轴。

为什么只许新增、不许改写：
  保底层的用处就是「出事时还能拿回来」。
  如果它也允许改写，坏数据一进来会把好数据一起改掉，两份一起坏，就没底了。
  所以第一次落下是什么样，以后就永远是什么样，只准往里加新的天。

四个开关：
  --放 [--天 YYYY-MM-DD]  把正本放进保底层。不给天就全过一遍。
                          没有的放进去；已经有一模一样的跳过；
                          正本改过、字节不一样的，不覆盖不报错，只在日志里说一句。
                          全成功退 0。
  --核                    只读核对保底文件与账簿 sha256 对不对得上。
                          对不上说明有人绕过程序手改了保底，退 1。
                          账簿没有或空的退 2（量不出来不许报绿）。
  --列                    列出各天、字节、放于什么时候，末行报合计。
  --试                    夹具。临时目录改道跑一遍，不碰真的 E 盘保底层。

退回码：0 正常；1 核对不过或写坏；2 量不出来。

硬规矩：
  本程序绝不写正本，只读。
  保底层文件写成只读属性，防止手滑。
  写文件一律二进制，保证一字不差。
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

脚本 = Path(__file__).resolve()
SW = 脚本.parent.parent  # .dsh-switchman

真保底根 = Path(r'E:\1home\backups\二夏-轴底')
天文件名 = re.compile(r'^(\d{4}-\d{2}-\d{2})\.md$')


class 账坏(Exception):
    """账簿读不懂。宁可停下，也不拿坏账去改文件。"""


def 保底根():
    v = os.environ.get('ERXIA_MASTER', '').strip()
    return Path(v) if v else 真保底根


def 保底轴目录():
    return 保底根() / '轴'


def 账簿路径():
    return 保底根() / '印.json'


def 正本目录():
    """正本在 <SW>\\axis\\正本\\轴。
    ERXIA_MEM 是夹具用的改道口，指向「正本根」。
    顺手容一手：万一把它指到上层临时根，也能自己往下找一层。
    """
    v = os.environ.get('ERXIA_MEM', '').strip()
    if not v:
        return SW / 'axis' / '正本' / '轴'
    p = Path(v)
    if (p / '轴').is_dir() or not (p / 'axis' / '正本' / '轴').is_dir():
        return p / '轴'
    return p / 'axis' / '正本' / '轴'


def 现在():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def 读字节(路径):
    with open(路径, 'rb') as f:
        return f.read()


def 写字节(路径, 数据):
    Path(路径).parent.mkdir(parents=True, exist_ok=True)
    with open(路径, 'wb') as f:
        f.write(数据)


def 算sha(数据):
    return hashlib.sha256(数据).hexdigest()


def 算文件sha(路径):
    h = hashlib.sha256()
    with open(路径, 'rb') as f:
        for 块 in iter(lambda: f.read(1 << 20), b''):
            h.update(块)
    return h.hexdigest()


def 设只读(路径):
    os.chmod(路径, stat.S_IREAD)


def 是只读(路径):
    模式 = os.stat(路径).st_mode
    return (模式 & stat.S_IWRITE) == 0 or not os.access(路径, os.W_OK)


def 空账():
    return {'说明': '二夏轴的保底层账簿。一天一行，只增不改。', '版本': 1, '天': {}}


def 读账簿():
    """没有或空的返回 None；读不懂的抛账坏。"""
    p = 账簿路径()
    if not p.is_file():
        return None
    raw = 读字节(p)
    if not raw.strip():
        return None
    try:
        d = json.loads(raw.decode('utf-8'))
    except Exception as e:
        raise 账坏(f'账簿读不懂：{p}（{e}）')
    if not isinstance(d, dict) or not isinstance(d.get('天'), dict):
        raise 账坏(f'账簿形状不对：{p}')
    for 天, 行 in d['天'].items():
        if not isinstance(行, dict) or not 行.get('sha256'):
            raise 账坏(f'账簿这行不对：{p}（{天}）')
    return d


def 存账簿(d):
    p = 账簿路径()
    p.parent.mkdir(parents=True, exist_ok=True)
    文本 = json.dumps(d, ensure_ascii=False, indent=2) + '\n'
    临时 = p.with_name(p.name + '.tmp')
    with open(临时, 'w', encoding='utf-8', newline='\n') as f:
        f.write(文本)
    os.replace(临时, p)


def 记一行(账, 天, 文件路径):
    """账簿给这天记一行。行的 sha 按盘上那份算，记的是保底的真实样子。"""
    raw = 读字节(文件路径)
    账['天'][天] = {
        '天': 天,
        '字节': len(raw),
        'sha256': 算sha(raw),
        '放于': 现在(),
        '来源': str(正本目录() / f'{天}.md'),
    }
    存账簿(账)


def 正本的天():
    d = 正本目录()
    if not d.is_dir():
        return []
    天们 = []
    for p in d.iterdir():
        m = 天文件名.match(p.name)
        if m and p.is_file():
            天们.append(m.group(1))
    return sorted(天们)


def 保底的天():
    d = 保底轴目录()
    if not d.is_dir():
        return []
    天们 = []
    for p in d.iterdir():
        m = 天文件名.match(p.name)
        if m and p.is_file():
            天们.append(m.group(1))
    return sorted(天们)


def 命令放(指定天=None):
    源目录 = 正本目录()
    if not 源目录.is_dir():
        print(f'正本目录不存在，没东西可放：{源目录}')
        return 2

    if 指定天:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', 指定天):
            print(f'--天 要写成 2026-11-11 这样：{指定天}')
            return 2
        if not (源目录 / f'{指定天}.md').is_file():
            print(f'正本里没有这天：{指定天}（{源目录}）')
            return 2
        天们 = [指定天]
    else:
        # 2026-11-15 06:57 木木定：一天一份、一天过完了再放。今天还没过完，先不放——
        # 凌晨放进去的就是半截（11-12 那份只有 830 字节，正本 22745，就是这么来的）。
        今天 = datetime.now().strftime('%Y-%m-%d')
        全部 = 正本的天()
        天们 = [d for d in 全部 if d < 今天]
        if len(天们) != len(全部):
            print(f'今天（{今天}）还没过完，先不放；等它长完再放。')

    if not 天们:
        print(f'正本里一天都没有，没什么可放的：{源目录}')
        return 2

    try:
        账 = 读账簿()
    except 账坏 as e:
        print(str(e))
        print('账簿不动，先修账再放。（退 2）')
        return 2
    if 账 is None:
        账 = 空账()

    新放 = 老的 = 没变 = 0
    失败 = False

    for 天 in 天们:
        源 = 源目录 / f'{天}.md'
        源字节 = 读字节(源)
        目标 = 保底轴目录() / f'{天}.md'

        if not 目标.is_file():
            # 保底层还没有这份：落下去，锁上只读，记一行
            写字节(目标, 源字节)
            if 读字节(目标) != 源字节:
                print(f'写下去校验不过：{天}（保底层那份和正本不一样，要人看）')
                失败 = True
                continue
            设只读(目标)
            记一行(账, 天, 目标)
            新放 += 1
            print(f'放了：{天}（{len(源字节)} 字节）')
            continue

        # 已经有了：这份就是老的，永远不动
        底字节 = 读字节(目标)
        if 底字节 != 源字节:
            老的 += 1
            if 账['天'].get(天) is None:
                # 文件早就在、账簿缺行：按老那份补一行，不改文件
                记一行(账, 天, 目标)
            print(f'{天} 正本已改过，保底保持老的那份')
            continue

        # 字节一样，看账簿这行在不在
        if 账['天'].get(天) is None:
            记一行(账, 天, 目标)
            print(f'补账：{天}（文件早就在，账簿补一行）')
        没变 += 1

    合计 = len(保底的天())
    print('')
    print(f'新放 {新放} 天，老的不动 {老的} 天，没变 {没变} 天，保底层合计 {合计} 天')
    return 1 if 失败 else 0


def 命令核():
    try:
        账 = 读账簿()
    except 账坏 as e:
        print(str(e))
        print('量不出来，不算通过。（退 2）')
        return 2
    if not 账 or not 账.get('天'):
        print('保底层账簿没有或者空的，量不出来，不算通过。（退 2）')
        return 2

    坏 = []
    for 天 in sorted(账['天']):
        行 = 账['天'][天]
        目标 = 保底轴目录() / f'{天}.md'
        if not 目标.is_file():
            坏.append(f'{天}：保底层缺这个文件')
            continue
        实际 = 算文件sha(目标)
        if 实际 != 行.get('sha256'):
            坏.append(f'{天}：sha256 对不上（账簿记 {行.get("sha256")}，文件是 {实际}）')

    没放的 = sorted(set(正本的天()) - set(账['天']))
    # 2026-11-12 00:33 木木定：保底「自动对齐」，今天这一天不许拿来报错——
    # 11-12 的轴是刚建的、还没长内容，没有底是应然。今天之前的没底才叫真漏。
    今天 = datetime.now().strftime('%Y-%m-%d')
    漏了 = [天 for 天 in 没放的 if 天 < 今天]
    今天的 = [天 for 天 in 没放的 if 天 >= 今天]

    print(f'保底层账簿记了 {len(账["天"])} 天。')
    if 坏:
        print('核对不过：')
        for x in 坏:
            print('  ' + x)
    else:
        print('核对过了：账簿里的天，保底文件都在，sha256 都对得上。')
    print('正本里有、保底层里没有的天：'
          + ('、'.join(没放的) if 没放的 else '（没有）')
          + f'（共 {len(没放的)} 天）')
    if 漏了:
        print('这些是今天之前的，真漏了，得补：' + '、'.join(漏了))
    if 今天的:
        print('今天就这些：' + '、'.join(今天的) + '——这天还没结，等它长完再放，不算漏。')
    return 1 if (坏 or 漏了) else 0


def 命令列():
    try:
        账 = 读账簿() or 空账()
    except 账坏 as e:
        print(str(e))
        print('账簿读不懂，只能按盘上的文件列。（放于 会空着）')
        账 = 空账()

    目录 = 保底轴目录()
    天们 = sorted(set(保底的天()) | set(账['天']))
    if not 天们:
        print('保底层里一天都没有。合计 0 天，0 字节。')
        return 0

    总 = 0
    for 天 in 天们:
        p = 目录 / f'{天}.md'
        行 = 账['天'].get(天, {})
        if p.is_file():
            字节 = p.stat().st_size
            备注 = ''
        else:
            字节 = 行.get('字节', 0)
            备注 = '（账簿有，盘上没有）'
        总 += 字节
        print(f'{天}  {字节:>9} 字节  放于 {行.get("放于") or "—"}{备注}')
    print(f'合计 {len(天们)} 天，共 {总} 字节')
    return 0


def 跑一次(参数, 环境):
    r = subprocess.run([sys.executable, str(脚本)] + 参数, env=环境,
                       capture_output=True, encoding='utf-8', errors='replace')
    出 = (r.stdout or '') + (r.stderr or '')
    return r.returncode, 出


def 清临时(根):
    根 = Path(根)
    for p in 根.rglob('*'):
        try:
            if p.is_file():
                os.chmod(p, stat.S_IWRITE)
        except OSError:
            pass
    shutil.rmtree(根, ignore_errors=True)


def 命令试():
    print('保底夹具：全在临时目录里改道跑，不碰真的 E 盘保底层，也不碰真正本。')

    根 = Path(tempfile.mkdtemp(prefix='二夏保底试-'))
    源根 = 根 / 'axis' / '正本'
    源目录 = 源根 / '轴'
    底根 = 根 / '保底'

    # 真保底层的账簿，跑前记一笔，跑完比对，证明没碰
    真账 = 真保底根 / '印.json'
    真账前 = (真账.is_file(),
            真账.stat().st_mtime_ns if 真账.is_file() else 0,
            真账.stat().st_size if 真账.is_file() else 0)

    内容 = {
        '2026-11-01': '第一天的轴。\n第二行。\n'.encode('utf-8') + b'\x00\xff\r\n',
        '2026-11-02': '第二天的轴。\n'.encode('utf-8'),
    }
    结果 = []

    def 查(名, 条件, 细节=''):
        结果.append((名, bool(条件), 细节))

    try:
        源目录.mkdir(parents=True, exist_ok=True)
        for 天, 数据 in 内容.items():
            写字节(源目录 / f'{天}.md', 数据)
        # 诱饵：改动记录不是天，不该被当成正本
        写字节(源目录 / '2026-11-03-改动.md', '改动记录，不是天。\n'.encode('utf-8'))

        环境 = dict(os.environ)
        环境.update({
            'ERXIA_MASTER': str(底根),
            'ERXIA_MEM': str(源根),
            'PYTHONUTF8': '1',
            'PYTHONIOENCODING': 'utf-8',
        })

        目标1 = 底根 / '轴' / '2026-11-01.md'
        目标2 = 底根 / '轴' / '2026-11-02.md'
        账p = 底根 / '印.json'

        # 1 首次放
        rc, 出 = 跑一次(['--放'], 环境)
        查('首次 --放 退 0', rc == 0, f'rc={rc} 出={出.strip()[:160]}')
        查('首次放两天，字节一字不差',
           '新放 2 天' in 出 and 目标1.is_file() and 目标2.is_file()
           and 读字节(目标1) == 内容['2026-11-01']
           and 读字节(目标2) == 内容['2026-11-02'],
           f'出={出.strip()[:200]}')
        查('保底那份带只读属性', 是只读(目标1) and 是只读(目标2))
        查('改动记录没被当成一天', not (底根 / '轴' / '2026-11-03.md').is_file())

        # 2 再放一次
        rc2, 出2 = 跑一次(['--放'], 环境)
        查('再放一次全「没变」，退 0',
           rc2 == 0 and '没变 2 天' in 出2 and '新放 0 天' in 出2
           and '老的不动 0 天' in 出2,
           f'rc={rc2} 出={出2.strip()[:200]}')

        # 3 记下 mtime，等下证明反复放不动它
        老mtime = 目标1.stat().st_mtime_ns
        老sha = 算文件sha(目标1)

        # 4 正本这天补了一行：保底不许动、不许报错、退 0
        新内容1 = 内容['2026-11-01'] + '补了一行。\n'.encode('utf-8')
        写字节(源目录 / '2026-11-01.md', 新内容1)
        rc4, 出4 = 跑一次(['--放'], 环境)
        查('正本改过后 --放 不覆盖、不报错、退 0',
           rc4 == 0 and '老的不动 1 天' in 出4
           and '正本已改过，保底保持老的那份' in 出4,
           f'rc={rc4} 出={出4.strip()[:240]}')
        查('保底字节仍是第一次那份',
           读字节(目标1) == 内容['2026-11-01'] and 算文件sha(目标1) == 老sha)
        查('账簿没跟着改（还记着老那份）',
           json.loads(账p.read_text(encoding='utf-8'))['天']['2026-11-01']['sha256'] == 老sha)

        # 5 反复放多次，保底文件一个字节不动、mtime 也不动
        跑一次(['--放'], 环境)
        rc5, 出5 = 跑一次(['--放'], 环境)
        查('反复放多次都退 0，保底 mtime 不变',
           rc5 == 0 and 目标1.stat().st_mtime_ns == 老mtime
           and 读字节(目标1) == 内容['2026-11-01'],
           f'rc={rc5} mtime={目标1.stat().st_mtime_ns} 老={老mtime}')

        # 6 列
        rc6, 出6 = 跑一次(['--列'], 环境)
        查('--列 报出天数、放于与合计',
           rc6 == 0 and '2026-11-01' in 出6 and '最后' not in 出6
           and '放于' in 出6 and '合计 2 天' in 出6,
           f'rc={rc6} 出={出6.strip()[:240]}')

        # 7 有人绕过程序手改保底文件：核 要红
        os.chmod(目标1, stat.S_IWRITE)
        写字节(目标1, '被人手改了。\n'.encode('utf-8'))
        rc7, 出7 = 跑一次(['--核'], 环境)
        查('手改保底文件后 --核 退 1 并指出那天',
           rc7 == 1 and '2026-11-01' in 出7, f'rc={rc7} 出={出7.strip()[:240]}')

        # 8 账簿删了
        账p.unlink()
        rc8, 出8 = 跑一次(['--核'], 环境)
        查('账簿没了，--核 退 2', rc8 == 2, f'rc={rc8} 出={出8.strip()[:160]}')

        # 9 真保底层没碰着
        真账后 = (真账.is_file(),
                真账.stat().st_mtime_ns if 真账.is_file() else 0,
                真账.stat().st_size if 真账.is_file() else 0)
        查('真的 E 盘保底层没被碰过', 真账前 == 真账后,
           f'前天={真账前} 后天={真账后}')

    finally:
        清临时(根)

    通过 = sum(1 for _, ok, _ in 结果 if ok)
    不过 = len(结果) - 通过
    for 名, ok, 细节 in 结果:
        print(('  OK  ' if ok else '  不过 ') + 名 + ('' if ok else f'  —— {细节}'))
    print(f'{通过} 过 {不过} 不过')
    return 1 if 不过 else 0


def main():
    for 流 in (sys.stdout, sys.stderr):
        try:
            流.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

    分析 = argparse.ArgumentParser(
        add_help=True,
        description='二夏轴的保底层：第一次落下什么样，以后永远什么样。')
    组 = 分析.add_mutually_exclusive_group(required=True)
    组.add_argument('--放', dest='放', action='store_true', help='把正本放进保底层')
    组.add_argument('--核', dest='核', action='store_true', help='只读核对账簿与文件')
    组.add_argument('--列', dest='列', action='store_true', help='列出保底层各天')
    组.add_argument('--试', dest='试', action='store_true', help='夹具，临时目录里跑')
    分析.add_argument('--补齐', dest='补齐', action='store_true',
                      help='跟 --核 一起用：先把缺的天自动放上（含今天），再核')
    分析.add_argument('--天', dest='天', default=None, help='只放这一天，YYYY-MM-DD')
    参数 = 分析.parse_args()

    if 参数.补齐 and not 参数.核:
        print('--补齐 只跟 --核 一起用（--核 --补齐）。')
        return 2

    if 参数.天 and not 参数.放:
        print('--天 只跟 --放 一起用。')
        return 2
    if 参数.放:
        return 命令放(参数.天)
    if 参数.核:
        if 参数.补齐:
            码 = 命令放()
            if 码 not in (0, 1):
                return 码
            print('')
        return 命令核()
    if 参数.列:
        return 命令列()
    return 命令试()


if __name__ == '__main__':
    sys.exit(main())
