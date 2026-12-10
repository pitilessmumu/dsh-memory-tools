# Wave Memory（vivy1024/astrbot_plugin_wave_memory v5.0.0）代码审查

审阅对象：`.dsh-switchman/tmp/repo-wave/astrbot_plugin_wave_memory-main`（909 文件 / 13.7MB，501 个 .py）
方式：只读、未安装、未运行。以下每条都指到具体文件行；README 的宣传语单独标注，凡与代码不一致以代码为准。

结论先给一句：**它真正硬的东西是「注入通道编排 + 观测台 + 作用域隔离」，不是「记忆」本身。它没有解决二夏缺的那件事——「什么时候记」仍然是模型自己判断（还留了一条直写记忆的后门），「怎么忘」在代码里是定时删噪声 + 时间衰减，规则不在人手里。**

---

## 1. 存储

### 1.1 库文件落在哪

```python
# main.py:508,516,517
self.data_dir = os.path.join(data_path, "plugin_data", "astrbot_plugin_wave_memory")
db_path = os.path.join(self.data_dir, "wave_memory.db")
index_path = os.path.join(self.data_dir, "memory.hnsw")
```

- 主库：`<AstrBot data>/plugin_data/astrbot_plugin_wave_memory/wave_memory.db`（SQLite，WAL，`engine/db/connection.py:80-114` 单一写连接 + 超时 30s）
- 向量索引：同目录 `memory.hnsw` + `memory.hnsw.manifest.json` + 分代文件 `memory.hnsw.g0001`（`engine/vector_index.py:164-292,347`），另有 `tag_catalog.hnsw`（`main.py:518`）
- 书设库：同目录 `book_lore.db`（`main.py:626`）
- 仓库根还带了一个 0 字节的 `wave_memory.db` 占位文件（`ls` 可见），与本条无关。

### 1.2 `memories`（一条对话记忆 = 一行）

```sql
-- engine/db/memory_repo.py:173-187（v1 外形）
id INTEGER PRIMARY KEY AUTOINCREMENT,
group_id TEXT NOT NULL, sender_id TEXT, sender_name TEXT,
content TEXT NOT NULL, vector BLOB, timestamp REAL NOT NULL,
importance REAL DEFAULT 1.0, access_count INTEGER DEFAULT 0,
last_accessed REAL, memory_type TEXT DEFAULT 'message',
source TEXT DEFAULT 'live', summary TEXT
```

v2 再增量补 8 列（`engine/db/migrations/memories_v2.py:16-25`，全部 nullable、旧行不回填）：

| 列 | 用途 |
|---|---|
| `bot_id` / `session_id` / `visibility` | 作用域三件套，新写入必填（`memory_repo.py:232-240`） |
| `origin_fingerprint` / `provenance` | sha256 溯源指纹 + 来源 JSON（`memory_repo.py:251-272`） |
| `version` | 行版本，乐观并发（`memories_v2.py:12-14`） |
| `quarantine` | 检疫位，非 0 即不进召回（`memory_repo.py:160`） |
| `resolution_state` | 只有 `''`/`'resolved'` 才算活跃（`memory_repo.py:157-158`） |

对照你问的那几列：
- 内容 = `content`；来源原话 = 同一条的 `content`（聊天原文本身就是原话）+ `provenance` 里的来源块；时间 = `timestamp`；检索向量 = `vector`（float32 blob，`memory_repo.py:244`）；权重 = `importance`（0–3，`memory_repo.py:650-651`）；被用次数 = `access_count` + `last_accessed`；**状态 pending/approved/rejected 不在 `memories` 上**——记忆的准入靠 `source='noise'` / `resolution_state` / `quarantine` 三件套过滤，审核态在下面几张表上。

### 1.3 其余关键表（按用途）

