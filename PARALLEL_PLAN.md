# Baseline — 初始并行开发计划（历史参考）

> Wave 0 与初次集成已执行，以下不是当前待办，也不代表所有验收目标已实现。当前状态见 `README.md` 与 `ARCHITECTURE.md`；后续任务按当前契约和实际需求拆分。
> 原始六页面、只读 MCP 和演示流程仅作历史背景；当前以四类平级对象、可输入处理的 MCP、Web 固定 Live 为准。Fixture 只在隔离回归中使用。
>
> 目标：减少相互等待和重写冲突，而不是最大化并行 Agent 数量。典型 1 个主 Agent + 4 个实现 Agent。工作量较小时可合并角色。严格先冻结契约，再并行；不要让四个 Agent 各自设计数据库。

## 0. 优先级与依赖

```text
                 [主 Agent: 项目骨架 + DTO + SQLite migration]
                                  |
       +--------------------------+----------------------------+
       |                          |                            |
 [Agent A: 导入抽取]       [Agent B: 事实归一 + Case]   [Agent C: 模式发现]
       |                          |                            |
       +--------------------------+----------------------------+
                                  |
                        [主 Agent: 服务集成]
                                  |
               [Agent D: 独立 Web UI + MCP 薄适配]
                                  |
                      [主 Agent: 端到端验收]
```

Agent D 可在 B/C 开发时使用冻结 DTO + fixture + QueryService mock 先做 UI/只读 MCP；真实服务合并后更换依赖即可。这样全部 Agent 都可以有并行工作，而又避免同一数据库文件被多人修改。

## 1. Wave 0 — 主 Agent（优先完成，不并行写共享契约）

**独占文件**：`pyproject.toml`、`src/baseline/domain/**`、`src/baseline/store/**`、基础 CLI、数据库 migration、`.env.example`。 

**产出**：
- uv 项目、src 包、CLI 入口、SQLite 初始化、迁移和 Repository。
- `DocumentDTO / ClaimDTO / CaseDTO / PatternDTO / FeedbackDTO`，Provider/Service Protocol。
- Fixture 预置模式、错误/任务状态、可直接运行的 smoke test。
- 对子 Agent 发布冻结契约：函数签名、字段名、表结构、fixtures 的 ID 约定。

**验收**：`uv sync`、`baseline init`、`pytest tests/unit/test_store.py` 可运行；数据库反复初始化不破坏数据。并向子 Agent 提供说明：只能读 `domain/store`，不能改它们。

## 2. Wave 1 — 并行实现

### Agent A：Input / Extraction

**独占路径**：`src/baseline/ingest/**`、`src/baseline/extract/**`、`tests/unit/test_ingest*`、`tests/unit/test_extract*`。

任务：
1. 导入纯文本 / Markdown / URL（Trafilatura）/ CSV 小规模指标列映射；做 hash 去重。
2. 可配置 LLM Provider，输出 Pydantic 校验的 `ClaimDTO`；保留原文引用、时间、来源模态。
3. `fixture` 模式可不联网；live 模式无模型明确报错，可在 UI 看见。
4. 长文章分段时保留来源段落位置；重复导入幂等。

交付：真实导入函数、真实抽取函数（不是永久 mock）、错误状态、单元测试、1 个 CSV fixture。

### Agent B：Resolve / Cases

**独占路径**：`src/baseline/resolve/**`、`src/baseline/cases/**`、`tests/unit/test_resolve*`、`tests/unit/test_cases*`。

任务：
1. 实体标准化（人物、公司、产品、时间）、别名归一；歧义送审核而不强并。
2. Claim 去重按主体/谓词/对象/时间/口径，跟踪来源 origin group；识别同口径真正冲突。
3. 将多个 Claim 组合成 `CaseDTO`，行动/机制/结果分开、能关联多来源证据。
4. 支持 Case merge/split 所需核心 service；重跑幂等。

