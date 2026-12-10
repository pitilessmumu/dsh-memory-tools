#!/usr/bin/env node
'use strict';

/**
 * MySQL read-only query entry point
 * Pipeline: CLI parsing → SQL read-only validation → connect (read-only txn + timeout) → query → output → rollback & close
 * Security: client-side timer + server-side MAX_EXECUTION_TIME as dual safeguards; always ROLLBACK
 */

const fs = require('fs');
const path = require('path');

// ── Internal modules ──
const { parseCli, CliError } = require('./lib/cli');
const { loadEnvFile, resolveOption, ConfigError, sanitizeTarget, safeMessage, buildTlsOptions } = require('./lib/config');
const { validateMysqlSql, ReadonlyError } = require('./lib/mysql-readonly');
const { formatMysqlTable, formatJson } = require('./lib/output');

// ── CLI option spec ──
const MYSQL_SPEC = {
  host:              { type: 'string', default: '127.0.0.1' },
  port:              { type: 'integer', default: 3306, min: 1, max: 65535 },
  user:              { type: 'string', default: undefined },
  password:          { type: 'string', default: undefined },
  database:          { type: 'string', default: undefined },
  tls:               { type: 'boolean', default: false },
  'ca-file':         { type: 'string', default: undefined },
  'connect-timeout-ms': { type: 'integer', default: 5000, min: 1000, max: 30000 },
  'timeout-ms':      { type: 'integer', default: 10000, min: 1000, max: 60000 },
  'max-rows':        { type: 'integer', default: 200, min: 1, max: 5000 },
  'max-value-bytes': { type: 'integer', default: 4096, min: 256, max: 1048576 },
  format:            { type: 'string', default: 'table', choices: ['table', 'json'] },
  'env-file':        { type: 'string', default: undefined },
  'validate-only':   { type: 'boolean', default: false },
  file:              { type: 'string', default: undefined },
};

const ENV_PREFIX = 'DB_QUERY_MYSQL_';

/** Read SQL from a file (plain text, max 64KiB) */
function readSqlFile(filePath) {
  const resolved = path.resolve(filePath);
  if (!fs.existsSync(resolved)) throw new Error(`SQL file not found: ${resolved}`);
  const stat = fs.statSync(resolved);
  if (stat.size > 64 * 1024) throw new Error(`SQL file exceeds 64KiB: ${resolved}`);
  return fs.readFileSync(resolved, 'utf8');
}

/** Print validation result (--validate-only mode) */
function printValidation(checked) {
  process.stderr.write(`✓ Validation passed: ${checked.kind}${checked.limitInjected ? ' (LIMIT injected for truncation)' : ''}\n`);
  process.stderr.write(`Processed SQL:\n${checked.sql}\n`);
}

/** Count positional placeholders (`?`) in SQL, skipping quoted strings,
 *  backtick identifiers and comments (-- line, # line, block comment).
 *  2026-12-04：位置参数按顺序绑定，个数必须和 `?` 对上；字符串/注释里的
 *  `?` 不是占位符，数错会误报。错误/缺参由调用方统一报出，不静默。 */
function countPositionalPlaceholders(sql) {
  let count = 0;
  for (let i = 0; i < sql.length; i++) {
    const ch = sql[i];
    // Quoted string or backtick identifier: skip to the closing quote,
    // honouring backslash escapes and doubled-quote escapes.
    if (ch === "'" || ch === '"' || ch === '`') {
      const quote = ch;
      i++;
      while (i < sql.length) {
        const inner = sql[i];
        if (inner === '\\' && quote !== '`') { i += 2; continue; }
        if (inner === quote) {
          if (sql[i + 1] === quote) { i += 2; continue; }
          break;
        }
        i++;
      }
      continue;
    }
    // `--` only starts a comment when followed by whitespace (MySQL rule);
    // `a--b` is two minus signs, not a comment.
    if (ch === '-' && sql[i + 1] === '-' && (i + 2 >= sql.length || /\s/.test(sql[i + 2]))) {
      while (i < sql.length && sql[i] !== '\n') i++;
      continue;
    }
    if (ch === '#') {
      while (i < sql.length && sql[i] !== '\n') i++;
      continue;
    }
    if (ch === '/' && sql[i + 1] === '*') {
      i += 2;
      while (i < sql.length && !(sql[i] === '*' && sql[i + 1] === '/')) i++;
      i++;
      continue;
    }
    if (ch === '?') count++;
  }
  return count;
}

