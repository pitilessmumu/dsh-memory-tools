/** 轴、接力两样（原文页压后切，不计这一关）的判据核心 —— 纯函数，无 ctx、无副作用：只读磁盘、只算，不写任何东西。
 *
 * 为什么要单独一个文件（2026-11-06 木木要的形态）：「写没写」这套判断以前散在
 * context-watch.js 的闭包里，改了判据没法单独验，只能等下一次真交接拿运气去赌。
 * 现在判据全在这儿、是一组能吃数据进、吐判决出的函数，考卷 `.dsh-switchman\qa\cases.json`
 * 加跑分程序 `.dsh-switchman\run\exam-triple.mjs` 每次改判据先跑一遍，必须全过。
 *
 * 2026-11-06「闸四洞」这一版治的四条（独立复审实测出来的，每条都在考卷里有对应 FAIL 样本）：
 *  一、轴永远是绿的：以前 `pickSegmentLine` 只从文件末尾倒着找「第一条像段行的行」，不验是不是
 *     **本趟这一段**——拿真轴文件配本壳会挑到上一段 03:25-03:34:42，判 PASS。现在段起点由调用方传
 *     （probeTriple 优先问轴脚本 `check` 的 start=，拿不到才用 armedAt 折算），行起点必须差 ≤3 分钟；
 *     内容判据也换了：三栏各自**去重后** ≥8 字，且整行内容至少命中一个锚（数字 / 反斜杠 / 斜杠 /
 *     BV 号 /「」引文 / 四个以上英文小写）。纯黑名单挡不住「见交接文档」「这栏没记下来」这类换说法。
 *  二、接力拿上一趟的块冒充：以前取 `blocks[0]`，而 `记忆\接力.md` 是累积文件（一堆旧块），
 *     mtime 又是全文件属性、程序每趟插段界块就刷成 now。现在只认标题时间与本趟段界差 ≤15 分钟的那块，
 *     多块时取标题时间最近的一块；程序写的 `## 段界（程序标）` 块照旧一个字都不算。
 *  三、原文跨零点必判没写：以前只查 `记忆\<localDate()>\` 这一天。现在段起点、终点各自按当地日期算，
 *     分别去 `记忆\<该日>\` 找夹子目录（`HH.MM-HH.MM` 先把 `.` 换成 `:`，容差 3 分钟），`start>end`
 *     当跨日不当非法；跨日时两端都要能找到、合计「对话」≥800 字。返回值多带一个 `note`，把
 *     「夹子还没切」和「切了但字数不够」分开——真实交接那一刻夹子本来还没切，日志得分得清。
 *  四、硬放行之后本会话永久免检：闸的键加上本趟段界（`gate:<kind>:<sessionId>:<HHMM>`），按段算；
 *     硬放行之后把这一段的键标成「已放行」，同一段不再拦第二次，下一段是新键、从头计。
 *
 * 判据一句话版：
 *  - 轴：`- HH:MM-HH:MM[:SS]` 起点是本趟那一段（±3 分钟），三栏人话去重后各 ≥8 字、有锚、
 *    不含程序占位词（`程序不知道|模型没写完|没留下这个字段|程序补|判断不了`）。
 *  - 接力：只认模型块（标题 `## 换壳交接 — 日期 时:分` / `## 压缩交接 — …`），标题时间与本趟段界
 *    差 ≤15 分钟，块内三行都在、去重后各 ≥8 字、有锚。mtime 不看（它是全文件属性，会骗人）。
 *  - 原文：两端各按当地日期去找对得上的夹子（±3 分钟），「对话」合计 ≥800 字。mtime 一律不看。
 *  - 原文页（探测器口径，2026-11-06 V3 加；2026-11-21 起压后切、不计入放行闸）：这一段的三份页文件都在（对话页非空），
 *    且页账（`.dsh-switchman\state\页账.json`，check-pages.py 核完写的）里这一段最近一次对账 ok=true。
 *    切不出原文就不放行——闸只核账，不现场 spawn python。
 *  - 闸：缺样挡一次，同一段第二次硬放行并记账，按段计不清零到下一段。
 */

import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { basename, dirname, join } from "node:path";

import { swPath } from "./ws-path.js";

/** 本趟段起点与轴那一行起点的允许误差（分钟）。
 *  2026-12-09 00:35（木木 2026-12-08 23:57 定：「起点条件放宽，终点我就不说了」）：3 → 15。
 *  认段只看起点差这一点，模型把 20:10:36 写成 20:02 不该判成「这一段没写」；
 *  终点那几条口径（不许早于本段起点、不许写未来）一个字没动。
 *  这一处是**唯一**一把尺：认行（pickSegmentLine）、判行（axisLineVerdict）、数行（数段行）都读它。 */
export const AXIS_START_TOLERANCE_MIN = 15;
/** 接力块标题时间与本趟段界的允许误差（分钟）。 */
export const RELAY_TITLE_TOLERANCE_MIN = 15;
/** 原文夹子里「对话」那部分至少要有这么多字，太少等于没写。 */
export const RAW_MIN_CHARS = 800;
/** 夹子目录名与这一段起止的允许误差（分钟）。 */
export const RAW_DIR_TOLERANCE_MIN = 3;
/** 轴上三栏人话，每栏**去重后**至少这么多字。 */
export const AXIS_MIN_FIELD_CHARS = 8;
/** 接力块里三行，每行**去重后**至少这么多字。 */
export const RELAY_MIN_FIELD_CHARS = 8;
/** 放行闸：缺样挡一次，多少秒后再来。 */
export const GATE_RETRY_MS = 45_000;
/** 放行闸：同一段允许挡几次（0 = 只挡一次，第二次硬放行）。
 *  2026-11-06 21:54 木木点了数：三样要分开写，接力一趟、轴一趟、文档头一趟，那是三趟；
 *  再算上「不知道这件事的人先撞一次墙、撞完才回过头去读门口那张纸（交接文档）」这一趟，
 *  一共给四趟——所以这里从 1 改成 3（挡三次，第四次硬放行走）。
 *  为什么现在敢给到三：叫醒已经落进账本（`state/journal.jsonl` 的 `axis` 行），
 *  同一段第二次以后不会再叫一遍模型、也不再等那 180 秒，一趟的代价从四分钟掉到几十秒。 */
export const GATE_BLOCK_MAX = 3;

/** 程序自己写进去的占位话。
 *  2026-11-06 22:31 改：以前是**字面命中就算占位**，于是我在轴行 / 接力块里**说**「判断不了」这四个字时，
 *  闸就把这一段判成没写——讨论这几个字不是占位。今晚 22:10 与 22:11 两次压缩就是被自己的闸挡在这里。
 *  现在只认「整段几乎只剩占位词」：抠掉这些词之后剩下的实字不足 `PLACEHOLDER_LEFTOVER_MAX` 个才算占位。 */
export const PROGRAM_PLACEHOLDER_RE = /程序不知道|模型没写完|没留下这个字段|程序补|判断不了/u;

/** 抠占位词用的全局限（`PROGRAM_PLACEHOLDER_RE` 没有 g，replace 只会换掉第一个）。 */
const PLACEHOLDER_STRIP_RE = /程序不知道|模型没写完|没留下这个字段|程序补|判断不了/gu;

/** 抠掉占位词、空白、标点符号之后还剩几个实字，少于这个数就算「整段都是占位话」。
 *  12 是拍出来的：一句「这一段真写不出来，上下文乱了看不清」是十几个字，得算写了；
 *  而程序自己贴的「判断不了」连标点只剩 4 个字，稳稳落在这条线下面。 */
const PLACEHOLDER_LEFTOVER_MAX = 12;

/** 这段人话是不是程序占位：命中占位词**且**几乎只剩占位词才算，只是提到这几个字的不算。
 *  @param {string} text 只看模型写的那几栏人话，别把 `[会话号]`、`｜用量：…` 这类机械尾巴算进去
 *  @returns {string|null} 命中的那个占位词（好让拒绝的话指名报出来）；不算占位就是 null */
