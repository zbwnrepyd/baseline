# Baseline — 产品需求与技术架构规范（MVP v1.0）

> 状态：产品目标与验收规格，部分目标尚未实现；当前能力和限制以 `README.md`、`ARCHITECTURE.md` 为准。更新：2026-11-18。目标读者：Codex 主 Agent、并行子 Agent、项目维护者。
> 本文件定义**为什么做、做什么、何时算完成**；精确字段和接口见 `CONTRACTS.md`；协作规则见 `AGENTS.md`；任务分工见 `PARALLEL_PLAN.md`。

> 已确认边界：模式从有效行动 Claim 归纳，Case 用作同事件证据容器；来源模态与事件状态分开，单例与复核拒绝组不发布。Web 处理与发现只用 live，fixture 限于隔离测试。文章处理和全库发现独立；角色/用途抽象及有效子组先做真实样本对照，不以模式数量验收。

> 2026-11-18 最终选定「分模块索引」：单层水平导航；资料按收录日→篇数→标题及处理状态浏览；Claim/Case用关键词、人物/公司或类似描述找记录，出处直接可见，状态和来源模态只放标签；主体/文章来源选项按需展开；Pattern按发现完成轮展示新增与变化，可查看完整库。筛选不用下拉框，不增加第二边栏。每轮变化与语义查询独立于抽取/聚类算法。

## 0. 一页决策

**产品定义**：一个证据驱动的商业模式发现系统。输入杂乱文章或结构化经营资料，抽取带证据的结构化陈述，以公司 / 人物 / 产品 / 时间关联为案例（Case），发现重复商业机制，满足独立证据门槛后形成可更新的 Baseline。用户可以微监督地接受、修改、合并、拆分、否定模式；后续通过 API/MCP 复用。

**主链路**：`文档 Document → 陈述 Claim（三元组 + 限定条件）→ Case（某主体的一段行为与观测）→ 候选 Pattern → Baseline（达到证据门槛的模式）→ 反馈 / 再计算`。

**关键选择**：
- Baseline **不设先验业务类别或固定标签**。模式名称、标签、边界由输入案例归纳产生；只设必要的结构字段、状态与证据规则。
- 数据对象是**有来源的陈述**，不是自动宣称为真实的事实。转载不等于新增独立证据；重复公司不能充当多个独立案例。
- 三元组是基础结构，不是全部信息。时间、单位、期间、证据片段、是否存在因果主张、来源属性必须保留。
- Case 是关键中间层。发现比较材料从其有效行动 Claim 构造，Case 用于同事件去重和证据归集；不使用自由摘要替代原始关系。
- Baseline 区分「模式存在」（多个案例重复采取相似做法）与「效果证据」（这种做法与结果的关系）；有相关数据不自动宣称因果成立。
- 人工主要解决异常：实体混淆、重复误判、冲突、错误聚合、重要因果主张；反馈影响后续归纳。
- **单代码库、单 Python 应用、单 SQLite 文件、独立模块**。不引入微服务、Neo4j、Kubernetes、复杂任务队列或预训练分类模型。

## 1. 使用者与可完成的任务

面向个人研究者，输入新闻、采访、创业公司案例、研究报告、CSV 经营数据，辅助中文商业写作和项目评估。

**用户故事**：
1. 我粘贴一篇文章链接或正文，能看到处理状态、原始内容、结构化三元组、证据位置。
2. 同一家公司 / 产品被多个报道提及，系统统一身份，合并同一事件的重复表述，保留不同来源与冲突。
3. 我打开一个 Case，看到「哪家公司、在何时、针对谁、采取了什么措施、观察到什么经营结果、证据来自哪里」。不允许把时间相邻误写成因果。
4. 导入足够多文章后，系统自动提出商业模式候选，自动生成模式名称、说明和标签；没有独立证据门槛的留在候选池。
5. 当模式门槛达成，进入 Baseline；查看相似案例、无结果案例、反例与来源，并看到「只证明有人这样做」或「有结果关联证据」的区别。
6. 我在审核界面选择确认、合并、拆分、排除误归类、修改标签、标记支持/反对/限制条件；下次处理不静默推翻人工反馈。
7. 从页面或 Agent 检索「AI SaaS 怎样通过免费工具增长」「某公司经营变化」，拿到可回溯到文章的回答素材。

