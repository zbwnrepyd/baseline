# 采集优先的证据研究台：设计与并行实施方案

> 历史设计与任务拆分，实施结果见[采集界面交接](../../handoffs/2026-11-17-capture-first-ui.md)。原始复选框未回填，不代表当前待办；导航、列表和筛选已由[分模块索引设计](../specs/2026-11-18-module-index-design.md)取代。当前能力与剩余验收见[README](../../../README.md)，不重新执行下列任务。

**Goal:** 让用户持续粘贴片段并保存提取，需要判断时进入完整阅读页，任何结果都能回到原文。

**Architecture:** 一个采集首页、四类对象列表、一套对象阅读布局。保留现有导入、同步提取、详情、反馈接口；新增专用于列表的轻量 SQL 分页读取。主 Agent 统一共享契约、应用壳和后端，三个 UI Agent 在独占文件中并行实现。

**Tech Stack:** 现有 React + TypeScript + Vite、普通 CSS、FastAPI、Pydantic、SQLite、uv。无需新增生产依赖。

---

## 1. 从真实任务推导设计

用户最常做的是“收集一段材料，保存并提取”。优化目标依次为：降低录入前的决定数量、连续采集不中断、结果完整可读、证据直达。

现状已核对：

- `web/src/style.css:11–27` 对主表、详情、原文和关联表分别限高，造成多层纵向滚动。
- `web/src/main.tsx` 将导入、所有对象列表、多列详情、反馈和请求放在同一入口中；所有操作共用 `busy`。
- `refresh()` 拉取全库文档与 Claim，并用 `collectPages` 拉完 Case、Pattern 所有页。
- `services/query.py` 的 Case、Pattern 分页是全量 DTO 加 Python 切片，尚非 SQL 分页。
- `POST /api/documents` 的 Pydantic 字段允许标题缺省，但 `CommandService.import_document` 仍要求正文标题。
- `POST /api/process` 同步执行本篇提取、解析与案例组装。部分失败的 422 会返回已保存产物；不需要另建处理编排。
- 当前没有保存后修改标题或来源 URL 的 HTTP 接口；来源组反馈不是来源链接编辑。

选择“独立详情 + 按需证据对照”，不选择扩大所有小窗，也不把多对多证据关系改造成永久目录树。

## 2. 最终界面

### 2.1 应用结构

左侧浅导航：

```text
Baseline
＋ 收集材料                 默认首页

资料库
  资料
  陈述 Claim

研究结果
  案例 Case
  模式 / Baseline
```

“收集材料”是操作入口，不是新业务实体。四类对象保留独立、平级可找的列表。分组仅用于导航，不新增目录表、人工归档步骤或预设业务类别。

### 2.2 采集首页

- 页面主标题“收集材料”，解释“一段话、文章或公开链接都可以”。
- 一个宽输入框；不要求先选择资料类型。
- 主按钮“保存并提取”，次按钮“仅保存”；支持 Cmd/Ctrl + Enter。
- “补充信息”默认收起，仅放标题、来源 URL。这里的标题可覆盖自动首行标题；正文保持原样。
- 最近采集最多 5 行：标题、状态、陈述/案例数量、查看；错误时提供重试。只展示当前页可取得的记录，不加载全库。
- 不在首页展开原文、Claim 引句或 Case 卡片；完整内容统一进入阅读页。
- 不放全库统计大卡片、流水线图、模式推荐或必须处理的审核步骤。

输入识别是确定性规则：去除首尾空白后，完整内容恰为一个合法 HTTP(S) URL 才走 URL 导入；含 URL 的段落仍是文本。显示识别结果，并允许切换为按文本保存。提交前不抓取、不调用模型分类。

### 2.3 保存与连续输入

```text
提交输入快照
  → POST /api/documents
  → 保存成功：记录 document_id，条件清空输入，聚焦，允许下一条
  → 若选择提取：POST /api/process，mode=live
  → 对应记录更新为提取完成/部分失败/失败
```

