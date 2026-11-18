# 检索、清洗与发现实施计划

> 已完成，结果见[清洗与发现交接](../../handoffs/2026-11-18-retrieval-cleaning-discovery.md)。下列 select 和常驻筛选交互是当轮中间实现，现役界面以[分模块索引设计](../specs/2026-11-18-module-index-design.md)为准；清洗规则与保留生产发现算法的结论继续有效。

> 执行方式：当前会话按任务推进；独立前端任务依照 subagent-driven-development 在独立 worktree 实现，主 Agent 管理共享契约、后端及集成。用户已于本会话确认推荐设计，不再重复请求范围确认。

**Goal:** 提供组合筛选、连续陈述、可追溯清洗，并以真实样本对照决定发现算法是否切换。

**Architecture:** 继续 React + HTTP + Command/QueryService + Repository + SQLite。原始证据坐标稳定，显示成句与清洗选择均为派生视图；模式实验在库副本进行。

**Tech Stack:** Python / FastAPI / Pydantic / SQLite、React / TypeScript / Vite、pytest、Node 内置测试、现有多语嵌入与兼容模型服务。

## 1. 后端组合筛选与主体选项

文件：`src/baseline/domain/models.py`、`domain/ports.py`、`store/sqlite.py`、`services/query.py`、`api/server.py`、`tests/unit/test_browse.py`、`CONTRACTS.md`。

- [x] 测试优先：构造同名不同 entity_id、多个文档、含排除成员的模式；验证 AND 组合、total/offset 和 400 非法组合。
- [x] 先运行 `uv run pytest -q tests/unit/test_browse.py`，确认新增测试因筛选尚不存在而失败。
- [x] 现有浏览增加 `entity_id`（claims/cases/patterns）、`event_status`（claims）、`review_state`（claims/cases）、`source_kind`（documents）。SQL 条件示例：`json_extract(t.payload, '$.subject.entity_id') = ?`。模式通过 member Case 的 primary_entity_id 查询，不能计入 excluded。
- [x] 新增 `EntityOptionDTO={id,name,kind}` 与 `browse_entities(query,limit,offset,entity_id=None)`；`GET /api/entities` 按名称／别名查找并返回 BrowsePage，entity_id 支持恢复地址中的选中值。
- [x] 跑浏览单测与 API 集成测试；根 Agent 审查 SQL 绑定、分页和历史兼容。

## 2. 前端筛选与成句

文件限定为 `web/src/` 和 `web/tests/`。后端契约以上一任务为准，前后端可独立实现后集成。

- [x] 测试优先：URL `filters` 往返，缺省旧 URL 兼容；Claim 计划／否定语气、Case 主体与行动合句，不引入因果。
- [x] `LibraryPageProps` 新增可选 `filters`；主 App 在路由更新时传递并保留。调用参数示例：`browseCases({query, entity_id: filters.entity_id, document_id: filters.document_id, limit, offset})`。
- [x] 新建可搜索、分页的主体／来源文章选择组件；恢复已选项，显示清除；普通状态用 select。切换筛选回第一页，所有筛选服务端执行。
- [x] 成句函数示例：`caseSentence({subject_name:'甲',action:'上线助手'}) === '甲上线助手。'`。仅原有字段成句，保留 Claim 时间／语气和来源入口。
- [x] 改列表和详情为连续短段落，移除仅含主体的 Case 标题及逐字段空标题；保持证据与人工反馈功能。
- [x] `npm --prefix web test`、`npm --prefix web run build`，浏览器核对真实 API 过滤／翻页／返回。

## 3. 清洗分段与引用校验

文件：`domain/models.py`、新 `ingest/cleaning.py`、`ingest/__init__.py`、`extract/provider.py`、`services/commands.py`、对应测试、`CONTRACTS.md`。

- [x] 测试优先：微信昵称／地区／时间评论块与正文含“评论”区别；原文偏移、代码／英文保留；重复引句能按段落定位；仅空白差异恢复精确原文。
- [x] 清洗函数输出原文区间分段（body/comment/boilerplate/unknown），记录版本。原文、归一正文和去重 hash 不覆盖。
- [x] 仅将 body/unknown 的连续区间送入抽取，提供段落身份／原文区间；最终证据映射回原 normalized_text。comments 默认隔离而非销毁；显式纳入必须保留评论者。
- [x] 引句先在限定段落精确查找，再做唯一的空白映射；不自动进行字符编辑／拼接修复。局部失败重试并报告，不降低精确匹配规则。
- [x] 在现役库副本核验清洗预览和原反馈可重放，必要时只重处理有噪声文章；通过后才应用现役资料，保留备份。
- [x] 跑 ingest、extract、review 单测与处理集成检查。

## 4. 发现实验

文件：仅必要的新诊断脚本／测试与研究报告；生产发现是否修改由对照结果决定。

- [x] 建立真实正反例，记录原文与理由；不足 20 组真实正例时如实列出，不制造模式。
- [x] 固定原行动视图，与“有证据的角色／对象用途视图”对照；再比较混组子集复核。实验不修改主库或门槛。
- [x] 报告召回／成员精度、拒绝原因、调用量与耗时。只在证据支持时采用最小改动，避免全库成对远程复核。
- [x] 最终检查：`uv run pytest -q`、`uv run ruff check .`、`npm --prefix web test`、`npm --prefix web run build`、`git diff --check`。
- [x] 更新 README、ARCHITECTURE 和交接；保留可查看数据库及运行入口，明确发现实验的结论和未验收部分。

每个任务完成后检查实际 diff、规格符合性和代码质量；本会话不自动提交或推送。

实施完成（2026-11-18）：清洗副本验证后已应用目标文章，全文与反馈保持；发现实验结论为保留生产算法。真实数据、测试和未验收边界见 [交接](../../handoffs/2026-11-18-retrieval-cleaning-discovery.md) 与 [发现实验](../../research/2026-11-18-discovery-experiment.md)。