**V1 不做**：自动证明因果、行业总体成功率、投资建议、复杂统计推断、大规模爬虫平台、全量网页定时监控、公众号登录态采集、多用户权限系统、复杂信源评分机器学习、完整编辑器、在线协作、知识图谱 3D 可视化、OpenViking 记忆接入。以上不得阻塞 MVP。

## 2. 领域模型：四个主对象

### 2.1 Document：文章与结构化资料

- 保存原文或文件内容、标题、URL、作者、发布时间、抓取时间、内容哈希、语言、来源方式。
- 可导入：粘贴纯文本、Markdown、单个公开 URL、CSV；PDF 可通过已安装的文本解析器扩展，扫描版 OCR 不属于 MVP。
- 原始文本持久化，处理后的 Markdown/text 另存；两者可回溯。内容相同的重复导入幂等。
- source_origin 表示该报道引用的**最初信息源**（可空 / 未知），用于计数时去重：十篇同源转载只是一组独立信息来源。
- source_reliability 为 1—5 的**人工可编辑经验评级**或 null（未知），不是「事实为真的概率」。同时记录 `source_kind`（官方公告 / 创始人自述 / 财报 / 第三方报道 / 转发 / 未知等开放字符串）、`source_note`。允许新增类型，不依赖固定业务词表。

### 2.2 Claim：来源绑定的结构化陈述

最小形式：`subject – predicate – object`，外加时间、数值、条件、证据与陈述模态。

- `subject` 可以是人物、公司、产品，或未消歧的文本；`object` 可以是实体或文本。
- 允许 `predicate` 动态生成，但相近谓词可以归一：如「推出」「上线」；不要事先穷举成长方法类型。
- `claim_kind` 是**数据结构性质**（`event`、`metric`、`statement`），不是业务标签分类。
- `modality` 是**话语性质**（`observed`、`reported`、`opinion`、`forecast`、`hypothesis`），不等于真假判断。
- `causality_claim` 可为 `none` / `asserted` / `supported_by_comparison`，只表示**文本或证据中如何主张因果**；不要将其直接解释为因果已证实。
- `evidence_quote` 与 `evidence_start/end` 记录原文所在位置；找不到可匹配出处则标记 `needs_review`，不得无来源地写成已证事实。
- 复合句拆成多个 Claim；可通过 `event_key` / `canonical_group_id` 连起来。必要时记录价格调整、增长指标等多个 Claim；Case 才将其重组。
- 原始 Claim 是追加式记录。新证据可补充、反驳、标注重复，不直接覆盖来源文本。

### 2.3 Case：可比较的经营行动案例（不可省）

一个 Case = **一个主体在可界定的时间窗口内，针对某类需求或对象，采取一项核心行动，及其可观察结果/环境**。不是简单的「一个公司一条记录」。同一公司有多项经营动作，就有多个 Case。

字段建议：`id`、`primary_entity_id`、`actor_person_ids`、`product_ids`、`time_start/end`、`problem`、`action`、`target`、`mechanism_text`、`context`、`outcomes`、`metric_claim_ids`、`supporting_claim_ids`、`contra_claim_ids`、`source_origin_ids`、`case_fingerprint`、`review_state`。

约束：
- `action` 是实际做法，`mechanism_text` 是解释这一做法为什么**可能**起作用，`outcomes` 是观察到的结果；三者严格分开。
- 一篇文章可产生多个 Case；一个 Case 可有多篇文章的证据；一个 Case 可以没有结果数据。
- Case 以公司/产品与核心行动 + 近似时间窗口去重，不因为换媒体就新增一个成功案例。
- Case 保留「缺少结果数据」，不猜测结果。

### 2.4 Pattern / Baseline：归纳出来的动态模式

系统先产出**候选 Pattern**，达到门槛后将状态升级为**Baseline**。可以共用一个 `patterns` 表，区别在 `status`，避免两个库之间重复拷贝。

一条 Pattern 存储：`id`、`name`、`summary`、`mechanism`、`applicable_conditions`、`generated_tags`、`supporting_case_ids`、`counter_case_ids`、`unknown_outcome_case_ids`、`independent_entity_count`、`independent_origin_count`、`outcome_coverage`、`evidence_level`、`status`、`version`、`created_at`、`updated_at`。

