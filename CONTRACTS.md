# Baseline — 数据契约与接口（Contract Freeze v1）

## 2026-11-28 案例新增日期

- `GET /api/case-days?query=&search_mode=keyword&sort=newest&limit=&offset=` 返回日期目录 `items=[{day,case_count}]`、匹配案例总数 `case_total` 及标准分页字段，`total` 为分组数。支持 `newest/oldest` 和原有关键词／相关检索。未记录新增时间的分组用 `day=null`，排在有日期的分组之后。
- `GET /api/library/cases?added_day=YYYY-MM-DD` 按 Asia/Shanghai 的案例首次入库日筛选，`added_day=undated` 读取未记录首次入库时间的案例。筛选先于计数和分页，可组合搜索，摘要中的 `added_at` 为 UTC 时间戳或 `null`。
- SQLite 在首次插入 Case ID 时记录 `added_at`。同 ID 重抽或更新沿用原时间，拆分产生的新 ID 记录新时间。列表按新增时间倒序，相关文本搜索按匹配度排序。

## 2026-11-29 材料溯源与原文导入

- `POST /api/documents` 接收 `text`、单篇 `url` 或 `pdf_base64`（可同时附 `text` 作为说明）。`resolve_sources` 默认 `false`。设为 `true` 的文字或 PDF 走通用溯源，返回 `{items: [{title, document_id, status, source_url, error, quote, relation}]}`。单链接及普通保存返回 `DocumentDTO`。失败项保留原因，`document_id` 和 `status` 为 `null`。搜索发现的匹配返回 `quote` 原文引句及 `relation=support|conflict|context`；直接给定的引用无须标注关系。Web 对文字和 PDF 自动开启溯源，用户选择按纯文本保存单个链接时关闭。
- `import_and_process_document` 在 `mode=live` 时同样支持 `resolve_sources=true` 和 `pdf_base64`。成功项还含 `processing` 和 `ui_path`，各项错误也汇总到顶层 `errors`。单篇字段继续用于单篇调用。
- 链接取回原文。无链接时，live 模型每轮可提出最多四条检索线索，候选 URL 来自已有资料来源和可选的 Brave Search。只有可在抓取正文中逐字定位的搜索引句才形成匹配。Founderland 编号条目仍按公开 sitemap、主体和刊发日定位。原文按正文哈希去重。同来源、同刊发日且历史记录末尾为完整正文时复用旧 ID。

## 2026-11-18 分模块索引（覆盖先前常驻筛选条）

- 主导航为单层水平导航；资料按收录日、Case 按新增日浏览，Claim 支持描述查询，Pattern 默认最近完成的 live 发现变化。URL 保留条件、日期目录页及日内页。
- `GET /api/document-days?query=&status=&source_kind=&limit=&offset=` 返回 `DocumentDayPageDTO`：`items=[{day,document_count}]`、`document_total`（匹配文章数）及标准分页字段，total 为日期数。日期以 ingested_at 的 Asia/Shanghai 收录日为准。`/api/library/documents` 增加 `collection_day=YYYY-MM-DD`，与目录使用相同搜索/硬条件。
- Claim摘要增加 `document_ingested_at`；Case摘要增加 `primary_entity_id`、`sources=[{document_id,document_title,ingested_at,claim_id}]`，来源只取仍 active 的行动关联，每篇文章一次，待审来源仍可查看，摘要不替代Case成立资格检查。
- Claim/Case列表增加 `search_mode=keyword|related`，旧客户端默认keyword，Web非空查询默认related；摘要 `match_kind=keyword|similar|null`。相关检索先应用所有硬条件再排序/分页；整串已知名称或别名按实际主体/对象参与者匹配，显式entity_id仍保持主主体语义。Case查询纳入行动引句，模型失败返回关键词结果及分页外壳 `search_warning`。查询不写业务关系。
- `GET /api/discovery-runs?mode=live&limit=&offset=` 返回 `BrowsePage[DiscoveryRunSummaryDTO]`，按完成时间倒序；包括id、mode、started_at、completed_at、input_revision、pattern_ids、new/updated/retired/unchanged_count及changes。change含kind(new/updated/retired)、pattern摘要、previous_status、members(case_id/subject_name)、added/removed_case_ids、outcome_changed_case_ids、definition_changed、evidence_changed、promoted。retired表示退出本轮有效结果，可能为归档、替代或争议，保留真实status。无记录返回空列表。
- `Repository.save_patterns(...,completed_run=DiscoveryRunDTO)` 将轮次及模式批次在同一事务保存，失败或revision冲突一同回滚；成功零结果也记录完成轮。内部snapshots用于下一轮比较，不返回HTTP。对比上一完成轮最终内容而非version增量，排除集合顺序及中间needs_recompute噪声；首轮已有模式作存量基线，历史身份恢复属于更新。fixture/live历史分别读取。