export function placeholderWordOf(text) {
	const s = typeof text === "string" ? text : "";
	if (!PROGRAM_PLACEHOLDER_RE.test(s)) return null;
	const left = s.replace(PLACEHOLDER_STRIP_RE, "").replace(/[\s\p{P}\p{S}]/gu, "");
	if (left.length > PLACEHOLDER_LEFTOVER_MAX) return null;
	const m = PROGRAM_PLACEHOLDER_RE.exec(s);
	return m === null ? null : m[0];
}

/** 引用别人的话、给这几个字加注：这些括号里的字是在**说**那几个字，不是拿它们当整行内容。 */
const QUOTED_SPAN_RE = /「[^」]*」|『[^』]*』|“[^”]*”|"[^"]*"|（[^）]*）|\([^)]*\)/gu;

/** 这一栏人话是不是在「宣布判断不了」（而不是在说别的事、只是引用了这几个字）。
 *  2026-11-06 23:25 智谱复审抓到的误伤：『做了什么：把「判断不了」改判逻辑修了』
 *  命中字面又被 12 字线拦住，整段被当成占位 —— 那是描述修复本身的真行。
 *  所以规矩收成两条：抠掉引用之后，**开头就是占位词**，或者整段只剩占位词，才算宣布。
 *  只结尾带上、或句子中间提到这几个字的，都不算（「用户问判断不了为何挡闸」是真话）。
 *  @param {string} text 只看一栏的值，不要把 `做了什么：` 这类标签、`[会话号]` 这类机械尾巴算进去
 *  @returns {string|null} 命中的那个占位词；不算宣布就是 null */
export function placeholderDeclares(text) {
	const s = typeof text === "string" ? text : "";
	if (s === "" || !PROGRAM_PLACEHOLDER_RE.test(s)) return null;
	const bare = s.replace(QUOTED_SPAN_RE, " ");
	const head = bare.replace(/^[\s\p{P}\p{S}]+/u, "");
	const atHead = /^(?:程序不知道|模型没写完|没留下这个字段|程序补|判断不了)/u.exec(head);
	if (atHead !== null) return atHead[0];
	const left = bare.replace(PLACEHOLDER_STRIP_RE, "").replace(/[\s\p{P}\p{S}]/gu, "");
	if (left.length > 6) return null;
	const m = PROGRAM_PLACEHOLDER_RE.exec(bare);
	return m === null ? null : m[0];
}

/** 内容的「锚」：有一个就说明这段人话确实指到了具体东西，不是凑字。
 *  数字 / 反斜杠 / 斜杠 / BV 开头的编号 / 「」里的引文 / 四个以上连续英文小写。 */
export const CONTENT_ANCHOR_RE = /\d|\\|\/|BV[0-9A-Za-z]{4,}|「[^」]*」|[a-z]{4,}/u;

/** 本趟这一段的段行：`- [YYYY-MM-DD ]HH:MM-HH:MM[:SS]`。止时间必须是数字（`??` 解析不出来就是机械字段不齐）。
 *  日期组 2026-11-06 加：轴的正本按天分文件（`记忆\轴\<day>.md`），但主轴 `记忆\轴.md` 是多天混在一个列表里，
 *  没有日期就会把**隔天同钟点**的旧行认成本趟那一段。日期是**可选**的——历史轴行都不带日期，不认它们等于历史全废。 */
const RE_AXIS_LINE =
	/^-[ \t]+(?:[A-Za-z]{1,2}[ \t]+)?(?:(\d{4})-(\d{2})-(\d{2})[ \t]+)?(\d{1,2}):(\d{2})(?::(\d{2}))?[ \t]*[-–—][ \t]*(\d{1,2}):(\d{2})(?::(\d{2}))?/u;

/** 段行上带的日期 → `YYYY-MM-DD`；老行（没有日期组）给 null，调用方据此退回「只按起点差」的老口径。 */
const axisLineDay = (m) => (m[1] === undefined ? null : `${m[1]}-${m[2]}-${m[3]}`);
/** 模型写的接力块标题：`## 换壳交接 — …` / `## 压缩交接 — …`。
 *  `## 段界（程序标）· 压缩交接 — …` 不匹配——它是程序写的，一律不算。 */
const RE_RELAY_MODEL_TITLE = /^(换壳交接|压缩交接)/u;
/** 模型块标题里的「日期 时:分」。解不出来就当认不出是哪一趟（`03:1x` 这种就解不出来）。 */
const RE_RELAY_TITLE_TIME =
	/^(?:换壳交接|压缩交接)[\s—–-]*(\d{4})-(\d{2})-(\d{2})\s+(\d{1,2}):(\d{2})/u;

const pad2 = (n) => String(Number.parseInt(String(n), 10)).padStart(2, "0");

/** `HH:MM` / `HH:MM:SS` → 一天里的分钟数（带小数）；解析不出来给 null。 */
export function hmToMinutes(hm) {
	const m = /^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*$/u.exec(String(hm ?? ""));
	if (m === null) return null;
	const h = Number.parseInt(m[1], 10);
	const min = Number.parseInt(m[2], 10);
	const sec = m[3] === undefined ? 0 : Number.parseInt(m[3], 10);
	if (min > 59 || sec > 59 || h > 24) return null;
	return h * 60 + min + sec / 60;
}

/** 两个「一天里的分钟」差多少分钟，按 24 小时回绕算（23:58 与 00:01 只差 3 分钟）。 */
export function hmGap(a, b) {
	const diff = Math.abs(a - b);
	return Math.min(diff, 1440 - diff);
}

/** `00.00-00.35` / `0.40-1.15` → { startMin, endMin }；不是夹子名就 null。
 *  夹子名里的 `.` 和 `:` 都认，先把 `.` 换成 `:` 再解析就是这个意思。
 *  2026-11-06：切页脚本在「起止撞名（不同会话）」时会给目录补 `-<sid8>`（build-origin-day.py:231），
 *  比如 `04.12-04.43-5fc9b3ab`。这里认这个后缀，但**只认 8 位十六进制**——不认的话那种页目录
 *  会被 segDirs() 整批滤掉，闸就永远看不见这一页（这一样永久红）。 */
export function parseSegmentDirName(name) {
	const m = /^\s*(\d{1,2})[.:](\d{2})\s*[-–—]\s*(\d{1,2})[.:](\d{2})(?:-[0-9a-f]{8})?\s*$/u.exec(
		String(name ?? ""),
	);
	if (m === null) return null;
	const startMin = Number.parseInt(m[1], 10) * 60 + Number.parseInt(m[2], 10);
	const endMin = Number.parseInt(m[3], 10) * 60 + Number.parseInt(m[4], 10);
	return { startMin, endMin };
}

/** `2026-11-05` 加减若干天 → `2026-11-06`；不是日期就给 null（跨零点那端只好放弃查第二天）。 */
export function shiftDay(day, delta) {
	const m = /^(\d{4})-(\d{2})-(\d{2})$/u.exec(String(day ?? "").trim());
	if (m === null) return null;
	const at = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + delta));
	return `${at.getUTCFullYear()}-${pad2(at.getUTCMonth() + 1)}-${pad2(at.getUTCDate())}`;
}

/** 字数（码点）：中文一个字算一个，取巧用字节数除以三会随内容飘，这里直接数。 */
export function countChars(text) {
	return [...String(text ?? "")].length;
}

/** 去掉空白后的字数——判「够不够字」只用这个口径，不然多个空格就能凑数。 */
const solidLen = (text) => [...String(text ?? "").replace(/\s/gu, "")].length;

/** 去掉空白、再去重之后的字数。`啊啊啊啊啊啊` 是 1 个字，不是 6 个——凑字就是这么挡住的。 */
const uniqueSolidLen = (text) => new Set([...String(text ?? "").replace(/\s/gu, "")]).size;

