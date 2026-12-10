// 第一步：照字节。
//
// 只做一件事——把宿主的 session.v4.jsonl.zstd 从「我上次记下的位置」补到「现在文件末尾」，
// 原样追加到 .dsh-switchman\archive\<会话号>.zstd。不解析、不挑段、不认字段。
//
// 为什么只照字节：解包那一步可以出错、可以重写，字节抄错就再也没底了。
// 为什么整份抄不按段抄：zstd 是边写边压的多帧文件，按段切下来的碎片解不开。
//
// 三条铁律（都是防呆，防的是我自己下一次手贱）：
//   一、不覆盖。撞名就改名——副本只要有一份来历说不清，就挪成 .rot-<时间>，重新抄，绝不硬接。
//   二、不解析。这里不许出现 json.parse、不许解 zstd，只许 readSync/writeSync。
//   三、源变短、或开头指纹变了，就当它换了个文件：改名重来，不许接着往后接。
//
// 台账：archive\archive-state.json 记「每个会话抄到第几字节」（每写一块就落盘，崩了只丢一块）；
//       archive\ingest.jsonl 只追加、只记真发生的事（抄了多少、为什么重来）。
//
// 用法：node archive-session.mjs --all
//       node archive-session.mjs --sid session-00000000-0000-4000-8000-000000000000
import { createHash } from 'node:crypto'
import {
  closeSync, existsSync, fsyncSync, mkdirSync, openSync, readFileSync, readdirSync, readSync,
  renameSync, statSync, unlinkSync, writeFileSync, writeSync,
} from 'node:fs'
import { join } from 'node:path'

const SESS_ROOT = process.env.DSH_ARCH_SESS_ROOT || 'C:\\1user\\.dsh\\sessions'
const WORK = 'C:\\1user\\Documents\\deepseek-harness\\default-workspace\\.dsh-switchman'
const ARCH = process.env.DSH_ARCH_DIR || join(WORK, 'archive')
const STATE_PATH = join(ARCH, 'archive-state.json')
const LEDGER = join(ARCH, 'ingest.jsonl')
const LOCK = join(ARCH, '.archive.lock')
const CHUNK = 4 * 1024 * 1024
const HEAD_MAX = 64
const FILE = 'session.v4.jsonl.zstd'
const ZSTD_MAGIC = Buffer.from([0x28, 0xb5, 0x2f, 0xfd])
const LOCK_STALE_MS = 15 * 60 * 1000

const now = () => new Date().toISOString()
const stamp = () => now().replace(/[-:]/g, '').replace('T', '-').slice(0, 15)
const mb = (n) => (n / 1048576).toFixed(2)

function sha256(buf) {
  return createHash('sha256').update(buf).digest('hex')
}

function readHead(file, n) {
  if (n <= 0) return Buffer.alloc(0)
  const fd = openSync(file, 'r')
  try {
    const b = Buffer.alloc(n)
    const got = readSync(fd, b, 0, n, 0)
    return b.subarray(0, got)
  } finally {
    closeSync(fd)
  }
}

function readAt(file, off, n) {
  const fd = openSync(file, 'r')
  try {
    const b = Buffer.alloc(n)
    const got = readSync(fd, b, 0, n, off)
    return b.subarray(0, got)
  } finally {
    closeSync(fd)
  }
}

function appendDurable(file, buf) {
  const fd = openSync(file, 'a')
  try {
    let wrote = 0
    while (wrote < buf.length) wrote += writeSync(fd, buf, wrote, buf.length - wrote)
    fsyncSync(fd) // 写到盘上再算数，不留在页缓存里
  } finally {
    closeSync(fd)
  }
}

function loadState() {
  if (!existsSync(STATE_PATH)) return { v: 1, sessions: {} }
  try {
    const o = JSON.parse(readFileSync(STATE_PATH, 'utf8'))
    if (!o || typeof o !== 'object' || typeof o.sessions !== 'object') throw new Error('形状不对')
    return o
  } catch (e) {
    // 册子读坏了不许当空册子用（那等于全部重来一遍），先改名留证，再由人工看
    const bak = STATE_PATH + '.bad-' + stamp()
    renameSync(STATE_PATH, bak)
    console.error(`台账读不动（${e.message}），已改名留证：${bak}`)
    return { v: 1, sessions: {} }
  }
}