| 表 | 定义处 | 关键字段 |
|---|---|---|
| `review_candidates` | `services/review/candidate_store.py:48-68` | `candidate_type`(memory/fact/belief/style/jargon)、`content`、`evidence_json`、`reason`、`review_status`(pending/approved/rejected/ignored)、`promoted`、`actor`、`idempotency_key`、`revision`、scope 三列 |
| `scoped_facts` | `engine/db/migrations/scoped_derived_knowledge.py:54-72` | `subject/predicate/object`、`confidence`、`status`(默认 pending)、`source_memory_id`、`provenance`、`valid_from/valid_until`、`revision`、UNIQUE(scope+三元组) |
| `scoped_fact_history` | `engine/db/migrations/scoped_fact_history.py:6-23` | 冲突观测：`relation`、`review_status`(pending/approved/rejected)、candidate/existing 快照 |
| `scoped_beliefs` | 同上 `:124-139` | `belief_key`、`content`、`strength`、`status`(默认 pending) |
| `scoped_jargon` | 同上 `:34-52` | `word`、`meaning`、`status`、`frequency`、`confidence`、`contexts` |
| `person_timeline_events` | `engine/db/migrations/person_timeline.py:8-33` | 印象时间线（`event_summary`/`impact` 等） |
| `scoped_soul_relationship_values` | `engine/db/migrations/scoped_relationship_calibration.py:13-27` | 五维 `familiarity/trust/fun/hostility/depth` + `automatic_value` / `manual_adjustment` / **`manual_override`** / `effective_value` |
| `injection_traces` / `injection_trace_channels` | `services/injection/trace_store.py:81-120` | 每次注入一行 + 每通道一行（`status/tokens/latency/item_count/filtered_count/preview/details`） |
| `write_operations` / `domain_outbox` | `engine/db/outbox_repo.py:34-70` | 写操作幂等键 + 事件出箱（审计） |
| `facts`（legacy） | `engine/db/knowledge_repo.py:32-46` | 老事实表，注入时只读兜底（`channels/facts.py:310-373`） |

「一条记忆有哪些列」= `memories` 那 21 列（13 + 8）；「一条待审观察有哪些列」= `review_candidates` 那 18 列。

---

## 2. 写入：谁提审、什么形状、闸在哪

### 2.1 模型侧的提审工具（v5 的主路径）

工具清单在 `main.py:1420-1472` 注册，共 8 个「提审」入口 + `wave_memory_search`/`wave_memory_remember`：

| 工具名 | 文件:行 | 落地表 | 初始状态 |
|---|---|---|---|
| `wave_memory_propose_fact` | `tools/fact_proposal.py:105` | `scoped_facts` | **pending**（`:228`） |
| `wave_memory_propose_belief` | `tools/belief_proposal.py:61` | `scoped_beliefs` | **pending**（`:141`） |
| `wave_memory_mark_cultural_moment`（黑话） | `tools/cultural_moment.py` | `review_candidates` + jargon 候选 | pending |
| `wave_memory_submit_review_candidate` | `tools/review_candidate.py:63` | `review_candidates` | **pending**（`:217`） |
| 日记/经历/关切/人情/印象/好感 | `tools/diary_episode.py`、`episode.py`、`concern.py`、`social_anchor.py`、`social_impression.py`、`affinity_update.py` | 各自时间线/关系表 | 见各文件 |

事实提审的数据形状（`fact_proposal.py:111-140`）：必填 `subject` / `predicate` / `object` / `source_quote`（**原话，不许只写模型意译**）/ `context_evidence`；可选 `source_memory_id`。

「原话」和「反串」是硬闸，不是提示词：

```python
# tools/fact_proposal.py:188-194
ironic_hits = [hit for hit in jargon_hits if hit.get("irony")]
if ironic_hits:
    return ("事实提审被拒绝：原话中的「...」已标记为反串/阴阳，不能升格为认真事实。")
# :222-231
fact_id = repo.upsert_scoped_fact(..., status="pending", source_memory_id=..., provenance=provenance)
```

信念的闸更硬：**必须挂至少 2 条本群已批准事实**，否则当场拒绝。

```python
# tools/belief_proposal.py:127-129
approved_ids = approved_source_fact_ids(repo, runtime_scope, requested_ids)
if len(approved_ids) < 2:
    return "信念提审被拒绝：source_fact_ids 必须是当前群内至少两条已批准事实，请先完成事实一审"
```

### 2.2 人工审核在哪、闸在代码哪

三套审核面，能力不同，别混：

**(a) `review_candidates` 审查登记表** — 接口 `GET /api/agent-feedback`、`POST /api/agent-feedback/review-candidates/<id>/<action>`（`webui/blueprints/agent_feedback.py:155,215`）。
**但批准不落地**，代码自己写明了：

