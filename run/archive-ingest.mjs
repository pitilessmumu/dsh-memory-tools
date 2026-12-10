// 第四步：入库前的一刀 —— 包书挡，出 chunks。
//
// 书挡名字挂「听的人」，不挂说话的人：
//   木木说的话，听的人是二夏 → 「二夏，我对你讲：」…「二夏，我说完了。」
//   二夏说的话，听的人是木木 → 「木木，我对你讲：」…「木木，我说完了。」
// 这样切片进了库，自带身份，不会再出现「这句话是谁说的」要靠猜的情况。
//
// 包书挡只加在两头，正文一个字不动（不删空格、不改标点、不截断）。
// 入库（写进 mem.db 的 segments/seg_fts）下一步再做：那要跟插件自己的分词口径对齐，
// 半套写进去会把检索分数搅坏，所以这一刀只出「已包好书挡的成品」，不碰库。
//
// 用法：node archive-ingest.mjs --all
//       node archive-ingest.mjs --sid xxx
import {
  appendFileSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, statSync, writeFileSync,
} from 'node:fs'
import { join } from 'node:path'

const WORK = 'C:\\1user\\Documents\\deepseek-harness\\default-workspace\\.dsh-switchman'
const ARCH = process.env.DSH_ARCH_DIR || join(WORK, 'archive')
const TALK = join(ARCH, 'talk')
const CHUNKS = join(ARCH, 'chunks')
const STATE_PATH = join(ARCH, 'ingest-state.json')
const LEDGER = join(ARCH, 'ingest.jsonl')

const OPEN = {
  user: '二夏，我对你讲：\n',
  assistant: '木木，我对你讲：\n',
}
const CLOSE = {
  user: '\n二夏，我说完了。',
  assistant: '\n木木，我说完了。',
}

const now = () => new Date().toISOString()

function saveState(st) {
  const tmp = STATE_PATH + '.tmp'
  writeFileSync(tmp, JSON.stringify(st, null, 2), 'utf8')
  renameSync(tmp, STATE_PATH)
}

function loadState() {
  if (!existsSync(STATE_PATH)) return { v: 1, sessions: {} }
  try {
    const o = JSON.parse(readFileSync(STATE_PATH, 'utf8'))
    if (!o || typeof o.sessions !== 'object') throw new Error('形状不对')
    return o
  } catch (e) {
    renameSync(STATE_PATH, STATE_PATH + '.bad-' + Date.now())
    console.error(`入库台账读不动（${e.message}），已改名留证`)
    return { v: 1, sessions: {} }
  }
}

function wrap(role, text) {
  const o = OPEN[role]
  const c = CLOSE[role]
  if (!o || !c) throw new Error('不知道这种角色怎么包：' + role)
  return o + text + c
}

const argv = process.argv.slice(2)
const i = argv.indexOf('--sid')
const only = i >= 0 ? argv[i + 1] : null
const all = readdirSync(TALK).filter((n) => n.endsWith('.jsonl')).map((n) => n.slice(0, -'.jsonl'.length))
const targets = only ? [only] : all

mkdirSync(CHUNKS, { recursive: true })
const st = loadState()
const rows = []

for (const sid of targets) {
  const tpath = join(TALK, sid + '.jsonl')
  if (!existsSync(tpath)) { rows.push({ sid, action: 'skip', why: '没有切片' }); continue }
  const tsize = statSync(tpath).size
  const prev = st.sessions[sid]
  if (prev && prev.talkSize === tsize) { rows.push({ sid, action: 'uptodate', chunks: prev.chunks, chars: prev.chars }); continue }

  const segs = readFileSync(tpath, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l))
  const out = []
  let n = 0
  let chars = 0
  for (const s of segs) {
    n++
    const text = wrap(s.role, s.text)
    chars += text.length
    out.push(JSON.stringify({
      anchor: `${sid}#${n}`,
      sid,
      n,
      kind: s.role,
      src: s.src,
      time: s.time || null,
      turn: s.turn ?? null,
      seqFrom: s.seqFrom,
      seqTo: s.seqTo,
      chars: text.length,
      text,
    }))
  }
  const cpath = join(CHUNKS, sid + '.jsonl')
  const tmp = cpath + '.tmp'
  writeFileSync(tmp, out.join('\n') + (out.length ? '\n' : ''), 'utf8')
  renameSync(tmp, cpath)

  st.sessions[sid] = {
    talkSize: tsize,
    chunks: out.length,
    userChunks: segs.filter((s) => s.role === 'user').length,
    asstChunks: segs.filter((s) => s.role === 'assistant').length,
    chars,
    updatedAt: now(),
  }
  saveState(st)
  rows.push({ sid, action: 'wrapped', chunks: out.length, chars, user: st.sessions[sid].userChunks, asst: st.sessions[sid].asstChunks })
}

const changed = rows.filter((r) => r.action === 'wrapped')
let totalChunks = 0
let totalChars = 0
for (const r of rows) { totalChunks += r.chunks || 0; totalChars += r.chars || 0 }
console.log(`包了 ${changed.length} 个会话；共 ${totalChunks.toLocaleString()} 段、${totalChars.toLocaleString()} 字（已含书挡）。`)

if (changed.length) {
  const line = JSON.stringify({
    t: now(), kind: 'chunks', sessions: changed.length, chunks: totalChunks, chars: totalChars,
    status: 'ok', note: '已包书挡，未写 mem.db（等分词口径对齐）',
  }) + '\n'
  appendFileSync(LEDGER, line, 'utf8')
}

if (changed.length <= 3) {
  for (const r of changed) {
    const first = readFileSync(join(CHUNKS, r.sid + '.jsonl'), 'utf8').split('\n').filter(Boolean)[0]
    // 2026-11-08 补：空会话（一段都切不出来）时 first 是 undefined，JSON.parse 直接抛
    // "undefined" is not valid JSON——这一步挂了整条链就报失败，其实书挡早写好了，只是印不出摘要。
    if (!first) {
      console.log(`  · ${r.sid}  0 段（空会话，书挡为空文件）`)
      continue
    }
    const o = JSON.parse(first)
    console.log(`  · ${r.sid}  ${r.chunks} 段 / ${r.chars} 字；第一段开头：`)
    console.log('      ' + o.text.slice(0, 120).replace(/\n/g, ' / '))
  }
}