- `generated_tags` 来自模型对成员案例的归纳，不受预设业务类别约束；相近标签可以合并，人工可重命名。
- `evidence_level` 为 `pattern_only`、`observational_outcomes`、`comparative_evidence` 三种**证据表达**，非 0.8 可信度。
- 阶段状态：`candidate` → `active`；受输入或反馈影响后为 `needs_recompute`，重新发现后重新判定；`disputed` 表示存在争议或无法唯一确定后继，另有 `superseded`、`archived`。新证据不静默覆盖人工审核。
- 不把支持案例数除以收录公司数直接宣称「行业普及率」；只报告当前案例库中的观察。

## 3. 事实库与 Baseline 库：逻辑分离、物理简化

V1 只用一个 SQLite 文件；默认新库为 `data/baseline.sqlite3`，本机现役资料库以 README 指定的 `data/core-chain.sqlite3` 为准。逻辑上把 `documents/entities/claims/cases` 视为**陈述与证据层**，`patterns/pattern_cases/feedback` 视为**归纳层**。未来有需要再迁 PostgreSQL；不要提前为双数据库写同步系统。

最少的持久化表见 `CONTRACTS.md`。一切 Pattern 都能反查 Case → Claim → Document → evidence_quote；没有证据的 Pattern 不可进入 `active`。

## 4. 流水线与规则

### 4.1 导入

- 用户输入 URL / 文本 / Markdown / CSV；先计算内容 hash，查重后存储。
- URL 使用 Trafilatura 提取正文；抓取不到时允许手工粘贴，不反复尝试绕过站点访问限制。
- CSV 初期由简单列映射转换成若干 metric Claim；不要求自动识别任何可能的 CSV 列名。
- 一个 Document 的失败不影响其他 Document；页面能看到错误和重试入口。

### 4.2 结构化抽取

- 通过 `LLMProvider` 接口调用任意兼容服务端/API；模型名称、base_url、key 由环境变量或配置提供。允许本地 Ollama/OpenAI-compatible 接口，严禁业务逻辑依赖具体供应商。
- 单篇长文按标题/段落拆分，保留稳定片段起止偏移；输出经 Pydantic Schema 验证的 Claim 候选。**不是固定字数直接当 Case**。
- 每个 Claim 至少有来源、主体、谓词、宾语、原文证据；解析失败的候选进入错误报告，不造假修复。
- 建议第一轮每篇只抽取可复用的商业行为、数据、人物公司产品关系、判断；不强制每句话都变三元组。
- Web 处理和发现固定使用真实模型；没有配置时明确报错并允许重试。`fixture` 仅在隔离测试库中使用，不能作为真实抽取验收。

### 4.3 事实归一与冲突

- 先按规范化名称、URL、域名、别名匹配实体；有疑义创建待审核候选，不强行合并。
- `document` 通过 canonical_url / 内容 hash 去重。`claims` 通过主体+谓词+客体+时间/口径以及证据来源识别等价组。
- 多篇转载归属同一 origin_group；支持来源数按 origin_group 计，不按 URL 个数计。
- 只有**同主体、同指标定义、同一时间范围、同口径而值相互矛盾**才构成数值冲突；不同月份和 ARR/MRR 口径不混在一起。
- 冲突或关键关系歧义进入审核队列；普通内容自动继续。

### 4.4 形成 Case

- 在主体 + 核心行动 + 时间窗口内合并相关 Claim，产出 Case。
- 允许无结果 Case；结果从明确的 `metric` Claim 或报告结果取得，不根据「先发生后发生」生成因果连线。
- 每个 Case 保留成员 Claim 和来源 origin 集合；可通过 UI 将误合并的 Case 拆分、将重复 Case 合并。

### 4.5 模式发现（核心差异化）

**绝不预设具体增长模式、定价类别、行业标签。** 当前生产发现如下，角色/用途抽象与混组子集复核仍为实验方案。