## 2026-11-18 组合筛选与可追溯清洗（已实现）

- `/api/library/{kind}` 保留关键词及关联参数，新增可选 `entity_id`（Claim 主语／Case 主体／Pattern 有效成员主体）、`event_status`（Claim）、`review_state`（Claim/Case）、`source_kind`（Document）。字段之间 AND，筛选先于计数与分页；不支持的组合返回 400。
- `GET /api/entities?query=&limit=20&offset=0&entity_id=` 返回 `BrowsePage[EntityOptionDTO]`，选项为 `{id,name,kind}`，名称或别名匹配，entity_id 可精确恢复选中项。主体按身份筛选，不按显示名模糊过滤。
- 前端 `filters` 随列表 URL 保留；改变筛选回第一页。文章来源类型、来源文章、独立来源组为不同概念。
- Claim/Case 连续句是确定性的显示视图，保留原谓词作用域与原文引句。Claim 的 Web 界面只在陈述旁交代影响读法的来源语境，事件状态、来源模态和复核状态仍供后端组装、证据核对及 API 使用。Case.target 独立成句，结果和机制分别表达。
- `DocumentDTO.source_segments=[]`、`cleaning_version=null` 向后兼容；每段 `{start,end,kind:body|comment|boilerplate|unknown,speaker?,reason?}` 使用稳定 normalized_text 坐标，原文和 hash 不变。`ClaimDTO.source_section=unknown`、`speaker=null` 由程序匹配证据所在分区赋值，不信任模型自行声明归属。
- Live 处理以 v5 提示词选择正文／待判定段落；独立杂项与评论默认不发送。`POST /api/process` 可选 `include_comment_starts=[]` 只允许显式选择有发言者的评论段起点，保留评论者，不自动确认来源组。优先使用 `evidence.paragraph_ids=[id,...]` 引用输入段落，由程序恢复首尾段落之间的连续原文（允许包含原始媒体占位，不允许跨未选评论）；也兼容 `evidence.paragraph_id` 加 quote 的段内定位。仅空白差异允许唯一映射回精确原文，重叠重复也视为歧义；字符修改或跨排除区拼接仍待审。

- 资料与模式的状态筛选单选可取消。Claim 主体和来源可按需搜索，文章按 ingested_at 的上海收录日期进入资料目录。
- 查询值 `event_status=unmarked` 匹配 JSON null 或缺字段，与 uncertain 分开；不写入 Claim 状态枚举。

## 2026-11-16 行动证据与模式语义修订（覆盖旧聚类描述）

- `ClaimDTO.event_status` 独立于来源模态：`actual/planned/negated/uncertain/null`。只有实际行动才可组装实际行动 Case；未知状态的旧抽取须重抽或人工修正。计划、观点、否定和背景 Claim 继续保留，不作为实际采用或已观察结果。
- 模型抽取的每份 CaseDraft 恰好引用一个核心行动 Claim。发现使用当前有效行动 Claim 的主体类型、动作、对象与带引句的背景作为比较内容；Case 是同事件去重与反馈容器，自由 `pattern_text` 不作为发现依据。多来源同对象、同时间的动作表达保留用于复核；混装不同对象/时间的旧 Case 需重抽拆开。
- 向量只召回候选，默认相似阈值 0.75（调参值，非置信度）。至少两个不同主体才能形成跨主体候选，三个主体与两组来源仍为 active 默认门槛。单例、复核拒绝组不发布；旧模式失去成立条件后归档，按 ID 可读。默认列表隐藏 archived/superseded，显式 status 可查询历史。
- `DiscoveryCase` 是带真实 `action_claims/context_claims` 的临时比较视图，不持久化。Reviewer 读取三元组、事件状态与原文，输出 `PatternStatement={actor,action,target?,text}` 和逐成员 `supporting_claim_ids`；actor/action/text 去首尾空白且非空，actor 和 action 必须原样出现在完整 text 中，不能用未解析代词替代主体角色。接受组的每个成员均须引用自身实际行动，跨成员引用或缺失支持会报错。
- `PatternDTO.statement` 保存完整陈述；`witnesses` 由程序按已验证 Claim 生成，含 Case/Claim/Document/Entity ID、具体主体、谓词、对象及原文。主体类型抽象不能抹掉具体主体绑定；产品不因名称相似自动变成公司。
- 上述结构校验证明证据链接存在，不能代替对陈述蕴含、角色和事件状态的语义验收。源文本未给出的机制、结果及因果不能靠模型常识补齐。

