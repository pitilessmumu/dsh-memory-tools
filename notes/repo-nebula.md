# dsh-memory-nebula 代码审读（只读，对着代码，v0.2.6）

仓库：`.dsh-switchman\tmp\repo-nebula\dsh-memory-nebula-main`（16 个文件，无 git）
审读时间：2026-11-01。行号以本仓库文件为准。

一句话结论：**它不是「不调模型」的。** 判「值不值得记」那一步是真的发一次 LLM 请求（`lib/index.js:551-575`）。检索层（2-gram + IDF + 倒排 + 共现 + 沿边扩散 + 四路加权）是真代码、能读懂、可解释；但「自动记事」这半条命挂在模型上，README 的「纯本地 / 不调模型 / 不联网」只对检索成立。

审读范围：`lib/store.js` 全 1084 行、`lib/index.js` 全 796 行、`lib/client.js` 只扫了网络/存储/依赖面（3159 行 UI 不逐行看）、四个测试、README、package.json、cordis.patch.yml、LICENSE。

---

## 1. 一条记忆长什么样

图是 `{ version: 1, updatedAt, nodes[], edges[] }`，唯一的规整器在 `lib/store.js:195-197`（空图）和 `lib/store.js:199-225`（`sanitizeNode`）。读盘时每条都过一遍 `sanitizeNode`，所以**字段名和大小的硬边界就是这段代码，不是 README**。

节点字段（`lib/store.js:207-224`）：

| 字段 | 类型 / 边界 | 含义 |
| --- | --- | --- |
| `id` | string，`m_` 前缀 | 主键 |
| `title` | string，≤120 字（`asText(…,120)`） | 标题，空了就用正文前 40 字顶 |
| `body` | string，≤4000 字（`lib/store.js:201-202`） | 正文，写的时候超长**静默截断**，不报错 |
| `kind` | enum 10 种：fact/preference/decision/rule/todo/event/person/project/skill/other，非法落 `other`（`lib/store.js:8,57-60`） | 分类 |
| `layer` | enum 6 种：core/memory/command/capability/service/data，非法落 `memory`（`lib/store.js:7,62-65`） | 层级 |
| `status` | `''` / `open` / `done` / `parked`；kind=todo 默认 open（`lib/store.js:206`） | 待办状态 |
| `tags` | string[]，**最多 8 个**，每个 ≤24 字（`lib/store.js:43-55`） | 标签 |
| `weight` | number 0~1，默认 0.5 | 写下时给定的重要度 |
| `pinned` | boolean | 钉住 |
| `createdAt` / `updatedAt` | 毫秒时间戳 | 记于 / 改于 |
| `lastHitAt` | 毫秒，0 = 没被想起过 | 最后一次被检索到 |
| `hits` | 整数 | 被想起次数（引用计数） |
| `act` | number，写盘上限 1.5 | 激活强度（小时级衰减） |
| `strength` | number，默认 1，上限 6 | 记忆强度（越想起越难衰减） |
| `source` | string，默认 `'manual'`；代码里实际写 `tool`/`auto`/`ui` | 来源 |

边字段（`lib/store.js:227-240`）：`id`、`from`、`to`、`kind`（默认 `related`，≤24 字，代码里出现过 `related`/`completes`）、`weight` 0~1 默认 0.5。自环和指向不存在节点的边在加载时被丢掉（`:232`）。

**README 的数据块（README:158-166）少写了 `lastHitAt` 和 `source`**，以 `sanitizeNode` 为准。

---

## 2. 写入：谁决定记什么

两条完全不同的路，一条是模型自己调，一条是模型被偷偷叫一次来判。

**路一：工具 `memory_save`**（`lib/index.js:145-226`）。谁决定：模型自己。触发条件：无，模型认为该记就调。必填只有 `text`，`title` 不填就从正文截；`weight` 不传默认 0.5（`lib/index.js:192`）。

**路二：回合结束自动判**（`lib/index.js:648-658` → `judgeWorth` `lib/index.js:542-617`）。挂在 `agent/turn-stopping` 上，把这一轮用户说过的话（攒最近 3000 字，`lib/index.js:639`）丢给**当前默认模型**做一次 `maxTokens:120, temperature:0` 的判断，让它输出一行 JSON 或者 `NO`：