```python
# services/review/candidate_store.py:3-5
"""候选是待人工裁决的观察，**不是**正式认知：批准只记录人工意见，不会自动写入
   事实/信念/黑话等高风险对象。"""
# webui/blueprints/agent_feedback.py:135
row = store.update_review_status(int(candidate_id), status, promoted=False, reviewer=reviewer)
```

**(b) 信念/黑话** — 有真正的批准路由：`POST /api/beliefs/<id>/approve`（及 batch-approve、archive、delete，`webui/blueprints/beliefs.py:808,925,903`）、`POST /api/jargon/<id>/review/<action>`（`webui/blueprints/jargon.py:930,965`）。生效条件是注入侧只认 active/approved：`channels/belief.py:141`「no active beliefs」。

**(c) 事实（scoped_facts）** — 闸在**读侧**，不在写侧：

```python
# services/injection/channels/facts.py:201-211（片段）
facts = [_row_to_fact(row, ...) for row in rows
         if (row.get("status") in (None, "active", "reviewed", "approved")
         and row.get("review_status") not in ("pending", "rejected")
         and row.get("relation") not in ("conflicts",)
         and any(keyword in subject/object))]
```

写侧永远写 pending，读侧把 pending 丢掉——所以「审核通过才可被检索」这件事**在代码里成立**，但对事实而言**没有 WebUI 放行入口**：唯一能把 `scoped_facts.status` 改成 approved 的函数是 `review_scoped_fact_history`（`engine/db/scoped_knowledge_repo.py:846-866`），全仓库只有 `engine/database.py:129` 一层转发包装，**没有任何路由或工具调它**（grep 全库确认）。也就是说 v5 的事实提审在这份快照里只能靠直接改库 / 跑脚本放行。README 说的「管理台人工批准 → 正式进入多通道注入生效」（README:12、:45、:235、:247）对信念和黑话成立，对事实**不成立**。

### 2.3 后门：普通记忆不审

```python
# tools/memory_search.py:99-150（WaveMemoryRememberTool）
name = "wave_memory_remember"
... await self.writer.enqueue({"content": content, "importance": importance, ...})
```

模型可以不经任何审核直接往 `memories` 写一条（importance 0.1–2.0，默认 1.5），写进去就参与召回。同一文件的 `/记住`、`/teach` 前缀也走 `writer.enqueue`（`services/inbound_message_handler.py:106-166`），`/teach` 那条还会顺手 `upsert_scoped_fact(status="pending")`。**「模型只许建议」只对事实/信念/黑话/风格成立，对「记忆条目」不成立。**

---

## 3. 检索

| 项 | 实现 |
|---|---|
| Embedding 从哪来 | **不是本地模型，也不是插件自己调 API**——借 AstrBot 的 embedding provider：`context.get_all_embedding_providers()` → `provider.get_embeddings(texts)`（`engine/embedding.py:1,32-60,71-107`）。由 `embedding_provider_id` 指定，没配就用第一个（`:54-58`） |
| 维度 | 默认 1024（`main.py:284` `embedding_dimension`；`engine/embedding.py:26`），实际以 provider 返回为准 |
| 向量存哪 | 两份：`memories.vector`（float32 blob，唯一真相，`memory_repo.py:165,244`）+ HNSW 文件 `memory.hnsw`（`main.py:517`，`engine/vector_index.py:75` `space="cosine"`，`M=12, ef_construction=100, ef=50`：`:112-114`） |
| 相似度 | HNSW cosine 距离，`knn_query` 返回 `[(id, distance)]`（`vector_index.py:138-149`）；上层再算分数并做 `min_score` 过滤（`channels/memory_recall.py:118-139,172`） |
| top-k | 通道默认 `top_k=5`（`services/config/channel_config.py:222`），候选放大 `top_k*3`，带 source 过滤时 `min(top_k*20, 上限)`（`engine/query_engine.py:728`） |
| 阈值 | 通道 `min_score`（`channel_config.py:222` 由 `inject_cfg.min_similarity` 注入）；书设通道默认 0.35（`:230`）；facts 无相似度、走关键词 |
| rerank | 有，但不是模型 rerank：五阶段纯计算管线 EPA（PCA 投影→能量场→专注度）/ 残差金字塔（Gram-Schmidt）/ 脉冲传播（图 BFS）/ 测地线重排，全部在 `engine/query_engine.py`（`_wave_boost:946`、`rerank:496`、`engine/epa.py`、`residual_pyramid.py`、`spike_routing.py`、`geodesic_rerank.py`），**private 作用域全部禁用**（`query_engine.py:664-667`）。README:190-235 列了这张算法表，代码确实存在，但开关在配置里，不是总开 |
| 时间过滤 | **没有把「昨天/上周」解析成时间窗的代码**。`昨天|上周` 只出现在「这是不是在要求回忆」的门控正则里（`services/injection/query_gate.py:34-37`），作用是**放行检索**，不是限定时间范围。真正的时间边界有两处：事实的 `valid_from/valid_until`（`channels/facts.py:90-91`，legacy 查询 `:329`）和「刚聊过的别再注入」的 `skip_recent_minutes`（`channels/memory_recall.py:173-177`）。README:13「说昨天/上周会加时间过滤」——代码里找不到对应实现。 |
| 没命中会怎样 | 逐级返回空：无 scope → `canonical_memory_scope_required` 并返回 `[]`（`query_engine.py:653-658`）；embedding 失败/不可用 → 返回 `[]`（`:695-705`）；短句先被门控拦掉（`query_gate.py:79-109`）；召回后还要过 `min_score`、近期去重、身份污染过滤（`channels/memory_recall.py:172-179`） |

