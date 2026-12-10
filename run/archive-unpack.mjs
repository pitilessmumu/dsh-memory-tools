// 第二步：从我们自己的副本解包。
//
// 只认 .dsh-switchman\archive\<会话号>.zstd —— 不碰宿主那份。理由：宿主那份随时会被删、被改写，
// 我们的副本是唯一的底。解错了可以重解，底丢了就真没了。
//
// 切帧口径（今晚实测钉死的）：zstd 多帧文件，边写边压，一帧一个批次。
//   按魔数 28 B5 2F FD 找候选切点；某个候选点解不开（被切在三段里）就与后一个候选合并重试。
//   node 的 zstdDecompressSync 只解第一帧、丢尾巴（已实测），所以「最小的能解开的切点」
//   必然是真边界 —— 切短了会抛 unexpected end of file，切长了不可能更小。
//
// 增量：台账记「解到第几字节」，每次只解新长出来的那一段，追加到 events\<会话号>.jsonl。
// 尾巴没解完（宿主正写到一半）就留着，下次接着解，不报错、不跳。
//
// 用法：node archive-unpack.mjs --all
//       node archive-unpack.mjs --sid xxx
//       node archive-unpack.mjs --check     （拿「整份重解一遍」跟盘上的 events 对，验真）
//       node archive-unpack.mjs --rebuild   （events 重解，改名留证）
import { createHash } from 'node:crypto'
import {
  closeSync, existsSync, fsyncSync, mkdirSync, openSync, readFileSync, readdirSync,
  renameSync, statSync, unlinkSync, writeFileSync, writeSync,
} from 'node:fs'
import { join } from 'node:path'
import { zstdDecompressSync } from 'node:zlib'

const WORK = 'C:\\1user\\Documents\\deepseek-harness\\default-workspace\\.dsh-switchman'
const ARCH = process.env.DSH_ARCH_DIR || join(WORK, 'archive')
const EVENTS = join(ARCH, 'events')
const STATE_PATH = join(ARCH, 'unpack-state.json')
const LEDGER = join(ARCH, 'ingest.jsonl')
const LOCK = join(ARCH, '.unpack.lock')
const MAGIC = Buffer.from([0x28, 0xb5, 0x2f, 0xfd])
const LOCK_STALE_MS = 15 * 60 * 1000

const now = () => new Date().toISOString()
const stamp = () => now().replace(/[-:]/g, '').replace('T', '-').slice(0, 15)
const mb = (n) => (n / 1048576).toFixed(2)

function appendDurable(file, buf) {
  const fd = openSync(file, 'a')
  try {
    let w = 0
    while (w < buf.length) w += writeSync(fd, buf, w, buf.length - w)
    fsyncSync(fd)
  } finally {
    closeSync(fd)
  }
}

function ledger(obj) {
  appendDurable(LEDGER, Buffer.from(JSON.stringify({ t: now(), ...obj }) + '\n', 'utf8'))
}

function loadState() {
  if (!existsSync(STATE_PATH)) return { v: 1, sessions: {} }
  try {
    const o = JSON.parse(readFileSync(STATE_PATH, 'utf8'))
    if (!o || typeof o.sessions !== 'object') throw new Error('形状不对')
    return o
  } catch (e) {
    const bak = STATE_PATH + '.bad-' + stamp()
    renameSync(STATE_PATH, bak)
    console.error(`解包台账读不动（${e.message}），已改名留证：${bak}`)
    return { v: 1, sessions: {} }
  }
}

function saveState(st) {
  const tmp = STATE_PATH + '.tmp'
  writeFileSync(tmp, JSON.stringify(st, null, 2), 'utf8')
  renameSync(tmp, STATE_PATH)
}