/** 拆轴那行的字段：`做了什么：…｜聊了什么：…｜停在哪：…`（`｜` 和 `|` 都认）。 */
export function parseAxisFields(rest) {
	const out = {};
	for (const piece of String(rest ?? "").split(/[｜|]/u)) {
		const at = piece.indexOf("：");
		if (at < 0) continue;
		// 第一栏前面还挂着 `[aef2fa70]`：标签得剥掉，只留字段名。
		const key = piece
			.slice(0, at)
			.replace(/^[-*\s]+/u, "")
			.replace(/^\[[^\]]*\]\s*/u, "")
			.split(/\s+/u)
			.pop()
			.trim();
		if (key === "" || key === undefined) continue;
		out[key] = piece.slice(at + 1).trim();
	}
	return out;
}

/** 一排内容（已去掉段行的机械前缀）够不够当「人话」：三栏去重后各 ≥8 字，且至少命中一个锚。 */
const fieldsVerdict = (fields, labels, minChars, what) => {
	const short = [];
	for (const key of labels) {
		const n = uniqueSolidLen(fields[key]);
		if (n < minChars) short.push(`${key} 去重后 ${n} 字`);
	}
	if (short.length > 0) {
		return { ok: false, why: `${what}凑数：${short.join("、")}（每栏去重后要 ≥${minChars} 字）` };
	}
	const joined = labels.map((k) => fields[k]).join("｜");
	if (!CONTENT_ANCHOR_RE.test(joined)) {
		return {
			ok: false,
			why: `${what}没有锚：三栏里没数字、没反斜杠斜杠、没 BV 号、没「」引文、没四个以上英文小写——凑字也算没写`,
		};
	}
	return {
		ok: true,
		why: `${what}是模型自己写的（${labels.map((k) => `${k} 去重后 ${uniqueSolidLen(fields[k])} 字`).join(" / ")}）`,
	};
};

/**
 * 轴的一行判读。
 * @param {string} line 轴那一行（`- 2026-11-06 03:25-03:34:42 [5c797e76] 做了什么：…`；日期可省）
 * @param {string} [expectedStartHm] 本趟段起点；给了就核「这一行是不是本趟这一段」（±3 分钟）
 * @param {string} [expectedDay] 本趟日期（`YYYY-MM-DD`）；行上带日期且与之不同 → 隔天同钟点的旧行，直接不算本趟。
 *   行上没日期（老格式）或没传本趟日期时，退回只按起点差的老口径。
 * @returns {{ ok: boolean, why: string, day?: string|null, fields?: object }}
 */
export function axisLineVerdict(line, expectedStartHm, expectedDay) {
	if (typeof line !== "string" || line.trim() === "") {
		return { ok: false, why: "本趟这一段的轴行根本没有" };
	}
	const m = RE_AXIS_LINE.exec(line);
	if (m === null) {
		return { ok: false, why: "机械字段不齐：起止时间解析不出来（止时间写成 ?? 也算不齐）" };
	}
	const day = axisLineDay(m);
	const want = expectedStartHm === undefined ? null : hmToMinutes(expectedStartHm);
	if (want !== null) {
		const wantDay = typeof expectedDay === "string" && expectedDay !== "" ? expectedDay : null;
		const startHm = `${pad2(m[4])}:${pad2(m[5])}`;
		// 日期这一关比起点差更硬：跨天的两行起点可能差 0 分钟，光比钟点必然认错。
		if (day !== null && wantDay !== null && day !== wantDay) {
			return {
				ok: false,
				why: `不是本趟这一段：这一行是 ${day} ${startHm} 的，本趟是 ${wantDay}——隔天同钟点的旧行不算这一段写了`,
			};
		}
		const got = Number.parseInt(m[4], 10) * 60 + Number.parseInt(m[5], 10);
		const gap = hmGap(got, want);
		if (gap > AXIS_START_TOLERANCE_MIN) {
			return {
				ok: false,
				why: `不是本趟这一段：这一行起点 ${startHm}，本趟段起点 ${expectedStartHm}，差了 ${gap} 分钟（容差 ${AXIS_START_TOLERANCE_MIN} 分钟）——上一段写得好也不算这一段写了`,
			};
		}
	}
	const rest = line.slice(m[0].length);
	// 程序自己的占位行有机器前缀（`AXIS-MISSING` / `段界（程序标）`）：这些行永远不算「写了」，
	// 而且不需要靠语义去猜。2026-11-06 23:26 WB 复审给的方向：结构标记比语义检测硬——
	// 语义那条线怎么调都是按下葫芦浮起瓢，机器认得的就交给机器认。
	if (/AXIS-MISSING|段界（程序标）/u.test(line)) {
		return { ok: false, why: "这一行是程序占位：这一段没落进正本（程序自己知道的是草稿没定稿）" };
	}
	const fields = parseAxisFields(rest);
	const stop = fields["停在哪"];
	if (stop === undefined || stop.trim() === "") {
		return { ok: false, why: "机械字段不齐：没有「停在哪」这一栏（或它是空的）" };
	}
	// 一栏一栏判，而且只认「宣布」不认「提到」：整行拼起来判会把描述这几个字的真行误伤成占位
	// （2026-11-06 23:25 智谱给的例子：『把「判断不了」改判逻辑修了』）。
	for (const k of ["做了什么", "聊了什么", "停在哪"]) {
		const word = placeholderDeclares(fields[k] ?? "");
		if (word !== null) {
			return { ok: false, why: `人话是程序占位：「${k}」那一栏只剩「${word}」，这一段模型没写` };
		}
	}
	// 锚只看三栏人话那一截：`[会话号]` 本身带英文小写，不剥掉的话它自己就是锚，规则就废了；
	// `｜用量：~204247 tokens` 那类机械尾巴也不参与（三栏自己得指到具体东西）。
	const judged = fieldsVerdict(fields, ["做了什么", "聊了什么", "停在哪"], AXIS_MIN_FIELD_CHARS, "人话");
	return judged.ok ? { ok: true, why: judged.why, day, fields } : judged;
}

/**
 * 找「本趟这一段」的轴行：**日期 + 起点**都得对上；行上没日期（老格式）就退回「起点差 ≤3 分钟」的老口径。
 * 同一批候选里优先本会话（`[sid8]`）、再优先文件里靠后那条（靠后即更新）。
 * 为什么还要终点：同一个壳同一天可能有两个段共用一个起点（实测页账里并排 `05.21-06.15`
 * 和 `05.21-06.16`），只按起点认段分不开这两条，最后只能靠「同会话优先、靠后优先」蒙。
 * 给了 `endHm` 就把终点也拿来比：起点差先分档（权重 2000），终点差只在起点分不开时才起作用。
 * 为什么要日期：主轴 `记忆\轴.md` 是多天混在一个列表里，隔天同钟点的旧行按起点差算是 0 分钟，
 * 会被认成本趟那一段（2026-11-06 木木点出来的）。行上写明日期时，日期不符直接不参选。
 * @param {string} text 轴文件全文（只该是 land 过的那份，草稿不许拼进来）
 * @param {string} sid8 本会话号前 8 位（`[aef2fa70]` 那种）
 * @param {string} [startHm] 本趟段起点；不传就退回「本会话最后一条像段行的行」（老口径，只在没有起点时用）
 * @param {string} [endHm] 本趟段终点；解析不出来（或没传）就退回只按起点认的老行为
 * @param {string} [day] 本趟日期（`YYYY-MM-DD`）；行上带日期且与之不同 → 隔天，直接跳过
 */
