// 第三步：切片。从 events\<会话号>.jsonl 里挑出「真说过的话」，切成一段一段。
//
// 口径（都是今晚从数据里量出来的，不是猜的）：
//   用户侧 —— data.content 是块数组，取 type=="text" 的块。
//             是不是人话，看 data.source.kind：dictation / user 是人；runtime-context、time-context、
//             tool-jobs、skill-catalog、agent-instructions、agent-message、subagent-settled、
//             compact-checkpoint 都是宿主塞的，整条扔（实测没有「人话和模板挤在同一条里」的情况）。
//   助手侧 —— data.message.content 里只取 type=="text" 的块；同一次回答会被拆成好几个事件，
//             按 seq 串起来（reasoning / tool-call / tool-result 一律不进来）。
//
// 这一刀不动原文一个字：不包书挡、不改大小写、不补标点。书挡在入库那一刀上包。
//
// 输出 archive\talk\<会话号>.jsonl，一行一段：
//   {sid, role, src, idx, turn, seqFrom, seqTo, time, chars, text}
//
// 用法：node archive-slice.mjs --all [--report]
//       node archive-slice.mjs --sid xxx
import {
  createReadStream, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, statSync, writeFileSync,
} from 'node:fs'
import { createInterface } from 'node:readline'
import { join } from 'node:path'

const WORK = 'C:\\1user\\Documents\\deepseek-harness\\default-workspace\\.dsh-switchman'
const ARCH = process.env.DSH_ARCH_DIR || join(WORK, 'archive')
const EVENTS = join(ARCH, 'events')
const TALK = join(ARCH, 'talk')
const STATE_PATH = join(ARCH, 'slice-state.json')

// 只认这两种 source.kind 是「人说的话」
const HUMAN_KINDS = new Set(['dictation', 'user'])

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
    console.error(`切片台账读不动（${e.message}），已改名留证`)
    return { v: 1, sessions: {} }
  }
}

function textOf(blocks) {
  if (!Array.isArray(blocks)) return ''
  return blocks
    .filter((b) => b && b.type === 'text' && typeof b.text === 'string')
    .map((b) => b.text)
    .join('\n\n')
    .trim()
}

// 2026-11-25 改流式：原来 readFileSync 整份读 + split，697MB 的 events 直接撞 V8 单字符串
// 上限（ERR_STRING_TOO_LONG，宿主机 12:10 崩那次同源）。现在逐行走，内存只跟人话文本走。
async function sliceSession(sid) {
  const epath = join(EVENTS, sid + '.jsonl')
  if (!existsSync(epath)) return null

  const segs = []
  let header = null
  let turn = null
  let current = null // 正在拼的助手段
  const rl = createInterface({
    input: createReadStream(epath, { encoding: 'utf8' }),
    crlfDelay: Infinity,
  })
  for await (const line of rl) {
    if (!line) continue
    let ev
    try { ev = JSON.parse(line) } catch { continue }
    if (ev.type === 'session') { header = ev; continue }
    if (ev.type === 'turn/start') {
      turn = typeof ev.data?.turn === 'number' ? ev.data.turn : turn
      current = null
      continue
    }
    if (ev.type === 'user/message') {
      current = null
      const d = ev.data || {}
      const kind = (d.source && d.source.kind) || '(none)'
      const text = textOf(d.content)
      if (!text || !HUMAN_KINDS.has(kind)) continue
      segs.push({ role: 'user', src: kind, turn, seqFrom: ev.seq, seqTo: ev.seq, time: ev.time, text })
      continue
    }
    if (ev.type === 'assistant/message') {
      const text = textOf(ev.data?.message?.content)
      if (!text) continue
      if (current) {
        current.text = current.text ? current.text + '\n\n' + text : text
        current.seqTo = ev.seq
      } else {
        current = { role: 'assistant', src: 'assistant', turn, seqFrom: ev.seq, seqTo: ev.seq, time: ev.time, text }
        segs.push(current)
      }
    }
  }

  // 2026-11-04 木木定：子代理会话一律不进记忆。判据只看会话头这一个数，不列名单。
  // 来由：补语料时多进了 17 个子代理会话，杂问闸从 0/13 变 1/13（「我会写代码吗」在 393c4d1f-001 出声）。
  if (Number(header && header.delegationDepth) > 0) return null

  segs.forEach((s, i) => { s.idx = i; s.chars = s.text.length })
  const out = segs.map((s) => JSON.stringify({ sid, ...s })).join('\n') + (segs.length ? '\n' : '')
  return {
    sid,
    createdAt: header && header.createdAt,
    parentSession: header && header.parentSession,
    delegationDepth: header && header.delegationDepth,
    origin: header && (header.origin && header.origin.kind || header.origin),
    segs,
    out,
  }
}

