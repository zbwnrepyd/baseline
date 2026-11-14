# Baseline 架构与协作说明

本文记录当前实现，而不是将来计划。业务不变量以 `CONTRACTS.md` 和 `BASELINE_SPEC.md` 为准；运行方法和已知限制见 `README.md`。

```mermaid
flowchart LR
  Web[React / TypeScript] -->|HTTP| API[FastAPI]
  CLI[CLI] --> Commands[CommandService]
  API --> Commands
  API --> Queries[QueryService]
  MCP[只读 MCP] --> Queries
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
2. 抽取器在同一轮输出带逐字引用的 Claim 和 Case 草稿。v3 提示词要求区分原文提及与 `resolved_name`、统一 Claim/草稿主体，并在证据支持时填写 Case 的背景和结果。结构校验、分段错误及引用定位保持原有路径。
3. 人工上游反馈先重放，再解析主体和组装 Case；主体修正也可直接重组装而不调用模型。代词不注册为全局别名。原文锚点同时用于反馈匹配和同文档 Case 身份匹配；不再有当前有效草稿的旧 Case 退出列表，按 ID 保留历史。文档处理报告复用组装规则说明未形成 Case 的原因。
4. 发现模块通过注入的向量提供者和复核器组合案例，保存机制一致性、行动证据、独立主体、独立来源四项实际晋级检查。来源提示只是候选值，只有经确认的 `origin_group_id` 贡献来源计数；Web 来源确认沿用反馈接口。人工模式反馈在发现时重放，再统计和晋级。
5. Web 只通过 API 访问数据，主导航为 Document、Claim、Case、Pattern/Baseline。统一表格、可返回的详情栈与分角色证据，主体/来源/模式成员修正直接附在对象详情。CLI 和 MCP 查询使用相同服务层；MCP 继续只读返回 Case 和 Claim ID。

演示数据由 `src/baseline/services/demo.py` 显式提供：四份虚构资料使用固定输出、固定向量与模拟复核。Live 模式使用用户配置的兼容模型服务，向量模型为可选依赖。两者不会互相冒充；演示向量不接受未知文本。

## 面向 Agent 的协作

- 人和 Agent 共用 `domain` DTO/Protocol 与 HTTP API；先修改共享契约和验证，再并行修改互不重叠的模块和测试。各工作树短周期集成，避免长时间分叉。
- 模型及工具通过接口注入。换模型应保持输入输出、来源与审核语义，先用真实样本评测后替换；不依赖特定模型名称或假设未来模型能力。
- 存储写入与可追溯关系是共享边界。变更 Claim、Case 和 Pattern 的身份或关系需要覆盖重跑、人工反馈和失败恢复测试；有歧义时显式报告。
- `uv.lock` 和 `web/package-lock.json` 固定已验证依赖；升级时重跑后端测试、MCP 连接测试与前端构建，而非用“最新版”替代兼容性验证。

## 依据与范围

MCP 使用官方 Python SDK 的 stdio 服务及工具注解；工具注解只表达意图，不能替代调用方对风险的判断。参考 [MCP 2026-07-28 规范发布说明](https://blog.modelcontextprotocol.io/posts/2026-07-28/) 和 [MCP 工具注解说明](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/)。本地已验证的具体版本以锁文件和测试结果为准，不宣称实现全部最新协议功能。

当前验证包括 `tests/integration/test_api.py` 的演示链路和反馈重放、`tests/unit/test_mcp_server.py` 的真实 stdio 客户端、`tests/unit/test_store.py` 的证据与存储、`tests/unit/test_discovery.py` 的门槛及约束。真实模型服务的有限验证范围见 `README.md`；真实数据语义质量及大规模并发尚未验收。
