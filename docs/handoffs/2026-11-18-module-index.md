# 分模块索引交接 — 2026-11-18

Agent：主Agent集成；分支 `codex/retrieval-cleaning`。用户选择三版中的「分模块索引」，本轮直接实施。主工作区保留既有未提交改动，没有自动提交、推送或发布。

## 结果

- 资料：上海时区收录日目录，日期篇数先统计再分页；展开按日读取标题和处理状态，取消摘要及重复计数。目录、日内页和条件在URL保留。
- Claim/Case：完整陈述、独立状态标签、直接可见的来源文章和收录日期；出处携Claim ID定位原文。主体/来源选项按需展开，收起后显示实际选中名称。顶部单层导航，窄屏自然换行，全部入口可见。
- 相关检索：硬筛选先执行，完整名称/别名按主体或对象参与者查找；其他描述关键词优先，再用本地MiniLM召回/排序相似项。Case材料纳入行动Claim引句。模型仅本地缓存加载，空查询不启动模型，进程内缓存按文本更新；实际失败回退关键词结果并给可重试提示。相似查询不改业务关系。
- Pattern：默认最近完成的live发现轮，展示新增/更新/退出本轮/无变化；历史成员和摘要来自该轮快照，完整库另切换。模式结果和完成轮在同一SQLite事务提交，失败或输入revision冲突整体回滚。首轮不补造历史，旧身份恢复不算新增，版本号与集合顺序不制造更新。

## 本轮实际结果

现役库 `data/core-chain.sqlite3`：20篇资料、782条active Claim、191个active Case、9条反馈，均保持原数量；0候选、0 active Baseline、5个历史归档模式。

