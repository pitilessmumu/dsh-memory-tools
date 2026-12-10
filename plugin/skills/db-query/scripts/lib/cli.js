'use strict';

/**
 * Strict CLI argument parser
 * Supports --key=value, --key value, boolean flags, and -- to separate SQL/Redis commands
 * Unknown options, duplicate conflicts, out-of-range numbers → fail immediately (fail-closed)
 */

class CliError extends Error {
  constructor(msg) { super(msg); this.name = 'CliError'; }
}

/**
 * Parse CLI arguments and return { options: {}, rest: string[] }
 * @param {string[]} argv - process.argv.slice(2)
 * @param {object} spec - option spec { name: { type, default, min, max, alias } }
 */
function parseCli(argv, spec) {
  const options = {};
  const rest = [];
  const seen = new Set();
  // 2026-12-09：要分开「用户显式给的」和「内置默认值兜的」。原来默认值
  // 直接写进 options，调用方再拿 options.x 去和环境/--env-file 合并时，
  // 默认值会被当成用户显式值，优先级整个反过来（全审：内置默认值盖过环境
  // 和指定文件）。优先级固定：命令行 > 指定文件 > 环境变量 > 内置默认。
  const provided = new Set();

  // Fill in defaults
  for (const [key, def] of Object.entries(spec)) {
    if (def.default !== undefined) options[key] = def.default;
  }
  // 非枚举挂一份显式键：不影响 options 的遍历/序列化，只给
  // config.resolveOption 判断「这条到底该不该压在环境上面」。
  Object.defineProperty(options, '__provided', { value: provided, enumerable: false });

  let i = 0;
  while (i < argv.length) {
    const arg = argv[i];

    // -- separator: everything after it is positional
    if (arg === '--') {
      rest.push(...argv.slice(i + 1));
      break;
    }

    // --option=value or --option value form
    if (arg.startsWith('--')) {
      let key, value;
      const eqIdx = arg.indexOf('=');
      if (eqIdx !== -1) {
        key = arg.slice(2, eqIdx);
        value = arg.slice(eqIdx + 1);
      } else {
        key = arg.slice(2);
        // Look up the option's type in the spec
        const s = findSpec(spec, key);
        if (!s) throw new CliError(`Unknown option: --${key}`);
        if (s.type === 'boolean') {
          value = true;
        } else {
          i++;
          if (i >= argv.length) throw new CliError(`--${key} requires a value`);
          // 2026-12-04：下一项以 "-" 开头就当作另一个选项，不当值吞掉。
          // 否则 `--format --host x` 会把 "--host" 当成 format 的值，报错
          // 还落在格式校验上，看不出是缺值。需要以 "-" 开头的值请用
          // `--key=value` 写法。
          if (typeof argv[i] === 'string' && argv[i].startsWith('-')) {
            throw new CliError(`--${key} requires a value (got option "${argv[i]}" instead)`);
          }
          value = argv[i];
        }
      }

      const resolved = resolveAlias(spec, key);
      if (!resolved) throw new CliError(`Unknown option: --${key}`);

      // Duplicate option check
      if (seen.has(resolved)) throw new CliError(`Duplicate option: --${resolved}`);
      seen.add(resolved);
      // 2026-12-09：记下这条是用户给的，供配置优先级判断（见上方 provided）
      provided.add(resolved);

      const s = spec[resolved];
      options[resolved] = coerceValue(resolved, value, s);
    } else {
      // Non-option argument → positional
      rest.push(arg);
    }
    i++;
  }

  return { options, rest, provided };
}

/** Find an option name in the spec or its aliases */
function findSpec(spec, key) {
  if (spec[key]) return spec[key];
  for (const s of Object.values(spec)) {
    if (s.alias === key) return s;
  }
  return null;
}

/** Resolve an alias to its canonical name */
function resolveAlias(spec, key) {
  if (spec[key]) return key;
  for (const [name, s] of Object.entries(spec)) {
    if (s.alias === key) return name;
  }
  return null;
}

/** Type coercion + bounds checking */
function coerceValue(key, raw, spec) {
  if (spec.type === 'boolean') {
    if (raw === 'true' || raw === true) return true;
    if (raw === 'false' || raw === false) return false;
    throw new CliError(`--${key} expects a boolean, got: ${raw}`);
  }
  if (spec.type === 'integer') {
    const n = Number(raw);
    if (!Number.isInteger(n)) throw new CliError(`--${key} expects an integer, got: ${raw}`);
    if (spec.min !== undefined && n < spec.min) throw new CliError(`--${key} minimum is ${spec.min}, got: ${n}`);
    if (spec.max !== undefined && n > spec.max) throw new CliError(`--${key} maximum is ${spec.max}, got: ${n}`);
    return n;
  }
  if (spec.type === 'string' && spec.choices) {
    const lower = String(raw).toLowerCase();
    if (!spec.choices.includes(lower)) throw new CliError(`--${key} must be one of ${spec.choices.join('|')}, got: ${raw}`);
    return lower;
  }
  return String(raw);
}

module.exports = { parseCli, CliError };
