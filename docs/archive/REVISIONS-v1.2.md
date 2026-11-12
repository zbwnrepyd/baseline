# Baseline — 修订 v1.2

> 已合入项目规格；前后端分离及证据规则以现行 `BASELINE_SPEC.md` 与 `CONTRACTS.md` 为准。

> 修订 `BASELINE_SPEC.md`、`CONTRACTS.md`、`PARALLEL_PLAN.md`，完整替代 v1.1。
> 这是临时文件：主 Agent 在 Wave 0 第一步把每一条合入对应文档，然后移到 `docs/archive/`。
> 文中数值都是可配置的起步值。

## 1. 范围

- 任何文档都抽 Claim，都可查看、可检索。
- Case 去掉「商业/经营」限定：一个主体在一段时间内，针对某对象，采取一项行动，及其可观察结果。
- 没有「主体 + 行动」的内容（纯观点、预测、背景）只产生 Claim，不产生 Case，不参与模式发现。
- `entities.kind` 改为开放字符串，常用值 `person / company / product / org`。
- SPEC 中「商业模式」「经营行动」按「行为模式」「行动」理解。

## 2. 抽取契约：Claim 与 CaseDraft 一起输出

- **调用粒度**：长文按标题或段落分段，每段一次 LLM 调用；短文整篇一次。校验失败重试一次，仍失败则该段记入错误报告，其余段照常。
- `Extractor.extract(document_id, text) -> ExtractionResult`
- `ExtractionResult = {document_id, extractor_id, prompt_version, origin_hint, claims: ClaimDTO[], case_drafts: CaseDraft[]}`。各段结果由抽取模块拼成一个。
- `CaseDraft = {subject_text, time_start, time_end, problem, action, target, mechanism_text, context, outcome_summary, pattern_text, claim_refs: [{claim_index, role}]}`
  - `role` 取 `action / context / outcome / counter`。
  - `claim_index` 是拼接后 `claims` 的下标。
  - 每个草稿至少有一条 `role=action` 的 Claim，否则丢弃并记入错误报告。
  - `pattern_text` 去掉主体名、媒体名、具体数值，只留目标、动作、对象、机制、条件。
- `origin_hint`：文中声明的原始出处（「转载自…」「据…采访」），没有则为 null。
- **证据**：LLM 只返回 `quote`。`char_start/end` 由代码在 `normalized_text` 中匹配得出，匹配不到则为 null 并标 `needs_review`。
- **落库**：`ClaimService.extract_document` 在一个事务里写入 `claims` 和新表 `case_drafts(id, document_id, draft_json, case_id?)`，此时 `claim_index` 换成真实 `claim_id`。
- **跨模块传递**：Repository 提供 `save_extraction(result)` 和 `list_case_drafts(document_id)`。Case 模块只通过后者读草稿。

## 3. Case 合并（不调用 LLM）

`CaseService.build_for_document(document_id)` 签名不变，语义是「把该文档的草稿并入全局 Case 库」：

1. 把草稿的 `subject_text` 解析为 `primary_entity_id`。
2. 候选是同一 `primary_entity_id` 且时间窗口重叠的已有 Case，任一方时间未知视为重叠。
3. 候选中 `pattern_text` 余弦相似度最高且 ≥ `CASE_MERGE_SIM`（默认 0.75）的并入，只追加 Claim 关联。否则新建 Case。
4. `case_fingerprint = hash(primary_entity_id + 归一化 action)`，只用于同一草稿重跑时的精确幂等。

## 4. 稳定性与人工反馈

派生数据由文档和反馈日志算出。自动流程可以重算任何派生字段，每次运行的最后一步重放反馈日志。

- **以日志为准的**：Pattern 的名称、标签、条件；Case 与 Pattern 的归属关系；Case 的合并与拆分；Claim 的更正；实体链接；origin 归组。
- **照常重算的**：计数、`status`、`evidence_level`、摘要，以及没有被人工指定过的成员。
- `split_case` 的 payload 记录每个结果 Case 的 `claim_ids`，`merge_cases` 记录被并入的 Case ID，重放时按此还原。

ID 一经分配不重新生成。重抽文档时的沿用规则：

| 对象 | 沿用旧 ID 的条件 |
|---|---|
| Claim | 同一文档内，证据区间重叠过半且归一化主体相同 |
| Case | 新草稿按 §3 匹配到的已有 Case |
| Pattern | 与旧 Pattern 成员的 Jaccard 最高且 ≥ 0.5 |

匹配不上的旧对象：被反馈引用的保留并标 `needs_review` 进审核队列，其余删除（Pattern 改为 `archived`）。

## 5. 来源独立性

- 不建 origin 表。`documents.origin_group_id` 是普通字符串；Case 的 `source_origin_ids` 由成员 Claim 所属 Document 推导，不落库。
- 每篇新文档默认自成一组。满足任一条则并入已有组：
  1. 正文近似重复：字符 5-gram Jaccard ≥ 0.5；
  2. `origin_hint` 归一化后相同；
  3. 人工 `set_origin_group`。
- 本节替换 SPEC §4.3、§4.6 中「未知独立性时保守计作一个来源」的说法。

## 6. 模式发现

- **顺序**：聚类 → LLM 复核（可剔除成员或把一组拆成多组）→ 重放反馈 → 统计 → 晋级判定。人工约束是最终结果，LLM 不能推翻。
- **成员关系与效果分开**：`pattern_cases(pattern_id, case_id, membership, outcome)`。
  - `membership` 取 `member / excluded`。
  - `outcome` 取 `supports_effect / against_effect / unknown`。
  - `mark_counterexample` 只改 `outcome`，不改 `membership`。
  - 独立主体数和 origin 数统计所有 `member`，与 `outcome` 无关。
