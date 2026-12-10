# astrbot_plugin_private_companion 代码审查

审查对象：`menglimi/astrbot_plugin_private_companion` v7.0.12（`metadata.yaml`）
本机路径：`.dsh-switchman\tmp\repo-private-companion\astrbot_plugin_private_companion-main`
方式：只读。先用 PowerShell 统计与筛选，再定点读十几份关键文件。没有安装、没有运行、没有联网。

## 规模与总体印象

- 2164 个文件、53MB；其中 `.py` 1772 个（含 tests）。
- 最大的几个：`astrbot_host/legacy_api.py` 3811 行、`companion_v2/storage/runtime.py` 2954 行、`companion_v2/proactive/service.py` 1793 行、`companion_v2/proactive/scheduling.py` 1718 行、`companion_v2/storage/backup.py` 2283 行。
- 分层很清楚：`main.py` 是 AstrBot 入口（依赖 `astrbot.api.star`），`astrbot_host/` 是宿主适配（913 处 `import companion_v2`），`companion_v2/` 是纯核心（只有 4 处 import astrbot，都在 adapters 里）。有注释明确写了「companion_v2 不许反向导入 astrbot_host」。
- 解压注记：`pages\` 下三个目录名在磁盘上变成乱码（`闄即灏忓眿` 应为 `陪伴小屋`），是 tar 按 GBK 解 UTF-8 名的结果。代码与文档里引用的路径是 `pages\陪伴小屋\...`（例：`docs/V2_CONFIG_SURFACE_20260928.csv` 的 where 列），所以在这里直接跑前端静态资源会 404。这是解压问题，不是仓库缺点；Python 侧没受影响。没有发现因 `Invalid empty pathname` 缺失的关键文件（1772 个 py 全部在，测试文件 793 个也在）。

---

## 1 状态层：字段、范围、更新时机、公式

### 1.1 字段与取值范围

`companion_v2/role_work/state/service.py:21` 是唯一的字段权威：

```
FIELDS = ("energy", "hunger", "health", "sleep", "busy", "mood", "location", "cycle", "presence", "online_mode", "conditions")
```

关键事实：**只有 energy 是数值**，0–100 整数或 null（`service.py:36-38`）。hunger / health / sleep / busy / location 都是自由文本，上限 256 字符；presence 最多 8 字符（`service.py:49`，`presence` 用作 QQ 短状态）。online_mode 是枚举 `online|away|busy|invisible|null`（`service.py:23,45-47`）。conditions 是最多 16 条的临时状态数组，每条 `{kind,text,expires_at}`，kind ∈ hunger/health/sleep/busy/mood/cycle/other，text ≤512（`service.py:51-62`）。

心情是四轴结构而不是一个分数，`companion_v2/role_work/state/mood/models.py:11-17`：

```
AXES = ("joy", "anger", "sorrow", "fear")
MINIMUM = 1
MAXIMUM = 10
DEFAULT_BASELINE = 6
POLARITY = {"joy": 1, "anger": -1, "sorrow": -1, "fear": -1}
```

每轴 1–10 整数，另带 `baseline`（1–10，个人基线）、`intensity`（mild/moderate/strong）、`description`（≤256 字）。也允许退化成纯字符串（老数据兼容，`models.py:30-33`）。

生理周期是另一套：六相位 `menstrual/follicular/pre_ovulation/ovulation/luteal/pms`（`state/cycle.py:11`），每相位可配天数、能量倾向、心情词和一句表达提示（`cycle.py:14-30`）。`cycle_mode` 可取 `basic`（压成经期/恢复/PMS 三段）或 `six_phase`（`cycle.py:79-83`）。

### 1.2 更新时机：定时为主，事件为辅，读时现算

写入（存下来的状态）只有两条路：

1. **定时后台维护轮**。`state/maintenance.py:804-812` 在下发前先推进 `next_at = now + maintenance_minutes`，然后起一个后台模型任务：

```
with self.runtime.transaction() as connection:
    updated = connection.execute("UPDATE role_state_schedules SET next_at = ? WHERE ...",
        (stamp(now + timedelta(minutes=settings["maintenance_minutes"])), ...
```

默认 `maintenance_minutes = 30`，`enabled` 默认 False（`state/configuration.py:24`）。一轮是**一次模型调用**，预算 180 秒、余量 30 秒（`maintenance.py:36-39`），`max_attempts=1`。

2. **互动触发的干预轮**。`astrbot_host/core_reply_observations.py:273` 在观察到新输入后追加一条 `state` 任务；其提示词是「本轮是获授权私聊引发的角色状态复核」（`maintenance.py:55-61`），只改主观感受，不改事实与权限。

读取（进 prompt 的状态）**每轮都现算**，这是这套设计里最要紧的一处：

- 心情不存衰减后的值，存的是「上次观测的轴值 + updated_at」，读的时候按半衰期投影（`state/service.py:320-323` 调 `mood.project`）。
- 周期按日期算：`cycle.project(clock, at, ...)`（`service.py:331-332`），是**天级**推进。
- 于是同一个存储状态在下一次维护前会持续「变淡」，但不需要每次都调模型。

一句话：**存储按 30 分钟一轮，投影按轮现算，周期按天现算。**

### 1.3 衰减与回基线公式

`mood/models.py:82-91`，标准指数回归：

```
def decayed(previous, baseline, at, half_life_minutes):
    minutes = max((at - previous["updated_at"]).total_seconds() / 60.0, 0.0)
    remaining = 0.5 ** (minutes / half_life_minutes)
    return {name: round(previous[name] + (resting_target(name, baseline) - previous[name]) * (1 - remaining), 3) ...}
```

回的目标不是同一个：`resting_target` 让 joy 回个人基线，让 anger/sorrow/fear 回 1（`models.py:77-79`）。默认半衰期 90 分钟、中性带 3、单窗口最大位移 2、更新概率 0.6（`state/configuration.py:39-41`），上下限另有硬约束（`configuration.py:44-45`）。

更巧的是「不对称边界」（`models.py:110-130`）：衰减不设上限（可以一轮就回到基线），但**加速有上限**——一次观测最多在参考值 ±max_delta 内，且不许越过 resting target。注释说得很清楚：这样一条消息不会把某轴从极值甩到另一头，同时强烈情绪仍能在一轮内褪掉。模型写出来的数值如果越界，`validate_update` 直接拒绝（`models.py:133-148`），不是悄悄夹断。

energy 没有公式，交给人格 + 睡眠回执 + 最近活动，由维护轮的提示词约束（`maintenance.py:46-50` 那段 PROMPT 写得很细：低值无持续负荷可小幅度自行回升、深聊慢慢加深疲劳、午休只缓解一部分……）。这是「用模型做物理引擎」的取舍：省了写公式的工，代价是不可复现、要靠提示词屡次纠偏。

---

## 2 记忆：自研，而且是一等公民；外部插件是可选的上层

### 2.1 自己的实现（有表、有写者、有审计）

表在统一 SQLite 里，`companion_v2/storage/memory_schema.py:7-9`：

```
MEMORY_TABLES = frozenset({"memory_atoms", "memory_revisions", "memory_operations", "memory_changes",
    "memory_guards", "memory_views", "memory_reflections", "memory_sessions", "memory_handles",
    "source_dependencies", "memory_schedules"})
```

`memory_atoms` 是「按 fact_key 的原子事实 + 版本号」，唯一索引限制同一 fact_key 只有一条 active（`memory_schema.py:18-25`）；`memory_revisions` 存历史版本，`memory_operations` 是「提案—确认」的幂等收据，`memory_changes` 是变更流。检索索引另建可重建的库（`memory_schema.py:1-5` 明说「搜索词与向量属于另一个可重建数据库，这里的索引不构成第二个可写事实库」）。

写入口唯一：`companion_v2/memory/writer.py:1`「One authoritative memory writer: evidence, CAS, pending work and receipts.」。配套还有 `episodes.py`（经历）、`fact_index.py`、`recall_index.py` / `recall_vectors.py`（召回索引与向量）、`reflection.py` 41KB（记忆反思）、`archive.py`（归档）、`pinned.py`（置顶事实）。

结论：**记忆是自研的，不是外挂。**

### 2.2 外部插件（视频里那个「加载失败」的 Wove/牢插件）

仓库里没有任何 `wove` 字样（全仓 grep 为 0）。它对接的是 `astrbot_plugin_remember_you`（中文名「我会牢牢记住你」，代码里叫「牢插件」），见 `companion_v2/adapters/astrbot/memory_owner.py:1-16`。

接口不是数据库，是对方公开的两个取句柄函数：

```
牢插件已经在 :mod:`astrbot_plugin_remember_you.main` 里公开了取句柄的函数——
``get_memory_companion_bridge()`` 与 ``get_active_bridge()``——并且它的
``__init__`` 会在配置 ``private_companion_bridge.enabled`` 为假时把活动句柄置为
``None``、在 ``terminate()`` 里调用 ``handle.deactivate()``。
```

挂了会怎样？**不会瘫痪，会自动倒回自己的记忆。** 这是写进模块文档的四条纪律（`companion_v2/capabilities/ownership.py:18-29`），核心是第 2 条与第 3 条：

```
2. **失败一律倒向「自己来」**。探测抛异常、声明缺失、句柄为 ``None``、句柄说
   自己已经停了——全部算 V2 自己承担。宁可两边都注入（可观察、可修），也不能
   两边都沉默
3. **不落任何持久标志**。每次询问都重新判定，没有 latch、没有缓存，所以句柄消失
   的**下一个请求**就回到 V2 自己的记忆
```

实现上：`delegated_memory()` 把任何异常都判成「自己来」（`ownership.py:122-136`）；`MemoryContext.delegated()` 每次重新求值（`memory/context.py:29-36`）；外部召回失败只吞成 warning 并返回 None（`astrbot_host/external_memory.py:69-71`）：

```
except Exception as error:
    logger.warning("[CompanionV2] 外部记忆召回未注入 error_type=%s", type(error).__name__)
    return None
```

所以视频里「加载失败插件（1）」+ 记忆没跑起来，按这份代码的语义应该是：**外部记忆层不注入，回复仍然有记忆（自有层），页面上只是少一段「当前私聊记忆」之外的补充材料**。这解释了为什么它看起来还能正常说话。

一个值得抄的细节：它把「谁在对外表达这项能力」做成了一份带原因码的判定（`owner_module_absent` / `owner_declaration_absent` / `owner_handle_disabled` / `owner_handle_unreadable`，`ownership.py:46-59`），页面能直接显示「记忆现在由谁提供、为什么」，而不是让用户猜。

---

## 3 上下文组装：一轮回复前塞什么、怎么排、怎么截

### 3.1 拼装点

主拼装函数是 `astrbot_host/core_reply_context.py:239` `build_core_reply_prompt()`。它用一组 `optional(name, load, stable=...)` 把每个板块包起来（`core_reply_context.py:252-274`），每个板块：

- 独立 try/except，失败只记 warning 并跳过，**任何一块挂了都不影响回复**（`:258-262`）；
- 记录 `state`（ready/empty/unavailable）、`elapsed_ms`、`chars` 到 materials 里（`:264-267`）——这就是后面算 token 和排查「哪块没塞进去」的依据。

### 3.2 顺序（私聊分支）

固定前缀（stable=True，`:299` 与 `:317`）：`expression_preferences`（表达偏好）、`task_prompt`（对话附加提示）。

然后是按内容出现的板块（`:318-534`）：

1. `person_card` 当前相识资料
2. `cross_window` 跨窗口
3. `knowledge_reference` / `knowledge_member_clue` 角色知识、成员资料
4. `perception`（时间、农历、节气、黄历、健康、生日/纪念日；`conversation_perception()` `:328-427`）
5. `sent_messages` 本窗口已发送的主动消息与提醒（8 条 / 3200 字符，`:437-439`）
6. `proactive_inspirations` 主动灵感清单
7. `relationship_profile` 关系画像
8. `memory` 当前私聊记忆
9. `external_memory` 外部插件补充记忆（可选）
10. `legacy_memory` 迁入的历史资料
11. `relationship` 相处背景
12. `life` 角色生活（活动 + 日记/梦，`conversation/life_context.py:13-16`：`MAX_ACTIVITIES=6`、`MAX_JOURNALS=4`、`MAX_PAYLOAD_CHARS=12000`）
13. `growth` 角色成长
14. `self_review` 角色自我提醒
15. `open_items` 当前未完成事项
16. `role_state` 角色当前状态
17. `expression_style` 表达习惯

群聊走另一条分支（`:483-516`）：群参与参考、当前发言者、群成员近况、群公共记忆、角色状态。

### 3.3 截断口径（都能数出来）

- 记忆：`context_items=4`、`context_chars=6000`、`query_items=20`（`companion_v2/memory/models.py:150-155`），逐条按 JSON 序列化后的字节数扣减余额（`external_memory.py:52-64` 是同一套算法）。
- 生命/日记：6 活动 + 4 日记 / 12000 字符（`life_context.py:13-16`）。
- 主动消息背景：8 条 / 3200 字符（`core_reply_context.py:438-439`）。
- 外部记忆：8 条 / 2400 字符（`external_memory.py:18`）。
- 状态注入：按强度档给**硬字数预算**——`("light",33,2,220) / ("standard",66,4,420) / ("strong",100,6,700)`，即档位、允许的面数、面数上限、整块字数上限（`state/humanized.py:54`）。`intensity=0` 是「一个字都不注入」，注释特意强调「0 不是一点点」（`humanized.py:64-70`）。

### 3.4 一个不显眼但关键的机制：封印 + 复核

状态不是「读出来就完事」。`ConversationStateContext.capture()` 存的是 `revision + digest(state) + activity_hash + captured_at`（`conversation/state_context.py:70-78`），消费时重新读一遍并比对（`:142-143`）：

```
if state.get("revision") != snapshot["revision"] or digest(state) != snapshot["hash"] or digest(activities) != snapshot["activity_hash"]:
    raise TaskError("role_state_changed", "original role state or actual activity changed")
```

好处有两个：历史轮次回放时能取「当时那版状态」（`read_revision(...)`，`service.py:262-282`，甚至会校验「状态在 captured_at 之后才出现就算非法」），以及任何下游消费者都不能拿旧快照当新事实。代价是每次消费多一次读库 + 哈希。

---

## 4 token 与缓存：有明确的分层和前缀稳定性设计

### 4.1 稳定前缀 / 变动后缀的切分

`core_reply_context.py:545-548`：

```
complete_blocks = [*stable_blocks, *blocks]
instruction = BACKGROUND_INSTRUCTION + "\n" + "\n".join(complete_blocks) if complete_blocks else ""
stable_instruction = "\n\n".join(stable_blocks)
context_instruction = "\n".join(blocks)
```

两者的去向不同：

- `stable_instruction` 追加进 **system prompt**（`astrbot_host/core_reply.py:556-569`，追加前先把自己上一轮加的那段删掉再重加，保证 system prompt 字节稳定、不重复堆叠）；
- `context_instruction` 走**当前这一轮的临时消息片段**：`core_reply_perception.py:603-609` 把背景细节序列化后 `TextPart(text=...).mark_as_temp()` 塞进本轮 parts。也就是说，变动的大块内容不进历史、不污染下一轮的前缀。

（`mark_as_temp()` 之后 AstrBot 是否真的从持久历史里剥离，本机没装 AstrBot，未实测；这里的结论是「代码的意图与调用点明确」。）

同一份纪律在工具侧还有一句直白的注释，`astrbot_host/core_reply_tools.py:638-643`：

```
"""Apply per-turn directives as user content, after the host cleared them.

System prompt and tool definitions stay identical between turns; only this
turn's directive rides the current user message, which no prefix cache
covers anyway.
"""
```

### 4.2 命中率与成本是被测量的，不是被假设的

- `core_reply_telemetry.py:249-265` 会检查「稳定块到底进没进 system_prompt」「每个板块是否真的注入了」，给 materials 逐条打 `not_injected`。
- `core_reply_telemetry.py:66` 读 `prompt_cache_hit_tokens`；`astrbot_host/token_sources.py:78-114` 汇总 `cache_hit_rate`，`host_token_usage.py:120-130` 在缺数据时明确写「缓存命中率与费用未提供」，不编数字。
- `astrbot_host/native_extensions/usage.py:78` 把各家不同的缓存字段名（`prompt_cache_hit_tokens` / `cached_tokens` / `cached_input_tokens` / `cached_content_token_count`）归一。

### 4.3 预算：软上限 + 分层账户 + 预留

- 日软上限：`enable_daily_token_soft_limit` 默认关，`daily_token_soft_limit` 默认 `800_000`（`astrbot_host/settings.py:140-146`），只对可延后的后台任务种类生效（`companion_v2/model_gateway/budget.py:99-117`，`kinds` 为空时用默认清单）。到点不是报错，是**延到明天**再试（`BudgetDeferral`，`budget.py:120-126`）。
- 账户分层：installation / bot / role / window（后台再加一层 background），各自一份周期额度（`budget.py:144-153`）。
- 预留—回执：`model_calls` 先 `reserved_tokens` 占位，收到实际用量再转 `actual_tokens`；主链（`MAIN_CHAIN_KIND`）从插件额度里豁免（`budget.py:155-177`）。注释解释了为什么要分开：「已释放的预留保留 call 行但不再算占用」。

这套东西对单人自用是过重的，但「软上限 + 只延后台 + 主链豁免 + 预留/回执」四件是可拆出来用的。

---

## 5 主动消息：低频是怎么算出来的

### 5.1 基本节奏

默认值在 `companion_v2/proactive/configuration.py:294` 一带：

- `interval_seconds` 默认 **3600**（1 小时一个机会窗口），规则 60–604800；
- `idle_seconds` 默认 **900**（收到消息后至少静默 15 分钟才可能主动）；
- `proactive_burst_gap_min_seconds=45` / `max=180`（一条接一条时的间隔）；
- `dedup_sent_window_minutes=240`、`dedup_last_message_window_minutes=240`、`dedup_weather_window_minutes=1080`（去重窗口）；
- 静默时段默认关，设了就是 `quiet_start=23:00` / `quiet_end=07:00`、`quiet_timezone=Asia/Shanghai`（`configuration.py:228-229`，判定含跨午夜回绕：`proactive/preferences.py:53-57`）；
- 主开关 `enabled` 默认 **False**（`configuration.py:228`），逐目的还有 `purpose.enabled/weight/pause_until`（`:282-283`）。

所以「低频」不是一个数字，是几层乘出来的：1 小时的槽 × 强度系数 × 未回复减速 × 小时活跃曲线抽样 × 去重 × 静默时段 × 24 小时额度 × 收尾静默。

### 5.2 强度档（会改间隔的乘数）

`configuration.py` 里 `INTENSITY_PRESETS`：

```
"off": {"interval_factor": 1.0, "idle_factor": 1.0, "burst_messages": 0, "body_chars": 0},
"balanced": {"interval_factor": 0.8, "idle_factor": 0.7, "burst_messages": 2, "body_chars": 300},
"high_private": {"interval_factor": 0.5, "idle_factor": 0.35, "burst_messages": 3, "body_chars": 300},
"live": {"interval_factor": 0.2, "idle_factor": 0.1, "burst_messages": 3, "body_chars": 400}
```

可以看见「低频 vs 高频」被收敛成四个预设，而不是让用户直接改十几个时间参数。

### 5.3 防打扰与「不话痨」

- 未回复减速：`multiplier = min(上限2.2, 1 + steps*0.35)`（`proactive/preferences.py:80-84`），`unanswered_pause_after` 到了直接停（`:76-78`）。
- 收尾静默：连续主动超过阈值后，强制安静 `proactive_closing_grace_minutes`（默认 45 分钟，`rhythm.py:238-252`），注释写着「连续自愿联系以一段被hold的沉默结束，而不是无尽独白」。
- 突发轮有上限且必须挂在一次「已确认送达」的联系后面；投递未确认就结束这一轮（`rhythm.py:164-187`）。
- 抽样用**确定性种子**而不是随机数：`sample([context.key, origin_contact_id, "burst-gap"])`，同一个槽反复轮询不会重新摇号（`rhythm.py:34-36`）。这一条对可复现性帮助很大。

### 5.4 失败与重试

主动任务 `max_attempts=1`（`proactive/service.py:145`），**刻意不重试**——重发一条消息比漏一条更糟。投递侧有逐段状态和 `dead_letter`（`service.py:1750`），失败落回执进诊断表，页面上能看到。调度诊断本身有节流（同一 reason 在 `minimum_interval` 内不重复写，`scheduling.py:138-165`），避免诊断日志自己把库写爆。

---

## 6 配置：三个数，不是一个「900+」

| 口径 | 数量 | 位置 |
| --- | --- | --- |
| AstrBot 面板 schema（顶层分组 15 个） | **142** 个叶子字段 | `_conf_schema.json`（自己递归数的；string 54 / int 35 / object 15 / bool 15 / text 11 / float 7 / template_list 3 / list 2） |
| 插件自有配置注册表（V2） | **682** 个字段、**42** 个组 | `docs/V2_CONFIG_SURFACE_20260928.csv`（682 行数据，group 列 42 个） |
| V1 遗留键（迁移审计表） | **1010** 个 | `docs/V1_V2_CONFIG_RESOLVED_20260928.csv`（1010 行，v1_key 全非空） |

`_conf_schema.json` 只有 15 个顶层分组：`performance / storage / staging / target / multi_host / model / segmentation / voice_reply / poke / runtime / weather / service_balance / news / solar_terms / legacy`。真正的配置面在插件自己的注册表里——`companion_v2/configuration/registry.py` 的 `FieldDefinition` 直接构造只有 77 处，绝大多数字段是**循环生成**的：每个主动目的 3 个字段（`proactive/configuration.py:282-283`）、每个周期相位 3 个（`state/cycle.py:29-30`）、每类模型任务一个 profile 等。这就是「一个功能对应多个配置项」的来源。

**「900+ 配置项」的真相**：README 里没有这个数字（全仓 `README.md` 与 `docs/*.md` grep `900` 无命中）。能以代码/文档证实的最大数是 1010（V1 键）与 682（V2 字段）。视频里的 900+ 最接近「V1 遗留键 1010」这个口径，也就是**把老版本迁移审计表里的每一行都算成一项配置**，而不是「现在面板上有 900 个可调开关」。同理「60+ 功能」也不是代码里的常量：能数出来的是 25 处 `ToolDefinition`/`ToolSpec`、7 个原生扩展（Content/Image/Screen/Reality/Together/Game/Live）、35 处 API 路由、20 个命令处理函数，以及左栏 18 个工作区入口（`README.md:341`）。数字口径偏松，方向没错。

---

## 7 可迁移性

### 7.1 能搬到「单机 DSH + markdown 记忆」的

1. **状态的分层：存储离散、投影连续。** 存「上次观测的轴值 + 时间戳」，读时按半衰期投影（`mood/models.py:82-91`）。markdown 里写一句 `joy 7 @ 2026-11-01T21:04` 就够，读的时候现算，不需要定时任务去改文件。这是最省事也最像人的做法。
2. **不对称边界。** 衰减不设限、加速设限（`models.py:110-130`）。要的是「一场不愉快会在半天内淡掉，但一条消息不能把人从 10 甩到 1」。这条规则本身可以照抄成文字规则，不需要代码。
3. **注入预算用字数硬顶，并且 intensity=0 就是零注入**（`humanized.py:54,64-70`）。二夏可以直接定：状态块 ≤220 字，只允许 2 个面，多了砍。
4. **能力归属判定 + 失败倒向自己 + 不留持久标志**（`capabilities/ownership.py:18-29,122-136`）。这条对「二夏 + helper 8766」同样成立：8766 挂了，摘要/转写要么跳过要么退回本地做，而不是让整轮对话失败；也不要因为一次失败就在配置里写死「helper 已停用」。
5. **一轮里任何板块失败都不阻塞回复，且记录每块的字数和耗时**（`core_reply_context.py:252-274`）。二夏的 markdown 三件套读取完全可以照这个包一层：读不到就少一块，并在日志里留一行 `section=记忆 state=unavailable chars=0`。
6. **主动消息的确定性抽样 + 收尾静默 + 未回复减速**（`rhythm.py:34-36,238-252`、`preferences.py:80-84`）。这三样都不依赖 AstrBot，用「按天/按小时取哈希」就能实现，且可复现。
7. **软上限只延后台、主链豁免**（`budget.py:99-126,155-177`）。二夏的「鸡蛋/主粮」正好对应：后台维护（写日记、整理记忆）超预算就顺延，回复本身不延。

### 7.2 绑死 AstrBot 的

- `main.py` 整层：`from astrbot.api.star import Context, Star, StarTools, register`，以及 `filter.event_message_type(... priority=240000)` 的插队式监听（`main.py:523-575`）。
- `astrbot_host/` 全部 913 处反向依赖：人格（persona）、Provider 路由、LLM 工具注册、消息段（`TextPart`、`func_tool`/`ToolSet`）、平台发送回执。`core_reply_*` 那一套本质是**在 AstrBot 的核心回复管线上做钩子**（`inject_core_reply_prompt`、`request_hook`、`adopt_core_reply_event`），离开这条管线没有意义。
- 存储形态：单一 SQLite + 版本化 schema（`storage/runtime.py` 的 `_initialize_schema` 一个函数 900 行）+ 可重建的向量库。二夏是 markdown + 本地 helper，这一层要换掉而不是搬。
- 页面：`pages/陪伴小屋`（22MB 前端，163 个文件）通过 AstrBot 的 Web 插件桥接，`test_bridge_bootstrap.cjs` 之类只在宿主里跑。

一句话：**设计思想几乎全可搬，代码几乎全不可搬。** 值得抄的是「怎么想」，不是「怎么实现」。

---

## 8 工程质量

### 8.1 测试：量很足，但 CI 只跑一小撮

- `tests/` 793 个文件、11.08MB，其中 `.py` 709 个、`.cjs`（Node 前端测试）84 个。`pytest.ini` 只写了 `testpaths = tests`。
- 覆盖面看得出是真在测行为：`test_role_state.py` 56KB、`test_memory_*.py` 二十多个、`test_proactive_*.py` 四十多个、`test_core_reply_*.py` 五十多个、`test_config_editor.cjs` 134KB、`test_setup_guide.cjs` 133KB。
- 但 CI（`.github/workflows/ci.yml`）只做一个 `release-contract` job：查空白 → 装 5 个轻依赖 → 跑 **9 个** unittest 模块（发布契约、密钥扫描、配置迁移、回复管线回归、图片协议等）+ **3 个** node 测试 → 构建发布包 → 校验包。**709 个 py 测试里 CI 只跑 9 个**。这是「测试很多、回归保护很少」的典型：本地能跑，合并没有门槛。

### 8.2 大文件硬伤

按缩进粗测（同一缩进级的下一个 `def` 视为结束）：

| 文件 | 行数 | 最长函数 |
| --- | --- | --- |
| `astrbot_host/legacy_api.py` | 3894 | `_data_apply_sync` 331 行 |
| `companion_v2/storage/runtime.py` | 2954 | `_initialize_schema` **909 行** |
| `companion_v2/storage/schema.py` | 2155 | `_v6_statement` **1494 行** |
| `companion_v2/proactive/service.py` | 1808 | `_generate` 364 行 |
| `companion_v2/proactive/scheduling.py` | 1718 | `_plan` 277 行 |
| `companion_v2/storage/backup.py` | 2284 | `_write_bundle` 99 行（函数短但文件长） |

`_v6_statement` 1494 行基本是一整段 SQL DDL 拼装，`_initialize_schema` 909 行是迁移编排。这两个是真硬伤：改一行要读一千行，且几乎没有拆分点。其余大文件多是「很多小函数堆在一起」，可读性尚可。

另有一处结构性负担：`companion_v2/legacy/`（30 个文件）+ `legacy_materials.py`（63KB）+ `data_migration.py` / `configuration_migration.py`（各 1.8 千行）——为了从 V1 平滑升级，迁移代码和业务代码差不多重。

### 8.3 依赖

`requirements.txt` **19 个包**，注释写得比依赖多（每条都说明为什么需要、为什么不写死版本）。重的几个：`opencv-python-headless`、`numpy`、`sounddevice`/`soundfile`、`PyMuPDF`、`mijiaAPI==4.1.3` + `fastmcp==3.4.2` + `mcp`（米家 MCP）、`lunarcalendar`。有几处注释是踩坑记录，例如「7.0.1 之前 PDF/PPTX 在干净安装上直接失败，因为这几个依赖没声明」，以及 Pillow 不写死版本以免和宿主的依赖守卫打架。这种注释质量少见。

### 8.4 其他

- 中文注释密度很高，且大量注释在解释**为什么**（故障复盘、边界理由），不是解释做了什么。`ownership.py` 开头 29 行就是一篇设计说明。
- 版本化 schema 有 20 多代（`V20_REQUIRED_TABLES` → `V28_REQUIRED_TABLES`），`storage/schema.py` 里能看到每一代的必填表集合，升级路径是设计过的。
- `docs/` 57 个文件 5.86MB，26 个 md 是审计/校准/迁移报告（`V1_V2_CONFIG_CALIBRATION_20260926.md`、`PROMPTS_INVENTORY_20261018.md` 等）。这些文档和代码对得上（我按 CSV 抽查了 `pages\陪伴小屋` 和 `memory_atoms`）。
- `tools/` 96 个文件，是构建、校验、实验脚本（`laya_decision_experiment.py` 1394 行是决策实验台）。

---

## 附：最值得学的三点，和最该防的坑

**值得学**

1. 状态「存离散、读投影」——半衰期回归 + 不对称边界（`mood/models.py:82-130`）。这是把「像人」变成可计算的最省事写法。
2. 上下文的「稳定前缀 / 变动本轮」二分，并且**把变动块做成临时片段不进历史**（`core_reply_context.py:545-548`、`core_reply_perception.py:603-609`、`core_reply_tools.py:638-643`）。这是省 token 里唯一真正有效的结构性手段。
3. 能力归属的失败方向：**外部挂了必须倒向「自己来」，且不留持久标志**（`capabilities/ownership.py:18-36`）。这条能直接治「插件加载失败就整晚不记事」。

**坑**

1. 「900+ 配置项 / 60+ 功能」是口径游戏（1010 是 V1 遗留键，682 是 V2 字段，面板上只有 142），别拿宣传数字当复杂度评估。
2. 709 个测试但 CI 只跑 9 个，等于没有回归门槛；fork 之后自己加 CI，别指望上游。
3. `_v6_statement` 1494 行、`_initialize_schema` 909 行，是「改不动」区。任何 schema 改动都要预留读一千行的成本。
4. 状态维护缺省是**关**的（`state/configuration.py:24`），主动联系缺省也是**关**的（`proactive/configuration.py:228`）。视频里那种「连续拟人状态」是打开之后的效果，装完默认是个安静的插件。
5. `pages/` 目录名在解压后乱码，若哪天要真跑前端，先修这个，别去改代码里的路径。