热门/冷门分层：热索引只收 30 天内的 chat（`services/memory_index_policy.py:44` `chat_hot_days=30`，`hot_max_vectors=100000`），冷层走 scoped tag 召回（`query_engine.py:465-495`）。

---

## 4. 注入

### 4.1 一次回复走哪些通道

编排器在 `main.py:1008-1030` 装配，共 12 个通道，**优先级 + token 预算 + 超时**都在 `services/config/channel_config.py:218-235`：

| 通道 | 优先级 | 预算(tokens) | 超时(ms) | 条数 |
|---|---|---|---|---|
| safety | 1000 | 0 | 50 | —（不可关闭） |
| memory | 100 | 600 | 2000 | top_k 5 |
| fts5 | 85 | 350 | 600 | 10 |
| facts | 75 | 260 | 120 | 5 |
| persona | 70 | 460 | 500 | 2 |
| belief | 65 | 220 | 300 | 5 |
| jargon | 60 | 180 | 160 | 3 |
| fewshot（风格样例） | 50 | 260 | 300 | 3 |
| book_lore（书设） | 45 | 260 | 800 | 1 |
| relationship / soul_state / affinity | 68/67/— | 1600(affinity) | 800/180 | 3/1 |

运行模式决定谁能开：`full` 全开，`memory_only` 只留 safety/memory/facts/fts5，`compat_only` 只留 safety（`services/injection/channels/safety.py:17-19,65-74`）。

### 4.2 怎么拼进 prompt

通道只产出 `InjectionResult`（text + items + filtered + tokens），**编排器统一拼**：

```python
# services/injection/orchestrator.py:56-63
final_text = self._compose_final_text(ordered)
if final_text:
    if not ctx.dry_run:
        text_part = self._make_text_part(final_text)
        ctx.req.extra_user_content_parts.append(text_part)   # 追加 user 侧 TextPart
```

各通道自己带标签块：记忆 `<wave_memory>...</wave_memory>` + `[对话者本人历史]/[其他群友历史]/[你的历史回复]` 归属前缀（`engine/query_engine.py:1371-1393,1407-1428`）、事实 `<known_facts>`（`channels/facts.py:180`）、第一人称 `<your_memory>`、书设 `<world_knowledge>`（`query_engine.py:1362-1402`）。

### 4.3 怎么限 token / 怎么降级

- 总量 = 所有启用通道预算之和（`orchestrator.py:190-192`），逐通道扣减；单通道超预算 → `status="skipped"` + warning `injection_budget_exceeded`（`:209-212`）；`affinity` 可 `preserve_full_text` 独占（`:193-203`）。
- 估算口径很粗：`len(text)//4`（`services/injection/channel_base.py:12-16`）——中文会低估，这是超预算的真实风险点。
- 通道超时**不取消、不丢结果**，`asyncio.shield` 等它跑完（`orchestrator.py:126-158`），只在 trace 里记 warning。
- 去重：同 `dedupe_key` / 规范化文本命中就整段丢（`orchestrator.py:218-239`）。
- 整条注入失败是 **fail-closed**，不回退旧路径：orchestrator 关掉直接 `return`（`main.py:2261-2264`），canonical 路径失败也 `return` 并 error 日志（`:2283-2285`）。日志/告警阈值 2000ms（`orchestrator.py:24,66-72`）。