```js
// lib/index.js:558-571
const stream = llm.stream({
  provider: selection.provider,
  model: selection.model,
  system: [
    '你只做一件事：判断一句话值不值得长期记住。',
    …
    '{"kind":"…","title":"不超过 14 字","body":"不超过 80 字，保留原话里的关键细节和数字"}'
  ].join('\n'),
  messages: [{ role: 'user', content: [{ type: 'text', text: text.slice(0, 1200) }] }],
  maxTokens: 120,
```

这段直接否掉 README:7/9 的「不调模型」「纯本地」。它不联网到第三方（走宿主 `ctx.get('llm')`，用的就是你自己配的模型），但**每轮结束多一次模型调用**，这是真金白银的 token，也是判断权的让渡：记什么由模型说了算，不是规则。

去重三关：
- 精确去重 `findDuplicate`：标题全等，或正文前 600 字全等（`lib/store.js:367-375`）。大小写不敏感，但没有模糊匹配。
- 自动路径再查一道「半重合」：`tokenize(title+body)` 与已有条目重合度 ≥0.5 就放弃（`lib/index.js:596-609`）。注释写得很直白——重复节点会互连，长出互相矛盾的影子。
- 手动 `memory_merge`（`lib/store.js:456-513`）：正文去重拼接、标签并集（≤10）、边重定向并去重、`weight` 取最大、`pinned` 有则真、`hits` 求和、保留 `createdAt` 最早那条的 id。

长度与「不值得记」的判据：
- 硬上限：title 120 / body 4000（`lib/store.js:201-202`）。
- 自动路径更紧：title 40 / body 200（`lib/index.js:590-591`）。
- 纯规则碎片闸 `isFragment`：标题 <4 字或正文 <10 字直接丢（`lib/index.js:35-41`）；判词原文 <8 字连模型都不叫（`lib/index.js:544-547`）。
- 语义闸在提示词里（`lib/index.js:562-565`）：值 = 偏好、明确交代、决定和理由、长期有效的事实变更；不值 = 寒暄、情绪、问候、问句、常识、只关于本次对话、临时端口号。还有一条硬规矩：他说「记一下/记住」时一律记。

顺手收待办：只有标题以「已完成/做完了/搞定了/完成了/已解决/已办」开头（`lib/index.js:419`）才去找 `kind=todo && status=open` 的条目，交集 ≥3 个词且 Jaccard ≥0.2 才收（`lib/store.js:420-448`）。不是靠标题相似度硬收——这条是被误伤逼出来的。

落盘：`tmp → rename` 原子写（`lib/store.js:337-352`），文件是 `graph.json`（1 空格缩进，为了人眼能看）。

---

## 3. 检索

七步全在 `lib/store.js:718-809`（`search`），分词在 `:114-135`。

**① 归一化**（`lib/store.js:107-112`）：全角字符减 `0xFEE0` 转半角、全角空格转半角、`toLowerCase`。`Ｂ站`/`B 站`/`b站` 归一。

**② 2-gram 怎么切（中文）**（`lib/store.js:121-128`）：

```js
const flat = s.replace(/[^a-z0-9\u4e00-\u9fa5]+/g, '')
for (let i = 0; i + 1 < flat.length; i += 1) {
  const pair = flat.slice(i, i + 2)
  if (STOP_WORDS.has(pair) || STOP_PAIRS.has(pair)) continue
  if (WEAK_CHARS.has(pair[0]) || WEAK_CHARS.has(pair[1])) continue
  out.add(pair)
}
```

三步：先 `normalizeText`；英文/数字按 `/[a-z0-9_]{2,}/` 整词切；然后把标点空白全删成一条无分隔的 `flat` 字符串，**跨标点跨空格**逐字滑窗切 2-gram。所以「桌面端插件」→ `桌面/面端/端插/插件`。清洗两轮：命中停用词/停用对（`STOP_WORDS` `:68-77`、`STOP_PAIRS` `:101-104`）丢；**只要 2-gram 里有一个字是虚词就丢**（`WEAK_CHARS` `:97-99`，`人的`/`是的`/`在了` 都死在这条）。中文单字**永远不成为 token**（`i+1` 才切），也就是说搜单字「猫」在这套索引里查不到任何中文记忆。

代价要看清：中文没有词边界，2-gram 是「宁滥勿缺」的近似——`插件` 和 `件插` 都会被切出来，做检索够用，做语义理解不够。它也修不了「同义不同词」，那靠 `SYNONYM_GROUPS` 硬编码 14 组（`lib/store.js:80-95`，b站/bilibili、白屏/黑屏/看不见……）。

