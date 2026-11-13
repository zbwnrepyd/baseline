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
2. 抽取器输出带逐字引用的 Claim 和 Case 草稿。v2 提示词明确枚举与引用索引约束，重试附带去除输入值的校验信息。引句无法唯一定位时标记待审核；分段错误保留并显式报告。已保存 Claim 的 ID 由存储层分配，避免模型响应覆盖其他文档。
3. 实体解析和 Case 构建使用已保存的 Claim 与草稿；来源提示只是候选值。只有经确认的 `origin_group_id` 才计入独立信源。
4. 发现模块通过注入的向量提供者和复核器组合案例、统计独立主体及来源。它分别表达模式存在与效果证据，不以门槛宣称因果或正确率。人工反馈持久化，并在后续发现时重放。
5. Web 只通过 API 访问数据；CLI 和 MCP 查询使用相同的服务层与存储。MCP 提供只读查询，返回案例及 Claim ID，以便继续获取来源证据。

演示数据由 `src/baseline/services/demo.py` 显式提供：四份虚构资料使用固定输出、固定向量与模拟复核。Live 模式使用用户配置的兼容模型服务，向量模型为可选依赖。两者不会互相冒充；演示向量不接受未知文本。

## 面向 Agent 的协作

- 人和 Agent 共用 `domain` DTO/Protocol 与 HTTP API；先修改共享契约和验证，再并行修改互不重叠的模块和测试。各工作树短周期集成，避免长时间分叉。
- 模型及工具通过接口注入。换模型应保持输入输出、来源与审核语义，先用真实样本评测后替换；不依赖特定模型名称或假设未来模型能力。
- 存储写入与可追溯关系是共享边界。变更 Claim、Case 和 Pattern 的身份或关系需要覆盖重跑、人工反馈和失败恢复测试；有歧义时显式报告。
- `uv.lock` 和 `web/package-lock.json` 固定已验证依赖；升级时重跑后端测试、MCP 连接测试与前端构建，而非用“最新版”替代兼容性验证。

## 依据与范围

MCP 使用官方 Python SDK 的 stdio 服务及工具注解；工具注解只表达意图，不能替代调用方对风险的判断。参考 [MCP 2026-07-28 规范发布说明](https://blog.modelcontextprotocol.io/posts/2026-07-28/) 和 [MCP 工具注解说明](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/)。本地已验证的具体版本以锁文件和测试结果为准，不宣称实现全部最新协议功能。

当前验证包括 `tests/integration/test_api.py` 的演示链路和反馈重放、`tests/unit/test_mcp_server.py` 的真实 stdio 客户端、`tests/unit/test_store.py` 的证据与存储、`tests/unit/test_discovery.py` 的门槛及约束。真实模型服务的有限验证范围见 `README.md`；真实数据语义质量及大规模并发尚未验收。