function takeLock() {
  mkdirSync(EVENTS, { recursive: true })
  for (let i = 0; i < 2; i++) {
    try {
      writeFileSync(LOCK, JSON.stringify({ pid: process.pid, t: now() }), { encoding: 'utf8', flag: 'wx' })
      return true
    } catch {
      let age = Infinity
      try { age = Date.now() - statSync(LOCK).mtimeMs } catch { continue }
      if (age > LOCK_STALE_MS) { try { unlinkSync(LOCK) } catch {}; continue }
      console.error(`另一个解包还在跑（锁 ${Math.round(age / 1000)} 秒前上的），这次不动手。`)
      return false
    }
  }
  return false
}

// ---------- 切帧 ----------

// 从 pos 开始，按候选切点一帧一帧往下解，直到解不动。
// 返回 {chunks: [Buffer...], nextPos, frames, pending}
function walk(buf, pos) {
  const size = buf.length
  if (pos >= size) return { chunks: [], nextPos: pos, frames: 0, pending: 0 }
  const ends = []
  for (let i = pos + 1; i + 4 <= size; i++) {
    if (buf[i] === MAGIC[0] && buf[i + 1] === MAGIC[1] && buf[i + 2] === MAGIC[2] && buf[i + 3] === MAGIC[3]) ends.push(i)
  }
  ends.push(size)

  const chunks = []
  let cur = pos
  let frames = 0
  for (const end of ends) {
    if (end <= cur) continue
    try {
      const d = zstdDecompressSync(buf.subarray(cur, end))
      chunks.push(d)
      cur = end
      frames++
    } catch {
      // 这个候选点是假的（落在压缩数据里），并进下一段重试
    }
  }
  return { chunks, nextPos: cur, frames, pending: size - cur }
}

// ---------- 一个会话 ----------

function unpackOne(st, sid, opts) {
  const zpath = join(ARCH, sid + '.zstd')
  const epath = join(EVENTS, sid + '.jsonl')
  if (!existsSync(zpath)) return { sid, action: 'skip', why: '没有副本' }

  const zsize = statSync(zpath).size
  let s = st.sessions[sid] || null

  // 副本变短（被轮换/重抄过）→ events 也作废重来，不许在两份不同的底之间接
  if (s && zsize < s.zstdOffset) {
    if (existsSync(epath)) renameSync(epath, epath + '.rot-' + stamp())
    ledger({ kind: 'unpack-reset', sid, why: `副本从 ${s.zstdOffset} 缩到 ${zsize}，events 重来` })
    s = null
  }
  if (opts.rebuild) {
    if (existsSync(epath)) renameSync(epath, epath + '.rot-' + stamp())
    ledger({ kind: 'unpack-reset', sid, why: '手工 rebuild' })
    s = null
  }
  if (!s) {
    s = { zstdOffset: 0, frames: 0, bytes: 0, lines: 0, carry: '', firstAt: now(), lastAt: now() }
    st.sessions[sid] = s
    saveState(st)
  }

  const before = s.zstdOffset
  const buf = readFileSync(zpath)
  const r = walk(buf, before)

  // 拼字节、不拼字符串：一个汉字可能正好被帧边界劈成两半，
  // 逐块 toString('utf8') 会解成两个替换符（04bf1d5b 就是这么坏的）。
  // 所以先把上一轮留下的半行字节接上，再取到最后一个换行，最后一次性解码。
  const raw = Buffer.concat([Buffer.from(s.carryB64 || '', 'base64'), ...r.chunks])
  const nl = raw.lastIndexOf(0x0a)
  const body = nl >= 0 ? raw.subarray(0, nl + 1) : Buffer.alloc(0)
  const carry = nl >= 0 ? raw.subarray(nl + 1) : raw
  s.carryB64 = carry.toString('base64')
  delete s.carry

  let appendedChars = 0
  let appendedLines = 0
  if (body.length) {
    appendDurable(epath, body)
    appendedChars = body.length
    for (let i = 0; i < body.length; i++) if (body[i] === 0x0a) appendedLines++
    s.lines += appendedLines
  }
  s.bytes += appendedChars
  s.frames += r.frames
  s.zstdOffset = r.nextPos
  s.lastAt = now()
  s.pending = r.pending
  saveState(st)

  if (appendedChars > 0 || r.frames > 0 || r.pending > 0) {
    ledger({
      kind: 'unpack', sid, frames: r.frames, appendedChars, lines: s.lines,
      zstdOffset: s.zstdOffset, zstdSize: zsize, pending: r.pending, carry: carry.length,
    })
  }

  return {
    sid,
    action: r.frames > 0 ? 'unpacked' : (r.pending > 0 ? 'pending' : 'uptodate'),
    frames: r.frames,
    appendedChars,
    lines: s.lines,
    pending: r.pending,
    zstdOffset: s.zstdOffset,
    zsize,
  }
}