- `onImport` 在资料保存完成时 resolve，不等待提取。
- 输入快照与新草稿分开；只有当前草稿仍等于提交版本，才清空。晚到的提取回调只更新对应 ID 的状态，不碰输入。
- 保存失败保留原输入和错误；提取失败保留已保存资料与产物。
- 应用根组件持有按 `document_id` 的本次请求状态，切换应用内页面不会卸载请求管理者。只阻止同一 ID 重复提交正在执行的提取，不锁住其他材料。
- 不新增服务端任务队列、轮询、进度百分比或任务表。页面重载后读取实际保存结果，不把内存中的“正在提取”当作持久状态，不自动重放写请求。
- 保存并提取只处理本篇，不自动触发全库模式发现。
- 重复正文仍返回已有文档 ID；同 ID 已在提取时复用本次状态，已处理则展示已有结果，重新提取保留为明确操作。

### 2.4 阅读与核对

列表点击进入占满主区域的独立详情，不在列表下追加详情列。

| 对象 | 首屏内容 | 页签 |
|---|---|---|
| 资料 | 标题、来源提示、保存/处理摘要 | 提取结果、原文、处理与来源 |
| 陈述 | 完整主体—关系—对象、模态与事件状态、原文引句 | 无需页签；限定条件和相关案例按段落显示 |
| 案例 | 主体、时间、实际行动、观察结果；解释标明可能原因 | 案例、证据 |
| 模式 | 完整模式陈述、具体主体、状态及缺少的晋级条件 | 概览、案例与反例、证据与门槛 |

资料的“提取结果”内以“陈述/案例”切换集合，不同时堆两张长表。不为每个字段创建页签。

普通详情只有主页面纵向滚动。原文连续阅读，不按固定字数切页；页签负责切任务，集合分页负责换对象。长输入框编辑和主动双栏对照允许独立滚动，避免让“零滚动”反过来损害阅读。

点击证据默认打开简单双栏：左侧当前对象，右侧对应引句及上下文；“读完整原文”进入资料原文并高亮。最多两栏，不做拖拽宽度、同步滚动、多层抽屉或四对象横排；窄屏以单栏切换和返回完成核对。

导航位置进入 URL；列表的关键词、页码和筛选也进入 URL。浏览器 history 保存前进后退，返回时恢复原页和滚动位置。导航路径反映用户实际访问，不把多对多关系伪装成唯一父目录。

### 2.5 视觉取舍

- 延续纸白背景、深绿重点、细分隔线和系统中文字体；不另造品牌风格。
- 桌面侧栏约 208px；采集正文区约 800px；主要阅读字号 16px、行高约 1.8，列表保持紧凑但不截断关键行动。
- 标题、主动作、证据引用形成清楚层级。状态就近显示，常规阅读不常驻所有编辑表单。
- 每页一个主要动作；危险感强的红色只表达实际失败，不把来源未知渲染成系统故障。
- 每个列表默认 20 条；最近采集 5 条；候选模式仍可查看，Baseline 不单独复制成另一套对象。

## 3. 主 Agent 先冻结的最少契约

以下均是拟新增契约，不是现有 API。执行时先更新 `CONTRACTS.md` 和 domain 类型，再供 UI Agent 消费。

### 3.1 导入与处理

沿用现有两个 HTTP 端点。默认标题放在 `CommandService.import_document`，HTTP、MCP 共用：

```python
if not text or not text.strip():
    raise ValueError("text is required")
resolved_title = (title or "").strip()
if not resolved_title:
    resolved_title = next(line.strip() for line in text.splitlines() if line.strip())[:40]
return import_text(self.repository, resolved_title, text, source_url)
```

这段替换现有正文分支，URL 分支保持现有抓取标题逻辑。标题只是显示名，不改正文、哈希或证据偏移；重复导入保持现有文档与原标题。

