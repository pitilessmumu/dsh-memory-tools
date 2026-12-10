// 2026-12-10 龙娘复审两个阻断项的守门测试（结构 + 现装包对句），不是行为证明。
//
// 这一份只钉两件事：
//   ① busy 整句必须是现装 app.asar 里 expectedFailure 的那一句，且判据只认「原始 kind=error + 全等」；
//   ② 90 秒单刀钟只许告警记账，绝不许放锁/收场/重试。
// 行为层面的三组用例（原 Promise 超时后成功、含短片段的已提交文案、真 busy→idle→成功）
// 要假宿主才验得了，还没建；别拿这一份当那三组的替代。
//
// 跑法：node .dsh-switchman\run\测试-压缩判据.mjs
import { readFileSync } from "node:fs";

const ASAR = "D:\\1app\\resources\\app.asar";
const HOST = "C:\\1user\\.dsh\\profiles\\desktop\\node_modules\\dsh-switchman\\host\\context-watch.js";

let 过 = 0;
const 错 = [];
const 核 = (名, 得, 该) => {
	if (JSON.stringify(得) === JSON.stringify(该)) 过 += 1;
	else 错.push(`${名}：得 ${JSON.stringify(得)} 该 ${JSON.stringify(该)}`);
};
const 真 = (名, 条件, 说明 = "") => {
	if (条件) 过 += 1;
	else 错.push(`${名}：不成立 ${说明}`);
};

// 一、从现装包里挖出官方 busy 整句（不是抄我的记忆，也不是抄龙娘的回执）
const asar = readFileSync(ASAR);
const 针 = Buffer.from('case "busy": return {', "utf8");
const 针2 = Buffer.from("case 'busy':", "utf8");
const 起 = asar.indexOf(针) >= 0 ? asar.indexOf(针) : asar.indexOf(针2);
真("现装包里能找到 expectedFailure 的 busy 分支", 起 > 0, `偏移 ${起}`);
const 片 = asar.subarray(Math.max(0, 起), 起 + 600).toString("utf8");
const m = 片.match(/text:\s*["'](Compaction is unavailable[^"']+)["']/u);
真("busy 分支里能取到整句", m !== null, 片.slice(0, 160));
const 包内整句 = m === null ? "" : m[1];

// 二、宿主里的判据必须与包内整句一字不差，且不许用包含匹配
const 源 = readFileSync(HOST, "utf8");
const 字面 = 源.match(/const 官方busy整句 =\s*\n?\s*"([^"]+)"/u);
真("宿主里写死了 官方busy整句", 字面 !== null);
核("宿主整句 === 现装包整句", 字面 === null ? null : 字面[1], 包内整句);

const 判定段 = (() => {
	const i = 源.indexOf("const 明确未发起 = ");
	if (i < 0) return "";
	const j = 源.indexOf("\n\t\t\t\t\t};", i);
	return j < 0 ? 源.slice(i, i + 600) : 源.slice(i, j);
})();
真("判据段在", 判定段 !== "", "");
真("判据认 kind", 判定段.includes('失败回执.kind !== "error"'), "");
真("判据是全等", 判定段.includes("=== 官方busy整句"), "");
真("判据没有 substring 猜", !判定段.includes(".includes("), "还有 includes(");

// 三、单刀钟只告警：块里不许出现 finish / attempting / 重试
const 钟段 = (() => {
	const i = 源.indexOf("单刀钟 = setTimeout(() => {");
	if (i < 0) return "";
	const j = 源.indexOf("}, COMPACT_SETTLE_MS);", i);
	return j < 0 ? "" : 源.slice(i, j);
})();
真("单刀钟在", 钟段 !== "", "");
真("单刀钟不放锁（无 attempting = false）", !钟段.includes("attempting = false"), "");
真("单刀钟不收场（无 finish(）", !钟段.includes("finish("), "");
真("单刀钟不排重试（无 setTimeout(attempt）", !钟段.includes("setTimeout(attempt"), "");
真("单刀钟记账是待核", 钟段.includes('调用结果: "待核"'), "");

// 四、只有严格确认 busy 才重试，且重试前复核目标
真("重试前复核目标", 源.includes("const 目标没换 = "), "");
真("复核不过就不重压", 源.includes("不重压，转对账"), "");
真("结果分支拿到原始回执", 源.includes(", null, value, promise代)"), "");
真("settleAttempt 收失败回执", 源.includes("const settleAttempt = (ok, reason, 回执 = null, 失败回执 = null, 代 = null)"), "");
真("记尝试写失败要喊", /尝试账没写进去/u.test(源), "");
真("派生 Promise 接了 catch", 源.includes(").catch((error) => {"), "");

// 五、龙娘第二轮：在途凭据、冻结目标、代际守卫（2026-12-10 22:5x）
真("inflight 已换成凭据 Map", 源.includes("inflight: new Map()"), "");
真("不再有 inflight.add", !源.includes("state.inflight.add("), "");
真("凭据里有 handoverId", 源.includes("handoverId: `ho-${randomUUID()}`"), "");
真("收场是 compare-and-delete", 源.includes("现凭据.handoverId !== 交接凭据?.handoverId"), "");
真("未决不撤凭据", 源.includes("else if (未决)"), "");
真("看门狗只在真发起过底层调用时才留凭据", 源.includes("未决 = 已实际调用;"), "");
真("看门狗分清未发起与在途", 源.includes("待核（未发起：前置期间到点）"), "");
真("截止用单调时钟一个点", 源.includes("const 已过期 = () => 单调钟() >= 截止"), "");
真("迟到续接用自己的 live/appeared（不碰 TDZ）", 源.includes("armContinuation(agent, backupId, docFile, 迟到live, 迟到appeared, inject)"), "");
真("续接失败要留欠账", 源.includes("迟到恢复欠账"), "");
真("调压缩前核这一趟还算数", 源.includes("调压缩前发现这一趟已经收场"), "");
真("迟到成功补后置与续接", 源.includes("后置已触发、续接已调用"), "");
真("不再读测试环境变量", !源.includes("SWITCHMAN_COMPACT_SETTLE_MS") && !源.includes("SWITCHMAN_HANDOVER_WATCHDOG_MS"), "");
真("代际守卫在超时回调里", 源.includes("if (我的代际 !== 代际) return;"), "");
真("迟到回执只入账", 源.includes('return "late";'), "");
真("目标冻结", 源.includes("交接凭据.冻结目标起毫 = 严格毫秒("), "");
真("调压缩前复核目标", 源.includes("目标仍开(刀cwd, sessionId, 冻结起毫)"), "");
真("毫秒严格校验不用 Number() 洗类型", 源.includes("Number.isSafeInteger(v) && v > 0"), "");

console.log(`合计 过 ${过} 败 ${错.length}`);
for (const x of 错) console.log("  -", x);
process.exit(错.length === 0 ? 0 : 1);