**③ 查询扩展**（`lib/store.js:138-167`）：原词权重 1；同义词组内其他说法补 0.7；从库里学到的共现补 **0.45**，每个词最多补 2 个，且共现次数必须 ≥2。

**④ 倒排索引**（`lib/store.js:253-268`）：`Map<token, Set<nodeId>>`，标题/标签/正文三个字段的 token 取并集，不记字段（记字段在 `fieldsOf` 的分词结果里，另存 `Map`）。按 `mtime:size` 签名缓存，文件没变就不重建（`:297-304`）。查询时先用索引把候选收窄到「至少命中一个词」（`:738-743`）。

**⑤ IDF**（`lib/store.js:751-759`）：`idf(t) = ln(1 + pool.length / (1 + df(t)))`，其中 **`df` 只在候选集内统计，而 `pool.length` 是全库**——分子分母口径不一致，候选少的时候 IDF 会整体偏大。这是实现上的小瑕疵，不影响排序方向。

字段权重：标题 ×6、标签 ×4、正文 ×1.5，乘 `idf`，最后除以 `sqrt(queryTokens.size)` 抑制长查询虚高（`lib/store.js:604-626`）。另有整串子串加分：标题 5 / 标签 3 / 正文 1.5（`:619-624`）。

**⑥ 共现学习怎么更新**（`lib/store.js:271-295`）：不是"在线学习"，是**每次检索时从现有记忆重算**。对每条记忆，取 `tokenize(title) ∪ tokenize(各 tag)` 这个词袋，词袋内**所有有向对**互相 +1；同样按文件签名缓存。所以「库越大越准」是真的，但**每次写盘后第一次检索要重算全库**，几百条没问题，上万条会是 O(n·k²)。

**⑦ 联想扩散**（`lib/store.js:632-670`）：种子 = 字面分排名前 6，各自除以字面最大值归一（`:771-774`）；沿边传 3 跳（hops=3），每跳 `carried = value × 0.55 × (0.4 + 0.6×边权)`，`<0.04` 剪掉。注意：**种子只来自字面命中**，一个字都没撞上时 `seeds` 为空，扩散根本起不来。

**最终打分**（`lib/store.js:790`）：

```js
score = lexNorm * 1.0 + sprNorm * 0.5 + access * 0.22 + fresh * 0.1
```

`lexNorm` = 字面分 / 字面最高分；`sprNorm` = 扩散值（**不再归一化**，`:777` 里 `spreadMax=1` 就是明说的"免得一条沾边的被抬到满分"）；`access` 见第 4 节（量级约 0~1.2）；`fresh` = `0.5^(age/7d)`（`lib/store.js:189-193`，7 天半衰期）。也就是说：**前两项决定谁上榜，后两项只做微调**，合计最多约 0.36，翻不了字面 1.0 的盘。

**top-k 与门槛**（`lib/store.js:804-808`）：

```js
const top = results[0].score
const floor = Math.max(0.12, top * 0.42)
return results.filter((item) => item.score >= floor).slice(0, limit)
```

绝对下限 0.12，相对门槛「不到第一名 42% 的丢掉」（= 比第一名低 58% 以上就丢，README:54 说的就是这条）。`limit` 默认 **8**（`lib/store.js:722`），上限 50。**注意：`memory_search` 工具的 description 写「默认 6」，代码实际走 8**（`lib/index.js:238` 只是给模型看的说明，没传默认值）。注入路径另给 `limit:6` 再筛 `score>0.16` 取 5（`lib/store.js:992-996`）。

**回「没相关」的两个口**：检索返回空数组时，工具回一句「这轮没想起来。可以换个说法，或者干脆记一条新的。」（`lib/index.js:301`）；注入时说「【记忆星云】存着 N 条记忆，这一刻没有跟当前说话直接相关的」（`lib/store.js:1012`）。

---

## 4. 衰减

**有效权重（45 天半衰期）**（`lib/store.js:169-177`）：

```js
export function effectiveWeight(node, at = nowMs()) {
  const base = clamp01(node && node.weight)
  if (node && node.pinned) return Math.min(1, base + 0.15)
  const touched = …lastHitAt ? : node?.updatedAt
  const age = Math.max(0, at - touched)
  const decay = Math.pow(0.5, age / (HALF_LIFE_DAYS * DAY_MS))   // 45 天
  return base * (0.35 + 0.65 * decay)
}
```