处理状态使用前端瞬时映射，不扩展 `DocumentDTO.status`：

```ts
type ProcessingAttempt = {
  state: 'running' | 'succeeded' | 'failed'
  error?: string
  report?: DocumentProcessing
}
```

422 的处理报告保留到 `report`，仍标为失败；不能把已保存部分产物当完整成功。配置错误也显示在对应记录，不能仅靠持久化 `document.status` 推测本次请求结果。

### 3.2 列表读取

新增 `GET /api/library/{kind}`，`kind=documents|claims|cases|patterns`，返回统一分页外壳与各自明确的行 DTO：

```ts
type BrowsePage<T> = {
  items: T[]
  total: number
  limit: number
  offset: number
  has_more: boolean
}
```

共同参数 `query`、`limit`（默认 20，最大 100）、`offset`；按类型支持实际用到的筛选：documents 的 status，claims 的 document_id，cases 的 document_id/claim_id，patterns 的 status/case_id。API 对不适用于该 kind 的筛选明确报输入错误，不静默忽略。筛选后再计数和分页。

首轮行 DTO 字段：

| 行 DTO | 字段 |
|---|---|
| DocumentSummaryDTO | id, title, preview（前120字）, status, error, source_url, source_kind, extraction_mode, origin_group_id, origin_group_title, ingested_at, claim_count, case_count |
| ClaimSummaryDTO | id, document_id, document_title, subject, predicate, object, modality, event_status, event_time, evidence_quote, review_state |
| CaseSummaryDTO | id, subject_name, action, target, outcome_summary, review_state |
| PatternSummaryDTO | id, name, statement_text, actor, subject_names, status, evidence_level, case_count, stats, promotion_checks |

subject/object、stats、promotion_checks 复用已有 domain 字段结构；缺省信息用 null/空数组，不把空字符串当“未知”。模式摘要不返回全部 witnesses，文档摘要不返回 raw_text/normalized_text。

存储用四类固定 SQL，先筛选、稳定排序和 `LIMIT/OFFSET`，再构造本页 DTO；不通过 `list_*()` 读完全部再切。资料按 ingested_at DESC、id DESC；其他集合按既有 rowid、id ASC 固定排序。COUNT 可扫描匹配记录，但不反序列化全库 DTO。不新增 FTS、语义搜索或通用查询构造器。

默认 Case 只含 active；模式隐藏 archived/superseded，其他状态仍显示。筛选语义与详情关联一致：文档案例排除未组装草稿；Claim 关联按 case_claims；Case 关联模式按 pattern_cases，保留成员归属和效果两个字段。

来源选择新增 `GET /api/origin-groups?query=&limit=20&offset=0`，也返回分页外壳；行包含 id、title。按实际 origin_group_id 去重，来源组 ID 不假定是文档 ID。当前已选来源不因不在本页而消失。“未确认”“独立来源”是编辑器内固定选项，不新建来源组表。

原 `/api/documents`、`/api/claims`、`/api/cases`、`/api/patterns` 返回结构及现有 MCP 保持可用。详情、证据和反馈复用原端点。新 UI 不再调用全库 refresh 或 collectPages 填关联名称。

### 3.3 前端接缝

- 主 Agent 新建 `web/src/api.ts`：复用现有错误格式化，统一请求与 typed 方法；不建立可插拔 client 框架。
- 主 Agent 管理 `types.ts`，提供分页与摘要类型、CaptureInput、阅读位置和组件 props。
- 主 Agent 管理 URL 编解码与导航。新增 `view=capture`；无参数默认采集；旧 `?view=documents&document=…`、`document_claim` 和 MCP ui_path 继续打开正确对象。
- 旧 URL 含多个对象时，以最后一个有效对象为当前阅读对象，其他对象作为可返回上下文，不重新横排全部详情。
- 三个 UI 模块可 import 共享类型和 api，不互相 import 私有实现。

