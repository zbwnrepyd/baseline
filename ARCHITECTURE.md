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
  Commands --> Sources[材料溯源 / 原文获取]
  Commands --> Ingest[导入 / 抽取]
  Commands --> Cases[实体解析 / Case]
  Commands --> Discovery[发现 / 人工反馈]
  Ingest --> Store[(SQLite)]
  Cases --> Store
  Discovery --> Store
  Queries --> Store
  Queries --> Retrieval[相关记录排序]
  Retrieval --> LocalModel[本地多语向量模型]
  Ingest -->|Live 模式| Provider[兼容模型服务]
```

## 数据和边界

1. 导入保存原始与规范化文本，按内容去重。清洗另存原文坐标分段与版本，正文与未知段默认参与，评论须显式选择且保留发言者。收集入口接收文字、URL 或 PDF，CSV 导入目前由 Python 模块提供。
2. 抽取器在同一轮输出带逐字引用的 Claim 和 Case 草稿。现役 live 的 v5 延续 v4 的来源模态与事件状态，增加段落 ID 引用、连续原文恢复与分区归属；每份草稿引用一个核心行动 Claim，并保留原文主体、对象和上下文。只有 actual 行动进入实际 Case；旧的未知状态不自动推断。最近一次抽取模式独立保存，不覆盖来源类型。
3. 人工上游反馈先重放，再解析主体和组装 Case；主体修正也可直接重组装而不调用模型。代词不注册为全局别名。原文锚点同时用于反馈匹配和同文档 Case 身份匹配；不再有当前有效草稿的旧 Case 退出列表，按 ID 保留历史。文档处理报告复用组装规则说明未形成 Case 的原因。
4. 发现从有效行动 Claim 构造保留主体类型、动作、对象和原文的临时比较视图，Case 仅作去重与反馈容器。先重放成员反馈，再向复核器提供实际 Claim；至少两个主体、复核通过且逐成员证据完整才发布模式。完整陈述与具体主体/Claim/Document 绑定一起保存，单例和拒绝组保留为 Case，旧模式可归档。所有复核完成后通过仓储一次原子保存；模型或写入出错不会留下半次结果。只有经确认的 origin_group_id 贡献来源计数。
5. Web 只通过 API 访问数据，默认采集首页，单层水平导航进入四类内容。资料经 `/api/document-days` 读收录日统计，展开再按collection_day读取标题及状态。Claim/Case 保留完整陈述和可直达原文的出处。URL 保存目录页、日内页、查询、条件及对象。MCP 调用服务层；CLI 初始化/待处理查询、HTTP 案例草稿查询仍直接使用 Repository。
6. 输入处理与发现是独立操作。处理或反馈使受影响的模式进入 `needs_recompute`；重新发现后再判定状态，`disputed` 单独表示争议或无法唯一确定后继。HTTP 部分分段失败保留处理报告和已保存产物。
7. 相关检索由QueryService编排仓储硬筛选与retrieval模块排序，注入domain Embedder，复用现有MiniLM提供者的本地缓存，不进行远端模型调用。完整名称/别名查询按参与者查找；其他描述关键词优先，随后追加余弦相似结果，最后分页。Case材料包含行动引句，进程内按文本缓存向量；空查询不加载模型。新模块只依赖domain，检索不触发发现或关系写入。
8. 发现最终结果经activity生成完成轮diff，和模式批次同事务写入discovery_runs。内部最终快照独立保存，排除version和集合顺序噪声；前端HTTP只读取摘要/成员名称及增量。无模式的成功轮仍可查看，旧轮次不按资料日期补造，失败保留上一完成轮。Pattern默认最近live轮，完整库与历史选择在同一内容区。

`ingest/pdf.py` 读取 PDF 文字层和链接，`ingest/sources.py` 获取显式来源的正文。`ingest/provenance.py` 从材料提取待查线索，从已有来源和可选的 Brave Search 找候选。live 模型判读关系，程序校验引句逐字存在于候选原文。`CommandService.import_material` 汇总结果并通过仓储保存独立文档。HTTP 和 MCP 共用该命令。来源定位、正文入库和 Claim 抽取各自返回结果。

Web 处理和发现固定使用 `live`，不提供演示加载或模式切换。Live 模式使用用户配置的兼容模型服务，向量模型为可选依赖。后端保留 `src/baseline/services/demo.py` 和 fixture 接口用于隔离回归测试：四份虚构资料使用固定输出、固定向量与模拟复核，向量不接受未知文本；历史记录仍保留抽取模式标识。

## 面向 Agent 的协作

存储适配边界：各处理模块依赖 `domain.ports.Repository`，SQL 集中在 `store/sqlite.py`。API 可注入仓储，CLI 和默认 API 启动入口选择 SQLite；`BASELINE_DB_PATH` 在启动时选择文件。目前只实现一种适配器。发现先读取输入版本，模型调用在事务外完成，`save_patterns` 在事务内检查版本并原子发布整批模式及关系；计算期间输入被其他操作改变会报错并要求重新发现。SQLite 用数据库触发器维护版本，已有库在初始化时自动补充。SQLite 内仍承载 Claim 身份匹配、草稿保护、Case 合并拆分等业务规则，新增适配器需要保持这些语义。选择继续使用这一接口，不为尚不存在的后端新增框架。

`tests/integration/test_repository_boundary.py` 检查数据库文件切换和隔离，并以仅暴露 Protocol 方法的包装仓储验证模拟处理、晋级和 HTTP 取证；该测试只能证明已覆盖路径未访问 SQLite 特有属性，不能证明其他后端已经可用。`tests/unit/test_module_boundaries.py` 静态检查业务模块不能直接引用其他业务模块或存储模块，便于并行修改。历史问题及对应修复记录见[存储审计](docs/handoffs/2026-11-16-storage-audit.md)。

- 人和 Agent 共用 `domain` DTO/Protocol 与 HTTP API；先修改共享契约和验证，再并行修改互不重叠的模块和测试。各工作树短周期集成，避免长时间分叉。
- 模型及工具通过接口注入。换模型应保持输入输出、来源与审核语义，先用真实样本评测后替换；不依赖特定模型名称或假设未来模型能力。
- 存储写入与可追溯关系是共享边界。变更 Claim、Case 和 Pattern 的身份或关系需要覆盖重跑、人工反馈和失败恢复测试；有歧义时显式报告。
- `uv.lock` 和 `web/package-lock.json` 固定已验证依赖；升级时重跑后端测试、MCP 连接测试与前端构建，而非用“最新版”替代兼容性验证。

## 依据与范围

MCP 使用官方 Python SDK 的 stdio 服务及工具注解；工具注解只表达意图，不能替代调用方对风险的判断。参考 [MCP 2026-07-28 规范发布说明](https://blog.modelcontextprotocol.io/posts/2026-07-28/) 和 [MCP 工具注解说明](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/)。本地已验证的具体版本以锁文件和测试结果为准，不宣称实现全部最新协议功能。

当前验证包括 `tests/integration/test_api.py` 的演示链路和反馈重放、`tests/integration/test_mcp_api_workflow.py` 的 MCP 输入与 HTTP 同库取证、`tests/unit/test_mcp_server.py` 的 stdio 客户端和输出契约、`tests/unit/test_store.py` 的证据与存储、`tests/unit/test_discovery.py` 的门槛及约束。真实模型服务的有限验证范围见 `README.md`；真实数据语义质量及大规模并发尚未验收。

## 2026-11-18 取舍

库内查询使用 SQLite 和进程内向量缓存。前端保留原谓词，依据已存事件状态和来源模态展示必要的陈述语境。后端用结构化字段组装 Case。清洗段落是派生元数据，旧数据默认空值。引用匹配先精确匹配，再查唯一空白映射。

清洗不销毁评论；纳入评论不改变 origin 确认规则。原文保持稳定可避免反馈锚点失效，处理仍重放人工反馈。没有引入固定角色/用途标签表；发现仍使用当前比较视图及整组复核，新抽象与子组算法仅在研究副本验证，见[发现实验](docs/research/2026-11-18-discovery-experiment.md)和[交接](docs/handoffs/2026-11-18-retrieval-cleaning-discovery.md)。

相关检索用 0.5 作为相似召回阈值，模式发现用 0.75 作为候选聚类阈值。两个阈值各自服务于查找和归纳。

Case 与资料共用日期分组界面。Case 日期目录由 `/api/case-days` 返回，空查询在 SQLite 聚合，有搜索词时对同一检索结果归组。展开后通过 `/api/library/cases` 读取日内分页和来源。SQLite 在首次写入案例时保存新增时间，组装与人工拆分共用写入路径。