即 `weight × (0.35 + 0.65 × 0.5^(天数/45))`。45 天掉到 67.5%，90 天 51%，无限久之后**收敛到 0.35×weight 而不是 0**——永不归零，只是沉底。计时的起点是「最后一次被想起」，没被想起过就用 `updatedAt`。

**被想起来怎么加强**（`lib/store.js:849-867`，由 `memory_search` 触发 `lib/index.js:278`）：

```js
node.act = Math.min(1, live + amount)              // amount 默认 0.45，上限 1
node.strength = Math.min(6, strength * 1.08 + 0.04)  // 上限 6
node.hits += 1
node.lastHitAt = at
```

所以「想起一次」= 激活 +0.45、强度 ×1.08+0.04、次数 +1、计时器归零（等于把 45 天的衰减从头算）。`act` 有两个半衰期口径：写盘上限 1.5（`lib/store.js:221`）、`activation()` 里按 **12 小时**半衰期读（`lib/store.js:11,180-186`），而强化又把它压到 1——三个数不统一，属于历史叠加，实际效果是「想起来当天亮，第二天暗」。`memory_get` 只 `touch()`（+hits、+lastHitAt，不加 act，`lib/store.js:892-903`，`lib/index.js:329`）。

**可及性**（`lib/store.js:579-587`）：`access = effectiveWeight × (0.6 + 0.4×act) × (1 + 0.1×ln(1+strength))`，pinned 再 ×1.18。乘的是 `0.22` 进总分。

**pin 怎么生效**：三处——`effectiveWeight` 直接返回 `min(1, weight+0.15)` 不吃衰减（`:172`）；`accessibility` 再 ×1.18（`:585`）；注入时 pinned+core 有固定名额（见第 5 节）。注意 `memory_pin` 内部是 `upsert({id, pinned})`（`lib/index.js:403`），会把 `updatedAt` 刷新成现在——相当于每钉一次也重置一次衰减计时。

**有没有彻底删除**：有，但只有手动的。`remove()` 删节点连同所有边（`lib/store.js:535-543`），入口是 `memory_forget`（`lib/index.js:367-381`）和侧栏 `action=forget`（`lib/index.js:750-753`）。**没有任何自动删除、没有归档、没有上限、没有 GC**；`settle()`（`lib/store.js:870-890`）虽然写了「只在 act<0.02 时归零，不删内容」，但**全仓库没有任何地方调用它**——`act` 实际上只在读取时被 `activation()` 惰性衰减，盘上的 `act` 永远是最后一次强化时的值。也就是说「记忆会淡」在界面上是真的（画布读的是算出来的值），在数据层是「只进不出」。

---

## 5. 注入：系统提示，不是工具调用

**注入点是系统提示**，`lib/index.js:662-674`：

```js
ctx.inject(['systemPrompt'], (sctx) => {
  sctx.systemPrompt.context({
    name: 'dsh-memory-nebula/map',
    order: 210,
    text: () => {
      try { return store.mapText() } catch { return '' }
    }
  })
})
```

`text` 是个回调，**每一轮组 prompt 时才现算**，所以每轮都会真检索一次。没有用到工具调用、没有 prefill。

注入内容由 `mapText()` 生成（`lib/store.js:982-1034`）：
- 用 `tip.json` 里存的「最近一句用户原话」当查询（`:934-950`），`search(tip, {limit:6})` 再筛 `score>0.16`，取前 5（`:992-996`）。
- 钉住的铁律永远占名额：`pinned && layer==='core'`，优先 `kind==='rule'`，按 weight 取前 6（`:1016-1021`），行格式 `- [铁律] 标题前26字`。
- 未完成待办单独一行：`⏳ 还没做完 N 条：标题前16字、…`（最多列 3 条，`:1000-1008`）。
- 每行只放**标题 + 标签**，**不放正文**（`:970-976`）：`- [类型] 标题(≤46字)｜标签`，整行超 68 字截断加 `…`。
- 收尾一句指令：「要细节用 memory_get/search；这是你自己想起来的，不是提示。」（`:1031`）

**token 是怎么控的**：`budget` 默认 **600**（`:984`），最后 `text.length > budget ? text.slice(0, budget-1)+'…' : text`（`:1033`）。这是**按字符数硬截，不是按 token**；中文约 1 字符 ≈ 1 token 量级，所以实际约 400~600 token。上限由「最多 6 铁律 + 5 相关 + 1 待办行」的结构撑住，跟库多大无关——这点 README:34 说的「上下文占用恒定」是站得住的。