1. 从 Case 的有效实际行动 Claim 构造临时 `DiscoveryCase`：主体类型、动作、对象与有证据的背景用于向量比较，真实 Claim 与引句用于复核；不使用 Case 的自由 `pattern_text` 或模型常识补齐机制。
2. 默认多语 MiniLM 批量编码比较文本。Embedding 提供者可通过接口注入，构造器可指定型号；CLI/Web 尚无嵌入型号配置项。发现每轮重新编码，尚未使用数据库向量缓存；Web 相关检索另有进程缓存，两者不混为一项能力。
3. 当前以 Python 平均链接聚类召回候选，默认余弦相似阈值 0.75。先应用 must-link/cannot-link，形成至少两个不同主体的候选；单例不发布。阈值是调参值，不是置信度，大样本校准仍待完成。
4. 人工成员反馈先于 LLM 复核；复核须给出完整共同陈述及每个成员自身的行动支持。仅共享行业/关键词或整组复核拒绝的不发布；混组中的有效子组尚不自动提取。统计和晋级在最终反馈后执行。
5. 模式 ID 稳定匹配并保留版本，人工名称、标签和关系按反馈重放；条件编辑仍是目标清单中的未实现项。最终模式与完成轮快照原子保存；界面按完成轮比较变化，不以版本递增猜测新增知识。

### 4.6 形成正式 Baseline 的门槛（可配置的默认规则）

候选 Pattern **同时满足**：
- `distinct_primary_entities >= 3`，当前以规范化主体 ID 去重。目标是不把同一集团或同一产品当作多个独立样本；当前未沿 `parent_company_id` 合并集团计数，仍需人工核对主体独立性。
- `distinct_origin_groups >= 2`，至少两个已确认的原始来源组；未知来源不计入已确认来源数，同一 origin 的转载只计一次。
- 每个计数案例都有可追溯的实际商业行为证据；机制一致性经过 LLM 二次确认（模型评分不能代替人工审核状态）。
- 不存在阻止成立的未解决**核心事实错误**，例如主体误认、动作不存在；普通观察分歧允许 Baseline 附带争议说明。

满足门槛后自动设为 `active`，并明确 `evidence_level=pattern_only` 或更高；**不需要人工批准每条 Baseline**。低于门槛保留 `candidate`。单一大号吹嘘不会自动晋级。门槛只是起步参数，后续由 SelectBench 和实际误判案例修订。

效果维度：只有相关结果指标且口径可对照，才报告观察到的关联；有快照时只做横向案例对照，有时序才做前后比较；不把「采用方法后增长」自动定性为「方法导致增长」。

### 4.7 新证据更新

- 导入并处理新文章生成 Claim/Case，使受影响模式待重新计算；显式重新发现时，对全库 Case 更新模式、成员和证据摘要。
- 存储版本：新增、移除证据、标题/机制/条件的重大变化形成版本记录；小的计数更新可直接刷新统计并留事件日志。
- 未解决冲突、人工 `cannot_link`、强反例使模式进入 `disputed` 或提示人工；不要物理删除原始证据。
- 重新运行时所有人工反馈优先生效，且有重算按钮。

## 5. 人工微监督与审核队列

以下是反馈能力的目标清单，并非全部已经暴露在界面；当前支持范围见 `README.md` 和 `CONTRACTS.md`：

- 对事实：`correct_claim`、`link_entity`、`mark_duplicate`、`flag_conflict`。
- 对 Case：`merge_cases`、`split_case`、`exclude_case`。
- 对 Pattern：`accept_pattern`、`rename`、`retag`、`merge_patterns`、`split_pattern`、`mark_case_support`、`mark_case_counterexample`、`mark_case_irrelevant`、`set_condition`。
- 每次反馈保存：目标、动作、之前值、之后值、说明、操作时间；无需复杂审批流或角色权限。
- 优先显示有冲突、未解决实体、聚类边界附近样本、有明确因果措辞但缺乏结果证据的候选；普通内容自动处理。
- 人工可以标记「原文宣称因果」以及「具有对照/识别证据」，但**不能用一次点击就变成已证明因果**。

## 6. 极简界面

独立 React + TypeScript Web 应用通过 HTTP API 提供四类平级列表：文档、Claim、Case、Pattern / Baseline。一行表示一个对象；选中后可同时保留关联对象和原文证据，对象地址可复制并恢复。

文档支持正文和公开 URL 导入，显示处理产物、未组装原因及来源确认；Claim 可修正主体；Case 展示行动、背景、结果及对应证据；Pattern 展示成员、来源计数、晋级条件及成员反馈。处理本篇文档和重新发现全库模式是两个操作。

Web Claim/Case 已支持本地相关检索；MCP 旧搜索仍为字符串匹配。文件及 CSV 上传、案例合并拆分界面、独立审核队列尚未实现；现有入口与限制以 `README.md` 为准。

## 7. API 与跨端调用