export function pickSegmentLine(text, sid8, startHm, endHm, day) {
	if (typeof text !== "string" || text === "") return null;
	const want = hmToMinutes(startHm);
	const wantEnd = hmToMinutes(endHm);
	const wantDay = typeof day === "string" && day !== "" ? day : null;
	const lines = text.split("\n");
	let best = null;
	for (let i = 0; i < lines.length; i += 1) {
		const m = RE_AXIS_LINE.exec(lines[i]);
		if (m === null) continue;
		const lineDay = axisLineDay(m);
		const startMin = Number.parseInt(m[4], 10) * 60 + Number.parseInt(m[5], 10);
		const endMin = Number.parseInt(m[7], 10) * 60 + Number.parseInt(m[8], 10);
		const hit = {
			line: lines[i],
			index: i,
			day: lineDay,
			startHm: `${pad2(m[4])}:${pad2(m[5])}`,
			endHm: `${pad2(m[7])}:${pad2(m[8])}`,
			startMin,
			endMin,
		};
		const mine = typeof sid8 === "string" && sid8 !== "" && hit.line.includes(`[${sid8}]`);
		if (want === null) {
			// 没给起点：老口径（本会话优先、越靠后越优先）。probeTriple 不许再走这条。
			const score = (mine ? 0 : 1000) + (100_000 - i);
			if (best === null || score < best.score) best = { hit, score };
			continue;
		}
		// 日期不符 = 隔天的同钟点行，连候选都不算；行上没日期（老行）才退回按起点差认。
		if (wantDay !== null && lineDay !== null && lineDay !== wantDay) continue;
		const gap = hmGap(startMin, want);
		if (gap > AXIS_START_TOLERANCE_MIN) continue;
		// 起点优先（差一分钟压过会话号偏好、也压过终点差），终点次之：两条段同为起点时靠它分开。
		const endGap = wantEnd === null ? 0 : hmGap(endMin, wantEnd);
		const score = (mine ? 0 : 1000) + gap * 2000 + endGap;
		if (best === null || score <= best.score) best = { hit, score };
	}
	return best === null ? null : best.hit;
}

/**
 * 轴的总判：先认本趟这一段那一行，再判那一行的人话。
 * @param {string} text 轴文件全文（只该是 land 过的那份）
 * @param {string} startHm 本趟段起点（`HH:MM`）
 * @param {string} [sid8] 本会话号前 8 位
 * @param {string} [endHm] 本趟段终点（`HH:MM`）；同起点多段靠它认准，不传就退回只按起点认
 * @param {string} [day] 本趟日期（`YYYY-MM-DD`）；给轴行加了日期的场合靠它把隔天同钟点的旧行挡掉
 */
export function axisVerdictForSegment(text, startHm, sid8, endHm, day) {
	const want = hmToMinutes(startHm);
	if (want === null) {
		return { ok: false, why: `本趟段起点没传对（${startHm ?? "?"}），认不出这是哪一段` };
	}
	const part = pickSegmentLine(text, sid8, startHm, endHm, day);
	if (part === null) {
		return {
			ok: false,
			why: `本趟这一段（起点 ${startHm}）在轴文件里没有那一行——不许拿别的段顶（上一段、最后一条都不算）`,
			startHm,
		};
	}
	const judged = axisLineVerdict(part.line, startHm, day);
	return { ...judged, startHm: part.startHm, endHm: part.endHm, segment: part };
}

/** 数「同一段起点」的候选行（第 21 轮：区分「没有这一行」和「同一段有两行」）。
 *  判据与 pickSegmentLine 同一条 RE、同一条日期/容差规则，只是不挑最优、全数交回。
 *  存在性由它回答；写得好不好不归它管（那是内容，程序不判）。 */
export function 数段行(text, startHm, day) {
	if (typeof text !== "string" || text === "") return [];
	const want = hmToMinutes(startHm);
	if (want === null) return [];
	const wantDay = typeof day === "string" && day !== "" ? day : null;
	const out = [];
	for (const line of text.split("\n")) {
		const m = RE_AXIS_LINE.exec(line);
		if (m === null) continue;
		const lineDay = axisLineDay(m);
		if (wantDay !== null && lineDay !== null && lineDay !== wantDay) continue;
		const startMin = Number.parseInt(m[4], 10) * 60 + Number.parseInt(m[5], 10);
		if (hmGap(startMin, want) > AXIS_START_TOLERANCE_MIN) continue;
		out.push(line);
	}
	return out;
}

/** 把接力全文切成 `## 标题` 的块，只留模型写的那两种标题，顺手把标题里的「日期 时:分」解出来。 */
export function modelRelayBlocks(text) {
	const blocks = [];
	let cur = null;
	for (const raw of String(text ?? "").split("\n")) {
		// 2026-12-08 修（二夏）：行首 BOM 会把标题挡在正则外面，整块就等于不存在。
		// 真撞上的那次：`记忆\接力.md` 里写作 `\uFEFF## 压缩交接 — 2026-12-08 20:00`，三行写全了，
		// 程序却判「接力没写（最近一块 04:55，差 915 分钟）」——BOM 是写文件那一侧带进来的，不是块的内容。
		const line = raw.replace(/\r$/u, "").replace(/^\uFEFF+/u, "");
		// 2026-11-12 07:01 修：原来只认 `## `，而接力里真有一批模型块写的是 `# `（04:27、03:36、
		// 刚才 06:53 那块也是）。结果模型写了的块闸看不见、判「接力没写」，跟箱子接力的那个坑同源。
		// 标题本身还由 RE_RELAY_MODEL_TITLE 把关，放宽层级不会把程序块认成模型块。
		const head = /^#{1,2}\s+(.*)$/u.exec(line);
		if (head !== null) {
			const title = head[1].trim();
			cur = RE_RELAY_MODEL_TITLE.test(title) ? { title, lines: [], timeMs: relayBlockTimeMs(title) } : null;
			if (cur !== null) blocks.push(cur);
			continue;
		}
		if (cur !== null) cur.lines.push(line);
	}
	return blocks;
}

/** 模型块标题里的「日期 时:分」按当地时刻折算成可比的毫秒（用 UTC 拼，省得时区再飘一次）。 */
export function relayBlockTimeMs(title) {
	const m = RE_RELAY_TITLE_TIME.exec(String(title ?? ""));
	if (m === null) return null;
	const y = Number.parseInt(m[1], 10);
	const mo = Number.parseInt(m[2], 10);
	const d = Number.parseInt(m[3], 10);
	const h = Number.parseInt(m[4], 10);
	const mi = Number.parseInt(m[5], 10);
	if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59) return null;
	return Date.UTC(y, mo - 1, d, h, mi);
}

/** 一个时刻的「当地年月日时分」按同样口径折成毫秒，好跟标题里的时间比。 */
const localStampMs = (ms) => {
	const d = new Date(Number.isFinite(ms) ? ms : Date.now());
	return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes());
};

/** 取一行里 `标签：值` 的值；没有冒号就整行当值。 */
const relayFieldValue = (line) => {
	const body = String(line).replace(/^[-*\s]+/u, "");
	const at = body.search(/[：:]/u);
	return (at < 0 ? body : body.slice(at + 1)).trim();
};

/**
 * 接力的判读：只认**本趟写的那一块**——标题时间与本趟段界差 ≤15 分钟，多块时取最近的一块
 * （不是 `blocks[0]`：`记忆\接力.md` 是累积文件，最上面那块通常是上一趟的）。
 * mtime 不参与判决：它是全文件属性，程序每趟在段界插一块就把它刷成 now，看它必被骗。
 * @param {string} text `记忆\接力.md` 全文
 * @param {number} _mtimeMs 该文件的 mtime（留着只为不改调用处，判据里不用）
 * @param {number} armedAtMs 这一趟交接开始的时刻（段界）
 */