## 2026-11-15 核心链路增量

- `DocumentDTO.extraction_mode: fixture | live | null` 保存最近一次抽取的模式，独立于 `source_kind`；旧记录缺失时为 null。证据与 MCP 文档摘要也返回该字段。
- 输入或反馈后，受影响的 `active`、`candidate` Pattern 转为 `needs_recompute`；`disputed` 保留给有争议或无法唯一确定后继的模式。重新发现按实际证据重新判定。旧数据库中的 `disputed` 曾混合两种含义，不能自动可靠区分。
- `POST /api/process` 的部分分段失败返回 422，`detail` 包含完整处理报告及 `errors`，已保存的产物可继续读取；`GET /api/claims/{id}` 读取 Claim，`POST /api/evidence/batch` 批量返回证据，证据包含完整 Claim 和来源。
- `GET /api/cases`、`GET /api/patterns` 支持 `limit` 和 `offset`；MCP 的案例与模式搜索同时返回 `has_more`。Web 主列表使用 `/api/library/{kind}` 按页读取摘要。
- `EntityRef.resolved_name: str | None = None` 保存根据文内上下文解析的主体名称；`text` 和 evidence.quote 保留原文提及。代词不注册为全局别名。
- `GET /api/documents/{document_id}/processing` 返回 `DocumentProcessingDTO`：`document_id`、`claim_count`、`case_draft_count`、`case_count`、`case_ids`、`unbuilt_cases`。每项未形成 Case 的记录含 `draft_id`、`subject_text`、`action`、`claim_ids`、`reason`；由现有草稿及当前证据计算，不新增任务表。`POST /api/process` 也返回这些字段及既有 mode/errors。
- `PatternDTO.promotion_checks` 默认空数组；每项 `PromotionCheck` 为 `key`、`label`、`passed`、`current: int | None`、`required: int | None`。发现时保存实际机制复核、行动证据、独立主体、独立来源四项结果，界面不从状态猜测未晋级原因。
- 来源确认沿用 `POST /api/feedback` 的 `set_origin_group`。主体修正沿用 `correct_claim`，changes.subject 可保留 text 并设置 resolved_name、entity_id=null；服务在保存反馈后重放、解析并组装相关文档，无需重新调用模型。
- Web 主导航为 Document、Claim、Case、Pattern/Baseline；对象与关联证据可并列查看，人工修正放在对应对象中。此决定覆盖旧计划的六页面和详情栈布局。
- 2026-11-16：Web 的 `/api/process`、`/api/discover` 请求固定传 `mode=live`，移除演示加载和模式切换。HTTP、CLI、MCP 保留 Fixture 参数用于隔离回归测试，历史 `extraction_mode` 字段不变。
- `Repository.list_case_drafts(document_id, include_inactive=False)` 可读取历史绑定；重抽组装结束后，将已无任何当前草稿关联的旧 Case 标为 superseded，按 ID 保留证据反查，避免混入当前列表。
- `Repository.discovery_revision()` 返回发现输入的版本；`save_patterns(patterns, expected_revision=...)` 将一轮发现中新旧模式、成员和版本作为单个原子批次保存，同时检查输入版本。任一写入失败或输入在计算期间变化时整批回滚并要求重新发现。模型复核在写入前完成，不在网络调用期间持有数据库事务。其他存储适配器须实现同样语义。
- 处理单篇文章时只重放该文章的上游人工反馈；无法匹配的反馈仍阻止其所属文章处理，不阻止其他文章。Case 自动字段与有效证据随当前草稿重算，排除观点、预测和假设作为行动证据；多文档有冲突时优先本次处理文章的非空字段，其他有效草稿补缺。
- 模式成员的排除、重新纳入与反例反馈先于机制复核；无足够成员时归档并保留原描述，避免空成员请求模型。统计和晋级仍在所有反馈后执行。

