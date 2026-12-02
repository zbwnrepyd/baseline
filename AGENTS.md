# Baseline — 协作规则

> 目标：尽快交付可运行的「文档 → Claim → Case → Pattern/Baseline → 人工反馈 → 检索」闭环。

## 必读顺序

1. `README.md`：当前运行方法、能力与限制。
2. `BASELINE_SPEC.md`：目标、功能与验收。
3. `CONTRACTS.md`：类型、数据库与模块接口。
4. `ARCHITECTURE.md` 和 `HANDOFF.md`：现有实现与交接模板。`PARALLEL_PLAN.md` 记录首次集成。

冲突优先级：用户最新明确要求 > `CONTRACTS.md` > `BASELINE_SPEC.md` > 模块实现习惯。
根目录若还有 `REVISIONS.md`，说明它尚未合入，主 Agent 先把它合入上面三份文档再做别的。

## 业务不变量

- Claim 是「某来源作出的陈述」，不等于事实；每条 Claim 带原文引句。
- 处理已收录原文时抽取 Claim。只有「主体 + 实际行动证据」才成 Case。发现使用有效行动 Claim，Case 用于同事件去重和证据归集。
- 行动、推测机制、观察结果分开保存；时间先后不写成因果。
- 不预设模式类别或标签，名称和标签从 Case 归纳。
- 同一 origin 的转载算一个来源；同一主体的多篇文章算一个主体。
- Baseline 晋级是满足可配置门槛的规则结果，不是真实性证明。
- 「属于某模式」和「效果好不好」是两个字段；反例不减少成员计数。
- 人工修正以反馈日志为准，在依赖它的步骤计算前生效。重抽先重放上游反馈再解析主体和组装 Case。发现时按已生效的成员关系和人工设值计算统计及晋级。
- Pattern → Case → Claim → Document 逐层可反查。

## 架构目标与现有检查

- 契约先行：业务模块应只依赖 `domain/` 的 DTO 和 Protocol，彼此不直接 import；共享接口由主 Agent 管理。`tests/unit/test_module_boundaries.py` 静态检查主要模块依赖。
- 逐层可回溯：`tests/integration/test_api.py` 验证演示的案例到原文证据；`tests/unit/test_mcp_server.py` 验证 MCP 读取。它们不证明任意数据均已验证。
- 重跑稳定：重复运行不改 ID，重抽不丢人工反馈。`tests/unit/test_review.py`、`tests/unit/test_review_cases.py` 和 `tests/unit/test_discovery.py` 覆盖部分场景；其余限制见 README。
- 模型可替换：fixture 与 live 共用抽取编排；抽取/复核型号由进程环境变量配置，`.env` 不会自动加载。嵌入提供者可通过接口注入，但 CLI/Web 尚无型号配置项；真实模型验证范围见 `README.md`。
- 单一业务服务：HTTP API、CLI、MCP 应只调用 `services/`；Web 前端只调用 HTTP API。CLI 的初始化和待处理文档查询、HTTP 的案例草稿查询目前仍直接使用 Repository，尚未完全满足该目标。不要为了增加组件而增加复杂度。

## 工程风格

- 前后端完全分离：独立 React + TypeScript + Vite 前端，Python 3.12+ / FastAPI 后端，通过 HTTP 与 OpenAPI 契约交互；单代码库、单 SQLite、`uv`、Pydantic、官方 MCP Python SDK。
- 写最少、最直接、能测试的代码。
- 只在四处做校验：LLM 输出的 JSON、外部输入、数据库写入、证据引句匹配。出错就显示错误并允许重试。
- 不加微服务、消息队列、图数据库、Redis、权限系统、抽象工厂，也不为将来建空表和空接口。
- Web 仅使用 live；fixture 用于隔离回归测试，不得导入真实资料库或当作真实抽取汇报。历史记录仍保留抽取方式标识；现役库和启动入口以 README 为准。
- 改代码时同步改相邻测试。

## 协作

- 主 Agent 拥有 `domain/`、`store/`、`services/`、迁移、CLI、共享 fixture（如创建）、`tests/integration/` 和集成。
- 子 Agent 只改任务书列出的路径，在自己的 worktree 和分支上工作。需要改共享契约时写进交接报告或直接告诉主 Agent，不自己改。
- 子 Agent 只交付自己的模块和测试，不重新实现别人的模块。
- 新任务基于当前主分支和现有契约拆分；共享契约先协调，再并行实现、逐步集成并更新现有 `ARCHITECTURE.md`。原始 Wave 计划仅供背景参考。
- 每合入一个模块就跑一次测试，不等全部完成才第一次运行。
- 真实样本验收需保留可查看的数据库，并在 README 说明入口和重启方法；临时库可用于自动测试，不作为用户可查看的交付结果。
- 合理的技术选择自行决定，在 README 记一句理由。
- 任务结束时按 `HANDOFF.md` 的模板写交接报告。

## 命令

```bash
uv sync --extra discovery
uv run pytest -q
uv run ruff check .
uv run baseline init
uv run baseline discover --mode live
uv run baseline serve-api
npm ci --prefix web
npm --prefix web test
npm --prefix web run build
npm --prefix web run dev
```

命令尚未实现时，先写最简单的真实入口再迭代，不留假返回值。

## 完成定义

用户能导入文档并看到三元组与来源；系统能组装 Case、发现模式、按门槛激活 Baseline；人工排除或拆分后重跑和重抽都不丢；能通过本地 MCP 检索并取回证据；五条架构性质的检查全部通过。当前能力及未完成项以 `README.md` 为准，这些目标尚未全部通过验收。