function saveState(state) {
  const tmp = STATE_PATH + '.tmp'
  writeFileSync(tmp, JSON.stringify(state, null, 2), 'utf8')
  renameSync(tmp, STATE_PATH)
}

function ledger(obj) {
  appendDurable(LEDGER, Buffer.from(JSON.stringify({ t: now(), ...obj }) + '\n', 'utf8'))
}

function takeLock() {
  mkdirSync(ARCH, { recursive: true })
  for (let i = 0; i < 2; i++) {
    try {
      writeFileSync(LOCK, JSON.stringify({ pid: process.pid, t: now() }), { encoding: 'utf8', flag: 'wx' })
      return true
    } catch {
      let age = Infinity
      try { age = Date.now() - statSync(LOCK).mtimeMs } catch { continue }
      if (age > LOCK_STALE_MS) {
        try { unlinkSync(LOCK) } catch {}
        continue
      }
      console.error(`另一个备份还在跑（锁 ${Math.round(age / 1000)} 秒前上的），这次不动手。`)
      return false
    }
  }
  console.error('锁拿不到，这次不动手。')
  return false
}

function dropLock() {
  try { unlinkSync(LOCK) } catch {}
}

// ---------- 会话清单 ----------

function listSessions() {
  const out = new Map()
  const dirs = (dir) => {
    try {
      return readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name)
    } catch {
      return []
    }
  }
  for (const proj of dirs(SESS_ROOT)) {
    const pdir = join(SESS_ROOT, proj)
    for (const sid of dirs(pdir)) {
      const file = join(pdir, sid, FILE)
      try {
        if (statSync(file).isFile()) out.set(sid, file)
      } catch {}
    }
  }
  return out
}

// ---------- 一个会话 ----------

function rotate(dstPath, sid, state, reason) {
  let moved = null
  if (existsSync(dstPath)) {
    moved = `${dstPath}.rot-${stamp()}`
    renameSync(dstPath, moved)
  }
  delete state.sessions[sid]
  ledger({ kind: 'reset', sid, reason, moved })
  return moved
}