### 4.4 「注入观测台」数据从哪来

`injection_traces` + `injection_trace_channels`（`services/injection/trace_store.py:81-120`）。写入点是编排器每次 `run()` 结束前（`orchestrator.py:73-98`，带 message/final_text 预览、总 tokens、延迟、每通道明细、config_revision），保留 14 天 / 5000 行（`main.py:997-998`）。读出接口 `GET /api/observatory/traces`、`/traces/<trace_id>`（`webui/blueprints/injection_observatory.py:152,185`），前端页面在 `webui/frontend/src/pages/injection/`。**观测台是真实数据闭环，不是演示页。**

---

## 5. 衰减 / 遗忘

| 机制 | 代码 | 说明 |
|---|---|---|
| 访问强化 | `engine/db/memory_repo.py:572-578` | `access_count+1`，`last_accessed=now`，`importance = MIN(3.0, importance + 0.01)` |
| 噪声删除 | `services/eviction.py:29,109-158` | `source='noise'` 且超 `noise_ttl_days`（默认 7 天）→ **硬删**，6 小时一轮，首次延迟 10 分钟 |
| 热层降级 | `services/eviction.py:110-116` + `memory_index_policy.py:44` | 30 天没访问的 chat 只退出热 HNSW，**行不删**，还能冷召回 |
| 事实衰减 | `channels/facts.py:72-96,123` | `effective_confidence = confidence × max(0.1, 1 - 天数×0.005)`，**只在注入排序时算，不写库** |
| 好感五维衰减 | `services/lifecycle.py:55-58,350-372` | 每维独立半衰期 `0.5**(1/half_life)`，分段减速（intimate 0.7 / friendly 0.85）；**flush 只做触达和衰减，不把关键词增量写进正式五维** |
| 印象时间线 | `services/impression_timeline.py`、`person_timeline_events`（`migrations/person_timeline.py:8-33`） | 事件 + `impact` 上限 + 未消化能量 `person_unsettled_state` |
| 谁能删 | WebUI（`require_auth`）+ 管理员命令前缀 | 记忆：`DELETE /api/memories/<id>`、批量删（`blueprints/memories.py:560,620`），走写网关记 `memory.deleted` 事件（`services/memory_mutations.py:698-727`）→ **硬删** `DELETE FROM memories`（`engine/db/memory_repo.py:749-751`）+ 清标签 + 清关联 facts |
| 软删在哪 | `services/scoped_knowledge_mutations.py:430` | 事实是**墓碑**：`status='deleted'` + `valid_until`，不物理删 |
| 检疫 | `memories.quarantine`（`memories_v2.py:23`） | 置 1 即从召回摘掉，但行留着 |
| 模型能删吗 | `services/agent/permission_policy.py:29-47` | `batch_delete` **禁止**；`suppress_memory`/`merge_duplicates` **要审核**；`feedback_memory` 只记信号「不直接删除或改写记忆」 |

另有 `/忘掉`、`/forget` 前缀（`services/inbound_message_handler.py:169+`），走的是管理员/用户显式遗忘通道。

---

## 6. 它自己承认的边界，和「防模型乱判」的机制

### 6.1 README 自己写的边界

「限制」（README:78-85）原文要点：不是轻量插件（十万级记忆 ≈1.7GB SQLite + 几百 MB 索引）、**必须配 Embedding 和 Tag LLM**、单机本地库不能多机共享、主要面向 QQ 群（私聊只能看不能当正式身份写）、管理台是独立端口不是 AstrBot 设置页、不会替你写完整人设。

「适合谁 / 不适合谁」（README:87-94）：要长期陪聊群 Bot、想自己审核再注入、已有人格插件只要记忆后端、能接受单独开一个管理台 → 选它；只要最近几轮、不想维护 Embedding、要多机共享、只想勾一个开关 → 另找轻量方案。

### 6.2 有没有「防模型自己乱判该忘什么」的机制

有，而且分层，这点值得抄：