三个要留心的：① 截断是从尾部砍，**最先被砍掉的是那句「要细节用 memory_get/search」的指令**，甚至能砍在半行上（没有按行截断）。② `picked` 为空时在 `:1011-1013` 提前 return，**这一条不受 budget 约束**。③ `mapText` 的 `options.tip` 是死参数，查询只认 `situation()`；`tests/edge.mjs:33,86` 里传的 `{tip:'测试'}` 全部无效（测试因此没测到真实注入路径）。

`tip.json` 从哪来：`ctx.on('session/event')` 抓 `user/message` 的 text 块，先用 `looksLikeSystemText()` 把宿主塞进消息里的 runtime context / skill 目录 / system-reminder 剔掉（`lib/index.js:9-22`），剩下的写进 `~/.dsh/memory-net/tip.json`（`lib/store.js:952-967`）。

---

## 6. 十个工具

`lib/index.js` 里 `register(tool(...))` 注册，共 10 个（README:90-103 的表格与代码一致；**但 README:175 的结构说明和 package.json:4 的描述都还写着「7 个」——陈旧的宣传语，以代码为准**）。

| 工具 | 行 | 干什么 |
| --- | --- | --- |
| `memory_save` | `index.js:145-226` | 记一条/按 id 更新一条；自动去重、自动连 3 条边；`closes` 顺手收待办 |
| `memory_search` | `index.js:228-306` | 检索，返回 `belongsTo`（层·类）、`links`（最强 3 条邻居）、`why`（哪个词打在哪个字段）；**会 `reinforce` 被命中的条目** |
| `memory_get` | `index.js:308-338` | 按 id 取全文 + 邻居；只 `touch` 不加 act |
| `memory_link` | `index.js:340-362` | 手动连两条，`kind` 自定义 |
| `memory_forget` | `index.js:364-382` | 删一条，连同所有边 |
| `memory_pin` | `index.js:384-408` | 钉/取消钉，不传就切换 |
| `memory_merge` | `index.js:410-433` | 合并 ≥2 条：正文拼接、标签并集、边重定向、保留最早 id |
| `memory_export` | `index.js:435-467` | 导出 JSON（可只导某层某类），只带两端都在的边 |
| `memory_import` | `index.js:469-523` | 导入，同 id 更新、新 id 新建，最后 `finally` 里必 `save()` |
| `memory_stats` | `index.js:525-534` | 条数/边数/孤立/pinned/hot/平均强度/分层分类分布 |

除工具外还有两条 HTTP 路由给侧栏用：`POST/GET /api/dsh-memory-nebula/graph`（`index.js:682-698`，只读全图）和 `POST /api/dsh-memory-nebula/action`（`index.js:700-780`，支持 `save/search/forget/pin/link/unlink` 六个动作，请求体上限 256KB，`index.js:57-86`）。

---

## 7. 能不能直接装到我们这台机器上

**版本要求**：`package.json` **没有 `engines` 字段**，只把 `@deepseek-ai/cordis` 列为 `peerDependencies: "*"` 且 `optional: true`（`package.json:24-31`）。README:140 只说「要求 DSH 桌面端」。所以「需要哪个 DSH 版本」在代码里没有答案——只能实测，因为它依赖四个宿主接口：`webServer`、`tools`、`systemPrompt`、以及 `llm` + `agentDefaultModel`（`lib/index.js:44,551-552,662`）。`llm`/`agentDefaultModel` 拿不到时会静默降级（只打日志、不自动记，`lib/index.js:553-556`），所以「装上了但不会自己记事」是可能的失败模式，且不报错。

**装法（照它的挂载声明）**：`cordis.patch.yml:9-11` 声明 `id/name = dsh-memory-nebula`，README:143 给的是 `dsh plugin --profile desktop add link:<本目录绝对路径>`。要落我们机器上，得先确认本机 DSH 的 plugin 子命令支不支持 `link:`、profile 名是不是 `desktop`，以及 `@deepseek-ai/cordis` 的 `tools.register / systemPrompt.context / llm.stream` 三个签名跟这版代码对不对得上——**这三条我在只读、不跑代码的约束下没法验证**，只能标为待实测。

