# Baseline 架构与协作说明

本文记录当前实现，而不是将来计划。业务不变量以 `CONTRACTS.md` 和 `BASELINE_SPEC.md` 为准；运行方法和已知限制见 `README.md`。

```mermaid
flowchart LR
  Web[React / TypeScript] -->|HTTP| API[FastAPI]
  CLI[CLI] --> Commands[CommandService]
  API --> Commands
  API --> Queries[QueryService]
  API -. 案例草稿查询 .-> Store[(SQLite)]
  CLI -. 初始化与待处理文档查询 .-> Store
  MCP[MCP] --> Queries
  MCP --> Commands
  Commands --> Ingest[导入 / 抽取]
  Commands --> Cases[实体解析 / Case]
  Commands --> Discovery[发现 / 人工反馈]
  Ingest --> Store[(SQLite)]
  Cases --> Store
  Discovery --> Store
  Queries --> Store
  Ingest -->|Live 模式| Provider[兼容模型服务]
```

## 数据和边界

1. 导入保存原始与规范化文本；按内容去重。可由正文或 URL 进入，CSV 导入目前在 Python 模块中提供。
2. 抽取器在同一轮输出带逐字引用的 Claim 和 Case 草稿。v3 提示词要求区分原文提及与 `resolved_name`、统一 Claim/草稿主体，并在证据支持时填写 Case 的背景和结果。最近一次抽取模式独立保存，不覆盖来源类型；旧记录的抽取模式为空。
3. 人工上游反馈先重放，再解析主体和组装 Case；主体修正也可直接重组装而不调用模型。代词不注册为全局别名。原文锚点同时用于反馈匹配和同文档 Case 身份匹配；不再有当前有效草稿的旧 Case 退出列表，按 ID 保留历史。文档处理报告复用组装规则说明未形成 Case 的原因。
4. 发现模块通过注入的向量提供者和复核器组合案例，保存机制一致性、行动证据、独立主体、独立来源四项实际晋级检查。来源提示只是候选值，只有经确认的 `origin_group_id` 贡献来源计数；Web 来源确认沿用反馈接口。人工模式反馈在发现时重放，再统计和晋级。
5. Web 只通过 API 访问数据，Document、Claim、Case、Pattern/Baseline 为平级列表。所选对象与证据可并列保留，对象 URL 保存当前选择。MCP 调用服务层，支持输入并处理、全库发现、读取和批量取证。CLI 的初始化和待处理文档查询、HTTP 的案例草稿查询仍直接使用 Repository，尚未完全收敛到服务层。
6. 输入处理与发现是独立操作。处理或反馈使受影响的模式进入 `needs_recompute`；重新发现后再判定状态，`disputed` 单独表示争议或无法唯一确定后继。HTTP 部分分段失败保留处理报告和已保存产物。

Web 处理和发现固定使用 `live`，不提供演示加载或模式切换。Live 模式使用用户配置的兼容模型服务，向量模型为可选依赖。后端保留 `src/baseline/services/demo.py` 和 fixture 接口用于隔离回归测试：四份虚构资料使用固定输出、固定向量与模拟复核，向量不接受未知文本；历史记录仍保留抽取模式标识。

## 面向 Agent 的协作

- 人和 Agent 共用 `domain` DTO/Protocol 与 HTTP API；先修改共享契约和验证，再并行修改互不重叠的模块和测试。各工作树短周期集成，避免长时间分叉。
- 模型及工具通过接口注入。换模型应保持输入输出、来源与审核语义，先用真实样本评测后替换；不依赖特定模型名称或假设未来模型能力。
- 存储写入与可追溯关系是共享边界。变更 Claim、Case 和 Pattern 的身份或关系需要覆盖重跑、人工反馈和失败恢复测试；有歧义时显式报告。
- `uv.lock` 和 `web/package-lock.json` 固定已验证依赖；升级时重跑后端测试、MCP 连接测试与前端构建，而非用“最新版”替代兼容性验证。

## 依据与范围

MCP 使用官方 Python SDK 的 stdio 服务及工具注解；工具注解只表达意图，不能替代调用方对风险的判断。参考 [MCP 2026-07-28 规范发布说明](https://blog.modelcontextprotocol.io/posts/2026-07-28/) 和 [MCP 工具注解说明](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/)。本地已验证的具体版本以锁文件和测试结果为准，不宣称实现全部最新协议功能。

当前验证包括 `tests/integration/test_api.py` 的演示链路和反馈重放、`tests/integration/test_mcp_api_workflow.py` 的 MCP 输入与 HTTP 同库取证、`tests/unit/test_mcp_server.py` 的 stdio 客户端和输出契约、`tests/unit/test_store.py` 的证据与存储、`tests/unit/test_discovery.py` 的门槛及约束。真实模型服务的有限验证范围见 `README.md`；真实数据语义质量及大规模并发尚未验收。
