/** Shared <DSH_HOME> derivation. Explicit env override wins (with ~
 * expansion), else the per-user default. Mirrors the host's own
 * resolution order (dsh-home-paths' resolveDshHome), so plugin-side file
 * lookups (attachments store, session projcache records) land on the same
 * directories the host reads and writes. */
import { homedir } from "node:os";
import { join, resolve } from "node:path";

/** Best-effort <DSH_HOME> derivation: explicit env override wins, else
 * the per-user default. */
export function dshHome() {
	// 2026-12-04：先 trim 再使用。原来只用 trim() 判空，随后 resolve 的
	// 仍是带空白的原串，显式根前后有空格时解析到错误目录；空串按未设置算。
	const env = typeof process.env.DSH_HOME === "string" ? process.env.DSH_HOME.trim() : "";
	if (env !== "") {
		const expanded = env.startsWith("~") ? join(homedir(), env.slice(1)) : env;
		return resolve(expanded);
	}
	return join(homedir(), ".dsh");
}