- **硬划分**：一个 Case 同一时刻最多有一条 `member` 记录。`exclude_case` 后回到未归类池，不再被分回该 Pattern，但可以进入别的 Pattern。
- **约束重放**：`must_link` 合并所在的簇；`cannot_link` 移除离簇中心更远的一个。
- **阈值**：只负责召回候选，取偏松值（余弦距离默认 0.45），把关靠 LLM 复核。
- **`evidence_level`**：成员都没有结果 Claim 为 `pattern_only`；至少一个成员有结果 Claim 为 `observational_outcomes`；有 `causal_relation=supported_by_comparison` 的 Claim 才是 `comparative_evidence`。
- Discovery 直接读取 Case 的 `pattern_text`。默认 Embedding 为 `paraphrase-multilingual-MiniLM-L12-v2`，可配置。

## 7. 契约对齐

| 项 | 定稿 |
|---|---|
| 因果字段 | 统一为 `causal_relation`（`none / asserted / supported_by_comparison`），`claims` 表加此列；`causality_claim` 作废 |
| 证据偏移 | 相对 `normalized_text`，由代码计算 |
| `review_state` | Claim 与 Case 统一取 `auto / needs_review` |
| Case 的 Claim 分组 | 以 `case_claims.role` 为准；DTO 暴露 `action / context / outcome / counter_claim_ids`；SPEC 的 `metric / supporting / contra_claim_ids` 作废 |
| `cases` 表 | 加 `problem`、`outcome_summary`、`pattern_text`、`actor_person_ids_json`、`product_ids_json` |
| `patterns` 表 | 加 `superseded_by?`；`review_lock` 不再使用 |
| `pattern_cases` 与 `PatternDTO.case_links` | 用 `membership` + `outcome`，`stance` 作废 |
| 旧 `stance` 映射 | `support`→`member`；`counter`→`member` + `against_effect`；`unknown`→`member` + `unknown`；`irrelevant`→`excluded` |
| `QueryService` | 加 `get_baseline(pattern_id) -> PatternDTO`；`search_baselines(query, limit=10, status=None)`；`search_cases(query, limit=10, entity_id=None)` |
| 反馈操作（P0） | CONTRACTS §2.4 的 12 个，加 `set_origin_group`、`include_case` |
| 反馈操作（P1，先占名） | `accept_pattern`、`set_condition`、`mark_duplicate`、`flag_conflict` |
| SPEC 旧名映射 | `rename`→`rename_pattern`；`retag`→`retag_pattern`；`mark_case_counterexample`→`mark_counterexample`；`mark_case_irrelevant`→`exclude_case`；`mark_case_support`→`include_case` |

## 8. 并行与集成（对 PARALLEL_PLAN）

- **Wave 0 增加**：主 Agent 写最小 live 抽取并跑 Step 0，之后才打 `contract-v1`。打 tag 后 `extract/` 移交 Agent A 扩展，A 不重写已通过 Step 0 的提示词，除非测试要求。
- **Agent A**：分段、重试、fixture 模式、CSV、`origin_hint`。
- **Agent B**：不调用 LLM；负责实体解析、origin 归组、§3 的 Case 合并、§4 的 Claim 与 Case ID 沿用。只依赖 `Embedder` Protocol，测试用确定性假实现。
- **Agent C**：§6 全部，加 Pattern ID 沿用和反馈重放。
- **Agent D**：不变。
- **`services/`**：主 Agent 所有，集成时编写。
- **Fixture 所有权**：`tests/fixtures/shared/` 归主 Agent，子 Agent 只读；`tests/fixtures/<模块名>/` 归拥有该模块的 Agent。
- **Fixture 内容**：第 4 组的三篇转载里，一篇要改过标题和段落顺序。
- **契约变更**：主 Agent 改 `main` 并打 `contract-v2`，受影响的子 Agent rebase 到 `main`。
- **越权检查**：`git diff --name-only main...agent/x`，以当前 `main` 的合并基为准。
- **合入门禁**：先 `git merge --no-ff --no-commit`，测试和 ruff 通过后再提交，不通过就 `git merge --abort`。
- **调度**：四个角色互不依赖，按实际并发额度启动。额度不足时先 A、B、C，D 在任一完成后启动。

新增集成测试：

| Test | 输入与操作 | 预期 |
|---|---|---|
| `test_claim_only_document` | 纯观点文 | 有 Claim，无 Case |
| `test_edited_repost_same_origin` | 改过标题和段落的转载 | 与原文同一 origin 组 |
| `test_reextract_keeps_feedback` | 排除 Case 后换 `prompt_version` 重抽 | Case ID 不变，排除仍生效 |
| `test_must_link_survives_llm_review` | LLM 复核剔除了 `must_link` 的成员 | 最终结果里两者仍在同一 Pattern |
| `test_counterexample_keeps_count` | 对一个成员 `mark_counterexample` | 独立主体数不变 |
| `test_rerun_idempotent` | 连续两次 process + discover | ID 与计数不变 |
| `test_boundaries` | 扫描各模块的 import | 业务模块之间不互相 import |

## 9. Step 0

- 时机：Wave 0 内，最小 live 抽取完成后、打 `contract-v1` 前。
- 做法：对 `data/samples/` 下约 10 篇真实文章跑抽取，输出 `data/step0_report.md`：每篇的 Claim、CaseDraft、`pattern_text`、引句匹配率。
- 用户确认 Case 可比较后再打 tag。
- 没有 key 或样本时跳过，最终汇报第一行写「真实抽取未验证」。
- SPEC §10 增加第 10 项验收：该报告存在，或明确标注已跳过。