export function relayVerdict(text, _mtimeMs, armedAtMs, segStartMs) {
	const armed = Number.isFinite(armedAtMs) ? armedAtMs : Date.now();
	const blocks = modelRelayBlocks(text);
	if (blocks.length === 0) {
		const hasProgramOnly = /^##\s+段界（程序标）/mu.test(String(text ?? ""));
		return {
			ok: false,
			why: hasProgramOnly
				? "只有程序写的段界块（`## 段界（程序标）…`），模型那一块没写——程序写的不算"
				: "没有模型写的接力块（标题要是 `## 换壳交接 — 日期 时:分` / `## 压缩交接 — 日期 时:分`）",
		};
	}
	const timed = blocks.filter((b) => b.timeMs !== null);
	if (timed.length === 0) {
		return {
			ok: false,
			why: `有 ${blocks.length} 块模型块，标题里都解不出「日期 时:分」（像 \`## 压缩交接 — 2026-11-06 03:12\`），认不出哪块是本趟`,
		};
	}
	const armedStamp = localStampMs(armed);
	// 2026-12-08 T2（二夏）：有段起点就只认「块时间 ≥ 段起点」里最晚的那一块，删掉「离 armedAt 最近且 ≤15 分钟」。
	// 原来那套拿「离某个时刻近」替「属于这一段」：写完接力后静默超过 15 分钟，好块会被判成上一趟的；
	// 而上一段的旧块反而可能因为「离 armedAt 更近」被选中。
	// 缺段起点时保留老口径兜底（调用方没给＝不知道段边界，只能退回按距离猜）。
	const segStartMsNum = Number(segStartMs);
	const segStartStamp =
		Number.isFinite(segStartMsNum) && segStartMsNum > 0 ? localStampMs(segStartMsNum) : null;
	let best = null;
	let gapMin = 0;
	if (segStartStamp !== null) {
		for (const block of timed) {
			if (block.timeMs < segStartStamp) continue;
			if (block.timeMs > armedStamp + 60_000) continue; // 标题写了未来：不认
			if (best === null || block.timeMs > best.block.timeMs) best = { block };
		}
		if (best === null) {
			const 最近旧块 = timed.reduce((a, b) =>
				Math.abs(b.timeMs - armedStamp) < Math.abs(a.timeMs - armedStamp) ? b : a,
			);
			return {
				ok: false,
				why: `本段起点（${new Date(segStartMsNum).toLocaleString("zh-CN", { hour12: false })}）之后没有模型块：最近的一块「${
					最近旧块.title
				}」早于它，那是上一趟写的`,
			};
		}
		gapMin = Math.round(Math.abs(best.block.timeMs - armedStamp) / 60_000);
	} else {
		for (const block of timed) {
			const gap = Math.abs(block.timeMs - armedStamp);
			if (best === null || gap < best.gap) best = { block, gap };
		}
		gapMin = Math.round(best.gap / 60_000);
		if (best.gap > RELAY_TITLE_TOLERANCE_MIN * 60_000) {
			return {
				ok: false,
				why: `本趟（${new Date(armed).toLocaleString("zh-CN", { hour12: false })}）没有模型块：最近的一块「${
					best.block.title
				}」差 ${gapMin} 分钟（要 ≤${RELAY_TITLE_TOLERANCE_MIN} 分钟），那是上一趟写的`,
			};
		}
	}
	const block = best.block;
	const wanted = [
		{ key: "上一轮干了什么", re: /上一(轮|段)干了什么/u, value: null },
		{ key: "哪儿没做完、卡在哪", re: /哪儿没做完|卡在哪/u, value: null },
		{ key: "接手怎么做", re: /接手怎么做/u, value: null },
	];
	for (const line of block.lines) {
		for (const want of wanted) {
			if (want.value === null && want.re.test(line)) want.value = relayFieldValue(line);
		}
	}
	const lacking = wanted.filter((w) => uniqueSolidLen(w.value) < RELAY_MIN_FIELD_CHARS);
	if (lacking.length > 0) {
		const detail = lacking
			.map((w) =>
				w.value === null
					? `「${w.key}」整行不在`
					: `「${w.key}」去重后只有 ${uniqueSolidLen(w.value)} 字`,
			)
			.join("、");
		return {
			ok: false,
			why: `模型块「${block.title}」不够：${detail}（每行去重后要 ≥${RELAY_MIN_FIELD_CHARS} 字）`,
		};
	}
	const joined = wanted.map((w) => w.value).join("｜");
	if (!CONTENT_ANCHOR_RE.test(joined)) {
		return {
			ok: false,
			why: `模型块「${block.title}」三行都在，但没有锚：没数字、没反斜杠斜杠、没 BV 号、没「」引文、没四个以上英文小写——凑字也算没写`,
		};
	}
	for (const w of wanted) {
		const word = placeholderDeclares(w.value);
		if (word !== null) {
			return {
				ok: false,
				why: `模型块「${block.title}」的「${w.key}」是程序占位：只剩「${word}」，这一段没写`,
			};
		}
	}
	return {
		ok: true,
		why: `模型块「${block.title}」是本趟那块（差 ${gapMin} 分钟），三行齐（${wanted
			.map((w) => `${w.key} 去重后 ${uniqueSolidLen(w.value)} 字`)
			.join(" / ")}）`,
	};
}

/** 页账文件在工作区里的位置：`<工作区>\.dsh-switchman\state\页账.json`。
 *  由 `.dsh-switchman\run\check-pages.py` 每核完一段就整份重写一次；闸只读它，不现场 spawn python。 */
export const pagesLedgerPath = (cwd) => swPath(cwd, "state", "页账.json");

/** 段名统一成 `HH.MM-HH.MM`（页账的键、页目录名都是这个口径；`:` 也认）。解析不出来就原样返回。 */
export function normalizeSegName(name) {
	const parsed = parseSegmentDirName(name);
	if (parsed === null) return String(name ?? "").trim();
	const hm = (min) => `${pad2(Math.floor(min / 60))}.${pad2(min % 60)}`;
	return `${hm(parsed.startMin)}-${hm(parsed.endMin)}`;
}

/** 取 `at` 最新的那一条（ISO 字符串按字典序比就是按时间比）。 */
const latestRecord = (list) =>
	list.reduce((best, rec) => (String(rec?.at ?? "") >= String(best?.at ?? "") ? rec : best), list[0]);

/**
 * 原文页（切页）的判读：这一段**切出来没有**、**对过账没有**。这是探测器口径；
 * 2026-11-21 起原文页压后切、不计入放行闸（闸只认轴、接力两样），核出来只作交接文档里的事实。
 * 为什么要它：V3 的硬要求是「记忆原件必须纯净、可自证」——切不出原文的交接不许放行。
 * 判据分两截，顺序不能反：
 *   一、页目录 `记忆\<日期>\<HH.MM-HH.MM>\` 在不在、三份（对话 / 思考 / 接力）齐不齐、对话页有没有正文。
 *       缺页就是「这一段还没切」，跟对账没关系（对账也没得核）。
 *   二、页账里这一段最近一次对账是不是 ok=true。查不到 = 没对过账；段名对不上 = 拿别的段的账冒充；
 *       ok=false = 切得不对，不放行。
 * **不现场跑 python**：闸是同步判决，spawn 一个 python 要几秒，交接那一刻等不起——所以切页/对账
 * 跑完写账，闸只核账。
 * @param {string} dayDir 这一段起点那天的页目录 `记忆\<day>`
 * @param {string} startHm 段起点 `HH:MM`
 * @param {string} endHm 段止点 `HH:MM`
 * @param {string} ledgerPath 页账文件路径（`pagesLedgerPath(cwd)`）
 * @returns {{ ok: boolean, note: string, why: string }}
 *   `note`：`页还没切` / `对话页是空的` / `页没对过账` / `页对账没过` / `""`（齐了）
 */