```ts
type CaptureInput =
  | { kind: 'text'; text: string; title?: string; source_url?: string }
  | { kind: 'url'; url: string }

type CapturePageProps = {
  recent: DocumentSummary[]
  attempts: Record<string, ProcessingAttempt>
  onImport(input: CaptureInput, extract: boolean): Promise<Doc>
  onOpenDocument(id: string): void
  onRetry(id: string): void
}
```

`onImport` 在保存完成时返回 Doc；根组件负责登记最近记录并启动可选提取。采集组件控制本地草稿和保存按钮状态；提取结果不能回调修改草稿。

`LibraryPage` 接收对象种类、关键词、页码和筛选，通过 api 读取本页，调用根组件导航。`ReaderPage` 接收当前对象位置、可选证据位置和根组件导航回调，只读取当前对象及实际展开的关系；反馈后刷新当前对象并通知根组件结果已变，不广播拉全库。

## 4. 文件归属和并行图

所有新路径均为本方案计划创建的路径。既有文件已经核对；不因为要并行而先重构全部项目。

| 负责人 | 独占修改范围 | 交付 |
|---|---|---|
| 主 Agent | CONTRACTS.md、domain/、store/、services/、api/server.py、tests/integration/、tests/unit/test_browse.py（新增） | 默认标题、SQL分页摘要、来源选项、契约与后端回归 |
| 主 Agent | web/src/main.tsx、style.css、types.ts、view-model.mjs/.d.mts、api-result.mjs/.d.mts；新增 api.ts、ui.tsx；web/tests/view-model.test.mjs、api-result.test.mjs | 应用壳、导航、共享呈现、请求、根级提取状态、旧链接兼容 |
| Agent A | 新增 web/src/capture/CapturePage.tsx、capture.css、input.mjs/.d.mts；web/tests/capture.test.mjs | 单输入、提交快照、快捷键、连续采集、最近记录 |
| Agent B | 新增 web/src/reader/ReaderPage.tsx、reader.css | 四类对象详情、页签、原文高亮、按需证据双栏、现有反馈 |
| Agent C | 新增 web/src/library/LibraryPage.tsx、library.css | 四类对象分页列表、筛选、位置恢复接入、空态 |
| 主 Agent | README.md、BASELINE_SPEC.md、ARCHITECTURE.md、实施交接 | 集成后按实际行为更新文档，不提前宣称完成 |

模块样式分别以 `.capture-page`、`.reader-page`、`.library-page` 限定作用域，不修改其他模块选择器。只有主 Agent 修改全局布局和入口。UI Agent 不动共享契约、数据库、services 或集成测试。

```mermaid
flowchart TD
  F[主 Agent：冻结 DTO、导航、组件接缝] --> A[Agent A：采集]
  F --> B[Agent B：阅读与证据]
  F --> C[Agent C：列表与分页]
  F --> R[主 Agent：后端分页与默认标题]
  A --> I[主 Agent：逐个集成与实际验收]
  B --> I
  C --> I
  R --> I
```

并行边界是交付能力，不按颜色、按钮、CSS/JS 分工。每个子 Agent 在独立 worktree 和 `codex/` 分支工作，基于主 Agent 接缝提交；契约缺口反馈给主 Agent，不各自造字段。最多三个子 Agent 同时开发，不额外建审查层级。

## 5. 执行任务

### Task 1 — 主 Agent：建立接缝

- [ ] 从执行时主分支核对现存改动，复用适合的当前 checkout；子 Agent worktree 基于本轮接缝提交创建。
- [ ] 在 CONTRACTS 和 domain 明确定义摘要字段、分页结果、来源选项，更新前端类型；旧接口保持原返回。
- [ ] 将已有 API 请求、Badge/Empty/EntityName/Detail 等小型公共呈现从 main 移入 api.ts/ui.tsx；不创建 schema 驱动组件系统。
- [ ] 扩展导航编解码，覆盖采集默认页、旧深链、当前对象与证据位置、页码筛选。
- [ ] 运行 `npm --prefix web test` 和 `npm --prefix web run build`；接缝提交应可独立编译，再派发 A/B/C。

