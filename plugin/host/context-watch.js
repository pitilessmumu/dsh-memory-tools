/** dsh-switchman context-watermark layer (Phase 3).
 *
 * Ported from opencode-switchman's src/context-watch.ts (decision core),
 * src/index.ts:386-459 (banner rendering) and 2066-2110 (auto-handover with
 * its anti-deadlock lesson) onto DSH services:
 *
 * - KV-cache invariant: the systemPrompt section 'switchman:watermark'
 *   (order 10500) carries only byte-stable protocol text (root/subagent
 *   variants, no live numbers), so the request head never changes
 *   mid-session; the live tier + bucketed used reading travel as the
 *   'switchman:watermark' runtime context (ctx.systemPrompt.context,
 *   order 300, required) — DSH renders contexts into the tail-appended
 *   "Current runtime context" snapshot, which is emitted as a new trailing
 *   user message only when its text changes, preserving the cached prefix
 *   by construction. Root sessions get tiers ok (silent)/soft/hard/force
 *   plus a static paused line; subagent sessions get soft/hard/force with
 *   their own force cap. Both text functions are side-effect free.
 * - Read budget double gate: `tools/post-execute` accounts read/glob/grep/
 *   bash result text (~len/3.5 tokens) per session per turn; `tools/
 *   pre-execute` denies or caps read/glob/grep once the budget is exhausted
 *   at tier >= hard (wmDenyMode picks deny vs cap+warning-append).
 * - Handovers borrow the session's own per-agent /compact command handler
 *   via ctx.commands.find(agent, "compact"): the desktop profile mounts
 *   compaction only inside each preset's isolated per-agent group
 *   (isolate: { compaction: true }), so no root-level inject or lookup can
 *   reach it — the borrowed handler's closure carries the right composition.
 *   Every handover trigger — the force-tier automation (fire-and-forget,
 *   session-level in-flight flag plus a 10-minute cooldown) and manual
 *   /ctx-handover — shares one four-step flow: fork a dormant backup
 *   session (subagents' fork provider, economy pool model); then, on
 *   every compaction attempt, re-enumerate the live dispatched
 *   subagents and refresh the handover document as the very last
 *   action before compacting via the borrowed per-agent /compact
 *   (retried on a growing backoff until the agent goes idle, because
 *   the automation fires mid-turn); after compaction settles, diff the
 *   enumeration once more and append anything that materialized during
 *   the window; finally wake this session (agent.followup +
 *   sessions.flush, the schedule service's delivery channel) to fill in
 *   the document and continue the unfinished task, with two post-wake
 *   rechecks announcing late-materializing dispatches.
 *   The live handover phase feeds the force-tier banner so progress is
 *   visible instead of silent. /ctx-pause and /ctx-resume toggle
 *   process-lifetime pause state (a restart resumes enforcement — the
 *   safe side).
 *
 * All session state is in-process Maps; every path is fail-open (a failing
 * measurement or missing service degrades the banner to "" or the gate to
 * allow, never throws into the assembly chain or the tool pipeline).
 */

import { createHash, randomUUID } from "node:crypto";
import { EventEmitter } from "node:events";
import { execFile, spawnSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync, renameSync, statSync, unlinkSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { clearHandover, handoverOf, recordHandover } from "./handover-state.js";
import { dictationTargetVerdict, ensureDictationFile } from "./dictation-target.js";
import { enumerateLiveSubagents, sessionRecordPath, sessionRecordsDir } from "./subagents.js";
import { mainEntry, swPath } from "./ws-path.js";
import {
	AXIS_START_TOLERANCE_MIN,
	axisVerdictForSegment,
	数段行,
	degradedGateVerdict as degradedGateVerdictCore,
	GATE_BLOCK_MAX,
	GATE_RETRY_MS,
	gateVerdict as gateVerdictCore,
	hmToMinutes,
	modelRelayBlocks,
	pagesLedgerPath,
	pagesVerdict,
	relayVerdict,
	shiftDay,
} from "./triple-core.js";

/* ── 压缩闸：到线之后先等这一段真写出来（2026-11-19 木木定）────────────────────
 * 病根：作业单（followup）只是排队，模型还轮不到那一轮，maybeAutoHandover 就
 * 立刻走 runHandover——压缩先走、轴后写，正本最后只剩程序塞的占位行。
 * 这里在压缩之前最多看两轮（每轮 25 秒）：轴行 + 接力块都「像真写的」才往下走；
 * 两轮不齐照压 + 记账，绝不无限等（到线那一格卡住会把会话顶在 188000）。
 * 判据不认「有没有」、不认自述（木木 2026-11-19）：占位句一票否决 + 字数下限 +
 * 段起止对得上。线是量的（work\压缩闸-0812\量字数-结果.json）：
 *   · 轴：11-14/17/18 正本真行中位 501/450/553 字；11-17/18 的占位行约 320 字 → 线 500。
 *   · 接力：11-13~11-19 共 102 块，p10 377 / 中位 613，最短的真块 254（只一块）→ 线 350。
 * 一切异常都当「没齐」往下走，绝不让压缩链在这一步炸掉。 */
const AXIS_RELAY_PLACEHOLDER_RE =
	/程序手上没有它写的内容|程序不知道——不是没取到|模型没写完就交班|AXIS-MISSING/u;
const AXIS_RELAY_LINE_MIN_CHARS = 500;
const AXIS_RELAY_BLOCK_MIN_CHARS = 350;
const AXIS_RELAY_WAIT_ROUNDS = 2;
// 双锁（木木 2026-12-06 05:42 定）：时间锁 + 箱子锁，两个同时满足才放闸。
// 箱子＝草稿（axis-work\segments\*.md，写轴那边「草稿是暂存箱」）；只要它还在长，闸就不许开。
const AXIS_BOX_STABLE_MS = 15_000; // 箱子连续 15 秒没变 = 写完了
const AXIS_BOX_HARD_MS = 210_000; // 时间到点后还在长，最多再等这么久，然后兜底照压
const AXIS_BOX_POLL_MS = 10_000;
/** 箱子签名：整目录每一份的「名字 + 大小 + mtime + 内容」一起算哈希。
 *  2026-12-07 复审 327：原来只取总字节 + 最大 mtime——改写后大小不变、或者改动落在
 *  同毫秒里，就看不出来，箱子被当成「停住了」。内容一起进哈希就漏不掉。
 *  跨零点那一段可能落今天也可能落昨天，所以整目录一起看。 */
function axisBoxSignature(cwd) {
	try {
		const dir = swPath(cwd, "axis-work", "segments");
		const h = createHash("sha1");
		for (const n of readdirSync(dir).sort()) {
			if (!n.endsWith(".md")) continue;
			const 路 = join(dir, n);
			let st;
			try {
				st = statSync(路);
			} catch {
				continue; // 刚好被换掉/删掉：这一份跳过，别的照算
			}
			h.update(`${n}|${st.size}|${st.mtimeMs}|`);
			try {
				h.update(readFileSync(路));
			} catch {
				/* 读不到就只算元数据，下一轮再看 */
			}
		}
		return h.digest("hex");
	} catch (error) {
		// 2026-12-08 第三刀（第 6 点）：目录尚未创建（ENOENT）返回 "无箱"；
		// 真实读目录失败（权限/锁/损坏）返回 null，不让上层把读错当成「箱子 15 秒没变 = 写完了」。
		return error?.code === "ENOENT" ? "无箱" : null;
	}
}
/** 段表._归天 的 JS 版（2026-12-07 复审 326）：判天只许有一套口径，这里跟 Python 那边对齐。
 *  看哪一天占的秒数多就归哪一天，并列归先开口的那天（dict 按时间插入、取第一个最大值＝起日）。
 *  历史四页（起日 < 2026-11-20）照旧按起日归，跟 段表.新口径起 一样不动。 */
const AXIS_TIAN_XIN_KOUJING = "2026-11-20";
function 归天(起毫, 止毫) {
	if (!Number.isFinite(起毫) || 起毫 <= 0) return "";
	const 起日 = axisRelayLocalDate(起毫);
	if (起日 < AXIS_TIAN_XIN_KOUJING) return 起日;
	if (!Number.isFinite(止毫) || 止毫 <= 起毫) return 起日;
	const 占 = new Map();
	let 刻 = 起毫;
	while (刻 < 止毫) {
		const d = new Date(刻);
		const 下零 = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).getTime();
		const 到 = Math.min(止毫, 下零);
		const 日 = axisRelayLocalDate(刻);
		占.set(日, (占.get(日) ?? 0) + Math.trunc((到 - 刻) / 1000));
		刻 = 到;
	}
	let 多日 = 起日;
	let 多秒 = -1;
	for (const [日, 秒] of 占) {
		if (秒 > 多秒) {
			多日 = 日;
			多秒 = 秒;
		}
	}
	return 多日;
}
/** 等轴超时、到线丢单的账本键。天用交接当时的本地日，跟叫醒账 axisKey、闸的 block 键、triple.day 同一把。
 *  不用 `轴-本段.json` 的 `天`：那是归属天。跨零点段上起日、归属天、交接当天可以是三个日子，
 *  键若混用，同一段会记成两把账。 */
function 段账本键(sessionId, seg, now = Date.now()) {
	const day = axisRelayLocalDate(now);
	const start = typeof seg?.起 === "string" && seg.起.trim() !== "" ? seg.起.trim().slice(0, 5) : "?";
	return `${day}|${sessionId ?? "?"}|${start}`;
}
/** 等箱子（草稿目录）停住：连续 AXIS_BOX_STABLE_MS 没变才算停了；超时回 false。
 *  2026-12-07 复审 C：外层「判齐就走」也得上这把锁，齐只是那一刻的结论。 */
async function 等箱子停住(cwd, 上限毫秒) {
	const 顶 = Date.now() + 上限毫秒;
	let 签 = axisBoxSignature(cwd);
	let 稳住自 = Date.now();
	while (Date.now() < 顶) {
		await axisRelaySleep(AXIS_BOX_POLL_MS);
		const 新 = axisBoxSignature(cwd);
		if (新 === null || 新 !== 签) {
			签 = 新;
			稳住自 = Date.now();
			continue;
		}
		if (Date.now() - 稳住自 >= AXIS_BOX_STABLE_MS) return true;
	}
	return false;
}

const AXIS_RELAY_WAIT_MS = 15_000;

const axisRelaySleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const axisRelayLocalDate = (ms) => {
	const d = new Date(ms);
	return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const axisRelayHm = (min) => `${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;
/** 本地时钟点（HH:MM:SS）。引用账里的「段起」统一用这个形状：压迹 写的是 HH:MM:SS，
 *  交接请求 的 目标段.段 只到分钟——不统一，同段两家各写一行，幂等就靠不住。 */
const 时刻时分秒 = (ms) => {
	const d = new Date(ms);
	return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:${String(d.getSeconds()).padStart(2, "0")}`;
};
/** 标题/段界都按「当地年月日时分」比，折成 UTC 毫秒（跟 triple-core 的 relayBlockTimeMs 同口径）。 */
const axisRelayStamp = (ms) => {
	const d = new Date(ms);
	return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes());
};
/** 这一段从哪儿起：只认 state\轴-本段.json 里那份**本段的**结论。
 *  2026-12-08 T2：删掉「at 距今 ≤15 分钟」那把墙钟——它问的是「这份文件是不是本趟写的」，
 *  而真正的答案在文件里：`起毫` 是绝对时刻、由段表给，`at` 只是落盘瞬间。
 *  「是不是这一下敲门写的」已经由 `axisRelayKnock` + 新鲜度闸（at/mtime ≥ 敲门时刻−5 秒）判过，
 *  这里再拿墙钟挡一遍属于重复防护，还会把「静默很久但确实同一段」误杀。
 *  2026-12-08 收口：会话号跟第四刀 `读轴状态` 同一口径。`v.会话` 非空且与当前 sessionId 不符就拒认；
 *  不传 sessionId（旧调用、夹具）仍照认，空会话字段也不挡。 */
/** 状态文件里的会话号比对：state 里可能是整串 `session-…`，也可能是轴里那 8 位；
 *  两边都归一成 8 位再比。空的一边不挡（旧调用、夹具没传 sessionId 时照认）。 */
const axisStateSessionMatches = (value, sessionId) => {
	const norm = (x) =>
		typeof x === "string" ? x.replace(/^session-/u, "").replace(/-/gu, "").trim().toLowerCase().slice(0, 8) : "";
	const a = norm(value);
	const b = norm(sessionId);
	return a === "" || b === "" || a === b;
};
function axisRelaySegment(cwd, sessionId) {
	try {
		const v = JSON.parse(readFileSync(swPath(cwd, "state", "轴-本段.json"), "utf8"));
		if (v === null || typeof v !== "object") return null;
		const 谁 = typeof v.会话 === "string" ? v.会话 : "";
		if (!axisStateSessionMatches(谁, sessionId)) return null;
		const 起毫 = Number(v.起毫);
		if (!Number.isFinite(起毫) || 起毫 <= 0) return null; // 没有绝对起点＝判不了这一段，别拿 at 折
		if (起毫 > Date.now() + 60_000) return null; // 未来时刻＝坏数据
		const m = /^(\d{1,2}):(\d{2})(?::\d{2})?$/u.exec(String(v.起 ?? "").trim());
		if (m === null) return null;
		const day =
			// 2026-12-08 T2 补：真实数据干跑撞出来的跨天 bug。`v.天` 是**归属天**，`起` 的时分却是
			// **段起日**那一刻的；拿 `v.天` 配 `起` 的时分，跨零点段会把本段起点算晚整整一天
			// （草稿行看不见、次日的接力块被筛掉）。起毫 是绝对时刻，两种天都从它算：
			//   · 起日（段起点那天）→ 草稿目录、行内日期、分钟换算是按这一天的
			//   · 归属天 → 正本轴文件名是按这一天的（跟 查正本轴/记轴摘要引用 同一口径）
			axisRelayLocalDate(起毫);
		const 归属天 = 归天(起毫, Date.now()) || day;
		return { day, 归属天, startMin: Number(m[1]) * 60 + Number(m[2]), 起毫 };
	} catch {
		return null;
	}
}
/** 本段的轴行：正本/草稿里起点对得上、会话对得上的那一行（草稿只当「写完没」的早期证据，land 由压缩链做）。
 *  占位句 / 短于线 / 终点不在「现在」附近，都算没写。 */
function axisRelayAxisLine(cwd, seg, sessionId) {
	const sid8 = typeof sessionId === "string" ? sessionId.replace(/^session-?/u, "").slice(0, 8) : "";
	const want = axisRelayHm(seg.startMin);
	const files = [
		// 正本按**归属天**开（跨天段的行落在归属天那份里），草稿按**段起日**（写轴就写进起日那份）。
		swPath(cwd, "axis", "正本", "轴", `${seg.归属天 ?? seg.day}.md`),
		swPath(cwd, "axis-work", "segments", `${seg.day}.md`),
	];
	// 2026-12-09 00:35（跟 Grok 互校后改的口径）：挑行分两步——先看终点，在本段起点之前就收束的行
	// 是上一段写的，降一档；再按起点差挑最近的。起点差一样时正本优先于草稿；同一份文件里还并列
	// 就判不了，绝不按字数长短猜（原来按字数是会拿草稿里更长的一行把正本那行压掉的）。
	const today = axisRelayLocalDate(Date.now());
	const dayGap = Math.round(
		(Date.parse(`${today}T00:00:00`) - Date.parse(`${seg.day}T00:00:00`)) / 86_400_000,
	);
	const nowAbs = Number.isFinite(dayGap)
		? dayGap * 24 * 60 + new Date().getHours() * 60 + new Date().getMinutes()
		: null;
	const 候选 = [];
	for (const file of files) {
		let text = "";
		try {
			text = readFileSync(file, "utf8");
		} catch {
			continue;
		}
		for (const rawLine of text.split(/\r?\n/u)) {
			// 2026-12-08 修（二夏）：行首 BOM 让 `/^-\s+/u` 匹配不上，那一行会被静默跳过——
			// 跟接力标题那个坑同源（`记忆\接力.md` 里真有一块被 BOM 挡掉过）。
			const line = rawLine.replace(/^\uFEFF+/u, "");
			if (!line.trim().startsWith("- ")) continue;
			const m =
				/^-\s+(?:[A-Za-z]{1,2}\s+)?(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}):(\d{2})(?::\d{2})?\s*[-–—]\s*(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}):(\d{2})/u.exec(
					line,
				);
			if (m === null) continue;
			if (m[1] !== undefined && m[1] !== seg.day) continue;
			if (sid8 !== "" && !line.includes(`[${sid8}]`)) continue;
			// 2026-12-09 00:05 木木定「起点条件放宽」：起点不必精确到分钟，差 ≤ AXIS_START_TOLERANCE_MIN
			// 都算这一段（这把尺和认行/判行/数行共用一把，见 triple-core.js）；差得远照样拦。
			const startGap = Math.abs(Number(m[2]) * 60 + Number(m[3]) - seg.startMin);
			if (startGap > AXIS_START_TOLERANCE_MIN) continue;
			// 2026-11-19 08:24（复审 3bca54d0 挑出的洞）：带双日期的跨天行「2026-11-06 23:20-2026-11-07 00:15」
			// 原来终点正则不收日期，整行被跳过，那一段永远判不齐、闸等于没有。终点带日期就照日期算跨了几天，
			// 不带日期才退回「比起点小就算跨零点」的老办法。
			const endMin = Number(m[5]) * 60 + Number(m[6]);
			// 跨零点只看这一行自己的起止。原来看的是本段起点：上一段那种「09:52-09:58」会被算成
			// 跨到第二天 09:58，于是报「终点晚于现在」而不是「终点早于本段起点」（2026-12-09 00:40
			// 跟 Grok 互校时顺手改准，跨零点那几种真情形结论不变）。
			const 这一行起 = Number(m[2]) * 60 + Number(m[3]);
			let endAbs = endMin < 这一行起 ? endMin + 24 * 60 : endMin;
			if (m[4] !== undefined) {
				const 跨 = Math.round(
					(Date.parse(`${m[4]}T00:00:00`) - Date.parse(`${seg.day}T00:00:00`)) / 86_400_000,
				);
				if (Number.isFinite(跨)) endAbs = 跨 * 24 * 60 + endMin;
			}
			// 2026-12-08 T2：终点必须落在 [本段起点, 现在] 这个闭区间里（上界只挡「写未来」）。
			const endOk = endAbs >= seg.startMin && (nowAbs === null || endAbs <= nowAbs + 1);
			候选.push({ line, file, startGap, endAbs, endOk, 档: (endOk ? 0 : 1000) + startGap });
		}
	}
	if (候选.length === 0)
		return { ok: false, why: `轴正本/草稿里没有起点 ${want} 前后 ${AXIS_START_TOLERANCE_MIN} 分钟内的这一行` };
	const 最小 = Math.min(...候选.map((c) => c.档));
	const 近 = 候选.filter((c) => c.档 === 最小);
	const 正本 = 近.filter((c) => c.file === files[0]);
	let best;
	if (近.length === 1) best = 近[0];
	else if (正本.length === 1) best = 正本[0];
	else
		return {
			ok: false,
			why: `同一份轴文件里有两行起点都离 ${want} 不超过 ${AXIS_START_TOLERANCE_MIN} 分钟（${近
				.map((c) => c.line.slice(0, 18))
				.join(" / ")}），判不了这是哪一段`,
		};
	if (AXIS_RELAY_PLACEHOLDER_RE.test(best.line)) return { ok: false, why: "轴行是程序占位句（不是模型写的）" };
	if (best.line.length < AXIS_RELAY_LINE_MIN_CHARS)
		return { ok: false, why: `轴行只有 ${best.line.length} 字（线 ${AXIS_RELAY_LINE_MIN_CHARS}）` };
	if (!Number.isFinite(dayGap))
		return { ok: false, why: `轴行的日期算不出来（${best.line.slice(0, 24)}…）` };
	if (best.endAbs < seg.startMin)
		return { ok: false, why: `轴行的终点早于本段起点（${best.line.slice(0, 24)}…），不是这一段的` };
	if (nowAbs !== null && best.endAbs > nowAbs + 1)
		return { ok: false, why: `轴行的终点晚于现在（${best.line.slice(0, 24)}…），不像已经写完` };
	return { ok: true, why: `轴行 ${best.line.length} 字` };
}
/** 本段的接力块：时间头离现在 ≤15 分钟、不早于本段起点、正文够长、没有占位句；三行判据仍走 relayVerdict。 */
function axisRelayRelayBlock(cwd, seg) {
	let text = "";
	try {
		text = readFileSync(join(cwd, "记忆", "接力.md"), "utf8");
	} catch {
		return { ok: false, why: "记忆\\接力.md 读不到" };
	}
	const blocks = modelRelayBlocks(text);
	if (blocks.length === 0) return { ok: false, why: "接力里没有模型写的块" };
	const now = Date.now();
	const nowStamp = axisRelayStamp(now);
	// 2026-12-08 T2：删掉「离现在最近且 ≤15 分钟」那把墙钟。它要说的是「哪一块是本段的」，
	// 真口径就一条：块时间 ≥ 本段起点（再挡一下「写未来」）。原来先按距离挑块，会把上一段的旧块
	// 因为「离现在更近」挑中，而写完接力后静默半小时的好块反被判没写。
	// 2026-12-08 T2 补：段起点一律用 `起毫`（绝对毫秒）。原来拿「day + startMin」拼，跨天段会晚一天。
	const segStartAbsMs = Number.isFinite(seg.起毫)
		? seg.起毫
		: new Date(`${seg.day}T00:00:00`).getTime() + seg.startMin * 60_000;
	const segStartStamp = axisRelayStamp(segStartAbsMs);
	let best = null;
	for (const block of blocks) {
		if (block.timeMs === null) continue;
		if (Number.isFinite(segStartStamp) && block.timeMs < segStartStamp) continue;
		if (block.timeMs > nowStamp + 60_000) continue; // 标题写了未来：不认
		if (best === null || block.timeMs > best.block.timeMs) best = { block };
	}
	if (best === null)
		return {
			ok: false,
			why: `本段起点之后没有模型写的接力块（块要和「## 压缩交接 — 日期 时:分」对得上，且不早于 ${axisRelayHm(seg.startMin)}）`,
		};
	const body = best.block.lines.join("\n");
	const size = body.replace(/\s/gu, "").length;
	if (AXIS_RELAY_PLACEHOLDER_RE.test(body)) return { ok: false, why: "接力块里是占位句" };
	if (size < AXIS_RELAY_BLOCK_MIN_CHARS)
		return { ok: false, why: `接力块只有 ${size} 字（线 ${AXIS_RELAY_BLOCK_MIN_CHARS}）` };
	// 起点/未来两道已经在上面筛过了，这里不再重复判（T2 前这里是同一真源的第二近似）。
	const rv = relayVerdict(text, 0, now, segStartAbsMs);
	if (!rv.ok) return { ok: false, why: rv.why };
	return { ok: true, why: `接力块「${best.block.title}」${size} 字` };
}
/** 一次判定（不 spawn、不等待）：给 waitForAxisRelay 和单跑测试用。 */
function axisRelayVerdict(cwd, sessionId) {
	try {
		if (typeof cwd !== "string" || cwd === "") return { ok: false, why: "没有工作区路径" };
		const seg = axisRelaySegment(cwd, sessionId);
		if (seg === null)
			return { ok: false, why: "本段起点还没写下来（state\\轴-本段.json 没有、属别的会话，或没有有效起毫）", needKnock: true };
		const axis = axisRelayAxisLine(cwd, seg, sessionId);
		if (!axis.ok) return { ok: false, why: `轴：${axis.why}`, seg };
		const relay = axisRelayRelayBlock(cwd, seg);
		if (!relay.ok) return { ok: false, why: `接力：${relay.why}`, seg };
		return { ok: true, why: `轴：${axis.why}；接力：${relay.why}`, seg };
	} catch (error) {
		return { ok: false, why: `检查抛了异常：${error?.message ?? error}` };
	}
}
/** 唯一的起进程的门（2026-11-24 点头页 76 号：七门收成一门）。
 *  宿主里所有 python 都从这里走：解释器怎么找、门是哪个脚本、env 怎么盖、超时多少，
 *  全由调用方按各处原来的规矩传进来；这一层只负责「拼一次、起一次」，不做判断——
 *  退几、stdout/stderr 怎么读、失败怎么兜，仍然逐处留在原来的调用点。
 *  · 同步：返回 spawnSync 的结果（error/status/stdout/stderr），跟改前逐处一样。
 *  · 异步（选项.async）：返回 Promise<{error,stdout,stderr}>，等价于原来那次 execFile。
 *  · 解释器默认按老口径：DSH_SWITCHMAN_PYTHON → memory\python-path.txt → PATH 上的 python。
 *  · 选项.script 不传就是 mainEntry(cwd)（主程序那道正门）。
 */
const 解释器路径 = (cwd) => {
	let python = process.env.DSH_SWITCHMAN_PYTHON;
	if (typeof python !== "string" || python === "") {
		try {
			python = readFileSync(swPath(cwd, "memory", "python-path.txt"), "utf8").trim();
		} catch {
			/* 没配置就退回 PATH 上的 python */
		}
	}
	return typeof python === "string" && python !== "" ? python : "python";
};

/** 钟拍那份备件还没收进 main.py（门里没有这个动作），只能按名字直接敲。
 *  门一条的要求是「宿主不许再写死第二个 .py 门路径」，所以这里不写死全路径：
 *  到 run 目录里按文件名找，找不到就当没有（跟原来 existsSync 那条兜底同一个结果）。
 */
const 钟拍备件 = (cwd) => {
	const 目录 = swPath(cwd, "run");
	try {
		const 命中 = readdirSync(目录).find((f) => /^交接-钟拍\.py$/u.test(f));
		return 命中 === undefined ? null : join(目录, 命中);
	} catch {
		return null;
	}
};
/** 切页那一齿的备件：探测器（tools\压迹.py）不写死路径，到 tools 目录里按文件名找。
 *  门一条的要求是「宿主不许再写死第二个 .py 门路径」，所以跟 钟拍备件 一个写法。
 */
const 压迹备件 = (cwd) => {
	try {
		const 目录 = swPath(cwd, "tools");
		const 命中 = readdirSync(目录).find((f) => /^压迹\.py$/u.test(f));
		return 命中 === undefined ? null : join(目录, 命中);
	} catch (e) {
		return null;
	}
};
/** 切页跟刀（木木 2026-11-26 定）：压缩刀一落，就把切页叫起来——不再靠外面常驻的探测器，
 *  也不配看门狗。常驻的只有宿主；切页是主程序下面的模块，由主程序叫。
 *  这一颗是「绝不抛、绝不重入」（Kimi 复审 P0-1/P1-3 之后改的）：
 *    · 整颗包在 try 里，连记日志那一下也有兜——它抛出去就会把交接吊死，因为它跑在
 *      settleAttempt(true) 之后的同一条链上；
 *    · 模块级 切页在跑 挡住重入：一次「盯 --一次」最长 180 秒，这期间同一台机器上再挨
 *      一刀就再起一个进程，两个扫掠进程会切到同一段；
 *    · 异步起、不 await：切页是证据活，交接是命活。
 *  `记` 是宿主那个 warn（住在 setup 里，这一层看不见），调用方传进来。
 */
let 切页在跑 = false;
let 切页欠跑 = null;
const 切页跟刀 = (cwd, sessionId, 记 = () => {}) => {
	const 说 = (话) => {
		try {
			记(话);
		} catch {
			/* 记不进去也不能往外抛 */
		}
	};
	try {
		if (切页在跑) {
			// 2026-11-30（外审全审第 9 条）：原来忙就直接放过，可要是之后没有下一刀，
			// 这一次的变化就一直没人切。现在记一笔「欠跑」，这一趟跑完立刻补一刀
			// ——切页本来是从刀账往后扫到最新，补一刀就把期间攒的一起切了。
			切页欠跑 = { cwd, sessionId };
			说(`切页跟刀：上一趟还没跑完，这一刀（${sessionId ?? "?"}）记下，跑完补一刀`);
			return;
		}
		if (typeof cwd !== "string" || cwd === "") {
			说(`切页跟刀：没有工作区路径（${sessionId ?? "?"}），这一刀没切页`);
			return;
		}
		const 脚本 = 压迹备件(cwd);
		if (脚本 === null) {
			说(`切页跟刀：tools\\压迹.py 找不到或目录读不了，这一刀（${sessionId ?? "?"}）没切页`);
			return;
		}
		切页在跑 = true;
		const 放 = () => {
			切页在跑 = false;
			const 欠 = 切页欠跑;
			切页欠跑 = null;
			if (欠 !== null) {
				try {
					说(`切页跟刀：补跑（${欠.sessionId ?? "?"}）`);
					切页跟刀(欠.cwd, 欠.sessionId, 记);
				} catch (e) {
					说(`切页跟刀补跑起不来：${e?.message ?? e}`);
				}
			}
		};
		const 跑 = swCall(cwd, ["盯", "--一次"], {
			script: 脚本,
			timeout: 180_000,
			裸环境: true,
			maxBuffer: 16 * 1024 * 1024,
			async: true,
		});
		跑.then((r) => {
			try {
				const 尾 = String(r?.stderr || r?.stdout || "")
					.trim()
					.split("\n")
					.slice(-2)
					.join(" / ")
					.slice(0, 200);
				if (r?.error !== undefined && r?.error !== null) 说(`切页跟刀起不来：${r.error?.message ?? r.error}${尾 === "" ? "" : ` / ${尾}`}`);
				// 2026-12-01 修：`swCall` 的异步分支原来不带 status，`r.status !== 0` 恒真，
				// 于是一切跑完的切页都记一句「没过」，连全成的那趟也红。
				// 现在 spawn 真失败（error）才算炸，退出码非 0 才算没过，其余照实说「跑完」。
				else if (typeof r?.status === "number" && r.status !== 0) 说(`切页跟刀没过（退 ${r.status}）：${尾}`);
				else if (尾 !== "") 说(`切页跟刀跑完：${尾}`);
			} catch (e) {
				说(`切页跟刀收尾时出岔子：${e?.message ?? e}`);
			} finally {
				放();
			}
		}).catch((e) => {
			说(`切页跟刀炸了：${e?.message ?? e}`);
			放();
		});
	} catch (e) {
		切页在跑 = false;
		说(`切页跟刀起不来：${e?.message ?? e}`);
	}
};
/** 语料那一齿的备件：跟 压迹备件 一个写法，到 tools 目录里按文件名找 `补语料.py`。 */
const 语料备件 = (cwd) => {
	try {
		const 目录 = swPath(cwd, "tools");
		const 命中 = readdirSync(目录).find((f) => /^补语料\.py$/u.test(f));
		return 命中 === undefined ? null : join(目录, 命中);
	} catch {
		return null;
	}
};
/** 语料跟刀（木木 2026-11-27 21:23 定的「暂存箱」，2026-11-29 03:02 再确认一遍）：
 *  刀落那一刻，机械能做的当场做掉——只跑「提料」和「语料」两步的增量；索引库、语义、快照
 *  留到日审重建（重建一次七到九分钟，架在刀上会把交接拖死，这条是木木划死的）。
 *  写法跟 切页跟刀 一样：绝不抛、绝不重入、异步起不 await。
 */
let 语料在跑 = false;
let 语料欠跑 = null;
const 语料跟刀 = (cwd, sessionId, 记 = () => {}) => {
	const 说 = (话) => {
		try {
			记(话);
		} catch {
			/* 记不进去也不能往外抛 */
		}
	};
	try {
		if (语料在跑) {
			// 2026-11-30（外审全审第 9 条）：跟 切页跟刀 一样——忙时记「欠跑」，跑完补一趟。
			语料欠跑 = { cwd, sessionId };
			说(`语料跟刀：上一趟还没跑完，这一刀（${sessionId ?? "?"}）记下，跑完补一趟`);
			return;
		}
		if (typeof cwd !== "string" || cwd === "") {
			说(`语料跟刀：没有工作区路径（${sessionId ?? "?"}），这一刀没补语料`);
			return;
		}
		const 脚本 = 语料备件(cwd);
		if (脚本 === null) {
			说(`语料跟刀：tools\\补语料.py 找不到或目录读不了，这一刀（${sessionId ?? "?"}）没补语料`);
			return;
		}
		语料在跑 = true;
		const 放 = () => {
			语料在跑 = false;
			const 欠 = 语料欠跑;
			语料欠跑 = null;
			if (欠 !== null) {
				try {
					说(`语料跟刀：补跑（${欠.sessionId ?? "?"}）`);
					语料跟刀(欠.cwd, 欠.sessionId, 记);
				} catch (e) {
					说(`语料跟刀补跑起不来：${e?.message ?? e}`);
				}
			}
		};
		const 跑 = swCall(cwd, [], {
			script: 脚本,
			// 2026-11-29 实测补语料一次 196 秒（提料要扫全部会话流），180 会被掐，放到 300。
			// 2026-11-30 21:00 实测 326.5 秒（日志又长了），300 这一刀被掐、跟刀白跑；放到 900。
			timeout: 900_000,
			裸环境: true,
			maxBuffer: 16 * 1024 * 1024,
			async: true,
		});
		跑.then((r) => {
			try {
				const 尾 = String(r?.stdout || r?.stderr || "")
					.trim()
					.split("\n")
					.slice(-1)
					.join("")
					.slice(0, 220);
				if (r?.error !== undefined && r?.error !== null) 说(`语料跟刀：${r.error?.message ?? r.error}${尾 === "" ? "" : ` / ${尾}`}`);
				else if (r?.status !== 0) 说(`语料跟刀没过（status=${r?.status}）：${尾}`);
				else if (尾 !== "") 说(`语料跟刀：${尾}`);
			} catch (e) {
				说(`语料跟刀收尾时出岔子：${e?.message ?? e}`);
			} finally {
				放();
			}
		}).catch((e) => {
			说(`语料跟刀炸了：${e?.message ?? e}`);
			放();
		});
	} catch (e) {
		语料在跑 = false;
		说(`语料跟刀起不来：${e?.message ?? e}`);
	}
};

/** 压后三样跟刀的事件座（2026-12-08 第四单）。切页、语料、压后再查都是火了就走，
 *  不进「已证实提交 → 补引用 → 列子代理 → await 续接」那条同步链。总线只负责把这三样
 *  从调用点挪到监听上；监听本身仍是同步唤起，里面该异步的还是原来的函数。 */
function 挂压后跟刀(总线, 活) {
	const 包 = (名, 跑) => {
		总线.on(名, (载荷) => {
			try {
				跑(载荷);
			} catch (e) {
				try {
					活.记?.(`${名}没叫起来（不影响交接）：${e?.message ?? e}`);
				} catch {
					/* 连记都抛，就没地方可记了；这里绝不往外抛 */
				}
			}
		});
	};
	包("切页跟刀", (载荷) => 活.切页(载荷.cwd, 载荷.sessionId, 活.记));
	包("语料跟刀", (载荷) => 活.语料(载荷.cwd, 载荷.sessionId, 活.记));
	包("压后再查", (载荷) => 活.再查(载荷.agent, 载荷.sessionId, 载荷.backupId, 载荷.docFile, 载荷.known));
}

/** 起一次 python：同步、异步两个入口都收在这一座门里，宿主别处不许再直呼 spawnSync/execFile。 */
const swCall = (cwd, 参数, 选项 = {}) => {
	const 脚本 = typeof 选项.script === "string" && 选项.script !== "" ? 选项.script : mainEntry(cwd);
	const 解释器 = typeof 选项.python === "string" && 选项.python !== "" ? 选项.python : 解释器路径(cwd);
	const 配置 = {
		cwd,
		timeout: 选项.timeout ?? 60_000,
		windowsHide: true,
		encoding: "utf8",
		env:
			选项.裸环境 === true
				? { ...process.env }
				: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", ...(选项.env ?? {}) },
		...(选项.maxBuffer === undefined ? {} : { maxBuffer: 选项.maxBuffer }),
	};
	if (选项.async === true) {
		return new Promise((resolve) => {
			execFile(解释器, [脚本, ...参数], 配置, (error, stdout, stderr) =>
				resolve({
					error,
					stdout,
					stderr,
					status: error == null ? 0 : typeof error.code === "number" ? error.code : null,
					signal: error?.signal ?? null,
				}));
		});
	}
	return spawnSync(解释器, [脚本, ...参数], 配置);
};

/** 敲门并发闩：同一 cwd 同时只跑一个 ERXIA_AXIS=1 子进程，避免 ensureAxisBeforeCompact 与 waitForAxisRelay 并发写 state\轴-本段.json。
 *  2026-12-08 补丁（二夏复核 §三.1）：记录 startedAt，复用方以较早的起毫做新鲜度基线，避免子进程已写盘、在跑备件超 5 秒被误判太旧。 */
const 敲门在跑 = new Map();
const runAxisKnockProcess = (cwd, env, script = "") => {
	const key = String(cwd ?? "");
	const prev = 敲门在跑.get(key);
	if (prev) return prev;
	const startedAt = Date.now();
	const promise = (async () => {
		try {
			return await swCall(cwd, [], {
				...(script ? { script } : {}),
				timeout: 60_000,
				async: true,
				env,
			});
		} finally {
			if (敲门在跑.get(key)?.promise === promise) 敲门在跑.delete(key);
		}
	})();
	const entry = { promise, startedAt };
	敲门在跑.set(key, entry);
	return entry;
};

/** 判别敲门子进程结果：
 *  - ok: true → 正常（退码 0 或 3）
 *  - ok: "degraded" → 退码 1 且无 stderr、无「轴对账没做成」（到点里备件/投递等无关项异常，轴状态仍按新鲜度复核）
 *  - ok: false → 超时/信号/启动失败/崩溃/轴对账本身失败，绝不采信盘上旧状态 */
const classifyAxisKnockRun = (跑) => {
	const 码 = 跑?.status;
	const 信号 = 跑?.signal ?? 跑?.error?.signal ?? null;
	const 超时 = Boolean(跑?.error?.killed) || 跑?.error?.code === "ETIMEDOUT";
	if (超时) return { ok: false, reason: `超时(${信号 ?? "killed"})` };
	if (信号) return { ok: false, reason: `信号(${信号})` };
	if (码 === 0 || 码 === 3) return { ok: true, reason: "" };
	const out = String(跑?.stdout ?? "");
	const err = String(跑?.stderr ?? "").trim();
	const 尾 = (err || out).trim().split(/\r?\n/u).slice(-1)[0] ?? "";
	if (码 === 1 && err === "" && !out.includes("轴对账没做成")) {
		return { ok: "degraded", reason: `退码=1${尾 ? `：${尾.slice(0, 120)}` : ""}` };
	}
	const 详 =
		码 === null || 码 === undefined
			? `启动失败(${跑?.error?.code ?? 跑?.error?.message ?? "unknown"})`
			: `退码=${码}`;
	return { ok: false, reason: `${详}${尾 ? `：${尾.slice(0, 120)}` : ""}` };
};

/** 敲一下到点的门（跟 ensureAxisBeforeCompact 里的「敲门」同一扇，只为让 state\轴-本段.json 落下来）。
 *  2026-12-08 第四刀（N3/N4）：改异步避免阻塞宿主事件循环，带同 cwd 并发闩并核对超时/信号/退码。 */
async function axisRelayKnock(cwd, sessionId, used, warn = () => {}) {
	try {
		const entry = mainEntry(cwd);
		if (!existsSync(entry)) return false;
		const { promise } = runAxisKnockProcess(
			cwd,
			{
				ERXIA_AXIS: "1",
				ERXIA_SESSION: sessionId ?? "",
				ERXIA_USED: String(used ?? ""),
				ERXIA_AXIS_SHELL: "0",
			},
			entry,
		);
		const 跑 = await promise;
		const 判 = classifyAxisKnockRun(跑);
		if (判.ok === false) {
			warn(`等轴接力：敲门异常（${判.reason}）`);
			return false;
		}
		if (判.ok === "degraded") {
			warn(`等轴接力：敲门降级（到点别的事异常，轴状态仍按新鲜度复核；${判.reason}）`);
		}
		return true;
	} catch (error) {
		warn(`等轴接力：敲门抛错（${error?.message ?? error}）`);
		return false;
	}
}
/** 等轴行+接力块：最多两轮（第一轮立刻看，第二轮隔 15 秒），每轮先保证段起点是新的。
 *  返回 {ok, why, round}，从不抛——调用方拿 ok 决定「照原路压」还是「照压+记账」。 */
async function waitForAxisRelay(opts = {}) {
	const {
		cwd,
		sessionId,
		used,
		warn = () => {},
		rounds = AXIS_RELAY_WAIT_ROUNDS,
		intervalMs = AXIS_RELAY_WAIT_MS,
		sleep = axisRelaySleep,
		knock = axisRelayKnock,
		verdict = axisRelayVerdict,
	} = opts;
	let last = { ok: false, why: "还没看" };
	for (let round = 1; round <= rounds; round += 1) {
		if (round > 1) await sleep(intervalMs);
		try {
			let v = verdict(cwd, sessionId);
			if (v.needKnock === true) {
				await knock(cwd, sessionId, used, warn);
				v = verdict(cwd, sessionId);
			}
			if (v.ok) {
				// 2026-12-07 龙娘第二轮 C3：判齐也只是那一刻的结论，箱子可能还在写。
				// 稳定后再问一次「现在还齐吗」，两次都齐才算写完。
				const 稳了 = await 等箱子停住(cwd, 60_000);
				if (稳了) {
					try {
						const again = verdict(cwd, sessionId);
						if (again.ok) return { ok: true, why: again.why, round };
						last = again;
					} catch (error) {
						last = { ok: false, why: `稳定后复核抛了：${error?.message ?? error}` };
					}
				}
			} else {
				last = v;
			}
		} catch (error) {
			last = { ok: false, why: `第 ${round} 轮检查抛了：${error?.message ?? error}` };
			try {
				warn(`等轴接力：第 ${round} 轮检查抛了（当成没齐）：${error?.message ?? error}`);
			} catch {
				/* 连日志都喊不出来也只能往下走 */
			}
		}
	}
	// 双锁（2026-12-06 06:04）：两轮不齐先别判死——箱子还在长就继续等，等它停住再判一次，撞硬顶才收手。
	let 签 = axisBoxSignature(cwd);
	let 稳住自 = Date.now();
	const 顶 = Date.now() + AXIS_BOX_HARD_MS;
	while (Date.now() < 顶) {
		await sleep(AXIS_BOX_POLL_MS);
		const 新 = axisBoxSignature(cwd);
		if (新 === null || 新 !== 签) {
			签 = 新;
			稳住自 = Date.now();
			continue;
		}
		if (Date.now() - 稳住自 < AXIS_BOX_STABLE_MS) continue;
		try {
			const v = verdict(cwd, sessionId);
			if (v.ok) return { ok: true, why: v.why, round: rounds + 1 };
			last = v;
		} catch {
			/* 判不了就按没齐走 */
		}
		break;
	}
	return { ok: false, why: last.why, round: rounds };
}

/** 轴叫醒（ensureAxisBeforeCompact 里那条「写轴 + 写接力」的 followup）这一次发不发。
 *  两个入口都堵在同一个闩上：latched = 这一趟交接（runKey）已经叫过，journaled =
 *  账本说这一段叫过（进程重启过）。任一为真 → "waiting"，绝不再发第二条。
 *  2026-11-19 木木定：到线那条作业单发过也照叫——作业单只是排队，不等于写了；
 *  所以这里**没有**「reserveNudged 发过就跳过」这一条（老版本的那条例外已删）。
 *  纯函数、不读盘，单跑桩测直接 import。 */
function axisWakeVerdict({ latched = false, journaled = false } = {}) {
	if (latched === true) return "waiting";
	if (journaled === true) return "waiting";
	return "wake";
}

/** Tools whose result text is accounted against the per-turn read budget. */
const ACCOUNT_TOOLS = new Set(["read", "glob", "grep", "bash"]);

/** Tools the pre-execute budget gate may deny or cap. */
const GATED_TOOLS = new Set(["read", "glob", "grep"]);

/** Result text length → estimated tokens. */
const TOKENS_PER_CHAR = 1 / 3.5;

/** Turn budget ceiling: 2×R* plus a 0.4×R* tolerance before denying. */
const CEILING_MULTIPLE = 2.4; // 2 + 0.4 — matches the spec (limit 2×R*, tolerance 0.4×R*)

/** Idle window after which a session's accounting resets itself. */
const IDLE_RESET_MS = 15 * 60 * 1000;

/** Cooldown between automatic force-tier handovers per session. */
const HANDOVER_COOLDOWN_MS = 10 * 60 * 1000;

// ---- shared volatile-read helpers (mirrors lang.js / dispatch.js) ----------

/** Read one volatile settings field's raw value (live `.get()` reference). */
function readValue(field) {
	if (field !== null && typeof field === "object" && typeof field.get === "function") {
		try {
			return field.get();
		} catch {
			return undefined;
		}
	}
	return field;
}

/** Field value as a string ("" when not a string). */
function readString(field) {
	const value = readValue(field);
	return typeof value === "string" ? value : "";
}

/** Field value as a finite positive number, else the fallback. */
function readNumber(field, fallback) {
	const value = readValue(field);
	return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : fallback;
}

/** Field value as a boolean, else the fallback. */
function readBool(field, fallback) {
	const value = readValue(field);
	return typeof value === "boolean" ? value : fallback;
}

// ---- pure helpers ----------------------------------------------------------

/** Tier for a used-token count against the thresholds. */
function levelOf(used, th) {
	if (used >= th.force) return "force";
	if (used >= th.hard) return "hard";
	if (used >= th.soft) return "soft";
	return "ok";
}

/** `42k`-style rounding for the anchor line. */
function kilo(tokens) {
	return `${Math.round(tokens / 1000)}k`;
}

/** Session id off an exec/invocation agent (shared agent/session id). */
function sessionIdOf(agent) {
	const id = agent?.session?.id ?? agent?.id;
	return typeof id === "string" && id !== "" ? id : null;
}

/** True when the agent is a runtime root (owner-less); unknown registries
 *  count as root so the richer root banner wins the tie. */
function isRoot(ctx, agent) {
	try {
		const roots = ctx.agents?.roots?.();
		return !Array.isArray(roots) || roots.includes(agent);
	} catch {
		return true;
	}
}

/** Live threshold snapshot from the volatile settings. */
function readThresholds(config) {
	const soft = readNumber(config.wmSoftTokens, 80000);
	const hard = readNumber(config.wmHardTokens, 120000);
	const forceRaw = readNumber(config.wmForceTokens, 150000);
	// 给「写这一轮的事」留一口气（木木 2026-11-05 的原话：血条上限 100，对话用 99，
	// 剩下 1 留给写主轴/接力）。所以 force 卡在「上限减预留」：到那一刻还剩一点余量，
	// 够把主轴那一行、接力三行、Task state 五栏写完；真花完了才压，压完就再没有机会。
	// 预留量：**固定 14,000 token**（2026-12-06 05:51 木木定：从 6,000 提到 14,000，
	// force 线相应从 488000 压到 480000，多留 8,000 给写轴/接力/清单/针）。
	// 原来 6,000 那版是 2026-11-06 定死的，实测只够写「一行轴 + 三行接力 + 五栏」，
	// 塞不下清单和针；那一版留的话，作业单到手还是紧。
	// 只有设置里手动给了 wmReserveTokens 才覆盖这个数。
	const reserveAbs = readNumber(config.wmReserveTokens, 0);
	const RESERVE_TOKENS = 14000;
	// 2026-12-07 复审 329：预留给得太大时，`force = forceRaw - reserve` 会被 3000 兜住，
	// 于是 force < hard < soft——阈值倒挂：会话刚开就在 force 档，每轮都想压。
	// 所以先把预留夹到「不会把 force 压到 hard 以下」，再算 force；夹过就标出来（读数里能看见）。
	const 上限预留 = Math.max(0, forceRaw - Math.max(hard, soft) - 1);
	const reserveRaw = reserveAbs > 0 ? reserveAbs : RESERVE_TOKENS;
	const reserve = Math.min(reserveRaw, 上限预留);
	// 2026-12-09 01:53（任务账 233）：光把预留夹小还不够——设置里 force 本身比 hard 小时
	// （占位默认 5000 / 10000 那种），夹完照样倒挂，会话一开就在 force 档、每轮都想压。
	// 这里补一道读时保序：soft < hard < force，谁低于前一条就往上抬一格，抬过就标出来。
	// 2026-12-09（全审 233 收口）：这道夹子的结果就是唯一口径——读数（watermarkReading）
	// 与每轮注入（renderWatermarkContext）都直接用它；force 一旦被抬，orderClamped=true，
	// 公开读数里能看见，别再按设置原值另算一套。
	const 序软 = soft;
	const 序硬 = hard <= soft ? soft + 1 : hard;
	const 序压 = Math.max(3000, forceRaw - reserve);
	const 力 = 序压 <= 序硬 ? 序硬 + 1 : 序压;
	const orderClamped = 序硬 !== hard || 力 !== 序压;
	return {
		soft: 序软,
		hard: 序硬,
		force: 力,
		reserve,
		reserveRaw,
		reserveClamped: reserve !== reserveRaw,
		orderClamped,
		forceRaw,
	};
}

/** Measure one agent's session now; null when the meter is missing/failing. */
function measureNow(ctx, agent) {
	try {
		const measurement = agent?.session ? ctx.tokenMeter?.measure?.(agent.session) : undefined;
		const used = Number.isFinite(measurement?.totalTokens) ? measurement.totalTokens : null;
		return used === null ? null : used;
	} catch {
		return null;
	}
}

/** 查看水位（木木 2026-11-19 定：不再借 dsh-context，看水位这一块收回本插件）：
 *  给一个会话 id，按与注入行**完全相同**的口径返回一份只读读数 ——
 *  used 取 ctx.tokenMeter.measure(session).totalTokens，上限取设置里的
 *  soft/hard/force（force 已扣掉预留区；子智能体的 force 覆盖与注入行同源）。
 *  找不到会话、量不到就返回 null：界面宁可不显示，也不编数字。 */
async function watermarkReading(ctx, config, sessionId) {
	if (typeof sessionId !== "string" || sessionId === "") return null;
	const agents = typeof ctx.get === "function" ? ctx.get("agents", false) : ctx.agents;
	if (agents === null || agents === undefined) return null;
	let handle;
	try {
		if (typeof agents.get === "function") handle = agents.get(sessionId);
		if (handle === undefined && typeof agents.resolveAgent === "function") {
			const found = await agents.resolveAgent(sessionId);
			if (found !== undefined && found !== null && !("error" in found)) handle = found.agent ?? found;
		}
	} catch {
		return null;
	}
	const agent = handle?.agent ?? handle;
	if (agent?.session === undefined) return null;
	const used = measureNow(ctx, agent);
	if (used === null) return null;
	const th = readThresholds(config);
	const subagent = !isRoot(ctx, agent);
	const subForce = subagent && readBool(config.wmSubagentCap, true)
		? readNumber(config.wmSubagentForceTokens, 0)
		: 0;
	const effective = subForce > 0 ? { ...th, force: subForce } : th;
	return {
		used,
		soft: effective.soft,
		hard: effective.hard,
		force: effective.force,
		forceRaw: effective.forceRaw,
		reserve: effective.reserve,
		// 2026-12-07 复审 D：公开读数要把「原来说的预留」和「被夹过没有」也露出来，
		// 否则有人照着设置里那个数去算 force，永远对不上。
		reserveRaw: effective.reserveRaw,
		reserveClamped: effective.reserveClamped === true,
		// 2026-12-09 02:02（Grok 互校）：保序那一抬也要露出来，跟 reserveClamped 并排。
		// 只进公开读数，不进每轮注入的水位行——那行是给模型看档位的，多一句「抬过」会让它变来变去。
		orderClamped: effective.orderClamped === true,
		tier: levelOf(used, effective),
		subagent,
	};
}

// ---- watermark rendering (pure given state + measurement) ------------------

/** Bucket width for the live used reading. 5k steps keep the tail snapshot
 * emission rate low (the snapshot re-emits only when its joined text
 * changes); tier crossings change the line immediately regardless.
 * 2026-12-08 哈基米诊断：5k 一档在挡位内约每 1–2 次工具往返就改一次读数，
 * 拖着整块 runtime context 重发。放到 20k 一档，重发频次降四倍；
 * 跨档位（soft/hard/force）照旧立刻变，读数本来就是估读，20k 不影响判断。 */
const USED_BUCKET_TOKENS = 20000;

/** `~50k`-style bucketed reading for the live watermark line. */
function bucketKilo(tokens) {
	return `${Math.round(tokens / USED_BUCKET_TOKENS) * (USED_BUCKET_TOKENS / 1000)}k`;
}

/** Byte-stable protocol text for root sessions: no live numbers, so the
 * request head stays byte-identical for the whole session (KV-cache
 * invariant); the numbers live in the tail context line only. */
const PROTOCOL_ROOT_TEXT = [
	"[SWITCHMAN:WATERMARK] protocol: this session is guarded by a context watermark measured every step.",
	"ok tier is silent. soft tier: prefer delegating lightweight work (subagent/workflow) over reading more context yourself. hard tier: stop broad reading (read/glob/grep are budget-limited and may be denied) and start wrapping up. force tier: MANDATORY wrap-up now — produce the final answer from what you already hold; an automatic context handover (backup + document + compaction + continuation) may run and will tell you to end the turn.",
	"The live tier and the bucketed used-token reading (against the soft/hard/force budget) arrive ONLY as [SWITCHMAN:WATERMARK] lines inside the appended runtime-context snapshot at the conversation tail; a tier change is announced on the step it happens. /ctx-pause pauses every watermark enforcement (measurement continues), /ctx-resume restores it, /ctx-handover starts a handover immediately.",
].join("\n");

/** Byte-stable protocol text for subagent sessions (same invariant). */
const PROTOCOL_SUB_TEXT = [
	"[SWITCHMAN:WATERMARK] protocol: this subagent session is guarded by a context watermark measured every step.",
	"ok tier is silent. soft tier: keep reads narrow and drop bulky raw output. hard tier: stop broad reading; wrap toward the final summary. force tier: stop reading and return the final summary now — end the FINAL message with a HANDOFF block: completed / key findings (file:line) / remaining / next steps.",
	"The live tier and the bucketed used-token reading arrive ONLY as [SWITCHMAN:WATERMARK] lines inside the appended runtime-context snapshot; a tier change is announced on the step it happens.",
].join("\n");

/** Static paused line (numbers omitted on purpose: enforcement is off, and a
 * frozen string emits once and never churns the snapshot again). */
const PAUSED_LINE =
	"[SWITCHMAN:WATERMARK] paused — measurement continues, but every watermark enforcement stays off until /ctx-resume.";

/** Root-session live line: "" at ok (token economy), tier advice lines plus
 * the live handover progress (phase/attempt) and auto-cooldown state. */
function renderRootWatermark(level, used, th, status) {
	if (level === "ok") return "";
	const head =
		`[SWITCHMAN:WATERMARK] ${level} tier — used ~${bucketKilo(used)}` +
		` of budget ${kilo(th.soft)}/${kilo(th.hard)}/${kilo(th.force)}`;
	if (level === "soft") return `${head}\nsoft tier: prefer delegating lightweight work (subagent/workflow) over reading more context yourself.`;
	if (level === "hard") return `${head}\nhard tier: stop broad reading (read/glob/grep are budget-limited this turn) and start wrapping up.`;
	const lines = [
		head,
		"force tier: MANDATORY wrap-up now — produce the final answer from what you already hold.",
		// 预留区口径（木木 2026-11-05）：这 1% 是留给写主轴/接力/Task state 的，不是留给再答一句。
		"reserve zone: that headroom is reserved for writing the axis / relay / Task state. Do NOT spend it on one more answer first. Say ONE line out loud that also explains why — 「到线了，这里我先收尾：不是不想答，是到线了得先把这一段写下来，你这句话我记着，下一段接着聊」 — then only write the handover files. If the user asks again while you are wrapping up, answer with at most one short line (mechanical is fine); if the headroom is gone, not answering at all is acceptable — memory completeness beats answering.",
		// 这一趟到底是压还是换，由程序看开关定，模型不许自己猜（木木 2026-11-06 02:4x 点出来的）
		formatRouteLine(status?.shell),
	];
	const phase = status?.phase;
	if (phase === "backup") {
		lines.push(`context handover running: forking the backup session and writing the handover document…`);
	} else if (phase === "compacting") {
		lines.push(`context handover running: compaction attempt ${status?.attempt ?? "?"} (retries while the turn is still running)…`);
	} else if (phase === "continuation") {
		lines.push(`context handover completing: waking this session to fill in the document and continue the task…`);
	} else if (status?.autoHandover) {
		lines.push(
			status?.cooldownMin > 0
				? `automatic handover cooldown: ${status.cooldownMin} min left; run /ctx-handover${status?.tool ? " or call the ctx_handover tool" : ""} to force one now.`
				: `an automatic context handover (backup + document + compaction + continuation) is armed and will fire at the next step boundary${status?.tool ? "; calling the ctx_handover tool triggers it immediately" : ""}.`,
		);
	} else {
		lines.push(`run /ctx-handover${status?.tool ? " or call the ctx_handover tool" : ""} to trigger a manual context handover.`);
	}
	return lines.join("\n");
}

/** Subagent-session live line: the same soft/hard/force absolute-token tiers
 *  as the root line ("" while ok — token economy), with subagent-flavored
 *  advice and the HANDOFF block due at the force tier. Pausing never applies
 *  to subagents (oc index.ts:187-190). */
function renderSubWatermark(used, th) {
	const level = levelOf(used, th);
	if (level === "ok") return "";
	const head =
		`[SWITCHMAN:WATERMARK] subagent ${level} tier — used ~${bucketKilo(used)}` +
		` of budget ${kilo(th.soft)}/${kilo(th.hard)}/${kilo(th.force)}`;
	if (level === "soft") return `${head}\nsoft tier: keep reads narrow and drop bulky raw output.`;
	if (level === "hard") return `${head}\nhard tier: stop broad reading; start wrapping toward the final summary.`;
	return (
		`${head}\nforce tier: stop reading and return the final summary now.\n` +
		`End the FINAL message with a HANDOFF block: completed / key findings (file:line) / remaining / next steps.`
	);
}

/** 欠答清单（木木 2026-11-06）：到线那一刻没答的问题写进 `.dsh-switchman/state/owe.json`，
 *  之后每一步都顶在上下文最前面，直到被标成已答。程序只负责「一直提醒」——
 *  答没答是模型自己的判断，但清单没清就不该开新活。读不到就当没有（fail-open）。 */
function renderOweContext(agent) {
	try {
		const cwd = agent?.session?.header?.cwd;
		if (typeof cwd !== "string" || cwd === "") return "";
		const file = swPath(cwd, "state", "owe.json");
		if (!existsSync(file)) return "";
		let items;
		try {
			items = JSON.parse(readFileSync(file, "utf8"));
		} catch {
			return "";
		}
		if (!Array.isArray(items)) return "";
		const open = items.filter(
			(it) => it && it.done !== true && typeof it.text === "string" && it.text.trim() !== "",
		);
		if (open.length === 0) return "";
		return [
			"[SWITCHMAN:OWE] 欠答清单：前面到线那几轮，有话悬着没答。清单没清之前不许开新活、不许接着聊别的——先把它们答掉，答完再接着说正事。",
			...open
				.slice(0, 4)
				.map((it, n) => `${n + 1}. [${it.at ?? "?"}] 原话（一字未改）：${String(it.text).replace(/\s*\n\s*/g, " / ").slice(0, 400)}`),
			"这一轮开口头一句先把它接回来（把『』里换成清单第一条的原话，别换口气）：",
			"「上一段到线断了，你最后问的那句我一直留着：『<原话>』。我先答这个，答完再回头补上一段没做完的事，你不用再问一遍我刚才说到哪儿。」",
			"答完一条就标掉，别让它们跟着进下一段：python .dsh-switchman\\v3\\run\\main\\main.py 欠答 标 <序号>",
		].join("\n");
	} catch {
		return "";
	}
}

/** Whole live line for one assembly (the tail context); "" whenever anything
 * needed is missing or the session sits at the silent ok tier. */
function renderWatermarkContext(ctx, config, state, agent) {
	try {
		const sessionId = sessionIdOf(agent);
		if (sessionId === null || agent.session === undefined) return "";
		const th = readThresholds(config);
		const used = measureNow(ctx, agent);
		if (used === null) return "";
		if (!isRoot(ctx, agent)) {
			// Subagents share the root soft/hard thresholds; the optional
			// wmSubagentForceTokens override replaces only the force tier
			// (enabled by the wmSubagentCap toggle, 0/0 = follow the root set).
			const subForce = readBool(config.wmSubagentCap, true) ? readNumber(config.wmSubagentForceTokens, 0) : 0;
			const subTh = subForce > 0 ? { ...th, force: subForce } : th;
			return renderSubWatermark(used, subTh);
		}
		// 欠答清单排在整块最前面：它是「先干什么」的答案，比水位更要紧。
		const owe = renderOweContext(agent);
		if (state.paused.has(sessionId)) return owe ? `${owe}\n${PAUSED_LINE}` : PAUSED_LINE;
		const live = handoverOf(sessionId);
		const elapsed = Date.now() - (state.lastHandover.get(sessionId) ?? 0);
		// Cooldown quantized to 5-minute steps so the emitted line stays
		// byte-stable between steps (snapshot re-emits only on change).
		const wm = renderRootWatermark(levelOf(used, th), used, th, {
			autoHandover: readBool(config.wmAutoHandover, true),
			phase: live?.phase,
			attempt: live?.attempt,
			cooldownMin: Math.max(0, Math.ceil((HANDOVER_COOLDOWN_MS - elapsed) / 300_000) * 5),
			tool: state.handoverTool ?? undefined,
			shell: readBool(config.wmNewSessionHandover, false),
		});
		return owe && wm ? `${owe}\n${wm}` : owe || wm;
	} catch {
		return "";
	}
}

// ---- per-turn read accounting ----------------------------------------------

/** Estimated tokens in one tool result (content text blocks, else stringified value). */
function resultTokens(result) {
	try {
		let chars = 0;
		if (Array.isArray(result?.content)) {
			for (const block of result.content)
				if (block?.type === "text" && typeof block.text === "string") chars += block.text.length;
		} else if (result?.value !== undefined && result.value !== null) {
			try {
				chars = JSON.stringify(result.value).length;
			} catch {
				chars = String(result.value).length;
			}
		}
		return Math.round(chars * TOKENS_PER_CHAR);
	} catch {
		return 0;
	}
}

/** Add tokens to a session's turn account (idle window resets it). */
function accountRead(state, sessionId, tokens, now = Date.now()) {
	const prior = state.readUsed.get(sessionId);
	if (prior !== undefined && now - prior.at > IDLE_RESET_MS) {
		state.readUsed.set(sessionId, { used: tokens, at: now });
		return state.readUsed.get(sessionId);
	}
	if (prior === undefined) {
		const entry = { used: tokens, at: now };
		state.readUsed.set(sessionId, entry);
		return entry;
	}
	prior.used += tokens;
	prior.at = now;
	return prior;
}

/** Current turn usage for a session (idle-expired accounts read as zero). */
function turnUsed(state, sessionId, now = Date.now()) {
	const entry = state.readUsed.get(sessionId);
	if (entry === undefined || now - entry.at > IDLE_RESET_MS) return 0;
	return entry.used;
}

/** 页匹配纸条（2026-12-09 木木定）：重合度账里这一段只到黄/红档时，给下一个壳留一行
 *  「能修」的话，只进接力块（`relayNoteBlock`），不进交接文档、不进放行闸判词。
 *  口径（2026-12-09 01:30 木木补）：黄档不是坏了，是旧了（能保养）；红档不是磨损，是配错了页。
 *  只读、fail-open：账读不到、坏行、字段缺一律返回空串——不挡压缩、不记欠账。
 *  匹配：同一壳号（sessionId 去 session- 前 8 位、比的时候都转小写）、轴起与段起毫差 ≤ 15 分钟，
 *  取「轴起离段起最近」的那一条；轴止已经不晚于本段起点的行是上一段，先丢掉（2026-12-09 01:37 Grok 互校）。 */
function 页匹配纸条(cwd, 壳号, 段起毫) {
	try {
		if (typeof cwd !== "string" || cwd === "") return "";
		if (typeof 壳号 !== "string" || 壳号 === "") return "";
		const 起毫 = Number(段起毫);
		if (!Number.isFinite(起毫) || 起毫 <= 0) return "";
		let 文本 = "";
		try {
			文本 = readFileSync(swPath(cwd, "state", "重合度账.jsonl"), "utf8");
		} catch {
			return "";
		}
		let 命中 = null;
		let 最近差 = Infinity;
		const 号小写 = 壳号.toLowerCase();
		for (const 行 of String(文本).split(/\r?\n/u)) {
			if (行.trim() === "") continue;
			let 条 = null;
			try {
				条 = JSON.parse(行);
			} catch {
				continue;
			}
			if (条 === null || typeof 条 !== "object") continue;
			if (String(条.会话 ?? "").toLowerCase() !== 号小写) continue;
			const 轴起毫 = Number(条.轴起) * 1000;
			if (!Number.isFinite(轴起毫)) continue;
			// 2026-12-09 01:37（Grok 互校改的匹配）：原来按「账里最后一条」取，账是追加的，
			// 上一段那笔常常落在本段起点前 15 分钟内、而且写得更晚，于是上一段的黄/红会被贴到这一段上。
			// 真口径：轴止已经不晚于本段起点的行是上一段，先丢掉；剩下的取轴起离段起最近的那条。
			const 轴止原 = 条.轴止;
			const 轴止毫 = Number(轴止原) * 1000;
			if (轴止原 !== undefined && 轴止原 !== null && 轴止原 !== "" && Number.isFinite(轴止毫) && 轴止毫 <= 起毫) {
				continue;
			}
			const 差 = Math.abs(轴起毫 - 起毫);
			if (差 > 15 * 60 * 1000) continue;
			if (差 <= 最近差) {
				最近差 = 差;
				命中 = 条;
			}		}
		if (命中 === null) return "";
		const 判 = typeof 命中.判 === "string" ? 命中.判 : "";
		if (判 !== "黄" && 判 !== "红") return "";
		const 重合数 = Number(命中.重合);
		if (命中.重合 === undefined || 命中.重合 === null || 命中.重合 === "" || !Number.isFinite(重合数)) return "";
		if (typeof 命中.类 !== "string" || 命中.类 === "") return "";
		const 头 = `- 页匹配：${判}档（重合 ${重合数}、${命中.类}）`;
		return 判 === "黄"
			? `${头}——不是坏了，是旧了：机器还在转，边上有偏。保养一下有概率转绿：先跑 \`run\\看重合度.py\` 看这一段的账，再只重切这一页（别整段重切），重切后看账里这一段的判有没有变绿。`
			: `${头}——这不是磨损，是配错了页：先核是不是拿成了邻段的页，再重切这一段。`;
	} catch {
		return "";
	}
}

// ---- layer -----------------------------------------------------------------

/** Mount the context-watermark layer: banner section, budget gates, auto
 *  handover, and the three /ctx-* commands. */
/** 交接路的三个时长（毫秒）。生产一律用这里的默认值。 */
const 交接时缝 = {
	COMPACT_SETTLE_MS: 90_000,
	看门狗毫秒: 20 * 60_000,
	撞忙重试毫秒: 30_000,
	// 2026-12-11（龙娘裁定）：15 秒兜底钟的检查节拍。进这里只为让假宿能把节拍压到几十毫秒
	// 去验「事件与兜底同时来只排一次」，生产值仍然是 15 秒，别的地方不许改它。
	兜底节拍毫秒: 15_000,
	// 等轴接力两轮之间的间隔。同样只为假宿能压短；生产 15 秒不变。
	等轴接力毫秒: 15_000,
};

/** 收场时该不该删这条在途凭据（compare-and-delete 的判据本体，单独导出给测试打边界）。
 *  三条：不是自己的就不删；未决的（底层可能还在跑）不删；其余删。 */
function 该删交接凭据(现凭据, 本趟id, 未决) {
	if (现凭据 === undefined || 现凭据 === null) return false;
	if (typeof 本趟id !== "string" || 本趟id === "") return false;
	if (现凭据.handoverId !== 本趟id) return false;
	if (未决 === true) return false;
	return true;
}

/** 测试专用装配入口：假宿主改时长只能从这里过，且必须是正整数毫秒。
 *  不从环境变量读、也不从 DSH 配置读——那两条都能被父进程或模型参数带进来。 */
function 设交接时缝(部分 = {}) {
	const 新 = { ...交接时缝 };
	for (const 键 of Object.keys(交接时缝)) {
		const 值 = 部分[键];
		if (值 === undefined) continue;
		if (typeof 值 !== "number" || !Number.isSafeInteger(值) || 值 <= 0) {
			throw new TypeError(`交接时缝.${键} 必须是正整数毫秒，收到 ${String(值)}（${typeof 值}）`);
		}
		新[键] = 值;
	}
	Object.assign(交接时缝, 新);
	return { ...交接时缝 };
}

function applyContextWatch(ctx, config) {
	/** Process-lifetime session state (never persisted). */
	const state = {
		paused: new Set(),
		inflight: new Map(), // 2026-12-10（龙娘第二轮 B）：sessionId → 交接凭据（handoverId／冻结目标／命令／状态）。
	// 原来是 Set：只回答「有没有人在压」，答不了「是谁、压的是哪一段」。换成 Map 后，
	// 入口挡人、reconcile（对账）、和「未决不许凭超时释放」都读这一份，不另起第二套权威。
		handoverTool: null,
		axisWake: new Map(), // 写轴：同一趟交接只叫醒一次（重试不重复烧钱）
		relayNoted: new Set(), // 写接力：同一趟交接只在段界插一块（重试不叠块）
		originNoted: new Set(), // 补原文：同一趟交接只往主轴里补一行
		dictationChecked: new Set(), // 听写投递自愈：每个壳只核一次
		reserveNudged: new Set(), // 到线叫醒：同一段只发一次「到线了，先写三样」
		axisRelayWaited: new Set(), // 等轴接力：同一段只等一次（两轮不齐照压，别反复烧 token）
		reserveIdleUnavailable: false, // 到线不抢轮：agent/status 挂不上就没有「收尾」信号，只能退回当场投
		gateBlocks: new Map(), // 「写没写」放行闸：同一样没写最多挡一次
		会话状态: new Map(), // sessionId → 最近一次 agent/status；到线兜底钟在 idle 时捡单
		降级见过: new Map(), // sessionId → agent；只有 agent/status 挂不上时，水位行把壳记在这里给兜底钟
		lastHandover: new Map(),
		readUsed: new Map(),
		// 2026-12-08（哈基米方案 B）：每一轮第一步的钟点。NOW 行按它冻结——轮内一个字节不变，
		// 跨轮（agent/inbox/claimed）才更新，免得轮内跨分钟就把整块 runtime context 重发一次。
		turnNow: new Map(),
		遗留下次: new Map(), // 重启核对：同一壳 60 秒最多起一次 python（核不出结论退 5 分钟）
		待投: new Map(), // 缺项等补齐：sessionId → agent；事件来就重看，5 分钟兜底一次
		// 2026-12-11（龙娘裁定）：15 秒兜底只认下面这三份内存表，不扫盘、不读请求文件、不起 python。
		登记会话: new Map(), // sessionId → agent：见过的顶层壳都登记，兜底钟只扫这一份
		排单: new Map(), // sessionId → { at, 来源 }：已排进调度、还没进 runHandover 的那段缝；防重复排单
		退避到: new Map(), // sessionId → 毫秒时刻：明确未发起（如 busy 拒）后的短退避，不拿冷却到期当重压许可
	};
	/** 宿主 logger 只往控制台打，DSH 一重启就没了——换壳失败时拿不到错误原文只能瞎猜。
	 *  所以同一条 warn 再落一份到 ~/.dsh/logs/switchman-host.log。落盘本身出错不外抛。 */
	const hostLogFile = (() => {
		const home = process.env.USERPROFILE || process.env.HOME || "";
		return home === "" ? null : join(home, ".dsh", "logs", "switchman-host.log");
	})();
	const warn = (message) => {
		const line = `dsh-switchman: ${message}`;
		ctx.logger?.warn?.(line);
		if (hostLogFile === null) return;
		try {
			mkdirSync(dirname(hostLogFile), { recursive: true });
			appendFileSync(hostLogFile, `[${new Date().toISOString()}] ${line}\n`, "utf8");
		} catch {
			/* 日志写不了就算了，绝不能因为它影响交接主流程 */
		}
	};

	// --- A. watermark: byte-stable head protocol + live tail context --------
	// KV-cache invariant (see the file header): everything before the
	// conversation history must stay byte-identical for the whole session,
	// so the head section carries only static protocol text while ALL live
	// numbers travel as runtime context. DSH joins contexts into the
	// "Current runtime context" snapshot and appends it at the tail as a new
	// user message only when its text changes — append-only by construction,
	// the cached prefix is never touched.
	ctx.systemPrompt.section({
		name: "switchman:watermark",
		order: 10500,
		interpolate: false,
		text: (context) => (isRoot(ctx, context?.agent) ? PROTOCOL_ROOT_TEXT : PROTOCOL_SUB_TEXT),
	});
	// 日审的钟：进程只要在跑，每小时看一眼「距上次审过了多久」（木木 2026-11-11 01:31 定）。
	// 为什么挂这儿：他要的是「挂在注入块那一点」，不是闹钟、不是计划任务、也不是会话里
	// 的小提醒。于是塞进每轮都要装配的 NOW 那一行——每轮过一次钟，真跑自测最多一小时
	// 一次；该审了就把那句顶在 NOW 行后面，新壳开门第一眼就看见。
	// 算账和记账全在 `main.py 日审 提醒行`（原来是 `.dsh-switchman\v3\日审自测.py --提醒`）：只读日审账、追一行日志、绝不替
	// 模型判绿。这边只当闹钟，一个数也不自己算——两处算同一个东西，迟早漂。
	const review = { last: 0, line: "", warned: false };
	const REVIEW_EVERY_MS = 60 * 60 * 1000;
	// 2026-11-30（外审全审第 7 条）：日审到点原来只有一句提醒，机器能做的重建没人去领。
	// 到点那一下顺手起一趟重建——脚本自己有共享锁、自己把成败写进 自动重建.json，
	// 这里只负责「叫」：不 await、不挡这一轮、6 小时内只起一次。人工审针那部分仍然是我的活，
	// 两边各记各的状态，谁也不会把谁遮住。
	const AUTO_REBUILD_GAP_MS = 24 * 60 * 60 * 1000;
	let 重建在跑 = false;
	let 重建上次 = 0;
	const 起日审重建 = (cwd) => {
		try {
			if (typeof cwd !== "string" || cwd === "") return;
			if (重建在跑) return;
			if (Date.now() - 重建上次 < AUTO_REBUILD_GAP_MS) return;
			// 账上跑过就按账算，别只靠内存——宿主重启之后内存这份是空的，会白再跑一趟。
			try {
				const o = JSON.parse(readFileSync(swPath(cwd, "sandbox-v3", "state", "自动重建.json"), "utf8"));
				const 起 = Number(o?.上次起 ?? o?.起于 ?? 0);
				if (Number.isFinite(起) && 起 > 0 && Date.now() - 起 * 1000 < AUTO_REBUILD_GAP_MS) return;
			} catch {
				/* 账不在或读不动：当没跑过，起 */
			}
			const 脚本 = swPath(cwd, "run", "日审-重建.py");
			if (!existsSync(脚本)) {
				warn("日审重建：run\\日审-重建.py 找不到，这一趟没起");
				return;
			}
			重建在跑 = true;
			重建上次 = Date.now();
			const 收尾 = (r) => {
				重建在跑 = false;
				try {
					const 尾 = String(r?.stdout || r?.stderr || "").trim().split("\n").slice(-1).join("").slice(0, 200);
					if (r?.error !== undefined && r?.error !== null) warn(`日审重建：${r.error?.message ?? r.error}${尾 === "" ? "" : ` / ${尾}`}`);
					else if (r?.status !== 0) warn(`日审重建没过（status=${r?.status}）：${尾}`);
					else if (尾 !== "") warn(`日审重建：${尾}`);
				} catch {
					/* 记账失败不许往外抛 */
				}
			};
			try {
				const 跑 = swCall(cwd, [], {
					script: 脚本,
					timeout: 900_000, // 重建一次七到九分钟，留够；异步起，不挡交接
					裸环境: true,
					maxBuffer: 16 * 1024 * 1024,
					async: true,
				});
				跑.then(收尾).catch((e) => {
					重建在跑 = false;
					warn(`日审重建炸了：${e?.message ?? e}`);
				});
			} catch (e) {
				重建在跑 = false;
				warn(`日审重建起不来：${e?.message ?? e}`);
			}
		} catch (e) {
			重建在跑 = false;
			try {
				warn(`日审重建起不来：${e?.message ?? e}`);
			} catch {
				/* 同上 */
			}
		}
	};
	// 2026-12-08 00:33（木木 00:29 让办的第二件；哈基米诊断第 2 条）：
	// 原来这一格在装配热路径上**同步**起 Python（每小时一次、超时 20 秒），那一步装配就被堵住。
	// 现在只读缓存、后台刷新：这一步永远拿上一次的结论，新结论下一趟装配才出现。
	// 最坏是「该审了」那句晚一两步顶到 NOW 行后面——比卡住一整步便宜得多。
	const 日审缓路 = (cwd) => join(cwd, ".dsh-switchman", "state", "日审-提醒行.json");
	const 读日审缓存 = (cwd) => {
		try {
			const 值 = JSON.parse(readFileSync(日审缓路(cwd), "utf8"));
			return { line: typeof 值?.line === "string" ? 值.line : "", at: Number(值?.at) || 0 };
		} catch {
			return { line: "", at: 0 };   // 没有缓存、读坏了都当「还没结论」，不抛
		}
	};
	const 写日审缓存 = (cwd, line) => {
		try {
			const 路 = 日审缓路(cwd);
			mkdirSync(dirname(路), { recursive: true });
			writeFileSync(路, JSON.stringify({ line, at: Date.now() }), "utf8");
		} catch (error) {
			warn(`日审提醒写不进缓存（不影响这一轮）：${error?.message ?? error}`);
		}
	};
	const 日审在刷 = new Set();
	const 起日审后台刷新 = (cwd) => {
		if (日审在刷.has(cwd)) return;      // 同一份 cwd 同时只跑一个，别每步都起进程
		日审在刷.add(cwd);
		Promise.resolve()
			.then(() =>
				// 2026-11-13 10:47（木木 10:43 定的第一批）：不带参数敲一下门，屋里自己看日审账
				// 该不该审、退 3 就把那句交回来。外面不按名字点菜。
				swCall(cwd, [], { timeout: 20_000, async: true }),
			)
			.then((run) => {
				// 2026-12-08 哈基米抓的坑（实读 swCall L543–548）：异步版走 execFile，
				// 子进程以非 0 退出码退出时 Node 会塞一个 Error 进 run.error（error.code === 3），
				// 退出 0 时是 null 而不是 undefined。所以只认退出码与 stdout——
				// 原来那句 `run.error === undefined && run.status === 3` 在这里永远是假，
				// 提醒会静默失效。同步版的判断不许照抄到异步版。
				const 码 = typeof run?.status === "number" ? run.status : null;
				const line = 码 === 3 && typeof run?.stdout === "string" ? run.stdout.trim() : "";
				写日审缓存(cwd, line);
				if (line !== "") {
					try {
						起日审重建(cwd);
					} catch (error) {
						warn(`日审重建起不来（不影响这一轮）：${error?.message ?? error}`);
					}
				} else if (run?.error && 码 !== 0 && 码 !== 3 && !review.warned) {
					review.warned = true;
					warn(`日审后台刷新没成（不影响这一轮）：${run.error?.message ?? run.error}`);
				}
			})
			.catch((error) => {
				// 失败也落一条空缓存（带时间）：不落的话每一步都会再起一个进程，越卡越重。
				写日审缓存(cwd, "");
				if (!review.warned) {
					review.warned = true;
					warn(`日审后台刷新没成（不影响这一轮）：${error?.message ?? error}`);
				}
			})
			.finally(() => 日审在刷.delete(cwd));
	};
	const 日审锚路 = (cwd) => swPath(cwd, "sandbox-v3", "state", "日审.json");
	const 日审柜路 = (cwd) => swPath(cwd, "sandbox-v3", "state", "抽屉柜.json");
	const 日审锚已告警 = new Set();
	const 日审柜已告警 = new Set();
	// 2026-12-08 第六刀（木木定：日审锚点本地钟判定）：
	// 直接盯 sandbox-v3/state/日审.json 的「上次审」绝对时间戳，拿本地时钟 Date.now() 相减，
	// 每满 1 小时 +1，满「间隔小时」（默认 24）直接亮提醒并由巡检钟起重建；审完更新锚点立刻归零。
	// 严格要求带完整 YYYY-MM-DD 日期，杜绝跨天只减时分的低级错；与 main.py 到点() 退码彻底解绑（根治 N2）。
	const 读日审锚点判定 = (cwd, nowMs = Date.now()) => {
		if (typeof cwd !== "string" || cwd === "") return { hasAnchor: false, line: "", due: false };
		// 2026-12-08 第六刀补（二夏复核 §三）：python 的 提醒行() 第一步是 `下地(柜)`——
		// 柜不在就只记待机、不催。宿主这里只核柜文件在不在；「针里有没有 V3 天」那套
		// 版本判断（抽屉.版本() 的 V3起日）留在 python，抄进宿主就等于多一处会漂的口径。
		// 柜不在 → 按「没下地」处理，退回缓存路径，不拿旧锚点催人。
		let 柜在 = false;
		try {
			柜在 = existsSync(日审柜路(cwd));
		} catch {
			柜在 = false;
		}
		if (!柜在) {
			if (!日审柜已告警.has(cwd)) {
				日审柜已告警.add(cwd);
				warn("日审锚点：V3 柜（sandbox-v3\\state\\抽屉柜.json）不在，按没下地处理，退回缓存路径");
			}
			return { hasAnchor: false, line: "", due: false };
		}
		const 路 = 日审锚路(cwd);
		let raw = "";
		try {
			raw = readFileSync(路, "utf8");
		} catch (error) {
			if (error?.code === "ENOENT") return { hasAnchor: false, line: "", due: false };
			if (!日审锚已告警.has(cwd)) {
				日审锚已告警.add(cwd);
				warn(`日审锚点读取失败（退回缓存）：${error?.message ?? error}`);
			}
			return { hasAnchor: false, line: "", due: false };
		}
		let obj = null;
		try {
			obj = JSON.parse(raw);
		} catch (error) {
			if (!日审锚已告警.has(cwd)) {
				日审锚已告警.add(cwd);
				warn(`日审锚点 JSON 解析失败（退回缓存）：${error?.message ?? error}`);
			}
			return { hasAnchor: false, line: "", due: false };
		}
		const anchorStr = typeof obj?.上次审 === "string" ? obj.上次审.trim() : "";
		if (anchorStr === "") return { hasAnchor: false, line: "", due: false };
		// 必须包含完整 YYYY-MM-DD 日期 + 时分，绝不接受裸 HH:MM（防止跨天相减出错）
		if (!/^\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$/u.test(anchorStr)) {
			if (!日审锚已告警.has(cwd)) {
				日审锚已告警.add(cwd);
				warn(`日审锚点「上次审」缺少完整日期或格式异常（${anchorStr}），不采信`);
			}
			return { hasAnchor: false, line: "", due: false };
		}
		const iso = anchorStr.replace(" ", "T").replace(/\s*([+-]\d{2})(\d{2})$/u, "$1:$2");
		const anchorMs = Date.parse(iso);
		if (!Number.isFinite(anchorMs)) {
			if (!日审锚已告警.has(cwd)) {
				日审锚已告警.add(cwd);
				warn(`日审锚点「上次审」无法解析为绝对毫秒（${anchorStr}），不采信`);
			}
			return { hasAnchor: false, line: "", due: false };
		}
		const rawGap = Number(obj?.间隔小时);
		const intervalHours = Number.isFinite(rawGap) && rawGap > 0 ? rawGap : 24;
		const elapsedMs = nowMs - anchorMs;
		const wholeHours = elapsedMs > 0 ? Math.floor(elapsedMs / 3_600_000) : 0;
		const due = elapsedMs >= intervalHours * 3_600_000;
		// ⚠️ 文案源头：模块\日审\__init__.py 的 提醒行()（那句还带 _距话()）。
		// 宿主这里为了不走子进程复制了一份；改话术要两边一起改，
		// 夹具-日审锚点钟.mjs 有一条「关键子串两边都有」的断言挡漂。
		const line = due
			? `【日审：该审了（距上次 ${wholeHours} 小时）—— 进门先审今天：拿 抽屉.日审清单() 把今天落的针逐根回原文对一遍（判绿红、红写清哪根为什么），今天新开的格顺手用 抽屉.改名() 改正经名，审完 抽屉.记日审() 自己记账，不用他点头】`
			: "";
		return { hasAnchor: true, anchor: anchorStr, anchorMs, intervalHours, elapsedMs, wholeHours, due, line };
	};
	const 日审见过的cwd = new Set();
	const reviewTick = (cwd) => {
		if (typeof cwd !== "string" || cwd === "") return "";
		const 锚 = 读日审锚点判定(cwd);
		if (锚.hasAnchor) return 锚.line;    // 2026-12-08 第六刀：优先用锚点 + 本地时钟直算，0 子进程、不受退码 1 连坐
		return 读日审缓存(cwd).line;          // 2026-12-08 第一刀：无锚点时退回只读缓存，绝不起进程
	};


	// 时间戳：每一步把**本机钟**递到快照最前面（2026-11-06 19:5x 木木定）。
	// 为什么要程序给：我那天连着几处凭感觉写钟点（现场里写 20:0x / 21:1x，其实才 19:49），
	// 那种错不是打字错，是"凭印象写"。钟就在系统里，让程序每步递一次，就不用再指望
	// 「我记得跑一下 now.py」。口径与 `.dsh-switchman\run\now.py` 完全一致：本机时区、
	// 木木眼前那个钟，不用 UTC 也不用模型估算。精确到分钟——再细就跟水位那行一样每步都变，
	// 白白多推一条快照消息。
	try {
		ctx.systemPrompt.context({
			name: "switchman:now",
			order: 50, // 早于核心的 WORKING_DIRECTORY(100)，落在整块快照的最前面
			required: true,
			interpolate: false,
			text: (context) => {
				const d = new Date();
				const p2 = (n) => String(n).padStart(2, "0");
				const day = `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
				const hm = `${p2(d.getHours())}:${p2(d.getMinutes())}`;
				// 2026-12-08（哈基米方案 B，木木 00:12 定的口径）：NOW 冻结在「这一轮第一步」，
				// 轮内一个字节都不变，跨轮（agent/inbox/claimed 清 Map）才更新。
				// 这样单轮思考三四步、中途跨分钟边界，都不会触发整块快照重发；
				// 分钟精度保住（跨轮立刻是真实时间），轴起止仍由钟索引保证，不受这一行影响。
				// 单轮超长时 NOW 会停在轮首那一分钟——要精确当前分/秒照旧跑 now.py。
				const 会话 = sessionIdOf(context?.agent);
				let 本步 = 会话 === null ? `${day} ${hm}` : state.turnNow.get(会话);
				if (typeof 本步 !== "string") {
					本步 = `${day} ${hm}`;
					if (会话 !== null) state.turnNow.set(会话, 本步);
				}
				const nowLine = `[SWITCHMAN:NOW] ${本步} — 本机钟（Asia/Shanghai）· 写任何时间戳都抄这一行，不许凭感觉；要秒或 unix 秒跑 now.py。`;
				// 日审该审了，就把那句顶在钟后面：报时回调只登记 cwd 与读缓存，后台刷新交由定时器。
				const cwd = context?.agent?.session?.header?.cwd;
				if (typeof cwd === "string" && cwd !== "") 日审见过的cwd.add(cwd);
				const reviewLine = reviewTick(cwd);
				return reviewLine === "" ? nowLine : `${nowLine}\n${reviewLine}`;
			},
		});
	} catch (error) {
		warn(`now context registration failed: ${error?.message ?? error}`);
	}
	// 第 21 轮（木木/龙娘）：压后存引用，下一轮**重新只读查正本轴**，给模型一句明确待办。
	// 默认小黑屋那条路（写轴时没参照）和提前压缩那条路共用这一块，不是提前压缩的附加功能。
	// 程序只回答「有没有、几行、读不读得出来」；三栏写得对不对不归它判。
	try {
		ctx.systemPrompt.context({
			name: "switchman:轴",
			order: 60, // 紧跟 NOW，落在整块快照前面：开门第一眼就是这条待办
			required: false,
			interpolate: false,
			text: (context) => {
				const a = context?.agent;
				const 壳 = sessionIdOf(a);
				const cwd = typeof a?.session?.header?.cwd === "string" ? a.session.header.cwd : null;
				if (壳 === null || cwd === null) return "";
				const 引 = 读轴引用(cwd, 壳);
				if (引 === null) return "";
				const 查 = 查正本轴(cwd, 引.段起, 引.天, 壳, 引.归属天);
				const 头 = `[SWITCHMAN:轴] 本段 ${引.天} ${引.段起}（request ${String(引.requestId ?? "").slice(0, 8)}）：`;
				const 摘 = 引.摘要?.compactionId || 引.摘要?.summarySeq
					? `摘要 ${引.摘要.compactionId ?? "?"} / seq ${引.摘要.summarySeq ?? "?"}`
					: "摘要坐标缺（这一刀的回执没留下 cid/seq）";
				if (查.类 === "存在" && 查.形 !== true)
					return `${头}正本里有这一行，但形式判据没过（${查.形因 ?? "原因不明"}）——先按「写了一半」补齐三栏再去复核，别当已写。轴是大目录、摘要是小目录，小事件不追。`;
				if (查.类 === "存在")
					return `${头}正本里有这一行。拿${摘}作参照复核这一段：轴是大目录、摘要是小目录，小事件本来就不在轴上，不在不追；只查大件有没有漏、有没有说反。摘要只作参照，不许拿它逼轴补东西，也不许拿轴否定摘要。`;
				if (查.类 === "缺失")
					return `${头}正本里没有这一行（草稿不算正本）。先按既有入口把这一段轴补上，再去干别的；补之前别把这一段当已写。`;
				if (查.类 === "不唯一")
					return `${头}同一段起点在正本里有 ${查.条数} 行，先认定哪一行是本段（多余的按挂错处理，别两行凑一行），再去复核。`;
				if (查.类 === "读坏")
					return `${头}正本读不出来（${查.因 ?? "原因不明"}）。先去查文件，不许当缺轴去补。`;
				return "";
			},
		});
	} catch (error) {
		warn(`轴待办 context 注册失败：${error?.message ?? error}`);
	}

	if (typeof ctx.systemPrompt?.context !== "function") {
		warn("systemPrompt.context API unavailable on this DSH host — live watermark line disabled (static head protocol remains)");
	} else {
		try {
			ctx.systemPrompt.context({
				name: "switchman:watermark",
				// After the core placements (WORKING_DIRECTORY 100 … WEB_SURFACE
				// 210), so the watermark line closes the snapshot.
				order: 300,
				required: true,
				interpolate: false,
				text: (context) => {
					const agent = context?.agent;
					// 装配期不交接、不结遗留、不挂待投。唯一的例外是「agent/status 根本挂不上」：
					// 那种情况下没有 idle，纯聊天也没有工具往返，兜底钟不记这一壳就找不到人。这里只记，不投。
					if (state.reserveIdleUnavailable === true) {
						const sid = sessionIdOf(agent);
						if (sid !== null) state.降级见过.set(sid, agent);
					}
					return renderWatermarkContext(ctx, config, state, agent);
				},
			});
		} catch (error) {
			warn(`watermark context registration failed: ${error?.message ?? error}`);
		}
	}

	// ---- 原文落盘：不做（2026-11-04 撤，坑记在 记忆\代码与坑.md）----------
	// 原来这里在 turn/end / compaction/start 上读 session.deriveMessages() 写
	// .dsh-switchman\raw\<sid>.jsonl。撤掉有两个硬原因，两种都是静默的坏失败：
	//   一是 deriveMessages() 给的是「当前上下文」，不是历史。压缩之后它变短，
	//      于是 messages.length <= prev 永远成立 —— 文件从此冻在旧内容上，不报错。
	//      等上下文长回那个长度，slice(prev) 会从错误的位置切，往后追加的是错位
	//      的内容，读的人还以为是真的。
	//   二是进程重启后 transcriptCounts 归零，prev===0 走全量 writeFileSync，
	//      把同名文件整个盖掉（2026-11-04 05:40 真的盖掉了一份 58MB 的原文）。
	// 真正的原文主机自己就在写，边写边压、无损、逐字一样：
	//   .dsh\sessions\<projectKey>\<sid>\session.v4.jsonl.zstd
	// 所以该做的不是再抄一份，是去「发现 → 解包 → 切片 → 入库」。那件事不放在
	// 会话的每一轮里，放旁路扫描器：不占关键路径，它崩了会话照跑。

	// --- C. handover execution: borrow the session's own /compact -----------
	// The desktop profile provides compaction ONLY inside each preset's
	// per-agent isolated group (isolate: { compaction: true }), where the
	// per-agent command-compact /compact command lives; a root plugin cannot
	// inject or resolve that service (inject would wait forever; property/get
	// access throws). The sanctioned bridge is the commands registry itself:
	// ctx.commands.find(agent, "compact") merges that agent's scoped layer and
	// returns the definition whose handler closure already carries the right
	// composition context with compaction injected.
	/** Find the agent's scoped /compact definition without invoking it. */
	const compactDefinition = (agent) => {
		try {
			const definition = ctx.commands?.find?.(agent, "compact");
			return typeof definition?.handler === "function" ? definition : undefined;
		} catch {
			return undefined;
		}
	};

	const sessionCompact = (agent, commandId, signal) => {
		const definition = compactDefinition(agent);
		if (definition === undefined) return undefined;
		const invocation = Object.freeze({
			commandId,
			agent,
			rawInput: "",
			attachments: Object.freeze([]),
			// The borrowed /compact handler (and compactNow behind it) touches
			// signal.throwIfAborted()/aborted unconditionally; the auto path
			// has no real signal, so always carry a fresh un-aborted one.
			signal: signal ?? new AbortController().signal,
		});
		return Promise.resolve(definition.handler(invocation));
	};

	/** First {provider, model} route of a volatile pool field, or null. */
	const firstPoolRoute = (field) => {
		const raw = readValue(field);
		const first = Array.isArray(raw) ? raw[0] : undefined;
		if (first === null || typeof first !== "object") return null;
		return typeof first.provider === "string" && typeof first.model === "string" ? first : null;
	};

	/** Manual handover step 1 — fork a dormant backup child of this session
	 *  through the subagents service's fork provider (the child inherits the
	 *  completed turns, runs one tiny confirmation turn on the economy pool
	 *  model when configured, then stays idle as a browsable snapshot). The
	 *  spec MUST carry a signal: the manager calls spec.signal.throwIfAborted()
	 *  unconditionally, so a missing signal fails the whole fork with a
	 *  TypeError (the live failure observed on 2026-10-01). The append-only
	 *  session log always remains the full-fidelity backup, so a failed fork
	 *  only downgrades the UX, never the data. Returns {childId, reason}. */
	const forkBackup = async (agent, sessionId, signal) => {
		try {
			const economy = firstPoolRoute(config.poolEconomy);
			const started = await ctx.subagents?.startContinuable?.({
				provider: "fork",
				label: "dsh-switchman handover backup",
				signal: signal ?? new AbortController().signal,
				request: {
					parent: agent,
					prompt: [
						{
							type: "text",
							text: "[SWITCHMAN:HANDOVER-BACKUP] This session is a dormant fork snapshot taken immediately before a context handover in the parent session. Do not perform any work. Reply with exactly one line confirming you hold the complete pre-handover state, then stay idle.",
						},
					],
					...(economy === null ? {} : { agentOptions: { provider: economy.provider, model: economy.model } }),
				},
			});
			if (typeof started?.childId !== "string") {
				// 2026-12-07 15:15：连 6 次「returned no child id (null)」，原来分不清是
				// 服务没装（ctx.subagents 缺 / 没有 startContinuable）还是调了回 null。
				// 把服务这一层的形状一起记进那一行，下一次就知道了——不改行为，只加证据。
				const 服务层 = ctx.subagents
					? `subagents 在，startContinuable=${typeof ctx.subagents.startContinuable}`
					: "ctx.subagents 缺";
				const reason = `startContinuable returned no child id (${JSON.stringify(started ?? null)}; ${服务层})`;
				warn(
					`handover backup fork failed for session ${sessionId} (continuing; the append-only log remains the full backup): ${reason}`,
				);
				return { childId: null, reason };
			}
			return { childId: started.childId, reason: null };
		} catch (error) {
			const reason = error?.message ?? String(error);
			warn(
				`handover backup fork failed for session ${sessionId} (continuing; the append-only log remains the full backup): ${reason}`,
			);
			return { childId: null, reason };
		}
	};

	/** One handover-document path per handover run (stamp frozen at run
	 *  start so refreshes overwrite the same file). Null when the session
	 *  exposes no usable cwd. */
	const handoverDocPath = (agent, sessionId) => {
		const cwd = agent?.session?.header?.cwd;
		if (typeof cwd !== "string" || cwd === "") return null;
		const stamp = new Date().toISOString().replace(/[:.]/gu, "-");
		const short = sessionId.replace(/^session-/u, "").slice(0, 8) || sessionId;
		return swPath(cwd, "handover", `${stamp}-${short}.md`);
	};

	/** 写轴：压缩链里固定的一步（收拾草图）。
	 *  口径：清洗补齐 → 判齐（齐了一行不动）→ 只剩要判断的才叫醒 → 叫醒后先看整体、
	 *  允许整行重写 → 等模型真写完再往下压。判断不了=欠账，立即放行。
	 *  fail-open：轴出任何问题都只落日志，绝不挡住压缩。 */
	const AXIS_WAIT_MS = 90_000;
	const AXIS_POLL_MS = 10_000;
	// 双锁的两个常量、箱子签名都提到模块顶层了（waitForAxisRelay 那条路要用同一份口径，免得两条路各算一套）。
	const axisSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
	// 2026-11-12 21:31：轴那棵树收进主程序了。这里只认一个根 —— main.py 写轴 <动作> …，
	// 不再直接拉 run\axis-at-compact.py（那份已改名退休，留作回退）。
	const axisEntry = (cwd) => mainEntry(cwd);
	// 2026-11-13 第二批（木木 10:43 定的「按钮收到屋里」）：这里原来是按名字
	// spawn([... , "写轴", ...args])，第二个朝街的门。宿主这边 0 处调用，拆掉。
	// 压缩前那一下已经在 ensureAxisBeforeCompact 里改成只敲门（不带参数、递料、读 state\轴-本段.json）。
	const runAxis = () => ({ status: 2, out: "写轴这扇门封了（木木 2026-11-13 定）：压缩前敲一下门，别按名字点。" });
	const axisStartOf = (out) => {
		// 起点可能带秒（「接着」行按秒另起，跨壳接当天最晚止也从秒推）。只认到分会把秒截掉，
		// 截完的键认不到自己刚写的那一行，判据就变迟钝——所以秒是可选的，有就带上。
		const hit = /start=(\d{2}:\d{2}(?::\d{2})?)/.exec(out ?? "");
		return hit === null ? "" : hit[1];
	};
	// 「齐」必须由脚本自己说出来：盘 main 的 fail-open 是「异常也返回 0、只打一行 AXIS-FAIL」，
	// 光看 status===0 会把一次崩溃读成「这一段已经写完了」（2026-11-07 04:46 查 already-complete 时发现）。
	// 用词边界而不是 includes：INCOMPLETE 里也含 COMPLETE 那六个字母。
	const axisComplete = (out) => /\bCOMPLETE\b/u.test(out ?? "");
	const axisStartArgs = (start) => (typeof start === "string" && start !== "" ? ["--start", start] : []);
	const ensureAxisBeforeCompact = async (ctx, agent, cwd, sessionId, used, runKey, state, warn, kind = "compact") => {
		if (typeof cwd !== "string" || cwd === "") return "skip";
		// 2026-11-13 22:33：这两个原来定义在下面那个 try 里，而轮询那段（axisSleep 之后调
		// `敲门(false)`）在 try 外面——作用域够不着，日志里今天两趟都报「敲门 is not defined」，
		// 轴门实际一趟都没跑通。提到 try 外面（同 707 行 start 那次的教训）。
		const parseAxisStateAtMs = (raw) => {
			if (typeof raw !== "string") return NaN;
			const s = raw.trim();
			if (s === "") return NaN;
			return Date.parse(s.replace(" ", "T").replace(/\s*([+-]\d{2})(\d{2})$/u, "$1:$2"));
		};
		const 读轴状态 = (敲门前毫 = 0) => {
			try {
				const p = swPath(cwd, "state", "轴-本段.json");
				const v = JSON.parse(readFileSync(p, "utf8"));
				if (v === null || typeof v !== "object") return null;
				// 2026-11-30 外审扩展第 2 条：这个文件是**共享**的（所有会话、所有趟都写它）。
				// 原来这里不核是谁写的、也不核什么时候写的，于是别的会话（或上一趟）留下的
				// 「起」和「齐=true」会被当成本趟的结果，直接进 already-complete 分支。
				// 现在只认会话号对得上的那一份；对不上当「不知道」，宁可重敲一次。
				const 谁 = typeof v.会话 === "string" ? v.会话 : "";
				if (!axisStateSessionMatches(谁, sessionId)) {
					warn(`轴：state 里那份是别的会话（${谁}）留下的，这一趟不认`);
					return null;
				}
				// 2026-12-08 第四刀（N3）：同会话也要核新旧，防止敲门未落盘时读到上一趟残留。
				// 优先核 v.at（精确到秒，容忍 5 秒取整/时钟抖动）；缺 v.at 时退回核文件 mtimeMs。
				if (Number.isFinite(敲门前毫) && 敲门前毫 > 0) {
					const hasAt = v.at !== undefined && v.at !== null && String(v.at).trim() !== "";
					if (hasAt) {
						const atMs = parseAxisStateAtMs(v.at);
						if (!Number.isFinite(atMs) || atMs < 敲门前毫 - 5_000) {
							warn(`轴：state 里那份太旧或时间坏了（at=${v.at}），不像这一下敲门刚写的，不认`);
							return null;
						}
					} else {
						const mtimeMs = statSync(p).mtimeMs;
						if (!Number.isFinite(mtimeMs) || mtimeMs < 敲门前毫 - 5_000) {
							warn("轴：state\\轴-本段.json 没被这一下敲门刷新（mtime 太旧），不认");
							return null;
						}
					}
				}
				return v;
			} catch {
				return null;
			}
		};
		const 敲门 = async (第一下) => {
			// 2026-12-08 第四刀（N3/N4）：改异步 + 同 cwd 并发闩，不再阻塞宿主事件循环；
			// 退码 0/3 正常；退码 1 且无 stderr、无「轴对账没做成」时降级告警并照读（交由新鲜度闸把关）；
			// 其余超时/信号/启动失败/轴对账失败一律拒读盘上旧状态。
			const 敲门前毫 = Date.now();
			let 跑 = null;
			let 基线毫 = 敲门前毫;
			try {
				const { promise, startedAt } = runAxisKnockProcess(cwd, {
					ERXIA_AXIS: "1",
					ERXIA_SESSION: sessionId ?? "",
					ERXIA_USED: String(used ?? ""),
					ERXIA_AXIS_REASON: kind === "shell" ? "木木说换壳了，我按约定写这份交接，下一个我从这儿接。" : "",
					ERXIA_AXIS_SHELL: kind === "shell" ? "1" : "0",
					...(第一下 ? { ERXIA_AXIS_FIRST: "1" } : {}),
				});
				if (Number.isFinite(startedAt) && startedAt < 基线毫) 基线毫 = startedAt;
				跑 = await promise;
			} catch (error) {
				// 2026-11-30（同上）：敲门失败就别去读文件了——那份很可能是上一趟留下的。
				// 回「不知道」，让外面继续等／继续重敲，别拿别人的结论当自己的。
				warn(`轴：敲门没成（${error?.message ?? error}）`);
				return null;
			}
			const 判 = classifyAxisKnockRun(跑);
			if (判.ok === false) {
				warn(`轴：敲门异常（${判.reason}），不采信盘上旧状态`);
				return null;
			}
			if (判.ok === "degraded") {
				warn(`轴：敲门降级（到点别的事异常，轴状态仍按新鲜度复核；${判.reason}）`);
			}
			return 读轴状态(基线毫);
		};
		try {
			if (!existsSync(axisEntry(cwd))) return "skip";
		} catch {
			return "skip";
		}
		const base = ["--cwd", cwd, "--session", sessionId ?? "", "--used", String(used ?? "")];
		const extra = kind === "shell" ? ["--reason", "木木说换壳了，我按约定写这份交接，下一个我从这儿接。"] : [];
		// start 提到 try 外面（2026-11-07 04:46）：catch 里也要用它收尾（land 得按同一把键铺）。
		// 原来它是 try 里的 const，catch 那句 `axisStartArgs(start)` 直接 ReferenceError
		// 「start is not defined」——又被 catch 里那层空 catch 吞掉，等于出错那一趟 land 永远不跑。
		// 16:15 与 03:32 那两条「交接第 1 次：写轴没做成（start is not defined）」就是它。
		let start = "";
		let 已叫醒 = false;
		// 2026-12-07 15:05 修作用域（龙娘第五轮前置）：算本段齐 / 目标起毫 原来定义在下面 try 里，
		// 而等待循环（1698 行那个 while）在 catch 之后、try 之外，引用它必然抛
		// 「算本段齐 is not defined」——14:36:47 那趟「交接第 1 次：写轴没做成」就是它，
		// 叫醒明明成功、等待循环却一进来就崩，闸因此只看到缺轴。
		// 提到函数体顶层，try 里只赋值；判据本身一个字没改。
		let 目标起毫 = NaN;
		const 算本段齐 = (状) =>
			状?.齐 === true &&
			axisStateSessionMatches(状?.会话, sessionId) &&
			Number.isSafeInteger(目标起毫) && 目标起毫 > 0 &&
			Number(状?.起毫) === 目标起毫;
		try {
			// 2026-11-13 第一批（木木 10:43 定的「按钮收到屋里」）：宿主原来点 sanitize / check /
			// land / debt / mark-missing 五个名字，遥控器就在门外。现在只敲一下门（不带参数），
			// 把「哪个会话、用了多少、是不是换壳」当料递进去；洗不洗、齐不齐、落不落由 main.py
			// 的「到点」自己定，结论写在 state\轴-本段.json 里，这里只读。
			const 状1 = await 敲门(true);
			start = typeof 状1?.起 === "string" ? 状1.起 : "";
			// 2026-12-07 龙娘第四轮洞1：把「本趟认领的目标」固定一次（壳 + 规范绝对起毫），
			// 所有认齐的出口共用这一个判据——初齐、等待循环、硬顶都不许各自看「齐 === true」。
			// 缺会话、起毫变了（换刀）、读坏/不可判，都不算这个目标齐。
			目标起毫 = Number(状1?.起毫);
			// 起点拿不到就**不许**再跑「不带 --start 的 check」（2026-11-07 04:46 的根因就在这儿）：
			// 不带起点时脚本会自己从工作件最后一行去认「本段」，认到的多半是**上一条已经写完的行**，
			// 于是判 COMPLETE、status 0、这一格报 already-complete——本段一个字没写也没叫醒。
			// 04:18 那趟：sanitize 给的是上一段的起 02:28:15（那行 02:28:15-03:32 已结账），
			// check 判它齐 → already-complete；闸按真起点 04:18 去核，自然判缺轴、缺样硬放行。
			// 现在 04:46 起：sanitize 会按「当天最晚的止」给出本段真正的起点 03:32（见 axis-at-compact.py
			// 的 current_start）；真的连锚都没有时，这一格判不了，就不判齐——留给闸按缺轴记欠账。
			if (start === "") {
				warn("轴：这一下没给出起点（判不了这一段从哪儿起），不判齐——留给闸记欠账");
				return "undecidable";
			}
			// 齐不齐、有没有落，全是 main.py 到点那一下自己写进 json 的结论；这里不点菜
			// 2026-12-07 复审 C：外层「齐」也不许立刻走。齐只是那一刻的结论，箱子可能正写到一半
			// （04:08 那趟是闸先判、我后写；反过来同理）。等箱子停满 15 秒再认，最多等 60 秒。
			if (状1.齐 === true) {
				const 稳了 = await 等箱子停住(cwd, 60_000);
				// 2026-12-07 龙娘第二轮 C3：等完不能相信 20 秒前那份快照——要重新问一次
				// 「现在还是齐、还是本会话、还是这个起点」，三样都对才认 already-complete。
				if (稳了) {
					const 状2 = await 敲门(false);
					// 2026-12-07 第四轮洞1：复核跟下面所有出口共用同一个判据（壳 + 固定起毫）。
					if (算本段齐(状2)) return "already-complete";
					warn("轴：等箱子停住后复核没过（齐／同壳／同目标 三者不齐），按没齐往下走");
				} else {
					warn("轴：判齐了但箱子还在动（等满 60 秒），按没齐往下走");
				}
			}
			if (状1.齐 === null) return "undecidable"; // 判断不了：程序自己已经记了欠账并落了
			// 换壳路径不叫醒（旧会话马上归档，叫醒它只会和归档抢）：程序自己记欠账、标缺、落
			if (kind === "shell") return "shell-incomplete";
			// 2026-11-06 21:52：叫醒闩也落盘，写法照 noteRelayAtBoundary。
			// 为什么：键原来是 runKey（每趟一个新的文档路径），进程一重启就对不上，同一个段会被再叫醒一次、
			// 再烧一次模型；木木要的是重启之后也不重写（这里是不重叫）。换成段键「日期|会话号|段起点」。
			// 日期在这里拿不到 triple（段界是交接链后半段才判出来的），只能退回「现在」——写法跟
			// noteRelayAtBoundary 里 dayKey 的兜底一模一样（ISO 的 UTC 日），两个闩的日期口径才对得上。
			// 键里带着段起点，所以 UTC 日在本地 08:00 才翻页也不会把不同段认成同一段；最坏是重启正好
			// 跨过那一刻时多叫一次——宁可多叫，绝不少做。
			// start 为空（sanitize 没给出起点）就不落盘、只留内存闩：键里没有段起点等于把这一天所有段
			// 当成同一段，落下去了后面的段会被永久跳过。
			// 2026-11-07 02:25 改：日必须取**本地日**。原来这里是 `new Date().toISOString().slice(0, 10)`（UTC 日），
			// 本地 00:15 会被记成前一天 11-06；而 relay 那把键用的是 triple.day（probeTriple 里的 localDate()），
			// 于是同一次交接两把键差一天，doctor 的「三样日期键打架」那条红就是这么来的。
			// 上面那句「跟 noteRelayAtBoundary 的兜底一模一样」已经不成立了（那边是本地日），一并改掉。
			// 2026-12-09 13:30（巡视第 5 条，真收口）：叫醒账原来自己拼键、起点带秒，跟 block 账那把你
			// 截到分的键差一截，醒来那句「上一趟缺的是」永远查不到。现在两处都走 `段账本键`（同一把尺：
			// 天＝交接当天本地日、起点截到分），跟闸的 block 键、triple.day 对齐。
			const axisDay = localDate();
			const axisKey = start === "" ? null : 段账本键(sessionId, { 起: start }, Date.now());
			// 轴叫醒这一次发不发：纯函数，桩测直接 import（见 test-到线不抢轮.mjs）。
			// 语义（2026-11-19 木木定）：
			//   · 同一趟交接只叫一次（attempt() 是 busy 退避重试循环，不 latch 会反复烧钱）
			//     ——axisWake 闩（这次 attempt 循环里叫过）或账本（重启前叫过）任一为真就不再发；
			//   · 到线那条作业单发过也照叫。老版本在下面留了一条例外：「到线那一刻程序
			//     已经发过一条只写三样的叫醒，这里不再说第二遍，免得同一段写两回」。
			//     那条例外把「发过作业单」当成「写了」——可作业单只是排队（followup 要等
			//     模型轮到它那一轮才生效），模型可能压根没轮到、或者轮到了也没写轴和接力。
			//     所以现在：轴和接力不齐就再叫一次；只叫一次由上面那个闩保证，叫完仍不齐
			//     才走下面的等 + 记账 + 照压。
			const wake = axisWakeVerdict({
				latched: state.axisWake.has(runKey),
				journaled: axisKey !== null && journalHas(cwd, "axis", axisKey),
			});
			if (wake === "waiting") {
				state.axisWake.set(runKey, "woken"); // 账本说这一段叫过了：只补内存闩，不再发第二条
				return "waiting";
			}
			// 2026-12-08 第二刀（B2）：内存闩延后到 agent.followup 成功之后再置，避免未发出就锁死重试。
			// 2026-12-07 复审 C：段起日／归属天要提在这里算一次，别放在下面那个 IIFE 里——
			// 话术最后那句「只改 segments/<起日>.md」在 IIFE 外面，原来引的是 IIFE 里的 const，
			// 一求值就 ReferenceError（「起日 is not defined」），followup 直接抛、记成 missing。
			const 本段 = (() => {
				try {
					const v = JSON.parse(readFileSync(swPath(cwd, "state", "轴-本段.json"), "utf8"));
					if (!axisStateSessionMatches(v?.会话, sessionId)) return null;
					const 毫 = Number(v?.起毫);
					if (!Number.isFinite(毫) || 毫 <= 0) return null;
					const 起日 = axisRelayLocalDate(毫);
					return { 起日, 归属: 归天(毫, Date.now()) || 起日 };
				} catch {
					return null;
				}
			})();
			const 本段起日 = 本段?.起日 ?? localDate();
			const 本段归属 = 本段?.归属 ?? 本段起日;
			if (typeof agent?.followup !== "function") {
				throw new Error("agent 没有 followup()");
			} else {
			agent.followup({
				id: `axis-${Date.now()}`,
				role: "user",
				content: [
					{
						type: "text",
						text: [
							// 「这不是第一次」必须由程序说出来（2026-11-06 22:48 木木：写进程序，别写进文档）。
							// 以前换壳/重启之后，新的一趟看见的永远是「这一段还缺内容」，像第一次；
							// 于是同一个动作再走一遍、撞同一面墙。次数从账本的 block 行算，算不出来就不说这句。
							// 醒过来先报处境（2026-11-06 23:52 木木定的「小黑屋」）：被叫醒那一刻上一轮的上下文已经没了，
							// 我不知道自己是第几次、上一趟断在哪、我写的那行有没有落进正本。这些全是盘上的事实、
							// 程序拿得到，就该先说给我听；「我上一轮想过什么」盘上没写就没有，不许编。
							...(() => {
								const out = [];
								const sid8 =
									typeof sessionId === "string" ? sessionId.replace(/^session-?/u, "").slice(0, 8) : "";
								// 2026-12-07 复审 C：这里直接用上面算好的本段起日/归属天，别再自己读一遍——
								// 两处各算一次就是下一个「话术与判据各说各话」的起点。
								const 起日 = 本段起日;
								const 归属 = 本段归属;
								const day = 起日;
								const segFile = swPath(cwd, "axis-work", "segments", `${起日}.md`);
								const axisFile = swPath(cwd, "axis", "正本", "轴", `${归属}.md`);
								const pickKey = (line) => {
									// 2026-11-07 02:25：认行首可选的日期前缀。跨天那一段在账本里写成
									// `- 2026-11-06 23:20-2026-11-07 00:15 [sid] …`，老正则第一个 token 就死，
									// 于是这一行在叫醒话术里永远是「看不见」，起点也跟着算成 00:00。
									const m = /^-[ \t]+(?:[A-Za-z]{1,2}[ \t]+)?(?:\d{4}-\d{2}-\d{2}[ \t]+)?(\d{1,2}:\d{2}(?::\d{2})?)/u.exec(line);
									return m === null ? "" : m[1];
								};
								const norm = (hm) => (hm === "" || hm === undefined || hm === null ? "" : String(hm).split(":").length >= 3 ? String(hm) : `${hm}:00`);
								const wantStart = norm(typeof start === "string" ? start : "");
								// ① 这一段上一趟缺过什么。
								// 2026-11-12 06:53 木木把这句「这是第几次叫我」踹走了：次数没用——箱子
								// 一次只放一份，塞不进去人就非得打开看一眼；数第几次是我自己的账，不用念给他听。
								// 2026-12-09 13:20（巡视第 5 条，先止住漏）：叫醒账那把键可能带秒（`…|20:10:36`），
								// 而 block 账记的是截到分的键（`…|20:10`），于是这句「上一趟缺的是」永远查不到。
								// 这版只做加法：原键查不到再拿「截到分」的键补查一次，现有 journal 的键一个字不动。
								// 真正的收口是抽一个 段键()（天取 triple.day、统一截分），记在任务账 339，等带回归再做。
								let rows = axisKey === null ? [] : journalRows(cwd, "block", axisKey);
								if (rows.length === 0 && axisKey !== null) {
									const 截分键 = axisKey.replace(/^(\d{4}-\d{2}-\d{2}\|[^|]*\|\d{1,2}:\d{2}):\d{2}$/u, "$1");
									if (截分键 !== axisKey) rows = journalRows(cwd, "block", 截分键);
								}
								if (rows.length > 0) {
									const last = rows[rows.length - 1];
									const missing =
										Array.isArray(last?.missing) && last.missing.length > 0
											? last.missing.join("、")
											: "没记下来";
									const why =
										typeof last?.why === "string" && last.why.trim() !== ""
											? `，程序当时给的理由是「${last.why.trim()}」`
											: "";
									out.push(`这一段上一趟缺的是「${missing}」${why}——缺口还在，补上再压。`);
								}
								// ② 我上一轮写的那行在不在草稿里、进没进正本
								const segRows = readTextIfAny(segFile)
									.split("\n")
									.filter((l) => l.trim().startsWith("- "));
								const mine = segRows.filter((l) => sid8 !== "" && l.includes(`[${sid8}]`));
								// 同键可能有两行（程序的记号 + 我写的真行），取**最后一行非记号**：
								// 跟 find_key 一个道理，别让占位行冒充我上一轮写的东西（23:20 就是这么丢的行）。
								const sameKey = mine.filter((l) => norm(pickKey(l)) === wantStart);
								const solid = sameKey.filter((l) => !l.includes("AXIS-MISSING"));
								const myRow =
									solid.length > 0
										? solid[solid.length - 1]
										: (sameKey[sameKey.length - 1] ?? mine[mine.length - 1] ?? null);
								const axisRows = readTextIfAny(axisFile)
									.split("\n")
									.filter((l) => l.trim().startsWith("- "));
								const landed = axisRows.some((l) => norm(pickKey(l)) === wantStart);
								if (myRow === null) {
									out.push(`草稿（.dsh-switchman/axis-work/segments/${day}.md）里没有起点 ${start ?? "?"} 的行——要么我还没写，要么写在了别的起点上。`);
								} else if (myRow.includes("AXIS-MISSING")) {
									out.push(`草稿里起点 ${start ?? "?"} 那行是程序写的占位行（AXIS-MISSING），不是我写的：我上一轮可能压根没写。`);
								} else if (landed) {
									out.push(`起点 ${start ?? "?"} 的行已经铺进正本了——正本别碰，缺的只是别的样。`);
								} else {
									out.push(`我上一轮写的行还在草稿里、没进正本（起点 ${start ?? "?"}）——大概率是 land 没认到键，不是没写；要写就改这一行。`);
								}
								// ③ 正本尾部是不是程序占位
								const tail = axisRows[axisRows.length - 1] ?? "";
								if (tail.includes("AXIS-MISSING")) out.push(`正本最后一条是程序占位行（${tail.slice(0, 40)}…），这一段的正本里没有真行。`);
								// ④ 现在几点、这一段从几点起
								if (typeof start === "string" && start !== "") out.push(`现在 ${localHm(Date.now())}，这一段从 ${start} 起（段起日 ${起日}，归属天 ${归属}）——写轴就照抄这个起，不许按页头/壳首自己算（2026-12-07 定：起止按「双圆重合度」判，偏十几秒不再算错，但差几小时照样拦）；止写页头真末。`);
								return [
									"【先说清我醒过来时的处境】",
									...out.map((x) => `· ${x}`),
									"· 我上一轮想过什么、犹豫过什么，盘上没写就没有了，我不会编。",
									"",
								];
							})(),
							"[SWITCHMAN:AXIS] 第二次叫醒（验后补催，不是重复发）：第一次叫醒已经喊过一轮、那一轮该写的写了；压缩前再核一遍，这一段还没齐，所以补这一声。上面「先说清我醒过来时的处境」那几行就是挂牌——它写着哪样齐了、哪样没齐，照着它补。",
							"这一段还缺内容，顺序写死，不许倒：",
							"① 先看整体——把那一行跟你记得的这一段对一眼：做了什么、聊了什么、停在哪，是不是这段真实形状；",
							"② 歪了就整行重写（覆盖那一行，不是打补丁，也不是只补时间）；",
							"③ 对得上，才按缺的字段补；",
							"④ 醒来时上下文已经不对（等太久 / 被别的触发抢先压过 / 记不清了）→ 在这一行写「｜状态：判断不了」，不许装作看清。",
							"⑤ 顺手写接力：在 记忆\\接力.md 顶部插一块这一段的三行（模板就在那个文件里：上一轮干了什么 / 哪儿没做完卡在哪 / 接手怎么做），标题写 `## 压缩交接 — <日期> <时:分>`。这一块是给下一个我拆开尝的，写具体点；写不出实情就写「判断不了」，别写空话凑数。",
							"⑥ 顺手在针单 `.dsh-switchman/sandbox-v3/state/针单.jsonl` 追加一行（一行一根针，JSON 一行）：{\"天\":\"2026-11-14\",\"段\":\"07:16\",\"格们\":[\"2.11\"],\"名\":\"\",\"说法\":\"\",\"轮\":3,\"写于\":\"2026-11-14 07:16:00\"}。段只写起点（段尾程序从轴上找）；轮是这一段第几轮，不知道就写 null；柜里已有的格「名」「说法」不用写，要建新格这两样必须给、写不出就留空，不要瞎编——程序不并格，格对不上就拒。",
							`轴那边只改 .dsh-switchman/axis-work/segments/${本段起日}.md（段起日那一份，不是「今天」那一份）里起点为 ${start} 的那一行，不要新增第二行；接力那边只插一块，别动别的段。补完就结束这一轮，别做别的。`,
							"⚠️ 记忆\\轴.md 和 记忆\\轴\\<日期>.md 一个字都别碰，连标题里的日期和「N 段」都别改——程序 land 会把这一行铺进去，你动了就是串天（2026-11-06 00:31 就是这样把昨天的 7 段抄进了今天的主轴，还漏了最后一段）。",
							"③ 不要向木木播报这件事：别在回复里说「壳到了 / 我要去写接力 / 你放心我写好了」。写完一两句话接上刚才的对话就行，交接是程序的事，不用你宣布。",
						].join("\n"),
					},
				],
				source: { kind: "user" },
			});
			已叫醒 = true;
			state.axisWake.set(runKey, "woken");
			await ctx.sessions?.flush?.(agent.session);
			}
			// 真发出去了才落账（放在 flush 之后、try 之内）：followup 抛的时候走下面的 catch 写欠账，
			// 账本上不许留「叫过了」——否则重启后这一段就再也不会被叫醒（2026-11-06 21:52）。
			if (axisKey !== null) journalAppend(cwd, { item: "axis", key: axisKey, sessionId });
		} catch (error) {
			// 2026-12-08 第二刀（B1a/B1b）：程序异常不再折成业务 "missing"，按是否已发 followup 分流为 error(wake/flush)。
			const reason = String(error?.message ?? error);
			const stage = 已叫醒 ? "flush" : "wake";
			warn(`${已叫醒 ? "已叫醒模型但收尾/flush 失败" : "叫醒模型补轴失败"}（不折成 missing，继续走闸记账）：${reason}`);
			return { status: "error", stage, reason };
		}
		// 等：只看屋里那份结论（模型这一轮把行写进草稿，到点那一下自己判齐、自己落）
		// 双锁（木木 2026-12-06 05:42 定）：锁一是时间，锁二是箱子（草稿）的文本量；两个同时满足才放行。
		// 今晚 04:08:05 闸到点就判、我 04:08:36 才落笔，就是只有时间锁、没有箱子锁的现场。
		// 箱子 = `axis-work\segments\*.md`（写轴那边「草稿是暂存箱」）；跨零点那一段可能落今天也可能落昨天，
		// 所以整目录一起看：哪一份在涨都算「我还在写」。
		try {
			const 箱子签名 = () => axisBoxSignature(cwd);
			const deadline = Date.now() + AXIS_WAIT_MS;
			const 硬顶 = deadline + AXIS_BOX_HARD_MS;
			let 上签 = 箱子签名();
			let 稳住自 = Date.now();
			// 2026-12-07 复审 327：判齐也不能立刻就走。04:08 那趟的教训是「闸先判、我后写」，
			// 但反过来的形状一样坏：模型先写一行占位/半行，箱子正写到一半，闸看到「齐」就放行，
			// 压下去的那一行是不完整的。所以齐也要满足箱子锁——停住满 15 秒才算真写完。
			// 箱子要是一直在动（真的在长），到硬顶仍然认它齐过——不能因为「一直有人写」把这一趟判没写。
			let 见过齐 = false;
			while (Date.now() < 硬顶) {
				await axisSleep(AXIS_POLL_MS);
				const 状 = await 敲门(false);
				if (状?.齐 === null) {
					state.axisWake.set(runKey, "decided");
					return "undecidable";
				}
				// 第四轮洞1 + 2026-12-08 第三刀（第 7 点）：等待循环共用「本段齐」判据；
				// 敲门瞬时失败返回 null 时不覆写上次已确认的 见过齐，避免超时冲掉已齐状态。
				if (状 !== null) 见过齐 = 算本段齐(状);
				const 签 = 箱子签名();
				if (签 === null || 签 !== 上签) {
					上签 = 签;
					稳住自 = Date.now();
				}
				const 稳 = Date.now() - 稳住自 >= AXIS_BOX_STABLE_MS;
				if (见过齐 && 稳) {
					state.axisWake.set(runKey, "decided");
					return "model-wrote";
				}
				// 两道锁同时满足：时间到点，且箱子已经停住（不再长）
				if (Date.now() >= deadline && 稳) {
					if (见过齐) {
						// 齐过、只是箱子还没停满 15 秒就到点了：按齐算（少放一次假的「没写」）
						state.axisWake.set(runKey, "decided");
						return "model-wrote";
					}
					warn(`轴没等齐（等满 ${AXIS_WAIT_MS / 1000} 秒）：已留 AXIS-MISSING 与欠账，继续压缩`);
					state.axisWake.set(runKey, "decided");
					return "missing";
				}
			}
			if (见过齐) {
				warn("箱子一直在长（等到硬顶）：这一趟见它齐过，按齐走");
				state.axisWake.set(runKey, "decided");
				return "model-wrote";
			}
			warn(`箱子一直在长（等满 ${AXIS_WAIT_MS / 1000} 秒后又等了 ${AXIS_BOX_HARD_MS / 1000} 秒）：照压，缺什么已记账`);
			state.axisWake.set(runKey, "decided");
			return "missing";
		} catch (error) {
			const reason = String(error?.message ?? error);
			warn(`等轴写完阶段抛错（不折成 missing，继续走闸记账）：${reason}`);
			state.axisWake.set(runKey, "decided");
			return { status: "error", stage: "wait", reason };
		}
	};


	/** 交接时自动取一块「记忆注入」料：跑 `.dsh-switchman/v3/inject.py`（2026-11-11 从 memory 那份切过来），
	 *  不给 --问（脚本自己拿 现场.md 最后一条流水当问题），把输出交给新壳，
	 *  免得新壳开工先整篇读 接力.md（55K）+ 常设.md（36K）。
	 *  解释器路径优先读 `.dsh-switchman/memory/python-path.txt`——机器相关的
	 *  东西放工作区里，不改插件配置：PATH 上那个 python 在这台机器上是个空壳。
	 *
	 *  2026-11-06 改「答问优先」：这块永远是新壳读到的第一块，所以它开头必须是
	 *  **上一轮对方最后那一句原话**（+ 先答那一问的硬要求）。注入脚本成不成功不影响
	 *  这一块：拿不到注入内容就只交答问那一块，原话摘不到就显式写「原话没取到（原因）」。
	 *  wood 传进来就不重跑摘原话的脚本（调用方已经摘过一次）。
	 *  fail-open：注入拿不到只 warn，交接照旧（但答问块一定在）。 */
	const buildInjectBlock = (cwd, wood) => {
		const detail =
			wood === undefined
				? typeof cwd === "string" && cwd !== ""
					? lastWoodLine(cwd, "")
					: { ok: false, why: "没有工作区路径，摘不到会话日志" }
				: wood;
		const answer = formatAnswerFirstBlock(
			detail && detail.ok === true ? detail : null,
			detail && detail.ok === true ? "" : (detail?.why ?? "原因不明"),
		);
		/** 未清的欠账要念给「会思考的那一方」听（2026-11-06 23:43，WB 合并清单第 0 条）：
		 *  债记在纸面上只解决「事后查得到」，不解决「活的那个我不知道为什么卡住」——
		 *  今晚四次撞墙，闸的判词只落在日志和文档头里，正在干活的我一句都没听见。
		 *  这里把今天最后三条债接进注入块：新壳第一眼就看见上一段为什么没写、下一步该补哪儿。
		 *  债「清没清」不在这里判断（那是 land 的事），这里只保证它被念出来。 */
		const debtDigest = (cwd) => {
			try {
				const path = swPath(cwd, "state", "闸欠账.jsonl");
				const today = new Date().toISOString().slice(0, 10);
				const rows = readTextIfAny(path)
					.split("\n")
					.filter((line) => line.trim() !== "")
					.map((line) => {
						try {
							return JSON.parse(line);
						} catch {
							return null;
						}
					})
					.filter((row) => row !== null && typeof row.at === "string" && row.at.slice(0, 10) === today)
					.slice(-3);
				if (rows.length === 0) return "";
				const lines = rows.map((row) => {
					const why = Array.isArray(row.reasons)
						? row.reasons.map((r) => `${r.item}（${String(r.why ?? "").trim() || "程序没拿到理由"}）`).join("；")
						: "";
					const mode =
						row.mode === "passthrough" ? "不设卡照压" : row.mode === "skip" ? "land 没认到" : "硬放行";
					return `· ${String(row.at).slice(11, 16)}Z ${row.kind ?? "?"}（${mode}）缺 ${
						(row.missing ?? []).join("、") || "?"
					}${why === "" ? "" : `：${why}`}`;
				});
				return `\n\n【闸记下的未清欠账（今天最后 ${rows.length} 条，别当没发生）】\n${lines.join("\n")}\n`;
			} catch {
				return "";
			}
		};
		const onlyAnswer = () => ({ text: answer, body: "", answer, ms: 0 });		if (typeof cwd !== "string" || cwd === "") return onlyAnswer();
		/* DECISION: 注入块改用 V3 那份 | when: 2026-11-11 | cause: 宿主一直写死 V2 的 memory/inject.py，
		   木木 02:28 说「新身体快做好了、时间不多了」，入口不切过去等于 V3 白做 */
		// 原来跑 `.dsh-switchman\v3\inject.py`（无参数）；2026-11-12 改指主程序
		const script = mainEntry(cwd);
		try {
			if (!existsSync(script)) {
				warn("记忆注入块没生成：main.py 不在（不影响交接，答问那一块照带）");
				return onlyAnswer();
			}
		} catch {
			return onlyAnswer();
		}
		try {
			const started = Date.now();
			const run = swCall(cwd, ["注入"], {
				timeout: 90_000,
				/* ERXIA_MEM：V3 的 MEM 默认落沙箱（sandbox-v3\记忆，里面没有接力/常设），
				   这里显式指回真记忆柜，否则新壳读到的是一份空料。| 2026-11-11 */
				/* AXIS_LANE=1：轴车道闸（木木 2026-11-11 05:14 点头开）。不开时检索不走轴那一条；
				   开了每次检索多走一跳，两门＋两问验已过。改这里要重启 DSH 才进进程。| 2026-11-11 */
				env: { ERXIA_MEM: join(cwd, "记忆"), AXIS_LANE: "1" },
			});
			const text = typeof run.stdout === "string" ? run.stdout.trim() : "";
			if (run.error !== undefined || run.status !== 0 || text === "") {
				warn(`记忆注入块生成失败（不影响交接）：${run.error?.message ?? `exit ${run.status}`}`);
				return onlyAnswer();
			}
			const ms = Date.now() - started;
			warn(`记忆注入块已生成：${text.length} 字，${ms}ms`);
			const body = text.slice(0, 4000);
			// 注入块 = 答问块 + 原来的取料 + 今天的未清欠账；text 给首条消息/文档，body 给只要取料的那几处
			const debt = debtDigest(cwd);
			return { text: `${answer}\n\n${body}${debt}`, body: `${body}${debt}`, answer, ms };
		} catch (error) {
			warn(`记忆注入块生成失败（不影响交接）：${error?.message ?? error}`);
			return onlyAnswer();
		}
	};

	/** 轴、接力的现场核验（原文页压后切，不计这一关；核出来只在文档里当事实）。为什么程序自己核：交接文档躺在磁盘上而内容
	 *  是空的，比没有更坏——新壳会以为已经交代过（2026-11-05 木木问「你到底写没写」）。
	 *
	 *  判据本身不在这个文件里了（2026-11-06）：全搬到 ./triple-core.js，纯函数、能单跑，
	 *  配一份写死的考卷（`.dsh-switchman\qa\cases.json`）和一个跑分程序
	 *  （`.dsh-switchman\run\exam-triple.mjs`），以后改判据先跑 16/16 再谈别的。
	 *  搬走的理由是两处自签都出在这段闭包里：
	 *  - 原文：以前看的是 `记忆\<day>\<day>-时间主轴.md` 的 mtime，而那个索引文件程序自己
	 *    天天在写——闸绿了，正文一个字没有（2026-11-06 03:12 实测：00:35 之后三小时空着）。
	 *    现在只认「有没有与这一段起止对得上的夹子目录、里面够不够字」。
	 *  - 轴：以前只问 axis-at-compact.py「这一段的行在不在」，机械字段齐就算写过，程序自己
	 *    补的那行「模型没写完就交班了」照样过关。现在再审那一行的人话。
	 *  这里只做三件本进程的事：把该读的读出来、把判决翻成一句给人看的话、把磁盘事实挂上去。
	 *  fail-open：核不出来照实写「没核成」；判得出来时由 gateVerdict 决定放不放行（见「写没写」放行闸）。 */
	const localDate = (now = new Date()) =>
		`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
	const localHm = (ms) => {
		const d = new Date(ms);
		return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
	};
	/** 磁盘事实（多大、几点改的）——只用来写给人看，不进判决。 */
	const statOr = (path) => {
		try {
			const st = statSync(path);
			return { size: st.size, mtime: st.mtimeMs };
		} catch {
			return { size: 0, mtime: 0 };
		}
	};
	const fileFacts = (path) => {
		const st = statOr(path);
		return st.mtime === 0 ? "文件不存在" : `${st.size}B，最后改于 ${localHm(st.mtime)}`;
	};
	const readTextSafe = (path) => {
		try {
			return readFileSync(path, "utf8");
		} catch {
			return "";
		}
	};
	/** 交接链里的页核对者：这一段该有的页在不在、对过账没有——**宿主不再切页**（2026-11-20 段表接生产）。
	 *  切页触发只留探测器（tools\压迹.py）一路：它盯会话日志冒出 compaction/start，就把切页拉起来，
	 *  只递 起/止/会话号。宿主这边原来是第二套触发，跟探测器并行、口径没并，已经拆掉。
	 *  现在这里只核页：页在就跑一次 main 核页（给闸写页账——探测器切完页不写页账，闸却要），
	 *  页不在就记一行日志（沿用现有的 switchman-host.log，不新增体系）——判决仍归下面的 pagesVerdict。
	 *  失败/超时一律不阻塞交接：记一行，闸照实判「页还没切」。本来那一步上限 150 秒，现在核页 30 秒。
	 *  返回 "" 表示核过（或者页账已经写过）；否则返回一句人话（写进日志）。
	 */
	const checkPagesForSegment = (cwd, day, segStart, segEnd) => {
		const py = swPath(cwd, "voice", ".venv", "Scripts", "python.exe");
		// 2026-11-12 起走主程序：核页 <天> <段名>（段名按段界的 起-止 给，核页自己按分钟容差找页）
		const main = mainEntry(cwd);
		if (!existsSync(py)) return `核页解释器不在（${py}）`;
		if (!existsSync(main)) return "核页的门口（main.py）不在";
		const segName = `${segStart.replace(":", ".")}-${segEnd.replace(":", ".")}`;
		const run = (args, timeout) =>
			swCall(cwd, args, { python: py, timeout, maxBuffer: 16 * 1024 * 1024, 裸环境: true });
		const tailOf = (r) =>
			String(r?.stderr || r?.stdout || "")
				.trim()
				.split("\n")
				.slice(-2)
				.join(" / ")
				.slice(0, 300);
		const checkOut = run(["核页", day, segName], 30_000);
		if (checkOut?.error !== undefined && checkOut?.error !== null) {
			return `核页跑不起来：${checkOut.error?.message ?? checkOut.error}`;
		}
		if (checkOut?.status !== 0) return `核页没过（status=${checkOut?.status}）：${tailOf(checkOut)}`;
		return "";
	};
	const probeTriple = (cwd, axisResult, armedAtMs, sessionId, opts = {}) => {
		if (typeof cwd !== "string" || cwd === "") return null;
		const day = localDate();
		const armed = Number.isFinite(armedAtMs) ? armedAtMs : Date.now() - 60 * 60 * 1000;
		const short = typeof sessionId === "string" ? sessionId.replace(/^session-/u, "").slice(0, 8) : "";
		// 轴：只审「本趟这一段」那一行。段起点优先问轴脚本（`check` 的 `start=` 就是它告诉模型的那个
		// 起点，认段口径跟 sanitize/land 一致），问不到才用 armedAt 折算——armedAt 是段界的「止」，
		// 拿它当起点只是兜底，差几分钟就挡（宁可挡，不许拿上一段那行冒充：2026-11-06 复审实测过）。
		// 2026-11-13 第一批：这一段从哪儿起，读屋里写下的结论（到点那一下写的 state\轴-本段.json），
		// 不再按名字点 check。读不到就空着，往下走 armedAt 那条兜底（只够挡、不够切页，老规矩没变）。
		const 轴状 = (() => {
			try {
				const v = JSON.parse(readFileSync(swPath(cwd, "state", "轴-本段.json"), "utf8"));
				if (v === null || typeof v !== "object") return null;
				if (!axisStateSessionMatches(v.会话, sessionId)) return null;
				const 毫 = Number(v.起毫);
				if (!Number.isFinite(毫) || 毫 <= 0) return null;
				return v;
			} catch {
				return null;
			}
		})();
		const checkedStart = typeof 轴状?.起 === "string" ? 轴状.起 : "";
		// 2026-11-07 04:46：脚本给的起点可能带秒（`06:57:11`）。老写法只认 `HH:MM`，
		// 一带秒就整段作废、退回 armedAt——而 armedAt 是段界的**止**，拿止当起等于拿错半场，
		// 这一趟必然判「这一段没那行」。所以这里只把它截到分钟（判段与页名都是分钟口径），
		// 认不认得出这一段由 pickSegmentLine 按分钟比，别在门口先把正确答案扔掉。
		const checkedMinute = /^\d{1,2}:\d{2}(?::\d{2})?$/u.test(checkedStart) ? checkedStart.slice(0, 5) : "";
		// startAnchored = 起点是脚本说的（不是拿 armedAt 兜的）。armedAt 兜出来的起点只够「挡」，
		// 不够「切页」：拿它当起点、又拿它当止，切出来的页名是 `04.18-04.18`——
		// 一个从定义上就切不出来、也永远不许存在的零长页（04:18 那趟日志里「页目录不存在 04.18-04.18」就是它）。
		const startAnchored = checkedMinute !== "";
		const segStartHm = startAnchored ? checkedMinute : localHm(armed);
		// 2026-12-06：正本按「这一段从哪天起」找，不按「今天」找。跨零点那一段（起 15:35、止次日 04:08）
		// 的行天生落在起日那份正本里；用 localDate() 会去找一个这一段永远不会在的文件——今晚实测日志
		// 「轴文件现在 文件不存在」就是这么来的。判法跟段表的天一致：段起日。
		const segStartMinA = startAnchored ? hmToMinutes(segStartHm) : null;
		const armedMinA = new Date(armed).getHours() * 60 + new Date(armed).getMinutes();
		// 2026-12-07 复审 326：归属天不再用「起分 > 刀分就当昨天」这种推法（那是拿两个分钟数猜，
		// 同钟点的隔天、跨两天的长段都会猜错，23:58→00:33 那趟就是这么读错文件的）。
		// `state\轴-本段.json` 里有 `起毫`（段起绝对毫秒，程序写的），拿它 + 段界 armedAt 按
		// 段表._归天 那套「哪边占的分钟多归哪边」算归属天；正本按归属天找，页按段起日归档。
		const 段起毫 = Number(轴状?.起毫);
		const segStartMs = Number.isFinite(段起毫) && 段起毫 > 0 ? 段起毫 : null;
		const 段起日 = segStartMs === null ? "" : axisRelayLocalDate(segStartMs);
		const axisDay = (segStartMs === null ? "" : 归天(segStartMs, armed))
			|| (segStartMinA !== null && segStartMinA > armedMinA ? (shiftDay(day, -1) ?? day) : day);
		// 轴只认 land 过的那份：草稿不是轴，是轴坏了时的参考料（木木 2026-11-06 定）——
		// 草稿是模型写轴时用来减轻负担的中间物，没 land 就等于没写；把它拼进判据，这一趟就会判绿。
		// 草稿变量留着（要单独报草稿状态时还用得上），但绝不再拼进判据字符串。
		const axisLanded = swPath(cwd, "axis", "正本", "轴", `${axisDay}.md`);
		const axisDraft = swPath(cwd, "axis-work", "segments", `${axisDay}.md`);
		// 第 5 个参数是「本趟日期」：轴的正本按天分文件，主轴 `记忆\轴.md` 却可能混着好几天的行。
		// 行上写了日期时，日期不符直接不算本段（隔天同钟点的旧行按钟点比差 0 分钟，必然认错）；
		// 行上没日期（历史行都是那个形状）就退回只按起点差的老口径，不因为没日期就判不出来。
		const judgedAxis = axisVerdictForSegment(
			readTextSafe(axisLanded),
			segStartHm,
			short,
			localHm(armed),
			// 2026-12-07 复审 C：第 5 个参数是「这一行该写哪天」的日期前缀，跨天行的前缀是**起日**，
			// 不是归属天。文件按归属天找（上一行 axisLanded），行内日期按起日核——两件事别混。
			段起日 || axisDay,
		);
		const segment = judgedAxis.segment ?? null;
		// 2026-12-08 第二刀（E1）：统一归一化叫醒结果（兼容旧字符串与新 { status: "error", stage, reason }）。
		const wake =
			typeof axisResult === "string" && axisResult !== ""
				? { outcome: axisResult, stage: null, reason: null }
				: axisResult !== null && typeof axisResult === "object" && typeof axisResult.status === "string" && axisResult.status !== ""
					? {
							outcome: axisResult.status,
							stage: typeof axisResult.stage === "string" ? axisResult.stage : null,
							reason: typeof axisResult.reason === "string" ? axisResult.reason.slice(0, 240) : null,
						}
					: axisResult !== null && typeof axisResult === "object" && typeof axisResult.skipped === "string" && axisResult.skipped !== ""
						? { outcome: "skipped", stage: null, reason: axisResult.skipped.slice(0, 240) }
						: null;
		const wakeNote =
			wake === null
				? ""
				: wake.outcome === "error"
					? `；这一趟叫醒结果：error(${wake.stage ?? "?"})：${wake.reason ?? "原因不明"}`
					: `；这一趟叫醒结果：${wake.outcome}`;
		const axis = {
			label: "轴",
			path: axisLanded,
			ok: judgedAxis.ok,
			...statOr(axisLanded),
			note: `${judgedAxis.why}（本趟段起点 ${segStartHm}${
				startAnchored ? "" : "——轴脚本没给起点，这个是拿段界时刻兜的（止不是起），这一格必然判缺"
			}${
				segment === null ? "" : `，轴那行是 ${segment.startHm}-${segment.endHm}`
			}）；轴文件现在 ${fileFacts(axisLanded)}${wakeNote}`,
		};
		// 原文页的夹子按**段起点那天**归档（不是按今天），跨零点的段再去查第二天那一端——
		// 只查 `记忆\<localDate()>\` 那一套会把 23:50-00:31 恒判没写（2026-11-06 复审的洞三）。
		const segStart = segment === null || segment.startHm === "" ? segStartHm : segment.startHm;
		const segEnd = segment === null || segment.endHm === "" ? localHm(Date.now()) : segment.endHm;
		const startMin = hmToMinutes(segStart);
		const endMin = hmToMinutes(segEnd);
		const armedMin = new Date(armed).getHours() * 60 + new Date(armed).getMinutes();
		// 2026-12-07 复审 326：页按**段起日**归档，这个日子程序已经写好了（`起毫`），
		// 不再拿「末 < 起 且 起分 > 刀分」去猜——13 秒的跨午夜差就猜反过（13:30:47 起、
		// 13:31:00 首拍那趟，起分并不比刀分大，于是被当成今天）。
		const startDay = 段起日
			|| (startMin !== null && endMin !== null && endMin < startMin && startMin > armedMin
				? (shiftDay(day, -1) ?? day)
				: day);
		const dayDir = join(cwd, "记忆", startDay);
		// 原文页：探测器口径（2026-11-21 起压后切、不计这一关），宿主只核页——页在不在、页账写过没有。
		// 只在交接两条路开（{ cutPages: true }）；「等这一壳写完」那种纯核验不核页。
		// 2026-11-20 段表接生产：这里以前是第二套切页触发（spawn 切页+核页），跟探测器并行、口径没并，
		// 已经拆掉——不再 spawn 切页。核页按「页账里有没有这一段」做闩：写过就跳过，没写过就核一次；
		// 失败不落闩，下一趟（45 秒重试）还会再核，等探测器把页切出来（内存闩会把页账永远卡在旧账上）。
		// 起点不是脚本给的（startAnchored=false）就不核：段名会成 `04.18-04.18` 那种零长名，核了也白核。
		if (opts.cutPages === true && !startAnchored) {
			warn("原文页：段起点判不出来（轴脚本没给起点），拿段界时刻核不出页（04.18-04.18 那种）——闸会照实判缺页");
		}
		if (opts.cutPages === true && startAnchored) {
			// 2026-12-06 16:21（任务账 234，龙娘 12-06 点名）：核页的幂等键原来只有「天｜起-止」，
			// 同一天同一段窗的两个壳会互相把对方那次核对消掉；把壳加进键里，各核各的。
			const pageKey = `${sessionId}|${startDay}|${segStart}-${segEnd}`;
			const checked = journalHas(cwd, "page", pageKey);
			const checkWhy = checked ? "" : checkPagesForSegment(cwd, startDay, segStart, segEnd);
			if (checkWhy === "") {
				if (!checked) journalAppend(cwd, { item: "page", key: pageKey, sessionId });
				warn(`原文页：${startDay} ${segStart}-${segEnd} 已核并写完账（切页归探测器）`);
			} else {
				warn(`原文页：这一段没核成（${checkWhy}）——闸会照实判缺页（切页归探测器）`);
			}
		}
		// 原文不再单独核（2026-11-06 木木定：闸只核原文页 / 轴 / 接力；2026-11-21 再把原文页从闸里
		// 拿出来压后切，闸只认轴、接力两样）。原文只要证明
		// 「已经切过了」，而原文页就是原文切出来的逐字问答：页在、页账有一段新鲜的 ok=true、
		// 对话页 size/mtime 与账一致，就已经证明原文到过并被切过，再单独查一遍是重复劳动。
		// 原文页（探测器口径，2026-11-21 起压后切、不计这一关）：这一段切出来没有、对过账没有。判据全在 ./triple-core.js
		// 的 pagesVerdict：先看页目录三份齐不齐（缺页 = 这一段还没切），再核页账里这一段最近一次对账
		// 是不是 ok=true。核页那边跑完写账（原 check-pages.py，现 main.py 核页），闸这里只读账——同步判决里跑不起 python。
		const judgedPages = pagesVerdict(dayDir, segStart, segEnd, pagesLedgerPath(cwd));
		const pages = {
			label: "原文页",
			path: dayDir,
			ok: judgedPages.ok,
			size: 0,
			mtime: 0,
			note: `${judgedPages.why}${judgedPages.note === "" ? "" : `；${judgedPages.note}`}`,
		};
		// 接力：只认模型写的那一块，程序自己写的段界块不算。
		const relayFile = join(cwd, "记忆", "接力.md");
		const relayStat = statOr(relayFile);
		// 2026-12-08 T2：把段起点一起递进去——接力块「是不是这一段的」该按段起点判，不按离 armed 多近。
		const judgedRelay = relayVerdict(readTextSafe(relayFile), relayStat.mtime, armed, segStartMs);
		const relay = {
			label: "接力",
			path: relayFile,
			ok: judgedRelay.ok,
			size: relayStat.size,
			mtime: relayStat.mtime,
			note: `${judgedRelay.why}；文件 ${fileFacts(relayFile)}`,
		};
		const items = [pages, axis, relay];
		// 2026-12-09：页匹配纸条只给接力块用（黄/红档才有，绿/没匹配到是空串）。
		const 纸条 = 页匹配纸条(cwd, short, 段起毫);
		return {
			day,
			segmentStart: segStart,
			segmentEnd: segEnd,
			items,
			missing: items.filter((x) => !x.ok),
			allWritten: items.every((x) => x.ok),
			页匹配纸条: 纸条,
			wake,
		};
	};
	/** 「写没写」放行闸（2026-11-06 木木定：密了不压不换）。
	 *  以前两样没写只记欠账、文档头标一句，压缩和换壳照样往下走——那等于没有闸。
	 *  现在缺一样就挡一次（不压不换），把缺的指名报出来；同一段挡满三次才硬放行，
	 *  并把账写进日志与返回文案。为什么不死挡：挡死会让上下文溢出，DSH 自己的溢出压缩
	 *  会在没有交接文档的情况下发生，那比「缺一样但按住它」更坏。
	 *  2026-11-06 去掉的那条小门：以前接力只要程序在段界插过块（relayNoted / relayPath 非 null）
	 *  就整样放行，而那块钱是程序自己写的——等于自己给自己签字。现在只认模型写的那块
	 *  （判据在 ./triple-core.js 的 relayVerdict），程序块一个字都不算。
	 *  2026-11-06「闸四洞」再改两处：键加上**本趟段界**（`gate:<kind>:<sessionId>:<HHMM>`，按段算），
	 *  硬放行之后这一段标成已放行、同一段不再拦第二次，下一段是新键从头计——以前键里没有段界，
	 *  `priorBlocks=2` 之后同一个壳每趟第一眼就硬放行、此后永久免检。判决与文案都在
	 *  ./triple-core.js 的 gateVerdict 里（那边纯函数、考卷直接调），这里只递 `state.gateBlocks`。 */
	const gateVerdict = (sessionId, kind, triple, relayNoted, armedAt, warn) =>
		gateVerdictCore({
			store: state.gateBlocks,
			sessionId,
			kind,
			triple,
			relayNoted,
			armedAtMs: armedAt,
			warn,
		});

	/** 判据自己崩了时的兜底：挡一次、第二次硬放行（账在同一个 gateBlocks 表里）。
	 *  2026-11-06 之前调用处的写法是「初始 pass:true + 裸 catch」，等于判据一抛异常就全免检。 */
	const degradedGate = (sessionId, kind, triple, armedAt, warn, error) =>
		degradedGateVerdictCore({
			store: state.gateBlocks,
			sessionId,
			kind,
			triple,
			armedAtMs: armedAt,
			warn,
			error,
		});
	const tripleSummary = (triple) => {
		if (triple === null || triple === undefined) return "**没核**（这一趟没拿到工作区路径），下一个壳自己核";
		// 2026-11-21：放行闸只认轴、接力两样——原文页压后切，仍列出它「写没写」，但不进「缺」。
		const text = triple.items.map((x) => `${x.label}${x.ok ? "已写" : "**没写**"}`).join(" / ");
		const missing = (Array.isArray(triple.missing) ? triple.missing : triple.items.filter((x) => x.ok !== true)).filter(
			(x) => x.label !== "原文页",
		);
		return missing.length === 0
			? `程序核过：${text}（原文页压后切，不计这一关）`
			: `程序核过：${text} —— 缺的是 ${missing.map((x) => x.label).join("、")}，下面几行写了在哪儿欠着`;
	};

	const tripleLine = (triple, label) => {
		if (triple === null || triple === undefined) return "没核（这一趟没拿到工作区路径）";
		const item = triple.items.find((x) => x.label === label);
		if (item === undefined) return "没核";
		return item.ok ? `已写 —— ${item.note}` : `**没写** —— ${item.note}`;
	};

	/** 段界时在 `记忆\接力.md` 顶部插一段，**程序写、不叫醒模型**。
	 *  这一块一次干三件事：标段界（压缩也是段界，以前压缩这条路压根不动接力）、
	 *  报轴、接力两样的现场状态、以及接力本身没写时的**带标记欠账占位**——
	 *  空模板最坏，它看起来像交代过了（2026-11-05 木木：缺了要落带标记的空位，不要什么都不说）。
	 *  标题特意不叫「压缩交接」：那是模型自己写的那块的标题，两块混在一起就分不清谁写的了。
	 *  只插不覆盖正文；同一趟交接重试多次也只留一块（runKey latch）。 */
	const relayNoteBlock = (sessionId, docFile, used, triple, kind, facts) => {
		const short = sessionId.replace(/^session-/u, "").slice(0, 8) || sessionId;
		const now = new Date();
		const day = localDate(now);
		const hhmm = localHm(now.getTime());
		const relayItem = triple === null || triple === undefined ? null : triple.items.find((x) => x.label === "接力");
		const modelWrote = relayItem !== null && relayItem.ok === true;
		const lines = [
			`## 段界（程序标）· ${kind} — ${day} ${hhmm}（session ${short}）`,
			``,
			`- 交接文档：${docFile ?? "（这一趟没写成）"}`,
			`- 轴、接力两样（原文页压后切，不计这一关）：${tripleSummary(triple)}`,
			`- 这一轮 ~${used ?? "?"} tokens 到这里。`,
		];
		// 2026-12-09：页匹配只到黄/红档时，紧跟「轴、接力两样」那行加一句「能修」的小纸条；
		// 绿档、没匹配到、账读不到都是空串，这一行整个不出现（不留空行、不写「无」）。
		const 纸条 = typeof triple?.页匹配纸条 === "string" ? triple.页匹配纸条 : "";
		if (纸条 !== "") lines.splice(4, 0, 纸条);
		if (modelWrote) {
			lines.push(`- 模型自己写的那块在下面（标题带「${kind} —」的那个）；它写全没写全，读的时候自己掂量。`);
		} else {
			// 没有模型写的正文，就程序替它把事实摆出来——三行模板照着填，填不了的写「判断不了」。
			// 空着比填错更难查：下一个我会以为这一段没人管（2026-11-05 木木：空的这种接力要避免）。
			lines.push(
				``,
				`- ⚠️ 这一段的接力模型没写，下面三行是**程序从 \`记忆\\现场.md\` 和注入块里抄的**（不是判断，是搬运）：`,
				`  - 上一轮干了什么：${facts?.did === "" || facts?.did === undefined ? "（程序没取到）" : facts.did}`,
				`  - 哪儿没做完、卡在哪：程序不知道，判断不了 —— 去交接文档「Task state」和 \`记忆\\现场.md\` 尾部看，别把这三行当结论。`,
				`  - 接手怎么做：${facts?.stopped === "" || facts?.stopped === undefined ? "（注入块里没有要办的事，去翻轴那一行）" : facts.stopped}`,
				``,
				`- 要接这一段：先看 \`记忆\\轴\\${day}.md\` 里对应那一行（起止时间就是这个标题的时间），再按档位翻原文。`,
				`- 事后补：照三行模板另起一块写在它上面，别改这一块。`,
			);
		}
		lines.push(``, `---`, ``);
		return lines.join("\n");
	};
	/** 写侧账本：`.dsh-switchman/state/journal.jsonl`，只追加、不改旧行（2026-11-06 21:46）。
	 *  为什么非得有它：`relayNoted` / `pagesCut` / `axisWake` 这三个「这一段已经写过了」的闩
	 *  全在进程内存里，一重启就归零。于是同一个段会被再写一遍——接力顶部多出第二块同标题的交接，
	 *  原文页再切一次再记一次账。「写过了」这件事必须落盘，否则幂等只在一次进程生命周期里成立，
	 *  而木木要的是「重启之后也不重写」。
	 *  为什么是追加：写侧保证只能长在原子追加上（整篇读-改-写才有机会毁掉已有内容）。
	 *  为什么容得下半行：断电那一下尾行可能只写了半截，读的时候跳过坏行就行，不许因此整份作废。
	 *  2026-11-06 21:52：另外两个闩也落了盘——`page`（item: "page"，键 `${startDay}|${segStart}-${segEnd}`）
	 *  和 `axisWake`（item: "axis"，键 `日期|会话号|段起点`）。2026-11-20 段表接生产后，切页归探测器、
	 *  宿主只核页，所以 `page` 的意思是「这一段核过、页账写过」——真核成功才记，失败留着下次重试
	 *  （内存里那个 pagesCut 闩拆了：核页失败还堵着，会把页账永远卡在旧账上）。
	 *  叫醒只在叫醒真发出去之后记；两条都只追加、不改旧行，跟接力同一种形状。
	 *  ⚠️ 三个闩的键都靠「段」来认，所以键里必须有日期 + 段起点；哪一处拿不到段起点，就宁可只留内存闩，
	 *  也不能拿一个不含段起点的键落盘（那会把不同段认成同一段，后面的段被永久跳过）。 */
	const journalPath = (cwd) => swPath(cwd, "state", "journal.jsonl");
	const journalAppend = (cwd, row) => {
		try {
			const path = journalPath(cwd);
			mkdirSync(dirname(path), { recursive: true });
			appendFileSync(path, `${JSON.stringify({ at: new Date().toISOString(), ...row })}\n`, "utf8");
			return true;
		} catch (error) {
			try {
				warn(`写侧账本没记成（这一次照写，但重启之后可能又写一遍）：${error?.message ?? error}`);
			} catch {
				// warn 自己抛也不能让写入流程崩（21:44 复审：这一处原来没包，压缩路会变成未处理 rejection）
			}
			return false;
		}
	};
	const journalHas = (cwd, item, key) => {
		try {
			const text = readTextIfAny(journalPath(cwd));
			if (text === "") return false;
			for (const line of text.split("\n")) {
				if (line === "") continue;
				let row;
				try {
					row = JSON.parse(line);
				} catch {
					continue; // 半截行（断电/强杀留下的），跳过
				}
				if (row !== null && row !== undefined && row.item === item && row.key === key) return true;
			}
			return false;
		} catch {
			return false;
		}
	};
	// ---- 手动挡（提前压缩）的本地凭据与尝试账（2026-12-04 加）----
	// 木木 2026-12-04 05:30 定的机制：他说「提前压缩」= 回弹开关拨到手动挡，这一段由当前会话
	// 把轴／接力／任务清单／针单交齐、报「都做完了」，他再说「开始压缩」才压。
	// 手动挡与默认水位那条路唯一的区别：四样读回不过时**不调 sessionCompact、不落 passthrough 债**，
	// 退回等他补；默认路照旧「缺样照压＋记账」——那条路停不起，停就是溢出。
	// 凭据由二夏这边的 `run\交接请求.py 写` 落盘，插件只读；写不出就退回默认路，不因此挡压缩。
	const 请求路径 = (cwd) => swPath(cwd, "state", "交接请求.json");
	const 尝试路径 = (cwd) => swPath(cwd, "state", "压缩尝试.jsonl");
	const 读交接请求 = (cwd) => {
		try {
			const text = readTextIfAny(请求路径(cwd));
			if (text === "") return null;
			const o = JSON.parse(text);
			if (o === null || typeof o !== "object") return null;
			if (o.状态 !== "待压缩" && o.状态 !== "压缩中") return null;
			const at = Number(o.写于 ?? 0);
			if (!Number.isFinite(at) || at <= 0) return null;
			// 超过两小时的请求算过期：上下文早换了，拿旧请求指导这一刀是害人。
			if (Date.now() - at > 2 * 60 * 60 * 1000) return null;
			return o;
		} catch {
			return null;
		}
	};
	// 改凭据：**只走 Python 那一个比较发布入口**（2026-12-05 第 18 轮）。
	// 宿主不再 readFileSync→writeFileSync：两个写者（二夏补项 / 宿主回写状态）会互相盖掉，
	// 而旧回调更会把新请求的字段冲掉。发布在锁内重读、比 requestId+期望版本、合并字段、版本+1，
	// 拿不到成功凭据就不许往下走（该压的不压、该结的不结）。
	const 交接备件 = (cwd) => {
		try {
			const 目录 = swPath(cwd, "run");
			const 命中 = readdirSync(目录).find((f) => /^交接请求\.py$/u.test(f));
			return 命中 === undefined ? null : join(目录, 命中);
		} catch {
			return null;
		}
	};
	/** 一次 JSON 出口的通用解析：取最后一行非空输出，解不开就当不可读。 */
	const 读一行JSON = (run) => {
		const 行 = String(run?.stdout ?? "").split("\n").map((x) => x.trim()).filter((x) => x !== "");
		if (行.length === 0) return null;
		try {
			const o = JSON.parse(行[行.length - 1]);
			return o !== null && typeof o === "object" ? o : null;
		} catch {
			return null;
		}
	};
	const 备件起不来 = (run, 类 = "写失败") => {
		const 尾 = String(run?.stderr ?? "").trim().split("\n").filter((x) => x !== "").pop() ?? "";
		return { ok: false, 类, 错: `退 ${run?.status ?? "?"}，输出不可读${尾 === "" ? "" : `：${尾.slice(0, 200)}`}` };
	};
	/** 返回 {ok:true, 版本} 或 {ok:false, 类:"版本冲突|锁忙|写失败|没有入口|输出不可读", 错}。 */
	const 发布交接请求 = (cwd, 变化, 只认, 期望版本) => {
		const 脚本 = 交接备件(cwd);
		if (脚本 === null) return { ok: false, 类: "没有入口", 错: "run\\交接请求.py 不在" };
		if (typeof 只认 !== "string" || 只认 === "") return { ok: false, 类: "没有入口", 错: "没有 requestId" };
		if (!Number.isInteger(期望版本) || 期望版本 < 0) return { ok: false, 类: "没有入口", 错: `期望版本不是整数：${期望版本}` };
		let run;
		try {
			run = swCall(
				cwd,
				["发布", "--requestId", 只认, "--版本", String(期望版本), "--字段", JSON.stringify(变化 ?? {})],
				{ script: 脚本, timeout: 20_000 },
			);
		} catch (error) {
			return { ok: false, 类: "写失败", 错: `起不来：${error?.message ?? error}` };
		}
		const o = 读一行JSON(run);
		if (o === null) return 备件起不来(run);
		if (o.ok === true) {
			const 版本 = Number(o.版本);
			if (Number.isInteger(版本)) return { ok: true, 版本 };
			return { ok: false, 类: "输出不可读", 错: `没有版本号：${JSON.stringify(o)}` };
		}
		return { ok: false, 类: String(o.类 ?? "写失败"), 错: String(o.错 ?? "") };
	};
	/** 不带状态/时效过滤的原始读（只读，不写）：重启后要认得出的「压缩中/待核」正是被过滤掉的那几态。 */
	const 读交接请求原始 = (cwd) => {
		try {
			const text = readTextIfAny(请求路径(cwd));
			if (text === "") return null;
			const o = JSON.parse(text);
			return o !== null && typeof o === "object" ? o : null;
		} catch {
			return null;
		}
	};
	/** 问一次本段事实口：目标段被刀切过没有。只读。
	 *  凭的是日志结构事实（请求里那根目标起之后有没有止），不是账本——账本只能说明「调过」。 */
	const 核请求刀 = (cwd, 请求) => {
		const 脚本 = 交接备件(cwd);
		if (脚本 === null) return { ok: false, 结论: "拿不准", 错: "run\\交接请求.py 不在" };
		let run;
		try {
			run = swCall(cwd, ["核", "--requestId", String(请求?.requestId ?? ""), "--cwd", String(cwd)], {
				script: 脚本,
				timeout: 60_000,
			});
		} catch (error) {
			return { ok: false, 结论: "拿不准", 错: `起不来：${error?.message ?? error}` };
		}
		const o = 读一行JSON(run);
		if (o === null) return { ...备件起不来(run), 结论: "拿不准" };
		if (o.ok === true && ["已提交", "未确认", "已被切", "仍开", "在途"].includes(o.结论)) {
			return {
				ok: true,
				结论: o.结论,
				止: o.止,
				窗起: o.窗起,
				目标起: o.目标起,
				在途: Array.isArray(o.在途) ? o.在途 : [],
				对账: o.对账 ?? null,
			};
		}
		return { ok: false, 结论: "拿不准", 错: String(o.错 ?? `结论是 ${o.结论}`) };
	};
	/** 重启/结果不明之后把遗留请求收掉：返回 null（没有遗留）或 {改, 态, 结论, 说}。
	 *  · 已被切 → 已结（刀落了，不管账本怎么说）；
	 *  · 仍开   → 待压缩（日志证明这一刀没落，可以重投；账本说「已调用成功」的不在这条，
	 *             那是账与日志打架，留待核，不自己拍）；
	 *  · 问不到 → 什么都不改，等下一趟再问。 */
	const 结遗留请求 = (cwd, sessionId) => {
		const 原 = 读交接请求原始(cwd);
		if (原 === null) return null;
		if (String(原.会话 ?? "") !== String(sessionId)) return null;
		const 态 = String(原.状态 ?? "");
		if (态 !== "压缩中" && 态 !== "待核" && 态 !== "已调用成功") return null;
		const 版本 = Number(原.版本 ?? 0);
		if (!Number.isInteger(版本)) return { 改: false, 态, 结论: "拿不准", 说: "版本不是整数" };
		const 查 = 核请求刀(cwd, 原);
		if (查.ok !== true) return { 改: false, 态, 结论: "拿不准", 说: 查.错 ?? "核不出" };
		// 第 18 轮复审反例2：原调用没回来时，段窗还是开的；只看窗会把「在途」当成「没发起」，
		// 第二个实例就会再压一刀。在途一律不动、不重压，等它自己回来或等人看。
		if (查.结论 === "在途") {
			return { 改: false, 态, 结论: "在途", 说: `调用还在途（${(查.在途 ?? []).join("、")}），不重压` };
		}
		// 对账已证实：绑定确定 + 提交证据 + 调用成功 + 持久可见。四样齐了才叫结案。
		if (查.结论 === "已提交") {
			if (态 === "已结") return { 改: false, 态, 结论: "已提交", 说: "" };
			const 发 = 发布交接请求(
				cwd,
				{
					状态: "已结",
					结果: `对账已证实成功（刀 ${查.对账?.刀?.compactionId ?? "?"}）`,
					结于: Date.now(),
					结论: "已提交",
				},
				原.requestId,
				版本,
			);
			if (发.ok === true) {
				// 对账已证实：把这一段的引用补上（回执只留刀号，seq 走对账那条 start）。
				记轴摘要引用(cwd, sessionId, 原, null, {
					compactionId: 查.对账?.刀?.compactionId ?? null,
					summarySeq: null,
				});
			}
			return { 改: 发.ok === true, 态: 发.ok === true ? "已结" : 态, 结论: "已提交", 说: 发.ok === true ? "" : (发.错 ?? "") };
		}
		// 有调用结果、但对账没证实（提交后日志读不到、绑定不足、connection lost 这类）：
		// 一律待核，永不按段窗自动退待压缩。
		if (查.结论 === "未确认") {
			if (态 === "待核" && String(原.结果 ?? "").includes("对账未确认")) {
				return { 改: false, 态, 结论: "未确认", 说: "" };
			}
			const 发 = 发布交接请求(
				cwd,
				{
					状态: "待核",
					结果: "对账未确认：调用有结果，但提交证据/持久化证不了，按不重压处理",
					对账: 查.对账 ?? null,
				},
				原.requestId,
				版本,
			);
			return { 改: 发.ok === true, 态: "待核", 结论: "未确认", 说: 发.ok === true ? "" : (发.错 ?? "") };
		}
		if (查.结论 === "已被切") {
			// 段窗证明的是「目标已跨界」，不是「本次这一刀成功」：compaction/start 也可能随后失败，
			// 也可能根本是外部刀。所以只记「已跨界、本请求未确认/已被取代」，不记成功，也不再重压。
			if (态 === "待核" && String(原.结果 ?? "").includes("已跨界")) {
				return { 改: false, 态, 结论: "已被切", 说: "" };
			}
			const 发 = 发布交接请求(
				cwd,
				{ 状态: "待核", 结果: "目标已跨界（本请求未确认/已被取代），不重压，等核", 跨界: true },
				原.requestId,
				版本,
			);
			return { 改: 发.ok === true, 态: "待核", 结论: "已被切", 说: 发.ok === true ? "" : (发.错 ?? "") };
		}
		if (态 === "已调用成功") {
			const 发 = 发布交接请求(
				cwd,
				{ 状态: "待核", 结果: "调用报成功但目标段仍开：账与日志打架，按不明处理，不重压" },
				原.requestId,
				版本,
			);
			return { 改: 发.ok === true, 态: "待核", 结论: "矛盾", 说: 发.ok === true ? "" : (发.错 ?? "") };
		}
		const 发 = 发布交接请求(
			cwd,
			{ 状态: "待压缩", 结果: `重启核对：目标段仍开（原状态 ${态}），这一刀没落，可重投`, 退回因: "重启核对" },
			原.requestId,
			版本,
		);
		return { 改: 发.ok === true, 态: 发.ok === true ? "待压缩" : 态, 结论: "仍开", 说: 发.ok === true ? "" : (发.错 ?? "") };
	};

	// ---- 压后引用：这一刀压的是哪一段、材料在哪、摘要坐标是什么（第 21 轮）----
	const 轴引用路径 = (cwd) => swPath(cwd, "state", "轴摘要引用.json");
	/** 引用账的壳键：统一成 8 位（压迹 与 门二 都按前 8 位认）。全串 `session-<uuid>`
	 *  直接当键，压迹写的 8 位行就永远读不到、同段也会写成两行。 */
	const 轴引用键 = (壳) => {
		const 串 = typeof 壳 === "string" ? 壳.trim() : "";
		const 短 = 串.replace(/^session-/u, "").replace(/-/gu, "").slice(0, 8).toLowerCase();
		return 短 === "" ? 串 : 短;
	};
	const 读轴引用 = (cwd, 壳) => {
		try {
			const o = JSON.parse(readTextIfAny(轴引用路径(cwd)) || "{}");
			const 一 = o?.[轴引用键(壳)] ?? o?.[壳];
			return 一 !== null && typeof 一 === "object" ? 一 : null;
		} catch {
			return null;
		}
	};
	const 记轴摘要引用 = (cwd, 壳, 请求, 命令, 回执) => {
		try {
			const 天 = typeof 请求?.目标段?.天 === "string" ? 请求.目标段.天 : "";
			const 段起毫秒 = Number(请求?.目标起点毫秒 ?? 0) || null;
			// 段起以绝对毫秒为准（手动挡的请求只到分钟）：同段两家写出来必须同键，幂等才算数。
			const 段起 = 段起毫秒 !== null ? 时刻时分秒(段起毫秒)
				: typeof 请求?.目标段?.段 === "string" ? 请求.目标段.段 : "";
			if (天 === "" || 段起 === "") return null;
			const 壳键 = 轴引用键(壳);
			let 书 = {};
			try {
				书 = JSON.parse(readTextIfAny(轴引用路径(cwd)) || "{}");
			} catch {
				书 = {};
			}
			if (书 === null || typeof 书 !== "object") 书 = {};
			const 写于 = Date.now();
			// 2026-12-08 第三刀（第 8 点）：跨天段把「起日（天）」与「归属天（正本文件名）」分开记录，
			// 与 probeTriple L2043 同口径：文件按归属天找，行内日期按起日核。
			const 归属天 = 段起毫秒 !== null && 段起毫秒 > 0 ? (归天(段起毫秒, 写于) || 天) : 天;
			const 段键 = `${壳键}|${天}|${段起}`;
			// 幂等再收一层：重启对账（结遗留请求）会拿没有 summarySeq 的回执再写一次同一段，
			// 不能让它把已经落下的序号/命令盖成空——同一个段键只留一条，但那条要带最全的坐标。
			const 旧史 = Array.isArray(书.历史) ? 书.历史 : [];
			const 旧同段 = [书[壳键], ...旧史].find(
				(x) => x !== null && typeof x === "object" && `${x.壳}|${x.天}|${x.段起}` === 段键,
			);
			const 新序 = 回执?.summarySeq ?? 回执?.sourceEventSeq ?? null;
			书[壳键] = {
				壳: 壳键,
				天,
				归属天,
				段起,
				段起毫秒,
				requestId: 请求?.requestId ?? 旧同段?.requestId ?? null,
				命令: 命令 ?? 旧同段?.命令 ?? null,
				摘要: {
					compactionId: 回执?.compactionId ?? 旧同段?.摘要?.compactionId ?? null,
					summarySeq: 新序 ?? 旧同段?.摘要?.summarySeq ?? null,
				},
				写于,
			};
			// 每个已压段都要留痕（龙娘第 21 轮：「触发应每个已压段可追踪」）：
			// 壳上那一份是最新，下面这排是历史；同壳同段只留一条，最多 24 条。
			书.历史 = [
				书[壳键],
				...旧史.filter(
					(x) => x !== null && typeof x === "object" && `${x.壳}|${x.天}|${x.段起}` !== 段键,
				),
			].slice(0, 24);
			const 键们 = Object.keys(书).filter((k) => k !== "历史");
			if (键们.length > 8) {
				键们.sort((a, b) => (书[a]?.写于 ?? 0) - (书[b]?.写于 ?? 0));
				for (const k of 键们.slice(0, 键们.length - 8)) delete 书[k];
			}
			const p = 轴引用路径(cwd);
			mkdirSync(dirname(p), { recursive: true });
			// 2026-12-08 第三刀（第 9 点）+ 第五刀小尾巴：走 .tmp + rename 原子写；rename 失败时清理 .tmp 不留残留。
			const tmp = `${p}.${process.pid}.${randomUUID().slice(0, 8)}.tmp`;
			try {
				writeFileSync(tmp, `${JSON.stringify(书, null, 2)}\n`, "utf8");
				renameSync(tmp, p);
			} catch (writeErr) {
				try {
					unlinkSync(tmp);
				} catch {
					/* best-effort cleanup */
				}
				throw writeErr;
			}
			return 书[壳键];
		} catch (error) {
			warn(`轴摘要引用没写下来：${error?.message ?? error}`);
			return null;
		}
	};
	/** 只读查正本轴：存在 / 缺失 / 不唯一 / 读坏。草稿（axis-work）一个字都不看。 */
	const 查正本轴 = (cwd, 段起, 天, 壳, 归属天 = "") => {
		if (
			typeof cwd !== "string" ||
			cwd === "" ||
			typeof 段起 !== "string" ||
			段起 === "" ||
			typeof 天 !== "string" ||
			天 === ""
		) {
			return { 类: "判不了" };
		}
		const 文件天 = typeof 归属天 === "string" && 归属天 !== "" ? 归属天 : 天;
		const 路 = swPath(cwd, "axis", "正本", "轴", `${文件天}.md`);
		let 文;
		try {
			文 = readTextIfAny(路);
		} catch (error) {
			return { 类: "读坏", 路, 因: error?.message ?? String(error) };
		}
		if (typeof 文 !== "string" || 文.trim() === "") return { 类: "缺失", 路, 因: "正本文件不在或空" };
		const 行们 = 数段行(文, 段起, 天);
		// 2026-12-10：`- [ ]` / `- [x] … 缺：判断不了` 是欠账占位行（land 之后自动结会把它划成 [x]），
		// 不是段行——色表早就按这条口径跳过它们。这里也得跳：不然 land 铺完真行以后，占位行跟真行
		// 同一起点，就报「同一段起点在正本里有 2 行」，把一条本来合法的行指成多余（今晚 03:13:07 就是）。
		const 真行们 = 行们.filter(
			(行) =>
				!(typeof 行 === "string" &&
					/^\s*-\s*\[[ xX]\]/u.test(行)),
		);
		if (真行们.length === 0) return { 类: "缺失", 路, 行数: 0, 占位: 行们.length };
		if (真行们.length > 1) return { 类: "不唯一", 路, 条数: 真行们.length };
		// 在，但可能是「写了一半」：三栏缺栏/短得离谱/没锚。这是形式判据，不是内容对错——
		// 程序只报「像没写全」，补不补、补什么由模型对着原文页判。
		const sid8 = String(壳 ?? "").replace(/^session-/u, "").slice(0, 8);
		let 形 = { ok: true, why: "" };
		try {
			形 = axisVerdictForSegment(文, 段起, sid8, null, 天);
		} catch (error) {
			形 = { ok: false, why: `形式判据跑不动（${error?.message ?? error}）` };
		}
		return { 类: "存在", 路, 行: 真行们[0], 形: 形.ok === true, 形因: 形.why };
	};
	// 压缩回执里可能带 summarySeq/sourceEventSeq，这是「这一刀真落了」最直接的证据
	// （2026-12-04 夏沫在 dsh-command-compact 里核到：成功 handler 回 sourceEventSeq=summarySeq；
	// result=null 时也会回 kind=success 但没有 sourceEventSeq，那代表「没有可压的」，不许拿别的 start 顶上）。
	const 取回执 = (值) => {
		if (值 === null || typeof 值 !== "object") return null;
		const 抄 = {};
		for (const 键 of ["kind", "sourceEventSeq", "summarySeq", "compactionId", "sourceCommandId", "text"]) {
			if (值[键] !== undefined) 抄[键] = 值[键];
		}
		return Object.keys(抄).length > 0 ? 抄 : null;
	};
	const 记尝试 = (cwd, row) => {		try {
			const p = 尝试路径(cwd);
			mkdirSync(dirname(p), { recursive: true });
			appendFileSync(p, `${JSON.stringify({ at: new Date().toISOString(), ...row })}\n`, "utf8");
			return true;
		} catch (error) {
			// 2026-12-10（龙娘 5c）：写失败以前是静默 false，调用点也不看——那就会「号称记了账，
			// 实际什么也没有」。现在至少喊一声，让「事后查不到」这件事本身留痕。
			try {
				warn(`尝试账没写进去（${error?.message ?? error}）：这一笔事后查不到，别把它当已记`);
			} catch {
				/* 连 warn 都抛，就没地方可记 */
			}
			return false;
		}
	};
	// 本地日期（别用 toISOString，那是 UTC，夜里会差一天）。
	const 本地天 = () => {
		const d = new Date();
		const p = (n) => String(n).padStart(2, "0");
		return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
	};
	// 手动挡要核的另外两样：任务清单是不是今天的、针单里有没有今天这一段。
	// gate 只管轴和接力（原文页压后切，不计这一关），所以这两样得单独查。
	const 手动补查 = (cwd, 目标天 = null) => {
		// 2026-12-11 01:36（龙娘 B 轮裁定）：针单的规范路径是 sandbox-v3\state\针单.jsonl
		// （路径册 路径.针单() 就指它）。这里原来拼 swPath(cwd,"state","针单.jsonl") 是**错位读者**——
		// 只修读者，不搬文件、不复制、不合并两份、也不新建第三条常量。
		// 判齐按**目标/归属天**（有那一天的针、且段不空），不是「今天随便有一行就算齐」。
		const 天 = /^\d{4}-\d{2}-\d{2}$/u.test(String(目标天 ?? "")) ? String(目标天) : 本地天();
		const 缺 = [];
		try {
			const 清单 = JSON.parse(readTextIfAny(swPath(cwd, "state", "任务清单.json")) || "{}");
			const 更 = String(清单?.更新于 ?? "");
			if (更.slice(0, 10) !== 天) 缺.push("任务清单");
		} catch {
			缺.push("任务清单（读不出）");
		}
		try {
			const 针文 = readTextIfAny(swPath(cwd, "sandbox-v3", "state", "针单.jsonl"));
			let 有天 = false;
			for (const 行 of 针文.split("\n")) {
				if (行.trim() === "") continue;
				try {
					const 条 = JSON.parse(行);
					if (String(条?.天 ?? "") === 天 && String(条?.段 ?? "").trim() !== "") {
						有天 = true;
						break;
					}
				} catch {
					/* 坏行不算证据，继续看下一行 */
				}
			}
			if (!有天) 缺.push("针单");
		} catch {
			缺.push("针单（读不出）");
		}
		return 缺;
	};
	/** 同一个键上记过哪几行——用来回答「这一段是第几次」（2026-11-06 22:48 木木：写进程序，别写进文档）。

	 *  为什么要它：被挡、被叫醒这些事以前只活在内存和日志里，换壳或重启之后，新的一趟看起来永远像第一次，
	 *  于是同一个动作再走一遍、同样的墙再撞一次。次数必须从纸面上算得出来。
	 *  读不出来就交回空数组：宁可少报一次，也不许因为读账失败把交接停住。 */
	const journalRows = (cwd, item, key) => {
		const out = [];
		try {
			const text = readTextIfAny(journalPath(cwd));
			if (text === "") return out;
			for (const line of text.split("\n")) {
				if (line === "") continue;
				let row;
				try {
					row = JSON.parse(line);
				} catch {
					continue;
				}
				if (row !== null && row !== undefined && row.item === item && row.key === key) out.push(row);
			}
		} catch {
			/* 读不出来就按 0 处理 */
		}
		return out;
	};
	/** 硬放行的欠账要落纸（2026-11-06 21:34）。
	 *  以前 `gateDecide` 返回的 `forced` 一个消费者都没有：计数只活在内存 Map `state.gateBlocks` 里，
	 *  重启清零，于是「这一段是轴、接力没写齐、被硬放行过去的」事后无处可查，复盘只能靠翻日志。
	 *  这里补一条只追加的账：`.dsh-switchman/state/闸欠账.jsonl`，一行一次，不改旧行。
	 *  为什么是追加而不是整篇读-改-写：写侧保证只能长在「原子追加」上，整篇重写才是有可能
	 *  把已有内容毁掉的形状（接力那块刚因为这个改成 .tmp + rename）。 */
	const noteGateDebt = (cwd, sessionId, kind, gate, triple) => {
		if (typeof cwd !== "string" || cwd === "") return null;
		// 两种「放过去」必须分得开：passthrough = 这一格不设卡、缺什么照记（压缩路的常态）；
		// forced = 同一段挡满次数之后的硬放行。混成一个 forced，账本里就永远分不清
		// 「今天每一趟都漏写」和「真的撞满了三次」（2026-11-06 23:25 智谱复审第 10 条）。
		if (gate === null || gate === undefined) return null;
		if (gate.forced !== true && gate.passthrough !== true) return null;
		const mode = gate.passthrough === true ? "passthrough" : "forced";
		try {
			const dir = swPath(cwd, "state");
			mkdirSync(dir, { recursive: true });
			const path = join(dir, "闸欠账.jsonl");
			// 「为什么写不了」这半句（2026-11-06 22:32 木木点的账）：
			// 只有「缺轴/缺接力」这几个栏目名，事后分不清两种完全不同的病——
			// 一种是这一段本来就没内容（无害），一种是上下文乱了、模型看不清所以写不出（程序病了）。
			// 机器能拿到的是**判它没写的那个理由**（`why`），那正是当场最硬的一条证据；
			// 模型自己愿意写的理由会落在轴/接力里（那样它就算写了、根本不会走到这里）。
			const reasons = (Array.isArray(triple?.items) ? triple.items : [])
				// 2026-11-21：原文页压后切、不计这一关，它的理由也不进闸欠账（闸没因它挡过）。
				.filter((x) => x.ok !== true && x.label !== "原文页")
				// 理由不许空着（2026-11-06 23:26 木木：「轴括号里边是空的，你什么都没放」）：
				// 空括号的欠账等于没记 —— 下一个我分不清「叫醒都没发生」「叫醒了没写」「写了没落进正本」，
				// 而这三件事下一步动作完全不同。程序手上没有理由时，就如实写「程序没拿到理由」，绝不留空括号。
				.map((x) => ({
					item: x.label ?? "?",
					// 2026-11-07 02:25：三样 item 的字段名叫 `note`，不叫 `why`（轴/原文页/接力三处都是），
					// 只看 `x.why` 永远是 undefined，于是每条都写成「程序没拿到理由」——空括号的病还在。
					why: String(x.note ?? x.why ?? "").trim().slice(0, 240) || "程序没拿到理由（只核到机械字段）",
				}));
			const row = {
				at: new Date().toISOString(),
				kind,
				mode,
				sessionId,
				key: gate.key ?? null,
				n: gate.n ?? null,
				blockMax: GATE_BLOCK_MAX,
				missing: Array.isArray(gate.missing) ? gate.missing : [],
				reasons,
				wake: triple?.wake ?? null,
			};
			appendFileSync(path, `${JSON.stringify(row)}\n`, "utf8");
			warn(
				`放行闸：${kind} ${
					mode === "passthrough" ? "缺样照压（这一格不设卡）" : `第 ${row.n ?? "?"} 次缺样后硬放行`
				}（${row.missing.join("、") || "没报缺哪样"}）——已记进 .dsh-switchman/state/闸欠账.jsonl${
					reasons.length > 0 ? `；为什么没写：${reasons.map((r) => `${r.item}（${r.why}）`).join("；")}` : ""
				}`,
			);
			// 交回这一行的内容（不是路径）：调用方要拿 n / missing 贴进交接文档头。
			// 21:44 复审抓到的真 bug：原来返回 path 字符串，patchDocDebt 当对象用，每趟必抛 TypeError 被自己吞掉，
			// 于是文档头那行欠账永远贴不上——纸面上只剩 jsonl，等于我第一次说的「读端」根本没接上。
			return row;
		} catch (error) {
			try {
				warn(`放行闸的欠账没记成（不影响交接，但这一段事后查不到）：${error?.message ?? error}`);
			} catch {
				// 连日志都喊不出来：宁可丢这一行欠账，也不能让交接在这一步炸掉。
				// （21:36 复审指出的逃逸口：warn 自身抛时，压缩路会变成 unhandledRejection）
			}
			return null;
		}
	};
	/** 箱子里的段号：从当天正本轴 `记忆\轴\<天>.md` 里找起点等于这一段起点的那一行，取行首的字母号。
	 *  只认带号的形状（`- A 05:11…` / `- AB 23:50…`）；那一行还没号、正本读不到，一律给 null——
	 *  不发明号：箱子名 `<天>-<号>` 是这一段的身份证，编一个出来比不写更坏（2026-11-12 定）。 */
	const boxSegmentLetter = (axisText, segmentStart) => {
		const want = hmToMinutes(segmentStart);
		if (want === null) return null;
		const wantMin = Math.floor(want); // 正本行带秒（`05:11:47`），段起点只到分钟，按分钟比
		for (const line of String(axisText ?? "").split(/\r?\n/u)) {
			// 2026-12-08 第三刀（第 5 点）：支持 1–3 位段号（对齐规则第十一条）与可选跨天日期前缀。
			const m = /^-\s+([A-Za-z]{1,3})\s+(?:\d{4}-\d{2}-\d{2}\s+)?(\d{1,2}:\d{2})/u.exec(line);
			if (m === null) continue;
			const got = hmToMinutes(m[2]);
			if (got !== null && Math.floor(got) === wantMin) return m[1];
		}
		return null;
	};

	/** 往固定箱子 `.dsh-switchman\箱\<天>-<号>\接力.md` 放这一段的接力（三格里就剩这一格在宿主写）。
	 *  一格只许一份：`wx` 独占创建，占了就一个字不覆盖，只把「一样 / 不一样」写进日志；
	 *  不用临时文件，也就不留 .tmp 残渣。取不到号（正本没那行 / 没号 / 读不到）整件事跳过，只打一行。 */
	const putRelayInBox = (cwd, triple, block) => {
		const day = typeof triple?.day === "string" ? triple.day.trim() : "";
		const start = typeof triple?.segmentStart === "string" ? triple.segmentStart.trim() : "";
		if (day === "" || start === "") {
			warn(`box 接力 跳过：这一段的天/起点取不到（${day || "无天"} ${start || "无起点"}）`);
			return;
		}
		const axisFile = swPath(cwd, "axis", "正本", "轴", `${day}.md`);
		let axisText = "";
		try {
			axisText = readTextIfAny(axisFile);
		} catch (error) {
			warn(`box 接力 跳过：正本读不到（${error?.message ?? error}）`);
			return;
		}
		const letter = boxSegmentLetter(axisText, start);
		if (letter === null) {
			warn(`box 接力 跳过：正本 ${day}.md 里没有起点 ${start} 的号行（不发明号，也不写箱子）`);
			return;
		}
		const boxDir = swPath(cwd, "箱", `${day}-${letter}`);
		mkdirSync(boxDir, { recursive: true });
		const path = join(boxDir, "接力.md");
		try {
			writeFileSync(path, block, { flag: "wx" });
		} catch (error) {
			if (error?.code !== "EEXIST") throw error;
			const old = readTextIfAny(path);
			const same = old.replace(/\s+$/u, "") === String(block).replace(/\s+$/u, "");
			if (same) warn("box 接力 已占（一样）");
			else warn(`box 接力 已占（不一样，旧 ${old.length} 字 / 新 ${String(block).length} 字，不覆盖）`);
		}
	};

	const noteRelayAtBoundary = (cwd, sessionId, docFile, used, triple, kind, runKey, state, inject) => {
		if (typeof cwd !== "string" || cwd === "") return null;
		if (runKey !== null && state.relayNoted.has(runKey)) return null;
		// 段键：重启之后 runKey（每趟一个新的文档路径）对不上，但「日期 + 会话号 + 段起点」对得上，
		// 靠账本挡住「同一个段又插一块同样标题的交接」——不挡的话每重启一次就多一块（2026-11-06 21:46）。
		// 必须带日期：账本是跨天留着的，而段起点只有 HH:MM，不带日期的话明天 21:16 那一段会被当成
		// 今天这一段、直接被跳过（闸键那个「隔天同钟点撞键」是同一个坑，别在这儿再挖一遍）。
		// 日期用这一段自己的日子（triple 里算出来的那个），不用「现在」：21:44 复审算过，
		// 拿 now 取日期在本地 08:00 翻页，07:5x 写下的账、08:0x 重启就读不回来了，会再插一块。
		const dayKey =
			typeof triple?.day === "string" && triple.day !== "" ? triple.day : new Date().toISOString().slice(0, 10);
		const writeKey = `${dayKey}|${sessionId ?? "?"}|${
			typeof triple?.segmentStart === "string" ? triple.segmentStart : "unknown"
		}`;
		if (journalHas(cwd, "relay", writeKey)) return null;
		try {
			if (state.relayNoted.size > 64) state.relayNoted.clear(); // 进程活得久也不让它无限涨
			const path = join(cwd, "记忆", "接力.md");
			mkdirSync(dirname(path), { recursive: true });
			const facts = collectFacts(cwd, inject);
			// 接力是「读整篇 + 从头插一块 + 整篇写回」，中间只要断一次（进程被杀、断电、盘满），
			// 整篇记忆就只剩半截甚至空文件——这是写侧唯一会毁掉已有内容的地方。
			// 改成先写同目录的 .tmp 再 rename：rename 在同一个卷上是原子的，要么旧全文、要么新全文，
			// 不会出现半个文件（2026-11-06 木木：「真正的保证要落在写侧的 journal 上」，这是第一步）。
			const block = relayNoteBlock(sessionId, docFile, used, triple, kind, facts);
			const body = block + readTextIfAny(path);
			const tmp = `${path}.tmp`;
			writeFileSync(tmp, body, "utf8");
			renameSync(tmp, path);
			// 写成功了才记账：账上有的意思就是「磁盘上确实有了」，不是「打算写」。
			journalAppend(cwd, { item: "relay", key: writeKey, sessionId, kind, docFile });
			if (runKey !== null) state.relayNoted.add(runKey);
			// 箱子：三样里的「接力」这一格（轴 / 原文页在 python 侧）——接力真写成功了才放一份。
			// 独占创建、不覆盖、出什么事只打一行日志，绝不影响接力本身的返回值与日志顺序。
			try {
				putRelayInBox(cwd, triple, block);
			} catch (error) {
				try {
					warn(`box 接力 没放成：${error?.message ?? error}`);
				} catch {
					// 连日志都喊不出来也不能让接力在这一步炸掉
				}
			}
			return path;
		} catch (error) {
			warn(`接力段界没写成（不影响交接）：${error?.message ?? error}`);
			return null;
		}
	};

	/** 从「我自己写过的字」里取这一段的事实：`记忆\现场.md` 最后两个小节的标题 + 注入块里那句
	 *  要办的事。为什么取这里：这两份都是这个壳自己写的、时间就在眼前的东西，程序只搬运和截断，
	 *  不编。取不到就交回空串，由调用方决定是留白还是写「判断不了」。 */
	const collectFacts = (cwd, inject) => {
		const read = (p) => {
			try {
				return readTextIfAny(p);
			} catch {
				return "";
			}
		};
		const live = read(join(cwd, "记忆", "现场.md"));
		const sections = live
			.split(/^### /mu)
			.map((s) => s.trim())
			.filter((s) => s !== "");
		const headline = (s) => {
			if (typeof s !== "string" || s === "") return "";
			const rows = s.split("\n");
			const title = (rows[0] ?? "").replace(/^#+\s*/u, "").trim();
			const first = rows
				.slice(1)
				.join(" ")
				.replace(/[`*]/gu, "")
				.replace(/\s+/gu, " ")
				.trim();
			const cut = first.length > 90 ? `${first.slice(0, 90)}…` : first;
			return `${title}${cut === "" ? "" : ` —— ${cut}`}`;
		};
		// 现场.md 里没有「### 」小节时（老的写法），退到「最后三行非空」当事实，
		// 不然会把整篇的第一行（比如「# 现场」这个标题）当成这轮做了什么。
		const tailFacts = () => {
			const text = live
				.split("\n")
				.map((line) => line.replace(/[`*]/gu, "").trim())
				.filter((line) => line !== "")
				.slice(-3)
				.join(" ")
				.replace(/\s+/gu, " ")
				.trim();
			return text.length > 120 ? `${text.slice(0, 120)}…` : text;
		};
		const topicLine =
			typeof inject?.text === "string" ? (inject.text.split("\n").find((x) => x.includes("这壳要接着办的事")) ?? "") : "";
		return {
			did: sections.length > 0 ? headline(sections[sections.length - 1] ?? "") : tailFacts(),
			talked: sections.length > 1 ? headline(sections[sections.length - 2] ?? "") : "",
			stopped: topicLine
				.replace(/^[【[].*?[】\]]/u, "")
				.replace(/^.*?这壳要接着办的事[：:]\s*/u, "")
				.replace(/[`*]/gu, "")
				.trim(),
		};
	};

	/** 原文的自动填充：段界时在当天主轴里**按原格式补一行**，字段只放事实。
	 *  起因（2026-11-05 木木）：快到压缩极限时模型来不及写主轴，这一段就空着，
	 *  下一个我推门进来什么都没有。宁可有一行明写着「程序补」，也不要空。
	 *  段起点取当天主轴最后一行写到的结束时刻，终点是现在；一行插在现有段行之后
	 *  （不许插到最后那节「各段翻原文的代价」下面去）。同一趟交接只补一次。 */
	const ensureOriginSegment = (cwd, sessionId, kind, docFile, used, inject, runKey, state) => {
		if (typeof cwd !== "string" || cwd === "") return "skip";
		if (runKey !== null && state.originNoted.has(runKey)) return "already";
		try {
			const day = localDate();
			const path = join(cwd, "记忆", day, `${day}-时间主轴.md`);
			mkdirSync(dirname(path), { recursive: true });
			const old = readTextIfAny(path);
			const short = sessionId.replace(/^session-/u, "").slice(0, 8) || sessionId;
			const ends = [...old.matchAll(/^\s*-\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*[-–—]\s*(\d{1,2}:\d{2}(?::\d{2})?)/gmu)];
			const now = new Date();
			const pad = (x) => String(x).padStart(2, "0");
			const nowHms = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
			const startHm = ends.length > 0 ? ends[ends.length - 1][2] : "00:00:00";
			// 主轴的行是「段结束时」写的，所以最后一行写到的结束时刻≈现在，就是这一段已经有人写了。
			// 差二十分钟以内算同一段（压得再快也不会十几分钟一刀）；差得远才轮到程序补。
			const minutesOf = (hm) => {
				const parts = String(hm).split(":").map((x) => Number.parseInt(x, 10));
				return (parts[0] ?? 0) * 60 + (parts[1] ?? 0) + (parts[2] ?? 0) / 60;
			};
			const gapMin = Math.abs(minutesOf(nowHms) - minutesOf(startHm));
			if (ends.length > 0 && gapMin <= 20) return "already";
			// 2026-11-06 木木点破：这一行只能写程序确知的事实，不许去 现场.md 抄叙事——
			// 现场里最后那两节是**别的段**的事，抄过来就串段，看着像真话其实张冠李戴
			// （昨天补出的那行写「20:29–23:50 原件落盘了」，而它自己的任务是 00:00-00:35）。
			const which = kind === "换壳段" ? "到线换壳" : "到线压缩";
			const row = `- ${startHm}-${nowHms} [${short}] 做了什么：${which}（~${used ?? "?"} tokens 到线），这一段模型没写完就交班了，程序手上没有它写的内容。｜聊了什么：程序不知道——不是没取到，是它没留下这个字段。｜停在哪：轴、接力两样各自写没写（原文页压后切，不计这一关），看交接文档 ${docFile ?? "（这一趟没生成文档）"} 开头那几行是程序核的；要内容就翻这一天的原文夹子。｜来源：程序补（${kind}·~${used ?? "?"} tokens）`;
			const rows = old === "" ? [`# ${day} 时间主轴`, "", row] : old.replace(/\s+$/u, "").split("\n");
			if (old !== "") {
				let at = -1;
				for (let i = rows.length - 1; i >= 0; i -= 1) {
					if (/^\s*-\s*\d{1,2}:\d{2}/u.test(rows[i])) {
						at = i;
						break;
					}
				}
				if (at < 0) {
					at = rows.length - 1;
				}
				rows.splice(at + 1, 0, row);
			}
			writeFileSync(path, `${rows.join("\n")}\n`, "utf8");
			if (runKey !== null) state.originNoted.add(runKey);
			return "written";
		} catch (error) {
			warn(`原文（主轴）自动填充没成（不影响交接）：${error?.message ?? error}`);
			return "skip";
		}
	};

	/** 压缩前把这一段会话的「拍」全拍出来、**每条带天**，生成交接文档里的一节。
	 *
	 *  为什么（木木 2026-11-18 06:06 定死的一条）：压缩那一刻看不见零点在哪边，
	 *  跨天的会话会被当成一天；带上天，跨天一眼就看得见。所以写交接文档之前，
	 *  必须**强制刷新钟索引**（不许拿十分钟缓存糊弄），再把这一段落在窗口里的拍按天列出来，
	 *  跟着交接材料一起递给压缩之后那个我。
	 *
	 *  跑的是 `.dsh-switchman\run\交接-钟拍.py`：它自己负责「建壳」重算（强制刷新）、
	 *  按天分组、「每天列首末 / 少的那天全列」、80 行上限、表尾「跨天：几天、哪几天、共几拍」。
	 *  这里只负责起进程、收 stdout、把异常兜住。
	 *
	 *  ⚠️ fail-open 是硬要求（任务里点名的那一条）：拿不到钟、python 跑挂、超时、没有 cwd ——
	 *  一律只返回一行 `- 钟拍没拿到：<原因>`，绝不抛给调用方、绝不让压缩因为这一段失败。
	 *  返回值永远是字符串：要么是一张带天的表，要么是那一行坦白。 */
	const CLOCK_HEADING = "## 钟拍（压缩前强制刷，每条带天）";
	const clockTickSection = async (cwd, sessionId) => {
		const fallback = (why) => [CLOCK_HEADING, ``, `- 钟拍没拿到：${String(why).slice(0, 200)}`, ``].join("\n");
		if (typeof cwd !== "string" || cwd === "") return fallback("没有工作区路径（这一层拿不到 cwd）");
		const script = 钟拍备件(cwd);
		if (script === null) return fallback("找不到脚本：run 目录里没有「交接-钟拍」");
		// 模块的 PYTHONPATH 与「主轴」那边同源：.dsh-switchman\v3\run
		const pyRoot = swPath(cwd, "v3", "run");
		// 不传 --hours：窗口默认是「这一壳从头到现在」，跨几天就列几天。
		// 2026-11-18 06:17 复审揪出来的：原来硬编 30 小时，壳一超过 29.5 小时，
		// 最早那天就滑出窗口——正是「跨了天却看不全」那个原事故换了个形状。
		const args = ["--cwd", cwd];
		// 会话号能拿到就按会话号筛（拿不到就让脚本按时间窗扫全部会话段——宁可多列几段，不能空着）
		if (typeof sessionId === "string" && sessionId !== "") args.push("--session", sessionId);
		try {
			// 起进程也走同一扇门：这 18 秒必须异步（sync 那支会把事件循环卡住）
			const run = await swCall(cwd, args, {
				script,
				async: true,
				// 实测给这一壳重算一遍账 18 秒上下；60 秒是「大日志也够用」的余量
				// （复审建议：90 秒是正常耗时的 5 倍，撞上就白等 90 秒）。
				// 超时只丢这一节（fail-open），不挡压缩。
				timeout: 60_000,
				maxBuffer: 4 * 1024 * 1024,
				env: { PYTHONPATH: pyRoot },
			});
			const out = String(run.stdout ?? "").trim();
			// 2026-12-09（G 判）：这里不再往 state\clock\刀账.txt 追加。
			// 这一节在 prepare 阶段、放行闸之前刷：被闸拦下的尝试也会记上一笔，
			// 而木木亲手按的 /compact 不走这条路、反倒不记——拿它当「下一趟的顶」是假账。
			// 顶改由 交接-钟拍.py 的 _刀顶 直接取会话日志最后一条 compaction/start；
			// 刀账旧行留着，但不再当顶。这一节从此只读（刷钟索引、出表），不写任何账。
			// 只认「完整的一份」：带着标题、也带着表尾那行读盘时间，才算拿到了表；
			// 半截表（进程被杀在中间）宁可当没拿到，别把缺了一天的表递下去。
			// 「一条拍都没有」和顶层异常那两种输出是脚本**合法**的坦白，得原样收下，
			// 不然真原因（空窗 / ValueError）会被换成假的「python 没吐东西」。
			if (out.includes(CLOCK_HEADING) && (out.includes("读盘时间") || out.includes("- 钟拍没拿到"))) return out;
			// stderr 取最后一行：python 真崩时第一行永远是 Traceback，真正的原因在最后。
			const errLines = String(run.stderr ?? "").trim().split("\n").filter((x) => x.trim() !== "");
			const err = errLines.length > 0 ? errLines[errLines.length - 1].trim() : "";
			const why = run.error?.killed === true ? "python 超时（60 秒）" : err !== "" ? err : (run.error?.message ?? "python 没吐东西");
			return fallback(why);
		} catch (error) {
			return fallback(error?.message ?? error);
		}
	};

	/** Write (or refresh) the handover document as the LAST action before
	 *  a compaction attempt — enumerate, write, compact, nothing mutating
	 *  in between. The old flow wrote the skeleton once, up front, and
	 *  then sat through the idle-retry loop while the triggering turn
	 *  kept executing: dispatches issued in that window MATERIALIZED into
	 *  the catalog only around the post-compaction resume, invisible to
	 *  both the old snapshot and the compacted agent, which then
	 *  re-dispatched live work (incident 2026-10-05). Refreshing on every
	 *  attempt keeps the document truthful at the moment compaction
	 *  actually lands while still capturing state strictly BEFORE
	 *  compaction destroys it. `live` entries are { id, label, mode,
	 *  state } from enumerateLiveSubagents. Returns the path on success,
	 *  null on failure (fail-open: never blocks compaction).
	 *
	 *  `answer` 是「答问优先」那一块的现成文字（见模块级 renderAnswerDocSection）：
	 *  有它就顶在标题下面当**第一块**，后面才轮到元信息、轴接力两样、Task state；
	 *  传 null/空串也绝不省掉——退回「原话没取到（原因不明）」，照样明写在第一块。
	 *
	 *  `clockSection` 是「钟拍」那一节的现成文字（见 clockTickSection）：压缩路基座都传，
	 *  每条带天、表尾写「跨天：几天、哪几天、共几拍」；换壳那一路不传就不出这一节
	 *  （换壳不进小黑屋，没有「压缩那一刻看不见零点」那个毛病）。 */
	const writeHandoverDoc = (path, sessionId, backupId, used, live, inject, triple, answer, clockSection) => {
		if (path === null) return null;
		const liveSection =
			Array.isArray(live) && live.length > 0
				? [
						`## Live background subagents (captured immediately before the compaction attempt — still alive)`,
						``,
						...live.map(
							(child) =>
								`- \`${child.id}\`${child.label ? ` — ${child.label}` : ""}${child.mode ? ` (${child.mode})` : ""} — ${child.state === "running" ? "RUNNING" : "PENDING (dispatched, no open step yet)"}. Collect its report when it settles (in-session completion notice, or read its session record at ${sessionRecordPath(child.id)}) before re-dispatching anything similar — do not duplicate live work.`,
						),
						`How to address and re-check them:`,
						``,
						`- These are subagent children, not teammates. While the Agent-Teams bundle is active, send_message({ target }) resolves teammate names only — it will always answer "active teammate ... not found" for these ids. That error says nothing about the child's health: do not conclude it is dead, and do not re-dispatch while it is alive.`,
						`- Re-check liveness against the child's record JSON (exact paths — note the leading record.): running iff record.rows.sessionStats.val.openStep !== null; settled (nothing pending) iff record.rows.turnBoundary.val.lastStepBoundary.kind === "end"; anything else with an existing record is pending. One-liner: python3 -c 'import json;d=json.load(open("<DSH_HOME>/storages/session_projcache/sessions/<childId>.json"))["record"]["rows"];print("running" if (d.get("sessionStats") or {}).get("val",{}).get("openStep") else ("settled" if (((d.get("turnBoundary") or {}).get("val") or {}).get("lastStepBoundary") or {}).get("kind")=="end" else "pending"))'`,
						`- The catalog record.rows.subagentCatalog.val.head.values of THIS session lists every child ever dispatched from it (ids, labels, childCreatedAt timestamps). Entries younger than the handover time are dispatches the pre-compaction captures could not see — treat them as your own live work, never as candidates for re-dispatch.`,
						`- Report tail: <DSH_HOME>/sessions/<workspace-slug>/<childId>/session.v4.jsonl.zstd (zstd-compressed JSONL; the workspace slug is the dash-encoded session cwd). The last assistant/message records hold interim and final reports.`,
						``,
					]
				: [
						`## Live background subagents`,
						``,
						`- None live at the last capture. If the compaction summary mentions dispatched subagents anyway, they materialized after it: re-check the session catalog (record.rows.subagentCatalog) before re-dispatching anything.`,
						``,
					];
		try {
			mkdirSync(dirname(path), { recursive: true });
			writeFileSync(
				path,
				[
					`# SWITCHMAN handover — ${sessionId}`,
					``,
					// 第一块永远是「先答这一问」：标题下面就是那句原话，元信息、轴接力两样都在它后面
					typeof answer === "string" && answer.trim() !== ""
						? answer
						: renderAnswerDocSection(null, "交接时没算这一块"),
					``,
					`- handed over at: ${new Date().toISOString()} (document refreshed before every compaction attempt)`,
					`- context used before compaction: ~${used ?? "unknown"} tokens`,
					`- backup fork session: ${backupId ?? "(fork failed — the full history remains in this session's append-only log)"}`,
					`- 轴、接力两样（原文页压后切，不计这一关）：${
						triple === null || triple === undefined
							? "**待核** —— 这一壳还在写，写完由程序补这一行"
							: `${tripleSummary(triple)}。下面三行是程序核的磁盘事实（在不在、多大、最后改于几点）；⚠️ 轴、接力只要有一项「没写」，这一段就是欠着的，下一个壳别信这个文档，先去核那两处再说（原文页不算这一关）。`
					}`,
					`  - 原文页：${tripleLine(triple, "原文页")}`,
					`  - 轴：${tripleLine(triple, "轴")}`,
					`  - 接力：${tripleLine(triple, "接力")}`,
					``,
					// 钟拍：压缩前强制刷出来的那一节（每条带天）。没算出来时 helper 已经写好了
					// 「- 钟拍没拿到：<原因>」，所以这里既不省这一节，也不许它抛错。
					...(typeof clockSection === "string" && clockSection.trim() !== ""
						? [clockSection.replace(/\s+$/u, ""), ``]
						: []),
					...liveSection,
					`## Task state (filled in by the agent right after the handover)`,
					``,
					`- goal / objective in flight:`,
					`- completed so far:`,
					`- in progress:`,
					`- next steps:`,
					`- files touched / key references:`,
					``,
					...((inject === null || inject === undefined || (inject.body ?? inject.text ?? "") === "")
						? []
						: [
								`## 记忆注入块（交接时自动生成，按上一轮最后一条流水取料）`,
								``,
								`新壳先看这块，不够再翻 \`记忆\\接力.md\` 全文。想要按新问题重新取料：\`.dsh-switchman\\v3\\run\\main\\main.py 注入 "要办的事"\`。`,
								``,
								// 只要取料正文：答问那一块已经顶在文档最前面了，别再贴一遍
								...String(inject.body ?? inject.text).split("\n"),
								``,
							]),

				].join("\n"),
				"utf8",
			);
			return path;
		} catch (error) {
			warn(`handover document write failed: ${error?.message ?? error}`);
			return null;
		}
	};

	/** One-shot delayed re-checks after the continuation is armed. A
	 *  dispatch from the pre-handover turn can materialize in the very
	 *  instants around the post-compaction resume — after the final
	 *  enumeration but before the woken agent looks. Two cheap probes
	 *  (20 s / 75 s) compare the catalog against everything already
	 *  announced; anything new is appended to the handover document AND
	 *  pushed to the session as a followup so the agent learns its
	 *  deferred dispatch exists before it can re-dispatch. Best-effort:
	 *  process-lifetime timers, fail-open, never throws. */
	const scheduleMaterializationRecheck = (agent, sessionId, backupId, docFile, known) => {
		const knownIds = new Set([backupId ?? "", ...(known ?? []).map((child) => child.id)]);
		const check = async (tag) => {
			try {
				const fresh = (await enumerateLiveSubagents(ctx, sessionId)).filter((child) => !knownIds.has(child.id));
				if (fresh.length === 0) return;
				for (const child of fresh) knownIds.add(child.id);
				const lines = fresh.map(
					(child) =>
						`${child.id}${child.label ? ` (${child.label})` : ""} [${child.state}] → record ${sessionRecordPath(child.id)}`,
				);
				if (docFile !== null) {
					try {
						appendFileSync(
							docFile,
							[
								``,
								`## Post-wake refresh (${new Date().toISOString()})`,
								``,
								`- ${fresh.length} dispatched subagent(s) materialized AFTER the wake-time enumeration:`,
								...lines.map((line) => `- ${line}`),
								`- These are pre-handover dispatches of this same session, now alive. Collect their results; do NOT re-dispatch.`,
								``,
							].join("\n"),
							"utf8",
						);
					} catch {
						/* document append is best-effort */
					}
				}
				agent.followup({
					id: randomUUID(),
					role: "user",
					content: [
						{
							type: "text",
							text: `[SWITCHMAN:HANDOVER-REFRESH] ${fresh.length} dispatched subagent(s) materialized after the handover snapshot — dispatched before the wake or by the just-woken agent itself — either way live work of this session the handover document could not have listed: ${lines.join("; ")}. They are ALIVE. Collect their results (each record path is listed; a "running" child will send a completion notice, a "pending" one has not started its first turn yet); do NOT re-dispatch this work.`,
						},
					],
					source: { kind: "user" },
				});
				await ctx.sessions?.flush?.(agent.session);
			} catch (error) {
				warn(`handover materialization recheck (${tag}) failed: ${error?.message ?? error}`);
			}
		};
		setTimeout(() => void check("20s"), 20_000);
		setTimeout(() => void check("75s"), 75_000);
	};

	const 压后总线 = new EventEmitter();
	挂压后跟刀(压后总线, {
		切页: 切页跟刀,
		语料: 语料跟刀,
		再查: scheduleMaterializationRecheck,
		记: warn,
	});

	/** Manual handover final step — wake the freshly compacted session: one
	 *  followup user message (the same delivery channel the schedule service
	 *  uses: agent.followup + sessions.flush) instructs the agent to fill
	 *  in the handover document from the compaction summary now in context
	 *  and continue the unfinished task. `live` is the post-compaction
	 *  enumeration; `appeared` are its members that were NOT in the last
	 *  pre-compaction capture — dispatches from the triggering turn that
	 *  only materialized during the compaction window, called out so the
	 *  agent can never mistake them for un-dispatched work. */
	const armContinuation = async (agent, backupId, docFile, live, appeared, inject) => {
		if (typeof agent?.followup !== "function") {
			warn("handover continuation skipped: agent exposes no followup()");
			// 2026-12-10（龙娘）：没有 followup 也是「没送成」，不许裸 return undefined——
			// 消费方只认 ok === true，缺结果一律按不可判/失败处理。
			return { ok: false, why: "agent 没有 followup 口，续接没发出去" };
		}
		const liveCount = Array.isArray(live) ? live.length : 0;
		const appearedCount = Array.isArray(appeared) ? appeared.length : 0;
		const liveSentence =
			liveCount === 0
				? `No dispatched background subagents were live when the compaction landed.`
				: docFile !== null
					? `${liveCount} dispatched background subagent(s) are LIVE and listed in the handover document — collect their results (in-session completion notices, or their session records) instead of re-dispatching duplicate work. The document explains the exact liveness re-check (record.rows paths plus a paste-ready one-liner) and each transcript tail; a send_message "active teammate not found" error is NOT evidence of death.`
					: `${liveCount} dispatched background subagent(s) are LIVE (the handover document could not be written; inline list): ${live
							.map(
								(child) =>
									`${child.id}${child.label ? ` (${child.label})` : ""} [${child.state}] → record ${sessionRecordPath(child.id)}`,
							)
							.join("; ")} — collect their results instead of re-dispatching duplicate work (records live under ${sessionRecordsDir()}/<childId>.json).`;
		const appearedSentence =
			appearedCount > 0
				? `${appearedCount} of them were dispatched before the handover but only MATERIALIZED during the compaction window (catalog entries stamped late) — they are this session's own deferred dispatches, alive; collect them, never re-dispatch their tasks.`
				: `If the compaction summary mentions dispatched subagents that are NOT listed above, they materialized after this enumeration — a post-wake recheck will announce them within seconds; do not re-dispatch anything before it fires.`;
		const instruction = [
			"[SWITCHMAN:HANDOVER] A context handover just completed for this session.",
			backupId !== null
				? `A dormant fork backup holding the full pre-handover state is session ${backupId}.`
				: `No fork backup was created; the append-only session log still holds the full history.`,
			docFile !== null
				? `The handover document is at ${docFile}.`
				: `Create the handover document under .dsh-switchman/handover/ in the working directory.`,
			liveSentence,
			appearedSentence,
			typeof inject?.text === "string" && inject.text !== ""
				? `A memory injection block is already appended to the document under "## 记忆注入块" (${inject.text.length} chars, built from the last 现场.md entry) — read that block first instead of re-reading 接力.md/常设.md whole; ask it a different question with .dsh-switchman/v3/run/main/main.py 注入 "..." if it misses your task.`
				: "",
			"Using the compaction summary now in your context, fill in the handover document (goal, completed, in progress, next steps, files), then continue the unfinished task — do not wait for further instructions.",
		].join(" ");
		try {
			const 回 = agent.followup({
				id: randomUUID(),
				role: "user",
				content: [{ type: "text", text: instruction }],
				source: { kind: "user" },
			});
			// 2026-12-10（龙娘）：现装 followup 契约没写死同步还是异步，返回 thenable 就 await，
			// 否则 reject 会变成没人看的 unhandledRejection。
			if (回 !== null && typeof 回 === "object" && typeof 回.then === "function") await 回;
			await ctx.sessions?.flush?.(agent.session);
			// 措辞按代码证据收紧：这只证明「API 接收了 / 调用过了」，flush 成功也不等于下一轮模型已处理。
			// 送达另验，这里只回 ok，不宣称「送出去」。
			return { ok: true };
		} catch (error) {
			warn(`handover continuation failed: ${error?.message ?? error}`);
			return { ok: false, why: String(error?.message ?? error).slice(0, 200) };
		}
	};

	/** The shared four-step handover (see the header comment), used by
	 *  manual /ctx-handover and the force-tier automation alike. The
	 *  compaction step retries on a growing backoff: both triggers usually
	 *  fire mid-turn, the runMaintenance behind the borrowed /compact only
	 *  accepts an IDLE agent, and "busy" arrives as a RESOLVED
	 *  {kind:"error"} (not a rejection) — so both branches funnel into
	 *  retryOrFail. Once the agent goes idle the compact lands before the
	 *  next turn's driver (maintenance latches wake requests by design).
	 *  The per-session phase map feeds the force-tier banner so the wait is
	 *  visible instead of silent. */
	const runHandover = async (agent, sessionId, commandId, signal, source = "manual") => {
		if (sessionId === null || agent?.session === undefined)
			return { kind: "error", text: "/ctx-handover: no active session" };
		// 2026-12-08 第五刀（N5）：重复入口不再返回 kind:"success"，避免手动/工具调用方误以为已完成压缩。
		if (state.inflight.has(sessionId))
			return {
				kind: "error",
				code: "already-in-progress",
				inProgress: true,
				text: "[SWITCHMAN:WATERMARK] a handover is already in progress for this session.",
			};
		if (compactDefinition(agent) === undefined)
			return {
				kind: "error",
				text: "/ctx-handover: this session's preset exposes no /compact command, so no compaction backend is reachable.",
			};
		state.inflight.set(sessionId, {
			handoverId: `ho-${randomUUID()}`,
			壳: sessionId,
			起于: Date.now(),
			来源: source,
			冻结天: null, // 前置里第一次认定后冻住，之后每个 attempt 只比、不重认
			冻结目标起毫: null,
			命令: null,
			状态: "在途",
		});
		const 交接凭据 = state.inflight.get(sessionId);
		// 2026-12-11（龙娘裁定）：inflight 接手的这一刻，排单让位——排单只是补上
		// 「已排进调度、还没进 runHandover」那段缝，不许变成第二套在途判据。
		// 但「提前待投」这一种要留着：它是显式请求的可见待投状态，钟靠它唤醒，
		// 等请求不再是「待压缩」时由钟自己摘掉。
		if (state.排单.get(sessionId)?.来源 !== "提前待投") state.排单.delete(sessionId);
		// 2026-12-10（龙娘第二轮 A）：看门狗到点只许「按待核收场」，不许把在途凭据撤掉——
		// 超时不证明取消，也不证明没提交；撤了就等于告诉新来的「没人压过」，可以再压一刀。
		let 未决 = false;
		// 2026-12-10（龙娘第二轮）：要分清「还没实际调用」和「底层调用没 settle」——
		// 只有后者才叫底层在途、才需要留着凭据；只在前置里卡住的，收场时照常释放。
		let 已实际调用 = false;
		// 2026-12-10（龙娘）：不要「两口相对计时器 + flag」——同步阻塞和微任务恢复都能赶在 timers 回调
		// 之前执行，于是早就过期了 flag 还是 false（她用小探针实测过）。统一成**一个单调时钟截止点**：
		// 入口定 deadline，后面只比较 now >= deadline；定时器只负责唤醒与告警，不做判据。
		// ⚠️ 已知缺陷（时序）— TODO(时序-钟索引)：本段计时只能守「到期不再新发起压缩」，
		// 守不住「到期立刻停」：prepare 里大量 spawnSync 会堵住事件循环，定时器要等微任务链排空
		// 才轮得到；同样地，「本轮看不到 compaction/start」推不出「底层没压」——start 可能随后才落。
		// 这两点是时间/时序层面的缺陷，2026-12-10 木木定：此处不修，留到钟索引改造时一并处理。
		// 现在做的替代：单调截止 + 三处检查（分叉回来／prepare 完／真调用前）+ 未决凭据不释放。
		const 单调钟 = () =>
			typeof performance !== "undefined" && typeof performance.now === "function" ? performance.now() : Date.now();
		const 截止 = 单调钟() + 交接时缝.看门狗毫秒;
		const 已过期 = () => 单调钟() >= 截止;
		// 2026-12-10（审 G5 审出来的真缺口）：看门狗原来是在备份分叉「之后」才装上的，
		// 分叉慢的那段时间根本没人管；而前置里大量是同步阻塞，定时器也插不进去。
		// 现在从一开盘就计时：分叉就把时间耗光的，进 attempt 立刻按待核收场——不做前置，更不许发起压缩。
		let 看门狗已响 = false;
		let 看门狗钟 = setTimeout(() => {
			看门狗已响 = true;
			try {
				warn("交接看门狗在前置阶段到点（备份分叉太慢）：这一趟按待核收场，不再往下压");
			} catch {
				/* 喊不出来也要让 flag 立住 */
			}
		}, 交接时缝.看门狗毫秒);
		try {
			recordHandover(sessionId, { phase: "backup", source, at: Date.now() });
			const backup = await forkBackup(agent, sessionId, signal);
			const backupId = backup.childId;
			// One document path per handover run (the stamp freezes here so
			// refreshes overwrite the same file). The document itself is
			// written as the LAST action before every compaction attempt —
			// see attempt() below. Writing it here and then sitting through
			// the idle-retry loop is exactly how the 2026-10-05 incident
			// lost deferred dispatches: the triggering turn kept executing
			// after the snapshot, and its subagent dispatches materialized
			// into the catalog only around the post-compaction resume.
			const handoverArmedAt = new Date().toISOString(); // 交接开始时刻：写轴判「模型是不是已经先写过这一段」
			const docPath = handoverDocPath(agent, sessionId);
			let docFile = null; // last successful document write
			let triple = null; // 这一趟的现场核验（闸只看轴、接力；原文页压后切、不计这一关）
			let relayPath = null; // 程序在接力里标的段界块：有它就说明接力有着落
			let lastLive = []; // last pre-compaction enumeration
			// 压缩路不生成注入块（2026-11-06 木木定）：注入块是给「下一个壳」进门读的，
			// 压缩是同一个壳接着干，根本用不上；而它一次要现场拉起本地向量模型，
			// 实测 14~21 秒（hybrid.search 10 秒 + 切节打分），正好压在到线那一刻，
			// 界面就僵在那儿（木木：「拉都拉不动」）。换壳路照旧生成——新壳进门靠它。
			// 文档、接力段界、完成消息三处对 null 都有兜底（inject?.text / === null 分支）。
			const inject = null;
			const delays = [5_000, 15_000, 30_000, 60_000, 120_000, 300_000];
			// 单刀钟的刻度：一次真压缩观测约两分钟以内，90 秒还没回话就当它没落下。
			// 三条时长从模块级时缝取（生产就是这几个写死的默认值）。
			// 假宿主用下面导出的 设交接时缝 临时改，改了会校验；不走环境变量、也不从模型可调的配置里来
			// ——2026-12-10 龙娘复审要求：环境变量会被父进程继承，等于给所有人开一道门。
			const { COMPACT_SETTLE_MS, 看门狗毫秒, 撞忙重试毫秒 } = 交接时缝;
			const outcome = await new Promise((resolve) => {
				let attempts = 0;
				// 2026-12-10（龙娘第二轮 B 内层）：每次实际调用一个代际。定时器与回调只许改自己那一代，
				// 旧代际的迟到回执仍按原命令入账，但不许结算／清理后来者的占用。
				let 代际 = 0;
				let promise代 = null;
				let attempting = false;
				let timer = null;
				let watchdog = null;
				// 单刀钟（2026-12-10 木木「压缩程序没拉起来」那一刀查出来的死法）：
				// DSH 的压缩在「正在压 / 这一轮还没收尾」时要么拒绝、要么根本不回话。原来只有
				// 20 分钟的总看门狗，它一挂 inflight 就锁死，连手动 /ctx-handover 都被
				// 「a handover is already in progress」挡回去（12-07 21:11 就撞过这一下）。
				// 现在每一刀单独计时：到点没 settle 就按「没落刀」收场、放锁、记账，45 秒后再来。
				// ⚠️ 已知缺陷（时序）— 见下面 截止/已过期 那段 TODO(时序-钟索引)：
				// 这口钟只能告警，不能证明「没落刀」；「看不到 start」也不等于「没压」。
				let 单刀钟 = null;
				const 清刀钟 = () => {
					if (单刀钟 !== null) {
						clearTimeout(单刀钟);
						单刀钟 = null;
					}
				};
				let finished = false;
				let offStatus = null;
				const finish = (ok, reason, blocked = false) => {
					if (finished) return;
					finished = true;
					清刀钟();
					if (timer !== null) clearTimeout(timer);
					if (watchdog !== null) clearTimeout(watchdog);
					if (offStatus !== null) {
						try {
							offStatus();
						} catch {
							/* best-effort listener dispose */
						}
					}
					resolve({ ok, reason, blocked });
				};
				let prepared = false;   // 前置是否已做完（轴/原文/三样/接力/文档/闸）
				let preparing = false;  // 前置在跑，挡住重入的 idle 事件
				let answerNow = "";     // 文档第一块（那一句原话），刷新文档时复用
				let clockNow = null;    // 「钟拍」那一节（压缩前强制刷出来的），刷新文档时复用
				let lastGateDebt = null; // 这一趟是不是被硬放行过去的（有值就也要贴进文档头）
				let manualReq = null;    // 手动挡（提前压缩）的本地凭据；null = 走默认水位那条路
				let 请求版本 = null;     // 认领那一刻的版本号；每次发布成功就跟着 +1，发布时拿它当期望版本
				const step = async (label, fn) => {
					try {
						return await fn();
					} catch (error) {
						warn(`交接第 ${attempts} 次：${label}没做成（${error?.message ?? error}）`);
						return null;
					}
				};
				// --- 前置（只做一次）：轴 / 原文 / 三样+核页 / 接力 / 文档 / 闸 ---
				// 每一步各自兜：以前这五件事罩在一个裸 catch 里，只要头一步抛异常，
				// 后面写轴、落原文、核三样、标段界、写文档全被静默跳过。
				// 返回 {ok:true} 或 {ok:false, blocked, reason}。
				const prepare = async () => {
					triple = null;
					relayPath = null;
					const cwdNow = typeof agent?.session?.header?.cwd === "string" ? agent.session.header.cwd : null;
					// 2026-12-05 提前压缩：先认领这次的目标与模式，再决定要不要跑写轴链。
					// 请求已经封存＝四样在准备阶段就交齐了，这一趟不许再重跑一遍完整写作链
					// （以前 manualReq 在写轴之后才读，齐了也白跑一趟，正是那条钉子的来路）。
					manualReq = 读交接请求(cwdNow);
					// 洞2（外审）：请求必须认准本壳。同一个 cwd 下两个 root 壳，A 的请求不许被 B 消费。
					if (manualReq !== null && String(manualReq.会话 ?? "") !== String(sessionId)) {
						warn(`交接请求属于会话 ${manualReq.会话}，不是当前 ${sessionId}，这一趟不认它`);
						manualReq = null;
					}
					// 第 18 轮：还是「压缩中」＝上一刀不明（重启前刚写过在途、却没等到结果）。
					// 结遗留请求 那一趟已经用日志核过；核不出来就不许在这里重压。
					if (manualReq !== null && manualReq.状态 === "压缩中") {
						warn("提前压缩：请求仍是「压缩中」（上一刀不明），这一趟不压——等核出结论");
						return { ok: false, blocked: true, reason: "请求仍是「压缩中」，这一刀不明，不重压" };
					}
					请求版本 = Number(manualReq?.版本 ?? Number.NaN);
					if (manualReq !== null && !Number.isInteger(请求版本)) {
						warn(`提前压缩：请求里的版本不是整数（${JSON.stringify(manualReq.版本)}），这一趟不压`);
						return { ok: false, blocked: true, reason: "请求版本不是整数，不压" };
					}
					const 已封存 = 提前请求可投(manualReq);
					// 洞2/B（第 6 轮）：固定目标必须仍开。查询时刻用「现在」，不拿目标起点充查询时刻，
					// 否则看不见准备期间过来的外部刀。
					if (manualReq !== null) {
						const 查 = 目标仍开(cwdNow, sessionId, manualReq.目标起点毫秒);
						if (查.开 !== true) {
							try {
								warn(`提前压缩：目标不再可压——${查.因}`);
								记尝试(cwdNow, {
									requestId: manualReq.requestId ?? null,
									会话: sessionId,
									阶段: "前置不过",
									缺: 查.因,
								});
							} catch {
								/* 记账失败不挡返回 */
							}
							return { ok: false, blocked: true, reason: `目标不再可压：${查.因}` };
						}
					}
					const liveNow = await step("列活着的子智能体", () => enumerateLiveSubagents(ctx, sessionId));
					if (Array.isArray(liveNow)) lastLive = liveNow;
					// 压缩链固定一步：写轴（清洗→判齐→不齐才叫醒→等写完）。必须在 sessionCompact 之前。
					// 2026-12-11 01:20（龙娘裁定）：提前触发与 force **共用同一份执行计划**——
					// 不再因为「请求已封存」跳过写轴链。四样是准备链现做出来的，不是先封后做的；
					// 旧封存分支把步骤截断，正是「提前压缩卡死在材料校验」的根源。
					const axisOutcome = await step("写轴", () =>
						ensureAxisBeforeCompact(ctx, agent, cwdNow, sessionId, measureNow(ctx, agent), docPath, state, warn),
					);
					// 2026-11-14：写轴之后、原文之前——把模型手写的针单落进柜。
					// 针单（state\针单.jsonl）是模型在写轴那一行时顺手写的坐标；投递只是替人搬最后一趟，
					// 这一步只把坐标落成针。绝不允许挡压缩：整段包在 step() 里，外面一行会抛的都不写。
					await step("落针", () => {
						// 2026-12-11 01:20（龙娘裁定）：撤销「已封存跳过落针」。那条补丁是旧封存语义下的
						// 自保，属于「host 为了封存而跳过正常材料执行」——正是这次要省掉的一类。
						// 提前触发与 force 一样，落针每次都真跑；针单被更新不再是「快照被自己打脏」，
						// 因为封存已经退出强制门槛，SHA 只作取证字段。
						if (typeof cwdNow !== "string" || cwdNow === "") return null;
						const run = swCall(cwdNow, ["落针", "--单", "--建格"], { timeout: 60_000 });
						const out = String(run.stdout ?? "").trim();
						const err = String(run.stderr ?? "").trim();
						const line = (out.split("\n")[0] || err.split("\n")[0] || `退 ${run.status}`).trim();
						warn(`落针：${line}`);
						return { status: run.status, out, err };
					});
					// 原文先落：压缩就是把原文换掉，主轴必须在压缩前写下来（木木的老规矩）
					await step("落原文", () =>
						ensureOriginSegment(cwdNow, sessionId, "压缩段", docPath, measureNow(ctx, agent), inject, docPath, state),
					);
					// 压缩也是段界：核三样 + 在 接力.md 顶部标一块（以前压缩这条路压根不动接力）
					triple = await step("核三样", () =>
						probeTriple(cwdNow, axisOutcome, new Date(handoverArmedAt).getTime(), sessionId, {
							cutPages: true,
						}),
					);
					// 压缩也是段界：核三样 + 在 接力.md 顶部标一块（以前压缩这条路压根不动接力）
					// 第 18 轮（整链夹局抓到的）：请求已封存时**不许写这一块**——封存时记的是 接力.md
					// 那一刻的 sha，程序自己再往这份文件里插一块，压前复核就必然判「材料变过」、
					// 这一趟永远压不成。封存那条路上，模型那块本来就写在段界上，程序块是多余的。
					relayPath = await step("标接力段界", () =>
						已封存
							? null
							: noteRelayAtBoundary(cwdNow, sessionId, docPath, measureNow(ctx, agent), triple, "压缩交接", docPath, state, inject),
					);
					// 文档最后写：它是压缩落地那一刻最该准的一份
					// 答问优先：压缩路的文档第一块也是那句原话（不生成注入块，只是这块）；
					// 摘不到就写「原话没取到（原因）」，不静默省。压完同一个壳打开文档就看到这一块。
					const woodNow = cwdNow === null ? { ok: false, why: "没有工作区路径，摘不到会话日志" } : lastWoodLine(cwdNow, sessionId);
					answerNow = renderAnswerDocSection(
						woodNow && woodNow.ok === true ? woodNow : null,
						woodNow && woodNow.ok === true ? "" : (woodNow?.why ?? "原因不明"),
					);
					// 压缩前强制刷钟索引：把这一段落在窗口里的拍全拍出来、**每条带天**，塞进文档。
					// 只在前置里刷一次（重算一壳的账要十几秒）；attempt 循环里复用这一份——
					// 那里每几秒就要压一次，塞一个十几秒的子进程会把空闲窗口让过去（见下面 21:10 那条）。
					clockNow = await step("刷钟拍", () => clockTickSection(cwdNow, sessionId));
					const docWritten = await step("写交接文档", () =>
						writeHandoverDoc(docPath, sessionId, backupId, measureNow(ctx, agent), lastLive, inject, triple, answerNow, clockNow),
					);
					if (typeof docWritten === "string" && docWritten !== "") docFile = docWritten;
					// 放行闸：轴、接力没写齐就不压（缺一次挡一次；同一段挡满三次硬放行并记账；原文页压后切，不计这一关）
					let gate;
					try {
						gate = gateVerdict(sessionId, "压缩", triple, relayPath !== null, new Date(handoverArmedAt).getTime(), warn);
					} catch (error) {
						// 闸崩了绝不静默放行（以前这里就是 `catch {}` 之后 pass 停在 true）。
						// 走同一条重试账：挡一次，第二次硬放行——不通过，也不卡死。
						try {
							gate = degradedGate(sessionId, "压缩", triple, new Date(handoverArmedAt).getTime(), warn, error);
						} catch (inner) {
							// 连兜底都崩了：闸这套机制本身坏了。这里放行（死挡会把上下文顶到溢出，
							// 那是比缺一样更坏的结果），但把话喊出来，不许静默。
							try {
								warn(`放行闸：兜底判决也崩了（${inner?.message ?? inner}）——这一次放行，轴、接力可能一样都没核`);
							} catch {
								/* 连日志都喊不出来，只剩放行 */
							}
							// 兜底崩了也要留欠账（21:36 复审：以前这个放行对象没有 forced，
							// 于是「闸自崩后放行」这一类最该查的事反倒不记账）。
							gate = { pass: true, missing: [], degraded: "failed", forced: true, n: null };
						}
					}
					// 手动挡（2026-12-04）：木木说「提前压缩」＝把回弹开关拨到手动挡，这一段由二夏
					// 把四样交齐再压。四样读回不过就**不调 sessionCompact、不落 passthrough 债**，
					// 退回等他补；没有请求（默认水位那条路）照旧缺样照压＋记账——那条路停不起。
					// 洞2/B（第 5 轮外审）：最初认领的凭据不可变。这里**不再重读覆盖**——
					// 只做一致性校验：号／版本／目标绝对起／完整壳，四样任一变了就停。
					// 原来这里把 manualReq 换成一个新对象，后面的版本比较只跟新对象比，证明不了整段没换过请求。
					const 现请求 = 读交接请求(cwdNow);
					if (manualReq !== null) {
						if (
							现请求 === null ||
							现请求.requestId !== manualReq.requestId ||
							(现请求.版本 ?? 0) !== (manualReq.版本 ?? 0) ||
							Number(现请求.目标起点毫秒 ?? 0) !== Number(manualReq.目标起点毫秒 ?? 0) ||
							String(现请求.会话 ?? "") !== String(sessionId)
						) {
							记尝试(cwdNow, {
								requestId: manualReq.requestId ?? null,
								会话: sessionId,
								阶段: "前置不过",
								缺: "请求在准备期间被换过",
							});
							warn(
								`提前压缩：请求在准备期间被换过（盘上号 ${现请求?.requestId} / 版本 ${现请求?.版本} / 会话 ${现请求?.会话}），这一趟不压`,
							);
							return {
								ok: false,
								blocked: true,
								reason: "交接请求在准备期间被换过（号/版本/目标起/会话不一致），这一趟不压",
							};
						}
					}
					if (manualReq !== null) {
						// 四样＝轴、接力（gate 判）＋ 任务清单、针单（这里补查）。任一不过都不压。
						// 2026-12-11 01:20（龙娘裁定）：手动补查**不再当拒绝闸**。材料由 prepare 现做，
						// 缺项按 force 那条既定策略走——欠账照压、如实记账；不在这里加
						// 「缺针单就必须拒绝压缩」的新闸，也不假装材料全齐。
						const 手动缺 = 手动补查(cwdNow, manualReq?.目标段?.天);
						if (手动缺.length > 0) {
							// 2026-12-11 01:37（龙娘 A 轮裁定）：缺项不能只 warn 然后嘴上说「已记欠账」，
							// 必须在**这一条命令自己的账**里真留一笔。用尝试账，阶段写「材料」，不另开账本。
							记尝试(cwdNow, {
								requestId: manualReq.requestId ?? null,
								会话: sessionId,
								阶段: "材料",
								缺: 手动缺.join("、"),
								手动挡: true,
							});
							warn(`手动挡：材料先缺 ${手动缺.join("、")}——按欠账照压（prepare 会现写，缺什么记什么）`);
						}
						// 2026-12-11 01:24（龙娘裁定，真机验到这一步）：放行闸的缺项在提前这条路上
						// 一律按 force 的既定策略处理——下面 `if (!gate.pass)` 那一支会
						// 「缺口照记、这一格不设卡、照压」。这里不再拿缺项拒绝压缩，也不退回「准备中」
						// 等人补：材料本来就是 prepare 现做出来的，缺什么记什么账，不假装材料全齐。
					}
					if (!gate.pass) {
						// 「这是第几次」必须落在纸面上（2026-11-06 22:48 木木：这条要写进程序，不是写进文档）。
						// 以前被挡这件事只在内存 Map 和宿主日志里，换壳/重启之后新的一趟看不出挡过——
						// 于是它照着第一次的样子再走一遍，撞同一面墙。这里按「日期|会话号|段起点」记一行 block，
						// 键跟轴那条叫醒账一致，叫醒时就能算出这一段已经被挡过几次。
						const segKey =
							typeof triple?.segmentStart === "string" && triple.segmentStart !== ""
								? 段账本键(sessionId, { 起: triple.segmentStart }, Date.now())
								: null;
						// kind 与 why 也记上：压缩路和换壳路共用同一个段键，不记来源的话，
						// 事后数「这个段缺了几次」会把两条路混着数；占位型失败往往没有「缺哪样」，
						// 只有程序那句 why，不记的话叫醒话术里「上一次缺的是 X」是空的
						// （2026-11-06 23:25 智谱复审第 13、14 条）。
						if (segKey !== null)
							journalAppend(cwdNow, {
								item: "block",
								key: segKey,
								kind: "压缩",
								sessionId,
								n: gate.n ?? null,
								missing: gate.missing,
								why: typeof gate.why === "string" ? gate.why.slice(0, 240) : null,
							});
						// 2026-11-06 22:55 木木定的形状：防脏的检查放写侧，「走」这一格只记账、不设卡。
						// 挡在这一格的代价不是「多等 45 秒」，是把一趟的开销乘三——每次醒来都要重读上下文、
						// 重写那三笔账，吃的是额度；而它防的只是「主轴被写花」，那是写完以后的事，在后面。
						// 所以这里照压，缺什么照记：账进 state\闸欠账.jsonl 与交接文档头，由下一个我来看。
						warn(`放行闸：这一段还缺 ${gate.missing.join("、") || "（没报缺哪样）"}——这一格不设卡，照压；缺什么已记账`);
						lastGateDebt = noteGateDebt(cwdNow, sessionId, "压缩", { ...gate, forced: true, passthrough: true }, triple);
					} else {
						// 干净放行也要动这一格：欠账是「这一趟欠着」的记录，这一趟补齐了就得清掉，
						// 不然上一轮那笔已经还掉的债会被贴进文档头，下一个我以为这一段还欠着
						// （2026-11-06 23:26 WB 复审 A3：clean pass 返回 null 时 lastGateDebt 不清）。
						lastGateDebt = noteGateDebt(cwdNow, sessionId, "压缩", gate, triple);
					}
					return { ok: true };
				};
				const attempt = async () => {
					if (finished || attempting || preparing) return;
					attempting = true;
					attempts += 1;
					代际 += 1;
					const 我的代际 = 代际;
					if (timer !== null) {
						clearTimeout(timer);
						timer = null;
					}
					recordHandover(sessionId, { phase: "compacting", source, attempt: attempts, at: Date.now() });
					// 2026-11-06 21:10 根因修复（木木：先把压缩这事解决掉）：
					// 以前每次 attempt 都把「轴 / 原文 / 三样+切页 / 接力 / 文档 / 闸」重跑一遍——
					// 叫醒模型写轴最多等 180 秒、核页最多 30 秒，而这两步会把 agent 弄成 busy，
					// 压缩又只接受空闲 agent。于是前置越慢越压不上：20:41 触发，到 21:03 还停在
					// attempt 1（前置还没跑完），最后是人手动 /compact 才落地的。
					// 现在拆开：前置只做一次（反正忙的时候压不了，正好用来做前置），
					// 之后每次 attempt 只干一件事——agent 一空闲就立刻 sessionCompact。
					if (!prepared) {
						preparing = true;
						let prep;
						try {
							prep = await prepare();
						} finally {
							preparing = false;
						}
						if (!prep.ok) {
							attempting = false;
							if (prep.blocked === true) {
								state.lastHandover.set(sessionId, Date.now() - HANDOVER_COOLDOWN_MS + GATE_RETRY_MS);
								finish(false, prep.reason, true);
							} else finish(false, prep.reason);
							return;
						}
						prepared = true;
						// 前置做完再核一次同一个截止点（龙娘点的最低必要检查点之一）。
						if (已过期()) {
							finish(false, "看门狗在前置完成时已经到期（还没发起过压缩）：按待核收场，凭据照常释放");
							return;
						}
					}
					// 压缩前最后一件：刷新交接文档（纯写文件，不切页、不叫醒、不再核三样）。
					// 三样是文件级证据，压缩不改它们；文档要的是「压缩这一刻最准」，所以只刷文档。
					await step("刷新交接文档", () =>
						writeHandoverDoc(docPath, sessionId, backupId, measureNow(ctx, agent), lastLive, inject, triple, answerNow, clockNow),
					);
					// 刷新会把整份文档重写一遍，所以硬放行那行必须贴在刷新之后，否则刚贴就被冲掉
					if (lastGateDebt !== null) patchDocDebt(docFile, lastGateDebt);
					let promise;
					// 刀落之后要用的两样，趁会话头还在就取下来（Kimi 复审 P2-4：压缩兑现那一刻
					// session.header 可能已轮换/置空，那时再读就是 undefined，这一刀就白漏了）。
					const 刀cwd = agent?.session?.header?.cwd;
					const 刀会话 = sessionId;
					// 2026-12-10 宿主挂载（G 定）：每一刀压缩落定后，把「壳／天／归属天／段起／
					// 段起毫秒／摘要序号」写进 state\轴摘要引用.json（跟压迹同一张表、同一 schema）。
					// 手动挡有交接请求可读；水位自动、工具调用那两条路没有请求——段坐标从本段事实口
					// （state\轴-本段.json，到点那一下写的）取。取不到只喊一声、绝不挡压缩：
					// 引用是压后补的账，不是压缩的前置。
					const 刀段请求 = (() => {
						if (manualReq !== null) return manualReq;
						try {
							const 段 = axisRelaySegment(刀cwd, 刀会话);
							if (段 === null) {
								warn("压后引用：本段坐标读不出来（state\\轴-本段.json 不在或属别的会话）——这一刀不写引用，留给压迹补");
								return null;
							}
							return {
								requestId: null,
								目标段: { 天: 段.day, 段: 时刻时分秒(段.起毫) },
								目标起点毫秒: 段.起毫,
							};
						} catch (error) {
							try {
								warn(`压后引用：本段坐标读崩了（${error?.message ?? error}）——这一刀不写引用，留给压迹补`);
							} catch {
								/* 连日志都喊不出来，也不能挡压缩 */
							}
							return null;
						}
					})();
					// 2026-12-04（夏沫核出的现成通道）：压缩命令把 invocation.commandId 原样当
					// sourceCommandId 写进 lifecycle，成功的 handler 还会回一个 summarySeq 当
					// sourceEventSeq。所以每趟给一个**唯一** commandId，事后就能靠它对上日志里
					// 那一条，不用等宿主给 start 加字段。
					// 洞3（外审）：唯一必须在**每次实际调用**里生成——原来 `commandId ?? 生成式`
					// 被所有入口传进来的固定 id 遮住，同一调用重试两趟编号一样。调用方给的 id
					// 只当父触发引用存下来，不参与日志配对。
					const 父触发 = commandId ?? null;
					const 命令 = `switchman-${source}-${sessionId}-a${attempts}-${randomUUID()}`;
					// 洞2（外审）：准备到实际调用之间，请求不许被换掉；换号或换版本就不压，
					// 否则可能拿着 A 段的材料去压 B 段。
					if (manualReq !== null) {
						const 现请求 = 读交接请求(刀cwd);
						if (
							现请求 === null ||
							现请求.requestId !== manualReq.requestId ||
							(现请求.版本 ?? 0) !== (manualReq.版本 ?? 0)
						) {
							attempting = false;
							warn(`提前压缩：请求在准备到调压缩之间被换过（盘上号 ${现请求?.requestId} / 版本 ${现请求?.版本}），这一趟不压`);
							finish(false, "交接请求在准备期间被换过（号或版本不一致），这一趟不压");
							return;
						}
						// 洞1 补齐（第 5 轮）：封存通过之后磁盘再变，也要在真正调压缩前发现。
						// 2026-12-11 01:25（龙娘裁定）：这一步退成**取证**，不再是强制门槛——
						// 新式凭据（用户触发）根本没有「已补快照」，四样由 prepare 现做。
						// 没有已补记录就是「不适用」，不许拿「没有已补记录」去拦提前压缩。
						// 2026-12-11 01:35（龙娘裁定）：业务契约按**显式模式**字段选，不许靠
						// 「已补是不是空对象」来猜。模式缺失或坏类型一律按「封存」处理（从严），
						// 不自动洗成新模式。提前模式下 prepare 会合法更新自己的产物，
						// sha 差异只留证，不作调用拒绝闸；封存模式照旧逐项复核。
						const 模式字 = String(现请求?.模式 ?? "封存");
						const 是封存模式 = 模式字 !== "提前";
						const 已补表 = 现请求?.已补;
						const 有已补 =
							已补表 !== null && typeof 已补表 === "object" && Object.keys(已补表).length > 0;
						let 快照坏 = null;
						if (是封存模式) {
							快照坏 = 有已补 ? 复核已补快照(现请求, 刀cwd) : null;
						} else if (有已补) {
							warn("提前模式：已补快照与盘上不一致只作取证，不拦这一刀（prepare 会合法更新针单/轴）");
						}
						if (快照坏 !== null) {
							attempting = false;
							warn(`提前压缩：已补材料复核不过，这一趟不压：${快照坏}`);
							finish(false, `已补材料复核不过，这一趟不压：${快照坏}`);
							return;
						}
						// 第 8 轮外审：prepare 入口只问过一次，中间还有多个 await/IO，期间外部刀仍可能跨过。
						// 实际调用前、同一认领版本下，再问一次新鲜事实（查询时刻=现在）。
						const 再查 = 目标仍开(刀cwd, sessionId, manualReq.目标起点毫秒);
						if (再查.开 !== true) {
							attempting = false;
							finish(false, `外部刀在准备期间跨过目标，这一趟不压：${再查.因}`);
							return;
						}
					}
					if (manualReq !== null) {
						// 「压缩中」是重压的闸：写不进去就不许调压缩（否则重启后看不出这一刀在途，
						// 下一次进来看见「待压缩」就会再压一刀）。第 18 轮：走比较发布。
						const 在途 = 发布交接请求(刀cwd, { 状态: "压缩中", 压缩起于: Date.now() }, manualReq.requestId ?? null, 请求版本);
						if (在途.ok !== true) {
							attempting = false;
							// 2026-12-11 01:50：这一条原来**什么都不记**就 return，事后完全查不到
							// 这一刀停在哪（真机 H5 红了两轮就是因为它）。停是对的——状态没写成
							// 「压缩中」就等于盘上没有在途标记，重启后会再压一刀；但停得要有痕迹。
							记尝试(刀cwd, {
								requestId: manualReq.requestId ?? null,
								路: source,
								会话: sessionId,
								阶段: "调压缩前复核",
								调用结果: "不过",
								原因: `「压缩中」没写进去（${在途.类}：${在途.错}），这一趟不压`,
								命令,
							});
							finish(false, `「压缩中」没写进去（${在途.类}：${在途.错}），这一趟不压`);
							return;
						}
						请求版本 = 在途.版本;
						// 落一笔「我要压了」再压：重启之后要靠这几行把这一刀接回来。
						记尝试(刀cwd, {
							requestId: manualReq.requestId ?? null,
							父触发,
							会话: sessionId,
							阶段: "调压缩",
							调用结果: "在途",
							命令: 命令,
							目标段: manualReq.目标段 ?? null,
						});
					}
					// 2026-12-10：默认水位那条路以前一笔不留——22:14 那一刀静默停在「调压缩」这一格，
					// 账上、日志里都查不出它到底调没调过。现在这条路也记一行。
					if (manualReq === null) {
						记尝试(刀cwd, {
							requestId: null,
							路: source,
							父触发,
							会话: sessionId,
							阶段: "调压缩",
							调用结果: "在途",
							命令,
							目标段: 刀段请求?.目标段 ?? null,
						});
					}
					// 2026-12-10（龙娘第二轮 B）：目标在第一次认定后**冻结**，实际调用前再问一次新鲜本段事实口。
					// 以前每个 attempt 都重读 轴-本段.json，外部刀插进来就会把新段当成本趟目标。
					const 严格毫秒 = (v) => (typeof v === "number" && Number.isSafeInteger(v) && v > 0 ? v : null);
					if (交接凭据 !== undefined) {
						if (交接凭据.冻结目标起毫 === null) {
							交接凭据.冻结天 = typeof 刀段请求?.目标段?.天 === "string" ? 刀段请求.目标段.天 : null;
							交接凭据.冻结目标起毫 = 严格毫秒(刀段请求?.目标起点毫秒);
						}
						交接凭据.命令 = 命令;
						交接凭据.状态 = "在途";
					}
					const 冻结起毫 = 交接凭据?.冻结目标起毫 ?? null;
					if (冻结起毫 === null) {
						attempting = false;
						finish(false, "调压缩前复核不过：这一趟的冻结目标起毫取不到（不是正整数毫秒）——不压，先修本段事实口");
						return;
					}
					const 现段 = (() => {
						try {
							return axisRelaySegment(刀cwd, 刀会话);
						} catch {
							return null;
						}
					})();
					const 现起 = 严格毫秒(现段?.起毫);
					const 天同 = 交接凭据?.冻结天 === null || 交接凭据?.冻结天 === undefined
						? true
						: 现段?.day === 交接凭据.冻结天;
					if (现段 === null || 现起 === null || 现起 !== 冻结起毫 || !天同) {
						attempting = false;
						记尝试(刀cwd, {
							requestId: manualReq?.requestId ?? null,
							路: source,
							会话: sessionId,
							阶段: "调压缩前复核",
							调用结果: "不过",
							原因: `冻结起毫 ${String(冻结起毫)} / 现段 ${String(现段?.day)} ${String(现段?.起毫)}`,
							命令,
						});
						finish(false, "调压缩前复核不过：本段事实口读不到／换了段／不再与冻结目标同一正整数毫秒起——按待核收场，不压");
						return;
					}
					// 2026-12-11 00:45（龙娘）：不要自己在调用点截短。身份统一在 目标仍开 里规范化：
					// 只剥一次 `session-`、保留完整 UUID，两边按同一规范全等比较；短号不作权威。
					const 仍开 = 目标仍开(刀cwd, sessionId, 冻结起毫);
					if (仍开?.开 !== true) {
						attempting = false;
						记尝试(刀cwd, {
							requestId: manualReq?.requestId ?? null,
							路: source,
							会话: sessionId,
							阶段: "调压缩前复核",
							调用结果: "不过",
							原因: `目标仍开=${仍开?.开 === true}：${String(仍开?.因 ?? "没有原因").slice(0, 160)}`,
							命令,
						});
						finish(false, `调压缩前复核不过：${仍开?.因 ?? "目标已跨界或读不出来"}——不压`);
						return;
					}
					// 2026-12-10（龙娘第二轮）：看门狗可能在前置/复核的 await 期间到点。等回来以后
					// 必须再核一遍：这一趟还算数吗？凭据还是自己的吗？不然外层已经报超时，
					// 旧的前置回来又发起一刀——那是最难查的双压。
					if (finished || 已过期()) {
						warn("调压缩前发现这一趟已经收场或已过期（看门狗在前置期间到点）——不再发起压缩，按待核交给对账");
						return;
					}
					{
						const 我凭据 = state.inflight.get(sessionId);
						if (我凭据 === undefined || 我凭据.handoverId !== 交接凭据?.handoverId) {
							warn("调压缩前发现凭据不再属于这一趟——不再发起压缩");
							return;
						}
					}
					try {
						promise = sessionCompact(agent, 命令, signal);
						promise代 = 我的代际;
						已实际调用 = true;
					} catch (error) {
						 attempting = false;
						// 2026-12-10（龙娘 5b）：同步就抛、和「命令没了」这两条以前只有「调压缩」
						// 没有「结果」这一笔，是账上的死角。补上，再收场。
						记尝试(刀cwd, {
							requestId: manualReq?.requestId ?? null,
							路: source,
							会话: sessionId,
							阶段: "结果",
							调用结果: "调压缩同步就抛",
							原因: String(error?.message ?? error).slice(0, 200),
							命令,
						});
						finish(false, `handover failed to start: ${error?.message ?? error}`);
						return;
					}
					if (promise === undefined) {
						attempting = false;
						记尝试(刀cwd, {
							requestId: manualReq?.requestId ?? null,
							路: source,
							会话: sessionId,
							阶段: "结果",
							调用结果: "压缩口不见了",
							命令,
						});
						finish(false, "the per-agent /compact command disappeared");
						return;
					}
					// 单刀钟（2026-12-10 龙娘复审后改的形状）：到点**只告警 + 记一笔待核**，
					// 不放锁、不碰 attempting、不 finish。
					// 她的硬反例：这个钟量的是「调用 → 整个 Promise settle」，里面含摘要生成与 flush；
					// 12-07 那次成功链 compaction/start 14:56:19.188 → end 14:58:22.351，约 123 秒。
					// 所以「90 秒没回话」既推不出「没开始压」，更推不出「没提交」——拿它当没落刀去重试，
					// 等于给串行双压开门（旧调用随后提交、新调用已被接受 = 两把刀）。
					// 超时只说明「还没回话」，所以这里只记账：真正收账由原 Promise 的回调、或重启后的对账做。
					清刀钟();
					单刀钟 = setTimeout(() => {
						// 迟到的那一代不许碰现在这一代的计时器与状态（龙娘第二轮 B 内层）。
						if (我的代际 !== 代际) return;
						单刀钟 = null;
						const 因 = `压缩调用 ${Math.round(COMPACT_SETTLE_MS / 1000)} 秒还没回话：仍在途、按待核挂着，不放锁、不重试（超时不等于取消，也不等于没提交）`;
						try {
							warn(因);
						} catch {
							/* 喊不出来也要记账 */
						}
						记尝试(刀cwd, {
							requestId: manualReq?.requestId ?? null,
							路: source,
							会话: sessionId,
							阶段: "超时未见回话",
							调用结果: "待核",
							命令,
							目标段: manualReq?.目标段 ?? 刀段请求?.目标段 ?? null,
						});
					}, COMPACT_SETTLE_MS);
					// A（第 7 轮外审修正）：默认待核。aborted/cancelled **绝不等于**未提交——
					// 宿主在提交与 flush 之后还会 throwIfAborted（compaction-basic 抽取版 509/513/1021），
					// 完全可能先提交再返回取消。no safe / no useful 也不是结构事实。
					// 所以：可重试集合先清空，宁可不重试也不重压一刀；只有拿到「已核版本的 busy 整句」、
					// 且配上绑定日志核对之后，才允许把那一条加回白名单。不许 substring 猜。
					// 2026-12-10 晚（龙娘复审第五点 + 我在现装包里的复核）：判「这一刀没发起」只能用
					// **结构 + 全等**，不许 substring。依据是现装 app.asar 里的 expectedFailure：
					//   error.code === "busy" → { kind: "error", text: "Compaction is unavailable because
					//     this process has an active compaction, or the agent is not idle." }
					// 这句是固定整句、回执里**没有 code 字段**（code 在底层的 ManualCompactionError 上，
					// 命令 handler 把它翻成这句话就丢了）。所以：
					//   ① 只看**原始回执**（不是 runHandover 外层加了前缀的 reason）；
					//   ② 必须 kind === "error" 且 text 全等这一整句；
					//   ③ 别的一律不当「没发起」——她用探针证明过
					//      「commit completed; diagnostic: the agent is not idle」这种叙述已提交的句子，
					//      拿片段匹配就会被认成忙、于是重试 → 可能压第二刀。
					// 记待：哪天官方能力口把真实 code=busy 交出来，再改结构判，不自己造字段。
					const 官方busy整句 =
						"Compaction is unavailable because this process has an active compaction, or the agent is not idle.";
					const 明确未发起 = (失败回执) => {
						if (失败回执 === null || typeof 失败回执 !== "object") return false;
						if (失败回执.kind !== "error") return false;
						return String(失败回执.text ?? "").trim() === 官方busy整句;
					};
					// 「这一刀真落了」的凭据：官方成功回执里只有这三样能证明生了摘要/落了刀。
					// 第 18 轮复审反例1：`No compactable history yet.` 也是 kind:success，但三样都没有——
					// 那时点，没有可压历史，什么也没发生。
					const 落刀证据 = (回执) => {
						if (回执 === null || typeof 回执 !== "object") return false;
						// 每个字段各自校验结构：序号必须正整数（或纯数字串），刀号必须像个 id。
						// 任意非空字符串不算证据（第 19 轮复审：不能拿一句错话当落刀凭据）。
						for (const 键 of ["summarySeq", "sourceEventSeq"]) {
							const v = 回执[键];
							if (typeof v === "number" && Number.isSafeInteger(v) && v > 0) return true;
							if (typeof v === "string" && /^\d+$/u.test(v.trim()) && Number(v) > 0) return true;
						}
						const cid = 回执.compactionId;
						if (typeof cid === "string" && /^[A-Za-z0-9_-]{4,}$/u.test(cid.trim())) return true;
						return false;
					};
					// 「没有可压历史」是官方 handler 的**一句确定话**，别的成功回执都不许走这条。
					const 已核无历史文案 = "No compactable history yet.";
					const settleAttempt = (ok, reason, 回执 = null, 失败回执 = null, 代 = null) => {
						// 2026-12-10（龙娘第二轮 B 内层）：迟到的回执只入账，不结算、不清别人的计时器、不排重试。
						// 2026-12-10（龙娘第二轮 1）：`finished` 也算迟到——看门狗已经按失败收场以后
						// 才回来的回执，只能是「迟到」，不能当当前这一代去结算（finish 本身已无效）。
						const 是当前代 = !finished && (代 === null || 代 === undefined || 代 === 代际);
						if (是当前代) {
							attempting = false;
							清刀钟();
						}
						const 有刀 = 落刀证据(回执);
						const 空刀 = ok && !有刀 && typeof 回执?.text === "string" && 回执.text.trim() === 已核无历史文案;
						// 缺字段只是「证据不足」，不是「没有历史」：一律待核，既不结、也不重压。
						const 证据不足 = ok && !有刀 && !空刀;
						// 只有「原始回执是官方 busy 整句」才归「明确没发起」；别的失败全按待核。
						const 可重试 = !ok && 明确未发起(失败回执);
						const 待核 = (!ok && !可重试) || 证据不足;
						// 2026-12-11（龙娘裁定）：冷却按结果处理。明确未发起（官方 busy 整句）只给
						// 30 秒短退避，不套十分钟冷却，也不拿它当「可以再压一刀」的许可；
						// 真落了刀才回到长冷却（长冷却由 lastHandover 那一边管）。未确认一律待核，
						// 凭据留着由 尝试账 与 reconcile 接手，这里不动。
						if (可重试) state.退避到.set(sessionId, Date.now() + 30_000);
						else if (有刀) state.退避到.delete(sessionId);
						// 2026-12-10：结果这一笔三条路都落（默认水位那条路以前完全不记账，
						// 于是「这一刀为什么没落」事后没有任何一行可查）。
						记尝试(刀cwd, {
							requestId: manualReq?.requestId ?? null,
							路: source,
							会话: sessionId,
							阶段: "结果",
							调用结果: 空刀 ? "空刀" : ok ? "成功" : (待核 ? "待核" : "失败"),
							原因: ok ? null : String(reason ?? "").slice(0, 200),
							命令,
							回执: 回执,
						});
						if (manualReq !== null) {
							// 结果也走比较发布：期间若请求被别人换过（版本对不上），这一笔不落——
							// 旧回调只结自己那趟，绝不把 A 段的结果写进 B 段的请求。
							const 结 = 发布交接请求(刀cwd, 空刀
								? { 状态: "已结", 结果: "官方明确回「没有可压历史」：未落刀，不算交接完成", 结论: "空刀" }
								: (有刀
									? { 状态: "已调用成功", 结果: "调用成功，等日志配对" }
									: (ok
										? {
											状态: "待核",
											结果: `回执缺摘要/刀号，证不了落刀也不当没有历史：${String(回执?.text ?? "").slice(0, 120)}`,
											回执: 回执,
											}
										: (待核
											? { 状态: "待核", 结果: `失败但可能已提交，不重压：${String(reason ?? "").slice(0, 120)}` }
											: { 状态: "待压缩", 结果: `调用失败：${String(reason ?? "").slice(0, 120)}` }))),
								manualReq.requestId ?? null,
								请求版本);
							if (结.ok === true) 请求版本 = 结.版本;
							else warn(`交接请求结果没写进去（${结.类}：${结.错}）——请求停在上一态，重启后由「核」裁决`);
						}
						// 第 21 轮 + 2026-12-10：刀真落了就把「压的是哪一段、摘要坐标是什么」存下来，
						// 下一轮开门重新查正本轴用。**三条路都写**（手动挡 / 水位自动 / 工具调用）——
						// 以前这行挂在 `manualReq !== null` 里，DSH 自己压的那一刀永远没有引用，
						// 探测器和门二都拿不到摘要序号。写不进去只喊一声，绝不挡压缩。
						if (有刀 && 刀段请求 !== null) {
							try {
								记轴摘要引用(刀cwd, sessionId, 刀段请求, 命令, 回执);
							} catch (error) {
								try {
									warn(`压后引用没写下来（不影响压缩）：${error?.message ?? error}`);
								} catch {
									/* 连日志都喊不出来，不挡压缩 */
								}
							}
						}
						if (!是当前代) {
							try {
								warn(
									`收到第 ${String(代)} 代的迟到回执（现在是第 ${代际} 代）：已按原命令入账（含压后引用），但不结算当前这一趟`,
								);
							} catch {
								/* 喊不出来也要把账留下 */
							}
							return "late";
						}
						if (空刀) {
							// 没有可压历史：这一趟什么也没发生。不切页、不入箱、不发「交接完成」的续接。
							finish(false, "没有可压历史（未落刀）——不算交接完成", true);
							return "noop";
						}
						if (ok && 有刀) {
							finish(true);
							return "submitted";
						}
						if (ok) {
							// 成功但缺证据：不结、不重压、不进后置链，交给人/对账。
							finish(false, "回执缺摘要/刀号，落刀未证实——按待核处理，不结也不重压", true);
							return "uncertain";
						}
						// 2026-12-10（龙娘第 4 点）：只有**严格确认是官方 busy 拒绝**才重试，而且重试前
						// 必须新鲜复核目标没换——否则是拿 A 段的材料去压 B 段。目标换了就不重压，转对账。
						if (可重试) {
							const 目标没换 = (() => {
								try {
									if (manualReq !== null) {
										const 现 = 读交接请求(刀cwd);
										if (现 === null || 现.requestId !== manualReq.requestId) return false;
										return Number(现.目标起点毫秒 ?? 0) === Number(manualReq.目标起点毫秒 ?? 0);
									}
									const 段 = axisRelaySegment(刀cwd, 刀会话);
									if (段 === null) return false;
									return Number(段.起毫) === Number(刀段请求?.目标起点毫秒 ?? -1);
								} catch {
									return false;
								}
							})();
							if (!目标没换) {
								记尝试(刀cwd, {
									requestId: manualReq?.requestId ?? null,
									路: source,
									会话: sessionId,
									阶段: "重试前复核",
									调用结果: "目标已换",
									命令,
								});
								finish(false, "上一次是官方 busy 拒绝，但重试前复核发现目标段已被换过——不重压，转对账");
								return "uncertain";
							}
							if (attempts <= delays.length * 6) {
								timer = setTimeout(attempt, 撞忙重试毫秒);
								return "failed";
							}
							finish(false, `官方 busy 拒绝已连续 ${attempts} 次，不再重试（对账接手）`);
							return "uncertain";
						}
						finish(false, String(reason));
						return 待核 ? "uncertain" : "failed";
					};
					promise.then(
						async (value) => {
							if (value !== null && typeof value === "object" && value.kind === "error") {
								// 2026-12-10（龙娘 2）：原始回执整份传下去——判「没发起」要的是
								// value.kind 与 value.text 的原样，不是外层拼过的 reason。
								settleAttempt(false, value.text ?? "compact returned an error result", null, value, promise代);
								return;
							}
							// 刀落了：这一段到这里闭合，页得当场切出来（木木 2026-11-26：切页跟着刀走）。
							// 只在这条**已证实提交**的分支上叫：空刀、证据不足都不许进后置链
							// （第 19 轮复审：空刀以前照样切页入箱，因为这里没看处置）。
							const 处置 = settleAttempt(true, null, 取回执(value), null, promise代);
							// 2026-12-10（龙娘第二轮 1）：迟到成功要走同一条后置链——看门狗可能已经
							// 按失败收场，但那一刀真的落了，引用/切页/语料/续接一样都不许丢。
							const 迟到 = 处置 === "late";
							if (处置 !== "submitted" && !迟到) return;
							// 第 21 轮：交接文档也带一份「轴 / 摘要」引用——注入块是一条路，
							// 文档是另一条路，两边都有才不会只靠记性（龙娘：别只写交接纸靠记性）。
							try {
								const 引 = 读轴引用(刀cwd, 刀会话);
								if (docFile !== null && 引 !== null) {
									appendFileSync(
										docFile,
										[
											``,
											`## 轴 / 摘要（压后引用）`,
											``,
											`- 本段：${引.天} ${引.段起}（request ${String(引.requestId ?? "").slice(0, 8)}）`,
											`- 摘要：${引.摘要?.compactionId ?? "?"} / seq ${引.摘要?.summarySeq ?? "?"}`,
											`- 下一轮开门先查正本轴有没有这一段（草稿不算）；有就拿摘要当参照复核大件（轴是大目录、摘要是小目录，小事件不追），没有先按既有入口补。`,
											``,
										].join("\n"),
										"utf8",
									);
								}
							} catch (error) {
								warn(`交接文档里补轴引用没成：${error?.message ?? error}`);
							}
							try {
								压后总线.emit("切页跟刀", { cwd: 刀cwd, sessionId: 刀会话 });
							} catch (e) {
								try {
									warn(`切页跟刀没叫起来（不影响交接）：${e?.message ?? e}`);
								} catch {
									/* 连 warn 都抛，就没地方可记了；这里绝不往外抛 */
								}
							}
							// 同一口气里再挂一件：补语料（木木 2026-11-27 21:23 的暂存箱口径）。
							// 机械的当场做，重活留日审；跟切页并列、各管各的锁，谁也不等谁。
							try {
								压后总线.emit("语料跟刀", { cwd: 刀cwd, sessionId: 刀会话 });
							} catch (e) {
								try {
									warn(`语料跟刀没叫起来（不影响交接）：${e?.message ?? e}`);
								} catch {
									/* 同上，绝不往外抛 */
								}
							}
							// 迟到成功：续接参数得自己算——正常成功路径的 live/appeared 是两个 const，在下面才声明，
							// 走到这里它们还在暂时性死区，引用就是 ReferenceError（龙娘 2026-12-10 逮到的真阻断：
							// catch 一吞，还照样写「已补」并删凭据，等于假成功）。
							if (迟到) {
								let 续接结果 = "已调用";
								let 续接错 = null;
								// 2026-12-10（龙娘）：参数采集也在恢复处置里——枚举一抛错，
								// 以前会直接打到派生 Promise 的 warn，绕过欠账与凭据处理。
								let 迟到live = [];
								let 迟到appeared = [];
								try {
									迟到live = await enumerateLiveSubagents(ctx, sessionId);
									const 已知 = new Set([...lastLive.map((c) => c.id), backupId ?? ""]);
									迟到appeared = 迟到live.filter((c) => !已知.has(c.id));
								} catch (e) {
									续接结果 = "失败";
									续接错 = `枚举活动子会话时抛错：${String(e?.message ?? e).slice(0, 180)}`;
									迟到live = [];
									迟到appeared = [];
								}
								try {
									if (续接结果 !== "失败") {
										const 续 = await armContinuation(agent, backupId, docFile, 迟到live, 迟到appeared, inject);
										if (续?.ok !== true) {
											续接结果 = "失败";
											续接错 = 续?.why ?? "armContinuation 没有回 ok（不可判，按失败）";
										}
									}
								} catch (e) {
									续接结果 = "失败";
									续接错 = String(e?.message ?? e).slice(0, 200);
								}
								记尝试(刀cwd, {
									requestId: manualReq?.requestId ?? null,
									路: source,
									会话: sessionId,
									阶段: 续接结果 === "失败" ? "迟到恢复欠账" : "迟到收账",
									调用结果:
										续接结果 === "失败"
											? "续接失败，留恢复欠账（不假装补完）"
											: "后置已触发、续接已调用",
									原因: 续接错,
									命令,
									目标段: 刀段请求?.目标段 ?? null,
								});
								if (续接结果 === "失败") {
									warn(`迟到成功但续接失败（已记恢复欠账，不假装补完）：${续接错}`);
								} else {
									warn("迟到成功：后置已触发、续接已调用（同一命令只做一次）");
								}
								// 占用按这条命令结清：底层已 settle、刀已落，凭据不该再占着。
								const 现凭据 = state.inflight.get(sessionId);
								if (该删交接凭据(现凭据, 交接凭据?.handoverId, false)) {
									未决 = false;
									state.inflight.delete(sessionId);
								}
							}
						},
						(error) => settleAttempt(false, error?.message ?? String(error), null, null, promise代),
					).catch((error) => {
						// 2026-12-10（龙娘 5b）：派生的那个 Promise 也要接住——settleAttempt 内部
						// （记账/发布/后置）再抛，不能变成一个没人看的 unhandledRejection。
						try {
							warn(`收压缩结果时自己抛了（不影响已落的刀，等对账）：${error?.message ?? error}`);
						} catch {
							/* 连 warn 都抛，就没地方可记 */
						}
					});
				};
				// Promptness: the agent/status idle transition (the same event
				// the official compaction layer uses for overflow-retry
				// cleanup) attempts the moment the turn really ends; the
				// timers above stay as the backstop for missed or filtered
				// events. Status reads "idle" externally while our own
				// maintenance runs, and the `attempting` latch collapses
				// those re-entrant events.
				try {
					offStatus = ctx.on("agent/status", (payload) => {
						if (payload?.agent === agent && payload?.status === "idle") attempt();
					});
				} catch {
					/* timer-only fallback */
				}
				// Watchdog: a borrowed /compact that never settles would hold
				// the in-flight latch (and this listener) forever; 20 min is
				// far beyond any real compaction (~2 min observed) yet finite.
				watchdog = setTimeout(
					() => {
						// 只有真发起过底层调用才把凭据标「底层在途」；只在前置里卡住的，收场时照常释放。
						未决 = 已实际调用;
						if (交接凭据 !== undefined)
							交接凭据.状态 = 已实际调用
								? "待核（底层调用没 settle）"
								: "待核（未发起：前置期间到点）";
						finish(
							false,
							"handover watchdog timeout — the borrowed /compact never settled：按待核收场，在途凭据留着不放（超时不证明取消，也不证明没提交）",
						);
					},
					看门狗毫秒,
				);
				if (已过期()) {
					// 前置（备份分叉）就把预算耗光了：这一步还没发起过压缩，
					// 所以按「未发起」收场，凭据照常释放，不许再往下做前置或发起一刀。
					finish(false, "看门狗在前置阶段到点（这一趟还没发起过压缩）：按待核收场，凭据照常释放");
					return;
				}
				attempt();
			});
			if (!outcome.ok)
				return outcome.blocked === true
					? { kind: "success", text: `[SWITCHMAN:WATERMARK] 这一次没压：${outcome.reason}` }
					: {
							kind: "error",
							text: `/ctx-handover: compaction failed after backup ${backupId ?? "n/a"} — ${outcome.reason}`,
						};
			recordHandover(sessionId, { phase: "continuation", source, at: Date.now() });
			// Final enumeration right after compaction settled: anything that
			// materialized during the compaction window (the deferred-dispatch
			// race the document refresh cannot fully close) is announced in
			// the wake instruction and appended to the document.
			const live = await enumerateLiveSubagents(ctx, sessionId);
			const knownIds = new Set([...lastLive.map((child) => child.id), backupId ?? ""]);
			const appeared = live.filter((child) => !knownIds.has(child.id));
			if (docFile !== null && appeared.length > 0) {
				try {
					appendFileSync(
						docFile,
						[
							``,
							`## Materialized during the compaction window (${new Date().toISOString()})`,
							``,
							`- ${appeared.length} dispatched subagent(s) appeared after the last pre-compaction capture:`,
							...appeared.map(
								(child) =>
									`- \`${child.id}\`${child.label ? ` — ${child.label}` : ""} — ${child.state === "running" ? "RUNNING" : "PENDING"} → record ${sessionRecordPath(child.id)}`,
							),
							`- Dispatched before the handover, materialized late — this session's own work, alive. Collect their results; do NOT re-dispatch.`,
							``,
						].join("\n"),
						"utf8",
					);
				} catch {
					/* append is best-effort; the wake instruction lists them too */
				}
			}
			// 2026-12-10（龙娘第 3 点）：这条正常路的消费者也要看返回——以前直接忽略，
			// 失败了还照样说「continuation armed」。
			const 续接 = await armContinuation(agent, backupId, docFile, live, appeared, inject);
			const 续接成了 = 续接?.ok === true;
			// 2026-12-10（龙娘）：正常成功分支原来只改文案、不落账，下一步就只能从当时的提示里找。
			// 按原命令往同一本尝试账追加一笔，跟迟到路径同一个失败契约，不另立账本。
			if (!续接成了) {
				记尝试(刀cwd, {
					requestId: manualReq?.requestId ?? null,
					路: source,
					会话: sessionId,
					阶段: "续接恢复欠账",
					调用结果: "续接没发出去（正常成功分支）",
					原因: String(续接?.why ?? "没有回 ok").slice(0, 200),
					命令,
					目标段: 刀段请求?.目标段 ?? null,
				});
			}
			压后总线.emit("压后再查", { agent, sessionId, backupId, docFile, known: live });
			state.降级见过.delete(sessionId);
			const backupText = backupId ?? `n/a (${backup.reason ?? "log retains full history"})`;
			return {
				kind: "success",
				text: 续接成了
					? `[SWITCHMAN:WATERMARK] handover complete — backup ${backupText}, document ${docFile ?? "agent-created"}, compaction done, continuation called (送达未验).`
					: `[SWITCHMAN:WATERMARK] handover complete — backup ${backupText}, document ${docFile ?? "agent-created"}, compaction done, BUT continuation did not go out: ${String(续接?.why ?? "没有回 ok").slice(0, 160)}（续接欠账，需人工或后续补）`,
			};
		} catch (error) {
			return { kind: "error", text: `/ctx-handover failed: ${error?.message ?? error}` };
		} finally {
			clearHandover(sessionId);
			// 2026-12-10（龙娘第二轮 B）：compare-and-delete + 「未决不许凭超时释放」，两条同时满足才删。
			// 少了 compare：旧那趟的 finally 会把新代际的凭据删掉，等于给下一刀开门。
			// 少了未决判断：看门狗到点就把凭据撤了，底层那刀仍可能随后提交 → 串行双压。
			const 现凭据 = state.inflight.get(sessionId);
			if (现凭据 !== undefined && 现凭据.handoverId !== 交接凭据?.handoverId) {
				warn(`交接收场时发现凭据已经换成别的了（${现凭据.handoverId}）——不动别人的，只收自己那趟`);
			} else if (未决) {
				warn(
					`交接收场但凭据不撤（未决）：这一壳的新交接会被入口挡下，直到重启，或对账确认那一刀确实没落（handoverId ${交接凭据?.handoverId ?? "?"}）`,
				);
			} else if (该删交接凭据(现凭据, 交接凭据?.handoverId, 未决)) {
				state.inflight.delete(sessionId);
			}
		}
	};

	// --- 换壳交接（wmNewSessionHandover）：force 档新开一个会话接手 ---------
	// 旧会话不压缩，材料全部落到文档 + `记忆\接力.md`，新会话读着接着干；
	// 木木点左侧会话列表切过去（半自动）。任何一步失败都回落到 runHandover。

	/** 读文件；只有真的不存在（ENOENT）才当空串，其它错误照抛。
	 *  读失败当空串的话，接力.md 被占用/无权限时会被覆盖成只剩新块，整份记忆丢掉。 */
	const readTextIfAny = (path) => {
		try {
			return readFileSync(path, "utf8");
		} catch (error) {
			if (error?.code === "ENOENT") return "";
			throw error;
		}
	};

	/** 换壳前等这一壳自己写完的耐心（压到 force 档再等太久，木木会以为卡死）。 */
	const SHELL_FILL_WAIT_MS = 150_000;
	const SHELL_FILL_POLL_MS = 2_000;
	const TASK_FIELDS = [
		"goal / objective in flight",
		"completed so far",
		"in progress",
		"next steps",
		"files touched / key references",
	];

	/** 交接文档里「## Task state」五栏到底填了几栏。只认内容不认字数：
	 *  行尾有东西算填了，没有就看下面缩进的行（模型爱另起一行写）。 */
	const docTaskState = (docFile) => {
		let text = "";
		try {
			text = readTextIfAny(docFile);
		} catch {
			return { filled: [], gaps: [...TASK_FIELDS] };
		}
		const at = text.indexOf("## Task state");
		if (at < 0) return { filled: [], gaps: [...TASK_FIELDS] };
		const section = text.slice(at).split(/\n## /u)[0].split("\n");
		const filled = [];
		for (const label of TASK_FIELDS) {
			const i = section.findIndex((line) => line.startsWith(`- ${label}`));
			if (i < 0) continue;
			let has = section[i].slice(label.length + 3).replace(/[:：]/u, "").trim() !== "";
			if (!has) {
				for (let k = i + 1; k < section.length; k += 1) {
					const next = section[k].trim();
					if (next === "") continue;
					if (next.startsWith("- ")) break;
					has = true;
					break;
				}
			}
			if (has) filled.push(label);
		}
		return { filled, gaps: TASK_FIELDS.filter((label) => !filled.includes(label)) };
	};

	/** 只改交接文档头那几行「轴、接力两样」，别动这一壳刚填好的 Task state。
	 *  为什么分成两步写：骨架必须先落在磁盘上，这一壳才有地方填；但两样要等它写完才核得准。
	 *  2026-11-06：闸从四样改成三样（原文页 / 轴 / 接力）；2026-11-21：原文页压后切、不计这一关，
	 *  文档头跟着改成「轴、接力两样（原文页压后切，不计这一关）」。但盘上已经存在的旧文档写的是
	 *  旧串「- 四样（原文 / 原文页 / 轴 / 接力）」或「- 三样（原文页 / 轴 / 接力）」——这里只认新串的话
	 *  findIndex 返回 -1、静默 return false，文档头永远停在「待核」而下面自述又写新串，同一份文档自己打自己。
	 *  所以**新旧三种串都认**，写回去统一写成新串。调用处也要看返回值（:2143 一带）。 */
	const DOC_TRIPLE_OLD = "- 四样（原文 / 原文页 / 轴 / 接力）";
	const DOC_TRIPLE_THREE = "- 三样（原文页 / 轴 / 接力）";
	const DOC_TRIPLE_NEW = "- 轴、接力两样（原文页压后切，不计这一关）";
	const patchDocTriple = (docFile, triple) => {
		try {
			const rows = readTextIfAny(docFile).split("\n");
			const i = rows.findIndex(
				(line) =>
					line.startsWith(DOC_TRIPLE_NEW) ||
					line.startsWith(DOC_TRIPLE_THREE) ||
					line.startsWith(DOC_TRIPLE_OLD),
			);
			if (i < 0) return false;
			let end = i + 1;
			while (end < rows.length && rows[end].startsWith("  - ")) end += 1;
			rows.splice(
				i,
				end - i,
				`${DOC_TRIPLE_NEW}：${tripleSummary(triple)}。下面三行是程序核的磁盘事实（在不在、多大、最后改于几点）；⚠️ 轴、接力只要有一项「没写」，这一段就是欠着的，下一个壳别信这个文档，先去核那两处再说（原文页不算这一关）。`,
				`  - 原文页：${tripleLine(triple, "原文页")}`,
				`  - 轴：${tripleLine(triple, "轴")}`,
				`  - 接力：${tripleLine(triple, "接力")}`,
			);
			writeFileSync(docFile, rows.join("\n"), "utf8");
			return true;
		} catch (error) {
			warn(`轴、接力两样没写进交接文档头（不影响换壳）：${error?.message ?? error}`);
			return false;
		}
	};

	/** 把「这一段是被硬放行过去的」写进交接文档头（2026-11-06 21:42）。
	 *  为什么要落到文档里：`.dsh-switchman/state/闸欠账.jsonl` 只有写没有读，下一个壳根本不会去翻它，
	 *  账落了等于没落。文档是下一个壳唯一必读的那张纸，所以欠账得贴在轴、接力那几行下面。
	 *  为什么贴在这而不重写整块：这里只加一行，其它一个字不动；写回走 .tmp + rename，
	 *  半路死掉最多丢这一行，不会把整份交接文档弄坏。 */
	const patchDocDebt = (docFile, debt) => {
		if (typeof docFile !== "string" || docFile === "") return false;
		if (debt === null || debt === undefined) return false;
		try {
			const rows = readTextIfAny(docFile).split("\n");
			const i = rows.findIndex((line) => line.startsWith("  - 接力："));
			const why =
				Array.isArray(debt.reasons) && debt.reasons.length > 0
					? `；为什么没写：${debt.reasons
							.map((r) => `${r.item}（${String(r.why ?? "").trim() || "程序没拿到理由"}）`)
							.join("；")}`
					: "；为什么没写：程序这一趟没记下理由";
			// 文案要跟事实一致：passthrough / skip 是「这一格不设卡」，不是「挡满三次硬放行」。
			// 2026-11-06 23:26 WB 复审点过：日志和文档里留着旧文案，下次排障会被人照着读偏。
			// 2026-12-04 修：这一行原来和上面那行注释粘在一起，`const how` 被吃进注释里，
			// 运行到 3147 就 `how is not defined`——账被 catch 吞掉，硬放行的欠账一次都没贴进文档头
			// （宿主日志 12-03 08:22、21:03 各报过一次）。注释和代码必须分行。
			const how =
				debt.n === null || debt.n === undefined
					? "闸自己崩了，只能放行"
					: debt.mode === "passthrough" || debt.mode === "skip"
						? "这一格不设卡、照压（缺什么已记账）"
						: `同一段挡满 ${debt.blockMax ?? GATE_BLOCK_MAX} 次就硬放行`;
			const line = `  - ⚠️ 放行闸：这一段第 ${debt.n ?? "?"} 次核的时候缺 ${
				debt.missing.join("、") || "（没报缺哪样）"
			}——${how}，所以上面对轴、接力的判断这一段不作数，别全信${why}。`;
			if (i < 0) rows.push(line);
			else rows.splice(i + 1, 0, line);
			const tmp = `${docFile}.tmp`;
			writeFileSync(tmp, rows.join("\n"), "utf8");
			renameSync(tmp, docFile);
			return true;
		} catch (error) {
			try {
				warn(`欠账没贴进交接文档头（不影响交接，账在 state/闸欠账.jsonl 里）：${error?.message ?? error}`);
			} catch {
				// 同上：这里也不能让 warn 把交接流程带崩
			}
			return false;
		}
	};

		/** 换壳前叫**当前这一壳**（不是更早的壳）：写接力、填 Task state、把这一段的轴也写了。
	 *  2026-11-05 木木问对了：「B 壳是干什么用的？」——接力只有正在干活的壳写得出，
	 *  程序搬三行事实只能兜底。所以换壳不是「不叫醒」，是「叫醒当前这个、等它写完再退它」。
	 *  ⚠️ 叫的是**当前这一壳**，不是新壳（2026-11-06 木木专门纠过）：新壳进门还没读到这一段，
	 *  叫它写旧段就是让它编。轴那一行写进 segments 今天那个文件里，两个轴 md 一个字都不许动。 */
	const wakeShellToFill = async (agent, ctx, docPath, used) => {
		if (typeof agent?.followup !== "function") return false;
		try {
			agent.followup({
				id: `shell-fill-${Date.now()}`,
				role: "user",
				content: [
					{
						type: "text",
						text: [
							"[SWITCHMAN:SHELL] 这一壳要交班了（~" + (used ?? "?") + " tokens 到 force 档）。顺序钉死：先答上一问 → 再做自检 → 再报落点。先把到线那条作业单 ⓪ 里那句收尾发出去（对方最后那一句原话就在那儿，答不了整句也得让他知道你记着），再做下面四件事，做完就结束这一轮，别做别的、别多说话：",
							"① 在 记忆\\接力.md 顶部写这一段的接力，按那个文件里的三行模板：上一轮干了什么 / 哪儿没做完卡在哪 / 接手怎么做。标题写 `## 换壳交接 — <日期> <时:分>`。",
							`② 把 ${docPath} 里「## Task state」下面五个字段填上：目标 / 做完的 / 在做 / 下一步 / 碰过的文件。`,
							"③ 顺手把这一段的轴写了：在 `.dsh-switchman/axis-work/segments/` 今天那个文件里，最后那一行（就是这一段的起点）写全「做了什么 / 聊了什么 / 停在哪」，不要新增第二行。这就是那 1% 预留的用处——到线先把这一段写成字，再交班。⚠️ 记忆\\轴.md 和 记忆\\轴\\<日期>.md 一个字都别碰，程序 land 会铺，你动了就是串天（2026-11-06 00:31 就这么把昨天的段抄进了今天）。",
							"④ 顺手在针单 `.dsh-switchman/sandbox-v3/state/针单.jsonl` 追加一行（一行一根针，JSON 一行）：{\"天\":\"2026-11-14\",\"段\":\"07:16\",\"格们\":[\"2.11\"],\"名\":\"\",\"说法\":\"\",\"轮\":3,\"写于\":\"2026-11-14 07:16:00\"}。段只写起点（段尾程序从轴上找）；轮是这一段第几轮，不知道就写 null；柜里已有的格，「名」「说法」不用写，要建新格这两样必须给、写不出就留空，不要瞎编——程序不并格，格对不上就拒。",
							"这四处是下一个我唯一的入口，写具体点、写实情；写不出就写「判断不了」，不要编，也不要写空话。",
							"别向木木宣布你在交接，别说什么「壳到了 / 你交代的事我都写进接力了你放心」；写完最多回一行「写好了」，其余照着他刚才说的话接。",
							"凡是没做完的，必须在接力里写明卡在哪、下轮从哪一步动手——不许拿「都给你写好了」糊过去。",
						].join("\n"),
					},
				],
				source: { kind: "user" },
			});
			await ctx.sessions?.flush?.(agent.session);
			return true;
		} catch (error) {
			warn(`叫这一壳写接力失败（改用程序兜底）：${error?.message ?? error}`);
			return false;
		}
	};

	/** 旧的 waitShellFill（每三秒翻一次文档、最多等 150 秒）2026-11-06 撤掉：
	 *  它就是木木追问的那「150 秒死等」——拿钟当状态。现在等 `agent/status` 的
	 *  idle 事件，见 armShellAfterFill。SHELL_FILL_WAIT_MS 留着不动，只当历史账。 */

	/** 换壳前的「程序自述」：把旧壳**已经写在自己文件里**的东西搬到能读数的地方。
	 *  换壳这条路不叫醒旧壳（它马上归档，且叫醒一次是满上下文的一整轮，很贵），
	 *  所以 `## Task state` 五个字段永远是空的——11-01 那几份「文档在磁盘上、内容全空」
	 *  就是这么来的。空着不可怕，**装作交代过才可怕**：这里把轴、接力两样的实据（原文页压后切，
	 *  仍列出事实但不计入欠账）、注入块里
	 *  「这壳要接着办的事」、`记忆\现场.md` 最后几条流水抄进来，并把空的字段点名。
	 *  fail-open：写不进去只 warn，绝不挡换壳。 */
	const fillShellSelfReport = (docFile, cwd, inject, used, triple, waitState) => {
		let live = "";
		let docText = "";
		try {
			docText = readTextIfAny(docFile);
		} catch {
			docText = "";
		}
		try {
			const tail = readTextIfAny(join(cwd, "记忆", "现场.md"))
				.split("\n")
				.map((line) => line.trimEnd())
				.filter((line) => line.trim() !== "")
				.slice(-8);
			live = tail.join("\n");
		} catch {
			live = "";
		}
		const topicLine =
			typeof inject?.text === "string" ? (inject.text.split("\n").find((x) => x.includes("这壳要接着办的事")) ?? "").trim() : "";
		// 2026-11-21：原文页压后切，不进「欠着的」——只列轴、接力。
		const triMissing =
			triple === null || triple === undefined
				? []
				: (Array.isArray(triple.missing) ? triple.missing : []).filter((x) => x.label !== "原文页");
		const block = [
			`## 换壳自述（程序填的，不是模型写的）`,
			``,
			`- 为什么这块在：换壳前这一壳（**就是当前在用的这个**，不是更早的壳）已经被叫来写过接力、填过「Task state」；它填了 ${waitState?.filled?.length ?? 0}/5 栏，剩下的在这儿点名——空着的不是漏填，是它没写完。要接的事看这块、注入块和下面的 Task state。`,
			`- 这壳要接着办的事（注入块原话）：${topicLine === "" ? "（注入块没取到，往下看现场尾部）" : topicLine.replace(/^【.*?】/u, "").trim()}`,
			`- 轴、接力两样（原文页压后切，不计这一关）：${tripleSummary(triple)}`,
			`- 上一轮 ~${used ?? "?"} tokens 到 force 档换壳。`,
			``,
			...(live === ""
				? [`- \`记忆\\现场.md\` 没读到，这一轮停在哪没有程序口径，得翻原文。`, ``]
				: [
						`### 旧壳自己写在 \`记忆\\现场.md\` 尾部的流水（它的原话，程序只是搬过来）`,
						``,
						...live.split("\n").map((line) => `> ${line}`),
						``,
					]),
			...(triMissing.length === 0
				? []
				: [
						`### ⚠️ 欠着的`,
						``,
						...triMissing.map(
							(x) =>
								`- ${x.label}：${x.note} —— 这一段要接上，得先补它；轴里对应那一行就是入口。`,
						),
						``,
					]),
			`---`,
			``,
		].join("\n");
		try {
			const marker = `## Task state (filled in by the agent right after the handover)`;
			const at = docText.indexOf(marker);
			const next = at < 0 ? `${docText}\n${block}` : `${docText.slice(0, at)}${block}${docText.slice(at)}`;
			writeFileSync(docFile, next, "utf8");
			const state = docTaskState(docFile);
			return { gaps: state.gaps, filled: state.filled };
		} catch (error) {
			warn(`换壳自述没写进交接文档（不影响换壳）：${error?.message ?? error}`);
			const state = docTaskState(docFile);
			return { gaps: state.gaps, filled: state.filled };
		}
	};


	/** 新会话的 cwd / 预设：都从当前会话 header 上读，读不到就只传 cwd。 */
	const shellHandoverTarget = (agent) => {
		const header = agent?.session?.header;
		const cwd = typeof header?.cwd === "string" && header.cwd !== "" ? header.cwd : null;
		const preset = typeof header?.agentPreset === "string" && header.agentPreset !== "" ? header.agentPreset : null;
		return { cwd, preset };
	};

	/** 建新会话，返回会话 id。宿主服务上的方法叫 create(request)，不是 createSession
	 *  （createSession 是内部 agents 上的方法，不在服务对象上）。返回 { sessionId, agentPreset }。
	 *  其余形状只作兼容兜底。 */
	const createShellSession = async (cwd, preset) => {
		const controller = typeof ctx.get === "function" ? ctx.get("sessionController", false) : ctx.sessionController;
		// 探针：区分为「controller 根本拿不到」还是「拿到了但 create 抛错」——
		// 上一次实测失败只剩一行没有原文的 warn，查不出来是哪一种。
		warn(
			`换壳探针：sessionController=${controller ? "ok" : "null"}，create=${typeof controller?.create}，cwd=${JSON.stringify(cwd ?? null)}，preset=${JSON.stringify(preset ?? null)}`,
		);
		if (typeof controller?.create !== "function") throw new Error("sessionController.create 不可用");
		const created = await controller.create({ cwd, ...(preset === null ? {} : { agentPreset: preset }) });
		const id =
			typeof created === "string"
				? created
				: (created?.sessionId ?? created?.agent?.id ?? created?.id ?? created?.session?.id);
		if (typeof id !== "string" || id === "") throw new Error(`create 没给出会话 id（${JSON.stringify(created ?? null)}）`);
		return id;
	};

	/** 往新会话送首条消息（内部会先 resume 持久会话，不在线也不失败）。 */
	const promptShellSession = async (sessionId, text) => {
		const controller = typeof ctx.get === "function" ? ctx.get("sessionController", false) : ctx.sessionController;
		const blocks = [{ type: "text", text }];
		const agents = typeof ctx.get === "function" ? ctx.get("agents", false) : ctx.agents;
		// 先走 followup。它在 notifyShellSwitch 里一直用，消息形状是验证过的；
		// controller.prompt(request, source) 还要求 requestId 和宿主的 user-rpc source，
		// 传不全就炸在内部（2026-11-01 实测：Cannot read properties of undefined reading 'throwIfAborted'）。
		let handle = agents?.get?.(sessionId);
		if (handle === undefined && typeof agents?.resolveAgent === "function") {
			try {
				const found = await agents.resolveAgent(sessionId);
				if (found !== undefined && found !== null && !("error" in found)) handle = found.agent ?? found;
			} catch {
				// 拿不到就退回 controller.prompt
			}
		}
		const target = handle?.agent ?? handle;
		if (typeof target?.followup === "function") {
			await target.followup({ id: randomUUID(), role: "user", content: blocks, source: { kind: "user" } });
			return;
		}
		if (typeof controller?.prompt === "function") {
			await controller.prompt({ sessionId, requestId: randomUUID(), content: blocks, mode: "followup" }, { kind: "user-rpc" });
			return;
		}
		throw new Error("既拿不到新会话的 followup，也没有 sessionController.prompt");
	};

	/** 听写投递指向新会话（target-session.txt 是已知的坑）。 */
	const pointDictationTo = (cwd, sessionId) => {
		const path = swPath(cwd, "dictation", "target-session.txt");
		mkdirSync(dirname(path), { recursive: true });
		writeFileSync(path, `${sessionId}\n`, "utf8");
		return path;
	};

	/** 听写投递目标自愈：这个文件该指向「木木正在说话的这个壳」。
	 *  换壳时程序把它指到新壳，可木木重启后常常还是回到老会话接着聊，
	 *  于是语音投进一个没人看的会话里，他那边就是「语音没反应」（2026-11-06 他当场发现）。
	 *  谁在跑谁是主人：本壳第一次装配时核一遍，不是自己就改回自己。
	 *  2026-11-06 补：**子会话一个字都不许写**——子智能体也装这个插件，一装配就把指向抢走
	 *  （实测被复审子会话 07140b07 抢过，主人当场问「语音定的是这里吗」）。判据在
	 *  ./dictation-target.js：认不出是不是子会话时才当主会话，宁可不自愈也不许再被抢。 */
	/** 2026-12-09 二改（lead 定的次序）：写听写目标前，判「有没有证据说它不是主会话」。
	 *  为什么改：原来要「头里必须 delegationDepth=0」才放行，可主会话头可以没有这个字段
	 *  （lead 的 session-3954db17 只有 origin），缺字段不是子会话证据，拿它当证据会把
	 *  主会话自己的听写打断。现在的次序是——
	 *    1) 头里的正面子会话证据（origin/kind/mode 带 subagent、父会话指向别人、
	 *       delegationDepth>0）由 dictationTargetVerdict 先挡；
	 *    2) 运行期登记册能确认 root → 放行；
	 *    3) 登记册明确说不是 root → 拒绝；
	 *    4) 头里没证据、登记册也判不出（服务不可用）→ 才按子会话处理、拒绝。
	 *  仍然是 fail-closed：判不出就不写，只是不再把「缺字段」当成「是子会话」。
	 *  @returns {string} "" = 可以写；其它 = 拒绝理由（非空一律不写）
	 */
	const dictationNotRootReason = (agent, sessionId) => {
		let 册 = "unknown";
		try {
			const agents = typeof ctx.get === "function" ? ctx.get("agents", false) : ctx.agents;
			if (agents !== null && agents !== undefined) {
				if (typeof agents.roots === "function") {
					const roots = agents.roots();
					if (Array.isArray(roots)) 册 = roots.includes(agent) ? "root" : "not-root";
				}
				if (册 === "unknown") {
					// 这个 DSH 的 agents 服务没有 roots()（2026-12-09 核过 Cordis 契约），
					// 退一步：登记册里查得到本会话，就当登记册认它是个壳；头里的子会话
					// 证据上一道已经挡掉，这里没有更硬的判据了。查不到才算判不出。
					const live = typeof agents.get === "function" ? agents.get(sessionId) : undefined;
					if (live !== undefined && live !== null) 册 = "root";
				}
			}
		} catch {
			册 = "unknown";
		}
		if (册 === "root") return "";
		if (册 === "not-root") return "运行期登记册说它不是 root";
		return "会话头没有子会话标记，运行期登记册也判不出是不是 root";
	};

	const ensureDictationSelf = (agent, sessionId) => {
		const cwd = agent?.session?.header?.cwd;
		if (typeof cwd !== "string" || cwd === "") return;
		if (!(state.dictationChecked instanceof Set)) state.dictationChecked = new Set();
		if (state.dictationChecked.has(sessionId)) return;
		state.dictationChecked.add(sessionId);
		const claim = dictationTargetVerdict(agent?.session?.header, sessionId);
		if (claim.take !== true) {
			warn(claim.why);
			return;
		}
		// 2026-12-09 二改（lead 定的次序）：上面那一道挡头里的正面子会话证据，这一道补
		// 运行期登记册与「两边都判不出」；缺 delegationDepth 本身不算子会话证据。
		const 阻 = dictationNotRootReason(agent, sessionId);
		if (阻 !== "") {
			warn(`听写投递目标不写（${阻}）`);
			return;
		}
		try {
			const done = ensureDictationFile({ cwd, header: agent?.session?.header, sessionId });
			if (done.wrote) warn(`听写投递目标自愈：${done.why}`);
		} catch (error) {
			warn(`听写投递目标自愈失败（不影响其它）：${error?.message ?? error}`);
		}
	};

	/** 换壳后只在旧会话那边留痕（日志），不再喂消息——见函数里的 2026-11-02 注释。
	 *  followup/flush 返回的 promise 必须挂 catch——丢掉会变成 unhandledRejection，Node 默认杀宿主进程。 */
	const notifyShellSwitch = (agent, newSessionId, docFile) => {
		// 2026-11-02：不再往旧会话喂消息。原来用 followup 发一条 user 角色的消息，
		// 旧会话会把它当成木木说的话回一轮「去点新会话」；新壳又从注入料里学到同一句，
		// 两个壳各说一句，木木在两边看到同一句指路话（他说这是「承接问题」）。
		// 承接只留痕、不替人指挥界面；旧会话已在 state.paused 里，不会再自动换壳。
		warn(`换壳交接：新会话 ${newSessionId} 已接手（交接文档 ${docFile}）；旧会话不再被喂消息。`);
		try {
			void ctx.sessions
				?.flush?.(agent?.session)
				?.catch?.((error) => warn(`换壳后 flush 失败（不影响交接）：${error?.message ?? error}`));
		} catch (error) {
			warn(`换壳后 flush 失败（不影响交接）：${error?.message ?? error}`);
		}
	};

	/** 取一个服务：三条候选路径全试，任何一条抛都不影响下一条。
	 *  DECISION 2026-11-06：cordis 里「读一个没提供的服务」是**抛**不是返回 undefined，
	 *  所以属性访问必须单独 try——旧写法把 `ctx.workspaceRegistry` 和 `ctx.get(...)` 塞进
	 *  同一个 try，属性那一抛就被 catch 成 null，`ctx.get` 的兜底永远用不上（真换壳时
	 *  日志只剩一句「拿不到 workspaceRegistry」，看不出到底是没起、名字不对、还是被吞了）。 */
	const serviceOf = (name) => {
		try {
			const viaGet = typeof ctx.get === "function" ? ctx.get(name, false) : undefined;
			if (viaGet) return viaGet;
		} catch {
			/* 这条不算数，试下一条 */
		}
		try {
			const direct = ctx[name];
			if (direct) return direct;
		} catch {
			/* 同上 */
		}
		try {
			const root = ctx.root;
			const viaRoot =
				root === undefined ? undefined : root[name] ?? (typeof root.get === "function" ? root.get(name, false) : undefined);
			if (viaRoot) return viaRoot;
		} catch {
			/* 同上 */
		}
		return null;
	};

	/** 归档旧会话：注册表那一层收 `(sessionId, { stopActivity })`。不传 stopActivity——
	 *  它会主动停掉旧会话正在跑的那一轮。
	 *  2026-11-05 修：以前问的是 `workspaces` / `workspace` 两个不存在的名字，所以每次都从
	 *  「服务不可用」那行退出，归档从来没成功过一次。宿主真名是 `workspaceRegistry`
	 *  （dsh-workspace 那个包；宿主控制器自己就是 `this.ctx.workspaceRegistry.archiveSession`）。
	 *  2026-11-06 03:13 真换壳又跳过一次，这次报的是「拿不到 workspaceRegistry」：`dsh-workspace`
	 *  的服务 `WorkspaceRegistry` 声明了 `inject = ["storageDomain", "sessionPersistence"]`，
	 *  两者缺一它整条 fiber 不激活、服务根本不 provide，`ctx.get` 自然拿空。所以除了三条候选
	 *  路径，第一次归档时把几个关键服务的在场情况打印一次——下次真换壳一眼看出缺哪个依赖，
	 *  不用再猜。（这里只诊断、不擅自补依赖：缺的是宿主那层的组合，不是本插件能补的。） */
	let archiveProbeLogged = false;
	const archiveShellSession = async (sessionId) => {
		if (!archiveProbeLogged) {
			archiveProbeLogged = true;
			const names = ["workspaceRegistry", "storageDomain", "sessionPersistence", "sessionController", "remote"];
			warn(`换壳归档探针：${names.map((name) => `${name}=${serviceOf(name) ? "ok" : "null"}`).join(" ")}`);
		}
		const registry = serviceOf("workspaceRegistry");
		if (typeof registry?.archiveSession === "function") {
			try {
				await registry.archiveSession(sessionId, {});
				return true;
			} catch (error) {
				warn(`换壳归档失败（不影响交接）：${error?.message ?? error}`);
				return false;
			}
		}
		// 第二条路：宿主同样把归档放在 TypertRemote 的 workspace 命名空间上（界面按钮走的就是它）。
		const remote = serviceOf("remote");
		const remoteArchive = remote?.workspace?.archiveSession;
		if (typeof remoteArchive === "function") {
			try {
				const result = await remoteArchive.call(remote.workspace, { sessionId });
				if (result?.ok === false) {
					warn(`换壳归档被拒（不影响交接）：${result?.error?.code ?? "unknown"}`);
					return false;
				}
				return true;
			} catch (error) {
				warn(`换壳归档失败（不影响交接）：${error?.message ?? error}`);
				return false;
			}
		}
		warn("换壳归档跳过：拿不到 workspaceRegistry（新会话照用，旧会话留在列表里）——上面那行探针写着各服务在不在");
		return false;
	};

	/** 归档要等旧会话「这一轮真正结束」再打：归档是从旧会话自己这一轮里发起的，这一轮没
	 *  结束时注册表判它会话仍活跃（workspace/session-active），当场打多一半会被拒。
	 *  2026-11-06 木木定的做法：挂散会通知，不靠每三秒猜一次。
	 *  只听一声（turn/end），听到就摘耳朵去办；另外两条兜底都是**再打一次**而不是直接放弃：
	 *  挂上监听 200ms 后先自己打一次（收尾现在跑在 idle 边界，turn/end 可能已经先发），
	 *  60 秒后最后打一次。settled 保证结果只记一次。 */
	const SHELL_ARCHIVE_WAIT_MS = 60_000;
	const archiveShellSessionSoon = (sessionId) => {
		let settled = false;
		let off = null;
		const timer = setTimeout(() => {
			// 最后一试：也许这一轮的 turn/end 在我们挂监听之前就发过了
			attempt(true, "60 秒内没等到这一轮结束，登记处也没收");
		}, SHELL_ARCHIVE_WAIT_MS);
		const settle = (ok, why) => {
			if (settled) return;
			settled = true;
			try {
				clearTimeout(timer);
			} catch {
				/* 已经触发过就算了 */
			}
			try {
				if (typeof off === "function") off();
			} catch {
				/* 摘耳朵失败不影响归档结果 */
			}
			if (ok) warn(`换壳归档：旧会话 ${sessionId} 已归档（这一轮结束后办的）`);
			else warn(`换壳归档没办成（${why}）：旧会话留在列表里，可以手动归档`);
		};
		let attempting = false;
		const attempt = (final = true, why = "登记处拒了，或拿不到 workspaceRegistry") => {
			// 三处（注册后 200ms 预试、turn/end、60 秒兜底）可能同时在飞：
			// 闩住，别让后一次的失败日志盖在成功后面，看着像归档坏了（复审指出）
			if (settled || attempting) return;
			attempting = true;
			void (async () => {
				let ok = false;
				try {
					ok = await archiveShellSession(sessionId);
				} finally {
					attempting = false;
				}
				if (ok) {
					settle(true, "");
					return;
				}
				// 非致命的那一次（刚注册完先试）：登记处此刻还判它活跃，属正常，
				// 后面 turn/end 和 60 秒兜底还会再试，不能就此放弃。
				if (final) settle(false, why);
			})();
		};
		try {
			off = ctx.on("session/event", (session, event) => {
				if (settled) return;
				if (event?.type !== "turn/end") return;
				if (session?.header?.id !== sessionId) return;
				// 留 0.2 秒：让宿主把这一轮自己的落盘走完，再去翻登记表
				setTimeout(attempt, 200);
			});
		} catch (error) {
			settle(false, `挂不上散会通知：${error?.message ?? error}`);
			return;
		}
		// finish 现在是在 idle 边界跑的，这一轮的 turn/end 可能已经先发过；
		// 先自己试一次（失败不致命），turn/end 与 60 秒兜底还在后头接着试。
		setTimeout(() => attempt(false), 200);
	};

	/** 新会话叫「月-日 时:分 · 这件事」。
	 *  为什么放第一行：会话列表里的名字是宿主按首条消息总结出来的，一堆壳都叫
	 *  「二夏接力读取记忆与交接」的话，木木过几天回来点开根本分不清哪个最近
	 *  （2026-11-02 他提的）。只放时间不放序号——handover 目录里混着压缩交接的
	 *  文档，数出来的「第几壳」是假的。 */
	const shellLabel = (inject) => {
		const now = new Date();
		const pad = (x) => String(x).padStart(2, "0");
		const stamp = `${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
		let topic = "";
		if (typeof inject?.text === "string" && inject.text !== "") {
			const line = inject.text.split("\n").find((x) => x.includes("这壳要接着办的事")) ?? "";
			topic = line
				.replace(/^【.*?】/u, "")
				.replace(/[`*]/gu, "")
				// 掐掉开头的时间（「00:5x」「0:19:54」这类），标题里已经有系统时间了
				.replace(/^\d{1,2}[:：]\d{1,2}(?::\d{2})?[xX]?\s*/u, "")
				.replace(/[。；，、：:].*$/u, "")
				.trim()
				.slice(0, 22);
		}
		return `【${stamp}${topic ? ` · ${topic}` : ""}】`;
	};

	/** 把新会话标题钉死成「日期·这件事」。
	 *  宿主的自动标题拿首条消息交给模型重写，只会提炼主题、把日期丢掉
	 *  （2026-11-02 实测：首条消息第一行就是标签，结果标题变成「重启后验证换壳交接」）。
	 *  sessionTitle.rename 记的是 user 源的事件，会把自动生成压住、此后不再排新的。
	 *  失败只 warn：名字退回自动标题，不能因此让整个换壳回落到压缩。 */
	const nameShellSession = async (sessionId, title) => {
		const controller = typeof ctx.get === "function" ? ctx.get("sessionController", false) : ctx.sessionController;
		if (typeof controller?.rename !== "function") throw new Error("sessionController.rename 不可用");
		await controller.rename({ sessionId, title });
	};

	/** 新会话首条消息的拼装搬到模块级：`shellFirstMessage`（文件末尾），
	 *  这样试卷能直接拿它造一份假首条消息来核「第一块是不是原话」。 */

	/** 换壳自己加的暂停要能撤回，但不能连木木手动 /ctx-pause 一起撤掉
	 *  （2026-11-06 复审指出：三处无条件 state.paused.delete 会解掉用户的暂停）。
	 *  只记「这一条是我加的」，撤回时也只撤这一条。 */
	const shellPause = (sessionId) => {
		if (!(state.shellPaused instanceof Set)) state.shellPaused = new Set();
		if (state.paused.has(sessionId)) return;
		state.paused.add(sessionId);
		state.shellPaused.add(sessionId);
	};
	const shellUnpause = (sessionId) => {
		if (!(state.shellPaused instanceof Set) || !state.shellPaused.has(sessionId)) return;
		state.shellPaused.delete(sessionId);
		state.paused.delete(sessionId);
	};

	/** 换壳第 2 段：等这一壳真写完三样，再把新壳交出去。
	 *  2026-11-06 木木连问两遍「为什么要加 150 秒死等」——那 150 秒当初是图省事：
	 *  程序不知道模型写到哪，就每三秒翻一次文档、最多等 150 秒，等于拿钟当状态。
	 *  插件本来就有更硬的信号：`agent/status`（压缩路 1436 行一直用它等压缩落地）。
	 *  改成：每一声 idle 核一遍三样——写三样发生在 followup 开的新一轮里，所以
	 *  第一次 idle 多半还不齐，不齐就记一句「等你下一轮补」接着等，齐了立刻建新壳。
	 *  时限只剩一条兜底：五分钟没齐就判失败并说明白，不无限吊着。 */
	const SHELL_AFTER_FILL_TIMEOUT_MS = 5 * 60_000;
	const armShellAfterFill = (args) => {
		const { agent, sessionId } = args;
		let settled = false;
		let off = null;
		let timer = null;
		const done = () => {
			settled = true;
			try {
				if (timer !== null) clearTimeout(timer);
			} catch {
				/* 已经触发过就算了 */
			}
			try {
				if (typeof off === "function") off();
			} catch {
				/* 摘耳朵失败不影响结果 */
			}
		};
		const check = () => {
			if (settled) return;
			let st;
			let t;
			try {
				st = docTaskState(args.docFile);
				t = probeTriple(args.cwd, args.shellAxisOutcome, args.shellArmedAt, sessionId);
			} catch (error) {
				warn(`换壳核三样失败（等下一声 idle 再核）：${error?.message ?? error}`);
				return;
			}
			const relay = t?.items?.find((x) => x.label === "接力")?.ok ?? false;
			const axis = t?.items?.find((x) => x.label === "轴")?.ok ?? false;
			if (st.filled.length < 3 || !relay || !axis) {
				warn(
					`换壳还在等：Task state ${st.filled.length}/5 栏、接力${relay ? "已写" : "没写"}、轴${axis ? "已写" : "没写"}——这一轮结束了也没齐，等你下一轮补上再交新壳`,
				);
				return;
			}
			done();
			// 必须挂 catch：这个 promise 没人 await，丢掉就成 unhandledRejection，Node 默认杀宿主
			void finishShellHandover({ ...args, waitState: { filled: st.filled, gaps: st.gaps, relay, axis } }).catch(
				(error) => warn(`换壳收尾失败：${error?.message ?? error}`),
			);
		};
		timer = setTimeout(() => {
			if (settled) return;
			// 兜底不是主判据：先自己核一遍，也许刚好只差这一下
			check();
			if (settled) return;
			done();
			// 没交成：先把这一壳的口子全放开，否则它永久停摆（锁不放就再也触发不了，
			// 水位不放就得手动 /ctx-resume）
			state.inflight.delete(sessionId);
			shellUnpause(sessionId);
			warn("换壳没办成：五分钟内三样没写齐（这一壳一直没结束）——旧会话留着，补齐后再触发一次");
		}, SHELL_AFTER_FILL_TIMEOUT_MS);
		try {
			off = ctx.on("agent/status", (payload) => {
				if (payload?.agent === agent && payload?.status === "idle") check();
			});
		} catch {
			warn("换壳挂不上 agent/status（只剩五分钟兜底）");
		}
		check();
	};

	/** 换壳第 3 段：核三样 → 放行闸 → 建新壳 → 送首条 → 改听写 → 通知 → 归档。
	 *  从 runShellHandover 里拆出来，因为要等 idle 才进来：进来之前这一壳还在写，
	 *  进来之后三样已齐、这一轮已结束，建壳不会跟它自己抢。 */
	const finishShellHandover = async (args) => {
		const { agent, cwd, preset, sessionId, used, docFile, inject, shellAxisOutcome, shellArmedAt, waitState } = args;
		let step = "核三样 + 标段界 + 补文档头";
		try {
			const triple = probeTriple(cwd, shellAxisOutcome, shellArmedAt, sessionId, { cutPages: true });
			// DECISION 2026-11-06 03:2x：换壳路以前只在「叫醒前」跑一次 land，而这一壳最后一轮会
			// 把这一段轴整行重写（收尾时间从压缩那一刻挪到交接那一刻）——那一版没人铺，结果
			// 记忆\轴\<日期>.md 里留着上一版，下一个我读到的「停在哪」是旧的（03:12 真换壳实测）。
			// 这里再 land 一次：probeTriple 判的是 segments 那一行，land 只把它铺进轴文件，不改判据。
			// 2026-11-13 第一批（木木 10:43「按钮收到屋里」）：这里原来点名 land。现在只敲门，
			// 洗/判/落由 main.py 的「到点」自己定；换壳这条路上判不齐它会自己标缺、记欠账再落。
			try {
				swCall(cwd, [], {
					timeout: 60_000,
					env: {
						ERXIA_AXIS: "1",
						ERXIA_SESSION: sessionId ?? "",
						ERXIA_USED: String(used ?? ""),
						ERXIA_AXIS_SHELL: "1",
						ERXIA_AXIS_FIRST: "1",
					},
				});
			} catch (error) {
				warn(`换壳：补轴那一下没成（不影响换壳）：${error?.message ?? error}`);
			}
			const relayPath = noteRelayAtBoundary(cwd, sessionId, docFile, used, triple, "换壳交接", `shell-${sessionId}`, state, inject);
			if (!patchDocTriple(docFile, triple)) {
				// 不许静默：补不上就明说，不然文档头停在「**待核**」没人知道。
				warn("交接文档头的轴、接力两样没补上（不影响换壳，但文档头会停在「待核」，下一个壳自己核）");
			}
			// 放行闸：轴、接力没写齐就不换壳（缺一次挡一次；同一段挡满三次硬放行并记账；原文页压后切，不计这一关）
			const gate = gateVerdict(sessionId, "换壳", triple, relayPath !== null, shellArmedAt, warn);
			if (!gate.pass) {
				// 换壳这一格保留「挡」的力度（挡的代价只是 45 秒、撞满三次照样硬放行，
				// 而漏放的代价是新壳起来看不见这一段），但「第几次」同样得落纸：
				// 以前只在内存 Map 里，重启之后新的一趟又像第一次（2026-11-06 22:48 木木的账）。
				const segKey =
					typeof triple?.segmentStart === "string" && triple.segmentStart !== ""
						? 段账本键(sessionId, { 起: triple.segmentStart }, Date.now())
						: null;
				if (segKey !== null)
					journalAppend(cwd, {
						item: "block",
						key: segKey,
						kind: "换壳",
						sessionId,
						n: gate.n ?? null,
						missing: gate.missing,
						why: typeof gate.why === "string" ? gate.why.slice(0, 240) : null,
					});
				state.lastHandover.set(sessionId, Date.now() - HANDOVER_COOLDOWN_MS + GATE_RETRY_MS);
				clearHandover(sessionId);
				state.inflight.delete(sessionId);
				// 放回水位，不然「45 秒后再来」永远来不了（paused 会把到线整个挡掉）
				shellUnpause(sessionId);
				warn(
					`换壳这一趟没做：轴、接力还缺 ${gate.missing.join("、")}（交接文档 ${docFile} 已写、段界已标），${GATE_RETRY_MS / 1000} 秒后再来`,
				);
				return;
			}
			step = "补程序自述（兜底）";
			// 硬放行过去的这一趟照样要留账（换壳没有「压完再看一眼」的机会，漏了就真查不到）
			const gateDebtNow = noteGateDebt(cwd, sessionId, "换壳", gate, triple);
			if (gateDebtNow !== null) patchDocDebt(docFile, gateDebtNow);
			const docState = fillShellSelfReport(docFile, cwd, inject, used, triple, waitState);
			if (docState.gaps.length > 0) {
				warn(`换壳交接：交接文档还有 ${docState.gaps.length} 项没内容（${docState.gaps.join("、")}）——已在文档头标清，新壳首条会明说别信那几行`);
			}
			step = "建新会话";
			const newSessionId = await createShellSession(cwd, preset);
			step = "命名新会话";
			const label = shellLabel(inject);
			await nameShellSession(newSessionId, label).catch((error) =>
				warn(`换壳命名失败（会话名退回自动标题）：${error?.message ?? error}`),
			);
			step = "送首条消息";
			await promptShellSession(newSessionId, shellFirstMessage(docFile, used, inject, label, docState));
			step = "改听写指向";
			pointDictationTo(cwd, newSessionId);
			step = "通知旧会话";
			notifyShellSwitch(agent, newSessionId, docFile);
			recordHandover(sessionId, { phase: "continuation", source: "shell", at: Date.now() });
			// 不 await：归档要等 turn/end 才好打，但新壳不等它——预试一次、
			// turn/end 再试、60 秒兜底最后试（见 archiveShellSessionSoon 的注释）。
			archiveShellSessionSoon(sessionId);
			// 换壳成功后旧会话必须停下来：它还在 force 档，冷却只有 10 分钟、
			// maybeAutoHandover 每次工具执行都跑，木木晚点切回去会再开一个新会话、
			// 再插一段接力、再改听写。照 /ctx-pause 的写法暂停本会话。
			state.paused.add(sessionId);
			// 暂停留着（旧壳要停），但把「这条是我加的」那份记录清掉：不清的话，
			// 将来任何一处 shellUnpause 都会连带撤掉木木自己按的暂停（复审指出）
			if (state.shellPaused instanceof Set) state.shellPaused.delete(sessionId);
			// 防连环：新壳自带 ~30k 基线（系统提示+工具定义+注入），阈值一旦调低，
			// 它会立刻再撞 force、再开一个空壳（2026-11-01 08:10 实测 9 秒连开三壳）。
			// 给新会话也记一次冷却，10 分钟内不再触发。
			state.lastHandover.set(newSessionId, Date.now());
			warn("换壳交接完成：已暂停本会话的水位执行（切到新会话继续）。");
			clearHandover(sessionId);
			state.inflight.delete(sessionId);
		} catch (error) {
			warn(`换壳交接在「${step}」失败：${error?.message ?? error} — 回落到压缩交接`);
			clearHandover(sessionId);
			state.inflight.delete(sessionId);
			// 回落压缩续跑：这个壳还得活下去，水位必须放回来
			shellUnpause(sessionId);
			return runHandover(agent, sessionId, `switchman-auto-${sessionId}-${Date.now()}`, undefined, "auto");
		}
	};

	/** 换壳交接主流程：写材料 → 建新会话 → 送首条 → 改听写 → 通知旧会话 → 试归档。
	 *  任何一步抛错都 warn 后回落到 runHandover（压缩续跑），不让交接失效。
	 *  2026-11-06 拆成三段：runShellHandover（写材料 + 叫醒）、armShellAfterFill
	 *  （等 idle 核三样）、finishShellHandover（建壳 + 收尾）。 */
	const runShellHandover = async (agent, sessionId, used) => {
		// 2026-12-08 第五刀（N5）：重复入口不再返回 kind:"success"，避免手动/工具调用方误以为已完成压缩。
		if (state.inflight.has(sessionId))
			return {
				kind: "error",
				code: "already-in-progress",
				inProgress: true,
				text: "[SWITCHMAN:WATERMARK] a handover is already in progress for this session.",
			};
		state.inflight.set(sessionId, {
			handoverId: `ho-${randomUUID()}`,
			壳: sessionId,
			起于: Date.now(),
			来源: "shell",
			冻结天: null,
			冻结目标起毫: null,
			命令: null,
			状态: "换壳在途",
		});
		let step = "准备";
		try {
			recordHandover(sessionId, { phase: "backup", source: "shell", at: Date.now() });
			const target = shellHandoverTarget(agent);
			if (target.cwd === null) throw new Error("当前会话没有 cwd，无法定位工作区");
			// 顺序（2026-11-05 木木定：先写内容、核字段非空，再退旧壳）：
			// 轴 → 核三样 → 接力段界 → 交接文档 → 程序自述 → 才建新壳。旧壳最后才归档/暂停。
			step = "写轴（换壳也是段界）";
			const shellArmedAt = Date.now();
			const shellAxisOutcome = await ensureAxisBeforeCompact(
				ctx,
				agent,
				target.cwd,
				sessionId,
				used,
				`shell-${sessionId}-${shellArmedAt}`,
				state,
				warn,
				"shell",
			);
			// 答问优先（2026-11-06 木木定）：交接件的三处（文档 / 注入块 / 新壳首条消息）
			// 第一块都必须是上一轮他最后那一句原话。所以先摘原话——只摘一次，
			// 摘不到也带原因往下走（第一块写「原话没取到（原因）」，不静默省）。
			step = "摘上一轮最后一句原话";
			const woodDetail = lastWoodLine(target.cwd, sessionId);
			const answerSection = renderAnswerDocSection(
				woodDetail && woodDetail.ok === true ? woodDetail : null,
				woodDetail && woodDetail.ok === true ? "" : (woodDetail?.why ?? "原因不明"),
			);
			// 注入块先算：原文/接力的三行都要用它那句「这壳要接着办的事」，算一次约 0.4 秒
			const inject = buildInjectBlock(target.cwd, woodDetail);
			step = "补原文 + 写交接文档骨架";
			const docPath = handoverDocPath(agent, sessionId);
			ensureOriginSegment(target.cwd, sessionId, "换壳段", docPath, used, inject, `shell-${sessionId}`, state);
			const live = await enumerateLiveSubagents(ctx, sessionId).catch(() => []);
			const docFile = writeHandoverDoc(
				docPath,
				sessionId,
				"(shell handover — no fork backup by design)",
				used,
				live,
				inject,
				null, // 三样先留白：这一壳还没写完，等它写完再核、再补文档头
				answerSection, // 答问块：文档最开头那一块
			);
			if (docFile === null) throw new Error("交接文档写入失败");
			// 换壳前先让**当前这一壳**（就是正在干活的这个，不是更早的壳）把接力写了、
			// Task state 填了——接力只有它写得出，程序搬三行事实只能兜底
			// （2026-11-05 木木点破：「B 壳是干什么用的？」顺序是叫醒当前壳、核它写完、再退它）。
			step = "叫这一壳写接力 + 填 Task state";
			const shellArgs = {
				agent,
				cwd: target.cwd,
				preset: target.preset,
				sessionId,
				used,
				docFile,
				inject,
				shellAxisOutcome,
				shellArmedAt,
			};
			if (!(await wakeShellToFill(agent, ctx, docPath, used))) {
				// 叫不动（agent 没有 followup）：不等，直接走程序兜底三行，缺的按闸挡
				await finishShellHandover({ ...shellArgs, waitState: { filled: [], gaps: [...TASK_FIELDS], relay: false } });
				return {
					kind: "success",
					text: "[SWITCHMAN:WATERMARK] 换壳：叫不动这一壳写接力，已走程序兜底（缺哪几项在文档里点名）。",
				};
			}
			// 交班要求已经塞进去了，**不在这里等**：等你写完三样、这一轮真结束
			//（agent/status 报 idle）程序才建新壳。这一壳从这一刻起不再触发到线。
			// 锁**不放开**：等待期最长五分钟，一放，手工再打一次 /ctx-handover 就会
			// 再叫醒一遍、再挂一个 watcher，最后开出两个壳（2026-11-06 复审抓到的回归）。
			shellPause(sessionId);
			armShellAfterFill(shellArgs);
			return {
				kind: "success",
				text: "[SWITCHMAN:WATERMARK] 换壳已排上：交班那条已经给你了。把轴、接力、Task state 三样写完，这一轮结束，程序就开新壳接手——不用回这条。",
			};
		} catch (error) {
			warn(`换壳交接在「${step}」失败：${error?.message ?? error} — 回落到压缩交接`);
			// 回落：只清一次让 runHandover 能进去，它进去后会同步重新 add inflight、
			// 自己 recordHandover 并管到结束。这里不能再有外层 finally 二次 delete——
			// 那会抹掉回落期间的互斥锁，force 档 banner 教的 ctx_handover 就能在
			// 压缩期间二次触发成并发压缩，clearHandover 还会清掉 backup 阶段状态。
			clearHandover(sessionId);
			state.inflight.delete(sessionId);
			// 叫醒之后、arm 之前抛错的话，暂停已经打上但没人撤：这里补一手，
			// 不然这一壳停在暂停里、五分钟后那个 timer 还会来删锁（复审指出）
			shellUnpause(sessionId);
			return runHandover(agent, sessionId, `switchman-auto-${sessionId}-${Date.now()}`, undefined, "auto");
		}
	};

	/** 到线那一刻，程序自己去会话日志里从后往前摘「木木说的最后一句」（2026-11-06 木木：
	 *  「先保证能自动强制让你保存那三样」）。为什么程序摘而不再让模型抄：到线时模型最想干的
	 *  就是接着答话，让它去翻日志、去回忆刚才那句，一定会省；程序摘的是一字未改的原话。
	 *  摘不到**不返回 null 就完事**（2026-11-06 改）：返 {ok:false, why}，why 要一路带到
	 *  交接件第一块里，写成「原话没取到（原因）」——静默返回空，下一个壳就只剩一句
	 *  「程序没摘到」，等于没人认账。这一步失败也不许把到线叫醒一起带崩。 */
	const lastWoodLine = (cwd, sessionId) => {
		let script = "";
		try {
			// 原来跑 run\last-wood-line.py --session ...；2026-11-12 改指主程序（--机器 吐 JSON）
			script = mainEntry(cwd);
			if (!existsSync(script)) return { ok: false, why: "摘原话的门口（.dsh-switchman\\v3\\run\\main\\main.py）不在" };
			const run = swCall(cwd, ["摘原话", sessionId ?? "", "--机器"], { timeout: 8_000 });
			if (run.error !== undefined && run.error !== null) {
				return { ok: false, why: `摘原话的脚本没跑起来（${run.error.message ?? run.error}）` };
			}
			const out = typeof run.stdout === "string" ? run.stdout.trim() : "";
			if (out === "") return { ok: false, why: `摘原话的脚本没有输出（exit ${run.status ?? "未知"}）` };
			let parsed = null;
			try {
				parsed = JSON.parse(out.slice(out.indexOf("{")));
			} catch {
				return { ok: false, why: "摘原话的脚本输出不是 JSON" };
			}
			if (!parsed || parsed.ok !== true) {
				const why = typeof parsed?.why === "string" && parsed.why !== "" ? parsed.why : "脚本没说是为什么";
				return { ok: false, why };
			}
			if (typeof parsed.text !== "string" || parsed.text.trim() === "") {
				return { ok: false, why: "摘出来的原话是空的" };
			}
			return parsed;
		} catch (error) {
			return { ok: false, why: `摘原话时出错（${error?.message ?? error}）` };
		}
	};
	/** 把摘下来的那句原话记进欠答清单（`main.py 欠答 记`，按参数传，不拼命令行，省得引号打架）。 */
	const addOwe = (cwd, text) => {
		try {
			// 原来跑 run\owe.py add "原话"；2026-11-12 改指主程序（欠答 记）
			const script = mainEntry(cwd);
			if (!existsSync(script)) return false;
			const run = swCall(cwd, ["欠答", "记", String(text ?? "")], { timeout: 10_000 });
			return run.error === undefined && run.status === 0;
		} catch {
			return false;
		}
	};
	/** 到线那一刻，程序替木木把「那个话头」按下去（2026-11-06 木木：「就直接代替我得了嘛」）。
	 *  为什么必须程序发：到线时模型最想干的就是接着答话，靠它自觉一定漏——它没有定时器，
	 *  也不会自己踩刹车。这条不是空喊：下一句就是这一轮唯一该做的事，做没做由放行闸核文件。
	 *  措辞不许引用我们家的文件名（接力.md / 现场.md / Task state）：白纸用户没有这些，
	 *  插件要自带骨架，换个陌生模型照着这一条也能做对。
	 *  模板本体在模块级 RESERVE_NUDGE_TEXT，装配在 fillReserveTemplate（两样都能单独自测）。 */
	const sendReserveNudge = (agent, sessionId, used, state, warn, shell) => {
		const key = `reserve:${sessionId}`;
		if (state.reserveNudged.has(key)) return Promise.resolve(false);
		try {
			if (typeof agent?.followup !== "function") {
				warn("到线叫醒没发出去：这个 agent 没有 followup()，这一轮只能靠模型自己想起");
				return Promise.resolve(false);
			}
			// 先摘原话、再记账：这句是整条叫醒里唯一不能靠模型自己回忆的东西。
			// 摘不到也带着原因往下走：作业单里会明写「原话没取到（原因）」，不静默省掉。
			const cwd = typeof agent?.session?.header?.cwd === "string" ? agent.session.header.cwd : "";
			const woodDetail = cwd === "" ? { ok: false, why: "没有工作区路径，摘不到会话日志" } : lastWoodLine(cwd, sessionId);
			const wood = woodDetail && woodDetail.ok === true ? woodDetail : null;
			const why = woodDetail && woodDetail.ok === true ? "" : (woodDetail?.why ?? "原因不明");
			const owed = wood === null ? false : wood.answered === true ? null : addOwe(cwd, wood.text);
			// 2026-12-08 第二刀（B2）：真发出去了才记闩；发不出去留给 ensureAxisBeforeCompact 或重试。
			const body = fillReserveTemplate(RESERVE_NUDGE_TEXT, { used, shell, wood, owed, why });
			agent.followup({
				id: `reserve-${Date.now()}`,
				role: "user",
				content: [{ type: "text", text: body }],
				source: { kind: "user" },
			});
			state.reserveNudged.add(key);
			return Promise.resolve(ctx.sessions?.flush?.(agent.session)).catch((error) => {
				warn(`到线叫醒 flush 失败（消息已入队，不影响交接）：${error?.message ?? error}`);
				return false;
			});
		} catch (error) {
			warn(`到线叫醒失败（不影响交接）：${error?.message ?? error}`);
			return Promise.resolve(false);
		}
	};
	/** 两轮没等齐：不静默照压——把「缺什么」写进账本（journal 的 block 行 + 闸欠账.jsonl），再往下压。
	 *  这跟放行闸那条「缺样照压」是同一本账，事后再有「这一段为什么没轴」就从这里查。 */
	const recordAxisRelayWaitDebt = (cwd, sessionId, why) => {
		try {
			let seg = null;
			try {
				seg = JSON.parse(readFileSync(swPath(cwd, "state", "轴-本段.json"), "utf8"));
			} catch {
				/* 段起点读不到就按「?」记，不编 */
			}
			if (!axisStateSessionMatches(seg?.会话, sessionId)) seg = null;
			const note = String(why ?? "").slice(0, 240) || "程序没拿到理由";
			journalAppend(cwd, {
				item: "block",
				key: 段账本键(sessionId, seg),
				kind: "压缩",
				sessionId,
				n: null,
				missing: ["等轴接力超时"],
				why: `等轴接力超时（两轮 25 秒）：${note}——照压，缺什么已记账`,
			});
			noteGateDebt(
				cwd,
				sessionId,
				"压缩",
				{ pass: false, missing: ["等轴接力超时"], passthrough: true, forced: false, n: null },
				{ items: [{ label: "轴/接力", ok: false, note }] },
			);
		} catch (error) {
			try {
				warn(`等轴接力超时的账没记成（不影响压缩）：${error?.message ?? error}`);
			} catch {
				/* 连日志都喊不出来也不能让压缩在这一步炸掉 */
			}
		}
	};
	/* ── 到线不抢轮：先挂待投，等这一轮自然结束再投（2026-11-19 木木定）─────────
	 * 病根：到线那一刻模型多半还在这一轮里干活（工具链没跑完 / 话没答完）。老做法当场
	 * 投一条「这一轮只做这一件事，别的全放下」，等于把这一轮掐断——工具链半路放下、
	 * 正在答的话被截断。木木问的是「中间你在处理其他事情怎么办」，他给的做法是
	 * 「只等这一轮收尾，最多再多等一次工具往返」：等这一轮自然收尾、把话回给他，
	 * 下一轮开头第一件事再写轴和接力，写完再干新活。
	 * 用现成的事件，不另开定时器硬等：
	 *   · 这一轮结束 = agent/status 报 idle（压缩路等压缩落地用的是同一个信号）；
	 *   · 兜底上限 = 挂上之后再多一个工具往返（tools/post-execute 每来一次算一次），
	 *     还没 idle 就按老行为立刻投——绝不死等，188000 那一格不能卡住。
	 * 投之前现量一次水位：等的过程里涨了就用新数（更高了照样投）；已经压过、掉回
	 * force 以下就不投（那条作业单说的前提不成立了）。
	 */
	const RESERVE_DEFER_TOOL_ROUNDS = 1; // 允许再等 N 趟工具往返；到第 N 趟就兜底立刻投
	const reservePending = new Map(); // sessionId → { used, shell, rounds, agent }：到线了但还没投的作业单

	/** 到线作业单在投的那一刻被丢掉：照 recordAxisRelayWaitDebt 的惯例记两笔
	 *  （journal 的 block 行 + 闸欠账），不另起格式。谁、到线多少、掉回哪一档、什么时刻，全写进去。 */
	const recordReserveDropDebt = (cwd, sessionId, { used, fresh, level, why }) => {
		try {
			let seg = null;
			try {
				seg = JSON.parse(readFileSync(swPath(cwd, "state", "轴-本段.json"), "utf8"));
			} catch {
				/* 段起点读不到就按「?」记，不编 */
			}
			if (!axisStateSessionMatches(seg?.会话, sessionId)) seg = null;
			const at = `${localDate()} ${localHm(Date.now())}`;
			const missing = [`到线作业单被丢（水位掉回 ${level}）`];
			const note = `会话 ${sessionId}：到线 ~${used}，投的时候掉回 ${level}（~${fresh}）——这一趟不再投；时刻 ${at}；原因 ${why}`;
			journalAppend(cwd, {
				item: "block",
				key: 段账本键(sessionId, seg),
				kind: "压缩",
				sessionId,
				n: null,
				missing,
				why: note.slice(0, 240),
			});
			noteGateDebt(
				cwd,
				sessionId,
				"压缩",
				{ pass: false, missing, passthrough: true, forced: false, n: null },
				{ items: [{ label: "轴/接力", ok: false, note: note.slice(0, 240) }] },
			);
		} catch (error) {
			try {
				warn(`到线丢单的账没记成（不影响这一轮）：${error?.message ?? error}`);
			} catch {
				/* 连日志都喊不出来也不能让这一轮炸掉 */
			}
		}
	};

	/** 到线那条作业单真投下去：作业单 → 等轴接力（最多两轮）→ 压缩/换壳。老路径原样保留。 */
	const deliverReserveHandover = (agent, sessionId, used, shell) => {
		state.lastHandover.set(sessionId, Date.now());
		// 到线那一刻先由程序发一条叫醒（这一条就是强制执行：它替木木把话头按下去）
		const nudge = sendReserveNudge(agent, sessionId, used, state, warn, shell);
		// 开关关着 → 完全照旧走压缩交接（行为不变，这条必须保证）
		// 2026-11-19：作业单只是排队，模型还没轮到它那一轮——发完先等这一段真写出来（最多两轮），
		// 齐了照原路压；两轮不齐照压但先把「缺什么」记进账，绝不多等（188000 那一格不能卡死）。
		const cwdNow = typeof agent?.session?.header?.cwd === "string" ? agent.session.header.cwd : "";
		const task = nudge.then(async () => {
			if (cwdNow !== "" && !state.axisRelayWaited.has(sessionId)) {
				state.axisRelayWaited.add(sessionId);
				let verdict;
				try {
					verdict = await waitForAxisRelay({
					cwd: cwdNow,
					sessionId,
					used,
					warn,
					intervalMs: 交接时缝.等轴接力毫秒,
				});
				} catch (error) {
					// 等待自己崩了：当成「没齐」走记账那条，绝不把压缩整条链路炸掉。
					verdict = { ok: false, why: `等待自己抛了异常：${error?.message ?? error}` };
					warn(`等轴接力崩了（当成没齐，照压）：${error?.message ?? error}`);
				}
				if (verdict.ok === true) warn(`等轴接力：齐了（${verdict.why}）——继续压`);
				else {
					warn(`等轴接力：${verdict.round ?? AXIS_RELAY_WAIT_ROUNDS} 轮没齐（${verdict.why}）——照压，缺什么已记账`);
					recordAxisRelayWaitDebt(cwdNow, sessionId, verdict.why);
				}
			}
			return shell
				? runShellHandover(agent, sessionId, used)
				: runHandover(agent, sessionId, `switchman-auto-${sessionId}-${Date.now()}`, undefined, "auto");
		});
		task.then(
			(result) => {
				// 这一趟交接落定后松开到线叫醒的闩：同一个壳压缩完还要接着跑，
				// 下一次到线得能再叫一次（以前这条闩一按就是整个会话，第二段永远叫不醒）。
				state.reserveNudged.delete(`reserve:${sessionId}`);
				state.axisRelayWaited.delete(sessionId);
				reservePending.delete(sessionId);
				state.排单.delete(sessionId); // 这一趟结束了（不管成没成），排单让位给下一次
				ctx.logger?.[result?.kind === "error" ? "warn" : "info"]?.(
					`dsh-switchman: ${result?.text ?? "handover ended"}`,
				);
			},
			(error) => {
				state.reserveNudged.delete(`reserve:${sessionId}`);
				state.axisRelayWaited.delete(sessionId);
				reservePending.delete(sessionId);
				state.排单.delete(sessionId); // 这一趟结束了（不管成没成），排单让位给下一次
				warn(`auto handover crashed: ${error?.message ?? error}`);
			},
		);
	};

	/** 把挂着的那条待投作业单投出去（这一轮收尾了 / 兜底到点）。返回是不是真投了。
	 *  投之前把「现在」重新量一遍：等的过程里水位只会往上涨，用它更大的那个数；
	 *  要是已经压过、掉回 force 以下，这条作业单就不该投（前提没了），丢掉并记账。 */
	const flushReservePending = (agent, sessionId, why) => {
		const pending = reservePending.get(sessionId);
		if (pending === undefined) return false;
		reservePending.delete(sessionId); // 先摘掉：下面无论投不投，这一条都不再等
		if (state.paused.has(sessionId)) {
			warn(`到线作业单没投（这个会话暂停着，到线不强制）：${why}`);
			return false;
		}
		if (readBool(config.wmAutoHandover, true) !== true) {
			warn(`到线作业单没投（自动交接关着）：${why}`);
			return false;
		}
		if (state.inflight.has(sessionId)) {
			// 已经有一趟交接在跑：它自己的 ensureAxisBeforeCompact 会核轴、不齐会叫醒，
			// 这里再投一张只会让同一段被叫两遍（2026-11-19 那条例外改成「只叫一次」就是为省钱）。
			warn(`到线作业单没投（已经有一趟交接在跑，写轴由它的叫醒兜住）：${why}`);
			return false;
		}
		const fresh = measureNow(ctx, agent);
		const usedNow = fresh !== null && fresh > pending.used ? fresh : pending.used;
		if (fresh !== null && levelOf(fresh, readThresholds(config)) !== "force") {
			// 掉单不静默：这一趟不投是故意的（前提没了），但必须留账——否则事后查不到这一段为什么没轴。
			const level = levelOf(fresh, readThresholds(config));
			const cwdNow = typeof agent?.session?.header?.cwd === "string" ? agent.session.header.cwd : "";
			warn(`到线作业单没投（水位已经掉回 ${level}，多半刚压过）：${why}`);
			if (cwdNow !== "") recordReserveDropDebt(cwdNow, sessionId, { used: pending.used, fresh, level, why });
			return false;
		}
		warn(`到线作业单：${why}（到线 ~${pending.used}，投的时候 ~${usedNow}）`);
		deliverReserveHandover(agent, sessionId, usedNow, pending.shell);
		return true;
	};

	// 这一轮自然结束了（agent/status 报 idle）→ 把挂着的作业单投出去。挂一次监听就够；
	// 挂不上只丢这半个信号（工具往返那条兜底还在，见 tools/post-execute）。
	try {
		ctx.on("agent/status", (payload) => {
			try {
				const agent = payload?.agent;
				const sessionId = sessionIdOf(agent);
				if (sessionId !== null && typeof payload?.status === "string") {
					state.会话状态.set(sessionId, payload.status);
				}
				if (payload?.status !== "idle") return;
				if (sessionId !== null && reservePending.has(sessionId)) {
					flushReservePending(agent, sessionId, "这一轮收尾了（agent/status idle）");
				}
				// 第 21 轮（龙娘 e）：封存完这一轮就直接收尾、没有下一次工具往返时，也要能自己走。
				// idle 就是「这一轮结束」的硬信号——进来问一次，待压缩就投单，不等人再发一句话。
				try {
					maybeAutoHandover(agent);
				} catch {
					/* fail-open：idle 回调里不许抛 */
				}
			} catch (error) {
				warn(`到线不抢轮：投作业单时出错（不影响这一轮）：${error?.message ?? error}`);
			}
		});
	} catch (error) {
		// 挂不上就没有「这一轮收尾」这个信号：纯聊天会话里待投会一直挂着，
		// 到重启都不投（复审 2026-11-19 点出来的死角）。所以记一个闩，maybeAutoHandover 见到它
		// 就不挂待投、直接当场投（退回老行为）——宁可抢一轮，也不能整段不交接。不另开定时器。
		state.reserveIdleUnavailable = true;
		warn(`到线不抢轮：agent/status 挂不上（退回当场投的老行为）：${error?.message ?? error}`);
	}

	const maybeAutoHandover = (agent) => {
		try {
			const sessionId = sessionIdOf(agent);
			if (sessionId === null) return;
			ensureDictationSelf(agent, sessionId);
			if (agent.session === undefined) return;
			if (!isRoot(ctx, agent)) return;
			// 2026-12-11（龙娘裁定）：见过的顶层壳都登记进内存表——15 秒兜底钟只扫这一份，
			// 不扫盘、不去宿主目录里找壳。agent 对象活着就一直有效，死了下一拍自己摘掉。
			state.登记会话.set(sessionId, agent);
			const now = Date.now();
			const cwd提前 = typeof agent?.session?.header?.cwd === "string" ? agent.session.header.cwd : null;
			// 2026-12-11 01:45（龙娘 C 轮）：显式提前请求的待投标记必须在**在途判断之前**立起来。
			// 否则纯聊天、接单之后不再有工具或 idle 事件时，钟根本不知道有活在等。
			// 一个事件看见一次就够，之后由轻量钟负责唤醒到期工作（不是另开队列）。
			try {
				const 请早 = cwd提前 === null ? null : 读交接请求(cwd提前);
				if (提前请求可投(请早) && String(请早?.会话 ?? "") === String(sessionId)) {
					if (state.排单.get(sessionId)?.来源 !== "提前待投") {
						state.排单.set(sessionId, { at: now, 来源: "提前待投", requestId: 请早.requestId ?? null });
					}
				} else if (state.排单.get(sessionId)?.来源 === "提前待投") {
					state.排单.delete(sessionId); // 请求已经不在等我们了
				}
			} catch {
				/* 立标记失败不许挡别的路 */
			}
			if (state.inflight.has(sessionId)) return;
			// 已排单 / 已在压：这一格有人管，不许再排第二份。但「提前待投」这个标记本来就是
			// 给钟用的，不是「已经排过了」，不许拿它把这一趟该投的单挡掉。
			if (reservePending.has(sessionId)) return;
			const 排 = state.排单.get(sessionId);
			if (排 !== undefined && 排.来源 !== "提前待投") return;
			// 第 18 轮：重启 / 结果不明的收尾。先把遗留的「压缩中 / 待核」拿日志核一次。
			// 核要起一个 python，所以只有真看见遗留态才按 60 秒节流（核不出来退 5 分钟一次）；
			// 没有遗留就只是一次文件读，不节流——否则「刚压完、账没落下」的下一趟会被干等一分钟。
			if (cwd提前 !== null && now >= (state.遗留下次.get(sessionId) ?? 0)) {
				const 收 = 结遗留请求(cwd提前, sessionId);
				if (收 !== null) {
					warn(`提前压缩重启核对：${收.结论}${收.说 === "" ? "" : `（${收.说}）`}`);
					state.遗留下次.set(sessionId, now + (收.改 === true ? 60_000 : 5 * 60_000));
				}
			}
			// 2026-12-05 提前压缩：请求已经封存（四样齐）就立刻投单，不等水位到 force、也不吃冷却。
			// 这是显式触发那条路；重复进来由 state.inflight 挡，一次交接只压一次。
			// 第 18 轮（龙娘）：这一支**放在 wmAutoHandover / paused 之前**——
			// 那两个开关管的是水位那条路，不许把木木的显式请求吞掉。
			let 请求提前 = null;
			try {
				请求提前 = 读交接请求(cwd提前);
			} catch {
				请求提前 = null;
			}
			if (提前请求可投(请求提前) && String(请求提前.会话 ?? "") === String(sessionId)) {
				state.待投.delete(sessionId);
				// 2026-12-11 01:38（龙娘 C 轮裁定）：显式提前请求要有**可见的待投状态**，
				// 这样低于 force、接单之后不再有工具或 idle 事件时，轻量钟也能把它捡起来。
				// 复用排单记录（不另造队列）；来源标「提前待投」，钟只唤醒到期的这一种。
				state.排单.set(sessionId, { at: now, 来源: "提前待投", requestId: 请求提前.requestId ?? null });
				try {
					state.lastHandover.set(sessionId, now);
					void runHandover(agent, sessionId, `switchman-req-${请求提前.requestId ?? "x"}-${now}`, undefined, "manual");
				} catch {
					/* fail-open: 装配回调里不许抛 */
				}
				return;
			}
			// 请求真没了 / 已结，就别再替它守着了；准备中、待压缩、压缩中都还该等。
			if (state.待投.has(sessionId)) {
				const 原 = 读交接请求原始(cwd提前);
				if (原 === null || 原.状态 === "已结") state.待投.delete(sessionId);
			}
			if (readBool(config.wmAutoHandover, true) !== true) return;
			if (state.paused.has(sessionId)) return;
			if (now - (state.lastHandover.get(sessionId) ?? 0) < HANDOVER_COOLDOWN_MS) return;
			const used = measureNow(ctx, agent);
			if (used === null || levelOf(used, readThresholds(config)) !== "force") return;
			// 开关只读一次：作业单说的和真执行的那条必须是同一条路（同一轮里设置被改也不许分叉）
			const shell = readBool(config.wmNewSessionHandover, false);
			// 2026-12-11 00:53 木木当场撤掉「到线不抢轮」（2026-11-19 那条**作废**）。
			// 他的原话：任务令发完就该直接调压缩程序，不许「等一会」。他盯着左上角看不见
			// 动静、以为没启动，实际单子挂在待投里等这一轮收尾——这一等就是几十秒到几分钟。
			// 现在不管 idle 监听挂没挂上，一律当场投；抢一轮的代价小于让他干等。
			// 2026-12-11（龙娘裁定）：排单先立起来，再投——投到的是同一个调度入口。
			state.排单.set(sessionId, { at: now, 来源: "到线" });
			if (state.reserveIdleUnavailable === true) {
				warn("到线：idle 监听没挂上，这次当场投（老行为）");
			} else {
				warn("到线：当场投（不再挂待投等这一轮收尾）");
			}
			deliverReserveHandover(agent, sessionId, used, shell);
			return;
		} catch {
			/* fail-open: the banner still reports force */
		}
	};

	// 装配期也能检查一次：装配期不再进交接（2026-12-08，水位行不投）。
	// 纯聊天没有工具往返，idle 才第一次把到线单挂上；人要是说完不再开口，没有下一次 idle。
	// 这只钟做两件事，都不抢还在跑的交接（inflight 直接跳过）：
	//   · 会话已经 idle：把挂着的单子投出去。
	//   · agent/status 挂不上（reserveIdleUnavailable）：状态表永远是空的，单子也挂不住
	//     （maybeAutoHandover 见到这个闩是当场投、不进 reservePending）。只放宽 idle 判据捡不到单，
	//     所以钟上去叫 maybeAutoHandover，退回「宁可抢一轮」的老行为。壳是水位行记下来的。
	// 手动提前交接仍在 maybeAutoHandover 里认 交接请求.json，不进 reservePending。
	// 2026-12-11（龙娘裁定）：15 秒是**检查节拍**，不是「15 秒内一定开压」的承诺。
	// 这只钟只做轻量漏触发检查：只看 state.登记会话 里还活着的顶层壳，加上内存里的
	// 用量/阈值/暂停/在途/排单/退避；**不扫盘、不在钟回调里读 交接请求.json、不起 python**。
	// 命中 force 且确实没人管时，只投到同一个调度入口（deliverReserveHandover），
	// 材料、对账、认领都由那个入口统一做，不在这儿另开一套。
	const RESERVE_QUIET_MS = 交接时缝.兜底节拍毫秒;
	const 到线兜底钟 = setInterval(() => {
		try {
			// 2026-12-11 01:39（龙娘 C 轮裁定）：显式提前请求的待投**不受 force 阈值和
			// wmAutoHandover 开关约束**——那个开关管的是水位那条路，显式请求走它自己的既定授权。
			// 只在「已登记待投 + 没在途 + 过了退避」时读一次请求文件；读到不再「待压缩」就摘标记。
			// 这就是「轻量钟只唤醒到期工作」，不是另开一条队列，也不是每拍扫全盘。
			const now0 = Date.now();
			for (const [sid, 条] of [...state.排单.entries()]) {
				if (条?.来源 !== "提前待投") continue;
				try {
					if (state.inflight.has(sid)) continue;
					const 甲 = state.登记会话.get(sid);
					const cwd甲 = typeof 甲?.session?.header?.cwd === "string" ? 甲.session.header.cwd : "";
					if (cwd甲 === "") {
						state.排单.delete(sid);
						continue;
					}
					const 退避甲 = state.退避到.get(sid);
					if (退避甲 !== undefined && now0 < 退避甲) continue;
					const 请甲 = 读交接请求(cwd甲);
					if (!提前请求可投(请甲) || String(请甲?.会话 ?? "") !== String(sid)) {
						state.排单.delete(sid); // 它已经不在等我们了，摘掉标记
						continue;
					}
					// 2026-12-11 02:00（龙娘裁定）：这里原来打的是内存里排单登记的旧 requestId，
					// 跟这一趟实际投的盘上现号对不上，取证会误导。改打 `请甲.requestId`。
					warn(`显式提前：到期补投一次（${请甲.requestId ?? "?"}）`);
					void runHandover(甲, sid, `switchman-req-${请甲.requestId ?? "x"}-${now0}`, undefined, "manual");
				} catch (error) {
					warn(`显式提前：这一格补投出错（不影响别的壳）：${error?.message ?? error}`);
				}
			}
		} catch {
			/* fail-open：显式补投这一段不许把钟带崩 */
		}
		try {
			if (readBool(config.wmAutoHandover, true) !== true) return; // 默认水位路关着就整只钟不动
			const now = Date.now();
			for (const [sessionId, agent] of [...state.登记会话.entries()]) {
				try {
					if (agent?.session === undefined) {
						state.登记会话.delete(sessionId); // 壳没了：下一拍不再看它
						continue;
					}
					if (state.paused.has(sessionId)) continue; // 暂停的壳一律不叫醒
					// 已排单、或原调用在途：这一格已经有人管，兜底不许再排一份
					if (state.排单.has(sessionId) || state.inflight.has(sessionId)) continue;
					// 冷却按结果算：明确未发起过（官方 busy 拒）只认 30 秒短退避，
					// 其余（含成功）走十分钟长冷却。冷却到期**不是**重压许可——
					// 在途/未确认在上面就被挡掉了，拿不到凭据的交给尝试账与 reconcile 接手。
					const 退避到 = state.退避到.get(sessionId);
					const 冷却到 =
						退避到 !== undefined
							? 退避到
							: (state.lastHandover.get(sessionId) ?? 0) + HANDOVER_COOLDOWN_MS;
					if (now < 冷却到) continue;
					const used = measureNow(ctx, agent);
					if (used === null || levelOf(used, readThresholds(config)) !== "force") continue;
					// 命中：排单先立起来，再投同一个入口（不留「已排队但还没 inflight」那条缝）
					state.排单.set(sessionId, { at: now, 来源: "兜底" });
					warn(`到线兜底：force 档但没人在压，补投一次（~${used}）`);
					deliverReserveHandover(agent, sessionId, used, readBool(config.wmNewSessionHandover, false));
				} catch (error) {
					warn(`到线兜底：这一格出错（不影响别的壳）：${error?.message ?? error}`);
				}
			}
		} catch {
			/* fail-open：兜底钟不许抛 */
		}
	}, RESERVE_QUIET_MS);
	if (typeof 到线兜底钟?.unref === "function") 到线兜底钟.unref();

	// 缺项等补齐的兜底钟（第 18 轮：30 秒轮询改成「事件唤醒 + 低频兜底」）。
	// 事件那一路是现成的：工具往返一次、idle 一次，都会进 maybeAutoHandover。装配期不进。
	// 这里只管一件事——真等到没人动（纯聊天、半天不调工具）也别把请求挂死。
	// 只扫「在等补齐」的那几个壳，没人在等就一行都不做。
	const 等补齐钟 = setInterval(() => {
		if (state.待投.size === 0) return;
		for (const agent of [...state.待投.values()]) {
			try {
				maybeAutoHandover(agent);
			} catch {
				/* fail-open：兜底钟不许抛 */
			}
		}
	}, 5 * 60_000);
	if (typeof 等补齐钟?.unref === "function") 等补齐钟.unref();

	// 2026-12-08 第一刀（报时无任务）：把 `起日审后台刷新` 从 `switchman:now` 装配热路径移到
	// 独立 60 秒低频巡检定时器，按缓存年龄 >= REVIEW_EVERY_MS 触发，绝不阻塞也不污染报时 provider。
	const REVIEW_POLL_MS = 60_000;
	const 日审巡检钟 = setInterval(() => {
		if (日审见过的cwd.size === 0) return;
		for (const cwd of [...日审见过的cwd]) {
			try {
				const 锚 = 读日审锚点判定(cwd);
				if (锚.hasAnchor && 锚.due) {
					try {
						起日审重建(cwd);
					} catch (error) {
						warn(`日审重建起不来（不影响这一轮）：${error?.message ?? error}`);
					}
				}
				const 缓存 = 读日审缓存(cwd);
				if (Date.now() - 缓存.at >= REVIEW_EVERY_MS) 起日审后台刷新(cwd);
			} catch {
				/* fail-open：日审巡检钟不许抛 */
			}
		}
	}, REVIEW_POLL_MS);
	if (typeof 日审巡检钟?.unref === "function") 日审巡检钟.unref();

	// --- B+C. post-execute: account reads, cap-warn, trigger handover --------
	ctx.on("tools/post-execute", (exec, result, next) => {
		try {
			const pendingSid = sessionIdOf(exec?.agent);
			// 先取「这一趟之前」的单子：同一次调用里 maybeAutoHandover 刚挂的那张不算「多等的那一趟」。
			// 不这么分，刚挂上的单会被自己这一趟算成已经多等了，到线当场投，把这一轮掐断。
			const before = pendingSid === null ? undefined : reservePending.get(pendingSid);
			maybeAutoHandover(exec?.agent);
			// 到线待投的兜底（2026-11-19 木木定的上限）：挂上之后再回来一趟工具往返还没收尾，
			// 就按老行为立刻投——「只等这一轮收尾，最多再多等一次工具往返」，不许无限等。
			// 判据 >= 且只数「这一趟之前就挂着」的那张：上一趟就挂着的，这一趟到点就投；
			// 这一趟里面刚挂上的留给下一趟或 idle，不在这里把自己投出去。
			try {
				const pending = pendingSid === null ? undefined : reservePending.get(pendingSid);
				if (pending !== undefined && pending === before) {
					pending.rounds += 1;
					if (pending.rounds >= RESERVE_DEFER_TOOL_ROUNDS) {
						flushReservePending(exec.agent, pendingSid, "到线那一轮已经多等了一趟工具往返（按老行为立刻投）");
					}
				}
			} catch (error) {
				warn(`到线不抢轮：工具往返兜底出错（不影响这一轮）：${error?.message ?? error}`);
			}
			const sessionId = sessionIdOf(exec?.agent);
			if (sessionId !== null && ACCOUNT_TOOLS.has(exec?.name ?? "")) {
				const entry = accountRead(state, sessionId, resultTokens(result));
				if (GATED_TOOLS.has(exec.name) && !state.paused.has(sessionId)) {
					const budget = readNumber(config.wmReadBudgetTokens, 3000);
					const ceiling = budget * CEILING_MULTIPLE;
					const used = measureNow(ctx, exec.agent);
					const th = readThresholds(config);
					if (
						entry.used >= ceiling &&
						used !== null &&
						(levelOf(used, th) === "hard" || levelOf(used, th) === "force") &&
						readString(config.wmDenyMode) !== "deny" &&
						Array.isArray(result?.content)
					) {
						return {
							kind: "accept",
							content: [
								...result.content,
								{
									type: "text",
									text: `[SWITCHMAN:WATERMARK] read budget exceeded this turn (used ${Math.round(entry.used)}/${Math.round(ceiling)} tokens) — further reads may be denied; wrap up or delegate the remaining reading.`,
								},
							],
						};
					}
				}
			}
		} catch (error) {
			warn(`post-execute accounting failed: ${error?.message ?? error}`);
		}
		return next();
	});

	// --- B. pre-execute: deny over-budget reads at tier >= hard --------------
	ctx.on("tools/pre-execute", (exec, next) => {
		try {
			if (!GATED_TOOLS.has(exec?.name ?? "")) return next();
			const sessionId = sessionIdOf(exec?.agent);
			if (sessionId === null || state.paused.has(sessionId)) return next();
			const budget = readNumber(config.wmReadBudgetTokens, 3000);
			if (turnUsed(state, sessionId) < budget * CEILING_MULTIPLE) return next();
			const used = measureNow(ctx, exec.agent);
			if (used === null) return next();
			const level = levelOf(used, readThresholds(config));
			if (level !== "hard" && level !== "force") return next();
			if (readString(config.wmDenyMode) !== "deny") return next();
			const ceiling = budget * CEILING_MULTIPLE;
			return {
				kind: "deny",
				reason:
					`[SWITCHMAN:WATERMARK] read budget exhausted this turn (used ${Math.round(turnUsed(state, sessionId))}/${Math.round(ceiling)}).` +
					` Wrap up, or delegate the remaining reading.`,
			};
		} catch (error) {
			warn(`read gate failed open: ${error?.message ?? error}`);
			return next();
		}
	});

	// --- turn reset: a claimed inbox batch starts a fresh accounting turn ----
	ctx.on("agent/inbox/claimed", (payload) => {
		const sessionId = sessionIdOf(payload?.agent);
		if (sessionId !== null) {
			state.readUsed.delete(sessionId);
			// 新的一轮：把 NOW 的冻结点清掉，这一轮第一次装配时重新取钟。
			state.turnNow.delete(sessionId);
		}
	});

	// --- D. /ctx-pause, /ctx-resume, /ctx-handover ----------------------------
	ctx.commands.register({
		name: "ctx-pause",
		description: "Pause dsh-switchman watermark enforcement for this session (measurement continues).",
		handler: (invocation) => {
			const sessionId = sessionIdOf(invocation?.agent);
			if (sessionId === null) return { kind: "error", text: "/ctx-pause: no active session" };
			state.paused.add(sessionId);
			return {
				kind: "success",
				text: "[SWITCHMAN:WATERMARK] paused for this session — measurement continues, enforcement off. /ctx-resume restores it.",
			};
		},
	});
	ctx.commands.register({
		name: "ctx-resume",
		description: "Resume dsh-switchman watermark enforcement for this session.",
		handler: (invocation) => {
			const sessionId = sessionIdOf(invocation?.agent);
			if (sessionId === null) return { kind: "error", text: "/ctx-resume: no active session" };
			const wasPaused = state.paused.delete(sessionId);
			return {
				kind: "success",
				text: wasPaused
					? "[SWITCHMAN:WATERMARK] resumed for this session — thresholds and the read budget apply again."
					: "[SWITCHMAN:WATERMARK] was not paused; enforcement continues.",
			};
		},
	});
	ctx.commands.register({
		name: "ctx-handover",
		description: "Trigger a full context handover for this session now (backup fork + document + compaction + continuation).",
		handler: (invocation) => {
			const agent = invocation?.agent;
			const sessionId = sessionIdOf(agent);
			// 开关开 → 真换壳（新会话接手）；关 / 无会话 → 维持原来的压缩交接
			return readBool(config.wmNewSessionHandover, false) && sessionId !== null
				? runShellHandover(agent, sessionId, measureNow(ctx, agent))
				: runHandover(agent, sessionId, invocation?.commandId, invocation?.signal, "manual");
		},
	});

	// --- E. ctx_handover: the agent-callable front door to the same
	// four-step handover. The definition uses the register-level shape —
	// bare ctx.tools.register does not run defineTool's DSL compilation,
	// so parameters is a full object-root JSON Schema — and registers
	// best-effort: a validation rejection only skips the tool, never the
	// plugin. execute returns
	// fast on purpose — awaiting the compaction here would keep the agent
	// busy and starve the idle-only /compact — so the flow runs detached
	// and the result tells the model to end its turn immediately.
	try {
		ctx.tools?.register?.({
			name: "ctx_handover",
			description:
				"Trigger a full dsh-switchman context handover for this session NOW: fork a dormant backup session, write the handover document, compact this session at the idle boundary, then wake it to fill in the document and continue the task. Call it when the watermark banner reaches the force tier or the user asks for a handover, then END the turn immediately.",
			parameters: {
				type: "object",
				properties: {
					reason: {
						type: "string",
						description: "Why the handover is triggered now (e.g. 'force tier watermark reached', 'user request'). Optional.",
					},
				},
			},
			output: {
				schema: { type: "string" },
				render: (_args, value) => [{ type: "text", text: value }],
			},
			async execute(_args, exec) {
				const agent = exec?.agent;
				const sessionId = sessionIdOf(agent);
				// 2026-12-08 第五刀（N5）：已在途时不重复调度，也不向模型谎报 scheduled。
				if (sessionId !== null && state.inflight.has(sessionId)) {
					return "[SWITCHMAN:WATERMARK] a handover is already in progress for this session — no duplicate handover scheduled. End this turn and wait for the running handover to finish.";
				}
				// No exec.signal here on purpose: the compact must outlive the
				// calling turn, and a turn-scoped AbortSignal could abort it.
				// 开关开 → 真换壳（新会话接手）；关 / 无会话 → 维持原来的压缩交接
				(readBool(config.wmNewSessionHandover, false) && sessionId !== null
					? runShellHandover(agent, sessionId, measureNow(ctx, agent))
					: runHandover(agent, sessionId, `switchman-tool-${sessionId ?? "session"}-${Date.now()}`, undefined, "tool")
				).then(
					(result) =>
						ctx.logger?.[result?.kind === "error" ? "warn" : "info"]?.(
							`dsh-switchman: ${result?.text ?? "handover ended"}`,
						),
					(error) => warn(`ctx_handover handover crashed: ${error?.message ?? error}`),
				);
				return "[SWITCHMAN:WATERMARK] ctx_handover scheduled: backup fork + handover document + compaction + continuation are running. END this turn now — reply briefly and call no more tools, so the compaction lands at the idle boundary. Your closing line must tell the user the handover is running in the background and will continue automatically (the session-header badge shows the live state) — otherwise the GUI looks idle during fork+compact.";
			},
			presentCall: (args) => ({
				card: "generic",
				title: "Switchman context handover",
				kind: "other",
				rawInput: args,
			}),
		});
		state.handoverTool = "ctx_handover";
	} catch (error) {
		warn(`ctx_handover tool registration failed: ${error?.message ?? error}`);
	}
}

/* ── 答问优先 ────────────────────────────────────────────────────────────
 * 2026-11-06 木木定的规矩：换壳进来的第一个动作必须是**回答上一轮他最后那一句**。
 * 新壳是被那句提问叫出来的，他还没等到答案，先去做自检、认领落点、报三样，等于
 * 把他的提问吞了。
 *
 * 为什么非落进程序：新壳进门只读「三样」（轴 / 接力 / 原文夹子）和这块注入，
 * **它不会去读 `记忆\流程与做法.md` 这类记忆文件**——写在那儿等于没写。
 *
 * 三条底线（下面三个渲染器共同保证）：
 *  ① 原话照抄、一字不改，且是那一块的第一行；
 *  ② 紧跟着一句硬要求：先答问，自检/认领/核三样排在答完之后；
 *  ③ 摘不到原话就显式认账——「原话没取到（原因）」，不许拿概括、摘要、时间线
 *     冒充，也不许整块省掉（2026-11-06 木木：「拿不到要说清，不许静默省略」）。
 */
const ANSWER_FIRST_RULE =
	"这一轮不管手上有什么，先把这一问答了 / 把它答应的事办掉；自检、认领、核三样排在答完之后，不许当开场白。";
const ANSWER_FIRST_ORDER =
	"顺序钉死：先答上一问 → 再做自检 → 再报落点。答问在最前面，自检和报落点排在答完之后，不许拿它们当开场白。";

/** 答问那一块的标题 + 正文行。交接文档、注入块、首条消息、到线叫醒共用这一份措辞，
 *  免得四处各写一套、改一处漏三处。 */
function answerFirstParts(wood, why) {
	if (wood && typeof wood.text === "string" && wood.text.trim() !== "") {
		const meta =
			[wood.time, wood.kind].filter((x) => typeof x === "string" && x !== "").join("，") || "时间来源不详";
		return {
			title: "第一件事：先答这一问（上一轮最后一句原话，一字未改）",
			lines: [`「${wood.text}」（${meta}）`, ANSWER_FIRST_RULE, ANSWER_FIRST_ORDER],
		};
	}
	const reason = typeof why === "string" && why.trim() !== "" ? why.trim() : "原因不明";
	return {
		title: `第一件事：先答这一问 —— 原话没取到（${reason}）`,
		lines: [
			"这一块没有能抄的原话：程序没取到上一轮对方最后那一句。不许拿概括、摘要、时间线或别的句子冒充它，也不许把这一块省掉往下走。",
			"先把它补上：`python .dsh-switchman\\v3\\run\\main\\main.py 摘原话 <会话号> --机器`，或者直接从 `~\\.dsh\\sessions\\...\\session.v4.jsonl.zstd` 里把最后一条原话抄出来；抄到之后先答它，再自检。",
			ANSWER_FIRST_RULE,
			ANSWER_FIRST_ORDER,
		],
	};
}

/** 注入块 / 首条消息里用的那一块（【】标题 + 正文）。 */
function formatAnswerFirstBlock(wood, why) {
	const { title, lines } = answerFirstParts(wood, why);
	return [`【${title}】`, ...lines].join("\n");
}

/** 交接文档开头那一块（## 小标题 + 正文）。文档里它必须排在元信息和三样之前。 */
function renderAnswerDocSection(wood, why) {
	const { title, lines } = answerFirstParts(wood, why);
	return [`## ⓪ ${title}`, "", ...lines].join("\n");
}

/** 新会话首条消息：日期标签 + 答问块 + 注入块 + 交接文档指针 + 换壳说明。
 *  第一行必须是日期标签：`shell-check.py` ① 拿它核「首条首行有没有日期」，
 *  宿主也拿首条消息起会话标题（标签下面第一块才是「先答这一问」，那是内容）。
 *  纯函数：不碰磁盘、不碰 ctx，试卷直接拿它造一份首条消息来核。 */
function shellFirstMessage(docFile, used, inject, label, docState) {
	const answer =
		typeof inject?.answer === "string" && inject.answer !== ""
			? inject.answer
			: formatAnswerFirstBlock(null, "注入块没生成，原话没带上");
	const body = typeof inject?.body === "string" ? inject.body : "";
	const lines = [];
	if (typeof label === "string" && label !== "") lines.push(label, "");
	lines.push(answer, "");
	lines.push("你是二夏，接着上一个会话干。");
	if (body !== "") {
		lines.push(
			"下面这块是按上一轮最后一条流水取的料（常设/接力里对得上的小节 + 以前怎么做的段），先看它；不够再读 记忆\\接力.md 全文。",
		);
		lines.push("");
		lines.push(body);
		lines.push("");
	} else {
		lines.push(`注入块这次没生成：先读 记忆\\接力.md 和 记忆\\常设.md，再看 ${docFile}。`);
	}
	lines.push(
		docState === null || docState === undefined || docState.gaps.length === 0
			? `交接文档 ${docFile}（task state 那节我填了目标/做完的/下一步）。`
			: `交接文档 ${docFile}：**task state 那五栏是空的，不是漏填——换壳这条路不叫醒旧壳（设计如此）。** 别把这五栏当交代，要接的事看文档里「换壳自述」那块、注入块、以及 \`记忆\\接力.md\` 顶部那一段；三样里没写的那几项，先去核再动手。`,
	);
	lines.push(
		"自检（换壳自检三项 / 认领落点）同样排在答完这一问之后：`python .dsh-switchman\\run\\shell-check.py` 什么时候跑都行，但不许排在答问前面，也不许拿它当开场白。",
	);
	lines.push(`上一轮 ~${used ?? "?"} tokens 到 force 档主动换壳，别重复已确认死路。`);
	return lines.join("\n");
}

/** 把摘到的「最后那一句」排成到线叫醒里的一段（纯函数，方便自测）。
 *  wood 为 null = 没摘到（why 说明为什么，写进这一块，不许静默）；owed 为 null = 这句已经答过、不用记账。 */
function formatWoodBlock(wood, owed, why) {
	if (!wood || typeof wood.text !== "string") {
		const reason = typeof why === "string" && why.trim() !== "" ? why.trim() : "原因不明";
		return `    （原话没取到（${reason}）——这一块不许拿概括、摘要或别的句子冒充它；先自己从会话原文里把那一句找出来，找到之前别写时间线、别报落点。）`;
	}
	const shown = wood.text.length > 400 ? `${wood.text.slice(0, 400)}…` : wood.text;
	const head = `    「${shown}」（${wood.time || "时间不详"}，${wood.kind || "来源不详"}）`;
	if (owed === null) return `${head}\n    这句后面已经有回话了，不算欠答；照旧原样抄进时间线就行。`;
	return owed
		? `${head}\n    这句还悬着（后面没有二夏的回话），程序已经同时记进欠答清单：下一段每一步都顶在上下文最前面，跑不丢。你只负责把它原样写进这一段时间线。`
		: `${head}\n    这句还悬着（后面没有二夏的回话），但清单没记上——把它原样写进时间线，别让它断在这一段。`;
}

/** 这一趟到线走哪条路：程序读「到线自动换壳」这个开关定，模型不许自己猜
 *  （木木 2026-11-06 02:4x：「你得看那个东西开没开，才能决定压缩还是换壳」）。
 *  shell=true 换壳（新壳接手，旧壳不压）；false 压缩（同一个壳接着干）。 */
function formatRouteLine(shell) {
	return shell === true
		? "这一趟到线走的是换壳：程序会开一个新壳接手，这一壳写完三样就停，不压缩。开关程序读过了，你别自己改主意。"
		: "这一趟到线走的是压缩：程序会把这个壳压成摘要、原壳接着干。写完三样就停。开关程序读过了，你别自己改主意。";
}

/** 到线那条作业单的模板（模块级，方便单独自测语法和占位符是否都被替换）。
 *  措辞不许引用我们家的文件名：白纸用户没有 接力.md / 现场.md，插件要自带骨架。
 *  顺序（2026-11-06 木木定，压缩路同样适用）：先答上一问 → 再做自检 → 再报落点。
 *  以前这份作业单一上来就叫「先写三样」，把对方最后那句话晾在一边——新壳/下一段
 *  接手时第一件事就成了自检，提问被吞。现在答问顶在 ⓪，自检降到 ①。 */
const RESERVE_NUDGE_TEXT = [
	"[程序] 这条不是木木发的，是 switchman 插件在上下文到线那一步自动投下来的作业单。它不算他的提问，也不用回它——按下面做完就停，别把它当成他在跟你说话。",
	"[SWITCHMAN:RESERVE] 到线了（~{used} tokens），预留的那一段就是为这一刻留的。这一轮只做这一件事，别的全放下。",
	"{route}",
	"",
	ANSWER_FIRST_ORDER,
	"",
	"⓪ 先答上一问（这一轮的第一件事，排在自检前面）：下面这句是对方最后一句原话，一字未改。这一轮先把这一问答了、把它答应的事办掉。到线这一下没有答完整问题的余地，就先把这句原样发出去——发出去就算答完：",
	"「到线了，这里我先收尾：不是不想答，是到线了得先把这一段写下来，你这句话我记着，下一段接着聊。」",
	"答不完整的地方不许装作没这回事：把它记进欠答清单，下一段每一步都顶在最前面，下一段开场第一件事就是答它。",
	"",
	"⓪-0 程序已经从会话日志里从后往前把对方最后那一句摘出来了，一字未改，就在下面——不用再翻，也不许改写：",
	"{woodBlock}",
	"⓪-b 那句话里要是带着问题，就把它原样记进欠答清单：python .dsh-switchman\\v3\\run\\main\\main.py 欠答 记 \"<一字不改的原话>\"。到线这一下答不了整句——那就把上面那句收尾发出去，再记账；但不许让问题凭空消失。",
	"",
	"① 自检（答完之后才做）：动手之前先保住对方最后那一句原话，一字不改地抄下来（标明是原话、是谁说的），放进这一段的时间线里。别再概括、别改口气——原话一概括就不是他的意思了。",
	"①-b 这一段的时间线那一行——起止时间、做了什么、聊了什么、停在哪。只写这一行，别动同一天别的行，也别新建文件。",
	"② 交接的三行——上一轮干了什么 / 哪儿没做完卡在哪 / 接手怎么做。",
	"③ 交接文档的五栏——目标 / 做完的 / 在做 / 下一步 / 碰过的文件。",
	"④ 任务清单（`.dsh-switchman\\state\\任务清单.json`）——只在这一趟推一次，别的时候不碰：先拿这一轮**真做完**的事去清单里搜，搜到就把那条 `状态` 改成 completed，搜不到是正常的（当初可能没记），不追；再把这一轮**没做完**的补进去，每条挂到它卡住的那一站（`路径` 是字符串数组，比如 [\"衔尾蛇\",\"剪页\"]，深度不定）；`更新于` 写这一刀的时间，不写你写字的时间。只动这几样，别重排、别删条目。",
	"",
	"除了 ⓪ 那一句收尾，不许再答话、不许解释、不许开新活、不许反问要不要。写不出实情就写「判断不了」，一个字的空话都不许凑。",
	"这几样是下一个接手的人唯一的入口；你这一轮写没写，程序会去核文件，没写就不会放行（清单不进这道闸，但它的「更新于」会跟刀账对，比最近一刀旧就是这一刀漏推了）。",
].join("\n");

/**
 * 洞2/B（第 6 轮外审）：固定目标是否仍开。
 * 调 `run\钟段.py`（薄出口，逻辑全在 `钟索引.本段`），不另立事实源、不重写扫描器。
 * 判据：完整壳一致、status.状态=='已认'、status.未完===true、window.止 为 None。
 * `window.止` 已有值＝外部刀已经跨过这个目标——不许拿它去压当前新段，转对账/恢复。
 */
function 目标仍开(cwd, 本体壳, 已定起, 脚本路 = null) {
	// 2026-12-11 00:45（龙娘）：壳的身份只在这一处规范化——剥一次 `session-`、保留完整 UUID。
	// 之前调用点各截各的（8 位 / 完整），钟段前后两次回的形态又不一样，于是互相拒。
	// 规范后两边都按完整 UUID 全等比；短号照样不等、照样拒（不放宽、不撤校验）。
	const 规范壳 = (x) => String(x ?? "").replace(/^session-/u, "");
	const 壳 = 规范壳(本体壳);
	const 果 = swCall(cwd, ["--cwd", cwd, "--壳", 壳, "--已定起", String(已定起)], {
		script: 脚本路 ?? swPath(cwd, "run", "钟段.py"),
		timeout: 30_000,
	});
	// 第 8 轮外审：不许从 stdout 尾部捡一行 ok 就准压。退出 0、无进程错误、
	// 且 stdout 只有约定的一行 JSON，三样全对才算可判；其余都当「不可判」。
	if (果?.error) {
		return { 开: false, 因: `钟段进程出错：${String(果.error?.message ?? 果.error).slice(0, 200)}` };
	}
	if (果?.status !== 0) return { 开: false, 因: `钟段退出码 ${果?.status}` };
	const 行们 = String(果?.stdout ?? "")
		.trim()
		.split("\n")
		.filter((x) => x.trim() !== "");
	if (行们.length !== 1) {
		return { 开: false, 因: `钟段输出应只有一行 JSON，实际 ${行们.length} 行` };
	}
	let 事实;
	try {
		事实 = JSON.parse(行们[0]);
	} catch {
		return { 开: false, 因: "钟段输出不是 JSON" };
	}
	if (事实?.ok !== true) return { 开: false, 因: `钟段说：${事实?.错 ?? "没有 ok"}` };
	const 窗 = 事实.window ?? {};
	if (规范壳(窗.壳) !== 壳) {
		return { 开: false, 因: `钟段给的壳 ${窗.壳} 不是 ${壳}` };
	}
	// 第 10 轮外审：固定目标验收——请求起和 window.起 都必须是安全整数毫秒，且严格相等。
	// 同壳的别的开窗、缺起、字符串/浮点/布尔起，全部拒；这里不许按秒自动换目标
	// （旧秒级规范化只在准备阶段做一次并升版本）。
	const 请求起 = Number(已定起);
	if (typeof 已定起 !== "number" || !Number.isSafeInteger(请求起) || 请求起 <= 0) {
		return { 开: false, 因: `请求起点不是安全整数毫秒：${String(已定起)}（${typeof 已定起}）` };
	}
	const 窗起 = Number(窗.起);
	// 严格：字符串 "111" 也是拒——不能先 Number 再判，那会把 "111" 放进来。
	if (typeof 窗.起 !== "number" || !Number.isSafeInteger(窗起) || 窗起 <= 0) {
		return { 开: false, 因: `钟段返回的起点不是安全整数毫秒：${String(窗.起)}（${typeof 窗.起}）` };
	}
	if (窗起 !== 请求起) {
		return { 开: false, 因: `钟段返回的起点 ${窗起} 不等于封存目标 ${请求起}（不许自动换目标）` };
	}
	const 态 = 事实.status ?? {};
	if (态.状态 !== "已认") {
		return { 开: false, 因: `目标状态是「${态.状态}」，不敢当它还是这一段` };
	}
	// 严格 null：缺字段（undefined）也算「不敢认它没关」。
	if (窗.止 !== null) {
		return { 开: false, 因: `外部刀已经跨过这个目标（止 ${String(窗.止)}），不压当前新段` };
	}
	if (态.未完 !== true) return { 开: false, 因: "目标已经不是「未完」" };
	return { 开: true, 窗 };
}

/**
 * 洞1 补齐（第 7 轮外审）：host 压前复核「已补快照」。
 * 四样必须一个不少、结构完整——旧的 b438 只有两项，不许当四样封存通过。
 * 路径按**请求绑定的 workspace cwd** 解析（Python 补快照用的是工作区 cwd，不是 Node 进程 cwd）。
 * 空文件、读不到、sha 跟补时记的不一致，三种都算坏。
 */
function 复核已补快照(请求, cwd) {
	const 已补 = 请求?.已补;
	if (已补 === undefined || 已补 === null || typeof 已补 !== "object") {
		return "没有已补记录（四样一样都没交）";
	}
	for (const 名 of ["轴", "接力", "清单", "针单"]) {
		const 记 = 已补[名]?.快照;
		if (!记 || typeof 记.路径 !== "string" || typeof 记.sha256 !== "string") {
			return `缺 ${名}（四样必须逐项交齐，老请求不算封存通过）`;
		}
		let 文;
		try {
			文 = readFileSync(cwd === null || cwd === undefined ? 记.路径 : resolve(cwd, 记.路径));
		} catch {
			return `${名} 的快照读不到：${记.路径}`;
		}
		if (文.length === 0) return `${名} 的快照是空文件`;
		if (createHash("sha256").update(文).digest("hex") !== 记.sha256) {
			return `${名} 的快照在封存/补之后变过，跟记录不一致`;
		}
	}
	return null;
}

/**
 * 2026-12-05 提前压缩（四轮定稿）；2026-12-11（龙娘裁定）补：契约已改成显式模式。
 * 只看「状态 === 待压缩」就返回 true；准备中、压缩中、已结都不投。
 * 模式（提前 / 封存）不影响这一格：封存要不要四样齐、补没补，由准备链按模式自己判，
 * 提前模式本来就不要求四样交齐——别在门口按旧语义再加一道闸。
 * 纯函数，放在模块顶层是为了单跑测试能直接喂对象。
 */
function 提前请求可投(请求) {
	return 请求 !== null && typeof 请求 === "object" && 请求.状态 === "待压缩";
}

/** 把真数据填进作业单模板。用函数式 replace，用户原话里带 `$&` 之类也不会被当成替换语法。 */
function fillReserveTemplate(template, { used, shell, wood, owed, why }) {
	return String(template)
		.replace("{used}", () => String(used ?? "?"))
		.replace("{route}", () => formatRouteLine(shell))
		.replace("{woodBlock}", () => formatWoodBlock(wood, owed, why));
}

export {
	提前请求可投, // 提前压缩：这份请求该不该投单（纯函数，单跑测试用）
	ANSWER_FIRST_ORDER,
	ANSWER_FIRST_RULE,
	answerFirstParts,
	applyContextWatch,
	axisRelayVerdict, // 单跑测试用（等轴接力的判据本体）
	axisWakeVerdict, // 单跑测试用（轴叫醒「同一段只叫一次」的判据本体）
	waitForAxisRelay, // 单跑测试用（两轮等待的分支）
	// 2026-12-08 T2：三处判据单独导出，夹具直接打边界（跟 waitForAxisRelay 同一条理由）。
	段账本键, // 单跑测试用（等轴超时 / 到线丢单的账本键，天跟叫醒账一致）
	页匹配纸条, // 单跑测试用（重合度账 → 接力块那行「能修」小纸条）
	axisRelaySegment,
	axisRelayAxisLine,
	axisRelayRelayBlock,
	bucketKilo,
	fillReserveTemplate,
	formatAnswerFirstBlock,
	formatRouteLine,
	formatWoodBlock,
	PAUSED_LINE,
	PROTOCOL_ROOT_TEXT,
	PROTOCOL_SUB_TEXT,
	renderAnswerDocSection,
	renderOweContext,
	renderRootWatermark,
	renderSubWatermark,
	RESERVE_NUDGE_TEXT,
	shellFirstMessage,
	watermarkReading, // 查看水位（UI 只读读数，口径与注入行同一份）
	设交接时缝, // 只给假宿主/测试用：改交接路三条时长（走校验，不读环境变量）
	该删交接凭据, // 判据本体：compare-and-delete + 未决不释放（导出给测试打 A/B 边界）
};