export function pagesVerdict(dayDir, startHm, endHm, ledgerPath) {
	const NOTE_NO_CUT = "页还没切";
	const NOTE_EMPTY = "对话页是空的";
	const NOTE_NO_CHECK = "页没对过账";
	const NOTE_BAD = "页对账没过";
	const NOTE_STALE = "页对账后被改过";
	const startMin = hmToMinutes(startHm);
	const endMin = hmToMinutes(endHm);
	if (startMin === null || endMin === null) {
		return {
			ok: false,
			note: NOTE_NO_CUT,
			why: `这一段的起止解析不出来（${startHm ?? "?"}-${endHm ?? "?"}），认不出该核哪一页`,
		};
	}
	if (typeof dayDir !== "string" || dayDir === "") {
		return { ok: false, note: NOTE_NO_CUT, why: "没给原文页目录，核不了这一段切没切" };
	}
	const baseDay = basename(dayDir);
	// 跨零点的段：终点那侧的页可能切在**第二天**目录里（`rawVerdict` 找夹子早就是这个口径）。
	// 只查起点那天会永远报「页还没切」，闸挡一次后硬放行，账上积一批假的「模型没写」（洞二）。
	// 先找起点那天，找不到再找第二天；页账查询的日期跟着「页实际落在哪天」走，
	// 别把切在第二天的页硬记成起点的——那样页账里同样查不到。
	const crossDay = endMin < startMin;
	const dayDirs = [{ day: baseDay, dir: dayDir }];
	if (crossDay) {
		const next = shiftDay(baseDay, 1);
		if (next !== null) dayDirs.push({ day: next, dir: join(dirname(dayDir), next) });
	}
	const want = normalizeSegName(`${startHm}-${endHm}`);
	/** 某个 `记忆\<day>` 下现存的段目录名（读不出来就当没有，不给它凑数）。 */
	const segDirs = (dir) => {
		try {
			return readdirSync(dir, { withFileTypes: true })
				.filter((e) => e.isDirectory() && parseSegmentDirName(e.name) !== null)
				.map((e) => e.name);
		} catch {
			return [];
		}
	};
	/** 在一天的目录里找这一段该有的页目录：先按名字直接命中，再按容差挑「起点差 + 止点差」最小的。
	 *  2026-12-09：把「是不是精确命中」「差多少分钟」一起交回去——跨零点时两天的候选要放在
	 *  一张桌上比，光交名字没法比。回 `{ name, score, exact }`，一个都没有回 null。 */
	const pickPageIn = (dir) => {
		if (existsSync(join(dir, want))) return { name: want, score: 0, exact: true };
		// 目录名就是段界。容差对短段要收紧：2 分钟的段给 3 分钟能跨到邻段去，取
		// min(3 分钟, 段长/2)；跨日段（end<start）按 24 小时回绕算段长。
		// 也不取 readdir 里第一个碰上的——取「起点差 + 止点差」最小的那一页，撞到邻段就错了。
		const spanMin = endMin >= startMin ? endMin - startMin : endMin + 1440 - startMin;
		const tol = Math.min(RAW_DIR_TOLERANCE_MIN, Math.max(1, spanMin / 2));
		let best = null;
		for (const name of segDirs(dir)) {
			const parsed = parseSegmentDirName(name);
			const dStart = hmGap(parsed.startMin, startMin);
			const dEnd = hmGap(parsed.endMin, endMin);
			if (dStart > tol || dEnd > tol) continue;
			const score = dStart + dEnd;
			if (best === null || score < best.score) best = { name, score };
		}
		return best === null ? null : { name: best.name, score: best.score, exact: false };
	};
	// 2026-12-09（审计第一条）：两天的候选都算完再挑，不许「第一天按容差撞上一页就 break」——
	// 那样第二天里名字精确命中的页永远轮不到。口径：精确命中优先于容差命中；同为容差命中取
	// 「起点差 + 止点差」小的；还并列取段止那一天——跨零点段按「哪边占的分钟多就归哪边」，
	// 一样多归先开口那天（跟 段表._归天 同一份口径）。
	const homeDay = crossDay && endMin > 1440 - startMin ? shiftDay(baseDay, 1) : baseDay;
	/** 候选比大小：`a` 比 `b` 更该被选就回 true（`b` 为 null 时 `a` 直接入选）。 */
	const betterPage = (a, b) => {
		if (b === null) return true;
		if (a.found.exact !== b.found.exact) return a.found.exact;
		if (a.found.score !== b.found.score) return a.found.score < b.found.score;
		return a.day === homeDay && b.day !== homeDay;
	};
	let picked = null;
	for (const candidate of dayDirs) {
		if (!existsSync(candidate.dir)) continue;
		const found = pickPageIn(candidate.dir);
		if (found === null) continue;
		const now = { day: candidate.day, dir: candidate.dir, found };
		if (betterPage(now, picked)) picked = now;
	}
	let pageDay = baseDay;
	let pageRoot = dayDir;
	let pageName = "";
	if (picked !== null) {
		pageDay = picked.day;
		pageRoot = picked.dir;
		pageName = picked.found.name;
	}
	if (pageName === "") {
		const names = segDirs(dayDir);
		return {
			ok: false,
			note: NOTE_NO_CUT,
			why: `这一段的原文页还没切：${crossDay ? `${dayDirs.map((d) => d.day).join(" / ")} 这两天下` : `${baseDay} 下`}都没有 ${want} 这个页目录（${baseDay} 现有 ${
				names.length === 0 ? "一个都没有" : names.join("、")
			}）——切不出原文就不放行`,
		};
	}
	const pageDir = join(pageRoot, pageName);
	const lacking = ["对话", "思考", "接力"].filter(
		(kind) => !existsSync(join(pageDir, `${pageName}-${kind}.md`)),
	);
	if (lacking.length > 0) {
		return {
			ok: false,
			note: NOTE_NO_CUT,
			why: `这一段的原文页还没切完：${pageName} 缺「${lacking.join("」「")}」那一份（三份要齐：对话 / 思考 / 接力）`,
		};
	}
	let convo = "";
	try {
		convo = readFileSync(join(pageDir, `${pageName}-对话.md`), "utf8");
	} catch (error) {
		return { ok: false, note: NOTE_EMPTY, why: `对话页读不出来：${error?.message ?? error}` };
	}
	// 2026-12-09（审计第二条）：以前拿整份对话页去量字数，页头那几行（`日期 [号] 起–止 · 会话 sid`
	// 一行、空行、`[打] = …` 那一行说明、空行）有字就当成「有正文」，于是只落了页头的页也能凭旧账放行。
	// 口径照 `check-pages.py` 的 `page_texts` / `check_page`：先丢掉第一行（页头），只看 `\n---\n`
	// 前面那一截（后面是「非木木来源」附表，也不算正文）。第一行认不出页头形状就不剥，照旧量全文。
	const bodyLen = (text) => {
		const cut = String(text ?? "").split("\n---\n")[0];
		const lines = cut.split(/\r?\n/u);
		if (!/^\d{4}-\d{2}-\d{2}\s.*?·\s*会话\s+\S/u.test(lines[0] ?? "")) return solidLen(cut);
		return solidLen(
			lines
				.slice(1)
				.filter((line) => !/^\s*\[打\]\s*=\s*键盘打的/u.test(line))
				.join("\n"),
		);
	};
	if (bodyLen(convo) === 0) {
		return {
			ok: false,
			note: NOTE_EMPTY,
			why: `${pageName} 的对话页是空的（切是切了，正文一个字都没进去）`,
		};
	}
	// 二、页账：只认「这一天 + 这一段」那一条，ok 必须是 true。
	// 段名以**页目录名**为准（check-pages.py 就是拿目录名写账的）：轴那边给的段界可能跟切页的
	// 目录名差个一两分钟（容差 3 分钟内认成同一段），拿轴那边的名字去查账会永远查不到。
	const segKey = normalizeSegName(pageName);
	if (typeof ledgerPath !== "string" || ledgerPath === "" || !existsSync(ledgerPath)) {
		return {
			ok: false,
			note: NOTE_NO_CHECK,
			why: `页没对过账：${pageName} 三份都在，但页账（.dsh-switchman\\state\\页账.json）里查不到它——切完没跑 check-pages 就等于没对过账`,
		};
	}
	let ledger = null;
	try {
		ledger = JSON.parse(readFileSync(ledgerPath, "utf8"));
	} catch (error) {
		return { ok: false, note: NOTE_NO_CHECK, why: `页没对过账：页账读不出来（${error?.message ?? error}）` };
	}
	// 页账的形状认三种：`{records: {...}}`（check-pages.py 写的那个）/ `{records: [...]}` / 直接一个 `{key: 记录}`。
	const records = [];
	if (Array.isArray(ledger)) records.push(...ledger);
	else if (ledger !== null && typeof ledger === "object") {
		if (ledger.records !== undefined) {
			if (Array.isArray(ledger.records)) records.push(...ledger.records);
			else if (ledger.records !== null && typeof ledger.records === "object") {
				records.push(...Object.values(ledger.records));
			}
		} else records.push(...Object.values(ledger));
	}
	const rows = records.filter((r) => r !== null && typeof r === "object" && typeof r.seg === "string");
	const sameSeg = rows.filter((r) => normalizeSegName(r.seg) === segKey);
	const mine = sameSeg.filter((r) => String(r.day ?? "") === pageDay);
	if (mine.length === 0) {
		if (sameSeg.length > 0) {
			return {
				ok: false,
				note: NOTE_NO_CHECK,
				why: `页账记录的段名对不上：${segKey} 的账是别一天记的（${sameSeg
					.map((r) => `${r.day ?? "?"} ${r.seg}`)
					.join("、")}），不是 ${pageDay} 这一段——拿别一天的账冒充不算`,
			};
		}
		const sameDay = rows.filter((r) => String(r.day ?? "") === pageDay);
		if (sameDay.length > 0) {
			const latest = latestRecord(sameDay);
			return {
				ok: false,
				note: NOTE_NO_CHECK,
				why: `页账记录的段名对不上：${pageDay} 最近的账记的是「${latest.seg}」，不是这一段「${segKey}」——拿上一段的账冒充这一段不算`,
			};
		}
		return {
			ok: false,
			note: NOTE_NO_CHECK,
			why: `页没对过账：页账里查不到 ${pageDay} ${segKey} 这一段（切完没跑 check-pages）`,
		};
	}
	const rec = latestRecord(mine);
	if (rec.ok !== true) {
		return {
			ok: false,
			note: NOTE_BAD,
			why: `页对账没过：这一段刚核过，ok=false（不过 ${rec.bad ?? "?"} 处，核于 ${rec.at ?? "?"}）——切得不对就不放行`,
		};
	}
	// 指纹：账里绑了对话页的 size / mtime 时，比对现在的文件——对账之后又被重切或改坏，
	// 这一段的「自证」就过期了，必须重核（账里的 ok 是那一刻的，不是现在）。
	if (rec.stamp !== undefined && rec.stamp !== null && typeof rec.stamp === "object") {
		let st = null;
		try {
			st = statSync(join(pageDir, `${pageName}-对话.md`));
		} catch {
			st = null;
		}
		if (st === null) {
			return { ok: false, note: NOTE_STALE, why: `${pageName} 的对话页在对账之后没了——账过期，得重切重核` };
		}
		const wantSize = Number(rec.stamp.size);
		const wantMtime = Number(rec.stamp.mtime);
		const nowMtime = Math.floor(st.mtimeMs / 1000);
		if (
			(Number.isFinite(wantSize) && st.size !== wantSize) ||
			(Number.isFinite(wantMtime) && nowMtime !== wantMtime)
		) {
			return {
				ok: false,
				note: NOTE_STALE,
				why: `页账的指纹对不上：对话页现在是 ${st.size}B / ${nowMtime}，账里记的是 ${wantSize}B / ${wantMtime}——对账之后又被重切或改过，得重核`,
			};
		}
	}
	return {
		ok: true,
		note: "",
		why: `原文页 ${pageName} 三份齐、对话 ${countChars(convo)} 字；页账 ${rec.at ?? "?"} 核过：${
			rec.pages ?? "?"
		} 页 ${rec.bad ?? 0} 不过`,
	};
}

