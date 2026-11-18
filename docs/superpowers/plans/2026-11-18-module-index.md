# 分模块索引 Implementation Plan

> 已完成的实施计划，结果与核验见[分模块索引交接](../../handoffs/2026-11-18-module-index.md)。复选框记录当轮执行，不是下一轮待办；当前能力及限制以[README](../../../README.md)为准。

**Goal:** 落实已选「分模块索引」，让资料可按收录日翻阅、Claim/Case可找相关记录、Pattern可回看每轮变化。

**Architecture:** 主Agent管理共享契约、SQLite、业务服务与API；前端Agent在隔离worktree修改Web并交付增量。保留单SQLite、同步发现及现有反馈重放；以本地Embedder提供相似排序，不增外部服务。

**Tech Stack:** Python/FastAPI/Pydantic/SQLite，React/TypeScript/Vite，现有多语MiniLM，pytest及Node测试。

---

### Task 1: 按天资料目录与来源摘要

Files: `domain/models.py`、`domain/ports.py`、`store/sqlite.py`、`services/query.py`、`api/server.py`、`tests/unit/test_browse.py`。

- [x] 增加跨UTC/上海午夜、超过20篇同日资料、组合筛选计数和有效行动来源测试；运行 `uv run pytest -q tests/unit/test_browse.py`，确认新行为失败。
- [x] 增加日期分页DTO与Repository接口；按 `date(ingested_at,'+8 hours')` 聚合，统计及行共享只读事务。日内文章列表使用相同collection_day条件。
- [x] Claim投影返回来源收录时间；Case来源只从active行动Claim去重取文章和锚点。
- [x] 同一测试命令通过，检查旧摘要及关联查询兼容。

### Task 2: 真实相似查询

Files: `services/query.py`、`retrieval/__init__.py`、`domain/models.py`、`api/server.py`、`tests/unit/test_retrieval.py`。

- [x] 用注入Embedder写同义召回、精确优先、别名、硬筛选、稳定分页、空查询与缓存更新测试；运行 `uv run pytest -q tests/unit/test_retrieval.py` 确认缺失行为。
- [x] 按硬条件读取完整候选、构造主体/行动/对象/引句等可读文本；缓存未修改对象向量，批量计算变化对象。精确命中排在余弦相似结果之前，再统一分页。
- [x] `QueryService` 注入Embedder；生产使用现有本地MiniLM。失败返回关键词结果与search_warning，空查询/keyword不初始化模型。
- [x] API限定related仅Claim/Case可用；旧入口keyword语义不变。相似查询不写Claim/Case/Pattern或反馈。
- [x] 同命令通过，并用现库少量查询核对结果与出处。

### Task 3: 原子完成轮与变化记录

Files: `domain/models.py`、`domain/ports.py`、`store/sqlite.py`、`discovery/__init__.py`、`discovery/activity.py`、`services/commands.py`、`services/query.py`、`api/server.py`、`tests/unit/test_discovery_activity.py`、`tests/integration/test_discovery_atomic.py`。

- [x] 写完成轮、相同输入重跑、存量基线、归档恢复、成员/效果/晋级及零结果测试；运行 `uv run pytest -q tests/unit/test_discovery_activity.py tests/integration/test_discovery_atomic.py` 确认新行为失败。
- [x] 新增单表discovery_runs；`save_patterns`新增可选completed_run，与模式/版本同事务保存。
- [x] 规范化上一完成轮快照与最终反馈结果，排除version/集合顺序；生成含PatternSummary的变更。第一条记录用已有模式基线，不造历史；已存在身份恢复为updated。
- [x] 模式、完成轮、revision检查原子失败回滚；网络复核仍在事务外。成功零结果也记完成轮。
- [x] 增加按mode分页读取API，内部快照不暴露HTTP；同命令通过。

### Task 4: 四模块默认视图

Files: `web/src/library/`、`web/src/{api.ts,types.ts,navigation.mjs,navigation.d.mts,main.tsx,style.css}`、相邻`web/tests/`。

- [x] 前端Agent先写按天分页/折叠、默认不加载Picker、查询URL和来源锚点回归；运行 `npm --prefix web test` 确认新测试失败。
- [x] 实现资料日期目录、Claim/Case搜索与出处、按需小筛选、状态标签；用单层紧凑导航替换复杂分区。
- [x] 实现发现最近轮/历史选择/完整模式库，真实空态与重试；不以当前模式updated_at伪造动态。
- [x] `npm --prefix web test`、`npm --prefix web run build` 通过；提交隔离分支增量，主Agent按文件审查后集成。

### Task 5: 集成、实际检查与交接

Files: README、CONTRACTS、BASELINE_SPEC、ARCHITECTURE、`docs/handoffs/2026-11-18-module-index.md`。

- [x] 每模块集成后跑相邻测试，完整运行 `uv run pytest -q`、`uv run ruff check .`、`npm --prefix web test`、`npm --prefix web run build`、`git diff --check`。
- [x] 以真实库检查日期目录、关键词/相似查询、来源定位和Pattern真实空态，检查桌面/窄屏；只做用户授权范围的实际发现，不导入fixture。
- [x] 文档按实际代码及验证结果更新，写交接报告；不自动提交主工作区或发布。
