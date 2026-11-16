# SQLite 切换、仓储接口与功能审计

> 历史审计：下文记录检查时的现象。五项缺陷已在后续修复，本轮最新实现及真实样本结果见 [修复交接](2026-11-16-processing-repair.md)。

Agent：主 Agent。日期：2026-11-16。检查时 HEAD：`28892e6`；随 `codex/claim-grounded-patterns` 集成交付，提交与合并记录以 Git 为准。

用户确认：保留当前应用，暂时继续使用 SQLite，先保证文件可切换、接口可替换；同时检查文章拆解、聚类和 Baseline 闭环的功能缺陷。

## 结论与范围

数据库访问已有接口隔离，但还不是经过多后端验证的完整解耦。处理模块和服务依赖 `domain.ports.Repository`，不直接调用 SQL；API 的 `create_app(repository=...)` 支持注入。CLI 和默认 API 启动直接构造 SQLite，`BASELINE_DB_PATH` 用于选择文件，切换需要重启后端。

当前只实现 SQLite。`store/sqlite.py` 还包含 Claim 身份匹配、人工草稿保护、Case 合并拆分等业务规则。实现新适配器需要保持这些语义，不能仅替换连接字符串。仓储 Protocol 尚未定义批量发现结果发布的事务边界，也没有跨适配器运行的完整契约测试。

本轮新增隔离回归与说明，没有修改处理算法，也没有修复下面列出的五项功能缺陷。现役库只读检查；所有复现实验在临时 SQLite 文件中执行，未调用真实模型、未将 fixture 导入现役库。

## 新增验证

文件：`tests/integration/test_repository_boundary.py`。

1. 启动时选择库 A，导入文档；换到库 B，文档列表为空且读取 A 的 ID 返回 404；在 B 导入后切回 A，原文档仍在且没有 B 的文档。
2. 用只暴露 Repository Protocol 方法的包装对象注入应用，不提供路径、连接等 SQLite 属性，并禁止 API 意外打开默认数据库。模拟抽取闭环得到 4 篇文档、8 条 Claim、4 个 Case、1 个 active Baseline；四项晋级检查均通过，HTTP 可反查 Case、Claim 和原文。

第二项底层仍是 SQLite，只证明覆盖路径遵守接口，不代表 PostgreSQL 或自定义表结构已经受支持。

## 已复现的功能缺陷（尚未修复）

### P1：重抽后已存在的 Case 字段保留旧值

- 位置：`src/baseline/cases/__init__.py`，`build_for_document` 中只在旧字段为空时补值。
- 实验：同一文档、主体、行动和证据，先抽取背景“旧背景”，再抽取“修正后的背景”，按正常 `assign_draft_ids → save_extraction → resolve_document → build_for_document` 顺序运行。
- 结果：当前草稿背景为“修正后的背景”，Case 背景仍为“旧背景”。无需人工反馈即可触发。结果摘要、机制和模式文本也使用同样的保留逻辑。
- 影响：重新处理不一定更新派生数据，页面和聚类可能使用陈旧描述。
- 最小修复方向：从当前有效草稿重建非人工覆盖字段；明确多草稿合并时的取值规则，不能简单用最后一篇覆盖所有来源。

### P1：某篇文章的失效反馈阻塞其他文章处理

- 位置：`src/baseline/services/commands.py` 的 `process` 调用全库 `replay_upstream_feedback`；匹配逻辑位于 `src/baseline/review/__init__.py`。
- 实验：给文档 A 的 Claim 保存修正反馈；随后 A 的重抽没有保留对应 Claim；处理没有关系的文档 B。
- 结果：B 报 `claim feedback match is missing or ambiguous; review required`，状态变为 `failed`，即使 B 的抽取已成功保存。
- 影响：一个待人工解决的记录可以阻塞全库其他文章。
- 最小修复方向：单文档处理仅重放相关上游反馈，A 的反馈歧义仍对 A 明确报错，不能静默忽略。

### P1：发现中途失败会保存部分新结果

