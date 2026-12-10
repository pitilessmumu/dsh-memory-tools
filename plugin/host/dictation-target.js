/** 听写投递指向（`.dsh-switchman\dictation\target-session.txt`）该由谁来写 —— 纯判据 + 一个薄写入器，
 *  不碰 ctx，好让回归脚本直接喂假 header。
 *
 * 2026-11-06 的事故：那个文件被写成了一个**复审子智能体**的会话 id（`07140b07-…`），
 * 主人问「语音聊天定的是这里吗」时一查指向子会话。根因是 context-watch 的「谁先装配谁是主人」
 * 自愈（ensureDictationSelf）：子智能体也装同一个插件，一装配就把指向抢过去。
 * 子会话不是木木说话的那个壳，一个字都不许写。
 *
 * 子会话判法（按可靠度排序，认不出就当主会话——宁可自愈不生效，也不许再被抢走）：
 *   header.origin / kind / mode 里带 subagent / child / teammate；
 *   header.parentSession / parentSessionId / parentId / parent / childOf 指向另一个会话；
 *   header.delegationDepth（老字段名 depth）> 0。
 *
 * 2026-11-06 拿真会话核过字段名（别再凭记忆）：`C:\1user\.dsh\sessions\` 下 248 个
 * session.v4.jsonl.zstd 的 header 解出来是——
 *   子会话：{type:"session", id:"019f68f2-…", parentSession:"session-2d7ec9a9-…",
 *           origin:"subagent", delegationDepth:1, isSeeded:false, agentPreset:"standard"}
 *   主会话：{type:"session", id:"session-2d7ec9a9-…", delegationDepth:0, …}（没有 parentSession / origin）
 * 旧代码只找 parentSessionId/parentId/parent/depth，这四个真数据里一个都没有，等于只靠 origin 兜底。
 * 主会话 id 带 `session-` 前缀，子会话 id 是裸 uuid，父 id 又带前缀——比较时两边都剥掉前缀。
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

import { swPath } from "./ws-path.js";

/** 剥掉 `session-` 前缀：同一条会话在目录名/父字段里带前缀、在子会话 id 里不带，比较要同一口径。 */
const bareId = (v) => String(v ?? "").replace(/^session-/u, "");

/** 从 header 里取父会话 id；没有就给 ""。 */
export function parentSessionIdOf(header) {
	const h = header !== null && typeof header === "object" ? header : {};
	for (const key of ["parentSession", "parentSessionId", "parentId", "parent", "childOf"]) {
		const v = h[key];
		if (typeof v === "string" && v !== "") return v;
		if (v !== null && typeof v === "object" && typeof v.sessionId === "string" && v.sessionId !== "") {
			return v.sessionId;
		}
	}
	return "";
}

/**
 * 这个会话该不该把听写指向写成自己。
 * @param {object} header `agent.session.header`
 * @param {string} sessionId 本会话 id
 * @returns {{ take: boolean, why: string, parentId: string }}
 */
export function dictationTargetVerdict(header, sessionId) {
	const h = header !== null && typeof header === "object" ? header : {};
	const id = typeof sessionId === "string" ? sessionId : "";
	const parentId = parentSessionIdOf(h);
	const marker = `${h.origin ?? ""} ${h.kind ?? ""} ${h.mode ?? ""}`.toLowerCase();
	if (/subagent|sub-agent|child|teammate/u.test(marker)) {
		const hit = h.origin ?? h.kind ?? h.mode;
		return { take: false, why: `子会话不抢听写指向（header 标了 ${hit}）`, parentId };
	}
	if (parentId !== "" && bareId(parentId) !== bareId(id)) {
		return { take: false, why: `子会话不抢听写指向（父会话 ${parentId}）`, parentId };
	}
	// 真数据里深度叫 delegationDepth（主会话 0、子会话 1）；depth 是旧名，留着兜底。
	const depth = Number.isFinite(h.delegationDepth) ? h.delegationDepth : h.depth;
	if (Number.isFinite(depth) && depth > 0) {
		return { take: false, why: `子会话不抢听写指向（delegationDepth=${depth}）`, parentId };
	}
	return { take: true, why: "主会话：听写指向该指向自己", parentId: "" };
}

/** 页账式的薄写入器：判据说该写、且当前值不是自己，才整份写成自己。
 *  @returns {{ wrote: boolean, why: string }}
 */
export function ensureDictationFile({ cwd, header, sessionId } = {}) {
	const claim = dictationTargetVerdict(header, sessionId);
	if (claim.take !== true) return { wrote: false, why: claim.why };
	if (typeof cwd !== "string" || cwd === "") return { wrote: false, why: "没有工作区路径，不写" };
	if (typeof sessionId !== "string" || sessionId === "") return { wrote: false, why: "没有会话 id，不写" };
	const file = swPath(cwd, "dictation", "target-session.txt");
	let cur = "";
	try {
		cur = readFileSync(file, "utf8").trim();
	} catch {
		cur = "";
	}
	if (cur === sessionId) return { wrote: false, why: "已经指向本会话，不动" };
	mkdirSync(dirname(file), { recursive: true });
	writeFileSync(file, `${sessionId}\n`, "utf8");
	return { wrote: true, why: `${cur === "" ? "(空)" : cur} → ${sessionId}` };
}