**数据落在哪**：`resolveDataDir()`（`lib/store.js:15-20`）→ `DSH_MEMORY_NET_DIR` 环境变量优先，否则 `os.homedir() + '.dsh/memory-net'`。本机即 `C:\Users\user\.dsh\memory-net\graph.json`，外加同目录 `tip.json`。**不写我们的工作区**，跟 `记忆\*.md` 完全隔离——这一点对二夏是好事，两套记忆互不污染，也意味着**插件里的记忆不会被同步到 `现场.md`，反之亦然**。

**真的零依赖吗**：**运行时零 npm 依赖是真的**（`package.json` 没有任何 `dependencies`）；但 `lib/client.js:5` 明写 `require('react')`，靠宿主的 `window.__ModuleLoader__`（`client.js:2`）注入。所以准确说法是「不打包第三方库，clone 下来不需要 `npm install`」，不是「什么依赖都没有」。

**MIT 吗**：是，`LICENSE:1-3`。**但署名对不上**：`LICENSE:3` 写 `Copyright (c) 2026 大肥鱼`，而 `package.json:33-36` 的 repository/homepage 指向 `github.com/ZILCHW/dsh-memory-nebula`。不影响使用（MIT 只要保留声明），但库里有这么个不一致，得知道。

**有没有会写我们工作区的副作用**：除了 `~/.dsh/memory-net/` 下的两个 json，还有 `~/.dsh/memory-judge.log`（`lib/index.js:24-32`）——**每次加载、每轮结束、每次判记都 append 一行，没有轮转、没有上限**。它是排查自动记为什么没生效的唯一入口（`jlog` 打了 `skip short / no llm / dup / similar exists / saved / err` 各种分支），长期跑会慢慢长大。

**卸载会不会带走数据**：不会。`ctx.effect` 的清理只反注册工具和路由（`lib/index.js:785-795`），**没有任何代码删 `~/.dsh/memory-net`**。所以卸载 = 插件消失、graph.json 原样躺着，重装即接着用；要真清空得自己删那个文件（README:168「删掉这个文件等于清空记忆」是准确的）。

**判断**：能试，但要带着三个前提试——(1) 它会每轮多一次模型调用，主粮在烧，不是免费的；(2) 它会把「记什么」的判断权交给模型，跟二夏现在「自己决定写现场/常设/接力」是两套哲学；(3) 它的中文检索是 2-gram 词法，跟 markdown 记忆 + grep 的检索能力差距没有它宣传的那么大，价值主要在**自动剪枝/连线/衰减的图结构**和**侧栏可视化**，不在「语义理解」。

---

## 8. 检索质量证据

**测试里有什么**（`package.json:50` 串四套，全纯 Node、无外部服务）：
- `tests/edge.mjs` 160 行，**52 个断言**（和 README:191 说的 52 项对得上）：空库、特殊字符/SQL 串/emoji、标题 120 截断、精确去重、空查询/纯符号/超长查询、`limit` 0 和负数、自环与重复边、待办状态机、坏 JSON/顶层数组/残缺节点的容错、分词四条（全角、大小写、虚词 2-gram、实词保留）、merge 与导出导入、`before/after` 时间回溯。
- `tests/roundtrip.mjs` 131 行 5 个 `node:test`：**500 条批量导入后逐条核对字段**、`silent` 期间不落盘、导出再导入等价、自动收待办的「真事收得掉 / 模板标题不乱收」、碎片判定。
- `tests/layout.mjs` 93 行（五种视图 × 四种聚焦的布局矩阵）、`tests/render.mjs` 205 行（组件渲染冒烟）。

这些测的全是**不崩、不脏数据、不失真**，属于工程健壮性，**没有一条测检索准不准**。

**有没有对比过 embed**：没有。全仓库只在 README:65 和 README:134 两处出现「embedding」，都是散文式的「为什么不用」——理由是"插件不该要求配模型/key/联网/按量计费"（这一条现在被它自己的自动判记逻辑打破了，见第 2 节）。**没有查询集、没有 precision/recall、没有和向量检索的对照实验、没有消融（去掉共现/去掉扩散分数掉多少）**。唯一的量化论据是「一百多条、每轮 5 条约 500 字」（README:34，代码侧对应 `budget=600` 和 5 条上限），那是**上下文开销**的证据，不是**检索质量**的证据。

它真正的质量主张是**确定性和可解释性**：同一库同一查询结果恒定，每条命中带 `why.matched`（哪个词、打在标题还是标签，`lib/store.js:676-712`，还会把相邻 2-gram 拼回「桌面端」这种整词给人看）。这是 embed 给不了的，也是它最值钱的地方。