> 本文同时包含工程约束和目标契约；当前可运行能力与限制见 `README.md`，现有 DTO/Protocol 见 `src/baseline/domain/`；目标与实现不一致时应明确记录并修复契约缺口。
>
> 这是并行开发的共享协议。主 Agent 在第一波开发时创建 Pydantic 类型与存储迁移，其他 Agent 严格使用这些契约；发现不适配时提一个最小更改请求，由集成 Agent 统一处理。本文件不是要求机械创建每个示例中的所有可选字段。

## 0. 数据纪律

1. 所有内部 ID 使用稳定 UUID/ULID 字符串；不把聚类算法的数字标签当业务 ID。
2. 任何输出 Baseline → Case → Claim → Document 必须可回溯；每个 Claim 只有一个原始 document/原文出处，可被多个 Case 复用。
3. 所有时间采用 ISO 8601；不知道具体日期用 null，不用当前日期代替。指标保留 `period`、`unit`、`definition`。
4. `source_reliability` 是 1—5 的编辑评级，不是概率。`similarity` 是向量相似性，不是正确率。`promotion` 是满足条件的规则结果，不是客观证实。
5. `modality=reported` 不意味着内容被独立确认。`causal_relation` 记录的是证据性质，不默认为因果成立。
6. LLM 输出校验失败允许重试一次，然后标失败/待审；不得吞掉错误后生成空白“成功”。
7. 真实资料使用 `live`，未配置模型应报清楚原因；`fixture` 仅用于隔离测试并明确模拟输出，不进入真实资料库。

## 1. 关键实体与最少表

业务概念：`Document`、`Entity`、`Claim`、`Case`、`Pattern`；工程概念：`Feedback`、`Job`、`Vector`。

目标关系和概念字段如下；实际数据库以 `src/baseline/store/sqlite.py` 为准，部分字段保存在 DTO JSON 中，`jobs`、`embeddings` 尚无完整业务流程：

| Table | 主键/外键与关键列 | 必须守住的约束 |
|---|---|---|
| `documents` | `id`, `source_url`, `title`, `raw_text`, `normalized_text`, `content_hash`, `published_at`, `ingested_at`, `source_kind`, `source_reliability`, `origin_group_id` | `content_hash` 查重；原文不丢失 |
| `entities` | `id`, `kind` (person/company/product), `name`, `canonical_key`, `parent_company_id?` | 稳定 ID；别名归一 |
| `entity_aliases` | `id`, `entity_id`, `alias`, `normalized_alias` | 允许同名歧义，避免全局 alias 唯一导致误并 |
| `claims` | `id`, `document_id`, `subject_entity_id?`, `subject_text`, `predicate`, `object_entity_id?`, `object_text`, `event_time?`, `claim_kind`, `modality`, `qualifiers_json`, `evidence_quote`, `char_start?`, `char_end?`, `canonical_group_id?`, `review_state` | 每条 Claim 关联 Document；引用片段可检查 |
| `cases` | `id`, `primary_entity_id`, `action`, `target`, `mechanism_text`, `context`, `time_start?`, `time_end?`, `case_fingerprint`, `review_state` | Case 不等于公司；同一公司可以多 Case |
| `case_claims` | `(case_id, claim_id, role)` | `role=action/context/outcome/counter` |
| `patterns` | `id`, `name`, `mechanism`, `summary`, `conditions_json`, `generated_tags_json`, `status`, `evidence_level`, `version`, `created_at`, `updated_at`, `review_lock?` | 稳定 ID；无证据不升级 active |
| `pattern_cases` | `(pattern_id, case_id)`, `membership`, `outcome` | 成员关系与效果评价分开；不可重复计算 |
| `pattern_versions` | `id`, `pattern_id`, `version`, `snapshot_json`, `change_reason`, `created_at` | 改变定义/条件时记录历史 |
| `discovery_runs` | `id`, `mode`, `completed_at`, `payload` | 已实现；最终快照与模式批次同事务保存，按 live/fixture 分开读取 |
| `feedback` | `id`, `target_type`, `target_id`, `operation`, `payload_json`, `reason`, `created_at` | 所有人工操作可重放，不被批处理清除 |
| `jobs` | `id`, `kind`, `status`, `input_ref`, `error`, `started_at`, `finished_at` | 失败可重试；进度可见 |
| `embeddings` | `object_type`, `object_id`, `model_id`, `content_hash`, `vector_blob` | 缓存按模型版本/内容匹配；可重建 |