// ---------- 验：整份重解一遍，跟盘上的 events 比 ----------

function checkOne(sid, st) {
  const zpath = join(ARCH, sid + '.zstd')
  const epath = join(EVENTS, sid + '.jsonl')
  if (!existsSync(zpath) || !existsSync(epath)) return { sid, ok: false, why: '缺文件' }
  const buf = readFileSync(zpath)
  const r = walk(buf, 0)
  const full = Buffer.concat(r.chunks).toString('utf8')
  // 台账里可能还压着半行字节（宿主正写到一半），那半行本来就还没进 events
  const carry = Buffer.from((st.sessions[sid] && st.sessions[sid].carryB64) || '', 'base64')
  const onDisk = Buffer.concat([readFileSync(epath), carry]).toString('utf8')
  const a = createHash('sha256').update(full).digest('hex')
  const b = createHash('sha256').update(onDisk).digest('hex')
  const tailOk = r.pending === 0
  return { sid, ok: a === b && tailOk, why: a === b ? (tailOk ? '' : `尾巴还有 ${r.pending} 字节没解`) : '内容不一致' }
}

// ---------- 主流程 ----------

const argv = process.argv.slice(2)
const argSid = (() => { const i = argv.indexOf('--sid'); return i >= 0 ? argv[i + 1] : null })()
const doCheck = argv.includes('--check')
const doRebuild = argv.includes('--rebuild')
const quiet = argv.includes('--quiet')

const all = readdirSync(ARCH).filter((n) => n.endsWith('.zstd')).map((n) => n.slice(0, -'.zstd'.length))
const targets = argSid ? [argSid] : all

if (doCheck) {
  let ok = 0, bad = 0
  const st = loadState()
  for (const sid of targets) {
    const r = checkOne(sid, st)
    if (r.ok) { ok++; console.log(`  ✓ ${sid}  整份重解与盘上 events 逐字节相同`) }
    else { bad++; console.log(`  ✗ ${sid}  ${r.why}`) }
  }
  console.log(`—— 验 ${targets.length} 个：相同 ${ok}，有问题 ${bad}。`)
  process.exitCode = bad ? 1 : 0
} else {
  if (!takeLock()) process.exit(2)
  try {
    const st = loadState()
    const rows = []
    for (const sid of targets) {
      try { rows.push(unpackOne(st, sid, { rebuild: doRebuild })) }
      catch (e) {
        rows.push({ sid, action: 'error', why: e.message })
        ledger({ kind: 'unpack-error', sid, error: e.message })
      }
    }
    saveState(st)
    const bad = rows.filter((r) => r.action === 'error')
    if (!quiet) {
      const un = rows.filter((r) => r.action === 'unpacked')
      let f = 0, ch = 0
      for (const r of rows) { f += r.frames || 0; ch += r.appendedChars || 0 }
      console.log(`解了 ${rows.length} 个：新解 ${un.length} 个（${f} 帧，${mb(ch)} MB 文本），出错 ${bad.length} 个。`)
      for (const r of bad) console.log(`  ✗ ${r.sid}  ${r.why}`)
      for (const r of rows.filter((x) => x.pending > 0)) console.log(`  … ${r.sid} 尾巴还剩 ${r.pending} 字节，下次接着解`)
    }
    process.exitCode = bad.length ? 1 : 0
  } finally {
    try { unlinkSync(LOCK) } catch {}
  }
}