执行正常生产命令：

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline discover --mode live
```

真实轮次 `0be53dba-a8bd-4d3e-b771-588b9cbc5410`，上海时间2026-11-18 19:28:27开始、19:30:55完成，新增0、更新0、退出0、无变化有效模式0。`pattern_ids=[]`；已持久化1条live完成轮。未重抽文章，也未向真实库导入fixture。

## 文件与接口

- Web：`web/src/library/{LibraryPage.tsx,FilterPicker.tsx,library.css}`、`api.ts`、`types.ts`、`navigation.mjs`、`main.tsx`、`style.css`及4个相邻测试文件。
- 共享：`domain/models.py`、`domain/ports.py`、`store/sqlite.py`、`services/query.py`、`services/commands.py`、`api/server.py`。
- 新模块：`retrieval/__init__.py`，`discovery/activity.py`；`discovery/__init__.py`增加本地加载选项与完成轮末尾hook，未改变聚类/复核规则。
- 测试：新增 `tests/unit/test_retrieval.py`、`test_discovery_activity.py`、`tests/integration/test_discovery_activity_api.py`，扩展browse与模块边界。
- 文档：README、CONTRACTS、BASELINE_SPEC、ARCHITECTURE及本轮spec/plan/交接。
- 接口：`GET /api/document-days`、`GET /api/discovery-runs`；文章列表增加collection_day；Claim/Case增加search_mode、match_kind与来源摘要；分页外壳增加可空search_warning。
- Repository：增加日期目录与轮次读取；save_patterns可接completed_run，同批事务持久化。内部snapshots不返回HTTP。

前端隔离增量：`4aad154d890f681ba9690ba2766f2800476e5878`、`2044d4526fc0f734f79019ffeba9e6e2a50a316a`；发现活动增量：`efccf4408ed812d27da5762d75a6797b6f5716cd`。已审查限定路径并应用到主工作区，未带入子工作树基础快照。主Agent另修复窄屏导航可见性、日期目录空status与文章列表口径一致性。

## 验证

- `uv run pytest -q`：201/201；新增25项后端测试。
- `uv run ruff check .`、`git diff --check`：通过。
- `npm --prefix web test`：70/70；本轮新增17项前端回归。
- `npm --prefix web run build`：TypeScript与Vite通过。
- 真实浏览：11月16日18篇标题完整；打开文章返回后保留日期；Case查询「开源自己的自动化系统」首条为「卡兹克开源Agent-Autoloop」；出处携b9305326-d9fb-4980-831b-efbd30b3b5d1定位原文，mark高亮1处，返回后查询保留。
- 真实浏览：已选主体显示AI Fund名称；未标注标签返回117条，正文没有生成状态前缀；最近轮显示真实完成时间与「本轮无变化」；完整库可查5个归档模式。
- 1280/390/320宽度四模块无页面横向溢出、无aside与筛选select；650/390/320顶栏所有入口边界均位于可见宽度内，无内部水平滚动。
- 浏览控制台仅既有favicon.ico 404，无业务请求/脚本错误。截图与浏览日志在 `/Users/calmfish/.local/share/baseline/reports/module-index-2026-11-18/`；前端测试完整日志也保存在该目录。

## 入口与重启

服务运行于API18003、Web15176；直接打开 <http://127.0.0.1:15176/?view=documents>。

```bash
BASELINE_DB_PATH=data/core-chain.sqlite3 uv run --env-file .env --extra discovery baseline serve-api --port 18003
VITE_API_URL=http://127.0.0.1:18003 npm --prefix web run dev -- --host 127.0.0.1 --port 15176
```

## 实际限制

当前相关检索是本地MiniLM相似记录查询，阈值0.5，与生产发现阈值0.75用途分开。真实对照中「开源自己的自动化系统」有效；包含内容创作者角色、用途、产品形态等多条件长描述仍会漏召。未把角色推理或Pattern抽象实验宣称为已解决。MCP旧search接口仍为字符串匹配。当前规模使用精确候选全量排序与有界进程缓存，未做大规模索引或并发性能验收。

完成轮从本次开始记录，既有pattern_versions缺少时间/轮次，未反推历史日期。模式聚类继续现有生产算法，未因界面改动切换实验算法。

本轮两个临时隔离工作树已通过Codex原生工具归档，可恢复；全部交付增量已在主工作区。API/Web继续运行，浏览验收会话已关闭，浏览日志未留在仓库根目录。

## 知识收尾 — 2026-11-18

Agent：主 Agent；分支 `codex/retrieval-cleaning`，继续保留未提交交付。本次按用户调用的 neat-freak 仅修正文档与规则，不改业务代码或资料。

改动文件：README、BASELINE_SPEC、CONTRACTS、AGENTS、HANDOFF、ARCHITECTURE；旧采集界面计划、检索清洗计划、平铺筛选设计/计划/交接；分模块索引设计/计划及本交接。当前用法集中在 README，字段以 CONTRACTS 和实际 OpenAPI 为准，旧方案保留原始决策与当轮验收用途并标明替代关系。

| 事实面 | 状态 | 本次证据与处理 |
|---|---|---|
| 代码 | verified-current | 对照抽取、发现、检索、仓储与测试；修正文档中旧聚类输入、未知来源计数、缓存及型号配置说明 |
| 本地运行态 | verified-current | API 18003 健康、日期目录、完成轮与 OpenAPI 均可读取；Web 15176 返回页面，现役数量与本页一致；本次未重复浏览器视觉验收 |
| 文档 | changed-and-verified | 删除 README 重复中间态说明，修正语义检索“未实现”等旧结论，历史方案不再冒充待执行任务；33 份 Markdown 中 47 处本地链接有效 |
| 规则 | changed-and-verified | 实际规则链为全局 Codex AGENTS 与项目 AGENTS，无 override/fallback；嵌入型号配置边界如实记录，交接模板使用 codex/ 前缀和确认后的基线 |
| 记忆 | out-of-scope | Codex 生成记忆只读；定向搜索未检出本项目路径引用，没有写入记忆或修改全局配置 |
| 工作区 | verified-current | 已盘点 Git/忽略项、工作树和资料库；8 份 SQLite quick_check 均为 ok，现役库、备份及不同验收样本均保留 |

本次验证：`git diff --check` 通过；浏览、相关检索、发现、完成轮、模块边界及完成轮 API 的 61 项 pytest 通过。文档列出的 5 个读取路由和 4 类 DTO 已从运行服务的 OpenAPI 核实。前述 201 项后端、70 项前端及构建结果来自功能实施阶段，本次没有把它们当作重新执行的结果。

工作区处置：本聊天的 retrieval-frontend、module-index-ui、discovery-activity 三个工作树已由原生附件列表确认归档。Git 另列出早期 8 个工作树：browse-regression-tests、capture-page、extract-semantics、library-regression-fix、library-ui、pattern-subject-ui、reader-regression-fix、reader-ui；其中 7 个有未提交文件，reader-ui 还有根工作区不存在的 evidence 模块及测试。旧分支是否已语义集成需要另做逐项比较，不能据提交祖先关系判定可删，因此本次保留。依赖、构建及测试缓存已被忽略，没有必要清除；原始资料与数据库未被跟踪。

未闭合范围：真实多文档 Baseline 晋级及更大样本质量验收仍为 pending，详见 README 当前限制；旧工作树集成/清理、远端提交/发布属于 out-of-scope。既有浏览验收中的 favicon.ico 404 仍保留为小项，本次未处理。API/Web 持续运行；未删除文件、数据库或分支，未提交/推送。
