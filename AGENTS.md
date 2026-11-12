# Baseline — 协作规则

> 目标：尽快交付可运行的「文档 → Claim → Case → Pattern/Baseline → 人工反馈 → 检索」闭环。

## 必读顺序

1. `BASELINE_SPEC.md`：目标、功能与验收。
2. `CONTRACTS.md`：类型、数据库与模块接口。
3. `PARALLEL_PLAN.md`：任务、文件所有权、集成顺序。
4. `HANDOFF.md`：任务书与交接报告模板、git 命令。

冲突优先级：用户最新明确要求 > `CONTRACTS.md` > `BASELINE_SPEC.md` > 模块实现习惯。
根目录若还有 `REVISIONS.md`，说明它尚未合入，主 Agent 先把它合入上面三份文档再做别的。

## 业务不变量

- Claim 是「某来源作出的陈述」，不等于事实；每条 Claim 带原文引句。
- 任何文档都抽 Claim；只有「主体 + 行动」才成 Case；聚类对象是 Case。
- 行动、推测机制、观察结果分开保存；时间先后不写成因果。
- 不预设模式类别或标签，名称和标签从 Case 归纳。
- 同一 origin 的转载算一个来源；同一主体的多篇文章算一个主体。
- Baseline 晋级是满足可配置门槛的规则结果，不是真实性证明。
- 「属于某模式」和「效果好不好」是两个字段；反例不减少成员计数。
- 人工设过的字段和关系以反馈日志为准，每次自动运行最后重放；其余派生数据照常重算。
- Pattern → Case → Claim → Document 逐层可反查。

## 架构性质（每条都有检查）

| 性质 | 检查 |
|---|---|
| 契约先行：业务模块只依赖 `domain/` 的 DTO 和 Protocol，彼此不 import | `test_boundaries` |
| 逐层可回溯：任一 Pattern 能一路查到原文引句 | `baseline inspect --pattern-id`、`test_e2e_traceability` |
| 重跑稳定：重复运行不改 ID，重抽不丢人工反馈 | `test_rerun_idempotent`、`test_reextract_keeps_feedback` |
| 模型可替换：fixture 与 live 走同一条代码路径，换模型只改 `.env` | 两种模式跑同一组集成测试 |
| 单一业务服务：HTTP API、CLI、MCP 只调用 `services/`；Web 前端只调用 HTTP API，不直接访问数据库 | `test_boundaries`、API 集成测试 |

架构好坏按这五条判断。不为了显得先进而增加组件。

## 工程风格

- 前后端完全分离：独立 React + TypeScript + Vite 前端，Python 3.12+ / FastAPI 后端，通过 HTTP 与 OpenAPI 契约交互；单代码库、单 SQLite、`uv`、Pydantic、官方 MCP Python SDK。
- 写最少、最直接、能测试的代码。
- 只在四处做校验：LLM 输出的 JSON、外部输入、数据库写入、证据引句匹配。出错就显示错误并允许重试。
- 不加微服务、消息队列、图数据库、Redis、权限系统、抽象工厂，也不为将来建空表和空接口。
- fixture 与 live 在界面上可区分；fixture 结果不当作真实抽取汇报。
- 改代码时同步改相邻测试。

## 协作

- 主 Agent 拥有 `domain/`、`store/`、`services/`、迁移、CLI、`tests/fixtures/shared/`、`tests/integration/` 和集成。
- 子 Agent 只改任务书列出的路径，在自己的 worktree 和分支上工作。需要改共享契约时写进交接报告或直接告诉主 Agent，不自己改。
- 子 Agent 只交付自己的模块和测试，不重新实现别人的模块。
- 顺序：Wave 0（含 Step 0）→ 打 `contract-v1` → Wave 1 并行 → 逐个合入 → 端到端验收 → 生成 `ARCHITECTURE.md`。
- 每合入一个模块就跑一次测试，不等全部完成才第一次运行。
- 合理的技术选择自行决定，在 README 记一句理由。
- 任务结束时按 `HANDOFF.md` 的模板写交接报告。

## 命令

```bash
uv sync
uv run pytest -q
uv run ruff check .
uv run baseline init
uv run baseline process --pending --mode fixture
uv run baseline discover
uv run baseline serve-api
npm --prefix web install
npm --prefix web run dev
```

命令尚未实现时，先写最简单的真实入口再迭代，不留假返回值。

## 完成定义

用户能导入文档并看到三元组与来源；系统能组装 Case、发现模式、按门槛激活 Baseline；人工排除或拆分后重跑和重抽都不丢；能通过本地 MCP 检索并取回证据；五条架构性质的检查全部通过。其余都是次要优化。