`source_profiles`（机构/媒体持久评级）、`metric_observations`（多指标快照与时间序列）、`baseline_run_stats` 等可以在首轮闭环之后新增；V1 可以先用 `qualifiers_json` 保存单条 Metric Claim 的数值、单位、期间与口径，不需要为未来统计建立大量空表。

目标索引：documents(content_hash/source_url)、claims(document_id/subject_entity_id/canonical_group_id)、cases(primary_entity_id)、pattern_cases(case_id)、feedback(target_type,target_id)、embeddings(object_type,object_id,model_id)。当前列表关键词查询在 SQLite 中使用 Unicode casefold 子串匹配，硬条件先于计数和分页；Claim/Case 的 related 查询由服务层对筛选后的候选排序，规则见本文分模块索引契约。MCP 旧搜索仍在 Python 中匹配字符串；FTS5 尚未接入。检索向量缓存仅在进程内，`embeddings` 表尚未用于生产发现缓存。

## 2. Pydantic 公开契约

下列示例字段名在 API、UI、MCP 间保持一致。推荐在 `src/baseline/domain/models.py` 定义 `DocumentDTO`, `EntityDTO`, `ClaimDTO`, `CaseDTO`, `PatternDTO`, `FeedbackDTO`；在 `domain/ports.py` 定义 Provider/Repository Protocol。对 optional 默认 `None`，禁止用空字符串冒充不存在。

### 2.1 `ClaimDTO` / LLM 抽取结果

```json
{
  "id": "cl_001",
  "document_id": "doc_001",
  "subject": {"entity_id": "ent_company_a", "text": "公司A", "kind": "company"},
  "predicate": "采用",
  "object": {"entity_id": null, "text": "程序化SEO", "kind": "text"},
  "claim_kind": "event",
  "modality": "reported",
  "event_time": "2026-06",
  "qualifiers": {"audience": "有长尾需求的用户", "conditions": null},
  "causal_relation": "none",
  "evidence": {"quote": "公司A在2026年6月开始采用程序化SEO", "start": 48, "end": 73},
  "review_state": "auto"
}
```

输出语义：`ExtractionResult = {document_id, extractor_id, prompt_version, origin_hint, claims, case_drafts, errors}`；实际抽取阶段 `id` 和解析好的 `entity_id` 可以暂时为 null，由存储与实体消歧层赋值。`event_time` 可以用年月等精度标记，不得虚构某日。原文片段不匹配时设置 `review_state=needs_review`。

指标 Claim 示例（一个指标单独一条）：

```json
{
  "subject": {"entity_id": "ent_company_a", "text": "公司A", "kind": "company"},
  "predicate": "报告月经常性收入",
  "object": {"entity_id": null, "text": "8000美元", "kind": "text"},
  "claim_kind": "metric",
  "modality": "reported",
  "event_time": "2026-09",
  "qualifiers": {
    "metric": "MRR",
    "value": 8000,
    "currency": "USD",
    "unit": "USD/month",
    "period_start": "2026-09-01",
    "period_end": "2026-09-30",
    "definition": "monthly recurring subscription revenue"
  },
  "causal_relation": "none",
  "evidence": {"quote": "9月MRR达到8000美元", "start": null, "end": null}
}
```

### 2.2 `CaseDTO`

```json
{
  "id": "case_001",
  "primary_entity_id": "ent_company_a",
  "actor_person_ids": [],
  "product_ids": ["ent_product_a"],
  "time_start": "2026-01",
  "time_end": "2026-09",
  "problem": "需要以较低成本获取目标用户",
  "action": "针对长尾需求批量生成有价值的工具页面",
  "target": "有具体搜索意图的用户",
  "mechanism_text": "覆盖具体搜索意图并将访问者引导至产品",
  "context": "早期B2B软件",
  "action_claim_ids": ["cl_001"],
  "outcome_claim_ids": ["cl_002"],
  "counter_claim_ids": [],
  "source_origin_ids": ["origin_company_a_interview"],
  "outcome_summary": "报道称自然流量增加；尚无付费转化记录",
  "pattern_text": "早期软件；以可复用模板发布针对长尾需求的页面；靠自然搜索吸引用户",
  "review_state": "auto"
}
```

`mechanism_text` 与 `outcome_summary` 不应被拼成“动作必然导致结果”；`pattern_text` 排除主体名称、报道媒介、具体指标数值，仅保留机制特征。

### 2.3 `PatternDTO`

