# 处理、发现与存储边界修复交接

> 历史阶段记录。候选发布规则及 `15176` / `18003` 当前对应的数据库已由[后续语义修复](2026-11-16-semantic-patterns.md)更新；下文 37 个候选包含单例与复核拒绝组，不能视为有效模式。

Agent：主 Agent及三个并行子 Agent；基于 `28892e6`，随 `codex/claim-grounded-patterns` 集成交付，提交与合并记录以 Git 为准。子任务提交分别为 Case `f0324d3`、反馈 `324cf522`、发现复核 `364762f`，已审查并以工作区改动方式集成，另有主 Agent 的共享契约与交叉问题修复。

## 已完成

- Case 根据当前有效草稿更新自动字段、行动和其他证据及来源，不再把观点、预测、假设当作已发生行动。共享 Case 文章因主体修正迁出时，新旧 Case 都重算；所有文章均失去有效行动时退役；行动恢复时，可按同文档、主体、时间和行动证据恢复唯一的未合并 Case ID。多文档字段冲突时优先本次处理文章，其他有效草稿补缺。
- 单篇处理及单条 Claim 人工修正仅重放所属文档的上游反馈；所属文档内反馈无法匹配时仍报告错误。
- 模式重放成员反馈后再复核实际成员；反例仍计入成员，全员排除时保留模式身份及描述并降为候选。
- 发现结果先在内存计算，`Repository.discovery_revision` 与 `save_patterns(..., expected_revision=...)` 使写入前检查输入版本，在一个事务中发布所有新旧模式、成员与版本。模型调用期间不持数据库写锁；文章、Claim、Case、反馈或模式发生并发写入时拒绝过期结果并要求重试。SQLite 初始化时增加版本表和触发器，不改变现有业务表；其他适配器需要实现同样契约。
- `tests/unit/test_module_boundaries.py` 静态检查业务模块不能直接引用其他业务模块、存储、服务及入口；新增接口注入、切库、批量事务和文档反馈隔离测试。

## 真实样本验收

独立数据库：`data/validation-2026-11-16.sqlite3`；运行与页面入口见 README。使用本机现有的三篇沃尔玛、京东、亚马逊文章，经配置的真实模型处理：3 篇 processed、164 条有效 Claim、44 个 active Case，均无分段错误。

使用实际多语嵌入模型得到 37 组，分别调用真实 `LiveReviewer`；验收脚本最多并发 4 个请求，缓存结果后传入项目 `discover` 统一重放反馈、统计、校验版本和原子保存。当前应用常规服务会逐组复核，并未改变其模型请求并发方式。保存结果为 37 candidate、0 active，31 组为单例；4 组机制复核不通过，最大跨主体组为 2 个主体，来源分组均未确认。所有模式的成员行动证据均检查可通过 Case → Claim → Document 找回准确引句，`PRAGMA quick_check` 为 `ok`。

真实数据没有达到默认门槛，因此没有验证真实 active 晋级。自动化 fixture 测试覆盖满足门槛、取证、反例、排除及重跑，但不能代替真实样本验收。样本中存在把跨多年动作合并为一个 Case 的情况；案例切分与模式语义质量仍需人工复核。

验收页面和 API 已启动，使用 `15176` 和 `18003` 端口；通过页面代理核对 `/`、`/api/health`、`/api/documents`、`/api/claims`、`/api/cases` 和 `/api/patterns` 均返回 200，数量分别为 3/164/44/37。既有现役库未写入；本轮检查时其 `18001` / `15174` 端口未监听。

## 验证

```bash
uv run pytest -q
uv run ruff check .
npm --prefix web test
npm --prefix web run build
git diff --check
```

修复后的测试结果：后端 124/124、前端 16/16，Ruff 和前端构建通过。每个并行模块先做局部测试再集成；复核发现的跨文档拆分、全部失效及恢复 ID、模型复核期间并发反馈均有新的回归测试。

## 文件与接口

业务代码：`src/baseline/cases/__init__.py`、`discovery/__init__.py`、`domain/ports.py`、`review/__init__.py`、`services/commands.py`、`store/sqlite.py`。测试：`tests/unit/test_cases.py`、`test_discovery.py`、`test_review.py`、`test_module_boundaries.py` 和 `tests/integration/test_discovery_atomic.py`、`test_feedback_isolation.py`、`test_repository_boundary.py`。说明：`README.md`、`ARCHITECTURE.md`、`BASELINE_SPEC.md`、`CONTRACTS.md`、审计报告及本交接。

仍影响使用的限制：只有 SQLite 适配器；存储层仍含 Claim 身份、结构反馈等业务语义，第二种存储需实现并验证完整仓储契约。当前不支持直接任意编辑关系表来同步 JSON 对象。模式聚类和抽取的真实语义质量以及达到门槛的真实自动晋级仍待更多独立来源样本验证。