交付：Cases 构建逻辑、重复和冲突测试，案例结构准确而非“全文概括”。

### Agent C：Discovery / Feedback / Promotion

**独占路径**：`src/baseline/discovery/**`、`src/baseline/review/**`、`tests/unit/test_discovery*`、`tests/unit/test_review*`。

任务：
1. 向量提供者（可替换，多语模型，缓存）；sklearn 层次聚类（cosine + average + 距离阈值）。
2. 只用 Case 的行为/条件/机制构建 `pattern_text`；不要把文章/公司名作为主要聚类特征。
3. LLM 对候选组做机制一致性复核、归纳模式名称、条件和标签；没有模型时 fixture 演示。
4. 晋级规则：至少3个不同主体、2组独立 origin、每个支持案例有行为证据；可配置。模式存在与效果证据分开。
5. 人工反馈（must/cannot link、合并拆分、排除、重命名、反例）保留并在重跑时重放；稳定 Pattern ID 和版本。

交付：测试中能发现候选模式、晋级、人工约束持续生效。不要引入图数据库/高级规则引擎。

### Agent D：UI / MCP

**独占路径**：`web/**`、`src/baseline/mcp_server.py`、`tests/unit/test_mcp*`、`tests/unit/test_ui*`。

任务：
1. 独立 React + TypeScript Web 客户端，六个基础页面：导入、事实、Case、Baseline、审核、搜索；通过 HTTP API 访问后端。
2. 三元组表可看证据与来源；Baseline 可看计数、模式名称、关联 Cases、反例；审核按钮执行 Feedback Service。
3. 只读 MCP tools：`search_baselines`、`get_baseline`、`search_cases`、`get_evidence`。
4. Web 只调用 HTTP API，MCP 只通过冻结 Service 接口；前期可用测试替身，不能直接改数据库表。

交付：本地可打开界面，MCP 使用 stdio 可列出工具并读取 fixture。不要做登录、OAuth、远程部署；留清晰扩展点即可。

## 3. Wave 2 — 主 Agent 集成（必须真实运行）

集成顺序：
1. 合并 A 的导入/抽取 → 存储，确保 Claim 证据回溯。
2. 合并 B 的实体/Case → 数据库，确保转载不重复计数。
3. 合并 C 的聚类/晋级/反馈 → Case 数据，校验 Case 数、origin 数与人工约束。
4. 将真实 Service 注入 D 的 UI/MCP，移除仅用于测试的 fake wiring。
5. CLI `baseline process --pending` 真实串起 `import -> extract -> resolve -> cases`；`baseline discover` 生成候选及 active。
6. 完整演示中执行人工修正一次，再重跑一次，验证稳定 ID 和反馈可持续。

**禁止集成阶段以“先放一个 stub 跑通”替代核心功能。** 可以以 fixture 模式跑真实业务流程，但演示时明确标明没有调用真实抽取模型。

## 4. 必须准备的 Fixtures（测试数据，不是产品行业分类）

以下是尚未全部完成的验收目标：至少12份虚构短文 + 1份 CSV。当前内置演示为4份虚构资料。目标测试场景：

1. 公司甲通过免费计算器引流；有注册量但没有付费数据。
2. 公司乙通过免费工具获取用户，后有付费转化。
3. 公司丙免费模板获客，后有付费用户数据。
4. 三篇不同媒体转载公司乙**同一篇创始人采访**，应计一次 origin。
5. 公司乙另一独立来源给出相同结果；可形成第二 origin。
6. 公司丁免费试用 14 天，只有试用转化；它可能与“免费工具营销”不同，供 cannot-link 测试。
7. 公司戊提高月费，下一季度收入上涨；测试不能自动宣称因果。
8. 公司己报告同一期间 ARR 为两个不同值；测试冲突队列。
9. 同一公司中英文别名；测试实体归一。
10. 同一公司两个时间点的不同 MRR；不得误判冲突。
11. 某公司采用方法，但付费转化未增长；测试 `counterexample` 不否定「模式存在」。
12. 一条纯粹预测性观点；测试 modality，不应作为经营事实使用。