/**
 * 总闸：轴、接力两样里哪些还没写（原文页压后切，不计这一关）。
 * 原文不再是闸独立核的一样（2026-11-06 木木定）：原文页就是原文切出来的逐字问答，页在、
 * 页账有一段新鲜的 ok=true、对话页 size/mtime 与账一致，就已经证明原文到过并被切过，
 * 再单独查一遍原文是重复劳动。所以 probeTriple 也不核原文那一项了；这里再挡一道：
 * 万一别处把「原文」塞回 items（ok=false 也罢），也不进缺项列表、不挡这一段。
 * 2026-11-21 木木定：原文页（切没切、对没对账）也从这一关里拿出来——压后切，仍由
 * probeTriple 核、仍写进交接文档当事实，但缺了它不挡压缩/换壳。闸只认轴、接力两样。
 * `relayNoted` 以前给接力的程序段界块开过小门（写了块就算有着落），那个口子已经去掉，
 * 传进来只为不改调用处；参数在判据里不再起作用。
 */
export function gateMissing(triple, _relayNoted) {
	// 核验结果整个没有 = **一样都没核过**，不是「一样都不缺」。
	// 2026-11-06 复审实测：`probeTriple` 抛异常被调用处吞成 null（还有 cwd 为空时它本来就返回 null），
	// 这里原来 `return []`，于是 gateVerdict 判「不缺」、删键、静默放行——闸最该挡的那种时刻恰好免检。
	if (triple === null || triple === undefined || !Array.isArray(triple.items)) {
		return ["轴", "接力"];
	}
	// 2026-11-21：原文页压后切、不计这一关——它照样核（probeTriple 的 items 里还有），但不进缺项。
	return triple.items
		.filter((x) => x.ok !== true && x.label !== "原文" && x.label !== "原文页")
		.map((x) => x.label);
}

/**
 * 放行闸的判决（纯函数版）：缺样就挡，同一段连着挡到超过 `blockMax` 次才硬放行。
 * @param {{missing: string[], priorBlocks?: number, blockMax?: number}} input
 * @returns {{pass: boolean, missing: string[], forced: boolean, n: number}}
 */
export function gateDecide({ missing, priorBlocks = 0, blockMax = GATE_BLOCK_MAX }) {
	if (!Array.isArray(missing) || missing.length === 0) {
		return { pass: true, missing: [], forced: false, n: 0 };
	}
	const n = priorBlocks + 1;
	const forced = n > blockMax;
	return { pass: forced, missing, forced, n };
}

/** 闸的键：**按本趟段起点**算——`gate:<kind>:<sessionId>:<段起点 HHMM>`。
 *  以前键里没有段界（`gate:kind:sessionId`），一次硬放行之后同一个壳此后每趟第一眼就免检；
 *  2026-11-06「闸四洞」把段界塞进键，但用的是**下发时刻 armedAt 的分钟**——被挡后 45 秒再来是
 *  新的一趟、新 armedAt，跨了分钟就是新键、priorBlocks 又从 0 数，实测约七成会跨分钟，
 *  于是「挡第二次硬放行」变成「挡第二次且恰好落在同一分钟」，可能连挡十几分钟（正是要防的溢出窗口）。
 *  现在只认段起点（`HH:MM`）；没有段起点才退回 armedAt 的分钟（只为老调用处与考卷兜底）。 */
export function gateKeyOf(kind, sessionId, seg) {
	let hhmm = null;
	if (typeof seg === "string") {
		const m = /^\s*(\d{1,2}):(\d{2})/u.exec(seg);
		if (m !== null) hhmm = `${pad2(m[1])}${pad2(m[2])}`;
	}
	if (hhmm === null) {
		const d = new Date(Number.isFinite(seg) ? seg : Date.now());
		hhmm = `${pad2(d.getHours())}${pad2(d.getMinutes())}`;
	}
	return `gate:${kind}:${sessionId}:${hhmm}`;
}

