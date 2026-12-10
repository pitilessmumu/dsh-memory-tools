// 四步一条龙：照字节 → 解 → 切 → 包书挡出 chunks。
//
// 顺序不许换：先照后解，解崩了底还在；先解后照，解崩了没底可退。
// 每一步各自带台账，这一步挂了不影响上一步的成果——所以中途失败不是灾难，重跑就行。
//
// 用法：node archive-run.mjs             （全部会话）
//       node archive-run.mjs --sid xxx   （只跑一个）
// 压缩之后的钩子就调这一条，别在宿主里另写一套。
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

const HERE = 'C:\\1user\\Documents\\deepseek-harness\\default-workspace\\.dsh-switchman\\run'
const argv = process.argv.slice(2)
const sidArg = (() => { const i = argv.indexOf('--sid'); return i >= 0 ? ['--sid', argv[i + 1]] : ['--all'] })()
const quiet = argv.includes('--quiet') ? ['--quiet'] : []

const steps = [
  ['照字节', 'archive-session.mjs'],
  ['解包  ', 'archive-unpack.mjs'],
  ['切片  ', 'archive-slice.mjs'],
  ['包书挡', 'archive-ingest.mjs'],
]

let failed = 0
for (const [label, file] of steps) {
  const t0 = Date.now()
  let code = 0
  try {
    execFileSync(process.execPath, [join(HERE, file), ...sidArg, ...quiet], { stdio: 'inherit' })
  } catch (e) {
    code = typeof e.status === 'number' ? e.status : 1
  }
  const ms = Date.now() - t0
  if (code !== 0) {
    failed++
    console.log(`  ✗ ${label} 失败（退出码 ${code}），后面几步继续跑，这一步重跑就行`)
  } else if (!quiet.length) {
    console.log(`  ✓ ${label} ${ms} ms`)
  }
}
process.exitCode = failed ? 1 : 0