要求 fixture 中至少存在一组可达 `3 distinct entities + 2 independent origins` 的模式，以及一组永远不应晋级的重复吹嘘。测试必须报告计数而不是只看页面截图。

## 5. 关键集成测试（不要只测 Mock）

| Test | 输入与操作 | 预期 |
|---|---|---|
| `test_e2e_traceability` | 一篇材料 → Claim → Case → Baseline | Baseline 反查原文准确 |
| `test_repost_not_independent` | 三篇转载同一采访 | origin count 为 1 |
| `test_same_company_not_three_cases` | 同公司三篇内容相似 | 不晋级 3 公司门槛 |
| `test_metric_time_scope` | 同公司不同月份 MRR | 不误报冲突 |
| `test_genuine_conflict` | 同公司同口径同期间两个指标 | 进入待审/冲突 |
| `test_pattern_eligibility` | 三独立实体、两 origin、有事实 | candidate 晋级 active |
| `test_no_promotion_single_source` | 单人自述加大量转载 | 保持 candidate |
| `test_review_replay` | 排除 Case，重新发现 | 排除仍生效 |
| `test_causality_boundary` | 「先涨价，后增长」 | 不自动标记 causal confirmed |
| `test_mcp_evidence` | MCP `get_evidence` | 返回引用与 Document 来源 |

测试可用 mock LLM 和确定性 embedding fixture 来保证可重复；真实模型链路另做一条最短 smoke test。

## 6. 是否允许变更技术方案？

允许，但要满足：
- 不破坏用户确定的概念（Case 层、动态模式、自动晋级、人工微监督）。
- 替代方案实现更少、依赖更轻、测试更明确。主 Agent 记录一句技术决策理由。
- 不为了炫技引入第二套持久化系统或复杂图谱框架。
- 出现新的现实障碍，优先局部简化，而不是无限增加中间层和包装类。

## 7. 主 Agent 最终汇报模板

```
目标闭环：完成/部分完成
可运行命令：...
导入测试：... 篇文档，... 条 Claim，... 个 Case，... 个候选 Pattern，... 个 active Baseline
核心验收：通过 .../10 项
人工微监督重跑：通过/未通过
MCP：已列出工具 ...；查询返回来源 ...
真实抽取模型：已配置/未配置（fixture 演示）
仍然影响使用的阻碍：...
下一步仅建议 1-3 项：...
```

不要在主链路没有跑通前宣布完成，不要给用户一堆防御性风险清单；聚焦真实可用性。

## 8. 2026 修订：冻结与集成

- Wave 0 由主 Agent 完成 DTO、Repository、CLI、HTTP 接口契约、共享 fixture 和最小 live Provider；真实样本及配置齐全时执行 Step 0 并等待确认，否则标明跳过。先提交完整 Wave 0，再打 `contract-v1`。
- A 扩展导入、分段、抽取重试和 fixture；B 负责实体、来源、稳定 Claim/Case ID 和 Case；C 负责发现、反馈与 Pattern；D 负责独立 Web 与 MCP。主 Agent 独占 `domain/`、`store/`、`services/`、`api/`、CLI 和集成。
- 共享 fixture 归主 Agent；各模块 fixture 归相应 Agent。按实际并发额度调度，独立 worktree 必须基于已提交的契约；契约变更由主 Agent 更新后通知受影响分支。
- 合并前用 `git diff --name-only main...agent/x` 检查路径，`git merge --no-ff --no-commit` 后运行相关测试与全量门禁，通过后提交。
- 集成测试覆盖纯观点文只有 Claim、编辑过的转载、重抽反馈、must/cannot link、反例主体数、幂等和 HTTP/MCP 证据追溯。额外覆盖 Claim/Pattern 一对一身份匹配、未知来源不误晋级及上游反馈影响下游。