/** 「写没写」放行闸的生产版（2026-11-06 木木定：密了不压不换）。
 *  缺一样就挡一次（不压不换），把缺的指名报出来；同一段挡满 `GATE_BLOCK_MAX` 次才硬放行，并把账（含为什么没写）写进日志。
 *  为什么不死挡：挡死会让上下文溢出，DSH 自己的溢出压缩会在没有交接文档的情况下发生，那更坏。
 *  轴、接力两样齐了就把这一段的键删掉；硬放行之后把这一段的键标成「已放行」（同一段不再拦第二次），
 *  下一段是新键、重新从第一次算——「一个壳永久免检」那一洞就是这么补的。
 *  判据全在 ./triple-core.js，`state.gateBlocks`（一个 Map）从外面传进来，好让考卷直接调它。
 * @param {{store: Map, sessionId: string, kind: string, triple: object, relayNoted?: boolean,
 *          armedAtMs?: number, warn?: (line: string) => void}} input
 * @returns {{pass: boolean, missing: string[], forced?: boolean, n?: number, key: string}}
 */
/** 闸表满了（>64 条）只踢**最老的一个键**，不许整表清空（2026-11-06 木木点头的洞一）。
 *  清空的坏处：别的段「已经挡过几次」被静默归零，硬放行就提前或延后——而 64 这个数跟会话数、
 *  跟同时有几段在等，本来就没有关系，凭什么一次清零。
 *  为什么删最老的够：Map 的迭代顺序就是插入顺序，而闸键是按**段起点**算的、段随时间递增，
 *  所以插入顺序≈时间顺序，`keys().next().value` 就是最老那个键；一次只漏掉一个最老的计数，
 *  最坏也只是那一整段重新从「第一次」算。
 *  为什么不上「十分钟过期」：存储里只有计数、没有时间戳，加时间戳等于改存储形状，
 *  gateDecide 与全部调用点都得跟着改，就为了这一件事不值。 */
const evictOldestGate = (table) => {
	if (!(table instanceof Map)) return;
	if (table.size <= 64) return;
	const oldest = table.keys().next().value;
	if (oldest !== undefined) table.delete(oldest);
};

/** 从 triple 里挑出某一样「为什么没写」的第一句，给日志当人话（太长的截断）——日志里要能看见
 *  「这一段的原文页还没切」/「页对账没过：…」这种句子，不是只有一个标签。 */
const shortWhyOf = (triple, label, max = 80) => {
	const items = Array.isArray(triple?.items) ? triple.items : [];
	const item = items.find((x) => x?.label === label);
	const note = typeof item?.note === "string" ? item.note.split(/[；\n]/u)[0].trim() : "";
	if (note.length <= max) return note;
	// 太长就尽量在最后一个「（」前断开，日志读起来是一句完整的话，不是半截列举。
	const head = note.slice(0, max);
	const paren = head.lastIndexOf("（");
	return `${(paren > 12 ? head.slice(0, paren) : head).replace(/[：:，、\s]+$/u, "")}…`;
};

/** 日志坏了不许改判决：warn 抛异常曾经让「先写计数、后播报」变成第一次崩就免检
 *  （计数已经 set 成 1，catch 里再读就是 2 → 直接硬放行）。这里把播报整个吃掉。 */
const saySafe = (warn) => {
	const fn = typeof warn === "function" ? warn : () => {};
	return (line) => {
		try {
			fn(line);
		} catch {
			/* 日志坏了不许改判决 */
		}
	};
};

/** 闸的键：段起点优先（triple 里算出来的那个），其次调用处给的，最后才退回 armedAt 的分钟。
 *  **核验结果整个没有**时不能按时间算键：那会在「挡一次、45 秒后再来」时跨分钟换键，
 *  priorBlocks 永远从 0 数，于是不是「挡一次」而是「永远挡」，最后把上下文顶到溢出。
 *  这种时候用一个不随时间漂的标记键（同一壳同一类只挡一次，之后放行并留痕）。 */
const gateSegmentOf = (kind, sessionId, triple, segmentStart, armedAtMs) => {
	const seg =
		typeof triple?.segmentStart === "string" && triple.segmentStart !== ""
			? triple.segmentStart
			: typeof segmentStart === "string" && segmentStart !== ""
				? segmentStart
				: null;
	if (seg !== null) return gateKeyOf(kind, sessionId, seg);
	if (triple === null || triple === undefined || !Array.isArray(triple.items)) {
		return `gate:${kind}:${sessionId}:unverified`;
	}
	return gateKeyOf(kind, sessionId, armedAtMs);
};

export function gateVerdict({ store, sessionId, kind, triple, relayNoted, armedAtMs, segmentStart, warn } = {}) {
	const say = saySafe(warn);
	const table = store instanceof Map ? store : new Map();
	const missing = gateMissing(triple, relayNoted);
	// 挡的时候把每一样「为什么没写」的第一句带上，日志里是人话不是标签。
	const named = missing
		.map((label) => {
			const why = shortWhyOf(triple, label);
			return why === "" ? label : `${label}（${why}）`;
		})
		.join("、");
	// 键按**本趟段起点**算（不是 armedAt 的分钟）：挡一次 45 秒后再来仍是同一段、同一个键。
	const key = gateSegmentOf(kind, sessionId, triple, segmentStart, armedAtMs);
	if (missing.length === 0) {
		table.delete(key);
		return { pass: true, missing, key };
	}
	if (table.size > 64) evictOldestGate(table);
	const decided = gateDecide({ missing, priorBlocks: table.get(key) ?? 0 });
	if (decided.pass) {
		// 标成「本段已放行」而不是接着往上堆：同一段 45 秒后再来不再挡，下一段换键从头计。
		table.set(key, GATE_BLOCK_MAX + 1);
		say(`放行闸：${kind} 还缺 ${named}（第 ${decided.n} 次），再挡就溢出了——硬放行并记账`);
		return { pass: true, missing, forced: true, n: decided.n, key };
	}
	table.set(key, decided.n);
	say(`放行闸：${kind} 缺 ${named}，这一次不压不换（${GATE_RETRY_MS / 1000} 秒后再来）`);
	return { pass: false, missing, n: decided.n, key };
}

/** 闸自己抛异常时的兜底（2026-11-06 两家外审认定的最重一洞：双重 fail-open）。
 *  以前的写法是 `let gate = { pass: true }` 加一个裸 `catch {}`，效果是「判据函数一抛异常，
 *  轴、接力一样没写也照样放行」；而它抛异常最常见的时刻恰恰是磁盘读失败、文件被占、triple 还是
 *  null——正是最不该放行的时候。现在改成一次真挡：走同一条重试账（挡一次、第二次硬放行），
 *  既不静默通过，也不会让壳永久卡死。
 *  @returns {{pass: boolean, missing: string[], forced?: boolean, degraded: true, n: number, key: string}} */
export function degradedGateVerdict({ store, sessionId, kind, triple, armedAtMs, segmentStart, warn, error } = {}) {
	const say = saySafe(warn);
	const table = store instanceof Map ? store : new Map();
	const raw = error?.message ?? error;
	const why = typeof raw === "string" && raw.trim() !== "" ? raw.trim().slice(0, 80) : "原因不明";
	const label = `轴、接力两样核验（原文页压后切，不计这一关；闸自己崩了：${why}）`;
	const key = gateSegmentOf(kind, sessionId, triple, segmentStart, armedAtMs);
	if (table.size > 64) evictOldestGate(table);
	const decided = gateDecide({ missing: [label], priorBlocks: table.get(key) ?? 0 });
	if (decided.pass) {
		table.set(key, GATE_BLOCK_MAX + 1);
		say(`放行闸：${kind} 判据崩了（${why}），第 ${decided.n} 次——再挡就溢出了，硬放行并记账`);
		return { pass: true, missing: [label], forced: true, degraded: true, n: decided.n, key };
	}
	table.set(key, decided.n);
	say(`放行闸：${kind} 判据崩了（${why}）——这一次不压不换，${GATE_RETRY_MS / 1000} 秒后再来`);
	return { pass: false, missing: [label], degraded: true, n: decided.n, key };
}