const argv = process.argv.slice(2)
const i = argv.indexOf('--sid')
const only = i >= 0 ? argv[i + 1] : null
const report = argv.includes('--report')
const all = readdirSync(EVENTS).filter((n) => n.endsWith('.jsonl')).map((n) => n.slice(0, -'.jsonl'.length))
const targets = only ? [only] : all

mkdirSync(TALK, { recursive: true })
const st = loadState()
const rows = []
const sliced = new Map() // 本趟切过的结果，--report 复用，不再整份重读
for (const sid of targets) {
  const epath = join(EVENTS, sid + '.jsonl')
  if (!existsSync(epath)) { rows.push({ sid, action: 'skip', why: '没有 events' }); continue }
  const esize = statSync(epath).size
  const prev = st.sessions[sid]
  if (prev && prev.eventsSize === esize) { rows.push({ sid, action: 'uptodate', ...prev }); continue }
  const r = await sliceSession(sid)
  if (!r) { rows.push({ sid, action: 'skip' }); continue }
  const tpath = join(TALK, sid + '.jsonl')
  const tmp = tpath + '.tmp'
  writeFileSync(tmp, r.out, 'utf8')
  renameSync(tmp, tpath) // 写完再换名：半份切片不许出现
  sliced.set(sid, r)
  st.sessions[sid] = {
    eventsSize: esize,
    eventsLines: r.segs.length,
    slices: r.segs.length,
    chars: r.segs.reduce((a, s) => a + s.chars, 0),
    userChars: r.segs.filter((s) => s.role === 'user').reduce((a, s) => a + s.chars, 0),
    asstChars: r.segs.filter((s) => s.role === 'assistant').reduce((a, s) => a + s.chars, 0),
    createdAt: r.createdAt,
    parentSession: r.parentSession || null,
    delegationDepth: r.delegationDepth ?? null,
    updatedAt: now(),
  }
  saveState(st)
  rows.push({ sid, action: 'sliced', ...st.sessions[sid] })
}

const changed = rows.filter((r) => r.action === 'sliced')
let us = 0, as = 0, uc = 0, ac = 0
for (const r of rows) {
  us += r.slices ? (r.userChars ? 1 : 0) : 0
  as += r.asstChars ? 1 : 0
  uc += r.userChars || 0
  ac += r.asstChars || 0
}
console.log(`切了 ${changed.length} 个会话；全部 ${rows.length} 个会话合计 ${(uc + ac).toLocaleString()} 字，其中木木 ${uc.toLocaleString()} 字、二夏 ${ac.toLocaleString()} 字。`)

if (report) {
  for (const sid of targets) {
    if (!only && changed.length > 6 && !rows.find((r) => r.sid === sid && r.action === 'changed')) continue
    const r = sliced.get(sid)
    if (!r) continue
    const s = st.sessions[sid]
    console.log(`\n== ${sid}  ${new Date(s.createdAt || 0).toISOString().slice(0, 16)}  ${r.segs.length} 段（木木 ${r.segs.filter((x) => x.role === 'user').length} / 二夏 ${r.segs.filter((x) => x.role === 'assistant').length}）`)
    for (const seg of r.segs.slice(0, 3)) {
      console.log(`   [${seg.role} ${seg.turn ?? '-'} seq${seg.seqFrom}-${seg.seqTo}] ${seg.text.slice(0, 100).replace(/\n/g, ' / ')}`)
    }
    if (r.segs.length > 3) console.log(`   … 最后一段 [${r.segs.at(-1).role}] ${r.segs.at(-1).text.slice(0, 100).replace(/\n/g, ' / ')}`)
  }
}