1. **动作白名单/黑名单**（`services/agent/permission_policy.py:20-47`）：模型的动作只有 6 个 allowed，7 个 review_required，7 个 forbidden。删除类全在 forbidden（`batch_delete`），抑制类要审（`suppress_memory`）。
2. **提审与生效分离**：候选表 `promoted` 恒 False（`agent_feedback.py:135`），批准只是「记录人的意见」。
3. **提审材料门槛**：事实必须有 `source_quote`，反串/阴阳命中直接拒（`fact_proposal.py:188-194`）；信念必须 ≥2 条已审事实（`belief_proposal.py:127-129`）。
4. **注入侧二次过滤**：pending/rejected 读的时候就丢（`facts.py:204-206`）；身份污染文本双向过滤（`safety.py:88-110`）。
5. **人工优先于自动**：五维好感有 `manual_adjustment` / `manual_override` / `effective_value` 三列（`migrations/scoped_relationship_calibration.py:19-22`），人可以压过算法。

**但注意：它没有「遗忘规则由人定死」这一层。** 何时衰减、衰减多快、7 天删噪声、30 天降热层，全是插件配置 + 代码里的常数（`eviction.py:29-31`、`facts.py:123`、`lifecycle.py:55`），模型不能改、人要在配置里改；而「该不该记」在普通记忆那条路上模型说了算（见 2.3）。它的设计哲学是「高风险对象人工审，低风险对象模型自流」，不是「遗忘由人定」。

---

## 7. 可迁移性：哪些能搬，哪些绑死

### 7.1 能搬到「markdown + 人机共维护」的（与 AstrBot 无关的设计）

| 设计 | 为什么能搬 | 落地到二夏处 |
|---|---|---|
| **提审表三态 + 幂等键**（`review_candidates`，`candidate_store.py:48-120`） | 纯 SQLite 表设计，`idempotency_key = sha256(type+content+evidence+scope)` 防重复提审 | 直接在 `记忆/` 旁边加一个 `提审.md` 或小表：`{类型, 内容, 证据原话, 理由, 状态, 谁批的, 何时}`；同一内容重复提审只留一行 |
| **「批准 ≠ 落地」这条规则** | 概念，不是代码 | 二夏的「建议」一律进提审区，`接力.md`/`常设.md` 只由木木点头后才动——这正是他缺的规则 |
| **事实必须带原话 + 反串拒收**（`fact_proposal.py:126-140,188-194`） | 纯文本校验 | 提审条目强制两栏：`原话`（逐字引用）+ `我的理解`；原话里带梗/反讽的，只能进「梗」区，不许升格为事实 |
| **信念必须 ≥2 条已审事实** | 纯规则 | 「关于木木的判断」类条目要求引用 ≥2 条已确认事实，否则不许写进 `常设.md` |
| **通道优先级 + token 预算 + 观测台**（`channel_config.py:218-235`、`trace_store`） | 表结构 + 预算算法与框架无关 | 二夏每次注入其实也有固定几块：接力/常设/现场/notes。可以定死优先级（接力 > 常设 > 现场尾 > notes）和「每次最多读多少字」，再把「这轮用了哪几块、为什么没用某块」写一行日志，等价于注入观测台 |
| **降级策略：超时不等、超预算跳过、失败 fail-closed** | 工程纪律 | 记忆文件读不到就明说「没读到」，不编（已经是二夏的规矩，这里是同一思路的代码版） |
| **好感五维 + manual_override** | 表设计 | 「印象」可以分维存（信任/熟/趣味/敌意/深度），人可覆盖算法值 |
| **动作黑白名单**（`permission_policy.py`） | 一份字典 | 二夏自己的「可自主做 / 要问木木 / 绝不做」三张清单，写成文件，遇事查表 |

### 7.2 绑死 AstrBot、搬不动的