- 业务能力通过稳定的 Python 服务函数暴露；FastAPI HTTP 接口、CLI 和 MCP 共用同一 service。独立 Web 前端只调用 HTTP API。
- 本地 MCP 以 `stdio` 运行，支持输入并处理资料、显式发起全库模式发现，以及检索和读取产物与证据。
- ChatGPT 等不能直接访问本机 stdio 的客户端，需后续部署**远程 HTTPS + Streamable HTTP + 相应授权**；这不应阻塞本地 MVP。MCP 官方 Python SDK 已提供 stdio 和 Streamable HTTP。按锁文件中的实际 SDK 版本核对接口，避免混用不同版本示例。
- 外部调用返回结构化 JSON + 来源 ID / URL / 原文引用，不直接返回没有根据的「行业普遍如此」判断。
- V1 提供 FastAPI HTTP 服务和 OpenAPI Schema，供独立 Web 客户端及外部工具调用；HTTP、CLI、MCP 均为同一服务层的薄适配器。

## 8. 技术与运行

**依赖策略**：后端 Python 3.12+、`uv`、`fastapi`、`pydantic`、`sqlite3`、`trafilatura`、`httpx`、可替换 Embedding 提供者、`scikit-learn`、`mcp`、`pytest`、`ruff`；前端 React、TypeScript、Vite。锁定 Python 和 npm 依赖；抽取/复核型号与服务地址通过环境变量选择，嵌入型号的现有边界见 §4.5。

**默认结构**：

```text
baseline/
├── AGENTS.md
├── BASELINE_SPEC.md
├── CONTRACTS.md
├── PARALLEL_PLAN.md
├── pyproject.toml
├── .env.example
├── src/baseline/
│   ├── domain/           # Pydantic contracts / pure types
│   ├── store/            # SQLite / migrations / repositories
│   ├── ingest/           # source adapters, parse, CSV mapping
│   ├── extract/          # prompts / LLM provider / claim parsing
│   ├── resolve/          # entity, claim dedupe, contradictions
│   ├── cases/            # assemble, merge, split
│   ├── discovery/        # embedding, cluster, summarize, promote
│   ├── review/           # feedback/replay
│   ├── services/         # application operations and search
│   ├── api/              # FastAPI HTTP adapter
│   ├── mcp_server.py     # MCP adapter
│   └── cli.py            # import/process/discover commands
├── web/                  # 独立 React + TypeScript 前端
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
└── data/                 # local DB, original text, optional cache
```

**作业执行**：本地单进程 / CLI 批处理，SQLite WAL，按文档幂等重跑；单写者。MVP 先不引入 Redis、Celery、分布式锁。支持单文档重试；持久化向量及模型输出缓存仍为目标，当前相关检索仅使用进程向量缓存。模型/Embedding 无法调用时保留文档状态与失败原因。

**接口注入**：抽取模型、Embedding 模型、来源解析器、存储 Repository 都是可替换接口；但不做庞大依赖注入框架。接口放 `domain/ports.py`，默认实现放各模块。

**本地模型**：首版可以用 API 以获得稳定结构化输出，也允许兼容接口的本地模型。模型不可用时显示错误；Fixture 只用于隔离回归测试。

## 9. SelectBench：把质量变成可回归的样本

- 建立 30—50 篇混合文章的固定测试集（中英文、原创/转载、相同实体、指标口径冲突、没有结果的案例、明确反例）。
- 数据集包含：应抽取的关键 Claim、对应源段、正确实体归属、应合并/不应合并的 Case、预期候选模式关系；不必对所有句子标注。
- 先进行人工审核形成 golden 集；评估 Claim 引用准确性、实体消歧、来源独立计数、模式纯度、假阳性、反馈重跑一致性。
- **禁止把训练/调参样本当作独立验收样本**。保留固定未参与阈值调整的 holdout 文章，用来做回归评估。
- 不追求一个综合「80%可信度」。每个指标单独报告：`source_span_match_rate`、`entity_accuracy`、`pattern_precision`、`false_promotion_count`、`review_override_survival`。

## 10. 交付与验收（必须有真实端到端）

