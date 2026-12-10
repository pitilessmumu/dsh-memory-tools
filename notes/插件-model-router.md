# 插件-dsh-model-router-en（2026-11-01）

## 做到什么地步

- 版本 0.14.9（npm 上叫 dsh-model-router-en，别装 thedeveloper256 那个 dsh-model-router@0.7.1）。
- 配置在 `C:\Users\user\.dsh\profiles\desktop\cordis.patch.yml` 末尾 `- id: model-router`：mode auto、control full、model deepseek-flash、池空、routes trivial+standard→low / engineering+hard→high、escalateOnErrors 2。
- 已生效：composer 右下角显示「DeepSeek-V4.1-Flash High」；会话事件 `request/header` 里能读到每步的 reasoningEffort（本会话 step1=low、step2=high），说明插件真的在每步换档。
- **完成没有：算半成品**。切档是真的，判得准不准另说，见下。

## 判得准不准（离线实测，2026-11-01 07:05）

用插件自己的 `policy.js classifyStep` 跑 20 条中文样本（脚本 `.dsh-switchman\run\router-eval.mjs`）：

- 机械活 10/10 判 low（改名、翻译、数文件、列目录、总结、格式化、换格式、数行数、复制）。
- 判断活 6/10 判 high。漏判的四条：**「改代码：…」「…这个 bug 复现不了，帮我找根因」「为什么进程活着但钩子收不到事件」「对比两种方案，选一个」**。
- 原因：`strong` 词表里只有「实现 / 重构 / 优化 / 排查 / 调试 / 诊断 / 死锁 / 崩溃」这类书面词，没有「改代码」「bug」「根因」「方案对比」；「bug」不在表里，只有英文「debug」。
- 真实句子「接着验证model-router」「接力开始测试」都判 standard/low，正常。

## 误判的后果

漏判不会一直 low：`escalateOnErrors: 2`（同一任务报错两次升档）和 `carryUnresolved` 会把它抬上去。但**开头一两步**会以 low 跑，判断类活的第一次推理可能糙一点，改到第三版才发现不对——正是要避免的那种。

## 补救（2026-11-01 07:15 木木选定 A，已落地）

木木原话「我从来不赌 因为赌狗一无所有啊」→ 选保险档，改完：

- `routes.standard.effort: low → high`（备份 `E:\家里备份\backups\cordis.patch.yml.20261031225719.bak`，YAML 校验 entries=18 通过）。
- 改后实测（router-eval 跑两遍）：判断活 10/10 判 high（原来 6/10）；机械活掉到 5/10——数文件、列目录、换格式、数行数、复制这五条从 low 被抬成 high。
- 代价：只有 `trivial` 那类（翻译、改名、错别字、一句话、是什么）还算 low。省钱效果打折，换来判断题不糊。木木认这个交换。
- 想省回来：把 standard 改回 low 即可（同一份配置一行），代价是判断活开头一两步会以低档思考。

词表硬编码在 `lib/policy.js` 的 `DEFAULT_CONFIG.strong/normal/cheap`，没有配置项能加词；改源码会在下次升级被覆盖。所以「补词」这条路不适合写死在配置里。

## 踩过的坑

- 会话事件 `.dsh\sessions\<workspace>\<session>\session.v4.jsonl.zstd` 是**多帧 zstd**：`zstdDecompressSync` 一次只解第一帧（只出 1 行），必须按魔数 `28 B5 2F FD` 切帧逐个解。脚本 `.dsh-switchman\run\unpack-session.js`。
- 事件落盘有延迟（mtime 落后几分钟），别拿它当秒级验证器。
- 每步真实 effort 只出现在 `{"type":"request/header",... config.reasoningEffort}` 事件里，这是唯一可离线核对的证据。