function archiveOne(state, sid, srcPath) {
  const dstPath = join(ARCH, sid + '.zstd')
  let srcSize
  try { srcSize = statSync(srcPath).size } catch (e) {
    return { sid, action: 'skip', why: '源不在：' + e.code }
  }

  let s = state.sessions[sid] || null
  const diskDst = existsSync(dstPath) ? statSync(dstPath).size : 0
  const notes = []

  // 铁律三：源变短 = 换了个文件，不许硬接
  if (s && srcSize < s.srcBytes) {
    rotate(dstPath, sid, state, `源变短 ${s.srcBytes}→${srcSize}，整份重来`)
    s = null
    notes.push('源变短重来')
  }

  // 册子和盘上对不上：盘上是事实，但只接受「确实是源的前缀」那一份
  if (s && s.dstBytes !== diskDst) {
    let ok = false
    if (diskDst > s.dstBytes && diskDst <= srcSize) {
      const a = readAt(dstPath, 0, diskDst)
      const b = readAt(srcPath, 0, diskDst)
      ok = a.length === b.length && a.equals(b)
    }
    if (ok) {
      s.dstBytes = diskDst
      s.srcBytes = diskDst
      saveState(state)
      notes.push(`按盘上长度校正 ${diskDst}`)
    } else {
      rotate(dstPath, sid, state, `副本长度与册子对不上（册子 ${s.dstBytes} / 盘上 ${diskDst}）`)
      s = null
      notes.push('对不上重来')
    }
  }

  // 来历不明的副本不许信
  if (!s && existsSync(dstPath)) {
    rotate(dstPath, sid, state, `没有册子的副本（${diskDst} 字节），来历说不清`)
    notes.push('无名副本改名')
  }

  // 铁律三的另一半：开头指纹变了，就是另一个文件
  if (s && s.headLen > 0 && s.headSha256) {
    const head = readHead(srcPath, Math.min(s.headLen, srcSize))
    if (head.length !== s.headLen || sha256(head) !== s.headSha256) {
      rotate(dstPath, sid, state, '开头指纹变了，来源不是同一个文件')
      s = null
      notes.push('指纹变了重来')
    }
  }

  if (!s) {
    s = {
      srcPath, srcBytes: 0, dstBytes: 0, headLen: 0, headSha256: null,
      firstAt: now(), lastAt: now(), appends: 0, restarts: notes.length,
    }
    state.sessions[sid] = s
    saveState(state)
  }

  const before = s.dstBytes
  let appended = 0
  let chunks = 0
  while (s.dstBytes < srcSize) {
    const n = Math.min(CHUNK, srcSize - s.dstBytes)
    const buf = readAt(srcPath, s.dstBytes, n)
    if (buf.length === 0) break
    appendDurable(dstPath, buf)
    s.dstBytes += buf.length
    s.srcBytes = s.dstBytes
    appended += buf.length
    chunks++
    if (s.headLen === 0 && s.dstBytes > 0) {
      const head = readHead(dstPath, Math.min(HEAD_MAX, s.dstBytes))
      s.headLen = head.length
      s.headSha256 = sha256(head)
    }
    s.lastAt = now()
    s.appends = (s.appends || 0) + 1
    saveState(state) // 每块都落盘：崩在下一块之前，最多重抄 4MB
  }

  // 新起一份时看一眼开头是不是 zstd 魔数（只是报一声，不拦、不改字节）
  if (before === 0 && s.dstBytes >= 4) {
    const m = readHead(dstPath, 4)
    if (!m.equals(ZSTD_MAGIC)) notes.push('开头不是 zstd 魔数 ' + m.toString('hex'))
  }

  if (appended > 0 || notes.length) {
    ledger({
      kind: 'copy', sid, srcPath, srcBytes: srcSize, appendedBytes: appended,
      dstBytes: s.dstBytes, chunks, notes,
    })
  }

  return {
    sid,
    action: appended > 0 ? 'copied' : (notes.length ? 'repaired' : 'uptodate'),
    appended,
    dstBytes: s.dstBytes,
    srcSize,
    notes,
  }
}

// ---------- 主流程 ----------

const argv = process.argv.slice(2)
const argSid = (() => {
  const i = argv.indexOf('--sid')
  return i >= 0 ? argv[i + 1] : null
})()
const all = argv.includes('--all') || !argSid
const quiet = argv.includes('--quiet')

mkdirSync(ARCH, { recursive: true })
if (!takeLock()) process.exit(2)

try {
  const state = loadState()
  const map = listSessions()
  const targets = all ? [...map.keys()] : [argSid]
  const rows = []
  for (const sid of targets) {
    const src = map.get(sid)
    if (!src) {
      rows.push({ sid, action: 'skip', why: '宿主里没有这个会话' })
      continue
    }
    try {
      rows.push(archiveOne(state, sid, src))
    } catch (e) {
      rows.push({ sid, action: 'error', why: e.message })
      ledger({ kind: 'error', sid, error: e.message })
    }
  }
  saveState(state)

  const bad = rows.filter((r) => r.action === 'error')
  if (!quiet) {
    const copied = rows.filter((r) => r.action === 'copied')
    const repaired = rows.filter((r) => r.action === 'repaired')
    let total = 0
    for (const r of rows) total += r.appended || 0
    console.log(`会话 ${rows.length} 个：新抄 ${copied.length} 个（${mb(total)} MB），修整 ${repaired.length} 个，出错 ${bad.length} 个。`)
    for (const r of [...copied, ...repaired, ...bad]) {
      const line = r.action === 'error'
        ? `  ✗ ${r.sid}  ${r.why}`
        : `  · ${r.sid}  抄了 ${mb(r.appended)} MB，副本现有 ${mb(r.dstBytes)} MB / 源 ${mb(r.srcSize)} MB${r.notes && r.notes.length ? '  [' + r.notes.join(';') + ']' : ''}`
      console.log(line)
    }
  }
  process.exitCode = bad.length ? 1 : 0
} finally {
  dropLock()
}