- **工具注册**：`FunctionTool` + `ContextWrapper[AstrAgentContext]` + `context.add_llm_tools`（`tools/*.py` 顶部 try-import、`main.py:1505`）——DSH 没有这套。
- **注入时机**：`@filter.on_llm_request(priority=5)` 直接改 `req.extra_user_content_parts` / `req.system_prompt`（`main.py:2242-2298`）——AstrBot 私有请求对象。
- **Embedding**：必须由 AstrBot 的 embedding provider 提供（`engine/embedding.py:32-60`），插件自己不会算。
- **消息入口**：`@filter.event_message_type(ALL)` + `aiocqhttp` 事件（`main.py:2304`、`metadata.yaml: support_platforms: aiocqhttp`）。
- **管理台**：Quart + hypercorn 独立进程独立端口（`webui/app.py`、`webui/server.py`），9876 来自 `_conf_schema.json` 默认值；代码兜底是 7890（`main.py:458`），两者不一致，别照 README 硬记。
- **数据目录/配置机制**：`plugin_data/astrbot_plugin_wave_memory/`、`_conf_schema.json` 生成 config.json 的那套坑（`CLAUDE.md` 开篇整段在讲这个）。
- **依赖**：`hnswlib`/`numpy`/`scikit-learn`/`quart`/`hypercorn`（`requirements.txt`）——二夏的场景不需要向量库，硬搬只会多一份要维护的索引。

一句话：**能搬的是「表结构 + 三态流程 + 预算/观测纪律」，不能搬的是「AstrBot 的调用面」。**

---

## 8. 坑（README 与代码不一致处 + 代码自身风险）

1. **事实没有放行入口**。`review_scoped_fact_history` 无任何调用者（只有 `engine/database.py:129` 的转发），WebUI 也没有 scoped_facts 的审核路由（`webui/blueprints/` 全部路由已核）。模型提的事实会永久停在 pending、永远不进注入，除非直接改库。README:12/45/247 的「人工批准后注入」对事实不成立。
2. **再提审会把已批准的事实打回 pending**。`upsert_scoped_fact` 的冲突分支写着 `status=excluded.status`（`engine/db/scoped_knowledge_repo.py:294-299`）——模型对同一条 (subject,predicate,object) 再提一次，`status='pending'` 会覆盖 `approved`，已生效事实当场掉出注入，而且没有任何告警。
3. **「审查登记表」批了也不落地**，且前端源码里搜不到 `agent-feedback`/`review-candidates` 的调用（`webui/frontend/src` 全量 grep 无命中，`pages/review/` 下只有 `CompatibilityPage.tsx`）。这个 UI 在这份快照里实际不可达，只有 API。
4. **普通记忆有直写后门**：`wave_memory_remember` 不审就进 `memories`（`tools/memory_search.py:99-150`），写进去立刻可被召回。README 的整体叙事容易让人以为「都审」。
5. **「昨天/上周会加时间过滤」没有实现**（README:13）。代码里这两个词只是 `query_gate.py:34-37` 的「该不该检索」正则。
6. **token 估算 `len//4`**（`channel_base.py:16`）对中文严重低估，预算是软约束，可能实际超。
7. **fail-closed 是双刃**：orchestrator 关掉/scope 缺失/失败时，整段记忆注入直接没有（`main.py:2261-2264,2283-2285`），不会退化成「至少塞几条最近记忆」。排查时容易误判为「插件没工作」。
8. **数据量代价**：十万条 ≈1.7GB SQLite + 数百 MB 索引（README:80），HNSW 还有分代 manifest、重建、容量扩容（`vector_index.py:128-136`），运维负担不轻；删除要同步 `mark_deleted` + 重建，索引与 DB 存在短暂不一致窗口（`docs/soft-delete-hnsw-mark-deleted.md`、`docs/hot-hnsw-rebuild-after-soft-delete.md`）。
9. **端口口径不一**：README/`_conf_schema.json` 说 9876，`main.py:458` 兜底 7890。
10. **依赖缺失即降级为「只能看」**：没有 embedding provider 时 `is_available()` 为假、查询直接返回 `[]`（`engine/embedding.py:62-64`、`query_engine.py:702-705`），但插件照常启动、照常写库——「写进去却查不出来」这种状态没有显式告警（只在 `main.py:1850` 的体检列表里显示 off）。

---

## 附：对二夏最有用的三件事（不算代码结论，是取舍建议）

1. 抄「提审表 + 批准不落地」：把「我觉得该记」和「已经记进常设」彻底分成两个文件/两张表，前者模型随便写，后者只有木木点头才动。
2. 抄「事实必须带原话」：每条要进 `常设.md` 的东西强制附一句逐字原话，反讽/玩笑原话不许升格。
3. 别抄它的检索栈：你缺的不是向量召回，是「写入时机」和「遗忘由谁定」。它的向量层是给十万条群聊准备的，你的 markdown 规模用不上，搬过来只是多一份会坏的索引。