### Task 2 — 主 Agent：最小后端，与 UI 并行

- [ ] 给 `tests/integration/test_api.py` 添加无标题正文、空白正文、重复正文不覆盖旧标题的回归，再改共用导入服务。
- [ ] 在 `tests/unit/test_browse.py`（新增）与 `tests/integration/test_api.py` 添加 SQL分页和摘要测试，再实现四类固定查询与路由。
- [ ] 校验同一筛选的 total/items、跨页顺序、退役默认隐藏、关系查询、来源组任意字符串 ID，以及摘要不返回全文/witnesses。
- [ ] 用会在 `list_documents/list_claims/list_cases/list_patterns` 被调用时失败的包装仓储验证新分页路径，防止伪分页；包装同时暴露新增 Repository Protocol 方法。
- [ ] 运行 `uv run pytest -q tests/unit/test_browse.py tests/integration/test_api.py tests/integration/test_repository_boundary.py tests/unit/test_mcp_server.py`。

### Task 3 — Agent A：采集

- [ ] 仅改独占路径，按冻结 props 和 api 编写输入识别与提交逻辑。输入规则测试可直接沿用现有 node:test + .mjs 模式。
- [ ] 新增 `web/tests/capture.test.mjs`，验证单 URL、含 URL 段落、文本强制覆盖、空白输入拒绝和提交快照不覆盖新草稿。
- [ ] 实现保存成功后条件清空、输入聚焦；提取进度仅更新记录；最多 5 条最近记录，不展开结果卡片。
- [ ] 执行 `npm --prefix web test`、`npm --prefix web run build`；按 HANDOFF 模板交付 commit 和运行结果。

### Task 4 — Agent B：阅读

- [ ] 仅改独占路径，按对象种类直接渲染，复用现有 view-model 的主体名称、证据角色、模态与晋级表达。
- [ ] 实现少量任务页签和原文连续阅读；直接证据定位优先用可靠 start/end，回退引句匹配；匹配不明确时显示需核对，不伪造定位。
- [ ] 实现用户主动开启的最多双栏证据对照，窄屏单栏；不加分栏拖拽和同步滚动。
- [ ] 保留主体修正、来源组确认、成员纳入/排除、反例反馈；反馈贴近对象，状态不依赖全库数组。
- [ ] 执行 `npm --prefix web test`、`npm --prefix web run build`；交付需要主 Agent 浏览器核对的具体场景。

### Task 5 — Agent C：列表

- [ ] 仅改独占路径，四类直接列表；文档与陈述不嵌套正文，案例行动和模式完整陈述可读。
- [ ] 使用真实分页外壳，筛选变化回第一页；显示匹配总数和页码，空页允许回到有效页，不悄悄丢记录。
- [ ] 使用行 DTO 的关联显示字段，不能 collectPages 或依赖其他三类全库数组；读取错误保留重试入口。
- [ ] 执行 `npm --prefix web test`、`npm --prefix web run build`；交付主 Agent 集成所需筛选/导航说明。

### Task 6 — 主 Agent：逐个集成

- [ ] 按“采集 → 阅读 → 列表”逐个合入；每次跑前端 test/build，相邻回归通过后再合入下一个模块。
- [ ] 根组件承接按文档的提取状态，移除全局 busy 对独立资料的锁定；保留同 ID 正在提取时的去重。
- [ ] 删除旧多列详情、固定高度正文与关联表；停止启动时全库 refresh。保留仍有调用方的旧 API helper，清理只服务旧页面的死代码。
- [ ] 在隔离测试库模拟两个资料请求先后颠倒完成，确认结果归属正确、下一条草稿不被清空；用部分失败报告核对失败状态与已有产物并存。
- [ ] 跑下面的完成检查；浏览器验收读取 README 现有真实库，不默认重新抽取真实资料或修改人工反馈。
- [ ] 实际完成后同步 README、BASELINE_SPEC、ARCHITECTURE 并写 docs/handoffs 的本轮交接；只记录已验证行为。