```json
{
  "id": "pat_001",
  "name": "程序化工具页获客",
  "summary": "以规模化但有实用价值的页面覆盖具体搜索意图",
  "mechanism": "结构化内容覆盖长尾需求，使潜在客户从搜索进入产品",
  "conditions": ["存在大量可独立满足的搜索需求", "有可维护的结构化素材"],
  "generated_tags": ["长尾搜索", "自然获客", "工具页面"],
  "status": "candidate",
  "evidence_level": "pattern_only",
  "case_links": [
    {"case_id": "case_001", "membership": "member", "outcome": "unknown"},
    {"case_id": "case_002", "membership": "member", "outcome": "supports_effect"},
    {"case_id": "case_003", "membership": "member", "outcome": "against_effect"}
  ],
  "stats": {
    "distinct_primary_entities": 3,
    "distinct_origin_groups": 2,
    "cases_with_observed_outcomes": 1,
    "cases_without_outcomes": 2
  },
  "version": 1
}
```

`membership` 表示案例是否属于模式，`outcome` 单独表示结果与效果主张的关系；两者不能混用，也不代表因果已经证实。

### 2.4 `FeedbackDTO`

```json
{
  "id": "fb_001",
  "target_type": "pattern",
  "target_id": "pat_001",
  "operation": "exclude_case",
  "payload": {"case_id": "case_003", "reason_code": "different_mechanism"},
  "reason": "该案例只是内容营销，并非程序化工具页",
  "created_at": "2026-11-12T15:00:00+08:00"
}
```

最少支持操作：`correct_claim`、`link_entity`、`merge_cases`、`split_case`、`exclude_case`、`must_link`、`cannot_link`、`rename_pattern`、`retag_pattern`、`merge_patterns`、`split_pattern`、`mark_counterexample`。普通用户不直接编辑数据库主键。

## 3. 服务端模块协定（给各 Agent 的公共接口）

下列均是**目标函数签名**，实现时可以调整同步/异步，但主 Agent 必须在开发前统一定稿；模块间不直接查询对方私有表。

```python
from typing import Protocol, Sequence

class Extractor(Protocol):
    def extract(self, document_id: str, text: str) -> ExtractionResult: ...

class Embedder(Protocol):
    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...

class DocumentService(Protocol):
    def import_text(self, title: str, text: str, source_url: str | None = None) -> str: ...
    def import_url(self, url: str) -> str: ...

class ClaimService(Protocol):
    def extract_document(self, document_id: str, *, mode: str = "live") -> list[str]: ...
    def list_claims(self, *, document_id: str | None = None, entity_id: str | None = None) -> list[ClaimDTO]: ...

class CaseService(Protocol):
    def build_for_document(self, document_id: str) -> list[str]: ...
    def get_case(self, case_id: str) -> CaseDTO: ...

class DiscoveryService(Protocol):
    def discover(self, *, scope_case_ids: list[str] | None = None) -> list[str]: ...
    def update_patterns(self, *, affected_case_ids: list[str]) -> list[str]: ...

class ReviewService(Protocol):
    def apply(self, feedback: FeedbackDTO) -> None: ...
    def list_pending(self) -> list[dict]: ...

class QueryService(Protocol):
    def search_cases(self, query: str, limit: int = 10, entity_id: str | None = None, offset: int = 0) -> list[CaseDTO]: ...
    def search_baselines(self, query: str, limit: int = 10, status: str | None = None, offset: int = 0) -> list[PatternDTO]: ...
    def get_baseline(self, pattern_id: str) -> PatternDTO: ...
    def get_evidence(self, claim_id: str) -> dict: ...
```

**绝不以 Python 模块名作为外部 MCP 返回格式。** 服务函数返回 Pydantic DTO，MCP 与 UI 做薄适配。Repository 提供事务性数据读写，实现由 `store/` 独占。

## 4. CLI 命令契约

当前可运行命令：

```bash
uv run baseline init
uv run baseline process --pending --mode live
uv run baseline discover --mode live
uv run baseline serve-api
uv run baseline serve-mcp
```

`process`、`discover` 也接受 `--mode fixture`，只识别内置资料，用于隔离测试；真实库始终使用 `--mode live`。真实导入通过 Web、HTTP API 或 MCP。`import`、`review-queue`、`inspect` 命令以及 `serve-mcp --transport` 选项尚未实现。命令级错误应返回非零退出码，不输出假的成功消息。

## 5. MCP 工具契约