---

## 9. 代码 vs README 的不一致清单

1. **「不调模型」不成立**：`lib/index.js:551-575` 每轮结束发一次 `maxTokens:120` 的 LLM 请求判断值不值得记。README:7/9/24 的「不调模型 / 没有模型」只对检索成立。
2. **工具数 10 vs 7**：README:90 表格是 10 个（对），README:175 结构说明和 package.json:4 描述还写「7 个」。
3. **注入条数与字数**：README:34 说「5 条、约 500 字」；代码是「最多 6 条铁律 + 5 条相关 + 1 行待办，硬上限 600 字符」（`lib/store.js:984,1016-1033`）。
4. **`memory_search` 默认 6 vs 8**：工具描述写 6（`lib/index.js:238`），`search()` 实际默认 8（`lib/store.js:722`）。
5. **schema 少两个字段**：README:158-166 漏 `lastHitAt`、`source`（`lib/store.js:219,223`）。
6. **README:177 说 client 是「React + Canvas 2D，无第三方依赖」**：`client.js:5` 有 `require('react')`，依赖宿主注入。
7. **LICENSE 署名「大肥鱼」vs 仓库 ZILCHW**（`LICENSE:3` vs `package.json:33`）。
8. **`settle()` 写了但没人调用**（`lib/store.js:870`）——README 说的「会淡」在数据层只有惰性衰减。
9. `mapText({tip})` 参数无效（`lib/store.js:982-987` 只用 `situation()`），测试因此没覆盖真实注入。

---

## 10. 最值得学的三点 / 坑

**值得学**：
1. **「相对门槛 + 绝对下限」双闸**（`lib/store.js:807`）。`max(0.12, top*0.42)` 一招解决「宁可少回也不凑数」——embed 的余弦相似度同样有这个问题，而且阈值随库变，这条思路可以直接借。
2. **注入只放标题，不放正文**（`lib/store.js:970-976`）。用 68 字/行换「模型知道有这么回事」，细节留给 `memory_get`。这是很干净的 token 经济学，比现在把 `现场.md` 整段塞上下文便宜得多。
3. **`fieldsOf` 按 `updatedAt` 缓存分词**（`lib/store.js:591-602`）+ 倒排/共现按 `mtime:size` 缓存（`:253-295`）。这两层缓存让它做到「每轮检索不心疼」，也让「库变大变慢」的问题推到了很后面。
4. 附带一个：`autoLink` 只在**标题语义 + 标签**上连，明确拒绝用正文词连（`lib/store.js:816-818` 的注释），且用 IDF 加权压掉大众词（`:826,838`）——这是踩过「噪声边」之后的选择，值得记。

**坑**（要上就得先认）：
1. **每轮一次模型调用**，且用的是「当前默认模型」——主粮。放在 `agent/turn-stopping` 上，意味着每轮对话结束都多烧一次，用户感知不到，账单会说话。
2. **中文单字查不到**（`tokenize` 只切 2-gram）。二夏的记忆里大量是短词、代号（「接力」「常设」「二夏」是 2 字没问题，但「鱼」「夏」这种单字查询永远零命中）。
3. **同义词是硬编码 14 组**（`lib/store.js:80-95`）——「embed」不在里面，「向量」也不在。换一个领域就得手改代码。
4. **`df` 口径不一致**（候选集内统计 vs 全库当分母，`:751-759`），库小的时候 IDF 会普遍偏高，绝对分数不可跨库比较。
5. **`act` 三个上限打架**（写盘 1.5、强化压到 1、读取按 12 小时衰减），且 `settle()` 从不被调用——「激活」实际是「最后一次想起的时间戳」的另一种读法，盘上的 `act` 字段长期是陈旧值。
6. **注入截断会砍掉尾部指令、甚至砍半行**（`lib/store.js:1033`），没有按行截断。
7. **`~/.dsh/memory-judge.log` 无限增长**，无轮转。
8. **自动判记的失败是静默的**：拿不到 `llm`/`agentDefaultModel` 就只 `jlog` 一行然后 return（`lib/index.js:553-556`）。装完以为在记事，其实一条没记——只能靠翻日志发现。
9. **和 `记忆\*.md` 是两套互不相通的库**：插件记的东西不会进 `现场.md`/`常设.md`，反过来也不会进 `graph.json`。同时用就是两份记忆、两套检索、两个真相源。