**最低真实验收**：
1. `uv sync`、初始化数据库，启动 API 与独立 Web 前端。
2. 导入 10—20 篇真实文章，保留原文；重复、冲突等确定性边界另在隔离 Fixture 测试中验证。
3. 抽取并查看三元组；至少一种实体关系可点击回溯到具体文章证据。
4. 能看到跨文章合并后的同一个 Case，且重复转载没有增加独立案例数。
5. 发现至少 1 个候选 Pattern；满足可配置门槛后变为 active Baseline，不满足的仍在候选池。
6. 使用 UI 排除一个误归类 Case、合并或拆分一个模式，重跑仍保留人工约束。
7. 在 UI 或 MCP 查询 Baseline，拿到 Case、Claim、来源和证据文本。
8. LLM 不可用时显示可恢复错误；Web 只使用真实模式，Fixture 测试结果不混入真实验收。
9. `pytest`、`ruff check` 通过；有简短 `README`、`.env.example` 和真实数据启动命令。

验收重点是闭环可用，不是代码行数、图谱节点数量或技术名词数量。

## 11. 优先级、退出条件与演进

**P0**：文档导入、事实结构化、Case 组合、候选发现、晋级、微监督、可查看证据。  
**P1**：继续评估相关检索质量、CSV 指标、稳定更新和 SelectBench。Web Claim/Case 本地相关检索及完成轮记录已交付；本地 MCP 输入、发现与证据读取已实现，旧搜索尚未接入相关排序。

**P2**：远程 MCP、自动化采集、真正的时间序列指标对照、大规模归纳、图谱可视化。

**不做更重架构的条件**：当单机能处理目标批量、检索可用且回归效果足够时，不迁 PostgreSQL / Neo4j、不加更多 Agent 服务。若多次 SelectBench 表明「Case → 模式归纳」并不优于段落检索，则保留事实与 Case，缩减自动归纳，避免把错误模式包装成结论。

## 12. 参考与技术事实（2026-11 查验）

- Codex 对 `AGENTS.md` 的使用与工程协作：https://developers.openai.com/cookbook/examples/codex/iterating-development-workflows-with-codex
- 避免过长工程指令：https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra
- MCP Python SDK v2：https://py.sdk.modelcontextprotocol.io/
- sklearn 层次聚类：https://scikit-learn.org/stable/modules/generated/sklearn.cluster.AgglomerativeClustering.html
- uv 项目管理：https://docs.astral.sh/uv/guides/projects/
- SQLite FTS5：https://www.sqlite.org/fts5.html

> 本规范是可实施的初始架构，而非宣称有一种已在行业中证实的“最优”设计。Codex 可以在不改变核心领域不变量的前提下，选择更少代码、更轻依赖的等价实现。

## 13. 2026 修订：范围、抽取、反馈与独立前端

本节整合 `REVISIONS.md` v1.2 和用户对前后端分离的最新要求；本节与前文示例不一致时以本节及 `CONTRACTS.md` 为准。

- 文档均可抽取 Claim 并检索；只有明确主体与行动的内容生成 Case。Case 与 Pattern 面向可比较的行为，不预设领域分类。
- 短文整篇、长文按段落抽取 Claim 与 CaseDraft；每段校验失败可重试一次，失败保留错误，其余段继续。每个 CaseDraft 至少引用一条行动 Claim；各段的 Claim 索引拼接时必须重映射。
- 模型只返回证据引句；程序在对应原文分段中定位。无匹配或多处歧义标记待审，不把无可靠证据的案例计入晋级。
- 相同主体、重叠时间窗口及行动相似性用于 Case 合并候选；时间未知或歧义需保守处理。同一草稿的幂等标识包含来源身份，不把跨时间的重复行动当成同一事件。
- 来源分组记录原始出处及依据；相似文本和来源提示只是候选，未知独立性不能自动算作多个独立来源。人工可纠正归组。
- Pattern 的成员关系与效果评价分开；反例不减少模式存在的主体数。发现顺序为聚类、应用人工成员约束、模型复核最终成员、统计、晋级；人工约束不能被自动运行推翻。
- 人工更正与关联在对应的下游计算前生效；人工命名、标签、条件和成员关系优先，计数、状态、证据等级可按规则重算。冲突进入审核，不删除历史证据。
- Step 0 是首次开发阶段的真实抽取验收；当前实际验证范围与未完成项见 `README.md`。
- Web 前端与 Python API 独立构建和运行；后端服务层同时供 HTTP、CLI、MCP 使用。不存在预设的未来模型名称，提供可配置模型适配器。