/** Execute the query with a timeout (client-side timer + server-side MAX_EXECUTION_TIME as dual safeguards) */
function queryWithTimeout(conn, sql, params, timeoutMs) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      // Client-side timeout: destroy the connection to stop server transmission
      conn.destroy();
      reject(new Error(`Query timed out (${timeoutMs}ms)`));
    }, timeoutMs);

    // 2026-12-04：占位符的参数按顺序整批下发；无参数时不传第二个实参。
    const running = Array.isArray(params) && params.length > 0 ? conn.query(sql, params) : conn.query(sql);
    running
      .then(result => { clearTimeout(timer); resolve(result); })
      .catch(err => { clearTimeout(timer); reject(err); });
  });
}

/** Roll back safely (ignore errors so the connection always closes) */
async function safeRollback(conn) {
  try { await conn.query('ROLLBACK'); } catch (_) { /* ignore errors such as no active transaction */ }
}

/** Close the connection safely */
async function safeClose(conn) {
  try { await conn.end(); } catch (_) { /* ignore errors such as connection already closed */ }
}

// ── Main ──
async function main() {
  const { options, rest } = parseCli(process.argv.slice(2), MYSQL_SPEC);

  // SQL source check: --file and a positional argument are mutually exclusive
  if (options.file && rest.length > 0) {
    throw new CliError('--file and a positional SQL argument cannot both be given');
  }
  if (!options.file && rest.length === 0) {
    throw new CliError('SQL must be provided (positional argument or --file)');
  }

  // Read the SQL (before any connection setup)
  const rawSql = options.file ? readSqlFile(options.file) : rest[0];

  // 2026-12-04：`--` 后的第一个位置参数是 SQL，其余的是位置绑定参数。
  // 先数 SQL 里的 `?`：个数一致就按顺序全用；不一致就明确报出 N/M，
  // 绝不静默只取第一个，也不把多个参数空格拼进 SQL。
  const positionalParams = options.file ? [] : rest.slice(1);
  const placeholderCount = countPositionalPlaceholders(rawSql);
  if (positionalParams.length !== placeholderCount) {
    throw new CliError(
      `SQL has ${placeholderCount} positional placeholder(s) but ${positionalParams.length} positional argument(s) were given — ` +
        'pass exactly one argument per ? placeholder, or switch to named parameters (:name)',
    );
  }

  // Read-only validation (fully offline, independent of connection parameters)
  // 2026-12-09：解析出来的键就叫 max-rows；原来读的是 options.maxRows，
  // 永远 undefined，于是用户给的 --max-rows 白给、固定走默认 200
  // （全审：解析了行数上限却取另一个属性名）。
  const maxRows = options['max-rows'];
  let checked = validateMysqlSql(rawSql, { maxRows });

  // --validate-only: pure offline validation, no credential resolution, no connection
  if (options['validate-only']) {
    return printValidation(checked);
  }

  // ── Connection path below: requires connection parameters ──
  // Fix: env file loading must happen before the required user/database checks,
  // otherwise credentials provided by the env file are not visible
  const envPairs = loadEnvFile(options['env-file']);

  // Merge environment overrides (resolveEnvNumber uniformly enforces bounds,
  // so env files cannot bypass hard limits)
  // 2026-12-09：统一走 resolveOption，优先级 命令行 > --env-file > 环境变量 >
  // 内置默认；parseCli 填的默认值不能当用户显式值（全审：默认值盖过环境）。
  const resolveOpt = (envKey, key) => resolveOption(envPairs, envKey, MYSQL_SPEC, key, options);
  const host = resolveOpt(ENV_PREFIX + 'HOST', 'host');
  const port = resolveOpt(ENV_PREFIX + 'PORT', 'port');
  const user = resolveOpt(ENV_PREFIX + 'USER', 'user');
  const password = resolveOpt(ENV_PREFIX + 'PASSWORD', 'password');
  const database = resolveOpt(ENV_PREFIX + 'DATABASE', 'database');

  // user is required; database is optional — the first triage step is often
  // SHOW DATABASES / SELECT 1 / db-prefixed table queries with no default db;
  // MySQL itself reports ER_NO_DB_ERROR when a table query omits the database
  if (!user) throw new CliError('Missing user (provide via --user, DB_QUERY_MYSQL_USER, environment variable, or env file)');
  if (!database) {
    process.stderr.write('(no database specified: only queries that need no default db will work, e.g. SHOW DATABASES / SELECT 1 / db-prefixed tables)\n');
  }

  const maxRowsResolved = resolveOpt(ENV_PREFIX + 'MAX_ROWS', 'max-rows');
  const maxValueBytes = resolveOpt('DB_QUERY_MAX_VALUE_BYTES', 'max-value-bytes');
  const timeoutMs = resolveOpt(ENV_PREFIX + 'TIMEOUT_MS', 'timeout-ms');
  const connectTimeoutMs = resolveOpt(ENV_PREFIX + 'CONNECT_TIMEOUT_MS', 'connect-timeout-ms');

  // 2026-12-09：上面那次校验发生在读环境之前（--validate-only 不能碰凭据），
  // 生效上限 maxRowsResolved 可能已被 --env-file/环境变量改掉；LIMIT 要按
  // 同一个生效上限重新注入，截断判断才对得上真正取回的行数。
  if (maxRowsResolved !== maxRows) {
    checked = validateMysqlSql(rawSql, { maxRows: maxRowsResolved });
  }

  // Print sanitized target (confirm the destination before connecting; never expose the password)
  const target = sanitizeTarget({ host, port, user, database });
  process.stderr.write(`→ MySQL ${target}\n`);

  // Load mysql2 lazily (only when a connection is needed)
  const mysql = require('mysql2/promise');

  const conn = await mysql.createConnection({
    host,
    port,
    user,
    password: password || undefined,
    database,
    connectTimeout: connectTimeoutMs,
    multipleStatements: false,   // explicitly disabled; do not rely on driver defaults
    supportBigNumbers: true,
    bigNumberStrings: true,     // keep BIGINT/DECIMAL as strings for precision
    decimalNumbers: false,
    dateStrings: true,          // keep dates as server-side text
    ...(options.tls || options['ca-file']
      ? { ssl: buildTlsOptions(options['ca-file']) || { rejectUnauthorized: true } }
      : {}),
  });

  const startMs = Date.now();
  try {
    // Server-side read-only transaction (unsupported versions raise an error;
    // fail-closed, no silent downgrade)
    await conn.query('SET SESSION TRANSACTION READ ONLY');
    await conn.query('SET SESSION MAX_EXECUTION_TIME = ?', [timeoutMs]);
    await conn.query('START TRANSACTION READ ONLY');

    const [rows, fields] = await queryWithTimeout(conn, checked.sql, positionalParams, timeoutMs);
    const elapsedMs = Date.now() - startMs;

    // Detect truncation (LIMIT injected a maxRowsResolved+1 sentinel row).
    // 2026-12-09：上限只认实际生效的 maxRowsResolved（CLI/文件/环境任一给出），
    // 注入 LIMIT 和这里的截断判断用同一个数，不再出现「取了 200 条却说没截断」。
    const truncated = checked.limitInjected && rows.length > maxRowsResolved;
    const displayRows = truncated ? rows.slice(0, maxRowsResolved) : rows;

    if (options.format === 'json') {
      // JSON to stdout, status to stderr, so stdout stays valid JSON
      process.stdout.write(JSON.stringify({
        source: 'mysql',
        target,
        elapsedMs,
        count: truncated ? maxRowsResolved : rows.length,
        truncated,
        result: displayRows,
      }, null, 2) + '\n');
    } else {
      process.stdout.write(formatMysqlTable(displayRows, fields, {
        maxRows: maxRowsResolved,
        maxValueBytes,
        truncated,
      }) + '\n');
    }

    process.stderr.write(`✓ ${rows.length} row(s)${truncated ? ' (truncated)' : ''} in ${elapsedMs}ms\n`);
  } finally {
    // Always ROLLBACK, never COMMIT (defensive: guarantees no transaction is left open)
    await safeRollback(conn);
    await safeClose(conn);
  }
}

main().catch(e => {
  if (e instanceof CliError || e instanceof ReadonlyError || e instanceof ConfigError) {
    process.stderr.write('✗ ' + e.message + '\n');
  } else {
    process.stderr.write('✗ ' + safeMessage(e) + '\n');
  }
  process.exit(1);
});