MCP Server 不复制业务逻辑，调用 CommandService 和 QueryService。使用官方 Python SDK；本地默认 `stdio`，日志写 stderr，不向 stdout 打印调试内容。

| tool | 输入 | 返回 |
|---|---|---|
| `search_baselines` | `query: str`, `limit: int=10`, `offset: int=0`, `status: str|null` | 模式列表及 `has_more` |
| `get_baseline` | `pattern_id: str` | 完整 PatternDTO、成员 Case 摘要、来源 Claim ID |
| `search_cases` | `query: str`, `entity_id: str|null`, `limit: int=10`, `offset: int=0` | Case 列表及 `has_more` |
| `get_evidence` | `claim_id: str` | 原文引句、Document ID、URL、发表时间、来源属性、上下文段落 |
| `list_documents` | `query`、`limit`、`offset` | 文档摘要、总数和定位页面的相对路径 |
| `get_document` | `document_id: str` | 文档、Claim 和处理报告 |
| `get_case` | `case_id: str` | Case 及按角色关联的 Claim ID |
| `get_evidence_batch` | `claim_ids: list[str]` | 各 Claim 的证据，未找到的 ID 分别列入 errors |
| `import_and_process_document` | `mode`、`text`、`url` 或 `pdf_base64`，可选 `title`、`source_url`。live 可开启 `resolve_sources` | 单篇返回文档和处理报告，溯源批次返回各来源、核对结果和处理报告。两种形式均报告错误，模式发现另行调用 |
| `discover_patterns` | `mode: fixture\|live` | 对全库 Case 发现模式，返回 Pattern ID |

回答上层 Agent 时必须可追溯，不允许 MCP 返回「这是行业共识」而不附入选案例数与来源。

## 6. 人工反馈的确定性语义

- `must_link(case_a,case_b)`：两案例应属于同一个行为模式候选，直到人工撤销。
- `cannot_link(case_a,case_b)`：两案例不得在同一 Pattern 的有效支持集合内共同出现。
- `exclude_case(pattern,case)`：将该 Case 从当前模式中移除，不妨碍它属于别的模式。
- `mark_counterexample`：案例确实采用方法，但其结果与「方法有效」主张不一致；仍可能支持模式存在。
- `rename/retag`：人工设值被标记为 override，新的 LLM 批处理不得无声覆盖。
- 目标：冲突进入审核队列，最新明确人工操作优先并记录撤销旧规则的原因。当前同一对 Case 的约束按反馈顺序更新；传递闭包中仍存在冲突时会报错，尚无审核队列及撤销原因记录。
- 目标：Pattern 拆分/合并保留旧版本和沿革，避免历史 ID 指向错误内容。当前一对一替代时记录 `superseded_by`，拆分等无法唯一指向的情况标记 `disputed`。

## 7. 接口变更规则

Contract Freeze 后：
1. 可**新增** optional 字段，默认 null/空数组且可向后兼容。
2. 改名字、改枚举、改返回结构、改主键逻辑必须由主 Agent 先调整 `CONTRACTS.md` 和 `domain/models.py`，再通知受影响模块。
3. 不能通过各模块各自造 JSON 字段来解决冲突。
4. 不要为了“未来可扩展”先做协议版本协商、RPC 框架或多包工作区；本地 Python 调用就够。

## 8. 2026 修订：抽取、身份、反馈与 HTTP 契约

本节整合 `REVISIONS.md` v1.2，覆盖前文中冲突的示例字段；持久化与 DTO 以本节为准。