## 6. 验收与检查命令

实施时按“最快相关检查 → 全量回归 → 浏览器任务”执行：

```bash
npm --prefix web test
npm --prefix web run build
uv run pytest -q tests/integration/test_api.py tests/integration/test_repository_boundary.py tests/unit/test_module_boundaries.py
uv run pytest -q
uv run ruff check .
git diff --check
```

用户场景：

1. 空首页只需粘贴一段话并点一次保存提取；无须先填标题、选择类型或确认来源。
2. 保存后输入下一段；前一条完成、失败、部分失败都不会改动新草稿。重复内容不新增重复资料或并发重提取同 ID。
3. 单 URL 可读取；包含 URL 的段落仍完整按文本保存；抓取失败保留 URL，可切为补贴正文。
4. 长文可连续阅读；普通列表、详情、原文和关联集合不出现多层纵向滚动。
5. Pattern → Case → Claim → 原文可穿透；具体主体、行动/结果/解释和模式归属/效果仍各自清楚。
6. 筛选后翻页可读全体匹配项，网络只返回本页摘要；打开详情再取全文；相关案例与来源选项不依赖全库加载。
7. 详情刷新、前进后退、返回列表页码/筛选/滚动位置、旧 MCP 深链正确。
8. 来源未知不阻止保存，不增加独立来源数；来源确认与主体修正后，相关模式仍显示真实待重算状态。

## 7. 二阶、三阶影响与明确取舍

| 变化 | 后续影响 | 本轮直接处理 |
|---|---|---|
| 片段更容易录入 | 来源不明、上下文不足的资料增加，容易把多段摘录误作多个来源 | 来源未知可保存但不自动确认；照现有行动证据规则形成 Case，不按长度强造案例 |
| 保存后留在首页 | 连续采集更顺，但结果容易被忽略 | 最近记录显示完成数量和真实错误，点击进入完整结果；不强制每条审核 |
| 独立阅读 | 证据同时可见程度下降 | 用户主动两栏对照、引句直达和返回状态，不常驻多窗口 |
| SQL分页摘要 | 前端不能再任意在全库查关联 | 同时补行展示字段、关系筛选和来源组选项，不用前端补拉全库回避问题 |
| 三 Agent 并行 | 入口、类型、全局 CSS 容易冲突 | 主 Agent 独占共享接缝；三模块 CSS 限定作用域；逐个集成 |
| 显示简化 | 人工修正和旧结果可能被误读 | 编辑按需展开，需核对/待重算仍就近可见；不新增人工批准环节 |

本轮不引入任务中心、服务端后台队列、自动全库发现、目录数据模型、通用渲染引擎、拖拽面板、语义检索、权限系统或新状态管理依赖。保存后修改资料标题/来源链接不是当前已存在能力；本轮在录入前的补充信息中编辑，不把来源组确认当作补链接。原文编辑也不属于本轮。

## 8. 本轮方案交接

Agent：主 Agent；审查协作：采集流程、后端边界、简化反审三个只读子任务。

分支：main；本轮未创建实现分支、worktree 或提交。

改动文件：仅本文。业务代码、数据库和运行服务未改动。

如何运行：本文为设计与派发方案；实施后的启动入口继续以 README 为准。

测试：本轮不运行业务测试；只核对文档格式与引用路径。上面的检查均为实施时要求，不代表已通过。

实现接口：无。新增契约均已标为拟新增，执行时由主 Agent 统一落地。

尚未解决、会影响集成的问题：无必须向用户追问的事项。后补资料标题/来源 URL 明确不计入本轮，避免把现有能力写错；用户若追加该需求，再通过共享服务与人工反馈语义实现。