- 位置：`src/baseline/discovery/__init__.py` 在每组复核后调用 `save_pattern`，最后才处理旧 Pattern 的沿革。
- 实验：已有 1 个模式，将案例分成多个候选组；第一组复核成功，第二组复核器抛出异常。
- 结果：函数报错，但 Pattern 记录已从 1 个变为 2 个；本轮新记录与尚未更新的旧记录共存。
- 影响：调用方收到失败，数据库却不是运行前状态，也不是完整新结果；不适合将其视作一次完整、可重试的发布。
- 最小修复方向：先完成计算和复核，再通过仓储的明确批量事务发布新结果与旧模式状态；不应在网络请求期间持有长事务。

### P2：已排除的 Case 仍参与机制复核

- 位置：`src/baseline/discovery/__init__.py`，`reviewer.review(group_cases)` 早于排除反馈的重放。
- 实验：4 个主体的模式中人工排除 1 个；使用在输入中出现该 Case 就拒绝的复核器重新发现。
- 结果：剩余 3 个主体、3 组来源、行动证据均合格，但机制检查失败，模式仍为 candidate。测试复核器用于验证传入集合，未把该结果宣称为真实模型判断。
- 影响：用户排除的案例仍可能影响名称、机制和是否晋级。
- 最小修复方向：先确定最终成员，再对有效成员进行机制复核；空成员集合单独处理。

### P2：预测可被错误组装成 Case

- 位置：`src/baseline/cases/__init__.py` 的 `_draft_actions` 未检查 Claim modality。
- 实验：输入“甲公司预计推出免费工具。”，Claim 明确为 `forecast`，并模拟抽取器错误地返回行动草稿；主体和引句均有效。
- 结果：组装出 1 个 Case，预期为 0。抽取提示词有禁止要求，但代码没有兜底。
- 影响：预测可混入案例集合；Baseline 的证据检查另有 `reported/observed` 限制，所以该实验不证明预测能直接晋级。
- 最小修复方向：在统一行动资格判断中限制 modality，同时向未组装原因报告暴露原因。

## 数据编辑边界

仓储目前把对象 JSON 和关系表同时保存。实验在临时库删除 `case_claims` 中一条关联后，`get_case` 仍返回 JSON 内的原 Claim ID。读取并不从关联表重建对象。

这是当前存储模型的限制，不是本次用户要求支持直接 SQL 编辑。当前可切换的是使用本项目 schema 的完整 SQLite 文件；若要接入既有表结构，应通过适配器转换并定义唯一数据来源。对现有数据的修正应经服务和反馈接口，避免派生状态与历史记录失配。

## Baseline 是否跑通

- 模拟规则闭环：本轮实际运行通过，4 文档 → 8 Claim → 4 Case → 1 active，能反查原文；原有测试覆盖排除、反例、约束和部分重跑场景。
- 真实库：只读核对 `data/core-chain.sqlite3`，19 篇文档中 1 篇 processed、18 篇 pending；4 个候选 Pattern，各自计数为 1 个主体、0 组已确认来源；0 active。数据库 quick_check 为 ok。库中还有历史 Claim/Case，不能把物理行数当作当前有效产物数。
- 本轮没有新增真实模型调用。真实多文档语义质量、聚类质量与自动晋级仍未完成验收；现有样本不满足门槛，也不能为了产生 active 而虚构来源确认或降低门槛。

## 验证命令与交接

```bash
uv run pytest -q tests/integration/test_repository_boundary.py
uv run pytest -q
uv run ruff check .
npm --prefix web test
npm --prefix web run build
git diff --check
```

检查开始时 Python 基线为 106/106。新增仓储测试 2/2 通过，最终 Python 回归为 108/108（4.33 秒）；Web 16/16，Ruff、Web 构建及 git diff --check 均通过。通过的回归不覆盖上述五项缺陷；这些缺陷由本轮独立临时库实验复现。

改动文件：`tests/integration/test_repository_boundary.py`、`README.md`、`ARCHITECTURE.md`、本报告。实现接口：无新增业务接口；复用 Repository、API 工厂注入和 BASELINE_DB_PATH。契约变更：无。

建议后续顺序：先修复上述重抽、反馈隔离和发现事务问题并补回归；再修复复核成员与预测过滤；最后在独立且可查看的真实样本库做多文档验收。若将来新增数据库适配器，提取仓储中的业务判断、补明确的原子发布接口，并让同一套契约测试覆盖两个实现。