- `ExtractionResult = {document_id, extractor_id, prompt_version, origin_hint, claims, case_drafts, errors}`，`errors` 为分段编号和可读错误的列表，默认空；部分分段失败时保留已保存的 Claim/草稿，文档标失败且可重试。`CaseDraft` 有 `subject_text`、时间、`problem`、`action`、`target`、`mechanism_text`、`context`、`outcome_summary`、`pattern_text` 和 `claim_refs`，引用角色为 `action/context/outcome/counter`。每个草稿必须有有效行动引用。分段合并时重映射索引。
- `Extractor.extract(document_id, text) -> ExtractionResult`。证据偏移相对 `normalized_text`，由程序按原文分段计算；无唯一匹配标记 `needs_review`。`causal_relation` 使用 `none/asserted/supported_by_comparison`；Claim 和 Case 的 `review_state` 为 `auto/needs_review`。
- 持久化新增 `case_drafts`，保存文档 ID、草稿及关联 Case；Case 表包含问题、结果摘要、模式文本、人物和产品。`case_claims.role` 是 Claim 分组的权威来源；DTO 提供 action/context/outcome/counter Claim ID。
- Repository 提供 `save_claim`、实体别名读写、`bind_case_draft`；Document 保存抽取来源提示 `origin_hint`。同名别名允许歧义，不设置全局唯一约束。
- 写抽取结果前先一对一匹配既有 Claim ID：同文档、可靠引句、主体及谓词/对象/时间口径一致才可沿用；歧义送审核。随后在一个事务中写 Claim 与草稿，并把索引转为稳定 Claim ID。不可删除历史引用的证据。
- Case 自动合并以规范化主体、相容时间窗口、`pattern_text` 相似性为候选；草稿幂等键包含来源和草稿身份。Pattern 继承旧 ID 时做一对一匹配，拆分/合并保留沿革并防止反馈错绑。
- `pattern_cases` 的 `membership=member/excluded` 与 `outcome=supports_effect/against_effect/unknown` 分开；有效行为反例仍计入模式存在。一个 Case 同时最多属于一个活动模式。`mark_counterexample` 不改变成员身份。
- `must_link` 和 `cannot_link` 对最终结果生效；按 must-link 连通分量处理 cannot-link。真正冲突会报错并要求审核；当前没有单独审核队列。Claim/实体、Case、Pattern 各阶段消费前应用对应反馈，统计和晋级在最终反馈后执行。
- `QueryService` 支持 `get_baseline` 及 Pattern 状态、Case 主体筛选；MCP 支持输入处理、发现和读取。HTTP API 以 Pydantic DTO 导出 OpenAPI，前端不直接访问存储。错误通过非成功状态码返回可读信息。
- HTTP 路由和字段以运行服务生成的 `/docs`、`/openapi.json` 为准。正文和 URL 可通过 HTTP 导入；文件上传及 CSV HTTP 接口尚未实现。
- 列表读取使用 `GET /api/library/{kind}`（`kind=documents|claims|cases|patterns`）与 `GET /api/origin-groups`，返回统一分页外壳 `BrowsePage<T> = {items, total, limit, offset, has_more, search_warning}`，search_warning 可空；摘要 DTO 为 `DocumentSummaryDTO`、`ClaimSummaryDTO`、`CaseSummaryDTO`、`PatternSummaryDTO` 和 `OriginGroupDTO`，不返回原文全文或 witness 全量。关键词查询的筛选、计数及分页在 SQLite 内完成；related 查询先硬筛选再由服务层排序、计数和分页。旧 `/api/documents`、`/api/claims`、`/api/cases`、`/api/patterns` 返回结构与 MCP 保持可用。
- 文档关联 Case 的列表及计数以当前有效的行动 Claim 关系为准；按 Case 查关联 Pattern 仅返回 `membership=member`。列表检索匹配展示字段的实际文本并使用 Unicode casefold，不匹配 JSON 转义表示。
- 反馈 P0 包括原 §2.4 的操作、`set_origin_group`、`include_case`。`rename`、`retag`、`mark_case_counterexample`、`mark_case_irrelevant`、`mark_case_support` 分别映射到 `rename_pattern`、`retag_pattern`、`mark_counterexample`、`exclude_case`、`include_case`。


## 9. 已实现的案例结构反馈边界

- `CaseDTO.status` 为 `active` 或 `superseded`，合并后的旧 Case 保留并指向 `superseded_by`；默认 Case 列表仅返回 active，按 ID 可读取历史。
- `POST /api/feedback` 的 `merge_cases` 使用目标 Case 的 ID 和 `payload.case_id`（被合并 Case）；`split_case` 使用目标 Case 的 ID 和 `payload.draft_ids`（迁出的草稿）。可通过 `GET /api/cases/{id}/drafts` 获取草稿 ID。SQLite 在一笔事务中保存反馈、关联与草稿绑定。
- 当前只支持同主体、证据可由已绑定草稿完整解释的 Case；已有 Pattern 关联、已有 Case 反馈、共享证据、重复结构调整等情形明确拒绝，尚未实现复杂关联迁移和界面。保护中的草稿重抽无法唯一匹配或结构发生变化时回滚并报告，不静默覆盖人工决定。
- 正文、URL 和 PDF 可通过 HTTP 导入；CSV 的导入函数仍由 Python 提供。
